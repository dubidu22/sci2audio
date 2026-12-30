"""Two days printed as month and day, "from 2/1 to 4/30" (#3044).

"04/2020" after a word of time is a month of a year (#3049).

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


_MONTH = r"(?P<{0}>(?:0[1-9]|1[0-2])/)(?:19|20)\d\d"
_MONTHS = re.compile(
    r"(?<![\w.,/\u2013-])"
    + _MONTH.format("first")
    + r"(?:(?P<joint>[ \u00a0]?[\u2013-][ \u00a0]?)"
    + _MONTH.format("second")
    + r")?(?![\w/\u2013-]|[.,]\d)"
)
# no "Heft 04/2020", "Nr. 04/2020" nor "Directive 04/2020"
_SINCE = re.compile(
    r"\b(?:in|since|until|till?|from|to|by|of|and|before|after|during|as\sof|seit|bis|ab|von|vom|im"
    r"|vor|nach|und|Stand:?)\s\Z"
)
_IN = re.compile(r"\bin\s\Z")
_NAMES = {
    "en": tuple(calendar.month_name),
    "de": (
        *("", "Januar", "Februar", "M\u00e4rz", "April", "Mai", "Juni", "Juli", "August"),
        *("September", "Oktober", "November", "Dezember"),
    ),
}


# the last month of a card or a food, and a car's next inspection: "Expires 03/27", "HU 3/28",
# "EZ 05/98" (#3070). In English only as printed on cards, since "expires 3/27" is a day
_LAST_MONTH = {
    "en": re.compile(
        # an offer ends on a day, "Offer exp. 12/31" (#3113)
        r"(?<!\b[Oo]ffer )(?<!\b[Ss]ale )(?<!\b[Cc]oupon )(?<!\b[Dd]eal )"
        r"\b(?i:expir(?:es|ed|y|ation)(?:\sdate)?|exp\.?(?:\sdate)?|valid\s(?:thru|through|until)|use\sby"
        r"|best\s(?:before|by))(?:\send)?:?\s(?P<all>(?P<m>0[1-9]|1[0-2])/(?P<y>(?:20)?[2-4]\d))"
        r"(?![\w/-]|[.,]\d)"
    ),
    "de": re.compile(
        r"(?<!\w)(?:HU(?:/AU|\s(?:und|u\.|\+)\sAU)?|AU|T\u00dcV|EZ|Erstzulassung|MHD|Bj\.|Baujahr"
        r"|[Hh]altb(?:ar|\.)|[Gg]\u00fcltig|Miete|Gehalt|Abrechnung|Lohn)(?:\s(?:neu|bis|bis\sEnde|ca\.))?:?\s"
        r"(?P<all>(?P<m>0?[1-9]|1[0-2])/(?P<y>(?:19|20)?\d\d))(?![\w/-]|[.,]\d)"
    ),
}


# "the offer expires 3/27 at noon", the American day (#3070)
_LAST_DAY = re.compile(
    # "RSVP by Fri., 6/14" (#3123)
    r"(?:\b(?i:expires?|expired|(?:offer|sale|coupon|deal)\sexp\.?|ends|ending|due|deadline(?:\sis)?|starts|starting|closes)(?:\son)?:?\s"
    r"|\b(?:Mon|Tues?|Wed|Thu(?:rs?)?|Fri|Sat|Sun)(?:day|nesday|urday)?\.?,?\s)"
    r"(?P<all>(?P<m>[1-9]|1[0-2])/(?P<d>1[3-9]|2\d|3[01]))"
    r"(?=\s(?:at|and|in|for|unless|if|after)\s|[;!)]|[.,](?!\d)|\s*\Z)"
)


def _last_months(text: str, language: str) -> Iterator[Candidate]:
    for match in _LAST_DAY.finditer(text) if language == "en" else ():
        month, day = int(match["m"]), int(match["d"])
        if day <= calendar.monthrange(2000, month)[1]:
            said = f"{calendar.month_name[month]} {day}"
            yield Candidate(*match.span("all"), said, f'day "{match["all"]}" read as "{said}"')
    for match in _LAST_MONTH[language].finditer(text):
        year = int(match["y"])
        if len(match["y"]) == 2:
            year += 2000 if year < 60 else 1900
        said = str(year)
        if language == "de" and year < 2000:
            said = f"19 hundert {year % 100}"
        words = f"{_NAMES[language][int(match['m'])]} {said}"
        yield Candidate(*match.span("all"), words, f'"{match["all"]}" read as "{words}"')


def months_of_a_year(text: str, language: str) -> Iterator[Candidate]:
    """The month of "since 04/2020", both of "04/2020\u201306/2021" and a card's last one, by
    name."""
    if "/" in text:
        yield from _last_months(text, language)
    for match in _MONTHS.finditer(text):
        before = text[max(0, match.start() - 12) : match.start()]
        if not (match["joint"] or _SINCE.search(before)):
            continue
        for side in ("first", "second"):
            if match[side]:
                said = f"{_NAMES[language][int(match[side][:2])]} "
                start, end = match.span(side)
                if language == "de" and side == "first" and _IN.search(before):
                    start, said = start - 3, f"im {said}"  # "in 04/2020" is "im April 2020"
                yield Candidate(start, end, said, f'"{text[start:end]}" read as "{said.strip()}"')
        if match["joint"]:
            said = " bis " if language == "de" else " to "
            yield Candidate(
                *match.span("joint"), said, f'range "{match[0]}" read with "{said.strip()}"'
            )
