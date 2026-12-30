"""The numbers of rulers and popes, which both voices spell ("Henry V I I I", "Ludwig römisch
vierzehn"): "Henry VIII" reads "Henry the Eighth", "unter Ludwig XIV." "unter Ludwig dem
Vierzehnten".

A number is a ruler's only after a first name that rulers bear, from a list. One letter may be an
initial or a word instead ("Charles V. Smith", "as George I think"), so it needs a title before
the name or a place after it where neither can stand."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator

from sci2audio.textprep.notation import ROMAN, Candidate, roman_value

_NAMES_EN = [
    "Albert",
    "Alexander",
    "Alfonso",
    "Amenhotep",
    "Antiochus",
    "Baldwin",
    "Benedict",
    "Boniface",
    "Casimir",
    "Catherine",
    "Charles",
    "Christian",
    "Clement",
    "Constantine",
    "Darius",
    "Edward",
    "Elizabeth",
    "Eugene",
    "Ferdinand",
    "Francis",
    "Frederick",
    "George",
    "Gregory",
    "Gustav",
    "Henry",
    "Innocent",
    "Ivan",
    "James",
    "John",
    "Joseph",
    "Julius",
    "Leo",
    "Leopold",
    "Louis",
    "Ludwig",
    "Mary",
    "Mehmed",
    "Napoleon",
    "Nicholas",
    "Otto",
    "Paul",
    "Peter",
    "Philip",
    "Pius",
    "Ptolemy",
    "Ramesses",
    "Ramses",
    "Richard",
    "Robert",
    "Rudolf",
    "Selim",
    "Sigismund",
    "Thutmose",
    "Umberto",
    "Urban",
    "Victor",
    "Wilhelm",
    "William",
    "Xerxes",
]
_NAMES_DE = [
    "Albrecht",
    "Alexander",
    "Alfons",
    "Amenophis",
    "Antiochos",
    "Balduin",
    "Benedikt",
    "Bonifatius",
    "Christian",
    "Clemens",
    "Dareios",
    "Eduard",
    "Eugen",
    "Ferdinand",
    "Franz",
    "Friedrich",
    "Georg",
    "Gregor",
    "Gustav",
    "Heinrich",
    "Innozenz",
    "Iwan",
    "Jakob",
    "Johann",
    "Johannes",
    "Joseph",
    "Julius",
    "Kambyses",
    "Karl",
    "Kasimir",
    "Klemens",
    "Konrad",
    "Konstantin",
    "Leo",
    "Leopold",
    "Ludwig",
    "Maximilian",
    "Mehmed",
    "Napoleon",
    "Nikolaus",
    "Otto",
    "Paul",
    "Peter",
    "Philipp",
    "Pius",
    "Ptolemaios",
    "Ramses",
    "Richard",
    "Rudolf",
    "Selim",
    "Sigismund",
    "Thutmosis",
    "Urban",
    "Viktor",
    "Wilhelm",
    "Xerxes",
]
_QUEENS_DE = ("Elisabeth", "Katharina", "Margarethe", "Kleopatra", "Christina")
_TITLE_EN = r"(?:King|Queen|Pope|Emperor|Empress|Tsar|Tsarina|Kaiser|Sultan|Pharaoh|Prince|Duke)"
_TITLE_DE = (
    r"(?:Königs?|Königin|Kaisers?|Kaiserin|Papst(?:es)?|Zar(?:en)?|Zarin|Sultans?|Pharaos?"
    r"|Kurfürst(?:en)?|Herzogs?|Landgraf(?:en)?|Fürst(?:en)?|Prinz(?:en)?)"
)
# not of two numbers joined ("Edward VII/VIII"), which would be read by half
_END = r"(?!\w)(?!\s?[-\u2013\u2014/]\s?\w)"
_RULER_EN = re.compile(
    rf"(?:(?P<title>\b{_TITLE_EN})\s)?(?<![\w.])(?:John )?(?:{'|'.join(_NAMES_EN)})"
    rf"\s(?P<number>{ROMAN}){_END}"
)
_RULER_DE = re.compile(
    rf"(?:(?P<title>\b{_TITLE_DE})\s)?(?<![\w.])"
    rf"(?P<name>(?:(?:Johannes|Franz|Friedrich|Karl) )?(?:{'|'.join(_NAMES_DE)})"
    rf"|(?P<queen>{'|'.join(_QUEENS_DE)}))(?P<genitive>s|['\u2019])?"
    rf"\s(?P<number>{ROMAN})(?P<stop>\.|(?<=[IVX][IVX])(?=\s[a-zäöü]|\s\(?\.?\d|[,;)]|\s?[\u00b1\u00d7=<>\u2264\u2265\u2248\u21d0\u21d2\u21d4])){_END}"
)
# where a single letter is no initial and no word: before a comma, a bracket, a genitive, or a
# word that neither "I" nor a name's initial comes before
_NO_LETTER_EN = re.compile(
    r"[,;)\]]|\s\(\d|['\u2019]s\b|\s(?:of|and|to|in|who|is|has|ruled|reigned)\b"
)
_I_VERB = re.compile(r"\s(?:and|to|in|who|is|has)\b")
_AN_INITIAL = re.compile(r"\.?\s+[A-ZÄÖÜ]")

_ONES_EN = [
    "First",
    "Second",
    "Third",
    "Fourth",
    "Fifth",
    "Sixth",
    "Seventh",
    "Eighth",
    "Ninth",
    "Tenth",
    "Eleventh",
    "Twelfth",
    "Thirteenth",
    "Fourteenth",
    "Fifteenth",
    "Sixteenth",
    "Seventeenth",
    "Eighteenth",
    "Nineteenth",
    "Twentieth",
]

_DATIVE = frozenset(
    {"unter", "von", "mit", "bei", "aus", "nach", "zu", "seit", "vor", "neben", "zwischen", "in"}
    | {"hinter", "gegenüber", "dem", "vom", "zum", "beim", "samt", "außer", "laut"}
)
_ACCUSATIVE = frozenset({"durch", "für", "gegen", "ohne", "um", "über", "an", "auf", "den"})
_GENITIVE = frozenset({"des", "wegen", "während", "trotz", "statt", "seitens"})
_OF_A_QUEEN = frozenset({"der"})  # "der Königin Elisabeth II."
_WORD_BEFORE = re.compile(r"(?P<word>[^\W\d_]+)\s\Z")
_AND_BEFORE = re.compile(r"\A\.?\s?(?:,|und|oder|bis|sowie|,\s?und)\s\Z")


def rulers_en(plain: str) -> Iterator[Candidate]:
    """Each English ruler's number, read as "the Eighth"."""
    for match in _RULER_EN.finditer(plain):
        value, end = roman_value(match["number"]), match.end("number")
        if not 0 < value <= 23:
            continue
        if len(match["number"]) == 1 and not match["title"]:
            sure = _NO_LETTER_EN.match(plain, end) is not None
            if not sure or (match["number"] == "I" and _I_VERB.match(plain, end)):
                continue
        ones = _ONES_EN[value - 1] if value <= 20 else f"Twenty-{_ONES_EN[value - 21]}"
        yield _ruler(match, end, f"the {ones}")


def rulers_de(plain: str, ordinal: Callable[[int, str], str]) -> Iterator[Candidate]:
    """Each German ruler's number with its article, in the case the word before the name asks
    for: "Ludwig XIV." as "Ludwig der Vierzehnte", "unter Ludwig XIV." as "dem Vierzehnten".
    A ruler joined to the one before by "und" or a comma takes that one's case. The full stop
    stays where a sentence may end at it, before a capital or at the end."""
    last_end, last_case = -1, "nominative"
    for match in _RULER_DE.finditer(plain):
        value, end = roman_value(match["number"]), match.end()
        starts = _AN_INITIAL.match(plain, end) is not None
        if not 0 < value <= 30 or (len(match["number"]) == 1 and not match["title"] and starts):
            continue
        joined = last_end >= 0 and _AND_BEFORE.match(plain[last_end : match.start()][:12])
        case = last_case if joined else _case(plain, match)
        if match["genitive"]:
            case = "genitive"
        article, ending = _ARTICLES["queen" if match["queen"] else "king"][case]
        stop = match["stop"] and (starts or not plain[end:].strip())
        words = f"{article} {ordinal(value, ending).capitalize()}"
        yield _ruler(match, end - 1 if stop else end, words)
        last_end, last_case = end, case


_ARTICLES = {
    "king": {
        "nominative": ("der", "e"),
        "genitive": ("des", "en"),
        "dative": ("dem", "en"),
        "accusative": ("den", "en"),
    },
    "queen": {
        "nominative": ("die", "e"),
        "genitive": ("der", "en"),
        "dative": ("der", "en"),
        "accusative": ("die", "e"),
    },
}


def _case(plain: str, match: re.Match[str]) -> str:
    before = _WORD_BEFORE.search(plain, max(0, match.start() - 24), match.start())
    word = before["word"].lower() if before else ""
    if word in _DATIVE:
        return "dative"
    if word in _ACCUSATIVE:
        return "accusative"
    if word in _GENITIVE or (match["queen"] and word in _OF_A_QUEEN):
        return "genitive"
    return "nominative"


def _ruler(match: re.Match[str], end: int, words: str) -> Candidate:
    start = match.start("number")
    printed = match.string[match.start() : end]
    return Candidate(start, end, words, f'the number in "{printed}" read as "{words}"')
