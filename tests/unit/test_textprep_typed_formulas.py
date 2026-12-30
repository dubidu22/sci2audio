"""Formulas typed with braces, bounds and slashes (#3066)."""

import pytest

from sci2audio.core import BlockKind
from sci2audio.testing import make_document
from sci2audio.textprep import StepContext, run_steps, spoken_text
from sci2audio.textprep.typed_formulas import ends_typed_mark, typed_formulas


def _said(text: str, language: str) -> str:
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    return spoken_text(run_steps(document, StepContext(language), strict=True).script())


_ENGLISH = [
    # bounds
    ("The sum \u2211_{i=1}^{n-1} x_i is", "The sum from i equals 1 to n minus 1 of x_i is"),
    ("The sum \u2211 x_i is", "The sum of x_i is"),
    ("\u2211_{k=0}^\u221e a_k", "the sum from k equals 0 to \u221e of a_k"),
    ("\u220f_{j\u2260i} p_j", "the product over j not equal to i of p_j"),
    ("\u222b_\u03a9 f dx", "the integral over \u03a9 of f dx"),
    ("the max_{\u03b8} L(\u03b8)", "the maximum over \u03b8 of L(\u03b8)"),
    ("(1/n) \u03a3 x_i", "(1 over n) the sum of x_i"),
    # powers and indexes
    ("e^{z_i} is", "e to the power of z_i is"),
    ("O(n^{k-1})", "O(n to the power of k minus 1)"),
    ("O(n^{2.5})", "O(n to the power of 2.5)"),
    ("e^(\u2212x/\u03c4) is", "e to the power of (\u2212x/\u03c4) is"),
    ("(X^T X)^{-1} is", "(X transposed X) to the power of minus 1 is"),
    ("a^{(k+1)} = 1", "a (k+1) equals 1"),
    ("the n^{th} term and x^*", "the nth term and x star"),
    ("G_{\u03bc\u03bd} = 8\u03c0T_{\u03bc\u03bd}", "G \u03bc\u03bd equals 8\u03c0T \u03bc\u03bd"),
    ("x_{ij}^2 and x\u2081\u00b2 are", "x ij squared and x\u2081 squared are"),
    ("E = mc^2 and \u03c0r^2 are", "E equals mc squared and \u03c0r squared are"),
    # derivatives
    ("\u2202\u00b3u/\u2202x\u00b2\u2202y is", "partial cubed u by partial x squared partial y is"),
    ("d^2x/dt^2 is", "d squared x by d t squared is"),
    ("dz/dy \u00b7 dy/dx", "d z by d y times d y by d x"),
    ("\u2202_{xx} u is", "partial x x u is"),
    ("\u2207^2 \u03c6 and \u2207\u00b7F", "nabla squared \u03c6 and nabla dot F"),
    # slashes
    ("v\u00b2/c\u00b2 is", "v squared over c squared is"),
    ("exp(-x^2/2\u03c3^2) is", "exp(minus x squared over 2\u03c3 squared) is"),
    ("E = 1/2 mv^2 is", "E equals 1 half mv squared is"),
    ("x^* = \u221b8", "x star equals the cube root of 8"),
    ("p/(1 \u2212 p) is", "p over (1 \u2212 p) is"),
    ("(x \u2212 \u03bc)/\u03c3 is", "(x \u2212 \u03bc) over \u03c3 is"),
    ("P(A)/P(B) is", "P(A) over P(B) is"),
    ("x^n/n! is", "x to the power of n over n factorial is"),
    ("n! = n(n\u22121)!", "n factorial equals n(n\u22121) factorial"),
    # roots, norms, logic
    ("sqrt(2) and sqrt(x + y)", "the square root of 2 and the square root of (x + y)"),
    ("\u221b8 and \u00b3\u221a8", "the cube root of 8 and the cube root of 8"),
    ("||x||_2 and ||x \u2212 y||^2", "the 2-norm of x and the norm of x \u2212 y squared"),
    ("a && b", "a and b"),
    ("X \u22a5 Y | Z holds", "X independent of Y given Z holds"),
]
_GERMAN = [
    ("Die Summe \u2211_{i=1}^n x_i ist", "Die Summe von i gleich 1 bis n \u00fcber x_i ist"),
    ("Das Minimum min_{x\u2208X} f(x)", "Das Minimum \u00fcber x Element von X von f(x)"),
    ("d\u00b2x/dt\u00b2 ist", "d zwei x nach d t Quadrat ist"),
    ("e^{i\u03c0} ist", "e hoch i\u03c0 ist"),
    ("p/(1 \u2212 p) ist", "p durch (1 \u2212 p) ist"),
    ("Der n^{te} Term", "Der n-te Term"),
    ("Es gibt n! Permutationen", "Es gibt n Fakult\u00e4t Permutationen"),
    ("Die Wurzel sqrt(2) ist", "Die Wurzel aus 2 ist"),
    ("Die Norm ||x|| ist", "Die Norm von x ist"),
]


@pytest.mark.parametrize(
    ("language", "printed", "spoken"),
    [("en", *pair) for pair in _ENGLISH] + [("de", *pair) for pair in _GERMAN],
)
def test_a_typed_formula_is_said_the_same_on_a_second_run(language, printed, spoken):
    said = _said(printed, language)
    assert said == spoken
    assert _said(said, language) == spoken


@pytest.mark.parametrize(
    "text",
    [
        "He is only 5!",
        "Plan B! And I!",
        "panels (a)/(b) and author(s)/editor",
        "in m^2/s and 5 m^2/s",
        "src/a_b/c_d and and/or",
        "Smith^{12} and Smith^{a,b}",
        "a || b in code",
        "x^2/3 may be a root",
        "Take x^2.e here",
    ],
)
def test_what_is_no_formula_stays(text):
    assert list(typed_formulas(text, "en")) == []


@pytest.mark.parametrize(
    ("text", "ends"),
    [("n!", True), ("(n\u2212k)!", True), ("x^*", True), ("Stop!", False), ("n", False)],
)
def test_a_mark_read_in_words_ends_an_operand(text, ends):
    assert ends_typed_mark(text, len(text)) is ends


@pytest.mark.parametrize(
    "piece", ["x_{i", "e^{", "\u2211_{i", "a/(b ", "||x ", "\u2202\u00b2u/", "n! "]
)
def test_a_long_run_of_open_marks_is_read_fast(piece):
    # an opened brace is looked at for a few characters only
    assert len(list(typed_formulas(piece * 5000, "en"))) <= 5000
