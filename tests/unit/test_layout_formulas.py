"""Layout on made-up pages: display formulas as placeholders with their printed numbers
(Issue #21 step 3, PR D2, D-93; #34).

One column between x 70 and x 526 as in `test_layout`, body text in 10 point. Running text
fills the column; a display formula stands indented, set in a math font, its number at the
column's right edge.
"""

import itertools

import pytest
from hypothesis import given
from hypothesis import strategies as st
from test_layout import GUTTER, LEFT, MIDDLE, RIGHT, line, short
from test_layout_graphics import build, listing, of, running

from sci2audio.core import BlockKind, Box, Document, Drawing, Picture, TextLine, TextRun
from sci2audio.layout import LayoutSettings
from sci2audio.layout.build import columns_per_page
from sci2audio.layout.maths import is_math_font, math_letters, prose

_ids = itertools.count()


def math(text: str, x0: float, y0: float, x1: float, size: float = 10.0) -> TextLine:
    """A piece of a formula, set in a math font."""
    return TextLine(f"m{next(_ids)}", (TextRun(text, "CMMI10", size),), Box(x0, y0, x1, y0 + size))


def number(text: str, y0: float, right: float = RIGHT) -> TextLine:
    """An equation number at the column's right edge."""
    return line(text, right - 6 * len(text), y0, right)


def paragraph(top: float, count: int) -> list[TextLine]:
    """Running text whose last line ends short."""
    lines = running(top, count)
    return [*lines[:-1], short(lines[-1])]


def formulas(doc: Document) -> list[tuple[str, str]]:
    return [(b.label, b.text) for b in of(doc, BlockKind.FORMULA)]


def paragraph_texts(doc: Document) -> list[str]:
    return [b.text for b in of(doc, BlockKind.PARAGRAPH)]


def joined(lines: list[TextLine]) -> str:
    return "\n".join(li.text for li in lines)


# Numbered formulas


def test_a_formula_with_its_number_apart_is_one_formula_block() -> None:
    before, after = paragraph(100, 4), paragraph(200, 3)
    doc = build([*before, math("x = y + z", 250, 160, 330), number("(1)", 160), *after])
    assert formulas(doc) == [("1", "x = y + z (1)")]
    assert paragraph_texts(doc) == [joined(before), joined(after)]


def test_a_number_without_a_position_is_no_formula_and_stays_a_paragraph() -> None:
    """Formula detection measures only lines with a box (#1100); a line the file gives no
    position follows the page's text as a paragraph, even one that prints a number."""
    before, after = paragraph(100, 4), paragraph(200, 3)
    loose = TextLine("nobox", (TextRun("(2)", "CMMI10", 10.0),))
    doc = build([*before, math("x = y + z", 250, 160, 330), number("(1)", 160), loose, *after])
    assert formulas(doc) == [("1", "x = y + z (1)")]
    assert paragraph_texts(doc) == [joined(before), joined(after), "(2)"]


def test_a_number_at_the_end_of_an_indented_line_labels_it() -> None:
    """Extraction may keep the number in the formula's line."""
    doc = build([*paragraph(100, 4), math("a = b + c (2)", 200, 160, RIGHT), *paragraph(200, 3)])
    assert formulas(doc) == [("2", "a = b + c (2)")]


def test_a_formula_number_keeps_its_printed_form() -> None:
    doc = build([*paragraph(100, 4), math("a = b", 250, 160, 300), number("(16a)", 160)])
    assert formulas(doc) == [("16a", "a = b (16a)")]


def test_a_sum_with_its_limits_is_one_formula() -> None:
    """The limits above and below a sum, set smaller, are rows of the formula."""
    top = math("n", 262, 152, 268, size=7)
    main = math("S = Σ f(x)", 240, 160, 320)
    bottom = math("x∈X", 258, 171, 274, size=7)
    doc = build([*paragraph(100, 4), top, main, bottom, number("(3)", 160), *paragraph(200, 3)])
    assert formulas(doc) == [("3", "n\nS = Σ f(x) (3)\nx∈X")]


def test_two_rows_under_one_number_are_one_formula() -> None:
    rows = [math("a = b + c", 240, 160, 330), math("+ d + e", 250, 176, 320)]
    doc = build([*paragraph(100, 4), *rows, number("(4)", 168), *paragraph(210, 3)])
    assert formulas(doc) == [("4", "a = b + c\n(4)\n+ d + e")]


def test_aligned_rows_with_a_number_each_are_one_formula_each() -> None:
    """Eq. (16a) to (16f) in nowak: one block per printed number."""
    items = []
    for k, label in enumerate(["(5)", "(6)", "(7)"]):
        items += [math(f"x{k} = y{k}", 240, 160 + 16 * k, 320), number(label, 160 + 16 * k)]
    doc = build([*paragraph(100, 4), *items, *paragraph(230, 3)])
    assert formulas(doc) == [("5", "x0 = y0 (5)"), ("6", "x1 = y1 (6)"), ("7", "x2 = y2 (7)")]


def test_a_paragraph_holding_a_formula_is_cut_at_it() -> None:
    """The formula stands where it is printed: text before it, the formula, text after it,
    each line's text as found (D-93)."""
    before = [line(f"Running text, line {k}.", LEFT, 100 + 14 * k, RIGHT) for k in range(3)]
    formula = math("p(x) = q(x)", 250, 142, 330)
    after = [line(f"where text goes on, line {k}.", LEFT, 156 + 14 * k, RIGHT) for k in range(3)]
    doc = build([*before, formula, number("(8)", 142), *after])
    assert [b.kind for b in doc.blocks] == [
        BlockKind.PARAGRAPH,
        BlockKind.FORMULA,
        BlockKind.PARAGRAPH,
    ]
    assert [b.text for b in doc.blocks] == [joined(before), "p(x) = q(x) (8)", joined(after)]


def test_what_waited_for_a_paragraph_cut_at_a_formula_follows_its_own_page() -> None:
    """A figure at page 1's foot waits for the paragraph that runs on to page 2; the
    formula at page 1's foot cuts it again. The figure follows the formula, the end of
    page 1, not the text on page 2 (D-434, #196)."""
    before = [line(f"Running text, line {k}.", LEFT, 100 + 14 * k, RIGHT) for k in range(3)]
    formula = math("p(x) = q(x)", 250, 142, 330)
    figure = Picture("fig", Box(150, 300, 450, 400))
    after = [line(f"where text goes on, line {k}.", LEFT, 100 + 14 * k, RIGHT) for k in range(3)]
    doc = build([*before, formula, number("(8)", 142), figure], after)
    assert [(b.kind, b.text) for b in doc.blocks] == [
        (BlockKind.PARAGRAPH, joined(before)),
        (BlockKind.FORMULA, "p(x) = q(x) (8)"),
        (BlockKind.FIGURE, ""),
        (BlockKind.PARAGRAPH, joined(after)),
    ]
    assert doc.blocks[2].parts[0].item == "fig"


def test_two_figures_waiting_for_a_cut_paragraph_follow_their_page_in_order() -> None:
    """#200: two figures at page 1's foot wait for a paragraph that runs on
    to page 2; after the formula cut they follow the formula, in their own order, and page
    2 reads as before, its second formula included (D-434)."""
    before = [line(f"Running text, line {k}.", LEFT, 100 + 14 * k, RIGHT) for k in range(3)]
    figures = [Picture("fig1", Box(150, 300, 450, 400)), Picture("fig2", Box(150, 450, 450, 550))]
    first = [*before, math("p(x) = q(x)", 250, 142, 330), number("(8)", 142), *figures]
    on = [line(f"where text goes on, line {k}.", LEFT, 100 + 14 * k, RIGHT) for k in range(3)]
    more = [line(f"and then more text, line {k}.", LEFT, 170 + 14 * k, RIGHT) for k in range(3)]
    second = [*on, math("r(x) = s(x)", 250, 142, 330), number("(9)", 142), *more]
    doc = build(first, second)
    assert [(b.kind, b.text, b.parts[0].item) for b in doc.blocks][1:4] == [
        (BlockKind.FORMULA, "p(x) = q(x) (8)", first[3].id),
        (BlockKind.FIGURE, "", "fig1"),
        (BlockKind.FIGURE, "", "fig2"),
    ]
    assert [(b.kind, b.text) for b in doc.blocks][4:] == [
        (BlockKind.PARAGRAPH, joined(on)),
        (BlockKind.FORMULA, "r(x) = s(x) (9)"),
        (BlockKind.PARAGRAPH, joined(more)),
    ]


def test_a_fraction_bar_is_part_of_its_formula() -> None:
    bar = Drawing("bar", Box(250, 165, 290, 165.5))
    rows = [math("a", 266, 154, 274), math("b", 266, 167, 274), math("= c", 295, 160, 315)]
    doc = build([*paragraph(100, 3), *rows, bar, number("(9)", 160), *paragraph(200, 3)])
    found = of(doc, BlockKind.FORMULA)
    assert len(found) == 1
    assert "bar" in [part.item for part in found[0].parts]
    assert found[0].label == "9"


def test_a_picture_with_an_equation_number_is_that_formula() -> None:
    """arsiwalla's Eq. (4) is a drawn diagram: the formula holds it (D-93)."""
    picture = Picture("diagram", Box(200, 150, 380, 210))
    doc = build([*paragraph(100, 3), picture, number("(4)", 175), *paragraph(230, 3)])
    assert of(doc, BlockKind.FIGURE) == []
    found = of(doc, BlockKind.FORMULA)
    assert [b.label for b in found] == ["4"]
    assert "diagram" in [part.item for part in found[0].parts]


def test_a_row_piece_reaching_the_edge_is_part_of_its_formula() -> None:
    """nowak (14): the second row's last piece ends near the column's edge, but it starts a
    formula's indent in, so it is no running text (#61)."""
    rows = [math("P = I + P + P", 110, 160, 300), math("= I + P", 110, 176, 170)]
    edge = math("P n = (I - P) -1", 175, 176, RIGHT - 4)
    doc = build([*paragraph(100, 4), *rows, edge, number("(14)", 160), *paragraph(210, 3)])
    assert formulas(doc) == [("14", "P = I + P + P (14)\n= I + P P n = (I - P) -1")]


def test_inline_maths_on_a_row_of_running_text_stays_in_its_paragraph() -> None:
    """A piece of maths on the same row as running text, just below a formula, is no row
    of the formula (liu p3, the extrinsic OHE as a sum)."""
    above = paragraph(100, 4)
    formula = [math("a = b", 250, 157, 300), number("(7)", 157)]
    below = [line("The total is", LEFT, 173, 160), math("s = s sd + s sk", 165, 173, 260)]
    below += [line("as plotted.", 265, 173, RIGHT), line("And the text goes on.", LEFT, 187, 200)]
    doc = build([*above, *formula, *below])
    assert formulas(doc) == [("7", "a = b (7)")]
    assert paragraph_texts(doc)[-1] == (
        "The total is s = s sd + s sk as plotted.\nAnd the text goes on."
    )


def test_a_diagram_its_arrows_join_is_one_formula() -> None:
    """arsiwalla Eq. (2): the arrows reach from the numbered row to the rows above and
    below, and bring them into the formula (#61)."""
    top = [math("A", 285, 140, 295), math("X", 200, 152, 215), math("Y", 370, 152, 385)]
    middle = [math("R", 180, 190, 192), math("S", 390, 190, 402), number("(2)", 190)]
    bottom = [math("U", 200, 228, 215), math("V", 370, 228, 385), math("B", 285, 240, 295)]
    arrows = [
        Drawing("across", Box(220, 157, 365, 158)),
        Drawing("left", Box(207, 164, 208, 226)),
        Drawing("right", Box(377, 164, 378, 226)),
        Drawing("under", Box(220, 233, 365, 234)),
    ]
    page = [*paragraph(100, 2), *top, *middle, *bottom, *arrows, *paragraph(270, 3)]
    doc = build(page)
    assert formulas(doc) == [("2", "A\nX Y\nR S (2)\nU V\nB")]
    found = of(doc, BlockKind.FORMULA)[0]
    assert {"across", "left", "right", "under"} <= {part.item for part in found.parts}


def test_a_frame_does_not_bring_a_quotation_into_a_formula() -> None:
    """A framed box (a definition, a prompt) holding a formula and a centred quotation: the
    frame's rules are no connectors, and plain text never joins a formula by growth, so the
    quotation is still read (#61)."""
    running_text = [
        line(f"Running text, line {k}.", LEFT, y, RIGHT) for k, y in enumerate([180, 194, 208])
    ]
    quote = [
        line("To be, or not to be,", 220, 230, 330),
        line("that is the question.", 225, 244, 325),
    ]
    more = [
        line(f"More running text, line {k}.", LEFT, y, RIGHT) for k, y in enumerate([262, 276, 290])
    ]
    frame = [
        Drawing("top", Box(LEFT - 4, 150, RIGHT + 4, 150.5)),
        Drawing("bottom", Box(LEFT - 4, 310, RIGHT + 4, 310.5)),
        Drawing("left", Box(LEFT - 4, 150, LEFT - 3.5, 310.5)),
        Drawing("right", Box(RIGHT + 3.5, 150, RIGHT + 4, 310.5)),
    ]
    page = [*paragraph(100, 3), math("a = b + c", 250, 160, 330), number("(1)", 160)]
    doc = build([*page, *running_text, *quote, *more, *paragraph(340, 3), *frame])
    assert formulas(doc) == [("1", "a = b + c (1)")]
    texts = "\n".join(paragraph_texts(doc))
    assert "To be, or not to be," in texts
    assert "that is the question." in texts


def test_a_caption_after_a_formula_at_a_page_top_is_no_part_of_the_paragraph() -> None:
    """nowak p5: the paragraph runs on past the formula at the page's top; the algorithm
    under the formula, caption and lines, comes out on its own, and the paragraph goes on
    in the other column (paragraphs.py, #61)."""
    left_x1, right_x0 = MIDDLE - GUTTER / 2, MIDDLE + GUTTER / 2
    page1 = [line(f"Left column, line {k}.", LEFT, 100 + 14 * k, left_x1) for k in range(30)]
    page1 += [line(f"Right column, line {k}.", right_x0, 100 + 14 * k, RIGHT) for k in range(29)]
    page1 += [line("and the sentence goes on", right_x0, 100 + 14 * 29, RIGHT)]
    pieces = [math("π(i, X, k) = Σ", 130, 90, 290), math("ξ(Y, Z | X) · β(i, Y, j)", 296, 90, 420)]
    code = ["def Fast(w):", "π ← 0", "return π"]
    page2 = [*pieces, number("(16a)", 90), *listing(LEFT, 120, "Algorithm 3", "Fast", code)]
    page2 += [line(f"onto the next page {k}.", right_x0, 120 + 14 * k, RIGHT) for k in range(20)]
    doc = build(page1, page2)
    texts = [b.text for b in doc.blocks]
    running_on = next(b for b in doc.blocks if "and the sentence goes on" in b.text)
    assert "onto the next page 0." in running_on.text
    assert "Algorithm 3" not in running_on.text
    assert "π ← 0" not in running_on.text
    caption = next(b for b in doc.blocks if b.text.startswith("Algorithm 3"))
    assert caption.kind is BlockKind.CAPTION
    assert texts.index(running_on.text) < texts.index(caption.text)


# Not formulas


def test_running_text_ending_with_a_number_in_brackets_is_no_formula() -> None:
    lines = [
        *running(100, 3),
        line("so the result follows from (3)", LEFT, 142, RIGHT),
        *running(156, 2),
    ]
    doc = build(lines)
    assert formulas(doc) == []


def test_numbered_examples_at_the_left_edge_are_no_formulas() -> None:
    """hardt's language examples (1) to (4) stand at the left, the example after them."""
    items = []
    for k in range(3):
        items += [
            line(f"({k + 1})", LEFT, 160 + 16 * k, LEFT + 12),
            line(f"John left {k}.", LEFT + 30, 160 + 16 * k, 250),
        ]
    doc = build([*paragraph(100, 4), *items, *paragraph(230, 3)])
    assert formulas(doc) == []


def test_a_centred_math_line_without_a_number_is_an_unnumbered_formula() -> None:
    doc = build([*paragraph(100, 4), math("O → S → I", 250, 160, 330), *paragraph(200, 3)])
    assert formulas(doc) == [("", "O → S → I")]


def test_a_centred_line_of_words_is_no_formula() -> None:
    doc = build(
        [*paragraph(100, 4), line("To be or not to be.", 220, 160, 360), *paragraph(200, 3)]
    )
    assert formulas(doc) == []


# A display set in words (#1697)


def worded_display(x0: float = 180.0) -> list[TextLine]:
    """Jones p4: three aligned rows set in the text's font, but for their signs, the whole
    centred in the column (70 to 526, middle 298) when `x0` is 180, with white above and
    below it between paragraphs at 100 and 230 (TeX's skips around a display)."""
    return [
        line("plateau = m", x0 + 10, 170, x0 + 70),
        line("boardsize · boardsize + c", x0 + 72, 171, x0 + 200),
        line("incline = m boardsize · boardsize + m flops · log flop + c", x0, 186, x0 + 236),
        line("elo = incline.clamp(plateau, 0)", x0 + 25, 202, x0 + 150),
    ]


def test_centred_rows_of_words_and_relations_are_one_unnumbered_formula_each() -> None:
    """Each row relates a term to what follows its sign: the text calls them the first,
    second and third equation, so each is one formula (#1697)."""
    before, after = paragraph(100, 4), paragraph(230, 3)
    doc = build([*before, *worded_display(), *after])
    assert formulas(doc) == [
        ("", "plateau = m boardsize · boardsize + c"),
        ("", "incline = m boardsize · boardsize + m flops · log flop + c"),
        ("", "elo = incline.clamp(plateau, 0)"),
    ]
    assert paragraph_texts(doc) == [joined(before), joined(after)]


def test_a_row_opening_with_a_relation_goes_on_with_the_formula_above() -> None:
    rows = [line("cost = a + b", 230, 170, 360), line("= c", 290, 186, 310)]
    doc = build([*paragraph(100, 4), *rows, *paragraph(220, 3)])
    assert formulas(doc) == [("", "cost = a + b\n= c")]


def test_rows_of_words_and_relations_off_the_column_s_middle_are_no_formula() -> None:
    """Not centred, the rows are a paragraph's: its short last line ("so x = 5."), or a
    narrow block of settings set in from the left."""
    doc = build([*paragraph(100, 4), *worded_display(x0=100.0), *paragraph(230, 3)])
    assert formulas(doc) == []


def test_a_relation_in_a_block_set_in_from_both_sides_is_no_formula() -> None:
    """liu's abstract, narrower than the page's text, says "provide ≈ 95% of the OHE" on a
    line centred like a display, but on the lines' usual spacing: no white sets it apart."""
    page = [*paragraph(60, 3), line("Abstract", 260, 104, 336)]
    abstract = [line(f"Abstract text, line {k}.", 120, 120 + 14 * k, 476) for k in range(5)]
    abstract[2] = line("side jump) provide ≈ 95% of the OHE. This", 120, 148, 476)
    doc = build([*page, *abstract, *paragraph(200, 4)])
    assert formulas(doc) == []


def test_a_centred_row_of_spaces_between_two_displays_ends_the_first_and_never_raises() -> None:
    """A row printing only spaces is neither a formula nor part of one (#1953): it ends the
    run above it as a row of running text does, and each display beside it, white on each
    side of it, is found as it is with no such row between them."""
    first = line("plateau = m boardsize + c", 220, 170, 376)
    second = line("elo = incline.clamp(plateau, 0)", 223, 210, 373)
    before, after = paragraph(100, 4), paragraph(240, 3)
    blank = line("   ", 290, 190, 306)
    doc = build([*before, first, blank, second, *after])
    expected = [("", "plateau = m boardsize + c"), ("", "elo = incline.clamp(plateau, 0)")]
    assert formulas(doc) == expected
    assert formulas(build([*before, first, second, *after])) == expected
    assert sum(blank.id == part.item for block in doc.blocks for part in block.parts) == 1


def test_a_centred_row_of_words_without_a_relation_is_no_formula() -> None:
    rows = [line("plateau and incline", 240, 170, 356)]
    doc = build([*paragraph(100, 4), *rows, *paragraph(220, 3)])
    assert formulas(doc) == []


# A formula across both columns (#34)


def test_a_formula_across_both_columns_is_read_once_between_them() -> None:
    """The formula's pieces leave no white wide enough for a gutter: they are one formula
    read across the page, and a paragraph runs on past it onto the next page (#34)."""
    left_x1, right_x0 = MIDDLE - GUTTER / 2, MIDDLE + GUTTER / 2
    page1 = [line(f"Left column, line {k}.", LEFT, 100 + 14 * k, left_x1) for k in range(30)]
    page1 += [line(f"Right column, line {k}.", right_x0, 100 + 14 * k, RIGHT) for k in range(29)]
    page1 += [line("and the sentence goes on", right_x0, 100 + 14 * 29, RIGHT)]
    pieces = [math("π(i, X, k) = Σ", 130, 90, 290), math("ξ(Y, Z | X) · β(i, Y, j)", 296, 90, 420)]
    page2 = [*pieces, number("(16a)", 90)]
    page2 += [line(f"onto the next page {k}.", LEFT, 130 + 14 * k, left_x1) for k in range(20)]
    page2 += [line(f"Right again, line {k}.", right_x0, 130 + 14 * k, RIGHT) for k in range(20)]
    doc = build(page1, page2)
    assert formulas(doc) == [("16a", "π(i, X, k) = Σ ξ(Y, Z | X) · β(i, Y, j) (16a)")]
    running_on = next(b for b in doc.blocks if "and the sentence goes on" in b.text)
    assert "onto the next page 0." in running_on.text
    texts = [b.text for b in doc.blocks]
    assert sum("Left column" in t for t in texts) >= 1
    assert all(t.count("16a") <= 1 for t in texts)


def test_a_formula_across_both_columns_mid_page_ends_the_paragraph_before_it() -> None:
    """Below its page's top the formula stands where it is printed: the text after it is a
    paragraph of its own, not read on before the formula (D-93)."""
    left_x1, right_x0 = MIDDLE - GUTTER / 2, MIDDLE + GUTTER / 2
    top = [line(f"Left top, line {k}.", LEFT, 100 + 14 * k, left_x1) for k in range(10)]
    top += [line(f"Right top, line {k}.", right_x0, 100 + 14 * k, RIGHT) for k in range(9)]
    top += [line("and the sentence goes on", right_x0, 100 + 14 * 9, RIGHT)]
    pieces = [math("π(i, X, k) = Σ", 130, 250, 290), math("ξ(Y, Z) · β(i, Y, j)", 296, 250, 420)]
    below = [line(f"after the formula {k}.", LEFT, 280 + 14 * k, left_x1) for k in range(10)]
    below += [line(f"Right below, line {k}.", right_x0, 280 + 14 * k, RIGHT) for k in range(10)]
    doc = build([*top, *pieces, number("(5)", 250), *below])
    texts = [b.text for b in doc.blocks]
    at = next(k for k, b in enumerate(doc.blocks) if b.kind is BlockKind.FORMULA)
    assert doc.blocks[at].label == "5"
    assert "and the sentence goes on" in texts[at - 1]
    assert texts[at + 1].startswith("after the formula 0.")
    assert not any("after the formula" in t for t in texts[:at])


# Displays in proofs (#1954): Qiu's appendices, scaled from its column (108 to 504) to the
# test's (70 to 526)


def _at(x: float) -> float:
    """Qiu's x on the test's column."""
    return LEFT + (x - 108) * (RIGHT - LEFT) / 396


def piece(runs: list[tuple[str, str, float]], x0: float, y0: float, x1: float, y1: float):
    """A piece of a display as Qiu prints it: its runs (text, font, size), its box in Qiu's
    points."""
    found = [TextRun(text, font, size) for text, font, size in runs]
    return TextLine(f"q{next(_ids)}", tuple(found), Box(_at(x0), y0, _at(x1), y1))


def prose_line(text: str, x0: float, y0: float, x1: float) -> TextLine:
    """A line of running text in Qiu's points."""
    return line(text, _at(x0), y0, _at(x1), height=9)


def theorem_display(shift: float = 0.0) -> list[TextLine]:
    """Theorem 4.8's display (Qiu p8): the fraction 1/T, a sum with its limits, a bracket's
    white between "= O" and "∆0/Ta", a second sum's limit row; with a second row aligned
    under it, its step mark "(a)" over its sign. `shift` moves it left (p26, Theorem E.4)."""
    cm = [
        ([("1", "CMR10", 10)], 118.1, 316.1, 123.1, 325.0),
        ([("T", "CMMI10", 10)], 117.0, 329.7, 124.0, 338.6),
        ([("T", "CMMI7", 7)], 127.1, 312.5, 132.6, 318.7),
        ([("X", "CMEX10", 10)], 127.9, 319.9, 142.2, 334.3),
        ([("-1", "CMSY7", 7)], 132.8, 312.1, 143.0, 318.7),
        ([("t=0", "CMMI7", 7)], 128.5, 336.6, 141.6, 342.8),
        ([("E ∥∇l (xt)∥2 = O", "CMMI10", 10)], 144.7, 318.3, 229.5, 336.3),
        ([("∆0", "CMR10", 10)], 240.4, 315.9, 252.6, 325.9),
        ([("T a", "CMMI10", 10)], 239.9, 329.7, 253.5, 338.6),
        ([("+ O du 1 T TX-1", "CMMI10", 10)], 264.3, 312.1, 327.4, 338.6),
        ([("t=0", "CMMI7", 7)], 312.9, 336.6, 326.0, 342.8),
        ([("δ2t+1 + adu s2", "CMMI10", 10)], 329.1, 320.8, 480.4, 334.3),
        ([(",", "CMMI10", 10)], 493.4, 322.9, 496.2, 331.7),
        ([("(a)", "CMMI7", 7)], 140.0, 346.0, 150.5, 353.0),
        ([("≤ 2∆0/(aT)", "CMMI10", 10)], 141.4, 350.0, 220.0, 362.0),
    ]
    return [piece(runs, x0 - shift, y0, x1 - shift, y1) for runs, x0, y0, x1, y1 in cm]


def theorem_page(display: list[TextLine]) -> tuple[list[TextLine], str, str]:
    """The page around the display: the theorem's sentence leading into it, the sentence
    after it; and their paragraphs' text."""
    before = [
        prose_line(
            "Theorem 4.8 (Stochastic Setting). Under Assumptions 4.1 to 4.4,", 108, 274.1, 504
        ),
        prose_line(
            "for all t, with constant step sizes as in Theorem E.4, the iterates", 108, 284.8, 504
        ),
        prose_line("generated by LeGo-BiO satisfy:", 108, 295.7, 410.4),
    ]
    after = [
        prose_line(
            "where the constant ∆0 is the gap at the start, and the bound holds", 108, 373.2, 504
        ),
        prose_line("for every number of sweeps T over the coordinates.", 108, 384.1, 400),
    ]
    return [*before, *display, *after], joined(before), joined(after)


def test_a_display_whose_pieces_leave_white_like_a_gutter_is_one_formula() -> None:
    """The white a display's brackets leave between its pieces is no gutter: the display,
    its fraction, its sums' limit rows and its aligned row with its step mark, is one
    FORMULA block between the sentence leading into it and the one after it (#1954). The
    page counts one column (#1955)."""
    display = theorem_display()
    items, before, after = theorem_page(display)
    doc = build(items)
    assert columns_per_page(doc.content) == [1]
    found = of(doc, BlockKind.FORMULA)
    assert len(found) == 1
    assert {part.item for part in found[0].parts} == {li.id for li in display}
    assert paragraph_texts(doc) == [before, after]


def test_a_display_set_almost_flush_left_is_one_formula() -> None:
    """Theorem E.4's display (Qiu p26) starts about where the text does, its fraction's
    numerator "1" at the edge: it holds no word of prose and white sets it apart from the
    text above and below, so it is a display all the same (#1954)."""
    display = theorem_display(shift=6.0)
    items, before, after = theorem_page(display)
    doc = build(items)
    assert columns_per_page(doc.content) == [1]
    found = of(doc, BlockKind.FORMULA)
    assert len(found) == 1
    assert {part.item for part in found[0].parts} == {li.id for li in display}
    assert paragraph_texts(doc) == [before, after]


def test_a_display_the_sentence_before_it_touches_is_a_block_of_its_own() -> None:
    """ "Therefore," leads into the display, its descenders on the display's top by a hair
    (Qiu p18): the display is no inline maths, and stands as a block of its own after the
    sentence (#1954)."""
    before = running(283, 3)
    lead = TextLine("lead", (TextRun("Therefore,", "Times", 10.0),), Box(LEFT, 325.1, 120, 334.06))
    display = [
        piece([("y(xt-1) - y(xjt) = Z1", "CMMI10", 10)], 188.4, 334.0, 285.7, 358.5),
        piece([("0", "CMR7", 7)], 277.3, 354.1, 281.2, 360.3),
        piece([("∇xy(vt,j (r)) ejdr.", "CMMI10", 10)], 287.8, 340.3, 423.6, 353.9),
    ]
    after = paragraph(380, 3)
    doc = build([*before, lead, *display, *after])
    found = of(doc, BlockKind.FORMULA)
    assert len(found) == 1
    assert {part.item for part in found[0].parts} == {li.id for li in display}
    assert paragraph_texts(doc) == [joined([*before, lead]), joined(after)]


def test_an_aligned_display_set_flush_left_is_one_formula_with_its_number() -> None:
    """Eq. (16) of Qiu p23 starts at the text's edge, its step marks "(a)", "(b)" there: its
    rows hold no prose, and they are the formula's rows, not running text (#1954)."""
    before = [prose_line(f"Running text, line {k}.", 108, 42.5 + 10.9 * k, 504) for k in range(3)]
    lead = prose_line("Proof. We have", 108, 75.2, 171.2)
    rows = [
        piece([("E [l (xt+1) - l (xt)]", "CMMI10", 10)], 108.0, 91.4, 190.3, 101.7),
        piece([("(a)", "CMMI7", 7)], 110.8, 107.1, 121.3, 114.1),
        piece(
            [("≤ E ⟨∇l (xt), xt+1 - xt⟩ + Ll 2 ∥xt+1 - xt∥2", "CMMI10", 10)],
            112.2,
            107.9,
            305.6,
            130.3,
        ),
        piece([("(b)", "CMMI7", 7)], 110.8, 138.1, 120.5, 145.1),
        piece([("= E -at ∇l (xt), dft + a2tLl ∥dft∥2", "CMMI10", 10)], 111.8, 134.6, 290.9, 156.3),
    ]
    number_row = TextLine(
        "n16", (TextRun("(16)", "Times", 10.0),), Box(RIGHT - 18, 143.0, RIGHT, 152.0)
    )
    after = [
        prose_line(
            "where (a) uses the Lipschitz continuous gradients of l, and (b) the", 108, 168, 504
        )
    ]
    after += [prose_line("update rule of the algorithm.", 108, 179, 300)]
    doc = build([*before, lead, *rows, number_row, *after])
    found = of(doc, BlockKind.FORMULA)
    assert [b.label for b in found] == ["16"]
    assert {part.item for part in found[0].parts} == {li.id for li in [*rows, number_row]}


def test_a_math_line_ending_a_paragraph_at_the_edge_stays_in_it() -> None:
    """Nowak p9's "a ⊕ a = a." ends its paragraph at the text's edge, at the paragraph's
    spacing: a line of maths without prose, but no display (#1954)."""
    lines = [line(f"Running text, line {k}.", LEFT, 100 + 14 * k, RIGHT) for k in range(3)]
    last = math("a ⊕ a = a.", LEFT, 142, 118)
    after = paragraph(170, 3)
    doc = build([*lines, last, *after])
    assert formulas(doc) == []
    assert paragraph_texts(doc)[0] == joined([*lines, last])


def test_a_display_row_opening_with_a_sign_goes_on_with_the_rows_above() -> None:
    """The rows of Eq. (23) on Qiu p25 stand a little more than an em apart, under tall
    brackets: the lower row opens with "+", so it goes on with the row above (#1954)."""
    before = paragraph(30, 2)
    upper = piece(
        [("≤ 8duL2l a2t-1E ∥dbft-1 - dft-1∥2 + 8duL2l a2t-1E ∥dft-1∥2", "CMMI10", 10)],
        144.1,
        72.6,
        395.6,
        90.46,
    )
    lower = piece(
        [("+ B2fydlL2ya2t-1E ∥dbft-1 - dft-1∥2 + 4duL2fδ2t .", "CMMI10", 10)],
        143.6,
        100.51,
        470.6,
        118.8,
    )
    number_row = TextLine(
        "n23", (TextRun("(23)", "Times", 10.0),), Box(RIGHT - 18, 107.6, RIGHT, 116.5)
    )
    after = paragraph(137, 2)
    doc = build([*before, upper, lower, number_row, *after])
    found = of(doc, BlockKind.FORMULA)
    assert [b.label for b in found] == ["23"]
    assert {part.item for part in found[0].parts} == {upper.id, lower.id, number_row.id}


def test_a_display_row_set_mostly_in_subscripts_is_a_formula() -> None:
    """Qiu p21's "≤ 4duL2l a2t-1 …" holds more runs set smaller than at body size: one body
    size letter is enough for a display row (#1954)."""
    runs = [("≤ 4", "CMSY10", 10), ("d", "CMMI10", 10), ("u", "CMMI7", 7), ("L", "CMMI10", 10)]
    runs += [("2", "CMR7", 7), ("l", "CMMI7", 7), (" a", "CMMI10", 10), ("2", "CMR7", 7)]
    runs += [("t", "CMMI7", 7), ("-", "CMSY7", 7), ("1", "CMR7", 7), ("f", "CMMI7", 7)]
    display = piece(runs, 180.4, 160, 431.3, 172)
    doc = build([*paragraph(100, 4), display, *paragraph(200, 3)])
    assert [b.label for b in of(doc, BlockKind.FORMULA)] == [""]


def test_a_display_without_prose_set_partly_in_roman_is_a_formula() -> None:
    """Qiu p5's "y(xt-1) - y(xt) ≈ ∇xy(xt)(xt-1 - xt)," sets its brackets in roman and its
    vectors in bold: fewer than `math_share` of its letters are in math fonts, but it holds
    no word of prose (#1954)."""
    runs = [("y", "CMBX10", 10), ("¯(", "CMR10", 10), ("x", "CMBX10", 10), ("t", "CMMI7", 7)]
    runs += [("-", "CMSY7", 7), ("1", "CMR7", 7), (")", "CMR10", 10), (" -", "CMSY10", 10)]
    runs += [(" y", "CMBX10", 10), ("¯(", "CMR10", 10), ("x", "CMBX10", 10), ("t", "CMMI7", 7)]
    runs += [(")", "CMR10", 10), (" ≈ ∇", "CMSY10", 10), ("x", "CMBX7", 7), ("y", "CMBX10", 10)]
    runs += [("¯(", "CMR10", 10), ("x", "CMBX10", 10), ("t", "CMMI7", 7), (")(", "CMR10", 10)]
    runs += [("x", "CMBX10", 10), ("t", "CMMI7", 7), ("-", "CMSY7", 7), ("1", "CMR7", 7)]
    runs += [(" -", "CMSY10", 10), (" x", "CMBX10", 10), ("t", "CMMI7", 7), (")", "CMR10", 10)]
    runs += [(",", "CMMI10", 10)]
    display = piece(runs, 220.1, 160, 391.9, 170.3)
    doc = build([*paragraph(100, 4), display, *paragraph(200, 3)])
    assert [b.label for b in of(doc, BlockKind.FORMULA)] == [""]


# Displays of regMMD (#1943), scaled from its column (78 to 517, 10.9 point) to the test's:
# its maths set in Libertinus Math, its words in Libertinus Serif and its R names in mono

LIBERTINUS_MATH, LIBERTINUS, MONO = "LibertinusMath-Regular", "LibertinusSerif-Regular", "LMMono10"


def set_in(runs: list[tuple[str, str, float]], x0: float, y0: float, x1: float, y1: float):
    """A piece of a display: its runs (text, font, size) and its box."""
    found = tuple(TextRun(text, font, size) for text, font, size in runs)
    return TextLine(f"r{next(_ids)}", found, Box(x0, y0, x1, y1))


def sum_of(
    terms: list[tuple[str, str]], maths: str = LIBERTINUS_MATH
) -> list[tuple[str, str, float]]:
    """The runs of a sum of terms, each a letter set in the math font with its index set
    smaller ("β", "1") and the R name it weighs set in mono ("Temp"), the name squared where
    it is given in brackets ("(Temp)"), the brackets and the power set in the math font."""
    runs: list[tuple[str, str, float]] = []
    for name, index in terms:
        runs += [
            (" + \N{GREEK SMALL LETTER BETA}", maths, 10),
            (index, maths, 8),
        ]
        if name.startswith("("):
            runs += [("(", maths, 10), (name.strip("()"), MONO, 9.2)]
            runs += [(")", maths, 10), ("2", maths, 8)]
        else:
            runs += [(name, MONO, 9.2)]
    return runs


def test_a_display_with_its_limit_row_under_its_operator_is_one_formula() -> None:
    """regMMD p4: "θ̂reg ∈ arg min D(…)", its row "θ∈Θ" set smaller under "arg min", is set
    in Libertinus Math but for its operator's name and its subscript "reg": one FORMULA
    block holding the limit row (#1943)."""
    before, after = paragraph(100, 4), paragraph(196, 3)
    theta = "\N{COMBINING CIRCUMFLEX ACCENT}\N{GREEK SMALL LETTER THETA}"
    runs = [(theta, LIBERTINUS_MATH, 10), ("reg", LIBERTINUS, 8), (" ∈", LIBERTINUS_MATH, 10)]
    operator = set_in([*runs, (" arg min", LIBERTINUS, 10)], 178, 166, 243, 181)
    limit = set_in([("\N{GREEK SMALL LETTER THETA}∈Θ", LIBERTINUS_MATH, 8)], 226, 177.5, 242, 186.5)
    measure = "\N{MATHEMATICAL DOUBLE-STRUCK CAPITAL D}"
    sums = "(1 n n∑i=1 δXi ⊗ Pβ(Xi,θ), 1 n n∑i=1 δXi ⊗ δYi)"
    term = set_in([(f"{measure} {sums}", LIBERTINUS_MATH, 10)], 247, 158, 420, 190)
    doc = build([*before, operator, limit, term, *after])
    found = of(doc, BlockKind.FORMULA)
    assert [b.label for b in found] == [""]
    assert {part.item for part in found[0].parts} == {operator.id, limit.id, term.id}
    assert paragraph_texts(doc) == [joined(before), joined(after)]


def test_a_display_broken_at_an_operator_is_one_formula() -> None:
    """regMMD p16: "log(Ozone) = alpha + β1Temp + …", broken before "+ β5Solar.R + …", is set in
    Libertinus Math but for "log" and the R names. Set closer to the text than TeX's usual
    skip (the figure above it widens the page's usual white), it is one FORMULA block
    (#1943)."""
    broken_at_an_operator(LIBERTINUS_MATH)


@pytest.mark.parametrize(
    "maths",
    [
        "NewCMMath-Regular",
        "XITSMath-Regular",
        "FiraMath-Regular",
        "TeXGyreTermesMath-Regular",
        "Asana-Math",
    ],
)
def test_a_display_set_in_another_unicode_math_font_is_one_formula(maths: str) -> None:
    """The same display set in New Computer Modern Math (Typst's default), XITS, Fira, TeX
    Gyre Termes or Asana Math: their names are not listed, but name a math font, so the
    display is one FORMULA block, not read as prose (#2032)."""
    broken_at_an_operator(maths)


def broken_at_an_operator(maths: str) -> None:
    """regMMD p16's display, its maths set in the font ``maths``: one FORMULA block between
    the two paragraphs."""
    before, after = paragraph(100, 4), paragraph(195, 3)
    alpha = "\N{GREEK SMALL LETTER ALPHA}"
    head = [("log", LIBERTINUS, 10), ("(", maths, 10), ("Ozone", MONO, 9.2)]
    head += [(f") = {alpha}", maths, 10)]
    terms = [("Temp", "1"), ("(Temp)", "2"), ("Wind", "3"), ("(Wind)", "4")]
    first = set_in([*head, *sum_of(terms, maths)], 172, 158, 445, 173)
    rest = sum_of([("Solar.R", "5"), ("(Solar.R)", "6")], maths)
    rest[0] = ("+ \N{GREEK SMALL LETTER BETA}", maths, 10)
    error = (" + \N{GREEK SMALL LETTER EPSILON}", maths, 10)
    second = set_in([*rest, error], 244, 173.2, 393, 188)
    doc = build([*before, first, second, *after])
    found = of(doc, BlockKind.FORMULA)
    assert [b.label for b in found] == [""]
    assert {part.item for part in found[0].parts} == {first.id, second.id}
    assert paragraph_texts(doc) == [joined(before), joined(after)]


def test_a_display_the_sentence_before_it_touches_by_its_accent_is_one_formula() -> None:
    """regMMD p3: the sentence "θ̂ is defined as follows:" leads into the display
    "θ̂ ∈ arg min d(Pθ, P̂n).", the box of its hat reaching a little over a tenth of its
    height into the display's top: it only touches the display, standing above its middle,
    and the display with its limit row "θ∈Θ" is one FORMULA block (#1943)."""
    theta = "\N{COMBINING CIRCUMFLEX ACCENT}\N{GREEK SMALL LETTER THETA}"
    before = running(100, 3)
    lead = line(f"{theta} is defined as follows:", LEFT, 141, 170, height=14)
    operator = set_in(
        [(f"{theta} ∈ ", "CMMI10", 10), ("arg min", "CMR10", 10)], 250, 153.5, 302, 167.5
    )
    limit = set_in([("\N{GREEK SMALL LETTER THETA}∈Θ", "CMMI7", 8)], 286, 165, 302, 174)
    term = set_in([("d(Pθ, P̂n).", "CMMI10", 10)], 304, 154, 344, 169)
    after = paragraph(180, 3)
    doc = build([*before, lead, operator, limit, term, *after])
    found = of(doc, BlockKind.FORMULA)
    assert [b.label for b in found] == [""]
    assert {part.item for part in found[0].parts} == {operator.id, limit.id, term.id}
    assert paragraph_texts(doc) == [joined([*before, lead]), joined(after)]


def test_an_underbrace_hung_under_running_text_stays_in_its_paragraph() -> None:
    """nowak p10: "Pk def= P · · · P" in running text, its underbrace "| {z }" and "k times"
    hung under "P · · · P": the running text stands over them, so they are inline maths, not
    a display, though the line's middle stands above them (#1943)."""
    before = running(170, 2)
    lead = line("derivation steps as (Pk)ij, where Pk def", LEFT, 198, 250, height=13)
    product = math("= P · · · P", 241, 200, 286)
    brace = set_in([("| {z }", "CMEX10", 10)], 253, 209, 287, 219)
    times = set_in([("k times", "CMMI8", 7)], 258, 217.4, 282, 224.7)
    rest = line(". Finally, to get the left-corner expectations, we then", 287, 201, RIGHT)
    after = paragraph(224, 3)
    doc = build([*before, lead, product, brace, times, rest, *after])
    assert formulas(doc) == []


# Which fonts set mathematics (#2032): the listed names, and a name rule so a font is not
# missed only because nobody has listed it yet

MATH_FONTS = LayoutSettings().math_fonts


@pytest.mark.parametrize(
    "name",
    [
        "NewCMMath-Regular",
        "NewCMMath-Book",
        "NewCMMath-Bold",
        "XITSMath-Regular",
        "XITSMath-Bold",
        "FiraMath-Regular",
        "TeXGyreTermesMath-Regular",
        "TeXGyrePagellaMath-Regular",
        "TeXGyreBonumMath-Regular",
        "TeXGyreScholaMath-Regular",
        "DejaVuMath-Regular",
        "DejaVuMathTeXGyre-Regular",
        "KpMath-Regular",
        "Asana-Math",
        "Garamond-Math",
        "Cambria-Math",
        "LibertinusMath-Regular",
        "CMMI10",
        "MathJax_Math-Italic",
    ],
)
@pytest.mark.parametrize("prefix", ["", "ABCDEF+"])
def test_a_font_named_for_mathematics_is_a_math_font(name: str, prefix: str) -> None:
    assert is_math_font(prefix + name, MATH_FONTS)


@pytest.mark.parametrize(
    "name",
    [
        "Mathematica-Bold",
        "NewCM10-Regular",
        "LMRoman10-Regular",
        "MathJax_Main-Regular",
        "Mathilde-Regular",
        "LibertinusSerif-Regular",
    ],
)
@pytest.mark.parametrize("prefix", ["", "ABCDEF+"])
def test_a_text_font_is_no_math_font(name: str, prefix: str) -> None:
    assert not is_math_font(prefix + name, MATH_FONTS)


def test_a_letter_in_new_computer_modern_math_inside_a_sentence_keeps_it_prose() -> None:
    """A sentence with one variable set in NewCMMath-Italic: its words keep it prose, and
    the variable counts as a letter set in a math font (#2032)."""
    runs = (
        TextRun("the value of ", "NewCM10-Regular", 10),
        TextRun("x", "ABCDEF+NewCMMath-Italic", 10),
        TextRun(" grows", "NewCM10-Regular", 10),
    )
    sentence = TextLine("s", runs, Box(LEFT, 100, RIGHT, 110))
    assert prose([sentence], MATH_FONTS)
    assert math_letters([sentence], MATH_FONTS) == 1 / len("thevalueofxgrows")


# Properties


@st.composite
def numbered(draw: st.DrawFn) -> tuple[list, list[str], list[str]]:
    """A page of two paragraphs with one to three numbered formula rows between them: the
    items, the numbers expected, and the paragraphs' text."""
    labels = draw(
        st.lists(
            st.sampled_from(["1", "2", "12", "3b", "A.1", "S2"]),
            min_size=1,
            max_size=3,
            unique=True,
        )
    )
    words = st.sampled_from(
        [
            "x = y",
            "a + b",
            "Σ f(x)",
            "p(τ) = 1",
            "\N{GREEK SMALL LETTER BETA} \N{LESS-THAN OR EQUAL TO} \N{GREEK SMALL LETTER GAMMA}",
        ]
    )
    before = paragraph(100, draw(st.integers(2, 5)))
    top = 100 + 14 * len(before) + 16
    items = []
    for k, label in enumerate(labels):
        x0 = draw(st.integers(120, 300))
        items += [math(draw(words), x0, top + 16 * k, x0 + 60), number(f"({label})", top + 16 * k)]
    after = paragraph(top + 16 * len(labels) + 16, draw(st.integers(1, 4)))
    return [*before, *items, *after], labels, [joined(before), joined(after)]


@given(numbered())
def test_numbered_rows_between_paragraphs_are_one_formula_each(page: tuple) -> None:
    items, labels, texts = page
    doc = build(items)
    assert [b.label for b in of(doc, BlockKind.FORMULA)] == labels
    assert paragraph_texts(doc) == texts
