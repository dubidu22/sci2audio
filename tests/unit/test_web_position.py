"""The listening position, kept across server runs (#153).

Part one checks the record on hand-made read-along data: what is written, and every reason
a record is ignored. Part two runs a real audio job with the fake voice and real ffmpeg (a
few seconds, allowed in the fast tier) and checks the route that saves the position, the
page's offer, the request checks (D-194) and the faults: disk full, the working folder
removed, a link or a folder where the record goes, a new audiobook.
"""

from __future__ import annotations

import errno
import json
import os
import shutil
import sys
import threading
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from test_web_player import asked, make, readalong, server, work_of
from web_helpers import ORIGIN, browser, make_config, program
from web_helpers import offline as offline

from sci2audio import __version__
from sci2audio.app import files
from sci2audio.app.audiobook import OVERRUN, Bounds, FileMemory, Position
from sci2audio.core import Anchor
from sci2audio.output import read_readalong
from sci2audio.web import create_app, player
from sci2audio.web.player import continued_position, write_position

STAMP = "0123456789abcdef"
DOC = "fedcba9876543210"


def two_chapters() -> Any:
    # chunks one second apart: chapter 0 holds chunks 0-4 (0 s to 5 s), chapter 1 5-9
    data = readalong([(0, 0, 1)] * 10, (("One", 0), ("Two", 5)), [0] * 5 + [1] * 5)
    return data


# ---- the record, on hand-made data ---------------------------------------------------------


def offered(work: Path, data: Any) -> Position | None:
    """Where the Listen page offers to continue in the audiobook `data` reads, kept with
    STAMP (`continued_position`); no chapter record places a chapter."""
    return continued_position(work, DOC, (STAMP,), Bounds.of(data), lambda index: None)


def test_a_position_is_written_and_read_back(tmp_path: Path) -> None:
    data = two_chapters()
    write_position(tmp_path, DOC, STAMP, Position(1, 7.25))
    stored = json.loads((tmp_path / player.POSITION).read_text(encoding="utf-8"))
    assert stored == {
        "format": "sci2audio-web-position",
        "version": 1,
        "document": DOC,
        "audiobook": STAMP,
        "chapter": 1,
        "time": 7.25,
    }
    assert offered(tmp_path, data) == Position(1, 7.25)
    assert [p.name for p in tmp_path.iterdir()] == [player.POSITION]  # no partial file left


@pytest.mark.parametrize(
    "change",
    [
        {"format": "something-else"},
        {"version": 2},
        {"document": "0000000000000000"},
        {"audiobook": "ffffffffffffffff"},  # another audiobook: a rerun made a new one
        {"chapter": 2},  # no such chapter
        {"chapter": -1},
        {"chapter": "1"},
        {"chapter": True},
        {"time": 3.0},  # in chapter 0, not in chapter 1
        {"time": 10.0},  # the end of the book
        {"time": -1.0},
        {"time": "7"},
        {"time": None},
    ],
)
def test_a_record_that_does_not_fit_is_ignored(tmp_path: Path, change: dict[str, Any]) -> None:
    data = two_chapters()
    write_position(tmp_path, DOC, STAMP, Position(1, 7.25))
    path = tmp_path / player.POSITION
    stored = json.loads(path.read_text(encoding="utf-8"))
    stored.update(change)
    path.write_text(json.dumps(stored), encoding="utf-8")
    assert offered(tmp_path, data) is None


@pytest.mark.parametrize(
    "text", ["", "{", "[]", "null", '"text"', '{"time": NaN}', "x" * 5000, "\udcff"]
)
def test_a_broken_record_is_ignored(tmp_path: Path, text: str) -> None:
    (tmp_path / player.POSITION).write_text(text, encoding="utf-8", errors="surrogateescape")
    assert offered(tmp_path, two_chapters()) is None


def test_two_saves_at_once_both_succeed(tmp_path: Path) -> None:
    """#763: both saves of the player's `ended` and `pause` used one temporary name, so the
    loser of a rename race raised FileNotFoundError (about 1 in 6 calls)."""
    rounds = 300
    barrier = threading.Barrier(2)
    failures: list[BaseException] = []

    def save(chapter: int) -> None:
        for n in range(rounds):
            try:
                barrier.wait(timeout=30)  # both threads start each round together
                write_position(tmp_path, DOC, STAMP, Position(chapter, float(n)))
            except BaseException as error:
                failures.append(error)

    threads = [threading.Thread(target=save, args=(chapter,)) for chapter in (0, 1)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert failures == []
    assert sorted(p.name for p in tmp_path.iterdir()) == [player.POSITION]  # no partial left
    assert json.loads((tmp_path / player.POSITION).read_text(encoding="utf-8"))["time"] >= 0


def test_a_change_writes_only_what_it_makes_of_a_record(tmp_path: Path) -> None:
    """#790: `PositionSaves.change` reads and writes in one turn; no record, or a change
    that gives None, writes nothing."""
    saves = player.PositionSaves()
    seen: list[Position] = []

    def later(position: Position) -> Position | None:
        seen.append(position)
        return Position(position.chapter, position.time + 1.0)

    saves.change(tmp_path, DOC, STAMP, later)
    assert seen == []
    assert not (tmp_path / player.POSITION).exists()
    saves.save(tmp_path, DOC, STAMP, Position(1, 7.0))
    before = (tmp_path / player.POSITION).read_bytes()
    saves.change(tmp_path, DOC, STAMP, lambda position: None)
    assert (tmp_path / player.POSITION).read_bytes() == before
    saves.change(tmp_path, DOC, STAMP, later)
    assert seen == [Position(1, 7.0)]
    assert player.recorded_position(tmp_path, DOC, STAMP) == Position(1, 8.0)
    assert not saves.lock.locked()


class Waiting:
    """A stand-in for the lock of `PositionSaves` that says when a taker has to wait."""

    def __init__(self, blocked: threading.Event) -> None:
        self.inner = threading.Lock()
        self.blocked = blocked

    def __enter__(self) -> None:
        if not self.inner.acquire(blocking=False):
            self.blocked.set()  # somebody holds it: this one waits
            self.inner.acquire()

    def __exit__(self, *_exc: object) -> None:
        self.inner.release()


def test_a_save_between_the_read_and_the_removal_of_a_forgotten_position_survives(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#839: the job that forgets the position of another audiobook reads the record and
    removes it in one turn of `PositionSaves`; a player save that arrives in between
    waits for it and is written after, so it is not removed with the old record. The
    save is started when the removal is about to happen and the removal goes on once the
    save waits on the lock or is done: no clock decides it."""
    from sci2audio.web import audiobook
    from sci2audio.web.documents import StoredDocument

    client, config = server(tmp_path)
    doc = make(client)["doc"]["id"]
    stamp = stamp_of(client, doc)
    work = work_of(config, doc)
    (found,) = tmp_path.rglob("*.readalong.json")
    document = StoredDocument(doc, work, Path("paper.pdf"))
    write_position(work, doc, "ffffffffffffffff", Position(0, 0.5))  # of another audiobook
    settled = threading.Event()  # the save waits on the lock, or has been written
    saves = player.PositionSaves()
    saves.lock = Waiting(settled)  # type: ignore[assignment]
    saver = threading.Thread(
        target=lambda: (saves.save(work, doc, stamp, Position(0, 1.5)), settled.set())
    )
    unlink = Path.unlink

    def removing(self: Path, missing_ok: bool = False) -> None:
        if self.name == player.POSITION and not saver.is_alive() and not settled.is_set():
            saver.start()
            assert settled.wait(timeout=60)  # only a hang fails here, not the outcome
        unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", removing)
    audiobook.forget_other_position(document.folder, document.id, found.parent, saves)
    saver.join(timeout=60)
    assert not saver.is_alive()
    assert player.recorded_position(work, doc, stamp) == Position(0, 1.5)


# the two turns of a Regenerate (#2350): what it keeps of the old book when it starts, and the
# move of the position at its end

OLD, TODAY, NEW = STAMP, "00000000000000aa", "00000000000000bb"
ANCHOR = Anchor(3, 4, 26, "Wir haben \u201ezweimal\u201c gemessen.")
KEPT = player.Regenerating((OLD, TODAY), ANCHOR, 1, 2.25, ("Einleitung", "Methoden"))


def started(saves: player.PositionSaves, work: Path, found: player.Regenerating = KEPT) -> None:
    saves.start_regenerate(work, DOC, lambda left: found)


def nowhere(position: Position) -> float | None:
    """A position kept under the new book's stamp that is no place in it."""
    return None


def test_a_regenerate_keeps_the_old_books_stamps_and_the_positions_sentence(tmp_path: Path) -> None:
    """`regenerate.json` beside `position.json`, in a layout of its own; with no position kept
    the three places are null."""
    saves = player.PositionSaves()
    started(saves, tmp_path)
    stored = json.loads((tmp_path / player.REGENERATE).read_text(encoding="utf-8"))
    assert stored == {
        "format": "sci2audio-web-regenerate",
        "version": 1,
        "document": DOC,
        "stamps": [OLD, TODAY],
        "anchor": {"block": 3, "start": 4, "end": 26, "text": ANCHOR.text},
        "index": 1,
        "within": 2.25,
        "chapters": ["Einleitung", "Methoden"],
    }
    assert player.regenerating(tmp_path, DOC) == KEPT
    assert KEPT.kept
    del stored["chapters"]  # as it was written before #2396
    (tmp_path / player.REGENERATE).write_text(json.dumps(stored), encoding="utf-8")
    assert player.regenerating(tmp_path, DOC) == replace(KEPT, chapters=None)
    none = player.Regenerating((OLD,))
    started(saves, tmp_path, none)
    stored = json.loads((tmp_path / player.REGENERATE).read_text(encoding="utf-8"))
    assert (stored["anchor"], stored["index"], stored["within"]) == (None, None, None)
    assert player.regenerating(tmp_path, DOC) == none
    assert not none.kept
    assert [p.name for p in tmp_path.iterdir()] == [player.REGENERATE]
    assert not saves.lock.locked()


@pytest.mark.parametrize(
    "change",
    [
        {"format": "something-else"},
        {"version": 2},
        {"document": "0000000000000000"},
        {"stamps": []},
        {"stamps": "0123456789abcdef"},
        {"stamps": [1]},
        {"anchor": {"block": 3}},
        {"anchor": {"block": 3, "start": 9, "end": 4, "text": "x"}},
        {"anchor": {"block": "3", "start": 4, "end": 9, "text": "x"}},
        {"anchor": "Wir"},
        {"index": -1},
        {"index": True},
        {"within": -0.5},
        {"within": 10**400},
        {"within": "2"},
        {"chapters": "Einleitung"},
        {"chapters": ["Einleitung", 2]},
    ],
)
def test_a_regenerate_record_that_is_not_ours_reads_as_none(
    tmp_path: Path, change: dict[str, Any]
) -> None:
    started(player.PositionSaves(), tmp_path)
    path = tmp_path / player.REGENERATE
    path.write_text(json.dumps({**json.loads(path.read_text("utf-8")), **change}), encoding="utf-8")
    assert player.regenerating(tmp_path, DOC) is None


@pytest.mark.parametrize("text", ["", "{", "[]", "null", '{"within": NaN}', "[" * 100_000])
def test_a_broken_regenerate_record_reads_as_none(tmp_path: Path, text: str) -> None:
    (tmp_path / player.REGENERATE).write_text(text, encoding="utf-8")
    assert player.regenerating(tmp_path, DOC) is None


def test_a_regenerate_that_finds_its_record_leaves_it_as_it_is(tmp_path: Path) -> None:
    """The run that finishes a stopped one is handed what is there and gives it back."""
    saves = player.PositionSaves()
    started(saves, tmp_path)
    path = tmp_path / player.REGENERATE
    path.write_text(path.read_text("utf-8") + "\n\n", encoding="utf-8")  # a layout not ours
    before = path.read_bytes()
    seen: list[player.Regenerating | None] = []

    def same(left: player.Regenerating | None) -> player.Regenerating | None:
        seen.append(left)
        return left

    player.PositionSaves().start_regenerate(tmp_path, DOC, same)  # a new server run
    assert seen == [KEPT]
    assert path.read_bytes() == before
    path.unlink()
    saves.start_regenerate(tmp_path, DOC, same)  # nothing there and nothing to keep
    assert not path.exists()


def test_a_save_in_the_old_book_is_refused_once_the_regenerate_started(tmp_path: Path) -> None:
    """A request that looked at the old book before the Regenerate started and saves after it
    took its turn writes nothing: the position it would move was read already. Until the
    first file is written that holds for every stamp of the old book; another book's, and
    the same stamp once it is the new book's, are saved."""
    saves = player.PositionSaves()
    assert saves.save(tmp_path, DOC, OLD, Position(0, 1.0))
    started(saves, tmp_path)
    before = (tmp_path / player.POSITION).read_bytes()
    assert not saves.save(tmp_path, DOC, OLD, Position(1, 7.0))
    assert not saves.save(tmp_path, DOC, TODAY, Position(1, 7.0))
    assert (tmp_path / player.POSITION).read_bytes() == before
    assert saves.save(tmp_path, DOC, NEW, Position(1, 7.0))
    assert saves.replacing(tmp_path)
    saves.first_file_written(tmp_path)
    assert not saves.replacing(tmp_path)
    assert saves.save(tmp_path, DOC, OLD, Position(1, 8.0))
    assert player.recorded_position(tmp_path, DOC, OLD) == Position(1, 8.0)


def test_a_position_is_moved_in_one_turn_with_the_records_removal(tmp_path: Path) -> None:
    saves = player.PositionSaves()
    saves.save(tmp_path, DOC, OLD, Position(1, 7.0))
    started(saves, tmp_path)
    asked_of: list[player.Regenerating] = []

    def lands(left: player.Regenerating) -> player.Moved:
        assert saves.lock.locked()
        asked_of.append(left)
        return player.Moved("sentence", Position(0, 3.5, 2, 1.5))

    moved = saves.move(tmp_path, DOC, NEW, lands, nowhere)
    assert moved == player.Moved("sentence", Position(0, 3.5, 2, 1.5))
    assert asked_of == [KEPT]
    assert player.recorded_position(tmp_path, DOC, NEW) == Position(0, 3.5, 2, 1.5)
    assert [p.name for p in tmp_path.iterdir()] == [player.POSITION]
    assert not saves.lock.locked()


@pytest.mark.parametrize("kept_under", [OLD, TODAY, "ffffffffffffffff", None])
def test_a_position_that_lands_nowhere_goes_with_the_record(
    tmp_path: Path, kept_under: str | None
) -> None:
    saves = player.PositionSaves()
    if kept_under is not None:
        saves.save(tmp_path, DOC, kept_under, Position(1, 7.0))
    started(saves, tmp_path)
    assert saves.move(tmp_path, DOC, NEW, lambda left: None, nowhere) == player.Moved("start", None)
    assert list(tmp_path.iterdir()) == []


def test_listening_as_far_or_further_and_a_book_without_a_position_move_nothing(
    tmp_path: Path,
) -> None:
    """A position under the new book's own stamp as far into it as the old place lands, or
    further, stays as it is, also where the old book had that very stamp (#2464); with none
    kept for the old book there is nothing to move, and a record of any other audiobook
    goes, as after an ordinary Make (#153)."""

    def never(left: player.Regenerating) -> player.Moved | None:
        raise AssertionError("nothing to place")

    def lands(left: player.Regenerating) -> player.Moved:
        return player.Moved("sentence", Position(0, 1.5, 2, 1.5))

    saves = player.PositionSaves()
    path = tmp_path / player.POSITION
    for own in (NEW, OLD):
        for at in (1.5, 4.0):
            started(saves, tmp_path)
            saves.first_file_written(tmp_path)
            saves.save(tmp_path, DOC, own, Position(0, at))
            before = path.read_bytes()
            assert saves.move(tmp_path, DOC, own, lands, lambda kept: kept.time) is None
            assert path.read_bytes() == before
            assert not (tmp_path / player.REGENERATE).exists()
    started(saves, tmp_path, player.Regenerating((TODAY,)))
    assert saves.move(tmp_path, DOC, NEW, never, nowhere) is None  # the one under OLD
    assert list(tmp_path.iterdir()) == []
    saves.save(tmp_path, DOC, OLD, Position(0, 1.5))
    assert saves.move(tmp_path, DOC, NEW, never, nowhere) is None  # no record: nothing played
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("heard", [0.5, None])
def test_the_old_place_wins_over_listening_short_of_it(tmp_path: Path, heard: float | None) -> None:
    """Seconds of the new book tried while it was made, or a position that is no place in it
    (#2464)."""
    saves = player.PositionSaves()
    started(saves, tmp_path)
    saves.first_file_written(tmp_path)
    saves.save(tmp_path, DOC, NEW, Position(0, 0.5))
    landed = player.Moved("sentence", Position(1, 3.5, 2, 1.5))
    assert saves.move(tmp_path, DOC, NEW, lambda left: landed, lambda kept: heard) == landed
    assert player.recorded_position(tmp_path, DOC, NEW) == Position(1, 3.5, 2, 1.5)
    assert [p.name for p in tmp_path.iterdir()] == [player.POSITION]


def test_a_place_carried_over_leaves_the_regenerate_record(tmp_path: Path) -> None:
    """A job that adds chapters (#2464) finishes no Regenerate."""
    saves = player.PositionSaves()
    started(saves, tmp_path)
    saves.first_file_written(tmp_path)
    waiting = (tmp_path / player.REGENERATE).read_bytes()
    landed = player.Moved("chapter", Position(1, 3.5, 2, 1.5))
    assert saves.carry(tmp_path, DOC, NEW, KEPT, lambda left: landed, nowhere) == landed
    assert player.recorded_position(tmp_path, DOC, NEW) == Position(1, 3.5, 2, 1.5)
    assert (tmp_path / player.REGENERATE).read_bytes() == waiting
    saves.save(tmp_path, DOC, OLD, Position(0, 1.5))
    assert saves.carry(tmp_path, DOC, NEW, None, lambda left: landed, nowhere) is None
    assert not (tmp_path / player.POSITION).exists()


def test_a_move_that_cannot_write_leaves_both_records(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The next Regenerate of the book still knows the sentence."""
    saves = player.PositionSaves()
    saves.save(tmp_path, DOC, OLD, Position(1, 7.0))
    started(saves, tmp_path)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}

    def full(path: Path, content: str | bytes) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(files, "_write_partial", full)
    with pytest.raises(OSError, match="No space left"):
        saves.move(
            tmp_path, DOC, NEW, lambda left: player.Moved("chapter", Position(0, 1.0)), nowhere
        )
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before
    assert not saves.lock.locked()


def test_a_regenerate_that_ended_before_its_first_file_leaves_no_record(tmp_path: Path) -> None:
    saves = player.PositionSaves()
    started(saves, tmp_path)
    saves.end_regenerate(tmp_path, untouched=False)  # it replaced files: the record stays
    assert not saves.replacing(tmp_path)
    assert (tmp_path / player.REGENERATE).exists()
    started(saves, tmp_path)
    saves.end_regenerate(tmp_path, untouched=True)
    assert not saves.replacing(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_an_ordinary_make_drops_the_record_and_a_position_under_an_old_stamp(
    tmp_path: Path,
) -> None:
    saves = player.PositionSaves()
    path = tmp_path / player.POSITION
    started(saves, tmp_path)
    saves.first_file_written(tmp_path)
    saves.save(tmp_path, DOC, TODAY, Position(1, 7.0))
    saves.drop_regenerate(tmp_path, DOC, frozenset({OLD, TODAY}))
    assert list(tmp_path.iterdir()) == []
    started(saves, tmp_path)
    saves.first_file_written(tmp_path)
    saves.save(tmp_path, DOC, NEW, Position(1, 7.0))
    before = path.read_bytes()
    saves.drop_regenerate(tmp_path, DOC, frozenset({OLD, TODAY}))
    assert [p.name for p in tmp_path.iterdir()] == [player.POSITION]
    assert path.read_bytes() == before


def test_no_record_and_a_folder_in_its_place_are_ignored(tmp_path: Path) -> None:
    assert offered(tmp_path, two_chapters()) is None
    (tmp_path / player.POSITION).mkdir()
    assert offered(tmp_path, two_chapters()) is None
    with pytest.raises(OSError, match=r"directory|denied"):  # Windows: "Access is denied"
        write_position(tmp_path, DOC, STAMP, Position(0, 1.0))


def test_nothing_is_offered_before_the_first_sentence_ends_or_after_the_last(
    tmp_path: Path,
) -> None:
    data = two_chapters()  # 10 s long; chunk n from n s to n + 0.5 s
    for chapter, time in ((0, 0.0), (0, 0.25), (1, 9.5), (1, 10.0)):
        write_position(tmp_path, DOC, STAMP, Position(chapter, time))
        assert offered(tmp_path, data) is None, time
    for chapter, time in ((0, 0.5), (0, 1.5), (1, 5.0), (1, 9.25)):
        write_position(tmp_path, DOC, STAMP, Position(chapter, time))
        assert offered(tmp_path, data) == Position(chapter, time), time


def test_a_position_must_lie_in_the_book() -> None:
    fits = Bounds.of(two_chapters()).fits
    assert fits(Position(0, 0.0))
    assert fits(Position(1, 10.0))  # the end is saved when the book ends
    assert not fits(Position(1, 10.5))
    assert not fits(Position(0, 5.5))
    assert not fits(Position(2, 6.0))
    assert not fits(Position(0, float("nan")))
    assert not fits(Position(0, float("inf")))


def test_a_time_just_past_a_chapters_end_is_its_end() -> None:
    """#779: a browser that keeps the padding of the file's last audio frame plays a
    chapter a few milliseconds longer than the read-along says (Chromium: 5.808 s for
    5.8 s), so the place it keeps at the end lies just past it. The last chapter's place
    becomes the book's end, any other chapter's the start of the next one."""
    bounds = Bounds.of(two_chapters())  # chapter 1 from 5 s, the book 10 s long
    settled = bounds.settled
    assert settled(Position(1, 10.008)) == Position(1, 10.0)
    assert settled(Position(1, 10.0 + OVERRUN)) == Position(1, 10.0)
    assert settled(Position(0, 5.008)) == Position(1, 5.0)
    for kept in (Position(0, 4.9), Position(1, 9.0), Position(1, 10.0)):
        assert settled(kept) == kept
    for refused in (
        Position(1, 10.0 + 2 * OVERRUN),  # more than one frame's padding
        Position(0, 5.0 + 2 * OVERRUN),
        Position(2, 10.0),
        Position(1, float("nan")),
        Position(1, float("inf")),
    ):
        assert settled(refused) is refused  # left as it is: `fits` refuses it
        assert not bounds.fits(refused), refused


def test_disk_full_leaves_the_old_record(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_position(tmp_path, DOC, STAMP, Position(1, 7.0))
    before = (tmp_path / player.POSITION).read_bytes()

    def full(path: Path, content: str | bytes) -> None:
        path.write_bytes(b"{")  # a part of it reached the disk
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(files, "_write_partial", full)
    with pytest.raises(OSError, match="No space left"):
        write_position(tmp_path, DOC, STAMP, Position(1, 8.0))
    assert (tmp_path / player.POSITION).read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == [player.POSITION]


@pytest.mark.skipif(sys.platform == "win32", reason="symbolic links need rights on Windows")
def test_a_link_in_the_records_place_is_replaced_not_followed(tmp_path: Path) -> None:
    target = tmp_path / "elsewhere.txt"
    target.write_text("keep me", encoding="utf-8")
    work = tmp_path / "work"
    work.mkdir()
    os.symlink(target, work / player.POSITION)
    assert offered(work, two_chapters()) is None  # never read through it
    write_position(work, DOC, STAMP, Position(0, 2.0))
    assert target.read_text(encoding="utf-8") == "keep me"
    assert not (work / player.POSITION).is_symlink()


def test_the_stamp_is_the_read_along_files_hash(tmp_path: Path) -> None:
    path = tmp_path / "Book.readalong.json"
    path.write_bytes(b"one")
    memory = FileMemory()  # the server's, as each request asks with it

    def stamp() -> str:  # a book without a chapter record (made before #723)
        digest = asked(path, memory).sha256
        assert digest is not None
        return digest[:16]

    first = stamp()
    assert len(first) == 16
    assert set(first) <= set("0123456789abcdef")
    # a new audiobook replaces the file whole, as `write_texts` does; on Windows both
    # writes can get the same time and size, so the file's new identity must count
    stat = path.stat()
    new = tmp_path / "new.json"
    new.write_bytes(b"two")
    os.utime(new, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    os.replace(new, path)
    assert path.stat().st_mtime_ns == stat.st_mtime_ns
    assert stamp() != first


# ---- the route and the page, after a real audio job ---------------------------------------

pytestmark = pytest.mark.usefixtures("offline")


def stamp_of(client: Any, doc: str) -> str:
    """The stamp the listen page was drawn with: the player sends it with each save."""
    from test_web_player import player_data

    return str(player_data(client.get(f"/documents/{doc}/listen").text)["audiobook"])


def chapters_of(page: str) -> list[dict[str, Any]]:
    from test_web_player import player_data

    return list(player_data(page)["chapters"])


def test_the_position_is_saved_and_offered_on_the_next_run(tmp_path: Path) -> None:
    client, config = server(tmp_path)
    made = make(client)
    doc = made["doc"]["id"]
    page = client.get(f"/documents/{doc}/listen").text
    assert 'id="resume"' not in page  # nothing saved yet
    second = chapters_of(page)[1]
    at = second["start"] + 1.0
    stamp = stamp_of(client, doc)
    body = {"chapter": 1, "time": at, "audiobook": stamp}
    answer = client.post(f"/api/v1/documents/{doc}/position", json=body)
    assert answer.status_code == 204, answer.text
    # a new server run (a new token and a new app), with the same working folder; the
    # browser test runs it on another port
    again = make_config(tmp_path)
    assert again.token != config.token
    page = program(create_app(again), again).get(f"/documents/{doc}/listen").text
    assert 'id="resume"' in page
    assert "You stopped in chapter 2 at" in page
    assert '<span lang="en">Methods</span>' in page
    assert f'data-time="{at}"' in page
    assert 'data-chapter="1"' in page
    assert "autoplay" not in page


def test_a_position_the_audiobook_does_not_have_is_refused(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    doc = make(client)["doc"]["id"]
    url = f"/api/v1/documents/{doc}/position"
    stamp = stamp_of(client, doc)
    for body in (
        {"chapter": 5, "time": 1.0},
        {"chapter": 0, "time": 1e6},
        {"chapter": 0, "time": -1},
        {"chapter": 0},
        {"chapter": "x", "time": 1},
        {"chapter": 0, "time": 1, "extra": 1},
        {"chapter": 0, "time": 1, "audiobook": "not-a-stamp"},
    ):
        assert client.post(url, json={"audiobook": stamp, **body}).status_code == 422, body
    assert client.post(url, json={"chapter": 0, "time": 1}).status_code == 422  # no stamp
    assert not (work_of(_config, doc) / player.POSITION).exists()


def test_the_place_kept_at_the_end_of_the_audio_is_the_books_end(tmp_path: Path) -> None:
    """#779: the save the player sends when the audio ends lies past the read-along's
    duration by the padding of the file's last frame; it is kept as the book's end, and
    the end of the first chapter as the start of the second."""
    client, config = server(tmp_path)
    doc = make(client)["doc"]["id"]
    url = f"/api/v1/documents/{doc}/position"
    stamp = stamp_of(client, doc)
    (found,) = tmp_path.rglob("*.readalong.json")
    data = read_readalong(found)
    second = data.chapters[1].start
    end = data.duration
    record = work_of(config, doc) / player.POSITION
    for sent, kept in (
        ({"chapter": 1, "time": end + 0.008}, (1, end)),
        ({"chapter": 0, "time": second + 0.008}, (1, second)),
        # the page's own chapter and the time inside it (#726): the same end
        ({"chapter": 1, "time": 0, "index": 1, "within": end - second + 0.008}, (1, end)),
    ):
        answer = client.post(url, json={"audiobook": stamp, **sent})
        assert answer.status_code == 204, (sent, answer.text)
        saved = json.loads(record.read_text(encoding="utf-8"))
        assert (saved["chapter"], saved["time"]) == kept, sent
    late = {"chapter": 1, "time": end + 2 * OVERRUN, "audiobook": stamp}
    assert client.post(url, json=late).status_code == 422


def test_no_position_without_a_document_or_an_audiobook(tmp_path: Path) -> None:
    client, config = server(tmp_path)
    body = {"chapter": 0, "time": 1.0, "audiobook": "0123456789abcdef"}
    assert client.post("/api/v1/documents/0123456789abcdef/position", json=body).status_code == 404
    from web_helpers import paper_bytes, upload

    doc = upload(client, paper_bytes(), "paper.pdf")["id"]
    assert client.post(f"/api/v1/documents/{doc}/position", json=body).status_code == 404
    assert not (work_of(config, doc) / player.POSITION).exists()


def test_saving_keeps_the_request_checks(tmp_path: Path) -> None:
    _client, config = server(tmp_path)
    app = create_app(config)
    from fastapi.testclient import TestClient

    doc = make(_client)["doc"]["id"]
    url = f"/api/v1/documents/{doc}/position"
    body = {"chapter": 0, "time": 1.5, "audiobook": stamp_of(_client, doc)}
    cookie = browser(app, config)
    # the browser's cookie alone is not enough for a write: it needs the own Origin (D-194)
    assert cookie.post(url, json=body).status_code == 403
    assert cookie.post(url, json=body, headers={"origin": "http://evil.example"}).status_code == 403
    assert cookie.post(url, json=body, headers={"origin": ORIGIN}).status_code == 204
    assert TestClient(app, base_url=ORIGIN).post(url, json=body).status_code == 401  # no token
    foreign = cookie.post(url, json=body, headers={"origin": ORIGIN, "host": "evil.example"})
    assert foreign.status_code == 421


def test_disk_full_answers_503_and_keeps_the_old_position(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, config = server(tmp_path)
    doc = make(client)["doc"]["id"]
    url = f"/api/v1/documents/{doc}/position"
    stamp = stamp_of(client, doc)
    assert client.post(url, json={"chapter": 0, "time": 1.5, "audiobook": stamp}).status_code == 204
    record = work_of(config, doc) / player.POSITION
    before = record.read_bytes()

    def full(path: Path, content: str | bytes) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(files, "_write_partial", full)
    answer = client.post(url, json={"chapter": 0, "time": 2.5, "audiobook": stamp})
    assert answer.status_code == 503
    assert answer.json()["error"] == "not-saved"
    assert record.read_bytes() == before


def test_a_removed_working_folder_is_not_made_again(tmp_path: Path) -> None:
    client, config = server(tmp_path)
    doc = make(client)["doc"]["id"]
    stamp = stamp_of(client, doc)
    shutil.rmtree(work_of(config, doc))
    body = {"chapter": 0, "time": 1.5, "audiobook": stamp}
    answer = client.post(f"/api/v1/documents/{doc}/position", json=body)
    assert answer.status_code == 404
    assert not work_of(config, doc).exists()


def test_a_new_audiobook_drops_the_saved_position(tmp_path: Path) -> None:
    client, config = server(tmp_path)
    made = make(client)
    doc = made["doc"]["id"]
    url = f"/api/v1/documents/{doc}/position"
    old = stamp_of(client, doc)
    assert client.post(url, json={"chapter": 0, "time": 1.5, "audiobook": old}).status_code == 204
    record = work_of(config, doc) / player.POSITION
    assert record.exists()
    # the audio job runs again, at another speed: its success removes the record
    body = {"kind": "audio", "document": doc, "overwrite": True, "settings": {"speed": 1.5}}
    job = client.post("/api/v1/jobs", json=body)
    assert job.status_code in (201, 202), job.text
    from web_helpers import events

    final = json.loads(events(client, job.json()["id"])[-1][1])
    assert final["state"] == "done", final
    assert not record.exists()
    assert 'id="resume"' not in client.get(f"/documents/{doc}/listen").text
    # a listen page drawn for the old audiobook, still open, saves on pause: refused,
    # so the new audiobook is not offered a place nobody heard in it
    new = stamp_of(client, doc)
    assert new != old
    late = client.post(url, json={"chapter": 0, "time": 1.5, "audiobook": old})
    assert late.status_code == 409
    assert late.json()["error"] == "other-audiobook"
    assert not record.exists()
    assert client.post(url, json={"chapter": 0, "time": 1.5, "audiobook": new}).status_code == 204
    assert record.exists()


def test_a_record_of_another_audiobook_is_not_offered(tmp_path: Path) -> None:
    """The command line can remake the audiobook without the web knowing: the stamp no
    longer matches the read-along file found, so the position is dropped."""
    client, config = server(tmp_path)
    doc = make(client)["doc"]["id"]
    body = {"chapter": 0, "time": 1.5, "audiobook": stamp_of(client, doc)}
    assert client.post(f"/api/v1/documents/{doc}/position", json=body).status_code == 204
    record = work_of(config, doc) / player.POSITION
    stored = json.loads(record.read_text(encoding="utf-8"))
    stored["audiobook"] = "ffffffffffffffff"
    record.write_text(json.dumps(stored), encoding="utf-8")
    assert 'id="resume"' not in client.get(f"/documents/{doc}/listen").text


# ---- a book made again by another version gets a new stamp (#2348) ------------------------

OLD_VERSION = "1.4.0"


def made_by(client: Any, version: str, **body: Any) -> dict[str, Any]:
    """`make`, or with `body` (a document, `overwrite`) another audio job of it, run while
    the job reads `version` as the sci2audio version that makes the book."""
    from sci2audio.app import audio
    from sci2audio.web import tasks

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(audio, "__version__", version)
        patch.setattr(tasks, "__version__", version)
        if not body:
            return make(client)
        job = client.post("/api/v1/jobs", json={"kind": "audio", "settings": {}, **body})
        assert job.status_code in (201, 202), job.text
        from web_helpers import events

        final = json.loads(events(client, job.json()["id"])[-1][1])
        assert final["state"] == "done", final
        return {"job": final}


def heard(client: Any, doc: str) -> Position:
    """A place a second into the book's second chapter: one Listen offers to continue."""
    second = chapters_of(client.get(f"/documents/{doc}/listen").text)[1]
    return Position(1, second["start"] + 1.0)


def remade(client: Any, doc: str, version: str) -> None:
    """The book made again with the same settings by `version`, in its place (Replace)."""
    made_by(client, version, document=doc, overwrite=True)


def test_a_page_left_open_across_a_remake_by_another_version_saves_nothing(
    tmp_path: Path,
) -> None:
    """#2348: a book made by 1.4.0, a Listen page drawn for it, the book made again with
    the same settings by the running version: the page's save is refused, as one for
    another audiobook, and nothing is kept (#2344 decisions 7, 8)."""
    from sci2audio.app.playable import read_record

    client, config = server(tmp_path)
    doc = made_by(client, OLD_VERSION)["doc"]["id"]
    work = work_of(config, doc)
    old = stamp_of(client, doc)  # the page left open was drawn with it
    settings = read_record(work)
    remade(client, doc, __version__)
    record = read_record(work)
    assert settings is not None
    assert record is not None
    assert record.settings == settings.settings  # the same settings: only the version differs
    assert stamp_of(client, doc) != old
    url = f"/api/v1/documents/{doc}/position"
    late = client.post(url, json={"chapter": 0, "time": 1.5, "audiobook": old})
    assert (late.status_code, late.json()["error"]) == (409, "other-audiobook")
    assert not (work / player.POSITION).exists()


@pytest.mark.parametrize("kept_with", ["versioned", "today", "before-726"])
def test_a_make_by_another_version_drops_the_position_whatever_its_stamp(
    tmp_path: Path, kept_with: str
) -> None:
    """#2348: an ordinary web Make with the same settings by another version starts the new
    book at its start (#153, #2344 decision 7): a position kept with the old book's own
    stamp, with today's key or with the key before #726 is removed."""
    from sci2audio.app.audiobook import book_key, legacy_book_key
    from sci2audio.app.playable import read_record

    client, config = server(tmp_path)
    doc = made_by(client, OLD_VERSION)["doc"]["id"]
    work = work_of(config, doc)
    record = read_record(work)
    assert record is not None
    stamp = {
        "versioned": book_key(record, OLD_VERSION),
        "today": book_key(record),
        "before-726": legacy_book_key(record),
    }[kept_with]
    write_position(work, doc, stamp, heard(client, doc))
    assert 'id="resume"' in client.get(f"/documents/{doc}/listen").text  # the old book's
    remade(client, doc, __version__)
    assert not (work / player.POSITION).exists()
    assert 'id="resume"' not in client.get(f"/documents/{doc}/listen").text


@pytest.mark.parametrize("kept_with", ["today", "before-726"])
def test_a_position_kept_before_the_upgrade_is_still_offered(
    tmp_path: Path, kept_with: str
) -> None:
    """#2348: a position kept with today's key, or with the key before #726, on a book that
    was not made again is the book's (#2344 decision 8): Listen offers to continue, the
    library row says how far it was heard and the shelf offers it."""
    from test_web_library import rail_of, row_of

    from sci2audio.app.audiobook import book_key, legacy_book_key
    from sci2audio.app.playable import read_record

    client, config = server(tmp_path)
    doc = make(client)["doc"]["id"]
    work = work_of(config, doc)
    record = read_record(work)
    assert record is not None
    assert stamp_of(client, doc) == book_key(record, __version__)
    stamp = book_key(record) if kept_with == "today" else legacy_book_key(record)
    write_position(work, doc, stamp, heard(client, doc))
    assert 'id="resume"' in client.get(f"/documents/{doc}/listen").text
    library = client.get("/").text
    assert "% listened" in row_of(library, doc)
    assert 'id="shelf-continue"' in rail_of(library)
