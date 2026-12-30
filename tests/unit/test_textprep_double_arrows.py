# ruff: noqa: RUF001, RUF003
# (the minus sign is one of the signs next to the arrows)
"""A long double arrow printed as "=" and an arrow (#590): one arrow in both languages, on
both runs. The voices read "=⇒" as "equals" ("gleich"), which flips the meaning. Between two
operands the arrows are read as words, since the voices say nothing for them (#796)."""

import re

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from sci2audio.core import BlockKind, apply_edits
from sci2audio.testing import check_text_step, make_document, rebuilt_from_script
from sci2audio.textprep import Category, StatisticsStep, StepContext, run_steps, spoken_text


def first_and_second_run(text: str, language: str) -> tuple[str, str]:
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    context = StepContext(language)
    first = run_steps(document, context, strict=True)
    assert not first.problems
    second = run_steps(rebuilt_from_script(document, first.script()), context, strict=True)
    return spoken_text(first.script()), spoken_text(second.script())


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        ("en", "So A =⇒ B, and C⇐=D iff P ⇐=⇒ Q.",
         "So A implies B, and C is implied by D if and only if P if and only if Q."),
        ("en", "Then X=⇒Y and Y ⇐⇒ Z.", "Then X implies Y and Y if and only if Z."),
        ("de", "Also gilt A =⇒ B und C⇐=D.", "Also gilt A daraus folgt B und C folgt aus D."),
        ("de", "Dann gilt P ⇐=⇒ Q und X=⇒Y.",
         "Dann gilt P genau dann, wenn Q und X daraus folgt Y."),
        ("de", "Für x =⇒ 3 gilt y ⇐= 5.", "Für x daraus folgt 3 gilt y folgt aus 5."),
    ],
)  # fmt: skip
def test_a_pieced_double_arrow_is_one_arrow_on_both_runs(
    language: str, printed: str, said: str
) -> None:
    first, second = first_and_second_run(printed, language)
    assert first == said
    assert second == first


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        ("en", "If A ⇒ B, then B ⇐ A and A ⇔ A.",
         "If A implies B, then B is implied by A and A if and only if A."),
        ("en", "So f(x)⇒g(x) and [a]⇔¬b.", "So f(x) implies g(x) and [a] if and only if not b."),
        ("en", "Also p => q, p <=> q and p =>\nq.",
         "Also p implies q, p if and only if q and p implies q."),
        ("en", "A ⇒ B ⇒ C", "A implies B implies C"),
        ("en", "1234 ⇒ A and A ⇒ ¬B", "1234 implies A and A implies not B"),  # no count "1,234"
        ("en", "A ⇒\n=> B", "A implies implies B"),  # the reading takes the line break along
        ("de", "Wenn A ⇒ B, dann B ⇐ A und A ⇔ A.",
         "Wenn A daraus folgt B, dann B folgt aus A und A genau dann, wenn A."),
        ("de", "Also p => q und p <=> q.", "Also p daraus folgt q und p genau dann, wenn q."),
        ("de", "Für 1234 ⇒ A gilt B.", "Für 1234 daraus folgt A gilt B."),
    ],
)  # fmt: skip
def test_an_arrow_between_two_operands_is_read_as_words_on_both_runs(
    language: str, printed: str, said: str
) -> None:
    """#796: the voices say nothing for "⇒", "⇐" and "⇔"; the listener heard "A B"."""
    first, second = first_and_second_run(printed, language)
    assert first == said
    assert second == first


@pytest.mark.parametrize("language", ["en", "de"])
@pytest.mark.parametrize(
    "printed",
    [
        "⇒ faster training",  # a list bullet
        "Results:\n⇒ faster\n⇒ smaller",  # bullets at line starts
        "Results: ⇒ faster.",  # after a colon
        "It shows it. ⇔",  # alone at the end
        "⇔",  # a figure label
        "A ⇒",  # no operand after it
        "x ==> y, a >=> b, c =>> d, e <==> f",  # ASCII runs that are no arrow of #796
        "a=>",
    ],
)
def test_an_arrow_standing_alone_is_not_read_as_a_word(language: str, printed: str) -> None:
    """#796: a lone arrow is no sentence word; it is left as printed (the voice is silent)."""
    first, second = first_and_second_run(printed, language)
    assert first == " ".join(printed.split())
    assert second == first


@pytest.mark.parametrize("language", ["en", "de"])
def test_an_ascii_arrow_in_a_code_block_is_not_read(language: str) -> None:
    """#796: "=>" in code (a JavaScript arrow function) stays code, also with the code notice
    switched off, when the code block's text is read as printed."""
    document = make_document([(BlockKind.CODE, "const f = x => x + 1;")], language)
    off = frozenset({Category.CODE, Category.FOOTNOTE_TEXTS})
    context = StepContext(language, switched_off=off)
    assert StatisticsStep().find(document, context) == []
    run = run_steps(document, context, switched_off=off, strict=True)
    assert spoken_text(apply_edits(document, run.accepted)) == "const f = x => x + 1;"


def test_each_arrow_edit_quotes_the_printed_arrow() -> None:
    document = make_document([(BlockKind.PARAGRAPH, "A =⇒ B")], "en")
    [edit] = StatisticsStep().find(document, StepContext("en"))
    assert (edit.span.start, edit.span.end, edit.replacement) == (1, 5, " implies ")
    assert edit.reason == '"=⇒" read as "implies"'


_PIECES = ["A", "B", "p", "q", "y", "3.5", "f(x)", "(p", "q)", "[a]", "¬b", "is", "where", "Der",
           "⇒", "⇐", "⇔", "=⇒", "⇐=", "⇐=⇒", "⇐⇒", "=>", "<=>", "==>", "->",
           "=", "<", "≤", "±", "−", ":", ".", ",", "%", "¨"]  # fmt: skip
_GAPS = ["", " ", " ", "\n", "\u00a0", "\u00ad", "\u00ad\n"]


@st.composite
def arrow_texts(draw: st.DrawFn) -> str:
    parts = []
    for _ in range(draw(st.integers(1, 10))):
        parts += [draw(st.sampled_from(_PIECES)), draw(st.sampled_from(_GAPS))]
    return "".join(parts)


@given(arrow_texts(), st.sampled_from(["en", "de"]))
@example("e.g.=1", "en")  # #972
@example("cf.\u21d2A", "en")  # #972
@example("A \u21d0==> 3x", "de")  # #984
@example("A \u21d0==> 3x", "en")  # #984
@example("A > 3x", "en")  # #988
@example("e.g. < 3x", "en")  # #988
@example("A = \u2212 3x", "en")  # #997
@example("AA\u00a8cf. \u21d2 marks", "en")  # #1742: "AA\u00a8compare" is no prose word
@example("A\u21d2\u00a8\u00a8A", "en")  # #1913: a doubled accent is no end of the operand
@example("A\u21d2\u00a8\u00a8A", "de")  # #1913
@example("A=>\u00acb", "en")  # #2703
@example("\u00acA\u00b9", "en")  # #2703
@example("<\u00acb", "en")  # #2703: "<" stays before a sign, and so does the sign
def test_arrows_and_signs_read_the_same_on_a_second_run(text: str, language: str) -> None:
    """D-577 for #796: whether an arrow is read depends on nothing a first run changes."""
    first, second = first_and_second_run(text, language)
    assert second == first


# an arrow before negation signs, citations the citations step removes or reads, join words
# and what follows them (#1246, #1302), and prose words that name an arrow (#2179)
_CITED_PIECES = ["A", "B", "⇒", "⇔", "¬", "[1]", "[2]", "[12, p. 3]", "[1, S. 3]",
                 "(Smith, 2019)", "(Müller 2019)", "[Smith et al. 2019]", "and", "und", "or",
                 "oder", "bzw.", "&", ",", ";", ".", "∗",
                 "the arrow", "holds"]  # fmt: skip


@st.composite
def cited_arrow_texts(draw: st.DrawFn) -> str:
    parts = []
    for _ in range(draw(st.integers(1, 10))):
        parts += [draw(st.sampled_from(_CITED_PIECES)), draw(st.sampled_from(["", " ", " "]))]
    return "".join(parts)


@given(cited_arrow_texts(), st.sampled_from(["en", "de"]))
@example("A ⇒ ¬[1] ⇒ B.", "en")  # #1302: the arrow after the citation is a word then
@example("A ⇒ ¬[1] or [2].", "en")  # #1302: a pair joined by "or" is read
@example("A ⇒ ¬[1] bzw. [2].", "de")
@example("B ⇒ (Müller 2019), or [2] here", "en")  # a join word before a comma joins the list
@example("B ⇐ [Smith et al. 2019]\n& [B] here", "de")  # "&" with a bracket after it (#1896)
@example("\u00ac[12, p. 3]A", "en")  # #2703
@example("\u00ac[1, S. 3]A", "de")  # #2703
@example("\u00ac(Smith, 2019)A", "en")  # #2703
@example("A(Smith, 2019)\u2217", "en")  # #3063: the star is on the letter then
@example("A [1]\u2217", "en")
@example("A[1]\u2217[1]", "en")
@example("A (Smith, 2019)\u2217", "de")
@example("\u00ac[1]&[1]A", "en")  # #3087
@example("A [12, p. 3]\u2217", "en")  # #3098
@example("A ==\u00acb", "en")  # #3101
@example(",[1][1]\u2217,", "en")  # the star is alone then, in no bracket
@example("\u00ac[1] und [1]A AAA", "de")  # #3122: a pair of citations after the sign
def test_an_arrow_before_citations_reads_the_same_on_a_second_run(text: str, language: str) -> None:
    """D-577 for #1302: whether the citations after an arrow leave it an operand depends on
    nothing a first run changes."""
    first, second = first_and_second_run(text, language)
    assert second == first


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        ("en", "⇐=[1]", "⇐"),
        ("en", "⇐= [1]", "⇐"),
        ("en", "⇐==[1].", "⇐."),
        ("en", "⇐[1]", "⇐"),
        ("en", "⇐ [1]", "⇐"),
        ("en", "A ⇐= B [1].", "A is implied by B."),
        ("en", "A ⇐= [5] B.", "A is implied by B."),
        ("en", "A ⇐ [5] B.", "A is implied by B."),
        ("de", "⇐=[1]", "⇐"),
        ("de", "Ein Pfeil ⇐= [5] steht.", "Ein Pfeil ⇐ steht."),
        ("de", "Ein Pfeil ⇐ [5] steht.", "Ein Pfeil ⇐ steht."),
    ],
)  # fmt: skip
def test_a_citation_after_a_pieced_left_arrow_goes_as_after_one_glyph(
    language: str, printed: str, said: str
) -> None:
    """#1408: the "=" of "⇐=" is a piece of the arrow, no maths sign, so the citation after it
    goes on the first run as it does after the "⇐" a second run sees."""
    assert first_and_second_run(printed, language) == (said, said)


_EDITIONS = {
    "en": "Ruthard (1988/2019) describes it. ",
    "de": "Ruthard (1988/2019) beschreibt es. ",
}
_READ = {"en": "Ruthard describes it. ", "de": "Ruthard beschreibt es. "}


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        # the square-bracket test: "←−" is the sign "←", so the bracket stays as after "←"
        ("en", "x ←− [1] y", "x ← [1] y"),
        ("en", "x ←−− [1] y", "x ← [1] y"),
        ("en", "x←− [1] y", "x← [1] y"),
        ("de", "x ←− [1] y", "x ← [1] y"),
        # unchanged: the one glyph, a right arrow, "⇐=" (#1408), a plain minus sign
        ("en", "x ← [1] y", "x ← [1] y"),
        ("en", "x −→ [1] y", "x → [1] y"),
        ("en", "x ⇐= [1] y", "x is implied by y"),
        ("en", "x ⇐ [1] y", "x is implied by y"),
        ("en", "x − [1] y", "x − y"),
        # the page-pair test, in a document citing two editions: "⇐=" is "⇐", so the pair
        # goes as after "⇐"
        ("en", _EDITIONS["en"] + "⇐= (153/150)", _READ["en"] + "⇐"),
        ("en", _EDITIONS["en"] + "⇐== (153/150)", _READ["en"] + "⇐"),
        ("de", _EDITIONS["de"] + "⇐= (153/150)", _READ["de"] + "⇐"),
        ("en", _EDITIONS["en"] + "A ⇐= (153/150) B", _READ["en"] + "A is implied by B"),
        ("en", _EDITIONS["en"] + "A ⇐ (153/150) B", _READ["en"] + "A is implied by B"),
        # unchanged: the one glyph, the left arrow "←" printed whole or in pieces, a sign
        ("en", _EDITIONS["en"] + "⇐ (153/150)", _READ["en"] + "⇐"),
        ("en", _EDITIONS["en"] + "←− (153/150)", _READ["en"] + "← (153/150)"),
        ("en", _EDITIONS["en"] + "← (153/150)", _READ["en"] + "← (153/150)"),
        ("en", _EDITIONS["en"] + "x = (153/150)", _READ["en"] + "x equals (153/150)"),
        ("en", _EDITIONS["en"] + "x − (153/150)", _READ["en"] + "x − (153/150)"),
    ],
)  # fmt: skip
def test_a_bracket_after_a_pieced_left_arrow_is_judged_on_the_one_arrow(
    language: str, printed: str, said: str
) -> None:
    """#2180: the numbers step reads a left arrow printed in pieces as its one arrow ("←" and
    "⇐"), so whether the bracket after it is a citation is decided on that one arrow, not on
    how the PDF split it."""
    assert first_and_second_run(printed, language) == (said, said)


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        ("en", "⇐ [1] [2]⇒", "⇐ ⇒"),
        ("en", "⇐[Smith et al. 2019]⇒,", "⇐ ⇒,"),
        ("en", "⇐ (Müller 2019)⇒", "⇐ ⇒"),
        ("en", "⇐ [1]=", "⇐ ="),
        ("en", "⇐[1]⇒", "⇐ ⇒"),
        ("en", "⇐= [1]⇒", "⇐ ⇒"),
        ("en", "⇐ [1]=⇒", "⇐ ⇒"),
        ("en", "− [1]→", "− →"),
        ("de", "⇐ [1] [2]⇒", "⇐ ⇒"),
        ("de", "⇐ (Müller 2019)⇒", "⇐ ⇒"),
        # unchanged: a space after the citation, operands, a bracket that stays, no arrow
        ("en", "⇐ [1] ⇒", "⇐ ⇒"),
        ("en", "⇐[1] ⇒", "⇐ ⇒"),
        ("en", "x ⇐ [1]⇒ y", "x is implied by implies y"),
        ("en", "<= [1]=>", "less than or equal to [1]=>"),  # a typed sign is read (#3032)
        ("en", "⇐ [1].", "⇐."),
        ("en", "A [1]⇒ B", "A implies B"),
    ],
)  # fmt: skip
def test_a_removed_citation_pieces_no_arrow_of_the_signs_around_it(
    language: str, printed: str, said: str
) -> None:
    """#2166: a citation between two pieces of an arrow goes, and the white space before it
    stays, one space, or one is put in: "⇐ [1]⇒" read as "⇐⇒" is "⇔" on a second run, a sign
    the page never printed."""
    assert first_and_second_run(printed, language) == (said, said)


# an arrow printed in pieces, a double one (#590) or a single one (#593), and the ASCII ones
_PIECED_ARROW = re.compile("←−+→|←−+|−+→|⇐=*⇒|⇐=+|=+⇒|<=>|=>")
_LEFT_PIECES = ["⇐", "⇐=", "⇐==", "=", "<", "<=", "−", "←", "←−", "x ⇐", "So ⇐"]
_RIGHT_PIECES = ["⇒", "=", "=⇒", "==⇒", ">", "=>", "→", "−→", "⇒ y", "⇒,", "⇒."]
_CITATIONS = ["[1]", " [1]", " [1] [2]", "[1] [2]", " (Müller 2019)", "[Smith et al. 2019]",
              "  [12]", " [1, 2]"]  # fmt: skip


def _pieced_arrows(text: str) -> list[str]:
    return sorted(found for found in _PIECED_ARROW.findall(text) if len(found) > 1)


@given(
    st.sampled_from(_LEFT_PIECES),
    st.sampled_from(_CITATIONS),
    st.sampled_from(_RIGHT_PIECES),
    st.sampled_from(["en", "de"]),
)
@example("⇐", " [1] [2]", "⇒", "en")
@example("⇐", "[Smith et al. 2019]", "⇒,", "en")
@example("⇐", " [1]", "=", "en")
def test_a_removed_citation_between_arrow_pieces_makes_no_arrow(
    left: str, citation: str, right: str, language: str
) -> None:
    """#2166: the script of neither run holds a pieced arrow the page did not print. (Both
    runs do not read the same for every shape: a sign before a removed author-year citation,
    then an arrow read as words, "< (Müller 2019) ⇒ y", is #2290.)"""
    printed = left + citation + right
    pieced = _pieced_arrows(printed)
    for said in first_and_second_run(printed, language):
        read = _pieced_arrows(said)
        assert all(read.count(arrow) <= pieced.count(arrow) for arrow in read), said


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        ("en", "the arrow ⇒ [5] holds", "the arrow ⇒ holds"),
        ("en", "a lone arrow ⇐ [5] in the appendix", "a lone arrow ⇐ in the appendix"),
        ("en", "a lone arrow ⇐= [5] in the appendix", "a lone arrow ⇐ in the appendix"),
        ("de", "Ein einzelner Pfeil ⇐ [5] steht", "Ein einzelner Pfeil ⇐ steht"),
        ("de", "Ein einzelner Pfeil ⇐= [5] steht", "Ein einzelner Pfeil ⇐ steht"),
        ("en", "the arrow ⇒ (Smith, 2020) holds", "the arrow ⇒ holds"),
        ("en", "the arrow ⇒ [1], [2] holds", "the arrow ⇒ holds"),
        ("en", "the arrow ⇒ [12, p. 3] holds", "the arrow ⇒ holds"),
        # a pair the citations step reads leaves its noun after the arrow, a prose word
        ("en", "the arrow ⇒ [1] or [2] holds", "the arrow ⇒ references 1 or 2 holds"),
        ("de", "Der Pfeil ⇒ [1] bzw. [2] steht", "Der Pfeil ⇒ Quellen 1 beziehungsweise 2 steht"),
        # unchanged: an operand after the citation, a citation the only operand (#1302)
        ("en", "A ⇐ [5] B.", "A is implied by B."),
        ("en", "A ⇒ [1].", "A ⇒."),
        ("en", "the arrow ⇒ [5] B holds", "the arrow implies B holds"),
    ],
)  # fmt: skip
def test_an_arrow_named_before_a_removed_citation_stays_as_printed(
    language: str, printed: str, said: str
) -> None:
    """#2179: whether prose names the arrow (#867, #1411) is judged on the words a second run
    sees beside it, past the citations the citations step removes there."""
    assert first_and_second_run(printed, language) == (said, said)


_BEFORE_SIGN = ["", "A", "y", "I", "a", "B", "(a)", "f(x)", "e.g.", "z. B.", "2 s", "It is",
                "A \u21d2", "A \u21d0=", "x", "the cost"]  # fmt: skip
# "=" glued before a spaced minus ("A=\u2212 3") is a statistics difference of its own, with or
# without "Nx", so "=" and "\u2212" come here spaced apart
_SIGNS_BEFORE_NX = ["<", ">", "\u2212", "-", "=", "\u2264", "\u00b1", "<<", "<=", "->", "\u21d2",
                    "\u21d0==>", "= \u2212", "\u21d2 \u2212",
                    # printed words: the reading of "\u2212" and of "\u00b1" (#997)
                    "minus", "minus\n", "Minus", "plus or minus", "Plus or minus",
                    "PLUS OR minus", "plus or  minus", "plus or\nminus", "plus\nor minus",
                    "plus or\u00a0minus", "plus/minus", "plus / minus", "plus-minus"]  # fmt: skip
_AFTER_NX = ["", ".", " and B.", " faster.", " here", ", and", " + 1", " \u21d2 B"]


@st.composite
def signs_before_nx(draw: st.DrawFn) -> str:
    gap = st.sampled_from(["", " "])
    return (
        draw(st.sampled_from(_BEFORE_SIGN))
        + draw(gap)
        + draw(st.sampled_from(_SIGNS_BEFORE_NX))
        + draw(gap)
        + draw(st.sampled_from(["3", "2.5", "10"]))
        + draw(st.sampled_from(["x", " x"]))
        + draw(st.sampled_from(_AFTER_NX))
    )


@given(signs_before_nx(), st.sampled_from(["en", "de"]))
@example("A < 3x", "en")  # #988
@example("e.g. > 3x", "en")  # #988
@example("A \u2212 3x", "en")  # #997
@example("A \u21d2 \u2212 3x", "en")  # #997
@example("\u2212 3x", "en")  # #997
@example("2 s minus 3x", "de")  # the unit of a number is no variable before the minus
@example("2 s minus 3x", "en")
def test_a_sign_before_nx_reads_the_same_on_a_second_run(text: str, language: str) -> None:
    """D-577 for #988 and #997: a sign before "Nx", "<", ">" and "\u2212" among them, makes it a
    variable or "N times" the same way on both runs."""
    first, second = first_and_second_run(text, language)
    assert second == first


_SIGNS_AFTER_NX = ["<", ">", "−", "-", "=", "≤", "±", "<<", ">=", "->", "⇒",
                   "−\n", "minus", "minus\n", "Minus", "less than",
                   "greater than", "plus or minus"]  # fmt: skip
_AFTER_SIGN = ["2", ".5", "2y", "y", "A", "a b", "I", "(a)", "e.g. 2", "the rest", "s", "x",
               "", "y."]  # fmt: skip


@st.composite
def signs_after_nx(draw: st.DrawFn) -> str:
    gap = st.sampled_from(["", " ", "\n"])
    return (
        draw(st.sampled_from(["", "So ", "A = ", "[1] ", "y < "]))
        + draw(st.sampled_from(["3", "2.5", "10", "1234", "2019"]))
        + draw(st.sampled_from(["x", " x", "X"]))
        + draw(gap)
        + draw(st.sampled_from(_SIGNS_AFTER_NX))
        + draw(gap)
        + draw(st.sampled_from(_AFTER_SIGN))
    )


@given(signs_after_nx(), st.sampled_from(["en", "de"]))
@example("So 3x > 2.", "en")  # #1010
@example("So 3x > y.", "en")  # #1010
@example("So 3x − 2.", "en")  # #1010
@example("So 3x minus\n2.", "en")  # #1010
@example("1234 x-\ns", "en")  # #1218: a plural split at a line end
def test_a_sign_after_nx_reads_the_same_on_a_second_run(text: str, language: str) -> None:
    """D-577 for #1010: a sign after "Nx" makes it a variable or "N times" the same way on
    both runs, as one before it does (#988, #997)."""
    first, second = first_and_second_run(text, language)
    assert second == first


_BEFORE_GLUED_SIGN = ["A", "So A", "[1]", "Kapitel IV.", "Teil II.", "Typ II.", "Kap. IV.",
                      "Kapitel I", "plus", "plus or"]  # fmt: skip
_GLUED_SIGNS = ["=", "<", ">", "≤", "⇒", "==", "=−", "=− ", "=−\n",
                "=‒ ", "=- ", "<− ", " < ", " > ", " = ", "–", "—",
                "‐", " bis III", " bis ", " und II", "≈", "~", "×", "=‒", ". < "]  # fmt: skip


@st.composite
def glued_signs(draw: st.DrawFn) -> str:
    return (
        draw(st.sampled_from(_BEFORE_GLUED_SIGN))
        + draw(st.sampled_from(_GLUED_SIGNS))
        + draw(st.sampled_from(["3", ".5", "1", "x", "minus 3x", "3x", "III", ""]))
        + draw(st.sampled_from(["", ".", " here.", " K", "x"]))
    )


@given(glued_signs(), st.sampled_from(["en", "de"]))
@example("So A=− 3.", "en")  # #1010
@example("[1] < 3x", "en")  # #1010
@example("Kapitel IV.=1", "de")  # #1010
@example("Kapitel I bis III", "de")  # #1010
@example("plus–minus 3x", "en")  # #1021
@example("Kapitel IV.≈1", "de")  # #1034: signs the units step reads
@example("Kapitel IV.~1", "de")  # #1034
@example("Kapitel IV.×2", "de")  # #1034
@example("A=‒3", "en")  # #1034: a figure dash glued to the number
@example("[1]. < 3", "en")  # #1034
def test_a_glued_sign_reads_the_same_on_a_second_run(text: str, language: str) -> None:
    """D-577 for #1010 and #1021: an "=" glued before a minus sign, a sign after a removed
    citation or after a part's numeral and its full stop, a range of Roman numerals and
    "plus" glued to "minus" read the same on both runs."""
    first, second = first_and_second_run(text, language)
    assert second == first


@st.composite
def ratios_after_nx(draw: st.DrawFn) -> str:
    return (
        draw(st.sampled_from(["It is ", "It is 3:1", "at ", "So a", "We met at 1"]))
        + draw(st.sampled_from(["1", "0", "2.5", "2²", "12", ""]))
        + draw(st.sampled_from(["x", " x", "X", "×"]))
        + draw(st.sampled_from(["2:1", "34:1", "3:15", "8:64", "2.5:1.5", "02:1", "1F:2"]))
        + draw(st.sampled_from(["", ".", " here.", ", then", " mm", " pm", "-77", "x3", "x"]))
    )


@given(ratios_after_nx())
@example("It is 1x2:1 here.")  # #1875
@example("It is 3:11x2:1 here.")  # #1875
@example("It is 5x86:1 mm")  # #1875: a unit after the ratio
def test_a_ratio_after_nx_reads_the_same_on_a_second_run(text: str) -> None:
    """D-577 for #1875: a ratio glued after "Nx" is read "to" exactly where the units step
    reads the x, as a second run reads it after the x's words."""
    first, second = first_and_second_run(text, "en")
    assert second == first


@pytest.mark.parametrize(
    ("language", "printed"),
    [
        ("en", "such that α ⇒ · · · ⇒ β, where ⇒ marks a derivation step."),
        ("en", "The arrow ⇒ denotes implication."),
        ("en", "We write ⇒ for implication."),
        ("en", "Here ⇔ is the biconditional."),
        ("de", "wobei ⇒ einen Ableitungsschritt markiert."),
        ("de", "Der Pfeil ⇔ steht für die Äquivalenz."),
    ],
)
def test_an_arrow_named_in_prose_is_left_as_printed(language: str, printed: str) -> None:
    """#796: an arrow between two ordinary prose words is a named symbol, not a
    connective ("where ⇒ marks a derivation step" is no "where implies marks")."""
    first, second = first_and_second_run(printed, language)
    assert first == printed
    assert second == first


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        ("en", "Then α ⇒ β holds.", "Then α implies β holds."),
        ("en", "So A ⇒ B and x ⇒ y.", "So A implies B and x implies y."),
        ("en", "the rule p(αXγ ⇒ αβγ) applies", "the rule p(αXγ implies αβγ) applies"),
        ("de", "Dann gilt α ⇒ β und x ⇒ y.", "Dann gilt α daraus folgt β und x daraus folgt y."),
    ],
)
def test_an_arrow_between_symbols_is_still_read(language: str, printed: str, said: str) -> None:
    first, second = first_and_second_run(printed, language)
    assert first == said
    assert second == first


# ---- #845: a derivation step of a grammar ----------------------------------------------------

_NAMES_EN = "A derivation rewrites one symbol at a time."
_NAMES_DE = "Eine Ableitung ersetzt ein Symbol nach dem anderen."


def runs_in_a_derivation(text: str, language: str, names: str | None = None) -> tuple[str, str]:
    """`first_and_second_run` of `text` after a block that names a derivation."""
    if names is None:
        names = _NAMES_DE if language == "de" else _NAMES_EN
    blocks = [(BlockKind.PARAGRAPH, names), (BlockKind.PARAGRAPH, text)]
    document = make_document(blocks, language)
    context = StepContext(language)
    first = run_steps(document, context, strict=True)
    assert not first.problems
    second = run_steps(rebuilt_from_script(document, first.script()), context, strict=True)
    return spoken_text(first.script()), spoken_text(second.script())


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        ("en", "Then S ⇒ NP VP ⇒ Det N VP.", "Then S derives NP VP derives Det N VP."),
        ("en", "the rule p(αXγ ⇒ αβγ) applies", "the rule p(αXγ derives αβγ) applies"),
        ("en", "So S ⇒ aSb ⇒ aabb.", "So S derives aSb derives aabb."),  # a chain
        ("en", "So S =⇒ NP VP.", "So S derives NP VP."),  # a pieced arrow
        ("en", "we seek p(S ∗⇒ w) here", "we seek p(S derives in several steps w) here"),
        ("en", "So α *⇒ β.", "So α derives in several steps β."),
        ("de", "Dann gilt S ⇒ NP VP ⇒ Det N VP.", "Dann gilt S ergibt NP VP ergibt Det N VP."),
        ("de", "Also gilt α ∗⇒ β hier.", "Also gilt α ergibt in mehreren Schritten β hier."),
    ],
)  # fmt: skip
def test_an_arrow_between_symbol_strings_in_a_derivation_derives(
    language: str, printed: str, said: str
) -> None:
    first, second = runs_in_a_derivation(printed, language)
    assert first.endswith(said)
    assert second == first


@pytest.mark.parametrize(
    ("language", "printed"),
    [
        ("en", "So training ⇒ inference."),  # between prose words
        ("en", "So training ⇒ X holds."),  # a symbol on one side only
        ("en", "So e.g. ⇒ S."),  # an abbreviation read as words: "for example ⇒ S"
        ("en", "If x > 0 ⇒ y holds."),  # beside a number
        ("en", "So (a) ⇒ b."),  # beside a bracket
        ("en", "So A ⇐ B and A ⇔ B."),  # other arrows (out of scope)
        ("de", "Also regnet ⇒ nass."),
        ("de", "Wenn x > 0 ⇒ y gilt."),
    ],
)
def test_an_arrow_in_a_derivation_not_between_symbol_strings_keeps_its_logic_words(
    language: str, printed: str
) -> None:
    with_names, _ = runs_in_a_derivation(printed, language)
    without, _ = first_and_second_run(printed, language)
    assert with_names.endswith(without)
    assert "derives" not in without
    assert "ergibt" not in without


@pytest.mark.parametrize(
    ("language", "printed"),
    [
        ("en", "We write ∗⇒ for the closure."),
        ("en", "and ∗⇒ is the closure over steps."),
        ("en", "so α∗ ⇒ β."),  # the star is α's
        ("en", "so (ab)∗ ⇒ β."),  # the group's
        ("de", "Wir schreiben ∗⇒ für den Abschluss."),
        ("en", "the relation ∗⇒ holds."),
        ("en", "let ∗⇒ be the closure."),
        ("en", "training ∗⇒ inference."),
        ("de", "sei ∗⇒ der Abschluss."),
        ("de", "bezeichnet ∗⇒ den Abschluss."),
    ],
)
def test_a_named_starred_arrow_stays_as_printed(language: str, printed: str) -> None:
    first, second = runs_in_a_derivation(printed, language)
    assert first.endswith(printed)
    assert second == first


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        ("en", "so the closure ∗⇒ the result.", "so the closure ∗⇒ the result."),
        ("en", "So e.g. ∗⇒ x.", "So for example ∗⇒ x."),  # "for example" is no symbol
        ("en", "So S ∗⇒[1] NP.", "So S derives in several steps NP."),  # the citation goes
        ("en", "In a derivation, S ∗⇒ aSb ⇒ aabb.",
         "In a derivation, S derives in several steps aSb derives aabb."),  # a chain
        ("de", "Also z. B. ∗⇒ x hier.", "Also zum Beispiel ∗⇒ x hier."),
        # a word glued before the abbreviation, past an accent the clean-up drops, is the
        # first of its words on a second run ("AAfor", a symbol) (#1742)
        ("en", "AA¨e.g. ∗⇒A", "AAfor example derives in several steps A"),
        ("en", "So x¨e.g. ∗⇒ y.", "So xfor example ∗⇒ y."),  # "xfor" is a prose word
        # an abbreviation read as one word leaves room for the word before it (#1742)
        ("en", "So S cf. ∗⇒ NP.", "So S compare derives in several steps NP."),
        # an arrow read before a removed citation is a word beside the starred one, which
        # judges the word before it, as on a second run (#1595)
        ("en", "A⇒[1]∗⇒A", "A implies derives in several steps A"),
        ("en", "So S ⇒ [4] ∗⇒ NP.", "So S implies derives in several steps NP."),
    ],
)  # fmt: skip
def test_a_starred_arrow_is_judged_on_the_words_a_second_run_sees(
    language: str, printed: str, said: str
) -> None:
    """A starred arrow derives between symbol strings as a plain one does, judged on the words
    a second run sees beside it; elsewhere it stays as printed on both runs."""
    first, second = runs_in_a_derivation(printed, language)
    assert first.endswith(said)
    assert second == first


@pytest.mark.parametrize(
    ("language", "names"),
    [
        ("en", "We derived the bound."),  # "derived" names any result
        ("en", "Its derivative is zero."),
        ("en", "We derive it."),
        ("en", "The name derives from Latin."),  # "derives" names an origin too
        ("de", "Wir leiten es her."),
    ],
)
def test_without_a_derivation_named_the_arrow_implies(language: str, names: str) -> None:
    first, second = runs_in_a_derivation("Then S ⇒ NP VP.", language, names)
    said = "daraus folgt" if language == "de" else "implies"
    assert first.endswith(f"Then S {said} NP VP.")
    assert second == first


@pytest.mark.parametrize(
    ("language", "names"),
    [
        ("en", "The derivations end."),
        ("en", "Derivation"),  # a heading
        ("en", "DERIVATIONS"),  # any case
        ("en", "A self-\nderivation ends."),  # inside a word, split at a line end
        ("en", "The CFG-\nderivations end."),
        ("en", "A deriv\u200bation ends."),  # an invisible character the characters step drops
        ("en", "A deriva-\ntion ends."),  # split at a line end, joined by the hyphens step
        ("en", "A deriva\u00adtion ends."),
        ("de", "Der Ableitungsschritt endet."),
        ("de", "Eine Linksableitung endet."),
        ("de", "ABLEITUNGEN"),
        ("de", "Eine Ablei\u200btung endet."),
    ],
)
def test_a_derivation_named_anywhere_in_the_document_is_the_signal(
    language: str, names: str
) -> None:
    first, second = runs_in_a_derivation("Then S ⇒ NP VP.", language, names)
    said = "ergibt" if language == "de" else "derives"
    assert first.endswith(f"Then S {said} NP VP.")
    assert second == first


def test_a_derivation_named_only_in_furniture_is_no_signal() -> None:
    document = make_document(
        [(BlockKind.FURNITURE, "Derivation trees"), (BlockKind.PARAGRAPH, "Then S ⇒ NP VP.")]
    )
    edits = StatisticsStep().find(document, StepContext("en"))
    assert [edit.replacement for edit in edits] == [" implies "]


def test_a_starred_arrow_edit_quotes_the_star_with_the_arrow() -> None:
    document = make_document(
        [(BlockKind.PARAGRAPH, _NAMES_EN), (BlockKind.PARAGRAPH, "So α ∗⇒ β.")], "en"
    )
    [edit] = StatisticsStep().find(document, StepContext("en"))
    assert document.text_of(edit.span) == " ∗⇒ "
    assert edit.replacement == " derives in several steps "
    assert edit.reason == '"∗⇒" read as "derives in several steps"'


# an abbreviation read as words only before an arrow and a citation only after one: elsewhere
# they meet signs that read differently on a second run, arrow or none (#1409). A pieced "⇐="
# before a citation since #1408, with an operand after it: a removed citation between a left
# and a right arrow made one arrow of them on a second run until #2166
_DERIVATION_PIECES = [*_PIECES, "S", "NP", "VP", "Det", "αXγ", "aab", "X", "∗⇒", "*⇒", "∗", "(S",
                      "e.g. ∗⇒", "z. B. ∗⇒", "e.g. ⇒", "∗⇒[1]", "∗⇒ [2, 3]", "⇒[1]", "⇐=[1] NP",
                      "⇐= [2, 3] X"]  # fmt: skip


@st.composite
def derivation_texts(draw: st.DrawFn) -> str:
    parts = []
    for _ in range(draw(st.integers(1, 10))):
        parts += [
            draw(st.sampled_from(_DERIVATION_PIECES)),
            draw(st.sampled_from(_GAPS)),
        ]
    return "".join(parts)


@given(derivation_texts(), st.sampled_from(["en", "de"]))
@example("A\u2217 \u2217\u21d2A", "en")
@example("S ∗⇒ NP ⇒ aab", "en")
@example("(S ∗⇒\u00adDet", "de")
@example("A ∗⇒[1]∗⇒[1]A", "en")
@example(
    "In a derivation, S ∗⇒ aSb ⇒ aabb.", "en"
)  # a starred arrow starts a chain  # the second star follows a removed citation
@example("So e.g. ∗⇒ x.", "en")  # the abbreviation's words are an operand
@example("∗⇒[1]−3.5", "en")
@example("∗⇒(Lee, 2019)−3.5", "en")
@example("∗⇒[1]‒3.5", "en")
@example("So S ∗⇒[1] NP.", "en")  # the citation goes, NP is the operand
@example("⇐=[1] NP", "en")  # #1408: the citation goes after "⇐=" as after "⇐"
@example("S ⇐= [2, 3] X", "de")  # #1408
@example("Also z. B. ∗⇒ x.", "de")
@example("AA¨e.g. ∗⇒A", "en")  # #1742: the word glued before the abbreviation is its first
@example("A⇒[1]∗⇒A", "en")  # #1595: the arrow read before the citation is a word then
@example("So S cf. ∗⇒ NP.", "en")  # #1742: one word read, the word before it is the second
@example("A ∗⇒[1]\u00acb", "en")  # #2703: the "not" is a word then
def test_arrows_in_a_derivation_read_the_same_on_a_second_run(text: str, language: str) -> None:
    """D-577 for #845: the signal and the symbol strings depend on nothing a first run
    changes."""
    first, second = runs_in_a_derivation(text, language)
    assert second == first


_NAMES = ["A derivation ends.", "A self-\nderivation ends.", "A deriv\u200bation ends.",
          "A deriva\u00adtion ends.", "A deriva-\ntion ends.", "DERIVATION", "It derives.",
          "Eine Ablei\u200btung endet.", "Eine Ablei-\ntung endet.", "ABLEITUNG",
          "Es endet."]  # fmt: skip


@given(st.sampled_from(_NAMES), derivation_texts(), st.sampled_from(["en", "de"]))
@example("A self-\nderivation ends.", "So S ∗⇒ NP.", "en")  # the word split at a line end
@example("A deriv\u200bation ends.", "So S ∗⇒ NP.", "en")
@example("Eine Ablei\u200btung endet.", "Also S ∗⇒ NP.", "de")
@example("Eine Ablei\u200btung endet.", "A ∗⇒[1]=>⇒⇒[1]AAAA", "de")
@example("A derivation ends.", "A⇒== A", "en")  # #3122
def test_the_signal_reads_the_same_on_a_second_run(names: str, text: str, language: str) -> None:
    """The signal is searched as a second run reads the block (#845)."""
    first, second = runs_in_a_derivation(text, language, names)
    assert second == first


@given(derivation_texts(), st.sampled_from(["en", "de"]))
def test_the_step_keeps_the_contract_in_a_derivation(text: str, language: str) -> None:
    names = _NAMES_DE if language == "de" else _NAMES_EN
    document = make_document([(BlockKind.PARAGRAPH, names), (BlockKind.PARAGRAPH, text)], language)
    check_text_step(StatisticsStep(), [document], allow_ask=False)
