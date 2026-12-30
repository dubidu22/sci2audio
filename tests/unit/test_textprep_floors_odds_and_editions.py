"""Floors, the time of a day, odds, editions, recipes and catalogue notes (#3096), and a power
before a letter with a hat (#3098), beside the regression cases.
"""

from __future__ import annotations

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
        ("The odds were 5/1.", "The odds were 5 to 1."),
        ("At odds of 7/2 it won.", "At odds of 7 to 2 it won."),
        ("The ratio of M:F was 3:2.", "The ratio of M to F was 3 to 2."),
        ("The M:F ratio was 3:2.", "The M to F ratio was 3 to 2."),
        ("Mix 1 pt. cream with 2 qt. milk.", "Mix 1 pint cream with 2 quarts milk."),
        ("See pp. 12\u201315, esp. n. 3.", "See pages 12 to 15, especially note 3."),
        ("The map (opp. p. 24) is lost.", "The map (opposite page 24) is lost."),
        ("Trans. J. Smith; ed. A. Brown.", "Translated by J. Smith; edited by A. Brown."),
        ("The trans. fat was low.", "The trans. fat was low."),
        ("He was an ed. A man left.", "He was an ed. A man left."),
        ("It is 1.2M (est.).", "It is 1.2 million (estimated)."),
        ("It costs 5% (min. $50).", "It costs 5% (minimum $50)."),
        ("Prof. em. Smith spoke.", "Professor emeritus Smith spoke."),
        # a power before a letter with a hat, and a star after a citation with its page (#3098)
        ("Here \u03c3\u00b2\u00db is small.", "Here \u03c3 squared U-hat is small."),
        ("We use x\u00b2x\u0304 here.", "We use x squared x-bar here."),
        ("The A [12, p. 3]\u2217 here.", "The A star here."),
    ],
)
def test_english_texts_are_read(printed: str, spoken: str) -> None:
    assert runs(printed, "en") == (spoken, spoken)


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("Die Praxis ist im EG li. neben dir.", "Die Praxis ist im Erdgeschoss links neben dir."),
        ("Es hat 320 S. u. 24 Abb.", "Es hat 320 Seiten und 24 Abbildungen."),
        ("Kurs: Di., 3.3., 14\u201316 h.", "Kurs: Dienstag, dritter M\u00e4rz, 14 bis 16 Uhr."),
        ("Er kommt am 5.10. um 18 h.", "Er kommt am f\u00fcnften Oktober um 18 Uhr."),
        ("Es dauert 14\u201316 h.", "Es dauert 14 bis 16 Stunden."),
        ("M\u00fcller u. a. (im Druck) irren.", "M\u00fcller und andere irren."),
        ("In Wien u. a. (siehe unten) gilt es.", "In Wien unter anderem (siehe unten) gilt es."),
        ("Die 2., verb. u. erw. Aufl. kam.", "Die zweite, verbesserte und erweiterte Auflage kam."),
        ("Die 3., erg. Aufl. kam.", "Die dritte, erg\u00e4nzte Auflage kam."),
        ("Zahlbar innerh. 14 Tg. netto.", "Zahlbar innerhalb von 14 Tagen netto."),
        ("Das Auto hat 120 Tkm.", "Das Auto hat 120 tausend Kilometer."),
        ("Tel. 1234 (App. 89).", "Telefon 1234 (Apparat 89)."),
        ("Zub.: 20 Min.", "Zubereitung: 20 Minuten."),
        ("Es sind 1,2 Mio. (gesch.).", "Es sind 1 Komma 2 Millionen (gesch\u00e4tzt)."),
    ],
)
def test_german_texts_are_read(printed: str, spoken: str) -> None:
    assert runs(printed, "de") == (spoken, spoken)
