"""The blocks the document build makes on pages with a figure, pinned as they were before
the graphics pass read a figure's labels from the figure-text value (#1552): a
characterisation, so that reading them there in place of inferring them from a figure
block's parts provably changes nothing.

The pages are the grid of `test_layout_figure_blocks`, which reaches every branch of the
figure text and holds two figures on one page, where a label read into the wrong figure
shows, and pages that reach each place the graphics pass asks whether a figure has labels:
a gutter figure of lines only (its axes), which joins the block before it unless labels are
read into it; and the #895 figure at one place on two pages, a running head unless labels
are read into one of them (D-91, #932).

Each block is pinned as in `test_layout_figure_blocks`, a caption with the index of the
block it names (`describes`).
"""

import itertools
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from test_layout import content, gutter_labels, gutter_page, line
from test_layout_figure_blocks import ENDS, PAGES, summary

from sci2audio.core import Box, Content, Drawing, Metadata, Page, Picture, Source, SourceFormat
from sci2audio.layout import build_document
from sci2audio.layout import graphics as graphics_module
from sci2audio.layout.graphics import _Item, _State

PAPERS = Path(__file__).resolve().parents[2] / "tests" / "corpus" / "papers"


def _columns(end: str) -> list:
    """The #895 page's two columns of 30 full lines (`test_layout.gutter_page`)."""
    left = [line(end if k == 29 else f"L{k}", 70, 80 + 14 * k, 228) for k in range(30)]
    right = [line(f"R{k}{'.' if k == 29 else ''}", 368, 80 + 14 * k, 526) for k in range(30)]
    return left + right


def _axes(labelled: bool) -> Callable[[str], Content]:
    """The #895 page with the figure in its gutter drawn as two axes only (lines), with the
    #895 labels on them or none."""

    def page(end: str) -> Content:
        axes = (Drawing("ax", Box(236, 259.5, 360, 260)), Drawing("ay", Box(236, 190, 236.5, 260)))
        labels = gutter_labels() if labelled else []
        return content(_columns(end) + labels, drawings=axes)

    return page


def _repeated(labelled: tuple[bool, bool]) -> Callable[[str], Content]:
    """The #895 page twice, its figure at the same place on both, with its labels on the
    pages `labelled` says."""

    def document(end: str) -> Content:
        pages = tuple(
            Page(
                n,
                tuple(_columns(end) + (gutter_labels() if on else [])),
                drawings=(Drawing(f"fig{n}", Box(236, 190, 360, 260)),),
                width=600,
                height=800,
            )
            for n, on in enumerate(labelled, start=1)
        )
        return Content(Source("test.pdf", SourceFormat.PDF), pages, Metadata())

    return document


MORE: dict[str, Callable[[str], Content]] = {
    "axes-labelled": _axes(True),
    "axes": _axes(False),
    "repeated-labelled": _repeated((True, True)),
    "repeated-first-labelled": _repeated((True, False)),
    "repeated-second-labelled": _repeated((False, True)),
    "repeated": _repeated((False, False)),
}
EVERY = {**PAGES, **MORE}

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
            "cap Figure 1: a thing -> 1",
            "par R0-R28 R29.",
        ),
    },
    "gutter-caption-above-labels": {
        "stop on comma abbreviation split": (
            "par L0-L28 END",
            "cap Figure 1: a thing -> 2",
            "fig fig lab0 lab2 lab4 lab1 lab3 lab5",
            "par R0-R28 R29.",
        ),
    },
    "gutter-caption-above": {
        "stop on comma abbreviation split": (
            "par L0-L28 END",
            "cap Figure 1: a thing -> 2",
            "fig fig",
            "par R0-R28 R29.",
        ),
    },
    "gutter-caption-under": {
        "stop on comma abbreviation split": (
            "par L0-L28 END",
            "fig fig",
            "cap Figure 1: a thing -> 1",
            "par R0-R28 R29.",
        ),
    },
    "gutter-short-caption-under": {
        "stop abbreviation": (
            "par L0-L28 END",
            "fig fig",
            "cap Figure 1: a thing -> 1",
            "par R0-R28 R29.",
        ),
        "on comma split": ("par L0-L28 END R0-R28 R29.", "fig fig", "cap Figure 1: a thing -> 1"),
    },
    "gutter-ticks-on-it": {
        "stop abbreviation split": ("par L0-L28 END", "fig fig x 10 time", "par R0-R28 R29."),
        "on comma": ("par L0-L28 END R0-R28 R29.", "fig fig", "par x 10 time"),
    },
    "gutter-ticks-on-it-caption": {
        "stop on comma abbreviation split": (
            "par L0-L28 END",
            "fig fig x 10 time",
            "cap Figure 1: a thing -> 1",
            "par R0-R28 R29.",
        ),
    },
    "gutter-labels-row-far-under": {
        "stop abbreviation": (
            "par L0-L28 END",
            "fig fig",
            "par lab0 lab2 lab4",
            "par lab1 lab3 lab5",
            "par under it",
            "par R0-R28 R29.",
        ),
        "on comma split": (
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
        "stop on comma abbreviation split": (
            "par L0-L28 END",
            "fig fig",
            "par lab0",
            "par lab1",
            "par lab2",
            "cap Figure 1: a thing R0-R28 R29.",
        ),
    },
    "gutter-near-spots-caption": {
        "stop on comma abbreviation split": (
            "par L0-L28 END",
            "fig fig lab0-lab1",
            "cap Figure 1: a thing -> 1",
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
            "cap Figure 1: a thing -> 1",
            "par R0-R4 R5.",
            "par R6-R28 R29.",
        ),
    },
    "ticks-2-240-caption": {
        "stop on comma abbreviation split": (
            "par L0-L28 END",
            "fig fig x 10 time",
            "cap Figure 1: a thing -> 1",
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
            "cap Figure 1: a thing -> 1",
            "par R0-R4 R5.",
            "par R6-R28 R29.",
        ),
    },
    "ticks-14-244": {
        "stop abbreviation": (
            "par L0-L28 END",
            "fig fig",
            "par x 10 time",
            "par R0-R4 R5.",
            "par R6-R28 R29.",
        ),
        "on comma": ("par L0-L28 END R0-R4 R5.", "fig fig", "par x 10 time", "par R6-R28 R29."),
        "split": ("par L0-L28 END x 10 time", "fig fig", "par R0-R4 R5.", "par R6-R28 R29."),
    },
    "ticks-14-240-name-caption": {
        "stop on comma abbreviation split": (
            "par L0-L28 END x 10 time",
            "fig fig",
            "par time (s)",
            "cap Figure 1: a thing R0-R4 R5. -> 5",
            "par R6-R16",
            "fig R17-R28 R29.",
        ),
    },
    "column-top-chart-drawn": {
        "stop abbreviation": (
            "par L0-L28 END",
            "fig axis-y bar2 bar1 bar3 bar0 axis-x",
            "par lab0 lab2",
            "par lab1 lab3",
            "par R0-R19",
        ),
        "on comma split": (
            "par L0-L28 END R0-R19",
            "fig axis-y bar2 bar1 bar3 bar0 axis-x",
            "par lab0 lab2",
            "par lab1 lab3",
        ),
    },
    "column-top-chart-picture": {
        "stop abbreviation": (
            "par L0-L28 END",
            "fig chart",
            "par lab0 lab2",
            "par lab1 lab3",
            "par R0-R19",
        ),
        "on comma split": ("par L0-L28 END R0-R19", "fig chart", "par lab0 lab2", "par lab1 lab3"),
    },
    "column-top-spots-drawn": {
        "stop abbreviation": (
            "par L0-L28 END",
            "fig axis-y bar2 bar1 bar3 bar0 axis-x",
            "par lab0",
            "par lab1",
            "par R0-R19",
        ),
        "on comma split": (
            "par L0-L28 END R0-R19",
            "fig axis-y bar2 bar1 bar3 bar0 axis-x",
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
            "fig axis-y bar0-bar2 c0 c2 c1 axis-x",
        ),
    },
    "two-figures-axes": {
        "stop on comma abbreviation split": (
            "par L0-L28 END",
            "fig fig lab0 lab2 lab4 lab1 lab3 lab5",
            "par R0-R28 R29. axis-x axis-y",
            "par c0 c2",
            "par c1",
        ),
    },
    "axes-labelled": {
        "stop on comma abbreviation split": (
            "par L0-L28 END",
            "fig ay lab0 lab2 lab4 lab1 lab3 lab5 ax",
            "par R0-R28 R29.",
        ),
    },
    "axes": {
        "stop on comma abbreviation split": ("par L0-L28 END R0-R28 R29. ax ay",),
    },
    "repeated-labelled": {
        "stop on comma abbreviation split": (
            "par L0-L28 END",
            "fig fig1 lab0 lab2 lab4 lab1 lab3 lab5",
            "par R0-R28 R29. L0-L28 END",
            "fig fig2 lab0 lab2 lab4 lab1 lab3 lab5",
            "par R0-R28 R29.",
        ),
    },
    "repeated-first-labelled": {
        "stop on comma abbreviation split": (
            "par L0-L28 END",
            "fig fig1 lab0 lab2 lab4 lab1 lab3 lab5",
            "par R0-R28 R29. L0-L28 END R0-R28 R29.",
            "fig fig2",
        ),
    },
    "repeated-second-labelled": {
        "stop on comma abbreviation split": (
            "par L0-L28 END R0-R28 R29. L0-L28 END",
            "fig fig1",
            "fig fig2 lab0 lab2 lab4 lab1 lab3 lab5",
            "par R0-R28 R29.",
        ),
    },
    "repeated": {
        "stop on comma abbreviation split": (
            "par L0-L28 END R0-R28 R29. L0-L28 END R0-R28 R29.",
            "fur fig1",
            "fur fig2",
        ),
    },
}


def built(found: Content, end: str) -> tuple[str, ...]:
    """The document's blocks as `summary` gives them, a caption with the index of the block
    it names."""
    blocks = build_document(found).blocks
    return tuple(
        f"{text} -> {block.describes}" if block.describes is not None else text
        for text, block in zip(summary(found, list(blocks), end), blocks, strict=True)
    )


def pinned(page: str, end: str) -> tuple[str, ...]:
    (found,) = [blocks for ends, blocks in PINNED[page].items() if end in ends.split()]
    return found


@pytest.mark.parametrize("end", list(ENDS))
@pytest.mark.parametrize("page", list(EVERY))
def test_the_document_build_makes_the_pinned_blocks(page: str, end: str) -> None:
    found = EVERY[page](ENDS[end])
    assert built(found, ENDS[end]) == pinned(page, end)


# ---- the figure text's labels are the one answer where it gives any (#1599) ----------------


def _ticks_on_it() -> list:
    return [line(t, 244 + 28 * k, 200, 258 + 28 * k) for k, t in enumerate(("x", "10", "time"))]


def _small_gutter_labels() -> list:
    return [line(f"sg{k}", 238 + 20 * k, 200 + 10 * (k % 2), 254 + 20 * k, 8) for k in range(6)]


def _chart(box: tuple[float, float, float, float], kind: str) -> tuple[tuple, tuple]:
    """A second uncaptioned chart in the box: axes and three bars, a picture, or one drawing
    behind its labels (D-840). Its drawings and its pictures."""
    x0, y0, x1, y1 = box
    if kind == "bars":
        w = (x1 - x0) / 4
        bars = (
            Drawing(f"c-bar{k}", Box(x0 + w * k + 4, y0 + 10 + 8 * k, x0 + w * k + 14, y1))
            for k in range(3)
        )
        axes = (Drawing("c-ax", Box(x0, y1 - 1, x1, y1)), Drawing("c-ay", Box(x0, y0, x0 + 1, y1)))
        return (*axes, *bars), ()
    if kind == "picture":
        return (), (Picture("c-pic", Box(x0, y0, x1, y1)),)
    return (Drawing("c-bg", Box(x0, y0, x1, y1)),), ()


def _small(box: tuple[float, float, float, float], low: float = 6) -> list:
    """Three small labels in the box, `low` under its top."""
    x0, y0, x1, _ = box
    w = (x1 - x0) / 3
    return [
        line(f"c{k}", x0 + 2 + w * k, y0 + low + 12 * (k % 2), x0 + 14 + w * k, 7) for k in range(3)
    ]


def _with_chart(end: str, middle: list, box: tuple, kind: str, narrowed: bool = False) -> Content:
    """The #895 page with `middle` in its gutter and a second chart in `box`; `narrowed`, its
    gutter figure drawn over the gutter's left part only (x 236 to 292)."""
    page = gutter_page(end, middle)[0]
    (first,) = page.pages
    drawn, pictures = _chart(box, kind)
    figure = (Drawing("fig", Box(236, 190, 292, 260)),) if narrowed else first.drawings
    first = replace(first, drawings=(*figure, *drawn), pictures=pictures)
    return replace(page, pages=(first,))


def second_chart_pages() -> Iterator[tuple[str, Content]]:
    """The #895 figure with labels the figure text gives (in the body size, ticks on it, or
    set small), and a second uncaptioned chart with small labels inside it (bars, a picture,
    or one drawing behind them): under the figure in the gutter, near enough to be drawn as
    one figure with it or not, its labels near its top or low in it; above it; beside it in
    the gutter; and far off under a column. Every end of the left column (`ENDS`)."""
    firsts = {"labels": gutter_labels, "ticks": _ticks_on_it, "small": _small_gutter_labels}
    for (first, labels), (end_name, end), kind in itertools.product(
        firsts.items(), ENDS.items(), ("bars", "picture", "background")
    ):
        name = f"{first}/{kind}/{end_name}"
        for gap in (0, 2, 5, 8, 10, 12, 16, 24, 40):
            box = (236, 260 + gap, 360, 320 + gap)
            yield f"under-{gap}/{name}", _with_chart(end, [*labels(), *_small(box)], box, kind)
        for gap in (0, 2, 5, 8, 10, 12, 16, 24):
            box = (236, 130 - gap, 360, 190 - gap)
            yield f"above-{gap}/{name}", _with_chart(end, [*_small(box), *labels()], box, kind)
        for gap in (0, 2, 6, 10, 14):
            box = (292 + gap, 190, 360, 260)
            left = [li for li in labels() if li.box and li.box.x1 <= 292]
            page = _with_chart(end, [*left, *_small(box)], box, kind, narrowed=True)
            yield f"beside-{gap}/{name}", page
        for gap, low in itertools.product((-20, -5, 0, 2, 5, 8, 10), (40, 70, 100)):
            box = (236, 260 + gap, 360, 390 + gap)
            page = _with_chart(end, [*labels(), *_small(box, low)], box, kind)
            yield f"under-tall-{gap}-{low}/{name}", page
        for where, box in (
            ("right-low", (380, 520, 520, 621)),
            ("left-low", (80, 520, 220, 621)),
            ("gutter-low", (236, 520, 360, 600)),
        ):
            yield f"{where}/{name}", _with_chart(end, [*labels(), *_small(box)], box, kind)


@pytest.mark.slow
def test_where_the_figure_text_gives_labels_the_small_labels_rule_adds_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#1599: the graphics pass asks its own rule (small lines inside the figure's box,
    #55) only of a figure the figure text gives no labels, which reads the same only if,
    on a figure it gives labels, that rule takes no line it did not give. Searched, with
    the rule asked as it was before (the given labels left out of it, D-840 judged on the
    rest), over the figure pages here, pages with a second uncaptioned chart beside a gutter
    figure, and the corpus papers. Slow: it reads the corpus."""
    from sci2audio.extraction import extract_pdf

    text, rule = graphics_module._text, graphics_module._labels
    added: list[tuple[str, str]] = []
    met = [0, 0]  # figures the figure text gives labels; of them, those with small lines
    where = [""]

    def watched(group: list[_Item], items: list[_Item], state: _State) -> list[_Item]:
        given = {label for i in group for label in state.labels.get(i.id, ())}
        if given:
            met[0] += 1
            met[1] += bool(rule(group, items, state))
            rest = [i for i in items if i.id not in given]
            added.extend((where[0], i.id) for i in rule(group, rest, state))
        return text(group, items, state)

    monkeypatch.setattr(graphics_module, "_text", watched)
    papers = sorted(PAPERS.glob("*.pdf"))
    for page, end in itertools.product(EVERY, ENDS):
        where[0] = f"{page}/{end}"
        build_document(EVERY[page](ENDS[end]))
    for name, found in second_chart_pages():
        where[0] = name
        build_document(found)
    for path in papers:
        where[0] = path.name
        build_document(extract_pdf(path))

    assert added == []
    assert len(papers) == 8
    # the search meets labelled figures, and on some the rule finds small lines: all given
    assert met[0] > 0
    assert met[1] > 0
