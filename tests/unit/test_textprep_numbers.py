# ruff: noqa: RUF001
# (minus signs, dashes and Greek letters are what these rules are about)
"""Numbers the voice reads wrong (TP-09, TP-13, #67): unit cases and properties of `NumbersStep`."""

import datetime
import re
import tomllib
import unicodedata
from collections.abc import Callable
from pathlib import Path

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from linear_time import assert_linear
from notation_texts import notation_documents

from sci2audio.core import Block, BlockKind, Document, EditKind, Span, apply_edits
from sci2audio.testing import check_text_step, make_document, rebuilt_from_script
from sci2audio.textprep import NumbersStep, StepContext, run_steps, spoken_text
from sci2audio.textprep.characters import _shown as read_by_a_second_run
from sci2audio.textprep.numbers import find_numbers

EN = StepContext("en")
STEP = NumbersStep()


def read(text: str, kind: BlockKind = BlockKind.PARAGRAPH) -> str:
    document = make_document([(kind, text)])
    return spoken_text(apply_edits(document, STEP.find(document, EN)))


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # N1 minus sign
        ("r = −.32", "r = minus .32"),
        ("(−0.5, 1.1)", "(minus 0.5, 1.1)"),
        ("from − 3", "from minus 3"),
        ("N − 1", "N minus 1"),
        ("\u20123 dB", "minus 3 dB"),
        # #527: an arrow printed as two glyphs is one arrow, glued or spaced, never "minus"
        ("β ←− 0 and S −→ ε", "β ← 0 and S → ε"),
        ("X −→ α", "X → α"),
        ("X−→α∈R and (α−→β)∈τ", "X→α∈R and (α→β)∈τ"),
        ("a ←−→ b and x ←−5", "a ↔ b and x ←5"),
        # ... and a longer one, with more minus signs (#593)
        ("X −−→ α and Y ←−− β", "X → α and Y ← β"),
        ("X ←−−→ Y and −−→AB", "X ↔ Y and →AB"),
        ("b ←−−1", "b ←1"),
        # #590: a long double arrow printed as "=" and an arrow is one arrow, never "equals"
        ("so A =⇒ B", "so A ⇒ B"),
        ("A=⇒B and C⇐=D", "A⇒B and C⇐D"),
        ("P ⇐=⇒ Q and P⇐⇒Q", "P ⇔ Q and P⇔Q"),
        ("A ==⇒ B and C ⇐== D and ⇐=1", "A ⇒ B and C ⇐ D and ⇐1"),
        # ... and an "=" with no double arrow beside it is left as printed
        ("x = 3, a == b, y ≤ 2, z => w, ⇒ and ⇔", "x = 3, a == b, y ≤ 2, z => w, ⇒ and ⇔"),
        # ... and a minus sign glued to a closing bracket is left as printed (an inverse
        # whose raise was lost, or "f(x) minus 1": the voice says "minus" either way, #589)
        (
            "(I − P)−1 and f(x)−1 and [A]−1 and {B}−2",
            "(I − P)−1 and f(x)−1 and [A]−1 and {B}−2",
        ),
        ("(a) − 1 and x −1", "(a) minus 1 and x minus 1"),
        # N2 ranges
        ("aged 3–5 years", "aged 3 to 5 years"),
        ("3 – 5", "3 to 5"),
        ("1.2–3.4", "1.2 to 3.4"),
        ("2010–15", "2010 to 15"),
        ("−3–3", "minus 3 to 3"),
        ("3—5", "3 to 5"),
        ("pages 3615– 3620", "pages 3615 to 3620"),
        ("lines 4–\n5", "lines 4 to 5"),
        ("18-25 years", "18 to 25 years"),
        ("Rows 2-9", "Rows 2 to 9"),
        ("1-2% of", "1 to 2% of"),
        ("aged 18-\n25", "aged 18 to 25"),
        # N3 four-digit counts
        ("1234 participants", "1,234 participants"),
        ("n = 1234", "n = 1,234"),
        ("N ≥ 1905", "N ≥ 1,905"),
        ("1999 participants", "1,999 participants"),
        ("the 1234 cells", "the 1,234 cells"),
        ("2050 people", "2,050 people"),
        ("1905 children", "1,905 children"),
        # ... and before a sign or the word a second run sees for it, unless year-like (#844)
        ("1234 = A", "1,234 = A"),
        ("1234×", "1,234×"),
        ("1234x larger", "1,234x larger"),
        ("1234 times", "1,234 times"),
        ("2019 = A", "2019 = A"),
        ("2019 equals A", "2019 equals A"),
        ("1234 == A", "1234 == A"),
        # N4 trailing zeros
        ("2.50", "2 point 5 0"),
        ("1.00", "1 point 0 0"),
        ("CC BY 4.0", "CC BY 4 point 0"),
        ("1,234.50", "1,234 point 5 0"),
        # ... but a label's or a version's parts are whole numbers (#150)
        ("Section 3.10", "Section 3 point 10"),
        ("Fig. 2.10", "Fig. 2 point 10"),
        ("Sections 3.10, 3.20 and 4.10", "Sections 3 point 10, 3 point 20 and 4 point 10"),
        ("Python 3.10", "Python 3 point 10"),
        ("MATLAB 9.10 and SPSS 28.0", "MATLAB 9 point 10 and SPSS 28 point 0"),
        ("section 3.10", "section 3 point 10"),
        ("python 3.10", "python 3 point 1 0"),
        ("a value of 3.10", "a value of 3 point 1 0"),
        ("Python gave 2.50", "Python gave 2 point 5 0"),
        ("Section 2 and 3.10", "Section 2 and 3 point 10"),
        ("Eq. (2.10)", "Eq. (2 point 10)"),
        ("Eqs. (2.10) and (3.10)", "Eqs. (2 point 10) and (3 point 10)"),
        ("Python 3.10, 3.20 and 0.50", "Python 3 point 10, 3 point 20 and 0 point 5 0"),
        # a value after a word of the label list is no label: only structural labels count,
        # and a whole part 0 or a fraction starting with 0 is a measure's (#150)
        ("at a significance level 0.050", "at a significance level 0 point 0 5 0"),
        ("the alpha level 0.10 was used", "the alpha level 0 point 1 0 was used"),
        ("with step 0.010 and", "with step 0 point 0 1 0 and"),
        ("a phase 0.50 rad", "a phase 0 point 5 0 rad"),
        ("condition number 1.20", "condition number 1 point 2 0"),
        ("Section 1.050", "Section 1 point 0 5 0"),
        ("Section 0.10", "Section 0 point 1 0"),
        ("Section 3.0", "Section 3 point 0"),
        # ... nor a later value after a comma, unless it has the label's shape
        ("In Section 2, 0.50 of the", "In Section 2, 0 point 5 0 of the"),
        ("In Section 2, 1.50 of the", "In Section 2, 1 point 5 0 of the"),
        ("Model 1, 0.50 of variance", "Model 1, 0 point 5 0 of variance"),
        ("Section 3.10, 12.50 of the", "Section 3 point 10, 12 point 5 0 of the"),
        # ... and through a range both ends are labels (#1380)
        ("Sections 3.10–3.20", "Sections 3 point 10 to 3 point 20"),
        ("Table 1.10–1.20", "Table 1 point 10 to 1 point 20"),
        ("Sections 3.10-3.20", "Sections 3 point 10 to 3 point 20"),
        ("Sections 3.10 – 3.20", "Sections 3 point 10 to 3 point 20"),
        ("Chapters 1.10—1.20", "Chapters 1 point 10 to 1 point 20"),
        ("Fig. 2.10–2.20", "Fig. 2 point 10 to 2 point 20"),
        ("Section 3.10–4.10", "Section 3 point 10 to 4 point 10"),
        ("Sections 3.10 to 3.20", "Sections 3 point 10 to 3 point 20"),
        ("Sections 3.10 through 3.20", "Sections 3 point 10 through 3 point 20"),
        ("Pages 1.10–1.20", "Pages 1 point 10 to 1 point 20"),
        ("Sections 3.10–3.20 and 4.10", "Sections 3 point 10 to 3 point 20 and 4 point 10"),
        ("Sections 3.10 and 3.20–3.30", "Sections 3 point 10 and 3 point 20 to 3 point 30"),
        ("Sections 3.10–12", "Sections 3 point 10 to 12"),
        ("Sections 2.5–2.10", "Sections 2.5 to 2 point 10"),
        ("Python 3.10–3.12", "Python 3 point 10 to 3.12"),
        ("Eqs. (2.10)–(3.10)", "Eqs. (2 point 10)–(3 point 10)"),
        ("Sections 3.20–3.10", "Sections 3 point 20 to 3 point 10"),
        # ... but a value range, a hyphen that is no range and a minus stay as they were
        ("values 3.10–3.20 here", "values 3.10 to 3.20 here"),
        ("a range of 3.10–3.20 m", "a range of 3.10 to 3.20 m"),
        ("In Section 2, 1.50–2.50 of the runs", "In Section 2, 1.50 to 2.50 of the runs"),
        ("Sections 0.10–0.20", "Sections 0.10 to 0.20"),
        ("Sections 3.10 − 3.20", "Sections 3 point 10 minus 3 point 2 0"),
        ("Sections 3.20-3.10", "Sections 3.20-3.10"),
        ("Sections 3.10 - 3.20", "Sections 3.10 - 3.20"),
        ("Sections 3 point 10 to 3 point 20", "Sections 3 point 10 to 3 point 20"),
        # N5, N6 powers
        ("10⁶", "10 to the power of 6"),
        ("1.5 × 10⁻⁴", "1.5 × 10 to the power of minus 4"),
        ("2⁻³", "2 to the power of minus 3"),
        ("10^6 and 10^-4", "10 to the power of 6 and 10 to the power of minus 4"),
        ("2^{10} and 2^(−3)", "2 to the power of 10 and 2 to the power of minus 3"),
        ("3 × 10−4", "3 × 10 to the power of minus 4"),
        ("1.5×10−6", "1.5×10 to the power of minus 6"),
        ("x² and y³ and zⁿ", "x squared and y cubed and zⁿ"),
        ("σ² and x⁴", "σ squared and x to the power of 4"),
        ("x^2 and e^(−5)", "x squared and e to the power of minus 5"),
        # N7 ratios
        ("a 3:1 ratio", "a 3 to 1 ratio"),
        ("1:100 dilution", "1 to 100 dilution"),
        ("1:10 at room temperature", "1 to 10 at room temperature"),
        ("Journal 8:64", "Journal 8 to 64"),  # a volume and page without a range: a ratio
        # N8 fractions
        ("1/2 and 2/3", "1 half and 2 thirds"),
        ("3/4 of them", "3 quarters of them"),
        ("1/10 the size", "1 tenth the size"),
        ("17/20 passed", "17 out of 20 passed"),
        ("0/5", "0 out of 5"),
        ("5/5", "5 out of 5"),
        # N9 ISO dates
        ("on 2019-03-12", "on 12 March 2019"),
        ("2020-02-29", "29 February 2020"),
        # N10 grouped digits
        ("50\u2009000 cells", "50,000 cells"),
        ("50\u202f000 and 12\u00a0345", "50,000 and 12,345"),
        ("1 000 000 reads", "1,000,000 reads"),
        # R1 Roman numerals
        ("Fig. II and Exp. III", "Fig. 2 and Exp. 3"),  # short keywords (#132)
        ("Sec. IV, Figs. I/II", "Sec. 4, Figs. 1 and 2"),
        ("Fig.II shows", "Fig.2 shows"),
        ("World War II", "World War 2"),
        ("Phase III trials", "Phase 3 trials"),
        ("a Type I error", "a Type 1 error"),
        ("type II errors", "type 2 errors"),
        ("Phase I/II trial", "Phase 1 and 2 trial"),
        ("Stages I–III", "Stages 1 to 3"),
        # every dash joins a rising range alike; a lone letter after a dash that falls, that
        # is glued to a word or that a spaced dash and a copula set off is a word (#1231)
        ("Chapters I — V", "Chapters 1 to 5"),
        ("Chapters I-X and XII", "Chapters 1 to 10 and 12"),
        ("Section I–X is devoted to it", "Section 1 to 10 is devoted to it"),
        ("In Chapter II – I argue", "In Chapter 2 – I argue"),
        ("Chapter I – X-rays", "Chapter 1 – X-rays"),
        ("Chapter I–X-rays", "Chapter 1 to 10-rays"),  # an unspaced range dash, as on main
        ("See 'Chapters I – V'", "See 'Chapters 1 to 5'"),  # a quote is no possessive
        ("Chapters I–V-based, Parts I–X = 1", "Chapters 1 to 5-based, Parts 1 to 10 = 1"),
        ("Parts I―V and I‒V", "Parts 1 to 5 and 1 to 5"),  # every dash of #1239's list
        ("In Phase I – X marks it", "In Phase 1 – X marks it"),
        ("Chapter IV — V is short", "Chapter 4 — V is short"),
        ("Parts X — V are short", "Parts 10 — V are short"),
        ("Phases I and X, I–V's", "Phases 1 and 10, 1 to 5's"),  # no dash before the lone X
        # a full stop after each numeral of a list goes with its reading, as before a dash;
        # the last one's stays (#2089)
        ("Chapters I. and II. follow", "Chapters 1 and 2. follow"),
        ("Chapters I., II. and III. follow", "Chapters 1, 2 and 3. follow"),
        ("Chapters I./II. follow", "Chapters 1 and 2. follow"),
        ("Type I. And then, Chapter I., I argue", "Type 1. And then, Chapter 1., I argue"),
        # a lone letter used as a symbol after a list word or a comma is a letter (#2089)
        ("Phase I and X = 3, Phase I, X^2", "Phase 1 and X = 3, Phase 1, X squared"),
        ("Chapters I and V's themes", "Chapters 1 and 5's themes"),  # no symbol: a list
        ("Phases I and V are", "Phases 1 and 5 are"),
        ("Types I and II", "Types 1 and 2"),
        ("Chapter XII, Part IV", "Chapter 12, Part 4"),
        ("Studies XXXIX", "Studies 39"),
        # a ruler's number is an ordinal (#2713)
        ("Henry VIII and Pope John Paul II", "Henry the Eighth and Pope John Paul the Second"),
    ],
)
def test_numbers_read_as_said(printed: str, said: str) -> None:
    assert read(printed) == said


@pytest.mark.parametrize(
    "printed",
    [
        # read right by the voice (D-176)
        "1,234 and 10,000 and 12.5% and 0.001 and .050 and 3rd and the 1990s",
        "On 12 March 2019 and March 12, 2019",
        "In 2019 studies used the 2019 guidelines",
        "ACL 2023 is adopted from NAACL 2022",
        "we select 1000 examples and 1200 ms",
        "a GTX 1080 Ti and clinac 2300C/D",
        "In his seminal 1892 paper",
        "in 2019 was",
        # not ranges, minus signs or counts
        "the team won 3-1",
        "COVID-19 and 978-0-201 and 2019-13-45 and 2019-02-30",
        "X → α and x−1",  # a two-glyph arrow is one arrow now (#527): read as said, above
        "arXiv:2401.17620 and v1.2.0-beta",  # "v1.2.0" is "version 1 point 2 ..." (#2729)
        # times, chains, dates and fractions that have no reading right everywhere
        "at 10:30 and 9:05 am and 14:00 h",
        "12/03/2019 and 2019/2020 and 24/7 and 3/2",
        # one plain-space group could be two numbers; mixed separators are not one number
        "Table 2 000 and 12 345",
        "1 000\u2009000",
        # powers that are units (#68), statistics or footnote marks
        "5 m² and kg/m² and R² and 2019¹",
        "5\nm² and .05\nm² and 5\tm²",  # a line break after a number is a space too (#445)
        # a run of superscript signs is no power the voice could say
        "10⁶⁻⁴ and x⁶⁻⁴ and 2⁻³⁺¹ and 2^3⁻⁴",
        "10⁶^0 and 33/310^2 and 3:10^2 and 2019-03-12^2",  # chained with a caret
        "aged 3-\n33:3 and 1-\n2/3",  # chains broken by a line end
        "3:1999-02-01 and 1/2019-03-12",  # a date joined to a number before it
        # Roman numerals elsewhere
        "the part I think",
        "Type IIX",
        "Chapters III–II and Parts IV — II",  # a falling pair is no range (#1231)
        "the end. II and Vol. II",  # a full stop after a word that is no short keyword
        "",
    ],
)
def test_what_the_voice_reads_right_is_left_alone(printed: str) -> None:
    assert read(printed) == " ".join(printed.split())


def test_each_edit_quotes_the_printed_number() -> None:
    document = make_document([(BlockKind.PARAGRAPH, "In 1234 cases, −3–5 at 2.50 (Phase II).")])
    edits = STEP.find(document, EN)
    assert [(e.span, e.kind, e.replacement, e.reason) for e in edits] == [
        (Span(0, 3, 7), EditKind.REPLACE, "1,234", '"1234" read as a number, not a year'),
        (Span(0, 15, 16), EditKind.REPLACE, "minus ", '"−" before a number read as "minus"'),
        (Span(0, 17, 18), EditKind.REPLACE, " to ", 'range "3–5" read with "to"'),
        (Span(0, 23, 27), EditKind.REPLACE, "2 point 5 0",
         '"2.50" read with its trailing zeros as "2 point 5 0"'),
        (Span(0, 35, 37), EditKind.REPLACE, "2", 'Roman numeral "II" after "Phase" read as "2"'),
    ]  # fmt: skip
    assert {e.step for e in edits} == {"numbers"}


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("3 × 10\u22124\u207b\u2074", "3 × 10\u22124\u207b\u2074"),  # glued minus sign
        ("3 × 10-4\u207b\u2074", "3 × 10-4\u207b\u2074"),
        ("5 \u2212 10\u2076", "5 minus 10 to the power of 6"),  # spaced: read as "minus"
    ],
)
def test_a_power_joined_to_a_number_reads_the_same_on_a_second_run(printed: str, said: str) -> None:
    """Run 1 must not read a base that run 2 would read differently (#132)."""
    assert read(printed) == said
    assert read(said) == said


def test_a_range_dash_at_a_line_end_takes_the_line_break() -> None:
    # so the line-end hyphen step (#65), which runs later, has nothing left to keep there
    document = make_document([(BlockKind.PARAGRAPH, "aged 18-\n25")])
    (edit,) = STEP.find(document, EN)
    assert document.text_of(edit.span) == "-\n"


# #1807: a range glued to a word's full stop is a superscript citation's shape (#100) once a
# second run has lost its raise, so it is the citations step's on every run
_GLUED_CITATION_RANGES = [
    ("The house is our own.5–8 What matters is", "en"),
    ("Children share bedrooms.9,11–13 Larger rooms", "en"),
    ("Traffic was loudest.18–21", "en"),
    ("They meet in the courtyard.26–28 Closing", "en"),
    ("We cite them.1–3,5–8 Then", "en"),
    ("Sie wohnen im Haus.5–8 Danach", "de"),
    ("Kinder teilen Zimmer.9,11–13 Größere", "de"),
]


@pytest.mark.parametrize(("printed", "language"), _GLUED_CITATION_RANGES)
def test_a_range_glued_to_a_word_s_full_stop_is_left_on_every_run(
    printed: str, language: str
) -> None:
    assert read_in(printed, language) == printed
    check_text_step(STEP, [make_document([(BlockKind.PARAGRAPH, printed)], language)])


@pytest.mark.parametrize(
    ("printed", "language", "said"),
    [
        # after a full stop and a space it is a range, as before
        ("It ended. 5–8 people came.", "en", "It ended. 5 to 8 people came."),
        ("Es endete. 5–8 Leute kamen.", "de", "Es endete. 5 bis 8 Leute kamen."),
        # ... after an abbreviation that the abbreviations step reads glued ("Figure 5"), as
        # a second run then sees a space before it
        ("See Fig.5–8 here.", "en", "See Fig.5 to 8 here."),
        ("See Eqs.5–8 here.", "en", "See Eqs.5 to 8 here."),
        ("See approx.5–8 here.", "en", "See approx.5 to 8 here."),
        ("Siehe Abb.5–8 hier.", "de", "Siehe Abb.5 bis 8 hier."),
        # ... and after a word of one or two letters, which no citation is taken to follow
        # without a raise: a page or a number ("pp." or "Nr." before it)
        ("See pp.5–8 here.", "en", "See pp.5 to 8 here."),
        ("Siehe Nr.5–8 hier.", "de", "Siehe Nr.5 bis 8 hier."),
        # ... and a decimal, or a spaced dash, is no citation's shape
        ("It rose from 0.5–0.8 here.", "en", "It rose from 0.5 to 0.8 here."),
        ("It is our own.5 – 8 here.", "en", "It is our own.5 to 8 here."),
    ],
)
def test_a_range_after_a_space_an_abbreviation_or_a_short_word_is_read(
    printed: str, language: str, said: str
) -> None:
    assert read_in(printed, language) == said
    assert read_in(said, language) == said


@pytest.mark.parametrize(
    ("printed", "language", "said"),
    [
        ("The house is our own.5–8 What", "en", "The house is our own.5–8 What"),
        ("See Fig.5–8 here.", "en", "See Figure 5 to 8 here."),
        ("Siehe Abb.5–8 hier.", "de", "Siehe Abbildung 5 bis 8 hier."),
    ],
)
def test_the_whole_chain_reads_a_glued_range_the_same_on_a_second_run(
    printed: str, language: str, said: str
) -> None:
    document = make_document([(BlockKind.PARAGRAPH, printed)], language)
    once = spoken_text(run_steps(document, StepContext(language), strict=True).script())
    assert once == said
    again = make_document([(BlockKind.PARAGRAPH, once)], language)
    assert spoken_text(run_steps(again, StepContext(language), strict=True).script()) == once


# #1839: a hyphen range glued to an abbreviation's full stop is read as the en dash one is, as
# the abbreviations step reads "Fig." with a space and a second run then reads the range
@pytest.mark.parametrize(
    ("printed", "language", "said"),
    [
        ("See Fig.5-8 here.", "en", "See Fig.5 to 8 here."),
        ("See Eqs.5-8 here.", "en", "See Eqs.5 to 8 here."),
        ("See e. g.5-8 here.", "en", "See e. g.5 to 8 here."),
        ("See Fig.5-8.", "en", "See Fig.5 to 8."),
        # ... and after one it leaves as printed, as the en dash one is read there (#1807)
        ("See approx.5-8 here.", "en", "See approx.5 to 8 here."),
        ("Siehe Abb.5-8 hier.", "de", "Siehe Abb.5 bis 8 hier."),
    ],
)
def test_a_hyphen_range_after_an_abbreviation_s_full_stop_is_read(
    printed: str, language: str, said: str
) -> None:
    assert read_in(printed, language) == said
    assert read_in(said, language) == said


@pytest.mark.parametrize(
    "printed",
    [
        "The house is our own.5-8 What matters is",  # a word's full stop: a citation's shape
        "Version 1.2.3-4 is out.",  # a dotted number's last part
        "See Fig.3-1 here.",  # a score or a code
        "See Fig.5-8a here.",  # a label
    ],
)
def test_a_hyphen_range_after_a_full_stop_but_an_abbreviation_s_is_left(printed: str) -> None:
    assert read_in(printed, "en") == printed


@pytest.mark.parametrize(
    ("printed", "language", "said"),
    [
        ("Fig.5-8 x", "en", "Figure 5 to 8 x"),
        ("See Sec.5-8 and Ref.2-4 here.", "en", "See Section 5 to 8 and Reference 2 to 4 here."),
        ("Siehe Abb.5-8 hier.", "de", "Siehe Abbildung 5 bis 8 hier."),
    ],
)
def test_the_whole_chain_reads_a_hyphen_range_after_an_abbreviation_the_same_on_a_second_run(
    printed: str, language: str, said: str
) -> None:
    document = make_document([(BlockKind.PARAGRAPH, printed)], language)
    once = spoken_text(run_steps(document, StepContext(language), strict=True).script())
    assert once == said
    again = make_document([(BlockKind.PARAGRAPH, once)], language)
    assert spoken_text(run_steps(again, StepContext(language), strict=True).script()) == once


# #1883: a hyphen range glued to "p." or "pp." is read as the en dash one is, and so is a
# comma list of ranges glued to it, as a page range is not to read two ways
@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("See pp.5-8 here.", "See pp.5 to 8 here."),
        ("See p.5-8 here.", "See p.5 to 8 here."),
        ("See PP.5-8 here.", "See PP.5 to 8 here."),
        ("See pp.5-8.", "See pp.5 to 8."),
        ("(pp.5-8)", "(pp.5 to 8)"),
        ("See pp.1.2-3 here.", "See pp.1.2 to 3 here."),  # as with an en dash, or "Fig."
        ("See pp.1-3,5-8 here.", "See pp.1 to 3,5 to 8 here."),
        ("See pp.1-3,5–8 here.", "See pp.1 to 3,5 to 8 here."),
        ("See pp.1–3,5-8 here.", "See pp.1 to 3,5 to 8 here."),
        ("See p.1-3, 5-8 and 10 here.", "See p.1 to 3, 5 to 8 and 10 here."),
    ],
)
def test_an_english_hyphen_range_glued_to_a_page_abbreviation_is_read(
    printed: str, said: str
) -> None:
    assert read_in(printed, "en") == said
    assert read_in(said, "en") == said


@pytest.mark.parametrize(
    "printed",
    [
        "Give it a lap.5-8 What then",  # a word's full stop: a citation's shape (#1807)
        "So said Krupp.5-8 Then",  # ... a word ending in "pp."
        "Turn it up.5-8 Then",  # ... a word ending in "p."
        "See pp.8-5 here.",  # a falling pair: a score or a code
        "See pp.5-8a here.",  # a label
    ],
)
def test_an_english_hyphen_range_after_a_word_ending_like_a_page_abbreviation_is_left(
    printed: str,
) -> None:
    assert read_in(printed, "en") == printed


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("See pp.5-8 here.", "See pages 5 to 8 here."),
        ("See p.5-8 and pp.1-3,5–8 here.", "See page 5 to 8 and pages 1 to 3,5 to 8 here."),
    ],
)
def test_the_whole_chain_reads_a_hyphen_range_glued_to_a_page_abbreviation_the_same_twice(
    printed: str, said: str
) -> None:
    document = make_document([(BlockKind.PARAGRAPH, printed)], "en")
    once = spoken_text(run_steps(document, StepContext("en"), strict=True).script())
    assert once == said
    again = make_document([(BlockKind.PARAGRAPH, once)], "en")
    assert spoken_text(run_steps(again, StepContext("en"), strict=True).script()) == once


# #1861: English leaves a run glued to a word's full stop that mixes a hyphen and another dash
# for the citations step, as the pure forms (#1807, #1839), so one citation shape is not read
# two ways
@pytest.mark.parametrize(
    "printed",
    [
        "We cite them.1-3,5–8 Then",
        "We cite them.1-3,5–8.",
        "We cite them.1-3,5–8,10 Then",
        "We cite them.1-3,5—8 Then",  # an em dash
        "We cite them.1-3,5‒8 Then",  # a figure dash
        "We cite them.3-1,5–8 Then",  # a falling pair first, left as with en dashes alone
        "We cite them.1-3,5–10 ms Then",  # the units step reads the unit after it
    ],
)
def test_an_english_run_mixing_a_hyphen_and_a_dash_glued_to_a_word_is_left_on_every_run(
    printed: str,
) -> None:
    assert read_in(printed, "en") == printed
    check_text_step(STEP, [make_document([(BlockKind.PARAGRAPH, printed)], "en")])


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # after a full stop and a space, or a space inside the run, the dash is read as before
        ("It ended. 1-3,5–8 people came.", "It ended. 1-3,5 to 8 people came."),
        ("We cite them.1-3, 5–8 Then", "We cite them.1-3, 5 to 8 Then"),
        # ... and after a listed abbreviation, which the abbreviations step reads with a space;
        # its hyphen too, as the list is a label's (#1867)
        ("See Fig.1-3,5–8 here.", "See Fig.1 to 3,5 to 8 here."),
        # ... and after a word of one or two letters: a page or a number
        ("See pp.1-3,5–8 here.", "See pp.1 to 3,5 to 8 here."),
        # ... and at a line's end, as an en dash alone is there
        ("We cite them.1-3,5–\n8 Then", "We cite them.1-3,5 to 8 Then"),
    ],
)
def test_an_english_mixed_dash_run_after_a_space_an_abbreviation_or_a_short_word_is_read(
    printed: str, said: str
) -> None:
    assert read_in(printed, "en") == said
    assert read_in(said, "en") == said


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("The house is our own.1-3,5–8 What", "The house is our own.1-3,5–8 What"),
        ("See Fig.5-8 and Fig.1-3,5–8 here.", "See Figure 5 to 8 and Figure 1 to 3,5 to 8 here."),
    ],
)
def test_the_whole_chain_reads_an_english_mixed_dash_run_the_same_on_a_second_run(
    printed: str, said: str
) -> None:
    document = make_document([(BlockKind.PARAGRAPH, printed)], "en")
    once = spoken_text(run_steps(document, StepContext("en"), strict=True).script())
    assert once == said
    again = make_document([(BlockKind.PARAGRAPH, once)], "en")
    assert spoken_text(run_steps(again, StepContext("en"), strict=True).script()) == once


# #1867: a comma list of hyphen ranges of small whole numbers after a label word or a listed
# abbreviation is read as the en dash list is, so one list does not read two ways
@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("See Figures 1-3,5-8 here.", "See Figures 1 to 3,5 to 8 here."),
        ("See Figures 1-3,5-8.", "See Figures 1 to 3,5 to 8."),
        ("See Fig. 1-3,5-8 here.", "See Fig. 1 to 3,5 to 8 here."),
        ("See Fig.1-3,5-8 here.", "See Fig.1 to 3,5 to 8 here."),
        ("See Fig.1-3,5–8 here.", "See Fig.1 to 3,5 to 8 here."),
        ("See Fig.1–3,5-8 here.", "See Fig.1 to 3,5 to 8 here."),
        ("See Sections 1-3,5-8,10 here.", "See Sections 1 to 3,5 to 8,10 here."),
        ("See Figures 1,2-4 here.", "See Figures 1,2 to 4 here."),
        ("See Figures 1-3, 5-8,10-12 here.", "See Figures 1 to 3, 5 to 8,10 to 12 here."),
        (
            "See Figures 1-3,5-8 and 10-12,14-15 here.",
            "See Figures 1 to 3,5 to 8 and 10 to 12,14 to 15 here.",
        ),
        ("See pp. 100-120,130-145 here.", "See pp. 100 to 120,130 to 145 here."),
        ("See p. 1-3,5-8 here.", "See p. 1 to 3,5 to 8 here."),
        ("See cf. 1-3,5-8 here.", "See cf. 1 to 3,5 to 8 here."),
        ("In steps 1-3,5-8 we wait.", "In steps 1 to 3,5 to 8 we wait."),
    ],
)
def test_a_comma_list_of_hyphen_ranges_after_a_label_is_read(printed: str, said: str) -> None:
    assert read_in(printed, "en") == said
    assert read_in(said, "en") == said


@pytest.mark.parametrize(
    "printed",
    [
        "See Figures 1.5-3,5-8 here.",  # a decimal
        "See Figures 1-3,5-8.5 here.",  # ... at its end
        "See Figure 3-1,5-8 here.",  # a falling pair: a score or a code
        "See values 1-3,5-8 here.",  # no label word
        "See Figures 1-3,5-8a here.",  # a label with a letter
        "See Figures 1-3,1000-1200 here.",  # a number of four digits
        "See Figures 01-03,05-08 here.",  # a leading zero, as a grouped number's part has
        "The house is our own.1-3,5-8 What",  # glued to a word: the citations step's (#1807)
    ],
)
def test_a_comma_list_of_hyphen_ranges_but_a_label_s_is_left(printed: str) -> None:
    assert read_in(printed, "en") == printed


# #3109: the voice says "1,000-2,000" as "one, one thousand two zero zero zero"
@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("It cost 1,000-2,000 here.", "It cost 1,000 to 2,000 here."),
        ("See pages 1,500-2,500 here.", "See pages 1,500 to 2,500 here."),
        ("Some 500-1,000 came.", "Some 500 to 1,000 came."),
        ("It cost $1,000-$2,000 here.", "It cost $1,000 to $2,000 here."),
        ("The part 2,000-1,000 is left.", "The part 2,000-1,000 is left."),  # it falls
        ("The part A-1,000-2,000 is left.", "The part A-1,000-2,000 is left."),  # a code
        ("The part 1,000-2,000-3,000 is left.", "The part 1,000-2,000-3,000 is left."),
        ("The part 1,000-2,000B is left.", "The part 1,000-2,000B is left."),
    ],
)
def test_a_hyphen_between_grouped_numbers_that_rise_is_a_range(printed: str, said: str) -> None:
    assert read_in(printed, "en") == said
    assert read_in(said, "en") == said


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("See Figures 1-3,5-8 here.", "See Figures 1 to 3,5 to 8 here."),
        ("See Fig.1-3,5–8 here.", "See Figure 1 to 3,5 to 8 here."),
        (
            "See Fig. 1-3,5-8 and Sec. 2-4,6 here.",
            "See Figure 1 to 3,5 to 8 and Section 2 to 4,6 here.",
        ),
        ("See pp. 1-3,5-8 here.", "See pages 1 to 3,5 to 8 here."),
    ],
)
def test_the_whole_chain_reads_a_comma_list_of_hyphen_ranges_the_same_on_a_second_run(
    printed: str, said: str
) -> None:
    document = make_document([(BlockKind.PARAGRAPH, printed)], "en")
    once = spoken_text(run_steps(document, StepContext("en"), strict=True).script())
    assert once == said
    again = make_document([(BlockKind.PARAGRAPH, once)], "en")
    assert spoken_text(run_steps(again, StepContext("en"), strict=True).script()) == once


# #1856: German leaves a hyphen range glued to a word's full stop for the citations step, as
# the en dash one (#1807), so one citation shape is not read two ways
@pytest.mark.parametrize(
    "printed",
    [
        "Sie wohnen im Haus.5-8 Danach",
        "Kinder teilen Zimmer.9,11-13 Größere",
        "Es war am lautesten.18-21",
        "Wir zitieren sie.1-3,5-8 Dann",
        "Wir zitieren sie.1–3,5-8 Dann",  # an en dash and a hyphen in one run
        "Wir zitieren sie.1-3,5–8 Dann",
    ],
)
def test_a_german_hyphen_range_glued_to_a_word_s_full_stop_is_left_on_every_run(
    printed: str,
) -> None:
    assert read_in(printed, "de") == printed
    check_text_step(STEP, [make_document([(BlockKind.PARAGRAPH, printed)], "de")])


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # after a full stop and a space it is a range, as before
        ("Es endete. 5-8 Leute kamen.", "Es endete. 5 bis 8 Leute kamen."),
        # ... after a listed abbreviation, which the abbreviations step reads with a space
        ("Siehe Abb.5-8 hier.", "Siehe Abb.5 bis 8 hier."),
        # ... and after a word of one or two letters: a page or a number
        ("Siehe Nr.5-8 hier.", "Siehe Nr.5 bis 8 hier."),
        # ... and a decimal is no citation's shape
        ("Er stieg von 0,5-0,8 hier.", "Er stieg von 0 Komma 5 bis 0 Komma 8 hier."),
    ],
)
def test_a_german_hyphen_range_after_a_space_an_abbreviation_or_a_short_word_is_read(
    printed: str, said: str
) -> None:
    assert read_in(printed, "de") == said
    assert read_in(said, "de") == said


@pytest.mark.parametrize(
    "printed",
    [
        "Im Haus.5 - 8 hier.",  # a spaced hyphen is no German range, glued or not
        "Im Haus.8-5 hier.",  # a score or a code
    ],
)
def test_a_german_hyphen_after_a_word_s_full_stop_that_was_no_range_stays(printed: str) -> None:
    assert read_in(printed, "de") == printed


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("Sie wohnen im Haus.5-8 Danach.", "Sie wohnen im Haus.5-8 Danach."),
        ("Siehe Abb.5-8 hier.", "Siehe Abbildung 5 bis 8 hier."),
    ],
)
def test_the_whole_chain_reads_a_german_hyphen_range_glued_to_a_word_the_same_on_a_second_run(
    printed: str, said: str
) -> None:
    document = make_document([(BlockKind.PARAGRAPH, printed)], "de")
    once = spoken_text(run_steps(document, StepContext("de"), strict=True).script())
    assert once == said
    again = make_document([(BlockKind.PARAGRAPH, once)], "de")
    assert spoken_text(run_steps(again, StepContext("de"), strict=True).script()) == once


@pytest.mark.parametrize(
    "kind", [BlockKind.FURNITURE, BlockKind.TABLE, BlockKind.FORMULA, BlockKind.FIGURE]
)
def test_blocks_other_steps_claim_whole_are_not_read(kind: BlockKind) -> None:
    document = make_document([Block(kind, "pages 3–5")])
    assert STEP.find(document, EN) == []


def test_english_and_german() -> None:
    """German has its own rules since #130 (test_textprep_numbers_statistics_de.py)."""
    assert STEP.handles("en-GB")
    assert STEP.handles("de")
    assert not STEP.handles("fr")


@pytest.mark.timeout(60)
def test_a_long_block_is_quick() -> None:
    """100,000 characters: every look back is bounded (#132)."""
    unit = "In 1234 cases 3–5 (p < .05) at 2.50 and 1/2 of 10⁶. "  # 2000 times: 100,000 chars
    edits = assert_linear(
        lambda text: STEP.find(make_document([(BlockKind.PARAGRAPH, text)]), EN),
        lambda n: unit * n,
        2000,
    )  # against a base run (#276)
    assert len(edits) == 5 * 2000  # the p value is the statistics step's


@pytest.mark.timeout(60)
@pytest.mark.parametrize(
    ("sized", "size"),
    [
        (lambda n: "Journal 8:64–77, pp. 123–145. " * n, 3400),
        (lambda n: "1–" * n, 50_000),
        (lambda n: "Phase " + "I/" * n, 30_000),
        (lambda n: "2^" * n, 50_000),
        (lambda n: "10⁶ 2.50 " * n, 10_000),
        (lambda n: "a" + " " * n + "1234 participants", 100_000),
        # every way of joining a word split at many line ends is no list to go through (#1238)
        (lambda n: "It holds 1234 " + "a-\n" * n + "bs here.", 4000),
        # a long comma list that a decimal at its end makes no label's list is looked at once,
        # not again from each of its numbers (#1867)
        (lambda n: "See Figures " + "1-2, " * n + "1.5 here.", 5000),
        (lambda n: "See Figures " + "1-2 and " * n + "1.5 here.", 5000),
        (lambda n: "See Figures " + "1-2," * n + "1.5 here.", 5000),
    ],
    ids=[
        "reference-lines",
        "dashes",
        "roman-run",
        "carets",
        "powers-and-zeros",
        "long-space",
        "many-line-end-splits",
        "comma-list",
        "and-list",
        "glued-comma-list",
    ],
)
def test_pathological_blocks_take_linear_time(sized: Callable[[int], str], size: int) -> None:
    assert_linear(
        lambda text: STEP.find(make_document([(BlockKind.PARAGRAPH, text)]), EN), sized, size
    )


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("3:\u00ad4 cut", "3 to 4 cut"),
        ("on 2019-\u00ad\n03-12 and 3\u200b\u20135", "on 12 March 2019 and 3 to 5"),
        ("p <\u200b.05", "p less than .05"),
        ("x <\u00af 3 and 3 \u00b4\u2013 5", "x less than 3 and 3 to 5"),  # stray accents
    ],
)
def test_characters_not_read_do_not_hide_a_number(printed: str, said: str) -> None:
    """A soft hyphen, zero-width space or stray accent, which the Unicode step removes last
    (D-150), does not keep a rule from its number; else a second run would find it
    (#132)."""
    document = make_document([(BlockKind.PARAGRAPH, printed)])
    run = run_steps(document, EN, strict=True)
    assert spoken_text(run.script()) == said


@pytest.mark.parametrize(
    "printed",
    [
        "3 × 10−45 m^2",
        "3 × 10^-45 m^2",
        "3 × 10⁻⁴⁵ m^2",
        "10^2 m^2",
        "2^4 m^2",
        "3 × 10−4 s^2",
        "3–33 × 10−45 m^2−",
    ],
)
def test_a_units_caret_power_after_a_power_is_left_to_the_units_step_on_both_runs(
    printed: str,
) -> None:
    """ "10 to the power of 2 m^2" keeps its "m^2" as "10^2 m^2" does: the units step reads it
    after the printed power (#2155)."""
    check_text_step(STEP, [make_document([(BlockKind.PARAGRAPH, printed)])], allow_ask=False)
    assert "squared" not in "".join(c.replacement for c in find_numbers(printed))


@pytest.mark.parametrize("printed", ["2 x^2", "10^2 x^2", "2 to the power of 2 x^2"])
def test_a_letter_that_is_no_unit_keeps_its_power_after_a_number(printed: str) -> None:
    assert [c.replacement for c in find_numbers(printed)][-1:] == [" squared"]


# ---- properties ------------------------------------------------------------------------------


@given(notation_documents())
@example(make_document([(BlockKind.PARAGRAPH, "3^1999-02-01")]))  # #3087
@example(make_document([(BlockKind.PARAGRAPH, "3:3tN")]))  # #3098
@example(make_document([(BlockKind.PARAGRAPH, "3\u20133\u20131999-02-01")]))  # #957
@example(make_document([(BlockKind.PARAGRAPH, "3-3-1999-02-01")]))  # #957
@example(make_document([(BlockKind.PARAGRAPH, "3\u20143\u20141999-02-01")]))  # #957
@example(make_document([(BlockKind.PARAGRAPH, "1999-02-01:3 \u00d7 10\u22124")]))  # #1053
@example(make_document([(BlockKind.HEADING, "1999-02-01:3")]))  # #1053
@example(make_document([(BlockKind.PARAGRAPH, "from 2019-03-01\u20132019-03-05:3")]))  # #1053
@example(make_document([(BlockKind.PARAGRAPH, "Phase I 03/02/2019 3\u201333\u20133")], "en-US"))
@example(make_document([(BlockKind.PARAGRAPH, "3/3 x3:3")]))  # #1903
@example(make_document([(BlockKind.PARAGRAPH, "x¹ x10^3 x 3 and y^{12} x10²")]))  # #1906
@example(make_document([(BlockKind.PARAGRAPH, "y¹,1 x 3 and 10²,12x3 and y¹,1,2 x10²")]))  # #2145
@example(make_document([(BlockKind.PARAGRAPH, "10^210^2")]))  # #2187
@example(make_document([(BlockKind.PARAGRAPH, "1999-02-01 x3:3")]))  # #2519
@example(make_document([(BlockKind.PARAGRAPH, "Phase I x3:3")]))  # #2532
@example(make_document([(BlockKind.PARAGRAPH, "10^{-3} x3:3")]))  # #2560
@example(make_document([(BlockKind.PARAGRAPH, "3–33 × 10−45 m^2−")]))  # #2155
@example(
    make_document([(BlockKind.PARAGRAPH, "3–3"), (BlockKind.PARAGRAPH, "⇐=03/02/2019")], "en-GB")
)
@example(make_document([(BlockKind.PARAGRAPH, "03/02/2019\u201205/02/2019")], "en-GB"))
@example(make_document([(BlockKind.PARAGRAPH, "03/02/2019 \u2012 05/02/2019")], "en-US"))
def test_the_step_keeps_the_contract_on_any_document(document: Document) -> None:
    check_text_step(STEP, [document], allow_ask=False)


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # #2145 (D-577): the comma and digits glued after a power read "to the power of 1" make
        # one number with it for a second run, which reads the x after them "times"
        ("y¹,1 x 3", "y to the power of 1,1 times 3"),
        ("y¹,12 x 3", "y to the power of 1,12 times 3"),
        ("y¹,1x3", "y to the power of 1,1 times 3"),
        ("y¹,1,2 x 3", "y to the power of 1,1,2 times 3"),
        ("10²,1 x 3", "10 to the power of 2,1 times 3"),
        ("y^{12},1 x 3", "y to the power of 12,1 times 3"),
        ("y^1,1 x 3", "y to the power of 1,1 times 3"),
        # no number ends "squared" or "cubed", nor a word: the x stays as printed
        ("y²,1 x 3", "y squared,1 x 3"),
        ("y³,1 x 3", "y cubed,1 x 3"),
        ("word,1 x 3", "word,1 x 3"),
        ("2¹,1 x 3", "2¹,1 x 3"),
        # no number after the x
        ("y¹,1 x here", "y to the power of 1,1 x here"),
    ],
)
def test_an_x_after_a_power_and_glued_comma_digits_reads_as_on_a_second_run(
    printed: str, said: str
) -> None:
    assert _both_runs(printed, "en") == (said, said)


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # #2187 (D-577): a caret power with another caret right after its exponent, or a number
        # base right after a caret, is not read: the chain stays as printed on both runs
        ("10^210^2", "10^210^2"),
        ("2^3^4", "2^3^4"),
        ("10^2^3", "10^2^3"),
        ("10^{2}^3", "10^{2}^3"),
        ("10^-2^3", "10^-2^3"),
        ("x^2^3", "x^2^3"),
        ("10^+2^3", "10^+2^3"),
        ("x^2^-3", "x^2^-3"),
        # a single caret power, and a letter's power after a caret, read as before
        ("10^210", "10 to the power of 210"),
        ("Take x^2.", "Take x squared."),
        ("e^x^2", "e^x squared"),
        ("2^x^2", "2^x squared"),
    ],
)
def test_a_chained_caret_power_reads_the_same_on_a_second_run(printed: str, said: str) -> None:
    assert _both_runs(printed, "en") == (said, said)


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # #2519 (D-577): the x after an ISO date that this step reads "times" counts as read for
        # a ratio or power glued after it, as a second run finds "times" there (as #1903 for a
        # fraction's x)
        ("1999-02-01 x3:3", "1 February 1999 times 3 to 3"),
        ("On 2019-12-03 x3:1 here.", "On 3 December 2019 times 3 to 1 here."),
        ("On 2019-12-03 X3:1 here.", "On 3 December 2019 times 3 to 1 here."),
        ("On 2019-12-03 x10^3 here.", "On 3 December 2019 times 10 to the power of 3 here."),
        # spaced, as before
        ("On 2019-12-03 x 3:1 here.", "On 3 December 2019 times 3 to 1 here."),
        # an x the date leaves as printed keeps what is glued after it as printed too
        ("Code 2019-12-03x3:1 held.", "Code 2019-12-03x3:1 held."),
        ("On 2019-12-03 x −3:1 here.", "On 3 December 2019 x minus 3 to 1 here."),
    ],
)
def test_a_ratio_or_power_glued_after_a_dates_read_x_reads_as_on_a_second_run(
    printed: str, said: str
) -> None:
    assert _both_runs(printed, "en") == (said, said)


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # #2532 (D-577): the x after a Roman numeral this step reads as a number is read
        # "times", as a second run finds a number before it, and counts as read for a ratio or
        # power glued after it (as #2519 for a date's x)
        ("Phase I x3:3", "Phase 1 times 3 to 3"),
        ("Phase I X3:3", "Phase 1 times 3 to 3"),
        ("Phase I x 3:3", "Phase 1 times 3 to 3"),
        ("Phase I x10^3", "Phase 1 times 10 to the power of 3"),
        ("Phase I x 3 here.", "Phase 1 times 3 here."),
        ("Type II x3 here.", "Type 2 times 3 here."),
        ("World War II x3:3", "World War 2 times 3 to 3"),
        # a run of numerals: the x after its last one
        ("Chapters I–III x3:3", "Chapters 1 to 3 times 3 to 3"),
        ("Phases I and II x3:3", "Phases 1 and 2 times 3 to 3"),
        ("Phase I/II x10^3", "Phase 1 and 2 times 10 to the power of 3"),
        # a numeral left as printed, and an x with no number after it, keep the x as printed
        ("the part I x3:3", "the part I x3:3"),
        ("Phase I x here.", "Phase 1 x here."),
        ("Phase I xy here.", "Phase 1 xy here."),
    ],
)
def test_an_x_after_a_read_roman_numeral_reads_as_on_a_second_run(printed: str, said: str) -> None:
    assert _both_runs(printed, "en") == (said, said)


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # #2560 (D-577): a ratio glued after the "x" that this step reads "times" after a
        # braced or bracketed caret power reads on the first run too, as a second run finds
        # "times" before the ratio (as #1906 already rules for a power glued after such an x)
        ("10^{-3} x3:3", "10 to the power of minus 3 times 3 to 3"),
        ("10^{-3} X3:3", "10 to the power of minus 3 times 3 to 3"),
        ("10^(-3) x3:3", "10 to the power of minus 3 times 3 to 3"),
        ("y^{12} x3:3", "y to the power of 12 times 3 to 3"),
        ("y^(12) x3:3", "y to the power of 12 times 3 to 3"),
        # spaced, with a times sign, and plain numbers read as before
        ("10^{-3} x 3:3", "10 to the power of minus 3 times 3 to 3"),
        ("10^{-3} × 3:3", "10 to the power of minus 3 times 3 to 3"),
        ("2 x3:3", "2 times 3 to 3"),
        # a power whose reading ends in a word ("squared"), a glued x with no power, and a
        # closing bracket that is no power keep the x and ratio as printed
        ("y^{2} x3:3", "y squared x3:3"),
        ("10^{-3}x3:3", "10^{-3}x3:3"),
        ("(1) x3:3", "(1) x3:3"),
        ("{a} x3:3", "{a} x3:3"),
    ],
)
def test_a_ratio_glued_after_a_bracketed_powers_read_x_reads_as_on_a_second_run(
    printed: str, said: str
) -> None:
    assert _both_runs(printed, "en") == (said, said)


@pytest.mark.parametrize(
    "printed",
    ["It is }.451:1 here.", "It is }.3/4 and }.3-5 here.", "So 1/2 ~ 2 and x^2 ~ 2 here."],
)
def test_the_step_alone_keeps_the_contract_after_a_brace_or_before_a_tilde(printed: str) -> None:
    # the English side of the German shapes (#1083, #1234)
    check_text_step(STEP, [make_document([(BlockKind.PARAGRAPH, printed)])], allow_ask=False)


def digits(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", text) if c.isdigit())


_PART = r"(?:[ \u00a0]?([\u00bc-\u00be\u2153-\u215e]|\d+/\d+))"
# "3\u00bc", or a range with a fraction at one end or both: "3\u20133\u00bc", "2\u00bd-3" (#2895)
_DIGIT_WORDS = ("", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
_MIXED = re.compile(
    rf"(\d+){_PART}|(\d+){_PART}?[ \u00a0]?[-\u2013\u2014][ \u00a0]?(\d+){_PART}"
    rf"|(\d+){_PART}[ \u00a0]?[-\u2013\u2014][ \u00a0]?(\d+)"
)


@given(notation_documents())
@example(make_document([(BlockKind.PARAGRAPH, "\u03b7\u00b2/3")]))  # #3087
@example(make_document([(BlockKind.PARAGRAPH, "03/02/19\u00ad18")], "en-GB"))  # #1810
@example(make_document([(BlockKind.PARAGRAPH, "1\u00ad999-02-0\u200b1")]))  # #1810
@example(make_document([(BlockKind.PARAGRAPH, "t(3)=3\u00bc and 3\u2154 and 2 1/2")]))  # #2673
@example(make_document([(BlockKind.PARAGRAPH, "3\u20133\u00bc")]))  # #2895
@example(make_document([(BlockKind.PARAGRAPH, "2\u00bd-3 and 2 1/2-3 3/4")]))  # #2895
@example(make_document([(BlockKind.PARAGRAPH, "3\u20133 0e0")]))
@example(make_document([(BlockKind.PARAGRAPH, "in 12:05 min or 1:00:30 h")]))  # #2878
@example(make_document([(BlockKind.PARAGRAPH, "part I.05 and Section II.3")]))  # #2860
def test_the_step_keeps_every_digit_except_where_it_says_why(document: Document) -> None:
    for edit in STEP.find(document, StepContext(document.language)):
        printed = document.text_of(edit.span)
        # a date is compared as a second run reads it, after the Unicode step dropped the soft
        # hyphens and invisible characters inside it ("19\u00ad18" is the year 1918, #1810)
        read = read_by_a_second_run(printed)
        if edit.reason.startswith("fraction"):  # "/2" read "half": the denominator is a word
            assert digits(edit.replacement) == ""
            assert printed.startswith("/")
        elif edit.reason.startswith("Roman numeral"):  # "III" read "3": digits only added
            assert digits(printed) == ""
            assert re.fullmatch(r"\d+", edit.replacement)
        elif re.search(
            r'read (?:with|as) "(?:squared|cubed)(?: over)?"', edit.reason
        ):  # "x²", "p²/2"
            assert digits(printed) in ("2", "3")
            assert digits(edit.replacement) == ""
        # "t\u2076t": "t to the power of six t", since a second run would join "6 t"
        elif in_words := re.fullmatch(r" to the power of ([a-z]+) ", edit.replacement):
            assert int(digits(read)) == _DIGIT_WORDS.index(in_words[1])
        elif edit.reason.startswith("date"):  # "2019-03-12": the same year and day, a month name
            year, _, day = read.split("-")
            assert edit.replacement.startswith(f"{int(day)} ")
            assert edit.replacement.endswith(f" {year}")
        elif edit.reason.startswith("slash date"):  # "03/12/2019": the day and year, a month
            first, second, year = read.split("/")
            day = first if edit.replacement[0].isdigit() else second
            assert str(int(day)) in edit.replacement.split(",")[0].split()
            assert edit.replacement.endswith(f" {year}")
        elif edit.reason.startswith("duration"):  # "12:05 min": "12 minutes 5 seconds" (#2878)
            parts = [int(part) for part in re.findall(r"\d+", printed)]
            assert [int(n) for n in re.findall(r"\d+", edit.replacement)] == [n for n in parts if n]
        elif power := re.fullmatch(r"([\d.,]+)[eE]([+-]?\d+)", printed):  # "3e0": the 10 is said
            said = digits(power[1]) + "10" + digits(power[2])
            assert digits(edit.replacement) == said, edit
        elif mixed := _MIXED.fullmatch(printed):  # "3¼": the denominator is a word (#2673)
            found = [group for group in mixed.groups() if group]
            ends = edit.replacement.split(" to ")
            assert len(ends) == sum(group.isdecimal() for group in found), edit
            for end in ends:
                whole = found.pop(0)
                if not found or found[0].isdecimal():
                    assert end == whole, edit
                    continue
                over = re.split("[/\u2044]", unicodedata.normalize("NFKC", found.pop(0)))[0]
                assert end.startswith(f"{whole} and "), edit
                assert digits(end) == whole + ("" if over == "1" else over), edit
        else:
            assert digits(printed) == digits(edit.replacement), edit


@given(notation_documents())
def test_all_built_in_steps_run_together_without_a_problem(document: Document) -> None:
    run = run_steps(document, StepContext(document.language), strict=True)
    assert not run.problems


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # a time is left as printed: hours up to 24, two-digit minutes up to 59, and a word
        # for time after it even when none comes before (mutation run, #80)
        ("it ended 10:30 pm.", "it ended 10:30 pm."),
        ("it ended 24:00 h.", "it ended 24:00 h."),
        ("it ended 10:59 h.", "it ended 10:59 h."),
        # anything else is a ratio
        ("it ended 25:00 h.", "it ended 25 to 00 h."),
        ("it ended 10:60 h.", "it ended 10 to 60 h."),
        ("it ended 10:5 h.", "it ended 10 to 5 h."),
    ],
)
def test_the_bounds_of_a_time(printed: str, said: str) -> None:
    assert read(printed) == said


def _read_all(text: str) -> str:
    """The whole chain of built-in steps, as an English job runs it."""
    document = make_document([(BlockKind.PARAGRAPH, text)])
    return spoken_text(run_steps(document, EN, strict=True).script())


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # #304 (D-577): a fraction after a minus sign read "minus" is read on the first run
        ("It is −1/2 here.", "It is minus 1 half here."),
        ("It is 5 −1/2 here.", "It is 5 minus 1 half here."),
        ("3–33–3 −3/3", "3 to 33 to 3 minus 3 out of 3"),
        ("x = −3/4 of it", "x equals minus 3 quarters of it"),
        ("It is −17/20 here.", "It is minus 17 out of 20 here."),
        # a minus glued after a number, or the ASCII hyphen, is not read: nor the fraction
        ("It is 5−1/2 here.", "It is 5−1/2 here."),
        ("It is -1/2 here.", "It is -1 half here."),  # heard "minus one two" before (#3041)
        ("It is a−1/2 here.", "It is a−1/2 here."),
        ("It is (a)−1/2 here.", "It is (a)−1/2 here."),  # #527: glued to a bracket
        ("It is [a]−1/2 here.", "It is [a]−1/2 here."),
        ("It is {a}−1/2 here.", "It is {a}−1/2 here."),
        ("x ←−1/2 here", "x ←1 half here"),  # #527: one arrow, then the fraction
        # ... after "/" or ":" N1 reads "minus", so the fraction is read too (#332); after a
        # colon left as printed "minus" stands apart (#1912), after a slash it does not
        ("It is /−1/2 here.", "It is /minus 1 half here."),
        ("ratio 1:−1/2", "ratio 1: minus 1 half"),
        ("12:−3/4", "12: minus 3 quarters"),
        ("x/−1/2", "x/minus 1 half"),
        # #304: "~" before a hyphen at a line end and a digit reads "about" on both runs
        ("0:~-\n0", "0: about -0"),
        ("about ~-\n5 dB", "about -5 decibels"),
    ],
)
def test_a_second_run_reads_the_same_after_a_sign(printed: str, said: str) -> None:
    once = _read_all(printed)
    assert once == said
    assert _read_all(once) == once


# #578: after a caret exponent and a space or line break a letter power is no unit, as the
# caret rule reads "x^2" as words, so a second run sees no number before it
@pytest.mark.parametrize("printed", ["We have x^2 x⁶ here.", "We have x^2\nx⁶ here."])
def test_a_letter_power_after_a_caret_power_reads_the_same_on_a_second_run(printed: str) -> None:
    once = _read_all(printed)
    assert once == "We have x squared x to the power of 6 here."
    assert _read_all(once) == once


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # #336 (D-605): a minus sign at a line end, its number on the next line
        ("It is −\n5 here.", "It is minus 5 here."),
        ("It is (−\n0.5, 1) here.", "It is (minus 0.5, 1) here."),
        ("It is x −\nb here.", "It is x − b here."),  # no number after it
        ("It is −\n\n5 here.", "It is − 5 here."),  # two line breaks: left as printed
        # #210: a caret power whose exponent groups its thousands reads it whole
        ("It is 10^250 000 000 here.", "It is 10 to the power of 250,000,000 here."),
        ("It is 10^250 000 here.", "It is 10 to the power of 250,000 here."),
        ("It is x^250 000 000 here.", "It is x to the power of 250,000,000 here."),
        ("It is 10^250 000 here.", "It is 10^250 000 here."),  # one plain-space group
        ("It is 10^250 000 000 5 here.", "It is 10^250 000 000 5 here."),  # a digit runs on
        # #210 (#361): a signed grouped exponent reads its sign too
        ("It is 10^-250 000 000 here.", "It is 10 to the power of minus 250,000,000 here."),
        ("It is 10^+250 000 000 here.", "It is 10 to the power of 250,000,000 here."),
        ("It is 10^\u2212250 000 000 here.", "It is 10 to the power of minus 250,000,000 here."),
        # #340: a power of ten whose minus exponent runs into a caret power stays as printed
        ("It is 3 × 10−410^2 here.", "It is 3 × 10−410^2 here."),
        ("It is 3 × 10−4^2 here.", "It is 3 × 10−4^2 here."),
        ("It is 3 × 10−4 here.", "It is 3 × 10 to the power of minus 4 here."),
    ],
)
def test_minus_signs_and_powers_that_read_the_same_on_a_second_run(printed: str, said: str) -> None:
    assert read(printed) == said


@pytest.mark.parametrize(
    "printed",
    [
        "It is −\n5 here.",
        "It is ~−\n5 here.",
        "It is 10^250 000 000 here.",
        "It is 10^-250 000 000 here.",
        "It is 10^+250 000 000 here.",
        "It is 10^\u2212250 000 000 here.",
        "It is 3 × 10−410^2 here.",
        "It is 2^10 000 000 and 2^20.",
    ],
)
def test_the_whole_chain_reads_these_the_same_on_a_second_run(printed: str) -> None:
    first = _read_all(printed)
    assert _read_all(first) == first


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # #1897: a power's exponent of four digits before a plural is no count, so a second
        # run, which sees the number after "to the power of", reads it as the first does
        ("It held x¹¹¹² participants.", "It held x to the power of 1112 participants."),
        ("It held x^1112 participants.", "It held x to the power of 1112 participants."),
        ("It held x^2019 participants.", "It held x to the power of 2019 participants."),
        (
            "It held x to the power of 1112 participants.",
            "It held x to the power of 1112 participants.",
        ),
        # a count after any other word is read as before
        ("It held 1112 participants.", "It held 1,112 participants."),
        ("It held the power of 1112 participants.", "It held the power of 1,112 participants."),
    ],
)
def test_a_power_s_exponent_is_no_count_on_either_run(printed: str, said: str) -> None:
    first = _read_all(printed)
    assert first == said
    assert _read_all(first) == first


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # #335 (D-605): a unit power after a fraction read as words is the units step's, as
        # after the printed fraction on the first run
        ("It is 1 half s⁻¹ here.", "It is 1 half s⁻¹ here."),
        ("It is 3 quarters s⁻¹ here.", "It is 3 quarters s⁻¹ here."),
        ("It is 3 quarters m s⁻¹ here.", "It is 3 quarters m s⁻¹ here."),
        ("It is 2 thirds W m⁻² here.", "It is 2 thirds W m⁻² here."),
        # a letter power after a word that is no fraction is read as before
        ("The quarters s⁻¹ here.", "The quarters s to the power of minus 1 here."),
        ("It is 3 apples s⁻¹ here.", "It is 3 apples s to the power of minus 1 here."),
    ],
)
def test_a_unit_power_after_a_read_fraction_is_left_to_the_units_step(
    printed: str, said: str
) -> None:
    assert read(printed) == said


@pytest.mark.parametrize("printed", ["It is 1/2 s⁻¹ here.", "It is −3/4 m s⁻¹ here."])
def test_a_unit_power_after_a_fraction_reads_the_same_on_a_second_run(printed: str) -> None:
    first = _read_all(printed)
    assert _read_all(first) == first


def test_the_numbers_step_keeps_its_contract_on_the_issue_shapes() -> None:
    """#210, #340: the conformance check the nightly property runs, on the shapes it found."""
    for text in ("10^250 000 000", "3 × 10−410^2"):
        check_text_step(STEP, [make_document([(BlockKind.PARAGRAPH, text)])], allow_ask=False)


def test_a_fraction_word_after_a_longer_number_is_no_fraction_reading() -> None:
    """Pins the look-behind of `_UNIT_CHAIN_AFTER_FRACTION` (#359): the step
    reads no fraction with a decimal or longer numerator, so "2.5 quarters" or "1,003
    halves" is prose, and a letter power after it is read as before."""
    assert read("It is 2.5 quarters s⁻¹ here.") == (
        "It is 2.5 quarters s to the power of minus 1 here."
    )
    assert read("It is 1,003 halves s⁻¹ here.") == (
        "It is 1,003 halves s to the power of minus 1 here."
    )


# ---- slash dates by the language tag (#131) ---------------------------------------------------


def _both_runs(text: str, language: str) -> tuple[str, str]:
    """The whole chain's first run of a paragraph in `language`, and a second run over it."""
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    context = StepContext(language)
    first = run_steps(document, context, strict=True)
    assert not first.problems
    second = run_steps(rebuilt_from_script(document, first.script()), context, strict=True)
    return spoken_text(first.script()), spoken_text(second.script())


@pytest.mark.parametrize(
    ("printed", "language", "said"),
    [
        # the region alone orders the date, in any letter case and after a script subtag
        ("On 03/12/2019.", "en-US", "On March 12, 2019."),
        ("On 03/12/2019.", "en-us", "On March 12, 2019."),
        ("On 03/12/2019.", "en-Latn-US", "On March 12, 2019."),
        ("On 03/12/2019.", "en-GB", "On 3 December 2019."),
        ("On 03/12/2019.", "en-gb", "On 3 December 2019."),
        ("On 03/12/2019.", "en", "On 03/12/2019."),
        ("On 03/12/2019.", "en-AU", "On 03/12/2019."),
        ("On 03/12/2019.", "en-CA", "On 03/12/2019."),
        ("On 03/12/2019.", "en-IE", "On 03/12/2019."),
        ("Am 03/12/2019 und 3/4 davon.", "de", "Am 03/12/2019 und 3 Viertel davon."),
        ("Am 03/12/2019 und 3/4 davon.", "de-DE", "Am 03/12/2019 und 3 Viertel davon."),
        # leap days, and a day the month lacks
        ("On 02/29/2020 and 29/02/2020.", "en-US", "On February 29, 2020 and 29/02/2020."),
        ("On 02/29/2020 and 29/02/2020.", "en-GB", "On 02/29/2020 and 29 February 2020."),
        ("On 02/29/1900 and 02/29/2000.", "en-US", "On 02/29/1900 and February 29, 2000."),
        ("On 04/31/2019 and 31/04/2019.", "en-US", "On 04/31/2019 and 31/04/2019."),
        ("On 04/31/2019 and 31/04/2019.", "en-GB", "On 04/31/2019 and 31/04/2019."),
        ("On 00/12/2019 and 12/00/2019.", "en-GB", "On 00/12/2019 and 12/00/2019."),
        # the ISO date's years only, and four digits of them
        (
            "On 01/01/1499, 01/01/1500 and 01/01/2100.",
            "en-GB",
            "On 01/01/1499, 1 January 1500 and 01/01/2100.",
        ),
        ("On 03/12/19 and 03/12/02019.", "en-US", "On 03/12/19 and 03/12/02019."),
        # a range read "to" between two dates reads both, as two ISO dates are (#957)
        ("From 03/12/2019–05/12/2019.", "en-US", "From March 12, 2019 to May 12, 2019."),
        ("From 03/12/2019–05/12/2019.", "en-GB", "From 3 December 2019 to 5 December 2019."),
        # what a slash date is glued to, or a sign before it, leaves it as printed
        ("It is 03/12/2019-05/12/2019.", "en-GB", "It is 03/12/2019-05/12/2019."),
        (
            "It is v03/12/2019, a/03/12/2019 and 03/12/2019/x.",
            "en-US",
            "It is v03/12/2019, a/03/12/2019 and 03/12/2019/x.",
        ),
        (
            "It is p = 03/12/2019, p < 03/12/2019 and p equals 03/12/2019.",
            "en-US",
            "It is p equals 03/12/2019, p less than 03/12/2019 and p equals 03/12/2019.",
        ),
        ("It is in docs/03/12/2019.txt here.", "en-GB", "It is in docs/03/12/2019.txt here."),
        # a year a second run would read on: a count, a ratio
        ("On 03/12/2019 patients came.", "en-US", "On 03/12/2019 patients came."),
        ("On 03/12/2019 patients came.", "en-GB", "On 3 December 2019 patients came."),
        ("On 03/12/2019:3 here.", "en-GB", "On 03/12/2019:3 here."),
        ("On 03/12/2019: here.", "en-GB", "On 3 December 2019: here."),
        # fractions and slash chains that are no date read as before
        ("It is 3/4, 12/20 and 24/7.", "en-US", "It is 3 quarters, 12 out of 20 and 24/7."),
        ("It is 3/4, 12/20 and 24/7.", "en-GB", "It is 3 quarters, 12 out of 20 and 24/7."),
        # a day or month of one digit reads as the two-digit form, never with a leading zero
        # (#1499)
        ("It opened on 3/12/2019.", "en-US", "It opened on March 12, 2019."),
        ("On 03/2/2019 and 3/2/2019.", "en-US", "On March 2, 2019 and March 2, 2019."),
        ("On 3/02/2019.", "en-US", "On March 2, 2019."),
        ("On 2/29/2020.", "en-US", "On February 29, 2020."),
        (
            "On 2/29/2019, 4/31/2019, 13/1/2019, 0/12/2019 and 12/0/2019.",
            "en-US",
            "On 2/29/2019, 4/31/2019, 13/1/2019, 0/12/2019 and 12/0/2019.",
        ),
        ("It opened on 3/12/2019.", "en-GB", "It opened on 3 December 2019."),
        ("On 03/2/2019 and 3/2/2019.", "en-GB", "On 3 February 2019 and 3 February 2019."),
        ("On 3/02/2019.", "en-GB", "On 3 February 2019."),
        ("On 29/2/2020 and 13/1/2019.", "en-GB", "On 29 February 2020 and 13 January 2019."),
        (
            "On 1/13/2019, 29/2/2019, 0/12/2019 and 12/0/2019.",
            "en-GB",
            "On 1/13/2019, 29/2/2019, 0/12/2019 and 12/0/2019.",
        ),
        *[
            (
                "On 3/12/2019, 03/2/2019, 3/2/2019 and 29/2/2020.",
                tag,
                "On 3/12/2019, 03/2/2019, 3/2/2019 and 29/2/2020.",
            )
            for tag in ("en", "en-AU", "en-CA", "de", "de-DE")
        ],
        *[
            (
                "On 3/12/19, 3/12/02019, 1/1/1499 and 1/1/2100.",
                tag,
                "On 3/12/19, 3/12/02019, 1/1/1499 and 1/1/2100.",
            )
            for tag in ("en-US", "en-GB")
        ],
        *[
            (
                "It is 003/12/2019, 3/123/2019, v3/12/2019, a/3/12/2019, 3/12/2019/x and "
                "3/12/2019-4/12/2019.",
                tag,
                "It is 003/12/2019, 3/123/2019, v3/12/2019, a/3/12/2019, 3/12/2019/x and "
                "3/12/2019-4/12/2019.",
            )
            for tag in ("en-US", "en-GB")
        ],
        ("From 3/1/2019–03/05/2019.", "en-US", "From March 1, 2019 to March 5, 2019."),
        ("From 3/1/2019–03/05/2019.", "en-GB", "From 3 January 2019 to 3 May 2019."),
        *[
            (
                "About 3/4 of them, 12/20 in all, 1/2/3 and 24/7.",
                tag,
                "About 3 quarters of them, 12 out of 20 in all, 1/2/3 and 24/7.",
            )
            for tag in ("en-US", "en-GB", "en")
        ],
    ],
)
def test_a_slash_date_reads_by_the_region_of_the_tag(
    printed: str, language: str, said: str
) -> None:
    assert _both_runs(printed, language) == (said, said)


@pytest.mark.parametrize(
    "printed",
    ["⇐=03/02/2019", "A ⇐= 03/02/2019 here.", "03/02/2019=⇒ B", "A ←− 03/02/2019 here."],
)
def test_a_slash_date_beside_an_arrow_in_pieces_keeps_the_contract(printed: str) -> None:
    document = make_document([(BlockKind.PARAGRAPH, printed)], "en-GB")
    check_text_step(STEP, [document], allow_ask=False)


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("⇐=03/02/2019", "⇐March 2, 2019"),
        ("03/02/2019==⇒ B", "March 2, 2019 implies B"),
        ("A ⇐ = 03/02/2019 here.", "A is implied by equals 03/02/2019 here."),
        ("A ⇐ 03/02/2019 here.", "A is implied by March 2, 2019 here."),
        ("A ⇐=⇒ 03/02/2019 here.", "A if and only if March 2, 2019 here."),
        ("A = 03/02/2019 here.", "A equals 03/02/2019 here."),
        ("A <= 03/02/2019 here.", "A less than or equal to 03/02/2019 here."),
    ],
)
def test_a_slash_date_distinguishes_arrow_pieces_from_signs(printed: str, said: str) -> None:
    assert _both_runs(printed, "en-US") == (said, said)


# whether a date reads must come out the same on the printed text and on a first run's
# script (#131): what a second run would read with the year, or a half-read range, leaves the
# date as printed; when in doubt the date stays as printed
@pytest.mark.parametrize(
    ("printed", "language", "said"),
    [
        # a unit the units step would read after the year on a second run
        *[
            (f"On 03/12/2019 {unit}.", "en-GB", f"On 03/12/2019 {unit}.")
            for unit in ("kg", "s", "min", "h", "ms", "mg", "μm")
        ],
        # standalone °C is already read on the first run (#2382): en-GB reads the date, while
        # en-US would read "March 12, 2,019 degrees" as a count on a second run
        ("On 03/12/2019 °C.", "en-GB", "On 3 December 2019 degrees Celsius."),
        ("On 03/12/2019 °C.", "en-US", "On 03/12/2019 degrees Celsius."),
        ("On 2019-03-12 °C.", "en-GB", "On 12 March 2019 degrees Celsius."),
        ("On 03/12/2019 Hz.", "en-US", "On 03/12/2019 Hz."),
        ("On 03/12/2019 K.", "en-US", "On 03/12/2019 K."),
        ("From 03/12/2019–05/12/2019 kg.", "en-GB", "From 03/12/2019 to 05/12/2019 kg."),
        # a times sign or "x" and a number after it, under either region
        ("It is 03/12/2019 x 3.", "en-GB", "It is 03/12/2019 x 3."),
        ("It is 03/12/2019 × 3.", "en-GB", "It is 03/12/2019 times 3."),
        ("It is 03/12/2019 x 3.", "en-US", "It is 03/12/2019 x 3."),
        # a range of two slash dates reads both or neither
        (
            "From 03/12/2019–05/12/2019 patients.",
            "en-US",
            "From 03/12/2019 to 05/12/2019 patients.",
        ),
        ("From 03/12/2019 to 05/12/2019.", "en-US", "From March 12, 2019 to May 12, 2019."),
        ("From 03/12/2019 to 05/12/2019.", "en-GB", "From 3 December 2019 to 5 December 2019."),
        # a date joined by a dash or "to" to a number that is no slash date
        ("From 03–05/12/2019.", "en-US", "From 03 to 05/12/2019."),
        ("From 03–05/12/2019.", "en-GB", "From 03 to 05/12/2019."),
        ("From 03/12–05/12/2019.", "en-US", "From 03 out of 12 to 05/12/2019."),
        ("From 03/12–05/12/2019.", "en-GB", "From 03 out of 12 to 05/12/2019."),
        (
            "From 03/12/2019–5 and 5–03/12/2019.",
            "en-GB",
            "From 03/12/2019 to 5 and 5 to 03/12/2019.",
        ),
        # a comparison or equals sign, or its spoken word, after the date
        ("It was 10/12/2000 = 0.0004.", "en-US", "It was 10/12/2000 equals 0.0004."),
        (
            "It was 10/12/2000 < 0.0004 and 10/12/2000 equals 3.",
            "en-GB",
            "It was 10/12/2000 less than 0.0004 and 10/12/2000 equals 3.",
        ),
        # a number or numeral before it, which is joined to a number but read before a month
        # name (the nightly property found it under en-US)
        ("Phase I 03/02/2019 here.", "en-US", "Phase I 03/02/2019 here."),
        ("Type II 03/02/2019 here.", "en-US", "Type II 03/02/2019 here."),
        ("It is 2.50 03/02/2019 here.", "en-US", "It is 2.50 03/02/2019 here."),
        ("It is 10⁶ 03/02/2019 here.", "en-US", "It is 10⁶ 03/02/2019 here."),
        ("It is x^2 03/02/2019 here.", "en-US", "It is x squared March 2, 2019 here."),
        ("Phase I 03/02/2019 here.", "en-GB", "Phase I 3 February 2019 here."),
        # accepted: a date after a word cannot be told from a date
        (
            "Vol. 12/03/2019 and Version 01/02/2003.",
            "en-GB",
            "Vol. 12 March 2019 and Version 1 February 2003.",
        ),
        (
            "Vol. 12/03/2019 and Version 01/02/2003.",
            "en-US",
            "Vol. December 3, 2019 and Version January 2, 2003.",
        ),
        # a minus sign or its word before it, as the other signs: a first run reads the sign
        # "minus", and the date must read the same after that word
        ("It is −03/12/2019.", "en-GB", "It is minus 03/12/2019."),
        ("−03/12/2019 was cold.", "en-US", "minus 03/12/2019 was cold."),
        ("−03/12/2019 was cold.", "en-GB", "minus 03/12/2019 was cold."),
        ("It is − 03/12/2019.", "en-US", "It is minus 03/12/2019."),
        ("It is − 03/12/2019.", "en-GB", "It is minus 03/12/2019."),
        ("It is minus 03/12/2019.", "en-US", "It is minus 03/12/2019."),
        # a number right before it, in figures or as a first run writes one
        (
            "Patient 7 scored 1/2 03/12/2019 at baseline.",
            "en-US",
            "Patient 7 scored 1 out of 2 03/12/2019 at baseline.",
        ),
        (
            "Patient 7 scored 1/2 03/12/2019 at baseline.",
            "en-GB",
            "Patient 7 scored 1 out of 2 03/12/2019 at baseline.",
        ),
        (
            "Score 17/20 03/12/2019 and 1/4 04/12/2019.",
            "en-US",
            "Score 17 out of 20 03/12/2019 and 1 out of 4 04/12/2019.",
        ),
        ("It is 3/4 03/12/2019.", "en-US", "It is 3 out of 4 03/12/2019."),
        ("It is 3/4 03/12/2019.", "en-GB", "It is 3 out of 4 03/12/2019."),
        (
            "It is 2 03/12/2019 and 0.5 03/12/2019.",
            "en-US",
            "It is 2 03/12/2019 and 0.5 03/12/2019.",
        ),
        (
            "It is 2 03/12/2019 and 0.5 03/12/2019.",
            "en-GB",
            "It is 2 03/12/2019 and 0.5 03/12/2019.",
        ),
        ("It is 1 out of 2 03/12/2019.", "en-US", "It is 1 out of 2 03/12/2019."),
        # every guard holds for a day or month of one digit (#1499)
        ("From 3/1–3/5/2019.", "en-US", "From 3/1 to 3/5/2019."),
        ("From 3/1–3/5/2019.", "en-GB", "From 3/1 to 3/5/2019."),
        ("From 3/12/2019–5.", "en-US", "From 3/12/2019 to 5."),
        ("From 3/12/2019–5.", "en-GB", "From 3/12/2019 to 5."),
        ("From 3/1/2019–03/05/2019 kg.", "en-GB", "From 3/1/2019 to 03/05/2019 kg."),
        (
            "It is p = 3/12/2019 and p equals 3/2/2019.",
            "en-US",
            "It is p equals 3/12/2019 and p equals 3/2/2019.",
        ),
        (
            "It is p = 3/12/2019 and p equals 3/2/2019.",
            "en-GB",
            "It is p equals 3/12/2019 and p equals 3/2/2019.",
        ),
        ("It was 3/2/2000 = 0.0004.", "en-US", "It was 3/2/2000 equals 0.0004."),
        ("It is −3/12/2019.", "en-GB", "It is minus 3/12/2019."),
        ("It is minus 3/2/2019.", "en-US", "It is minus 3/2/2019."),
        ("It is minus 3/2/2019.", "en-GB", "It is minus 3/2/2019."),
        (
            "Patient 7 scored 1/2 3/12/2019 at baseline.",
            "en-GB",
            "Patient 7 scored 1 out of 2 3/12/2019 at baseline.",
        ),
        ("It is 2 3/2/2019 and 0.5 3/2/2019.", "en-US", "It is 2 3/2/2019 and 0.5 3/2/2019."),
        ("On 3/12/2019 kg.", "en-GB", "On 3/12/2019 kg."),
        ("On 3/2/2019 Hz.", "en-US", "On 3/2/2019 Hz."),
        ("It is 3/12/2019 x 3.", "en-GB", "It is 3/12/2019 x 3."),
        ("It is 3/12/2019 × 3.", "en-US", "It is 3/12/2019 times 3."),
        ("On 3/12/2019 patients came.", "en-US", "On 3/12/2019 patients came."),
        ("On 3/12/2019 patients came.", "en-GB", "On 3 December 2019 patients came."),
        ("On 3/12/2019:3 here.", "en-GB", "On 3/12/2019:3 here."),
        ("On 3/2/2019:3 here.", "en-US", "On 3/2/2019:3 here."),
        ("Phase I 3/2/2019 here.", "en-US", "Phase I 3/2/2019 here."),
        ("It is 10⁶ 3/2/2019 here.", "en-US", "It is 10⁶ 3/2/2019 here."),
        ("Phase I 3/2/2019 here.", "en-GB", "Phase I 3 February 2019 here."),
    ],
)
def test_a_slash_date_a_second_run_would_read_otherwise_stays_as_printed(
    printed: str, language: str, said: str
) -> None:
    assert _both_runs(printed, language) == (said, said)


# slash dates separated by nothing but whitespace (a flattened table row) are one run, as a
# range is: they all read, or all stay as printed, as ISO dates in a row all read (#1502)
@pytest.mark.parametrize(
    ("printed", "language", "said"),
    [
        (
            "Days 03/12/2019 04/12/2019 05/12/2019.",
            "en-US",
            "Days March 12, 2019 April 12, 2019 May 12, 2019.",
        ),
        (
            "Days 03/12/2019 04/12/2019 05/12/2019.",
            "en-GB",
            "Days 3 December 2019 4 December 2019 5 December 2019.",
        ),
        *[
            (
                "Days 03/12/2019 04/12/2019 05/12/2019.",
                tag,
                "Days 03/12/2019 04/12/2019 05/12/2019.",
            )
            for tag in ("en", "en-AU")
        ],
        ("Tage 03/12/2019 04/12/2019.", "de", "Tage 03/12/2019 04/12/2019."),
        # a tab, a line break or several spaces inside the run
        ("Days 3/12/2019\t4/12/2019.", "en-US", "Days March 12, 2019 April 12, 2019."),
        ("Days 03/12/2019\n04/12/2019.", "en-GB", "Days 3 December 2019 4 December 2019."),
        ("Days 03/12/2019   04/12/2019.", "en-US", "Days March 12, 2019 April 12, 2019."),
        # a range inside the run joins it too
        (
            "Days 03/12/2019 04/12/2019–05/12/2019.",
            "en-GB",
            "Days 3 December 2019 4 December 2019 to 5 December 2019.",
        ),
        # all or none: an impossible date anywhere in the run
        ("03/12/2019 13/13/2019", "en-US", "03/12/2019 13/13/2019"),
        ("13/13/2019 03/12/2019", "en-US", "13/13/2019 03/12/2019"),
        (
            "Days 03/12/2019 31/04/2019 05/12/2019.",
            "en-GB",
            "Days 03/12/2019 31/04/2019 05/12/2019.",
        ),
        # all or none: a count after the last date (en-US only), a unit after it
        (
            "Days 03/12/2019 04/12/2019 patients.",
            "en-US",
            "Days 03/12/2019 04/12/2019 patients.",
        ),
        (
            "Days 03/12/2019 04/12/2019 patients.",
            "en-GB",
            "Days 3 December 2019 4 December 2019 patients.",
        ),
        ("Days 03/12/2019 04/12/2019 kg.", "en-GB", "Days 03/12/2019 04/12/2019 kg."),
        ("Days 03/12/2019 04/12/2019 x 3.", "en-US", "Days 03/12/2019 04/12/2019 x 3."),
        # all or none: a number in figures, or a sign, before the first date
        ("Days 2 03/12/2019 04/12/2019.", "en-US", "Days 2 03/12/2019 04/12/2019."),
        ("Days 2 03/12/2019 04/12/2019.", "en-GB", "Days 2 03/12/2019 04/12/2019."),
        ("p = 03/12/2019 04/12/2019.", "en-US", "p equals 03/12/2019 04/12/2019."),
        # a two-digit year is no slash date, so it stays a number before the next one
        ("03/12/19 04/12/2019", "en-US", "03/12/19 04/12/2019"),
        ("03/12/19 04/12/2019", "en-GB", "03/12/19 04/12/2019"),
        # dates separated by ";" or "," stay independent
        (
            "Days 03/12/2019; 04/12/2019 patients.",
            "en-US",
            "Days March 12, 2019; 04/12/2019 patients.",
        ),
        (
            "Days 03/12/2019, 04/12/2019 patients.",
            "en-US",
            "Days March 12, 2019, 04/12/2019 patients.",
        ),
        ("03/12/2019, 13/13/2019", "en-US", "March 12, 2019, 13/13/2019"),
        ("03/12/2019; 13/13/2019", "en-GB", "3 December 2019; 13/13/2019"),
        # after "3 times" or an en dash a slash date reads, as an ISO date does; a true minus
        # sign keeps it as printed
        ("3 × 03/12/2019", "en-US", "3 times March 12, 2019"),
        ("3 × 03/12/2019", "en-GB", "3 times 3 December 2019"),
        ("3 x 03/12/2019", "en-US", "3 times March 12, 2019"),
        ("–03/12/2019", "en-US", "–March 12, 2019"),
        ("–03/12/2019", "en-GB", "–3 December 2019"),
        ("−03/12/2019", "en-US", "minus 03/12/2019"),
    ],
)
def test_slash_dates_in_a_row_read_all_or_none(printed: str, language: str, said: str) -> None:
    assert _both_runs(printed, language) == (said, said)


_TAGS = st.sampled_from(["en-US", "en-GB", "en", "en-AU", "en-Latn-US", "de"])
_BEFORE = st.sampled_from(
    ["On ", "(", "[", "", "x", "/", "-", "–", "p = ", "equals ", "~", "−", "1 ", ": ",
     "Table ", "in ", "Smith, ", "\n",
     # a unit, "x N", a sign or a dash-joined part before it
     "5 kg ", "3 x ", "3 × ", "3 times ", "≤ ", "less than ", "3–", "03–", "03/12–",
     "03/12/2019–", "03/12/2019 to ", "13/13/2019–", "5 to ", "3 - ", "3 − ", "Vol. ",
     # a fraction, a bare number or a minus sign before it, which a first run rewrites
     "1/2 ", "17/20 ", "3/4 ", "2 ", "0.5 ", "2.50 ", "1 out of 2 ", "− ", "−", "minus ",
     "x − ", "7 scored 1/2 ", "Phase I ", "10⁶ ",
     # a slash date of one-digit parts joined before it (#1499)
     "3/1/2019–", "3/1–", "3/1/2019 to "]
)  # fmt: skip
_AFTER = st.sampled_from(
    [".", ",", ")", "", " patients", " is", ":3", ": x", "–3", "-1", "/x", "x", "¹",
     " × 3", " = 3", ".5", " 2020", "–05/12/2019", "\n",
     # a unit, "x N", a sign or a dash-joined part after it
     " kg", " s", " °C", " Hz", " K", " μm", "%", " x 3", " times 3", " = 0.5", " < 3",
     " equals 3", " less than 3", " ≥ 2", "–5", " to 5", " - 5", " − 5", " to 05/12/2019",
     "–05/12/2019 kg", "–05/12/2019 patients", "–13/13/2019", "–05/12/19", " x",
     # a slash date of one-digit parts joined after it (#1499)
     "–3/5/2019", " to 3/5/2019", "–3/5/2019 kg", "–13/1/2019", "–3/5"]
)  # fmt: skip


_WIDTH = st.sampled_from([1, 2])


@st.composite
def _slash_dates(draw: st.DrawFn) -> Document:
    if draw(st.booleans()):  # a real date, in either order, so most examples read one
        day = draw(st.dates(datetime.date(1500, 1, 1), datetime.date(2099, 12, 31)))
        first, second = (day.month, day.day) if draw(st.booleans()) else (day.day, day.month)
        year = day.year
    else:
        first = draw(st.integers(0, 32))
        second = draw(st.integers(0, 32))
        year = draw(st.sampled_from([19, 1499, 1500, 1900, 2000, 2019, 2020, 2099, 2100]))
    # a part of one or two digits, with or without a leading zero (#1499)
    date = f"{first:0{draw(_WIDTH)}d}/{second:0{draw(_WIDTH)}d}/{year}"
    text = draw(_BEFORE) + date + draw(_AFTER)
    return make_document([(BlockKind.PARAGRAPH, text)], draw(_TAGS))


@given(_slash_dates())
@example(make_document([(BlockKind.PARAGRAPH, "03/12/2019 patients")], "en-US"))
@example(make_document([(BlockKind.PARAGRAPH, "(03/12/2019)")], "en-GB"))
@example(make_document([(BlockKind.PARAGRAPH, "On 03/12/2019 kg.")], "en-GB"))
@example(make_document([(BlockKind.PARAGRAPH, "03/12/2019 x 3")], "en-GB"))
@example(make_document([(BlockKind.PARAGRAPH, "03–05/12/2019")], "en-US"))
@example(make_document([(BlockKind.PARAGRAPH, "10/12/2000 = 0.0004")], "en-US"))
@example(make_document([(BlockKind.PARAGRAPH, "1/2 03/12/2019")], "en-US"))
@example(make_document([(BlockKind.PARAGRAPH, "\u221203/12/2019")], "en-US"))
@example(make_document([(BlockKind.PARAGRAPH, "3/1/2019\u201303/05/2019")], "en-US"))
@example(make_document([(BlockKind.PARAGRAPH, "Phase I 3/2/2019 here")], "en-US"))
def test_a_slash_date_keeps_the_contract_and_reads_the_same_on_a_second_run(
    document: Document,
) -> None:
    check_text_step(STEP, [document], allow_ask=False)
    first, second = _both_runs(document.blocks[0].text, document.language)
    assert first == second


_GAPS = st.sampled_from([" ", "  ", "\t", "\n", " \n"])
# what may stand beside a row without being glued to its first or last date, so the row is
# one run: its dates all read or all stay as printed
_BESIDE_ROW = (
    st.sampled_from(["", "Days ", "(", "\n", "2 ", "1/2 ", "p = ", "\u2013", "3 \u00d7 "]),
    st.sampled_from(["", ".", ",", ")", "\n", " patients", " kg", " x 3", ":3", " = 3"]),
)
_PRINTED_DATE = re.compile(r"(?<![\d/])\d\d/\d\d/(?:1|2)\d+")


@st.composite
def _slash_date_rows(draw: st.DrawFn, beside: tuple[st.SearchStrategy[str], ...]) -> Document:
    dates = []
    for _ in range(draw(st.integers(2, 3))):
        first, second = draw(st.integers(1, 13)), draw(st.integers(1, 31))
        dates.append(f"{first:02d}/{second:02d}/{draw(st.sampled_from([19, 2019, 2020]))}")
    row = dates[0] + "".join(draw(_GAPS) + date for date in dates[1:])
    text = draw(beside[0]) + row + draw(beside[1])
    return make_document([(BlockKind.PARAGRAPH, text)], draw(st.sampled_from(["en-US", "en-GB"])))


@given(_slash_date_rows((_BEFORE, _AFTER)))
@example(make_document([(BlockKind.PARAGRAPH, "Days 03/12/2019 04/12/2019 patients")], "en-US"))
@example(make_document([(BlockKind.PARAGRAPH, "03/12/2019 13/13/2019")], "en-GB"))
def test_a_row_of_slash_dates_keeps_the_contract_and_reads_the_same_on_a_second_run(
    document: Document,
) -> None:
    check_text_step(STEP, [document], allow_ask=False)
    first, second = _both_runs(document.blocks[0].text, document.language)
    assert first == second


@given(_slash_date_rows(_BESIDE_ROW))
@example(make_document([(BlockKind.PARAGRAPH, "Days 2 03/12/2019 04/12/2019")], "en-GB"))
def test_a_row_of_slash_dates_reads_all_or_none(document: Document) -> None:
    printed = _PRINTED_DATE.findall(document.blocks[0].text)
    if any(date.endswith("/19") for date in printed):
        return  # a two-digit year is no slash date: the row is two runs, or none
    first, _ = _both_runs(document.blocks[0].text, document.language)
    assert len(_PRINTED_DATE.findall(first)) in (0, len(printed))


@given(
    st.dates(min_value=datetime.date(1500, 1, 1), max_value=datetime.date(2099, 12, 31)),
    _WIDTH,
    _WIDTH,
)
def test_every_real_date_reads_its_day_month_and_year(
    day: datetime.date, day_width: int, month_width: int
) -> None:
    # a day or month of one digit reads as one of two (#1499)
    d, m = f"{day.day:0{day_width}d}", f"{day.month:0{month_width}d}"
    us = read_in(f"On {m}/{d}/{day.year}.", "en-US")
    gb = read_in(f"On {d}/{m}/{day.year}.", "en-GB")
    assert us == f"On {day:%B} {day.day}, {day.year}."
    assert gb == f"On {day.day} {day:%B} {day.year}."


def read_in(text: str, language: str) -> str:
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    return spoken_text(apply_edits(document, STEP.find(document, StepContext(language))))


def test_the_unit_questions_need_no_region_of_the_tag() -> None:
    """The numbers step asks the units step's readings in "en" whatever the job's region (a
    span, the times sign and whether the reading's first word is a plural), so a region's own
    unit names must agree with the base ones on that plural check (#1495)."""
    from sci2audio.textprep import numbers
    from sci2audio.textprep.wordlists import units

    listed = tomllib.loads(
        (Path(numbers.__file__).parent / "data/en/units.toml").read_text(encoding="utf-8")
    )
    regions = sorted({region for unit in listed["unit"] for region in unit.get("region", {})})
    assert regions == ["US"]  # a region added to the list is checked here too
    base = units("en")
    assert base is not None
    for region in regions:
        regional = units(f"en-{region}")
        assert regional is not None
        for own, theirs in zip(base.units, regional.units, strict=True):
            for word, other in ((own.plural, theirs.plural), (own.singular, theirs.singular)):
                assert numbers._plural(word.split()[0]) == numbers._plural(other.split()[0]), (
                    word,
                    other,
                )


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
        # #2193 (D-577): a range's signed second number whose "-" ends a line before a digit
        # is read as the joined form the hyphens step leaves, which a second run sees
        ("1\u2013-\n1", "1 to -1"),
        ("1\u20131\u2013-\n1", "1 to 1 to -1"),
        ("2\u2013-\n3", "2 to -3"),
        # unchanged: no line break, a break after the dash or after a true minus sign
        ("1\u2013-1", "1 to -1"),
        ("1\u20131\u2013-1", "1 to 1 to -1"),
        ("1\u20131\u2013\n1", "1 to 1 to 1"),
        ("1\u20131-\n1", "1 to 1-1"),
        ("1\u20131\u2013\u2212\n1", "1 to 1\u2013 minus 1"),
    ],
)
def test_a_range_to_a_negative_number_over_a_line_break_reads_the_same_on_a_second_run(
    printed: str, said: str
) -> None:
    assert first_and_second_run(printed, "en") == (said, said)
