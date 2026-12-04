"""Page markers in the core objects (#135): where a file says a printed page starts."""

from __future__ import annotations

import pytest

from sci2audio.core import (
    Block,
    BlockKind,
    Content,
    Document,
    Page,
    PageMarker,
    PageStart,
    Part,
    Picture,
    Source,
    SourceFormat,
    TextLine,
    TextRun,
    from_data,
    printed_page_at,
    to_data,
)


def line(item: str, text: str) -> TextLine:
    return TextLine(item, (TextRun(text),))


def content(*pages: Page) -> Content:
    return Content(Source("book.epub", SourceFormat.EPUB), pages)


def test_a_marker_names_an_item_of_its_page_and_a_place_in_its_text() -> None:
    page = Page(
        1,
        lines=(line("a", "One two"),),
        pictures=(Picture("i"),),
        markers=(PageMarker("xii", "a", 4), PageMarker("47", "i"), PageMarker("48")),
    )
    assert [m.label for m in page.markers] == ["xii", "47", "48"]


@pytest.mark.parametrize(
    "marker",
    [
        PageMarker("5", "b"),  # not on the page
        PageMarker("5", "a", 8),  # past the line's text
        PageMarker("5", "i", 1),  # a picture holds no text
    ],
)
def test_a_marker_that_points_nowhere_is_refused(marker: PageMarker) -> None:
    with pytest.raises(ValueError, match="marker"):
        Page(1, lines=(line("a", "One two"),), pictures=(Picture("i"),), markers=(marker,))


@pytest.mark.parametrize(
    ("label", "item", "offset"),
    [("", "a", 0), (" 5", "a", 0), ("5\n6", "a", 0), ("5", "a", -1), ("5", "", 2)],
)
def test_a_marker_needs_a_one_line_label_and_a_place(label: str, item: str, offset: int) -> None:
    with pytest.raises(ValueError, match="page marker"):
        PageMarker(label, item, offset)


def test_markers_are_left_out_of_the_export_where_a_page_has_none() -> None:
    plain = Page(1, lines=(line("a", "One"),))
    assert "markers" not in to_data(plain)  # an older saved job reads as before
    marked = Page(1, lines=(line("a", "One"),), markers=(PageMarker("xii", "a", 2),))
    data = to_data(marked)
    assert data["markers"] == [{"item": "a", "label": "xii", "offset": 2}]
    assert from_data(Page, data) == marked


def document(*pages: Page, blocks: tuple[Block, ...]) -> Document:
    return Document(content(*pages), "en", blocks)


def test_page_starts_are_the_markers_in_reading_order_as_places_in_blocks() -> None:
    first = Page(
        1,
        lines=(line("a", "One two"), line("b", "three")),
        markers=(PageMarker("1", "a"), PageMarker("2", "b", 2), PageMarker("3")),
    )
    second = Page(2, lines=(line("c", "four"),), markers=(PageMarker("4", "c", 4),))
    doc = document(
        first,
        second,
        blocks=(
            Block(BlockKind.PARAGRAPH, "One two\nthree", (Part("a"), Part("b", 8))),
            Block(BlockKind.PARAGRAPH, "four", (Part("c"),)),
        ),
    )
    assert doc.page_starts() == (
        PageStart("1", 0, 0),
        PageStart("2", 0, 10),
        PageStart("3", 1, 0),  # after page 1's last item: where the next page's text starts
        PageStart("4", 1, 4),
    )


def test_a_marker_after_the_last_text_of_the_book_starts_no_page() -> None:
    page = Page(1, lines=(line("a", "One"),), markers=(PageMarker("9"),))
    doc = document(page, blocks=(Block(BlockKind.PARAGRAPH, "One", (Part("a"),)),))
    assert doc.page_starts() == ()


def test_a_document_without_markers_has_no_page_starts() -> None:
    page = Page(1, lines=(line("a", "One"),), stated_label="iv")
    doc = document(page, blocks=(Block(BlockKind.PARAGRAPH, "One", (Part("a"),)),))
    assert doc.page_starts() == ()


def test_the_printed_page_at_a_place_is_the_last_one_started_at_or_before_it() -> None:
    starts = (PageStart("xii", 1, 5), PageStart("1", 1, 9), PageStart("2", 4, 0))
    assert printed_page_at(starts, 0, 50) == ""  # before the first marker: not known
    assert printed_page_at(starts, 1, 4) == ""
    assert printed_page_at(starts, 1, 5) == "xii"
    assert printed_page_at(starts, 1, 8) == "xii"
    assert printed_page_at(starts, 1, 9) == "1"
    assert printed_page_at(starts, 3, 0) == "1"
    assert printed_page_at(starts, 4, 0) == "2"
    assert printed_page_at((), 4, 0) == ""


def test_two_markers_at_one_place_give_the_later_one() -> None:
    starts = (PageStart("5", 2, 0), PageStart("6", 2, 0))
    assert printed_page_at(starts, 2, 0) == "6"
