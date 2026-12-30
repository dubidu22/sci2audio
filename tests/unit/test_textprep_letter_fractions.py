"""The slash of a fraction of letters, which both voices leave out (#3115)."""

from __future__ import annotations

import pytest
from linear_time import assert_linear

from sci2audio.textprep.letter_fractions import fractions_of_letters


def _read(text: str, language: str = "en") -> str:
    said, at = "", 0
    for start, end, words in sorted(set(fractions_of_letters(text, language))):
        said += text[at:start] + words
        at = end
    return said + text[at:]


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("We know v = d/t.", "We know v = d over t."),
        ("So I = V/R holds.", "So I = V over R holds."),
        ("So T = 2\u03c0/\u03c9 holds.", "So T = 2\u03c0 over \u03c9 holds."),
        (
            "So F = Gm\u2081m\u2082/r\u00b2 holds.",
            "So F = Gm\u2081m\u2082 over r\u00b2 holds.",
        ),
        ("So a = \u0394v/\u0394t holds.", "So a = \u0394v over \u0394t holds."),
        ("So x = -b/2a holds.", "So x = -b over 2a holds."),
        ("So t = (a - b)/(s/\u221an).", "So t = (a - b) over (s over \u221an)."),
        ("So s = ut + a/b + c/d.", "So s = ut + a over b + c over d."),
        ("The ratio a/b is small.", "The ratio a over b is small."),
        ("The ratio of m/z is 5.", "The ratio of m over z is 5."),
        ("So x = a / b here.", "So x = a over b here."),
    ],
)
def test_the_slash_of_a_formula_is_over(printed: str, spoken: str) -> None:
    assert _read(printed) == spoken


def test_german_says_durch() -> None:
    assert _read("Es gilt v = d/t.", "de") == "Es gilt v = d durch t."
    assert _read("Das Verh\u00e4ltnis a/b steigt.", "de") == "Das Verh\u00e4ltnis a durch b steigt."


@pytest.mark.parametrize(
    "text",
    [
        "So S/N is 5, or n/a.",
        "The code sex = M/F holds.",
        "The code x = n/a holds.",
        "The status = on/off code.",
        "The code x = red/blue holds.",
        "The key = a/b/c path.",
        "We drove at v = 5m/s here.",
        "We drove at v = 5 m/s here.",
        "The speed c = km/h here.",
        "We use x = 3/4 here.",
        "Open ?a=b/c now.",
        "The ratio signal/noise is 5.",
        "Choose a/b now.",
    ],
)
def test_a_slash_that_may_be_no_division_stays(text: str) -> None:
    assert _read(text) == text


@pytest.mark.parametrize("piece", ["a = b/c ", "x = (a + ", "= ", "x = a/b + c/d - ", "ratio a/"])
def test_a_long_text_costs_linear_time(piece: str) -> None:
    assert_linear(lambda text: list(fractions_of_letters(text, "en")), lambda n: piece * n, 4_000)
