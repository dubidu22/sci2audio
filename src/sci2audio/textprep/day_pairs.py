"""Two days printed as month and day, "from 2/1 to 4/30" (#3044).

One such pair is a fraction or a score ("4/5"). Two of them with a dash or "to" between are
days where one names a day that is no month (over 12), both are days of the calendar and a word
before them tells of time; "from 1/4 to 3/16" are parts of an inch."""

import calendar
import re
from collections.abc import Iterator

from sci2audio.textprep.notation import Candidate

_DAY = r"(?P<{0}>(?:0?[1-9]|1[0-2])/(?:0?[1-9]|[12]\d|3[01]))"
_PAIR = re.compile(
    r"(?<![\w.,/$-])"
    + _DAY.format("first")
    + r"(?P<joint>[ \u00a0]?[\u2013-][ \u00a0]?|\s(?:to|through|thru|until|and)\s)"
    + _DAY.format("second")
    + r"(?![\w/%\"\u2033-]|[.,]\d|\s?(?:in|inch(?:es)?|cups?|tsp|tbsp|miles?|mi|of)(?!\w))"
)
_OF_TIME = re.compile(
    r"\b(?:from|between|open|closed|runs?|ran|class(?:es)?|sessions?|season|dates?|weeks?|days|valid"
    r"|period|on|sale|exhibition|show|festival|term|semester|holidays?|vacation|trip|stay|or"
    r"|available|only|due|during|until|through)\b[^.;!?]{0,30}\Z",
    re.IGNORECASE,
)
_OF_AN_INCH = {2, 4, 8, 16}


def day_pairs(text: str) -> Iterator[Candidate]:
    """Both days of a pair in words, "February 1", and the dash between them "to"."""
    for match in _PAIR.finditer(text):
        first, second = (tuple(map(int, match[side].split("/"))) for side in ("first", "second"))
        if (
            max(first[1], second[1]) <= 12
            or first == second
            or {first[1], second[1]} <= _OF_AN_INCH
        ):
            continue
        if not _OF_TIME.search(text, max(0, match.start() - 45), match.start()):
            continue
        if any(day > calendar.monthrange(2000, month)[1] for month, day in (first, second)):
            continue
        for side, (month, day) in (("first", first), ("second", second)):
            said = f"{calendar.month_name[month]} {day}"
            yield Candidate(*match.span(side), said, f'day "{match[side]}" read as "{said}"')
        if match["joint"].strip() in ("-", "\u2013"):
            yield Candidate(*match.span("joint"), " to ", f'range "{match[0]}" read with "to"')
