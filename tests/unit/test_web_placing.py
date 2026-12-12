"""Placing captures in an audiobook, and capturing off, read in one place (#1543, #1540).

Placing is a function of values: captures and a document's sentence map in one audiobook
(an in-memory document and read-along here), or none. Capturing off is one reading of the
store that gives the captures file, nothing, or why capturing is off with the file named."""

from __future__ import annotations

import builtins
import errno
import io
import itertools
import os
import socket
import sys
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from test_web_player import readalong
from web_helpers import markers_text

from sci2audio.app import files
from sci2audio.app.audiobook import Bounds, Position
from sci2audio.app.captures import CAPTURES, MARKERS, write_captures
from sci2audio.app.placing import (
    Placed,
    clashes,
    holder,
    locate,
    place,
    sentence_at,
    start_of,
)
from sci2audio.app.sentences import sentence_map, sentence_starts
from sci2audio.core import Anchor, Capture, CaptureFile, CaptureType, Document, Span
from sci2audio.output import ReadAlong
from sci2audio.output.readalong import ChapterTimes, ChunkTimes
from sci2audio.testing.documents import make_document
from sci2audio.web.captures import CaptureBook, CapturingOff, captures_or_off

CUT = "Before it. A long sentence, cut at its comma, and once more here. After it."
OTHER = "Not read here. Nor this."
# block 0 is read in five chunks, chunks 1 to 3 the pieces of one sentence (#480); block 1
# is not read by this audiobook
SPANS = [(0, 0, 10), (0, 11, 27), (0, 28, 45), (0, 46, 65), (0, 66, 75)]


def document() -> Document:
    return make_document([("paragraph", CUT), ("paragraph", OTHER)])


def book() -> ReadAlong:
    return readalong(SPANS, joins=(2, 3))


def capture(n: int, kind: str, block: int, start: int, end: int, text: str = "") -> Capture:
    printed = text or (CUT, OTHER)[block][start:end]
    anchor = Anchor(block, start, end, printed)
    back = "A back." if kind == "card" else ""  # a card is never without one (#1690)
    return Capture(f"{n:016x}", CaptureType(kind), "2026-12-02T10:00:00Z", "", anchor, back)


AFTER = capture(1, "mark", 0, 66, 75)  # "After it."
WHOLE = capture(2, "quote", 0, 11, 65)  # the cut sentence, as a capture route anchors it
PIECE = capture(3, "mark", 0, 28, 45)  # one piece's words only: an anchor of an older cut
UNREAD = capture(4, "note", 1, 0, 14)  # "Not read here."
LOST = capture(5, "mark", 0, 0, 5, "Gone from the text.")
BEFORE = capture(6, "note", 0, 0, 10)  # "Before it."


def placed(*captures: Capture) -> list[tuple[str, int | None, str]]:
    return [
        (p.capture.id[-1], p.chunk, p.placement)
        for p in place(captures, sentence_map(document(), book()))
    ]


def test_a_found_capture_shows_at_its_sentences_first_piece() -> None:
    assert placed(BEFORE, AFTER) == [("6", 0, "found"), ("1", 4, "found")]
    # on a cut sentence: the whole sentence, or the words of any one piece
    assert placed(WHOLE) == [("2", 1, "found")]
    assert placed(PIECE) == [("3", 1, "found")]


def test_a_capture_this_audiobook_does_not_read_or_the_text_lost_is_kept() -> None:
    assert placed(UNREAD) == [("4", None, "not-read")]
    assert placed(LOST) == [("5", None, "not-found")]


def test_found_by_chunk_then_not_read_then_not_found_each_in_the_files_order() -> None:
    later_unread = capture(7, "mark", 1, 15, 24)  # "Nor this."
    assert placed(LOST, later_unread, AFTER, UNREAD, PIECE, WHOLE, BEFORE) == [
        ("6", 0, "found"),
        ("3", 1, "found"),  # one sentence: by the piece each overlaps most (2, then 3)
        ("2", 1, "found"),
        ("1", 4, "found"),
        ("7", None, "not-read"),
        ("4", None, "not-read"),
        ("5", None, "not-found"),
    ]


def test_on_a_sentence_of_pieces_the_piece_each_overlaps_most_orders_them() -> None:
    """The whole cut sentence overlaps its last piece (chunk 3) most, the words of chunk 2
    only chunk 2: both show at chunk 1, the sentence's first piece, in the order of
    those pieces whatever the file's order."""
    assert placed(WHOLE, PIECE) == [("3", 1, "found"), ("2", 1, "found")]
    assert placed(PIECE, WHOLE) == [("3", 1, "found"), ("2", 1, "found")]
    # on one piece, the file's order
    again = capture(8, "note", 0, 28, 45)
    assert placed(again, PIECE) == [("8", 1, "found"), ("3", 1, "found")]
    assert placed(PIECE, again) == [("3", 1, "found"), ("8", 1, "found")]


def test_with_no_sentence_map_every_capture_has_no_audiobook_in_the_files_order() -> None:
    captures = (LOST, AFTER, UNREAD, WHOLE)
    assert place(captures, None) == [Placed(c, None, "no-audiobook") for c in captures]
    assert place((), None) == []
    assert place((), sentence_map(document(), book())) == []


# ---- who holds a sentence, and what clashes (#1544) ----------------------------------------
# A sentence holds one capture of each type (ADR-008 2.2 B), judged when a capture is
# written: in the audiobook at hand by the sentence the page showed, or in the document
# when there is none (#934).

HEAD, MIDDLE, TAIL = (0, 11, 27), (0, 28, 45), (0, 46, 65)  # the cut sentence's pieces


def on(n: int, kind: CaptureType, where: tuple[int, int, int], text: str = "") -> Capture:
    return capture(n, kind.value, *where, text)


def holds(captures: list[Capture], chunk: int, kind: CaptureType) -> str | None:
    found = holder(captures, sentence_map(document(), book()), chunk, kind)
    return None if found is None else found.id[-1]


@pytest.mark.parametrize("kind", list(CaptureType))
@pytest.mark.parametrize(
    "where", [(0, 11, 65), HEAD, MIDDLE, TAIL], ids=["whole", "first", "middle", "last"]
)
def test_a_capture_on_the_sentence_or_any_piece_holds_it_from_every_piece(
    kind: CaptureType, where: tuple[int, int, int]
) -> None:
    captures = [on(1, kind, where)]
    assert [holds(captures, chunk, kind) for chunk in range(5)] == [None, "1", "1", "1", None]
    other = next(k for k in CaptureType if k is not kind)
    assert [holds(captures, chunk, other) for chunk in range(5)] == [None] * 5


@pytest.mark.parametrize(
    ("first", "second", "holding"),
    [
        (HEAD, TAIL, "1"),
        (TAIL, HEAD, "2"),
        ((0, 11, 65), HEAD, "2"),  # the whole sentence overlaps its last piece most
        (HEAD, (0, 11, 65), "1"),
        ((0, 11, 65), TAIL, "1"),  # both on the last piece: the file's order
        (TAIL, (0, 11, 65), "1"),
    ],
    ids=["head-tail", "tail-head", "whole-head", "head-whole", "whole-tail", "tail-whole"],
)
def test_of_two_on_one_sentence_the_first_placed_holds_it(
    first: tuple[int, int, int], second: tuple[int, int, int], holding: str
) -> None:
    kind = CaptureType.MARK
    captures = [on(1, kind, first), on(2, kind, second)]
    assert {holds(captures, chunk, kind) for chunk in (1, 2, 3)} == {holding}


def test_a_capture_not_read_or_not_found_holds_no_sentence() -> None:
    assert [holds([UNREAD, LOST], chunk, kind) for chunk in range(5) for kind in CaptureType] == [
        None
    ] * (5 * len(CaptureType))


SENTENCE = (0, 11, 65)
MOVED = (5, 11, 65, CUT[11:65])  # the sentence's text under a block that is gone
GONE = (0, 0, 5, "Gone from the text.")

# (the capture put back, the one there, and whether they clash in the audiobook, in the
# document with no audiobook, and with neither, by the anchors' own places)
CLASHING = [
    # the same anchor and type clashes wherever it is judged, found or not
    (("mark", *SENTENCE), ("mark", *SENTENCE), (True, True, True)),
    (("mark", *GONE), ("mark", *GONE), (True, True, True)),
    # one sentence read in pieces: one in the audiobook; in the document only if they overlap
    (("note", *SENTENCE), ("note", *HEAD), (True, True, True)),
    (("quote", *TAIL), ("quote", *SENTENCE), (True, True, True)),
    (("mark", *HEAD), ("mark", *TAIL), (True, False, False)),
    # another type, or another sentence, never clashes
    (("mark", *SENTENCE), ("quote", *HEAD), (False, False, False)),
    (("mark", *SENTENCE), ("mark", 0, 66, 75), (False, False, False)),
    # a sentence this audiobook does not read: in the audiobook only the same anchor clashes
    (("note", 1, 0, 14), ("note", 1, 0, 8), (False, True, True)),
    # found again by its text (#955): not by its stored place
    (("mark", *SENTENCE), ("mark", *MOVED), (True, True, False)),
    (("mark", *GONE), ("mark", 1, 0, 5, "Gone from the text."), (False, False, False)),
]


@pytest.mark.parametrize(("put", "there", "answers"), CLASHING)
def test_a_capture_put_back_clashes_with_one_of_its_type_on_its_sentence(
    put: tuple[Any, ...], there: tuple[Any, ...], answers: tuple[bool, bool, bool]
) -> None:
    back, other = capture(1, *put), capture(2, *there)
    within = (sentence_map(document(), book()), document(), None)
    assert tuple(clashes(back, [other], w) for w in within) == answers
    assert [clashes(back, [], w) for w in within] == [False] * 3


@st.composite
def books_and_captures(draw: st.DrawFn) -> tuple[Document, ReadAlong, list[Capture]]:
    """A document, a read-along of it with pieces that join, and captures whose anchors are
    spans of the document, text it no longer holds, or text in other places."""
    words = st.text(alphabet="ab -.\n", min_size=1, max_size=24).filter(
        lambda t: t.strip() and not t.startswith("\n")
    )
    texts = draw(st.lists(words, min_size=1, max_size=4))
    spans: list[tuple[int, int, int]] = []
    for number, text in enumerate(texts):
        if draw(st.integers(0, 4)) == 0:
            continue  # a block this audiobook does not read
        cuts = sorted(draw(st.sets(st.integers(0, len(text)), max_size=6)))
        spans += [(number, start, end) for start, end in itertools.pairwise(cuts)]
    spans = spans or [(0, 0, 0)]
    joins = sorted(draw(st.sets(st.integers(0, len(spans) - 1))))
    captures = []
    for n in range(draw(st.integers(0, 8))):
        block = draw(st.integers(0, len(texts) - 1))
        text = texts[block]
        start = draw(st.integers(0, len(text) - 1))
        end = draw(st.integers(start + 1, len(text)))
        printed = text[start:end] if draw(st.booleans()) else draw(words)
        if not printed:
            continue
        kind = draw(st.sampled_from(CaptureType))
        anchor = Anchor(block + draw(st.integers(0, 1)), start, end, printed)
        back = "A back." if kind is CaptureType.CARD else ""
        captures.append(Capture(f"{n:016x}", kind, "t", "", anchor, back))
    document = make_document([("paragraph", text) for text in texts])
    return document, readalong(spans, joins=joins), captures


@given(books_and_captures())
def test_placing_is_todays_locating_plus_grouping(
    case: tuple[Document, ReadAlong, list[Capture]],
) -> None:
    document, data, captures = case
    firsts = sentence_starts(data, document)
    spans = [chunk.span for chunk in data.chunks]
    today = [
        (capture, None if chunk is None else firsts[chunk], where)
        for capture, chunk, where in locate(captures, lambda c: c.anchor, document, spans)
    ]
    now = place(captures, sentence_map(document, data))
    assert [(p.capture, p.chunk, p.placement) for p in now] == today
    assert sorted(p.capture.id for p in now) == sorted(c.id for c in captures)


# ---- a listening position found again by its sentence (#2347) -----------------------------
# A Regenerate keeps the sentence the listener was in (#2344 decision 6): its anchor in the
# old book (`sentence_at`), then where that sentence starts in the new one (`start_of`).


def test_a_position_inside_a_later_piece_is_the_anchor_of_its_whole_sentence() -> None:
    old = sentence_map(document(), book())
    assert sentence_at(Position(0, 2.2), old) == Anchor(0, 11, 65, CUT[11:65])
    assert sentence_at(Position(0, 2.2), old) == old.anchor(2)


def new_document() -> Document:
    """The document laid out again: a heading now stands before the cut sentence's block."""
    return make_document([("heading", "A new start."), ("paragraph", CUT), ("paragraph", OTHER)])


def new_book() -> ReadAlong:
    """The new book reads the heading as a chapter of its own and cuts the sentence in two
    pieces, not three, at other times than `book` (whose chunks are 1 s apart)."""
    chunks = (
        ChunkTimes(0, 0.0, 1.4, Span(0, 0, 12)),
        ChunkTimes(1, 2.0, 3.1, Span(1, 0, 10)),
        ChunkTimes(1, 3.6, 5.2, Span(1, 11, 45)),
        ChunkTimes(1, 5.5, 7.0, Span(1, 46, 65), joins=True),
        ChunkTimes(1, 7.3, 8.0, Span(1, 66, 75)),
    )
    chapters = (ChapterTimes("Start", None, 0.0, 1.8, 0), ChapterTimes("Body", None, 1.8, 8.4, 1))
    return ReadAlong(24000, 8.4, None, chapters, chunks)


@pytest.mark.parametrize("time", [1.0, 2.2, 3.4], ids=["first", "middle", "last"])
def test_a_position_lands_at_its_sentences_first_piece_in_a_new_book(time: float) -> None:
    """Cut, timed and laid out otherwise (#2344 decision 6), from any piece of the old cut."""
    anchor = sentence_at(Position(0, time), sentence_map(document(), book()))
    assert anchor is not None
    data = new_book()
    found = start_of(anchor, sentence_map(new_document(), data))
    assert found == Position(1, 3.6)
    assert found is not None
    assert found.index is None
    assert found.within is None
    assert Bounds.of(data).fits(found)


def test_a_time_between_chunks_is_the_sentence_before_the_pause() -> None:
    """A gap between two chunks, a chunk that reads no text, and the time after its
    chapter's last chunk each count as the sentence last read before them."""
    spans = [(0, 0, 10), (0, 11, 27), (0, 28, 45), (0, 46, 65), (0, 65, 65), (0, 66, 75)]
    old = sentence_map(
        document(),
        readalong(spans, chapters=(("One", 0), ("Two", 5)), chapter_of=[0] * 5 + [1], joins=(2, 3)),
    )
    whole = Anchor(0, 11, 65, CUT[11:65])
    assert sentence_at(Position(0, 0.7), old) == Anchor(0, 0, 10, CUT[:10])
    assert sentence_at(Position(0, 1.7), old) == whole  # between two of its pieces
    assert sentence_at(Position(0, 3.7), old) == whole  # between chunks 3 and 4
    assert sentence_at(Position(0, 4.2), old) == whole  # in chunk 4, a pause
    assert sentence_at(Position(0, 4.9), old) == whole  # after chapter One's last chunk
    assert sentence_at(Position(1, 5.9), old) == Anchor(0, 66, 75, CUT[66:])  # the book's end


@pytest.mark.parametrize(
    "position",
    [
        Position(1, 1.0),
        Position(-1, 1.0),
        Position(0, -0.5),
        Position(0, 9.0),
        Position(0, float("nan")),
        Position(0, float("inf")),
    ],
)
def test_a_position_that_does_not_fit_the_old_book_has_no_sentence(position: Position) -> None:
    assert sentence_at(position, sentence_map(document(), book())) is None


def test_a_time_before_its_chapters_first_text_has_no_sentence() -> None:
    spans = [(0, 0, 0), (0, 0, 10), (0, 11, 27), (0, 66, 75)]
    old = sentence_map(
        document(), readalong(spans, chapters=(("One", 0), ("Two", 3)), chapter_of=[0, 0, 0, 1])
    )
    assert sentence_at(Position(0, 0.0), old) is None
    assert sentence_at(Position(0, 0.9), old) is None  # in the pause before chunk 1
    assert sentence_at(Position(0, 1.0), old) == Anchor(0, 0, 10, CUT[:10])
    assert sentence_at(Position(1, 3.0), old) == Anchor(0, 66, 75, CUT[66:])


def test_a_sentence_the_old_document_does_not_hold_has_no_anchor() -> None:
    """Its span runs past its block's text: `SentenceMap.anchor` raises SpanError."""
    old = sentence_map(document(), readalong([(0, 0, 10), (0, 11, 200)]))
    assert sentence_at(Position(0, 0.2), old) == Anchor(0, 0, 10, CUT[:10])
    assert sentence_at(Position(0, 1.2), old) is None


def test_a_sentence_whose_pieces_lie_in_two_blocks_has_no_anchor() -> None:
    """A silent chunk alone in the next block is a piece of the sentence before it
    (`sentence_starts`); the span the map builds of the two is not that sentence's text."""
    two = make_document([("paragraph", "First sentence here."), ("paragraph", "\u2013")])
    old = sentence_map(two, readalong([(0, 0, 20), (1, 0, 1)]))
    assert old.first(1) == 0
    assert sentence_at(Position(0, 0.2), old) is None
    assert sentence_at(Position(0, 1.2), old) is None


@pytest.mark.parametrize(
    "anchor",
    [Anchor(0, 0, 5, "Gone from the text."), Anchor(1, 0, 14, OTHER[:14])],
    ids=["not-found", "not-read"],
)
def test_a_sentence_the_new_book_does_not_have_has_no_start(anchor: Anchor) -> None:
    assert start_of(anchor, sentence_map(new_document(), new_book())) is None


def test_a_sentence_printed_twice_lands_on_the_copy_a_capture_is_found_at() -> None:
    """The copy nearest its old block and offset, as `locate` finds a capture's anchor."""
    sentence = CUT[11:65]
    old = sentence_map(
        make_document([("paragraph", "A first."), ("paragraph", "A second."), ("paragraph", CUT)]),
        readalong(
            [(0, 0, 8), (1, 0, 9), (2, 0, 10), (2, 11, 27), (2, 28, 45), (2, 46, 65)],
            joins=(4, 5),
        ),
    )
    anchor = sentence_at(Position(0, 4.2), old)
    assert anchor == Anchor(2, 11, 65, sentence)
    assert anchor is not None
    texts = [f"Copy: {sentence}", "Changed.", "Here.", f"And: {sentence}"]
    data = readalong([(0, 0, 60), (1, 0, 8), (2, 0, 5), (3, 0, 4), (3, 5, 59)], joins=(4,))
    new = sentence_map(make_document([("paragraph", text) for text in texts]), data)
    assert start_of(anchor, new) == Position(0, 3.0)  # block 3, one from block 2; not block 0
    (found,) = place([Capture("0" * 16, CaptureType.MARK, "t", "", anchor, "")], new)
    assert found.chunk == 3


def test_finding_a_position_again_touches_no_file_and_no_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Both work on values alone: no file is opened, so `captures.json` and `position.json`
    are never read or written and no stamp changes, and no connection is made."""
    old, new = sentence_map(document(), book()), sentence_map(new_document(), new_book())

    def refused(*args: object, **kwargs: object) -> None:
        raise AssertionError("a file or the network was used")

    for owner, name in [
        (builtins, "open"),
        (io, "open"),
        (os, "open"),
        (socket, "create_connection"),
        (socket.socket, "connect"),
    ]:
        monkeypatch.setattr(owner, name, refused)
    anchor = sentence_at(Position(0, 2.2), old)
    assert anchor is not None
    assert start_of(anchor, new) == Position(1, 3.6)


@st.composite
def books_and_positions(draw: st.DrawFn) -> tuple[Document, ReadAlong, list[Position]]:
    """A document, a read-along of it in chapters with pieces that join and pauses, and
    positions that fit it. It draws no chunk of only white space, whose sentence reads as
    nothing to the finder (`_normal` gives ""), and no join on a chapter's first chunk,
    which would put one sentence in two chapters: either would make `start_of` give None or
    another chapter for a sentence the old book reads, which the property rules out."""
    words = st.text(alphabet="ab -.\n", min_size=1, max_size=24).filter(
        lambda t: t.strip() and not t.startswith("\n")
    )
    texts = draw(st.lists(words, min_size=1, max_size=4))
    spans: list[tuple[int, int, int]] = []
    for number, text in enumerate(texts):
        if draw(st.integers(0, 4)) == 0:
            continue  # a block this audiobook does not read
        cuts = sorted(draw(st.sets(st.integers(0, len(text)), max_size=6)))
        for start, end in itertools.pairwise(cuts):
            if draw(st.integers(0, 5)) == 0:
                spans.append((number, start, start))  # a pause
            if text[start:end].strip():
                spans.append((number, start, end))
    spans = spans or [(0, 0, 0)]
    firsts = sorted({0} | draw(st.sets(st.integers(0, len(spans) - 1), max_size=3)))
    chapter_of = [sum(1 for first in firsts if first <= n) - 1 for n in range(len(spans))]
    joins = sorted(draw(st.sets(st.integers(0, len(spans) - 1))) - set(firsts))
    data = readalong(
        spans,
        chapters=[(f"C{n}", first) for n, first in enumerate(firsts)],
        chapter_of=chapter_of,
        joins=joins,
    )
    bounds = Bounds.of(data)
    positions = []
    for _ in range(draw(st.integers(1, 6))):
        chapter = draw(st.integers(0, len(firsts) - 1))
        start = bounds.starts[chapter]
        end = bounds.starts[chapter + 1] if chapter + 1 < len(firsts) else bounds.duration
        times = [c.start for c in data.chunks if c.chapter == chapter] + [
            c.end for c in data.chunks if c.chapter == chapter
        ]
        time = draw(st.sampled_from([start, end, *times]) | st.floats(start, end))
        if bounds.fits(Position(chapter, time)):
            positions.append(Position(chapter, time))
    return make_document([("paragraph", text) for text in texts]), data, positions


@given(books_and_positions())
def test_a_position_found_again_in_its_own_book_is_its_sentences_start(
    case: tuple[Document, ReadAlong, list[Position]],
) -> None:
    document, data, positions = case
    own = sentence_map(document, data)
    chunks = data.chunks
    for position in positions:
        anchor = sentence_at(position, own)
        found = None if anchor is None else start_of(anchor, own)
        if found is not None:
            assert found.chapter == position.chapter
            assert found.time <= position.time
            assert found.index is None
            assert found.within is None
        read = [
            n
            for n, c in enumerate(chunks)
            if c.chapter == position.chapter and c.span.start < c.span.end
        ]
        if not read or position.time < chunks[read[0]].start:
            assert anchor is None
            continue
        here = max(n for n in read if chunks[n].start <= position.time)
        pieces = chunks[own.first(here) : own.lasts[here] + 1]
        if len({piece.span.block for piece in pieces}) == 1:
            first = chunks[own.first(here)]
            assert found == Position(first.chapter, first.start)


# ---- capturing off: one reading of the store ----------------------------------------------

DOCUMENT = "d0c0d0c0d0c0d0c0"


def files_in(work: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in sorted(work.iterdir())}


def read(work: Path) -> CaptureFile | CapturingOff | None:
    before = files_in(work)
    found = captures_or_off(CaptureBook(), work, DOCUMENT)
    assert files_in(work) == before  # nothing written, renamed or removed
    return found


def test_no_captures_file_is_nothing(tmp_path: Path) -> None:
    assert read(tmp_path) is None


def test_a_captures_file_is_its_captures(tmp_path: Path) -> None:
    file = CaptureFile(DOCUMENT, (AFTER, UNREAD))
    write_captures(tmp_path, file)
    assert read(tmp_path) == file


def test_a_captures_file_this_version_refuses_names_the_captures_file(tmp_path: Path) -> None:
    (tmp_path / CAPTURES).write_text("{broken", encoding="utf-8")
    assert read(tmp_path) == CapturingOff("unreadable", tmp_path / CAPTURES)


def test_markers_the_carry_over_refuses_name_the_markers_file(tmp_path: Path) -> None:
    (tmp_path / MARKERS).write_text('{"a person\'s": "markers"}', encoding="utf-8")
    assert read(tmp_path) == CapturingOff("markers", tmp_path / MARKERS)


def test_an_unsaved_carry_over_names_the_markers_file_not_the_captures_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The carry-over's write meets a full disk (#910): an OSError, told apart from the
    general one, which would name the captures file."""
    (tmp_path / MARKERS).write_text(markers_text(DOCUMENT, []), encoding="utf-8")

    def full(partial: Path, content: str | bytes) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(files, "_write_partial", full)
    assert read(tmp_path) == CapturingOff("unsaved", tmp_path / MARKERS)


@pytest.mark.skipif(
    sys.platform == "win32" or os.geteuid() == 0, reason="file modes refuse nothing here"
)
def test_a_captures_file_the_system_refuses_names_the_captures_file(tmp_path: Path) -> None:
    write_captures(tmp_path, CaptureFile(DOCUMENT, (AFTER,)))
    (tmp_path / CAPTURES).chmod(0)
    try:
        assert captures_or_off(CaptureBook(), tmp_path, DOCUMENT) == CapturingOff(
            "unreadable", tmp_path / CAPTURES
        )
    finally:
        (tmp_path / CAPTURES).chmod(0o644)
