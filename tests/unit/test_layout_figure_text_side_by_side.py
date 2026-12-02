"""The figure-text value side by side with the decision it replaces (#1550): the old
paragraph builder's search for figure text, kept here as it was, finds the same sets as
`figure_text` on every corpus page and on generated pages. It goes with the figure slots
(#1551), which remove the old decision's last trace in the builder.

The old decision (`_Old`) is the code of `paragraphs.Paragraphs` at 30256b8, unchanged but
for its constructor, which keeps only what the search set up.
"""

import itertools
from dataclasses import replace
from pathlib import Path

import pytest
from core_strategies import contents
from hypothesis import given
from test_layout_figure_text import figure_pages, units_of

from sci2audio.core import BlockKind, Box, Content
from sci2audio.extraction import extract_pdf
from sci2audio.layout.captions import opens_caption
from sci2audio.layout.figure_text import FigureText, Held, Role, Unit, figure_text
from sci2audio.layout.geometry import boxed, holds, minor, same_row
from sci2audio.layout.rows import Row, RowRules, sentence_end
from sci2audio.layout.tagged import positioned

CORPUS = Path(__file__).resolve().parents[1] / "corpus" / "papers"
PAPERS = sorted(CORPUS.glob("*.pdf"))


class _Old:
    def __init__(self, units: list[Unit], rules: RowRules) -> None:
        self.settings = rules.settings
        self.rules = rules
        self.pending: dict[int, list[Row]] = {}
        self.late: dict[int, tuple[Held, list[Row]]] = {}
        self.under: set[int] = set()
        self.labels: dict[int, list[Row]] = {}
        self.between: set[int] = set()
        self.gutter = self._gutter_figures(units)
        self.apart = self._column_tops(units)
        self.folded = {id(row) for found in self.labels.values() for row in found}

    def _gutter_figures(self, units: list[Unit]) -> set[int]:
        """The rows of figures read in a column of their own between two columns of text,
        by id: the rows in one column read right after a figure, and perhaps its caption
        read right before it (printed above it, #933), with the row read before them in a
        column to their left and the row read after them in a column to their right, all on
        one page. They are fewer than `column_items`, so `order` counts no column of text
        there, and they are the figure's labels and caption (`_figure_rows`): running text
        there is never taken out of its paragraph. After a row that ends a sentence the
        labels are read into the figure's block (`labels`, #932) and the caption rows join
        `gutter`; after a row that ends none all of them wait in `pending` (#958)."""
        found: set[int] = set()
        before: Unit | None = None  # the last unit read that is no figure
        for k, unit in enumerate(units):
            if not _figure(unit):
                before = unit
                continue
            above = self._above(units, k)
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
                and len(rows) < self.settings.column_items
            ):
                continue
            box = unit.box if isinstance(unit, Held) else None
            labels = self._figure_rows(before, above, run, box)
            if labels is None:
                continue
            if sentence_end(before):
                folded = {id(row) for row in labels}
                found |= {id(row) for row in rows if id(row) not in folded}
                self.between.add(id(unit))
                if labels:
                    self.labels[id(unit)] = labels
            else:
                self.pending[id(rows[0])] = rows
                if isinstance(unit, Held):
                    self.late[id(rows[0])] = (unit, labels)
                if box is not None and any(not self._label(r, [box], 0.0) for r in labels):
                    self.under.add(id(rows[0]))
        return found

    def _above(self, units: list[Unit], k: int) -> list[Row]:
        """The rows read right before the figure `units[k]` in one column that stands over
        it, fewer than `column_items`: its caption printed above it in a gutter (#933), if
        `_figure_rows` finds they are one. None if the rows before it stand in a column
        beside it (the figure opens its column) or are more."""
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

    def _column_tops(self, units: list[Unit]) -> set[int]:
        """The labels of each figure that opens its column, by id: the rows read right after
        it in the column under it that lie on it (`_label` with no reach). Not if the next
        row read in that column lies on it too (running text on a shaded box), a single
        graphic of it holds them all and they are set as lines of text (`_lines_of_text`: a
        background or a frame, drawn or printed as a picture, D-840, #1046), or it is lines
        or a mark only (`geometry.minor`). A graphic holding rows that are no lines of text
        is a chart, drawn as one path or printed as an image (#1017, #1043). Without this,
        the paragraph of the column before goes on in them (#932). They stay text: without a
        caption, a figure at a column's top is not told from a table with a shaded head,
        whose cells are read. A figure whose rows the gutter's rule judged
        (`_gutter_figures`) is left as that rule has it."""
        body = self.rules.body
        mark, thin = self.settings.mark_height * body, self.settings.line_width * body
        judged = self.gutter | {id(row) for rows in self.pending.values() for row in rows}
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
                if not isinstance(row, Row) or not self._label(row, [box], 0.0):
                    break
                end += 1
            labels = [u for u in units[k + 1 : end] if isinstance(u, Row)]
            rest = units[end] if end < len(units) else None
            if isinstance(rest, Row) and _column(rest) == column and _meets(rest.box, box):
                continue
            held = any(all(holds(g, r.box) for r in labels) for g in unit.graphics)
            if not held or not self._lines_of_text(labels):
                found |= {id(row) for row in labels}
        return found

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


def _figure(unit: Unit) -> bool:
    """True for a figure in the reading order (not a mark drawn in a line)."""
    return isinstance(unit, Held) and not unit.inline and unit.block.kind is BlockKind.FIGURE


def compare(units: list[Unit], rules: RowRules) -> None:
    """The old decision's sets are the value's, before any contingent run settles and
    after all have, as the old builder grew them when a run joined (`_join_gutter`)."""
    old, new = _Old(units, rules), figure_text(units, rules)
    rows = [unit for unit in units if isinstance(unit, Row)]
    assert old.gutter == ids(rows, new, set(), Role.GUTTER)
    assert old.folded == ids(rows, new, set(), Role.LABEL) == new.labelled(set())
    assert old.apart == ids(rows, new, set(), Role.COLUMN_TOP)
    figures = [unit for unit in units if isinstance(unit, Held)]
    assert old.between == {id(f) for f in figures if new.ends_paragraph(f)}
    assert {k: keys(v) for k, v in old.labels.items()} == {
        id(f): keys(new.labels_of(f, set())) for f in figures if new.labels_of(f, set())
    }
    runs = {id(r): new.run(r) for r in rows if new.run(r) is not None}
    assert {k: keys(v) for k, v in old.pending.items()} == {
        k: keys(run.rows) for k, run in runs.items() if run is not None
    }
    assert {k: (id(f), keys(v)) for k, (f, v) in old.late.items()} == {
        k: (id(run.figure), keys(run.labels)) for k, run in runs.items() if run is not None
    }
    assert old.under == {k for k, run in runs.items() if run is not None and run.holds}
    every = set(runs)
    for first, run in old.pending.items():
        _, labels = old.late.get(first, (None, []))
        folded = {id(label) for label in labels}
        old.gutter |= {id(r) for r in run if id(r) not in folded}
        if labels:
            old.folded |= folded
    assert old.gutter == ids(rows, new, every, Role.GUTTER)
    assert old.folded == ids(rows, new, every, Role.LABEL) == new.labelled(every)
    assert old.apart == ids(rows, new, every, Role.COLUMN_TOP)


def ids(rows: list[Row], text: FigureText, settled: set[int], role: Role) -> set[int]:
    return {id(row) for row in rows if text.role(row, settled) is role}


def keys(rows: tuple[Row, ...] | list[Row]) -> list[int]:
    return [id(row) for row in rows]


def compare_content(found: Content) -> None:
    if positioned(found):
        compare(*units_of(found))


@pytest.mark.parametrize("paper", PAPERS, ids=[paper.stem for paper in PAPERS])
def test_the_value_finds_the_old_sets_on_a_corpus_paper(paper: Path) -> None:
    compare_content(extract_pdf(paper))


@given(figure_pages())
def test_the_value_finds_the_old_sets_on_pages_with_figures(found: Content) -> None:
    compare_content(found)


@given(contents())
def test_the_value_finds_the_old_sets_on_generated_contents(found: Content) -> None:
    compare_content(found)
