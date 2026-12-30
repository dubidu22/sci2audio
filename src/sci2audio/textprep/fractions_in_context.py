"""Fractions that are one where what stands beside them says so (#3041): "between -1/2 and 1/2",
"spin-1/2", "S = 3/2", "a 3/2-approximation". The voices say "one two" and "three two" for them.

A pair larger than one, or with a hyphen, may as well be "24/7", "50/50" or "10/12-year-olds", so
the numbers step leaves it as printed; here only a sign, "=", a bracket of numbers or a word that
takes a fraction makes it one."""

from __future__ import annotations

import re
from collections.abc import Iterator
from math import gcd

from sci2audio.textprep.short_forms import ShortForm

_EN = ("half", "third", "quarter", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth")
_DE = (
    *("halb", "Drittel", "Viertel", "F\u00fcnftel", "Sechstel", "Siebtel", "Achtel"),
    *("Neuntel", "Zehntel"),
)
_PARTS = {"en": _EN, "de": _DE}
_COUNTS_DE = (
    *("", "Ein", "Zwei", "Drei", "Vier", "F\u00fcnf", "Sechs", "Sieben", "Acht", "Neun", "Zehn"),
    *("Elf", "Zw\u00f6lf"),
)

_PAIR = re.compile(r"(?<![\w.,/:])(?P<n>\d{1,2})/(?P<d>10|[2-9])(?![\w/:^\u207a\u207b]|[.,]\d)")
# a sign, not the hyphen of "k-1/2", "2019-1/2" or "5 -1/2"
_SIGN = re.compile(r"(?:(?<![\s\S])|(?<=[\s(\[=,;\u00b1]))(?<!\d\s)[\u2212-]\Z")
_IS_ONE = re.compile(
    r"(?:[=\u2248\u2243~<>\u2264\u2265\u00b1]|\b(?:equals|gleich|plus\sor\sminus|plus\sminus))\s?\Z"
)
_NAMED = {
    "en": re.compile(
        r"\b(?:[Ss]pin|(?:[Ee]xponents?|[Ss]lopes?|[Pp]ower|[Ff]actors?)(?:\sof)?)\s\Z"
    ),
    "de": re.compile(r"\b(?:Spin|(?:Exponent(?:en)?|Steigung|Potenz|Faktor(?:en)?)(?:\svon)?)\s\Z"),
}
_SPIN = re.compile(r"\b[Ss]pin(?P<joint>-)\Z")
_THINGS = {
    "en": re.compile(
        r"(?P<gap>[ -])(?:approximations?|majority|powers?|laws?|rules?|exponents?|scaling|order"
        r"|conjecture|spectrum|waves?|turns?|circles?|filled|filling|full|empty)(?!\w)"
    ),
    "de": re.compile(r"(?P<gap>-)(?=[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df]{3})"),
}
_JOINED = re.compile(r"(?:,|,?\s(?:and|or|to|und|oder|bis))\s\Z")
_BETWEEN = re.compile(r"\b(?:[Bb]etween|[Ff]rom|[Zz]wischen|[Vv]on)\s\Z")
_NUMBER = r"[\u2212-]?\d{1,2}(?:/(?:10|[2-9]))?"
_BRACKET = re.compile(rf"[(\[]\s?{_NUMBER}(?:,\s?{_NUMBER})+\s?[)\]]")


def fractions_in_context(text: str, language: str) -> list[ShortForm]:
    """The fractions of `text` that only their context makes one, in words."""
    return list(_read(text, language)) if "/" in text else []


def _read(text: str, language: str) -> Iterator[ShortForm]:
    brackets = [
        match.span()
        for match in _BRACKET.finditer(text)
        if re.search(r"[\u2212-]", match[0]) or not re.search(r"/(?!2(?!\d))", match[0])
    ]
    last_end, last_part = -1, 0  # the fraction before, whose list "S = 1/2, 3/2 or 5/2" goes on
    for match in _PAIR.finditer(text):
        n, d, start, end = int(match["n"]), int(match["d"]), match.start(), match.end()
        before = text[max(0, start - 24) : start]
        sign = _SIGN.search(text, max(0, start - 3), start)
        spin = _SPIN.search(before)
        if (before[-1:] in "\u2212-" and before and not sign and not spin) or n == 0:
            continue
        thing = _THINGS[language].match(text, end)
        if not thing and text[end : end + 1] in ("-", "\u2212") and not spin:
            continue
        listed = d == last_part and _JOINED.fullmatch(text, last_end, start) is not None
        one = (
            sign
            or spin
            or listed
            or _IS_ONE.search(before)
            or _NAMED[language].search(before)
            or any(first < start and end <= last for first, last in brackets)
        )
        if n > d and gcd(n, d) != 1:
            continue  # "= 12/8": two counts or a time, no fraction anyone prints
        if one or (n < d and _BETWEEN.search(before)):  # "from 5/3 to 7/3" may be two days
            last_end, last_part = end, d
        if not one and not thing:
            continue
        if language == "en":
            yield from _in_english(match, sign, spin, thing)
        else:
            yield from _in_german(match, sign, spin, thing)


def _in_english(
    match: re.Match[str],
    sign: re.Match[str] | None,
    spin: re.Match[str] | None,
    thing: re.Match[str] | None,
) -> Iterator[ShortForm]:
    n, d = int(match["n"]), int(match["d"])
    hyphen = thing is not None and thing["gap"] == "-"
    if n < d and not hyphen and not spin and not (sign and sign[0] == "-"):
        return  # the numbers step reads it
    if spin:
        yield ShortForm(match.start() - 1, match.start(), " ")
    part = _PARTS["en"][d - 2]
    many = "halves" if d == 2 else f"{part}s"
    yield ShortForm(
        match.end("n"), match.end() + hyphen, f" {part if n == 1 else many}{' ' * hyphen}"
    )


def _in_german(
    match: re.Match[str],
    sign: re.Match[str] | None,
    spin: re.Match[str] | None,
    thing: re.Match[str] | None,
) -> Iterator[ShortForm]:
    n, d = int(match["n"]), int(match["d"])
    part = _PARTS["de"][d - 2]
    if n > 1 and d == 2:
        part = "Halbe"
    if spin or thing:
        if n >= len(_COUNTS_DE) or (thing and not spin and n < d):
            return  # "2/3-Mehrheit" is the numbers step's
        said = "einhalb" if (n, d) == (1, 2) else f"{_COUNTS_DE[n]}-{part}"
        yield ShortForm(*match.span(), said)
        return
    if n < d and not sign:
        return
    minus = "minus " if sign else ""
    start = match.start() - bool(sign)
    if n == 1:
        yield ShortForm(start, match.end(), f"{minus}ein {part}")
    else:
        yield ShortForm(start, match.end(), f"{minus}{n} {part}")
