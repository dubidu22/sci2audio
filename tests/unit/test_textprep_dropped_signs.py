"""The signs of formulas that both voices drop, read in words (#3063)."""

import re

import pytest

from sci2audio.core import BlockKind
from sci2audio.testing import make_document
from sci2audio.textprep import StepContext, run_steps, spoken_text
from sci2audio.textprep.dropped_signs import dropped_signs, ends_marked_symbol
from sci2audio.voices.letters import known_letters


def _said(text: str, language: str) -> str:
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    return spoken_text(run_steps(document, StepContext(language), strict=True).script())


_ENGLISH = [
    # the degree as LaTeX prints it
    ("at 30\u25e6 C and 90\u25e6", "at 30 degrees Celsius and 90 degrees"),
    ("held at 30 \u25e6C", "held at 30 degrees Celsius"),
    ("an angle of 45\u2218 here", "an angle of 45 degrees here"),
    ("30\u00b0 = \u03c0/6", "30 degrees equals \u03c0 over 6"),
    ("f \u25e6 g", "f composed with g"),
    # logic
    ("\u0393 \u22a2 \u03c6 and M \u22a8 \u03c6", "\u0393 proves \u03c6 and M models \u03c6"),
    ("\u2204 x \u2208 A", "there does not exist x element of A"),
    ("x = \u22a5", "x equals bottom"),
    ("A \u2227 \u22a4 = A", "A and top equals A"),
    ("A \u27f9 B", "A implies B"),
    # sets
    ("A \u2216 B", "A without B"),
    ("A \u2283 B \u2287 C", "A superset of B superset of or equal to C"),
    ("A \u228a B \u2284 C", "A proper subset of B not subset of C"),
    ("\u22c3 A", "union A"),
    ("\u22c3\u1d62 A\u1d62", "the union over i of A i"),
    # relations
    ("AB \u22a5 CD", "AB perpendicular to CD"),
    ("X \u22a5 Y | Z", "X independent of Y given Z"),
    ("AB \u2225 CD", "AB parallel to CD"),
    ("KL(p \u2225 q)", "KL(p \u2225 q)"),
    ("k\u22a5 and k\u2225.", "k perpendicular and k parallel."),
    ("the norm \u2225Ax \u2212 b\u2225 is", "the norm of Ax \u2212 b is"),
    ("3 \u2223 12 and p \u2224 n", "3 divides 12 and p does not divide n"),
    ("P(A \u2223 B)", "P(A given B)"),
    ("a \u2262 b", "a not identical to b"),
    # marks on a symbol
    ("y\u2217(x) = 3", "y star (x) equals 3"),
    ("x* = 3", "x star equals 3"),
    ("the A* search", "the A star search"),
    ("the operator a\u2020 is", "the operator a dagger is"),
    ("A\u2020 A = I", "A dagger A equals I"),
    ("f\u2034(x)", "f triple prime (x)"),
    # a note's mark, a product, an arrow's star
    ("vitamin C* is", "vitamin C* is"),
    ("Group A\u2020 had", "Group A\u2020 had"),
    ("x*y", "x times y"),
    ("\u03b1 \u2217\u21d2 \u03b2", "\u03b1 \u2217\u21d2 \u03b2"),
    # things of their own
    ("\u25b3ABC and \u2220ABC", "triangle ABC and angle ABC"),
    ("(G, \u2218)", "(G, ring operator)"),
    ("\u2202E is", "partial E is"),
    ("\u2202f/\u2202x", "partial f by partial x"),
    ("both k\u2225 and q\u2225 are", "both k parallel and q parallel are"),
]
_GERMAN = [
    ("bei 30\u25e6 C und 30 \u25e6C", "bei 30 Grad Celsius und 30 Grad Celsius"),
    ("\u0393 \u22a2 \u03c6 und M \u22a8 \u03c6", "\u0393 beweist \u03c6 und M erf\u00fcllt \u03c6"),
    ("A \u2216 B und A \u2283 B", "A ohne B und A Obermenge von B"),
    ("g \u2225 h und g \u22a5 h", "g parallel zu h und g senkrecht zu h"),
    ("P(A \u2223 B) und 3 \u2223 12", "P(A gegeben B) und 3 teilt 12"),
    ("der A*-Algorithmus", "der A Stern-Algorithmus"),
    ("A\u2020 A = I", "A Kreuz A gleich I"),
    ("Gruppe A\u2020 hatte", "Gruppe A\u2020 hatte"),
    ("\u25b3ABC und \u2220\u03b1", "Dreieck ABC und Winkel \u03b1"),
    ("\u2202E ist", "del E ist"),
    ("\u22c3\u1d62 A\u1d62", "Vereinigung \u00fcber i von A i"),
]


@pytest.mark.parametrize(
    ("language", "printed", "spoken"),
    [("en", *pair) for pair in _ENGLISH] + [("de", *pair) for pair in _GERMAN],
)
def test_a_dropped_sign_is_said_the_same_on_a_second_run(language, printed, spoken):
    said = _said(printed, language)
    assert said == spoken
    assert _said(said, language) == spoken


def test_a_text_without_such_a_sign_has_none():
    assert dropped_signs("A plain sentence, 3 times 4.", "en") == []


@pytest.mark.parametrize(
    ("text", "ends"),
    [("x*", True), ("a\u2020", True), ("vitamin C*", False), ("", False), ("word*", False)],
)
def test_a_marked_symbol_ends_an_operand(text, ends):
    assert ends_marked_symbol(text, len(text)) is ends


def test_a_bar_that_opens_a_norm_is_no_direction():
    # the word a first run left there ("\u2207" read as "nabla") does not make it one
    assert dropped_signs("E h\u2225 nabla f(x)\u2225 is", "en") == []
    assert dropped_signs("E h\u2225\u2207f(x)\u2225 is", "en") == []


def test_each_sign_names_what_was_printed():
    found = dropped_signs("the dual x\u22c6 is", "en")
    assert [sign.reason for sign in found] == ['"\u22c6" read as "star"']


def test_the_increment_is_the_letter_delta_to_the_voices():
    assert known_letters("2\u2206 and \u2206G") == "2\u0394 and \u0394G"


def test_a_long_run_of_signs_is_read_fast():
    # a mark is judged from the few characters beside it
    text = "x* = " * 4000
    assert len(re.findall("star", _said(text, "en"))) == 4000
