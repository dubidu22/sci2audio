"""Where a unit is named without a number (#3116): "the density in kg/m\u00b3", "in kPa". The units
step reads it in the words it has after a number. Only a unit no text writes for something else:
"MS/MS", "am/pm", "N/A", "(GB)" and "V/mL" on an axis stay."""

from __future__ import annotations

import re
from collections.abc import Iterator

_MU = "[\u00b5\u03bc]"
_AMOUNT = (
    rf"(?:[mknpf]?g|{_MU}g|[mdc]?[Ll]|{_MU}[Ll]|[mnk\u00b5\u03bc]?mol|k?cal|[kMGm]?J|[kMm]W|W|kWh"
    rf"|[kM]N|N|[kMG]Pa|[mk]V|mA|[MGk]bit|MB|GB|kB|I[UE]|lb|ft|[kcmn]?m|{_MU}m)"
)
_BELOW = (
    rf"(?:s|min|h|[mk]?g|{_MU}g|[mdc]?[Ll]|{_MU}[Ll]|[kcm]?m|ha|ft|K|m?mol|day|week|year|Tag|Woche|Jahr"
    r"|d|kWh)"
)
_RAISED = r"(?:[\u00b2\u00b3]|\^?[23])?"
_MINUS = r"\u207b[\u00b9\u00b2\u00b3]"
# "mL/min/1.73 m\u00b2" goes on with the body's surface
_ENDS = r"(?:(?=/1[.,]73\s?m)|(?![\w/^\u207a\u207b\u00b2\u00b3\u00b7\u22c5\u2212-]|[.,]\d))"
# "kg/m\u00b3", "mg/kg/day"; "mg kg\u207b\u00b9", "W m\u207b\u00b2 K\u207b\u00b9"
_RATE = (
    rf"(?:{_AMOUNT}{_RAISED}(?:/{_BELOW}{_RAISED}){{1,2}}"
    rf"|{_AMOUNT}/\({_BELOW}(?:[ \u00b7\u22c5]{_BELOW}){{1,2}}\)"
    rf"|{_AMOUNT}{_RAISED}(?:[ \u00a0\u00b7\u22c5]{_BELOW}{_MINUS}){{1,3}}){_ENDS}"
)
_ONE_LETTER_EACH = re.compile(r"[A-Za-z]/[A-Za-z]\Z")
_PLAIN_PAIRS = frozenset(
    {"m/s", "m/h", "g/L", "g/l", "J/K", "W/K", "N/m", "L/h", "l/h", "l/s", "L/s"}
)
_SINGLE = (
    rf"(?:[kMGh]Pa|mm ?Hg|[mdc][Ll]|{_MU}[LlgmAM]|mm|cm|km|nm|[mknp]g|[kMG]?Hz|kJ|kcal|kW|kV|mV|mA"
    rf"|kDa|dB|lx|lm|[mn\u00b5\u03bc]mol|[mn]M|[kM]Wh|[kM]eV|mbar|rpm){_ENDS}"
)
_BEFORE_WORDS = r"\b(?:[Ii]n|[Aa]s|[Uu]nits\sof|[Uu]nits?\s(?:is|are)|Einheit(?:en)?:?)\s"
_BEFORE = rf"(?:{_BEFORE_WORDS}|[(\[])"
_NAMED = re.compile(
    rf"(?P<context>{_BEFORE})?(?<![\w/.\u00b7\u22c5^\u00b0*+\u2212-])(?P<rate>{_RATE})"
)
# after "in" the words go on, in brackets the unit stands alone: "(mm)", "(cm, kg)"
_NAMED_ONE = re.compile(
    rf"(?:{_BEFORE_WORDS}(?P<one>{_SINGLE})(?=[\s)\],.;:]|\Z)(?!\sHg)"
    rf"|[(\[](?P<only>{_SINGLE})(?=[)\],;]))"
)
# one letter in brackets, after the quantity it measures: "Mass (g)", "Zeit (s)"
_MEASURED = re.compile(
    r"\b(?:(?:[Tt]ime|[Dd]uration|[Dd]elay|[Ll]atency|Zeit|Dauer)\s[(\[](?P<time>min|h|s|ms|d)"
    r"|(?:[Mm]ass|[Ww]eight|Masse|Gewicht)\s[(\[](?P<mass>g)"
    r"|(?:[Ll]ength|[Hh]eight|[Dd]epth|[Ww]idth|[Dd]istance|L\u00e4nge|H\u00f6he|Tiefe|Breite|Abstand)"
    r"\s[(\[](?P<length>m)"
    r"|(?:[Ff]orce|Kraft)\s[(\[](?P<force>N)|(?:[Pp]ower|Leistung)\s[(\[](?P<power>W)"
    r"|(?:[Vv]oltage|Spannung)\s[(\[](?P<voltage>V)|(?:[Tt]emperature|Temperatur)\s[(\[](?P<heat>K)"
    r"|(?:[Ee]nergy|Energie)\s[(\[](?P<energy>J))(?=[)\]])"
)
_BEFORE_A_THING = re.compile(r"\b(?:[Tt]he|[Aa]n?|[Ee]ach|[Tt]his)\s\Z")
_AND = re.compile(
    rf"(?:,|\s(?:and|or|und|oder))\s(?P<one>{_SINGLE})(?=\s?(?:[)\],.;:]|\Z)|\s[a-z(])"
)
_A_NUMBER = re.compile(r"\d[ \u00a0]?\Z")
_NEAR = 60


def units_alone(text: str) -> Iterator[tuple[int, int]]:
    """The spans of the units named without a number, in text order within each kind."""
    for match in _NAMED.finditer(text):
        start, end = match.span("rate")
        if _A_NUMBER.search(text, max(0, start - 2), start):
            continue
        rate = match["rate"]
        if _ONE_LETTER_EACH.match(rate) and not (match["context"] and rate in _PLAIN_PAIRS):
            continue
        yield start, end
    for match in _NAMED_ONE.finditer(text):
        yield match.span(match.lastgroup or 0)
        end = match.end()
        while (more := _AND.match(text, end)) is not None:
            yield more.span("one")
            end = more.end("one")
    for match in _MEASURED.finditer(text):
        yield match.span(match.lastgroup or 0)


def before_a_thing(text: str, start: int, end: int) -> bool:
    """True for "the mg/kg dose", said "the milligram per kilogram dose"."""
    named = _BEFORE_A_THING.search(text, max(0, start - 6), start) is not None
    return named and text[end : end + 1] == " " and text[end + 1 : end + 2].isalpha()


def said_beside(text: str, start: int, end: int, words: str) -> bool:
    """True if the unit's words stand right before its bracket or in one right after it."""
    stem = words.split()[0].lower().rstrip("se")
    if text[start - 1 : start] in ("(", "["):
        return stem in text[max(0, start - _NEAR) : start].lower()
    after = text[end : end + _NEAR].lower().lstrip(" \u00a0")
    return after[:1] in ("(", "[") and after[1:].startswith(stem)
