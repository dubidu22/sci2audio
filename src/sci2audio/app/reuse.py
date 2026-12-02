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
  cannot be brought back (`kept_settings`), and a form that never refuses and gives only
  what the web's note of an audiobook needs (`kept_or_own`);
- the book's details and output settings for the book builder (`book_details`);
- what differs from another made-with record (`changes`, `settings_changed`).

The whole-book judgement (`judge_whole_book`, #1527) says over plain values what a run does
with the earlier work of its book: starts fresh, resumes an unfinished run, adds chapters to
a finished audiobook, finds the finished audiobook with nothing to add, replaces it all, or
refuses in today's words. The audio job and the finished check of `convert --with-script`
both ask it, each in its own sequence, before the script is prepared.

No file access here: reading and writing the chapter record stay in `playable.py`, and
whatever needs the output folder (which recorded files are still as written, the version 1
guess at the book by its file names) stays with the jobs and is handed in as values.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from enum import Enum
from typing import TYPE_CHECKING, Any

from sci2audio.app.job import (
    OutputExistsError,
    SettingsChangedError,
    settings_changes,
    settings_data,
)
from sci2audio.app.playable import ChapterRecord, settings_key
from sci2audio.app.settings import JobSettings
from sci2audio.output import BookInfo, OutputSettings
from sci2audio.textprep import Category

if TYPE_CHECKING:
    from sci2audio.app.voice import VoiceSource

EARLIER_VERSION = (
    "the chapters made so far were made by an earlier version of sci2audio, which did not "
    "keep their settings; choose to replace them"
)
UNREADABLE_SETTINGS = (
    "the settings the chapters made so far were made with cannot be read; choose to replace them"
)
PRINTED_ORDER_ONLY = (
    "chapters are added only to an audiobook read in printed order, and this one is read in "
    "the order chosen; choose to replace them"
)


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
    ) -> MadeWith:
        """What a run's chapters are made with, as their record is to keep it."""
        return cls(
            {
                "settings": {k: v for k, v in settings_data(settings).items() if k != "chapters"},
                "voice": [voice.engine, voice.version_of(voice_id), voice_id],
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
        does not say (version 1)."""
        if self.raw is None:
            return None
        return list(self.raw.get("book", [])[:2]) == [book.title, list(book.authors)]

    def kept_settings(self, settings: JobSettings) -> tuple[JobSettings, OutputSettings]:
        """The settings and output settings the chapters were made with, for a job that
        keeps them (#726): only `settings`' chapter choice and output folder are the job's.
        OutputExistsError when they cannot be brought back: made by an earlier version, or
        not read. A record lacking a whole part raises KeyError, as it always did."""
        if self.raw is None:  # a version 1 record holds only their hash
            raise OutputExistsError(EARLIER_VERSION)
        data, output = self.raw["settings"], self.raw["output"]
        try:
            kept = JobSettings(
                language=data["language"],
                switched_off=frozenset(Category(c) for c in data["switched_off"]),
                chapters=settings.chapters,
                voice=data["voice"],
                speed=data["speed"],
                letter_pace=data["letter_pace"],
                subtitles=output["subtitles"],
                plugins=data.get("plugins", True),
                output_folder=settings.output_folder,
            )
            kept_output = OutputSettings(**output)
        except (KeyError, TypeError, ValueError) as error:
            raise OutputExistsError(UNREADABLE_SETTINGS) from error
        return kept, kept_output

    def kept_or_own(self, settings: JobSettings) -> JobSettings:
        """`settings` with the language, voice, categories switched off and plugins the
        chapters were made with, all that the web's note of an audiobook needs; never
        refuses: `settings` as given when the record does not hold them readably. Looser
        than `kept_settings` on purpose: it reads nothing else, so a part it does not need
        cannot stop it."""
        if self.raw is None:
            return settings
        try:
            data = self.raw["settings"]
            return replace(
                settings,
                language=data["language"],
                voice=data["voice"],
                switched_off=frozenset(Category(c) for c in data["switched_off"]),
                plugins=data.get("plugins", True),
            )
        except (KeyError, TypeError, ValueError):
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
        except (KeyError, TypeError, ValueError) as error:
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


class BookVerdict(Enum):
    """What a run does with the earlier work of its book (#1527)."""

    FRESH = "fresh"  # no earlier work of this book: no record, or another book's
    RESUME = "resume"  # this book's unfinished run
    ADD = "add"  # this book's finished audiobook, with chapters to add (#726)
    FINISHED = "finished"  # this book's finished audiobook, with nothing to add (D-163)
    REPLACE = "replace"  # every chapter made anew (`overwrite`)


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
