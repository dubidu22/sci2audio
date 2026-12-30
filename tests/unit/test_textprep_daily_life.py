"""Courts, kitchens, matches, clinics and journeys (#3059), beside the regression cases."""

import time
from collections.abc import Callable

import pytest

from sci2audio.core import BlockKind
from sci2audio.testing import make_document, rebuilt_from_script
from sci2audio.textprep import StepContext, run_steps, spoken_text
from sci2audio.textprep.daily_life import amounts_of_a_day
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
        ("a loss of $5mm", "a loss of $5 million"),
        ("a pin of 5mm", "a pin of 5 millimetres"),
        ("12 W. 3rd St. and", "12 West 3rd Street and"),
        ("a force of 45 N. The rest", "a force of 45 newtons. The rest"),
        ("arr. JFK 9:20", "arriving JFK 9:20"),
        ("a ratio of 10:15", "a ratio of 10 to 15"),
        ("c/o Jane Smith", "care of Jane Smith"),
        ("The pt. c/o cough x 3 d", "The patient complaining of cough for 3 days"),
        ("a 3 x 5 grid", "a 3 times 5 grid"),
        ("SpO2 of 91% on RA.", "SpO2 of 91% on room air."),
        ("He is on RA", "He is on RA"),
        ("the mot. of the engine", "the mot. of the engine"),
        ("after ~5h", "after about 5 hours"),
        ("in the ~50s", "in the about 50s"),
    ],
)
def test_an_english_form_is_read(printed: str, spoken: str) -> None:
    assert runs(printed, "en") == (spoken, spoken)


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("nach Gl. 7 gilt", "nach Gleichung 7 gilt"),
        ("auf Gl. 7 beruht", "auf Gleichung 7 beruht"),
        ("Der Zug steht auf Gl. 7.", "Der Zug steht auf Gleis 7."),
        ("um 9 h l\u00e4nger", "um 9 Stunden l\u00e4nger"),
        ("um 9 h s. t. im HS", "um 9 Uhr sine tempore im HS"),
        ("mit einem 2 m gr. Baum", "mit einem 2 Meter gro\u00dfen Baum"),
        ("V. a. die Kosten", "Vor allem die Kosten"),
        ("12 g E, 5 g F", "12 Gramm E, 5 Gramm F"),
        ("Der BP lag bei 5 BP", "Der BP lag bei 5 BP"),
        ("in der 34. Min. traf er", "in der vierunddrei\u00dfigsten Minute traf er"),
        ("Phase I Abb.", "Phase 1 Abb."),
        ("Band mit 12 Abb. und", "Band mit 12 Abbildungen und"),
        ("nach ~5h", "nach etwa 5 Stunden"),
    ],
)
def test_a_german_form_is_read(printed: str, spoken: str) -> None:
    assert runs(printed, "de") == (spoken, spoken)


@pytest.mark.parametrize(
    ("rule", "piece"),
    [
        (lambda text: list(amounts_of_a_day(text, "en")), "$5,"),
        (lambda text: list(amounts_of_a_day(text, "en")), "12 N. Main "),
        (lambda text: list(amounts_of_a_day(text, "en")), "pt. pain x "),
        (lambda text: list(amounts_of_a_day(text, "de")), "in der 12., 34. "),
        (lambda text: list(short_forms(text, "en")), "pt. M c/o "),
        (lambda text: list(short_forms(text, "de")), "ICE Rendite kcal 5 g "),
        (lambda text: list(short_forms(text, "de")), "heir. "),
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
