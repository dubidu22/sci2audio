"""The step runner: which edits are accepted, set aside or switched off (#63, D-61, Q15)."""

import re
from dataclasses import replace

import pytest
from core_strategies import documents, edits_on, overlaps, spans_in
from hypothesis import example, given, settings
from hypothesis import strategies as st

from sci2audio.core import (
    Block,
    BlockKind,
    Document,
    Edit,
    EditKind,
    Section,
    Span,
    apply_edits,
    check_edits,
)
from sci2audio.testing import make_document, rebuilt_from_script
from sci2audio.textprep import (
    BUILT_IN_STEPS,
    DEFAULT_SWITCHED_OFF,
    Category,
    Stage,
    Status,
    StepContext,
    StepError,
    TextStep,
    UnicodeStep,
    overlap,
    run_steps,
    spoken_text,
)
from sci2audio.textprep.characters import ACCENTS

EN = StepContext("en")


class Fixed(TextStep):
    """A step that proposes the edits it was given (with its own id filled in)."""

    def __init__(self, step_id, edits=(), *, stage=Stage.INLINE, category=Category.CITATIONS,
                 languages=("en",)):  # fmt: skip
        self.id = step_id
        self.stage = stage
        self.category = category
        self.languages = languages
        self.edits = [replace(edit, step=step_id) for edit in edits]

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        return list(self.edits)


def remove(block: int, start: int, end: int) -> Edit:
    return Edit(Span(block, start, end), EditKind.REMOVE, reason="test", step="x")


def say(block: int, start: int, end: int, text: str = "said") -> Edit:
    return Edit(Span(block, start, end), EditKind.REPLACE, reason="test", step="x",
                replacement=text)  # fmt: skip


def pause(block: int, at: int) -> Edit:
    return Edit(Span(block, at, at), EditKind.PAUSE, reason="test", step="x")


DOC = make_document([(BlockKind.PARAGRAPH, "Several studies (Smith, 2019) agree."),
                     (BlockKind.FURNITURE, "Journal 3:1-9")])  # fmt: skip


def test_the_earlier_step_wins_and_the_later_edit_is_set_aside_with_its_winner() -> None:
    first = Fixed("first", [remove(0, 16, 29)])
    second = Fixed("second", [say(0, 17, 22, "Smith and colleagues"), pause(0, 36)])
    run = run_steps(DOC, EN, [first, second], strict=True)
    assert [(o.edit.step, o.status) for o in run.outcomes] == [
        ("first", Status.ACCEPTED),
        ("second", Status.SET_ASIDE),
        ("second", Status.ACCEPTED),
    ]
    assert run.outcomes[1].won_by == first.edits[0]
    assert run.outcomes[0].category is Category.CITATIONS
    assert render_blocks(DOC, run.script()) == ["Several studies agree. [pause]", "Journal 3:1-9"]


def test_a_whole_block_removal_sets_aside_every_rule_inside_that_block() -> None:
    block = Fixed("furniture", [remove(1, 0, 13)], stage=Stage.BLOCK,
                  category=Category.PAGE_FURNITURE)  # fmt: skip
    inline = Fixed("inline", [say(1, 0, 7, "J."), pause(1, 7), pause(1, 13), pause(1, 0)])
    run = run_steps(DOC, EN, [block, inline], strict=True)
    # the block step claims the whole block: even marks at its two ends, which touch no
    # character, are set aside, so nothing is read where the block was removed (D-105)
    assert [o.status for o in run.outcomes] == [Status.ACCEPTED] + [Status.SET_ASIDE] * 4
    assert all(o.won_by == block.edits[0] for o in run.outcomes[1:])
    assert render_blocks(DOC, run.script())[1] == ""


def test_an_insertion_at_the_start_of_a_removed_block_is_not_read() -> None:
    block = Fixed("furniture", [remove(1, 0, 13)], stage=Stage.BLOCK,
                  category=Category.PAGE_FURNITURE)  # fmt: skip
    inline = Fixed("inline", [say(1, 0, 0, "Note: "), pause(1, 13), pause(0, 0)])
    run = run_steps(DOC, EN, [block, inline], strict=True)
    assert [o.status for o in run.outcomes] == [
        Status.ACCEPTED,
        Status.ACCEPTED,  # block 0 is not claimed
        Status.SET_ASIDE,
        Status.SET_ASIDE,
    ]
    assert [p for p in run.script() if p.span.block == 1] == []


def test_two_marks_at_one_position_overlap() -> None:
    run = run_steps(DOC, EN, [Fixed("a", [pause(0, 5)]), Fixed("b", [pause(0, 5)])], strict=True)
    assert [o.status for o in run.outcomes] == [Status.ACCEPTED, Status.SET_ASIDE]


def test_switched_off_edits_are_reported_and_block_nothing() -> None:
    off = Fixed("off", [remove(0, 16, 29)], category=Category.CITATIONS)
    on = Fixed("on", [say(0, 17, 22, "Smith")], category=Category.ABBREVIATIONS)
    run = run_steps(DOC, EN, [off, on], switched_off={Category.CITATIONS}, strict=True)
    assert [o.status for o in run.outcomes] == [Status.SWITCHED_OFF, Status.ACCEPTED]
    assert run.edits(Status.SWITCHED_OFF) == tuple(off.edits)
    assert run.accepted == tuple(on.edits)


class Seeing(Fixed):
    """A step that notes the context it was given."""

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        self.seen = context
        return []


def test_every_step_learns_which_categories_this_run_switched_off() -> None:
    # the runner fills StepContext.switched_off from its own argument (D-595); the caller's
    # context is not changed, and what the caller put in the field is replaced
    step = Seeing("seeing")
    given = StepContext("en", switched_off=frozenset({Category.NUMBERS_AND_UNITS}))
    run_steps(DOC, given, [step], switched_off={Category.FOOTNOTES}, strict=True)
    assert step.seen == StepContext("en", switched_off=frozenset({Category.FOOTNOTES}))
    assert given.switched_off == {Category.NUMBERS_AND_UNITS}
    run_steps(DOC, EN, [step], strict=True)
    assert step.seen.switched_off == DEFAULT_SWITCHED_OFF
    assert EN.switched_off == frozenset()


def test_ask_edits_are_accepted_and_read_the_original() -> None:
    ask = Edit(Span(0, 0, 7), EditKind.ASK, reason="unsure", step="x", replacement="Some")
    run = run_steps(DOC, EN, [Fixed("asker", [ask])], strict=True)
    assert run.edits(Status.ACCEPTED)[0].kind is EditKind.ASK
    assert spoken_text(run.script()).startswith("Several studies")


def test_steps_for_another_language_do_not_run() -> None:
    german = Fixed("german", [remove(0, 0, 7)], languages=("de",))
    any_language = Fixed("any", [remove(0, 8, 15)], languages=("*",))
    run = run_steps(DOC, StepContext("en-GB"), [german, any_language], strict=True)
    assert run.not_run == ("german",)
    assert [o.edit.step for o in run.outcomes] == ["any"]


class Raising(Fixed):
    def find(self, document: Document, context: StepContext) -> list[Edit]:
        raise KeyError("boom")


class Returning(Fixed):
    def __init__(self, step_id, value):
        super().__init__(step_id)
        self.value = value

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        return self.value


@pytest.mark.parametrize(
    ("step", "message"),
    [
        (Raising("bad"), "KeyError: 'boom'"),
        (Returning("bad", (remove(0, 0, 3),)), "find must return a list of Edit"),
        (Returning("bad", [remove(0, 0, 3)]), "names step 'x', not 'bad'"),
        (Fixed("bad", [remove(0, 0, 99)]), "ends after the block's text"),
        (Fixed("bad", [remove(5, 0, 1)]), "points at block 5"),
        (Fixed("bad", [remove(0, 0, 5), remove(0, 3, 8)]), "overlaps"),
        (Fixed("bad", [remove(0, 0, 5)], stage=Stage.BLOCK), "does not cover its block"),
    ],
)
def test_a_step_that_fails_or_breaks_the_rules_is_dropped_with_a_problem(
    step: TextStep, message: str
) -> None:
    good = Fixed("good", [remove(0, 30, 35)])
    steps = [step, good] if step.stage is Stage.BLOCK else [good, step]
    run = run_steps(DOC, EN, steps)
    assert [problem.step for problem in run.problems] == ["bad"]
    assert message in run.problems[0].message
    assert [o.edit.step for o in run.outcomes] == ["good"]
    with pytest.raises(StepError, match="bad"):
        run_steps(DOC, EN, steps, strict=True)


def test_steps_in_a_bad_order_are_refused() -> None:
    with pytest.raises(ValueError, match="block steps run first"):
        run_steps(DOC, EN, [Fixed("i"), Fixed("b", stage=Stage.BLOCK)])


def test_the_default_steps_are_the_built_in_ones() -> None:
    run = run_steps(DOC, EN, strict=True)
    assert run == run_steps(DOC, EN, BUILT_IN_STEPS, strict=True)
    assert [o.edit.step for o in run.outcomes] == ["page-furniture", "citations"]
    assert render_blocks(DOC, run.script()) == ["Several studies agree.", ""]
    # a document every built-in step has something to do in: each runs, in registry order
    every = make_document(
        [
            (BlockKind.FURNITURE, "12"),
            (BlockKind.PARAGRAPH, "Jane Roe2"),  # an affiliation mark in the title block
            (BlockKind.PARAGRAPH, "Noise matters.1"),
            (BlockKind.PARAGRAPH, "It took 5 mg, e.g. here."),
            Block(BlockKind.FOOTNOTE, "1 A note.", label="1"),
            Block(BlockKind.FORMULA, "x = 1 (2)", label="2"),
            (BlockKind.TABLE, "a b"),
            (BlockKind.CODE, "print(1)"),
            (BlockKind.HEADING, "References"),
            (BlockKind.PARAGRAPH, "Doe, J. (2020). A study."),
            (BlockKind.PARAGRAPH, "It is released at https://example.org/a."),
            (BlockKind.PARAGRAPH, "Noise (Smith, 2019) matters."),
            (BlockKind.PARAGRAPH, "An e\N{LATIN SMALL LIGATURE FFI}cient develop-\nment."),
            (BlockKind.PARAGRAPH, "It held (p < .05) in 3\u20135 cases."),
            (BlockKind.PARAGRAPH, "Shown, not hidden."),
            (BlockKind.PARAGRAPH, "Its input/output."),
            (BlockKind.PARAGRAPH, "A Data Logging Unit (DLU) ran."),
            Block(BlockKind.CAPTION, "TABLE I\nNoise levels", describes=6, label="TABLE I"),
        ],
        tags={1: [(8, 9, "sup")], 2: [(14, 15, "sup")], 14: [(5, 16, ("span", "hidden"))]},
        sections=[Section("References", 1, 8, 10)],
    )
    steps = [o.edit.step for o in run_steps(every, EN, strict=True).outcomes]
    assert list(dict.fromkeys(steps)) == [step.id for step in BUILT_IN_STEPS]


def test_footnote_texts_are_off_unless_switched_on() -> None:
    assert {c for c in Category if not c.on_by_default} == {Category.FOOTNOTE_TEXTS}
    assert {Category.FOOTNOTE_TEXTS} == DEFAULT_SWITCHED_OFF
    note = make_document([Block(BlockKind.FOOTNOTE, "1 A note.", label="1")])
    assert render_blocks(note, run_steps(note, EN, strict=True).script()) == ["Footnote 1. A note."]
    everything = run_steps(note, EN, switched_off=(), strict=True)
    assert render_blocks(note, everything.script()) == [""]


# ---- skipped silently (#2327, spec decisions 6 and 17) ----------------------------------

SILENT_DOC = make_document(
    [
        (BlockKind.PARAGRAPH, "The scores follow."),
        (BlockKind.TABLE, "Group n Mean\nA 12 3.4"),
        Block(BlockKind.CAPTION, "TABLE I\nMean scores", describes=1, label="TABLE I"),
        Block(BlockKind.FORMULA, "E = mc2 (4)", label="4"),
        (BlockKind.CODE, "print(1)"),
        (BlockKind.FIGURE, ""),  # a picture-only figure: its text is empty
        Block(BlockKind.CAPTION, "Figure 2: Minutes per group.", describes=5, label="Figure 2"),
        (BlockKind.FIGURE, ""),  # an unnamed figure with alt text
        (BlockKind.PARAGRAPH, "It held."),
    ],
    pictures={5: [""], 7: ["A bar chart of minutes per group"]},
)
NOTICE_KINDS = frozenset({Category.FORMULAS, Category.TABLES_AND_FIGURES, Category.CODE})
DOC_TABLE = make_document([(BlockKind.PARAGRAPH, "The scores follow."),
                           (BlockKind.TABLE, "Group n Mean")])  # fmt: skip


def test_a_silent_block_edit_claims_its_block_and_is_skipped_silently() -> None:
    block = Fixed("notices", [say(1, 0, 12, "A notice.")], stage=Stage.BLOCK,
                  category=Category.TABLES_AND_FIGURES)  # fmt: skip
    inline = Fixed("inline", [remove(0, 0, 4), pause(1, 0), say(1, 0, 5, "Groups"), pause(1, 12)])
    run = run_steps(DOC_TABLE, EN, [block, inline], strict=True,
                    skipped_silently={Category.TABLES_AND_FIGURES})  # fmt: skip
    assert [o.status for o in run.outcomes] == [
        Status.SKIPPED_SILENTLY,
        Status.ACCEPTED,  # block 0 is not claimed
        Status.SET_ASIDE,  # even the marks at the claimed block's two ends
        Status.SET_ASIDE,
        Status.SET_ASIDE,
    ]
    assert all(o.won_by == block.edits[0] for o in run.outcomes[2:])
    assert run.edits(Status.SKIPPED_SILENTLY) == tuple(block.edits)
    assert run.accepted == (inline.edits[0],)
    assert render_blocks(DOC_TABLE, run.script()) == ["scores follow.", ""]
    assert Status.SKIPPED_SILENTLY == "skipped-silently"


def test_skipped_silently_is_empty_by_default() -> None:
    run = run_steps(SILENT_DOC, EN, strict=True)
    assert run == run_steps(SILENT_DOC, EN, strict=True, skipped_silently=())
    assert run.edits(Status.SKIPPED_SILENTLY) == ()
    assert render_blocks(SILENT_DOC, run.script())[1] == "TABLE 1 is skipped."


@pytest.mark.parametrize(
    ("category", "blocks"),
    [
        # a table, a picture-only figure and an unnamed figure with alt text
        (Category.TABLES_AND_FIGURES, {1, 5, 7}),
        (Category.FORMULAS, {3}),
        (Category.CODE, {4}),
    ],
)
def test_a_silently_skipped_block_reads_nothing(category: Category, blocks: set[int]) -> None:
    today = run_steps(SILENT_DOC, EN, strict=True)
    silent = run_steps(SILENT_DOC, EN, strict=True, skipped_silently={category})
    # no piece at all where the item was: no notice, no alt text, no pause
    assert [p for p in silent.script() if p.span.block in blocks] == []
    assert {o.edit.span.block for o in silent.outcomes if o.status is Status.SKIPPED_SILENTLY} == (
        blocks
    )
    # every other block reads as today
    assert [p for p in silent.script() if p.span.block not in blocks] == [
        p for p in today.script() if p.span.block not in blocks
    ]


def test_every_notice_kind_skipped_silently_leaves_the_captions_and_the_prose() -> None:
    run = run_steps(SILENT_DOC, EN, strict=True, skipped_silently=NOTICE_KINDS)
    assert render_blocks(SILENT_DOC, run.script()) == [
        "The scores follow.",
        "",
        # a caption is read at its printed place, with its caption pause (decision 6)
        "TABLE 1: Mean scores",
        "",
        "",
        "",
        "Figure 2: Minutes per group.",
        "",
        "It held.",
    ]
    assert not any(piece.pause for piece in run.script())
    assert [o.status for o in run.outcomes if o.edit.step == "caption-pauses"] == [Status.ACCEPTED]


def test_a_category_both_switched_off_and_skipped_silently_is_refused() -> None:
    with pytest.raises(ValueError, match="tables-and-figures"):
        run_steps(SILENT_DOC, EN, switched_off={Category.TABLES_AND_FIGURES},
                  skipped_silently={Category.TABLES_AND_FIGURES})  # fmt: skip
    # the default switched-off categories count too
    with pytest.raises(ValueError, match="footnote-texts"):
        run_steps(SILENT_DOC, EN, skipped_silently={Category.FOOTNOTE_TEXTS})


def test_a_plugin_block_edit_in_a_silent_category_is_silenced_too() -> None:
    plugin = Fixed("plugin-diagrams", [say(1, 0, 12, "A diagram.")], stage=Stage.BLOCK,
                   category=Category.CODE)  # fmt: skip
    inline = Fixed("plugin-inline", [say(0, 0, 3, "These")], category=Category.CODE)
    run = run_steps(DOC_TABLE, EN, [plugin, inline], strict=True,
                    skipped_silently={Category.CODE})  # fmt: skip
    # only the block-stage edit is silenced: an inline edit of a silent category reads
    assert [o.status for o in run.outcomes] == [Status.SKIPPED_SILENTLY, Status.ACCEPTED]
    assert render_blocks(DOC_TABLE, run.script()) == ["These scores follow.", ""]


# ---- properties -------------------------------------------------------------------------


@st.composite
def proposals(draw: st.DrawFn, document: Document, step_id: str, stage: Stage) -> list[Edit]:
    """Valid edits one step could propose: inside their blocks, not overlapping each other."""
    if not document.blocks:
        return []
    edits: list[Edit] = []
    with_text = [i for i, block in enumerate(document.blocks) if block.text]
    for _ in range(draw(st.integers(1, 6))):
        if stage is Stage.BLOCK:
            index = draw(st.sampled_from(with_text or range(len(document.blocks))))
            span = Span(index, 0, len(document.blocks[index].text))
            if not span.end:
                continue
            edit = replace(draw(edits_on(span).filter(lambda e: e.kind is not EditKind.PAUSE)),
                           step=step_id)  # fmt: skip
        else:
            span = draw(spans_in(document))
            if with_text and not document.blocks[span.block].text and draw(st.booleans()):
                index = draw(st.sampled_from(with_text))  # mostly blocks with text
                length = len(document.blocks[index].text)
                start = draw(st.integers(0, length))
                span = Span(index, start, draw(st.integers(start, length)))
            edit = replace(draw(edits_on(span)), step=step_id)
        if not any(overlaps(edit.span, other.span) for other in edits):
            edits.append(edit)
    return edits


@st.composite
def runs(draw: st.DrawFn) -> tuple[Document, list[Fixed]]:
    document = draw(documents())
    stages = sorted(draw(st.lists(st.sampled_from([Stage.BLOCK, Stage.INLINE]), min_size=1,
                                  max_size=4)),
                    key=lambda stage: stage is Stage.INLINE)  # fmt: skip
    steps = []
    for number, stage in enumerate(stages):
        step_id = f"step-{number}"
        category = draw(st.sampled_from(Category))
        edits = draw(proposals(document, step_id, stage))
        steps.append(Fixed(step_id, edits, stage=stage, category=category, languages=("*",)))
    return document, steps


def greedy(steps: list[Fixed], switched_off: set[Category]) -> list[Edit]:
    """The overlap rule written plainly: in step order, keep what overlaps nothing kept and
    lies in no block a kept block-stage edit covers."""
    kept: list[Edit] = []
    claimed: set[int] = set()
    for step in steps:
        if step.category in switched_off:
            continue
        for edit in sorted(step.edits, key=lambda e: (e.span.block, e.span.start, e.span.end)):
            if edit.span.block in claimed:
                continue
            if not any(overlaps(edit.span, other.span) for other in kept):
                kept.append(edit)
                if step.stage is Stage.BLOCK:
                    claimed.add(edit.span.block)
    return kept


@given(runs(), st.sets(st.sampled_from(Category)))
def test_the_runner_settles_any_proposals_by_the_written_rule(
    case: tuple[Document, list[Fixed]], switched_off: set[Category]
) -> None:
    document, steps = case
    run = run_steps(document, StepContext(document.language), steps, switched_off,
                    strict=True)  # fmt: skip
    # every proposal is reported exactly once
    assert sorted(map(repr, (o.edit for o in run.outcomes))) == sorted(
        repr(edit) for step in steps for edit in step.edits
    )
    # the accepted edits are those of the plain greedy rule and always apply
    assert list(run.accepted) == greedy(steps, switched_off)
    check_edits(document, run.accepted)
    apply_edits(document, run.accepted)
    order = {step.id: number for number, step in enumerate(steps)}
    stages = {step.id: step.stage for step in steps}
    # a block an accepted block-stage edit covers holds no other step's accepted edit
    claimed = {e.span.block: e.step for e in run.accepted if stages[e.step] is Stage.BLOCK}
    assert all(claimed.get(e.span.block, e.step) == e.step for e in run.accepted)
    for outcome in run.outcomes:
        off = outcome.category in switched_off
        assert (outcome.status is Status.SWITCHED_OFF) is off
        if outcome.status is Status.SET_ASIDE:
            winner = outcome.won_by
            assert winner in run.accepted
            claims = (
                stages[winner.step] is Stage.BLOCK and winner.span.block == outcome.edit.span.block
            )
            assert overlap(winner.span, outcome.edit.span) or claims
            assert order[winner.step] < order[outcome.edit.step]
        else:
            assert outcome.won_by is None


@given(runs(), st.sampled_from(Category))
def test_switching_a_category_off_is_like_leaving_its_steps_out(
    case: tuple[Document, list[Fixed]], category: Category
) -> None:
    document, steps = case
    context = StepContext(document.language)
    switched = run_steps(document, context, steps, {category}, strict=True)
    without = run_steps(document, context, [s for s in steps if s.category is not category],
                        (), strict=True)  # fmt: skip
    assert switched.accepted == without.accepted
    assert switched.script() == without.script()
    # the other steps' outcomes, statuses and winners included, are those of the run without
    assert [o for o in switched.outcomes if o.category is not category] == list(without.outcomes)


@given(runs(), st.sets(st.sampled_from(Category)), st.sets(st.sampled_from(Category)))
def test_skipping_silently_only_silences_the_accepted_block_edits_of_its_categories(
    case: tuple[Document, list[Fixed]], switched_off: set[Category], silent: set[Category]
) -> None:
    document, steps = case
    context = StepContext(document.language)
    silent -= switched_off
    today = run_steps(document, context, steps, switched_off, strict=True)
    # with nothing skipped silently every run is today's (spec decision 17)
    assert run_steps(document, context, steps, switched_off, strict=True,
                     skipped_silently=()) == today  # fmt: skip
    run = run_steps(document, context, steps, switched_off, strict=True,
                    skipped_silently=silent)  # fmt: skip
    stages = {step.id: step.stage for step in steps}
    assert list(run.outcomes) == [
        replace(o, status=Status.SKIPPED_SILENTLY)
        if o.status is Status.ACCEPTED
        and o.category in silent
        and stages[o.edit.step] is Stage.BLOCK
        else o
        for o in today.outcomes
    ]
    quiet = {edit.span.block for edit in run.edits(Status.SKIPPED_SILENTLY)}
    assert run.script() == tuple(p for p in today.script() if p.span.block not in quiet)


@given(documents())
@example(make_document([(BlockKind.PARAGRAPH, "e.g.=1 and approx.\u21d21")], "en"))  # #972
@example(make_document([(BlockKind.PARAGRAPH, "So A \u21d0==> 3x.")], "en"))  # #984
@example(make_document([(BlockKind.PARAGRAPH, "So A > 3x and e.g. < 3x.")], "en"))  # #988
@example(make_document([(BlockKind.PARAGRAPH, "So A = \u2212 3x.")], "en"))  # #997
@example(make_document([(BlockKind.PARAGRAPH, "Kapitel I. und II.")], "de"))  # #996
@example(make_document([(BlockKind.PARAGRAPH, "00X\u00b8")], "en"))  # #550
@example(make_document([(BlockKind.PARAGRAPH, "00X\u02d8")], "en"))  # #550
@example(make_document([(BlockKind.PARAGRAPH, "00X` y")], "en"))  # #550: a grave is never dropped
@example(
    make_document(
        [(BlockKind.PARAGRAPH, "It is 3x (Smith, 2019) faster, as Marasovic\u00b4 (2019) showed.")],
        "en",
    )
)  # #127
@example(make_document([(BlockKind.PARAGRAPH, "R\u00b2\u00b4 = 0.5")], "en"))  # #127
@example(make_document([(BlockKind.PARAGRAPH, "x\u00b4` y")], "en"))  # #127
@example(make_document([(BlockKind.PARAGRAPH, "Sec. 3 \u2013 2.5 m\u00b2 here.")], "en"))  # #617
@example(make_document([(BlockKind.PARAGRAPH, "We read Fig. 2 \u2013 5 km/h here.")], "en"))  # #617
@example(make_document([(BlockKind.PARAGRAPH, "Section 3 \u2013 2.5 m\u00b2")], "en"))  # #617
@example(make_document([(BlockKind.PARAGRAPH, "See Figures 2\u20133B here.")], "en"))  # #1366
@example(make_document([(BlockKind.PARAGRAPH, "See Figs. 2\u20135km here.")], "en"))  # #1366
@example(make_document([(BlockKind.PARAGRAPH, "See Figs. 2\u20133 and 5 A.")], "en"))  # #1366
@example(make_document([(BlockKind.PARAGRAPH, "In Figs. 1\u20133 s is the time")], "en"))  # #1366
@example(make_document([(BlockKind.PARAGRAPH, "0-\u00a8\n0")], "en"))  # #1948
@example(make_document([(BlockKind.PARAGRAPH, "Siehe [1] bzw [2].")], "de"))  # #2147
@example(make_document([(BlockKind.PARAGRAPH, "<-\n0")], "en"))  # #2153
@example(make_document([(BlockKind.PARAGRAPH, "x >-\n3 y")], "en"))  # #2153
@example(make_document([(BlockKind.PARAGRAPH, "x =-\n3 y")], "en"))  # #2153
@example(make_document([(BlockKind.PARAGRAPH, "x <-\n3 y")], "de"))  # #2153
@example(make_document([(BlockKind.PARAGRAPH, "0<\u00a50")], "en"))  # #3087
@example(make_document([(BlockKind.PARAGRAPH, "0A\u00b2\u00db")], "en"))  # #3098
def test_the_built_in_steps_never_fail_and_are_idempotent(document: Document) -> None:
    context = StepContext(document.language)
    first = run_steps(document, context, strict=True)
    check_edits(document, first.accepted)
    script = first.script()
    rebuilt = rebuilt_from_script(document, script)
    second = run_steps(rebuilt, context, strict=True)
    assert render_blocks(rebuilt, second.script()) == render_blocks(document, script)
    # a note read at its mark (#213) stays where the first run read it: its mark is gone
    # from the text the voice read, so the second run moves nothing (#307)
    assert [e for e in second.accepted if e.kind is EditKind.MOVE] == []


# pieces around a lone acute (#127) or a spacing accent after an X read as times (#550):
# what other steps read beside it (an X read as times, abbreviations, units, citations,
# links, quotes and code) must see the text the characters step leaves, or a second run
# reads differently. A grave is never dropped (#1332).
_CODE_PIECES = [
    "`$HOME`", "`-v`", "`~/bin`", "`don't`", "`print('hi')`", "`(a, b)`", "`x`", "`.git`",
]  # fmt: skip
_ACCENT_PIECES = [
    "\u00b4", "\u00b8", "`", "``", "''", "'", "'s", " ", " ", ",", ".", ";", "(", ")", "=",
    "<", "-", "x", "X", "3", "3x", "00X", "\u00b2", "R", "Marasovic", "Smith", "M\u00fcller",
    "MIT", "i.e.", "e.g.", "cf.", "d.h.", "z.B.", "5\u00b0", "50 %", "5 \u20ac", "5 m",
    "(Marasovic\u00b4, 2019)", "(Smith, 2019) ", "Marasovic\u00b4 (2019) ",
    "Smith\u00b4's (2019) ", "(2019) ", "et al.", "and", "said", "https://a.org/x",
    "TeX ``quote''", *_CODE_PIECES,
    # a unit or sign read as words before a bracket, and accents joined to a name (#1329)
    "5 \u00b0C", "4\u00d7", "[2]", " [2]", "Garc\u00b4\u0131a", "s", "5 kg", "10 kHz",
    # a sign after a power or a unit read as words (#1333)
    "x^2", "5 m3", " = ", "\u2264", "\u00b1",
    # an abbreviation with a dropped accent glued after it (#2194)
    "z.B.\u02c6", "i.e.\u02c6", "d.h.\u02c7\u02da",
]  # fmt: skip
_PIECES = st.lists(st.sampled_from(_ACCENT_PIECES), max_size=4).map("".join)
# the accents dropped after a letter: the acute, and those after an X read as times
_DROPPED = ["\u00b4", "\u00b8", "\u02d8", "\u00a8"]
_LONE = re.compile("[" + "".join(ACCENTS) + "](?![^\\W_])")


@given(
    st.tuples(
        st.tuples(_PIECES, st.sampled_from(_DROPPED), _PIECES).map("".join),
        st.sampled_from(["en", "de"]),
    )
)
@example(("(Marasovic\u00b4, 2019)", "en"))
@example(("Smith\u00b4's (2019) work", "en"))
@example(("Marasovic\u00b4https://a.org/x", "en"))
@example(("It is 5 m3\u00b4 here.", "en"))
@example(("00X\u00b8 and Set `$HOME` first.", "en"))
@example(("2X\u00b4s", "en"))  # #1329
@example(("5 \u00b0C\u00b4 (2019)", "en"))  # #1329
@example(("In 4\u00d7\u00b4 [2]", "en"))  # #1329
@example(("5 m\u00b4 (2019)", "de"))  # #1329
@example(("\u00b4z.B.", "de"))  # #1329
@example(("\u00b4Marasovic (2019)", "en"))  # #1329
@example(("(Marasovic\u00b4, 2019)Lee", "en"))  # #1329: a citation glued to the next word
@example(("the 5 kg\u00b4s mass", "en"))  # #1329: an apostrophe after a unit
@example(("die 5 m\u00b4s", "de"))  # #1329
@example(("\u00b4\u00b8cf.-MIT", "en"))  # #1350: an accent before an accent and a letter
@example(("`$HOME`\u00b8\u00b4i.e.`~/bin`", "en"))  # #1350
@example(("x =\u00a8\u00b4s", "en"))  # #1350
@example(("\u00b4[2]\u00b8cf.", "en"))  # #1350: a removed citation between the two
@example(("4\u00d7https://a.org/x\u00b8 = (", "en"))  # #1989: "=" judged past the link
@example(("d.h.https://a.org/x\u00b4z.B.", "de"))  # #2122: an abbreviation before a link
@example(("d.h.\u00b4(Marasovic\u00b4, 2019),\u00b4\u00b4", "en"))  # #1973
@example(("d.h.\u00b4(Marasovic, 2019),\u00b4\u00b4", "en"))  # #1973
@example(("so.\u00b4(Smith\u00b4, 2019),\u00b4\u00b4 x", "en"))  # #1973
@example(("\u00b4z.B.\u02c6", "de"))  # #2194: an accent after the abbreviation, dropped
@example(("\u00b8d.h.\u02c7\u02daSch", "de"))  # #2194
@example(("\u00b4i.e.\u02c6 here", "en"))  # #2194
@example(("3x\u00b8[2]", "en"))  # #2192: an accent dropped between "Nx" and a bracket
@example(("https://a.org/x[2]\u00b4(Marasovic\u00b4, 2019)", "en"))  # #2860
@example(("R\u00b4(Marasovic\u00b4, 2019)Marasovic\u00b4 (2019) ", "en"))  # #3030
@example(("R\u00b4(Marasovic\u00b4, 2019)Smith\u00b4's (2019) ", "en"))  # #3030
@example(("x\u00b8\u00b4 = ", "en"))  # #3055: a prime only without the accent before it
@example(("x\u00b8\u00b4 = 3", "en"))  # #3055
@settings(deadline=None)  # two full runs of every step per example
def test_a_lone_accent_never_makes_a_second_run_read_differently(case: tuple[str, str]):
    text, language = case
    first, second = _two_runs(text, language)
    if first == second:
        return
    # the accents add no difference of their own: the text reads differently without its
    # lone accents too ("5°(2019)", no accent in it), not necessarily in the same way
    plain = _LONE.sub("", text)
    plain_first, plain_second = _two_runs(plain, language)
    assert plain_first != plain_second, f"{text!r}: only its accents make the runs differ"


# the reading of the same text without the lone accent before the bracket, on both runs:
# the citation takes the comma after it along, and since #1350 the two accents after it
# with no letter to join go too (#1973)
@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("d.h.\u00b4(Marasovic\u00b4, 2019),\u00b4\u00b4", "d.h."),
        ("d.h.\u00b4(Marasovic, 2019),\u00b4\u00b4", "d.h."),
        ("so.\u00b4(Smith\u00b4, 2019),\u00b4\u00b4 x", "so. x"),
        ("d.h.\u00b4[2],\u00b4\u00b4", "d.h."),
        ("d.h.\u00b4(Marasovic, 2019)\u00b4\u00b4", "d.h."),
    ],
)
def test_a_lone_accent_before_a_citation_before_accents_reads_as_without_it(
    printed: str, said: str
):
    without = printed.replace("\u00b4(", "(", 1).replace("\u00b4[", "[", 1)
    assert _two_runs(without, "en") == ([said], [said])
    assert _two_runs(printed, "en") == ([said], [said])


# the accent is dropped only because another step reads what is before it as words (a unit,
# an X read as times, a digit read as a power), so the steps that read the sign after it must
# read without it on a first run, as a second run does (#1333)
@pytest.mark.parametrize(
    "text",
    [
        "5 m\u00b8=x", "5 m3\u00b4=x", "5 m3\u00b4 = 3", "5 m\u00b8 = 3", "x^2\u00b4 = 3",
        "5 kg\u02d8 = 3", "See 5 m\u02d8 = 3", "5 m3\u02da = 3", "As shown (5 m3\u02d9 = 3)",
        "The value x^2\u00b8 = 3", "00X\u00b8 = 3", "5 m\u00b8 < 3", "5 m\u00b8 \u2264 3",
        "5 m\u00b8 \u2248 3",
    ],
)  # fmt: skip
def test_a_sign_after_an_accent_dropped_after_a_unit_reads_the_same_twice(text: str):
    first, second = _two_runs(text, "en")
    assert first == second


# the risky pieces together: what another step reads as words, any accent, a sign glued or
# spaced, and what follows
_READ_AS_WORDS = ["5 m", "5 m3", "x^2", "00X", "5 kg", "See 5 m", "5 \u00b0C", "4\u00d7", "R\u00b2",
                  "5 m\u00b2", "(5 m3", "5 Pa", "Marasovic", "x", "3"]  # fmt: skip
_SIGNS = ["=", "<", ">", "\u2264", "\u2265", "\u2248", "\u00b1", "~", "\u00d7", "-", "/", ""]


@given(
    st.tuples(
        st.sampled_from(_READ_AS_WORDS),
        st.sampled_from(sorted(ACCENTS)),
        st.sampled_from(["", " "]),
        st.sampled_from(_SIGNS),
        st.sampled_from(["", " "]),
        st.sampled_from(["3", "x", "y", "here", ".05", "3)", "(2019)"]),
    ).map("".join),
    st.sampled_from(["en", "de"]),
)
@example("00X\u00a8/here", "en")  # #1390
@example("R\u00b2\u02c6=3", "en")  # #2709: nor does a power end in one
@example("5 \u00b0C\u02c6=3", "en")  # #2709: the "C" of a unit is no symbol
@settings(deadline=None)  # two full runs of every step per example
def test_a_sign_after_a_dropped_accent_reads_the_same_twice(text: str, language: str):
    first, second = _two_runs(text, language)
    if first == second:
        return
    plain = _LONE.sub("", text)
    plain_first, plain_second = _two_runs(plain, language)
    assert plain_first != plain_second, f"{text!r}: only its accents make the runs differ"


# an accent right before another accent is not read unless the two compose with the letter
# after them, so it never finds another neighbour on a second run (#1350)
@pytest.mark.parametrize("text", ["\u00b4\u00b8cf.-MIT", "\u00b4[2]\u00b8cf."])
def test_an_accent_before_an_accent_and_a_letter_reads_the_same_twice(text: str):
    first, second = _two_runs(text, "en")
    assert first == second


def test_a_sign_before_an_accent_before_an_accent_and_a_letter_reads_the_same_twice():
    # #1913: the accents before a letter are an operand, so "=" is read on the first run too
    first, second = _two_runs("x =\u00a8\u00b4s", "en")
    assert first == second


def test_a_sign_after_a_citation_after_a_unit_reads_the_same_twice():
    first, second = _two_runs("It is 5 \u00b0C (Smith, 2019) > 3x here.", "en")
    assert first == second


@pytest.mark.parametrize(
    ("text", "language"),
    [("It is 5 \u00b0C (2019) > 3x here.", "en"), ("Es sind 5 m (2019) > 3x hier.", "de")],
)
def test_a_sign_after_a_year_after_a_measurement_reads_the_same_twice(text: str, language: str):
    # the year is content, kept on both runs, so both runs compare after it (#1329)
    first, second = _two_runs(text, language)
    assert first == second
    assert "(2019)" in first[0]


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("Tabelle 2 Newton (1687) zeigt es.", "Tabelle 2 Newton zeigt es."),
        ("Im Jahr 1687 Newton (1687).", "Im Jahr 16 hundert 87 Newton."),
        ("Kapitel 2 Watt (2019)", "Kapitel 2 Watt"),
        ("Tabelle 2 Hertz (1887) zeigt es.", "Tabelle 2 Hertz zeigt es."),
        ("Tabelle 2 Pascal (1647) zeigt es.", "Tabelle 2 Pascal zeigt es."),
        ("Tabelle 2 Kelvin (1848) zeigt es.", "Tabelle 2 Kelvin zeigt es."),
        ("Tabelle 2 Ohm (1827) zeigt es.", "Tabelle 2 Ohm zeigt es."),
        ("Abb. 2 Newton (1687) zeigt es.", "Abbildung 2 Newton zeigt es."),
        ("Im Jahr 2019 Watt (2019) kam es.", "Im Jahr 2019 Watt kam es."),
    ],
)
def test_a_german_unit_name_after_a_label_number_or_a_year_is_an_author(printed: str, said: str):
    # a label's number or a year counts nothing, so the unit word after it is a name before
    # its citation, as in English and as any other name there (#1362)
    first, second = _two_runs(printed, "de")
    assert first == second
    assert first == [said]


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("Fig. 2 degrees Celsius (1742) shows it.", "Figure 2 degrees Celsius shows it."),
        ("It is 5 degrees Celsius (2019) here.", "It is 5 degrees Celsius (2019) here."),
    ],
)
def test_an_english_unit_name_after_a_label_number_is_an_author(printed: str, said: str):
    # the label words are the units step's, in either language (#1362)
    first, second = _two_runs(printed, "en")
    assert first == second
    assert first == [said]


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("Es sind 5 Newton (2019).", "Es sind 5 Newton (2019)."),
        ("Es sind 5 N (2019).", "Es sind 5 Newton (2019)."),
        ("Eine Kraft von 1687 Newton (2019).", "Eine Kraft von 1687 Newton (2019)."),
        ("Es sind 1.687 N (2019).", "Es sind 1687 Newton (2019)."),
    ],
)
def test_a_german_year_after_a_measurement_in_a_unit_name_stays(printed: str, said: str):
    # a bare year after a real measurement is content (#1329), with an eponym unit too (#1362)
    first, second = _two_runs(printed, "de")
    assert first == second
    assert first == [said]


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("[2]3x(Smith, 2019)", "en"),
        ("[2]3x(M\u00fcller, 2019)", "de"),
        ("z.B.(M\u00fcller, 2019)00X(Smith, 2019) ", "de"),
    ],
)
def test_the_citations_the_units_step_asks_about_never_fail(text: str, language: str):
    # the units step asks the citations step where a citation after "3x" goes, which must
    # not ask the units step back about the "3" after "[2]", and may ask whether "z.B."
    # reads its full stop (#1329)
    first, second = _two_runs(text, language)
    assert first == second


@pytest.mark.parametrize(
    "text", ["d.h.https://a.org/x\u00b4z.B.", "Jh.\u21d21 und S.https://a.org/x 12."]
)
def test_the_abbreviations_before_a_citation_may_ask_where_links_go(text: str):
    # the statistics step, and the citation guess through it, asks the abbreviations before
    # citations, which look past links and so ask the links kind: their entry names it (#2122)
    first, second = _two_runs(text, "de")
    assert first == second


def _two_runs(text: str, language: str) -> tuple[list[str], list[str]]:
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    context = StepContext(language)
    script = run_steps(document, context, strict=True).script()
    rebuilt = rebuilt_from_script(document, script)
    second = run_steps(rebuilt, context, strict=True)
    return render_blocks(document, script), render_blocks(rebuilt, second.script())


# inline code: the step never drops one of its graves (#1332)
_CODE_TEXT = st.text(
    st.characters(blacklist_categories=("Cs", "Cc", "Zs", "Zl", "Zp"), blacklist_characters="`"),
    min_size=1,
    max_size=6,
)


@given(
    st.sampled_from(["", "Set ", "Use (", "x ", '"', "see "]),
    _CODE_TEXT,
    st.sampled_from(["", " first.", ") here", ", and x", "\u00b4 y", "` y"]),
    st.sampled_from(["en", "de"]),
)
@example("Use ", "don't", " here.", "en")
@example("Setze ", "$HOME", " zuerst.", "de")
def test_both_graves_of_inline_code_stay_together(
    lead: str, code: str, tail: str, language: str
) -> None:
    text = f"{lead}`{code}`{tail}"
    opening, closing = len(lead), len(lead) + len(code) + 1
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    edits = UnicodeStep().find(document, StepContext(language))
    touched = {at for e in edits for at in range(e.span.start, e.span.end)}
    assert opening not in touched, text
    assert closing not in touched, text


def render_blocks(document: Document, script) -> list[str]:
    return [
        spoken_text([piece for piece in script if piece.span.block == index], show_pauses=True)
        for index in range(len(document.blocks))
    ]
