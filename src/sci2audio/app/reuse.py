"""What a run can reuse of a project's earlier work (#1524): the made-with record of the
chapter record, read through one typed view (#1526).

The made-with record (`ChapterRecord.made`, `playable.py`) holds what the project's
chapters were made with: the job settings but the chapter choice, the voice (engine, its
version, the voice's name), the output settings and the book's details. Its raw data is the
source of truth: it is what the settings key hashes and what the chapter record writes
back, unchanged; the view answers from it and never rebuilds it from typed fields, so a
field it does not know is kept, hashed and compared as before. A version 1 record keeps
none of it, only its hash.

The view answers, each as the code that read the raw data did:

- is this the same book (title and authors), or unknown for a version 1 record, whose
  caller guesses by the file names;
- the kept settings and output settings for a job that keeps them, refusing when they
  cannot be brought back (`kept_settings`; for a Regenerate, with the saved value of a
  setting the book's version did not have, `saved_where_missing`, #2349), and a form that
  never refuses and gives only what the web's note of an audiobook needs (`kept_or_own`);
- the book's details and output settings for the book builder (`book_details`);
- what differs from another made-with record (`changes`, `settings_changed`).

The whole-book judgement (`judge_whole_book`, #1527) says over plain values what a run does
with the earlier work of its book: starts fresh, resumes an unfinished run, adds chapters to
a finished audiobook, finds the finished audiobook with nothing to add, replaces it all, or
refuses in today's words. The audio job and the finished check of `convert --with-script`
both ask it, each in its own sequence, before the script is prepared.

Two more judgements follow it (#1528). The files in the run's way (`judge_existing_files`,
over the names `kept_files` says are the run's own): nothing, or the refusal naming them,
asked by the audio job before any speech. And each chapter of the run's plan
(`judge_chapters`): taken as it is, spoken again, or new, asked by the audio job for the
chapters it need not speak and by the finished check, which takes the audiobook only with
every chapter taken; the chunk timings behind a chapter's fingerprint come from the asker.

No file access here: reading and writing the chapter record stay in `playable.py`, and
whatever needs the output folder (which recorded files are still as written, the version 1
guess at the book by its file names) stays with the jobs and is handed in as values.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import dataclass, replace
from enum import Enum
from typing import TYPE_CHECKING, Any

from sci2audio.app.audiobook import MadeBy, made_by, silent_kinds
from sci2audio.app.cost import DEFAULT_MODEL
from sci2audio.app.job import (
    OutputExistsError,
    SettingsChangedError,
    settings_changes,
    settings_data,
)
from sci2audio.app.personal import personal_data
from sci2audio.app.playable import ChapterRecord, PlayableChapter, settings_key
from sci2audio.app.settings import JobSettings
from sci2audio.app.versions import version_of
from sci2audio.output import BookInfo, OutputSettings
from sci2audio.textprep import Category
from sci2audio.textprep.personal import Abbreviation

if TYPE_CHECKING:
    from sci2audio.app.voice import VoiceSource

EARLIER_VERSION = (
    "the chapters made so far were made by an earlier version of sci2audio, which did not "
    "keep their settings; choose to replace them"
)
UNREADABLE_SETTINGS = (
    "the settings the chapters made so far were made with cannot be read; choose to replace them"
)
# what reading stored data that is not of the shape written can raise, short of a bug: a
# part or field missing, a value of another kind (a list where a text belongs has no text
# methods), an integer too large for a float (JSON keeps any) (#1572)
_NOT_READ = (LookupError, TypeError, ValueError, AttributeError, ArithmeticError)
PRINTED_ORDER_ONLY = (
    "chapters are added only to an audiobook read in printed order, and this one is read in "
    "the order chosen; choose to replace them"
)


# The settings a record names only when they are not their default (`settings._form`), each
# with the last release that did not have it (#2349): a record of that release or an earlier
# one could not name it, so the key missing says nothing of what was chosen. A setting added
# later and written only so needs its line here (`test_app_reuse.py` compares the two).
LAST_WITHOUT = {
    "plugins": "1.4.1",
    "skipped_silently": "1.5.0",
    "acronym_full_uses": "1.5.0",
    "acronym_scope": "1.5.0",
    "footnote_hints": "1.5.0",
    "ai": "1.5.0",
    "ai_model": "1.5.0",
}
_ALWAYS_WRITTEN = ("language", "switched_off", "voice", "speed", "letter_pace")


def saved_where_missing(made_with: str, running: str) -> frozenset[str]:
    """The settings that take the saved value when the record of a book the sci2audio
    version `made_with` made lacks them, for a Regenerate (#2344 decision 4): one every
    record names, and one that version did not have yet. Any other was left at its default,
    and so was every one of a book the running version made, even while that version still
    bears the number of the last release without the setting."""
    missing = set(_ALWAYS_WRITTEN)
    if made_by(made_with, running) is not MadeBy.SAME:
        made = version_of(made_with) or (0, 0, 0)  # no version named: made before v1.0
        missing |= {
            name
            for name, release in LAST_WITHOUT.items()
            if (last := version_of(release)) is not None and made <= last
        }
    return frozenset(missing)


# a view, not a value: it holds the record's own mutable dictionary, so it is compared and
# hashed by identity
@dataclass(frozen=True, eq=False)
class MadeWith:
    """The made-with record of a chapter record, `raw` as stored (None: version 1)."""

    raw: dict[str, Any] | None

    @classmethod
    def of(cls, record: ChapterRecord) -> MadeWith:
        return cls(record.made)

    @classmethod
    def for_run(
        cls,
        settings: JobSettings,
        voice: VoiceSource,
        voice_id: str,
        output_settings: OutputSettings,
        book: BookInfo,
        personal: tuple[Abbreviation, ...] = (),
    ) -> MadeWith:
        """What a run's chapters are made with, as their record is to keep it."""
        return cls(
            {
                **personal_data(personal),
                "settings": {k: v for k, v in settings_data(settings).items() if k != "chapters"},
                "voice": [voice.engine_of(voice_id), voice.version_of(voice_id), voice_id],
                "output": dataclasses.asdict(output_settings),
                "book": [book.title, list(book.authors), book.language],
            }
        )

    @property
    def known(self) -> bool:
        """False for a version 1 record, which keeps only the hash of what it was made with."""
        return self.raw is not None

    @property
    def key(self) -> str:
        """The chapter record's `settings`: the hash of the raw data. The chapter choice is
        not in it, so adding chapters keeps the settings (#726)."""
        return settings_key(self.raw)

    def same_book(self, book: BookInfo) -> bool | None:
        """True if the chapters are of `book` (its title and authors); None when the record
        does not say (version 1). OutputExistsError when the record's book details cannot
        be compared (#1572); details of another shape that compare are another book's."""
        if self.raw is None:
            return None
        try:
            recorded = list(self.raw.get("book", [])[:2])
        except _NOT_READ as error:
            raise OutputExistsError(UNREADABLE_SETTINGS) from error
        return recorded == [book.title, list(book.authors)]

    def kept_settings(
        self, settings: JobSettings, *, saved: Collection[str] = ()
    ) -> tuple[JobSettings, OutputSettings]:
        """The settings and output settings the chapters were made with, for a job that
        keeps them (#726): only `settings`' chapter choice, output folder and spending
        limit are the job's. A record from before the AI switch was made with it off. A
        setting named in `saved` that the record lacks is `settings`' own, the saved one: a
        Regenerate passes it (`saved_where_missing`, #2349), chapters added never do, as
        they would then differ from the others.
        OutputExistsError when they cannot be brought back: made by an earlier version, or
        not read, whatever is wrong with them (#1572)."""
        if self.raw is None:  # a version 1 record holds only their hash
            raise OutputExistsError(EARLIER_VERSION)
        try:
            data, output = self.raw["settings"], self.raw["output"]
            if not isinstance(data, dict):  # else every setting would read as missing
                raise TypeError("the settings are not a mapping")
            silent_saved = "skipped_silently" in saved and "skipped_silently" not in data
            data = {name: getattr(settings, name) for name in saved} | data
            switched_off = frozenset(Category(c) for c in data["switched_off"])
            # a kind the record switched off stays read as printed, however it is saved since
            silent = settings.skipped_silently - switched_off if silent_saved else _silent(data)
            kept = JobSettings(
                language=data["language"],
                switched_off=switched_off,
                skipped_silently=silent,
                chapters=settings.chapters,
                voice=data["voice"],
                speed=data["speed"],
                letter_pace=data["letter_pace"],
                acronym_full_uses=data.get("acronym_full_uses", 1),
                acronym_scope=data.get("acronym_scope", "chapter"),
                footnote_hints=data.get("footnote_hints", ()),
                subtitles=output["subtitles"],
                plugins=data.get("plugins", True),
                output_folder=settings.output_folder,
                ai=data.get("ai", False),
                ai_model=data.get("ai_model", DEFAULT_MODEL),
                ai_limit=settings.ai_limit,
            )
            kept_output = OutputSettings(**output)
        except _NOT_READ as error:
            raise OutputExistsError(UNREADABLE_SETTINGS) from error
        return kept, kept_output

    def kept_or_own(self, settings: JobSettings) -> JobSettings:
        """`settings` with the language, voice, categories switched off and skipped
        silently, footnote hints, acronym settings, plugins, AI switch and model the chapters
        were made with, all that the web's note of an audiobook needs (and its replay of what
        a model decided); never refuses: `settings` as given when the record does not hold
        them readably. Looser than `kept_settings` on purpose: it reads nothing else, so a
        part it does not need cannot stop it."""
        if self.raw is None:
            return settings
        try:
            data = self.raw["settings"]
            return replace(
                settings,
                language=data["language"],
                voice=data["voice"],
                switched_off=frozenset(Category(c) for c in data["switched_off"]),
                skipped_silently=_silent(data),
                footnote_hints=data.get("footnote_hints", ()),
                acronym_full_uses=data.get("acronym_full_uses", 1),
                acronym_scope=data.get("acronym_scope", "chapter"),
                plugins=data.get("plugins", True),
                ai=data.get("ai", False),
                ai_model=data.get("ai_model", DEFAULT_MODEL),
            )
        except _NOT_READ:
            return settings

    def book_details(self) -> tuple[BookInfo, OutputSettings]:
        """The book's details (no cover) and the output settings the chapters were made
        with, for the book builder; ValueError when the record does not hold them readably."""
        if self.raw is None:
            raise ValueError("a version 1 record keeps no book details")
        try:
            title, authors, language = self.raw["book"]
            settings = OutputSettings(**self.raw["output"])
            book = BookInfo(
                title=str(title), authors=tuple(str(a) for a in authors), language=str(language)
            )
        except _NOT_READ as error:
            raise ValueError("the book details cannot be read") from error
        return book, settings

    def changes(self, other: MadeWith) -> list[str]:
        """What differs in `other`, in words ("settings speed: 1.0, now 1.2")."""
        return settings_changes(self._known(), other._known())

    def settings_changed(self, other: MadeWith) -> SettingsChangedError:
        """The error refusing a run made with `other` to add to these chapters (#726)."""
        return SettingsChangedError(self._known(), other._known())

    def _known(self) -> dict[str, Any]:
        if self.raw is None:
            raise OutputExistsError(EARLIER_VERSION)
        return self.raw


def _silent(settings: dict[str, Any]) -> frozenset[Category]:
    """The kinds a record's `settings` name as skipped silently; ValueError for what no job
    writes."""
    return frozenset(Category(kind) for kind in silent_kinds(settings))


class BookVerdict(Enum):
    """What a run does with the earlier work of its book (#1527).

    RESUME and FINISHED also answer an asker that takes chapters one by one (`whole` not
    set) when no chapter of the record counts as made, its settings and order not compared:
    the record then lends the run nothing, and which of its chapters are taken as they are,
    and which of its files are the run's own, is left to `kept_files` and `judge_chapters`.
    For a finished audiobook that is none: every chosen chapter with files of its own is
    spoken anew, and its files are refused without `overwrite` (D-163)."""

    FRESH = "fresh"  # no earlier work of this book: no record, or another book's
    # this book's unfinished run, or one none of whose chapters counts as made
    RESUME = "resume"
    ADD = "add"  # this book's finished audiobook, with chapters to add (#726)
    # this book's finished audiobook with nothing to add (D-163), or one none of whose
    # chapters counts as made
    FINISHED = "finished"
    # whatever is in the run's way is replaced (`overwrite`); a chapter still the same under
    # the same settings is taken as it is all the same (#723)
    REPLACE = "replace"


@dataclass(frozen=True)
class WholeBook:
    """The whole-book verdict, and the chapters the run makes in place of the chosen ones:
    those made so far and the chosen ones, in printed order (#726); None: the chosen ones."""

    verdict: BookVerdict
    chapters: tuple[int, ...] | None = None


def reading_order(chosen: Sequence[int]) -> str:
    """The order the chapters are read in, as the chapter record keeps it: "book" (printed
    order) unless the person chose another (#119)."""
    return "book" if list(chosen) == sorted(chosen) else "chosen"


def judge_whole_book(
    record: ChapterRecord | None,
    made: MadeWith,
    chosen: Sequence[int],
    *,
    this_book: bool,
    owned: Collection[str],
    overwrite: bool,
    keep_settings: bool,
    whole: bool,
) -> WholeBook:
    """What a run made with `made` does with the earlier work `record` notes, when the
    chapters `chosen` are to be read in the order given; raises OutputExistsError (or its
    SettingsChangedError) with today's words when the run cannot go on without `overwrite`.

    `this_book`: the record is of this run's book (`MadeWith.same_book`, or the guess by
    file names for a version 1 record); another book's adds nothing, and its files are
    any other files. `owned`: the names of the recorded files still in the output folder as
    the job wrote them; a chapter counts as made when it has files and all of them are such.
    `keep_settings`: the run keeps the settings the chapters were made with, so what still
    differs is what keeping cannot bring back (the voice's version).

    `whole`: the asker takes the earlier audiobook whole or not at all (the finished check,
    which vouches for its files itself), so it is compared with this run even when no
    chapter of it counts as made, as with an audiobook of an M4B alone. The audio job takes
    chapters one by one: a record none of whose chapters it can take is neither compared
    nor added to, and which of its files are the job's own is not this judgement's."""
    if overwrite:
        return WholeBook(BookVerdict.REPLACE)
    if record is None or not this_book:
        return WholeBook(BookVerdict.FRESH)
    own = set(owned)
    made_so_far = {c.index for c in record.chapters if c.files and {f.name for f in c.files} <= own}
    nothing_to_add = WholeBook(BookVerdict.FINISHED if record.complete else BookVerdict.RESUME)
    if not made_so_far and not whole:
        return nothing_to_add
    earlier = MadeWith.of(record)
    if not earlier.known:
        raise OutputExistsError(EARLIER_VERSION)
    if record.settings != made.key:
        if keep_settings:
            changes = "; ".join(earlier.changes(made))
            raise OutputExistsError(
                f"the chapters made so far cannot be matched: {changes}; choose to replace them"
            )
        raise earlier.settings_changed(made)
    if record.order == "chosen" or reading_order(chosen) == "chosen":
        if tuple(chosen) != record.planned:
            raise OutputExistsError(PRINTED_ORDER_ONLY)
        return nothing_to_add
    if record.complete and set(chosen) <= made_so_far:
        return nothing_to_add
    union = tuple(sorted({*chosen, *made_so_far}))
    return WholeBook(BookVerdict.ADD if record.complete else BookVerdict.RESUME, union)


def kept_files(
    record: ChapterRecord | None, made: MadeWith, verdict: BookVerdict, owned: Collection[str]
) -> frozenset[str]:
    """The names of the files in the output folder that are the run's own to keep or replace
    (#723): `owned`, the record's files still as the job wrote them, when the record's
    chapters were made with this run's settings (`made`). None of a finished audiobook the
    run adds nothing to (verdict FRESH or FINISHED): it is replaced only with `overwrite`
    (D-163)."""
    if record is None or record.settings != made.key:
        return frozenset()
    if record.complete and verdict in (BookVerdict.FRESH, BookVerdict.FINISHED):
        return frozenset()
    return frozenset(owned)


def judge_existing_files(
    targets: Sequence[str], existing: Collection[str], kept: Collection[str]
) -> None:
    """Refuse a run that would replace files that are not its own (D-163; output checks
    again when it writes, D-119): OutputExistsError naming each of `targets` (the names of
    the files the run writes, in its order) that is among `existing` and not among `kept`
    (`kept_files`). The audio job asks it before any speech, unless it replaces them all."""
    if found := [name for name in targets if name in existing and name not in kept]:
        raise OutputExistsError(
            f"these files exist already: {', '.join(found)}; choose to replace them"
        )


class ChapterVerdict(Enum):
    """What a run does with one chapter of its plan (#1528)."""

    TAKEN = "taken"  # taken as it is: number, files and fingerprint are the earlier run's
    # the record notes a chapter of this index and the run speaks it again; replacing
    # (REPLACE), the record is not asked whose it is, so another book's counts too
    AGAIN = "again"
    # the record notes no chapter of this index, or there is none, or it is another
    # book's (FRESH)
    NEW = "new"


@dataclass(frozen=True)
class PlannedChapter:
    """A chapter of this run's plan as the record is compared with it: its job chapter
    index, its number in the book and the names of its files."""

    index: int
    number: int
    files: frozenset[str]


@dataclass(frozen=True)
class ChapterJudgement:
    """A planned chapter's verdict, and the record's entry it is taken from (TAKEN only)."""

    index: int
    verdict: ChapterVerdict
    earlier: PlayableChapter | None = None


def judge_chapters(
    record: ChapterRecord | None,
    made: MadeWith,
    planned: Sequence[PlannedChapter],
    verdict: BookVerdict,
    *,
    owned: Collection[str],
    fingerprint: Callable[[int], str | None],
) -> Iterator[ChapterJudgement]:
    """Each chapter of `planned`, in order: taken as it is, spoken again, or new; never
    refuses. A chapter is taken as it is when the record's chapters were made with this
    run's settings (`made`) and an entry of the record for it has its number and exactly
    its files, every one of them in `owned` (the names still the job's own), and the
    fingerprint `fingerprint(index)` gives. Of two such entries, which only a hand writes,
    the later is taken.

    `fingerprint` is asked only for a chapter whose number and files match, once: it times
    the chapter from the chunk cache, the slowest step, and gives None when a chunk it times
    is not there. Which sentences it leaves out of the timing is the asker's (#1523): the
    audio job none, so a rerun tries a sentence the voice could not speak again and makes
    its chapter again; the finished check those the record lists as skipped, timing the
    chapter as it was made (#1252). One chapter at a time: an asker that needs them all
    taken stops at the first that is not."""
    entries: dict[int, list[PlayableChapter]] = {}
    for entry in record.chapters if record is not None else ():
        entries.setdefault(entry.index, []).append(entry)
    same = record is not None and record.settings == made.key
    own = set(owned)
    for chapter in planned:
        noted = entries.get(chapter.index, [])
        taken = None
        if same:
            matching = [
                e
                for e in noted
                if e.number == chapter.number
                and {f.name for f in e.files} == chapter.files
                and chapter.files <= own
            ]
            if matching:
                printed = fingerprint(chapter.index)
                taken = next((e for e in reversed(matching) if e.fingerprint == printed), None)
        if taken is not None:
            yield ChapterJudgement(chapter.index, ChapterVerdict.TAKEN, taken)
        elif noted and verdict is not BookVerdict.FRESH:
            yield ChapterJudgement(chapter.index, ChapterVerdict.AGAIN)
        else:
            yield ChapterJudgement(chapter.index, ChapterVerdict.NEW)
