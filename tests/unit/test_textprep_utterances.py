"""The utterance cutter: sentences, the fallback cut for long ones, spans (#63, D-98, Q4)."""

import os
import random
import re
from bisect import bisect_right
from functools import cache
from itertools import pairwise
from pathlib import Path

import pytest
from core_strategies import documents, edits_on, overlaps, spans_in
from hypothesis import example, given
from hypothesis import strategies as st
from linear_time import assert_linear

from sci2audio.core import (
    Block,
    BlockKind,
    Document,
    Edit,
    EditKind,
    ScriptPiece,
    Span,
    apply_edits,
)
from sci2audio.extraction import extract_pdf
from sci2audio.layout import build_document
from sci2audio.testing import make_document
from sci2audio.testing.documents import rebuilt_from_script
from sci2audio.textprep import (
    ABBREVIATIONS,
    DEFAULT_MAX_CHARS,
    StepContext,
    Utterance,
    cut_utterances,
    run_steps,
    spoken_text,
    unspoken,
)
from sci2audio.textprep.utterances import (
    _BEFORE_NUMBERS,
    _PAIRS_DE,
    _PAIRS_EN,
    MIN_PIECE,
    _counts,
    _cut_point,
    _joined,
    _rank,
    _readings,
)
from sci2audio.textprep.wordlists import clause_openers, parse_clause_openers


def cut(text: str, max_chars: int = DEFAULT_MAX_CHARS, language: str = "en") -> list[str]:
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    return [
        u.text for u in cut_utterances(document, apply_edits(document, []), language, max_chars)
    ]


def only_unspoken_left_out(said: list[str], spoken: str) -> bool:
    """True if the utterances, in order and each whole, are the spoken text with only gaps of
    nothing to say between, before and after them (#652): white space aside, every stretch
    the cutter left out is `unspoken`, and nothing else moved, changed or went missing."""
    target = re.sub(r"\s", "", spoken)
    end = len(target)
    # speakable[i]: where the first character at or after i with something to say stands
    speakable = [end] * (end + 1)
    for i in range(end - 1, -1, -1):
        speakable[i] = speakable[i + 1] if unspoken(target[i]) else i
    reached = {0}  # where the text matched so far may end
    for part in (re.sub(r"\s", "", text) for text in said):
        reached = {
            j + len(part)
            for i in reached
            for j in range(i, speakable[i] + 1)  # a gap from i to j says nothing
            if target.startswith(part, j)
        }
        if not reached:
            return False
    return any(speakable[i] == end for i in reached)


@pytest.mark.parametrize(
    ("text", "sentences"),
    [
        ("One. Two? Three! Four", ["One.", "Two?", "Three!", "Four"]),
        ("Line one\nends here. Next\tline.", ["Line one ends here.", "Next line."]),
        ('He said "Stop." Then left.', ['He said "Stop."', "Then left."]),
        ("It was (as shown.) Then more.", ["It was (as shown.)", "Then more."]),
        ("Results. 25 cases followed.", ["Results.", "25 cases followed."]),
        ("Seen. (Later) more.", ["Seen.", "(Later) more."]),
        ("Not a cut. lower case goes on.", ["Not a cut. lower case goes on."]),
        ("The value p < .05 held. Next.", ["The value p < .05 held.", "Next."]),
        ("Values 1.5 and 2.25 hold.", ["Values 1.5 and 2.25 hold."]),
        ("1 Introduction", ["1 Introduction"]),
        ("Wait... More text.", ["Wait...", "More text."]),
        ("", []),
        (" \n\t ", []),
    ],
)
def test_sentences_end_at_full_stops_before_a_new_sentence(text: str, sentences: list[str]) -> None:
    assert cut(text) == sentences


@pytest.mark.parametrize(
    "abbreviation",
    ["Fig.", "Figs.", "Eq.", "Sec.", "Tab.", "et al.", "e.g.", "i.e.", "cf.", "vs.", "Dr.",
     "Prof.", "approx.", "Approx.", "resp.", "ca.", "incl.", "(Fig.", "(e.g."],
)  # fmt: skip
def test_no_sentence_ends_after_an_abbreviation(abbreviation: str) -> None:
    text = f"As shown {abbreviation} One more word. Next sentence."
    assert cut(text) == [f"As shown {abbreviation} One more word.", "Next sentence."]


@pytest.mark.parametrize(
    ("text", "utterances"),
    [
        # #91: the abbreviation is glued to a bracket or other text before it
        ("Smith (2022)[p. 8], it works.", ["Smith (2022)[p. 8], it works."]),
        ("See it [Fig. 3] here. Next.", ["See it [Fig. 3] here.", "Next."]),
        ("Data (2020)(pp. 3-5) hold. Next.", ["Data (2020)(pp. 3-5) hold.", "Next."]),
        ("As in “Fig. 2” we see.", ["As in “Fig. 2” we see."]),
        ("He said “e.g. This” works.", ["He said “e.g. This” works."]),
        # ... but a word glued to a bracket that is no abbreviation still ends a sentence
        ("It was seen [here]. Then more.", ["It was seen [here].", "Then more."]),
        ("It holds (in 2022)[ours]. Then more.", ["It holds (in 2022)[ours].", "Then more."]),
        # "no." glued to a bracket is still an abbreviation only before a number
        ("The answer [no.] Then we stop.", ["The answer [no.]", "Then we stop."]),
        # glued to a dash or a slash (#105)
        ("Results\u2014e.g. Table 2 shows it.", ["Results\u2014e.g. Table 2 shows it."]),
        ("Results\u2013e.g. Table 2 shows it.", ["Results\u2013e.g. Table 2 shows it."]),
        ("The results/e.g. Table 2 agree.", ["The results/e.g. Table 2 agree."]),
        # a capital glued to a bracket or an apostrophe is no initial: these end a sentence
        # (#105)
        ("I SAID I DON'T. Then we left.", ["I SAID I DON'T.", "Then we left."]),
        ("We cite [1]A. Next.", ["We cite [1]A.", "Next."]),
        ("It is in Table 1(a)B. Next.", ["It is in Table 1(a)B.", "Next."]),
        ("The value was x)A. Next.", ["The value was x)A.", "Next."]),
        ("It was 5'A. Next.", ["It was 5'A.", "Next."]),
        ("We call it Plan(B. Next one.", ["We call it Plan(B.", "Next one."]),
        # ... while an initial after an opening bracket or quote still is one
        ("Thanks to (J. Smith) for it.", ["Thanks to (J. Smith) for it."]),
    ],
)  # fmt: skip
def test_an_abbreviation_glued_to_a_bracket_is_no_sentence_end(
    text: str, utterances: list[str]
) -> None:
    assert cut(text) == utterances


_GLUE = "([{\"'\u201c\u2018)]}\u2013\u2014/"  # brackets, quotes, dashes and a slash


@given(
    st.sampled_from(sorted(ABBREVIATIONS["en"])),
    st.text(alphabet=_GLUE + "0123456789", max_size=6),
    st.sampled_from(_GLUE),
    st.sampled_from(["One", "Two", "5", "(A", "“Then"]),
)
def test_an_abbreviation_with_anything_glued_before_it_is_never_a_sentence_end(
    abbreviation: str, glued: str, bracket: str, following: str
) -> None:
    glued += bracket  # "(2022)[" before "p.": the abbreviation starts after a bracket or quote
    if abbreviation in _BEFORE_NUMBERS and not following[0].isdigit():
        following = "5"
    text = f"As shown {glued}{abbreviation} {following} more."
    assert cut(text) == [text]


def test_no_and_p_are_abbreviations_only_before_a_number() -> None:
    assert cut("See No. 5 and p. 12 there. Next.") == ["See No. 5 and p. 12 there.", "Next."]
    assert cut("The answer is no. Then we stop.") == ["The answer is no.", "Then we stop."]


@pytest.mark.parametrize(
    "text",
    ["Smith et al.\u00a0(2019) showed it.", "As in Fig.\u00a02 we see.", "See\u00a0Fig. 2 now."],
)
def test_a_no_break_space_does_not_hide_an_abbreviation(text: str) -> None:
    assert cut(text) == [text.replace("\u00a0", " ")]


def test_no_sentence_ends_after_an_initial() -> None:
    assert cut("We thank J. Smith and A. B. Jones. They helped.") == [
        "We thank J. Smith and A. B. Jones.",
        "They helped.",
    ]


def test_other_languages_use_the_punctuation_rule_without_english_abbreviations() -> None:
    assert cut("Siehe Fig. Zwei. Dann mehr.", language="de") == [
        "Siehe Fig.",
        "Zwei.",
        "Dann mehr.",
    ]
    assert cut("See Fig. Two.", language="en-GB") == ["See Fig. Two."]


def test_a_long_sentence_is_cut_at_a_semicolon_or_colon_first() -> None:
    first = "a " * 20 + "b; "
    text = first + "c, " * 10 + "d."
    assert cut(text, max_chars=60) == [first.strip(), ("c, " * 10 + "d.")]


def test_then_at_a_comma_then_at_a_dash_then_at_a_space() -> None:
    assert cut("aaa bbb, ccc \u2013 ddd eee fff.", max_chars=12) == [
        "aaa bbb,",
        "ccc \u2013",
        "ddd eee fff.",
    ]
    assert cut("aaa bbb ccc ddd", max_chars=8) == ["aaa bbb", "ccc ddd"]


# ---- the best cut of a long sentence (#460, D-719 PR 4) -----------------------------------


@pytest.mark.parametrize(
    ("text", "at", "rank"),
    [
        ("one; two", 4, 0),
        ("one: two", 4, 0),
        ("one, but two", 4, 1),
        ("one, \u201cwhich two", 4, 1),  # an opening quote before the word
        ("one, But two", 4, 1),  # any case
        ("one, small two", 4, 2),
        ("one \u2013 two", 5, 3),
        ("one two", 4, 4),
        ("one,two", 4, None),  # no white space after the mark: "1,5", "a,b"
        ("one-two", 4, None),
    ],
)
def test_cut_places_are_ranked(text: str, at: int, rank: int | None) -> None:
    assert _rank(text, at, clause_openers("en")) == rank


def test_a_comma_before_a_clause_opener_wins_over_a_later_comma() -> None:
    text = "a" * 50 + ", which " + "b" * 50 + ", small " + "c" * 50 + " end."
    parts = cut(text, max_chars=150)
    assert parts[0] == "a" * 50 + ","
    # no clause opener: the comma nearest an even share wins
    assert cut(text.replace("which", "wide"), max_chars=150)[0].endswith("wide " + "b" * 50 + ",")


def test_a_colon_wins_even_when_it_makes_a_short_part() -> None:
    text = "a " * 30 + "b: " + "c, " * 40 + "d."
    assert cut(text, max_chars=150)[0] == ("a " * 30 + "b:")


# the cut-rule tests below were sized for a 300-character limit (#460, #481); they test where
# a sentence is cut, not the default limit, so they keep that size (#494 raised it to 400)
SIZED_FOR = 300


def _sentence(length: int) -> str:
    """A sentence of `length` characters without a clause mark."""
    body = ("word " * 100)[: length - 1]
    if body.endswith(" "):
        body = body[:-1] + "s"
    return body + "."


def test_a_sentence_up_to_the_default_limit_is_one_utterance() -> None:
    """#494: 400 characters, about 464 of the voice's 510 phoneme tokens at the worst
    measured German rate; one more character and the sentence is cut."""
    assert DEFAULT_MAX_CHARS == 400
    for length in (301, 399, 400):
        text = _sentence(length)
        assert len(text) == length
        assert cut(text) == [text]
    text = _sentence(401)
    parts = cut(text)
    assert len(parts) == 2
    assert " ".join(parts) == text


def test_the_second_piece_of_a_sentence_over_the_default_limit_continues_it() -> None:
    text = _sentence(401)
    document = make_document([(BlockKind.PARAGRAPH, text)], "en")
    utterances = cut_utterances(document, apply_edits(document, []))
    assert [u.continues for u in utterances] == [False, True]


def test_parts_keep_about_the_same_length() -> None:
    text = " ".join(["word"] * 70) + "."  # 350 characters, no clause mark
    parts = cut(text, max_chars=SIZED_FOR)
    assert len(parts) == 2
    assert abs(len(parts[0]) - len(parts[1])) <= 10


def test_no_cut_leaves_a_part_under_the_minimum_when_another_cut_does_not() -> None:
    # the colon would leave "Note:" alone; a comma later leaves both parts long enough
    text = "Note: " + "a " * 100 + "b, " + "c " * 100 + "d."
    parts = cut(text)
    assert all(len(part) >= MIN_PIECE for part in parts)
    assert parts[0].endswith("b,")
    # with no other place the short part is taken
    assert cut("Note: " + "x" * 30, max_chars=20)[0] == "Note:"


def test_a_semicolon_that_leaves_a_clipped_last_part_is_not_taken() -> None:
    # the fair filter checks the part after the cut too (#481)
    text = "w " * 80 + "b, " + "c " * 62 + "d; " + "e " * 8 + "f."  # 308 characters
    parts = cut(text, max_chars=SIZED_FOR)
    assert parts[0].endswith("b,")
    assert all(len(part) >= MIN_PIECE for part in parts)


def test_three_parts_share_the_whole_sentence_evenly() -> None:
    # the even share is taken over what is left of the sentence, not over the window
    parts = cut(" ".join(["word"] * 140) + ".", max_chars=SIZED_FOR)  # 700, no clause mark
    assert len(parts) == 3
    assert max(map(len, parts)) - min(map(len, parts)) <= 10


def _open(part: str, opening: str, closing: str) -> int:
    depth = 0
    for char in part:
        depth += char in opening
        depth -= char in closing and depth > 0
    return depth


@pytest.mark.parametrize(
    ("text", "language", "opening", "closing"),
    [
        # a comma inside a bracket lies nearest the even share; one outside wins (#481)
        (
            "w " * 60 + "(for example, " + "x " * 40 + "y) and " + "z " * 40 + "end, " + "v " * 20,
            "en",
            "(",
            ")",
        ),
        # a space right after an opening bracket is inside it
        ("w " * 70 + "( " + "x " * 70 + ") " + "z " * 30 + "end.", "en", "(", ")"),
        (
            "w " * 60 + "\u201cfor example, " + "x " * 40 + "y\u201d, " + "z " * 60,
            "en",
            "\u201c",
            "\u201d",
        ),
        (
            "w " * 60 + "\u201ezum Beispiel, " + "x " * 40 + "y\u201c, " + "z " * 60,
            "de",
            "\u201e",
            "\u201c",
        ),
        (
            "w " * 60 + "\u00bbzum Beispiel, " + "x " * 40 + "y\u00ab, " + "z " * 60,
            "de",
            "\u00bb",
            "\u00ab",
        ),
    ],
)
def test_a_long_sentence_is_cut_outside_brackets_and_quotes(
    text: str, language: str, opening: str, closing: str
) -> None:
    parts = cut(text, max_chars=SIZED_FOR, language=language)
    assert len(parts) > 1
    assert all(
        _open(" ".join(parts[: n + 1]), opening, closing) == 0 for n in range(len(parts) - 1)
    )


_HEARD_EN = "the listeners heard every part of the recording in the quiet room and "
_HEARD_DE = "die Hörer hörten jeden Teil der Aufnahme im stillen Raum und "


@pytest.mark.parametrize(
    ("text", "language"),
    [
        (
            "We test a) the speed and b) the care with which "
            + _HEARD_EN * 2
            + "(as we saw in the first study, which "
            + _HEARD_EN
            + "of the long run) "
            + _HEARD_EN
            + "it ended.",
            "en",
        ),
        (
            "Wir prüfen a) das Tempo und b) die Sorgfalt, mit der "
            + _HEARD_DE * 2
            + "(wie die erste Studie, die "
            + _HEARD_DE
            + "zeigte) "
            + _HEARD_DE * 2
            + "und es endete.",
            "de",
        ),
    ],
)
def test_a_closing_mark_of_an_inline_list_opens_no_bracket_for_cutting(
    text: str, language: str
) -> None:
    # the ")" of "a)" closes nothing: the depth stays at zero, so the later "(" still counts
    # as open and no part ends inside it (#481); sized for a 300 limit (#494)
    parts = cut(text, language=language, max_chars=SIZED_FOR)
    assert len(parts) > 1
    for part in parts:
        assert "(" not in part or part.rfind("(") < part.rfind(")")


def test_a_sentence_all_inside_a_bracket_is_still_cut() -> None:
    text = "(" + "word, " * 80 + "end)."
    parts = cut(text)
    assert len(parts) > 1
    assert all(len(part) <= DEFAULT_MAX_CHARS for part in parts)
    assert " ".join(parts) == text


def test_a_cut_that_leaves_a_rest_of_39_characters_is_no_fair_part() -> None:
    """#619: a part under MIN_PIECE (40) spoken characters is no fair part, on either side of
    the cut. The cut nearest the even share would leave 39 behind, so the one that leaves 41
    is taken (`left - counts[i] - 1 >= MIN_PIECE`)."""
    text = "and ( it xxxxxxxxxx it ) xxxxxxxxxx , it ( the word"
    counts, left = _counts(text), 82
    assert (counts[41], left - counts[41] - 1) == (40, 41)
    assert (counts[43], left - counts[43] - 1) == (42, MIN_PIECE - 1)
    assert _cut_point(text, counts, 50, left, clause_openers("en")) == 41


@pytest.mark.parametrize(
    ("text", "max_chars", "left", "pairs", "cut_at"),
    [
        # the place right after the first character is a place too
        pytest.param(", the ( and", 10, 66, _PAIRS_EN, 1, id="after-the-first-character"),
        # ... and so is one after a single spoken character
        pytest.param(") ( ( ( and", 10, 11, _PAIRS_EN, 2, id="after-one-spoken-character"),
        # a place inside leading white space would leave a part with nothing spoken
        pytest.param("  ( ( and and", 10, 10, _PAIRS_EN, 10, id="never-in-leading-white-space"),
        # with no `left` given, what is left is the whole text's spoken length
        pytest.param("the and ) )", 10, None, ("", ""), 8, id="left-defaults-to-the-whole"),
        # a `left` below the window's spoken length counts as that length
        pytest.param("the ) ) the", 10, 3, ("", ""), 6, id="left-at-least-the-window"),
        pytest.param("word ) it ,", 10, 1, _PAIRS_EN, 7, id="left-at-least-the-window-2"),
    ],
)
def test_the_cut_choice_at_the_edges_of_its_window(
    text: str, max_chars: int, left: int | None, pairs: tuple[str, str], cut_at: int
) -> None:
    """#619: the surviving mutants of `_cut_point` (34, 38, 39, 52, 58, 59), each a row the
    head decides right."""
    counts = _counts(text)
    assert _cut_point(text, counts, max_chars, left, clause_openers("en"), pairs) == cut_at


def test_the_cut_never_falls_past_the_limit_and_takes_the_last_fit_without_a_place() -> None:
    text = "x" * 30
    counts = _counts(text)
    assert _cut_point(text, counts, 10) == 10


@given(
    st.lists(
        st.sampled_from(["word", "and", "which", "dass", "x" * 12, ",", ";", ":", "\u2013", "."]),
        min_size=1,
        max_size=120,
    ),
    st.integers(MIN_PIECE, 200),
)
def test_a_colon_cut_that_leaves_fair_parts_is_always_taken(
    tokens: list[str], max_chars: int
) -> None:
    text = " ".join(tokens).replace(" ,", ",").replace(" ;", ";").replace(" :", ":")
    counts = _counts(text)
    if counts[-1] <= max_chars:
        return
    cut_at = _cut_point(text, counts, max_chars, None, clause_openers("en"))
    assert 0 < cut_at <= len(text)
    assert counts[cut_at] <= max_chars or cut_at == bisect_right(counts, max_chars) - 1
    fair_colon = [
        i
        for i in range(1, len(text) + 1)
        if counts[i] <= max_chars
        and _rank(text, i, frozenset()) == 0
        and counts[i] >= MIN_PIECE
        and counts[-1] - counts[i] - 1 >= MIN_PIECE
    ]
    if fair_colon:
        assert text[cut_at - 1] in ";:"


def test_the_clause_openers_load_lower_case() -> None:
    assert {"and", "but", "which", "because"} <= clause_openers("en-GB")
    assert {"und", "dass", "weil", "die", "welche"} <= clause_openers("de")
    assert clause_openers("fr") == frozenset()
    for language in ("en", "de"):
        assert all(word.islower() and word.isalpha() for word in clause_openers(language))


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ('openers = ["und", "und"]', "listed twice"),
        ('openers = ["Und"]', "not one lower-case word"),
        ('openers = ["so dass"]', "not one lower-case word"),
        ('openers = ["und"]\nextra = 1', "unknown keys"),
    ],
)
def test_a_broken_clause_opener_list_names_the_file(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=message) as error:
        parse_clause_openers("de/clause_openers.toml", text)
    assert "de/clause_openers.toml" in str(error.value)


def test_a_word_longer_than_the_limit_is_cut_where_it_must_be() -> None:
    assert cut("x" * 25, max_chars=10) == ["x" * 10, "x" * 10, "x" * 5]


def test_a_1000_character_sentence_fits_the_limit() -> None:
    text = " ".join(f"word{n}," for n in range(150)) + " end."
    parts = cut(text)
    assert len(text) > 1000
    assert all(len(part) <= DEFAULT_MAX_CHARS for part in parts)
    assert all(part.endswith(",") for part in parts[:-1])
    assert " ".join(parts) == text


def test_only_the_parts_after_a_length_cut_continue_their_sentence() -> None:
    document = make_document([(BlockKind.PARAGRAPH, "aaa bbb, ccc ddd. Next one. Last.")])
    utterances = cut_utterances(document, apply_edits(document, []), max_chars=12)
    assert [(u.text, u.continues) for u in utterances] == [
        ("aaa bbb,", False),
        ("ccc ddd.", True),
        ("Next one.", False),
        ("Last.", False),
    ]


def test_a_new_block_never_continues() -> None:
    document = make_document([(BlockKind.PARAGRAPH, "x" * 15), (BlockKind.PARAGRAPH, "y" * 5)])
    utterances = cut_utterances(document, apply_edits(document, []), max_chars=10)
    assert [u.continues for u in utterances] == [False, True, False]


def test_max_chars_must_be_positive() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        cut_utterances(make_document([]), (), max_chars=0)


def test_spans_point_at_the_original_and_pauses_stand_alone() -> None:
    text = "Several studies (Smith, 2019) agree. Dr. Lee\ndisagrees."
    document = make_document([(BlockKind.PARAGRAPH, text), (BlockKind.HEADING, "2 Methods")])
    edits = [
        Edit(Span(0, 15, 29), EditKind.REMOVE, "citation", "x"),
        Edit(Span(0, 37, 40), EditKind.REPLACE, "abbreviation", "x", replacement="Doctor"),
        Edit(Span(1, 9, 9), EditKind.PAUSE, "after a heading", "x"),
    ]
    utterances = cut_utterances(document, apply_edits(document, edits))
    assert utterances == (
        Utterance("Several studies agree.", Span(0, 0, 36)),
        Utterance("Doctor Lee disagrees.", Span(0, 37, 55)),
        Utterance("2 Methods", Span(1, 0, 9)),
        Utterance("", Span(1, 9, 9), pause=True),
    )


def test_a_cut_does_not_split_a_replacement_that_fits() -> None:
    document = make_document([(BlockKind.PARAGRAPH, "aa bb x cc dd")])
    edit = Edit(Span(0, 6, 7), EditKind.REPLACE, "r", "x", replacement="one two")
    utterances = cut_utterances(document, apply_edits(document, [edit]), max_chars=12)
    # the space nearest an even share lies inside "one two": the cut moves to before it; the
    # rest is then cut into even parts (#460)
    assert utterances == (
        Utterance("aa bb", Span(0, 0, 5)),
        Utterance("one two", Span(0, 6, 7), continues=True),
        Utterance("cc dd", Span(0, 8, 13), continues=True),
    )


def test_a_sentence_end_inside_a_replacement_does_not_split_it() -> None:
    document = make_document([(BlockKind.PARAGRAPH, "See note 1 here. More.")])
    edit = Edit(Span(0, 9, 10), EditKind.REPLACE, "r", "x", replacement="one. The note says hi.")
    assert cut_utterances(document, apply_edits(document, [edit])) == (
        Utterance("See note one. The note says hi. here.", Span(0, 0, 16)),
        Utterance("More.", Span(0, 17, 22)),
    )


def test_a_replacement_starting_with_white_space_keeps_its_span() -> None:
    document = make_document([(BlockKind.PARAGRAPH, "First part. X tail.")])
    edit = Edit(Span(0, 12, 13), EditKind.REPLACE, "r", "x", replacement=" Footnote one")
    assert cut_utterances(document, apply_edits(document, [edit])) == (
        Utterance("First part.", Span(0, 0, 11)),
        Utterance("Footnote one tail.", Span(0, 12, 19)),
    )


def test_a_same_length_replacement_is_still_a_replacement() -> None:
    # "A. B" has the length of "x yz", but is not the original text: it is read whole
    document = make_document([(BlockKind.PARAGRAPH, "Go x yz now.")])
    edit = Edit(Span(0, 3, 7), EditKind.REPLACE, "r", "x", replacement="a. Bc")
    assert [u.text for u in cut_utterances(document, apply_edits(document, [edit]))] == [
        "Go a. Bc now."
    ]


@pytest.mark.timeout(60)
def test_a_long_text_without_a_full_stop_is_cut_in_linear_time() -> None:
    # 300,000 characters: 0.08 s; the quadratic cut would take about 11 s (#276: ratio)
    parts = assert_linear(cut, lambda n: "word " * n, 60_000)
    assert all(len(part) <= DEFAULT_MAX_CHARS for part in parts)
    assert " ".join(parts) == ("word " * 60_000).strip()


@pytest.mark.timeout(60)
def test_a_block_of_many_sentences_is_cut_in_linear_time() -> None:
    # #268: the word before each full stop was searched from the start of the run
    parts = assert_linear(cut, lambda n: "It was here. Then more. " * n, 16_000)
    assert len(parts) == 32_000
    assert parts[:2] == ["It was here.", "Then more."]


# ---- sentence-rule fixes of the sentence test set (D-719) -----------------------------------


@pytest.mark.parametrize(
    ("text", "sentences"),
    [
        # a single capital after a maths symbol is a letter, no initial (#141)
        ("Let x \u2208 N. This holds.", ["Let x \u2208 N.", "This holds."]),
        ("Take A \u2282 B. Then C.", ["Take A \u2282 B.", "Then C."]),
        # ... also when the symbol is glued to the variable before it (#478)
        ("Let x= N. This holds.", ["Let x= N.", "This holds."]),
        ("Let 2x\u2264 N. This holds.", ["Let 2x\u2264 N.", "This holds."]),
        # ... and after a label word of the unit list
        ("See Appendix C. It lists all.", ["See Appendix C.", "It lists all."]),
        ("See Table A. It lists all.", ["See Table A.", "It lists all."]),
        # an initial still holds the sentence together
        ("We thank J. Smith today.", ["We thank J. Smith today."]),
        ("Given x and J. Smith today.", ["Given x and J. Smith today."]),
        # a section number alone starts its title's sentence
        ("1. Introduction", ["1. Introduction"]),
        ("2.1. Methods We used it.", ["2.1. Methods We used it."]),
        ("It ended. 2. Methods follow.", ["It ended.", "2. Methods follow."]),
        # ... of one to three digits each: a year alone is a sentence of its own
        ("It ended. 2019. Then more.", ["It ended.", "2019.", "Then more."]),
        # a number after words still ends its sentence
        ("Results. 25 cases followed.", ["Results.", "25 cases followed."]),
        ("The count was 12. Then more.", ["The count was 12.", "Then more."]),
    ],
)
def test_sentence_ends_found_by_the_sentence_test_set(text: str, sentences: list[str]) -> None:
    assert cut(text) == sentences


def test_a_sentence_ends_where_a_removed_stretch_ended_it() -> None:
    # the year is removed with its full stop; the sentence ended there, after "et al."
    document = make_document([(BlockKind.PARAGRAPH, "Smith et al. (2019). Then more.")])
    edit = Edit(Span(0, 12, 20), EditKind.REMOVE, "citation", "r")
    utterances = cut_utterances(document, apply_edits(document, [edit]))
    assert [u.text for u in utterances] == ["Smith et al.", "Then more."]
    # removed text without a full stop at its end ends nothing
    document = make_document([(BlockKind.PARAGRAPH, "Smith et al. (2019) Then more.")])
    edit = Edit(Span(0, 12, 19), EditKind.REMOVE, "citation", "r")
    utterances = cut_utterances(document, apply_edits(document, [edit]))
    assert [u.text for u in utterances] == ["Smith et al. Then more."]


def test_a_removed_stretch_ending_in_a_full_stop_and_a_closing_bracket_ends_it() -> None:
    document = make_document([(BlockKind.PARAGRAPH, "See Fig. (as shown.) Then more.")])
    edit = Edit(Span(0, 8, 20), EditKind.REMOVE, "aside", "r")
    utterances = cut_utterances(document, apply_edits(document, [edit]))
    assert [u.text for u in utterances] == ["See Fig.", "Then more."]


def test_a_replacement_longer_than_the_limit_gives_later_parts_an_empty_span() -> None:
    document = make_document([(BlockKind.PARAGRAPH, "a X b")])
    edit = Edit(Span(0, 2, 3), EditKind.REPLACE, "r", "x", replacement="long " * 6)
    utterances = cut_utterances(document, apply_edits(document, [edit]), max_chars=12)
    spans = [u.span for u in utterances]
    assert spans[0] == Span(0, 0, 1)
    assert spans[1] == Span(0, 2, 3)
    assert all(span == Span(0, 3, 3) for span in spans[2:-1])
    assert spans[-1].end == 5
    assert all(len(u.text) <= 12 for u in utterances)


# ---- a footnote's hint ends its sentence (#2305, spec decisions 10, 11 and 18 of #2294) -----


def _note(text: str, label: str = "") -> Document:
    return make_document([Block(BlockKind.FOOTNOTE, text, label=label)])


def test_a_hint_without_a_full_stop_ends_its_sentence() -> None:
    # a user's own wording may end without one (#2332): the hint is still its own sentence
    document = _note("1 p values were corrected.", "1")
    hint = Edit(Span(0, 0, 1), EditKind.REPLACE, "footnote 1", "footnotes", replacement="Note 1")
    assert cut_utterances(document, apply_edits(document, [hint])) == (
        Utterance("Note 1", Span(0, 0, 1)),
        Utterance("p values were corrected.", Span(0, 2, 26)),
    )


def test_a_hint_with_no_printed_mark_ends_its_sentence() -> None:
    document = _note("p values were corrected.")
    hint = Edit(
        Span(0, 0, 0), EditKind.REPLACE, "a footnote", "footnotes", replacement="Footnote. "
    )
    assert cut_utterances(document, apply_edits(document, [hint])) == (
        Utterance("Footnote.", Span(0, 0, 0)),
        Utterance("p values were corrected.", Span(0, 0, 24)),
    )


def test_a_hint_after_a_removed_back_link_ends_its_sentence() -> None:
    document = _note("[1] p values were corrected.")
    edits = [
        Edit(Span(0, 0, 0), EditKind.REPLACE, "footnote", "footnotes", replacement="Footnote 1. "),
        Edit(Span(0, 0, 3), EditKind.REMOVE, "the back-link", "footnotes"),
    ]
    assert cut_utterances(document, apply_edits(document, edits)) == (
        Utterance("Footnote 1.", Span(0, 0, 0)),
        Utterance("p values were corrected.", Span(0, 4, 28)),
    )


def test_the_hint_cut_keeps_every_spoken_word() -> None:
    document = _note("3 alle Werte wurden gerundet. Siehe oben.", "3")
    hint = Edit(Span(0, 0, 1), EditKind.REPLACE, "Fußnote 3", "footnotes", replacement="Fußnote 3.")
    script = apply_edits(document, [hint])
    utterances = cut_utterances(document, script, "de")
    assert [u.text for u in utterances] == [
        "Fußnote 3.",
        "alle Werte wurden gerundet.",
        "Siehe oben.",
    ]
    assert " ".join(u.text for u in utterances) == spoken_text(script)


def test_a_replacement_that_is_no_hint_opens_a_note_as_any_replacement() -> None:
    # with the Footnotes category off a note has no hint: a citation read in words at its
    # start, over no label, goes on into its sentence as anywhere else
    document = _note("(Smith, 2020) shows it. more")
    citation = Edit(Span(0, 0, 13), EditKind.REPLACE, "citation", "citations", replacement="Smith")
    assert [u.text for u in cut_utterances(document, apply_edits(document, [citation]))] == [
        "Smith shows it. more"
    ]


def test_only_a_note_has_a_hint() -> None:
    document = make_document([(BlockKind.PARAGRAPH, "1 p values were corrected.")])
    edit = Edit(Span(0, 0, 1), EditKind.REPLACE, "r", "x", replacement="Footnote 1.")
    assert [u.text for u in cut_utterances(document, apply_edits(document, [edit]))] == [
        "Footnote 1. p values were corrected."
    ]


def test_only_the_note_s_first_spoken_piece_is_its_hint() -> None:
    # after a pause inside the note, a replacement over the label printed again is no hint
    document = _note("1 a. 1 b", "1")
    edits = [
        Edit(Span(0, 0, 1), EditKind.REPLACE, "footnote 1", "footnotes", replacement="Footnote 1."),
        Edit(Span(0, 4, 4), EditKind.PAUSE, "pause", "x"),
        Edit(Span(0, 5, 6), EditKind.REPLACE, "r", "x", replacement="one."),
    ]
    assert [u.text for u in cut_utterances(document, apply_edits(document, edits))] == [
        "Footnote 1.",
        "a.",
        "",
        "one. b",
    ]


# ---- German sentence ends (#227, #229; D-530) ----------------------------------------------


def cut_read(text: str, language: str = "de") -> list[str]:
    """The utterances of the script the built-in steps make of `text`."""
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    script = run_steps(document, StepContext(language), strict=True).script()
    return [u.text for u in cut_utterances(document, script) if not u.pause]


@pytest.mark.parametrize(
    ("text", "sentences"),
    [
        # #227: no cut after a number or a short dotted word that does not end the sentence
        ("Es folgt 2. Teilnehmer Gruppe B.", ["Es folgt 2. Teilnehmer Gruppe B."]),
        ("Seit 3. Quartal stieg es.", ["Seit 3. Quartal stieg es."]),
        ("Er wurde 3. Sieger.", ["Er wurde 3. Sieger."]),
        ("Er war 2. Vorsitzender.", ["Er war 2. Vorsitzender."]),
        ("Siehe abb. 3 dazu.", ["Siehe abb. 3 dazu."]),
        ("Es gilt o. J. als Datum.", ["Es gilt ohne Jahr als Datum."]),  # read since #2968
        ("Gemessen in Tsd. Euro.", ["Gemessen in Tausend Euro."]),  # read since #2753
        # listed since #264, so read in full: still one utterance each
        ("Werk i. S. v. § 2 UrhG.", ["Werk im Sinne von § 2 UrhG."]),
        (
            "Ausnahmen von lit. a\u2013d. Ob das gilt.",
            ["Ausnahmen von Buchstabe a\u2013d.", "Ob das gilt."],
        ),
        (
            "Gemäß Art. 2 Abs. 1 i. V. m. Art. 1 Abs. 1 GG gilt das.",
            ["Gemäß Artikel 2 Absatz 1 in Verbindung mit Artikel 1 Absatz 1 GG gilt das."],
        ),
        (
            "Siehe Abbildung 1. PrivacyScore ist gut.",
            ["Siehe Abbildung 1.", "PrivacyScore ist gut."],
        ),
        ("Am 3. 4. 2019 kam es.", ["Am dritten April 2019 kam es."]),  # read since #2922
        # ... while a sentence opener after the number still starts a sentence
        ("Es waren 3. Die Studie lief.", ["Es waren 3.", "Die Studie lief."]),
        ("Es waren 3. „Die Studie“ lief.", ["Es waren 3.", "„Die Studie“ lief."]),
        ("Es waren 2019. Studien folgten.", ["Es waren 2019.", "Studien folgten."]),
        # the limit (D-530): a noun after a bare number stays in the sentence
        ("Es waren 3. Studien zeigen das.", ["Es waren 3. Studien zeigen das."]),
        # already right before #227, kept
        ("Die 3. Welle kam.", ["Die dritte Welle kam."]),
        ("S. Müller schrieb.", ["S. Müller schrieb."]),
        ("Es sind 1. bis 3. genannt.", ["Es sind 1. bis 3. genannt."]),
        ("Äpfel usw. Dann mehr.", ["Äpfel und so weiter.", "Dann mehr."]),
        # #229: a dotted unit keeps its full stop before a sentence opener
        (
            "Die Messung dauerte 2 Std. Danach wurde gewertet.",
            ["Die Messung dauerte 2 Stunden.", "Danach wurde gewertet."],
        ),
        ("Es dauerte 5 Min. Dann kam er.", ["Es dauerte 5 Minuten.", "Dann kam er."]),
        ("Es kostet 2 Mio. Er zahlte.", ["Es kostet 2 Millionen.", "Er zahlte."]),
        ("Es waren 2 Mio. Im Jahr danach mehr.", ["Es waren 2 Millionen.", "Im Jahr danach mehr."]),
        # ... and reads it as one sentence before a noun
        (
            "2 Mio. Euro, 3 Mrd. Dollar, 5 Min. Pause, 3 Std. Fahrt.",
            ["2 Millionen Euro, 3 Milliarden Dollar, 5 Minuten Pause, 3 Stunden Fahrt."],
        ),
        # a citation after a read abbreviation leaves the sentence its full stop
        ("Siehe Kap. (Müller, 2019). Dann mehr.", ["Siehe Kapitel.", "Dann mehr."]),
        ("Siehe z. B. (Müller, 2019). Dann mehr.", ["Siehe zum Beispiel.", "Dann mehr."]),
        ("Die 12. (Müller & Schmidt, 2019). Dann mehr.", ["Die 12.", "Dann mehr."]),
        # #267: the first part of a compound opens no sentence ...
        ("Der 2. In-vitro-Versuch lief gut.", ["Der zweite In-vitro-Versuch lief gut."]),
        ("Es folgte der 2. Vor-Ort-Termin.", ["Es folgte der zweite Vor-Ort-Termin."]),
        ("Die 3. Nach-Untersuchung kam.", ["Die dritte Nach-Untersuchung kam."]),
        ("Die 2. Seit\u2011Ansicht fehlt.", ["Die zweite Seit\u2011Ansicht fehlt."]),
        (
            "Es dauerte 2 Std. Ein-Euro-Jobs kamen später.",
            ["Es dauerte 2 Stunden Ein-Euro-Jobs kamen später."],
        ),
        # ... nor a word that is also a noun after an ordinal ...
        ("Der 3. Laut des Wortes ist stumm.", ["Der dritte Laut des Wortes ist stumm."]),
        ("Das 2. Ich ist stark.", ["Das zweite Ich ist stark."]),
        # ... and a German quote opens a sentence, its closing one may end it (R4)
        ("Es dauerte 2 Std. »Danach« kam er.", ["Es dauerte 2 Stunden.", "»Danach« kam er."]),
        ("Es waren 3. »Die Studie« lief.", ["Es waren 3.", "»Die Studie« lief."]),
        ("»Es war gut.« Danach kam er.", ["»Es war gut.«", "Danach kam er."]),
        # #315 (D-577): the closing quotes of „…“, of the single low quote and of Swiss «…» end a
        # sentence too
        ("Er sagte „ja.“ Dann ging er.", ["Er sagte „ja.“", "Dann ging er."]),
        ("Er rief „Halt!“ Dann stand er.", ["Er rief „Halt!“", "Dann stand er."]),
        (
            "Sie fragte \u201awann?\u2018 Dann ging sie.",
            ["Sie fragte \u201awann?\u2018", "Dann ging sie."],
        ),
        ("Sie rief «Halt!» Dann stand sie.", ["Sie rief «Halt!»", "Dann stand sie."]),
        ("Er sagte „ja.“) Dann ging er.", ["Er sagte „ja.“)", "Dann ging er."]),
        # ... but not before a lower-case word, nor after an abbreviation inside the quote
        ("Er sagte „gut.“ und ging.", ["Er sagte „gut.“ und ging."]),
        ("Er sagte „z. B.“ dazu.", ["Er sagte „zum Beispiel“ dazu."]),
        # #333: the closing quote is taken off before the abbreviation and
        # initial checks, so "Dr." and "A." inside it end no sentence
        ("Er nannte „Dr.“ Müller dann.", ["Er nannte „Dr.“ Müller dann."]),
        ("Er sagte „A.“ Dann ging er.", ["Er sagte „A.“ Dann ging er."]),
        # the single guillemets quote inside »…« and «…»; they close a sentence, and
        # open the next one
        ("Er sagte \u203aja.\u2039 Dann ging er.", ["Er sagte \u203aja.\u2039", "Dann ging er."]),
        ("Er sagte \u2039ja.\u203a Dann ging er.", ["Er sagte \u2039ja.\u203a", "Dann ging er."]),
        (
            "Er sagte »ja.« \u203aNein.\u2039 Dann ging er.",
            ["Er sagte »ja.«", "\u203aNein.\u2039", "Dann ging er."],
        ),
        (
            "Er sagte «ja.» \u2039Nein.\u203a Dann ging er.",
            ["Er sagte «ja.»", "\u2039Nein.\u203a", "Dann ging er."],
        ),
        ("Er sagte \u203az. B.\u2039 dazu.", ["Er sagte \u203azum Beispiel\u2039 dazu."]),
        # #333: an initial inside them ends no sentence, as in „A.“
        ("Er sagte \u203aA.\u2039 Dann ging er.", ["Er sagte \u203aA.\u2039 Dann ging er."]),
        ("Er sagte \u2039A.\u203a Dann ging er.", ["Er sagte \u2039A.\u203a Dann ging er."]),
        ("Er nannte \u203aDr.\u2039 Müller dann.", ["Er nannte \u203aDr.\u2039 Müller dann."]),
        # #342 (D-605): an abbreviation that ends the sentence inside a closing quote keeps
        # its full stop, as without the quote
        ("Er schrieb „usw.“ Dann ging er.", ["Er schrieb „und so weiter.“", "Dann ging er."]),
        ("Er schrieb »usw.« Dann ging er.", ["Er schrieb »und so weiter.«", "Dann ging er."]),
        ("Er schrieb „etc.“ Dann ging er.", ["Er schrieb „et zetera.“", "Dann ging er."]),
        (
            "Er schrieb \u203ausw.\u2039 Dann ging er.",
            ["Er schrieb \u203aund so weiter.\u2039", "Dann ging er."],
        ),
        ("Er schrieb «usw.» Dann ging er.", ["Er schrieb «und so weiter.»", "Dann ging er."]),
        ("Er schrieb „usw.“", ["Er schrieb „und so weiter.“"]),
        # ... but not before a lower-case word, and a title before a name ends nothing
        ("Er schrieb „usw.“ und ging.", ["Er schrieb „und so weiter“ und ging."]),
        ("Sie nannte ihn „Dr.“ Müller sagte es.", ["Sie nannte ihn „Dr.“ Müller sagte es."]),
    ],
)
def test_german_sentences_end_where_german_ends_them(text: str, sentences: list[str]) -> None:
    assert cut_read(text) == sentences


def test_a_date_left_as_printed_is_no_end_of_a_sentence() -> None:
    text = "Am 3. 4. 2019 kam es."  # as with the numbers step switched off
    assert cut(text, language="de") == [text]


def test_a_year_left_out_as_printed_is_no_end_of_a_sentence() -> None:
    text = "Es gilt o. J. als Datum."  # as with the abbreviations step switched off
    assert cut(text, language="de") == [text]


def _single(text: str) -> str:
    """`text` with its low double quotes made low single quotes (U+201A ... U+2018)."""
    return text.replace("\u201e", "\u201a").replace("\u201c", "\u2018")


@pytest.mark.parametrize(
    "double",
    [
        # #1314: the low single quote opens the next sentence as „ does ...
        "Das war gut. „Neu“ ist es.",
        "Es dauerte 2 Std. „Danach“ kam er.",
        "Es waren 3. „Die Studie“ lief.",
        # ... and, glued before a word, is no part of it: the same label after a number
        # ends the sentence (#615), and an abbreviation inside it ends none
        "Es gilt „Absatz 2. Absatz 3“ hier.",
        "„z.B. Das gilt.“",
        "Er sagte „z. B. Das gilt.“",
        # ... while a lower-case word after it opens no sentence, as after „
        "Es waren 3. „neue“ Studien.",
    ],
)
def test_the_low_single_quote_cuts_as_the_low_double_quote_does(double: str) -> None:
    single = _single(double)
    assert single != double
    assert cut(single, language="de") == [_single(s) for s in cut(double, language="de")]
    sentences = [_single(s) for s in cut_read(double)]
    assert cut_read(single) == sentences
    # the same on a second run over the script (D-577)
    assert cut_read(" ".join(sentences)) == sentences


@pytest.mark.parametrize(
    "text",
    [
        # in English these quotes open a quote: no cut before them (#315, D5: German only)
        "He said “yes.“ Then he left.",
        "She asked \u2018when?\u2018 Then she left.",
        "He wrote «stop.» Then he left.",
        # ... nor the single guillemets (#333), after or before the full stop
        "He wrote \u203astop.\u2039 Then he left.",
        "He wrote \u2039stop.\u203a Then he left.",
        "He wrote stop. \u203aThen\u2039 he left.",
        # ... nor the low single quote, which opens a German sentence only (#1314)
        "He said yes. \u201aThen\u2018 he left.",
    ],
)
def test_english_ends_no_sentence_at_a_german_closing_quote(text: str) -> None:
    assert cut_read(text, "en") == [text]


def test_a_citation_after_a_read_english_abbreviation_keeps_the_sentence_end() -> None:
    assert cut_read("See e.g. (Smith, 2019). Then more.", "en") == [
        "See for example.",
        "Then more.",
    ]
    # "et al." stays as printed and the citation takes the full stop after it (#66); the
    # printed sentence ended after the citation, so the cutter ends it (D-719)
    assert cut_read("Smith et al. (2019). Then more.", "en") == ["Smith et al.", "Then more."]


def test_the_german_abbreviations_come_from_the_word_lists() -> None:
    german = ABBREVIATIONS["de"]
    assert {"abb.", "z.", "b.", "o.", "std.", "mio.", "tsd.", "kap."} <= german
    assert "usw." not in german  # it can end a sentence
    assert all(word.endswith(".") and word == word.lower() for word in german)


# ---- a replacement that fits the limit, with more text than fits after it (#1671) --------


@pytest.mark.parametrize(
    ("text", "script", "max_chars", "said"),
    [
        # the one place that fits is white space between digits, so inside a reading, and the
        # text shows no edge of it: the cut stays, as on a second run (#613)
        (
            "0",
            (ScriptPiece("000 0", Span(0, 0, 0)), ScriptPiece("0", Span(0, 0, 1))),
            5,
            ["000", "00"],
        ),
        # both places that fit are next to a digit; the one nearer the even share stays
        (
            "0 1",
            (ScriptPiece("000 0", Span(0, 0, 1)), ScriptPiece(" 1", Span(0, 1, 3))),
            5,
            ["000", "0 1"],
        ),
        # the place after "example " is plain white space and outranks the one inside the reading
        (
            "e.g. x",
            (ScriptPiece("for example", Span(0, 0, 4)), ScriptPiece(" x", Span(0, 4, 6))),
            11,
            ["for example", "x"],
        ),
        # glued to the next word, "for examplex" holds no reading: the cut after "for " is
        # plain white space inside the replacement and moves to its end, inside the joined word
        (
            "e.g.x",
            (ScriptPiece("for example", Span(0, 0, 4)), ScriptPiece("x", Span(0, 4, 5))),
            11,
            ["for example", "x"],
        ),
    ],
)
def test_a_replacement_that_fits_is_cut_only_inside_a_reading_no_edge_ends(
    text: str, script: tuple[ScriptPiece, ...], max_chars: int, said: list[str]
) -> None:
    document = make_document([(BlockKind.PARAGRAPH, text)])
    assert [u.text for u in cut_utterances(document, script, "en", max_chars)] == said


@pytest.mark.parametrize(
    ("text", "script"),
    [
        ("0", (ScriptPiece("000 0", Span(0, 0, 0)), ScriptPiece("0", Span(0, 0, 1)))),
        ("0 1", (ScriptPiece("000 0", Span(0, 0, 1)), ScriptPiece(" 1", Span(0, 1, 3)))),
    ],
)
def test_a_cut_left_inside_a_replacement_of_digits_is_the_same_on_a_second_run(
    text: str, script: tuple[ScriptPiece, ...]
) -> None:
    """#1671: why the cut is not moved to the replacement's end, though "000 0" fits the
    limit. A second run reads the script as plain text and cannot tell where the replacement
    ended; moved out, the first run would say "000 0" and the second "000" (#613, D-577)."""
    document = make_document([(BlockKind.PARAGRAPH, text)])
    rebuilt = rebuilt_from_script(document, script)
    first = [u.text for u in cut_utterances(document, script, "en", 5)]
    second = [u.text for u in cut_utterances(rebuilt, apply_edits(rebuilt, []), "en", 5)]
    assert first == second


def reading_space_inside(pieces: list[ScriptPiece], piece: ScriptPiece, language: str) -> bool:
    """True if white space inside a reading (`_joined`: next to a digit, or between the words
    of a listed reading) lies between the spoken words of `piece`, judged in its run (the
    block's pieces between pauses), as the cutter judges it."""
    run, start = "", -1
    for other in pieces:
        if other.pause:
            if start >= 0:
                break
            run = ""
        else:
            if other is piece:
                start = len(run)
            run += other.text
    return any(
        start < place < start + len(piece.text) and piece.text[: place - start].strip()
        for place in _joined(run, len(run), _readings(language))
    )


# ---- properties -------------------------------------------------------------------------


@st.composite
def scripts(draw: st.DrawFn) -> tuple[Document, tuple[ScriptPiece, ...]]:
    """A document and its script after some valid edits."""
    document = draw(documents())
    edits: list[Edit] = []
    if document.blocks:
        for _ in range(draw(st.integers(0, 5))):
            edit = draw(edits_on(draw(spans_in(document))))
            if not any(overlaps(edit.span, other.span) for other in edits):
                edits.append(edit)
    return document, apply_edits(document, edits)


@given(scripts(), st.integers(1, 80), st.sampled_from(["en", "de"]))
# found by chance under the `dev` profile (#1671): a replacement of digits and a space that
# fits the limit and is cut all the same, glued to a digit after it ...
@example(
    case=(
        make_document([(BlockKind.PARAGRAPH, "0")]),
        (ScriptPiece("000 0", Span(0, 0, 0)), ScriptPiece("0", Span(0, 0, 1))),
    ),
    max_chars=5,
    language="en",
)
# ... and with a space and a digit after it
@example(
    case=(
        make_document([(BlockKind.PARAGRAPH, "0 1")]),
        (ScriptPiece("000 0", Span(0, 0, 1)), ScriptPiece(" 1", Span(0, 1, 3))),
    ),
    max_chars=5,
    language="en",
)
# ... and one that opens with a comma, after which it may be cut (#1701, #2780)
@example(
    case=(
        make_document([(BlockKind.PARAGRAPH, "0000 0")]),
        (
            ScriptPiece("0000", Span(0, 0, 4)),
            ScriptPiece(",0", Span(0, 4, 4)),
            ScriptPiece(" 0", Span(0, 4, 6)),
        ),
    ),
    max_chars=5,
    language="en",
)
def test_utterances_cover_the_script_inside_their_blocks_in_order(
    case: tuple[Document, tuple[ScriptPiece, ...]], max_chars: int, language: str
) -> None:
    document, script = case
    utterances = cut_utterances(document, script, language, max_chars)
    for utterance in utterances:
        document.check_span(utterance.span)
        if utterance.pause:
            assert not utterance.text
            assert utterance.span.start == utterance.span.end
        else:
            assert utterance.text == spoken_text([ScriptPiece(utterance.text, utterance.span)])
            assert 0 < len(utterance.text) <= max_chars
    for a, b in pairwise(utterances):
        assert (a.span.block, a.span.end) <= (b.span.block, b.span.start)
    for index in range(len(document.blocks)):
        spoken = spoken_text([p for p in script if p.span.block == index and not p.pause])
        said = [u.text for u in utterances if u.span.block == index and not u.pause]
        # nothing lost or added but what says nothing (#652); a cut inside a word adds a
        # space, so compare without them
        whole = re.sub(r"\s", "", "".join(said)) == re.sub(r"\s", "", spoken)
        assert whole or only_unspoken_left_out(said, spoken)
        pieces = [p for p in script if p.span.block == index]
        if (
            whole
            and all(len(word) <= max_chars for word in spoken.split())
            and all(not p.pause and p.text == document.text_of(p.span) for p in pieces)
        ):  # no replacement or pause, which may cut inside a word
            assert " ".join(said) == spoken
        # a replacement that fits the limit is read whole, inside one utterance, unless white
        # space inside a reading lies in it: a cut that no edge in the text ends stays there
        # on both runs and is not moved out of the replacement (#613, #1671)
        for piece in pieces:
            words = spoken_text([piece])
            replaced = not piece.pause and piece.text != document.text_of(piece.span)
            if (
                replaced
                and 0 < len(words) <= max_chars
                and not unspoken(words)
                and not reading_space_inside(pieces, piece, language)
            ):
                whole_in_one = any(words in text for text in said)
                if not whole_in_one and piece.text[0] in ",;:":
                    # the cut after the clause mark it opens with stays (#1701)
                    rest = words[1:].strip()
                    whole_in_one = any(text.startswith(rest) for text in said)
                assert whole_in_one, (words, said)
    pauses = [p.span for p in script if p.pause]
    assert [u.span for u in utterances if u.pause] == pauses


@given(scripts(), st.integers(1, 80))
def test_continuing_utterances_join_into_the_uncut_sentences(
    case: tuple[Document, tuple[ScriptPiece, ...]], max_chars: int
) -> None:
    document, script = case
    cut_ = cut_utterances(document, script, max_chars=max_chars)
    whole = cut_utterances(document, script, max_chars=10**9)
    assert not any(u.continues for u in whole)
    groups: list[list[Utterance]] = []
    for utterance in cut_:
        if utterance.continues:
            assert groups
            assert not groups[-1][-1].pause
            assert groups[-1][-1].span.block == utterance.span.block
            groups[-1].append(utterance)
        else:
            groups.append([utterance])
    assert [u.pause for u in whole] == [group[0].pause for group in groups]
    for group, sentence in zip(groups, whole, strict=True):
        joined = "".join(u.text for u in group)
        if re.sub(r"\s", "", joined) == re.sub(r"\s", "", sentence.text):
            assert group[0].span.start == sentence.span.start
        else:
            # only a part with nothing to say is left out of a cut sentence (#652)
            assert only_unspoken_left_out([u.text for u in group], sentence.text)
            assert group[0].span.start >= sentence.span.start


@given(documents())
def test_the_built_in_script_cuts_without_failing(document: Document) -> None:
    run = run_steps(document, StepContext(document.language), strict=True)
    cut_utterances(document, run.script())


# ---- corpus -----------------------------------------------------------------------------

PAPERS = sorted((Path(__file__).resolve().parents[1] / "corpus" / "papers").glob("*.pdf"))


@cache
def paper_script(paper: Path) -> tuple[Document, tuple[ScriptPiece, ...]]:
    document = build_document(extract_pdf(paper))
    return document, run_steps(document, StepContext(document.language), strict=True).script()


@pytest.mark.timeout(120)
@pytest.mark.parametrize("paper", PAPERS, ids=[paper.stem for paper in PAPERS])
def test_every_corpus_paper_cuts_into_utterances_under_the_limit(paper: Path) -> None:
    document, script = paper_script(paper)
    utterances = cut_utterances(document, script)
    assert utterances
    # a pause is an utterance with no text (a caption label's, #1781); every other has some
    assert all(not u.text if u.pause else 0 < len(u.text) <= DEFAULT_MAX_CHARS for u in utterances)
    for utterance in utterances:
        document.check_span(utterance.span)
    for index in range(len(document.blocks)):
        # spans of one block are in order; a footnote read at its mark (#213) stands between
        # two utterances of another block, so blocks are no longer in order across the script
        mine = [u for u in utterances if u.span.block == index]
        for a, b in pairwise(mine):
            assert a.span.end <= b.span.start
        spoken = spoken_text([p for p in script if p.span.block == index and not p.pause])
        said = [u.text for u in mine if not u.pause]
        # exact, block by block, but for what says nothing (a lone bullet, #652)
        assert " ".join(said) == spoken or only_unspoken_left_out(said, spoken)


@pytest.mark.benchmark
def test_benchmark_cutting_the_largest_paper(benchmark) -> None:
    largest = max(PAPERS, key=lambda paper: paper.stat().st_size)
    document, script = paper_script(largest)
    benchmark(cut_utterances, document, script)


@pytest.mark.parametrize(
    ("text", "language", "parts"),
    [
        ("The first set is called A. Then set B follows.", "en", 2),
        ("The first set is called A. “Then set B follows.”", "en", 2),
        ("Most data came from the U.S. The rest came from Canada.", "en", 2),
        ("The data came from the U.S. Census Bureau in 2019.", "en", 1),
        ("See A. A. Milne for this.", "en", 1),
        # the English rule of #477 is English only: German keeps its initial rule
        ("Die erste Gruppe heißt A. Dann folgt B.", "de", 1),
    ],
)
def test_an_english_initial_ends_a_sentence_only_before_a_sentence_opener(
    text: str, language: str, parts: int
) -> None:
    # #477, D-744: "A." and "U.S." end a sentence before "Then" or "The", not before a name
    assert len(cut(text, language=language)) == parts


# ---- B6: a label word again, readings, and the cut's own rules (#479, #482, #533) ----------


@pytest.mark.parametrize(
    ("text", "sentences"),
    [
        # #479: a number between the same word twice is that word's number; its full stop
        # ends the sentence, as after a label word of the unit list ("Satz 2. Satz 3")
        (
            "Es gilt Abs. 2. Abs. 3 gilt hier auch.",
            ["Es gilt Absatz 2.", "Absatz 3 gilt hier auch."],
        ),
        ("Es gilt Absatz 2. Absatz 3 gilt.", ["Es gilt Absatz 2.", "Absatz 3 gilt."]),
        # ... also where the label opens the paragraph (the word before starts at 0)
        ("Abs. 2. Abs. 3 gilt.", ["Absatz 2.", "Absatz 3 gilt."]),
        ("Es gilt Art. 3. Art. 4 gilt auch.", ["Es gilt Artikel 3.", "Artikel 4 gilt auch."]),
        ("Es gilt Rn. 3. Rn. 4 gilt auch.", ["Es gilt Randnummer 3.", "Randnummer 4 gilt auch."]),
        ("Es gilt Satz 2. Satz 3 gilt nicht.", ["Es gilt Satz 2.", "Satz 3 gilt nicht."]),
        ("Es gilt Nr. 2. Nr. 3 gilt auch.", ["Es gilt Nummer 2.", "Nummer 3 gilt auch."]),
        # ... an ordinal the numbers step reads cuts nothing (its full stop is read with it),
        # and without a full stop nothing ends
        ("Im Abs. 2. Teil steht es.", ["Im Absatz zweiter Teil steht es."]),
        ("Es gilt Abs. 2 Satz 3 hier.", ["Es gilt Absatz 2 Satz 3 hier."]),
        # ... a dotted word left as printed counts with its full stop ("Az.", #406)
        ("Es gilt Az. 3. Az. 4 gilt auch.", ["Es gilt Az. 3.", "Az. 4 gilt auch."]),
        # ... another word after the full stop is no label again: as before
        ("Es gilt Absatz 2. Studien zeigen es.", ["Es gilt Absatz 2. Studien zeigen es."]),
        # ... a bracket or quote glued before the label is no part of the word, as for an
        # abbreviation (#615): the sentence ends as it does without the bracket
        ("Es gilt (Absatz 2. Absatz 3) hier.", ["Es gilt (Absatz 2.", "Absatz 3) hier."]),
        ("Es gilt [Absatz 2. Absatz 3] hier.", ["Es gilt [Absatz 2.", "Absatz 3] hier."]),
        (
            "Es gilt \u201eAbsatz 2. Absatz 3\u201c hier.",
            ["Es gilt \u201eAbsatz 2.", "Absatz 3\u201c hier."],
        ),
        ("Es gilt (Abs. 2. Abs. 3) hier.", ["Es gilt (Absatz 2.", "Absatz 3) hier."]),
        # ... and a dash glued before it, as the numbers step takes the word before
        (
            "Es gilt Satz\u2013Absatz 2. Absatz 3 hier.",
            ["Es gilt Satz\u2013Absatz 2.", "Absatz 3 hier."],
        ),
    ],
)
def test_a_number_between_the_same_word_twice_ends_the_sentence(
    text: str, sentences: list[str]
) -> None:
    assert cut_read(text) == sentences
    # the same on a second run over the script, where the readings are plain words
    assert cut_read(" ".join(sentences)) == sentences


def test_the_same_word_is_the_same_as_printed() -> None:
    """#479: the two words are compared exactly, as the numbers step compares them, so both
    steps agree on what is the same label; "absatz 2. Absatz" is no label again."""
    assert cut("Es gilt absatz 2. Absatz 3 gilt.", language="de") == [
        "Es gilt absatz 2. Absatz 3 gilt."
    ]
    assert cut("Es gilt Absatz 2. Absatz 3 gilt.", language="de") == [
        "Es gilt Absatz 2.",
        "Absatz 3 gilt.",
    ]


@pytest.mark.parametrize(
    ("text", "sentences"),
    [
        # #1313: a label word of the unit list with a bracket, quote or dash glued before it
        # ends its sentence after its number as the bare label does ("Siehe Abbildung 1.
        # PrivacyScore ist gut."), as a label again does (#615)
        (
            "Siehe (Abbildung 1. PrivacyScore ist gut).",
            ["Siehe (Abbildung 1.", "PrivacyScore ist gut)."],
        ),
        (
            "Siehe [Abbildung 1. PrivacyScore ist gut].",
            ["Siehe [Abbildung 1.", "PrivacyScore ist gut]."],
        ),
        (
            "Siehe \u201eAbbildung 1. PrivacyScore\u201c ist gut.",
            ["Siehe \u201eAbbildung 1.", "PrivacyScore\u201c ist gut."],
        ),
        (
            "Siehe \u00bbAbbildung 1. PrivacyScore\u00ab ist gut.",
            ["Siehe \u00bbAbbildung 1.", "PrivacyScore\u00ab ist gut."],
        ),
        (
            "Siehe Text\u2013Abbildung 1. PrivacyScore ist gut.",
            ["Siehe Text\u2013Abbildung 1.", "PrivacyScore ist gut."],
        ),
        # ... and a label letter, which goes through the same label check (D-719)
        ("Siehe (Anhang F. Müller schrieb es).", ["Siehe (Anhang F.", "Müller schrieb es)."]),
        ("Siehe Anhang F. Müller schrieb es.", ["Siehe Anhang F.", "Müller schrieb es."]),
        # ... the bare form, as before
        (
            "Siehe Abbildung 1. PrivacyScore ist gut.",
            ["Siehe Abbildung 1.", "PrivacyScore ist gut."],
        ),
        # ... a date after the label is read as a date, bracketed or bare, and ends nothing
        ("Es gibt (Tabelle 3. Mai war gut).", ["Es gibt (Tabelle dritter Mai war gut)."]),
        ("Es gibt Tabelle 3. Mai war gut.", ["Es gibt Tabelle dritter Mai war gut."]),
    ],
)
def test_a_bracketed_label_ends_its_sentence_as_the_bare_label(
    text: str, sentences: list[str]
) -> None:
    first, second = _rebuilt_cuts(text, "de")
    assert first == sentences
    # the same on a second run over the script (D-577)
    assert second == sentences


@pytest.mark.parametrize(
    ("text", "sentences"),
    [
        # #2161: English as German (#1313): a label letter with a bracket or quote glued
        # before its label word is no initial (D-719), and ends its sentence as the bare one
        ("See Appendix C. Smith wrote it.", ["See Appendix C.", "Smith wrote it."]),
        ("See (Appendix C. Smith wrote it).", ["See (Appendix C.", "Smith wrote it)."]),
        ("See [Appendix C. Smith wrote it].", ["See [Appendix C.", "Smith wrote it]."]),
        (
            "See “Appendix C. Smith wrote it”.",
            ["See “Appendix C.", "Smith wrote it”."],
        ),
        ("See (Table A. Smith wrote it).", ["See (Table A.", "Smith wrote it)."]),
        # ... before a sentence opener it was cut already (D-744)
        ("See (Appendix C. It lists all).", ["See (Appendix C.", "It lists all)."]),
        # ... an initial after a word that is no label still holds the sentence together
        ("We thank (J. Smith today).", ["We thank (J. Smith today)."]),
    ],
)
def test_a_bracketed_english_label_ends_its_sentence_as_the_bare_label(
    text: str, sentences: list[str]
) -> None:
    first, second = _rebuilt_cuts(text, "en")
    assert first == sentences
    # the same on a second run over the script (D-577)
    assert second == sentences


@pytest.mark.parametrize(
    ("text", "sentences"),
    [
        ("Es gibt Tabelle 3. Mai war gut.", ["Es gibt Tabelle 3.", "Mai war gut."]),
        ("Es gibt (Tabelle 3. Mai war gut).", ["Es gibt (Tabelle 3.", "Mai war gut)."]),
        (
            "Es gibt \u201eTabelle 3. Mai war gut\u201c.",
            ["Es gibt \u201eTabelle 3.", "Mai war gut\u201c."],
        ),
        (
            "Siehe (Abbildung 1. PrivacyScore ist gut).",
            ["Siehe (Abbildung 1.", "PrivacyScore ist gut)."],
        ),
        # ... and a slash, which the steps read as "und", so only printed text shows it
        (
            "Siehe Text/Abbildung 1. PrivacyScore ist gut.",
            ["Siehe Text/Abbildung 1.", "PrivacyScore ist gut."],
        ),
    ],
)
def test_the_cutter_ends_a_glued_label_sentence_where_the_bare_one_ends(
    text: str, sentences: list[str]
) -> None:
    """#1313: on printed text, with no step's reading in between, the cutter ends the
    sentence after a bracketed or quoted label's number as after the bare label's."""
    assert cut(text, language="de") == sentences


def _rebuilt_cuts(text: str, language: str) -> tuple[list[str], list[str]]:
    """The utterances of a first run's script and of a second run over it (D-577)."""
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    context = StepContext(language)
    first = run_steps(document, context, strict=True)
    second = run_steps(rebuilt_from_script(document, first.script()), context, strict=True)
    return (
        [u.text for u in cut_utterances(first.document, first.script())],
        [u.text for u in cut_utterances(second.document, second.script())],
    )


@pytest.mark.parametrize(
    ("language", "printed", "read"),
    [
        ("de", "u. a.", "unter anderem"),
        ("de", "3,5 %", "3 Komma 5 Prozent"),
        ("de", "z. B.", "zum Beispiel"),
        ("de", "am 3. Mai", "dritten Mai"),
        ("de", "5 km/h", "5 Kilometer pro Stunde"),
        ("en", "e.g.", "for example"),
        ("en", "x ≤ 5", "less than or equal to 5"),
        ("en", "10⁻³", "10 to the power of minus 3"),
        ("en", "2.5 m²", "2.5 square metres"),
        # the numbers, units and statistics steps' readings (#616)
        ("en", "95% CI", "confidence interval"),
        ("en", "5 N m", "5 newton metres"),
        # ... in the names of the job's language tag, not of its primary language (#114)
        ("en-US", "5 N m", "5 newton meters"),
        ("en-US", "2.5 m²", "2.5 square meters"),
        ("en", "12/20", "12 out of 20"),
        ("de", "1/2 der", "ein halb der"),
        ("de", "ηp²", "partielles Eta-Quadrat"),
    ],
)
def test_a_long_sentence_is_cut_outside_a_reading_on_both_runs(
    language: str, printed: str, read: str
) -> None:
    """#482: a space between the words of a reading ranks below any other space, so a second
    run, where the reading is plain words, cuts where the first run did. The reading moves
    word by word across the even share of a sentence over the limit with no comma."""
    filler = "die Hörer hörten jede Stelle" if language == "de" else "the people heard every word"
    words = filler.split() * 30
    for before in range(20, 50):
        text = " ".join([*words[:before], printed, *words[: 75 - before]]) + "."
        first, second = _rebuilt_cuts(text, language)
        assert len(first) == 2, text
        assert first == second, f"{text}\n{first}\n{second}"
        assert read in first[0] or read in first[1], first  # the reading is not cut


_UA = "aaaa bbbb cccc unter anderem dddd eeee ffff"
_BRACKET_UA = "aaaa bbbb (cccc dddd) unter anderem eeee ffff gggg"
_SEMICOLON_UA = "(aaaa bbbb cccc dddd; eeee)unter anderem(ffff)"


@pytest.mark.parametrize(
    ("text", "max_chars", "plain", "read"),
    [
        # the even share falls on "unter | anderem": the cut goes before "unter" or after
        # "anderem", whichever is nearer
        (_UA, 24, "aaaa bbbb cccc unter ", "aaaa bbbb cccc "),
        (_UA, 42, "aaaa bbbb cccc unter ", "aaaa bbbb cccc unter anderem "),
        # with nothing else to take, a space inside the reading is still a place
        ("unter anderem", 9, "unter ", "unter "),
        # ... and it beats every place inside a bracket
        ("(aaaa bbbb)unter anderem(cccc dddd)", 30, "(aaaa bbbb)unter ", "(aaaa bbbb)unter "),
        # ... even a semicolon inside one, nearer the even share
        (_SEMICOLON_UA, 36, _SEMICOLON_UA[:33], _SEMICOLON_UA[:33]),
        (_BRACKET_UA, 28, "aaaa bbbb (cccc dddd) unter ", "aaaa bbbb (cccc dddd) "),
    ],
)  # fmt: skip
def test_a_space_inside_a_reading_ranks_after_every_other_space(
    text: str, max_chars: int, plain: str, read: str
) -> None:
    counts = _counts(text)
    for readings, part in ((None, plain), (_readings("de"), read)):
        assert (
            text[: _cut_point(text, counts, max_chars, None, frozenset(), _PAIRS_DE, readings)]
            == part
        )


@pytest.mark.parametrize(
    ("language", "text", "joined"),
    [
        ("de", "aaa 3 Komma 5 Prozent bbb", ["aaa | 3", "3 | Komma", "Komma | 5", "5 | Prozent"]),
        ("de", "aaa unter anderem bbb", ["unter | anderem"]),
        ("de", "aaa Kilometer pro Stunde bbb", ["Kilometer | pro", "pro | Stunde"]),
        ("de", "aaa kleiner oder gleich bbb", ["kleiner | oder", "oder | gleich"]),
        ("de", "aaa zehn hoch minus drei", ["hoch | minus"]),
        ("de", "am dritten Mai bbb", ["dritten | Mai"]),
        ("en", "aaa for example bbb", ["for | example"]),
        ("en", "aaa square metres bbb", ["square | metres"]),
        ("en", "aaa degrees Celsius bbb", ["degrees | Celsius"]),
        ("de", "aaa Grad Celsius bbb", ["Grad | Celsius"]),
        ("en", "aaa R squared bbb", ["R | squared"]),
        ("en", "a less than or equal to b", ["less | than", "than | or", "or | equal",
                                             "equal | to"]),
        ("en", "a to the power of minus b", ["to | the", "the | power", "power | of",
                                             "of | minus"]),
        ("en", "on the third May bbb", ["third | May"]),
        # ... "may" the verb is no month, and plain words join nothing
        ("en", "it may rain here", []),
        ("de", "die Hörer hörten es", []),
        # German writes "Quadrat" into the unit ("Quadratmeter"): alone it joins nothing
        ("de", "das Quadrat hier", []),
        # a reading inside a longer word is none ("in Verbindung mit", "that is")
        ("de", "aaa darin Verbindung mit bbb", []),
        ("en", "aaa that isotope bbb", []),
        # the reading of "u. a." before a year, the singular unit name, both powers' words
        ("de", "aaa und andere bbb", ["und | andere"]),
        ("en", "aaa degree Celsius bbb", ["degree | Celsius"]),
        ("en", "aaa x cubed bbb", ["x | cubed"]),
        ("en", "aaa x squaredness bbb", []),  # a power's word is a whole word
        ("en", "aaa cubic metres bbb", ["cubic | metres"]),
        ("en", "a 10 to the power of 6", ["a | 10", "10 | to", "to | the", "the | power",
                                          "power | of", "of | 6"]),
        # a joining word joins on both sides, however many follow (#616)
        ("en", "aaa joules per kilogram per kelvin", ["joules | per", "per | kilogram",
                                                     "kilogram | per", "per | kelvin"]),
        ("en", "aaa metres per second squared", ["metres | per", "per | second",
                                                 "second | squared"]),
        ("en", "aaa watts per square metre", ["watts | per", "per | square", "square | metre"]),
        # units side by side, fractions, statistics symbols
        ("en", "aaa newton metres bbb", ["newton | metres"]),
        ("en", "aaa electronvolt angstroms bbb", ["electronvolt | angstroms"]),
        ("en", "aaa newton metre seconds bbb", ["newton | metre", "metre | seconds"]),
        ("en", "aaa 12 out of 20 bbb", ["aaa | 12", "12 | out", "out | of", "of | 20",
                                        "20 | bbb"]),
        ("en", "aaa out of reach", []),  # "out of" between numbers only
        # a unit read only after "per" joins no unit name ("Tag", "Jahr"; English also lists
        # "day" for "d", so "second | day" is joined)
        ("de", "jede Minute Jahr für Jahr", []),
        ("en", "on the second day", ["second | day"]),
        ("en", "ask the Mayor", []),  # a month is a whole word
        ("en", "aaa confidence intervals bbb", ["confidence | intervals"]),
        ("en", "aaa odds ratio bbb", ["odds | ratio"]),
        ("en", "aaa partial eta squared bbb", ["partial | eta", "eta | squared"]),
        ("de", "aaa ein Drittel bbb", ["ein | Drittel"]),
        ("de", "aaa partielles Eta-Quadrat bbb", ["partielles | Eta-Quadrat"]),
        ("de", "aaa R Quadrat bbb", ["R | Quadrat"]),
        ("de", "aaa Odds Ratio bbb", ["Odds | Ratio"]),
        # at the very start and the very end of the text
        ("de", "unter anderem bbb", ["unter | anderem"]),
        ("de", "5 Komma 3", ["5 | Komma", "Komma | 3"]),
        ("en", "aaa per s", ["aaa | per", "per | s"]),
    ],
)  # fmt: skip
def test_the_spaces_that_join_a_reading_are_found_from_the_text(
    language: str, text: str, joined: list[str]
) -> None:
    found = _joined(text, len(text), _readings(language))
    assert [f"{text[:i].split()[-1]} | {text[i:].split()[0]}" for i in sorted(found)] == joined


@pytest.mark.parametrize(
    ("text", "last", "joined"),
    [
        ("aaa unter anderem bbb", 9, []),  # "unter | anderem" is place 10
        ("aaa unter anderem bbb", 10, ["unter | anderem"]),
        ("aaa 3 Komma 5", 5, ["aaa | 3"]),  # "3 | Komma" is place 6
    ],
)
def test_no_joined_place_is_past_the_last_place(text: str, last: int, joined: list[str]) -> None:
    """`_joined` looks one reading past `last` to find a reading that starts before it, but
    returns no place after `last`."""
    found = _joined(text, last, _readings("de"))
    assert [f"{text[:i].split()[-1]} | {text[i:].split()[0]}" for i in sorted(found)] == joined


# ---- a cut where every place near the even share lies inside a reading (#613) -------------


@pytest.mark.parametrize("times", range(30, 40))
def test_a_cut_among_readings_only_is_the_same_on_both_runs(times: int) -> None:
    """#613: every place near the even share is inside a reading ("um 13 Uhr 30 um 13 Uhr 30
    ...", joined by their numbers). A first run moved its cut out of the replacement it fell
    in, a second run, where the readings are plain words, could not; now both cut alike."""
    text = "Die Hörer hörten jeden Teil " + " ".join(["um 13:30 Uhr"] * times) + " im Raum."
    first, second = _rebuilt_cuts(text, "de")
    assert len(first) == 2, first
    assert first == second, f"{text}\n{first}\n{second}"


_LE = "aaaa " + "b" * 30 + " kleiner oder gleich " + "c" * 50 + " dd"


@pytest.mark.parametrize(
    ("text", "max_chars", "plain", "read"),
    [
        # the only places that fit and leave no short part are inside "kleiner oder gleich":
        # the cut moves to the reading's nearer edge, though that leaves a short part
        (_LE, 50, _LE[: _LE.index("oder")], _LE[: _LE.index("kleiner")]),
        # ... and stays inside when no edge is within a reading's length
        ("aa " + "3 Komma 5 Prozent " * 8 + "bb", 60, None, None),
    ],
)  # fmt: skip
def test_a_cut_inside_a_reading_moves_to_its_nearer_edge(
    text: str, max_chars: int, plain: str | None, read: str | None
) -> None:
    counts = _counts(text)
    got = _cut_point(text, counts, max_chars, None, frozenset(), _PAIRS_DE, _readings("de"))
    if read is None:
        assert got in _joined(text, got, _readings("de")), text[:got]
    else:
        assert text[:got] == read
        assert text[: _cut_point(text, counts, max_chars, None, frozenset(), _PAIRS_DE)] == plain


# random long sentences dense with readings, units, operators and powers (#613, as the probe
# of #482 made them)
_DENSE = {
    "de": (
        "die Hörer", "hörten", "jeden Teil", "der Aufnahme", "im stillen Raum", "z. B.",
        "3,5 %", "Abb. 2", "und", "dass", "weil", "d. h.", "i. V. m.", "e. V.", "ca. 20 min",
        "Nr. 5", "oder", "die", "wie", "am 3. Mai 2019", "u. a.", "aber", "5 km/h", "10 mg/kg",
        "um 13:30 Uhr", "im Jahr 1998", "p < 0,05", "10\u207b\u00b3", "2 bis 3", "x \u2264 5",
        "S. 12 f.", "usw. und", "2,5 m\u00b2", "vgl. Kap. 3", "o. Ä.", "bzw.",
        "1.234 Fälle", "Mio. Euro", "\u22125 \u00b0C", "um 10 Uhr",
    ),
    "en": (
        "the listeners", "heard", "every part", "of the recording", "in the quiet room",
        "e.g.", "3.5 %", "Fig. 2", "and", "which", "because", "i.e.", "approx. 20 min",
        "No. 5", "or", "that", "while", "on 3 May 2019", "et al.", "but", "5 km/h", "10 mg/kg",
        "at 13:30", "in 1998", "p < .05", "10\u207b\u00b3", "2 to 3", "x \u2264 5",
        "cf. Sec. 3", "vs.", "1,234 cases", "\u22125 \u00b0C", "2.5 m\u00b2", "w.r.t.", "s.t.",
        "\u00b12", "\u2265 3",
    ),
}  # fmt: skip


@pytest.mark.deep
@pytest.mark.parametrize("seed", [1, 2])
@pytest.mark.parametrize("marks", [False, True], ids=["words", "commas-and-dashes"])
@pytest.mark.parametrize("language", ["en", "de"])
def test_at_most_one_sentence_in_a_hundred_is_cut_differently_on_a_second_run(
    language: str, marks: bool, seed: int
) -> None:
    """#613: of random long sentences dense with readings, without and with commas, ";" and
    dashes, at most 1 % are cut differently on a second run among those whose script is the
    same on both runs, and at most 1 % are cut differently from the same script cut as plain
    words (the cutter alone). A script that differs is another rule's (D-577), not the cut's.
    300 sentences per seed in the nightly run."""
    rng = random.Random(seed)  # noqa: S311 (a fixed seed for a repeatable probe, not secrecy)
    count = 300 if os.environ.get("HYPOTHESIS_PROFILE") == "nightly" else 6
    pool = list(_DENSE[language]) + ([",", ";", "\u2013"] if marks else [])
    context = StepContext(language)
    same_script = cut_moves = plain_moves = 0
    for _ in range(count):
        words = " ".join(rng.choice(pool) for _ in range(rng.randint(40, 140)))
        opener = "Wir " if language == "de" else "We "
        text = opener + words.replace(" ,", ",").replace(" ;", ";") + "."
        document = make_document([(BlockKind.PARAGRAPH, text)], language)
        first = run_steps(document, context, strict=True)
        rebuilt = rebuilt_from_script(document, first.script())
        second = run_steps(rebuilt, context, strict=True)
        cuts = [u.text for u in cut_utterances(first.document, first.script())]
        again = [u.text for u in cut_utterances(second.document, second.script())]
        plain = [u.text for u in cut_utterances(rebuilt, apply_edits(rebuilt, []))]
        if spoken_text(first.script()) == spoken_text(second.script()):
            same_script += 1
            cut_moves += cuts != again
        plain_moves += cuts != plain
    assert cut_moves <= same_script // 100, f"{cut_moves} of {same_script}"
    assert plain_moves <= count // 100, f"{plain_moves} of {count}"


def test_a_comma_at_the_limit_before_a_clause_opener_is_a_clause_cut() -> None:
    """#533 (1): the window holds the word after the last place that fits, so a comma right
    before the limit ranks as a clause cut when "which" follows past the limit, over a plain
    comma nearer the even share."""
    text = "a" * 44 + ", " + "b" * 12 + ", which " + "c " * 30 + "d."
    parts = cut(text, max_chars=60)
    assert parts[0] == "a" * 44 + ", " + "b" * 12 + ","


def test_no_utterance_is_over_the_limit_when_the_text_holds_long_white_space_runs() -> None:
    """#533 (2): white space runs count as one space, so a window of many characters may hold
    exactly the limit; it is widened until it holds more, never taken as the whole rest."""
    text = "aaaa" + " " * 13 + "bbbbb" + " cccc dddd eeee ffff."
    parts = cut(text, max_chars=10)
    assert all(len(part) <= 10 for part in parts)
    assert " ".join(parts) == "aaaa bbbbb cccc dddd eeee ffff."


def test_the_even_share_counts_the_space_at_each_cut_once() -> None:
    """#533 (3): what is left of a sentence after a cut is its rest without the space at the
    cut, so the next part gets its even share of exactly that."""
    text = (
        "wwwwx, " + " ".join(["vvvv"] * 7)[:-4] + "vvvvy, " + " ".join(["uuuu"] * 12)[:-4]
        + "uuuuz, tttt tttt."
    )  # fmt: skip
    assert [len(part) for part in cut(text, max_chars=60)] == [43, 34, 37]


def test_on_a_tie_the_later_cut_wins() -> None:
    """#533 (4): two places as near the even share: the later one, so the first part is the
    longer one."""
    text = "wwwwx, vvvvy, " + " ".join(["uuuu"] * 9)[:-4] + "uuuuz, " + " ".join(["tttt"] * 6) + "."
    assert [len(part) for part in cut(text, max_chars=60)] == [48, 42]


def test_a_cut_inside_a_replacement_too_long_for_one_call_ends_at_its_end() -> None:
    """#533 (5): a replacement longer than the limit is cut where it must be; the part that
    then starts inside it ends at the replacement's end when that fits."""
    document = make_document([(BlockKind.PARAGRAPH, "x aaaa bbbb.")])
    edit = Edit(Span(0, 0, 1), EditKind.REPLACE, "r", "x", replacement="one two three four")
    utterances = cut_utterances(document, apply_edits(document, [edit]), max_chars=10)
    assert [u.text for u in utterances] == ["one two", "three four", "aaaa bbbb."]


def test_a_sentence_too_short_for_two_parts_of_40_is_cut_at_its_best_place() -> None:
    """#533 (6): no cut of a 61-character sentence leaves two parts of 40 characters, so the
    best kind of place wins (a comma), even though it leaves a part of 20; a part of 30 is
    no fair part."""
    text = "wwwwx, vvvvy, uuuuz, " + " ".join(["tttt"] * 8) + "."
    assert [len(part) for part in cut(text, max_chars=60)] == [20, 40]


def test_a_cut_that_leaves_two_parts_of_40_is_fair() -> None:
    """#533 (7): a space that leaves two parts of exactly 40 characters beats a comma that
    leaves a part of 20."""
    text = "wwwwx, vvvvy, uuuuz, " + " ".join(["tttt"] * 12) + "."
    assert [len(part) for part in cut(text, max_chars=60)] == [40, 40]


# ---- nothing to speak (#652) ---------------------------------------------------------------

# every shape of #652 (criterion 6): dashes, bullets, quote marks, brackets, and a mix
UNSPOKEN_SHAPES = [
    "-", "\u2013", "\u2014", "\u2022", "\u00b7", "\u201e", "\u201c", '"', "(", ")", "[", "]",
    "\u2013 \u2022",
]  # fmt: skip


def blocks_cut(texts: list[str], language: str = "en") -> list[Utterance]:
    """The utterances of a document of one paragraph per text, as printed."""
    document = make_document([(BlockKind.PARAGRAPH, text) for text in texts], language)
    return list(cut_utterances(document, apply_edits(document, []), language))


@pytest.mark.parametrize(
    ("said", "spoken", "left_out"),
    [
        (["- One?", "Two?"], "- One? - Two? -", True),
        (["One."], "• One. ( )", True),
        (["One.", "Two."], "One. Two.", True),
        (["stateof"], "state-of", False),  # an in-word hyphen lost
        (["He said Stop."], 'He said "Stop."', False),  # quote marks lost mid-sentence
        (["a b,"], "a, b", False),  # a comma moved
        (["See Table 2."], "See (Table 2).", False),  # brackets lost around words
        (["Two.", "One."], "One. Two.", False),  # out of order
        (["One. x"], "One.", False),  # something added
    ],
)
def test_only_gaps_with_nothing_to_say_count_as_left_out(
    said: list[str], spoken: str, left_out: bool
) -> None:
    """The check the property tests use (#652): a gap left out between whole
    utterances must say nothing; any other loss, move or addition fails."""
    assert only_unspoken_left_out(said, spoken) is left_out


@pytest.mark.parametrize("shape", [*UNSPOKEN_SHAPES, " ", "\u2023 \u25e6 \u25aa", "\u2026", ".?!"])
def test_dashes_bullets_quotes_and_brackets_are_unspoken(shape: str) -> None:
    assert unspoken(shape)


@pytest.mark.parametrize("text", ["a", "7", "%", "\u00a7", "&", "*", "+", "=", "\u20ac", "- a"])
def test_a_letter_a_digit_or_a_symbol_with_a_reading_is_spoken(text: str) -> None:
    assert not unspoken(text)


@pytest.mark.parametrize("shape", UNSPOKEN_SHAPES)
def test_a_block_of_only_an_unspoken_shape_gives_no_utterance(shape: str) -> None:
    """#652 (1): a block with nothing to speak has no neighbour in its block: it is dropped."""
    utterances = blocks_cut(["First item.", shape, "Second item."])
    assert [u.text for u in utterances] == ["First item.", "Second item."]
    assert [u.span.block for u in utterances] == [0, 2]


@pytest.mark.parametrize("shape", UNSPOKEN_SHAPES)
def test_an_unspoken_shape_on_its_own_line_is_never_a_sentence(shape: str) -> None:
    """#652 (1, 6): on a line between two sentences, after one, or before one, the shape is no
    utterance of its own, and nothing is lost but the shape."""
    for text in (
        f"One is here.\n{shape}\nTwo is here.",
        f"One is here.\n{shape}",
        f"{shape}\nOne is here.",
    ):
        said = cut(text)
        assert said, text
        assert not any(unspoken(utterance) for utterance in said), (text, said)
        assert "".join(said).replace(" ", "").replace(shape.replace(" ", ""), "") == (
            text.replace("\n", "").replace(" ", "").replace(shape.replace(" ", ""), "")
        )


@pytest.mark.parametrize("marker", ["-", "\u2013", "\u2014", "\u2022", "\u00b7", "\u2023"])
def test_a_list_marker_on_a_new_line_starts_the_item_it_leads(marker: str) -> None:
    """#652 (3): the marker that opens a list line goes with its own line, not to the end of
    the line before it."""
    text = f"{marker} Is it one?\n{marker} Is it two?\n{marker} Is it three?"
    assert cut(text) == [f"{marker} Is it one?", f"{marker} Is it two?", f"{marker} Is it three?"]


def test_a_dash_on_the_line_after_a_sentence_leads_the_next_line() -> None:
    """#652 (3, 5): the reported shape in one block: the middle dash stands on a line of its
    own; it leads the question after it, and nothing trails a question mark."""
    text = (
        "- Welche Räume stehen offen?\n-\nWelche Hürden treten auf?\n- Mit wem lässt sich planen?"
    )
    assert cut(text, language="de") == [
        "- Welche Räume stehen offen?",
        "- Welche Hürden treten auf?",
        "- Mit wem lässt sich planen?",
    ]


def test_a_list_marker_ending_a_block_leads_nothing_there_and_is_dropped() -> None:
    """#652 (1, 3): the handout's layout put the dash of the next item at the end of the line
    before; it leads nothing in its block, so it is not read and not highlighted: the
    sentence ends at its question mark."""
    document = make_document([(BlockKind.PARAGRAPH, "Welche Hürden treten auf?\n-")], "de")
    [utterance] = cut_utterances(document, apply_edits(document, []))
    assert utterance.text == "Welche Hürden treten auf?"
    assert utterance.span == Span(0, 0, len("Welche Hürden treten auf?"))


def test_a_dash_inside_a_line_is_no_list_marker() -> None:
    """Only a marker at the start of a line opens a sentence: an inline dash after a question
    goes on with it, as before."""
    assert cut("Was nun? \u2013 das bleibt offen.", language="de") == [
        "Was nun? \u2013 das bleibt offen."
    ]


def test_an_unspoken_part_of_a_long_sentence_is_dropped_and_the_limit_holds() -> None:
    """#652 (1): at 5 characters the length cut makes "aaaa", "\u2013" and "bbbb." of this
    sentence; the dash alone gives no utterance, the parts around it keep the limit and their
    words, and the one after it still continues the sentence (its span starts after the
    dash, which stays inside the sentence on the page)."""
    text = "aaaa \u2013 bbbb."
    document = make_document([(BlockKind.PARAGRAPH, text)])
    utterances = cut_utterances(document, apply_edits(document, []), max_chars=5)
    assert [(u.text, u.span, u.continues) for u in utterances] == [
        ("aaaa", Span(0, 0, 4), False),
        ("bbbb.", Span(0, 7, 12), True),
    ]


@given(scripts(), st.integers(1, 80), st.sampled_from(["en", "de"]))
def test_no_utterance_is_only_unspoken_characters(
    case: tuple[Document, tuple[ScriptPiece, ...]], max_chars: int, language: str
) -> None:
    """#652 (1): whatever the text, the voice is never given something with nothing to say."""
    document, script = case
    for utterance in cut_utterances(document, script, language, max_chars):
        assert utterance.pause or not unspoken(utterance.text), utterance


def test_a_code_block_read_as_printed_is_cut_by_its_lines_only():
    # #292: a code line is no sentence, so a full stop and a capital inside it cut nothing,
    # and a line with nothing to say gives no utterance and leads no line after it
    text = "x = obj.Run()\n}\n\n  y = 2. Z = 3\n"
    document = make_document([(BlockKind.CODE, text)])
    said = cut_utterances(document, apply_edits(document, []))
    assert [u.text for u in said] == ["x = obj.Run()", "y = 2. Z = 3"]
    assert [document.text_of(u.span) for u in said] == ["x = obj.Run()", "y = 2. Z = 3"]
    assert not any(u.continues for u in said)


def test_a_long_code_line_is_still_cut_to_fit_the_voice():
    line = " ".join(f"v{n}" for n in range(60))
    document = make_document([(BlockKind.CODE, f"{line}\nend()")])
    said = cut_utterances(document, apply_edits(document, []), max_chars=100)
    assert all(len(u.text) <= 100 for u in said)
    assert " ".join(u.text for u in said) == f"{line} end()"
    assert said[-1].text == "end()"
    assert not said[-1].continues


@pytest.mark.parametrize("brk", ["\r\n", "\r", "\n", "\u2028"])
def test_a_code_block_is_cut_at_every_kind_of_line_break(brk):
    text = f"a = 1{brk}b = 2{brk}{brk}c = 3"
    document = make_document([(BlockKind.CODE, text)])
    said = cut_utterances(document, apply_edits(document, []))
    assert [u.text for u in said] == ["a = 1", "b = 2", "c = 3"]
    assert [document.text_of(u.span) for u in said] == ["a = 1", "b = 2", "c = 3"]


def test_a_line_break_inside_a_replacement_in_code_is_no_cut():
    # a replacement is read whole (#292), as a sentence end inside one is no cut
    document = make_document([(BlockKind.CODE, "a = f(x)\nb = 2")])
    edit = Edit(Span(0, 4, 8), EditKind.REPLACE, "test", "test", replacement="f\nof x")
    said = cut_utterances(document, apply_edits(document, [edit]))
    assert [u.text for u in said] == ["a = f of x", "b = 2"]
