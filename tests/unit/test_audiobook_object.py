"""The audiobook of a document, now (#1534, #1532): the judgement over plain values, the
observation on disk, and the per-request object.

The four answers the object gives in every situation a person meets are pinned in
`test_audiobook_four_answers.py`; here are the six states and their invariant, what is
read and how often, and what is remembered.
"""

from __future__ import annotations

import os
import pathlib
import sys
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest
from audiobook_builder import (
    TITLES,
    Bench,
    break_record,
    command_line,
    end_job,
    finished,
    growing,
    real_job,
    remove_every_file,
    remove_one_mp3,
)
from web_helpers import offline as offline

import sci2audio.app.audiobook as app_module
import sci2audio.web.audiobook as module
from sci2audio import __version__
from sci2audio.app.audiobook import (
    PLAYS,
    AudiobookState,
    AudioRecord,
    AudioSeen,
    Bounds,
    Cause,
    Disk,
    FolderSeen,
    Heard,
    Listed,
    Lost,
    Made,
    MadeBy,
    Position,
    Seen,
    SeenFile,
    book_key,
    folder_seen,
    judge,
    legacy_book_key,
    made_by,
)
from sci2audio.app.playable import ChapterRecord, PlayableChapter, RecordedFile, read_record
from sci2audio.core import PageStart, Span
from sci2audio.output import ChapterTimes, ChunkTimes, ReadAlong
from sci2audio.web.audiobook import Audiobooks, audiobook_of, stamp_of
from sci2audio.web.player import kept_position, load_document, write_position

pytestmark = pytest.mark.usefixtures("offline")

State = AudiobookState


# ---- the judgement over plain values -------------------------------------------------------

FOLDER = Path(__file__).resolve().parent / "nowhere"  # absolute on every system, never read
MP3S = ("1.mp3", "2.mp3", "3.mp3")
READALONG = "paper.readalong.json"
MADE = Made("af_heart", frozenset(), frozenset(), "1.0")


def readalong(mp3s: tuple[str, ...] = MP3S, duration: float | None = None) -> ReadAlong:
    """A read-along file of one two-second chapter per MP3."""
    chapters = tuple(
        ChapterTimes(f"C{n}", mp3, 2.0 * n, 2.0 * n + 2, n) for n, mp3 in enumerate(mp3s)
    )
    chunks = tuple(ChunkTimes(n, 2.0 * n, 2.0 * n + 1, Span(n, 0, 1)) for n in range(len(mp3s)))
    return ReadAlong(
        24000, 2.0 * len(mp3s) if duration is None else duration, None, chapters, chunks
    )


RECORD = AudioRecord("af_heart", frozenset(), 6.0, 3, None, MP3S, READALONG)
FINISHED = AudioSeen(True, RECORD, None, "doc")


def chapter_file(n: int) -> RecordedFile:
    return RecordedFile(MP3S[n], 100 + n, f"{n:064x}")


def chapter_record(made: int = 3, *, complete: bool = True) -> ChapterRecord:
    """The record of a job that made the first `made` of three chapters."""
    chapters = tuple(
        PlayableChapter(n, f"C{n}", n + 1, f"fp{n}", (chapter_file(n),)) for n in range(made)
    )
    book = (RecordedFile(READALONG, 50 + made, "f" * 64),)
    return ChapterRecord(complete, "settings", (0, 1, 2), chapters, book)


def files(made: int = 3, *, gone: tuple[int, ...] = (), data: ReadAlong | None = None) -> Any:
    """The folder holding what a job that made `made` chapters wrote, less the MP3s `gone`."""
    found = {
        (FOLDER, MP3S[n]): SeenFile(100 + n, f"{n:064x}") for n in range(made) if n not in gone
    }
    found[(FOLDER, READALONG)] = SeenFile(50 + made, "f" * 64, data or readalong(MP3S[:made]))
    return found


def _without(found: dict[tuple[Path, str], SeenFile], *names: str) -> dict[Any, SeenFile]:
    return {place: seen for place, seen in found.items() if place[1] not in names}


GROWN = Seen(
    chapters=chapter_record(1, complete=False), made=MADE, folders=(FOLDER,), files=files(1)
)
WHOLE = Seen(FINISHED, chapter_record(), folders=(FOLDER,), files=files())


@dataclass(frozen=True)
class Row:
    """A situation as values and what it is judged to be: the state, the cause, and today's
    four answers (record file, library length, plays or the problem, chapter states)."""

    seen: Seen
    state: State
    cause: Cause | None
    told: tuple[bool, float | None, str, tuple[str, ...] | None]
    running: bool = False
    passed: frozenset[int] = frozenset()  # the chapters the running job reports made so far


GEN, NOT, COMING = "generated", "not-generated", "generating"
NONE = Cause("listen.no_audiobook")
BROKEN = AudioSeen(True, None, "listen.broken")
UNFINISHED_1, UNFINISHED_2 = chapter_record(1, complete=False), chapter_record(2, complete=False)
ROWS = {
    "nothing at all": Row(Seen(), State.NONE, NONE, (False, None, NONE.key, None)),
    "growing, its job stopped": Row(
        GROWN, State.GROWING, None, (False, 2.0, "plays", (GEN, NOT, NOT))
    ),
    "growing, its job running": Row(
        GROWN, State.GROWING, None, (False, 2.0, "plays", (GEN, COMING, COMING)), running=True
    ),
    # a made chapter's MP3 deleted while the job speaks the third: the job made it in this
    # run and does not make it again, so it is not generated; the other is vouched for
    "growing, a made chapter's MP3 gone": Row(
        Seen(chapters=UNFINISHED_2, made=MADE, folders=(FOLDER,), files=files(2, gone=(0,))),
        State.NONE,
        NONE,
        (False, None, NONE.key, (NOT, GEN, COMING)),
        running=True,
        passed=frozenset({0, 1}),
    ),
    # the same record read by a job that has made nothing yet (a resumed run, before its first
    # chapter): it makes the chapter whose file is gone, so that one is being generated
    "a chapter's MP3 gone before the running job reached it": Row(
        Seen(chapters=UNFINISHED_2, made=MADE, folders=(FOLDER,), files=files(2, gone=(0,))),
        State.NONE,
        NONE,
        (False, None, NONE.key, (COMING, GEN, COMING)),
        running=True,
    ),
    # #1530: a conversion stopped part-way leaves no note of what the book is made with
    "an unfinished run without the web's note": Row(
        Seen(chapters=UNFINISHED_1, folders=(FOLDER,), files=files(1)),
        State.NONE,
        NONE,
        (False, None, NONE.key, (GEN, NOT, NOT)),
    ),
    "finished and whole": Row(WHOLE, State.WHOLE, None, (True, 6.0, "plays", (GEN, GEN, GEN))),
    # #1296: the chapters still vouched for play, re-timed with no gap
    "finished, one MP3 gone": Row(
        Seen(FINISHED, chapter_record(), folders=(FOLDER,), files=files(gone=(1,))),
        State.PARTIAL,
        None,
        (True, 4.0, "plays", (GEN, NOT, GEN)),
    ),
    "finished, one MP3 gone and the read-along file too": Row(
        Seen(
            FINISHED,
            chapter_record(),
            folders=(FOLDER,),
            files=_without(files(gone=(1,)), READALONG),
        ),
        State.FILES_GONE,
        Cause("listen.missing", str(FOLDER)),
        (True, 6.0, "listen.missing", (GEN, NOT, GEN)),
    ),
    # every chapter is still vouched for, but the read-along file is another one
    "finished, the read-along file another": Row(
        Seen(FINISHED, chapter_record(), None, (FOLDER,), files(data=readalong(duration=9.0))),
        State.FILES_GONE,
        Cause("listen.changed", str(FOLDER)),
        (True, 6.0, "listen.changed", (GEN, GEN, GEN)),
    ),
    "finished, every file gone": Row(
        Seen(FINISHED, chapter_record(), folders=(FOLDER,)),
        State.NOTHING_PLAYS,
        Cause("listen.missing", str(FOLDER)),
        (True, 6.0, "listen.missing", None),
    ),
    "finished, made before the chapter record, no folder to look in": Row(
        Seen(FINISHED, folders=(None,)),
        State.NOTHING_PLAYS,
        Cause("listen.missing", ""),
        (True, 6.0, "listen.missing", None),
    ),
    "a broken record": Row(
        Seen(BROKEN, chapter_record(), folders=(FOLDER,), files=files()),
        State.UNREADABLE,
        Cause("listen.broken"),
        (True, None, "listen.broken", (GEN, GEN, GEN)),
    ),
    "a record of another file": Row(
        Seen(AudioSeen(True, None, "listen.broken", "other"), folders=(FOLDER,), files=files()),
        State.UNREADABLE,
        Cause("listen.broken"),
        (True, None, "listen.broken", None),
    ),
}


@pytest.mark.parametrize("row", ROWS.values(), ids=list(ROWS))
def test_the_judgement_over_values(row: Row) -> None:
    judged = judge(row.seen, row.running, row.passed)
    assert (judged.state, judged.cause) == (row.state, row.cause)
    listed, states = judged.listed, judged.chapter_states
    assert (
        judged.record_file,
        None if listed is None else listed.duration,
        "plays" if judged.cause is None else judged.cause.key,
        None if states is None else tuple(states.of(n) for n in range(3)),
    ) == row.told


@pytest.mark.parametrize("row", ROWS.values(), ids=list(ROWS))
def test_something_plays_exactly_when_the_book_grows_or_is_finished_and_whole(row: Row) -> None:
    judged = judge(row.seen, row.running, row.passed)
    assert (judged.plays is not None) == (judged.state in PLAYS)
    assert (judged.cause is None) == (judged.plays is not None)
    assert (judged.playing is not None) == (judged.state in PLAYS)
    assert judged.state not in PLAYS or judged.folder == FOLDER


@pytest.mark.parametrize("row", ROWS.values(), ids=list(ROWS))
def test_each_state_is_what_its_definition_says(row: Row) -> None:
    """The definitions of the spec (#1532) and of `docs/decisions/2026-12-02-1534*.md`, each
    from what was seen; exactly one holds in every row."""
    judged = judge(row.seen, row.running, row.passed)
    audio, plays, states = row.seen.audio, judged.plays, judged.chapter_states
    finished = audio.record is not None
    definitions = {
        State.NONE: not finished and audio.problem == "listen.no_audiobook" and plays is None,
        State.GROWING: not finished and plays is not None and plays.growing is not None,
        State.WHOLE: finished and plays is not None and plays.kept is None,
        State.PARTIAL: finished and plays is not None and plays.kept is not None,
        State.FILES_GONE: finished and plays is None and states is not None and bool(states.made),
        State.NOTHING_PLAYS: finished and plays is None and states is None,
        State.UNREADABLE: not finished and audio.problem == "listen.broken",
    }
    assert [state for state, holds in definitions.items() if holds] == [judged.state]


UNFINISHED_1_GONE = Seen(
    chapters=UNFINISHED_1, made=MADE, folders=(FOLDER,), files=files(1, gone=(0,))
)
# what is told of every chapter (#1640): the seen, whether a job runs, what it passed
TOLD: dict[str, tuple[Seen, bool, frozenset[int], tuple[str, ...] | None]] = {
    "neither a record nor a job": (Seen(), False, frozenset(), None),
    # the job has written no chapter record yet, so nothing says what it will make
    "a job and no record yet": (Seen(), True, frozenset(), (NOT, NOT, NOT)),
    "the only made chapter's MP3 gone, its job stopped": (
        UNFINISHED_1_GONE,
        False,
        frozenset(),
        (NOT, NOT, NOT),
    ),
    # the job made the chapter in this run and does not make it again
    "the only made chapter's MP3 gone while its job speaks the next": (
        UNFINISHED_1_GONE,
        True,
        frozenset({0}),
        (NOT, COMING, COMING),
    ),
    "the only made chapter's MP3 gone before the running job reached it": (
        UNFINISHED_1_GONE,
        True,
        frozenset(),
        (COMING, COMING, COMING),
    ),
    "finished, every file gone": (
        Seen(FINISHED, chapter_record(), folders=(FOLDER,)),
        False,
        frozenset(),
        (NOT, NOT, NOT),
    ),
    "finished, every file gone, made before the chapter record": (
        Seen(FINISHED, folders=(FOLDER,)),
        False,
        frozenset(),
        None,
    ),
}


@pytest.mark.parametrize("case", TOLD.values(), ids=list(TOLD))
def test_every_chapter_is_told_with_a_record_or_a_job_though_none_is_made(
    case: tuple[Seen, bool, frozenset[int], tuple[str, ...] | None],
) -> None:
    """#1640: with no chapter made the chapter states stay None, as the audiobook state,
    the folder and the chapters left are judged by them; what is told of each chapter is
    None only with neither a chapter record nor a running job."""
    seen, running, passed, told = case
    judged = judge(seen, running, passed)
    assert judged.chapter_states is None
    states = judged.chapters_told
    assert (None if states is None else tuple(states.of(n) for n in range(3))) == told


@pytest.mark.parametrize("row", ROWS.values(), ids=list(ROWS))
def test_with_a_chapter_made_what_is_told_is_the_chapter_states(row: Row) -> None:
    judged = judge(row.seen, row.running, row.passed)
    if judged.chapter_states is not None:
        assert judged.chapters_told is judged.chapter_states


def test_the_table_has_every_state() -> None:
    assert {row.state for row in ROWS.values()} == set(State)


def test_a_growing_book_is_listed_with_its_chapters_and_kept_under_its_key() -> None:
    judged = judge(GROWN)
    assert judged.listed is not None
    assert judged.listed.chapters == (1, 3)
    record = chapter_record(1, complete=False)
    assert judged.stamps == judged.listed.stamps
    # the key holds the version the web's note names (#2348); today's key comes next
    assert judged.stamps[1:] == (book_key(record), legacy_book_key(record))


def _stamps_made_by(version: str, *, gone: tuple[int, ...] = ()) -> tuple[str, ...]:
    """The stamps of the finished book of three chapters whose `audio.json` names `version`
    as the one that made it ("": names none), with the MP3s `gone`; the library's are the
    same."""
    judged = judge(_gone(*gone, record=replace(RECORD, made_with=version)))
    assert judged.plays is not None
    assert judged.listed is not None
    assert judged.listed.stamps == judged.stamps
    return judged.stamps


def test_two_books_with_the_same_settings_made_by_two_versions_have_two_stamps() -> None:
    """#2348: the book's key holds the version that made it, so a book made again by
    another version is another audiobook to a position or a capture; today's key and the
    key before #726 come after it as legacy stamps (#2344 decision 8)."""
    record = chapter_record()
    legacy = (book_key(record), legacy_book_key(record))
    old, new = _stamps_made_by("1.4.0"), _stamps_made_by(__version__)
    assert old[0] != new[0]
    assert old == (book_key(record, "1.4.0"), *legacy)
    assert new == (book_key(record, __version__), *legacy)
    assert book_key(record, "1.4.0") not in legacy
    # a book some of whose chapters' files are gone keeps the stamps of the whole (#1296)
    assert _stamps_made_by("1.4.0", gone=(1,)) == old


def test_a_book_with_no_recorded_version_keeps_the_settings_only_key() -> None:
    """#2348: an `audio.json` without `"sci2audio"` keeps today's key."""
    record = chapter_record()
    assert _stamps_made_by("") == (book_key(record), legacy_book_key(record))
    assert book_key(record, "") == book_key(record)


def test_a_growing_command_line_book_is_kept_under_the_running_version() -> None:
    """#2348: a command-line run keeps no version (`made_by_run`), and the `audio.json` it
    writes once done names the running one: its growing book is kept under that, so the
    book has one stamp while it grows and once it is done, as on the web (#724)."""
    unversioned = replace(GROWN, made=replace(MADE, version=""))
    grown = chapter_record(1, complete=False)
    assert judge(unversioned).stamps == (
        book_key(grown, __version__),
        book_key(grown),
        legacy_book_key(grown),
    )


def test_a_growing_book_is_kept_under_the_version_its_note_names() -> None:
    """#2348: a growing web book's key holds the version the web's note names, the one its
    `audio.json` will name once it is done (#724)."""
    record = chapter_record(1, complete=False)
    assert judge(GROWN).stamps == (
        book_key(record, MADE.version),
        book_key(record),
        legacy_book_key(record),
    )


def test_a_book_without_a_chapter_record_is_kept_under_its_files_hash() -> None:
    judged = judge(Seen(FINISHED, folders=(FOLDER,), files=files()))
    assert judged.state is State.WHOLE
    assert judged.stamps == ("f" * 16,)
    assert judged.left is None


def test_only_the_read_along_file_gone_is_told_apart() -> None:
    """The pages name the read-along file only while it alone is gone: every other file the
    record names is there and every chapter the chapter record made is still vouched for."""
    alone = _without(files(), READALONG)
    assert judge(Seen(FINISHED, chapter_record(), folders=(FOLDER,), files=alone)).readalong_gone
    assert judge(Seen(FINISHED, folders=(FOLDER,), files=alone)).readalong_gone
    others = {
        "whole": files(),
        "one MP3 gone": files(gone=(1,)),
        "one MP3 gone too": _without(files(gone=(1,)), READALONG),
        "every file gone": {},
    }
    for name, found in others.items():
        judged = judge(Seen(FINISHED, chapter_record(), folders=(FOLDER,), files=found))
        assert not judged.readalong_gone, name
    changed = dict(alone)
    changed[(FOLDER, MP3S[2])] = SeenFile(102, "e" * 64)  # there, but not the file made
    assert not judge(
        Seen(FINISHED, chapter_record(), folders=(FOLDER,), files=changed)
    ).readalong_gone
    assert not judge(Seen(folders=(FOLDER,), files=alone)).readalong_gone  # no audiobook


def test_the_chapters_left_of_a_finished_book_that_plays_nothing() -> None:
    """#1296 changed the book of this test: one with a chapter's MP3 gone plays the rest
    now, so the book that plays nothing has its read-along file gone too."""
    found = _without(files(gone=(1,)), READALONG)
    gone = judge(Seen(FINISHED, chapter_record(), folders=(FOLDER,), files=found))
    assert (gone.playing, gone.left) == (None, (2, 3))
    assert judge(WHOLE).left is None


# ---- a finished book with a chapter's files gone plays the rest (#1296) -------------------


def _gone(
    *gone: int, record: AudioRecord = RECORD, found: dict[str, SeenFile] | None = None
) -> Seen:
    """The finished book of three chapters with the MP3s `gone`, and the files `found`
    (by name) in their place."""
    seen = files(gone=gone)
    seen.update({(FOLDER, name): file for name, file in (found or {}).items()})
    return Seen(
        AudioSeen(True, record, None, "doc"), chapter_record(), folders=(FOLDER,), files=seen
    )


def _times(data: ReadAlong) -> tuple[list[tuple[Any, ...]], list[tuple[Any, ...]]]:
    return (
        [(c.title, c.mp3, c.start, c.end, c.first_chunk) for c in data.chapters],
        [(c.chapter, c.start, c.end, c.span.block) for c in data.chunks],
    )


def test_a_finished_book_with_a_middle_chapter_gone_plays_the_others_with_no_gap() -> None:
    judged = judge(_gone(1))
    current = judged.plays
    assert current is not None
    assert judged.state is State.PARTIAL
    assert current.kept == (0, 2)
    data = current.located.readalong
    assert _times(data) == (
        [("C0", "1.mp3", 0.0, 2.0, 0), ("C2", "3.mp3", 2.0, 4.0, 1)],
        [(0, 0.0, 1.0, 0), (1, 2.0, 3.0, 2)],
    )
    assert (data.duration, data.m4b) == (4.0, None)
    assert (judged.index_at(1), judged.place(2)) == (2, 1)
    assert (judged.index_at(0), judged.place(0), judged.place(1), judged.index_at(2)) == (
        0,
        0,
        None,
        None,
    )
    assert (current.record.mp3s, current.record.duration, current.record.chunks) == (
        ("1.mp3", "3.mp3"),
        4.0,
        2,
    )
    assert current.record.names == {"1.mp3", "3.mp3", READALONG}  # what may be served
    record = chapter_record()
    assert judged.stamps == (book_key(record), legacy_book_key(record))  # the book's key
    assert judged.folder == FOLDER
    assert judged.listed == Listed(4.0, judged.stamps, Bounds.of(data), (2, 3))
    assert judged.left is None


def test_the_kept_chapters_are_re_timed_inside_and_keep_their_spans_and_pages() -> None:
    """Chapters of different lengths with chunks inside them: each kept chapter moves
    earlier by the length of the gone ones before it; the pages stay as they are."""
    chapters = (
        ChapterTimes("A", "1.mp3", 0.0, 1.5, 0),
        ChapterTimes("B", "2.mp3", 1.5, 3.75, 2),
        ChapterTimes("C", "3.mp3", 3.75, 6.0, 3),
    )
    chunks = (
        ChunkTimes(0, 0.0, 0.5, Span(0, 0, 4)),
        ChunkTimes(0, 0.5, 1.4, Span(0, 5, 9), joins=True),
        ChunkTimes(1, 1.5, 3.5, Span(1, 0, 3)),
        ChunkTimes(2, 3.85, 4.6, Span(2, 0, 7)),
        ChunkTimes(2, 4.6, 5.95, Span(3, 2, 8)),
    )
    pages = (PageStart("2", 1, 0), PageStart("3", 2, 0))
    data = ReadAlong(24000, 6.0, None, chapters, chunks, pages)
    record = replace(RECORD, chunks=5)
    found = SeenFile(53, "f" * 64, data)
    judged = judge(_gone(1, record=record, found={READALONG: found}))
    assert judged.plays is not None
    kept = judged.plays.located.readalong
    assert [(c.title, c.start, c.end, c.first_chunk) for c in kept.chapters] == [
        ("A", 0.0, 1.5, 0),
        ("C", 1.5, 3.75, 2),
    ]
    assert list(kept.chunks) == [
        chunks[0],
        chunks[1],
        ChunkTimes(1, 1.6, 2.35, Span(2, 0, 7)),
        ChunkTimes(1, 2.35, 3.7, Span(3, 2, 8)),
    ]
    assert (kept.duration, kept.pages) == (3.75, pages)


def test_a_finished_book_with_its_first_chapter_gone_starts_at_the_second() -> None:
    judged = judge(_gone(0))
    assert judged.plays is not None
    assert _times(judged.plays.located.readalong) == (
        [("C1", "2.mp3", 0.0, 2.0, 0), ("C2", "3.mp3", 2.0, 4.0, 1)],
        [(0, 0.0, 1.0, 1), (1, 2.0, 3.0, 2)],
    )
    assert (judged.index_at(0), judged.place(1), judged.place(0)) == (1, 0, None)


def test_a_finished_book_with_two_of_three_chapters_gone_plays_the_one_left() -> None:
    judged = judge(_gone(0, 2))
    assert judged.plays is not None
    assert _times(judged.plays.located.readalong) == (
        [("C1", "2.mp3", 0.0, 2.0, 0)],
        [(0, 0.0, 1.0, 1)],
    )
    assert judged.listed is not None
    assert judged.listed.chapters == (1, 3)


def test_an_mp3_there_but_changed_counts_as_gone_beside_one_gone() -> None:
    judged = judge(_gone(1, found={MP3S[2]: SeenFile(102, "e" * 64)}))
    assert judged.plays is not None
    assert judged.plays.kept == (0,)
    assert judged.plays.record.mp3s == ("1.mp3",)
    assert judged.chapter_states is not None
    assert [judged.chapter_states.of(n) for n in range(3)] == [GEN, NOT, NOT]


M4B_RECORD = replace(RECORD, m4b="paper.m4b")


def _m4b_only() -> Seen:
    """A finished M4B-only book whose chapter record vouches for chapter files that are
    not in its read-along file, and whose M4B is gone."""
    chapters = tuple(
        ChapterTimes(c.title, None, c.start, c.end, c.first_chunk) for c in readalong().chapters
    )
    data = replace(readalong(), chapters=chapters, m4b="paper.m4b")
    record = replace(RECORD, m4b="paper.m4b", mp3s=())
    return _gone(1, record=record, found={READALONG: SeenFile(53, "f" * 64, data)})


NOTHING_PLAYS_YET = {
    "every chapter gone": (_gone(0, 1, 2), State.NOTHING_PLAYS, "listen.missing"),
    "the read-along file gone too": (
        replace(_gone(1), files=_without(files(gone=(1,)), READALONG)),
        State.FILES_GONE,
        "listen.missing",
    ),
    "the read-along file another": (
        _gone(1, found={READALONG: SeenFile(53, "f" * 64, readalong(duration=9.0))}),
        State.FILES_GONE,
        "listen.changed",
    ),
    # it agrees with audio.json, but the chapter record does not vouch for it
    "the read-along file not the one the chapter record names": (
        _gone(1, found={READALONG: SeenFile(53, "d" * 64, readalong())}),
        State.FILES_GONE,
        "listen.missing",
    ),
    "no chapter record (made before #723)": (
        replace(_gone(1), chapters=None),
        State.NOTHING_PLAYS,
        "listen.missing",
    ),
    "the chapter record of a run not finished": (
        replace(_gone(1), chapters=chapter_record(complete=False)),
        State.FILES_GONE,
        "listen.missing",
    ),
    "an M4B-only book": (_m4b_only(), State.FILES_GONE, "listen.missing"),
    # every chapter is vouched for, so nothing is gone but the M4B: nothing to play in part
    "only the M4B of a book with both gone": (
        _gone(
            record=M4B_RECORD,
            found={READALONG: SeenFile(53, "f" * 64, replace(readalong(), m4b="paper.m4b"))},
        ),
        State.FILES_GONE,
        "listen.missing",
    ),
}


@pytest.mark.parametrize("case", NOTHING_PLAYS_YET.values(), ids=list(NOTHING_PLAYS_YET))
def test_a_finished_book_with_files_gone_plays_nothing_in_every_other_case(
    case: tuple[Seen, State, str],
) -> None:
    seen, state, key = case
    judged = judge(seen)
    assert (judged.plays, judged.state, judged.cause) == (None, state, Cause(key, str(FOLDER)))


def test_a_book_with_both_an_m4b_and_mp3s_plays_the_mp3s_left_without_the_m4b() -> None:
    """Decided under #1296: such a book is in MP3 mode too, as its read-along file names an
    MP3 for every chapter; the M4B holds the gone chapter, so it is not played."""
    data = replace(readalong(), m4b="paper.m4b")
    found = {READALONG: SeenFile(53, "f" * 64, data), "paper.m4b": SeenFile(900, "9" * 64)}
    judged = judge(_gone(1, record=M4B_RECORD, found=found))
    assert judged.plays is not None
    assert judged.plays.located.readalong.m4b is None
    assert judged.plays.record.names == {"1.mp3", "3.mp3", READALONG}


# ---- the folder it was made in, not found or not readable (#1638) --------------------------

GONE_FINISHED = Seen(FINISHED, chapter_record(), folders=(FOLDER,), made_in=FOLDER)
GONE_GROWING = Seen(chapters=UNFINISHED_1, made=MADE, folders=(FOLDER,), made_in=FOLDER)


def _looked(seen: Seen, found: FolderSeen, **changes: Any) -> Seen:
    return replace(seen, found={FOLDER: found}, **changes)


@pytest.mark.parametrize("seen", [GONE_FINISHED, GONE_GROWING], ids=["finished", "growing"])
def test_not_found_and_cant_be_read_are_told_apart_in_the_judgement(seen: Seen) -> None:
    """A finished book and the book an unfinished run left alike: the folder it was made
    in is lost while nothing plays and that folder is not found or can't be read; with the
    folder there, its files were deleted and no folder is lost."""
    assert judge(_looked(seen, FolderSeen.NOT_FOUND)).lost == Lost(FOLDER)
    assert judge(_looked(seen, FolderSeen.UNREADABLE)).lost == Lost(FOLDER, unreadable=True)
    assert judge(_looked(seen, FolderSeen.THERE)).lost is None
    assert judge(seen).lost is None


@pytest.mark.parametrize("found", [FolderSeen.NOT_FOUND, FolderSeen.UNREADABLE])
def test_no_folder_is_lost_while_the_book_is_not_expected_in_it(found: FolderSeen) -> None:
    others = {
        "its job runs: it is being made again": (GONE_FINISHED, True),
        "where it was made is not known": (replace(GONE_FINISHED, made_in=None), False),
        "it plays from another folder": (replace(WHOLE, made_in=FOLDER / "first"), False),
        "no audiobook was ever made": (Seen(folders=(FOLDER,), made_in=FOLDER), False),
        "the record can't be read": (replace(GONE_FINISHED, audio=BROKEN), False),
        "an unfinished run with no note of what it makes the book with": (
            replace(GONE_GROWING, made=None),
            False,
        ),
        "another audiobook's read-along file stands there": (
            replace(GONE_FINISHED, files=files(data=readalong(duration=9.0))),
            False,
        ),
        "some chapters are still made": (replace(GONE_FINISHED, files=files(gone=(1,))), False),
    }
    for name, (seen, running) in others.items():
        looked = replace(seen, found={FOLDER: found, FOLDER / "first": found})
        assert judge(looked, running).lost is None, name


def test_a_look_at_a_folder_says_there_or_not_found(tmp_path: Path) -> None:
    """Gone, a file in its place and a name that is not text (a lone surrogate, which no
    file system takes) are all a folder not found."""
    (tmp_path / "file").write_text("x", encoding="utf-8")
    assert folder_seen(tmp_path) is FolderSeen.THERE
    assert folder_seen(tmp_path / "gone") is FolderSeen.NOT_FOUND
    assert folder_seen(tmp_path / "file") is FolderSeen.NOT_FOUND
    assert folder_seen(tmp_path / "file" / "under") is FolderSeen.NOT_FOUND
    assert folder_seen(tmp_path / "not\ud800text") is FolderSeen.NOT_FOUND
    assert folder_seen(tmp_path / "nul\x00") is FolderSeen.NOT_FOUND


@pytest.mark.skipif(
    sys.platform == "win32" or os.geteuid() == 0, reason="POSIX permissions, not as root"
)
@pytest.mark.parametrize("mode", [0o000, 0o300, 0o400], ids=["closed", "no listing", "no entry"])
def test_a_look_at_a_folder_the_system_refuses_says_it_cant_be_read(
    tmp_path: Path, mode: int
) -> None:
    """The folder itself, or one above it: neither is called not found."""
    folder = tmp_path / "out" / "paper"
    folder.mkdir(parents=True)
    for closed, asked in ((folder, folder), (folder.parent, folder)):
        closed.chmod(mode)
        try:
            # a folder that may be entered but not listed still gives what is under it
            expected = FolderSeen.THERE if (mode, closed) == (0o300, folder.parent) else None
            assert folder_seen(asked) is (expected or FolderSeen.UNREADABLE)
        finally:
            closed.chmod(0o700)


def test_one_request_looks_at_a_folder_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    looks: list[Path] = []

    def seen(folder: Path) -> FolderSeen:
        looks.append(folder)
        return FolderSeen.NOT_FOUND

    monkeypatch.setattr(app_module, "folder_seen", seen)
    disk = Disk()
    assert disk.folder(tmp_path) is disk.folder(tmp_path) is FolderSeen.NOT_FOUND
    assert looks == [tmp_path]


# ---- the observation on disk, with books a job made ----------------------------------------


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(tmp_path)


@pytest.fixture
def key(bench: Bench) -> str:
    return bench.open()


def _ask_everything(book: Any) -> None:
    for name in (
        "state",
        "cause",
        "plays",
        "stamps",
        "folder",
        "record_file",
        "listed",
        "chapter_states",
        "playing",
        "left",
        "recorded_folder",
        "laid_out",
        "laid_out_digest",
    ):
        getattr(book, name)


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> Counter[Path]:
    """Every file opened while the test runs, counted by path."""
    counted: Counter[Path] = Counter()
    original = pathlib.Path.open

    def counting(self: Path, *args: Any, **kwargs: Any) -> Any:
        counted[self] += 1
        return original(self, *args, **kwargs)

    monkeypatch.setattr(pathlib.Path, "open", counting)
    return counted


SITUATIONS: dict[str, Callable[[Bench, str], object]] = {
    "finished": finished,
    "one MP3 deleted": lambda bench, key: remove_one_mp3(finished(bench, key)),
    "every file deleted": lambda bench, key: remove_every_file(finished(bench, key)),
    "a broken record": lambda bench, key: break_record(finished(bench, key)),
    "growing": lambda bench, key: growing(bench, key, 1),
}


@pytest.mark.parametrize("make", SITUATIONS.values(), ids=list(SITUATIONS))
def test_a_request_reads_each_record_and_each_file_once(
    bench: Bench, key: str, make: Callable[[Bench, str], object], opened: Counter[Path]
) -> None:
    make(bench, key)
    opened.clear()
    lookup = Audiobooks(bench.state)
    for _ in range(2):
        _ask_everything(lookup(key))
    _ = lookup.settings
    work = bench.document(key).folder
    records = ("audio.json", "chapters.json", "audiobook.json", "project.json", "document.json")
    assert {name: opened[work / name] for name in records} == dict.fromkeys(records, 1)
    assert opened[bench.config.config_file] <= 1
    assert max(opened.values()) == 1, opened


# What the library shows of each situation, as the pages worked it out before they asked the
# object: its length while something plays, how far it was heard, whether it offers to
# continue, the chapters ready and planned, and the chapters left of a finished book that
# plays nothing (#1260, #1304). A length is the read-along file's, counted from the fake
# voice's samples and rounded to 1 ms (`output.readalong`): the same on every system.
FINISHED_LENGTH = 9.966
GROWN_LENGTH = 3.322  # the first of three chapters
PARTIAL_LENGTH = 6.644  # two of three chapters, the second one's MP3 deleted (#1296)
PLAYING = {
    "finished": (Heard(FINISHED_LENGTH, None), None),
    "one MP3 deleted": (Heard(PARTIAL_LENGTH, None, chapters=(2, 3)), None),
    "every file deleted": (None, None),
    "a broken record": (None, None),
    "growing": (Heard(GROWN_LENGTH, None, chapters=(1, 3)), None),
}


@pytest.mark.parametrize("situation", sorted(SITUATIONS))
def test_the_combinations_the_pages_use_are_todays(bench: Bench, key: str, situation: str) -> None:
    SITUATIONS[situation](bench, key)
    book = Audiobooks(bench.state)(key)
    assert book is not None
    shown = None if book.playing is None else book.playing.heard(None)
    assert (shown, book.left) == PLAYING[situation]


KEPT = {  # the library's row with a position kept 1.5 s in
    "finished": Heard(FINISHED_LENGTH, 1.5),
    "growing": Heard(GROWN_LENGTH, 1.5, chapters=(1, 3)),
}


@pytest.mark.parametrize("situation", sorted(KEPT))
def test_the_library_length_with_a_kept_position_is_todays(
    bench: Bench, key: str, situation: str
) -> None:
    SITUATIONS[situation](bench, key)
    book = Audiobooks(bench.state)(key)
    assert book is not None
    assert book.listed is not None
    write_position(book.work, book.document, book.listed.stamps[0], Position(0, 1.5))
    kept = kept_position(book.work, book.document, book.listed.stamps)
    assert book.listed.heard(kept) == KEPT[situation]


def test_the_stamps_are_the_books_key_then_its_earlier_key(bench: Bench, key: str) -> None:
    finished(bench, key)
    book = Audiobooks(bench.state)(key)
    assert book is not None
    record = read_record(book.work)
    assert record is not None
    # the chapter record vouches for the read-along file, so the stamp is the book's key,
    # which holds the version that made it (#2348), then its keys before #2348 and #726
    assert book.stamps == (
        book_key(record, __version__),
        book_key(record),
        legacy_book_key(record),
    )
    assert stamp_of(book) == book_key(record, __version__)


def test_the_laid_out_document_is_the_one_the_job_read(bench: Bench, key: str) -> None:
    finished(bench, key)
    book = Audiobooks(bench.state)(key)
    assert book is not None
    assert book.laid_out == load_document(book.work)
    assert book.laid_out_digest is not None


def test_a_broken_file_is_a_value(bench: Bench, key: str) -> None:
    built = finished(bench, key)
    (built.work / "audio.json").write_bytes(b"\xff{")  # the old reader raises here
    (built.work / "document.json").write_text("{", encoding="utf-8")
    book = Audiobooks(bench.state)(key)
    assert book is not None
    _ask_everything(book)
    assert (book.state, book.cause) == (State.UNREADABLE, Cause("listen.broken"))
    assert book.laid_out is None


def test_a_read_along_file_that_is_not_one_is_a_value(bench: Bench, key: str) -> None:
    built = finished(bench, key)
    next(built.folder.glob("*.readalong.json")).write_text("{", encoding="utf-8")
    book = Audiobooks(bench.state)(key)
    assert book is not None
    _ask_everything(book)
    assert book.cause == Cause("listen.changed", str(built.folder))


def test_a_working_folder_is_read_by_name_and_never_refused(tmp_path: Path) -> None:
    """The records are read by name, as the old readers read them (#1537): a file in the
    folder's place holds records that can't be read, as the old readers said."""
    not_a_folder = tmp_path / "work"
    not_a_folder.write_text("", encoding="utf-8")
    book = audiobook_of(not_a_folder, "0123456789abcdef", (tmp_path,))
    _ask_everything(book)
    # Windows says of a name under a file that there is no such file, where POSIX says the
    # file is no folder: there the records are missing, as the old readers found them too
    seen = (
        (State.NONE, Cause("listen.no_audiobook"))
        if os.name == "nt"
        else (State.UNREADABLE, Cause("listen.broken"))
    )
    assert (book.state, book.cause, book.record_file) == (*seen, False)
    # a working folder never made holds nothing: `sci2audio listen` before a conversion
    book = audiobook_of(tmp_path / "never", "0123456789abcdef", (tmp_path,))
    assert (book.state, book.cause) == (State.NONE, Cause("listen.no_audiobook"))


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="POSIX permissions, not as root")
@pytest.mark.parametrize(
    ("bits", "state"),
    [(0o311, State.WHOLE), (0o111, State.WHOLE), (0o000, State.UNREADABLE)],
    ids=["0o311", "0o111", "0o000"],
)
def test_a_working_folder_that_cannot_be_listed_is_read_by_name(
    bench: Bench, key: str, bits: int, state: State
) -> None:
    """One that can be entered reads as any other; one that can't be entered holds records
    that can't be read."""
    work = finished(bench, key).work
    found = Audiobooks(bench.state)(key)
    assert found is not None
    work.chmod(bits)
    try:
        book = audiobook_of(work, key, found.folders)
        _ask_everything(book)
        assert book.state is state
    finally:
        work.chmod(0o700)


def test_a_command_line_audiobook_is_looked_for_in_its_one_folder(tmp_path: Path) -> None:
    job, _source, _cli = command_line(tmp_path)
    bench = Bench(tmp_path / "server", outside=(job,))
    book = Audiobooks(bench.state)(job.id)
    assert book is not None
    assert (book.outside, book.folders, book.source) == (True, (job.folder,), job.source)
    assert (book.state, book.folder) == (State.WHOLE, job.folder)
    direct = audiobook_of(job.work, job.document, (job.folder,))
    assert (direct.state, direct.stamps) == (book.state, book.stamps)


# ---- one object for each request -----------------------------------------------------------------


def test_the_same_key_gives_the_same_object_within_a_request(bench: Bench, key: str) -> None:
    lookup = Audiobooks(bench.state)
    assert lookup(key) is lookup(key)
    assert lookup("0" * 16) is None
    assert Audiobooks(bench.state)(key) is not lookup(key)


def test_an_object_is_one_observation(bench: Bench, key: str) -> None:
    """Its records are read when it is made: a job that finishes before any field is asked
    is not half seen (the folders from before it, the record from after)."""
    book = Audiobooks(bench.state)(key)
    assert book is not None
    finished(bench, key)
    assert (book.state, book.record_file, book.cause) == (
        State.NONE,
        False,
        Cause("listen.no_audiobook"),
    )
    after = Audiobooks(bench.state)(key)
    assert after is not None
    assert (after.state, after.record_file) == (State.WHOLE, True)


def test_a_request_after_a_write_sees_it(bench: Bench, key: str) -> None:
    before = Audiobooks(bench.state)(key)
    assert before is not None
    assert before.state is State.NONE
    finished(bench, key)
    after = Audiobooks(bench.state)(key)
    assert after is not None
    assert after.state is State.WHOLE
    assert before.state is State.NONE  # each answer is worked out once


def test_a_running_job_is_read_off_the_board_once_per_request(bench: Bench, key: str) -> None:
    client = bench.client
    job = real_job(bench, key, hold_in=TITLES[1])
    try:
        book = Audiobooks(bench.state)(key)
        assert book is not None
        assert (book.running, book.state) == (True, State.GROWING)
    finally:
        end_job(bench, job, client)


@pytest.mark.parametrize("module", [module, app_module], ids=["web", "app"])
def test_nothing_is_held_at_module_level(module: Any) -> None:
    for name, value in vars(module).items():
        if name.startswith("__"):
            continue
        assert not hasattr(value, "cache_info"), name
        assert not isinstance(value, dict | list | set | bytearray), name


# ---- what is remembered across requests -----------------------------------------------------


def _settle(folder: Path) -> None:
    """Date every file back past the racy window, as a book made a while ago is."""
    then = time.time() - 60
    for path in folder.iterdir():
        os.utime(path, (then, then))


def test_digests_and_read_along_files_are_remembered_by_file_version(
    bench: Bench, key: str, opened: Counter[Path]
) -> None:
    built = finished(bench, key)
    _settle(built.folder)
    mp3s = sorted(built.folder.glob("*.mp3"))
    files = [*mp3s, *built.folder.glob("*.readalong.json")]

    def ask() -> Any:
        book = Audiobooks(bench.state)(key)
        _ask_everything(book)
        return book

    opened.clear()
    first = ask()
    assert all(opened[path] == 1 for path in files), opened
    opened.clear()
    assert ask().chapter_states == first.chapter_states
    assert all(opened[path] == 0 for path in files), opened

    # the command line and job threads take none: they read again
    for _ in range(2):
        _ask_everything(audiobook_of(built.work, built.document, (built.folder,)))
    assert all(opened[path] == 2 for path in files), opened

    # a file written since is another version: it is hashed again, never taken as it was
    mp3s[1].write_bytes(b"\0" * mp3s[1].stat().st_size)
    again = ask()
    assert again.chapter_states is not None
    assert again.chapter_states.of(1) == "not-generated"


# ---- where a chapter is in the book -------------------------------------------------------


PLACES = {  # each chapter's place for -1 to 4, then the chapter at each place
    "finished": ([None, 0, 1, 2, None, None], [None, 0, 1, 2, None, None]),
    "growing": ([None, 0, None, None, None, None], [None, 0, None, None, None, None]),
}


@pytest.mark.parametrize("situation", sorted(PLACES))
def test_the_chapter_places_are_todays(bench: Bench, key: str, situation: str) -> None:
    SITUATIONS[situation](bench, key)
    book = Audiobooks(bench.state)(key)
    assert book is not None
    numbers = range(-1, len(TITLES) + 2)
    places = [book.place(n) for n in numbers], [book.index_at(n) for n in numbers]
    assert places == PLACES[situation]
    assert any(book.place(n) is not None for n in numbers)


def test_without_a_chapter_record_no_chapter_has_a_place() -> None:
    judged = judge(Seen(FINISHED, folders=(FOLDER,), files=files()))
    assert (judged.place(0), judged.index_at(0)) == (None, None)


# ---- a file that is not UTF-8 (#1579) ----------------------------------------------------


def _not_utf8(path: Path) -> None:
    path.write_bytes(b"\xff" + path.read_bytes())


@pytest.mark.parametrize("file", ["audio.json", "read-along"])
def test_a_file_that_is_not_utf8_is_read_as_broken(bench: Bench, key: str, file: str) -> None:
    built = finished(bench, key)
    readalong = next(built.folder.glob("*.readalong.json"))
    _not_utf8(built.work / "audio.json" if file == "audio.json" else readalong)
    book = Audiobooks(bench.state)(key)
    assert book is not None
    _ask_everything(book)  # no field raises
    expected = (
        Cause("listen.broken")
        if file == "audio.json"
        else Cause("listen.changed", str(built.folder))
    )
    assert book.cause == expected


# ---- which version made the book (#2346) ----------------------------------------------------


@pytest.mark.parametrize(
    ("made_with", "running", "expected"),
    [
        ("1.5.0", "1.5.0", MadeBy.SAME),
        ("1.5.0.dev3", "1.5.0.dev3", MadeBy.SAME),  # "same" is the text, as for the marks
        ("", "1.5.0", MadeBy.OLDER),  # the record names none: made before v1.0
        ("1.4.1", "1.5.0", MadeBy.OLDER),
        ("0.9.0", "1.5.0", MadeBy.OLDER),
        ("1.5.0.dev3", "1.5.0", MadeBy.OLDER),  # an equal X.Y.Z with more after it
        ("1.5.0", "1.5.1", MadeBy.OLDER),
        ("1.5.1", "1.5.0", MadeBy.NEWER),
        ("1.10.0", "1.9.0", MadeBy.NEWER),  # by number, not as text
        ("9.0.0", "1.5.0", MadeBy.NEWER),
        ("1.5", "1.5.0", MadeBy.NEWER),  # no X.Y.Z: it can't be placed
        ("unknown", "1.5.0", MadeBy.NEWER),
        ("v1.4.0", "1.5.0", MadeBy.NEWER),
    ],
)
def test_the_version_that_made_a_book_is_the_running_one_an_older_or_a_newer(
    made_with: str, running: str, expected: MadeBy
) -> None:
    assert made_by(made_with, running) is expected


def test_the_version_that_made_a_book_is_compared_with_the_running_one() -> None:
    assert made_by(__version__) is MadeBy.SAME
    assert made_by("") is MadeBy.OLDER
    assert made_by("999.0.0") is MadeBy.NEWER
