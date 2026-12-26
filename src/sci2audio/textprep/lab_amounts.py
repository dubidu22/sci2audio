"""Amounts of the laboratory whose short forms the unit list cannot tell: the speed of a centrifuge
(#2743), kinds of percent and an age in years (#2744).

"10,000 g" is a weight, unless a centrifuge ran at it: "spun at 10,000 g for 5 min" is "10,000
times g". A lone "y" is mostly a variable, so it is "years" only where an age or a time is told."""

from __future__ import annotations

import re
from collections.abc import Iterator

from sci2audio.textprep.notation import Candidate

_CENTRIFUGE = re.compile(
    r"(?i:centrifug|zentrifug|supernatant|überstand|\bpellet|\bspun\b|\bspin\b)|\bRCF\b"
)
_TIMES_G = re.compile(
    r"(?<![\w.,/])(?P<at>(?:at|bei|mit|with|@)[ \u00a0])?(?P<n>\d[\d.,]*)(?P<g>[ \u00a0]?g)"
    r"(?![\w/^\u00b7\u207a\u207b\u00b2\u00b3\u00b9-])(?![ \u00a0](?:of|\d))"
)
_SENTENCE_END = re.compile(r"[.!?][ \u00a0\n]+(?=[^\W\d_a-z])")
_SPEED = {
    "en": (re.compile(r"(?<=\d)(?P<speed>[ \u00a0]?rpm)(?!\w)"), "revolutions per minute"),
    "de": (
        re.compile(r"(?<=\d)(?P<speed>[ \u00a0]?(?:rpm|U/[Mm]in))(?!\w)"),
        "Umdrehungen pro Minute",
    ),
}
_KINDS = {
    "en": {"wt": "weight", "vol": "volume", "mol": "mole", "at": "atomic"},
    "de": {
        "wt": "Gewichts", "gew": "Gewichts", "vol": "Volumen", "mol": "Mol", "at": "Atom",
        "ma": "Massen", "m": "Massen",
    },
}  # fmt: skip
_PERCENT = {
    "en": re.compile(r"(?<=\d)(?P<all>[ \u00a0]?(?P<kind>wt|vol|mol|at)\.?[ \u00a0-]?%)(?!\w)"),
    "de": re.compile(
        r"(?<=\d)(?P<all>[ \u00a0]?(?P<kind>wt|[Gg]ew|[Vv]ol|[Mm]ol|[Aa]t|Ma|M)"
        r"(?:\.?-[ \u00a0]?|\.[ \u00a0]?|(?<!M)(?<!Ma))%)(?!\w)"
    ),
}
_PARTS = {
    "en": {"v": "volume", "vol": "volume", "w": "weight", "wt": "weight", "m": "mass"},
    "de": {"v": "Volumen", "vol": "Volumen", "w": "Gewicht", "wt": "Gewicht", "m": "Masse"},
}
# "(v/v)" in brackets, or after a percent or a ratio: "10% w/w", "1:1 v/v"
_SHARE = re.compile(
    r"(?:(?<=\()|(?<=%[ \u00a0])|(?<=:\d[ \u00a0]))(?P<all>(?P<a>v|vol|w|wt|m)/(?P<b>v|vol|w|wt|m))"
    r"(?![\w/])"
)
# no bare "than" and no sign: "3x < 2y" is "3 times less than 2y" on a second run
_AGE_WORD = (
    r"(?:aged?(?: of| range| between)?|for|after|within|over|under|every|last|past|least"
    r"|(?:older|younger|longer|more) than|about|by|median|mean|of)"
)
_YEARS = re.compile(
    rf"(?:(?<!\w)(?P<before>{_AGE_WORD})[ \u00a0]?)?(?<![\w.,])(?:\d+(?:\.\d+)?(?P<to> ?[\u2013-] ?"
    r"| to | and | or ))?(?P<n>\d+(?:\.\d+)?)(?P<y>[ \u00a0]?y)(?![\w/^\u00b2\u00b3\u207a\u207b-])"
    r"(?P<after> (?:old|follow|of (?:age|follow|treatment)|later|ago|earlier|duration|survival)"
    r"|(?=\Z|[.,;:)](?!\w)"
    r"| (?:and|or|in|with|were|was|had|after|before|at|from|on|to|the|who)(?!\w)))?"
)


def lab_amounts(text: str, language: str) -> Iterator[Candidate]:
    """The amounts of this module in `text`; `language` is "en" or "de"."""
    for match in _TIMES_G.finditer(text):
        n = int(re.sub(r"\D", "", re.sub(r"[.,]\d{1,2}\Z", "", match["n"])) or 0)
        if (n >= 1000 or (n >= 50 and match["at"])) and _in_a_centrifuge(text, match):
            yield _read(match, "g", "times g" if language == "en" else "mal g")
    pattern, words = _SPEED[language]
    for match in pattern.finditer(text):
        yield _read(match, "speed", words)
    for match in _PERCENT[language].finditer(text):
        kind = _KINDS[language][match["kind"].lower()]
        yield _read(match, "all", f"{kind} percent" if language == "en" else f"{kind}prozent")
    names, per = _PARTS[language], "per" if language == "en" else "pro"
    for match in _SHARE.finditer(text):
        said = f"{names[match['a']]} {per} {names[match['b']]}"
        yield Candidate(*match.span("all"), said, f'"{match["all"]}" read as "{said}"')
    if language != "en":
        return
    for match in _YEARS.finditer(text):
        # "for 5 y", "5 y old", "18 to 65 y"; not "5 y + 3", nor "for 5 y values"
        if match["after"] or (match["after"] is not None and (match["before"] or match["to"])):
            yield _read(match, "y", "year" if match["n"] == "1" else "years")


def _in_a_centrifuge(text: str, match: re.Match[str]) -> bool:
    """True if the sentence around `match` tells of a centrifuge, its tube or what it parts."""
    ends = [end.end() for end in _SENTENCE_END.finditer(text)]
    start = max((end for end in ends if end <= match.start()), default=0)
    stop = min((end for end in ends if end > match.end()), default=len(text))
    return _CENTRIFUGE.search(text, start, stop) is not None


def _read(match: re.Match[str], group: str, said: str) -> Candidate:
    return Candidate(*match.span(group), f" {said}", f'"{match[group].strip()}" read as "{said}"')
