# ruff: noqa: RUF001  (dashes and spaces are meant as papers print them)
"""Where the text refers to an item it shows (#2472, #2338): the matcher, from text alone.

Each case is a text and the items it names, as (kind, number as printed), in text order.
"""

from __future__ import annotations

import time

import pytest

from sci2audio.core import Block, BlockKind
from sci2audio.testing.documents import make_document
from sci2audio.web.item_references import named_items, references

FOUND: dict[str, list[tuple[str, str]]] = {
    # decision 1: a label word and a number, any white space between, none after a full
    # stop or before a bracket, case does not matter
    "as Figure 3 shows": [("figure", "3")],
    "in Figures 3": [("figure", "3")],
    "see Fig. 3": [("figure", "3")],
    "see Figs. 3": [("figure", "3")],
    "see Fig 3": [("figure", "3")],
    "see Figs 3": [("figure", "3")],
    "wie Abbildung 3 zeigt": [("figure", "3")],
    "in den Abbildungen 3": [("figure", "3")],
    "wie Abb. 3 zeigt": [("figure", "3")],
    "in Table 2": [("table", "2")],
    "in Tables 2": [("table", "2")],
    "in Tab. 2": [("table", "2")],
    "in Tabs. 2": [("table", "2")],
    "in Tabelle 2": [("table", "2")],
    "in den Tabellen 2": [("table", "2")],
    "Algorithm 1 runs": [("algorithm", "1")],
    "Algorithms 1 run": [("algorithm", "1")],
    "Alg. 1 runs": [("algorithm", "1")],
    "Algs. 1 run": [("algorithm", "1")],
    "Algorithmus 1": [("algorithm", "1")],
    "die Algorithmen 1": [("algorithm", "1")],
    "Listing 2 prints": [("listing", "2")],
    "Listings 2 print": [("listing", "2")],
    "Quelltext 2 gibt aus": [("listing", "2")],
    "die Quelltexte 2": [("listing", "2")],
    "by Equation 4": [("formula", "4")],
    "Equations 4": [("formula", "4")],
    "Eq. 4": [("formula", "4")],
    "Eqs. 4": [("formula", "4")],
    "Eqn. 4": [("formula", "4")],
    "Eqns. 4": [("formula", "4")],
    "Formula 4": [("formula", "4")],
    "Formulas 4": [("formula", "4")],
    "Formulae 4": [("formula", "4")],
    "nach Gleichung 4": [("formula", "4")],
    "die Gleichungen 4": [("formula", "4")],
    "nach Gl. (4)": [("formula", "4")],
    "die Gln. 4": [("formula", "4")],
    "die Formel 4": [("formula", "4")],
    "die Formeln 4": [("formula", "4")],
    "FIGURE 3 and TABLE 2": [("figure", "3"), ("table", "2")],
    "see fig. 3": [("figure", "3")],
    "Fig.3": [("figure", "3")],
    "by eq.(1)": [("formula", "1")],
    "see Figure (3)": [("figure", "3")],
    "Figure\n3": [("figure", "3")],
    "Fig. 3": [("figure", "3")],
    "Fig.  3": [("figure", "3")],
    # decision 2: a label word cut at a line end, also with a soft hyphen
    "in Ta-\nble 1": [("table", "1")],
    "in ta-\nbles 1 and 2": [("table", "1"), ("table", "2")],
    "in Abbil-\ndung 3": [("figure", "3")],
    "in Ta­ble 1": [("table", "1")],
    "in Ta­\nble 1": [("table", "1")],
    # decision 3: a Roman number in capitals after a capitalised word
    "in Table II": [("table", "II")],
    # decision 4: a part names its item; the exact label is tried first when resolving
    "Fig. 3a": [("figure", "3a")],
    "Fig. 3(b)": [("figure", "3")],
    "Fig. 3a-c": [("figure", "3a")],
    "Fig. 3a,b": [("figure", "3a")],
    "Eq. (16a)": [("formula", "16a")],
    # decision 5: lists and ranges name each item
    "Tables 2 and 3": [("table", "2"), ("table", "3")],
    "Figures 2, 3 and 5": [("figure", "2"), ("figure", "3"), ("figure", "5")],
    "Figures 2, 3, and 5": [("figure", "2"), ("figure", "3"), ("figure", "5")],
    "figures 2 through 6": [("figure", str(n)) for n in range(2, 7)],
    "Eq. (18)-(21)": [("formula", str(n)) for n in range(18, 22)],
    "Eqs. (6) and (7)": [("formula", "6"), ("formula", "7")],
    "Fig. 3a,b and 4": [("figure", "3a"), ("figure", "4")],
    "Abb. 3 und 4": [("figure", "3"), ("figure", "4")],
    "Abbildungen 2 bis 4": [("figure", "2"), ("figure", "3"), ("figure", "4")],
    "Tab. 2 bzw. 3": [("table", "2"), ("table", "3")],
    "In Table 2, 14 systems": [("table", "2")],
    "Eqs. (16a)-(16c)": [("formula", "16a"), ("formula", "16c")],
    "Eq. (6), (7) and (8)": [("formula", "6"), ("formula", "7"), ("formula", "8")],
    # decision 6: a formula's number alone in brackets after a cue word
    "By (1) we have": [("formula", "1")],
    "Problem (1) is hard": [("formula", "1")],
    "from (2) and (3)": [("formula", "2"), ("formula", "3")],
    "nach (4) gilt": [("formula", "4")],
    "gemäß (4) gilt": [("formula", "4")],
    "substituting into (5)": [("formula", "5")],
    # decision 8: the document's own appendix and sections
    "Table 4 in the Appendix": [("table", "4")],
    "Abb. 3 im Anhang": [("figure", "3")],
    "Figure 3 in Section 2": [("figure", "3")],
    # more of the acceptance criteria
    "(see Fig. 3a)": [("figure", "3a")],
    "Fig.3, left": [("figure", "3")],
    "Fig 3": [("figure", "3")],
    "fig. 3(b), panel": [("figure", "3")],
    "Figure 3. Then": [("figure", "3")],
    "Equation (A.3)": [("formula", "A.3")],
    "Figure 3 and Table 2": [("figure", "3"), ("table", "2")],
    "Gleichungen (4) und (5)": [("formula", "4"), ("formula", "5")],
    "Tabellen 1, 2 und 3": [("table", "1"), ("table", "2"), ("table", "3")],
    "Figure 3 and Supplementary Fig. 4": [("figure", "3")],
}

NOT_FOUND = [
    # decision 7: another work's item
    "Figure 3 of [12]",
    "Fig. 2 in Smith et al. (2019)",
    "Abbildung 3 aus Müller (2019)",
    "[12, Fig. 3]",
    "(Smith 2020, Fig. 3)",
    "their Figure 2",
    "ihre Abb. 2",
    # decision 8: a supplement's item
    "Supplementary Figure 3",
    "Supplemental Table 2",
    "Suppl. Fig. 3",
    "Supporting Figure 1",
    "Extended Data Fig. 2",
    "Fig. 3 in the supplementary material",
    "Table 2 of the online supplement",
    "Figure 2 in the Supporting Information",
    "Ergänzende Abbildung 2",
    # no label word, a short form without its full stop, words that are no label
    "press tab 3 times",
    "configure 3 servers",
    "the tables. I was",
    "in the table I built",
    "Figure3 is a name",
    "Assumption 4.2(2)",
    "O(1)",
    "Biometrika 111 (1): 71",
    "by (1) reading and (2) writing",
    "the table below",
    "an eq 3 here",
]


@pytest.mark.parametrize("text", list(FOUND))
def test_a_reference_names_its_items(text: str) -> None:
    assert [(r.kind, r.number) for r in references(text)] == FOUND[text]


@pytest.mark.parametrize("text", NOT_FOUND)
def test_no_reference_is_found_where_none_names_an_item_of_this_document(text: str) -> None:
    assert references(text) == []


def test_a_reference_spans_its_label_word_and_its_list() -> None:
    text = "As Figures 2 and 3 show, it works."
    found = references(text)
    assert {text[r.start : r.end] for r in found} == {"Figures 2 and 3"}
    text = "it follows from (2) and (3)."
    assert {text[r.start : r.end] for r in references(text)} == {"(2) and (3)"}


def test_a_range_that_does_not_rise_by_at_most_30_names_its_first_number() -> None:
    assert [r.number for r in references("Table 2-2019")] == ["2"]
    assert [r.number for r in references("Figures 5-3")] == ["5"]


def test_the_matcher_is_fast_on_a_long_text() -> None:
    """The Listen page reads every paragraph when it is drawn: a text as long as the
    longest sample (182,000 characters, 20 ms in the prototype), with references and near
    misses in every paragraph, takes well under a second."""
    paragraph = (
        "The time traveller showed us the table I built and the figure of it in O(1) steps, "
        "and we sat in the tables. I was there. "
        * 20
        + "As Figure 3 shows, by (1) we have it, and Table 2-4 and Eqs. (6)-(9) agree. "
    )
    text = paragraph * 100
    began = time.perf_counter()
    assert len(references(text)) == 100 * 9
    # clock-bound: a pattern that backtracks would take seconds here; 36 ms measured
    assert time.perf_counter() - began < 1.0
    assert len(text) > 182_000


# ---- the items a document's read text names -------------------------------------------------


def item_document() -> list[Block]:
    return [
        Block(BlockKind.HEADING, "1 One"),
        Block(BlockKind.FIGURE, "A chart"),  # 1
        Block(BlockKind.CAPTION, "Figure 3: A chart.", describes=1, label="Figure 3"),
        Block(BlockKind.FORMULA, "x = y (16a)", label="16a"),  # 3
        Block(BlockKind.FORMULA, "x = z (4)", label="4"),  # 4
        Block(BlockKind.TABLE, "a b\n1 2"),  # 5
        Block(BlockKind.CAPTION, "TABLE II\nResults", describes=5, label="TABLE II"),
        Block(BlockKind.FIGURE, "steps"),  # 7: two algorithms and a figure
        Block(BlockKind.CAPTION, "Algorithm 1 Parse", describes=7, label="Algorithm 1"),
        Block(BlockKind.CAPTION, "Algorithm 2 Merge", describes=7, label="Algorithm 2"),
        Block(BlockKind.CAPTION, "Figure 1: Both.", describes=7, label="Figure 1"),
    ]


def named(*texts: str, kind: str = "paragraph") -> list[tuple[str, tuple[int, ...]]]:
    document = make_document([*item_document(), *((kind, text) for text in texts)])
    return [
        (document.blocks[n.block].text[n.start : n.end], n.items) for n in named_items(document)
    ]


def test_a_reference_names_the_blocks_printing_its_label() -> None:
    assert named("As Figure 3 shows.") == [("Figure 3", (1,))]
    assert named("By Eq. (16a) and Eq. (4).") == [("Eq. (16a)", (3,)), ("Eq. (4)", (4,))]
    assert named("By (4) it holds.") == [("(4)", (4,))]


def test_a_part_names_its_item_and_an_unknown_number_names_nothing() -> None:
    assert named("See Fig. 3a and Fig. 3(b).") == [("Fig. 3a", (1,)), ("Fig. 3(b)", (1,))]
    assert named("Eq. (16b) and Figure 9 and Table 2.") == []


def test_a_roman_number_names_only_a_label_printed_in_roman() -> None:
    assert named("In Table II, all of it.") == [("Table II", (5,))]
    assert named("In Table 2, all of it.") == []


def test_an_item_with_three_captions_is_found_by_each_label() -> None:
    assert named("Algorithm 1, Algorithm 2 and Figure 1.") == [
        ("Algorithm 1", (7,)),
        ("Algorithm 2", (7,)),
        ("Figure 1", (7,)),
    ]


@pytest.mark.parametrize("kind", ["caption", "footnote", "furniture", "figure", "formula"])
def test_captions_footnotes_furniture_and_items_are_not_read_for_references(kind: str) -> None:
    assert named("As Figure 3 shows.", kind=kind) == []


@pytest.mark.parametrize("kind", ["heading", "list_item"])
def test_headings_and_list_items_are_read_for_references(kind: str) -> None:
    assert named("As Figure 3 shows.", kind=kind) == [("Figure 3", (1,))]


def test_every_block_printing_a_label_is_named_in_reading_order() -> None:
    """A book that numbers anew in each chapter: the view picks among them (decision 12)."""
    document = make_document(
        [
            ("figure", "one"),
            Block(BlockKind.CAPTION, "Figure 1: One.", describes=0, label="Figure 1"),
            ("figure", "two"),
            Block(BlockKind.CAPTION, "Figure 1: Two.", describes=2, label="Figure 1"),
            ("paragraph", "As Figure 1 shows."),
        ]
    )
    assert [n.items for n in named_items(document)] == [(0, 2)]
