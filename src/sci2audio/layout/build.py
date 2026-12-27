"""Turn the extracted `Content` into the reading `Document` (D-63, Issue #21)."""

from __future__ import annotations

from statistics import median

from sci2audio.core import (
    Block,
    BlockKind,
    Box,
    Content,
    Document,
    FurnitureRole,
    Page,
    Part,
    TextLine,
)
from sci2audio.layout.captions import find_captions
from sci2audio.layout.code import body_text, find_code
from sci2audio.layout.figure_text import Held, Unit, figure_text
from sci2audio.layout.footnotes import find_footnotes
from sci2audio.layout.formulas import find_formulas
from sci2audio.layout.furniture import (
    PAGE_NUMBER,
    SIDEBAR,
    edges,
    find_furniture,
    head_labels,
    journal_fields,
    page_label,
)
from sci2audio.layout.geometry import body_size, boxed, holds, page_bars, text_area, union
from sci2audio.layout.graphics import find_graphics, link_captions, text_fonts
from sci2audio.layout.headings import find_headings
from sci2audio.layout.inline_code import tag_inline_code
from sci2audio.layout.language import choose_language
from sci2audio.layout.lists import find_lists
from sci2audio.layout.order import Element, PageOrder, by_rows, figures, reading_order
from sci2audio.layout.paragraphs import (
    Paragraphs,
    inline_mark,
    make_row,
    rows_of,
    split_cells,
)
from sci2audio.layout.rows import Row, row_rules
from sci2audio.layout.settings import LayoutSettings
from sci2audio.layout.split import read_rows
from sci2audio.layout.tagged import build_tagged, positioned
from sci2audio.layout.title import printed_title


def build_document(content: Content, settings: LayoutSettings | None = None) -> Document:
    """The content in reading order as paragraphs, placeholders and furniture.

    Each page is read on its own: the furniture at its top edge first (running heads), then
    the text and figures in reading order, then the rest of its furniture (page numbers at
    the foot, footers, side stamps, a sidebar). Items without a position follow in the order
    the file stores them. Which of the text lines are a figure's text is decided next
    (`figure_text`), and the others are then joined into paragraphs, which may run on across
    columns and pages (`paragraphs`).

    A document none of whose items has a position (EPUB, Markdown, text) is read from its
    tags instead (`tagged`, D-405).
    """
    settings = settings or LayoutSettings()
    if not positioned(content):
        return build_tagged(content, settings)
    layout = _Layout(content, settings)
    units = [unit for page in content.pages for unit in layout.units(page)]
    rows = [unit for unit in units if isinstance(unit, Row)]
    rules = row_rules(rows, settings, layout.body)
    filled = [piece for row in rows if rules.runs_on(row) for piece in row.pieces]
    fonts = text_fonts(content, layout.size, settings, filled)  # no plot's own text is in them
    text = figure_text(units, rules, fonts)
    builder = Paragraphs(units, rules, text)
    blocks = builder.blocks()
    figure_labels = text.label_items(units, builder.settled)
    blocks = find_footnotes(blocks, content, layout.size, settings)
    columns = {
        piece.id: (unit.left, unit.right)
        for unit in units
        if isinstance(unit, Row)
        for piece in unit.pieces
    }
    captioned = find_captions(blocks, content, layout.body, columns, settings)
    running = text.running_items(units)
    blocks, links = find_graphics(
        captioned, content, layout.size, settings, figure_labels, columns, running, fonts
    )
    named = set(links.named.values())
    blocks = find_formulas(blocks, content, columns, named, layout.size, settings)
    blocks = find_lists(blocks, content, layout.body)
    blocks = _in_page_order(blocks, content)
    blocks, sections = find_headings(blocks, content, layout.size, settings, columns)
    blocks = link_captions(blocks, links)
    blocks, sections = find_code(blocks, sections, content, layout.body)
    title = printed_title(content, blocks, sections, layout.size, settings)
    language, source, guess = choose_language(content, settings)
    page_labels = tuple(layout.label(page) for page in content.pages)
    return Document(
        content=tag_inline_code(blocks, content, layout.body),  # typewriter words in prose (#879)
        language=language,
        blocks=tuple(blocks),
        sections=sections,
        page_labels=page_labels,
        language_source=source,
        language_guess=guess,
        title=title,
    )


def columns_per_page(
    content: Content, settings: LayoutSettings | None = None, *, nested: bool = False
) -> list[int]:
    """How many columns of text each page is set in (a sidebar doesn't count).

    A page whose text all stands in one half of a two-column document, as on a last page
    that ends in the left column, follows the document's columns. Text inside a figure that
    a caption names (a diagram's labels) is read with the page but not counted: the page is
    read again, once captions and figures are known (#238).

    With `nested`, a page column cut again into columns inside it (#32) counts as the
    columns found in it, as `PageOrder.nested` gives them (#866).
    """
    settings = settings or LayoutSettings()
    doc = build_document(content, settings)
    # a captioned figure's lines are left out (#238). An uncaptioned figure holds lines too
    # (its labels, #55, #932), which count but for those the reading order leaves out itself
    # (`order._figure_labels`, #916); a table's cells are judged as before (`_filled`)
    named = [doc.blocks[b.describes] for b in doc.blocks if b.describes is not None]
    uncounted = frozenset(
        part.item for block in named if block.kind is BlockKind.FIGURE for part in block.parts
    )
    layout = _Layout(content, settings)
    readings = [layout.read(page, uncounted)[0] for page in content.pages]
    found = [reading.columns for reading in readings]
    if 2 in found:
        found = [
            2 if count == 1 and layout.in_one_half(page) else count
            for count, page in zip(found, content.pages, strict=True)
        ]
    if nested:
        return [max(count, r.nested) for count, r in zip(found, readings, strict=True)]
    return found


def _in_page_order(blocks: list[Block], content: Content) -> list[Block]:
    """The blocks with each one read after a block from a later page moved back to just
    after the nearest earlier block from its page or before (D-434, #196).

    What met a paragraph while it was open waits until it ends (`paragraphs`), even when
    the paragraph runs on to the next page. A later step may cut that paragraph again (a
    formula, a list): the waiting blocks then follow the piece that starts on their page,
    not the piece from the next page. Blocks already in page order stay where they are.
    """
    items = content.items()
    out: list[tuple[int, Block]] = []
    for block in blocks:
        # a block without items has nothing to place it by: it stays where it is read
        last = out[-1][0] if out else 1
        page = items[block.parts[0].item][0].number if block.parts else last
        k = len(out)
        while k and out[k - 1][0] > page:
            k -= 1
        out.insert(k, (page, block))
    return [block for _, block in out]


class _Layout:
    """What layout knows about the whole document while it reads one page after another."""

    def __init__(self, content: Content, settings: LayoutSettings) -> None:
        self.settings = settings
        self.bands = edges(content, settings)  # one answer for every furniture rule (D-504)
        self.furniture = find_furniture(content, settings, self.bands)
        self.head_labels = head_labels(content, self.furniture, settings)
        self.size = body_size(content) or settings.body_size
        self.first = content.pages[0].number if content.pages else None
        lines = [
            line
            for page in content.pages
            for line in page.lines
            if line.box and line.id not in self.furniture
        ]
        self.left, self.right = text_area(lines, settings.text_share)
        self.body = body_text(lines)  # one judgement of code for every step (#794)

    def read(
        self, page: Page, uncounted: frozenset[str] = frozenset()
    ) -> tuple[PageOrder, dict[str, FurnitureRole]]:
        """The page's text and figures in reading order, and its furniture. Lines whose ids
        are `uncounted` are read but not counted for the page's columns (#238)."""
        lines = [line for line in page.lines if line.box and line.id not in self.furniture]
        own = self._sidebar(lines)  # a JOSS sidebar's DOI and dates keep the role `sidebar`
        if page.number == self.first:
            own |= journal_fields([line for line in lines if line.id not in own])
        body = [Element(boxed(line), line) for line in lines if line.id not in own]
        body += figures([*page.pictures, *page.drawings], self.settings.figure_reach)
        # the text area found over the document may leave out a short column of this page
        boxes = [e.box for e in body if e.line]
        spread = max(b.x1 for b in boxes) - min(b.x0 for b in boxes) if boxes else 0.0
        width = max(self.right - self.left, spread) or (page.width or 0.0)
        reading = reading_order(body, width, self.size, self.settings, uncounted)
        return reading, self.furniture | own

    def label(self, page: Page) -> str:
        """The page label the page prints in its page number, else in its running head
        (#535), else the one its file states (#41), or "" if there is none. What the page
        prints wins: it is what a reader sees and cites, and a table may be stale."""
        numbers = [li for li in page.lines if self.furniture.get(li.id) == PAGE_NUMBER]
        if numbers:
            return page_label(numbers[0].text)
        return self.head_labels.get(page.number) or page.stated_label.strip()

    def in_one_half(self, page: Page) -> bool:
        """True if nearly all the page's text lies in one half of the text area."""
        middle = (self.left + self.right) / 2
        slack = self.settings.one_half_slack * (self.right - self.left)  # a table may reach
        boxes = [line.box for line in page.lines if line.box and line.id not in self.furniture]
        left = sum(box.x1 <= middle + slack for box in boxes)
        right = sum(box.x0 >= middle - slack for box in boxes)
        return bool(boxes) and max(left, right) >= self.settings.one_half * len(boxes)

    def units(self, page: Page) -> list[Unit]:
        """The page's printed lines of text, figures and furniture, in reading order."""
        reading, furniture = self.read(page)
        edges = self._edges(reading)
        edge = [Element(line.box, line) for line in page.lines if line.box and line.id in furniture]
        top = [e for e in edge if self.bands.band(e.box, page) == "top"]
        taken = {id(e) for e in top}
        overlap, settings = self.settings.row_overlap, self.settings
        units: list[Unit] = [Held(_block(e, furniture, settings)) for e in by_rows(top, overlap)]
        bars = page_bars(page, self.settings)
        rows = rows_of(reading.ordered, edges, self.settings, self.size, bars)
        lines = [union([e.box for e in row]) for row in rows if row[0].line is not None]
        for group in split_cells(rows, edges, self.settings):
            if group[0].line is None:
                units += [
                    Held(
                        _block(e, furniture, settings),
                        page.number,
                        self._inline(e, lines),
                        e.box,
                        tuple(boxed(g) for g in e.graphics),
                    )
                    for e in group
                ]
            else:
                column = edges[id(group[0])]
                units.append(make_row(group, column, page.number, self.settings, bars, self.size))
        rest = by_rows([e for e in edge if id(e) not in taken], overlap)
        units += [Held(_block(e, furniture, settings)) for e in rest]
        # items without a position: a line is a paragraph of its own, a graphic a figure
        units += [
            Held(Block(BlockKind.PARAGRAPH, li.text, (Part(li.id),)))
            for li in page.lines
            if not li.box
        ]
        loose = [g for g in (*page.pictures, *page.drawings) if not g.box]
        units += [Held(Block(BlockKind.FIGURE, "", (Part(g.id),))) for g in loose]
        return units

    def _inline(self, element: Element, lines: list[Box]) -> bool:
        """True for a loose line or mark drawn inside a printed line (`lines`, their boxes)
        of its page: the paragraph that line is read in goes on past it (#163, D-439)."""
        return inline_mark(element, self.size, self.settings) and any(
            holds(line, element.box) for line in lines
        )

    def _edges(self, reading: PageOrder) -> dict[int, tuple[float, float]]:
        """The left and right edge of the column each element is read in.

        Each band finds its own gutters, so one column's edges differ a little from band to
        band: edges this close to a column's edges found before are that column's. Elements
        read across the page take the text area's edges, unless they lie inside one column
        the page has elsewhere (a band too short to find its columns in).
        """
        reach = self.settings.column_snap * self.size
        columns: list[tuple[float, float]] = []

        def snapped(left: float, right: float) -> tuple[float, float]:
            for column in columns:
                if abs(column[0] - left) <= reach and abs(column[1] - right) <= reach:
                    return column
            columns.append((left, right))
            return columns[-1]

        found: dict[int, tuple[float, float]] = {}
        for key, (left, right) in reading.sides.items():
            found[key] = snapped(
                self.left if left is None else left, self.right if right is None else right
            )
        for element in reading.ordered:
            if id(element) in found:
                continue
            box = element.box
            inside = [c for c in columns if c[0] - reach <= box.x0 and box.x1 <= c[1] + reach]
            found[id(element)] = inside[0] if len(inside) == 1 else snapped(self.left, self.right)
        # a gutter may begin inside a column's longest lines (it allows a few to cross it):
        # the column reaches as far as a share of its lines do
        spread = {}
        for column in columns:
            members = [e.box for e in reading.ordered if e.line and found[id(e)] == column]
            if members:
                k = int(len(members) * self.settings.column_spread)
                lefts = sorted(box.x0 for box in members)
                rights = sorted((box.x1 for box in members), reverse=True)
                spread[column] = (min(column[0], lefts[k]), max(column[1], rights[k]))
        return {key: spread.get(column, column) for key, column in found.items()}

    def _sidebar(self, lines: list[TextLine]) -> dict[str, FurnitureRole]:
        """Lines beside the document's text area, in smaller letters (the JOSS metadata)."""
        beside = [
            line
            for line in lines
            if line.box and (line.box.x1 <= self.left or line.box.x0 >= self.right)
        ]
        sizes = [run.size for line in beside for run in line.runs]
        if len(beside) < self.settings.column_items or median(sizes) >= self.size:
            return {}
        return {line.id: SIDEBAR for line in beside}


def _block(
    element: Element, furniture: dict[str, FurnitureRole], settings: LayoutSettings
) -> Block:
    if element.lines:  # a formula read across the page (#34)
        text, parts = read_rows(list(element.lines), [], settings)
        return Block(BlockKind.FORMULA, text, tuple(parts))
    if element.line:
        role = furniture.get(element.line.id)
        kind = BlockKind.FURNITURE if role else BlockKind.PARAGRAPH
        return Block(kind, element.line.text, (Part(element.line.id),), role=role)
    return Block(BlockKind.FIGURE, "", tuple(Part(g.id) for g in element.graphics))
