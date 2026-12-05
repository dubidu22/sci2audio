"""A caption label on a line of its own, its title on the next with no punctuation between
them, gets a marked pause after it (#1781, ruling of 5 Dec 2026): IEEE's "TABLE I" over its
title is heard as "Table 2:" is."""

import pytest

from sci2audio.core import Block, BlockKind, Edit, EditKind, Span
from sci2audio.testing import check_text_step, make_document
from sci2audio.textprep import (
    BUILT_IN_STEPS,
    CaptionPauseStep,
    Category,
    Stage,
    StepContext,
    run_steps,
)

EN = StepContext("en")
STEP = CaptionPauseStep()


def caption(text: str, label: str) -> Block:
    return Block(BlockKind.CAPTION, text, label=label)


def found(text: str, label: str) -> list[Edit]:
    return STEP.find(make_document([caption(text, label)]), EN)


def test_a_label_on_its_own_line_gets_a_pause_after_it() -> None:
    assert found("TABLE I\nHeading Numbers in Three Common Styles", "TABLE I") == [
        Edit(
            Span(0, 7, 7),
            EditKind.PAUSE,
            reason="caption label on its own line",
            step="caption-pauses",
        )
    ]


@pytest.mark.parametrize(
    ("text", "label"),
    [
        ("Fig. 3\nResponse over time.", "Fig. 3"),
        ("Abbildung 2 \nVerlauf", "Abbildung 2"),  # white space before the line break
        ("TABLE II\n\n(Continued)", "TABLE II"),  # an opening bracket starts the title
        ("Table 4\n“Quoted” titles", "Table 4"),
        ("Table 5\n3 Groups", "Table 5"),
    ],
)
def test_any_label_over_a_title_that_opens_with_a_word_or_bracket_pauses(
    text: str, label: str
) -> None:
    assert [edit.span for edit in found(text, label)] == [Span(0, len(label), len(label))]


@pytest.mark.parametrize(
    ("text", "label"),
    [
        ("Table 2:\nMean scores.", "Table 2"),  # its colon is the pause
        ("Fig. 3.\nResponse over time.", "Fig. 3"),
        ("Table 2\n: Mean scores.", "Table 2"),  # punctuation between them, on either line
        ("Table 2\n— Mean scores.", "Table 2"),
        ("Fig. 4 Response\nat rest.", "Fig. 4"),  # the title runs on the label's line
        ("TABLE I", "TABLE I"),  # no title
        ("TABLE I\n ", "TABLE I"),
    ],
)
def test_no_pause_where_punctuation_or_no_line_break_follows_the_label(
    text: str, label: str
) -> None:
    assert found(text, label) == []


def test_only_a_caption_with_its_label_first_pauses() -> None:
    blocks = [
        Block(BlockKind.PARAGRAPH, "TABLE I\nHeading Numbers"),
        Block(BlockKind.CAPTION, "TABLE I\nHeading Numbers"),  # no label
        Block(BlockKind.CAPTION, "See TABLE I\nHeading Numbers", label="TABLE I"),
    ]
    assert STEP.find(make_document(blocks), EN) == []


def test_the_step_is_an_inline_step_of_tables_and_figures_and_keeps_the_contract() -> None:
    assert (STEP.category, STEP.stage) == (Category.TABLES_AND_FIGURES, Stage.INLINE)
    check_text_step(STEP, allow_ask=False)


def test_the_pause_is_the_last_inline_step_so_it_takes_no_text_from_a_reading() -> None:
    inline = [step.id for step in BUILT_IN_STEPS if step.stage is Stage.INLINE]
    assert inline[-1] == "caption-pauses"


def test_switched_off_with_tables_and_figures_the_label_runs_into_its_title() -> None:
    document = make_document([caption("TABLE I\nHeading Numbers", "TABLE I")])
    on = run_steps(document, EN, strict=True).script()
    off = run_steps(
        document, EN, switched_off=frozenset({Category.TABLES_AND_FIGURES}), strict=True
    ).script()
    assert [piece.span for piece in on if piece.pause] == [Span(0, 7, 7)]
    assert not any(piece.pause for piece in off)
