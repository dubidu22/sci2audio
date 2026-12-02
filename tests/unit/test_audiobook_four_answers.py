"""Today's four answers to "does this document have an audiobook" (#1533, #1532), on the
situations `test_audiobook_told.py` pins what a person is told in.

The code answers the question four ways today, and they disagree:

- the record file exists: `StoredDocument.has_audio`, `audio.json` is a file;
- the length the library works out: `library.heard`, from the record or the growing book;
- whether it plays: `player.current_audiobook`, or the problem key it raises;
- the chapter states: `player.chapter_states` (through `ServerState.chapter_states`).

This is the one test file that calls those functions, not a page. Each situation is asked
twice (#1534): of those functions, and of the audiobook object's four named fields
(`web.audiobook`), which must give the same values in every situation here. When #1538
removes the functions, their column goes and the object's stays.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from audiobook_builder import (
    TITLES,
    Bench,
    book_text,
    break_record,
    command_line,
    end_job,
    finished,
    growing,
    made_from,
    move_folder,
    real_job,
    remove_every_file,
    remove_one_mp3,
    save_output_folder,
    stop_job,
)
from web_helpers import offline as offline

from sci2audio.web.audiobook import Audiobook, Audiobooks, audiobook_of
from sci2audio.web.library import heard
from sci2audio.web.player import PlayerError, chapter_states, current_audiobook

pytestmark = pytest.mark.usefixtures("offline")


@dataclass(frozen=True)
class Answers:
    """The four answers: whether the record file exists (None where no code asks it, a
    command-line audiobook); the library's length in seconds to 0.1 s (None: no length);
    "plays" (", growing" for a growing book) or the key of the problem the player raises;
    each chapter's state (None: no chapter state at all)."""

    exists: bool | None
    length: float | None
    plays: str
    chapters: tuple[str, ...] | None


def _plays(work: Path, document: str, folders: tuple[Path | None, ...]) -> str:
    try:
        current = current_audiobook(work, document, folders)
    except PlayerError as error:
        return error.key
    return "plays, growing" if current.growing is not None else "plays"


def _length(work: Path, document: str, folders: tuple[Path | None, ...]) -> float | None:
    got = heard(work, document, folders)
    return None if got is None else round(got.duration, 1)


def function_answers(bench: Bench, key: str, chapters: int = len(TITLES)) -> Answers:
    """The four answers for a web document with `chapters` chapters."""
    state = bench.state
    found = state.listening(key)
    states = state.chapter_states(key)
    return Answers(
        bench.document(key).has_audio,
        _length(found.work, found.document, found.folders),
        _plays(found.work, found.document, found.folders),
        None if states is None else tuple(states.of(i) for i in range(chapters)),
    )


def function_outside_answers(job: Any) -> Answers:
    """The answers for a command-line audiobook, found only in its one folder (D-295)."""
    folders = (job.folder,)
    states = chapter_states(job.work, job.document, folders, running=False)
    return Answers(
        None,
        _length(job.work, job.document, folders),
        _plays(job.work, job.document, folders),
        None if states is None else tuple(states.of(i) for i in range(len(TITLES))),
    )


def _told(book: Audiobook, exists: bool | None, chapters: int) -> Answers:
    """The four answers as the object's named fields give them."""
    listed, current, states = book.listed, book.plays, book.chapter_states
    if current is not None:
        plays = "plays, growing" if current.growing is not None else "plays"
    else:
        assert book.cause is not None
        plays = book.cause.key
    return Answers(
        exists,
        None if listed is None else round(listed.duration, 1),
        plays,
        None if states is None else tuple(states.of(i) for i in range(chapters)),
    )


def object_answers(bench: Bench, key: str, chapters: int = len(TITLES)) -> Answers:
    """The four answers from the request's audiobook object of a web document."""
    book = Audiobooks(bench.state)(key)
    assert book is not None
    return _told(book, book.record_file, chapters)


def object_outside_answers(job: Any) -> Answers:
    """A command-line audiobook's answers from the object, asked as the command line asks."""
    return _told(audiobook_of(job.work, job.document, (job.folder,)), None, len(TITLES))


COLUMNS = {
    "functions": (function_answers, function_outside_answers),
    "object": (object_answers, object_outside_answers),
}


@pytest.fixture(params=sorted(COLUMNS))
def column(request: pytest.FixtureRequest) -> str:
    """Which column of the table a test reads: the old functions' or the object's."""
    return str(request.param)


Ask = Callable[..., Answers]
AskOutside = Callable[[Any], Answers]


@pytest.fixture
def answers(column: str) -> Ask:
    return COLUMNS[column][0]


@pytest.fixture
def outside_answers(column: str) -> AskOutside:
    return COLUMNS[column][1]


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(tmp_path)


@pytest.fixture
def key(bench: Bench) -> str:
    return bench.open()


WHOLE = 10.0  # seconds of fake speech in the three chapters
FIRST = 3.3  # in the first chapter alone
MADE = ("generated", "generated", "generated")
GROWN_ONE = ("generated", "not-generated", "not-generated")


def test_no_audiobook(bench: Bench, key: str, answers: Ask) -> None:
    assert answers(bench, key) == Answers(False, None, "listen.no_audiobook", None)


def test_a_finished_audiobook(bench: Bench, key: str, answers: Ask) -> None:
    finished(bench, key)
    assert answers(bench, key) == Answers(True, WHOLE, "plays", MADE)


def test_one_mp3_deleted(bench: Bench, key: str, answers: Ask) -> None:
    remove_one_mp3(finished(bench, key))
    some = ("generated", "not-generated", "generated")
    assert answers(bench, key) == Answers(True, WHOLE, "listen.missing", some)


def test_every_file_deleted(bench: Bench, key: str, answers: Ask) -> None:
    remove_every_file(finished(bench, key))
    assert answers(bench, key) == Answers(True, WHOLE, "listen.missing", None)


def test_a_broken_record(bench: Bench, key: str, answers: Ask) -> None:
    break_record(finished(bench, key))
    assert answers(bench, key) == Answers(True, None, "listen.broken", MADE)


def test_a_record_of_another_version(bench: Bench, key: str, answers: Ask) -> None:
    made_from(bench, key, book_text(extra="One more sentence."))
    assert answers(bench, key) == Answers(True, None, "listen.broken", MADE)


def test_a_record_of_another_document(bench: Bench, key: str, answers: Ask) -> None:
    made_from(bench, key, book_text(("One", "Two")), "other.md")
    two = ("generated", "generated", "not-generated")
    assert answers(bench, key) == Answers(True, None, "listen.broken", two)


@pytest.fixture
def held(bench: Bench, key: str) -> Iterator[str]:
    client = bench.client  # the server the job runs on, though the test restarts
    job = real_job(bench, key, hold_in=TITLES[1])
    try:
        yield job
    finally:
        end_job(bench, job, client)


def test_growing_while_its_job_runs(bench: Bench, key: str, held: str, answers: Ask) -> None:
    coming = ("generated", "generating", "generating")
    assert answers(bench, key) == Answers(False, FIRST, "plays, growing", coming)


def test_growing_once_its_job_is_stopped_and_after_a_restart(
    bench: Bench, key: str, held: str, answers: Ask
) -> None:
    stop_job(bench, held)
    stopped = Answers(False, FIRST, "plays, growing", GROWN_ONE)
    assert answers(bench, key) == stopped
    bench.restart()
    assert answers(bench, key) == stopped


def test_a_growing_book_built(bench: Bench, key: str, answers: Ask) -> None:
    growing(bench, key, 1)
    assert answers(bench, key) == Answers(False, FIRST, "plays, growing", GROWN_ONE)


def test_a_chapter_deleted_while_its_job_runs(bench: Bench, key: str, answers: Ask) -> None:
    job = real_job(bench, key, hold_in=TITLES[2])
    try:
        remove_one_mp3(bench.built(key), 0)
        deleted = ("generating", "generated", "generating")
        assert answers(bench, key) == Answers(False, None, "listen.no_audiobook", deleted)
    finally:
        end_job(bench, job)


def test_only_the_readalong_file_deleted(bench: Bench, answers: Ask) -> None:
    key = bench.open(book_text((*TITLES, "References")))
    book = finished(bench, key)
    next(book.folder.glob("*.readalong.json")).unlink()
    states = (*MADE, "not-generated")
    assert answers(bench, key, 4) == Answers(True, WHOLE, "listen.missing", states)


def test_the_recorded_folder_gone(bench: Bench, key: str, answers: Ask) -> None:
    move_folder(finished(bench, key))
    assert answers(bench, key) == Answers(True, WHOLE, "listen.missing", None)


def test_a_changed_output_folder(bench: Bench, key: str, tmp_path: Path, answers: Ask) -> None:
    finished(bench, key)
    save_output_folder(bench, tmp_path / "elsewhere")
    assert answers(bench, key) == Answers(True, WHOLE, "plays", MADE)


# ---- an audiobook the command line made (#154) ---------------------------------------------


def test_a_command_line_audiobook(tmp_path: Path, outside_answers: AskOutside) -> None:
    job, _source, _cli = command_line(tmp_path)
    assert outside_answers(job) == Answers(None, WHOLE, "plays", MADE)


@pytest.mark.parametrize("gone", ["one MP3", "every MP3", "every file"])
def test_a_command_line_audiobook_with_files_deleted(
    tmp_path: Path, gone: str, outside_answers: AskOutside
) -> None:
    job, _source, _cli = command_line(tmp_path)
    doomed = {
        "one MP3": sorted(job.folder.glob("*.mp3"))[1:2],
        "every MP3": sorted(job.folder.glob("*.mp3")),
        "every file": sorted(job.folder.iterdir()),
    }[gone]
    for path in doomed:
        path.unlink()
    one = ("generated", "not-generated", "generated")
    expected = Answers(None, WHOLE, "listen.missing", one if gone == "one MP3" else None)
    assert outside_answers(job) == expected


def test_a_conversion_stopped_part_way(tmp_path: Path, outside_answers: AskOutside) -> None:
    job, _source, _cli = command_line(tmp_path, stop_in=TITLES[1])
    # #1530: the chapter made is vouched for, yet nothing plays: the command line writes no
    # note of what the book is made with
    assert outside_answers(job) == Answers(None, None, "listen.no_audiobook", GROWN_ONE)


def test_a_command_line_audiobook_with_a_broken_record(
    tmp_path: Path, outside_answers: AskOutside
) -> None:
    job, _source, _cli = command_line(tmp_path)
    (job.work / "audio.json").write_text("{", encoding="utf-8")
    assert outside_answers(job) == Answers(None, None, "listen.broken", MADE)
