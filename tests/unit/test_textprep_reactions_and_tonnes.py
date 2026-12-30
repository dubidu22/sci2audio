"""The arrows of chemical reactions, tonnes, a child's age and short forms (#3095), beside the
regression cases.
"""

from __future__ import annotations

import pytest
from linear_time import assert_linear

from sci2audio.core import BlockKind
from sci2audio.testing import make_document, rebuilt_from_script
from sci2audio.textprep import StepContext, run_steps, spoken_text
from sci2audio.textprep.chemistry import reactions
from sci2audio.textprep.daily_life import tonnes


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
        (
            "So 2H\u2082 + O\u2082 \u2192 2H\u2082O is fast.",
            "So 2H\u2082 + O\u2082 gives 2H\u2082O is fast.",
        ),
        (
            "So 2H\u2082 + O\u2082 \u2212\u2192 2H\u2082O runs.",
            "So 2H\u2082 + O\u2082 gives 2H\u2082O runs.",
        ),
        ("So 2 H2 + O2 --> 2 H2O runs.", "So 2 H2 + O2 gives 2 H2O runs."),
        ("The path CO\u2082\u2192CO is known.", "The path CO\u2082 gives CO is known."),
        (
            "So CO\u2082 + H\u2082O \u21cc H\u2082CO\u2083 is slow.",
            "So CO\u2082 + H\u2082O in equilibrium with H\u2082CO\u2083 is slow.",
        ),
        (
            "So E + S \u21cc ES \u2192 E + P holds.",
            "So E + S in equilibrium with ES gives E + P holds.",
        ),
        ("The map C\u2081 \u2192 C\u2082 is onto.", "The map C\u2081 \u2192 C\u2082 is onto."),
        ("The rule S \u2192 NP VP holds.", "The rule S \u2192 NP VP holds."),
        ("If P \u2192 Q holds, so be it.", "If P \u2192 Q holds, so be it."),
        ("The symbol \u21cc means balance.", "The symbol \u21cc means balance."),
        ("The ship displaced 12,000 t.", "The ship displaced 12,000 tonnes."),
        ("A 40 t lorry and two 5 t trucks.", "A 40 tonne lorry and two 5 tonne trucks."),
        ("It weighs 1 t.", "It weighs 1 tonne."),
        ("We made 5 kt of steel.", "We made 5 kilotonnes of steel."),
        ("The gust reached 45 kt.", "The gust reached 45 knots."),
        ("The truck has 2 t + 3 left.", "The truck has 2 t + 3 left."),
        ("The value was 7.5 t here.", "The value was 7.5 t here."),
        ("He is 3 yrs 4 mos old.", "He is 3 years 4 months old."),
        ("Aged 18 mos, she fell.", "Aged 18 months, she fell."),
        ("It had 2.3% org. C here.", "It had 2.3% organic C here."),
        ("See Bodl. Lib., MS Ashmole 61.", "See Bodleian Library, MS Ashmole 61."),
        ("It has a 24\u201370 mm f/2.8 lens.", "It has a 24 to 70 millimetre f/2.8 lens."),
    ],
)
def test_english_texts_are_read(printed: str, spoken: str) -> None:
    assert runs(printed, "en") == (spoken, spoken)


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("So 2H\u2082 + O\u2082 \u2192 2H\u2082O.", "So 2H\u2082 + O\u2082 ergibt 2H\u2082O."),
        (
            "So CO\u2082 + H\u2082O \u21cc H\u2082CO\u2083.",
            "So CO\u2082 + H\u2082O im Gleichgewicht mit H\u2082CO\u2083.",
        ),
        ("Das Kind (3 J. 4 Mon.) schlief.", "Das Kind (3 Jahre 4 Monate) schlief."),
        ("Das Kind ist 3 J. 4 M. alt.", "Das Kind ist 3 Jahre 4 Monate alt."),
        ("Es sind 3 J. Das ist wenig.", "Es sind 3 Joule. Das ist wenig."),
        ("Mittelwert 12, Min. 8, Max. 17.", "Mittelwert 12, Minimum 8, Maximum 17."),
        ("Max. 5 Personen kamen.", "Maximal 5 Personen kamen."),
        ("Er hat 3.400 Ew. (Stand: 2020).", "Er hat 3400 Einwohner (Stand: 2020)."),
        ("Er wog 5 t statt 7 t.", "Er wog 5 Tonnen statt 7 Tonnen."),
        ("Es waren 5 kt Stahl.", "Es waren 5 Kilotonnen Stahl."),
        ("Es sind 2 t-Tests.", "Es sind 2 t-Tests."),
        ("Es gilt x = 3 t + 4.", "Es gilt x gleich 3 t + 4."),
        ("Das Flst. 12/3 ist gro\u00df.", "Das Flurst\u00fcck 12/3 ist gro\u00df."),
        ("Man nehme 2 Eier (Gr. M).", "Man nehme 2 Eier (Gr\u00f6\u00dfe M)."),
    ],
)
def test_german_texts_are_read(printed: str, spoken: str) -> None:
    assert runs(printed, "de") == (spoken, spoken)


@pytest.mark.parametrize("piece", ["H\u2082O", "2H\u2082 \u2192 ", "A \u21cc B C", "(OH)\u2082"])
def test_reactions_take_linear_time(piece: str) -> None:
    assert_linear(lambda text: list(reactions(text, "en")), lambda n: piece * n, 400)


@pytest.mark.parametrize("piece", ["12 t ", "1,2.", "1 Komma 5 t "])
def test_tonnes_take_linear_time(piece: str) -> None:
    assert_linear(lambda text: list(tonnes(text, "de")), lambda n: "Er wog 1 t " + piece * n, 400)
