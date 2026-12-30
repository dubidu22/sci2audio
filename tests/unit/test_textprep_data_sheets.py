"""Data sheets, benchmarks and price lists (#3052), beside the regression cases."""

import time
from collections.abc import Callable

import pytest

from sci2audio.core import BlockKind
from sci2audio.testing import make_document, rebuilt_from_script
from sci2audio.textprep import StepContext, run_steps, spoken_text
from sci2audio.textprep.inline_maths import inline_maths
from sci2audio.textprep.measure_ranges import measure_ranges
from sci2audio.textprep.paired_amounts import paired_amounts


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
        ("gcc 4.10", "gcc 4 point 10"),
        (
            "numpy>=1.20,<2.10",
            "numpy greater than or equal to 1 point 20, less than 2 point 10",
        ),
        ("value>=1.20", "value greater than or equal to 1 point 2 0"),
        ("5 req/h and 9 reqs/min", "5 requests per hour and 9 requests per minute"),
        ("100M rows/s", "100 million rows per second"),
        ("$10/seat/year", "$10 per seat per year"),
        ("10% by wt.", "10% by weight."),
        ("a 1/2 W lamp", "a half watt lamp"),
        ("the 1/4 W and", "the quarter of a watt and"),
        ("12 MP voted", "12 MP voted"),
        ("It was 0.5 in. The", "It was 0.5 inches. The"),
        ("He put 5 in. The", "He put 5 in. The"),
        ("0.02 in. to 0.05 in.", "0.02 inches to 0.05 inches."),
        ("in 2015 in. The", "in 2015 in. The"),
        ("a gap (2 in.) was", "a gap (2 inches) was"),
        ("2x-3x", "2 to 3 times"),
        ("1.5x\u20132.5x", "1.5 to 2.5 times"),
        ("3x-5x = 4", "3x-5x equals 4"),
        ("y = 2x-3x", "y equals 2x-3x"),
        ("S \u2190 0", "S becomes 0"),
        ("\u03b8 \u2190 \u03b8 + 1", "\u03b8 becomes \u03b8 + 1"),
        ("A \u2190 B \u2190 C", "A \u2190 B \u2190 C"),
        ("\u2190 Back", "\u2190 Back"),
    ],
)
def test_a_data_sheet_is_read(printed: str, spoken: str) -> None:
    assert runs(printed, "en") == (spoken, spoken)


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("12V/7Ah", "12 volts, 7 ampere hours"),
        ("1 core/2 threads", "1 core, 2 threads"),
        ("1.0 GHz/2.5 GHz", "1 point 0 gigahertz, 2.5 gigahertz"),
        ("1,000 W/5 A", "1,000 watts, 5 amperes"),
        ("3 sets/10 reps", "3 sets, 10 reps"),
        ("230 V/50 Hz", "230 volts at 50 hertz"),
        ("10 V/A and 20 GB/s", "10 volts per ampere and 20 gigabytes per second"),
        ("4 cores/8", "4 cores/8"),
    ],
)
def test_two_amounts_over_a_slash_are_read(printed: str, spoken: str) -> None:
    assert runs(printed, "en") == (spoken, spoken)


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("3,5 kW/2 A", "3 Komma 5 Kilowatt, 2 Ampere"),
        ("150 PS/320 Nm", "150 PS, 320 Newtonmeter"),
        ("5 \u20ac/Lizenz", "5 Euro pro Lizenz"),
        ("1,5x\u20132x", "1 Komma 5 bis 2 mal"),
        ("6 l/100 km", "6 Liter pro 100 Kilometer"),
        ("eine Kamera mit 12 MP", "eine Kamera mit 12 Megapixel"),
        ("bei 12 MP", "bei 12 MP"),
    ],
)
def test_a_german_data_sheet_is_read(printed: str, spoken: str) -> None:
    assert runs(printed, "de") == (spoken, spoken)


@pytest.mark.parametrize(
    ("rule", "piece"),
    [
        (paired_amounts, "5V/"),
        (paired_amounts, "1 core/"),
        (measure_ranges, "2x-3x "),
        (measure_ranges, "2x-"),
        (inline_maths, "x \u2190 "),
        (inline_maths, "\u2190"),
    ],
)
def test_the_rules_take_time_in_step_with_the_length(
    rule: Callable[[str, str], object], piece: str
) -> None:
    def seconds(length: int) -> float:
        text = piece * (length // len(piece))
        best = float("inf")
        for _ in range(3):
            start = time.perf_counter()
            list(rule(text, "en"))  # type: ignore[call-overload]
            best = min(best, time.perf_counter() - start)
        return best

    assert seconds(40_000) < 0.02 + 8 * seconds(10_000)


@pytest.mark.parametrize(
    ("text", "language", "said"),
    [
        ("see part VIII.5\u20137", "en", "see part 8.5 to 7"),
        ("see chapters II.5\u20137", "en", "see chapters 2.5 to 7"),
        ("A \u21d0=<=3x", "en", "A is implied by less than or equal to 3x"),
        ("am 3.4. 1998:1", "de", "am 3.4. 1998:1"),
        ("95 %-KI [1; 1] Abb.", "de", "95 Prozent Konfidenzintervall 1 bis 1 Abb."),
        ("x\u2032(2019)", "de", "x Strich (2019)"),
    ],
)
def test_what_a_first_run_says_a_second_run_leaves(text: str, language: str, said: str) -> None:
    """D-577: six readings that the nightly property tests found to change (#3052)."""
    assert runs(text, language) == (said, said)
