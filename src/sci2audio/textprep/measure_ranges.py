"""The dash between two measures of one kind: "5 kg-10 kg", "2.5%-3.5%", "$5-$10" (#3045).

The range rules of both languages want a number on both sides of the dash ("5-10 kg"). Here the
first number has its own sign or unit, and the second one of the same kind."""

import re
from collections.abc import Iterator

from sci2audio.textprep.notation import Candidate

_WORD = {"en": "to", "de": "bis"}
_NUMBER = r"\d+(?:[.,]\d+)*"
_DASH = r"(?P<dash>[ \u00a0]?[\u2013\u2012][ \u00a0]?|\u2014|[ \u00a0]?-[ \u00a0]?)"
_CURRENCY = r"(?:US\$|C\$|A\$|[$\u20ac\u00a3\u00a5])"
_GREAT = r"(?:[ \u00a0]?(?:million|billion|trillion|Mio\.|Mrd\.|bn|m|k|K|M|B))?"
_MONEY = re.compile(
    rf"(?<![\w.,])(?P<sign>{_CURRENCY})[ \u00a0]?(?P<a>{_NUMBER}){_GREAT}{_DASH}"
    rf"(?P=sign)[ \u00a0]?(?P<b>{_NUMBER})"
)
# units of one kind, which may differ on the two sides: "30 s-5 min", "1 day-5 days"
_KINDS = (
    r"ms|s|secs?\.?|seconds?|min\.?|mins\.?|minutes?|h|hrs?\.?|hours?|d|days?|wks?\.?|weeks?|months?"
    r"|yrs?\.?|years?|Sek\.?|Sekunden?|Min\.?|Minuten?|Std\.?|Stunden?|Tagen?|Tag|Tage|Wochen?"
    r"|Monate?n?|Jahre?n?|J\.",
    r"nm|\u00b5m|\u03bcm|mm|cm|dm|m|km|ft\.?|in\.|yds?\.?|mi\.?|inch(?:es)?|feet|foot|miles?"
    r"|met(?:er|re)s?|Metern?",
    r"pg|ng|\u00b5g|\u03bcg|mcg|mg|g|kg|t|lbs?\.?|oz\.?",
    r"nl|\u00b5l|\u03bcl|\u00b5L|\u03bcL|ml|mL|cl|dl|dL|l|L",
    r"am|pm|AM|PM|a\.m\.|p\.m\.",
    r"st|nd|rd|th",
)
# a unit of one letter may be a variable ("2n-3n") or a nucleus ("1H-1H")
_ONE_LETTER = "[KkMBWVANJTGsmhdgltLC]"
_SAME = (
    r"['\u2032\"\u2033%\u2030$\u20ac\u00a3\u00a5]|\u00b0(?:[ \u00a0]?[CF](?!\w))?"
    r"|(?!(?:x|times|mal|and|or|to|und|oder|bis|vs|et|of)(?!\w))"
    r"[^\W\d_]{2,14}[\u00b2\u00b3]?(?:[/\u00b7\u22c5][^\W\d_]{1,8}[\u207b\u00b2\u00b3\u00b9]*){0,2}\.?"
)
_FASTER = (
    r"(?=[ \u00a0](?:faster|slower|higher|lower|larger|smaller|more|less|greater|better"
    r"|longer|shorter|speed-?ups?|increases?|gains?|improvements?|as|the)(?!\w))"
)
_END = r"(?![\w\u207b\u00b2\u00b3\u00b9^]|/(?![^\W\d_]))"
_START = r"(?<![\w.,/:^])"


def _between(first: str, second: str, after: str = _END) -> re.Pattern[str]:
    number = r"(?:(?:\d+[ \u00a0])?[1-9]/[1-9]\d?|\d+(?:[.,:]\d+)*)"
    return re.compile(
        rf"{_START}(?P<a>{number})(?P<gap>[ \u00a0\u202f]?){first}{_DASH}"
        rf"[\u2212-]?(?P<b>{number})[ \u00a0\u202f]?{second}{after}"
    )


# "2x\u20133x" is "2 to 3 times", but "3x-5x = 4" is algebra (#3052)
_TIMES_OVER = re.compile(
    rf"{_START}(?<!-)(?P<a>\d{{1,3}}(?:[.,]\d)?)[x\u00d7][\u2013\u2012-]"
    r"(?P<b>\d{1,3}(?:[.,]\d)?)[x\u00d7](?![\w^]|\s?[=+*/\u2212<>-]"
    r"|\s(?:equals|plus|minus|times|less\sthan|greater\sthan|gleich|mal|kleiner|gr\u00f6\u00dfer)(?!\w))"
)
_EQUATION = re.compile(r"(?:[=+*\u2212<>]|\b(?:equals|plus|minus|times|than|gleich|mal|als))\s?\Z")
_RANGES = (
    _between(f"(?P<unit>{_SAME})", "(?P=unit)"),
    _between(f"(?P<unit>{_ONE_LETTER})", "(?P=unit)"),
    _between("(?P<unit>x)", "x", _FASTER),
    *(_between(f"(?P<unit>{kind})", f"(?:{kind})") for kind in _KINDS),
)


def _times_over(text: str, language: str) -> Iterator[Candidate]:
    for match in _TIMES_OVER.finditer(text):
        first, second = match["a"], match["b"]
        before = text[max(0, match.start() - 8) : match.start()]
        if _value(first) < _value(second) and not _EQUATION.search(before):
            if language == "de":
                first, second = (n.replace(",", " Komma ") for n in (first, second))
            words = f"{first} {_WORD[language]} {second} {'mal' if language == 'de' else 'times'}"
            yield Candidate(*match.span(), words, f'range "{match[0]}" read as "{words}"')


def measure_ranges(text: str, language: str) -> Iterator[Candidate]:
    """Each dash between two measures of one kind, read "to" or "bis"."""
    times = list(_times_over(text, language))
    yield from times
    seen = {at for one in times for at in range(one.start, one.end)}
    for pattern in (_MONEY, *_RANGES):
        at = 0
        while (match := pattern.search(text, at)) is not None:
            at = match.start("b")  # "5 kg\u201310 kg\u201315 kg"
            start, end = match.span("dash")
            if start in seen or not _is_range(match):
                continue
            seen.add(start)
            word = _WORD[language]
            space = "" if match.groupdict().get("unit") == "x" else " "
            reason = f'range "{match[0]}" read with "{word}"'
            yield Candidate(start, end, f"{space}{word} ", reason)


def _is_range(match: re.Match[str]) -> bool:
    first, second = (_value(match[name]) for name in "ab")
    if first == second:
        return False
    if match.groupdict().get("unit") in ("'", "\u2032") and {first, second} == {3.0, 5.0}:
        return False  # the two ends of a strand
    # a spaced dash or a hyphen may part two thoughts, or be a minus sign: only an upward range
    unspaced = match["dash"] in ("\u2013", "\u2012", "\u2014")
    return unspaced or first < second or ":" in match["a"] or _of_the_clock(match)


def _of_the_clock(match: re.Match[str]) -> bool:
    return (match.groupdict().get("unit") or "").lower().replace(".", "") in ("am", "pm")


def _value(number: str) -> float:
    if "/" in number:
        *whole, fraction = number.split()
        above, below = fraction.split("/")
        return sum(map(float, whole)) + int(above) / int(below)
    whole, *rest = re.split(r"[.,:](?=\d{1,2}\Z)", number)
    return float(re.sub(r"\D", "", whole) + (f".{rest[0]}" if rest else ""))
