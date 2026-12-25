"""An equation table is formulas, not a table (#2479, part 3).

LaTeXML writes a numbered or aligned display formula as a `<table>`: a row per line, empty
cells to centre it, the maths in one cell or two (left and right of the "="), and the number
in a cell of its own, last or first, which spans the rows of its formula. The markup here is
our own, written as LaTeXML is documented to write it, not taken from files it made.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from epub_maker import make_epub
from hypothesis import example, given
from hypothesis import strategies as st
from linear_time import assert_linear

from sci2audio.core import Block, BlockKind, Document, TextLine
from sci2audio.extraction import extract_epub_formulas, read_epub, read_markdown
from sci2audio.extraction.markup import Anchors, PageReader, Recorder
from sci2audio.layout import build_document, drawable_cells, drawable_line
from sci2audio.textprep import StepContext, run_steps, spoken_text

pytestmark = pytest.mark.timeout(60)

PAD = '<td class="ltx_eqn_cell ltx_eqn_center_padleft"></td>'


def maths(text: str, display: str = "inline") -> str:
    """`text`, an identifier or operator a character, with its TeX beside it."""
    inner = "".join(f"<mi>{c}</mi>" if c.isalnum() else f"<mo>{c}</mo>" for c in text)
    return (
        f'<math class="ltx_Math" display="{display}"><semantics><mrow>{inner}</mrow>'
        f'<annotation encoding="application/x-tex">{text}</annotation></semantics></math>'
    )


def number(printed: str, rows: int = 1) -> str:
    return (
        f'<td rowspan="{rows}" class="ltx_eqn_cell ltx_eqn_eqno ltx_align_right">'
        f'<span class="ltx_tag ltx_tag_equation">({printed})</span></td>'
    )


def row(*cells: str, eqno: str = "", left: str = "") -> str:
    """A row: the maths `cells` ("" for an empty one), between padding, and its number."""
    filled = "".join(f"<td>{maths(c) if c else ''}</td>" for c in cells)
    return f'<tr class="ltx_eqn_row">{left}{PAD}{filled}{PAD}{eqno}</tr>\n'


def table(*rows: str) -> str:
    return f'<table class="ltx_equation ltx_eqn_table">\n<tbody>{"".join(rows)}</tbody></table>\n'


ONE = table(
    f"<tr>{PAD}<td>{maths('E=mcc', 'block')}</td>{PAD}{number('1')}</tr>"
)  # \begin{equation}
TWO = table(row("a", "=b", eqno=number("1")), row("c", "=d", eqno=number("2")))  # align

TABLE, FORMULA = BlockKind.TABLE, BlockKind.FORMULA


def laid_out(body: str) -> Document:
    return build_document(read_epub(make_epub(body), "book.epub"))


def shape(body: str) -> list[str | tuple[str, str]]:
    """Each block: its text, but for a formula its number and its lines."""
    return [
        (block.label, block.text.replace("\n", " "))
        if block.kind is FORMULA
        else f"{block.kind}: {block.text}".replace("\n", " ")
        for block in laid_out(body).blocks
    ]


def spoken(body: str, language: str = "en") -> str:
    return spoken_text(run_steps(laid_out(body), StepContext(language), strict=True).script())


# ---- what a listener hears ----------------------------------------------------------------------


def test_each_equation_is_announced_by_its_number() -> None:
    body = f"<p>We have</p>{TWO}<p>so it holds.</p>"
    assert spoken(body) == ("We have Formula 1 is skipped. Formula 2 is skipped. so it holds.")
    assert spoken(body, "de") == (
        "We have Formel 1 wird übersprungen. Formel 2 wird übersprungen. so it holds."
    )
    assert spoken(ONE) == "Formula 1 is skipped."


# ---- one formula per number (decision 12) -------------------------------------------------------


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (ONE, [("1", "E = m c c (1)")]),
        (TWO, [("1", "a =b (1)"), ("2", "c =d (2)")]),
        # three rows with one number, in the last row or in a cell that spans them
        (
            table(row("a", "=b"), row("", "=c"), row("", "=d", eqno=number("3"))),
            [("3", "a =b =c =d (3)")],
        ),
        (
            table(row("a", "=b", eqno=number("3", 3)), row("", "=c"), row("", "=d")),
            [("3", "a =b (3) =c =d")],
        ),
        (
            table(
                row("a", "=b", eqno=number("3", 2)),
                row("", "=c"),
                row("d", "=e", eqno=number("4", 2)),
                row("", "=f"),
            ),
            [("3", "a =b (3) =c"), ("4", "d =e (4) =f")],
        ),
        # a number on the left, in one row and across two
        (
            table(row("a", "=b", left=number("1")), row("c", "=d", left=number("2"))),
            [("1", "(1) a =b"), ("2", "(2) c =d")],
        ),
        (
            table(row("a", "=b", left=number("1", 2)), row("", "=c"), row("d=e", left=number("2"))),
            [("1", "(1) a =b =c"), ("2", "(2) d = e")],
        ),
        # on the left, below a line without one
        (
            table(row("a=b"), row("c=d", left=number("1")), row("e=f", left=number("2"))),
            [("", "a = b"), ("1", "(1) c = d"), ("2", "(2) e = f")],
        ),
        # lines after the last number are no part of its formula
        (table(row("a=b", eqno=number("1")), row("c=d")), [("1", "a = b (1)"), ("", "c = d")]),
        # two in one row
        (
            table(f"<tr><td>{maths('a=b')}</td>{number('1')}<td>{maths('c=d')}</td>{number('2')}"),
            [("1", "a = b (1)"), ("2", "c = d (2)")],
        ),
        # no number: one formula a table
        (table(row("a", "=b"), row("", "=c")), [("", "a =b =c")]),
        (table(row("a")), [("", "a")]),
        # two tables in a row
        (ONE + TWO, [("1", "E = m c c (1)"), ("1", "a =b (1)"), ("2", "c =d (2)")]),
        (
            table(row("a=b")) + table(row("c=d", eqno=number("2"))) + table(row("e=f")),
            [("", "a = b"), ("2", "c = d (2)"), ("", "e = f")],
        ),
        # the last one holds only the number of the one before it (#2601)
        (table(row("a=b")) + table(f"<tr>{number('1')}</tr>"), [("1", "a = b (1)")]),
        (
            ONE + table(row("a=b")) + table(f"<tr>{number('2')}</tr>"),
            [("1", "E = m c c (1)"), ("2", "a = b (2)")],
        ),
        (
            table(row("a=b")) + ONE + table(row("c=d")) + table(f"<tr>{number('2')}</tr>"),
            [("", "a = b"), ("1", "E = m c c (1)"), ("2", "c = d (2)")],
        ),
        # the stop or the number inside the cell of the maths, or a stop in its own
        (f"<table><tr><td>{maths('a=b')}, (2)</td></tr></table>", [("2", "a = b, (2)")]),
        (
            f"<table><tr><td>{maths('a=b')}</td><td>.</td>{number('A.2')}</tr></table>",
            [("A.2", "a = b . (A.2)")],
        ),
        (
            f"<table><tr><td>{maths('a=b')}</td>{number('2')}<td>.</td></tr></table>",
            [("2", "a = b (2) .")],
        ),
        # a layout table around one formula, also in a list, a quotation or another table
        (f"<table><tr><td>{maths('E', 'block')}</td></tr></table>", [("", "E")]),
        (f"<ul><li>{table(row('a=b', eqno=number('1')))}</li></ul>", [("1", "a = b (1)")]),
        (f"<ul><li><table><tr><td>{maths('a=b')}.</td></tr></table></li></ul>", [("", "a = b.")]),
        (f"<table><tr><td>{TWO}</td></tr></table>", [("1", "a =b (1)"), ("2", "c =d (2)")]),
        # a table in the file without rows or an end
        (f"<table><td>{maths('a=b')}<td>(1)", [("1", "a = b (1)")]),
    ],
)
def test_an_equation_table_is_one_formula_a_number(
    body: str, expected: list[tuple[str, str]]
) -> None:
    assert shape(body) == expected


# ---- what stays a table (decisions 11 and 13) ---------------------------------------------------


def cells(*rows: tuple[str, ...], tag: str = "td") -> str:
    """A table as a book writes one by hand; what stands between "$" is maths."""
    out = ""
    for n, texts in enumerate(rows):
        name = tag if n == 0 else "td"
        filled = [maths(t[1:-1]) if t[:1] == "$" else t for t in texts]
        out += f"<tr>{''.join(f'<{name}>{t}</{name}>' for t in filled)}</tr>"
    return f"<table>{out}</table>"


CAPTION = "<figcaption>Table 1: Symbols.</figcaption>"


@pytest.mark.parametrize(
    "body",
    [
        # data with formulas in some cells
        cells(("$m$", "mass"), ("$E$", "energy")),
        cells(("$a$", "0.5"), ("$b$", "0.7")),
        cells(("$a=b$", "yes"), ("$c=d$", "no")),
        cells(("$a$", "[3]"), ("$b$", "[4]")),
        cells(("$a$", "(a)"), ("$b$", "(b)")),
        cells(("Symbol", "$a$"), ("$b$", "$c$")),
        # a header, of maths alone too
        cells(("$x$", "$y=x$"), ("$a$", "$b$"), tag="th"),
        # values in brackets beside a symbol: no formula has two numbers, and numbers rise
        cells(("$a$", "(12)", "(5)"), ("$b$", "(3)", "(7)")),
        cells(("$a$", "(12)"), ("$b$", "(5)")),
        cells(("$a$", "(5)"), ("$b$", "(5)")),
        cells(("(1)", "(2)"), ("(3)", "(4)")),
        # a grid of symbols and values, no equation among them
        cells(("$a$", "$b$"), ("$0$", "$1$"), ("$1$", "$0$")),
        # words between two lines, as \intertext writes them
        table(row("a=b", eqno=number("1")), "<tr><td>and</td></tr>", row("c=d")),
        table(row("a=b"), '<tr><td colspan="4">where</td></tr>', row("c=d", eqno=number("2"))),
        # two formulas in a cell, with text between them
        f"<table><tr><td>{maths('a')}, {maths('b')}</td></tr></table>",
        # an equation table and right after it another kind of table
        ONE + cells(("$m$", "mass")),
        # a picture among the cells
        f"<table><tr><td>{maths('a=b')}</td><td><img/></td>{number('1')}</tr></table>",
    ],
)
def test_a_table_of_anything_else_stays_one_table(body: str) -> None:
    (block,) = laid_out(f"<p>Words.</p>{body}<p>Words.</p>").blocks[1:-1]
    assert block.kind is TABLE


@pytest.mark.parametrize(
    "body",
    [
        TWO.replace("<tbody>", "<caption>Table 1</caption><tbody>"),
        f"<figure>{CAPTION}{TWO}</figure>",
        f"<figure>{TWO}{CAPTION}</figure>",
    ],
)
def test_a_table_with_a_caption_stays_one_table(body: str) -> None:
    blocks = laid_out(body).blocks
    assert sorted(b.kind for b in blocks) == [BlockKind.CAPTION, TABLE]
    (caption,) = [b for b in blocks if b.kind is BlockKind.CAPTION]
    assert caption.describes is not None
    assert blocks[caption.describes].kind is TABLE


def test_an_equation_table_in_a_note_stays_part_of_it() -> None:
    body = f'<aside epub:type="footnote"><p>So</p>{ONE}</aside>'
    assert shape(body) == ["footnote: So E = m c c (1)"]


def test_words_beside_an_equation_table_are_still_read() -> None:
    body = f"<p>We have</p>{ONE}where it holds (2).<p>(3)</p>"
    assert shape(body) == [
        "paragraph: We have",
        ("1", "E = m c c (1)"),
        "paragraph: where it holds (2).",
        "paragraph: (3)",
    ]


def test_a_markdown_table_with_a_header_stays_a_table() -> None:
    text = "| $a$ | $b$ |\n|---|---|\n| $c=d$ | (1) |\n"
    (block,) = build_document(read_markdown(text.encode(), "a.md")).blocks
    assert block.kind is TABLE


def test_a_markdown_table_with_empty_headers_is_its_equations() -> None:
    """Markdown has no table without a header row, so a layout table leaves it empty."""
    text = "| | |\n|---|---|\n| $a=b$ | (1) |\n| $c=d$ | (2) |\n"
    blocks = build_document(read_markdown(text.encode(), "a.md")).blocks
    assert [(b.kind, b.label) for b in blocks] == [(FORMULA, "1"), (FORMULA, "2")]


# ---- no word is hidden, whatever the table holds ------------------------------------------------

CELLS = st.lists(
    st.one_of(
        st.sampled_from(["#", "# so", "(#)", "#, too", "<b>#</b>", "<p>#</p>"]),
        st.sampled_from([maths("a=b"), maths("c", "block"), "(1)", "(2)", "(3)", ".", "", "<br/>"]),
        st.sampled_from(["</td></tr><tr><td>", "</td><td rowspan='2'>", "</table>", "<table>"]),
        st.sampled_from(["</table><p>", "</p><table><tr><td>", "<img/>", "<th>", "<caption>"]),
    ),
    max_size=14,
)


@given(CELLS)
@example([maths("a=b"), "</td><td>", "(1)", "</table>", "#"])
@example(["</p><table><tr><td>", maths("a=b"), "</table><p>", "(1)"])  # #2601
def test_no_word_is_ever_in_a_formula_and_none_is_lost(pieces: list[str]) -> None:
    parts = "</td><td>".join(pieces).split("#")
    words = [f"w{n}w" for n in range(len(parts) - 1)]
    body = "".join(part + word for part, word in zip(parts, [*words, ""], strict=True))
    document = laid_out(f"<table><tr><td>{body}</td></tr></table>")
    found = [w for block in document.blocks for w in re.findall(r"w\d+w", block.text)]
    assert sorted(found) == sorted(words)
    items = [part.item for block in document.blocks for part in block.parts]
    assert sorted(items) == sorted(document.content.items()), "every line in one block"
    for block in document.blocks:
        if block.kind is FORMULA:
            assert set(block.text) <= set("a = bc(123).\n")
            assert set(block.text) & set("ac"), "a formula holds maths"


# ---- a formula of several cells is drawn --------------------------------------------------------


def drawn(body: str, tmp_path: Path) -> list[str]:
    """Each formula's markup, as the player asks for it."""
    path = tmp_path / "book.epub"
    path.write_bytes(make_epub(body))
    document = build_document(read_epub(path.read_bytes(), path.name))
    lines = {line.id: line for page in document.content.pages for line in page.lines}
    formulas = [b for b in document.blocks if b.kind is FORMULA]
    groups = [asked(block, lines) for block in formulas]
    texts = {item: lines[item].text for group in groups for item in group}
    several = [group for group in groups if len(group) > 1]
    found = extract_epub_formulas(path, document.content.source.sha256, texts, several)
    assert found is not None
    assert set(found) <= {group[0] for group in groups}
    return [found.get(group[0], "") for group in groups]


def asked(block: Block, lines: dict[str, TextLine]) -> tuple[str, ...]:
    one = drawable_line(block, lines)
    several = drawable_cells(block, lines)
    assert one is None or not several
    return several if one is None else (one,)


def mtd(text: str, attributes: str = "") -> str:
    inner = "".join(f"<mi>{c}</mi>" if c.isalnum() else f"<mo>{c}</mo>" for c in text)
    return f'<mtd displaystyle="true"{attributes}><mrow><mrow>{inner}</mrow></mrow></mtd>'


ALONE = (
    '<math display="block"><mrow><mi>E</mi><mo>=</mo><mi>m</mi><mi>c</mi><mi>c</mi></mrow></math>'
)


def mtable(*rows: str) -> str:
    inside = "".join(f"<mtr>{cells}</mtr>" for cells in rows)
    return f'<math display="block"><mtable>{inside}</mtable></math>'


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (TWO, [mtable(mtd("a") + mtd("=b")), mtable(mtd("c") + mtd("=d"))]),
        # an empty cell keeps its place, and the number none
        (
            table(row("a", "=b", eqno=number("3", 3)), row("", "=c"), row("", "=d")),
            [mtable(mtd("a") + mtd("=b"), "<mtd></mtd>" + mtd("=c"), "<mtd></mtd>" + mtd("=d"))],
        ),
        (
            table(row("a", "=b", left=number("3", 2)), row("", "=c")),
            [mtable(mtd("a") + mtd("=b"), "<mtd></mtd>" + mtd("=c"))],
        ),
        # cells that span columns or rows
        (
            f"<table><tr><td colspan='2'>{maths('a')}</td></tr>"
            f"<tr><td></td><td>{maths('=b')}</td></tr></table>",
            [mtable(mtd("a", ' columnspan="2"'), "<mtd></mtd>" + mtd("=b"))],
        ),
        (
            f"<table><tr><td rowspan='2'>{maths('a=')}</td><td>{maths('b')}</td></tr>"
            f"<tr><td>{maths('c')}</td></tr></table>",
            [mtable(mtd("a=", ' rowspan="2"') + mtd("b"), mtd("c"))],
        ),
        # aligned as the file aligns them
        (
            f"<table><tr><td class='ltx_td ltx_align_right'>{maths('a')}</td>"
            f"<td align='left'>{maths('=b')}</td></tr></table>",
            [mtable(mtd("a", ' class="cell-right"') + mtd("=b", ' class="cell-left"'))],
        ),
        # one cell of maths is drawn as before
        (ONE, [ALONE]),
    ],
)
def test_a_formula_of_several_cells_is_drawn_as_a_table(
    body: str, expected: list[str], tmp_path: Path
) -> None:
    assert drawn(body, tmp_path) == expected


@pytest.mark.parametrize(
    "body",
    [
        # one cell that cannot be drawn
        f"<table><tr><td>{maths('a')}</td><td><math><mo>=</mo><menclose/></math></td></tr></table>",
        # two lines in one cell
        f"<table><tr><td>{maths('a', 'block')}{maths('=b', 'block')}</td></tr></table>",
        # more columns than a formula has
        f"<table><tr><td>{maths('a')}</td><td colspan='500'></td><td>{maths('=b')}</td></table>",
    ],
)
def test_a_formula_with_a_cell_that_cannot_be_drawn_keeps_its_text(
    body: str, tmp_path: Path
) -> None:
    assert drawn(body, tmp_path) == [""]


def test_cells_of_another_text_draw_nothing(tmp_path: Path) -> None:
    path = tmp_path / "book.epub"
    path.write_bytes(make_epub(TWO))
    sha256 = read_epub(path.read_bytes(), path.name).source.sha256
    texts = {"p1-l1": "a", "p1-l2": "=x"}
    assert extract_epub_formulas(path, sha256, texts, [("p1-l1", "p1-l2")]) is None


def test_the_reader_before_told_nothing_of_a_tables_rows() -> None:
    """For a record made then: the same lines, and no tag of today's."""
    today, before = PageReader(1, "c1.xhtml", Anchors()), PageReader(1, "c1.xhtml", Anchors())
    before.recorder = Recorder(frozenset(), older=True)
    for reader in (today, before):
        reader.read(TWO)
    tags = [{t for run in line.runs for t in run.tags} for line in before.page().lines]
    assert not any(tag.startswith("row") for found in tags for tag in found)
    assert any(tag.startswith("row") for line in today.page().lines for tag in line.runs[0].tags)
    # what a data table holds is as it was, in every reading
    data = PageReader(1, "c1.xhtml", Anchors())
    data.read("<table><tr><td>mass</td><td>0.5</td></tr></table>")
    assert [line.runs[0].tags for line in data.page().lines] == [("table", "tr", "td")] * 2


# ---- a large table ------------------------------------------------------------------------------


def test_a_long_equation_table_is_read_and_drawn_in_linear_time() -> None:
    """Rows of cells that span others, and one formula over all of them."""

    def body(size: int) -> str:
        cell = f"<td rowspan='99' colspan='9'></td><td>{maths('a=b')}</td>"
        return f"<table>{f'<tr>{cell}</tr>' * size}</table>"

    def run(text: str) -> Document:
        document = laid_out(text)
        lines = {line.id: line for line in document.content.pages[0].lines}
        (block,) = document.blocks
        assert len(drawable_cells(block, lines)) == len(lines)
        reader = PageReader(1, "c1.xhtml", Anchors())
        reader.recorder = Recorder(frozenset(lines))
        reader.read(text)
        reader.recorder.join([tuple(lines)])
        assert reader.recorder.found == {}, "too large to draw"
        return document

    assert_linear(run, body, 4_000)


def test_a_long_table_repeats_few_tags() -> None:
    reader = PageReader(1, "c1.xhtml", Anchors())
    reader.read(f"<table>{f'<tr><td>{maths("a")}</td><td>(1)</td></tr>' * 500}</table>")
    assert len(reader.lines) == 1000
    assert len({run.tags for line in reader.lines for run in line.runs}) == 3
