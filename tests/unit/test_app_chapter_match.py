"""Which chapters a Regenerate makes when this version finds the document's chapters
differently (#2396), over plain titles and over the records a book left in its working
folder. The job itself is tested through the API in `test_web_regenerate.py`."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from app_helpers import document_with
from test_audiobook_object import chapter_record

from sci2audio.app import EVERY_CHAPTER
from sci2audio.app.chapter_match import (
    MadeChapters,
    chapters_now,
    chapters_to_make,
    made_chapters,
)
from sci2audio.app.job import ChaptersDifferError
from sci2audio.app.playable import ChapterRecord
from sci2audio.core import Document, Section, to_data

INTRO, METHODS, RESULTS, END = "Introduction", "Methods", "Results", "Conclusion"
BOOK = (INTRO, METHODS, RESULTS, END)


# ---- the same chapters by title ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("planned", "old", "new", "now"),
    [
        ((0, 1, 2, 3), BOOK, BOOK, (0, 1, 2, 3)),
        ((2, 0, 1), BOOK, BOOK, (2, 0, 1)),  # in the order the person chose (#119)
        # a heading added before the planned ones, or at the very start
        ((2, 3), BOOK, (INTRO, "Background", METHODS, RESULTS, END), (3, 4)),
        ((3, 2), BOOK, (INTRO, "Background", METHODS, RESULTS, END), (4, 3)),
        ((0, 1, 2, 3), BOOK, ("Abstract", *BOOK), (1, 2, 3, 4)),
        # one dropped, added or worded otherwise among those left out
        ((2, 3), BOOK, (INTRO, RESULTS, END), (1, 2)),
        ((0,), BOOK, (INTRO, METHODS, "More", RESULTS, END), (0,)),
        ((2,), BOOK, (INTRO, METHODS, RESULTS, "Conclusions"), (2,)),
        # those left out printed in another order
        ((0, 1), BOOK, (INTRO, METHODS, END, RESULTS), (0, 1)),
    ],
)
def test_planned_chapters_are_found_by_their_titles(
    planned: tuple[int, ...], old: tuple[str, ...], new: tuple[str, ...], now: tuple[int, ...]
) -> None:
    assert chapters_now(planned, old, new) == now


@pytest.mark.parametrize(
    ("planned", "new"),
    [
        ((0, 1, 2, 3), (INTRO, METHODS, END)),  # a planned heading gone
        ((1,), (INTRO, "Method", RESULTS, END)),  # or worded otherwise
        ((0, 1), (METHODS, INTRO, RESULTS, END)),  # another order
        ((3,), ()),
    ],
)
def test_a_planned_chapter_not_found_in_its_order_leaves_nothing_to_make(
    planned: tuple[int, ...], new: tuple[str, ...]
) -> None:
    assert chapters_now(planned, BOOK, new) is None


@pytest.mark.parametrize(
    ("planned", "new"),
    [
        # what was read in a planned chapter would be left out
        ((0, 1, 2, 3), (INTRO, METHODS, "More", RESULTS, END)),
        ((3,), (*BOOK, "Notes")),
        # what the person left out would be read in one
        ((1, 3), (INTRO, METHODS, END)),
        ((2,), (INTRO, METHODS, RESULTS)),
    ],
)
def test_a_planned_chapter_that_holds_other_text_now_leaves_nothing_to_make(
    planned: tuple[int, ...], new: tuple[str, ...]
) -> None:
    """A heading added inside it, or the one that ended it dropped."""
    assert chapters_now(planned, BOOK, new) is None


TWICE = (INTRO, METHODS, "Discussion", RESULTS, "Discussion")


@pytest.mark.parametrize(
    ("planned", "new", "now"),
    [
        ((2, 4), TWICE, (2, 4)),
        ((4,), ("Abstract", *TWICE), (5,)),
        ((1,), ("Abstract", *TWICE), (2,)),
        # one more or one fewer: which is which is not certain, wherever they stand
        ((2,), (*TWICE[:4], "Discussion", "Discussion"), None),
        ((2,), TWICE[:4], None),
        ((4,), (INTRO, METHODS, RESULTS, "Discussion"), None),
        # as many, at other places: the first is another chapter now
        ((2,), (INTRO, "Discussion", METHODS, RESULTS, "Discussion"), None),
        ((4,), (INTRO, "Discussion", METHODS, RESULTS, "Discussion"), None),
        # the doubt is about a title that is not planned
        ((1, 3), (INTRO, METHODS, "Discussion", RESULTS, "Discussion", "Discussion"), None),
        ((0, 1), (INTRO, METHODS, "Discussion", RESULTS, "Discussion", "Discussion"), (0, 1)),
    ],
)
def test_a_title_printed_twice_is_certain_only_when_every_one_lines_up(
    planned: tuple[int, ...], new: tuple[str, ...], now: tuple[int, ...] | None
) -> None:
    assert chapters_now(planned, TWICE, new) == now


# ---- what the records of a book say of its chapters ---------------------------------------------


def document(*titles: str) -> Document:
    """A paper whose chapters have these titles, one heading each."""
    sections = tuple(Section(title, 1, n, n + 1) for n, title in enumerate(titles))
    return document_with([("heading", title) for title in titles], sections)


def record(*made: int, titles: tuple[str, ...] = BOOK, planned: tuple[int, ...]) -> ChapterRecord:
    """The chapter record of a run asked for `planned` that made the chapters `made`."""
    one = chapter_record().chapters[0]
    chapters = tuple(replace(one, index=n, title=titles[n]) for n in made)
    return replace(chapter_record(), planned=planned, chapters=chapters)


def finished(work: Path, *titles: str, left_out: tuple[int, ...] = (), **change: Any) -> None:
    """`audio.json` as every version since 1.0 lists the document's chapters, in the order
    read: those left out come last."""
    rows = [
        {"index": n, "title": title, "selected": n not in left_out, "chunks": 1, "seconds": 1.0}
        for n, title in enumerate(titles)
    ]
    rows.sort(key=lambda row: not row["selected"])
    (work / "audio.json").write_text(json.dumps({"chapters": rows, **change}), encoding="utf-8")


def growing(work: Path, *titles: str) -> None:
    """`document.json` of a run that has not finished."""
    (work / "document.json").write_text(json.dumps(to_data(document(*titles))), encoding="utf-8")


def test_a_finished_books_record_lists_every_chapter(tmp_path: Path) -> None:
    finished(tmp_path, *BOOK, left_out=(1,))
    assert made_chapters(tmp_path, record(0, 2, 3, planned=(0, 2, 3))) == MadeChapters(
        BOOK, (0, 2, 3)
    )
    assert made_chapters(tmp_path, None) == MadeChapters(BOOK, (0, 2, 3))


def test_an_unfinished_books_document_lists_every_chapter(tmp_path: Path) -> None:
    growing(tmp_path, *BOOK)
    found = made_chapters(tmp_path, record(0, planned=(0, 2)))
    assert found is not None
    assert found.titles == BOOK


@pytest.mark.parametrize(
    "chapters",
    [
        None,
        {},
        [],
        ["Introduction"],
        [{"index": 1, "title": INTRO, "selected": True}],
        [{"index": 0, "title": 3, "selected": True}],
        [{"index": 0, "title": INTRO, "selected": 1}],
        [{"index": "0", "title": INTRO, "selected": True}],
    ],
)
def test_a_list_that_cannot_be_read_says_nothing(tmp_path: Path, chapters: Any) -> None:
    finished(tmp_path, chapters=chapters)
    assert made_chapters(tmp_path, None) is None


def test_a_list_that_names_a_made_chapter_otherwise_is_not_this_books(tmp_path: Path) -> None:
    finished(tmp_path, INTRO, RESULTS, METHODS, END)
    assert made_chapters(tmp_path, record(0, 1, planned=(0, 1))) is None
    growing(tmp_path, *BOOK)
    found = made_chapters(tmp_path, record(0, 1, planned=(0, 1)))
    assert found is not None
    assert found.titles == BOOK


# ---- what the job makes -------------------------------------------------------------------------


def test_the_planned_chapters_are_made_where_they_are_now(tmp_path: Path) -> None:
    finished(tmp_path, *BOOK, left_out=(0, 1))
    now = document("Abstract", *BOOK)
    planned = record(2, 3, planned=(3, 2))
    assert chapters_to_make(tmp_path, planned, (3, 2), now) == (4, 3)
    # a number the document never had was left out then too (#810)
    assert chapters_to_make(tmp_path, None, (3, 9, 2), now) == (4, 3)


def test_the_default_choice_is_the_chapters_it_was_then(tmp_path: Path) -> None:
    """A book made before 1.5.0 has no list of its planned chapters: `audio.json` says which
    were read. While the default is still those, the choice stays the default."""
    finished(tmp_path, *BOOK, "References", left_out=(4,))
    assert chapters_to_make(tmp_path, None, None, document(*BOOK, "References")) is None
    finished(tmp_path, *BOOK, left_out=(2, 3))
    with pytest.raises(ChaptersDifferError):
        chapters_to_make(tmp_path, None, None, document(INTRO, "More", METHODS, RESULTS, END))
    now = document(*BOOK[:3], "More", END)
    assert chapters_to_make(tmp_path, None, None, now) == (0, 1)


def test_every_chapter_stays_every_chapter(tmp_path: Path) -> None:
    finished(tmp_path, *BOOK)
    now = document(INTRO, END)
    assert chapters_to_make(tmp_path, None, EVERY_CHAPTER, now) is EVERY_CHAPTER


def test_chapters_that_differ_stop_the_job(tmp_path: Path) -> None:
    finished(tmp_path, *BOOK)
    with pytest.raises(ChaptersDifferError, match="make the audiobook anew from Prepare"):
        chapters_to_make(tmp_path, None, (0, 1, 2, 3), document(INTRO, METHODS, END))


@pytest.mark.parametrize("made", [(), (0,), (0, 2)])
def test_without_a_list_a_book_is_judged_by_its_indices(
    tmp_path: Path, made: tuple[int, ...]
) -> None:
    """Nothing says what stood beside its chapters: they are made where they were, unless one
    of them is no longer there or a made one has another title."""
    planned = record(*made, planned=(0, 2))
    assert chapters_to_make(tmp_path, planned, (0, 2), document(*BOOK)) == (0, 2)
    with pytest.raises(ChaptersDifferError):
        chapters_to_make(tmp_path, planned, (0, 2), document(INTRO, METHODS))
    if made:
        with pytest.raises(ChaptersDifferError):
            chapters_to_make(tmp_path, planned, (0, 2), document("Abstract", *BOOK))
    assert chapters_to_make(tmp_path, None, None, document(*BOOK)) is None
