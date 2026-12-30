"""Word histories, months of a year, rows and short forms of law and wards (#3049)."""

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
        ("O\u0113 f\u00e6der < PIE *patar", "O\u0113 f\u00e6der from Proto-Indo-European *patar"),
        ("Lat. pater > Fr. pere", "Latin pater becomes French pere"),
        ("*wer > war", "*wer becomes war"),
        ("by 11/2020", "by November 2020"),
        ("(04/2020\u201306/2021)", "(April 2020 to June 2021)"),
        ("P1\u2013P12 took part", "P1 to P12 took part"),
        ("37\u00b0C/5% CO2 for", "37 degrees Celsius and 5% CO2 for"),
        ("section s 2 of the Data Protection Act", "section s 2 of the Data Protection Act"),
        ("in s 2 of the Data Protection Act", "in section 2 of the Data Protection Act"),
        ("Ps 123, 4", "Psalm 123, 4"),
        ("with 210 ff.", "with 210 folios."),
        ("It is 700ff.", "It is 700 and following."),
        ("fed 2x/d and", "fed 2 times per day and"),
    ],
)
def test_the_form_is_read(printed: str, spoken: str) -> None:
    assert runs(printed, "en") == (spoken, spoken)


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("lat. pater > frz. p\u00e8re", "lateinisch pater wird zu franz\u00f6sisch p\u00e8re"),
        ("Stand: 04/2020", "Stand: April 2020"),
        ("Es begann in 04/2020.", "Es begann im April 2020."),
        ("von 04/2020 \u2013 06/2021", "von April 2020 bis Juni 2021"),
        (
            "Das wuchs bei 37 \u00b0C/5,5 % CO2.",
            "Das wuchs bei 37 Grad Celsius und 5 Komma 5 Prozent CO2.",
        ),
        ("3\u00d7/Wo", "3 mal pro Woche"),
        ("Taf. IV zeigt", "Tafel 4 zeigt"),
        ("\u00d8 52 kg", "im Durchschnitt 52 Kilogramm"),
        ("\u00d8 5 mm", "Durchmesser 5 Millimeter"),
        ("(Z. 12)", "(Zeile 12)"),
    ],
)
def test_the_german_form_is_read(printed: str, spoken: str) -> None:
    assert runs(printed, "de") == (spoken, spoken)


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("*p < 0.05", "*p less than 0.05"),
        ("*p > 0.05, n = 3", "*p greater than 0.05, n equals 3"),
        ("cost *x > 3", "cost *x greater than 3"),
        ("if ME > 5", "if ME greater than 5"),
    ],
)
def test_a_comparison_is_no_word_history(printed: str, spoken: str) -> None:
    assert runs(printed, "en") == (spoken, spoken)


@pytest.mark.parametrize(
    ("printed", "language"),
    [
        ("issue 04/2020", "en"),
        ("Heft 04/2020", "de"),
        ("P1\u2013P2", "en"),
        ("in s. 2 of the run", "en"),
        ("Ps 12 were tested", "en"),
        ("J. Eng. mech", "en"),
        ("2x/dl", "de"),
        ("Schmerz re. Bein", "de"),
    ],
)
def test_a_neighbour_stays_as_printed(printed: str, language: str) -> None:
    assert runs(printed, language) == (printed, printed)


@pytest.mark.parametrize(
    "piece", ["*wer > ", "04/2020\u2013", "P1\u2013P9 ", "Ps 23 ", "s 2(1) ", "700ff. "]
)
def test_a_long_run_of_these_forms_takes_linear_time(piece: str) -> None:
    def seconds(count: int) -> float:
        start = time.perf_counter()
        runs(piece * count, "en")
        return time.perf_counter() - start

    seconds(10)
    short = min(seconds(500) for _ in range(3))
    assert seconds(2000) < 8 * short + 0.1
