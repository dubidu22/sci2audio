# ruff: noqa: RUF001  (dashes, quotes and symbols are meant as papers print them)
"""Citations: asides removed, citations the sentence needs read briefly (TP-03, TP-04, K2,
#66, D-171 to D-173).

Unit cases for numeric and author-year citations with the exact spans, replacements and
reasons, the brackets that are not citations, and Hypothesis properties on sentences built
around citations.
"""

import re
from collections.abc import Callable
from itertools import pairwise
from pathlib import Path

import pytest
from hypothesis import assume, example, given
from hypothesis import strategies as st
from linear_time import assert_linear

from sci2audio.core import Block, BlockKind, Document, Edit, EditKind, Section, Span
from sci2audio.extraction import extract_markdown
from sci2audio.layout import build_document
from sci2audio.testing import check_text_step, make_document, rebuilt_from_script
from sci2audio.testing.regression import render
from sci2audio.textprep import (
    DEFAULT_SWITCHED_OFF,
    Category,
    CitationStep,
    NumbersStep,
    Stage,
    Status,
    StepContext,
    StepRun,
    citations,
    run_steps,
    spoken_text,
)
from sci2audio.textprep.citations import brackets, listed_keys
from sci2audio.textprep.footnotes import CITATION_LANGUAGES, superscript_citations
from sci2audio.textprep.references import numbered_entries

EN = StepContext("en")
STEP = CitationStep()


def read(text: str, kind: BlockKind = BlockKind.PARAGRAPH) -> str:
    document = make_document([Block(kind, text)])
    lines = render(run_steps(document, EN, (STEP,), strict=True))
    return lines[0] if lines else ""


def edits(text: str) -> list[Edit]:
    return STEP.find(make_document([(BlockKind.PARAGRAPH, text)]), EN)


# ---- numeric citations (D-171, D-172) -------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "spoken"),
    [
        ("It is not representational [127]. Next.", "It is not representational. Next."),
        ("Reported before [5-12; 14], and again.", "Reported before, and again."),
        ("Found [2–6, 16, 17].", "Found."),
        ("Found [52,63,68,74].", "Found."),
        ("Found [11, 12, 20, 34, 40–\n43] too.", "Found too."),
        ("Found [12a, 12b].", "Found."),
        ("Shown before [7]; that is, also later.", "Shown before; that is, also later."),
        ("[3] Smith, J. A study.", "Smith, J. A study."),  # an entry of an unheaded list
    ],
)
def test_a_numeric_citation_that_is_an_aside_is_removed(text: str, spoken: str) -> None:
    assert read(text) == spoken


@pytest.mark.parametrize(
    ("text", "spoken"),
    [
        ("Discussed in [26, 61, 86, 93, 128].", "Discussed in references 26, 61, 86, 93 and 128."),
        ("As shown by [12], it holds.", "As shown by reference 12, it holds."),
        ("As shown by [2–6], it holds.", "As shown by references 2 to 6, it holds."),
        ("Similar to [8–10, 16, 44].", "Similar to references 8 to 10, 16 and 44."),
        ("The blueprint of Refs. [53, 58].", "The blueprint of references 53 and 58."),
        ("In the sense used in Ref. [1] for it.", "In the sense used in reference 1 for it."),
        # the space printed after the bracket stays, as the read citation changes nothing
        # around it ("(reference 53" until #2131)
        ("A thought ( [53] discusses it).", "A thought ( reference 53 discusses it)."),
        ("It holds. [12] showed that.", "It holds. Reference 12 showed that."),
        ("8See [47] for discussions.", "8See reference 47 for discussions."),
        ("(see also [15] for a recent view)", "(see also reference 15 for a recent view)"),
        (
            "(see [37, 88] and references therein)",
            "(see references 37 and 88 and references therein)",
        ),
    ],
)
def test_a_numeric_citation_the_sentence_needs_is_read_as_references(
    text: str, spoken: str
) -> None:
    assert read(text) == spoken


@pytest.mark.parametrize(
    ("text", "spoken"),
    [
        ("In philosophy [52] (see also [48, 135]), and more.", "In philosophy, and more."),
        ("Within experiences (see [113,131]). Next.", "Within experiences. Next."),
        ("Mental (cf. [23, 24]; e.g., [5]). Next.", "Mental. Next."),
    ],
)
def test_a_bracket_of_lead_words_and_citations_goes_whole(text: str, spoken: str) -> None:
    assert read(text) == spoken


@pytest.mark.parametrize(
    "text",
    [
        "p: R → [0, 1] assigning",  # after a maths sign, and it holds 0
        "x ∈ [1, 2] and y = [3, 4]",
        "95% CI [1, 3] and the interval [2, 5] or range [1, 9]",
        "The median was 2 (IQR [1, 3]) days and (range [1, 3]).",
        "Bounds (min–max [1, 3]), (SD [1, 3]), (95% CrI [1, 3]) and (95% HDI [1, 3]).",
        "The ranges [1, 3] and [2, 4] overlap.",
        "Tr[⟨ρ⟩ j] and x[1] and f(x)[2]",  # glued to a word or bracket
        "rates [3e-4, 1e-4] and [1.2, 3.4] and [0]",
        "[n (−1) E ] and [S (0) E ]",
        "a list (1) and (2, 3)",  # round brackets are never numeric citations
        # "↔" is a maths sign: the numbers step writes a long two-way arrow as it (#527)
        "x ↔ [2] and y ←−→ [3]",
    ],
)
def test_maths_intervals_and_data_in_brackets_are_not_citations(text: str) -> None:
    assert edits(text) == []


def test_numeric_edits_name_the_citation_as_printed() -> None:
    aside, reading = edits("Found [2–6,\n16]. Discussed in Refs. [3, 5].")
    assert aside.kind is EditKind.REMOVE
    assert aside.span == Span(0, 5, 15)
    assert aside.reason == 'numeric citation "[2–6, 16]" is not read (TP-03)'
    assert reading.kind is EditKind.REPLACE
    assert reading.replacement == "references 3 and 5"
    assert reading.reason == (
        'citation "Refs. [3, 5]" is part of the sentence: read as "references 3 and 5" (TP-04)'
    )


@pytest.mark.parametrize(
    ("language", "text", "printed", "spoken"),
    [
        ("en", "Eq. ( [1] x =", "[1]", "reference 1"),
        ("en", "Fig. ( [1] [2] x =", "[1] [2]", "references 1 and 2"),
        ("en", "A thought ( [53] discusses it).", "[53]", "reference 53"),
        ("de", "Abb. ( [1] x =", "[1]", "Quelle 1"),
    ],
)
def test_a_citation_read_after_a_spaced_bracket_keeps_the_space(
    language: str, text: str, printed: str, spoken: str
) -> None:
    # the reading changes the citation only: had it taken the space, a second run would see
    # "(reference" glued to the bracket, and read "Eq." before it as "Equation" (#2131)
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    (reading,) = STEP.find(document, StepContext(language))
    assert reading.kind is EditKind.REPLACE
    assert text[reading.span.start : reading.span.end] == printed
    assert reading.replacement == spoken


@pytest.mark.parametrize(
    ("text", "printed"),
    [("Eq. ( [1]", " [1]"), ("as in ( [1], here", " [1]"), ("Fig. ( [1] [2]", " [1] [2]")],
)
def test_a_citation_removed_after_a_spaced_bracket_takes_the_space(text: str, printed: str) -> None:
    # a removal leaves no space hanging after the bracket: "as in (, here" (#2131)
    (removed,) = edits(text)
    assert removed.kind is EditKind.REMOVE
    assert text[removed.span.start : removed.span.end] == printed


@pytest.mark.parametrize(
    ("text", "printed", "spoken"),
    [
        ("See reference [1].", "reference [1]", "reference 1"),
        ("See references [1] or [3].", "references [1] or [3]", "references 1 or 3"),
        ("Two references [1] or [3] hold.", "references [1] or [3]", "references 1 or 3"),
    ],
)
def test_a_lowercase_reference_word_is_replaced_with_its_citation(
    text: str, printed: str, spoken: str
) -> None:
    # one edit from the noun to the bracket, naming both as printed (#1282, D-175)
    (reading,) = edits(text)
    assert reading.kind is EditKind.REPLACE
    assert text[reading.span.start : reading.span.end] == printed
    assert reading.replacement == spoken
    assert reading.reason.split('"')[1] == printed


def test_and_so_on_makes_an_aside() -> None:
    assert read("Time, and so on [42,67]. In all.") == "Time, and so on. In all."
    assert read("Sense and reference [52]. This.") == "Sense and reference. This."


# ---- author-year citations (D-173) ----------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "spoken"),
    [
        ("It differs from ggplot2 (Wickham, 2016). It is.", "It differs from ggplot2. It is."),
        ("Noise (Smith et al., 2019; Jones & Lee, 2020).", "Noise."),
        ("Cubic (Smith et al. 2019a, 2019b; Jones, in press).", "Cubic."),
        ("Cubic (Wilson et al., 2016a,b; Smith, n.d.).", "Cubic."),
        ("Formalism (Eisenstein, 2019, Chapter 10). Next.", "Formalism. Next."),
        ("Case (Rozenberg and Salomaa, 1997, Chapter 9).", "Case."),
        ("Runtime (Graham et al., 1980; Moore, 2000, inter alia), and", "Runtime, and"),
        ("Fine (Corazza et al.\n1994; Sánchez and Benedí 1997). See", "Fine. See"),
        ("Models (e.g., Smith & Lee, 2019; see also van der Berg, 2020).", "Models."),
        ("Tools (Pastor-Serrano & Perkó, 2021;\nRodrı́guez et al., 2020).", "Tools."),
        ("Doctors (WHO, 2020) agree.", "Doctors agree."),
        ("Astropy (Astropy Collaboration, 2013); a", "Astropy; a"),
        ("Data (McKinney, 2010) frames.", "Data frames."),
        ("Inversion (see e.g. Althoen and McLaughlin (1987)).", "Inversion."),
        ("Phrase Ellipsis (VPE)(Bos and Spenader, 2011):", "Phrase Ellipsis (VPE):"),
        # #455 (D-719): a reprint year, authors joined by a slash, a Roman page, an acronym
        # before a page
        ("Origin (Smith 1890/1990, p. 5). Next.", "Origin. Next."),
        ("Origin (Smith/Jones 2001). Next.", "Origin. Next."),
        ("Origin (Smith 2001, pp. iv–vi). Next.", "Origin. Next."),
        ("Origin (Smith 2001, p. xii). Next.", "Origin. Next."),
        ("Origin (WHO 2020, p. 3). Next.", "Origin. Next."),
        # #588: a season's or term's word still cites with a second author, "et al.", a lead
        # word, a locator, a comma, a letter after the year or another citation beside it
        ("It holds (Winter et al. 2021). Next.", "It holds. Next."),
        ("It holds (Summer and Lee 2019). Next.", "It holds. Next."),
        ("It holds (see Winter 2021). Next.", "It holds. Next."),
        ("It holds (cf. Winter 2021). Next.", "It holds. Next."),
        ("It holds (Winter 2021, p. 3). Next.", "It holds. Next."),
        ("It holds (Summer, 2019). Next.", "It holds. Next."),
        ("It holds (Summer 2019a). Next.", "It holds. Next."),
        ("It holds (Summer 2019; Lee 2020). Next.", "It holds. Next."),
        ("It holds (Lee 2020; Summer 2019). Next.", "It holds. Next."),
        ("It holds (Smith, 2019). Next.", "It holds. Next."),
        ("It holds (Smith 2019). Next.", "It holds. Next."),
        ("It holds (Smith and Lee, 2019). Next.", "It holds. Next."),
    ],
)
def test_a_bracket_of_citations_is_removed(text: str, spoken: str) -> None:
    assert read(text) == spoken


@pytest.mark.parametrize(
    ("text", "spoken"),
    [
        ("Grammars (RNNGs; Dyer et al., 2016; Kim et al., 2019) here.", "Grammars (RNNGs) here."),
        ("Sets (Smith, 2019; the PLUE set) here.", "Sets (the PLUE set) here."),
        ("Sets (A; Smith, 2019; B) here.", "Sets (A; B) here."),
        ("Models (e.g., BERT (Devlin et al., 2019)) here.", "Models (e.g., BERT) here."),
        # #2138: a part goes with its lead word, and the full stop of a numeric citation the
        # bracket then starts with goes with it (#1913)
        ("It holds (see Smith (2019); [12]. noise) here.", "It holds (noise) here."),
        ("It holds (Smith (2019); [12]. noise) here.", "It holds (noise) here."),
    ],
)
def test_in_a_bracket_with_other_text_only_the_citations_go(text: str, spoken: str) -> None:
    assert read(text) == spoken


@pytest.mark.parametrize(
    ("text", "spoken"),
    [
        ("As shown by Smith (2019), it holds.", "As shown by Smith, it holds."),
        ("Smith et al. (2020a) show it.", "Smith et al. show it."),
        ("Jelinek and Lafferty’s (1991) algorithm.", "Jelinek and Lafferty’s algorithm."),
        ("Baker's (1979) method.", "Baker's method."),
        ("By Bos and Spe-\nnader (2011).", "By Bos and Spe- nader."),
        ("Kocijan et al.\n(2022)[p. 8], “Solving", "Kocijan et al., “Solving"),
        ("Smith (2019, p. 4) says.", "Smith says."),
        ("Quoref (Dasigi et al. (2019); Zhang and Zhao\n(2022)) is.", "Quoref is."),
        (
            "Task (Khullar (2020), Zhang et al.\n(2019); Bos and Spe-\nnader (2011)). Next",
            "Task. Next",
        ),
    ],
)
def test_a_narrative_citation_keeps_its_names(text: str, spoken: str) -> None:
    assert read(text) == spoken


@pytest.mark.parametrize(
    ("text", "spoken"),
    [
        (
            "It is hard. (Dasigi et al., 2019)[p. 1] note that.",
            "It is hard. Dasigi et al. note that.",
        ),
        ("(Smith, 2019; Lee, 2020) show it.", "Smith and Lee show it."),
        ("(Smith, 2019; Lee, 2020; Chen, 2021) agree.", "Smith, Lee and Chen agree."),
        (
            "Approaches such as (Qin et al., 2022) could work.",
            "Approaches such as Qin et al. could work.",
        ),
        ("As argued in (Smith, 2019), it holds.", "As argued in Smith, it holds."),
    ],
)
def test_a_bracketed_citation_the_sentence_needs_keeps_its_names(text: str, spoken: str) -> None:
    assert read(text) == spoken


@pytest.mark.parametrize(
    "text",
    [
        "revised (Aug 2013) and (March 2020)",
        "a workshop (CoNLL 2017) and ({SOUPS} 2016)",
        "dated (1931 - 1958) and (QI-2008)",
        "stamped (Dated: April 5, 2024)",
        "the 2020 census (2020) and table 2 (2019)",
        "his edition (first english edition 1973)",
        "models (e.g., BERT) and (BERT 2019)",
        "values (n = 2019) and (p < 2020)",
        # #455: a slash between ordinary words or between acronyms, an acronym and a year
        "repeated (and/or 3 times) and (input/output 2001) and (TCP/IP 2001)",
        "in force (EU 2016) and (NATO 1949)",
        "a page (Smith 2001, p. Mill) is no Roman page",
        "This held (Smith 2001, p. Dix) too.",
        # a year range is no reprint (#481)
        "It ran (Fall 2019/2020) here.",
        # #588: a season or a term and a year date something
        "The data (Summer 2019) and (Fall 2018) show it.",
        "The data (Spring 2020), (Autumn 2019) and (Winter 2021) show it.",
        "The courses (Semester 2019), (Term 2019) and (Quarter 2019) show it.",
        "The survey (Spring and Summer 2019) and (Fall/Winter 2019) shows it.",
        "The survey (Spring to Summer 2019) shows it.",
    ],
)
def test_dates_events_and_other_brackets_are_not_citations(text: str) -> None:
    assert edits(text) == []


def test_a_quoted_page_reference_goes() -> None:
    assert read("He wrote “it is hard” [p. 8]. Then") == "He wrote “it is hard”. Then"
    assert edits("see the section [p. 8]") == []  # not after a quotation


def test_author_year_edits_name_the_citation_as_printed() -> None:
    (narrative,) = edits("Smith et al.\n(2020)[p. 3] show it.")
    assert narrative.span == Span(0, 12, 25)
    assert narrative.reason == (
        'year of the citation "Smith et al. (2020)[p. 3]" is not read; the names stay (TP-04)'
    )
    (removed,) = edits("Noise (Smith et al., 2019;\nJones & Lee, 2020).")
    assert (
        removed.reason == 'citation "(Smith et al., 2019; Jones & Lee, 2020)" is not read (TP-03)'
    )
    opening, closing = edits("(Dasigi et al., 2019) note it.")
    assert (opening.span, closing.span) == (Span(0, 0, 1), Span(0, 14, 21))
    assert (
        opening.reason
        == closing.reason
        == (
            'citation "(Dasigi et al., 2019)" is the subject of the sentence: only its names are '
            "read (TP-04)"
        )
    )
    (mixed,) = edits("Grammars (RNNGs; Dyer et al., 2016) here.")
    assert mixed.reason == (
        'citation "Dyer et al., 2016" is not read; the rest of the brackets stays (TP-03)'
    )


def test_et_al_stays_for_the_abbreviation_step() -> None:
    assert "et al." in read("Smith et al. (2019) show it.")


# ---- a numeric and an author-year citation in one run (#111) ---------------------------------


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        ("en", "See [12, 13] and (Smith, 2020).", "See references 12 and 13 and Smith."),
        (
            "en",
            "It uses self-attention [12] and (Smith, 2019) here.",
            "It uses self-attention here.",
        ),
        ("en", "It holds [1] and (Smith, 2019) here.", "It holds here."),
        ("en", "It holds (Smith, 2019) and [1] here.", "It holds here."),
        ("en", "It holds [1], (Smith, 2019) here.", "It holds here."),
        ("en", "It holds [1]; (Smith, 2019) here.", "It holds; Smith here."),  # #2151
        ("en", "It holds [1], (Smith, 2019) and [3] here.", "It holds here."),
        ("en", "It holds [1] and [2] and (Smith, 2019) here.", "It holds here."),
        ("en", "See [1], (Smith, 2019) and [3].", "See reference 1, Smith and reference 3."),
        ("en", "It lies between [1] and (Smith, 2019).", "It lies between reference 1 and Smith."),
        (
            "en",
            "It holds for both [1] and (Smith, 2019).",
            "It holds for both reference 1 and Smith.",
        ),
        (
            "en",
            "It was shown by (Smith, 2019) and [12].",
            "It was shown by Smith and reference 12.",
        ),
        ("en", "[12] and (Smith, 2019) show it.", "Reference 12 and Smith show it."),
        ("en", "(Smith, 2019) and [12] show it.", "Smith and reference 12 show it."),
        (
            "en",
            "See [12] and (Smith & Lee, 2019; Jones, 2020).",
            "See reference 12 and Smith & Lee and Jones.",
        ),
        ("en", "See [12] and (Smith et al., 2019).", "See reference 12 and Smith et al."),
        ("de", "Siehe [12] und (Müller, 2020).", "Siehe Quelle 12 und Müller."),
        ("de", "Es gilt [1] und (Müller, 2019) hier.", "Es gilt hier."),
        (
            "de",
            "Es liegt zwischen [1] und (Müller, 2019).",
            "Es liegt zwischen Quelle 1 und Müller.",
        ),
        (
            "de",
            "Es gilt für beide [1] und (Müller, 2019).",
            "Es gilt für beide Quelle 1 und Müller.",
        ),
        # no run: a word between them keeps each as today
        ("en", "It holds [1] as in (Smith, 2019) here.", "It holds as in Smith here."),
        # a bracket that is no citation stays, and the join word goes with the aside (#2141)
        ("en", "It holds [x] and (Smith, 2019) here.", "It holds [x] here."),
    ],
)
def test_a_numeric_and_an_author_year_citation_are_one_run(
    language: str, printed: str, said: str
) -> None:
    once = read_all(printed, language)
    assert once == said
    assert read_all(once, language) == once


def test_a_run_of_citations_is_one_edit_named_as_printed() -> None:
    (aside,) = edits("It holds [1] and (Smith, 2019) here.")
    assert aside.kind is EditKind.REMOVE
    assert aside.span == Span(0, 8, 30)
    assert aside.reason == 'run of citations "[1] and (Smith, 2019)" is not read (TP-03)'
    needed = edits("See [12, 13] and (Smith, 2020).")
    assert {edit.reason for edit in needed} == {
        'citations "[12, 13] and (Smith, 2020)" are part of the sentence: read as '
        '"references 12 and 13 and Smith" (TP-04)'
    }
    assert [edit.replacement for edit in needed] == ["references 12 and 13", "", ""]


def test_a_run_joined_by_or_is_one_edit_named_as_printed() -> None:
    (aside,) = edits("It holds (Smith, 2019) or (Lee, 2020) here.")
    assert aside.kind is EditKind.REMOVE
    assert aside.span == Span(0, 8, 37)
    assert aside.reason == 'run of citations "(Smith, 2019) or (Lee, 2020)" is not read (TP-03)'
    needed = edits("See (Smith, 2019) or (Lee, 2020).")
    assert {edit.reason for edit in needed} == {
        'citations "(Smith, 2019) or (Lee, 2020)" are part of the sentence: read as '
        '"Smith or Lee" (TP-04)'
    }


@pytest.mark.parametrize("join", ["and/or", "and / or"])
def test_a_run_joined_by_and_or_is_one_edit_named_as_printed(join: str) -> None:
    """ "and/or" joins a run as "or" does (#2139): one edit for the whole run."""
    (aside,) = edits(f"It holds (Smith, 2019) {join} (Lee, 2020) here.")
    assert aside.kind is EditKind.REMOVE
    assert (
        aside.reason == f'run of citations "(Smith, 2019) {join} (Lee, 2020)" is not read (TP-03)'
    )
    (pair,) = edits(f"It holds [1] {join} [3] here.")
    assert pair.kind is EditKind.REMOVE
    assert pair.reason == f'pair of numeric citations "[1] {join} [3]" is not read (TP-03)'
    needed = edits("See (Smith, 2019) and/or (Lee, 2020).")
    assert {edit.reason for edit in needed} == {
        'citations "(Smith, 2019) and/or (Lee, 2020)" are part of the sentence: read as '
        '"Smith and/or Lee" (TP-04)'
    }
    (numbers,) = edits("See [1] and/or [3].")
    assert numbers.replacement == "references 1 and/or 3"


def test_brackets_are_matched_as_a_tree() -> None:
    (outer,) = brackets("a (b [c] (d) e) f")
    assert (outer.open, outer.close) == (2, 14)
    assert [(c.open, c.close) for c in outer.children] == [(5, 7), (9, 11)]
    assert [(b.open, b.close) for b in brackets("x ( [1] ] y")] == [(4, 6)]
    assert brackets("a ) b ( c") == []


@pytest.mark.parametrize(
    "kind", [BlockKind.FURNITURE, BlockKind.TABLE, BlockKind.FORMULA, BlockKind.FIGURE]
)
def test_blocks_a_whole_block_edit_covers_are_skipped(kind: BlockKind) -> None:
    assert STEP.find(make_document([(kind, "noise (Smith, 2019) [3]")]), EN) == []


def test_every_other_kind_of_block_is_read_without_its_citations() -> None:
    for kind in (BlockKind.HEADING, BlockKind.CAPTION, BlockKind.LIST_ITEM, BlockKind.FOOTNOTE):
        assert read("Results [3] here.", kind) == "Results here."


def test_the_step_reads_english_and_german_and_its_switch_reads_citations_as_printed() -> None:
    assert (STEP.languages, STEP.category, STEP.stage) == (
        ("en", "de"),  # German since #101
        Category.CITATIONS,
        Stage.INLINE,
    )
    text = "Noise (Smith et al., 2019) matters [3]."
    document = make_document([(BlockKind.PARAGRAPH, text)])
    off = run_steps(document, EN, (STEP,), switched_off={Category.CITATIONS}, strict=True)
    assert render(off) == [text]


@pytest.mark.parametrize(
    ("text", "spoken"),
    [
        # a removal never leaves two marks side by side (#103)
        ("It holds. (Smith, 2019). Then more.", "It holds. Then more."),
        ("We use it, presented by Zimmeck et al. (2019). Then more.",
         "We use it, presented by Zimmeck et al. Then more."),
        ("Kocijan et al. (2022)[p. 8], “Solving", "Kocijan et al., “Solving"),
        ("Noise matters, [3]. Then more.", "Noise matters. Then more."),
        ("Noise matters, [1] [2].", "Noise matters."),
        # the abbreviations step reads "e.g." with its full stop ("for example"), so the
        # sentence keeps its own, as after "Kap." (#227): this step alone leaves "e.g..", the
        # whole chain reads "It works, for example." (#2167; "It works, e.g." lost the end)
        ("It works, e.g., (see also [48, 135]).", "It works, e.g.."),
        ("[12]. Noise [12]. [12], [12].", "Noise."),
        # S3: no capital after an abbreviation; a bracket after "Eq." is its number
        ("as shown before, cf. [4], and so", "as shown before, cf. reference 4, and so"),
        ("This e.g. [3] shows it.", "This e.g. reference 3 shows it."),
        ("Eq. [3] holds and Fig. [2] too.", "Eq. [3] holds and Fig. [2] too."),
        ("Algorithm [5] runs.", "Algorithm [5] runs."),
        # ... but only a capitalised label word: these are citations
        ("the EM algorithm [5] works.", "the EM algorithm works."),
        ("the Schrödinger equation [4] holds.", "the Schrödinger equation holds."),
        ("Bayes' theorem [3] holds.", "Bayes' theorem holds."),
        ("the first step [7] holds.", "the first step holds."),
        # "Reference" and "References" are read along, as "Ref." is
        ("As discussed in Reference [12], it holds.", "As discussed in reference 12, it holds."),
        ("References [3, 5] show it.", "References 3 and 5 show it."),
        ("the reference [52] list", "the reference list"),
        ("It works. [12] showed it.", "It works. Reference 12 showed it."),
    ],
)  # fmt: skip
def test_no_removal_leaves_doubled_marks_or_a_wrong_capital(text: str, spoken: str) -> None:
    assert read(text) == spoken


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # #271: the outer bracket is judged on what it reads once its inner citations go
        ("Noise matters ((Smith, 2019) Jones, 2020). Then", "Noise matters. Then"),
        ("Noise matters (see (Smith, 2019) Jones, 2020). Then", "Noise matters. Then"),
        ("Noise matters ((Smith, 2019)). Then", "Noise matters. Then"),
        ("Noise matters (((Smith, 2019) Jones, 2020) Brown, 2021). Then", "Noise matters. Then"),
        # as the subject its names stay, as for one citation
        ("((Smith, 2019) Jones, 2020) is cited.", "Jones is cited."),
        ("(((Smith, 2019) Jones, 2020) Brown, 2021) is cited.", "Brown is cited."),
        ("such as ((Smith, 2019) Jones and Lee, 2020) could", "such as Jones and Lee could"),
        # prose once the inner citation is read: the bracket stays (D-541)
        ("It holds ((Smith, 2019) see Table 2) here.", "It holds (Smith see Table 2) here."),
        # a lead word left alone once its citations go: the bracket goes whole, as a second
        # run would remove "(see also)" (D-577; read "It holds (see also)." before)
        ("It holds (see also (Smith, 2019); Jones, 2020).", "It holds."),
        # numeric citations inside are read in too
        ("It holds ((Smith, 2019) [3] Jones, 2020) here.", "It holds here."),
        ("It holds ([1] Jones, 2020) here.", "It holds here."),
        # an inner reading in words goes in as a second run sees it ... (S1)
        ("It holds (see (Smith, 2019; Lee, 2020), 2020) here.", "It holds here."),
        # ... unless it is longer than the printed bracket: then this one stays (S1)
        ("It holds ([3] found it) here.", "It holds (reference 3 found it) here."),
        # a page glued after the nest goes with it (S2)
        ("It holds ((Smith, 2019) Jones, 2020)[p. 5] here.", "It holds here."),
    ],
)  # fmt: skip
def test_a_nested_citation_reads_the_same_on_a_second_run(printed: str, said: str) -> None:
    once = read(printed)
    assert once == said
    assert read(once) == once


def read_all(text: str, language: str = "en") -> str:
    """The whole chain of built-in steps."""
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    return spoken_text(run_steps(document, StepContext(language), strict=True).script())


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        # a nest as the subject whose inner citation keeps its names
        ("en", "(see (Smith, 2019) 2020) found it.", "Smith found it."),
        ("en", "(see (Smith, 2019; Lee, 2020) 2021) found it.", "Smith and Lee found it."),
        ("en", "(cf. (Smith, 2020) 2020) is cited.", "Smith is cited."),
        # two inner citations side by side are both items: both names stay, as in the flat
        # form (#415, D-791; read "Smith is cited." before)
        ("en", "(cf. (Smith, 2020) (Lee, 2019) 2020) is cited.", "Smith and Lee is cited."),
        ("en", "(see (Smith, 2020) [1] 2020) is cited.", "Smith is cited."),
        ("en", "It holds ((cf. (Smith, 2020) [1] 2020) the) here.", "It holds (Smith the) here."),
        ("en", "(see (Smith, 2019) and Lee, 2020) found it.", "Smith and Lee found it."),
        ("en", "(Brown and (Smith, 2019) Jones, 2020) found it.", "Brown and Jones found it."),
        ("de", "(vgl. (Müller, 2019) 2020) zeigt das.", "Müller zeigt das."),
        ("de", "wie (vgl. (Müller, 2019) 2020) zeigt", "wie Müller zeigt"),
        ("de", "Es gilt ((vgl. (Weber, 2020) [1] 2020) das) hier.", "Es gilt (Weber das) hier."),
        # a page glued to an inner citation goes with it
        ("en", "It holds ((Smith, 2019)[p. 4] Jones, 2020) here.", "It holds here."),
        ("de", "Es gilt ((Müller, 2019)[S. 4] Schmidt, 2020) hier.", "Es gilt hier."),
    ],
)  # fmt: skip
def test_a_nest_that_keeps_inner_names_reads_the_same_on_a_second_run(
    language: str, printed: str, said: str
) -> None:
    once = read_all(printed, language)
    assert once == said
    assert read_all(once, language) == once


@pytest.mark.parametrize(
    ("language", "glued"),
    [
        # the sentence needs the author-year citation: after "in", after a citing verb (#1426)
        ("en", "It is in (Smith, 2019)[12]."),
        ("en", "It is in (Smith, 2019)[12] and more."),
        ("en", "This extends (Smith, 2019)[12]."),
        ("en", "As shown in (Smith, 2019)[12, 13], it holds."),
        ("en", "It is in (Smith et al., 2019; Lee, 2020)[12]."),
        ("en", "(Smith, 2019)[12] showed that it holds."),
        ("de", "Das steht in (Müller, 2019)[12]."),
        ("de", "Das steht in (Müller, 2019)[12, 13], es gilt."),
        # a narrative citation and an aside
        ("en", "It is in Smith (2019)[12]."),
        ("en", "Noise grows (Smith, 2019)[12]."),
        ("en", "Noise grows (Smith, 2019)[12, 13] here."),
        ("de", "Das Rauschen wächst (Müller, 2019)[12]."),
    ],
)
def test_a_numeric_bracket_glued_after_an_author_year_citation_reads_as_with_a_space(
    language: str, glued: str
) -> None:
    # #1969: read "It is in Smith[12]." while its spaced twin dropped or read the bracket
    spaced = glued.replace(")[", ") [", 1)
    once = read_all(glued, language)
    assert once == read_all(spaced, language)
    assert "[" not in once
    assert read_all(once, language) == once


_LEAVES = st.sampled_from(
    ["(Smith, 2019)", "(Smith, 2019; Lee, 2020)", "[3]", "(Smith, 2019)[p. 4]", "(2019)",
     "[MH17]", "(Smith, 2019; 2021)"]
)  # fmt: skip
_NESTS = st.recursive(
    _LEAVES,
    lambda inner: st.builds(
        "({}{}{})".format,
        st.sampled_from(["", "see ", "cf. ", "vgl. ", "Brown and ", "e.g., "]),
        inner,
        st.sampled_from(
            ["", " Jones, 2020", " 2020", ", Lee, 2020", "; Lee, 2021", " the", " (2019)"]
        ),
    ),
    max_leaves=4,
)


@given(
    st.sampled_from(["It holds ", "", "such as ", "wie ", "As shown by Smith "]),
    _NESTS,
    st.sampled_from([" found it.", " is cited.", " here.", ")", " zeigt das."]),
    st.sampled_from(["en", "de"]),
)
# found with --hypothesis-seed=5 on the #621 head efae3c7
@example("", "(see (Smith, 2019; Lee, 2020), Lee, 2020)", " found it.", "en")
def test_a_nest_reads_balanced_and_the_same_on_a_second_run(
    before: str, nest: str, after: str, language: str
) -> None:
    """#279: a nest's edits crossed its inner bracket's, and settling
    them left a stray ")"."""
    text = before + nest + after
    once = read_all(text, language)
    assert once.count("(") - once.count(")") == text.count("(") - text.count(")"), (text, once)
    assert read_all(once, language) == once, (text, once)


def test_a_nest_of_one_citation_as_the_subject_keeps_its_names() -> None:
    """Read "() is cited." before D-577 (#279), then "is cited." (D-605); a
    bracket around one citation as the subject names it, as the flat form does (#415,
    D-791)."""
    once = read_all("((Smith, 2019)) is cited.")
    assert once == "Smith is cited."
    assert read_all(once) == once


_SIBLINGS = st.sampled_from(
    [
        "(Smith, 2019)",
        "(Müller, 2019)",
        "[12]",
        "[3, 4]",
        "[MH17]",  # alphanumeric keys (#254, D-646)
        "[Ho16, Ma16]",
        "[PM10]",
        "(2019)",
        "(2019a)",
        "(527794)",
        "(see (527794))",
        "(Smith, 2019, https://example.org)",
        "(527794, https://example.org)",
        "(results)",
        "(12,345)",
        "[1], [2] and [3]",  # B9 (#414, #415)
        "((Smith, 2019) (Lee, 2018))",
    ]
)


@given(
    st.sampled_from(["", "Text ", "As said by Lee ", "It holds ", "Wie Müller ", "the data "]),
    st.lists(_SIBLINGS, min_size=1, max_size=4),
    st.sampled_from(["", " "]),
    st.sampled_from([" it holds.", " more.", ", it grew.", ". Then more.", ""]),
    st.sampled_from(["en", "de"]),
)
def test_sibling_brackets_read_the_same_on_a_second_run(
    before: str, siblings: list[str], gap: str, after: str, language: str
) -> None:
    """#308 (D-577): a bracket next to one that goes is judged as a second run sees it, with
    or without a name before them and with or without a space between them."""
    text = before + gap.join(siblings) + after
    once = read_all(text, language)
    assert read_all(once, language) == once, (text, once)


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # #285, D-547: an identifier alone in brackets is not read
        ("the IGERT program (0801700) and", "the IGERT program and"),
        ("the Simons Society of Fellows (527794). Many", "the Simons Society of Fellows. Many"),
        ("the NSF (grant no. DMS-1912345) and", "the NSF and"),
        ("the NIH (0801700, 527794) and", "the NIH and"),
        ("the NIH (0801700 and 527794) and", "the NIH and"),
        ("(Award 1912345) Then", "Then"),
        ("sample (12345) here", "sample here"),  # an ungrouped count goes too (D-547)
        # years, small numbers, grouped or labelled quantities, short-number names stay
        ("The year (2019) was", "The year (2019) was"),
        ("cases (12,345) and (12 345) here", "cases (12,345) and (12 345) here"),
        ("cases (n = 12345) here", "cases (n = 12345) here"),
        ("the (OPP-115) and (COVID-19) data", "the (OPP-115) and (COVID-19) data"),
        ("the (GPT-3) data", "the (GPT-3) data"),
        ("the (ISO 9001) and (ResNet-50) data", "the (ISO 9001) and (ResNet-50) data"),
        ("see (3) and (12)", "see (3) and (12)"),
        ("it (see grant 527794 for details) is", "it (see grant 527794 for details) is"),
        ("it (12345 participants) is", "it (12345 participants) is"),
        ("it (5 %) is", "it (5 %) is"),
    ],
)  # fmt: skip
def test_an_identifier_in_brackets_is_not_read(printed: str, said: str) -> None:
    once = read(printed)
    assert once == said
    assert read(once) == once


def test_an_identifier_says_why_it_is_not_read() -> None:
    (edit,) = edits("the program (0801700) and")
    assert edit.kind is EditKind.REMOVE
    assert edit.reason.startswith('identifier "(0801700)"')


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        # #285: the other brackets are judged as a second run sees them
        ("en", "As shown by Smith (527794) (2019), it grew.", "As shown by Smith, it grew."),
        ("de", "Text (527794) (2019) mehr.", "Text mehr."),
        ("de", "Wie Müller (527794) (2019) zeigt, wuchs es.", "Wie Müller zeigt, wuchs es."),
        ("en", "Text (Smith, 2019; 527794) more.", "Text more."),
        ("en", "Text (527794; Smith, 2019) more.", "Text more."),
        ("de", "Text (Müller, 2019; 527794) mehr.", "Text mehr."),
        ("en", "(Smith, 2019; 527794) found it.", "Smith found it."),
        ("en", "It grew (527794; (Smith, 2019) Jones, 2020) fast.", "It grew fast."),
        # a bracket left with only lead words goes whole
        ("en", "Text (see (527794)) more.", "Text more."),
        ("en", "Text (cf. (527794)) more.", "Text more."),
        ("en", "Text (e.g., (527794)) more.", "Text more."),
        ("de", "Text (siehe (527794)) mehr.", "Text mehr."),
        ("de", "Text (vgl. (527794)) mehr.", "Text mehr."),
        ("en", "Text (see) more.", "Text (see) more."),  # no identifier went: as before
        ("en", "Text ( (527794)) more.", "Text more."),
        # a bracket of identifiers once its inner citation goes
        ("en", "Text (527794 (Smith, 2019)) more.", "Text more."),
        ("en", "Text (grant 527794 (Smith, 2019)) more.", "Text more."),
        ("en", "( 527794 (Smith, 2019) )", ""),
        ("en", "Text (527794 [3]) more.", "Text more."),
        ("de", "Text (527794 (Müller, 2019)) mehr.", "Text mehr."),
        ("de", "Text (FKZ 01IS18026A (Müller, 2019)) mehr.", "Text mehr."),
        ("de", "( 527794 (Müller, 2019) )", ""),
        ("de", "Text (Projekt 12.345 (Müller, 2019)) mehr.", "Text (Projekt 12 345) mehr."),
        ("en", "Text (527794 (2019)) more.", "Text (527794 (2019)) more."),  # inner stays
        # a separator at the bracket's edge goes with the identifier, and "(2019)" after the
        # name "Text" goes then too (#305, D-577; read "Text (; 2019) more." before)
        ("en", "Text ((527794); 2019) more.", "Text more."),
        ("en", "The data ((527794); 2019) more.", "The data (2019) more."),
        ("en", "Text (see (527794) and Lee, 2019) more.", "Text more."),
        ("en", "Text (527794, (Smith, 2019)) more.", "Text more."),
        ("en", "The data (results; (527794)) more.", "The data (results) more."),
        ("en", "The data ((527794); results) more.", "The data (results) more."),
        ("en", "Text (see (see (see (527794)))) more.", "Text more."),
        ("de", "Text (siehe (527794) und Müller, 2019) mehr.", "Text mehr."),
    ],
)  # fmt: skip
def test_a_removed_identifier_leaves_the_other_brackets_as_a_second_run_reads_them(
    language: str, printed: str, said: str
) -> None:
    once = read_all(printed, language)
    assert once == said
    assert read_all(once, language) == once


def test_a_bracket_of_lead_words_says_why_it_goes() -> None:
    """The reason names the bracket as printed (D-175); it named "(see)" while a second look
    decided it (before D-577)."""
    reasons = [edit.reason for edit in edits("Text (see (527794)) more.")]
    assert reasons == ['bracket of lead words "(see (527794))" is not read (TP-03)']


_IDENTIFIERS = st.one_of(
    st.sampled_from(
        [
            "(527794)",
            "(grant no. DMS-1912345)",
            "(0801700, 527794)",
            "(FKZ 01IS18026A)",
            "(Projekt 12.345)",
            "(12.345-mal)",
        ]
    ),
    # citations inside identifier text, "(grant 527794 (Smith, 2019))"
    st.builds(
        "({}{}{}{})".format,
        st.sampled_from(["", " ", "grant no. ", "FKZ "]),
        st.sampled_from(["527794", "DMS-1912345", "Projekt 12.345"]),
        st.sampled_from([" (Smith, 2019)", " [3]", " (Müller, 2019)", ", (Smith, 2019)"]),
        st.sampled_from(["", " "]),
    ),
)


@st.composite
def _with_identifiers(draw: st.DrawFn) -> tuple[str, str]:
    """A text of citations, nested and side by side, and the same text with identifier
    brackets put in next to its brackets and inside them."""
    base = (
        draw(st.sampled_from(["As shown by Smith ", "It holds ", "", "such as ", "wie Müller "]))
        + " ".join(draw(st.lists(_NESTS, min_size=1, max_size=2)))
        + draw(st.sampled_from([" found it.", ", it grew.", " here.", ")", ". Then"]))
    )
    places = [
        at
        for at in range(len(base) + 1)
        if at == 0 or base[at - 1] in " (" or (at < len(base) and base[at] == ")")
    ]
    text = base
    chosen = draw(st.lists(st.sampled_from(places), min_size=1, max_size=2, unique=True))
    for at in sorted(chosen, reverse=True):
        found = draw(_IDENTIFIERS)
        put = f" {found}" if at < len(text) and text[at] == ")" else f"{found} "
        text = text[:at] + put + text[at:]
    return base, text


@given(_with_identifiers(), st.sampled_from(["en", "de"]))
def test_identifier_brackets_add_no_second_run_change(case: tuple[str, str], language: str) -> None:
    """#285: removing an identifier changed how the brackets
    next to it or around it were read on a second run. A text that reads the same on a
    second run without identifiers does so with them."""
    base, text = case
    plain = read_all(base, language)
    assume(read_all(plain, language) == plain)  # nests that break without one are #306's
    once = read_all(text, language)
    assert read_all(once, language) == once, (text, once)


@pytest.mark.timeout(10)
@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        ("en", "(Sh 2019)http://x (27794)", ""),
        ("de", "(Sh 2019)http://x (27794)", ""),
        ("de", "(vgl. Ml 2019)http://g (18026)", ""),
        ("en", "It holds (Sh 2019)http://x (27794) here.", "It holds here."),
        ("de", "Es gilt (vgl. Ml 2019)http://g (18026) hier.", "Es gilt hier."),
    ],
)  # fmt: skip
def test_a_citation_glued_to_a_link_before_an_identifier_returns(
    language: str, printed: str, said: str
) -> None:
    """Without the identifier the link's span came out empty, its end at its own start, and
    the walk past the removed links never ended (#1509). The citation, the link and the
    identifier go, as with "(Müller, 2019)https://x.org (527794)", on both runs."""
    once = read_all(printed, language)
    assert once == said
    assert read_all(once, language) == once


def test_a_deep_nest_of_brackets_does_not_crash() -> None:  # M3
    text = "(" * 5000 + "Smith, 2019" + ")" * 5000
    document = make_document([(BlockKind.PARAGRAPH, text)])
    check_text_step(STEP, [document], allow_ask=False)


@pytest.mark.parametrize(
    ("unit", "count"),
    [
        ("[1] ", 25_000),
        ("Smith (2019) shows it [3]. ", 4000),
        ("Text ((Smith, 2019) Jones, 2020) here. ", 6000),  # #271: each nest judged on its own
        ("As in [MH17], [GKL+19; Knu84] and [PM10] it is. ", 2000),  # #254
        # #285: the second look at a text without its identifiers
        ("Smith (527794) (2019) and (see (527794)) here. ", 2000),
        # B9 (#414, #415): lists of brackets, one long list, "or" lists, subject nests
        ("It holds [1], [2] and [3] here. ", 4000),
        ("[1], ", 20_000),
        ("It holds [1], [2] or [3] here. ", 4000),
        ("[1]; ", 10_000),  # half of the 100,000 characters: the most work per character (#3022)
        ("[1]; (Lee, 2020); ", 4000),
        ("((Smith, 2019) (Lee, 2018)) is cited. ", 3000),
        ("(see (Smith, 2019); and (Lee, 2018)) is cited. ", 2500),
    ],
    ids=[
        "numeric",
        "author-year",
        "nests",
        "keys",
        "identifiers",
        "lists",
        "one-list",
        "or-lists",
        "semicolon-lists",
        "semicolon-runs",
        "nests-side-by-side",
        "nests-after-lead",
    ],
)
def test_a_long_block_takes_linear_time(unit: str, count: int) -> None:  # S2: 100,000 characters
    # 8 times the text against a base run (#276); it took 17 s for 80,000 characters before
    assert_linear(edits, lambda n: unit * n, count)


def test_a_very_long_bracket_is_not_parsed() -> None:
    text = "x (" + "Smith, 2019; " * 400 + "Lee, 2020) y"
    assert edits(text) == []


@pytest.mark.parametrize(
    ("text", "spoken"),
    [  # #110, D-448: after an article the word before a year bracket names a thing
        ("the Olympics (2016) were held", "the Olympics (2016) were held"),
        ("A Workshop (2019) was held.", "A Workshop (2019) was held."),
        ("an Olympiad (2014) took place", "an Olympiad (2014) took place"),
        # ... unless "et al." or a second author shows a citation
        ("the Smith et al. (2019) study", "the Smith et al. study"),
        ("the Smith and Jones (2019) model", "the Smith and Jones model"),
        # no article: a narrative citation, as before
        ("As Smith (2019) shows, it holds.", "As Smith shows, it holds."),
    ],
)
def test_a_year_bracket_after_an_article_and_a_word_is_read(text: str, spoken: str) -> None:
    assert read(text) == spoken


@pytest.mark.parametrize(
    ("text", "spoken"),
    [  # #145, D-447: lead words and a narrative citation in a bracket go whole
        ("( see Smith (2019))", ""),
        ("It holds. (see Smith (2019))", "It holds."),
        ("It holds [12]. (See Smith (2019).)", "It holds."),
        ("It holds. (e.g., Smith et al. (2019).) Then", "It holds. Then"),
        # a full stop inside a bracket inside a sentence ends that sentence: left alone
        ("It holds (see Smith et al., 2019.)", "It holds (see Smith et al., 2019.)"),
        ("It holds (Smith, 2019.) Then", "It holds (Smith, 2019.) Then"),
        # "n.d." ends in a full stop that is no sentence end
        ("Cubic (Smith, n.d.).", "Cubic."),
    ],
)
def test_a_bracket_of_lead_words_and_a_narrative_citation_goes_whole(
    text: str, spoken: str
) -> None:
    assert read(text) == spoken


@pytest.mark.parametrize(
    ("text", "spoken"),
    [  # #2074: capitalised words before a narrative citation in a bracket are its name run
        ("It holds (García Márquez (2019)).", "It holds."),
        # ... and a lower-case word is not
        ("It holds (following Smith (2019)).", "It holds (following Smith)."),
    ],
)
def test_capitalised_words_before_a_narrative_citation_in_a_bracket_go_with_it(
    text: str, spoken: str
) -> None:
    assert read(text) == spoken
    assert read(spoken) == spoken  # a second run reads it alike (D-577)


@pytest.mark.parametrize(
    "text",
    [  # #151, D-450: every form the statistics step reads as a confidence interval
        "the CI: [1, 3].",
        "the CI = [1, 3].",
        "two CIs [1, 3] and [2, 4].",
        "the CIs [1, 3], [2, 4] and [5, 6] hold.",
        "the CIs [1, 3], and [2, 4] hold.",
        "95% CI [1, 3] or [2, 4] here.",
    ],
)
def test_confidence_intervals_in_every_form_are_not_citations(text: str) -> None:
    assert edits(text) == []


def test_a_bracket_joined_on_after_a_citation_is_still_a_citation() -> None:
    # an aside pair goes whole since #624 (read "noise references 12 and 13 here." since #257,
    # D-668, and "noise and reference 13 here." before that); needed, both are read
    assert read("noise [12] and [13] here.") == "noise here."
    assert read("noise in [12] and [13] here.") == "noise in references 12 and 13 here."


# ---- properties ------------------------------------------------------------------------------

WORDS = st.sampled_from(
    ["noise", "matters", "as", "shown", "by", "in", "see", "also", "the", "effect", "holds",
     "Smith", "and", "so", "on", "x", "=", "∈", "CI", "(", ")", "e.g.,"]
)  # fmt: skip
CITATIONS = st.sampled_from(
    [
        "[12]",
        "[2–6, 16, 17]",
        "[5-12; 14]",
        "Refs. [53, 58]",
        "(see also [48, 135])",
        "(Smith et al., 2019; Jones & Lee, 2020)",
        "(Wickham, 2016)",
        "(Eisenstein, 2019, Chapter 10)",
        "(RNNGs; Dyer et al., 2016)",
        "Smith (2019)",
        "Kocijan et al.\n(2022)[p. 8]",
        "(Dasigi et al. (2019); Zhang and Zhao\n(2022))",
        "(e.g., BERT (Devlin et al., 2019))",
        "[0, 1]",
        "(Aug 2013)",
    ]
)
ENDS = st.sampled_from([".", ",", "", ";", ". Then", ")"])
SPACE = st.sampled_from([" ", "\n"])
LEFT_ALONE = ("[0, 1]", "(Aug 2013)")


@st.composite
def sentences(draw: st.DrawFn) -> tuple[str, list[str]]:
    parts, placed = [], []
    for _ in range(draw(st.integers(1, 4))):
        parts += draw(st.lists(WORDS, max_size=4))
        if draw(st.integers(0, 3)) != 1:  # 0, the simplest draw, places one
            citation = draw(CITATIONS)
            placed.append(citation)
            parts.append(citation + draw(ENDS))
    text = ""
    for part in parts:
        text += (draw(SPACE) if text else "") + part
    return text, placed


YEAR_OR_NUMBER = re.compile(r"\((?:[^()]*\b(?:2019|2016|2022|2020)\b[^()]*)\)|\[\d[\d,;–\s-]*\]")
# a bracket after a maths sign or "CI" is an interval, and so is one joined on by ",", ";" (#1429),
# "and" or "or" to a bracket after a maths sign (#1812); after "CI" a joined bracket is read or
# goes (#151), so one left there is still flagged
INTERVAL_BEFORE = re.compile(
    r"(?:[=∈]\s*(?:\[\d[\d,;–\s-]*\]\s*(?:,\s*(?:(?:and|or)\s+)?|;\s*|(?:and|or)\s+))*|CI\s*)\Z"
)


def without_joins_of_removed_citations(text: str, placed: list[str], found: list[Edit]) -> str:
    """`text` with each join word blanked that stands only between two citations that both
    go: it goes with them, as a removed citation's edge words do (#305); an "and" read alone
    is noise (#1480). A join word beside a spoken word or a read citation stays, but of two
    join words around a removed citation only the second is read: "noise and (see also [48,
    135]) and [12]." reads "noise and reference 12." (#628, #1285)."""
    gone = {i for e in found if e.kind is EditKind.REMOVE for i in range(e.span.start, e.span.end)}
    spans, position = [], 0
    for citation in placed:  # in order; no run of words prints a citation
        start = text.index(citation, position)
        position = start + len(citation)
        spans.append((start, position, gone.issuperset(range(start, position))))
    words = citations.WORDS["en"].join_words
    join = re.compile(rf"[\s,;.]*(?<!\w)({words})(?!\w)[\s,;.]*")
    for (_, end, first_goes), (start, _, second_goes) in pairwise(spans):
        if first_goes and second_goes and (match := join.fullmatch(text, end, start)):
            text = text[: match.start(1)] + " " * len(match[1]) + text[match.end(1) :]
    join_before = re.compile(rf"(?<!\w)({words})(?!\w)[\s,;]*\Z")
    join_after = re.compile(rf"[\s,;]*(?<!\w)(?:{words})(?!\w)")
    # Commas between consecutive removals do not break a pair of joins (#2833).
    runs: list[tuple[int, int, bool]] = []
    for start, end, goes in spans:
        if goes and runs and runs[-1][2] and not text[runs[-1][1] : start].strip(" ,;\t\n"):
            start, _, _ = runs.pop()
        runs.append((start, end, goes))
    opens, closes = re.compile(r"\(\s*\Z"), re.compile(r"\s*\)")
    for start, end, goes in runs:
        # a bracket that goes whole with its citation is no edge: "Then and ( [12]) and [12]."
        opened, closed = opens.search(text, 0, start), closes.match(text, end)
        if opened and closed and {opened.start(), closed.end() - 1} <= gone:
            start, end = opened.start(), closed.end()
        if goes and join_after.match(text, end) and (match := join_before.search(text, 0, start)):
            text = text[: match.start(1)] + " " * len(match[1]) + text[match.end(1) :]
    # a join word between a bracket whose edges stay and an author-year bracket that goes
    # whole joins the aside to it, so it goes with the aside: "(RNN) and (Lee, 2020)" reads
    # "(RNN)" (#2016, #2141)
    word = r"(?:\s*,)?\s+(and|or)\s+|(?:\s*,)?\s*(&)\s*"
    kept_before = re.compile(rf"([)\]])(?:{word})\Z")
    kept_after = re.compile(rf"(?:{word})([(\[])")
    for start, end, goes in spans:
        if not goes:
            continue
        before = kept_before.search(text, 0, start)
        after = kept_after.match(text, end)
        # a numeric bracket is joined so only to a bracket that holds a citation of its own:
        # "[12] and (RNNGs; Dyer et al., 2016)", not "[12] and (RNN)" (#2141, #2864)
        if not re.fullmatch(r"\([^()\[\]]*\)", text[start:end]):
            before = before if before and _holds_a_citation(text, before.start(1), gone) else None
            after = after if after and _holds_a_citation(text, after.start(3), gone) else None
        if before and before.start(1) not in gone and _opened(text, before.start(1), gone):
            group = 2 if before[2] else 3
            text = (
                text[: before.start(group)] + " " * len(before[group]) + text[before.end(group) :]
            )
        elif after and after.start(3) not in gone and _closed(text, after.start(3), gone):
            group = 1 if after[1] else 2
            text = text[: after.start(group)] + " " * len(after[group]) + text[after.end(group) :]
    return text


LEAD_OF_PART = re.compile(r"[(;]\s*((?:(?:see|also|e\.g\.,)\s+)+)\Z")


def without_leads_of_removed_parts(
    text: str, outside: str, placed: list[str], found: list[Edit]
) -> str:
    """`outside` with the lead words blanked that open a citation part which goes from a round
    bracket that stays: a part goes with its lead words, so "(see Smith (2019); noise)" reads
    "(noise)", as "(see Smith, 2019; noise)" does; keeping "see" would read "(see; noise)", a
    pointer to nothing (#2138). A lead word inside a part, before a citation that is read, or
    outside a bracket is still a word."""
    gone = {i for e in found if e.kind is EditKind.REMOVE for i in range(e.span.start, e.span.end)}
    position = 0
    for citation in placed:  # in order, as `without_joins_of_removed_citations` finds them
        start = text.index(citation, position)
        position = start + len(citation)
        lead = LEAD_OF_PART.search(outside, 0, start)
        if not lead or not gone.issuperset(range(lead.start(1), position)):
            continue
        opening = _opening(text, lead.start())
        if opening is not None and opening not in gone:
            outside = outside[: lead.start(1)] + " " * len(lead[1]) + outside[lead.end(1) :]
    return outside


def _opening(text: str, at: int) -> int | None:
    """Where the round bracket opens that holds `at`, an opening bracket holding itself."""
    depth = 0
    for back in range(at, -1, -1):
        depth += {")": 1, "]": 1, "(": -1, "[": -1}.get(text[back], 0)
        if depth < 0:
            return back if text[back] == "(" else None
    return None


def _holds_a_citation(text: str, edge: int, gone: set[int]) -> bool:
    """True if the round bracket that opens or closes at `edge` keeps text and loses some."""
    bracket = next(
        (m for m in re.finditer(r"\([^()]*\)", text) if edge in (m.start(), m.end() - 1)), None
    )
    return bracket is not None and not gone.isdisjoint(range(bracket.start(), bracket.end()))


def _opened(text: str, close: int, gone: set[int]) -> bool:
    """True if the bracket that closes at `close` opens where nothing removes it."""
    depth = 0
    for at in range(close, -1, -1):
        depth += {")": 1, "]": 1, "(": -1, "[": -1}.get(text[at], 0)
        if depth == 0:
            return at not in gone
    return False


def _closed(text: str, opening: int, gone: set[int]) -> bool:
    """True if the bracket that opens at `opening` closes where nothing removes it."""
    depth = 0
    for at in range(opening, len(text)):
        depth += {"(": 1, "[": 1, ")": -1, "]": -1}.get(text[at], 0)
        if depth == 0:
            return at not in gone
    return False


def first_word_lost(text: str, placed: list[str], spoken: str, found: list[Edit]) -> str | None:
    """The first word outside the citations that `spoken` does not read, in order."""
    outside = without_joins_of_removed_citations(text, placed, found)
    outside = without_leads_of_removed_parts(text, outside, placed, found)
    # a bracket of lead words and citations goes whole: "( see [12])", "( [12], see [3])"
    # (D-172), and so does one of lead words and a narrative citation: "( e.g., Smith
    # (2019))" (D-447, #145), with the capitalised words before it, which the step reads as
    # the citation's name run, and its full stop: the filler "Smith" in "( Smith Smith
    # (2019). )" is such a word, as "Márquez" in "(García Márquez (2019))" (#2074)
    lead = r"(?:[\s,;]|see|also|e\.g\.,)*"
    # Keep the removed bracket's position for the hanging separator check below.
    outside = re.sub(rf"\({lead}(?:\[\d[\d,;–\s-]*\]{lead})+\)", "\0", outside)
    names = r"(?:[A-Z][^\W\d_A-Z]+\s+)*"
    outside = re.sub(rf"\((?:\s|see|also|e\.g\.,)*{names}Smith\s\(2019\)\.?\s*\)", " ", outside)
    for citation in placed:
        outside = outside.replace(citation, "\0")
    # ... with a separator it leaves hanging at a bracket's edge: "( noise and (see also [48,
    # 135]))" reads "( noise)" (#305, D-577)
    outside = re.sub(r"(?:\s*(?:\band\b|&|(?<!e\.g\.)[,;]))?\s*\0\s*(?=\))", " ", outside)
    outside = re.sub(r"(?<=\()\s*\0\s*(?:(?:\band\b|&|[,;])\s*)?", " ", outside)
    outside = outside.replace("\0", " ")
    # ... and a bracket left with only lead words or separators once its inner citations go:
    # "( see (see also [48, 135]))", "( and (see also [48, 135]))", and the full stop a
    # numeric citation printed before its lead words: "( [12]. see (see also [48, 135]))"
    # (D-577, #305, #259)
    left = r"(?:[\s,;&.]|see|also|e\.g\.,|and)*"
    while (bare := re.sub(rf"\({left}\)", " ", outside)) != outside:
        outside = bare
    outside = YEAR_OR_NUMBER.sub(" ", outside)
    words = [w.strip(".,;()") for w in outside.split()]
    said = [w.strip(".,;()") for w in spoken.split()]
    position = 0
    for word in (w for w in words if w):
        while position < len(said) and said[position] != word:
            position += 1
        if position == len(said):
            return word
        position += 1
    return None


@given(sentences())
@example(("[12]. [12]. [12], and [12].", ["[12]"] * 4))  # #1480: the "and" goes with them
@example(("See [12], and [12].", ["[12]"] * 2))  # read: the "and" stays
# #2864: the "and" goes with an aside before a bracket that keeps its short form
@example(
    ("[12]. [12], and (RNNGs; Dyer et al., 2016).", ["[12]", "[12]", "(RNNGs; Dyer et al., 2016)"])
)
# #1812: a bracket joined on to an interval is one too, by ",", "and" or "or"
@example(("[12]. = [12], [12].", ["[12]"] * 3))
@example(("x = [12] and [2–6, 16, 17].", ["[12]", "[2–6, 16, 17]"]))
@example(("x ∈ [12], or [5-12; 14].", ["[12]", "[5-12; 14]"]))
@example(("[12]. = [12]; [12].", ["[12]"] * 3))  # #1429: ";" joins such a run too
# #1913: the full stop after a removed citation at a bracket's start goes with it
@example(
    (
        "[12]. ( Smith (2019); [12]. (RNNGs; Dyer et al., 2016))",
        ["[12]", "Smith (2019)", "[12]", "(RNNGs; Dyer et al., 2016)"],
    )
)
# #1285, #628: the two "and"s around a removed aside are one join word
@example(("[12]. [12]. Then and ( [12]) and [12].", ["[12]"] * 4))  # #3052
@example(("noise and (see also [48, 135]) and [12].", ["(see also [48, 135])", "[12]"]))
# #2074: the filler "Smith" joins the citation's name run, and the bracket goes whole
@example(("[12]. ( Smith Smith (2019). ) [12].", ["[12]", "Smith (2019)", "[12]"]))
# #2141: the "and" between a bracket that stays and an aside goes with the aside
@example(
    (
        "( ) and (Smith et al., 2019; Jones & Lee, 2020).",
        ["(Smith et al., 2019; Jones & Lee, 2020)"],
    )
)
@example(
    (
        "(Wickham, 2016) and (RNNGs; Dyer et al., 2016).",
        ["(Wickham, 2016)", "(RNNGs; Dyer et al., 2016)"],
    )
)
# #2138: a lead word goes with the citation part it leads in a bracket that keeps text
@example(
    (
        "[12]. ( see Smith (2019); [12]. noise [12])",
        ["[12]", "Smith (2019)", "[12]", "[12]"],
    )
)
# #2228, #2699: a removed inner bracket can leave "and" at the outer bracket's edge.
@example(
    (
        "[12]. [12]. ( [12]. noise and (see also [48, 135]))",
        ["[12]", "[12]", "[12]", "(see also [48, 135])"],
    )
)
# #2358: the sentence's full stop after "e.g." stays for the abbreviations step, which reads
# "e.g." with its own (#2167), and goes with that step's category off
@example(("[12]. [12]. e.g., (see also [48, 135]).", ["[12]", "[12]", "(see also [48, 135])"]))
@example(
    (
        "[12]. noise and (Smith et al., 2019; Jones & Lee, 2020), [12] and noise [12].",
        ["[12]", "(Smith et al., 2019; Jones & Lee, 2020)", "[12]", "[12]"],
    )
)
@example(  # #2900
    (
        "Kocijan et al. (2022)[p. 8], and (Smith et al., 2019; Jones & Lee, 2020).",
        ["Kocijan et al. (2022)[p. 8]", "(Smith et al., 2019; Jones & Lee, 2020)"],
    )
)
def test_no_citation_is_left_and_no_word_is_lost(case: tuple[str, list[str]]) -> None:
    text, placed = case
    document = make_document([(BlockKind.PARAGRAPH, text)])
    check_text_step(STEP, [document], allow_ask=False)
    spoken = " ".join(render(run_steps(document, EN, (STEP,), strict=True)))
    for left in YEAR_OR_NUMBER.finditer(spoken):  # only maths, intervals and dates stay
        before = spoken[: left.start()]
        # ... and a year after an article and a word: "the Smith (2019)" (D-448, #110)
        assert (
            left.group() in LEFT_ALONE
            or INTERVAL_BEFORE.search(before)
            or re.search(r"(?<!\S)the\s+Smith\s*\Z", before)
        ), (text, spoken)
    # every word outside the citations is still read, in order
    assert first_word_lost(text, placed, spoken, edits(text)) is None, (text, spoken)
    assert " ." not in spoken
    assert " ," not in spoken
    # the abbreviations step reads "e.g." with its full stop ("for example"), so the sentence
    # keeps its own after it (#227, #2167): the one pair doubled only until that step reads it
    heard = re.sub(r"(?<![\w.])e\.g\.(?=\.)", "e.g", spoken)
    for doubled in ("..", ",.", ";."):  # ".," stays after "et al." ("et al., “Solving")
        assert heard.count(doubled) <= text.count(doubled), (doubled, text, spoken)
    # ... and with that step's category off "e.g." is heard as printed: its full stop ends
    # the sentence, and no mark is doubled (#2358)
    off = {Category.ABBREVIATIONS}
    printed = " ".join(render(run_steps(document, EN, (STEP,), switched_off=off, strict=True)))
    assert " ." not in printed
    assert " ," not in printed
    for doubled in ("..", ",.", ";."):
        assert printed.count(doubled) <= text.count(doubled), (doubled, text, printed)


def test_one_join_and_both_words_must_survive_a_run_of_citations() -> None:
    text = "noise and (Smith et al., 2019; Jones & Lee, 2020), [12] and noise"
    placed = ["(Smith et al., 2019; Jones & Lee, 2020)", "[12]"]
    assert first_word_lost(text, placed, "noise noise", edits(text)) == "and"
    assert first_word_lost(text, placed, "noise and", edits(text)) == "noise"


@pytest.mark.parametrize(
    ("before", "interval"),
    [  # #1812: what the property accepts before a square bracket the step left
        ("x = ", True),
        ("x ∈ ", True),
        ("CI ", True),
        ("= [12], ", True),
        ("= [12] and ", True),
        ("∈ [0, 1], or ", True),
        ("= [12], [2–6, 16, 17] and ", True),
        ("CI [12] and ", False),  # read one by one after a statistics word (#151)
        ("CI [12], ", False),
        ("= [12]; ", True),  # ";" joins a run kept after a sign as "," does (#1429)
        ("= [12]. ", False),  # a full stop joins nothing on
        ("= [12] and noise ", False),
        ("noise [12], ", False),
    ],
)
def test_the_left_check_accepts_a_bracket_joined_on_to_an_interval(
    before: str, interval: bool
) -> None:
    assert bool(INTERVAL_BEFORE.search(before)) is interval


@pytest.mark.parametrize(
    ("text", "spoken", "lost"),
    [  # #1480: the property still misses a join word beside what is read
        ("See [12], and [12].", "See references 12 12.", "and"),  # between read citations
        ("[12]. [12], and noise [12].", "noise.", "and"),  # a spoken word after it
        ("noise [12] and [12] and noise", "noise noise", "and"),  # the second "and"
        # only between citations that both go, it goes with them
        ("[12]. [12]. [12], and [12].", "", None),
        ("noise [12], and [12].", "noise.", None),
    ],
)
def test_the_word_check_misses_a_join_word_only_between_removed_citations(
    text: str, spoken: str, lost: str | None
) -> None:
    placed = re.findall(r"\[12\]", text)
    assert first_word_lost(text, placed, spoken, edits(text)) == lost


@pytest.mark.parametrize(
    ("text", "spoken", "lost"),
    [  # #2074: capitalised words before a narrative citation in a bracket go with it
        ("noise ( Smith Smith (2019). ) here.", "noise here.", None),
        ("noise ( see Smith Smith (2019)) here.", "noise here.", None),
        # ... but a lower-case word, an abbreviation or a word after it is still lost
        ("noise ( following Smith (2019)) here.", "noise here.", "following"),
        ("noise ( CI Smith (2019)) here.", "noise here.", "CI"),
        ("noise ( Smith see Smith (2019)) here.", "noise here.", "Smith"),
        ("noise ( Smith Smith (2019) holds) here.", "noise here.", "Smith"),
    ],
)
def test_the_word_check_takes_a_name_run_before_a_narrative_citation_as_part_of_it(
    text: str, spoken: str, lost: str | None
) -> None:
    assert first_word_lost(text, ["Smith (2019)"], spoken, edits(text)) == lost


SMITH = ["Smith (2019)"]
SMITH_12 = [*SMITH, "[12]"]


@pytest.mark.parametrize(
    ("text", "placed", "spoken", "lost"),
    [  # #2138: a lead word at the start of a citation part that goes, in a bracket that
        # keeps text, goes with that part
        (
            "It holds (see Smith (2019); [12]. noise) here.",
            SMITH_12,
            "It holds (noise) here.",
            None,
        ),
        ("It holds (see also Smith (2019); noise) here.", SMITH, "It holds (noise) here.", None),
        ("It holds (e.g., Smith (2019); noise) here.", SMITH, "It holds (noise) here.", None),
        ("It holds (noise; see Smith (2019)) here.", SMITH, "It holds (noise) here.", None),
        # ... but one the step leaves, or one lost anywhere else, is still lost
        (
            "It holds (see [12]; noise) here.",
            ["[12]"],
            "It holds (reference 12; noise) here.",
            "see",
        ),
        ("It holds (see Smith (2019) noise) here.", SMITH, "It holds (Smith noise) here.", "see"),
        ("It holds (noise see Smith (2019)) here.", SMITH, "It holds (noise Smith) here.", "see"),
        ("It holds, see Smith (2019); noise.", SMITH, "It holds, Smith; noise.", "see"),
    ],
)
def test_the_word_check_takes_a_lead_word_with_the_citation_part_it_leads(
    text: str, placed: list[str], spoken: str, lost: str | None
) -> None:
    assert first_word_lost(text, placed, spoken, edits(text)) == lost


@pytest.mark.parametrize(
    ("text", "spoken"),
    [  # #2138: a removal alone is not enough; "see" must open a part of a round bracket
        ("It holds (noise see Smith (2019); more) here.", "It holds (noise more) here."),
        ("It holds; see Smith (2019); more here.", "It holds; more here."),
    ],
)
def test_the_word_check_takes_no_other_removed_lead_word_with_its_citation(
    text: str, spoken: str
) -> None:
    start = text.index("see")
    gone = Edit(Span(0, start, text.index(";", start) + 2), EditKind.REMOVE, "test", "citations")
    assert first_word_lost(text, SMITH, spoken, [gone]) == "see"


ASIDE = ["(see also [48, 135])"]
ASIDE_12 = [*ASIDE, "[12]"]


@pytest.mark.parametrize(
    ("text", "placed", "spoken", "lost"),
    [  # #1285, #628: two join words around a removed citation are one, and only one
        ("noise and (see also [48, 135]) and [12].", ASIDE_12, "noise and reference 12.", None),
        ("noise and (see also [48, 135]) or [12].", ASIDE_12, "noise or reference 12.", None),
        ("noise and (see also [48, 135]) and [12].", ASIDE_12, "noise reference 12.", "and"),
        ("noise and (see also [48, 135]) and noise", ASIDE, "noise noise", "and"),
        ("(noise and (see also [48, 135]))", ASIDE, "(noise)", None),
        ("(noise and (see also [48, 135]))", ASIDE, "()", "noise"),
        ("(noise and (see also [48, 135]) data)", ASIDE, "(noise data)", "and"),
        ("noise and (see also [48, 135]) and", ASIDE, "noise and", None),  # #2088: block-final
    ],
)
def test_the_word_check_takes_two_join_words_around_a_removed_citation_as_one(
    text: str, placed: list[str], spoken: str, lost: str | None
) -> None:
    assert first_word_lost(text, placed, spoken, edits(text)) == lost


@given(st.text(alphabet=st.sampled_from("([])Smith, 2019;et al.&and e.g. 12–5\n"), max_size=80))
def test_bracket_soup_keeps_the_contract(text: str) -> None:
    check_text_step(STEP, [make_document([(BlockKind.PARAGRAPH, text)])], allow_ask=False)


@given(st.text(max_size=200))
def test_any_text_keeps_the_contract(text: str) -> None:
    check_text_step(STEP, [make_document([(BlockKind.PARAGRAPH, text)])], allow_ask=False)


def test_the_generated_sentences_mostly_hold_citations() -> None:
    found = []

    @given(sentences())
    def probe(case: tuple[str, list[str]]) -> None:
        found.append(bool(case[1]))

    probe()
    assert sum(found) / len(found) > 0.6


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        # a read abbreviation's full stop may stand before what follows a removal: "vgl.(527794)
        # 2019" is "vgl.2019" without it, which a second run reads alike (glue guard, D-577)
        ("de", "Es gilt vgl.(527794)2019 hier.", "Es gilt vergleiche 2019 hier."),
        ("en", "See e.g.(527794)2019 here.", "See for example 2019 here."),
        # a separator at the edge of a closing bracket that does not enclose the removal is
        # prose: "and" stays before an unmatched ")" (D-577)
        ("en", "It holds and (see [12])) here.", "It holds and) here."),
        # ... and so is a separator after a removal inside an opening bracket that is never
        # closed
        ("en", "It holds (see (527794), results here.", "It holds (see, results here."),
        # a numeric bracket after a removed citation is judged where the chain starts: after
        # "and", as a second run sees it (#308, D-577); so the sentence needs it, and the run
        # it makes with the citation before it is read whole (#1392)
        ("en", "It holds and (Smith, 2019) [12] more.", "It holds and Smith, reference 12 more."),
        # one bracket, decided again once its link goes: the looks a block gets are as many as
        # its brackets, and this one needs every one of them (D-588)
        ("en", "It holds (Smith, 2019, https://example.org) here.", "It holds here."),
        # brackets left empty around a removal go with it in the same look, however many
        # (D-588)
        ("en", "It holds ((( (Smith, 2019) ))) here.", "It holds here."),
        ("de", "Es gilt [[( [12] )]] hier.", "Es gilt hier."),
        # ... but only brackets that pair up (#330)
        ("en", "Text ( [12] ] more.", "Text ( ] more."),
    ],
)  # fmt: skip
def test_the_edge_rules_read_the_same_on_a_second_run(
    language: str, printed: str, said: str
) -> None:
    # #330: each row fails without the rule its comment names
    once = read_all(printed, language)
    assert once == said
    assert read_all(once, language) == once


def _left(text: str, language: str = "en") -> str:
    """The text with the citations step's edits made."""
    found = STEP.find(make_document([(BlockKind.PARAGRAPH, text)], language), StepContext(language))
    pieces, cursor = [], 0
    for edit in sorted(found, key=lambda edit: edit.span.start):
        pieces += [text[cursor : edit.span.start], edit.replacement or ""]
        cursor = edit.span.end
    return "".join([*pieces, text[cursor:]])


def _nest(opening: str, inner: str, closing: str, levels: int) -> str:
    head = opening[: opening.index("(")]
    return head + opening[len(head) :] * levels + inner + closing * levels + " found."


@pytest.mark.parametrize(
    ("language", "opening", "inner", "closing", "levels", "left"),
    [
        ("en", "It holds (", "(Smith, 2019)", ", Lee, 2020)", 3200, "It holds found."),
        ("en", "Text (e.g., ", "(Smith, 2019)", ", Lee, 2020)", 3200, "Text found."),
        ("en", "It holds (", "(527794, (Smith, 2019))", ", Lee, 2020)", 3200, "It holds found."),
        ("en", "It holds (Lee, 2020; ", "(Smith, 2019)", ")", 3200, "It holds found."),
        # a lead word and a year after the names an inner citation keeps: one look, not one
        # per level, which took 88 s at 800 levels (#330, D-599)
        ("en", "It holds (see ", "(Smith, 2019)", " (2019))", 800, "It holds found."),
        (
            "en", "It holds (cf. ", "(Smith, 2019, https://x.org)", " (2019))", 800,
            "It holds, https://x.org found.",  # the link is the links step's to remove
        ),
        ("de", "Es gilt (vgl. ", "(Müller, 2019)", " (2019))", 800, "Es gilt found."),
        (
            "de", "Es gilt (vgl. ", "(Müller, 2019, https://x.org)", " (2019))", 800,
            "Es gilt, https://x.org found.",
        ),
    ],
)  # fmt: skip
def test_a_deep_citation_nest_takes_linear_time(
    language: str,
    opening: str,
    inner: str,
    closing: str,
    levels: int,
    left: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # decided inner first in one look, not one look per level (D-588): 400 levels took 19 s
    # with a look per level. 400 levels and more are longer than the bracket cap, where each
    # level costs its own text; below the cap a level's checks read its whole inside, as on
    # main. The whole nest goes, at every depth
    assert_linear(
        lambda text: _left(text, language), lambda n: _nest(opening, inner, closing, n), levels
    )
    looks = []
    once = citations._Rules._once
    monkeypatch.setattr(
        citations._Rules, "_once", lambda self, *given: looks.append(1) or once(self, *given)
    )
    assert _left(_nest(opening, inner, closing, levels), language) == left
    # the look that decides the nest, one more for an identifier or a link that goes, and one
    # that changes nothing
    assert len(looks) <= 3


@pytest.mark.parametrize(
    ("language", "opening", "inner"),
    [("en", "It holds (see ", "(Smith, 2019)"), ("de", "Es gilt (vgl. ", "(Müller, 2019)")],
)
def test_a_deep_nest_of_lead_words_and_years_reads_each_level_once_in_linear_time(
    language: str, opening: str, inner: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The work, not the clock: a level's item check parses no inner bracket that holds
    brackets of its own, so the parts read stay within the bracket cap's (#415 made this
    quadratic: 3,213 characters read per character of text at 3,200 levels; a busy Windows
    runner showed it where the timing test above did not)."""
    read = []
    parts = citations._Rules._parts
    monkeypatch.setattr(
        citations._Rules,
        "_parts",
        lambda self, text, node: read.append(node.close - node.open) or parts(self, text, node),
    )
    text = _nest(opening, inner, " (2019))", 1600)
    _left(text, language)
    assert sum(read) < 100 * len(text)


def test_a_bracket_longer_than_the_cap_is_no_citation_once_its_inner_ones_go() -> None:
    # read inner first, its own text is still longer than any citation: only the inner
    # citation goes, with the separator before it, on both runs (D-588)
    text = "It holds (" + "Lee, 2020; " * 400 + "(Smith, 2019)) found."
    once = _left(text)
    assert once == text.replace("; (Smith, 2019)", "")
    assert _left(once) == once


def test_the_looks_stop_at_a_budget_and_leave_an_unsettled_nest_as_printed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # a stand-in for a shape that needs one look per level: without the inner-first reading
    # each look decides one level of a comma nest. All looks together read at most a fixed
    # multiple of the text, so the time stays linear; a nest still unsettled then stays as
    # printed, on both runs (D-599)
    monkeypatch.setattr(
        citations._Rules, "_cited_once_inner_citations_go", lambda self, text, node, decided: None
    )
    # ... and without the reading by parts, which decides this nest inner first too (#626)
    monkeypatch.setattr(citations._Rules, "_nest", lambda self, text, node, decided: None)
    nest = ("It holds (", "(Smith, 2019)", ", Lee, 2020)")
    assert _left(_nest(*nest, 4)) == "It holds found."  # a few levels: inside the budget
    assert_linear(_left, lambda n: _nest(*nest, n), 800)
    deep = _nest(*nest, 800)
    assert _left(deep) == deep


def _wide(n: int) -> str:
    return "(" + "(Smith, 2019); " * n + "Jones, 2020) is cited."


def _shell(n: int) -> str:
    return "Data (" + "(Smith, 2019); " * n + "(Lee, 2020) 2021) here."


def _side_by_side(n: int) -> str:
    return "(" + "(Smith, 2019) " * n + "(Lee, 2020)) is cited."


def _sentences(n: int) -> str:
    return " ".join(["((Smith, 2019); (Lee, 2018); Jones, 2020) is cited."] * n)


@pytest.mark.parametrize(
    ("sized", "size", "left"),
    [
        (_wide, 240, "Smith, " * 239 + "Smith and Jones is cited."),
        (_shell, 240, "Data here."),
        (_side_by_side, 240, "Smith, " * 239 + "Smith and Lee is cited."),  # #415
        (_sentences, 800, " ".join(["Smith, Lee and Jones is cited."] * 800)),
    ],
)
def test_lists_of_inner_citations_take_linear_time(
    sized: Callable[[int], str], size: int, left: str
) -> None:
    # every inner citation of a subject list keeps its names (#372), a year shell around a
    # list goes whole (#375); 240 items stay below the bracket cap, where a bracket is read
    assert assert_linear(_left, sized, size) == left


def test_a_subject_nest_of_nests_names_every_author_within_the_cap() -> None:
    # a nest whose items are all citations, an inner nest among them, is decided by its parts
    # and names them all (#626 ruling; read "is cited." before); one of more names than
    # `_NEST_NAMES` reads as before, so each level costs constant time (D-599)
    for levels, said in (
        (2, "Smith, Lee and Lee is cited."),
        (200, "Smith, " + "Lee, " * 198 + "Lee and Lee is cited."),
        (800, "is cited."),
    ):
        text = "(" * levels + "(Smith, 2019)" + "; (Lee, 2018))" * levels + " is cited."
        assert _left(text) == said
        assert _left(said) == said


# ---- alphanumeric keys (#254, D-646) ---------------------------------------------------------

KEY_ENTRIES = (
    "[MH17] M. Maass. A tool. 2017.",
    "[GKL+19] A. Gray et al. A study. 2019.\n[Knu84] D. Knuth. Programs. 1984.",
    "[Fa14a] S. Fahl. Causes. 2014.",
    "[Fa14] S. Fahl. Causes. 2014.",
    "[Ho16] R. Holz. A survey. 2016.",
    "[Ma16] W. Mayer. A scan. 2016.",
    "[Ab12] A. Ab. Sets. 2012.",
    "[PM10] P. M. Ten. A look-alike listed. 2010.",
    "[MH19] M. Maass. More. 2019.",
)


def read_with_keys(text: str, language: str = "en", entries: tuple[str, ...] = KEY_ENTRIES) -> str:
    """The whole chain on a body block followed by a headed list that prints the keys."""
    blocks = [(BlockKind.PARAGRAPH, text), (BlockKind.HEADING, "References")]
    blocks += [(BlockKind.PARAGRAPH, entry) for entry in entries]
    sections = (Section("References", 1, 1, len(blocks)),) if entries else ()
    document = make_document(blocks, language, sections=sections)
    script = run_steps(document, StepContext(language), strict=True).script()
    return spoken_text(piece for piece in script if piece.span.block == 0)


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("It was shown [MH17].", "It was shown."),
        ("It was shown [GKL+19, Knu84; Fa14a].", "It was shown."),
        ("As in [MH17], it holds.", "As in reference MH17, it holds."),
        ("As in [Ho16, Ma16], it holds.", "As in references Ho16 and Ma16, it holds."),
        ("It holds (see [MH17] and [Fa14]).", "It holds."),
        # look-alikes and other shapes stay: the written list (even when listed), one letter,
        # one digit, three digits, a lower-case start, a range, a mix with numbers, glued
        ("The [PM10] and (see [PM10]) data.", "The [PM10] and (see [PM10]) data."),
        ("Both [C60], [CO2], [MH170] and [mH17].", "Both [C60], [CO2], [MH170] and [mH17]."),
        ("It was shown [MH17–MH19].", "It was shown [MH17–MH19]."),
        ("It was shown [MH17, 12].", "It was shown [MH17, 12]."),
        ("The value Tr[MH17] is small.", "The value Tr[MH17] is small."),
        ("The set x ∈ [Ab12] is small.", "The set x element of [Ab12] is small."),
        # a bracket with one key no entry prints stays whole
        ("It was shown [MH17, Zz99].", "It was shown [MH17, Zz99]."),
        ("It holds (see [Zz99]).", "It holds (see [Zz99])."),
    ],
)
def test_listed_keys_read_as_numeric_citations_do(printed: str, said: str) -> None:
    assert read_with_keys(printed) == said


@pytest.mark.parametrize(
    "printed",
    [
        "The [Mn12] clusters are magnetic.",
        "We use [Al13] clusters here.",
        "The [Fe23] complex binds.",
        "The [EU27] countries agree.",
        "The [UK21] study shows it.",
        "The [SARS19] virus spreads.",
        "Press [Ctrl12] now.",
        "Cells [AB12] to [AB20] hold 3.",
        "Values in [Ab12, Cd34] hold.",
    ],
)
@pytest.mark.parametrize("language", ["en", "de"])
@pytest.mark.parametrize("numbered", [True, False], ids=["numbered-list", "no-list"])
def test_key_shapes_no_entry_prints_stay(printed: str, language: str, numbered: bool) -> None:
    """#377: a key is a citation only where the document's entries print it."""
    entries = ("[1] A. Author. A study. 2019.", "[2] B. Author. More. 2020.") if numbered else ()
    assert read_with_keys(printed, language, entries) == printed


@pytest.mark.parametrize(
    "printed",
    ["The [Mn12] clusters are magnetic.", "The [EU27] countries agree.", "Press [Ctrl12] now."],
)
@pytest.mark.parametrize("language", ["en", "de"])
def test_key_shapes_an_entry_prints_are_citations(printed: str, language: str) -> None:
    key = printed.split("[")[1].split("]")[0]
    assert read_with_keys(printed, language, (f"[{key}] A. Author. A study. 2012.",)) == (
        printed.replace(f" [{key}]", "")
    )


def test_listed_keys_are_the_entry_labels_at_a_line_start() -> None:
    document = make_document(
        [
            (BlockKind.PARAGRAPH, "Body [MH17] text.\n[NoSpace]x and [EN16]"),
            (BlockKind.PARAGRAPH, "[EN16] Englehardt, S.\n[Fa14] Fahl, S."),
            (BlockKind.PARAGRAPH, "[Ho16]"),  # a key alone is no entry
            (BlockKind.PARAGRAPH, "[MH17] found it."),  # nor a sentence that starts with one
            (BlockKind.PARAGRAPH, "[Knu84] D. Knuth. Programs.\n[Ab12] A.-B. Ab. Sets."),
        ]
    )
    assert listed_keys(document) == {"EN16", "Fa14", "Knu84", "Ab12"}


def test_a_key_removed_names_itself_in_the_reason() -> None:
    document = make_document(
        [(BlockKind.PARAGRAPH, "It was shown [MH17]."), (BlockKind.PARAGRAPH, KEY_ENTRIES[0])]
    )
    edit = next(e for e in STEP.find(document, EN) if e.span.block == 0)
    assert edit.reason == 'citation key "[MH17]" is not read (TP-03)'


@pytest.mark.parametrize(
    ("text", "spoken"),
    [
        # a removal between two join words takes the one before along (#628)
        ("Then it and (Lee, 2019) and more.", "Then it and more."),
        ("Then it or (Lee, 2019) and more.", "Then it and more."),
        ("And (Lee, 2019) and more.", "And and more."),  # it starts the sentence
        ("Then it and (Lee, 2019) more.", "Then it and more."),  # one join word only
        # a word glued after a removed bracket is a word of its own (#629)
        ("Text (Smith, 2019)Lee here.", "Text Lee here."),
        ("It holds [3]x here.", "It holds x here."),
        ("Text(Smith, 2019)Lee here.", "TextLee here."),  # no space to keep
    ],
)
def test_join_words_and_glued_words_around_a_removed_citation(text: str, spoken: str) -> None:
    assert read(text) == spoken


def test_the_reason_names_the_join_word_that_goes_with_a_citation() -> None:
    text = "Then it and (Lee, 2019) and more."
    (edit,) = edits(text)
    assert text[edit.span.start : edit.span.end] == " and (Lee, 2019)"
    assert edit.reason == 'citation "(Lee, 2019)" is not read; "and" before it goes too (TP-03)'


def test_a_citation_before_a_link_takes_the_join_word_before_it() -> None:
    # the second join word stands after the link the links step removes (#847)
    text = "Then it and (Lee, 2019) https://x.org and more."
    document = make_document([(BlockKind.PARAGRAPH, text)])
    run = run_steps(document, EN, strict=True)
    assert render(run) == ["Then it and more."]
    (edit,) = (e for e in run.edits(Status.ACCEPTED) if e.step == "citations")
    assert text[edit.span.start : edit.span.end] == " and (Lee, 2019)"
    assert edit.reason == 'citation "(Lee, 2019)" is not read; "and" before it goes too (TP-03)'


@pytest.mark.parametrize(
    ("text", "spoken"),
    [
        (
            "Then it and https://x.org/8 (Lee, 2019) and more.",
            "Then it and https://x.org/8 and more.",
        ),
        (
            "Then it or https://x.org/8 (Lee, 2019) and more.",
            "Then it or https://x.org/8 and more.",
        ),
        (
            "Then it and (Lee, 2019) https://x.org/8 and more.",
            "Then it and https://x.org/8 and more.",
        ),
    ],
)
def test_with_links_switched_off_no_join_word_goes_past_a_link_that_is_read(
    text: str, spoken: str
) -> None:
    # the link is read, so the join word before it does not stand beside the one after the
    # citation; the citation's removal leaves it (#628)
    document = make_document([(BlockKind.PARAGRAPH, text)])
    run = run_steps(document, EN, switched_off={Category.LINKS}, strict=True)
    assert render(run) == [spoken]
    assert all("before it goes too" not in edit.reason for edit in run.edits(Status.ACCEPTED))


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        # a part a join word opens after lead words is a citation only after one (#621)
        (
            "en",
            "(RNNGs; see and Dyer et al., 2016) help.",
            "(RNNGs; see and Dyer et al., 2016) help.",
        ),
        (
            "en",
            "(RNNGs; e.g. and Dyer et al., 2016) help.",
            "(RNNGs; for example and Dyer et al., 2016) help.",
        ),
        (
            "de",
            "(RNNGs; siehe und Dyer et al., 2016) helfen.",
            "(RNNGs; siehe und Dyer et al., 2016) helfen.",
        ),
        # the join word in any case: "And" opens such a part too
        ("en", "(RNNGs; And Dyer et al., 2016) help.", "(RNNGs; And Dyer et al., 2016) help."),
        # ... after "see" too, the nest decided by its parts (#626 ruling)
        ("en", "(see (Smith, 2019); And Jones, 2020) is cited.", "Smith and Jones is cited."),
        ("de", "(RNNGs; Und Dyer et al., 2016) helfen.", "(RNNGs; Und Dyer et al., 2016) helfen."),
        # "&" after lead words joins as "and" does
        ("en", "(e.g. (Smith, 2019); & Jones, 2020) is cited.", "Smith and Jones is cited."),
        (
            "de",
            "(z. B. (Smith, 2019); & Jones, 2020) wird zitiert.",
            "Smith und Jones wird zitiert.",
        ),
    ],
)
def test_join_words_after_lead_words_in_any_case_and_as_an_ampersand(
    language: str, printed: str, said: str
) -> None:
    """#646: the B9 round 2 hand mutants of #621, each a row the head reads right."""
    once = read_all(printed, language)
    assert once == said
    assert read_all(once, language) == once


def test_a_run_after_a_rejected_head_gets_no_edit() -> None:
    """#634 ruling: "Table [1]" is no citation, so neither are "[2] and [3]" after it, which
    are of its kind; read as a D-668 pair "references 2 and 3" before (#646)."""
    assert read("Table [1], [2] and [3] show it.") == "Table [1], [2] and [3] show it."
    assert edits("Table [1], [2] and [3] show it.") == []


@pytest.mark.parametrize(
    ("text", "spoken"),
    [
        # a range of two brackets is one citation, as one bracket holding the range is (#623)
        ("It holds [1]–[3] here.", "It holds here."),
        ("As shown in [1]–[3].", "As shown in references 1 to 3."),
        # no citation after a label word or a sign: the run stays as printed (#634; the
        # second bracket was lost before), or of intervals, as on main
        ("Table [1]–[3] shows it.", "Table [1]–[3] shows it."),
        ("It is in CI [1]–[3].", "It is in confidence interval [1]–."),
        ("CIs [1.2]–[3.4] hold.", "confidence intervals [1.2]–[3.4] hold."),
        # a bracket of a list or a chain of brackets is part of the range too (#1280; its
        # dash was left behind before)
        ("It holds [1, 2]–[3] here.", "It holds here."),
    ],
)
def test_two_numeric_brackets_joined_by_a_dash(text: str, spoken: str) -> None:
    assert read_all(text) == spoken


# ---- page references of two editions (#650, D-812) -------------------------------------------

_SIGNAL = {"en": "Ruthard (1988/2019) describes it.", "de": "Ruthard (1988/2019) beschreibt es."}
# a year pair at the end of a long aside whose citations go: the bracket is the same matched
# bracket on both runs, so it signals on both
_LONG = "It holds (in the text " + "[12] and more words that go on " * 12 + "1988/2019) here."


def _runs(blocks: list[str], language: str, read_citations: bool) -> tuple[str, str]:
    """The whole chain's first run and a second run over its script."""
    off = DEFAULT_SWITCHED_OFF | ({Category.CITATIONS} if read_citations else set())
    document = make_document([(BlockKind.PARAGRAPH, text) for text in blocks], language)
    context = StepContext(language)
    first = run_steps(document, context, switched_off=off, strict=True)
    again = rebuilt_from_script(document, first.script())
    second = run_steps(again, context, switched_off=off, strict=True)
    return spoken_text(first.script()), spoken_text(second.script())


@pytest.mark.parametrize(
    ("text", "signal"),
    [
        ("Ruthard (1988/2019) describes it.", True),
        ("It holds (Heydorn 1974/2004, S. 12).", True),
        ("It holds [Heydorn 1974a/2004].", True),
        ("Ruthard (1998/2019; 2001) disagrees.", True),
        ("In the term (2019/2020) it held.", False),  # a term or a season (#481)
        ("In 1988/2019 it held.", False),  # not in a bracket
        ("It holds (153/150) here.", False),
        ("It holds (2019/1988) here.", False),  # the later year first: no edition
        ("It holds (12/1988/2019) here.", False),  # a date
        ("In the war (1914/1918) it was so.", True),  # a period signals too (D-812)
        (_LONG, True),
        ("It holds (in the text " + "and more words " * 40 + ") 1988/2019 here.", False),
    ],
)
def test_the_edition_signal_is_a_bracketed_year_pair(text: str, signal: bool) -> None:
    assert citations.edition_signal(make_document([(BlockKind.PARAGRAPH, text)])) is signal


@pytest.mark.parametrize(
    ("inside", "reference"),
    [
        ("153/150", True),
        ("88/80", True),
        (" 145/150 ", True),  # a tenth above the first
        ("1998, 195; 2019, 150", True),
        ("1998, 195", True),
        ("1998,195;2019,150", True),
        ("150/150", True),  # the same page
        ("200/150", True),  # a quarter below, just
        ("30/33", True),  # a tenth above, just
        ("12/15", False),  # more than a tenth above
        ("120/80", False),  # more than a quarter below
        ("1/2", False),
        ("5/4", False),  # single digits are no pages here
        ("1988/2019", False),  # years, the signal itself
        ("2019/2018", False),
        ("0153/150", False),
        ("153/150/148", False),
        ("153 / 150", False),
        ("153/150 pages", False),
        ("1998, 195, 2019, 150", False),
        ("98, 195", False),
    ],
)
def test_the_page_pair_test(inside: str, reference: bool) -> None:
    assert citations.page_reference(inside) is reference


def test_a_page_reference_goes_with_a_reason_that_names_it_as_printed() -> None:
    document = make_document(
        [(BlockKind.PARAGRAPH, _SIGNAL["en"]), (BlockKind.PARAGRAPH, "It holds (153/150) here.")]
    )
    found = [edit for edit in STEP.find(document, EN) if edit.span.block == 1]
    assert [(edit.span.start, edit.span.end, edit.kind, edit.reason) for edit in found] == [
        (8, 18, EditKind.REMOVE, 'page reference "(153/150)" is not read (TP-03)')
    ]


@pytest.mark.parametrize(
    ("language", "text", "readings"),
    [
        ("en", "It holds (153/150) here.", [("153/150", "page 153, or 150")]),
        ("de", "Es gilt (153/150) hier.", [("153/150", "Seite 153 beziehungsweise 150")]),
        (
            "en",
            "It holds (1998, 195; 2019, 150).",
            [("1998, 195; 2019, 150", "1998, page 195; 2019, page 150")],
        ),
        ("de", "Es gilt (1998,195).", [("1998,195", "1998, Seite 195")]),
        ("en", "He says (153/150, https://x.org) so.", [("153/150", "page 153, or 150")]),
        # at the block's start, after a quotation mark, after another round bracket
        ("en", "(153/150) is the page.", [("153/150", "page 153, or 150")]),
        ("de", "Er schrieb „(153/150)“.", [("153/150", "Seite 153 beziehungsweise 150")]),
        ("en", "It holds (see) and (153/150) here.", [("153/150", "page 153, or 150")]),
        # a bracket of years stays as printed, as other citations do where they are read
        ("en", "The versions (1974a/2004; 2001).", []),
        ("de", "Die Fassung (1988/2019).", []),
        ("en", "In the term (2019/2020).", []),
        ("en", "It is f(153/150) and x = (153/150).", []),
        ("en", "It is X(153/150) here.", []),
        ("en", "= (153/150) holds.", []),
        ("en", "It is x × (153/150), y equals (88/80) and z + (47/45).", []),
        ("de", "Es ist x ungefähr (153/150) und y mal (88/80).", []),
    ],
)
def test_the_numbers_step_reads_page_references(
    language: str, text: str, readings: list[tuple[str, str]]
) -> None:
    document = make_document(
        [(BlockKind.PARAGRAPH, _SIGNAL[language]), (BlockKind.PARAGRAPH, text)], language
    )
    found = [
        (text[edit.span.start : edit.span.end], edit.replacement)
        for edit in NumbersStep().find(document, StepContext(language))
        if edit.span.block == 1 and "D-812" in edit.reason
    ]
    assert found == readings


def test_without_a_signal_nothing_is_read() -> None:
    document = make_document([(BlockKind.PARAGRAPH, "It holds (153/150) and (1998, 195).")])
    assert NumbersStep().find(document, EN) == []


def test_a_page_reference_is_read_once_the_signal_is_gone() -> None:
    """The first run removes the signal "Ruthard (1988/2019)" along with the page references:
    a second run, which sees no signal, has nothing left to decide. Where citations are read,
    the signal stays and the references are read in words."""
    blocks = [_SIGNAL["en"], "It holds (153/150) and (1998, 195; 2019, 150) here."]
    assert _runs(blocks, "en", False) == ("Ruthard describes it. It holds and here.",) * 2
    read = "Ruthard (1988/2019) describes it. It holds (page 153, or 150) and (1998, page 195; "
    assert _runs(blocks, "en", True) == (read + "2019, page 150) here.",) * 2


@pytest.mark.parametrize(
    ("language", "text", "said"),
    [
        # a year before a page reference the signal in another block takes away is read as
        # the second run reads it once the reference is gone (#2094)
        ("de", "1998 (153/150).", "19 hundert 98."),
        ("de", "1998 (1998, 195; 2019, 150).", "19 hundert 98."),
        ("de", "1998 (1998, 195–197; 2019, 150).", "19 hundert 98."),
        # ... and so is what the units, numbers and abbreviations steps read past it
        ("de", "Es sind 20 (153/150) km/h.", "Es sind 20 Kilometer pro Stunde."),
        ("en", "It is 20 (153/150) km/h.", "It is 20 kilometres per hour."),
        ("de", "Wir sahen 1998 (153/150) km.", "Wir sahen 1998 Kilometer."),
        ("en", "We saw 1998 (153/150) km.", "We saw 1,998 kilometres."),
        ("en", "There were 1998 (153/150) samples.", "There were 1,998 samples."),
        ("en", "We had 3 (153/150) x 4 cases.", "We had 3 times 4 cases."),
        ("en", "We had 3x (153/150) > 2.", "We had 3 times greater than 2."),
        ("de", "Siehe S. (153/150) 12 f.", "Siehe Seite 12 folgende."),
        # the signal in the text itself, as before (#1414)
        ("de", "Im Jahr 1998 (153/150) gab es.", "Im Jahr 19 hundert 98 gab es."),
        ("de", "Im Jahr 1998 (1988/2019, 153/150) gab es.", "Im Jahr 19 hundert 98 gab es."),
    ],
)
def test_what_stands_before_a_page_reference_is_read_past_it_with_the_signal_elsewhere(
    language: str, text: str, said: str
) -> None:
    signal = {"en": "Ruthard describes it.", "de": "Ruthard beschreibt es."}[language]
    assert _runs([_SIGNAL[language], text], language, False) == (f"{signal} {said}",) * 2


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("1998 (153/150).", "1998 (153/150)."),
        ("1998 (1998, 195; 2019, 150).", "1998 (1998, 195; 2019, 150)."),
        ("1998 (1998, 195–197; 2019, 150).", "1998 (1998, 195 bis 197; 2019, 150)."),
        # the bracket stays; "km/h" is read without a number beside it too (#3116)
        ("Es sind 20 (153/150) km/h.", "Es sind 20 (153/150) Kilometer pro Stunde."),
    ],
)
def test_without_the_signal_a_page_pair_is_no_reference_to_read_past(text: str, said: str) -> None:
    assert (
        _runs(["Ruthard beschreibt es.", text], "de", False)
        == (f"Ruthard beschreibt es. {said}",) * 2
    )


_PAGES = st.integers(min_value=1, max_value=12_000)


@given(
    st.sampled_from(["", "signal", "long"]),
    st.sampled_from(["en", "de"]),
    st.booleans(),
    st.lists(
        st.one_of(
            st.builds("({}/{})".format, _PAGES, _PAGES),
            st.builds("({}, {})".format, st.integers(1490, 2110), _PAGES),
            st.builds(
                "({}, {}; {}, {})".format,
                st.integers(1490, 2110),
                _PAGES,
                st.integers(1490, 2110),
                _PAGES,
            ),
            st.builds("({}/{})".format, st.integers(1490, 2110), st.integers(1490, 2110)),
            st.sampled_from(
                [
                    "(Smith, 2019)",
                    "[3]",
                    "(1998/2019; 2001)",
                    "(n = 12/15)",
                    "(153/150, https://x.org)",
                    "(https://x.org 153/150)",
                    "(1988/2019, https://x.org)",
                ]
            ),
        ),
        min_size=1,
        max_size=3,
    ),
    st.sampled_from([" here.", ".", ": more.", ", then.", ")"]),
    st.sampled_from(
        ["It holds ", "“It holds” ", "x = ", "Smith ", "„So“ ", "", "x × ", "x ≈ ", "a + ", "x ~ "]
    ),
)
def test_page_references_keep_the_contract_and_read_the_same_on_a_second_run(
    signal: str,
    language: str,
    read_citations: bool,
    pieces: list[str],
    after: str,
    before: str,
) -> None:
    """No crash, valid spans and nothing more to do on the step's own output for both steps
    that see page references (D-710), balanced brackets, and the whole chain reading the same
    on a second run, with the signal or without it, citations removed or read."""
    text = before + " ".join(pieces) + after
    given = {"": [], "signal": [_SIGNAL[language]], "long": [_LONG]}[signal]
    blocks = [*given, text]
    document = make_document([(BlockKind.PARAGRAPH, block) for block in blocks], language)
    check_text_step(STEP, [document], allow_ask=False)
    check_text_step(NumbersStep(), [document], allow_ask=False)
    first, second = _runs(blocks, language, read_citations)
    assert first.count("(") - first.count(")") == text.count("(") - text.count(")"), (blocks, first)
    assert first == second, (blocks, first, second)


def test_page_references_take_linear_time() -> None:
    def found(text: str) -> list[Edit]:
        document = make_document([(BlockKind.PARAGRAPH, text)])
        return STEP.find(document, EN) + NumbersStep().find(document, EN)

    assert_linear(found, lambda n: "Ruthard (1988/2019) said it (153/150) here. " * n, 2000)


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("Lindqvist (1998/2019; 2001) disagrees.", "Lindqvist disagrees."),
        ("Lindqvist (2001; 1998/2019) disagrees.", "Lindqvist disagrees."),
        ("Smith (2019; 2021) shows it.", "Smith shows it."),  # as "," joins them (#1413)
        ("Smith (2019a; 2021) shows it.", "Smith shows it."),
        ("Smith (2019; 2021; 2023) shows it.", "Smith shows it."),
        ("Smith and Lee (2019; 2021) show it.", "Smith and Lee show it."),
        ("Smith (2019/2020; 2021) shows it.", "Smith (2019/2020; 2021) shows it."),  # a term
        ("The years (2019; 2021) were good.", "The years (2019; 2021) were good."),  # no name
    ],
)
def test_years_joined_by_a_semicolon_after_a_name_go(printed: str, said: str) -> None:
    assert read(printed) == said


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        # a part of years only after a citation part cites the same authors again (#2046)
        ("en", "It holds (Smith, 2019; 2021) here.", "It holds here."),
        ("en", "It holds (Smith, 2019; 2021, p. 4) here.", "It holds here."),
        ("en", "It holds (Smith, 2019; 2021a, b) here.", "It holds here."),
        ("en", "It holds (Smith, 2019; in press) here.", "It holds here."),
        ("en", "It holds (Smith et al., 2019; 2021) here.", "It holds here."),
        ("en", "It holds (see Smith, 2019; 2021) here.", "It holds here."),
        ("en", "It holds (Smith, 2019; Jones, 2020; 2021) here.", "It holds here."),
        ("en", "It holds (Smith, 2019; 2021; Jones, 2020) here.", "It holds here."),
        ("en", "It holds (Smith, 2019; 2021; 2023) here.", "It holds here."),
        ("en", "(Smith, 2019; 2021) shows it.", "Smith shows it."),
        ("en", "(Smith, 2019; Jones, 2020; 2021) show it.", "Smith and Jones show it."),
        ("en", "It holds (n=12; Smith, 2019; 2021) here.", "It holds (n equals 12) here."),
        # ... and so in a nest, as its "," form reads
        ("en", "((Smith, 2019; 2021)) is cited.", "Smith is cited."),
        ("en", "((Smith, 2019; 2021); Lee, 2020) is cited.", "Smith and Lee is cited."),
        ("en", "(see (Smith, 2019; 2021); Lee, 2020) is cited.", "Smith and Lee is cited."),
        ("en", "It holds [Smith 2019; 2021] here.", "It holds here."),  # as "[Smith 2019, 2021]"
        ("de", "Es gilt (Müller 2019; 2021) hier.", "Es gilt hier."),
        ("de", "Es gilt (Müller, 2019; 2021, S. 4) hier.", "Es gilt hier."),
        ("de", "(Müller 2019; 2021) zeigt es.", "Müller zeigt es."),
        # unchanged: no name, a year after no citation part, a part that is no citation
        ("en", "It holds (2019; 2021) here.", "It holds (2019; 2021) here."),
        ("en", "It holds (RNNGs; 2021) here.", "It holds (RNNGs; 2021) here."),
        ("en", "It holds (Smith, 2019; n=12) here.", "It holds (n equals 12) here."),
        ("en", "It holds (Smith, 2019; 2020/2021) here.", "It holds (2020/2021) here."),  # a term
        ("en", "It holds (Smith, 2019; 527794; 2021) here.", "It holds (2021) here."),
        ("de", "Es gilt (2019; 2021) hier.", "Es gilt (2019; 2021) hier."),
    ],
)
def test_years_after_a_citation_part_cite_the_same_authors_and_read_the_same_on_a_second_run(
    language: str, printed: str, said: str
) -> None:
    once = read_all(printed, language)
    assert once == said
    assert read_all(once, language) == once


# ---- superscript citations (#100) ---------------------------------------------------------


_RAISED = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")


def _citing_all(entries: int) -> str:
    """A paragraph that cites every entry by superscript in three places, so the document
    passes the gate (#1506)."""
    cited = "1" if entries == 1 else f"1-{entries}"
    return f"Noise matters.{cited.translate(_RAISED).replace('-', '⁻')} Then more.¹ Again.¹"


def _with_list(
    blocks: list[Block | tuple[BlockKind, str]],
    entries: int | None,
    language: str = "en",
    tags: dict | None = None,
    *,
    backed: bool = True,
) -> Document:
    """The blocks, then a reference list: `entries` numbered entries, or author-year ones
    when None; `backed`, a paragraph before the list cites all of them by superscript."""
    heading = "References" if language == "en" else "Literatur"
    listed = (
        [f"{n}. Doe, J. Study {n}. J. Examples {n}, 1–9 (2020)." for n in range(1, entries + 1)]
        if entries is not None
        else ["Doe, J. (2020). A study. J. Examples 1, 1–9.", "Roe, R. (2021). A study."]
    )
    if backed and entries:
        blocks = [*blocks, (BlockKind.PARAGRAPH, _citing_all(entries))]
    every = [*blocks, (BlockKind.HEADING, heading), *((BlockKind.PARAGRAPH, e) for e in listed)]
    section = Section(heading, 1, len(blocks), len(every))
    return make_document(every, language, tags=tags or {}, sections=[section])


def _read_twice(
    document: Document, context: StepContext = EN, off: frozenset[Category] = DEFAULT_SWITCHED_OFF
) -> tuple[str, str]:
    """The first block's words on a first run and on a second run over its script."""
    first = run_steps(document, context, switched_off=off, strict=True)
    rebuilt = rebuilt_from_script(document, first.script())
    second = run_steps(rebuilt, context, switched_off=off, strict=True)

    def words(run: StepRun) -> str:
        return spoken_text([piece for piece in run.script() if piece.span.block == 0])

    return words(first), words(second)


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("It was shown before.¹² Then more.", "It was shown before. Then more."),
        ("As Smith et al.¹² show, it holds.", "As Smith et al. show, it holds."),
        ("Noise matters¹,³ here.", "Noise matters here."),
        ("Noise matters¹˒³ here.", "Noise matters here."),
        ("Noise matters.¹⁻³", "Noise matters."),
        ("Noise matters.²–⁴ Then more.", "Noise matters. Then more."),
        ("Noise matters (in mice¹²).", "Noise matters (in mice)."),
        ("The “noise”¹² matters.", "The “noise” matters."),
        ("It holds in 12 patients¹² here.", "It holds in 12 patients here."),
    ],
)
def test_a_superscript_citation_of_numbered_entries_goes_on_both_runs(
    printed: str, said: str
) -> None:
    assert _read_twice(_with_list([(BlockKind.PARAGRAPH, printed)], 12)) == (said, said)


@pytest.mark.parametrize(
    "printed",
    [
        "It grows as x² and as 10² cells here.",
        "It spans 5 cm³, the cm³ and 100 deg² here.",
        "It is 3 Mpc³ or per Mpc³ here.",
        "It took 3 days¹² here.",  # a short word right after a number may be a unit
        "It grows¹³ here.",  # twelve entries: 13 is none
        "It grows¹²⁻¹⁴ here.",  # all or nothing
        "¹²Then the effect (¹²) was small.",
        "It grows ¹² here.",  # not glued to the word
        "It grows with size² + 1, time³x and (a+b)² here.",
        "The ¹⁴C and Ca²⁺ levels rose on the 1ˢᵗ day.",
        "It grows¹²‚ here.",  # an odd mark after it
        # maths functions and spelled-out Greek letters
        "It runs in O(n log² n) time; sin² x plus cos² x is one.",
        "It is tanh² x, arctan² x, Sinh² x, exp² x and erf² x.",
        "A chi² test of sigma² and Sigma² and theta² here.",
        "It is det² A, max² x and dim² V here.",
        # a unit's name in full
        "It spans 5 metres² or 3 seconds³ and 2 square metres² here.",
        "It spans 5 meters² here.",
        # superscripts joined by a comma and a space are one list: 13 is no entry
        "It was shown before¹, ¹³ and more.",
        "It was shown before¹, 12 and more.",  # joined to a plain number
        # superscripts with only a space between them are one list too (#1506)
        "It was shown before¹ ¹³ and more.",
    ],
)
def test_a_superscript_that_stands_as_no_citation_reads_as_without_a_list(printed: str) -> None:
    numbered = _read_twice(_with_list([(BlockKind.PARAGRAPH, printed)], 12))
    unnumbered = _read_twice(_with_list([(BlockKind.PARAGRAPH, printed)], None))
    assert numbered == unnumbered
    assert numbered[0] == numbered[1]


@pytest.mark.parametrize(
    ("language", "printed"),
    [
        ("de", "Die Varianz sigma² und sin² x und 5 Meter² und 3 Sekunden³ hier."),
        ("de", "Es gilt log² n und die Fläche misst 2 Quadratmeter² hier."),
    ],
)
def test_a_german_exponent_after_a_function_or_a_unit_name_stays(
    language: str, printed: str
) -> None:
    context = StepContext(language)
    numbered = _read_twice(_with_list([(BlockKind.PARAGRAPH, printed)], 12, language), context)
    unnumbered = _read_twice(_with_list([(BlockKind.PARAGRAPH, printed)], None, language), context)
    assert numbered == unnumbered
    assert numbered[0] == numbered[1]


@pytest.mark.parametrize(
    ("entries", "said"),
    [
        (5, "Shown before.¹ Then more, as in lux². Again.¹"),  # 2 of 5 named: under half
        (12, "Shown before.¹ Then more, as in lux². Again.¹"),
        (4, "Shown before. Then more, as in lux. Again."),  # 2 of 4: the residual risk (#100)
        (2, "Shown before. Then more, as in lux. Again."),
    ],
)
def test_superscripts_go_only_where_they_name_half_of_the_list_or_more(
    entries: int, said: str
) -> None:
    printed = "Shown before.¹ Then more, as in lux². Again.¹"
    document = _with_list([(BlockKind.PARAGRAPH, printed)], entries, backed=False)
    assert _read_twice(document) == (said, said)


@pytest.mark.parametrize(
    ("language", "word"),
    [
        *(("en", word) for word in ("century", "decade", "Weber", "lumen")),
        *(("de", word) for word in ("Jahrhundert", "Jahrzehnt", "Atmosphäre", "Weber")),
    ],
)
def test_a_citation_after_a_word_that_is_also_a_unit_never_squared_goes(
    language: str, word: str
) -> None:
    # units listed for "K/decade", "0.2 Wb" and the like, everyday words and a name here (#2958)
    printed = f"Shown before.¹ Then more, as in {word}². Again.¹"
    said = f"Shown before. Then more, as in {word}. Again."
    document = _with_list([(BlockKind.PARAGRAPH, printed)], 4, language, backed=False)
    assert _read_twice(document, StepContext(language)) == (said, said)


@pytest.mark.parametrize(
    ("entries", "printed"),
    [
        # two places name half of the list or all of it, but two places are too few (#1506)
        (4, "Shown before.¹ Then more, as in lux²."),
        (2, "Shown before.¹ Then more, as in lux²."),
        (3, "The area² rose and the volume³ fell."),
        # one range naming the whole list is one place
        (140, "Prior work.¹⁻¹⁴⁰ Then more."),
        (14, "Noise matters.¹⁻¹⁴ Then more."),
    ],
)
def test_superscripts_in_fewer_than_three_places_are_read_as_printed(
    entries: int, printed: str
) -> None:
    document = _with_list([(BlockKind.PARAGRAPH, printed)], entries, backed=False)
    assert _read_twice(document) == (printed, printed)


@pytest.mark.parametrize(
    ("entries", "printed", "said"),
    [
        (3, "The area² rose, the volume³ fell and the mass¹ held.",
         "The area rose, the volume fell and the mass held."),
        (4, "Shown before.¹ Then more.²⁻⁴ Again.¹", "Shown before. Then more. Again."),
    ],
)  # fmt: skip
def test_superscripts_in_three_places_naming_half_of_the_list_go(
    entries: int, printed: str, said: str
) -> None:
    document = _with_list([(BlockKind.PARAGRAPH, printed)], entries, backed=False)
    assert _read_twice(document) == (said, said)


@pytest.mark.parametrize(
    ("entries", "blocks", "said"),
    [
        # citations printed as "[N]": a short list's exponents stay (#1506, shape 1)
        (3, ["The area² rose, the volume³ fell and the mass¹ held [1]."],
         "The area² rose, the volume³ fell and the mass¹ held."),
        (6, ["The area², volume³ and term⁴ grew [1–3]."],
         "The area², volume³ and term⁴ grew."),
        # endnote marks the footnotes step does not pair, in a paper citing "[5]" (shape 2)
        (6, ["Noise disturbs sleep.¹ It lowers mood.² It raises the rate³ as shown [5]."],
         "Noise disturbs sleep.¹ It lowers mood.² It raises the rate³ as shown."),
        # the bracket in another block of running text
        (6, ["Noise disturbs sleep.¹ It lowers mood.² It raises the rate³ here.",
             "As shown [2, 5]."],
         "Noise disturbs sleep.¹ It lowers mood.² It raises the rate³ here."),
    ],
)  # fmt: skip
def test_a_document_that_cites_its_list_by_bracket_number_reads_its_superscripts(
    entries: int, blocks: list[str], said: str
) -> None:
    document = _with_list([(BlockKind.PARAGRAPH, b) for b in blocks], entries, backed=False)
    assert _read_twice(document) == (said, said)


@pytest.mark.parametrize(
    "bracket",
    [
        "[7]",  # names no entry of the six
        "[0, 1]",  # an interval: 0 is no entry
        "[1.5]",
        "[a]",
        "[Doe 2020]",
    ],
)
def test_a_bracket_that_names_no_entry_leaves_the_superscripts_going(bracket: str) -> None:
    printed = f"Noise disturbs sleep.¹ It lowers mood.² It raises the rate³ in {bracket}."
    document = _with_list([(BlockKind.PARAGRAPH, printed)], 6, backed=False)
    first, second = _read_twice(document)
    assert first == second
    assert "¹" not in first
    assert "²" not in first
    assert "³" not in first


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("It was shown before¹ ² and more.", "It was shown before and more."),
        ("It was shown before¹ ²˒³ and more.", "It was shown before and more."),
        ("It was shown before.¹  ² Then more.", "It was shown before. Then more."),
    ],
)
def test_superscripts_with_only_a_space_between_them_are_one_citation(
    printed: str, said: str
) -> None:
    assert _read_twice(_with_list([(BlockKind.PARAGRAPH, printed)], 12)) == (said, said)


@pytest.mark.parametrize(
    ("runs", "said"),
    [
        (["It was shown before.", "12 ", "Then more."], "It was shown before. Then more."),
        (["It was shown before", " 12 ", "and more."], "It was shown before and more."),
        (["It was shown before", " 12", " and more."], "It was shown before and more."),
        (["It was shown before", " 12 ", ", and more."], "It was shown before, and more."),
        (["It was shown in language", " 5", "."], "It was shown in language."),
        (["It was shown before", "1", ", ", "2", " and more."], "It was shown before and more."),
        (["It was seen then", "1", ", ", "13", " and more."], "It was seen then1, 13 and more."),
        # raised runs with only a space between them are one list, all or nothing (#1506)
        (["It was shown before", "1", " ", "2", " and more."], "It was shown before and more."),
        (["It was seen then", "1", " ", "13", " and more."], "It was seen then1 13 and more."),
    ],
)  # fmt: skip
def test_a_raised_citation_keeps_one_space_between_the_words_around_it(
    runs: list[str], said: str
) -> None:
    text, tags, at = "", [], 0
    for number, run in enumerate(runs):
        if number % 2:
            tags.append((at, at + len(run), "sup"))
        text += run
        at += len(run)
    document = _with_list([(BlockKind.PARAGRAPH, text)], 12, tags={0: tags})
    assert _read_twice(document) == (said, said)


def test_a_superscript_citation_is_one_edit_whose_reason_names_it() -> None:
    document = _with_list([(BlockKind.PARAGRAPH, "Shown before.¹² Then more.")], 12)
    found = [edit for edit in STEP.find(document, EN) if edit.span.block == 0]
    assert found == [
        Edit(
            Span(0, 13, 15),
            EditKind.REMOVE,
            'superscript citation "¹²" is not read; the numbered reference list holds it (TP-03)',
            "citations",
        )
    ]


def test_a_raised_run_and_its_white_space_go_and_a_footnote_on_its_page_wins() -> None:
    text = "Noise matters 1, as items3 show."
    blocks: list[Block | tuple[BlockKind, str]] = [
        (BlockKind.PARAGRAPH, text),
        Block(BlockKind.FOOTNOTE, "3 Translated.", label="3"),
    ]
    document = _with_list(blocks, 3, tags={0: [(13, 15, "sup"), (25, 26, "sup")]})
    assert _read_twice(document) == ("Noise matters, as items show.",) * 2
    found = [edit for edit in STEP.find(document, EN) if edit.span.block == 0]
    assert [edit.span for edit in found] == [Span(0, 13, 15)]


def test_a_note_on_another_page_leaves_the_citation_alone() -> None:
    blocks: list[Block | tuple[BlockKind, str]] = [
        (BlockKind.PARAGRAPH, "Noise matters.3 Then more."),
        (BlockKind.PARAGRAPH, _citing_all(3)),
        Block(BlockKind.FOOTNOTE, "3 Translated.", label="3"),
        (BlockKind.HEADING, "References"),
        *((BlockKind.PARAGRAPH, f"{n}. Doe, J. Study. 2020.") for n in (1, 2, 3)),
    ]
    document = make_document(
        blocks,
        tags={0: [(14, 15, "sup")]},
        sections=[Section("References", 1, 3, 7)],
        pages={2: 2, 3: 2, 4: 2, 5: 2, 6: 2},
    )
    assert _read_twice(document) == ("Noise matters. Then more.",) * 2


def test_superscript_citations_are_found_in_the_citations_steps_languages() -> None:
    assert set(CitationStep.languages) == CITATION_LANGUAGES


def test_superscript_citations_follow_the_citations_switch() -> None:
    document = _with_list([(BlockKind.PARAGRAPH, "Shown before.¹² Then more.")], 12)
    off = DEFAULT_SWITCHED_OFF | {Category.CITATIONS}
    assert _read_twice(document, EN, off) == ("Shown before.¹² Then more.",) * 2
    assert superscript_citations(document, StepContext("en", switched_off=off)) == {}
    assert superscript_citations(document, EN)[0] == [(13, 15)]


@pytest.mark.parametrize(
    ("entries", "count"),
    [
        (["[1] Doe, J. A study. 2020.", "[2] Roe, R. A study. 2021."], 2),
        (["1. Doe, J. A study. 2020.", "2) Roe, R. A study. 2021."], 2),
        (["1 Doe, J. A study. 2020.", "2 Roe, R. A study. 2021."], 2),
        # merged entries, a continued entry and a line that goes on with a number
        (["1. Doe, J. A study.\n2. Roe, R. Another.", "Phys. Rev. 5,\n2019, 5–9.", "3. Poe."], 3),
        (["1. Doe, J. A study.\n3. Roe, R. Another."], 0),  # a gap inside a block
        (["1. Doe, J. A study.", "3. Roe, R. Another."], 0),  # a gap between blocks
        (["2. Doe, J. A study.", "3. Roe, R. Another."], 0),  # not from 1
        (["Doe, J. (2020). A study.", "Roe, R. (2021). Another."], 0),
        (["1. Doe, J. A study.", "Roe, R. (2021). Another.", "1. Poe, E. Again."], 0),
    ],
)
def test_numbered_entries_count_a_list_numbered_from_one_without_a_gap(
    entries: list[str], count: int
) -> None:
    blocks = [(BlockKind.HEADING, "References"), *((BlockKind.PARAGRAPH, e) for e in entries)]
    document = make_document(blocks, sections=[Section("References", 1, 0, len(blocks))])
    assert numbered_entries(document, "en") == (count, frozenset(range(len(blocks))))


def test_a_markdown_numbered_list_counts_and_its_superscripts_go(tmp_path: Path) -> None:
    path = tmp_path / "note.md"
    path.write_text(
        # three places: the gate's floor (#1506)
        "# A note\n\nIt was shown before.² Then more<sup>3</sup>. Again.¹\n\n## References\n\n"
        "1. Doe, J. A first study. 2020.\n2. Roe, R. A second study. 2021.\n"
        "3. Poe, E. A third study. 2022.\n",
        encoding="utf-8",
    )
    document = build_document(extract_markdown(path))
    assert numbered_entries(document, "en")[0] == 3
    first = run_steps(document, EN, strict=True)
    assert render(first) == ["A note", "It was shown before. Then more. Again."]
    second = run_steps(rebuilt_from_script(document, first.script()), EN, strict=True)
    assert render(second) == render(first)


_SUPERSCRIPTS = st.sampled_from(
    ["¹", "¹²", "¹,³", "¹˒³", "²⁻⁴", "²–⁴", "¹⁴", "²⁺", "ˢᵗ", "³⁻¹", "¹,", "⁰", "¹²³⁴⁵", "¹, ²",
     "², ¹³"]
)  # fmt: skip
_PIECES = st.sampled_from(
    ["noise", "matters", "et al.", "x", "10", "cm", "(", ")", "=", "+", ".", ",", "“", "”",
     "Smith", "items", "5", "CI", "per", "Mpc", "rate", "lux", "log", "sin", "metres",
     "Carbon", "sigma", "and", ", "]
)  # fmt: skip
_RAISED_RUNS = st.sampled_from(
    ["1", "12", "1,3", "2–4", " 5", "3", "1-3,5", "2", " 12 ", "12 ", " 2", "1, 2", ", "]
)


@st.composite
def _superscript_texts(draw: st.DrawFn) -> tuple[str, list[tuple[int, int, str]]]:
    """A paragraph of words and superscripts, glued or spaced, some as raised runs."""
    text, tags = "", []
    for _ in range(draw(st.integers(1, 8))):
        if draw(st.booleans()):
            text += draw(st.sampled_from([" ", "", "\n"])) + draw(_PIECES)
        elif draw(st.booleans()):
            text += draw(_SUPERSCRIPTS)
        else:
            run = draw(_RAISED_RUNS)
            tags.append((len(text), len(text) + len(run), "sup"))
            text += run
    return text, tags


@given(
    _superscript_texts(),
    st.sampled_from([None, 0, 1, 4, 12]),
    st.sampled_from(["en", "de"]),
    st.booleans(),
    st.booleans(),
)
@example(("It was shown before.¹² Then", []), 12, "en", False, True)
# superscript digits joined by a comma to a raised run: one citation, which a second run, with
# no run tags, would cut after the comma (found by this property under the nightly profile)
@example((" noise¹,12", [(8, 10, "sup")]), 1, "en", False, True)
# a raised run that starts with a space is no part of the superscripts glued before it (found
# by this property under the nightly profile)
@example((" noise¹,³ 51111", [(9, 11, "sup"), (11, 15, "sup")]), 4, "en", False, False)
# ... nor is a raised comma and space that holds no digit
@example((" noise¹,³,  noise111", [(9, 11, "sup"), (17, 20, "sup")]), 4, "en", False, False)
# " x¹" and a raised "112" is the power "x hoch 1112", whose exponent a second run read as a
# year after "hoch", "x hoch 11 hundert 12" (found by this property under the nightly
# profile, #1897)
@example((" x¹112", [(3, 4, "sup"), (4, 6, "sup")]), None, "de", False, False)
# " x¹" and an x before a raised "1" is "x to the power of 1 x1", whose x a second run read as
# "times" after "to the power of 1" (found by this property under the nightly profile, #1906)
@example((" x¹ x1", [(5, 6, "sup")]), None, "en", False, False)
@example((" x¹1 x1", [(3, 4, "sup"), (6, 7, "sup")]), None, "en", False, False)
# ... and so is an x after the power's comma and digits, " x¹,1 x1", where a second run reads
# "1,1" as one number (found by this property under the nightly profile, #2145)
@example((" x¹,1 x1", [(4, 5, "sup"), (7, 8, "sup")]), None, "en", False, False)
# " = 10" and a raised "1" before an x is "= 10 to the power of 1x", whose x a second run read
# as "times" after "to the power of 1", not after the "=" before the power's base (found by
# the second-run property, #2073)
@example((" = 101x", [(5, 6, "sup")]), None, "en", False, False)
@example((" 51 x²⁺", [(2, 3, "sup")]), None, "en", False, False)
@example(("1 cm²⁺", [(0, 1, "sup")]), None, "en", False, False)
def test_superscript_citations_keep_the_contract_and_read_the_same_on_a_second_run(
    case: tuple[str, list[tuple[int, int, str]]],
    entries: int | None,
    language: str,
    noted: bool,
    backed: bool,
) -> None:
    """No crash, valid edit spans, nothing more to do on the step's own output, and the
    whole chain reading the same on a second run, with a numbered list or none, cited by
    superscript elsewhere or not, and with a note labelled 3 on the page or none."""
    text, tags = case
    assume(text.strip())
    blocks: list[Block | tuple[BlockKind, str]] = [(BlockKind.PARAGRAPH, text)]
    if noted:
        blocks.append(Block(BlockKind.FOOTNOTE, "3 A note.", label="3"))
    document = _with_list(blocks, entries, language, tags={0: tags}, backed=backed)
    check_text_step(STEP, [document], allow_ask=False)
    first, second = _read_twice(document, StepContext(language))
    assert first == second, (text, tags, first, second)


# ---- readings the mutation run found unpinned (#1098) ----------------------------------------
# Each case is read as today; a code change that some case would read differently survived
# the mutation run of `citations` before these cases.


def _read_as(text: str, language: str) -> str:
    """The citations step alone on one paragraph in `language`."""
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    lines = render(run_steps(document, StepContext(language), (STEP,), strict=True))
    return lines[0] if lines else ""


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # brackets after an interval form a run of their own (#2212): an aside pair after ","
        # goes whole (#624), and a needed one after "and" reads in one breath with its page
        ("CI [1, 3], [12] and [14] here.", "CI [1, 3], here."),
        ("CI [1, 3], [12] and [14, p. 5] here.", "CI [1, 3], here."),
        ("CI [1, 3] and [12] and [14, p. 5] here.",
         "CI [1, 3] and reference 12, and reference 14, page 5 here."),
        # a one-digit source with its page heads a list
        ("As shown in [1, p. 3], [4] and [5].",
         "As shown in reference 1, page 3, and references 4 and 5."),
        # a bracket that is the subject once the bracket before it goes makes its run the
        # subject, read whole; only the run's first reading takes the sentence's capital
        # (#1392)
        ("It holds. (Smith, 2019) [12] showed it.", "It holds. Smith, reference 12 showed it."),
        # a bracket glued to the bracket before it is no citation
        ("The CI [1, 3][12] holds.", "The CI [1, 3][12] holds."),
        ("Table [1][2] holds.", "Table [1][2] holds."),
        # a year bracket with no word before it, or after a label word with "'s", stays
        ("(2019)", "(2019)"),
        ("See Figure’s (2019) caption.", "See Figure’s (2019) caption."),
        # an acronym or a name with a soft hyphen before a year bracket names an author
        ("as WHO (2020) reports", "as WHO reports"),
        ("as Ft­t (1998) shows", "as Ft­t shows"),
        # a nest whose items white space, "and" and "or" join names every author (#415)
        ("((Smith, 2019) (Lee, 2018) and (Kim, 2017) or (Wu, 2016)) found it.",
         "Smith, Lee and Kim or Wu found it."),
        # removals side by side are one run: no separator is left hanging between them
        ("(the model; (Lee, 2018); Smith, 2020) is cited.", "(the model) is cited."),
        ("It holds ((527794, [12] (Smith, 2019)) (Lee, 2019), Kim, 2020) here.",
         "It holds here."),
        ("It is ((Smith, 2019) 2021) note that. ((Smith, 2019), Lee, 202(527794)0) here.",
         "It is note that. (Lee, 202(527794)0) here."),
        # a removal that would glue a digit to a number stays, the later ones still go
        ("A .(Smith, 2019)12.345 and (Lee, 2018) here.", "A .(Smith, 2019)12.345 and here."),
        # a bracket at the block's start that loses its first item keeps no join word
        ("(see (527794) and the model) holds.", "(see the model) holds."),
        # a bracket judged once its inner citations go: a range of two brackets, a list,
        # names before and after an inner citation (#271, #278, #372)
        ("It holds ((Smith, 2019), [1]–[3] 2021) here.", "It holds here."),
        ("(Smith 2019; Lee, [1], [2] 2018) is cited.", "Smith and Lee is cited."),
        ("(Jones (Lee, 2018) 2020; (Müller, 2019)) wrote it.", "Jones and Müller wrote it."),
        ("(Jones, (Shaw, 2019); [3] 2017) claims it.", "Jones and Shaw claims it."),
        ("((Smith, 2019) (Lee, 2017) Lee, 2020) note it.", "Smith and Lee note it."),
        ("It holds (Sims; [1] Kim 2017) here.", "It holds (Sims) here."),
        # authors: an acronym before a spaced comma, names joined by a comma, a lower-case
        # name after particles, a slashed pair of years one apart and more
        ("It holds (WHO , 2020) here.", "It holds here."),
        ("It holds (Smith, Lee 2019) here.", "It holds here."),
        ("It holds (van der berg, 2019) here.", "It holds (van der berg, 2019) here."),
        ("Smith (2017/2019) shows it.", "Smith shows it."),
    ],
)  # fmt: skip
def test_english_readings_the_mutation_run_found_unpinned(printed: str, said: str) -> None:
    assert _read_as(printed, "en") == said


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # a name a German text leads to: first names before it, after a name lead
        ("Das zeigen die Anna Maria Sophie Müller (2019) und andere.",
         "Das zeigen die Anna Maria Sophie Müller und andere."),
        ("Das zeigt wie Peter Müller (2019) schreibt.", "Das zeigt wie Peter Müller schreibt."),
        ("Ähnliches fanden Weber (2019) heraus.", "Ähnliches fanden Weber heraus."),
        ("wie Somm​er (2019) zeigt", "wie Somm​er zeigt"),
        # ... and not after an inflected word, a hyphen or a digit before its ending
        ("Das zeigte die x-te Müller (2019) so.", "Das zeigte die x-te Müller (2019) so."),
        ("Die Ausgabe 2e Müller (2019) zeigt das.", "Die Ausgabe 2e Müller (2019) zeigt das."),
        # a confidence interval named after a hyphen is no citation
        ("Das Wilson-Score-Konfidenzintervall [1; 3] gilt.",
         "Das Wilson-Score-Konfidenzintervall [1; 3] gilt."),
        ("Das 95-%-KI [2] gilt.", "Das 95-%-KI [2] gilt."),
        ("Das 95 %-KI [12] gilt.", "Das 95 %-KI [12] gilt."),
        # a separator an inner removal leaves before a year goes with the whole bracket
        ("Es gilt (Seitz, (vgl. Müller, 2019) & 2019; Jung, 2020) hier.", "Es gilt hier."),
        # inner brackets listed as items keep their names (#278, #372)
        ("((Smith (2019)) Jones, (Shaw, 2019) 2017) ist zitiert.", "Jones und Shaw ist zitiert."),
    ],
)  # fmt: skip
def test_german_readings_the_mutation_run_found_unpinned(printed: str, said: str) -> None:
    assert _read_as(printed, "de") == said


def test_a_citation_at_a_sentence_start_reads_past_a_footnote_mark_before_a_link() -> None:
    """Whether only links follow a removal is asked of the text with the mark (#341)."""
    text = "It held. (Jones, 2020)1. https://x.org. More."
    at = text.index("1.")
    document = make_document(
        [Block(BlockKind.PARAGRAPH, text), Block(BlockKind.FOOTNOTE, "1 A note.", label="1")],
        tags={0: [(at, at + 1, "sup")]},
    )
    assert render(run_steps(document, EN, strict=True)) == ["It held. More.", "Footnote 1. A note."]


def test_two_listed_keys_joined_by_and_are_both_read() -> None:
    assert read_with_keys("It holds [MH17] and [Fa14].") == "It holds references MH17 and Fa14."


# Texts on which a mutant of the run read differently, found by comparing each surviving
# mutant with the code on generated texts that run its line, then cut down (#1098). Many are
# not prose: each pins what a reading rule does at an edge. The comment names the mutants.
_SEARCHED = [
    # block 16
    ("en", "", "It holds a(27794)nd [5] here.", "It holds and reference 5 here."),
    # block 85
    ("de", "", "[(Maier, 2014)1] r", "Quelle 1 r"),
    # block 86
    ("en", "", "It holds and [((Shaw, 2019))5] here.", "It holds and reference 5 here."),
    # _visit 30
    ("en", "", "It holds [((Sims, 2019))see [3]] here.", "It holds [see] here."),
    # _lead_around_gone 11
    ("de", "", "Es gilt ((Müller, 2019)²) hier.", "Es gilt (²) hier."),
    # _lead_around_gone 25
    ("en", "", "It holds (see(Lee, 2018) [2]) here.", "It holds (seeLee, reference 2) here."),
    # _lead_around_gone 26
    (
        "en",
        "",
        "It holds (see (see(Shaw, 2019 https://x.org)2019)) here.",
        "It holds (see Shaw https://x.org) here.",
    ),
    # _clear_of_links 4
    ("en", "", "(Shaw, 2020); https://x.org\nN", "https://x.org N"),
    # _clear_of_links 11, 14, 15, 22, 23
    (
        "de",
        "",
        "Es gilt t(siehe https://x.org; [3] o hier.",
        "Es gilt t(siehe https://x.org; Quelle 3 o hier.",  # the subject after ";" (#2151)
    ),
    # _clear_of_links 33, _clear_of_links 49
    ("en", "", "[4]. https://x.org S", "https://x.org S"),
    # _clear_of_links 36
    ("en", "", "[4]. https://x.org 0", "https://x.org 0"),
    # _clear_of_links 37, _clear_of_links 39
    (
        "de",
        "",
        "Es gilt (Smith, 2019; https://x.org 8) hier.",
        "Es gilt ( https://x.org 8) hier.",
    ),
    # _clear_of_links 47, _clear_of_links 51
    ("en", "", "https://x.org (WHO,2020) https://x.org.", "https://x.org https://x.org."),
    # _clear_of_links 48
    ("en", "", "(see https://y.org)[2] https://x.org.", "(see https://y.org) https://x.org."),
    # _nest_gap 32
    ("en", "", "It holds (or(Shaw, 2019)) here.", "It holds (or) here."),
    # _nest_piece 10
    ("de", "", "Es gilt ((Shaw, 2019),¹Le 2020) hier.", "Es gilt (¹Le 2020) hier."),
    # _nest_piece 11
    (
        "en",
        "links",
        "It holds ((M(Smith(2019))r 2018);Stein 2020,) here.",
        "It holds (Stein 2020,) here.",
    ),
    # _nest_piece 48, _nest_piece 49
    ("en", "", "It holds (Shaw, 2019,[3]) here.", "It holds here."),
    # _around 25
    ("en", "", "(Shaw, 2019 https://x.org)https://y.org.", "https://x.orghttps://y.org"),
    # _is_name 1
    ("en", "", "It holds (́Sims 2019) here.", "It holds (́Sims 2019) here."),
    # _is_name 14
    ("en", "", "It holds Sh-(2019) here.", "It holds Sh-(2019) here."),
    # _is_name 34
    ("en", "", "(Sm 2018)(S 2020)", "(S 2020)"),
    # _is_name 35
    ("de", "", "Sc(2019)", "Sc"),
    # _is_name 36
    ("en", "", "It holds S(Shaw, 2019)(2019) here.", "It holds S(2019) here."),
    # _abbreviation_before 7
    ("en", "", "It holds ,[1], here.", "It holds , here."),
    # _abbreviation_before 10
    ("de", "characters", "Es gilt (v.(Maier, 2019); hier.", "Es gilt (v.; hier."),
    # _abbreviation_before 11
    ("de", "", "Es gilt (g.(Shaw, 2019); hier.", "Es gilt (g.; hier."),
    # _only_links_before 7, _only_links_before 10; with the links read, the bracket before
    # is no sentence of links only, so the citation takes no space after it (#1493); before
    # a lower-case word, after only a removed link, it is the subject (#2017)
    ("de", "", "(siehe https://x.org)(Müller, 2019) e", "(siehe https://x.org)Müller e"),
    ("de", "", "(siehe https://x.org)(Müller, 2019) E", "(siehe https://x.org)E"),
    ("de", "links", "(siehe https://x.org)(Müller, 2019) e", "(siehe https://x.org) e"),
    # _Cuts.read 1
    ("de", "", "(18026)https://y.org (Stein, 2019) n", "https://y.org Stein n"),
    ("de", "", "(18026)https://y.org (Stein, 2019) N", "https://y.org N"),
    # _Cuts.read 6
    ("de", "", "(18026A)http://(Mr 2019)", "http://(Mr 2019)"),
    # _Cuts.read 7
    ("de", "", "(27794)https://x.org (Meyer(2019)) i", "https://x.org Meyer i"),
    ("de", "", "(27794)https://x.org (Meyer(2019)) I", "https://x.org I"),
    # _Cuts.read 9
    ("de", "links", "Es gilt (18026)https://y.org hier.", "Es gilt https://y.org hier."),
    # _identifiers_looked_past 38
    (
        "de",
        "",
        "Es gilt t und(Müller, 2019)(18026)(Maier(2019)) sowie hier.",
        "Es gilt t und sowie hier.",
    ),
    # _statistics_openings 2
    ("en", "characters", "It holds C\xadI[1,8] [4] here.", "It holds C\xadI[1,8] here."),
    # _named 3
    ("en", "", "It holds (see and Dyer 2016) here.", "It holds here."),
    # _would_glue 5
    ("de", "", "(Lee, 2020)2", "2"),
    # _would_glue 6
    ("de", "characters", "1(Müller, 2019,S.4)1", "1(Müller, 2019,S.4)1"),
    # _only_items 15, _only_items 28
    ("de", "", "(o,(Sims, 2019)) i", "(o) i"),
    # _only_items 27
    ("en", "", "It holds in(r,(e.g. Lee 2018)) here.", "It holds in(r) here."),
    # _only_items 30
    ("de", "", "Es gilt vgl.(g,(Smith, 2019) 2019) hier.", "Es gilt vgl.(g, 2019) hier."),
    # _only_items 31
    ("en", "", "(e,(e.g. Lee 2018) 2018) a", "(e, 2018) a"),
    # _only_items 37
    ("en", "", "((Sims, 2019),2) i", "(2) i"),
    # _run_item 1
    ("de", "", "Es gilt (Meyer, 2019)[2] und (vgl. Meyer 2019) hier.", "Es gilt hier."),
    # _run_item 2
    ("de", "", "Es gilt [3][2],(siehe Maier 2019) hier.", "Es gilt hier."),
    # _runs_of_both_kinds 36
    ("de", "", "Es gilt (Meyer u.a. 2019),[3]() hier.", "Es gilt,() hier."),
    # _runs_of_both_kinds 40
    ("de", "", "Es gilt [3] und (Meyer, 2019)() hier.", "Es gilt und() hier."),
    # _runs_of_both_kinds 41
    ("de", "", "Es gilt [3],(Meyer, 2019)S[] hier.", "Es gilt S[] hier."),
    # _runs_of_both_kinds 42
    ("de", "", "Es gilt (Meyer, 2019),[2]() hier.", "Es gilt,() hier."),
    # _runs_of_both_kinds 49
    ("de", "", "Es gilt [2] und (Müller, 2019)[][] hier.", "Es gilt und[][] hier."),
    # _runs_of_both_kinds 56
    (
        "en",
        "",
        "It holds (see https://y.org)[2] s [1],(e.g. Lee 2018) here.",
        "It holds (see https://y.org) s here.",
    ),
    # _run_as_printed 11
    ("en", "", "It holds e[] [3] here.", "It holds e[] here."),
    # _sign_after 2, _sign_after 3
    ("de", "links", "(Smith, 2019 https://y.org) <", "https://y.org<"),
    # _sign_after 4
    ("de", "", "[1 https://z.org/2] 0", "https://z.org/20"),
    # _Read.of 13
    ("en", "", "It holds (e.g.[1]Lee 2018) here.", "It holds (e.g.reference 1Lee 2018) here."),
    # _merged 10
    (
        "de",
        "",
        "Es gilt (https://h.org (Lee, 2017)b.co/M) hier.",
        "Es gilthttps://h.orgb.co/M hier.",
    ),
    # _merged 11
    ("en", "", "[1](Smith, 2019.) (Smith et al. 2019)(27794):", ""),
    # _tidied 24
    ("en", "", "It holds . ,[3]. here.", "It holds . here."),
    # _tidied 55
    ("en", "", "It holds ,[5],(Lee, 2020(Smith, 2019)) here.", "It holds , here."),
    # _tidied 56
    ("en", "", "It holds ,(see [5]).(Shaw, 2019) here.", "It holds . here."),
    # _tidied 126
    ("de", "", "Es gilt bzw.[1](Meyer(2019)), hier.", "Es gilt bzw.Quelle 1, hier."),
    # _years_after_inner_names 52
    ("de", "", "([1]Müller(2019)) https://y.org", "https://y.org"),
    # _parts 15
    ("en", "", "It holds ((());Jung 2020) here.", "It holds ((())) here."),
    # _parts 44
    ("en", "", "It holds (;Lee 2018) here.", "It holds here."),
    # _with_space_around 21
    # ... and the bracket is the subject before a lower-case word (#2151)
    ("de", "", "(siehe z.B. Maier 2019); (vgl.(Meyer, 2019)2020)[2] I", "I"),
    ("de", "", "(siehe z.B. Maier 2019); (vgl.(Meyer, 2019)2020)[2] i", "Quelle 2 i"),
    # _with_space_around 29
    ("de", "", "(Meyer o.J.). h.org/d", "h.org/d"),
    # _with_space_around 32
    ("en", "", " (Shaw, 2019 https://x.org) 2", "https://x.org2"),
    # _with_space_around 36
    ("en", "", " (Shaw, 2019)", ""),
    # _with_space_around 37
    ("en", "", "(see https://y.org)[2] e", "(see https://y.org) Reference 2 e"),
    ("en", "", "(see https://y.org)[2] E", "(see https://y.org)E"),
    # _authors 1
    ("en", "", "It holds (Shaw and 2019) here.", "It holds (Shaw and 2019) here."),
    # _read_inside 4
    ("de", "", "Es gilt (\u200b27794 (Meyer, 2019)) hier.", "Es gilt (\u200b27794) hier."),
    # _read_inside 19
    ("de", "", "Es gilt (27794—[3]) hier.", "Es gilt (27794—) hier."),
    # _read_inside 20
    (
        "de",
        "",
        "Es gilt (Meyer, 2019;52779(Meyer, 2019,S.4)4) hier.",
        "Es gilt (52779(Meyer, 2019,S.4)4) hier.",
    ),
    # _read_inside 21
    (
        "en",
        "",
        "It holds  (52779((Sims, 2019))4) here.",
        "It holds (52779((Sims, 2019))4) here.",
    ),
    # _item_end 42 (a range glued to a number stays as printed whole, #1280; its first
    # bracket was removed before, the dash left behind)
    ("en", "", "It holds [1]–[3]2 here.", "It holds [1]–[3]2 here."),
    # _item_end 44 (as 42)
    ("en", "", "It holds [1]–[3]4 here.", "It holds [1]–[3]4 here."),
    # _starts_sentence 17
    ("en", "", "It holds .) (Shaw, 2019)( here.", "It holds .) ( here."),
    # _starts_sentence 18
    ("en", "", "It holds .) (WHO,2020) t here.", "It holds .) WHO t here."),
    # _starts_sentence 33
    ("en", "characters", "It holds (Ref. [1] s here.", "It holds (Ref. s here."),
    # _starts_sentence 34
    ("de", "", "Es gilt (g. (Shaw, 2019); hier.", "Es gilt (g.; hier."),
    # _shells 10, _shells 49, _shells 60
    ("en", "", "((Sm(Shaw(2019))2019) 2020) c", "c"),
    # _shells 27
    ("en", "links", " (Shaw, 2019)", ""),
    # _shells 62, _shells 64
    ("de", "", "((Si((Smith, 2019))2019) 2020) c", "c"),
    # _decide 11
    ("en", "", "It holds by((Shaw, 2019),Lee 2020)[3] here.", "It holds byShaw and Lee here."),
    # _decided 75
    ("en", "", "It holds n(Shaw, 2019.(27794)) here.", "It holds n here."),
    # _citation_left_hanging 43
    (
        "de",
        "characters",
        "Es gilt ((Shaw, 2019);:Jones 2020) hier.",
        "Es gilt ((Shaw, 2019);:Jones 2020) hier.",
    ),
    # _mixed 15
    ("en", "", "It holds (Shaw in press;0;Mead 2000,inter alia) here.", "It holds (0) here."),
    # _mixed 23
    ("en", "", "It holds (;Shaw 2020) here.", "It holds here."),
    # _mixed 31
    ("en", "", "It holds (Smith, 2019;2;2) here.", "It holds (2;2) here."),
    # _mixed 36
    ("en", "", "It holds (Shaw, 2019;Jones in press; a) here.", "It holds (a) here."),
    # _led_to_a_name 23
    (
        "de",
        "",
        "https://x.org [ 5 g d ] e Smith(2019)",
        "https://x.org [ 5 g d ] e Smith(2019)",
    ),
    # _cited_once_inner_citations_go 118
    ("en", "", "It holds (e [2]) here.", "It holds (e) here."),
    # _without 11
    ("de", "", "[(27794)2]", ""),
]


@pytest.mark.parametrize(("language", "off", "printed", "said"), _SEARCHED)
def test_readings_the_mutant_search_found(language: str, off: str, printed: str, said: str) -> None:
    switched_off = {"links": {Category.LINKS}, "characters": {Category.CHARACTERS}}.get(off, set())
    document = make_document([(BlockKind.PARAGRAPH, printed)], language)
    run = run_steps(document, StepContext(language), (STEP,), switched_off, strict=True)
    lines = render(run)
    assert (lines[0] if lines else "") == said


# ---- the job's whole language tag (#1495) ---------------------------------------------------


@pytest.mark.parametrize(
    ("tag", "said"),
    [("en-US", "5 meters"), ("en", "5 metres"), ("en-GB", "5 metres"), ("en-AU", "5 metres")],
)
def test_the_rules_know_the_unit_names_of_the_jobs_region(tag: str, said: str) -> None:
    # every unit name is lower case, so no bracket's reading shows it today: a second run of
    # an en-US job reads "5 meters (2019)", which is a measure before a year bracket (#1329)
    assert citations._Rules(tag)._after_a_measure(f"The rod was {said}")


@pytest.mark.parametrize(
    "text",
    [
        "Das zeigte (Müller u. a., 2019) schon.",
        "Das zeigte (vgl. Müller und Schmidt, 2019, S. 4) schon.",
        "Es wog 5 Kilogramm (2019) mehr.",
    ],
)
@pytest.mark.parametrize("tag", ["de-DE", "de-AT", "DE-at"])
def test_the_guess_reads_a_regional_german_tag_as_german(tag: str, text: str) -> None:
    assert citations.citation_removals(text, [], tag) == citations.citation_removals(text, [], "de")


def test_the_guess_finds_a_german_citation_under_a_regional_tag() -> None:
    assert citations.citation_removals("Das zeigte (Müller u. a., 2019) schon.", [], "de-DE") == [
        (10, 31)
    ]
    assert citations.citation_removals("Es wog 5 Kilogramm (2019) mehr.", [], "de-DE") == []


@pytest.mark.parametrize(
    "text",
    ["It was 5 meters (2019) long.", "It was 5 metres (2019) long.", "Smith (2019) showed it."],
)
@pytest.mark.parametrize("tag", ["en-US", "en-GB"])
def test_the_guess_reads_a_regional_english_tag_as_english(tag: str, text: str) -> None:
    assert citations.citation_removals(text, [], tag) == citations.citation_removals(text, [], "en")


@pytest.mark.parametrize(
    ("tag", "printed", "said"),
    [
        ("en-US", "The rod was 5 m (2019) long.", "The rod was 5 meters (2019) long."),
        ("en-GB", "The rod was 5 m (2019) long.", "The rod was 5 metres (2019) long."),
        ("en-US", "It held 2 L (Smith 2019) of water.", "It held 2 liters of water."),
        ("de", "Das zeigte (Müller u. a., 2019) schon.", "Das zeigte schon."),
        ("de-DE", "Das zeigte (Müller u. a., 2019) schon.", "Das zeigte schon."),
    ],
)
def test_a_regional_tag_reads_as_its_language_does_and_a_second_run_the_same(
    tag: str, printed: str, said: str
) -> None:
    document = make_document([(BlockKind.PARAGRAPH, printed)], tag)
    first = run_steps(document, StepContext(tag), strict=True)
    assert spoken_text(first.script()) == said
    again = run_steps(rebuilt_from_script(document, first.script()), StepContext(tag), strict=True)
    assert spoken_text(again.script()) == said


# ---- author-year citations in square brackets (#1307) -----------------------------------------

# parts each language's parser reads as a citation
_CITATION_PARTS = {
    "en": ["Smith, 2019", "Smith et al. 2019", "Smith and Jones 2019", "see Smith 2019, p. 4"],
    "de": [
        "Müller, 2019",
        "Müller u. a. 2018",
        "Müller und Schmidt 2019",
        "vgl. Müller 2019, S. 4",
    ],
}


@given(
    st.sampled_from(["It holds ", "As shown ", "It holds 3 > ", "This extends ", "", "Such as "]),
    st.lists(
        st.sampled_from(range(4)) | st.sampled_from(["Lee & Kim, 2020a", "WHO, 2020"]),
        min_size=1,
        max_size=3,
    ),
    st.sampled_from([" here.", ", it holds.", " 2 here.", " showed it.", ".", " [12] here."]),
    st.sampled_from(["en", "de"]),
)
def test_a_square_author_year_bracket_reads_as_its_round_twin_on_both_runs(
    before: str, picked: list[int | str], after: str, language: str
) -> None:
    """ACM prints "[Smith et al. 2019]" where APA prints "(Smith et al., 2019)": a square
    bracket whose every part is a citation reads as the round one does (#1307)."""
    parts = [_CITATION_PARTS[language][p] if isinstance(p, int) else p for p in picked]
    inside = "; ".join(parts)
    square = read_all(f"{before}[{inside}]{after}", language)
    assert square == read_all(f"{before}({inside}){after}", language)
    assert read_all(square, language) == square


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        # the soft hyphen split the line right before the citation: it goes too (#1407)
        ("en", "A­\n[1]", "A"),
        ("en", "So A­\n[1].", "So A."),
        ("en", "A­\n[1] more", "A more"),
        ("en", "sheet on age­\n[4]", "sheet on age"),
        ("en", "It holds­\n(Smith, 2019) here.", "It holds here."),
        ("en", "A­\n [1] more", "A more"),
        ("de", "Es gilt­\n[1] hier.", "Es gilt hier."),
        ("de", "Es gilt­\n(Müller, 2019) hier.", "Es gilt hier."),
        # away from a removed citation a soft hyphen keeps its rule
        ("en", "A­ [1]", "A"),
        ("en", "A­ [1] more", "A more"),
        ("en", "A­\nB", "AB"),
    ],
)
def test_a_soft_hyphen_at_a_line_end_before_a_removed_citation_reads_the_same_on_a_second_run(
    language: str, printed: str, said: str
) -> None:
    document = make_document([(BlockKind.PARAGRAPH, printed)], language)
    first, second = _read_twice(document, StepContext(language))
    assert first == said
    assert second == first


# ---- a run before "or" and a citation that cannot join it (#1900) ----------------------------


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        # read "See reference 1, or reference 3, page 4 for it." before: "[2]" went unheard
        (
            "en",
            "See [1], [2] or [3, p. 4] for it.",
            "See references 1 and 2 or reference 3, page 4 for it.",
        ),
        (
            "en",
            "See [1], [2], or [3, p. 4] for it.",
            "See references 1 and 2, or reference 3, page 4 for it.",
        ),
        # a run whose last bracket a number is glued to stays as printed whole, as "[2]2" does
        # (#2085 ruling; "references 1 and 2 or [3]1 kelvin" before, cut before "[3]1")
        ("en", "See [1], [2] or [3]1 K for it.", "See [1], [2] or [3]1 kelvin for it."),
        (
            "de",
            "Siehe [1], [2] oder [3, S. 4] dazu.",
            "Siehe Quellen 1 und 2 oder Quelle 3, Seite 4 dazu.",
        ),
        # unchanged: a bracket that joins, no citation, a name
        ("en", "See [1], [2] or [3] for it.", "See references 1, 2 or 3 for it."),
        ("en", "See [1], [2] or [a] for it.", "See references 1 and 2 or [a] for it."),
        ("en", "See [1], [2] or Lee for it.", "See references 1 and 2 or Lee for it."),
    ],
)
def test_a_run_before_or_and_a_citation_that_cannot_join_it_drops_no_reference(
    language: str, printed: str, said: str
) -> None:
    """The run reads whole, as before "or [a]" (#1508), and the bracket after "or" as it
    does alone (#1900 ruling)."""
    document = make_document([(BlockKind.PARAGRAPH, printed)], language)
    assert _read_twice(document, StepContext(language)) == (said, said)


@pytest.mark.parametrize("after", ["[3, p. 4]", "[3]1 K"])
@pytest.mark.parametrize(
    ("before", "end"), [("See ", " for it."), ("It holds ", " here."), ("As shown in ", ".")]
)
def test_a_run_before_or_reads_as_its_one_bracket_form(before: str, end: str, after: str) -> None:
    """ "[1], [2] or [3, p. 4]" reads as "[1, 2] or [3, p. 4]" does, aside or needed (#1900).
    An aside run with a page is decided as the same run without it (#2146 ruling): there the
    list of three goes whole, as "[1], [2] or [3]" does, and the pair is read whole, as "[1,
    2] or [3]" is."""
    runs = _read_twice(make_document([(BlockKind.PARAGRAPH, f"{before}[1], [2] or {after}{end}")]))
    bracket = _read_twice(make_document([(BlockKind.PARAGRAPH, f"{before}[1, 2] or {after}{end}")]))
    if before == "It holds " and after == "[3, p. 4]":
        assert runs == ("It holds here.",) * 2
        assert bracket == ("It holds references 1 and 2 or reference 3, page 4 here.",) * 2
        return
    if after == "[3]1 K":
        # glued to a number, each stays as printed whole, as "[2]2" does (#2085 ruling)
        assert runs == (f"{before}[1], [2] or [3]1 kelvin{end}",) * 2
        assert bracket == (f"{before}[1, 2] or [3]1 kelvin{end}",) * 2
        return
    assert runs == bracket


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # a key cannot join a run by "or" (#414, #622): the run before it reads whole
        (
            "See [MH17], [Fa14] or [Ho16] for it.",
            "See references MH17 and Fa14 or reference Ho16 for it.",
        ),
        ("See [1], [2] or [MH17] for it.", "See references 1 and 2 or reference MH17 for it."),
        (
            "See [MH17], [Fa14] or [3, p. 4] for it.",
            "See references MH17 and Fa14 or reference 3, page 4 for it.",
        ),
    ],
)
def test_a_run_before_or_and_a_key_drops_no_reference(printed: str, said: str) -> None:
    assert read_with_keys(printed) == said
    assert read_with_keys(said) == said


# ---- a bracket that holds a list in a run joined by "or" (#2086) -----------------------------


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # read "references 5, 1 or 2" before: the "or" joined the wrong sources
        ("See [5] or [1, 2].", "See references 5 or 1 and 2."),
        ("It holds [5] or [1, 2] here.", "It holds references 5 or 1 and 2 here."),
        ("See [5] or [1]–[3, 4].", "See references 5 or 1 to 3 and 4."),
        ("See [1, 2] or [5].", "See references 1 and 2 or 5."),
        ("See [1, 2, 3] or [4].", "See references 1, 2 and 3 or 4."),
        ("See [1,2] or [5].", "See references 1 and 2 or 5."),
        ("See [1; 2] or [5].", "See references 1 and 2 or 5."),
        ("As shown in [1, 2] or [5].", "As shown in references 1 and 2 or 5."),
        ("See [1, 2] or [3] and [4].", "See references 1 and 2 or 3 and 4."),
        # "and/or" joins as "or" does (#2139)
        ("See [1, 2] and/or [5].", "See references 1 and 2 and/or 5."),
        # a comma after a bracket's list does not close it, a printed "and" does
        ("See [1, 2], [3] or [4].", "See references 1 and 2, 3 or 4."),
        ("See [1], [2, 3] or [4].", "See references 1, 2 and 3 or 4."),
        ("See [5] or [1, 2] and [7].", "See references 5 or 1, 2 and 7."),
        ("See [1, 2] and [3] or [4].", "See references 1, 2 and 3 or 4."),
        # unchanged: single brackets, "and" alone, a page, the mixed runs of #1255
        ("See [1], [2] or [3].", "See references 1, 2 or 3."),
        ("See [1, 2] and [3, 4].", "See references 1, 2, 3 and 4."),
        ("See [1, 2] or [3, p. 4].", "See references 1 and 2 or reference 3, page 4."),
        ("See [1], [2] and [3] or [4].", "See references 1, 2 and 3 or 4."),
        ("See [1–3] or [5].", "See references 1 to 3 or 5."),
    ],
)
def test_a_bracket_that_holds_a_list_in_an_or_run_keeps_the_or_where_it_is_printed(
    printed: str, said: str
) -> None:
    """In a run joined by "or" each join word stands where it is printed, and a bracket's own
    list closes with "and", as in a run that mixes "and" and "or" (#1255, #1900; ruling of 8
    Dec 2026, #2086)."""
    document = make_document([(BlockKind.PARAGRAPH, printed)])
    assert _read_twice(document) == (said, said)


# ---- a sentence end after an abbreviation read in words, a separator and a citation (#2167) ---


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        # read "beziehungsweise ⇐B B" before, and a second run read the arrow with a left
        # operand ("folgt aus"): the removal took the sentence's full stop
        ("de", "bzw.; (Müller 2019) (Smith, 2019). ⇐B B", "beziehungsweise. ⇐B B"),
        ("de", "Äpfel usw.; (Smith, 2019). ⇐B B", "Äpfel und so weiter. ⇐B B"),
        ("de", "Obst usw., [3]. ⇐B B", "Obst und so weiter. ⇐B B"),
        ("de", "Äpfel usw.; (Smith, 2019). Dann B", "Äpfel und so weiter. Dann B"),
        ("en", "i.e.; (Smith, 2019). ⇐B B", "that is. ⇐B B"),
        # an abbreviation read in words without the arrow: "for example Then B" before
        ("en", "Fruit, e.g.; (Smith, 2019). Then B", "Fruit, for example. Then B"),
        ("de", "Obst z.B.; (Smith, 2019). Dann B", "Obst zum Beispiel. Dann B"),
        ("de", "Obst usw.; (Smith, 2019)! Dann B", "Obst und so weiter! Dann B"),
        ("en", "It works, e.g., (see also [48, 135]).", "It works, for example."),
        # unchanged: no separator, no abbreviation, one heard with its full stop, a needed
        # citation
        ("de", "Äpfel usw. (Smith, 2019). ⇐B B", "Äpfel und so weiter. ⇐B B"),
        ("de", "Wort; (Smith, 2019). ⇐B B", "Wort. ⇐B B"),
        ("en", "apples, pears etc.; [1]. Then B", "apples, pears etc. Then B"),
        ("en", "Fruit, e.g., [3]. Then B", "Fruit, for example, reference 3. Then B"),
    ],
)
def test_a_citation_after_an_abbreviation_read_in_words_and_a_separator_keeps_the_sentence_end(
    language: str, printed: str, said: str
) -> None:
    """Where the abbreviations step reads the full stop with its abbreviation, the removal
    leaves the sentence its own full stop, as #227 does without the separator."""
    document = make_document([(BlockKind.PARAGRAPH, printed)], language)
    assert _read_twice(document, StepContext(language)) == (said, said)


# ---- a sentence end after an abbreviation heard as printed (#2358) ---------------------------


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # read "e.g.." before: the step kept the sentence's full stop for the abbreviations
        # step to read "e.g." with its own (#2167), and that step's edits are not applied
        ("We used it, e.g., (see also [48, 135]).", "We used it, e.g."),
        ("Noise [12]. e.g., (see also [48, 135]).", "Noise. e.g."),
        ("[12]. [12]. e.g., (see also [48, 135]).", "e.g."),
    ],
)
def test_the_step_alone_with_abbreviations_off_leaves_one_full_stop_after_an_abbreviation(
    printed: str, said: str
) -> None:
    document = make_document([(BlockKind.PARAGRAPH, printed)])
    off = {Category.ABBREVIATIONS}
    assert render(run_steps(document, EN, (STEP,), switched_off=off, strict=True)) == [said]


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        # read with a doubled full stop before ("It works, e.g..", "Siehe Kap.. Dann")
        ("en", "It works, e.g., (see also [48, 135]).", "It works, e.g."),
        ("en", "It works, e.g., (see also [48, 135]). Then more.", "It works, e.g. Then more."),
        ("en", "Fruit, e.g.; (Smith, 2019). Then B", "Fruit, e.g. Then B"),
        ("de", "Äpfel usw.; (Smith, 2019). Dann B", "Äpfel usw. Dann B"),
        ("de", "Siehe Kap. (Müller, 2019). Dann mehr.", "Siehe Kap. Dann mehr."),
        # unchanged: an abbreviation heard with its full stop either way, a needed citation
        ("en", "apples, pears etc.; [1]. Then B", "apples, pears etc. Then B"),
        ("en", "Fruit, e.g., [3]. Then B", "Fruit, e.g., reference 3. Then B"),
    ],
)
def test_with_abbreviations_off_a_removed_citation_after_an_abbreviation_leaves_one_full_stop(
    language: str, printed: str, said: str
) -> None:
    """With the Abbreviations category off an abbreviation is heard as printed, its full stop
    with it: that full stop ends the sentence, as after "etc." (#2358)."""
    document = make_document([(BlockKind.PARAGRAPH, printed)], language)
    off = DEFAULT_SWITCHED_OFF | {Category.ABBREVIATIONS}
    assert _read_twice(document, StepContext(language), off) == (said, said)
