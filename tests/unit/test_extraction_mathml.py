# ruff: noqa: RUF001  (the formulas hold the signs MathML writes, a minus and Greek letters)
"""An EPUB's MathML formula, rebuilt from allow-lists (#2474, decisions 4 and 5).

Each case runs the EPUB reader's own `PageReader` over one paragraph with the recorder on,
as `extract_epub_formulas` does. The markup is foreign: what comes out holds only the
elements and attributes listed in the ticket, every attribute's value matched against a
pattern and every text escaped; a formula that cannot be drawn faithfully gives none.
"""

from __future__ import annotations

import hashlib
import html
import unicodedata
from html.parser import HTMLParser
from pathlib import Path

import pytest
from epub_maker import make_epub, xhtml
from hypothesis import given
from hypothesis import strategies as st

from sci2audio.core import Content
from sci2audio.extraction import extract_epub_formulas, mathml, read_epub
from sci2audio.extraction.markup import Anchors, PageReader, Recorder

pytestmark = pytest.mark.timeout(60)

# what may come out, as the ticket lists it (decision 4), apart from the module's own lists
ELEMENTS = frozenset(
    {
        *("math", "mrow", "mi", "mn", "mo", "mtext", "mspace", "mfrac", "msqrt", "mroot"),
        *("mstyle", "mpadded", "mphantom", "msub", "msup", "msubsup", "munder", "mover"),
        *("munderover", "mmultiscripts", "mprescripts", "none", "mtable", "mtr", "mtd"),
    }
)
EVERY = {"displaystyle", "scriptlevel", "dir"}
ATTRIBUTES = {
    "math": EVERY | {"display"},
    "mo": EVERY
    | {"form", "fence", "separator", "stretchy", "symmetric", "largeop", "movablelimits"}
    | {"lspace", "rspace", "minsize", "maxsize"},
    "mspace": EVERY | {"width", "height", "depth"},
    "mpadded": EVERY | {"width", "height", "depth", "lspace", "voffset"},
    "mfrac": EVERY | {"linethickness"},
    "mover": EVERY | {"accent"},
    "munder": EVERY | {"accentunder"},
    "munderover": EVERY | {"accent", "accentunder"},
    "mtd": EVERY | {"rowspan", "columnspan", "class"},
    "mi": EVERY | {"mathvariant"},
}


def drawn(markup: str) -> str | None:
    """The cleaned markup of a paragraph holding `markup`, as the reader records it."""
    reader = PageReader(1, "c1.xhtml", Anchors())
    reader.recorder = Recorder(frozenset({"p1-l1"}))
    reader.read(xhtml(f"<p>{markup}</p>"))
    return reader.recorder.found.get("p1-l1")


def block(inner: str) -> str:
    return f'<math display="block">{inner}</math>'


class Tags(HTMLParser):
    """Every element and attribute of written markup, as a browser's parser reads it."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found: list[tuple[str, dict[str, str | None]]] = []
        self.texts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.found.append((tag, dict(attrs)))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.found.append((tag, dict(attrs)))

    def handle_data(self, data: str) -> None:
        self.texts.append(data)


def tags(markup: str) -> list[tuple[str, dict[str, str | None]]]:
    parser = Tags()
    parser.feed(markup)
    parser.close()
    return parser.found


def only_allowed(markup: str) -> None:
    for name, attrs in tags(markup):
        assert name in ELEMENTS, name
        assert set(attrs) <= ATTRIBUTES.get(name, EVERY), (name, attrs)
    assert markup.startswith('<math display="block"')


# ---- what each kind of formula gives -------------------------------------------------------

QUADRATIC = (
    "<mi>x</mi><mo>=</mo><mfrac><mrow><mo>−</mo><mi>b</mi><mo>±</mo><msqrt><msup><mi>b</mi>"
    "<mn>2</mn></msup><mo>−</mo><mn>4</mn><mi>a</mi><mi>c</mi></msqrt></mrow><mrow><mn>2</mn>"
    "<mi>a</mi></mrow></mfrac>"
)
SUM = (
    "<munderover><mo>∑</mo><mrow><mi>i</mi><mo>=</mo><mn>1</mn></mrow><mi>n</mi></munderover>"
    "<msub><mi>a</mi><mi>i</mi></msub>"
)
MATRIX = (
    "<mrow><mo>(</mo><mtable><mtr><mtd><mn>1</mn></mtd><mtd><mn>0</mn></mtd></mtr><mtr><mtd>"
    "<mn>0</mn></mtd><mtd><mn>1</mn></mtd></mtr></mtable><mo>)</mo></mrow>"
)


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        pytest.param(QUADRATIC, QUADRATIC, id="quadratic formula"),
        pytest.param(SUM, SUM, id="sum with limits"),
        pytest.param(MATRIX, MATRIX, id="matrix"),
        pytest.param(
            '<mrow><mo>{</mo><mtable columnalign="left left"><mtr><mtd><mn>1</mn></mtd>'
            "<mtd><mtext>if </mtext><mi>x</mi><mo>&gt;</mo><mn>0</mn></mtd></mtr><mtr><mtd>"
            "<mn>0</mn></mtd><mtd><mtext>otherwise</mtext></mtd></mtr></mtable></mrow>",
            '<mrow><mo>{</mo><mtable><mtr><mtd class="cell-left"><mn>1</mn></mtd>'
            '<mtd class="cell-left"><mtext>if</mtext><mi>x</mi><mo>&gt;</mo><mn>0</mn></mtd>'
            '</mtr><mtr><mtd class="cell-left"><mn>0</mn></mtd><mtd class="cell-left">'
            "<mtext>otherwise</mtext></mtd></mtr></mtable></mrow>",
            id="cases",
        ),
        pytest.param(
            '<mtable columnalign="right left"><mtr><mtd><mi>a</mi></mtd><mtd><mo>=</mo>'
            '<mi>b</mi></mtd></mtr><mtr columnalign="center"><mtd><mi>c</mi></mtd><mtd>'
            '<mo>=</mo><mi>d</mi></mtd></mtr><mtr><mtd columnalign="left"><mi>e</mi></mtd>'
            "</mtr></mtable>",
            '<mtable><mtr><mtd class="cell-right"><mi>a</mi></mtd><mtd class="cell-left">'
            "<mo>=</mo><mi>b</mi></mtd></mtr><mtr><mtd><mi>c</mi></mtd><mtd><mo>=</mo>"
            '<mi>d</mi></mtd></mtr><mtr><mtd class="cell-left"><mi>e</mi></mtd></mtr></mtable>',
            id="aligned equations",
        ),
        pytest.param(
            "<mfenced><mi>a</mi><mi>b</mi></mfenced>",
            "<mrow><mo>(</mo><mi>a</mi><mo>,</mo><mi>b</mi><mo>)</mo></mrow>",
            id="mfenced by default",
        ),
        pytest.param(
            '<mfenced open="[" close="]" separators="; |"><mi>a</mi><mi>b</mi><mi>c</mi>'
            "<mi>d</mi></mfenced>",
            "<mrow><mo>[</mo><mi>a</mi><mo>;</mo><mi>b</mi><mo>|</mo><mi>c</mi><mo>|</mo>"
            "<mi>d</mi><mo>]</mo></mrow>",
            id="mfenced with its own brackets",
        ),
        pytest.param(
            '<mfenced open="|" close="" separators=""><mi>a</mi><mi>b</mi></mfenced>',
            "<mrow><mo>|</mo><mi>a</mi><mi>b</mi></mrow>",
            id="mfenced with no close and no separators",
        ),
        pytest.param(
            "<mmultiscripts><mi>X</mi><mi>a</mi><mi>b</mi><mprescripts/><mi>c</mi><none/>"
            "</mmultiscripts>",
            "<mmultiscripts><mi>X</mi><mi>a</mi><mi>b</mi><mprescripts></mprescripts>"
            "<mi>c</mi><none></none></mmultiscripts>",
            id="mmultiscripts",
        ),
        pytest.param(
            "<mroot><mi>x</mi><mn>3</mn></mroot>", "<mroot><mi>x</mi><mn>3</mn></mroot>", id="root"
        ),
        pytest.param(
            '<mover accent="true"><mi>v</mi><mo stretchy="false">→</mo></mover>',
            '<mover accent="true"><mi>v</mi><mo stretchy="false">→</mo></mover>',
            id="accent",
        ),
        pytest.param(
            '<semantics><mrow><mi>x</mi></mrow><annotation encoding="application/x-tex">x'
            "</annotation></semantics>",
            "<mrow><mi>x</mi></mrow>",
            id="semantics with a TeX annotation",
        ),
        pytest.param(
            '<mstyle displaystyle="TRUE" scriptlevel="+1"><mspace width="thinmathspace"/>'
            '<mpadded voffset="-0.2em" lspace="negativemediummathspace"><mi>y</mi></mpadded>'
            '<mfrac linethickness="0"><mi>n</mi><mi>k</mi></mfrac><mfrac linethickness="thick">'
            "<mi>n</mi><mi>k</mi></mfrac><mphantom><mi>z</mi></mphantom></mstyle>",
            '<mstyle displaystyle="true" scriptlevel="+1"><mspace width="0.1667em"></mspace>'
            '<mpadded lspace="-0.2222em" voffset="-0.2em"><mi>y</mi></mpadded>'
            '<mfrac linethickness="0"><mi>n</mi><mi>k</mi></mfrac><mfrac linethickness="2px">'
            "<mi>n</mi><mi>k</mi></mfrac><mphantom><mi>z</mi></mphantom></mstyle>",
            id="spaces and thicknesses",
        ),
        pytest.param(
            "<mtext>for <b>all</b> <span>real</span> x</mtext>",
            "<mtext>for all real x</mtext>",
            id="inline elements in mtext keep their text",
        ),
    ],
)
def test_a_formula_gives_the_expected_markup(given: str, expected: str) -> None:
    found = drawn(f"<math>{given}</math>")
    assert found == block(expected)
    only_allowed(found)


def test_the_outer_element_is_a_block_and_keeps_only_its_direction() -> None:
    found = drawn('<math display="inline" dir="rtl" alttext="x" altimg="a.png"><mi>x</mi></math>')
    assert found == '<math display="block" dir="rtl"><mi>x</mi></math>'


def test_several_formulas_in_one_line_stand_side_by_side() -> None:
    found = drawn("<math><mi>a</mi></math> <math><mi>b</mi></math>")
    assert found == block("<mi>a</mi>") + block("<mi>b</mi>")


def test_one_undrawable_formula_keeps_the_whole_line_as_text() -> None:
    assert drawn("<math><mi>a</mi></math> <math><menclose><mi>b</mi></menclose></math>") is None


def test_words_beside_a_formula_keep_it_text() -> None:
    assert drawn("Let <math><mi>x</mi></math> be real") is None


# ---- mathvariant as Unicode's letters --------------------------------------------------------

LATIN = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
# the places Unicode's mathematical block leaves empty for letters it had already, by hand
HOLES = {
    ("italic", "h"): "ℎ",
    **{("script", k): v for k, v in zip("BEFHILMRego", "ℬℰℱℋℐℒℳℛℯℊℴ", strict=True)},
    **{("fraktur", k): v for k, v in zip("CHIRZ", "ℭℌℑℜℨ", strict=True)},
    **{("double-struck", k): v for k, v in zip("CHNPQRZ", "ℂℍℕℙℚℝℤ", strict=True)},
}
NAMES = {
    "bold": "BOLD",
    "italic": "ITALIC",
    "script": "SCRIPT",
    "fraktur": "FRAKTUR",
    "double-struck": "DOUBLE-STRUCK",
}


def expected_letter(variant: str, letter: str) -> str:
    if (variant, letter) in HOLES:
        return HOLES[variant, letter]
    case = "CAPITAL" if letter.isupper() else "SMALL"
    return unicodedata.lookup(f"MATHEMATICAL {NAMES[variant]} {case} {letter.upper()}")


def token_text(markup: str) -> list[str]:
    parser = Tags()
    parser.feed(markup)
    return parser.texts


@pytest.mark.parametrize("variant", list(NAMES))
def test_a_variant_gives_unicodes_letters_for_all_52_latin_letters(variant: str) -> None:
    found = drawn(f'<math><mi mathvariant="{variant}">{LATIN}</mi></math>')
    assert found is not None
    assert token_text(found) == ["".join(expected_letter(variant, c) for c in LATIN)]
    assert "mathvariant" not in found


def test_the_letters_unicode_had_already_fill_their_places() -> None:
    assert drawn('<math><mi mathvariant="italic">h</mi></math>') == block("<mi>ℎ</mi>")
    assert drawn('<math><mi mathvariant="double-struck">R</mi></math>') == block("<mi>ℝ</mi>")
    assert drawn('<math><mi mathvariant="script">L</mi></math>') == block("<mi>ℒ</mi>")


def test_bold_greek_digits_nabla_and_partial_are_bold() -> None:
    found = drawn(
        '<math><mi mathvariant="bold">α</mi><mn mathvariant="bold">1</mn>'
        '<mo mathvariant="bold">∇</mo><mo mathvariant="bold">∂</mo></math>'
    )
    assert found == block(
        "<mi>\U0001d6c2</mi><mn>\U0001d7cf</mn><mo>\U0001d6c1</mo><mo>\U0001d6db</mo>"
    )


def test_a_variant_is_inherited_from_mstyle_and_math() -> None:
    assert drawn('<math><mstyle mathvariant="bold"><mi>v</mi></mstyle></math>') == block(
        "<mstyle><mi>\U0001d42f</mi></mstyle>"
    )
    assert drawn('<math mathvariant="bold"><mi>v</mi><mi mathvariant="normal">w</mi></math>') == (
        block('<mi>\U0001d42f</mi><mi mathvariant="normal">w</mi>')
    )


def test_normal_stays_the_attribute_and_bold_mtext_keeps_plain_letters() -> None:
    assert drawn('<math><mi mathvariant="normal">sin</mi></math>') == block(
        '<mi mathvariant="normal">sin</mi>'
    )
    assert drawn('<math><mtext mathvariant="bold">word</mtext></math>') == block(
        "<mtext>word</mtext>"
    )


# ---- hostile markup ----------------------------------------------------------------------------


def test_hostile_attributes_are_gone_and_text_stays_escaped() -> None:
    found = drawn(
        '<math><mi href="javascript:alert(1)" xlink:href="javascript:alert(2)" onclick="x()"'
        ' style="color:red" id="a" class="b" mathcolor="red" mathbackground="blue"'
        ' mathsize="99em">x</mi><mo lspace="9999em" rspace="1em;x:y">+</mo>'
        "<mi>&lt;script&gt;alert(3)&lt;/script&gt;</mi>"
        '<mtd class="cell-left"></mtd></math>'
    )
    assert found is None  # an <mtd> outside a table
    found = drawn(
        '<math><mi href="javascript:alert(1)" xlink:href="javascript:alert(2)" onclick="x()"'
        ' style="color:red" id="a" class="b" mathcolor="red" mathbackground="blue"'
        ' mathsize="99em">x</mi><mo lspace="9999em" rspace="1em;x:y">+</mo>'
        "<mi>&lt;script&gt;alert(3)&lt;/script&gt;</mi></math>"
    )
    assert found == block("<mi>x</mi><mo>+</mo><mi>&lt;script&gt;alert(3)&lt;/script&gt;</mi>")
    only_allowed(found)


def test_a_class_of_a_cell_other_than_the_apps_alignment_is_dropped() -> None:
    found = drawn(
        '<math><mtable><mtr><mtd class="visually-hidden"><mi>a</mi></mtd>'
        '<mtd class="cell-right"><mi>b</mi></mtd></mtr></mtable></math>'
    )
    assert found == block(
        '<mtable><mtr><mtd><mi>a</mi></mtd><mtd class="cell-right"><mi>b</mi></mtd></mtr></mtable>'
    )


@pytest.mark.parametrize(
    "given",
    [
        pytest.param("<mi>x</mi><script>alert(1)</script>", id="script"),
        pytest.param('<mi>x</mi><svg><circle r="1"/></svg>', id="svg"),
        pytest.param('<mi>x</mi><img src="x" onerror="alert(1)"/>', id="img"),
        pytest.param("<mi>x</mi><style>*{color:red}</style>", id="style"),
        pytest.param(
            "<mtext><table><mglyph><style><img src=x onerror=alert(1)></style></mglyph></table>"
            "</mtext>",
            id="mutation through mtext, table, mglyph and style",
        ),
        pytest.param(
            "<semantics><mi>x</mi><annotation-xml encoding='text/html'><p>a</p>"
            "</annotation-xml></semantics>",
            id="annotation-xml holding a paragraph",
        ),
        pytest.param('<mtext><a href="javascript:alert(1)">y</a></mtext>', id="a link in mtext"),
        pytest.param("<mi><b>x</b></mi>", id="an element in mi"),
    ],
)
def test_foreign_elements_give_no_markup(given: str) -> None:
    assert drawn(f"<math>{given}</math>") is None


def test_annotation_xml_with_html_inside_is_dropped_whole() -> None:
    found = drawn(
        "<math><semantics><mi>x</mi><annotation-xml encoding='application/xhtml+xml'>"
        "<b>bold</b><img src='x' onerror='alert(1)'/><span onclick='y()'>s</span>"
        "</annotation-xml></semantics></math>"
    )
    assert found == block("<mi>x</mi>")


# ---- what is not drawn (decision 5) -------------------------------------------------------------


@pytest.mark.parametrize(
    "given",
    [
        pytest.param("<menclose><mi>x</mi></menclose>", id="menclose"),
        pytest.param("<maction><mi>x</mi><mi>y</mi></maction>", id="maction"),
        pytest.param(
            "<mtable><mlabeledtr><mtd><mn>1</mn></mtd><mtd><mi>x</mi></mtd></mlabeledtr></mtable>",
            id="mlabeledtr",
        ),
        pytest.param("<ms>text</ms>", id="ms"),
        pytest.param("<mi><mglyph src='x.png' alt='x'/></mi>", id="mglyph"),
        pytest.param("<apply><plus/><ci>a</ci><ci>b</ci></apply>", id="content MathML"),
        pytest.param("<mfrac><mi>a</mi></mfrac>", id="an mfrac of one"),
        pytest.param("<msubsup><mi>a</mi><mi>b</mi></msubsup>", id="an msubsup of two"),
        pytest.param("<mspace><mi>a</mi></mspace>", id="an mspace with a child"),
        pytest.param("<mrow>a<mi>b</mi></mrow>", id="loose text"),
        pytest.param("<mi>a</mi><br/><mi>b</mi>", id="cut by a line break"),
        pytest.param("<mi>a</mi><div><mi>b</mi></div>", id="cut by a block element"),
        pytest.param("<semantics><annotation>x</annotation><mi>x</mi></semantics>", id="semantics"),
        pytest.param("<semantics><mi>x</mi><mi>y</mi></semantics>", id="semantics of two"),
        pytest.param("<math><mi>x</mi></math>", id="math in math"),
        pytest.param("<mtr><mtd><mi>x</mi></mtd></mtr>", id="a row outside a table"),
        pytest.param("<mtable><mtd><mi>x</mi></mtd></mtable>", id="a cell outside a row"),
        pytest.param("<mtable><mtr><mi>x</mi></mtr></mtable>", id="no cell in a row"),
        pytest.param("<none/>", id="none outside mmultiscripts"),
        pytest.param(
            "<mmultiscripts><mi>X</mi><mi>a</mi></mmultiscripts>", id="mmultiscripts of one script"
        ),
        pytest.param(
            "<mmultiscripts><mi>X</mi><mprescripts/><mi>a</mi><mprescripts/><mi>b</mi>"
            "</mmultiscripts>",
            id="mmultiscripts of two mprescripts",
        ),
    ],
)
def test_what_cannot_be_drawn_faithfully_gives_no_markup(given: str) -> None:
    assert drawn(f"<math>{given}</math>") is None


def nested(levels: int) -> str:
    """A formula of `levels` levels, its <math> and its <mi> counted."""
    rows = levels - 2
    return "<math>" + "<mrow>" * rows + "<mi>x</mi>" + "</mrow>" * rows + "</math>"


def test_sixty_levels_are_drawn_and_sixty_one_are_not() -> None:
    assert drawn(nested(mathml.MAX_DEPTH)) is not None
    assert drawn(nested(mathml.MAX_DEPTH + 1)) is None


def test_five_thousand_elements_are_drawn_and_one_more_is_not() -> None:
    many = mathml.MAX_ELEMENTS - 1  # its <math> is one
    assert drawn("<math>" + "<mi>x</mi>" * many + "</math>") is not None
    assert drawn("<math>" + "<mi>x</mi>" * (many + 1) + "</math>") is None


def test_ten_thousand_nested_elements_end_without_an_error() -> None:
    assert drawn(nested(10_000)) is None
    unclosed = "<math>" + "<mrow>" * 10_000 + "<mi>x</mi></math>"
    assert drawn(unclosed) is None


def test_past_the_books_limit_later_formulas_stay_text(monkeypatch: pytest.MonkeyPatch) -> None:
    from sci2audio.extraction import markup as markup_module

    monkeypatch.setattr(markup_module, "MAX_BOOK", len(block("<mi>a</mi>")) - 1)
    reader = PageReader(1, "c1.xhtml", Anchors())
    reader.recorder = Recorder(frozenset({"p1-l1", "p1-l2", "p1-l3"}))
    reader.read(
        xhtml(
            "<p><math><mi>a</mi></math></p><p><math><mi>b</mi></math></p>"
            "<p><math><mi>c</mi></math></p>"
        )
    )
    assert reader.recorder.found == {"p1-l1": block("<mi>a</mi>")}
    assert reader.recorder.texts == {"p1-l1": "a", "p1-l2": "b", "p1-l3": "c"}


# ---- any tree --------------------------------------------------------------------------------

ALLOWED_TRIED = sorted(ELEMENTS - {"math"} | {"semantics", "mfenced"})
FOREIGN_TRIED = sorted(
    {"annotation", "annotation-xml", "menclose", "ms", "mglyph", "script", "svg", "img"}
    | {"style", "b", "span", "a", "table", "p", "maction", "math"}
)
TOKENS_TRIED = ("mi", "mn", "mo", "mtext")
ATTRIBUTE_NAMES = sorted(
    set().union(*ATTRIBUTES.values())
    | {"mathvariant", "columnalign", "open", "close", "separators", "href", "onclick"}
    | {"style", "id", "src", "xlink:href", "mathcolor", "alttext", "encoding", "class"}
)
VALUES = st.one_of(
    st.sampled_from(
        [
            *("true", "false", "0", "1em", "-0.5em", "+2ex", "9999em", "50%", "thin", "thick"),
            *("thinmathspace", "left", "right", "center", "left right", "bold", "normal"),
            *("double-struck", "cell-left", "javascript:alert(1)", '"><script>', "ltr", "rtl"),
            *("prefix", "2", "[", "|", ";,", ""),
        ]
    ),
    st.text(max_size=6),
)
TEXT = st.text(alphabet="ab1+=<>&\"' \n", max_size=5)


@st.composite
def trees(draw: st.DrawFn, depth: int = 0) -> str:
    """A tree mostly of allowed elements, its tokens holding text and the rest elements,
    with now and then a foreign element, loose text or a token holding an element."""
    name = draw(
        st.one_of(
            st.sampled_from(ALLOWED_TRIED),
            st.sampled_from(TOKENS_TRIED),
            st.sampled_from(FOREIGN_TRIED),
        )
    )
    attrs = draw(st.dictionaries(st.sampled_from(ATTRIBUTE_NAMES), VALUES, max_size=3))
    written = "".join(f' {key}="{html.escape(value)}"' for key, value in attrs.items())
    pieces = TEXT.map(html.escape)
    if name in TOKENS_TRIED:
        children = draw(st.lists(pieces, max_size=2))
    elif depth < 4:
        children = draw(st.lists(st.one_of(*[trees(depth=depth + 1)] * 4, pieces), max_size=4))
    else:
        children = []
    return f"<{name}{written}>{''.join(children)}</{name}>"


@given(st.lists(trees(), max_size=4), st.dictionaries(st.sampled_from(ATTRIBUTE_NAMES), VALUES))
def test_any_tree_gives_allowed_markup_that_reads_back_the_same(
    children: list[str], attrs: dict[str, str]
) -> None:
    written = "".join(f' {key}="{html.escape(value)}"' for key, value in attrs.items())
    found = drawn(f"<math{written}>{''.join(children)}<mi>z</mi></math>")
    if found is None:
        return
    only_allowed(found)
    for name, values in tags(found):
        if name == "mtd" and "class" in values:
            assert values["class"] in ("cell-left", "cell-right")
    assert drawn(found) == found


# ---- reading a book again and pairing its lines (decisions 1 and 2) -----------------------------

FORMULA_BOOK = (
    "<h1>One</h1><p>Text before.</p>"
    f"<p><math>{QUADRATIC}</math></p>"
    "<p>Text between.</p>"
    "<div><math><menclose><mi>x</mi></menclose></math></div>",
    "<h1>Two</h1><p>Words.</p>"
    '<p><math><semantics><mfrac><mi>a</mi><mi>b</mi></mfrac><annotation encoding="TeX">'
    "\\frac{a}{b}</annotation></semantics></math></p>",
)


def formula_book(tmp_path: Path) -> tuple[Path, Content]:
    data = make_epub(*FORMULA_BOOK)
    path = tmp_path / "book.epub"
    path.write_bytes(data)
    return path, read_epub(data, "book.epub")


def formula_lines(content: Content) -> dict[str, str]:
    """Every line whose runs all lie in a <math>, by id, with its text."""
    return {
        line.id: line.text
        for page in content.pages
        for line in page.lines
        if all("math" in run.tags for run in line.runs)
    }


def test_the_formulas_come_back_under_the_line_ids_read_epub_gives(tmp_path: Path) -> None:
    path, content = formula_book(tmp_path)
    lines = formula_lines(content)
    assert list(lines.values()) == ["x=−b±b2−4ac2a", "x", "ab\\frac{a}{b}"]
    found = extract_epub_formulas(path, content.source.sha256, lines)
    first, undrawable, second = lines
    assert found == {
        first: block(QUADRATIC),
        second: block("<mfrac><mi>a</mi><mi>b</mi></mfrac>"),
    }
    assert undrawable not in found
    # only what was asked for
    assert extract_epub_formulas(path, content.source.sha256, {second: lines[second]}) == {
        second: block("<mfrac><mi>a</mi><mi>b</mi></mfrac>")
    }


def test_reading_the_formulas_leaves_what_read_epub_gives_unchanged(tmp_path: Path) -> None:
    path, content = formula_book(tmp_path)
    extract_epub_formulas(path, content.source.sha256, formula_lines(content))
    assert read_epub(path.read_bytes(), "book.epub") == content


def test_no_formula_when_the_file_differs_a_line_differs_or_the_file_is_gone(
    tmp_path: Path,
) -> None:
    path, content = formula_book(tmp_path)
    lines = formula_lines(content)
    first = next(iter(lines))
    assert extract_epub_formulas(path, "0" * 64, lines) is None
    assert extract_epub_formulas(path, content.source.sha256, {**lines, first: "x=y"}) is None
    assert extract_epub_formulas(path, content.source.sha256, {**lines, "p1-l99": "x"}) is None
    assert extract_epub_formulas(path, content.source.sha256, {**lines, "q": "x"}) is None
    assert extract_epub_formulas(path, content.source.sha256, {}) == {}
    path.unlink()
    assert extract_epub_formulas(path, content.source.sha256, lines) is None


def test_a_damaged_book_gives_no_formulas(tmp_path: Path) -> None:
    path = tmp_path / "book.epub"
    path.write_bytes(b"not a zip")
    sha256 = hashlib.sha256(b"not a zip").hexdigest()
    assert extract_epub_formulas(path, sha256, {"p1-l1": "x"}) is None
