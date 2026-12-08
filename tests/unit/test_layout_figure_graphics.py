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

from collections.abc import Callable

import pytest
from test_layout import content, gutter_labels, line
from test_layout_figure_blocks import ENDS, PAGES, summary

from sci2audio.core import Box, Content, Drawing, Metadata, Page, Source, SourceFormat
from sci2audio.layout import build_document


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
        "stop": (
            "par L0-L28 END",
            "fig fig",
            "cap Figure 1: a thing -> 1",
            "par R0-R28 R29.",
        ),
        "on comma abbreviation split": (
            "par L0-L28 END R0-R28 R29.",
            "fig fig",
            "cap Figure 1: a thing -> 1",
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
            "cap Figure 1: a thing -> 1",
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
            "cap Figure 1: a thing -> 1",
            "par R0-R28 R29.",
        ),
        "on comma abbreviation split": (
            "par L0-L28 END R0-R28 R29.",
            "fig fig",
            "par lab0",
            "par lab1",
            "par lab2",
            "cap Figure 1: a thing -> 1",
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
            "cap Figure 1: a thing -> 1",
            "par R0-R4 R5.",
            "par R6-R28 R29.",
        ),
    },
    "column-top-chart-drawn": {
        "stop": (
            "par L0-L28 END",
            "fig axis-y bar2 bar1 bar3 bar0 axis-x",
            "par lab0 lab2",
            "par lab1 lab3",
            "par R0-R19",
        ),
        "on comma abbreviation split": (
            "par L0-L28 END R0-R19",
            "fig axis-y bar2 bar1 bar3 bar0 axis-x",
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
            "fig axis-y bar2 bar1 bar3 bar0 axis-x",
            "par lab0",
            "par lab1",
            "par R0-R19",
        ),
        "on comma abbreviation split": (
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
