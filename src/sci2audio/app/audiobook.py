"""The audiobook of a document, judged from the app's own records (#1532, #1539).

The audio job writes `audio.json`, `chapters.json` and `document.json` in the working
folder and the audiobook's files in the output folder; this module is where those records
are understood. It observes them once (`Disk`, `Records`) and judges what was seen without
file access (`Judgement`): the audiobook state (`AudiobookState`, one of six), why nothing
plays (`cause`), what plays (`plays`), the chapter states, the folder, the folder it was
made in while that one is not found or can't be read (`lost`) and the stamps a listening
position is kept with. Today's four answers to "does this document have an
audiobook" are named fields too (`record_file`, `listed`, `plays` and `cause`,
`chapter_states`), with the two combinations the pages make of them, `playing` and `left`.

What it is not given, it does not look for: the candidate folders, in the order to try
them, the folder the audiobook was made in, and the web's note of what an unfinished run
makes the book with (`Made`) come from the caller. The web works them out from its own
records (`web.audiobook`, D-295, D-749); for a command-line audiobook, `sci2audio listen`
and the server that plays it give the one folder it was given (D-295) and what the run's
own records say it is made with (`made_by_run`, #1530), never the web's note, and no
folder as the one it was made in. D-295, D-749 and D-750 are archived in
`governance/kb/decision-log.md`: whether a file is the recorded one is decided by its size
and SHA-256 only, never by its time.

What is remembered: within one look, each record and each file at most once (`Disk`);
across looks only file digests and parsed read-along files, by file version
(`FileMemory`, held by the server's state and passed in). An object reads its records when
it is made, so it does not see a write made after that. The files in the candidate folders
are looked at, hashed and parsed only when a field needs them.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import threading
import time
from collections import OrderedDict
from collections.abc import Hashable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum
from functools import cached_property
from pathlib import Path, PurePath
from typing import Any, Protocol

from sci2audio import __version__
from sci2audio.app.config import load_settings
from sci2audio.app.personal import recorded_personal
from sci2audio.app.playable import ChapterRecord, RecordedFile, read_record, settings_key
from sci2audio.app.sentences import SentenceMap, sentence_map
from sci2audio.app.settings import JobSettings
from sci2audio.app.versions import version_of
from sci2audio.core import Document
from sci2audio.core.export import from_data
from sci2audio.output import ReadAlong, ReadAlongError
from sci2audio.output.readalong import from_json, keep_chapters
from sci2audio.textprep import Category
from sci2audio.textprep.personal import Abbreviation

AUDIO_RECORD = "audio.json"  # the audio job's records (D-165)
DOCUMENT_RECORD = "document.json"
TIME_TOLERANCE = 0.0015  # seconds: both files round to 1 ms
# seconds a browser can play past a chapter's end: one that keeps the padding of the file's
# last frame (Chromium on our MP3s, #779) plays up to a frame longer than the read-along
# says. An MP3 frame is at most 1152 samples, an AAC frame 1024: 48 ms at 24 kHz.
OVERRUN = 0.1
NO_AUDIOBOOK = "listen.no_audiobook"
BROKEN = "listen.broken"
MISSING = "listen.missing"
CHANGED = "listen.changed"


class PlayerError(Exception):
    """Why the player can't show this audiobook: `key` names the text in the strings
    table, `values` fill it in."""

    def __init__(self, key: str, **values: Any) -> None:
        super().__init__(key)
        self.key = key
        self.values = values


# ---- what an unfinished run is made with: the web's note, passed in (#724) -------------


@dataclass(frozen=True)
class Made:
    """What the web's audio job makes the audiobook with, as `audio.json` will say once it
    is done (#724): the voice, the categories switched off, the plugin steps it runs and
    the sci2audio version. The Listen page draws a book that is still growing with them.
    `ai` and `ai_model` say whose stored answers its script took (#1645),
    `skipped_silently` the kinds it leaves out with no notice (#2328), `footnote_hints` the
    user's own words before a note's text, as `JobSettings` keeps them (#2335), and the
    acronym settings how often a defined term is said in full (#2436)."""

    voice: str
    switched_off: frozenset[str]
    plugins: frozenset[str]
    version: str
    ai: bool = False
    ai_model: str = ""
    skipped_silently: frozenset[str] = frozenset()
    footnote_hints: tuple[tuple[str, str], ...] = ()
    acronym_full_uses: int = 1
    acronym_scope: str = "chapter"


# ---- where a listening position can be (#153) -----------------------------------------


@dataclass(frozen=True)
class Position:
    """Chapter `chapter` of the audiobook (as the read-along file counts them) and `time`
    in seconds on the book's timeline. A book that grows by chapters added later (#726)
    also keeps the chapter's index in the document and the time inside it (`within`): a
    chapter added before it moves its place and its book time, not these (D-909)."""

    chapter: int
    time: float
    index: int | None = None
    within: float | None = None


@dataclass(frozen=True)
class Bounds:
    """Where a listening position can be in an audiobook: its chapters' starts, its length,
    and when its first and last sentences end (None: it has none). The few numbers of the
    read-along file that the Listen page and the rail's shelf (#389) both check against."""

    starts: tuple[float, ...]
    duration: float
    spoken: tuple[float, float] | None

    @classmethod
    def of(cls, readalong: ReadAlong) -> Bounds:
        chunks = readalong.chunks
        return cls(
            tuple(c.start for c in readalong.chapters),
            readalong.duration,
            (chunks[0].end, chunks[-1].end) if chunks else None,
        )

    def fits(self, position: Position) -> bool:
        """True if the position is a time of this audiobook inside the chapter it names."""
        starts = self.starts
        if not 0 <= position.chapter < len(starts) or not math.isfinite(position.time):
            return False
        start = starts[position.chapter]
        if position.chapter + 1 < len(starts):
            return start <= position.time < starts[position.chapter + 1]
        return start <= position.time <= self.duration + TIME_TOLERANCE

    def settled(self, position: Position) -> Position:
        """The position a player keeps at the end of a chapter's file, moved onto the
        book (#779): a time up to OVERRUN past the last chapter's end is the book's end,
        one past any other chapter's end the start of the next chapter. Any other position
        is returned as it is."""
        starts = self.starts
        chapter, time = position.chapter, position.time
        if not 0 <= chapter < len(starts) or not math.isfinite(time):
            return position
        if chapter + 1 == len(starts):
            if self.duration < time <= self.duration + OVERRUN:
                return Position(chapter, self.duration)
        elif starts[chapter + 1] <= time <= starts[chapter + 1] + OVERRUN:
            return Position(chapter + 1, starts[chapter + 1])
        return position

    def continues(self, position: Position) -> bool:
        """True if the position fits and something is left to continue: it is after the
        first sentence ended and before the last one ended."""
        if self.spoken is None or not self.fits(position):
            return False
        first, last = self.spoken
        return first <= position.time < last


# A file changed less than this long ago is read again on every call: a rewrite in place
# within the file system's clock tick (about 16 ms on Windows) keeps its time and size, so
# they cannot tell the two versions apart yet (as git treats "racy" files; #403).
RACY_NS = 2_000_000_000


def stat_version(stat: os.stat_result) -> tuple[int, int, int] | None:
    """What a file's contents are remembered by (`FileMemory`), from its `stat`:
    its identity, time and size. The audio job replaces a file whole (`write_texts`), so a
    new file gets a new identity even where two writes get the same time and size (#407).
    None for a file changed in the last RACY_NS, which the caller reads afresh."""
    if time.time_ns() - stat.st_mtime_ns < RACY_NS:
        return None
    return (stat.st_ino, stat.st_mtime_ns, stat.st_size)


# ---- the audio job's record --------------------------------------------------------------


@dataclass(frozen=True)
class AudioRecord:
    """What the player needs from `audio.json`."""

    voice: str
    switched_off: frozenset[str]
    duration: float
    chunks: int  # chunks in the read-along file: the total less the skipped ones
    m4b: str | None
    mp3s: tuple[str, ...]
    readalong: str
    made_with: str = ""  # the sci2audio version that made it ("" if the record has none)
    # the ids of the text-step plugins that made it (#669); a record without the list was
    # made with none, as every released one (D-852)
    plugins: frozenset[str] = frozenset()
    # the AI chooser's switch and model it was made with (#1645): the Listen page takes the
    # stored answers of that model, so it marks what was heard; a record without them was
    # made by the rules alone
    ai: bool = False
    ai_model: str = ""
    # how often a defined term was said in full (#1703): the Listen page keeps the uses
    # the audiobook kept short unmarked; a record without them was made with the defaults
    acronym_full_uses: int = 1
    acronym_scope: str = "chapter"
    # the kinds of item it leaves out with no notice (#2328): the Listen page runs the text
    # steps with them, or its text would hold notices the voice never read; a record
    # without them was made with none
    skipped_silently: frozenset[str] = frozenset()
    # the user's own words before a note's text (#2334), by language: the Listen page runs
    # the text steps with them, so a note's mark shows what was heard; a record without them
    # was made with the languages' own words
    footnote_hints: tuple[tuple[str, str], ...] = ()
    # the job's settings as the record holds them, for a Regenerate of a book made before
    # its chapter record kept them (#2349); None for a record not read from `audio.json`
    settings: Mapping[str, Any] | None = field(default=None, compare=False, repr=False)
    # what the voice was (`VoiceSource.version_of`) and how fast it was made: the estimate
    # before a Regenerate (#2351). "" and None where the record has none, or what no job
    # writes: the book plays all the same
    engine_version: str = field(default="", compare=False)
    characters_per_second: float | None = field(default=None, compare=False)
    personal: tuple[Abbreviation, ...] = ()

    @property
    def names(self) -> frozenset[str]:
        return frozenset(n for n in (self.m4b, *self.mp3s, self.readalong) if n is not None)

    def footnote_hint(self, language: str) -> str | None:
        """The hint the job handed the text steps for a document in `language`."""
        return JobSettings(footnote_hints=self.footnote_hints).footnote_hint(language)


class MadeBy(StrEnum):
    """Which sci2audio made an audiobook, against the one running (#2346)."""

    SAME = "same"
    OLDER = "older"
    NEWER = "newer"


def made_by(made_with: str, running: str = __version__) -> MadeBy:
    """Which version made the audiobook whose record names `made_with`, against `running`.
    The same is the same text, as the Listen page draws the marks only for (D-704b). A
    record naming none was made before v1.0, so older; so is a lower X.Y.Z, and the same
    X.Y.Z with more after it (`1.5.0.dev3` under `1.5.0`). A text with no X.Y.Z can't be
    placed, so it counts as newer: a newer version's book is never made again over (#2344
    decision 2), as making it again overwrites its files."""
    if made_with == running:
        return MadeBy.SAME
    if not made_with:
        return MadeBy.OLDER
    made, now = version_of(made_with), version_of(running)
    if made is None or now is None or made > now:
        return MadeBy.NEWER
    return MadeBy.OLDER


def bare_name(name: object) -> bool:
    """True for a plain file name: no folder part, not `.` or `..`, no NUL or drive."""
    if not isinstance(name, str) or not name or name in (".", ".."):
        return False
    if any(c in name for c in "/\\\x00:"):
        return False
    return PurePath(name).name == name


def silent_kinds(settings: Mapping[str, Any]) -> frozenset[str]:
    """The categories a record's `settings` name as skipped silently: none without the key,
    which a job writes only when there are some (#2328). ValueError for what no job writes:
    anything but a list of names, or a category that is also switched off, which the text
    steps refuse (`run_steps`)."""
    kinds = settings.get("skipped_silently", [])
    if not isinstance(kinds, list) or not all(isinstance(kind, str) for kind in kinds):
        raise ValueError("skipped_silently must be a list of categories")
    if both := set(kinds) & set(settings["switched_off"]):
        raise ValueError(f"both switched off and skipped silently: {', '.join(sorted(both))}")
    return frozenset(kinds)


def _speed_of(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        speed = float(value)
    except OverflowError:
        return None
    return speed if math.isfinite(speed) and speed > 0 else None


def recorded_hints(settings: Mapping[str, Any]) -> tuple[tuple[str, str], ...]:
    """The footnote hints a record's `settings` name, as `JobSettings` keeps them: none
    without the key, which a job writes only when one is not its language's default (#2334).
    ValueError for what no job writes."""
    return JobSettings(footnote_hints=settings.get("footnote_hints", ())).footnote_hints


def recorded_acronyms(settings: Mapping[str, Any]) -> tuple[int, str]:
    """How often a defined term was said in full and where that was counted, as a record's
    `settings` name them: the defaults without the keys, which a job writes only when they are
    not (#1703). Checked as a job takes them: ValueError for what no job writes."""
    acronyms = JobSettings(
        acronym_full_uses=settings.get("acronym_full_uses", 1),
        acronym_scope=settings.get("acronym_scope", "chapter"),
    )
    return acronyms.acronym_full_uses, acronyms.acronym_scope


def audio_record_of(text: str, document_id: str) -> AudioRecord:
    """The audio job's record of this document from the text of `audio.json`, checked;
    PlayerError("listen.broken") if it is not one."""
    try:
        data = json.loads(text)
        if data["format"] != "sci2audio-audio" or data["version"] != 1:
            raise PlayerError("listen.broken")
        # the document id is the first 16 hex digits of its SHA-256 (D-198)
        if str(data["source"]["sha256"])[:16] != document_id:
            raise PlayerError("listen.broken")
        files = data["files"]
        settings = data["settings"]
        ai = settings.get("ai") is True and isinstance(settings.get("ai_model"), str)
        # a value a job would refuse makes the record broken
        full_uses, scope = recorded_acronyms(settings)
        record = AudioRecord(
            personal=recorded_personal(data),
            voice=str(data["voice"]),
            switched_off=frozenset(str(c) for c in data["settings"]["switched_off"]),
            duration=float(data["duration"]),
            chunks=int(data["chunks"]["total"]) - int(data["chunks"]["skipped"]),
            m4b=files["m4b"],
            mp3s=tuple(files["mp3"]),
            readalong=files["readalong"],
            made_with=str(data.get("sci2audio", "")),
            plugins=frozenset(str(plugin["step"]) for plugin in data.get("plugins", ())),
            ai=ai,
            ai_model=settings["ai_model"] if ai else "",
            acronym_full_uses=full_uses,
            acronym_scope=scope,
            skipped_silently=silent_kinds(settings),
            footnote_hints=recorded_hints(settings),
            settings=settings,
            engine_version=str(data.get("engine_version") or ""),
            characters_per_second=_speed_of(data.get("characters_per_second")),
        )
    except PlayerError:
        raise
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise PlayerError("listen.broken") from None
    if not all(bare_name(n) for n in (*record.mp3s, record.readalong)) or not (
        record.m4b is None or bare_name(record.m4b)
    ):
        raise PlayerError("listen.broken")
    if not math.isfinite(record.duration):
        raise PlayerError("listen.broken")
    return record


# ---- finding the files -------------------------------------------------------------------


def in_folder(folder: Path, name: str) -> Path | None:
    """`<folder>/<name>` if `name` is a bare name and that is a regular file whose real
    location is in the folder itself (no link out of it); else None. A folder whose name
    is not text (a lone surrogate, which no file system takes) holds no file."""
    if not bare_name(name):
        return None
    path = folder / name
    try:
        real = path.resolve(strict=True)
        if real.parent != folder.resolve(strict=True) or not real.is_file():
            return None
    except (OSError, RuntimeError, ValueError):
        return None
    return path


@dataclass(frozen=True)
class Located:
    folder: Path
    readalong: ReadAlong
    name: str = ""  # the read-along file's name in the folder
    key: str = ""  # the book's stamp from its chapter record (`book_key`), if it has one


def readalong_agrees(record: AudioRecord, data: ReadAlong) -> bool:
    mp3s = tuple(c.mp3 for c in data.chapters if c.mp3 is not None)
    return (
        abs(data.duration - record.duration) <= TIME_TOLERANCE
        and len(data.chunks) == record.chunks
        and data.m4b == record.m4b
        and mp3s == record.mp3s
        and bool(data.chunks)
    )


# ---- a book that grows (#724, LW-02) --------------------------------------------------
#
# The audio job makes each chapter playable as soon as it is spoken (#723): its MP3 is in
# the output folder, the read-along file is written whole with it, and `chapters.json` in the
# working folder names every file with its size and SHA-256. `audio.json` comes only at the
# end. Until then the page draws the chapters the chapter record names, trusting nothing
# the record does not vouch for: the read-along file must be the one it names (size and
# SHA-256), list exactly its chapters' MP3s, and every MP3 must be there at its recorded
# size. The voice and the switched-off categories come from the web's own record (`Made`).
#
# Its timeline only grows: a chapter is added at the end, the ones before keep their
# times. So the stamp a listening position is kept with is the book's own key, the same
# while it grows and once it is done, not the read-along file's hash.


READALONG_SUFFIX = ".readalong.json"


def book_key(record: ChapterRecord, version: str = "") -> str:
    """The stamp of the book the chapter record describes: its settings and the sci2audio
    `version` that made it (`audio.json`, or the web's note while it grows; the running one
    while a command-line run, which keeps none, grows it). The same while
    the book grows, once it is done and when chapters are added later by that version (#726,
    the settings key holds no chapter choice); another for any other settings, and for the
    book made again by another version, where the same time is another sentence (#2348).
    With no version (an `audio.json` without one) it is the settings-only key every book
    had before #2348, which stays a legacy stamp of a versioned book."""
    parts = [record.settings, version] if version else [record.settings]
    data = json.dumps(parts, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()[:16]


def book_stamps(record: ChapterRecord, own: str) -> tuple[str, ...]:
    """The stamps a position in the book of `record` whose key is `own` is read with: its
    own key, then the keys it had before #2348 and before #726 (D-909)."""
    earlier = (book_key(record), legacy_book_key(record))
    return earlier if own == earlier[0] else (own, *earlier)


def legacy_book_key(record: ChapterRecord) -> str:
    """The book's stamp before #726, of its settings and its planned chapters: a position
    kept with it is still the book's (D-909)."""
    data = json.dumps([record.settings, list(record.planned)], separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Current:
    """The document's audiobook as the player finds it: its record (`audio.json`, or for a
    book that is still growing one made from the chapter record and `Made`), where it is,
    and for a growing book its chapter record."""

    record: AudioRecord
    located: Located
    growing: ChapterRecord | None = None
    # the document's chapters that play, in the read-along file's order, while a finished
    # book has some chapter's files gone (#1296): its record and read-along are then those
    # of these chapters alone. None: every chapter the record names plays
    kept: tuple[int, ...] | None = None


@dataclass(frozen=True)
class ChaptersTold:
    """Each of the document's chapters as a person is told it: `made` those whose files
    the chapter record names and vouches for where the audiobook is, `coming` those the
    running audio job will still make (planned, and not yet made or taken as they are in
    this run). With nothing made there is no folder the audiobook is in, so this says
    nothing of one (#1640)."""

    made: frozenset[int]
    coming: frozenset[int]

    def of(self, index: int) -> str:
        """ "generated", "generating" or "not-generated"."""
        if index in self.made:
            return "generated"
        return "generating" if index in self.coming else "not-generated"


@dataclass(frozen=True)
class ChapterStates(ChaptersTold):
    """Which of the document's chapters are made (#726), once one is: what is told of each
    (`ChaptersTold`), with `folder` where the audiobook is (a chapter added later goes
    there too) and `planned` every chapter the record has made or was asked for."""

    folder: Path
    planned: frozenset[int] = frozenset()


# ---- the laid-out document and the record's document ----------------------------------


def document_of(raw: bytes) -> tuple[Document, str]:
    """The document from the bytes of `document.json`, with their SHA-256.
    PlayerError("listen.broken") if they are not one."""
    try:
        data = json.loads(raw.decode("utf-8"))
        return from_data(Document, data), hashlib.sha256(raw).hexdigest()
    except (ValueError, TypeError, KeyError, RecursionError):
        raise PlayerError("listen.broken") from None


def recorded_source_of(text: str) -> str | None:
    """The document id the text of `audio.json` names, if it names one."""
    try:
        found = json.loads(text)["source"]["sha256"]
    except (ValueError, KeyError, TypeError, RecursionError):
        return None
    return found[:16] if isinstance(found, str) else None


# ---- the audiobook state ----------------------------------------------------------------


class AudiobookState(StrEnum):
    """What a document's audiobook is now, judged from what was seen on disk."""

    NONE = "none"
    # no finished record, and the book an unfinished run is making plays: its read-along
    # file and every chapter it lists are vouched for, and the web's note says what it is
    # made with (#724)
    GROWING = "growing"
    WHOLE = "whole"  # finished and whole: it plays
    # finished, some chapter's files gone, and the chapters still vouched for play (#1296)
    PARTIAL = "partial"
    FILES_GONE = "files-gone"  # finished, nothing plays, some chapter still vouched for (#1304)
    NOTHING_PLAYS = "nothing-plays"  # finished, and no chapter is vouched for (#1260)
    UNREADABLE = "unreadable"  # the record can't be read, or is another file's


PLAYS = frozenset({AudiobookState.GROWING, AudiobookState.WHOLE, AudiobookState.PARTIAL})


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


class FolderSeen(StrEnum):
    """What a look at a folder found."""

    THERE = "there"  # a folder that can be listed and entered
    # nothing is there: it was moved, renamed or deleted, a file stands in its place, its
    # drive is not connected, or its name is not text, which no folder's can be
    NOT_FOUND = "not-found"
    UNREADABLE = "unreadable"  # the system refuses to read it, or a folder above it


@dataclass(frozen=True)
class Lost:
    """The folder an audiobook was made in, while nothing of the book plays because that
    folder is not found, or (`unreadable`) because it can't be read. The two are told
    apart here, as what the person does about each differs: a folder not found is moved
    back or its drive connected, one that can't be read is opened to sci2audio."""

    folder: Path
    unreadable: bool = False


@dataclass(frozen=True)
class Heard:
    """A document's audiobook as the library shows it: its length, how far the person
    listened (None: never started, or the record is for another audiobook), whether the
    Listen page offers to continue from there (`continued_position`'s condition), and for
    a book with no `audio.json` yet its chapters ready and planned (#1066)."""

    duration: float
    time: float | None
    resume: bool = False
    chapters: tuple[int, int] | None = None

    @property
    def fraction(self) -> float | None:
        if self.time is None or self.duration <= 0:
            return None
        return min(1.0, max(0.0, self.time / self.duration))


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
    record or why there is none to use (NO_AUDIOBOOK: there is no file; BROKEN, also for a
    file that is not UTF-8, #1579), with the document id it names."""

    exists: bool = False
    record: AudioRecord | None = None
    problem: str | None = NO_AUDIOBOOK
    source_id: str | None = None


class FileSeen(Protocol):
    """A file some record names, found in a candidate folder (a regular file in that very
    folder): its size, SHA-256 and contents as a read-along file; None where it can't be
    read (or, for the read-along, is not one: a file that is not UTF-8 is none, #1579)."""

    @property
    def size(self) -> int | None: ...

    @property
    def sha256(self) -> str | None: ...

    @property
    def readalong(self) -> ReadAlong | None: ...


class Look(Protocol):
    """What the judgement is given: the records, the web's note of what an unfinished run
    makes the book with, the candidate folders in order, the files found in them, and the
    folder the audiobook was made in (None: not known) with what a look at a folder found."""

    @property
    def audio(self) -> AudioSeen: ...

    @property
    def chapters(self) -> ChapterRecord | None: ...

    @property
    def made(self) -> Made | None: ...

    @property
    def folders(self) -> tuple[Path | None, ...]: ...

    def file(self, folder: Path, name: str) -> FileSeen | None: ...

    @property
    def made_in(self) -> Path | None: ...

    def folder(self, folder: Path) -> FolderSeen: ...


@dataclass(frozen=True)
class SeenFile:
    size: int | None
    sha256: str | None = None
    readalong: ReadAlong | None = None


@dataclass(frozen=True)
class Seen:
    """What was seen, as plain values: the judgement without a disk."""

    audio: AudioSeen = AudioSeen()
    chapters: ChapterRecord | None = None
    made: Made | None = None
    folders: tuple[Path | None, ...] = ()
    files: Mapping[tuple[Path, str], SeenFile] = field(default_factory=dict)
    made_in: Path | None = None
    # what a look at each folder found; one not named here is there
    found: Mapping[Path, FolderSeen] = field(default_factory=dict)

    def file(self, folder: Path, name: str) -> SeenFile | None:
        return self.files.get((folder, name))

    def folder(self, folder: Path) -> FolderSeen:
        return self.found.get(folder, FolderSeen.THERE)


# ---- the judgement ---------------------------------------------------------------------------


def _usable(folders: Iterable[Path | None]) -> list[Path]:
    """The folders the player looks in: absolute ones, each once."""
    return list(dict.fromkeys(f for f in folders if f is not None and f.is_absolute()))


class Judgement:
    """What a look at one document's audiobook says, with `running` true while an audio job
    of the document runs and `passed` the chapters that job reports made or taken as they
    are so far in this run (its playable chapters), which it does not make again: a
    chapter's file deleted after the job passed it stays gone until another job. Nothing
    here touches the disk; every answer is worked out the first time it is asked, so the
    chapter states hash the chapter files only then. No field raises."""

    def __init__(self, look: Look, running: bool, passed: Iterable[int] = ()) -> None:
        self.look = look
        self.running = running
        self.passed = frozenset(passed)

    # -- the new answers

    @cached_property
    def state(self) -> AudiobookState:
        if self.plays is not None:
            if self.plays.growing is not None:
                return AudiobookState.GROWING
            return AudiobookState.WHOLE if self.plays.kept is None else AudiobookState.PARTIAL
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
        """What plays: the finished book whose files are all there, or the chapters of it
        still vouched for while some chapter's files are gone (#1296), else the book an
        audio job is making once a chapter of it plays (#724). Today's "whether it plays"."""
        found = self._found
        return found if isinstance(found, Current) else None

    @cached_property
    def stamps(self) -> tuple[str, ...]:
        """The stamps a listening position in what plays is kept with: the book's key, of
        its settings and the version that made it (#2348), then its keys before #2348 and
        #726 (D-909); the read-along file's hash for a book without a chapter record naming
        it. Empty while nothing plays or the file can't be read."""
        if self.plays is None:
            return ()
        located = self.plays.located
        if located.key:
            return self._stamps_of(located.key)
        stamp = self._hash16(located.folder, located.name)
        return () if stamp is None else (stamp,)

    @cached_property
    def folder(self) -> Path | None:
        """Where the audiobook is: the folder it plays from, else the one its chapter
        record's made chapters were found in."""
        if self.plays is not None:
            return self.plays.located.folder
        states = self.chapter_states
        return None if states is None else states.folder

    @cached_property
    def lost(self) -> Lost | None:
        """The folder the audiobook was made in, while nothing plays because that folder is
        not found or can't be read (`Lost`); else None. The person brings the folder back,
        opens it or makes the audiobook again: nothing is looked for anywhere else, as a
        folder found by searching could hold files the person never meant for this document.

        It holds for a finished book whose files are in none of the candidate folders, and
        for the book an unfinished run was making, which would play its chapters made so
        far were they there (#1638). A read-along file of another audiobook standing in a
        candidate folder has a message of its own. While an audio job of the document runs,
        the book is being made again. A folder still there, readable, whose files are gone
        keeps the missing-files message: nothing was moved, the files were deleted. With no
        folder known as the one it was made in, none is called that."""
        made_in = self.look.made_in
        if made_in is None or self.running or not self._expected_there:
            return None
        seen = self.look.folder(made_in)
        if seen is FolderSeen.THERE:
            return None
        return Lost(made_in, seen is FolderSeen.UNREADABLE)

    @property
    def _expected_there(self) -> bool:
        """True while the records describe a book that would play were its files where they
        were made: a finished one whose files are missing, or one an unfinished run left."""
        cause = self.cause
        if self.state is AudiobookState.NOTHING_PLAYS:
            return cause is not None and cause.key == MISSING
        if self.state is not AudiobookState.NONE or self.look.audio.problem != NO_AUDIOBOOK:
            return False
        record = self.look.chapters
        return (
            record is not None
            and not record.complete
            and bool(record.chapters)
            and self.look.made is not None
        )

    def place(self, index: int) -> int | None:
        """The place in the read-along file of the document's chapter `index`, as the
        chapter record says, counting only the chapters that play of a book with some
        chapter's files gone (#1296); None without a record, or while that chapter is not
        playable. A listening position kept by index is placed with it."""
        order = self._order
        if order is None or index not in order:
            return None
        return order.index(index)

    def index_at(self, place: int) -> int | None:
        """The document's index of the chapter at `place` in the read-along file, as the
        chapter record says (`place`); None without one."""
        order = self._order
        if order is None or not 0 <= place < len(order):
            return None
        return order[place]

    @cached_property
    def _order(self) -> tuple[int, ...] | None:
        """The document's index of each chapter in the read-along file that plays, in its
        order; None without a chapter record."""
        current = self.plays
        if current is not None and current.kept is not None:
            return current.kept
        record = self.look.chapters
        return None if record is None else tuple(c.index for c in record.chapters)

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
        the record is another file's (`recorded_source_of`)."""
        return self.look.audio.source_id

    @cached_property
    def listed(self) -> Listed | None:
        """Today's length as the library works it out: from the record and
        the first folder holding its read-along file, which is not checked further (that is
        the Listen page's job); for a book with no record, the book an audio job is making."""
        audio = self.look.audio
        if audio.record is None:
            return self._listed_growing()
        if self._partial is not None:
            return self._listed_partial(self._partial)
        record = audio.record
        for folder in self.look.folders:
            if folder is None or not folder.is_absolute():
                continue
            seen = self.look.file(folder, record.readalong)
            if seen is None:
                continue
            key = self._key_for(folder, record)
            stamp = key or self._hash16(folder, record.readalong)
            if stamp is None or seen.readalong is None:
                continue
            stamps = self._stamps_of(key) if key else (stamp,)
            return Listed(record.duration, stamps, Bounds.of(seen.readalong))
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
        coming = self._coming(record) - made
        planned = frozenset(c.index for c in record.chapters) | frozenset(record.planned)
        return ChapterStates(made, coming, folder, planned)

    @cached_property
    def chapters_told(self) -> ChaptersTold | None:
        """What is told of every chapter (#1640): the chapter states while a chapter is
        made; with none made, each chapter as not generated, or as one the running job will
        make, read from the chapter record as for a made book
        (`docs/decisions/2026-12-03-1295.md`). A job that has written no chapter record yet
        has told nothing of what it will make, so no chapter is called coming. None with
        neither a chapter record nor a running job: nothing is known of any chapter."""
        states = self.chapter_states
        if states is not None:
            return states
        record = self.look.chapters
        if record is None:
            return ChaptersTold(frozenset(), frozenset()) if self.running else None
        return ChaptersTold(frozenset(), self._coming(record))

    def _coming(self, record: ChapterRecord) -> frozenset[int]:
        """The chapters the record plans that the running job has not passed; none while
        no job runs."""
        return frozenset(record.planned) - self.passed if self.running else frozenset()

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

    @cached_property
    def readalong_gone(self) -> bool:
        """True while a finished book plays nothing because its read-along file alone is
        missing from the folder named as the one its files are no longer in: every other
        file its record names is there, and every chapter the chapter record made is still
        vouched for. What is missing is then that file, not any chapter's."""
        cause, record = self.cause, self.look.audio.record
        if cause is None or cause.key != MISSING or not cause.folder or record is None:
            return False
        folder = Path(cause.folder)
        if self.look.file(folder, record.readalong) is not None:
            return False
        if any(self.look.file(folder, name) is None for name in record.names - {record.readalong}):
            return False
        chapters = self.look.chapters
        if chapters is None:
            return True
        states = self.chapter_states
        made = frozenset() if states is None else states.made
        return all(chapter.index in made for chapter in chapters.chapters if chapter.files)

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
            key = self._key_for(folder, record)
            return Current(record, Located(folder, data, record.readalong, key))
        if not changed and first is not None:
            partial = self._partial_in(record, first)
            if partial is not None:
                return partial
        return Cause(CHANGED if changed else MISSING, str(first or ""))

    @property
    def _partial(self) -> Current | None:
        """What plays of a finished book some of whose chapter files are gone (#1296)."""
        current = self.plays
        return current if current is not None and current.kept is not None else None

    def _partial_in(self, record: AudioRecord, folder: Path) -> Current | None:
        """The chapters still vouched for of a finished book whose files are not all in
        `folder`, the first one looked in (#1296): only while its chapter record is
        complete and vouches for its read-along file there, which agrees with the record
        and names an MP3 for each of the record's chapters in their order, and only while
        some chapter, not every one, is vouched for. A chapter whose file is there but
        changed is gone too. The book plays from a read-along made in memory of these
        chapters alone; nothing is written."""
        chapters = self.look.chapters
        if chapters is None or not chapters.complete or not chapters.chapters:
            return None
        seen = self.look.file(folder, record.readalong)
        data = None if seen is None else seen.readalong
        if data is None or not readalong_agrees(record, data):
            return None
        key = self._key_for(folder, record)
        if not key or len(data.chapters) != len(chapters.chapters):
            return None
        for times, chapter in zip(data.chapters, chapters.chapters, strict=True):
            if times.mp3 is None or times.mp3 not in {f.name for f in chapter.files}:
                return None
        places = [
            n
            for n, chapter in enumerate(chapters.chapters)
            if chapter.files
            and all(self.vouched(folder, f.name, f.bytes, f.sha256) for f in chapter.files)
        ]
        if not places or len(places) == len(chapters.chapters):
            return None
        kept = keep_chapters(data, places)
        audio = replace(
            record,
            duration=kept.duration,
            chunks=len(kept.chunks),
            m4b=None,
            mp3s=tuple(c.mp3 for c in kept.chapters if c.mp3 is not None),
        )
        located = Located(folder, kept, record.readalong, key)
        return Current(audio, located, kept=tuple(chapters.chapters[n].index for n in places))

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
        # a step puts the next read-along file in place before the record names it, and
        # the last step the whole book's before its records are written (#1145): meanwhile
        # the newest pending entry vouches for the file in place, and the chapters the
        # record names play from it, so a page playing them never loses their files
        newer = record.newest_pending().get(entry.name)
        sizes = {f.name: f.bytes for c in record.chapters for f in c.files}
        mp3s = tuple(f.name for c in record.chapters for f in c.files if f.name.endswith(".mp3"))
        if len(mp3s) != len(record.chapters):
            return None
        for folder in _usable(self.look.folders):
            data = self._growing_readalong(folder, entry, newer, mp3s)
            if data is None:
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
                ai=made.ai,
                ai_model=made.ai_model,
                skipped_silently=made.skipped_silently,
                footnote_hints=made.footnote_hints,
                acronym_full_uses=made.acronym_full_uses,
                acronym_scope=made.acronym_scope,
            )
            # a command-line run keeps no version (`made_by_run`): its book is kept under the
            # running one's, which its `audio.json` will name once the run is done, so the
            # stamp stays when it is (#2348)
            key = book_key(record, made.version or __version__)
            return Current(audio, Located(folder, data, entry.name, key), record)
        return None

    def _growing_readalong(
        self,
        folder: Path,
        entry: RecordedFile,
        newer: RecordedFile | None,
        mp3s: tuple[str, ...],
    ) -> ReadAlong | None:
        """The read-along of the growing book's chapters `mp3s` in `folder`: the file the
        record's `entry` vouches for, listing exactly them; else the one its `newer` pending
        entry vouches for, listing them first, cut to them."""
        if self.vouched(folder, entry.name, entry.bytes, entry.sha256):
            data = self._readalong_in(folder, entry.name)
            if data is None or data.m4b is not None:
                return None
            return data if tuple(c.mp3 for c in data.chapters) == mp3s else None
        if newer is None or not self.vouched(folder, newer.name, newer.bytes, newer.sha256):
            return None
        data = self._readalong_in(folder, newer.name)
        if data is None or tuple(c.mp3 for c in data.chapters[: len(mp3s)]) != mp3s:
            return None
        return keep_chapters(data, range(len(mp3s)))

    def _readalong_in(self, folder: Path, name: str) -> ReadAlong | None:
        """The read-along file `name` in `folder` if it has chunks to play."""
        seen = self.look.file(folder, name)
        data = None if seen is None else seen.readalong
        return data if data is not None and data.chunks else None

    def _listed_partial(self, current: Current) -> Listed:
        """The library's length of a finished book that plays some of its chapters: what
        plays, with its chapters ready and the chapters it has (#1296, #1304)."""
        states = self.chapter_states
        planned = len(current.kept or ()) if states is None else len(states.planned)
        chapters = len(current.kept or ()), planned
        stamps = self._stamps_of(current.located.key)
        bounds = Bounds.of(current.located.readalong)
        return Listed(current.record.duration, stamps, bounds, chapters)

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

    def _key_for(self, folder: Path, audio: AudioRecord) -> str:
        """The key of the book `audio` describes, made by the version it names, if the
        chapter record vouches for its very read-along file."""
        record = self.look.chapters
        if record is None:
            return ""
        for entry in record.book:
            if entry.name == audio.readalong and self.vouched(
                folder, entry.name, entry.bytes, entry.sha256
            ):
                return book_key(record, audio.made_with)
        return ""

    def _stamps_of(self, key: str) -> tuple[str, ...]:
        """The stamps of the book whose key is `key`: it, then its earlier keys
        (`book_stamps`)."""
        record = self.look.chapters
        return (key,) if record is None or not key else book_stamps(record, key)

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


def judge(look: Look, running: bool = False, passed: Iterable[int] = ()) -> Judgement:
    """What `look` says about the audiobook, with `running` true while its job runs and
    `passed` the chapters that job reports made or taken so far (`Judgement`)."""
    return Judgement(look, running, passed)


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
        return self._readalong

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
    def _readalong(self) -> ReadAlong | None:
        if self.size is None:
            return None
        if self._memory is not None and self._key is not None:
            kept = self._memory.readalong(self._key)
            if kept is not None:
                return kept
        raw = self._contents
        if raw is None:
            return None
        try:
            data = from_json(raw.decode("utf-8"))
        except (UnicodeDecodeError, ReadAlongError):  # a file that is not UTF-8 is none (#1579)
            return None
        if self._memory is not None and self._key is not None:
            self._memory.keep_readalong(self._key, data)
        return data

    @cached_property
    def _contents(self) -> bytes | None:
        return self._read()

    def _read(self) -> bytes | None:
        try:
            return self._path.read_bytes()
        except OSError:
            return None


def folder_seen(folder: Path) -> FolderSeen:
    """What a look at `folder` finds: whether it can be listed and entered. Only the
    system's refusal (no permission, on it or on a folder above it) reads as a folder that
    can't be read; any other failure as one not found, a name that is not text too."""
    try:
        with os.scandir(folder):
            pass
        # listing needs the right to read a folder, its files the right to enter it
        os.stat(os.path.join(folder, os.curdir))
    except PermissionError:
        return FolderSeen.UNREADABLE
    except (OSError, ValueError):
        return FolderSeen.NOT_FOUND
    return FolderSeen.THERE


def record_file_in(work: Path) -> bool:
    """Today's "the record file exists" (`Audiobook.record_file`) alone, without making an
    object: one look at `audio.json`, no record read and no listing of `work`."""
    return (work / AUDIO_RECORD).is_file()


class Records:
    """The app's records in one working folder as one request reads them, each once. The
    small ones are read when this is made, so an object is one observation: a job that
    writes between two fields' first asks would otherwise give an answer it gives neither
    before nor after. Only the laid-out document, large and asked by few, waits until it is
    asked. Each record is read by its name, as the app writes it, and a record that is
    missing, broken or not this document's is a value: the working folder need not be
    listable (#1537), and one that can't be entered holds records that can't be read
    (BROKEN). A working folder that does not exist holds no records: an audiobook never
    made on the command line (`sci2audio listen` says so). Making this never raises. The
    web's own records are the web's to read (`web.audiobook`)."""

    def __init__(self, work: Path, document_id: str) -> None:
        self.work = work
        self.document_id = document_id
        self.audio = self._audio()
        self.chapters: ChapterRecord | None = read_record(work)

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
        except (OSError, UnicodeDecodeError):  # not UTF-8: broken as any other (#1579)
            return AudioSeen(exists, None, BROKEN)
        source_id = recorded_source_of(text)
        try:
            return AudioSeen(exists, audio_record_of(text, self.document_id), None, source_id)
        except PlayerError as error:
            return AudioSeen(exists, None, error.key, source_id)

    @cached_property
    def document(self) -> tuple[Document, str] | None:
        """The laid-out document the audio job read, with the SHA-256 of its file."""
        try:
            return document_of((self.work / DOCUMENT_RECORD).read_bytes())
        except (OSError, PlayerError):
            return None


def made_by_run(records: Records) -> Made | None:
    """What the unfinished run in `records`' working folder makes the book with, as the
    run's own records keep it: what the judgement needs to call a command-line book growing
    (#1530), which has no note of the web's. The voice, the categories switched off or
    skipped silently and the footnote hints come from the chapter record's made-with record,
    which counts only as its hash (`settings`) says it is, and only while the laid-out document
    written with it (`document.json`) is the file `records` are asked for: the command line
    names the working folder after the file, so another version or another file of that name
    shares it. The record keeps neither the sci2audio version nor which plugin steps ran, so
    neither is claimed: the Listen page then draws no marks (D-704b) and runs no plugin step
    (D-852). None where the records don't say; a record made before #725 keeps no made-with
    record, and one of another shape than the run writes (`MadeWith.for_run`) is no trusted
    record.

    The two checks show that the records in the working folder belong together and that
    `document.json` names this file; they do not tie the chapters `chapters.json` vouches
    for to that document's content, so a folder made by hand can pair another book's
    chapters with this file, as on the web's growing path."""
    record = records.chapters
    if record is None or record.complete or not record.chapters or record.made is None:
        return None
    made = record.made
    if settings_key(made) != record.settings:
        return None
    shaped = _made_with_shape(made)
    if shaped is None:
        return None
    found = records.document
    if found is None or found[0].content.source.sha256[:16] != records.document_id:
        return None
    voice, switched_off, silent, hints = shaped
    return Made(voice, switched_off, frozenset(), "", skipped_silently=silent, footnote_hints=hints)


_CATEGORIES = frozenset(str(c) for c in Category)


def _made_with_shape(
    made: dict[str, Any],
) -> tuple[str, frozenset[str], frozenset[str], tuple[tuple[str, str], ...]] | None:
    """The voice, the categories switched off and skipped silently and the footnote hints of
    a made-with record that has the parts the run writes, each of its type: `voice` the
    engine, its version and the voice, all text; `settings` with `switched_off` a list of
    known categories and, where they are named, `skipped_silently` one of others
    (`silent_kinds`) and `footnote_hints` ones a job takes (`recorded_hints`); `output` and
    `book`.
    A key besides them is kept, as the hash binds it and the made-with view keeps one it
    does not know (`MadeWith`). None for any other shape."""
    voice, settings = made.get("voice"), made.get("settings")
    if not (isinstance(voice, list) and len(voice) == 3 and all(isinstance(v, str) for v in voice)):
        return None
    if not isinstance(settings, dict):
        return None
    switched_off = settings.get("switched_off")
    if not (
        isinstance(switched_off, list)
        and all(isinstance(c, str) and c in _CATEGORIES for c in switched_off)
    ):
        return None
    try:
        silent, hints = silent_kinds(settings), recorded_hints(settings)
    except ValueError:
        return None
    if not silent <= _CATEGORIES:
        return None
    if not (isinstance(made.get("output"), dict) and isinstance(made.get("book"), list)):
        return None
    return voice[2], frozenset(switched_off), silent, hints


class Disk:
    """The observation on the local file system for one request: the only code of this
    module that reads the disk. Each working folder's records, each file, each folder and
    the settings are read at most once, through `memory` (the server's, or none) across
    requests."""

    def __init__(self, memory: FileMemory | None = None) -> None:
        self._memory = memory
        self._records: dict[tuple[Path, str], Records] = {}
        self._files: dict[tuple[Path, str], _DiskFile | None] = {}
        self._folders: dict[Path, FolderSeen] = {}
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

    def folder(self, folder: Path) -> FolderSeen:
        """What a look at `folder` finds (`folder_seen`)."""
        if folder not in self._folders:
            self._folders[folder] = folder_seen(folder)
        return self._folders[folder]

    def settings(self, file: Path) -> JobSettings:
        if file not in self._settings:
            self._settings[file] = load_settings(file)[0]
        return self._settings[file]


@dataclass(frozen=True)
class _Observed:
    """A document's look on the disk: its records, the candidate folders, the files, and
    the web's note of what an unfinished run makes the book with and the folder the
    audiobook was made in, as the caller gave them."""

    records: Records
    folders: tuple[Path | None, ...]
    disk: Disk
    made: Made | None = None
    made_in: Path | None = None

    @property
    def audio(self) -> AudioSeen:
        return self.records.audio

    @property
    def chapters(self) -> ChapterRecord | None:
        return self.records.chapters

    def file(self, folder: Path, name: str) -> FileSeen | None:
        return self.disk.file(folder, name)

    def folder(self, folder: Path) -> FolderSeen:
        return self.disk.folder(folder)


# ---- the object -----------------------------------------------------------------------------


class Audiobook(Judgement):
    """A document's audiobook as one look sees it: the judgement of what was seen, with the
    records it was judged from. `document` is the file's id its records name, `folders`
    the only folders it may be in (the candidate folders in order, or the one folder
    given), `made` the note of what an unfinished run makes it with: the web's, or for a
    command-line audiobook the run's own records' (`made_by_run`); None: no note, so no
    book grows. `made_in` is the folder the audiobook was made in, where the caller knows
    it (None: not known, so no folder is called lost). `running` and `passed` say what the
    running job of the document has done, as the caller knows it from that job
    (`Judgement`)."""

    def __init__(
        self,
        *,
        document: str,
        records: Records,
        folders: tuple[Path | None, ...],
        disk: Disk,
        running: bool,
        made: Made | None = None,
        made_in: Path | None = None,
        passed: Iterable[int] = (),
    ) -> None:
        super().__init__(_Observed(records, folders, disk, made, made_in), running, passed)
        self.document = document
        self.work = records.work
        self.folders = folders
        self._records = records

    @property
    def laid_out(self) -> Document | None:
        """The laid-out document the audio job read (`document.json`), or None: it can't be
        read (`web.player.load_document` says "listen.broken")."""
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


def audiobook_in(work: Path, document_id: str, folder: Path) -> Audiobook:
    """The audiobook of `document_id` in its working folder, looked for in `folder` only,
    with nothing remembered from earlier and no note of the web's: what `sci2audio listen`
    asks of the one folder it was given (D-295). A book an unfinished run is making grows
    by what the run's own records say it is made with (`made_by_run`, #1530)."""
    disk = Disk()
    records = disk.records(work, document_id)
    return Audiobook(
        document=document_id,
        records=records,
        folders=(folder,),
        disk=disk,
        running=False,
        made=made_by_run(records),
    )
