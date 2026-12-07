"""The label check (#1547): on which rows the rules that decide what a figure's label is
disagree.

Five places in layout decide whether a row is a figure's text, each by its own criteria:

- `order`: the reading order leaves a figure's labels out when it counts a page's columns
  (`order._figure_labels`, #916): lines on a figure in an inner column, or within
  `float_gap` of it, that do not fill the column.
- `gutter`: a figure in a wide gutter reads its labels into its block (`figure_text`, #932,
  #945, #958, #1044): rows read right after it, on it or near it, and its caption.
- `column top`: rows lying on a figure that opens its column, or its own text around it
  (`geometry.plot_text`, #1941), are its labels, blocks of their own (`figure_text`, #932,
  #1043, #1046).
- `graphics`: a figure no caption names takes the lines wholly inside its graphics' box and
  set smaller than the body text (`graphics._labels`, #55), and its own text around it, set
  in fonts no text away from the figures uses (#1941), unless one graphic holds them all
  (D-840). Its own rule only: the labels the figure text reads into the figure are left
  out of its question.
- `captioned`: the column count leaves out the lines a captioned figure holds
  (`build.columns_per_page`, #238).

Each rule is asked the same question, "is this row a figure's label?", about the rows its
pass looks at, in one build of the document as the program builds it: `order` about every
line of an inner column that holds a figure, `gutter` about the rows read after (and above)
a figure in a gutter, `column top` about the rows read under a figure at a column's top
until one is neither on it nor its own text, `graphics` and `captioned` about the lines on
their figure's graphics or within `float_gap` of their box. That is `order`'s reach; the
gutter rule chains from label to label and may reach further, so a gutter label beyond it
is not asked of them. `graphics` is also asked about the lines it takes further off, a
plot's own text (#1941). A rule that judges lines answers for a row by its lines: a label,
not a label, or partly a label. `gutter` gives its final answer, a contingent run's labels
counting only where the paragraph builder settled the run as the figure's (#958); where it
finds no labels and caption among a figure's rows it declines the figure as a whole and
leaves its rows to the rules after it (`LabelAnswer.DECLINED`), which is no judgement on
any one row.
Two rules disagree on a row both were asked about where one takes it as a label and the
other does not, a declined row counting as not taken. Each row also says what the document
does with it: read into a figure's block or read as text.

A measurement for tests and `scripts/label_check.py`: nothing in the program calls it, and
it changes no output and no rule. The rules answer inside their passes, so for the length of
the build the private functions where they answer are swapped for watching ones
(`_watching`): module-level functions of `order` and `graphics`, and the figure text's
finder class. A function renamed or gone fails the check loudly. The swap is visible to the
whole process, so two checks, or a check and a build on another thread, must not run at
once. Its numbers are for the owner's ruling on which criteria win.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Iterator, Mapping, Sequence, Set
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from enum import Enum
from types import ModuleType
from typing import Any, NamedTuple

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
# the finder's methods the check overrides: renamed, the override would never be called
_WATCHED_METHODS = ("found", "_figure_rows", "_column_tops", "_label")


class LabelAnswer(Enum):
    LABEL = "a label"
    TEXT = "not a label"
    PART = "partly a label"  # some of the row's lines, by a rule that judges lines
    # the gutter rule found no labels and caption among the figure's rows: it judged none
    DECLINED = "declined the figure"

    @property
    def taken(self) -> LabelAnswer:
        """The answer as a label or not: a declined row is not taken."""
        return LabelAnswer.TEXT if self is LabelAnswer.DECLINED else self


class Reading(Enum):
    """What the document does with a row."""

    FIGURE = "in a figure block"
    TEXT = "read as text"
    PART = "partly in a figure block"


@dataclass(frozen=True)
class AskedRow:
    """A row at least one rule was asked about: its page, its text, each rule's answer
    (only the rules asked, in the order of `RULES`), and what the document does with it."""

    page: int
    text: str
    answers: Mapping[str, LabelAnswer]
    read: Reading = Reading.TEXT

    @property
    def disagrees(self) -> bool:
        return len({answer.taken for answer in self.answers.values()}) > 1

    @property
    def only_declined(self) -> bool:
        """True if the rules disagree only because the gutter rule declined the figure: the
        rules that judged the row agree."""
        judged = {a for a in self.answers.values() if a is not LabelAnswer.DECLINED}
        return self.disagrees and len(judged) == 1


class PairCount(NamedTuple):
    """Two rules on the rows both were asked about: how many, on how many they disagree, and
    on how many of those one of them is the gutter rule declining the figure."""

    asked: int
    differ: int
    declined: int = 0


@dataclass(frozen=True)
class LabelReport:
    """Every row any rule was asked about, in reading order, and the document's figures: the
    figure units of its pages in reading order that are more than lines or a mark
    (`geometry.minor`, as `order` and `column top` judge a figure), how many of them end up
    in a figure block a caption names, in one no caption names, or in no figure block (a
    loose line or mark joined to a block, furniture); and how many figure blocks a caption
    names (one may hold several units)."""

    rows: tuple[AskedRow, ...]
    figures: int = 0
    in_captioned: int = 0
    in_uncaptioned: int = 0
    in_none: int = 0
    named: int = 0

    @property
    def disagreements(self) -> tuple[AskedRow, ...]:
        return tuple(row for row in self.rows if row.disagrees)

    def pairs(self, page: int | None = None) -> dict[tuple[str, str], PairCount]:
        """For each pair of rules, in the order of `RULES`, on one page or on all."""
        found: dict[tuple[str, str], PairCount] = {}
        for first, second in itertools.combinations(RULES, 2):
            both = [
                row
                for row in self.rows
                if (page is None or row.page == page)
                and first in row.answers
                and second in row.answers
            ]
            differ = [r for r in both if r.answers[first].taken != r.answers[second].taken]
            declined = sum(
                LabelAnswer.DECLINED in (r.answers[first], r.answers[second]) for r in differ
            )
            found[(first, second)] = PairCount(len(both), len(differ), declined)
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
    blocks = {part.item: block for block in document.blocks for part in block.parts}
    asked: list[AskedRow] = []
    for row in rows:
        answers: dict[str, LabelAnswer] = {}
        for rule in RULES:
            if rule in rowed:
                if id(row) in rowed[rule]:
                    answers[rule] = rowed[rule][id(row)]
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
            asked.append(AskedRow(row.page, row.text, answers, _reading(row, blocks)))
    return LabelReport(tuple(asked), *_figures(finder, document, settings))


def _reading(row: Row, blocks: Mapping[str, Block]) -> Reading:
    shown = [p.id in blocks and blocks[p.id].kind is BlockKind.FIGURE for p in row.pieces]
    return Reading.FIGURE if all(shown) else Reading.PART if any(shown) else Reading.TEXT


def _figures(
    finder: _Recording, document: Document, settings: LayoutSettings
) -> tuple[int, int, int, int, int]:
    """The figure units more than lines or a mark; of them those in a figure block a caption
    names, in one no caption names, and in none; and the figure blocks a caption names."""
    body = finder.rules.body
    mark, thin = settings.mark_height * body, settings.line_width * body
    named = _named_figures(document)
    captioned = {part.item for block in named for part in block.parts}
    figured = {
        part.item
        for block in document.blocks
        if block.kind is BlockKind.FIGURE
        for part in block.parts
    }
    units = [
        u
        for u in finder.units
        if isinstance(u, Held)
        and not u.inline
        and u.block.kind is BlockKind.FIGURE
        and u.graphics
        and not minor(u.graphics, mark, thin)
    ]
    items = [{part.item for part in u.block.parts} for u in units]
    in_captioned = sum(bool(i & captioned) for i in items)
    in_uncaptioned = sum(bool(i & figured) and not i & captioned for i in items)
    in_none = len(units) - in_captioned - in_uncaptioned
    return len(units), in_captioned, in_uncaptioned, in_none, len(named)


def describe_labels(reports: Mapping[str, LabelReport], most: int | None = None) -> list[str]:
    """The report for the owner: the totals, each pair of rules (rows they disagree on, of
    the rows both were asked about, and of those the rows where one of them is the gutter
    rule declining the figure) over all documents and on each page, and every row the rules
    disagree on with each rule's answer and what the document does with it (the first `most`
    of them, if given)."""
    rows = [row for report in reports.values() for row in report.rows]
    wrong = [(name, row) for name, report in reports.items() for row in report.disagreements]

    def total(name: str) -> int:
        return sum(getattr(report, name) for report in reports.values())

    def count(pair: PairCount) -> str:
        declined = f" ({pair.declined} where the gutter rule declined the figure)"
        return f"{pair.differ} of {pair.asked}" + (declined if pair.declined else "")

    read = {how: sum(row.read is how for _, row in wrong) for how in Reading}
    lines = [
        f"documents: {len(reports)}",
        f"figure units on their pages (more than lines or a mark): {total('figures')}: "
        f"{total('in_captioned')} in the {total('named')} figures a caption names, "
        f"{total('in_uncaptioned')} in figures no caption names, {total('in_none')} in no "
        "figure block",
        f"rows any rule was asked about: {len(rows)}; rows the rules disagree on: {len(wrong)}, "
        f"{sum(row.only_declined for _, row in wrong)} of them only because the gutter rule "
        "declined the figure",
        "what the document does with those rows: "
        + ", ".join(f"{how.value} {n}" for how, n in read.items()),
        "rows asked per rule: "
        + ", ".join(f"{rule} {sum(rule in row.answers for row in rows)}" for rule in RULES),
        "pairs (rows they disagree on of rows both were asked about):",
    ]
    for pair in itertools.combinations(RULES, 2):
        counts = [report.pairs()[pair] for report in reports.values()]
        summed = PairCount(*(sum(c[k] for c in counts) for k in range(3)))
        lines.append(f"  {pair[0]} / {pair[1]}: {count(summed)}")
    lines.append("per document and page (pairs asked together there):")
    for name, report in reports.items():
        for page in report.pages():
            pairs = [
                f"{first} / {second} {count(pair)}"
                for (first, second), pair in report.pairs(page).items()
                if pair.asked
            ]
            if pairs:
                lines.append(f"  {name} p. {page}: " + "; ".join(pairs))
    lines.append(f"disagreements ({len(wrong)}; document, page, row, answers, what is read):")
    for name, row in wrong[:most]:
        answers = ", ".join(f"{rule}: {answer.value}" for rule, answer in row.answers.items())
        lines.append(f"  {name} p. {row.page} {row.text!r}: {answers}; {row.read.value}")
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

    def __init__(
        self, units: list[Unit], rules: RowRules, fonts: frozenset[str] | None = None
    ) -> None:
        super().__init__(units, rules, fonts)
        self.gutter_asked: list[Row] = []
        self.gutter_declined: list[Row] = []  # rows of figures it found no labels and caption in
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
        found = super()._figure_rows(before, above, run, figure)
        if found is None:
            self.gutter_declined += [*above, *run]
        return found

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
    for name in _WATCHED_METHODS:
        _needed(_Finder, name)
    figure_labels = _needed(order_module, "_figure_labels")
    labels = _needed(graphics_module, "_labels")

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
        # the rule alone: without the labels the figure text reads into the figure. Asked
        # about the lines within `float_gap` of the figure's box, `order`'s reach (a gutter
        # label chained further off is not asked of it), and about those it takes there
        # (a plot's own text around it, #1941)
        own = {i.id for i in labels(group, items, replace(state, labels={}))}
        near = _grown(union([i.box for i in group]), state.settings.float_gap * state.body)
        for i in items:
            if i.line is None or i.id in state.taken:
                continue
            if i.id in own or _meets(near, i.box):
                seen.graphics[i.id] = seen.graphics.get(i.id, False) or i.id in own
        return labels(group, items, state)

    def recording(
        units: list[Unit], rules: RowRules, fonts: frozenset[str] | None = None
    ) -> _Recording:
        finder = _Recording(units, rules, fonts)
        seen.finders.append(finder)
        return finder

    swaps: Sequence[tuple[ModuleType, str, Callable[..., object]]] = (
        (order_module, "_figure_labels", watched_figure_labels),
        (graphics_module, "_labels", watched_labels),
        (figure_module, "_Finder", recording),
    )
    kept = [(module, name, _needed(module, name)) for module, name, _ in swaps]
    try:
        for module, name, wrapped in swaps:
            setattr(module, name, wrapped)
        yield
    finally:
        for module, name, original in kept:
            setattr(module, name, original)


def _by_row(finder: _Recording, units: list[Unit]) -> dict[str, dict[int, LabelAnswer]]:
    """The answers of the rules that judge rows, by the row's id."""
    text = finder.text
    assert text is not None  # noqa: S101 (the build asked the finder for its value)
    builder = Paragraphs(units, finder.rules, text)
    builder.blocks()  # the contingent runs it settles (#958)
    labelled = text.labelled(builder.settled)
    declined = {id(row) for row in finder.gutter_declined}

    def answer(row: Row, taken: Set[int]) -> LabelAnswer:
        return LabelAnswer.LABEL if id(row) in taken else LabelAnswer.TEXT

    return {
        GUTTER: {
            id(row): LabelAnswer.DECLINED if id(row) in declined else answer(row, labelled)
            for row in finder.gutter_asked
        },
        COLUMN_TOP: {id(row): answer(row, text.apart) for row in finder.top_asked},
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


def _needed(owner: object, name: str) -> Callable[..., Any]:
    """The attribute the check watches; an error if it is gone, so the check never reports
    a rule it no longer sees."""
    found = getattr(owner, name, None)
    if not callable(found):
        raise AttributeError(f"the label check watches {name}, which is gone from {owner!r}")
    return found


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
