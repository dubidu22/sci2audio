"""Shortened month names beside a day or a year, and the dash between two months (#2669): "Jan.
2019" is "January 2019", "am 12. Dez." "am 12. Dezember" and "Jan.-Mar. 2020" "January to March
2020". Alone the short forms stay as printed: "Jan" is a name and "Mar" may be one."""

from __future__ import annotations

import re
from collections.abc import Iterator
from functools import cache
from typing import NamedTuple

_SHORT = {
    "en": {
        **{"Jan": "January", "Feb": "February", "Mar": "March", "Apr": "April", "Jun": "June"},
        **{"Jul": "July", "Aug": "August", "Sep": "September", "Sept": "September"},
        **{"Oct": "October", "Nov": "November", "Dec": "December"},
    },
    "de": {
        **{"Jan": "Januar", "Feb": "Februar", "Febr": "Februar", "Mär": "März", "Mrz": "März"},
        **{"Apr": "April", "Jun": "Juni", "Jul": "Juli", "Aug": "August", "Sep": "September"},
        **{"Sept": "September", "Okt": "Oktober", "Nov": "November", "Dez": "Dezember"},
    },
}
_UNSHORTENED = {"en": ("May",), "de": ("Mai",)}
_YEAR = r"(?:1[5-9]|20)\d\d(?!\d|[.,]\d)"
_DAY = {
    "en": r"(?:[12]\d|3[01]|0?[1-9])(?:st|nd|rd|th)?",
    "de": r"(?:[12]\d|3[01]|0?[1-9])\.",
}
_TO = {"en": " to ", "de": " bis "}
_AND = {"en": r"to|and|or|through|until", "de": r"bis|und|oder"}


# "(Smith, Jan. 2019)" stays as printed: "(Smith, January 2019)" is a citation of two authors to
# the citations step, and a second run would take it out
_CITED_BEFORE = re.compile(r"[(;][^()]*[^\W\d_],\s\Z")
_CITED_AFTER = re.compile(rf"\s{_YEAR}[a-z]?\s?[);]")
_WINDOW = 96
# "late Nov.", "mid-Sept.", "Ende Jun.", "Anf. Okt.": a part of a month is a date too (#2935)
_PART_BEFORE = {
    # ... and after a word of time, at the sentence's end too: "in Feb." (#3056)
    "en": re.compile(
        r"\b(?:[Ee]arly\s|[Mm]id[\s-]|[Ll]ate\s|(?:[Ii]n|[Ss]ince|[Uu]ntil|[Dd]uring|[Ll]ast|[Nn]ext)\s)\Z"
    ),
    "de": re.compile(r"\b(?:Anfang|Anf\.|Mitte|Ende|[Ii]m|[Ss]eit|[Aa]b)\s\Z"),
}


class MonthReading(NamedTuple):
    start: int
    end: int
    words: str


class _Patterns(NamedTuple):
    short: re.Pattern[str]
    range: re.Pattern[str]
    year_after: re.Pattern[str]
    day_after: re.Pattern[str]
    day_before: re.Pattern[str]
    ends: re.Pattern[str]


@cache
def _patterns(language: str) -> _Patterns:
    short = _SHORT[language]
    shorts = "|".join(sorted(short, key=len, reverse=True))
    full = "|".join(sorted({*short.values(), *_UNSHORTENED[language]}, key=len, reverse=True))
    day = _DAY[language]
    month = rf"(?:(?:{full})(?!\w)|(?:{shorts})(?:\.|(?!\w)))"
    return _Patterns(
        re.compile(rf"(?:(?<![\w.-])|(?<=\b[Mm]id-))(?P<month>{shorts})(?P<stop>\.)?(?!\w)"),
        re.compile(
            rf"(?<![\w.-])(?P<first>{month})"
            rf"(?P<join>\s?[\u2013\u2014-]\s?|\s?/\s?|\s(?:{_AND[language]})\s)"
            rf"(?:{day}\s)?(?P<second>{month})(?P<year>,?\s{_YEAR})?"
        ),
        # "Dec., 2020" is a date; "(Jan, 2019)" may be an author's name
        re.compile(rf"(?:(?<=\.),)?\s{_YEAR}" if language == "en" else rf"\s{_YEAR}"),
        # "Jan. 12" and "Jan 12, 2019"; only English sets the day after the month
        # ... and "Mar. 3rd" (#2882)
        re.compile(
            rf"\s{day}(?:,?\s{_YEAR}|(?<=\d)(?![\w/:\u2013-]|[.,]\d|,\s\d{{4}}))"
            + (
                r"|\s\d{1,2}(?:st|nd|rd|th)(?!\w)"
                r"|\s(?:[12]?\d|3[01])\s?[\u2013-]\s?(?:[12]?\d|3[01])(?![\w/:\u2013-]|[.,]\d)"
                if language == "en"
                else ""
            )
        ),
        re.compile(rf"(?<![\w.,/:\u2013-]){day}(?:\s?[\u2013-]\s?{day})?\s\Z"),
        re.compile(r"\s*(?:[,;:)\]]|\Z)"),
    )


def month_readings(text: str, language: str) -> Iterator[MonthReading]:
    """The shortened months of `text` that stand beside a day, a year or another month that
    does, each with its full stop, and the dashes between two months, in text order."""
    if language not in _SHORT:
        return
    patterns, names = _patterns(language), _SHORT[language]
    dates: set[int] = set()  # where the months of a range that is a date start
    dashes: list[MonthReading] = []
    for match in patterns.range.finditer(text):
        first, second = match["first"], match["second"]
        stops = first.endswith(".") and second.endswith(".")
        full = not any(_name(month) in names for month in (first, second))
        # "3. Jan.-5. März": a day after the dash (#2876); "von Jan.-März", "from Jan. to March":
        # one name in full (#2916), but "Jan. and March" may be two people
        clear = all(month.endswith(".") or month not in names for month in (first, second))
        day = match.end("join") < match.start("second")
        ranged = match["join"].strip() not in ("/", "and", "or", "und", "oder")
        if not (match["year"] or stops or full or (clear and (day or ranged))):
            continue
        dates |= {match.start("first"), match.start("second")}
        if match["join"].strip() in ("\u2013", "\u2014", "-"):
            dashes.append(MonthReading(*match.span("join"), _TO[language]))
    found = [
        MonthReading(*match.span(), names[match["month"]])
        for match in patterns.short.finditer(text)
        if match.start() in dates or _is_date(text, match, patterns, language)
    ]
    # a month glued to the range's hyphen, where `short` finds none: "Jan.-Mar. 2020" (#2876)
    starts = {reading.start for reading in found}
    glued = [
        MonthReading(*match.span("second"), names[_name(match["second"])])
        for match in patterns.range.finditer(text)
        if match.start("second") in dates - starts and _name(match["second"]) in names
    ]
    yield from sorted([*found, *glued, *dashes])


def _name(month: str) -> str:
    return month.rstrip(".")


def _is_date(text: str, match: re.Match[str], patterns: _Patterns, language: str) -> bool:
    end, stop = match.end(), match["stop"] is not None
    if _CITED_AFTER.match(text, end) and _CITED_BEFORE.search(
        text, max(0, match.start() - _WINDOW), match.start()
    ):
        return False
    if patterns.year_after.match(text, end):
        return True
    if stop and _PART_BEFORE[language].search(text, max(0, match.start() - 8), match.start()):
        return True
    if language == "en" and (after := patterns.day_after.match(text, end)) is not None:
        return stop or after.group()[-4:].isdigit()
    if patterns.day_before.search(text, max(0, match.start() - 16), match.start()) is None:
        return False
    return stop or (language == "en" and patterns.ends.match(text, end) is not None)
