"""The slash of a fraction whose parts are letters (#3115): "v = d/t", "the ratio a/b". Both voices
leave it out, so a division was heard as a product. It is read only right after an equals sign, or
after the word "ratio": "n/a", "S/N", "sex = M/F" and units stay."""

from __future__ import annotations

import re
from collections.abc import Iterator

_GREEK = "\u0391-\u03c9\u03d1\u03d5\u03f5"
_LOWERED = "\u2080-\u208e\u2090-\u209c\u1d62-\u1d6a\u2c7c"
_MARKS = rf"[{_LOWERED}\u2032\u0302-\u0304\u00b2\u00b3\u2074-\u2079]"
# a run of variables, each with its index and power: "Gm\u2081m\u2082", "2\u03c0", "\u0394t"
_LETTERS = (
    rf"\u221a?(?:[\u0394\u2206]?(?:[A-Za-z{_GREEK}]|[\u210e\u210f\u2113])"
    rf"(?:_[A-Za-z0-9]|{_MARKS})*){{1,4}}"
    rf"(?![A-Za-z{_GREEK}])"
)
_NUMBER = r"(?:\d{1,6}(?:[.,]\d{1,4})?|[\u00bc-\u00be\u2150-\u215e])"
_TOKEN = re.compile(
    rf"\s?(?:(?P<side>(?P<count>{_NUMBER})?{_LETTERS})|(?P<number>{_NUMBER})(?![\w%\u00b0])"
    r"|(?P<open>\u221a?[(\[])|(?P<close>[)\]][\u00b2\u00b3]?)|(?P<over>/)"
    r"|(?P<sign>[+\u2212\u00b1\u00b7\u22c5*\u00d7-]))"
)
# "KE =", "x\u2081 =", "f(x) ="; a longer word before the sign names no quantity ("state = on/off"),
# nor does "that is =", the reading of "i.e. =". Another sign of mathematics needs nothing before
# it: "(i.e. \u221d 1/n)"
_RELATION = re.compile(
    rf"(?:(?:(?<![\w.?&/])(?!ist?\s)[\u0394\u2206\u221a]?[A-Za-z{_GREEK}](?:\w|{_MARKS}){{0,3}}|[)\]|])"
    r"\s?:?=|[\u2248\u221d\u2261\u2264\u2265])(?![=>])"
)
_RATIO = {
    "en": re.compile(r"\b(?:[Rr]atio|[Qq]uotient|[Ff]raction)s?\s(?:of\s)?(?=\S{1,9}/)"),
    "de": re.compile(
        r"\b(?:Verh\u00e4ltnis(?:se)?|Quotient(?:en)?|Bruch|Br\u00fcche)\s(?:von\s)?(?=\S{1,9}/)"
    ),
}
_WORDS = {"en": " over ", "de": " durch "}
# letters that are a word, a unit or a code, not a run of variables
_NO_VARIABLES = frozenset(
    {
        *("an", "and", "as", "at", "by", "de", "do", "er", "es", "he", "her", "his", "if", "im"),
        *("in", "is", "it", "me", "my", "no", "of", "off", "on", "or", "out", "she", "so", "the"),
        *("to", "un", "und", "up", "we", "yes", "zu", "am", "ja", "id", "ok", "us", "uk", "eu"),
        *("km", "mg", "ml", "mm", "cm", "dl", "dm", "fl", "ft", "hr", "kg", "kb", "kj", "kw", "lb"),
        *("mb", "mi", "min", "ms", "ng", "nm", "ns", "oz", "pg", "pm", "sec", "tv", "pc"),
    }
)
_CODES = frozenset(
    {
        *("n/a", "w/o", "w/e", "i/o", "y/n", "t/f", "m/f", "f/m", "a/c", "r/w", "b/w", "s/n"),
        *("c/o", "w/w", "w/v", "v/v"),
    }
)
# "v = 5m/s", an amount with its unit
_AN_AMOUNT = re.compile(
    r"\d[kcm\u00b5\u03bcnMG]?(?:m|g|J|W|V|A|L|l|N|C|K|B|b|U)/(?:[cmk]?m|s|h|[mk]?g|[md]?[Ll]|K|C|N|A|V)"
    r"(?![A-Za-z])"
)
_LONGEST = 60  # tokens of one side of an equation


def fractions_of_letters(text: str, language: str) -> Iterator[tuple[int, int, str]]:
    """The slashes read "over", as (start, end, words)."""
    if "/" not in text:
        return
    said = _WORDS[language]
    for match in _RELATION.finditer(text):
        for start, end in _slashes(text, match.end(), _LONGEST):
            yield start, end, said
    for match in _RATIO[language].finditer(text):
        for start, end in _slashes(text, match.end(), 3):
            yield start, end, said


def _slashes(text: str, at: int, most: int) -> list[tuple[int, int]]:
    """The slashes of the formula that begins at `at`, up to the first piece that is none. None
    where one part follows another by a slash again: "a/b/c" may be a path."""
    found: list[tuple[int, int]] = []
    before, left = "", ""
    slash: tuple[int, int] | None = None
    divided = False  # the piece before stands under a slash
    for _ in range(most):
        match = _TOKEN.match(text, at)
        if match is None:
            break
        kind = "side" if match["side"] else match.lastgroup or ""
        piece = match[0].strip()
        if kind == "over":
            if before not in ("side", "number", "close"):
                break
            if divided:
                return []
            slash = match.span()
        else:
            beside = kind in ("side", "number", "open") and before in ("side", "number", "close")
            if beside and (match[0][0].isspace() or kind == "number"):
                break  # the words after the formula
            if kind == "side" and _no_variables(text, match):
                break
            divided = False
            if slash is not None:
                numbers = kind == "number" and _is_a_number(left)
                if kind in ("close", "sign") or numbers or f"{left}/{piece}".lower() in _CODES:
                    break
                found.append((slash[0], slash[1] + match[0][0].isspace()))
                slash, divided = None, kind != "open"
            left = piece
        before, at = kind, match.end()
    return found


def _is_a_number(left: str) -> bool:
    return not any(letter.isalpha() for letter in left) and left[-1:] not in ")]"


def _no_variables(text: str, match: re.Match[str]) -> bool:
    if match["count"] and _AN_AMOUNT.match(text, match.end("count") - 1):
        return True
    letters = match["side"][len(match["count"] or "") :]
    if letters[:1] in ("\u00b5", "\u03bc") and letters[1:] in tuple("glmsMA"):
        return True  # "1/\u03bcg"
    if not letters.isascii() or not letters.isalpha():
        return False
    return letters.lower() in _NO_VARIABLES or (len(letters) > 2 and letters.islower())
