"""The read-along player's data (#78, OU-02, D-294 to D-303): what the listen page shows.

Three files tell the player everything (D-165, D-102): the audio job's `document.json`
(the laid-out document whose block text the read-along points at) and `audio.json` in the
document's working folder, and the read-along file in the output folder next to the
audio. The app's records keep no folders (they are machine-specific), so the web's audio
task writes its own small record, `audiobook.json`, with the output folder (D-295).

Nothing in these files is trusted as a path (D-295, D-192 to D-209): the record must name
this document and an absolute folder; the folder is only ever the recorded one, one of the
project's own audiobook folders (`project.json`, D-749), the saved output folder or the
server's default (earlier audiobooks sit flat there); file names must be bare names listed
in `audio.json`; a file is opened only as `<folder>/<name>` and must be a regular file in
that very folder; and the read-along file must agree with `audio.json` (duration and
chunk count) before any of its files is served or shown. The page also checks that every
span lies inside its block: a wrong highlight is worse than none.

The page itself (D-297): the blocks of the chapters in the audiobook, in reading order,
without furniture, with a marker where a new printed page starts; every chunk with a
non-empty span is one element around exactly its characters; a placeholder whose notice
was read is a notice box (D-299), and one skipped silently a box of its own that is no
element, as no chunk reads it (#2328). A chunk whose span holds nothing to speak (a lone
"-" of an audiobook made before #652) is drawn as an empty span is: it gets no element of
its own.
"""

from __future__ import annotations

import itertools
import json
import math
import statistics
import threading
import unicodedata
from collections import OrderedDict
from collections.abc import Callable, Collection, Hashable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

from sci2audio import __version__
from sci2audio.app import find_chapters
from sci2audio.app.audiobook import (
    DOCUMENT_RECORD,
    AudioRecord,
    Bounds,
    Current,
    Made,
    PlayerError,
    Position,
    book_key,
    document_of,
    in_folder,
    legacy_book_key,
    recorded_acronyms,
    recorded_hints,
    silent_kinds,
)
from sci2audio.app.chapters import Chapter
from sci2audio.app.choices import CHOICES_FILE, ChoiceFile
from sci2audio.app.chooser import ChoiceStore, questions_of, stored_choices
from sci2audio.app.files import write_texts
from sci2audio.app.placing import item_sentences
from sci2audio.app.playable import ChapterRecord, read_record
from sci2audio.app.report import Pages
from sci2audio.app.sentences import SentenceMap, leading_chunks, sentence_map, silent_chunks
from sci2audio.core import (
    Anchor,
    Block,
    BlockKind,
    Document,
    Edit,
    EditKind,
    Section,
    Span,
    SpanError,
    TextLine,
)
from sci2audio.core.document import PLACEHOLDER_KINDS
from sci2audio.output import ReadAlong
from sci2audio.textprep import (
    BUILT_IN_STEPS,
    Category,
    CodeNoticeStep,
    FootnoteStep,
    FootnoteTextStep,
    FormulaNoticeStep,
    Glossary,
    LineEndHyphenStep,
    PluginInfo,
    Status,
    StepContext,
    StepRun,
    TableFigureNoticeStep,
    TextStep,
    build_glossary,
    choose_expansions,
    note_number,
    run_steps,
    unspoken,
)
from sci2audio.textprep.personal import Abbreviation
from sci2audio.web.figures import Catalog, Shown
from sci2audio.web.glossary import TermRow, term_marks, term_rows
from sci2audio.web.item_references import Named, named_items

RECORD = "audiobook.json"  # the web's own record of where the audiobook went (D-295)
RECORD_FORMAT = "sci2audio-web-audiobook"
RECORD_VERSION = 1
POSITION = "position.json"  # where the person stopped listening (#153)
POSITION_FORMAT = "sci2audio-web-position"
POSITION_VERSION = 1
POSITION_LIMIT = 4096  # bytes: a record is about 150; a larger file is not ours
REGENERATE = "regenerate.json"  # what a Regenerate keeps of the book it replaces (#2350)
REGENERATE_FORMAT = "sci2audio-web-regenerate"
REGENERATE_VERSION = 1
REGENERATE_LIMIT = 4 << 20  # bytes: a sentence, a few stamps and the chapters' titles


# ---- the web's record (D-295) -----------------------------------------------------------


def write_record(work: Path, document_id: str, folder: Path, made: Made | None = None) -> None:
    """Note where the audio job of `document_id` writes its audiobook and, while it runs,
    what it makes it with (`made`, an optional key older versions ignore). Raises OSError."""
    data: dict[str, Any] = {
        "format": RECORD_FORMAT,
        "version": RECORD_VERSION,
        "document": document_id,
        "folder": str(folder.absolute()),
    }
    if made is not None:
        data["made"] = {
            "voice": made.voice,
            "switched_off": sorted(made.switched_off),
            "plugins": sorted(made.plugins),
            "sci2audio": made.version,
        }
        if made.ai:  # only then, so a record made without the chooser is as it was (#1660)
            data["made"].update(ai=True, ai_model=made.ai_model)
        if made.skipped_silently:  # only then too (#2328)
            data["made"]["skipped_silently"] = sorted(made.skipped_silently)
        if made.footnote_hints:  # and then (#2335)
            data["made"]["footnote_hints"] = dict(made.footnote_hints)
        if made.acronym_full_uses != 1:  # and the acronym settings not at their defaults (#2436)
            data["made"]["acronym_full_uses"] = made.acronym_full_uses
        if made.acronym_scope != "chapter":
            data["made"]["acronym_scope"] = made.acronym_scope
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    write_texts({work / RECORD: text}, overwrite=True)


def web_record_of(text: str, document_id: str) -> tuple[Path | None, Made | None]:
    """The folder and the made-with note the web's record holds, read from its text: the
    folder if the record is ours, for this document, and the folder an absolute path; a
    note counts only in a record whose folder does."""
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):  # deep nesting: every page reads it (#389)
        return None, None
    folder = _folder_of(data, document_id)
    return (None, None) if folder is None else (folder, _made_of(data))


def _made_of(data: dict[str, Any]) -> Made | None:
    try:
        made = data["made"]
        voice, version = made["voice"], made["sci2audio"]
        switched_off, plugins = made["switched_off"], made["plugins"]
    except (ValueError, KeyError, TypeError):
        return None
    if not (
        isinstance(voice, str)
        and isinstance(version, str)
        and isinstance(switched_off, list)
        and isinstance(plugins, list)
        and all(isinstance(c, str) for c in (*switched_off, *plugins))
    ):
        return None
    try:
        silent, hints = silent_kinds(made), recorded_hints(made)
        full_uses, scope = recorded_acronyms(made)
    except ValueError:
        return None
    found = Made(
        voice,
        frozenset(switched_off),
        frozenset(plugins),
        version,
        skipped_silently=silent,
        footnote_hints=hints,
        acronym_full_uses=full_uses,
        acronym_scope=scope,
    )
    ai, model = made.get("ai"), made.get("ai_model")
    if ai is True and isinstance(model, str) and model:
        return replace(found, ai=True, ai_model=model)
    return found


def _folder_of(data: Any, document_id: str) -> Path | None:
    if not isinstance(data, dict):
        return None
    folder = data.get("folder")
    if (
        data.get("format") != RECORD_FORMAT
        or data.get("version") != RECORD_VERSION
        or data.get("document") != document_id
        or not isinstance(folder, str)
        or "\x00" in folder
    ):
        return None
    path = Path(folder)
    return path if path.is_absolute() else None


# ---- the listening position (#153) -----------------------------------------------------
#
# The server picks a new port on every run, so the browser's storage, kept per origin,
# forgets where a person stopped. The position is kept in the document's working folder
# instead, next to `audiobook.json`, stamped with the hash of the read-along file it is a
# time in: a new audiobook (a rerun, from the web or the command line) has a new file, so
# an old position no longer fits and is dropped. A record that does not fit is ignored,
# never an error.


def _laid_out(work: Path) -> tuple[int, ...] | None:
    """Which file the laid-out document in `work` is: the app puts a new one in place under
    another inode, so a file of the same name and size is still told apart. None without
    one."""
    try:
        found = (work / DOCUMENT_RECORD).stat()
    except OSError:
        return None
    return (found.st_dev, found.st_ino, found.st_size, found.st_mtime_ns)


def write_position(work: Path, document_id: str, stamp: str, position: Position) -> None:
    """Keep where the person stopped (atomically: a failed write leaves the old record).
    Every write has its own temporary name (#778), so saves at once both succeed and the
    later rename wins; the server saves through `PositionSaves`. Raises OSError."""
    data: dict[str, Any] = {
        "format": POSITION_FORMAT,
        "version": POSITION_VERSION,
        "document": document_id,
        "audiobook": stamp,
        "chapter": position.chapter,
        "time": position.time,
    }
    if position.index is not None and position.within is not None:
        data.update(index=position.index, within=position.within)
    write_texts({work / POSITION: json.dumps(data) + "\n"}, overwrite=True)


@dataclass(frozen=True)
class Regenerating:
    """What an unfinished Regenerate keeps of the book it replaces (#2350), so the listening
    position can be moved once the new book is whole: the old book's `stamps`
    (`Audiobook.stamps`), and where the person was in it, as the sentence's `anchor` (None:
    it has none of its own, `app.placing.sentence_at`), the chapter's `index` in the
    document (None: not known) and the time `within` it. Without a kept position all three
    are None. `chapters` are the titles of every chapter that version found in the document
    (None: not known): the new book's version can find that chapter at another index, and
    runs of yet others can lie between the two, so the index stays the old book's (#2396)."""

    stamps: tuple[str, ...]
    anchor: Anchor | None = None
    index: int | None = None
    within: float | None = None
    chapters: tuple[str, ...] | None = None

    @property
    def kept(self) -> bool:
        """Whether a position was kept for the old book: one always has a time within."""
        return self.within is not None


@dataclass(frozen=True)
class Moved:
    """Where a Regenerate moved the listening position to (#2344 decision 6): `placed` is
    "sentence", "chapter" or "start", with the position written, or None at the start,
    where none is kept."""

    placed: str
    position: Position | None


@dataclass
class PositionSaves:
    """The turns of one server run's writes of a listening position (#790): the player's
    saves and the audio job's read-then-write of the kept position (`change`) hold one
    lock, so a save that lands while the job rewrites the record is not overwritten by the
    older place the job read. Each write has its own temporary name (#778), so the lock
    guards only the read-then-write, not a rename. A save is about 150 bytes: the wait is
    short.

    A Regenerate's turns (#2350) read and write `regenerate.json` with the position. Its
    presence says that a Regenerate is unfinished; `_replacing` adds what no file can say:
    the working folders whose old book a run of this server is about to replace, with that
    book's stamps, from the run's first turn until its first file is written, and how that
    book's laid-out document was then (`_laid_out`)."""

    lock: threading.Lock = field(default_factory=threading.Lock)
    _replacing: dict[Path, frozenset[str]] = field(default_factory=dict)
    _laid_out: dict[Path, tuple[int, ...] | None] = field(default_factory=dict)

    def save(self, work: Path, document_id: str, stamp: str, position: Position) -> bool:
        """`write_position` in turn. False, with nothing written, for a stamp of the book a
        Regenerate is about to replace: it has read the position it will move, so a request
        that looked at that book before is too late. Raises OSError."""
        with self.lock:
            if stamp in self._replacing.get(work, frozenset()):
                return False
            write_position(work, document_id, stamp, position)
            return True

    def change(
        self,
        work: Path,
        document_id: str,
        stamp: str,
        change: Callable[[Position], Position | None],
        *,
        legacy: tuple[str, ...] = (),
    ) -> None:
        """Read the position recorded for this audiobook, kept with its stamp `stamp` or one
        of its earlier stamps (`legacy`, `Audiobook.stamps`), and write what `change` makes
        of it with `stamp`, in one turn; nothing is written for no record or a `change` that
        gives None. Raises OSError."""
        with self.lock:
            position = recorded_position(work, document_id, stamp, legacy)
            if position is None:
                return
            changed = change(position)
            if changed is not None:
                write_position(work, document_id, stamp, changed)

    def forget_unless(self, work: Path, document_id: str, stamp: str) -> None:
        """Remove the position unless it is recorded with the audiobook's own stamp `stamp`
        (none for ""), never one of its earlier stamps: a book made again by another version
        keeps today's settings-only key among them, and the old time is another sentence in
        it (#2348); the job's start has moved a position of the same book to its own stamp
        (`change`). The read and the removal take one turn (#839), so a save that lands
        between them is written after the removal, not removed with it. Raises OSError."""
        with self.lock:
            if not stamp or kept_position(work, document_id, (stamp,)) is None:
                remove_position(work)

    def start_regenerate(
        self,
        work: Path,
        document_id: str,
        keep: Callable[[Regenerating | None], Regenerating | None],
    ) -> bool:
        """A Regenerate starts: `keep` is given what a Regenerate that did not finish left
        in `regenerate.json` (None: nothing of ours), reads the position of the old book,
        and answers what the file holds from now on. The very same answer leaves the file as
        it is, as the run that finishes a stopped Regenerate does; another one is written,
        and the old book's stamps are refused from then on (`save`). True if it was written.
        Raises OSError.

        The file, in the document's working folder beside `position.json`:
        `format` "sci2audio-web-regenerate", `version` 1, `document` the document's id,
        `stamps` the stamps of the book being replaced, and of the position kept in it
        `anchor` (`block`, `start`, `end`, `text`, as a capture's, or null), `index` (the
        chapter's index in the document, or null) and `within` (seconds into that chapter);
        all three null when no position was kept; `chapters` the titles of all the chapters
        the old book's version found in the document, or null."""
        with self.lock:
            left = regenerating(work, document_id)
            found = keep(left)
            if found is None or found is left:
                return False
            _write_regenerating(work, document_id, found)
            self._replacing[work] = frozenset(found.stamps)
            self._laid_out[work] = _laid_out(work)
            return True

    def replacing(self, work: Path) -> bool:
        """Whether a Regenerate of this server runs on the book in `work` and has written
        no file of the new one yet."""
        with self.lock:
            return work in self._replacing

    def unreplaced(self, work: Path) -> bool:
        """`replacing`, and the laid-out document in `work` is still the one the Regenerate
        found as it began (#2466). The run's first write takes that document before any
        other record or file of the old book, so what a request read of the book before it
        asks this is all the old book's, never half of it the new one's."""
        with self.lock:
            if work not in self._replacing:
                return False
            found = self._laid_out.get(work)
            return found is not None and found == _laid_out(work)

    def first_file_written(self, work: Path) -> None:
        """What is in `work` from now on is the new book, also under a stamp the old had."""
        with self.lock:
            self._replaced(work)

    def _replaced(self, work: Path) -> None:
        self._replacing.pop(work, None)
        self._laid_out.pop(work, None)

    def end_regenerate(self, work: Path, *, untouched: bool) -> None:
        """A Regenerate ended before its book was whole. With the old book `untouched`
        nothing is left to finish, so `regenerate.json` goes; else it stays for the run
        that finishes it. Raises OSError."""
        with self.lock:
            self._replaced(work)
            if untouched:
                (work / REGENERATE).unlink(missing_ok=True)

    def move(
        self,
        work: Path,
        document_id: str,
        stamp: str,
        landing: Callable[[Regenerating], Moved | None],
        heard: Callable[[Position], float | None],
    ) -> Moved | None:
        """A Regenerate has made its book, whose own stamp is `stamp`: the position goes
        where `landing` puts the one kept in the old book (`carry`), and `regenerate.json`
        goes with it. Raises OSError, with both files as they were unless the position was
        written already."""
        with self.lock:
            self._replaced(work)
            left = regenerating(work, document_id)
            moved = self._carried(work, document_id, stamp, left, landing, heard)
            (work / REGENERATE).unlink(missing_ok=True)
            return moved

    def carry(
        self,
        work: Path,
        document_id: str,
        stamp: str,
        left: Regenerating | None,
        landing: Callable[[Regenerating], Moved | None],
        heard: Callable[[Position], float | None],
    ) -> Moved | None:
        """A job has made the book whose own stamp is `stamp`, and `left` is where the
        person was in the book before it (None or not `kept`: nowhere). That place goes where
        `landing` puts it (None: nowhere, so the position is removed and the book starts at
        its start), unless a position kept under `stamp` is as far into the book or further,
        by its time there (`heard`, None: no place in it): that is newer listening and stays
        as it is (#2464). None for that, and when no place was kept: then any position but
        one under `stamp` is removed, as by an ordinary Make (`forget_unless`). Raises
        OSError."""
        with self.lock:
            return self._carried(work, document_id, stamp, left, landing, heard)

    def _carried(
        self,
        work: Path,
        document_id: str,
        stamp: str,
        left: Regenerating | None,
        landing: Callable[[Regenerating], Moved | None],
        heard: Callable[[Position], float | None],
    ) -> Moved | None:
        saved = kept_position(work, document_id, (stamp,))
        if left is None or not left.kept:
            if saved is None:
                remove_position(work)
            return None
        moved = landing(left) or Moved("start", None)
        if saved is not None:
            at = heard(saved)
            there = 0.0 if moved.position is None else moved.position.time
            if at is not None and at >= there:
                return None
        if moved.position is None:
            remove_position(work)
        else:
            write_position(work, document_id, stamp, moved.position)
        return moved

    def drop_regenerate(self, work: Path, document_id: str, old: frozenset[str]) -> None:
        """An ordinary audio job starts: an unfinished Regenerate is given up, and a
        position under one of its `old` stamps goes with it, before the job could carry it
        into its own book at the old time (`change`, which reads the settings-only key as
        the new book's too; #2344 decision 7). Raises OSError."""
        with self.lock:
            if kept_position(work, document_id, tuple(old)) is not None:
                remove_position(work)
            (work / REGENERATE).unlink(missing_ok=True)


def _write_regenerating(work: Path, document_id: str, found: Regenerating) -> None:
    anchor = found.anchor
    data = {
        "format": REGENERATE_FORMAT,
        "version": REGENERATE_VERSION,
        "document": document_id,
        "stamps": list(found.stamps),
        "anchor": None if anchor is None else asdict(anchor),
        "index": found.index,
        "within": found.within,
        "chapters": found.chapters,
    }
    write_texts({work / REGENERATE: json.dumps(data) + "\n"}, overwrite=True)


def regenerating(work: Path, document_id: str) -> Regenerating | None:
    """What a Regenerate of this document that has not finished keeps of the old book
    (`PositionSaves.start_regenerate` says what the file holds); None for no file, or one
    that is not ours."""
    path = work / REGENERATE
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > REGENERATE_LIMIT:
            return None
        data = json.loads(path.read_text(encoding="utf-8"), parse_constant=_no_constant)
        if (data["format"], data["version"], data["document"]) != (
            REGENERATE_FORMAT,
            REGENERATE_VERSION,
            document_id,
        ):
            return None
        stamps, anchor = data["stamps"], data["anchor"]
        index, within = data["index"], data["within"]
        chapters = data.get("chapters")
        if not (isinstance(stamps, list) and stamps and all(isinstance(s, str) for s in stamps)):
            return None
        if anchor is not None:
            block, start, end, text = (anchor[key] for key in ("block", "start", "end", "text"))
            if not (all(map(_is_index, (block, start, end))) and isinstance(text, str)):
                return None
            anchor = Anchor(block, start, end, text)
        if not ((index is None or _is_index(index)) and (within is None or _is_time(within))):
            return None
        within = None if within is None else float(within)
        if chapters is not None:
            if not (isinstance(chapters, list) and all(isinstance(t, str) for t in chapters)):
                return None
            chapters = tuple(chapters)
    except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError):
        return None
    return Regenerating(tuple(stamps), anchor, index, within, chapters)


def _is_index(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _is_time(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    return math.isfinite(value) and value >= 0


def remove_position(work: Path) -> None:
    """Forget the position (a new audiobook was made). Raises OSError."""
    (work / POSITION).unlink(missing_ok=True)


def continued_position(
    work: Path,
    document_id: str,
    stamps: tuple[str, ...],
    bounds: Bounds,
    place: Callable[[int], int | None],
) -> Position | None:
    """Where the person stopped in the audiobook whose stamps and chapter places are given
    (`Audiobook.stamps`, `Audiobook.place`, #1536), worth offering to continue from: None
    if there is no such record, it does not fit, or nothing is left to continue, before
    the first sentence ended or after the last one ended."""
    position = placed_position(kept_position(work, document_id, stamps), bounds, place)
    if position is None or not bounds.continues(position):
        return None
    return position


def placed_position(
    position: Position | None, bounds: Bounds, place: Callable[[int], int | None]
) -> Position | None:
    """`position` placed by its chapter's index and the time inside it, where it keeps
    them (D-909): a chapter added or gone before it moves its place and its book time.
    None for one in a chapter that does not play now (#1296), which nothing is made up for;
    a position without an index is as it was kept."""
    if position is None or position.index is None or position.within is None:
        return position
    at = place(position.index)
    if at is None:
        return None
    if at >= len(bounds.starts):
        return position
    return replace(position, chapter=at, time=bounds.starts[at] + position.within)


def recorded_position(
    work: Path, document_id: str, stamp: str, legacy: tuple[str, ...] = ()
) -> Position | None:
    """The position the record keeps for this audiobook (`stamp`, and its earlier stamps
    `legacy`) of this document, read without the read-along file: None for no record, a
    record of something else, or one that is not ours. A record kept before #726 with the
    book's stamp of then (`legacy_book_key`) is this book's too (D-909). The job's turns of
    the position (`PositionSaves`) read it so, with the stamps of the audiobook they keep
    it for."""
    return kept_position(work, document_id, (*_stamps(work, stamp), *legacy))


def kept_position(work: Path, document_id: str, stamps: tuple[str, ...]) -> Position | None:
    """`recorded_position` with the audiobook's stamps already known (`Audiobook.stamps`,
    #1532): a page that asked the audiobook object reads no chapter record for them. None
    without a stamp: no position can be this audiobook's."""
    if not stamps:
        return None
    path = work / POSITION
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > POSITION_LIMIT:
            return None
        data = json.loads(path.read_text(encoding="utf-8"), parse_constant=_no_constant)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    chapter, time = data.get("chapter"), data.get("time")
    if (
        data.get("format") != POSITION_FORMAT
        or data.get("version") != POSITION_VERSION
        or data.get("document") != document_id
        or data.get("audiobook") not in stamps
        or not isinstance(chapter, int)
        or isinstance(chapter, bool)
        or not isinstance(time, int | float)
        or isinstance(time, bool)
        or not math.isfinite(time)
    ):
        return None
    index, within = data.get("index"), data.get("within")
    if (
        isinstance(index, int)
        and not isinstance(index, bool)
        and index >= 0
        and isinstance(within, int | float)
        and not isinstance(within, bool)
        and math.isfinite(within)
        and within >= 0
    ):
        return Position(chapter, float(time), index, float(within))
    return Position(chapter, float(time))


def _stamps(work: Path, stamp: str) -> tuple[str, ...]:
    """`stamp`, and the book's stamp before #726 when `stamp` is its book's key."""
    record = read_record(work)
    if record is not None and stamp and book_key(record) == stamp:
        return (stamp, legacy_book_key(record))
    return (stamp,)


def _no_constant(name: str) -> None:
    raise ValueError(f"{name} is not a time")


@dataclass(frozen=True)
class Planned:
    """A chapter the audio job was asked to speak: its index in the document, its title,
    and its place in the read-along file once it is playable (else None)."""

    index: int
    title: str
    chapter: int | None


# whether `<folder>/<name>` is there with this size and SHA-256 (D-750): the audiobook
# object's look, which hashes a file once and remembers its digest by file version
Vouched = Callable[[Path, str, int, str], bool]


def planned_chapters(record: ChapterRecord, document: Document) -> list[Planned]:
    """Every chapter the job was asked to speak, in the job's order, with its place in the
    read-along file once it is playable. A chapter the voice failed on entirely gets no
    file (D-162) and so never a place."""
    titles = {chapter.index: chapter.title for chapter in find_chapters(document)}
    places = {chapter.index: n for n, chapter in enumerate(record.chapters)}
    for chapter in record.chapters:
        titles[chapter.index] = chapter.title
    return [
        Planned(index, titles.get(index, ""), places.get(index))
        for index in record.planned
        if index in titles
    ]


# ---- the page's view -------------------------------------------------------------------


@dataclass(frozen=True)
class Part:
    """A stretch of a piece as the voice treated it (#392, D-665 conflict 2): `mark` is ""
    for text read as printed, "cut" for text the voice left out and "said" for text it read
    differently, `said` being what it read. `term` is the number of the glossary's term
    whose short form the stretch holds, where it holds one (#1706), else None. `note` is the
    block of the footnote whose printed mark the stretch is (#2311), where the footnote strip
    draws that note, else None: its small number stays at the mark while the strip is shown.
    `lead` is true for the printed mark a footnote strip item starts with (#2459), which the
    stylesheet sets apart from the note's first word.
    """

    text: str
    mark: str = ""
    said: str = ""
    term: int | None = None
    note: int | None = None
    lead: bool = False


@dataclass(frozen=True)
class Piece:
    """A stretch of a block's text as shown: `element` is the id of the sentence element
    it is (a chunk's text), or None for text the voice does not read. `parts` split it
    where the audiobook's own edits cut or replaced text; empty when it holds none."""

    text: str
    element: str | None = None
    chunk: int | None = None  # the first chunk the element stands for (a click plays it)
    parts: tuple[Part, ...] = ()


@dataclass
class BlockView:
    index: int
    kind: str
    pieces: list[Piece] = field(default_factory=list)
    heading: int = 0  # 2 to 6 for a heading, else 0
    page: str = ""  # the page that starts here, as printed, else ""
    notice: str = ""  # a placeholder read as its notice: the notice
    printed: str = ""  # a notice box: the text the file holds for it
    code: str = ""  # a code block's notice box: its code, line breaks kept, shown open (D-546)
    element: str | None = None  # a notice box: its element id
    chunk: int | None = None  # a notice box: its first chunk
    figures: tuple[Shown, ...] = ()  # a notice box: the figure, table or formula itself (#293)
    # a footnote the strip draws: it leaves the text while the strip is shown (#2311)
    strip: bool = False
    # skipped silently (#2328): the item itself, in a box of its own that is no sentence,
    # as no chunk reads it
    silent: PaneItem | None = None

    @property
    def read(self) -> bool:
        return self.element is not None or any(p.element for p in self.pieces)


@dataclass(frozen=True)
class Capturable:
    """Where a pane item is captured (#2470, `item_sentences`): the first chunk of the
    sentence its capture shows at, the first chunk of the sentence its anchor starts in
    (mostly the same) and the anchor's text as the sheet shows it, which the note and card
    boxes quote."""

    chunk: int
    opens: int
    text: str

    def row(self, block: int) -> list[Any]:
        return [block, self.chunk, self.opens, self.text]


@dataclass(frozen=True)
class PaneItem:
    """A figure, table, formula or code block as the figures pane shows it (#2296, spec
    #2294 decisions 2 and 6), whether it was read as its notice or as printed: what its
    notice box shows (its `images`, else its `printed` text; a code block's `code` with its
    indent), its name and its caption (`Catalog.captions`), which the voice still reads in
    its printed place. An EPUB's formula has its `maths` too, the MathML its book holds
    rebuilt from allow-lists, which the page draws in the document's `language` with its
    printed text folded away (#2474). A Markdown file's formula has its `tex`, as the file
    holds it, which the page draws with KaTeX and, failing that, shows as today (#2475)."""

    block: int  # its index in the document, as the show events name it
    kind: str
    label: str = ""  # the first describing caption's label, as printed ("Fig. 3")
    number: str = ""  # a formula's own printed number
    caption: str = ""
    images: tuple[Shown, ...] = ()
    printed: str = ""
    code: str = ""
    capturable: Capturable | None = None  # the sentence it is captured at (#2470), if any
    maths: str = ""
    language: str = ""
    tex: str = ""

    def name(self, t: Callable[..., str]) -> str:
        """Its name in the interface's strings `t`: as the caption prints it, else by the
        formula's number, else its kind's word; never the notice the voice reads, which
        says it is skipped."""
        if self.label:
            return self.label
        if self.number:
            return t("listen.pane_formula_numbered", label=self.number)
        words = {
            "figure": t("listen.pane_figure"),
            "table": t("listen.pane_table"),
            "formula": t("listen.pane_formula"),
            "code": t("listen.pane_code"),
        }
        return words[self.kind]


@dataclass
class ChapterView:
    index: int  # in the read-along file
    title: str
    blocks: list[BlockView]
    title_block: BlockView | None  # the heading that opens it, shown as its <h2>
    first_chunk: int
    source: str  # the audio file's name
    offset: float  # where that file's time 0 lies on the book's timeline, in seconds
    start: float  # where the chapter starts on the book's timeline, in seconds
    # its figures, tables, formulas and code blocks, by block index, in reading order (#2296)
    items: dict[int, PaneItem] = field(default_factory=dict)
    # the footnote strip's items whose event lies in it, sorted by time (#2309)
    strip: list[StripItem] = field(default_factory=list)


@dataclass(frozen=True)
class ChangeView:
    """One category of changes in the Listen panel (#393, D-665 conflict 3): whether it was
    on when the audiobook was made, and how many of its edits the audiobook holds (None
    when the marks are not drawn, D-704b). `silent`: it was on and its items were skipped
    silently (#2328), which are no edits the page shows."""

    category: str
    on: bool
    count: int | None
    silent: bool = False


@dataclass(frozen=True)
class ShowEvent:
    """Show the item of block `block` (a figure, table, formula or code block) in the
    figures pane from `at` seconds on the book's timeline on; a click on it plays from chunk
    `chunk` (spec #2294 decision 9). `reason` is "placed", where the voice reaches the item
    in the reading order (#2295), or "referenced", where the text refers to an item already
    placed, by its printed label or an EPUB link (#2472)."""

    at: float
    chunk: int
    block: int
    reason: str = "placed"


@dataclass(frozen=True)
class NoteView:
    """A footnote as the audiobook reads it (#2306): its block, its printed mark (its label,
    "" for none), the number or letters it is named by, also where only the mark in the text
    prints them ("" for a symbol or none, #2316), the show event of the sentence holding its
    mark (`ShowEvent`, spec #2294 decision 13), its hint chunk ("Footnote 1.", found by its
    span, decision 18), whether that chunk also reads the note's first sentence (`shared`),
    the first and last chunk of its text, and whether it was left out on the Prepare page
    (decision 14)."""

    block: int
    mark: str
    number: str
    show: ShowEvent
    hint: int | None = None
    shared: bool = False
    first: int | None = None
    last: int | None = None
    left_out: bool = False


@dataclass(frozen=True)
class StripItem:
    """A footnote as the footnote strip shows it (#2309, spec #2294 decision 13): its record
    (`NoteView`) and its block as the text draws it, whose sentences the strip marks by the
    ids of the text's own, so it never draws an id twice."""

    note: NoteView
    block: BlockView

    @property
    def pieces(self) -> list[Piece]:
        """The block's pieces with the printed mark the note starts with as parts of their
        own (`Part.lead`, #2459), so a mark printed glued to the first word ("4A PCFG")
        reads apart from it in the strip, where it is the note's only name; the words stay
        the same. A mark inside a longer part that names an edit, a term or a note stays as
        it is: split, it would tell a screen reader its edit twice."""
        mark, pieces = self.note.mark, self.block.pieces
        text = "".join(piece.text for piece in pieces)
        start = len(text) - len(text.lstrip())
        if not mark or not text.startswith(mark, start):
            return pieces
        end = start + len(mark)
        shown: list[Piece] = []
        at = 0
        for piece in pieces:
            if at >= end or at + len(piece.text) <= start:
                shown.append(piece)
                at += len(piece.text)
                continue
            parts: list[Part] = []
            for part in piece.parts or (Part(piece.text),):
                first, last = at, at + len(part.text)
                at = last
                if last <= start or first >= end:
                    parts.append(part)
                elif start <= first and last <= end:
                    parts.append(replace(part, lead=True))
                elif part.mark or part.term is not None or part.note is not None:
                    return pieces
                else:
                    cuts = (0, max(start, first) - first, min(end, last) - first, len(part.text))
                    for n, (a, b) in enumerate(itertools.pairwise(cuts)):
                        if a < b:
                            parts.append(replace(part, text=part.text[a:b], lead=n == 1))
            shown.append(replace(piece, parts=tuple(parts)))
        return shown


@dataclass
class PlayerView:
    language: str
    voice: str
    chapters: list[ChapterView]
    chunks: list[tuple[float, float, int, str]]  # start, end, chapter, element id
    mode: str  # "mp3" or "m4b"
    sentences: list[int] = field(default_factory=list)  # each chunk's sentence (#480)
    duration: float = 0.0  # the whole book, in seconds
    marked: bool = False  # the audiobook's edits are drawn on the text (D-704b)
    made_with: str = ""  # the sci2audio version that made the audiobook
    changes: list[ChangeView] = field(default_factory=list)
    # a book still growing (#724): every chapter the job was asked for; empty once done
    planned: list[Planned] = field(default_factory=list)
    glossary: list[TermRow] = field(default_factory=list)  # the terms the paper defines (#1706)
    shows: list[ShowEvent] = field(default_factory=list)  # sorted by time (#2295)
    notes: list[NoteView] = field(default_factory=list)  # sorted by time (#2306)
    # a figure, table, formula or code block lies in a chapter that plays or that a growing
    # book still plans: the figures pane has something to show (#2296, spec decision 8)
    pane: bool = False
    # the footnote strip has an item, or a growing book still plans a chapter holding a
    # footnote: the strip opens shown (#2310, spec decision 16); a footnote no item draws
    # does not count, since nothing of it ever comes (#2459)
    strip: bool = False
    # a formula of the document, in any chapter, has TeX for the page to draw: the page loads
    # KaTeX, from the start for a growing book (#2475, decision 10)
    katex: bool = False

    @property
    def growing(self) -> bool:
        return bool(self.planned)

    def data(self, document_id: str) -> dict[str, Any]:
        """What the script needs. It builds each file's address itself from the document
        id and the bare file name, so no address from the page is used as it stands.

        `shows` are the show events (`ShowEvent`, #2295), each `[at, chunk, block, reason]`:
        from `at` seconds on the book's timeline the figures pane shows the item of block
        `block` (its index in the document), which plays from chunk `chunk`; `reason` is
        "placed", where the voice reaches the item, or "referenced", where the text refers to
        it after that (#2472), at the start of the chunk that reads the reference. They are
        sorted by time, ties in reading order, placed ones before referenced ones.

        `silent` names, by their blocks, the items skipped silently, in reading order: the page
        gives the listener's cue when the voice passes one (#2340, spec decision 17).

        `notes` are the footnotes the audiobook reads or left out (`NoteView`, #2306), each
        `{"block", "mark", "number", "hint", "shared", "first", "last", "left_out", "show"}`:
        the note's block, its printed mark ("" for none), the number it is named by, also
        where only its mark in the text prints it ("" for a symbol or none), its hint chunk
        or None, whether that chunk also reads the note's first sentence, the first and last
        chunk of its text or None, whether the Prepare page left it out, and its show event,
        `[at, chunk, block, "placed"]`, at the first chunk of the sentence holding its mark.
        A note whose mark was not found, or that an audiobook made before #213 reads where printed,
        shows at its own first chunk; a left-out note, which no chunk reads, at the sentence its
        set-aside move names, or, its mark not found, at the first sentence read after its printed
        place in its chapter (#2313). They are sorted by time, several notes of one sentence in
        reading order.

        `items` names the figures pane's items that can be captured (#2470), each `[block,
        chunk, opens, text]`: the item's block, the first chunk of the sentence its capture
        shows at, the first chunk of the sentence its anchor starts in, and the anchor's text
        as the sheet shows it (`item_sentences`)."""
        return {
            "document": document_id,
            "mode": self.mode,
            "chapters": [
                {
                    "title": c.title,
                    "file": c.source,
                    "offset": c.offset,
                    "start": c.start,
                    "first": c.first_chunk,
                }
                for c in self.chapters
            ],
            "chunks": [list(chunk) for chunk in self.chunks],
            # each chunk's sentence, by its first piece: next, previous and M step by it (#480)
            "sentences": self.sentences or list(range(len(self.chunks))),
            "shows": [_show(event) for event in self.shows],
            "silent": [block for c in self.chapters for block in _silent(c)],
            "notes": [_note(note) for note in self.notes],
            "items": [row for c in self.chapters for row in _item_rows(c)],
        }


def _item_rows(chapter: ChapterView) -> list[list[Any]]:
    return [
        item.capturable.row(block)
        for block, item in chapter.items.items()
        if item.capturable is not None
    ]


def _show(event: ShowEvent) -> list[Any]:
    return [event.at, event.chunk, event.block, event.reason]


def _silent(chapter: ChapterView) -> list[int]:
    return [block.index for block in chapter.blocks if block.silent]


def _note(note: NoteView) -> dict[str, Any]:
    return {
        "block": note.block,
        "mark": note.mark,
        "number": note.number,
        "hint": note.hint,
        "shared": note.shared,
        "first": note.first,
        "last": note.last,
        "left_out": note.left_out,
        "show": _show(note.show),
    }


def load_document(work: Path) -> Document:
    """The document the audio job read (D-165). PlayerError("listen.broken") if it can't
    be read."""
    return _read_document(work)[0]


def _read_document(work: Path) -> tuple[Document, str]:
    """The document the audio job read, with the SHA-256 of its file."""
    try:
        raw = (work / DOCUMENT_RECORD).read_bytes()
    except OSError:
        raise PlayerError("listen.broken") from None
    return document_of(raw)


def build_view(
    document: Document,
    record: AudioRecord,
    readalong: ReadAlong,
    steps: Sequence[TextStep] = BUILT_IN_STEPS,
    *,
    figures: bool = True,
    pictures: Path | None = None,
    embedded: Path | None = None,
    settled: Settled | None = None,
    sentences: SentenceMap | None = None,
    answers: Answers | None = None,
    glossary: Glossary | None = None,
    maths: Mapping[str, str] | None = None,
    tex: Mapping[str, str] | None = None,
) -> PlayerView:
    """The page for this audiobook (D-297, D-299). PlayerError("listen.mismatch") if a span
    points outside its block (the read-along file belongs to another document).

    A block the text steps read elsewhere (a footnote read at its mark, #213) is shown right
    after the block it is read in, so the page follows the voice, but only where the
    read-along shows the voice read it there (`_heard_moves`): an audiobook made before #213
    read its notes where printed, and shows them there. `steps` are the steps the audiobook
    was made with: the server's runner's, plugins included (#666; tests pass others). With
    `figures`, a figure, table or formula read as its notice shows itself in its notice box
    (#293), and each one shows itself in its figures pane item, read as printed too (#2296);
    a Markdown file's pictures only from `pictures`, the working folder of a
    command-line job, where the command line kept them (#579), and the pictures it holds
    itself from `embedded`, the working folder of either kind of job (#1121). `settled` is
    the settled run of `steps` with the record's categories, switched off and skipped
    silently, and its footnote hint (#2335), when the caller kept one (`StepRuns`, #443); else
    it is made here, with the stored `answers` the audiobook's script took, if any (#1660). Its
    context, with those answers' choices, names the glossary's terms (#1754).
    `sentences` is the document's sentence map in this audiobook, when the caller places
    captures in it too (#1540); else it is made here. `glossary` is the paper's glossary
    (#1706): the panel lists its terms and the text marks each printed short form, whatever
    the voice said there, since a term the paper defines is the paper's own. Tests pass one;
    else it is built here from the run that draws the page, as the script job builds
    `glossary.json`, so a later analysis changes it no more than the marks (#444). `maths`
    are an EPUB's formulas drawn, by line id (`figures.Formulas`, #2474): a formula of that
    one line shows them in its item and its boxes. `tex` are a Markdown file's formulas as
    TeX, by line id (`figures.Formulas.tex_of`, #2475), handed to the page to draw."""
    for chunk in readalong.chunks:
        try:
            document.check_span(chunk.span)
        except SpanError:
            raise PlayerError("listen.mismatch") from None
    chapters = find_chapters(document)
    by_block: dict[int, list[int]] = {}
    for number, chunk in enumerate(readalong.chunks):
        by_block.setdefault(chunk.span.block, []).append(number)
    notices = _notices(document, record.switched_off | record.skipped_silently)
    if settled is None:
        settled = _settled(
            document,
            record.switched_off,
            steps,
            answers,
            record.skipped_silently,
            record.footnote_hint(document.language),
            record.personal,
        )
    run = settled.run
    # the items the run skipped silently; one a chunk reads all the same is drawn as read
    silenced = {
        edit.span.block
        for edit in run.edits(Status.SKIPPED_SILENTLY)
        if document.blocks[edit.span.block].is_placeholder and not by_block.get(edit.span.block)
    }
    # a defined term is marked only where the audiobook said it in full (#1703): its uses
    # are counted as the job counted them, in the chapters in the order they were read
    read = [
        _chapter_of(chapters, run.read_at(readalong.chunks[times.first_chunk].span.block))
        for times in readalong.chapters
        if 0 <= times.first_chunk < len(readalong.chunks)
    ]
    run = choose_expansions(
        run,
        [range(chapter.start, chapter.end) for chapter in dict.fromkeys(read)],
        record.acronym_full_uses,
        record.acronym_scope,
        personal=record.personal,
    )
    joined = _joins(run)
    # the steps that rebuild the run are the ones that made the audio only when the same
    # version of sci2audio made it: otherwise no mark is drawn (D-704b)
    marked = bool(record.made_with) and record.made_with == __version__
    marks = _marks(document, run) if marked else {}
    if glossary is None:
        glossary = _glossary(run, settled.context, chapters, read)
    terms = term_marks(glossary, document)
    rows = term_rows(glossary, ((c.start, c.end, c.title) for c in chapters))
    moved = _heard_moves(run, readalong)
    moved_into: dict[int, list[int]] = {}  # block -> the blocks read inside it, in order
    for block, target in sorted(moved.items()):
        moved_into.setdefault(target, []).append(block)
    levels = _heading_levels(document)
    boxed = {n for n in notices if document.blocks[n].is_placeholder and by_block.get(n)}
    pages, inside = _printed_pages(document, moved.keys(), boxed | silenced)
    catalog = Catalog(document, pictures, embedded)
    labels: dict[int, str] = {}  # each placeholder's first describing caption's label
    for caption in document.blocks:
        if caption.describes is not None and caption.label:
            labels.setdefault(caption.describes, caption.label)
    code_lines = _code_lines(document)
    code_pages = _code_pages(document, code_lines)

    element_of: list[str] = [""] * len(readalong.chunks)
    if sentences is None:
        sentences = sentence_map(document, readalong)
    firsts = list(sentences.firsts)
    placeholders = (n for n, block in enumerate(document.blocks) if block.is_placeholder)
    capturable: dict[int, Capturable] = {}
    for item, found in item_sentences(sentences, placeholders).items():
        at = found.anchor
        text = shown(document.blocks[at.block].text, at.start, at.end, joined.get(at.block, ()))
        capturable[item] = Capturable(found.chunk, found.opens, text.strip())
    silent = silent_chunks(document, readalong)
    leaders = leading_chunks(readalong, silent)
    views: list[ChapterView] = []
    used: set[int] = set()

    def draw(number: int) -> BlockView:
        return _block_view(
            document,
            number,
            by_block.get(number, []),
            readalong,
            notices,
            element_of,
            joined.get(number, frozenset()),
            marks.get(number, ()),
            firsts,
            leaders,
            inside.get(number, ()),
            terms.get(number, ()),
            settled.notes.get(number, ()),
        )

    for index, times in enumerate(readalong.chapters):
        if not 0 <= times.first_chunk < len(readalong.chunks):
            raise PlayerError("listen.mismatch")
        first = readalong.chunks[times.first_chunk].span.block
        chapter = _chapter_of(chapters, moved.get(first, first))  # where it is read
        used.add(chapter.index)
        blocks: list[BlockView] = []
        items: dict[int, PaneItem] = {}
        for number in range(chapter.start, chapter.end):
            if number in moved:
                continue  # shown after the block it is read in
            for shown_here in (number, *moved_into.get(number, ())):
                block = document.blocks[shown_here]
                if block.kind is BlockKind.FURNITURE:
                    continue
                # a silent item's printed text is in its box, not in the reading's
                view = (
                    BlockView(shown_here, str(block.kind))
                    if shown_here in silenced
                    else draw(shown_here)
                )
                view.heading = levels.get(shown_here, 0) if shown_here == number else 0
                view.page = pages.get(shown_here, "")
                if block.is_placeholder:
                    item = PaneItem(
                        shown_here,
                        str(block.kind),
                        labels.get(shown_here, ""),
                        block.label if block.kind is BlockKind.FORMULA else "",
                        catalog.captions.get(shown_here, ""),
                        tuple(catalog.images(shown_here, notices.get(shown_here, "")))
                        if figures
                        else (),
                        capturable=capturable.get(shown_here),
                        language=document.language,
                    )
                    if block.kind is BlockKind.CODE:
                        item = replace(item, code=indented(block, code_lines, code_pages))
                    else:
                        item = replace(item, printed=shown(block.text).strip())
                    if block.kind is BlockKind.FORMULA:
                        item = replace(item, maths=_drawn(block, maths), tex=_drawn(block, tex))
                    items[shown_here] = item
                    if shown_here in silenced:
                        view.silent = item
                    elif view.code:
                        view.code = item.code
                    elif view.notice:
                        view.figures = item.images
                blocks.append(view)
        title_block = None
        if blocks and blocks[0].heading and blocks[0].index == chapter.start:
            title_block = blocks.pop(0)
            title_block.heading = 2
        if record.mp3s:
            source, offset = times.mp3 or "", times.start
        else:
            source, offset = record.m4b or "", 0.0
        views.append(
            ChapterView(
                index,
                times.title,
                blocks,
                title_block,
                times.first_chunk,
                source,
                offset,
                times.start,
                items,
            )
        )
    _place_silent(readalong, element_of, silent)
    chunks = [(c.start, c.end, c.chapter, element_of[n]) for n, c in enumerate(readalong.chunks)]
    heard_blocks = {n for c in chapters if c.index in used for n in range(c.start, c.end)}
    notes = note_views(
        document, run, readalong, chunks, by_block, firsts, moved, chapters, settled.notes
    )
    _strip(views, notes, draw)
    _drawn_notes(views)
    return PlayerView(
        language=document.language,
        voice=record.voice,
        chapters=views,
        chunks=chunks,
        mode="mp3" if record.mp3s else "m4b",
        sentences=firsts,
        duration=readalong.duration,
        marked=marked,
        made_with=record.made_with,
        changes=_changes(document, run, record, heard_blocks, marked, notices, moved),
        glossary=rows,
        shows=with_references(
            show_events(views, chunks, by_block),
            document,
            run,
            readalong,
            by_block,
            chapters,
        ),
        notes=notes,
        pane=any(chapter.items for chapter in views),
        # shown only with an item to show: a footnote no item draws never comes (#2459)
        strip=any(chapter.strip for chapter in views),
        katex=bool(tex),
    )


def _strip(
    chapters: Sequence[ChapterView], notes: Iterable[NoteView], draw: Callable[[int], BlockView]
) -> None:
    """Hand each chapter the footnote strip's items of the `notes` whose event lies in it
    (#2309), as `chapter_data` hands out their records, so a chapter that arrives in a
    growing book brings its own. `draw` draws a left-out note's block where no chapter that
    plays draws it: the book's notes may stand in a chapter of their own (#2313)."""
    drawn: dict[int, BlockView] = {}
    for chapter in chapters:
        heading = [chapter.title_block] if chapter.title_block is not None else []
        drawn.update((block.index, block) for block in (*heading, *chapter.blocks))
    for note in notes:
        block = drawn.get(note.block)
        if block is None and note.left_out:
            block = draw(note.block)
        own = [chapter for chapter in chapters if chapter.first_chunk <= note.show.chunk]
        if block is not None and own:
            own[-1].strip.append(StripItem(note, block))


def _drawn_notes(chapters: Sequence[ChapterView]) -> None:
    """Mark each note the footnote strip draws to leave the text while the strip is shown,
    and keep the note's number only at the marks of those notes (#2311, spec #2294 decision
    15): another note (left out on the Prepare page, marked in a chapter that does not
    play) stays in the text, its marks as they were."""
    drawn = {item.note.block for chapter in chapters for item in chapter.strip}
    for chapter in chapters:
        heading = [chapter.title_block] if chapter.title_block is not None else []
        for block in (*heading, *chapter.blocks):
            block.strip = block.kind == str(BlockKind.FOOTNOTE) and block.index in drawn
            for n, piece in enumerate(block.pieces):
                if any(part.note is not None and part.note not in drawn for part in piece.parts):
                    parts = tuple(
                        part if part.note in drawn else replace(part, note=None)
                        for part in piece.parts
                    )
                    block.pieces[n] = replace(piece, parts=parts)


_SHOWN_KINDS = frozenset(str(kind) for kind in PLACEHOLDER_KINDS)


def show_events(
    chapters: Sequence[ChapterView],
    chunks: Sequence[tuple[float, float, int, str]],
    by_block: Mapping[int, Sequence[int]],
) -> list[ShowEvent]:
    """A "placed" show event for every figure, table, formula and code block of the
    `chapters` (#2295), sorted by time, ties in reading order; `by_block` holds each
    block's chunks in order. The blocks are taken as the page draws them, so a note read at
    its mark (#213) counts where it is heard and no second reading order is made up.

    An item a chunk reads shows at the start of its first chunk, read as its notice or as
    printed. One no chunk reads (cut by a step, skipped silently) still shows where the
    voice passes it: at the end of the last chunk heard before it in its chapter (else the
    chapter's start), playing from the first chunk heard after it (else the chapter's
    last)."""
    found: list[list[Any]] = []  # [at, chunk, block], in reading order
    for n, chapter in enumerate(chapters):
        end = chapters[n + 1].first_chunk if n + 1 < len(chapters) else len(chunks)
        heard: int | None = None  # the last chunk heard so far in the chapter
        waiting: list[list[Any]] = []  # items no chunk reads, until a chunk is heard
        drawn = [chapter.title_block] if chapter.title_block is not None else []
        for block in (*drawn, *chapter.blocks):
            numbers = by_block.get(block.index, ())
            if numbers:
                for item in waiting:
                    item[1] = numbers[0]
                waiting = []
            if block.kind in _SHOWN_KINDS:
                if numbers:
                    found.append([chunks[numbers[0]][0], numbers[0], block.index])
                else:
                    at = chapter.start if heard is None else chunks[heard][1]
                    waiting.append([at, None, block.index])
                    found.append(waiting[-1])
            if numbers:
                heard = numbers[-1] if heard is None else max(heard, numbers[-1])
        for item in waiting:
            item[1] = max(chapter.first_chunk, end - 1)
    found.sort(key=lambda item: item[0])  # stable: ties stay in reading order
    return [ShowEvent(at, chunk, block) for at, chunk, block in found]


def with_references(
    placed: Sequence[ShowEvent],
    document: Document,
    run: StepRun,
    readalong: ReadAlong,
    by_block: Mapping[int, Sequence[int]],
    chapters: Sequence[Chapter],
) -> list[ShowEvent]:
    """The `placed` events with a "referenced" one wherever the voice says a reference to
    an item already placed (#2472): at the start of the chunk that reads it, so the item
    comes back to the top of the figures pane, and nothing spoken changes. `run` is the
    audiobook's run, `by_block` each block's chunks in order, `chapters` the document's.

    A reference wholly inside an accepted removal is not said, and one no chunk reads gives
    nothing. Where several items print its label, those of its own chapter are taken if
    there are any; of them, the one placed last at or before the chunk's start, none if
    none is placed by then. The items one chunk names show in text order, so the last one
    named ends on top, and a chunk that would leave the pane's order as it is gives none:
    that order is worked out from the events up to its time, so a chapter a growing book
    adds later changes no earlier event. Sorted by time, placed events before referenced
    ones at one time."""
    removed: dict[int, list[Span]] = {}
    for edit in run.edits(Status.ACCEPTED):
        if edit.kind is EditKind.REMOVE:
            removed.setdefault(edit.span.block, []).append(edit.span)
    placed_at = {event.block: event.at for event in placed}
    named: dict[int, list[int]] = {}  # chunk -> the items it names, in text order
    for name in named_items(document):
        cuts = removed.get(name.block, ())
        if any(cut.start <= name.start and name.end <= cut.end for cut in cuts):
            continue
        chunk = _reading_chunk(name, by_block.get(name.block, ()), readalong)
        if chunk is None:
            continue
        item = item_named(name, chapters, placed_at, readalong.chunks[chunk].start)
        if item is not None:
            named.setdefault(chunk, []).append(item)
    shows = list(placed)
    for chunk in sorted(named, key=lambda n: (readalong.chunks[n].start, n)):
        at = readalong.chunks[chunk].start
        # an item named twice in a chunk stands where it is named last
        items = list(dict.fromkeys(reversed(named[chunk])))[::-1]
        before = _by_time(event for event in shows if event.at <= at)
        after = [*before, *(ShowEvent(at, chunk, item, "referenced") for item in items)]
        if _pane_order(after) != _pane_order(before):
            shows += after[len(before) :]
    return _by_time(shows)


def item_named(
    name: Named, chapters: Sequence[Chapter], placed_at: Mapping[int, float], at: float
) -> int | None:
    """The item `name` refers to at `at` seconds, given when each item is placed
    (`placed_at`): of the items printing its label, those of its own chapter if there are
    any (a book that numbers anew in each chapter, formulas restated in an appendix), and
    of those the one placed last at or before `at`; None if none is placed by then."""
    chapter = _chapter_of(chapters, name.block)
    candidates = [item for item in name.items if chapter.holds(item)] or name.items
    reached = [item for item in candidates if placed_at.get(item, math.inf) <= at]
    return max(reached, key=lambda item: (placed_at[item], item)) if reached else None


def _reading_chunk(name: Named, own: Sequence[int], readalong: ReadAlong) -> int | None:
    """The chunk that reads the reference `name`: the one its start lies in, else the
    first one that holds any of it; `own` are its block's chunks in order."""
    spans = [(n, readalong.chunks[n].span) for n in own]
    for n, span in spans:
        if span.start <= name.start < span.end:
            return n
    return next((n for n, span in spans if span.start < name.end and name.start < span.end), None)


def _by_time(events: Iterable[ShowEvent]) -> list[ShowEvent]:
    """Sorted by time, placed events before referenced ones at one time, ties else as
    given."""
    return sorted(events, key=lambda event: (event.at, event.reason != "placed"))


def _pane_order(events: Sequence[ShowEvent]) -> list[int]:
    """The figures pane's items after `events` (sorted by time), from the top, as the
    page's script orders them (`groupsAfter`): each item once, at its latest event, newest
    first; the items placed at one moment stand together in reading order (#2463), and a
    referenced event stands on its own."""
    seen: set[int] = set()
    order: list[int] = []
    end = len(events)
    while end > 0:
        start = end - 1
        if events[start].reason == "placed":
            while (
                start > 0
                and events[start - 1].reason == "placed"
                and events[start - 1].at == events[end - 1].at
            ):
                start -= 1
        group: list[int] = []
        for event in reversed(events[start:end]):
            if event.block not in seen:
                seen.add(event.block)
                group.insert(0, event.block)
        order += group
        end = start
    return order


def note_views(
    document: Document,
    run: StepRun,
    readalong: ReadAlong,
    chunks: Sequence[tuple[float, float, int, str]],
    by_block: Mapping[int, Sequence[int]],
    firsts: Sequence[int],
    heard: Mapping[int, int],
    chapters: Sequence[Chapter],
    marks: Mapping[int, Sequence[tuple[int, int, int]]],
) -> list[NoteView]:
    """Every footnote the audiobook reads, and every one the Prepare page left out that has
    its place in a chapter it reads (#2306), sorted by time, notes of one sentence in block
    order, which is the order moves to one place are read in. `chunks` are the view's,
    `by_block` each block's chunks in order, `firsts` each chunk's sentence, `heard` the
    moves the audio was read with (`_heard_moves`), `chapters` the document's and `marks`
    the footnote marks of each block (`Settled.notes`).

    A note read after its mark's sentence shows from that sentence's first chunk: the
    sentence of the last chunk of the move's target block that starts before the move's
    place. Any other note a chunk reads shows at its own first chunk (its mark was not
    found, the audio is older than #213, or the move goes to a block's start, with no
    sentence before it). A left-out note shows at the sentence its set-aside move names, and
    a note the steps' accepted removals empty whole (#2459) at its accepted move's;
    one whose mark was not found, at the first sentence read after its printed place in its
    chapter (#2313), or, with nothing read after it there, at the last one before it. So
    does one whose mark stands where nothing is read before it in its block, from the
    mark's place. In a chapter that does not play it has no place, and is not listed."""
    spans = [chunk.span for chunk in readalong.chunks]
    accepted: dict[int, Span] = {}  # note -> where its accepted move reads it
    aside: dict[int, Span] = {}  # note -> where its move set aside would have read it
    introduced: dict[int, Span] = {}  # note -> the span its hint is read over
    left_out: set[int] = set()
    removed: dict[int, list[Span]] = {}  # note -> what the accepted removals take of it
    for outcome in run.outcomes:
        edit, status = outcome.edit, outcome.status
        block = edit.span.block
        if document.blocks[block].kind is not BlockKind.FOOTNOTE:
            continue
        if edit.kind is EditKind.MOVE and edit.to is not None:
            if status is Status.ACCEPTED:
                accepted[block] = edit.to
            elif status is Status.SET_ASIDE:
                aside.setdefault(block, edit.to)
        elif status is Status.ACCEPTED:
            if edit.kind is EditKind.REMOVE:
                removed.setdefault(block, []).append(edit.span)
            if edit.step == FootnoteTextStep.id and edit.kind is EditKind.REMOVE:
                left_out.add(block)
            elif edit.step == FootnoteStep.id and edit.kind is EditKind.REPLACE:
                introduced[block] = edit.span
    # a note the steps empty whole (one that holds only a link, #2459) is no more read than
    # one left out on Prepare, so it shows as one does
    emptied = {
        block
        for block, cuts in removed.items()
        if not _left(document.blocks[block].text, cuts).strip()
    }

    linked: dict[int, str] = {}  # note -> the first mark in the text that names it
    for block, places in sorted(marks.items()):
        for start, end, named in places:
            linked.setdefault(named, document.blocks[block].text[start:end])

    def sentence_before(place: Span) -> int | None:
        before = [n for n in by_block.get(place.block, ()) if spans[n].start < place.start]
        return firsts[before[-1]] if before else None

    def sentence_near(place: Span) -> int | None:
        """The first sentence read after `place` in its chapter, else the last before it.
        A block read elsewhere, at its mark, says nothing of where the voice passes it."""
        chapter = _chapter_of(chapters, place.block)
        read = [n for n in range(chapter.start, chapter.end) if by_block.get(n) and n not in heard]
        after = next((n for n in read if n >= place.block), None)
        if after is not None:
            return firsts[by_block[after][0]]
        return firsts[by_block[read[-1]][-1]] if read else None

    found: list[NoteView] = []
    for number, block in enumerate(document.blocks):
        if block.kind is not BlockKind.FOOTNOTE:
            continue
        mark = block.label.strip()
        name = note_number(mark, linked.get(number))
        own = by_block.get(number, ())
        if own:
            moved = number in heard and number in accepted
            at = sentence_before(accepted[number]) if moved else None
            hint, shared, text = _hint(own, spans, introduced.get(number))
            note = NoteView(
                number,
                mark,
                name,
                _placed(chunks, own[0] if at is None else at, number),
                hint,
                shared,
                text[0] if text else None,
                text[-1] if text else None,
                number in left_out,
            )
        elif number in left_out or number in emptied:
            place = accepted.get(number, aside.get(number, Span(number, 0, 0)))
            at = sentence_before(place)
            at = sentence_near(place) if at is None else at
            if at is None:
                continue
            note = NoteView(number, mark, name, _placed(chunks, at, number), left_out=True)
        else:
            continue
        found.append(note)
    found.sort(key=lambda note: (note.show.at, note.block))
    return found


def _left(text: str, removed: Iterable[Span]) -> str:
    """What is left of `text` once the `removed` spans are cut out."""
    kept = [True] * len(text)
    for span in removed:
        kept[span.start : span.end] = [False] * (span.end - span.start)
    return "".join(char for char, keep in zip(text, kept, strict=True) if keep)


def _placed(chunks: Sequence[tuple[float, float, int, str]], chunk: int, block: int) -> ShowEvent:
    return ShowEvent(chunks[chunk][0], chunk, block)


def _hint(
    own: Sequence[int], spans: Sequence[Span], introduced: Span | None
) -> tuple[int | None, bool, list[int]]:
    """A note's hint chunk, whether it is shared with the note's first sentence, and the
    chunks of its text, from the note's chunks (`own`, in order) and the span its
    introduction is read over (spec #2294 decision 18): the hint is the chunk inside that
    span, whatever its words; a chunk that holds the span and more of the note reads both,
    so it is the hint and the text's first chunk."""
    if introduced is None:
        return None, False, list(own)
    for n in own:
        if introduced.start <= spans[n].start and spans[n].end <= introduced.end:
            return n, False, [m for m in own if m > n]
    for n in own:
        if spans[n].start <= introduced.start and introduced.end <= spans[n].end:
            return n, True, [m for m in own if m >= n]
    return None, False, list(own)


def _glossary(
    run: StepRun,
    context: StepContext,
    chapters: Sequence[Chapter],
    read: Collection[Chapter],
) -> Glossary:
    """The paper's glossary as the audiobook's own run gives it (#1706): with the context
    its last run was made with (language, switches and the stored answers' choices, #1754),
    its chapters in printed order and those it reads."""
    numbers = {chapter.index for chapter in read}
    chosen = {n for n, chapter in enumerate(chapters) if chapter.index in numbers}
    return build_glossary(run, context, [range(c.start, c.end) for c in chapters], chosen)


def _changes(
    document: Document,
    run: StepRun,
    record: AudioRecord,
    heard: Collection[int],
    marked: bool,
    notices: Collection[int],
    moved: Collection[int],
) -> list[ChangeView]:
    """Per category: on, off or skipped silently (#2328) when the audiobook of `record` was
    made, and how many of its accepted edits the page shows in the chapters the audiobook
    reads (an edit counts where its block is read, #213), so the count never names changes
    the text does not show (#462). Page furniture counts too, though the sheet never shows
    it: the sheet is the text without it, as it is heard (see `_shown`)."""
    counts: dict[str, int] = {}
    for outcome in run.outcomes:
        if (
            outcome.status is Status.ACCEPTED
            and run.read_at(outcome.edit.span.block) in heard
            and _shown(document, outcome.edit, notices, moved)
        ):
            key = str(outcome.category)
            counts[key] = counts.get(key, 0) + 1
    return [
        ChangeView(
            str(c),
            str(c) not in record.switched_off,
            counts.get(str(c), 0) if marked else None,
            str(c) in record.skipped_silently,
        )
        for c in Category
    ]


_UNMARKED_STEPS = frozenset({LineEndHyphenStep.id})  # joins show as joined words (#286)
_NOTICE_STEPS = frozenset({FormulaNoticeStep.id, TableFigureNoticeStep.id, CodeNoticeStep.id})


def _shown(
    document: Document, edit: Edit, notices: Collection[int], moved: Collection[int]
) -> bool:
    """True if the page shows this accepted edit: the removal of page furniture (the sheet
    is the text without it, as heard), a notice box for a placeholder read as its notice
    (the edits inside its text are not drawn), "Not read" for a block cut whole, a note read
    at its mark shown where it is read, and every stretch `_marks` draws."""
    block = edit.span.block
    if document.blocks[block].kind is BlockKind.FURNITURE:
        # never shown: the sheet is the text without it, as heard
        return edit.kind is EditKind.REMOVE
    if block in notices:
        return edit.step in _NOTICE_STEPS
    if edit.kind is EditKind.MOVE:
        return block in moved
    if edit.kind is EditKind.REMOVE and _whole(document, edit):
        return True
    return _mark(document, edit) is not None


def _whole(document: Document, edit: Edit) -> bool:
    """True if a REMOVE cuts its whole block (the page says "Not read" instead)."""
    span = edit.span
    return span.start == 0 and span.end >= len(document.blocks[span.block].text.rstrip())


def _mark(document: Document, edit: Edit) -> tuple[int, int, str, str] | None:
    """The stretch an accepted edit draws on the text, or None (see `_marks`)."""
    span = edit.span
    if span.start == span.end or edit.step in _UNMARKED_STEPS:
        return None
    original = document.blocks[span.block].text[span.start : span.end]
    if edit.kind is EditKind.REMOVE:
        return None if _whole(document, edit) else (span.start, span.end, "cut", "")
    if edit.kind is EditKind.REPLACE and _looks(edit.replacement) != _looks(original):
        return (span.start, span.end, "said", " ".join(edit.replacement.split()))
    return None


def _marks(document: Document, run: StepRun) -> dict[int, list[tuple[int, int, str, str]]]:
    """By block, the stretches the audiobook's edits cut ("cut") or read differently
    ("said", with what was read), in order: the accepted REMOVE and REPLACE edits of the
    run the page is built from (#392). Left unmarked: a block cut whole (it says "Not read"),
    a word the hyphen step joined (it shows joined), and a replacement that reads like the
    printed text. A placeholder read as its notice draws its notice box, not its text, so
    its marks are never drawn; one read as printed shows its edits like any text."""
    found: dict[int, list[tuple[int, int, str, str]]] = {}
    for edit in run.accepted:
        mark = _mark(document, edit)
        if mark is not None:
            found.setdefault(edit.span.block, []).append(mark)
    for stretches in found.values():
        stretches.sort()
    return found


def _looks(text: str) -> str:
    """How a text looks to a reader: compatibility forms and spacing aside."""
    return " ".join(unicodedata.normalize("NFKC", text).split())


def _parts(
    text: str,
    start: int,
    end: int,
    joined: frozenset[int],
    marks: Sequence[tuple[int, int, str, str]],
    pages: Sequence[tuple[int, str]] = (),
    terms: Sequence[tuple[int, int, int]] = (),
    notes: Sequence[tuple[int, int, int]] = (),
) -> tuple[Part, ...]:
    """Characters `start` to `end` of a block's text split at the marks they overlap, the
    `terms` (start, end, number) printed whole in text read as printed, the footnote marks
    `notes` (start, end, the note's block, #2311) printed whole in them, and the `pages`
    (character, label) that start in them, each a part of its own with no text ("page", its
    label as `said`); () when they hold none of them. A term or a footnote mark inside a
    marked stretch gives that stretch its number, a term only to one read differently
    (#1706). The parts' texts join up to `shown(text, start, end, joined)`. A page that
    starts inside a marked stretch, a term or a footnote mark is put before it, so the
    stretch stays one."""
    stretches: list[tuple[int, int, str, str]] = []
    position = start
    for low, high, mark, said in marks:
        low, high = max(low, start), min(high, end)
        if low >= high:
            continue
        if low > position:
            stretches.append((position, low, "", ""))
        stretches.append((low, high, mark, said))
        position = high
    if stretches and position < end:
        stretches.append((position, end, "", ""))
    named = _named(stretches or [(start, end, "", "")], terms, notes)
    here = [(at, label) for at, label in pages if start <= at < end]
    plain = all(not mark and term is None and note is None for _, _, mark, _, term, note in named)
    if not here and plain:
        return ()
    parts: list[Part] = []
    for low, high, mark, said, term, note in named:
        cut = low
        for at, label in here:
            if not low <= at < high:
                continue
            if not mark and term is None and note is None and at > cut:
                parts.append(Part(shown(text, cut, at, joined)))
                cut = at
            parts.append(Part("", "page", label))
        parts.append(Part(shown(text, cut, high, joined), mark, said, term, note))
    return tuple(p for p in parts if p.text or p.mark == "page")


def _named(
    stretches: Sequence[tuple[int, int, str, str]],
    terms: Sequence[tuple[int, int, int]],
    notes: Sequence[tuple[int, int, int]] = (),
) -> list[tuple[int, int, str, str, int | None, int | None]]:
    """The stretches with the terms (#1706) and footnote marks (#2311) printed in them: a
    stretch read as printed is split around each term and mark printed whole inside it, the
    first of two that overlap kept; a marked stretch takes the note of the first mark inside
    it, and, read differently, the number of the first term inside it; a cut holds no term,
    since nothing of it is heard."""
    named: list[tuple[int, int, str, str, int | None, int | None]] = []
    for low, high, mark, said in stretches:
        terms_in = [(a, b, n) for a, b, n in terms if low <= a and b <= high]
        notes_in = [(a, b, n) for a, b, n in notes if low <= a and b <= high]
        if mark:
            term = terms_in[0][2] if terms_in and mark == "said" else None
            named.append((low, high, mark, said, term, notes_in[0][2] if notes_in else None))
            continue
        inside = sorted(
            [(a, b, n, None) for a, b, n in terms_in] + [(a, b, None, n) for a, b, n in notes_in],
            key=lambda found: found[:2],
        )
        cut = low
        for a, b, term, note in inside:
            if a < cut:
                continue  # overlaps the one before
            if a > cut:
                named.append((cut, a, "", "", None, None))
            named.append((a, b, "", "", term, note))
            cut = b
        if cut < high:
            named.append((cut, high, "", "", None, None))
    return named


def _heard_moves(run: StepRun, readalong: ReadAlong) -> dict[int, int]:
    """The moves of `run` (block -> the block it is read in) that the audiobook was read
    with. The read-along is taken as a row of runs, one per stretch of
    chunks of one block. A moved block counts when it stands in a stretch of blocks moved to
    the same target (notes read at one position, in block order) and that stretch comes
    right after a run of the target, or right before the target's first run (a move to the
    target's start). The page is built by today's steps, but the audio may be older: an
    audiobook made before #213 read each note where it is printed, so its read-along shows
    no such neighbour and the note is shown where printed, in its printed chapter."""
    row: list[int] = []  # the block of each run of chunks, in reading order
    first: dict[int, int] = {}  # block -> the index in `row` of its first run
    for chunk in readalong.chunks:
        if not row or row[-1] != chunk.span.block:
            first.setdefault(chunk.span.block, len(row))
            row.append(chunk.span.block)
    heard: dict[int, int] = {}
    for block, target in run.moved.items():
        if block not in first:
            continue  # nothing of it is read: shown where printed
        before = after = first[block]
        while before >= 0 and run.moved.get(row[before]) == target:
            before -= 1
        while after < len(row) and run.moved.get(row[after]) == target:
            after += 1
        if (before >= 0 and row[before] == target) or first.get(target, -1) == after:
            heard[block] = target
    return heard


def _drawn(block: Block, formulas: Mapping[str, str] | None) -> str:
    """What `formulas`, by line id, holds of the formula `block`, "" for nothing: at most one
    of its lines has it (`figures.formula_lines`, `figures.tex_lines`; cells of an equation
    table are drawn under the first of them)."""
    if not formulas:
        return ""
    return next((formulas[p.item] for p in block.parts if p.item in formulas), "")


def _chapter_of(chapters: Sequence[Chapter], block: int) -> Chapter:
    for chapter in chapters:
        if chapter.holds(block):
            return chapter
    raise PlayerError("listen.mismatch")


def _notices(document: Document, unsaid: frozenset[str]) -> dict[int, str]:
    """The notice each placeholder was read as, where its category was on (D-299): none of
    the categories `unsaid`, switched off or skipped silently (#2328)."""
    steps = []
    if str(Category.FORMULAS) not in unsaid:
        steps.append(FormulaNoticeStep())
    if str(Category.TABLES_AND_FIGURES) not in unsaid:
        steps.append(TableFigureNoticeStep())
    if str(Category.CODE) not in unsaid:
        steps.append(CodeNoticeStep())
    context = StepContext(document.language)
    found: dict[int, str] = {}
    for step in steps:
        for edit in step.find(document, context):
            found[edit.span.block] = edit.replacement
    return found


def _heading_levels(document: Document) -> dict[int, int]:
    """The HTML level of each heading block: a heading that opens a section of level n is
    <h(n+1)> (a chapter's own heading is <h2>); any other heading is one level below the
    deepest section it stands in (<h3> outside every section); at most <h6>."""
    levels: dict[int, int] = {}
    inside: dict[int, int] = {}

    def walk(sections: Iterable[Section]) -> None:
        for section in sections:
            for number in range(section.start, section.end):
                inside[number] = section.level
            if (
                section.start < section.end
                and document.blocks[section.start].kind is BlockKind.HEADING
            ):
                levels[section.start] = min(section.level + 1, 6)
            walk(section.children)

    walk(document.sections)
    for number, block in enumerate(document.blocks):
        if block.kind is BlockKind.HEADING and number not in levels:
            levels[number] = min(inside.get(number, 1) + 2, 6)
    return levels


def _printed_pages(
    document: Document, moved: Collection[int], boxed: Collection[int]
) -> tuple[dict[int, str], dict[int, tuple[tuple[int, str], ...]]]:
    """The printed pages the page marks: the block before which each starts, and the
    pages that start inside a block, at their characters. Where the file marks where its
    printed pages start (an EPUB's page markers, #135, #1718), those, else every page of the
    file at its first block (`_page_starts`)."""
    starts = document.page_starts()
    if not starts:
        return _page_starts(document, moved), {}
    blocks = document.blocks

    def shown_here(number: int) -> bool:
        block = blocks[number]
        return block.kind is not BlockKind.FURNITURE and bool(block.parts) and number not in moved

    before: dict[int, str] = {}
    inside: dict[int, dict[int, str]] = {}
    for start in starts:  # in reading order: of two at one place, the later one is kept
        number, offset = start.block, start.offset
        if (
            not shown_here(number)
            or offset >= len(blocks[number].text)
            or (offset and number in boxed)
        ):
            # nothing of the page is shown in this block (furniture, a note shown where it
            # is read, a notice box, the block's end): it starts with the next block shown
            number, offset = number + 1, 0
            while number < len(blocks) and not shown_here(number):
                number += 1
            if number == len(blocks):
                continue
        if offset:
            inside.setdefault(number, {})[offset] = start.label
        else:
            before[number] = start.label
    return before, {number: tuple(sorted(at.items())) for number, at in inside.items()}


def _page_starts(document: Document, moved: Collection[int] = ()) -> dict[int, str]:
    """The block where each printed page starts (the first block with an item on it). A
    block shown elsewhere (`moved`, #213) starts no page: the next block on it does."""
    pages = Pages(document)
    starts: dict[int, str] = {}
    last: int | None = None
    for number, block in enumerate(document.blocks):
        if block.kind is BlockKind.FURNITURE or not block.parts or number in moved:
            continue
        page = pages.items[block.parts[0].item]
        if page != last:
            label = document.page_label(page) or str(page)
            starts[number] = label
            last = page
    return starts


def shown(
    text: str, start: int = 0, end: int | None = None, joined: Collection[int] = frozenset()
) -> str:
    """Characters `start` to `end` of a block's text as the page shows them: layout's
    line breaks are spaces, except after a hyphen, where the word is joined. A character at
    one of the `joined` offsets (one the line-end-hyphens step removed: a joined word's
    hyphen, a line break) is left out, as the voice reads the word (#286); a hyphen it kept
    shows as printed, and so does an accent between the hyphen and its line break, as the
    page shows every accent the Unicode step drops (#2129). Pieces of one text shown one by
    one join up to the whole."""
    stop = len(text) if end is None else end
    out = []
    for index in range(start, stop):
        char = text[index]
        if index in joined:
            char = ""
        elif char == "\n":
            char = "" if index > 0 and text[index - 1] == "-" else " "
        out.append(char)
    return "".join(out)


def joined_hyphens(
    document: Document,
    switched_off: frozenset[str],
    steps: Sequence[TextStep] = BUILT_IN_STEPS,
) -> dict[int, frozenset[int]]:
    """By block, the offsets of the characters the voice read without: those the
    line-end-hyphens step's edits remove (a joined word's hyphen, a line break) that the
    settled run of `steps` accepted, with the job's categories (#286, #666, #2129). A join
    set aside because an earlier step won (a link, a citation, the reference list) is not
    one: that text shows as printed."""
    return _joins(_settled(document, switched_off, steps).run)


@dataclass(frozen=True)
class Answers:
    """The stored answers an audiobook's script took (#1645): the model its job had and
    the document's store. The page only reads them; it has no decider and asks nothing."""

    model: str
    store: ChoiceStore


def answers_of(record: AudioRecord, work: Path | None) -> Answers | None:
    """The stored answers the audiobook of `record` was made with, read from `work` anew
    (the file is read once per store, and a job may have written it since); None for an
    audiobook made without the AI chooser."""
    if not record.ai or not record.ai_model or work is None:
        return None
    return Answers(record.ai_model, ChoiceFile(work / CHOICES_FILE))


@dataclass(frozen=True)
class Settled:
    """A settled run and the context its last run was made with: what reads the run again
    (the glossary's long forms, #1754) reads it with the same choices, not the rules'."""

    run: StepRun
    context: StepContext
    # each footnote mark the footnote step finds, by block: (start, end, the note's block),
    # in order; found whether or not the audiobook drew its edits (#2311)
    notes: Mapping[int, Sequence[tuple[int, int, int]]] = field(default_factory=dict)


def _settled(
    document: Document,
    switched_off: frozenset[str],
    steps: Sequence[TextStep],
    answers: Answers | None = None,
    skipped_silently: frozenset[str] = frozenset(),
    footnote_hint: str | None = None,
    personal: tuple[Abbreviation, ...] = (),
) -> Settled:
    """The settled run of the steps with the job's categories, switched off and
    `skipped_silently` (#2328), its own `footnote_hint` for the document's language (None:
    the language's words, #2335), and with the stored `answers` as the job's script took them
    (`prepare_script`): the steps run, then once more with the choices when a stored answer
    differs from a rule."""
    off = frozenset(Category(value) for value in switched_off if value in _CATEGORIES)
    silent = frozenset(Category(value) for value in skipped_silently if value in _CATEGORIES)
    context = StepContext(
        document.language, switched_off=off, footnote_hint=footnote_hint, personal=personal
    )
    run = run_steps(document, context, steps, off, skipped_silently=silent)
    if answers is not None:
        choices = stored_choices(questions_of(run, answers.model), answers.store)
        if choices:
            context = replace(context, choices=choices)
            run = run_steps(document, context, steps, off, skipped_silently=silent)
    return Settled(run, context, _note_marks(document, context))


def _note_marks(document: Document, context: StepContext) -> dict[int, list[tuple[int, int, int]]]:
    """Each footnote mark `FootnoteStep` finds, with its note (#2311): by block, (start, end,
    the note's block), in order. A note marked twice (D-421) has both."""
    found: dict[int, list[tuple[int, int, int]]] = {}
    for edit, note in FootnoteStep().marked(document, context)[1]:
        span = edit.span
        found.setdefault(span.block, []).append((span.start, span.end, note))
    for marks in found.values():
        marks.sort()
    return found


# a run holds its document, so a few books' worth: enough to go back and forth between
# books, small enough that a long session's memory stays flat (#443)
STEP_RUNS = 4


class StepRuns:
    """The settled runs the Listen page made, each with its context, kept in memory so the
    next load of the same book reuses its run (#443), least recently used first out past
    `size`. One per server.

    A run is kept under everything it depends on: `source` (the document's id, the hash of
    its `document.json` and the audiobook's stamp), the switched-off categories, the steps
    by id with each plugin's package and version, and the running sci2audio version; for an
    audiobook made with the AI chooser also its model and the stamp of the stored answers,
    so changed answers make a new run (#1660), for one made with Skip silently the
    categories it skips so (#2328), and the footnote hint of its own (#2335)."""

    def __init__(self, size: int = STEP_RUNS) -> None:
        self._size = size
        self._runs: OrderedDict[Hashable, Settled] = OrderedDict()
        self._lock = threading.Lock()  # the server's pages run in threads

    def __len__(self) -> int:
        return len(self._runs)

    def settled(
        self,
        source: tuple[str, ...],
        document: Document,
        switched_off: frozenset[str],
        steps: Sequence[TextStep],
        answers: Answers | None = None,
        skipped_silently: frozenset[str] = frozenset(),
        footnote_hint: str | None = None,
        personal: tuple[Abbreviation, ...] = (),
    ) -> Settled:
        """The settled run of `steps` over `document` and its context, the kept one if its
        key matches."""
        key: tuple[Hashable, ...] = (
            source,
            frozenset(switched_off),
            _steps_key(steps),
            __version__,
        )
        if answers is not None:
            key = (*key, answers.model, answers.store.stamp())
        if skipped_silently:
            key = (*key, frozenset(skipped_silently))
        if footnote_hint is not None:  # "" is one too: it speaks none
            key = (*key, ("footnote_hint", footnote_hint))
        if personal:
            key = (*key, personal)
        with self._lock:
            if key in self._runs:
                self._runs.move_to_end(key)
                return self._runs[key]
        # made outside the lock: a long book's run must not hold up another book's page
        run = _settled(
            document, switched_off, steps, answers, skipped_silently, footnote_hint, personal
        )
        with self._lock:
            self._runs[key] = run
            self._runs.move_to_end(key)
            while len(self._runs) > self._size:
                self._runs.popitem(last=False)
        return run


def _steps_key(steps: Sequence[TextStep]) -> tuple[tuple[str, str, str], ...]:
    """The steps in run order; a plugin's by its package and version too, since an
    upgrade keeps its id."""
    key: list[tuple[str, str, str]] = []
    for step in steps:
        plugin = getattr(step, "plugin", None)
        if isinstance(plugin, PluginInfo):
            key.append((step.id, plugin.distribution, plugin.version))
        else:
            key.append((step.id, "", ""))
    return tuple(key)


def _joins(run: StepRun) -> dict[int, frozenset[int]]:
    # every offset, not the hyphen alone: a join past an accent the Unicode step drops is two
    # edits, and a hyphen kept there has its line break removed with no hyphen next to it
    # (#1948, #2129)
    found: dict[int, set[int]] = {}
    for edit in run.accepted:
        if edit.step == LineEndHyphenStep.id and edit.kind is EditKind.REMOVE:
            found.setdefault(edit.span.block, set()).update(range(edit.span.start, edit.span.end))
    return {block: frozenset(offsets) for block, offsets in found.items()}


_CATEGORIES = frozenset(str(category) for category in Category)


MAX_INDENT = 40  # characters: a code line is never drawn further in than this (#282)


def _code_lines(document: Document) -> dict[str, tuple[int, TextLine]]:
    """The text lines of the document's CODE blocks that have a box, with their pages."""
    wanted = {p.item for b in document.blocks if b.kind is BlockKind.CODE for p in b.parts}
    if not wanted:
        return {}
    return {
        line.id: (page.number, line)
        for page in document.content.pages
        for line in page.lines
        if line.id in wanted and line.box is not None
    }


def _code_pages(
    document: Document, lines: dict[str, tuple[int, TextLine]]
) -> dict[int, Sequence[TextLine]]:
    """The text lines of each page that holds a line of a CODE block (#612)."""
    wanted = {page for page, _ in lines.values()}
    return {page.number: page.lines for page in document.content.pages if page.number in wanted}


def indented(
    block: Block,
    lines: dict[str, tuple[int, TextLine]],
    pages: dict[int, Sequence[TextLine]] | None = None,
) -> str:
    """A code block's text as the player shows it, each printed line indented as on its
    page (#282): a PDF line holds no leading white space, so a line starting further right
    than the block's left edge gets one space for each character width it stands in, the
    width measured on the block's own lines (a typewriter font's letters are all one
    width), at most `MAX_INDENT`. The block's text stays as printed; only the view gains
    the spaces. A block without line boxes (EPUB, Markdown, text) keeps its text.

    The left edge is the block's leftmost line on its first page. On a later page (a
    listing over a page break, #283) it is that line shifted by how much further right the
    later page's text column starts (odd and even pages have other margins), so a part made
    only of indented lines keeps its indent (#612); never right of the part's own leftmost
    line. Where `pages` (each page's lines) gives no column edge, the part's leftmost line
    on its page is the edge."""
    found = [(p.start, *lines[p.item]) for p in block.parts if p.item in lines]
    widths = [_box_width(line) / len(line.text) for _, _, line in found if line.text]
    width = statistics.median(widths) if widths else 0.0
    if width <= 0:
        return block.text.strip("\n")
    left: dict[int, float] = {}
    for _, page, line in found:
        x0 = line.box.x0 if line.box else 0.0
        left[page] = min(left.get(page, x0), x0)
    if pages and len(left) > 1:
        own = {p.item for p in block.parts}
        first = found[0][1]
        start = _column_edge(pages.get(first, ()), left[first], own)
        for page in left:
            edge = _column_edge(pages.get(page, ()), left[page], own)
            if page != first and start is not None and edge is not None:
                left[page] = min(left[page], left[first] + edge - start)
    starts = [0, *(k + 1 for k, char in enumerate(block.text) if char == "\n")]
    indent: dict[int, int] = {}
    for start, page, line in found:
        if line.box is not None:
            indent[start] = min(MAX_INDENT, round((line.box.x0 - left[page]) / width))
    rows = block.text.split("\n")
    shown = [" " * indent.get(start, 0) + row for start, row in zip(starts, rows, strict=True)]
    return "\n".join(shown).strip("\n")


def _column_edge(lines: Iterable[TextLine], left: float, own: Collection[str]) -> float | None:
    """The left edge of the text column a code part stands in, its leftmost line `left`
    points from the page's edge (#612): where most of the page's other lines that reach
    across `left` start (a column's lines start at its edge; indented first lines are
    fewer), the leftmost of equally many. None where no other line reaches across it."""
    starts: dict[int, int] = {}
    for line in lines:
        box = line.box
        if box is not None and line.id not in own and box.x0 <= left + 0.5 and box.x1 > left:
            starts[round(box.x0)] = starts.get(round(box.x0), 0) + 1
    if not starts:
        return None
    most = max(starts.values())
    return float(min(x for x, count in starts.items() if count == most))


def _box_width(line: TextLine) -> float:
    return line.box.x1 - line.box.x0 if line.box else 0.0


def _block_view(
    document: Document,
    number: int,
    chunk_numbers: list[int],
    readalong: ReadAlong,
    notices: dict[int, str],
    element_of: list[str],
    joined: frozenset[int] = frozenset(),
    marks: Sequence[tuple[int, int, str, str]] = (),
    firsts: Sequence[int] = (),
    leaders: frozenset[int] = frozenset(),
    pages: Sequence[tuple[int, str]] = (),  # the printed pages that start inside it
    terms: Sequence[tuple[int, int, int]] = (),  # the glossary's uses printed in it (#1706)
    notes: Sequence[tuple[int, int, int]] = (),  # its footnote marks, with their notes (#2311)
) -> BlockView:
    block = document.blocks[number]
    view = BlockView(number, str(block.kind))
    if block.is_placeholder and number in notices and chunk_numbers:
        view.notice = notices[number]
        if block.kind is BlockKind.CODE:  # the code itself, as printed (D-546)
            view.code = block.text.strip("\n")
        else:
            view.printed = shown(block.text).strip()
        view.element = f"b{number}"
        view.chunk = chunk_numbers[0]
        for n in chunk_numbers:
            element_of[n] = view.element
        return view
    text = block.text
    position = 0
    last_element: str | None = None
    sentence = (0, 0, 0)  # the last sentence: its first chunk, its start, its piece's index
    waiting: list[int] = []  # empty spans before the block's first sentence
    # spans with nothing to say before it (#652): with no sentence in the block, they never
    # make the block the read element; `_place_silent` gives them a neighbour's
    quiet: list[int] = []
    leading: list[int] = []  # markers that open the next sentence (`leading_chunks`, #869)
    for n in sorted(chunk_numbers, key=lambda n: (readalong.chunks[n].span.start, n)):
        span = readalong.chunks[n].span
        silent = not block.is_placeholder and unspoken(text[span.start : span.end])
        if span.start == span.end or span.start < position or silent:
            # an empty span (or one that would overlap, or say nothing, #652) belongs to the
            # sentence before it, or, before the first one, to the first one; a marker
            # belongs to the sentence it opens (#869)
            if n in leaders:
                leading.append(n)
            elif last_element is None:
                (quiet if silent and span.start < span.end else waiting).append(n)
            else:
                element_of[n] = last_element
            continue
        if n < len(firsts) and firsts[n] != n and n - 1 not in leaders and last_element is not None:
            # a piece of a cut sentence (#480), not a sentence a marker leads (#869): the
            # sentence's element runs on to its end, with the text between the pieces
            first, start, index = sentence
            del view.pieces[index:]
            element_of[n] = last_element
            view.pieces.append(
                _piece(
                    text, start, span.end, joined, marks, last_element, first, pages, terms, notes
                )
            )
            position = span.end
            continue
        if span.start > position:
            view.pieces.append(
                _piece(
                    text, position, span.start, joined, marks, pages=pages, terms=terms, notes=notes
                )
            )
        last_element = f"s{n}"
        element_of[n] = last_element
        for early in (*waiting, *quiet, *leading):
            element_of[early] = last_element
        waiting, quiet, leading = [], [], []
        sentence = (n, span.start, len(view.pieces))
        view.pieces.append(
            _piece(text, span.start, span.end, joined, marks, last_element, n, pages, terms, notes)
        )
        position = span.end
    if position < len(text):
        view.pieces.append(
            _piece(text, position, len(text), joined, marks, pages=pages, terms=terms, notes=notes)
        )
    for early in waiting:  # the block has no sentence: the block is what they read
        element_of[early] = f"b{number}"
    if not view.read and any(element_of[n] == f"b{number}" for n in chunk_numbers):
        # only empty spans point here: the block itself is what they read
        view.element = f"b{number}"
        view.chunk = chunk_numbers[0]
    return view


def _place_silent(readalong: ReadAlong, element_of: list[str], silent: frozenset[int]) -> None:
    """Give a silent chunk that got no element in its block (#652: a block of only "-")
    the element of the nearest chunk before it in its chapter that has one, else of the
    nearest after it: the highlight stays on that sentence while it plays, never on the
    silent block. A run of silent chunks takes it through each other."""
    chunks = readalong.chunks

    def take(n: int, k: int) -> None:
        if not element_of[n] and 0 <= k < len(chunks) and chunks[k].chapter == chunks[n].chapter:
            element_of[n] = element_of[k]

    for n in sorted(silent):
        take(n, n - 1)
    for n in sorted(silent, reverse=True):
        take(n, n + 1)


def _piece(
    text: str,
    start: int,
    end: int,
    joined: frozenset[int],
    marks: Sequence[tuple[int, int, str, str]],
    element: str | None = None,
    chunk: int | None = None,
    pages: Sequence[tuple[int, str]] = (),
    terms: Sequence[tuple[int, int, int]] = (),
    notes: Sequence[tuple[int, int, int]] = (),
) -> Piece:
    found = marks or pages or terms or notes
    parts = _parts(text, start, end, joined, marks, pages, terms, notes) if found else ()
    return Piece(shown(text, start, end, joined), element, chunk, parts)


def chapter_data(view: PlayerView, n: int) -> dict[str, Any]:
    """Chapter `n` of the view as the page's script holds it (`PlayerView.data`): the
    chapter, its chunks with their numbers in the book, their sentences, its show events
    (#2295), its items skipped silently (#2340), the notes whose events are its own (#2306)
    and the rows of the items that can be captured whose item or sentence it holds (#2470)."""
    chapter = view.chapters[n]
    first = chapter.first_chunk
    end = view.chapters[n + 1].first_chunk if n + 1 < len(view.chapters) else len(view.chunks)
    sentences = view.sentences or list(range(len(view.chunks)))
    return {
        "chapter": {
            "title": chapter.title,
            "file": chapter.source,
            "offset": chapter.offset,
            "start": chapter.start,
            "first": first,
        },
        "first": first,
        "chunks": [list(chunk) for chunk in view.chunks[first:end]],
        "sentences": sentences[first:end],
        "shows": [_show(event) for event in view.shows if first <= event.chunk < end],
        "silent": _silent(chapter),
        "notes": [_note(note) for note in view.notes if first <= note.show.chunk < end],
        # its own items, and an earlier chapter's whose caption it reads, which then takes
        # over the row the page has (#2470)
        "items": [
            row
            for c, each in enumerate(view.chapters)
            for row in _item_rows(each)
            if c == n or first <= row[1] < end
        ],
    }


def player_of(
    current: Current,
    document: Document,
    digest: str,
    document_id: str,
    stamp: str | None,
    *,
    figures: bool = True,
    pictures: Path | None = None,
    steps: Sequence[TextStep] = BUILT_IN_STEPS,
    runs: StepRuns | None = None,
    work: Path | None = None,
    maths: Mapping[str, str] | None = None,
    tex: Mapping[str, str] | None = None,
) -> tuple[PlayerView, SentenceMap]:
    """Everything the Listen page shows of the audiobook that plays (`current`), made from
    `document` (the SHA-256 of its file `digest`), as the audiobook object found them
    (#1536), with the sentences of that document in this audiobook, which the view shows
    and the captures are placed in (#397, #1540). Without `figures` no notice box shows
    its figure (a command-line job whose file is gone or changed, #580); `pictures` as for
    `build_view`. `steps` are the server's (its runner's, plugins included, #666); of their
    plugin steps only those the record names made the audiobook and are used (D-852), so a
    plugin installed, upgraded or added since shows no edit the voice never said. With
    `runs` the settled run is kept there for the next call (#443). `stamp` is
    the audiobook's stamp, which its settled run is kept by (None: nothing to key on).
    `work` is the document's work folder: an audiobook made with the AI chooser is drawn
    with the answers stored there, as its script took them (#1660); nothing is asked. It
    is also where the pictures a Markdown file holds itself are kept (#1121). `maths` and
    `tex` as for `build_view`."""
    record, located = current.record, current.located
    steps = tuple(
        step for step in steps if getattr(step, "plugin", None) is None or step.id in record.plugins
    )
    answers = answers_of(record, work)
    settled = None
    if runs is not None and stamp is not None:
        settled = runs.settled(
            (document_id, digest, stamp),
            document,
            record.switched_off,
            steps,
            answers,
            record.skipped_silently,
            record.footnote_hint(document.language),
            record.personal,
        )
    sentences = sentence_map(document, located.readalong)
    view = build_view(
        document,
        record,
        located.readalong,
        steps,
        figures=figures,
        pictures=pictures,
        embedded=work,
        settled=settled,
        sentences=sentences,
        answers=answers,
        maths=maths,
        tex=tex,
    )
    if current.growing is not None:
        view.planned = planned_chapters(current.growing, document)
        planned = {chapter.index for chapter in view.planned}
        view.pane = view.pane or holds(document, planned, lambda block: block.is_placeholder)
        view.strip = view.strip or holds(
            document, planned, lambda block: block.kind is BlockKind.FOOTNOTE
        )
    return view, sentences


def holds(document: Document, chapters: Collection[int], wanted: Callable[[Block], bool]) -> bool:
    """Whether a block `wanted` picks lies in one of the document's `chapters` (by their
    index): what a growing book's areas start with (spec #2294 decisions 8 and 16)."""
    return any(
        wanted(document.blocks[n])
        for chapter in find_chapters(document)
        if chapter.index in chapters
        for n in range(chapter.start, chapter.end)
    )


def audiobook_file_of(
    current: Current, record: ChapterRecord | None, name: str, vouched: Vouched
) -> Path | None:
    """The file `name` of the audiobook that plays, `current`, if it is one of its files
    (or a whole-book file its chapter record, `record`, names and `vouched` vouches for
    there); else None."""
    if name in current.record.names:
        return in_folder(current.located.folder, name)
    found = _built(record, current.located.folder, name, vouched)
    if found is None or record is None or current.kept is None:
        return found
    # of a book with a chapter's files gone, only a whole-book file of chapters that play
    # (#1296)
    playing = {c.fingerprint for c in record.chapters if c.index in current.kept}
    held = next(entry.chapters for entry in record.built if entry.file.name == name)
    return found if set(held) <= playing else None


# ---- the whole book, built on request (#725, LW-03) ---------------------------------------


@dataclass(frozen=True)
class WholeBook:
    """What the download dialog needs to know of the document's whole-book file of one kind.

    `missing` are the titles of the chosen chapters not made yet. `name` is a file to serve
    now: one built from exactly the chapters made, as the chapter record vouches for it
    (size and SHA-256), or the M4B an audio job of before #725 wrote. `buildable` is false
    for an audiobook without a chapter record (made before #723): only its own M4B is there."""

    missing: tuple[str, ...]
    name: str | None
    buildable: bool = True


def whole_book(
    current: Current,
    kind: str,
    record: ChapterRecord | None,
    document: Document | None,
    vouched: Vouched,
    *,
    figure_marks: bool = False,
) -> WholeBook:
    """The document's whole-book file of `kind` ("m4b" or "mp3") in the folder its
    audiobook is in, as its chapter record (`record`) names it and `vouched` vouches for
    it; `document` gives the chosen chapters their titles (None: it can't be read). A
    chapter whose files are gone from a finished book is not made (#1296): it is missing,
    and no file holding it is offered."""
    if record is None:
        old = current.record.m4b if kind == "m4b" and not figure_marks else None
        return WholeBook((), old, buildable=False)
    if document is None:
        planned = [Planned(index, "", None) for index in record.planned]
    else:
        planned = planned_chapters(record, document)
    kept = current.kept
    chapters = [c for c in record.chapters if kept is None or c.index in kept]
    made = {chapter.index for chapter in chapters}
    gone = [c.index for c in record.chapters if c.index not in made]
    asked = [p.index for p in planned]
    titles = {c.index: c.title for c in record.chapters} | {p.index: p.title for p in planned}
    asked += [i for i in gone if i not in asked]
    missing = tuple(titles.get(i) or str(i + 1) for i in asked if i not in made)
    held = tuple(chapter.fingerprint for chapter in chapters)
    wanted = "marks" if figure_marks else ""
    folder = current.located.folder
    for entry in record.built:
        if entry.kind != kind or entry.chapters != held or entry.figures != wanted:
            continue
        file = entry.file
        if vouched(folder, file.name, file.bytes, file.sha256):
            return WholeBook(missing, file.name)
    return WholeBook(missing, None)


def _built(record: ChapterRecord | None, folder: Path, name: str, vouched: Vouched) -> Path | None:
    """`<folder>/<name>` if the chapter record names it as a whole-book file and `vouched`
    vouches for it there."""
    if record is None:
        return None
    for entry in record.built:
        file = entry.file
        if file.name == name:
            if not vouched(folder, file.name, file.bytes, file.sha256):
                return None
            return in_folder(folder, name)
    return None
