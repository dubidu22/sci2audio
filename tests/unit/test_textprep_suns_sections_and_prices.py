"""The Sun's sign, a statute's paragraphs and laboratory short forms (#3088)."""

from __future__ import annotations

import pytest
from linear_time import assert_linear

from sci2audio.core import BlockKind
from sci2audio.testing import make_document
from sci2audio.textprep import StepContext, run_steps, spoken_text
from sci2audio.textprep.short_forms import short_forms
from sci2audio.textprep.statutes import paragraphs_of_a_statute


def _said(text: str, language: str) -> str:
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    return spoken_text(run_steps(document, StepContext(language), strict=True).script())


def _both_runs(text: str, language: str) -> tuple[str, str]:
    first = _said(text, language)
    return first, _said(first, language)


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("A 15 M\u2299 star explodes.", "A 15 solar mass star explodes."),
        ("The rate is 5 M\u2299 yr\u22121 there.", "The rate is 5 solar masses per year there."),
        ("We write M\u2299N for it.", "We write M circled dot N for it."),
        ("The dose was 10 mg/kg b.w.", "The dose was 10 milligrams per kilogram body weight."),
        (
            "It was 10 mg/kg b.w. Rats survived.",
            "It was 10 milligrams per kilogram body weight. Rats survived.",
        ),
        ("Stirred at rt overnight.", "Stirred at room temperature overnight."),
        ("Workers at RT covered it.", "Workers at RT covered it."),
        ("Compounds eluted at RT 5.2 min.", "Compounds eluted at RT 5.2 minutes."),
    ],
)
def test_english(printed: str, said: str) -> None:
    assert _both_runs(printed, "en") == (said, said)


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("Nach \u00a7 823 I haftet er.", "Nach \u00a7 823 Absatz 1 haftet er."),
        ("Nach \u00a7 280 I. Das ist klar.", "Nach \u00a7 280 Absatz 1. Das ist klar."),
        (
            "Nach \u00a7 263 III 2 Nr. 1 StGB gilt es.",
            "Nach \u00a7 263 Absatz 3 Satz 2 Nummer 1 StGB gilt es.",
        ),
        ("Nach \u00a7 7 Buch II gilt es.", "Nach \u00a7 7 Buch 2 gilt es."),
        ("Nach \u00a7 280 Abs. 1 BGB gilt es.", "Nach \u00a7 280 Absatz 1 BGB gilt es."),
        (
            "Art. 2 I i. V. m. Art. 1 I GG sch\u00fctzt.",
            "Artikel 2 Absatz 1 in Verbindung mit Artikel 1 Absatz 1 GG sch\u00fctzt.",
        ),
        ("Die SS 1942 war dort.", "Die SS 19 hundert 42 war dort."),
        ("Im Sommer (SS 2020) fiel es aus.", "Im Sommer (Sommersemester 2020) fiel es aus."),
        ("Sie arbeitet bei RT Deutsch.", "Sie arbeitet bei RT Deutsch."),
        (
            "Er gab 10 mg/kg KGW i.p. ein.",
            "Er gab 10 Milligramm pro Kilogramm K\u00f6rpergewicht intraperitoneal ein.",
        ),
    ],
)
def test_german(printed: str, said: str) -> None:
    assert _both_runs(printed, "de") == (said, said)


@pytest.mark.parametrize(
    "piece", ["\u00a7 280 I 1, ", "\u00a7 1 I, 2 II, 3 V, ", "Art. 2 I ", "I 1 ", "Paragrafen "]
)
def test_a_statutes_paragraphs_are_read_in_linear_time(piece: str) -> None:
    assert_linear(
        lambda text: list(paragraphs_of_a_statute(text)), lambda n: (piece * n)[:n], 40_000
    )


@pytest.mark.parametrize(
    "piece", ["2 h at RT ", "stirred ", "10 mg/kg b.w. ", "SS 2020 ", "M\u2299 "]
)
def test_these_short_forms_are_read_in_linear_time(piece: str) -> None:
    def run(text: str) -> None:
        for language in ("en", "de"):
            list(short_forms(text, language))

    assert_linear(run, lambda n: (piece * n)[:n], 20_000)
