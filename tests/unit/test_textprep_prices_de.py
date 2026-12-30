"""German prices with two decimals (#3042)."""

import pytest

from sci2audio.textprep.prices_de import prices_de


def _said(text: str) -> str:
    for price in sorted(prices_de(text), key=lambda one: one.start, reverse=True):
        text = text[: price.start] + price.replacement + text[price.end :]
    return text


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("50,00 \u20ac", "50 Euro"),
        ("99,99 \u20ac", "99 Euro 99"),
        ("0,05 \u20ac", "5 Cent"),
        ("1.250,00 $", "1250 Dollar"),
        ("f\u00fcr 1,00 \u20ac", "f\u00fcr einen Euro"),
        ("mit 1,50 \u20ac", "mit einem Euro 50"),
        ("10,00\u201320,00 \u20ac", "10 bis 20 Euro"),
        ("zwischen 9,99 und 14,99 \u20ac", "zwischen 9 Euro 99 und 14 Euro 99"),
        ("\u20ac 9,99 und 7,05 Euro", "9 Euro 99 und 7 Euro 5"),
        ("50,00 \u20ac/kg", "50 \u20ac/kg"),
        ("CHF 20,00", "20 Schweizer Franken"),
    ],
)
def test_a_price_is_said_as_people_say_it(printed: str, said: str) -> None:
    assert _said(printed) == said


@pytest.mark.parametrize(
    "text",
    [
        *(
            "1,50 Mio. \u20ac",
            "12,5 \u20ac",
            "0,123 \u20ac",
            "3,50 \u20ac/kg",
            "5,50 CHF",
            "eine 9,99-Euro-App",
        ),
        *("50,00 %", "x-5,00 \u20ac", "\u20ac 1,50 Mio.", "50 \u20ac"),
    ],
)
def test_any_other_amount_stays_a_decimal(text: str) -> None:
    assert _said(text) == text


def test_a_long_block_takes_linear_time() -> None:
    assert _said("5,00 und " * 20_000) == "5,00 und " * 20_000
