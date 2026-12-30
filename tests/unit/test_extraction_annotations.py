"""An EPUB's formulas read once (#2479, part 1): the annotation beside a formula repeats it in
TeX, StarMath or content MathML and is never read; MathML written with a namespace prefix is
read as MathML; and a record made by the reader before that still gets its formulas drawn.

The markup is our own, written as Pandoc (one <semantics> with a TeX annotation in
`application/x-tex`) and LaTeXML (content MathML in an <annotation-xml>, then TeX; older
versions with the prefix `m:`) are documented to write it, not taken from files they made.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from epub_maker import make_epub, xhtml
from hypothesis import given
from hypothesis import strategies as st

from sci2audio.core import BlockKind, Content, Document
from sci2audio.extraction import extract_epub_formulas, read_epub
from sci2audio.extraction.markup import Anchors, PageReader, Recorder
from sci2audio.layout import build_document

pytestmark = pytest.mark.timeout(60)

NS = 'xmlns="http://www.w3.org/1998/Math/MathML"'
TEX = 'encoding="application/x-tex"'


def pandoc(maths: str, tex: str, display: str = "inline") -> str:
    return (
        f'<math display="{display}" {NS}><semantics>{maths}'
        f"<annotation {TEX}>{tex}</annotation></semantics></math>"
    )


X = pandoc("<mi>x</mi>", "x")
LATEXML = (
    '<math id="S1.p1.m1" class="ltx_Math" alttext="x" display="inline"><semantics id="S1.p1.m1a">'
    '<mi id="S1.p1.m1.1">x</mi><annotation-xml encoding="MathML-Content" id="S1.p1.m1b">'
    '<ci id="S1.p1.m1.1.cmml">x</ci></annotation-xml>'
    f'<annotation {TEX} id="S1.p1.m1c">x</annotation>'
    '<annotation encoding="application/x-llamapun" id="S1.p1.m1d">italic_x</annotation>'
    "</semantics></math>"
)


def read(*bodies: str) -> Content:
    return read_epub(make_epub(*bodies), "book.epub")


def texts(content: Content) -> list[str]:
    return [line.text for page in content.pages for line in page.lines]


def laid_out(*bodies: str) -> Document:
    return build_document(read(*bodies))


# ---- an annotation is never read (decision 1) ---------------------------------------------------


@pytest.mark.parametrize(
    "maths",
    [
        X,
        LATEXML,
        # pretty-printed, and an annotation outside <semantics>
        f"<math>\n <semantics>\n  <mi>x</mi>\n  <annotation {TEX}>\n x\n </annotation>\n"
        " </semantics>\n</math>",
        "<math><mi>x</mi><annotation>x</annotation></math>",
        "<math><semantics><mi>x</mi><annotation/></semantics></math>",
        # what a browser does not show either
        "<math><semantics><mi>x</mi><annotation>x<script>x</script></annotation></semantics></math>",
        "<math><semantics><mi>x</mi><annotation><![CDATA[x < 1]]></annotation></semantics></math>",
    ],
)
def test_an_annotation_is_not_read_with_its_formula(maths: str) -> None:
    assert texts(read(f"<p>Let {maths} be real.</p>")) == ["Let x be real."]


def test_nothing_comes_from_an_annotation_that_holds_a_page() -> None:
    """No line, picture, anchor or page marker, and the paragraph stays one line."""
    inside = (
        '<p id="deep">x squared</p><br/><img src="x.png" alt="x"/><hr/><table><tr><td>x</td></tr>'
        '</table><span epub:type="pagebreak" title="12"/><svg><title>x</title></svg><p>open'
    )
    content = read(
        "<h1>One</h1><p>Let <math><semantics><mi>x</mi>"
        f'<annotation-xml encoding="application/xhtml+xml">{inside}</annotation-xml></semantics>'
        '</math> be real.</p><p>See <a href="#deep">there</a>.</p>'
    )
    (page,) = content.pages
    assert texts(content) == ["One", "Let x be real.", "See there."]
    assert (page.pictures, page.markers) == ((), ())
    assert "href:#deep" in page.lines[2].runs[1].tags


def test_a_formula_of_an_annotation_alone_reads_nothing() -> None:
    """As a browser shows nothing."""
    alone = f"<math><semantics><annotation {TEX}>x</annotation></semantics></math>"
    assert texts(read(f"<p>{alone}</p><p>Words {alone} go on.</p>")) == ["Words go on."]


def test_an_annotation_outside_maths_is_text() -> None:
    assert texts(read("<p>An <annotation>element</annotation> of another kind.</p>")) == [
        "An element of another kind."
    ]


@pytest.mark.parametrize(
    "broken",
    [
        "<p>Let <math><semantics><mi>x</mi><annotation>x</math> be real.</p><p>Next.</p>",
        "<p>Let <math><semantics><mi>x</mi><annotation>x</semantics></math> be real.</p>"
        "<p>Next.</p>",
    ],
)
def test_words_after_an_annotation_left_open_are_read(broken: str) -> None:
    assert texts(read(broken)) == ["Let x be real.", "Next."]


def test_a_paragraph_that_ends_inside_an_annotation_ends_there() -> None:
    broken = "<p>Let <math><semantics><mi>x</mi><annotation>x</p>Loose words.<p>Next.</p>"
    assert texts(read(broken)) == ["Let x", "Loose words.", "Next."]


PIECES = st.lists(
    st.sampled_from(
        [
            "words ",
            " more",
            "\n",
            "<br/>",
            "</p><p>",
            '<i id="a">so</i>',
            '<img src="a.png"/>',
            '<span epub:type="pagebreak" title="7"/>',
            "<math><semantics><mi>x</mi>{0}</semantics></math>",
            '<math display="block">\n<semantics>\n<mrow><mi>y</mi><mo>=</mo></mrow>\n{0}{0}'
            "\n</semantics>\n</math>",
        ]
    ),
    max_size=12,
)
INSIDE = st.lists(
    st.sampled_from(
        [
            *("x", " ", "\\\\frac{a}{b}", "<p>p</p>", "<br/>", '<img src="b.png"/>'),
            *('<b id="b">b</b>', '<span epub:type="pagebreak" title="8"/>'),
            *("<math><mi>z</mi></math>", "<script>s</script>"),
        ]
    ),
    max_size=5,
)


@given(PIECES, INSIDE, st.sampled_from(["annotation", "annotation-xml"]), st.booleans())
def test_a_book_reads_as_if_it_held_no_annotation(
    pieces: list[str], inside: list[str], name: str, prefix: bool
) -> None:
    body = "<p>" + "".join(pieces) + "</p>"
    note = f"<{name}>{''.join(inside)}</{name}>"
    noted = body.replace("{0}", note)
    if prefix:
        noted = noted.replace("<math", "<m:math").replace("</math", "</m:math")
        noted = noted.replace("<semantics", "<m:semantics").replace("</sem", "</m:sem")
    assert read(noted).pages == read(body.replace("{0}", "")).pages


def test_the_same_formula_with_and_without_an_annotation_is_the_same_block() -> None:
    bare = "<mrow><mi>E</mi><mo>=</mo><mi>m</mi><msup><mi>c</mi><mn>2</mn></msup></mrow>"
    document = laid_out(f"<p>{pandoc(bare, 'E = mc^2', 'block')}</p>")
    assert [(b.kind, b.text) for b in document.blocks] == [(BlockKind.FORMULA, "E = m c^2")]


def test_a_number_the_tex_gave_is_taken_from_the_formula() -> None:
    r"""KaTeX prints `\tag{2}` as "(2)" in a cell of its own, right after the formula's last
    character; its number was read off the TeX until the annotation was left out."""
    tagged = (
        '<mtable width="100%"><mtr><mtd width="50%"></mtd><mtd><mi>a</mi><mo>=</mo><mi>b</mi>'
        '</mtd><mtd width="50%"></mtd><mtd><mtext>(2)</mtext></mtd></mtr></mtable>'
    )
    # MathJax writes the number first
    first = (
        "<mtable><mtr><mtd><mtext>(3)</mtext></mtd><mtd><mi>a</mi><mo>=</mo><mi>b</mi></mtd>"
        "</mtr></mtable>"
    )
    argument = "<mi>f</mi><mtext>(2)</mtext>"  # not in a cell: it may be anything
    document = laid_out(
        f"<p>{pandoc(tagged, 'a = b \\tag{2}', 'block')}</p><p>x</p>"
        f"<p>{pandoc(first, 'a = b \\tag{3}', 'block')}</p><p>x</p>"
        f"<p>{pandoc(argument, 'f', 'block')}</p>"
    )
    formulas = [b.label for b in document.blocks if b.kind is BlockKind.FORMULA]
    assert formulas == ["2", "3", ""]


def test_a_label_of_the_table_of_contents_is_read_without_its_annotation() -> None:
    entries = f'<li><a href="c1.xhtml">Bounds on {X} here</a></li>'
    entries += '<li><a href="c2.xhtml">Next <math><annotation>x</a></li>'
    entries += '<li><a href="c3.xhtml">Last <math><mi>y</mi><annotation-xml>a<math><mi>b</mi>'
    entries += "<annotation>c</annotation></math>d</annotation-xml></math></a></li>"
    content = read_epub(make_epub("<p>a</p>", "<p>b</p>", "<p>c</p>", nav_entries=entries), "b")
    assert [entry.title for entry in content.outline] == ["Bounds on x here", "Next", "Last y"]


# ---- a namespace prefix (decision 2) ------------------------------------------------------------


def prefixed(markup: str, prefix: str) -> str:
    """`markup`, all MathML, with every element's name behind `prefix`."""
    return markup.replace("</", "\0").replace("<", f"<{prefix}:").replace("\0", f"</{prefix}:")


FRACTION = "<mfrac><mi>a</mi><mi>b</mi></mfrac><mspace/><mo>=</mo><mn>2</mn>"
NOTED = f"<semantics><mrow>{FRACTION}</mrow><annotation>a/b = 2</annotation></semantics>"


@pytest.mark.parametrize("prefix", ["m", "mml", "MathML"])
@pytest.mark.parametrize("maths", [f"<math>{FRACTION}</math>", f"<math>{NOTED}</math>"])
def test_prefixed_maths_is_the_same_as_plain_maths(prefix: str, maths: str) -> None:
    body = "<h1>One</h1><p>{0}</p><p>Let {0} be real.</p>"
    plain, other = (read(body.format(m)) for m in (maths, prefixed(maths, prefix)))
    assert other.pages == plain.pages
    assert [b.kind for b in build_document(other).blocks] == [
        BlockKind.HEADING,
        BlockKind.FORMULA,
        BlockKind.PARAGRAPH,
    ]


def test_prefixed_maths_is_drawn(tmp_path: Path) -> None:
    path = tmp_path / "book.epub"
    path.write_bytes(make_epub(f"<p>{prefixed(f'<math>{NOTED}</math>', 'm')}</p>"))
    content = read_epub(path.read_bytes(), path.name)
    line = content.pages[0].lines[0]
    drawn = extract_epub_formulas(path, content.source.sha256, {line.id: line.text})
    assert drawn == {line.id: f'<math display="block"><mrow>{WRITTEN}</mrow></math>'}


WRITTEN = FRACTION.replace("<mspace/>", "<mspace></mspace>")


def test_a_prefix_outside_maths_stays() -> None:
    """An <epub:switch> keeps its name, around maths and after it."""
    switch = (
        '<p>Let <epub:switch><epub:case required-namespace="http://www.w3.org/1998/Math/MathML">'
        "<m:math><m:mi>x</m:mi></m:math></epub:case><epub:default>y</epub:default></epub:switch>"
        " be <x:b>real</x:b>.</p>"
    )
    (line,) = read(switch).pages[0].lines
    assert [(run.text, run.tags) for run in line.runs] == [
        ("Let ", ("p",)),
        ("x", ("p", "epub:switch", "epub:case", "math", "mi")),
        ("y", ("p", "epub:switch", "epub:default")),
        (" be ", ("p",)),
        ("real", ("p", "x:b")),
        (".", ("p",)),
    ]


# ---- a record made before (decision 17) ---------------------------------------------------------

QUADRATIC = "<mi>x</mi><mo>=</mo><mfrac><mi>a</mi><mi>b</mi></mfrac>"
OLD_BOOK = (
    f"<h1>One</h1><p><math>{QUADRATIC}</math></p>"
    f"<p>The law {pandoc('<mi>E</mi>', 'E', 'block')} holds.</p>"
    f"<p>{pandoc('<mfrac><mi>c</mi><mi>d</mi></mfrac>', chr(92) + 'frac{c}{d}', 'block')}</p>",
    # the annotation's paragraph was a line of its own, so the numbers after it differ too
    "<p>Let <math><semantics><mi>x</mi><annotation-xml><p>x</p></annotation-xml></semantics></math>"
    " be real.</p><p><math><mi>y</mi></math></p>",
)
# the formula lines a record of the reader before #2479 holds, run on integration aa6b2a6
OLD_LINES = {
    "p1-l2": "x=ab",
    "p1-l4": "cd\\frac{c}{d}",
    "p2-l2": "x",
    "p2-l4": "y",
}
OLD_DRAWN = {
    "p1-l2": f'<math display="block">{QUADRATIC}</math>',
    "p1-l4": '<math display="block"><mfrac><mi>c</mi><mi>d</mi></mfrac></math>',
    "p2-l4": '<math display="block"><mi>y</mi></math>',
}


@pytest.fixture
def old_book(tmp_path: Path) -> tuple[Path, str]:
    path = tmp_path / "book.epub"
    path.write_bytes(make_epub(*OLD_BOOK))
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def test_an_older_record_keeps_its_drawn_formulas(old_book: tuple[Path, str]) -> None:
    path, sha256 = old_book
    assert extract_epub_formulas(path, sha256, OLD_LINES) == OLD_DRAWN
    for line, text in OLD_LINES.items():  # each alone, as a book of one formula
        drawn = {line: OLD_DRAWN[line]} if line in OLD_DRAWN else {}
        assert extract_epub_formulas(path, sha256, {line: text}) == drawn


def test_a_record_of_today_is_drawn_by_todays_reading(old_book: tuple[Path, str]) -> None:
    path, sha256 = old_book
    content = read_epub(path.read_bytes(), path.name)
    lines = {
        line.id: line.text
        for page in content.pages
        for line in page.lines
        if all("math" in run.tags for run in line.runs)
    }
    # the display formula inside a sentence has a line of its own too
    assert lines == {"p1-l2": "x = a\u2215b", "p1-l4": "E", "p1-l6": "c\u2215d", "p2-l2": "y"}
    assert extract_epub_formulas(path, sha256, lines) == {
        "p1-l2": OLD_DRAWN["p1-l2"],
        "p1-l4": '<math display="block"><mi>E</mi></math>',
        "p1-l6": OLD_DRAWN["p1-l4"],
        "p2-l2": OLD_DRAWN["p2-l4"],
    }


def _displayed(formula: str) -> str:
    return f'<p><math display="block">{formula}</math></p>'


# each formula with the line 1.6.1 wrote for it, before "a/b", bounds and "ln 2" were written
# as the steps read them (#3089)
BEFORE_3089 = {
    "x = a/b": "<mi>x</mi><mo>=</mo><mfrac><mi>a</mi><mi>b</mi></mfrac>",
    "∑ (i = 1) n x i": (
        "<munderover><mo>∑</mo><mrow><mi>i</mi><mo>=</mo><mn>1</mn></mrow><mi>n</mi></munderover>"
        "<msub><mi>x</mi><mi>i</mi></msub>"
    ),
    "lim (x → 0) f(x)": (
        "<munder><mi>lim</mi><mrow><mi>x</mi><mo>→</mo><mn>0</mn></mrow></munder>"
        "<mi>f</mi><mo>(</mo><mi>x</mi><mo>)</mo>"
    ),
    "‖x‖2": ("<msub><mrow><mo>‖</mo><mi>x</mi><mo>‖</mo></mrow><mn>2</mn></msub>"),
    "(d y)/(d x)": (
        "<mfrac><mrow><mi>d</mi><mi>y</mi></mrow><mrow><mi>d</mi><mi>x</mi></mrow></mfrac>"
    ),
    "∫ 0 (1) x d x": (
        "<msubsup><mo>∫</mo><mn>0</mn><mn>1</mn></msubsup><mi>x</mi><mi>d</mi><mi>x</mi>"
    ),
    "ln2": "<mi>ln</mi><mn>2</mn>",
}


def test_an_audiobook_of_1_6_1_keeps_its_drawn_formulas(tmp_path: Path) -> None:
    path = tmp_path / "book.epub"
    path.write_bytes(make_epub(xhtml("".join(map(_displayed, BEFORE_3089.values())))))
    sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
    lines = {f"p1-l{n}": text for n, text in enumerate(BEFORE_3089, 1)}
    drawn = extract_epub_formulas(path, sha256, lines)
    assert drawn is not None
    assert drawn.keys() == lines.keys()
    # another formula, or the same one in another line, is no proof
    assert extract_epub_formulas(path, sha256, {**lines, "p1-l1": "x = a/c"}) is None
    assert extract_epub_formulas(path, sha256, {**lines, "p1-l1": "x = b/a"}) is None
    assert extract_epub_formulas(path, sha256, {**lines, "p1-l7": "x = a/b"}) is None


def test_a_line_neither_reading_gives_draws_nothing(old_book: tuple[Path, str]) -> None:
    """One line that differs, a record that mixes the two readings, or another file."""
    path, sha256 = old_book
    assert extract_epub_formulas(path, sha256, {**OLD_LINES, "p2-l4": "z"}) is None
    assert extract_epub_formulas(path, sha256, {**OLD_LINES, "p1-l4": "cd"}) is None
    assert extract_epub_formulas(path, sha256, {**OLD_LINES, "p2-l9": "x"}) is None
    assert extract_epub_formulas(path, "0" * 64, OLD_LINES) is None


def test_the_reading_before_is_kept_exactly() -> None:
    """The lines the reader gave on integration aa6b2a6 for markup this part reads otherwise."""
    reader = PageReader(1, "c1.xhtml", Anchors())
    reader.recorder = Recorder(frozenset({"p1-l2"}), older=True)
    reader.read(
        xhtml(
            f"<p>Let {X} be real.</p><p><m:math><m:mi>x</m:mi></m:math></p>"
            "<p><math><semantics><mi>x</mi><annotation-xml><p>one</p>two</annotation-xml>"
            "</semantics></math> three</p>"
        )
    )
    assert [(line.text, line.runs[-1].tags) for line in reader.page().lines] == [
        ("Let xx be real.", ("p",)),
        ("x", ("p", "m:math", "m:mi")),
        ("x", ("p", "math", "semantics", "mi")),
        ("one", ("p", "math", "semantics", "annotation-xml", "p")),
        ("two three", ("p",)),
    ]
    assert reader.recorder.found == {}
