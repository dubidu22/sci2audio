"""The paper's glossary (#346, #1705, design 5.3): every term the paper defines, its long form
as said and as printed, where it is defined, and every use with what the listener hears
there: `full`, `introduced` (the bridge), `short`, `printed` (the category is off) or
`not_read` (a chapter not chosen, a block not read). Built from the run after
`choose_expansions`, so it agrees with the script."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest
from hypothesis import given
from hypothesis import strategies as st

from sci2audio.core import Block, BlockKind
from sci2audio.testing import make_document
from sci2audio.textprep import (
    GLOSSARY_FORMAT,
    GLOSSARY_VERSION,
    Category,
    DefinedAt,
    Glossary,
    GlossaryError,
    GlossaryTerm,
    StepContext,
    StepRun,
    TermUse,
    UseHeard,
    build_glossary,
    choose_expansions,
    glossary_data,
    glossary_from_data,
    run_steps,
)

P = BlockKind.PARAGRAPH
DEFINED = "We train a Multi-Layer Perceptron (MLP). The MLP has two layers. An MLP is small."
LATER = "The MLP works. The MLP stops."


def context(language: str = "en", off: frozenset[Category] = frozenset()) -> StepContext:
    return StepContext(language, switched_off=off)


def run_of(*texts: str | Block, language: str = "en", **given: object) -> StepRun:
    blocks = [(P, text) if isinstance(text, str) else text for text in texts]
    document = make_document(blocks, language, **given)  # type: ignore[arg-type]
    return run_steps(document, context(language), strict=True)


def each(run: StepRun) -> list[range]:
    """Every block a chapter of its own, in printed order."""
    return [range(n, n + 1) for n in range(len(run.document.blocks))]


def glossary_of(
    run: StepRun, chosen: set[int] | None = None, ctx: StepContext | None = None
) -> Glossary:
    chapters = each(run)
    read = set(range(len(chapters))) if chosen is None else chosen
    final = choose_expansions(run, [chapters[n] for n in sorted(read)])
    return build_glossary(final, ctx or context(run.document.language), chapters, read)


def heard(glossary: Glossary) -> list[tuple[int, int, str, int | None, str]]:
    return [
        (use.block, use.start, use.form, use.chapter, str(use.heard))
        for term in glossary.terms
        for use in term.uses
    ]


def test_a_defined_term_is_named_with_its_long_forms_and_where_it_is_defined() -> None:
    glossary = glossary_of(run_of(DEFINED, LATER))
    assert glossary.language == "en"
    [term] = glossary.terms
    assert term.short == "MLP"
    assert term.long == "Multi-Layer Perceptron"
    assert term.long_as_printed == "Multi-Layer Perceptron"
    assert term.plural == "Multi-Layer Perceptrons"
    assert term.source == "paper"
    assert term.say == "voice"
    assert term.defined_at == DefinedAt(block=0, start=11, end=39, page=1, printed_page="")


def test_every_use_says_what_is_heard_there() -> None:
    glossary = glossary_of(run_of(DEFINED, LATER))
    assert heard(glossary) == [
        (0, 35, "MLP", 0, "introduced"),
        (0, 45, "MLP", 0, "short"),
        (0, 68, "MLP", 0, "short"),
        (1, 4, "MLP", 1, "full"),
        (1, 19, "MLP", 1, "short"),
    ]
    assert [(u.start, u.end) for u in glossary.terms[0].uses][:2] == [(35, 38), (45, 48)]


def test_a_plural_or_possessive_use_keeps_its_printed_form() -> None:
    glossary = glossary_of(run_of(DEFINED, "Two MLPs are big. The MLP's size grows."))
    assert heard(glossary)[3:] == [(1, 4, "MLPs", 1, "full"), (1, 22, "MLP", 1, "short")]


def test_a_use_in_a_chapter_not_chosen_is_not_read() -> None:
    glossary = glossary_of(run_of(DEFINED, LATER), chosen={1})
    assert [h[-1] for h in heard(glossary)] == ["not_read"] * 3 + ["full", "short"]
    assert glossary.terms[0].uses[0].chapter == 0


def test_a_use_in_a_block_another_step_takes_out_is_not_read() -> None:
    running_head = Block(BlockKind.FURNITURE, "The MLP paper")
    glossary = glossary_of(run_of(DEFINED, running_head, LATER))
    assert heard(glossary)[3] == (1, 4, "MLP", 1, "not_read")
    assert heard(glossary)[4] == (2, 4, "MLP", 2, "full")


def test_with_the_category_off_every_use_read_is_printed() -> None:
    off = context(off=frozenset({Category.ACRONYMS}))
    document = make_document([(P, DEFINED), (P, LATER)])
    run = run_steps(document, off, switched_off=off.switched_off, strict=True)
    glossary = glossary_of(run, chosen={0}, ctx=off)
    assert [h[-1] for h in heard(glossary)] == ["printed"] * 3 + ["not_read"] * 2
    assert glossary.terms[0].long == "Multi-Layer Perceptron"


def test_a_paper_with_no_definition_has_a_glossary_with_no_terms() -> None:
    glossary = glossary_of(run_of("The MLP works.", "A Multi-Layer Perceptron is old."))
    assert glossary == Glossary(language="en", terms=())
    assert glossary_data(glossary) == {
        "format": GLOSSARY_FORMAT,
        "version": GLOSSARY_VERSION,
        "language": "en",
        "terms": [],
    }


def test_a_short_form_with_two_long_forms_names_both_and_says_neither() -> None:
    glossary = glossary_of(run_of(DEFINED, "The Mean Log Probability (MLP) is low. The MLP works."))
    assert [(t.short, t.long) for t in glossary.terms] == [
        ("MLP", "Multi-Layer Perceptron"),
        ("MLP", "Mean Log Probability"),
    ]
    # each term holds its own definition; a plain use is no one term's
    assert [[str(u.heard) for u in t.uses] for t in glossary.terms] == [
        ["introduced"],
        ["introduced"],
    ]
    assert len(glossary.terms) == 2
    assert [t.defined_at.block for t in glossary.terms if t.defined_at] == [0, 1]


def test_a_short_first_definition_is_introduced_at_its_short_form() -> None:
    glossary = glossary_of(run_of("MLP (Multi-Layer Perceptron) is ours. The MLP works."))
    [term] = glossary.terms
    assert term.defined_at == DefinedAt(block=0, start=0, end=28, page=1, printed_page="")
    assert heard(glossary) == [(0, 0, "MLP", 0, "introduced"), (0, 42, "MLP", 0, "short")]


def test_a_term_on_a_later_page_names_its_page() -> None:
    run = run_of("A Title", DEFINED, pages={1: 2})
    at = glossary_of(run).terms[0].defined_at
    assert at is not None
    assert at.page == 2


def test_a_listed_acronym_says_how_the_voice_says_it() -> None:
    said = glossary_of(run_of("A Generative Adversarial Network (GAN) is used. The GAN works."))
    assert [(t.short, t.say) for t in said.terms] == [("GAN", "word")]
    spelled = glossary_of(run_of("An Adaptive Inference Model (AIM) is used. The AIM works."))
    assert [(t.short, t.say) for t in spelled.terms] == [("AIM", "letters")]


def test_a_german_term_with_a_long_form_of_several_words_is_named_too() -> None:
    run = run_of("Wir nutzen die Transport Layer Security (TLS). Die TLS schützt.", language="de")
    glossary = glossary_of(run)
    [term] = glossary.terms
    assert (term.short, term.long, term.plural) == ("TLS", "Transport Layer Security", None)
    assert [str(u.heard) for u in term.uses] == ["introduced", "short"]


# ---- the file's form ----------------------------------------------------------------------


def test_the_data_round_trips_through_json() -> None:
    glossary = glossary_of(run_of(DEFINED, LATER))
    data = json.loads(json.dumps(glossary_data(glossary)))
    assert data["format"] == "sci2audio-glossary"
    assert data["version"] == 1
    assert data["terms"][0]["uses"][0] == {
        "block": 0,
        "start": 35,
        "end": 38,
        "form": "MLP",
        "chapter": 0,
        "heard": "introduced",
    }
    assert glossary_from_data(data) == glossary


def test_an_unknown_version_is_refused_with_a_message_a_person_can_read() -> None:
    data = glossary_data(glossary_of(run_of(DEFINED)))
    with pytest.raises(GlossaryError, match=r"version 3.*reads version 1 or 2"):
        glossary_from_data({**data, "version": 3})
    with pytest.raises(GlossaryError, match="not a sci2audio glossary"):
        glossary_from_data({**data, "format": "something-else"})
    with pytest.raises(GlossaryError, match="not a sci2audio glossary"):
        glossary_from_data([])
    broken = json.loads(json.dumps(data))
    broken["terms"][0]["uses"][0]["heard"] = "loudly"
    with pytest.raises(GlossaryError, match="damaged"):
        glossary_from_data(broken)
    del broken["terms"][0]["short"]
    with pytest.raises(GlossaryError, match="damaged"):
        glossary_from_data(broken)


def test_the_kinds_of_hearing_are_the_design_s() -> None:
    assert [str(h) for h in UseHeard] == ["full", "introduced", "short", "printed", "not_read"]
    assert TermUse(0, 0, 3, "MLP", 0, UseHeard.FULL).heard == "full"
    assert GlossaryTerm.__dataclass_fields__.keys() >= {"short", "long", "uses"}


# ---- it agrees with the script --------------------------------------------------------------


def said_over(run: StepRun, use: TermUse) -> str:
    """What the script says over a use's printed characters: kept text as printed, a
    replacement that touches them whole."""
    printed = run.document.blocks[use.block].text
    out = []
    for piece in run.script():
        span = piece.span
        if span.block != use.block or piece.pause:
            continue
        if not (span.start < use.end and use.start < span.end):
            continue
        if piece.text == printed[span.start : span.end]:
            out.append(printed[max(span.start, use.start) : min(span.end, use.end)])
        else:
            out.append(piece.text)
    return "".join(out)


AGREEMENT = [
    (DEFINED, LATER, "Two MLPs are big. An MLP is small. The MLP's size grows."),
    ("MLP (Multi-Layer Perceptron) is ours. The MLP works.", LATER),
    ("The MLP is first.", DEFINED, LATER),
]


@pytest.mark.parametrize("texts", AGREEMENT)
@pytest.mark.parametrize("full_uses", [1, 2])
def test_the_uses_agree_with_the_script(texts: tuple[str, ...], full_uses: int) -> None:
    run = run_of(*texts)
    chapters = each(run)
    read = {0, 2} if len(chapters) > 2 else set(range(len(chapters)))
    final = choose_expansions(run, [chapters[n] for n in sorted(read)], full_uses)
    glossary = build_glossary(final, context(), chapters, read)
    [term] = glossary.terms
    longs = {term.long.lower(), (term.plural or term.long).lower()}
    assert term.uses
    for use in term.uses:
        said = said_over(final, use)
        if use.heard is UseHeard.FULL:
            assert any(long in said.lower() for long in longs), (use, said)
        elif use.heard is UseHeard.SHORT:
            assert use.form in said
            assert not any(long in said.lower() for long in longs)
        elif use.heard is UseHeard.INTRODUCED:
            # the bridge stands around the short form: " (MLP)", or "MLP (Multi-Layer ..."
            around = said_over(final, replace(use, start=max(0, use.start - 1), end=use.end + 1))
            assert "abbreviated as" in around or "short for" in around, (use, around)
        else:
            assert use.heard is UseHeard.NOT_READ
            assert use.chapter not in read
    # and the category off: every use read is read as printed
    off = context(off=frozenset({Category.ACRONYMS}))
    plain = run_steps(run.document, off, switched_off=off.switched_off, strict=True)
    for use in build_glossary(plain, off, chapters, read).terms[0].uses:
        if use.heard is UseHeard.PRINTED:
            assert said_over(plain, use) == use.form
        else:
            assert use.heard is UseHeard.NOT_READ
            assert use.chapter not in read


# ---- any text -------------------------------------------------------------------------------

WORDS = st.sampled_from(
    ["Multi-Layer", "Perceptron", "(MLP)", "MLP", "MLPs", "an", "MLP's", "the", ".", "(", ")",
     "Mean", "Log", "Probability", "(MLPs)", "MLP-based", "\n", "of", "Regions", "Interest",
     "(ROI)", "ROIs"]
)  # fmt: skip


@given(st.lists(st.lists(WORDS, max_size=14).map(" ".join), min_size=1, max_size=4))
def test_any_text_gives_a_glossary_whose_uses_point_at_their_printed_forms(
    texts: list[str],
) -> None:
    run = run_of(*texts)
    glossary = glossary_of(run, chosen={0})
    for term in glossary.terms:
        at = term.defined_at
        assert at is not None
        assert at.start < at.end <= len(run.document.blocks[at.block].text)
        for use in term.uses:
            assert run.document.blocks[use.block].text[use.start : use.end] == use.form
            assert use.form.startswith(term.short)
            if use.chapter != 0:
                assert use.heard is UseHeard.NOT_READ
    assert glossary_from_data(json.loads(json.dumps(glossary_data(glossary)))) == glossary
