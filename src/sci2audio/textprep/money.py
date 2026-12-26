"""Dollar amounts with a country before the sign, percentage points and ranges of decades.

The English voice says "US$5" as "us five dollars", with the pronoun, and "A$20" as "a twenty
dollars" (#2720). Such an amount is read whole, with the currency after it as it is spoken: "5 US
dollars". An amount with a plain sign ("$5") is the voice's own to say."""

from __future__ import annotations

import re
from collections.abc import Iterator

from sci2audio.textprep.notation import Candidate

_COUNTRIES = {
    "US": "US",
    "U.S.": "US",
    "A": "Australian",
    "AU": "Australian",
    "C": "Canadian",
    "CA": "Canadian",
    "CAN": "Canadian",
    "NZ": "New Zealand",
    "HK": "Hong Kong",
    "S": "Singapore",
    "SG": "Singapore",
    "NT": "New Taiwan",
}
_MAGNITUDES = {
    "k": "thousand",
    "K": "thousand",
    "m": "million",
    "M": "million",
    "mn": "million",
    "b": "billion",
    "B": "billion",
    "bn": "billion",
    "tn": "trillion",
}
_PER = {
    "h": "hour",
    "hr": "hour",
    "d": "day",
    "yr": "year",
    "kg": "kilogram",
    "t": "ton",
    "W": "watt",
    "kW": "kilowatt",
    "kWh": "kilowatt hour",
    "MWh": "megawatt hour",
    "L": "litre",
    "l": "litre",
}
_NUMBER = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_COUNTRY = "|".join(sorted(map(re.escape, _COUNTRIES), key=len, reverse=True))
_GREAT = "|".join(sorted(_MAGNITUDES, key=len, reverse=True))
_WORDS = "hundred|thousand|million|billion|trillion"
_AMOUNT = re.compile(
    rf"(?<![\w$.])(?P<country>{_COUNTRY})\$ ?(?P<low>{_NUMBER})"
    rf"(?: ?(?:[\u2013\u2014-] ?(?:(?:{_COUNTRY})?\$ ?)?|to )(?P<high>{_NUMBER}))?"
    rf"(?:[ -]?(?P<words>{_WORDS})(?!\w)|(?P<great>{_GREAT})(?!\w))?"
    r"(?![\w$]|[.,]\d)(?:/(?P<per>[A-Za-z]+)(?![\w/^]))?"
)
# "(in 2010 US$)", "million US$": the sign alone, after a number or in a bracket
_ALONE = re.compile(rf"(?:(?<=\d )|(?<=llion )|(?<=\())(?P<country>{_COUNTRY})\$(?! ?\d|\w)")
_A = re.compile(r"(?<!\w)an? \Z", re.IGNORECASE)
_A_NOUN = re.compile(r" [a-z]{3}")
# a plain sign takes "m" too, which is a metre after any other number
_MILLIONS = re.compile(rf"(?<![\w$])[$£€¥](?:{_NUMBER}) ?(?P<m>m)(?![\w/^²³])")


def _said(number: str) -> str:
    """The number of a price as it is spoken: grouped, and a last zero after its point named."""
    whole, _, decimals = number.replace(",", "").partition(".")
    grouped = f"{int(whole):,}"
    if not decimals:
        return grouped
    if decimals.endswith("0"):
        return f"{grouped} point {' '.join(decimals)}"
    return f"{grouped}.{decimals}"


def _dollars(number: str, one: bool) -> str:
    """ "dollar" after a single one and before a noun after "a" ("a 5 US dollar toll")."""
    return "dollar" if one or number == "1" else "dollars"


def dollars_en(text: str) -> Iterator[Candidate]:
    """Each amount of a named country's dollars, read "5 million US dollars"."""
    for match in _AMOUNT.finditer(text):
        country = _COUNTRIES[match["country"]]
        great = match["words"] or _MAGNITUDES.get(match["great"] or "")
        low, high, end = match["low"], match["high"], match.end()
        one = bool(_A.search(text, max(0, match.start() - 4), match.start())) and bool(
            _A_NOUN.match(text, end)
        )
        whole, _, cents = low.partition(".")
        if len(cents) == 2 and int(cents) and not high and not great:
            said = f"{int(cents)} {country if not int(whole.replace(',', '')) else ''} cent"
            said = said.replace("  ", " ") + ("" if one or cents == "01" else "s")
            if int(whole.replace(",", "")):
                said = f"{_said(whole)} {country} {_dollars(whole, one)} and {said}"
        elif len(cents) == 2 and not high and not great:
            said = f"{_said(whole)} {country} {_dollars(whole, one)}"
        else:
            said = _said(low) + (f" to {_said(high)}" if high else "")
            noun = _dollars("" if high or great else low, one)
            said += f"{f' {great}' if great else ''} {country} {noun}"
        if match["per"]:
            said += f" per {_PER.get(match['per'], match['per'])}"
        yield Candidate(match.start(), end, said, f'"{match[0]}" read as "{said}"')
    for match in _ALONE.finditer(text):
        said = f"{_COUNTRIES[match['country']]} dollars"
        yield Candidate(match.start(), match.end(), said, f'"{match[0]}" read as "{said}"')
    for match in _MILLIONS.finditer(text):
        start = match.start("m")
        lead = "" if text[start - 1] == " " else " "
        yield Candidate(start, start + 1, f"{lead}million", '"m" after a price read as "million"')


# "pp" is pages too: only beside a word for a change or after a decimal
_CHANGE = (
    "increase|decrease|gain|drop|rise|fall|decline|reduction|improvement|difference|change|gap"
)
_POINTS = re.compile(
    r"(?:(?P<by>(?<!\w)(?:by|up|down|[+\u2212\u00b1]) ?)(?:about |around |over |only )?"
    r"(?:\d+(?:\.\d+)?(?: ?(?:to|and|[\u2013-]) ?))?\d+(?:\.\d+)?"
    r"|(?<![\w.,])\d+(?:\.\d+)?)(?P<pp> ?pp)(?!\w|\. ?\d)"
)
_CHANGED = re.compile(rf" (?:\w+ )?(?:{_CHANGE})(?!\w)|,? (?:higher|lower|more|less)(?!\w)")


def points_en(text: str) -> Iterator[Candidate]:
    """ "5 pp" of a change, read "5 percentage points"."""
    for match in _POINTS.finditer(text):
        end = match.end()
        before = _CHANGED.match(text, end)
        if not (match["by"] or before or "." in match[0]):
            continue
        point = "point" if before and before[0].rstrip().endswith(tuple(_CHANGE.split("|"))) else ""
        said = f" percentage {point or 'points'}"
        yield Candidate(*match.span("pp"), said, f'"pp" after a change read as "{said.strip()}"')


_DECADES = re.compile(
    r"(?<![\w.,-])(?P<first>(?:1\d|20)\d0)s?(?P<dash>[\u2013\u2014-])'?(?P<last>\d0)s(?!\w)"
)


def decades_en(text: str) -> Iterator[Candidate]:
    """ "1950-60s" and "1950s-60s", read "1950s to 60s"."""
    for match in _DECADES.finditer(text):
        if int(match["first"][2:]) < int(match["last"]):
            said = f"{match['first']}s to {match['last']}s"
            yield Candidate(*match.span(), said, f'"{match[0]}" read as "{said}"')


def short_amounts_en(text: str) -> Iterator[Candidate]:
    """Every reading of this module in `text`."""
    yield from dollars_en(text)
    yield from points_en(text)
    yield from decades_en(text)
