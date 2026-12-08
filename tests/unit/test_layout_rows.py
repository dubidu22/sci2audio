"""The rules about rows that know nothing of figures (#1548, #1549): asked of rows built
by hand, without building a document. Rows are 10 point lines in the left column of the
two-column page of `test_layout`."""

import pytest
from test_layout import GUTTER, LEFT, MIDDLE
from test_layout_paragraphs import _row

from sci2audio.layout.rows import (
    Row,
    abbreviation_end,
    ends,
    hyphen_end,
    row_rules,
    sentence_end,
)
from sci2audio.layout.settings import LayoutSettings

PITCH = 14.0
LEFT_END = MIDDLE - GUTTER / 2
LEFT_COLUMN = (LEFT, LEFT_END)


def _full(name: str, k: int) -> Row:
    """The column's `k`th row from y 100, filling it from edge to edge."""
    return _row(f"{name}, a line of running text", LEFT, 100 + PITCH * k, LEFT_END, LEFT_COLUMN, 1)


# The rules as one value


def test_rows_in_one_style_go_on_and_a_short_row_ending_a_sentence_ends_them() -> None:
    rows = [_full("a", k) for k in range(3)]
    short = _row("and here it ends.", LEFT, 100 + 3 * PITCH, LEFT + 100, LEFT_COLUMN, 1)
    after = _full("b", 4)
    rules = row_rules([*rows, short, after], LayoutSettings())
    assert rules.runs_on(rows[0])
    assert not rules.runs_on(short)
    assert rules.stacked(rows[0], rows[1])
    assert rules.continues(rows[:2], rows[2])
    assert rules.continues(rows, short)
    assert not rules.continues([*rows, short], after)


def test_the_rows_read_on_either_side_of_skipped_rows_are_each_other_s_neighbours() -> None:
    """A figure's labels read into its block are not read among the rows: an indent or a
    short row is judged against the rows read around them (#932)."""
    before, label, after = _full("a", 0), _full("label", 1), _full("b", 2)
    rules = row_rules([before, label, after], LayoutSettings())
    skipping = rules.skipping({id(label)})
    assert rules.later[id(before)] is label
    assert rules.earlier[id(after)] is label
    assert skipping.later[id(before)] is after
    assert skipping.earlier[id(after)] is before
    assert id(label) not in skipping.earlier
    assert id(label) not in skipping.later


def test_the_rules_are_told_apart_by_identity() -> None:
    """The rules hold dicts (the rows read before and after each row), so a hash over their
    fields would fail: each is one document's value, told apart by identity."""
    rows = [_full("a", k) for k in range(2)]
    rules = row_rules(rows, LayoutSettings())
    assert len({rules, rules, rules.skipping(set())}) == 2
    assert rules != row_rules(rows, LayoutSettings())


# Sentence ends for a figure between two columns (#945, #958)


@pytest.mark.parametrize(
    "end", ["so endet es.\u201c", "so endet es.\u00bb", "so endet es.\u00ab", "it ends.\u201d"]
)
def test_a_full_stop_before_a_closing_quote_or_guillemet_ends_a_sentence(end: str) -> None:
    """#958: German closing quotes and guillemets after a full stop end a sentence, for the
    figure in a gutter (`sentence_end`) as for a paragraph that might go on (`ends`)."""
    row = _row(end, LEFT, 100, LEFT_END, LEFT_COLUMN, 1)
    assert sentence_end(row)
    assert ends(row)


@pytest.mark.parametrize(
    "end",
    [
        "Werte wie z. B.",
        "Werte wie z.B.",
        "Werte, d. h.",
        "Werte u. a.",
        "Werte in Abb.",
        "am 3.",
        "Smith et al.",
        "values, e.g.",
        "values, i.e.",
        "values in Fig.",
        "Werte (vgl. Abb.",
    ],
)
def test_an_abbreviation_ends_no_sentence_before_a_figure_in_a_gutter(end: str) -> None:
    """#945: a line ending in a common abbreviation or a number with a full stop does not end
    a sentence for the figure in a gutter; words ending one still do."""
    assert not sentence_end(_row(end, LEFT, 100, LEFT_END, LEFT_COLUMN, 1))


@pytest.mark.parametrize(
    "end", ["it ends.", "es endet.\u201c", "values (Fig. 3).", "in 2023 a.", "Ende!"]
)
def test_a_word_before_a_full_stop_ends_a_sentence_before_a_figure_in_a_gutter(end: str) -> None:
    assert sentence_end(_row(end, LEFT, 100, LEFT_END, LEFT_COLUMN, 1))


@pytest.mark.parametrize(
    ("end", "abbreviated"),
    [
        ("Werte wie z. B.", True),
        ("Smith et al.", True),
        ("values in Fig.", True),
        ("Werte (vgl. Abb.)", True),
        ("collected in 2019.", False),
        ("am 3.", False),
        ("it ends.", False),
        ("Ende:", False),
    ],
)
def test_only_a_word_s_abbreviation_ends_no_sentence_for_a_paragraph_that_might_go_on(
    end: str, abbreviated: bool
) -> None:
    """#2060: a paragraph whose last line ends in a common abbreviation runs on across a
    figure's column break; a number's full stop, which ends no sentence for the figure in a
    gutter (`sentence_end`), still ends the paragraph there, as a sentence often ends in a
    number ("line 9.")."""
    row = _row(end, LEFT, 100, LEFT_END, LEFT_COLUMN, 1)
    assert abbreviation_end(row) is abbreviated


# Words, compounds and ranges broken over a line's end (#61, #966, #1044)


@pytest.mark.parametrize(
    "end",
    [
        "the measure-",
        "the measure\u2010",
        "the measure\u00ad",
        "die \u201eBio\u201c-",
        "(Fig. 2)-",
        "[12]-",
        "cases from 1990\u2013",
        "Nord\u2013",
        "the measure-  ",
    ],
)
def test_a_hyphen_or_an_en_dash_after_any_character_ends_a_word_broken_over_the_line(
    end: str,
) -> None:
    """A row ending in a hyphen (U+2010, a soft hyphen) or an en dash right after any
    character breaks a word, a compound or a range over its end: a figure waits for its
    paragraph, and no column read between them cuts it."""
    assert hyphen_end(_row(end, LEFT, 100, LEFT_END, LEFT_COLUMN, 1))


@pytest.mark.parametrize("end", ["words -", "words \u2013", "-", "the measure", "words \u2014"])
def test_a_dash_after_a_space_or_alone_or_an_em_dash_breaks_no_word(end: str) -> None:
    """A dash after white space stands between words, and an em dash is no hyphen."""
    assert not hyphen_end(_row(end, LEFT, 100, LEFT_END, LEFT_COLUMN, 1))
