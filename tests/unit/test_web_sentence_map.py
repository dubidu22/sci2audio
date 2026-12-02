"""A document's sentences in one audiobook, the sentence map (#1542, #1540): one grouping of
the read-along's chunks into sentences, built once for each page or answer and handed to
the player's view and to the captures, so the page, the player and the captures never group
the chunks differently (#480, #520)."""

from __future__ import annotations

import itertools
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from test_web_player import make, player_data, readalong, record, server
from web_helpers import offline, set_capture  # noqa: F401 - fixture

from sci2audio.app import sentences as sentence_module
from sci2audio.app.sentences import sentence_map, sentence_starts
from sci2audio.core import Anchor, CaptureFormatError, Document, Span, SpanError
from sci2audio.output import ReadAlong
from sci2audio.testing.documents import make_document
from sci2audio.web import api, pages, player
from sci2audio.web.player import build_view

pytestmark = pytest.mark.usefixtures("offline")

# ---- today's whole sentence of a chunk, as the capture route found it before the map ------


def scanned(document: Document, data: ReadAlong, chunk: int) -> Span:
    """The capture route's sentence of `chunk` before #1542: the piece must hold text, then
    every chunk from the sentence's first piece on is scanned for those of its sentence."""
    spans = [c.span for c in data.chunks]
    firsts = sentence_starts(data, document)
    piece = spans[chunk] if chunk < len(spans) else None
    if piece is None or piece.start >= piece.end:
        raise SpanError("no sentence")
    first = firsts[chunk]
    group = [n for n in range(first, len(spans)) if firsts[n] == first]
    span = Span(spans[first].block, spans[first].start, spans[group[-1]].end)
    document.check_span(span)
    return span


def outcome[T](call: Callable[[], T]) -> T | str:
    try:
        return call()
    except (SpanError, CaptureFormatError) as error:
        return type(error).__name__


@st.composite
def books(draw: st.DrawFn) -> tuple[Document, ReadAlong]:
    """A document and a read-along of its text: pieces that join, empty spans, overlapping
    ones, chunks out of the text's order, chapters, markers with nothing to say, and now and
    then a span that is no span of the document (a read-along of another one)."""
    words = st.text(alphabet="ab -.\n•", min_size=1, max_size=24).filter(
        lambda t: t.strip() and not t.startswith("\n")
    )
    texts = draw(st.lists(words, min_size=1, max_size=4))
    spans: list[tuple[int, int, int]] = []
    for number, text in enumerate(texts):
        cuts = sorted(draw(st.sets(st.integers(0, len(text)), max_size=6)))
        spans += [(number, start, end) for start, end in itertools.pairwise(cuts)]
        if draw(st.booleans()):
            at = draw(st.integers(0, len(text)))
            spans.append((number, at, at))
        if draw(st.integers(0, 4)) == 0 and len(text) > 2:  # one overlapping another
            spans.append((number, 1, len(text) - 1))
    spans.sort()
    if draw(st.integers(0, 5)) == 0:
        spans = draw(st.permutations(spans))
    if draw(st.integers(0, 8)) == 0:
        spans.append((draw(st.integers(0, len(texts) + 1)), 0, draw(st.integers(0, 40))))
    if not spans:
        spans = [(0, 0, 0)]
    count = len(spans)
    starts = sorted(draw(st.sets(st.integers(1, count - 1), max_size=2))) if count > 1 else []
    chapter_of = [sum(n >= s for s in starts) for n in range(count)]
    chapters = [("One", 0)] + [(f"C{n}", s) for n, s in enumerate(starts, 2)]
    joins = draw(st.sets(st.integers(0, count - 1)))
    document = make_document([("paragraph", text) for text in texts])
    return document, readalong(spans, chapters, chapter_of, sorted(joins))


@given(books())
def test_the_whole_sentence_of_every_chunk_is_todays_scan(case: tuple[Document, ReadAlong]) -> None:
    document, data = case
    sentences = sentence_map(document, data)  # never raises, whatever the read-along holds
    assert list(sentences.firsts) == sentence_starts(data, document)
    firsts = sentence_starts(data, document)
    for chunk in range(len(data.chunks) + 2):
        today = outcome(partial(scanned, document, data, chunk))
        assert outcome(partial(sentences.sentence, chunk)) == today
        if isinstance(today, Span):
            # the anchor the route made of that span: its printed text
            text = document.blocks[today.block].text[today.start : today.end]
            printed = outcome(partial(Anchor, today.block, today.start, today.end, text))
            assert outcome(partial(sentences.anchor, chunk)) == printed
        if chunk < len(data.chunks):
            assert sentences.first(chunk) == firsts[chunk]


CUT = "Before it. A long sentence, cut at its comma, and once more here. After it."
CUT_SPANS = [(0, 0, 10), (0, 11, 27), (0, 28, 45), (0, 46, 65), (0, 66, 75)]


def test_each_piece_of_a_cut_sentence_gives_the_whole_sentence_and_its_anchor() -> None:
    document = make_document([("paragraph", CUT)])
    sentences = sentence_map(document, readalong(CUT_SPANS, joins=(2, 3)))
    whole = Span(0, 11, 65)
    printed = Anchor(0, 11, 65, "A long sentence, cut at its comma, and once more here.")
    for piece in (1, 2, 3):
        assert sentences.first(piece) == 1
        assert sentences.sentence(piece) == whole
        assert sentences.anchor(piece) == printed
    assert sentences.sentence(4) == Span(0, 66, 75)
    assert sentences.anchor(0) == Anchor(0, 0, 10, "Before it.")


@pytest.mark.parametrize(
    ("spans", "chunk"),
    [
        ([(0, 0, 4)], 1),  # past the last chunk
        ([(0, 0, 4)], 7),
        ([(0, 0, 4)], -1),  # no chunk the page names
        ([(0, 0, 4), (0, 4, 4)], 1),  # an empty span: a pause, nothing printed
        ([(0, 0, 4), (3, 0, 2)], 1),  # a block the document does not have
        ([(0, 0, 4), (0, 2, 90)], 1),  # past the end of its block's text
    ],
)
def test_a_chunk_that_is_no_piece_of_a_sentence_is_refused_with_a_span_error(
    spans: list[tuple[int, int, int]], chunk: int
) -> None:
    """The capture route answers SpanError with 422 `no-such-sentence`."""
    sentences = sentence_map(make_document([("paragraph", "One two.")]), readalong(spans))
    with pytest.raises(SpanError):
        sentences.sentence(chunk)
    with pytest.raises(SpanError):
        sentences.anchor(chunk)


def test_the_view_shows_the_sentences_of_the_map_it_is_given() -> None:
    document = make_document([("paragraph", CUT)])
    data = readalong(CUT_SPANS, joins=(2, 3))
    sentences = sentence_map(document, data)
    view = build_view(document, record(chunks=5), data, sentences=sentences)
    assert view.sentences == list(sentences.firsts) == [0, 1, 1, 1, 4]
    assert view.data("d")["sentences"] == [0, 1, 1, 1, 4]
    assert build_view(document, record(chunks=5), data).sentences == view.sentences


# ---- one grouping for each page or answer, shared by the view and the captures ----------

LONG = (
    "In the second survey the share of teachers who use the new material in every lesson has "
    "almost doubled since the start of the programme, while the share of those who never use "
    "it has fallen by half in the same time, in the same schools, with the same questionnaire "
    "and with the same people asking the questions, in every kind of school, from the small "
    "village schools with one class for all ages to the large city schools with several "
    "classes in each year."
)
TEXT = f"A short sentence first.\n\n{LONG}\n\nA short sentence last.\n"


@pytest.fixture
def cut_book(tmp_path: Path) -> dict[str, Any]:
    """An audiobook whose long sentence is read in pieces, with a quote set on its second
    piece."""
    client, _ = server(tmp_path)
    doc = make(client, TEXT.encode(), "note.txt")["doc"]["id"]
    data = player_data(client.get(f"/documents/{doc}/listen").text)
    elements = [chunk[3] for chunk in data["chunks"]]
    pieces = [n for n, e in enumerate(elements) if e and elements.count(e) > 1]
    assert len(pieces) >= 2, f"the long sentence was not cut: {elements}"
    set_capture(client, doc, "quote", pieces[1], data["audiobook"])
    return {"client": client, "doc": doc, "pieces": pieces}


@pytest.fixture
def groupings(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """How often the chunks are grouped into sentences, wherever a module asks."""
    calls: list[int] = []

    def counted(data: ReadAlong, document: Document) -> list[int]:
        calls.append(1)
        return sentence_starts(data, document)

    for module in (sentence_module, player, api, pages):
        monkeypatch.setattr(module, "sentence_starts", counted, raising=False)
    return calls


def test_the_listen_page_groups_once_for_the_player_and_the_captures(
    cut_book: dict[str, Any], groupings: list[int]
) -> None:
    client, doc, pieces = cut_book["client"], cut_book["doc"], cut_book["pieces"]
    data = player_data(client.get(f"/documents/{doc}/listen").text)
    assert len(groupings) == 1
    (quote,) = data["captures"]
    # the capture is shown at the sentence the player steps to: its first piece
    assert quote["chunk"] == pieces[0] == data["sentences"][pieces[1]]
    assert {data["sentences"][n] for n in pieces} == {pieces[0]}


def test_the_chapter_route_groups_once_for_the_player_and_the_captures(
    cut_book: dict[str, Any], groupings: list[int]
) -> None:
    client, doc, pieces = cut_book["client"], cut_book["doc"], cut_book["pieces"]
    part = client.get(f"/documents/{doc}/listen/chapters/0").json()
    assert len(groupings) == 1
    (quote,) = part["captures"]
    assert quote["chunk"] == pieces[0] == part["sentences"][pieces[1] - part["first"]]


def test_a_capture_route_and_the_captures_page_group_once(
    cut_book: dict[str, Any], groupings: list[int]
) -> None:
    client, doc, pieces = cut_book["client"], cut_book["doc"], cut_book["pieces"]
    stamp = player_data(client.get(f"/documents/{doc}/listen").text)["audiobook"]
    groupings.clear()
    again = set_capture(client, doc, "quote", pieces[-1], stamp, status=200)
    assert again["chunk"] == pieces[0]
    assert len(groupings) == 1
    groupings.clear()
    assert client.get("/captures").status_code == 200
    assert len(groupings) == 1
