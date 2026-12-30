"""A formula typed in TeX inside a sentence of a Markdown file (#3089): the page's line holds the
text that the MathML of the same formula has, or the TeX as typed where some of it is not known.
"""

from __future__ import annotations

import re
from collections.abc import Callable

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from linear_time import assert_linear

from sci2audio.core import BlockKind
from sci2audio.extraction import read_markdown
from sci2audio.extraction.tex import MAX_DEPTH, mathml
from sci2audio.testing import make_document
from sci2audio.textprep import StepContext, run_steps, spoken_text

pytestmark = pytest.mark.timeout(60)


def line(tex: str) -> str:
    """The line the page reader writes for "So $tex$ holds.", without the words around it."""
    pages = read_markdown(f"So ${tex}$ holds.\n".encode(), "a.md").pages
    text = " / ".join(found.text for page in pages for found in page.lines)
    assert text.startswith("So ")
    assert text.endswith(" holds.")
    return text[3:-7]


def heard(tex: str, language: str) -> str:
    def said(text: str) -> str:
        document = make_document([(BlockKind.PARAGRAPH, text)], language)
        return spoken_text(run_steps(document, StepContext(language), strict=True).script())

    once = said(f"So {line(tex)} holds.")
    assert said(once) == once
    return once[3:-7]


@pytest.mark.parametrize(
    ("tex", "expected"),
    [
        (r"\alpha = 0.05", "\u03b1 = 0.05"),
        (r"x \in \mathbb{R}^n", "x \u2208 \u211d^n"),
        (r"\mathbb{E}[X]", "E[X]"),
        (r"\mathcal{L}(\theta)", "L(\u03b8)"),
        (r"\frac{a}{b}", "a\u2215b"),
        (r"\frac12", "1/2"),
        (r"\frac{dy}{dx}", "dy/dx"),
        (r"\sqrt{n}", "\u221an"),
        (r"\sqrt[3]{x}", "\u221bx"),
        (r"\sum_{i=1}^{n} \ell_i", "\u2211_{i = 1}^{n} \u2113 i"),
        (r"\int_0^\infty e^{-x}\,dx", "\u222b_{0}^{\u221e} e^\u2212x d x"),
        (r"\lim_{x \to 0} f(x)", "lim_{x \u2192 0} f(x)"),
        (r"\operatorname*{arg\,max}_\theta L", "arg max_{\u03b8} L"),
        (r"\bar{x} \pm \hat\sigma", "x\u0304 \u00b1 \u03c3\u0302"),
        (r"45^\circ", "45\u00b0"),
        (r"20^{\circ}\mathrm{C}", "20\u00b0C"),
        (r"f'(x) \leq g''(x)", "f\u2032(x) \u2264 g\u2032\u2032(x)"),
        (r"\|x\|_2", "\u2016x\u2016_2"),
        (r"\left( \frac{a+b}{2} \right)^2", "((a + b)\u22152)^2"),
        (r"\left. x \right|", "x|"),
        (r"\{x \mid x > 0\}", "{x\u2223x > 0}"),
        (r"\mathrm{CO_2}", "CO2"),
        (r"\text{SNR} = 3\,\text{dB}", "SNR = 3 dB"),
        (r"10^{4}\,\mathrm{K}", "10^4 K"),
        (r"1.4\,M_\odot", "1.4 M\u2299"),
        (r"n = 1{,}024", "n = 1,024"),
        (r"a \not= b, c \not\in D", "a \u2260 b, c \u2209 D"),
        (r"\overline{AB}", "A B \u00af"),
        (r"\binom{n}{k}", "(n k)"),
        (r"x_{i}^{2} + {x}'", "x i^2 + x\u2032"),
        (r"50\,\%", "50 %"),
    ],
)
def test_tex_is_the_line_of_its_formula(tex: str, expected: str) -> None:
    assert line(tex) == expected


@pytest.mark.parametrize(
    "tex",
    [
        r"\foo{x}",
        r"\begin{pmatrix} a & b \end{pmatrix}",
        r"\frac{a}",
        r"{a",
        r"a}",
        r"x^a^b \pi",
        r"\pi x_",
        r"\text{if $x$}",
        r"\SI{5}{\metre}",
        r"\color{red} x",
        r"\mathbb{AB}",
        r"\alpha % a comment",
        "{" * (MAX_DEPTH + 2) + "a" + "}" * (MAX_DEPTH + 2),
        r"\hat" * 5000 + "a",
    ],
)
def test_what_is_not_known_leaves_the_formula_as_typed(tex: str) -> None:
    assert mathml(tex) is None


@pytest.mark.parametrize("tex", ["a_1 * b^2", "E = mc^2", "n = 5", "p < .05"])
def test_a_formula_without_code_is_its_own_text(tex: str) -> None:
    assert mathml(tex) is None
    assert line(tex) == tex


@pytest.mark.parametrize(
    ("tex", "english", "german"),
    [
        (
            r"\mathcal{L} = \sum_{i=1}^{n} \ell_i",
            "L equals the sum from i equals 1 to n of l i",
            "L gleich Summe von i gleich 1 bis n \u00fcber l i",
        ),
        (r"\frac{a}{b}", "a over b", "a durch b"),
        (
            r"\left( \frac{a+b}{2} \right)^2",
            "((a + b) over 2) squared",
            "((a + b) durch 2) Quadrat",
        ),
        (
            r"\max_{x \in X} f(x)",
            "the maximum over x element of X of f(x)",
            "Maximum \u00fcber x Element von X von f(x)",
        ),
        (
            r"T = 10^{4}\,\mathrm{K}",
            "T equals 10 to the power of 4 kelvin",
            "T gleich 10 hoch 4 Kelvin",
        ),
        (r"\|x\|_2", "the 2-norm of x", "2-Norm von x"),
        (r"\frac{\partial L}{\partial w}", "partial L by partial w", "del L nach del w"),
    ],
)
def test_a_formula_is_heard_in_words(tex: str, english: str, german: str) -> None:
    assert heard(tex, "en") == english
    assert heard(tex, "de") == german


def test_prices_stay_text_and_a_display_formula_keeps_its_tex() -> None:
    source = b"From $5 to $10.\n\n$$\n\\frac{a}{b}\n$$\n"
    lines = [found.text for found in read_markdown(source, "a.md").pages[0].lines]
    assert lines == ["From $5 to $10.", r"\frac{a}{b}"]


_PIECES = [
    *(r"\alpha", r"\frac", r"\sqrt", r"\hat", r"\text", r"\mathbb", r"\left", r"\right", r"\sum"),
    *(r"\,", r"\circ", r"\not", r"\binom", r"\mathrm", r"\operatorname", r"\{", r"\\", "{", "}"),
    *(
        "^",
        "_",
        "'",
        "[",
        "]",
        "(",
        ")",
        ".",
        ",",
        "1",
        "23",
        "x",
        "R",
        "+",
        "-",
        "<",
        "&",
        "%",
        " ",
    ),
]


@given(st.lists(st.sampled_from(_PIECES), max_size=14).map("".join))
@example(r"\left.")
@example(r"^{13}\mathrm{C}")
@example(r"\sqrt[")
def test_any_tex_is_well_formed_maths_or_stays_as_typed(tex: str) -> None:
    written = mathml(tex)
    if written is None:
        return
    opened: list[str] = []
    for closing, name, alone in re.findall(r"<(/?)([a-z]+)[^>]*?(/?)>", written):
        if closing:
            assert opened.pop() == name
        elif not alone:
            opened.append(name)
    assert not opened
    assert "\\" not in re.sub(r"<[^>]*>", "", written)


@pytest.mark.parametrize(
    "written",
    [
        lambda n: r"\alpha + " * (n // 9),
        lambda n: r"\frac{a}{b}" * (n // 11),
        lambda n: "x_1^2" * (n // 5) + r"\pi",
        lambda n: "{" * n,
        lambda n: r"\text{" + "a" * n,
        lambda n: r"\mathrm{" + "a" * n + "}",
        lambda n: "1" * n + r"\pi",
        lambda n: "x" + "'" * n + r"\pi",
    ],
)
def test_a_long_formula_is_read_in_linear_time(written: Callable[[int], str]) -> None:
    assert_linear(mathml, written, 40_000)
