"""Broken markup reads the same on every Python version (#175, D-777).

The standard library's `html.parser` changed its handling of broken markup in CPython
security releases, twice: 3.12.12/3.13.6 and again 3.12.16/3.13.18 (measured on nine
interpreters, plans/extraction-batch-b14-plan.md). The readers use a copy of CPython 3.13.18's
parser (`sci2audio.extraction.htmlparser`), so these rows give the same `Content` on every
Python. On CI's 3.12.16 the stdlib parser happens to give the same rows, so the rows alone
would not catch a return to it: the import checks below do.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from sci2audio.extraction import epub, htmlparser, markup

pytestmark = pytest.mark.timeout(60)

EXTRACTION = Path(markup.__file__).parent


def lines_after_a(text: str) -> list[list[str]]:
    """The runs of each line `PageReader` reads from `<p>A</p>` + `text`, after the "A"."""
    reader = markup.PageReader(1, "c1.xhtml", markup.Anchors())
    reader.read("<p>A</p>" + text)
    first, *rest = reader.page().lines
    assert first.text == "A"
    return [[run.text for run in line.runs] for line in rest]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # the eight rows of #175
        pytest.param("<!-- x\n\ny", [], id="unclosed comment"),
        pytest.param("<a href", [], id="start tag cut at the end"),
        pytest.param("<![CDATA[x", [["x"]], id="unclosed CDATA"),
        pytest.param("<!x", [], id="bogus declaration"),
        pytest.param("<!--->B", [["B"]], id="comment <!--->"),
        pytest.param("<!-- a --!>B", [["B"]], id="comment closed by --!>"),
        pytest.param("<textarea><b>x</b></textarea>", [["<b>x</b>"]], id="textarea"),
        pytest.param("<a b='x>B", [], id="unclosed attribute quote"),
        # more rows that differ between patch levels
        pytest.param("<title><b>x</b></title>B", [["<b>x</b>", "B"]], id="title"),
        pytest.param("</p", [], id="end tag cut at the end"),
        pytest.param("<?x", [], id="unclosed processing instruction"),
        pytest.param("<!-->B", [["B"]], id="comment <!-->"),
        pytest.param("<!DOCTYPE x", [], id="unclosed doctype"),
        pytest.param("<plaintext><b>x</b>", [["<b>x</b>"]], id="plaintext"),
        pytest.param("<xmp><b>x</b></xmp>B", [["<b>x</b>", "B"]], id="xmp"),
    ],
)
def test_broken_markup_reads_as_cpython_3_13_18_reads_it(
    text: str, expected: list[list[str]]
) -> None:
    assert lines_after_a(text) == expected


def test_the_readers_use_the_copied_parser() -> None:
    assert issubclass(markup.PageReader, htmlparser.HTMLParser)
    assert issubclass(epub._NavReader, htmlparser.HTMLParser)


def imported_modules(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
    return found


@pytest.mark.parametrize("path", sorted(EXTRACTION.glob("*.py")), ids=lambda path: path.name)
def test_no_reader_imports_the_standard_library_parser(path: Path) -> None:
    assert not imported_modules(path) & {"html.parser", "_markupbase"}


def test_the_copy_names_its_source_and_keeps_the_psf_notice() -> None:
    text = (EXTRACTION / "htmlparser.py").read_text(encoding="utf-8")
    head = text[:6000]
    assert "Copied from CPython 3.13.18" in head
    assert "Copyright (c) 2001-2024 Python Software Foundation; All Rights Reserved" in head
    assert "PYTHON SOFTWARE FOUNDATION LICENSE VERSION 2" in head
    assert "Summary of the changes made to Python" in head
    # it needs only these, identical from 3.12.10 to 3.13.18; mutmut adds its own import to
    # the files it mutates, which is not the copy's
    imported = imported_modules(EXTRACTION / "htmlparser.py")
    assert {name for name in imported if name.split(".")[0] != "mutmut"} == {
        "re",
        "html",
        "html.entities",
    }


def line_tags(reader: markup.PageReader) -> list[tuple[str, tuple[str, ...]]]:
    """Each line's text with the tags of its first run: a `br` tag marks a line that
    continues the element of the line before it (D-307)."""
    return [(line.text, line.runs[0].tags) for line in reader.page().lines]


def test_a_line_ended_by_a_flush_does_not_continue_unless_it_says_so() -> None:
    """`continued` is for a <br> or a line feed in <pre>; the end of a block ends the
    element too (#632, #1047). The reader's read never shows the default after a line it
    keeps, as it resets the continuation itself where it calls it, so the flushes are called
    here and the lines show what each left for the next."""
    reader = markup.PageReader(1, "c1.xhtml", markup.Anchors())
    reader.feed("one")
    reader.flush()
    reader.feed("two")
    reader.flush(continued=True)
    reader.feed("three")
    reader.flush()
    assert line_tags(reader) == [("one", ()), ("two", ()), ("three", ("br",))]


def test_a_flush_that_finds_no_text_keeps_a_continuation_only_if_told_to() -> None:
    reader = markup.PageReader(1, "c1.xhtml", markup.Anchors())
    reader.feed("one")
    reader.flush(continued=True)
    reader.flush(continued=True)  # no text: the next line still continues "one"
    reader.feed("two")
    reader.flush(continued=True)
    reader.flush()  # no text, and not continued: the continuation ends here
    reader.feed("three")
    reader.flush()
    assert line_tags(reader) == [("one", ()), ("two", ("br",)), ("three", ())]


def page_reader(text: str) -> markup.PageReader:
    reader = markup.PageReader(1, "c1.xhtml", markup.Anchors())
    reader.read(text)
    return reader


def test_text_before_any_element_is_a_plain_first_line() -> None:
    """Nothing came before it, so it continues no element: no `br` tag (#632)."""
    (line,) = page_reader("Bare text").page().lines
    assert [(run.text, run.tags) for run in line.runs] == [("Bare text", ())]


def test_a_picture_before_any_text_comes_before_the_line() -> None:
    reader = page_reader('<img src="a.png"/>Text')
    assert reader.order == ["p1-i1", "p1-l1"]


def test_the_first_line_is_counted_from_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(markup, "MAX_LINE", 10)
    assert page_reader("a" * 10).page().lines[0].text == "a" * 10
    with pytest.raises(markup.TooMuchText):
        page_reader("a" * 11)


def test_as_many_open_elements_as_the_item_limit_are_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(markup, "MAX_ITEMS", 3)
    page_reader("<span>" * 3)
    with pytest.raises(markup.TooMuchText):
        page_reader("<span>" * 4)


def test_a_pre_inside_a_pre_does_not_end_the_outer_one_early() -> None:
    reader = page_reader("<pre><pre>b</pre>x\ny</pre>")
    assert [line.text for line in reader.page().lines] == ["b", "x", "y"]


# ---- the PageReader survivors of mutation run 45478712337 (#1047) ------------------------


@pytest.mark.parametrize("skipped", ["head", "template"])
def test_nothing_inside_a_skipped_element_is_read_not_even_a_picture(skipped: str) -> None:
    """Every element inside a skipped one is skipped too, whatever its own name."""
    reader = page_reader(f'<{skipped}><img src="a.png"/><p id="x">T</p></{skipped}><p>B</p>')
    page = reader.page()
    assert ([line.text for line in page.lines], page.pictures) == (["B"], ())
    assert reader.anchors.items == {}


def test_a_skipped_element_with_nothing_around_it_is_skipped() -> None:
    """The first element of a file has no parent to take its tags from."""
    assert [line.text for line in page_reader("<template>T</template>B").page().lines] == ["B"]


@pytest.mark.parametrize("style", ["i", "em", "cite", "dfn", "var", "address"])
def test_italic_is_inherited_by_the_elements_inside(style: str) -> None:
    (line,) = page_reader(f"<{style}><span>a</span></{style}>").page().lines
    assert [(run.text, run.italic) for run in line.runs] == [("a", True)]


def test_bold_is_inherited_by_the_elements_inside() -> None:
    (line,) = page_reader("<b><span>a</span></b>").page().lines
    assert [(run.text, run.bold) for run in line.runs] == [("a", True)]


@pytest.mark.parametrize(
    ("element", "ref"),
    [
        pytest.param('<svg><image href="a.png"/></svg>', "a.png", id="SVG 2 href"),
        pytest.param('<svg><image xlink:href="b.png"/></svg>', "b.png", id="SVG 1.1 xlink:href"),
        pytest.param('<img src="c.png" href="d.png"/>', "c.png", id="src comes first"),
        pytest.param('<img alt="x"/>', "", id="no source"),
        pytest.param('<img src="data:image/png;base64,AAAA"/>', "", id="data address"),
    ],
)
def test_a_picture_is_found_where_its_source_says(element: str, ref: str) -> None:
    (picture,) = page_reader(element).page().pictures
    assert picture.ref == ref


@pytest.mark.parametrize(
    ("value", "tags"),
    [
        pytest.param("true", ("p", "aria-hidden"), id="true"),
        pytest.param(" TRUE ", ("p", "aria-hidden"), id="any case and white space"),
        pytest.param("false", ("p",), id="false"),
        pytest.param(None, ("p",), id="no attribute"),
    ],
)
def test_aria_hidden_is_a_tag_only_when_true(value: str | None, tags: tuple[str, ...]) -> None:
    attribute = "" if value is None else f' aria-hidden="{value}"'
    (line,) = page_reader(f"<p{attribute}>a</p>").page().lines
    assert line.runs[0].tags == tags


def test_an_element_keeps_no_more_tags_than_the_limit_its_ancestors_included(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The heavily tagged parent of test_extraction_epub.py checks this at the real limit;
    this is the same at a small one, fast enough for a mutation run."""
    monkeypatch.setattr(markup, "MAX_TAGS", 3)
    (line,) = page_reader('<p epub:type="a b c"><span epub:type="d">x</span></p>').page().lines
    assert line.runs[0].tags == ("p", "epub:a", "epub:b")
