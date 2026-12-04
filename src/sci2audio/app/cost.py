"""What a request to a model costs: the models the AI chooser may ask and their prices
(ADR 0002). Pure: no file, no network, no clock."""

from __future__ import annotations

import math
from collections.abc import Sequence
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

# How many characters of a request make a token, the tokens a request costs beyond its
# text (the answer format), and the tokens an answer takes. Set a little above the four
# requests of the calibration run (#1678: about 2.4 characters a token, about 210 tokens
# beyond the text, about 20 output tokens and 11 to 12 a question), so the estimate errs high.
CHARS_PER_TOKEN = 2.5
OVERHEAD_TOKENS = 256
OUTPUT_BASE = 100
OUTPUT_PER_QUESTION = 12

# Sums of prices carry rounding of their own, far below any price: without this room a
# limit set to exactly the proposed one could cut the last request it was worked out for.
_ROUNDING = 1e-9


@dataclass(frozen=True)
class Usage:
    """The tokens requests were billed for, and how many requests."""

    input: int = 0
    output: int = 0
    cache_read: int = 0
    cache_write: int = 0
    requests: int = 0

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            self.input + other.input,
            self.output + other.output,
            self.cache_read + other.cache_read,
            self.cache_write + other.cache_write,
            self.requests + other.requests,
        )


def cost(usage: Usage, model: str) -> float:
    """What this usage costs in dollars at the model's prices."""
    price = PRICES[model]
    return (
        usage.input * price.input
        + usage.output * price.output
        + usage.cache_read * price.cache_read
        + usage.cache_write * price.cache_write
    ) / 1_000_000


def max_tokens(questions: int) -> int:
    """The most tokens the answer to a request with this many questions may take."""
    return 1024 + 64 * questions


def worst_case(request_bytes: int, questions: int, model: str) -> float:
    """The most a request can cost in dollars: a token is at least one byte, and the
    answer ends at `max_tokens`."""
    return cost(Usage(request_bytes + OVERHEAD_TOKENS, max_tokens(questions)), model)


@dataclass(frozen=True)
class CostEstimate:
    """What a document's requests are expected to cost, and the most they can."""

    questions: int
    requests: int
    dollars: float  # expected
    worst: float  # the sum of every request's worst case


def estimate_cost(batches: Sequence[tuple[int, int]], model: str) -> CostEstimate:
    """The estimate for these requests, each given as (its bytes, its questions)."""
    price = PRICES[model]
    dollars = sum(
        (math.ceil(size / CHARS_PER_TOKEN) + OVERHEAD_TOKENS) * price.input
        + (OUTPUT_BASE + OUTPUT_PER_QUESTION * questions) * price.output
        for size, questions in batches
    )
    return CostEstimate(
        sum(questions for _, questions in batches),
        len(batches),
        dollars / 1_000_000,
        sum(worst_case(size, questions, model) for size, questions in batches),
    )


def proposed_limit(spent: float, worst: float) -> float:
    """The limit proposed for a document: what it has cost so far plus the worst case of
    what is left to ask, rounded up to 10 cents, and at least 10 cents in all when
    anything is left: the limit is the document's, so what an earlier model spent is no
    reason to propose more. Up to this limit no request is cut (`Budget`)."""
    wanted = max(spent + worst, 0.10) if worst > 0 else spent
    return math.ceil(wanted * 10 - _ROUNDING) / 10


class Budget:
    """A spending limit in dollars and what is spent of it; every request is checked by
    its worst case before it is sent, so what is spent never passes the limit."""

    def __init__(self, limit: float, spent: float = 0.0) -> None:
        self.limit = limit
        self.spent = spent

    def allows(self, worst: float) -> bool:
        """True if a request that costs at most `worst` stays within the limit."""
        return self.spent + worst <= self.limit + _ROUNDING

    def charge(self, actual: float) -> None:
        """Count what a request did cost."""
        self.spent += actual
