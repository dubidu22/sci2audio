"""Seconds, rates, catalogue notes, Apgar scores, heights and short dates (#3099), beside the
regression cases.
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
        ("It rose at 9.8 m/sec\u00b2 here.", "It rose at 9.8 metres per second squared here."),
        ("It rose at 9.8 m/sec^2 here.", "It rose at 9.8 metres per second squared here."),
        ("Wait 1 sec. more or 5 sec. more.", "Wait 1 second more or 5 seconds more."),
        ("A 5-sec rest.", "A 5-second rest."),
        # a secant and a section are no seconds
        ("So y = 2 sec x here.", "So y equals 2 sec x here."),
        ("In 2010 sec. 4 changed.", "In 2010 section 4 changed."),
        ("Inv. no. 12 is a bowl.", "Inventory no. 12 is a bowl."),
        ("Pay as inv. no. 7 is overdue.", "Pay as invoice no. 7 is overdue."),
        ("The rev. pagination is new.", "The rev. pagination is new."),
        ("Apgar scores were 8/9.", "Apgar scores were 8 and 9."),
        (
            "Apgar scores of 8/9/10 at 1/5/10 min.",
            "Apgar scores of 8, 9 and 10 at 1, 5 and 10 minutes.",
        ),
        ("The Apgar score was 9/10.", "The Apgar score was 9 out of 10."),
        ("It took 1/5 min here.", "It took a fifth of a minute here."),
    ],
)
def test_english_texts_are_read(printed: str, spoken: str) -> None:
    assert runs(printed, "en") == (spoken, spoken)


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("Der Turm ist 12 m h.", "Der Turm ist 12 Meter hoch."),
        ("Es dauert 5 h.", "Es dauert 5 Stunden."),
        ("Vs. 3 ist alt.", "Vers 3 ist alt."),
        ("Gut vs. b\u00f6se.", "Gut versus b\u00f6se."),
        ("Rs. C-131/12 gilt.", "Rs. C-131/12 gilt."),
        ("SuS (Sch\u00fcler) kamen.", "SuS (Sch\u00fcler) kamen."),
        ("Der Brief v. 3.5.98 fehlt.", "Der Brief vom dritten Mai 98 fehlt."),
        (
            "Version 1.1.24\u20131.2.25 kam.",
            "Version 1 Punkt 1 Punkt 24 bis 1 Punkt 2 Punkt 25 kam.",
        ),
    ],
)
def test_german_texts_are_read(printed: str, spoken: str) -> None:
    assert runs(printed, "de") == (spoken, spoken)
