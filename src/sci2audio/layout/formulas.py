"""Display formulas as placeholder blocks with their printed numbers (Issue #21 step 3, PR
D2, D-93).

A display formula stands apart from the running text of its column. It is found from its
equation number: a line "(N)" ("(12)", "(16a)", "(A.2)") ending within `number_reach` of the
column's right edge, or a line starting at least `formula_indent` in that ends so. What
stands on the number's row in its column is the formula's, and so is each line chained to
it within `float_gap` that starts at least `formula_indent` in and does not fill the column:
the other rows of the formula, the limits of a sum set smaller. A line of running text ends
the chain. Each number makes one formula: aligned rows with a number each (nowak's 16a to
16f) are one formula each, each row going to the number nearest it. A chain without a
number is an unnumbered formula if at least `math_share` of its letters are set in a math
font (`math_fonts`) or are math symbols, and one of its lines is set at body size (a lone
subscript is not one).

A display may also be set in words, the text's font for its terms and a math font only for
its signs (Jones p4: "plateau = m … + c", #1697), too few math letters for that share. Such
a run of rows is found by its form instead: no row runs on as running text, each relates a
term to what follows a relation sign ("=", "<", "≤", …) or opens with a sign, the rows stand
within `float_gap` of each other, the run stands centred in its column (within `align` em
of its middle, white on each side), and more white than the column's usual white between
rows, by `paragraph_space` em, stands above and below it (TeX's skips around a display).
Each row that relates a term is one unnumbered formula, as the text names each line an
equation of its own; a row opening with a sign ("= c") goes on with the formula above. A
line of words at the column's left edge (a paragraph's short last line "so x = 5.") is not
centred, a block set in from both sides (liu's abstract, "≈ 95%") stands on its usual
spacing, and a centred line without a relation sign is a motto's, not a formula.

A formula holds the graphics drawn inside it (a fraction bar, an arrow), taken from the
blocks they joined, and a figure no caption names that stands on its number's row
(arsiwalla's Eq. (4) is a picture). Only lines of paragraphs are taken: text in a caption,
footnote, table or figure stays where it is.

The formula is one FORMULA block, labelled with its number as printed ("16a"; "" if it has
none). Its text is its lines read row by row, each as found, the number with them. It
stands where its first line was read: a paragraph that holds it is cut there, the text
before it staying that paragraph and the text after it becoming a new one, each line's
text unchanged. A formula the reading order already read across both columns of a page
(#34) is cut into one block per number the same way.
"""

from __future__ import annotations

import itertools
import math
import re
import unicodedata
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field, replace
from statistics import median

from sci2audio.core import Block, BlockKind, Box, Content, Page, Part, TextLine
from sci2audio.layout.geometry import VerticalIndex, boxed, line_size, rows, union
from sci2audio.layout.maths import math_letters, number_alone, number_at_end
from sci2audio.layout.settings import LayoutSettings
from sci2audio.layout.split import kept, read_rows

Edges = tuple[float, float]
# relation signs: = < > and less or equal, greater or equal, not equal, almost equal,
# identical, tilde operator, proportional to
_SIGNS = "=<>\u2264\u2265\u2260\u2248\u2261\u223c\u221d"
_LIST_MARK = re.compile(
    r"[\N{BULLET}\N{WHITE BULLET}\N{BLACK SMALL SQUARE}\N{TRIANGULAR BULLET}]\s"
)


@dataclass
class _Formula:
    label: str
    lines: list[TextLine] = field(default_factory=list)
    graphics: list[tuple[str, Box]] = field(default_factory=list)


@dataclass
class _State:
    blocks: list[Block]
    owner: dict[str, int]  # item id: the block it is read in
    columns: dict[str, Edges]  # line id: its column's left and right edge
    named: set[str]  # first items of the placeholders a caption names
    boxes: dict[str, Box]  # graphic id: its box
    body: float
    settings: LayoutSettings
    taken: set[str] = field(default_factory=set)

    def kind(self, item: str) -> BlockKind:
        return self.blocks[self.owner[item]].kind


@dataclass
class _Column:
    """A column's lines, looked up by height (#62)."""

    members: list[TextLine]
    index: VerticalIndex
    bottoms: list[float]  # the members' bottoms, lowest last ...
    by_bottom: list[int]  # ... and the members in that order, later ones first on a tie

    @classmethod
    def of(cls, members: list[TextLine]) -> _Column:
        order = sorted(range(len(members)), key=lambda k: (boxed(members[k]).y1, -k))
        bottoms = [boxed(members[k]).y1 for k in order]
        return cls(members, VerticalIndex([boxed(li) for li in members]), bottoms, order)


@dataclass
class _Figure:
    items: list[str]
    box: Box


@dataclass
class _Graphics:
    """The page's graphics a block holds, looked up by height (#62)."""

    items: list[tuple[str, Box]]  # in page order, pictures first
    index: VerticalIndex
    figures: list[_Figure]  # figures no caption names, wholly on the page, by first graphic
    figure_index: VerticalIndex

    @classmethod
    def of(cls, page: Page, state: _State) -> _Graphics:
        items = [
            (graphic.id, graphic.box)
            for graphic in (*page.pictures, *page.drawings)
            if graphic.box and graphic.id in state.owner
        ]
        held: dict[int, list[tuple[str, Box]]] = {}
        for item, box in items:
            if state.kind(item) is BlockKind.FIGURE:
                held.setdefault(state.owner[item], []).append((item, box))
        figures = [
            _Figure([i for i, _ in found], union([b for _, b in found]))
            for k, found in held.items()
            if state.blocks[k].parts[0].item not in state.named
            and len(found) == len(state.blocks[k].parts)
        ]
        boxes = VerticalIndex([box for _, box in items])
        return cls(items, boxes, figures, VerticalIndex([f.box for f in figures]))


def find_formulas(
    blocks: list[Block],
    content: Content,
    columns: dict[str, Edges],
    named: set[str],
    body: float,
    settings: LayoutSettings,
) -> list[Block]:
    """The blocks with each display formula as a FORMULA block labelled with its number.

    `columns` gives each line of running text its column's edges; `named` the first item of
    each table or figure a caption names (never taken)."""
    owner = {part.item: k for k, block in enumerate(blocks) for part in block.parts}
    boxes = {
        graphic.id: graphic.box
        for page in content.pages
        for graphic in (*page.pictures, *page.drawings)
        if graphic.box
    }
    state = _State(blocks, owner, columns, named, boxes, body, settings)
    lines = {line.id: line for page in content.pages for line in page.lines}
    found: list[_Formula] = []
    for block in blocks:  # read across both columns by the reading order (#34)
        if block.kind is BlockKind.FORMULA:
            # the reading order sets only lines with a box across the page, so `_split` can
            # measure them all
            held = [lines[p.item] for p in block.parts if p.item in lines]
            graphics = [(p.item, boxes[p.item]) for p in block.parts if p.item in boxes]
            numbers = {li.id: n for li in held if (n := number_alone(li) or number_at_end(li))}
            found += _split(held, graphics, numbers) or [_Formula("", held, graphics)]
            state.taken |= {p.item for p in block.parts}
    for page in content.pages:
        found += _on_page(page, state)
    return _assemble(blocks, found, {k: len(line.text) for k, line in lines.items()}, settings)


def _on_page(page: Page, state: _State) -> list[_Formula]:
    """The display formulas in the page's columns."""
    by_column: dict[Edges, list[TextLine]] = {}
    for line in page.lines:
        known = line.id in state.columns and line.id in state.owner
        # only lines with a box are measured, so `boxed` never raises in the steps below
        if line.box and known and line.id not in state.taken:
            by_column.setdefault(state.columns[line.id], []).append(line)
    found: list[_Formula] = []
    drawn = _Graphics.of(page, state)
    for edges, members in by_column.items():
        numbers = _numbers(members, edges, state)
        column = _Column.of(members)
        for group in _grown(_chains(members, edges, numbers, state), drawn, edges, state):
            graphics = _graphics(group, numbers, drawn, edges, state)
            formulas = [f for f in _split(group, graphics, numbers) if _holds_more(f)]
            if not formulas and not numbers.keys() & {li.id for li in group}:
                alone = _unnumbered(group, column, state)
                formulas = [_Formula("", group, graphics)] if alone else []
            for formula in formulas:
                state.taken |= {li.id for li in formula.lines} | {g for g, _ in formula.graphics}
            found += formulas
        for formula in _worded(members, edges, numbers, state):
            state.taken |= {li.id for li in formula.lines}
            found.append(formula)
    return found


def _worded(
    members: list[TextLine], edges: Edges, numbers: dict[str, str], state: _State
) -> list[_Formula]:
    """The column's displays set in words (module docstring, #1697): runs of rows, each
    within `float_gap` of the one above, none of them running text, each relating a term
    (`_relates`) or opening with a sign (the rest of the formula above), the first relating
    one; the run stands centred in its column (`_centred`) and apart from the rows above and
    below it (`_apart`). Each relating row opens one unnumbered formula, the rows opening
    with a sign go on with it."""
    left, right = edges
    settings = state.settings
    gap, slack = settings.float_gap * state.body, settings.fill_slack * state.body
    lines = rows(members, settings.row_overlap)
    boxes = [union([boxed(li) for li in row]) for row in lines]
    found: list[_Formula] = []
    run: list[int] = []  # the rows of the run, by index
    for k in range(len(lines) + 1):
        display = (
            k < len(lines)
            and not (boxes[k].x0 - left <= slack and right - boxes[k].x1 <= slack)  # running
            and all(
                state.kind(li.id) is BlockKind.PARAGRAPH
                and li.id not in state.taken
                and li.id not in numbers
                for li in lines[k]
            )
        )
        text = " ".join(li.text for li in lines[k]).strip() if display else ""
        opens = display and _relates(text)
        # a row printing only spaces is no part of a formula and ends the run (#1953)
        goes_on = opens or (display and text != "" and unicodedata.category(text[0]) == "Sm")
        if goes_on and run and boxes[k].y0 - boxes[run[-1]].y1 <= gap:
            run.append(k)
            continue
        if (
            run
            and _centred([boxes[n] for n in run], edges, settings.align * state.body)
            and _apart(run[0], run[-1], boxes, settings.paragraph_space * state.body)
        ):
            found += _per_relation([lines[n] for n in run])
        run = [k] if opens else []
    return found


def _apart(first: int, last: int, boxes: list[Box], space: float) -> bool:
    """True if more white than the column's usual white between rows, by `space`, stands
    above the first row and below the last (TeX's skips around a display): the rows of a
    paragraph set in from both sides stand on its usual spacing (liu's abstract)."""
    white = [lower.y0 - upper.y1 for upper, lower in itertools.pairwise(boxes)]
    usual = median(white) if white else 0.0
    above = boxes[first].y0 - boxes[first - 1].y1 if first > 0 else math.inf
    below = boxes[last + 1].y0 - boxes[last].y1 if last + 1 < len(boxes) else math.inf
    return min(above, below) > usual + space


def _relates(text: str) -> bool:
    """True if the text relates a term to what follows a relation sign: a letter or digit
    stands before its first sign ("elo = incline.clamp(plateau, 0)", not "= c")."""
    first = next((k for k, ch in enumerate(text) if ch in _SIGNS), None)
    return first is not None and any(ch.isalnum() for ch in text[:first])


def _centred(run: list[Box], edges: Edges, reach: float) -> bool:
    """True if the rows stand in the middle of their column, white on each side, within
    `reach` of it (as an IEEE table label or section heading, #1765, #1763)."""
    left, right = edges
    box = union(run)
    return box.x0 - left > reach and abs((box.x0 + box.x1) / 2 - (left + right) / 2) <= reach


def _per_relation(run: list[list[TextLine]]) -> list[_Formula]:
    """One formula per row that relates a term, the rows opening with a sign in it."""
    formulas: list[_Formula] = []
    for row in run:
        if not formulas or _relates(" ".join(li.text for li in row)):
            formulas.append(_Formula(""))
        formulas[-1].lines += row
    return formulas


def _holds_more(formula: _Formula) -> bool:
    """True if the formula holds more than a number standing alone."""
    return bool(formula.graphics) or len(formula.lines) > 1 or not number_alone(formula.lines[0])


def _numbers(members: list[TextLine], edges: Edges, state: _State) -> dict[str, str]:
    """The column's equation numbers, by the line that prints them."""
    left, right = edges
    reach = state.settings.number_reach * state.body
    indent = state.settings.formula_indent * state.body
    found = {}
    for line in members:
        if state.kind(line.id) is not BlockKind.PARAGRAPH or boxed(line).x1 < right - reach:
            continue
        number = number_alone(line)
        if number is None and boxed(line).x0 >= left + indent:
            number = number_at_end(line)
        if number is not None:
            found[line.id] = number
    return found


def _chains(
    members: list[TextLine], edges: Edges, numbers: dict[str, str], state: _State
) -> list[list[TextLine]]:
    """The column's runs of display lines, top to bottom, each line within `float_gap` of
    the run so far; a line of running text ends a run."""
    left, right = edges
    settings = state.settings
    indent, gap = settings.formula_indent * state.body, settings.float_gap * state.body
    slack = settings.fill_slack * state.body
    overlap = settings.row_overlap
    heads = VerticalIndex([boxed(line) for line in members if line.id in numbers])
    paragraph = [line for line in members if state.kind(line.id) is BlockKind.PARAGRAPH]
    display = {
        line.id
        for line in paragraph
        if line.id in numbers
        or heads.on_row(boxed(line), overlap)
        or (boxed(line).x0 >= left + indent and boxed(line).x1 <= right - slack)
    }
    # the rest of a display line's row, unless it is running text: running text starts at
    # the column's edge or one paragraph indent in, and fills the column. A piece that
    # starts a formula's indent in is no running text even if it reaches the edge
    # (the second row of nowak's Eq. (14))
    start = settings.indent * state.body
    shown = VerticalIndex([boxed(line) for line in paragraph if line.id in display])
    display |= {
        line.id
        for line in paragraph
        if boxed(line).x0 > left + start
        and (boxed(line).x1 <= right - slack or boxed(line).x0 >= left + indent)
        and shown.on_row(boxed(line), overlap)
    }
    # a piece on a row of running text is inline maths, never a display line
    running = VerticalIndex(
        [boxed(li) for li in paragraph if li.id not in display and boxed(li).x0 <= left + start]
    )
    display -= {
        line.id
        for line in paragraph
        if line.id in display and line.id not in numbers and running.on_row(boxed(line), overlap)
    }
    chains: list[list[TextLine]] = []
    current: list[TextLine] = []
    bottom = 0.0
    for line in sorted(members, key=lambda li: boxed(li).y0):
        box = boxed(line)
        if line.id not in display:
            chains += [current] if current else []
            current = []
            continue
        if current and box.y0 > bottom + gap:
            chains.append(current)
            current = []
        current.append(line)
        bottom = max(bottom, box.y1) if len(current) > 1 else box.y1
    return chains + ([current] if current else [])


def _grown(
    chains: list[list[TextLine]], drawn: _Graphics, edges: Edges, state: _State
) -> list[list[TextLine]]:
    """The chains, each grown by the loose graphics that reach into it (a diagram's arrows,
    arsiwalla Eq. (2)) and by the chains of maths those graphics reach in turn, until none
    is left. A graphic as wide as the column is a rule or a frame, no connector; a chain of
    plain text (a quotation in a framed box) never joins (#61)."""
    settings = state.settings
    gap = settings.float_gap * state.body
    width = settings.full_line * (edges[1] - edges[0])
    loose = [
        box
        for item, box in drawn.items
        if item not in state.taken
        and state.kind(item) not in (BlockKind.FIGURE, BlockKind.TABLE)
        and edges[0] - gap <= box.x0
        and box.x1 <= edges[1] + gap
        and box.x1 - box.x0 < width
    ]
    by_height = VerticalIndex(loose)
    small = (1 - settings.size_change) * state.body
    maths = [
        math_letters(chain, settings.math_fonts) >= settings.math_share
        or all(line_size(li) < small for li in chain)
        for chain in chains
    ]
    out: list[list[TextLine]] = []
    rest = [union([boxed(li) for li in chain]) for chain in chains]
    areas = VerticalIndex(rest)
    waiting = set(range(len(chains)))
    for first in range(len(chains)):
        if first not in waiting:
            continue
        waiting.discard(first)
        group, area = list(chains[first]), rest[first]
        used: set[int] = set()  # each chain may take any loose graphic, as the chain before
        while True:
            near = _grow(area, gap)
            reached = [
                k
                for k in by_height.meeting(near.y0, near.y1)
                if k not in used and _meets(loose[k], near)
            ]
            used.update(reached)
            area = union([area, *(loose[k] for k in reached)])
            near = _grow(area, gap)
            # in the chains' order, which the group's lines keep on a tie of their tops
            joined = sorted(
                k
                for k in areas.meeting(near.y0, near.y1)
                if k in waiting and maths[k] and _meets(rest[k], near)
            )
            if not reached and not joined:
                break
            for k in joined:
                group += chains[k]
                area = union([area, rest[k]])
            waiting.difference_update(joined)
        out.append(sorted(group, key=lambda li: boxed(li).y0) if len(group) > 1 else group)
    return out


def _grow(box: Box, by: float) -> Box:
    return Box(box.x0 - by, box.y0 - by, box.x1 + by, box.y1 + by)


def _meets(a: Box, b: Box) -> bool:
    return a.x0 <= b.x1 and b.x0 <= a.x1 and a.y0 <= b.y1 and b.y0 <= a.y1


def _graphics(
    group: list[TextLine], numbers: dict[str, str], drawn: _Graphics, edges: Edges, state: _State
) -> list[tuple[str, Box]]:
    """The graphics a formula holds: those drawn inside it, from the blocks they joined, and
    a figure no caption names standing on one of its numbers' rows."""
    gap = state.settings.float_gap * state.body
    area = union([boxed(li) for li in group])
    area = Box(area.x0 - gap, area.y0 - gap, area.x1 + gap, area.y1 + gap)
    found: list[tuple[str, Box]] = []
    for k in sorted(drawn.index.meeting(area.y0, area.y1)):
        item, box = drawn.items[k]
        if item in state.taken or state.kind(item) in (BlockKind.FIGURE, BlockKind.TABLE):
            continue
        if _inside(box, area):
            found.append((item, box))
    overlap = state.settings.row_overlap
    heads = [boxed(li) for li in group if li.id in numbers]
    near = set(drawn.figure_index.meeting(area.y0, area.y1))
    for head in heads:
        near.update(drawn.figure_index.row_mates(head, overlap))
    by_height = VerticalIndex(heads)
    for k in sorted(near):  # in the order of their first graphic on the page
        figure = drawn.figures[k]
        if any(item in state.taken for item in figure.items):
            continue
        box = figure.box
        in_column = edges[0] - gap <= box.x0 and box.x1 <= edges[1] + gap
        if in_column and (_inside(box, area) or by_height.on_row(box, overlap)):
            found += [(i, state.boxes[i]) for i in figure.items]
    return found


def _inside(box: Box, area: Box) -> bool:
    return area.x0 <= box.x0 and box.x1 <= area.x1 and area.y0 <= box.y0 and box.y1 <= area.y1


def _split(
    lines: list[TextLine], graphics: list[tuple[str, Box]], numbers: dict[str, str]
) -> list[_Formula]:
    """One formula per number, each line and graphic going to the number nearest it (by
    the middle of its height); none if no line prints a number."""
    heads = sorted((li for li in lines if li.id in numbers), key=lambda li: boxed(li).y0)
    formulas = [_Formula(numbers[head.id], [head]) for head in heads]
    if not heads:
        return []

    # the heads by their middles: the nearest stand beside a box's own middle, and on a
    # tie the head read first takes the box
    middles = sorted(((boxed(h).y0 + boxed(h).y1) / 2, n) for n, h in enumerate(heads))
    keys = [m for m, _ in middles]

    def nearest(box: Box) -> _Formula:
        middle = (box.y0 + box.y1) / 2
        at = bisect_left(keys, middle)
        best = min(abs(middle - keys[j]) for j in (at - 1, at) if 0 <= j < len(keys))
        low, high = at, at
        while low > 0 and abs(middle - keys[low - 1]) == best:
            low -= 1
        while high < len(keys) and abs(middle - keys[high]) == best:
            high += 1
        return formulas[min(n for _, n in middles[low:high])]

    for line in lines:
        if line.id not in numbers:
            nearest(boxed(line)).lines.append(line)
    for graphic in graphics:
        nearest(graphic[1]).graphics.append(graphic)
    return formulas


def _unnumbered(group: list[TextLine], column: _Column, state: _State) -> bool:
    """True if the run is a display of mathematics: set in mathematics, not only in letters
    set smaller, alone on its rows, further in than the running text above it, and no list
    entry."""
    settings = state.settings
    smaller = (1 - settings.size_change) * state.body
    if not any(line_size(line) >= smaller for line in group):
        return False
    if math_letters(group, settings.math_fonts) < settings.math_share:
        return False
    if any(_LIST_MARK.match(line.text) for line in group):
        return False
    box = union([boxed(line) for line in group])
    ids = {line.id for line in group}
    members = column.members
    for k in column.index.meeting(box.y0, box.y1):
        line = members[k]
        if line.id not in ids and boxed(line).y0 < box.y1 and boxed(line).y1 > box.y0:
            return False  # inline: running text on its rows
    # the line above ending lowest, the first of those read on a tie
    end = bisect_right(column.bottoms, box.y0)
    above = (members[column.by_bottom[n]] for n in range(end - 1, -1, -1))
    last = next((line for line in above if line.id not in ids), None)
    if last is not None:
        return box.x0 >= boxed(last).x0 + settings.indent * state.body
    return True


def _assemble(
    blocks: list[Block], found: list[_Formula], lines: dict[str, int], settings: LayoutSettings
) -> list[Block]:
    """The blocks with each formula where its first line is read: a block that holds a
    formula's line is cut there, the text on either side of it kept as found."""
    formula_of: dict[str, int] = {}
    for n, formula in enumerate(found):
        formula_of |= {li.id: n for li in formula.lines} | {g: n for g, _ in formula.graphics}
    placeholders = [_placeholder(f, settings) for f in found]
    out: list[Block] = []
    placed: set[int] = set()
    for block in blocks:
        if not any(part.item in formula_of for part in block.parts):
            out.append(block)
            continue
        segment: list[Part] = []
        for part in block.parts:
            n = formula_of.get(part.item)
            if n is None:
                segment.append(part)
            elif part.item in lines:  # a formula's line: the text so far ends here
                _flush(block, segment, lines, out)
                segment = []
                if n not in placed:
                    out.append(placeholders[n])
                    placed.add(n)
        _flush(block, segment, lines, out)
    out += [placeholders[n] for n in range(len(found)) if n not in placed]  # graphics only
    return out


def _flush(block: Block, segment: list[Part], lines: dict[str, int], out: list[Block]) -> None:
    """Put out the block's parts kept so far: as a block if they hold text, else as parts
    of the block before them (a graphic joins the block read before it, D-90)."""
    if not segment:
        return
    if any(part.item in lines for part in segment) or not out:
        out.append(kept(block, segment, lines))
        return
    last = out[-1]
    more = tuple(Part(part.item, len(last.text)) for part in segment)
    out[-1] = replace(last, parts=(*last.parts, *more))


def _placeholder(formula: _Formula, settings: LayoutSettings) -> Block:
    text, parts = read_rows(formula.lines, formula.graphics, settings)
    return Block(BlockKind.FORMULA, text, tuple(parts), label=formula.label)
