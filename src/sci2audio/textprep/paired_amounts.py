"""Two amounts of different things over a slash, as data sheets print them (#3052): "8 cores/16
threads", "5V/2A", "16GB/512GB". The voices drop the slash, and the units step reads no unit
that is glued to one, so "2A" and "512GB" stayed as printed.

"230 V/50 Hz" is read "at 50 hertz" by the laboratory's amounts, and "50 ng/5 mL" is one
concentration: neither has both its units in this list."""

from __future__ import annotations

import re
from collections.abc import Iterator

from sci2audio.textprep.fraction_units import before_a_noun
from sci2audio.textprep.notation import Candidate

_UNITS = {
    "en": {
        "MB": ("megabyte", "megabytes"),
        "GB": ("gigabyte", "gigabytes"),
        "TB": ("terabyte", "terabytes"),
        "V": ("volt", "volts"),
        "kV": ("kilovolt", "kilovolts"),
        "A": ("ampere", "amperes"),
        "mA": ("milliampere", "milliamperes"),
        "W": ("watt", "watts"),
        "kW": ("kilowatt", "kilowatts"),
        "mAh": ("milliampere hour", "milliampere hours"),
        "Ah": ("ampere hour", "ampere hours"),
        "Wh": ("watt hour", "watt hours"),
        "MHz": ("megahertz", "megahertz"),
        "GHz": ("gigahertz", "gigahertz"),
        "hp": ("horsepower", "horsepower"),
        "lb-ft": ("pound-foot", "pound-feet"),
        "Nm": ("newton metre", "newton metres"),
        "MP": ("megapixel", "megapixels"),
        "fps": ("frame per second", "frames per second"),
    },
    "de": {
        "MB": ("Megabyte", "Megabyte"),
        "GB": ("Gigabyte", "Gigabyte"),
        "TB": ("Terabyte", "Terabyte"),
        "V": ("Volt", "Volt"),
        "kV": ("Kilovolt", "Kilovolt"),
        "A": ("Ampere", "Ampere"),
        "mA": ("Milliampere", "Milliampere"),
        "W": ("Watt", "Watt"),
        "kW": ("Kilowatt", "Kilowatt"),
        "mAh": ("Milliamperestunde", "Milliamperestunden"),
        "Ah": ("Amperestunde", "Amperestunden"),
        "Wh": ("Wattstunde", "Wattstunden"),
        "MHz": ("Megahertz", "Megahertz"),
        "GHz": ("Gigahertz", "Gigahertz"),
        "PS": ("PS", "PS"),
        "Nm": ("Newtonmeter", "Newtonmeter"),
        "MP": ("Megapixel", "Megapixel"),
        "fps": ("Bild pro Sekunde", "Bilder pro Sekunde"),
    },
}
# things a machine or a training plan has several of, read as they are printed
_THINGS = {
    "en": "cores?|threads?|nodes?|sockets?|lanes?|slots?|[CGNT]PUs?|vCPUs?|sets?|reps?",
    "de": "Kerne?|Threads?|Knoten|Sockel|Lanes|[CGNT]PUs?|S\u00e4tze|Wiederholungen",
}
_COUNT = r"\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d{1,2})?"


def _pattern(language: str) -> re.Pattern[str]:
    units = "|".join(sorted(map(re.escape, _UNITS[language]), key=len, reverse=True))
    one = rf"(?:{units}|{_THINGS[language]})"
    return re.compile(
        rf"(?<![\w.,/:^\u2010-\u2015\u2212-])(?P<a>{_COUNT})[ \u00a0]?(?P<of_a>{one})"
        rf"[ \u00a0]?/[ \u00a0]?(?P<b>{_COUNT})[ \u00a0]?(?P<of_b>{one})(?![\w/^\u00b2\u00b3-])"
    )


_PAIR = {language: _pattern(language) for language in _UNITS}


def paired_amounts(text: str, language: str) -> Iterator[Candidate]:
    """Each such pair in `text`, said as two amounts with a comma between them."""
    for match in _PAIR[language].finditer(text):
        one = before_a_noun(text, match.start(), match.end())
        first, second = (
            f"{_said(match[count], language)} {_name(match[unit], match[count], language, one)}"
            for count, unit in (("a", "of_a"), ("b", "of_b"))
        )
        words = f"{first}, {second}"
        yield Candidate(*match.span(), words, f'"{match[0]}" read as "{words}"')


def _name(unit: str, count: str, language: str, one: bool) -> str:
    names = _UNITS[language].get(unit)
    if names is None:
        return unit
    return names[0] if count == "1" or (one and language == "en") else names[1]


def _said(count: str, language: str) -> str:
    """The number as the numbers step says it: German "2,5" is "2 Komma 5", "2.0" "2 point 0"."""
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", count):
        return count
    whole, _, part = count.partition("," if language == "de" else ".")
    if part and language == "de":
        return f"{whole} Komma {' '.join(part)}"
    return f"{whole} point {' '.join(part)}" if part.endswith("0") else count
