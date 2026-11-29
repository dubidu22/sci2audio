"""Finding display formulas in time about linear in the lines and graphics of a page (#62).

Before #62, `formulas` compared each display line with every head, display line and line
of running text of its column for its row, each formula group with every picture and
drawing of its page, and each growth round with every loose graphic and chain of the
column: doubling the formula rows on a page quadrupled the time. The step now looks rows
and graphics up by vertical position (`geometry.VerticalIndex`, pinned against a plain
all-pairs reference) and grows about linearly (`assert_linear`, a page of n/8 rows timed
against one of n).

The formula step is timed alone on blocks made here, since other layout steps before it
still grow faster than linearly on such a page.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from linear_time import assert_linear

from sci2audio.core import (
    Block,
    BlockKind,
    Box,
    Content,
    Drawing,
    Page,
    Part,
    Picture,
    Source,
    SourceFormat,
    TextLine,
    TextRun,
)
from sci2audio.layout.formulas import find_formulas
from sci2audio.layout.geometry import VerticalIndex, same_row
from sci2audio.layout.settings import LayoutSettings

LEFT, RIGHT, BODY = 70.0, 526.0, 10.0

# Vertical lookups


def all_meeting(boxes: list[Box], y0: float, y1: float) -> list[int]:
    """The plain reference: every box compared."""
    return [k for k, box in enumerate(boxes) if box.y0 <= y1 and y0 <= box.y1]


coordinate = st.one_of(st.integers(0, 40).map(float), st.floats(-60, 60, allow_nan=False))
size = st.one_of(st.just(0.0), st.integers(0, 6).map(float), st.floats(0, 20, allow_nan=False))
far = st.floats(-3.4e38, 3.4e38, allow_nan=False)
tall = st.floats(0, 3.4e38)
box = st.builds(
    lambda x, y, h: Box(x, y, x + 1, y + h),
    coordinate,
    st.one_of(coordinate, coordinate, far),
    st.one_of(size, size, tall),
)
boxes = st.lists(box, max_size=60)


@given(boxes, box)
@example([Box(0, 0, 1, 1)], Box(0, 1, 1, 2))  # touching from below meets
@example([Box(0, 0, 1, 0)], Box(0, 0, 1, 0))  # flat on flat
@example([Box(0, -1e30, 1, 1e30), Box(0, 5, 1, 6)], Box(0, 7, 1, 8))  # through the query
@example([Box(0, 2**55, 1, 2**55 + 8)], Box(0, 2**55 + 8, 1, 2**55 + 8))  # half a step
def test_the_boxes_meeting_a_height_are_those_of_comparing_every_box(
    found: list[Box], query: Box
) -> None:
    index = VerticalIndex(found)
    assert sorted(index.meeting(query.y0, query.y1)) == all_meeting(found, query.y0, query.y1)


@given(boxes, box, st.sampled_from([0.5, 0.0, 1.0, -0.5, -3.0]))
@example([Box(0, 0, 1, 10)], Box(0, 12, 1, 14), -1.0)  # apart, on a row by a negative share
def test_row_mates_are_those_of_comparing_every_box(
    found: list[Box], query: Box, overlap: float
) -> None:
    index = VerticalIndex(found)
    mates = [k for k, other in enumerate(found) if same_row(query, other, overlap)]
    assert sorted(index.row_mates(query, overlap)) == mates


# The formula step on a page


def text_line(id_: str, text: str, font: str, box: Box) -> TextLine:
    return TextLine(id_, (TextRun(text, font, BODY),), box)


def paragraph(lines: list[TextLine], graphics: list[str]) -> Block:
    """A paragraph of these lines, the graphics joined to it (D-90)."""
    parts, text = [], ""
    for li in lines:
        text += "\n" if text else ""
        parts.append(Part(li.id, len(text)))
        text += li.text
    parts += [Part(g, len(text)) for g in graphics]
    return Block(BlockKind.PARAGRAPH, text, tuple(parts))


def running(tag: str, top: float, count: int) -> list[TextLine]:
    """Running text across the column, its last line short."""
    return [
        text_line(
            f"{tag}-t{k}",
            f"Running text, line {k}.",
            "Times",
            Box(LEFT, top + 14 * k, RIGHT if k < count - 1 else 300, top + 14 * k + 10),
        )
        for k in range(count)
    ]


def pieces(tag: str, top: float, count: int = 6) -> list[TextLine]:
    """A formula's row set in a math font, in pieces as a reader may find it."""
    return [
        text_line(f"{tag}-m{p}", "x+", "CMMI10", Box(200 + 30 * p, top, 220 + 30 * p, top + 10))
        for p in range(count)
    ]


def number(tag: str, label: str, top: float) -> TextLine:
    return text_line(f"{tag}-n", f"({label})", "Times", Box(RIGHT - 30, top, RIGHT, top + 10))


def dots(tag: str, top: float, height: float, count: int) -> list[Drawing]:
    """A cloud of 0.5 pt marks across the column (glyphs drawn as outlines, a dotted
    rule), none inside a formula."""
    return [
        Drawing(
            f"{tag}-c{k}", Box(x := 80 + k * 37 % 420, y := top + k * 3 % height, x + 0.5, y + 0.5)
        )
        for k in range(count)
    ]


Made = tuple[list[TextLine], list[Picture | Drawing], list[Block]]


def numbered(rows: int) -> Made:
    """Formulas with their numbers, a fraction bar under each, running text between them
    and a cloud of marks over the running text."""
    lines: list[TextLine] = []
    graphics: list[Picture | Drawing] = []
    blocks: list[Block] = []
    for r in range(rows):
        top = 60 + 72 * r
        text = running(f"r{r}", top, 3)
        maths = [*pieces(f"r{r}", top + 46), number(f"r{r}", str(r + 1), top + 46)]
        bar = Drawing(f"r{r}-bar", Box(200, top + 57, 370, top + 57.5))
        cloud = dots(f"r{r}", top, 38, 20)
        lines += [*text, *maths]
        graphics += [bar, *cloud]
        blocks.append(paragraph([*text, *maths], [bar.id, *(d.id for d in cloud)]))
    return lines, graphics, blocks


def aligned(rows: int) -> Made:
    """One display of aligned rows, each with its number (nowak's 16a to 16f), chained."""
    lines: list[TextLine] = running("a", 40, 3)
    for r in range(rows):
        lines += [*pieces(f"a{r}", 90 + 14 * r), number(f"a{r}", f"{r + 1}a", 90 + 14 * r)]
    return lines, [], [paragraph(lines, [])]


def unnumbered(rows: int) -> Made:
    """Formulas without numbers between paragraphs, each its own chain."""
    lines: list[TextLine] = []
    blocks: list[Block] = []
    for r in range(rows):
        top = 60 + 60 * r
        group = [*running(f"u{r}", top, 3), *pieces(f"u{r}", top + 46)]
        lines += group
        blocks.append(paragraph(group, []))
    return lines, [], blocks


def figures(rows: int) -> Made:
    """Formulas each with a picture on its number's row no caption names (arsiwalla's Eq.
    (4)), and a figure block for each picture."""
    lines: list[TextLine] = []
    graphics: list[Picture | Drawing] = []
    blocks: list[Block] = []
    for r in range(rows):
        top = 60 + 60 * r
        text = running(f"f{r}", top, 3)
        head = number(f"f{r}", str(r + 1), top + 46)
        picture = Picture(f"f{r}-p", Box(200, top + 44, 380, top + 58))
        lines += [*text, head]
        graphics.append(picture)
        blocks += [paragraph([*text, head], []), Block(BlockKind.FIGURE, "", (Part(picture.id),))]
    return lines, graphics, blocks


FAMILIES: dict[str, Callable[[int], Made]] = {
    "numbered formulas and a cloud of marks": numbered,
    "aligned rows with a number each": aligned,
    "unnumbered formulas": unnumbered,
    "pictures on formula rows": figures,
}


def formula_step(made: Made) -> Callable[[], list[Block]]:
    lines, graphics, blocks = made
    pictures = tuple(g for g in graphics if isinstance(g, Picture))
    drawings = tuple(g for g in graphics if isinstance(g, Drawing))
    height = max(li.box.y1 for li in lines if li.box) + 60
    page = Page(1, tuple(lines), pictures, drawings, 600, height)
    content = Content(Source("test.pdf", SourceFormat.PDF), (page,))
    columns = {li.id: (LEFT, RIGHT) for li in lines}
    settings = LayoutSettings()
    return lambda: find_formulas(blocks, content, columns, set(), BODY, settings)


def test_the_made_pages_hold_the_formulas_they_are_made_of() -> None:
    """Each family finds what it is made to time, so the timing covers the step's work."""
    found = {name: formula_step(make(8))() for name, make in FAMILIES.items()}
    labels = {
        name: [b.label for b in blocks if b.kind is BlockKind.FORMULA]
        for name, blocks in found.items()
    }
    assert labels == {
        "numbered formulas and a cloud of marks": [str(r + 1) for r in range(8)],
        "aligned rows with a number each": [f"{r + 1}a" for r in range(8)],
        "unnumbered formulas": [""] * 8,
        "pictures on formula rows": [str(r + 1) for r in range(8)],
    }
    bars = [p.item for b in found["numbered formulas and a cloud of marks"] for p in b.parts]
    assert {f"r{r}-bar" for r in range(8)} <= set(bars)


@pytest.mark.parametrize("family", FAMILIES)
def test_a_page_of_formulas_is_searched_in_linear_time(family: str) -> None:
    size = 800
    steps = {n: formula_step(FAMILIES[family](n)) for n in (size // 8, size)}
    assert_linear(lambda n: steps[int(n)](), str, size)


@pytest.mark.benchmark
def test_benchmark_a_page_of_2_000_formulas(benchmark) -> None:  # type: ignore[no-untyped-def]
    """2,000 numbered formulas on a page, 14,000 display lines and 42,000 marks beside them,
    searched in under 5 s (#62: 82 s before, 0.3 s after on an M4)."""
    step = formula_step(numbered(2_000))
    benchmark.pedantic(step, rounds=1, iterations=1)
    assert benchmark.stats.stats.max < 5
