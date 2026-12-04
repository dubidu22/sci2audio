"""The acronyms step (#346, #1701): a term the paper defines as `Long Form (ABBR)` is
introduced with a bridge at its definition and said in full at each later bare use. English
only so far; a term the paper does not define is read as printed."""

from __future__ import annotations

import itertools

import pytest
from hypothesis import given
from hypothesis import strategies as st

from sci2audio.core import Block, BlockKind, Edit, EditKind, FurnitureRole, Section
from sci2audio.testing import check_text_step, make_document, rebuilt_from_script
from sci2audio.testing.regression import render
from sci2audio.textprep import (
    DEFAULT_SWITCHED_OFF,
    TEXT_STEP_API,
    cut_utterances,
    registry,
    run_steps,
    spoken_text,
)
from sci2audio.textprep.acronyms import AcronymStep
from sci2audio.textprep.readings import readings_of
from sci2audio.textprep.steps import Category, Stage, StepContext

STEP = AcronymStep()
MLP = "We train a Multi-Layer Perceptron (MLP). The MLP has two layers."
BlockLike = Block | tuple[BlockKind | str, str]


def lines(*blocks: BlockLike | str, language: str = "en", **given: object) -> list[str]:
    """The script of the whole chain of built-in steps, one line per block that is read."""
    made = [(BlockKind.PARAGRAPH, block) if isinstance(block, str) else block for block in blocks]
    document = make_document(made, language, **given)  # type: ignore[arg-type]
    return render(run_steps(document, StepContext(language), strict=True))


def read(text: str, language: str = "en") -> str:
    (line,) = lines(text, language=language)
    return line


def edits(text: str, language: str = "en") -> list[Edit]:
    return STEP.find(make_document([(BlockKind.PARAGRAPH, text)], language), StepContext(language))


def test_the_step_is_an_inline_step_of_its_own_category_between_abbreviations_and_slashes() -> None:
    assert (STEP.id, STEP.stage, STEP.category) == ("acronyms", Stage.INLINE, Category.ACRONYMS)
    assert (Category.ACRONYMS.value, Category.ACRONYMS.label) == ("acronyms", "Acronyms")
    assert Category.ACRONYMS not in DEFAULT_SWITCHED_OFF
    order = [step.id for step in registry.BUILT_IN_STEPS]
    at = order.index("acronyms")
    assert order[at - 1 : at + 2] == ["abbreviations", "acronyms", "slashes"]
    assert (TEXT_STEP_API, STEP.api_version) == (1, 1)


def test_a_definition_is_read_with_a_bridge_and_each_later_use_in_full() -> None:
    assert read(MLP) == (
        "We train a Multi-Layer Perceptron, abbreviated as MLP. "
        "The Multi-Layer Perceptron has two layers."
    )


def test_each_edit_s_span_is_the_printed_bracket_or_the_printed_short_form() -> None:
    bridge, use = edits(MLP)
    assert (bridge.kind, use.kind) == (EditKind.REPLACE, EditKind.REPLACE)
    assert MLP[bridge.span.start : bridge.span.end] == " (MLP)"
    assert MLP[use.span.start : use.span.end] == "MLP"
    assert (bridge.replacement, use.replacement) == (
        ", abbreviated as MLP",
        "Multi-Layer Perceptron",
    )
    assert {bridge.step, use.step} == {"acronyms"}
    assert bridge.reason == 'the definition "(MLP)" is read ", abbreviated as MLP"'
    assert use.reason == '"MLP" is said in full, as the paper defines it: "Multi-Layer Perceptron"'


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # a closing comma, unless a punctuation mark or the block's end follows
        (
            "A Multi-Layer Perceptron (MLP) is trained.",
            "A Multi-Layer Perceptron, abbreviated as MLP, is trained.",
        ),
        ("a Multi-Layer Perceptron (MLP)", "a Multi-Layer Perceptron, abbreviated as MLP"),
        ("a Multi-Layer Perceptron (MLP), a", "a Multi-Layer Perceptron, abbreviated as MLP, a"),
        ("a Multi-Layer Perceptron (MLP): a", "a Multi-Layer Perceptron, abbreviated as MLP: a"),
        ("a Multi-Layer Perceptron(MLP) is", "a Multi-Layer Perceptron, abbreviated as MLP, is"),
        (
            "(a Multi-Layer Perceptron (MLP)) is",
            "(a Multi-Layer Perceptron, abbreviated as MLP) is",
        ),
        # the bridge says the bracket as printed, and so is a use
        (
            "We use pre-trained language models (PLMs). The PLMs are large; a PLM is not.",
            "We use pre-trained language models, abbreviated as PLMs. The pre-trained language "
            "models are large; a PLM is not.",
        ),
        # the long form keeps its printed case
        (
            "A Hidden Markov Model (HMM) is used. HMM states are hidden.",
            "A Hidden Markov Model, abbreviated as HMM, is used. Hidden Markov Model states are "
            "hidden.",
        ),
        # a citation after the bracket goes first, as a second run sees it
        (
            "Verb Phrase Ellipsis (VPE)(Bos and Spenader, 2011): it is",
            "Verb Phrase Ellipsis, abbreviated as VPE: it is",
        ),
        # the bracket goes on with citations: the short form is its first item (ruling of
        # 4 Dec 2026)
        (
            "We use recurrent neural network grammars (RNNGs; Dyer et al., 2016; Kuncoro et "
            "al., 2017) here. RNNGs are slow.",
            "We use recurrent neural network grammars, abbreviated as RNNGs, here. Recurrent "
            "neural network grammars are slow.",
        ),
        # ... or with words, which stay, the bracket's signs said as commas
        (
            "a Multi-Layer Perceptron (MLP; see Section 2) is",
            "a Multi-Layer Perceptron, abbreviated as MLP; see Section 2, is",
        ),
        (
            "a Multi-Layer Perceptron (MLP, our baseline). The MLP is",
            "a Multi-Layer Perceptron, abbreviated as MLP, our baseline. The Multi-Layer "
            "Perceptron is",
        ),
        # every definition gets its bridge
        (
            "A Multi-Layer Perceptron (MLP) is old. Our Multi-Layer Perceptron (MLP) is new.",
            "A Multi-Layer Perceptron, abbreviated as MLP, is old. Our Multi-Layer Perceptron, "
            "abbreviated as MLP, is new.",
        ),
        # the long form is said as the other steps read it at the definition
        (
            "the Policy Language Understanding Evalua-\ntion (PLUE) benchmark. PLUE is new.",
            "the Policy Language Understanding Evaluation, abbreviated as PLUE, benchmark. "
            "Policy Language Understanding Evaluation is new.",
        ),
    ],
)
def test_the_bridge_and_the_long_form_as_they_are_said(printed: str, said: str) -> None:
    assert read(printed) == said


@pytest.mark.parametrize(
    "printed",
    [
        "The MLP has two layers.",  # a term the paper does not define
        "A text-to-text transformer (T5A) is used. The T5A is large.",  # a digit
        "A Convolutional Network (ConvNet) is used. The ConvNet is large.",  # mixed case
        "A verb-phrase ellipsis (VP ellipsis) is rare. A VP is not.",  # the bracket holds more
    ],
)
def test_a_term_the_paper_does_not_define_strictly_is_read_as_printed(printed: str) -> None:
    assert read(printed) == printed
    assert edits(printed) == []


def test_a_german_document_is_read_as_printed_until_the_next_ticket() -> None:
    printed = "Die Transport-Layer-Security (TLS) ist alt. TLS ist sicher."
    assert read(printed, "de") == printed
    assert edits(printed, "de") == []
    assert not STEP.handles("de")


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # a use before the definition is read as printed in this ticket
        (
            "The MLP is old. We train a Multi-Layer Perceptron (MLP).",
            "The MLP is old. We train a Multi-Layer Perceptron, abbreviated as MLP.",
        ),
        # the forms of the next ticket (#1702): plural, possessive, compound, the article
        (
            "A Multi-Layer Perceptron (MLP) is used. MLPs are old, the MLP's layers and "
            "MLP-based models too; an MLP is small.",
            "A Multi-Layer Perceptron, abbreviated as MLP, is used. MLPs are old, the MLP's "
            "layers and MLP-based models too; an MLP is small.",
        ),
        # glued to a slash, a full stop inside a name or a digit: no bare use
        (
            "A Multi-Layer Perceptron (MLP) is used. See MLP/CNN, MLP.py, MLP2 and e-MLP.",
            "A Multi-Layer Perceptron, abbreviated as MLP, is used. See MLP/CNN, MLP.py, MLP2 "
            "and e-MLP.",
        ),
        # another case is another word
        (
            "A Multi-Layer Perceptron (MLP) is used. The mlp package and the Mlp class.",
            "A Multi-Layer Perceptron, abbreviated as MLP, is used. The mlp package and the "
            "Mlp class.",
        ),
    ],
)
def test_only_a_bare_use_after_the_definition_is_said_in_full(printed: str, said: str) -> None:
    assert read(printed) == said


def test_a_use_in_a_later_block_is_said_in_full_and_one_in_an_earlier_block_is_not() -> None:
    assert lines(
        (BlockKind.HEADING, "The MLP"),
        "We train a Multi-Layer Perceptron (MLP).",
        (BlockKind.HEADING, "Why an MLP and why the MLP"),
        "The MLP (two layers) is small.",
    ) == [
        "The MLP",
        "We train a Multi-Layer Perceptron, abbreviated as MLP.",
        "Why an MLP and why the Multi-Layer Perceptron",
        "The Multi-Layer Perceptron (two layers) is small.",
    ]


def test_a_short_form_defined_twice_with_different_long_forms_gets_both_bridges_and_no_use() -> (
    None
):
    assert lines(
        "A Multi-Layer Perceptron (MLP) is used. The MLP is small.",
        "The Maximum Likelihood Principle (MLP) holds. The MLP is old.",
    ) == [
        "A Multi-Layer Perceptron, abbreviated as MLP, is used. The MLP is small.",
        "The Maximum Likelihood Principle, abbreviated as MLP, holds. The MLP is old.",
    ]


def test_the_same_long_form_in_another_case_or_number_is_one_term() -> None:
    assert lines(
        "A pre-trained language model (PLM) is large.",
        "Pre-Trained Language Models (PLMs) are many. The PLM is here.",
    ) == [
        "A pre-trained language model, abbreviated as PLM, is large.",
        "Pre-Trained Language Models, abbreviated as PLMs, are many. The pre-trained language "
        "model is here.",
    ]


def test_with_the_category_off_the_text_reads_as_printed() -> None:
    document = make_document([(BlockKind.PARAGRAPH, MLP)])
    off = DEFAULT_SWITCHED_OFF | {Category.ACRONYMS}
    run = run_steps(document, StepContext("en"), switched_off=off, strict=True)
    assert render(run) == [MLP]


def test_a_definition_in_inline_code_defines_nothing() -> None:
    text = "We call Multi-Layer Perceptron (MLP) here. The MLP is small."
    start = text.index("Multi")
    tags = {0: [(start, text.index(" here"), "code")]}
    assert lines(text, tags=tags) == [text]
    # ... and a use in inline code is read as printed
    tags = {0: [(text.index("MLP is"), text.index(" is small"), "code")]}
    assert lines(text, tags=tags) == [
        "We call Multi-Layer Perceptron, abbreviated as MLP, here. The MLP is small."
    ]


def test_a_definition_in_the_reference_list_defines_nothing() -> None:
    blocks = [
        (BlockKind.HEADING, "References"),
        "Smith, J. (2019). The Multi-Layer Perceptron (MLP). Journal of Things, 3.",
        (BlockKind.HEADING, "Appendix"),
        "The MLP is small.",
    ]
    sections = [Section("References", 1, 0, 2), Section("Appendix", 1, 2, 4)]
    assert lines(*blocks, sections=sections) == ["Appendix", "The MLP is small."]


def test_a_definition_in_furniture_or_a_placeholder_defines_nothing() -> None:
    assert (
        lines(
            Block(
                BlockKind.FURNITURE,
                "A Multi-Layer Perceptron (MLP) journal",
                role=FurnitureRole.RUNNING_HEAD,
            ),
            (BlockKind.FORMULA, "Multi-Layer Perceptron (MLP)"),
            "The MLP is small.",
        )[-1]
        == "The MLP is small."
    )


def test_the_step_s_readings_are_its_edits_in_a_block_that_stands_alone() -> None:
    found = readings_of("acronyms", MLP, "en")
    assert [(r.start, r.end, r.words, r.category) for r in found] == [
        (e.span.start, e.span.end, e.replacement, Category.ACRONYMS) for e in edits(MLP)
    ]
    assert readings_of("acronyms", "Die Transport-Layer-Security (TLS) ist alt.", "de") == ()


def test_the_step_keeps_the_text_step_contract() -> None:
    check_text_step(STEP, allow_ask=False)


_PIECES = st.sampled_from([
    "a Multi-Layer Perceptron (MLP)", "pre-trained language models (PLMs)",
    "the Maximum Likelihood Principle (MLP)", "grammars (RNNGs; Dyer et al., 2016)",
    "a model (MLP; see below)", "MLP", "PLMs", "PLM", "an MLP", "the MLP's", "MLP-based",
    "(Smith, 2019)", "is", "The", "and", ".", ",", ":", "(", ")", "e.g.", "5 km", "\n",
])  # fmt: skip
_GAPS = st.sampled_from([" ", " ", "", "\n"])
_EDITED = {"(MLP)", "(PLMs)", "(RNNGs)", "(RNNGs", "(MLP", ")", "MLP", "PLMs"}


@st.composite
def _documents(draw: st.DrawFn) -> list[str]:
    """A few paragraphs of definitions, uses and what stands around them."""
    blocks = draw(
        st.lists(st.lists(st.tuples(_PIECES, _GAPS), max_size=10), min_size=1, max_size=3)
    )
    return ["".join(piece + gap for piece, gap in block) for block in blocks]


@given(_documents())
def test_every_printed_character_is_read_once_and_the_spans_are_in_order(texts: list[str]) -> None:
    document = make_document([(BlockKind.PARAGRAPH, text) for text in texts])
    found = STEP.find(document, StepContext("en"))
    spans = [(edit.span.block, edit.span.start, edit.span.end) for edit in found]
    assert spans == sorted(spans)
    for (block, _, end), (next_block, start, _) in itertools.pairwise(spans):
        assert block < next_block or end <= start  # no character in two edits
    for edit in found:
        printed = texts[edit.span.block][edit.span.start : edit.span.end]
        # a bridge stands on a bracket's signs and short form, a use on the short form alone
        assert printed.strip(" \n") in _EDITED
    # the script of the step alone holds each block's characters once, in order
    script = run_steps(document, StepContext("en"), [STEP], strict=True).script()
    for number, text in enumerate(texts):
        at = 0
        for piece in (piece for piece in script if piece.span.block == number):
            assert piece.span.start == at
            at = piece.span.end
        assert at == len(text)


@given(_documents())
def test_a_second_run_over_the_script_reads_the_same(texts: list[str]) -> None:
    document = make_document([(BlockKind.PARAGRAPH, text) for text in texts])
    context = StepContext("en")
    first = run_steps(document, context, strict=True)
    second = run_steps(rebuilt_from_script(document, first.script()), context, strict=True)
    assert spoken_text(second.script()) == spoken_text(first.script())


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        (
            "We use pre-trained language models (PLMs) (Devlin et al., 2019). PLMs are new.",
            "We use pre-trained language models, abbreviated as PLMs. Pre-trained language "
            "models are new.",
        ),
        # inside a sentence and after an abbreviation's full stop, the case as printed
        (
            "We use pre-trained language models (PLMs), e.g. PLMs and the PLMs here.",
            "We use pre-trained language models, abbreviated as PLMs, for example pre-trained "
            "language models and the pre-trained language models here.",
        ),
    ],
)
def test_a_use_that_starts_a_sentence_is_said_with_a_capital(printed: str, said: str) -> None:
    """The long form as printed, but a capital where the use starts a sentence: the cutter
    takes a small letter after a full stop for no sentence start (#1701)."""
    assert read(printed) == said


def test_a_use_that_starts_a_sentence_starts_an_utterance() -> None:
    document = make_document(
        [(BlockKind.PARAGRAPH, "We use pre-trained language models (PLMs). PLMs are new.")]
    )
    run = run_steps(document, StepContext("en"), strict=True)
    said = [utterance.text for utterance in cut_utterances(document, run.script())]
    assert said == [
        "We use pre-trained language models, abbreviated as PLMs.",
        "Pre-trained language models are new.",
    ]


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # the capital came from the sentence's start: the term is said small inside one
        (
            "Natural language understanding (NLU) is old. Work on NLU is new. NLU is here.",
            "Natural language understanding, abbreviated as NLU, is old. Work on natural "
            "language understanding is new. Natural language understanding is here.",
        ),
        (
            "Pre-trained language models (PLMs) are large. We use PLMs.",
            "Pre-trained language models, abbreviated as PLMs, are large. We use pre-trained "
            "language models.",
        ),
        # a capital on a later word is the term's own: every capital stays
        (
            "Hidden Markov Models (HMMs) are old. We use HMMs.",
            "Hidden Markov Models, abbreviated as HMMs, are old. We use Hidden Markov Models.",
        ),
        # inside a sentence the case is the printed one
        (
            "We use Natural language understanding (NLU). Work on NLU is new.",
            "We use Natural language understanding, abbreviated as NLU. Work on Natural "
            "language understanding is new.",
        ),
    ],
)
def test_a_definition_that_starts_a_sentence_gives_its_term_in_the_sentence_s_case(
    printed: str, said: str
) -> None:
    assert read(printed) == said
    assert [reading.words for reading in readings_of("acronyms", printed, "en")] == [
        edit.replacement for edit in edits(printed)
    ]
