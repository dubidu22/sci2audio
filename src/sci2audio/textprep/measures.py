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
_PIXELS_PER = re.compile(
    r"\d ?px(?P<all>/(?P<length>cm|mm))(?![\w^/\u00b2\u00b3])"
)  # "96 px/cm" (#2982)
# the voice says "two zero one"; "1.2.3-4" is left, its parts are no plain numbers
_VERSION = re.compile(r"(?i:\bversion|\bver\.|\brelease) (?P<n>\d+(?:\.\d+){2,3})(?![\w-]|\.\w)")
_V = re.compile(r"(?<![\w.\-/])(?P<all>v(?P<n>\d+(?:\.\d+){1,3}))(?![\w-]|\.\w)")
# "SPSS v. 25.0", but "Roe v. 5 others" (#3027)
_V_OF_A_PROGRAM = re.compile(
    r"\b(?:SPSS|Stata|STATA|R|SAS|MATLAB|Matlab|Python|ImageJ|Prism|Fiji|QGIS|ArcGIS|NVivo)\s"
    r"(?P<all>[Vv]\.\s?(?P<n>\d+(?:\.\d+){0,3}))(?![\w-]|\.\w)"
)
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
    r"(?:(?P<to>[NSEWO])(?![\w'′’°-]|/U|\. ?[a-zäöü])(?P<stop>\.(?=[,;]))?)?"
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
# "a room of 12' x 15'" (#2928)
_FEET_BY_FEET = re.compile(
    r"(?<![\w.,/])\d{1,3}(?P<by>['\u2019\u2032]\s?[x\u00d7])\s?\d{1,3}(?P<f>['\u2019\u2032])(?![\w'\"\u2019\u2032\u2033])"
)
# "12'6\" by 10'", "a 10' pole" (#3103); the inches of a side with one digit are read above
_FEET_BY = re.compile(
    rf"(?<![\w.,\u00b0])(?P<feet>\d{{1,3}})(?P<f>{_ONE})(?:\s?(?P<inches>\d|1[01])(?P<i>\s?{_TWO}))?"
    rf"\sby\s(?P<feet2>\d{{1,3}})(?P<f2>{_ONE})(?:\s?(?P<inches2>\d|1[01])(?P<i2>\s?{_TWO}))?"
    "(?![\\w'\"\u2019\u2032\u2033])"
)
_FEET_OF_A_THING = re.compile(
    rf"(?<=\b[Aa]\s)\d{{1,3}}(?P<f>{_ONE})(?=\s(?:pole|ladder|wall|fence|board|ceiling|rope|boat|tree"
    r"|snake|shark|gap|drop|trailer|table|hose|pipe|beam|plank|statue|cable)(?!\w))"
)
# "a 6 ft. 2 in. man" (#3070)
_FT_IN_OF_ONE = re.compile(
    r"(?<=\b[Aa]\s)\d(?P<f>\s(?:ft\.?|foot))\s(?:\d|1[01])(?P<i>\sin\.?)"
    r"(?=\s(?:man|woman|boy|girl|guy|player|giant|frame|tree|snake|shark|gap|board|doorway|wall)(?!\w))"
)
_FT_IN = re.compile(
    rf"(?<=\d) (?:ft\.?|feet|foot) (?P<inches>\d|1[01])(?P<i> in)(?={_TALL}|[,;)]|\.(?! [a-z])|\Z)"
)
# after a whole number any fraction's sign; alone those that `fraction_units` does not read
_VULGAR = "(?:\\d{1,2} ?[\u00bc-\u00be\u2150-\u215e]|[\u2150-\u2152\u2155-\u215e])"
_INCHES = re.compile(
    rf"(?<![\w.,'′’°])(?P<inches>\d{{1,2}}(?:\.\d+)?|{_VULGAR})"
    rf"(?P<i>[\"″”])(?=(?P<tall>{_TALL})"
    r"| (?:disks?|disc|floppy|screens?|displays?|monitors?|pipes?|wafers?|tablets?|laptops?|TVs?"
    r"|nails?|plates?|telescopes?|tubes?|drives?|wheels?|diameter|valves?|bolts?|planks?|boards?"
    r"|rods?|hoses?|layers?|washers?|screws?|nuts?|sockets?|bores?|fittings?|gaps?|lens(?:es)?"
    r"|margins?|seams?|holes?|drill\sbits?|drills?|bits?|dowels?|hinges?|cables?|tiles?)(?!\w)"
    r"|-[a-z]{3})"
)
# "pipes of \u00bd\u2033": no time and no angle has such a fraction (#3058)
_PART_OF_AN_INCH = re.compile(
    rf"(?<![\w.,'\u2032\u2019\u00b0])(?P<inches>{_VULGAR})(?P<i>\u2033)(?=[\s,;:.)]|\Z)"
)
# "planks of 2\" \u00d7 4\" \u00d7 8'", "a wall 8' high", "12'6\" long" (#3024)
_SIDES = re.compile(
    rf"(?<![\w.,'\u2019\u2032\u00b0])(?:\d{{1,3}}(?:\.\d+)?[\"\u2033\u201d] ?[x\u00d7] ?)+"
    rf"\d{{1,3}}(?:\.\d+)?(?P<last>[\"\u2033\u201d]|{_ONE})(?![\w'\u2019\u2032\"])"
)
_INCH_SIGN = re.compile('["\u2033\u201d](?= ?[x\u00d7])')
_FEET_TALL = re.compile(
    rf"(?<![\w.,'\u2019\u2032\u00b0\"\u2033])(?<![+\u2212x\u00d7] )"
    rf"(?P<feet>\d{{1,3}})(?P<f>{_ONE})(?={_TALL})"
)
_FEET_INCHES_TALL = re.compile(
    rf"(?<![\w.,\u00b0])\d\d(?P<f>{_ONE} ?)(?P<inches>\d|1[01])(?P<i> ?{_TWO})(?={_TALL})"
)


# the rate of the kidneys, given per the surface of a body: "60 mL/min/1.73 m\u00b2" (#2742)
_BODY = re.compile(r"(?<=/min)(?P<all>/1[.,]73 ?m(?:\u00b2|\^?2))(?![\w^])")


# yields and heat flows, whose "t", "a", "K" and "m" the unit list leaves out alone (#2748)
_FLOWS = {
    "en": {
        "t": ("tonne", "tonnes"), "Mg": ("megagram", "megagrams"),
        "kg": ("kilogram", "kilograms"), "g": ("gram", "grams"), "W": ("watt", "watts"),
        "kWh": ("kilowatt hour", "kilowatt hours"), "MWh": ("megawatt hour", "megawatt hours"),
        "mm": ("milli{metre}", "milli{metre}s"),
    },
    "de": {
        "t": ("Tonne", "Tonnen"), "dt": ("Dezitonne", "Dezitonnen"),
        "kg": ("Kilogramm", "Kilogramm"), "g": ("Gramm", "Gramm"), "W": ("Watt", "Watt"),
        "kWh": ("Kilowattstunde", "Kilowattstunden"), "MWh": ("Megawattstunde", "Megawattstunden"),
        "mm": ("Millimeter", "Millimeter"),
    },
}  # fmt: skip
_JOINT = "[ \u00a0\u00b7\u22c5*]?"
_AREAS = {
    # "5 t ha\u207b\u00b9 a\u207b\u00b9": before the hectare alone (#3027)
    "haa": r"(?:/ha|[ \u00a0\u00b7]ha(?:\u207b\u00b9|[-\u2212]1))"
    r"(?:/a|[ \u00a0\u00b7]a(?:\u207b\u00b9|[-\u2212]1))"
    rf"|/\(ha{_JOINT}a\)",
    "ha": r"/ha|[ \u00a0\u00b7]ha(?:\u207b\u00b9|[-\u2212]1)",
    "a": r"/a",
    "m2a": rf"/(?:m\u00b2{_JOINT}a|\(m\u00b2{_JOINT}a\))",
    "m2K": rf"/(?:m\u00b2{_JOINT}K|\(m\u00b2{_JOINT}K\))",
    "mK": rf"/(?:\(m{_JOINT}K\)|m{_JOINT}K)",
}
_BEARS = {
    "haa": "t Mg dt kg g",
    "ha": "t Mg dt kg g",
    "a": "t kWh MWh mm",
    "m2a": "kWh kg",
    "m2K": "W",
    "mK": "W",
}
_AREA_WORDS = {
    "en": {
        "haa": "per hectare per year",
        "ha": "per hectare", "a": "per year", "m2a": "per square {metre} per year",
        "m2K": "per square {metre} per kelvin", "mK": "per {metre} per kelvin",
    },
    "de": {
        "haa": "pro Hektar pro Jahr",
        "ha": "pro Hektar", "a": "pro Jahr", "m2a": "pro Quadratmeter und Jahr",
        "m2K": "pro Quadratmeter und Kelvin", "mK": "pro Meter und Kelvin",
    },
}  # fmt: skip
_FLOW = re.compile(
    r"(?<![\w.,])(?P<n>\d[\d.,]*)(?P<all>[ \u00a0]?(?P<unit>t|Mg|dt|kg|g|W|kWh|MWh|mm)"
    rf"(?:{'|'.join(f'(?P<{name}>{area})' for name, area in _AREAS.items())}))"
    r"(?![\w/^\u00b7\u207a\u207b\u00b2\u00b3\u00b9-])"
)


_HUBBLE = re.compile(
    r"(?<=\d)(?P<all>[ \u00a0]?km(?:/s/Mpc"
    r"|[ \u00a0]?s(?P<m>\u207b\u00b9|[-\u2212]1)[ \u00a0]?Mpc(?P=m)))"
    r"(?![\w/^])"
)
_HUBBLE_WORDS = {
    "en": "kilo{metre}s per second per megaparsec",
    "de": "Kilometer pro Sekunde pro Megaparsec",
}


def rates_by_area(text: str, language: str) -> Iterator[Candidate]:
    """ "4 t/ha", "5 kWh/m\u00b2a", "0.5 W/(m\u00b2 K)"; `language` is the job's whole tag."""
    listed, short = units(language), language.split("-", 1)[0].lower()
    metre = next(
        (u.singular for u in (listed.units if listed else ()) if "m" in u.printed), "metre"
    )
    for match in _FLOW.finditer(text):
        area = next(name for name in _AREAS if match[name])
        names = _FLOWS[short].get(match["unit"])
        if names is None or match["unit"] not in _BEARS[area].split():
            continue
        name = names[0] if match["n"] == "1" else names[1]
        said = f"{name} {_AREA_WORDS[short][area]}".format(metre=metre)
        yield _read(match, "all", said)
    # how fast the universe expands: "70 km/s/Mpc", "70 km s\u207b\u00b9 Mpc\u207b\u00b9" (#2776)
    for match in _HUBBLE.finditer(text):
        yield _read(match, "all", _HUBBLE_WORDS[short].format(metre=metre))


def per_body_surface(text: str, language: str) -> Iterator[Candidate]:
    """The slash and the unit of "mL/min/1.73 m\u00b2"; `language` is the job's whole tag."""
    listed = units(language)
    metre = next((u.plural for u in (listed.units if listed else ()) if "m" in u.printed), None)
    if listed is None or metre is None:
        return
    area = (
        f"1.73 square {metre}" if language.lower().startswith("en") else "1 Komma 7 3 Quadratmeter"
    )
    for match in _BODY.finditer(text):
        yield _read(match, "all", f"{listed.words['per']} {area}")
    if language.lower().startswith("en"):  # German has pixels in its unit list
        for match in _PIXELS_PER.finditer(text):
            length = {"cm": "centi", "mm": "milli"}[match["length"]] + metre.removesuffix("s")
            yield _read(match, "all", f" {listed.words['per']} {length}")


# "M8 x 1.25", "M10 \u00d7 1.5": a thread and its pitch
_THREAD = re.compile(
    r"(?<![\w.-])M\d{1,2}(?P<by>\s?[x\u00d7]\s?)(?=\d{1,3}(?:[.,]\d{1,2})?(?![\w^]))"
)
# "a half-life of 30.2 a", "Halbwertszeit: 5,27 a"
_HALF_LIFE = re.compile(
    r"(?i:half-?\s?li(?:fe|ves)|halbwertszeit(?:en)?)\b(?P<of>[^\n;]{0,40}?)"
    r"(?<![\w.,])(?P<n>\d+(?:[.,]\d+)?)(?P<years>\s?(?:y|a|yr))(?![\w/^-]|\.\w)"
)


def threads_and_half_lives(text: str, language: str) -> Iterator[Candidate]:
    """The sign between a thread and its pitch, and the years of a half-life (#3067)."""
    for match in _THREAD.finditer(text):
        yield _read(match, "by", "by" if language == "en" else "mal", " ")
    for match in _HALF_LIFE.finditer(text):
        words = "years"
        if language == "de":
            words = "Jahren" if re.search(r"\bvon\s(?:\w+\s)?\Z", match["of"]) else "Jahre"
            whole, comma, decimals = match["n"].partition(",")
            if comma:  # the decimal rule leaves one before a letter it does not know
                yield _read(match, "n", f"{whole} Komma {' '.join(decimals)}", before="")
        yield _read(match, "years", words)


def primes_read(text: str, language: str) -> Iterator[Candidate]:
    """The measures of `text` whose primes, signs and compass letters are said in words."""
    yield from threads_and_half_lives(text, language)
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
            end = match.end("stop") if match["stop"] else match.end("to")  # "5° N., 7° W."
            reason = f'"{match["to"]}" of a coordinate read as "{towards[to]}"'
            yield Candidate(match.start("to"), end, towards[to], reason)
    for match in _PROGRAM.finditer(text):
        yield from _points(match, "Punkt" if language == "de" else "point")
    if language != "en":
        return
    for match in (*_V.finditer(text), *_V_OF_A_PROGRAM.finditer(text)):
        parts = match["n"].split(".")
        # as a second run reads "version 2.0" and "version 0.10", with its zeros
        if len(parts) > 2 or (parts[0] != "0" and parts[-1].endswith("0")):
            number = " point ".join(parts)
        elif parts[-1].endswith("0"):
            number = f"{parts[0]} point {' '.join(parts[1])}"
        else:
            number = match["n"]
        yield Candidate(
            *match.span("all"),
            f"version {number}",
            f'"{match["all"]}" read as "version {number}"',
        )
    for match in _VERSION.finditer(text):
        yield from _points(match, "point")
    for match in _PIXELS.finditer(text):
        yield _read(match, "i", "pixel" if match["n"] == "1" else "pixels")
    for match in _FEET.finditer(text):
        yield _read(match, "f", "foot" if match["feet"] == "1" else "feet", " ")
        yield _read(match, "i", "inch" if match["inches"] == "1" else "inches")
    for match in _FEET_BY_FEET.finditer(text):
        yield _read(match, "by", "feet by", " ")
        yield _read(match, "f", "feet")
    for match in _FEET_BY.finditer(text):
        for number in ("", "2"):
            if not _FEET.match(text, match.start(f"feet{number}")):
                inches = match[f"inches{number}"]
                one = match[f"feet{number}"] == "1"
                yield _read(match, f"f{number}", "foot" if one else "feet", " " * bool(inches))
                if inches:
                    yield _read(match, f"i{number}", "inch" if inches == "1" else "inches")
    for match in _FEET_OF_A_THING.finditer(text):
        yield _read(match, "f", "foot")
    for match in _FT_IN_OF_ONE.finditer(text):
        yield _read(match, "f", "foot")
        yield _read(match, "i", "inch")
    for match in _FT_IN.finditer(text):
        yield _read(match, "i", "inch" if match["inches"] == "1" else "inches")
    for match in _INCHES.finditer(text):
        if match["tall"] and text[match.start() - 1 : match.start()] == "/":
            continue  # "9/16\" thick" is "9 sixteenths of an inch" (`fraction_units`)
        yield _read(match, "i", "inches" if match["tall"] and match["inches"] != "1" else "inch")
    for match in _PART_OF_AN_INCH.finditer(text):
        if not _INCHES.match(text, match.start()):
            yield _read(match, "i", "inches" if match["inches"][0].isdecimal() else "inch")
    for match in _SIDES.finditer(text):
        for sign in _INCH_SIGN.finditer(text, *match.span()):
            yield Candidate(*sign.span(), " inches", f'"{sign[0]}" read as "inches"')
        if not _INCHES.match(text, match.start("last") - 1):
            yield _read(match, "last", "feet" if re.match(_ONE, match["last"]) else "inches")
    for match in _FEET_TALL.finditer(text):
        yield _read(match, "f", "foot" if match["feet"] == "1" else "feet")
    for match in _FEET_INCHES_TALL.finditer(text):
        yield _read(match, "f", "feet", " ")
        yield _read(match, "i", "inch" if match["inches"] == "1" else "inches")


# "45:30 min", "1:02:30 h": a duration, no time of day (#2878)
_RUNNING = {
    language: re.compile(
        r"(?<![\w.,:/\u2013-])(?:(?P<h>\d{1,2}):(?P<hm>[0-5]\d):(?P<hs>[0-5]\d)\s?(?:h|"
        + hours
        + r")|(?P<m>\d{1,3}):(?P<s>[0-5]\d)\s?(?:min|"
        + minutes
        + r"))(?:\.(?=\s[a-z\u00e4\u00f6\u00fc]|[,;)]))?(?!\w|/(?!km|mi))"
    )
    for language, hours, minutes in (
        ("en", "hrs?|hours?", "mins?|minutes?"),
        ("de", "Std|Stunden?", "Min|Minuten?"),
    )
}
# "a trip of 2:43 h", "2:43 Std.": hours and minutes (#3043). "h" and "hours" stand after a time of
# day too ("at 14:30 hours", "Startzeit 14:30 h"), so they need a word that tells a span of time
_HOURS = {
    "en": re.compile(
        r"(?<![\w.,:/\u2013-])(?P<h>\d{1,2}):(?P<m>[0-5]\d)\s?(?:h|hrs?|hours?)(?!\w|/)"
    ),
    "de": re.compile(
        r"(?<![\w.,:/\u2013-])(?P<h>\d{1,2}):(?P<m>[0-5]\d)\s?"
        r"(?:h|(?P<sure>Stunden?|Std(?:\.(?=\s[a-z\u00e4\u00f6\u00fc]|[,;)]))?))(?!\w|/)"
    ),
}
# "2:15 bis 3:30 Std.": the unit after the second is the first's too (#3091)
_HOURS_RANGE = {
    "en": re.compile(
        r"(?<![\w.,:/\u2013-])(?P<h>\d{1,2}):(?P<m>[0-5]\d)(?P<join>\s?[\u2013-]\s?|\s(?:to|and|or)\s)"
        r"(?P<h2>\d{1,2}):(?P<m2>[0-5]\d)\s?(?:h|hrs?|hours?)(?!\w|/)"
    ),
    "de": re.compile(
        r"(?<![\w.,:/\u2013-])(?P<h>\d{1,2}):(?P<m>[0-5]\d)(?P<join>\s?[\u2013-]\s?|\s(?:bis|und|oder)\s)"
        r"(?P<h2>\d{1,2}):(?P<m2>[0-5]\d)\s?"
        r"(?:h|(?P<sure>Stunden?|Std(?:\.(?=\s[a-z\u00e4\u00f6\u00fc]|[,;)]))?))(?!\w|/)"
    ),
}
_FROM_A_TIME = re.compile(r"\b(?:at|from|between|um|ab|von|zwischen)\s\Z", re.IGNORECASE)
_SPAN_BEFORE = {
    "en": re.compile(
        r"\b(?:in|within|for|of|another|took|takes?|taking|last(?:s|ed|ing)?|duration"
        r"|(?:travel|running|flight|driving|total|operating|operation|incubation)\stime)(?!\w)"
        r"[^.;:!?(\d]{0,30}:?\s\Z"
    ),
    "de": re.compile(
        r"(?:\b(?:in|binnen|innerhalb\svon|brauchte?n?|ben\u00f6tigte?n?|dauer\w*)"
        r"|(?:Fahr|Flug|Lauf|Reise|Geh|Gesamt|Spiel|Best|Sieger|Betriebs|OP-)[Zz]eit|\w*[Dd]auer"
        r"|\bGz\.)(?!\w)[^.;:!?(\d]{0,30}:?\s\Z"
    ),
}
_AT_A_TIME = re.compile(
    r"\b(?:at|from|until|till|to|since|before|by|between|and|um|ab|gegen|bis|seit|vor|und)\s\Z",
    re.IGNORECASE,
)
_TO_A_TIME = re.compile(r"\s?(?:[\u2013-]|(?:bis|to|until)\s)")


# "12h 29m 06.7s", "2h 5m": beside hours or seconds an "m" is minutes, no metres (#3047)
_CLOCKWORK = re.compile(
    r"(?<![\w.,:/])(?:(?P<hours>\d{1,2})(?P<h>[ \u00a0]?h)[ \u00a0]?)?"
    r"(?P<minutes>[0-5]?\d)(?P<m>[ \u00a0]?m)"
    r"(?:[ \u00a0]?(?P<seconds>[0-5]?\d(?:[.,]\d+)?)(?P<s>[ \u00a0]?s))?"
    r"(?![\w/^\u00b2\u00b3\u207b])"
)


def _clockwork(text: str, language: str) -> Iterator[Candidate]:
    for match in _CLOCKWORK.finditer(text):
        spaced = any(not match[part].isalpha() for part in "hms" if match[part])
        if match["hours"] is None and (match["seconds"] is None or spaced):
            continue  # "5 m 3 s" may be a length and a time
        if match["seconds"] is None and spaced:
            continue  # "after 2 h 5 m of the pipe"
        parts = zip("hms", ("hours", "minutes", "seconds"), _RUNNING_WORDS[language], strict=True)
        for letter, number, (one, many) in parts:
            if match[number] is not None:
                start, end = match.span(letter)
                said = f" {one if match[number] in ('1', '01') else many}"
                gap = " " if text[end : end + 1].isdigit() else ""
                yield Candidate(
                    start, end, said + gap, f'"{match[letter].strip()}" read as "{said[1:]}"'
                )


def _hours_and_minutes(text: str, language: str) -> Iterator[Candidate]:
    for match in _HOURS[language].finditer(text):
        before = text[max(0, match.start() - 60) : match.start()]
        sure = match.groupdict().get("sure") is not None
        if _AT_A_TIME.search(before) or _TO_A_TIME.match(text, match.end()):
            continue  # "at 14:30 hours", "von 8:00 h bis 17:00 h"
        if sure or _SPAN_BEFORE[language].search(before):
            yield from _duration(match, (match["h"], match["m"], None), language)


_RUN_BEFORE = re.compile(
    r"(?<![\w.,:/\u2013-])(?P<m>\d{1,3}):(?P<s>[0-5]\d)(?=\s(?:to|and|or|bis|und|oder|auf)\s\Z)"
)
_RUNNING_WORDS = {
    "en": (("hour", "hours"), ("minute", "minutes"), ("second", "seconds")),
    "de": (("Stunde", "Stunden"), ("Minute", "Minuten"), ("Sekunde", "Sekunden")),
}


# "ran the mile in 3:59.4": a race time, told by its verb or noun; "a ratio of 1:12.5" is none
# (#2884). The seconds are left, so a second run finds the same number
_RACE_WORDS = (
    r"\b(?:[Rr]an|[Rr]uns?|won|wins|finish\w*|clocked|swam|rowed|skated|cycled|(?:[Bb]est|[Rr]ecord|[Rr]ace|[Ll]ap)"
    r"\stimes?|[Rr]ecord|miles?|marathon|lief|l\u00e4uft|gewann|siegte|schwamm|(?:Best|Sieger|Lauf|Renn)?[Zz]eit"
    r"|(?:Welt|Landes)?[Rr]ekord|Meile|Marathon)(?!\w)"
)
_RACE = re.compile(
    rf"{_RACE_WORDS}[^.;:!?]{{0,50}}(?<!\w)"
    r"(?P<m>\d{1,2})(?P<colon>:)(?P<s>[0-5]\d)[.,](?P<rest>\d{1,2})(?![\w:/]|[.,]\d|\s?(?:h|s)(?!\w))"
    r"(?P<unit>\s?min(?!\w))?"
)


# "ran the mile in 4:35", "the video lasts 4:35": minutes and seconds, no ratio (#2939)
_RACE_IN = re.compile(
    rf"(?:{_RACE_WORDS}[^.;:!?]{{0,50}}\bin|\b(?:lasts?|lasted|took|takes|dauerte?n?|dauert))\s"
    r"(?P<time>(?:(?P<h>\d{1,2}):(?P<hm>[0-5]\d):(?P<hs>[0-5]\d)|(?P<m>\d{1,2}):(?P<s>[0-5]\d)))"
    r"(?![\w:/]|[.,]\d|\s?(?:min|h|s|hrs?|hours?|minutes?|Uhr|Std|Stunden?|Min|Minuten?|[ap]\.?m)(?!\w))"
)


# "a pace of 2:53/km": minutes and seconds for each kilometre (#2975)
_PACE = re.compile(
    r"(?<![\w.,:/\u2013-])(?P<m>\d{1,2}):(?P<s>[0-5]\d)\s?/\s?(?:(?P<km>km)|mi(?:le)?)(?!\w|[/\u00b2\u00b3^])"
)
_PACE_PER = {
    "en": ("per kilometre", "per mile"),
    "de": ("pro Kilometer", "pro Meile"),
}


def _paces(text: str, language: str) -> Iterator[Candidate]:
    for match in _PACE.finditer(text):
        per = _PACE_PER[language][0 if match["km"] else 1]
        said = " ".join(
            read.replacement for read in _duration(match, (None, match["m"], match["s"]), language)
        )
        if said:
            yield Candidate(*match.span(), f"{said} {per}", "a pace")


def _race_times(text: str, language: str) -> Iterator[Candidate]:
    for match in _RACE.finditer(text):
        one, many = _RUNNING_WORDS[language][1]
        said = one if match["m"] == "1" else many
        end = match.end("colon")
        if match["unit"]:  # "in 3:38,2 min" (#3107)
            yield Candidate(
                *match.span("unit"), f" {_RUNNING_WORDS[language][2][1]}", "a race time"
            )
        if match["s"][0] == "0" or (
            match["unit"] and language == "de"
        ):  # "1:01.25" is "1 minute 1.25"
            end += match["s"][0] == "0"
            if language == "de":  # which no other rule reads right after the colon
                seconds = f"{int(match['s'])} Komma {' '.join(match['rest'])}"
                end, said = match.end("rest"), f"{said} {seconds}"
        after = "" if end == match.end("rest") else " "
        yield Candidate(match.start("colon"), end, f" {said}{after}", "a race time")
    yield from _paces(text, language)
    for match in _RACE_IN.finditer(text):
        parts = (match["h"], match["hm"] or match["m"], match["hs"] or match["s"])
        for read in _duration(match, parts, language):
            yield Candidate(*match.span("time"), read.replacement, "a race time")


def running_times(text: str, language: str) -> Iterator[Candidate]:
    """The durations of `text` with their hours, minutes and seconds named, one before "to" or
    "and" too: "from 2:30 to 3:45 min"."""
    ranges = list(_ranges_of_hours(text, language))
    yield from ranges
    for read in _single_times(text, language):
        if not any(read.start < whole.end and whole.start < read.end for whole in ranges):
            yield read


# a scale or a dilution by a power of ten: "1:10\u2076", "1:10^4" (#3092)
_SCALE_OF_TEN = re.compile(
    r"(?:(?<![\w.,:/^\u2212-])|(?<=[\u2070\u00b9\u00b2\u00b3\u2074-\u2079]-))1:10(?:(?P<raised>[\u2070\u00b9\u00b2\u00b3\u2074-\u2079]{1,2})"
    r"|\^(?:\{(?P<braced>\d{1,2})\}|(?P<bare>\d{1,2})))(?![\w\u207a\u207b^:/]|[.,]\d)"
)
_A_DASH = re.compile(r"\s?[\u2013-]\s?")
_SCALE_AFTER = re.compile(r"1:10[\u2070\u00b9\u00b2\u00b3\u2074-\u2079^]")
_RAISED_DIGITS = str.maketrans(
    "\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079", "0123456789"
)


def scales_of_ten(text: str, language: str) -> Iterator[Candidate]:
    said = "1 zu 10 hoch" if language == "de" else "1 to 10 to the power of"
    for match in _SCALE_OF_TEN.finditer(text):
        raised = match["raised"] or match["braced"] or match["bare"]
        words = f"{said} {raised.translate(_RAISED_DIGITS)}"
        yield Candidate(*match.span(), words, f'"{match[0]}" read as "{words}"')
        dash = _A_DASH.match(text, match.end())
        if dash is not None and _SCALE_AFTER.match(text, dash.end()):
            to = " bis " if language == "de" else " to "
            yield Candidate(*dash.span(), to, f'"{dash[0]}" read as "{to.strip()}"')


def _ranges_of_hours(text: str, language: str) -> Iterator[Candidate]:
    to = {"en": " to ", "de": " bis "}[language]
    for match in _HOURS_RANGE[language].finditer(text):
        before = text[max(0, match.start() - 60) : match.start()]
        sure = match.groupdict().get("sure") is not None and not _FROM_A_TIME.search(before)
        if not sure and not _SPAN_BEFORE[language].search(before):
            continue  # "\u00f6ffnet von 8:00 bis 17:00 h"
        said = [
            next((read.replacement for read in _duration(match, (h, m, None), language)), "")
            for h, m in ((match["h"], match["m"]), (match["h2"], match["m2"]))
        ]
        if all(said):
            joint = match["join"] if match["join"].strip().isalpha() else to
            words = joint.join(said)
            yield Candidate(*match.span(), words, f'"{match[0]}" read as "{words}"')


def _single_times(text: str, language: str) -> Iterator[Candidate]:
    yield from _race_times(text, language)
    yield from _hours_and_minutes(text, language)
    yield from _clockwork(text, language)
    for match in _RUNNING[language].finditer(text):
        first = None
        if match["h"] is None:
            first = _RUN_BEFORE.search(text, max(0, match.start() - 16), match.start())
        if first is not None:
            yield from _duration(first, (None, first["m"], first["s"]), language)
        parts = (match["h"], match["hm"] or match["m"], match["hs"] or match["s"])
        yield from _duration(match, parts, language)


def _duration(
    match: re.Match[str], parts: tuple[str | None, ...], language: str
) -> Iterator[Candidate]:
    said = " ".join(
        f"{int(part)} {one if int(part) == 1 else many}"
        for part, (one, many) in zip(parts, _RUNNING_WORDS[language], strict=True)
        if part and int(part)
    )
    if said:
        yield Candidate(*match.span(), said, f'duration "{match[0]}" read as "{said}"')


def _points(match: re.Match[str], said: str) -> Iterator[Candidate]:
    for dot in re.finditer(r"\.", match["n"]):
        at = match.start("n") + dot.start()
        yield Candidate(at, at + 1, f" {said} ", f'"." in "{match["n"]}" read as "{said}"')


def _read(
    match: re.Match[str], sign: str, said: str, after: str = "", before: str = " "
) -> Candidate:
    reason = f'"{match[sign].strip()}" read as "{said}"'
    return Candidate(*match.span(sign), f"{before}{said}{after}", reason)
