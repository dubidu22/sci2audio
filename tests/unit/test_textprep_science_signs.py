"""Signs of methods and results sections (#3047), beside the regression cases."""

import time

import pytest

from sci2audio.core import BlockKind
from sci2audio.testing import make_document, rebuilt_from_script
from sci2audio.textprep import StepContext, run_steps, spoken_text


def runs(text: str, language: str) -> tuple[str, str]:
    """The text's first and second reading."""
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    context = StepContext(language)
    first = run_steps(document, context, strict=True).script()
    second = run_steps(rebuilt_from_script(document, first), context, strict=True).script()
    return spoken_text(first), spoken_text(second)


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("1\u00b0 and 2\u00b0 antibodies", "primary and secondary antibodies"),
        ("1\u00b0/2\u00b0 antibodies", "primary and secondary antibodies"),
        ("The variant A>G was seen.", "The variant A to G was seen."),
        ("chr1:1,000-2,000 was", "chromosome 1, 1,000 to 2,000 was"),
        ("the MeV/c\u00b2 scale", "the MeV per c squared scale"),
        ("\u03c3^0.5", "\u03c3 to the power of 0.5"),
        ("(x^0.5)", "(x to the power of 0.5)"),
        ("Re^2", "Re to the power of 2"),
        ("1.5x10^-0.5", "1.5 times 10 to the power of minus 0.5"),
        ("It took 1h 30m.", "It took 1 hour 30 minutes."),
        ("It took 3m 5s.", "It took 3 minutes 5 seconds."),
        ("spreads widened by 5 bp", "spreads widened by 5 basis points"),
        ("Low, and I\u00b2 was 3.", "Low, and I squared was 3."),
    ],
)
def test_a_sign_of_a_methods_section_is_read(printed: str, spoken: str) -> None:
    assert runs(printed, "en") == (spoken, spoken)


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("auf chr7:1.000-2.000 liegt", "auf Chromosom 7, 1000 bis 2000 liegt"),
        ("Die Mutation A>G ist da.", "Die Mutation A zu G ist da."),
        ("5x10^3,5", "5 mal 10 hoch 3 Komma 5"),
    ],
)
def test_a_german_sign_of_a_methods_section_is_read(printed: str, spoken: str) -> None:
    assert runs(printed, "de") == (spoken, spoken)


@pytest.mark.parametrize(
    "printed",
    [
        "if A>C then",
        "chr7q31",
        "0x10^3.5",
        "x^0.5y",
        "5 ly\u00b2",
        "yr\u00b2 and hr\u00b2",
        "x is 5m/s",
        "eV/cm",
        "The rate of deletion rose 12 bp to 40.",
    ],
)
def test_a_neighbour_of_these_signs_stays_as_printed(printed: str) -> None:
    assert runs(printed, "en") == (printed, printed)


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("a 2\u00b0 angle", "a 2 degree angle"),
        ("at 2\u00b0 north", "at 2 degrees north"),
        ("after 2 h 5 m of pipe", "after 2 hours 5 metres of pipe"),
        ("a wall 5 m 3 s later", "a wall 5 metres 3 seconds later"),
    ],
)
def test_a_unit_beside_these_signs_keeps_its_reading(printed: str, spoken: str) -> None:
    assert runs(printed, "en") == (spoken, spoken)


@pytest.mark.parametrize(
    "piece",
    ["chr1:1,000-", "x^0.5 ", "1h 5m ", "2\u00b0 and ", "yields fell ", "A>C ", "mc\u00b2 "],
)
def test_a_long_run_of_these_signs_takes_linear_time(piece: str) -> None:
    def seconds(count: int) -> float:
        start = time.perf_counter()
        runs(piece * count, "en")
        return time.perf_counter() - start

    seconds(10)
    short = min(seconds(1000) for _ in range(3))
    assert seconds(4000) < 8 * short + 0.1
