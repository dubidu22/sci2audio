"""Doubts beside edits (#1649): what a step reports where its rule cannot be sure, what the
runner makes of it, and the sentences around a spot."""

from dataclasses import replace

import pytest

from sci2audio.core import BlockKind, Document, Edit, EditKind, Span
from sci2audio.testing import SAMPLE_DOCUMENTS, make_document, text_step_problems
from sci2audio.textprep import (
    BUILT_IN_STEPS,
    MAX_OPTIONS,
    Category,
    Doubt,
    DoubtOutcome,
    Findings,
    LineEndHyphenStep,
    Option,
    Stage,
    Status,
    StepContext,
    StepError,
    TextStep,
    api,
    run_steps,
)
from sci2audio.textprep.doubts import choices_moved
from sci2audio.textprep.utterances import sentence_window

EN = StepContext("en")
OPTIONS = (Option("a", "a citation of a source"), Option("b", "a date or period"))
TEXT = "Several studies (Smith, 2019) agree."
DOC = make_document([(BlockKind.PARAGRAPH, TEXT), (BlockKind.FURNITURE, "Journal 3:1-9")])


def doubt(start: int = 16, end: int = 29, *, step: str = "x", block: int = 0, **changed) -> Doubt:
    fields = {
        "id": f"{step}:citation-or-date:{block}:{start}-{end}",
        "step": step,
        "kind": "citation-or-date",
        "span": Span(block, start, end),
        "question": "Is this a citation or a date?",
        "options": OPTIONS,
        "rule": "a",
    }
    return Doubt(**{**fields, **changed})


def remove(block: int, start: int, end: int) -> Edit:
    return Edit(Span(block, start, end), EditKind.REMOVE, reason="test", step="x")


class Fixed(TextStep):
    """A step that reports the edits and doubts it was given."""

    def __init__(self, step_id, edits=(), doubts=(), *, stage=Stage.INLINE,
                 category=Category.CITATIONS):  # fmt: skip
        self.id = step_id
        self.languages = ("en",)
        self.stage = stage
        self.category = category
        self.edits = [replace(edit, step=step_id) for edit in edits]
        self.doubts = tuple(doubts)

    def examine(self, document: Document, context: StepContext) -> Findings:
        return Findings(list(self.edits), self.doubts)

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        return self.examine(document, context).edits


# --- the records -----------------------------------------------------------------------


def test_a_doubt_names_its_spot_its_options_and_what_the_rule_takes() -> None:
    made = doubt()
    assert made.id == "x:citation-or-date:0:16-29"
    assert made.rule == "a"
    assert MAX_OPTIONS == 4
    assert Findings([]).doubts == ()
    assert hash(made) == hash(doubt())


@pytest.mark.parametrize(
    ("changed", "said"),
    [
        ({"options": OPTIONS[:1]}, "2 to 4 options"),
        ({"options": tuple(Option(letter, "x") for letter in "abcde")}, "2 to 4 options"),
        ({"options": (Option("a", "one"), Option("a", "two"))}, "twice"),
        ({"rule": "c"}, "rule"),
        ({"question": "  "}, "question"),
        ({"options": (Option("a", "one"), Option("b", " "))}, "label"),
        ({"span": Span(0, 16, 16), "id": "x:citation-or-date:0:16-16"}, "empty"),
        ({"id": "x:citation-or-date:0:16-30"}, "id"),
        ({"id": "y:citation-or-date:0:16-29"}, "id"),
    ],
)
def test_a_doubt_that_breaks_its_own_rules_is_refused(changed: dict, said: str) -> None:
    with pytest.raises(ValueError, match=said):
        doubt(**changed)


def test_the_public_interface_names_the_doubt_records() -> None:
    for name in ("MAX_OPTIONS", "Doubt", "Findings", "Option"):
        assert name in api.__all__
        assert getattr(api, name) is not None
    assert api.TEXT_STEP_API == 1


# --- the context -----------------------------------------------------------------------


def test_a_context_says_which_option_was_chosen_for_a_doubt() -> None:
    context = StepContext("en", choices=(("x:k:0:1-2", "b"),))
    assert context.chosen("x:k:0:1-2") == "b"
    assert context.chosen("x:k:0:1-3") is None
    assert EN.choices == ()
    assert EN.chosen("x:k:0:1-2") is None
    assert hash(context) != hash(EN)


def test_a_step_that_only_finds_is_examined_as_its_edits_and_no_doubt() -> None:
    class OnlyFinds(TextStep):
        id = "only-finds"
        languages = ("en",)
        category = Category.CITATIONS
        stage = Stage.INLINE

        def find(self, document: Document, context: StepContext) -> list[Edit]:
            return [replace(remove(0, 16, 29), step=self.id)]

    step = OnlyFinds()
    assert step.examine(DOC, EN) == Findings(step.find(DOC, EN))


# --- the runner ------------------------------------------------------------------------


def test_a_doubt_changes_no_outcome_and_is_live_with_the_rules_own_option() -> None:
    edit = remove(0, 17, 22)
    plain = run_steps(DOC, EN, [Fixed("x", [edit])], strict=True)
    run = run_steps(DOC, EN, [Fixed("x", [edit], [doubt()])], strict=True)
    assert run.outcomes == plain.outcomes
    assert plain.doubts == ()
    assert run.doubts == (DoubtOutcome(doubt(), Category.CITATIONS, live=True, chosen="a"),)


def test_a_choice_in_the_context_is_the_doubts_chosen_option() -> None:
    steps = [Fixed("x", [remove(0, 17, 22)], [doubt()])]
    context = StepContext("en", choices=((doubt().id, "b"),))
    run = run_steps(DOC, context, steps, strict=True)
    assert run.doubts[0].chosen == "b"
    assert run.doubts[0].live


@pytest.mark.parametrize("choices", [(("nope", "b"),), (("x:citation-or-date:0:16-29", "z"),)])
def test_a_choice_for_an_unknown_doubt_or_option_changes_nothing(choices: tuple) -> None:
    steps = [Fixed("x", [remove(0, 17, 22)], [doubt()])]
    run = run_steps(DOC, StepContext("en", choices=choices), steps, strict=True)
    assert run == run_steps(DOC, EN, steps, strict=True)
    assert run.doubts[0].chosen == "a"


def test_the_doubts_of_a_step_come_in_document_order() -> None:
    late, early = doubt(17, 22), doubt(0, 7)
    run = run_steps(DOC, EN, [Fixed("x", doubts=[late, early])], strict=True)
    assert [outcome.doubt for outcome in run.doubts] == [early, late]


def test_a_doubt_in_a_block_an_earlier_block_step_claimed_is_not_live() -> None:
    claim = Fixed("notice", [remove(0, 0, len(TEXT))], stage=Stage.BLOCK,
                  category=Category.PAGE_FURNITURE)  # fmt: skip
    run = run_steps(DOC, EN, [claim, Fixed("x", doubts=[doubt()])], strict=True)
    assert not run.doubts[0].live
    assert run.doubts[0].chosen == "a"


def test_a_doubt_an_earlier_steps_accepted_edit_overlaps_is_not_live() -> None:
    earlier = Fixed("links", [remove(0, 24, 28)], category=Category.LINKS)
    run = run_steps(DOC, EN, [earlier, Fixed("x", doubts=[doubt()])], strict=True)
    assert not run.doubts[0].live


def test_an_earlier_edit_that_was_switched_off_or_lies_beside_the_doubt_leaves_it_live() -> None:
    off = Fixed("links", [remove(0, 24, 28)], category=Category.LINKS)
    beside = Fixed("numbers", [remove(0, 0, 7)], category=Category.NUMBERS_AND_UNITS)
    steps = [off, beside, Fixed("x", doubts=[doubt()])]
    run = run_steps(DOC, EN, steps, switched_off={Category.LINKS}, strict=True)
    assert run.doubts[0].live


def test_the_steps_own_edits_and_a_later_steps_edits_leave_its_doubt_live() -> None:
    later = Fixed("later", [remove(0, 24, 28)], category=Category.LINKS)
    steps = [Fixed("x", [remove(0, 16, 29)], [doubt()]), later]
    run = run_steps(DOC, EN, steps, strict=True)
    assert run.doubts[0].live
    assert [outcome.status for outcome in run.outcomes] == [Status.ACCEPTED, Status.SET_ASIDE]


def test_a_doubt_of_a_switched_off_category_is_not_live() -> None:
    steps = [Fixed("x", [remove(0, 17, 22)], [doubt()])]
    run = run_steps(DOC, EN, steps, switched_off={Category.CITATIONS}, strict=True)
    assert not run.doubts[0].live
    assert run.doubts[0].category is Category.CITATIONS


def test_a_doubt_that_touches_inline_code_is_not_live() -> None:
    code = make_document([(BlockKind.PARAGRAPH, TEXT)], tags={0: [(17, 22, "code")]})
    run = run_steps(code, EN, [Fixed("x", doubts=[doubt()])], strict=True)
    assert not run.doubts[0].live
    beside = make_document([(BlockKind.PARAGRAPH, TEXT)], tags={0: [(0, 7, "code")]})
    assert run_steps(beside, EN, [Fixed("x", doubts=[doubt()])], strict=True).doubts[0].live


@pytest.mark.parametrize(
    ("doubts", "said"),
    [
        ([doubt(16, 29), doubt(20, 30)], "overlap"),
        ([doubt(step="y")], "names step 'y'"),
        ([doubt(30, 40)], "outside"),
        ([doubt(block=7)], "outside"),
        (["a doubt"], "Doubt"),
    ],
)
def test_doubts_that_break_the_rules_fail_a_strict_run_and_drop_the_step_otherwise(
    doubts: list, said: str
) -> None:
    steps = [Fixed("x", [remove(0, 17, 22)], doubts)]
    with pytest.raises(StepError, match=said):
        run_steps(DOC, EN, steps, strict=True)
    run = run_steps(DOC, EN, steps)
    assert [problem.step for problem in run.problems] == ["x"]
    assert said in run.problems[0].message
    assert run.outcomes == ()
    assert run.doubts == ()


def test_a_step_whose_examine_returns_no_findings_fails() -> None:
    class Wrong(Fixed):
        def examine(self, document: Document, context: StepContext) -> Findings:
            return list(self.edits)  # type: ignore[return-value]

    with pytest.raises(StepError, match="examine must return Findings"):
        run_steps(DOC, EN, [Wrong("x", [remove(0, 17, 22)])], strict=True)


class OnlyFind(TextStep):
    """A built-in step seen through `find` alone, as a step written before doubts is."""

    def __init__(self, step: TextStep) -> None:
        self.step = step
        self.id = step.id
        self.languages = step.languages
        self.category = step.category
        self.stage = step.stage

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        return self.step.find(document, context)


@pytest.mark.parametrize("document", SAMPLE_DOCUMENTS, ids=lambda d: d.content.source.name)
@pytest.mark.parametrize("off", [frozenset(), frozenset({Category.CITATIONS, Category.LINKS})])
def test_the_built_in_steps_settle_as_they_do_through_find_alone(
    document: Document, off: frozenset[Category]
) -> None:
    # the runner knows the line-end hyphen step by its class (inline code, #913)
    through_find = [
        step if isinstance(step, LineEndHyphenStep) else OnlyFind(step) for step in BUILT_IN_STEPS
    ]
    context = StepContext(document.language)
    run = run_steps(document, context, BUILT_IN_STEPS, off, strict=True)
    assert run.outcomes == run_steps(document, context, through_find, off, strict=True).outcomes


# --- the conformance suite -------------------------------------------------------------


class Doubting(TextStep):
    """Reads "(Smith et al., 2019; Jones & Lee, 2020)" in the sample paper as a citation
    (left out) or, chosen as "b", as a date (kept), with a doubt over it; `how` makes it
    break one rule of doubts."""

    id = "doubting"
    languages = ("en",)
    category = Category.CITATIONS
    stage = Stage.INLINE

    def __init__(self, how: str = "") -> None:
        self.how = how
        self.calls = 0

    def examine(self, document: Document, context: StepContext) -> Findings:
        self.calls += 1
        edits, doubts = [], []
        for index, block in enumerate(document.blocks):
            start = block.text.find("(Smith et al.")
            if start < 0 or block.kind is not BlockKind.PARAGRAPH:
                continue
            end = block.text.index(")", start) + 1
            if self.how == "outside block":
                end = len(block.text) + 3
            cited = Span(index, start, min(end, len(block.text)))
            if self.how == "moves" and self.calls % 2 == 0:
                end += 1
            made = Doubt(f"{self.id}:citation-or-date:{index}:{start}-{end}", self.id,
                         "citation-or-date", Span(index, start, end),
                         "Is this a citation or a date?", OPTIONS, "a")  # fmt: skip
            chosen = context.chosen(made.id) or "a"
            if self.how == "forgets the doubt" and chosen == "b":
                continue
            doubts.append(made)
            if chosen == "a":
                edits.append(Edit(cited, EditKind.REMOVE, "citation", self.id))
            elif self.how == "edits elsewhere":
                edits.append(Edit(Span(index, 0, 7), EditKind.REMOVE, "elsewhere", self.id))
            elif self.how == "bad edits":
                edits.append(Edit(Span(index, 0, 7), EditKind.REMOVE, "elsewhere", "other"))
        return Findings(edits, tuple(doubts))

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        if self.how == "find differs":
            return []
        return self.examine(document, context).edits


def test_a_step_with_a_doubt_that_keeps_the_rules_passes_the_suite() -> None:
    assert text_step_problems(Doubting(), allow_ask=False) == []


@pytest.mark.parametrize(
    ("how", "problem"),
    [
        ("edits elsewhere", "an edit changes outside the doubt's span, at block 1, 0 to 7"),
        ("bad edits", "an edit names step 'other'"),
        ("forgets the doubt", "the step no longer reports the doubt"),
        ("outside block", "invalid doubts"),
        ("moves", "different doubts the second time"),
        ("find differs", "examine's edits are not the edits find returns"),
    ],
)
def test_the_suite_catches_a_step_that_breaks_a_rule_of_doubts(how: str, problem: str) -> None:
    problems = text_step_problems(Doubting(how), allow_ask=False)
    assert any(problem in found for found in problems), problems


# --- the sentences around a spot -------------------------------------------------------

THREE = "One came first. Then (Sommer, 2019) it rained. Last it stopped."


def window(text: str, spot: str, language: str = "en") -> tuple[str, str, str]:
    start = text.index(spot)
    ranges = sentence_window(text, start, start + len(spot), language)
    assert all(0 <= a <= b <= len(text) for a, b in ranges)
    assert ranges[0][1] <= ranges[1][0]
    assert ranges[1][1] <= ranges[2][0]
    return tuple(text[a:b] for a, b in ranges)  # type: ignore[return-value]


def test_a_spot_in_the_middle_sentence_has_a_sentence_on_either_side() -> None:
    assert window(THREE, "(Sommer, 2019)") == (
        "One came first.",
        "Then (Sommer, 2019) it rained.",
        "Last it stopped.",
    )
    start = THREE.index("(Sommer")
    assert sentence_window(THREE, start, start + 14, "en") == ((0, 15), (16, 46), (47, 63))


def test_a_spot_in_the_first_or_last_sentence_has_an_empty_range_at_the_blocks_edge() -> None:
    assert window(THREE, "One") == ("", "One came first.", "Then (Sommer, 2019) it rained.")
    assert sentence_window(THREE, 0, 3, "en")[0] == (0, 0)
    assert window(THREE, "stopped") == ("Then (Sommer, 2019) it rained.", "Last it stopped.", "")
    assert sentence_window(THREE, 55, 62, "en")[2] == (63, 63)


def test_a_block_of_one_sentence_has_nothing_before_or_after() -> None:
    assert window("  Only (Sommer, 2019) here \n", "2019") == ("", "Only (Sommer, 2019) here", "")


def test_a_spot_over_two_sentences_takes_both() -> None:
    text = "One came first. It ended in 2019. Then 12 came. Last it stopped."
    assert window(text, "2019. Then 12") == (
        "One came first.",
        "It ended in 2019. Then 12 came.",
        "Last it stopped.",
    )


def test_a_german_abbreviations_full_stop_ends_no_sentence() -> None:
    text = "Das war so. Es gilt z. B. im Sommer (2019) und ca. 3 m weit. Danach nicht."
    assert window(text, "(2019)", "de") == (
        "Das war so.",
        "Es gilt z. B. im Sommer (2019) und ca. 3 m weit.",
        "Danach nicht.",
    )


def test_a_position_in_the_white_space_after_a_sentence_goes_with_that_sentence() -> None:
    assert sentence_window(THREE, 15, 15, "en")[1] == (0, 15)


def test_an_empty_block_gives_three_empty_ranges() -> None:
    assert sentence_window("", 0, 0, "en") == ((0, 0), (0, 0), (0, 0))
    assert sentence_window(" \n ", 1, 2, "en") == ((1, 1), (1, 2), (2, 2))


@pytest.mark.parametrize(("start", "end"), [(-1, 2), (3, 2), (0, 99)])
def test_a_range_outside_the_text_is_refused(start: int, end: int) -> None:
    with pytest.raises(ValueError, match="outside"):
        sentence_window(THREE, start, end, "en")


def test_choices_move_to_their_blocks_places_in_a_smaller_document() -> None:
    """#1758: a doubt's id names its block; a smaller document numbers its blocks anew."""
    choices = (
        ("units:unit-or-variable:1:9-12", "b"),
        ("citations:citation-or-date:4:0-7", "a"),
        ("units:unit-or-variable:7:2-3", "a"),
        ("units:unit-or-variable:x:2-3", "a"),
        ("unnamed", "a"),
    )
    assert choices_moved(choices, {1: [0, 2], 4: [1]}) == (
        ("citations:citation-or-date:1:0-7", "a"),
        ("units:unit-or-variable:0:9-12", "b"),
        ("units:unit-or-variable:2:9-12", "b"),
    )
    assert choices_moved(choices, {}) == ()
