"""The read-along player's data and routes (#78, OU-02; D-294 to D-303).

Part one builds the page's view from hand-made documents and read-along data; part two
runs a real audio job with the fake voice and real ffmpeg (a few seconds, allowed in the
fast tier) and checks the page, the audiobook file route and the path checks (D-295).
"""

from __future__ import annotations

import dataclasses
import errno
import hashlib
import html
import itertools
import json
import os
import re
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from audio_fakes import FakeVoice
from epub_maker import make_epub
from hypothesis import given
from hypothesis import strategies as st
from pdf_maker import Rect, Text, make_pdf
from pdf_maker import width as pdf_width
from web_helpers import (
    book_folder,
    events,
    make_config,
    offline,  # noqa: F401 - fixture
    paper_bytes,
    program,
    upload,
)

from sci2audio import __version__
from sci2audio.app import JobRunner
from sci2audio.app.audiobook import (
    RACY_NS,
    AudioRecord,
    Disk,
    FileMemory,
    Made,
    PlayerError,
    audio_record_of,
    bare_name,
)
from sci2audio.app.sentences import sentence_starts
from sci2audio.core import (
    Block,
    BlockKind,
    Box,
    Document,
    Edit,
    EditKind,
    Page,
    PageMarker,
    Part,
    Section,
    Span,
    TextLine,
    TextRun,
)
from sci2audio.extraction import extract_epub, extract_pdf
from sci2audio.layout import build_document
from sci2audio.output import ReadAlong
from sci2audio.output.readalong import ChapterTimes, ChunkTimes, to_json
from sci2audio.testing.documents import make_document
from sci2audio.textprep import (
    BUILT_IN_STEPS,
    DEFAULT_SWITCHED_OFF,
    Category,
    Stage,
    StepContext,
    TextStep,
    unspoken,
)
from sci2audio.voices import EngineError
from sci2audio.web import audiobook, create_app, player
from sci2audio.web.i18n import strings
from sci2audio.web.library import ABOUT, About, write_about
from sci2audio.web.player import (
    MAX_INDENT,
    build_view,
    indented,
    joined_hyphens,
    shown,
)
from sci2audio.web.project import PROJECT
from sci2audio.web.security import PERMISSIONS_POLICY

# ---- the view, from hand-made data ------------------------------------------------------


def record(**changes: Any) -> AudioRecord:
    values: dict[str, Any] = {
        "voice": "af_heart",
        "switched_off": frozenset({"footnote-texts"}),
        "duration": 10.0,
        "chunks": 0,
        "m4b": "Book.m4b",
        "mp3s": ("Book - 01 One.mp3",),
        "readalong": "Book.readalong.json",
    }
    values.update(changes)
    return AudioRecord(**values)


def readalong(
    spans: Sequence[tuple[int, int, int]],
    chapters: Sequence[tuple[str, int]] = (("One", 0),),
    chapter_of: Sequence[int] | None = None,
    joins: Sequence[int] = (),
) -> ReadAlong:
    """Chunks one second apart; `chapters` as (title, first chunk); the chunks numbered in
    `joins` go on with the sentence of the chunk before them (#480)."""
    owners = list(chapter_of) if chapter_of is not None else [0] * len(spans)
    chunks = tuple(
        ChunkTimes(owners[n], float(n), n + 0.5, Span(*span), n in joins)
        for n, span in enumerate(spans)
    )
    times = tuple(
        ChapterTimes(title, f"Book - {n + 1:02d} {title}.mp3", float(first), 99.0, first)
        for n, (title, first) in enumerate(chapters)
    )
    return ReadAlong(24000, float(len(spans)), "Book.m4b", times, chunks)


def on_pages(document: Document, pages: Sequence[int], labels: Sequence[str] = ()) -> Document:
    """The document with block n's lines on page `pages[n]`."""
    lines: dict[int, list[Any]] = {}
    items = {line.id: line for line in document.content.pages[0].lines}
    for number, block in enumerate(document.blocks):
        for part in block.parts:
            lines.setdefault(pages[number], []).append(items[part.item])
    count = max(pages)
    content = dataclasses.replace(
        document.content,
        pages=tuple(Page(n, tuple(lines.get(n, ()))) for n in range(1, count + 1)),
    )
    return dataclasses.replace(document, content=content, page_labels=tuple(labels))


def texts(view: player.PlayerView) -> list[str]:
    out = []
    for chapter in view.chapters:
        blocks = ([chapter.title_block] if chapter.title_block else []) + chapter.blocks
        out += ["".join(p.text for p in b.pieces) or b.notice for b in blocks]
    return out


def test_every_chunk_is_one_element_around_exactly_its_text() -> None:
    document = make_document(
        [("heading", "1 One"), ("paragraph", "First sentence. Second (Smith 2020) one.")]
    )
    data = readalong([(0, 0, 5), (1, 0, 15), (1, 16, 40)])
    view = build_view(document, record(chunks=3), data)
    (chapter,) = view.chapters
    assert chapter.title_block is not None
    assert chapter.title_block.heading == 2
    pieces = chapter.blocks[0].pieces
    assert [(p.text, p.element, p.chunk) for p in pieces] == [
        ("First sentence.", "s1", 1),
        (" ", None, None),
        ("Second (Smith 2020) one.", "s2", 2),
    ]
    assert [c[3] for c in view.chunks] == ["s0", "s1", "s2"]
    assert view.mode == "mp3"
    data = view.data("0123456789abcdef")
    assert data["document"] == "0123456789abcdef"
    assert data["chapters"][0]["file"] == "Book - 01 One.mp3"


CUT = "Before it. A long sentence, cut at its comma, and once more here. After it."


def test_the_pieces_of_a_cut_sentence_are_one_element() -> None:
    """#480 (D-730): the pieces of one cut sentence are one element on the page, with the
    text between them; each piece stays its own chunk with its own times."""
    document = make_document([("paragraph", CUT)])
    spans = [(0, 0, 10), (0, 11, 27), (0, 28, 45), (0, 46, 65), (0, 66, 75)]
    view = build_view(document, record(chunks=5), readalong(spans, joins=(2, 3)))
    pieces = view.chapters[0].blocks[0].pieces
    assert [(p.text, p.element, p.chunk) for p in pieces] == [
        ("Before it.", "s0", 0),
        (" ", None, None),
        ("A long sentence, cut at its comma, and once more here.", "s1", 1),
        (" ", None, None),
        ("After it.", "s4", 4),
    ]
    assert [c[3] for c in view.chunks] == ["s0", "s1", "s1", "s1", "s4"]
    assert [c[:2] for c in view.chunks] == [(float(n), n + 0.5) for n in range(5)]
    # the player steps by sentence: each chunk's sentence, by its first piece
    assert view.data("d")["sentences"] == [0, 1, 1, 1, 4]
    assert [list(c) for c in view.chunks] == view.data("d")["chunks"]
    # an audiobook made before #480 has no joins: one element per piece, as before
    old = build_view(document, record(chunks=5), readalong(spans))
    assert [c[3] for c in old.chunks] == ["s0", "s1", "s2", "s3", "s4"]
    assert old.data("d")["sentences"] == [0, 1, 2, 3, 4]
    assert [p.text for p in old.chapters[0].blocks[0].pieces if p.element] == [
        "Before it.",
        "A long sentence,",
        "cut at its comma,",
        "and once more here.",
        "After it.",
    ]


def test_a_join_never_crosses_a_block_or_follows_an_empty_span() -> None:
    """A `joins` the page can't follow (a hand-made or broken file) starts a sentence."""
    document = make_document([("paragraph", "One, two."), ("paragraph", "Three, four.")])
    # chunk 2 says it joins chunk 1, which lies in the block before
    data = readalong([(0, 0, 4), (0, 5, 9), (1, 0, 6), (1, 7, 12)], joins=(1, 2, 3))
    view = build_view(document, record(chunks=4), data)
    assert [c[3] for c in view.chunks] == ["s0", "s0", "s2", "s2"]
    # chunk 2 joins chunk 1, whose span is empty (a pause or a notice read at a point)
    document = make_document([("paragraph", "One two, three four.")])
    data = readalong([(0, 0, 8), (0, 8, 8), (0, 9, 20)], joins=(2,))
    view = build_view(document, record(chunks=3), data)
    assert [c[3] for c in view.chunks] == ["s0", "s0", "s2"]
    assert view.sentences == [0, 1, 2]


def test_a_join_follows_only_the_chunk_the_page_draws_just_before_it() -> None:
    """A hand-made file whose chunk order is not the text's: chunk 2 says it joins chunk 1,
    but chunk 0's words stand between them. The page, the markers and the player group the
    chunks by one rule (`sentence_starts`), so none of them joins these."""
    document = make_document([("paragraph", "One, two, three.")])
    data = readalong([(0, 5, 9), (0, 0, 4), (0, 10, 16)], joins=(2,))
    view = build_view(document, record(chunks=3), data)
    assert [c[3] for c in view.chunks] == ["s0", "s1", "s2"]
    assert sentence_starts(data, document) == view.sentences == [0, 1, 2]
    # chunk 1 overlaps chunk 0, so the page skips it (it shares chunk 0's element) and draws
    # chunk 2 right after chunk 0: chunk 2's join to chunk 1 can't be shown, and is ignored
    document = make_document([("paragraph", "One two three, four five six.")])
    data = readalong([(0, 0, 13), (0, 4, 9), (0, 14, 29)], joins=(2,))
    view = build_view(document, record(chunks=3), data)
    assert [c[3] for c in view.chunks] == ["s0", "s0", "s2"]
    assert sentence_starts(data, document) == view.sentences == [0, 1, 2]
    # in text order, the same join is followed
    document = make_document([("paragraph", "One, two, three.")])
    data = readalong([(0, 0, 4), (0, 5, 9), (0, 10, 16)], joins=(2,))
    view = build_view(document, record(chunks=3), data)
    assert [c[3] for c in view.chunks] == ["s0", "s1", "s1"]
    assert sentence_starts(data, document) == view.sentences == [0, 1, 1]


def test_an_old_chunk_with_nothing_to_speak_is_never_a_sentence() -> None:
    """#652 (4): a read-along made before the fix has a chunk for a block of only "-" and
    one for a dash after a question. The page draws no sentence for them, never makes the
    block the read element, and they are pieces of the sentence before them, so Previous,
    Next and the highlight step over them as over an empty span."""
    document = make_document(
        [
            ("paragraph", "- First item?"),
            ("paragraph", "-"),
            ("paragraph", "Second item? \u2013"),
            ("paragraph", "Third item."),
        ]
    )
    data = readalong([(0, 0, 13), (1, 0, 1), (2, 0, 12), (2, 13, 14), (3, 0, 11)])
    view = build_view(document, record(chunks=5), data)
    assert [c[3] for c in view.chunks] == ["s0", "s0", "s2", "s2", "s4"]
    assert sentence_starts(data, document) == view.sentences == [0, 0, 2, 2, 4]
    dash = view.chapters[0].blocks[1]
    assert not dash.read
    assert dash.element is None
    assert [p.element for p in dash.pieces] == [None]
    assert [p.text for p in view.chapters[0].blocks[2].pieces if p.element] == ["Second item?"]


def test_a_chunk_with_nothing_to_speak_that_opens_a_chapter_leads_the_sentence_after_it() -> None:
    """#652 (4): with no sentence before it in its chapter, the chunk goes with the sentence
    after it; a sentence of another chapter is never its sentence."""
    document = make_document(
        [("paragraph", "One."), ("paragraph", "\u2022"), ("paragraph", "Two.")],
        sections=[Section("One", 1, 0, 1), Section("Two", 1, 1, 3)],
    )
    data = readalong([(0, 0, 4), (1, 0, 1), (2, 0, 4)], (("One", 0), ("Two", 1)), [0, 1, 1])
    view = build_view(document, record(chunks=3), data)
    assert [c[3] for c in view.chunks] == ["s0", "s2", "s2"]
    assert sentence_starts(data, document) == view.sentences == [0, 1, 1]
    # a run of them opens the chapter (#652): all lead the sentence after them, so
    # Next from "One." goes to the run's start and never to a chunk with no element
    document = make_document(
        [("paragraph", "One."), ("paragraph", "-"), ("paragraph", "\u2022"), ("paragraph", "Two.")],
        sections=[Section("One", 1, 0, 1), Section("Two", 1, 1, 4)],
    )
    data = readalong(
        [(0, 0, 4), (1, 0, 1), (2, 0, 1), (3, 0, 4)], (("One", 0), ("Two", 1)), [0, 1, 1, 1]
    )
    view = build_view(document, record(chunks=4), data)
    assert [c[3] for c in view.chunks] == ["s0", "s3", "s3", "s3"]
    assert sentence_starts(data, document) == view.sentences == [0, 1, 1, 1]
    # in one block: the bullet before the item's words
    document = make_document([("paragraph", "\u2022\nItem one.")])
    data = readalong([(0, 0, 1), (0, 2, 11)])
    view = build_view(document, record(chunks=2), data)
    assert [c[3] for c in view.chunks] == ["s1", "s1"]
    assert sentence_starts(data, document) == view.sentences == [0, 0]


@pytest.mark.parametrize(
    ("blocks", "spans"),
    [
        # the marker opens the item's block, after a sentence of another block
        (["Intro.", "•\nItem one."], [(0, 0, 6), (1, 0, 1), (1, 2, 11)]),
        # the marker stands between two sentences of one block
        (["Intro. • Item one."], [(0, 0, 6), (0, 7, 8), (0, 9, 18)]),
    ],
)
def test_a_marker_in_mid_chapter_belongs_to_the_item_it_leads(
    blocks: list[str], spans: list[tuple[int, int, int]]
) -> None:
    """#869: a silent chunk followed in its block by the sentence it opens leads that
    sentence (the cutter's rule since #855), for the highlight and for Previous, Next and
    the markers alike: it is never highlighted with one sentence and counted with another."""
    document = make_document([("paragraph", text) for text in blocks])
    data = readalong(spans)
    view = build_view(document, record(chunks=3), data)
    assert [c[3] for c in view.chunks] == ["s0", "s2", "s2"]
    assert sentence_starts(data, document) == view.sentences == [0, 1, 1]
    assert [p.text for b in view.chapters[0].blocks for p in b.pieces if p.element] == [
        "Intro.",
        "Item one.",
    ]


def test_a_marker_never_leads_a_sentence_of_the_next_chapter() -> None:
    """#869: a hand-made or broken file puts the words after a marker in the next chapter,
    though they share its block. A sentence never runs across chapters, so the marker
    stays a piece of the sentence before it, with that sentence's element."""
    document = make_document([("paragraph", "Intro. • Item one.")])
    data = readalong([(0, 0, 6), (0, 7, 8), (0, 9, 18)], (("One", 0), ("Two", 2)), [0, 0, 1])
    assert sentence_starts(data, document) == [0, 0, 2]
    view = build_view(document, record(chunks=3), data)
    assert [c[3] for c in view.chunks] == ["s0", "s0", "s2"]
    assert view.sentences == [0, 0, 2]


def test_a_notice_read_for_printed_brackets_is_still_a_sentence() -> None:
    """#652: a placeholder's chunk reads its notice, so printed text of only brackets in a
    code block is no chunk with nothing to speak."""
    document = make_document([("paragraph", "Run this:"), ("code", "{ }")])
    data = readalong([(0, 0, 9), (1, 0, 3)])
    view = build_view(document, record(chunks=2), data)
    assert [c[3] for c in view.chunks] == ["s0", "b1"]
    assert sentence_starts(data, document) == view.sentences == [0, 1]


def test_an_empty_span_belongs_to_the_sentence_before_it_or_its_block() -> None:
    document = make_document([("paragraph", "Long one. Then"), ("figure", "")])
    data = readalong([(0, 0, 9), (0, 9, 9), (1, 0, 0)])
    view = build_view(
        document, record(chunks=3, switched_off=frozenset({"tables-and-figures"})), data
    )
    assert [c[3] for c in view.chunks] == ["s0", "s0", "b1"]
    figure = view.chapters[0].blocks[1]
    assert figure.element == "b1"
    assert figure.chunk == 2
    assert figure.read


def test_furniture_is_left_out_and_printed_pages_are_marked() -> None:
    document = make_document(
        [
            ("paragraph", "On page one."),
            ("furniture", "39"),
            ("paragraph", "On page two."),
            ("paragraph", "Still page two."),
        ]
    )
    document = on_pages(document, [1, 1, 2, 2], ["38", "39"])
    data = readalong([(0, 0, 12), (2, 0, 12), (3, 0, 15)])
    view = build_view(document, record(chunks=3), data)
    blocks = view.chapters[0].blocks
    assert [b.index for b in blocks] == [0, 2, 3]
    assert [b.page for b in blocks] == ["38", "39", ""]


def test_pages_without_a_printed_label_use_the_page_number() -> None:
    document = on_pages(make_document([("paragraph", "A."), ("paragraph", "B.")]), [1, 2])
    view = build_view(document, record(chunks=2), readalong([(0, 0, 2), (1, 0, 2)]))
    assert [b.page for b in view.chapters[0].blocks] == ["1", "2"]


def test_a_placeholder_shows_the_notice_the_audiobook_reads() -> None:
    blocks = [
        ("paragraph", "See the table."),
        ("table", "a b\n1 2"),
        Block(BlockKind.CAPTION, "Table 2: Results.", describes=1, label="Table 2"),
        Block(BlockKind.FORMULA, "x = y (3)", label="3"),
    ]
    document = make_document(blocks)
    data = readalong([(0, 0, 14), (1, 0, 7), (2, 0, 17), (3, 0, 9)])
    view = build_view(document, record(chunks=4), data)
    table, caption, formula = view.chapters[0].blocks[1:]
    assert table.notice == "Table 2 is skipped."
    assert table.printed == "a b 1 2"
    assert table.element == "b1"
    assert view.chunks[1][3] == "b1"
    assert caption.notice == ""
    assert caption.pieces[0].element == "s2"
    assert formula.notice.startswith("Formula 3")
    # switched off, the formula was read as printed: its text is the sentence
    off = build_view(document, record(chunks=4, switched_off=frozenset({"formulas"})), data)
    formula = off.chapters[0].blocks[3]
    assert formula.notice == ""
    assert formula.pieces[0].text == "x = y (3)"


def test_a_code_block_shows_its_notice_and_its_code_with_its_line_breaks() -> None:
    """#280, D-546: the notice is the sentence; the code is shown open, line breaks kept."""
    code = 'import seaborn as sns\ng = sns.relplot(\ng.savefig("paper_demo.pdf")'
    document = make_document([("paragraph", "Run this:"), ("code", code)])
    data = readalong([(0, 0, 9), (1, 0, len(code))])
    view = build_view(document, record(chunks=2), data)
    block = view.chapters[0].blocks[1]
    assert (block.notice, block.code, block.printed) == ("A code block is skipped.", code, "")
    assert block.element == "b1"
    assert view.chunks[1][3] == "b1"
    off = build_view(document, record(chunks=2, switched_off=frozenset({"code"})), data)
    block = off.chapters[0].blocks[1]
    assert (block.notice, block.code) == ("", "")
    assert block.pieces[0].text == " ".join(code.split("\n"))


CHAR = 5.25  # points: one character of a 10 point typewriter font


def boxed(document: Document, indents: Sequence[int], left: float = 166.86) -> Document:
    """The document with a box for each line of page 1, `indents[k]` characters in for its
    k-th line, one line pitch apart, as a PDF gives them."""
    page = document.content.pages[0]
    lines = tuple(
        dataclasses.replace(
            line,
            box=Box(
                left + CHAR * indent,
                100 + 12 * k,
                left + CHAR * (indent + len(line.text)),
                110 + 12 * k,
            ),
        )
        for k, (line, indent) in enumerate(zip(page.lines, indents, strict=True))
    )
    content = dataclasses.replace(document.content, pages=(dataclasses.replace(page, lines=lines),))
    return dataclasses.replace(document, content=content)


SEABORN = ["g = sns.relplot(", 'data=fmri, kind="line",', 'x="timepoint", y="signal",', ")"]


def test_a_pdf_code_block_is_shown_with_its_printed_indent() -> None:
    """#282: a PDF line holds no leading spaces; the view indents each line by its left
    edge against the block's leftmost line, in characters of the font. The block's text,
    and so the script, stays as printed."""
    code = "\n".join(SEABORN)
    document = boxed(make_document([("code", code)]), [0, 4, 4, 0])
    view = build_view(document, record(chunks=1), readalong([(0, 0, len(code))]))
    shown_code = view.chapters[0].blocks[0].code
    assert shown_code.split("\n") == [
        "g = sns.relplot(",
        '    data=fmri, kind="line",',
        '    x="timepoint", y="signal",',
        ")",
    ]
    assert document.blocks[0].text == code


def test_a_code_block_without_line_boxes_keeps_its_own_spaces() -> None:
    """EPUB, Markdown and text code: its text holds its indent already."""
    code = "def f():\n    return 1"
    document = make_document([("code", code)])
    view = build_view(document, record(chunks=1), readalong([(0, 0, len(code))]))
    assert view.chapters[0].blocks[0].code == code


def test_the_indent_is_measured_on_each_page_and_capped() -> None:
    """A listing over a page break (#283) is measured against its leftmost line on each
    page (odd and even pages have other margins); a line is never drawn more than
    `MAX_INDENT` characters in."""
    block = Block(
        BlockKind.CODE,
        "a(\nb\nc(\nd\ne",
        tuple(Part(f"l{k}", start) for k, start in enumerate([0, 3, 5, 8, 10])),
    )
    lefts = [(1, 100.0), (1, 110.5), (2, 60.0), (2, 70.5), (2, 60.0 + CHAR * 90)]
    texts = ["a(", "b", "c(", "d", "e"]
    lines = {
        f"l{k}": (page, TextLine(f"l{k}", (TextRun(text),), Box(x0, 0, x0 + CHAR * len(text), 10)))
        for k, ((page, x0), text) in enumerate(zip(lefts, texts, strict=True))
    }
    assert indented(block, lines).split("\n") == ["a(", "  b", "c(", "  d", " " * MAX_INDENT + "e"]


def _line(key: str, text: str, x0: float, width: float | None = None) -> TextLine:
    return TextLine(key, (TextRun(text),), Box(x0, 0, x0 + (width or CHAR * len(text)), 10))


def _body(page: int, left: float, count: int = 5) -> list[TextLine]:
    """Running text on a page, its column `left` points from the page's edge."""
    return [_line(f"p{page}-{k}", "Running text.", left, width=400) for k in range(count)]


def test_a_later_page_part_of_only_indented_lines_keeps_its_indent() -> None:
    """#612: a listing's part on a later page made only of indented lines is measured
    against the first page's leftmost line, shifted by the two pages' text-column edges
    (here page 2's column stands 18 points further right), not drawn flush."""
    block = Block(
        BlockKind.CODE, "\n".join(SEABORN[:3]), (Part("a", 0), Part("b", 17), Part("c", 41))
    )
    code = {
        "a": (1, _line("a", SEABORN[0], 72.0)),
        "b": (2, _line("b", SEABORN[1], 90.0 + 4 * CHAR)),
        "c": (2, _line("c", SEABORN[2], 90.0 + 4 * CHAR)),
    }
    pages = {
        1: [*_body(1, 72.0), code["a"][1]],
        2: [code["b"][1], code["c"][1], *_body(2, 90.0)],
    }
    assert indented(block, code, pages).split("\n") == [
        SEABORN[0],
        "    " + SEABORN[1],
        "    " + SEABORN[2],
    ]
    assert block.text == "\n".join(SEABORN[:3])  # the text, and so the script, as printed


def test_a_later_page_part_is_never_measured_right_of_its_own_leftmost_line() -> None:
    """#612: where the column edges would put the reference right of the part's leftmost
    line, that line is the reference: no line is drawn left of the block's edge. Page 1's
    code stands 10 points right of its column (72), page 2's flush with its column (90),
    so the shifted reference (100) lies right of page 2's leftmost code line (90)."""
    block = Block(BlockKind.CODE, "f(\nx\ny", (Part("a", 0), Part("b", 3), Part("c", 5)))
    code = {
        "a": (1, _line("a", "f(", 82.0)),
        "b": (2, _line("b", "x", 90.0 + 2 * CHAR)),
        "c": (2, _line("c", "y", 90.0)),
    }
    pages = {1: [*_body(1, 72.0), code["a"][1]], 2: [code["b"][1], code["c"][1], *_body(2, 90.0)]}
    assert indented(block, code, pages).split("\n") == ["f(", "  x", "y"]


def test_one_line_set_wider_does_not_change_the_character_width() -> None:
    """The width is the median over the block's lines: one line whose box is wider than
    its letters (a wide glyph, a box padded by the PDF) leaves the others' indent."""
    block = Block(BlockKind.CODE, "f(\nx\ny", (Part("a", 0), Part("b", 3), Part("c", 5)))
    boxes = {"a": (0.0, "f(", 2), "b": (4 * CHAR, "x", 1), "c": (0.0, "y", 4)}
    lines = {
        key: (1, TextLine(key, (TextRun(text),), Box(x0, 0, x0 + CHAR * chars, 10)))
        for key, (x0, text, chars) in boxes.items()
    }
    assert indented(block, lines).split("\n") == ["f(", "    x", "y"]


def test_seaborn_shows_its_four_argument_lines_indented() -> None:
    """AC-282.2: the seaborn paper's listing on page 2, as the corpus PDF prints it."""
    paper = (
        Path(__file__).resolve().parents[1] / "corpus" / "papers" / "joss2021-waskom-seaborn.pdf"
    )
    document = build_document(extract_pdf(paper))
    (block,) = [b for b in document.blocks if b.kind is BlockKind.CODE]
    shown_lines = indented(block, player._code_lines(document)).split("\n")
    assert [line for line in shown_lines if line.startswith(" ")] == [
        '    data=fmri, kind="line",',
        '    x="timepoint", y="signal",',
        '    hue="event", style="event", col="region",',
        "    height=3.5, aspect=.8,",
    ]
    assert [line.strip() for line in shown_lines] == block.text.split("\n")


def test_chapters_not_in_the_audiobook_are_not_shown() -> None:
    document = make_document(
        [
            ("heading", "Intro"),
            ("paragraph", "Text."),
            ("heading", "References"),
            ("paragraph", "R."),
        ],
        sections=(Section("Intro", 1, 0, 2), Section("References", 1, 2, 4)),
    )
    view = build_view(document, record(chunks=2), readalong([(0, 0, 5), (1, 0, 5)]))
    assert [c.title for c in view.chapters] == ["One"]  # and nothing names the others (#472)
    assert not hasattr(view, "left_out")


def test_heading_levels_follow_the_sections() -> None:
    document = make_document(
        [("heading", "1 A"), ("heading", "1.1 B"), ("paragraph", "x."), ("heading", "Loose")],
        sections=(Section("1 A", 1, 0, 4, (Section("1.1 B", 2, 1, 4),)),),
    )
    data = readalong([(0, 0, 3), (1, 0, 5), (2, 0, 2), (3, 0, 5)])
    view = build_view(document, record(chunks=4), data)
    chapter = view.chapters[0]
    assert chapter.title_block is not None
    assert chapter.title_block.heading == 2
    assert [b.heading for b in chapter.blocks] == [3, 0, 4]


class _Mover(TextStep):
    """Reads block 3 (a footnote) at position 10 of block 1 (#213)."""

    id = "places"
    languages = ("*",)
    category = Category.FOOTNOTES
    stage = Stage.MOVE

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        to = Span(1, 10, 10)
        return [Edit(Span(3, 0, 9), EditKind.MOVE, "read at its mark", self.id, to=to)]


def test_a_moved_footnote_shows_after_the_block_it_is_read_in() -> None:
    """#213 (plan Q8): the note shows where the voice reads it, in the mark's chapter; the
    page it starts is marked on the next block printed there."""
    document = make_document(
        [
            ("heading", "1 One"),
            ("paragraph", "It works.1 It holds."),
            ("heading", "2 Two"),
            Block(BlockKind.FOOTNOTE, "1 A note.", label="1"),
            ("paragraph", "More."),
        ],
        sections=[Section("1 One", 1, 0, 2), Section("2 Two", 1, 2, 5)],
    )
    document = on_pages(document, [1, 1, 1, 2, 2])
    spans = [(0, 0, 5), (1, 0, 9), (3, 0, 9), (1, 11, 20), (2, 0, 5), (4, 0, 5)]
    data = readalong(spans, (("One", 0), ("Two", 4)), [0, 0, 0, 0, 1, 1])
    steps = [*BUILT_IN_STEPS, _Mover()]
    view = build_view(document, record(chunks=6), data, steps)
    one, two = view.chapters
    assert [b.index for b in one.blocks] == [1, 3]
    assert [b.index for b in two.blocks] == [4]
    assert [(b.page, b.heading) for b in one.blocks] == [("", 0), ("", 0)]
    assert two.blocks[0].page == "2"  # the note no longer starts page 2: the next block does
    assert [c[3] for c in view.chunks] == ["s0", "s1", "s2", "s3", "s4", "s5"]
    assert texts(view) == ["1 One", "It works.1 It holds.", "1 A note.", "2 Two", "More."]
    # without the move, the note stays where it is printed
    plain = build_view(document, record(chunks=6), data)
    assert [b.index for b in plain.chapters[1].blocks] == [3, 4]


def test_an_audiobook_read_with_notes_where_printed_shows_them_there() -> None:
    """The page is built by today's steps, the audio may be older. A read-along
    that reads the note where it is printed (before #213) shows it there, in its printed
    chapter, although today's steps would move it."""
    document = make_document(
        [
            ("heading", "1 One"),
            ("paragraph", "It works.1 It holds."),
            ("heading", "2 Two"),
            Block(BlockKind.FOOTNOTE, "1 A note.", label="1"),
            ("paragraph", "More."),
        ],
        sections=[Section("1 One", 1, 0, 2), Section("2 Two", 1, 2, 5)],
    )
    document = on_pages(document, [1, 1, 1, 2, 2])
    spans = [(0, 0, 5), (1, 0, 9), (1, 11, 20), (2, 0, 5), (3, 0, 9), (4, 0, 5)]
    data = readalong(spans, (("One", 0), ("Two", 3)), [0, 0, 0, 1, 1, 1])
    view = build_view(document, record(chunks=6), data, [*BUILT_IN_STEPS, _Mover()])
    one, two = view.chapters
    assert [b.index for b in one.blocks] == [1]
    assert [b.index for b in two.blocks] == [3, 4]
    assert two.blocks[0].page == "2"
    assert [c[3] for c in view.chunks] == ["s0", "s1", "s2", "s3", "s4", "s5"]


class _ToTheStart(TextStep):
    """Reads block 1 (a footnote) at the start of block 2, the next chapter's heading."""

    id = "places"
    languages = ("*",)
    category = Category.FOOTNOTES
    stage = Stage.MOVE

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        return [Edit(Span(1, 0, 9), EditKind.MOVE, "test", self.id, to=Span(2, 0, 0))]


def test_a_chapter_that_starts_with_a_moved_block_is_the_chapter_it_is_read_in() -> None:
    """The chapter is found from where its first piece is read, not from where
    that piece is printed."""
    document = make_document(
        [
            ("heading", "1 One"),
            Block(BlockKind.FOOTNOTE, "1 A note.", label="1"),
            ("heading", "2 Two"),
            ("paragraph", "More."),
        ],
        sections=[Section("1 One", 1, 0, 2), Section("2 Two", 1, 2, 4)],
    )
    spans = [(0, 0, 5), (1, 0, 9), (2, 0, 5), (3, 0, 5)]
    data = readalong(spans, (("One", 0), ("Two", 1)), [0, 1, 1, 1])
    view = build_view(document, record(chunks=4), data, [*BUILT_IN_STEPS, _ToTheStart()])
    one, two = view.chapters
    assert (one.title_block and one.title_block.index, [b.index for b in one.blocks]) == (0, [])
    assert two.title_block is not None
    assert (two.title_block.index, [b.index for b in two.blocks]) == (2, [1, 3])


class _Together(TextStep):
    """Reads the footnotes `notes` at one position `to`."""

    id = "places"
    languages = ("*",)
    category = Category.FOOTNOTES
    stage = Stage.MOVE

    def __init__(self, notes: Sequence[int], to: Span) -> None:
        self.notes, self.to = notes, to

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        return [Edit(Span(n, 0, 9), EditKind.MOVE, "test", self.id, to=self.to) for n in self.notes]


def _notes_paper(notes: int) -> Document:
    """Chapter One: a heading and "It works.1 It holds."; chapter Two: a heading, `notes`
    footnotes printed together and "More."."""
    blocks: list = [
        ("heading", "1 One"),
        ("paragraph", "It works.1 It holds."),
        ("heading", "2 Two"),
    ]
    blocks += [Block(BlockKind.FOOTNOTE, f"{n} A note.", label=str(n)) for n in range(1, notes + 1)]
    blocks.append(("paragraph", "More."))
    return make_document(
        blocks, sections=[Section("1 One", 1, 0, 2), Section("2 Two", 1, 2, 4 + notes)]
    )


@pytest.mark.parametrize("notes", [2, 3])
@pytest.mark.parametrize("at", [10, 0], ids=["mid-block", "at-the-start"])
def test_notes_read_together_at_one_position_all_show_where_they_are_read(
    notes: int, at: int
) -> None:
    """The voice reads the target, note 1, note 2, ..., the rest of the target;
    every note of that stretch is shown in the target's chapter, after the target."""
    document = _notes_paper(notes)
    moved = list(range(3, 3 + notes))
    head = [(1, 0, 9)] if at else []
    tail = [(1, 11, 20)] if at else [(1, 0, 20)]
    spans = [(0, 0, 5), *head, *[(n, 0, 9) for n in moved], *tail, (2, 0, 5), (3 + notes, 0, 5)]
    two = len(spans) - 2
    data = readalong(spans, (("One", 0), ("Two", two)), [0] * two + [1, 1])
    steps = [*BUILT_IN_STEPS, _Together(moved, Span(1, at, at))]
    view = build_view(document, record(chunks=len(spans)), data, steps)
    one, two_view = view.chapters
    assert [b.index for b in one.blocks] == [1, *moved]
    assert [b.index for b in two_view.blocks] == [3 + notes]


def test_notes_printed_together_and_read_there_stay_where_printed() -> None:
    """An old-style read-along reads two notes together where they are printed,
    under a heading that does not hold their marks: they stay there."""
    document = _notes_paper(2)
    spans = [(0, 0, 5), (1, 0, 20), (2, 0, 5), (3, 0, 9), (4, 0, 9), (5, 0, 5)]
    data = readalong(spans, (("One", 0), ("Two", 2)), [0, 0, 1, 1, 1, 1])
    steps = [*BUILT_IN_STEPS, _Together([3, 4], Span(1, 10, 10))]
    view = build_view(document, record(chunks=6), data, steps)
    assert [[b.index for b in c.blocks] for c in view.chapters] == [[1], [3, 4, 5]]


def test_a_block_with_nothing_read_says_so() -> None:
    document = make_document([("paragraph", "Read."), ("paragraph", "Removed by a step.")])
    view = build_view(document, record(chunks=1), readalong([(0, 0, 5)]))
    removed = view.chapters[0].blocks[1]
    assert not removed.read
    assert removed.pieces[0].text == "Removed by a step."


def test_a_span_outside_its_block_is_refused() -> None:
    document = make_document([("paragraph", "Short.")])
    with pytest.raises(PlayerError) as caught:
        build_view(document, record(chunks=1), readalong([(0, 0, 60)]))
    assert caught.value.key == "listen.mismatch"
    with pytest.raises(PlayerError):
        build_view(document, record(chunks=1), readalong([(4, 0, 1)]))


def test_line_breaks_show_as_spaces_and_hyphenated_words_join() -> None:
    assert shown("exam-\nple and\nmore") == "exam-ple and more"
    assert shown("exam-\nple and\nmore", joined=frozenset({4})) == "example and more"
    assert (
        shown("exam-\nple", 0, 5, frozenset({4})) + shown("exam-\nple", 5, None, {4}) == "example"
    )


def test_a_word_the_hyphen_step_joined_shows_joined_and_a_kept_hyphen_as_printed() -> None:
    """#286: the read-along shows what the line-end-hyphens step decided, as the voice reads
    it ("contributing"), and keeps a hyphen the step kept ("COVID-19"), also when a
    sentence's piece ends between the hyphen and the line break."""
    text = "asking questions, and con-\ntributing code during COVID-\n19."
    document = make_document([("paragraph", text)])
    cut = text.index("-") + 1  # one piece ends right after the joined word's hyphen
    data = readalong([(0, 0, cut), (0, cut, len(text))])
    view = build_view(document, record(chunks=2), data)
    pieces = [p.text for p in view.chapters[0].blocks[0].pieces]
    assert pieces == ["asking questions, and con", "tributing code during COVID-19."]
    # what the step removed: the joined word's hyphen and line break, and the kept one's
    # line break (#2129)
    hyphen, kept = text.index("-"), text.rindex("\n")
    assert joined_hyphens(document, frozenset()) == {0: frozenset({hyphen, hyphen + 1, kept})}
    # characters and hyphenation switched off: the voice read it as printed, and so it shows
    off = build_view(document, record(chunks=2, switched_off=frozenset({"characters"})), data)
    assert "".join(p.text for p in off.chapters[0].blocks[0].pieces) == (
        "asking questions, and con-tributing code during COVID-19."
    )


def test_a_word_joined_at_the_cut_of_a_cut_sentence_shows_joined() -> None:
    """#480 (plans/480-c2-tests.md item 5): the voice's cut falls right after a line-end
    hyphen the hyphen step joined; the joined sentence shows the word joined."""
    text = "asking questions, and con-\ntributing code during COVID-\n19."
    document = make_document([("paragraph", text)])
    cut = text.index("-") + 1
    data = readalong([(0, 0, cut), (0, cut, len(text))], joins=(1,))
    view = build_view(document, record(chunks=2), data)
    pieces = [(p.text, p.element) for p in view.chapters[0].blocks[0].pieces]
    assert pieces == [("asking questions, and contributing code during COVID-19.", "s0")]


@pytest.mark.parametrize(
    ("text", "joined", "printed"),
    [
        ("The develop-¨\nment of it.", "The develop¨ment of it.", "The develop-¨ ment of it."),
        ("During COVID-¨\n19 it rose.", "During COVID-¨19 it rose.", "During COVID-¨ 19 it rose."),
        # the same cause without an accent: a kept U+2010 has no "-" before its line break
        (
            "During COVID\N{HYPHEN}\n19 it rose.",
            "During COVID\N{HYPHEN}19 it rose.",
            "During COVID\N{HYPHEN} 19 it rose.",
        ),
    ],
)
def test_a_line_end_join_past_a_dropped_accent_shows_as_the_voice_reads_it(
    text: str, joined: str, printed: str
) -> None:
    """#2129: the line-end-hyphens step joins past an accent the Unicode step drops, in two
    edits (#1948). The page leaves out what those edits removed, the hyphen of a joined word
    and the line break, and keeps the accent as printed, as it shows one everywhere else;
    with the characters category switched off the voice read it as printed, and so it shows."""
    document = make_document([("paragraph", text)])
    data = readalong([(0, 0, len(text))])
    for switched_off, wanted in (
        (DEFAULT_SWITCHED_OFF, joined),
        (frozenset({"characters"}), printed),
    ):
        off = frozenset(str(category) for category in switched_off)
        view = build_view(document, record(chunks=1, switched_off=off), data)
        assert "".join(p.text for p in view.chapters[0].blocks[0].pieces) == wanted
        assert shown(text, joined=joined_hyphens(document, off).get(0, frozenset())) == wanted


@pytest.mark.parametrize(
    "text",
    [
        "See https://www.data-\nbase.org/x for more.",
        "See www.mypack-\nage.org for more.",
        "Code at github.com/foo/sea-\nborn today.",
    ],
)
def test_a_hyphen_in_a_link_at_a_line_end_shows_as_printed(text: str) -> None:
    """#290: the links step wins over the join, so the voice never joined it
    and the address shows with its printed hyphen."""
    document = make_document([("paragraph", text)])
    view = build_view(document, record(chunks=1), readalong([(0, 0, len(text))]))
    assert view.chapters[0].blocks[0].pieces[0].text == text.replace("-\n", "-")
    assert joined_hyphens(document, frozenset()) == {}


def test_a_join_inside_a_removed_reference_list_is_not_shown_as_joined() -> None:
    """#290: the reference-list step removes the whole block first, so the
    line-end-hyphens join there is set aside and the text shows as printed."""
    document = make_document(
        [("heading", "References"), ("paragraph", "Doe, J. (2020). A con-\ntributing study.")],
        sections=(Section("References", 1, 0, 2),),
    )
    assert joined_hyphens(document, frozenset()) == {}


@st.composite
def blocks_and_spans(draw: st.DrawFn) -> tuple[Document, list[tuple[int, int, int]]]:
    words = st.text(alphabet="ab -.\n¨", min_size=1, max_size=30).filter(
        lambda t: t.strip() and not t.startswith("\n")
    )
    texts = draw(st.lists(words, min_size=1, max_size=5))
    spans = []
    for number, text in enumerate(texts):
        cuts = sorted(draw(st.sets(st.integers(0, len(text)), max_size=6)))
        for start, end in itertools.pairwise(cuts):
            spans.append((number, start, end))
        if draw(st.booleans()):
            at = draw(st.integers(0, len(text)))
            spans.append((number, at, at))
    spans.sort(key=lambda s: (s[0], s[1], s[2]))
    if not spans:
        spans = [(0, 0, 0)]
    return make_document([("paragraph", t) for t in texts]), spans


@given(blocks_and_spans(), st.data())
def test_nothing_is_lost_or_doubled_and_every_chunk_has_one_element(
    case: tuple[Document, list[tuple[int, int, int]]], data: st.DataObject
) -> None:
    document, spans = case
    joins = data.draw(st.sets(st.integers(0, len(spans) - 1)))  # #480: any joins at all
    view = build_view(document, record(chunks=len(spans)), readalong(spans, joins=joins))
    shown_blocks = view.chapters[0].blocks
    joined = joined_hyphens(document, frozenset())
    assert ["".join(p.text for p in b.pieces) for b in shown_blocks] == [
        shown(b.text, joined=joined.get(n, frozenset())) for n, b in enumerate(document.blocks)
    ]
    # a chunk whose text says nothing (#652) is drawn as an empty span is
    silent = [
        start < end and unspoken(document.blocks[block].text[start:end])
        for block, start, end in spans
    ]
    ids = {p.element for b in shown_blocks for p in b.pieces if p.element}
    ids |= {b.element for b in shown_blocks if b.element}
    # a silent chunk takes a neighbour's element; only with none to take it has none
    elements = [chunk[3] for chunk in view.chunks]
    assert all(
        element in ids or (silent[n] and not any(elements)) for n, element in enumerate(elements)
    )
    # the model of #480: a chunk with text that joins the chunk before it, in the same block
    # and with text too, is that chunk's sentence; every other chunk with text is its own
    wanted: list[str] = []
    for number, (block, start, end) in enumerate(spans):
        if silent[number]:
            wanted.append("silent")
            continue
        before = spans[number - 1] if number else None
        follows = (
            number in joins
            and start < end
            and before is not None
            and before[0] == block
            and before[1] < before[2]
            and not silent[number - 1]
        )
        wanted.append(wanted[-1] if follows else f"s{number}")
    elements = [chunk[3] for chunk in view.chunks]
    for number, (block, start, end) in enumerate(spans):
        if start >= end or silent[number]:
            continue
        assert elements[number] == wanted[number]
        if wanted[number] != f"s{number}":
            continue
        # a sentence's element runs from its first piece to the end of its last
        last = number
        while last + 1 < len(spans) and wanted[last + 1] == wanted[number]:
            last += 1
        piece = next(p for b in shown_blocks for p in b.pieces if p.element == f"s{number}")
        text = document.blocks[block].text
        assert piece.text == shown(text, start, spans[last][2], joined.get(block, frozenset()))
    # the player's and the markers' sentences are the page's
    if not any(silent):
        assert view.sentences == [int(w.removeprefix("s")) for w in wanted]
        return
    # a silent chunk followed in its block by a chunk with text (or by one that leads in
    # turn) leads that chunk's sentence, with its element (#869); any other is a piece of
    # the sentence before it; a run of them that opens the chapter (one chapter here) leads
    # the chunk after it (#652); the chunks drawn group as the page draws them. The spans
    # here are in text order and never overlap, so "the chunk the page draws next in the
    # block" is the next chunk.
    leads = [False] * len(spans)
    for number in reversed(range(len(spans) - 1)):
        block, start, end = spans[number + 1]
        leads[number] = (
            silent[number]
            and block == spans[number][0]
            and (leads[number + 1] or (start < end and not silent[number + 1]))
        )
    sentences = view.sentences
    leading = True  # every chunk so far is silent
    for number in range(len(spans)):
        if number and (leading or leads[number - 1] or (silent[number] and not leads[number])):
            assert sentences[number] == sentences[number - 1]
        elif leads[number]:
            assert sentences[number] == number
        if leads[number]:
            led = next(n for n in range(number, len(spans)) if not leads[n])
            assert elements[number] == elements[led]
        leading = leading and silent[number]
    drawn = [n for n, (_, start, end) in enumerate(spans) if start < end and not silent[n]]
    pairs = {(sentences[n], wanted[n]) for n in drawn}
    assert len(pairs) == len({a for a, _ in pairs}) == len({b for _, b in pairs})


def test_bare_names() -> None:
    for good in ("Book.m4b", "Book - 01 Intro.mp3", "a..b.mp3"):
        assert bare_name(good)
    for bad in ("", ".", "..", "../x.mp3", "a/b.mp3", "a\\b.mp3", "C:x.mp3", "x\x00.mp3", None, 3):
        assert not bare_name(bad)


# ---- show events (#2295, spec #2294 decision 9) ------------------------------------------

PLACEHOLDERS = [
    ("figure", "A chart"),
    ("table", "a b\n1 2"),
    ("formula", "x = y"),
    ("code", "print(1)"),
]


def shows(view: player.PlayerView) -> list[list[Any]]:
    return view.data("doc")["shows"]


def test_every_placeholder_read_shows_once_at_the_start_of_its_first_chunk() -> None:
    """A figure, table, formula and code block each show when the voice reaches them,
    read as their notice or as printed (spec decisions 1 and 4); maths in a sentence and a
    caption show nothing of their own."""
    document = make_document(
        [
            ("heading", "1 One"),
            ("paragraph", "Here x = y holds."),
            *PLACEHOLDERS,
            ("paragraph", "The end."),
        ]
    )
    # the code block is read in two chunks: it shows once, at the first
    spans = [(0, 0, 5), (1, 0, 17), (2, 0, 7), (3, 0, 7), (4, 0, 5), (5, 0, 5), (5, 5, 8)]
    data = readalong([*spans, (6, 0, 8)])
    wanted = [
        [2.0, 2, 2, "placed"],
        [3.0, 3, 3, "placed"],
        [4.0, 4, 4, "placed"],
        [5.0, 5, 5, "placed"],
    ]
    assert shows(build_view(document, record(chunks=8), data)) == wanted
    printed = frozenset({"formulas", "tables-and-figures", "code"})
    assert shows(build_view(document, record(chunks=8, switched_off=printed), data)) == wanted


def test_a_figure_printed_before_a_note_read_at_its_mark_shows_after_the_note() -> None:
    """The events follow the blocks as the page draws them, so a note read at its mark
    (#213) comes before the figure printed between the mark and the note."""
    document = make_document(
        [
            ("heading", "1 One"),
            ("paragraph", "It works. It holds.1"),
            ("figure", "A chart"),
            Block(BlockKind.FOOTNOTE, "1 A note.", label="1"),
            ("paragraph", "More."),
        ]
    )
    steps = [*BUILT_IN_STEPS, _Together([3], Span(1, 20, 20))]
    read = readalong([(0, 0, 5), (1, 0, 9), (1, 10, 20), (3, 0, 9), (2, 0, 7), (4, 0, 5)])
    view = build_view(document, record(chunks=6), read, steps)
    assert [b.index for b in view.chapters[0].blocks] == [1, 3, 2, 4]
    assert shows(view) == [[4.0, 4, 2, "placed"]]
    # no chunk reads the figure: it shows when the note ends, before "More." plays
    unread = readalong([(0, 0, 5), (1, 0, 9), (1, 10, 20), (3, 0, 9), (4, 0, 5)])
    assert shows(build_view(document, record(chunks=5), unread, steps)) == [[3.5, 4, 2, "placed"]]


def test_an_item_no_chunk_reads_shows_where_the_voice_passes_it() -> None:
    """At the end of the last chunk heard before it in its chapter (else the chapter's
    start), with the first chunk heard after it (else the chapter's last); several in a row
    keep their reading order. A chapter that does not play shows nothing."""
    document = make_document(
        [
            ("heading", "1 One"),
            ("paragraph", "Text."),
            ("table", "a b\n1 2"),
            ("code", "print(1)"),
            ("figure", "A chart"),
            ("paragraph", "More."),
            ("formula", "x = y"),
            ("heading", "3 Three"),
            ("figure", "A chart"),
        ],
        sections=(
            Section("1 One", 1, 0, 4),
            Section("2 Two", 1, 4, 7),
            Section("3 Three", 1, 7, 9),
        ),
    )
    data = readalong([(0, 0, 5), (1, 0, 5), (5, 0, 5)], (("One", 0), ("Two", 2)), [0, 0, 1])
    two = dataclasses.replace(data.chapters[1], start=1.75)
    data = dataclasses.replace(data, chapters=(data.chapters[0], two))
    view = build_view(document, record(chunks=3), data)
    assert shows(view) == [
        [1.5, 1, 2, "placed"],  # one: after "Text.", the chapter's last chunk
        [1.5, 1, 3, "placed"],
        [1.75, 2, 4, "placed"],  # two: at its start, with "More."
        [2.5, 2, 6, "placed"],
    ]


def test_an_older_audiobook_gives_the_same_events() -> None:
    """Spec decision 3: a read-along without joins or pages and a record without made-with
    or plugins show the same items at the same times."""
    document = make_document(
        [("heading", "1 One"), ("paragraph", "First. Second."), *PLACEHOLDERS[:2]]
    )
    spans = [(0, 0, 5), (1, 0, 6), (1, 7, 14), (2, 0, 7)]
    new = build_view(
        document,
        record(chunks=4, made_with=__version__, plugins=frozenset({"x"})),
        readalong(spans, joins=[2]),
    )
    old = build_view(document, record(chunks=4), readalong(spans))
    assert shows(new) == shows(old) == [[3.0, 3, 2, "placed"], [3.5, 3, 3, "placed"]]


def test_each_chapter_carries_its_own_events() -> None:
    document = make_document(
        [("heading", "1 One"), ("figure", "A chart"), ("heading", "2 Two"), ("code", "x()")],
        sections=(Section("1 One", 1, 0, 2), Section("2 Two", 1, 2, 4)),
    )
    spans = [(0, 0, 5), (1, 0, 7), (2, 0, 5), (3, 0, 3)]
    view = build_view(
        document, record(chunks=4), readalong(spans, (("One", 0), ("Two", 2)), [0, 0, 1, 1])
    )
    assert shows(view) == [[1.0, 1, 1, "placed"], [3.0, 3, 3, "placed"]]
    assert [player.chapter_data(view, n)["shows"] for n in (0, 1)] == [
        [[1.0, 1, 1, "placed"]],
        [[3.0, 3, 3, "placed"]],
    ]


# ---- items skipped silently (#2328, spec #2294 decisions 4, 7 and 17) ----------------------

NOTICE_KINDS = frozenset({"formulas", "tables-and-figures", "code"})


def silent_paper() -> tuple[Document, ReadAlong]:
    """One of each placeholder between two sentences, and the read-along of a book that
    skipped every kind silently: nothing of them is read, only the table's caption."""
    document = make_document(
        [
            ("heading", "1 One"),
            ("paragraph", "See them here."),
            ("table", "a b\n1 2"),
            Block(BlockKind.CAPTION, "Table 2: Results.", describes=2, label="Table 2"),
            Block(BlockKind.FORMULA, "x = y (3)", label="3"),
            ("code", "def f():\n    return 1"),
            ("figure", "A chart"),
            ("paragraph", "The end."),
        ]
    )
    return document, readalong([(0, 0, 5), (1, 0, 14), (3, 0, 17), (7, 0, 8)])


def test_an_item_skipped_silently_is_a_box_of_its_own_and_no_sentence() -> None:
    document, data = silent_paper()
    view = build_view(document, record(chunks=4, skipped_silently=NOTICE_KINDS), data)
    _, table, caption, formula, code, figure, _ = view.chapters[0].blocks
    for block in (table, formula, code, figure):
        assert block.silent is view.chapters[0].items[block.index]
        assert (block.element, block.chunk, block.notice, block.pieces) == (None, None, "", [])
        assert not block.read
    english, german = strings("en"), strings("de")
    named = [block.silent for block in (table, formula, code, figure)]
    assert [item.name(english) for item in named if item] == [
        "Table 2",
        "Formula 3",
        "Code block",
        "Figure",
    ]
    assert [item.name(german) for item in named if item] == [
        "Table 2",
        "Formel 3",
        "Codeblock",
        "Abbildung",
    ]
    assert table.silent is not None
    assert code.silent is not None
    assert table.silent.printed == "a b 1 2"
    assert code.silent.code == "def f():\n    return 1"
    # its caption is read where it is printed, and no chunk points at a silent box
    assert caption.silent is None
    assert caption.pieces[0].element == "s2"
    assert [chunk[3] for chunk in view.chunks] == ["s0", "s1", "s2", "s3"]


def test_only_the_kinds_skipped_silently_are_silent() -> None:
    """The others keep their notice box, and one switched off its printed text."""
    document = make_document(
        [("heading", "1 One"), ("table", "a b\n1 2"), ("code", "x()"), ("formula", "x = y")]
    )
    data = readalong([(0, 0, 5), (1, 0, 7), (3, 0, 5)])
    played = record(
        chunks=3, switched_off=frozenset({"formulas"}), skipped_silently=frozenset({"code"})
    )
    table, code, formula = build_view(document, played, data).chapters[0].blocks
    assert (table.notice, table.element, table.silent) == ("A table is skipped.", "b1", None)
    assert code.silent is not None
    assert (formula.silent, formula.pieces[0].element) == (None, "s2")


def test_a_silent_item_shows_in_the_pane_where_the_voice_passes_it() -> None:
    """Spec decisions 4 and 9: one placed event each, at the end of the last chunk heard
    before it, playing from the first chunk heard after it (#2295)."""
    document, data = silent_paper()
    view = build_view(document, record(chunks=4, skipped_silently=NOTICE_KINDS), data)
    assert shows(view) == [
        [1.5, 2, 2, "placed"],  # after "See them here.", with the caption
        [2.5, 3, 4, "placed"],  # after the caption, with "The end."
        [2.5, 3, 5, "placed"],
        [2.5, 3, 6, "placed"],
    ]


def test_the_pages_data_names_exactly_the_items_skipped_silently() -> None:
    """#2340: what the cue asks for, by block; the show events keep their shape."""
    document, data = silent_paper()
    view = build_view(document, record(chunks=4, skipped_silently=NOTICE_KINDS), data)
    assert view.data("doc")["silent"] == [2, 4, 5, 6]  # never the caption, which is read
    # an item read with its notice or as printed is none
    document = make_document(
        [("heading", "1 One"), ("table", "a b\n1 2"), ("code", "x()"), ("formula", "x = y")]
    )
    played = record(
        chunks=3, switched_off=frozenset({"formulas"}), skipped_silently=frozenset({"code"})
    )
    view = build_view(document, played, readalong([(0, 0, 5), (1, 0, 7), (3, 0, 5)]))
    assert view.data("doc")["silent"] == [2]
    assert [event[2] for event in shows(view)] == [1, 2, 3]
    assert all(len(event) == 4 and event[3] == "placed" for event in shows(view))


def test_each_chapter_names_its_own_items_skipped_silently() -> None:
    document = make_document(
        [("heading", "1 One"), ("figure", "A chart"), ("heading", "2 Two"), ("code", "x()")],
        sections=(Section("1 One", 1, 0, 2), Section("2 Two", 1, 2, 4)),
    )
    data = readalong([(0, 0, 5), (2, 0, 5)], (("One", 0), ("Two", 1)), [0, 1])
    view = build_view(document, record(chunks=2, skipped_silently=NOTICE_KINDS), data)
    assert view.data("doc")["silent"] == [1, 3]
    assert [player.chapter_data(view, n)["silent"] for n in (0, 1)] == [[1], [3]]


def test_a_printed_page_that_starts_inside_a_silent_item_is_marked_after_it() -> None:
    """As for a notice box (#1718): the box is no reading text to mark a page in."""
    made = make_document(
        [("paragraph", "Before."), ("code", "one()\ntwo()"), ("paragraph", "After.")]
    )
    page = made.content.pages[0]
    marked = dataclasses.replace(page, markers=(PageMarker("xii", page.lines[2].id),))
    document = dataclasses.replace(made, content=dataclasses.replace(made.content, pages=(marked,)))
    played = record(chunks=2, skipped_silently=frozenset({"code"}))
    view = build_view(document, played, readalong([(0, 0, 7), (2, 0, 6)]))
    assert [block.page for block in view.chapters[0].blocks] == ["", "", "xii"]


def test_a_record_without_the_key_reads_and_draws_as_before() -> None:
    """Spec decision 3: no kind was skipped silently in an older audiobook."""
    document, _ = silent_paper()
    data = readalong([(n, 0, len(block.text)) for n, block in enumerate(document.blocks)])
    view = build_view(document, record(chunks=8), data)
    assert record().skipped_silently == frozenset()
    assert all(block.silent is None for block in view.chapters[0].blocks)
    assert view == build_view(document, record(chunks=8, skipped_silently=frozenset()), data)
    assert [b.index for b in view.chapters[0].blocks if b.notice] == [2, 4, 5, 6]
    # and it names none to give a cue for (#2340), whichever version made it
    for version in ("1.0.0", "", __version__):
        made = build_view(document, record(chunks=8, made_with=version), data)
        assert made.data("doc")["silent"] == []


_SHOWN_TEXTS = {"paragraph": "Some words.", **dict(PLACEHOLDERS)}


@given(
    st.lists(
        st.tuples(st.sampled_from(sorted(_SHOWN_TEXTS)), st.integers(0, 2)),
        min_size=1,
        max_size=8,
    )
)
def test_every_placeholder_shows_once_in_time_order(blocks: list[tuple[str, int]]) -> None:
    """One `placed` event per placeholder of a played chapter, sorted by time, ties in
    reading order; one a chunk reads at its first chunk, any other where the voice passes."""
    if not any(count for _, count in blocks):
        blocks[0] = (blocks[0][0], 1)
    document = make_document([(kind, _SHOWN_TEXTS[kind]) for kind, _ in blocks])
    spans: list[tuple[int, int, int]] = []
    chunks_of: list[list[int]] = []
    for number, (kind, count) in enumerate(blocks):
        size = len(_SHOWN_TEXTS[kind])
        cuts = [0, size] if count == 1 else [0, size // 2, size] if count else []
        chunks_of.append(list(range(len(spans), len(spans) + max(0, len(cuts) - 1))))
        spans += [(number, a, b) for a, b in itertools.pairwise(cuts)]
    view = build_view(document, record(chunks=len(spans)), readalong(spans))
    found = shows(view)
    placeholders = [n for n, (kind, _) in enumerate(blocks) if kind != "paragraph"]
    assert [event[2] for event in found] == placeholders  # one each, here in reading order
    assert [event[0] for event in found] == sorted(event[0] for event in found)
    for at, chunk, block, reason in found:
        assert reason == "placed"
        before = [n for numbers in chunks_of[:block] for n in numbers]
        after = [n for numbers in chunks_of[block:] for n in numbers]
        if chunks_of[block]:
            assert (at, chunk) == (view.chunks[chunks_of[block][0]][0], chunks_of[block][0])
        else:
            assert at == (view.chunks[before[-1]][1] if before else 0.0)
            assert chunk == (after[0] if after else len(spans) - 1)


# ---- referenced events (#2472, #2338, spec #2294 decision 9) --------------------------------


def figure(number: int, at: int, word: str = "Figure") -> list[Block]:
    """A figure at block `at` and its caption, labelled `word` and `number`."""
    label = f"{word} {number}"
    return [
        Block(BlockKind.FIGURE, "A chart"),
        Block(BlockKind.CAPTION, f"{label}: A chart.", describes=at, label=label),
    ]


def read_whole(
    document: Document, unread: Sequence[int] = (), chapters: Sequence[tuple[str, int]] = ()
) -> ReadAlong:
    """Every block one chunk, one second apart, but the `unread` ones and furniture."""
    spans = [
        (n, 0, len(block.text))
        for n, block in enumerate(document.blocks)
        if n not in unread and block.kind is not BlockKind.FURNITURE
    ]
    return readalong(spans, *([chapters] if chapters else []))


def referenced(view: player.PlayerView) -> list[list[Any]]:
    return [event for event in shows(view) if event[3] == "referenced"]


def test_a_reference_to_an_item_shown_brings_it_back_at_the_start_of_its_chunk() -> None:
    """Decisions 14 and 16: Figure 1, Figure 2, then "As Figure 1 shows": Figure 1 comes
    back on top; a second sentence naming it changes nothing, so it gives none."""
    document = make_document(
        [
            ("heading", "1 One"),
            *figure(1, 1),
            *figure(2, 3),
            ("paragraph", "As Figure 1 shows. Figure 1 again."),
        ]
    )
    spans = [(0, 0, 5), (1, 0, 7), (2, 0, 18), (3, 0, 7), (4, 0, 18), (5, 0, 18), (5, 19, 34)]
    view = build_view(document, record(chunks=7), readalong(spans))
    assert shows(view) == [
        [1.0, 1, 1, "placed"],
        [3.0, 3, 3, "placed"],
        [5.0, 5, 1, "referenced"],
    ]


def test_a_list_names_each_item_in_text_order_unless_it_changes_nothing() -> None:
    """Decisions 15 and 16: "Figures 1 and 2" right after Figure 2 leaves the pane as it
    is; after Figure 3 it brings Figure 1 and then Figure 2, at one time, so Figure 2 ends
    on top."""
    document = make_document(
        [
            ("heading", "1 One"),
            *figure(1, 1),
            *figure(2, 3),
            ("paragraph", "Figures 1 and 2 agree."),
            *figure(3, 6),
            ("paragraph", "Figures 1 and 2 agree."),
        ]
    )
    view = build_view(document, record(chunks=9), read_whole(document))
    assert referenced(view) == [[8.0, 8, 1, "referenced"], [8.0, 8, 3, "referenced"]]


def test_an_item_named_twice_in_a_chunk_stands_where_it_is_named_last() -> None:
    document = make_document(
        [
            ("heading", "1 One"),
            *figure(1, 1),
            *figure(2, 3),
            *figure(3, 5),
            ("paragraph", "Figure 1 and Figure 2, then Figure 1 again."),
        ]
    )
    view = build_view(document, record(chunks=8), read_whole(document))
    assert referenced(view) == [[7.0, 7, 3, "referenced"], [7.0, 7, 1, "referenced"]]


class _Cut(TextStep):
    """Removes characters `start` to `end` of block `block`, as a citation step does."""

    id = "cut"
    languages = ("*",)
    category = Category.CITATIONS
    stage = Stage.INLINE

    def __init__(self, block: int, start: int, end: int) -> None:
        self.span = Span(block, start, end)

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        return [Edit(self.span, EditKind.REMOVE, "test", self.id)]


def cutting(block: int, start: int, end: int) -> list[TextStep]:
    """The built-in steps with a `_Cut` among the inline ones, before the move steps."""
    moves = [step for step in BUILT_IN_STEPS if step.stage is Stage.MOVE]
    others = [step for step in BUILT_IN_STEPS if step.stage is not Stage.MOVE]
    return [*others, _Cut(block, start, end), *moves]


def two_figures_then(*blocks: Block | tuple[str, str]) -> Document:
    return make_document([("heading", "1 One"), *figure(1, 1), *figure(2, 3), *blocks])


@pytest.mark.parametrize(
    ("document", "unread", "switched_off"),
    [
        # a forward reference, and an unknown number
        (
            make_document(
                [("heading", "1 One"), ("paragraph", "As Figure 1 shows."), *figure(1, 2)]
            ),
            (),
            frozenset(),
        ),
        (two_figures_then(("paragraph", "As Figure 9 shows.")), (), frozenset()),
        # in a caption, a footnote, an item's own text read as printed, a block not read
        (
            two_figures_then(
                Block(BlockKind.FIGURE, "A chart"),
                Block(BlockKind.CAPTION, "Figure 3: As Figure 1, but larger.", describes=5),
            ),
            (),
            frozenset(),
        ),
        (
            two_figures_then(Block(BlockKind.FOOTNOTE, "1 See Figure 1.", label="1")),
            (),
            frozenset(),
        ),
        (
            two_figures_then(("table", "see Figure 1 here")),
            (),
            frozenset({"tables-and-figures"}),
        ),
        (two_figures_then(("paragraph", "As Figure 1 shows.")), (5,), frozenset()),
    ],
)
def test_no_event_where_the_voice_says_no_reference_to_an_item_placed(
    document: Document, unread: Sequence[int], switched_off: frozenset[str]
) -> None:
    played = record(chunks=len(document.blocks), switched_off=switched_off)
    assert referenced(build_view(document, played, read_whole(document, unread))) == []


def test_no_event_for_an_item_of_a_chapter_that_does_not_play() -> None:
    document = make_document(
        [
            ("heading", "1 One"),
            *figure(1, 1),
            ("paragraph", "As Figure 2 shows."),
            ("heading", "2 Two"),
            *figure(2, 5),
            ("paragraph", "As Figure 1 shows."),
        ],
        sections=(Section("1 One", 1, 0, 4), Section("2 Two", 1, 4, 8)),
    )
    view = build_view(document, record(chunks=4), read_whole(document, unread=range(4, 8)))
    assert shows(view) == [[1.0, 1, 1, "placed"]]


def test_no_event_for_a_reference_inside_a_removed_citation() -> None:
    """Decision 11: what an accepted removal takes is not said; the same text without the
    removal gives the event."""
    text = "It holds (as in Figure 1) here."
    document = two_figures_then(("paragraph", text))
    start = text.index("(")
    steps = cutting(5, start, text.index(")") + 1)
    played = record(chunks=6)
    assert referenced(build_view(document, played, read_whole(document), steps)) == []
    assert referenced(build_view(document, played, read_whole(document))) == [
        [5.0, 5, 1, "referenced"]
    ]
    # a removal of part of it leaves the reference said
    steps = cutting(5, start, start + 1)
    assert referenced(build_view(document, played, read_whole(document), steps)) == [
        [5.0, 5, 1, "referenced"]
    ]


@pytest.mark.parametrize("label", ["Algorithm 1", "Algorithm 2", "Figure 1"])
def test_an_item_with_three_captions_is_found_by_each_label(label: str) -> None:
    document = make_document(
        [
            ("heading", "1 One"),
            Block(BlockKind.FIGURE, "steps"),
            Block(BlockKind.CAPTION, "Algorithm 1 Parse", describes=1, label="Algorithm 1"),
            Block(BlockKind.CAPTION, "Algorithm 2 Merge", describes=1, label="Algorithm 2"),
            Block(BlockKind.CAPTION, "Figure 1: Both.", describes=1, label="Figure 1"),
            *figure(2, 5),
            ("paragraph", f"As {label} shows."),
        ]
    )
    view = build_view(document, record(chunks=8), read_whole(document))
    assert referenced(view) == [[7.0, 7, 1, "referenced"]]


def numbered_anew() -> Document:
    """Two chapters, each with a Figure 1; chapter Two refers to its own before and after
    it, with its Figure 2 between, and chapter One to Figure 2, which only Two has."""
    return make_document(
        [
            ("heading", "1 One"),
            *figure(1, 1),
            ("paragraph", "As Figure 2 shows."),
            ("heading", "2 Two"),
            ("paragraph", "As Figure 1 shows."),
            *figure(1, 6),
            *figure(2, 8),
            ("paragraph", "As Figure 1 shows."),
        ],
        sections=(Section("1 One", 1, 0, 4), Section("2 Two", 1, 4, 11)),
    )


def test_a_label_printed_in_each_chapter_names_the_item_of_the_reference_s_own_chapter() -> None:
    """Decision 12: chapter Two's first reference comes before its own Figure 1, so it
    gives none (not chapter One's); its second names its own. Chapter One's "Figure 2"
    is a forward reference."""
    document = numbered_anew()
    view = build_view(
        document, record(chunks=11), read_whole(document, chapters=(("One", 0), ("Two", 4)))
    )
    assert referenced(view) == [[10.0, 10, 6, "referenced"]]


def test_the_times_decide_when_the_chapters_are_read_in_another_order() -> None:
    """Decision 13 (#119): chapter Two read before chapter One, so One's "Figure 2" names
    an item placed earlier on the timeline."""
    document = numbered_anew()
    two = [(n, 0, len(document.blocks[n].text)) for n in range(4, 11)]
    one = [(n, 0, len(document.blocks[n].text)) for n in range(4)]
    data = readalong([*two, *one], (("Two", 0), ("One", 7)), [0] * 7 + [1] * 4)
    view = build_view(document, record(chunks=11), data)
    assert referenced(view) == [[6.0, 6, 6, "referenced"], [10.0, 10, 8, "referenced"]]


def test_in_a_cut_sentence_the_event_stands_at_the_piece_that_holds_the_reference() -> None:
    text = "A long sentence goes on and on, as Figure 1 shows, and then it ends."
    document = two_figures_then(("paragraph", text))
    cut = text.index("as Figure")
    spans = [(0, 0, 5), (1, 0, 7), (2, 0, 18), (3, 0, 7), (4, 0, 18), (5, 0, cut)]
    data = readalong([*spans, (5, cut, len(text))], joins=[6])
    assert referenced(build_view(document, record(chunks=7), data)) == [[6.0, 6, 1, "referenced"]]
    # a reference cut by the chunks counts at the first chunk that reads any of it
    cut = text.index("Figure 1") + 3
    data = readalong([*spans[:-1], (5, 0, cut), (5, cut, len(text))], joins=[6])
    assert referenced(build_view(document, record(chunks=7), data)) == [[5.0, 5, 1, "referenced"]]


LINKED_BOOK = (
    "<h1>One</h1><p>Text.</p>"
    '<figure id="f1"><img src="a.png" alt="x"/><figcaption>Figure 1: A thing.</figcaption>'
    "</figure><p>Mid.</p>"
    '<table id="t1"><caption>Table 1: Values</caption><tr><td>1</td><td>2</td></tr></table>'
    "<p>Mid two.</p>"
    '<figure id="c1"><figcaption>Listing 1: Code.</figcaption><pre><code>x=1\ny=2</code></pre>'
    "</figure>"
    '<p id="p9">Later <a href="#f1">as shown there</a>, it goes on.</p>'
    '<p>Then <a href="#t1">those values</a> count.</p>'
    '<p>And <a href="#c1">this code</a> runs.</p>'
    '<p>Self <a href="#p9">here</a>, <a href="https://example.org/">web</a> and a note'
    '<a epub:type="noteref" href="#n1">1</a>.</p>'
    '<p>Mid three.</p><figure id="f2"><img src="b.png" alt="y"/>'
    "<figcaption>Figure 2: Another.</figcaption></figure>"
    '<p><a href="#f1">Figure 1</a> again.</p>'
    '<aside epub:type="footnote" id="n1"><p>1 A note.</p></aside>'
)


def test_an_epub_link_to_an_item_names_it_whatever_its_words(tmp_path: Path) -> None:
    """Decision 9: a link to a figure, a table and a listing each give an event, a link to
    a paragraph, a web address or a note none, and "Figure 1" that is also a link one."""
    path = tmp_path / "linked.epub"
    path.write_bytes(make_epub(LINKED_BOOK))
    document = build_document(extract_epub(path))
    data = read_whole(document)
    view = build_view(document, record(chunks=len(data.chunks)), data)
    block_of = {block.text: n for n, block in enumerate(document.blocks)}
    item = {block.label: block.describes for block in document.blocks if block.describes}
    found = [(data.chunks[chunk].span.block, block) for _, chunk, block, _ in referenced(view)]
    assert found == [
        (block_of["Later as shown there, it goes on."], item["Figure 1"]),
        (block_of["Then those values count."], item["Table 1"]),
        (block_of["And this code runs."], item["Listing 1"]),
        (block_of["Figure 1 again."], item["Figure 1"]),
    ]


def test_a_german_document_gives_the_events_its_english_twin_gives() -> None:
    def paper(language: str, figure_word: str, formula: str, text: str) -> Document:
        return make_document(
            [
                ("heading", "1 One"),
                *figure(3, 1, figure_word),
                Block(BlockKind.FORMULA, "x = y (4)", label="4"),
                *figure(5, 4, figure_word),
                ("paragraph", text.format(formula)),
            ],
            language,
        )

    english = paper("en", "Figure", "Eq. (4)", "As Fig. 3 shows, and by {}, it holds.")
    german = paper("de", "Abbildung", "Gl. (4)", "Wie Abb. 3 zeigt, und nach {}, gilt es.")
    events = [
        referenced(build_view(document, record(chunks=7), read_whole(document)))
        for document in (english, german)
    ]
    assert events[0] == events[1] == [[6.0, 6, 1, "referenced"], [6.0, 6, 3, "referenced"]]


def test_an_item_skipped_silently_that_the_text_refers_to_comes_back() -> None:
    document = make_document(
        [
            ("heading", "1 One"),
            ("paragraph", "See them here."),
            ("table", "a b\n1 2"),
            Block(BlockKind.CAPTION, "Table 2: Results.", describes=2, label="Table 2"),
            ("figure", "A chart"),
            ("paragraph", "As Table 2 shows, it works."),
        ]
    )
    data = readalong([(0, 0, 5), (1, 0, 14), (3, 0, 17), (5, 0, 27)])
    view = build_view(document, record(chunks=4, skipped_silently=NOTICE_KINDS), data)
    assert shows(view) == [
        [1.5, 2, 2, "placed"],
        [2.5, 3, 4, "placed"],
        [3.0, 3, 2, "referenced"],
    ]


def pane_order(events: Sequence[Sequence[Any]]) -> list[int]:
    """The figures pane's items after `events`, from the top, as player.js orders them:
    each item once at its latest event, newest first, the items placed at one moment
    together in reading order, a referenced event on its own."""
    order: list[int] = []
    groups: list[list[int]] = []
    for at, _, block, reason in events:
        if reason == "placed" and groups and groups[-1][0] == ("placed", at):
            groups[-1].append(block)
        else:
            groups.append([("placed" if reason == "placed" else "referenced", at), block])
    for group in reversed(groups):
        order += [block for block in group[1:] if block not in order]
    return order


@given(
    st.lists(
        st.tuples(st.sampled_from(["figure", "paragraph"]), st.integers(0, 2), st.booleans()),
        min_size=1,
        max_size=10,
    )
)
def test_referenced_events_are_sorted_follow_their_placed_ones_and_change_the_pane(
    blocks: list[tuple[str, int, bool]],
) -> None:
    """Every referenced block has a placed event at or before it, `shows` is sorted by
    time, and no chunk's referenced events leave the pane's order as it was."""
    made: list[Block | tuple[str, str]] = [("heading", "1 One")]
    unread: list[int] = []
    figures = 0
    for kind, number, read in blocks:
        if kind == "figure":
            figures += 1
            if not read:
                unread.append(len(made))  # no chunk reads it: placed where the voice passes
            made += figure(figures, len(made))
        else:
            made.append(("paragraph", f"As Figures {number + 1} and {number + 2} show."))
    document = make_document(made)
    data = read_whole(document, unread)
    found = shows(build_view(document, record(chunks=len(data.chunks)), data))
    assert [event[0] for event in found] == sorted(event[0] for event in found)
    for first, second in itertools.pairwise(found):
        assert not (first[0] == second[0] and (first[3], second[3]) == ("referenced", "placed"))
    placed = {block: at for at, _, block, reason in found if reason == "placed"}
    chunks = {chunk for _, chunk, _, reason in found if reason == "referenced"}
    for at, chunk, block, reason in found:
        if reason == "referenced":
            assert placed[block] <= at == data.chunks[chunk].start
    for chunk in chunks:
        at = data.chunks[chunk].start
        through = [event for event in found if event[0] <= at]
        before = [event for event in through if (event[1], event[3]) != (chunk, "referenced")]
        assert pane_order(before) != pane_order(through)


# ---- footnotes (#2306, spec #2294 decisions 13, 14, 18) -----------------------------------
#
# The documents go through the real footnote steps: "It works.1" holds a superscript mark,
# the note "1 A note." is introduced by "Footnote 1." read over its printed "1" and read
# after the sentence that holds the mark (#213). The read-alongs are cut as the cutter cuts
# them: the hint, then the note's text.


def note(
    block: int,
    show: tuple[float, int],
    hint: int | None = None,
    text: tuple[int, int] | None = None,
    *,
    mark: str = "1",
    number: str | None = None,  # None: its mark's
    shared: bool = False,
    left_out: bool = False,
) -> dict[str, Any]:
    first, last = text if text is not None else (None, None)
    return {
        "block": block,
        "mark": mark,
        "number": mark if number is None else number,
        "hint": hint,
        "shared": shared,
        "first": first,
        "last": last,
        "left_out": left_out,
        "show": [show[0], show[1], block, "placed"],
    }


def notes(view: player.PlayerView) -> list[dict[str, Any]]:
    return view.data("doc")["notes"]


def two_notes(language: str = "en") -> Document:
    return make_document(
        [
            ("paragraph", "It works.1 It holds.2 Done."),
            Block(BlockKind.FOOTNOTE, "1 A note.", label="1"),
            Block(BlockKind.FOOTNOTE, "2 Another.", label="2"),
        ],
        language,
        tags={0: [(9, 10, "sup"), (20, 21, "sup")]},
    )


def test_a_note_read_at_its_mark_shows_from_the_start_of_the_mark_s_sentence() -> None:
    """Spec decision 13: each note's event is at the first piece of the sentence holding its
    mark (here "It works." is cut in two), its hint is the chunk read over its printed mark
    and its text the chunks after it."""
    spans = [(0, 0, 3), (0, 3, 9), (1, 0, 1), (1, 2, 9), (0, 11, 20), (2, 0, 1), (2, 2, 10)]
    data = readalong([*spans, (0, 22, 27)], joins=[1])
    view = build_view(two_notes(), record(chunks=8), data)
    assert notes(view) == [
        note(1, (0.0, 0), hint=2, text=(3, 3)),
        note(2, (4.0, 4), hint=5, text=(6, 6), mark="2"),
    ]


def test_several_notes_of_one_sentence_share_its_time_in_reading_order() -> None:
    document = make_document(
        [
            ("paragraph", "It works1 and holds.2 Done."),
            Block(BlockKind.FOOTNOTE, "1 A note.", label="1"),
            Block(BlockKind.FOOTNOTE, "2 Another one.", label="2"),
        ],
        tags={0: [(8, 9, "sup"), (20, 21, "sup")]},
    )
    spans = [(0, 0, 19), (1, 0, 1), (1, 2, 9), (2, 0, 1), (2, 2, 9), (2, 10, 14), (0, 22, 27)]
    view = build_view(document, record(chunks=7), readalong(spans))
    assert notes(view) == [
        note(1, (0.0, 0), hint=1, text=(2, 2)),
        note(2, (0.0, 0), hint=3, text=(4, 5), mark="2"),
    ]


def test_a_note_whose_mark_was_not_found_shows_at_its_own_first_chunk() -> None:
    """Spec decision 13: "1" in the running text is no superscript, so the note is read
    where it is printed and shows when the voice reaches it."""
    document = make_document(
        [
            ("paragraph", "It works. 1 It holds."),
            Block(BlockKind.FOOTNOTE, "1 A note.", label="1"),
        ]
    )
    spans = [(0, 0, 9), (0, 10, 21), (1, 0, 1), (1, 2, 9)]
    view = build_view(document, record(chunks=4), readalong(spans))
    assert notes(view) == [note(1, (2.0, 2), hint=2, text=(3, 3))]


def test_every_note_of_an_audiobook_read_before_213_shows_at_its_own_first_chunk() -> None:
    """Spec decision 3: today's steps would read the notes at their marks, but the audio
    read them where printed, after "More.", so each shows where it is heard."""
    document = make_document(
        [
            ("paragraph", "It works.1 It holds.2 Done."),
            ("paragraph", "More."),
            Block(BlockKind.FOOTNOTE, "1 A note.", label="1"),
            Block(BlockKind.FOOTNOTE, "2 Another.", label="2"),
        ],
        tags={0: [(9, 10, "sup"), (20, 21, "sup")]},
    )
    spans = [(0, 0, 9), (0, 11, 20), (0, 22, 27), (1, 0, 5)]
    spans += [(2, 0, 1), (2, 2, 9), (3, 0, 1), (3, 2, 10)]
    view = build_view(document, record(chunks=8), readalong(spans))
    assert notes(view) == [
        note(2, (4.0, 4), hint=4, text=(5, 5)),
        note(3, (6.0, 6), hint=6, text=(7, 7), mark="2"),
    ]


def test_a_note_left_out_on_prepare_shows_at_its_set_aside_move_s_mark_sentence() -> None:
    """Spec decision 14: with "Footnote texts" on, no chunk reads a note, and each shows at
    the sentence its mark is in, as its set-aside move names it."""
    spans = [(0, 0, 9), (0, 11, 20), (0, 22, 27)]
    view = build_view(two_notes(), record(chunks=3, switched_off=frozenset()), readalong(spans))
    assert notes(view) == [
        note(1, (0.0, 0), left_out=True),
        note(2, (1.0, 1), mark="2", left_out=True),
    ]


def left_out_view(
    document: Document,
    spans: Sequence[tuple[int, int, int]],
    chapters: Sequence[tuple[str, int]] = (("One", 0),),
    chapter_of: Sequence[int] | None = None,
) -> player.PlayerView:
    """The view of an audiobook made with "Footnote texts" on: every note left out."""
    made = record(chunks=len(spans), switched_off=frozenset())
    return build_view(document, made, readalong(spans, chapters, chapter_of))


def test_a_left_out_note_with_no_found_mark_shows_with_the_first_sentence_read_after_it() -> None:
    """#2313: "1" and "2" in the running text are no superscripts, so nothing names the
    sentence of the notes' marks; each shows with the sentence the voice reads first after
    its printed place, both notes printed there together, at that sentence's first piece."""
    document = make_document(
        [
            ("paragraph", "It works 1 and 2. It holds."),
            Block(BlockKind.FOOTNOTE, "1 A note.", label="1"),
            Block(BlockKind.FOOTNOTE, "2 Another.", label="2"),
            ("paragraph", "More of it. The end."),
        ]
    )
    spans = [(0, 0, 17), (0, 18, 27), (3, 0, 11), (3, 12, 20)]
    assert notes(left_out_view(document, spans)) == [
        note(1, (2.0, 2), left_out=True),
        note(2, (2.0, 2), mark="2", left_out=True),
    ]


def test_a_left_out_note_with_nothing_read_after_it_shows_with_the_chapter_s_last_sentence() -> (
    None
):
    """Printed at its chapter's end, the note still shows in its own chapter: with the last
    sentence read there, never with the next chapter's first."""
    document = make_document(
        [
            ("heading", "1 One"),
            ("paragraph", "It works 1. It holds."),
            Block(BlockKind.FOOTNOTE, "1 A note.", label="1"),
            ("heading", "2 Two"),
            ("paragraph", "More."),
        ],
        sections=[Section("1 One", 1, 0, 3), Section("2 Two", 1, 3, 5)],
    )
    spans = [(0, 0, 5), (1, 0, 11), (1, 12, 21), (3, 0, 5), (4, 0, 5)]
    view = left_out_view(document, spans, (("One", 0), ("Two", 3)), [0, 0, 0, 1, 1])
    wanted = note(2, (2.0, 2), left_out=True)
    assert notes(view) == [wanted]
    assert [player.chapter_data(view, n)["notes"] for n in (0, 1)] == [[wanted], []]


def test_a_left_out_note_of_a_chapter_that_does_not_play_is_not_listed() -> None:
    """Its mark not found, or found in a sentence of the chapter that does not play: the
    second note's, though its own block stands in the chapter that plays."""
    document = make_document(
        [
            ("heading", "1 One"),
            ("paragraph", "It works."),
            Block(BlockKind.FOOTNOTE, "2 Another.", label="2"),
            ("heading", "2 Two"),
            ("paragraph", "More 1. It holds.2"),
            Block(BlockKind.FOOTNOTE, "1 A note.", label="1"),
        ],
        sections=[Section("1 One", 1, 0, 3), Section("2 Two", 1, 3, 6)],
        tags={4: [(17, 18, "sup")]},
    )
    assert notes(left_out_view(document, [(0, 0, 5), (1, 0, 9)])) == []


def test_a_left_out_note_whose_mark_stands_in_a_block_not_read_shows_after_that_block() -> None:
    """The mark's own sentence is never read (its block is left out too), so the note shows
    with the first sentence read after the mark, not after its printed place further on."""
    document = make_document(
        [
            ("paragraph", "It works.1"),
            ("paragraph", "More."),
            ("paragraph", "Even more."),
            Block(BlockKind.FOOTNOTE, "1 A note.", label="1"),
            ("paragraph", "The end."),
        ],
        tags={0: [(9, 10, "sup")]},
    )
    view = left_out_view(document, [(1, 0, 5), (2, 0, 10), (4, 0, 8)])
    assert notes(view) == [note(3, (0.0, 0), left_out=True)]


# ---- notes a step empties (#2459, spec #2294 decisions 13 and 14) --------------------------
#
# The links step removes a note that holds only a link whole, so no chunk reads it and its
# hint is set aside, though "Footnote texts" is off: it shows as a note left out on Prepare.


def link_notes(mark: bool = True) -> Document:
    """ "It holds.2" marks a note that holds only a link, after a note read in full; without
    `mark` its "2" is set in the body size, so that mark is not found."""
    return make_document(
        [
            ("paragraph", "It works.1 It holds.2 Done."),
            Block(BlockKind.FOOTNOTE, "1 A note.", label="1"),
            Block(BlockKind.FOOTNOTE, "2https://example.org/a", label="2"),
            ("paragraph", "More of it."),
        ],
        tags={0: [(9, 10, "sup"), (20, 21, "sup")] if mark else [(9, 10, "sup")]},
    )


def test_a_note_a_step_empties_shows_not_read_with_the_sentence_holding_its_mark() -> None:
    spans = [(0, 0, 9), (1, 0, 1), (1, 2, 9), (0, 11, 20), (0, 22, 27), (3, 0, 11)]
    view = build_view(link_notes(), record(chunks=6), readalong(spans))
    assert notes(view) == [
        note(1, (0.0, 0), hint=1, text=(2, 2)),
        note(2, (3.0, 3), mark="2", left_out=True),
    ]


def test_a_note_a_step_empties_whose_mark_was_not_found_shows_by_2313_s_rule() -> None:
    """Its "2" in the running text is no superscript: the note shows with the first
    sentence read after its printed place."""
    spans = [(0, 0, 9), (1, 0, 1), (1, 2, 9), (0, 11, 27), (3, 0, 11)]
    view = build_view(link_notes(mark=False), record(chunks=5), readalong(spans))
    assert notes(view) == [
        note(1, (0.0, 0), hint=1, text=(2, 2)),
        note(2, (4.0, 4), mark="2", left_out=True),
    ]


def test_a_note_a_step_empties_marked_only_in_a_chapter_that_does_not_play_is_not_listed() -> None:
    document = make_document(
        [
            ("heading", "1 One"),
            ("paragraph", "It works."),
            Block(BlockKind.FOOTNOTE, "2https://example.org/a", label="2"),
            ("heading", "2 Two"),
            ("paragraph", "It holds.2"),
        ],
        sections=[Section("1 One", 1, 0, 3), Section("2 Two", 1, 3, 5)],
        tags={4: [(9, 10, "sup")]},
    )
    assert notes(build_view(document, record(chunks=2), readalong([(0, 0, 5), (1, 0, 9)]))) == []


@pytest.mark.parametrize("language", ["en", "de"])
def test_the_hint_is_found_by_its_span_and_a_chunk_holding_more_is_shared(language: str) -> None:
    """Spec decision 18: the hint is the chunk inside the introduction's span, whatever it
    says ("Fußnote 1." in German); a chunk that reads the hint and the note's first sentence
    together is the hint and the text's first chunk, flagged as shared."""
    alone = readalong([(0, 0, 9), (1, 0, 1), (1, 2, 9), (0, 11, 20), (2, 0, 1), (2, 2, 10)])
    view = build_view(two_notes(language), record(chunks=6), alone)
    assert [(n["hint"], n["shared"], n["first"]) for n in notes(view)] == [
        (1, False, 2),
        (4, False, 5),
    ]
    together = readalong([(0, 0, 9), (1, 0, 9), (0, 11, 20), (2, 0, 10)])
    view = build_view(two_notes(language), record(chunks=4), together)
    assert notes(view) == [
        note(1, (0.0, 0), hint=1, text=(1, 1), shared=True),
        note(2, (2.0, 2), hint=3, text=(3, 3), mark="2", shared=True),
    ]


def test_a_note_read_with_an_empty_hint_has_no_hint_chunk() -> None:
    """Spec decision 18 (#2333): an audiobook made with an empty hint reads each note from
    its text, its printed mark left out, as the cutter cut it. No chunk lies inside the span
    the introduction is read over, so no chunk is taken for the hint: the player tells a
    hint by its span, never by its words."""
    spans = [(0, 0, 9), (1, 2, 9), (0, 11, 20), (2, 2, 10), (0, 22, 27)]
    view = build_view(two_notes(), record(chunks=5), readalong(spans))
    assert notes(view) == [
        note(1, (0.0, 0), text=(1, 1)),
        note(2, (2.0, 2), text=(3, 3), mark="2"),
    ]


def drawn_marks(view: player.PlayerView) -> list[tuple[str, str, str]]:
    return [
        (part.mark, part.text, part.said)
        for chapter in view.chapters
        for block in chapter.blocks
        if block.kind == "footnote"
        for piece in block.pieces
        for part in piece.parts
        if part.mark
    ]


NOTE_HINT = (("en", "Note {number}."),)


@pytest.mark.parametrize(
    ("language", "hints", "said"),
    [
        ("en", (), "Footnote {}."),  # a record without hints: the defaults (decisions 3, 18)
        ("de", (), "Fußnote {}."),
        ("en", NOTE_HINT, "Note {}."),
        ("en-GB", NOTE_HINT, "Note {}."),
        ("de", NOTE_HINT, "Fußnote {}."),  # the other language's hint says nothing of it
        ("de", (("de", "Anm. {number}:"), ("en", "Note {number}.")), "Anm. {}:"),
    ],
)
def test_a_note_s_mark_shows_the_hint_the_audiobook_was_made_with(
    language: str, hints: tuple[tuple[str, str], ...], said: str
) -> None:
    spans = [(0, 0, 9), (1, 0, 1), (1, 2, 9), (0, 11, 20), (2, 0, 1), (2, 2, 10), (0, 22, 27)]
    made = record(chunks=7, made_with=__version__, footnote_hints=hints)
    view = build_view(two_notes(language), made, readalong(spans))
    assert drawn_marks(view) == [("said", "1", said.format(1)), ("said", "2", said.format(2))]
    assert [(n["hint"], n["first"]) for n in notes(view)] == [(1, 2), (4, 5)]


def test_an_empty_hint_shows_the_note_s_printed_mark_as_cut() -> None:
    """The voice said nothing for it: no "said" mark, and the note is read from its text."""
    spans = [(0, 0, 9), (1, 2, 9), (0, 11, 20), (2, 2, 10), (0, 22, 27)]
    made = record(chunks=5, made_with=__version__, footnote_hints=(("en", ""),))
    view = build_view(two_notes(), made, readalong(spans))
    assert [(mark, text.strip(), said) for mark, text, said in drawn_marks(view)] == [
        ("cut", "1", ""),
        ("cut", "2", ""),
    ]
    assert notes(view) == [
        note(1, (0.0, 0), text=(1, 1)),
        note(2, (2.0, 2), text=(3, 3), mark="2"),
    ]


def test_a_note_with_no_printed_mark_has_its_hint_put_before_it() -> None:
    """A note without a label gets "Footnote." at its block's start: an empty span, which
    is the hint all the same; its mark is ""."""
    document = make_document(
        [("paragraph", "It works."), Block(BlockKind.FOOTNOTE, "A note.", label="")]
    )
    spans = [(0, 0, 9), (1, 0, 0), (1, 0, 7)]
    view = build_view(document, record(chunks=3), readalong(spans))
    assert notes(view) == [note(1, (1.0, 1), hint=1, text=(2, 2), mark="")]


@pytest.mark.parametrize("label", ["*", "\u2020"])
def test_a_note_printed_with_a_symbol_has_no_number(label: str) -> None:
    """Spec decision 18: no voice reads "*" or "\u2020", so the note is named without one."""
    document = make_document(
        [
            ("paragraph", f"It works.{label} Done."),
            Block(BlockKind.FOOTNOTE, f"{label} A note.", label=label),
        ],
        tags={0: [(9, 10, "sup")]},
    )
    spans = [(0, 0, 9), (1, 0, 1), (1, 2, 9), (0, 11, 16)]
    view = build_view(document, record(chunks=4), readalong(spans))
    assert notes(view) == [note(1, (0.0, 0), hint=1, text=(2, 2), mark=label, number="")]


def test_a_note_printed_without_its_number_takes_it_from_the_mark_that_links_to_it() -> None:
    """Markdown and EPUB notes mostly print no number of their own: it stands at the mark
    (D-425), here in brackets (D-422), and is the one the hint says (#2316)."""
    document = make_document(
        [("paragraph", "It works.[7] Done."), Block(BlockKind.FOOTNOTE, "A note.")],
        tags={0: [(9, 12, ("sup", "a", "role:doc-noteref", "link:b1l0"))]},
    )
    spans = [(0, 0, 9), (1, 0, 0), (1, 0, 7), (0, 13, 18)]
    view = build_view(document, record(chunks=4), readalong(spans))
    assert notes(view) == [note(1, (0.0, 0), hint=1, text=(2, 2), mark="", number="7")]


def test_a_note_at_a_chapter_s_end_belongs_to_that_chapter() -> None:
    document = make_document(
        [
            ("heading", "1 One"),
            ("paragraph", "It works. It holds.1"),
            ("heading", "2 Two"),
            Block(BlockKind.FOOTNOTE, "1 A note.", label="1"),
            ("paragraph", "More."),
        ],
        sections=[Section("1 One", 1, 0, 2), Section("2 Two", 1, 2, 5)],
        tags={1: [(19, 20, "sup")]},
    )
    spans = [(0, 0, 5), (1, 0, 9), (1, 10, 19), (3, 0, 1), (3, 2, 9), (2, 0, 5), (4, 0, 5)]
    data = readalong(spans, (("One", 0), ("Two", 5)), [0, 0, 0, 0, 0, 1, 1])
    view = build_view(document, record(chunks=7), data)
    wanted = note(3, (2.0, 2), hint=3, text=(4, 4))
    assert notes(view) == [wanted]
    assert [player.chapter_data(view, n)["notes"] for n in (0, 1)] == [[wanted], []]


def test_a_note_moved_to_a_chapter_s_start_shows_at_its_own_first_chunk() -> None:
    """A move to a block's start has no sentence before it: the note shows where the
    voice reaches it, in the chapter it is read in."""
    document = make_document(
        [
            ("heading", "1 One"),
            Block(BlockKind.FOOTNOTE, "1 A note.", label="1"),
            ("heading", "2 Two"),
            ("paragraph", "More."),
        ],
        sections=[Section("1 One", 1, 0, 2), Section("2 Two", 1, 2, 4)],
    )
    spans = [(0, 0, 5), (1, 0, 1), (1, 2, 9), (2, 0, 5), (3, 0, 5)]
    data = readalong(spans, (("One", 0), ("Two", 1)), [0, 1, 1, 1, 1])
    view = build_view(document, record(chunks=5), data, [*BUILT_IN_STEPS, _ToTheStart()])
    wanted = note(1, (1.0, 1), hint=1, text=(2, 2))
    assert notes(view) == [wanted]
    assert [player.chapter_data(view, n)["notes"] for n in (0, 1)] == [[], [wanted]]


def test_a_note_in_a_chapter_that_does_not_play_is_not_listed() -> None:
    document = make_document(
        [
            ("heading", "1 One"),
            ("paragraph", "It works."),
            ("heading", "2 Two"),
            Block(BlockKind.FOOTNOTE, "1 A note.", label="1"),
        ],
        sections=[Section("1 One", 1, 0, 2), Section("2 Two", 1, 2, 4)],
    )
    view = build_view(document, record(chunks=2), readalong([(0, 0, 5), (1, 0, 9)]))
    assert notes(view) == []


# ---- the routes, after a real audio job --------------------------------------------------

pytestmark = pytest.mark.usefixtures("offline")


def server(tmp_path: Path, voice: FakeVoice | None = None) -> tuple[Any, Any]:
    voice = voice or FakeVoice()
    config = make_config(tmp_path)
    app = create_app(config, voice=lambda models_dir: voice.source())
    return program(app, config), config


def make(
    client: Any, data: bytes = b"", name: str = "paper.pdf", **settings: Any
) -> dict[str, Any]:
    doc = upload(client, data or paper_bytes(), name)
    body = {"kind": "audio", "document": doc["id"], "settings": settings}
    job = client.post("/api/v1/jobs", json=body).json()
    final = json.loads(events(client, job["id"])[-1][1])
    return {"doc": doc, "job": final}


def player_data(page: str) -> dict[str, Any]:
    found = re.search(
        r'<script id="player-data" type="application/json">(.*?)</script>', page, re.S
    )
    assert found is not None
    return json.loads(found[1])


def work_of(config: Any, document: str) -> Path:
    return config.work_root / document


def test_the_listen_page_after_an_audio_job(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    made = make(client)
    assert made["job"]["state"] == "done", made["job"]
    doc = made["doc"]["id"]
    page = client.get(f"/documents/{doc}/listen")
    assert page.status_code == 200
    text = page.text
    assert "Listen: paper.pdf" in text
    assert "read by a synthetic voice (Heart)" in text
    assert "Not in this audiobook" not in text  # the chapters left out go unnamed (#472)
    assert '<script src="/static/player.js" defer></script>' in text
    data = player_data(text)
    assert data["mode"] == "mp3"
    assert [c["title"] for c in data["chapters"]] == ["Introduction", "Methods"]
    for start, end, chapter, element in data["chunks"]:
        assert f'id="{element}"' in text
        assert start <= end
        assert chapter in (0, 1)
    # the citation the voice left out is struck in its sentence (#392, D-704b)
    sentence = (
        r'<span class="s" id="s\d+" data-chunk="\d+">'
        r'Things happen<s class="cut"> \(Smith, 2020\)</s>'
        r'<span class="visually-hidden" lang="en"> \(not read\)</span> and more\.'
    )
    assert re.search(sentence + "</span>", text)
    # the other pages link here
    assert f'href="/documents/{doc}/listen"' in client.get(f"/documents/{doc}").text
    assert f'href="/documents/{doc}/listen"' in client.get("/").text
    assert f'href="/documents/{doc}/listen"' in client.get(f"/jobs/{made['job']['id']}").text


def test_the_audiobook_route_serves_only_its_own_files(tmp_path: Path) -> None:
    client, config = server(tmp_path)
    made = make(client)
    doc = made["doc"]["id"]
    base = f"/api/v1/documents/{doc}/audiobook"
    names = [f["name"] for f in made["job"]["files"]]
    for name in names:
        answer = client.get(f"{base}/{name}")
        assert answer.status_code == 200, name
        assert answer.content == (book_folder(config.output_folder) / name).read_bytes()
    mp3 = next(n for n in names if n.endswith(".mp3"))
    assert client.get(f"{base}/{mp3}").headers["content-type"] == "audio/mpeg"
    part = client.get(f"{base}/{mp3}", headers={"Range": "bytes=0-9"})
    assert part.status_code == 206
    assert len(part.content) == 10
    # the player's audio carries the page-wide headers too (#172)
    assert part.headers["permissions-policy"] == PERMISSIONS_POLICY
    assert part.headers["cross-origin-embedder-policy"] == "require-corp"
    saved = client.get(f"{base}/{mp3}?download=true")
    assert saved.headers["content-disposition"].startswith("attachment")
    (book_folder(config.output_folder) / "other.mp3").write_bytes(b"x")
    for wrong in ("other.mp3", "..%2Fsettings.json", "%2E%2E", "audio.json", "document.json"):
        assert client.get(f"{base}/{wrong}").status_code == 404, wrong
    assert client.get(f"/api/v1/documents/0123456789abcdef/audiobook/{mp3}").status_code == 404
    other = make(client, make_pdf([Text("Another one.", 72, 100)]), "other.pdf")
    assert client.get(f"/api/v1/documents/{other['doc']['id']}/audiobook/{mp3}").status_code == 404
    (book_folder(config.output_folder) / mp3).unlink()
    assert client.get(f"{base}/{mp3}").status_code == 404


def test_the_record_finds_a_folder_the_saved_settings_dont_name(tmp_path: Path) -> None:
    client, config = server(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    made = make(client, output_folder=str(elsewhere))
    doc = made["doc"]["id"]
    record_file = work_of(config, doc) / player.RECORD
    stored = json.loads(record_file.read_text(encoding="utf-8"))
    assert stored == {
        "format": "sci2audio-web-audiobook",
        "version": 1,
        "document": doc,
        "folder": str(book_folder(elsewhere.absolute())),
    }
    assert client.get(f"/documents/{doc}/listen").text.count('class="s"') > 0
    record_file.unlink()
    (work_of(config, doc) / PROJECT).unlink()  # without both, saved and default hold nothing
    page = client.get(f"/documents/{doc}/listen").text
    assert "The audiobook files are no longer in" in page
    assert "player-data" not in page


@pytest.mark.parametrize(
    "change",
    [
        {"folder": "relative/folder"},
        {"document": "0123456789abcdef"},
        {"format": "something-else"},
        {"version": 2},
        {"folder": 42},
    ],
)
def test_a_record_that_is_not_ours_is_ignored(tmp_path: Path, change: dict[str, Any]) -> None:
    client, config = server(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    made = make(client, output_folder=str(elsewhere))
    doc = made["doc"]["id"]
    record_file = work_of(config, doc) / player.RECORD
    stored = json.loads(record_file.read_text(encoding="utf-8"))
    record_file.write_text(json.dumps({**stored, **change}), encoding="utf-8")
    (work_of(config, doc) / PROJECT).unlink()  # the project's own folders would find it
    assert "The audiobook files are no longer in" in client.get(f"/documents/{doc}/listen").text


def test_the_project_record_finds_the_audiobook_without_the_player_s_record(
    tmp_path: Path,
) -> None:
    """D-749: the project's own audiobook folders are looked in after the recorded one."""
    client, config = server(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    made = make(client, output_folder=str(elsewhere))
    doc = made["doc"]["id"]
    (work_of(config, doc) / player.RECORD).unlink()
    assert client.get(f"/documents/{doc}/listen").text.count('class="s"') > 0


def test_files_of_another_audiobook_under_the_same_names_are_refused(tmp_path: Path) -> None:
    client, config = server(tmp_path)
    made = make(client)
    doc = made["doc"]["id"]
    names = {f["name"] for f in made["job"]["files"]}
    readalong_name = next(n for n in names if n.endswith(".readalong.json"))
    path = book_folder(config.output_folder) / readalong_name
    data = json.loads(path.read_text(encoding="utf-8"))
    data["duration"] += 5
    path.write_text(json.dumps(data), encoding="utf-8")
    page = client.get(f"/documents/{doc}/listen").text
    assert "now belong to another audiobook" in page
    mp3 = next(n for n in names if n.endswith(".mp3"))
    assert client.get(f"/api/v1/documents/{doc}/audiobook/{mp3}").status_code == 404


def test_a_read_along_that_does_not_fit_the_document_is_refused(tmp_path: Path) -> None:
    client, config = server(tmp_path)
    made = make(client)
    doc = made["doc"]["id"]
    name = next(f["name"] for f in made["job"]["files"] if f["name"].endswith(".readalong.json"))
    path = book_folder(config.output_folder) / name
    data = json.loads(path.read_text(encoding="utf-8"))
    data["chunks"][0]["end_char"] = 10_000
    path.write_text(json.dumps(data), encoding="utf-8")
    assert "does not fit this document" in client.get(f"/documents/{doc}/listen").text


def test_a_record_of_another_file_is_refused(tmp_path: Path) -> None:
    client, config = server(tmp_path)
    doc = make(client)["doc"]["id"]
    audio = work_of(config, doc) / "audio.json"
    data = json.loads(audio.read_text(encoding="utf-8"))
    data["source"]["sha256"] = "f" * 64
    audio.write_text(json.dumps(data), encoding="utf-8")
    assert (
        "The record of this audiobook can&#39;t be read"
        in client.get(f"/documents/{doc}/listen").text
    )


@pytest.mark.parametrize("name", ["../escape.mp3", "sub/x.mp3", "C:x.mp3"])
def test_file_names_with_a_folder_part_are_refused(tmp_path: Path, name: str) -> None:
    client, config = server(tmp_path)
    doc = make(client)["doc"]["id"]
    audio = work_of(config, doc) / "audio.json"
    data = json.loads(audio.read_text(encoding="utf-8"))
    data["files"]["mp3"][0] = name
    audio.write_text(json.dumps(data), encoding="utf-8")
    assert (
        "The record of this audiobook can&#39;t be read"
        in client.get(f"/documents/{doc}/listen").text
    )


@pytest.mark.skipif(sys.platform == "win32", reason="symbolic links need extra rights")
def test_a_link_out_of_the_folder_is_not_followed(tmp_path: Path) -> None:
    client, config = server(tmp_path)
    made = make(client)
    doc = made["doc"]["id"]
    mp3 = next(f["name"] for f in made["job"]["files"] if f["name"].endswith(".mp3"))
    secret = tmp_path / "secret.mp3"
    secret.write_bytes(b"not yours")
    (book_folder(config.output_folder) / mp3).unlink()
    os.symlink(secret, book_folder(config.output_folder) / mp3)
    assert client.get(f"/api/v1/documents/{doc}/audiobook/{mp3}").status_code == 404
    # #1296: the linked chapter counts as gone and the others play without it (the page
    # said the files were no longer there before)
    page = client.get(f"/documents/{doc}/listen").text
    files = [chapter["file"] for chapter in player_data(page)["chapters"]]
    assert files
    assert not any(mp3 in str(file) for file in files)


def test_no_audiobook_yet(tmp_path: Path) -> None:
    client, _ = server(tmp_path)
    doc = upload(client, paper_bytes(), "paper.pdf")
    page = client.get(f"/documents/{doc['id']}/listen")
    assert page.status_code == 200
    assert "There is no audiobook of this document yet." in page.text
    assert "player.js" not in page.text
    assert client.get("/documents/0123456789abcdef/listen").status_code == 404


def test_a_failed_job_writes_no_record(tmp_path: Path) -> None:
    voice = FakeVoice()
    voice.fail_to_make = EngineError("broken")
    client, config = server(tmp_path, voice)
    made = make(client)
    assert made["job"]["state"] == "failed"
    assert not (work_of(config, made["doc"]["id"]) / player.RECORD).exists()


def test_a_full_disk_while_noting_the_folder_leaves_the_job_done(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(*args: object) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(audiobook, "write_record", full)
    client, config = server(tmp_path)
    made = make(client)
    assert made["job"]["state"] == "done"
    doc = made["doc"]["id"]
    assert not (work_of(config, doc) / player.RECORD).exists()
    # the default output folder is the fallback (D-295)
    assert "player-data" in client.get(f"/documents/{doc}/listen").text


def test_text_from_the_file_is_escaped(tmp_path: Path) -> None:
    client, _ = server(tmp_path)
    made = make(
        client, make_pdf([Text("Bold <script>alert(1)</script> claims.", 72, 100)]), "x.pdf"
    )
    page = client.get(f"/documents/{made['doc']['id']}/listen").text
    assert "<script>alert(1)" not in page
    assert "&lt;script&gt;alert(1)" in page


def settle(path: Path, ns: int | None = None) -> int:
    """Give the file a time long enough ago that the caches keep it (`RACY_NS`)."""
    ns = time.time_ns() - 10 * RACY_NS if ns is None else ns
    os.utime(path, ns=(ns, ns))
    return ns


def asked(path: Path, memory: FileMemory) -> Any:
    """The file as one request sees it, with what the server remembers across requests
    (`memory`): what the routes and pages ask of a read-along file since #1538."""
    seen = Disk(memory).file(path.parent, path.name)
    assert seen is not None
    return seen


def test_the_readalong_file_is_read_once_per_version(tmp_path: Path) -> None:
    path = tmp_path / "Book.readalong.json"
    path.write_text(to_json(readalong([(0, 0, 1)])), encoding="utf-8")
    settle(path)
    memory = FileMemory()
    first = asked(path, memory).readalong
    assert asked(path, memory).readalong is first
    path.write_text(to_json(readalong([(0, 0, 1), (0, 1, 2)])), encoding="utf-8")
    os.utime(path, ns=(1, 1))
    assert len(asked(path, memory).readalong.chunks) == 2


def same_size_texts() -> tuple[bytes, bytes]:
    """Two read-along files of the same size in bytes (written as bytes, so Windows adds
    no carriage returns)."""
    first = to_json(readalong([(0, 0, 1)])).encode()
    second = to_json(readalong([(0, 0, 2)])).encode()
    assert first != second
    assert len(first) == len(second)
    return first, second


def test_a_readalong_file_made_again_with_the_same_size_and_time_is_read_again(
    tmp_path: Path,
) -> None:
    """#407: the audio job replaces the file whole; where the clock gives the new file the
    old one's time (Windows) and it has the same size, its new identity tells them apart."""
    path = tmp_path / "Book.readalong.json"
    first, second = same_size_texts()
    path.write_bytes(first)
    seen = settle(path)
    memory = FileMemory()
    assert asked(path, memory).readalong.chunks[0].span == Span(0, 0, 1)
    new = tmp_path / "Book.readalong.json.new"
    new.write_bytes(second)
    os.replace(new, path)  # as write_texts does: a new file in the old one's place
    settle(path, seen)
    assert os.stat(path).st_size == len(first)
    assert asked(path, memory).readalong.chunks[0].span == Span(0, 0, 2)


def test_a_fresh_readalong_file_rewritten_in_place_is_read_again(tmp_path: Path) -> None:
    """A rewrite in place keeps the identity, and within one clock tick the time and size
    too: a file changed in the last two seconds is read each time (#407, as #403)."""
    path = tmp_path / "Book.readalong.json"
    first, second = same_size_texts()
    path.write_bytes(first)
    seen = os.stat(path).st_mtime_ns
    memory = FileMemory()
    before = asked(path, memory)
    assert before.readalong.chunks[0].span == Span(0, 0, 1)
    assert before.sha256 == hashlib.sha256(first).hexdigest()
    with path.open("r+b") as stream:  # in place: the same inode
        stream.write(second)
    os.utime(path, ns=(seen, seen))
    after = asked(path, memory)
    assert after.readalong.chunks[0].span == Span(0, 0, 2)
    # the hash (the stamp's 16 digits) asked for before the rewrite is not kept for the
    # new bytes (#601)
    assert after.sha256 == hashlib.sha256(second).hexdigest()


def test_a_broken_document_record_is_named(tmp_path: Path) -> None:
    client, config = server(tmp_path)
    doc = make(client)["doc"]["id"]
    (work_of(config, doc) / "document.json").write_text("{", encoding="utf-8")
    assert (
        "The record of this audiobook can&#39;t be read"
        in client.get(f"/documents/{doc}/listen").text
    )


# ---- the steps the audiobook was made with (#666) ---------------------------------------


def said_parts(view: player.PlayerView) -> list[tuple[str, str]]:
    return [
        (part.text, part.said)
        for chapter in view.chapters
        for block in chapter.blocks
        for piece in block.pieces
        for part in piece.parts
        if part.mark == "said"
    ]


def test_the_read_along_uses_the_plugin_steps_it_is_given() -> None:
    from web_helpers import AMPERSAND_TEXT, plugin_steps

    document = make_document([("paragraph", AMPERSAND_TEXT)])
    data = readalong([(0, 0, len(AMPERSAND_TEXT))])
    made = record(chunks=1, made_with=__version__)
    assert said_parts(build_view(document, made, data, plugin_steps())) == [("&", "and")]
    assert said_parts(build_view(document, made, data)) == []


def test_the_read_along_shows_a_slash_read_as_a_word() -> None:
    # the printed slash stays on the page, the tooltip says what the voice reads (#653, #392)
    text = "den Menschen/Gruppen"
    document = make_document([("paragraph", text)], "de")
    data = readalong([(0, 0, len(text))])
    made = record(chunks=1, made_with=__version__)
    assert said_parts(build_view(document, made, data)) == [("/", "und")]


def test_joined_hyphens_takes_the_steps_it_is_given() -> None:
    text = "asking questions, and con-\ntributing code."
    document = make_document([("paragraph", text)])
    hyphen = text.index("-")
    assert joined_hyphens(document, frozenset()) == {0: frozenset({hyphen, hyphen + 1})}
    assert joined_hyphens(document, frozenset(), steps=()) == {}


def plugin_server(tmp_path: Path) -> tuple[Any, Any]:
    from web_helpers import plugin_steps

    voice = FakeVoice()
    config = make_config(tmp_path)
    app = create_app(
        config, runner=JobRunner(plugin_steps()), voice=lambda models_dir: voice.source()
    )
    return program(app, config), config


def ampersand_pdf() -> bytes:
    from web_helpers import AMPERSAND_TEXT

    return make_pdf([Text(AMPERSAND_TEXT, 72, 100, size=11)])


def test_the_listen_page_uses_the_servers_plugin_steps(tmp_path: Path) -> None:
    client, _ = plugin_server(tmp_path)
    made = make(client, ampersand_pdf(), "salt.pdf")
    assert made["job"]["state"] == "done", made["job"]
    page = client.get(f"/documents/{made['doc']['id']}/listen").text
    assert '<span class="said"' in page
    assert "and" in page[page.index('<span class="said"') :].split(">", 1)[0]


def test_an_audiobook_made_without_plugins_shows_no_plugin_edits(tmp_path: Path) -> None:
    client, config = plugin_server(tmp_path)
    made = make(client, ampersand_pdf(), "salt.pdf")
    doc = made["doc"]["id"]
    record_file = work_of(config, doc) / "audio.json"
    data = json.loads(record_file.read_text(encoding="utf-8"))
    data["settings"]["plugins"] = False  # as `sci2audio convert --no-plugins` records it
    data.pop("plugins", None)
    record_file.write_text(json.dumps(data), encoding="utf-8")
    page = client.get(f"/documents/{doc}/listen").text
    assert '<span class="said"' not in page


def test_a_record_without_a_plugin_list_uses_the_built_in_steps(tmp_path: Path) -> None:
    """No released record was made with a plugin: a record without the list (#669) names
    none (D-852)."""
    client, config = server(tmp_path)
    made = make(client)
    work = work_of(config, made["doc"]["id"])
    record = work / "audio.json"
    doc = made["doc"]["id"]
    assert audio_record_of(record.read_text(encoding="utf-8"), doc).plugins == frozenset()
    data = json.loads(record.read_text(encoding="utf-8"))
    data["plugins"] = [{"step": "ampersand-and", "distribution": "x", "version": "1"}]
    record.write_text(json.dumps(data), encoding="utf-8")
    assert audio_record_of(record.read_text(encoding="utf-8"), doc).plugins == frozenset(
        {"ampersand-and"}
    )
    data["plugins"] = "not a list"
    record.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(PlayerError):
        audio_record_of(record.read_text(encoding="utf-8"), doc)


def test_a_plugin_installed_after_the_audiobook_shows_no_edit(tmp_path: Path) -> None:
    """#696: a book made without the plugin, opened by a server
    that has it, shows only what the voice said."""
    from web_helpers import plugin_steps

    voice = FakeVoice()
    config = make_config(tmp_path)
    before = create_app(config, voice=lambda models_dir: voice.source())
    made = make(program(before, config), ampersand_pdf(), "salt.pdf")
    assert made["job"]["state"] == "done", made["job"]
    after = create_app(
        config, runner=JobRunner(plugin_steps()), voice=lambda models_dir: voice.source()
    )
    page = program(after, config).get(f"/documents/{made['doc']['id']}/listen").text
    assert "Salt &amp; pepper" in page
    assert '<span class="said"' not in page


@pytest.mark.parametrize(("language", "word"), [("en", "Listen"), ("de", "Anhören")])
def test_the_listen_tab_is_named_by_the_documents_title_as_prepare_is(
    tmp_path: Path, language: str, word: str
) -> None:
    """#1613: Prepare named the tab by the document's title and Listen by its file name, so
    the tab changed its name between the two pages of one document. Both use the title, and
    the file name where the document has none."""
    client, config = server(tmp_path)
    doc = make(client)["doc"]["id"]
    client.cookies.set("sci2audio-language", language)

    def tab(path: str) -> str:
        found = re.search(r"<title>(.*?)</title>", client.get(path).text, re.S)
        assert found is not None
        return html.unescape(found[1])

    write_about(work_of(config, doc), About("Sleep & reaction time"))
    assert tab(f"/documents/{doc}/listen") == f"{word}: Sleep & reaction time · sci2audio"
    assert ": Sleep & reaction time · sci2audio" in tab(f"/documents/{doc}")
    (work_of(config, doc) / ABOUT).unlink()
    assert tab(f"/documents/{doc}/listen") == f"{word}: paper.pdf · sci2audio"


def test_the_read_along_marks_a_defined_term_only_where_it_was_said_in_full() -> None:
    """#1703: a use the audiobook kept short is shown as printed, with no mark; the chapters
    are counted in the order the read-along has them, as the job counted them."""
    first = "A Multi-Layer Perceptron (MLP) is ours. The MLP works."
    second = "The MLP is old. The MLP is new."
    document = make_document(
        [("heading", "1 One"), ("paragraph", first), ("heading", "2 Two"), ("paragraph", second)],
        sections=(Section("1 One", 1, 0, 2), Section("2 Two", 1, 2, 4)),
    )
    data = readalong(
        [(0, 0, 5), (1, 0, len(first)), (2, 0, 5), (3, 0, len(second))],
        chapters=(("One", 0), ("Two", 2)),
        chapter_of=(0, 0, 1, 1),
    )
    made = record(chunks=4, made_with=__version__)
    long = "Multi-Layer Perceptron"
    assert said_parts(build_view(document, made, data)) == [
        (" (MLP)", ", abbreviated as MLP,"),
        ("MLP", long),
    ]
    twice = record(chunks=4, made_with=__version__, acronym_full_uses=2)
    assert said_parts(build_view(document, twice, data)) == [
        (" (MLP)", ", abbreviated as MLP,"),
        ("MLP", long),
        ("MLP", long),
        ("MLP", long),
    ]
    whole = record(chunks=4, made_with=__version__, acronym_scope="audiobook")
    assert said_parts(build_view(document, whole, data)) == [(" (MLP)", ", abbreviated as MLP,")]


def test_the_audio_record_keeps_the_acronym_settings_and_reads_old_ones_as_the_defaults(
    tmp_path: Path,
) -> None:
    client, config = server(tmp_path)
    made = make(client)
    doc = made["doc"]["id"]
    data = json.loads((work_of(config, doc) / "audio.json").read_text(encoding="utf-8"))
    assert "acronym_full_uses" not in data["settings"]  # named only when not the default
    old = audio_record_of(json.dumps(data), doc)
    assert (old.acronym_full_uses, old.acronym_scope) == (1, "chapter")
    data["settings"].update(acronym_full_uses=3, acronym_scope="audiobook")
    new = audio_record_of(json.dumps(data), doc)
    assert (new.acronym_full_uses, new.acronym_scope) == (3, "audiobook")
    for broken in ({"acronym_full_uses": 9}, {"acronym_scope": "page"}):
        data["settings"].update({"acronym_full_uses": 1, "acronym_scope": "chapter", **broken})
        with pytest.raises(PlayerError):
            audio_record_of(json.dumps(data), doc)


def test_the_audio_record_keeps_the_kinds_skipped_silently(tmp_path: Path) -> None:
    """#2328: `audio.json` names them only when there are some (#2329); a value no job
    would write, or a kind both switched off and skipped silently, makes it broken."""
    client, config = server(tmp_path)
    made = make(client)
    doc = made["doc"]["id"]
    data = json.loads((work_of(config, doc) / "audio.json").read_text(encoding="utf-8"))
    assert "skipped_silently" not in data["settings"]
    assert audio_record_of(json.dumps(data), doc).skipped_silently == frozenset()
    data["settings"]["skipped_silently"] = ["code", "formulas"]
    silent = audio_record_of(json.dumps(data), doc).skipped_silently
    assert silent == frozenset({"code", "formulas"})
    for broken in ("code", None, [1], {"code": True}, ["footnote-texts"]):  # the last is off
        data["settings"]["skipped_silently"] = broken
        with pytest.raises(PlayerError) as raised:
            audio_record_of(json.dumps(data), doc)
        assert raised.value.key == "listen.broken"


def test_the_webs_note_names_the_kinds_skipped_silently_only_when_there_are_some(
    tmp_path: Path,
) -> None:
    """#2328: what a growing book is drawn with (#724); a note that is not as written is
    none, as for the categories switched off."""
    doc = "0123456789abcdef"
    plain = Made("af_heart", frozenset({"links"}), frozenset(), "1.0")
    player.write_record(tmp_path, doc, tmp_path / "out", plain)
    text = (tmp_path / player.RECORD).read_text(encoding="utf-8")
    assert "skipped_silently" not in json.loads(text)["made"]
    assert player.web_record_of(text, doc)[1] == plain
    for ai in ({}, {"ai": True, "ai_model": "a-model"}):
        silent = dataclasses.replace(plain, skipped_silently=frozenset({"code"}), **ai)
        player.write_record(tmp_path, doc, tmp_path / "out", silent)
        text = (tmp_path / player.RECORD).read_text(encoding="utf-8")
        assert json.loads(text)["made"]["skipped_silently"] == ["code"]
        assert player.web_record_of(text, doc)[1] == silent
    for broken in ("code", [1], None, ["links"]):  # the last is switched off too
        data = json.loads(text)
        data["made"]["skipped_silently"] = broken
        assert player.web_record_of(json.dumps(data), doc)[1] is None


# ---- the footnote hints an audiobook was made with (#2335) ---------------------------------

WRONG_HINTS = (["en"], "Note", None, {"fr": "Note"}, {"en": 3}, {"en": "{number}"})


def test_the_audio_record_keeps_the_footnote_hints(tmp_path: Path) -> None:
    """`audio.json` names them only when they are not the defaults (#2334); one a job would
    refuse makes the record broken, as for the acronym settings."""
    client, config = server(tmp_path)
    doc = make(client)["doc"]["id"]
    data = json.loads((work_of(config, doc) / "audio.json").read_text(encoding="utf-8"))
    assert "footnote_hints" not in data["settings"]
    old = audio_record_of(json.dumps(data), doc)
    assert old.footnote_hints == ()
    assert old.footnote_hint("en") is None
    data["settings"]["footnote_hints"] = {"en": "Note {number}.", "de": ""}
    new = audio_record_of(json.dumps(data), doc)
    assert new.footnote_hints == (("de", ""), ("en", "Note {number}."))
    assert [new.footnote_hint(tag) for tag in ("en-GB", "de", "fr")] == ["Note {number}.", "", None]
    for wrong in WRONG_HINTS:
        data["settings"]["footnote_hints"] = wrong
        with pytest.raises(PlayerError) as raised:
            audio_record_of(json.dumps(data), doc)
        assert raised.value.key == "listen.broken"


def test_the_webs_note_names_the_footnote_hints_only_when_there_are_some(tmp_path: Path) -> None:
    """What a growing book is drawn with (#724), kept as the kinds skipped silently are."""
    doc = "0123456789abcdef"
    plain = Made("af_heart", frozenset({"links"}), frozenset(), "1.0")
    player.write_record(tmp_path, doc, tmp_path / "out", plain)
    text = (tmp_path / player.RECORD).read_text(encoding="utf-8")
    assert "footnote_hints" not in json.loads(text)["made"]
    assert player.web_record_of(text, doc)[1] == plain
    hinted = dataclasses.replace(plain, footnote_hints=(("de", ""), ("en", "Note {number}.")))
    player.write_record(tmp_path, doc, tmp_path / "out", hinted)
    text = (tmp_path / player.RECORD).read_text(encoding="utf-8")
    assert json.loads(text)["made"]["footnote_hints"] == {"de": "", "en": "Note {number}."}
    assert player.web_record_of(text, doc)[1] == hinted
    for wrong in WRONG_HINTS:
        data = json.loads(text)
        data["made"]["footnote_hints"] = wrong
        assert player.web_record_of(json.dumps(data), doc)[1] is None


def test_the_webs_note_names_the_acronym_settings_only_when_not_the_defaults(
    tmp_path: Path,
) -> None:
    """#2436: a growing book marks the abbreviations as its job reads them; a value no job
    takes makes the note none, as `audio.json`'s makes the record broken."""
    doc = "0123456789abcdef"
    plain = Made("af_heart", frozenset({"links"}), frozenset(), "1.0")
    assert (plain.acronym_full_uses, plain.acronym_scope) == (1, "chapter")
    player.write_record(tmp_path, doc, tmp_path / "out", plain)
    text = (tmp_path / player.RECORD).read_text(encoding="utf-8")
    assert not {"acronym_full_uses", "acronym_scope"} & set(json.loads(text)["made"])
    assert player.web_record_of(text, doc)[1] == plain
    for changed in ({"acronym_full_uses": 3}, {"acronym_scope": "audiobook"}):
        own = dataclasses.replace(plain, **changed)
        player.write_record(tmp_path, doc, tmp_path / "out", own)
        text = (tmp_path / player.RECORD).read_text(encoding="utf-8")
        assert {k: v for k, v in json.loads(text)["made"].items() if "acronym" in k} == changed
        assert player.web_record_of(text, doc)[1] == own
    for broken in ({"acronym_full_uses": 9}, {"acronym_full_uses": "3"}, {"acronym_scope": 1}):
        data = json.loads(text)
        data["made"].update(broken)
        assert player.web_record_of(json.dumps(data), doc)[1] is None


def noted_pdf(*more: list[Text | Rect]) -> bytes:
    """A page with a note that prints its number, read where it is printed, as its mark is
    set in the body size; then the pages `more`."""
    page: list[Text | Rect] = [
        Text("Introduction", 72, 72, size=16),
        Text("It works on every page we tried 1. It holds for the rest.", 72, 100),
    ]
    for k in range(25):
        line = f"Then the text goes on, line {k}, in the body size."
        page.append(Text(line, 72, 114 + 14 * k))
    page += [
        Rect(72, 700, 140, 700.5),
        Text("1", 72, 712, size=6),
        Text(" A note on the pages we tried.", 72 + pdf_width("1", size=6), 714, size=8),
    ]
    return make_pdf(page, *more)


def said_on_the_page(client: Any, doc: str) -> list[str]:
    page = client.get(f"/documents/{doc}/listen")
    assert page.status_code == 200, page.text
    # its frame in the interface's language around the words (#2460)
    said = r'<span lang="en">\(read as “</span>(.*?)<span lang="en">”\)</span>'
    return sorted(set(re.findall(said, html.unescape(page.text))))


def save_hints(client: Any, hints: dict[str, str]) -> None:
    saved = client.put("/api/v1/settings", json={"footnote_hints": hints})
    assert saved.status_code == 200, saved.text


def test_a_hint_changed_in_settings_later_changes_nothing_on_the_listen_page(
    tmp_path: Path,
) -> None:
    """Spec decision 18: a change applies to audiobooks made after it. The first audiobook
    has no hint in its record, as one made before the setting has none (decision 3)."""
    client, config = server(tmp_path)
    with client:
        doc = make(client, noted_pdf())["doc"]["id"]
        path = work_of(config, doc) / "audio.json"
        assert "footnote_hints" not in json.loads(path.read_text(encoding="utf-8"))["settings"]
        assert said_on_the_page(client, doc) == ["Footnote 1."]
        save_hints(client, {"en": "Note {number}."})
        assert said_on_the_page(client, doc) == ["Footnote 1."]
        body = {"kind": "audio", "document": doc, "overwrite": True}
        job = client.post("/api/v1/jobs", json=body).json()
        assert json.loads(events(client, job["id"])[-1][1])["state"] == "done"
        assert said_on_the_page(client, doc) == ["Note 1."]
        save_hints(client, {"en": "Remark {number}."})
        assert said_on_the_page(client, doc) == ["Note 1."]
        save_hints(client, {})
        assert said_on_the_page(client, doc) == ["Note 1."]
