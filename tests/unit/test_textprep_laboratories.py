"""Astronomy, laboratories, particle physics and excavations (#3056), beside the regression
cases."""

import time
from collections.abc import Callable

import pytest

from sci2audio.core import BlockKind
from sci2audio.testing import make_document, rebuilt_from_script
from sci2audio.textprep import StepContext, run_steps, spoken_text
from sci2audio.textprep.laboratories import of_a_field
from sci2audio.textprep.short_forms import short_forms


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
        ("F1,12=3.4, P < 0.05", "F of 1 and 12 equals 3.4, P less than 0.05"),
        ("F1,2 = 0", "F1,2 equals 0"),
        ("a 2\u2033 slit of the VLT", "a 2 arcsecond slit of the VLT"),
        ("a 5\u2033 pipe", "a 5 inch pipe"),
        ("10\u00b9\u00b9 M\u2609 and", "10 to the power of 11 solar masses and"),
        ("1 equiv) of 2.0 equiv.;", "1 equivalent) of 2 point 0 equivalents;"),
        ("25 mg/kg (p.o.) and", "25 milligrams per kilogram (by mouth) and"),
        ("a luminosity of 139 fb\u207b\u00b9.", "a luminosity of 139 inverse femtobarns."),
        ("a 12 fb file", "a 12 fb file"),
        ("It fell in Feb. The rest", "It fell in February. The rest"),
        ("Ask Jan. The rest", "Ask Jan. The rest"),
        ("the sup. was good", "the sup. was good"),
        ("80 mg NOx/km", "80 milligrams NOx per kilometre"),
        ("at RA 05:34:32, Dec +22:00:52", "at right ascension 05:34:32, declination +22:00:52"),
        (
            "1 M\u2609 = 2 \u00d7 10\u00b3\u2070 kg",
            "1 solar mass equals 2 times 10 to the power of 30 kilograms",
        ),
        ("a planet of 5 M\u2295 and 1.6 R\u2295", "a planet of 5 Earth masses and 1.6 Earth radii"),
        ("5 M\u2295 = 3", "5 Earth masses equals 3"),
        ("5 M \u2295 3", "5 M circled plus 3"),
        ("1 L\u2609 and 21 L\u2609,", "1 solar luminosity and 21 solar luminosities,"),
        ("1.0 equiv = 2 mmol", "1 point 0 equivalents equals 2 millimoles"),
    ],
)
def test_an_english_form_is_read(printed: str, spoken: str) -> None:
    assert runs(printed, "en") == (spoken, spoken)


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("F2,27 = 4,9", "F mit 2 und 27 Freiheitsgraden gleich 4 Komma 9"),
        ("in abs. Ethanol", "in absolutem Ethanol"),
        ("die abs. H\u00e4ufigkeit", "die abs. H\u00e4ufigkeit"),
        ("nach 28 d unter Wasser", "nach 28 Tagen unter Wasser"),
        ("Spektrograph, Spalt von 2\u2033", "Spektrograph, Spalt von 2 Bogensekunden"),
        ("ein 5\u2033-Rohr", "ein 5 Zoll-Rohr"),
        ("von N nach S", "von Nord nach S\u00fcd"),
        ("Es fiel im Febr. Der Rest", "Es fiel im Februar. Der Rest"),
        ("1 M\u2609 und 5 M\u2295 = 3", "1 Sonnenmasse und 5 Erdmassen gleich 3"),
        ("die Pbn. und 12 Pbn.", "die Probanden und 12 Probanden."),
        ("100 AD und 100 cal AD", "100 AD und 100 kalibriert nach Christus"),
    ],
)
def test_a_german_form_is_read(printed: str, spoken: str) -> None:
    assert runs(printed, "de") == (spoken, spoken)


@pytest.mark.parametrize(
    ("rule", "piece"),
    [
        (lambda text: list(of_a_field(text, "en")), "slit 2\u2033 "),
        (lambda text: list(of_a_field(text, "en")), "TeV 2 fb "),
        (lambda text: list(of_a_field(text, "en")), "spun the sup "),
        (lambda text: list(short_forms(text, "en")), "\u00b1 0.5 (stat"),
        (lambda text: list(short_forms(text, "de")), "\u00dcberstand abgen "),
    ],
)
def test_the_rules_take_time_in_step_with_the_length(
    rule: Callable[[str], object], piece: str
) -> None:
    def seconds(length: int) -> float:
        text = piece * (length // len(piece))
        best = float("inf")
        for _ in range(3):
            start = time.perf_counter()
            rule(text)
            best = min(best, time.perf_counter() - start)
        return best

    assert seconds(40_000) < 0.02 + 8 * seconds(10_000)
