"""The audio job: a file in, the audiobook out (#71, WI-02, WI-04, VA-04; closes #10).

file → script preparation (as the script job, in memory) → the voice speaks every
utterance of the chosen chapters into the working folder's chunk cache → output writes each
chapter's MP3 as soon as the chapter is spoken (#723), then the M4B when asked for and the
final read-along file → the job's records.

- Writes only the audiobook files into the output folder (D-154); the script and the
  report are the script job's.
- Resume (D-155, D-156): a chunk is cached under a key of its text, voice, speed and engine
  version; running the job again on the same working folder speaks only what is missing.
- Each chapter is playable as soon as it is spoken (#723, LW-01, `playable.py`): its files
  are put in place before the next chapter is spoken, recorded in `chapters.json` (named
  there before each rename) and told to the listener (`AudioProgress.ready`). A rerun or
  resume under the same settings takes its own whole chapters as they are (same
  fingerprint, same size and SHA-256), and replaces its own unfinished files without
  `overwrite`; a finished audiobook, or one made under other settings, still needs it.
  The job's own default writes no M4B (`JOB_OUTPUT`); the CLI and the web pass theirs.
- Pauses (D-116, D-157): the app gives every chunk one `Pause` kind; output turns kinds
  into seconds and opens every chapter with the chapter pause.
- Progress and the time estimate (D-159, D-380 to D-382, D-384, `estimate.py`) are
  measured on this run's own speech and chapter writes (#1061: a long chapter's files take
  minutes, told as saving at least every `SAVING_EVERY` seconds); cancel (D-160) by a
  `threading.Event`; one job per working folder (D-161).
- It never stops to ask (D-61 (3)): an utterance the voice fails on is left out and
  listed, five failures in a row stop the job (D-162). It fails with a `JobError` a person
  can act on, and nothing half-written, when it cannot go on (D-140): the existing
  audiobook without `overwrite` (checked before any speech, D-163), missing voice files,
  a full disk, a removed output folder, ffmpeg failing.
- The cover (D-313): the file's own cover image, written to the working folder as
  `cover.jpg` or `cover.png` and decoded once by ffmpeg before any speech, goes into every
  MP3 and the M4B; a GIF or WebP cover's first frame is converted to `cover.png` then
  (#134). A file without one, or a cover that cannot be read, decoded, converted or
  written, gives an audiobook without a cover, never a failed job; the job's result says
  why a cover the file declares was left out (`AudioJob.cover_dropped`, #1397).
"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import os
import threading
import time
import wave
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from sci2audio import __version__
from sci2audio.app.audiobook import PlayerError, bare_name, document_of, recorded_source_of
from sci2audio.app.chapter_match import chapters_to_make
from sci2audio.app.chapters import document_title, find_chapters, resolved, selected
from sci2audio.app.choices import CHOICES_FILE, ChoiceFile, stored_only
from sci2audio.app.chooser import Chooser, Decider, DeciderSource, Spending
from sci2audio.app.chunks import (
    cache_size,
    chunk_file,
    chunk_key,
    is_finished,
    mark_cache,
    remove_partials,
)
from sci2audio.app.estimate import Estimate
from sci2audio.app.files import write_bytes_atomically, write_text_atomically, write_texts
from sci2audio.app.job import (
    COVERS,
    JobCancelledError,
    JobError,
    OutputExistsError,
    Phase,
    UnreadableTextError,
    check_folders,
    check_readable,
    json_text,
    read_document,
)
from sci2audio.app.lock import HeldFolder, work_folder_lock
from sci2audio.app.personal import personal_data, recorded_personal
from sci2audio.app.playable import RECORD as CHAPTER_RECORD
from sci2audio.app.playable import (
    ChapterRecord,
    PlayableChapter,
    RecordedFile,
    ReplacedFile,
    read_record,
    write_record,
    write_spoken,
)
from sci2audio.app.readability import stop_message, unreadable
from sci2audio.app.replaced import delete_replaced, left_beside, read_anew, replaced_by
from sci2audio.app.report import Pages, document_language
from sci2audio.app.reuse import (
    BookVerdict,
    ChapterVerdict,
    MadeWith,
    PlannedChapter,
    judge_chapters,
    judge_existing_files,
    judge_whole_book,
    kept_files,
    reading_order,
)
from sci2audio.app.script import ScriptResult, prepare_script, speakable
from sci2audio.app.settings import JobSettings, record_form
from sci2audio.app.voice import VoiceSource
from sci2audio.core import AudioChunk, BlockKind, Document, Span
from sci2audio.core.export import to_data
from sci2audio.extraction import CoverDropped, DropReason
from sci2audio.extraction.epub import MAX_COVER
from sci2audio.output import (
    BookInfo,
    BookWriter,
    Chapter,
    ChunkAudioError,
    Ffmpeg,
    FfmpegError,
    FfmpegNotFoundError,
    OutputSettings,
    Pause,
    Spoken,
    Written,
    audiobook_targets,
    chapter_fingerprint,
    find_ffmpeg,
    read_readalong,
)
from sci2audio.output.ffmpeg import LOCAL_ONLY
from sci2audio.textprep import (
    BUILT_IN_STEPS,
    DEFAULT_MAX_CHARS,
    Category,
    TextStep,
    Utterance,
)
from sci2audio.textprep.acronyms import matching_entries
from sci2audio.textprep.personal import Abbreviation
from sci2audio.voices import (
    Engine,
    EngineError,
    EngineSession,
    ModelNotFoundError,
    speak_to_wav,
)

RECORD = "audio.json"
RECORD_FORMAT = "sci2audio-audio"
RECORD_VERSION = 1
DOCUMENT = "document.json"
COVER_NAMES = ("cover.jpg", "cover.png")  # the cover in the working folder (D-313)
# a GIF or WebP cover, written as `cover.gif` or `cover.webp` and converted to `cover.png`
# before any speech (#134)
CONVERTED_COVERS = (".gif", ".webp")
CONVERTING_COVER = ".cover.png.partial"
# each cover run decodes one frame of at most `MAX_COVER_PIXELS`, well under a second; a
# slow laptop's first ffmpeg start under a virus scanner can take seconds, and a run past
# this limit counts as a damaged cover (#1400)
COVER_SECONDS = 15.0
ESTIMATE_MIN_CHARACTERS = 1000  # measured before the first estimate (D-159, D-382)
WARM_UP_CALLS = 4  # the voice's first calls are slower; they are not measured (D-381)
FAILURES_IN_A_ROW = 5  # the voice is taken as broken after this many (D-162)
SAVING_EVERY = 1.0  # seconds between the events told while a chapter's files are written
# what the job writes unless told otherwise (#723): each chapter's MP3 as soon as it is
# spoken, and the read-along file; the whole book is built on request (#725)
JOB_OUTPUT = OutputSettings(m4b=False)


@dataclass(frozen=True)
class PlannedChunk:
    """One utterance the voice speaks: its chapter, cache key and the pause before it."""

    utterance: Utterance
    chapter: int  # index in the job's chapter list
    key: str
    pause: Pause

    @property
    def file(self) -> str:
        return chunk_file(self.key)


@dataclass(frozen=True)
class AudioPlan:
    """Every chunk of the chosen chapters in order, and the chosen chapters with nothing
    to say (they get no audio)."""

    chunks: tuple[PlannedChunk, ...]
    silent: tuple[int, ...]


@dataclass(frozen=True)
class SkippedUtterance:
    """An utterance the voice failed on: left out of the audiobook and listed (D-162)."""

    chapter: int
    span: Span
    page: int | None
    printed_page: str
    text: str
    error: str


@dataclass(frozen=True)
class AudioProgress:
    """What the audio job is doing; sent as each phase starts and after every chunk.

    `characters_*` count only what the voice speaks in this run (cached chunks are not
    spoken again). `seconds_left` is None while the speed is being measured (D-159).
    """

    phase: Phase
    chapter: int | None = None  # the chunk's chapter, index in the job's chapter list
    chapter_title: str = ""
    chapters: int = 0  # chapters with something to say
    # D-695: the chunk's chapter counted from 1 among those, in the order read, and
    # whether the chunk was that chapter's last (the next one starts the next chapter);
    # 0 and False outside the speaking phase's chunks
    chapter_number: int = 0
    chapter_done: bool = False
    # #1054: the chunk's chapter's own count, done (this chunk included) and in all, so a
    # page can show how far the chapter being spoken is; 0 outside the speaking phase's chunks
    chapter_chunks_done: int = 0
    chapter_chunks_total: int = 0
    chunks_done: int = 0
    chunks_total: int = 0
    reused: int = 0  # chunks found finished in the cache
    characters_done: int = 0
    characters_total: int = 0
    characters_per_second: float | None = None
    seconds_left: float | None = None
    page: int = 0  # reading a PDF: the page its reader started, counted from 1 (#343)
    pages: int = 0  # ... and the PDF's page count; 0 for other files and phases
    # #723: the chapter whose files just became playable, on the event sent right after
    # they are recorded (it repeats the chapter's last chunk event); and every playable
    # chapter so far, as indices in the job's chapter list, in the job's order
    ready: int | None = None
    playable: tuple[int, ...] = ()
    # #1061: while the files of the chapter whose last chunk was just spoken are written,
    # that chunk's event is told again with the share of its audio written so far (0 to 1)
    # and the time left; None on every other event
    saving: float | None = None
    # #1645: where the AI chooser stands, on the events of the choosing phase: the first
    # before its first request, then one after every reply
    ai: Spending | None = None


@dataclass(frozen=True)
class AudioJob:
    """What a finished audio job worked out and wrote."""

    result: ScriptResult
    written: Written
    spoken: int  # chunks the voice spoke in this run
    reused: int  # chunks taken from the cache (or spoken earlier in this run)
    skipped: tuple[SkippedUtterance, ...]
    duration: float  # seconds of the M4B timeline
    characters_per_second: float | None
    record: Path
    document_file: Path
    # what the AI chooser did and spent in this run (#1645); None when the job has it off
    ai: Spending | None = None
    # why the cover the file declares is not in the audiobook (#1397); None when it is, or
    # when the file declares none
    cover_dropped: CoverDropped | None = None
    # the old book's files that should have gone with it and could not be deleted (#2407)
    stayed: tuple[RecordedFile, ...] = ()
    # the old book's files no record says the chapters of, which stay beside the new one
    # because it does not make every chapter of the document (#2451)
    left: tuple[RecordedFile, ...] = ()


# ---- planning (pure) -----------------------------------------------------------------


def plan_audio(
    result: ScriptResult,
    *,
    engine: str,
    engine_version: str,
    voice: str,
    speed: float,
    letter_speed: float = 1.0,
) -> AudioPlan:
    """The chunks of the chosen chapters with their pause kinds (D-116, D-157):
    PARAGRAPH for the first chunk of another block (HEADING after a heading), SENTENCE for
    the next sentence of one block, CLAUSE where the length limit cut a sentence (#480), and
    at least PAUSE_EDIT after a `pause` edit. A chapter's first chunk gets the chapter pause
    from output, whatever its kind."""
    blocks = result.document.blocks
    chunks: list[PlannedChunk] = []
    silent: list[int] = []
    for chapter in result.chapters:
        if not chapter.selected:
            continue
        previous: int | None = None  # block of the previous spoken utterance
        pause_edit = False
        before = len(chunks)
        for utterance in chapter.utterances:
            if utterance.pause:
                pause_edit = True
                continue
            block = utterance.span.block
            if previous is None or block != previous:
                kind = (
                    Pause.HEADING
                    if previous is not None and blocks[previous].kind is BlockKind.HEADING
                    else Pause.PARAGRAPH
                )
            elif utterance.continues:
                kind = Pause.CLAUSE
            else:
                kind = Pause.SENTENCE
            if pause_edit:
                kind = Pause.strongest(Pause.PAUSE_EDIT, kind)
            key = chunk_key(
                utterance.text, voice, speed, engine, engine_version, letter_speed=letter_speed
            )
            chunks.append(PlannedChunk(utterance, chapter.chapter.index, key, kind))
            previous, pause_edit = block, False
        if len(chunks) == before:
            silent.append(chapter.chapter.index)
    return AudioPlan(tuple(chunks), tuple(silent))


def assemble(
    plan: AudioPlan,
    durations: dict[str, float],
    titles: dict[int, str],
) -> tuple[list[Chapter], list[Spoken]]:
    """Output's chapters and spoken chunks from the plan, leaving out every chunk without
    audio (a skipped utterance); its pause carries over to the next chunk, so a skipped
    paragraph start still gives the paragraph pause.

    A chunk `continues` the chunk before it when it and every skipped chunk between them go
    on with a cut sentence (#480): a skipped sentence start breaks the join. A chapter's
    first chunk continues nothing."""
    chapters: list[Chapter] = []
    spoken: list[Spoken] = []
    carried = Pause.NONE
    linked = False  # every chunk since the last one spoken went on with its sentence
    current: int | None = None
    for chunk in plan.chunks:
        if chunk.chapter != current:
            current, carried, linked = None, Pause.NONE, False
        linked = linked and chunk.utterance.continues
        if chunk.key not in durations:
            carried = Pause.strongest(carried, chunk.pause)
            continue
        if current is None:
            current = chunk.chapter
            chapters.append(Chapter(titles[chunk.chapter], len(spoken)))
        audio = AudioChunk(chunk.utterance.span, chunk.file, durations[chunk.key])
        pause = Pause.strongest(carried, chunk.pause)
        spoken.append(Spoken(audio, pause, chunk.utterance.text, linked))
        carried, linked = Pause.NONE, True
    return chapters, spoken


def book_info(document: Document) -> BookInfo:
    """The book's title, authors and language for the files' metadata (the cover is
    `write_cover`'s)."""
    return BookInfo(
        title=document_title(document),
        authors=tuple(a for a in document.content.metadata.authors if a.strip()),
        language=document.language or "en",
    )


def write_cover(source: Path, work: Path) -> Path | None:
    """The source's cover image written to the working folder, or None (D-313).

    None for a file type or file without a usable cover, and for a cover that cannot be
    read or written: a missing cover never stops a job. A cover left by an earlier run is
    removed first, so the audiobook never shows the cover of another file.
    """
    written = _write_cover(source, work)
    return written if isinstance(written, Path) else None


def _write_cover(source: Path, work: Path) -> Path | CoverDropped | None:
    """`write_cover`, with why a cover the file declares is left out (#1397)."""
    for name in (*COVER_NAMES, *(f"cover{s}" for s in CONVERTED_COVERS), CONVERTING_COVER):
        with contextlib.suppress(OSError):
            (work / name).unlink(missing_ok=True)
    find = COVERS.get(source.suffix.lower())
    if find is None:
        return None
    try:
        cover = find(source)
    except Exception:  # the cover functions give None on any damage; a bug must not stop the job
        return CoverDropped(DropReason.DAMAGED)
    if cover is None or isinstance(cover, CoverDropped):
        return cover
    target = work / f"cover{cover.suffix}"
    try:
        write_bytes_atomically(target, cover.data, overwrite=True)
    except OSError:
        return CoverDropped(DropReason.DAMAGED)
    return target


def usable_cover(cover: Path | None, exe: Path) -> Path | None:
    """`cover` if ffmpeg can decode it, else None and the file removed (D-313); a GIF or
    WebP converted to `cover.png` (#134).

    `Cover` checks only the first bytes; a damaged image behind a good signature would make
    ffmpeg refuse the first MP3 after all the speech. Decoding its first frame now, before
    any speech, finds that out in a fraction of a second.
    """
    if cover is None:
        return None
    used = _usable_cover(cover, exe)
    return used if isinstance(used, Path) else None


def job_cover(source: Path, work: Path, exe: Path) -> Path | CoverDropped | None:
    """The cover the audio job embeds (`write_cover`, then `usable_cover`), or why the one
    the file declares is left out (#1397); None for a file without one."""
    written = _write_cover(source, work)
    return _usable_cover(written, exe) if isinstance(written, Path) else written


def _usable_cover(cover: Path, exe: Path) -> Path | CoverDropped:
    if cover.suffix in CONVERTED_COVERS:
        return _converted_cover(cover, exe)
    try:
        Ffmpeg(exe, timeout=COVER_SECONDS).run(
            [*LOCAL_ONLY, "-i", str(cover), "-frames:v", "1", "-f", "null", "-"]
        )
    except (FfmpegError, OSError):
        with contextlib.suppress(OSError):
            cover.unlink(missing_ok=True)
        return CoverDropped(DropReason.DAMAGED)
    return cover


def _converted_cover(picture: Path, exe: Path) -> Path | CoverDropped:
    """`cover.png` made from the GIF or WebP `picture`'s first frame, or why not (#134,
    #1397); the picture is removed either way.

    Extraction cut the picture to its first frame and checked its pixel size, so ffmpeg
    decodes one frame of at most `MAX_COVER_PIXELS`. The PNG is written under another name
    first: a half-written `cover.png` would pass output's check of its first bytes."""
    target = picture.with_name("cover.png")
    partial = picture.with_name(CONVERTING_COVER)
    try:
        Ffmpeg(exe, timeout=COVER_SECONDS).run(
            [
                *LOCAL_ONLY,
                "-i",
                str(picture),
                "-map",
                "0:v:0",
                "-frames:v",
                "1",
                "-c:v",
                "png",
                "-f",
                "image2",
                "-update",
                "1",
                "-y",
                str(partial),
            ]
        )
        # a PNG can be far larger than the GIF or WebP it came from; covers stay within
        # the byte limit extraction holds them to
        if partial.stat().st_size > MAX_COVER:
            return CoverDropped(DropReason.TOO_LARGE)
        partial.replace(target)
    except (FfmpegError, OSError):
        return CoverDropped(DropReason.DAMAGED)
    finally:
        for left in (picture, partial):
            with contextlib.suppress(OSError):
                left.unlink(missing_ok=True)
    return target


def audiobook_files(
    out_folder: Path, book: BookInfo, titles: Sequence[str], settings: OutputSettings
) -> list[Path]:
    """The files `write_audiobook` writes for these chapters, named as it names them
    (`output.audiobook_targets`, a name the file system refuses retried, #493)."""
    named = audiobook_targets(out_folder, book.title, titles, settings)
    return [*named.mp3s, *([named.m4b] if named.m4b else []), *named.subtitles, named.readalong]


# ---- running -------------------------------------------------------------------------


@dataclass(frozen=True)
class _CancellableFfmpeg(Ffmpeg):
    """Runs the given ffmpeg, stopping the feed when the job is cancelled; output then
    removes its partial file (D-119)."""

    inner: Ffmpeg | None = None
    cancel: threading.Event | None = None

    def run(self, args: Sequence[str], feed: Iterable[bytes] = ()) -> str:
        runner = self.inner or Ffmpeg(self.exe)
        return runner.run(args, self._watched(feed))

    def _watched(self, feed: Iterable[bytes]) -> Iterator[bytes]:
        for piece in feed:
            _check_cancel(self.cancel)
            yield piece


def _check_cancel(cancel: threading.Event | None) -> None:
    if cancel is not None and cancel.is_set():
        raise JobCancelledError("the job was cancelled; finished parts are kept for a rerun")


@dataclass
class _Writing:
    """What writing the chapters' files costs, measured on this run's writes (#1061). A
    chapter's audio, and so its write, grows with its characters; the time left is the
    seconds per character written so far times the characters still to write."""

    clock: Callable[[], float]
    characters: dict[int, int]  # chapter -> the characters of every chunk of it
    left: set[int]  # chapters whose files are still to write
    measured_seconds: float = 0.0
    measured_characters: int = 0
    chapter: int | None = None  # the chapter being written
    started: float = 0.0
    share: float = 0.0  # of its audio fed to the encoder

    def start(self, chapter: int) -> None:
        self.left.discard(chapter)
        self.chapter, self.started, self.share = chapter, self.clock(), 0.0

    def finish(self) -> None:
        # a chapter taken as it is (its files from an earlier run) feeds nothing: it would
        # make writing look free
        if self.chapter is not None and self.share > 0:
            self.measured_seconds += self.clock() - self.started
            self.measured_characters += self.characters[self.chapter]
        self.chapter, self.share = None, 0.0

    def seconds_left(self) -> float:
        """0 until a write has been measured: the first estimate comes before the first
        chapter is written (D-159)."""
        seconds, characters = self.measured_seconds, float(self.measured_characters)
        to_write = float(sum(self.characters[c] for c in self.left))
        if self.chapter is not None:
            own = self.characters[self.chapter]
            to_write += own * (1 - self.share)
            if self.share > 0:
                seconds += self.clock() - self.started
                characters += own * self.share
        return seconds / characters * to_write if characters > 0 else 0.0


@dataclass
class _Speech:
    """The speaking phase's counters and the speed measurement (D-159)."""

    clock: Callable[[], float]
    chunks_total: int
    characters_total: int
    chapters: int
    last_of_chapter: dict[int, int]  # chapter -> index of its last chunk
    writing: _Writing
    chapter_chunks: dict[int, int] = field(default_factory=dict)  # chapter -> its chunks
    chapter_chunks_done: dict[int, int] = field(default_factory=dict)  # ... of them done
    chunks_done: int = 0
    reused: int = 0
    spoken: int = 0
    characters_done: int = 0
    estimate: Estimate = field(default_factory=Estimate)
    calls: int = 0  # voice calls that spoke a chunk in this run
    first_chapter: int | None = None  # chapter of the first chunk spoken in this run
    first_chapter_done: bool = False
    durations: dict[str, float] = field(default_factory=dict)
    failed: dict[str, str] = field(default_factory=dict)
    failures_in_a_row: int = 0
    marked: bool = False  # the cache's backup marks set after its first new chunk folder

    def speed(self) -> float | None:
        return self.estimate.speed()

    def seconds_left(self) -> float | None:
        """The cost model summed over the chunks still to speak (D-380, D-384), and the
        chapters' files still to write (#1061); None while the first chapter is spoken and
        until enough characters are measured (D-159, D-382)."""
        if (
            not self.first_chapter_done
            or self.estimate.measured_characters < ESTIMATE_MIN_CHARACTERS
        ):
            return None
        speaking = self.estimate.seconds_left()
        return None if speaking is None else speaking + self.writing.seconds_left()

    def progress(
        self, chunk: PlannedChunk, title: str, index: int, playable: tuple[int, ...]
    ) -> AudioProgress:
        """The progress after the chunk at `index` in the plan."""
        order = list(self.last_of_chapter)  # the chapters in the order their chunks come
        return AudioProgress(
            Phase.SPEAKING,
            chapter=chunk.chapter,
            chapter_title=title,
            chapters=self.chapters,
            chapter_number=order.index(chunk.chapter) + 1,
            chapter_done=self.last_of_chapter[chunk.chapter] == index,
            chapter_chunks_done=self.chapter_chunks_done.get(chunk.chapter, 0),
            chapter_chunks_total=self.chapter_chunks.get(chunk.chapter, 0),
            chunks_done=self.chunks_done,
            chunks_total=self.chunks_total,
            reused=self.reused,
            characters_done=self.characters_done,
            characters_total=self.characters_total,
            characters_per_second=self.speed(),
            seconds_left=self.seconds_left(),
            playable=playable,
        )


@dataclass
class _Saving:
    """Chapter `chapter`'s files being written after its last chunk's `event`: output tells
    how far the feed is, and the listener hears `event` again with the share written and
    the time left, at most `SAVING_EVERY` seconds apart (#1061)."""

    speech: _Speech
    chapter: int
    event: AudioProgress
    tell: Callable[[AudioProgress], None]
    told: float = 0.0

    def start(self) -> None:
        self.speech.writing.start(self.chapter)
        self.told = self.speech.clock()

    def fed(self, done: int, total: int) -> None:
        share = done / total if total else 1.0
        self.speech.writing.share = share
        now = self.speech.clock()
        if now - self.told >= SAVING_EVERY:
            self.told = now
            self.tell(self.now(saving=share))

    def finish(self) -> None:
        self.speech.writing.finish()

    def now(self, saving: float | None = None) -> AudioProgress:
        return replace(self.event, seconds_left=self.speech.seconds_left(), saving=saving)


def _cached_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as audio:
        return audio.getnframes() / audio.getframerate()


def run_audio_job(
    source: Path,
    settings: JobSettings,
    work: Path,
    *,
    voice: VoiceSource,
    output_settings: OutputSettings | None = None,
    overwrite: bool = False,
    keep_settings: bool = False,
    progress: Callable[[AudioProgress], None] | None = None,
    cancel: threading.Event | None = None,
    steps: Sequence[TextStep] = BUILT_IN_STEPS,
    max_chars: int = DEFAULT_MAX_CHARS,
    ffmpeg: Ffmpeg | None = None,
    clock: Callable[[], float] = time.perf_counter,
    decider: DeciderSource | None = None,
    held: HeldFolder | None = None,
    again: bool = False,
    earlier: Collection[RecordedFile] = (),
    personal: tuple[Abbreviation, ...] = (),
) -> AudioJob:
    """Turn `source` into an audiobook in the output folder; see the module docstring.

    `work` is the job's own working folder (made if missing; it holds the chunk cache and
    the records). Without `output_settings` the job writes the chapters' MP3s and the
    read-along file, no M4B (`JOB_OUTPUT`). Existing audiobook files are replaced only with
    `overwrite`, checked before any speech; the job's own files of an unfinished run are
    reused or replaced without it (#723).

    Chapters chosen beyond those the project has made are added to them (#726): the made
    ones are reused, only the new ones spoken. Made under other settings, the job raises
    SettingsChangedError before any speech, unless `keep_settings` (the new chapters are
    made with the settings the others were made with: only the chapter choice and the
    output folder are taken from `settings`) or `overwrite` (every chapter made anew).

    With the AI chooser on (`settings.ai`, #1645) the doubts of the text steps are settled
    before anything is planned or spoken: stored answers are taken, and a decider from
    `decider` is asked about the rest within `settings.ai_limit`. Without a source, a key
    or a limit, and whenever a request fails, the rules' readings stay and the job goes on.

    With `held`, the caller holds the working folder's lock already, across this job and
    the next (`convert --with-script`, #1294).

    With `again`, the job makes the working folder's audiobook again (a Regenerate, #2349):
    the chapters in `settings` are the ones that book was made with, by the indices the
    version that made it gave them. The job makes those chapters wherever this version finds
    them, or raises ChaptersDifferError before it writes anything (`chapters_to_make`, #2396).

    `earlier` are the files of this document's audiobook in the output folder that the caller
    noted when a version before 1.5.0 made it (the web's `project.json`, #2451). With no
    chapter record in `work` they are the old book's, replaced as `replaced.py` says.

    Raises JobError (or a subclass) when the job cannot go on; JobCancelledError when
    `cancel` is set. Only whole chapters are left.
    """
    tell: Callable[[AudioProgress], None] = progress or (lambda event: None)
    keep_settings = keep_settings and not overwrite
    if not keep_settings:
        _check_voice_name(settings, voice)
    check_readable(source)
    out_folder = (settings.output_folder or source.absolute().parent).absolute()
    check_folders((out_folder, work))
    _check_cancel(cancel)
    with work_folder_lock(work, held):
        record = found_record = read_record(work)

        def read(settings: JobSettings) -> Document:
            document = read_document(
                source,
                settings,
                lambda phase: tell(AudioProgress(phase)),
                pages=lambda page, pages: tell(
                    AudioProgress(Phase.READING, page=page, pages=pages)
                ),
                cancel=cancel,
            )
            # a PDF that is mostly glyph numbers is not voiced: nothing is spoken or
            # written (#442)
            found = unreadable(document.content)
            if found is not None and found.stops:
                raise UnreadableTextError(stop_message(source.name, found))
            return _named_as_made(document, found_record, out_folder)

        document = read(settings)
        if again:
            planned = chapters_to_make(work, record, settings.chapters, document)
            settings = replace(settings, chapters=planned)
        # the working folder's record is this book's, or another book's whose files are
        # its own and whose settings are never this book's (#726); replacing asks neither,
        # so a record whose book cannot be read is replaced, as its refusal says (#1572)
        same = (
            record is not None
            and not overwrite
            and _same_book(record, book_info(document), out_folder)
        )
        if keep_settings and same:
            assert record is not None  # noqa: S101 (same implies a record)
            given = settings
            personal = _kept_personal(record)
            settings, output_settings, steps = _kept(record, settings, output_settings, steps)
            _check_voice_name(settings, voice)
            if settings.language != given.language:  # the layout follows the language
                document = read(settings)
        elif keep_settings:
            _check_voice_name(settings, voice)
        settings = resolved(settings, document)
        # the person's choice of subtitles is a job setting (D-606); output writes them
        output_settings = replace(output_settings or JOB_OUTPUT, subtitles=settings.subtitles)
        # the voice follows the job's language (D-469), read as the Prepare page reads it
        # off the report (#1663); its files must be there (D-468)
        voice_id = voice.voice_for(settings.voice, document_language(document))
        if not voice.installed(voice_id):
            raise JobError(
                f"the voice is not set up: the files of voice {voice_id!r} (language "
                f"{voice.languages.get(voice_id, document.language)}) are not installed; "
                "run the voice download for that language"
            )
        book = book_info(document)
        personal = (
            ()
            if Category.ACRONYMS in settings.switched_off
            else matching_entries(document, personal)
        )
        made = MadeWith.for_run(settings, voice, voice_id, output_settings, book, personal)
        key = made.key
        chosen, ignored = selected(find_chapters(document), settings.chapters)
        order = reading_order(chosen)
        owned = record.owned(out_folder) if record is not None else set()
        whole = judge_whole_book(
            record,
            made,
            chosen,
            this_book=same,
            owned=owned,
            overwrite=overwrite,
            keep_settings=keep_settings,
            whole=False,
        )
        union = whole.chapters
        if union is not None:
            settings = replace(settings, chapters=union)
        tell(AudioProgress(Phase.TEXT_STEPS))
        # a finished audiobook with nothing to add is refused further down: asking for it
        # would be paid for and never heard
        asks = whole.verdict is not BookVerdict.FINISHED
        chooser = _chooser(settings, work, decider if asks else None, tell, cancel)
        result = prepare_script(
            document, settings, steps, max_chars, chooser=chooser, personal=personal
        )
        _check_cancel(cancel)  # a cancel while the decider was asked: its answers are kept
        # the union holds only chapters the document has: the numbers it does not have are
        # the person's choice, reported as in a fresh run (#810)
        result = replace(result, ignored_chapters=ignored)
        plan = plan_audio(
            result,
            engine=voice.engine_of(voice_id),
            engine_version=voice.version_of(voice_id),
            voice=voice_id,
            speed=settings.speed,
            letter_speed=settings.letter_speed,
        )
        if not plan.chunks:
            raise JobError("there is nothing to read in the chosen chapters")
        try:
            run = _CancellableFfmpeg(
                (ffmpeg or Ffmpeg(find_ffmpeg())).exe, inner=ffmpeg, cancel=cancel
            )
        except FfmpegNotFoundError as error:
            raise JobError(str(error)) from error
        cover = job_cover(source, work, run.exe)
        dropped = cover if isinstance(cover, CoverDropped) else None
        book = replace(book, cover=cover if isinstance(cover, Path) else None)
        book_plan = _BookPlan.of(plan, result, book, output_settings, order, max_chars)
        titles = book_plan.titles
        found_files = _check_targets(
            work, out_folder, book_plan, record, made, whole.verdict, owned, overwrite
        )
        _check_cancel(cancel)

        chapters = _Chapters(
            work,
            out_folder,
            book_plan,
            ChapterRecord(False, key, book_plan.order, order=order, made=made.raw),
            found_files,
            run,
            overwrite,
            tell,
            result.document,
            record if record is not None and _of_document(record, document, book, work) else None,
            _noted_earlier(work, document, earlier),
        )
        speech = _speak(
            plan,
            work,
            voice,
            voice_id,
            (settings.speed, settings.letter_speed),
            titles,
            tell,
            cancel,
            clock,
            chapters,
        )
        if not chapters.added:
            raise JobError("the voice could not speak any of the chosen chapters")

        tell(
            AudioProgress(Phase.ENCODING, chapters=len(chapters.added), playable=chapters.playable)
        )
        written = chapters.finish()
        skipped = _skipped(result, plan, speech)
        record = _record(result, settings, voice, voice_id, plan, speech, skipped, written, work)
        files = _write_records(work, result.document, record)
        stayed, left = chapters.delete_old_files(
            {c.chapter.index: c.chapter.title for c in result.chapters},
            {c.chapter.index for c in result.chapters if c.selected},
        )
        chapters.complete()
        tell(AudioProgress(Phase.DONE, chapters=len(chapters.added), playable=chapters.playable))
        return AudioJob(
            result=result,
            written=written,
            spoken=speech.spoken,
            reused=speech.reused,
            skipped=skipped,
            duration=record["duration"],
            characters_per_second=speech.speed(),
            record=files[0],
            document_file=files[1],
            ai=None if result.choosing is None else result.choosing.spending,
            cover_dropped=dropped,
            stayed=stayed,
            left=left,
        )


def _chooser(
    settings: JobSettings,
    work: Path,
    source: DeciderSource | None,
    tell: Callable[[AudioProgress], None],
    cancel: threading.Event | None,
) -> Chooser | None:
    """The audio job's chooser, None with the AI chooser off: the stored answers, and with
    a `source` that has a key and its client library a decider for the rest, kept to the
    job's limit. The choosing phase is told only when a request follows: the chooser's
    first figures say so."""
    if not settings.ai:
        return None
    sends: list[bool] = []

    def told(spending: Spending) -> None:
        if not sends:
            sends.append(spending.to_ask > 0 and not spending.stopped)
        if sends[0]:
            tell(AudioProgress(Phase.CHOOSING, ai=spending))

    return Chooser(
        settings.ai_model,
        ChoiceFile(work / CHOICES_FILE),
        _decider(source, settings.ai_model),
        limit=settings.ai_limit,
        tell=told,
        cancel=cancel,
    )


def _decider(source: DeciderSource | None, model: str) -> Decider | None:
    """The source's decider for `model`, or None when it has none to give: no key, no
    client library, or one that fails to load. The rules then decide, as without a key;
    a job never fails for the chooser."""
    if source is None:
        return None
    try:
        return source.make(model) if source.available() else None
    except Exception:
        return None


@dataclass(frozen=True)
class _BookPlan:
    """The chapters the job is to speak, in the order read, with their numbers in the book
    (counted from 1: the number in a chapter's file name and track tag, D-903), the book's
    chapter count and their chunks."""

    order: tuple[int, ...]  # job chapter indices
    titles: dict[int, str]
    chunks: dict[int, tuple[PlannedChunk, ...]]
    book: BookInfo
    settings: OutputSettings
    numbers: dict[int, int]
    count: int

    @classmethod
    def of(
        cls,
        plan: AudioPlan,
        result: ScriptResult,
        book: BookInfo,
        settings: OutputSettings,
        order: str,
        max_chars: int,
    ) -> _BookPlan:
        titles = {chapter.chapter.index: chapter.chapter.title for chapter in result.chapters}
        # D-903: in printed order a chapter is numbered by its place among the book's
        # chapters with something to say, so its files stay the same when others are added;
        # in an order the person chose (#119) by its place among the chosen
        if order == "book":
            places = speakable(result, max_chars)
        else:
            places = tuple(dict.fromkeys(chunk.chapter for chunk in plan.chunks))
        numbers = {index: n for n, index in enumerate(places, start=1)}
        count = len(places)
        chunks: dict[int, list[PlannedChunk]] = {}
        for chunk in plan.chunks:
            chunks.setdefault(chunk.chapter, []).append(chunk)
        return cls(
            tuple(chunks),
            titles,
            {index: tuple(c) for index, c in chunks.items()},
            book,
            settings,
            numbers,
            count,
        )

    def number(self, index: int) -> int:
        """Chapter `index`'s number in the book."""
        return self.numbers[index]

    def place(self, index: int) -> int:
        """Chapter `index`'s place among the job's chapters, counted from 1."""
        return self.order.index(index) + 1

    def planned_titles(self) -> list[str]:
        return [self.titles[index] for index in self.order]

    def planned_numbers(self) -> list[int]:
        return [self.numbers[index] for index in self.order]

    def targets(self, out_folder: Path) -> Written:
        return audiobook_targets(
            out_folder,
            self.book.title,
            self.planned_titles(),
            self.settings,
            self.planned_numbers(),
            self.count,
        )

    def chapter_files(self, out_folder: Path, index: int) -> set[str]:
        """The names of chapter `index`'s files: its MP3 and its subtitle pair."""
        return self._files(self.targets(out_folder), index)

    def planned(self, targets: Written) -> tuple[PlannedChapter, ...]:
        """Each chapter, in the order read, as the record is compared with it (`targets`:
        this plan's)."""
        return tuple(
            PlannedChapter(index, self.number(index), frozenset(self._files(targets, index)))
            for index in self.order
        )

    def _files(self, targets: Written, index: int) -> set[str]:
        place = self.place(index)
        if not targets.mp3s:
            return set()
        names = {targets.mp3s[place - 1].name}
        if self.settings.subtitles:
            names |= {p.name for p in targets.subtitles[2 * (place - 1) : 2 * place]}
        return names

    def fingerprints(self, work: Path, left_out: Collection[str]) -> Callable[[int], str | None]:
        """A chapter's fingerprint, its chunks timed from the cache without the chunks
        `left_out`; None when a chunk it times is not in the cache."""

        def fingerprint(index: int) -> str | None:
            keys = {c.key for c in self.chunks[index]} - set(left_out)
            try:
                spoken = self.spoken(work, index, keys)
            except (OSError, EOFError, wave.Error):
                return None
            return self.fingerprint(index, spoken)

        return fingerprint

    def spoken(self, work: Path, index: int, keys: Collection[str]) -> list[Spoken]:
        """Chapter `index`'s spoken chunks, timed from their cached files; `keys` the chunks
        with audio, all of which must be cached."""
        chunks = self.chunks[index]
        durations = {c.key: _cached_duration(work / c.file) for c in chunks if c.key in keys}
        _, spoken = assemble(AudioPlan(chunks, ()), durations, self.titles)
        return spoken

    def fingerprint(self, index: int, spoken: Sequence[Spoken]) -> str:
        return chapter_fingerprint(
            self.book,
            self.titles[index],
            self.number(index),
            self.count,
            spoken,
            self.settings,
        )


@dataclass(frozen=True)
class _Found:
    """What the output folder holds of this job before it starts: the chapters whose files
    it can take as they are, and the files that are its own to replace (#723)."""

    reuse: dict[int, PlayableChapter]
    keep: frozenset[str]
    record: ChapterRecord | None


def _check_voice_name(settings: JobSettings, voice: VoiceSource) -> None:
    if settings.voice and settings.voice not in voice.voices:
        raise JobError(f"there is no {voice.engine} voice {settings.voice!r}; choose another voice")


def _same_book(record: ChapterRecord, book: BookInfo, out_folder: Path) -> bool:
    """True if the chapter record is of this book (its title and authors). A version 1
    record keeps no book details, but its files carry the book's name, as this job's
    would: `<book> - NN <title>.mp3`, `<book>.readalong.json`, `<book>.m4b`."""
    same = MadeWith.of(record).same_book(book)
    if same is not None:
        return same
    named = audiobook_targets(out_folder, book.title, [book.title], OutputSettings())
    base = named.readalong.name.removesuffix(".readalong.json")
    files = [*record.book, *record.pending, *(f for c in record.chapters for f in c.files)]
    return any(
        f.name.startswith(f"{base} - ") or f.name in (named.readalong.name, f"{base}.m4b")
        for f in files
    )


def _named_as_made(document: Document, record: ChapterRecord | None, out_folder: Path) -> Document:
    """`document`, without the title page 1 prints where the record's book was made under the
    file's name, before that title was read (#2849): the book keeps its name, its files and
    its first chapter's title, so chapters can be added and made again."""
    if record is None or not document.title:
        return document
    earlier = replace(document, title="")
    try:
        return earlier if _same_book(record, book_info(earlier), out_folder) else document
    except OutputExistsError:  # book details no version can compare
        return document


def _of_document(record: ChapterRecord, document: Document, book: BookInfo, work: Path) -> bool:
    """True if the chapter record is of this very file, so that what it names is this
    document's to replace (#2407). `audio.json` beside it says so, whatever the title: a
    later version can read that otherwise. Without it a stopped run wrote the records, or
    was killed between them, so then the book's details must be the same too."""
    sha256 = document.content.source.sha256
    with contextlib.suppress(OSError, UnicodeDecodeError):
        source = recorded_source_of((work / RECORD).read_text(encoding="utf-8"))
        if source is not None:
            return source == sha256[:16]
    with contextlib.suppress(OSError, PlayerError):
        laid_out, _ = document_of((work / DOCUMENT).read_bytes())
        if laid_out.content.source.sha256 != sha256:
            return False
    try:
        return MadeWith.of(record).same_book(book) is True
    except OutputExistsError:
        return False


def _noted_earlier(
    work: Path, document: Document, files: Collection[RecordedFile]
) -> tuple[ReplacedFile, ...]:
    """`files`, noted of the book a version before 1.5.0 made (#2451), as the old book's
    files, holding chapters no record names. Only where the working folder has no chapter
    record at all: one it can't read may be a later version's, which knows its files better.
    And not where `audio.json` names another document. A name that is no bare file name is
    never followed out of the output folder."""
    if not files or os.path.lexists(work / CHAPTER_RECORD):
        return ()
    with contextlib.suppress(OSError, UnicodeDecodeError):
        source = recorded_source_of((work / RECORD).read_text(encoding="utf-8"))
        if source is not None and source != document.content.source.sha256[:16]:
            return ()
    return tuple(ReplacedFile(f) for f in dict.fromkeys(files) if bare_name(f.name))


def _kept_personal(record: ChapterRecord) -> tuple[Abbreviation, ...]:
    try:
        return recorded_personal(record.made or {})
    except ValueError as error:
        raise OutputExistsError("Cannot read the book's abbreviation choices") from error


def kept_personal(work: Path) -> tuple[Abbreviation, ...]:
    """The matching meanings stored with the chapters whose script is being finished."""
    record = read_record(work)
    return _kept_personal(record) if record is not None else ()


def kept_settings(work: Path, settings: JobSettings) -> JobSettings:
    """The settings the project's chapters were made with, read from the working folder's
    record (#783): only `settings`' chapter choice and output folder are kept from it. The
    settings as given if the project has no chapters; raises OutputExistsError if the
    record can't bring them back, as a job that keeps them does."""
    record = read_record(work)
    if record is None or not record.chapters:
        return settings
    kept, _, _ = _kept(record, settings, None, ())
    return kept


def kept_settings_or_own(work: Path, settings: JobSettings) -> JobSettings:
    """`settings` with the language, voice, categories switched off, plugins, footnote hints
    and acronym settings the project's chapters were made with, as far as the working
    folder's record holds them; never refuses (`MadeWith.kept_or_own`). What the web notes an
    audiobook is made with before its job ends (#726); the job itself keeps the settings with
    `kept_settings`' refusals."""
    record = read_record(work)
    if record is None or not record.chapters:
        return settings
    return MadeWith.of(record).kept_or_own(settings)


def finished_audiobook(
    source: Path,
    settings: JobSettings,
    work: Path,
    *,
    voice: VoiceSource,
    output_settings: OutputSettings | None = None,
    keep_settings: bool = False,
    progress: Callable[[Phase], None] = lambda phase: None,
    steps: Sequence[TextStep] = BUILT_IN_STEPS,
    max_chars: int = DEFAULT_MAX_CHARS,
    held: HeldFolder | None = None,
    personal: tuple[Abbreviation, ...] = (),
) -> tuple[int, ...] | None:
    """The chapters of the finished audiobook in place, in the order it reads them, when it
    is what this run would make: the record finished, this book's, made with the same
    settings, voice and output, every chosen chapter in it, every file it vouches for
    unchanged, and every chapter what this run's audio job would speak, as its fingerprint
    says (#1252). Otherwise None. Nothing is spoken and nothing is left in the output
    folder: `convert --with-script` asks this after its script phase was stopped, to write
    only the script (#115). Working out the audiobook's file names may try a name holding
    a code point newer than Unicode 3.2 by making and removing a hidden `.partial` file
    there (`audiobook_targets`, #493).

    Each chapter is judged as the audio job judges it (`judge_chapters`), with one
    difference: a sentence the voice could not speak, which the record lists as skipped,
    is left out of the chapter's timing, so the chapter is taken as it was made. The audio
    job leaves nothing out: a rerun tries such a sentence again and makes its chapter
    again (#1523). With `held`, the caller holds the working folder's lock already (#1294)."""
    with work_folder_lock(work, held):
        record = read_record(work)
        if record is None or not _finished_record(record):
            return None
        if keep_settings:
            personal = _kept_personal(record)
            settings, output_settings, steps = _kept(record, settings, output_settings, steps)
        out_folder = (settings.output_folder or source.absolute().parent).absolute()
        document = _named_as_made(read_document(source, settings, progress), record, out_folder)
        settings = resolved(settings, document)
        book = book_info(document)
        output_settings = replace(output_settings or JOB_OUTPUT, subtitles=settings.subtitles)
        voice_id = voice.voice_for(settings.voice, document_language(document))
        personal = (
            ()
            if Category.ACRONYMS in settings.switched_off
            else matching_entries(document, personal)
        )
        made = MadeWith.for_run(settings, voice, voice_id, output_settings, book, personal)
        chosen, _ = selected(find_chapters(document), settings.chapters)
        vouched = _vouched(record)
        this_book = _same_book(record, book, out_folder)
        # every file the record vouches for is taken as still the job's own until
        # `_vouches_for_its_files` has hashed them, the slowest step, so it comes last
        try:
            judged = judge_whole_book(
                record,
                made,
                chosen,
                this_book=this_book,
                owned=vouched,
                overwrite=False,
                keep_settings=keep_settings,
                whole=True,
            )
        except OutputExistsError:
            # not this run's audiobook; the audio job refuses it too, for the same reason
            # while a chapter of it is still the job's own, otherwise for its files in the way
            return None
        if judged.verdict is not BookVerdict.FINISHED:
            return None
        if not _vouches_for_its_files(record, vouched, out_folder):
            return None
        order = reading_order(chosen)
        settings = replace(settings, chapters=record.planned)
        # the audiobook was made with the answers stored then; asking is the audio job's
        result = prepare_script(
            document,
            settings,
            steps,
            max_chars,
            chooser=stored_only(settings, work),
            personal=personal,
        )
        voices = (voice, voice_id)
        job = (settings, output_settings)
        plan = _book_plan_as_made(source, work, result, book, voices, job, (order, max_chars))
        if plan is None or plan.order != record.planned:
            return None
        # the check has always read a chapter the record notes twice by its last entry;
        # only a hand writes two
        last = replace(record, chapters=tuple({c.index: c for c in record.chapters}.values()))
        chapters = judge_chapters(
            last,
            made,
            plan.planned(plan.targets(out_folder)),
            judged.verdict,
            owned=vouched,
            fingerprint=plan.fingerprints(work, _skipped_keys(work, plan)),
        )
        if any(c.verdict is not ChapterVerdict.TAKEN for c in chapters):
            return None
        return record.planned


def _finished_record(record: ChapterRecord) -> bool:
    """The finished check's first criterion: a finished audiobook whose record says what it
    was made with. A version 1 record is no such audiobook, answered before any settings are
    kept (#1524); the audio job refuses it only while a chapter of it is still the job's
    own, and otherwise refuses its files or makes the audiobook anew."""
    return record.complete and MadeWith.of(record).known


def _vouched(record: ChapterRecord) -> set[str]:
    """The names of every file the finished audiobook's record vouches for."""
    return {
        *(f.name for f in record.book),
        *(f.name for c in record.chapters for f in c.files),
        *(b.file.name for b in record.built),
    }


def _vouches_for_its_files(record: ChapterRecord, vouched: set[str], out_folder: Path) -> bool:
    """The finished check's own criterion that the audiobook is all there: it vouches for a
    file, and every file it vouches for is still in the output folder as recorded. A file
    no longer as recorded makes it not the audiobook this run would make."""
    return bool(vouched) and vouched <= record.owned(out_folder)


def _book_plan_as_made(
    source: Path,
    work: Path,
    result: ScriptResult,
    book: BookInfo,
    voices: tuple[VoiceSource, str],
    job: tuple[JobSettings, OutputSettings],
    plan_as: tuple[str, int],  # the order read, the longest chunk
) -> _BookPlan | None:
    """The plan the audio job would make of `result`, cover and all, for the finished
    check to judge each chapter by; None without ffmpeg."""
    voice, voice_id = voices
    settings, output_settings = job
    order, max_chars = plan_as
    plan = plan_audio(
        result,
        engine=voice.engine_of(voice_id),
        engine_version=voice.version_of(voice_id),
        voice=voice_id,
        speed=settings.speed,
        letter_speed=settings.letter_speed,
    )
    try:
        exe = find_ffmpeg()
    except FfmpegNotFoundError:
        return None  # the audio job stops with that error itself
    # the cover goes into the fingerprint; the audio job writes it to the working folder
    # the same way before it checks the files in place
    book = replace(book, cover=usable_cover(write_cover(source, work), exe))
    return _BookPlan.of(plan, result, book, output_settings, order, max_chars)


def _skipped_keys(work: Path, plan: _BookPlan) -> set[str]:
    """The keys of the planned chunks the finished audiobook's record lists as skipped
    (D-162): the same chapter, span and text. None of them when the record can't be read, so
    every chunk is then looked for in the cache."""
    try:
        data = json.loads((work / RECORD).read_text(encoding="utf-8"))
        listed = {
            (int(s["chapter"]), int(s["block"]), int(s["start"]), int(s["end"]), str(s["text"]))
            for s in data.get("skipped", [])
        }
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return set()
    return {
        chunk.key
        for chunks in plan.chunks.values()
        for chunk in chunks
        if (
            chunk.chapter,
            chunk.utterance.span.block,
            chunk.utterance.span.start,
            chunk.utterance.span.end,
            chunk.utterance.text,
        )
        in listed
    }


def _kept(
    record: ChapterRecord | None,
    settings: JobSettings,
    output_settings: OutputSettings | None,
    steps: Sequence[TextStep],
) -> tuple[JobSettings, OutputSettings | None, Sequence[TextStep]]:
    """The settings the project's chapters were made with, for a job that keeps them
    (#726): only the chapter choice and the output folder are this job's. A project with
    no chapters made keeps nothing: the job's own settings."""
    if record is None or not record.chapters:
        return settings, output_settings, steps
    kept, kept_output = MadeWith.of(record).kept_settings(settings)
    if not kept.plugins:  # as the runner leaves them out (#667)
        steps = tuple(step for step in steps if getattr(step, "plugin", None) is None)
    return kept, kept_output, steps


def _check_targets(
    work: Path,
    out_folder: Path,
    plan: _BookPlan,
    record: ChapterRecord | None,
    made: MadeWith,
    verdict: BookVerdict,
    owned: Collection[str],
    overwrite: bool,
) -> _Found:
    """Refuse, before any speech, to replace files that are not the job's own without
    `overwrite`, and find the chapters the job takes as they are (#723): the judgements
    say which (`kept_files`, `judge_existing_files`, `judge_chapters`); this reads the
    output folder and the chunk cache for them. A chapter with a sentence the voice could
    not speak is never taken: that sentence is in no cache, and the voice tries it again
    (#1523)."""
    kept = kept_files(record, made, verdict, owned)
    targets = plan.targets(out_folder)
    if not overwrite:
        paths = [*targets.mp3s, *([targets.m4b] if targets.m4b else []), *targets.subtitles]
        paths.append(targets.readalong)
        existing = {p.name for p in paths if p.exists()}
        judge_existing_files([p.name for p in paths], existing, kept)
    judged = judge_chapters(
        record,
        made,
        plan.planned(targets),
        verdict,
        owned=kept,
        fingerprint=plan.fingerprints(work, ()),
    )
    reuse = {c.index: c.earlier for c in judged if c.earlier is not None}
    same = record is not None and record.settings == made.key
    return _Found(reuse, kept, record if same else None)


def _standing(work: Path, out_folder: Path, plan: _BookPlan, found: _Found) -> tuple[int, ...]:
    """The chapters playable before this run puts its first file in place (#1065): the
    ones it takes as they are, in its order, if the earlier run's book still stands whole.
    Until then the Listen page plays that book, and only as a whole: every file its record
    names, as recorded, with this book's read-along file among them (and its `audio.json`
    once it was finished). Otherwise none, so the job never reports a chapter the page
    cannot open."""
    old = found.record
    if old is None or not found.reuse:
        return ()
    files = [*old.book, *(f for c in old.chapters for f in c.files)]
    readalong = plan.targets(out_folder).readalong.name
    if (
        not all(c.files for c in old.chapters)
        or not all(f.name in found.keep for f in files)
        or readalong not in {f.name for f in old.book}
        or (old.complete and not (work / RECORD).is_file())
    ):
        return ()
    return tuple(index for index in plan.order if index in found.reuse)


class _Chapters:
    """Writes each chapter's files as soon as its last chunk is spoken, and keeps the
    chapter record (`playable.py`) one step ahead of the files (#723).

    When the old records go (#1070). While the earlier run's book stands whole
    (`standing`), a job not told to replace it (`overwrite`) lets the chapters it takes
    as they are wait (`waiting`) until the first chapter that must be written is spoken,
    or until `finish` when none must be. Until then it changes nothing in the output
    folder or the records: `chapters.json`, the read-along file, `audio.json` and
    `document.json` stay the earlier run's, so the Listen page plays the chapters made
    before and after an added one. That is safe because `standing` holds only when every
    file those records name is still there as recorded (same size and SHA-256): they
    vouch for no file this run has replaced. Meanwhile only new chunks go into the cache,
    which no record names, and a stop leaves the earlier book as it was. Then `_writer`,
    before any file of this run is put in place: `audio.json` and `document.json` are
    removed (D-119), the new document is written, `chapters.json` is replaced by this
    run's record (no chapter yet, the earlier files pending as the job's own), and the
    writer removes the old read-along file; the waiting chapters are added again in
    order, then the chapter just spoken. Otherwise, and for a replace (a paused one
    resumes as a replace, D-733), the writer starts at the first chapter done, as
    before."""

    def __init__(
        self,
        work: Path,
        out_folder: Path,
        plan: _BookPlan,
        record: ChapterRecord,
        found: _Found,
        ffmpeg: _CancellableFfmpeg,
        overwrite: bool,
        tell: Callable[[AudioProgress], None],
        document: Document,
        replaces: ChapterRecord | None,
        earlier: tuple[ReplacedFile, ...] = (),
    ) -> None:
        self.work = work
        self.document = document
        self.out_folder = out_folder
        self.plan = plan
        self.found = found
        self.ffmpeg = ffmpeg
        self.overwrite = overwrite
        self.tell = tell
        self.record = record
        self.replaces = replaces  # the earlier record of this document, if there is one
        self.earlier = earlier  # without one, the files noted of a book before 1.5.0 (#2451)
        self.writer: BookWriter | None = None
        self.added: list[int] = []
        self.rates: set[int] = set()
        self.in_book = False  # writing the book's files (the M4B and its subtitles)
        self.placing: set[str] = set()  # book files vouched for, maybe not yet in place
        self.standing = _standing(work, out_folder, plan, found)
        self.waiting: list[tuple[int, list[Spoken], str]] = []  # index, chunks, fingerprint

    @property
    def playable(self) -> tuple[int, ...]:
        if self.writer is None:
            return self.standing
        return tuple(c.index for c in self.record.chapters)

    def done(self, index: int, keys: Collection[str], saving: _Saving) -> None:
        """Chapter `index` is spoken (`keys`: its chunks with audio): write its files, record
        them and tell the listener, while writing too (`saving`)."""
        saving.start()
        try:
            spoken = self.plan.spoken(self.work, index, keys)
        except (OSError, EOFError, wave.Error) as error:
            raise JobError("a cached audio chunk became unreadable") from error
        if not spoken:
            saving.finish()
            return  # the voice failed on every sentence: the chapter gets no file (D-162)
        self._check_rates(spoken)
        fingerprint = self.plan.fingerprint(index, spoken)
        reused = self.found.reuse.get(index)
        written = reused is not None and reused.fingerprint == fingerprint
        if written and self.writer is None and not self.overwrite and index in self.standing:
            self.waiting.append((index, spoken, fingerprint))
        else:
            self._add(index, spoken, fingerprint, written, saving.fed)
        self.added.append(index)
        saving.finish()
        self.tell(dataclasses.replace(saving.now(), ready=index, playable=self.playable))

    def _add(
        self,
        index: int,
        spoken: list[Spoken],
        fingerprint: str,
        written: bool,
        progress: Callable[[int, int], None] | None,
    ) -> None:
        """Write chapter `index`'s files (`written`: take them as they are) and record it."""
        reused = self.found.reuse.get(index)
        try:
            writer = self._writer()
            # the chunk list the whole book is built from later (#725), before the files
            spoken_sha = write_spoken(self.work, index, spoken)
            writer.add(self.plan.place(index), spoken, written=written, progress=progress)
        except Exception as error:
            raise _encode_error(error, self.out_folder) from error
        if written and reused is not None:
            files = reused.files
        else:
            files = tuple(self.record.newest_pending().values())
        names = self.plan.chapter_files(self.out_folder, index)
        chapter = PlayableChapter(
            index,
            self.plan.titles[index],
            self.plan.number(index),
            fingerprint,
            tuple(f for f in files if f.name in names),
            spoken_sha,
        )
        self._save(self._placed(self.record.with_chapter(chapter)))

    def finish(self) -> Written:
        """The M4B and the book's subtitles when asked for, and the final read-along file."""
        try:
            writer = self._writer()  # the chapters still waiting are added first
            self.in_book = True
            return writer.finish()
        except Exception as error:
            raise _encode_error(error, self.out_folder) from error

    def delete_old_files(
        self, titles: dict[int, str], made: Collection[int]
    ) -> tuple[tuple[RecordedFile, ...], tuple[RecordedFile, ...]]:
        """Delete the files of the book this one replaces (`replaced.py`) and give those that
        could not be deleted, and those that stay because no record says what they hold and
        not every chapter is made. `titles` are the document's chapters, `made` the chosen
        ones. With a chapter the voice could not speak at all the book is not whole, and
        every old file stays. The record keeps the files still there for the next run."""
        self.record = self._placed(self.record)
        if len(self.added) < len(self.plan.order):
            return (), ()
        replaced = self.record.replaced
        anew = read_anew(replaced, titles, made)
        going = [r.file for r in anew]
        unknown = [r.file for r in replaced if r.holds is None and r not in anew]
        left = left_beside(unknown, self.record, self.out_folder)
        stayed = delete_replaced(going, self.record, self.out_folder)
        own = {f.name for f in self.record.files}
        done = set(going) - set(stayed)
        self.record = replace(
            self.record,
            replaced=tuple(r for r in replaced if r.file not in done and r.file.name not in own),
            pending=tuple(f for f in self.record.pending if f not in done),
        )
        return stayed, left

    def complete(self) -> None:
        self._save(dataclasses.replace(self._placed(self.record), complete=True))

    def _placed(self, record: ChapterRecord) -> ChapterRecord:
        """`record` once the book's files vouched for since the last step are in place."""
        record = record.with_book_files(self.placing)
        self.placing = set()
        return record

    def _writer(self) -> BookWriter:
        if self.writer is None:
            # the old records vouch for a finished audiobook (D-119): they go before the
            # first file of this run is put in place. The new laid-out document comes now,
            # so a page can read along in the chapters as they become playable (#724)
            _remove_old_records(self.work)
            _write_document(self.work, self.document)
            base = self.record
            if self.found.record is not None:  # an earlier run's files stay ours
                old = self.found.record
                kept = [*old.book, *old.pending, *(f for c in old.chapters for f in c.files)]
                for file in kept:
                    if file.name in self.found.keep:
                        base = base.with_pending(file)
                # a whole-book file built from its chapters stays the project's (#725)
                base = replace(
                    base, built=tuple(b for b in old.built if b.file.name in self.found.keep)
                )
            if self.replaces is not None:  # known until the new book is whole, over a stop too
                base = replace(base, replaced=replaced_by(self.replaces, self.out_folder))
            elif self.earlier:
                there = (r for r in self.earlier if os.path.lexists(self.out_folder / r.file.name))
                base = replace(base, replaced=tuple(there))
            self._save(base)
            try:
                self.out_folder.mkdir(parents=True, exist_ok=True)
            except OSError as error:
                raise _encode_error(error, self.out_folder) from error
            self.writer = BookWriter(
                self.work,
                self.out_folder,
                self.plan.book,
                self.plan.planned_titles(),
                self.plan.settings,
                ffmpeg=self.ffmpeg,
                overwrite=self.overwrite,
                keep=[self.out_folder / name for name in self.found.keep],
                vouch=self._vouch,
                numbers=self.plan.planned_numbers(),
                count=self.plan.count,
                pages=self.document.page_starts(),
            )
            waiting, self.waiting = self.waiting, []
            for index, spoken, fingerprint in waiting:
                self._add(index, spoken, fingerprint, True, None)
        return self.writer

    def _vouch(self, target: Path, size: int, sha256: str) -> None:
        file = RecordedFile(target.name, size, sha256)
        assert self.writer is not None  # noqa: S101 (output vouches while writing)
        # the record keeps the entry for the file now in place until the step is done:
        # a stop before the rename leaves that file, which a rerun must still take as its own
        if self.in_book or target.name == self.writer.targets.readalong.name:
            self.placing.add(target.name)
        self._save(self.record.with_pending(file))

    def _save(self, record: ChapterRecord) -> None:
        try:
            write_record(self.work, record)
        except OSError as error:
            raise JobError(
                f"could not write the job's chapter record: {error.strerror or error}"
            ) from error
        self.record = record

    def _check_rates(self, spoken: Sequence[Spoken]) -> None:
        """All chunks at one sample rate (D-117). They are, unless the cache holds chunks
        of an engine that changed its rate without changing its version; then cleaning
        helps, and a plain rerun would only fail the same way."""
        for file in dict.fromkeys(s.chunk.file for s in spoken):
            try:
                with wave.open(str(self.work / file), "rb") as audio:
                    self.rates.add(audio.getframerate())
            except (OSError, EOFError, wave.Error):
                continue  # output names a missing or broken chunk itself
        if len(self.rates) > 1:
            raise JobError(
                "the working folder holds audio at different sample rates "
                f"({sorted(self.rates)} Hz); remove its chunks (clean the working folder) "
                "and run the job again"
            )


def _speak(
    plan: AudioPlan,
    work: Path,
    voice: VoiceSource,
    voice_id: str,
    speeds: tuple[float, float],  # the speed and the letter speed (#295)
    titles: dict[int, str],
    tell: Callable[[AudioProgress], None],
    cancel: threading.Event | None,
    clock: Callable[[], float],
    chapters: _Chapters,
) -> _Speech:
    """Speak every chunk not yet in the cache, and have each chapter written as soon as its
    last chunk is done; the engine is made only if a chunk is missing."""
    try:
        remove_partials(work)
        needed: dict[str, int] = {}  # key -> characters, in order
        for chunk in plan.chunks:
            if chunk.key not in needed and not is_finished(work / chunk.file):
                needed[chunk.key] = len(chunk.utterance.text)
    except OSError as error:
        raise JobError(f"could not read the working folder: {error.strerror or error}") from error
    mark_cache(work)  # a cache from before #531, or moved without its marks
    last_of_chapter = {chunk.chapter: index for index, chunk in enumerate(plan.chunks)}
    weights: Counter[int] = Counter()  # chapter -> its characters, cached chunks too
    for chunk in plan.chunks:
        weights[chunk.chapter] += len(chunk.utterance.text)
    speech = _Speech(
        clock=clock,
        chunks_total=len(plan.chunks),
        characters_total=sum(needed.values()),
        chapters=len(last_of_chapter),
        last_of_chapter=last_of_chapter,
        # a chapter taken as it is is not written again
        writing=_Writing(clock, dict(weights), set(last_of_chapter) - set(chapters.found.reuse)),
        chapter_chunks=dict(Counter(chunk.chapter for chunk in plan.chunks)),
    )
    for characters in needed.values():
        speech.estimate.expect(characters)
    engine: Engine | None = None
    session: EngineSession | None = None
    try:
        if needed:
            tell(
                AudioProgress(
                    Phase.LOADING_VOICE, chapters=speech.chapters, playable=chapters.playable
                )
            )
            engine, session = _load(voice)
        tell(
            AudioProgress(
                Phase.SPEAKING,
                chapters=speech.chapters,
                chunks_total=speech.chunks_total,
                characters_total=speech.characters_total,
                playable=chapters.playable,
            )
        )
        for index, chunk in enumerate(plan.chunks):
            _check_cancel(cancel)
            _one(chunk, work, needed, session, voice_id, speeds, speech)
            speech.chunks_done += 1
            done = speech.chapter_chunks_done
            done[chunk.chapter] = done.get(chunk.chapter, 0) + 1
            if speech.first_chapter is not None and index == last_of_chapter[speech.first_chapter]:
                speech.first_chapter_done = True
            event = speech.progress(chunk, titles[chunk.chapter], index, chapters.playable)
            tell(event)
            if event.chapter_done:
                saving = _Saving(speech, chunk.chapter, event, tell)
                chapters.done(chunk.chapter, speech.durations.keys(), saving)
    finally:
        if session is not None:
            session.dispose()
        if engine is not None:
            voice.release(engine)
    return speech


def _load(voice: VoiceSource) -> tuple[Engine, EngineSession]:
    try:
        engine = voice.make()
    except ModelNotFoundError as error:
        raise JobError(f"the voice is not set up: {error}") from error
    except EngineError as error:
        raise JobError(f"the voice could not be loaded: {error}") from error
    try:
        return engine, engine.createSession()
    except EngineError as error:
        voice.release(engine)
        raise JobError(f"the voice could not be started: {error}") from error


def _one(
    chunk: PlannedChunk,
    work: Path,
    needed: dict[str, int],
    session: EngineSession | None,
    voice_id: str,
    speeds: tuple[float, float],
    speech: _Speech,
) -> None:
    """Speak one chunk, or take it from the cache or from earlier in this run."""
    key, path = chunk.key, work / chunk.file
    if key in speech.durations or key in speech.failed:
        speech.reused += key in speech.durations
        return
    if key not in needed:
        try:
            speech.durations[key] = _cached_duration(path)
        except (OSError, EOFError, wave.Error) as error:
            raise JobError(f"a cached audio chunk became unreadable: {path.name}") from error
        speech.reused += 1
        return
    assert session is not None  # noqa: S101 (made whenever a chunk is needed)
    text = chunk.utterance.text
    started = speech.clock()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not speech.marked:
            mark_cache(work)
            speech.marked = True
        speed, letter_speed = speeds
        seconds = speak_to_wav(
            session, text, voice_id, path, speed=speed, letter_speed=letter_speed
        )
    except ModelNotFoundError as error:
        raise JobError(f"the voice is not set up: {error}") from error
    except EngineError as error:
        speech.failed[key] = str(error) or type(error).__name__
        speech.characters_done += len(text)
        speech.estimate.done(len(text))
        speech.failures_in_a_row += 1
        if speech.failures_in_a_row >= FAILURES_IN_A_ROW:
            raise JobError(
                f"the voice failed on {FAILURES_IN_A_ROW} sentences in a row, the last "
                f"with: {error}; the sentences spoken so far are kept for a rerun"
            ) from error
        return
    except OSError as error:
        raise JobError(
            f"could not write the voice's audio: {error.strerror or error}; "
            "the sentences spoken so far are kept for a rerun"
        ) from error
    elapsed = speech.clock() - started
    speech.durations[key] = seconds
    speech.spoken += 1
    speech.failures_in_a_row = 0
    speech.characters_done += len(text)
    speech.estimate.done(len(text))
    if speech.first_chapter is None:
        speech.first_chapter = chunk.chapter
    speech.calls += 1
    if speech.calls > WARM_UP_CALLS:  # the first calls warm the voice up (D-381)
        speech.estimate.measure(len(text), elapsed)


def _encode_error(error: Exception, out_folder: Path) -> Exception:
    """The JobError a person can act on for an error while writing the audiobook."""
    if isinstance(error, JobError):
        return error
    if isinstance(error, FileExistsError):
        return OutputExistsError(f"{error}; choose to replace them")
    if isinstance(error, ChunkAudioError):
        return JobError(f"{error}; run the job again to speak it anew")
    if isinstance(error, FfmpegError | OSError):
        if not out_folder.is_dir():
            return JobError(
                f"the output folder {out_folder.name} was removed during the run; "
                "the spoken audio is kept, run the job again"
            )
        if isinstance(error, FfmpegError):
            return JobError(f"could not write the audiobook: {error}")
        where = Path(str(error.filename)).name if error.filename else "the audiobook"
        return JobError(f"could not write {where}: {error.strerror or error}")
    return error


def _skipped(
    result: ScriptResult, plan: AudioPlan, speech: _Speech
) -> tuple[SkippedUtterance, ...]:
    pages = Pages(result.document)
    out = []
    for chunk in plan.chunks:
        if chunk.key in speech.failed:
            where = pages.where(chunk.utterance.span)
            out.append(
                SkippedUtterance(
                    chapter=chunk.chapter,
                    span=chunk.utterance.span,
                    page=where.page,
                    printed_page=where.printed_page,
                    text=chunk.utterance.text,
                    error=speech.failed[chunk.key],
                )
            )
    return tuple(out)


def _record(
    result: ScriptResult,
    settings: JobSettings,
    voice: VoiceSource,
    voice_id: str,
    plan: AudioPlan,
    speech: _Speech,
    skipped: tuple[SkippedUtterance, ...],
    written: Written,
    work: Path,
) -> dict[str, Any]:
    """`audio.json` (format "sci2audio-audio", version 1, D-165)."""
    source = result.document.content.source
    times = read_readalong(written.readalong)
    seconds = {}
    spoken = [chunk.chapter for chunk in plan.chunks if chunk.key in speech.durations]
    spoken_chapters = list(dict.fromkeys(spoken))
    for index, chapter in zip(spoken_chapters, times.chapters, strict=True):
        seconds[index] = round(chapter.end - chapter.start, 3)
    counts: dict[int, int] = {}
    for chunk in plan.chunks:
        if chunk.key in speech.durations:
            counts[chunk.chapter] = counts.get(chunk.chapter, 0) + 1
    speed = speech.speed()
    return {
        "format": RECORD_FORMAT,
        "version": RECORD_VERSION,
        "sci2audio": __version__,
        "source": {"name": source.name, "format": str(source.format), "sha256": source.sha256},
        "settings": record_form(settings),
        **personal_data(result.context.personal),
        "engine": voice.engine_of(voice_id),
        "engine_version": voice.version_of(voice_id),
        "voice": voice_id,
        "speed": settings.speed,
        "duration": times.duration,
        "chapters": [
            {
                "index": chapter.chapter.index,
                "title": chapter.chapter.title,
                "selected": chapter.selected,
                "chunks": counts.get(chapter.chapter.index, 0),
                "seconds": seconds.get(chapter.chapter.index, 0.0),
            }
            for chapter in result.chapters
        ],
        "chunks": {
            "total": len(plan.chunks),
            "spoken": speech.spoken,
            "reused": speech.reused,
            "skipped": len(skipped),
        },
        "skipped": [
            {
                "chapter": item.chapter,
                "block": item.span.block,
                "start": item.span.start,
                "end": item.span.end,
                "page": item.page,
                "printed_page": item.printed_page,
                "text": item.text,
                "error": item.error,
            }
            for item in skipped
        ],
        "characters_per_second": None if speed is None else round(speed, 1),
        "cache_bytes": cache_size(work),
        "files": {
            "m4b": written.m4b.name if written.m4b else None,
            "mp3": [path.name for path in written.mp3s],
            "readalong": written.readalong.name,
            "subtitles": [path.name for path in written.subtitles],
        },
        # the plugins that made the script (#669); none: no key, so records read as before
        **(
            {
                "plugins": [
                    {"step": p.step, "distribution": p.distribution, "version": p.version}
                    for p in result.run.plugins
                ]
            }
            if result.run.plugins
            else {}
        ),
        # what the AI chooser did and spent (#1645); off: no key, so records read as before
        **(
            {"ai": dataclasses.asdict(result.choosing.spending)}
            if result.choosing is not None
            else {}
        ),
    }


def _remove_old_records(work: Path) -> None:
    """The records vouch for the audiobook: an old one must not outlive a rerun that fails
    while it replaces the files (as output does with its read-along file, D-119)."""
    try:
        (work / RECORD).unlink(missing_ok=True)
        (work / DOCUMENT).unlink(missing_ok=True)
    except OSError as error:
        raise JobError(
            f"could not replace the job's record in the working folder: {error.strerror or error}"
        ) from error


def _write_document(work: Path, document: Document) -> None:
    """`document.json` on its own, ahead of `audio.json` (#724)."""
    try:
        write_text_atomically(work / DOCUMENT, json_text(to_data(document)), overwrite=True)
    except OSError as error:
        raise JobError(
            f"could not write the job's record in the working folder: {error.strerror or error}"
        ) from error


def _write_records(work: Path, document: Document, record: dict[str, Any]) -> tuple[Path, Path]:
    """`audio.json` and `document.json` (the laid-out document, for the player, #78)."""
    files = (work / RECORD, work / DOCUMENT)
    try:
        write_texts(
            {files[1]: json_text(to_data(document)), files[0]: json_text(record)},
            overwrite=True,
        )
    except OSError as error:
        raise JobError(
            f"the audiobook is written, but its record could not be: {error.strerror or error}"
        ) from error
    return files
