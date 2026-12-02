"""Which rows are a figure's text (#1548, #1550): the value asked without joining any row.

Units come from made-up pages through the document build's units step; the pages are those
of `test_layout` (the #895 page with a figure in its wide gutter, the #932 bar chart at the
right column's top)."""

from collections.abc import Mapping, MutableMapping
from dataclasses import replace

import pytest
from hypothesis import given
from hypothesis import strategies as st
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

from sci2audio.core import BlockKind, Box, Content, Picture, TextLine
from sci2audio.layout.build import _Layout
from sci2audio.layout.figure_text import FigureText, Held, Role, Unit, figure_text
from sci2audio.layout.paragraphs import Paragraphs
from sci2audio.layout.rows import Row, RowRules, row_rules
from sci2audio.layout.settings import LayoutSettings

NONE: frozenset[int] = frozenset()


def units_of(found: Content) -> tuple[list[Unit], RowRules]:
    """The units of the document build and its row rules."""
    settings = LayoutSettings()
    layout = _Layout(found, settings)
    units = [unit for page in found.pages for unit in layout.units(page)]
    rows = [unit for unit in units if isinstance(unit, Row)]
    return units, row_rules(rows, settings, layout.body)


def value(found: Content) -> tuple[list[Unit], FigureText]:
    units, rules = units_of(found)
    return units, figure_text(units, rules)


def rows_of(units: list[Unit], lines: list[TextLine]) -> list[Row]:
    """The rows holding any of the lines, in reading order."""
    ids = {li.id for li in lines}
    return [u for u in units if isinstance(u, Row) and any(p.id in ids for p in u.pieces)]


def figure(units: list[Unit]) -> Held:
    (found,) = [u for u in units if isinstance(u, Held) and u.block.kind is BlockKind.FIGURE]
    return found


def items(rows: tuple[Row, ...] | list[Row]) -> list[str]:
    return [piece.id for row in rows for piece in row.pieces]


CAPTION = (240, 280, 356)  # under the #895 drawing


# Each role


def test_a_gutter_figure_after_a_sentence_end_holds_its_labels_and_its_caption_is_its_text() -> (
    None
):
    """#905, #932: the #895 page, the left column ending a sentence. The labels on the drawing
    are read into its block, the caption is the gutter figure's text, the columns' rows are
    running text, and the paragraph open at the figure ends there."""
    labels, caption = gutter_labels(), line("Figure 1: a thing", *CAPTION)
    found, left, right = gutter_page("L29.", [*labels, caption])
    units, text = value(found)
    held = figure(units)
    assert {text.role(r, NONE) for r in rows_of(units, labels)} == {Role.LABEL}
    assert [text.role(r, NONE) for r in rows_of(units, [caption])] == [Role.GUTTER]
    assert {text.role(r, NONE) for r in rows_of(units, left + right)} == {Role.RUNNING}
    assert sorted(items(text.labels_of(held, NONE))) == sorted(li.id for li in labels)
    assert text.between_paragraphs(held)
    assert not text.contingent


def test_labels_on_a_figure_at_a_column_top_are_column_top_labels() -> None:
    """#932: the bar chart at the right column's top with two rows of labels on it: they are
    column-top labels, read as blocks of their own, not into the figure's block, and the
    paragraph open there does not end at the figure."""
    left = [line("L29" if k == 29 else f"L{k}", 70, 80 + 14 * k, 290) for k in range(30)]
    right = [line(f"R{k}", 306, 214 + 14 * k, 526) for k in range(20)]
    labels = chart_labels(310)
    units, text = value(content(left + right + labels, drawings=bar_chart(310)))
    held = figure(units)
    assert {text.role(r, NONE) for r in rows_of(units, labels)} == {Role.COLUMN_TOP}
    assert {text.role(r, NONE) for r in rows_of(units, left + right)} == {Role.RUNNING}
    assert text.labels_of(held, NONE) == ()
    assert not text.between_paragraphs(held)


def test_ragged_lines_under_a_middle_figure_after_an_abbreviation_are_running_text() -> None:
    """#945: lines under a figure atop the middle column, close under it but not on it,
    after a left column ending in an abbreviation, are no figure's text."""
    found, left, middle, right = middle_figure_page("values, e.g.", ("Measurement", "and"), 4.0)
    units, text = value(found)
    rows = rows_of(units, left + middle + right)
    assert {text.role(r, NONE) for r in rows} == {Role.RUNNING}
    assert all(text.run(r) is None for r in rows)


# Gutter figures are judged before column tops


def test_a_gutter_figure_s_labels_are_no_column_top_labels() -> None:
    """The #895 labels lie on a figure that opens its column, as a column top's do: with a
    row far under them that opens no caption, the gutter's rule finds no labels and caption,
    and they are column-top labels. Without it, the gutter's rule judges them first: read
    into the figure's block after a sentence end, and a contingent run, running text until
    settled, after a row that ends none."""
    labels = gutter_labels()
    found, _, _ = gutter_page("L29.", [*labels, line("under it", 240, 300, 300)])
    units, text = value(found)
    assert {text.role(r, NONE) for r in rows_of(units, labels)} == {Role.COLUMN_TOP}
    for end, before, after in [("L29.", Role.LABEL, Role.LABEL), ("L29", Role.RUNNING, Role.LABEL)]:
        found, _, _ = gutter_page(end, labels)
        units, text = value(found)
        rows = rows_of(units, labels)
        settled = {id(r) for r in rows if text.run(r) is not None}
        assert {text.role(r, NONE) for r in rows} == {before}
        assert {text.role(r, settled) for r in rows} == {after}


# Every row has one role


def memberships(text: FigureText, row: Row) -> int:
    """In how many of the value's sets the row stands."""
    key = id(row)
    labelled = {id(r) for rows in text.labels.values() for r in rows}
    pending = {id(r) for run in text.contingent.values() for r in run.rows}
    return sum(key in found for found in (text.gutter, labelled, text.apart, pending))


@st.composite
def figure_pages(draw: st.DrawFn) -> Content:
    """A page of `test_layout` with a figure: in the #895 gutter, with rows on it, under it
    and a caption under or above it; the #1044 ticks under it; the #932 chart at a column's
    top, drawn or a picture; or the #945 figure atop a middle column. The left column ends in
    a sentence, inside one, in an abbreviation or in a split word."""
    end = draw(st.sampled_from(["L29.", "L29", "L29,", "L29 2023", "L29 z. B.", "the measure-"]))
    kind = draw(st.sampled_from(["gutter", "ticks", "column top", "middle"]))
    if kind == "ticks":
        gap, x0 = draw(st.sampled_from([2.0, 9.0, 14.0])), draw(st.sampled_from([240.0, 244.0]))
        return ticks_page(end, gap, x0, draw(st.booleans()), draw(st.booleans()))[0]
    if kind == "middle":
        gap, rows = draw(st.sampled_from([4.0, 11.0, 14.0])), draw(st.integers(1, 4))
        return middle_figure_page(end, ("Measurement", "and so on"), gap, rows)[0]
    spots = st.tuples(st.integers(238, 330), st.sampled_from([150, 196, 200, 210, 248, 262, 274]))
    places = draw(st.lists(spots, max_size=6, unique_by=lambda s: s[1]))
    middle = [line(f"lab{k}", x, y, x + 16) for k, (x, y) in enumerate(places)]
    if kind == "gutter":
        if draw(st.booleans()):
            middle.append(line("Figure 1: a thing", 240, draw(st.sampled_from([170, 280])), 356))
        return gutter_page(end, middle)[0]
    left = [line(end if k == 29 else f"L{k}", 70, 80 + 14 * k, 290) for k in range(30)]
    right = [line(f"R{k}", 306, 214 + 14 * k, 526) for k in range(20)]
    labels = (
        chart_labels(310)
        if draw(st.booleans())
        else [line(f"lab{k}", x + 72, y - 60, x + 88) for k, (x, y) in enumerate(places)]
    )
    if draw(st.booleans()):
        return content(left + right + labels, drawings=bar_chart(310))
    return content(left + right + labels, pictures=(Picture("chart", Box(310, 84, 520, 197)),))


@given(figure_pages())
def test_every_row_has_one_role(found: Content) -> None:
    """No row stands in two of the value's sets, so each has one role however the
    contingent runs settle."""
    units, text = value(found)
    rows = [u for u in units if isinstance(u, Row)]
    assert all(memberships(text, row) <= 1 for row in rows)
    every = set(text.contingent)
    labelled = {id(r) for u in units if isinstance(u, Held) for r in text.labels_of(u, every)}
    assert {id(r) for r in rows if text.role(r, every) is Role.LABEL} == labelled
    assert text.labelled(every) == labelled


# Contingent runs: the paragraph builder's answer given directly (#958, #1044)


def test_labels_on_a_gutter_figure_after_no_sentence_end_are_the_figure_s_if_set_nothing_aside():
    """#958, #1017: the #895 page, the left column running on, its labels on the drawing and
    its caption under them: a contingent run. Its rows are running text until the builder
    settles it; set aside, the paragraph would go on after them, so they stay running text;
    not, the labels are read into the figure's block and the caption is its text. The
    paragraph open there ends at the figure either way."""
    labels, caption = gutter_labels(), line("Figure 1: a thing", *CAPTION)
    found, left, _ = gutter_page("L29", [*labels, caption])
    units, text = value(found)
    held = figure(units)
    first = rows_of(units, labels)[0]
    run = text.run(first)
    assert run is not None
    assert run.figure is held
    assert not run.holds
    assert items(run.rows) == items(rows_of(units, [*labels, caption]))
    assert sorted(items(run.labels)) == sorted(li.id for li in labels)
    assert not run.joins(sets_aside=True)
    assert run.joins(sets_aside=False)
    assert run.ends_paragraph(split=False)
    assert run.ends_paragraph(split=True)
    assert not text.between_paragraphs(held)
    (named,) = rows_of(units, [caption])
    (last,) = rows_of(units, [left[-1]])
    settled = {id(first)}
    assert {text.role(r, NONE) for r in run.rows} == {Role.RUNNING}
    assert {text.role(r, settled) for r in run.labels} == {Role.LABEL}
    assert text.role(named, settled) is Role.GUTTER
    assert text.labels_of(held, NONE) == ()
    assert text.labels_of(held, settled) == run.labels
    assert text.labelled(settled) == {id(r) for r in run.labels}
    assert not text.separated(last, named, NONE)
    assert text.separated(last, named, settled)
    assert all(text.run(r) is None for r in run.rows[1:])


def test_ticks_under_a_gutter_figure_are_its_text_whatever_the_answer() -> None:
    """#1044: the #895 page, the left column running on, a row of ticks just under the
    drawing: the run holds, so it is the figure's text even where it would set the
    paragraph aside, and the paragraph ends at the figure unless its last row ends in a
    word split over the break, which the figure then follows (#61)."""
    found, _, _, middle = ticks_page("L29", 2.0, 244.0)
    units, text = value(found)
    run = text.run(rows_of(units, middle)[0])
    assert run is not None
    assert run.holds
    assert run.joins(sets_aside=True)
    assert run.joins(sets_aside=False)
    assert run.ends_paragraph(split=False)
    assert not run.ends_paragraph(split=True)
    assert sorted(items(run.labels)) == sorted(li.id for li in middle)


def test_a_row_ending_a_sentence_leaves_no_run_contingent() -> None:
    found, _, _, middle = ticks_page("L29.", 2.0, 244.0)
    units, text = value(found)
    assert all(text.run(r) is None for r in rows_of(units, middle))
    assert {text.role(r, NONE) for r in rows_of(units, middle)} == {Role.LABEL}


def test_the_value_hands_out_no_set_it_could_be_changed_through() -> None:
    """#1551: the labels and the contingent runs are read-only, as the other sets are
    frozen: the builder reads them, and the graphics pass through `label_items` (#1552), so
    a change through either would change the value for the other."""
    found, _, _ = gutter_page("L29.", gutter_labels())
    _, text = value(found)
    labels, contingent = text.labels, text.contingent
    assert isinstance(labels, Mapping)
    assert not isinstance(labels, MutableMapping)
    assert not isinstance(contingent, MutableMapping)
    with pytest.raises(TypeError):
        labels[0] = ()  # type: ignore[index]


def test_a_value_holds_one_contingent_run_at_most_per_figure() -> None:
    """#1551: `labels_of` finds a figure's contingent run by the figure, as the finder makes
    one run at most per figure; a value with two is refused where it is built."""
    found, _, _ = gutter_page("L29", gutter_labels())
    _, text = value(found)
    (run,) = text.contingent.values()
    twice = {1: run, 2: replace(run, rows=run.rows[1:])}
    with pytest.raises(AssertionError):
        FigureText(frozenset(), {}, frozenset(), frozenset(), twice)


# What the graphics pass reads (#1552)


def label_items_of(
    found: Content,
) -> tuple[dict[str, tuple[str, ...]], dict[str, tuple[str, ...]]]:
    """The value's label items once the builder has read every row, and the lines in each
    figure block the builder emits by each of its graphics: what the graphics pass inferred
    a figure's labels from before it read them from the value."""
    units, rules = units_of(found)
    text = figure_text(units, rules)
    builder = Paragraphs(units, rules, text)
    blocks = builder.blocks()
    lines = {li.id for page in found.pages for li in page.lines}
    inferred: dict[str, tuple[str, ...]] = {}
    for block in blocks:
        read = tuple(p.item for p in block.parts if p.item in lines)
        if block.kind is BlockKind.FIGURE and read:
            inferred |= {p.item: read for p in block.parts if p.item not in lines}
    return text.label_items(units, builder.settled), inferred


@given(figure_pages())
def test_the_label_items_are_the_lines_the_builder_reads_into_each_figure_s_block(
    found: Content,
) -> None:
    """#1552: each graphic of a figure gives the items of the rows read into the figure's
    block, in the order the block reads them, and only a figure with labels is given: the
    lines the builder reads into the figure's block."""
    read, inferred = label_items_of(found)
    assert read == inferred
