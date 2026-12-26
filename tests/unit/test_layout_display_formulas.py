"""A display formula stands on its own (#2479, part 2): the reader ends the line before and
after it, layout gives it its number and its full stop, and the words around it are read.

The markup is our own, written as Pandoc (`<math display="block">` inside the paragraph) and
KaTeX and MathJax (the maths beside a drawn copy that is hidden) are documented to write it,
not taken from files they made.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from epub_maker import make_epub
from hypothesis import example, given
from hypothesis import strategies as st

from sci2audio.core import BlockKind, Document, TextLine, TextRun
from sci2audio.extraction import extract_epub_formulas, read_epub, read_markdown
from sci2audio.extraction.markup import Anchors, PageReader, Recorder, formula_alone
from sci2audio.layout import build_document, drawable_line
from sci2audio.layout.maths import aside_number, display_number
from sci2audio.textprep import StepContext, run_steps, spoken_text

pytestmark = pytest.mark.timeout(60)

INNER = "<mi>E</mi><mo>=</mo><mi>m</mi><msup><mi>c</mi><mn>2</mn></msup>"
# as Pandoc writes a display formula, its TeX beside it
D = (
    f'<math display="block" xmlns="http://www.w3.org/1998/Math/MathML"><semantics><mrow>{INNER}'
    '</mrow><annotation encoding="application/x-tex">E = mc^2</annotation></semantics></math>'
)
M = f"<math>{INNER}</math>"  # without display="block"
DRAWN = f'<math display="block"><mrow>{INNER}</mrow></math>'

PARAGRAPH, FORMULA, ITEM = BlockKind.PARAGRAPH, BlockKind.FORMULA, BlockKind.LIST_ITEM


def laid_out(body: str) -> Document:
    return build_document(read_epub(make_epub(body), "book.epub"))


def shape(body: str) -> list[tuple[str, str]]:
    """Each block: its text, or for a formula what its notice names."""
    return [
        ("formula", block.label) if block.kind is FORMULA else (str(block.kind), block.text)
        for block in laid_out(body).blocks
    ]


def spoken(body: str, language: str = "en") -> str:
    script = run_steps(laid_out(body), StepContext(language), strict=True).script()
    return spoken_text(script)


def p(text: str) -> tuple[str, str]:
    return "paragraph", text


def f(number: str = "") -> tuple[str, str]:
    return "formula", number


# ---- what a listener hears ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("body", "english", "german"),
    [
        (
            f"<p>The law {D} holds for mass.</p>",
            "The law A formula is skipped. holds for mass.",
            "The law Eine Formel wird übersprungen. holds for mass.",
        ),
        (
            f"<p>The law {D}, where m is mass.</p>",
            "The law A formula is skipped. where m is mass.",
            "The law Eine Formel wird übersprungen. where m is mass.",
        ),
        (f"<p>{D} (2)</p>", "Formula 2 is skipped.", "Formel 2 wird übersprungen."),
        (f"<p>(2) {D}</p>", "Formula 2 is skipped.", "Formel 2 wird übersprungen."),
        (f"<p>{M} (2)</p>", "Formula 2 is skipped.", "Formel 2 wird übersprungen."),
        (f"<p>(2) {M}</p>", "Formula 2 is skipped.", "Formel 2 wird übersprungen."),
        (
            f'<p>{D}<span class="number">(2)</span></p>',
            "Formula 2 is skipped.",
            "Formel 2 wird übersprungen.",
        ),
        (
            f"<div>{D}</div><div>(2)</div>",
            "Formula 2 is skipped.",
            "Formel 2 wird übersprungen.",
        ),
        (
            f"<p>We have {D}.</p>",
            "We have A formula is skipped.",
            "We have Eine Formel wird übersprungen.",
        ),
        (
            f"<p>{D}<br/>where m is mass</p>",
            "A formula is skipped. where m is mass",
            "Eine Formel wird übersprungen. where m is mass",
        ),
    ],
)
def test_the_words_around_a_display_formula_are_read_and_the_formula_is_announced(
    body: str, english: str, german: str
) -> None:
    assert spoken(body) == english
    assert spoken(body, "de") == german


# ---- where a line ends (decisions 3 and 6) ------------------------------------------------------


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (f"<p>The law {D} holds.</p>", [p("The law"), f(), p("holds.")]),
        # the stop right after it, whatever stands between them that is not printed
        (f"<p>We have {D}.</p>", [p("We have"), f()]),
        (f"<p>We have {D}\n .</p>", [p("We have"), f()]),
        (f'<p>We have <span class="d"><b>{D}</b></span>; then</p>', [p("We have"), f(), p("then")]),
        (f"<p>We have {D}: the law.</p>", [p("We have"), f(), p("the law.")]),
        (f"<p>We have (see {D}). It holds.</p>", [p("We have (see"), f(), p("It holds.")]),
        # no stop of the sentence: it belongs to what follows
        (f"<p>We have {D}.5 of it</p>", [p("We have"), f(), p(".5 of it")]),
        # an inline formula beside it stays in its words
        (f"<p>Let {M} be {D} for {M}.</p>", [p("Let E = m c^2 be"), f(), p("for E = m c^2.")]),
        (f"<p>{D}{D}</p>", [f(), f()]),
        (f"<p>{D}<br/>{D}</p>", [f(), f()]),
        # each breaks where a browser breaks, wherever the paragraph stands
        (f"<blockquote><i>So {D} it is</i></blockquote>", [p("So"), f(), p("it is")]),
        (f"<ul><li>So {D} it is</li></ul>", [("list_item", "So"), f(), ("list_item", "it is")]),
        # a prefix, white space and capitals in the attribute
        (
            '<p>So <m:math display=" Block "><m:mi>x</m:mi></m:math> it is</p>',
            [p("So"), f(), p("it is")],
        ),
        # nothing to announce: the sentence stays whole
        ('<p>So <math display="block"/> it is</p>', [p("So it is")]),
        (
            '<p>So <math display="block"><annotation>x</annotation></math> it is</p>',
            [p("So it is")],
        ),
        # inline, whatever the attribute says otherwise
        ('<p>So <math display="inline"><mi>x</mi></math> it is</p>', [p("So x it is")]),
    ],
)
def test_a_display_formula_is_a_line_of_its_own(body: str, expected: list[tuple[str, str]]) -> None:
    assert shape(body) == expected


@pytest.mark.parametrize(
    ("body", "kind", "text"),
    [
        (f"<h2>The law {D} of mass</h2>", BlockKind.HEADING, "The law E = m c^2 of mass"),
        (f"<h2>{D} (2)</h2>", BlockKind.HEADING, "E = m c^2 (2)"),
        (
            f"<figure><img/><figcaption>The law {D} of mass</figcaption></figure>",
            BlockKind.CAPTION,
            "The law E = m c^2 of mass",
        ),
        (f"<figure><img/><figcaption>{D}</figcaption></figure>", BlockKind.CAPTION, "E = m c^2"),
        (
            f"<table><caption>The law {D} of mass</caption><tr><td>a</td></tr></table>",
            BlockKind.CAPTION,
            "The law E = m c^2 of mass",
        ),
        (f"<pre>The law {D} of mass</pre>", PARAGRAPH, "The law E=mc2 of mass"),
    ],
)
def test_a_heading_and_a_caption_stay_one(body: str, kind: BlockKind, text: str) -> None:
    blocks = [b for b in laid_out(body).blocks if not b.is_placeholder]
    assert [(b.kind, b.text) for b in blocks] == [(kind, text)]


def test_a_formula_in_a_note_or_a_table_stays_part_of_it() -> None:
    note = f'<aside epub:type="footnote"><p>So {D}. Then more.</p></aside>'
    assert shape(note) == [("footnote", "So\nE = m c^2.\nThen more.")]
    assert shape(f"<table><tr><td>So {D} is</td><td>b</td></tr></table>") == [
        ("table", "So\nE = m c^2\nis\nb")
    ]


def test_a_formula_the_file_hides_does_not_cut_its_sentence() -> None:
    hidden = D.replace("<math", '<math aria-hidden="true"')
    for body in (f"<p>So {hidden} it is.</p>", f"<p>So <span hidden=''>{D}</span> it is.</p>"):
        assert spoken(body) == "So it is."
        assert len(laid_out(body).blocks) == 1


def test_a_drawn_copy_beside_the_maths_belongs_to_its_formula() -> None:
    """KaTeX writes the maths for a screen reader and a hidden copy for the eye."""
    for maths in (D, M):
        katex = f'<span class="katex">{maths}<span aria-hidden="true">E=mc2</span></span>'
        assert shape(f"<p>{katex}</p>") == [f()]
        assert shape(f"<p>{katex}.</p>") == [f()]
    display = f'<span class="katex">{D}<span aria-hidden="true">E=mc2</span></span>'
    assert shape(f"<p>So {display}, it is</p>") == [p("So"), f(), p("it is")]


def test_a_note_mark_after_a_display_formula_is_read_as_its_note() -> None:
    mark = '<sup><a epub:type="noteref" href="#n1">{}</a></sup>'
    note = '<aside epub:type="footnote" id="n1"><p>A note.</p></aside>'
    for printed in ("1", "(1)"):
        for body in (f"<p>So {D}{mark}. It is.</p>", f"<p>So {D}.{mark} It is.</p>"):
            found = shape(body.format(printed) + note)
            assert f() in found, "the mark is no formula number"
            assert "A note." in spoken(body.format(printed) + note)


# ---- the anchors, markers and pictures beside it ------------------------------------------------


def test_a_link_to_a_formula_finds_the_formula() -> None:
    """Its own id, or that of the elements around it, never the words before."""
    for formula in (
        D.replace("<math", '<math id="eq"'),
        f'<span id="eq">{D}</span>',
        f'<a id="eq"></a>\n{D}',
        f'<span class="a"><span id="eq">\n {D}</span></span>',
    ):
        body = f'<p id="top">The law:{formula} holds.</p><p>See <a href="#eq">here</a>'
        document = laid_out(f'{body} or <a href="#top">there</a>.</p>')
        links = {
            run.text: tag
            for line in document.content.pages[0].lines
            for run in line.runs
            for tag in run.tags
            if tag.startswith("link:")
        }
        assert links == {"here": "link:p1-l2", "there": "link:p1-l1"}
        assert document.blocks[1].kind is FORMULA


def test_an_anchor_after_a_formula_is_the_next_words() -> None:
    body = f'<p>So {D} <span id="on">it</span> is.</p><p><a href="#on">there</a></p>'
    (line,) = [x for x in laid_out(body).content.pages[0].lines if x.text == "there"]
    assert "link:p1-l3" in line.runs[0].tags


def test_a_page_that_starts_at_a_formula_or_after_it_starts_there() -> None:
    mark = '<span epub:type="pagebreak" title="{}"/>'
    body = f"<p>So {mark.format(7)}{D}{mark.format(8)} it {mark.format(9)}is.</p>"
    page = laid_out(body).content.pages[0]
    assert [(m.label, m.item, m.offset) for m in page.markers] == [
        ("7", "p1-l2", 0),
        ("8", "p1-l3", 0),
        ("9", "p1-l3", 3),
    ]


def test_a_picture_in_the_sentence_stays_with_the_words_it_stands_in() -> None:
    body = f'<p>So <span id="i"><img/></span> then {D} it <img/> is.</p><p><a href="#i">i</a></p>'
    page = laid_out(body).content.pages[0]
    assert page.order == ("p1-l1", "p1-i1", "p1-l2", "p1-l3", "p1-i2", "p1-l4")
    assert "link:p1-l1" in page.lines[3].runs[0].tags


# ---- a formula without display="block" (decisions 4 and 5) --------------------------------------


@pytest.mark.parametrize("after", ["", ".", ",", ";", " (2)", ", (2)", " (2).", " (16a)", " (A.2)"])
def test_maths_alone_in_a_paragraph_with_a_stop_or_a_number_is_a_formula(after: str) -> None:
    label = after.strip(" .,;()") if "(" in after else ""
    assert shape(f"<p>{M}{after}</p>") == [f(label)]
    assert shape(f"<div><span>{M}</span><span>{after}</span></div>") == [f(label)]


@pytest.mark.parametrize(
    "body",
    [
        "<dl><dt><math><mi>m</mi></math>:</dt></dl>",
        "<p><math><mi>x</mi></math>, <math><mi>y</mi></math>.</p>",
        f"<p>{M} [3]</p>",
        f"<p>{M} Eq. 2</p>",
        f"<p>{M}!</p>",
        "<p><math><mi>f</mi></math>(2)</p>",  # f of 2
        f"<p>(1) {M} (2)</p>",
        f'<p>{M} <a epub:type="noteref" href="#n1">(2)</a></p>',
        # conditions in a list, which are read aloud today, and their printed markers
        "<ul><li><math><mi>x</mi><mo>&gt;</mo><mn>0</mn></math>,</li></ul>",
        "<ul><li>(1) <math><mi>x</mi><mo>&gt;</mo><mn>0</mn></math></li></ul>",
        "<dl><dd><math><mi>x</mi><mo>&gt;</mo><mn>0</mn></math>.</dd></dl>",
        # a line of a paragraph, after a line of words
        f"<p>Solve<br/>{M}</p>",
        f"<p>Solve<br/>{M}<br/>for E.</p>",
    ],
)
def test_what_is_read_correctly_today_stays_text(body: str) -> None:
    (block,) = laid_out(body).blocks
    assert block.kind in (PARAGRAPH, ITEM)


MORE = ("list_item", "More")

# ---- a number or a stop of its own (decision 7) -------------------------------------------------


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (f"<p>{D}</p><p>(2)</p><p>So.</p>", [f("2"), p("So.")]),
        (f"<p>{D}</p><p>.</p><p>So.</p>", [f(), p("So.")]),
        (f"<p>{D} (2).</p>", [f("2")]),
        (f"<p>{D}, <b>(2)</b> so</p>", [f(), p("(2) so")]),  # words beside it: no number alone
        (f"<div>(2)</div><p>{D}</p><p>So.</p>", [f("2"), p("So.")]),
        (f"<div>(2)</div><p>{D}</p><p>,</p>", [f("2")]),
        # one number at most
        (f"<p>{D} (2)</p><p>(3)</p>", [f("2"), p("(3)")]),
        (f"<div>(1)</div><p>{D}</p><div>(2)</div>", [p("(1)"), f("2")]),
        (
            '<p><math display="block"><mi>x</mi><mtext> (2)</mtext></math></p><p>(3)</p>',
            [f("2"), p("(3)")],
        ),
        # numbers printed before their formulas
        (
            f"<div>(1)</div>{D}<div>(2)</div>{D}<div>(3)</div>{D}<p>So.</p>",
            [f("1"), f("2"), f("3"), p("So.")],
        ),
        # and after them
        (f"<p>So.</p>{D}<div>(1)</div>{D}<div>(2)</div>", [p("So."), f("1"), f("2")]),
        (f"<p>{D}</p><h2>(2)</h2>", [f(), ("heading", "(2)")]),
        (f"<p>{D}</p><p><img/></p><p>(2)</p>", [f(), ("figure", ""), p("(2)")]),
        (f"<p>As in</p><p>(2)</p><p>it is</p><p>{D}</p>", [p("As in"), p("(2)"), p("it is"), f()]),
        (f"<ul><li>So {D} (2)</li><li>More</li></ul>", [("list_item", "So"), f("2"), MORE]),
    ],
)
def test_a_formula_takes_the_number_and_the_stop_beside_it(
    body: str, expected: list[tuple[str, str]]
) -> None:
    assert shape(body) == expected


def test_the_number_a_cell_of_the_formula_prints_is_its_one_number() -> None:
    r"""KaTeX and MathJax print TeX's `\tag{2}` in a cell of its own."""
    tagged = (
        '<math display="block"><mtable><mtr><mtd><mi>a</mi></mtd><mtd><mtext>(2)</mtext></mtd>'
        "</mtr></mtable></math>"
    )
    assert shape(f"<p>So {tagged}. Then</p><p>(3)</p>") == [p("So"), f("2"), p("Then"), p("(3)")]
    assert shape(f"<p>{tagged}</p><p>(3)</p>") == [f("2"), p("(3)")]


# ---- line breaks (decision 9) -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (f"<p>{D}<br/>where m is mass<br/>of it</p>", [f(), p("where m is mass\nof it")]),
        (f"<p>{M}<br/>where m is mass</p>", [f(), p("where m is mass")]),
        (f"<p>So<br/>{D}<br/>where</p>", [p("So"), f(), p("where")]),
        (f"<p>So<br/><br/>{D}<br/>.<br/>where</p>", [p("So"), f(), p("where")]),
        # a formula of several lines is one, and a number ends it
        (f"<p>{M}<br/>{M}</p>", [f()]),
        (f"<p>{M}<br/>{M} (2)</p>", [f("2")]),
        (f"<p>{M} (1)<br/>{M} (2)<br/>so</p>", [f("1"), f("2"), p("so")]),
        (f"<p>{M}<br/>(1)<br/>{M}<br/>(2)</p>", [f("1"), f("2")]),
        (f"<ul><li>{M}<br/>so it is</li></ul>", [f(), ("list_item", "so it is")]),
    ],
)
def test_words_after_a_line_break_are_not_lost(body: str, expected: list[tuple[str, str]]) -> None:
    assert shape(body) == expected


# ---- no word is hidden, whatever the paragraph holds --------------------------------------------


@pytest.mark.parametrize(
    "maths",
    [
        # an operand in brackets, which a space precedes on the line
        "<mi>x</mi><mo>=</mo><mo>(</mo><mn>2</mn><mo>)</mo>",
        "<mi>x</mi><mo>=</mo><mrow><mo>(</mo><mn>2</mn><mo>)</mo></mrow>",
        "<mi>a</mi><mo>\u2261</mo><mi>b</mi><mspace width='1em'/><mo>(</mo><mn>2</mn><mo>)</mo>",
        "<mi>f</mi><mo>(</mo><mn>2</mn><mo>)</mo>",
    ],
)
def test_an_operand_in_brackets_is_no_number(maths: str) -> None:
    (block,) = laid_out(f'<p><math display="block">{maths}</math></p>').blocks
    assert (block.kind, block.label) == (BlockKind.FORMULA, "")
    (block,) = laid_out(f'<p><math display="block">{maths}</math> (7)</p>').blocks
    assert (block.kind, block.label) == (BlockKind.FORMULA, "7")


# each "#" is a word of its own, so that its place can be followed
PIECES = st.lists(
    st.one_of(
        st.sampled_from(["# so (2) we", "Eq. #", "[3] #", "#, too.", "#", "(#)", "<i>#</i>"]),
        st.sampled_from([D, D, M, M, "<br/>", "(2)", "(3)", ".", ",", ")", " ", " ", "\n", "!"]),
        st.sampled_from(["</p><p>", "</p><div>(4)</div><p>", "</p><ul><li>", "</li></ul><p>"]),
        st.sampled_from(["<b>", "</b>", "<p id='a'>", "<img/>", "<span hidden=''>gone</span>"]),
    ),
    max_size=14,
)


@given(PIECES)
@example(["#", D, ". ", "#"])
@example([M, "<br/>", "#"])
def test_every_word_is_in_one_block_in_the_files_order_and_never_in_a_formula(
    pieces: list[str],
) -> None:
    parts = "".join(pieces).split("#")
    words = [f"w{n}w" for n in range(len(parts) - 1)]
    body = "".join(part + word for part, word in zip(parts, [*words, ""], strict=True))
    document = laid_out(f"<p>{body}</p>")
    assert [w for block in document.blocks for w in re.findall(r"w\d+w", block.text)] == words
    for block in document.blocks:
        if block.kind is FORMULA:
            printed = block.text.replace("gone", "")
            assert set(printed) <= set("E = m c^2 (34).,;!\n"), "only maths, numbers and stops"
        if D in body and M not in body:
            assert "E = m c^2" not in block.text or block.kind is FORMULA


# ---- a formula with its number is still drawn ---------------------------------------------------

LINES = [
    ("\0", True),
    ("\0.", True),
    ("\0 , ", True),
    ("\0 (2)", True),
    ("\0 (2),", True),
    ("\0; (2)", True),
    ("(2) \0", True),
    ("(A.2) \0.", True),
    ("\0 (16a)", True),
    ("\0 [3]", False),
    ("\0 Eq. 2", False),
    ("\0 (2) (3)", False),
    ("(1) \0 (2)", False),
    ("x \0", False),
    ("\0 x", False),
    ("\0, \0.", False),
    ("\0 (2) so", False),
    ("(2)", False),
    (".", False),
    ("", False),
]


@pytest.mark.parametrize(("printed", "formula"), LINES)
def test_reader_and_layout_agree_on_what_stands_beside_a_formula(
    printed: str, formula: bool
) -> None:
    """`extraction` and `layout` may not import each other, so the pattern stands in both:
    `\\0` is the maths here."""
    runs = [
        TextRun("x" if piece == "\0" else piece, tags=("p", "math") if piece == "\0" else ("p",))
        for piece in printed.replace("\0", "|\0|").split("|")
        if piece
    ]
    assert formula_alone(tuple(runs)) is formula
    if runs:
        assert (display_number(TextLine("p1-l1", tuple(runs))) is not None) is formula


@pytest.mark.parametrize(
    ("printed", "number"),
    [
        *(("(2)", "2"), ("(2).", "2"), (", (2)", "2"), (".", ""), ("\u2026", ""), (").", "")),
        *(("(2) so", None), ("[3]", None), ("2", None), ("(2) (3)", None), ("so", None)),
    ],
)
def test_a_line_holds_only_a_number_or_a_stop(printed: str, number: str | None) -> None:
    assert aside_number(TextLine("p1-l1", (TextRun(printed, tags=("p",)),))) == number


@pytest.mark.parametrize(
    "body",
    [
        f"<p>So {D}, it is</p>",
        f"<p>{D} (2)</p>",
        f"<p>{D}</p><p>(2)</p>",
        f"<div>(2)</div><p>{D}</p>",
        f"<p>{D}<br/>so it is</p>",
        f'<p>{D}<span aria-hidden="true">E=mc2</span>.</p>',
    ],
)
def test_a_formula_with_its_number_or_stop_is_drawn(body: str, tmp_path: Path) -> None:
    path = tmp_path / "book.epub"
    path.write_bytes(make_epub(body))
    document = build_document(read_epub(path.read_bytes(), path.name))
    lines = {line.id: line for page in document.content.pages for line in page.lines}
    (formula,) = [b for b in document.blocks if b.kind is FORMULA]
    line = drawable_line(formula, lines)
    assert line is not None
    assert extract_epub_formulas(
        path, document.content.source.sha256, {line: lines[line].text}
    ) == {line: DRAWN}


def test_the_reader_before_kept_the_formula_in_its_sentence() -> None:
    """For a record made then: one line, no tag of today's, and nothing drawn."""
    reader = PageReader(1, "c1.xhtml", Anchors())
    reader.recorder = Recorder(frozenset({"p1-l1"}), older=True)
    reader.read(f'<p id="a">So <span id="b">{D}</span>, it<br/>is</p>')
    assert [(line.text, line.runs[0].tags) for line in reader.page().lines] == [
        ("So E=mc2E = mc^2, it", ("p", "#a")),
        ("is", ("p", "#a", "br")),
    ]
    assert all("display:block" not in run.tags for run in reader.page().lines[0].runs)
    assert reader.anchors.items == {("c1.xhtml", "a"): "p1-l1", ("c1.xhtml", "b"): "p1-l1"}
    assert reader.recorder.found == {}


def test_a_formula_of_several_lines_keeps_its_text() -> None:
    document = laid_out(f"<p>{M}<br/>{M}</p>")
    (block,) = document.blocks
    lines = {line.id: line for line in document.content.pages[0].lines}
    assert drawable_line(block, lines) is None


# ---- captions beside a formula ------------------------------------------------------------------


def test_a_caption_between_a_formula_and_a_picture_describes_the_picture() -> None:
    def described(body: str) -> list[str | None]:
        document = laid_out(body)
        return [
            None if b.describes is None else str(document.blocks[b.describes].kind)
            for b in document.blocks
            if b.kind is BlockKind.CAPTION
        ]

    caption = "<figcaption>A bee</figcaption>"
    assert described(f"<p>So {D}</p><figure>{caption}<img/></figure>") == ["figure"]
    assert described(f"<figure><img/>{caption}</figure><p>{D}</p>") == ["figure"]
    # the only thing it can describe
    assert described(f"<figure>{D}{caption}</figure><p>So.</p>") == ["formula"]


# ---- Markdown, read by the same reader ----------------------------------------------------------


def test_a_markdown_formula_takes_a_stop_beside_it() -> None:
    document = build_document(
        read_markdown(b"So\n\n$$\nx^2\n$$\n\n(2)\n\nit is $y$ here.\n", "a.md")
    )
    assert [(b.kind, b.label) for b in document.blocks] == [
        (PARAGRAPH, ""),
        (FORMULA, "2"),
        (PARAGRAPH, ""),
    ]
