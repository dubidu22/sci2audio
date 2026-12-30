"""The dash between two measures that each carry their unit or sign (#3045)."""

import time

import pytest

from sci2audio.textprep.measure_ranges import measure_ranges


def _said(text: str, language: str) -> str:
    for dash in sorted(measure_ranges(text, language), key=lambda one: one.start, reverse=True):
        text = text[: dash.start] + dash.replacement + text[dash.end :]
    return text


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("$5\u2013$10 each", "$5 to $10 each"),
        ("\u20ac1.5m\u2013\u20ac2m", "\u20ac1.5m to \u20ac2m"),
        ("2.5%\u20133.5% of", "2.5% to 3.5% of"),
        ("5 kg \u2013 10 kg", "5 kg to 10 kg"),
        ("5 kg\u201310 kg\u201315 kg", "5 kg to 10 kg to 15 kg"),
        ("20 \u00b0C\u201325 \u00b0C", "20 \u00b0C to 25 \u00b0C"),
        ("\u22125 \u00b0C\u201310 \u00b0C", "\u22125 \u00b0C to 10 \u00b0C"),
        ("30 s\u20135 min", "30 s to 5 min"),
        ("8:00 am - 5:00 pm", "8:00 am to 5:00 pm"),
        ("11 am\u20132 pm", "11 am to 2 pm"),
        ("5 mg\u201310 mg/kg", "5 mg to 10 mg/kg"),
        ("1/2 inch\u20131 inch", "1/2 inch to 1 inch"),
        ("3rd\u20134th centuries", "3rd to 4th centuries"),
        ("1.5x\u20132x faster", "1.5 to 2 times faster"),
        ("100%\u201350%", "100% to 50%"),
    ],
)
def test_the_dash_between_two_measures_is_read(printed: str, said: str) -> None:
    assert _said(printed, "en") == said


def test_german_reads_it_bis() -> None:
    assert (
        _said("5 \u20ac\u201310 \u20ac, 3 J.\u20135 J.", "de")
        == "5 \u20ac bis 10 \u20ac, 3 J. bis 5 J."
    )


@pytest.mark.parametrize(
    "printed",
    [
        "1H\u20131H",
        "13C\u201315N",
        "2n\u20133n",
        "2x\u20133x + 1",
        "5'\u20133'",
        "3'\u20135'",
        "5% \u2013 3% less",
        "10 kg - 5 kg",
        "2 times \u20133 times",
        "5 kg\u201310 %",
        "5 kg\u20135 kg",
        "v1.5 kg\u201310",
    ],
)
def test_what_is_no_range_keeps_its_dash(printed: str) -> None:
    assert _said(printed, "en") == printed


@pytest.mark.parametrize(
    "piece", ["5 kg\u2013", "1.", "5 ", "1:", "5 mg/mg/", "$5", "ab", "5 kg - "]
)
def test_a_long_run_is_read_in_linear_time(piece: str) -> None:
    def seconds(times: int) -> float:
        text = piece * times
        best = float("inf")
        for _ in range(3):
            start = time.perf_counter()
            list(measure_ranges(text, "en"))
            best = min(best, time.perf_counter() - start)
        return best

    assert seconds(4_000) < 0.05 + 12 * seconds(1_000)
