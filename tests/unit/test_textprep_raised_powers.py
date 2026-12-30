"""A power whose raise only its run shows, after a letter, a bracket or a bar (#3060)."""

import re

import pytest
from linear_time import assert_linear

from sci2audio.core import BlockKind, Document
from sci2audio.testing import make_document, rebuilt_from_script
from sci2audio.textprep import StepContext, run_steps, spoken_text
from sci2audio.textprep.raised_powers import closed_powers, is_power


def tagged(printed: str) -> Document:
    """One paragraph; "x^{2}" stands for "x" and a run "2" tagged `sup`."""
    text, tags, last = "", [], 0
    for mark in re.finditer(r"\^\{(\d+)\}", printed):
        text += printed[last : mark.start()]
        tags.append((len(text), len(text) + len(mark[1]), "sup"))
        text += mark[1]
        last = mark.end()
    return make_document([(BlockKind.PARAGRAPH, text + printed[last:])], tags={0: tags})


def runs(printed: str, language: str) -> tuple[str, str]:
    """The paragraph's first and second reading."""
    context = StepContext(language)
    document = tagged(printed)
    first = run_steps(document, context, strict=True).script()
    second = run_steps(rebuilt_from_script(document, first), context, strict=True).script()
    return spoken_text(first), spoken_text(second)


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("We have x^{2} + y^{2} = 1.", "We have x squared + y squared equals 1."),
        (
            "It takes O(N^{3}|N|^{3}) steps.",
            "It takes O(N cubed times the size of N cubed) steps.",
        ),
        ("It takes O(|V|^2) steps.", "It takes O(the size of V squared) steps."),
        ("It takes O(|V|^{3} + |E|).", "It takes O(the size of V cubed + the size of E)."),
        ("Here |x|^2 is large.", "Here the absolute value of x squared is large."),
        ("Here |x|^2.5 is odd.", "Here the absolute value of x to the power of 2.5 is odd."),
        ("Here E = mc^{2} holds.", "Here E equals mc squared holds."),
        ("So (x + y)^{2} is small.", "So (x + y) squared is small."),
        ("a cost of O(n^{6}) here", "a cost of O(n to the power of 6) here"),
        ("An R^{2} of 0.9 was found.", "An R squared of 0.9 was found."),
        ("the value of x^{2} and y^{3}", "the value of x squared and y cubed"),
        ("a sum x^{10} + 1", "a sum x to the power of 10 + 1"),
        ("the area of 5 m^{2} and", "the area of 5 square metres and"),
        ("a curve 2x^{3} + 1", "a curve 2x cubed + 1"),
    ],
)
def test_a_raised_power_is_read_as_a_typed_one(printed: str, spoken: str) -> None:
    assert runs(printed, "en") == (spoken, spoken)


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("Es gilt x^{2} + y^{2} = 1.", "Es gilt x Quadrat + y Quadrat gleich 1."),
        ("Es gilt E = mc^{2}.", "Es gilt E gleich mc Quadrat."),
        ("Ein R^{2} von 0,9 ist gut.", "Ein R Quadrat von 0 Komma 9 ist gut."),
        ("Der Aufwand ist O(n^{3}).", "Der Aufwand ist O(n hoch 3)."),
        ("Also ist (a + b)^{2} klein.", "Also ist (a + b) Quadrat klein."),
    ],
)
def test_a_raised_power_is_read_in_german(printed: str, spoken: str) -> None:
    assert runs(printed, "de") == (spoken, spoken)


@pytest.mark.parametrize(
    "printed",
    [
        "They took vitamin C^{2} daily.",
        "He had hepatitis B^{3} before.",
        "Smith J^{2}, Miller K^{3} and others",
        "Miller, K^{2} and others",
        "patients in group A^{2} were",
        "a type I^{2} error",
        "It was small^{2} and",
        "as said (see above)^{2} and",
        "in Equation (2)^{3} and",
        "the first value x^{1} and",
        "It was (the authors)^{2} who",
        "as many as^{2} = 3",
    ],
)
def test_a_raised_mark_is_no_power(printed: str) -> None:
    text = tagged(printed).blocks[0].text
    marks = [m.start() for m in re.finditer(r"\^\{", printed)]
    shift = 0
    for mark in marks:
        start = mark - shift
        digits = re.compile(r"\d+").match(text, start)
        assert digits is not None
        assert not is_power(text, *digits.span()), printed
        shift += 3


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("Then (x + y)\u00b2 holds.", "Then (x + y) squared holds."),
        ("the size |N|\u00b3 of it", "the size N cubed of it"),
        ("a term |x|^{-1} here", "a term the absolute value of x to the power of minus 1 here"),
        ("a term |x|^p here", "a term the absolute value of x to the power of p here"),
        ("a term |x|^10.", "a term the absolute value of x to the power of 10."),
        ("in O(|V|^3|E|) here", "in O(the size of V cubed times the size of E) here"),
        ("in O(|V|^{2} + |E|)", "in O(the size of V squared + the size of E)"),
        ("a term |f(x)|\u00b2 here", "a term the absolute value of f(x) squared here"),
        (
            "a term |x|\u00b2 + |y|\u00b3",
            "a term the absolute value of x squared + the absolute value of y cubed",
        ),
        ("the term log\u00b2 n here", "the term log squared n here"),
        ("a curve 2x\u00b3 + 1", "a curve 2x cubed + 1"),
        ("as said (see above)\u00b2 and", "as said (see above)\u00b2 and"),
        ("in Equation (2)\u00b2 and", "in Equation (2)\u00b2 and"),
    ],
)
def test_a_typed_power_after_a_bracket_is_read(printed: str, spoken: str) -> None:
    assert runs(printed, "en") == (spoken, spoken)


@pytest.mark.parametrize("piece", ["(x + ", "|N", "2x\u00b3 ", "(((", "|x|\u00b2", "|x|^2", "|^"])
def test_the_rules_take_time_in_step_with_the_length(piece: str) -> None:
    assert_linear(
        lambda text: list(closed_powers(text)),
        lambda n: piece * (n // len(piece)) + ")\u00b2",
        80_000,
    )


@pytest.mark.parametrize(
    ("printed", "english", "german"),
    [
        ("0\n\u00afE", "0 E-bar", "0 E-quer"),
        ("5\n\u00afA 3", "5 A-bar 3", "5 A-quer 3"),
    ],
)
def test_a_macron_after_a_line_break_is_read(printed: str, english: str, german: str) -> None:
    """#3061: the second run read the mark, the first left it."""
    assert runs(printed, "en") == (english, english)
    assert runs(printed, "de") == (german, german)


@pytest.mark.parametrize(
    ("text", "exponents"),
    [
        ("x\u00b2y", ["\u00b2"]),
        ("3x\u00b2y\u00b3z", ["\u00b2", "\u00b3"]),
        ("\u03c3\u00b2\u2093", ["\u00b2"]),
        ("W/m\u00b2K", []),
        ("5 A\u00b2s", []),
        ("H\u00b2O", []),
        ("Smith\u00b2a", []),
    ],
)
def test_a_power_before_a_letter_is_no_units(text, exponents):
    assert [match["exp"] for match in closed_powers(text)] == exponents


@pytest.mark.parametrize("text", ["x\u2076Phase I", "x\u2076Kapitel I", "\u03b7\u00b2p1\u20131"])
def test_a_power_before_a_glued_word_or_number_is_none(text: str) -> None:
    # reading it would part the word from the digit, and the next run would find "Phase I"
    assert list(closed_powers(text)) == []


@pytest.mark.parametrize("text", ["x\u00b2y", "\u03c3\u00b2sin \u03b8", "x\u00b2dx", "R\u00b2adj"])
def test_a_power_before_a_variable_or_a_function_is_one(text: str) -> None:
    assert [match["exp"] for match in closed_powers(text)] == ["\u00b2"]
