# ruff: noqa: RUF001, RUF002
# (primes and degree signs are what these rules are about)
"""Measures written with primes (#2728): coordinates ("52°31′N"), a height in feet and inches
("6'2\" tall") and an inch size ("a 3.5\" disk"). The voices skip the primes, so "6'2\"" was heard
as "sixty-two". English versions are here too: "v1.2", "version 2.0.1" (#2729).

The numbers themselves are left to the other rules of the numbers step."""

from __future__ import annotations

import re
from collections.abc import Iterator

from sci2audio.textprep.notation import Candidate
from sci2audio.textprep.wordlists import units

# not in the unit list, whose amounts get a comma: "1920 by 1,080 pixels"
_PIXELS = re.compile(r"(?P<n>\d+)(?P<i> ?px)(?!\w)")
# the voice says "two zero one"; "1.2.3-4" is left, its parts are no plain numbers
_VERSION = re.compile(r"(?i:\bversion|\brelease) (?P<n>\d+(?:\.\d+){2,3})(?![\w-]|\.\w)")
_V = re.compile(r"(?<![\w.\-/])v(?P<n>\d+(?:\.\d+){1,3})(?![\w-]|\.\w)")
# a program's version, whose points are said too (#2740)
_PROGRAM = re.compile(
    r"(?<![\w.\-/])(?:Python|R|SPSS|MATLAB|Matlab|Stata|SAS|Julia|Java|PyTorch|TensorFlow|Keras|NumPy"
    r"|SciPy|scikit-learn|pandas|CUDA|Ubuntu|Linux|Android|iOS|macOS|PHP|Perl|Ruby|MySQL|PostgreSQL"
    r"|ImageJ|Fiji|FreeSurfer|FSL|GROMACS|OpenCV|Docker|Django|Cytoscape|Prism|RStudio|GCC|CMake"
    r"|Spark|Hadoop|Node\.js|lme4|ggplot2) (?P<n>\d+(?:\.\d+){2,3})(?![\w-]|\.\w)"
)
_ONE, _TWO = "['′’]", "(?:[\"″”]|''|′′|’’)"
_N = r"\d{1,2}(?:[.,]\d+)?"
_COORDINATE = re.compile(
    rf"(?<![\w.,])(?P<degrees>\d{{1,3}}(?:[.,]\d+)?)(?P<d> ?[°º˚] ?)"
    rf"(?:(?P<minutes>{_N})(?P<m> ?{_ONE} ?)(?:(?P<seconds>{_N})(?P<s> ?{_TWO} ?))?)?"
    r"(?:(?P<to>[NSEWO])(?![\w'′’°-]|\. ?[a-zäöü]))?"
)
_DEGREES = {
    "en": (("degree", "degrees"), ("minute", "minutes"), ("second", "seconds")),
    "de": (("Grad", "Grad"), ("Minute", "Minuten"), ("Sekunde", "Sekunden")),
}
_TOWARDS = {
    "en": {"N": "north", "S": "south", "E": "east", "W": "west"},
    "de": {"N": "Nord", "S": "Süd", "E": "Ost", "O": "Ost", "W": "West"},
}
_TALL = r"(?: (?:tall|high|wide|long|deep|thick|in (?:height|length|width|diameter))(?!\w))"
_FEET = re.compile(
    rf"(?<![\w.,°])(?P<feet>\d)(?P<f>{_ONE} ?)(?P<inches>\d|1[01])(?P<i> ?{_TWO})(?!\w)"
)
_FT_IN = re.compile(
    rf"(?<=\d) (?:ft|feet|foot) (?P<inches>\d|1[01])(?P<i> in)(?={_TALL}|[.,;)]|\Z)"
)
_INCHES = re.compile(
    rf"(?<![\w.,'′’°])(?P<inches>\d{{1,2}}(?:\.\d+)?)(?P<i>[\"″”])(?=(?P<tall>{_TALL})"
    r"| (?:disks?|disc|floppy|screens?|displays?|monitors?|pipes?|wafers?|tablets?|laptops?|TVs?"
    r"|nails?|plates?|telescopes?|tubes?|drives?|wheels?|diameter)(?!\w))"
)


# the rate of the kidneys, given per the surface of a body: "60 mL/min/1.73 m\u00b2" (#2742)
_BODY = re.compile(r"(?<=/min)(?P<all>/1[.,]73 ?m(?:\u00b2|\^?2))(?![\w^])")


def per_body_surface(text: str, language: str) -> Iterator[Candidate]:
    """The slash and the unit of "mL/min/1.73 m\u00b2"; `language` is the job's whole tag."""
    listed = units(language)
    metre = next((u.plural for u in (listed.units if listed else ()) if "m" in u.printed), None)
    if listed is None or metre is None:
        return
    area = f"1.73 square {metre}" if language.startswith("en") else "1 Komma 7 3 Quadratmeter"
    for match in _BODY.finditer(text):
        yield _read(match, "all", f"{listed.words['per']} {area}")


def primes_read(text: str, language: str) -> Iterator[Candidate]:
    """The measures of `text` whose primes, signs and compass letters are said in words."""
    towards = _TOWARDS[language]
    for match in _COORDINATE.finditer(text):
        to = match["to"] if match["to"] in towards else None
        if to is None and match["minutes"] is None:
            continue  # an angle or a temperature: "52.5°", "20° C"
        named = zip(("degrees", "minutes", "seconds"), "dms", _DEGREES[language], strict=True)
        for number, sign, (one, many) in named:
            if match[number] is not None:
                at_end = match.end(sign) == match.end() and not text[match.end() :][:1].isalnum()
                space = "" if at_end and not match[sign].endswith(" ") else " "
                yield _read(match, sign, one if match[number] == "1" else many, space)
        if to:
            yield _read(match, "to", towards[to], "", "")
    for match in _PROGRAM.finditer(text):
        yield from _points(match, "Punkt" if language == "de" else "point")
    if language != "en":
        return
    for match in _V.finditer(text):
        parts = match["n"].split(".")
        # as a second run reads "version 2.0" and "version 0.10", with its zeros
        if len(parts) > 2 or (parts[0] != "0" and parts[-1].endswith("0")):
            number = " point ".join(parts)
        elif parts[-1].endswith("0"):
            number = f"{parts[0]} point {' '.join(parts[1])}"
        else:
            number = match["n"]
        yield Candidate(
            *match.span(), f"version {number}", f'"{match[0]}" read as "version {number}"'
        )
    for match in _VERSION.finditer(text):
        yield from _points(match, "point")
    for match in _PIXELS.finditer(text):
        yield _read(match, "i", "pixel" if match["n"] == "1" else "pixels")
    for match in _FEET.finditer(text):
        yield _read(match, "f", "foot" if match["feet"] == "1" else "feet", " ")
        yield _read(match, "i", "inch" if match["inches"] == "1" else "inches")
    for match in _FT_IN.finditer(text):
        yield _read(match, "i", "inch" if match["inches"] == "1" else "inches")
    for match in _INCHES.finditer(text):
        yield _read(match, "i", "inches" if match["tall"] and match["inches"] != "1" else "inch")


def _points(match: re.Match[str], said: str) -> Iterator[Candidate]:
    for dot in re.finditer(r"\.", match["n"]):
        at = match.start("n") + dot.start()
        yield Candidate(at, at + 1, f" {said} ", f'"." in "{match["n"]}" read as "{said}"')


def _read(
    match: re.Match[str], sign: str, said: str, after: str = "", before: str = " "
) -> Candidate:
    reason = f'"{match[sign].strip()}" read as "{said}"'
    return Candidate(*match.span(sign), f"{before}{said}{after}", reason)
