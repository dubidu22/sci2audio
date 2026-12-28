"""Bible verses: "John 3:16" is "John 3, 16", no ratio, and "Joh 3,16" "Johannes 3, 16", no
decimal (#2668). Only after the name of a book. A short form that is also a common word or a
name is not listed: English "Col" (a column), "Ex", "Rev", "Num" and "Dan", German "Am", "Mal",
"Ri" and "Dan"; German "Gen" and "Ex" count with their full stop only (#2880)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from functools import cache
from typing import NamedTuple

_SHORT = {
    "en": {
        **{"Gen": "Genesis", "Exod": "Exodus", "Lev": "Leviticus", "Deut": "Deuteronomy"},
        **{"Josh": "Joshua", "Judg": "Judges", "Neh": "Nehemiah", "Ps": "Psalm"},
        **{"Prov": "Proverbs", "Eccl": "Ecclesiastes", "Isa": "Isaiah", "Jer": "Jeremiah"},
        **{"Lam": "Lamentations", "Ezek": "Ezekiel", "Hos": "Hosea", "Zech": "Zechariah"},
        **{"Matt": "Matthew", "Rom": "Romans", "Gal": "Galatians", "Eph": "Ephesians"},
        **{"Phil": "Philippians", "Heb": "Hebrews", "Jas": "James"},
        **{"Mk": "Mark", "Lk": "Luke", "Jn": "John"},
    },
    "de": {
        **{"Lev": "Levitikus", "Dtn": "Deuteronomium", "Jos": "Josua", "Neh": "Nehemia"},
        **{"Ps": "Psalm", "Spr": "Sprüche", "Koh": "Kohelet", "Jes": "Jesaja"},
        **{"Jer": "Jeremia", "Klgl": "Klagelieder", "Ez": "Ezechiel", "Hos": "Hosea"},
        **{"Sach": "Sacharja", "Mt": "Matthäus", "Mk": "Markus", "Lk": "Lukas"},
        **{"Joh": "Johannes", "Apg": "Apostelgeschichte", "Röm": "Römer", "Gal": "Galater"},
        **{"Eph": "Epheser", "Phil": "Philipper", "Kol": "Kolosser", "Hebr": "Hebräer"},
        **{"Jak": "Jakobus", "Offb": "Offenbarung"},
    },
}
# books in parts: short only after the part's number ("1 Kor 13,4", "2 Tim 1:7")
_PARTS = {
    "en": {
        **{"Sam": "Samuel", "Kgs": "Kings", "Chr": "Chronicles", "Cor": "Corinthians"},
        **{"Thess": "Thessalonians", "Tim": "Timothy", "Pet": "Peter"},
    },
    "de": {
        **{"Sam": "Samuel", "Kön": "Könige", "Chr": "Chronik", "Kor": "Korinther"},
        **{"Thess": "Thessalonicher", "Tim": "Timotheus", "Petr": "Petrus"},
    },
}
_WHOLE = {
    "en": ("Mark", "Luke", "John", "Acts", "Job", "Daniel", "Colossians", "Titus", "Revelation"),
    "de": ("Genesis", "Exodus", "Hiob", "Ijob", "Daniel", "Titus", "Psalmen"),
}
# short only with a full stop: "Gen. 1,1", but "das Gen 1,1 kb lang" (#2880)
_DOTTED = {
    "en": {},
    "de": {
        "Gen": "Genesis",
        "Ex": "Exodus",
        "Num": "Numeri",
        "Hld": "Hoheslied",
        "Weish": "Weisheit",
    },
}
_MARK = {"en": ":", "de": ","}
# a German capital, a unit or "%" after it makes it a decimal: "Johannes 3,5 Punkte"
_NOT_AFTER = {"en": r"(?![\d:]|\.\d)", "de": r"(?![\d%]|[.,]\d|\s?[%°]|\s[A-ZÄÖÜ])"}


class Verse(NamedTuple):
    """A verse as printed: its book's short form (empty span if whole), the full name, and the
    chapter and verse with the mark between them, once or, over chapters, twice."""

    book: tuple[int, int]
    name: str
    pairs: tuple[tuple[int, int], ...]


@cache
def _pattern(language: str) -> re.Pattern[str]:
    short, parts = _SHORT[language], _PARTS[language]
    dotted = _DOTTED[language]
    only_with_stop = rf"|(?P<dotted>{'|'.join(dotted)})\." if dotted else ""
    moses = r"|[1-5]\.\sMose" if language == "de" else ""
    whole = sorted({*_WHOLE[language], *short.values()}, key=len, reverse=True)
    pair = rf"[1-9]\d{{0,2}}{_MARK[language]}[1-9]\d{{0,2}}"
    return re.compile(
        rf"(?<![\w.,-])(?:(?P<short>{'|'.join(sorted(short, key=len, reverse=True))})\.?"
        rf"|(?:{'|'.join(whole)}){only_with_stop}{moses}"
        rf"|(?:[123]|I{{1,3}})\.?\s(?:(?P<part>{'|'.join(parts)})\.?|(?:{'|'.join(parts.values())})))"
        rf"\s(?P<first>{pair})(?:\s?[\u2013-]\s?(?P<second>{pair}))?{_NOT_AFTER[language]}"
    )


def verses(text: str, language: str) -> Iterator[Verse]:
    if language not in _SHORT:
        return
    names = _SHORT[language] | _PARTS[language] | _DOTTED[language]
    for match in _pattern(language).finditer(text):
        dotted = match.groupdict().get("dotted")
        kind = "short" if match["short"] else "dotted" if dotted else "part"
        start, end = match.span(kind)
        if start >= 0 and text[end] == ".":
            end += 1
        name = names[match[kind]] if start >= 0 else ""
        second = (match.span("second"),) if match["second"] else ()
        yield Verse((start, end), name, (match.span("first"), *second))


def read_pair(printed: str) -> str:
    """ "3:16" or "3,16" as chapter and verse."""
    return re.sub(r"[:,]", ", ", printed)
