"""The Listen page names the printed pages an EPUB marks (#1718, a follow-up of #135): a page
that starts at a block's start is marked before the block, as a PDF's page is; one that
starts inside a block is marked at its place in the text. A PDF and a file without markers
are marked as before (`test_web_player.py`)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from epub_maker import make_epub
from test_epub_page_markers_golden import BACK, CHAPTER, FRONT
from test_web_listen import CITATION, TEXT, _Edits, steps_with
from test_web_player import _Mover, make, readalong, record, server

from sci2audio import __version__
from sci2audio.core import Block, BlockKind, Document, EditKind, PageMarker, Section
from sci2audio.extraction import read_epub
from sci2audio.layout import build_document
from sci2audio.output import ReadAlong
from sci2audio.testing.documents import make_document
from sci2audio.textprep import BUILT_IN_STEPS, Category
from sci2audio.web.player import BlockView, Part, PlayerView, build_view


def with_markers(document: Document, *markers: PageMarker) -> Document:
    """The document with these markers on its first page (`make_document` puts every block's
    lines there unless told otherwise; line ids are `b<block>l<line>`)."""
    first, *rest = document.content.pages
    content = replace(document.content, pages=(replace(first, markers=markers), *rest))
    return replace(document, content=content)


def whole_blocks(
    document: Document, chapters: tuple[tuple[str, int], ...] = (("One", 0),)
) -> ReadAlong:
    """A read-along with one chunk per block, its whole text."""
    spans = [(n, 0, len(block.text)) for n, block in enumerate(document.blocks)]
    owners = [sum(first <= n for _, first in chapters) - 1 for n in range(len(spans))]
    return readalong(spans, chapters, owners)


def shown_blocks(view: PlayerView) -> dict[int, BlockView]:
    out: dict[int, BlockView] = {}
    for chapter in view.chapters:
        for block in ([chapter.title_block] if chapter.title_block else []) + chapter.blocks:
            out[block.index] = block
    return out


def page_parts(block: BlockView) -> list[str]:
    return [part.said for piece in block.pieces for part in piece.parts if part.mark == "page"]


def test_each_printed_page_an_epub_marks_is_shown_where_it_starts() -> None:
    document = build_document(read_epub(make_epub(FRONT, CHAPTER, BACK), "markers.epub"))
    chapters = (("Preface", 0), ("1 Walking and listening", 2), ("Afterword", 5))
    view = build_view(document, record(chunks=7), whole_blocks(document, chapters))
    blocks = shown_blocks(view)
    # at a block's start: before the block, as a PDF's page; the spine documents' own
    # numbers (1, 2, 3) are never shown
    assert {n: b.page for n, b in blocks.items() if b.page} == {0: "xi", 2: "1", 5: "4"}
    # inside a block: at its place, inside the sentence, which keeps its text
    preface = document.blocks[1].text
    (piece,) = blocks[1].pieces
    assert piece.text == preface
    assert piece.parts == (Part(preface[:80]), Part("", "page", "xii"), Part(preface[80:]))
    assert [page_parts(blocks[n]) for n in (3, 4, 6)] == [["2"], ["3"], []]
    assert blocks[4].pieces[0].parts[2].text.startswith("3 The last page")


def test_a_page_starting_where_nothing_is_shown_is_marked_on_the_next_block_shown() -> None:
    """A marker in page furniture or after the last character of a block starts its page
    with the next block shown; of two pages that start at one place the later one is shown,
    the page that text is printed on (as `printed_page_at`). Before the first marker the
    page is not known and nothing is shown (#135)."""
    document = make_document(
        [
            ("paragraph", "Before any mark."),
            ("furniture", "12"),
            ("paragraph", "Page twelve starts. Then thirteen."),
            ("paragraph", "Fourteen ends."),
            ("paragraph", "After."),
        ]
    )
    document = with_markers(
        document,
        PageMarker("11", "b0l0", 7),
        PageMarker("12", "b1l0", 0),
        PageMarker("13", "b2l0", 20),
        PageMarker("14", "b3l0", 14),
        PageMarker("15", "b4l0", 0),
    )
    blocks = shown_blocks(build_view(document, record(chunks=4), whole_blocks(document)))
    assert sorted(blocks) == [0, 2, 3, 4]
    assert [blocks[n].page for n in (0, 2, 3, 4)] == ["", "12", "", "15"]
    assert [page_parts(blocks[n]) for n in (0, 2, 3, 4)] == [["11"], ["13"], [], []]
    assert blocks[0].pieces[0].parts == (Part("Before "), Part("", "page", "11"), Part("any mark."))


def test_a_page_starting_in_a_note_read_elsewhere_is_marked_on_the_next_block_shown() -> None:
    """A note shown where the voice reads it (#213) starts no page where it is printed: the
    page starts with the next block shown there, as for a PDF."""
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
    document = with_markers(document, PageMarker("7", "b0l0", 0), PageMarker("8", "b3l0", 2))
    spans = [(0, 0, 5), (1, 0, 9), (3, 0, 9), (1, 11, 20), (2, 0, 5), (4, 0, 5)]
    data = readalong(spans, (("One", 0), ("Two", 4)), [0, 0, 0, 0, 1, 1])
    moved = shown_blocks(build_view(document, record(chunks=6), data, [*BUILT_IN_STEPS, _Mover()]))
    assert (moved[0].page, moved[4].page, page_parts(moved[3])) == ("7", "8", [])
    # read where it is printed, the note shows its page where it starts
    plain = shown_blocks(build_view(document, record(chunks=6), data))
    assert (plain[4].page, page_parts(plain[3])) == ("", ["8"])


def test_a_page_starting_inside_a_notice_box_is_marked_on_the_next_block() -> None:
    """A table read as its notice shows a box, not its text: a page that starts inside it
    starts with the next block; one that starts with it is marked before the box."""
    blocks = [
        ("paragraph", "See the table."),
        ("table", "a b\n1 2"),
        Block(BlockKind.CAPTION, "Table 2: Results.", describes=1, label="Table 2"),
    ]
    document = make_document(blocks)
    inside = with_markers(document, PageMarker("5", "b1l1", 1))
    view = build_view(inside, record(chunks=3), whole_blocks(inside))
    shown = shown_blocks(view)
    assert shown[1].notice
    assert (shown[1].page, shown[2].page) == ("", "5")
    at_start = with_markers(document, PageMarker("5", "b1l0", 0))
    shown = shown_blocks(build_view(at_start, record(chunks=3), whole_blocks(at_start)))
    assert (shown[1].page, shown[2].page) == ("5", "")


def test_a_page_starting_inside_text_the_voice_left_out_is_marked_before_it() -> None:
    """The struck text stays one piece: the page is marked where it begins."""
    document = make_document([("heading", "1 Results"), ("paragraph", TEXT)])
    document = with_markers(document, PageMarker("9", "b1l0", CITATION[0] + 4))
    steps = steps_with(_Edits(Category.CITATIONS, (*CITATION, EditKind.REMOVE, "")))
    made = record(chunks=2, made_with=__version__)
    view = build_view(document, made, whole_blocks(document), steps)
    (piece,) = shown_blocks(view)[1].pieces
    # the built-in unit step reads "ms" as "milliseconds" just before the citation
    assert piece.parts[-4:] == (
        Part("ms", "said", "milliseconds"),
        Part("", "page", "9"),
        Part(TEXT[CITATION[0] : CITATION[1]], "cut"),
        Part(TEXT[CITATION[1] :]),
    )


def test_the_listen_page_of_an_epub_names_its_printed_pages(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    made = make(client, make_epub(FRONT, CHAPTER, BACK), "markers.epub")
    assert made["job"]["state"] == "done", made["job"]
    text = client.get(f"/documents/{made['doc']['id']}/listen").text
    marks = ["xi", "1", "4"]
    # the interface's word, which names its language in the document's text (#2460)
    mark = '<p class="page-mark" lang="en"><span>Page {}</span></p>'
    assert all(mark.format(page) in text for page in marks)
    assert text.count('class="page-mark"') == len(marks)
    for page in ("xii", "2", "3"):
        # the label is drawn by the style sheet, so a sentence's text (the reading line, a
        # capture's sentence) never holds it
        assert f'<span class="page-at" data-page="Page {page}" lang="en"></span>' in text
