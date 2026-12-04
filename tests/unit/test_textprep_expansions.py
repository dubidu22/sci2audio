"""How often a term the paper defines is said in full (#346, #1703): the first `full_uses`
hearings in a chapter, or in the audiobook, are said in full, every later use is kept short
and read as printed. A hearing is a use said in full, a definition, or the long form written
out in the text; they are counted in the order the chosen chapters are read, a footnote
where it is heard (#119, #213)."""

from __future__ import annotations

import pytest

from sci2audio.core import Block, BlockKind, Document, Edit, EditKind, Span
from sci2audio.testing import make_document, rebuilt_from_script
from sci2audio.testing.regression import render
from sci2audio.textprep import (
    Category,
    Stage,
    Status,
    StepContext,
    StepRun,
    TextStep,
    choose_expansions,
    run_steps,
)
from sci2audio.textprep.acronyms import AcronymStep

P = BlockKind.PARAGRAPH
DEFINED = "We train a Multi-Layer Perceptron (MLP). The MLP has two layers. An MLP is small."


def run_of(*texts: str | Block, language: str = "en", **given: object) -> StepRun:
    blocks = [(P, text) if isinstance(text, str) else text for text in texts]
    document = make_document(blocks, language, **given)  # type: ignore[arg-type]
    return run_steps(document, StepContext(language), strict=True)


def each(run: StepRun) -> list[range]:
    """Every block a chapter of its own, in printed order."""
    return [range(n, n + 1) for n in range(len(run.document.blocks))]


def test_by_default_the_definition_is_the_first_hearing_and_later_uses_are_read_as_printed() -> (
    None
):
    run = run_of(DEFINED, "The MLP works. The MLP stops.")
    chosen = choose_expansions(run, [range(0, 1), range(1, 2)])
    assert render(chosen) == [
        "We train a Multi-Layer Perceptron, abbreviated as MLP. The MLP has two layers. "
        "An MLP is small.",
        "The Multi-Layer Perceptron works. The MLP stops.",
    ]


def test_kept_short_uses_get_their_own_status_and_leave_the_accepted_edits() -> None:
    run = run_of(DEFINED)
    chosen = choose_expansions(run, [range(0, 1)])
    kept = chosen.edits(Status.KEPT_SHORT)
    assert [run.document.text_of(edit.span) for edit in kept] == ["MLP", "An MLP"]
    assert not set(kept) & set(chosen.accepted)
    assert str(Status.KEPT_SHORT) == "kept-short"
    # the bridge is never dropped, and nothing else moves
    assert [o.edit for o in chosen.outcomes] == [o.edit for o in run.outcomes]
    assert ", abbreviated as MLP" in [edit.replacement for edit in chosen.accepted]


def test_the_first_n_hearings_are_said_in_full() -> None:
    run = run_of("A Multi-Layer Perceptron (MLP) is used. The MLP has layers. The MLP learns.")
    chosen = choose_expansions(run, each(run), full_uses=2)
    assert render(chosen) == [
        "A Multi-Layer Perceptron, abbreviated as MLP, is used. The Multi-Layer Perceptron "
        "has layers. The MLP learns."
    ]


def test_a_use_before_the_definition_is_a_hearing_too() -> None:
    run = run_of("The MLP is ours.", "A Multi-Layer Perceptron (MLP) is used. The MLP works.")
    chosen = choose_expansions(run, [range(0, 2)])
    assert render(chosen) == [
        "The Multi-Layer Perceptron is ours.",
        "A Multi-Layer Perceptron, abbreviated as MLP, is used. The MLP works.",
    ]


def test_the_long_form_written_out_is_a_hearing() -> None:
    run = run_of(DEFINED, "A multi-layer perceptron is old. The MLP is new.")
    chosen = choose_expansions(run, each(run))
    assert render(chosen)[1] == "A multi-layer perceptron is old. The MLP is new."


def test_the_written_out_long_form_counts_in_either_number() -> None:
    run = run_of(DEFINED, "Multi-layer perceptrons are old. The MLP is new.")
    chosen = choose_expansions(run, each(run))
    assert render(chosen)[1] == "Multi-layer perceptrons are old. The MLP is new."


def test_the_definition_s_own_long_form_is_one_hearing_not_two() -> None:
    run = run_of(DEFINED)
    chosen = choose_expansions(run, each(run), full_uses=2)
    assert render(chosen) == [
        "We train a Multi-Layer Perceptron, abbreviated as MLP. The Multi-Layer Perceptron has "
        "two layers. An MLP is small."
    ]
    short_first = run_of("MLP (Multi-Layer Perceptron) is ours. The MLP works. The MLP stops.")
    assert render(choose_expansions(short_first, each(short_first), full_uses=2)) == [
        "MLP, short for Multi-Layer Perceptron, is ours. The Multi-Layer Perceptron works. "
        "The MLP stops."
    ]


def test_scope_audiobook_counts_once_over_the_chosen_chapters() -> None:
    run = run_of(DEFINED, "The MLP works. The MLP stops.")
    chosen = choose_expansions(run, each(run), scope="audiobook")
    assert render(chosen)[1] == "The MLP works. The MLP stops."


def test_scope_audiobook_counts_in_the_order_the_chapters_are_read() -> None:
    run = run_of(DEFINED, "The MLP works. The MLP stops.")
    chosen = choose_expansions(run, [range(1, 2), range(0, 1)], scope="audiobook")
    assert render(chosen) == [
        "We train a Multi-Layer Perceptron, abbreviated as MLP. The MLP has two layers. "
        "An MLP is small.",
        "The Multi-Layer Perceptron works. The MLP stops.",
    ]


def test_uses_in_chapters_not_chosen_count_as_nothing() -> None:
    run = run_of(DEFINED, "The MLP works. The MLP stops.")
    chosen = choose_expansions(run, [range(1, 2)], scope="audiobook")
    assert render(chosen)[1] == "The Multi-Layer Perceptron works. The MLP stops."
    # a chapter not chosen is left as the steps made it
    first = [o for o in chosen.outcomes if o.edit.span.block == 0]
    assert all(o.status is Status.ACCEPTED for o in first)


def test_a_long_form_in_a_removed_block_counts_as_nothing() -> None:
    running_head = Block(BlockKind.FURNITURE, "Multi-Layer Perceptron")
    run = run_of(DEFINED, running_head, "The MLP works.")
    chosen = choose_expansions(run, [range(1, 3)])
    assert render(chosen)[-1] == "The Multi-Layer Perceptron works."


def test_a_long_form_in_inline_code_counts_as_nothing() -> None:
    code = "Run `multi layer perceptron` now. The MLP works."
    run = run_of("A multi layer perceptron (MLP) is ours.", code, tags={1: [(4, 28, "code")]})
    chosen = choose_expansions(run, each(run))
    assert render(chosen)[1] == (
        "Run `multi layer perceptron` now. The multi layer perceptron works."
    )


class Claims(TextStep):
    """An earlier inline step that claims the first use of MLP, so that use is set aside."""

    id = "claims"
    languages = ("en",)
    category = Category.CITATIONS
    stage = Stage.INLINE

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        at = document.blocks[1].text.index("MLP")
        return [Edit(Span(1, at, at + 3), EditKind.REPLACE, "test", self.id, "the net")]


def test_set_aside_and_switched_off_edits_count_as_nothing() -> None:
    document = make_document([(P, "Multi-Layer Perceptron (MLP)"), (P, "An MLP. The MLP.")])
    run = run_steps(document, StepContext("en"), [Claims(), AcronymStep()], strict=True)
    assert render(choose_expansions(run, [range(1, 2)])) == [
        "Multi-Layer Perceptron, abbreviated as MLP",
        "An the net. The Multi-Layer Perceptron.",
    ]
    off = run_steps(document, StepContext("en"), switched_off={Category.ACRONYMS})
    assert choose_expansions(off, each(off)) == off


def test_a_footnote_read_at_its_mark_is_counted_where_it_is_heard() -> None:
    blocks = [
        (P, "Multi-Layer Perceptron (MLP) is ours."),
        (P, "The MLP works.1 Then the MLP stops."),
        Block(BlockKind.FOOTNOTE, "1 The MLP is old.", label="1"),
        (P, "The MLP ends."),
    ]
    document = make_document(blocks, tags={1: [(14, 15, "sup")]})
    run = run_steps(document, StepContext("en"), strict=True)
    assert run.read_at(2) == 1  # the note is read at its mark
    chapters = [range(0, 1), range(1, 2), range(2, 4)]
    assert render(choose_expansions(run, chapters, full_uses=2)) == [
        "Multi-Layer Perceptron, abbreviated as MLP, is ours.",
        "The Multi-Layer Perceptron works.",
        "Footnote 1. The Multi-Layer Perceptron is old.",
        "Then the MLP stops.",
        "The Multi-Layer Perceptron ends.",
    ]


def test_an_article_chosen_for_the_long_form_goes_back_with_a_use_kept_short() -> None:
    run = run_of(DEFINED, "An MLP and MLPs and an MLP-based net and the MLP's weights.")
    chosen = choose_expansions(run, [range(0, 2)])
    assert render(chosen)[1] == "An MLP and MLPs and an MLP-based net and the MLP's weights."


def test_a_german_term_is_kept_short_alike() -> None:
    run = run_of(
        "Wir nutzen Transport-Layer-Security (TLS). Die TLS hilft.",
        "Mit TLS geht es.",
        language="de",
    )
    chosen = choose_expansions(run, each(run))
    assert render(chosen) == [
        "Wir nutzen Transport-Layer-Security, kurz TLS. Die TLS hilft.",
        "Mit Transport-Layer-Security geht es.",
    ]


def test_without_a_use_said_in_full_the_run_comes_back_unchanged() -> None:
    run = run_of("Nothing is defined in this text. NASA flies.")
    assert choose_expansions(run, each(run)) is run


@pytest.mark.parametrize(("full_uses", "scope"), [(0, "chapter"), (6, "chapter"), (1, "words")])
def test_settings_outside_their_range_are_refused(full_uses: int, scope: str) -> None:
    run = run_of(DEFINED)
    with pytest.raises(ValueError, match=r"full_uses|scope"):
        choose_expansions(run, each(run), full_uses=full_uses, scope=scope)


def test_the_script_after_the_choice_reads_the_same_in_a_second_run() -> None:
    document = make_document(
        [
            (P, DEFINED),
            (P, "The MLP works, a multi-layer perceptron. MLPs and an MLP-based net."),
            (P, "MLP (Multi-Layer Perceptron) is said again. The MLP's weights."),
        ]
    )
    context = StepContext("en")
    for full_uses in (1, 2, 3):
        for scope in ("chapter", "audiobook"):
            run = run_steps(document, context, strict=True)
            chosen = choose_expansions(run, each(run), full_uses=full_uses, scope=scope)
            again = run_steps(rebuilt_from_script(document, chosen.script()), context)
            assert render(again) == render(chosen), (full_uses, scope)


def test_the_choice_is_the_same_each_time() -> None:
    run = run_of(DEFINED, "The MLP works. The MLP stops.")
    assert choose_expansions(run, each(run)) == choose_expansions(run, each(run))
