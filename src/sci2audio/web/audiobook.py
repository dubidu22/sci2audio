"""The audiobook of a document, now, as the web asks it (#1532, #1534, #1539): one object for
each document in each request.

A page, a route or a job thread gets one `Audiobook` and reads plain fields off it. What
they say is the app's judgement of the app's own records (`app.audiobook`, where the
audiobook state, what plays, the chapter states, the stamps and today's four answers are
worked out); this module adds what only the web knows: where to look and what the web's own
records say.

Where the audiobook may be follows D-295, D-749 and D-750 (archived in
`governance/kb/decision-log.md`): the web keeps a small record of its own, `audiobook.json`,
checked before use; the candidate folders are, in this order, the folder it records, the
project's own audiobook folders newest first (`project.json`), the saved output folder and
the server's default; an audiobook the command line made is looked for only in the one
folder given. A folder is specific to the machine, so it is the web's record that keeps it,
never the app's (D-295); the app's records are judged in `app`.

What is remembered: within one request, each record and each file at most once (the app's
`Disk` and the web's records, owned by the request's `Audiobooks`); across requests only
file digests and parsed read-along files, by file version (`FileMemory`, held by the
server's state). An object reads its records when it is made, so it does not see a write
made after that: a job thread builds a fresh one after a write (`audiobook_of`).

The last two sections write: the web's own record, `audiobook.json`, at the two moments an
audio job writes it (while it runs, and once it is done, when a listening position kept in
another audiobook is forgotten), so that reading and writing it are in one place; and the
listening position over a Regenerate, kept in `regenerate.json` while the book is replaced
and moved into the new one at the end (#2350).
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import Depends, Request

from sci2audio import __version__
from sci2audio.app import JobSettings, VoiceSource, find_chapters
from sci2audio.app import audiobook as app
from sci2audio.app.audiobook import (
    AUDIO_RECORD,
    DOCUMENT_RECORD,
    Bounds,
    Current,
    Disk,
    Located,
    Made,
    Position,
    Records,
    book_key,
    book_stamps,
)
from sci2audio.app.chapter_match import (
    chapters_now,
    comparable,
    letters_and_digits,
    made_chapters,
)
from sci2audio.app.files import real_folder
from sci2audio.app.placing import sentence_at, start_of
from sci2audio.app.playable import ChapterRecord, read_record
from sci2audio.app.regenerate import Refusal, Regeneration, regeneration
from sci2audio.voices import DEFAULT_VOICE, available_voices, voice_pack
from sci2audio.web.config import OUTSIDE_PREFIX
from sci2audio.web.jobs import JobKind
from sci2audio.web.player import (
    RECORD,
    Moved,
    PositionSaves,
    Regenerating,
    kept_position,
    placed_position,
    regenerating,
    web_record_of,
    write_record,
)
from sci2audio.web.project import read_project

if TYPE_CHECKING:
    from sci2audio.web.state import ServerState


# ---- the web's own records, read -----------------------------------------------------------


class WebRecords:
    """The web's own records in one working folder as one request reads them, each once,
    when this is made: the folder its record names and what it says an unfinished run makes
    the book with (`audiobook.json`, D-295, #724), the project's own audiobook folders
    (`project.json`, D-749), and what an unfinished Regenerate keeps of the book it replaces
    (`regenerate.json`, #2350). They are read right after the app's records (`Records`), as
    they were read with them. A record that is missing, broken or not this document's reads
    as none; making this never raises."""

    def __init__(self, work: Path, document_id: str) -> None:
        self.work = work
        self.document_id = document_id
        self.recorded_folder, self.made = self._web()
        self.regenerating = regenerating(work, document_id)
        project = read_project(work, document_id)
        # the project's own audiobook folders, newest first (D-749)
        self.own_folders: tuple[Path, ...] = (
            () if project is None else tuple(reversed(project.folders()))
        )

    def _web(self) -> tuple[Path | None, Made | None]:
        """The folder the web's record names (D-295), and what it says an unfinished run
        makes the book with (#724)."""
        try:
            text = (self.work / RECORD).read_text(encoding="utf-8")
        except (OSError, ValueError):
            return None, None
        return web_record_of(text, self.document_id)


# ---- the object -----------------------------------------------------------------------------


class Audiobook(app.Audiobook):
    """A document's audiobook as one request sees it: the app's judgement of what was seen,
    with the document it belongs to. `key` is its key in the addresses (`cli-…` for one the
    command line made), `document` the file's id its records name, `folders` the only
    folders it may be in (the candidate folders in order, or the one folder given)."""

    def __init__(
        self,
        *,
        key: str,
        document: str,
        name: str,
        records: Records,
        web: WebRecords,
        folders: tuple[Path | None, ...],
        disk: Disk,
        running: bool,
        outside: bool = False,
        source: Path | None = None,
        passed: Iterable[int] = (),
        replacing: bool = False,
    ) -> None:
        super().__init__(
            document=document,
            records=records,
            folders=folders,
            disk=disk,
            running=running,
            # a command-line book is judged as `sci2audio listen` judged it before the server
            # started: by the run's own records, not by a note of the web's (#1530)
            made=app.made_by_run(records) if outside else web.made,
            # where the audio job makes the audiobook: the recorded folder, else the
            # project's own newest folder; the saved or default output folder does not say
            # it. A command-line book is looked for only in the folder the person gave it
            # and keeps its message (#1531)
            made_in=None if outside else web.recorded_folder or next(iter(web.own_folders), None),
            passed=passed,
        )
        self.key = key
        self.name = name
        self.outside = outside
        self.source = source  # a command-line audiobook's file, for its figures (#580)
        self._web = web
        self._replacing = replacing

    @cached_property
    def old_stamps(self) -> frozenset[str]:
        """The stamps of the book an unfinished Regenerate replaces (#2350), none without
        one: a position kept under one of them is not offered, though the partly new book
        may count it among its own earlier keys (#2348), and a save or a capture sent with
        one is refused. While a run has written no file yet (`replacing`) that is every
        stamp of the old book, which still plays; from then on never the own key of what
        plays, which can be the old one's. With no job running, an old book that still
        stands (the app was killed before the first file) has no old stamps: nothing of it
        was replaced."""
        left = self._web.regenerating
        if left is None:
            return frozenset()
        old = frozenset(left.stamps)
        if self._replacing:
            return old
        own = self.stamps[:1]
        if own == left.stamps[:1] and not self.running and not self.partly_new:
            return frozenset()
        return old - set(own)

    @property
    def replacing(self) -> bool:
        """Whether a Regenerate of this server runs on the book and has written no file of
        the new one yet, as the request first looked: the old book still plays."""
        return self._replacing

    @property
    def partly_new(self) -> bool:
        """Whether what plays is what a run of this version has made of a book so far: what
        a stopped Regenerate leaves, not the book it replaces."""
        current = self.plays
        return (
            current is not None
            and current.growing is not None
            and current.record.made_with == __version__
        )

    @property
    def half_replaced(self) -> bool:
        """Whether a Regenerate was stopped after it began to replace the book (#2351):
        `regenerate.json` waits for the run that finishes it, and the old book's record went
        with its first file. Not where that file was never written: there the old book
        stands, and it can be an unfinished one, without a record of its own (`old_stamps`)."""
        return not self.record_file and bool(self.old_stamps)

    def offered(self, stamps: Iterable[str]) -> tuple[str, ...]:
        """The `stamps` a listening position is offered under: less those of the book a
        Regenerate replaces."""
        return tuple(stamp for stamp in stamps if stamp not in self.old_stamps)

    @property
    def recorded_folder(self) -> Path | None:
        """The folder the web's own record names (D-295), if the record is ours, for this
        document, and the folder an absolute path (`web_record_of`)."""
        return self._web.recorded_folder

    @property
    def own_folders(self) -> tuple[Path, ...]:
        """The project's own audiobook folders as its record names them, newest first
        (D-749)."""
        return self._web.own_folders


def regeneration_of(
    book: Audiobook, saved: JobSettings, voice: VoiceSource
) -> Regeneration | Refusal:
    """What `book` is made again in place with, or why it is not (`app.regenerate`, #2349).
    Only a folder the project's record names, and that is still that folder and no link put
    in its place, is the project's own to write over (D-749)."""
    own = [folder for folder in book.own_folders if real_folder(folder)]
    return regeneration(book, saved, voice, outside=book.outside, own=own)


def pack_of(again: Regeneration) -> str:
    """The voice pack `again` needs: that of the voice the book was made with. A voice this
    version does not have is in no pack, so setting one up would not help: the default's
    stands for it, and the job refuses that voice by name before it writes anything."""
    known = any(voice.id == again.voice for voice in available_voices())
    return voice_pack(again.voice if known else DEFAULT_VOICE)


def stamp_of(book: Audiobook) -> str:
    """The stamp a listening position or a capture in what plays is kept with now. Raises
    the system's OSError where the read-along file can't be read for its hash: the file is
    asked again for it, so a job's log says why in the system's words."""
    if book.stamps:
        return book.stamps[0]
    if book.plays is None:  # no caller asks then: nothing plays, so no position is kept
        raise OSError(f"the read-along file of the audiobook in {book.folder} can't be read")
    return _stamp_read_now(book.plays.located)


def capture_stamp_of(current: Current) -> str:
    """The stamp captures in what plays (`current`) are kept with: the book's key, else the
    read-along file's hash read now. The capture routes have always hashed that file afresh
    rather than take the digest remembered by its version, so a file rewritten in place
    within one version is another audiobook to them and one that can no longer be read is
    none. Raises OSError."""
    return _stamp_read_now(current.located)


def _stamp_read_now(located: Located) -> str:
    if located.key:
        return located.key
    return hashlib.sha256((located.folder / located.name).read_bytes()).hexdigest()[:16]


def _audiobook(
    disk: Disk,
    webs: dict[tuple[Path, str], WebRecords],
    *,
    key: str,
    document: str,
    name: str,
    work: Path,
    where: Callable[[WebRecords], Sequence[Path | None]],
    running: bool,
    outside: bool = False,
    source: Path | None = None,
    passed: Iterable[int] = (),
    replacing: bool = False,
) -> Audiobook:
    records = disk.records(work, document)
    if (work, document) not in webs:
        webs[work, document] = WebRecords(work, document)
    web = webs[work, document]
    return Audiobook(
        key=key,
        document=document,
        name=name,
        records=records,
        web=web,
        folders=tuple(where(web)),
        disk=disk,
        running=running,
        outside=outside,
        source=source,
        passed=passed,
        replacing=replacing,
    )


def audiobook_of(
    work: Path, document_id: str, folders: Sequence[Path | None], *, running: bool = False
) -> Audiobook:
    """The audiobook of `document_id` in its working folder, looked for in `folders` only,
    with nothing remembered from earlier: for job threads (a fresh look after a write) and
    tests. The command line asks `app.audiobook.audiobook_in`, without the web's records."""
    return _audiobook(
        Disk(),
        {},
        key=document_id,
        document=document_id,
        name="",
        work=work,
        where=lambda _: folders,
        running=running,
    )


class Audiobooks:
    """The audiobooks of one request: the settings are loaded and the job board read once,
    each document's audiobook worked out once, so two parts of one page can't disagree.
    Made anew for every request (`audiobooks_of`), with the server's `FileMemory`."""

    def __init__(self, state: ServerState) -> None:
        self._state = state
        self._disk = Disk(state.file_memory)
        self._webs: dict[tuple[Path, str], WebRecords] = {}
        current = state.board.current  # a running job, or None
        audio = current if current is not None and current.kind is JobKind.AUDIO else None
        self._running = None if audio is None else audio.document
        self._passed = frozenset() if audio is None else _passed(audio.snapshot()["progress"])
        self._found: dict[str, Audiobook | None] = {}

    @cached_property
    def settings(self) -> JobSettings:
        """The saved settings, loaded once for the request."""
        return self._disk.settings(self._state.config.config_file)

    def __call__(self, key: str) -> Audiobook | None:
        """The audiobook of the document `key` (a web document, or `cli-…` for one
        `sci2audio listen` named), or None for no such document."""
        if key not in self._found:
            self._found[key] = self._find(key)
        return self._found[key]

    def _find(self, key: str) -> Audiobook | None:
        config = self._state.config
        if key.startswith(OUTSIDE_PREFIX):
            job = next((j for j in config.outside if j.id == key), None)
            if job is None:
                return None
            return _audiobook(
                self._disk,
                self._webs,
                key=job.id,
                document=job.document,
                name=job.name,
                work=job.work,
                where=lambda _: (job.folder,),  # never the recorded, saved or default one
                running=False,
                outside=True,
                source=job.source,
            )
        found = self._state.store.get(key)
        if found is None:
            return None
        saved, default = self.settings.output_folder, config.output_folder
        running = self._running == found.id

        def look(disk: Disk, webs: dict[tuple[Path, str], WebRecords]) -> Audiobook:
            return _audiobook(
                disk,
                webs,
                key=found.id,
                document=found.id,
                name=found.name,
                work=found.folder,
                where=lambda web: (web.recorded_folder, *web.own_folders, saved, default),
                running=running,
                passed=self._passed if running else (),
                replacing=self._state.positions.replacing(found.folder),
            )

        book = look(self._disk, self._webs)
        record = book.look.chapters
        if running and book.plays is None and record is not None and record.chapters:
            # the records are read before the files: a step of the running job can record
            # its new read-along file and put it in place in between, and the record read
            # does not vouch for it yet. A second look reads the record after it (#1145)
            book = look(Disk(self._state.file_memory), {})
        return book


def _passed(progress: object) -> frozenset[int]:
    """The chapters an audio job reports playable in its latest progress: those it made or
    took as they are so far in this run, which it does not make again (`AudioProgress`)."""
    if not isinstance(progress, Mapping):
        return frozenset()
    playable = progress.get("playable")
    if not isinstance(playable, list | tuple):
        return frozenset()
    return frozenset(n for n in playable if isinstance(n, int) and not isinstance(n, bool))


def _audiobooks(request: Request) -> Audiobooks:
    return Audiobooks(request.app.state.sci2audio)


# a route's lookup for its request; FastAPI gives every dependency of one request the same one
audiobooks_of = Depends(_audiobooks)


# ---- the web's own record, written (D-295, #724) -------------------------------------------
# The two moments a job writes it sit here with its reading (`WebRecords`): while the job runs,
# and once it is done, when a listening position kept in another audiobook is forgotten.


def note_made(work: Path, document_id: str, folder: Path, made: Made) -> None:
    """While an audio job runs: where it writes the audiobook and what it makes it with,
    so the Listen page plays the chapters as they come (#724). Raises OSError."""
    write_record(work, document_id, folder, made)


def note_folder(work: Path, document_id: str, folder: Path) -> None:
    """Once an audio job is done: where the audiobook is (D-295). Raises OSError."""
    write_record(work, document_id, folder)


def forget_other_position(
    work: Path, document_id: str, folder: Path, positions: PositionSaves
) -> None:
    """Once an audio job is done: remove the listening position unless it is in the
    audiobook now in `folder`, kept with that book's own stamp (#153, #2348; one kept while
    it grew is in it, #724, as is one the job's start moved to it), in one turn
    with the player's saves (#839). The audiobook is looked at afresh, after the job's
    writes. Raises OSError, also when the read-along file can't be read for its stamp."""
    book = audiobook_of(work, document_id, [folder])
    stamp = "" if book.plays is None else stamp_of(book)
    positions.forget_unless(work, document_id, stamp)


# ---- the listening position over a Regenerate (#2350, #2344 decisions 5 to 7) ----------------
# A Regenerate replaces the book the position is a time in. The sentence is read off the old
# book before its records go and looked up in the new one once that is whole; in between it
# waits in `regenerate.json`, also over a stop and a restart. The turns that read and write the
# two files are `PositionSaves`'; what goes into them is worked out here.


@dataclass(frozen=True)
class Started:
    """A Regenerate as it started: what its working folder held then, to tell whether a run
    that ended early has replaced anything."""

    work: Path
    written: bool  # this run wrote `regenerate.json`, and no earlier one waits to be finished
    files: tuple[bool, bool]
    record: ChapterRecord | None

    @property
    def untouched(self) -> bool:
        """Whether the old book still stands as it did: the first file a run writes takes
        `audio.json` and `document.json` with it, and then the chapter record (D-119)."""
        return _records_there(self.work) == self.files and read_record(self.work) == self.record


def _records_there(work: Path) -> tuple[bool, bool]:
    return (work / AUDIO_RECORD).is_file(), (work / DOCUMENT_RECORD).is_file()


def start_regenerate(
    work: Path, document_id: str, found: Path, positions: PositionSaves
) -> Started:
    """Before a Regenerate writes anything: keep the stamps of the book in `found` and where
    the person is in it. A stopped Regenerate of this version left a partly new book: its
    record waits for the run that finishes it and stays as it is. So does one whose partly
    new book plays nothing. One left by another version keeps its stamps beside those of its
    partly new book, and its place unless the person has listened to that book since; so
    does one whose book was made but whose position was never moved. Raises OSError."""
    files, record = _records_there(work), read_record(work)
    book = audiobook_of(work, document_id, [found])
    own = _stamps_kept_with(book)
    unfinished = False

    def keep(left: Regenerating | None) -> Regenerating | None:
        nonlocal unfinished
        if not own or (left is not None and book.partly_new):
            return left
        if left is None or left.stamps[0] == own[0]:
            return _kept_in(book, own, own)
        unfinished = True
        now = _kept_in(book, own[:1], own)
        stamps = tuple(dict.fromkeys((*left.stamps, *own)))
        return replace(now if now.kept else left, stamps=stamps)

    written = positions.start_regenerate(work, document_id, keep)
    return Started(work, written and not unfinished, files, record)


def _stamps_kept_with(book: Audiobook) -> tuple[str, ...]:
    """The stamps a listening position in `book` is kept with: those of what plays, and
    while nothing plays, as where its read-along file is gone, those of the finished book
    its records name, when its chapter record names that book's read-along file (#2464). A
    book made before 1.5.0 has no chapter record and is stamped with that file's hash: then
    none."""
    if book.stamps:
        return book.stamps
    record, audio = book.chapter_record, book.look.audio.record
    if record is None or audio is None:
        return ()
    if not any(entry.name == audio.readalong for entry in record.book):
        return ()
    return book_stamps(record, book_key(record, audio.made_with))


def _kept_in(book: Audiobook, read: tuple[str, ...], stamps: tuple[str, ...]) -> Regenerating:
    """`stamps`, those of `book`, and where the person is in it, by a position kept under
    one of `read`: placed by its chapter's index first (D-909), then read as the sentence it
    is in. A position in a chapter that does not play now (#1296), or in a book that plays
    nothing (#2464), keeps its chapter and time where it has them; one that is no place in
    this book is none."""
    current = book.plays
    position = kept_position(book.work, book.document, read)
    if position is None:
        return Regenerating(stamps)
    listed = made_chapters(book.work, book.chapter_record)
    chapters = None if listed is None else comparable(listed.titles, book.laid_out)
    if current is None:
        if position.index is None or position.within is None:
            return Regenerating(stamps)
        return Regenerating(stamps, None, position.index, position.within, chapters)
    bounds = Bounds.of(current.located.readalong)
    placed = placed_position(position, bounds, book.place)
    sentences = book.sentences
    anchor = None
    if placed is not None and sentences is not None:
        anchor = sentence_at(placed, sentences)
    if position.index is not None and position.within is not None:
        return Regenerating(stamps, anchor, position.index, position.within, chapters)
    if not bounds.fits(position):
        return Regenerating(stamps)
    within = position.time - bounds.starts[position.chapter]
    index = _index_of(book, position.chapter)
    return Regenerating(stamps, anchor, index, within, chapters)


def _index_of(book: Audiobook, chapter: int) -> int | None:
    """The document's index of the read-along chapter `chapter`: as the chapter record says,
    and for a book made before 1.5.0, which has none, the document's chapter its first text
    is in."""
    if book.chapter_record is not None:
        return book.index_at(chapter)
    document = book.laid_out
    if book.plays is None or document is None:
        return None
    chunks = book.plays.located.readalong.chunks
    block = next((c.span.block for c in chunks if c.chapter == chapter), None)
    if block is None:
        return None
    return next((c.index for c in find_chapters(document) if c.holds(block)), None)


def move_position(
    work: Path, document_id: str, folder: Path, positions: PositionSaves
) -> Moved | None:
    """Once a Regenerate has made its book in `folder`: the position goes to the start of
    the sentence the person was in, else to the same chapter and time, or that chapter's
    start when it is shorter now, else to the start of the book (`PositionSaves.move`, which
    says when nothing is moved). The audiobook is looked at afresh, after the job's writes.
    Raises OSError, also when the read-along file can't be read for its stamp."""
    book = audiobook_of(work, document_id, [folder])
    stamp = stamp_of(book)
    return positions.move(
        work, document_id, stamp, lambda left: _landing(left, book), lambda at: _heard(at, book)
    )


def kept_place(work: Path, document_id: str, folder: Path) -> Regenerating | None:
    """Before an audio job that adds chapters writes anything: where the person is in the
    book in `folder`, as a Regenerate keeps it (`start_regenerate`), to be carried into the
    book the job makes (`carry_position`); None while no position is kept in it. A position
    under a stamp of the book an unfinished Regenerate replaces is not the person's place in
    this one (`Audiobook.offered`). Raises OSError."""
    book = audiobook_of(work, document_id, [folder])
    stamps = book.offered(_stamps_kept_with(book))
    if not stamps:
        return None
    left = _kept_in(book, stamps, stamps)
    return left if left.kept else None


def carry_position(
    work: Path,
    document_id: str,
    folder: Path,
    positions: PositionSaves,
    left: Regenerating | None,
) -> Moved | None:
    """Once an audio job that added chapters is done: the place `left` the person had in
    the book before it (`kept_place`) goes to its sentence in the book now in `folder`, else
    to its chapter and time, as after a Regenerate (#2464, #2344 decision 6): another
    version makes the book on under a stamp of its own, where the old time is another
    sentence (#2348). One kept under that stamp as far or further stays. The audiobook is
    looked at afresh, after the job's writes. Raises OSError, also when the read-along
    file can't be read for its stamp."""
    book = audiobook_of(work, document_id, [folder])
    stamp = "" if book.plays is None else stamp_of(book)
    if not stamp:
        positions.forget_unless(work, document_id, stamp)
        return None
    return positions.carry(
        work,
        document_id,
        stamp,
        left,
        lambda kept: _landing(kept, book),
        lambda at: _heard(at, book),
    )


def _heard(position: Position, book: Audiobook) -> float | None:
    """The time in `book` of a position kept under its own stamp, placed by its chapter's
    index (D-909); None for one that is no place in it."""
    if book.plays is None:
        return None
    bounds = Bounds.of(book.plays.located.readalong)
    placed = placed_position(position, bounds, book.place)
    return None if placed is None or not bounds.fits(placed) else placed.time


def _landing(left: Regenerating, book: Audiobook) -> Moved | None:
    if book.plays is None:
        return None
    bounds, sentences = Bounds.of(book.plays.located.readalong), book.sentences
    found = None
    if left.anchor is not None and sentences is not None:
        found = start_of(left.anchor, sentences)
    if found is not None:
        index, start = book.index_at(found.chapter), bounds.starts[found.chapter]
        if index is not None:
            within = _within(start, found.time)
            return Moved("sentence", Position(found.chapter, start + within, index, within))
    index = _index_now(left, book)
    at = None if index is None else book.place(index)
    if at is None or left.within is None or at >= len(bounds.starts):
        return None
    start = bounds.starts[at]
    if bounds.fits(Position(at, start + left.within)):
        return Moved("chapter", Position(at, start + left.within, index, left.within))
    return Moved("chapter", Position(at, start, index, 0.0))


def _index_now(left: Regenerating, book: Audiobook) -> int | None:
    """The index in `book` of the chapter the person was in, which this version can have
    found at another one (#2396); the old one where the titles of either book are not known."""
    listed = None if left.chapters is None else made_chapters(book.work, book.chapter_record)
    if left.index is None or left.chapters is None or listed is None:
        return left.index
    for old, new in (
        (left.chapters, listed.titles),
        (left.chapters, comparable(listed.titles, book.laid_out)),
        (letters_and_digits(left.chapters), letters_and_digits(listed.titles)),
    ):
        if (found := chapters_now((left.index,), old, new)) is not None:
            return found[0]
    return None


def _within(start: float, time: float) -> float:
    """The time inside the chapter that starts at `start`, never rounded to before `time`:
    the player adds them again, and a hair earlier is the sentence before."""
    within = time - start
    while start + within < time:
        within = math.nextafter(within, math.inf)
    return within


def replaced_stamps(work: Path, document_id: str, folder: Path) -> frozenset[str]:
    """Before an ordinary audio job writing into `folder` writes anything: the stamps of the
    book an unfinished Regenerate was replacing (`Audiobook.old_stamps`), for the job's first
    write to give that Regenerate up with (`PositionSaves.drop_regenerate`); a job that ends
    before it writes deletes neither the position nor `regenerate.json` (#2464). What was
    heard in the partly new book stays, for the job to treat as any position. The partly new
    book is looked for where it was being made too, which need not be `folder`."""
    book = _audiobook(
        Disk(),
        {},
        key=document_id,
        document=document_id,
        name="",
        work=work,
        where=lambda web: (folder, web.recorded_folder, *web.own_folders),
        running=False,
    )
    return book.old_stamps
