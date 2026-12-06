"""The numbers step's doubt (#1654): a four-digit number from 1500 to 2099 before a plural
may be a year or a count. The rule decides as before and reports the doubt; a chosen option
makes it read the number the other way with its own code."""

import pytest

from sci2audio.core import Block, BlockKind, Document, Edit, EditKind
from sci2audio.testing import SAMPLE_DOCUMENTS, check_text_step, make_document
from sci2audio.textprep import Doubt, NumbersStep, StepContext
from sci2audio.textprep.numbers import find_numbers
from sci2audio.textprep.readings import readings_of

STEP = NumbersStep()
KIND = "year-or-count"


def document(text: str, language: str = "en") -> Document:
    return make_document([(BlockKind.PARAGRAPH, text)], language)


def doubts(text: str, language: str = "en") -> tuple[Doubt, ...]:
    return STEP.examine(document(text, language), StepContext(language)).doubts


def chosen(text: str, option: str) -> list[Edit]:
    """The step's edits with `option` chosen for the text's one doubt."""
    (doubt,) = doubts(text)
    context = StepContext("en", choices=((doubt.id, option),))
    found = STEP.examine(document(text), context)
    assert [other.id for other in found.doubts] == [doubt.id]
    assert found.edits == STEP.find(document(text), context)
    return found.edits


def on(text: str, edits: list[Edit], number: str) -> list[Edit]:
    """The edits on the text's `number`."""
    start = text.index(number)
    return [e for e in edits if e.span.start < start + len(number) and start < e.span.end]


def test_a_number_the_rule_counts_may_be_a_year() -> None:
    text = "On March 12, 2019 patients were enrolled."
    (doubt,) = doubts(text)
    assert (doubt.step, doubt.kind, doubt.rule) == ("numbers", KIND, "b")
    assert [(option.id, option.label) for option in doubt.options] == [
        ("a", "a year"),
        ("b", 'a count, read as "2,019"'),
    ]
    assert text[doubt.span.start : doubt.span.end] == "2019"
    assert doubt.id == f"numbers:{KIND}:0:13-17"
    as_today = STEP.find(document(text), StepContext("en"))
    (edit,) = on(text, as_today, "2019")
    assert (edit.kind, edit.replacement) == (EditKind.REPLACE, "2,019")
    assert chosen(text, "b") == as_today
    assert chosen(text, "a") == [e for e in as_today if e != edit]


def test_a_number_the_rule_reads_as_a_year_may_be_a_count() -> None:
    text = "ACL 2023 papers were read."
    (doubt,) = doubts(text)
    assert doubt.rule == "a"
    assert doubt.options[1].label == 'a count, read as "2,023"'
    assert text[doubt.span.start : doubt.span.end] == "2023"
    as_today = STEP.find(document(text), StepContext("en"))
    assert on(text, as_today, "2023") == []
    assert chosen(text, "a") == as_today
    (edit,) = on(text, chosen(text, "b"), "2023")
    assert (edit.kind, edit.replacement) == (EditKind.REPLACE, "2,023")
    assert edit.reason == '"2023" read as a number, not a year'
    assert (edit.span.start, edit.span.end) == (doubt.span.start, doubt.span.end)
    assert [e for e in chosen(text, "b") if e != edit] == as_today


@pytest.mark.parametrize(
    "text",
    [
        "Jones, 2020 holds.",
        "Jones, 2020 [1] holds.",
        "Smith and Jones, 2020 holds.",
        "Smith et al., 2020 holds.",
        "Müller, 2019 shows.",
        "WHO, 2019 guidelines apply.",
    ],
)
def test_a_year_after_an_author_name_and_a_comma_is_read_as_a_year(text: str) -> None:
    """#1424: the year of an author-year citation; the doubt stays, since a name before a
    comma may still begin a count."""
    (doubt,) = doubts(text)
    assert doubt.rule == "a"
    year = text[doubt.span.start : doubt.span.end]
    assert on(text, STEP.find(document(text), StepContext("en")), year) == []


@pytest.mark.parametrize(
    "text",
    [
        "However, 2020 patients were enrolled.",  # a sentence opener is no name
        "In Germany, 2020 patients were enrolled.",  # a place after "in"
        "We saw them in Berlin, 2020 patients in all.",
        "Overall, 2020 samples were frozen.",
        "Table A, 2020 patients were seen.",  # one letter: a label or an initial
        "They used 1500 Hz, 2020 samples each.",  # a unit after a number
    ],
)
def test_a_capital_word_before_a_comma_that_is_no_author_keeps_the_count(text: str) -> None:
    (doubt,) = doubts(text)
    assert doubt.rule == "b"
    year = text[doubt.span.start : doubt.span.end]
    (edit,) = on(text, STEP.find(document(text), StepContext("en")), year)
    assert edit.replacement == f"{year[0]},{year[1:]}"


@pytest.mark.parametrize(
    "text",
    [
        "in 2019 studies",  # a word before that makes it a year
        "The 2019 guidelines say so.",
        "1234 patients",  # no year
        "2100 patients and 1499 patients",
        "x = 2019",  # after an operator
        "We saw > 2019 patients.",
        "We saw 2019 = n patients.",  # before a sign
        "We saw 2019 \u00d7 3 patients.",
        "We saw 2019 patient.",  # no plural
        "We saw 2000 patients.",  # read right either way
        "Wir sahen 2019 patients.",
    ],
)
def test_other_numbers_raise_no_doubt(text: str) -> None:
    language = "de" if text.startswith("Wir") else "en"
    assert doubts(text, language) == ()


def test_a_plural_unit_reading_after_the_number_is_a_doubt() -> None:
    text = "We weighed 2019 kg of it."
    found = doubts(text)
    as_today = STEP.find(document(text), StepContext("en"))
    # the rule counts before "kilograms", so the same doubt as before a plural word
    assert [e.replacement for e in on(text, as_today, "2019")] == ["2,019"]
    (doubt,) = found
    assert doubt.rule == "b"
    assert on(text, chosen(text, "a"), "2019") == []


def test_a_unit_reading_with_no_plural_word_is_a_doubt_too() -> None:
    """Any unit reading counts, whatever its first word (#1349): "2019 kWh" raises the doubt
    "2019 kg" does."""
    text = "We used 2019 kWh here."
    as_today = STEP.find(document(text), StepContext("en"))
    assert [e.replacement for e in on(text, as_today, "2019")] == ["2,019"]
    (doubt,) = doubts(text)
    assert doubt.rule == "b"
    assert text[doubt.span.start : doubt.span.end] == "2019"
    assert on(text, chosen(text, "a"), "2019") == []


@pytest.mark.parametrize(
    "text",
    [
        "In 2019\u20132020 patients were enrolled.",
        "We saw 2019\u20132020 patients.",
        "ACL 2019\u20132020 papers were read.",
        "They used 2019-2020 kg here.",
    ],
)
def test_a_range_of_four_digit_numbers_raises_no_doubt(text: str) -> None:
    """The rule judges a range once and reads both ends alike; a choice could split it
    (#1349)."""
    assert doubts(text) == ()
    spots: dict[tuple[int, int], bool] = {}
    find_numbers(text, "en", spots=spots)
    assert spots == {}


@pytest.mark.parametrize("option", ["a", "b"])
def test_the_doubt_is_the_same_with_and_without_a_choice(option: str) -> None:
    text = "We saw 2019 patients. ACL 2023 papers were read."
    first, second = doubts(text)
    assert (first.rule, second.rule) == ("b", "a")
    for doubt in (first, second):
        context = StepContext("en", choices=((doubt.id, option),))
        assert STEP.examine(document(text), context).doubts == (first, second)


def test_each_choice_changes_its_own_number_only() -> None:
    text = "We saw 2019 patients. ACL 2023 papers were read."
    first, second = doubts(text)
    both = StepContext("en", choices=((first.id, "a"), (second.id, "b")))
    assert [e.replacement for e in STEP.find(document(text), both)] == ["2,023"]
    one = StepContext("en", choices=((first.id, "a"),))
    assert STEP.find(document(text), one) == []


def test_a_choice_the_doubt_does_not_offer_is_no_choice() -> None:
    text = "We saw 2019 patients."
    (doubt,) = doubts(text)
    for option in ("c", "none", ""):
        context = StepContext("en", choices=((doubt.id, option),))
        assert STEP.find(document(text), context) == STEP.find(document(text), StepContext("en"))


def test_a_choice_for_another_spot_changes_nothing() -> None:
    text = "in 2019 studies"
    context = StepContext("en", choices=((f"numbers:{KIND}:0:3-7", "b"),))
    assert STEP.find(document(text), context) == []


def test_a_number_after_a_footnote_mark_gets_its_printed_span() -> None:
    text = "It rose¹ 2019 patients were enrolled."
    note = Block(BlockKind.FOOTNOTE, "1 A note.", label="1")
    marked = make_document(
        [(BlockKind.PARAGRAPH, text), note],
        tags={0: [(7, 8, ("sup", "role:doc-noteref", "link:b1l0"))]},
    )
    (doubt,) = STEP.examine(marked, StepContext("en")).doubts
    assert text[doubt.span.start : doubt.span.end] == "2019"
    assert doubt.id == f"numbers:{KIND}:0:9-13"
    (edit,) = STEP.find(marked, StepContext("en"))
    assert (edit.span.start, edit.span.end, edit.replacement) == (9, 13, "2,019")
    assert STEP.find(marked, StepContext("en", choices=((doubt.id, "a"),))) == []


def test_the_readings_other_steps_ask_for_know_no_choice() -> None:
    """`find_numbers` is the finder behind the step's readings: without the step's own
    arguments it reads as the rule does, and reports nothing."""
    text = "We saw 2019 patients. ACL 2023 papers were read."
    plain = find_numbers(text, "en")
    assert [c.replacement for c in plain] == ["2,019"]
    assert find_numbers(text) == plain
    spots: dict[tuple[int, int], bool] = {}
    assert find_numbers(text, "en", spots=spots) == plain
    assert spots == {(7, 11): True, (26, 30): False}
    flipped = find_numbers(text, "en", forced={(7, 11): False, (26, 30): True})
    assert [c.replacement for c in flipped] == ["2,023"]
    before = readings_of("numbers", text, "en")
    (first, _) = doubts(text)
    STEP.find(document(text), StepContext("en", choices=((first.id, "a"),)))
    assert readings_of("numbers", text, "en") == before
    assert [reading.words for reading in before] == ["2,019"]


def test_the_step_keeps_the_contract_with_its_doubts() -> None:
    check_text_step(STEP, allow_ask=False)
    texts = [
        "We saw 2019 patients. ACL 2023 papers were read.",
        "On March 12, 2019 patients were enrolled, and 1999 people in 2019 studies.",
        "We weighed 2019 kg and 2019 x 3 items, then ~2019 patients = 2018 cases.",
        "See https://x.org 2019 patients and NeurIPS 2024 authors (2019 papers).",
    ]
    documents = [document(text) for text in texts]
    check_text_step(STEP, documents, allow_ask=False)
    assert all(STEP.examine(doc, StepContext("en")).doubts for doc in documents)
    assert not any(STEP.examine(document(text, "de"), StepContext("de")).doubts for text in texts)


def test_a_block_full_of_such_numbers_is_read_three_times_at_most() -> None:
    """A block with doubts is read twice more, however many it has: every such number as a
    year and every one as a count."""
    long = document("We saw 2019 patients and ACL 2023 papers. " * 2000)
    found = STEP.examine(long, StepContext("en"))
    assert len(found.doubts) == 4000
    assert len(found.edits) == 2000


def test_the_sample_documents_read_as_before() -> None:
    for sample in SAMPLE_DOCUMENTS:
        if STEP.handles(sample.language):
            context = StepContext(sample.language)
            assert STEP.examine(sample, context).edits == STEP.find(sample, context)
