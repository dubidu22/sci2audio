"""A caption label on a line of its own, its title on the next with no punctuation between
them, gets a marked pause after it (#1781, ruling of 5 Dec 2026): IEEE's "TABLE I" over its
title is heard as "Table 2:" is. The pause is a colon added after the label (#1792, ruling
of 5 Dec 2026): a pause edit ended the voice's utterance there, about 1.3 s of silence in
English and 0.9 s in German against the voice's own colon pause of 0.25 s and 0.06 s."""

import pytest

from sci2audio.core import Block, BlockKind, Edit, EditKind, Span
from sci2audio.testing import check_text_step, make_document, rebuilt_from_script
from sci2audio.textprep import (
    BUILT_IN_STEPS,
    CaptionPauseStep,
    Category,
    Stage,
    StepContext,
    run_steps,
    spoken_text,
)

EN = StepContext("en")
STEP = CaptionPauseStep()


def caption(text: str, label: str) -> Block:
    return Block(BlockKind.CAPTION, text, label=label)


def found(text: str, label: str) -> list[Edit]:
    return STEP.find(make_document([caption(text, label)]), EN)


def test_a_label_on_its_own_line_gets_a_colon_after_it() -> None:
    assert found("TABLE I\nHeading Numbers in Three Common Styles", "TABLE I") == [
        Edit(
            Span(0, 7, 7),
            EditKind.REPLACE,
            reason="caption label on its own line: read as 'Table 2:'",
            step="caption-pauses",
            replacement=":",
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
def test_any_label_over_a_title_that_opens_with_a_word_or_bracket_gets_its_colon(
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
def test_no_colon_where_punctuation_or_no_line_break_follows_the_label(
    text: str, label: str
) -> None:
    assert found(text, label) == []


def test_only_a_caption_with_its_label_first_gets_its_colon() -> None:
    blocks = [
        Block(BlockKind.PARAGRAPH, "TABLE I\nHeading Numbers"),
        Block(BlockKind.CAPTION, "TABLE I\nHeading Numbers"),  # no label
        Block(BlockKind.CAPTION, "See TABLE I\nHeading Numbers", label="TABLE I"),
    ]
    assert STEP.find(make_document(blocks), EN) == []


def test_the_step_is_an_inline_step_of_tables_and_figures_and_keeps_the_contract() -> None:
    assert (STEP.category, STEP.stage) == (Category.TABLES_AND_FIGURES, Stage.INLINE)
    check_text_step(STEP, allow_ask=False)


def test_the_colon_is_the_last_inline_step_so_it_takes_no_text_from_a_reading() -> None:
    inline = [step.id for step in BUILT_IN_STEPS if step.stage is Stage.INLINE]
    assert inline[-1] == "caption-pauses"


def test_switched_off_with_tables_and_figures_the_label_runs_into_its_title() -> None:
    document = make_document([caption("TABLE I\nHeading Numbers", "TABLE I")])
    on = run_steps(document, EN, strict=True).script()
    off = run_steps(
        document, EN, switched_off=frozenset({Category.TABLES_AND_FIGURES}), strict=True
    ).script()
    assert spoken_text(on) == "TABLE 1: Heading Numbers"
    assert spoken_text(off) == "TABLE 1 Heading Numbers"


@pytest.mark.parametrize(
    ("text", "label", "language"),
    [
        ("TABLE I\nHeading Numbers in Three Common Styles", "TABLE I", "en"),
        ("Abb. 3\nVerlauf in Ruhe", "Abb. 3", "de"),
    ],
)
def test_a_second_run_reads_the_colon_it_finds_and_adds_none(
    text: str, label: str, language: str
) -> None:
    document = make_document([caption(text, label)], language)
    context = StepContext(language)
    first = run_steps(document, context, strict=True).script()
    second = run_steps(rebuilt_from_script(document, first), context, strict=True)
    assert spoken_text(second.script()) == spoken_text(first)
    assert not [o for o in second.outcomes if o.edit.step == "caption-pauses"]
