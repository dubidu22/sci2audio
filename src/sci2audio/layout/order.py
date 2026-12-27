"""Reading order on one page: bands top to bottom, columns left to right inside each band.

Items wider than `wide` of the text area (a title, a full-width figure or table rule) cut the
page into bands at their middle. A graphic around several items (a frame, a page background)
cuts at its top and bottom edges instead and is read before what it holds. Inside a band, a
gutter is a vertical strip of white that hardly any item crosses (a centred author line may),
with enough on both sides to be a column; the items that do cross it cut the band once more,
the same way. Inside each column found, the same cut into bands and columns is tried again,
with "wide" now measured against that column, down to `column_depth` levels (#32, D-67): a
block of two short columns of running text inside one column of the page is read one column
after the other, justified or set ragged right (#865). A table's cells or a plot's labels
inside a column leave a ragged edge and hold too few words a line, or too few words of
letters, to be running text, and are not cut there. A column with no columns inside it is
read from the top, row by row.

A display formula set across both columns of a page leaves no white wide enough to cut it,
so a gutter would run through it (#34). An equation number at the right edge of the text
whose row of pieces runs across a gutter, with no white as wide as a gutter between them,
gathers that row, and the lines set in mathematics or smaller chained to it within
`float_gap`; if they are wider than `wide`, they are one element (a formula) read across
the page.
"""

from __future__ import annotations

import bisect
import itertools
import math
import re
import statistics
from dataclasses import dataclass

from sci2audio.core import Box, Drawing, Picture, TextLine
from sci2audio.layout.captions import opens_caption
from sci2audio.layout.geometry import boxed, line_size, minor, same_row, union
from sci2audio.layout.maths import math_letters, number_alone, prose
from sci2audio.layout.settings import LayoutSettings

Cuts = list[tuple[float, float]]
Edges = list[tuple[float, "Element | None"]]  # where bands end, and what is read there
Sides = dict[int, tuple[float | None, float | None]]  # id(element): its column's gutters


@dataclass(frozen=True)
class Element:
    """Something to put in order: one text line, one figure (pictures and drawings), or one
    formula read across the page (its lines)."""

    box: Box
    line: TextLine | None = None
    graphics: tuple[Picture | Drawing, ...] = ()
    lines: tuple[TextLine, ...] = ()


def figures(graphics: list[Picture | Drawing], reach: float) -> list[Element]:
    """Pictures and drawings grouped into figures: those that touch or nearly touch (within
    `reach` across and down), each figure in the order of its first graphic, its graphics in
    their order."""
    placed = [g for g in graphics if g.box]
    found = touching([boxed(g) for g in placed], reach)
    groups: dict[int, list[Picture | Drawing]] = {}
    for graphic, group in zip(placed, found, strict=True):
        groups.setdefault(group, []).append(graphic)
    return [
        Element(union([boxed(g) for g in group]), graphics=tuple(group))
        for group in groups.values()
    ]


def touching(boxes: list[Box], reach: float) -> list[int]:
    """For each box, a number its group shares: boxes that touch or nearly touch, `reach`
    or less apart across and down, are in one group, and so are boxes touching one of those.

    A sweep from left to right, in time about n log n however the boxes lie and whatever
    their size in points (#354, #645). The boxes the sweep has passed whose right
    edge plus `reach` it has not yet passed are "open": they are near the new box across.
    Down the page each box stands for its span, from its top to its bottom plus `reach`,
    and two boxes are near each other down the page exactly when their spans meet (the
    same sums as comparing every pair, so the same answer to the last bit). Spans that meet
    hold the lower of their two tops, so the new box joins the open groups whose top lies
    in its span, and those whose span holds its top. A tree over the page's tops, in order,
    finds both in a few steps: each node keeps the groups whose span covers it and those
    with a top under it, with how far right their boxes there reach.
    """
    parent = list(range(len(boxes)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    tops = sorted({box.y0 for box in boxes})
    size = 1 << max(0, len(tops) - 1).bit_length()  # leaves: the tops, then empty ones
    leaf = {y: k + size for k, y in enumerate(tops)}
    # node -> {group: how far right its boxes filed there reach}, for the boxes whose span
    # covers the node, and for those whose top lies under it
    spans: list[dict[int, float] | None] = [None] * (2 * size)
    starts: list[dict[int, float] | None] = [None] * (2 * size)

    def look(table: list[dict[int, float] | None], node: int, x: float, found: list[int]) -> None:
        """Add the groups filed at the node that reach `x` (one key per group), and forget
        the others."""
        entries = table[node] or {}
        kept: dict[int, float] = {}
        for key, until in entries.items():
            if until >= x:
                group = root(key)
                kept[group] = max(until, kept.get(group, -math.inf))
        table[node] = kept or None
        found.extend(kept)

    def file(table: list[dict[int, float] | None], node: int, i: int, until: float) -> None:
        entries = table[node]
        if entries is None:
            table[node] = {i: until}
        else:
            entries[i] = until

    for i in sorted(range(len(boxes)), key=lambda k: boxes[k].x0):
        box = boxes[i]
        top = leaf[box.y0]
        end = bisect.bisect_right(tops, box.y1 + reach) + size
        cover = []  # the nodes that together hold leaves top up to (not including) end
        low, high = top, end
        while low < high:
            if low & 1:
                cover.append(low)
                low += 1
            if high & 1:
                high -= 1
                cover.append(high)
            low, high = low >> 1, high >> 1
        path = []  # the nodes above the box's top, from its leaf up
        node = top
        while node:
            path.append(node)
            node >>= 1
        found: list[int] = []
        for node in path:  # spans holding this box's top
            if spans[node] is not None:
                look(spans, node, box.x0, found)
        for node in cover:  # tops inside this box's span
            if starts[node] is not None:
                look(starts, node, box.x0, found)
        for group in found:  # roots, all joined to the box, a group of its own until now
            parent[group] = i
        until = box.x1 + reach
        for node in cover:
            file(spans, node, i, until)
        for node in path:
            file(starts, node, i, until)
    return [root(i) for i in range(len(boxes))]


@dataclass
class PageOrder:
    """A page read: its elements in order, its columns, and where each column ends.

    `sides` gives, for an element read inside a column, the gutter on its left and on its
    right (None at the text's edge); an element read across the page has no entry.

    `columns` counts the page's own columns, as the corpus truth gives them; `nested`
    counts the columns read side by side at the page's widest, a column cut again inside
    (#32) counting as the columns found in it (#866). Both judge the same bands.
    """

    ordered: list[Element]
    columns: int
    sides: Sides
    nested: int = 1


def reading_order(
    elements: list[Element],
    width: float,
    size: float,
    settings: LayoutSettings,
    uncounted: frozenset[str] = frozenset(),
) -> PageOrder:
    """The elements in reading order, and how many columns the page's running text has.

    A band counts for the columns if it holds a fair share of the page's text and a column
    of running text, so a table's cells don't. `width` is the width of the document's text
    area; `size` its body font size. Lines whose ids are `uncounted` (inside a captioned
    figure, #238) are read and find gutters like any other, but neither their text nor
    their fill counts for the columns.
    """
    wrapped = wraps(elements, width, size, settings)
    beside = {key for wrap in wrapped for key in wrap.members}  # cut by no line's middle
    wide = [
        e for e in elements if id(e) not in beside and e.box.x1 - e.box.x0 > settings.wide * width
    ]
    taken = {id(e) for e in wide}
    reading = PageOrder([], 1, {})

    def counted(group: list[Element]) -> list[Element]:
        return [e for e in group if e.line is None or e.line.id not in uncounted]

    total = _text(counted(elements))
    rest = [e for e in elements if id(e) not in taken]
    edges = _edges(wide, elements, settings)
    edges = sorted(
        [*edges, *((y, None) for wrap in wrapped for y in (wrap.top, wrap.bottom))],
        key=lambda edge: edge[0],
    )
    for band, after in _bands(rest, edges):
        wrap = next((w for w in wrapped if band and all(id(e) in w.members for e in band)), None)
        if wrap is not None:
            reading.ordered += _read_wrap(band, wrap, size, settings, reading.sides)
            if after:
                reading.ordered.append(after)
            continue
        for part in under_row(band, width, size, settings):
            cuts = gutters(part, width, size, settings)
            if cuts and displayed(part, cuts, size, settings):
                cuts = []
            strips = caption_strips(part, cuts, size, settings)
            part = across(part, strips or cuts, width, size, settings)
            depth = settings.column_depth - 1
            ordered, breadth = _read_band(
                part, strips or cuts, size, settings, reading.sides, depth
            )
            reading.ordered += ordered
            mine = counted(part)
            if _text(mine) >= settings.column_text * total and _filled(mine, cuts, settings):
                count = _text_columns(mine, cuts, width, size, settings)
                reading.columns = max(reading.columns, count)
                # what the cuts inside the page's columns add to their count; captions read
                # in their strips are no columns of text (#1699)
                added = 0 if strips else breadth - (len(cuts) + 1)
                reading.nested = max(reading.nested, count + added)
        if after:
            reading.ordered.append(after)
    return reading


def under_row(
    band: list[Element], width: float, size: float, settings: LayoutSettings
) -> list[list[Element]]:
    """The band, cut under each row of side-by-side columns that white crosses below (#1978):
    the parts, top to bottom.

    Authors set side by side, each over a few lines of affiliation, are a row of short
    columns (NeurIPS style, Qiu p1); a heading centred under the row stands inside one of
    them, and would be read as that column's last line, before the authors right of it. So
    where white crosses the whole band, taller than `row_white` line pitches of the row above
    it (and than an em: a paragraph's gap is less), and gutters part what stands above it
    into columns none of which is running text (`_running_column`), what stands under it
    is read as a band of its own. The pitch is the median step from one line to the next
    inside those columns. The columns of a page's running text go on under white across
    them: a paragraph gap shared at one height, or the white over the notes at the foot of
    one column, which are read after that column's text (`_notes_of_columns`, #2788)."""
    slack = settings.fill_slack * size
    down = sorted(band, key=lambda e: e.box.y0)
    bottom = -math.inf
    for k, element in enumerate(down):
        white = element.box.y0 - bottom
        bottom = max(bottom, element.box.y1)
        if k == 0 or white <= size:
            continue
        upper = {id(e) for e in down[:k]}
        above = [e for e in band if id(e) in upper]
        cuts = gutters(above, width, size, settings)
        columns = _columns([e for e in above if e.line], cuts)
        if not cuts or any(c and _running_column(c, slack, settings) for c in columns):
            continue
        steps = [
            b.box.y0 - a.box.y0
            for column in columns
            for a, b in itertools.pairwise(sorted(column, key=lambda e: e.box.y0))
            if not same_row(a.box, b.box, settings.row_overlap)
        ]
        if steps and white > settings.row_white * statistics.median(steps):
            below = [e for e in band if id(e) not in upper]
            if _notes_of_columns(below, columns, size, settings):
                continue
            return [above, *under_row(below, width, size, settings)]
    return [band]


def _notes_of_columns(
    below: list[Element], columns: list[list[Element]], size: float, settings: LayoutSettings
) -> bool:
    """True if all that stands below is notes at the foot of `columns`: lines in a note's
    size (and rules), each inside one column, the first there at its left edge. Two short
    paragraphs a column, their last lines short, look like a row of authors, but a note goes
    with its column (#2788); a heading under a row of authors is no smaller than the text."""
    lines = [e.line for e in below if e.line is not None]
    if not lines or any(line_size(line) > settings.footnote_size * size for line in lines):
        return False
    reach = settings.footnote_reach * size
    left = {id(e) for e in below}
    for column in filter(None, columns):
        start, end = _span(column)
        notes = [e for e in below if start - reach <= e.box.x0 and e.box.x1 <= end + reach]
        if notes and min(notes, key=lambda e: e.box.y0).box.x0 > start + reach:
            return False
        left -= {id(e) for e in notes}
    return not left


def displayed(band: list[Element], cuts: Cuts, size: float, settings: LayoutSettings) -> bool:
    """True if the white the band's gutters (`cuts`) find is a display's, no gutter (#1954):
    no column it makes is running text (`_running_column`), and the lines set in from the
    band's left edge, by more than `fill_slack` em, are set in mathematics (`math_share` of
    their letters). The sentences that lead into a display start at the text's edge, and a
    display's pieces stand apart where its fractions, sums and brackets leave white; a
    table's cells or an algorithm's lines are no mathematics, and keep their columns."""
    slack = settings.fill_slack * size
    columns = _columns([e for e in band if e.line], cuts)
    if any(column and _running_column(column, slack, settings) for column in columns):
        return False
    left = min(e.box.x0 for e in band)
    inner = [e.line for e in band if e.line and e.box.x0 > left + slack]
    return bool(inner) and math_letters(inner, settings.math_fonts) >= settings.math_share


def across(
    elements: list[Element], cuts: Cuts, width: float, size: float, settings: LayoutSettings
) -> list[Element]:
    """The band's elements with each display formula set across one of its gutters (`cuts`)
    as one element (#34)."""
    texts = [e for e in elements if e.line]
    if not texts or not cuts:
        return elements
    left, right = min(e.box.x0 for e in texts), max(e.box.x1 for e in texts)
    indent, gap = settings.formula_indent * size, settings.float_gap * size
    groups: list[list[Element]] = []
    for head in texts:
        # a head always has a line (texts holds no other): the test only tells pyright so
        if (
            head.line is None
            or head.box.x1 < right - settings.number_reach * size
            or not number_alone(head.line)
        ):
            continue
        row = [
            e
            for e in texts
            if e is not head
            and same_row(e.box, head.box, settings.row_overlap)
            and e.box.x1 <= head.box.x0
        ]
        if (
            row
            and min(e.box.x0 for e in row) >= left + indent
            and _bridges(row, head, cuts, settings.gutter * size)
        ):
            groups.append([head, *row])
    if not groups:
        return elements
    found = _merged(groups, gap)
    taken = {id(e) for group in found for e in group}
    smaller = (1 - settings.size_change) * size
    for group in found:  # the rows above and below: limits of a sum, more of the formula
        while True:
            box = union([e.box for e in group])
            near = [
                e
                for e in texts
                if id(e) not in taken
                and e.box.x0 >= max(left + indent, box.x0 - gap)
                and e.box.x1 <= min(right - settings.fill_slack * size, box.x1)
                and e.box.y0 <= box.y1 + gap
                and e.box.y1 >= box.y0 - gap
                and e.line is not None  # always so in texts: the test only tells pyright
                and (
                    line_size(e.line) < smaller
                    or math_letters([e.line], settings.math_fonts) >= settings.math_share
                )
            ]
            if not near:
                break
            group += near
            taken |= {id(e) for e in near}
    found = _merged(found, gap)  # the limits taken may bring two formulas together
    formulas = [
        g
        for g in found
        if max(e.box.x1 for e in g) - min(e.box.x0 for e in g) > settings.wide * width
    ]
    merged = {id(e) for g in formulas for e in g}
    return [e for e in elements if id(e) not in merged] + [
        Element(union([e.box for e in g]), lines=tuple(e.line for e in g if e.line))
        for g in formulas
    ]


@dataclass(frozen=True)
class Wrap:
    """Text wrapped beside a figure at one edge of the text (#1699): the band it fills, from
    `top` to `bottom`, the white between the text and the figure's strip (`cut`), what is
    read in the band and what of it is the figure's strip (`members`, `strip`, by `id`)."""

    top: float
    bottom: float
    cut: tuple[float, float]
    members: frozenset[int]
    strip: frozenset[int]


def wraps(
    elements: list[Element], width: float, size: float, settings: LayoutSettings
) -> list[Wrap]:
    """The places where running text wraps beside a figure at the right or left edge of the
    text (Qiu p10, #1699), or beside a float of text ruled above and below (Qiu's Algorithm 1
    on p5 and Table 1 on p9, #1955).

    A figure (more than a rule or a mark) stands at one edge of the text, and lines of text
    wider than `wide` of the text area stand beside it: such lines cut the page into bands,
    and the band would be read row by row, the figure's labels and caption into the text.
    The figure's strip is the figure and what stands past the white beside those lines
    within `float_gap` em of it or of each other (its labels, its caption under or over it).
    The band runs from the top of the strip or of the first line beside it down to the foot
    of the strip or of the text going on beside it; if that text's last line reaches its
    edge (within `short_line` em), the paragraph goes on under the strip across the text,
    and the band takes in its lines down to the first that ends short. A line ending short
    just over a display goes on through it (a sentence leads into its display): the band
    takes in the display's rows, and after them the lines that start at the text's edge,
    not indented (#1955). Anything else in the band, or anything in it reaching across the
    white beside the strip, and it is no wrap.

    A ruled float (`_ruled_floats`) is a wrap with narrower lines beside it, starting at the
    text's edge: they leave white beside the float like a gutter, but a page's column goes
    on under its float or over it, and here the text goes on across the page. So the float's
    strip holds nothing over or under its rules but its caption; what stands under the
    strip, past the white, reaches across it (a display's pieces aside); and the first line
    under the strip not left of the white, in the band or after it, reaches across it.
    """
    found = [_wrap(elements, place) for place in _wraps(elements, width, size, settings)]
    mirrored = [
        Element(Box(-e.box.x1, e.box.y0, -e.box.x0, e.box.y1), e.line, e.graphics, e.lines)
        for e in elements
    ]
    places = _wraps(mirrored, width, size, settings, mirrored=True)
    for top, bottom, (start, end), members, strip in places:
        if not any(w.top < bottom and top < w.bottom for w in found):
            found.append(_wrap(elements, (top, bottom, (-end, -start), members, strip)))
    return found


# a wrap with its members and its strip by index
_Place = tuple[float, float, tuple[float, float], set[int], set[int]]


def _wrap(elements: list[Element], place: _Place) -> Wrap:
    top, bottom, cut, members, strip = place
    ids = [id(e) for e in elements]
    return Wrap(
        top, bottom, cut, frozenset(ids[k] for k in members), frozenset(ids[k] for k in strip)
    )


def _wraps(
    elements: list[Element],
    width: float,
    size: float,
    settings: LayoutSettings,
    mirrored: bool = False,
) -> list[_Place]:
    """`wraps` beside a figure at the right edge of the text; with `mirrored`, the page is
    given mirrored (each box's x negated), so a line's end is its left edge."""
    lines = [k for k, e in enumerate(elements) if e.line]
    if not lines:
        return []
    left = min(elements[k].box.x0 for k in lines)
    right = max(elements[k].box.x1 for k in lines)
    mark, thin = settings.mark_height * size, settings.line_width * size
    slack, gap, wide = settings.fill_slack * size, settings.float_gap * size, settings.wide * width
    short, narrow = settings.short_line * size, settings.column_width * width
    down = sorted(range(len(elements)), key=lambda k: elements[k].box.y0)

    def reaches(b: Box, end: float) -> bool:
        """True if the line reaches `end`, its text's end: it ends no paragraph."""
        return b.x0 <= left + short if mirrored else b.x1 >= end - short

    def set_in(b: Box) -> float:
        """How far the line starts in from the text's start (its left edge on the page)."""
        return right - b.x1 if mirrored else b.x0 - left

    def shown(k: int) -> bool:
        """True if the element is a row of a display: a line set in by `formula_indent` em,
        an equation number alone, or set in mathematics (`math_share` of its letters, or
        some of them and no word of prose: bold vectors and brackets, #1954)."""
        line = elements[k].line
        if line is None or set_in(elements[k].box) < settings.formula_indent * size:
            return False
        share = math_letters([line], settings.math_fonts)
        return (
            number_alone(line) is not None
            or share >= settings.math_share
            or (share > 0 and not prose([line], settings.math_fonts))
        )

    anchors = [
        (e.box, {k}, False)
        for k, e in enumerate(elements)
        if e.graphics and not minor([boxed(g) for g in e.graphics], mark, thin)
    ]
    ruled_floats = _ruled_floats(elements, size, settings, narrow)
    anchors += [(box, held, True) for box, held in ruled_floats]
    reach = settings.align * size

    def floated(b: Box) -> bool:
        """True if the line stands between the rules of a ruled float: a float's own text,
        no text wrapping beside another (nowak p3: two algorithms side by side)."""
        return any(
            f.x0 - reach <= b.x0 and b.x1 <= f.x1 + reach and f.y0 < b.y0 and b.y1 < f.y1
            for f, _ in ruled_floats
        )

    found: list[_Place] = []
    for box, held, ruled in anchors:
        if (
            box.x1 < right - slack
            or box.x0 - left <= (narrow if ruled else wide)
            or any(top <= box.y0 <= bottom for top, bottom, *_ in found)
        ):
            continue
        beside = [
            b
            for k in lines
            if (b := elements[k].box).y0 < box.y1
            and box.y0 < b.y1
            and b.x1 < box.x0
            and (b.x0 <= left + slack and not floated(b) if ruled else b.x1 - b.x0 > wide)
        ]
        if len(beside) < 2:
            continue
        edge = max(b.x1 for b in beside)
        strip = _strip(elements, held, box, edge, gap)
        start = min(elements[k].box.x0 for k in strip)
        top = min(*(elements[k].box.y0 for k in strip), *(b.y0 for b in beside))
        foot = bottom = max(elements[k].box.y1 for k in strip)

        full = False  # the last line of the text beside the strip, or under it, is full
        after = False  # the last line under the strip is a display's row
        across = False  # a line under the strip reached across the white
        for k in down:
            b = elements[k].box
            if k in strip or b.y0 <= top or not elements[k].line:
                continue
            if b.y0 > bottom + gap:
                break
            if b.x1 < start and not across:  # the text going on beside the strip
                bottom, full, after = max(bottom, b.y1), reaches(b, edge), False
            elif b.y0 <= foot:
                continue  # beside the strip, and no text of it: no wrap (below)
            elif full or shown(k) or (after and set_in(b) <= settings.indent * size):
                # the paragraph goes on under the strip, through its displays
                after = shown(k)
                bottom, full = max(bottom, b.y1), not after and reaches(b, right)
                across = across or b.x0 < edge
            else:
                break
        members = {k for k, e in enumerate(elements) if top < (e.box.y0 + e.box.y1) / 2 < bottom}
        if not strip <= members or not all(
            k in strip
            or elements[k].box.x1 < start
            or (
                elements[k].box.y0 > foot
                and (not ruled or _across(elements[k], edge, mark, thin) or shown(k))
            )
            for k in members
        ):
            continue
        if ruled and not _ruled_wrap(elements, strip, box, (edge, start), foot, settings):
            continue
        found.append((top, bottom, (edge, start), members, strip))
    return found


def _ruled_floats(
    elements: list[Element], size: float, settings: LayoutSettings, narrow: float
) -> list[tuple[Box, set[int]]]:
    """Floats of text ruled above and below (an algorithm, a table, #1955): two or more
    level rules at least `narrow` points long, ending within `align` em of each other at
    both ends, with a line of text between the first and the last of them. Each as its
    rules' box and the elements that hold its rules, by index, from the top of the page."""
    mark, thin = settings.mark_height * size, settings.line_width * size
    reach = settings.align * size
    rules = sorted(
        (
            (b, k)
            for k, e in enumerate(elements)
            if e.graphics and minor([boxed(g) for g in e.graphics], mark, thin)
            for b in (boxed(g) for g in e.graphics)
            if b.y1 - b.y0 <= thin and b.x1 - b.x0 >= narrow
        ),
        key=lambda rule: rule[0].y0,
    )
    groups: list[list[tuple[Box, int]]] = []
    for rule in rules:
        b = rule[0]
        group = next(
            (
                g
                for g in groups
                if abs(g[0][0].x0 - b.x0) <= reach and abs(g[0][0].x1 - b.x1) <= reach
            ),
            None,
        )
        if group is None:
            groups.append([rule])
        else:
            group.append(rule)
    found = []
    for group in groups:
        box = union([b for b, _ in group])
        if len(group) >= 2 and any(
            e.line
            and box.x0 - reach <= e.box.x0
            and e.box.x1 <= box.x1 + reach
            and box.y0 < e.box.y0
            and e.box.y1 < box.y1
            for e in elements
        ):
            found.append((box, {k for _, k in group}))
    return found


def _across(element: Element, edge: float, mark: float, thin: float) -> bool:
    """True if the element reaches across the white beside a strip, from `edge` on, or is a
    loose line or mark (a display's fraction bar)."""
    if element.graphics and minor([boxed(g) for g in element.graphics], mark, thin):
        return True
    return element.box.x0 < edge


def _ruled_wrap(
    elements: list[Element],
    strip: set[int],
    rules: Box,
    cut: tuple[float, float],
    foot: float,
    settings: LayoutSettings,
) -> bool:
    """True if a ruled float's strip holds nothing over or under its `rules` but its caption,
    and the first line under the strip not left of the white (`cut`) reaches across it: the
    text goes on across the page under the float, as no page's column does (#1955)."""
    edge, start = cut
    for outside in (
        [k for k in strip if elements[k].box.y1 <= rules.y0],
        [k for k in strip if elements[k].box.y0 >= rules.y1],
    ):
        if outside:
            first = elements[min(outside, key=lambda k: elements[k].box.y0)].line
            if first is None or not opens_caption(first):
                return False
    under = sorted(
        (
            e
            for k, e in enumerate(elements)
            if k not in strip and e.line and e.box.y0 > foot and e.box.x1 >= start
        ),
        key=lambda e: e.box.y0,
    )
    if not under:
        return False
    row = [e for e in under if e is under[0] or same_row(under[0].box, e.box, settings.row_overlap)]
    return any(e.box.x0 < edge for e in row)


def _read_wrap(
    band: list[Element], wrap: Wrap, size: float, settings: LayoutSettings, sides: Sides
) -> list[Element]:
    """The text that wraps beside a figure, down to the end of its paragraph under the
    figure, then the figure's strip (#1699): the figure and its caption follow the text, as
    a figure met inside a paragraph waits for it to end. The text beside the strip and the
    strip take the white between them as their sides; the text under the strip none. Once
    a line under the strip reaches across the white, the lines after it are under it, not
    beside it, however near the white they end (#1955): a short one ends its paragraph."""
    start, end = wrap.cut
    strip = [e for e in band if id(e) in wrap.strip]
    text = [e for e in band if id(e) not in wrap.strip]
    on_left = min(e.box.x0 for e in strip) < start
    under = min((e.box.y0 for e in text if e.box.x0 < start and e.box.x1 > end), default=math.inf)
    for e in text:
        if e.box.y0 >= under:
            continue
        if e.box.x1 < end:  # (a justified line may end a hair past the others, Qiu p9)
            sides[id(e)] = (None, start)
        elif e.box.x0 > start:
            sides[id(e)] = (end, None)
    outer = (None, start) if on_left else (end, None)
    sides.update((id(e), outer) for e in strip)
    depth = settings.column_depth - 1
    return (
        by_rows(text, settings.row_overlap)
        + _read_column(strip, outer, size, settings, sides, depth)[0]
    )


def _strip(elements: list[Element], held: set[int], area: Box, edge: float, gap: float) -> set[int]:
    """The figure's strip: the elements `held` in the figure's `area` and what stands past
    `edge` within `gap` of it or of each other, by index."""
    strip = set(held)
    grown = True
    while grown:
        grown = False
        for k, e in enumerate(elements):
            b = e.box
            if k not in strip and b.x0 > edge and b.y0 <= area.y1 + gap and area.y0 - gap <= b.y1:
                strip.add(k)
                area = union([area, b])
                grown = True
    return strip


def caption_strips(
    elements: list[Element], cuts: Cuts, size: float, settings: LayoutSettings
) -> Cuts:
    """The white between captions set side by side in narrow strips, each under its own
    figure (Qiu p9, #1699), where the band's gutters (`cuts`) do not already part them: [] if
    there are none, or if anything in the band crosses that white.

    A caption's strip is its label's line (`captions.opens_caption`) and the lines chained
    under it, each starting within `align` em of the label's left edge, within `float_gap`
    em of the line above it, and opening no caption of its own: each "Figure N:" starts a
    caption of its own. Two strips side by side, one beside the other at some height, are
    parted at the white between them, however narrow: the band is read strip by strip, so
    no caption takes up its neighbours' lines.
    """
    texts = sorted((e for e in elements if e.line), key=lambda e: e.box.y0)
    heads = [e for e in texts if e.line is not None and opens_caption(e.line)]
    if len(heads) < 2:
        return []
    reach, gap = settings.align * size, settings.float_gap * size
    strips: list[Box] = []
    for head in heads:
        strip = [head]
        for e in texts:
            last = strip[-1].box
            if e.box.y0 > last.y1 + gap:
                break
            if (
                e.line is not None
                and e.box.y0 > last.y0
                and not same_row(last, e.box, settings.row_overlap)
                and abs(e.box.x0 - head.box.x0) <= reach
                and not opens_caption(e.line)
            ):
                strip.append(e)
        strips.append(union([e.box for e in strip]))
    strips.sort(key=lambda box: box.x0)
    found: Cuts = []
    for left, right in itertools.pairwise(strips):
        beside = left.y0 < right.y1 and right.y0 < left.y1
        if beside and left.x1 < right.x0 and (not found or found[-1][1] <= left.x1):
            found.append((left.x1, right.x0))
    if (
        not found
        or _parted(strips, cuts)
        or any(e.box.x0 < end and e.box.x1 > start for e in elements for start, end in found)
    ):
        return []
    return found


def _parted(boxes: list[Box], cuts: Cuts) -> bool:
    """True if the gutters (`cuts`) put each box in a column of its own."""
    shown = [Element(box) for box in boxes]
    columns = {_column(e, cuts) for e in shown}
    return len(columns) == len(shown) and not any(_spans(e, cuts) for e in shown)


def _bridges(row: list[Element], head: Element, cuts: Cuts, most: float) -> bool:
    """True if the row's pieces run across a gutter with no white wider than `most`, the
    last of them reaching on to the number at its end."""
    spans: list[list[float]] = []
    for e in sorted(row, key=lambda e: e.box.x0):
        if spans and e.box.x0 - spans[-1][1] <= most:
            spans[-1][1] = max(spans[-1][1], e.box.x1)
        else:
            spans.append([e.box.x0, e.box.x1])
    spans[-1][1] = head.box.x1
    return any(x0 < start and x1 > end for x0, x1 in spans for start, end in cuts)


def _merged(groups: list[list[Element]], gap: float) -> list[list[Element]]:
    """Groups whose boxes stand within `gap` of each other, one above the other, merged."""
    out: list[list[Element]] = []
    for group in sorted(groups, key=lambda g: min(e.box.y0 for e in g)):
        top = min(e.box.y0 for e in group)
        if out and top <= max(e.box.y1 for e in out[-1]) + gap:
            out[-1] += [e for e in group if all(e is not f for f in out[-1])]
        else:
            out.append(list(group))
    return out


def _text(elements: list[Element]) -> int:
    return sum(len(e.line.text) for e in elements if e.line)


def _text_columns(
    band: list[Element], cuts: Cuts, width: float, size: float, settings: LayoutSettings
) -> int:
    """How many columns of text the band's gutters make.

    A figure in a wide gutter leaves white on each side of it, so it is read as a column of
    its own between its neighbours (#873), but it is no column of text (#895). A column
    between two others that holds a figure counts only if its lines, without its labels
    (`_figure_labels`), are a column; a caption alone is not. The first and last columns
    always count: a figure filling one of them still stands in a column of the page."""
    columns = _columns(band, cuts)
    count = 0
    for k, column in enumerate(columns):
        labels = _figure_labels(column, size, settings) if 0 < k < len(columns) - 1 else None
        if labels is None:
            count += 1
            continue
        lines = [e for e in column if e.line and id(e) not in labels]
        count += _is_column(lines, width, settings)
    return count


def _figure_labels(column: list[Element], size: float, settings: LayoutSettings) -> set[int] | None:
    """The column's lines that are a figure's labels, by id; None if it holds no figure. A
    label is a line on the figure or within `float_gap` of it (a plot's ticks print just
    outside its frame) that does not fill the column (`full_line` of what it holds): running
    text set on a shaded box fills it (#916). Rules and marks (`geometry.minor`, an
    underline) are no figure. A function of its own so the label rules can be measured
    against each other (`sci2audio.testing.labels`, #1547)."""
    reach = settings.float_gap * size
    mark, thin = settings.mark_height * size, settings.line_width * size
    shown = [
        _grown(e.box, reach)
        for e in column
        if e.graphics and not minor([boxed(g) for g in e.graphics], mark, thin)
    ]
    if not shown:
        return None
    # what the column holds spans it: its gutters may start inside its lines (#873)
    span = max(e.box.x1 for e in column) - min(e.box.x0 for e in column)
    full = settings.full_line * span
    return {
        id(e)
        for e in column
        if e.line and e.box.x1 - e.box.x0 < full and any(_on(e.box, box) for box in shown)
    }


def _on(box: Box, figure: Box) -> bool:
    """True if the box overlaps the figure's box."""
    return box.x0 < figure.x1 and figure.x0 < box.x1 and box.y0 < figure.y1 and figure.y0 < box.y1


def _grown(box: Box, by: float) -> Box:
    return Box(box.x0 - by, box.y0 - by, box.x1 + by, box.y1 + by)


def _filled(band: list[Element], cuts: Cuts, settings: LayoutSettings) -> bool:
    """True if a column holds running text: most of its letters in lines that fill it.

    The cells of a table leave white between them, so a page of tables is not read as
    columns; an algorithm or a formula beside running text still is.
    """
    lines = [e for e in band if e.line]
    for column in filter(None, _columns(lines, cuts)):
        span = max(e.box.x1 for e in column) - min(e.box.x0 for e in column)
        full = [e for e in column if e.box.x1 - e.box.x0 >= settings.full_line * span]
        if _text(full) >= settings.column_fill * _text(column):
            return True
    return False


def _edges(spanning: list[Element], elements: list[Element], settings: LayoutSettings) -> Edges:
    """Where the spanning elements cut: at their middle, or around what a frame holds."""
    edges: Edges = []
    for element in spanning:
        box = element.box
        if _holds(element, elements) >= settings.frame_items:
            edges += [(box.y0, element), (box.y1, None)]
        else:
            edges.append(((box.y0 + box.y1) / 2, element))
    return sorted(edges, key=lambda edge: edge[0])


def _holds(frame: Element, elements: list[Element]) -> int:
    """How many other elements lie inside the frame's box."""
    box = frame.box
    return sum(
        e is not frame
        and box.x0 <= e.box.x0
        and e.box.x1 <= box.x1
        and box.y0 <= e.box.y0
        and e.box.y1 <= box.y1
        for e in elements
    )


def _bands(elements: list[Element], edges: Edges) -> list[tuple[list[Element], Element | None]]:
    """The elements between one edge and the next, each band followed by its edge's element."""
    bands: list[list[Element]] = [[] for _ in range(len(edges) + 1)]
    for element in elements:
        middle = (element.box.y0 + element.box.y1) / 2
        bands[sum(y < middle for y, _ in edges)].append(element)
    return list(zip(bands, [after for _, after in edges] + [None], strict=True))


def gutters(elements: list[Element], width: float, size: float, settings: LayoutSettings) -> Cuts:
    """The white strips between columns in one band, left to right.

    A strip may be crossed by a tenth of the band's items (`gutter_crossings`), so a short
    column, one with no more lines than that, can stand wholly inside the strip between its
    neighbours. That strip still splits the band in two, which would read the short column
    row by row with the one on its left; so where a column stands inside a strip, the
    white on each side of it is looked at first and the whole strip only if neither splits
    (#873). A figure with a few lines under it, too few to be a column, stands in a strip
    the same way: if the white on each side of it splits the band, it is read as a column of
    its own between its neighbours (#938)."""
    if not elements:
        return []
    left = min(e.box.x0 for e in elements)
    right = max(e.box.x1 for e in elements)
    crossings = int(settings.gutter_crossings * len(elements))
    found: Cuts = []
    opened = left  # where the last gutter ends
    after = left  # where it starts: what starts from here on is right of it

    def splits(start: float, end: float) -> bool:
        """True if the strip is wide enough, inside the band, and has a column on each side.
        A line may end inside a strip, as strips allow a few crossings."""
        if end - start < settings.gutter * size or not left < start < end < right:
            return False
        column = [e for e in elements if e.box.x0 >= after and e.box.x1 <= end]
        rest = [e for e in elements if e.box.x0 >= end]
        return _is_column(column, width, settings) and _is_column(rest, width, settings)

    def framed(strip: tuple[float, float], inside: list[Element]) -> Cuts:
        """The white on each side of a figure standing in the strip with a few lines under
        it, if each of the two splits the band: the figure's column is read between its
        neighbours, as a short column is (#938). Else nothing."""
        if not _figure_column(inside, width, size, settings):
            return []
        whites = _white(strip, elements)
        if len(whites) < 2 or whites[0][0] < opened:
            return []
        first, last = whites[0], whites[-1]
        if first[1] > min(e.box.x0 for e in inside) or last[0] < max(e.box.x1 for e in inside):
            return []
        rest = [e for e in elements if e.box.x0 >= last[1]]
        wide = last[1] - last[0] >= settings.gutter * size and last[1] < right
        return (
            [first, last] if splits(*first) and wide and _is_column(rest, width, settings) else []
        )

    for strip in _strips(elements, left, right, crossings):
        start, end = strip
        inside = [e for e in elements if e.box.x0 >= start and e.box.x1 <= end]
        if _is_column(inside, width, settings):  # a short column in the strip (#873)
            candidates = [*_white(strip, elements), strip]
        elif beside := framed(strip, inside):
            found += beside
            opened, after = beside[1][1], beside[1][0]
            continue
        else:
            candidates = [strip] if splits(*strip) else _white(strip, elements)
        for start, end in candidates:
            if start >= opened and splits(start, end):
                found.append((start, end))
                opened, after = end, start
    return found


def _strips(elements: list[Element], left: float, right: float, crossings: int) -> Cuts:
    """Stretches between left and right that at most `crossings` elements cover."""
    events = sorted([(e.box.x0, 1) for e in elements] + [(e.box.x1, -1) for e in elements])
    strips: Cuts = []
    count, opened = 0, left
    for x, step in events:
        before = count
        count += step
        if before <= crossings < count and x > opened:  # a strip closes
            strips.append((opened, x))
        elif count <= crossings < before:  # a strip opens
            opened = x
    if count <= crossings and opened < right:
        strips.append((opened, right))
    return strips


def _white(strip: tuple[float, float], elements: list[Element]) -> Cuts:
    """The truly white parts of a strip, left to right: what no element covers except those
    that cross it from side to side. A short column (fewer lines than the crossings a strip
    allows) stands inside a strip; the gutter beside it is one of these parts."""
    start, end = strip
    covers = sorted(
        (max(e.box.x0, start), min(e.box.x1, end))
        for e in elements
        if e.box.x0 < end and e.box.x1 > start and not (e.box.x0 < start and e.box.x1 > end)
    )
    found: Cuts = []
    at = start
    for x0, x1 in [*covers, (end, end)]:
        if x0 > at:
            found.append((at, x0))
        at = max(at, x1)
    return found


def _figure_column(
    side: list[Element], width: float, size: float, settings: LayoutSettings
) -> bool:
    """True if the elements are a figure (more than a rule or a mark) and the lines with it,
    spread as wide as a column."""
    mark, thin = settings.mark_height * size, settings.line_width * size
    shown = [
        e for e in side if e.graphics and not minor([boxed(g) for g in e.graphics], mark, thin)
    ]
    if not shown or len(shown) + sum(e.line is not None for e in side) < len(side):
        return False
    broad = max(e.box.x1 for e in side) - min(e.box.x0 for e in side)
    return broad >= settings.column_width * width


def _is_column(side: list[Element], width: float, settings: LayoutSettings) -> bool:
    """Enough items, spread wide enough to be text and not a margin of numbers."""
    if len(side) < settings.column_items:
        return False
    broad = max(e.box.x1 for e in side) - min(e.box.x0 for e in side)
    return broad >= settings.column_width * width


def _read_band(
    elements: list[Element],
    cuts: Cuts,
    size: float,
    settings: LayoutSettings,
    sides: Sides,
    depth: int,
) -> tuple[list[Element], int]:
    """Columns left to right, cut again where an element crosses a gutter; inside each
    column, columns of its own are looked for `depth` more levels down. Also how many
    columns are read side by side at the band's widest, counting those found inside."""
    crossers = [e for e in elements if _spans(e, cuts)]
    taken = {id(e) for e in crossers}
    rest = [e for e in elements if id(e) not in taken]
    ordered: list[Element] = []
    breadth = 1
    edges: list[float | None] = [None, *(x for cut in cuts for x in cut), None]
    for band, after in _bands(rest, _edges(crossers, elements, settings)):
        side_by_side = 0
        for index, column in enumerate(_columns(band, cuts)):
            if not cuts:
                ordered += by_rows(column, settings.row_overlap)
                side_by_side += 1
                continue
            outer = (edges[2 * index], edges[2 * index + 1])
            sides.update((id(e), outer) for e in column)
            found, inside = _read_column(column, outer, size, settings, sides, depth)
            ordered += found
            side_by_side += inside
        breadth = max(breadth, side_by_side)
        if after:
            ordered.append(after)
    return ordered, breadth


def _read_column(
    elements: list[Element],
    outer: tuple[float | None, float | None],
    size: float,
    settings: LayoutSettings,
    sides: Sides,
    depth: int,
) -> tuple[list[Element], int]:
    """One column found on the page, in reading order (#32, D-67), and how many columns
    it is read in side by side at its widest (1 if it is read row by row).

    The column is cut as a page is: what is wider than `wide` of the column cuts it into
    bands, and gutters cut each band into columns of running text. If no band has such a
    gutter, or `depth` is used up, the column is read row by row as it is. An element read in
    a column inside it takes that column's gutters as its sides, and the outer column's
    (`outer`) at its edges.
    """
    if depth <= 0 or len(elements) < 2 * settings.column_items:
        return by_rows(elements, settings.row_overlap), 1
    width = max(e.box.x1 for e in elements) - min(e.box.x0 for e in elements)
    wide = [e for e in elements if e.box.x1 - e.box.x0 > settings.wide * width]
    taken = {id(e) for e in wide}
    rest = [e for e in elements if id(e) not in taken]
    bands = []
    for band, after in _bands(rest, _edges(wide, elements, settings)):
        cuts = gutters(band, width, size, settings)
        bands.append((band, after, cuts if _running(band, cuts, size, settings) else []))
    if not any(cuts for _, _, cuts in bands):
        return by_rows(elements, settings.row_overlap), 1
    ordered: list[Element] = []
    breadth = 1
    inner: Sides = {}
    for band, after, cuts in bands:
        band = across(band, cuts, width, size, settings)
        found, wide_as = _read_band(band, cuts, size, settings, inner, depth - 1)
        ordered += found
        breadth = max(breadth, wide_as)
        if after:
            ordered.append(after)
    for key, (left, right) in inner.items():
        sides[key] = (outer[0] if left is None else left, outer[1] if right is None else right)
    return ordered, breadth


def _running(band: list[Element], cuts: Cuts, size: float, settings: LayoutSettings) -> bool:
    """True if the columns the gutters (`cuts`) make in a band inside a column are running
    text: each justified, `column_fill` of its letters in lines that start and end within
    `fill_slack` of its edges (#32), or each set ragged right (#865). The cells of a table,
    the labels of a plot and the words of one line set apart leave a ragged edge and hold
    too few words a line, or too few words of letters, so they are still read row by row.
    The columns of one block are set alike: a column of labels of even length is no
    justified text beside a column of sentences (Hardt's Table 1)."""
    slack = settings.fill_slack * size
    columns = _columns([e for e in band if e.line], cuts)
    if not all(columns):
        return False
    return all(_justified(c, slack, settings) for c in columns) or all(
        _ragged(c, *_span(c), slack, settings) for c in columns
    )


def _running_column(column: list[Element], slack: float, settings: LayoutSettings) -> bool:
    """True if the column is running text, justified or set ragged right (`_running`)."""
    return _justified(column, slack, settings) or _ragged(column, *_span(column), slack, settings)


def _justified(column: list[Element], slack: float, settings: LayoutSettings) -> bool:
    """True if `column_fill` of the column's letters are in lines that start and end within
    `slack` of its edges."""
    left, right = _span(column)
    full = [e for e in column if e.box.x0 <= left + slack and e.box.x1 >= right - slack]
    return _text(full) >= settings.column_fill * _text(column)


def _span(column: list[Element]) -> tuple[float, float]:
    """Where the column's elements start and end across the page."""
    return min(e.box.x0 for e in column), max(e.box.x1 for e in column)


# a word of letters, as prose has: maybe in quotes or brackets, hyphenated or cut at the
# line's end, followed by punctuation; not a number, a symbol or a piece of code
_WORD = re.compile(
    r"[(\"'\u2018\u201c\u201e]?[^\W\d_]+(?:[-'\u2019][^\W\d_]+)*-?[.,;:!?)\"'\u2019\u201c\u201d]*"
)


def _ragged(
    column: list[Element], left: float, right: float, slack: float, settings: LayoutSettings
) -> bool:
    """True if the column's lines are running text set ragged right (#865): `column_fill`
    of its letters in lines starting at its left edge, and as much in lines reaching
    `full_line` of its width; `running_words` words a line on average, `running_letters`
    of them words of letters. A table's cells start at one edge and may reach across, but
    a label, a number or a line of code holds fewer words, or fewer words of letters."""
    total = settings.column_fill * _text(column)
    reach = left + settings.full_line * (right - left)
    starts = [e for e in column if e.box.x0 <= left + slack]
    long = [e for e in column if e.box.x1 >= reach]
    words = [w for e in column if e.line for w in e.line.text.split()]
    prose = [w for w in words if _WORD.fullmatch(w)]
    return (
        _text(starts) >= total
        and _text(long) >= total
        and len(words) >= settings.running_words * len(column)
        and len(prose) >= settings.running_letters * len(words)
    )


def by_rows(elements: list[Element], overlap: float) -> list[Element]:
    """Top to bottom; elements side by side on one row, left to right."""
    rows: list[list[Element]] = []
    for element in sorted(elements, key=lambda e: e.box.y0):
        if rows and same_row(rows[-1][-1].box, element.box, overlap):
            rows[-1].append(element)
        else:
            rows.append([element])
    return [e for row in rows for e in sorted(row, key=lambda e: e.box.x0)]


def _columns(elements: list[Element], cuts: Cuts) -> list[list[Element]]:
    """The elements that don't cross a gutter, by the column their middle stands in."""
    columns: list[list[Element]] = [[] for _ in range(len(cuts) + 1)]
    for element in elements:
        if not _spans(element, cuts):
            columns[_column(element, cuts)].append(element)
    return columns


def _spans(element: Element, cuts: Cuts) -> bool:
    """True if the element reaches across a gutter, not just into its edge."""
    return any(element.box.x0 < start and element.box.x1 > end for start, end in cuts)


def _column(element: Element, cuts: Cuts) -> int:
    """The column of an element that crosses no gutter: right of each gutter it reaches past.
    That is the split `gutters` found the gutter with (what ends inside it is left of it).
    A gutter may begin inside the longest lines of the column to its left (it allows a few to
    cross), so their middle can lie past its start; beside a short column it may even begin
    where its short lines end, left of where a centred or indented line of it starts (#679)."""
    return sum(element.box.x1 > end for _, end in cuts)
