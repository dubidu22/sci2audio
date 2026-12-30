"""Ranges of hours, decades, parts of a law, patients, scales and counted nouns (#3091, #3092,
#3093), beside the regression cases.
"""

from __future__ import annotations

import pytest
from linear_time import assert_linear

from sci2audio.core import BlockKind
from sci2audio.testing import make_document, rebuilt_from_script
from sci2audio.textprep import StepContext, run_steps, spoken_text
from sci2audio.textprep.dated_names import names_no_author
from sci2audio.textprep.measures import running_times, scales_of_ten
from sci2audio.textprep.statutes import parts_of_a_sentence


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
        # ranges of hours
        ("Es dauert 2:15\u20133:30 h.", "Es dauert 2 Stunden 15 Minuten bis 3 Stunden 30 Minuten."),
        (
            "Es dauerte 2:15 und 3:30 Stunden.",
            "Es dauerte 2 Stunden 15 Minuten und 3 Stunden 30 Minuten.",
        ),
        ("Ge\u00f6ffnet von 8:00 bis 17:00 h.", "Ge\u00f6ffnet von 8 Uhr bis 17 Uhr."),
        ("Ge\u00f6ffnet von 8:30 bis 17:30 h.", "Ge\u00f6ffnet von 8 Uhr 30 bis 17 Uhr 30."),
        ("Mo\u2013Fr 9\u201318 h.", "Montag bis Freitag 9 bis 18 Uhr."),
        # a day after its weekday
        ("Am Dienstag, d. 5.3., tagt er.", "Am Dienstag, dem f\u00fcnften M\u00e4rz, tagt er."),
        ("In den 80er/90er Jahren.", "In den 80er und 90er Jahren."),
        ("Im II./III. Jh. n. Chr.", "Im zweiten und dritten Jahrhundert nach Christus."),
        # the parts of a law
        ("Laut \u00a7 433 Abs. 2 2. Hs. BGB.", "Laut \u00a7 433 Absatz 2 zweiter Halbsatz BGB."),
        ("Laut \u00a7 433 Abs. 2 Hs. 1 BGB.", "Laut \u00a7 433 Absatz 2 Halbsatz 1 BGB."),
        ("Laut \u00a7 812 I 1 Var. 2 BGB.", "Laut \u00a7 812 Absatz 1 Satz 1 Variante 2 BGB."),
        ("Im Sinne des Art. 5 Abs. 1 GG.", "Im Sinne des Artikels 5 Absatz 1 GG."),
        ("Nach Art. 5 GG.", "Nach Artikel 5 GG."),
        # patients
        ("Eine 54-j. Pat. mit Asthma kam.", "Eine 54-j\u00e4hrige Patientin mit Asthma kam."),
        ("Einem 60-j. Pat. wurde geholfen.", "Einem 60-j\u00e4hrigen Patienten wurde geholfen."),
        ("Es war eine art. Hypertonie.", "Es war eine arterielle Hypertonie."),
        # the year before, a flat, a yield
        ("Im VJ. war es mehr.", "Im Vorjahr war es mehr."),
        ("Das Plus (Vm. 3 %) blieb.", "Das Plus (Vormonat 3 Prozent) blieb."),
        ("Wir bieten 3 ZKB, Balkon.", "Wir bieten 3 Zimmer, K\u00fcche, Bad, Balkon."),
        (
            "Rund 3.000 Einw. (Stand 2020) leben hier.",
            "Rund 3000 Einwohner (Stand 2020) leben hier.",
        ),
        ("Verd\u00fcnnt 1:10^4 in Wasser.", "Verd\u00fcnnt 1 zu 10 hoch 4 in Wasser."),
        # what is counted keeps its year
        (
            "Der Umsatz lag bei 3 Millionen Euro (2022).",
            "Der Umsatz lag bei 3 Millionen Euro (2022).",
        ),
        (
            "Mit 1,2 Mio. Einw. (2022) war sie gro\u00df.",
            "Mit 1 Komma 2 Millionen Einwohner (2022) war sie gro\u00df.",
        ),
        ("In 1.500 Haushalten (2020) war es so.", "In 1500 Haushalten (2020) war es so."),
        ("1.700 Haushalte (2020) kamen.", "1700 Haushalte (2020) kamen."),
        ("Im Jahr 1687 Newton (1687).", "Im Jahr 16 hundert 87 Newton."),
        ("In Tabelle 2 M\u00fcller (2020) steht es.", "In Tabelle 2 M\u00fcller steht es."),
        ("Im Jahr 2019 M\u00fcller (2020) zeigte es.", "Im Jahr 2019 M\u00fcller zeigte es."),
    ],
)
def test_german_texts_are_read(printed: str, spoken: str) -> None:
    assert runs(printed, "de") == (spoken, spoken)


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("It took 2:15 to 3:30 hours.", "It took 2 hours 15 minutes to 3 hours 30 minutes."),
        ('It is 8.5" x 11" in size.', "It is 8.5 inches by 11 inches in size."),
        (
            "A box of 3\u2033 x 4\u2033 x 5\u2033 fell.",
            "A box of 3 inches by 4 inches by 5 inches fell.",
        ),
        (
            "Dilutions of 1:10\u00b3-1:10\u2075 were used.",
            "Dilutions of 1 to 10 to the power of 3 to 1 to 10 to the power of 5 were used.",
        ),
        ("A 6\u2032 overhang was built.", "A 6\u2032 overhang was built."),
        ("See bk. IV there.", "See book 4 there."),
        ("In this vol. is a map.", "In this volume is a map."),
        ("The Montreal Protocol (1987) holds.", "The Montreal Protocol (1987) holds."),
        ("It had 3 million Muslims (2010) then.", "It had 3 million Muslims (2010) then."),
        ("Table 2 Smith (2020) shows it.", "Table 2 Smith shows it."),
        ("In 2019 Smith (2020) showed it.", "In 2019 Smith showed it."),
    ],
)
def test_english_texts_are_read(printed: str, spoken: str) -> None:
    assert runs(printed, "en") == (spoken, spoken)


@pytest.mark.parametrize(
    ("before", "language", "counted"),
    [
        ("about 300 Germans", "en", True),
        ("3 Smith", "en", False),  # a list's own number
        ("It ends here. 3 Smith", "en", False),
        ("nach 1.900 Haushalten", "de", False),  # a second run sees "1900"
        ("rund 1.900 Haushalte", "de", True),
        ("mehrere Ans\u00e4tze", "de", True),
        ("wie M\u00fcller", "de", False),
    ],
)
def test_a_counted_noun_is_no_author(before: str, language: str, counted: bool) -> None:
    assert names_no_author(before, language) is counted


@pytest.mark.parametrize(
    "piece", ["2:15 bis 3:30 Std. ", "2:15\u20133:30 h ", "1:10\u2076\u2013", "2:15 bis "]
)
def test_many_ranges_take_linear_time(piece: str) -> None:
    def read(text: str) -> None:
        for language in ("en", "de"):
            list(running_times(text, language))
            list(scales_of_ten(text, language))

    assert_linear(read, lambda size: piece * (size // len(piece)), 5_000)


@pytest.mark.parametrize("piece", ["\u00a7 1 S. 1 1. Alt. ", "\u00a7 1 ", "\u00a7", "1. Alt. "])
def test_many_parts_of_a_law_take_linear_time(piece: str) -> None:
    def written(size: int) -> str:
        return piece * (size // len(piece))

    assert_linear(lambda text: list(parts_of_a_sentence(text)), written, 10_000)
