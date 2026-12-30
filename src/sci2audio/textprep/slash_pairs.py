"""English pairs of numbers with a slash that are no fraction (#2725): "50/60 Hz", "after 9/11",
"a 50/50 mix", and counts that take "out of" where the fraction rule has a word ("5/10 patients").

"110 220 V" would be read as one grouped number, so a pair before a unit keeps its slash, which
the voice passes over, and only the unit is read."""

from __future__ import annotations

import re
from collections.abc import Iterator

from sci2audio.textprep.notation import Candidate

_UNITS = {
    "Hz": "hertz",
    "kHz": "kilohertz",
    "MHz": "megahertz",
    "GHz": "gigahertz",
    "V": "volts",
    "kV": "kilovolts",
    "W": "watts",
    "kW": "kilowatts",
    "Mbit/s": "megabits per second",
    "Mbps": "megabits per second",
    "Gbit/s": "gigabits per second",
    "Gbps": "gigabits per second",
    "GB": "gigabytes",
    "TB": "terabytes",
}
_UNIT = re.compile(
    rf" ?(?:(?P<unit>{'|'.join(sorted(map(re.escape, _UNITS), key=len, reverse=True))})"
    rf"|(?:{'|'.join(sorted(set(_UNITS.values())))}|volt|kilovolt|watt"
    rf"|kilowatt))(?![\w/^\u00b2\u00b3\u207a\u207b-])"
)
# "a 12/24 volt supply"
_DEVICE = re.compile(
    r" (?:suppl(?:y|ies)|batter(?:y|ies)|systems?|adapters?|mains|outlets?|circuits?|motors?"
    r"|transformers?|lines?|grids?)(?!\w)"
)
_NINE_ELEVEN = re.compile(
    r" (?:attacks?|Commission|terror\w*|hijack\w*|victims?|Memorial|era|Truth|conspirac\w+)(?!\w)"
)
_SINCE = re.compile(r"(?<!\w)(?:after|since|before|on|post|pre)[ -]\Z", re.IGNORECASE)
# a share stands after neither: "On 9/11 people died" (#2882)
_OF_THEM = re.compile(r" of (?:them|the|these|those|us)(?!\w)")
_ON = re.compile(r"(?<!\w)(?:on|since) \Z", re.IGNORECASE)
# "a.k.a. 9/11", "the attacks (9/11)": the day by its name (#3074)
_CALLED = re.compile(
    r"(?:a\.\s?k\.\s?a\.|\baka|\bknown as|\bcalled|\bevents of|\btragedy of"
    r"|\battacks (?:of|on)) \Z",
    re.IGNORECASE,
)
_THE_DAY = re.compile(
    r"(?i:\b(?:sept(?:ember|\.)|attacks?|terror\w*|hijack\w*|anschl\u00e4ge?n?"
    r"|world trade center))[^.!?]{0,60}\(\Z"
)
_NINE_ELEVEN_DE = re.compile(
    r"(?:(?<=\bsog\. )|(?<=\bsogenannten )|(?<=\bsogenannte )|(?<=\bgenannt )|(?<=\b[Ss]eit )"
    r"|(?<=\b[Nn]ach )"
    r"|(?<=\b[Vv]or )|(?<=\bPost-)|(?<=\()|(?<=\b[Dd]em ))9(?P<slash>/)11(?![\w/,-]"
    r"|\.\d)"
)
_COUNTED_DE = re.compile(
    r" (?:[a-z\u00e4\u00f6\u00fc]+en )?(?:Punkte?n?|Patient\w*|F\u00e4lle?n?|Kindern?|Frauen"
    r"|M\u00e4nnern?|Personen|Proband\w*|Tieren?|M\u00e4usen?"
    r"|Ratten|Studien|Proben|Teilnehm\w+|Befragten?|Stimmen|L\u00e4ndern?|Spielen?|Tagen?)(?!\w)"
    r"| \(\d"
)
_BOMBINGS = re.compile(r" (?:bombings?|attacks?)(?!\w)")
_STANDS_ALONE = re.compile(r"\Z|[.,;:!?)]|,? (?:and|the|in|that|was|is|has|had|as|when)(?!\w)")
_EVEN = re.compile(
    r" (?:mix(?:ture)?|split|chance|odds|ratio|blend|partnership|bet|vision|hindsight|acuity)(?!\w)"
)
_COUNTED = re.compile(
    r" (?:patients?|participants?|subjects?|children|women|men|animals?|mice|rats|cases?|trials?"
    r"|studies|samples?|respondents|students|cells|eyes|runs|questions|items|points|days|nights"
    r"|sessions|visits"
    r"|games|matches|races|shots|attempts|teams|schools|countries|plots|sites|tests|experiments"
    r"|papers|articles)(?!\w)"
    r"| on (?:the|a|an|this) (?:[\w-]+ ){0,2}scale(?!\w)"
    r"| score(?!\w)"
    r"| \(\d{1,3}(?:\.\d+)? ?%\)"
)
_SCORED = re.compile(
    r"(?<!\w)(?:scor(?:e|es|ed|ing)(?: of)?|rat(?:ed|ing)(?: of)?)(?: only)? \Z", re.IGNORECASE
)
# "Pain fell from 7/10 to 3/10", "muscle strength was 4/5": a score, not a part of something
# ("in 4/5 of the group"), after a word for one in the same sentence (#3023)
_SCALE = (5, 7, 10)
_SCORE_NAMED = re.compile(
    r"(?<!\w)(?:[Ss]cor(?:e|es|ed|ing)|[Rr]at(?:ed|ings?)|VAS|NRS|Apgar|APGAR|[Pp]ain"
    r"|(?:[Mm]uscle|[Mm]otor)\s(?:strength|power))(?!\w)(?:[^.;!?\n]|\.(?=\d)){0,60}"
    r"(?<!\bby\s)(?<!\bon\s)(?<!\bthe\s)(?<!\banother\s)\Z"
)
_AFTER_A_SCORE = re.compile(
    r"\Z|[.,;:!?)\]]|\s[(\[]|\s(?:at|on|in|to|and|or|vs|versus|after|before|by|during|with|without"
    r"|for|from|when|while|as|but|than|overall|compared|was|were|is|are|had|have|each)(?!\w)"
)


def _is_a_score(text: str, match: re.Match[str]) -> bool:
    before = text[max(0, match.start() - 80) : match.start()]
    return (
        int(match["d"]) in _SCALE
        and _AFTER_A_SCORE.match(text, match.end()) is not None
        and _SCORE_NAMED.search(before) is not None
    )


_DECIMAL_SCORE = re.compile(r"(?<![\w.,/])\d\.\d{1,2}(?P<slash>/)(?:5|7|10)(?!\w|[.,/]\d)")
# "a GPA of 3.8/4.0" (#3074)
_GRADE = re.compile(r"(?<![\w.,/])[0-4]\.\d{1,2}(?P<slash>/)(?P<best>4(?:\.00?)?)(?!\w|[.,/]\d)")
_GRADE_NAMED = re.compile(r"\b(?:GPA|[Gg]rade|[Aa]verage)(?!\w)")
_DECIMAL_SCORE_DE = re.compile(
    r"(?<![\w.,/])(?P<whole>\d),(?P<rest>\d{1,2})/(?=(?:5|7|10)(?!\w|[.,/]\d))"
)


def nine_eleven_de(text: str) -> Iterator[Candidate]:
    """ "seit 9/11", "dem sog. 9/11" as "9 11": the day, no share (#3074)."""
    for match in _NINE_ELEVEN_DE.finditer(text) if "9/11" in text else ():
        bracket = text[match.start() - 1 : match.start()] == "("
        if _COUNTED_DE.match(text, match.end()) or (
            bracket and not _THE_DAY.search(text, max(0, match.start() - 90), match.start())
        ):
            continue
        yield Candidate(*match.span("slash"), " ", '"9/11" read as "9 11"')


def decimal_scores(text: str, language: str) -> list[Candidate]:
    """ "a rating of 4.5/5" as "4.5 out of 5", "4,5/5" as "4 Komma 5 von 5" (#3023)."""
    found = []
    if language == "en":
        for match in _DECIMAL_SCORE.finditer(text):
            before = text[max(0, match.start() - 80) : match.start()]
            if _AFTER_A_SCORE.match(text, match.end()) and _SCORE_NAMED.search(before):
                reason = f'"{match[0]}" read as "{match[0].replace("/", " out of ")}"'
                found.append(Candidate(*match.span("slash"), " out of ", reason))
        for match in _GRADE.finditer(text):
            if _GRADE_NAMED.search(text, max(0, match.start() - 40), match.end() + 20):
                # the voice drops the point of "4.0": "four zero"
                words = " out of 4" + " point 0" * ("." in match["best"])
                start = match.start("slash")
                found.append(Candidate(start, match.end(), words, f'"{match[0]}" read "{words}"'))
        return found
    for match in _DECIMAL_SCORE_DE.finditer(text):
        before = text[max(0, match.start() - 80) : match.start()]
        scale = _SCALE_DE.match(text, match.end())
        if scale and (
            _POINTS_DE.match(text, scale.end())
            or (not _NO_SCORE_AFTER_DE.match(text, scale.end()) and _SCORE_NAMED_DE.search(before))
        ):
            said = f"{match['whole']} Komma {' '.join(match['rest'])} von "
            found.append(Candidate(*match.span(), said, f'"{match[0]}" read as "{said}"'))
    return found


# "90% (9/10)", "90 Prozent (9/10)": the count behind a percentage (#2812)
_SHARE_BEFORE = re.compile(r"\d[ \u00a0]?(?:%|percent|per cent|Prozent) \(\Z")


def _of_a_share(text: str, match: re.Match[str]) -> bool:
    before = text[max(0, match.start() - 16) : match.start()]
    return text[match.end() : match.end() + 1] == ")" and _SHARE_BEFORE.search(before) is not None


# "vision is 20/20", "20/40 OD": an eye test's distance over the eye's, no share (#3081)
_AN_EYE = re.compile(r"\b(?:[Vv]ision|[Aa]cuity|VA|BCVA|UCVA)(?!\w)(?:[^.;!?\n]|\.(?=\d)){0,60}\Z")
_WHICH_EYE = re.compile(
    r"\s(?:OD|OS|OU|in\s(?:the|his|her|each|both)\s(?:left\s|right\s)?eyes?)(?!\w)"
)
_ACUITY = (
    10,
    12,
    13,
    15,
    16,
    20,
    25,
    30,
    32,
    40,
    50,
    60,
    63,
    70,
    80,
    100,
    125,
    150,
    160,
    200,
    250,
    300,
    400,
)


def _is_an_acuity(text: str, match: re.Match[str]) -> bool:
    return (
        int(match["n"]) == 20
        and int(match["d"]) in _ACUITY
        and (
            _WHICH_EYE.match(text, match.end()) is not None
            or (
                _AN_EYE.search(text, max(0, match.start() - 80), match.start()) is not None
                and _COUNTED.match(text, match.end()) is None
            )
        )
    )


def slash_pair(text: str, match: re.Match[str]) -> list[Candidate] | None:
    """What to read for the pair `match` ("n" and "d"), or None if it is a fraction."""
    n, d, slash = int(match["n"]), int(match["d"]), match.end("n")
    before = text[max(0, match.start() - 24) : match.start()]
    unit = _UNIT.match(text, match.end())
    if unit and n != d and (d >= 10 or (n > 1 and "GHz" in unit[0]) or unit[0] == " gigahertz"):
        if not unit["unit"]:
            return []  # read on a first run
        said = _UNITS[unit["unit"]]
        if _DEVICE.match(text, unit.end()):
            said = said.removesuffix("s")
        return [Candidate(*unit.span(), f" {said}", f'"{unit["unit"]}" read as "{said}"')]
    if (n, d) == (9, 11) and (
        _NINE_ELEVEN.match(text, match.end())
        or (
            _ON.search(before)
            and not _COUNTED.match(text, match.end())
            and not _OF_THEM.match(text, match.end())
        )
        or (
            (_SINCE.search(before) or _CALLED.search(before))
            and _STANDS_ALONE.match(text, match.end())
        )
        or (
            text[match.end() : match.end() + 1] == ")"
            and _THE_DAY.search(text, max(0, match.start() - 90), match.start())
        )
    ):
        return [Candidate(slash, slash + 1, " ", '"9/11" read as "9 11"')]
    if _is_an_acuity(text, match) or (
        n == d
        and (_EVEN.match(text, match.end()) or (n == 7 and _BOMBINGS.match(text, match.end())))
    ):
        return [Candidate(slash, slash + 1, " ", f'"{match[0]}" read as "{n} {d}"')]
    if (
        _COUNTED.match(text, match.end())
        or _SCORED.search(before)
        or _of_a_share(text, match)
        or _is_a_score(text, match)
    ):
        return [Candidate(slash, slash + 1, " out of ", f'"{match[0]}" read as "{n} out of {d}"')]
    return None


_UNITS_DE = {
    "Hz": "Hertz",
    "kHz": "Kilohertz",
    "MHz": "Megahertz",
    "GHz": "Gigahertz",
    "V": "Volt",
    "kV": "Kilovolt",
    "W": "Watt",
    "kW": "Kilowatt",
    "Mbit/s": "Megabit pro Sekunde",
    "Gbit/s": "Gigabit pro Sekunde",
}
_UNIT_DE = re.compile(
    rf" ?(?:(?P<unit>{'|'.join(map(re.escape, _UNITS_DE))})|(?:{'|'.join(_UNITS_DE.values())}))"
    r"(?![\w/^\u00b2\u00b3-])"
)


# "an 5/7 Tagen" (#2764), "7/10 Punkten", "7/10 Patienten" (#2810)
_COUNTED_DE = re.compile(
    r" (?:Tagen?|Nächten?|Sitzungen|Terminen?|Punkten?|Sternen?|Patient(?:inn)?en|Personen"
    r"|Proband(?:inn)?en|Teilnehmer(?:n|innen)?|Kindern?|Frauen|Männern?|Fällen?|Proben|Studien"
    r"|Tieren?|Mäusen?|Ratten|Versuchen?|Fragen|Aufgaben|Zellen|Augen)(?!\w)"
)
# "Der Schmerz sank von 7/10 auf 3/10", not "bei 4/5 der Gruppe" (#3023)
_SCORE_NAMED_DE = re.compile(
    r"(?<!\w)(?:Score|Schmerz\w*|Apgar(?:-\w+)?|VAS|NRS|Zufriedenheit|Bewertung(?:en)?|bewertete?n?"
    r"|Muskelkraft|Kraftgrad)(?!\w)(?:[^.;!?\n]|\.(?=\d)){0,60}(?<!\bum\s)(?<!\bam\s)(?<!\bdie\s)\Z"
)
_NO_SCORE_AFTER_DE = re.compile(
    r"[%\w\u00b0/]|\s(?:[%\u00b0A-Z\u00c4\u00d6\u00dc]"
    r"|(?:der|des|aller|davon|dieser|von|mehr|weniger|h\u00f6her|niedriger)(?!\w))"
)


_SCALE_DE = re.compile(r"5|7|10")
_POINTS_DE = re.compile(r"\s(?:Punkten?|Sternen?)(?!\w)")


def _is_a_score_de(text: str, match: re.Match[str]) -> bool:
    before = text[max(0, match.start() - 80) : match.start()]
    return (
        int(match["d"]) in _SCALE
        and _NO_SCORE_AFTER_DE.match(text, match.end()) is None
        and _SCORE_NAMED_DE.search(before) is not None
    )


def pair_unit_de(text: str, match: re.Match[str]) -> list[Candidate] | None:
    """The unit after the German pair `match`, "110/230 V", or None if it is a fraction."""
    counted = (
        _COUNTED_DE.match(text, match.end())
        or _of_a_share(text, match)
        or _is_a_score_de(text, match)
    )
    if counted and match[0] != "1/2":
        slash = match.end("n")
        said = f'"{match[0]}" read as "{match["n"]} von {match["d"]}"'
        return [Candidate(slash, slash + 1, " von ", said)]
    unit = _UNIT_DE.match(text, match.end())
    if unit is None or int(match["n"]) == int(match["d"]) or int(match["d"]) < 10:
        return None
    if not unit["unit"]:
        return []  # read on a first run
    said = _UNITS_DE[unit["unit"]]
    return [Candidate(*unit.span(), f" {said}", f'"{unit["unit"]}" read as "{said}"')]
