"""Figure text: which rows are a figure's text and which are running text (#1548).

Decided once over the stream of units before any row is joined, so the paragraph builder
(`paragraphs.Paragraphs`) only joins running text. Every row has one role (`Role`).

A figure in a wide gutter is read as a column of its own between two columns of text (#873,
#938): the rows read in that column right after it, if they are its labels (on it or close
by it, #945; a row of ticks may span it, #933) and caption (under them, or above the figure
and read before it, #933) and no running text, interrupt a paragraph and never go on with
one, nor set one aside (#905); the paragraph open there ends at the figure, its labels are
read into its block (#932) and its caption is a block of its own. If the row before the
figure ends no sentence (an abbreviation's full stop ends none), its labels must lie on it,
and its rows are the figure's only where the paragraph read before them would not be set
aside to go on after them (#958): they are a contingent run (`Contingent`), whose role the
paragraph builder's answer settles when it reaches the run; its labels are then read into
its block all the same (#1017). A row of ticks just under it (pieces wide apart, within
`float_gap`) and the axis's name under them are its labels too, whether or not the
paragraph would be set aside: no sentence's line looks so, and they are read into its block
between the columns, the paragraph ending there, unless its last line ends in a word or
range split over the break, which the figure then follows (#1044). Rows under it that are
not its labels (a lone row just under it after a row that ends no sentence) stay running
text, and the caption under them is still its own block, whatever that row ends in: read as
running text, it filled its column and went on in the next one (#1352). No caption's walk to
its float takes those rows (`FigureText.running_items`).

The rows lying on a figure at a column's top (its labels, set in any size), and the rows
of a plot's own text around it (`geometry.plot_text`, as the graphics pass takes them,
#1941), neither go on with a paragraph nor it with them: they may interrupt it, and are read
as blocks of their own after the figure (#932). Gutter figures are judged first: a figure
whose rows the gutter's rule judged is left as that rule has it.

The value holds no state of the paragraph builder: what a contingent run is depends on the
runs settled so far, which the builder passes in.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterable, Mapping, Set
from dataclasses import dataclass, replace
from enum import Enum
from types import MappingProxyType
from typing import TypeGuard

from sci2audio.core import Block, BlockKind, Box
from sci2audio.layout.captions import opens_caption
from sci2audio.layout.geometry import around, boxed, held_by_one, minor, plot_text, same_row
from sci2audio.layout.rows import Row, RowRules, sentence_end


@dataclass(frozen=True)
class Held:
    """A block that is not joined with others (a figure, furniture, a line without a
    position), in its place in the reading order, and the page it is printed on if known."""

    block: Block
    page: int | None = None
    # a loose line or mark drawn in a printed line: it waits for the open paragraph without
    # counting as a figure, so the paragraph reads as it would without it (#163, D-439)
    inline: bool = False
    box: Box | None = None  # where a figure is drawn: its labels lie on it or by it (#945)
    # each of its graphics' boxes: one that holds all the text on it, set as lines of text,
    # is a background (D-840, #1043)
    graphics: tuple[Box, ...] = ()


Unit = Row | Held


class Role(Enum):
    """What a row is to the paragraph builder."""

    RUNNING = "running text"  # joined into paragraphs
    GUTTER = "a gutter figure's text"  # a block of its own between the columns (a caption)
    LABEL = "a label"  # read into its figure's block (#932)
    COLUMN_TOP = "a column-top label"  # lies on a figure at a column's top (#932)


@dataclass(frozen=True, eq=False)
class Contingent:
    """A gutter figure's rows read after a row that ends no sentence (#958): whether they
    are its text is settled when the paragraph builder reaches the first of them."""

    rows: tuple[Row, ...]
    figure: Held
    labels: tuple[Row, ...]  # read into the figure's block if the run is its text (#1017)
    # ticks under the figure, not on it: its text whatever the builder answers (#1044)
    holds: bool

    def joins(self, sets_aside: bool) -> bool:
        """True if the run is the figure's text, given whether its first row, read as any
        other, would set the open paragraph aside (`sets_aside`): set aside, the paragraph
        would go on after the rows, which as the figure's would move its end before them
        (#958). Ticks under the figure are its text all the same (#1044)."""
        return self.holds or not sets_aside

    def ends_paragraph(self, split: bool) -> bool:
        """True if the paragraph open where the run joins ends at the figure, given whether
        its last row ends in a word or range split over the break (`split`, `hyphen_end`):
        the figure then waits for it with its ticks in its block (#61, #1044). Waiting for
        the paragraph, ticks under the figure were read wherever it ended, in the middle of
        the next column; and labels on it end the paragraph as after a sentence end (#1017)."""
        return not (self.holds and split)


class FigureText:
    """Which rows are a figure's text (`figure_text`): each row's role, the labels read into
    each figure's block, the gutter figures the open paragraph ends at, and the contingent
    runs. All by id, and asked in constant time. `settled` is always the ids of the first
    rows of the contingent runs that are their figure's text so far."""

    def __init__(
        self,
        gutter: Set[int],
        labels: Mapping[int, tuple[Row, ...]],
        between: Set[int],
        apart: Set[int],
        contingent: Mapping[int, Contingent],
        running: Set[int] = frozenset(),
    ) -> None:
        self.gutter = frozenset(gutter)  # a gutter figure's text that is no label (a caption)
        # read into a figure's block, by the figure's id
        self.labels: Mapping[int, tuple[Row, ...]] = MappingProxyType(dict(labels))
        self.between = frozenset(between)  # gutter figures read between two paragraphs
        self.apart = frozenset(apart)  # the labels of figures at a column's top
        # by the id of the run's first row
        self.contingent: Mapping[int, Contingent] = MappingProxyType(dict(contingent))
        # running text between a gutter figure and its caption, which no caption takes
        self.running = frozenset(running)
        self._folded = frozenset(id(row) for rows in labels.values() for row in rows)
        self._runs = {id(row): first for first, run in contingent.items() for row in run.rows}
        self._figures = {id(run.figure): first for first, run in contingent.items()}
        # `labels_of` finds a figure's run by the figure: a second run would hide the first
        assert len(self._figures) == len(contingent)  # noqa: S101 (the finder makes one)
        self._run_labels = frozenset(
            id(label) for run in contingent.values() for label in run.labels
        )

    def role(self, row: Row, settled: Set[int]) -> Role:
        """The row's role."""
        key = id(row)
        if key in self._folded:
            return Role.LABEL
        if key in self.gutter:
            return Role.GUTTER
        if key in self.apart:
            return Role.COLUMN_TOP
        if self._runs.get(key) in settled:
            return Role.LABEL if key in self._run_labels else Role.GUTTER
        return Role.RUNNING

    def separated(self, last: Row, next_row: Row, settled: Set[int]) -> bool:
        """True if their roles part the two rows, whatever else they share: a gutter figure's
        text and anything else (#905), a gutter figure's rows and its caption (#933), a
        column-top label and anything else (#932)."""
        upper, lower = self.role(last, settled), self.role(next_row, settled)
        if (upper is Role.GUTTER) != (lower is Role.GUTTER):
            return True
        if lower is Role.GUTTER and opens_caption(next_row.pieces[0]):
            return True
        return (upper is Role.COLUMN_TOP) != (lower is Role.COLUMN_TOP)

    def run(self, row: Row) -> Contingent | None:
        """The contingent run that starts at the row, if one does."""
        return self.contingent.get(id(row))

    def labels_of(self, figure: Held, settled: Set[int]) -> tuple[Row, ...]:
        """The rows read into the figure's block."""
        found = self.labels.get(id(figure))
        if found is not None:
            return found
        first = self._figures.get(id(figure))
        return self.contingent[first].labels if first is not None and first in settled else ()

    def label_items(self, units: Iterable[Unit], settled: Set[int]) -> dict[str, tuple[str, ...]]:
        """The items of the rows read into each figure's block among the units (`labels_of`,
        its rows' pieces in the order the block reads them), by the item of each of its
        graphics; a figure with no labels is left out. `settled` is every run settled once
        the builder has read every row (`Paragraphs.settled`). The graphics pass reads a
        figure's labels here, not from the lines its block holds (#1552)."""
        found: dict[str, tuple[str, ...]] = {}
        for unit in units:
            if not isinstance(unit, Held):
                continue
            labels = self.labels_of(unit, settled)
            if labels:
                items = tuple(piece.id for row in labels for piece in row.pieces)
                found |= {part.item: items for part in unit.block.parts}
        return found

    def running_items(self, units: Iterable[Unit]) -> frozenset[str]:
        """The items of the rows read as running text between a gutter figure and its
        caption (`_Finder._caption_under`): the caption's walk to its float takes none of
        them, since a FIGURE block is skipped and they may be a sentence's line (#1352,
        #1353)."""
        return frozenset(
            piece.id
            for unit in units
            if isinstance(unit, Row) and id(unit) in self.running
            for piece in unit.pieces
        )

    def between_paragraphs(self, figure: Held) -> bool:
        """True if the figure is read between two paragraphs, the one open where it is read
        ending at it: a gutter figure after a row that ends a sentence, as it would at its
        labels (#905, #932)."""
        return id(figure) in self.between

    def labelled(self, settled: Set[int]) -> set[int]:
        """The ids of the rows read into a figure's block."""
        found = set(self._folded)
        for first in settled:
            found |= {id(label) for label in self.contingent[first].labels}
        return found


def figure_text(
    units: list[Unit], rules: RowRules, fonts: frozenset[str] | None = None
) -> FigureText:
    """Which of the units' rows are a figure's text: two scans of the units, the gutter
    figures' first (`_Finder`). `fonts` are the fonts of the text away from every figure
    (`graphics.text_fonts`), which a plot's own text is never set in (#1941); without them
    no row is taken for a plot's own."""
    return _Finder(units, rules, fonts).found()


class _Finder:
    def __init__(
        self, units: list[Unit], rules: RowRules, fonts: frozenset[str] | None = None
    ) -> None:
        self.units = units
        self.rules = rules
        self.fonts = fonts
        self.settings = rules.settings
        self.labels: dict[int, tuple[Row, ...]] = {}
        self.between: set[int] = set()
        self.contingent: dict[int, Contingent] = {}
        self.running: set[int] = set()

    def found(self) -> FigureText:
        gutter = self._gutter_figures()
        apart = self._column_tops(gutter)
        return FigureText(gutter, self.labels, self.between, apart, self.contingent, self.running)

    def _gutter_figures(self) -> set[int]:
        """The rows of figures read in a column of their own between two columns of text,
        by id: the rows in one column read right after a figure, and perhaps its caption
        read right before it (printed above it, #933), with the row read before them in a
        column to their left and the row read after them in a column to their right, all on
        one page. They stand on fewer printed lines than `column_items` (`_printed_lines`:
        ticks split into rows of their own count by their lines, #1353), so `order` counts
        no column of text there, and they are the figure's labels and caption
        (`_figure_rows`): running text there is never taken out of its paragraph. After a
        row that ends a sentence the labels are read into the figure's block (`labels`,
        #932) and the caption rows are returned; after a row that ends none all of them are
        a contingent run (#958). If rows that are not its labels stand between the figure
        and its caption, the caption rows are returned and the rows between stay running
        text (`_caption_under`, #1352)."""
        units = self.units
        found: set[int] = set()
        before: Unit | None = None  # the last unit read that is no figure
        for k, unit in enumerate(units):
            if not _figure(unit):
                before = unit
                continue
            above = self._above(k)
            if above:
                before = units[k - len(above) - 1] if k > len(above) else None
            first = units[k + 1] if k + 1 < len(units) else None
            column = _column(above[0]) if above else _column(first)
            end = k + 1  # each row is in one run at most: the scan stays linear
            while end < len(units) and column is not None and _column(units[end]) == column:
                end += 1
            run = [u for u in units[k + 1 : end] if isinstance(u, Row)]
            after = units[end] if end < len(units) else None
            rows = above + run
            if not rows or not isinstance(before, Row) or not isinstance(after, Row):
                continue
            if not (
                before.page == rows[0].page == after.page
                and before.right <= rows[0].left
                and rows[0].right <= after.left
                and self._printed_lines(rows) < self.settings.column_items
            ):
                continue
            box = unit.box
            labels = self._figure_rows(before, above, run, box)
            if labels is None:
                caption = [] if above else self._caption_under(run)
                if caption:
                    found |= {id(row) for row in caption}
                    self.running |= {id(row) for row in run[: len(run) - len(caption)]}
                continue
            if sentence_end(before):
                folded = {id(row) for row in labels}
                found |= {id(row) for row in rows if id(row) not in folded}
                self.between.add(id(unit))
                if labels:
                    self.labels[id(unit)] = tuple(labels)
            else:
                under = box is not None and any(not self._label(r, [box], 0.0) for r in labels)
                self.contingent[id(rows[0])] = Contingent(tuple(rows), unit, tuple(labels), under)
        return found

    def _printed_lines(self, rows: list[Row]) -> int:
        """How many printed lines the rows, read in order, stand on: pieces of one line with
        white lined up with the line above or below come as rows of their own
        (`split_cells`), as a plot's ticks do, and a line split so is one line of a figure
        as much as one left whole (#1353)."""
        overlap = self.settings.row_overlap
        return sum(
            k == 0 or not same_row(rows[k - 1].box, row.box, overlap) for k, row in enumerate(rows)
        )

    def _caption_under(self, run: list[Row]) -> list[Row]:
        """The figure's caption under rows that are not its labels (`_figure_rows`): the rows
        from the first in the run that opens a caption, if the rest go on with it in its
        style (`RowRules.continues`), else none. The rows before it stay running text (a
        lone row just under the figure after a row that ends no sentence, #1353; a row
        further off than `float_gap`), but the caption is the figure's text whatever the row
        before the figure ends in: read as running text, it fills its column and went on in
        the next one, which was then read as a caption or skipped (#1352). Its rows are read
        as a block of their own either way, so they are no contingent run."""
        for k, row in enumerate(run):
            if opens_caption(row.pieces[0]):
                caption = run[k:]
                rules = self.rules
                fits = all(rules.continues(caption[:n], caption[n]) for n in range(1, len(caption)))
                return caption if fits else []
        return []

    def _above(self, k: int) -> list[Row]:
        """The rows read right before the figure `units[k]` in one column that stands over
        it, fewer than `column_items`: its caption printed above it in a gutter (#933), if
        `_figure_rows` finds they are one. None if the rows before it stand in a column
        beside it (the figure opens its column) or are more."""
        units = self.units
        unit = units[k]
        box = unit.box if isinstance(unit, Held) else None
        last = units[k - 1] if k else None
        if box is None or not isinstance(last, Row) or not _spans(last, box):
            return []
        column = _column(last)
        start = k - 1
        while start > 0 and _column(units[start - 1]) == column:
            start -= 1
            if k - start >= self.settings.column_items:
                return []
        return [u for u in units[start:k] if isinstance(u, Row)]

    def _figure_rows(
        self, before: Row, above: list[Row], run: list[Row], figure: Box | None
    ) -> list[Row] | None:
        """The figure's labels if the rows are its labels and its caption and nothing else,
        else None. The labels are rows read after the figure, the caption the rows above it
        (`above`) or else the rows after the labels. A label does not fill its column,
        unless its pieces stand apart as a plot's ticks do (`RowRules.ticks`), and lies on
        the figure or within `float_gap` of it or of the label before it, as a plot's ticks
        and its axis's name do: running text under a figure stands further off (#945).
        Ragged lines that go on with a sentence start in any case and after any last
        character (a German noun, a name, "im Jahr 2023"), so if the row read before the
        figure ends no sentence (`sentence_end`), each label must lie on the figure itself
        (#958), or be a row of ticks (`_tick_line`) within `float_gap` of it, or lie within
        `float_gap` of such a row (its axis's name): pieces wide apart are no sentence's
        line (#1044). The caption is a row that opens one and the rows that go on with it
        in their style (`RowRules.continues`)."""
        ended = sentence_end(before)
        gap = self.settings.float_gap * self.rules.body
        near = [figure] if figure is not None else []
        ticks: list[Box] = []  # the rows of ticks among the labels, after a row ending none
        labels = 0
        while labels < len(run):
            row = run[labels]
            if ended:
                if not self._label(row, near, gap):
                    break
                near.append(row.box)
            elif self._tick_line(run, row) and self._label(row, near + ticks, gap):
                ticks.append(row.box)
            elif not (self._label(row, near, 0.0) or self._label(row, ticks, gap)):
                break
            labels += 1
        caption = run[labels:]
        if above:
            if caption:
                return None
            caption = above
        elif not caption:
            return run if labels else None
        # the figure-free rule: which rows are a figure's is what is being found here
        named = opens_caption(caption[0].pieces[0]) and all(
            self.rules.continues(caption[:n], caption[n]) for n in range(1, len(caption))
        )
        return run[:labels] if named else None

    def _column_tops(self, gutter: set[int]) -> set[int]:
        """The labels of each figure that opens its column, by id: the rows read right after
        it in the column under it that lie on it (`_label` with no reach). Not if the next
        row read in that column lies on it too (running text on a shaded box), a single
        graphic of it holds them all (`held_by_one`) and they are set as lines of text
        (`_lines_of_text`: a background or a frame, drawn or printed as a picture, D-840,
        #1046), or it is lines or a mark only (`geometry.minor`). A graphic holding rows that
        are no lines of text is a chart, drawn as one path or printed as an image (#1017,
        #1043). Without this, the paragraph of the column before goes on in them (#932). They
        stay text: without a caption, a figure at a column's top is not told from a table
        with a shaded head, whose cells are read. A figure whose rows the gutter's rule
        judged (`_gutter_figures`) is left as that rule has it."""
        units = self.units
        body = self.rules.body
        mark, thin = self.settings.mark_height * body, self.settings.line_width * body
        judged = gutter | {id(row) for run in self.contingent.values() for row in run.rows}
        found: set[int] = set()
        last: Row | None = None  # the last row read
        for k, unit in enumerate(units):
            if isinstance(unit, Row):
                last = unit
                continue
            first = units[k + 1] if k + 1 < len(units) else None
            if (
                not _figure(unit)
                or unit.box is None
                or id(unit) in self.between
                or not unit.graphics
                or minor(unit.graphics, mark, thin)
                or last is None
                or not isinstance(first, Row)
                or id(first) in judged
                or _column(first) == _column(last)
                or not _spans(first, unit.box)
            ):
                continue
            box, column, end = unit.box, _column(first), k + 1
            while end < len(units) and _column(units[end]) == column:
                row = units[end]
                if not isinstance(row, Row) or not (
                    self._label(row, [box], 0.0) or self._plot_text(row, box)
                ):
                    break
                end += 1
            labels = [u for u in units[k + 1 : end] if isinstance(u, Row)]
            rest = units[end] if end < len(units) else None
            if isinstance(rest, Row) and _column(rest) == column and _meets(rest.box, box):
                continue
            held = held_by_one(unit.graphics, [row.box for row in labels])
            if not held or not self._lines_of_text(labels):
                found |= {id(row) for row in labels}
        return found

    def _plot_text(self, row: Row, box: Box) -> bool:
        """True if the row is the plot's own text around it, as the graphics pass takes it
        (#1941): every piece set in fonts of its own (`geometry.plot_text`), the row lying
        `around` the figure within `plot_margin`, `float_gap` of slack across. The tick
        labels and axis title R sets left of a plot at a page's top lie beside it, not on
        it."""
        if self.fonts is None or not all(plot_text(p, self.fonts) for p in row.pieces):
            return False
        body = self.rules.body
        return around(
            box, row.box, self.settings.plot_margin * body, self.settings.float_gap * body
        )

    def _lines_of_text(self, rows: list[Row]) -> bool:
        """True if the rows are set as lines of text, as on a shaded box: no row is a plot's
        ticks (`RowRules.ticks`), and each stands right under the one before at the line
        spacing (`RowRules.stacked`), starting where it starts or an indent further in or
        out. A chart's labels stand where their bars and axes are: pieces wide apart in one
        row, or rows further apart than lines of text are (#1043). Whether the graphic is a
        drawing or a picture tells nothing: a shaded box may be printed as an image (#1046)."""
        rules = self.rules
        reach = self.settings.indent * rules.body
        return not any(rules.ticks(row) for row in rows) and all(
            rules.stacked(upper, lower) and abs(lower.box.x0 - upper.box.x0) <= reach
            for upper, lower in itertools.pairwise(rows)
        )

    def _label(self, row: Row, near: list[Box], reach: float) -> bool:
        """True if the row may be a label (`_figure_rows`): it does not fill its column,
        unless its pieces stand apart as ticks do (`RowRules.ticks`), opens no caption, and
        lies within `reach` of one of the boxes `near`."""
        rules = self.rules
        if (rules.runs_on(row) and not rules.ticks(row)) or opens_caption(row.pieces[0]):
            return False
        box = row.box
        return any(
            box.x0 < b.x1 + reach
            and b.x0 - reach < box.x1
            and box.y0 < b.y1 + reach
            and b.y0 - reach < box.y1
            for b in near
        )

    def _tick_line(self, rows: list[Row], row: Row) -> bool:
        """True if the pieces of the rows on the row's line (`same_row`) are a plot's ticks
        (`RowRules.ticks`): ticks under a figure may stand in line with the next row's, and
        come as rows of their own (`split_cells`)."""
        line = [r for r in rows if same_row(r.box, row.box, self.settings.row_overlap)]
        pieces = sorted((piece for r in line for piece in r.pieces), key=lambda p: boxed(p).x0)
        return self.rules.ticks(replace(row, pieces=tuple(pieces)))


def _column(unit: Unit | None) -> tuple[int, float, float] | None:
    """The page and the column's edges of a row (None for anything else)."""
    return (unit.page, unit.left, unit.right) if isinstance(unit, Row) else None


def _spans(row: Row, box: Box) -> bool:
    """True if the row's column reaches across part of the box."""
    return row.left < box.x1 and box.x0 < row.right


def _meets(a: Box, b: Box) -> bool:
    return a.x0 < b.x1 and b.x0 < a.x1 and a.y0 < b.y1 and b.y0 < a.y1


def _figure(unit: Unit) -> TypeGuard[Held]:
    """True for a figure in the reading order (not a mark drawn in a line)."""
    return isinstance(unit, Held) and not unit.inline and unit.block.kind is BlockKind.FIGURE
