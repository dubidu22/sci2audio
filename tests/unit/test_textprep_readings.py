"""The readings module: what the built-in text steps read for a block's printed text (#1107,
#1110, #1111, #1112). Readings are checked here through the readings interface; the second-run tests
check the listening script through the runner."""
# ruff: noqa: RUF001 (the rows hold the signs the units and statistics steps read)

import ast
import re
from collections.abc import Callable, Iterator
from itertools import pairwise
from pathlib import Path

import pytest
from hypothesis import assume, example, given
from hypothesis import strategies as st

from sci2audio import textprep
from sci2audio.core import Block, BlockKind, Document
from sci2audio.testing import make_document
from sci2audio.textprep import (
    DEFAULT_SWITCHED_OFF,
    AbbreviationStep,
    NumbersStep,
    StatisticsStep,
    StepContext,
    UnitStep,
    readings,
    registry,
)
from sci2audio.textprep.placeholders import read_as_prose
from sci2audio.textprep.readings import (
    Reading,
    ReadingsError,
    ReadingsLoopError,
    Unread,
    read_in_place,
    readings_of,
    second_run,
    unread_spans,
    words_of,
)
from sci2audio.textprep.statistics import OPERATORS
from sci2audio.textprep.steps import Category

UNITS = Category.NUMBERS_AND_UNITS

# what the steps before and after these remove and these read a block without (#1515)
_MARKS = (
    Unread.FOOTNOTE_MARKS,
    Unread.HIDDEN_RUNS,
    Unread.AFFILIATION_MARKS,
    Unread.SUPERSCRIPT_CITATIONS,
    Unread.BACK_LINKS,
)


def _marked(document: Document, context: StepContext) -> bool:
    return any(unread_spans(kind, document, context) for kind in _MARKS)


# ---- the units step's readings, printed text -> (span, words) ---------------------------


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("It weighs 3.5 mg/kg here.", [(14, 19, "milligrams per kilogram")]),
        ("A 5-km race.", [(4, 6, "kilometre")]),
        ("It is 1 kg.", [(8, 10, "kilogram")]),
        ("It took 9kg.", [(9, 11, " kilograms")]),
        ("It is 2 m s⁻¹.", [(8, 13, "metres per second")]),
        ("There were 441K apps.", [(14, 15, " thousand")]),
        ("It is 10⁶M now.", [(9, 10, " M")]),
        ("It is 2 litres per m³.", [(19, 21, "cubic metre")]),
        ("It is 3 × 4 and 5 ≈ 6.", [(8, 9, "times"), (18, 19, "approximately")]),
        ("It took ~5 days.", [(8, 9, "about ")]),
        ("A 10x speedup.", [(4, 5, " times")]),
        ("The µ sign.", [(4, 5, "μ")]),
        ("The ratio 3:4 km/h", [(14, 18, "kilometres per hour")]),  # #565
        # nothing read: a label before the number, a variable, no number or "per" before it
        ("See Figure 2 A.", []),
        ("y = 2x + 1", []),
        ("The superm² rose.", []),
        # #617: a range from a label's number ends the labels, as its "to" does on a second
        # run; a panel letter glued after the range's end still belongs to the label
        ("See Fig. 2 – 5 km here.", [(15, 17, "kilometres")]),
        ("See Figures 2–3B.", []),
    ],
)
def test_english_units_readings(printed: str, said: list[tuple[int, int, str]]) -> None:
    assert readings_of("units", printed, "en") == tuple(
        Reading(start, end, words, UNITS) for start, end, words in said
    )


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("Es sind 2,5 km.", [(12, 14, "Kilometer")]),
        ("Es ist 1 kg schwer.", [(7, 8, "ein"), (9, 11, "Kilogramm")]),
        ("Die 1 %-Hürde.", [(4, 5, "Ein"), (5, 7, "-Prozent")]),
        ("Es sind 2 m s⁻².", [(10, 15, "Meter pro Quadratsekunde")]),
        ("Es kostet 3 Euro pro Std. Danach mehr.", [(21, 24, "Stunde")]),
        ("Wir zahlen je km.", [(14, 16, "Kilometer")]),
        ("Es ist 2,5x so groß.", [(10, 11, " mal")]),
        ("Es ist 3 × 4.", [(9, 10, "mal")]),
        # nothing read: a court's file number, a label before the number, no unit after "1"
        ("Az. 13 W 17/12", []),
        ("Kapitel 2,55 m", []),
        ("Nach 1 Stunde.", []),
    ],
)
def test_german_units_readings(printed: str, said: list[tuple[int, int, str]]) -> None:
    assert readings_of("units", printed, "de") == tuple(
        Reading(start, end, words, UNITS) for start, end, words in said
    )


# ---- the units step's edits are its readings --------------------------------------------

_TOKENS = st.sampled_from(
    ["1", "2", "3.5", "2,5", "10", "441", "1.234", "1/2", "10⁶", "0", "17/12", "m", "kg",
     "mg/kg", "m²", "m^2", "s⁻¹", "s2", "%", "°C", "°", "K", "M", "B", "x", "X", "×", "≈", "~",
     "∼", "µ", "µm", "Å", "per", "pro", "je", "a", "ein", "Figure", "Fig.", "Kapitel", "Az.",
     "W", "Std.", "Danach", "=", "+", "−", "-", "(", ")", ".", ",", "y", "the", "equals",
     "less than", "minus", "to the power of", "hoch", "out of", "gleich", "kleiner als"]
)  # fmt: skip
_GAPS = st.sampled_from(["", " ", " ", "  ", "-", "\n", "\u00a0", "\u202f"])


@st.composite
def _blocks(draw: st.DrawFn) -> tuple[str, str]:
    """A block's text in English or German, of the pieces the units rules look at."""
    pieces = draw(st.lists(st.tuples(_TOKENS | st.text("abAB1. ", max_size=3), _GAPS), max_size=12))
    return "".join(token + gap for token, gap in pieces), draw(st.sampled_from(["en", "de"]))


@given(_blocks())
def test_the_units_step_edits_are_its_readings(block: tuple[str, str]) -> None:
    text, language = block
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    context = StepContext(language)
    # the step reads the block as a second run does, without what the steps before it
    # remove; the readings answer for the printed text alone
    assume(read_as_prose(document.blocks[0], context) and not _marked(document, context))
    edits = UnitStep().find(document, context)
    assert [(e.span.start, e.span.end, e.replacement) for e in edits] == [
        (r.start, r.end, r.words) for r in readings_of("units", text, language)
    ]
    assert {r.category for r in readings_of("units", text, language)} <= {UnitStep.category}


# ---- the statistics step's readings, printed text -> (span, words) ----------------------

STATISTICS = StatisticsStep.category


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # comparisons read on their own, with the white space around them
        ("p < .05 here.", [(1, 4, " less than ")]),
        ("3x > 2", [(2, 5, " greater than ")]),
        (
            "x ≤ 3 and y ≥ 4",
            [(1, 4, " less than or equal to "), (11, 14, " greater than or equal to ")],
        ),
        ("μ ± 2", [(1, 4, " plus or minus ")]),
        ("e.g.=1", [(4, 5, " equals ")]),
        ("It was t(34) = 2.1.", [(8, 12, " of 34"), (12, 15, " equals ")]),
        (
            "χ²(1, N = 100) = 3.2",
            [(0, 2, "chi-square"), (2, 14, " of 1, N equals 100"), (14, 17, " equals ")],
        ),
        ("ηp² was .3", [(0, 3, "partial eta squared")]),
        ("OR = 2.1", [(0, 2, "odds ratio"), (2, 5, " equals ")]),
        # an interval's brackets left out, its comma read "to"
        (
            "95% CI [1.2, 3.4]",
            [(4, 6, "confidence interval"), (7, 8, ""), (11, 13, " to "), (16, 17, "")],
        ),
        ("A ⇒ B", [(1, 4, " implies ")]),
        ("an arrow => B", [(8, 12, " implies ")]),
        # nothing read: a sign glued between letters, an arrow named in prose, a plain "R2"
        ("a<b", []),
        ("where ⇒ marks", []),
        ("R2 rose", []),
    ],
)
def test_english_statistics_readings(printed: str, said: list[tuple[int, int, str]]) -> None:
    assert readings_of("statistics", printed, "en") == tuple(
        Reading(start, end, words, STATISTICS) for start, end, words in said
    )


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("p < 0,05 hier.", [(2, 3, "kleiner als")]),
        ("x ≠ 3", [(2, 3, "ungleich")]),
        ("Jh.=1", [(3, 4, " gleich ")]),
        ("Kapitel IV.=1", [(11, 12, " gleich ")]),
        ("t(34) = 2,1", [(1, 5, " mit 34 Freiheitsgraden"), (6, 7, "gleich")]),
        ("χ²(1) = 3", [(0, 2, "Chi-Quadrat"), (2, 5, " mit 1 Freiheitsgrad"), (6, 7, "gleich")]),
        ("R² = 0,5", [(0, 2, "R Quadrat"), (3, 4, "gleich")]),
        ("OR = 2", [(0, 2, "Odds Ratio"), (3, 4, "gleich")]),
        # an interval read whole, with its numbers
        ("95 %-KI [1,2; 3,4]", [(4, 7, " Konfidenzintervall"), (8, 18, "1 Komma 2 bis 3 Komma 4")]),
        (
            "KI [1; 2] und [3; 4]",
            [(0, 2, "Konfidenzintervall"), (3, 9, "1 bis 2"), (14, 20, "3 bis 4")],
        ),
        ("A ⇒ B", [(2, 3, "daraus folgt")]),
        # nothing read: a sign glued between letters
        ("a<b", []),
    ],
)
def test_german_statistics_readings(printed: str, said: list[tuple[int, int, str]]) -> None:
    assert readings_of("statistics", printed, "de") == tuple(
        Reading(start, end, words, STATISTICS) for start, end, words in said
    )


@pytest.mark.parametrize(
    ("language", "sign", "said"),
    [
        ("en", "<", "less than"),
        ("en", "≤", "less than or equal to"),
        ("en", "=", "equals"),
        ("en", "\u0338=", "not equal to"),
        ("en", "±", "plus or minus"),
        ("de", ">", "größer als"),
        ("de", "≥", "größer oder gleich"),
        ("de", "=", "gleich"),
        ("de", "±", "plus minus"),
    ],
)
def test_the_statistics_step_reads_its_signs_with_its_operator_words(
    language: str, sign: str, said: str
) -> None:
    assert words_of("statistics", language).signs[sign] == said


@pytest.mark.parametrize("language", ["en", "de"])
def test_each_sign_and_arrow_reads_its_words_between_two_operands(language: str) -> None:
    said = words_of("statistics", language)
    for sign, words in {**said.signs, **said.arrows}.items():
        printed = f"A {sign} B" if sign in said.arrows else f"x {sign} 1"
        found = readings_of("statistics", printed, language)
        assert [r.words.strip() for r in found] == [words], sign


def test_the_statistics_step_names_what_it_reads_by_name() -> None:
    english, german = words_of("statistics", "en"), words_of("statistics", "de")
    assert english.arrows == {"⇒": "implies", "⇐": "is implied by", "⇔": "if and only if"}
    assert german.arrows == {"⇒": "daraus folgt", "⇐": "folgt aus", "⇔": "genau dann, wenn"}
    assert {"R squared", "partial eta squared", "chi-square"} <= english.squared
    assert {"confidence interval", "confidence intervals", "odds ratio"} <= english.names
    assert english.squared <= english.names
    assert {"R Quadrat", "partielles Eta-Quadrat", "Chi-Quadrat"} <= german.squared
    assert {"Odds Ratio", "Konfidenzintervall"} <= german.names
    assert german.squared <= german.names


_STATISTICS_TOKENS = st.sampled_from(
    ["p", "t", "F", "r", "R", "x", "y", "A", "B", "N", "OR", "CI", "CIs", "KI", "R2", "R²",
     "η²", "ηp²", "ω²", "χ²", "χ2", "(34)", "(2, 57)", "(1, N = 100)", "(1; 2)", "[1, 3]",
     "[1,2; 3,4]", "[−1, 2]", "95%", "95 %-", ".05", "0,05", "2.1", "1", "<", ">", "=", "≤",
     "≥", "≠", "\u0338=", "±", "∓", "≪", "⇒", "⇐", "⇔", "=>", "<=>", "=⇒", "⇐=", "==>", "¬",
     "−", "-", "and", "und", "or", "oder", "where", "The", "e.g.", "Jh.", "z. B.", "Uhr",
     "13:30", "https://x.org", "<i>", "×", "~", "3x"]
)  # fmt: skip


@st.composite
def _statistics_blocks(draw: st.DrawFn) -> tuple[str, str]:
    """A block's text in English or German, of the pieces the statistics rules look at."""
    tokens = _STATISTICS_TOKENS | st.text("aA1.,;( )", max_size=3)
    pieces = draw(st.lists(st.tuples(tokens, _GAPS), max_size=14))
    return "".join(token + gap for token, gap in pieces), draw(st.sampled_from(["en", "de"]))


def test_only_the_document_can_see_the_removed_operand() -> None:
    text = "∓[1, 3]"
    doc = make_document([(BlockKind.PARAGRAPH, text)], "en")
    assert list(StatisticsStep().find(doc, StepContext("en"))) == []
    assert [(r.start, r.end, r.words) for r in readings_of("statistics", text, "en")] == [
        (0, 1, "minus or plus ")
    ]


@given(_statistics_blocks())
@example(("∓[1, 3]", "en"))
@example(("p ∓[1, 3]", "en"))  # #2934
@example(("<https://x.org ⇒p", "en"))  # #2860
@example(("≤https://x.org<=>", "en"))  # #2860
@example(("< https://x.org(2, 57)", "en"))  # #2860
def test_the_statistics_step_edits_are_its_readings(block: tuple[str, str]) -> None:
    text, language = block
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    context = StepContext(language)
    # as for the units step: the readings answer for the printed text alone
    assume(read_as_prose(document.blocks[0], context) and not _marked(document, context))
    edits = StatisticsStep().find(document, context)
    found = readings_of("statistics", text, language)
    # Only the document can look past a removed citation or link (#2792).
    # Still compare every unrelated reading in the same block (#2805).
    kept = second_run("statistics", document, context).block(0).through("operands").kept
    affected = {len(text[: a + 1].rstrip()) for a, b in pairwise(kept) if text[a + 1 : b].strip()}

    def comparable(start: int, end: int) -> bool:
        # a sign may take the space before or after it ("p ∓[1, 3]", #2934)
        sign = text[start:end]
        return start + len(sign.rstrip()) not in affected or sign.strip() not in OPERATORS

    assert [
        (e.span.start, e.span.end, e.replacement)
        for e in edits
        if comparable(e.span.start, e.span.end)
    ] == [(r.start, r.end, r.words) for r in found if comparable(r.start, r.end)]
    assert {r.category for r in found} <= {StatisticsStep.category}


# ---- the abbreviations step's readings, printed text -> (span, words) -------------------

ABBREVIATIONS = AbbreviationStep.category


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("See Fig. 3 here.", [(4, 8, "Figure")]),
        ("It holds, e.g. here.", [(10, 14, "for example")]),
        ("See eq.(1) now.", [(4, 7, "equation ")]),  # glued: a space after the reading
        # the full stop is read with it, or stays where the sentence ends (D-115)
        ("It is approx. 5 m.", [(6, 13, "approximately")]),
        ("It is approx. Then more.", [(6, 12, "approximately")]),
        ("No abbreviation here.", []),
    ],
)
def test_english_abbreviation_readings(printed: str, said: list[tuple[int, int, str]]) -> None:
    assert readings_of("abbreviations", printed, "en") == tuple(
        Reading(start, end, words, ABBREVIATIONS) for start, end, words in said
    )


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("Siehe Kap. 3 hier.", [(6, 10, "Kapitel")]),
        ("Das gilt z. B. hier.", [(9, 14, "zum Beispiel")]),
        ("i. V. m. 2. Alternative", [(0, 8, "in Verbindung mit")]),
        ("Äpfel, Birnen usw. und mehr.", [(14, 18, "und so weiter")]),
        ("Äpfel, Birnen usw. Dann mehr.", [(14, 17, "und so weiter")]),  # the stop ends it
        ("Kein Kürzel hier.", []),
    ],
)
def test_german_abbreviation_readings(printed: str, said: list[tuple[int, int, str]]) -> None:
    assert readings_of("abbreviations", printed, "de") == tuple(
        Reading(start, end, words, ABBREVIATIONS) for start, end, words in said
    )


_ABBREVIATION_TOKENS = st.sampled_from(
    ["Fig.", "Figs.", "e.g.", "i.e.", "eq.", "approx.", "resp.", "etc.", "et al.", "vs.",
     "Kap.", "z. B.", "z.B.", "usw.", "bzw.", "i. V. m.", "Abs.", "S.", "Nr.", "Dr.", "Then",
     "Dann", "and", "und", "3", "2.", "(1)", "(", ")", ".", ",", "https://x.org/a", "a"]
)  # fmt: skip


@st.composite
def _abbreviation_blocks(draw: st.DrawFn) -> tuple[str, str]:
    """A block's text in English or German, of the pieces the abbreviation rules look at."""
    pieces = draw(st.lists(st.tuples(_ABBREVIATION_TOKENS, _GAPS), max_size=12))
    return "".join(token + gap for token, gap in pieces), draw(st.sampled_from(["en", "de"]))


@given(_abbreviation_blocks())
def test_the_abbreviations_step_edits_are_its_readings(block: tuple[str, str]) -> None:
    text, language = block
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    context = StepContext(language)
    # as for the units step: the readings answer for the printed text alone
    assume(read_as_prose(document.blocks[0], context) and not _marked(document, context))
    edits = AbbreviationStep().find(document, context)
    found = readings_of("abbreviations", text, language)
    assert [(e.span.start, e.span.end, e.replacement) for e in edits] == [
        (r.start, r.end, r.words) for r in found
    ]
    assert {r.category for r in found} <= {AbbreviationStep.category}


def test_the_links_step_asks_the_abbreviations_step_through_the_readings() -> None:
    """#1116: the abbreviations step's readings ask the links step for what it removes, and
    the links step asks whether an abbreviation reads its full stop of the step's readings
    with every link still in the text, which ask nothing: no step asks another past the
    readings, and no question asks itself."""
    source = Path(textprep.__file__).parent
    callers = sorted(
        path.name
        for path in source.glob("*.py")
        if re.search(r"\breads_full_stop\(", path.read_text(encoding="utf-8"))
    )
    assert callers == []
    asks = readings.dependencies()
    assert asks["abbreviations"] == ()
    assert asks[readings.BEFORE_LINKS] == ()
    assert readings.BEFORE_CITATIONS in asks["statistics"]
    asked = readings.questions()
    assert asked["links"] == (readings.BEFORE_LINKS,)
    assert "links" in asked["abbreviations"]
    assert asked[readings.BEFORE_LINKS] == ()


def test_the_full_stop_before_a_link_is_asked_along_the_readings_chain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#1116: finding the abbreviations step's readings asks where the links step removes
    text after "Fig.", and the links step's rules ask, while they are found, whether "Fig."
    reads its full stop: every question along one chain the loop guard sees."""
    real = readings._finders()[readings.BEFORE_LINKS]
    chains: list[tuple[str, ...]] = []

    def recording(text: str, language: str) -> tuple[Reading, ...]:
        chains.append(tuple(readings._asking()))
        return tuple(real.read(text, language))

    monkeypatch.setitem(readings._finders(), readings.BEFORE_LINKS, readings.Finder(recording))
    readings._read.cache_clear()
    readings._links.cache_clear()
    try:
        readings_of("abbreviations", "See Fig. https://x.org/a. Then more.", "en")
    finally:
        readings._read.cache_clear()
        readings._links.cache_clear()
    assert chains == [("abbreviations", "links", readings.BEFORE_LINKS)]


@pytest.mark.parametrize(
    ("language", "text", "full", "before"),
    [
        # "Kap." before a link reads as before what follows it (#253); with the link still
        # there, a lower-case "https" follows, after which "Kap." is no label's
        (
            "de",
            "Siehe Kap. https://x.org/a (ebd.) hier.",
            [(6, 10, "Kapitel"), (28, 32, "ebenda")],
            [(28, 32, "ebenda")],
        ),
        # with no link after it, the two read alike
        ("en", "It holds, e.g. here.", [(10, 14, "for example")], [(10, 14, "for example")]),
        # nor does it look past a citation: "S. [12] 2021" is "Seite 2021" only once it goes
        ("de", "Zwischen S. [12] 2021) und ca. 5 kg.", [(9, 11, "Seite"), (27, 30, "zirka")],
         [(27, 30, "zirka")]),
    ],
)  # fmt: skip
def test_the_abbreviations_before_links_look_past_no_removal(
    language: str,
    text: str,
    full: list[tuple[int, int, str]],
    before: list[tuple[int, int, str]],
) -> None:
    """What the links step asks (#1116): the step's readings judged on the printed text
    alone, every link and citation still in it; its own readings look past both."""
    assert [(r.start, r.end, r.words) for r in readings_of("abbreviations", text, language)] == (
        full
    )
    found = readings_of(readings.BEFORE_LINKS, text, language)
    assert [(r.start, r.end, r.words) for r in found] == before
    assert {r.category for r in found} <= {AbbreviationStep.category}


def test_the_citation_rules_hear_the_abbreviations_with_the_citations_still_there() -> None:
    """#405: an abbreviation before a removed citation is read as before what follows the
    citation, so the step's readings ask where citations go; where they go is decided with
    the readings that leave every citation in the text, which the statistics step asks too,
    as the citation guess asks it."""
    text = "Zwischen S. [12] 2021) und ca. 5 kg."
    full = readings_of("abbreviations", text, "de")
    before = readings_of(readings.BEFORE_CITATIONS, text, "de")
    assert [(r.start, r.end, r.words) for r in full] == [(9, 11, "Seite"), (27, 30, "zirka")]
    assert [(r.start, r.end, r.words) for r in before] == [(27, 30, "zirka")]
    asked = readings.questions()
    assert "citation guess" in asked["abbreviations"]
    assert asked[readings.BEFORE_CITATIONS] == ("links",)
    assert readings.BEFORE_CITATIONS in asked["citation guess"]
    assert "abbreviations" not in (*asked["citation guess"], *asked["statistics"])


# ---- the numbers step's readings and words (#1114) --------------------------------------

_NUMBER_TOKENS = st.sampled_from(
    ["1", "2", "3", "17", "20", "1234", "2019", "3.5", "2,5", "2.50", "1/2", "17/20", "3:1",
     "10⁶", "10^-4", "x²", "−", "-", "–", "×", "x", "=", "<", "⇒", "IV", "III", "Kapitel",
     "Section", "1999-02-01", "3.", "Mai", "May", "am", "the", "in", "participants", "Proben",
     "km", "%", "(", ")", ".", ",", "a", "ein"]
)  # fmt: skip


@st.composite
def _number_blocks(draw: st.DrawFn) -> tuple[str, str]:
    """A block's text in English or German, of the pieces the number rules look at."""
    pieces = draw(st.lists(st.tuples(_NUMBER_TOKENS, _GAPS), max_size=12))
    return "".join(token + gap for token, gap in pieces), draw(st.sampled_from(["en", "de"]))


@given(_number_blocks())
def test_the_numbers_step_edits_are_its_readings(block: tuple[str, str]) -> None:
    text, language = block
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    context = StepContext(language)
    # as for the units step: the readings answer for the printed text alone
    assume(read_as_prose(document.blocks[0], context) and not _marked(document, context))
    edits = NumbersStep().find(document, context)
    found = readings_of("numbers", text, language)
    assert [(e.span.start, e.span.end, e.replacement) for e in edits] == [
        (r.start, r.end, r.words) for r in found
    ]
    assert {r.category for r in found} <= {NumbersStep.category}


def test_the_numbers_step_names_the_words_the_cutter_keeps_whole() -> None:
    english, german = words_of("numbers", "en"), words_of("numbers", "de")
    assert english.signs["/"] == "out of"  # "17/20" is "17 out of 20"
    assert {"to the power of", "to the power of minus"} <= english.joined
    assert english.months[:2] == ("January", "February")
    assert {"hoch minus", "ein Drittel"} <= german.joined
    assert german.months[:2] == ("Januar", "Februar")


def test_the_cutter_imports_no_step_table_inside_a_function() -> None:
    """#1114: the cutter learns every reading it must keep whole from the readings module."""
    source = (Path(textprep.__file__).parent / "utterances.py").read_text(encoding="utf-8")
    assert not re.findall(
        r"^[ \t]+(?:from sci2audio\.textprep\S* import|import sci2audio)", source, re.M
    )


# ---- the readings table ----------------------------------------------------------------


def test_a_step_follows_the_words_another_step_says(monkeypatch: pytest.MonkeyPatch) -> None:
    """#1113: no step holds a copy of another's words. Were the statistics step to read "="
    as "is", the numbers step would count a number before "is" as it counts one before
    "equals" ("1,234 equals A"), and the units step would take "is" as the sign before "2x"."""
    from sci2audio.textprep import numbers, units

    real = readings._finders()["statistics"]
    said = real.words("en")
    double = readings.Finder(
        real.read,
        real.asks,
        words=lambda language: readings.Words(
            signs={**said.signs, "=": "is"}, arrows=said.arrows, names=said.names
        ),
    )
    caches = (numbers._before_equals, units._said_operators_en, units._compiled)

    def cleared() -> None:
        for cached in caches:
            cached.cache_clear()
        readings._read.cache_clear()

    assert "1,234" in render_numbers("We set 1234 equals A.")
    assert "1,234" not in render_numbers("We set 1234 is A.")
    cleared()
    monkeypatch.setitem(readings._finders(), "statistics", double)
    try:
        assert "1,234" in render_numbers("We set 1234 is A.")
    finally:
        monkeypatch.undo()
        cleared()


def test_the_units_step_follows_the_numbers_steps_words(monkeypatch: pytest.MonkeyPatch) -> None:
    """#1193: "minus 3x" is the reading of a minus sign before "3x", so its x is a variable
    (#997). Were the numbers step to read a minus sign "negative", "negative 3x" would be."""
    from sci2audio.textprep import units

    real = readings._finders()["numbers"]
    said = real.words("en")
    double = readings.Finder(
        real.read,
        real.asks,
        words=lambda language: readings.Words(
            signs={**said.signs, "\u2212": "negative"}, joined=said.joined, months=said.months
        ),
    )
    caches = (units._minus_said_en, units._plus_or_before_en, units._minus_said_after_en)

    def cleared() -> None:
        for cached in caches:
            cached.cache_clear()
        readings._read.cache_clear()

    def times(text: str) -> bool:
        return any(r.words.strip() == "times" for r in readings_of("units", text, "en"))

    assert not times("So it is minus 3x here.")
    assert times("So it is negative 3x here.")
    cleared()
    monkeypatch.setitem(readings._finders(), "numbers", double)
    try:
        assert not times("So it is negative 3x here.")
        assert times("So it is minus 3x here.")
    finally:
        monkeypatch.undo()
        cleared()


def render_numbers(text: str) -> str:
    """The text with the English numbers step's candidates applied, as one run reads it."""
    from sci2audio.textprep.numbers import find_numbers

    for found in sorted(find_numbers(text), key=lambda c: c.start, reverse=True):
        text = text[: found.start] + found.replacement + text[found.end :]
    return text


def test_no_step_readings_ask_in_a_loop() -> None:
    asks = readings.dependencies()
    assert all(set(needed) <= set(asks) for needed in asks.values())

    def walk(step: str, path: tuple[str, ...]) -> None:
        assert step not in path, " → ".join((*path, step))
        for needed in asks[step]:
            walk(needed, (*path, step))

    for step in asks:
        walk(step, ())


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("d.h.https://a.org/x\u00b4z.B. = 3 und S.https://a.org/x 12.", "de"),
        ("Jh.\u21d21 und ca.= 3 (M\u00fcller, 2019)", "de"),
        ("i.e.https://a.org/x e.g. = 3 and cf.= 3 (Smith, 2019)", "en"),
    ],
)
def test_every_finder_names_what_it_asks(text: str, language: str) -> None:
    # a question its entry does not name is refused only once the text leads the finder to
    # it (an abbreviation glued before a link or "=", #2122): each finder is asked first and
    # under each question that names it, so the gap fails here, not in the nightly property
    asked = readings.questions()
    for name in readings._finders():
        askers = [asker for asker, names in asked.items() if name in names]
        for chain in ([], *([asker] for asker in askers)):
            readings._read.cache_clear()
            readings._asking().extend(chain)
            try:
                readings_of(name, text, language)
            finally:
                del readings._asking()[: len(chain)]
    readings._read.cache_clear()


@pytest.mark.parametrize(
    "lender",
    [
        pytest.param(UnitStep, id="units: the tilde of tildes_read_after"),
        pytest.param(StatisticsStep, id="statistics: the arrow of _arrows_read_after_dates"),
        pytest.param(UnitStep, id="units: the x of _xs_read_after_dates"),
        pytest.param(UnitStep, id="units: the x of _xs_read_after_fractions"),
        pytest.param(UnitStep, id="units: the x of _xs_read_after_powers"),
        pytest.param(UnitStep, id="units: the unit of _units_after_ratios"),
    ],
)
def test_a_step_borrows_another_steps_reading_only_under_one_switch(lender) -> None:
    # the numbers step proposes these steps' words as its own edits, which is sound only while
    # one category switch keeps or drops both (#1297)
    assert NumbersStep.category is lender.category, (
        f"the numbers step proposes a reading of {lender.__name__}; with two switches it may "
        "not borrow it: see 'A step that proposes another step's reading' in "
        "sci2audio/textprep/readings.py"
    )


@pytest.fixture
def table(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., None]]:
    """Adds fake steps to the readings table, with nothing cached before or after."""

    def add(step: str, read: Callable[[str, str], tuple[Reading, ...]], asks=()) -> None:
        monkeypatch.setitem(readings._finders(), step, readings.Finder(read, tuple(asks)))

    readings._read.cache_clear()
    yield add
    readings._read.cache_clear()


def test_a_loop_between_readings_is_refused_naming_the_steps(table) -> None:
    table("first", lambda text, language: readings_of("second", text, language), ["second"])
    table("second", lambda text, language: readings_of("first", text, language), ["first"])
    with pytest.raises(ReadingsLoopError) as refused:
        readings_of("first", "5 kg", "en")
    assert refused.value.steps == ("first", "second", "first")
    assert "first → second → first" in str(refused.value)


def test_readings_ask_only_the_steps_their_entry_names(table) -> None:
    table("asking", lambda text, language: readings_of("units", text, language))
    with pytest.raises(ReadingsError, match=r"asking.*units"):
        readings_of("asking", "5 kg", "en")


def test_a_repeated_question_is_answered_from_the_cache(table) -> None:
    asked: list[tuple[str, str]] = []

    def counted(text: str, language: str) -> tuple[Reading, ...]:
        asked.append((text, language))
        return (Reading(0, 1, "five", UNITS),)

    table("counted", counted)
    first = readings_of("counted", "5 kg", "en")
    assert readings_of("counted", "5 kg", "en") == first
    assert asked == [("5 kg", "en")]
    readings_of("counted", "5 kg", "de")
    readings_of("counted", "6 kg", "en")
    assert asked == [("5 kg", "en"), ("5 kg", "de"), ("6 kg", "en")]


# ---- a block read in place by the inline steps ------------------------------------------


def test_no_text_step_imports_the_runner_or_the_registry() -> None:
    """#1117: a step that needs the built-in set's reading of a text asks the readings module
    and never runs the set itself, from inside a function or otherwise."""
    forbidden = {"sci2audio.textprep.runner", "sci2audio.textprep.registry"}
    modules = {
        cls.__module__
        for step in registry.BUILT_IN_STEPS
        for cls in type(step).__mro__
        if cls.__module__.startswith("sci2audio.textprep.")
    }
    assert "sci2audio.textprep.placeholders" in modules
    found: dict[str, set[str]] = {}
    for module in sorted(modules):
        path = Path(textprep.__file__).parent / (module.rsplit(".", 1)[1] + ".py")
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names = {alias.name for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = {node.module, *(f"{node.module}.{alias.name}" for alias in node.names)}
            else:
                continue
            if names & forbidden:
                found.setdefault(module, set()).update(names & forbidden)
    assert found == {}


@pytest.mark.parametrize(
    ("label", "after", "off", "read_as"),
    [
        ("Abb. 3,1", ": Verlauf.", (), "Abbildung 3 Komma 1"),
        ("Abbildung 1.2-1.4", ": Verlauf.", (), "Abbildung 1 Punkt 2 bis 1 Punkt 4"),
        ("Abbildung 1.2-1.4", ": Verlauf.", (UNITS,), "Abbildung 1.2-1.4"),
        # read in the caption's context: a fraction before ":" stays as printed (#368)
        ("Abb. 3/4", ": Verlauf der Werte.", (), "Abbildung 3/4"),
        ("Abb. 3/4", " Verlauf der Werte.", (), "Abbildung 3 und 4"),
    ],
)
def test_a_caption_s_label_is_read_in_place_with_the_job_s_switches(
    label: str, after: str, off: tuple[Category, ...], read_as: str
) -> None:
    caption = Block(BlockKind.CAPTION, label + after, describes=0, label=label)
    document = make_document([Block(BlockKind.FIGURE, "0 1"), caption], "de")
    context = StepContext("de", switched_off=frozenset({*DEFAULT_SWITCHED_OFF, *off}))
    assert read_in_place(document, context, [(caption, label)]) == [read_as]


@pytest.mark.parametrize(
    ("text", "printed_if_left_out", "read_as"),
    [
        ("Fig. 2 at 37 °C (Smith, 2019)", True, "Figure 2 at 37 degrees Celsius"),
        ("https://x.org", True, "https://x.org"),
        ("https://x.org", False, ""),
        ("[3], [4]", False, ""),
    ],
)
def test_a_free_text_is_read_in_place_as_a_paragraph(
    text: str, printed_if_left_out: bool, read_as: str
) -> None:
    document: Document = make_document([(BlockKind.FIGURE, "")])
    wanted = [(Block(BlockKind.PARAGRAPH, text), text)]
    context = StepContext("en", switched_off=DEFAULT_SWITCHED_OFF)
    assert read_in_place(document, context, wanted, printed_if_left_out=printed_if_left_out) == [
        read_as
    ]
    assert read_in_place(document, context, []) == []


# a plain "m" after a number: the units rule reads metres; option "b" reads it as printed
# (#1655), written slanted (#1772)
MEASURED = "Here x = 2 m Mean Error (MME) holds."
AS_PRINTED = "2 \U0001d45a Mean Error"


def _choice_of(document: Document, block: int) -> tuple[str, str]:
    """The choice of "b" for the one doubt of the units step in `block`."""
    findings = UnitStep().examine(document, StepContext("en"))
    (doubt,) = (doubt for doubt in findings.doubts if doubt.span.block == block)
    return (doubt.id, "b")


@pytest.mark.parametrize("position", [0, 1, 2])
def test_a_block_is_read_in_place_with_the_choices_of_its_own_spots(position: int) -> None:
    """#1758: a doubt's id names its block in the paper; the small document numbers the
    blocks it holds from 0, so each choice is moved to its block's place there."""
    texts = ["Intro", "More"]
    texts.insert(position, MEASURED)
    document = make_document([(BlockKind.PARAGRAPH, text) for text in texts])
    context = StepContext("en", choices=(_choice_of(document, position),))
    block = document.blocks[position]
    assert read_in_place(document, context, [(block, "2 m Mean Error")]) == [AS_PRINTED]
    assert read_in_place(document, StepContext("en"), [(block, "2 m Mean Error")]) == [
        "2 metres Mean Error"
    ]


def test_a_choice_of_a_block_not_read_in_place_reaches_no_block_read_there() -> None:
    """#1758: block 1 stands first in the small document; block 0's choice is not its."""
    document = make_document([(BlockKind.PARAGRAPH, MEASURED)] * 2)
    context = StepContext("en", choices=(_choice_of(document, 0),))
    assert read_in_place(document, context, [(document.blocks[1], "2 m Mean Error")]) == [
        "2 metres Mean Error"
    ]
    assert read_in_place(
        document, context, [(block, "2 m Mean Error") for block in document.blocks]
    ) == [AS_PRINTED, "2 metres Mean Error"]
