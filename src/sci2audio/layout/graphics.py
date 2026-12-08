"""Tables, figures and algorithms as placeholder blocks (Issue #21 step 3, PR D1, D-88 to
D-92; #38, #51).

A caption names the float next to it. The float is read from the caption's edge away from
it: an algorithm's lines below its caption; a table or figure on the side where something
stands within `caption_reach`, the side whose walk takes a graphic, else the nearer one.
The walk takes, by distance, the text lines and graphics that stand across the caption, or
across what it took so far (a table's rule is as wide as the table), each within
`float_gap` of the last, up to white, another caption, a footnote or furniture. A graphic
brings the graphics drawn close to it (the group read as one figure before this step), and
an item passed by because it stood beside what was taken is taken once the float grows
across it, so what a walk takes does not hang on the order items are met in. Until a
graphic shows how wide the float is, a line set smaller than the body text brings the small
lines on its row (the cells of a table without rules). Between two rules of the same width,
white up to `caption_reach` is a row's padding (D-92). A float met on the way is taken
whole: nowak's Figure 1 holds Algorithms 1 and 2, and its caption
and theirs all name one FIGURE block (D-89). The line just above an algorithm's caption is
the top of the algorithm's box. A line the figure text read as running text between a
gutter figure and its caption (`FigureText.running_items`) bridges the white, but no float
takes it: a FIGURE block is skipped, and it may be a sentence's line (#1352).

A listing's caption ("Listing 3: ...", #281) reads no float: a listing is text set in a
typewriter font, which `code` makes a CODE block and names by its caption. A listing
printed as a picture is a figure no caption names.

The float is one block: a TABLE for a "Table" (or "Tabelle", "Tab.") caption, else a
FIGURE. Its text is its lines read row by row (pieces of a row joined by a space where the
page prints one, rows by a line break), each listing of a merged float on its own, as found:
a table row, or a numbered line of pseudocode with its number first (#38). Its graphics
stand among its parts where they are read.

The graphics no caption names:
- the same box on `repeat_pages` pages (a journal's logo) is FURNITURE, a RUNNING_HEAD
  (D-91);
- lines only (a rule, a frame, arrows), a mark no taller than `mark_height` (an icon, a
  logo by the authors), or a banner as wide as the page with what is drawn on it taking no
  text (a journal's logo, `_banner`, #1962), or what would be a figure but is a logo or
  mark in the page's header strip, above all its text (`_header`, #2102): part of the
  block whose text it stands in,
  if its whole box lies inside the box of one text line on its page (the smallest such box;
  an underbrace or a fraction bar drawn in a line, an icon by a name), read just after that
  line, where its text ends (#58, D-329 to D-333), or else inside the pieces of one printed
  line together (two fraction bars side by side), read where that printed line's text ends
  (#819); else part of the footnote just below it (a footnote rule, #51), else of the block
  read just before it (D-90). The block's text stays as it was;
- anything else is a FIGURE, with the other such graphics within `float_gap` of it. It
  takes no text: without a caption, a frame or background around running text can't be
  told from a figure. Only the labels read into its block (a figure in a gutter, #932),
  which the figure text gives (`figure_text.FigureText.label_items`, #1552), its small
  labels (#55) and the text it sets in a font of its own around it (#1941) are its text, and
  a figure with labels read into it is a figure whatever its graphics' shape.
"""

from __future__ import annotations

import bisect
import heapq
import itertools
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace

from sci2audio.core import (
    Block,
    BlockKind,
    Box,
    Content,
    FurnitureRole,
    Page,
    Part,
    TextLine,
)
from sci2audio.layout.code import LISTING
from sci2audio.layout.geometry import (
    around,
    fonts_of,
    held_by_one,
    holds,
    line_size,
    minor,
    plot_box,
    plot_text,
    same_row,
    union,
)
from sci2audio.layout.order import touching
from sci2audio.layout.settings import LayoutSettings
from sci2audio.layout.split import kept, line_starts, part_ends, read_rows

# what a float may take: running text and graphics. Anything else ends its walk
_TAKE = {BlockKind.PARAGRAPH, BlockKind.FIGURE}
_ALGORITHM = ("Algorithm", "ALGORITHM")
_TABLE = ("Table", "TABLE", "Tabelle", "Tab.", "TABELLE", "TAB.")  # German too (D-506)


@dataclass(frozen=True)
class _Item:
    """A text line or graphic with a box, and the block it is read in."""

    id: str
    box: Box
    block: int
    page: int
    line: TextLine | None = None


@dataclass
class _Float:
    """A table or figure: its kind, the captions that name it, its items as listings (each
    read on its own), and whether a later float took it in."""

    kind: BlockKind
    captions: list[int] = field(default_factory=list)
    listings: list[list[_Item]] = field(default_factory=list)
    merged: bool = False


@dataclass(frozen=True)
class Links:
    """Which placeholder each caption names, by items: each item of a caption, and one item
    of its placeholder (block indices change as later steps cut blocks; items don't)."""

    named: dict[str, str]


@dataclass
class _State:
    blocks: list[Block]
    body: float
    settings: LayoutSettings
    lines: dict[str, int] = field(default_factory=dict)  # each text line's id: its length
    # the lines read into each figure's block, by each of its graphics (`find_graphics`)
    labels: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    floats: list[_Float] = field(default_factory=list)
    taken: dict[str, int] = field(default_factory=dict)  # item id: its float
    # each text line's column edges, as its printed row has them (#56)
    columns: dict[str, tuple[float, float]] = field(default_factory=dict)
    # the lines read as running text between a gutter figure and its caption (#1352)
    running: frozenset[str] = frozenset()
    # the fonts of the running text and of the text away from every figure, which no plot's
    # own text is set in (#1941); None: no line is taken for a plot's own
    fonts: frozenset[str] | None = None

    def kind(self, item: _Item) -> BlockKind:
        return self.blocks[item.block].kind

    def take(self, number: int, items: Iterable[_Item]) -> None:
        for item in items:
            self.taken[item.id] = number


def find_graphics(
    blocks: list[Block],
    content: Content,
    body: float,
    settings: LayoutSettings,
    labels: Mapping[str, tuple[str, ...]],
    columns: dict[str, tuple[float, float]] | None = None,
    running: frozenset[str] = frozenset(),
    fonts: frozenset[str] | None = None,
) -> tuple[list[Block], Links]:
    """The blocks with tables, figures and algorithms as placeholders, and the graphics no
    caption names as furniture, figures or parts of the blocks next to them. `labels` gives
    the items of the lines read into each figure's block by the item of each of its graphics
    (`FigureText.label_items`); `columns` each text line's column edges, where its printed
    row has them; `running` the lines the figure text read as running text between a gutter
    figure and its caption (`FigureText.running_items`), which no caption takes; `fonts` the
    fonts no plot's own text is set in (`text_fonts`; without them none is taken)."""
    lengths = {li.id: len(li.text) for page in content.pages for li in page.lines}
    state = _State(
        blocks, body, settings, lengths, labels, columns=columns or {}, running=running, fonts=fonts
    )
    owner = {part.item: k for k, block in enumerate(blocks) for part in block.parts}
    pages = [_items(page, owner) for page in content.pages]
    read: set[int] = set()  # a caption over two pages names a float on its first page
    for items in pages:
        for k in sorted({i.block for i in items if state.kind(i) is BlockKind.CAPTION} - read):
            read.add(k)
            _read_float(k, items, state)
    actions = _repeated(pages, state)
    for page, items in zip(content.pages, pages, strict=True):
        actions |= _loose(items, page, state, actions)
    # where each item is read: the tie rule of `_hosts`, built once for the document
    place = {p.item: (k, n) for k, block in enumerate(blocks) for n, p in enumerate(block.parts)}
    printed = _printed_lines(blocks, lengths)
    hosts = {
        k: line
        for items in pages
        for k, line in _hosts(items, state, actions, place, printed).items()
    }
    return _assemble(state, actions, hosts)


def link_captions(blocks: list[Block], links: Links) -> list[Block]:
    """The blocks with each caption's `describes` set to its placeholder's index."""
    where = {part.item: k for k, block in enumerate(blocks) for part in block.parts}
    out = []
    for block in blocks:
        named = [links.named[p.item] for p in block.parts if p.item in links.named]
        if block.kind is BlockKind.CAPTION and named:
            block = replace(block, describes=where[named[0]])
        out.append(block)
    return out


def _items(page: Page, owner: dict[str, int]) -> list[_Item]:
    """The page's lines and graphics that have a box, each with its block."""
    found = [_Item(li.id, li.box, owner[li.id], page.number, li) for li in page.lines if li.box]
    graphics = (*page.pictures, *page.drawings)
    return found + [_Item(g.id, g.box, owner[g.id], page.number) for g in graphics if g.box]


def _read_float(k: int, items: list[_Item], state: _State) -> None:
    """Read the float that caption `k` names, if one stands next to it."""
    label = state.blocks[k].label
    caption = [i for i in items if i.block == k]
    if not caption or label.startswith(LISTING):  # a listing is code, found later (#281)
        return
    box = union([i.box for i in caption])
    others = [i for i in items if i.block != k]
    if label.startswith(_ALGORITHM):
        below = _walk(box, True, others, state)
        found = below + _box_top(box, others, state, {i.id for i in below})
    else:
        found = _side(box, others, state)
    if not found:
        return
    met = sorted({state.taken[i.id] for i in found if i.id in state.taken})
    kind = BlockKind.TABLE if label.startswith(_TABLE) else BlockKind.FIGURE
    new = _Float(kind, [k])
    for m in met:
        state.floats[m].merged = True
        new.captions += state.floats[m].captions
        new.listings += state.floats[m].listings
    own = [i for i in found if i.id not in state.taken]
    new.listings += [own] if own else []
    new.captions.sort()
    state.floats.append(new)
    state.take(len(state.floats) - 1, (i for listing in new.listings for i in listing))


def _beyond(box: Box, down: bool, items: list[_Item]) -> list[_Item]:
    """The items below (or above) the box, nearest first."""
    if down:
        return sorted((i for i in items if i.box.y0 >= box.y1), key=lambda i: i.box.y0)
    return sorted((i for i in items if i.box.y1 <= box.y0), key=lambda i: -i.box.y1)


def _across(item: _Item, left: float, right: float) -> bool:
    return item.box.x0 < right and item.box.x1 > left


def _gap(box: Box | float, item: _Item, down: bool) -> float:
    # asked of the Box, since to pyright an edge typed `float` may also be an int
    edge = (box.y1 if down else box.y0) if isinstance(box, Box) else box
    return item.box.y0 - edge if down else edge - item.box.y1


def _side(box: Box, others: list[_Item], state: _State) -> list[_Item]:
    """The walk on the side the caption reads toward (nothing if nothing stands near): the
    side whose walk takes a graphic, or else the side where something stands nearer."""
    found = []
    for down in (True, False):
        walk = _walk(box, down, others, state)
        if walk:
            graphic = any(i.line is None for i in walk)
            found.append((not graphic, min(_gap(box, i, down) for i in walk), down, walk))
    return min(found, key=lambda f: f[:3])[3] if found else []


def _walk(box: Box, down: bool, others: list[_Item], state: _State) -> list[_Item]:
    """What stands across the caption (or across what was taken), from its edge outward,
    each item within `float_gap` of the last (the first within `caption_reach`). An item
    passed by because it stood beside what was taken so far is taken once the float grows
    across it, so what is taken does not hang on the order items are met in. Until a
    graphic shows how wide the float is, a line set smaller than the body text brings the
    small lines on its row: the cells of a table without rules. Between two rules of the
    same width, white up to `caption_reach` is a row's padding (chi's Table 4)."""
    reach = state.settings.caption_reach * state.body
    gap = state.settings.float_gap * state.body
    walk = _Walk(box, down, others, state)
    ahead = _beyond(box, down, others)
    for n, item in enumerate(ahead):
        if item.id in walk.seen:
            continue
        if not _across(item, walk.left, walk.right):
            walk.pass_by(item)
            continue
        white = _gap(walk.edge, item, down)
        if state.kind(item) not in _TAKE or white > reach:
            break
        if white > gap and walk.found and not _ruled(walk, ahead[n:], state):
            break
        if item.id in state.running:
            walk.step(item)
            continue
        walk.take(item)
    return walk.found


class _Walk:
    """A caption's walk so far: what it took, how far and how wide that reaches, and the
    items it passed by on either side."""

    def __init__(self, box: Box, down: bool, others: list[_Item], state: _State) -> None:
        self.down, self.state = down, state
        self.left, self.right = box.x0, box.x1
        self.edge = box.y1 if down else box.y0
        self.found: list[_Item] = []
        self.seen: set[str] = set()
        self.west: list[tuple[float, int, _Item]] = []  # passed by on the left, by -x1
        self.east: list[tuple[float, int, _Item]] = []  # passed by on the right, by x0
        self.order = itertools.count()
        # the graphics of each figure block, and the labels `paragraphs` read into it (#932)
        self.drawn: dict[int, list[_Item]] = {}
        for i in others:
            if state.blocks[i.block].kind is BlockKind.FIGURE:
                self.drawn.setdefault(i.block, []).append(i)
        small = [
            i
            for i in others
            if _small(i, state) and state.kind(i) in _TAKE and i.id not in state.running
        ]
        self.small = sorted(small, key=lambda i: i.box.y0)
        self.tops = [i.box.y0 for i in self.small]

    def pass_by(self, item: _Item) -> None:
        """Keep an item the walk passes by, beside what it took, if a float may take it."""
        if self.state.kind(item) not in _TAKE or item.id in self.state.running:
            return
        if item.box.x1 <= self.left:
            heapq.heappush(self.west, (-item.box.x1, next(self.order), item))
        else:
            heapq.heappush(self.east, (item.box.x0, next(self.order), item))

    def step(self, item: _Item) -> None:
        """Pass over a line read as running text between a gutter figure and its caption: it
        bridges the white between them, but no float takes it (#1352)."""
        self.seen.add(item.id)
        self.edge = max(self.edge, item.box.y1) if self.down else min(self.edge, item.box.y0)

    def take(self, item: _Item) -> None:
        """Take the item, the small lines on its row while no graphic shows the float's
        width, and every passed item the float grows across, until none is left."""
        todo = [item]
        while todo:
            taken = todo.pop()
            if taken.id in self.seen:
                continue
            self.seen.add(taken.id)
            self.found.append(taken)
            if self.down:
                self.edge = max(self.edge, taken.box.y1)
            else:
                self.edge = min(self.edge, taken.box.y0)
            self.left, self.right = min(self.left, taken.box.x0), max(self.right, taken.box.x1)
            if _small(taken, self.state) and all(i.line for i in self.found):
                todo += self._row(taken)
            if self.state.kind(taken) is BlockKind.FIGURE:  # the figure drawn with it, whole
                todo += self.drawn.pop(taken.block, [])
            while self.west and -self.west[0][0] > self.left:
                todo.append(heapq.heappop(self.west)[2])
            while self.east and self.east[0][0] < self.right:
                todo.append(heapq.heappop(self.east)[2])

    def _row(self, item: _Item) -> list[_Item]:
        """The small lines on the item's row not yet taken, in the item's column or in one
        that what the walk spans reaches into: a small line in the other column of a
        two-column page is no cell of a table in this one (#56)."""
        overlap = self.state.settings.row_overlap
        last = bisect.bisect_left(self.tops, item.box.y1)
        return [
            i
            for i in self.small[:last]
            if i.box.y1 > item.box.y0
            and i.id not in self.seen
            and same_row(i.box, item.box, overlap)
            and self._reaches(item, i)
        ]

    def _reaches(self, item: _Item, other: _Item) -> bool:
        """True if `other` stands in the column of `item` (a line without column edges is
        taken as one in it) or the walk's span reaches into the column `other` stands in."""
        columns = self.state.columns
        mine, theirs = columns.get(item.id), columns.get(other.id)
        if mine is None or theirs is None or mine == theirs:
            return True
        return self.left < theirs[1] and self.right > theirs[0]


def _ruled(walk: _Walk, ahead: list[_Item], state: _State) -> bool:
    """True if a rule as wide as one already taken lies ahead, with only what a float may
    take, nothing further than `caption_reach` apart, up to it: the white is inside a
    table whose rows the rules divide."""
    reach = state.settings.caption_reach * state.body
    slack = state.settings.float_gap * state.body
    down, found = walk.down, walk.found
    widths = [(i.box.x0, i.box.x1) for i in found if _is_line(i, state)]
    edge: float | None = None
    for item in (i for i in ahead if _across(i, walk.left, walk.right)):
        if state.kind(item) not in _TAKE or (edge is not None and _gap(edge, item, down) > reach):
            return False
        if _is_line(item, state) and any(
            abs(item.box.x0 - x0) <= slack and abs(item.box.x1 - x1) <= slack for x0, x1 in widths
        ):
            return True
        far = item.box.y1 if down else item.box.y0
        edge = far if edge is None else (max(edge, far) if down else min(edge, far))
    return False


def _small(item: _Item, state: _State) -> bool:
    """True for a text line set smaller than the body text."""
    smaller = (1 - state.settings.size_change) * state.body
    return item.line is not None and line_size(item.line) < smaller


def _box_top(box: Box, others: list[_Item], state: _State, below: set[str]) -> list[_Item]:
    """The line just above an algorithm's caption: the top of the algorithm's box. Not one
    a float took already, or the walk `below` the caption: a flat drawing on a flat
    caption's line stands both below and above it (#123)."""
    gap = state.settings.float_gap * state.body
    above = [i for i in _beyond(box, False, others) if _across(i, box.x0, box.x1)]
    if above and _is_line(above[0], state) and _gap(box, above[0], False) <= gap:
        return [] if above[0].id in state.taken or above[0].id in below else [above[0]]
    return []


def _is_line(item: _Item, state: _State) -> bool:
    """True for a drawing at most `line_width` thick: a rule, a frame's side, an arrow."""
    box, width = item.box, state.settings.line_width * state.body
    return item.line is None and min(box.x1 - box.x0, box.y1 - box.y0) <= width


def _groups(items: Iterable[_Item], state: _State) -> dict[int, list[_Item]]:
    """The graphics no caption took, by the block they are read in."""
    groups: dict[int, list[_Item]] = {}
    for item in items:
        if item.line is None and item.id not in state.taken:
            groups.setdefault(item.block, []).append(item)
    return groups


def _loose(
    items: list[_Item], page: Page, state: _State, actions: dict[int, str]
) -> dict[int, str]:
    """What becomes of the page's graphics no caption took: blocks to "join" a neighbour;
    the rest become figures (new floats)."""
    gap = state.settings.float_gap * state.body
    groups = {k: g for k, g in _groups(items, state).items() if k not in actions}
    plots = _plots(groups, state)
    plotted = {k for keys in plots for k in keys}
    found: dict[int, str] = {}
    # a plot of many separate markers enters the merge below as one figure, not one each
    figures = [[i for k in keys for i in groups[k]] for keys in plots]
    for k, group in groups.items():
        if k in plotted:
            continue
        if (_minor(group, state) or _banner(group, items, page, state)) and not _labelled(
            group, state
        ):
            found[k] = "join"
        else:
            figures.append(group)
    # figures this close are one; text stays as it is (it may be framed running text)
    merged: list[list[_Item]] = []
    for group in figures:
        box = _grown(union([i.box for i in group]), gap)
        near = [m for m in merged if _meets(box, union([i.box for i in m]))]
        merged = [m for m in merged if m not in near]
        merged.append([i for m in near for i in m] + group)
    for group in merged:
        if _header(group, items, state):
            found |= {i.block: "join" for i in group}
            continue
        listing = group + _labels(group, items, state)
        state.floats.append(_Float(BlockKind.FIGURE, [], [listing]))
        state.take(len(state.floats) - 1, listing)
    return found


def _banner(group: list[_Item], items: list[_Item], page: Page, state: _State) -> bool:
    """True for a banner (#1962, regMMD's page 1): a background as wide as the page, within
    `line_width` of both its edges and less than half as tall as it, with what is drawn on it
    (a journal's logo in paths) taking no text a figure would take (`_labels`). A logo is no
    figure (the truth README); text on the background alone stays text (D-840), and a plot
    drawn on such a band, which takes its own text (#1941), stays a figure. A background
    behind a whole page, as a slide has, is no banner, and a bare band, with nothing drawn on
    it, is read as before."""
    if page.width is None or page.height is None:
        return False
    slack = state.settings.line_width * state.body
    wide = [
        i
        for i in group
        if i.box.x0 <= slack
        and i.box.x1 >= page.width - slack
        and i.box.y1 - i.box.y0 < page.height / 2
    ]
    drawn = [i for i in group if i not in wide]
    if not wide or not drawn or not all(any(holds(w.box, i.box) for w in wide) for i in drawn):
        return False
    return not _labels(drawn, items, state)


def _header(group: list[_Item], items: list[_Item], state: _State) -> bool:
    """True for a logo or mark in a page's header strip (#2102, eLife's page 1): no taller
    than `header_height`, standing wholly above every text line on the page but the strip's
    own words in its row ("FEATURE ARTICLE"), which no block with a line below it reads,
    and taking no text a figure would take (`_labels`). Judged on what would be one figure,
    so a chart read in pieces between its labels is judged whole. A logo is no figure (the
    truth README); a plot or picture at a page's top that is taller, reaches into the text
    (the text wrapping beside it) or takes labels stays a figure."""
    if _labelled(group, state):
        return False
    box = union([i.box for i in group])
    if box.y1 - box.y0 > state.settings.header_height * state.body:
        return False
    lines = [i for i in items if i.line is not None]
    row = {i.id for i in lines if i.box.y0 < box.y1 and box.y0 < i.box.y1}
    below = [i for i in lines if i.id not in row]
    if any(i.box.y0 < box.y1 for i in below):
        return False
    if {i.block for i in lines if i.id in row} & {i.block for i in below}:
        return False
    return not _labels(group, items, state)


def _labels(group: list[_Item], items: list[_Item], state: _State) -> list[_Item]:
    """The text a figure no caption names takes: the labels read into its block (#932, the
    figure text's `label_items`), the lines wholly inside the box its graphics span and set
    smaller than the body text (tick and axis labels, a legend), that a float may take
    (#55), and its own text around it (`_own_text`, #1941). Of the small lines, and of its
    own text, none if a single graphic holds them all (`held_by_one`): a background or a
    frame around text, whose text stays running text however small (D-840), as the title
    on regMMD's banner does; running text in the body size is never taken."""
    box = union([i.box for i in group])
    labels = {label for i in group for label in state.labels.get(i.id, ())}
    lines = [i for i in items if i.line is not None and i.id not in state.taken]
    read = [i for i in lines if i.id in labels]
    found = [
        i
        for i in lines
        if i.id not in labels and state.kind(i) in _TAKE and _small(i, state) and holds(box, i.box)
    ]
    graphics = [g.box for g in group]
    if held_by_one(graphics, [i.box for i in found]):
        found = []
    seen = labels | {i.id for i in found}
    own = [i for i in _own_text(group, items, state) if i.id not in seen]
    if held_by_one(graphics, [i.box for i in own]):  # a banner's title on its background
        own = []
    return read + found + own


def _own_text(group: list[_Item], items: list[_Item], state: _State) -> list[_Item]:
    """A plot's own text around it, as R draws a plot with no caption (#1941): its title
    above it, its tick labels and its axes' titles beside its axes. The lines a float may
    take, set wholly in fonts the text away from every figure never uses and in no
    typewriter font (`geometry.plot_text`), lying `around` the box the plot and its axes
    span (`geometry.plot_box`, with the lines no caption took within `axis_reach`), within
    `plot_margin`, `float_gap` of slack across. A font the running text, a heading or a
    running head away from the figures is set in (`text_fonts`) is no plot's own: text in
    it beside a plot stays text."""
    if state.fonts is None:
        return []
    settings, body, fonts = state.settings, state.body, state.fonts
    drawn = [i.box for i in items if i.line is None and i.id not in state.taken]
    box = plot_box(
        union([i.box for i in group]), drawn, settings.axis_reach * body, settings.line_width * body
    )
    reach, slack = settings.plot_margin * body, settings.float_gap * body
    return [
        i
        for i in items
        if i.line is not None
        and i.id not in state.taken
        and state.kind(i) in _TAKE
        and plot_text(i.line, fonts)
        and around(box, i.box, reach, slack)
    ]


def text_fonts(
    content: Content, body: float, settings: LayoutSettings, filled: Iterable[TextLine] = ()
) -> frozenset[str]:
    """The fonts no plot's own text is set in (#1941): those of the lines that fill their
    column (`filled`, running text wherever it stands), and of the text lines set further
    than `plot_margin` from every figure (the running text's, a heading's, a running
    head's): from the box the graphics drawn together (within `figure_reach`, as the
    reading order groups them) span with their axes (`geometry.plot_box`), where they are
    more than lines or a mark (`geometry.minor`). Asked once per document, by the
    column-top rule (`figure_text`) and by this pass."""
    reach, thin = settings.plot_margin * body, settings.line_width * body
    mark, axes = settings.mark_height * body, settings.axis_reach * body
    fonts: set[str] = {font for line in filled for font in fonts_of(line)}
    for page in content.pages:
        drawn = [g.box for g in (*page.pictures, *page.drawings) if g.box]
        groups: dict[int, list[Box]] = {}
        for box, group in zip(drawn, touching(drawn, settings.figure_reach), strict=True):
            groups.setdefault(group, []).append(box)
        figures = [
            _grown(plot_box(union(boxes), drawn, axes, thin), reach)
            for boxes in groups.values()
            if not minor(boxes, mark, thin)
        ]
        for line in page.lines:
            if line.box and not any(_meets(f, line.box) for f in figures):
                fonts |= fonts_of(line)
    return frozenset(fonts)


def _labelled(group: list[_Item], state: _State) -> bool:
    """True if labels are read into the figure the graphics are drawn in (#932, the figure
    text's `label_items`). They are a figure, whatever their shape or how often they
    repeat."""
    return any(state.labels.get(i.id) for i in group)


def _plots(groups: dict[int, list[_Item]], state: _State) -> list[list[int]]:
    """The groups that make a scatter plot: groups of dots only (drawings at most
    `line_width` both ways, which count as lines), judged together when they stand within
    `float_gap` of each other, at least 3 dots spread at least `plot_size` both across and
    down (#59); the block keys of each plot. A logo of small paths stays a mark: the JOSS
    first-page logos reach 3.2 em (D-840)."""
    settings = state.settings
    width, size = settings.line_width * state.body, settings.plot_size * state.body
    dotted = [
        k
        for k, group in groups.items()
        if all(max(i.box.x1 - i.box.x0, i.box.y1 - i.box.y0) <= width for i in group)
    ]
    boxes = [union([i.box for i in groups[k]]) for k in dotted]
    clusters: dict[int, list[int]] = {}
    for k, cluster in zip(dotted, touching(boxes, settings.float_gap * state.body), strict=True):
        clusters.setdefault(cluster, []).append(k)
    found = []
    for keys in clusters.values():
        box = union([i.box for k in keys for i in groups[k]])
        dots = sum(len(groups[k]) for k in keys)
        if dots >= 3 and box.x1 - box.x0 >= size and box.y1 - box.y0 >= size:
            found.append(keys)
    return found


def _hosts(
    items: list[_Item],
    state: _State,
    actions: dict[int, str],
    read: dict[str, tuple[int, int]],
    printed: list[tuple[str, ...]],
) -> dict[int, str]:
    """The line each joining group of graphics on the page stands in, by the group's block:
    the text line on the page whose box holds the group's whole box, without slack (D-329,
    D-330); the smallest such box, on a tie the line read first (`read` gives each item's
    block and place in it). A group is judged as one (D-331). Else the printed line of
    several pieces (`printed`) whose pieces together hold it (`_printed_line`, #819). Else a
    rule read before the line it stands under (`_ruled_line`), unless a footnote follows
    it, which takes its rule (#51). Groups made furniture or figures stay as they are."""
    lines = [i for i in items if i.line is not None]
    boxes = {i.id: i.box for i in lines}
    rows = [
        (union([boxes[p] for p in row]), row) for row in printed if all(p in boxes for p in row)
    ]
    found = {}
    for k, group in _groups(items, state).items():
        if actions.get(k) != "join":
            continue
        box = union([i.box for i in group])
        holding = [i for i in lines if holds(i.box, box)]
        if holding:
            found[k] = min(holding, key=lambda i: (_area(i.box), read[i.id])).id
            continue
        last = _printed_line(box, rows, read)
        if last is not None:
            found[k] = last
            continue
        under = _ruled_line(group, box, lines, state, read)
        footnote = k + 1 < len(state.blocks) and state.blocks[k + 1].kind is BlockKind.FOOTNOTE
        if under is not None and not footnote:
            found[k] = under.id
    return found


def _printed_lines(blocks: list[Block], lines: Mapping[str, int]) -> list[tuple[str, ...]]:
    """The printed lines of two or more pieces in the blocks: the text line parts of a
    block read one after another with no line break between them (`line_starts`). `lines`
    maps each text line's id to the length of its text."""
    found = []
    for block in blocks:
        starts = line_starts(block)
        rows: dict[int, list[str]] = {}
        for part in block.parts:
            if part.item in lines:
                rows.setdefault(bisect.bisect_right(starts, part.start), []).append(part.item)
        found += [tuple(row) for row in rows.values() if len(row) > 1]
    return found


def _printed_line(
    box: Box, rows: list[tuple[Box, tuple[str, ...]]], read: dict[str, tuple[int, int]]
) -> str | None:
    """The piece read last of the printed line whose pieces together hold the box, without
    slack, as one line's box holds a mark in it (D-329): two fraction bars side by side lie
    under two numerators and over two denominators, in no single piece (liu p4, #819). The
    mark is then read where the printed line's text ends, as a mark in one piece is read
    where that piece's text ends (D-332). `rows` gives the page's printed lines of several
    pieces with their boxes; the smallest that holds the box, on a tie the one read first.
    None if no printed line holds it."""
    holding = [(_area(b), row) for b, row in rows if holds(b, box)]
    if not holding:
        return None
    _, row = min(holding, key=lambda found: (found[0], read[found[1][0]]))
    return max(row, key=lambda piece: read[piece])


def _ruled_line(
    group: list[_Item],
    box: Box,
    lines: list[_Item],
    state: _State,
    read: dict[str, tuple[int, int]],
) -> _Item | None:
    """The text line a rule stands under although it is read before it: a narrow rule under
    an indented heading starts left of the line, so it is read first and would join the
    block before (#181). The rule's top overlaps the foot of the line's box or stands at
    most `heading_rule_gap` below it, and it lies under at least half of the line's width:
    a fraction bar under a short stretch of a long line is no rule of that line (Liu p4,
    D-840). The nearest such line."""
    if not all(_is_line(i, state) for i in group):
        return None
    gap = state.settings.heading_rule_gap * state.body
    first = read[group[0].id]
    under = [
        i
        for i in lines
        if i.box.y0 < box.y0 <= i.box.y1 + gap
        and first < read[i.id]
        and min(i.box.x1, box.x1) - max(i.box.x0, box.x0) >= (i.box.x1 - i.box.x0) / 2
    ]
    return min(under, key=lambda i: (abs(box.y0 - i.box.y1), read[i.id]), default=None)


def _area(box: Box) -> float:
    return (box.x1 - box.x0) * (box.y1 - box.y0)


def _minor(group: list[_Item], state: _State) -> bool:
    """True for lines only (a rule, a frame, arrows) or a mark no taller than
    `mark_height` (an icon): `geometry.minor`, which the reading order shares (#163)."""
    settings = state.settings
    mark, width = settings.mark_height * state.body, settings.line_width * state.body
    return minor([i.box for i in group], mark, width)


def _repeated(pages: list[list[_Item]], state: _State) -> dict[int, str]:
    """The graphics no caption took whose box stands on `repeat_pages` pages (a journal's
    logo, not lines or a mark): their blocks become "furniture"."""
    drift = state.settings.head_drift * state.body
    groups = _groups((i for items in pages for i in items), state)
    boxes = {
        k: (group[0].page, union([i.box for i in group]))
        for k, group in groups.items()
        if not _minor(group, state) and not _labelled(group, state)
    }
    found = {}
    for k, (_, box) in boxes.items():
        same = {
            page
            for page, other in boxes.values()
            if all(abs(a - b) <= drift for a, b in zip(_corners(box), _corners(other), strict=True))
        }
        if len(same) >= state.settings.repeat_pages:
            found[k] = "furniture"
    return found


def _corners(box: Box) -> tuple[float, float, float, float]:
    return box.x0, box.y0, box.x1, box.y1


def _grown(box: Box, by: float) -> Box:
    return Box(box.x0 - by, box.y0 - by, box.x1 + by, box.y1 + by)


def _meets(a: Box, b: Box) -> bool:
    return a.x0 <= b.x1 and b.x0 <= a.x1 and a.y0 <= b.y1 and b.y0 <= a.y1


def _assemble(
    state: _State, actions: dict[int, str], hosts: dict[int, str]
) -> tuple[list[Block], Links]:
    """The blocks with the taken items moved into their placeholders, each placeholder
    where its first line of text was read (an algorithm's box opens above its caption, its
    lines below it), the loose graphics placed by `actions`, and those standing in a line
    (`hosts`, by their block) placed in the block that holds the line."""
    floats = {n: f for n, f in enumerate(state.floats) if not f.merged}
    anchor: dict[int, list[int]] = {}
    for n, f in floats.items():
        items = [i for listing in f.listings for i in listing]
        text = [i for i in items if i.line]  # where its text is read, else its graphics
        first = min(i.block for i in (text or items))
        anchor.setdefault(first, []).append(n)
    taken = set(state.taken)
    placeholders = {n: _placeholder(f, state.settings) for n, f in floats.items()}
    out: list[tuple[Block, str]] = []  # each block, and what to do with it
    stand: list[tuple[str, tuple[Part, ...]]] = []  # graphics standing in a line
    for k, block in enumerate(state.blocks):
        here = [(placeholders[n], "") for n in anchor.get(k, [])]
        rest = _without(block, taken, state.lines)
        first_taken = bool(block.parts) and block.parts[0].item in state.taken
        if k in hosts and rest and all(p.item not in state.lines for p in rest.parts):
            stand.append((hosts[k], rest.parts))  # placed once every block stands
            rest = None
        kept = [(rest, actions.get(k, ""))] if rest else []
        out += here + kept if first_taken else kept + here
    blocks = _stand(_place(out), stand, state.lines)
    named = {
        part.item: placeholders[n].parts[0].item
        for n, f in floats.items()
        for c in f.captions
        for part in state.blocks[c].parts
        if placeholders[n].parts
    }
    return blocks, Links(named)


def _stand(
    blocks: list[Block], stand: list[tuple[str, tuple[Part, ...]]], lines: dict[str, int]
) -> list[Block]:
    """The blocks with each group of graphics that stands in a line (`stand`: the line, the
    group's parts) in the block that holds the line, whatever its kind (D-333), read just
    after the line and after the graphics already read there, where the line's text ends
    (D-332): what `kept` makes of a graphic, so later cuts keep it with its line."""
    where = {part.item: k for k, block in enumerate(blocks) for part in block.parts}
    for host, graphics in stand:
        k = where[host]
        block = blocks[k]
        end = part_ends(block, lines)[host]
        parts = list(block.parts)
        n = next(n for n, p in enumerate(parts) if p.item == host) + 1
        while n < len(parts) and parts[n].item not in lines and parts[n].start == end:
            n += 1
        parts[n:n] = [Part(g.item, end) for g in graphics]
        blocks[k] = replace(block, parts=tuple(parts))
        where.update({g.item: k for g in graphics})
    return blocks


def _placeholder(f: _Float, settings: LayoutSettings) -> Block:
    """A float's block: each listing's lines row by row, its graphics where they are read."""
    text, parts = "", []
    for listing in f.listings:
        lines = [i.line for i in listing if i.line]
        graphics = [(i.id, i.box) for i in listing if i.line is None]
        read, more = read_rows(lines, graphics, settings)
        start = len(text) + 1 if text and read else len(text)
        # graphics read before the listing's first line stand where the text so far ends
        ids = {line.id for line in lines}
        parts += [
            Part(p.item, p.start + start if p.start or p.item in ids else len(text)) for p in more
        ]
        text += "\n" + read if text and read else read
    return Block(f.kind, text, tuple(parts))


def _without(block: Block, taken: set[str], lines: dict[str, int]) -> Block | None:
    """The block without the taken items (None if nothing is left): each kept line's text
    as found, with the break or space that stood before it."""
    rest = [part for part in block.parts if part.item not in taken]
    if len(rest) == len(block.parts):
        return block
    return kept(block, rest, lines) if rest else None


def _place(out: list[tuple[Block, str]]) -> list[Block]:
    """The blocks, with each loose graphic made furniture or joined to its neighbour: the
    footnote just after it, else the block before it, else the one after it, whatever its
    kind, so they never pass it. With no block at all to join, they stay a block of their
    own."""
    blocks: list[Block] = []
    joined: list[list[Part]] = []  # graphics joined at the end of each block, made once (#354)
    pending: list[Part] = []  # graphics to join the next block (none before them)
    for n, (block, action) in enumerate(out):
        if action == "furniture":
            head = FurnitureRole.RUNNING_HEAD
            parts = (*(Part(p.item) for p in pending), *block.parts)
            blocks.append(Block(BlockKind.FURNITURE, "", parts, role=head))
            joined.append([])
            pending = []
            continue
        if action != "join":
            if pending:
                block = replace(block, parts=(*(Part(p.item) for p in pending), *block.parts))
                pending = []
            blocks.append(block)
            joined.append([])
            continue
        after = out[n + 1][0] if n + 1 < len(out) else None
        if (after is not None and after.kind is BlockKind.FOOTNOTE) or not blocks:
            pending += block.parts
        else:
            joined[-1] += [Part(p.item, len(blocks[-1].text)) for p in block.parts]
    blocks = [
        replace(block, parts=(*block.parts, *more)) if more else block
        for block, more in zip(blocks, joined, strict=True)
    ]
    if pending:  # nothing at all to join: they stay a block of their own
        blocks.append(Block(BlockKind.FIGURE, "", tuple(Part(p.item) for p in pending)))
    return blocks
