"""The blocks the paragraph builder emits on pages with a figure, pinned as the builder
emitted them before figures were emitted as slots (#1551): a characterisation over pages
that reach every branch of the figure text (#1548), so that filling a figure once at the
end, in place of swapping a block already emitted, provably changes nothing.

The pages are those of `test_layout`, as `test_layout_figure_text.figure_pages` draws them,
taken here as a fixed grid: a gutter figure with and without labels, its caption under or
above it, ticks on it, a row far under it; ticks under it, with the axis's name and a
caption or not; a chart at a column's top, drawn or a picture; a figure atop a middle
column; a gutter figure with its labels and an uncaptioned chart on one page, where a label
read into the wrong figure shows (#1552). The left column ends in a sentence, inside one,
in an abbreviation or in a word split over the break, so contingent runs, with and without
labels, join their figure and would set the paragraph aside, hold (ticks under it) and do
not, and settle while their figure waits for the open paragraph or before it is read (its
caption above it).

Each block is pinned as its kind and its items, a line by its text and a graphic by its id;
consecutive lines of a column ("L0" to "L29") are written as a range.
"""

import re
from collections.abc import Callable
from dataclasses import replace

import pytest
from test_layout import (
    bar_chart,
    chart_labels,
    content,
    gutter_labels,
    gutter_page,
    line,
    middle_figure_page,
    ticks_page,
)
from test_layout_figure_text import label_items_of, units_of

from sci2audio.core import Block, Box, Content, Drawing, Picture
from sci2audio.layout.figure_text import figure_text
from sci2audio.layout.paragraphs import Paragraphs

ENDS = {
    "stop": "L29.",
    "on": "L29",
    "comma": "L29,",
    "abbreviation": "L29 z. B.",
    "split": "the measure-",
}


def _gutter(middle: Callable[[], list]) -> Callable[[str], Content]:
    return lambda end: gutter_page(end, middle())[0]


def _spots(places: list[tuple[int, int]], caption: int | None = None) -> Callable[[], list]:
    def middle() -> list:
        found = [line(f"lab{k}", x, y, x + 16) for k, (x, y) in enumerate(places)]
        if caption is not None:
            found.append(line("Figure 1: a thing", 240, caption, 356))
        return found

    return middle


def _caption(y: int, x1: float = 356) -> list:
    return [line("Figure 1: a thing", 240, y, x1)]


def _ticks_on_it() -> list:
    """A row of ticks on the drawing, set in from the gutter's edge (#966)."""
    return [line(t, 244 + 28 * k, 200, 258 + 28 * k) for k, t in enumerate(("x", "10", "time"))]


def _ticks(gap: float, x0: float, captioned: bool, name: bool) -> Callable[[str], Content]:
    return lambda end: ticks_page(end, gap, x0, captioned, name)[0]


def _middle(gap: float, rows: int) -> Callable[[str], Content]:
    return lambda end: middle_figure_page(end, ("Measurement", "and so on"), gap, rows)[0]


def _column_top(labels: str, drawn: bool) -> Callable[[str], Content]:
    def page(end: str) -> Content:
        left = [line(end if k == 29 else f"L{k}", 70, 80 + 14 * k, 290) for k in range(30)]
        right = [line(f"R{k}", 306, 214 + 14 * k, 526) for k in range(20)]
        rows = (
            chart_labels(310)
            if labels == "chart"
            else [line(f"lab{k}", x, y, x + 16) for k, (x, y) in enumerate([(322, 90), (380, 136)])]
        )
        if drawn:
            return content(left + right + rows, drawings=bar_chart(310))
        picture = Picture("chart", Box(310, 84, 520, 197))
        return content(left + right + rows, pictures=(picture,))

    return page


def _two_figures(bars: bool) -> Callable[[str], Content]:
    """The #895 page with its labels, and under the right column an uncaptioned chart with
    three small labels inside it (#55): its axes, with three bars or alone (lines only, which
    join the block before them unless they hold labels). Two figures on one page, so a label
    read into the wrong one shows (#1552)."""

    def page(end: str) -> Content:
        found = gutter_page(end, gutter_labels())[0]
        small = [line(f"c{k}", 400 + 40 * k, 560 + 20 * (k % 2), 416 + 40 * k, 8) for k in range(3)]
        axes = (
            Drawing("axis-x", Box(380, 620, 520, 621)),
            Drawing("axis-y", Box(380, 520, 381, 621)),
        )
        drawn = tuple(
            Drawing(f"bar{k}", Box(390 + 40 * k, 540 + 10 * k, 410 + 40 * k, 620)) for k in range(3)
        )
        (first,) = found.pages
        lines, drawings = (
            first.lines + tuple(small),
            first.drawings + axes + (drawn if bars else ()),
        )
        return replace(found, pages=(replace(first, lines=lines, drawings=drawings),))

    return page


PAGES: dict[str, Callable[[str], Content]] = {
    "gutter-labels": _gutter(gutter_labels),
    "gutter-labels-caption-under": _gutter(lambda: [*gutter_labels(), *_caption(280)]),
    "gutter-caption-above-labels": _gutter(lambda: [*_caption(170), *gutter_labels()]),
    "gutter-caption-above": _gutter(lambda: _caption(170)),
    "gutter-caption-under": _gutter(lambda: _caption(280)),
    "gutter-short-caption-under": _gutter(lambda: _caption(280, 310)),
    "gutter-ticks-on-it": _gutter(_ticks_on_it),
    "gutter-ticks-on-it-caption": _gutter(lambda: [*_ticks_on_it(), *_caption(280)]),
    "gutter-labels-row-far-under": _gutter(
        lambda: [*gutter_labels(), line("under it", 240, 300, 300)]
    ),
    "gutter-spots": _gutter(_spots([(250, 150), (300, 262)])),
    "gutter-spots-caption": _gutter(_spots([(238, 196), (330, 248), (260, 274)], 280)),
    "gutter-near-spots-caption": _gutter(_spots([(244, 200), (290, 210)], 280)),
    "ticks-2-244": _ticks(2.0, 244.0, False, False),
    "ticks-2-244-name-caption": _ticks(2.0, 244.0, True, True),
    "ticks-2-240-caption": _ticks(2.0, 240.0, True, False),
    "ticks-9-240-name": _ticks(9.0, 240.0, False, True),
    "ticks-9-244-caption": _ticks(9.0, 244.0, True, False),
    "ticks-14-244": _ticks(14.0, 244.0, False, False),
    "ticks-14-240-name-caption": _ticks(14.0, 240.0, True, True),
    "column-top-chart-drawn": _column_top("chart", True),
    "column-top-chart-picture": _column_top("chart", False),
    "column-top-spots-drawn": _column_top("spots", True),
    "middle-4-1": _middle(4.0, 1),
    "middle-4-4": _middle(4.0, 4),
    "middle-11-2": _middle(11.0, 2),
    "middle-14-4": _middle(14.0, 4),
    "two-figures": _two_figures(True),
    "two-figures-axes": _two_figures(False),
}

# by page, then by the ends (`ENDS`) the page's blocks are the same for; the left column's
# last line, which ends in the end's text, is written END
PINNED: dict[str, dict[str, tuple[str, ...]]] = {
    "gutter-labels": {
        "stop on comma abbreviation split": (
            "par L0-L28 END",
            "fig fig lab0 lab2 lab4 lab1 lab3 lab5",
            "par R0-R28 R29.",
        ),
    },
    "gutter-labels-caption-under": {
        "stop on comma abbreviation split": (
            "par L0-L28 END",
            "fig fig lab0 lab2 lab4 lab1 lab3 lab5",
            "par Figure 1: a thing",
            "par R0-R28 R29.",
        ),
    },
    "gutter-caption-above-labels": {
        "stop on comma abbreviation split": (
            "par L0-L28 END",
            "par Figure 1: a thing",
            "fig fig lab0 lab2 lab4 lab1 lab3 lab5",
            "par R0-R28 R29.",
        ),
    },
    "gutter-caption-above": {
        "stop on comma abbreviation split": (
            "par L0-L28 END",
            "par Figure 1: a thing",
            "fig fig",
            "par R0-R28 R29.",
        ),
    },
    "gutter-caption-under": {
        "stop on comma abbreviation split": (
            "par L0-L28 END",
            "fig fig",
            "par Figure 1: a thing",
            "par R0-R28 R29.",
        ),
    },
    "gutter-short-caption-under": {
        "stop": (
            "par L0-L28 END",
            "fig fig",
            "par Figure 1: a thing",
            "par R0-R28 R29.",
        ),
        "on comma abbreviation split": (
            "par L0-L28 END R0-R28 R29.",
            "fig fig",
            "par Figure 1: a thing",
        ),
    },
    "gutter-ticks-on-it": {
        "stop split": ("par L0-L28 END", "fig fig x 10 time", "par R0-R28 R29."),
        "on comma abbreviation": ("par L0-L28 END R0-R28 R29.", "fig fig", "par x 10 time"),
    },
    "gutter-ticks-on-it-caption": {
        "stop on comma abbreviation split": (
            "par L0-L28 END",
            "fig fig x 10 time",
            "par Figure 1: a thing",
            "par R0-R28 R29.",
        ),
    },
    "gutter-labels-row-far-under": {
        "stop": (
            "par L0-L28 END",
            "fig fig",
            "par lab0 lab2 lab4",
            "par lab1 lab3 lab5",
            "par under it",
            "par R0-R28 R29.",
        ),
        "on comma abbreviation split": (
            "par L0-L28 END R0-R28 R29.",
            "fig fig",
            "par lab0 lab2 lab4",
            "par lab1 lab3 lab5",
            "par under it",
        ),
    },
    "gutter-spots": {
        "stop on comma abbreviation split": (
            "par L0-L28 END lab0",
            "fig fig",
            "par lab1",
            "par R0-R28 R29.",
        ),
    },
    "gutter-spots-caption": {
        "stop": (
            "par L0-L28 END",
            "fig fig",
            "par lab0",
            "par lab1",
            "par lab2",
            "par Figure 1: a thing",
            "par R0-R28 R29.",
        ),
        "on comma abbreviation split": (
            "par L0-L28 END R0-R28 R29.",
            "fig fig",
            "par lab0",
            "par lab1",
            "par lab2",
            "par Figure 1: a thing",
        ),
    },
    "gutter-near-spots-caption": {
        "stop on comma abbreviation split": (
            "par L0-L28 END",
            "fig fig lab0-lab1",
            "par Figure 1: a thing",
            "par R0-R28 R29.",
        ),
    },
    "ticks-2-244": {
        "stop on comma abbreviation": (
            "par L0-L28 END",
            "fig fig x 10 time",
            "par R0-R4 R5.",
            "par R6-R28 R29.",
        ),
        "split": ("par L0-L28 END R0-R4 R5.", "fig fig x 10 time", "par R6-R28 R29."),
    },
    "ticks-2-244-name-caption": {
        "stop on comma abbreviation split": (
            "par L0-L28 END",
            "fig fig x 10 time time (s)",
            "par Figure 1: a thing",
            "par R0-R4 R5.",
            "par R6-R28 R29.",
        ),
    },
    "ticks-2-240-caption": {
        "stop on comma abbreviation split": (
            "par L0-L28 END",
            "fig fig x 10 time",
            "par Figure 1: a thing",
            "par R0-R4 R5.",
            "par R6-R28 R29.",
        ),
    },
    "ticks-9-240-name": {
        "stop on comma abbreviation": (
            "par L0-L28 END",
            "fig fig x 10 time time (s)",
            "par R0-R4 R5.",
            "par R6-R28 R29.",
        ),
        "split": ("par L0-L28 END R0-R4 R5.", "fig fig x 10 time time (s)", "par R6-R28 R29."),
    },
    "ticks-9-244-caption": {
        "stop on comma abbreviation split": (
            "par L0-L28 END",
            "fig fig x 10 time",
            "par Figure 1: a thing",
            "par R0-R4 R5.",
            "par R6-R28 R29.",
        ),
    },
    "ticks-14-244": {
        "stop": (
            "par L0-L28 END",
            "fig fig",
            "par x 10 time",
            "par R0-R4 R5.",
            "par R6-R28 R29.",
        ),
        "on comma abbreviation": (
            "par L0-L28 END R0-R4 R5.",
            "fig fig",
            "par x 10 time",
            "par R6-R28 R29.",
        ),
        "split": ("par L0-L28 END x 10 time", "fig fig", "par R0-R4 R5.", "par R6-R28 R29."),
    },
    "ticks-14-240-name-caption": {
        "stop on comma abbreviation split": (
            "par L0-L28 END x 10 time",
            "fig fig",
            "par time (s)",
            "par Figure 1: a thing",
            "par R0-R4 R5.",
            "par R6-R28 R29.",
        ),
    },
    "column-top-chart-drawn": {
        "stop": (
            "par L0-L28 END",
            "fig axis-x axis-y bar0-bar3",
            "par lab0 lab2",
            "par lab1 lab3",
            "par R0-R19",
        ),
        "on comma abbreviation split": (
            "par L0-L28 END R0-R19",
            "fig axis-x axis-y bar0-bar3",
            "par lab0 lab2",
            "par lab1 lab3",
        ),
    },
    "column-top-chart-picture": {
        "stop": (
            "par L0-L28 END",
            "fig chart",
            "par lab0 lab2",
            "par lab1 lab3",
            "par R0-R19",
        ),
        "on comma abbreviation split": (
            "par L0-L28 END R0-R19",
            "fig chart",
            "par lab0 lab2",
            "par lab1 lab3",
        ),
    },
    "column-top-spots-drawn": {
        "stop": (
            "par L0-L28 END",
            "fig axis-x axis-y bar0-bar3",
            "par lab0",
            "par lab1",
            "par R0-R19",
        ),
        "on comma abbreviation split": (
            "par L0-L28 END R0-R19",
            "fig axis-x axis-y bar0-bar3",
            "par lab0",
            "par lab1",
        ),
    },
    "middle-4-1": {
        "stop": ("par c0r0-c0r25 END", "fig fig Measurement m0", "par and so on weiter c2r1-c2r26"),
        "on comma abbreviation split": (
            "par c0r0-c0r25 END Measurement m0",
            "fig fig",
            "par and so on weiter c2r1-c2r26",
        ),
    },
    "middle-4-4": {
        "stop": (
            "par c0r0-c0r25 END",
            "fig fig Measurement m0 m1 goes m2 goes m3 goes",
            "par and so on weiter c2r1-c2r26",
        ),
        "on comma abbreviation split": (
            "par c0r0-c0r25 END Measurement m0",
            "fig fig",
            "par m1 goes m2 goes m3 goes and so on weiter c2r1-c2r26",
        ),
    },
    "middle-11-2": {
        "stop on comma abbreviation split": (
            "par c0r0-c0r25 END Measurement m0",
            "fig fig",
            "par m1 goes and so on weiter c2r1-c2r26",
        ),
    },
    "middle-14-4": {
        "stop on comma abbreviation split": (
            "par c0r0-c0r25 END Measurement m0",
            "fig fig",
            "par m1 goes m2 goes m3 goes and so on weiter c2r1-c2r26",
        ),
    },
    "two-figures": {
        "stop on comma abbreviation split": (
            "par L0-L28 END",
            "fig fig lab0 lab2 lab4 lab1 lab3 lab5",
            "par R0-R28 R29.",
            "fig axis-x axis-y bar0-bar2",
            "par c0 c2",
            "par c1",
        ),
    },
    "two-figures-axes": {
        "stop on comma abbreviation split": (
            "par L0-L28 END",
            "fig fig lab0 lab2 lab4 lab1 lab3 lab5",
            "par R0-R28 R29.",
            "fig axis-x axis-y",
            "par c0 c2",
            "par c1",
        ),
    },
}


def emitted(found: Content) -> list[Block]:
    """The blocks the paragraph builder emits for the page."""
    units, rules = units_of(found)
    return Paragraphs(units, rules, figure_text(units, rules)).blocks()


def summary(found: Content, blocks: list[Block], end: str) -> tuple[str, ...]:
    """Each block as its kind and its items, a line by its text (the line `end` as END),
    a graphic by its id, and lines numbered one after the other as a range."""
    texts = {li.id: li.text for page in found.pages for li in page.lines}
    names = {key: "END" if text == end else text for key, text in texts.items()}
    return tuple(
        f"{block.kind.value[:3]} {_ranges([names.get(p.item, p.item) for p in block.parts])}"
        for block in blocks
    )


_NUMBERED = re.compile(r"(.*\D)(\d+)")


def _ranges(items: list[str]) -> str:
    found: list[str] = []
    start: tuple[str, int] | None = None
    last: tuple[str, int] | None = None
    for item in [*items, ""]:
        match = _NUMBERED.fullmatch(item)
        key = (match[1], int(match[2])) if match else None
        if key and last and key == (last[0], last[1] + 1):
            last = key
            continue
        if start and last:
            first = f"{start[0]}{start[1]}"
            found.append(first if start == last else f"{first}-{last[0]}{last[1]}")
        start = last = key
        if not key and item:
            found.append(item)
    return " ".join(found)


def pinned(page: str, end: str) -> tuple[str, ...]:
    (found,) = [blocks for ends, blocks in PINNED[page].items() if end in ends.split()]
    return found


@pytest.mark.parametrize("end", list(ENDS))
@pytest.mark.parametrize("page", list(PAGES))
def test_the_builder_emits_the_pinned_blocks(page: str, end: str) -> None:
    found = PAGES[page](ENDS[end])
    assert summary(found, emitted(found), ENDS[end]) == pinned(page, end)


@pytest.mark.parametrize(
    "page", ["gutter-spots-caption", "gutter-short-caption-under", "gutter-labels-row-far-under"]
)
def test_a_paragraph_ending_in_an_abbreviation_runs_on_past_the_figure_as_one_ending_in_a_word(
    page: str,
) -> None:
    """#2060: the left column's last line fills it and ends in "z. B.", which ends no
    sentence (`sentence_end`), so the paragraph runs on into the right column across the
    figure, as on the page with no figure and as when the line ends in a word."""
    found = PAGES[page](ENDS["abbreviation"])
    word = PAGES[page](ENDS["on"])
    assert summary(found, emitted(found), ENDS["abbreviation"]) == summary(
        word, emitted(word), ENDS["on"]
    )


@pytest.mark.parametrize("end", list(ENDS))
@pytest.mark.parametrize("page", list(PAGES))
def test_the_value_gives_each_figure_the_labels_the_builder_reads_into_it(
    page: str, end: str
) -> None:
    """#1552: what the graphics pass reads from the value (`FigureText.label_items`) is the
    lines in each figure block the builder emits, each of the two figures of one page with
    its own."""
    read, inferred = label_items_of(PAGES[page](ENDS[end]))
    assert read == inferred
