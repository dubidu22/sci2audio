"""The acronyms step (#346, #1701, #1702): a term the paper defines as `Long Form (ABBR)` or
`ABBR (Long Form)` is introduced with a bridge at its definition and said in full at each use,
before the definition too: in English with its plural, possessive, compound and article, in
German only where no ending can change. A term the paper does not define is read as
printed."""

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
            "models are large; a pre-trained language model is not.",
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


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # the bridges, and a bare use of a one-word long form in full (spec decisions 9, 11)
        (
            "PrivacyScore prüft, ob Transport-Layer-Security (TLS) korrekt eingesetzt wird. "
            "TLS ist sicher.",
            "PrivacyScore prüft, ob Transport-Layer-Security, kurz TLS, korrekt eingesetzt "
            "wird. Transport-Layer-Security ist sicher.",
        ),
        (
            "PrivacyScore prüft, ob TLS (Transport-Layer-Security) korrekt eingesetzt wird. "
            "Wir nutzen TLS.",
            "PrivacyScore prüft, ob TLS, kurz für Transport-Layer-Security, korrekt eingesetzt "
            "wird. Wir nutzen Transport-Layer-Security.",
        ),
        # a use before the definition too (decision 12)
        (
            "Wir nutzen TLS. Transport-Layer-Security (TLS) ist alt.",
            "Wir nutzen Transport-Layer-Security. Transport-Layer-Security, kurz TLS, ist alt.",
        ),
        # after a genitive article or preposition an ending may change: read as printed
        (
            "Das Domain-Name-System (DNS) ist alt. Die Rolle des DNS, des alten DNS, eines "
            "DNS und wegen DNS bleibt. Das DNS und dem DNS ist alt.",
            "Das Domain-Name-System, kurz DNS, ist alt. Die Rolle des DNS, des alten DNS, eines "
            "DNS und wegen DNS bleibt. Das Domain-Name-System und dem Domain-Name-System ist "
            "alt.",
        ),
        # a long form of more than one word may take an ending: the bridge only
        (
            "Die Künstliche Intelligenz (KI) ist neu. Die KI lernt.",
            "Die Künstliche Intelligenz, kurz KI, ist neu. Die KI lernt.",
        ),
        (
            "Mit HTTP Strict Transport Security (HSTS) ist HSTS an.",
            "Mit HTTP Strict Transport Security, kurz HSTS, ist HSTS an.",
        ),
        # a plural, a term defined in the plural and a compound are read as printed
        (
            "Ein Content-Distribution-Network (CDN) liefert. Zwei CDNs liefern, das CDN auch, "
            "die CDN-Anbieter nicht.",
            "Ein Content-Distribution-Network, kurz CDN, liefert. Zwei CDNs liefern, das "
            "Content-Distribution-Network auch, die CDN-Anbieter nicht.",
        ),
        (
            "Content-Distribution-Networks (CDNs) liefern. Die CDNs sind schnell, ein CDN auch.",
            "Content-Distribution-Networks, kurz CDNs, liefern. Die CDNs sind schnell, ein CDN "
            "auch.",
        ),
        # letters from inside a compound define nothing (docs/decisions/2026-12-04-1702.md)
        (
            "Nach dem Strafgesetzbuch (StGB) ist das StGB alt.",
            "Nach dem Strafgesetzbuch (StGB) ist das StGB alt.",
        ),
    ],
)
def test_a_german_term_is_introduced_and_said_in_full_where_no_ending_can_change(
    printed: str, said: str
) -> None:
    assert read(printed, "de") == said
    assert STEP.handles("de")


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # a use before the definition is said in full too (spec decision 12)
        (
            "The MLP is old. We train a Multi-Layer Perceptron (MLP).",
            "The Multi-Layer Perceptron is old. We train a Multi-Layer Perceptron, abbreviated "
            "as MLP.",
        ),
        # glued to a slash, a full stop inside a name or a digit: no use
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
def test_only_a_use_of_the_short_form_as_a_word_is_said_in_full(printed: str, said: str) -> None:
    assert read(printed) == said


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # plural on the head noun, possessive, compound and the article (spec decision 11)
        (
            "A Multi-Layer Perceptron (MLP) is used. MLPs are old, the MLP's layers, the MLPs' "
            "layers and MLP-based models too; an MLP is small.",
            "A Multi-Layer Perceptron, abbreviated as MLP, is used. Multi-Layer Perceptrons are "
            "old, the Multi-Layer Perceptron's layers, the Multi-Layer Perceptrons' layers and "
            "Multi-Layer Perceptron based models too; a Multi-Layer Perceptron is small.",
        ),
        (
            "A Region of Interest (ROI) is drawn. Two ROIs are drawn.",
            "A Region of Interest, abbreviated as ROI, is drawn. Two Regions of Interest are "
            "drawn.",
        ),
        (
            "We draw a region of interest (ROI). Two ROIs are drawn.",
            "We draw a region of interest, abbreviated as ROI. Two regions of interest are drawn.",
        ),
        (
            "A Policy Language Understanding Evaluation (PLUE) is set. PLUEs are many.",
            "A Policy Language Understanding Evaluation, abbreviated as PLUE, is set. Policy "
            "Language Understanding Evaluations are many.",
        ),
        (
            "A Content Delivery Policy (CDP) is set. CDPs are many.",
            "A Content Delivery Policy, abbreviated as CDP, is set. Content Delivery Policies "
            "are many.",
        ),
        # the article is chosen for the long form, a capital kept
        (
            "An orbital Hall effect (OHE) is seen. A OHE, an OHE and An OHE.",
            "An orbital Hall effect, abbreviated as OHE, is seen. An orbital Hall effect, an "
            "orbital Hall effect and An orbital Hall effect.",
        ),
        (
            "We train an MLP (Multi-Layer Perceptron). An MLP is small; an MLP-based model too.",
            "We train an MLP, short for Multi-Layer Perceptron. A Multi-Layer Perceptron is "
            "small; a Multi-Layer Perceptron based model too.",
        ),
        # a term defined in the plural: the singular where taking the ending off gives back
        # the printed plural
        (
            "We use pre-trained language models (PLMs). A PLM is large; the PLM's size and "
            "the PLMs' sizes.",
            "We use pre-trained language models, abbreviated as PLMs. A pre-trained language "
            "model is large; the pre-trained language model's size and the pre-trained "
            "language models' sizes.",
        ),
        (
            "We use the transition metal dichalcogenides (TMDs). A TMD is thin.",
            "We use the transition metal dichalcogenides, abbreviated as TMDs. A transition "
            "metal dichalcogenide is thin.",
        ),
    ],
)
def test_the_english_forms_are_said_with_the_long_form(printed: str, said: str) -> None:
    assert read(printed) == said


@pytest.mark.parametrize(
    "printed",
    [
        # a plural the rule cannot be sure of
        "A Statistical Analysis (SA) is run. Two SAs are run.",
        "A Text Corpus (TC) is read. Two TCs are read.",
        "A Power Spectrum (PS) is drawn. Two PSs are drawn.",
        "A Natural Language Processing (NLP) course. Two NLPs exist.",
        "A Sparse Matrix (SM) is stored. Two SMs are stored.",
        "A Training Epoch (TE) ends. Two TEs end.",
        # a singular the rule cannot be sure of: "-ies", "-ses", "-xes" and "-ches" may end
        # a singular in "-e" or not
        "Data Policies (DPs) apply. A DP applies.",
        "Statistical Analyses (SAs) are run. An SA is run.",
        "Sparse Indexes (SIs) help. An SI helps.",
        "Search Approaches (SAs) differ. An SA differs.",
        # an article the rule cannot be sure of
        "An Hour Glass Model (HGM) is old. An HGM is.",
        "A European Data Space (EDS) exists. An EDS exists.",
        "A unified Data Model (UDM) exists. A UDM exists.",
        "An X-ray Image Set (XIS) exists. An XIS exists.",
        "An HTTP Server Log (HSL) exists. An HSL exists.",
        # the article before a plural
        "A Multi-Layer Perceptron (MLP) and a MLPs.",
        # a compound with a name, a digit or a capital after the hyphen
        "A Multi-Layer Perceptron (MLP) and MLP-Mixer, MLP-2 and MLP-CNN models.",
    ],
)
def test_a_form_the_rules_cannot_be_sure_of_is_read_as_printed(printed: str) -> None:
    said = read(printed)
    _, after = printed.split(")", 1)
    assert said.endswith(after)


def test_a_use_in_an_earlier_or_a_later_block_is_said_in_full() -> None:
    assert lines(
        (BlockKind.HEADING, "PLUE: a benchmark"),
        (BlockKind.HEADING, "The MLP"),
        "We train a Multi-Layer Perceptron (MLP) on the Policy Language Understanding "
        "Evaluation (PLUE).",
        (BlockKind.HEADING, "Why an MLP and why the MLP"),
        "The MLP (two layers) is small.",
    ) == [
        "Policy Language Understanding Evaluation: a benchmark",
        "The Multi-Layer Perceptron",
        "We train a Multi-Layer Perceptron, abbreviated as MLP, on the Policy Language "
        "Understanding Evaluation, abbreviated as PLUE.",
        "Why a Multi-Layer Perceptron and why the Multi-Layer Perceptron",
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
    german = "TLS ist neu. Die Transport-Layer-Security (TLS) ist alt."
    found = readings_of("acronyms", german, "de")
    assert [(r.start, r.end, r.words) for r in found] == [
        (e.span.start, e.span.end, e.replacement) for e in edits(german, "de")
    ]
    assert [r.words for r in found] == ["Transport-Layer-Security", ", kurz TLS,"]


def test_the_step_keeps_the_text_step_contract() -> None:
    check_text_step(STEP, allow_ask=False)


_PIECES = st.sampled_from([
    "a Multi-Layer Perceptron (MLP)", "pre-trained language models (PLMs)",
    "the Maximum Likelihood Principle (MLP)", "grammars (RNNGs; Dyer et al., 2016)",
    "a model (MLP; see below)", "an MLP (Multi-Layer Perceptron)",
    "PLMs (pre-trained language models; Devlin, 2019)", "MLP", "PLMs", "PLM", "MLPs", "an MLP",
    "the MLP's", "the PLMs'", "MLP-based", "(Smith, 2019)", "is", "The", "and", ".", ",", ":",
    "(", ")", "e.g.", "5 km", "\n", "BERT", "BERTs", "a BERT", "BERT's", "non-WEIRD",
    "Western Educated Industrialized Rich Democratic (WEIRD)", "WEIRD", "WEIRDs", "a WEIRD",
])  # fmt: skip
_GERMAN_PIECES = st.sampled_from([
    "die Transport-Layer-Security (TLS)", "TLS (Transport-Layer-Security)",
    "Domain-Name-System (DNS)", "Content-Distribution-Networks (CDNs)", "TLS", "DNS", "CDNs",
    "des DNS", "wegen TLS", "TLS-Verbindung", "(Müller, 2019)", "ist", "Die", "und", ".", ",",
    "(", ")", "z. B.", "5 km", "\n", "Allgemeine-Index-Methode (AIM)", "AIM", "AIMs", "des AIM",
    "UWG",
])  # fmt: skip
_GAPS = st.sampled_from([" ", " ", "", "\n"])
_EDITED = {
    "(MLP)", "(PLMs)", "(RNNGs)", "(RNNGs", "(MLP", ")", "(", "MLP", "PLMs", "PLM", "MLPs",
    "an MLP", "MLP-", "(TLS)", "(DNS)", "(CDNs)", "TLS", "DNS", "BERT", "BERTs", "(WEIRD)",
    "(WEIRD", "WEIRD", "WEIRDs", "a WEIRD", "WEIRD-", "(AIM)", "(AIM", "AIM", "AIMs",
}  # fmt: skip


@st.composite
def _documents(draw: st.DrawFn, pieces: st.SearchStrategy[str] = _PIECES) -> list[str]:
    """A few paragraphs of definitions, uses and what stands around them."""
    blocks = draw(st.lists(st.lists(st.tuples(pieces, _GAPS), max_size=10), min_size=1, max_size=3))
    return ["".join(piece + gap for piece, gap in block) for block in blocks]


@given(st.sampled_from(["en", "de"]).flatmap(lambda language: st.tuples(
    st.just(language), _documents(_PIECES if language == "en" else _GERMAN_PIECES)
)))  # fmt: skip
def test_every_printed_character_is_read_once_and_the_spans_are_in_order(
    given: tuple[str, list[str]],
) -> None:
    language, texts = given
    document = make_document([(BlockKind.PARAGRAPH, text) for text in texts], language)
    found = STEP.find(document, StepContext(language))
    spans = [(edit.span.block, edit.span.start, edit.span.end) for edit in found]
    assert spans == sorted(spans)
    for (block, _, end), (next_block, start, _) in itertools.pairwise(spans):
        assert block < next_block or end <= start  # no character in two edits
    for edit in found:
        printed = texts[edit.span.block][edit.span.start : edit.span.end]
        # a bridge stands on a bracket's signs and short form, a use on the short form alone
        assert printed.strip(" \n") in _EDITED
    # the script of the step alone holds each block's characters once, in order, but for a
    # bracket's closing sign the step takes out
    removed = {
        (edit.span.block, edit.span.start, edit.span.end)
        for edit in found
        if edit.kind is EditKind.REMOVE
    }
    script = run_steps(document, StepContext(language), [STEP], strict=True).script()
    for number, text in enumerate(texts):
        at = 0
        for piece in (piece for piece in script if piece.span.block == number):
            assert piece.span.start == at or (number, at, piece.span.start) in removed
            at = piece.span.end
        assert at == len(text) or (number, at, len(text)) in removed


@given(st.sampled_from(["en", "de"]).flatmap(lambda language: st.tuples(
    st.just(language), _documents(_PIECES if language == "en" else _GERMAN_PIECES)
)))  # fmt: skip
def test_a_second_run_over_the_script_reads_the_same(given: tuple[str, list[str]]) -> None:
    language, texts = given
    document = make_document([(BlockKind.PARAGRAPH, text) for text in texts], language)
    context = StepContext(language)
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


@pytest.mark.parametrize("first", [True, False])
def test_a_long_form_reads_a_stored_choice_at_its_definition_and_its_uses_in_any_block(
    first: bool,
) -> None:
    """#1758: the long form holds a doubt of the units step, chosen "b" (read as printed);
    the use said in full reads it as the definition does, wherever the paragraph stands."""
    paragraph = "Here x = 2 m Mean Error (MME) holds. The MME fell."
    texts = [paragraph, "Intro"] if first else ["Intro", paragraph]
    document = make_document([(BlockKind.PARAGRAPH, text) for text in texts])
    by_rule = run_steps(document, StepContext("en"), strict=True)
    [doubt] = [found.doubt for found in by_rule.doubts if found.doubt.step == "units"]
    context = StepContext("en", choices=((doubt.id, "b"),))
    chosen = render(run_steps(document, context, strict=True))
    # the letter is written slanted after its number, plain at the use (#1772)
    said = (
        "Here x equals 2 \U0001d45a Mean Error, abbreviated as MME, holds. The m Mean Error fell."
    )
    assert said in chosen
    by_rules = said.replace("2 \U0001d45a", "2 metres").replace("The m", "The metres")
    assert by_rules in render(by_rule)


@pytest.mark.parametrize(
    ("printed", "variable", "unit"),
    [
        (
            "Here x = 2 m Mean Error (MME) holds. We saw 3 MME there.",
            "Here x equals 2 {m} Mean Error, abbreviated as MME, holds. "
            "We saw 3 {m} Mean Error there.",
            "Here x equals 2 metres Mean Error, abbreviated as MME, holds. "
            "We saw 3 metres Mean Error there.",
        ),
        (
            "Here x = 2 m Mean Error (MME) holds. We saw 3 MMEs and the MME.",
            "Here x equals 2 {m} Mean Error, abbreviated as MME, holds. "
            "We saw 3 {m} Mean Errors and the m Mean Error.",
            "Here x equals 2 metres Mean Error, abbreviated as MME, holds. "
            "We saw 3 metres Mean Errors and the metres Mean Error.",
        ),
    ],
)
def test_a_use_right_after_a_number_keeps_the_slant_of_a_letter_chosen_a_variable(
    printed: str, variable: str, unit: str
) -> None:
    """#1785: a use said in full is judged in its place: right after a number, the letter
    chosen a variable at the definition (#1772) stays slanted, as a second run, which knows
    no choice, reads it; after no number it is plain. With no choice or a unit chosen the
    use reads as before."""
    variable = variable.format(m="\U0001d45a")
    document = make_document([(BlockKind.PARAGRAPH, printed)])
    by_rule = run_steps(document, StepContext("en"), strict=True)
    [doubt] = [found.doubt for found in by_rule.doubts if found.doubt.step == "units"]
    for choices, reads in (((), unit), (((doubt.id, "a"),), unit), (((doubt.id, "b"),), variable)):
        first = run_steps(document, StepContext("en", choices=choices), strict=True)
        second = run_steps(
            rebuilt_from_script(document, first.script()), StepContext("en"), strict=True
        )
        assert render(first) == render(second) == [reads]


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        (
            "We use m Mean Error (MME) here. We saw 3 MME there.",
            "We use m Mean Error, abbreviated as MME, here. We saw 3 {m} Mean Error there.",
        ),
        (
            "We use {m} Mean Error (MME) here. We saw 3 MME there.",
            "We use m Mean Error, abbreviated as MME, here. We saw 3 {m} Mean Error there.",
        ),
        (
            "We use m Mean Error (MME) here. We saw 3 MMEs and the MME.",
            "We use m Mean Error, abbreviated as MME, here. "
            "We saw 3 {m} Mean Errors and the m Mean Error.",
        ),
        (
            "We use m Mean Error (MME) here. We count per MME there.",
            "We use m Mean Error, abbreviated as MME, here. We count per {m} Mean Error there.",
        ),
        (
            "We use q Mean Error (QME) here. We saw 3 QME there.",
            "We use q Mean Error, abbreviated as QME, here. We saw 3 q Mean Error there.",
        ),
        (
            "Here x = 2 {m} Mean Error (MME) holds. We saw 3 MME there.",
            "Here x equals 2 {m} Mean Error (MME) holds. We saw 3 MME there.",
        ),
    ],
)
def test_a_use_right_after_a_number_writes_slanted_a_letter_read_plain_at_the_definition(
    printed: str, said: str
) -> None:
    """#1795: a long form whose first word is a letter the definition reads plain, no unit,
    is said with that letter slanted at a use where the characters step keeps a slanted
    letter, right after a number or after "per", so a second run, which reads a plain letter
    there as a unit, reads it the same. A letter that is no unit stays plain, and a long
    form whose letter is a variable next to its number defines nothing on either run."""
    printed, said = (text.format(m="\U0001d45a") for text in (printed, said))
    document = make_document([(BlockKind.PARAGRAPH, printed)])
    first = run_steps(document, StepContext("en"), strict=True)
    second = run_steps(
        rebuilt_from_script(document, first.script()), StepContext("en"), strict=True
    )
    assert render(first) == render(second) == [said]


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        (
            "We use \U0001d45a Mean Error (MME) here. The MME fell.",
            "We use m Mean Error, abbreviated as MME, here. The m Mean Error fell.",
        ),
        (
            "We use the Mean \U0001d452rror (ME) here. The ME fell.",
            "We use the Mean error, abbreviated as ME, here. The Mean error fell.",
        ),
        # after its number the letter stays slanted, a variable (#1087): no word of the long
        # form starts with "m" on either run, so nothing is defined
        (
            "We use 2 \U0001d45a Mean Error (MME) here. The MME fell.",
            "We use 2 \U0001d45a Mean Error (MME) here. The MME fell.",
        ),
        # defined twice, once slanted and once plain: one long form, as a second run finds
        (
            "We use \U0001d45a Mean Error (MME) here. The m Mean Error (MME) is new. The MME fell.",
            "We use m Mean Error, abbreviated as MME, here. The m Mean Error, abbreviated as MME, "
            "is new. The m Mean Error fell.",
        ),
    ],
)
def test_a_long_form_matches_its_maths_letters_as_the_characters_step_reads_them(
    printed: str, said: str
) -> None:
    """#1786: the first run finds the definition a second run finds, where the characters
    step has made the letter plain."""
    document = make_document([(BlockKind.PARAGRAPH, printed)])
    context = StepContext("en")
    first = run_steps(document, context, strict=True)
    second = run_steps(rebuilt_from_script(document, first.script()), context, strict=True)
    assert render(first) == render(second) == [said]
