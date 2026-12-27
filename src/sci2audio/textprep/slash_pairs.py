"""English pairs of numbers with a slash that are no fraction (#2725): "50/60 Hz", "after 9/11",
"a 50/50 mix", and counts that take "out of" where the fraction rule has a word ("5/10 patients").

"110 220 V" would be read as one grouped number, so a pair before a unit keeps its slash, which
the voice passes over, and only the unit is read."""

from __future__ import annotations

import re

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
    rf"|(?:{'|'.join(sorted(set(_UNITS.values())))}|volt|kilovolt|watt|kilowatt))(?![\w/^\u00b2\u00b3\u207a\u207b-])"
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
_ON = re.compile(r"(?<!\w)(?:on|since) \Z", re.IGNORECASE)
_BOMBINGS = re.compile(r" (?:bombings?|attacks?)(?!\w)")
_STANDS_ALONE = re.compile(r"\Z|[.,;:!?)]|,? (?:and|the|in|that|was|is|has|had|as|when)(?!\w)")
_EVEN = re.compile(
    r" (?:mix(?:ture)?|split|chance|odds|ratio|blend|partnership|bet|vision|hindsight|acuity)(?!\w)"
)
_COUNTED = re.compile(
    r" (?:patients?|participants?|subjects?|children|women|men|animals?|mice|rats|cases?|trials?"
    r"|studies|samples?|respondents|students|cells|eyes|runs|questions|items|points|days|nights|sessions|visits)(?!\w)"
    r"| on (?:the|a|an|this) (?:[\w-]+ ){0,2}scale(?!\w)| score(?!\w)"
    r"| \(\d{1,3}(?:\.\d+)? ?%\)"
)
_SCORED = re.compile(
    r"(?<!\w)(?:scor(?:e|es|ed|ing)(?: of)?|rat(?:ed|ing)(?: of)?)(?: only)? \Z", re.IGNORECASE
)


# "90% (9/10)", "90 Prozent (9/10)": the count behind a percentage (#2812)
_SHARE_BEFORE = re.compile(r"\d[ \u00a0]?(?:%|percent|per cent|Prozent) \(\Z")


def _of_a_share(text: str, match: re.Match[str]) -> bool:
    before = text[max(0, match.start() - 16) : match.start()]
    return text[match.end() : match.end() + 1] == ")" and _SHARE_BEFORE.search(before) is not None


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
        or (_ON.search(before) and not _COUNTED.match(text, match.end()))
        or (_SINCE.search(before) and _STANDS_ALONE.match(text, match.end()))
    ):
        return [Candidate(slash, slash + 1, " ", '"9/11" read as "9 11"')]
    if n == d and (
        _EVEN.match(text, match.end()) or (n == 7 and _BOMBINGS.match(text, match.end()))
    ):
        return [Candidate(slash, slash + 1, " ", f'"{match[0]}" read as "{n} {d}"')]
    if _COUNTED.match(text, match.end()) or _SCORED.search(before) or _of_a_share(text, match):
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


def pair_unit_de(text: str, match: re.Match[str]) -> list[Candidate] | None:
    """The unit after the German pair `match`, "110/230 V", or None if it is a fraction."""
    counted = _COUNTED_DE.match(text, match.end()) or _of_a_share(text, match)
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
