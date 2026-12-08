"""Layout on made-up pages: tables, figures and algorithms as placeholders (Issue #21 step 3,
PR D1, D-88 to D-91; #38, #51).

One column between x 70 and x 526 as in `test_layout`, body text in 10 point. A paragraph of
running text at the top of the page sets the line pitch; the floats stand below it.
"""

import itertools

import pytest
from hypothesis import given
from hypothesis import strategies as st
from test_layout import LEFT, MIDDLE, RIGHT, line, short, two_columns

from sci2audio.core import (
    Block,
    BlockKind,
    Box,
    Content,
    Document,
    Drawing,
    FurnitureRole,
    Metadata,
    Page,
    Picture,
    Source,
    SourceFormat,
    TextLine,
    TextRun,
)
from sci2audio.layout import build_document
from sci2audio.layout.build import columns_per_page
from sci2audio.layout.geometry import held_by_one
from sci2audio.layout.order import Element, figures, wraps
from sci2audio.layout.settings import LayoutSettings

_ids = itertools.count()


def running(top: float = 100, count: int = 10, x0: float = LEFT, x1: float = RIGHT) -> list:
    """A paragraph of running text, its lines 14 points apart."""
    return [line(f"Running text, line {k}.", x0, top + 14 * k, x1) for k in range(count)]


def rule(x0: float, y: float, x1: float) -> Drawing:
    return Drawing(f"d{next(_ids)}", Box(x0, y, x1, y + 0.5))


def bold(text: str, x0: float, y0: float, x1: float) -> TextLine:
    found = line(text, x0, y0, x1)
    return TextLine(found.id, (TextRun(text, "Times-Bold", 10.0, bold=True),), found.box)


def algorithm_caption(label: str, name: str, x0: float, y0: float) -> TextLine:
    """ "Algorithm 1 CKY": the label in bold, the name not (D-87)."""
    found = line(f"{label} {name}", x0, y0, x0 + 120)
    runs = (TextRun(label, "Times-Bold", 10.0, bold=True), TextRun(f" {name}", "Times", 10.0))
    return TextLine(found.id, runs, found.box)


def build(*pages: list) -> Document:
    """Pages of lines, pictures and drawings."""
    return build_document(
        Content(
            Source("test.pdf", SourceFormat.PDF),
            tuple(
                Page(
                    n,
                    tuple(i for i in items if isinstance(i, TextLine)),
                    tuple(i for i in items if isinstance(i, Picture)),
                    tuple(i for i in items if isinstance(i, Drawing)),
                    width=600,
                    height=800,
                )
                for n, items in enumerate(pages, start=1)
            ),
            Metadata(),
        )
    )


def of(doc: Document, kind: BlockKind) -> list[Block]:
    return [block for block in doc.blocks if block.kind is kind]


def named(doc: Document, label: str) -> Block:
    """The block the caption with this label names."""
    caption = next(b for b in of(doc, BlockKind.CAPTION) if b.label == label)
    assert caption.describes is not None
    return doc.blocks[caption.describes]


def table(top: float, rows: list[list[str]], size: float = 10.0) -> list[TextLine]:
    """Cells 120 points apart, rows 14 points apart."""
    return [
        line(cell, LEFT + 120 * c, top + 14 * r, LEFT + 60 + 120 * c, size=size)
        for r, row in enumerate(rows)
        for c, cell in enumerate(row)
    ]


ROWS = [["Model", "F1", "EM"], ["A", "1.0", "2.0"], ["B", "3.0", "4.0"]]
READ = "Model F1 EM\nA 1.0 2.0\nB 3.0 4.0"


# Tables


def test_a_table_between_rules_is_read_row_by_row() -> None:
    """Its cells row by row, joined by a space; its rules among its parts (#38)."""
    rules = [rule(LEFT, 297, RIGHT), rule(LEFT, 312, RIGHT), rule(LEFT, 340, RIGHT)]
    caption = line("Table 1: Scores of the models.", LEFT, 350, 300)
    doc = build([*running(), *table(300, ROWS), caption, *rules])
    found = named(doc, "Table 1")
    assert (found.kind, found.text) == (BlockKind.TABLE, READ)
    assert {r.id for r in rules} <= {part.item for part in found.parts}
    assert [b.kind for b in doc.blocks] == [BlockKind.PARAGRAPH, BlockKind.TABLE, BlockKind.CAPTION]


def test_a_german_table_caption_names_a_table() -> None:
    """#235, D-506: "Tabelle" and "Tab." name a TABLE, "Abb." a FIGURE."""
    for label in ("Tabelle 1", "Tab. 1", "TABELLE 1"):
        rules = [rule(LEFT, 297, RIGHT), rule(LEFT, 312, RIGHT), rule(LEFT, 340, RIGHT)]
        caption = line(f"{label}: Ergebnisse der Modelle.", LEFT, 350, 300)
        doc = build([*running(), *table(300, ROWS), caption, *rules])
        assert (named(doc, label).kind, named(doc, label).text) == (BlockKind.TABLE, READ)
    rules = [rule(LEFT, 297, RIGHT), rule(LEFT, 312, RIGHT), rule(LEFT, 340, RIGHT)]
    caption = line("Abb. 1: Ergebnisse der Modelle.", LEFT, 350, 300)
    doc = build([*running(), *table(300, ROWS), caption, *rules])
    assert named(doc, "Abb. 1").kind is BlockKind.FIGURE


def test_a_caption_above_its_table_names_the_table_below() -> None:
    caption = line("Table 2. Scores of the models.", LEFT, 290, 300)
    rules = [rule(LEFT, 305, RIGHT), rule(LEFT, 348, RIGHT)]
    after = running(top=380, count=3)
    doc = build([*running(), caption, *table(308, ROWS), *rules, *after])
    assert named(doc, "Table 2").text == READ
    assert [b.text for b in of(doc, BlockKind.PARAGRAPH)][-1] == "\n".join(a.text for a in after)


def test_a_table_without_rules_is_its_rows_of_small_cells() -> None:
    """Cells set smaller than the running text: a cell brings the others on its row."""
    caption = line("Table 3: Scores.", 250, 350, 330)
    doc = build([*running(), *table(300, ROWS, size=8), caption])
    assert named(doc, "Table 3").text == READ


def test_white_between_two_rules_of_a_table_is_inside_it() -> None:
    """chi's Table 4: examples in rows that rules divide, with white inside each row."""
    rules = [rule(LEFT, y, RIGHT) for y in (297, 345, 393)]
    cells = []
    for top in (300, 348):
        cells += [
            line(f"Text {top}.", LEFT, top, RIGHT),
            line(f"Classes {top}.", LEFT, top + 28, 300),
        ]
    caption = line("Table 4: Examples.", LEFT, 400, 300)
    doc = build([*running(), *cells, caption, *rules, *running(top=440, count=3)])
    found = named(doc, "Table 4")
    assert found.text == "\n".join(c.text for c in cells)
    assert {r.id for r in rules} <= {part.item for part in found.parts}


def test_text_after_the_white_below_a_table_is_not_part_of_it() -> None:
    rules = [rule(LEFT, 297, RIGHT), rule(LEFT, 340, RIGHT)]
    caption = line("Table 1: Scores.", LEFT, 350, 300)
    after = running(top=380, count=3)
    doc = build([*running(), *table(300, ROWS), caption, *rules, *after])
    assert named(doc, "Table 1").text == READ
    assert of(doc, BlockKind.PARAGRAPH)[-1].text == "\n".join(a.text for a in after)


def centred(text: str, y: float, size: float = 8.0, width: float = 0.0) -> TextLine:
    """A line centred in the column, `width` wide (5 points a letter if 0)."""
    half = (width or 0.5 * size * len(text)) / 2
    middle = (LEFT + RIGHT) / 2
    return line(text, middle - half, y, middle + half, size=size)


def ieee_table(label: str = "TABLE I", x_label: float | None = None) -> tuple[list, list]:
    """#1765, as in the IEEE sample: the label in capitals and the title on the line below
    it, both centred over the table and set in 8 point, the table's three rules (`\\hline`)
    as wide as the table only, its cells in 8 point; running text after it."""
    head = centred(label, 290)
    if x_label is not None:
        head = line(label, x_label, 290, x_label + 30, size=8.0)
    title = centred("Scores of the Models", 299)
    rules = [rule(200, 316, 400), rule(200, 325.5, 400), rule(200, 353, 400)]
    cells = [
        line(cell, 205 + 60 * c, 316 + 9.2 * r, 245 + 60 * c, size=8.0)
        for r, row in enumerate(ROWS)
        for c, cell in enumerate(row)
    ]
    return [head, title, *cells, *rules, *running(top=380, count=3)], cells


def test_an_ieee_table_label_over_its_title_is_a_caption_naming_the_table_below() -> None:
    """#1765: "TABLE I", centred, then its title: one caption labelled "TABLE I"; the
    cells below it, up to the table's last rule, are one TABLE block it names."""
    items, cells = ieee_table()
    doc = build([*running(), *items])
    assert [(c.label, c.text) for c in of(doc, BlockKind.CAPTION)] == [
        ("TABLE I", "TABLE I\nScores of the Models")
    ]
    found = named(doc, "TABLE I")
    assert (found.kind, found.text) == (BlockKind.TABLE, READ)
    assert {c.id for c in cells} <= {part.item for part in found.parts}


def test_any_roman_numeral_numbers_an_ieee_table() -> None:
    for label in ("TABLE II", "TABLE IV", "TABLE XIV"):
        items, _ = ieee_table(label)
        assert named(build([*running(), *items]), label).kind is BlockKind.TABLE


def test_a_table_label_that_is_not_centred_is_no_caption() -> None:
    """At the column's left edge "TABLE I" may be a line of running text."""
    items, _ = ieee_table(x_label=LEFT)
    assert of(build([*running(), *items]), BlockKind.CAPTION) == []


def test_a_centred_table_label_with_no_title_below_is_no_caption() -> None:
    lone = centred("TABLE I", 290)
    doc = build([*running(), lone, *running(top=330, count=3)])
    assert of(doc, BlockKind.CAPTION) == []


# Figures


def test_a_chart_holds_its_axis_text() -> None:
    """The text beside and below the graphics, up to the caption, is the figure's."""
    curve = Drawing("curve", Box(120, 300, 400, 380))
    axis = Drawing("axis", Box(115, 300, 115.5, 385))
    ticks = [line("0", 100, 375, 108), line("10", 96, 300, 108), line("time", 240, 392, 270)]
    caption = line("Figure 1: The signal over time.", LEFT, 412, 300)
    doc = build([*running(), *ticks, caption, curve, axis])
    found = named(doc, "Figure 1")
    assert found.kind is BlockKind.FIGURE
    assert {part.item for part in found.parts} == {"curve", "axis", *(t.id for t in ticks)}
    assert found.text == "10\n0\ntime"


def test_a_short_caption_takes_the_text_its_figure_grows_to() -> None:
    """A caption narrower than its chart: the axis shows how wide the chart is, and the
    tick labels beside the caption are the chart's, though they are read before the axis."""
    frame, axis = (
        Drawing("frame", Box(LEFT, 200, RIGHT, 200.5)),
        Drawing("axis", Box(LEFT, 400, RIGHT, 400.5)),
    )
    ticks = [line(str(k), LEFT + 50 * k, 404, LEFT + 50 * k + 10) for k in range(10)]
    caption = line("Figure 1: Results.", 270, 420, 330)
    doc = build([*running(60, 5), frame, axis, *ticks, caption, *running(440, 3)])
    found = named(doc, "Figure 1")
    assert {t.id for t in ticks} <= {part.item for part in found.parts}
    assert found.text == "0 1 2 3 4 5 6 7 8 9"
    assert all(t.text not in p.text.split() for p in of(doc, BlockKind.PARAGRAPH) for t in ticks)


def test_a_caption_takes_every_marker_of_a_wide_cloud() -> None:
    """A cloud of small markers wider than its caption is one figure, whatever order the
    markers are met in."""
    cloud = [
        Drawing(f"m{c}-{r}", Box(LEFT + 3 * c, 200 + 3 * r, LEFT + 3 * c + 2.5, 202.5 + 3 * r))
        for c in range(100)
        for r in range(20)
    ]
    caption = line("Figure 1: Cloud.", 300, 270, 360)
    doc = build([*running(60, 5), *cloud, caption, *running(300, 3)])
    found = named(doc, "Figure 1")
    assert {m.id for m in cloud} <= {part.item for part in found.parts}


def test_running_text_that_names_a_figure_names_nothing() -> None:
    """ "Figure 1 gives …" is no caption (D-85): the picture above it is a figure no caption
    names, and the text stays a paragraph."""
    picture = Picture("pic", Box(150, 300, 450, 400))
    text = line("Figure 1 gives the accuracy of each model.", LEFT, 410, 400)
    doc = build([*running(), text, picture])
    assert of(doc, BlockKind.CAPTION) == []
    assert [b.text for b in of(doc, BlockKind.FIGURE)] == [""]
    assert of(doc, BlockKind.PARAGRAPH)[-1].text == text.text


def test_figures_side_by_side_are_named_by_their_own_captions() -> None:
    """Each caption reads up its own column (hardt's charts, two to a row)."""
    left = Picture("left", Box(LEFT, 80, 280, 180))
    right = Picture("right", Box(310, 80, 520, 180))
    captions = [line("Figure 1: Left.", LEFT, 190, 200), line("Figure 2: Right.", 310, 190, 440)]
    text = [[*column[:-1], short(column[-1])] for column in two_columns("text", 230, 15)]
    doc = build([*captions, *text[0], *text[1], left, right])
    assert [p.item for p in named(doc, "Figure 1").parts] == ["left"]
    assert [p.item for p in named(doc, "Figure 2").parts] == ["right"]


def test_a_caption_between_two_figures_names_the_nearer_one() -> None:
    upper, lower = (
        Picture("upper", Box(LEFT, 300, 280, 400)),
        Picture("lower", Box(LEFT, 425, 280, 525)),
    )
    captions = [line("Figure 1: Upper.", LEFT, 405, 200), line("Figure 2: Lower.", LEFT, 530, 200)]
    doc = build([*running(), *captions, upper, lower])
    assert [p.item for p in named(doc, "Figure 1").parts] == ["upper"]
    assert [p.item for p in named(doc, "Figure 2").parts] == ["lower"]


# Algorithms


def listing(
    x0: float, top: float, label: str, name: str, code: list[str], width: float = 210
) -> list:
    """An algorithm in a box `width` points wide: a rule, the caption, a rule, numbered
    lines (the number a line of its own, as pdfium gives it), a rule."""
    items: list = [rule(x0, top, x0 + width), algorithm_caption(label, name, x0, top + 3)]
    items.append(rule(x0, top + 15, x0 + width))
    for k, text in enumerate(code):
        y = top + 18 + 13 * k
        items += [line(f"{k + 1}:", x0 + 2, y, x0 + 10, size=8), line(text, x0 + 14, y, x0 + 150)]
    items.append(rule(x0, top + 20 + 13 * len(code), x0 + width))
    return items


CODE = ["def CKY(w):", "β ← 0 ▷ Initialize", "return β"]


def test_an_algorithm_is_read_line_by_line_with_its_numbers() -> None:
    """Each numbered line with its number first; its box's rules are its parts (#38)."""
    items = listing(LEFT, 300, "Algorithm 1", "CKY", CODE)
    doc = build([*running(), *items, *running(top=400, count=3)])
    found = named(doc, "Algorithm 1")
    assert (found.kind, found.text) == (
        BlockKind.FIGURE,
        "1: def CKY(w):\n2: β ← 0 ▷ Initialize\n3: return β",
    )
    rules = [i.id for i in items if isinstance(i, Drawing)]
    assert set(rules) <= {part.item for part in found.parts}
    kinds = [b.kind for b in doc.blocks]
    assert kinds == [BlockKind.PARAGRAPH, BlockKind.CAPTION, BlockKind.FIGURE, BlockKind.PARAGRAPH]


def test_two_algorithms_in_one_figure_are_one_block_all_three_captions_name() -> None:
    """nowak's Figure 1 (D-89): the left listing, then the right one."""
    left = listing(LEFT, 80, "Algorithm 1", "CKY", CODE)
    right = listing(MIDDLE + 8, 80, "Algorithm 2", "JL", ["def JL(w):", "return π"])
    caption = line("Figure 1: Pseudocode for CKY (left) and JL (right).", 140, 145, 460)
    columns = two_columns("text", 180, 15)
    doc = build([*left, *right, caption, *columns[0], *columns[1]])
    found = named(doc, "Figure 1")
    assert named(doc, "Algorithm 1") is found
    assert named(doc, "Algorithm 2") is found
    assert found.text == (
        "1: def CKY(w):\n2: β ← 0 ▷ Initialize\n3: return β\n1: def JL(w):\n2: return π"
    )
    assert len(of(doc, BlockKind.FIGURE)) == 1


def test_a_drawing_on_an_algorithm_caption_line_is_in_one_block() -> None:
    """#123: a flat caption and a flat drawing at the same height: the drawing stands both
    below the caption and above it, and the walk below and the box top both took it."""
    caption = algorithm_caption("Algorithm 0", "0", 0, 0)
    caption = TextLine(caption.id, caption.runs, Box(0, 0, 1, 0))
    drawing = Drawing("d", Box(0, 0, 1, 0))
    doc = build([caption, drawing])
    holding = [b for b in doc.blocks if "d" in {p.item for p in b.parts}]
    assert len(holding) == 1
    assert [p.item for p in holding[0].parts] == ["d"]
    assert named(doc, "Algorithm 0") is holding[0]


# A ruled float with text wrapping beside it (#1955)

BESIDE = 300.0  # where the text beside a ruled float ends: 0.5 of the text, under `wide`
FLOAT = 310.0  # where the float's rules start
STEPS = ["for t = 0 do", "receive y(x)", "form the point", "receive y(x')", "update x", "end"]


def prose(name: str, top: float, count: int, x1: float = RIGHT, last_short: bool = True) -> list:
    """A paragraph of `count` lines 14 points apart from `top`, ending at `x1`, its last
    line ending short, at x 200, unless `last_short` is False."""
    ends = [x1] * (count - 1) + [200.0 if last_short else x1]
    return [line(f"{name} line {k}.", LEFT, top + 14 * k, end) for k, end in enumerate(ends)]


def display(text: str, x0: float, y0: float, x1: float) -> TextLine:
    """A row of a display formula, set in a math font."""
    return TextLine(f"m{next(_ids)}", (TextRun(text, "CMMI10", 10.0),), Box(x0, y0, x1, y0 + 10))


def ruled_table(x0: float, top: float) -> list:
    """Table 1 at `x0`, its caption over it, three rules, two rows of cells and a head."""
    items: list = [line("Table 1: Accuracy of the models.", x0, top, x0 + 180)]
    items += [rule(x0, top + 12, RIGHT), rule(x0, top + 27, RIGHT), rule(x0, top + 57, RIGHT)]
    for r, row in enumerate([["Model", "Clean", "Robust"], ["A", "77.18", "39.08"]]):
        y = top + 15 + 14 * r + (1 if r else 0)
        items += [line(cell, x0 + 4 + 70 * c, y, x0 + 54 + 70 * c) for c, cell in enumerate(row)]
    return items


def kinds_of(doc: Document) -> list[BlockKind]:
    return [b.kind for b in doc.blocks]


def joined_text(lines: list[TextLine]) -> str:
    return "\n".join(li.text for li in lines)


def test_text_that_wraps_beside_a_ruled_algorithm_is_one_column() -> None:
    """#1955 (Qiu p5): Algorithm 1, ruled above and below, stands at the right edge of the
    text, and a paragraph wraps beside it in lines narrower than `wide` of the text, then
    goes on under it across the text. The page is one column: the paragraph is read whole,
    then the algorithm's caption and its lines."""
    above = prose("above", 60, 5)
    beside = prose("beside", 150, 8, x1=BESIDE, last_short=False)  # down to y 258
    algorithm = listing(FLOAT, 148, "Algorithm 1", "LeGo-BiO", STEPS, width=RIGHT - FLOAT)
    under = prose("under", 262, 4)
    doc = build([*above, *beside, *algorithm, *under])
    assert columns_per_page(doc.content) == [1]
    assert kinds_of(doc) == [BlockKind.PARAGRAPH] * 2 + [BlockKind.CAPTION, BlockKind.FIGURE]
    assert doc.blocks[1].text == joined_text([*beside, *under])
    assert named(doc, "Algorithm 1") is doc.blocks[3]


def test_a_paragraph_beside_a_ruled_algorithm_is_read_whole_through_its_display() -> None:
    """#1955 (Qiu p5): the text beside the algorithm ends short before a display under it
    ("…, because" and the display), and the paragraph goes on after the display at the
    text's left edge. The paragraph is read whole, its display in it, and the algorithm
    after its end, before the next paragraph."""
    above = prose("above", 60, 5)
    beside = prose("beside", 150, 8, x1=BESIDE)  # ends short at y 258
    algorithm = listing(FLOAT, 148, "Algorithm 1", "LeGo-BiO", STEPS, width=RIGHT - FLOAT)
    formula = display("[h]j = ⟨∇y(x)e, ∇f(x, y)⟩.", 200, 266, 380)
    rest = prose("rest", 282, 3)
    following = prose("following", 330, 3)
    doc = build([*above, *beside, *algorithm, formula, *rest, *following])
    assert columns_per_page(doc.content) == [1]
    assert kinds_of(doc) == [
        BlockKind.PARAGRAPH,
        BlockKind.PARAGRAPH,
        BlockKind.FORMULA,
        BlockKind.PARAGRAPH,
        BlockKind.CAPTION,
        BlockKind.FIGURE,
        BlockKind.PARAGRAPH,
    ]
    texts = [b.text for b in doc.blocks if b.kind is BlockKind.PARAGRAPH]
    assert texts == [joined_text(group) for group in (above, beside, rest, following)]


@pytest.mark.parametrize("end", [200.0, BESIDE - 2], ids=["short", "near the white"])
def test_text_that_wraps_beside_a_ruled_table_is_one_column(end: float) -> None:
    """#1955, #1939 (Qiu p9): a table with its caption over it and three rules stands at the
    right edge of the text, a paragraph wrapping beside it and going on under it across
    the text. The page is one column, the paragraph read whole, then the table's caption
    and its cells. The paragraph's last line under the table ends short of the text's edge,
    even where it ends just short of the white beside the table: the caption starts afresh."""
    above = prose("above", 60, 5)
    beside = prose("beside", 150, 6, x1=BESIDE, last_short=False)  # down to y 230
    under = prose("under", 234, 4)
    under[-1] = line(under[-1].text, LEFT, 276, end)
    doc = build([*above, *beside, *ruled_table(FLOAT, 148), *under])
    assert columns_per_page(doc.content) == [1]
    assert kinds_of(doc) == [BlockKind.PARAGRAPH] * 2 + [BlockKind.CAPTION, BlockKind.TABLE]
    assert doc.blocks[1].text == joined_text([*beside, *under])
    assert named(doc, "Table 1").text == "Model Clean Robust\nA 77.18 39.08"


@pytest.mark.parametrize("at_top", [True, False], ids=["top", "foot"])
def test_a_ruled_algorithm_in_the_right_column_keeps_two_columns(at_top: bool) -> None:
    """#1955: an algorithm ruled across the right column of a two-column page, at its top or
    its foot, with the column's text under or over it, is no wrap: the page counts two
    columns, read left column first."""
    left = [line(f"left {k}.", LEFT, 80 + 14 * k, MIDDLE - 8) for k in range(30)]
    algorithm = listing(MIDDLE + 8, 0, "Algorithm 1", "LeGo-BiO", STEPS, width=RIGHT - MIDDLE - 8)
    height = 20 + 13 * len(STEPS)
    top = 80 if at_top else 80 + 14 * 29 + 10 - height
    algorithm = [shifted(item, top) for item in algorithm]
    first = 80 + height + 12 if at_top else 80
    right = [line(f"right {k}.", MIDDLE + 8, first + 14 * k, RIGHT) for k in range(20)]
    doc = build([*left, *algorithm, *right])
    assert columns_per_page(doc.content) == [2]
    read = [li for b in doc.blocks for li in b.text.split("\n")]
    assert read.index("left 29.") < read.index("right 0.")


def test_two_ruled_algorithms_side_by_side_are_no_wrap() -> None:
    """#1955 (nowak p3): two listings side by side, each ruled across its column, the right
    one at the text's edge, with their figure's caption across the page under them: the
    left listing's lines are no text wrapping beside the right one. Both are one FIGURE
    block, and the columns under them are read left one first."""
    left = listing(LEFT, 80, "Algorithm 1", "CKY", CODE, width=MIDDLE - 8 - LEFT)
    right = listing(MIDDLE + 8, 80, "Algorithm 2", "JL", CODE[:2], width=RIGHT - MIDDLE - 8)
    caption = line("Figure 1: Pseudocode for CKY (left) and JL (right).", 140, 145, 460)
    columns = two_columns("text", 180, 15)
    items = [*left, *right, caption, *columns[0], *columns[1]]
    elements = [Element(i.box, i) for i in items if isinstance(i, TextLine) and i.box]
    elements += figures([i for i in items if isinstance(i, Drawing)], 2.0)
    assert wraps(elements, RIGHT - LEFT, 10.0, LayoutSettings()) == []
    doc = build(items)
    found = named(doc, "Figure 1")
    assert named(doc, "Algorithm 1") is found
    assert named(doc, "Algorithm 2") is found
    assert len(of(doc, BlockKind.FIGURE)) == 1
    assert columns_per_page(doc.content) == [2]


def shifted(item: TextLine | Drawing, by: float) -> TextLine | Drawing:
    """The item moved down the page by `by` points."""
    box = item.box or Box(0, 0, 0, 0)
    moved = Box(box.x0, box.y0 + by, box.x1, box.y1 + by)
    if isinstance(item, Drawing):
        return Drawing(item.id, moved)
    return TextLine(item.id, item.runs, moved)


# Graphics no caption names


def test_a_logo_on_every_page_is_a_running_head() -> None:
    """D-91: the JOSS logo."""
    pages = [[Picture(f"logo{n}", Box(18, 12, 174, 72)), *running()] for n in range(3)]
    doc = build(*pages)
    logos = [b for b in doc.blocks if b.parts[0].item.startswith("logo")]
    assert [(b.kind, b.role, b.text) for b in logos] == [
        (BlockKind.FURNITURE, FurnitureRole.RUNNING_HEAD, "")
    ] * 3


def test_a_mark_before_a_running_head_joins_it_and_is_no_figure() -> None:
    """A mark read before anything else, with a running-head logo after it, joins the
    logo's block: it moves past no block and is announced as no figure."""
    mark = Picture("mark", Box(20, 20, 24, 24))
    logos = [Picture(f"logo{n}", Box(500, 30, 540, 70)) for n in range(4)]
    doc = build(
        *([mark, logos[0], *running()] if n == 0 else [logos[n], *running()] for n in range(4))
    )
    assert of(doc, BlockKind.FIGURE) == []
    head = doc.blocks[0]
    assert head.kind is BlockKind.FURNITURE
    assert [part.item for part in head.parts] == ["mark", "logo0"]


def test_a_mark_read_right_after_a_running_head_joins_it_after_its_parts() -> None:
    """#649: a loose mark read just after a repeated logo joins the running head that
    `_place` builds, as its last part, never a block of its own or the paragraph after."""
    mark = Picture("mark", Box(545, 40, 549, 44))
    logos = [Picture(f"logo{n}", Box(500, 30, 540, 70)) for n in range(4)]
    doc = build(
        *([logos[0], mark, *running()] if n == 0 else [logos[n], *running()] for n in range(4))
    )
    assert of(doc, BlockKind.FIGURE) == []
    head = doc.blocks[0]
    assert (head.kind, head.role) == (BlockKind.FURNITURE, FurnitureRole.RUNNING_HEAD)
    assert [part.item for part in head.parts] == ["logo0", "mark"]
    assert all("mark" not in {p.item for p in b.parts} for b in doc.blocks[1:])


def test_a_rule_between_paragraphs_joins_the_paragraph_before_it() -> None:
    """D-90: its text stays as it was; the rule is its last part."""
    first, second = running(), running(top=270, count=4)
    line_ = rule(LEFT, 250, RIGHT)
    doc = build([*first, *second, line_])
    assert [b.text for b in doc.blocks] == [
        "\n".join(li.text for li in first),
        "\n".join(li.text for li in second),
    ]
    assert doc.blocks[0].parts[-1].item == line_.id


def test_a_footnote_rule_is_part_of_the_footnote() -> None:
    """#51: the rule over the notes is no figure, but the first part of the note below it."""
    notes_rule = Drawing("rule", Box(LEFT, 700, LEFT + 60, 700.5))
    note = line("1 A note in small letters.", LEFT, 705, LEFT + 120, size=8)
    doc = build([*running(top=400, count=20), note, notes_rule])
    footnote = of(doc, BlockKind.FOOTNOTE)[0]
    assert [p.item for p in footnote.parts] == ["rule", note.id]
    assert footnote.text == note.text
    assert of(doc, BlockKind.FIGURE) == []


def test_an_icon_joins_the_block_before_it() -> None:
    """An ORCID icon by an author's name is no figure. Set below the last line, outside its
    box, it stands in no line and joins the block read before it (D-90; inside a line, #58)."""
    icon = Picture("icon", Box(200, 238, 208, 246))
    doc = build([*running(), icon])
    assert of(doc, BlockKind.FIGURE) == []
    assert doc.blocks[0].parts[-1].item == "icon"


def parts_of(doc: Document, item: str) -> list[tuple[str, int]]:
    """The parts, (item, start), of the block that holds the item."""
    block = next(b for b in doc.blocks if any(p.item == item for p in b.parts))
    return [(p.item, p.start) for p in block.parts]


def test_an_icon_drawn_in_a_line_stands_just_after_that_line() -> None:
    """#58 (D-329, D-331, D-332), as biggs's ORCID icons: the icon is drawn in two pieces
    inside the box of the paragraph's second line; it is read just after that line, where
    its text ends, not after the paragraph's last line."""
    lines = running(count=4)
    box = lines[1].box
    assert box is not None
    ring = Drawing("ring", Box(300, box.y0 + 1, 308, box.y0 + 9))
    dot = Picture("dot", Box(302, box.y0 + 3, 306, box.y0 + 7))
    doc = build([*lines, ring, dot])
    text = "\n".join(li.text for li in lines)
    assert [b.text for b in doc.blocks] == [text]
    end = text.index(lines[1].text) + len(lines[1].text)
    assert parts_of(doc, "ring")[1:4] == [
        (lines[1].id, end - len(lines[1].text)),
        ("dot", end),
        ("ring", end),
    ] or parts_of(doc, "ring")[1:4] == [
        (lines[1].id, end - len(lines[1].text)),
        ("ring", end),
        ("dot", end),
    ]


def test_a_logo_on_every_page_inside_a_line_box_stays_a_running_head() -> None:
    """D-91 before D-329 (#164): a repeated logo is furniture even where its
    box lies inside a tall line's box; only groups that join a neighbour stand in a line."""
    pages = [
        [
            Picture(f"logo{n}", Box(480, 103, 520, 143)),
            line("A tall line of display text.", LEFT, 100, RIGHT, height=46),
            *running(top=160),
        ]
        for n in range(3)
    ]
    doc = build(*pages)
    logos = [b for b in doc.blocks if any(p.item.startswith("logo") for p in b.parts)]
    assert [(b.kind, b.role, [p.item for p in b.parts]) for b in logos] == [
        (BlockKind.FURNITURE, FurnitureRole.RUNNING_HEAD, [f"logo{n}"]) for n in range(3)
    ]


def test_a_mark_in_two_lines_of_one_size_stands_in_the_one_read_first() -> None:
    """D-329 (#164): two line boxes of the same size both hold the mark (two
    lines printed over each other); on a tie the mark stands in the line read first."""
    lines = running(count=3)
    first = line("over", 200, 142, 260)
    second = line("print", 200, 142, 260)
    after = running(top=160, count=2)
    bar = Drawing("bar", Box(210, 146, 250, 146.5))
    doc = build([*lines, first, second, *after, bar])
    parts = parts_of(doc, "bar")
    items = [item for item, _ in parts]
    host = min((first.id, second.id), key=items.index)  # the one read first
    assert items[items.index("bar") - 1] == host


def test_a_mark_only_partly_inside_a_line_joins_the_block_before_it() -> None:
    """D-329, D-330: wholly inside, without slack; a fraction bar 0.4 pt below a line's box
    touches it but stands in no line, so D-90 holds: the end of the block read before it."""
    lines = running(count=4)
    box = lines[1].box
    assert box is not None
    bar = Drawing("bar", Box(300, box.y1 - 0.4, 310, box.y1 + 0.4))
    doc = build([*lines, bar])
    assert parts_of(doc, "bar")[-1] == ("bar", len(doc.blocks[0].text))


def test_a_group_only_partly_inside_a_line_keeps_the_old_rule() -> None:
    """D-331: the group drawn close together counts as one; here its second piece reaches
    out of the line's box, so the whole group joins the block read before it."""
    lines = running(count=4)
    box = lines[1].box
    assert box is not None
    inside = Drawing("inside", Box(300, box.y0 + 1, 304, box.y0 + 5))
    out = Drawing("out", Box(305, box.y0 + 3, 309, box.y1 + 3))  # 1 pt away: one group
    doc = build([*lines, inside, out])
    end = len(doc.blocks[0].text)
    assert parts_of(doc, "inside")[-2:] in (
        [("inside", end), ("out", end)],
        [("out", end), ("inside", end)],
    )


def test_a_mark_in_two_lines_stands_in_the_smaller() -> None:
    """D-329: a tall line box (a stacked formula's row) holds a short line set inside it;
    the mark inside both stands in the smaller box."""
    lines = running(count=3)
    tall = line("Sum over k of x k", LEFT, 160, 300, height=30)
    small = line("k = 1", 120, 172, 160, size=7)
    after = running(top=200, count=2)
    bar = Drawing("bar", Box(125, 178, 155, 178.5))
    doc = build([*lines, tall, small, *after, bar])
    parts = parts_of(doc, "bar")
    at = [item for item, _ in parts].index("bar")
    assert parts[at - 1][0] == small.id


# Properties


@st.composite
def tables(draw: st.DrawFn) -> tuple[list, str, str]:
    """A page of running text and a table between rules with its caption above or below,
    and the table's text expected."""
    count, width = draw(st.integers(1, 6)), draw(st.integers(1, 4))
    words = st.sampled_from(["a", "B2", "0.5", "x y", "Model", "\N{EN DASH}"])
    rows = [[draw(words) for _ in range(width)] for _ in range(count)]
    above = draw(st.booleans())
    label = f"Table {draw(st.integers(1, 20))}"
    caption_y = 300 if above else 300 + 14 * count + 12
    top = 318 if above else 300
    lines_ = table(top, rows)
    caption = line(f"{label}: {draw(words)}.", LEFT, caption_y, 300)
    rules = [rule(LEFT, top - 3, RIGHT), rule(LEFT, top + 14 * count, RIGHT)]
    after = running(top=caption_y + 60 if not above else top + 14 * count + 40, count=3)
    read = "\n".join(" ".join(row) for row in rows)
    return [*running(), *lines_, caption, *rules, *after], label, read


@given(tables())
def test_any_table_between_rules_is_one_table_its_caption_names(
    found: tuple[list, str, str],
) -> None:
    items, label, read = found
    doc = build(items)
    assert [b.text for b in of(doc, BlockKind.TABLE)] == [read]
    assert named(doc, label).text == read


@st.composite
def marked_pages(draw: st.DrawFn) -> tuple[list, dict[str, str]]:
    """Two paragraphs and a note below a rule, with thin marks drawn wholly inside some
    lines' boxes (a fraction bar, an underbrace), and the line each mark stands in."""
    first = running(count=draw(st.integers(1, 5)))
    second = running(top=300, count=draw(st.integers(1, 5)))
    notes = [line(f"{k + 1} A note.", LEFT, 705 + 10 * k, LEFT + 150, size=8) for k in range(2)]
    texts = [*first, *second, *notes]
    marks, hosts = [], {}
    for k, host in enumerate(draw(st.lists(st.sampled_from(texts), max_size=4, unique=True))):
        box = host.box
        assert box is not None
        x0 = draw(st.floats(box.x0, box.x1 - 4))
        x1 = draw(st.floats(x0 + 1, min(x0 + 30, box.x1)))
        y0 = draw(st.floats(box.y0, box.y1 - 0.5))
        mark = Drawing(f"m{k}", Box(x0, y0, x1, y0 + 0.5))
        marks.append(mark)
        hosts[mark.id] = host.id
    return [*texts, Drawing("rule", Box(LEFT, 700, LEFT + 60, 700.5)), *marks], hosts


@given(marked_pages())
def test_a_mark_drawn_inside_a_line_stands_just_after_it(
    found: tuple[list, dict[str, str]],
) -> None:
    """#58 (D-329 to D-333): each mark is read in the block of the line it stands in, after
    that line and any other mark standing there, with no text between."""
    items, hosts = found
    doc = build(items)
    texts = {li.id: li.text for li in items if isinstance(li, TextLine)}
    for mark, host in hosts.items():
        parts = parts_of(doc, mark)
        at = [item for item, _ in parts].index(mark)
        before = [item for item, _ in parts[:at] if item not in hosts]
        assert before[-1] == host
        start = dict(parts)[host]
        assert parts[at][1] == start + len(texts[host])


# A mark drawn inside a line does not cut its paragraph (#163, D-438 to D-441)


def _broken_line(*marks: Drawing) -> tuple[list, TextLine, TextLine]:
    """Running text whose second printed line comes as two pieces, "… 1" and "2 …" (an
    inline fraction), with the marks drawn on that line."""
    lines = running(count=4)
    first = line("the share is 1", LEFT, 114, 200)
    second = line("2 of the whole and it goes on", 196, 115, RIGHT)
    return [lines[0], first, second, *marks, *lines[2:]], first, second


def test_a_fraction_bar_between_two_pieces_of_a_line_does_not_cut_the_paragraph() -> None:
    """As liu p2's "contribution is 1/2 of the total": the bar inside the first piece is
    read between the two; the paragraph runs on, and the bar stands just after its line
    (#58)."""
    bar = Drawing("bar", Box(185, 118, 193, 118.6))
    items, first, second = _broken_line(bar)
    doc = build(items)
    assert len(doc.blocks) == 1
    assert [p.item for p in doc.blocks[0].parts][1:4] == [first.id, "bar", second.id]


def test_a_bar_across_two_pieces_of_a_line_does_not_cut_the_paragraph() -> None:
    """liu p2's "1/ℏ ∂Emq/∂q": the bars lie inside the two pieces together, in neither
    alone (D-438)."""
    bar = Drawing("bar", Box(195, 118, 205, 118.6))
    items, _, _ = _broken_line(bar)
    doc = build(items)
    assert [b.kind for b in doc.blocks] == [BlockKind.PARAGRAPH]


def test_a_bar_across_two_pieces_stands_where_their_printed_line_ends() -> None:
    """#819: no piece holds the bar, the two pieces of its printed line together do. It is
    read at that line, right after its last piece where the line's text ends, as a mark
    inside one piece is (D-332), not at the paragraph's end (D-90)."""
    bar = Drawing("bar", Box(195, 118, 205, 118.6))
    items, first, second = _broken_line(bar)
    doc = build(items)
    (block,) = doc.blocks
    parts = [(p.item, p.start) for p in block.parts]
    end = block.text.index(second.text) + len(second.text)
    assert parts[1:5] == [
        (first.id, block.text.index(first.text)),
        (second.id, end - len(second.text)),
        ("bar", end),
        (items[4].id, end + 1),
    ]


def test_a_bar_between_two_printed_lines_stands_in_neither() -> None:
    """#819: a printed line is the pieces with no line break between them. A bar in the
    white under a line of two pieces lies inside the box of that line and the next one
    together, but in no printed line, so it joins the end of the block before it (D-90)."""
    bar = Drawing("bar", Box(195, 126, 205, 126.5))
    items, _, _ = _broken_line(bar)
    doc = build(items)
    assert parts_of(doc, "bar")[-1] == ("bar", len(doc.blocks[0].text))


def test_a_bar_a_printed_line_holds_is_read_before_a_rule_is_looked_for() -> None:
    """#852, #819: the printed line comes before `_ruled_line`. The two pieces of a tall
    printed line (y 114 to 128) together hold the bar. The short line "n" below it, a
    paragraph of its own read after the bar, is one the bar could stand under as a rule (its
    top inside the line's box, over all of its width, #181). The bar is read at the printed
    line, after its last piece (D-332), not at "n"."""
    lines = running(count=6)
    first = line("the share is 1", LEFT, 114, 200, height=14)
    last = line("2 of the whole and it goes on", 196, 114, RIGHT, height=14)
    small = line("n", 202, 126, 206)
    bar = Drawing("bar", Box(195, 127, 215, 127.6))
    doc = build([lines[0], first, last, small, bar, *lines[3:]])
    block = next(b for b in doc.blocks if any(p.item == "bar" for p in b.parts))
    assert block.text.endswith(last.text)
    assert [p.item for p in block.parts][-2:] == [last.id, "bar"]
    assert block.parts[-1].start == len(block.text)
    assert not any(p.item == "bar" for b in doc.blocks if b.text == "n" for p in b.parts)


def test_a_bar_two_printed_lines_hold_stands_at_the_smaller_one() -> None:
    """#852, #819: the printed lines of two pieces each, here the box of the second (y 126
    to 136) inside the box of the first (y 114 to 128, set tall), both hold the bar between
    them. It is read at the smaller, the second, after its last piece, as the smaller line
    holds a mark among lines (D-330)."""
    lines = running(count=6)
    a1 = line("the share is 1", LEFT, 114, 200, height=14)
    a2 = line("2 of the whole and it goes on", 196, 114, RIGHT, height=14)
    b1 = line("next row is 3", LEFT, 126, 200)
    b2 = line("4 and it goes on", 196, 126, RIGHT)
    bar = Drawing("bar", Box(195, 126.5, 205, 127))
    doc = build([lines[0], a1, a2, b1, b2, bar, *lines[3:]])
    (block,) = doc.blocks
    parts = [(p.item, p.start) for p in block.parts]
    end = block.text.index(b2.text) + len(b2.text)
    at = parts.index(("bar", end))
    assert parts[at - 1] == (b2.id, end - len(b2.text))
    assert parts[at + 1] == (lines[3].id, end + 1)


def test_a_graphic_reaching_out_of_the_line_keeps_todays_reading() -> None:
    """Out of scope (#163): a graphic between the pieces that reaches out of the line is
    read as before: it ends the row, and the loose line joins the block before it (D-90)."""
    tall = Drawing("tall", Box(185, 118, 193, 126))
    items, first, second = _broken_line(tall)
    doc = build(items)
    assert [b.kind for b in doc.blocks] == [BlockKind.PARAGRAPH]
    assert [p.item for p in doc.blocks[0].parts][1:3] == [first.id, second.id]
    assert doc.blocks[0].parts[-1].item == "tall"


def test_a_mark_in_a_line_is_no_float_before_a_line_that_opens_like_a_caption() -> None:
    """A line that goes on with a paragraph may start like a caption ("Table 2. Then");
    after a float it would start afresh, but a mark drawn in the line before is no float
    (D-439)."""
    lines = running(count=2)
    on = line("Table 2. Then the text goes on and on", LEFT, 128, RIGHT)
    rest = running(top=142, count=2)
    bar = Drawing("bar", Box(300, 121, 308, 121.6))  # inside the second line
    doc = build([*lines, bar, on, *rest])
    assert [b.kind for b in doc.blocks] == [BlockKind.PARAGRAPH]
    assert [p.item for p in doc.blocks[0].parts] == [lines[0].id, lines[1].id, "bar", on.id] + [
        li.id for li in rest
    ]


def test_a_picture_too_tall_for_a_mark_still_ends_the_row() -> None:
    """#204: in a line set at 30 pt, a picture 26 pt tall between the two
    pieces is no loose line or mark (D-438), so the row ends there as today."""
    lines = running(count=3)
    first = line("A Big", LEFT, 200, 160, size=30.0)
    second = line("Title", 200, 200, 300, size=30.0)
    picture = Picture("pic", Box(150, 202, 180, 228))
    doc = build([*lines, first, picture, second])
    titles = [b for b in doc.blocks if first.id in {p.item for p in b.parts}]
    assert titles[0].text == "A Big\nTitle"


def test_a_mark_in_a_pages_last_printed_line_stands_just_after_it() -> None:
    """#204: a fraction bar between the two pieces of the page's last
    printed line is read after the row once the reading ends."""
    lines = running(count=2)
    first = line("the share is 1", LEFT, 128, 200)
    second = line("2 of the whole.", 196, 129, RIGHT)
    bar = Drawing("bar", Box(185, 132, 193, 132.6))
    doc = build([*lines, first, second, bar])
    assert [b.kind for b in doc.blocks] == [BlockKind.PARAGRAPH]
    assert [p.item for p in doc.blocks[0].parts][-3:] == [first.id, "bar", second.id]


# Scatter plots of small markers (#59)


def markers(x0: float, y0: float, across: int, down: int, step: float, size: float = 2.0) -> list:
    """Small square markers on a grid, `step` apart from one marker's start to the next."""
    return [
        Drawing(f"m{next(_ids)}", Box(x, y, x + size, y + size))
        for k in range(across)
        for j in range(down)
        for x, y in [(x0 + k * step, y0 + j * step)]
    ]


def test_an_uncaptioned_scatter_plot_is_one_figure() -> None:
    """#59: dots are thin both ways, so they counted as lines and the plot joined the
    paragraph before it. Markers that touch, and markers spread up to `float_gap` (1 em)
    apart, 15 by 10 em in all: one FIGURE."""
    for step in (2.0, 12.0):  # touching; 10 points of white between markers
        text = running(count=4)
        dots = markers(LEFT, 180, 13 if step == 12.0 else 75, 9 if step == 12.0 else 50, step)
        doc = build([*text, *dots, *running(top=320, count=4)])
        (figure,) = of(doc, BlockKind.FIGURE)
        assert {p.item for p in figure.parts} == {d.id for d in dots}, step


def test_a_small_logo_of_dots_still_joins_the_block_before() -> None:
    """The JOSS first page: a logo of 9 small paths, 2 by 3.2 em, stays a mark (D-90): a
    plot is at least `plot_size` (4 em) both ways (D-840)."""
    text = running(count=4)
    logo = markers(LEFT, 162, 3, 3, 9.0, size=4.0)
    logo += [Drawing(f"m{next(_ids)}", Box(LEFT + 8, 172, LEFT + 12, 194))]
    doc = build([*text, *logo, *running(top=220, count=4)])
    assert of(doc, BlockKind.FIGURE) == []
    holder = [b for b in doc.blocks if {d.id for d in logo} <= {p.item for p in b.parts}]
    assert [b.kind for b in holder] == [BlockKind.PARAGRAPH]


@given(st.integers(1, 12), st.integers(1, 12), st.floats(2.0, 12.0))
def test_markers_are_a_plot_exactly_when_they_spread_a_plot_size(
    across: int, down: int, step: float
) -> None:
    """Markers on a grid, at most `float_gap` of white apart, are one FIGURE when there are at
    least 3 of them and they reach `plot_size` (4 em, 40 points here) both ways; else they
    join the paragraph before them, as a mark or lines do (D-90). Every marker is read in
    exactly one block either way."""
    dots = markers(LEFT, 180, across, down, step)
    doc = build([*running(count=4), *dots, *running(top=340, count=4)])
    width, height = (across - 1) * step + 2.0, (down - 1) * step + 2.0
    plot = across * down >= 3 and width >= 40.0 and height >= 40.0
    figures = of(doc, BlockKind.FIGURE)
    assert len(figures) == (1 if plot else 0)
    if plot:
        assert {p.item for p in figures[0].parts} == {d.id for d in dots}
    read = [p.item for b in doc.blocks for p in b.parts if p.item.startswith("m")]
    assert sorted(read) == sorted(d.id for d in dots)


# Text inside a figure no caption names (#55)


def test_an_uncaptioned_chart_takes_the_labels_inside_it() -> None:
    """#55: the tick and axis labels, set smaller than the body text inside the box the
    curve and axes span, are the figure's, read row by row, not running text."""
    curve = Drawing("curve", Box(120, 300, 400, 380))
    x_axis = Drawing("x-axis", Box(100, 380, 400, 380.5))
    y_axis = Drawing("y-axis", Box(119.5, 290, 120, 380.5))
    labels = [
        line("10", 102, 300, 112, size=8),
        line("0", 104, 372, 112, size=8),
        line("time", 240, 372, 262, size=8),
    ]
    doc = build([*running(count=4), *labels, curve, x_axis, y_axis, *running(top=420, count=4)])
    (figure,) = of(doc, BlockKind.FIGURE)
    assert {p.item for p in figure.parts} == {"curve", "x-axis", "y-axis", *(t.id for t in labels)}
    assert figure.text == "10\n0 time"
    paragraphs = " ".join(b.text for b in of(doc, BlockKind.PARAGRAPH))
    assert "time" not in paragraphs


def sans(text: str, x0: float, y0: float, x1: float, size: float = 11.0, y1: float = 0) -> TextLine:
    """A line in Helvetica, as R sets a plot's text."""
    found = line(text, x0, y0, x1, size=size, height=(y1 - y0) if y1 else 0)
    return TextLine(found.id, (TextRun(text, "Helvetica", size),), found.box)


def r_histogram() -> tuple[list, list[TextLine]]:
    """A histogram as R draws it after `hist(x)`, with no caption (regMMD, #1941): its bars,
    its axes with their ticks as lines apart from the bars, and its text in Helvetica, set
    larger than the body text, all outside the bars' box: the title above, the tick labels
    beside the ticks, the axes' titles further out."""
    bars = [
        Drawing(f"bar{k}", Box(150 + 50 * k, 300 + 15 * k, 200 + 50 * k, 380)) for k in range(5)
    ]
    y_axis = [Drawing("y-axis", Box(138, 310, 139.5, 380))]
    y_axis += [
        Drawing(f"y-tick{k}", Box(131, 310 + 35 * k, 139.5, 311.5 + 35 * k)) for k in range(3)
    ]
    x_axis = [Drawing("x-axis", Box(150, 383, 400, 384.5))]
    x_axis += [
        Drawing(f"x-tick{k}", Box(150 + 125 * k, 383, 151.5 + 125 * k, 391)) for k in range(3)
    ]
    text = [
        sans("Histogram of x", 225, 268, 325, size=14),
        sans("20", 112, 305, 124),
        sans("10", 112, 340, 124),
        sans("0", 116, 375, 124),
        sans("Frequency", 84, 315, 96, y1=375),
        sans("0", 146, 397, 154),
        sans("2", 271, 397, 279),
        sans("4", 396, 397, 404),
        sans("x", 272, 428, 278),
    ]
    return [*bars, *y_axis, *x_axis], text


def test_an_uncaptioned_plot_takes_its_title_ticks_and_axis_titles() -> None:
    """#1941: a plot's own text, in a font no running text away from a figure uses, standing
    beside the plot and its axes (its title above, its tick labels and axis titles to the left
    and below) goes into its FIGURE block: the notice is read once and no label is read. The
    paragraphs above and below are read as they were."""
    graphics, text = r_histogram()
    before, after = running(count=4), running(top=470, count=4)
    doc = build([*before, *text, *graphics, *after])
    (figure,) = of(doc, BlockKind.FIGURE)
    assert {t.id for t in text} <= {p.item for p in figure.parts}
    paragraphs = of(doc, BlockKind.PARAGRAPH)
    assert [b.text for b in paragraphs] == [joined_text(before), joined_text(after)]
    assert [b.kind for b in doc.blocks] == [
        BlockKind.PARAGRAPH,
        BlockKind.FIGURE,
        BlockKind.PARAGRAPH,
    ]


def test_a_plot_takes_no_line_in_a_font_the_running_text_uses() -> None:
    """The body text's font is no plot's own: a short line of running text right under the
    plot, within reach of it and within its width, stays running text; and a plot set in the
    font the document's headings use away from any figure keeps its text as running text, as
    before #1941 (a heading may stand beside a figure)."""
    graphics, text = r_histogram()
    under = short(line("A short line under the plot.", 150, 412, 400))
    doc = build([*running(count=4), *graphics, *[t for t in text if t.text != "x"], under])
    assert under.id not in {p.item for b in of(doc, BlockKind.FIGURE) for p in b.parts}
    assert any(b.text == under.text for b in of(doc, BlockKind.PARAGRAPH))

    heading = sans("A heading in Helvetica", LEFT, 700, LEFT + 150, size=14)
    doc = build([*running(count=4), *text, *graphics, heading])
    read = {p.item for b in of(doc, BlockKind.FIGURE) for p in b.parts}
    assert not read & {t.id for t in text}


def plot_pages() -> Content:
    """Page 1 of running text ending a sentence; page 2 the R histogram at its top without
    its title, framed by the box R draws round `plot(...)`, as regMMD's page 12 has its
    trajectory plot (#1941), the running text going on under it."""
    graphics, text = r_histogram()
    frame = Drawing("frame", Box(138, 220, 405, 384.5))
    up = [shifted(item, -200) for item in [frame, *graphics, *text[1:]]]
    pages = [running(top=100, count=40), [*up, *running(top=280, count=4)]]
    return Content(
        Source("test.pdf", SourceFormat.PDF),
        tuple(
            Page(
                n,
                tuple(i for i in items if isinstance(i, TextLine)),
                (),
                tuple(i for i in items if isinstance(i, Drawing)),
                width=600,
                height=800,
            )
            for n, items in enumerate(pages, start=1)
        ),
        Metadata(),
    )


def test_a_plot_at_a_page_top_takes_its_own_text() -> None:
    """#1941, regMMD's page 12: a plot opening its column, its tick labels and axis title
    left of it, not on it. The column-top rule leaves them out of the paragraph before the
    page break as it does a figure's labels on it (#932), and the plot's block takes them."""
    content = plot_pages()
    doc = build_document(content)
    (figure,) = of(doc, BlockKind.FIGURE)
    plot_text = {li.id for li in content.pages[1].lines if li.runs[0].font == "Helvetica"}
    assert len(plot_text) == 8
    assert plot_text <= {p.item for p in figure.parts}
    assert [b.kind for b in doc.blocks] == [
        BlockKind.PARAGRAPH,
        BlockKind.FIGURE,
        BlockKind.PARAGRAPH,
    ]


def test_a_title_on_a_banner_s_background_stays_text() -> None:
    """regMMD's page 1: the title in a font of its own beside the journal's logo, both on a
    banner drawn as one background. A graphic that holds every line of the figure's own
    text is a background, and that text is read (D-840), as the #55 rule has it."""
    banner = Drawing("banner", Box(0, 0, 600, 200))
    logo = [Drawing(f"logo{k}", Box(30 + 20 * k, 40, 45 + 20 * k, 100)) for k in range(3)]
    title = [sans(f"Title line {k}", 130, 30 + 28 * k, 540, size=24) for k in range(3)]
    doc = build([banner, *logo, *title, *running(top=240, count=10)])
    read = {p.item for b in of(doc, BlockKind.FIGURE) for p in b.parts}
    assert not read & {li.id for li in title}
    assert next(b.text for b in of(doc, BlockKind.PARAGRAPH)) == joined_text(title)


def computo_logo(x0: float, y0: float) -> list[Drawing]:
    """The Computo logo as regMMD's page 1 draws it (#1962): a mark of five paths, 63 by
    62 points, and under it the word "COMPUTO" as seven letter shapes, no text."""
    mark = [
        Drawing("mark0", Box(x0, y0, x0 + 9, y0 + 62)),
        Drawing("mark1", Box(x0 + 18, y0 + 27, x0 + 27, y0 + 54)),
        Drawing("mark2", Box(x0 + 27, y0, x0 + 63, y0 + 27)),
        Drawing("mark3", Box(x0 + 27, y0 + 36, x0 + 63, y0 + 62)),
        Drawing("mark4", Box(x0 + 54, y0 + 36, x0 + 63, y0 + 45)),
    ]
    word = [
        Drawing(f"letter{k}", Box(x0 + 9 + 6.5 * k, y0 + 71, x0 + 13 + 6.5 * k, y0 + 79))
        for k in range(7)
    ]
    return mark + word


def test_a_banner_with_a_logo_drawn_on_it_is_no_figure() -> None:
    """#1962, regMMD's page 1: a filled background as wide as the page (the journal's
    banner) with a logo drawn on it in paths, with no text of its own and no caption, is no
    FIGURE: a logo is no figure (the truth README), so the script does not open with a
    skipped figure. Its graphics are read, silent, with the title on the banner."""
    banner = Drawing("banner", Box(0, 0, 600, 208))
    logo = computo_logo(26, 28)
    title = [sans(f"Title line {k}", 200, 40 + 28 * k, 560, size=24) for k in range(3)]
    doc = build([banner, *logo, *title, *running(top=240, count=10)])
    assert of(doc, BlockKind.FIGURE) == []
    graphics = {banner.id} | {d.id for d in logo}
    holder = [b for b in doc.blocks if graphics & {p.item for p in b.parts}]
    assert [(b.kind, b.text) for b in holder] == [(BlockKind.PARAGRAPH, joined_text(title))]
    assert graphics <= {p.item for p in holder[0].parts}


def test_a_plot_on_a_page_wide_band_is_still_a_figure() -> None:
    """The banner rule (#1962) is kept narrow: a plot with its own text (#1941) drawn on a
    page-wide band is a figure, and so is a plot of paths standing in the text below a
    banner with a logo."""
    graphics, text = r_histogram()
    band = Drawing("band", Box(0, 250, 600, 450))
    doc = build([*running(count=4), band, *graphics, *text, *running(top=470, count=4)])
    (figure,) = of(doc, BlockKind.FIGURE)
    assert {g.id for g in graphics} <= {p.item for p in figure.parts}

    banner = Drawing("banner", Box(0, 0, 600, 208))
    plot = [
        Drawing(f"path{k}", Box(150 + 50 * k, 400 + 15 * k, 200 + 50 * k, 480)) for k in range(5)
    ]
    doc = build([banner, *computo_logo(26, 28), *running(top=240, count=10), *plot])
    (figure,) = of(doc, BlockKind.FIGURE)
    assert [p.item for p in figure.parts] == [d.id for d in plot]


def header_strip() -> tuple[list[Drawing], TextLine]:
    """eLife's page 1 header strip (#2102): its logo, a ring and 16 small paths 34 points
    tall, at the left, the word "eLife" beside it as four letter shapes, and the open-access
    and licence marks between two thin rules beside the strip's own words, "FEATURE
    ARTICLE", set small; no text of their own."""
    logo = [Drawing("ring", Box(37, 36, 72, 70))]
    corners = [(40 + 7 * (k % 4), 40 + 7 * (k // 4)) for k in range(16)]
    logo += [Drawing(f"dot{k}", Box(x, y, x + 5, y + 5)) for k, (x, y) in enumerate(corners)]
    word = [Drawing(f"letter{k}", Box(91 + 12 * k, 41, 101 + 12 * k, 62)) for k in range(4)]
    marks = [
        Drawing("rule0", Box(471, 37, 471.5, 69)),
        Drawing("open", Box(495, 34, 512, 62)),
        Drawing("rule1", Box(534, 37, 534.5, 69)),
        Drawing("cc", Box(556, 43, 575, 62)),
    ]
    strip = line("FEATURE ARTICLE", 383, 48, 452, size=8)
    return logo + word + marks, strip


def test_a_logo_and_marks_in_a_page_s_header_strip_are_no_figure() -> None:
    """#2102, eLife's page 1: a logo of small paths, the journal's name in letter shapes and
    the open-access and licence marks, drawn in the strip above the title beside the strip's
    own words, with no caption and no text of their own, are no FIGURE: logos and icons are
    not figures (the truth README). They are read, silent, in the blocks beside them."""
    graphics, strip = header_strip()
    title = line("The power of theory in the life sciences", 168, 104, 526, size=28)
    text = running(top=180, count=10)
    doc = build([*graphics, strip, title, *text])
    assert of(doc, BlockKind.FIGURE) == []
    assert {g.id for g in graphics} <= {p.item for b in doc.blocks for p in b.parts}
    assert joined_text(text) in {b.text for b in doc.blocks}


def test_a_drawing_at_a_page_s_top_stays_a_figure_if_tall_or_labelled() -> None:
    """The header strip rule (#2102) is kept narrow: a drawing with no caption above the
    page's text that is taller than `header_height` is a figure (a plot, a picture), and so
    is one in the strip that takes the small labels inside it (#55)."""
    tall = [Drawing(f"bar{k}", Box(100 + 45 * k, 40 + 20 * k, 140 + 45 * k, 160)) for k in range(5)]
    doc = build([*tall, *running(top=180, count=10)])
    (figure,) = of(doc, BlockKind.FIGURE)
    assert [p.item for p in figure.parts] == [d.id for d in tall]

    chart = [Drawing(f"bar{k}", Box(100 + 30 * k, 40 + 5 * k, 120 + 30 * k, 80)) for k in range(4)]
    labels = [line(f"{k}", 121 + 30 * k, 60, 128 + 30 * k, size=6) for k in range(3)]
    doc = build([*chart, *labels, *running(top=120, count=10)])
    (figure,) = of(doc, BlockKind.FIGURE)
    assert {li.id for li in labels} <= {p.item for p in figure.parts}


def test_a_small_picture_the_text_wraps_beside_at_a_page_s_top_stays_a_figure() -> None:
    """The header strip's words (#2102) are words read on their own: a picture at a page's
    top as short as a logo, with the running text wrapping beside it and going on below it,
    reaches into the text and stays a figure."""
    picture = Picture("pic", Box(LEFT, 100, LEFT + 40, 135))
    beside = [line(f"Wrapped text, line {k}.", LEFT + 50, 100 + 14 * k, RIGHT) for k in range(3)]
    doc = build([picture, *beside, *running(top=142, count=8)])
    (figure,) = of(doc, BlockKind.FIGURE)
    assert [p.item for p in figure.parts] == ["pic"]


def test_text_on_a_background_stays_running_text() -> None:
    """A background box (one drawing) around a paragraph keeps the paragraph, whether its
    text is set at the body size or smaller (an aside): one drawing holding all the text is
    a background, not a chart (D-840)."""
    for size in (10.0, 8.0):
        aside = [line(f"Aside text, line {k}.", 90, 300 + 12 * k, 500, size=size) for k in range(4)]
        background = Drawing("background", Box(80, 290, 510, 350))
        doc = build([*running(count=4), *aside, background, *running(top=380, count=4)])
        read = [p.item for b in of(doc, BlockKind.FIGURE) for p in b.parts]
        assert not set(read) & {li.id for li in aside}, size


def test_one_graphic_holds_the_rows_only_if_it_holds_every_one() -> None:
    """The D-840 condition, asked by the column-top rule and by the graphics pass's own
    label rule (#1598): one of the graphics holds every row. Two graphics that hold the rows
    only between them hold none of them as a background does."""
    rows = [Box(100, 100, 200, 110), Box(100, 114, 200, 124)]
    every = Box(90, 90, 210, 130)
    upper, lower = Box(90, 90, 210, 112), Box(90, 112, 210, 130)

    assert held_by_one([every], rows)
    assert held_by_one([upper, every], rows)
    assert not held_by_one([upper], rows)  # it holds some of them
    assert not held_by_one([upper, lower], rows)  # they share them
    assert held_by_one([upper], [])  # as both copies had it: no row for one to miss


# A rule-less table on a two-column page (#56)

LEFT_END, RIGHT_START = MIDDLE - 8, MIDDLE + 8  # the two columns of `test_layout`


def _two_column_page(cells: list[TextLine], caption: TextLine, *aside: TextLine) -> list:
    """Running text in both columns with white above and below a table at y 260 to 288,
    and a small aside at the table's second row."""
    left = [line(f"Left text, line {k}.", LEFT, 100 + 14 * k, LEFT_END) for k in range(8)]
    left += [line(f"Left text, line {k}.", LEFT, 350 + 14 * k, LEFT_END) for k in range(6)]
    right = [line(f"Right text, line {k}.", RIGHT_START, 100 + 14 * k, RIGHT) for k in range(8)]
    right += [line(f"Right text, line {k}.", RIGHT_START, 350 + 14 * k, RIGHT) for k in range(6)]
    return [*left, *right, *cells, caption, *aside]


def small_cells(top: float, rows: list[list[str]], x0: float, step: float) -> list[TextLine]:
    return [
        line(cell, x0 + step * c, top + 14 * r, x0 + step * c + 40, size=8)
        for r, row in enumerate(rows)
        for c, cell in enumerate(row)
    ]


def test_a_rule_less_table_does_not_take_a_small_line_from_the_other_column() -> None:
    """#56: a cell brings the small lines on its row, but not one in the other column."""
    cells = small_cells(260, ROWS, LEFT, 60)
    caption = line("Table 1: Scores.", LEFT, 302, LEFT + 80)
    aside = line("an aside in small type", RIGHT_START, 274, RIGHT_START + 90, size=8)
    doc = build(_two_column_page(cells, caption, aside))
    table = named(doc, "Table 1")
    assert table.text == READ
    assert aside.id not in {p.item for p in table.parts}


def test_a_rule_less_table_across_both_columns_keeps_its_cells() -> None:
    """Under a caption across both columns, the cells on the other side are the table's."""
    cells = small_cells(260, ROWS, LEFT, 180)
    caption = line("Table 1: Scores across the page.", LEFT, 302, RIGHT)
    doc = build(_two_column_page(cells, caption))
    assert named(doc, "Table 1").text == READ
