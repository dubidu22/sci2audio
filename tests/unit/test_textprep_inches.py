"""Inches with a fraction, German inches and arcseconds (#3058, #3056)."""

import time

import pytest

from sci2audio.core import BlockKind
from sci2audio.testing import make_document, rebuilt_from_script
from sci2audio.textprep import StepContext, run_steps, spoken_text
from sci2audio.textprep.adverts import inches_in_german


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
        ('ein 27" Monitor', "ein 27 Zoll Monitor"),
        ('Ein 24" x 36" Bildschirm', "Ein 24 Zoll mal 36 Zoll Bildschirm"),
        ("Felge 17\u2033\u00d77\u2033", "Felge 17 Zoll mal 7 Zoll"),
        ("Rohre: 1\u00bd\u2033, 2 \u00bd\u2033", "Rohre: eineinhalb Zoll, zweieinhalb Zoll"),
        ("Rohre von 2\u20133\u2033", "Rohre von 2 bis 3 Zoll"),
        ('Nach "Kapitel 27" kam ein 24" Monitor', 'Nach "Kapitel 27" kam ein 24 Zoll Monitor'),
        # a quotation's end, a pause of seconds, a place and a time
        ('Er sagte "Kapitel 27" Monitor an', 'Er sagte "Kapitel 27" Monitor an'),
        ('Er las \u201eKapitel 27" Monitor', 'Er las \u201eKapitel 27" Monitor'),
        ("10 \u00d7 30\u2033 Pause", "10 mal 30\u2033 Pause"),
        ("Lauf in 3\u2032 12\u2033 mit Rad", "Lauf in 3\u2032 12\u2033 mit Rad"),
        (
            "Das Rad steht bei 52\u00b0 31\u2032 12\u2033 N",
            "Das Rad steht bei 52 Grad 31 Minuten 12 Sekunden Nord",
        ),
    ],
)
def test_a_german_inch_is_said_beside_what_is_measured_so(printed: str, spoken: str) -> None:
    assert runs(printed, "de") == (spoken, spoken)


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("a \u00bd\u2033 pipe", "a half inch pipe"),
        ("pipes of \u00bd\u2033", "pipes of half an inch"),
        ("at 2\u00bd\u2033.", "at 2 and a half inches."),
        ('a \u00bc" bolt', "a quarter inch bolt"),
        ("a 5\u2033 hole", "a 5 inch hole"),
        ("The slit is 2\u2033 wide.", "The slit is 2 inches wide."),
        ("an 8\u2033 telescope for photometry", "an 8 inch telescope for photometry"),
        ("a 1\u2033 slit for photometry", "a 1 arcsecond slit for photometry"),
        ("a resolution of 4K", "a resolution of 4K"),
        ("in 4K and 8K", "in 4K and 8K"),
        ("paid 4K and 8K.", "paid 4 thousand and 8 thousand."),
    ],
)
def test_an_english_inch_is_said(printed: str, spoken: str) -> None:
    assert runs(printed, "en") == (spoken, spoken)


@pytest.mark.parametrize("piece", ['Rad 24" x 36" ', '"Rad 5 ', "Rad 24\u2033 x "])
def test_long_runs_of_inch_signs_take_time_in_step_with_the_length(piece: str) -> None:
    def seconds(length: int) -> float:
        text = piece * (length // len(piece))
        best = float("inf")
        for _ in range(3):
            start = time.perf_counter()
            list(inches_in_german(text))
            best = min(best, time.perf_counter() - start)
        return best

    assert seconds(40_000) < 0.02 + 8 * seconds(10_000)
