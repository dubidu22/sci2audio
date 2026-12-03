"""What a request to a model costs: the models the AI chooser may ask and their prices
(ADR 0002). Pure: no file, no network, no clock."""

from __future__ import annotations

from dataclasses import dataclass

# The day the prices below were read off the provider's price list; every figure shown to
# the person names it, since a price may have changed since.
PRICES_DATE = "2026-12-03"


@dataclass(frozen=True)
class Price:
    """A model's prices in dollars per million tokens."""

    input: float
    output: float
    cache_read: float
    cache_write: float


# A model without a price here cannot be chosen: a spending limit means nothing for a
# request whose cost cannot be worked out beforehand.
PRICES: dict[str, Price] = {
    "claude-opus-5-5": Price(4.0, 20.0, 0.20, 5.0),
    "claude-haiku-5-5": Price(0.10, 0.50, 0.01, 0.125),
}
DEFAULT_MODEL = "claude-opus-5-5"
CHEAPER_MODEL = "claude-haiku-5-5"
MODEL_NAMES: dict[str, str] = {
    "claude-opus-5-5": "Claude Opus 5.5",
    "claude-haiku-5-5": "Claude Haiku 5.5",
}
