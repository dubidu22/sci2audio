"""The units step's doubt (#1655): one letter after a number may be a unit or a variable.
A slanted maths letter is a variable to the rule, a plain one beside an operator a unit; the
rule decides as before and reports the doubt, and a chosen option makes it read the letter
the other way with its own readings."""

import importlib.util
from pathlib import Path

import pytest

from sci2audio.core import Block, BlockKind, Document, Edit, EditKind
from sci2audio.testing import SAMPLE_DOCUMENTS, check_text_step, make_document, rebuilt_from_script
from sci2audio.textprep import Doubt, StepContext, UnitStep, run_steps, spoken_text
from sci2audio.textprep.readings import readings_of

STEP = UnitStep()
KIND = "unit-or-variable"
SLANTED_M = "\U0001d45a"  # a mathematical italic m
SLANTED_S = "\U0001d460"
SLANTED_X = "\U0001d465"
BOLD_M = "\U0001d426"  # a mathematical bold m: upright
AS_CHOSEN = "a variable, as chosen"
# the letters of the second-run cases: slanted as the step writes a variable, and one bold
LETTERS = {"m": SLANTED_M, "s": SLANTED_S, "h": "\u210e", "K": "\U0001d43e", "bold": BOLD_M}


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


def as_today(text: str, language: str = "en") -> list[Edit]:
    return STEP.find(document(text, language), StepContext(language))


def said(text: str, edits: list[Edit]) -> list[tuple[str, str]]:
    return [(text[e.span.start : e.span.end], e.replacement) for e in edits]


@pytest.mark.parametrize(
    ("language", "words", "start"),
    [("en", "metres", 6), ("de", "Meter", 3)],
)
def test_a_slanted_letter_the_rule_leaves_may_be_a_unit(
    language: str, words: str, start: int
) -> None:
    lead = "where" if language == "en" else "wo"
    text = f"{lead} 2 {SLANTED_M} + 1 holds"
    (doubt,) = doubts(text, language)
    assert (doubt.step, doubt.kind, doubt.rule) == ("units", KIND, "b")
    assert [(option.id, option.label) for option in doubt.options] == [
        ("a", f'a unit, read as "{words}"'),
        ("b", "a variable or symbol, read as printed"),
    ]
    assert text[doubt.span.start : doubt.span.end] == f"2 {SLANTED_M}"
    assert doubt.id == f"units:{KIND}:0:{start}-{start + 3}"
    assert as_today(text, language) == []
    assert chosen(text, "b", language) == []
    (edit,) = chosen(text, "a", language)
    assert edit.kind is EditKind.REPLACE
    assert said(text, [edit]) == [(SLANTED_M, words)]
    assert edit.reason == f'"{SLANTED_M}" read as "{words}"'


@pytest.mark.parametrize(("language", "words"), [("en", "metres"), ("de", "Meter")])
@pytest.mark.parametrize("letter", ["m", BOLD_M])
def test_a_plain_letter_beside_an_operator_may_be_a_variable(
    language: str, words: str, letter: str
) -> None:
    text = f"where 2 {letter} + 1 holds"
    (doubt,) = doubts(text, language)
    assert (doubt.kind, doubt.rule) == (KIND, "a")
    assert doubt.options[0].label == f'a unit, read as "{words}"'
    assert text[doubt.span.start : doubt.span.end] == f"2 {letter}"
    today = as_today(text, language)
    assert said(text, today) == [(letter, words)]
    assert chosen(text, "a", language) == today
    # #1772: chosen a variable, the letter is written slanted, the mark a second run reads
    (edit,) = chosen(text, "b", language)
    assert edit.kind is EditKind.REPLACE
    assert said(text, [edit]) == [(letter, SLANTED_M)]
    assert edit.reason == f'"m" written slanted: {AS_CHOSEN}'


@pytest.mark.parametrize(
    "text",
    [
        "x = 2 m",  # the operator stands before the number
        "y < 5 s",
        "5 - 3 m",
        "2 m = 200 cm",  # after the letter
        "(2 m > 0)",
    ],
)
def test_an_operator_on_either_side_raises_the_doubt(text: str) -> None:
    (doubt,) = doubts(text)
    assert doubt.rule == "a"
    assert chosen(text, "a") == as_today(text)
    inside = [
        e
        for e in as_today(text)
        if doubt.span.start <= e.span.start and e.span.end <= doubt.span.end
    ]
    assert inside
    as_variable = chosen(text, "b")
    (slanted,) = [e for e in as_variable if e not in as_today(text)]
    assert slanted.reason.endswith(AS_CHOSEN)
    assert doubt.span.start <= slanted.span.start
    assert slanted.span.end == doubt.span.end
    assert [e for e in as_variable if e != slanted] == [
        e for e in as_today(text) if e not in inside
    ]


@pytest.mark.parametrize(
    "text",
    [
        "5 m long",
        "It took 3 s to load.",
        "a 5 km race",
        "2 mm + 1",  # more than one letter
        "5 m/s + 1",  # a compound
        "5 m² + 1",
        "2-3 m long",  # a range's hyphen is no operator
        "a 5-m pole",
        "5 m-long poles",
        "per m + 1",  # no number
        "441K apps = 2",  # a magnitude letter
        f"2{SLANTED_X} + 1",  # "x" as "times" is not asked about
        f"2 {SLANTED_X} + 1",
        f"2 {SLANTED_M}{SLANTED_S} + 1",  # two letters: a product of variables
        f"{SLANTED_M} = 2",  # no number before the letter
        f"2{SLANTED_M} + 1",  # glued: no one-letter unit either
    ],
)
def test_other_letters_raise_no_doubt(text: str) -> None:
    assert doubts(text) == ()
    assert doubts(text, "de") == ()


@pytest.mark.parametrize(
    ("text", "language"),
    [("Figure 2 {m} shows", "en"), ("Abbildung 2 {m} zeigt", "de")],
)
def test_a_letter_after_a_label_raises_no_doubt(text: str, language: str) -> None:
    assert doubts(text.format(m=SLANTED_M), language) == ()
    assert doubts(text.format(m="m") + " = 2", language) == ()


def test_a_raised_mass_number_raises_no_doubt() -> None:
    text = "The 40K = 3 decay and 40K dating."
    isotope = make_document(
        [(BlockKind.PARAGRAPH, text)], tags={0: [(4, 6, ("sup",)), (22, 24, ("sup",))]}
    )
    found = STEP.examine(isotope, StepContext("en"))
    assert found.doubts == ()
    assert [e.replacement for e in found.edits] == ["⁴⁰", "⁴⁰"]


def test_a_one_before_a_german_unit_is_read_with_it() -> None:
    text = f"Es dauert 1 {SLANTED_S} lang."
    (doubt,) = doubts(text, "de")
    assert doubt.rule == "b"
    assert doubt.options[0].label == 'a unit, read as "Sekunde"'
    assert text[doubt.span.start : doubt.span.end] == f"1 {SLANTED_S}"
    assert as_today(text, "de") == []
    edits = chosen(text, "a", "de")
    assert said(text, edits) == [("1", "eine"), (SLANTED_S, "Sekunde")]
    assert all(doubt.span.start <= e.span.start and e.span.end <= doubt.span.end for e in edits)


def test_a_one_before_a_plain_german_unit_goes_with_it() -> None:
    text = "t = 1 s und 2 kg"
    (doubt,) = doubts(text, "de")
    assert doubt.rule == "a"
    assert text[doubt.span.start : doubt.span.end] == "1 s"
    assert said(text, as_today(text, "de")) == [
        ("1", "eine"),
        ("s", "Sekunde"),
        ("kg", "Kilogramm"),
    ]
    assert said(text, chosen(text, "b", "de")) == [("s", SLANTED_S), ("kg", "Kilogramm")]


@pytest.mark.parametrize("option", ["a", "b"])
def test_the_doubts_are_the_same_with_and_without_a_choice(option: str) -> None:
    text = f"where 2 {SLANTED_M} + 1 holds and 3 s = 4"
    first, second = doubts(text)
    assert (first.rule, second.rule) == ("b", "a")
    for doubt in (first, second):
        context = StepContext("en", choices=((doubt.id, option),))
        assert STEP.examine(document(text), context).doubts == (first, second)


def test_each_choice_changes_its_own_spot_only() -> None:
    text = f"where 2 {SLANTED_M} + 1 holds and 3 s = 4 and 5 kg"
    first, second = doubts(text)
    assert said(text, as_today(text)) == [("s", "seconds"), ("kg", "kilograms")]
    both = StepContext("en", choices=((first.id, "a"), (second.id, "b")))
    assert said(text, STEP.find(document(text), both)) == [
        (SLANTED_M, "metres"),
        ("s", SLANTED_S),
        ("kg", "kilograms"),
    ]
    one = StepContext("en", choices=((first.id, "a"),))
    assert said(text, STEP.find(document(text), one)) == [
        (SLANTED_M, "metres"),
        ("s", "seconds"),
        ("kg", "kilograms"),
    ]


def test_a_choice_the_doubt_does_not_offer_is_no_choice() -> None:
    text = f"where 2 {SLANTED_M} + 1 holds and 3 s = 4"
    for doubt in doubts(text):
        for option in ("c", "none", ""):
            context = StepContext("en", choices=((doubt.id, option),))
            assert STEP.find(document(text), context) == as_today(text)


def test_a_choice_for_another_spot_changes_nothing() -> None:
    text = "5 m long"
    context = StepContext("en", choices=((f"units:{KIND}:0:0-3", "b"),))
    assert STEP.find(document(text), context) == as_today(text)


def test_a_letter_after_a_footnote_mark_gets_its_printed_span() -> None:
    text = f"where 2¹ {SLANTED_M} + 1 holds"
    note = Block(BlockKind.FOOTNOTE, "1 A note.", label="1")
    marked = make_document(
        [(BlockKind.PARAGRAPH, text), note],
        tags={0: [(7, 8, ("sup", "role:doc-noteref", "link:b1l0"))]},
    )
    (doubt,) = STEP.examine(marked, StepContext("en")).doubts
    assert text[doubt.span.start : doubt.span.end] == f"2¹ {SLANTED_M}"
    (edit,) = STEP.find(marked, StepContext("en", choices=((doubt.id, "a"),)))
    assert said(text, [edit]) == [(SLANTED_M, "metres")]


@pytest.mark.parametrize("language", ["en", "de"])
def test_the_readings_other_steps_ask_for_know_no_choice(language: str) -> None:
    text = f"where 2 {SLANTED_M} + 1 holds and 3 s = 4"
    before = readings_of("units", text, language)
    assert [text[r.start : r.end] for r in before] == ["s"]
    for doubt in doubts(text, language):
        for option in ("a", "b"):
            context = StepContext(language, choices=((doubt.id, option),))
            STEP.find(document(text, language), context)
            assert readings_of("units", text, language) == before


def test_a_block_full_of_slanted_letters_raises_no_doubt_and_is_read_once() -> None:
    """Each slanted spot costs one more reading of its block, so a block with more than a
    few is left to the rule."""
    few = f"where 2 {SLANTED_M} + 1 holds. " * 8
    assert len(doubts(few)) == 8
    many = f"where 2 {SLANTED_M} + 1 holds. " * 2000
    assert doubts(many) == ()
    plain = "where 2 m + 1 holds. " * 2000
    found = STEP.examine(document(plain), StepContext("en"))
    assert len(found.doubts) == 2000
    assert len(found.edits) == 2000


def test_the_step_keeps_the_contract_with_its_doubts() -> None:
    check_text_step(STEP, allow_ask=False)
    texts = [
        f"where 2 {SLANTED_M} + 1 holds and 3 s = 4 and 5 kg",
        f"t = 1 {SLANTED_S} and 1 s < 2 {SLANTED_M} ~5 m \u00d7 3 K",
        f"See https://x.org 2 {SLANTED_M} and (x = 2 m) and 10⁴ K = 3.",
        f"1 {SLANTED_S}, 2 {SLANTED_M}/s and 5 µm + 3 A - 1 V",
    ]
    for language in ("en", "de"):
        documents = [document(text, language) for text in texts]
        check_text_step(STEP, documents, allow_ask=False)
        assert all(STEP.examine(doc, StepContext(language)).doubts for doc in documents)


def test_the_sample_documents_read_as_before() -> None:
    for sample in SAMPLE_DOCUMENTS:
        if STEP.handles(sample.language):
            context = StepContext(sample.language)
            assert STEP.examine(sample, context).edits == STEP.find(sample, context)


@pytest.mark.parametrize(
    ("language", "text", "unit"),
    [
        ("en", f"where 2 {SLANTED_M} + 1 holds.", "where 2 metres + 1 holds."),
        ("en", f"We set {SLANTED_X} = 2 {SLANTED_S} here.", "We set x equals 2 seconds here."),
        ("de", f"mit 5 {SLANTED_M} Abstand.", "mit 5 Meter Abstand."),
    ],
)
def test_a_slanted_letter_reads_the_same_on_a_second_run_whatever_is_chosen(
    language: str, text: str, unit: str
) -> None:
    """#1087: the characters step leaves the letter the doubt is about as printed, so a
    second run finds it slanted, raises the same doubt and the rule reads a variable again;
    a chosen unit is words on the first run, which no run reads again."""
    paper = document(text, language)
    by_rule = run_steps(paper, StepContext(language), strict=True)
    (doubt,) = by_rule.doubts
    assert (doubt.doubt.kind, doubt.doubt.rule) == (KIND, "b")
    kept = spoken_text(by_rule.script())
    assert SLANTED_M in kept or SLANTED_S in kept
    again = run_steps(rebuilt_from_script(paper, by_rule.script()), StepContext(language))
    assert spoken_text(again.script()) == kept
    assert [(d.doubt.kind, d.doubt.rule) for d in again.doubts] == [(KIND, "b")]

    as_unit = StepContext(language, choices=((doubt.doubt.id, "a"),))
    first = run_steps(paper, as_unit, strict=True)
    assert spoken_text(first.script()) == unit
    second = run_steps(rebuilt_from_script(paper, first.script()), StepContext(language))
    assert spoken_text(second.script()) == unit


@pytest.mark.parametrize(
    ("language", "text", "reads"),
    [
        ("en", "took 5 \U0001d458\U0001d454 of it.", [("\U0001d458\U0001d454", "kilograms")]),
        (
            "en",
            f"about 5 {SLANTED_M}{SLANTED_M} thick",
            [(f"{SLANTED_M}{SLANTED_M}", "millimetres")],
        ),
        ("en", f"5 \U0001d707{SLANTED_M} thick", [(f"\U0001d707{SLANTED_M}", "micrometres")]),
        ("en", f"5 µ{SLANTED_M} thick", [(f"µ{SLANTED_M}", "micrometres")]),
        ("en", f"5 {BOLD_M}{SLANTED_S} later", [(f"{BOLD_M}{SLANTED_S}", "milliseconds")]),
        ("en", "5 \u00b0\U0001d436 warm", [("\u00b0\U0001d436", "degrees Celsius")]),
        ("en", "is 5 \u2113 full", [("\u2113", "litres")]),
        ("en", "5 m\u2113 of it", [("m\u2113", "millilitres")]),
        ("de", "5 \U0001d458\U0001d454 schwer", [("\U0001d458\U0001d454", "Kilogramm")]),
        ("de", "5 \u2113 voll", [("\u2113", "Liter")]),
    ],
)
def test_a_slanted_unit_of_several_letters_and_the_litre_sign_are_read(
    language: str, text: str, reads: list[tuple[str, str]]
) -> None:
    """#1709: a unit set in italics is a unit, and no doubt; one slanted letter stays a
    variable (#1087)."""
    assert said(text, as_today(text, language)) == reads
    assert doubts(text, language) == ()


@pytest.mark.parametrize(
    "text",
    [
        f"We set 5 {SLANTED_M}\U0001d45b terms",  # "mn" is no unit
        "5 \U0001d458\U0001d454s here",  # a plain letter after it: one word, no unit
        "on the \U0001d458\U0001d454 axis",  # after no number
        "5 \u00b0\U0001d465 here",  # "\u00b0x" is no unit
    ],
)
def test_a_slanted_word_that_is_no_unit_after_a_number_is_not_read(text: str) -> None:
    assert as_today(text) == []


def test_the_italic_h_raises_the_doubt_a_slanted_letter_does() -> None:
    """#1709: U+210E is the italic h, a variable to the rule as a slanted letter is."""
    text = "where 2 \u210e + 1 holds"
    (doubt,) = doubts(text)
    assert (doubt.kind, doubt.rule) == (KIND, "b")
    assert as_today(text) == []
    assert said(text, chosen(text, "a")) == [("\u210e", "hours")]


@pytest.mark.parametrize(
    ("language", "text", "unit", "variable"),
    [
        (
            "en",
            "Here x = 2 m holds.",
            "Here x equals 2 metres holds.",
            "Here x equals 2 {m} holds.",
        ),
        (
            "en",
            "Here x = 2 m Mean Error (MME) holds. The MME fell.",
            "Here x equals 2 metres Mean Error, abbreviated as MME, holds. "
            "The metres Mean Error fell.",
            # at the use the letter stands after no number: plain, as a second run reads it
            "Here x equals 2 {m} Mean Error, abbreviated as MME, holds. The m Mean Error fell.",
        ),
        ("en", "where 2 h + 1 holds", "where 2 hours + 1 holds", "where 2 {h} + 1 holds"),
        ("en", "where 2 {bold} + 1 holds", "where 2 metres + 1 holds", "where 2 {m} + 1 holds"),
        ("en", "(2 K > 0)", "(2 kelvin greater than 0)", "(2 {K} greater than 0)"),
        (
            "de",
            "Hier gilt x = 2 m genau.",
            "Hier gilt x gleich 2 Meter genau.",
            "Hier gilt x gleich 2 {m} genau.",
        ),
        (
            "de",
            "t = 1 s und 2 kg",
            "t gleich eine Sekunde und 2 Kilogramm",
            "t gleich 1 {s} und 2 Kilogramm",
        ),
    ],
)
def test_a_plain_letter_reads_the_same_on_a_second_run_whatever_is_chosen(
    language: str, text: str, unit: str, variable: str
) -> None:
    """#1772: a plain letter chosen a variable is written slanted, a mark the characters step
    keeps (#1087), so a second run, which knows no choice, raises the doubt again with the
    rule reading a variable; with no choice or a unit chosen it reads the unit as before."""
    text, variable = (t.format(**LETTERS) for t in (text, variable))
    paper = document(text, language)
    by_rule = run_steps(paper, StepContext(language), strict=True)
    (doubt,) = [d.doubt for d in by_rule.doubts if d.doubt.kind == KIND]
    assert doubt.rule == "a"
    for choices, reads in (((), unit), (((doubt.id, "a"),), unit), (((doubt.id, "b"),), variable)):
        first = run_steps(paper, StepContext(language, choices=choices), strict=True)
        assert spoken_text(first.script()) == reads
        second = run_steps(rebuilt_from_script(paper, first.script()), StepContext(language))
        assert spoken_text(second.script()) == reads
    again = [d.doubt.rule for d in second.doubts if d.doubt.kind == KIND]
    assert again == ["b"]


def test_the_second_run_script_answers_every_doubt_with_a_chosen_option() -> None:
    """#1772: `scripts/second_run.py --choose b` shows a stored answer's first and second
    run, as the app makes them."""
    path = Path(__file__).resolve().parents[2] / "scripts" / "second_run.py"
    spec = importlib.util.spec_from_file_location("second_run_script", path)
    assert spec is not None
    assert spec.loader is not None
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    text = "Here x = 2 m holds."
    as_variable = f"Here x equals 2 {SLANTED_M} holds."
    assert script.both_runs(text, "en", BlockKind.PARAGRAPH, "b") == (as_variable, as_variable)
    by_rule = "Here x equals 2 metres holds."
    assert script.both_runs(text, "en", BlockKind.PARAGRAPH) == (by_rule, by_rule)
