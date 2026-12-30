"""Signs of a formula inside a sentence that the voices drop or misread (#3051)."""

import time

import pytest

from sci2audio.core import BlockKind
from sci2audio.testing import make_document, rebuilt_from_script
from sci2audio.textprep import StepContext, run_steps, spoken_text
from sci2audio.textprep.inline_maths import inline_maths, numbered_maths


def _spoken(text: str, language: str = "en") -> str:
    forms = [(form.start, form.end, form.words) for form in inline_maths(text, language)]
    forms += [
        (found.start, found.end, found.replacement) for found in numbered_maths(text, language)
    ]
    for start, end, words in sorted(forms, reverse=True):
        text = text[:start] + words + text[end:]
    return text


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("‖x‖ and ∥Ax \u2212 b∥", "the norm of x and the norm of Ax \u2212 b"),
        ("‖x \u2212 y‖²", "the norm of x \u2212 y squared"),
        ("‖x‖₂ and ‖x‖∞", "the 2-norm of x and the infinity-norm of x"),
        ("2‖x‖", "2 the norm of x"),
        ("the norm ‖x‖ of x", "the norm of x of x"),
        ("let ‖ ⋅ ‖ be", "let the norm be"),
        ("∥ ∇f(x) ∥ < 1", "the norm of ∇f(x)  < 1"),
    ],
)
def test_a_norm_is_said(text: str, said: str) -> None:
    assert _spoken(text) == said


@pytest.mark.parametrize(
    "text",
    ["KL(p ∥ q)", "a ∥ b and c ∥ d", "a ∥ b, c ∥ d", "AB ∥ CD", "x ∥ y ∥ z", "one ‖x sign"],
)
def test_parallel_lines_and_a_divergence_stay(text: str) -> None:
    assert _spoken(text) == text


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("|x| < 1", "the absolute value of x < 1"),
        ("|a \u2212 b|", "the absolute value of a \u2212 b"),
        ("|f(x)|²", "the absolute value of f(x)²"),  # its power is the numbers step's
        ("|\u22123|", "the absolute value of \u22123"),
        ("the absolute value |x| is", "the absolute value of x is"),
        ("|S| is the number of states", "the size of S is the number of states"),
    ],
)
def test_bars_around_a_value_are_said(text: str, said: str) -> None:
    assert _spoken(text) == said


@pytest.mark.parametrize(
    "text",
    ["|A| = 0", "| a | b |", "|a|b|c|", "the |name| flag", "a || b", "|ψ⟩", "⟨u|v⟩", "ls | wc -l"],
)
def test_other_bars_stay(text: str) -> None:
    assert _spoken(text) == text


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("p(y|x)", "p(y given x)"),
        ("P(A | B, C)", "P(A given B, C)"),
        ("E[X | Y = y]", "E[X given Y = y]"),
        ("ξ(Y Z | X)", "ξ(Y Z given X)"),
        ("P(|x| > t | y)", "P(the absolute value of x > t given y)"),
        ("{x | x > 0}", "{x such that x > 0}"),
        ("{n : n ≤ 3}", "{n such that n ≤ 3}"),
        ("f(a|b) and {a | b}", "f(a|b) and {a | b}"),
    ],
)
def test_a_condition_is_said(text: str, said: str) -> None:
    assert _spoken(text) == said


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("as n → ∞", "as n goes to ∞"),
        ("x → 0.", "x goes to 0."),
        ("lim_{x → 0} f(x)", "the limit as x goes to 0 of f(x)"),
        ("the limit limₙ→∞ aₙ", "the limit as n goes to ∞ of a n"),
        ("f : X → Y", "f from X to Y"),
        ("f: \u211d \u00d7 \u211d → [0, 1]", "f from \u211d \u00d7 \u211d to [0, 1]"),
        ("x 7→ y(x)", "x maps to y(x)"),
        ("Step a: Go → next", "Step a: Go → next"),
        ("X → Y Z", "X → Y Z"),
        ("x → 0.5", "x → 0.5"),
    ],
)
def test_an_arrow_is_said_where_one_meaning_is_left(text: str, said: str) -> None:
    assert _spoken(text) == said


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("∫₀¹ f", "the integral from 0 to 1 of f"),
        ("∫₋₁¹ f", "the integral from minus 1 to 1 of f"),
        ("∫_a^b f", "the integral from a to b of f"),
        ("∫_{0}^{∞} f", "the integral from 0 to ∞ of f"),
        ("the sum Σᵢ xᵢ", "the sum over i of x i"),
        ("∏ₖ₌₁ᵐ aₖ", "the product from k equals 1 to m of a k"),
        ("xᵢⱼ and aₙ₊₁", "x i j and a n plus 1"),
        ("vₘₐₓ", "v max"),
        ("⌈n/2⌉ or ⌊n/2⌋", "n/2 rounded up or n/2 rounded down"),
        ("A⁻¹b", "A to the power of minus 1 b"),
        ("N(0, \u03c3²I)", "N(0, \u03c3 squared I)"),
        ("\u03c3²/n", "\u03c3 squared over n"),
        ("Σ₁ and x₁", "Σ₁ and x₁"),
        ("5 W⁻¹m and cm²/N", "5 W⁻¹m and cm²/N"),
    ],
)
def test_limits_and_indices_are_said(text: str, said: str) -> None:
    assert _spoken(text) == said


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("Die Norm ‖x‖ und ‖y‖₂", "Die Norm von x und 2-Norm von y"),
        ("der Betrag |x|", "der Betrag von x"),
        ("|M| ist die Anzahl", "Größe von M ist die Anzahl"),
        ("p(y|x) für n → ∞", "p(y gegeben x) für n gegen ∞"),
        ("f : X → Y", "f von X nach Y"),
        ("∫₀¹ f", "Integral von 0 bis 1 über f"),
        ("die Summe Σᵢ xᵢ", "die Summe über i von x i"),
        ("limₙ→∞ aₙ", "Limes für n gegen ∞ von a n"),
    ],
)
def test_the_signs_are_said_in_german(text: str, said: str) -> None:
    assert _spoken(text, "de") == said


@pytest.mark.parametrize("language", ["en", "de"])
def test_a_second_run_changes_nothing(language: str) -> None:
    text = "Here c = ‖x‖₂² and |x \u2212 y| = 1 as n → ∞, with ‖ ∇f(x) ‖ ≤ ∫₀¹ p(y|x) and Σᵢ₌₁ⁿ xᵢ."
    document, context = (
        make_document([(BlockKind.PARAGRAPH, text)], language),
        StepContext(language),
    )
    first = run_steps(document, context, strict=True).script()
    second = run_steps(rebuilt_from_script(document, first), context, strict=True).script()
    assert spoken_text(second) == spoken_text(first)


@pytest.mark.parametrize(
    "piece",
    [
        "|",
        "‖",
        "| ",
        "p(",
        "p(a|",
        "{a |",
        "f: ",
        "f: a → ",
        "∫_{",
        "Σᵢ",
        "|a \u2212 ",
        "xᵢ",
        "P(|a| ",
    ],
)
def test_the_rules_take_time_in_step_with_the_length(piece: str) -> None:
    def seconds(length: int) -> float:
        text = piece * (length // len(piece))
        best = float("inf")
        for _ in range(3):
            start = time.perf_counter()
            inline_maths(text, "en")
            list(numbered_maths(text, "en"))
            best = min(best, time.perf_counter() - start)
        return best

    assert seconds(40_000) < 0.02 + 8 * seconds(10_000)


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("let \U0001d719 \u2236 \U0001d44b \u2192 \U0001d43b.", "let \u03c6 from X to H."),
        ("as \U0001d45b \u2192 0", "as n goes to 0"),
        ("|\U0001d465| is", "the absolute value of x is"),
        ("\U0001d45b/2 points", "n over 2 points"),
        ("\U0001d465**2 holds", "x squared holds"),
        ("\u222b\u2080\u00b9 \U0001d453", "the integral from 0 to 1 of f"),
    ],
)
def test_an_italic_maths_letter_counts_as_the_plain_one(text: str, said: str) -> None:
    document, context = make_document([(BlockKind.PARAGRAPH, text)], "en"), StepContext("en")
    first = run_steps(document, context, strict=True).script()
    second = run_steps(rebuilt_from_script(document, first), context, strict=True).script()
    assert (spoken_text(first), spoken_text(second)) == (said, said)


@pytest.mark.parametrize(
    ("text", "language", "said"),
    [
        ("x \u2190\u2212 x + 1", "en", "x becomes x + 1"),
        ("x \u2190\u2212 x + 1", "de", "x wird zu x + 1"),
        ("x\u2190\u2212x", "en", "x becomes \u2212x"),
        ("a \u2190\u22121", "en", "a \u21901"),
        ("\u222b\u2080\u00b9 f", "en-US", "the integral from 0 to 1 of f"),
        ("\u2016 \u22c5 \u2016H", "en", "the norm H"),
        ("\u2016x\u2016 \u22c5 \u2016y\u2016", "en", "the norm of x times the norm of y"),
    ],
)
def test_the_numbers_step_reads_the_signs_with_digits(text: str, language: str, said: str) -> None:
    document, context = (
        make_document([(BlockKind.PARAGRAPH, text)], language),
        StepContext(language),
    )
    first = run_steps(document, context, strict=True).script()
    second = run_steps(rebuilt_from_script(document, first), context, strict=True).script()
    assert (spoken_text(first), spoken_text(second)) == (said, said)
