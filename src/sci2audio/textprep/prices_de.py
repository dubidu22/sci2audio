"""German prices with two decimals, as they are said (#3042): "50,00 \u20ac" is "50 Euro",
"99,99 \u20ac" "99 Euro 99" and "0,50 \u20ac" "50 Cent"; the decimal rule says "50 Komma 0 0 Euro".

An amount with one or three decimals, one before "Mio." and a rate with cents ("3,50 \u20ac/kg")
stay decimals."""

from __future__ import annotations

import re
from collections.abc import Iterator

from sci2audio.textprep.notation import Candidate

_WITH_CENTS = {
    **{"\u20ac": "Euro", "EUR": "Euro", "Euro": "Euro", "$": "Dollar", "Dollar": "Dollar"},
    **{"US$": "US-Dollar", "USD": "US-Dollar", "US-Dollar": "US-Dollar"},
}
_WHOLE_ONLY = {
    **{"\u00a3": "Pfund", "GBP": "Pfund", "Pfund": "Pfund"},
    **{"CHF": "Schweizer Franken", "Franken": "Franken", "Schweizer Franken": "Schweizer Franken"},
}
_CURRENCIES = _WITH_CENTS | _WHOLE_ONLY
_SIGN = "|".join(sorted(map(re.escape, _CURRENCIES), key=len, reverse=True))
_AMOUNT = r"(?:\d{1,3}(?:[. \u00a0]\d{3})+|\d+),\d\d"
_START = (
    r"(?<![\w.,/:$\u20ac\u00a3+])(?<![\d$\u20ac\u00a3][ \u00a0])(?<!(?:EUR|CHF|USD|GBP)[ \u00a0])"
    r"(?<![\w)\]]-)"
)
_JOINT = r"[ \u00a0]?[\u2013\u2014-][ \u00a0]?|\s(?:bis|und|oder)\s"
# not before a compound ("9,99-Euro-App") nor before a rate's unit, which the units step reads
_AFTER = rf"(?P<gap>[ \u00a0]?)(?P<after>{_SIGN})(?![\w-])"
_PRICE = re.compile(
    rf"{_START}(?:(?P<low>{_AMOUNT})(?P<joint>{_JOINT}))?(?P<amount>{_AMOUNT}){_AFTER}"
    r"(?P<rate>[ \u00a0]?/)?"
)
_BEFORE = re.compile(
    rf"(?<![\w.,/$])(?<!\d[ \u00a0])(?P<before>{_SIGN})[ \u00a0]?"
    rf"(?:(?P<low>{_AMOUNT})(?P<joint>{_JOINT}))?(?P<amount>{_AMOUNT})"
    r"(?![\w/%]|[.,]\d|[ \u00a0](?:%|\u20ac|EUR|Euro|Mio|Mrd|Tsd|Million|Milliarde)|-\w)"
)
_ACCUSATIVE = re.compile(
    r"\b(?:f\u00fcr|um|durch|ohne|gegen|je|pro|\u00fcber|auf)\s\Z", re.IGNORECASE
)
_DATIVE = re.compile(r"\b(?:mit|von|zu|aus|bei|nach|ab|seit|zum|vom)\s\Z", re.IGNORECASE)


def _parts(printed: str) -> tuple[int, int]:
    whole, _, cents = printed.partition(",")
    return int(re.sub(r"\D", "", whole)), int(cents)


def _said(printed: str, currency: str, before: str) -> str:
    whole, cents = _parts(printed)
    one = "ein"
    if _ACCUSATIVE.search(before):
        one = "einen"
    elif _DATIVE.search(before):
        one = "einem"
    if not whole and cents:
        return f"{one if cents == 1 else cents} Cent"
    price = f"{one if whole == 1 else whole} {currency}"
    return f"{price} {cents}" if cents else price


def prices_de(text: str) -> Iterator[Candidate]:
    """The prices of `text`, each with its currency as it is said."""
    for match in _PRICE.finditer(text):
        yield from _read(text, match, match["after"], match["rate"] or "")
    for match in _BEFORE.finditer(text):
        yield from _read(text, match, match["before"], "")


def _read(text: str, match: re.Match[str], sign: str, rate: str) -> Iterator[Candidate]:
    low, amount = match["low"], match["amount"]
    whole = all(not _parts(printed)[1] for printed in (low, amount) if printed)
    if not whole and (sign in _WHOLE_ONLY or rate):
        return
    start, end = match.span()
    if rate:  # "50,00 \u20ac/kg": the units step reads the currency with its rate
        end = match.end("amount")
        words = str(_parts(amount)[0])
        if words == "1":
            return
    else:
        words = _said(amount, _CURRENCIES[sign], text[max(0, start - 8) : start] if not low else "")
    if low:
        joint = match["joint"] if match["joint"].strip().isalpha() else " bis "
        first = str(_parts(low)[0])
        if not whole:
            first = _said(low, _CURRENCIES[sign], text[max(0, start - 8) : start])
        words = f"{first}{joint}{words}"
    yield Candidate(start, end, words, f'price "{text[start:end]}" read as "{words}"')
