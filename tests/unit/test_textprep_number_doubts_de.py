"""The numbers step's doubt on German text (#1676): a number from 1500 to 1999 before a
capitalised word may be a year or a count, and only the word before it decides. The rule
decides as before and reports the doubt; a chosen option makes it read the number the other
way with its own code."""

from typing import Any

import pytest

from sci2audio.core import Document, Edit, EditKind
from sci2audio.testing import (
    SAMPLE_DOCUMENTS,
    check_text_step,
    make_document,
    rebuilt_from_script,
)
from sci2audio.textprep import (
    Doubt,
    NumbersStep,
    StepContext,
    StepRun,
    numbers,
    run_steps,
    spoken_text,
)
from sci2audio.textprep.notation import Candidate
from sci2audio.textprep.numbers_de import find_numbers_de
from sci2audio.textprep.readings import readings_of

STEP = NumbersStep()
KIND = "year-or-count"
QUESTION = "Is this number a year, or a count of what follows it?"


def document(text: str) -> Document:
    return make_document([("paragraph", text)], "de")


def doubts(text: str) -> tuple[Doubt, ...]:
    return STEP.examine(document(text), StepContext("de")).doubts


def as_today(text: str) -> list[Edit]:
    return STEP.find(document(text), StepContext("de"))


def chosen(text: str, option: str) -> list[Edit]:
    """The step's edits with `option` chosen for the text's one doubt."""
    (doubt,) = doubts(text)
    context = StepContext("de", choices=((doubt.id, option),))
    found = STEP.examine(document(text), context)
    assert found.doubts == (doubt,)
    assert found.edits == STEP.find(document(text), context)
    return found.edits


def on(text: str, edits: list[Edit], number: str) -> list[Edit]:
    """The edits on the text's `number`."""
    start = text.index(number)
    return [e for e in edits if e.span.start < start + len(number) and start < e.span.end]


def test_a_number_read_as_a_year_after_a_year_word_may_be_a_count() -> None:
    text = "Am 12. März 1987 Patienten wurden aufgenommen."
    (doubt,) = doubts(text)
    assert (doubt.step, doubt.kind, doubt.rule, doubt.question) == ("numbers", KIND, "a", QUESTION)
    assert [(option.id, option.label) for option in doubt.options] == [
        ("a", 'a year, read as "19 hundert 87"'),
        ("b", "a count, read as printed"),
    ]
    assert text[doubt.span.start : doubt.span.end] == "1987"
    assert doubt.id == f"numbers:{KIND}:0:12-16"
    today = as_today(text)
    assert [e.replacement for e in today] == ["zwölften", "19 hundert 87"]
    assert chosen(text, "a") == today
    assert [e.replacement for e in chosen(text, "b")] == ["zwölften"]
    assert chosen(text, "b") == today[:1]


@pytest.mark.parametrize(
    ("text", "at"),
    [
        ("Insgesamt wurden 1987 Patienten aufgenommen.", "17-21"),
        ("Seit 1987 Studien dazu fehlen, ist die Lage unklar.", "5-9"),
    ],
)
def test_a_number_the_rule_leaves_as_a_count_may_be_a_year(text: str, at: str) -> None:
    (doubt,) = doubts(text)
    assert doubt.rule == "b"
    assert [(option.id, option.label) for option in doubt.options] == [
        ("a", 'a year, read as "19 hundert 87"'),
        ("b", "a count, read as printed"),
    ]
    assert text[doubt.span.start : doubt.span.end] == "1987"
    assert doubt.id == f"numbers:{KIND}:0:{at}"
    assert as_today(text) == []
    assert chosen(text, "b") == []
    (edit,) = chosen(text, "a")
    assert (edit.kind, edit.replacement) == (EditKind.REPLACE, "19 hundert 87")
    assert edit.reason == 'year "1987" read as "19 hundert 87"'
    assert (edit.span.start, edit.span.end) == (doubt.span.start, doubt.span.end)


# a caret power's exponent a first run reads into a word joins nothing on: a second run sees
# "5 Quadratmeter und 1600 Proben", a word between the two numbers (#1970)
WORDED_POWER_BEFORE = [
    "Es gab 5 m^2 und 1600 Proben.",
    "Es gab 5 m^3 und 1600 Proben.",
    "Es gab 5 m^2 [3] und 1600 Proben.",
    "Es gab 5 m^2 bzw. 1600 Proben.",
    "Es gab 5 m^2 \u2013 1600 Proben.",
    "Es gab x^2 und 1600 Proben.",
    "Es gab 5 m^-2 und 1600 Proben.",  # a signed exponent (#2134)
    "Es gab 5 m^\u22122 und 1600 Proben.",
]


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("Im Sommer 1987 Patienten wurden aufgenommen.", "a"),
        ("Im Mai 1968 Studenten demonstrierten.", "a"),
        ("Um 1850 Einwohner zählte das Dorf.", "b"),
        ("Bis 1987 Teilnehmer wurden zugelassen.", "b"),
        ("Von 1987 Patienten starben 12.", "b"),
        ("Ende 1987 Patienten wurden entlassen.", "b"),
        ("Es nahmen 1987 Personen teil.", "b"),
        ("1848 Revolutionäre wurden verhaftet.", "b"),
        ("Die Stichprobe umfasste 1523 Schüler.", "b"),
        ("Es nahmen 1500 Personen teil.", "b"),
        ("Es nahmen 1999 Personen teil.", "b"),
        *((text, "b") for text in WORDED_POWER_BEFORE),
    ],
)
def test_the_word_before_the_number_says_which_option_the_rule_takes(text: str, rule: str) -> None:
    (doubt,) = doubts(text)
    assert doubt.rule == rule
    assert bool(on(text, as_today(text), text[doubt.span.start : doubt.span.end])) == (rule == "a")


@pytest.mark.parametrize(
    "text",
    [
        "Im Jahr 1987 wurden Patienten aufgenommen.",  # a lowercase word after it
        "Seit 1987 fehlen Studien dazu.",
        "Die Studie erschien 1987.",  # a phrase end after it
        "Die Studie wurde 1987 veröffentlicht.",
        "Die Studie erschien 1987. Patienten wurden aufgenommen.",
        "Jeder Haushalt verbrauchte 1987 kWh.",  # a unit after it (#1682)
        "Es waren 1987 Hz und 1987 Prozent.",
        "Es waren 1987 Kilowattstunden und 1987 Tage.",  # a unit as the units step reads it
        "Insgesamt wurden 2019 Patienten aufgenommen.",  # read alike either way
        "Es nahmen 1234 Personen teil.",  # a count is far likelier
        "Es nahmen 1499 Personen teil.",
        "Zwischen 1234 und 1567 Probanden nahmen teil.",  # a joined run
        "Zwischen 1987 und 1990 Patienten nahmen teil.",
        "Im Mai 1968\u20131970 Studenten demonstrierten.",
        "Es nahmen 1500\u20131998 Personen teil.",
        "Es nahmen 12 bis 1987 Personen teil.",
        "Von 15 hundert bis 1998 Personen war die Rede.",  # as a second run sees a run
        "Von 1.500 Personen kamen 12.",  # a thousands point
        "Am 12.03.1987 Patienten wurden aufgenommen.",  # a numeric date
        "In den 1980er Jahren war das so.",  # a decade
        "Stand 1500 Punkte",  # an edition word
        "(Auflage 1985)",
        "Die Auflage 1500 Stück wurde verkauft.",
        "Es galt x^{1600} Proben.",  # a power's exponent, on both runs (#1897)
        "Es galt x hoch 1600 Proben.",
        "Es galt x hoch 12 und 1600 Proben.",  # an exponent printed as a number joins on
        # ... and one read in words ending in it (#2134, #2176): "pro Meter hoch 12 und 1600"
        "Es gab 5 m^-12 und 1600 Proben.",
        "Es gab 5 m^4 und 1600 Proben.",
    ],
)
def test_other_numbers_raise_no_doubt(text: str) -> None:
    assert doubts(text) == ()


def doubted(run: StepRun) -> list[str]:
    """The text of each year-or-count doubt of the run, as printed in the run's document."""
    return [
        run.document.blocks[found.doubt.span.block].text[
            found.doubt.span.start : found.doubt.span.end
        ]
        for found in run.doubts
        if found.doubt.kind == KIND
    ]


@pytest.mark.parametrize("text", [*WORDED_POWER_BEFORE, "Es gab 5 m\u00b2 und 1600 Proben."])
def test_after_a_worded_power_both_runs_doubt_the_same_number(text: str) -> None:
    """D-577 (#1970): a second run, which reads the power as a word, asks about the number
    after it, so the first run asks too, as it does after "m²"."""
    first = run_steps(document(text), StepContext("de"), strict=True)
    rebuilt = rebuilt_from_script(document(text), first.script())
    second = run_steps(rebuilt, StepContext("de"), strict=True)
    assert doubted(first) == doubted(second) == ["1600"]
    assert spoken_text(first.script()) == spoken_text(second.script())


def test_english_text_keeps_the_english_doubt() -> None:
    text = "We saw 1987 patients."
    (doubt,) = STEP.examine(make_document([("paragraph", text)]), StepContext("en")).doubts
    assert [option.label for option in doubt.options] == ["a year", 'a count, read as "1,987"']
    assert doubt.rule == "b"


TWO = "Im Mai 1968 Studenten demonstrierten. Es nahmen 1987 Personen teil."


@pytest.mark.parametrize("option", ["a", "b"])
def test_the_doubt_is_the_same_with_and_without_a_choice(option: str) -> None:
    first, second = doubts(TWO)
    assert (first.rule, second.rule) == ("a", "b")
    for doubt in (first, second):
        context = StepContext("de", choices=((doubt.id, option),))
        assert STEP.examine(document(TWO), context).doubts == (first, second)


def test_each_choice_changes_its_own_number_only() -> None:
    first, second = doubts(TWO)
    assert [e.replacement for e in as_today(TWO)] == ["19 hundert 68"]
    both = StepContext("de", choices=((first.id, "b"), (second.id, "a")))
    assert [e.replacement for e in STEP.find(document(TWO), both)] == ["19 hundert 87"]
    one = StepContext("de", choices=((first.id, "b"),))
    assert STEP.find(document(TWO), one) == []
    other = StepContext("de", choices=((second.id, "a"),))
    assert [e.replacement for e in STEP.find(document(TWO), other)] == [
        "19 hundert 68",
        "19 hundert 87",
    ]


def test_a_choice_the_doubt_does_not_offer_is_no_choice() -> None:
    (first, second) = doubts(TWO)
    for option in ("c", "none", ""):
        context = StepContext("de", choices=((first.id, option), (second.id, option)))
        assert STEP.find(document(TWO), context) == as_today(TWO)


def test_a_choice_for_another_spot_changes_nothing() -> None:
    text = "Seit 1987 fehlen Studien dazu. Es nahmen 1234 Personen teil."
    choices = ((f"numbers:{KIND}:0:5-9", "b"), (f"numbers:{KIND}:0:41-45", "a"))
    assert STEP.find(document(text), StepContext("de", choices=choices)) == as_today(text)


def test_the_readings_other_steps_ask_for_know_no_choice() -> None:
    """`find_numbers_de` is the finder behind the step's German readings: without the
    step's own arguments it reads as the rule does, and reports nothing."""
    plain = find_numbers_de(TWO)
    assert [c.replacement for c in plain] == ["19 hundert 68"]
    spots: dict[tuple[int, int], bool] = {}
    assert find_numbers_de(TWO, spots=spots) == plain
    assert spots == {(7, 11): False, (48, 52): True}
    flipped = find_numbers_de(TWO, forced={(7, 11): True, (48, 52): False})
    assert [c.replacement for c in flipped] == ["19 hundert 87"]
    before = readings_of("numbers", TWO, "de")
    first, second = doubts(TWO)
    STEP.find(document(TWO), StepContext("de", choices=((first.id, "b"), (second.id, "a"))))
    assert find_numbers_de(TWO) == plain
    assert readings_of("numbers", TWO, "de") == before
    assert [reading.words for reading in before] == ["19 hundert 68"]


def test_the_step_keeps_the_contract_with_its_german_doubts() -> None:
    texts = [
        TWO,
        "Am 12. März 1987 Patienten wurden aufgenommen, und 1999 Personen im Jahr 1987.",
        "Seit 1987 Studien dazu fehlen, wog man 1987 kg und 1987 x 3 Proben.",
        "Um 1850 Einwohner (1848 Revolutionäre) zählte das Dorf bis 1987 Teilnehmer kamen.",
    ]
    documents = [document(text) for text in texts]
    check_text_step(STEP, documents, allow_ask=False)
    assert all(STEP.examine(doc, StepContext("de")).doubts for doc in documents)


def test_a_block_full_of_such_numbers_is_read_three_times_at_most(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A block with doubts is read twice more, however many it has: every such number as a
    year and every one as a count."""
    reads = []

    def counted(text: str, **more: Any) -> list[Candidate]:
        reads.append(more)
        return find_numbers_de(text, **more)

    monkeypatch.setattr(numbers, "find_numbers_de", counted)
    long = document("Im Mai 1968 Studenten kamen, und 1987 Personen gingen. " * 300)
    first, *_ = doubts("Im Mai 1968 Studenten kamen, und 1987 Personen gingen.")
    reads.clear()
    found = STEP.examine(long, StepContext("de"))
    assert len(found.doubts) == 600
    assert len(found.edits) == 300
    assert len(reads) == 3
    reads.clear()
    found = STEP.examine(long, StepContext("de", choices=((first.id, "b"),)))
    assert len(found.edits) == 299
    assert len(reads) == 4  # and once more with the choices


def test_the_german_sample_documents_read_as_before() -> None:
    german = [sample for sample in SAMPLE_DOCUMENTS if sample.language.startswith("de")]
    assert german
    for sample in german:
        context = StepContext(sample.language)
        assert STEP.examine(sample, context).edits == STEP.find(sample, context)


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("Seit 1987 [12] Studien dazu fehlen, ist die Lage unklar.", "b"),
        ("Seit 1987 (Müller, 2019) Studien dazu fehlen, ist die Lage unklar.", "b"),
        ("Im Mai 1968 [3] Studenten demonstrierten.", "a"),
    ],
)
def test_what_follows_the_number_is_read_past_a_removed_citation(text: str, rule: str) -> None:
    """The doubt asks what a second run reads after the number, without the citation the
    citations step removes there (#1744): the same doubt as without it."""
    (doubt,) = doubts(text)
    assert doubt.rule == rule
    assert text[doubt.span.start : doubt.span.end] in ("1987", "1968")


@pytest.mark.parametrize(
    "text",
    [
        "Seit 1987 [12] fehlen Studien dazu.",  # a lowercase word past the citation
        "Jeder Haushalt verbrauchte 1987 [12] kWh.",  # a unit past it
        "Zwischen 1987 [3] und 1990 Patienten nahmen teil.",  # a joined run past it
        "Zwischen 1987 und 1990 [3] Patienten nahmen teil.",
    ],
)
def test_past_a_removed_citation_other_numbers_raise_no_doubt(text: str) -> None:
    assert doubts(text) == ()
