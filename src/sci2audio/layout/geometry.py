"""Measuring helpers that the furniture finder, the reading order and the build share."""

from __future__ import annotations

import math
import re
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from statistics import median

from sci2audio.core import Box, Content, Drawing, Page, Picture, TextLine, TextRun
from sci2audio.layout.code import monospace_line
from sci2audio.layout.settings import LayoutSettings

# an IEEE third-level heading as extraction cuts it off the front of its line (#826)
_RUN_IN_HEAD = re.compile(r"\d{1,2}\) +\S.*:")
# a reference list's label: a number or an alphanumeric key in square brackets ("[3]",
# "[Hes17]", "[ABC+20]"), as IEEEtran and alpha styles print it
_REFERENCE_LABEL = re.compile(r"\[[^\W_][\w+.\-]{0,15}\]")


def run_in_head(line: TextLine) -> bool:
    """True for a heading run into its paragraph that extraction cut off the front of its
    printed line ("1) Hardware:", #826, #963): set wholly in bold or italic, numbered "1)"
    and ending in a colon. The rest of the line is a line of its own on the same baseline,
    whose box may start a little inside this one's (glyph boxes overlap); the page prints a
    space after the colon, which extraction drops."""
    runs = [run for run in line.runs if run.text.strip()]
    emphasised = bool(runs) and all(run.bold or run.italic for run in runs)
    return emphasised and _RUN_IN_HEAD.fullmatch(line.text.strip()) is not None


def reference_label(line: TextLine) -> bool:
    """True for a piece that is a reference list's label and nothing else: IEEEtran sets
    each label in a box of its own before the entry's hanging indent, so extraction cuts
    it off the front of the entry's first line (#1949)."""
    return _REFERENCE_LABEL.fullmatch(line.text.strip()) is not None


def boxed(item: TextLine | Picture | Drawing) -> Box:
    """The item's box; layout measures only items that have one."""
    if item.box is None:
        raise ValueError(f"item {item.id!r} has no position")
    return item.box


def union(boxes: list[Box]) -> Box:
    return Box(
        min(b.x0 for b in boxes),
        min(b.y0 for b in boxes),
        max(b.x1 for b in boxes),
        max(b.y1 for b in boxes),
    )


def holds(outer: Box, inner: Box) -> bool:
    """True if the inner box lies wholly inside the outer one (edges may touch)."""
    return (
        outer.x0 <= inner.x0
        and inner.x1 <= outer.x1
        and outer.y0 <= inner.y0
        and inner.y1 <= outer.y1
    )


def held_by_one(graphics: Iterable[Box], rows: Sequence[Box]) -> bool:
    """True if one of the graphics holds every row (`holds`): text a single graphic holds
    all of may be a background or a frame around it, which is no figure's (D-840). Both the
    column-top rule (`figure_text`) and the graphics pass's own label rule (#55) ask it."""
    return any(all(holds(graphic, row) for row in rows) for graphic in graphics)


def minor(boxes: Sequence[Box], mark: float, width: float) -> bool:
    """True for graphics read as one that are lines only, each at most `width` thick (a
    rule, a frame, arrows, a fraction bar), or no taller than `mark` together (an icon): a
    loose line or mark (D-90, D-92), not a figure."""
    box = union(list(boxes))
    return box.y1 - box.y0 <= mark or all(min(b.x1 - b.x0, b.y1 - b.y0) <= width for b in boxes)


def plot_box(box: Box, drawn: Iterable[Box], reach: float, thin: float) -> Box:
    """The box a plot's graphics span (`box`) with the lines among `drawn`, each at most
    `thin` thick, that lie within `reach` of it: its axes and their ticks, which R draws
    apart from its bars (#1941)."""
    axes = [
        b
        for b in drawn
        if min(b.x1 - b.x0, b.y1 - b.y0) <= thin
        and b.x0 <= box.x1 + reach
        and box.x0 - reach <= b.x1
        and b.y0 <= box.y1 + reach
        and box.y0 - reach <= b.y1
    ]
    return union([box, *axes])


def around(box: Box, inner: Box, reach: float, slack: float) -> bool:
    """True if `inner` lies wholly within `reach` above or below the box and within its
    width, or left or right of it and within its height, `slack` across: where a plot sets
    its title, its tick labels and its axes' titles (#1941)."""
    up_down = Box(box.x0 - slack, box.y0 - reach, box.x1 + slack, box.y1 + reach)
    sideways = Box(box.x0 - reach, box.y0 - slack, box.x1 + reach, box.y1 + slack)
    return holds(up_down, inner) or holds(sideways, inner)


def fonts_of(line: TextLine) -> set[str]:
    """The fonts of the line's runs that show text."""
    return {run.font for run in line.runs if run.text.strip()}


def plot_text(line: TextLine, fonts: frozenset[str]) -> bool:
    """True if the line shows text set wholly in fonts outside `fonts`, the fonts of the
    text away from every figure (`graphics.text_fonts`), and in no typewriter font (code,
    #280): a plot's own text, as R sets it in Helvetica (#1941)."""
    own = fonts_of(line)
    return bool(own) and own.isdisjoint(fonts) and not monospace_line(line)


def same_row(a: Box, b: Box, overlap: float) -> bool:
    """True if the boxes overlap vertically by `overlap` of the lower one's height."""
    shared = min(a.y1, b.y1) - max(a.y0, b.y0)
    return shared > overlap * min(a.y1 - a.y0, b.y1 - b.y0)


class VerticalIndex:
    """Boxes looked up by height on the page, so a step that asks for each box which others
    stand beside it reads only those near it rather than every box (#62).

    The boxes are filed on shelves of like height (each a power of two apart), each shelf
    sorted by top: a box meeting a span of heights starts at most its own height above it,
    so a lookup reads on each shelf only the boxes starting within that shelf's tallest box
    above the span. A few very tall boxes then cost no more than as many short ones (#645).
    """

    def __init__(self, boxes: Sequence[Box]) -> None:
        self._boxes = list(boxes)
        filed: dict[int | None, list[int]] = {}
        for k, box in enumerate(self._boxes):
            height = box.y1 - box.y0
            filed.setdefault(math.frexp(height)[1] if height > 0 else None, []).append(k)
        self._shelves: list[tuple[list[float], list[int], float]] = []
        for members in filed.values():
            members.sort(key=lambda k: self._boxes[k].y0)
            tallest = max(self._boxes[k].y1 - self._boxes[k].y0 for k in members)
            self._shelves.append(([self._boxes[k].y0 for k in members], members, tallest))

    def _near(self, y0: float, y1: float) -> Iterator[int]:
        """Every box meeting y0 to y1, and some close to it, in no order."""
        for tops, members, tallest in self._shelves:
            # the subtractions round: a margin far above their error keeps the bounds wide
            margin = (abs(y0) + abs(y1) + tallest) * 2**-40
            low = bisect_left(tops, y0 - tallest - margin)
            yield from members[low : bisect_right(tops, y1 + margin)]

    def meeting(self, y0: float, y1: float) -> Iterator[int]:
        """The boxes (by their place in the list given) reaching from y0 to y1 or into it,
        edges touching, in no order."""
        return (
            k for k in self._near(y0, y1) if self._boxes[k].y1 >= y0 and self._boxes[k].y0 <= y1
        )

    def row_mates(self, box: Box, overlap: float) -> Iterator[int]:
        """The boxes on the box's row by `same_row`, in no order."""
        # with a negative share, `same_row` takes boxes up to that share of the lower one's
        # height apart, at most that share of this box's height
        reach = max(0.0, -overlap) * (box.y1 - box.y0) * (1 + 2**-40)
        near = self._near(box.y0 - reach, box.y1 + reach)
        return (k for k in near if same_row(box, self._boxes[k], overlap))

    def on_row(self, box: Box, overlap: float) -> bool:
        """True if any box is on the box's row by `same_row`."""
        return next(self.row_mates(box, overlap), None) is not None


def rows(lines: list[TextLine], overlap: float) -> list[list[TextLine]]:
    """Lines grouped by baseline, top to bottom, each row left to right."""
    found: list[list[TextLine]] = []
    for line in sorted((li for li in lines if li.box), key=lambda li: boxed(li).y0):
        if found and same_row(boxed(found[-1][-1]), boxed(line), overlap):
            found[-1].append(line)
        else:
            found.append([line])
    return [sorted(row, key=lambda li: boxed(li).x0) for row in found]


def text_area(lines: list[TextLine], share: float) -> tuple[float, float]:
    """Left and right edge of most of the text (`share` of the lines on each side left out)."""
    boxes = [line.box for line in lines if line.box]
    if not boxes:
        return 0.0, 0.0
    lefts = sorted(box.x0 for box in boxes)
    rights = sorted(box.x1 for box in boxes)
    cut = int(len(boxes) * share)
    return lefts[cut], rights[len(rights) - 1 - cut]


def body_size(content: Content, leaving_out: frozenset[str] = frozenset()) -> float:
    """The font size most of the text is set in, the lines whose ids are `leaving_out` not
    counted (0 if the lines counted have no sizes)."""
    sizes: Counter[float] = Counter()
    for page in content.pages:
        for line in page.lines:
            if line.id in leaving_out:
                continue
            for run in line.runs:
                sizes[run.size] += len(run.text)
    return sizes.most_common(1)[0][0] if sizes else 0.0


def letter_size(runs: Iterable[TextRun]) -> float:
    """The size most of the letters have: a footnote mark or a subscript doesn't change it
    (0 if there are no letters)."""
    letters: dict[float, int] = {}
    for run in runs:
        letters[run.size] = letters.get(run.size, 0) + len(run.text.strip())
    return max(letters, key=lambda size: letters[size]) if letters else 0.0


def separators(
    pieces: Sequence[TextLine],
    size: float,
    word_space: float,
    stack_reach: float,
    bars: Sequence[Box] = (),
    bar: float = LayoutSettings.fraction_bar,
    bar_reach: float = LayoutSettings.fraction_reach,
) -> list[str]:
    """What stands before each piece of one printed line, left to right: a space where the
    white after the letters so far (a subscript may stand under the end of the piece before
    it) is at least `word_space` em of `size`, else nothing, as the page prints a mark or a
    script set close to its neighbour. A piece that starts more than `stack_reach` em back,
    under earlier letters, is out of its place and keeps a space, so no words run together.
    A digit that starts back under a digit (a fraction 1/2 set as 1 over 2) keeps a space,
    so the two never read as one number (#128). Pieces without a position, or a
    line without sizes, keep a space (#36, D-274 to D-277). A piece after a heading run
    into its paragraph keeps the space printed after its colon (`run_in_head`, #963). A
    piece that starts under one of the `bars` drawn below the piece before it is a
    fraction's denominator under its numerator and keeps a space ("eℏ 2me", not "eℏ2me";
    #202, D-575): `bar` and `bar_reach` are `LayoutSettings.fraction_bar` and
    `fraction_reach`, in em of `size`."""
    out = [""] * min(len(pieces), 1)
    reach: float | None = None
    for k, piece in enumerate(pieces):
        if k:
            gap = None if piece.box is None or reach is None else piece.box.x0 - reach
            near = gap is not None and -stack_reach * size <= gap < word_space * size
            stacked_digits = (
                gap is not None
                and gap < 0
                and pieces[k - 1].text[-1:].isdigit()
                and piece.text[:1].isdigit()
            )
            under = near and any(
                fraction_bar(drawn, pieces[k - 1], piece, size, bar, bar_reach) for drawn in bars
            )
            apart = stacked_digits or under or run_in_head(pieces[k - 1])
            out.append("" if near and not apart else " ")
        if piece.box is not None:
            reach = piece.box.x1 if reach is None else max(reach, piece.box.x1)
    return out


def fraction_bar(
    drawn: Box, upper: TextLine, lower: TextLine, size: float, thickness: float, reach: float
) -> bool:
    """True if the drawing is a fraction bar between the end of `upper` and the start of
    `lower`: at most `thickness` em thick and three times as wide; the letters of `upper` it
    stands under (its runs, or the whole piece where runs have no box) all have their
    middles above it, the nearest of them within `reach` em of it (a superscript in the
    numerator may stand higher, #323), and the first letters of `lower` have
    their middle below it and stand within `reach` em; each overlaps it across (#202, D-575).
    The em is `size`, the printed line's letter size (`separators`), not the size of the
    fraction's own letters as in extraction, which measures the same way inside one
    extracted line (`FRACTION_BAR`, `FRACTION_REACH`)."""
    thick = drawn.y1 - drawn.y0
    if thick > thickness * size or drawn.x1 - drawn.x0 < 3 * thick:
        return False
    tops = [b for b in _letter_boxes(upper) if min(b.x1, drawn.x1) > max(b.x0, drawn.x0)]
    bottoms = _letter_boxes(lower)[:1]
    if not tops or not bottoms or min(bottoms[0].x1, drawn.x1) <= max(bottoms[0].x0, drawn.x0):
        return False
    bottom = bottoms[0]
    above = all((b.y0 + b.y1) / 2 < drawn.y0 for b in tops)
    above = above and min(drawn.y0 - b.y1 for b in tops) <= reach * size
    below = drawn.y1 < (bottom.y0 + bottom.y1) / 2 and bottom.y0 - drawn.y1 <= reach * size
    return above and below


@dataclass(frozen=True)
class Bars:
    """A page's drawings that could be fraction bars: at most `thickest` points thick and
    three times as wide, sorted by their top, so finding those that meet a printed line
    costs no more on a page of a million drawings (#185)."""

    boxes: tuple[Box, ...] = ()
    tops: tuple[float, ...] = ()
    thickest: float = 0.0

    @staticmethod
    def of(drawings: Iterable[Box], thickest: float) -> Bars:
        thin = sorted(
            (b for b in drawings if b.y1 - b.y0 <= thickest and b.x1 - b.x0 >= 3 * (b.y1 - b.y0)),
            key=lambda b: b.y0,
        )
        return Bars(tuple(thin), tuple(b.y0 for b in thin), thickest)

    def meeting(self, box: Box) -> tuple[Box, ...]:
        """The bars that overlap or touch the box."""
        near = self.boxes[
            bisect_left(self.tops, box.y0 - self.thickest) : bisect_right(self.tops, box.y1)
        ]
        return tuple(b for b in near if b.x0 <= box.x1 and box.x0 <= b.x1 and b.y1 >= box.y0)


def page_bars(page: Page, settings: LayoutSettings) -> Bars:
    """The page's possible fraction bars: no thicker than `fraction_bar` em of its largest
    letters (#202)."""
    largest = max((run.size for line in page.lines for run in line.runs), default=0.0)
    return Bars.of((d.box for d in page.drawings), settings.fraction_bar * largest)


def _letter_boxes(piece: TextLine) -> list[Box]:
    """The boxes of the piece's runs that hold letters, in order; the piece's own box when
    its runs have none (no boxes at all for a piece without a position)."""
    boxes = [run.box for run in piece.runs if run.box is not None and run.text.strip()]
    return boxes or ([piece.box] if piece.box is not None else [])


def line_size(line: TextLine) -> float:
    """The size of a line's letters (the middle run size, by runs)."""
    return median(run.size for run in line.runs)
