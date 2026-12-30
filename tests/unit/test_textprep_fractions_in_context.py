"""Fractions that only their context makes one (#3041)."""

import pytest

from sci2audio.textprep.fractions_in_context import fractions_in_context


def _said(text: str, language: str) -> str:
    for form in sorted(fractions_in_context(text, language), reverse=True):
        text = text[: form.start] + form.words + text[form.end :]
    return text


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("f(-1/2)", "f(-1 half)"),
        ("x = \u22123/2", "x = \u22123 halves"),
        ("spin-1/2 particles", "spin 1 half particles"),
        ("S = 1/2, 3/2 or 5/2", "S = 1/2, 3 halves or 5 halves"),
        ("between 1/2 and 3/2", "between 1/2 and 3 halves"),
        ("the -5/3 law", "the -5 thirds law"),
        ("a 2/3-majority", "a 2 thirds majority"),
        ("[1/2, 3/2)", "[1/2, 3 halves)"),
    ],
)
def test_a_sign_or_a_word_beside_it_makes_a_pair_a_fraction(printed: str, said: str) -> None:
    assert _said(printed, "en") == said


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("f(-1/2)", "f(minus ein halb)"),
        ("bei \u22122/3", "bei minus 2 Drittel"),
        ("Spin-1/2-Teilchen", "Spin-einhalb-Teilchen"),
        ("S = 1/2, 3/2 oder 5/2", "S = 1/2, 3 Halbe oder 5 Halbe"),
        ("ein 3/2-Gesetz", "ein Drei-Halbe-Gesetz"),
    ],
)
def test_german_names_the_part_and_joins_a_compound(printed: str, said: str) -> None:
    assert _said(printed, "de") == said


@pytest.mark.parametrize(
    "text",
    [
        *("a 24/7 service", "a 50/50-split", "10/12-year-olds", "k-1/2", "5 -1/2", "2019-1/2"),
        *("BP = 12/8", "from 5/3 to 7/3", "on 5/3 and", "(24/7, 365)", "1/2/2019", "k^-5/3"),
        *("a 5/6-membered ring", "7/2+", "(5/3, 11/4)"),
    ],
)
def test_any_other_pair_stays(text: str) -> None:
    assert _said(text, "en") == text


@pytest.mark.parametrize(
    "text",
    ["der 24/7-Dienst", "der 12/8-Takt", "k-1/2", "5 -1/2", "am 5/3 und", "BP = 12/8", "Az. 3/2-B"],
)
def test_any_other_pair_stays_in_german(text: str) -> None:
    assert _said(text, "de") == text


def test_a_long_block_takes_linear_time() -> None:
    assert _said("k-1/2 " * 20_000, "en") == "k-1/2 " * 20_000
