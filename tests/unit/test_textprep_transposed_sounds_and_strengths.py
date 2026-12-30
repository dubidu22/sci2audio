"""Transposed brackets, letters of a language, the strength of a solution and short forms of
grammar, law and the laboratory (#3094), beside the regression cases.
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
        ("Let (1, 2)\u1d40 be given.", "Let (1, 2) transposed be given."),
        ("The adj. r\u00b2 = .83 fell.", "The adjusted r squared equals .83 fell."),
        ("The adj. R^2 fell.", "The adjusted R squared fell."),
        ("It was adj. for age.", "It was adj. for age."),
        ("We used 1\u00d7 PBS and 10x TBS.", "We used 1 X PBS and 10 X TBS."),
        ("We used 5X loading dye.", "We used 5 X loading dye."),
        ("It is 2x faster in PBS.", "It is 2 times faster in PBS."),
        ("It has a max. of 85 mm.", "It has a maximum of 85 millimetres."),
        (
            "The 3rd pers. sg. pres. indic. here.",
            "The 3rd person singular present indicative here.",
        ),
        ("In Rom. law it was void.", "In Roman law it was void."),
        ("They won 3\u20131 (agg. 5\u20132).", "They won 3 to 1 (aggregate 5 to 2)."),
        ("The c.v. was 12%.", "The coefficient of variation was 12%."),
        ("The c.v. was long.", "The c.v. was long."),
        ("The long \u00e2 is old.", "The long \u00e2 is old."),
        ("The estimate \u00e2 is good.", "The estimate a-hat is good."),
    ],
)
def test_english_texts_are_read(printed: str, spoken: str) -> None:
    assert runs(printed, "en") == (spoken, spoken)


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("Sei (1, 2)\u1d40 gegeben.", "Sei (1, 2) transponiert gegeben."),
        ("Mhd. \u00e2 wurde zu nhd. a.", "Mittelhochdeutsch \u00e2 wurde zu neuhochdeutsch a."),
        ("Das lange \u00e2 steht dort.", "Das lange \u00e2 steht dort."),
        ("Der Sch\u00e4tzer \u00e2 ist gut.", "Der Sch\u00e4tzer a-Dach ist gut."),
        (
            "Es ist 3. Pers. Sg. Pr\u00e4s. Ind. Akt.",
            "Es ist dritte Person Singular Pr\u00e4sens Indikativ Aktiv.",
        ),
        ("Er lag bei ,85 und ,91.", "Er lag bei 0 Komma 8 5 und 0 Komma 9 1."),
        ("Leukos 12,3 Gpt/l.", "Leukos 12 Komma 3 Gigapartikel pro Liter."),
        (
            "So die h. M.; a. A. M\u00fcller.",
            "So die herrschende Meinung; anderer Ansicht M\u00fcller.",
        ),
        ("M\u00fcller, A. A., schrieb es.", "M\u00fcller, A. A., schrieb es."),
        ("Der Bekl. zahlt, der Kl. nicht.", "Der Beklagte zahlt, der Kl\u00e4ger nicht."),
        ("Die Kosten tr\u00e4gt der Bekl.", "Die Kosten tr\u00e4gt der Beklagte."),
    ],
)
def test_german_texts_are_read(printed: str, spoken: str) -> None:
    assert runs(printed, "de") == (spoken, spoken)
