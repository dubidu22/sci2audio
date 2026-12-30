# (primes, degree signs and dashes are what these rules are about)
"""Short forms of patents, company reports, catalogues, field notes, unit histories, course pages,
directions and housing adverts (#3053): "U.S. Pat. No. 5,123,456", "1.2m shares", "7th Inf. Regt.",
"3 bd/2 ba"; German "nach Anspr. 3", "28 Tg.", "950 € KM". Each is read only where the words or
numbers beside it settle it: "m." is "married" only after a life's dates, and "KM" is "Kaltmiete"
only in a text that lets a home."""

from __future__ import annotations

import re
from bisect import bisect_left
from collections.abc import Iterator

from sci2audio.textprep.notation import Candidate

Rule = tuple[re.Pattern[str], str]

_GOES_ON = r"(?=\s[a-zäöüß(\d=]|[,;:)/])"
_ENDS = r"(?=\.(?:\s*\Z|\s+[A-ZÄÖÜ]|\s\[\d))"


def _shortened(before: str, short: str, words: str, after: str = _GOES_ON) -> Iterator[Rule]:
    """A short form with its full stop inside a sentence, and without it where one ends."""
    yield re.compile(rf"{before}(?P<short>{short}\.){after}"), words
    yield re.compile(rf"{before}(?P<short>{short}){_ENDS}"), words


_FREE = r"(?<![\w.-])"
_ORDINAL = r"\d(?:st|nd|rd|th)\s"
_ARMS = (
    *(("Inf", "Infantry"), ("Cav", "Cavalry"), ("Armd", "Armored"), ("Abn", "Airborne")),
    *(("Arty", "Artillery"), ("Engr", "Engineer")),
)
_BODIES = (
    *(("Regt", "Regiment"), ("Div", "Division"), ("Bn", "Battalion"), ("Bde", "Brigade")),
    ("Brig", "Brigade"),
)
_COUNTED = (
    r"(?:shares|people|users|customers|barrels|visitors|viewers|subscribers|households|jobs|homes"
    r"|passengers|downloads|copies|votes|members|workers|residents|inhabitants|vehicles|patients"
    r"|refugees|tourists|students|records|parameters)"
)
_AIRSPEED = r"(?:[KIGTC]AS|KIAS|KTAS|GS|airspeed|groundspeed)"
_DOSE = r"\d\s?(?:mg|g|mcg|\u00b5g|\u03bcg|IU|units?|mL|ml|tabs?|caps?)"
_QUAKE = r"(?:(?:earth)?quakes?|(?:main|after|fore)shocks?|events?|tremors?)(?!\w)"
_WINDS = {
    **{"NE": "northeast", "NW": "northwest", "SE": "southeast", "SW": "southwest"},
    **{"N": "north", "S": "south", "E": "east", "W": "west"},
}

ENGLISH: tuple[Rule, ...] = (
    (re.compile(r"\bU\.\s?S\.\s(?P<short>Pat\.\sNo\.)(?=\s?\d)"), "Patent number"),
    (re.compile(rf"\d(?P<short>m)(?=\s(?:new\s)?{_COUNTED}(?!\w))"), " million"),
    # ages before the present count down
    (
        re.compile(
            r"(?<![\w.,/-])\d+(?:\.\d+)?(?P<short>-)"
            r"(?=\d+(?:\.\d+)?\s(?:Ma|Ga|ka|BP)(?!\w))"
        ),
        " to ",
    ),
    (
        re.compile(rf"\b[Aa](?P<short>n?\sM[wL]?\s?)(?=\d\.\d\s{_QUAKE})"),
        " magnitude ",
    ),
    (re.compile(r"\d\s?%(?P<short>/yr)(?!\w)"), " per year"),
    (
        re.compile(r"(?<![\w.])(?<!\b[Aa]n\s)(?P<short>M[wL]?\s?)(?=\d\.\d\s" + _QUAKE + ")"),
        "magnitude ",
    ),
    *(
        rule
        for start in "NS"
        for end in "EW"
        for rule in (
            (
                re.compile(
                    rf"(?<![\w.])(?<!\u00b0)(?<!\u00b0\s)(?P<short>{start}\s?)"
                    rf"(?=\d{{1,2}}\s?\u00b0\s?{end}(?!\w))"
                ),
                f"{_WINDS[start]} ",
            ),
            (
                re.compile(
                    rf"(?<![\w.])(?<!\u00b0)(?<!\u00b0\s){start}\s?\d{{1,2}}"
                    rf"(?P<short>\s?\u00b0\s?{end})(?!\w)"
                ),
                f" degrees {_WINDS[end]}",
            ),
        )
    ),
    *(
        (
            re.compile(
                rf"\b[Dd]ip(?:s|ping)?\s(?:(?:of|at|about"
                rf"|to)\s)*\d{{1,2}}\s?\u00b0\s(?P<short>{wind})(?!\w)"
            ),
            words,
        )
        for wind, words in _WINDS.items()
    ),
    *(
        rule
        for arm, words in _ARMS
        for body, name in _BODIES
        for rule in _shortened(_ORDINAL, rf"{arm}\.\s{body}", f"{words} {name}")
    ),
    (re.compile(rf"\d\s(?P<short>kts?)(?=\s{_AIRSPEED}(?!\w))"), "knots"),
    (
        re.compile(r"\d\s(?P<short>kts?)(?=\s(?:(?:head|tail|cross)?winds?|gusts?)(?!\w))"),
        "knot",
    ),
    (re.compile(r"\d\s(?P<short>ft\s?[\u00b7\u22c5-]\s?lbf)(?!\w)"), "foot-pounds"),
    (
        re.compile(
            r"\d(?P<short>['\u2019\u2032])(?=\s(?:gain|climb|ascent|descent|drop|summit)\b)"
        ),
        " foot",
    ),
    (
        re.compile(r"(?<![\w.:-])\d{1,2}(?::\d\d)?(?P<short>-)(?=\d{1,2}:\d\d\s?[ap]\.?m)"),
        " to ",
    ),
    (
        re.compile(r"(?<![\w.:-])\d{1,2}:\d\d(?P<short>-)(?=\d{1,2}\s?[ap]\.?m)"),
        " to ",
    ),
    *_shortened(r"\b[Bb]y\s", "appt", "appointment"),
    (re.compile(rf"{_FREE}(?P<short>Rte?\.)(?=\s\d)"), "Route"),
    *_shortened(_FREE, "prereq", "prerequisite"),
    *_shortened(_FREE, "prereqs", "prerequisites"),
    (re.compile(rf"{_FREE}(?P<short>Prereqs?\.?)(?=:)"), "Prerequisites"),
    (re.compile(r"\((?!1\s)\d{1,2}\s(?P<short>cr\.)(?=[,;)])"), "credits"),
    (re.compile(r"\(1\s(?P<short>cr\.)(?=[,;)])"), "credit"),
    (re.compile(r"\b[Oo]ffice\s(?P<short>hrs\.?)(?=:|\s[a-z(])"), "hours"),
    (re.compile(r"(?<![\w.])[2-5]\d\d\s?\u00b0?F(?P<short>/)(?=\d{3}\s?\u00b0?C(?!\w))"), ", "),
    (re.compile(r"\b(?:at|to)\s[2-5]\d\d(?P<short>F)(?=/\d{3}C(?!\w))"), " degrees Fahrenheit"),
    (re.compile(r"\b(?:at|to)\s[2-5]\d\dF/\d{3}(?P<short>C)(?!\w)"), " degrees Celsius"),
    (re.compile(r"\b(?:at|to)\s[2-5]\d\d(?P<short>F)(?![\w/])"), " degrees Fahrenheit"),
    # the bands of Wi-Fi, no fractions
    (re.compile(r"(?<![\w.,/])2\.4(?P<short>/)(?=5\sGHz(?!\w))"), " and "),
    (re.compile(r"(?<![\w.,/])2\.4/5\s(?P<short>GHz)(?!\w)"), "gigahertz"),
    (re.compile(r"(?<![\w.,/])5(?P<short>/)(?=6\sGHz(?!\w))"), " and "),
    (re.compile(r"(?<![\w/])(?<!\d\s)(?P<short>w/)(?=\s(?:A/C|W/D|HVAC|DVD|TV|AC)(?!\w))"), "with"),
    *_shortened(r"\bplus\s", r"util(?:s|it)?", "utilities"),
    (re.compile(r"(?<![\w./])[2-9](?P<short>\s?(?:bd|br|BR|bdrm)/)(?=\d)"), " bedrooms, "),
    (re.compile(r"(?<![\w./])1(?P<short>\s?(?:bd|br|BR|bdrm)/)(?=\d)"), " bedroom, "),
    (
        re.compile(r"\s?(?:bd|br|BR|bdrm)/(?!1\s?b)\d(?:\.5)?(?P<short>\s?(?:ba|BA))(?!\w)"),
        " bathrooms",
    ),
    (re.compile(r"\s?(?:bd|br|BR|bdrm)/1(?P<short>\s?(?:ba|BA))(?!\w)"), " bathroom"),
    (re.compile(r"\d\s?%\s(?P<short>m\.\s?c\.)(?=\s[a-z(]|[,;)])"), "moisture content"),
    (re.compile(r"\d\s?%\s(?P<short>m\.\s?c)(?=\.(?:\s*\Z|\s[A-Z]))"), "moisture content"),
    (
        re.compile(r"(?<!\w)(?P<short>A&O\s?[x\u00d7]\s?)(?=[1-4](?!\w))"),
        "alert and oriented times ",
    ),
    (re.compile(rf"{_DOSE}\s(?P<short>po)(?=\s(?:qd|bid|tid|qid|prn|daily)(?!\w))"), "by mouth"),
    (
        re.compile(rf"{_DOSE}\s(?:(?:po|PO|iv|IV|qd|bid|tid|qid)\s){{0,2}}(?P<short>prn)(?!\w)"),
        "as needed",
    ),
    (
        re.compile(r"\d\s?%(?P<short>/)(?=(?:day|week|month|year|hour|decade|annum)(?!\w))"),
        " per ",
    ),
    (re.compile(r"\d\s(?P<short>mi\.\sRT)(?!\w)"), "miles round trip"),
    (
        re.compile(
            r"\bd\.\s[^.;()]{3,24}(?:\s[^.;()]{2,20})?\)[,;]?\s(?P<short>m\.\s)(?=[A-Z][a-z])"
        ),
        "married ",
    ),
)

CERTAIN_ENGLISH: tuple[Rule, ...] = (
    (re.compile(r"\bU\.\s?S\.\s(?P<short>Pat\.\sNos\.)(?=\s?\d)"), "Patent numbers"),
)

_ROAD = r"\b(?:(?:A|B|S|U|L)\s?\d+|Autobahn|Bundesstra\u00dfe|Zug|Linie\s\d+)(?!\w)[^.!?;]{0,40}\s"
_WENT = (
    r"\b(?:wander|reis|zog|zieht|ziehen|flog|flieg|fuhr|f\u00e4hrt|floh|flieh|ging|geh|kam|komm"
    r"|\u00fcbersiedel|verzog)\w*\s(?:[^.!?;\s]+\s){0,4}"
)
_SIDES = (
    *(("o", "r", "oben rechts"), ("o", "l", "oben links")),
    *(("u", "r", "unten rechts"), ("u", "l", "unten links")),
)
_MARKED = r"(?:sign|dat|bez|monogr|signiert|datiert|bezeichnet|monogrammiert)"
_SPORTS = r"\d+\s(?:Pkt\.|Punkten?|Reb\.|Rebounds)(?:,|\sund|\su\.)\s(?:und\s|u\.\s)?"

_NAME = r"[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df]{2}"

GERMAN: tuple[Rule, ...] = (
    (re.compile(rf"{_FREE}(?P<short>Anspr\.)(?=\s\d)"), "Anspruch"),
    (re.compile(rf"{_FREE}(?P<short>Gew\.)(?=\s(?:ca\.\s)?\d)"), "Gewicht"),
    (
        re.compile(rf"{_FREE}(?P<short>verh\.\s?m\.\s)(?={_NAME})"),
        "verheiratet mit ",
    ),
    (
        re.compile(rf"{_WENT}(?P<short>n\.\s)(?={_NAME})"),
        "nach ",
    ),
    (
        re.compile(
            r"\b(?:[Dd]as|[Dd]em|[Dd]es|[Ee]in)\s(?P<short>Kdo\.)(?=\s(?:der|des|\u00fcber)\s)"
        ),
        "Kommando",
    ),
    *_shortened(r"\b[Dd](?:er|ie)\s\d{1,2}\.\s", "Div", "Division"),
    (re.compile(rf"{_FREE}(?P<short>Rm\.)(?=\s\d)"), "Raum"),
    *_shortened(_FREE, r"o\.\s?n\.\s?V", "oder nach Vereinbarung"),
    (re.compile(rf"{_ROAD}(?P<short>Ri\.\s)(?={_NAME})"), "Richtung "),
    (
        re.compile(
            rf"{_FREE}(?P<short>Gz\.)(?=\s(?:ca\.\s)?\d{{1,2}}(?:[:,]\d+)?\s?(?:Std|h(?!\w)))"
        ),
        "Gehzeit",
    ),
    (
        re.compile(
            r"(?<!\bnach\s)(?<!\bin\s)(?<!\bmit\s)(?<!\bvon\s)(?<!\bseit\s)(?<![\d,.-])\d{2,3}\s(?P<short>Tg)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"
        ),
        "Tage",
    ),
    *_shortened(r"\d\s", "Reb", "Rebounds"),
    *_shortened(_SPORTS + r"(?!1\s)\d+\s", "Ass", "Assists"),
    (re.compile(r"\bSp?O[2\u2082]\s?:?\s?\d\d\s?%\s(?P<short>RL)(?!\w)"), "Raumluft"),
    *_shortened(r"\b(?:[Dd]ie|[Dd]er|[Ee]ine|[Ee]iner|[Jj]ede|[Dd]iese)\s", "Fdst", "Fundstelle"),
    *(
        (
            re.compile(rf"\d\s(?:km|m)\s(?P<short>{side}\.\sv\.\s)(?={_NAME})"),
            f"{said} von ",
        )
        for side, said in (
            *(("sw", "s\u00fcdwestlich"), ("nw", "nordwestlich")),
            *(("s\u00f6", "s\u00fcd\u00f6stlich"), ("n\u00f6", "nord\u00f6stlich")),
        )
    ),
    *_shortened(r"\d\.\s", "Hl?bbd", "Halbband"),
    *(
        (re.compile(rf"{_FREE}(?P<short>{town}\.)(?=\s(?:1[5-9]|20)\d\d(?!\d))"), name)
        for town, name in (
            *(
                ("Bln", "Berlin"),
                ("Lpz", "Leipzig"),
                ("Mchn", "M\u00fcnchen"),
                ("Stgt", "Stuttgart"),
            ),
            *(("Hbg", "Hamburg"), ("Ffm", "Frankfurt am Main"), ("Gtg", "G\u00f6ttingen")),
        )
    ),
    (re.compile(r"\bFax:?\s(?P<short>[-\u2013]\s?)(?=\d{1,4}(?![\d/-]))"), "Durchwahl "),
    (re.compile(r"(?<![\w./])\d(?:,\d)?-(?P<short>/)(?=\d(?:,\d)?-GHz-)"), " und "),
    (re.compile(r"(?<![\w./])\d(?:,\d)?-/\d(?:,\d)?-(?P<short>GHz)(?=-)"), "Gigahertz"),
)
_NOT_DATED = r"(?!\s(?:u\.|und)\sdat\.)"  # "sign. und dat." is read as one
CERTAIN_GERMAN: tuple[Rule, ...] = (
    *_shortened(r"(?<![\w.])[ou]\.\s?[rl]\.\s", "sign", "signiert", _NOT_DATED + _GOES_ON),
    *(
        rule
        for before, short, words in (
            (_FREE, r"d\.\sAkad\.\sd\.\sWiss", "der Akademie der Wissenschaften"),
            (r"\b[Dd](?:er|ie)\s", r"Akad\.\sd\.\sWiss", "Akademie der Wissenschaften"),
        )
        for rule in _shortened(before, short, words)
    ),
    *(
        (re.compile(rf"{_FREE}(?P<short>{a}\.\s?{b}\.)(?=\s{_MARKED}(?:\.|\s|,))"), words)
        for a, b, words in _SIDES
    ),
    (
        re.compile(
            rf"{_FREE}(?P<short>Anm\.)(?=\s(?:bis\s(?:zum\s)?\d\d?\.|erforderlich|erw\u00fcnscht"
            rf"|erbeten|notwendig|online|per\s))"
        ),
        "Anmeldung",
    ),
)

# a home to let: "KM", "NK" and "MM" mean other things elsewhere
_HOME = re.compile(
    r"\b(?:Whg\.?|\w*[Ww]ohnung|Zi\.|\w*[Zz]immer|Kaltmiete|Warmmiete|Kaution|Miete)(?!\w)"
    # "KM 850 \u20ac, NK 150 \u20ac" (#3113)
    r"|(?<![\w-])KM\s\d[\d.,]*\s?(?:\u20ac|Euro),?\s(?:\+\s)?NK(?!\w)"
    r"|\d\sMM\sKt(?!\w)"
)
_RENT = re.compile(
    r"(?:\u20ac|\bEuro|\bEUR)\s(?:KM|WM)(?!\w)|\bNK(?!\w)|\bKaution\b|\bEBK\b"
    r"|\bMiete\sbetr\u00e4gt\b"
)
_RENT_AHEAD = r"(?=:?\s\d[\d.,]*\s?(?:\u20ac|Euro|EUR)(?!\w))"
HOMES: tuple[Rule, ...] = (
    (re.compile(rf"(?<![\w-])(?P<short>KM){_RENT_AHEAD}"), "Kaltmiete"),
    (re.compile(rf"(?<![\w-])(?P<short>WM){_RENT_AHEAD}"), "Warmmiete"),
    (re.compile(r"(?:\u20ac|\bEuro|\bEUR)\s(?P<short>KM)(?!\w)"), "Kaltmiete"),
    (re.compile(r"(?:\u20ac|\bEuro|\bEUR)\s(?P<short>WM)(?!\w)"), "Warmmiete"),
    (re.compile(r"(?<![\w-])(?P<short>EBK)(?![\w-])"), "Einbauk\u00fcche"),
    (re.compile(r"(?<![\w-])(?P<short>NK)(?![\w-])"), "Nebenkosten"),
    (
        re.compile(
            r"(?<![\w,.])(?!1\s)\d\s(?P<short>MM)(?!\w|\s(?:dick|breit|lang|hoch|tief|stark))"
        ),
        "Monatsmieten",
    ),
    *_shortened(_FREE, "Blk", "Balkon"),
    (re.compile(r"(?<![\w-])(?P<short>KT)(?=:?\s\d)"), "Kaution"),
    (re.compile(rf"{_FREE}(?P<short>Stp\.)(?=\s\d|[,;)])"), "Stellplatz"),
)


def lets_a_home(text: str) -> bool:
    return _HOME.search(text) is not None and _RENT.search(text) is not None


_ROAD_AND_WAY = re.compile(
    r"\b(?:(?:[Rr]oute|Rte?\.?|[Hh]ighway|Hwy\.?|Interstate|[Ee]xit|US|SR)[ -]|I-)\d{1,3}\s"
    r"(?P<way>[NSEW])(?![\w\u00b0'\u2019-]|\.\w)"
)


_MILES_AND_WAY = re.compile(
    r"(?<![\w.,])(?P<n>\d{1,3}(?:\.\d+)?)\s(?P<short>mi\.?\s(?P<way>[NSEW]))(?=\s(?:on|of|along"
    r"|to|from)\s|\.(?:\s*\Z|\s+[A-Z]))"
)


def road_directions(text: str) -> Iterator[Candidate]:
    """The way of a road, "Route 9 N", which would be 9 newtons."""
    for match in _ROAD_AND_WAY.finditer(text):
        way, words = match["way"], _WINDS[match["way"]]
        yield Candidate(*match.span("way"), words, f'way of a road "{way}" read as "{words}"')
    for match in _MILES_AND_WAY.finditer(text):  # "go 0.5 mi. N on I-95" (#3074)
        words = f"{'mile' if match['n'] == '1' else 'miles'} {_WINDS[match['way']].lower()}"
        yield Candidate(*match.span("short"), words, f'"{match["short"]}" read as "{words}"')


# "ein 27\u2033 Monitor", "Laufr\u00e4der in 28\u2033", "ein 1/2\" Schlauch" (#3058): a
# training plan's "30\u2033 Pause" is seconds, so a thing measured in inches has to be named
_THING = (
    r"(?:Monitore?|Bildschirme?|Displays?|Fernseher|Laptops?|Notebooks?|Tablets?|MacBooks?"
    r"|iPads?|iMacs?|Panels?"
    r"|R[a\u00e4]d(?:er)?|Laufr[a\u00e4]d(?:er)?|Fahrr[a\u00e4]d(?:er)?|Felgen?|Reifen|Rahmen"
    r"|Schl[a\u00e4]uche?"
    r"|Rohre?n?|Gewinden?|Schrauben?|Bolzen|Muttern?|N[\u00fcu]sse?|Flansche?"
    r"|Kugelh[a\u00e4]hne?|Anschl[u\u00fc]sse?"
    r"|Schr[a\u00e4]nke?|Racks?|Festplatten?|Disketten?|Schallplatten?|Singles?|Wafer|Pfannen?"
    r"|Pizzen|Pizza"
    r"|Teleskope?|Refraktor|Okulare?|Bretter|Brett|Zolls?|Bildschirmdiagonale|Diagonale)(?!\w)"
)
_NAMED_THING = re.compile(rf"(?<![^\W\d]){_THING}")
_INCHES_DE = re.compile(
    r"(?<![\w.,'\u2019\u2032\u00b0/])(?<![\u2032'\u00b0]\s)(?:\d{1,2}\s)?"
    r"(?:\d{1,3}(?:[.,]\d+)?|\d/\d{1,2}|\d{0,2}[\u00bc-\u00be\u2150-\u215e])"
    r"(?P<sign>[\"\u2033\u201d])(?P<thing>"
    r"(?=(?:[ \u00a0]?[x\u00d7][ \u00a0]?\d{1,3}(?:,\d+)?[\"\u2033\u201d])?"
    rf"[ \u00a0](?:\w+e[rnms]?[ \u00a0])?{_THING}))?"
    r"(?![\w-])"
)


_BY_DE = re.compile(r"(?<=\d[\"\u2033\u201d][ \u00a0])(?P<by>x)(?=[ \u00a0]\d)")


def _quoted_from(text: str) -> tuple[list[int], list[int]]:
    """Where the quotation marks of `text` stand and how many are open after each. A plain one
    after a space opens; one more than are open is an inch sign or a stray mark."""
    places, still = [], []
    opened = 0
    for mark in re.finditer('["\u201e\u201c]', text):
        left = text[mark.start() - 1 : mark.start()]
        opens = mark[0] == "\u201e" or (mark[0] == '"' and (not left.strip() or left in "(["))
        opened = max(0, opened + (1 if opens else -1))
        places.append(mark.start())
        still.append(opened)
    return places, still


def inches_in_german(text: str) -> Iterator[tuple[int, int, str]]:
    """The inch signs of a German text that names a thing measured in inches. A plain quotation
    mark is one only right before that thing, with no quotation open."""
    if not any(sign in text for sign in '"\u2033\u201d') or not _NAMED_THING.search(text):
        return
    places, still = _quoted_from(text)
    for match in _INCHES_DE.finditer(text):
        before = bisect_left(places, match.start())
        if match["sign"] == "\u2033" or (
            match["thing"] is not None and not (before and still[before - 1])
        ):
            yield *match.span("sign"), " Zoll"
            if (by := _BY_DE.match(text, match.end() + 1)) is not None:
                yield *by.span("by"), "mal"
