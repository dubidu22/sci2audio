"""The signs and short forms of birth, death and marriage before a day or a year (#3064).

"(* 28. August 1749; \u2020 22. M\u00e4rz 1832)" is "geboren am achtundzwanzigsten August \u2026
gestorben am zweiundzwanzigsten M\u00e4rz". Both voices drop the signs, and "geb. 12.3.1901" was
read "geboren zw\u00f6lfter M\u00e4rz": with "am" the date takes its ending. A star or a dagger
that opens a note stays as printed.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

Rule = tuple[re.Pattern[str], str]
LIFE_SIGNS = frozenset("*\u2020\u271d\u26ad\u221e")

_MONTH_DE = (
    r"(?:Jan(?:uar|\.)|J\u00e4nner|Feb(?:ruar|r?\.)|M\u00e4r(?:z|\.)|Apr(?:il|\.)|Mai|Jun[i.]|Jul[i.]"
    r"|Aug(?:ust|\.)|Sept?(?:ember|\.)|Okt(?:ober|\.)|Nov(?:ember|\.)|Dez(?:ember|\.))"
)
_DAY_DE = (
    r"(?:0?[1-9]|[12]\d|3[01])\.\s?"
    rf"(?:(?:0?[1-9]|1[0-2])\.\s?(?:[12]\d\d\d|\d\d)(?!\d)|{_MONTH_DE}(?:\s\d{{3,4}}(?!\d))?)"
)
_MONTH_EN = (
    r"(?:Jan(?:uary|\.)?|Feb(?:ruary|\.)?|Mar(?:ch|\.)?|Apr(?:il|\.)?|May|June?|July?|Aug(?:ust|\.)?"
    r"|Sept?(?:ember|\.)?|Oct(?:ober|\.)?|Nov(?:ember|\.)?|Dec(?:ember|\.)?)"
)
_DAY_EN = rf"(?:\d{{1,2}}\s{_MONTH_EN}\s\d{{3,4}}(?!\d)|{_MONTH_EN}\s\d{{1,2}},\s\d{{3,4}}(?!\d))"
# a year is a life's inside a bracket or a row, and where nothing is counted after it
_LIFE_GOES_ON = (
    r"(?!\d)(?=\s*(?:[;,)\]/\u2013-]|\Z)|\.(?:\s|\Z)|\s(?:in|bei|at|near)\s[A-Z\u00c4\u00d6\u00dc])"
)
_YEAR_DE = rf"(?:(?:um|vor|nach|ca\.|etwa|wohl|vermutlich)\s)*\d{{3,4}}{_LIFE_GOES_ON}"
_YEAR_EN = rf"(?:(?:c\.|ca\.|circa|about|before|after)\s?)?\d{{3,4}}{_LIFE_GOES_ON}"
_ABOUT_DE = (
    r"(?:im|am|vor|nach|um|zwischen|Anfang|Mitte|Ende|Fr\u00fchjahr|Sommer|Herbst|Winter)\s"
    r"[^()\[\];,\n]{0,24}\d{3,4}(?!\d)"
)
_IN_A_ROW = r"(?:(?<=[(\[;,/])|(?<=[(\[;,/]\s))"
_AFTER_A_NAME = r"(?:(?<=[(\[;,/])|(?<=[\w.);,/\]]\s))"
# at a paragraph's start, only where the day goes on as a life's does
_FULL_DAY = r"(?:(?<=[(\[;,/])|(?<=[\w.);,/(\]]\s)|(?:\A|(?<=\n)))"


def _signed(language: str, sign: str, on: str, since: str, day: str, year: str) -> Iterator[Rule]:
    star = sign == r"\*"
    yield re.compile(rf"{_FULL_DAY}(?P<short>{sign}\s?)(?={day}{_LIFE_GOES_ON})"), on
    if not star:
        yield re.compile(rf"{_AFTER_A_NAME}(?P<short>{sign}\s?)(?={day})"), on
    row = _IN_A_ROW if star else _AFTER_A_NAME
    yield re.compile(rf"{row}(?P<short>{sign}\s?)(?={year})"), since
    if language == "de" and sign != "\u26ad":
        # "\u2020 Ende 1510", "\u2020 vor dem 26. Februar 1468"
        yield re.compile(rf"{_IN_A_ROW}(?P<short>{sign}\s?)(?={_ABOUT_DE})"), since


def _signs(language: str) -> Iterator[Rule]:
    day, year = (_DAY_DE, _YEAR_DE) if language == "de" else (_DAY_EN, _YEAR_EN)
    for sign, (on, since) in _SAID[language].items():
        yield from _signed(language, sign, on, since, day, year)


# before a day, and before a year; "(Heirat 1806)" would be an author and a year
_SAID = {
    "en": {
        r"\*": ("born ", "born "),
        "\u2020": ("died ", "died "),
        "\u271d": ("died ", "died "),
        "\u26ad": ("married ", "married "),
    },
    "de": {
        r"\*": ("geboren am ", "geboren "),
        "\u2020": ("gestorben am ", "gestorben "),
        "\u271d": ("gestorben am ", "gestorben "),
        "\u26ad": ("verheiratet seit dem ", "verheiratet seit "),
    },
}
_ABOUT_EN = r"(?:(?:ca?\.|circa|abt\.|about|before|after|bef\.|aft\.)\s)?"
ENGLISH: tuple[Rule, ...] = (
    *_signs("en"),
    (re.compile(rf"[(;,]\s?(?P<short>b\.\s)(?={_DAY_EN})"), "born "),
    (re.compile(rf"[(;,]\s?(?P<short>d\.\s)(?={_DAY_EN})"), "died "),
    # "b. ca. 1820, m. 1845, d. 1890": a family tree's row (#3104)
    (
        re.compile(
            rf"(?<![\w.])(?P<short>b\.\s)(?={_ABOUT_EN}\d{{4}}[,;]\s(?:m|d|bur|bapt|married|died)\b)"
        ),
        "born ",
    ),
    (
        re.compile(
            rf"(?<!\w)(?:b\.|born)\s{_ABOUT_EN}\d{{4}}[,;]\s(?P<short>m\.\s)(?={_ABOUT_EN}\d{{4}}(?!\d))"
        ),
        "married ",
    ),
    (
        re.compile(
            rf"(?<!\w)(?:[bm]\.|born|married)\s{_ABOUT_EN}\d{{4}}[,;]\s(?P<short>d\.\s)"
            rf"(?={_ABOUT_EN}\d{{4}}(?!\d))"
        ),
        "died ",
    ),
    # "b. 1952 in St. Louis, Mo., and d. 2011" (#3074)
    (
        re.compile(
            r"(?:\bborn|(?<!\w)b\.)\s[^;()\n]{4,60}\band\s(?P<short>d\.\s)(?=(?:in\s)?(?:1\d|20)\d\d(?!\d))"
        ),
        "died ",
    ),
)
GERMAN: tuple[Rule, ...] = (
    *_signs("de"),
    # the infinity sign for two rings, between a birth and a death; "get. 5.4." after a birth
    (
        re.compile(
            r"(?:[*\u2020]\s?|\bgeb(?:\.|oren)\s)[^\n]{3,60}[,;]\s(?P<short>\u221e\s?)(?=\d{4}(?!\d))"
        ),
        "verheiratet seit ",
    ),
    (
        re.compile(
            r"\b[Gg]eb(?:\.|oren)\s[^\n]{4,80}[,;]\s(?P<short>get\.\s)(?=\d{1,2}\.\s?\d{1,2}\.(?!\d))"
        ),
        "getauft am ",
    ),
    *(
        (
            re.compile(
                rf"(?:(?<=[(\[;,/\w])|(?<=[(\[;,/\w]\s)|\A)(?P<short>{short}\.\s)(?={_DAY_DE})"
            ),
            f"{words} am ",
        )
        for short, words in (
            ("geb", "geboren"),
            ("gest", "gestorben"),
            ("verst", "verstorben"),
            ("get", "getauft"),
            ("verh", "verheiratet"),
            ("gef", "gefallen"),
        )
    ),
)
