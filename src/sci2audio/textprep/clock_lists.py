"""Clock times in a list (#3070): "at 7:05, 7:35 and 8:05" is a timetable, "dilutions of 1:10,
1:20 and 1:50" are ratios. The whole list tells which, since a pair alone looks like both."""

from __future__ import annotations

import re
from collections.abc import Mapping
from functools import lru_cache
from itertools import pairwise
from types import MappingProxyType

_PAIR = re.compile(r"(?P<h>\d{1,2}):(?P<m>\d{2})")
_ONE = r"\d{1,2}:\d{2}(?!\d|[.,]\d)"
_LIST = {
    language: re.compile(
        rf"(?<![\w.:/,-]){_ONE}(?:(?:,\s|\s(?:{words})\s|,\s(?:{words})\s){_ONE})+(?![\w/^:-])"
    )
    for language, words in (("en", "and|or|&"), ("de", "und|oder|u\\.|&"))
}
_TIME_BEFORE = {
    "en": re.compile(
        r"(?i:\b(?:at|from|until|till|before|after|around|times?|daily|departures?|arrivals?"
        r"|depart(?:s|ing)?|leaves?|leaving|arriv(?:es?|ing)|starts?|begins?):?)\s\Z"
    ),
    "de": re.compile(
        r"(?i:\b(?:um|ab|gegen|seit|jeweils|t\u00e4glich|abfahrt(?:en)?|ankunft|beginn|start"
        r"|einlass|anpfiff|abflug|fahren|f\u00e4hrt|f\u00e4hrt ab|uhrzeiten):?)\s\Z"
    ),
}
_TIME_AFTER = re.compile(r"\s?(?:Uhr|h|[ap]\.?m\.?|o'clock|UTC|GMT|CES?T)(?!\w)", re.IGNORECASE)
_LOOK = 24


def _are_times(text: str, match: re.Match[str], language: str) -> bool | None:
    pairs = [(int(pair["h"]), int(pair["m"])) for pair in _PAIR.finditer(match[0])]
    if any(hour > 24 or minute > 59 for hour, minute in pairs):
        return None if any(minute < 10 for _, minute in pairs) else False
    # no ratio is written with a nought before its second number
    if any(minute < 10 for _, minute in pairs) or _TIME_AFTER.match(text, match.end()):
        return True
    rising = all(first < last for first, last in pairwise(pairs))
    if not rising:
        return False
    if _TIME_BEFORE[language].search(text, max(0, match.start() - _LOOK), match.start()):
        return True
    return len(pairs) > 2 and all(hour > 4 and not minute % 5 for hour, minute in pairs)


@lru_cache(maxsize=16)
def clock_lists(text: str, language: str) -> Mapping[int, bool]:
    """Where each pair of a list of pairs starts in `text`, and whether it is a clock time; a
    pair in no list, or in one that tells nothing, is left out."""
    found: dict[int, bool] = {}
    for match in _LIST[language].finditer(text):
        times = _are_times(text, match, language)
        if times is not None:
            for pair in _PAIR.finditer(match[0]):
                found[match.start() + pair.start()] = times
    return MappingProxyType(found)
