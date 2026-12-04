"""An EPUB's page markers are recorded at their place in the text (#135).

A page-break marker (`epub:type="pagebreak"` or `role="doc-pagebreak"`) names the page of
the printed edition that starts there. Most are empty elements whose number is only in
`aria-label` or `title`; those left no trace before. Each made-up EPUB is built here by
`epub_maker` (D-316).
"""

from __future__ import annotations

import pytest
from epub_maker import make_epub
from hypothesis import given
from hypothesis import strategies as st
from linear_time import assert_linear

from sci2audio.core import Content, PageMarker
from sci2audio.extraction import ExtractionError, read_epub
from sci2audio.extraction import markup as markup_module

pytestmark = pytest.mark.timeout(60)


def read(*bodies: str) -> Content:
    return read_epub(make_epub(*bodies), "book.epub")


def markers(*bodies: str) -> list[tuple[PageMarker, ...]]:
    return [page.markers for page in read(*bodies).pages]


def test_an_empty_marker_is_recorded_where_it_stands_in_its_line() -> None:
    content = read(
        '<p>The end of one page <span epub:type="pagebreak" id="pg12" title="12"/>and the'
        " start of the next.</p>"
    )
    (page,) = content.pages
    assert page.markers == (PageMarker("12", "p1-l1", 20),)
    assert page.lines[0].text[20:] == "and the start of the next."
    # the text is as it was before: the marker adds no run
    assert page.lines[0].text == "The end of one page and the start of the next."


@pytest.mark.parametrize(
    "marker",
    [
        '<span epub:type="pagebreak" title="xii"></span>',
        '<span role="doc-pagebreak" aria-label="xii"></span>',
        '<span epub:type="pagebreak" role="doc-pagebreak" aria-label=" xii " title="12"/>',
        '<a id="p" epub:type="z3998:x pagebreak" title="xii"></a>',
    ],
)
def test_the_label_is_the_aria_label_else_the_title_as_printed(marker: str) -> None:
    assert markers(f"<p>One {marker}two</p>") == [(PageMarker("xii", "p1-l1", 4),)]


def test_a_marker_between_two_blocks_starts_its_page_at_the_next_item() -> None:
    assert markers(
        '<p>One</p><div epub:type="pagebreak" title="2"></div><p>Two</p>'
        '<hr role="doc-pagebreak" aria-label="3"/><img src="a.png" alt=""/>'
    ) == [(PageMarker("2", "p1-l2"), PageMarker("3", "p1-i1"))]


def test_a_marker_at_the_start_of_a_line_and_before_the_first_one() -> None:
    assert markers(
        '<span epub:type="pagebreak" title="1"/><p><span epub:type="pagebreak" title="2"/>One</p>'
    ) == [(PageMarker("1", "p1-l1"), PageMarker("2", "p1-l1"))]


def test_a_marker_after_the_last_item_of_its_spine_document_names_no_item() -> None:
    assert markers('<p>One</p><span epub:type="pagebreak" title="2"/>', "<p>Two</p>") == [
        (PageMarker("2"),),
        (),
    ]


def test_a_marker_before_a_space_stands_at_the_next_word() -> None:
    assert markers('<p>One<span epub:type="pagebreak" title="2"/> two</p>') == [
        (PageMarker("2", "p1-l1", 4),)
    ]


def test_a_marker_at_the_end_of_a_line_stands_at_its_end() -> None:
    assert markers('<p>One <span epub:type="pagebreak" title="2"/> </p><p>Two</p>') == [
        (PageMarker("2", "p1-l1", 3),)
    ]


def test_a_marker_that_holds_its_number_is_recorded_too_and_its_text_stays() -> None:
    content = read(
        '<p>One <span epub:type="pagebreak">47</span> two</p>'
        '<div role="doc-pagebreak"> 48 </div><p>Three</p>'
    )
    (page,) = content.pages
    assert [line.text for line in page.lines] == ["One 47 two", "48", "Three"]
    assert page.markers == (PageMarker("47", "p1-l1", 4), PageMarker("48", "p1-l2"))


def test_a_stated_label_wins_over_the_text_the_marker_holds() -> None:
    assert markers('<p><span epub:type="pagebreak" title="xii">[12]</span> One</p>') == [
        (PageMarker("xii", "p1-l1"),)
    ]


@pytest.mark.parametrize(
    "marker",
    [
        '<span epub:type="pagebreak"/>',  # names no page
        '<span epub:type="pagebreak" title="  "/>',
        f'<span epub:type="pagebreak" title="{"9" * 65}"/>',  # no page label is this long
        f'<span epub:type="pagebreak">{"9" * 65}</span>',
        '<span class="pagebreak" title="5"/>',  # a class is styling, not what the file says
    ],
)
def test_a_marker_without_a_usable_label_is_not_recorded(marker: str) -> None:
    assert [m for page in markers(f"<p>One {marker} two</p>") for m in page] == []


def test_a_label_is_one_line_with_its_white_space_folded() -> None:
    assert markers('<p><span epub:type="pagebreak" title="page\n  12"/>One</p>') == [
        (PageMarker("page 12", "p1-l1"),)
    ]


def test_markers_in_the_head_or_a_script_are_not_recorded() -> None:
    assert markers(
        '<p>One</p><script><span epub:type="pagebreak" title="2"/></script><p>Two</p>'
    ) == [()]


def test_a_marker_in_preformatted_text_counts_its_white_space() -> None:
    content = read('<pre>a  b\n  c<span epub:type="pagebreak" title="2"/>d</pre>')
    (page,) = content.pages
    assert [line.text for line in page.lines] == ["a  b", "  cd"]
    assert page.markers == (PageMarker("2", "p1-l2", 3),)


def test_a_spine_document_of_markers_only_keeps_them_for_the_text_that_follows() -> None:
    assert markers('<span epub:type="pagebreak" title="1"/>', "<p>One</p>") == [
        (PageMarker("1"),),
        (),
    ]


def test_markers_count_towards_the_books_items(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(markup_module, "MAX_ITEMS", 20)
    body = "<p>One" + '<span epub:type="pagebreak" title="2"/>' * 30 + "</p>"
    with pytest.raises(ExtractionError, match="more than 20 pieces of text"):
        read(body)


def test_many_markers_in_one_line_are_read_in_linear_time() -> None:
    def book(size: int) -> str:
        return "<p>" + 'x <span epub:type="pagebreak" title="2"/>' * size + "</p>"

    (page,) = assert_linear(read, book, 40_000).pages
    assert len(page.markers) == 40_000
    assert page.markers[-1].offset == len(page.lines[0].text)


words = st.sampled_from(["a", "bc", " ", "  ", "\n", " d", "e ", "\u00a0"])
pieces = st.lists(st.tuples(words, st.booleans()), min_size=1, max_size=12)


@given(pieces)
def test_a_marker_stands_before_the_text_that_follows_it(parts: list[tuple[str, bool]]) -> None:
    """Each marker's offset splits its line where the file does: the text before it, less
    its outer spaces, is what the line starts with, and the marker never stands on a space
    the folding kept."""
    body = "".join(
        ('<span epub:type="pagebreak" title="5"/>' if marked else "") + f"<i>{text}</i>"
        for text, marked in parts
    )
    (page,) = read(f"<p>{body}</p>").pages
    before = []  # the text before each marker, as its own paragraph would read
    for index, (_, marked) in enumerate(parts):
        if marked:
            start = "".join(f"<i>{text}</i>" for text, _ in parts[:index])
            lines = read(f"<p>{start}</p>").pages[0].lines
            before.append(lines[0].text if lines else "")
    assert len(page.markers) == len(before)
    for marker, prefix in zip(page.markers, before, strict=True):
        if not marker.item:
            assert not page.lines
            continue
        text = page.lines[0].text
        assert text.startswith(prefix)
        assert text[len(prefix) : marker.offset].strip(" ") == ""
        assert text[marker.offset : marker.offset + 1] != " "
