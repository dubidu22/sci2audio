"""A made-up EPUB with page markers, from the file to the places its printed pages start
(#135): the golden file.

The book is written here for sci2audio, so no third-party text enters the repository
(D-316). It holds every shape of marker the reader knows: empty ones whose number is in
`title` or `aria-label`, inside a sentence, between two paragraphs, before a heading and
after the last text of a spine document, Roman numbers for the front matter, and one that
holds its number as text. The golden file shows what extraction records and where layout
says each printed page starts. Accept a wanted change with
`uv run pytest --snapshot-update` and explain the diff in the PR.
"""

from __future__ import annotations

import re
from functools import cache

import pytest
from content_description import describe
from epub_maker import make_epub
from syrupy.assertion import SnapshotAssertion

from sci2audio.core import Content, Document, printed_page_at
from sci2audio.extraction import read_epub
from sci2audio.layout import build_document
from sci2audio.textprep import BUILT_IN_STEPS, StepContext, run_steps, spoken_text
from sci2audio.textprep.readings import read_in_place

pytestmark = pytest.mark.timeout(60)

FRONT = (
    '<section epub:type="preface"><span epub:type="pagebreak" id="pg-xi" title="xi"/>'
    "<h1>Preface</h1>"
    "<p>This small book was written to test page markers. It has a preface of two pages"
    ' <span epub:type="pagebreak" id="pg-xii" title="xii"/>and one chapter of three.</p>'
    "</section>"
)
CHAPTER = (
    '<section epub:type="chapter">'
    '<div role="doc-pagebreak" id="pg-1" aria-label="1"></div>'
    "<h1>1 Walking and listening</h1>"
    "<p>A listener who walks hears about one hundred and fifty words in a minute, so a"
    " page of four hundred words takes "
    '<span role="doc-pagebreak" epub:type="pagebreak" id="pg-2" aria-label="2" title="two"/>'
    "less than three minutes.</p>"
    "<p>Some editions print the number in the text itself."
    ' <span epub:type="pagebreak" id="pg-3">3</span> The last page is short.</p>'
    '<span epub:type="pagebreak" id="pg-4" title="4"/>'
    "</section>"
)
BACK = "<h1>Afterword</h1><p>Nothing here was taken from another book.</p>"
MARKER = re.compile(r"<(span|div)\b[^>]*pagebreak[^>]*(/>|></\1>)")


@cache
def content() -> Content:
    return read_epub(make_epub(FRONT, CHAPTER, BACK), "markers.epub")


@cache
def document() -> Document:
    return build_document(content())


def golden_text() -> str:
    doc = document()
    # without the file's hash: the zip made here carries the time it was made
    out = [describe(content()).split("\n", 1)[1], "page starts"]
    for start in doc.page_starts():
        text = doc.blocks[start.block].text
        out.append(
            f"  {start.label!r}  block {start.block}+{start.offset}"
            f"  {text[start.offset : start.offset + 40]!r}"
        )
    return "\n".join(out) + "\n"


def test_golden_file(snapshot: SnapshotAssertion) -> None:
    assert golden_text() == snapshot


def test_every_marker_of_the_book_is_recorded_as_printed() -> None:
    labels = [marker.label for page in content().pages for marker in page.markers]
    assert labels == ["xi", "xii", "1", "2", "3", "4"]


def test_the_printed_page_of_each_block() -> None:
    doc = document()
    starts = doc.page_starts()
    pages = [(block.text[:12], printed_page_at(starts, n, 0)) for n, block in enumerate(doc.blocks)]
    assert pages == [
        ("Preface", "xi"),
        ("This small b", "xi"),
        ("1 Walking an", "1"),
        ("A listener w", "1"),
        ("Some edition", "2"),
        ("Afterword", "4"),
        ("Nothing here", "4"),
    ]


def test_empty_markers_change_neither_the_blocks_nor_what_is_read() -> None:
    """The same book without its empty markers gives the same blocks, sections and spoken
    script: a marker is recorded beside the text, never in it."""
    bare = build_document(
        read_epub(make_epub(*(MARKER.sub("", body) for body in (FRONT, CHAPTER, BACK))), "m.epub")
    )
    doc = document()
    assert [m.label for p in bare.content.pages for m in p.markers] == ["3"]  # it holds text
    assert doc.blocks == bare.blocks
    assert doc.sections == bare.sections
    assert spoken(doc) == spoken(bare)


def test_a_block_read_on_its_own_keeps_only_the_markers_of_its_items() -> None:
    """`read_in_place` reads a few blocks in a small document of their items: a marker in
    an item left out must not point at nothing there."""
    doc = document()
    heading = doc.blocks[2]
    assert read_in_place(doc, StepContext("en"), [(heading, "1")]) == ["1"]


def spoken(doc: Document) -> str:
    return spoken_text(run_steps(doc, StepContext("en"), BUILT_IN_STEPS, strict=True).script())
