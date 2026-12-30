# ruff: noqa: RUF001  (dashes and quotes are meant as papers print them)
"""German links and citations (#101): the links and citations steps' German rows."""

from collections.abc import Callable

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from linear_time import assert_linear, assert_near

from sci2audio.core import Block, BlockKind, Document, apply_edits
from sci2audio.testing import check_text_step, make_document, rebuilt_from_script
from sci2audio.textprep import CitationStep, LinkStep, StepContext, run_steps, spoken_text
from sci2audio.textprep.citations import WORDS as CITATION_WORDS
from sci2audio.textprep.links import WORDS as LINK_WORDS

DE = StepContext("de")
LINKS = LinkStep()
CITATIONS = CitationStep()


def read(step: LinkStep | CitationStep, text: str) -> str:
    document = make_document([(BlockKind.PARAGRAPH, text)], "de")
    return spoken_text(apply_edits(document, step.find(document, DE)))


def read_all(text: str) -> str:
    """The whole chain of built-in steps, as a German job runs it."""
    document = make_document([(BlockKind.PARAGRAPH, text)], "de")
    return spoken_text(run_steps(document, DE, strict=True).script())


def test_both_steps_have_a_german_row_and_english_stays_as_it_was() -> None:
    assert set(LINK_WORDS) == set(CITATION_WORDS) == {"en", "de"}
    assert "de" in LINKS.languages
    assert "de" in CITATIONS.languages
    english = LINK_WORDS["en"]
    assert english.access == ()  # English has no access-note words: unchanged (#101)
    assert "also" in english.fillers
    assert "for" in english.purposes
    assert CITATION_WORDS["en"].name_leads is None  # English names are not checked so


# ---- links -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # 4. a preposition before it goes, so the verb at the end still reads
        ("Die Daten sind unter https://x.org/d verfügbar.", "Die Daten sind verfügbar."),
        ("Ein Prototyp ist auf https://x.org abrufbar.", "Ein Prototyp ist abrufbar."),
        # 2. a label that starts the sentence takes the sentence
        ("Kontakt: a.muster@uni-beispiel.de. Danach mehr.", "Danach mehr."),
        ("Quellcode: https://github.com/a/b. Danach mehr.", "Danach mehr."),
        # a pointer sentence goes whole
        ("Siehe https://x.org für Details. Dann mehr.", "Dann mehr."),
        ("Siehe auch https://x.org/a zum Code. Dann mehr.", "Dann mehr."),
        ("Vgl. https://x.org. Dann mehr.", "Dann mehr."),
        # 1. a bracket of the link and lead words goes whole
        ("Die Daten (frei verfügbar unter https://x.org/d) sind neu.", "Die Daten sind neu."),
        ("Wir nutzen OpenWPM (https://github.com/mozilla/OpenWPM).", "Wir nutzen OpenWPM."),
        # links joined by "und", "oder", "sowie" are one run
        ("Mehr unter https://x.org/a und https://x.org/b.", "Mehr."),
        ("Die Seiten https://a.org sowie https://b.org zeigen es.", "Die Seiten zeigen es."),
        # an abbreviation's full stop before a link ends no sentence; two words before it go
        ("Die Daten liegen z. B. unter https://x.org. Dann mehr.", "Die Daten liegen. Dann mehr."),
        (
            "Daten finden sich u. a. unter https://x.org. Dann mehr.",
            "Daten finden sich unter anderem. Dann mehr.",
        ),
        ("Das gilt ggf. https://x.org. Dann mehr.", "Das gilt gegebenenfalls. Dann mehr."),
        ("Siehe z. B. https://x.org. Dann mehr.", "Dann mehr."),
        # "bzw." joins links and goes before one
        (
            "Code liegt bei GitHub bzw. https://x.org. Dann mehr.",
            "Code liegt bei GitHub. Dann mehr.",
        ),
        ("Mehr bei https://a.org bzw. https://b.org.", "Mehr."),
        ("Die Daten bzw. https://x.org sind neu.", "Die Daten sind neu."),
        # a join word left with nothing after it goes too
        (
            "Das ist Praxis (vgl. Suchmaschinen und z. B. https://archive.org/). Dennoch nicht.",
            "Das ist Praxis (vergleiche Suchmaschinen). Dennoch nicht.",
        ),
    ],
)
def test_german_link_repairs(printed: str, said: str) -> None:
    assert read_all(printed) == said


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        (
            "Der Bericht https://x.org/r (abgerufen am 12.03.2020) zeigt es.",
            "Der Bericht zeigt es.",
        ),
        (
            "Der Bericht (https://x.org/r, abgerufen am 12.03.2020) zeigt es.",
            "Der Bericht zeigt es.",
        ),
        ("Die Seite https://x.org/r [letzter Zugriff: 1.2.2019] zeigt es.", "Die Seite zeigt es."),
        ("Die Seite https://x.org/r (Stand: Mai 2017) zeigt es.", "Die Seite zeigt es."),
        ("Mehr dazu unter https://x.org/r, Zugriff am 3. Mai 2017.", "Mehr dazu."),
        ("Die Seite https://x.org/r (Abruf: 3.5.2017) zeigt es.", "Die Seite zeigt es."),
        # a note set off by commas takes its closing comma too
        ("Die Seite https://x.org/r, abgerufen am 3.5.2017, zeigt es.", "Die Seite zeigt es."),
        # a bracket that is no access note stays
        ("Die Seite https://x.org/r (2017) zeigt es.", "Die Seite (2017) zeigt es."),
        (
            "Die Seite https://x.org/r (Stand der Technik) zeigt es.",
            "Die Seite (Stand der Technik) zeigt es.",
        ),
    ],
)
def test_an_access_note_after_a_link_goes_with_it(printed: str, said: str) -> None:
    assert read_all(printed) == said


def test_the_reason_names_the_link_without_its_access_note() -> None:
    text = "Der Bericht https://x.org/r (abgerufen am 12.03.2020) zeigt es."
    document = make_document([(BlockKind.PARAGRAPH, text)], "de")
    [edit] = LINKS.find(document, DE)
    assert edit.reason == (
        'URL "https://x.org/r" is not read; the access note after it goes too (TP-07)'
    )


@pytest.mark.parametrize(
    "text",
    [
        "4 https://blog.example.org/bericht/",
        "7 z.B. https://securityheaders.io/",
        "8 Siehe https://x.org und https://y.org.",
        "9 https://x.org/a, abgerufen am 3.5.2017",
        "9 Korrespondenz: a@b.de",  # a label that goes with the link (#2045)
    ],
)
def test_a_footnote_of_its_mark_lead_words_and_links_reads_nothing(text: str) -> None:
    document = make_document([Block(BlockKind.FOOTNOTE, text, label=text.split()[0])], "de")
    assert spoken_text(apply_edits(document, LINKS.find(document, DE))) == ""


def test_a_url_cut_at_a_line_end_leaves_a_german_sentence_word() -> None:
    assert read(LINKS, "Die Daten liegen auf https://x.org/\nund werden gepflegt.") == (
        "Die Daten liegen und werden gepflegt."
    )
    assert read(LINKS, "Die URL https://x.org/\ndaten.html ist neu.") == "Die URL ist neu."


# ---- citations ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # an aside goes
        ("Das gilt (Müller & Schmidt, 2019).", "Das gilt."),
        ("Das gilt (Müller und Schmidt 2019, Kap. 3).", "Das gilt."),
        ("Das gilt (vgl. Müller u. a. 2019, S. 12).", "Das gilt."),
        ("Das gilt (siehe Müller, 2019, S. 8–10).", "Das gilt."),
        ("Das gilt (Müller et al., 2019; Schmidt 2020, S. 8 f.).", "Das gilt."),
        ("Das gilt (vgl. auch Müller u. a., 2019a, b; Schmidt & Weber, 2020).", "Das gilt."),
        ("Das gilt (Müller, o. J.) sicher.", "Das gilt sicher."),
        ("Das gilt (Müller im Druck) sicher.", "Das gilt sicher."),
        ("Das gilt (Müller, 2019, Rn. 12).", "Das gilt."),
        ("Das gilt [3, 5].", "Das gilt."),
        # a narrative citation keeps its names
        ("Wie Müller (2019) zeigt, gilt es.", "Wie Müller zeigt, gilt es."),
        ("Müller u. a. (2019) zeigen es.", "Müller und andere zeigen es."),
        ("Laut Anna Müller (2019) gilt es.", "Laut Anna Müller gilt es."),
        ("Die Studie von Müller (2019) zeigt es.", "Die Studie von Müller zeigt es."),
        ("Dies zeigen Müller und Schmidt (2019).", "Dies zeigen Müller und Schmidt."),
        # a numeric citation the sentence needs is read with the German words
        ("Wie in [12] gezeigt, gilt das.", "Wie in Quelle 12 gezeigt, gilt das."),
        ("Siehe auch [2–6].", "Siehe auch Quellen 2 bis 6."),
        ("Nach [3, 5] gilt das.", "Nach Quellen 3 und 5 gilt das."),
        ("[12] zeigt das.", "Quelle 12 zeigt das."),
        ("Laut Quelle [4] gilt das.", "Laut Quelle 4 gilt das."),
        # #455 (D-719): a reprint year, authors joined by a slash, a Roman page, a capital
        # author before a page
        ("Das gilt (Heydorn 1974/2004, S. 273).", "Das gilt."),
        ("Das gilt (Heydorn 1968/2004).", "Das gilt."),
        ("Das gilt (Heydorn/Koneffke 1969).", "Das gilt."),
        ("Das gilt (Müller/Schmidt/Weber 2019, S. 3).", "Das gilt."),
        ("Das gilt (Hauff 1987, S. XV).", "Das gilt."),
        ("Das gilt (Hauff 1987, S. iv–vi).", "Das gilt."),
        ("Das gilt (WBGU 2011, S. 1).", "Das gilt."),
        ("Wie Heydorn (1968/2004) zeigt, gilt es.", "Wie Heydorn zeigt, gilt es."),
        # #483: a surname that is also a noun still cites, and so does a season's word as
        # soon as anything else shows a citation: a comma, a second author, "et al.", a lead
        # word, a page, a letter after the year or another citation in the bracket
        ("Das gilt (Koch 2019).", "Das gilt."),
        ("Das gilt (Wagner 2020).", "Das gilt."),
        ("Das gilt (Sommer, 2019).", "Das gilt."),
        ("Das gilt (Sommer und Koch 2019).", "Das gilt."),
        ("Das gilt (Sommer et al. 2019).", "Das gilt."),
        ("Das gilt (Winter u. a. 2019).", "Das gilt."),
        ("Das gilt (vgl. Sommer 2019).", "Das gilt."),
        ("Das gilt (Herbst 2019, S. 3).", "Das gilt."),
        ("Das gilt (Sommer 2019a).", "Das gilt."),
        ("Das gilt (Sommer 2019; Koch 2020).", "Das gilt."),
        ("Das gilt (Koch 2020; Sommer 2019).", "Das gilt."),
        # #595: a name among period words, or a period word with a locator, still cites
        ("Das gilt (Stand und Koch 2019).", "Das gilt."),
        ("Das gilt (Sommer/Winter 2019, S. 3).", "Das gilt."),
        ("Das gilt (Frühjahr und Sommer et al. 2019).", "Das gilt."),
    ],
)
def test_german_citations(printed: str, said: str) -> None:
    assert read_all(printed) == said


@pytest.mark.parametrize(
    "text",
    [
        "Die Olympischen Spiele (2016) waren groß.",  # a capital noun after an article
        "Die neue Studie (2019) zeigt es.",  # ... or after an inflected adjective
        "Das Ergebnis des Bundes (2019) ist klar.",
        "Im Bericht (2019) steht es.",
        "Die Werte liegen in [0, 1].",  # an interval after "in" and a maths sign
        "Abb. [3] zeigt es.",  # a label's number
        "Der Wert von [PM10] stieg.",  # a look-alike of a key (#254, D-646)
        # a round bracket of German intervals of decimals stays, as each interval does (#266)
        "Die Werte ([1,2; 3,4]) sind klein.",
        "Die Werte ( [1,2; 3,4]) sind klein.",
        "Die Werte ([1,2; 3,4], [5,6; 7,8]) sind klein.",
        # #455: a slash between ordinary words, an acronym before a year without a page, a
        # series title with its issue number, a reprint shape without a capital name
        "Man kann es (und/oder 3 Mal) wiederholen.",
        "Das Protokoll (TCP/IP 2001) gilt.",
        "Das trat (EU 2016) in Kraft.",
        "Das steht im Heft (BLK-Heft 72 1999).",
        "Es lief (eins/zwei 2019) gut.",
        # a year range is no reprint (#481); a page that is no Roman numeral, a
        # fraction before a year (N1)
        "Das galt (Wintersemester 2019/2020) noch.",
        "Das galt (Saison 1999/2000) noch.",
        "Wie Müller (2019/2020) zeigt, gilt es.",
        "Das zeigt (Müller 2019, S. Dix) klar.",
        "Der Anteil (1/2 2019) sank.",
        # #483: a season, a term or a noun that dates something, alone with a year
        "Die Daten (Sommer 2019) zeigen es.",
        "Die Kurse (Wintersemester 2019) zeigen es.",
        "Die Kurse (Sommersemester 2020) und (WS 2019) zeigen es.",
        "Die Daten (Herbst 2020) und (Frühjahr 2021) zeigen es.",
        "Die Daten (Winter 2018) zeigen es.",
        "Der Bericht (Ausgabe 2018) zeigt es.",
        "Der Bericht (Stand 2020) zeigt es.",
        "Der Kurs (SoSe 2020) zeigt es.",
        "Die Erhebung (Welle 2017) zeigt es.",
        "Die Zahlen (Mai 2019) zeigen es.",  # a month, as before
        "Gemessen wurde im (Sommer 2019) und danach.",
        # #595: a bracket that dates with several period words, joined by "und", a slash,
        # "bis" or nothing
        "Die Daten (Frühjahr und Sommer 2019) gelten.",
        "Die Daten (Herbst/Winter 2019) gelten.",
        "Die Daten (Stand März 2020) gelten.",
        "Die Daten (Herbst bis Winter 2019) gelten.",
        "Die Daten (Sommer- und Wintersemester 2019) gelten.",
        "Die Daten (Stand: 2020) gelten.",
        # "↔" is a maths sign, as "→" and "←" are (#527, #593)
        "Es gilt x ↔ [2] und y ←−→ [3].",
    ],
)
def test_german_brackets_that_are_no_citation_stay(text: str) -> None:
    assert read(CITATIONS, text) == text


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        (
            "Das KI [1; 3] und [12] zeigen es.",
            "Das Konfidenzintervall 1 bis 3 und Quelle 12 zeigen es.",
        ),
        (
            "Das 95 %-KI [1,2; 3,4] ist klein.",
            "Das 95 Prozent Konfidenzintervall 1 Komma 2 bis 3 Komma 4 ist klein.",
        ),
        (
            "Das 95 %-KI [1; 3],1 war breit.",
            "Das 95 Prozent Konfidenzintervall [1; 3],1 war breit.",
        ),
    ],
)
def test_a_german_confidence_interval_is_no_citation(printed: str, said: str) -> None:
    assert read_all(printed) == said


def test_german_abbreviations_end_no_sentence_for_the_citation_rules() -> None:
    # "vgl." does not start a sentence: the citation after it is read in lower case
    assert read(CITATIONS, "Das gilt, vgl. [3].") == "Das gilt, vgl. Quelle 3."


# ---- properties and time -----------------------------------------------------------------------

WORDS = st.sampled_from(
    ["Die", "Daten", "sind", "unter", "verfügbar", "siehe", "vgl.", "und", "oder", "z. B.",
     "Kontakt:", "Code:", "(", ")", "für", "Details", "Müller", "zeigt", "die", "Studie", "in",
     "auf", "x", "=", "KI", "95 %-KI", "Quelle", "abgerufen am"]
)  # fmt: skip
PIECES = st.sampled_from(
    [
        "https://example.org/daten",
        "https://example.org/\nweiter",
        "www.beispiel.de/a",
        "a.muster@uni-beispiel.de",
        "doi:10.1000/xyz",
        "(abgerufen am 12.03.2020)",
        ", Zugriff am 3. Mai 2017",
        "[letzter Zugriff: 1.2.2019]",
        "(Müller & Schmidt, 2019)",
        "(vgl. Müller u. a. 2019, S. 12)",
        "Müller (2019)",
        "Müller u. a. (2019)",
        "(Müller, o. J.)",
        "(Lindqvist in Vorb.)",  # #2150
        "Müller (in Vorb.)",
        "[12]",
        "[2–6, 16]",
        "[1,2; 3,4]",
        "[1; 3],1",
        "die neue Studie (2019)",
        "[0, 1]",
    ]
)
ENDS = st.sampled_from([".", ",", ")", "", ";", ". Dann"])
SPACE = st.sampled_from([" ", "\n"])


@st.composite
def german_documents(draw: st.DrawFn) -> Document:
    """One or two German blocks of words, links, access notes and citations."""
    blocks = []
    for _ in range(draw(st.integers(1, 2))):
        parts: list[str] = []
        for _ in range(draw(st.integers(1, 4))):
            parts += draw(st.lists(WORDS, max_size=4))
            parts.append(draw(PIECES) + draw(ENDS))
        text = ""
        for part in parts:
            text += (draw(SPACE) if text else "") + part
        kind = draw(st.sampled_from([BlockKind.PARAGRAPH] * 3 + [BlockKind.FOOTNOTE]))
        blocks.append((kind, text))
    return make_document(blocks, draw(st.sampled_from(["de", "de-AT"])))


@given(german_documents())
@example(  # #1959 (nightly): the citation left "( und" before the link
    make_document(
        [(BlockKind.PARAGRAPH, "Die ( und (Müller & Schmidt, 2019), https://example.org/daten)")],
        "de",
    )
)
def test_both_steps_keep_the_contract_on_any_german_document(document: Document) -> None:
    check_text_step(LINKS, [document], allow_ask=False)
    check_text_step(CITATIONS, [document], allow_ask=False)


@pytest.mark.parametrize(
    "text",
    [
        "Die ( und (Müller & Schmidt, 2019), https://example.org/daten)",
        "Die ( und (Müller & Schmidt, 2019) https://example.org/daten)",
        "Die ( und (Müller, 2019), https://example.org/daten)",
        "Die ( und (Müller, 2019) https://example.org/daten)",
    ],
)
def test_a_join_word_a_citation_and_a_link_leave_no_bracket_on_either_run(text: str) -> None:
    """#1959: once the citation and the link go, the "und" before them hangs at the
    bracket's end, as in "Die ( und, https://example.org/daten)", which a second run reads
    "Die"; the first run takes it along with the citation, so the bracket goes too."""
    check_text_step(
        CITATIONS, [make_document([(BlockKind.PARAGRAPH, text)], "de")], allow_ask=False
    )
    once = read_all(text)
    assert once == read_all("Die ( und, https://example.org/daten)") == "Die"
    assert read_all(once) == once


def test_a_bracket_that_keeps_a_word_after_a_join_word_and_a_citation_stays() -> None:
    """#1959: a word that is no lead word keeps the bracket, as before."""
    text = "Die ( und (Müller & Schmidt, 2019), mehr)"
    assert read(CITATIONS, text) == "Die ( und, mehr)"
    assert read_all(text) == read_all(read_all(text)) == "Die ( und, mehr)"


@given(german_documents())
@example(  # #2092 (nightly): the "=" before a link that took the number of "95 %-KI"
    make_document(
        [
            (
                BlockKind.PARAGRAPH,
                "Die Die https://example.org/daten. = https://example.org/daten.\n"
                "95 %-KI https://example.org/daten. https://example.org/daten.",
            )
        ],
        "de",
    )
)
@example(
    make_document(
        [(BlockKind.PARAGRAPH, "https://example.org/daten, = (Müller, o. J.). Die")], "de"
    )
)
@example(
    make_document(
        [(BlockKind.PARAGRAPH, "= (Lindqvist in Vorb.) https://example.org/daten. Die")], "de"
    )
)  # #3101
def test_a_german_job_with_links_and_citations_reads_the_same_on_a_second_run(
    document: Document,
) -> None:
    context = StepContext(document.language)
    first = run_steps(document, context, strict=True)
    assert not first.problems
    rebuilt = rebuilt_from_script(document, first.script())
    second = run_steps(rebuilt, context, strict=True)
    assert spoken_text(second.script()) == spoken_text(first.script())


@pytest.mark.parametrize(
    "text",
    [
        # a citation next to a link the links step removes with its punctuation
        "https://example.org/daten, (Müller, o. J.).",
        "Siehe https://example.org/daten, (Müller, o. J.).",
        "(Müller, o. J.), https://example.org/daten.",
        "(Müller, o. J.). https://example.org/daten)",
        "https://example.org/daten. (Müller, o. J.), https://example.org/daten.",
        "https://example.org/daten (Müller, 2020). Mehr.",
        # a name that starts the sentence once the link before it goes
        "https://example.org/daten Müller (2019).",
        "Text https://example.org/daten Müller (2019) dazu.",
        # "=" next to a removed link, e-mail address or citation
        "https://example.org/daten. = https://example.org/daten Die.",
        "https://example.org/daten. Die = https://example.org/daten Die.",
        "https://example.org/daten, = (abgerufen am 12.03.2020).",
        "https://example.org/daten. = a.muster@uni-beispiel.de Die.",
        "weiter, = Die https://example.org/daten.",
        "(Müller & Schmidt, 2019). = Die https://example.org/daten.",
        "= (Müller & Schmidt, 2019) Die.",
        "Die =\nhttps://example.org/daten Die.",
        # a bracket after a sign, printed or said, is a value
        "Sei x = [12].",
        "Sei x gleich [12].",
        # two German decimals in a bracket are an interval, not sources
        "95 %-KI [1; 1] und [1,2; 3,4] N",
        # ... also in a round bracket, once a citation before it is gone (#266)
        "( (Müller & Schmidt, 2019) [1,2; 3,4])",
        "Die Werte ([1,2; 3,4]; Müller, 2019) sind klein.",
        "Das gilt ([12]; [1,2; 3,4]).",
        "Das gilt ([1,2; 3,4]; [12]).",
        "Das gilt ([1,2; 3,4], [12]).",
        # a statistic's reading is no author's name
        "χ²(1998) ± 1",
        # "KI" with a link between it and its interval
        "https://example.org/daten. KI https://example.org/daten [1,2; 3,4].",
        "KI https://example.org/\nweiter ( https://example.org/daten.",
        "https://example.org/daten. KI unter https://example.org/daten [1,2; 3,4].",
        "https://example.org/daten. KI Kontakt: https://example.org/daten [1,2; 3,4].",
        # a source number read before a full stop is no ordinal
        "unter [12]. Studie https://example.org/daten.",
        "Wie in [3, 12]. Studie zeigt.",
        # "und" inside a word is no separator: "orgfound", "Grund" (fuzz, D-577)
        "( https://example.orgfound (527794))(Müller, 2019) (Müller, 2019) [3, 4]",
    ],
)
def test_a_second_run_reads_nothing_new(text: str) -> None:
    once = read_all(text)
    assert read_all(once) == once, (text, once)


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # #266 (nightly seed 31337): the first run kept the interval, a second removed it
        ("( (Müller & Schmidt, 2019) [1,2; 3,4])", "( [1,2; 3,4])"),
        ("Die Werte ([1,2; 3,4]; Müller, 2019) sind klein.", "Die Werte ([1,2; 3,4]) sind klein."),
        # a source among the brackets goes alone, with its ";" (#272, D-577); the interval
        # stays (D-534)
        ("Das gilt ([12]; [1,2; 3,4]).", "Das gilt ([1,2; 3,4])."),
        # "und" inside a word is no separator that goes with the citation (D-577)
        ("Das gilt (Grund (Müller, 2019)) hier.", "Das gilt (Grund) hier."),
    ],
)
def test_the_citations_step_alone_decides_an_aside_the_same_on_a_second_run(
    printed: str, said: str
) -> None:
    once = read(CITATIONS, printed)
    assert once == said
    assert read(CITATIONS, once) == once


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # #271: the outer bracket is judged on what it reads once its inner citations go
        ("Lärm wirkt ((Müller, 2019) Schmidt, 2020). Dann", "Lärm wirkt. Dann"),
        ("Lärm wirkt (vgl. (Müller, 2019) Schmidt, 2020). Dann", "Lärm wirkt. Dann"),
        ("Lärm wirkt ((Müller, 2019)). Dann", "Lärm wirkt. Dann"),
        ("((Müller, 2019) Schmidt, 2020) zeigt das.", "Schmidt zeigt das."),
        # numeric citations inside are read in too
        ("Es gilt ((Müller, 2019) [3] Schmidt, 2020) hier.", "Es gilt hier."),
        # a nest of one citation as the subject keeps its names, as the flat form does (#415,
        # D-791; read "() zeigt das." before D-577, then "zeigt das." under D-605)
        ("((Müller, 2019)) zeigt das.", "Müller zeigt das."),
        # prose once the inner citation is read: the bracket stays (D-541)
        ("Es gilt ((Müller, 2019) siehe Tabelle 2).", "Es gilt (Müller siehe Tabelle 2)."),
    ],
)  # fmt: skip
def test_a_nested_citation_reads_the_same_on_a_second_run(printed: str, said: str) -> None:
    once = read(CITATIONS, printed)
    assert once == said
    assert read(CITATIONS, once) == once
    assert read_all(read_all(printed)) == read_all(printed)


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # #285, D-547: an identifier alone in brackets is not read, as in English
        ("vom BMBF (FKZ 01IS18026A) und der DFG (527794). Dann", "vom BMBF und der DFG. Dann"),
        ("Das Projekt (Förderkennzeichen 01IS18026A) lief.", "Das Projekt lief."),
        ("die DFG (0801700 und 527794) und", "die DFG und"),
        # years, small numbers, grouped or labelled quantities, short-number names stay read
        ("Das Jahr (2019) war", "Das Jahr (2019) war"),
        ("Fälle (12.345) hier", "Fälle (12 345) hier"),  # spaces: no identifier on run 2
        ("Fälle (1.234.567; 12.345) hier", "Fälle (1 234 567; 12 345) hier"),
        ("Werte (12,345) hier", "Werte (12 Komma 3 4 5) hier"),
        ("Fälle (n = 12345) hier", "Fälle (n gleich 12345) hier"),
        ("die (OPP-115) und (COVID-19) Daten", "die (OPP-115) und (COVID-19) Daten"),
        ("siehe (3) und (12)", "siehe (3) und (12)"),
        ("Es waren 12.345 Fälle", "Es waren 12345 Fälle"),  # outside brackets as before
        # any thousands number in round brackets reads with spaces, so
        # run 2 sees no identifier after a funding word or before "-mal"
        ("Gefördert (Projekt 12.345) und mehr.", "Gefördert (Projekt 12 345) und mehr."),
        ("Gefördert (FKZ 12.345) und mehr.", "Gefördert (FKZ 12 345) und mehr."),
        ("Es lief (Projektnummer 12.345) gut.", "Es lief (Projektnummer 12 345) gut."),
        ("Es lief (Grant 12.345) gut.", "Es lief (Grant 12 345) gut."),
        ("Es stieg (12.345-mal) an.", "Es stieg (12 345-mal) an."),
        ("Es lief (12.345-fach) gut.", "Es lief (12 345-fach) gut."),
        ("Es lief 12.345-mal.", "Es lief 12345-mal."),  # outside brackets as before
    ],
)  # fmt: skip
def test_an_identifier_in_brackets_is_not_read_in_german(printed: str, said: str) -> None:
    once = read_all(printed)
    assert once == said
    assert read_all(once) == once


def test_an_english_round_bracket_of_numbers_is_still_a_citation() -> None:
    """English has no decimal comma: "[1,2; 3,4]" cites sources 1, 2, 3 and 4."""
    document = make_document([(BlockKind.PARAGRAPH, "It holds ([1,2; 3,4]).")], "en")
    edits = CITATIONS.find(document, StepContext("en"))
    assert spoken_text(apply_edits(document, edits)) == "It holds."


@given(st.text(max_size=200))
def test_any_text_keeps_the_contract_in_german(text: str) -> None:
    document = make_document([(BlockKind.PARAGRAPH, text)], "de")
    check_text_step(LINKS, [document], allow_ask=False)
    check_text_step(CITATIONS, [document], allow_ask=False)


@pytest.mark.parametrize(
    ("sized", "size"),
    [
        (lambda n: "Siehe https://x.org/a (abgerufen am 12.03.2020) und " * n, 3000),
        (lambda n: "(vgl. Müller u. a. 2019, S. 12) " * n, 3000),
        (lambda n: "Laut " + "Anna " * n + "Müller (2019)", 20_000),
        (lambda n: "https://x.org/a, (Müller, 2019). https://x.org/b (Müller, 2019) " * n, 1000),
        (lambda n: "Das KI unter https://x.org/a [1; 2] und KI Druck " * n, 2000),
    ],
    ids=[
        "access-notes",
        "citations",
        "long-names",
        "links-and-citations",
        "intervals-after-links",
    ],
)
def test_long_german_blocks_take_linear_time(sized: Callable[[int], str], size: int) -> None:
    def run(text: str) -> None:
        document = make_document([(BlockKind.PARAGRAPH, text)], "de")
        LINKS.find(document, DE)
        CITATIONS.find(document, DE)

    assert_linear(run, sized, size)  # 8 times the text against a base run (#276)


def test_a_deep_german_nest_takes_about_as_long_as_plain_citations() -> None:
    """The citations step skips a bracket longer than its cap, so a deep nest costs the same
    at any depth past it and a ratio against a smaller nest says nothing (#277).
    Against plain citations of the same length it is about 6 times as long; a cap twice or
    four times as high makes it about 24 or 88 times."""

    def run(text: str) -> None:
        document = make_document([(BlockKind.PARAGRAPH, text)], "de")
        LINKS.find(document, DE)
        CITATIONS.find(document, DE)

    deep = "(" * 20_000 + "Müller 2019" + ")" * 20_000
    assert_near(run, deep, ("(Müller 2019) " * 3000)[: len(deep)], 16)


def test_a_deep_german_nest_around_an_identifier_takes_about_as_long_as_plain_citations() -> None:
    """Each bracket of a nest is checked for identifiers as read once its inner brackets
    go (#285); rebuilt at every depth up to the cap, it made a deep nest twice as costly
    (#313). Only a bracket whose own text holds five digits is rebuilt now: about 6 times
    as long as plain citations, as before #285."""

    def run(text: str) -> None:
        document = make_document([(BlockKind.PARAGRAPH, text)], "de")
        LINKS.find(document, DE)
        CITATIONS.find(document, DE)

    deep = "(" * 20_000 + "527794 (Müller 2019)" + ")" * 20_000
    assert_near(run, deep, ("(Müller 2019) " * 3000)[: len(deep)], 16)


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("de", "Daten finden sich u. a. https://x.org. Dann mehr."),
        ("en", "Data are found e.g. at https://x.org. Then more."),
    ],
)
def test_link_removals_reads_the_job_s_language_as_the_link_step_does(
    language: str, text: str
) -> None:
    # #428: link_removals once read every language as English ("u. a." then ends a sentence)
    from sci2audio.textprep.links import link_removals

    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    spans = [(e.span.start, e.span.end) for e in LinkStep().find(document, StepContext(language))]
    assert link_removals(text, BlockKind.PARAGRAPH, "", language) == spans


def test_link_removals_of_the_u_a_row() -> None:
    from sci2audio.textprep.links import link_removals

    text = "Daten finden sich u. a. https://x.org. Dann mehr."
    assert link_removals(text, BlockKind.PARAGRAPH, "", "de") == [(23, 37)]


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # no two join words side by side once a link and a citation after it go (#628);
        # german.toml gets these rows once PR #829, which changes it, is merged
        ("Dann es und https://x.org/8 (Müller, 2019) und mehr.", "Dann es und mehr."),
        # ... a capital noun before ", und" lets #402 take ", und" with the link already
        (
            "Dann die Daten, und https://x.org/5 (Müller, 2019) und mehr.",
            "Dann die Daten und mehr.",
        ),
        ("Dann es oder https://x.org/8 und mehr.", "Dann es und mehr."),
        ("Dann es und (Müller, 2019) und mehr.", "Dann es und mehr."),
        # ... and a citation before the link (#847)
        ("Dann es und (Müller, 2019) https://x.org und mehr.", "Dann es und mehr."),
        ("Dann es oder (Müller, 2019) https://x.org oder mehr.", "Dann es oder mehr."),
        # a word glued after a removed link's or citation's closing mark stays a word (#629)
        ("Text (siehe https://a.org)Müller hier.", "Text Müller hier."),
        ("Text <https://a.org>Müller hier.", "Text Müller hier."),
        ("Text „https://a.org“Müller hier.", "Text Müller hier."),
        ("Text (Müller, 2019)Lee und https://x.org hier.", "Text Lee hier."),
    ],
)
def test_no_join_words_side_by_side_and_no_word_glued_on_after_a_removal(
    printed: str, said: str
) -> None:
    once = read_all(printed)
    assert once == said
    assert read_all(once) == once


@pytest.mark.parametrize(
    "printed",
    [
        "Es gilt [1] X [2] hier.",
        "Siehe [1] X [2].",
        "Es gilt [1], X [2] hier.",
        "Es gilt [1], [2] X [3] hier.",
        "Wie in [1], [2] X [3] gezeigt.",
        "Wie in [1, 2] X [3] gezeigt.",
        "Wie in [1] und [2] X [3] gezeigt.",
        "Wie in [1] X [2] und [3] gezeigt.",
        "Wie in [1] X [2] X [3] gezeigt.",
        "Wie in [1]–[3] X [5] gezeigt.",
        "Es gilt [1]–[3] X [5] hier.",
        "Zwischen [1] X [3] liegt es.",
        "Entweder [1] X [3] zeigt es.",
        "Es gilt, z. B. [1] X [3], hier.",
        "Wie in Ref. [1] X [3] gezeigt.",
        "Es gilt [1] X [2] X (Müller, 2019) hier.",
        "Es gilt [1] X (Müller, 2019) hier.",
        "Siehe (Müller, 2019) X [1].",
        "Wie in [MH17] X [Fa14] gezeigt.",
        "Wie in Tabelle [1] X [2] gezeigt.",
    ],
)
def test_bzw_joins_citations_as_oder_does(printed: str) -> None:
    """ "bzw." joins square brackets and runs of citations as "oder" does, read
    "beziehungsweise" where "oder" reads "oder" (#1396 ruling, #2059)."""
    oder = read_all(printed.replace("X", "oder"))
    bzw = read_all(printed.replace("X", "bzw."))
    assert bzw == oder.replace("oder", "beziehungsweise")
    assert read_all(bzw) == bzw


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # "Quellen 5, 1 oder 2" vorher
        ("Siehe [5] oder [1, 2].", "Siehe Quellen 5 oder 1 und 2."),
        ("Siehe [5] bzw. [1, 2].", "Siehe Quellen 5 beziehungsweise 1 und 2."),
        ("Siehe [1, 2] oder [5].", "Siehe Quellen 1 und 2 oder 5."),
        ("Siehe [5] oder [1, 2] und [7].", "Siehe Quellen 5 oder 1, 2 und 7."),
        # unverändert
        ("Siehe [1], [2] oder [3].", "Siehe Quellen 1, 2 oder 3."),
        ("Siehe [1, 2] und [3, 4].", "Siehe Quellen 1, 2, 3 und 4."),
    ],
)
def test_a_bracket_that_holds_a_list_in_an_oder_run_keeps_the_oder_where_it_is_printed(
    printed: str, said: str
) -> None:
    """ "oder" and "bzw." stand where they are printed, a bracket's own list closes with "und"
    (ruling of 8 Dec 2026, #2086)."""
    assert read_all(printed) == said
    assert read_all(said) == said
