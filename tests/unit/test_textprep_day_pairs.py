"""Two days as month and day, and prices of three decimals or more (#3044)."""

from collections.abc import Callable, Iterator

import pytest

from sci2audio.textprep.day_pairs import day_pairs
from sci2audio.textprep.money import fine_prices_en
from sci2audio.textprep.notation import Candidate


def _said(text: str, rule: Callable[[str], Iterator[Candidate]]) -> str:
    for read in sorted(rule(text), key=lambda one: one.start, reverse=True):
        text = text[: read.start] + read.replacement + text[read.end :]
    return text


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("runs from 2/1 to 4/30", "runs from February 1 to April 30"),
        ("open 2/1\u20134/30", "open February 1 to April 30"),
        ("closed 12/20-1/6", "closed December 20 to January 6"),
        ("between 9/15 and 12/20", "between September 15 and December 20"),
    ],
)
def test_two_days_are_read_as_month_and_day(printed: str, said: str) -> None:
    assert _said(printed, day_pairs) == said


@pytest.mark.parametrize(
    "printed",
    [
        "from 2/5 to 4/5",
        "from 1/4 to 3/16",
        "between 3/4 and 5/16 inch",
        "from 2/30 to 4/30",
        "rose 2/1\u20134/30",
        "from 3/4 to 15/16",
    ],
)
def test_fractions_scores_and_no_day_stay(printed: str) -> None:
    assert _said(printed, day_pairs) == printed


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("$0.0025 per token", "0.0025 dollars per token"),
        ("a $0.0025 fee", "a 0.0025 dollar fee"),
        ("\u20ac1.0850 then", "1 point 0 8 5 0 euros then"),
        ("$1.250 million", "1 point 2 5 0 million dollars"),
        ("\u00a31.234.", "1.234 pounds."),
    ],
)
def test_a_fine_price_names_its_currency_after_it(printed: str, said: str) -> None:
    assert _said(printed, fine_prices_en) == said


@pytest.mark.parametrize(
    "printed", ["$1.25", "$1.255 million", "US$1.2345", "$1.2345.6", "$1.255bn"]
)
def test_a_price_the_voice_says_right_stays(printed: str) -> None:
    assert _said(printed, fine_prices_en) == printed
