"""Formulas typed in plain text (#3038), beside the regression cases."""

import pytest
from linear_time import assert_linear

from sci2audio.core import BlockKind
from sci2audio.testing import make_document, rebuilt_from_script
from sci2audio.textprep import StepContext, run_steps, spoken_text
from sci2audio.textprep.plain_maths import plain_maths


def runs(text: str, language: str) -> tuple[str, str]:
    """The text's first and second reading."""
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    context = StepContext(language)
    first = run_steps(document, context, strict=True).script()
    second = run_steps(rebuilt_from_script(document, first), context, strict=True).script()
    return spoken_text(first), spoken_text(second)


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("3*4", "3 times 4"),
        ("10*100*5", "10 times 100 times 5"),
        ("(a + b) * (c + d)", "(a + b) times (c + d)"),
        ("x*y", "x times y"),
        ("10**6", "10 to the power of 6"),
        ("x**3", "x cubed"),
        ("e^x", "e to the power of x"),
        ("2^{n}", "2 to the power of n"),
        ("e^(-t)", "e to the power of minus t"),
        ("X^T y", "X transposed y"),
        ("2^T", "2 to the power of T"),
        ("(n+1)/2", "(n+1) over 2"),
        ("2\u03c0/3", "2\u03c0 over 3"),
        ("n/2, n/3", "n over 2, n over 3"),
        ("1/x^2", "1 over x squared"),
        ("d/dt", "d by d t"),
        ("\u2202f/\u2202x", "partial f by partial x"),
        ("5 +- 2", "5 plus or minus 2"),
        ("a 1 x N matrix", "a 1 times N matrix"),
        ("the n x n x n grid", "the n times n times n grid"),
        ("2^(n+1)", "2 to the power of (n+1)"),  # #3066
        # a power after a bracket or a function (#3090)
        ("(a + b)^2", "(a + b) squared"),
        ("((a + b)/2)^2", "((a + b) over 2) squared"),
        ("(1 + x)^3", "(1 + x) cubed"),
        ("(x + 1)^{10}", "(x + 1) to the power of 10"),
        ("(n + 1)^\u22121", "(n + 1) to the power of minus 1"),
        ("f(x)^2", "f(x) squared"),
        ("[1 \u2212 x]^2", "[1 \u2212 x] squared"),
        ("sin^2 \u03b8 + cos^2 \u03b8", "sin squared \u03b8 + cos squared \u03b8"),
        ("sin\u00b2\u03b8", "sin squared \u03b8"),
        ("sin\u00b2 2x", "sin squared 2x"),
        ("cos 3x and f(2x)", "cos 3x and f(2x)"),
        # the sign that the MathML writer puts between letters (#3089)
        ("a\u2215b", "a over b"),
        ("(a + b)\u22152", "(a + b) over 2"),
        ("a^2/8", "a squared over 8"),  # as "t\u00b2/2" is (#3108)
        ("(\u221a\u03c0)\u22152", "(\u221a\u03c0) over 2"),
    ],
)
def test_a_formula_typed_in_plain_text_is_read(printed: str, spoken: str) -> None:
    assert runs(printed, "en") == (spoken, spoken)


@pytest.mark.parametrize(
    "printed",
    [
        "HLA-A*02",
        "2*x",
        "the *x* axis",
        "R^n",
        "x^k",
        "a**2/8",
        "x/y plane",
        "S/N",
        "w/2 eggs",
        "Unit A/2",
        "Principles, 9/e",
        "src/n/2",
        "x/2/3",
        "1/2n",
        "x/2.5",
        "1/T1",
        "and/or",
        "a letter x here",
        "1/x-bar",
        "(Smith)^2",  # a note's mark, as after "(see above)" and "(2)" (#3090)
        "(see above)^2",
        "(2)^3",
        "[a, b]^2",
        "(a + b)^2^3",
    ],
)
def test_a_sign_with_another_meaning_stays_as_printed(printed: str) -> None:
    assert runs(printed, "en") == (printed, printed)


def test_a_star_of_a_legend_is_no_product() -> None:
    assert runs("n = 5 * p < 0.05", "en")[0] == "n equals 5 * p less than 0.05"


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("2^n", "2 hoch n"),
        ("2 und x^0,5", "2 und x hoch 0 Komma 5"),
        ("2,5x10^3,5", "2 Komma 5 mal 10 hoch 3 Komma 5"),
        ("2 J m^-1,5", "2 Joule pro Meter hoch 1 Komma 5"),
        ("E = mc³", "E gleich mc hoch 3"),
        ("n/2", "n durch 2"),
        ("dy/dx", "d y nach d x"),
        ("A^T", "A transponiert"),
        ("5 +/- 2", "5 plus minus 2"),
        ("(a + b)^2", "(a + b) Quadrat"),  # #3090
        ("(1 + x)^3", "(1 + x) hoch 3"),
        ("tan\u00b3 x", "tan hoch 3 x"),
        ("sin 2x", "sin 2x"),
        ("a\u2215b", "a durch b"),
    ],
)
def test_german_has_its_own_words(printed: str, spoken: str) -> None:
    assert runs(printed, "de") == (spoken, spoken)


@pytest.mark.parametrize("piece", ["(a + b)^2 ", ")^2", "(", "sin\u00b2 2x, ", "a\u2215b "])
def test_many_powers_and_fractions_take_linear_time(piece: str) -> None:
    def written(size: int) -> str:
        return piece * (size // len(piece))

    assert_linear(lambda text: plain_maths(text, "en"), written, 5_000)
