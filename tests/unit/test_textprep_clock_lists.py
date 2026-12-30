"""Clock times in a list, a card's last month, sizes in bars and rows of amounts (#3070), beside
the regression cases."""

import time

import pytest

from sci2audio.core import BlockKind
from sci2audio.testing import make_document, rebuilt_from_script
from sci2audio.textprep import StepContext, run_steps, spoken_text
from sci2audio.textprep.clock_lists import clock_lists
from sci2audio.textprep.inline_maths import inline_maths
from sci2audio.textprep.paired_amounts import paired_amounts


def runs(text: str, language: str) -> tuple[str, str]:
    """The text's first and second reading."""
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    context = StepContext(language)
    first = run_steps(document, context, strict=True).script()
    second = run_steps(rebuilt_from_script(document, first), context, strict=True).script()
    return spoken_text(first), spoken_text(second)


@pytest.mark.parametrize(
    ("printed", "language", "times"),
    [
        ("7:05, 7:35 and 8:05", "en", [True] * 3),
        ("at 9:15 and 10:30", "en", [True] * 2),
        ("9:15, 9:45, 10:15", "en", [True] * 3),
        ("1:10, 1:20 and 1:50", "en", [False] * 3),
        ("21:15, 21:18 and 15:21", "en", [False] * 3),
        ("um 9:15 und 10:30", "de", [True] * 2),
        ("8:15, 9:15 oder 10:15 Uhr", "de", [True] * 3),
        ("7:35", "en", []),
        # a nought tells of a clock, the 75 of none: left to the rules for one pair
        ("7:05, 7:75 and 8:05", "en", []),
    ],
)
def test_the_whole_list_tells_times_from_ratios(
    printed: str, language: str, times: list[bool]
) -> None:
    assert list(clock_lists(printed, language).values()) == times


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("The ratio was 7:35.", "The ratio was 7 to 35."),
        ("The odds were 7:5, 7:35 and 8:5.", "The odds were 7 to 5, 7 to 35 and 8 to 5."),
        ("We met at 7:05 and 7:35.", "We met at 7:05 and 7:35."),
        ("It takes O(k|S| log |S|) space.", None),
        ("The determinant |A| of a matrix of size n is zero.", None),
        ("Homework is due 10/31.", "Homework is due October 31."),
        ("The rent is due 1/3 of the time.", "The rent is due 1 third of the time."),
        ("He is 6 ft. 2 in. tall.", "He is 6 feet 2 inches tall."),
        ("A 6 ft. 2 in. man came.", "A 6 foot 2 inch man came."),
        ("It runs at 1080p/60 fps.", "It runs at 1080p, 60 frames per second."),
        ("The code calls f(x) || g(x).", "The code calls f(x) || g(x)."),
    ],
)
def test_english(printed: str, spoken: str | None) -> None:
    first, second = runs(printed, "en")
    if spoken is not None:
        assert first == spoken
    assert first == second


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("Eine Verdünnung von 1:10 genügt.", "Eine Verdünnung von 1 zu 10 genügt."),
        ("Der Zug fährt um 1:10 ab.", "Der Zug fährt um 1 Uhr 10 ab."),
        ("Baujahr 05/98, 120.000 km.", "Baujahr Mai 19 hundert 98, 120000 Kilometer."),
        ("Das ist z. B. Teil 3.", "Das ist zum Beispiel Teil 3."),
        ("Er kam z. T. zu spät.", "Er kam zum Teil zu spät."),
        ("Der Tod des 54-j. Mannes.", "Der Tod des 54-jährigen Mannes."),
        ("Ein Graph mit |V| Knoten.", "Ein Graph mit V Knoten."),
    ],
)
def test_german(printed: str, spoken: str) -> None:
    assert runs(printed, "de") == (spoken, spoken)


@pytest.mark.parametrize(
    "text", ["7:35, " * 20_000, "|V|" * 20_000, "O(" + "n|V|" * 20_000, "8 GB/" * 20_000]
)
def test_a_long_block_is_read_in_linear_time(text: str) -> None:
    start = time.perf_counter()
    clock_lists(text, "en")
    inline_maths(text, "en")
    list(paired_amounts(text, "en"))
    assert time.perf_counter() - start < 3
