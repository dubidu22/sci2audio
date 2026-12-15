"""The sentence a figures pane item's capture stands at (#2470, #2342): its caption's first
read sentence, with the label's next sentence when the first holds only the label, else its
own first read sentence; an item with none has no capture. One function answers it for the
page's data and for the capture route, so they never disagree."""

from __future__ import annotations

import itertools
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st
from test_web_player import readalong

from sci2audio.app import JobSettings
from sci2audio.app.placing import ItemSentence, item_sentences, place
from sci2audio.app.script import prepare_script
from sci2audio.app.sentences import sentence_map
from sci2audio.core import Anchor, Block, BlockKind, Capture, CaptureType, Document
from sci2audio.extraction import extract_pdf
from sci2audio.layout import build_document
from sci2audio.output import ReadAlong
from sci2audio.output.readalong import ChapterTimes, ChunkTimes
from sci2audio.testing.documents import make_document

CORPUS = Path(__file__).resolve().parents[1] / "corpus"


def caption(text: str, describes: int, label: str = "") -> Block:
    return Block(BlockKind.CAPTION, text, describes=describes, label=label)


def sentences_of(
    blocks: list[Block | tuple[str, str]], spans: list[tuple[int, int, int]], joins=()
) -> dict[int, ItemSentence]:
    document = make_document(blocks)
    data = sentence_map(document, readalong(spans, joins=joins))
    return item_sentences(data, range(len(document.blocks)))


def test_a_captions_first_sentence_is_the_items_anchor() -> None:
    text = "Figure 1: A chart. It shows more."
    found = sentences_of(
        [("paragraph", "Before."), ("figure", ""), caption(text, 1, "Figure 1")],
        [(0, 0, 7), (2, 0, 18), (2, 19, 33)],
    )
    assert found == {1: ItemSentence(1, 1, Anchor(2, 0, 18, "Figure 1: A chart."))}


def test_a_caption_opening_with_its_label_alone_runs_on_to_its_next_sentence() -> None:
    text = "Fig. 1. A chart of it. More."
    found = sentences_of(
        [("figure", ""), caption(text, 0, "Fig. 1")], [(1, 0, 7), (1, 8, 22), (1, 23, 28)]
    )
    # shown at the longer sentence, as `locate` places the anchor; it opens at the label's
    assert found == {0: ItemSentence(1, 0, Anchor(1, 0, 22, "Fig. 1. A chart of it."))}


def test_a_label_printed_across_a_line_break_is_still_the_label_alone() -> None:
    text = "TABLE I\n. Headings of it."
    found = sentences_of([("table", "a b"), caption(text, 0, "TABLE I")], [(1, 0, 9), (1, 10, 25)])
    assert found[0].anchor == Anchor(1, 0, 25, text)
    assert found[0].opens == 0


def test_a_label_cut_into_two_sentences_is_still_the_label_alone() -> None:
    text = "Fig. 1. A chart of it. More."
    found = sentences_of(
        [("figure", ""), caption(text, 0, "Fig. 1")],
        [(1, 0, 4), (1, 5, 7), (1, 8, 22), (1, 23, 28)],
    )
    assert found == {0: ItemSentence(2, 0, Anchor(1, 0, 22, "Fig. 1. A chart of it."))}


def test_a_caption_that_is_only_its_label_keeps_the_label() -> None:
    found = sentences_of([("figure", ""), caption("Fig. 3", 0, "Fig. 3")], [(1, 0, 6)])
    assert found == {0: ItemSentence(0, 0, Anchor(1, 0, 6, "Fig. 3"))}


def test_of_two_captions_the_first_read_is_taken() -> None:
    found = sentences_of(
        [caption("Top words.", 1), ("table", "a b"), caption("Table 1. Lower.", 1, "Table 1")],
        [(0, 0, 10), (1, 0, 3), (2, 0, 15)],
    )
    assert found[1].anchor == Anchor(0, 0, 10, "Top words.")
    # a caption the audiobook does not read is passed over
    found = sentences_of(
        [caption("Top words.", 1), ("table", "a b"), caption("Table 1. Lower.", 1, "Table 1")],
        [(1, 0, 3), (2, 0, 15)],
    )
    assert found[1].anchor == Anchor(2, 0, 15, "Table 1. Lower.")


def test_a_formula_without_a_caption_gives_its_own_text() -> None:
    formula = Block(BlockKind.FORMULA, "x = y + 1. z = 2 (4)", label="4")
    # read as its notice: one chunk over its whole text
    found = sentences_of([("paragraph", "Before."), formula], [(0, 0, 7), (1, 0, 20)])
    assert found == {1: ItemSentence(1, 1, Anchor(1, 0, 20, formula.text))}
    # read as printed: its first sentence
    found = sentences_of([("paragraph", "Before."), formula], [(0, 0, 7), (1, 0, 10), (1, 11, 20)])
    assert found == {1: ItemSentence(1, 1, Anchor(1, 0, 10, "x = y + 1."))}


def test_an_item_with_no_sentence_read_is_left_out() -> None:
    blocks: list[Block | tuple[str, str]] = [
        ("paragraph", "Before."),
        ("figure", ""),  # a picture with neither text nor caption
        ("formula", "a = b"),  # skipped silently: no chunk reads it
        ("table", "x y"),  # skipped silently, with a caption read
        caption("Table 2: Some rows.", 3, "Table 2"),
    ]
    found = sentences_of(blocks, [(0, 0, 7), (4, 0, 19)])
    assert found == {3: ItemSentence(1, 1, Anchor(4, 0, 19, "Table 2: Some rows."))}


def test_a_block_that_is_no_item_has_no_sentence() -> None:
    found = sentences_of([("paragraph", "Before."), ("figure", "")], [(0, 0, 7)])
    assert found == {}
    document = make_document([("paragraph", "Before.")])
    data = sentence_map(document, readalong([(0, 0, 7)]))
    assert item_sentences(data, [0, 5, -1]) == {}


def test_a_sentence_read_in_pieces_is_shown_at_its_first_piece() -> None:
    text = "Figure 2: a long one, cut. Next."
    found = sentences_of(
        [("figure", ""), caption(text, 0, "Figure 2")],
        [(1, 0, 10), (1, 11, 26), (1, 27, 32)],
        joins=(1,),
    )
    assert found == {0: ItemSentence(0, 0, Anchor(1, 0, 26, text[:26]))}


def test_no_two_items_of_a_document_share_a_sentence() -> None:
    found = sentences_of(
        [("figure", ""), ("figure", ""), caption("Fig. 1 and 2. Two charts.", 0, "Fig. 1")],
        [(2, 0, 13), (2, 14, 25)],
    )
    assert list(found) == [0]


# ---- every result is where the page shows a capture with its anchor -------------------------


@st.composite
def items_and_books(draw: st.DrawFn) -> tuple[Document, ReadAlong]:
    """A document of paragraphs, items and captions with labels, and a read-along that
    reads some of its blocks in pieces, some joined into one sentence."""
    kinds = st.sampled_from(["paragraph", "figure", "formula", "table", "caption"])
    words = st.text(alphabet="ab .\n1", min_size=0, max_size=20)
    blocks: list[Block] = []
    for _ in range(draw(st.integers(1, 6))):
        kind = draw(kinds)
        text = draw(words)
        if kind == "caption":
            label = draw(st.sampled_from(["", "Fig. 1", "Table 2"]))
            text = f"{label}. {text}" if label else text
            describes = draw(st.integers(0, 5))
            blocks.append(Block(BlockKind.CAPTION, text, describes=describes, label=label))
        elif kind == "paragraph" and not text.strip():
            blocks.append(Block(BlockKind.PARAGRAPH, "a."))
        else:
            blocks.append(Block(BlockKind(kind), text))
    # a caption describes a placeholder or nothing
    fixed = [
        b
        if b.describes is None or (b.describes < len(blocks) and blocks[b.describes].is_placeholder)
        else Block(BlockKind.CAPTION, b.text, label=b.label)
        for b in blocks
    ]
    spans: list[tuple[int, int, int]] = []
    for number, block in enumerate(fixed):
        if not block.text or draw(st.integers(0, 4)) == 0:
            continue
        cuts = sorted({0, len(block.text), *draw(st.sets(st.integers(0, len(block.text))))})
        spans += [(number, a, b) for a, b in itertools.pairwise(cuts)]
    spans = spans or [(0, 0, 0)]
    joins = sorted(draw(st.sets(st.integers(1, max(1, len(spans) - 1)))))
    return make_document(fixed), readalong(spans, joins=[j for j in joins if j < len(spans)])


@given(items_and_books())
def test_each_items_chunk_is_where_a_capture_with_its_anchor_shows(
    case: tuple[Document, ReadAlong],
) -> None:
    document, data = case
    sentences = sentence_map(document, data)
    found = item_sentences(sentences, range(len(document.blocks)))
    for block, item in found.items():
        assert document.blocks[block].is_placeholder
        capture = Capture("0" * 16, CaptureType.QUOTE, "t", "", item.anchor)
        (placed,) = place([capture], sentences)
        assert (placed.chunk, placed.placement) == (item.chunk, "found")
        assert sentences.first(item.opens) == item.opens
        assert item.anchor.block == sentences.spans[item.opens].block
        assert item.anchor.start == sentences.spans[item.opens].start
    anchors = [(i.anchor.block, i.anchor.start) for i in found.values()]
    assert len(anchors) == len(set(anchors))


# ---- the corpus: a figure's capture names it ----------------------------------------------


def corpus_book(name: str) -> tuple[Document, ReadAlong]:
    """A corpus paper and a read-along of it made with the default settings, one chunk per
    utterance, as the audio job cuts them (as `test_web_strip.corpus_view`)."""
    document = build_document(extract_pdf(CORPUS / "papers" / name))
    settings = JobSettings()
    script = prepare_script(document, settings)
    chunks: list[ChunkTimes] = []
    chapters: list[ChapterTimes] = []
    for chapter in script.chapters:
        said = [u for u in chapter.utterances if not u.pause]
        if not chapter.selected or not said:
            continue
        first = len(chunks)
        for n, utterance in enumerate(said, start=first):
            joins = utterance.continues and n > first
            chunks.append(ChunkTimes(len(chapters), float(n), n + 0.5, utterance.span, joins))
        times = ChapterTimes(chapter.chapter.title, None, float(first), float(len(chunks)), first)
        chapters.append(times)
    data = ReadAlong(24000, float(len(chunks)), "Book.m4b", tuple(chapters), tuple(chunks))
    return document, data


def test_each_figure_of_the_jones_paper_is_anchored_at_its_label_and_words() -> None:
    document, data = corpus_book("arxiv2021-jones-scaling-laws.pdf")
    figures = [n for n, b in enumerate(document.blocks) if b.kind is BlockKind.FIGURE]
    labels = {b.describes: b.label for b in document.blocks if b.describes is not None}
    found = item_sentences(sentence_map(document, data), figures)
    assert len(figures) == 10
    assert sorted(found) == figures
    for figure in figures:
        anchor = found[figure].anchor
        label = labels[figure]
        assert anchor.text.startswith(label), anchor.text
        rest = anchor.text[len(label) :]
        assert sum(char.isalpha() for char in rest) > 10, anchor.text
        # the label stood alone: the capture shows at the next sentence, opening at the label's
        assert found[figure].opens < found[figure].chunk
