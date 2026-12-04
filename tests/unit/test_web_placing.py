"""Placing captures in an audiobook, and capturing off, read in one place (#1543, #1540).

Placing is a function of values: captures and a document's sentence map in one audiobook
(an in-memory document and read-along here), or none. Capturing off is one reading of the
store that gives the captures file, nothing, or why capturing is off with the file named."""

from __future__ import annotations

import errno
import itertools
import os
import sys
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from test_web_player import readalong
from web_helpers import markers_text

from sci2audio.app import files
from sci2audio.app.captures import CAPTURES, MARKERS, write_captures
from sci2audio.app.placing import Placed, clashes, holder, locate, place
from sci2audio.app.sentences import sentence_map, sentence_starts
from sci2audio.core import Anchor, Capture, CaptureFile, CaptureType, Document
from sci2audio.output import ReadAlong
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
