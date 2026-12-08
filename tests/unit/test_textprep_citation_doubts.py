"""The citation step's doubt (#1653): a round bracket of a season, term or month and a year
may cite a source or date something. The rule decides as before and reports the doubt; a
chosen option makes it read the bracket the other way with its own code."""

import pytest

from sci2audio.core import Block, BlockKind, Document, Edit, EditKind
from sci2audio.testing import SAMPLE_DOCUMENTS, check_text_step, make_document
from sci2audio.textprep import CitationStep, Doubt, StepContext

STEP = CitationStep()
KIND = "citation-or-date"


def document(text: str, language: str = "en") -> Document:
    return make_document([(BlockKind.PARAGRAPH, text)], language)


def doubts(text: str, language: str = "en") -> tuple[Doubt, ...]:
    return STEP.examine(document(text, language), StepContext(language)).doubts


def chosen(text: str, option: str, language: str = "en") -> list[Edit]:
    """The step's edits with `option` chosen for the text's one doubt."""
    (doubt,) = doubts(text, language)
    context = StepContext(language, choices=((doubt.id, option),))
    found = STEP.examine(document(text, language), context)
    assert [other.id for other in found.doubts] == [doubt.id]
    assert found.edits == STEP.find(document(text, language), context)
    return found.edits


def removed(text: str, edits: list[Edit]) -> list[str]:
    return [text[edit.span.start : edit.span.end] for edit in edits]


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("It rose (Sommer, 2019) again.", "de"),
        ("Es stieg (Sommer, 2019) wieder.", "de"),
        ("It rose (Summer, 2019) again.", "en"),
        # period words a comma joins cite as before and may date, as with "and" (#1284)
        ("It grew (Spring, May, 2019) here.", "en"),
        ("It grew (Spring, Summer, 2019) here.", "en"),
        ("Es wuchs (Frühjahr, Sommer, 2019) hier.", "de"),
    ],
)
def test_a_season_with_a_comma_cites_and_may_be_a_date(text: str, language: str) -> None:
    (doubt,) = doubts(text, language)
    assert (doubt.step, doubt.kind, doubt.rule) == ("citations", KIND, "a")
    assert [option.id for option in doubt.options] == ["a", "b"]
    assert text[doubt.span.start : doubt.span.end] == text[text.index(" (") : text.index(")") + 1]
    as_today = STEP.find(document(text, language), StepContext(language))
    assert removed(text, as_today) == [text[doubt.span.start : doubt.span.end]]
    assert chosen(text, "a", language) == as_today
    assert chosen(text, "b", language) == []


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("In the term (Summer 2019) we met.", "en"),
        ("Im Semester (Sommer 2019) war es so.", "de"),
    ],
)
def test_a_season_and_a_year_dates_and_may_cite(text: str, language: str) -> None:
    (doubt,) = doubts(text, language)
    assert doubt.rule == "b"
    assert STEP.find(document(text, language), StepContext(language)) == []
    assert chosen(text, "b", language) == []
    (edit,) = chosen(text, "a", language)
    bracket = text[text.index("(") : text.index(")") + 1]
    assert edit.kind is EditKind.REMOVE
    assert text[edit.span.start : edit.span.end] == f" {bracket}"
    assert edit.reason == f'citation "{bracket}" is not read (TP-03)'


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("It rose (March 2020) again.", "en"),
        ("Es stieg (März 2020) wieder.", "de"),
        ("It rose (Smith, 2019) again.", "en"),
        ("It rose (Sommer, 2019) again.", "en"),  # no season in English: a name
        ("Es stieg (Müller, 2019) wieder.", "de"),
        ("It rose (Smith & Summer, 2019) again.", "en"),
        ("It rose (see Summer 2019) again.", "en"),
        ("It rose (Summer 2019; Lee, 2020) again.", "en"),
        ("It rose [Summer 2019] again.", "en"),
        ("It rose in summer 2019 again.", "en"),
        # months alone are never an author's first name, so a comma list of them only dates
        ("It grew (May, June, 2019) here.", "en"),
        ("Es wuchs (Mai, Juni, 2019) hier.", "de"),
    ],
)
def test_other_brackets_raise_no_doubt(text: str, language: str) -> None:
    assert doubts(text, language) == ()


@pytest.mark.parametrize("option", ["a", "b"])
def test_the_doubt_is_the_same_with_and_without_a_choice(option: str) -> None:
    text = "It rose (Summer, 2019) again. In the term (Summer 2019) we met."
    first, second = doubts(text)
    assert (first.rule, second.rule) == ("a", "b")
    for doubt in (first, second):
        context = StepContext("en", choices=((doubt.id, option),))
        assert STEP.examine(document(text), context).doubts == (first, second)


def test_each_choice_changes_its_own_bracket_only() -> None:
    text = "It rose (Summer, 2019) again. In the term (Summer 2019) we met."
    first, second = doubts(text)
    both = StepContext("en", choices=((first.id, "b"), (second.id, "a")))
    assert removed(text, STEP.find(document(text), both)) == [" (Summer 2019)"]
    one = StepContext("en", choices=((first.id, "b"),))
    assert STEP.find(document(text), one) == []


def test_a_choice_the_doubt_does_not_offer_is_no_choice() -> None:
    text = "It rose (Summer, 2019) again."
    (doubt,) = doubts(text)
    for option in ("c", "none", ""):
        context = StepContext("en", choices=((doubt.id, option),))
        assert STEP.find(document(text), context) == STEP.find(document(text), StepContext("en"))


def test_a_choice_for_another_spot_changes_nothing() -> None:
    text = "It rose (Smith, 2019) again."
    context = StepContext("en", choices=(("citations:citation-or-date:0:7-21", "b"),))
    assert STEP.find(document(text), context) == STEP.find(document(text), StepContext("en"))


def test_a_subject_citation_flips_to_its_names_only_edits_and_back() -> None:
    text = "(Summer, 2019) showed it."
    (doubt,) = doubts(text)
    assert doubt.rule == "a"
    as_today = STEP.find(document(text), StepContext("en"))
    assert removed(text, as_today) == ["(", ", 2019)"]
    assert all("only its names are read (TP-04)" in edit.reason for edit in as_today)
    assert (doubt.span.start, doubt.span.end) == (0, len("(Summer, 2019)"))
    assert chosen(text, "b") == []
    assert chosen(text, "a") == as_today

    dated = "(Summer 2019) showed it."
    (doubt,) = doubts(dated)
    assert doubt.rule == "b"
    assert removed(dated, chosen(dated, "a")) == ["(", " 2019)"]
    assert chosen(dated, "b") == []


def test_a_bracket_after_a_footnote_mark_gets_its_printed_span() -> None:
    text = "It rose¹ (Summer, 2019) again."
    note = Block(BlockKind.FOOTNOTE, "1 A note.", label="1")
    marked = make_document(
        [(BlockKind.PARAGRAPH, text), note],
        tags={0: [(7, 8, ("sup", "role:doc-noteref", "link:b1l0"))]},
    )
    (doubt,) = STEP.examine(marked, StepContext("en")).doubts
    assert text[doubt.span.start : doubt.span.end] == " (Summer, 2019)"
    assert doubt.id == f"citations:{KIND}:0:8-23"
    assert removed(text, STEP.find(marked, StepContext("en"))) == [" (Summer, 2019)"]
    assert STEP.find(marked, StepContext("en", choices=((doubt.id, "b"),))) == []


def test_a_neighbour_the_choice_would_change_lies_inside_the_doubt() -> None:
    """A names-and-year pair reads "(2019)" by the bracket before it, so the doubt holds
    both: no edit outside a doubt's span depends on its choice."""
    text = "Lee (Summer, 2019) (2019) showed it. Then more."
    document_ = document(text)
    found = STEP.examine(document_, StepContext("en"))
    for doubt in found.doubts:
        for option in ("a", "b"):
            context = StepContext("en", choices=((doubt.id, option),))
            changed = set(found.edits) ^ set(STEP.find(document_, context))
            assert all(
                doubt.span.start <= edit.span.start and edit.span.end <= doubt.span.end
                for edit in changed
            ), (doubt, changed)


def test_a_block_full_of_such_brackets_raises_no_doubt_and_reads_as_the_rule_does() -> None:
    """Each doubt costs one more reading of its block, so a block is asked about only up to
    a fixed number of brackets: a long list of terms costs linear time, as before."""
    some = " ".join(f"It rose (Summer, {2000 + n}) again." for n in range(8))
    assert len(doubts(some)) == 8
    many = " ".join(f"It rose (Summer, {2000 + n}) again." for n in range(9))
    assert doubts(many) == ()
    assert len(STEP.find(document(many), StepContext("en"))) == 9
    check_text_step(STEP, [document("(Summer, 2019) (Fall 2018) " * 2000)], allow_ask=False)


def test_the_step_keeps_the_contract_with_its_doubts() -> None:
    check_text_step(STEP, allow_ask=False)
    texts = [
        "It rose (Summer, 2019) again. In the term (Summer 2019) we met.",
        "(Summer, 2019) showed it. And (Winter 2020) (Spring, 2021) too.",
        "Lee (Summer, 2019) (2019) showed it and (Fall 2018), (Stand März 2020).",
        "See (Summer 2019)[p. 8] and (Summer, 2019) https://x.org (Winter, 2020).",
    ]
    for language in ("en", "de"):
        documents = [document(text, language) for text in texts]
        check_text_step(STEP, documents, allow_ask=False)
        assert any(STEP.examine(doc, StepContext(language)).doubts for doc in documents)


def test_the_sample_documents_read_as_before() -> None:
    for sample in SAMPLE_DOCUMENTS:
        if STEP.handles(sample.language):
            context = StepContext(sample.language)
            assert STEP.examine(sample, context).edits == STEP.find(sample, context)
