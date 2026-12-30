"""Words hyphenated at a line end (TP-02, #65, D-149, D-150, D-152): the written rule.

Unit cases for each part of the rule, property tests, and the corpus: every line-end hyphen
of the corpus papers against the hand-checked readings in
tests/regression/line-end-hyphens-en.toml (and -de.toml for the German paper, #235), and the
"hyphenation" truth sentences.
"""

import re
import tomllib
from functools import cache
from pathlib import Path
from unittest.mock import patch

import pytest
from hypothesis import given
from hypothesis import strategies as st

from sci2audio.core import BlockKind, Document, EditKind, Metadata, Span, apply_edits
from sci2audio.extraction import extract_pdf
from sci2audio.layout import build_document
from sci2audio.testing import check_text_step, make_document, rebuilt_from_script
from sci2audio.textprep import (
    BUILT_IN_STEPS,
    LineEndHyphenStep,
    Stage,
    StepContext,
    UnicodeStep,
    hyphens,
    run_steps,
    spoken_text,
)
from sci2audio.textprep.characters import INVISIBLE
from sci2audio.textprep.hyphens import (
    ADJECTIVE_ENDINGS,
    INFLECTIONS,
    SECOND_WORDS,
    SKIPPED_KINDS,
    printed_parts,
    printed_words,
)
from sci2audio.textprep.hyphens import WORDS as HYPHEN_WORDS

EN = StepContext("en")
DE = StepContext("de")
STEP = LineEndHyphenStep()
TESTS = Path(__file__).resolve().parents[1]
PAPERS = sorted((TESTS / "corpus" / "papers").glob("*.pdf"))
READINGS = tomllib.loads((TESTS / "regression" / "line-end-hyphens-en.toml").read_text("utf-8"))
# The German papers' hyphens, read by the German rule (#235).
READINGS_DE = tomllib.loads((TESTS / "regression" / "line-end-hyphens-de.toml").read_text("utf-8"))
GERMAN_PAPERS = {p["name"] for p in READINGS_DE["paper"]}


def readings_of(paper: Path) -> dict:
    return READINGS_DE if paper.stem in GERMAN_PAPERS else READINGS


def edits_of(*texts: str, producer: str = "") -> list[tuple[Span, str]]:
    document = make_document(
        [(BlockKind.PARAGRAPH, text) for text in texts], metadata=Metadata(producer=producer)
    )
    edits = STEP.find(document, EN)
    assert all(edit.kind is EditKind.REMOVE for edit in edits)
    return [(edit.span, edit.reason) for edit in edits]


def read(*texts: str, creator: str = "", producer: str = "") -> list[str]:
    document = make_document(
        [(BlockKind.PARAGRAPH, text) for text in texts],
        metadata=Metadata(creator=creator, producer=producer),
    )
    script = apply_edits(document, STEP.find(document, EN))
    return [
        spoken_text(piece for piece in script if piece.span.block == index)
        for index in range(len(texts))
    ]


def test_a_split_word_is_joined_by_removing_the_hyphen_and_the_line_break() -> None:
    assert edits_of("normal develop-\nment") == [
        (Span(0, 14, 16), 'word split at a line end joined: "development"')
    ]
    assert read("emotional pro-\ncessing.") == ["emotional processing."]


def test_a_kept_hyphen_loses_only_the_line_break() -> None:
    assert edits_of("a state-of-the-\nart model") == [
        (
            Span(0, 15, 16),
            'hyphen at a line end kept, read as one word: "state-of-the-art" (a compound)',
        )
    ]
    assert read("a state-of-the-\nart model") == ["a state-of-the-art model"]


def test_the_unicode_hyphen_counts_too() -> None:
    assert read("develop\N{HYPHEN}\nment and state-of-the\N{HYPHEN}\nart") == [
        "development and state-of-the\N{HYPHEN}art"
    ]


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("From 2019-\n2020 on", "From 2019-2020 on"),
        ("COVID-\n19 cases", "COVID-19 cases"),
        ("as J.-\nP. Martin", "as J.-P. Martin"),
        ("Davinci-\n003 model", "Davinci-003 model"),
    ],
)
def test_rule_1_a_hyphen_next_to_a_digit_or_mark_is_kept(printed: str, spoken: str) -> None:
    assert read(printed) == [spoken]
    assert "next to a digit or mark" in edits_of(printed)[0][1]


@pytest.mark.parametrize(
    "printed",
    [
        "a dash -\nand more",  # white space before: a dash, not a split word
        "a-\n(b)",  # nothing to join to
        "end-\n",  # the block ends
        "-\nstart",  # nothing before
    ],
)
def test_rule_1_a_hyphen_with_nothing_to_join_gets_no_edit(printed: str) -> None:
    assert edits_of(printed) == []


@pytest.mark.parametrize("word", ["and", "or", "nor", "And"])
def test_rule_2_a_suspended_hyphen_stays_with_a_space(word: str) -> None:
    assert edits_of(f"pre-\n{word} post-test") == []
    assert read(f"pre-\n{word} post-test") == [f"pre- {word} post-test"]


def test_rule_2_needs_the_whole_word() -> None:
    assert read("pre-\nandesite rocks") == ["preandesite rocks"]  # not "and"


def test_rule_2_not_when_the_conjunction_is_split_again() -> None:
    """Found by Hypothesis: the join after "and" would change the word on a second run."""
    assert read("ab-\nand-\nab")[0] == "abandab"
    assert read("pre-\nand")[0] == "pre- and"  # at the end of the block too


def test_rule_3_the_form_printed_more_often_elsewhere_wins() -> None:
    assert read("Our pre-\ntraining set.", "We use pre-training.") == [
        "Our pre-training set.",
        "We use pre-training.",
    ]
    assert read("A pre-\nfix tree.", "Each prefix counts.") == [
        "A prefix tree.",
        "Each prefix counts.",
    ]
    joined = edits_of("A pre-\nfix tree.", "Each prefix counts.")[0][1]
    assert joined == 'word split at a line end joined: "prefix" (the document prints it so)'


def test_rule_3_counts_without_case_and_a_tie_keeps_the_hyphen() -> None:
    assert read("non-\nterminal", "Non-terminal and nonterminal")[0] == "non-terminal"
    assert read("non-\nterminal", "NONTERMINAL")[0] == "nonterminal"


def test_rule_3_reads_ligatures_as_their_letters() -> None:
    assert read("cost-\nefficient", "cost-eﬃcient")[0] == "cost-efficient"


def test_rule_3_ignores_other_line_end_hyphens() -> None:
    """A word split at a line end is no evidence for itself or its twin."""
    assert printed_words(make_document([(BlockKind.PARAGRAPH, "pre-\ntraining")])) == {
        "pre": 1,
        "training": 1,
    }
    assert read("x-ray of the walk-\nway", "the walk-\nway")[0] == "x-ray of the walkway"


def test_rule_3_takes_a_word_split_past_a_dropped_accent_as_split() -> None:
    """#1948: a lone accent between the hyphen and the line break hides no split word."""
    split = make_document([(BlockKind.PARAGRAPH, "non-differen-\ntiable")])
    accent = make_document([(BlockKind.PARAGRAPH, "non-differen-\N{DIAERESIS}\ntiable")])
    assert printed_words(accent) == printed_words(split)
    assert printed_parts(accent) == printed_parts(split)


def test_rule_3_takes_a_word_split_past_an_invisible_character_as_split() -> None:
    """#2128: a zero-width space between the hyphen and the line break hides no split word."""
    split = make_document([(BlockKind.PARAGRAPH, "non-differen-\ntiable")])
    invisible = make_document([(BlockKind.PARAGRAPH, "non-differen-\N{ZERO WIDTH SPACE}\ntiable")])
    assert printed_words(invisible) == printed_words(split)
    assert printed_parts(invisible) == printed_parts(split)


@pytest.mark.parametrize("char", sorted(INVISIBLE))
def test_a_hyphen_is_found_past_the_characters_the_unicode_step_removes(char: str) -> None:
    """#2128: what stands between the hyphen and the line break is judged by the Unicode
    step's own result, so each invisible character it removes hides no hyphen, as a second
    run, without it, finds none there."""
    assert read(f"the develop-{char}\nment of")[0] == f"the develop{char}ment of"


@pytest.mark.parametrize("char", ["\N{ZERO WIDTH JOINER}", "\N{ZERO WIDTH NON-JOINER}"])
def test_a_character_the_unicode_step_keeps_still_hides_the_hyphen(char: str) -> None:
    """#2128: a character the Unicode step keeps stays between the hyphen and the line break
    on a second run too, so the hyphen is no line-end hyphen on either run."""
    assert edits_of(f"the develop-{char}\nment of") == []


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("the x-\naxis", "the x-axis"),  # one letter before
        ("PP-\nRoBERTa", "PP-RoBERTa"),  # a capital before
        ("the OH-\nconductance", "the OH-conductance"),
        ("one-to-\none map", "one-to-one map"),  # already holds a hyphen
        ("non-\nEnglish texts", "non-English texts"),  # a capital after
        ("the µm-\nrange", "the µm-range"),  # no vowel, even without a number
        ("10min-\nlong", "10min-long"),  # the number can touch the unit
    ],
)
def test_rule_4_a_compound_by_its_look_keeps_the_hyphen(printed: str, spoken: str) -> None:
    assert read(printed) == [spoken]


def test_rule_4_a_hyphen_inside_the_word_after_does_not_count() -> None:
    assert read("ter-\nror-related") == ["terror-related"]


def test_rule_4_measure_words_need_a_number_and_english() -> None:
    assert read("They be-\nlong here.") == ["They belong here."]
    assert read_de("10 min-\nlong") == ["10 minlong"]


def test_rule_3_the_documents_spelling_beats_a_unit_compound() -> None:
    assert read("10 km-\nlong", "kmlong")[0] == "10 kmlong"


@pytest.mark.parametrize("second", sorted(SECOND_WORDS))
def test_rule_5_words_that_mostly_end_a_compound(second: str) -> None:
    assert read(f"a context-\n{second} view") == [f"a context-{second} view"]


def test_rule_5_self_compounds_keep_the_hyphen() -> None:
    assert read("self-\nreported scores") == ["self-reported scores"]


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("Kl\N{DIAERESIS}a-\nui", "Kl\N{DIAERESIS}aui"),  # the accent is part of the word
        (
            "Garc\N{ACUTE ACCENT}\N{LATIN SMALL LETTER DOTLESS I}-\na",
            "Garc\N{ACUTE ACCENT}\N{LATIN SMALL LETTER DOTLESS I}a",
        ),
        (
            "\N{LATIN SMALL LIGATURE FI}-\nnally",
            "\N{LATIN SMALL LIGATURE FI}nally",
        ),  # not one letter
        ("Kl-\n\N{DIAERESIS}aui", "Kl\N{DIAERESIS}aui"),  # an accent starts the next line
    ],
)
def test_the_rule_reads_through_tex_accents_and_ligatures(printed: str, spoken: str) -> None:
    """#98: an accent set apart or a ligature does not end or shorten a word."""
    assert read(printed) == [spoken]


def test_the_document_spelling_ignores_accents() -> None:
    """ "Kl\N{DIAERESIS}aui" and "Kl\N{LATIN SMALL LETTER A WITH DIAERESIS}ui" count as one word."""
    doc = make_document(
        [
            (
                BlockKind.PARAGRAPH,
                "Kl\N{DIAERESIS}aui and Kl\N{LATIN SMALL LETTER A WITH DIAERESIS}ui",
            )
        ]
    )
    assert printed_words(doc)["klaui"] == 2


def test_rule_6_otherwise_the_word_is_joined() -> None:
    assert read("bet-\nter", "infor-\nmation", "Pri-\nvacy") == ["better", "information", "Privacy"]


@pytest.mark.parametrize("kind", sorted(SKIPPED_KINDS))
def test_formulas_and_tables_are_left_alone(kind: BlockKind) -> None:
    document = make_document([(kind, "a = b -\nc"), (kind, "develop-\nment")])
    assert STEP.find(document, EN) == []


@pytest.mark.parametrize(
    "kind", [BlockKind.HEADING, BlockKind.CAPTION, BlockKind.FOOTNOTE, BlockKind.LIST_ITEM]
)
def test_other_text_blocks_are_joined(kind: BlockKind) -> None:
    document = make_document([(kind, "develop-\nment")])
    assert len(STEP.find(document, EN)) == 1


def test_english_and_german() -> None:
    assert STEP.handles("en-GB")
    assert STEP.handles("de")
    assert STEP.handles("de-CH")
    assert not STEP.handles("fr")
    assert set(HYPHEN_WORDS) == {"en", "de"}


# German (#96, D-475): the same rule with the German words of rules 2 and 5.


def read_de(*texts: str, language: str = "de", producer: str = "") -> list[str]:
    document = make_document(
        [(BlockKind.PARAGRAPH, text) for text in texts],
        language,
        metadata=Metadata(producer=producer),
    )
    script = apply_edits(document, STEP.find(document, StepContext(language)))
    return [
        spoken_text(piece for piece in script if piece.span.block == index)
        for index in range(len(texts))
    ]


@pytest.mark.parametrize(
    "word",
    ["und", "oder", "bis", "sowie", "bzw.", "beziehungsweise", "noch", "respektive", "Und"],
)
def test_german_rule_2_a_suspended_hyphen_before_a_conjunction(word: str) -> None:
    assert read_de(f"Wohnungs-\n{word} Sozialarbeit") == [f"Wohnungs- {word} Sozialarbeit"]


@pytest.mark.parametrize("word", ["and", "or", "nor"])
def test_german_text_does_not_take_the_english_conjunctions(word: str) -> None:
    assert read_de(f"Wohnungs-\n{word} Sozialarbeit") == [f"Wohnungs{word} Sozialarbeit"]


def test_english_text_does_not_take_the_german_conjunctions() -> None:
    assert read("Wohnungs-\nund Sozialarbeit") == ["Wohnungsund Sozialarbeit"]


@pytest.mark.parametrize("word", ["u.", "o.", "vs.", "resp.", "versus", "U."])
def test_german_rule_2_short_conjunctions_count_with_their_full_stop(word: str) -> None:
    assert read_de(f"Kinder-\n{word} Jugendhilfe") == [f"Kinder- {word} Jugendhilfe"]


def test_german_rule_2_als_counts_only_before_auch() -> None:
    assert read_de("sowohl Lehr-\nals auch Lernprozesse") == ["sowohl Lehr- als auch Lernprozesse"]
    assert read_de("sowohl Lehr-\nALS AUCH Lern") == ["sowohl Lehr- ALS AUCH Lern"]
    assert read_de("des Materi-\nals zählt") == ["des Materials zählt"]  # a bare "als": split


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        # a short form without its full stop is the rest of a split word
        ("die Werk-\nstatt", "die Werkstatt"),  # "statt" is no conjunction here
        ("ab-\nsondern", "absondern"),  # "sondern" is not on the list: it starts a clause
        ("so-\nwie", "sowie"),  # "wie" is not on the list: "sowie" is one word
        ("Kinder-\nu Jugend", "Kinderu Jugend"),  # "u" without its full stop is a split word
        ("Lehr-\nvsx", "Lehrvsx"),  # not "vs."
        ("Materi-\nals Beispiel", "Materials Beispiel"),  # "als" not before "auch"
        ("Materi-\nals auchx", "Materials auchx"),  # "auch" must be a whole word
    ],
)
def test_german_rule_2_joins_these(printed: str, spoken: str) -> None:
    assert read_de(printed) == [spoken]


def test_german_rule_2_needs_the_whole_word() -> None:
    assert read_de("Ver-\nunderung")[0] == "Verunderung"  # not "und"
    assert read_de("Kinder-\nbis-\nher")[0] == "Kinderbisher"  # split again: no conjunction


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("Corona-\nPandemie", "Corona-Pandemie"),  # a capital after: the author's hyphen
        ("Sozial-\narbeit", "Sozialarbeit"),  # lower case after: a split word
        ("PDF-\nDatei", "PDF-Datei"),
        ("E-\nMail", "E-Mail"),
        ("Ad-hoc-\nAnalyse", "Ad-hoc-Analyse"),
        ("COVID-\n19", "COVID-19"),
        ("Grö-\nße", "Größe"),
        ("Über-\nsetzung", "Übersetzung"),
    ],
)
def test_german_capital_and_compound_tests(printed: str, spoken: str) -> None:
    assert read_de(printed) == [spoken]


@pytest.mark.parametrize("second", sorted(SECOND_WORDS)[:4])
def test_german_has_no_second_word_or_self_rule(second: str) -> None:
    assert read_de(f"kontext-\n{second}") == [f"kontext{second}"]
    assert read_de("self-\nbezogen") == ["selfbezogen"]


def test_german_document_spelling_wins_first() -> None:
    assert read_de("Die Lade-\nstation.", "Die Lade-Station.") == [
        "Die Lade-station.",
        "Die Lade-Station.",
    ]


def test_regional_german_tags_use_the_german_words() -> None:
    assert read_de("Kinder-\nund Jugend", language="de-AT") == ["Kinder- und Jugend"]


# German: a word with a hyphen of its own split again at a line end (#240)


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("Die Datenschutz-Grundverord-\nnung gilt.", "Die Datenschutz-Grundverordnung gilt."),
        ("Die Datenschutz-Ver-\nordnung gilt.", "Die Datenschutz-Verordnung gilt."),
        ("Die deutsch-franzö-\nsischen Beziehungen.", "Die deutsch-französischen Beziehungen."),
        ("Die PDF-Daten-\nbank läuft.", "Die PDF-Datenbank läuft."),
        ("Ein Online-An-\ngebot.", "Ein Online-Angebot."),  # a capital part is no chain word
        # the accepted cost (D-685): a real hyphen before a lower-case part joins
        ("Ein E-Mail-\nbasiertes Verfahren.", "Ein E-Mailbasiertes Verfahren."),
        ("Eine Ad-hoc-\nanalyse folgte.", "Eine Ad-hocanalyse folgte."),
    ],
)
def test_german_a_hyphenated_word_split_again_is_joined(printed: str, spoken: str) -> None:
    assert read_de(printed) == [spoken]


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("Eine Ende-zu-\nEnde-Verschlüsselung.", "Eine Ende-zu-Ende-Verschlüsselung."),
        ("Ein Peer-to-\npeer-Netz.", "Ein Peer-to-peer-Netz."),
        ("Ein State-of-the-\nart-Verfahren.", "Ein State-of-the-art-Verfahren."),
        ("Eine Ad-hoc-\nAnalyse folgte.", "Eine Ad-hoc-Analyse folgte."),  # a capital after
        ("Die PDF-\nDaten-\nbank.", "Die PDF-Datenbank."),  # the first hyphen: capital after
        ("Die Max-Planck-\nE-\nMail.", "Die Max-Planck-E-Mail."),  # capital, one letter
        ("Die x-y-\nachse.", "Die x-y-achse."),  # one letter before
        ("Die ABC-PDF-\ndatei.", "Die ABC-PDF-datei."),  # a capital at the end before
    ],
)
def test_german_a_hyphenated_word_keeps_these(printed: str, spoken: str) -> None:
    assert read_de(printed) == [spoken]


def test_the_german_chain_words_are_the_planned_ones() -> None:
    assert HYPHEN_WORDS["de"].chain_words == frozenset(
        {"zu", "an", "in", "um", "auf", "bei", "für", "vor", "von", "aus", "mit", "nach",
         "über", "und", "oder", "bis", "im", "am", "zum", "zur",
         "to", "of", "the", "and", "on", "at", "by", "for", "or", "it"}
    )  # fmt: skip


@pytest.mark.parametrize("word", sorted(HYPHEN_WORDS["de"].chain_words))
def test_german_each_chain_word_keeps_the_hyphen_only_in_lower_case(word: str) -> None:
    assert read_de(f"Kopf-{word}-\nkopf") == [f"Kopf-{word}-kopf"]
    capital = word[0].upper() + word[1:]
    assert read_de(f"Kopf-{capital}-\nkopf") == [f"Kopf-{capital}kopf"]


def test_german_a_chain_word_counts_only_after_a_hyphen() -> None:
    assert read_de("Kopf zu-\nkopf") == ["Kopf zukopf"]
    assert read_de("Ver-\nbund") == ["Verbund"]


# English: a word with a hyphen of its own split again at a line end, decided by the
# document's own spelling (ruled by Colin, 29 Nov 2026, #423)


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        (
            "a differentiable map; the non-differen-\ntiable loss",
            "a differentiable map; the non-differentiable loss",
        ),
        # the joined part printed inside a hyphenated word counts
        (
            "self-supervised; a semi-super-\nvised method",
            "self-supervised; a semi-supervised method",
        ),
        ("conditioned; a pre-condi-\ntioned solver", "conditioned; a pre-conditioned solver"),
    ],
)
def test_english_a_hyphenated_word_split_again_is_joined_on_its_spelling(
    printed: str, spoken: str
) -> None:
    assert read(printed) == [spoken]


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        # no evidence: today's reading
        ("the non-differen-\ntiable loss", "the non-differen-tiable loss"),
        ("the Datenschutz-Grundverord-\nnung", "the Datenschutz-Grundverord-nung"),
        ("a non-Eng-\nlish corpus", "a non-Eng-lish corpus"),
        # real compounds: the two parts are printed joined nowhere
        ("the root-mean-\nsquare error", "the root-mean-square error"),
        ("a burn-in-\nperiod", "a burn-in-period"),
        ("a three-year-\nold", "a three-year-old"),
        ("a follow-up-\nstudy", "a follow-up-study"),
        ("the non-English-\nspeaking", "the non-English-speaking"),
        ("a Gram-Schmidt-\northogonal basis", "a Gram-Schmidt-orthogonal basis"),
        # both parts printed as words of their own keeps it, though the joined word is printed
        ("upstream; the up and the stream; a follow-up-\nstream", None),
        # chain words, one letter, a capital, a second word
        ("a state-of-the-\nart model", "a state-of-the-art model"),
        ("trained end-to-\nend", "trained end-to-end"),
        ("out-of-\ndistribution data", "out-of-distribution data"),
        ("kept up-to-\ndate", "kept up-to-date"),
        ("by trial-and-\nerror", "by trial-and-error"),
        ("a man-in-\nthe-middle attack", "a man-in-the-middle attack"),
        ("a follow-up-\nbased check", "a follow-up-based check"),
        ("the x-y-\nplane", "the x-y-plane"),
        ("a GPU-CPU-\nbound job", "a GPU-CPU-bound job"),
        ("a non-pre-\nTrained model", "a non-pre-Trained model"),
    ],
)
def test_english_a_hyphenated_word_keeps_these(printed: str, spoken: str | None) -> None:
    expected = printed.replace("\n", "") if spoken is None else spoken
    assert read(printed) == [expected]


def test_english_a_chain_word_keeps_the_hyphen_though_the_joined_word_is_printed() -> None:
    assert read("infinite; a semi-in-\nfinite strip") == ["infinite; a semi-in-finite strip"]
    assert read("online; a learning-on-\nline step") == ["online; a learning-on-line step"]


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        (
            "An infinite strip. A Semi-In-\nfinite Strip.",
            "An infinite strip. A Semi-In-finite Strip.",
        ),
        ("invariant; a Shift-In-\nvariant Map", "invariant; a Shift-In-variant Map"),
        ("theoretic; a Game-The-\noretic View", "theoretic; a Game-The-oretic View"),
    ],
)
def test_english_a_title_case_chain_word_keeps_the_hyphen_though_the_joined_word_is_printed(
    printed: str, spoken: str
) -> None:
    assert read(printed) == [spoken]


def test_the_english_chain_words_are_the_ruled_ones() -> None:
    assert HYPHEN_WORDS["en"].chain_words == frozenset(
        {"to", "of", "the", "and", "on", "at", "by", "for", "or", "it", "in"}
    )
    assert HYPHEN_WORDS["en"].split_by_spelling
    assert not HYPHEN_WORDS["en"].split_again
    assert not HYPHEN_WORDS["de"].split_by_spelling


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("headtohead; head-to-\nhead", "headtohead; head-to-head"),
        ("headofhead; head-of-\nhead", "headofhead; head-of-head"),
        ("headthehead; head-the-\nhead", "headthehead; head-the-head"),
        ("headandhead; head-and-\nhead", "headandhead; head-and-head"),
        ("headonhead; head-on-\nhead", "headonhead; head-on-head"),
        ("headathead; head-at-\nhead", "headathead; head-at-head"),
        ("headbyhead; head-by-\nhead", "headbyhead; head-by-head"),
        ("headforhead; head-for-\nhead", "headforhead; head-for-head"),
        ("headorhead; head-or-\nhead", "headorhead; head-or-head"),
        ("headithead; head-it-\nhead", "headithead; head-it-head"),
        ("headinhead; head-in-\nhead", "headinhead; head-in-head"),
    ],
)
def test_english_each_chain_word_keeps_the_hyphen(printed: str, spoken: str) -> None:
    assert read(printed) == [spoken]


def test_english_split_again_reason() -> None:
    document = make_document(
        [(BlockKind.PARAGRAPH, "differentiable"), (BlockKind.PARAGRAPH, "non-differen-\ntiable")]
    )
    (edit,) = STEP.find(document, EN)
    assert edit.span == Span(1, 12, 14)
    assert edit.reason == (
        'word split at a line end joined: "non-differentiable"'
        ' (the document prints "differentiable")'
    )


def test_german_split_again_reason() -> None:
    document = make_document([(BlockKind.PARAGRAPH, "Die Datenschutz-Grundverord-\nnung")], "de")
    (edit,) = STEP.find(document, DE)
    assert edit.span == Span(0, 27, 29)
    assert edit.reason == 'word split at a line end joined: "Datenschutz-Grundverordnung"'


# German: hyphenated adjective pairs at a line end (#223)


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("die deutsch-\nfranzösischen Beziehungen", "die deutsch-französischen Beziehungen"),
        ("die sozial-\nemotionale Entwicklung", "die sozial-emotionale Entwicklung"),
        (
            "die technisch-\norganisatorischen Maßnahmen",
            "die technisch-organisatorischen Maßnahmen",
        ),
        (
            "die physikalisch-\nchemischen Eigenschaften",
            "die physikalisch-chemischen Eigenschaften",
        ),
        ("die materiell-\nrechtlichen Fragen", "die materiell-rechtlichen Fragen"),
        ("die kognitiv-\nemotionalen Prozesse", "die kognitiv-emotionalen Prozesse"),
        ("die räumlich-\nzeitlichen Muster", "die räumlich-zeitlichen Muster"),
        ("die militär-\npolitischen Ziele", "die militär-politischen Ziele"),
        (
            "die deutsch-französisch-\npolnischen Gespräche",
            "die deutsch-französisch-polnischen Gespräche",
        ),
        (
            "die deutsch-\nfranzösisch-polnischen Gespräche",
            "die deutsch-französisch-polnischen Gespräche",
        ),
        (  # the last part before the line end decides, not the first: "politisch"
            "die Ost-West-politisch-\nmilitärischen Spannungen",
            "die Ost-West-politisch-militärischen Spannungen",
        ),
    ],
)
def test_german_an_adjective_pair_keeps_its_hyphen(printed: str, spoken: str) -> None:
    assert read_de(printed) == [spoken]


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("Die Wirtschaftlich-\nkeit sinkt.", "Die Wirtschaftlichkeit sinkt."),
        ("Das ist natür-\nlich gut.", "Das ist natürlich gut."),
        ("die tech-\nnischen Maßnahmen", "die technischen Maßnahmen"),
        ("die gesell-\nschaftlichen Fragen", "die gesellschaftlichen Fragen"),  # "ell", narrowed
        ("die mittelal-\nterlichen Städte", "die mittelalterlichen Städte"),  # after: stem 3
        ("die einzig-\nartigen Funde", "die einzigartigen Funde"),  # after: stem 3
        ("die al-\nternative Lösung", "die alternative Lösung"),  # before: stem 0
        ("fertig-\nstellen", "fertigstellen"),  # "ell" narrowed
        ("die rot-\ngrüne Koalition", "die rotgrüne Koalition"),  # no ending: left out
        ("Deutsch-\nfranzösische Gespräche", "Deutschfranzösische Gespräche"),  # capital
        (
            "die deutsch-\nfranzösisch Gespräche",
            "die deutschfranzösisch Gespräche",
        ),  # no inflection
    ],
)
def test_german_these_are_no_adjective_pair(printed: str, spoken: str) -> None:
    assert read_de(printed) == [spoken]


@pytest.mark.parametrize("ending", ADJECTIVE_ENDINGS)
@pytest.mark.parametrize("inflection", INFLECTIONS)
def test_german_each_ending_and_inflection_with_its_stem_minimums(
    ending: str, inflection: str
) -> None:
    # A vowel keeps rule 4 from deciding before the stem lengths matter, even for "sch".
    assert read_de(f"bad{ending}-\nfghk{ending}{inflection}") == [
        f"bad{ending}-fghk{ending}{inflection}"
    ]
    assert read_de(f"ba{ending}-\nfghk{ending}{inflection}") == [
        f"ba{ending}fghk{ending}{inflection}"
    ]
    assert read_de(f"bad{ending}-\nfgh{ending}{inflection}") == [
        f"bad{ending}fgh{ending}{inflection}"
    ]


def test_the_endings_and_inflections_are_the_planned_ones() -> None:
    assert ADJECTIVE_ENDINGS == (
        "sch", "lich", "ig", "al", "iv", "iell", "uell", "rell", "nell", "mell", "är",
    )  # fmt: skip
    assert INFLECTIONS == ("e", "en", "er", "es", "em")


def test_german_adjective_pair_reason() -> None:
    document = make_document([(BlockKind.PARAGRAPH, "die deutsch-\nfranzösischen")], "de")
    (edit,) = STEP.find(document, DE)
    assert edit.span == Span(0, 12, 13)
    assert edit.reason == (
        'hyphen at a line end kept, read as one word: "deutsch-französischen" (an adjective pair)'
    )


def test_german_the_document_spelling_comes_before_the_adjective_pair() -> None:
    assert read_de("die deutsch-\nfranzösischen und deutschfranzösischen") == [
        "die deutschfranzösischen und deutschfranzösischen"
    ]


def test_english_has_no_adjective_pair_rule() -> None:
    assert read("The deutsch-\nfranzösischen case.") == ["The deutschfranzösischen case."]
    assert not HYPHEN_WORDS["en"].adjective_pairs


# The veto of TeX's American patterns on rule 6 (ADR 0003, #1870, #1336). A document shows
# it was set with these patterns: the words its own spelling joins (rule 3) were broken where
# the patterns allow. Each pair below is printed whole and split where the patterns allow;
# there are 20 of them, as many as the switch needs (#1888).
ON_POINTS = [
    ("information", "infor-\nmation"),
    ("language", "lan-\nguage"),
    ("different", "dif-\nferent"),
    ("research", "re-\nsearch"),
    ("understanding", "un-\nderstanding"),
    ("computer", "com-\nputer"),
    ("system", "sys-\ntem"),
    ("contribution", "contri-\nbution"),
    ("example", "exam-\nple"),
    ("important", "impor-\ntant"),
    ("significant", "sig-\nnificant"),
    ("particular", "partic-\nular"),
    ("distribution", "distri-\nbution"),
    ("experiment", "exper-\niment"),
    ("representation", "represen-\ntation"),
    ("structure", "struc-\nture"),
    ("performance", "perfor-\nmance"),
    ("analysis", "analy-\nsis"),
    ("frequency", "fre-\nquency"),
    ("calculation", "calcu-\nlation"),
]
# ... and split where they do not (British breaks, say): "natu-ral", "pro-cess"
OFF_POINTS = [
    ("natural", "natu-\nral"),
    ("process", "pro-\ncess"),
    ("knowledge", "know-\nledge"),
    ("progress", "pro-\ngress"),
    ("takeover", "take-\nover"),
]
TEX_SET = " ".join(f"{whole} {split}" for whole, split in ON_POINTS)
# The switch's other condition (#2097): the file names a TeX program as its Creator or
# Producer. The tests of the share and the count state one, so they test those alone.
TEX = "pdfTeX-1.40.25"
TEX_FILE = Metadata(producer=TEX)
NOT_TEX_SET = " ".join(f"{whole} {split}" for whole, split in OFF_POINTS * 4)


def test_1336_a_hyphen_the_patterns_have_no_break_for_is_kept_on_a_tex_set_document() -> None:
    assert read(TEX_SET, "a burn-\nin period", producer=TEX)[1] == "a burn-in period"


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        # the four corpus misses the patterns fix (docs/research/word-knowledge.md, Q3)
        ("models (domain-\nadaptive pre-training)", "models (domain-adaptive pre-training)"),
        ("the domain-\nadapted model", "the domain-adapted model"),
        ("a content-\naddressable memory", "a content-addressable memory"),
        ("the data passed-\nthrough the plot", "the data passed-through the plot"),
        ("a follow-\nup study", "a follow-up study"),
        # where the patterns allow the break, rule 6 joins as before
        ("the set-\nup of it", "the setup of it"),
        ("a bet-\nter one", "a better one"),
        ("chil-\ndren", "children"),
    ],
)
def test_the_patterns_veto_a_join_on_a_tex_set_document(printed: str, spoken: str) -> None:
    assert read(TEX_SET, printed, producer=TEX)[1] == spoken


def test_the_veto_says_why_the_hyphen_is_kept() -> None:
    reasons = [reason for _, reason in edits_of(TEX_SET, "a burn-\nin period", producer=TEX)]
    assert reasons[-1] == (
        'hyphen at a line end kept, read as one word: "burn-in" '
        "(TeX's American hyphenation patterns allow no break there)"
    )


def test_a_document_whose_joins_miss_the_pattern_points_reads_as_without_the_patterns() -> None:
    assert read(NOT_TEX_SET, "a burn-\nin period", producer=TEX)[1] == "a burnin period"
    assert (
        read(NOT_TEX_SET, "a content-\naddressable memory", producer=TEX)[1]
        == "a contentaddressable memory"
    )


def test_a_document_with_too_few_joins_its_spelling_settles_reads_as_without_the_patterns() -> None:
    # 19 joins on the patterns' breaks are too few, 20 are enough (#1888)
    few = " ".join(f"{whole} {split}" for whole, split in ON_POINTS[:19])
    enough = " ".join(f"{whole} {split}" for whole, split in ON_POINTS[:20])
    assert read(few, "a burn-\nin period", producer=TEX)[1] == "a burnin period"
    assert read(enough, "a burn-\nin period", producer=TEX)[1] == "a burn-in period"
    assert read("a burn-\nin period", producer=TEX) == ["a burnin period"]


def test_the_switch_needs_95_in_100_of_the_spelling_joins_on_pattern_points() -> None:
    # 19 on points and 1 off is 95 in 100: on; 18 and 1 is under it: off. 37 and 2 has
    # enough joins (#1888) and still falls under the share: off
    on = " ".join(["information", *["infor-\nmation"] * 19, "natural natu-\nral"])
    off = " ".join(["information", *["infor-\nmation"] * 18, "natural natu-\nral"])
    under = " ".join(["information", *["infor-\nmation"] * 37, "natural", *["natu-\nral"] * 2])
    assert read(on, "a burn-\nin period", producer=TEX)[1] == "a burn-in period"
    assert read(off, "a burn-\nin period", producer=TEX)[1] == "a burnin period"
    assert read(under, "a burn-\nin period", producer=TEX)[1] == "a burnin period"


def test_only_joins_the_spelling_settles_count_for_the_switch() -> None:
    # rule 6's own joins and the hyphens rule 3 keeps are no evidence of the typesetter
    joins_by_rule_6 = " ".join(split for _, split in ON_POINTS)
    kept = " ".join(["pre-training pre-\ntraining"] * len(ON_POINTS))
    assert read(joins_by_rule_6, "a burn-\nin period", producer=TEX)[1] == "a burnin period"
    assert read(kept, "a burn-\nin period", producer=TEX)[1] == "a burnin period"


def test_the_switch_is_one_for_the_whole_document() -> None:
    assert read("a burn-\nin period", "x", TEX_SET, producer=TEX)[0] == "a burn-in period"


def test_the_patterns_never_join_a_hyphen_a_rule_keeps() -> None:
    printed = [
        "a non-\nEnglish one",
        "self-\naware",
        "x-\naxis",
        "domain-\nbased",
        "pre-\nand post-",
    ]
    assert read(TEX_SET, *printed, producer=TEX)[1:] == read(*printed)


def test_german_has_no_patterns() -> None:
    assert read_de(TEX_SET, "a burn-\nin period", producer=TEX)[1] == "a burnin period"
    assert not HYPHEN_WORDS["de"].tex_patterns
    assert HYPHEN_WORDS["en"].tex_patterns


def test_british_english_takes_the_patterns_when_its_document_was_set_with_them() -> None:
    document = make_document(
        [(BlockKind.PARAGRAPH, TEX_SET + " a burn-\nin period")], "en-GB", metadata=TEX_FILE
    )
    script = apply_edits(document, STEP.find(document, StepContext("en-GB")))
    assert spoken_text(script).endswith("a burn-in period")


def test_a_word_of_other_letters_than_a_to_z_is_joined_as_before() -> None:
    # the patterns know only a to z; a break next to another letter is not theirs to judge
    assert read(TEX_SET, "the na-\nïve one", producer=TEX)[1] == "the naïve one"
    assert read(TEX_SET, "Schrö-\ndinger", producer=TEX)[1] == "Schrödinger"


def test_the_veto_reads_the_same_on_a_second_run() -> None:
    document = make_document(
        [(BlockKind.PARAGRAPH, TEX_SET + " a burn-\nin period")], metadata=TEX_FILE
    )
    first = run_steps(document, EN, strict=True).script()
    again = rebuilt_from_script(document, first)
    second = run_steps(again, EN, strict=True).script()
    assert spoken_text(first) == spoken_text(second)
    assert spoken_text(first).endswith("a burn-in period")


# The switch's first condition (#2097): the file names a TeX program as its Creator or
# Producer. InDesign breaks words where TeX's American patterns do too often enough to pass
# the share ("strat-egies", "argu-ably" in the eLife paper: 33 of its 34 joins fit them).
def test_2097_a_document_indesign_set_is_joined_as_without_the_patterns() -> None:
    printed = (TEX_SET, "the strat-\negies and a burn-\nin period")
    indesign = {"creator": "Adobe InDesign 15.1 (Windows)", "producer": "Adobe PDF Library 15.0"}
    assert read(*printed, **indesign)[1] == "the strategies and a burnin period"


def test_2097_a_document_tex_set_keeps_the_hyphen_the_patterns_have_no_break_for() -> None:
    printed = (TEX_SET, "the strat-\negies and a burn-\nin period")
    assert read(*printed, producer=TEX)[1] == "the strat-egies and a burn-in period"


def test_2097_a_document_that_names_no_program_is_joined_as_without_the_patterns() -> None:
    # an EPUB, a Markdown or text file, a PDF without the fields: the patterns never decide
    printed = (TEX_SET, "the strat-\negies and a burn-\nin period")
    assert read(*printed)[1] == "the strategies and a burnin period"


@pytest.mark.parametrize(
    ("creator", "producer"),
    [
        # as the corpus PDFs state them (#2097)
        ("LaTeX with hyperref", "pdfTeX-1.40.25"),
        ("LaTeX via pandoc", "LuaTeX-1.24.0"),
        ("", "XeTeX 0.99998"),
        ("", "LuaHBTeX, Version 1.15.0 (TeX Live 2022)"),
        ("arXiv GenPDF (tex2pdf:57610bc)", "pikepdf 8.15.1"),
        ("tectonic", "xdvipdfmx (0.1)"),
        # the other names the ruling gives, each alone and in another case
        ("", "dvipdfm 0.13.2d"),
        ("dvips(k) 5.999", "GPL Ghostscript 10.02.1"),
        ("TECTONIC", ""),
        ("", "PDFTEX"),
    ],
)
def test_2097_a_file_that_names_a_tex_program_takes_the_switch(creator: str, producer: str) -> None:
    printed = (TEX_SET, "a burn-\nin period")
    assert read(*printed, creator=creator, producer=producer)[1] == "a burn-in period"


@pytest.mark.parametrize(
    ("creator", "producer"),
    [
        ("Adobe InDesign 15.1 (Windows)", "Adobe PDF Library 15.0"),
        ("Microsoft® Word for Microsoft 365", "Microsoft® Word for Microsoft 365"),
        ("Writer", "LibreOffice 7.6"),
        ("", "Skia/PDF m120"),
        # "tex" inside a word is no TeX program
        ("", "Texas Instruments PDF"),
        ("", "Apache FOP Version 2.9"),
    ],
)
def test_2097_a_file_that_names_no_tex_program_never_takes_the_switch(
    creator: str, producer: str
) -> None:
    printed = (TEX_SET, "a burn-\nin period")
    assert read(*printed, creator=creator, producer=producer)[1] == "a burnin period"


def test_2097_the_veto_reads_the_same_on_a_second_run_of_an_indesign_set_document() -> None:
    indesign = Metadata(creator="Adobe InDesign 15.1 (Windows)", producer="Adobe PDF Library 15.0")
    document = make_document(
        [(BlockKind.PARAGRAPH, TEX_SET + " the strat-\negies")], metadata=indesign
    )
    first = run_steps(document, EN, strict=True).script()
    second = run_steps(rebuilt_from_script(document, first), EN, strict=True).script()
    assert spoken_text(first) == spoken_text(second)
    assert spoken_text(first).endswith("the strategies")


# Property tests: words joined mostly by line-end hyphens, so most examples exercise the rule
# (about 3 in 4 propose an edit; the Unicode tests reach about the same).
WORDS = ["ab", "cd", "x", "Ab", "and", "self", "based", "pre", "pre-train", "1", ".", "ﬁ",
         "Kl\N{DIAERESIS}a", "Garc\N{ACUTE ACCENT}\N{LATIN SMALL LETTER DOTLESS I}"]  # fmt: skip
GAPS = ["-\n", "-\n", "-\n", "\N{HYPHEN}\n", " ", "\n", "-", " -\n", "-\n-\n"]
texts = st.lists(st.tuples(st.sampled_from(WORDS), st.sampled_from(GAPS)), max_size=8).map(
    lambda pairs: "".join(word + gap for word, gap in pairs)
)


@given(st.lists(texts, min_size=1, max_size=3))
def test_the_step_keeps_the_contract_on_any_text(blocks: list[str]) -> None:
    document = make_document([(BlockKind.PARAGRAPH, text) for text in blocks])
    check_text_step(STEP, [document], allow_ask=False)


# German words with umlauts, ß and the German conjunctions, so the German paths are reached
GERMAN_WORDS = ["Bun", "des", "und", "oder", "bzw.", "Über", "ße", "Pandemie", "E", "PDF",
                "19", "noch", "Kinder", "bis", "zu", "Grundverord", "nung", "deutsch",
                "französischen", "sozial", "e"]  # fmt: skip
german_texts = st.lists(
    st.tuples(st.sampled_from(GERMAN_WORDS), st.sampled_from(GAPS)), max_size=8
).map(lambda pairs: "".join(word + gap for word, gap in pairs))


@given(st.lists(german_texts, min_size=1, max_size=3))
def test_the_step_keeps_the_contract_on_any_german_text(blocks: list[str]) -> None:
    document = make_document([(BlockKind.PARAGRAPH, text) for text in blocks], "de")
    check_text_step(STEP, [document], allow_ask=False)


LOWER = "bcdfghklmnprstvwzäöü"
lower_stems = st.text(LOWER, min_size=4, max_size=8)
capital_parts = st.tuples(st.sampled_from("BDFGKLMPRSTVWZ"), st.text(LOWER, min_size=1, max_size=6))


@given(capital_parts, capital_parts, lower_stems)
def test_german_a_hyphenated_word_before_a_lower_case_rest_is_joined(
    first: tuple[str, str], second: tuple[str, str], rest: str
) -> None:
    """#240: the last part is a capital part (no chain word), the rest is lower case."""
    head, tail = "".join(first), "".join(second)
    assert read_de(f"Die {head}-{tail}-\n{rest} gilt.") == [f"Die {head}-{tail}{rest} gilt."]


@given(
    st.text(LOWER, min_size=3, max_size=6),
    st.sampled_from(ADJECTIVE_ENDINGS),
    lower_stems,
    st.sampled_from(ADJECTIVE_ENDINGS),
    st.sampled_from(INFLECTIONS),
)
def test_german_an_adjective_pair_keeps_its_hyphen_on_any_stems(
    stem: str, ending: str, stem_after: str, ending_after: str, inflection: str
) -> None:
    """#223: both parts lower case, the stems at least 3 and 4 letters long."""
    before, after = stem + ending, stem_after + ending_after + inflection
    assert read_de(f"die {before}-\n{after} Sache") == [f"die {before}-{after} Sache"]
    # English keeps only the compounds already decided by rule 4, such as "bbbsch".
    hyphen = "" if any(c in "aeiouyäöü" for c in before) else "-"
    assert read(f"the {before}-\n{after} thing") == [f"the {before}{hyphen}{after} thing"]


@given(st.lists(texts, min_size=1, max_size=3))
def test_only_hyphens_and_line_breaks_after_them_are_removed(blocks: list[str]) -> None:
    document = make_document([(BlockKind.PARAGRAPH, text) for text in blocks])
    for edit in STEP.find(document, EN):
        text = blocks[edit.span.block]
        removed = text[edit.span.start : edit.span.end]
        assert removed in ("-\n", "\N{HYPHEN}\n", "\n")
        assert text[edit.span.end - 2] in "-\N{HYPHEN}"  # the line break follows a hyphen
    script = apply_edits(document, STEP.find(document, EN))
    for index, text in enumerate(blocks):
        spoken = "".join(piece.text for piece in script if piece.span.block == index)
        assert re.sub(r"[\W_]", "", spoken) == re.sub(r"[\W_]", "", text)  # every letter kept


# The corpus papers.


@cache
def document(paper: Path) -> Document:
    return build_document(extract_pdf(paper))


def readings_by_rule(doc: Document) -> list[tuple[str, str, str]]:
    """(word before, word after, reading) for each line-end hyphen the step looks at."""
    context = StepContext(doc.language)  # the German paper by the German rule (#235)
    edits = {(e.span.block, e.span.start, e.span.end) for e in STEP.find(doc, context)}
    found = []
    for index, block in enumerate(doc.blocks):
        if block.kind in SKIPPED_KINDS:
            continue
        for match in re.finditer(r"[-\N{HYPHEN}]\n", block.text):
            at = match.start()
            before = re.search(r"\S*\Z", block.text[: at + 1])
            after = re.match(r"\S*", block.text[at + 2 :])
            assert before is not None
            assert after is not None
            if (index, at, at + 2) in edits:
                reading = "join"
            elif (index, at + 1, at + 2) in edits:
                reading = "keep"
            else:
                reading = "none"
            found.append((before.group(), after.group(), reading))
    return found


@pytest.mark.parametrize("paper", PAPERS, ids=[paper.stem for paper in PAPERS])
def test_every_corpus_line_end_hyphen_reads_as_checked_by_hand(paper: Path) -> None:
    readings = readings_of(paper)
    (expected,) = [p["hyphens"] for p in readings["paper"] if p["name"] == paper.stem]
    misses = {
        (m["before"], m["after"]): m["rule_gives"]
        for m in readings.get("miss", [])
        if m["paper"] == paper.stem
    }
    got = readings_by_rule(document(paper))
    assert [(b, a) for b, a, _ in got] == [(b, a) for b, a, _ in expected]
    for (before, after, reading), (_, _, truth) in zip(got, expected, strict=True):
        want = misses.get((before, after), truth)
        assert reading == want, f"{before!r} / {after!r}: rule reads {reading}, want {want}"


def test_the_readings_file_covers_every_paper_and_the_misses_are_real() -> None:
    named = sorted(p["name"] for readings in (READINGS, READINGS_DE) for p in readings["paper"])
    assert named == [paper.stem for paper in PAPERS]
    for readings, total, most in ((READINGS, 653, 4), (READINGS_DE, 308, 0)):
        assert sum(len(p["hyphens"]) for p in readings["paper"]) == total
        for miss in readings.get("miss", []):
            (paper,) = [p for p in readings["paper"] if p["name"] == miss["paper"]]
            pair = (miss["before"], miss["after"])
            truths = {r for b, a, r in paper["hyphens"] if (b, a) == pair}
            assert truths, miss
            assert miss["rule_gives"] not in truths, miss
        # the rule may get better, never worse: `most` on the papers read before the ones in
        # MISSES_BROUGHT, each of those at most its own
        misses = readings.get("miss", [])
        assert len([m for m in misses if m["paper"] not in MISSES_BROUGHT]) <= most
        for name, brought in MISSES_BROUGHT.items():
            assert len([m for m in misses if m["paper"] == name]) <= brought


CASES = [
    (language, case["printed"], case["spoken"])
    for language, readings in (("en", READINGS), ("de", READINGS_DE))
    for case in readings.get("case", [])
]


@pytest.mark.parametrize(("language", "printed", "spoken"), CASES)
def test_each_written_case_reads_as_given_on_both_runs(
    language: str, printed: str, spoken: str
) -> None:
    document = make_document([(BlockKind.PARAGRAPH, printed)], language)
    context = StepContext(language)
    first = run_steps(document, context, strict=True).script()
    second = run_steps(rebuilt_from_script(document, first), context, strict=True).script()
    assert (spoken_text(first), spoken_text(second)) == (spoken, spoken)


# A paper that came into the corpus with misses of its own (#1697): the rule reads 3 of the
# Jones paper's 35 line-end hyphens differently from the hand-checked reading (#1950), and 1
# of the eLife paper's 65, hyphenated by InDesign (#1871, #2097), and 3 of the philosophy
# paper's 270, hyphenated by Word, all in web addresses (#468).
MISSES_BROUGHT = {
    "arxiv2021-jones-scaling-laws": 3,
    "elife2026-fine-theory": 1,
    "zfpp2026-bartmann-klimaethik": 3,
}


def truth_sentences() -> list[tuple[Path, str]]:
    found = []
    for paper in PAPERS:
        path = TESTS / "corpus" / "truth" / f"{paper.stem}.toml"
        truth = tomllib.loads(path.read_text("utf-8"))
        found += [(paper, i["text"]) for i in truth["verbatim"] if i["where"] == "hyphenation"]
    return found


SENTENCES = truth_sentences()


@pytest.mark.parametrize(
    ("paper", "sentence"), SENTENCES, ids=[f"{p.stem}-{t[:20]}" for p, t in SENTENCES]
)
def test_the_hyphenation_truth_sentences_read_word_for_word(paper: Path, sentence: str) -> None:
    doc = document(paper)
    script = run_steps(doc, StepContext(doc.language), (UnicodeStep(), STEP), strict=True).script()
    blocks = [
        spoken_text(piece for piece in script if piece.span.block == index)
        for index in range(len(doc.blocks))
    ]
    assert any(sentence in block for block in blocks), sentence


def test_twelve_papers_have_a_hyphenation_truth_sentence() -> None:
    # the German paper's since #235, Jones's since #1697, regMMD's since #1698, Qiu's since
    # #1699, the eLife paper's since #1871, the philosophy paper's since #468
    assert len({paper for paper, _ in SENTENCES}) == 12


def test_characters_and_hyphenation_run_last() -> None:
    """D-150: a one-character fix placed earlier would block the rules after it. Only the
    caption colon (#1781, #1792) and the move steps come after them (#213): an added colon
    and a move change no printed text, so they block no rule."""
    inline = [step.id for step in BUILT_IN_STEPS if step.stage is not Stage.MOVE]
    assert inline[-3:] == ["unicode-clean-up", "line-end-hyphens", "caption-pauses"]
    assert [step.id for step in BUILT_IN_STEPS][-1] == "footnote-places"


@given(st.lists(texts, min_size=1, max_size=3))
def test_the_patterns_only_ever_keep_a_hyphen_rule_6_would_join(blocks: list[str]) -> None:
    document = make_document(
        [(BlockKind.PARAGRAPH, text) for text in [TEX_SET, *blocks]], metadata=TEX_FILE
    )
    with_veto = {edit.span: edit for edit in STEP.find(document, EN)}
    with patch.object(hyphens, "VETO_MIN_JOINS", 10**9):
        without = {edit.span: edit for edit in STEP.find(document, EN)}
    joins_kept = {
        (span.block, span.start) for span in set(without) - set(with_veto)
    }  # a join's span starts at the hyphen
    keeps_added = {(span.block, span.start - 1) for span in set(with_veto) - set(without)}
    assert joins_kept == keeps_added
    for span, edit in with_veto.items():
        if span in without:
            assert edit == without[span]
        else:
            assert "patterns" in edit.reason


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("They develop-\n\u00adment tools.", "They development tools."),
        ("They develop-\n\u00ad\nment tools.", "They development tools."),
        ("The pre-\n\u00ad\n5 row.", "The pre-5 row."),
        ("The x-\n\u00ad\naxis.", "The x-axis."),
    ],
)
def test_a_soft_hyphen_that_starts_the_next_line_hides_no_word(printed: str, spoken: str) -> None:
    # the Unicode step takes it away, so a second run sees the word right there (#3034)
    document = make_document([(BlockKind.PARAGRAPH, printed)], "en")
    first = run_steps(document, StepContext("en"), strict=True)
    second = run_steps(
        rebuilt_from_script(document, first.script()), StepContext("en"), strict=True
    )
    assert (spoken_text(first.script()), spoken_text(second.script())) == (spoken, spoken)
