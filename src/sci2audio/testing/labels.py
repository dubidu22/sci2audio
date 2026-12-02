"""The label check (#1547): on which rows the rules that decide what a figure's label is
disagree.

Five places in layout decide whether a row is a figure's text, each by its own criteria:

- `order`: the reading order leaves a figure's labels out when it counts a page's columns
  (`order._figure_labels`, #916): lines on a figure in an inner column, or within
  `float_gap` of it, that do not fill the column.
- `gutter`: a figure in a wide gutter reads its labels into its block (`figure_text`, #932,
  #945, #958, #1044): rows read right after it, on it or near it, and its caption.
- `column top`: rows lying on a figure that opens its column are its labels, blocks of their
  own (`figure_text`, #932, #1043, #1046).
- `graphics`: a figure no caption names takes the lines wholly inside its graphics' box and
  set smaller than the body text (`graphics._labels`, #55), unless one graphic holds them
  all (D-840). Its own rule only: the labels the figure text reads into the figure are left
  out of its question.
- `captioned`: the column count leaves out the lines a captioned figure holds
  (`build.columns_per_page`, #238).

Each rule is asked the same question, "is this row a figure's label?", about the rows its
pass looks at, in one build of the document as the program builds it: `order` about every
line of an inner column that holds a figure, `gutter` about the rows read after (and above)
a figure in a gutter, `column top` about the rows read under a figure at a column's top
until one does not lie on it, `graphics` and `captioned` about the lines on their figure or
within `float_gap` of it. A rule that judges lines answers for a row by its lines: a label,
not a label, or partly a label. `gutter` gives its final answer, a contingent run's labels
counting only where the paragraph builder settled the run as the figure's (#958). Two rules
disagree on a row both were asked about where their answers differ.

A measurement for tests and `scripts/label_check.py`: nothing in the program calls it, and
it changes no output and no rule. The rules answer inside their passes, so for the length of
the build the private functions where they answer are wrapped (`_watching`); a renamed one
fails the check loudly. Its numbers are for the owner's ruling on which criteria win.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from enum import Enum
from types import ModuleType

from sci2audio.core import Block, BlockKind, Box, Content, Document
from sci2audio.layout import LayoutSettings, build_document
from sci2audio.layout import figure_text as figure_module
from sci2audio.layout import graphics as graphics_module
from sci2audio.layout import order as order_module
from sci2audio.layout.figure_text import FigureText, Held, Unit, _Finder
from sci2audio.layout.geometry import body_size, minor, union
from sci2audio.layout.graphics import _Item, _State
from sci2audio.layout.order import Element
from sci2audio.layout.paragraphs import Paragraphs
from sci2audio.layout.rows import Row, RowRules

ORDER, GUTTER, COLUMN_TOP, GRAPHICS, CAPTIONED = (
    "order",
    "gutter",
    "column top",
    "graphics",
    "captioned",
)
RULES = (ORDER, GUTTER, COLUMN_TOP, GRAPHICS, CAPTIONED)


class LabelAnswer(Enum):
    LABEL = "a label"
    TEXT = "not a label"
    PART = "partly a label"  # some of the row's lines, by a rule that judges lines


@dataclass(frozen=True)
class AskedRow:
    """A row at least one rule was asked about: its page, its text, and each rule's answer
    (only the rules asked, in the order of `RULES`)."""

    page: int
    text: str
    answers: Mapping[str, LabelAnswer]

    @property
    def disagrees(self) -> bool:
        return len(set(self.answers.values())) > 1


@dataclass(frozen=True)
class LabelReport:
    """Every row any rule was asked about, in reading order; how many figures the
    document's pages hold, drawn or printed as pictures, that are more than lines or a mark
    (`geometry.minor`, as `order` and `column top` judge a figure); and how many figures a
    caption names."""

    rows: tuple[AskedRow, ...]
    figures: int = 0
    captioned: int = 0

    @property
    def disagreements(self) -> tuple[AskedRow, ...]:
        return tuple(row for row in self.rows if row.disagrees)

    def pairs(self, page: int | None = None) -> dict[tuple[str, str], tuple[int, int]]:
        """For each pair of rules, in the order of `RULES`: the rows both were asked about and
        the rows they disagree on, on one page or on all."""
        found: dict[tuple[str, str], tuple[int, int]] = {}
        for first, second in itertools.combinations(RULES, 2):
            both = [
                row
                for row in self.rows
                if (page is None or row.page == page)
                and first in row.answers
                and second in row.answers
            ]
            differ = sum(row.answers[first] != row.answers[second] for row in both)
            found[(first, second)] = (len(both), differ)
        return found

    def pages(self) -> list[int]:
        return sorted({row.page for row in self.rows})


def label_check(content: Content, settings: LayoutSettings | None = None) -> LabelReport:
    """Each label rule's answer for each row it is asked about, in one build of the content
    as the program builds it. A document read from its tags (EPUB, Markdown, text) has no
    figures on a page: nothing is asked."""
    settings = settings or LayoutSettings()
    seen = _Seen()
    with _watching(seen):
        document = build_document(content, settings)
    if not seen.finders:
        return LabelReport(())
    (finder,) = seen.finders
    units = finder.units
    rows = [unit for unit in units if isinstance(unit, Row)]
    lines = _by_line(seen, document, content, settings)
    rowed = _by_row(finder, units)
    asked: list[AskedRow] = []
    for row in rows:
        answers: dict[str, LabelAnswer] = {}
        for rule in RULES:
            if rule in rowed:
                if id(row) in rowed[rule]:
                    answers[rule] = LabelAnswer.LABEL if rowed[rule][id(row)] else LabelAnswer.TEXT
                continue
            judged = [lines[rule][p.id] for p in row.pieces if p.id in lines[rule]]
            if judged:
                answers[rule] = (
                    LabelAnswer.LABEL
                    if all(judged)
                    else LabelAnswer.PART
                    if any(judged)
                    else LabelAnswer.TEXT
                )
        if answers:
            asked.append(AskedRow(row.page, row.text, answers))
    body = finder.rules.body
    mark, thin = settings.mark_height * body, settings.line_width * body
    figures = sum(
        isinstance(u, Held)
        and not u.inline
        and u.block.kind is BlockKind.FIGURE
        and bool(u.graphics)
        and not minor(u.graphics, mark, thin)
        for u in units
    )
    return LabelReport(tuple(asked), figures, len(_named_figures(document)))


def describe_labels(reports: Mapping[str, LabelReport], most: int | None = None) -> list[str]:
    """The report for the owner: the totals, each pair of rules (rows they disagree on, of
    the rows both were asked about) over all documents and on each page, and every row the
    rules disagree on with each rule's answer (the first `most` of them, if given)."""
    rows = [row for report in reports.values() for row in report.rows]
    wrong = [(name, row) for name, report in reports.items() for row in report.disagreements]
    lines = [
        f"documents: {len(reports)}; figures on their pages (more than lines or a mark): "
        f"{sum(r.figures for r in reports.values())}, figures a caption names: "
        f"{sum(r.captioned for r in reports.values())}",
        f"rows any rule was asked about: {len(rows)}; rows the rules disagree on: {len(wrong)}",
        "rows asked per rule: "
        + ", ".join(f"{rule} {sum(rule in row.answers for row in rows)}" for rule in RULES),
        "pairs (rows they disagree on of rows both were asked about):",
    ]
    for first, second in itertools.combinations(RULES, 2):
        both = sum(r.pairs()[(first, second)][0] for r in reports.values())
        differ = sum(r.pairs()[(first, second)][1] for r in reports.values())
        lines.append(f"  {first} / {second}: {differ} of {both}")
    lines.append("per document and page (pairs asked together there):")
    for name, report in reports.items():
        for page in report.pages():
            pairs = [
                f"{first} / {second} {differ} of {both}"
                for (first, second), (both, differ) in report.pairs(page).items()
                if both
            ]
            if pairs:
                lines.append(f"  {name} p. {page}: " + "; ".join(pairs))
    lines.append(f"disagreements ({len(wrong)}; document, page, row, answers):")
    for name, row in wrong[:most]:
        answers = ", ".join(f"{rule}: {answer.value}" for rule, answer in row.answers.items())
        lines.append(f"  {name} p. {row.page} {row.text!r}: {answers}")
    if most is not None and len(wrong) > most:
        lines.append(f"  ... and {len(wrong) - most} more")
    return lines


@dataclass
class _Seen:
    """What the wrapped rules answered during one build."""

    order: dict[str, bool] = field(default_factory=dict)  # line id: a label
    graphics: dict[str, bool] = field(default_factory=dict)
    finders: list[_Recording] = field(default_factory=list)


class _Recording(_Finder):
    """The figure text's finder, noting the rows each of its two label rules looks at."""

    def __init__(self, units: list[Unit], rules: RowRules) -> None:
        super().__init__(units, rules)
        self.gutter_asked: list[Row] = []
        self.top_asked: list[Row] = []
        self.text: FigureText | None = None
        self._tops = False

    def found(self) -> FigureText:
        self.text = super().found()
        return self.text

    def _figure_rows(
        self, before: Row, above: list[Row], run: list[Row], figure: Box | None
    ) -> list[Row] | None:
        self.gutter_asked += [*above, *run]
        return super()._figure_rows(before, above, run, figure)

    def _column_tops(self, gutter: set[int]) -> set[int]:
        self._tops = True
        try:
            return super()._column_tops(gutter)
        finally:
            self._tops = False

    def _label(self, row: Row, near: list[Box], reach: float) -> bool:
        if self._tops:  # only the scan down a column-top figure's column asks it there
            self.top_asked.append(row)
        return super()._label(row, near, reach)


@contextmanager
def _watching(seen: _Seen) -> Iterator[None]:
    """For the length of the block, the rules' private functions noting their answers in
    `seen`; each is the program's own, called as the program calls it."""
    figure_labels = order_module._figure_labels
    labels = graphics_module._labels

    def watched_figure_labels(
        column: list[Element], size: float, settings: LayoutSettings
    ) -> set[int] | None:
        found = figure_labels(column, size, settings)
        if found is not None:
            for e in column:
                if e.line is not None:
                    seen.order[e.line.id] = seen.order.get(e.line.id, False) or id(e) in found
        return found

    def watched_labels(group: list[_Item], items: list[_Item], state: _State) -> list[_Item]:
        # the rule alone: without the labels the figure text reads into the figure
        own = {i.id for i in labels(group, items, replace(state, labels={}))}
        near = _grown(union([i.box for i in group]), state.settings.float_gap * state.body)
        for i in items:
            if i.line is not None and i.id not in state.taken and _meets(near, i.box):
                seen.graphics[i.id] = seen.graphics.get(i.id, False) or i.id in own
        return labels(group, items, state)

    def recording(units: list[Unit], rules: RowRules) -> _Recording:
        finder = _Recording(units, rules)
        seen.finders.append(finder)
        return finder

    swaps: Sequence[tuple[ModuleType, str, Callable[..., object]]] = (
        (order_module, "_figure_labels", watched_figure_labels),
        (graphics_module, "_labels", watched_labels),
        (figure_module, "_Finder", recording),
    )
    kept = [(module, name, getattr(module, name)) for module, name, _ in swaps]
    try:
        for module, name, wrapped in swaps:
            setattr(module, name, wrapped)
        yield
    finally:
        for module, name, original in kept:
            setattr(module, name, original)


def _by_row(finder: _Recording, units: list[Unit]) -> dict[str, dict[int, bool]]:
    """The answers of the rules that judge rows, by the row's id: a label or not."""
    text = finder.text
    assert text is not None  # noqa: S101 (the build asked the finder for its value)
    builder = Paragraphs(units, finder.rules, text)
    builder.blocks()  # the contingent runs it settles (#958)
    labelled = text.labelled(builder.settled)
    return {
        GUTTER: {id(row): id(row) in labelled for row in finder.gutter_asked},
        COLUMN_TOP: {id(row): id(row) in text.apart for row in finder.top_asked},
    }


def _by_line(
    seen: _Seen, document: Document, content: Content, settings: LayoutSettings
) -> dict[str, dict[str, bool]]:
    """The answers of the rules that judge lines, by the line's id: a label or not."""
    return {
        ORDER: seen.order,
        GRAPHICS: seen.graphics,
        CAPTIONED: _captioned(document, content, settings),
    }


def _captioned(document: Document, content: Content, settings: LayoutSettings) -> dict[str, bool]:
    """The lines a captioned figure holds (a label), and the other lines on its graphics or
    within `float_gap` of them (not one), as the column count leaves them out (#238)."""
    reach = settings.float_gap * (body_size(content) or settings.body_size)
    graphics = {
        g.id: (page.number, g.box)
        for page in content.pages
        for g in (*page.pictures, *page.drawings)
        if g.box
    }
    found: dict[str, bool] = {}
    for block in _named_figures(document):
        held = {part.item for part in block.parts}
        drawn: dict[int, list[Box]] = {}
        for item in held & graphics.keys():
            number, box = graphics[item]
            drawn.setdefault(number, []).append(box)
        for page in content.pages:
            near = _grown(union(drawn[page.number]), reach) if page.number in drawn else None
            for line in page.lines:
                if line.id in held or (near and line.box and _meets(near, line.box)):
                    found[line.id] = found.get(line.id, False) or line.id in held
    return found


def _named_figures(document: Document) -> list[Block]:
    """The figures a caption names, as `build.columns_per_page` finds them (two captions may
    name one, D-89)."""
    named = {b.describes for b in document.blocks if b.describes is not None}
    return [
        document.blocks[k] for k in sorted(named) if document.blocks[k].kind is BlockKind.FIGURE
    ]


def _grown(box: Box, by: float) -> Box:
    return Box(box.x0 - by, box.y0 - by, box.x1 + by, box.y1 + by)


def _meets(a: Box, b: Box) -> bool:
    return a.x0 < b.x1 and b.x0 < a.x1 and a.y0 < b.y1 and b.y0 < a.y1
