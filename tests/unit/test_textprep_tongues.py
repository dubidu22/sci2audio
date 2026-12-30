"""Word histories, grammars, rocks, philosophers, schools and small print (#3062), beside the
regression cases."""

import time
from collections.abc import Callable

import pytest

from sci2audio.core import BlockKind
from sci2audio.testing import make_document, rebuilt_from_script
from sci2audio.textprep import StepContext, run_steps, spoken_text
from sci2audio.textprep.short_forms import short_forms
from sci2audio.textprep.tongues import bearings_de, cited_words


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
        ("Goth. fadar, OE wif", "Gothic fadar, Old English wif"),
        ("Fr. eau < Lat. aqua", "French eau from Latin aqua"),
        ("It is ME time", "It is ME time"),
        ("OE time, ON time", "OE time, ON time"),
        ("the U. Triassic and", "the Upper Triassic and"),
        ("the U. of Cambridge", "the U. of Cambridge"),
        ("in the acc. case", "in the accusative case"),
        ("the gen. pop. of", "the gen. pop. of"),
        ("spelled so in AmE and BrE.", "spelled so in American English and British English."),
        ("left at 0600Z and", "left at 0600 Zulu and"),
        ("the hw. was due", "the homework was due"),
        ("mp. 114 \u00b0C", "melting point 114 degrees Celsius"),
        ("on mp. 114 of", "on mp. 114 of"),
    ],
)
def test_an_english_form_is_read(printed: str, spoken: str) -> None:
    assert runs(printed, "en") == (spoken, spoken)


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("Mhd. wip > nhd. Weib", "Mittelhochdeutsch wip wird zu neuhochdeutsch Weib"),
        ("die ahd. Texte", "die althochdeutschen Texte"),
        ("den Ob. Jura", "den Oberen Jura"),
        ("die Ob. Kreide", "die Obere Kreide"),
        ("Streichen N45\u00b0O", "Streichen Nord 45 Grad Ost"),
        ("wuchs auf 1.200 MA", "wuchs auf 1200 MA"),
        ("Aufg. 3 (2 P.)", "Aufgabe 3 (2 Punkte)"),
        ("Er spielte mit P. Meyer", "Er spielte mit P. Meyer"),
        ("vertr. d. d. Bgm.", "vertreten durch den B\u00fcrgermeister."),
        ("Kinder gern m. Hund", "Kinder gern mit Hund"),
        ("eine Strecke von 3 m. Danach", "eine Strecke von 3 Meter. Danach"),
    ],
)
def test_a_german_form_is_read(printed: str, spoken: str) -> None:
    assert runs(printed, "de") == (spoken, spoken)


@pytest.mark.parametrize(
    ("rule", "piece"),
    [
        (lambda text: list(cited_words(text, "en")), "Goth. fadar, "),
        (lambda text: list(cited_words(text, "en")), "Fr. '"),
        (lambda text: list(cited_words(text, "de")), "ahd. fater "),
        (lambda text: list(bearings_de(text)), "N45\u00b0 "),
        (lambda text: list(short_forms(text, "en")), "fat (3 g sat "),
        (lambda text: list(short_forms(text, "de")), "wurde angen "),
        (lambda text: list(short_forms(text, "de")), "Zeugnis: Ma "),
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
