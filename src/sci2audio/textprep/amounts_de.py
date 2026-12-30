"""German amounts in short forms that the voice spells (#2721): "32k Token", "30 T€", "3 x
täglich", "nach 3 d", "ab 9h", "1950er-60er" and the Roman numeral of a world war.

A letter after a number may name a part or a variable, so each is read only beside a word that
makes it certain."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator

from sci2audio.textprep.notation import ROMAN, Candidate, roman_value

_EUROS = {
    "T€": "Tausend Euro",
    "k€": "Tausend Euro",
    "TEUR": "Tausend Euro",
    "M€": "Millionen Euro",
}
_NUMBER = r"(?<![\w.,])\d+(?:[.,]\d+)?"
_SIZE = r"(?= (?:Parametern?|Tokens?|Wörtern?)(?!\w))"
_HOUR = r"(?:1?\d|2[0-4])"
_RHYTHM = (
    r"(?:täglich|tgl\.|(?:tägl|wöchentl|monatl|jährl|stündl)\.|"
    r"wöchentlich|monatlich|jährlich|stündlich|pro|am Tag|im (?:Jahr|Monat)"
    r"|in der Woche|je)"
)
# "So 10\u201312 h schlief er" is no Sunday (#2882)
_SUNDAY = r"\.?:? [\d:.]+ ?[\u2013-] ?[\d:.]+ ?(?:h|Uhr)(?:[.,;)]|\s*\Z|\s?[\[(])"
_SHORT = [
    (re.compile(rf"{_NUMBER}(?P<short> ?k)(?= (?!Quadrat(?!\w))[A-ZÄÖÜ][a-zäöüß])"), " Tausend"),
    (re.compile(rf"{_NUMBER}(?P<short> ?B){_SIZE}"), " Milliarden"),
    (re.compile(rf"{_NUMBER}(?P<short> ?M){_SIZE}"), " Millionen"),
    (re.compile(rf"\d(?P<short> x)(?= {_RHYTHM}(?!\w))"), " mal"),
    (re.compile(rf"(?<![\w.,/^])\d\d?(?P<short>-)(?=\d\d? ?x {_RHYTHM}(?!\w))"), " bis "),
    (re.compile(rf"(?<![\w.,/^])\d\d?[\u2013-]\d\d?(?P<short>x)(?= {_RHYTHM}(?!\w))"), " mal"),
    # "2k" alone is algebra, and "um 3 h" may be a length ("um 3 h verlängert")
    (re.compile(rf"(?<!\w)(?:[Aa]b|[Gg]egen) {_HOUR}(?P<short> ?h)(?![\w/]|\.\w)"), " Uhr"),
    (re.compile(rf"(?<!\w)[Vv]on {_HOUR}(?P<short> ?h)(?= bis {_HOUR} ?h(?![\w/]))"), " Uhr"),
    # "Das Konzert beginnt um 20 h." (#2941)
    (
        re.compile(
            r"\b(?:beginnt|begann|beginnen|startet|\u00f6ffnet|schlie\u00dft|endet|Beginn|Einlass"
            rf"|Treffpunkt|Abfahrt|Ankunft):?\s(?:um\s)?{_HOUR}(?P<short> ?h)"
            r"(?=[,;)]|\.?\s*\Z|\.\s[A-Z\u00c4\u00d6\u00dc]|\s(?:und|im|in)\s)"
        ),
        " Uhr",
    ),
    (re.compile(rf"(?<=\dh bis ){_HOUR}(?P<short> ?h)(?![\w/])"), " Uhr"),
    (re.compile(r"(?<![\w.])(?:1\d|20)\d0er(?P<short> ?[-\u2013] ?)(?=\d0er(?!\w))"), " bis "),
    # "um 15 h MEZ/14 h GMT" (#3123)
    (
        re.compile(
            rf"(?<![\w.,:\u2013-]){_HOUR}(?P<short> ?h)"
            r"(?=\s(?:ME[SZ]?Z|GMT|UTC|CES?T|WEZ|OEZ)(?!\w))"
        ),
        " Uhr",
    ),
    # "in den 1920er/30er Jahren" (#3091)
    (
        re.compile(
            r"(?<![\w.,])(?:1\d|20)?\d0er(?P<short> ?/ ?)"
            r"(?=(?:1\d|20)?\d0er(?!\w))"
        ),
        " und ",
    ),
]
# opening hours: "Mo\u2013Fr 9\u201318 h", "ge\u00f6ffnet 9\u201318 h" (#2882)
_OPEN = re.compile(
    rf"(?<!\w)(?:Mo|Di|Mi|Do|Fr|Sa|So(?={_SUNDAY})|(?:Mon|Diens|Donners|Frei|Sams|Sonn)tags?"
    rf"|Mittwochs?|[Gg]e\u00f6ffnet|\u00d6ffnungszeiten|Sprechstunden?|[Oo]ffen)[.:]?,?"
    rf" (?:von )?{_HOUR}(?:[:.][0-5]\d)?(?: ?[\u2013-] ?| bis )"
    rf"(?P<last>(?P<hour>{_HOUR})(?:[:.](?P<minutes>[0-5]\d))?(?P<short> ?h))(?![\w/]|\.\w)"
)
# "Di., 3.3., 14\u201316 h", "am 5.10. um 18 h": the time of a day (#3096)
_ON_A_DAY = re.compile(
    r"(?<![\w.,])(?:0?[1-9]|[12]\d|3[01])\.\s?(?:0?[1-9]|1[0-2])\.(?:\s?(?:19|20)?\d\d)?,?"
    rf" (?:um |von |ab )?(?:{_HOUR}(?:[:.][0-5]\d)?(?: ?[\u2013-] ?| bis ))?"
    rf"(?P<last>(?P<hour>{_HOUR})(?:[:.](?P<minutes>[0-5]\d))?(?P<short> ?h))(?![\w/]|\.\w)"
)
_EURO = re.compile(r"(?<=\d)(?P<short> ?(?:T€|k€|M€|TEUR))(?!\w)")
_DAYS = re.compile(
    r"(?<!\w)(?:(?P<dative>nach|seit|vor|in|binnen|innerhalb von|von|bei|mit)|alle|für|f\.|über"
    r"|etwa|ca\.|dauerte?(?: es)?|beträgt|betrug|brauchte?|dafür|nur|rund|zirka)"
    r" (?P<n>\d+(?:,\d+)?(?: ?(?:bis|und|[-\u2013]) ?\d+(?:,\d+)?)?)(?P<short> d)(?!\w|\. ?\w)",
    re.IGNORECASE,
)
# a Roman ordinal before one of the few nouns that are numbered so in running text
_NUMBERED = re.compile(
    rf"(?<![\w.])(?P<number>{ROMAN})\.(?= (?:Weltkriege?s?|Vatikanische[nsr]? Konzils?"
    r"|Republik|Punische[nrs]? Krieg)(?!\w))"
)
# ... and after an article before one of these, as "Karl V. Reich" may be a ruler's (#2939)
_NUMBERED_AFTER = re.compile(
    r"(?:(?<=\b[Dd](?:er|as|es|em|ie|en) )|(?<=\b[IiAa]m )|(?<=\b[VvZz][ou]m ))"
    rf"(?P<number>{ROMAN})\."
    r"(?= (?:Armeekorps|Korps|Reichs?|Jahrhunderts?|Jhs?\.|Parteitage?s?|Kongress(?:es)?"
    r"|Internationalen?|Dynastie|Olympischen?|Bataillons?|Btl\.|Regiments?|Rgt\.|Kompanie"
    r"|Division|Brigade|Akte?s?|Aufzuge?s?|Szene|Satz(?:es)?|Hauptsatz(?:es)?|Quartals?|Semesters?"
    r"|(?:Zivil|Straf|Fach)?[Ss]enate?s?|(?:Ober|Unter)?[Gg]eschoss(?:es)?|Stocke?s?|Stockwerke?s?"
    r"|Rang(?:es)?|Vatikanums?|Buche?s?|Teile?s?|Abschnitte?s?|Kapitels?|Bande?s?|Klasse|Instanz"
    r"|Abteilung|Armee|Flottille)(?!\w))"
    # "Verbrennungen II. Grades"
    rf"|(?<=[a-z\u00e4\u00f6\u00fc\u00df,] )(?P<degree>{ROMAN})\.(?= (?:Grades|Ordnung|Wahl)(?!\w))"
)


# "II.-III. Grades", "der I. und II. Akt": each takes the ending it has alone
_PAIR = re.compile(
    rf"(?<![\w.])(?P<first>{ROMAN})\.(?P<joint> ?[-\u2013/] ?| (?:und|oder|bis) )"
    rf"(?P<last>{ROMAN})\."
    r"(?= (?:Grades|Ordnung|Wahl|Weltkriege?s?|Akte?s?|Aufzuge?s?|Szene|Satz(?:es)?|Quartals?"
    r"|(?:Zivil|Straf)?[Ss]enate?s?|Stocke?s?|Stockwerke?s?|Teile?s?|Bande?s?|Klasse|Instanz"
    r"|Abteilung|Armee|Republik|Jahrhunderts?|Jhs?\.|Internationalen?|Hauptsatz(?:es)?)(?!\w))"
)


# "vor 5 Ma", "seit etwa 12,5 ka", "vor 5\u201310 Ma": ages in the dative; the units step reads
# the others (#2923)
_AGES = re.compile(
    r"(?<!\w)(?:vor|seit|nach|von|mit|bei|ab|aus|unter|in|zwischen)"
    r"(?: (?:etwa|rund|ca\.|zirka|circa|ungefähr|fast|knapp|gut|über|mehr als|weniger als))?"
    r" (?:\d+(?:,\d+)?(?: ?[-\u2013] ?| bis | und | oder ))?(?P<n>\d+(?:,\d+)?)"
    r"(?P<short> ?(?P<unit>ka|kyr|Ma|Myr|Ga|Gyr))(?!\w|[./\u2212-]?\w|\.?-?%)",
    re.IGNORECASE,
)
_AGE_WORDS = {"k": "tausend", "M": "Millionen", "G": "Milliarden"}
# "vor 5 Mio. J.", "ca. 3 Mrd. J. alt"
_MANY_YEARS = re.compile(
    r"(?P<before>(?<!\w)(?:[Vv]or|[Ss]eit|[Nn]ach|[Vv]on|[Mm]it|[Aa]b|[Ii]n)"
    r" (?:(?:etwa|rund|ca\.|zirka) )?)?"
    r"(?<![\w,.])\d+(?:,\d+)?(?: ?[-\u2013] ?\d+(?:,\d+)?)?"
    r" (?:Mio\.|Mrd\.|Tsd\.|Millionen|Milliarden|Tausend)"
    r"(?P<short> J(?:\.(?=\s*[,;:)\]]|\s+[(\u2013a-zäöüß])|(?=\.)))"
)


def amounts_de(text: str, ordinals: Callable[[str], list[Candidate]]) -> Iterator[Candidate]:
    """The readings of this module in `text`; `ordinals` finds the ordinals of a text that
    writes them in digits, whose endings a Roman one takes."""
    for pattern, words in _SHORT:
        for match in pattern.finditer(text):
            yield _short(match, words)
    for match in (*_OPEN.finditer(text), *_ON_A_DAY.finditer(text)):
        if match["minutes"] is None:
            yield _short(match, " Uhr")
        else:  # as a second run reads "17:30 Uhr" (#3091)
            minutes = int(match["minutes"])
            words = f"{int(match['hour'])} Uhr{f' {minutes}' if minutes else ''}"
            yield Candidate(*match.span("last"), words, f'"{match["last"]}" read as "{words}"')
    for match in _EURO.finditer(text):
        yield _short(match, f" {_EUROS[match['short'].strip()]}")
    for match in _DAYS.finditer(text):
        days = "Tag" if match["n"] == "1" else "Tagen" if match["dative"] else "Tage"
        yield _short(match, f" {days}")
        # the number step leaves "3,5" alone before a letter that is no unit (#2958)
        for number in re.finditer(r"(\d+),(\d+)", match["n"]):
            at, said = match.start("n"), f"{number[1]} Komma {' '.join(number[2])}"
            reason = f'"{number[0]}" read as "{said}"'
            yield Candidate(at + number.start(), at + number.end(), said, reason)
    for match in _AGES.finditer(text):
        if match["unit"] not in ("ka", "kyr", "Ma", "Myr", "Ga", "Gyr"):
            continue  # "in 5 MA": megaamperes
        many = _AGE_WORDS[match["unit"][0]]
        if match["n"] == "1" and many != "tausend":
            many = many.removesuffix("en") if many == "Millionen" else "Milliarde"
        yield _short(match, f" {many} Jahren")
    for match in _MANY_YEARS.finditer(text):
        yield _short(match, " Jahren" if match["before"] else " Jahre")
    paired: set[int] = set()
    for match in _PAIR.finditer(text):
        values = [roman_value(match[group]) for group in ("first", "last")]
        said = [_ordinal_said(text, match.span(), value, ordinals) for value in values]
        if 0 < values[0] < values[1] and all(said):
            paired.add(match.start("last"))
            joint = match["joint"] if match["joint"].strip().isalpha() else " bis "
            if "/" in match["joint"]:  # "im I./II. Jh." (#3091)
                joint = " und "
            words = f"{said[0]}{joint}{said[1]}"
            yield Candidate(*match.span(), words, f'"{match[0]}" read as "{words}"')
    for match in (*_NUMBERED.finditer(text), *_NUMBERED_AFTER.finditer(text)):
        if match.start() in paired:
            continue
        value = roman_value(match["number"] or match["degree"])
        word = _ordinal_said(text, match.span(), value, ordinals)
        if word:
            yield Candidate(*match.span(), word, f'"{match[0]}" read as "{word}"')


def _ordinal_said(
    text: str,
    span: tuple[int, int],
    value: int,
    ordinals: Callable[[str], list[Candidate]],
) -> str | None:
    """The word of the ordinal `value` in the place of `span`, with the ending it has there."""
    start, end = span
    at = max(0, start - 40)
    window = f"{text[at:start]}{value}.{text[end : end + 40]}"
    return next((read.replacement for read in ordinals(window) if read.start == start - at), None)


def _short(match: re.Match[str], words: str) -> Candidate:
    printed = match["short"].strip()
    return Candidate(*match.span("short"), words, f'"{printed}" read as "{words.strip()}"')
