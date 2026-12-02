"""The audiobook of a document, now (#1532, #1534): one object for each document in each request.

A page, a route or the command line gets one `Audiobook` and reads plain fields off it: the
audiobook state (`AudiobookState`, one of six), why nothing plays (`cause`), what plays
(`plays`), the chapter states, the folder, the stamps a listening position is kept with and
the laid-out document. Inside, the disk is observed once (`Disk`) and a judgement without
file access (`Judgement`) turns what was seen into those answers.

Today's four answers to "does this document have an audiobook" are named fields too, so
that each later ruling (#1295, #1529 to #1531) is one line in one caller: `record_file`
(the record file exists), `listed` (the length the library lists, before a position is
read), `plays` and `cause` (what plays, else why nothing does) and `chapter_states`; and
the two combinations the pages make of them, `playing` and `left`.

Where the audiobook may be, and what is trusted, follows D-295, D-749 and D-750 (archived
in `governance/kb/decision-log.md`): the web keeps a small record of its own,
`audiobook.json`, checked before use; the candidate folders are, in this order, the folder
it records, the project's own audiobook folders newest first (`project.json`), the saved
output folder and the server's default; an audiobook the command line made is looked for
only in the one folder given. Whether a file is the recorded one is decided by its size and
SHA-256 only, never by its time.

What is remembered: within one request, each record and each file at most once (`Disk`,
owned by the request's `Audiobooks`); across requests only file digests and parsed
read-along files, by file version (`FileMemory`, held by the server's state). An object
reads its records when it is made, so it does not see a write made after that: a job
thread builds a fresh one after a write (`audiobook_of`). The files in the candidate
folders are looked at, hashed and parsed only when a field needs them.

The last section writes: the web's own record, `audiobook.json`, at the two moments an
audio job writes it (while it runs, and once it is done, when a listening position kept in
another audiobook is forgotten), so that reading and writing it are in one place. It is
the web's record, so it stays in `web` when the judgement of the app's records moves into
`app` (#1539).
"""

from __future__ import annotations

import hashlib
import threading
from collections import OrderedDict
from collections.abc import Callable, Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from fastapi import Depends, Request

from sci2audio.app import JobSettings, load_settings
from sci2audio.app.playable import ChapterRecord, read_record
from sci2audio.app.sentences import SentenceMap, sentence_map
from sci2audio.core import Document
from sci2audio.output import ReadAlong, ReadAlongError
from sci2audio.output.readalong import from_json
from sci2audio.web.config import OUTSIDE_PREFIX
from sci2audio.web.jobs import JobKind
from sci2audio.web.library import Heard
from sci2audio.web.player import (
    AUDIO_RECORD,
    DOCUMENT_RECORD,
    READALONG_SUFFIX,
    RECORD,
    AudioRecord,
    Bounds,
    ChapterStates,
    Current,
    Located,
    Made,
    PlayerError,
    Position,
    PositionSaves,
    audio_record_of,
    book_key,
    document_of,
    in_folder,
    legacy_book_key,
    readalong_agrees,
    recorded_source_of,
    stat_version,
    web_record_of,
    write_record,
)
from sci2audio.web.project import read_project

if TYPE_CHECKING:
    from sci2audio.web.state import ServerState

NO_AUDIOBOOK = "listen.no_audiobook"
BROKEN = "listen.broken"
MISSING = "listen.missing"
CHANGED = "listen.changed"


class AudiobookState(StrEnum):
    """What a document's audiobook is now, judged from what was seen on disk."""

    NONE = "none"
    # no finished record, and the book an unfinished run is making plays: its read-along
    # file and every chapter it lists are vouched for, and the web's note says what it is
    # made with (#724)
    GROWING = "growing"
    WHOLE = "whole"  # finished and whole: it plays
    FILES_GONE = "files-gone"  # finished, nothing plays, some chapter still vouched for (#1304)
    NOTHING_PLAYS = "nothing-plays"  # finished, and no chapter is vouched for (#1260)
    UNREADABLE = "unreadable"  # the record can't be read, or is another file's


PLAYS = frozenset({AudiobookState.GROWING, AudiobookState.WHOLE})


@dataclass(frozen=True)
class Cause:
    """Why nothing plays: the key of the player's text and the folder it names, if any."""

    key: str
    folder: str | None = None

    def error(self) -> PlayerError:
        """The error the old functions raise for it."""
        if self.folder is None:
            return PlayerError(self.key)
        return PlayerError(self.key, folder=self.folder)


@dataclass(frozen=True)
class Listed:
    """The audiobook as the library lists it before a listening position is read: its
    length, the stamps a position in it is kept with (none: no read-along file could be
    read, so no position fits), where a position can be, and for a book with no finished
    record its chapters ready and planned (#1066)."""

    duration: float
    stamps: tuple[str, ...] = ()
    bounds: Bounds | None = None
    chapters: tuple[int, int] | None = None

    def heard(self, position: Position | None) -> Heard:
        """What the library shows with the position kept under `stamps` (None: none)."""
        if (
            position is None
            or self.bounds is None
            or not self.stamps
            or position.time > self.duration + 1
        ):
            return Heard(self.duration, None, chapters=self.chapters)
        return Heard(self.duration, position.time, self.bounds.continues(position), self.chapters)


# ---- what was seen: the seam between the disk and the judgement ----------------------------


@dataclass(frozen=True)
class AudioSeen:
    """What was seen of the audio job's record, `audio.json`: whether it is a file, and the
    record or why there is none to use (NO_AUDIOBOOK: there is no file; BROKEN), with the
    document id it names and, for a file that is not UTF-8, the error decoding it (#1579)."""

    exists: bool = False
    record: AudioRecord | None = None
    problem: str | None = NO_AUDIOBOOK
    source_id: str | None = None
    undecodable: UnicodeDecodeError | None = None


class FileSeen(Protocol):
    """A file some record names, found in a candidate folder (a regular file in that very
    folder): its size, SHA-256 and contents as a read-along file; None where it can't be
    read (or, for the read-along, is not one), with the error decoding a read-along file that
    is not UTF-8 (#1579)."""

    @property
    def size(self) -> int | None: ...

    @property
    def sha256(self) -> str | None: ...

    @property
    def readalong(self) -> ReadAlong | None: ...

    @property
    def undecodable(self) -> UnicodeDecodeError | None: ...


class Look(Protocol):
    """What the judgement is given: the records, the web's note of what an unfinished run
    makes the book with, the candidate folders in order, and the files found in them."""

    @property
    def audio(self) -> AudioSeen: ...

    @property
    def chapters(self) -> ChapterRecord | None: ...

    @property
    def made(self) -> Made | None: ...

    @property
    def folders(self) -> tuple[Path | None, ...]: ...

    def file(self, folder: Path, name: str) -> FileSeen | None: ...


@dataclass(frozen=True)
class SeenFile:
    size: int | None
    sha256: str | None = None
    readalong: ReadAlong | None = None
    undecodable: UnicodeDecodeError | None = None


@dataclass(frozen=True)
class Seen:
    """What was seen, as plain values: the judgement without a disk."""

    audio: AudioSeen = AudioSeen()
    chapters: ChapterRecord | None = None
    made: Made | None = None
    folders: tuple[Path | None, ...] = ()
    files: Mapping[tuple[Path, str], SeenFile] = field(default_factory=dict)

    def file(self, folder: Path, name: str) -> SeenFile | None:
        return self.files.get((folder, name))


# ---- the judgement ---------------------------------------------------------------------------


def _usable(folders: Iterable[Path | None]) -> list[Path]:
    """The folders the player looks in: absolute ones, each once."""
    return list(dict.fromkeys(f for f in folders if f is not None and f.is_absolute()))


class Judgement:
    """What a look at one document's audiobook says, with `running` true while an audio job
    of the document runs. Nothing here touches the disk; every answer is worked out the
    first time it is asked, so the chapter states hash the chapter files only then. No
    field raises."""

    def __init__(self, look: Look, running: bool) -> None:
        self.look = look
        self.running = running

    # -- the new answers

    @cached_property
    def state(self) -> AudiobookState:
        if self.plays is not None:
            growing = self.plays.growing is not None
            return AudiobookState.GROWING if growing else AudiobookState.WHOLE
        audio = self.look.audio
        if audio.record is None:
            return AudiobookState.UNREADABLE if audio.problem == BROKEN else AudiobookState.NONE
        if self.chapter_states is not None:
            return AudiobookState.FILES_GONE
        return AudiobookState.NOTHING_PLAYS

    @property
    def cause(self) -> Cause | None:
        """Why nothing plays (None while something does): the player's problem key."""
        found = self._found
        return found if isinstance(found, Cause) else None

    @property
    def plays(self) -> Current | None:
        """What plays: the finished book whose files are all there, else the book an audio
        job is making once a chapter of it plays (#724). Today's "whether it plays"."""
        found = self._found
        return found if isinstance(found, Current) else None

    @cached_property
    def stamps(self) -> tuple[str, ...]:
        """The stamps a listening position in what plays is kept with: the book's key, then
        the key it had before #726 (D-909); the read-along file's hash for a book without a
        chapter record naming it. Empty while nothing plays or the file can't be read."""
        if self.plays is None:
            return ()
        located = self.plays.located
        stamp = located.key or self._hash16(located.folder, located.name)
        return () if stamp is None else self._stamps_of(stamp)

    @cached_property
    def folder(self) -> Path | None:
        """Where the audiobook is: the folder it plays from, else the one its chapter
        record's made chapters were found in."""
        if self.plays is not None:
            return self.plays.located.folder
        states = self.chapter_states
        return None if states is None else states.folder

    def place(self, index: int) -> int | None:
        """The place in the read-along file of the document's chapter `index`, as the
        chapter record says; None without a record, or while that chapter is not playable.
        A listening position kept by index is placed with it."""
        record = self.look.chapters
        if record is None:
            return None
        return next((n for n, c in enumerate(record.chapters) if c.index == index), None)

    def index_at(self, place: int) -> int | None:
        """The document's index of the chapter at `place` in the read-along file, as the
        chapter record says; None without one."""
        record = self.look.chapters
        if record is None or not 0 <= place < len(record.chapters):
            return None
        return record.chapters[place].index

    @cached_property
    def undecodable(self) -> UnicodeDecodeError | None:
        """The error decoding `audio.json` or a read-along file that is not UTF-8, met on
        the way to one of today's four answers: a request that meets it fails until #1579
        is ruled (`raise_undecodable`). The fields read such a file as broken."""
        audio = self.look.audio
        if audio.undecodable is not None:
            return audio.undecodable
        if audio.record is None:
            return self._undecodable_growing() if audio.problem == NO_AUDIOBOOK else None
        return self._undecodable_located(audio.record) or self._undecodable_listed(audio.record)

    def raise_undecodable(self) -> None:
        """Raise the error decoding a file that is not UTF-8 (`undecodable`): a caller
        keeps today's failure with it until #1579 is ruled."""
        if self.undecodable is not None:
            raise self.undecodable

    # -- today's four answers

    @property
    def record_file(self) -> bool:
        """Today's "the record file exists": `audio.json` is a file (`record_file_in`)."""
        return self.look.audio.exists

    @property
    def chapter_record(self) -> ChapterRecord | None:
        """The app's chapter record (`chapters.json`) as this look read it, or None."""
        return self.look.chapters

    @property
    def recorded_source(self) -> str | None:
        """The document id `audio.json` names, if it can be read and names one, also when
        the record is another file's (`player.recorded_source_of`)."""
        return self.look.audio.source_id

    @cached_property
    def listed(self) -> Listed | None:
        """Today's length as the library works it out: from the record and
        the first folder holding its read-along file, which is not checked further (that is
        the Listen page's job); for a book with no record, the book an audio job is making."""
        audio = self.look.audio
        if audio.record is None:
            return self._listed_growing()
        record = audio.record
        for folder in self.look.folders:
            if folder is None or not folder.is_absolute():
                continue
            seen = self.look.file(folder, record.readalong)
            if seen is None:
                continue
            stamp = self._key_for(folder, record.readalong) or self._hash16(
                folder, record.readalong
            )
            if stamp is None or seen.readalong is None:
                continue
            return Listed(record.duration, self._stamps_of(stamp), Bounds.of(seen.readalong))
        return Listed(record.duration)

    @cached_property
    def chapter_states(self) -> ChapterStates | None:
        """Today's chapter states (#726): each chapter the record
        vouches for where the audiobook plays, else in the first folder holding a file it
        vouches for (#770); None while no chapter is made."""
        record = self.look.chapters
        if record is None or not record.chapters:
            return None
        folder = self.plays.located.folder if self.plays is not None else self._made_in(record)
        if folder is None:
            return None
        made = frozenset(
            chapter.index
            for chapter in record.chapters
            if chapter.files
            and all(self.vouched(folder, f.name, f.bytes, f.sha256) for f in chapter.files)
        )
        if not made:
            return None
        coming = frozenset(record.planned) - made if self.running else frozenset()
        planned = frozenset(c.index for c in record.chapters) | frozenset(record.planned)
        return ChapterStates(made, coming, folder, planned)

    # -- the two combinations the pages make of them

    @property
    def playing(self) -> Listed | None:
        """The library's length only while something plays (#1260)."""
        return self.listed if self.listed is not None and self.plays is not None else None

    @property
    def left(self) -> tuple[int, int] | None:
        """The chapters still made of a finished book that plays nothing, and how many it
        has (#1304); None for any other book, and for one with every
        chapter or none of them still there."""
        if self.playing is not None or not self.record_file:
            return None
        states = self.chapter_states
        if states is None or len(states.made) >= len(states.planned):
            return None
        return len(states.made), len(states.planned)

    # -- how

    @cached_property
    def _found(self) -> Current | Cause:
        audio = self.look.audio
        if audio.record is None:
            if audio.problem == NO_AUDIOBOOK:
                growing = self._growing()
                if growing is not None:
                    return growing
            return Cause(audio.problem or NO_AUDIOBOOK)
        return self._locate(audio.record)

    def _locate(self, record: AudioRecord) -> Current | Cause:
        """The first folder whose read-along file agrees with the record and that holds
        every file it names; else the folder it names, the files missing or changed."""
        first: Path | None = None
        changed = False
        for folder in _usable(self.look.folders):
            first = first or folder
            seen = self.look.file(folder, record.readalong)
            if seen is None:
                continue
            data = seen.readalong
            if data is None or not readalong_agrees(record, data):
                changed = True
                continue
            if any(self.look.file(folder, name) is None for name in record.names):
                continue
            key = self._key_for(folder, record.readalong)
            return Current(record, Located(folder, data, record.readalong, key))
        return Cause(CHANGED if changed else MISSING, str(first or ""))

    def _growing(self) -> Current | None:
        """The book an audio job is making, once a chapter of it plays (#724): the chapter
        record vouches for its read-along file, which lists exactly its chapters' MP3s, each
        there at its recorded size, and the web's note says what it is made with."""
        record, made = self.look.chapters, self.look.made
        if record is None or record.complete or not record.chapters or made is None:
            return None
        entries = [f for f in record.book if f.name.endswith(READALONG_SUFFIX)]
        if len(entries) != 1:
            return None
        entry = entries[0]
        sizes = {f.name: f.bytes for c in record.chapters for f in c.files}
        mp3s = tuple(f.name for c in record.chapters for f in c.files if f.name.endswith(".mp3"))
        if len(mp3s) != len(record.chapters):
            return None
        for folder in _usable(self.look.folders):
            if not self.vouched(folder, entry.name, entry.bytes, entry.sha256):
                continue
            seen = self.look.file(folder, entry.name)
            data = None if seen is None else seen.readalong
            if data is None:
                continue
            if (
                tuple(c.mp3 for c in data.chapters) != mp3s
                or data.m4b is not None
                or not data.chunks
            ):
                continue
            if not all(self._has_size(folder, name, size) for name, size in sizes.items()):
                continue
            audio = AudioRecord(
                voice=made.voice,
                switched_off=made.switched_off,
                duration=data.duration,
                chunks=len(data.chunks),
                m4b=None,
                mp3s=mp3s,
                readalong=entry.name,
                made_with=made.version,
                plugins=made.plugins,
            )
            return Current(audio, Located(folder, data, entry.name, book_key(record)), record)
        return None

    def _listed_growing(self) -> Listed | None:
        """The library's length of a book that plays without a record: one that grows."""
        current = self.plays
        if current is None or current.growing is None:
            return None
        ready = [c.index for c in current.growing.chapters]
        chapters = len(ready), len(set(current.growing.planned) | set(ready))
        stamps = self._stamps_of(current.located.key)
        bounds = Bounds.of(current.located.readalong)
        return Listed(current.record.duration, stamps, bounds, chapters)

    def _made_in(self, record: ChapterRecord) -> Path | None:
        """The first folder holding a file the chapter record vouches for: where its
        chapters were made, though the book as a whole does not play (#770)."""
        for folder in self.look.folders:
            if folder is None:
                continue
            for chapter in record.chapters:
                if any(self.vouched(folder, f.name, f.bytes, f.sha256) for f in chapter.files):
                    return folder
        return None

    def _undecodable_located(self, record: AudioRecord) -> UnicodeDecodeError | None:
        """The path of `_locate`: it reads the read-along file of each folder it tries."""
        for folder in _usable(self.look.folders):
            seen = self.look.file(folder, record.readalong)
            if seen is None:
                continue
            if seen.undecodable is not None:
                return seen.undecodable
            if seen.readalong is None or not readalong_agrees(record, seen.readalong):
                continue
            if all(self.look.file(folder, name) is not None for name in record.names):
                return None
        return None

    def _undecodable_listed(self, record: AudioRecord) -> UnicodeDecodeError | None:
        """The path of `listed`: the first folder whose read-along file it can stamp."""
        for folder in self.look.folders:
            if folder is None or not folder.is_absolute():
                continue
            seen = self.look.file(folder, record.readalong)
            if seen is None:
                continue
            stamp = self._key_for(folder, record.readalong) or self._hash16(
                folder, record.readalong
            )
            if stamp is None:
                continue
            if seen.undecodable is not None or seen.readalong is not None:
                return seen.undecodable
        return None

    def _undecodable_growing(self) -> UnicodeDecodeError | None:
        """The path of `_growing`: a read-along file the chapter record vouches for."""
        record = self.look.chapters
        if record is None or record.complete or not record.chapters or self.look.made is None:
            return None
        entries = [f for f in record.book if f.name.endswith(READALONG_SUFFIX)]
        if len(entries) != 1:
            return None
        entry = entries[0]
        mp3s = [f.name for c in record.chapters for f in c.files if f.name.endswith(".mp3")]
        if len(mp3s) != len(record.chapters):
            return None
        for folder in _usable(self.look.folders):
            if not self.vouched(folder, entry.name, entry.bytes, entry.sha256):
                continue
            seen = self.look.file(folder, entry.name)
            if seen is not None and seen.undecodable is not None:
                return seen.undecodable
        return None

    def _key_for(self, folder: Path, readalong: str) -> str:
        """The book's key if the chapter record vouches for this very read-along file."""
        record = self.look.chapters
        if record is None:
            return ""
        for entry in record.book:
            if entry.name == readalong and self.vouched(
                folder, entry.name, entry.bytes, entry.sha256
            ):
                return book_key(record)
        return ""

    def _stamps_of(self, stamp: str) -> tuple[str, ...]:
        """`stamp`, and the book's stamp before #726 when `stamp` is its book's key."""
        record = self.look.chapters
        if record is not None and stamp and book_key(record) == stamp:
            return (stamp, legacy_book_key(record))
        return (stamp,)

    def _hash16(self, folder: Path, name: str) -> str | None:
        seen = self.look.file(folder, name)
        digest = None if seen is None else seen.sha256
        return None if digest is None else digest[:16]

    def vouched(self, folder: Path, name: str, size: int, sha256: str) -> bool:
        """Whether `<folder>/<name>` is a file in that very folder with this size and SHA-256
        (D-750), as this look sees it: also how a whole-book file the chapter record names
        is judged before it is served or offered (#725)."""
        seen = self.look.file(folder, name)
        return seen is not None and seen.size == size and seen.sha256 == sha256

    def _has_size(self, folder: Path, name: str, size: int) -> bool:
        seen = self.look.file(folder, name)
        return seen is not None and seen.size == size


def judge(look: Look, running: bool = False) -> Judgement:
    """What `look` says about the audiobook, with `running` true while its job runs."""
    return Judgement(look, running)


# ---- the observation on the local file system ----------------------------------------------


class FileMemory:
    """File digests and parsed read-along files kept from one request to the next, by file
    version (identity, time and size): the library would otherwise hash every audiobook's
    files on every load. It remembers file contents, never an answer, and whether a file is
    the recorded one is still decided by its size and SHA-256 (D-750). Held by the server's
    state; safe across the server's threads."""

    def __init__(self, digests: int = 256, readalongs: int = 8) -> None:
        self._lock = threading.Lock()
        self._sizes = {"digest": digests, "readalong": readalongs}
        self._kept: dict[str, OrderedDict[Hashable, object]] = {
            "digest": OrderedDict(),
            "readalong": OrderedDict(),
        }

    def digest(self, key: Hashable) -> str | None:
        found = self._get("digest", key)
        return found if isinstance(found, str) else None

    def readalong(self, key: Hashable) -> ReadAlong | None:
        found = self._get("readalong", key)
        return found if isinstance(found, ReadAlong) else None

    def keep_digest(self, key: Hashable, digest: str) -> None:
        self._put("digest", key, digest)

    def keep_readalong(self, key: Hashable, readalong: ReadAlong) -> None:
        self._put("readalong", key, readalong)

    def _get(self, kind: str, key: Hashable) -> object:
        with self._lock:
            kept = self._kept[kind]
            if key not in kept:
                return None
            kept.move_to_end(key)
            return kept[key]

    def _put(self, kind: str, key: Hashable, value: object) -> None:
        with self._lock:
            kept = self._kept[kind]
            kept[key] = value
            kept.move_to_end(key)
            while len(kept) > self._sizes[kind]:
                kept.popitem(last=False)


class _DiskFile:
    """A file found in a candidate folder, as one request sees it: looked at once, read at
    most once. A JSON file (a read-along file) keeps its bytes for the request, as its
    digest and its contents may both be asked; an MP3 is hashed and let go."""

    def __init__(self, path: Path, memory: FileMemory | None) -> None:
        self._path = path
        self._memory = memory
        self._key: tuple[str, tuple[int, int, int]] | None = None
        self.size: int | None = None
        try:
            info = path.stat()
        except OSError:
            return
        self.size = info.st_size
        version = stat_version(info)
        self._key = None if version is None else (str(path), version)

    @property
    def sha256(self) -> str | None:
        return self._sha256

    @property
    def readalong(self) -> ReadAlong | None:
        return self._readalong[0]

    @property
    def undecodable(self) -> UnicodeDecodeError | None:
        return self._readalong[1]

    @cached_property
    def _sha256(self) -> str | None:
        if self.size is None:
            return None
        if self._memory is not None and self._key is not None:
            kept = self._memory.digest(self._key)
            if kept is not None:
                return kept
        raw = self._contents if self._path.name.endswith(".json") else self._read()
        if raw is None:
            return None
        digest = hashlib.sha256(raw).hexdigest()
        if self._memory is not None and self._key is not None:
            self._memory.keep_digest(self._key, digest)
        return digest

    @cached_property
    def _readalong(self) -> tuple[ReadAlong | None, UnicodeDecodeError | None]:
        if self.size is None:
            return None, None
        if self._memory is not None and self._key is not None:
            kept = self._memory.readalong(self._key)
            if kept is not None:
                return kept, None
        raw = self._contents
        if raw is None:
            return None, None
        try:
            data = from_json(raw.decode("utf-8"))
        except UnicodeDecodeError as error:
            return None, error
        except ReadAlongError:
            return None, None
        if self._memory is not None and self._key is not None:
            self._memory.keep_readalong(self._key, data)
        return data, None

    @cached_property
    def _contents(self) -> bytes | None:
        return self._read()

    def _read(self) -> bytes | None:
        try:
            return self._path.read_bytes()
        except OSError:
            return None


def record_file_in(work: Path) -> bool:
    """Today's "the record file exists" (`Audiobook.record_file`) alone, without making an
    object: one look at `audio.json`, no record read and no listing of `work`. The
    documents list asks it of every document (#1537)."""
    return (work / AUDIO_RECORD).is_file()


class Records:
    """The records in one working folder as one request reads them, each once. The small
    ones are read when this is made, so an object is one observation: a job that writes
    between two fields' first asks would otherwise give an answer it gives neither before
    nor after. Only the laid-out document, large and asked by few, waits until it is asked.
    Each record is read by its name, as the app writes it, and a record that is missing,
    broken or not this document's is a value: the working folder need not be listable
    (#1537), and one that can't be entered holds records that can't be read (BROKEN). A
    working folder that does not exist holds no records: an audiobook never made on the
    command line (`sci2audio listen` says so). Making this never raises."""

    def __init__(self, work: Path, document_id: str) -> None:
        self.work = work
        self.document_id = document_id
        self.audio = self._audio()
        self.chapters: ChapterRecord | None = read_record(work)
        self.recorded_folder, self.made = self._web()
        project = read_project(work, document_id)
        # the project's own audiobook folders, newest first (D-749)
        self.own_folders: tuple[Path, ...] = (
            () if project is None else tuple(reversed(project.folders()))
        )

    def _audio(self) -> AudioSeen:
        path = self.work / AUDIO_RECORD
        try:
            exists = record_file_in(self.work)
        except OSError:  # a working folder that can't be entered: no record is seen in it
            exists = False
        try:
            text = path.read_bytes().decode("utf-8")
        except FileNotFoundError:
            return AudioSeen(exists, None, NO_AUDIOBOOK)
        except OSError:
            return AudioSeen(exists, None, BROKEN)
        except UnicodeDecodeError as error:  # no field raises; `undecodable` keeps it (#1579)
            return AudioSeen(exists, None, BROKEN, undecodable=error)
        source_id = recorded_source_of(text)
        try:
            return AudioSeen(exists, audio_record_of(text, self.document_id), None, source_id)
        except PlayerError as error:
            return AudioSeen(exists, None, error.key, source_id)

    def _web(self) -> tuple[Path | None, Made | None]:
        """The folder the web's record names (D-295), and what it says an unfinished run
        makes the book with (#724)."""
        try:
            text = (self.work / RECORD).read_text(encoding="utf-8")
        except (OSError, ValueError):
            return None, None
        return web_record_of(text, self.document_id)

    @cached_property
    def document(self) -> tuple[Document, str] | None:
        """The laid-out document the audio job read, with the SHA-256 of its file."""
        try:
            return document_of((self.work / DOCUMENT_RECORD).read_bytes())
        except (OSError, PlayerError):
            return None


class Disk:
    """The observation on the local file system for one request: the only code of this
    module that reads the disk (the writers of the last section write the web's record).
    Each working folder's records, each file and the settings are read at most once,
    through `memory` (the server's, or none) across requests."""

    def __init__(self, memory: FileMemory | None = None) -> None:
        self._memory = memory
        self._records: dict[tuple[Path, str], Records] = {}
        self._files: dict[tuple[Path, str], _DiskFile | None] = {}
        self._settings: dict[Path, JobSettings] = {}

    def records(self, work: Path, document_id: str) -> Records:
        key = (work, document_id)
        if key not in self._records:
            self._records[key] = Records(work, document_id)
        return self._records[key]

    def file(self, folder: Path, name: str) -> _DiskFile | None:
        """`<folder>/<name>` if it is a regular file in that very folder (`in_folder`)."""
        key = (folder, name)
        if key not in self._files:
            path = in_folder(folder, name)
            self._files[key] = None if path is None else _DiskFile(path, self._memory)
        return self._files[key]

    def settings(self, file: Path) -> JobSettings:
        if file not in self._settings:
            self._settings[file] = load_settings(file)[0]
        return self._settings[file]


@dataclass(frozen=True)
class _Observed:
    """A document's look on the disk: its records, the candidate folders, the files."""

    records: Records
    folders: tuple[Path | None, ...]
    disk: Disk

    @property
    def audio(self) -> AudioSeen:
        return self.records.audio

    @property
    def chapters(self) -> ChapterRecord | None:
        return self.records.chapters

    @property
    def made(self) -> Made | None:
        return self.records.made

    def file(self, folder: Path, name: str) -> FileSeen | None:
        return self.disk.file(folder, name)


# ---- the object -----------------------------------------------------------------------------


class Audiobook(Judgement):
    """A document's audiobook as one request sees it: the judgement of what was seen, with
    the document it belongs to. `key` is its key in the addresses (`cli-…` for one the
    command line made), `document` the file's id its records name, `folders` the only
    folders it may be in (the candidate folders in order, or the one folder given)."""

    def __init__(
        self,
        *,
        key: str,
        document: str,
        name: str,
        records: Records,
        folders: tuple[Path | None, ...],
        disk: Disk,
        running: bool,
        outside: bool = False,
        source: Path | None = None,
    ) -> None:
        super().__init__(_Observed(records, folders, disk), running)
        self.key = key
        self.document = document
        self.name = name
        self.work = records.work
        self.folders = folders
        self.outside = outside
        self.source = source  # a command-line audiobook's file, for its figures (#580)
        self._records = records

    @property
    def recorded_folder(self) -> Path | None:
        """The folder the web's own record names (D-295), if the record is ours, for this
        document, and the folder an absolute path (`web_record_of`)."""
        return self._records.recorded_folder

    @property
    def laid_out(self) -> Document | None:
        """The laid-out document the audio job read (`document.json`), or None: it can't be
        read (`player.load_document` says "listen.broken")."""
        found = self._records.document
        return None if found is None else found[0]

    def laid_out_again(self) -> Document | None:
        """The laid-out document for a check made later in the request, inside a lock (a
        capture put back, #934): the one this request read, else the file read again now,
        as that check has always read it when it had none."""
        if "document" in vars(self._records) and self._records.document is None:
            del self._records.document  # the next ask reads the file again
        return self.laid_out

    @property
    def laid_out_digest(self) -> str | None:
        """The SHA-256 of `document.json`, which a settled text run is kept by (#443)."""
        found = self._records.document
        return None if found is None else found[1]

    @cached_property
    def sentences(self) -> SentenceMap | None:
        """The document's sentences in what plays (#480, #1540): what captures are placed
        in. None while nothing plays or the laid-out document can't be read."""
        current, document = self.plays, self.laid_out
        if current is None or document is None:
            return None
        return sentence_map(document, current.located.readalong)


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
    *,
    key: str,
    document: str,
    name: str,
    work: Path,
    where: Callable[[Records], Sequence[Path | None]],
    running: bool,
    outside: bool = False,
    source: Path | None = None,
) -> Audiobook:
    records = disk.records(work, document)
    return Audiobook(
        key=key,
        document=document,
        name=name,
        records=records,
        folders=tuple(where(records)),
        disk=disk,
        running=running,
        outside=outside,
        source=source,
    )


def audiobook_of(
    work: Path, document_id: str, folders: Sequence[Path | None], *, running: bool = False
) -> Audiobook:
    """The audiobook of `document_id` in its working folder, looked for in `folders` only,
    with nothing remembered from earlier: for the command line (the one folder it was
    given, D-295), job threads (a fresh look after a write) and tests."""
    return _audiobook(
        Disk(),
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
        current = state.board.current  # a running job, or None
        self._running = (
            current.document if current is not None and current.kind is JobKind.AUDIO else None
        )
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
        return _audiobook(
            self._disk,
            key=found.id,
            document=found.id,
            name=found.name,
            work=found.folder,
            where=lambda records: (records.recorded_folder, *records.own_folders, saved, default),
            running=self._running == found.id,
        )


def _audiobooks(request: Request) -> Audiobooks:
    return Audiobooks(request.app.state.sci2audio)


# a route's lookup for its request; FastAPI gives every dependency of one request the same one
audiobooks_of = Depends(_audiobooks)


# ---- the web's own record, written (D-295, #724) -------------------------------------------
# The two moments a job writes it sit here with its reading (`Records`): while the job runs,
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
    audiobook now in `folder` (#153; one kept while it grew is in it, #724), in one turn
    with the player's saves (#839). The audiobook is looked at afresh, after the job's
    writes. Raises OSError, also when the read-along file can't be read for its stamp."""
    book = audiobook_of(work, document_id, [folder])
    book.raise_undecodable()
    stamp = "" if book.plays is None else stamp_of(book)
    positions.forget_unless(work, document_id, stamp)
