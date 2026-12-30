# ruff: noqa: RUF001, RUF003
# (minus signs, dashes and Greek letters are what these texts are about)
"""German numbers, dates and statistics (#130): the numbers and statistics steps' German rules."""

import gc
import re
import time
from collections.abc import Callable, Iterator

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from linear_time import assert_linear
from notation_texts import german_notation_documents

from sci2audio.core import BlockKind, Document, apply_edits
from sci2audio.testing import check_text_step, make_document, rebuilt_from_script
from sci2audio.textprep import (
    AbbreviationStep,
    NumbersStep,
    StatisticsStep,
    StepContext,
    UnitStep,
    run_steps,
    spoken_text,
)
from sci2audio.textprep.abbreviations import _Removals
from sci2audio.textprep.numbers_de import (
    _abbreviated_nouns,
    _file_numbers,
    _in_round_bracket,
    _sign_words,
    _window_ahead,
    _window_back,
    ordinal,
    year_words,
)
from sci2audio.textprep.readings import words_of
from sci2audio.textprep.statistics_de import say_decimal

DE = StepContext("de")
NUMBERS = NumbersStep()
STATISTICS = StatisticsStep()


def read(step: NumbersStep | StatisticsStep, text: str) -> str:
    document = make_document([(BlockKind.PARAGRAPH, text)], "de")
    return spoken_text(apply_edits(document, step.find(document, DE)))


def read_all(text: str) -> str:
    """The whole chain of built-in steps, as a German job runs it."""
    document = make_document([(BlockKind.PARAGRAPH, text)], "de")
    return spoken_text(run_steps(document, DE, strict=True).script())


# ---- number words ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("n", "word"),
    [
        (1, "erste"), (2, "zweite"), (3, "dritte"), (7, "siebte"), (8, "achte"),
        (11, "elfte"), (16, "sechzehnte"), (19, "neunzehnte"), (20, "zwanzigste"),
        (21, "einundzwanzigste"), (31, "einunddreißigste"), (100, "hundertste"),
        (101, "hunderterste"), (103, "hundertdritte"), (120, "hundertzwanzigste"),
        (200, "zweihundertste"), (1000, "tausendste"), (2019, "zweitausendneunzehnte"),
        (999_999, "neunhundertneunundneunzigtausendneunhundertneunundneunzigste"),
    ],
)  # fmt: skip
def test_ordinal_words(n: int, word: str) -> None:
    assert ordinal(n, "e") == word


@pytest.mark.parametrize("n", [0, -1, 1_000_000])
def test_no_ordinal_outside_its_range(n: int) -> None:
    with pytest.raises(ValueError, match="no German ordinal"):
        ordinal(n, "e")


@pytest.mark.parametrize(
    ("year", "words"),
    [(1998, "19 hundert 98"), (1900, "19 hundert"), (1100, "11 hundert"), (1099, "1099"),
     (2019, "2019"), (1905, "19 hundert 5")],
)  # fmt: skip
def test_year_words(year: int, words: str) -> None:
    assert year_words(year) == words


@pytest.mark.parametrize(
    ("number", "words"),
    [("2,45", "2 Komma 4 5"), ("2.45", "2 Komma 4 5"), (".05", "0 Komma 0 5"),
     ("−.32", "−0 Komma 3 2"), ("34", "34"), ("2,50", "2 Komma 5 0")],
)  # fmt: skip
def test_say_decimal(number: str, words: str) -> None:
    assert say_decimal(number) == words


# ---- the numbers step --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # N-de-1 decimals
        ("2,5 und 2,45 und 0,05", "2 Komma 5 und 2 Komma 4 5 und 0 Komma 0 5"),
        ("2,50", "2 Komma 5 0"),  # trailing zeros kept
        ("1.234,5", "1234 Komma 5"),
        ("r = .45, p < .05", "r = 0 Komma 4 5, p < 0 Komma 0 5"),
        ("M = 2.345 und r = −.32", "M = 2 Komma 3 4 5 und r = −0 Komma 3 2"),
        (
            "Abschnitt 2.5, Abb. 3.1 und Version 2.1.3",
            "Abschnitt 2 Punkt 5, Abb. 3 Punkt 1 und Version 2 Punkt 1 Punkt 3",
        ),
        ("Abschnitte 2.1 und 2.2", "Abschnitte 2 Punkt 1 und 2 Punkt 2"),
        # N-de-2 thousands
        ("1.234 Teilnehmer und 12.345.678", "1234 Teilnehmer und 12345678"),
        ("N = 1.234", "N = 1234"),
        # N-de-3 years
        ("im Jahr 1998", "im Jahr 19 hundert 98"),
        ("seit 1998 gibt es", "seit 19 hundert 98 gibt es"),
        ("im März 1998 Daten", "im März 19 hundert 98 Daten"),
        ("zwischen 1990 und 1995", "zwischen 19 hundert 90 und 19 hundert 95"),
        ("die 1990er-Jahre", "die 19 hundert 90er-Jahre"),
        ("Ende 1900", "Ende 19 hundert"),
        ("bis 1998 und S. 1–1234", "bis 19 hundert 98 und S. 1 bis 1234"),
        # N-de-4 ranges
        ("3–5, 3 – 5, 3-5", "3 bis 5, 3 bis 5, 3 bis 5"),
        ("2010–2015 und 1,2–3,4", "2010 bis 2015 und 1 Komma 2 bis 3 Komma 4"),
        # N-de-5, N-de-6 ordinals and dates
        ("am 3. Mai 2019", "am dritten Mai 2019"),
        ("der 3. Platz", "der dritte Platz"),
        ("in der 3. Auflage", "in der dritten Auflage"),
        ("die 2. Welle", "die zweite Welle"),
        ("im 20. Jahrhundert", "im zwanzigsten Jahrhundert"),
        (
            "1. Auflage, 20. Jahrhundert, 2. Weltkrieg",
            "erste Auflage, zwanzigstes Jahrhundert, zweiter Weltkrieg",
        ),
        ("3. Mai", "dritter Mai"),
        ("vom 3. bis 5. Mai", "vom dritten bis fünften Mai"),
        ("12.03.2019 und am 1.3.2020", "zwölfter März 2019 und am ersten März 2020"),
        ("2019-03-12 und am 2019-03-12", "zwölfter März 2019 und am zwölften März 2019"),
        ("am 12.03.1998", "am zwölften März 19 hundert 98"),
        ("am 3.4. kam", "am dritten April kam"),
        # N-de-7 fractions
        ("1/2, 1/4, 3/4, 2/3, 17/20", "ein halb, ein Viertel, 3 Viertel, 2 Drittel, 17 von 20"),
        # N-de-8 ratios and times
        ("3:1", "3 zu 1"),
        ("8:64–77", "8 zu 64 bis 77"),  # read as a ratio, unlike English
        ("13:30 Uhr, um 13:30, 9.05 Uhr, 15:00 Uhr", "13 Uhr 30, um 13 Uhr 30, 9 Uhr 5, 15 Uhr"),
        # N-de-9 powers
        ("10⁶ und 10⁻⁴ und 10^6", "10 hoch 6 und 10 hoch minus 4 und 10 hoch 6"),
        ("3 × 10−4", "3 × 10 hoch minus 4"),
        ("x² und y³", "x Quadrat und y hoch 3"),
        ("x^2 und 5 m^2", "x Quadrat und 5 m^2"),  # after a number: the units step's
        # N-de-10 Roman numerals
        ("Kapitel IV", "Kapitel 4"),
        ("Kapitel IV.", "Kapitel 4."),  # a part's one numeral before a full stop too (#976)
        ("Ludwig XIV.", "Ludwig der Vierzehnte."),  # a ruler's, in words (#2713)
        ("Phase II und III, Typ I–III", "Phase 2 und 3, Typ 1 bis 3"),
        # every dash joins a rising range alike; a lone letter after a dash that falls, that
        # is glued to a word or that a spaced dash and a copula set off is a word (#1231)
        ("Kapitel I — V folgen", "Kapitel 1 bis 5 folgen"),
        ("Kapitel I-X und XII", "Kapitel 1 bis 10 und 12"),
        ("In Kapitel I–V ist es", "In Kapitel 1 bis 5 ist es"),
        ("Siehe Kapitel II – X ist klein", "Siehe Kapitel 2 – X ist klein"),
        ("Kapitel II – X-Achse", "Kapitel 2 – X-Achse"),
        ("Kapitel II–X-Achse", "Kapitel 2 bis 10-Achse"),  # an unspaced Bis-Strich, as on main
        ("Siehe 'Kapitel I – V' dazu", "Siehe 'Kapitel 1 bis 5' dazu"),  # a quote is no possessive
        ("Kapitel I―V und I‒V", "Kapitel 1 bis 5 und 1 bis 5"),  # every dash of #1239's list
        ("Kapitel II–I folgen", "Kapitel 2–I folgen"),
        ("Kapitel IV — V ist kurz", "Kapitel 4 — V ist kurz"),
        ("Teile X — V sind kurz", "Teile 10 — V sind kurz"),
        ("Phasen I und X", "Phasen 1 und 10"),  # no dash before the lone X
        ("Abb. II", "Abb. 2"),
    ],
)  # fmt: skip
def test_german_numbers_read_as_said(printed: str, said: str) -> None:
    assert read(NUMBERS, printed) == said


@pytest.mark.parametrize(
    "printed",
    [
        "2019 und 1066 und 10 000",  # read right by the voice
        "1234 Teilnehmer",  # a count: the voice reads it right
        "um 1500 Teilnehmer",  # a noun follows: a count, not a year
        "nach 1500 Versuchen",
        "2.5 Mio",  # a point between digits in running text is ambiguous
        "Es waren 3. Die Studie",  # no article and no known noun
        "bei 3. Auflage",  # "bei" mostly stands before a number that ends its sentence (#2686)
        "Kapitel III–II und Teile IV — II",  # a falling pair is no range (#1231)
        "Typ IV.",  # a full stop after a keyword that numbers no part: left as printed (#976)
        "Kapitel IV. Teil",  # "4. Teil" would be an ordinal on a second run (#976)
        "31.2.2019",  # no such day
        "3.4.",  # a list or a version without "am" before it
        "1,2,3",  # a list, not a decimal
        "3/2 und 24/7",  # no reading right everywhere
        "R² und 5 m²",  # the statistics and units steps'
    ],
)
def test_what_the_voice_reads_right_or_is_unclear_is_left_alone(printed: str) -> None:
    assert read(NUMBERS, printed) == printed


def test_english_rules_are_not_used_for_german() -> None:
    # "1234" before a lowercase word at a block's start is a German year (#1688), not "1,234"
    said = "12 hundert 34 participants and 2.50"
    assert read(NUMBERS, "1234 participants and 2.50") == said
    assert NUMBERS.handles("de-AT")


def test_each_german_edit_quotes_the_printed_text() -> None:
    document = make_document([(BlockKind.PARAGRAPH, "am 3. Mai lag p bei 2,5")], "de")
    reasons = [edit.reason for edit in NUMBERS.find(document, DE)]
    assert reasons == [
        'ordinal "3." read as "dritten"',
        'decimal "2,5" read as "2 Komma 5"',
    ]


# #606: the shapes the mutation run of the ordinal rule found no test for
@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # the ends of the ordinal range
        ("der 0. Platz", "der 0. Platz"),
        ("der 999999. Platz", f"der {ordinal(999_999, 'e')} Platz"),
        # a guard skips only its own number: a real ordinal after it is still read
        ("der 0. Platz und am 3. Mai", "der 0. Platz und am dritten Mai"),
        ("0 Komma 0 5. Jahr und am 3. Mai", "0 Komma 0 5. Jahr und am dritten Mai"),
        ("am 3.4. 3. Mai und am 3. Mai", "am 3.4. 3. Mai und am dritten Mai"),
        ("10 hoch minus 2. Jahr und am 3. Mai", "10 hoch minus 2. Jahr und am dritten Mai"),
        ("1 Punkt 2 Punkt 3. Tag und am 3. Mai", "1 Punkt 2 Punkt 3. Tag und am dritten Mai"),
        ("Quelle 12. Studie und am 3. Mai", "Quelle 12. Studie und am dritten Mai"),
        ("März 2019. Auflage und am 3. Mai", "März 2019. Auflage und am dritten Mai"),
        ("am 3. 5 und am 3. Mai", "am 3. 5 und am dritten Mai"),  # no word after "3."
        ("Die 12. Dann am 3. Mai", "Die 12. Dann am dritten Mai"),  # a sentence opener
        ("am 32. März und am 3. Mai", "am 32. März und am dritten Mai"),
        # each guard's shape at the very start of a block
        ("Komma 5. Jahr", "Komma 5. Jahr"),
        ("3.4. 3. Mai", "3.4. 3. Mai"),
        ("Uhr 30. Jahr", "Uhr 30. Jahr"),
        ("19 hundert 98. Jahr", "19 hundert 98. Jahr"),
        ("hoch 2. Jahr", "hoch 2. Jahr"),
        ("1 Punkt 3. Tag", "1 Punkt 3. Tag"),
        ("Quelle 12. Studie", "Quelle 12. Studie"),
        # "Jh" names the century only with its full stop; a month's day is at most 31
        ("5. Jh. kam", "fünftes Jh. kam"),
        ("5. Jh kam", "5. Jh kam"),
        ("31. März kam", "einunddreißigster März kam"),
        ("32. März kam", "32. März kam"),
    ],
)
def test_german_ordinal_guards_and_bounds(printed: str, said: str) -> None:
    assert read(NUMBERS, printed) == said


# #1123: the shapes the mutation run of the German numbers rules found no test for. Each
# guard is followed by a number it does not guard, which is still read; every text reads the
# same on a second run of the whole chain
@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # number words: ten and the teens in the thousands
        ("am 10000. Tag", "am zehntausendsten Tag"),
        # decimals
        ("1−2,5", "1−2,5"),
        ("10−412,5 und 1,5", "10−412,5 und 1 Komma 5"),
        ("%.452,5 und 1,5", "%.452,5 und 1 Komma 5"),
        ("Box.452,5 und 1,5", "Box.452,5 und 1 Komma 5"),
        ("1-2,5- und 1,5", "1-2,5- und 1 Komma 5"),
        ("1" + "0" * 23 + "-2,5", "1" + "0" * 23 + "-2 Komma 5"),
        ("1:2,5: und 1,5", "1:2,5: und 1 Komma 5"),
        ("1,0-1 und 1,5", "1,0-1 und 1 Komma 5"),
        ("2,5:1: und 1,5", "2,5:1: und 1 Komma 5"),
        ("Kapitel 1,500 m und 2,5 km", "Kapitel 1,500 m und 2 Komma 5 km"),
        ("2,5µ", "2,5µ"),
        ("2,5  m", "2 Komma 5 m"),
        ("1.234abc und .45", "1.234abc und 0 Komma 4 5"),
        ("1 %.1234 und .45", "1 %.1234 und 0 Komma 4 5"),
        ("Es waren 2.5 und .45", "Es waren 2.5 und 0 Komma 4 5"),
        ("1-\n.45 und = .5", "1- .45 und = 0 Komma 5"),
        ("N = 0.123", "N = 0 Komma 1 2 3"),
        ("N = 1.234 und = .5", "N = 1234 und = 0 Komma 5"),
        # thousands, in round brackets with a space
        # ... and spaced where a second run would read "1234" as a year after a word (#1688)
        ("1.234abc und 1.234", "1.234abc und 1 234"),
        ("%.1.234 und 1.234", "%.1.234 und 1234"),
        ("Box.1.234 und 1.234", "Box.1.234 und 1234"),
        ("M = 2.345 und 1.234", "M = 2 Komma 3 4 5 und 1234"),
        ("(Projekt 12.345 (Müller, 2019))", "(Projekt 12 345 (Müller, 2019))"),
        ("((a) 12.345)", "((a) 12 345)"),
        ("((a)) 12.345)", "((a)) 12345)"),
        ("(12.345 ((a))", "(12345 ((a))"),
        ("12.345) (", "12345) ("),
        ("(im Jahr 2.000)", "(im Jahr 2 000)"),
        # years
        ("im Jahr 1.100", "im Jahr 11 hundert"),
        ("im Jahr 1.999", "im Jahr 19 hundert 99"),
        ("x^2 bis 1.234", "x Quadrat bis 12 hundert 34"),
        ("1 bis 1234", "1 bis 1234"),
        ("die 1990er und im Jahr 1998", "die 19 hundert 90er und im Jahr 19 hundert 98"),
        # ranges
        ("N = 1-3", "N = 1 bis 3"),
        ("3-1 und 1-3", "3-1 und 1 bis 3"),
        ("1234-12.345", "1234 bis 12345"),
        ("12 hundert 34-1234", "12 hundert 34-1234"),
        ("12 hundert 34-1240", "12 hundert 34 bis 1240"),
        ("12 hundert 345-1500", "12 hundert 345 bis 1500"),
        ("x^2–1234 und 1–3", "x Quadrat–1234 und 1 bis 3"),
        (
            "15.12.1983 – 1 BvR 209/83, 1–3",
            "fünfzehnter Dezember 19 hundert 83 – 1 BvR 209/83, 1 bis 3",
        ),
        # a label's points
        ("bis 2.5 und Abbildung 1.2", "bis 2.5 und Abbildung 1 Punkt 2"),
        (
            "Kapitel 2.5 s und Abbildung 1.2-1.4",
            "Kapitel 2.5 s und Abbildung 1 Punkt 2 bis 1 Punkt 4",
        ),
        # ordinals: the ending "v." asks for, a label's noun before a full stop
        ("v. 5. Kapitel", "v. fünften Kapitel"),
        ("vgl. 5. Kapitel.", "vgl. fünftes Kapitel."),
        ("Kap 2. Kapitel", "Kap zweites Kapitel"),
        ("am 3.=x", "am dritten=x"),
        ("1.<x", "1.<x"),
        # dates
        ("2020-02-29", "neunundzwanzigster Februar 2020"),
        ("2019-02-30 und 2019-03-12", "2019-02-30 und zwölfter März 2019"),
        ("2019-03-12 x²", "2019-03-12 x²"),
        ("am 12.03.2000", "am zwölften März 2000"),
        ("am 29.2.", "am neunundzwanzigsten Februar"),
        ("29.2.2019", "29.2.2019"),
        ("am 31.4. und am 12.03.2019", "am 31.4. und am zwölften März 2019"),
        ("in 3.4.2019-5.4.2019", "in 3.4.2019 bis fünften April 2019"),
        ("in 3.4.2019 - 5.4.2019", "in 3.4.2019 - fünfter April 2019"),
        ("seit 3.4.2019-5.4.2019", "seit drittem April 2019 bis fünften April 2019"),
        ("seit 3.4.2019 - 5.4.2019", "seit drittem April 2019 bis fünften April 2019"),
        ("3.-12.03.2019", "3.-12.03.2019"),
        ("3–5.4. und am 3.4.", "3 bis 5.4. und am dritten April"),
        ("1.–3.4.2020 und 12.03.2015", "1.–3.4.2020 und zwölfter März 2015"),
        ("vom 3. – 5.4.2019 und am 3.5.2017", "vom 3. – 5.4.2019 und am dritten Mai 2017"),
        ("3.4.2019-5.4. 1/12 und am 3.4.", "3.4.2019-5.4. 1 von 12 und am dritten April"),
        ("am 3.4. 1/12 Tag und am 5.4.", "am dritten April ein Zwölftel Tag und am fünften April"),
        ("am 3.4. 1/12 der Tage und am 5.4.", "am 3.4. 1 von 12 der Tage und am fünften April"),
        ("%.3/4 und am 3.4. 1/2 Tag", "%.3/4 und am dritten April ein halber Tag"),
        ("12.03.2019 1 und 2", "zwölfter März 2019 1 und 2"),
        ("am 3.4. 1 und 2 und 12.03.2019", "am 3.4. 1 und 2 und zwölfter März 2019"),
        # ... before an arrow the statistics step reads after the month: read with it (#1383)
        ("am 3.4. ⇒ M und am 5.4.", "am dritten April daraus folgt M und am fünften April"),
        ("am 3.4. ⇒ x = 1", "am dritten April daraus folgt x = 1"),
        ("am 3.11. ⇒ M", "am dritten November daraus folgt M"),
        ("am 3.4. =⇒ M", "am dritten April daraus folgt M"),
        ("am 3.4. ⇒ bezeichnet", "am dritten April ⇒ bezeichnet"),
        (
            "Kapitel I. Vom 3.4.2019-5.4. an.",
            "Kapitel 1. Vom dritten April 2019 bis fünften April an.",
        ),
        # fractions
        ("0/5", "0 von 5"),
        ("5/5", "5 von 5"),
        ("17/20 g und 1/2", "17/20 g und ein halb"),
        ("2/3 m s⁻² und 1/2", "2/3 m s⁻² und ein halb"),
        ("Az. 3/4", "Az. 3/4"),
        # times and ratios: a clock time needs "Uhr" or a word such as "um" before it
        ("1 bis 11:12", "1 bis 11 zu 12"),
        ("1 und 11:12", "1 und 11 zu 12"),
        ("dem und 13:30", "dem und 13 Uhr 30"),
        ("10.45 und um 13:30 Uhr", "10.45 und um 13 Uhr 30"),
        ("um 13:30 N und um 14:00 Uhr", "um 13:30 N und um 14 Uhr"),
        ("um 13:30-1500 und um 14:00 Uhr", "um 13:30-1500 und um 14 Uhr"),
        ("%.1:2 und 3:1", "%.1:2 und 3 zu 1"),
        ("3:1 N und 2:1", "3:1 N und 2 zu 1"),
        # powers
        ("e^(−5)", "e hoch minus 5"),
        ("1-310^2", "1 bis 310^2"),
        ("1−10⁶", "1−10⁶"),
        ("3 × 10−4⁻⁴", "3 × 10−4⁻⁴"),
        ("2/3-x^2", "2/3-x Quadrat"),
        ("10^2m und x^2", "10^2m und x Quadrat"),
        ("5 m^2 und 2^10", "5 m^2 und 2 hoch 10"),
        ("R² und x²", "R² und x Quadrat"),
        ("pro m³ und x⁻¹", "pro m³ und x hoch minus 1"),
        ("13:30 R^2", "13 zu 30 R Quadrat"),
        ("13:30" + " " * 12 + "m^2", "13 zu 30 m Quadrat"),
        ("13:30" + " " * 12 + "m²", "13 zu 30 m Quadrat"),
        ("um 13:30 m^2 und x^2", "um 13:30 m^2 und x Quadrat"),
        ("um 13:30 m² und x²", "um 13:30 m² und x Quadrat"),
        # Roman numerals
        ("Phase I/II", "Phase 1 und 2"),
        ("x Abb. II", "x Abb. 2"),
        ("Typ IIX und Kapitel IV", "Typ IIX und Kapitel 4"),
        ("Kapitel I-3 und Kapitel IV", "Kapitel I-3 und Kapitel 4"),
        ("Kapitel III — II und Kapitel IV", "Kapitel III — II und Kapitel 4"),
        ("Kapitel IV.==1 und Kapitel V", "Kapitel IV.==1 und Kapitel 5"),
        ("Kapitel I. Teil und Kapitel II", "Kapitel I. Teil und Kapitel 2"),
        ("bis IV und Kapitel I – V", "bis IV und Kapitel 1 bis 5"),
        ("Kapitel V – V", "Kapitel 5 – V"),
        ("Kapitel II–II", "Kapitel II–II"),
        ("Kapitel I– X = 3", "Kapitel 1 bis 10 = 3"),
        # a "~" after a number read in words
        ("1/2 ~ x und 3/4 ~ 2", "ein halb ~ x und 3 Viertel etwa 2"),
        ("am 3. ~5 und 1/2 ~ 2", "am dritten ~5 und ein halb etwa 2"),
        # court file numbers: more than one kept span
        ("Az. 3-10 und Az. 4-11 und 1,5", "Az. 3-10 und Az. 4-11 und 1 Komma 5"),
    ],
)
def test_german_number_rules_guards_and_bounds(printed: str, said: str) -> None:
    assert read(NUMBERS, printed) == said


def test_the_abbreviated_nouns_an_ordinal_reads_before() -> None:
    # built once when the module loads, so a test of a reading cannot reach the function
    assert _abbreviated_nouns() == {
        "Aufl": "Auflage",
        "Ausg": "Ausgabe",
        "Hj": "Halbjahr",
        "Jh": "Jahrhundert",
        "Jhd": "Jahrhundert",
        "Jhdt": "Jahrhundert",
        "Kap": "Kapitel",
        "Abschn": "Abschnitt",
        "Bd": "Band",
    }


@pytest.mark.parametrize(
    ("text", "at", "size", "start"),
    [
        ("abcdef", 6, 3, 3),
        ("abcdef", 6, 6, 0),
        ("abcdef", 6, 9, 0),
        ("abcdef", 4, 2, 2),
        ("abcdef", 6, 0, 6),
        ("a    b", 6, 2, 1),
        ("a    b", 6, 3, 0),
        ("a \n\t b", 6, 2, 1),
        ("ab   ", 5, 1, 2),
        ("     ", 5, 1, 0),
    ],
)
def test_a_window_back_counts_a_run_of_white_space_as_one_character(
    text: str, at: int, size: int, start: int
) -> None:
    # as a second run sees the text, which has one space where the first had a run (#1337)
    assert _window_back(text, at, size) == start


@pytest.mark.parametrize(
    ("text", "at", "size", "end"),
    [
        ("abcdef", 0, 3, 3),
        ("abcdef", 0, 6, 6),
        ("abcdef", 0, 9, 6),
        ("abcdef", 2, 2, 4),
        ("abcdef", 0, 0, 0),
        ("a    b", 0, 2, 5),
        ("a    b", 0, 3, 6),
        ("a \n\t b", 0, 2, 5),
        ("   ab", 0, 1, 3),
        ("     ", 0, 1, 5),
    ],
)
def test_a_window_ahead_counts_a_run_of_white_space_as_one_character(
    text: str, at: int, size: int, end: int
) -> None:
    assert _window_ahead(text, at, size) == end


@pytest.mark.parametrize(
    ("text", "inside"),
    [
        # 199 characters between the bracket and the number, a run of white space counted as
        # one, are inside the window; 200 are not (#1337)
        ("(" + "a" * 199 + " 12.345)", False),
        ("(" + "a" * 198 + " 12.345)", True),
        ("(" + "a" * 198 + " " * 300 + "12.345)", True),
        ("(" + " " * 300 + "a" * 197 + " 12.345)", True),
        ("(" + " " * 300 + "a" * 198 + " 12.345)", False),
        ("(12.345" + "a" * 193 + ")", True),
        ("(12.345" + "a" * 194 + ")", False),
        ("(12.345" + " " * 300 + "a" * 192 + ")", True),
        ("(12.345" + " " * 300 + "a" * 193 + ")", False),
    ],
)
def test_a_round_bracket_is_looked_for_200_characters_each_way(text: str, inside: bool) -> None:
    assert _in_round_bracket(text, text.index("12.345")) is inside


# ---- the statistics step -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("p < .05 und x > 3", "p kleiner als .05 und x größer als 3"),
        (
            "x ≤ 3, y ≥ 4, z ≠ 5, a = 1",
            "x kleiner oder gleich 3, y größer oder gleich 4, z ungleich 5, a gleich 1",
        ),
        ("12 ± 3", "12 plus minus 3"),
        ("t(34) = 2", "t mit 34 Freiheitsgraden gleich 2"),
        ("t(34,5) = 2", "t mit 34 Komma 5 Freiheitsgraden gleich 2"),
        ("F(2, 57) = 3", "F mit 2 und 57 Freiheitsgraden gleich 3"),
        ("F(1; 57) = 3", "F mit 1 und 57 Freiheitsgraden gleich 3"),
        ("χ²(1) = 5", "Chi-Quadrat mit 1 Freiheitsgrad gleich 5"),
        ("χ²(2, N = 1.234) = 5", "Chi-Quadrat mit 2 Freiheitsgraden, N gleich 1234 gleich 5"),
        ("R² = .31 und ηp² = .12", "R Quadrat gleich .31 und partielles Eta-Quadrat gleich .12"),
        ("ω² = 1, R2 = 1", "Omega-Quadrat gleich 1, R Quadrat gleich 1"),
        ("95 %-KI [1,2; 3,4]", "95 % Konfidenzintervall 1 Komma 2 bis 3 Komma 4"),
        ("95 % KI [1, 3]", "95 % Konfidenzintervall 1 bis 3"),
        ("KI = [−0,3; 0,1]", "Konfidenzintervall gleich −0 Komma 3 bis 0 Komma 1"),
        ("KIs [1; 2] und [3; 4]", "Konfidenzintervalle 1 bis 2 und 3 bis 4"),
        ("95 % CI [1.2, 3.4]", "95 % Konfidenzintervall 1 Komma 2 bis 3 Komma 4"),
        ("OR = 2,5", "Odds Ratio gleich 2,5"),
    ],
)  # fmt: skip
def test_german_statistics_read_as_said(printed: str, said: str) -> None:
    assert read(STATISTICS, printed) == said


@pytest.mark.parametrize("printed", ["KI ist wichtig", "Der R2 war", "OR und", "[1,3] KI"])
def test_german_statistics_left_alone(printed: str) -> None:
    assert read(STATISTICS, printed) == printed


def test_english_statistics_are_unchanged() -> None:
    document = make_document([(BlockKind.PARAGRAPH, "t(34) = 2, p < .05")])
    english = spoken_text(apply_edits(document, STATISTICS.find(document, StepContext("en"))))
    assert english == "t of 34 equals 2, p less than .05"


# ---- the whole chain ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        (
            "Der Effekt war signifikant, t(34) = 2,45, p < .05, d = 0,42.",
            "Der Effekt war signifikant, t mit 34 Freiheitsgraden gleich 2 Komma 4 5, "
            "p kleiner als 0 Komma 0 5, d gleich 0 Komma 4 2.",
        ),
        (
            "95 %-KI [1,2; 3,4] und OR = 2,5",
            "95 Prozent Konfidenzintervall 1 Komma 2 bis 3 Komma 4 und Odds Ratio gleich 2 Komma 5",
        ),
        (
            "Die Proben wogen 2,5 kg; 1 kg reichte; 10⁻⁴ mol",
            "Die Proben wogen 2 Komma 5 Kilogramm; ein Kilogramm reichte; 10 hoch minus 4 Mol",
        ),
        (
            "Siehe Abb. 3.1 und Kap. IV, im 19. Jh. und S. 12",
            "Siehe Abbildung 3 Punkt 1 und Kapitel 4, im neunzehnten Jahrhundert und Seite 12",
        ),
        (
            "Wir befragten 1.234 Personen von 13:30 Uhr bis 15:00 Uhr; 3/4 stimmten zu (3:1).",
            "Wir befragten 1234 Personen von 13 Uhr 30 bis 15 Uhr; 3 Viertel stimmten zu (3 zu 1).",
        ),
    ],
)
def test_a_german_job_reads_numbers_and_statistics(printed: str, said: str) -> None:
    assert read_all(printed) == said
    assert read_all(said) == said  # a second run changes nothing


# texts the second-run properties found: each reading is one a second run leaves as it is
@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # left as printed: the reading would give another rule or step something new to read
        ("um 13:30⁻⁴", "um 13:30⁻⁴"),
        ("um 13:30 N", "um 13:30 N"),
        ("um 13:30 Uhr N", "um 13:30 Uhr N"),
        ("1:2,5:", "1:2,5:"),
        ("1,0-1", "1,0-1"),  # "1 Komma 0-1" would be a range
        ("x.2,5", "x.2,5"),
        ("x⁴–1", "x⁴–1"),  # "x hoch 4–1" would be a range
        ("r = 1.234-1998", "r gleich 1.234-1998"),
        ("1x⁶", "1x hoch 6"),  # no "1 mal ⁶", and since #3060 a power
        ("1:1-3", "1:1-3"),
        ("am 12.03.2019:1", "am 12.03.2019:1"),
        ("Abschnitt 2.5 und 2.612-1", "Abschnitt 2.5 und 2.612-1"),
        ("Kapitel I%", "Kapitel I%"),
        ("1/5 m⁶", "1/5 m⁶"),
        ("10^21:1", "10^21:1"),
        ("1:15 m²", "1:15 m²"),
        ("KI [1; 2]–3", "Konfidenzintervall [1; 2]–3"),
        ("R² = .05,2019-03-12", "R Quadrat gleich .05,2019-03-12"),
        # read, as a second run would read it
        ("t(1)=1x", "t mit 1 Freiheitsgrad gleich 1x"),  # "gleich 1x" as "=1x": a variable
        ("Abb.2,5–3", "Abbildung 2 Komma 5 bis 3"),
        ("Abb.1.234", "Abbildung 1 Punkt 234"),
        ("Abb.1:1", "Abbildung 1 zu 1"),
        ("Abb. .45", "Abbildung 0 Komma 4 5"),
        ("Jh.CI [1; 2]", "Jh.Konfidenzintervall 1 bis 2"),
        ("Jh.=1", "Jahrhundert gleich 1"),
        ("1 %KI", "1 %Konfidenzintervall"),
        ("1<CI(", "1<Konfidenzintervall ("),
        ("10⁶–10⁷", "10 hoch 6 bis 10 hoch 7"),
        ("am 12.03.2019x", "am zwölften März 2019 mal"),
        ("im Jahr 1998x", "im Jahr 19 hundert 98 mal"),
        ("im 1234–1.234", "im 12 hundert 34 bis 1234"),
        ("seit 1.998 %", "seit 1998 Prozent"),
        ("am 3.4.=1", "am dritten April gleich 1"),
        ("1x1:1", "1 mal 1 zu 1"),
        ("1:1x", "1 zu 1 mal"),
        ("x^2 x^2", "x Quadrat x Quadrat"),
        ("R² = .05. Jahr", "R Quadrat gleich 0 Komma 0 5. Jahr"),  # no "fünftes Jahr"
        ("1 η² x⁶", "1 Eta-Quadrat x hoch 6"),
        ("am 3. Jh. x⁶", "am dritten Jahrhundert x hoch 6"),
        ("am 3.4. R⁶", "am dritten April R hoch 6"),
        ("R² = .05 bis 12.03.2019", "R Quadrat gleich 0 Komma 0 5 bis zwölften März 2019"),
        ("10^25 m^2", "10 hoch 25 Quadratmeter"),
        ("5 m^2.45:1", "5 Quadratmeter.45 zu 1"),
        ("1/1 R² = .05", "1 von 1 R Quadrat gleich 0 Komma 0 5"),
        ("5 m⁻⁴² x⁶", "5 m⁻⁴² x hoch 6"),
        ("2,5Å", "2 Komma 5 Ångström"),
        ("1.234Å", "1234 Ångström"),
        ("×.2,5", "mal.2 Komma 5"),
        # #242: nightly seeds 303 and 505
        ("seit 1998x mehr", "seit 1998 mal mehr"),
        ("bis 1998x mehr", "bis 1998 mal mehr"),
        ("95 %-KI [1; 1],1–1", "95 Prozent Konfidenzintervall [1; 1],1 bis 1"),
        ("1–11–1 N 1/12", "1 bis 11–1 N 1/12"),
        (
            "Kapitel I %CI",
            "Kapitel I %CI",
        ),  # seeds 1717 and 303: no "Newton"
        (
            "Das KI [1,2; 3,4],1–2 war breit.",
            "Das Konfidenzintervall [1 Komma 2; 3 Komma 4],1 bis 2 war breit.",
        ),
        # #253: nightly seeds 66, 222 and 11 on main
        ("10⁶ x1", "10 hoch 6 mal 1"),
        ("im 1234-1234", "im 12 hundert 34-1234"),
        ("1–11.3.2020", "1 bis elften März 2020"),
        ("vom 1.3.2020–11.3.2020", "vom ersten März 2020 bis elften März 2020"),
        # #263 (F1, F2): no "bis" for the dash, no date after it, as on main;
        # an em dash between full dates is a range like the en dash
        ("vom 1.–3.4.2020", "vom 1.–3.4.2020"),
        # ... a range from a date without its year is read with "bis" (#318, D-577; read
        # "vom ersten März–11.3.2020" before)
        ("vom 1.3.–11.3.2020", "vom ersten März bis elften März 2020"),
        ("1.3.2020\u201411.3.2020", "erster März 2020 bis elften März 2020"),
        ("110⁶–1234", "110⁶ bis 1234"),
        ("1 × 10-2 x1–1", "1 mal 10-2 x1 bis 1"),
        ("im 1500—1234", "im 15 hundert bis 12 hundert 34"),
        ("um 24:00 n²", "um 24 Uhr n Quadrat"),
        ("um 13:30 m² Fläche", "um 13:30 m² Fläche"),
        ("Abschnitt 1.234-2011", "Abschnitt 1.234-2011"),
        # an ordinal before the abbreviation of its noun, which the abbreviations step reads
        ("Daten zeigt 12. Kap. (S. 3).", "Daten zeigt zwölftes Kapitel (Seite 3)."),
        ("12. Kap. 3", "zwölftes Kapitel 3"),
        ("Siehe 12. Kap. dazu.", "Siehe zwölftes Kap. dazu."),
        ("die 12. Aufl. erschien", "die zwölfte Auflage erschien"),
        ("5x× 3", "5x mal 3"),
        # #256: an abbreviation before a link the links step removes
        ("Siehe Kap. https://x.org/a (ebd., S. 3).", "Siehe Kapitel."),
        # an opener the links step removes with the link, and a long gap (#263)
        ("Siehe Kap. <https://x.org/a> 3 dazu.", "Siehe Kapitel 3 dazu."),
        ("Siehe Kap. (siehe https://x.org/a) 3 dazu.", "Siehe Kapitel 3 dazu."),
        ("Siehe Kap.          https://x.org/a 3 dazu.", "Siehe Kapitel 3 dazu."),
        ("Kap. www.x.org 3 zeigt", "Kapitel 3 zeigt"),
        ("10^{-3}.1.234", "10^{-3}.1.234"),  # nightly seed 11 after the fixes above
        ("1–1im 1500-1998", "1 bis 1im 15 hundert bis 19 hundert 98"),  # seed 222 after them
        ("im 1234-1998", "im 12 hundert 34 bis 19 hundert 98"),
        ("im 1500-1998 m", "im 1500 bis 1998 Meter"),
        ("1-2,5-", "1-2,5-"),  # seed 6005
        ("1-2,5 m", "1 bis 2 Komma 5 Meter"),
        ("um 13:30. Jahr", "um 13 Uhr 30. Jahr"),  # seed 6003
        ("um 13 Uhr 30. Mai", "um 13 Uhr 30. Mai"),
        ("10^2x1", "10 hoch 2 mal 1"),  # seed 7001
        ("am 12.03.2019 x .45", "am zwölften März 2019 mal 0 Komma 4 5"),  # seed 8007
        ("Ft\u00adt(1998)=1", "Ftt gleich 1"),  # seed 6007: a soft hyphen in a name
        # #269 (seed 13001): a sign unit glued before a letter is still a unit
        ("R²=.05%12.03.2019", "R Quadrat gleich .05%zwölfter März 2019"),
        ("Es sind 0,05%12.03.2019", "Es sind 0,05%zwölfter März 2019"),
        ("r = .05%3. Platz", "r gleich .05%dritter Platz"),
        ("Es sind 0,05%a.", "Es sind 0,05%a."),
        ("Eine 2,5%ige Lösung.", "Eine 2 Komma 5-prozentige Lösung."),  # an adjective of it
        ("Ein 2,5‰iger Anteil.", "Ein 2 Komma 5‰iger Anteil."),
        # #273: coordinates, glued or spaced, with their direction since #2728 ...
        ("Bei 52,5°N und 13,4°O.", "Bei 52 Komma 5 Grad Nord und 13 Komma 4 Grad Ost."),
        ("Bei 52,5 °N gemessen.", "Bei 52 Komma 5 Grad Nord gemessen."),
        ("Bei 52,5°NNE.", "Bei 52 Komma 5°NNE."),
        # ... and a dotted unit keeps the rule of a word (F2), as on main
        ("Es dauerte 1,5 Min.Pause.", "Es dauerte 1 Komma 5 Min.Pause."),
        ("Es waren 2,5 Mio.Einwohner.", "Es waren 2,5 Mio.Einwohner."),
        # #536: the rest of a year read in hundreds is no ordinal before a noun, on either run
        ("im Jahr 1998. Jahr", "im Jahr 19 hundert 98. Jahr"),
        ("seit 1850. Jahr", "seit 18 hundert 50. Jahr"),
        ("im Jahr 1998. Auflage", "im Jahr 19 hundert 98. Auflage"),
        ("im Jahr 1900. Jahr", "im Jahr 19 hundert. Jahr"),
        # ... and real ordinals keep their reading
        ("das 98. Jahr", "das achtundneunzigste Jahr"),
        ("am 3. Mai", "am dritten Mai"),
        ("das 1998. Jahr", "das tausendneunhundertachtundneunzigste Jahr"),
        ("Im Jahr 1998. Mai", "Im Jahr 19 hundert 98. Mai"),
        # #557: a date after a clock time's "Uhr" reads as the date alone does ("dritter Mai")
        ("um 13:30 Uhr 3. Mai", "um 13 Uhr 30 dritter Mai"),
        ("um 13.30 Uhr 3. Mai", "um 13 Uhr 30 dritter Mai"),
        ("Termin 13:30 Uhr 3. Mai", "Termin 13 Uhr 30 dritter Mai"),
        ("13:30 Uhr, 3. Mai", "13 Uhr 30, dritter Mai"),
        ("3. Mai", "dritter Mai"),
        ("um 13:30 Uhr 3. Kapitel", "um 13 Uhr 30 drittes Kapitel"),
        ("um 13:30 Uhr 30. Jahr", "um 13 Uhr 30 dreißigstes Jahr"),
        # ... while the minutes after "Uhr" stay no ordinal (#253), nor a day after "13 Uhr"
        ("13 Uhr 30. Jahr", "13 Uhr 30. Jahr"),
        ("um 13 Uhr 3. Mai", "um 13 Uhr 3. Mai"),
        # #527: an arrow printed as two glyphs is one arrow; a raised "−1" stays as printed
        ("S −→ ε und X−→α", "S → ε und X→α"),
        ("β ←− 0 und a ←−→ b", "β ← 0 und a ↔ b"),
        ("P′ ←− (I − P)−1", "P Strich ← (I − P)−1"),
        # #593: a long arrow with more than one minus sign is one arrow too
        ("X −−→ α und Y ←−− β", "X → α und Y ← β"),
        ("X ←−−→ Y", "X ↔ Y"),
        ("−−→AB", "→AB"),
        ("Dann gilt a ←−−1", "Dann gilt a ←1"),
        # ... F2: the other rules read what follows the arrow on run 1 as on run 2
        ("x ←−1:1", "x ←1 zu 1"),
        ("x ←−1/2", "x ←ein halb"),
        ("x ←−3-5", "x ←3 bis 5"),
        ("x ←−→ [2]", "x ↔ [2]"),  # the citations step keeps the bracket after "↔" too
        # ... right arrows and several in one block, each masked at its own place
        ("x −→1:1 und y −−→3/4 und z −→3-5", "x →1 zu 1 und y →3 Viertel und z →3 bis 5"),
        # ... and a guard skips only its own ordinal, never the later ones
        ("13 Uhr 30. Jahr und am 3. Mai", "13 Uhr 30. Jahr und am dritten Mai"),
        (
            "im Jahr 19 hundert 98. Jahr und am 3. Mai",
            "im Jahr 19 hundert 98. Jahr und am dritten Mai",
        ),
        # ... F3: any space around a clock time's "Uhr" (#557)
        ("um 13:30  Uhr 3. Mai", "um 13 Uhr 30 dritter Mai"),
        ("um 13:30\tUhr 3. Mai", "um 13 Uhr 30 dritter Mai"),
        ("um 13:30\nUhr 3. Mai", "um 13 Uhr 30 dritter Mai"),
        # ... F4: only a year read in hundreds ("1[1-9] hundert", alone) ends an ordinal
        ("von 211 hundert 5. Jahr", "von 211 hundert fünftes Jahr"),
        ("von 5 hundert 3. Kapitel", "von 5 hundert drittes Kapitel"),
        # #1339: the "x." of "Max." is never "mal", as the abbreviations step reads "Maximal",
        # so a number glued after it reads as after "Max. "; after "Box." it stays (#1123)
        ("Max.452,5 und Box.452,5", "Maximal 452 Komma 5 und Box.452,5"),
        ("max.0,5 und max. 1.234", "maximal 0 Komma 5 und maximal 1 234"),
        ("Max.1.234 und Box.1.234", "Maximal 1234 und Box.1.234"),
        ("Max.1.234,5", "Maximal 1234 Komma 5"),
        ("Max.1.234-1.500", "Maximal 1234 bis 1500"),
        ("zum Max.1.234. Mal", "zum Maximal tausendzweihundertvierunddreißigstes Mal"),
    ],
)
def test_a_second_run_reads_nothing_new(printed: str, said: str) -> None:
    assert read_all(printed) == said
    assert read_all(said) == said


# #1339: a comma decimal or thousands number glued to the full stop of "max." or of a word the
# abbreviations step leaves, with what may follow it. #2172: a whole number too, a unit or "x"
# after it, a word ending in "x" ("Box.") and a label ("Abb."), but not in round brackets:
# "(Max.1500)" is "(Maximal 1500)", which a second run takes for a citation, as it does
# "(Max. 1500)" (#2224); and a second full stop after the abbreviation's, but for an ordinal
# after it, which a second run reads after "Maximal." (#2220)
_GLUED_NUMBER = st.from_regex(r"\A[0-9]{1,4}(?:[.,][0-9]{1,3}){0,3}\Z")
_AFTER_GLUED = ["", " und 1,5", "-1.500", "–3", ")", ", 2,5", " m", "x", " %", "x so", " und"]
_GLUED_TO_A_FULL_STOP = st.one_of(
    st.tuples(
        st.sampled_from(["Max.", "max.", "MAX.", "Box.", "(Max.", "zum Max."]),
        st.from_regex(r"\A[0-9]{1,4}(?:[.,][0-9]{1,3}){1,3}\Z"),
        st.sampled_from(["", " und 1,5", "-1.500", "–3", ". Mal", ")", ", 2,5"]),
    ),
    st.tuples(
        st.sampled_from(["Max.", "max.", "MAX.", "Box.", "zum Max.", "Abb.", "Bot."]),
        _GLUED_NUMBER,
        st.sampled_from([*_AFTER_GLUED, ". Mal"]),
    ),
    st.tuples(
        st.sampled_from(["Max..", "max..", "Abb.."]), _GLUED_NUMBER, st.sampled_from(_AFTER_GLUED)
    ),
).map("".join)


@given(_GLUED_TO_A_FULL_STOP)
@example("Max.452,5")
@example("Max.1.234")
@example("Max.452,5 m")
@example("max.12,5x")
@example("Box.45–3")
@example("Max..452,5")
@example("max.1.234 und")
def test_a_number_glued_to_a_full_stop_reads_the_same_on_a_second_run(text: str) -> None:
    first = read_all(text)
    assert read_all(first) == first


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("Es dauerte 2,5 d lang.", "Es dauerte 2 Komma 5 Tage lang."),
        ("Es dauerte 10⁻³ d lang.", "Es dauerte 10⁻³ d lang."),
        ("Es dauerte 12/20 d lang.", "Es dauerte 12/20 d lang."),
        ("Wir warteten 2,5 d. Dann mehr.", "Wir warteten 2,5 d. Dann mehr."),
        ("Es waren 3 mg/d, d. h. viel.", "Es waren 3 Milligramm pro Tag, das heißt viel."),
        ("Es waren 3 g/d d. h. viel.", "Es waren 3 Gramm pro Tag das heißt viel."),
    ],
)
def test_the_day_unit_after_a_number_keeps_its_reading(printed: str, said: str) -> None:
    # the units step reads "d" only after "pro" or with a negative power, so a number before a
    # bare "d" stays as printed; only the "d" of "d. h." is no unit (#614). After a word that
    # names a duration ("dauerte") it is days (#2958)
    assert read_all(printed) == said
    assert read_all(said) == said


@pytest.mark.timeout(60)
@pytest.mark.parametrize(
    ("sized", "size"),
    [
        (
            lambda n: (
                "Am 3. Mai 1998 lag r = .45 (t(34) = 2,45; 95 %-KI [1,2; 3,4]) bei 1/2 von 10⁶. "
                * n
            ),
            1500,
        ),
        (lambda n: "1–" * n, 50_000),
        (lambda n: "der " + "3. " * n + "Mai", 30_000),
        (lambda n: "Kapitel " + "I/" * n, 30_000),
        (lambda n: "1.234." * n, 20_000),
        (lambda n: "a" + " " * n + "seit 1998", 100_000),
    ],
    ids=["sentences", "dashes", "ordinals", "roman-run", "points", "long-space"],
)
def test_long_german_blocks_take_linear_time(sized: Callable[[int], str], size: int) -> None:
    def run(text: str) -> None:
        document = make_document([(BlockKind.PARAGRAPH, text)], "de")
        NUMBERS.find(document, DE)
        STATISTICS.find(document, DE)

    assert_linear(run, sized, size)  # 8 times the text against a base run (#276)


def _abbreviations_seconds(text: str) -> float:
    """The best of three runs of the abbreviations step alone, gc off while it runs, so a
    collection or a busy runner does not decide (#274)."""
    document = make_document([(BlockKind.PARAGRAPH, text)], "de")
    best = float("inf")
    for _ in range(3):
        gc.collect()
        gc.disable()
        try:
            started = time.perf_counter()
            AbbreviationStep().find(document, DE)
            best = min(best, time.perf_counter() - started)
        finally:
            gc.enable()
    return best


@pytest.mark.timeout(180)
@pytest.mark.parametrize(
    ("unit", "count"),
    [
        ("Siehe Kap. https://x.org/a dazu. ", 1_000),
        ("Kap. https://x.org/a Kap. x ", 1_000),
        # faster per character: more of it, for a fair timing; 4,000 took a slow runner over
        # the 30 s limit of a fast test (#2952, #3017)
        ("Siehe Kap. dazu. ", 2_000),
    ],
    ids=["link-after-label", "dense", "no-link"],
)
def test_the_link_look_ahead_of_the_abbreviations_step_takes_linear_time(
    unit: str, count: int
) -> None:
    """#263: the look past a removed link after an abbreviation runs the
    links step's pass once per block and bisects it. Eight times the text takes about eight
    times as long; the limit, 32, is four times that and half of quadratic, so a shared
    runner does not decide (#274: the macOS runner measured 8.7 for four times the text)."""
    small = _abbreviations_seconds(unit * count)
    large = _abbreviations_seconds(unit * count * 8)
    assert large < 32 * max(small, 0.05)


class _CountedSpans(list[tuple[int, int]]):
    """The removals of a block, counting every one that is looked at."""

    looked_at = 0

    def __iter__(self) -> Iterator[tuple[int, int]]:
        for span in super().__iter__():
            self.looked_at += 1
            yield span

    def __getitem__(self, index):  # type: ignore[no-untyped-def]
        self.looked_at += 1
        return super().__getitem__(index)


@pytest.mark.parametrize(
    "unit",
    ["Siehe Kap. https://x.org/a dazu. ", "Kap. https://x.org/a Kap. x "],
    ids=["link-after-label", "dense"],
)
def test_the_link_look_ahead_looks_at_one_removal_per_abbreviation(unit: str) -> None:
    """#274: the timing test above cannot tell the quadratic look-ahead of #263
    from a busy runner on small blocks (its end-to-end ratio was 7 for four times the text,
    as the links pass dominates). Counted instead: each look past an abbreviation looks at
    one removal, found by bisection, not at every removal before it."""
    text = unit * 2_000
    ends = [match.end() for match in re.finditer(r"Kap\.", text)]
    removals = _Removals(text, BlockKind.PARAGRAPH, "", "de")
    assert removals.past(ends[0]) is not None  # the links pass runs here, once
    counted = _CountedSpans(removals._spans or ())
    removals._spans = counted
    for end in ends:
        removals.past(end)
    assert counted.looked_at <= len(ends)


@pytest.mark.parametrize(
    ("printed", "numbers"),
    [
        # #1128: the chamber of a file number never starts inside a longer number joined by
        # a hyphen, so the end of an ISO date and a capitalised word make none
        ("am 2019-03-12 Die 1/12", []),
        ("am 2019-03-12 W 17/12", []),
        ("am 2019-03-12 VI ZR 8/14", ["VI ZR 8/14"]),
        ("am 2019-03-12 1 BvR 209/83", ["1 BvR 209/83"]),
        ("am 2019-03-12 3-10 O 86/12", ["3-10 O 86/12"]),
        ("Az. 3-10 O 86/12", ["3-10 O 86/12"]),
    ],
)
def test_the_file_numbers_of_a_text(printed: str, numbers: list[str]) -> None:
    assert [printed[start:end] for start, end in _file_numbers(printed)] == numbers


def test_the_units_step_skips_many_file_numbers_in_linear_time() -> None:
    # #242: one walk over the file-number spans, not one per number
    assert_linear(
        lambda text: UnitStep().find(make_document([(BlockKind.PARAGRAPH, text)], "de"), DE),
        lambda n: "1 O 1/12 " * n,
        9000,
    )


# ---- properties ------------------------------------------------------------------------------


@given(german_notation_documents())
@example(make_document([(BlockKind.PARAGRAPH, "3\u20133\u20131999-02-01")], "de"))  # #957
@example(make_document([(BlockKind.PARAGRAPH, "1\u20131 Kapitel XIV. Kap. I. und II.")], "de"))
@example(make_document([(BlockKind.PARAGRAPH, "1234\u207b\u2074")], "de"))  # #2004
def test_both_steps_keep_the_contract_on_any_german_document(document: Document) -> None:
    check_text_step(NUMBERS, [document], allow_ask=False)
    check_text_step(STATISTICS, [document], allow_ask=False)


@pytest.mark.parametrize(
    "printed",
    [
        "Es ist }.451:1 hier.",  # #1083, #1234
        "Es ist }.3/4 und }.3-5 hier.",
        "Also A~.3/4 und A~.1.234 hier.",  # #1235
        "Also A~.3-5 und A~.1:2 hier.",
        "Es sind 1 %.3/4 und %.1.234 hier.",  # #1083
        "Es sind 1 %.1.234 und 1 %.1:2 und 1 %.3-5 hier.",
    ],
)
def test_the_numbers_step_alone_keeps_the_contract_after_a_glued_full_stop(printed: str) -> None:
    check_text_step(
        NUMBERS, [make_document([(BlockKind.PARAGRAPH, printed)], "de")], allow_ask=False
    )


@given(german_notation_documents())
@example(make_document([(BlockKind.PARAGRAPH, "im Jahr 1998. Jahr")], "de"))  # #536
@example(make_document([(BlockKind.PARAGRAPH, "um 13:30 Uhr 3. Mai")], "de"))  # #557
@example(make_document([(BlockKind.PARAGRAPH, "←−1:1")], "de"))  # #593, seed 31337
@example(make_document([(BlockKind.PARAGRAPH, "Jh.⇒1")], "de"))  # #924
@example(make_document([(BlockKind.PARAGRAPH, "←−=1")], "de"))  # #924
@example(make_document([(BlockKind.PARAGRAPH, "Kapitel I")], "de"))  # #924
@example(make_document([(BlockKind.PARAGRAPH, "Also 3x=>A.")], "de"))  # #843
@example(make_document([(BlockKind.PARAGRAPH, "3\u20133\u20131999-02-01")], "de"))  # #957
@example(make_document([(BlockKind.PARAGRAPH, "Siehe Kapitel I. Dann Teil II.")], "de"))  # #976
@example(make_document([(BlockKind.HEADING, "Kapitel I. Einleitung")], "de"))  # #976
@example(make_document([(BlockKind.PARAGRAPH, "A \u21d0==> 3x und B")], "de"))  # #984
@example(make_document([(BlockKind.PARAGRAPH, "Kapitel I. und II.")], "de"))  # #996
@example(make_document([(BlockKind.HEADING, "Teile I., II. und III.")], "de"))  # #996
@example(
    make_document([(BlockKind.PARAGRAPH, "1\u20131um 13:30 Uhr=\u21d2am 3. Mai")], "de")
)  # #970
@example(make_document([(BlockKind.PARAGRAPH, "am 3.4. 1 N und am 3. < =1")], "de"))  # #970
@example(make_document([(BlockKind.PARAGRAPH, "um 13:30-1500 Kapitel")], "de"))  # #970
@example(
    make_document([(BlockKind.PARAGRAPH, "1\u20131"), (BlockKind.PARAGRAPH, "\u0338==>1")], "de")
)
@example(
    make_document([(BlockKind.PARAGRAPH, "12\u00adx\u00ad\u2212\u2212\u2192 M\u00e4rz")], "de")
)
@example(make_document([(BlockKind.PARAGRAPH, "R\u00b3 : 1/5 \u21d2 \u03c72")], "de"))  # #970
@example(make_document([(BlockKind.PARAGRAPH, "Abb.\u200b-\n\u0338=\u00ad\u03c72")], "de"))
@example(make_document([(BlockKind.PARAGRAPH, "1999-02-01:3 \u00d7 10\u22124")], "de"))  # #1053
@example(make_document([(BlockKind.PARAGRAPH, "am 3. \u00d7 10\u22124 und am 3. ~ 5")], "de"))
@example(make_document([(BlockKind.PARAGRAPH, "am 3.4. \u21d2 Mai und am 3.4. \u21d2 M")], "de"))
@example(
    make_document([(BlockKind.PARAGRAPH, "um 24:00 R^2\u200b"), (BlockKind.PARAGRAPH, "x")], "de")
)
@example(make_document([(BlockKind.HEADING, "am 3. 1/2 N und Die 12. 3/4 m")], "de"))  # #1078
@example(make_document([(BlockKind.PARAGRAPH, "1–1 \U0001d42c")], "de"))  # #1082
@example(make_document([(BlockKind.HEADING, "1–1 Kapitel XIV. Kap. I. und II.")], "de"))
@example(make_document([(BlockKind.PARAGRAPH, "1\u20131 %.452,5 und 1 \u20ac.452,5")], "de"))
@example(make_document([(BlockKind.PARAGRAPH, "1–1\nx^2–1234")], "de"))  # #1082
@example(make_document([(BlockKind.HEADING, "am 3. 3.4.2019 und die 3. 12.03.2019")], "de"))
# #592
@example(make_document([(BlockKind.PARAGRAPH, "am 3.\n3. Mai und der 98. 30. Jahr")], "de"))
@example(make_document([(BlockKind.PARAGRAPH, "zum 3. 4. Mal und an der 3. 4. Stelle")], "de"))
@example(make_document([(BlockKind.PARAGRAPH, "am 3. Mai/\u03c7\u00b2(1)=1")], "de"))  # #1328
@example(make_document([(BlockKind.PARAGRAPH, "Wert/=1")], "de"))  # #1449
@example(make_document([(BlockKind.PARAGRAPH, "am 3. Mai/=1")], "de"))  # #1449
@example(make_document([(BlockKind.PARAGRAPH, "10\u207b\u00b3 d. h. 12/20 d. h. 0,05 d.h.")], "de"))
@example(make_document([(BlockKind.PARAGRAPH, "t(1234, 1)=1")], "de"))  # #1688
@example(make_document([(BlockKind.PARAGRAPH, "1–1am 3.4. 1234 12.03.2019")], "de"))  # #1688
@example(make_document([(BlockKind.PARAGRAPH, "1–1am 3.4. 1234 bis 12.03.2019")], "de"))
@example(make_document([(BlockKind.PARAGRAPH, "im Jahr 1500 gibtseit 1998")], "de"))  # #1688
@example(make_document([(BlockKind.PARAGRAPH, "Kapitel XIV. 1234")], "de"))  # #1688
@example(make_document([(BlockKind.PARAGRAPH, "Kapitel I tseit 1.998. Jahr")], "de"))  # #1877
@example(
    make_document([(BlockKind.PARAGRAPH, "1–1"), (BlockKind.PARAGRAPH, "1125 m^{-3}")], "de")
)  # #1879
@example(make_document([(BlockKind.PARAGRAPH, "am 3.4. 1.234. Mal")], "de"))  # #1890
@example(make_document([(BlockKind.PARAGRAPH, "1\u20131r = 2.5. 1. Jahr")], "de"))  # #2273
@example(make_document([(BlockKind.PARAGRAPH, "1\u20131 Ludwig XIV.=\u21d21")], "de"))  # #3055
@example(make_document([(BlockKind.PARAGRAPH, "1\u201311115 m^2 t 1234 t")], "de"))  # #1892
@example(make_document([(BlockKind.PARAGRAPH, "am 2019-03-12 Die 1/12")], "de"))  # #1128
@example(make_document([(BlockKind.PARAGRAPH, "1234\u207b\u2074")], "de"))  # #2004
@example(make_document([(BlockKind.PARAGRAPH, "1\u20131\u2013-\n1")], "de"))  # #2193
@example(make_document([(BlockKind.PARAGRAPH, "1\u201311 Kapitel I Abb.")], "de"))  # #3034
@example(make_document([(BlockKind.PARAGRAPH, "1\u20131tam 3. Jh..45")], "de"))  # #3038
@example(make_document([(BlockKind.PARAGRAPH, "00\u00d7\u00f70")], "de"))  # #3038
@example(make_document([(BlockKind.PARAGRAPH, "x\u2076x\u2076")], "de"))  # #3083
def test_a_german_job_reads_the_same_on_a_second_run(document: Document) -> None:
    context = StepContext(document.language)
    first = run_steps(document, context, strict=True)
    assert not first.problems
    rebuilt = rebuilt_from_script(document, first.script())
    second = run_steps(rebuilt, context, strict=True)
    assert spoken_text(second.script()) == spoken_text(first.script())


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("Urteil vom 13.1.2015 – VI ZR 8/14.", "Urteil vom dreizehnten Januar 2015 – VI ZR 8/14."),
        ("OLG Köln, 6 U 12/10 und 1 BvR 209/83", "OLG Köln, 6 U 12/10 und 1 BvR 209/83"),
        ("Az. 3-10 O 86/12 und 3/4 davon", "Az. 3-10 O 86/12 und 3 Viertel davon"),
        ("Az.: 12/2019 und 1/2 davon", "Az.: 12/2019 und ein halb davon"),
        (
            "Das Aktenzeichen lautet 2 O 8/15, am 3.5.2019 entschieden.",
            "Das Aktenzeichen lautet 2 O 8/15, am dritten Mai 2019 entschieden.",
        ),
        (
            "Das Aktenzeichen lautet 2 O 8/15 und das Urteil fiel am 3.5.2019.",
            "Das Aktenzeichen lautet 2 O 8/15 und das Urteil fiel am dritten Mai 2019.",
        ),
    ],
)
def test_a_court_file_number_is_kept_but_nothing_after_it(printed: str, said: str) -> None:
    """#242, items 1 and 2: the number in its usual shape, with or without
    "Az.", stays as printed; a dash before it is no range; what follows it is read."""
    assert read_all(printed) == said


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("von 1.500 auf 2.000 Euro", "von 15 hundert auf 2000 Euro"),
        ("um 1.200 erhöht", "um 12 hundert erhöht"),
        ("im Jahr 1.998 kam es", "im Jahr 19 hundert 98 kam es"),
        ("um 1.200 Teilnehmer", "um 1200 Teilnehmer"),
        ("zwischen 1234 und 1567 Probanden", "zwischen 1234 und 1567 Probanden"),
        ("zwischen 1990 und 1995 gab es", "zwischen 19 hundert 90 und 19 hundert 95 gab es"),
        ("von 1990–1995 Probanden", "von 1990 bis 1995 Probanden"),
    ],
)
def test_thousands_and_joined_numbers_after_a_year_word(printed: str, said: str) -> None:
    """#242, items 3 and 7."""
    assert read_all(printed) == said
    assert read_all(said) == said


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("Im Jahr 1687,5 Newton.", "Im Jahr 1687 Komma 5 Newton."),
        ("Im Jahr 1687,25 Newton.", "Im Jahr 1687 Komma 2 5 Newton."),
        ("Im Jahr 1687,5 % mehr", "Im Jahr 1687 Komma 5 Prozent mehr"),
        ("seit 1687,5 Jahren", "seit 1687 Komma 5 Jahren"),
        ("bis 1687,5 m", "bis 1687 Komma 5 Meter"),
        # a year has no decimal part, so a printed "Komma" and a digit after it is none either
        ("Im Jahr 1687 Komma 5 Newton.", "Im Jahr 1687 Komma 5 Newton."),
        # a year: no digit after the word, or no decimal word at all
        ("Im Jahr 1687 Newton.", "Im Jahr 16 hundert 87 Newton."),
        ("Im Jahr 1687 Komma Newton.", "Im Jahr 16 hundert 87 Komma Newton."),
    ],
)
def test_a_decimal_after_a_year_word_is_no_year_on_a_second_run(printed: str, said: str) -> None:
    """#2127: "1687,5" is a decimal, never a year; a second run sees "1687 Komma 5", the
    numbers step's own decimal word, and reads no year either (D-577)."""
    assert read_all(printed) == said
    assert read_all(said) == said


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("(Ausgabe 1998)", "(Ausgabe 19 hundert 98)"),
        ("(Stand 1998)", "(Stand 19 hundert 98)"),
        ("(Fassung 1998)", "(Fassung 19 hundert 98)"),
        ("der Jahrgang 1998 ist", "der Jahrgang 19 hundert 98 ist"),
        ("(Auflage 1985)", "(Auflage 19 hundert 85)"),
        ("die Auflage 1985.", "die Auflage 19 hundert 85."),
        ("Ausgabe 1990 und 1995 erschienen", "Ausgabe 19 hundert 90 und 19 hundert 95 erschienen"),
        # a count: a noun or a unit follows, any word after "Auflage" (a print run)
        ("Die Auflage 1500 wurde verkauft.", "Die Auflage 1500 wurde verkauft."),
        ("Auflage 1500 Exemplare", "Auflage 1500 Exemplare"),
        # a version number after "Version", wherever it stands (software, "1909" is 2019-09)
        ("Windows 10 (Version 1909)", "Windows 10 (Version 1909)"),
        ("(Version 1903)", "(Version 1903)"),
        ("Version 1234.", "Version 1234."),
        ("Stand 1500 Punkte", "Stand 1500 Punkte"),
        ("Ausgabe 1500 m", "Ausgabe 1500 Meter"),
        ("Version 1234 läuft", "Version 1234 läuft"),
        ("Version 1234 von", "Version 1234 von"),
        # the verb "stand" is no edition word, but a lowercase word: a year before one
        # (#1688); a year outside 1100 to 1999 is left alone
        ("er stand 1500 dort", "er stand 15 hundert dort"),
        ("(Ausgabe 2018)", "(Ausgabe 2018)"),
        # #782: with a colon after the edition word, as without; after another word a count
        ("(Stand: 1998)", "(Stand: 19 hundert 98)"),
        ("Fassung: 1998 gilt", "Fassung: 19 hundert 98 gilt"),
        ("(Auflage: 1985)", "(Auflage: 19 hundert 85)"),
        ("Anzahl: 1998", "Anzahl: 1998"),
        ("Summe: 1998.", "Summe: 1998."),
        ("seit: 1998", "seit: 1998"),
        ("Stand: 1500 Punkte", "Stand: 1500 Punkte"),
        ("Die Auflage: 1500 wurde verkauft.", "Die Auflage: 1500 wurde verkauft."),
        ("er stand: 1998", "er stand: 1998"),
        # #806: a joined run after "Auflage" reads the same before ")" and "."
        ("Auflage 1998 und 1999.", "Auflage 19 hundert 98 und 19 hundert 99."),
        ("Auflage 1998 bis 1999.", "Auflage 19 hundert 98 bis 19 hundert 99."),
        ("Auflage 1998 oder 1999.", "Auflage 19 hundert 98 oder 19 hundert 99."),
        ("(Auflage 1998 und 1999)", "(Auflage 19 hundert 98 und 19 hundert 99)"),
        ("Auflage 1998 und 1999. Dann", "Auflage 19 hundert 98 und 19 hundert 99. Dann"),
        ("Auflage 1998 und 1999, dann", "Auflage 19 hundert 98 und 19 hundert 99, dann"),
        ("Auflage 1998 und 1999,5 Mal", "Auflage 1998 und 1999 Komma 5 Mal"),
        ("Auflage 1500 und 1600 wurde verkauft.", "Auflage 1500 und 1600 wurde verkauft."),
    ],
)
def test_a_year_after_an_edition_word(printed: str, said: str) -> None:
    """#591: after "Ausgabe", "Stand", "Fassung", "Jahrgang", "Auflage" or "Version"."""
    assert read_all(printed) == said
    assert read_all(said) == said


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # read as a year: after a lowercase word, a listed capital or a sentence end
        ("Es kam bereits 1987 an.", "Es kam bereits 19 hundert 87 an."),
        ("Damals 1987 kam es.", "Damals 19 hundert 87 kam es."),
        ("Es war hoch. 1987 kam es.", "Es war hoch. 19 hundert 87 kam es."),
        ("Wirklich? 1987 kam es.", "Wirklich? 19 hundert 87 kam es."),
        # ... as after a number's full stop, and a Roman numeral this step reads in digits
        ("Kapitel 14. 1234 hier.", "Kapitel 14. 12 hundert 34 hier."),
        ("Kapitel XIV. 1234 hier.", "Kapitel 14. 12 hundert 34 hier."),
        ("Teil II. 1987 kam es.", "Teil 2. 19 hundert 87 kam es."),
        ("Es kam XIV. 1987 hier.", "Es kam XIV. 1987 hier."),
        ("Es erschien 1987 bzw. 1990.", "Es erschien 19 hundert 87 beziehungsweise 19 hundert 90."),
        # ... and judged past a citation or link removed before it, as a second run sees it
        ("Wie gezeigt [12] 1987 kam es.", "Wie gezeigt 19 hundert 87 kam es."),
        ("Wie gezeigt (Müller, 2019) 1987 kam es.", "Wie gezeigt 19 hundert 87 kam es."),
        ("Siehe https://x.org/a/ 1987 kam es.", "19 hundert 87 kam es."),
        # 2a: a lowercase word a step writes a sign as, its last word before the number
        # (statistics: "gleich", "als", "minus"; arrows: "folgt"; units: "mal", "ungefähr")
        ("Es galt p ≪ 1500 hier.", "Es galt p viel kleiner als 1500 hier."),
        ("Es galt p viel kleiner als 1500 hier.", "Es galt p viel kleiner als 1500 hier."),
        ("Es galt d ± 1500 hier.", "Es galt d plus minus 1500 hier."),
        ("Es galt 3 ⇒ 1987 hier.", "Es galt 3 daraus folgt 1987 hier."),
        ("Es galt 3 × 1987 hier.", "Es galt 3 mal 1987 hier."),
        ("Es galt x ≈ 1500 hier.", "Es galt x ungefähr 1500 hier."),
        ("Es galt x ≠ 1500 hier.", "Es galt x ungleich 1500 hier."),
        ("Es galt d ∓ 1500 hier.", "Es galt d minus plus 1500 hier."),
        # ... or that marks an approximate count
        ("Es waren circa 1500.", "Es waren circa 1500."),
        ("Es waren zirka 1500.", "Es waren zirka 1500."),
        ("Es waren ungefähr 1500.", "Es waren ungefähr 1500."),
        # ... or the word the statistics step writes before a df bracket's number
        ("t(1234, 1)=1", "t mit 1234 und 1 Freiheitsgraden gleich 1"),
        ("F(1234, 3) = 2 und", "F mit 1234 und 3 Freiheitsgraden gleich 2 und"),
        ("χ²(1234, 3) = 5 war", "Chi-Quadrat mit 1234 und 3 Freiheitsgraden gleich 5 war"),
        ("t(1234; 5) = 2 hier", "t mit 1234 und 5 Freiheitsgraden gleich 2 hier"),
        ("t(1.234, 1) = 2 hier", "t mit 1234 und 1 Freiheitsgraden gleich 2 hier"),
        ("t(1, 1234) = 1 war", "t mit 1 und 1234 Freiheitsgraden gleich 1 war"),
        ("t (1234) = 2 hier", "t mit 1234 Freiheitsgraden gleich 2 hier"),
        ("t(34, n = 1234) = 2 hier", "t mit 34 Freiheitsgraden, n gleich 1234 gleich 2 hier"),
        # ... so a printed "mit" leaves it as printed too: a second run cannot tell them apart
        ("Er kam mit 1987 an.", "Er kam mit 1987 an."),
        # ... and the word the numbers step writes before a power's exponent (#1897): "x hoch
        # 1112" is the power "x¹¹¹²" a first run read, never "x hoch 11 hundert 12"
        ("Es galt x¹¹¹² hier.", "Es galt x hoch 1112 hier."),
        ("Es galt x^{1987}.", "Es galt x hoch 1987."),
        # the other readings of the statistics and units steps with a word before a number
        ("Es galt r = 1234 hier.", "Es galt r gleich 1234 hier."),
        ("Es galt R² = 1234 hier.", "Es galt R Quadrat gleich 1234 hier."),
        ("OR = 1500 war hoch.", "Odds Ratio gleich 1500 war hoch."),
        ("Es galt N = 1523 hier.", "Es galt N gleich 1523 hier."),
        ("Es galt p ≥ 1500 hier.", "Es galt p größer oder gleich 1500 hier."),
        ("Das KI [1234; 1500] war breit.", "Das Konfidenzintervall 1234 bis 1500 war breit."),
        ("Das 95 %-KI [1100, 1999] war.", "Das 95 Prozent Konfidenzintervall 1100 bis 1999 war."),
        ("Es galt 3 ⇐ 1987 hier.", "Es galt 3 folgt aus 1987 hier."),
        ("Es galt 3 ⇔ 1987 hier.", "Es galt 3 genau dann, wenn 1987 hier."),
        ("Es galt ∼1500 hier.", "Es galt etwa 1500 hier."),
        ("Es galt 3x1987 hier.", "Es galt 3 mal 1987 hier."),
        # a range of two such numbers is read in hundreds, a range with a small one as printed
        ("Es lag bei 1234–1500 hier.", "Es lag bei 12 hundert 34 bis 15 hundert hier."),
        ("Es lag bei 5–1500 hier.", "Es lag bei 5 bis 1500 hier."),
        ("Es lag bei 1500–5 hier.", "Es lag bei 1500 bis 5 hier."),
        # what follows is the numbers step's own reading of a date or a fraction after it,
        # a lowercase word a second run sees
        ("Es war 1234 12.03.2019 hier.", "Es war 12 hundert 34 zwölfter März 2019 hier."),
        ("Es war 1234 2019-03-12 hier.", "Es war 12 hundert 34 zwölfter März 2019 hier."),
        ("Es war 1234 3. Mai hier.", "Es war 12 hundert 34 dritter Mai hier."),
        ("Es war 1234 1/2 hier.", "Es war 12 hundert 34 ein halb hier."),
        ("Es war 1234 3/4 hier.", "Es war 1234 3 Viertel hier."),
        # ... and after a "bis" or a range's dash, which a second run sees before that word
        ("Es war 1234 bis 12.03.2019 hier.", "Es war 12 hundert 34 bis zwölften März 2019 hier."),
        ("Es war 1234 bis 3. Mai hier.", "Es war 12 hundert 34 bis dritten Mai hier."),
        ("Es war 1234–1/2 hier.", "Es war 12 hundert 34 bis ein halb hier."),
        ("Es war 1234—2019-03-12 hier.", "Es war 12 hundert 34 bis zwölften März 2019 hier."),
        ("Es war 1234 – −3 hier.", "Es war 1234 bis −3 hier."),
        ("Es war 1234–3/4 hier.", "Es war 1234 bis 3 Viertel hier."),
        # ... and after it, the first word of a sign's reading, or an "x"
        ("Es lag bei 1987 = x hier.", "Es lag bei 1987 gleich x hier."),
        ("Es galt 1987 ⇒ x hier.", "Es galt 1987 daraus folgt x hier."),
        ("Es lag bei 1987 ± 3 hier.", "Es lag bei 1987 plus minus 3 hier."),
        ("es wuchs 1234 [12] x 5 hier", "es wuchs 1234 mal 5 hier"),
        ("Er kam 1987 x zurück.", "Er kam 1987 x zurück."),
        # a word between two numbers joins them: "3:1987" is "3 zu 1987" after the first run
        ("Das Verhältnis war 3:1987 hier.", "Das Verhältnis war 3 zu 1987 hier."),
        # ... and so does a round year a first run read in hundreds ("1500" is "15 hundert")
        ("Im Jahr 1500 kam er 1998 an.", "Im Jahr 15 hundert kam er 19 hundert 98 an."),
        ("Im Jahr 1500 kam 1998 an.", "Im Jahr 15 hundert kam 1998 an."),
        # 3: a capital not in the list, a colon, bracket, comma, quote or number before it
        ("Kapitel 1987 zeigt das.", "Kapitel 1987 zeigt das."),
        ("Das sagte Müller. 1987 kam es.", "Das sagte Müller. 1987 kam es."),
        ("Es galt ISO 1999 hier.", "Es galt ISO 1999 hier."),
        ("Er schrieb: 1987 kam es.", "Er schrieb: 1987 kam es."),
        ("Er schrieb „1987 kam es“.", "Er schrieb „1987 kam es“."),
        ("Es war BLK-Heft 72 1999 hier.", "Es war BLK-Heft 72 1999 hier."),
        ("Er kam [12], 1987 kam es.", "Er kam, 1987 kam es."),
        # ... before anything but a lowercase word or a phrase end
        ("Er schrieb 1987 – damals jung – ein Buch.", "Er schrieb 1987 – damals jung – ein Buch."),
        ("Er zahlte 1500 € hier.", "Er zahlte 1500 Euro hier."),
        # the year words keep their own rule: "1 bis 1234" is a range
        ("Es gab 1 bis 1234 hier.", "Es gab 1 bis 1234 hier."),
        # a thousands point is a count; spaced, so a second run reads no year either
        ("Es gab 1.500 weitere.", "Es gab 1 500 weitere."),
        ("Es gab 1.500 bis 1.600 hier.", "Es gab 1 500 bis 1600 hier."),
        ("Es gab 1.500 Proben.", "Es gab 1500 Proben."),
    ],
)
def test_a_bare_year_before_a_lowercase_word_or_a_phrase_end(printed: str, said: str) -> None:
    """#1688: 1100 to 1999 with no year word before it is read as a year before a lowercase
    word or a phrase end, after a lowercase word but a sign's, a listed capitalised word or
    at a sentence start; both runs read it alike."""
    assert read_all(printed) == said
    assert read_all(said) == said


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # a number before a unit the units step reads "pro Kubikmeter" is a count, and so on a
        # second run, where "pro" follows it: never "11 hundert 25 pro Kubikmeter"
        ("1125 m^{-3}", "1125 pro Kubikmeter"),
        ("Es gab 1125 s^{-1}.", "Es gab 1125 pro Sekunde."),
        ("seit 1125 m^{-3}", "seit 1125 pro Kubikmeter"),
        # ... and before a printed "pro" or "je": a rate, never a year
        ("Es gab 1500 pro Jahr.", "Es gab 1500 pro Jahr."),
        ("Es gab 1500 je Teilnehmer.", "Es gab 1500 je Teilnehmer."),
        # a year word still makes it a year, whatever follows
        ("im Jahr 1990 pro Kopf", "im Jahr 19 hundert 90 pro Kopf"),
    ],
)
def test_a_number_before_pro_is_a_count(printed: str, said: str) -> None:
    """#1879: a number before "pro" or "je" (the units step's words before a unit) counts
    something per unit; both runs read it alike."""
    assert read_all(printed) == said
    assert read_all(said) == said


def test_the_sign_words_come_from_the_steps_tables() -> None:
    """#1688: the words a bare year stays as printed next to are the statistics and units
    steps' readings of their signs, not a copied list."""
    assert {"gleich", "als", "minus", "plus", "folgt", "mal", "etwa", "ungefähr"} <= (
        _sign_words(last=True)
    )
    assert {"gleich", "kleiner", "plus", "daraus", "mal"} <= _sign_words(last=False)
    assert {"ca", "zirka", "circa"} <= _sign_words(last=True) - _sign_words(last=False)
    # the df bracket's word ("t mit 34 Freiheitsgraden"), from the step's table too
    assert words_of("statistics", "de").before_number == {"mit"}
    assert words_of("statistics", "en").before_number == {"of"}
    assert "mit" in _sign_words(last=True) - _sign_words(last=False)
    # the word the numbers step writes before a power's exponent ("x hoch 1112", #1897)
    assert words_of("numbers", "de").signs["^"] == "hoch"
    assert "hoch" in _sign_words(last=True) - _sign_words(last=False)


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # #303 (D-562): a dotted date glued to "-" and a digit stays as printed on both runs
        ("Es lief am 3.4.2019-03-12 gut.", "Es lief am 3.4.2019-03-12 gut."),
        ("1–1am 3.4.2019-03-12", "1 bis 1am 3.4.2019-03-12"),
        ("Es lief am 3.4.2019-2020 gut.", "Es lief am 3.4.2019-2020 gut."),
        ("Es lief am 3.4.2019-03 gut.", "Es lief am 3.4.2019-03 gut."),
        # apart, both dates are read; spaces round the dash: read as before
        (
            "Es lief am 3.4.2019 und am 2019-03-12 gut.",
            "Es lief am dritten April 2019 und am zwölften März 2019 gut.",
        ),
        (
            "Es lief am 3.4.2019 - 5.4.2019 gut.",  # a spaced hyphen is a range too (#334)
            "Es lief am dritten April 2019 bis fünften April 2019 gut.",
        ),
        # a date without a year before a full date: read, as a second run reads it (seed 2)
        ("1–1am 3.4. 12.03.2019", "1 bis 1am dritten April zwölfter März 2019"),
        ("Am 3.4. 2019-03-12 lief es.", "Am dritten April zwölfter März 2019 lief es."),
        ("Am 3.4. 12.03.2019-05 lief es.", "Am dritten April 12.03.2019-05 lief es."),
        ("Am 3.4. 12 Fälle.", "Am 3.4. 12 Fälle."),  # before a plain number: as before
        # #311: a hyphen between two full dates is a range
        (
            "Laufzeit 1.1.2020-31.12.2020 gut.",
            "Laufzeit erster Januar 2020 bis einunddreißigsten Dezember 2020 gut.",
        ),
        ("Vom 3.4.2019-5.4.2019 an.", "Vom dritten April 2019 bis fünften April 2019 an."),
        (
            "Vom 3.4.2019-5.4.2019-7.4.2019 an.",
            "Vom dritten April 2019 bis fünften April 2019 bis siebten April 2019 an.",
        ),
        ("Vom 3.4.2019-5.4.2019-06 an.", "Vom dritten April 2019-5.4.2019-06 an."),
        # #318 (D-577): a range whose end has no year, or neither end
        ("Vom 3.4.-5.4.2019 an.", "Vom dritten April bis fünften April 2019 an."),
        ("Vom 3.4.–5.4.2019 an.", "Vom dritten April bis fünften April 2019 an."),
        ("Vom 3.4.2019-5.4. an.", "Vom dritten April 2019 bis fünften April an."),
        ("Vom 3.4.2019–5.4. an.", "Vom dritten April 2019 bis fünften April an."),
        ("Vom 3.4.-5.4. an.", "Vom dritten April bis fünften April an."),
        ("Vom 3.4.–5.4. an.", "Vom dritten April bis fünften April an."),
        ("Vom 3.4.-5.4.-7.4. an.", "Vom dritten April bis fünften April bis siebten April an."),
        # ... read only when the first date is: no word decides its case here
        ("Abschnitt 3.4.-5.4. an.", "Abschnitt 3 Punkt 4.-5.4. an."),
        ("Vom 3.–5.4.2019 an.", "Vom 3.–5.4.2019 an."),  # a day alone: as printed (D-562)
        # #310 (D-577): a date without its year before a fraction read "ein ..."
        ("Am 3.4. 1/2 Tag.", "Am dritten April ein halber Tag."),
        ("Am 3.4. 1/3 Tag.", "Am dritten April ein Drittel Tag."),
        ("Am 3.4. 1/2.", "Am dritten April ein halb."),
        ("Am 3.4. 2/3 Tag.", "Am 3.4. 2 Drittel Tag."),  # the digit stays: so does the date
        ("Am 3.4. 1/12 der Tage.", "Am 3.4. 1 von 12 der Tage."),  # read with digits: date stays
        ("Am 3.4. 1/12 Liter.", "Am dritten April ein Zwölftel Liter."),  # #2749
        # a range whose yearless end stands before what a yearless date may stand before: a
        # full date, or a fraction read "ein ..." (#332)
        ("Vom 3.4.2019-5.4. 1/2 Tag.", "Vom dritten April 2019 bis fünften April ein halber Tag."),
        (
            "Vom 3.4.2019-5.4. 12.03.2019 an.",
            "Vom dritten April 2019 bis fünften April zwölfter März 2019 an.",
        ),
        ("Vom 3.4.2019-5.4. 1/12 der Tage.", "Vom 3.4.2019-5.4. 1 von 12 der Tage."),
        (
            "Vom 3.4.2019-5.4. 1/12 Liter.",
            "Vom dritten April 2019 bis fünften April ein Zwölftel Liter.",
        ),
        ("Vom 3.4.2019-31.4. 1/3.", "Vom dritten April 2019-31.4. ein Drittel."),
        ("Vom 3.4.2019-5.4. 3 Tage.", "Vom 3.4.2019-5.4. 3 Tage."),  # a plain number: as main
        ("Am 3.4. 1/2-mal.", "Am 3.4. 1/2-mal."),  # no fraction read: as before
    ],
)
def test_a_dotted_date_glued_to_a_dash_reads_the_same_on_a_second_run(
    printed: str, said: str
) -> None:
    once = read_all(printed)
    assert once == said
    assert read_all(once) == once


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # #334 (D-605): a range of dates across a spaced en dash, an em dash or a spaced hyphen
        ("Vom 3.4.2019 – 5.4. lief es.", "Vom dritten April 2019 bis fünften April lief es."),
        ("Vom 3.4. – 5.4.2019 lief es.", "Vom dritten April bis fünften April 2019 lief es."),
        ("Vom 3.4. – 5.4. lief es.", "Vom dritten April bis fünften April lief es."),
        ("Vom 3.4.2019—5.4. lief es.", "Vom dritten April 2019 bis fünften April lief es."),
        ("Vom 3.4.—5.4. lief es.", "Vom dritten April bis fünften April lief es."),
        ("Vom 3.4. — 5.4. lief es.", "Vom dritten April bis fünften April lief es."),
        (
            "Vom 3.4.2019 - 5.4.2019 lief es.",
            "Vom dritten April 2019 bis fünften April 2019 lief es.",
        ),
        ("Vom 3.4. - 5.4. lief es.", "Vom dritten April bis fünften April lief es."),
        # a day alone before the dash, or a first date not read, keeps the range as printed
        ("Vom 3. – 5.4.2019 lief es.", "Vom 3. – 5.4.2019 lief es."),
        ("Abschnitt 3.4. – 5.4. zeigt es.", "Abschnitt 3 Punkt 4. – 5.4. zeigt es."),
        ("Vom 1.–3.4.2020 lief es.", "Vom 1.–3.4.2020 lief es."),
        # #349: no ordinal after "Punkt", the reading of a dotted number's point
        ("Kapitel 1.2.3. Tag.", "Kapitel 1 Punkt 2 Punkt 3. Tag."),
        # #368: after the word "Punkt" an ordinal reads as before
        ("Der Punkt 3. Mai war gut.", "Der Punkt dritter Mai war gut."),
        ("Im Punkt 2. Teil steht es.", "Im Punkt zweiter Teil steht es."),
        ("Die Note war 2. Punkt 3. Platz.", "Die Note war 2. Punkt dritter Platz."),
        ("Kapitel 1 Punkt 2 Punkt 3. Tag.", "Kapitel 1 Punkt 2 Punkt 3. Tag."),
        ("Am 3. Tag kam er.", "Am dritten Tag kam er."),
        # D-719: a label's number, then the same label again, ends the sentence; also when
        # the label is an abbreviation read first ("Kap." as "Kapitel", #478)
        ("Es gilt Satz 2. Satz 3 hier.", "Es gilt Satz 2. Satz 3 hier."),
        ("Siehe Kap. 2. Kap. 3 folgt.", "Siehe Kapitel 2. Kapitel 3 folgt."),
        # ... and with a bracket or quote glued before the first label (#615)
        ("Es gilt (Absatz 2. Absatz 3) hier.", "Es gilt (Absatz 2. Absatz 3) hier."),
        ("Es gilt [Absatz 2. Absatz 3] hier.", "Es gilt [Absatz 2. Absatz 3] hier."),
        (
            "Es gilt \u201eAbsatz 2. Absatz 3\u201c hier.",
            "Es gilt \u201eAbsatz 2. Absatz 3\u201c hier.",
        ),
        ("Es gilt (Abs. 2. Abs. 3) hier.", "Es gilt (Absatz 2. Absatz 3) hier."),
        # ... and the low single quote, which the cutter looks past too (#1314)
        (
            "Es gilt \u201aAbsatz 2. Absatz 3\u2018 hier.",
            "Es gilt \u201aAbsatz 2. Absatz 3\u2018 hier.",
        ),
        (
            "Es waren 3. \u201aDie Studie\u2018 lief.",
            "Es waren 3. \u201aDie Studie\u2018 lief.",
        ),
    ],
)
def test_german_ranges_and_dotted_numbers_read_the_same_on_a_second_run(
    printed: str, said: str
) -> None:
    first = read_all(printed)
    assert first == said
    assert read_all(first) == first


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # #359: a fraction before a unit chain ending in a letter power stays
        ("Es ist 2/3 m s⁻² hier.", "Es ist 2/3 m s⁻² hier."),
        ("Es ist 1/2 m · s⁻¹ hier.", "Es ist 1/2 m · s⁻¹ hier."),
        ("Es ist 1/2 W m⁻² K⁻¹ hier.", "Es ist 1/2 W m⁻² K⁻¹ hier."),
        # a one-word unit, or a word that is no unit symbol, reads the fraction as before
        ("Es ist 1/4 cm² hier.", "Es ist ein Viertel cm² hier."),
        ("Es ist 3/4 und x² hier.", "Es ist 3 Viertel und x Quadrat hier."),
        ("Es ist 3/4 kg hier.", "Es ist 3 Viertel Kilogramm hier."),
    ],
)
def test_a_german_fraction_before_a_unit_chain_with_a_power(printed: str, said: str) -> None:
    first = read_all(printed)
    assert first == said
    assert read_all(first) == first


def first_and_second_run(text: str, language: str) -> tuple[str, str]:
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    context = StepContext(language)
    first = run_steps(document, context, strict=True)
    assert not first.problems
    second = run_steps(rebuilt_from_script(document, first.script()), context, strict=True)
    return spoken_text(first.script()), spoken_text(second.script())


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # #2190 (D-577): a label's decimal read with "Komma" opens a range that is a quantity,
        # so the number past its dash or "bis" is no label's: its decimal and unit are read
        ("Kapitel 2,5–3,5 %", "Kapitel 2 Komma 5 bis 3 Komma 5 Prozent"),
        ("Kapitel 2,5–3,5-%", "Kapitel 2 Komma 5 bis 3 Komma 5-Prozent"),
        ("Kapitel 2,5 bis 3,5 %", "Kapitel 2 Komma 5 bis 3 Komma 5 Prozent"),
        ("Kapitel 2,5–3 %", "Kapitel 2 Komma 5 bis 3 Prozent"),
        ("Kapitel 2,5–3,5 m", "Kapitel 2 Komma 5 bis 3 Komma 5 Meter"),
        ("Seite 2,5–3,5 %", "Seite 2 Komma 5 bis 3 Komma 5 Prozent"),
        ("Tabelle 2,5–3,5 %", "Tabelle 2 Komma 5 bis 3 Komma 5 Prozent"),
        # ... and so with a hyphen, a spaced dash or a list's word past the decimal
        ("Kapitel 2,5-3,5 %", "Kapitel 2 Komma 5 bis 3 Komma 5 Prozent"),
        ("Kapitel 2,5 – 3,5 %", "Kapitel 2 Komma 5 bis 3 Komma 5 Prozent"),
        ("Kapitel 2,5 und 3,5 %", "Kapitel 2 Komma 5 und 3 Komma 5 Prozent"),
        ("Kapitel 1,5 bzw. 2 m", "Kapitel 1 Komma 5 beziehungsweise 2 Meter"),
        ("Tabellen 1,2 und 3 cm", "Tabellen 1 Komma 2 und 3 Zentimeter"),
        # a comma before a space still joins labels; a decimal right before its unit stays
        ("Kapitel 2, 5–3,5 %", "Kapitel 2, 5 bis 3,5 %"),
        ("Abb. 2,3 A", "Abbildung 2,3 A"),
        # unchanged: a label's decimal before its unit (#1340), a whole label range, no label
        ("Kapitel 2,5 %", "Kapitel 2,5 %"),
        ("Kapitel 2–3,5 %", "Kapitel 2 bis 3,5 %"),
        ("Wert 2,5–3,5 %", "Wert 2 Komma 5 bis 3 Komma 5 Prozent"),
        ("Abschnitt 2.5–3.5 %", "Abschnitt 2 Punkt 5 bis 3 Punkt 5 Prozent"),
        ("Kapitel 2,5 hier.", "Kapitel 2 Komma 5 hier."),
    ],
)
def test_a_labelled_decimal_range_before_a_unit_reads_the_same_on_a_second_run(
    printed: str, said: str
) -> None:
    assert first_and_second_run(printed, "de") == (said, said)


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # #2193 (D-577): a range's signed second number whose "-" ends a line before a digit
        # is read as the joined form the hyphens step leaves, which a second run sees
        ("1\u2013-\n1", "1 bis -1"),
        ("1\u20131\u2013-\n1", "1 bis 1 bis -1"),
        ("2\u2013-\n3", "2 bis -3"),
        # unchanged: no line break, a break after the dash or after a true minus sign
        ("1\u2013-1", "1 bis -1"),
        ("1\u20131\u2013-1", "1 bis 1 bis -1"),
        ("1\u20131\u2013\n1", "1 bis 1 bis 1"),
        ("1\u20131-\n1", "1 bis 1-1"),
        ("1\u20131\u2013\u2212\n1", "1 bis 1\u2013\u2212 1"),
    ],
)
def test_a_range_to_a_negative_number_over_a_line_break_reads_the_same_on_a_second_run(
    printed: str, said: str
) -> None:
    assert first_and_second_run(printed, "de") == (said, said)
