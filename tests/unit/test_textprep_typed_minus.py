"""A minus typed as a hyphen (#3105); its sentences are regression cases."""

from __future__ import annotations

import pytest
from linear_time import assert_linear

from sci2audio.textprep.typed_minus import typed_minus


def _read(text: str) -> str:
    for start, end, words in sorted(typed_minus(text), reverse=True):
        text = text[:start] + words + text[end:]
    return text


@pytest.mark.parametrize(
    ("printed", "read"),
    [
        ("a^2 - b^2 = (a - b)(a + b)", "a^2 minus b^2 = (a minus b)(a + b)"),
        ("f(n) = f(n-1) + f(n-2)", "f(n) = f(n minus 1) + f(n minus 2)"),
        ("|x - y| < 1", "|x minus y| < 1"),
        ("log(x) - log(y)", "log(x) minus log(y)"),
        ("the (1 - \u03b1) level", "the (1 minus \u03b1) level"),
        ("x+y-z", "x+y minus z"),
        ("y = -x", "y = minus x"),
        ("Then 1 - x = 3", "Then 1 minus x = 3"),
        ("exp(-x) and cos(-\u03b8)", "exp(minus x) and cos(minus \u03b8)"),
        ("[-a, a] and (-\u221e, 0]", "[minus a, a] and (minus \u221e, 0]"),
        ("(-b + c)", "(minus b + c)"),
        ("(b\u00b2 - 4ac)", "(b\u00b2 minus 4ac)"),
        ("|a - b| and \u2016x-y\u2016", "|a minus b| and \u2016x minus y\u2016"),
        ("x_{t-1} and a_{i-1,j-1}", "x_{t minus 1} and a_{i minus 1,j minus 1}"),
        ("the -log(p) value", "the minus log(p) value"),
    ],
)
def test_a_formula_s_dash_is_a_minus(printed: str, read: str) -> None:
    assert _read(printed) == read


@pytest.mark.parametrize(
    "printed",
    [
        "p = 0.05 - a common choice",
        "Team A - B = 3 goals",
        "Chapter 1 - X = 3",
        "Chapter I \u2013 X = 3",
        "k = 5 - 10 folds",
        "an i - v scale",
        "IL 1-\u03b2 rose",
        "x.org/?q=a-b",
        "https://x.org/a=b-c+d",
        "k-1/2",
        "10 kg m-1",
        "omega n-3 fatty acids",
        "(-a, b)",
        "| a - b |",
        "the -a option",
        "[-h, --help]",
    ],
)
def test_a_dash_elsewhere_stays(printed: str) -> None:
    assert _read(printed) == printed


@pytest.mark.parametrize(
    "piece",
    [
        "a - ",
        "= a - b ",
        "(x - ",
        "f(x) - ",
        "x_{a - ",
        "x-",
        "1 - ",
        "|a - ",
        "[-a, ",
        "_{a-1,",
        "(-",
    ],
)
def test_long_rows_of_dashes_take_linear_time(piece: str) -> None:
    assert_linear(lambda text: list(typed_minus(text)), lambda size: piece * size, 4000)
