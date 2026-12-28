"""What each kind of job does, built on the app's jobs and the one voice download.

- script: the pre-analysis. `JobRunner.run_script` writes the script and report into the
  document's own `script/` folder, always replacing them: they are sci2audio's files,
  rewritten whenever the person changes a switch or the chapter choice (D-199).
- audio: `JobRunner.run_audio` (#71) into the person's output folder, never replacing
  an audiobook without `overwrite` (D-163, D-199); cancelled through its event (D-160).
- voices: `voices.download_voice_files`, the one download function (D-104, D-122),
  started only after consent (D-203). Cancelled by raising from its progress callback;
  the download removes the `.part` file of the file it was fetching (D-202).
- book: `JobRunner.run_book` (#725) builds the whole audiobook as one M4B or MP3 from the
  chapters made, into the folder they are in, or reuses the file built before; cancelled
  through its event, leaving no half file. The file joins the project's record (D-750).
- preview: one sentence with one voice at one speed into `<work_root>/preview/` (D-249),
  through `voices.speak_to_wav`, the call the audio job speaks with.

`KeptVoice` keeps one engine loaded after it was first needed, for previews and audio
jobs alike, until the server stops (D-250, as D-166 allows a server to do).

`classify` turns what a job raised into how it ends: an error kind for programs and the
app's own message for people.
"""

from __future__ import annotations

import dataclasses
import errno
import hashlib
import json
import logging
import threading
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any, BinaryIO

from sci2audio import __version__
from sci2audio.app import (
    AudioProgress,
    BookProgress,
    ChaptersDifferError,
    JobBusyError,
    JobCancelledError,
    JobError,
    JobRunner,
    JobSettings,
    MissingChaptersError,
    OutputExistsError,
    Phase,
    SettingsChangedError,
    UnreadableTextError,
    VoiceSource,
    find_chapters,
    kept_settings_or_own,
)
from sci2audio.app import UnsupportedFileError as AppUnsupportedFileError
from sci2audio.app.audiobook import Bounds, Made, PlayerError, Position
from sci2audio.app.chooser import DeciderSource
from sci2audio.app.pictures import keep_pictures
from sci2audio.app.playable import RecordedFile
from sci2audio.app.report import document_language
from sci2audio.core import Content
from sci2audio.output import BookKind, Ffmpeg, OutputSettings, book_subtitles
from sci2audio.textprep.personal import Abbreviation
from sci2audio.voices import (
    DownloadError,
    DownloadPlan,
    Engine,
    EngineError,
    ModelNotFoundError,
    NetworkError,
    download_voice_files,
    qwen_setup,
    speak_to_wav,
)
from sci2audio.web.audiobook import (
    Started,
    audiobook_of,
    carry_position,
    forget_other_position,
    kept_place,
    move_position,
    note_folder,
    note_made,
    replaced_stamps,
    stamp_of,
    start_regenerate,
)
from sci2audio.web.documents import StoredDocument
from sci2audio.web.jobs import JobCancelled, JobFailure, JobRecord, JobState
from sci2audio.web.library import about_of, write_about
from sci2audio.web.player import Moved, PositionSaves, Regenerating, load_document
from sci2audio.web.project import (
    AudiobookFile,
    ProjectError,
    audiobook_folder,
    read_project,
    record_files,
)

logger = logging.getLogger(__name__)

Fetch = Callable[[str, BinaryIO, Callable[[int], None]], None]
PREVIEW_FOLDER = "preview"  # in the work root; holds the latest preview only
PREVIEW_FILE = "preview.wav"


class KeptVoice:
    """One engine, made the first time a preview or an audio job needs it and kept until
    `dispose` (D-250). The sources it hands out make the kept engine and leave it loaded;
    the jobs run one at a time (D-200), so one engine is never used by two at once."""

    def __init__(self, source: Callable[[], VoiceSource]) -> None:
        self._source = source
        self._lock = threading.Lock()
        self._engine: Engine | None = None
        self._release: Callable[[Engine], None] | None = None

    def source(self) -> VoiceSource:
        base = self._source()

        def make() -> Engine:
            with self._lock:
                if self._engine is None:
                    self._engine = base.make()
                    self._release = base.release
                return self._engine

        return dataclasses.replace(base, make=make, release=lambda engine: None)

    @property
    def loaded(self) -> bool:
        with self._lock:
            return self._engine is not None

    def dispose(self) -> None:
        """Hand the engine back as its source says (default: dispose it); the next use
        makes a new one. Called when the server stops and after a job failed, so a broken
        engine is never kept."""
        with self._lock:
            engine, release = self._engine, self._release
            self._engine = self._release = None
        if engine is not None and release is not None:
            release(engine)


def _keep_embedded(document: StoredDocument, content: Content) -> None:
    """Keep the pictures a Markdown file holds as `data:` addresses, for the player (#1121),
    once a job has read the file; those beside an upload never came with it (#579). One
    left out costs only itself and is named in the log: the interface has no place for it."""
    for name, why in keep_pictures(
        document.source, content, document.folder, beside=False
    ).left_out:
        logger.warning("the picture %r is left out of the player: %s", name, why)


def script_work(
    runner: JobRunner,
    document: StoredDocument,
    settings: JobSettings,
    *,
    personal: tuple[Abbreviation, ...] = (),
) -> Callable[[JobRecord], Sequence[Path]]:
    def work(job: JobRecord) -> Sequence[Path]:
        def progress(phase: Phase) -> None:
            job.report({"phase": str(phase)})

        def pages(page: int, total: int) -> None:  # a PDF's pages as they are read (#343)
            job.report({"phase": str(Phase.READING), "page": page, "pages": total})

        own = replace(settings, output_folder=document.script_folder)
        result = runner.run_script(
            document.source,
            own,
            document.folder,
            overwrite=True,
            progress=progress,
            pages=pages,
            personal=personal,
        )
        _keep_embedded(document, result.result.document.content)
        # what the library lists (#389); writing it never fails the job
        write_about(document.folder, about_of(result.result.run.document))
        return result.files.outputs

    return work


def audio_progress(event: AudioProgress) -> dict[str, Any]:
    """An audio job's progress as the API and the events show it."""
    data = dataclasses.asdict(event)
    data["phase"] = str(event.phase)
    return data


def audio_work(
    runner: JobRunner,
    document: StoredDocument,
    settings: JobSettings,
    voice: VoiceSource,
    *,
    overwrite: bool,
    positions: PositionSaves,
    keep_settings: bool = False,
    output_settings: OutputSettings | None = None,
    into: Path | None = None,
    again: Path | None = None,
    on_failure: Callable[[], None] = lambda: None,
    personal: tuple[Abbreviation, ...] = (),
    decider: DeciderSource | None = None,
) -> Callable[[JobRecord], Sequence[Path]]:
    """`settings.output_folder` must be set (the server fills in its default): the
    audiobook goes into the project's own folder in it (D-749), or into `into`, the folder
    of the project a Regenerate makes its audiobook again in, with the book's
    `output_settings` (#2349). `again` is the folder a Regenerate finds that book in: the
    listening position is then kept and moved into the new book (#2350), where any other
    job starts the book at its start (#153). With `keep_settings` the chapters added are
    made with the settings the project's chapters were made with (#726). `positions` are
    the server's turns of listening-position writes (#790). `on_failure` runs when the job
    fails (the server drops its kept engine). `decider` is where the AI chooser's deciders
    come from (#1645); the job asks only when its settings say so."""
    output = settings.output_folder
    if output is None:
        raise ValueError("the audio job needs an output folder")

    def work(job: JobRecord) -> Sequence[Path]:
        if again is None:
            return made(job, None)
        try:
            # before the job writes anything else: its first write takes the old book's records
            started = start_regenerate(document.folder, document.id, again, positions)
        except OSError as error:
            raise JobError(
                f"could not keep the listening position: {error.strerror or error}"
            ) from error
        try:
            return made(job, started)
        except BaseException:
            try:
                untouched = started.written and started.untouched
                positions.end_regenerate(document.folder, untouched=untouched)
            except OSError as error:
                logger.warning("could not give the Regenerate up: %s", error)
            raise

    def made(job: JobRecord, started: Started | None) -> Sequence[Path]:
        try:
            folder = into or audiobook_folder(document.folder, document.id, document.name, output)
        except ProjectError as error:
            raise JobError(str(error)) from error
        noted = False
        standing: frozenset[int] | None = None
        spent: dict[str, Any] | None = None
        made_with = kept_settings_or_own(document.folder, settings) if keep_settings else settings
        replaced: frozenset[str] = frozenset()
        left: Regenerating | None = None
        if started is None:
            try:
                replaced = replaced_stamps(document.folder, document.id, folder)
                if not overwrite:  # it adds chapters: the place is carried over (#2464)
                    left = kept_place(document.folder, document.id, folder)
            except OSError as error:
                logger.warning("could not read where the listening position is: %s", error)
            try:
                # chapters added before the place the person listened to move it (#726)
                _keep_position_by_chapter(document, folder, positions)
            except OSError as error:
                logger.warning("could not keep the listening position by its chapter: %s", error)

        def progress(event: AudioProgress) -> None:
            nonlocal noted, standing, spent
            if started is not None and event.phase is Phase.DONE:
                return  # said below, once the listening position has moved (#2350)
            if standing is None and event.phase in (Phase.LOADING_VOICE, Phase.SPEAKING):
                standing = frozenset(event.playable)
            new = standing is not None and not standing.issuperset(event.playable)
            # a Regenerate replaces the book with its first chapter, also one it takes as it
            # is: what plays from then on is this run's (#2350)
            if not noted and (new or (started is not None and event.ready is not None)):
                # the Listen page plays the chapters as they come (#724): it needs to know
                # what they are made with before the job's own record is written at the end.
                # The chapters a resume reports as it starts are the earlier run's (#1065),
                # so the earlier run's note stays until this run has a chapter of its own,
                # even if the voice then fails to load after an update (#1073)
                noted = True
                _note_made(document, folder, made_with, voice, runner)
                positions.first_file_written(document.folder)
                if started is None:
                    _give_up_regenerate(document, replaced, positions)
            told = audio_progress(event)
            # the chooser's figures come only while it asks (Phase.CHOOSING); the card keeps
            # showing the last ones while the chapters are spoken, and a paused or failed
            # job's card still says what was spent (#1660)
            if told["ai"] is not None:
                spent = told["ai"]
            elif spent is not None:
                told["ai"] = spent
            job.report(told)

        try:
            result = runner.run_audio(
                document.source,
                replace(settings, output_folder=folder),
                document.folder,
                voice=voice,
                output_settings=output_settings,
                overwrite=overwrite,
                keep_settings=keep_settings,
                progress=progress,
                cancel=job.cancel,
                decider=decider,
                again=again is not None,
                earlier=_noted(document, folder),
                personal=personal,
            )
        except (JobCancelledError, OutputExistsError, ChaptersDifferError, JobBusyError):
            raise  # the engine is fine
        except BaseException:
            # the app wraps a voice failure in a JobError like any other (app/audio.py), so
            # any failure drops the engine; a rare failure costs one reload (D-250)
            on_failure()
            raise
        written = result.written
        moved = None
        if started is not None:
            try:
                # before the job says it is done: Listen opened then offers the new place
                where = written.readalong.parent
                moved = move_position(document.folder, document.id, where, positions)
            except OSError as error:  # the old place waits for the next Regenerate
                logger.warning("could not move the listening position: %s", error)
        elif not overwrite:
            if not noted:  # nothing new was made, so no first write gave it up
                _give_up_regenerate(document, replaced, positions)
            try:
                # chapters added by another version make a book of a stamp of its own, where
                # the old time is another sentence (#2464, #2348); by the book's own version
                # the place stays as `_keep_position_by_chapter` kept it
                where = written.readalong.parent
                moved = carry_position(document.folder, document.id, where, positions, left)
            except OSError as error:  # its stamp no longer fits: the page ignores it anyway
                logger.warning("could not carry the listening position over: %s", error)
        job.report(
            {
                "phase": "done",
                "spoken": result.spoken,
                "reused": result.reused,
                "seconds": result.duration,
                "characters_per_second": result.characters_per_second,
                "skipped": [  # sentences the voice failed on, left out (D-162)
                    {
                        "chapter": skipped.chapter,
                        "page": skipped.page,
                        "printed_page": skipped.printed_page,
                        "text": skipped.text,
                        "error": skipped.error,
                    }
                    for skipped in result.skipped
                ],
                # the chooser's totals, only for a job that had it on (#1660)
                **({} if result.ai is None else {"ai": dataclasses.asdict(result.ai)}),
                # why the book's own cover is not in the audiobook, only when it is not (#1397)
                **(
                    {}
                    if result.cover_dropped is None
                    else {"cover_dropped": str(result.cover_dropped.reason)}
                ),
                # the old book's files that could not be deleted, only when there are any (#2407)
                **({} if not result.stayed else {"stayed": [f.name for f in result.stayed]}),
                # those that stay because not every chapter was made, only when any (#2451)
                **({} if not result.left else {"left": [f.name for f in result.left]}),
                # where a Regenerate, or a job adding chapters, moved the listening position
                # to, only when it did (#2350, #2464)
                **({} if moved is None else {"position": _moved(moved)}),
            }
        )
        try:
            _keep_embedded(document, load_document(document.folder).content)
        except PlayerError as error:
            logger.warning("could not keep the document's pictures: %s", error)
        try:
            # where the player finds the audiobook (D-295); the audiobook is complete
            # either way, and without the record the player looks in the saved and the
            # default output folder
            note_folder(document.folder, document.id, written.readalong.parent)
        except OSError as error:
            logger.warning("could not note where the audiobook is: %s", error)
        if started is None and overwrite:
            if not noted:
                _give_up_regenerate(document, replaced, positions)
            try:
                # a new audiobook starts at the start (#153); a position kept while this one
                # was growing is in it, and stays (#724)
                where = written.readalong.parent
                forget_other_position(document.folder, document.id, where, positions)
            except OSError as error:  # its stamp no longer fits: the page ignores it anyway
                logger.warning("could not forget the listening position: %s", error)
        files = [
            *([written.m4b] if written.m4b else []),
            *written.mp3s,
            *written.subtitles,
            written.readalong,
        ]
        try:
            # every file this run wrote, with its hash, for removing the project (D-750);
            # without it the files are never deleted by sci2audio, only kept. An old file
            # that could not be deleted goes with the project too (#2407)
            stayed = [AudiobookFile(f.name, f.bytes, f.sha256) for f in result.stayed]
            record_files(
                document.folder, document.id, written.readalong.parent, files, stayed=stayed
            )
        except OSError as error:
            logger.warning("could not record the audiobook's files: %s", error)
        return files

    return work


def _noted(document: StoredDocument, folder: Path) -> list[RecordedFile]:
    """The files the project's record notes in `folder`: of a book made before 1.5.0, the
    only record of them, which the job takes where it has no chapter record (#2451)."""
    project = read_project(document.folder, document.id)
    if project is None:
        return []
    return [
        RecordedFile(f.name, f.bytes, f.sha256)
        for audiobook in project.audiobooks
        if audiobook.folder == folder
        for f in audiobook.files
    ]


def _give_up_regenerate(
    document: StoredDocument, replaced: frozenset[str], positions: PositionSaves
) -> None:
    """An ordinary audio job has written its first file: it finishes no Regenerate, so what
    one left goes, with a position under a stamp of the book it was replacing (#2350). Not
    before: a job refused or failed before it writes leaves both as they were (#2464)."""
    try:
        positions.drop_regenerate(document.folder, document.id, replaced)
    except OSError as error:
        logger.warning("could not give the stopped Regenerate up: %s", error)


def _moved(moved: Moved) -> dict[str, Any]:
    position = moved.position
    return {
        "placed": moved.placed,
        "index": 0 if position is None else position.index,
        "within": 0.0 if position is None else position.within,
    }


BOOK_STEP = 0.01  # the share of the build between two progress reports


def book_work(
    runner: JobRunner,
    document: StoredDocument,
    folder: Path,
    kind: BookKind,
    *,
    partial_ok: bool,
    figure_marks: bool = False,
    ffmpeg: Ffmpeg | None = None,
) -> Callable[[JobRecord], Sequence[Path]]:
    """Build the whole audiobook of `kind` into `folder`, the one its chapters are in."""

    def work(job: JobRecord) -> Sequence[Path]:
        told = -1.0

        def progress(event: BookProgress) -> None:
            nonlocal told
            if event.fraction >= 1.0 or event.fraction - told >= BOOK_STEP:
                told = event.fraction
                job.report({"phase": "building", "fraction": event.fraction})

        job.report({"phase": "building", "fraction": 0.0})
        built = runner.run_book(
            document.folder,
            folder,
            kind,
            partial_ok=partial_ok,
            figure_marks=figure_marks,
            progress=progress,
            cancel=job.cancel,
            ffmpeg=ffmpeg,
        )
        titles = _titles(document)
        done_progress: dict[str, Any] = {
            "phase": "done",
            "name": built.path.name,
            "kind": str(built.kind),
            "partial": built.partial,
            "reused": built.reused,
            "missing": [_title(titles, i) for i in built.missing],
            "unavailable": [_title(titles, i) for i in built.unavailable],
        }
        if figure_marks:
            done_progress["figure_marks"] = built.figure_marks
        job.report(done_progress)
        # the book's subtitles come with its M4B when they are on (output's `book_subtitles`)
        pair = [p for p in book_subtitles(built.path) if p.is_file()]
        if built.kind is not BookKind.M4B:
            pair = []
        try:
            # removing the project removes the built file too (D-750)
            record_files(document.folder, document.id, folder, [built.path, *pair])
        except OSError as error:
            logger.warning("could not record the audiobook's files: %s", error)
        return [built.path]

    return work


def _titles(document: StoredDocument) -> dict[int, str]:
    """The chapters' titles by their index, for the person, who never sees an index."""
    try:
        return {c.index: c.title for c in find_chapters(load_document(document.folder))}
    except PlayerError:
        return {}


def _title(titles: dict[int, str], index: int) -> str:
    return titles.get(index) or str(index + 1)


def _note_made(
    document: StoredDocument,
    folder: Path,
    settings: JobSettings,
    voice: VoiceSource,
    runner: JobRunner,
) -> None:
    """Write the web's record with what the job makes the audiobook with (`Made`), once its
    laid-out document is there (the voice follows its language, D-469). A failure only
    means the page shows the book once it is done."""
    try:
        language = document_language(load_document(document.folder))  # as the job (#1663)
        steps = runner.steps_for(settings)
        made = Made(
            voice=voice.voice_for(settings.voice, language),
            switched_off=frozenset(str(c) for c in settings.switched_off),
            plugins=frozenset(s.id for s in steps if getattr(s, "plugin", None) is not None),
            version=__version__,
            ai=settings.ai,
            ai_model=settings.ai_model if settings.ai else "",
            skipped_silently=frozenset(str(c) for c in settings.skipped_silently),
            footnote_hints=settings.footnote_hints,
            acronym_full_uses=settings.acronym_full_uses,
            acronym_scope=settings.acronym_scope,
        )
        note_made(document.folder, document.id, folder, made)
    except (OSError, PlayerError) as error:
        logger.warning("could not note what the audiobook is made with: %s", error)


def _keep_position_by_chapter(
    document: StoredDocument, folder: Path, positions: PositionSaves
) -> None:
    """Keep the listening position in the audiobook now in `folder` with its chapter's
    index and the time inside it, before a job adds chapters that may come before it
    (#726, D-909); a position kept before this version holds only its book time. The read
    and the write take one turn with the player's saves (#790); the audiobook is looked at
    here, before the job writes anything. Raises OSError."""
    book = audiobook_of(document.folder, document.id, [folder])
    current = book.plays
    if current is None:
        return
    # read with every stamp of the book and written with its own: a position kept before
    # #2348 or #726 moves to it, so the job's end keeps it (`forget_other_position`). Not
    # one under a stamp of the book a Regenerate was replacing, which the job's first write
    # gives up (#2464): the settings-only key can be both
    stamps = book.offered(book.stamps or (stamp_of(book),))
    if not stamps:
        return
    starts = Bounds.of(current.located.readalong).starts

    def by_chapter(position: Position) -> Position | None:
        index = book.index_at(position.chapter)
        if index is None or not 0 <= position.chapter < len(starts):
            return None
        within = max(0.0, position.time - starts[position.chapter])
        return Position(position.chapter, position.time, index, within)

    positions.change(document.folder, document.id, stamps[0], by_chapter, legacy=stamps[1:])


def voices_work(
    models_dir: Path, fetch: Fetch | None, before_qwen: Callable[[], None] | None = None
) -> Callable[[JobRecord], Sequence[Path]]:
    def work(job: JobRecord) -> Sequence[Path]:
        if job.cancel.is_set():
            raise JobCancelled
        job.report({"phase": "downloading", "bytes_done": 0, "bytes_total": None, "file": ""})

        def progress(done: int, total: int, target: str) -> None:
            if job.cancel.is_set():
                raise JobCancelled
            job.report(
                {"phase": "downloading", "bytes_done": done, "bytes_total": total, "file": target}
            )

        if before_qwen is None:
            download_voice_files(models_dir, progress=progress, fetch=fetch)
            job.report({"phase": "done"})
        else:
            before_qwen()
            preparing = False

            def tick() -> None:
                nonlocal preparing
                if job.cancel.is_set():
                    raise JobCancelled
                if not preparing:
                    job.report({"phase": "qwen_setup"})
                    preparing = True

            qwen_setup.install(models_dir, fetch, progress, tick)
            job.report({"phase": "done", "qwen": True})
        return []

    return work


def preview_work(
    voice: VoiceSource,
    folder: Path,
    *,
    text: str,
    voice_id: str,
    speed: float,
    letter_speed: float = 1.0,
    on_failure: Callable[[], None] = lambda: None,
) -> Callable[[JobRecord], Sequence[Path]]:
    """Speak `text` into `folder/preview.wav` (replacing the last preview, D-249);
    `voice_id` "" is the source's default voice. Every preview writes the same file, so
    the file link of an earlier preview job plays the newest preview; the page only ever
    plays the preview it just made."""
    chosen = voice_id or voice.default_voice

    def work(job: JobRecord) -> Sequence[Path]:
        target = folder / PREVIEW_FILE
        try:
            job.report({"phase": "loading-voice"})
            engine = voice.make()
            try:
                session = engine.createSession()
                try:
                    job.report({"phase": "speaking"})
                    folder.mkdir(parents=True, exist_ok=True)
                    seconds = speak_to_wav(
                        session, text, chosen, target, speed=speed, letter_speed=letter_speed
                    )
                finally:
                    session.dispose()
            finally:
                voice.release(engine)
        except BaseException:
            on_failure()
            raise
        job.report({"phase": "done", "seconds": seconds})
        return [target]

    return work


def plan_digest(plan: DownloadPlan) -> str:
    """The digest a consent names: it changes whenever any file of the plan changes."""
    files = [
        [file.url, file.target, file.size, file.sha256, file.licence, file.unpack]
        for file in plan.files
    ]
    data = json.dumps(files, separators=(",", ":"), ensure_ascii=False).encode()
    return hashlib.sha256(data).hexdigest()


def classify(error: BaseException) -> tuple[JobState, JobFailure] | None:
    """How a job ends after `error`; None for an error sci2audio did not expect."""
    if isinstance(error, JobCancelled | JobCancelledError | KeyboardInterrupt):
        return JobState.CANCELLED, JobFailure("cancelled", "the job was cancelled")
    if isinstance(error, OSError) and error.errno == errno.ENOSPC:
        return JobState.FAILED, JobFailure("disk-full", "not enough disk space; free some space")
    if isinstance(error, SettingsChangedError):  # #726: the person chooses (D-909)
        failure = JobFailure(
            "settings-changed", str(error), tuple(error.changes), (error.old, error.new)
        )
        return JobState.FAILED, failure
    # Audio wraps startup failures in JobError. Retain the typed cause without
    # inspecting engine messages or changing the error delivered to API clients.
    if isinstance(error, JobError) and isinstance(
        error.__cause__, EngineError | ModelNotFoundError
    ):
        return JobState.FAILED, JobFailure("job-failed", str(error), voice_load=True)
    for kind, types in _KINDS:
        if isinstance(error, types):
            return JobState.FAILED, JobFailure(kind, str(error))
    return None


# earlier entries win: the subclasses come before JobError
_KINDS: tuple[tuple[str, type[BaseException] | tuple[type[BaseException], ...]], ...] = (
    ("busy", JobBusyError),
    ("missing-chapters", MissingChaptersError),  # #725: chapters gone from the cache
    ("output-exists", OutputExistsError),
    ("chapters-differ", ChaptersDifferError),  # #2396: a Regenerate under another version
    ("unsupported-file", AppUnsupportedFileError),
    ("unreadable-text", UnreadableTextError),  # #442
    ("network", NetworkError),
    ("download-failed", DownloadError),
    ("voice-failed", EngineError),  # a preview the voice could not speak
    ("job-failed", JobError),
)
