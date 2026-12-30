"""Bible verses: "John 3:16" is "John 3, 16", no ratio, and "Joh 3,16" "Johannes 3, 16", no
decimal (#2668); so are the Qur'an's ("Q 2:255"), the Mishnah's ("m. Ber. 1:1") and a German
verse with a colon (#3023). Only after the name of a book. A short form that is also a common
word or a name is not listed: English "Col" (a column) and "Num", German "Am", "Mal", "Ri" and
"Dan"; English "Ex", "Rev" and "Dan" and German "Gen" and "Ex" count with their full stop only
(#2880, #2972), the German two without it where the text refers to a place ("siehe Gen 1,1"),
and "Phys. Rev. 21:1" is a journal."""

from __future__ import annotations

import re
from collections.abc import Iterator
from functools import cache
from typing import NamedTuple

from sci2audio.textprep.classics import places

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
        **{
            "Sach": "Sacharja",
            "Mt": "Matthäus",
            "Matth": "Matthäus",
            "Mk": "Markus",
            "Lk": "Lukas",
        },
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
    "en": (
        "Mark",
        "Luke",
        "John",
        "Acts",
        "Job",
        "Daniel",
        "Colossians",
        "Titus",
        "Revelation",
        "Qur['\u2019]an",
        "Quran",
        "Koran",
        "Surah?",
    ),
    "de": ("Genesis", "Exodus", "Hiob", "Ijob", "Daniel", "Titus", "Psalmen", "Koran", "Sure"),
}
# short only with a full stop: "Gen. 1,1", but "das Gen 1,1 kb lang" (#2880)
_DOTTED = {
    "en": {"Ex": "Exodus", "Rev": "Revelation", "Dan": "Daniel"},  # #2972
    "de": {
        "Gen": "Genesis",
        "Ex": "Exodus",
        "Num": "Numeri",
        "Hld": "Hoheslied",
        "Weish": "Weisheit",
    },
}
# the Qur'an has 114 chapters; its "Q" and the Mishnah's "m. Ber." stay as printed
_BY_LETTER = (
    r"|Q\.?(?=\s(?:[1-9]\d?|10\d|11[0-4]):)(?!\s\d+:\d+\s(?:dilution|mixture|ratio|solution)s?(?!\w))"
    r"|(?<!\d\s)[mty]\.\s(?:Ber|Peah|Shabb?|[\u2018\u2019']?Eruv|Pes(?:ah)?|Yoma|Suk(?:kah)?|Be[tz]ah|RH|Ta\u2018?an"
    r"|Meg|Hag|Yeb(?:am)?|Yev|Ket(?:ub)?|Ned|Naz|Sot(?:ah)?|Git(?:t)?|Qidd?|Kidd?|Sanh|Mak(?:k)?|Shev|Shebu|Ed"
    r"|[\u2018\u2019']?[AE]duy|[\u2018\u2019']?A[bv]ot|Hor|Zeb|Men(?:ah)?|Hul(?:l)?|Bekh?|Arak|Tem|Ker|Me[\u2018\u2019']il|Tam(?:id)?"
    r"|Mid(?:dot)?|Kel(?:im)?|Ohal|Neg|Par(?:ah)?|Toh|Miqw?|Nid(?:dah)?|Yad|Uq)\.?(?=\s\d)"
)
_MARK = {"en": ":", "de": "[,:]"}
# a German capital, a unit or "%" after a comma makes it a decimal: "Johannes 3,5 Punkte"
_NOT_AFTER = {
    "en": r"(?![\d:]|\.\d)",
    "de": r"(?![\d%:]|[.,]\d)(?:(?<=:\d)|(?<=:\d\d)|(?<=:\d\d\d)|(?!\s?[%°]|\s[A-ZÄÖÜ]))",
}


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
    only_with_stop = rf"|(?<![a-z]\.\s)(?P<dotted>{'|'.join(dotted)})\."
    if language == "de":  # "das Gen 1,1 kb lang" is no Genesis
        only_with_stop += (
            r"|(?:(?<=[Ss]iehe\s)|(?<=[Vv]gl\.\s)|(?<=[Vv]ergleiche\s)|(?<=und\s)|(?<=[;(]\s)|(?<=\())"
            r"(?P<referred>Gen|Ex)(?=\s\d+,\d+(?:[\u2013-]\d+)?(?:[;).]|\s(?:und|bis)\s|\s*\Z))"
            # a range over chapters is no length: "In Gen 1,1\u20132,4a" (#2984)
            r"|(?P<ranged>Gen|Ex)(?=\s\d+,\d+\s?[\u2013-]\s?\d+,\d+[a-z]?(?!\s?(?:[kMG]?bp?|cM|%)(?!\w)|\w))"
        )
    moses = r"|[1-5]\.\sMose" if language == "de" else ""
    whole = sorted({*_WHOLE[language], *short.values()}, key=len, reverse=True)
    pair = rf"[1-9]\d{{0,2}}{_MARK[language]}[1-9]\d{{0,2}}"
    return re.compile(
        rf"(?<![\w.,-])(?:(?P<short>{'|'.join(sorted(short, key=len, reverse=True))})\.?"
        rf"|(?:{'|'.join(whole)}){only_with_stop}{moses}{_BY_LETTER}"
        rf"|(?:[123]|I{{1,3}})\.?\s(?:(?P<part>{'|'.join(parts)})\.?|(?:{'|'.join(parts.values())})))"
        rf"\s(?P<first>{pair})(?:\s?[\u2013-]\s?(?P<second>{pair}))?{_NOT_AFTER[language]}"
    )


@cache
def _in_a_classic(language: str) -> re.Pattern[str]:
    pair = r"[1-9]\d{0,2}[.,:][1-9]\d{0,3}"
    return re.compile(
        rf"(?<![\w.])(?:{places(language)})\s(?P<first>{pair})"
        rf"(?:\s?[\u2013-]\s?(?P<second>{pair}))?(?![\d%:]|[.,]\d)"
    )


def verses(text: str, language: str) -> Iterator[Verse]:
    if language not in _SHORT:
        return
    for match in _in_a_classic(language).finditer(text):  # "Hom. Il. 1.1" (#3027)
        second = (match.span("second"),) if match["second"] else ()
        yield Verse((-1, -1), "", (match.span("first"), *second))
    names = _SHORT[language] | _PARTS[language] | _DOTTED[language]
    for match in _pattern(language).finditer(text):
        kinds = ("short", "dotted", "referred", "ranged", "part")
        kind = next((kind for kind in kinds if match.groupdict().get(kind)), "part")
        start, end = match.span(kind)
        if start >= 0 and text[end] == ".":
            end += 1
        name = names[match[kind]] if start >= 0 else ""
        second = (match.span("second"),) if match["second"] else ()
        yield Verse((start, end), name, (match.span("first"), *second))


def read_pair(printed: str) -> str:
    """ "3:16", "3,16" or "1.1" as chapter and verse."""
    return re.sub(r"[:,.]", ", ", printed)
