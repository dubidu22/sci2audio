"""Running heads set smaller than the body that stand close above it, and a first page's banner
that prints the same words (#2098, eLife).

eLife sets its running head in 8 pt over 9 pt text with 0.72 to 0.82 em of white under it, less
than `apart`: such a line is a running head when it repeats word for word, numbers too, at its
height on `head_pages` pages and on `head_share` of the document's, each with `head_white` em
of white under it. A continued table header standing close to its rows (#156) stays text.
"""

import pytest
from test_layout import LEFT, RIGHT, column, content, head_roles, line, page_with_head, roles, texts

from sci2audio.core import BlockKind
from sci2audio.layout import build_document

SMALL = 9.0  # points: 0.9 of the body, below `small` (0.95)
TOP = 40.0


def close_head_page(number: int, head: str | None, white: float) -> list:
    """A page whose text starts `white` em (of the 10 pt body) under a small head at y 40;
    with no head, the text starts there."""
    if head is None:
        return column(f"p{number}-", LEFT, RIGHT, TOP, 50)
    below = TOP + SMALL + white * 10
    return [line(head, LEFT, TOP, 300, size=SMALL), *column(f"p{number}-", LEFT, RIGHT, below, 50)]


@pytest.mark.parametrize("white", [0.85, 0.72])  # the ruling's, and eLife's least (page 5)
def test_a_small_head_close_above_the_text_on_most_pages_is_a_running_head(white: float) -> None:
    """Word for word at the top of 6 of 7 pages, less than `apart` above the text."""
    pages = [close_head_page(n, "Tests in Print" if n > 1 else None, white) for n in range(1, 8)]
    doc = build_document(content(*pages))
    assert head_roles(doc) == ["Tests in Print"] * 6


def test_a_small_continued_table_header_close_to_its_rows_on_most_pages_is_text() -> None:
    """#156's shape: the same small header 2 pt above its rows on 6 of 7 pages stays text."""
    pages = [close_head_page(n, "Model Accuracy F1" if n > 1 else None, 0.2) for n in range(1, 8)]
    doc = build_document(content(*pages))
    assert texts(doc, BlockKind.FURNITURE) == []
    assert texts(doc).count("Model Accuracy F1") == 6


def test_a_small_line_close_above_the_text_on_too_few_pages_is_text() -> None:
    """3 of 7 pages: `head_pages`, but less than `head_share` of the document's."""
    pages = [close_head_page(n, "Tests in Print" if n > 4 else None, 0.85) for n in range(1, 8)]
    doc = build_document(content(*pages))
    assert texts(doc, BlockKind.FURNITURE) == []


def test_a_small_line_numbered_by_page_close_above_the_text_is_text() -> None:
    """Word for word means the numbers too: "Step 2" to "Step 7" are no running head."""
    pages = [close_head_page(n, f"Step {n}" if n > 1 else None, 0.85) for n in range(1, 8)]
    doc = build_document(content(*pages))
    assert texts(doc, BlockKind.FURNITURE) == []


def banner_page(banner: str, size: float = 8.0) -> list:
    """A first page with a banner at y 55, lower than the heads of the other pages (eLife's
    stands 13 pt lower), and its text from y 100."""
    return [line(banner, 400, 55, 470, size=size), *column("p1-", LEFT, RIGHT, 100, 40)]


def test_a_first_page_banner_printing_the_running_head_is_a_footer() -> None:
    """eLife's "FEATURE ARTICLE" on page 1, its head "Feature article" on the other pages:
    the same words, case and spacing aside, so furniture, a footer as #1960's banner."""
    heads = [close_head_page(n, "Feature article", 0.85) for n in range(2, 8)]
    doc = build_document(content(banner_page("FEATURE  ARTICLE"), *heads))
    assert texts(doc, BlockKind.FURNITURE) == ["FEATURE  ARTICLE", *["Feature article"] * 6]
    assert roles(doc) == ["footer", *["running-head"] * 6]


def test_a_first_page_line_printing_the_running_head_larger_than_a_head_is_text() -> None:
    """The title on page 1, the same words as the running head but set larger, is read."""
    heads = [page_with_head(n, "A Title of Tests", size=8) for n in range(2, 8)]
    doc = build_document(content(banner_page("A Title of Tests", size=14), *heads))
    assert texts(doc, BlockKind.FURNITURE) == ["A Title of Tests"] * 6
    assert texts(doc)[0] == "A Title of Tests"


def test_a_first_page_banner_with_other_words_is_text() -> None:
    """A banner that is not the running head says nothing of its own: it is read."""
    heads = [close_head_page(n, "Feature article", 0.85) for n in range(2, 8)]
    doc = build_document(content(banner_page("RESEARCH ARTICLE"), *heads))
    assert "RESEARCH ARTICLE" in texts(doc)
    assert "RESEARCH ARTICLE" not in texts(doc, BlockKind.FURNITURE)
