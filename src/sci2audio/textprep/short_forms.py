"""Short forms that only their surroundings make certain (#2710): weekdays beside another
weekday, a date or "on" ("Mon. to Fri.", "Mo., 5.3., und Di."), and in English "w/o", "w/ noise",
"6 mos.", "3% p.a.", "(b. 1685, d. 1750)" and "the 20th c.". The full stop of an English
unit goes where the sentence goes on ("5 min. at 90 °C"): the voice would end it there.

Alone such a form stays as printed: "Sun" and "Sat" are words, "b. Smith" is a name. So does
"200 pts.", which may be points or patients."""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from functools import cache
from itertools import pairwise
from typing import NamedTuple

from sci2audio.textprep import (
    adverts,
    classics,
    daily_life,
    laboratories,
    lives,
    notices,
    paperwork,
    stitches,
    tongues,
)
from sci2audio.textprep.chemistry import sexes, spelled_formulas
from sci2audio.textprep.declension import declined
from sci2audio.textprep.fraction_units import IN_A_BOWL
from sci2audio.textprep.notation import plain_letters, roman_value
from sci2audio.textprep.printed_ways import printed_ways, without_spaces
from sci2audio.textprep.quantities_de import quantities_de
from sci2audio.textprep.typed_minus import typed_minus
from sci2audio.textprep.verses import verses
from sci2audio.textprep.wordlists import units

_DAYS = {
    "en": {
        **{"Mon": "Monday", "Tue": "Tuesday", "Tues": "Tuesday", "Wed": "Wednesday"},
        **{"Thu": "Thursday", "Thur": "Thursday", "Thurs": "Thursday", "Fri": "Friday"},
        **{"Sat": "Saturday", "Sun": "Sunday"},
    },
    "de": {
        **{"Mo": "Montag", "Di": "Dienstag", "Mi": "Mittwoch", "Do": "Donnerstag"},
        **{"Fr": "Freitag", "Sa": "Samstag", "So": "Sonntag"},
    },
}
_TO = {"en": " to ", "de": " bis "}
# the opening hours after a day: "Sa 9\u201313 h", "Sat 9-1" (#2882)
_AFTER_HOURS = re.compile(r"[.,;)]|\s*\Z|\s?[\[(]")
_OPEN = {
    "en": re.compile(
        r"\s\d{1,2}(?::\d\d)?(?:\s?[ap]m)?(?P<dash>-)\d{1,2}(?::\d\d)?(?:\s?[ap]m)?(?=[,;)]|\.?\s*\Z|\.\s|\s(?:and|or)\s|\s?[\[(]|\s(?:https?:|www\.))"
    ),
    "de": re.compile(
        r"\s\d{1,2}(?:[:.]\d\d)?\s?(?:[\u2013-]|bis)\s?\d{1,2}(?:[:.]\d\d)?\s?(?:h|Uhr)(?!\w)"
    ),
}
_AND = {"en": "to|and|or|through|until", "de": r"bis|und|oder|u\."}
# a date between two days of a list: "Mo., 5.3., und Di."
_DATE = {
    "en": r"\d{1,2}(?:/\d{1,2})?",
    "de": r"(?:[12]\d|3[01]|0?[1-9])\.\s?(?:1[0-2]|0?[1-9])\.(?:\d{4}|\d{2})?",
}
_BEFORE = {
    "en": re.compile(r"(?i:\b(?:on|every|each|until|by|next|last|this|from))\s\Z"),
    "de": re.compile(r"(?i:\b(?:am|jeden|bis|ab|vom|seit|nächsten|letzten|diesen))\s\Z"),
}
_DATE_AFTER = {
    "en": re.compile(r",?\s(?:\d{1,2}(?:st|nd|rd|th)?\s[A-Z][a-z]|[A-Z][a-z]{2,8}\.?\s\d)"),
    "de": re.compile(r",?\s(?:den\s)?(?:[12]\d|3[01]|0?[1-9])\.\s?(?:\d|[A-ZÄÖÜ][a-zä])"),
}


class ShortForm(NamedTuple):
    start: int
    end: int
    words: str


# (what is found, the words read for its group "short"); the group ends with the form's full stop
# what follows "2-3x" where it is "2 to 3 times"; "1-2x" alone may be algebra
_OFTEN = (
    r"(?=[ \u00a0](?:per|daily|weekly|monthly|a[ \u00a0](?:day|week|month|year)|higher|lower"
    r"|more|faster|larger|greater|smaller|slower|longer|gains?|increases?|decreases?|reductions?"
    r"|improvements?|speed-?ups?)(?!\w))"
)
_EACH = r"(?:hour|day|night|week|month|year)(?!\w)"
_A_PRICE = r"(?:[$\u00a3\u20ac]\d[\d,.]*|\d\s?\u20ac)"
_PAID_FOR = r"(?:user|seat|unit|device|copy|licen[cs]e|bag|box|ticket|class|session|core|GB|token)"
_JE = r"(?:Stunde|Tag|Nacht|Woche|Monat|Jahr)(?!\w)"
_ONE_SQUARE = {"ft": "foot", "m": "metre", "mi": "mile", "km": "kilometre", "yd": "yard"}
_COUNTS = ("two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "few", "several")
_SIGN_AND_NUMBER = r"(?:[<>]=|[<>\u2264\u2265\u2a7d\u2a7e~\u2248\u00b1\u2213])\s?\.?\d"
_AFTER_A_COUNT = "|".join(rf"(?<=\b(?i:{count})\s)" for count in _COUNTS)
# "aged 18+", "50+ countries": two digits or more, as "Ca2+" is a charge (#2862)
_AND_MORE = (
    re.compile(
        r"(?<![\w.,+/^-])\d[\d.,]*\d(?P<short>\+)(?=\s[^\W\d_]|\s[(°€$%]|[.,;:)](?!\d)|\s*\Z)"
    ),
    " plus",
)
# a leaf's front or back: "12r", "13v"
_LEAF = r"\d{1,3}[rv](?!\w)"
_PER_KILOGRAM_EN = r"(?:/kg|\bper\skilogram)\s"
_KEPT_EN = (
    r"(?:[Ss]tirred|[Ii]ncubated|[Kk]ept|[Ss]tored|[Hh]eld|[Dd]ried|[Ll]eft|[Cc]ooled|[Ww]armed"
    r"|[Tt]hawed|[Ff]ixed|[Ww]ashed|[Ss]haken|[Bb]locked|[Pp]erformed|[Ii]ncubation|[Ss]torage"
    r"|h|min|hours?|minutes?|overnight)"
)
_KEPT_DE = (
    r"(?:h|min|Std\.?|Stunden?|Minuten?|Tage?|Nacht|[Ll]agerung|[Ii]nkubation|Reaktion|R\u00fchren"
    r"|Trocknen|ger\u00fchrt|inkubiert|gelagert|getrocknet|aufbewahrt|abgek\u00fchlt)"
)
_DOSED = (
    r"(?<![\w.,])\d[\d.,]*\s?(?:m?g|[\u00b5\u03bcm]cg|[\u00b5\u03bc]g|mL|ml|IU|units?|tablets?)\s"
)
# a title before a name in running text; after a full stop or a capital it may be a journal's
# word: "Phys. Rev. Lett.", "Arch. Gen. Psychiatry" (#2928)
_TITLES = {
    "Pres": "President",
    "Gen": "General",
    "Sen": "Senator",
    "Gov": "Governor",
    "Rev": "Reverend",
    "Capt": "Captain",
    "Sgt": "Sergeant",
    "Col": "Colonel",
    "Lt": "Lieutenant",
    "Maj": "Major",
    "Adm": "Admiral",
}
# titles no journal's name has, so they are read after a full stop or a citation too (#2960)
_PLAIN_TITLES = {
    "Supt": "Superintendent",
    "Insp": "Inspector",
    "Det": "Detective",
    "Cpl": "Corporal",
    "Pvt": "Private",
    "Mme": "Madame",
    "Mlle": "Mademoiselle",
}
_TITLED = (
    r"(?:(?<=[a-z,;(\u2014\u201c]\s)|(?<=[(\u201c])|(?<![^\n])|(?<=\bLt\.\s)|(?<=\bMaj\.\s)"
    r"|(?<=\bLieutenant\s)|(?<=\bMajor\s))(?P<short>{title}\.\s)(?!(?:Col|Gen)\.\s(?![A-Z]))"
    r"(?=(?:Col\.\s|Gen\.\s)?(?:[A-Z]\.\s?){{0,2}}[A-Z][\w'\u2019-]*[a-z](?!\w)(?!\.\s?[A-Z\d]|\s\d))"
)
_PLAINLY_TITLED = (
    r"(?<![\w.])(?P<short>{title}\.\s)(?=(?:[A-Z]\.\s?){{0,2}}[A-Z][\w'\u2019-]*[a-z](?!\w))"
)
# a paragraph or an article a clause belongs to: "\u00a7 5 para. 2 cl. 1" (#2962)
_REFERRED = (
    r"(?:\u00a7|\b[Pp]ara(?:s?\.|graphs?)|\b[Aa]rt(?:s?\.|icles?)|\b[Ss]ec(?:\.|tions?)|\b[Ss]\."
    r"|\b[Ss]ched(?:ule|\.))\s[\w()]+,?\s"
)
# "B-flat min." (#2965)
_IN_A_KEY = r"(?<![\w-])[A-G](?:[- ](?:flat|sharp)|[\u266d\u266f#b])?\s"
# "1\u00bd tbsp", "1 1/2 tbsp", also as the number is read: "2 and a half", "eineinhalb" (#3103)
_MIXED = (
    r"(?:(?<![\w.,/])\d{1,2}\s?[\u00bc-\u00be\u2153\u2154]|(?<![\w.,/])\d{1,2}\s\d/\d"
    r"|\band\sa\s(?:half|quarter|third)|\w*einhalb)"
)
# "Quercus robur subsp. robur and var. alba" (#2965)
_BELOW_A_SPECIES = (
    r"\b[A-Z][a-z]+\.?\s[a-z]{3,}\s"
    r"(?:(?:subsp\.|ssp\.|subspecies|Subspezies)\s[a-z]+\s(?:(?:and|und)\s)?)?"
)
_TAKEN = r"(?=\s(?:[bt]\.i|q|p\.o|daily|twice|once|every))"
# what a cook measures by the cup and the spoon: "1 c. flour, 2 T. oil" (#2970)
# what a workshop names by its size: "a 1/2\" bolt", "the 5 in. pipe" (#2968)
_PARTS_BY_INCH = (
    r"(?:bolts?|screws?|pipes?|holes?|nails?|rods?|tubes?|plates?|drills?|screens?|displays?|gaps?"
    r"|boards?|tapes?|hoses?|wheels?|disks?|monitors?|fittings?|valves?)"
    r"(?!\w)"
)
# "the approx. date" is an adjective, "approx. 5 km" none
_APPROXIMATE = re.compile(
    r"(?<![\w.])(?P<short>[Aa]pprox\.)(?=\s(?:wt\.|dist\.|dates?|values?|sizes?|numbers?|costs?|times?|locations?"
    r"|positions?|ages?|lengths?|distances?|amounts?|solutions?|weights?|areas?|ranges?|durations?"
    r"|percentages?|ratios?|prices?|totals?|equivalents?|dimensions?|heights?|widths?|depths?)(?!\w))"
)
# an age in years before today, as geology and archaeology print it (#2923): "12.5 ka BP",
# "12,500 cal BP", "9500 14C yr BP". "BP" after a small number of years is blood pressure
_YEARS_BP = (
    r"(?:(?:\bk[ay]|\bkyrs?|\bM[ay]|\bMyrs?|\b14C|\u00b9\u2074C|\bcal\.?)"
    r"(?:\s(?:yrs?|years|a|cal\.?|BP))?"
    r"|(?<![\w.,])(?:\d{4,5}|\d{1,3}[,.\s]\d{3})(?:\s(?:yrs?|years|a|Jahre|J\.|14C|cal\.?|calibrated|kalibrierte)){0,2})\s"
)
_ERA = r"(?:BP|BCE?|AD|CE|[vn]\.\s?Chr\.|(?:vor|nach)\sChristus)(?!\w)"
_CALIBRATED = r"(?<![\w.])cal\.?(?=\s(?:(?:years|Jahre|J\.)\s)?" + _ERA + ")"
# "4500 cal yr BP": the units step leaves the "yr" after a "cal" that is no calorie
_CALIBRATED_YEARS = re.compile(r"(?<![\w.])(?P<short>cal\.?\s(?:a|yrs?))(?=\s" + _ERA + ")")
_CALIBRATED_THOUSANDS = re.compile(r"(?<![\w.])(?P<short>cal\.?\s(?:ka|kyrs?))(?=\s" + _ERA + ")")
_CARBON_YEARS = re.compile(r"(?<=\d\s14C\s)(?P<short>yrs?)(?=\sBP(?!\w))")

# "a 10 M\u2609 star", "12 M\u2609", "5 L\u2609" (#2939)
_SUN_BEFORE_A_STAR: dict[str, tuple[tuple[re.Pattern[str], str], ...]] = {
    "en": (
        (
            re.compile(
                r"(?<=\d)(?P<short>\s?M[\u2609\u2299])(?=\s(?:stars?|black\sholes?|progenitors?|companions?"
                r"|models?|clouds?|cores?|galax(?:y|ies)|remnants?)(?!\w))"
            ),
            " solar mass",
        ),
    ),
    "de": (),
}
_AFTER_MORE_THAN_ONE = r"(?<=[\d\u2070\u00b9\u00b2\u00b3\u2074-\u2079])(?<!(?<![\d.,])1)"
_SUN, _EARTH = r"[\u2609\u2299]", r"\u2295"
_SUNS = {
    language: (
        *_SUN_BEFORE_A_STAR[language],
        # "in units of M\u2609": the sign alone, as astronomers say it (#3088)
        (
            re.compile(rf"(?<![\w.,])(?<!\d\s)[MRL](?P<short>{_SUN})(?![\w(])"),
            " sun" if language == "en" else " Sonne",
        ),
        # "1 M\u2609 = 1.99 \u00d7 10\u00b3\u2070 kg", "5 M\u2295" (#3056)
        *(
            (re.compile(rf"(?<![\d.,])1(?P<short>\s?{letter}{body})(?!\w)"), f" {one}")
            for letter, body, one, _ in said
        ),
        *(
            (re.compile(rf"{_AFTER_MORE_THAN_ONE}(?P<short>\s?{letter}{body})(?!\w)"), f" {many}")
            for letter, body, _, many in said
        ),
    )
    for language, said in (
        (
            "en",
            (
                ("M", _SUN, "solar mass", "solar masses"),
                ("R", _SUN, "solar radius", "solar radii"),
                ("L", _SUN, "solar luminosity", "solar luminosities"),
                ("M", _EARTH, "Earth mass", "Earth masses"),
                ("R", _EARTH, "Earth radius", "Earth radii"),
            ),
        ),
        (
            "de",
            (
                ("M", _SUN, "Sonnenmasse", "Sonnenmassen"),
                ("R", _SUN, "Sonnenradius", "Sonnenradien"),
                ("L", _SUN, "Sonnenleuchtkraft", "Sonnenleuchtkr\u00e4fte"),
                ("M", _EARTH, "Erdmasse", "Erdmassen"),
                ("R", _EARTH, "Erdradius", "Erdradien"),
            ),
        ),
    )
}
# "the ratio of men : women was 2 : 1": each colon with spaces to the end of the sentence (#2939)
_RATIO_NAMED = {
    language: (
        re.compile(
            rf"\b(?:{names})\b.*?(?=(?<=[^\W\d]{{4}})[.;!?]\s+[A-Z\u00c4\u00d6\u00dc]|\n|\Z)"
        ),
        f" {said} ",
    )
    for language, names, said in (
        ("en", "[Rr]atios?", "to"),
        ("de", r"\w*[Vv]erh\u00e4ltnis(?:se)?", "zu"),
    )
}
_SPACED_COLON = re.compile(r"(?<=\w)\s:\s(?=\w)")


# a unit that a word earlier in its sentence settles: knots of a wind, kilobases of a gene (#2944)
_SETTLED: dict[str, tuple[tuple[re.Pattern[str], re.Pattern[str], str], ...]] = {
    "en": (
        # "Mean age was 45.3 (SD 12.1) yr", "the drug was given to 12 pts." (#2947)
        (
            re.compile(r"\b(?:[Aa]ged?|[Aa]ges)(?!\w)[^;!?\n]{0,80}"),
            re.compile(r"(?<=\)\s)yrs?(?:\.(?=\s[a-z]|[,;)]))?(?!\w)"),
            "years",
        ),
        (
            re.compile(
                r"\b(?:[Dd]rugs?|[Dd]os(?:e|es|ed)|[Tt]reat\w*|[Rr]andomi[sz]ed|[Ee]nrolled|[Pp]lacebo)(?!\w)[^;!?\n]{0,80}"
            ),
            re.compile(r"(?<=\d\s)pts\.(?!\w)"),
            "patients",
        ),
        (
            re.compile(
                r"\b(?:[Ww]inds?|[Gg]usts?|[Ss]peeds?|[Ss]ailed|[Ss]teamed|[Cc]ruis\w+)(?!\w)[^;!?\n]{0,80}"
            ),
            re.compile(r"(?<=\d)\skts?(?![\w/])"),
            " knots",
        ),
        (
            re.compile(
                r"\b(?:[Gg]enes?|[Gg]enomes?|DNA|[Cc]hromosomes?|chr\.|[Pp]lasmids?|[Dd]eletions?|exons?"
                r"|introns?|locus|loci)(?!\w)[^;!?\n]{0,80}"
            ),
            re.compile(r"(?<=\d)\skb(?![\w/])"),
            " kilobases",
        ),
        (
            re.compile(
                r"\d\skb\s(?:band|fragment|insert|amplicon|product|region|deletion)s?(?!\w)"
            ),
            re.compile(r"(?<=\d)\skb(?=\s)"),
            "-kilobase",
        ),
    ),
    "de": (
        (re.compile(r"\bAlter(?!\w)[^;!?\n]{0,80}"), re.compile(r"(?<=\)\s)J\.(?!\w)"), "Jahre"),
        (
            re.compile(
                r"\b(?:[Ww]ind\w*|B\u00f6en?|[Ss]chiffe?|[Ff]ahrt|[Ff]\u00e4hrt|[Ll]\u00e4uft|[Tt]empo)(?!\w)"
                r"[^;!?\n]{0,80}"
            ),
            re.compile(r"(?<=\d)\skn(?![\w/])"),
            " Knoten",
        ),
    ),
}


def _settled_units(text: str, language: str) -> Iterator[ShortForm]:
    for near, unit, said in _SETTLED[language]:
        spans = {
            found.span()
            for place in near.finditer(text)
            for found in unit.finditer(text, *place.span())
        }
        yield from (ShortForm(*span, said) for span in sorted(spans))


def _spaced_ratios(text: str, language: str) -> Iterator[ShortForm]:
    if " : " not in text:
        return
    named, said = _RATIO_NAMED[language]
    for sentence in named.finditer(text):
        for colon in _SPACED_COLON.finditer(text, sentence.start(), sentence.end()):
            yield ShortForm(*colon.span(), said)


# "housed 5/cage", "20 g protein/day", "120 kg N/ha" (#2939)
_WEIGHED = r"\d[\d.,]*\s?(?:kg|g|mg|t|L|l|ml|mL|lbs?|Mg)\s"
_ELEMENT = r"(?:N|P|K|C|S|CO[2\u2082]|CH[4\u2084]|N[2\u2082]O|NO[3\u2083])"
_A_HECTARE = r"(?:/ha|\sha\s?(?:[-\u2212\u2013]1|\u207b\u00b9))(?!\w)"
_PER_ONE = {
    language: (
        (re.compile(rf"(?<![\w.,/^])\d{{1,3}}(?P<short>/)(?=(?:{ones})(?!\w))"), f" {per} "),
        (re.compile(rf"{_WEIGHED}(?:{noun}|{dry})(?P<short>/)(?=(?:{times})(?!\w))"), f" {per} "),
        (
            re.compile(rf"{_WEIGHED}{_ELEMENT}(?P<short>/ha)(?![\w/^-])"),
            f" {per} {hectare}",
        ),
        # "45 t C/ha", "120 Mg C ha-1", "6 L milk/d" (#2982)
        (
            re.compile(rf"(?<![\d.,])(?!1\s)\d[\d.,]*\s(?P<short>t)(?=\s{_ELEMENT}{_A_HECTARE})"),
            tonnes,
        ),
        (re.compile(rf"\d\s(?P<short>Mg)(?=\s{_ELEMENT}{_A_HECTARE})"), megagrams),
        (
            re.compile(
                rf"{_WEIGHED}{_ELEMENT}(?P<short>\sha\s?(?:[-\u2212\u2013]1|\u207b\u00b9))(?!\w)"
            ),
            f" {per} {hectare}",
        ),
        (re.compile(rf"{_WEIGHED}(?:{noun}|{dry})(?P<short>/d)(?![\w^/-]|\.\w)"), f" {per} {day}"),
    )
    for language, ones, times, noun, dry, per, day, hectare, tonnes, megagrams in (
        (
            "en",
            "cage|well|dish|plate|flask|vial|litter|nest",
            "day|week|month|year|person|capita|meal|animal|plant|cow",
            r"[a-z]{3,}",
            "DMI?",
            "per",
            "day",
            "hectare",
            "tonnes",
            "megagrams",
        ),
        (
            "de",
            "K\u00e4fig|Well|Schale|Platte|Kolben|Wurf|Nest",
            "Tag|Woche|Monat|Jahr|Person|Kopf|Mahlzeit|Tier|Pflanze|Kuh",
            r"[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df]{2,}",
            "TM|TS",
            "pro",
            "Tag",
            "Hektar",
            "Tonnen",
            "Megagramm",
        ),
    )
}

_CASES_DE = (
    ("Nom", "Nominativ "), ("Gen", "Genitiv "), ("Dat", "Dativ "), ("Akk", "Akkusativ "),
)  # fmt: skip
# "from Lat. amare": a language before a word of it, no "Lat. and long." or "Fr. Brown" (#2935)
_LANGUAGES = {"Lat": "Latin", "Gk": "Greek", "Ger": "German", "Fr": "French", "Skt": "Sanskrit"}
_A_WORD_OF_IT = (
    r"(?:(?<=[(,;=<]\s)|(?<=\()|(?<=\bfrom\s)|(?<=\bcf\.\s)|(?<=\bcompare\s)|(?<=\band\s))"
    r"(?P<short>{name}\.)(?=\s(?!(?:and|or|of|is|was|by|in|at|to|from|long|north|south)(?!\w))[a-z])"
)
_MONTHS_EN = (
    *(("Jan", "January"), ("Feb", "February"), ("Mar", "March"), ("Apr", "April"), ("Jun", "June")),
    *(("Jul", "July"), ("Aug", "August"), ("Sept?", "September"), ("Oct", "October")),
    *(("Nov", "November"), ("Dec", "December")),
)
_MONTHS_DE = (
    *(("Jan", "Januar"), ("Febr?", "Februar"), ("Apr", "April"), ("Jun", "Juni"), ("Jul", "Juli")),
    *(("Aug", "August"), ("Sept?", "September"), ("Okt", "Oktober"), ("Nov", "November")),
    ("Dez", "Dezember"),
)
_COMPASS_EN = (
    *(("N", "north"), ("S", "south"), ("E", "east"), ("W", "west")),
    *(("NE", "northeast"), ("NW", "northwest"), ("SE", "southeast"), ("SW", "southwest")),
    *(("NNE", "north-northeast"), ("NNW", "north-northwest"), ("SSE", "south-southeast")),
    *(("SSW", "south-southwest"), ("ENE", "east-northeast"), ("ESE", "east-southeast")),
    *(("WNW", "west-northwest"), ("WSW", "west-southwest")),
)
# more than one exercise: "Aufg. 3-5", "Aufg. 3 und 4" (#3028)
_MORE_OF_IT = r"(?:\s?[\u2013-]\s?\d|\s(?:und|u\.|bis)\s\d|,\s\d+[a-z]?(?:,|\s(?:und|u\.))\s\d)"


def _each_time(language: str) -> Iterator[tuple[re.Pattern[str], str]]:
    """ "3\u00d7/wk", "2x/d": the "\u00d7" is the units step's, the "x" none's (#3049)."""
    times, per, each = {
        "en": ("times", "per", {"d": "day", "wk": "week", "mo": "month", "yr": "year"}),
        "de": ("mal", "pro", {"d": "Tag", "Wo": "Woche"}),
    }[language]
    for short, period in each.items():
        end = rf"/{short}(?![\w/]|\.\s)" if short == "Wo" else rf"/{short}(?![\w/])"
        yield (
            re.compile(rf"(?:(?<=\d\u00d7)|(?<=\d[ \u00a0]\u00d7))(?P<short>{end})"),
            f"{per} {period}",
        )
        yield (
            re.compile(rf"(?<![\w.,/^])\d{{1,2}}(?P<short>[ \u00a0]?x{end})"),
            f" {times} {per} {period}",
        )


_ENGLISH: tuple[tuple[re.Pattern[str], str], ...] = (
    # data sheets, benchmarks and price lists (#3052)
    (re.compile(r"\d[kKM]?\s?(?P<short>reqs?/min)(?!\w)"), "requests per minute"),
    (re.compile(r"\d[kKM]?\s?(?P<short>reqs?/h)(?!\w)"), "requests per hour"),
    (re.compile(rf"{_A_PRICE}(?P<short>/)(?={_PAID_FOR}(?!\w))"), " per "),
    (re.compile(rf"{_A_PRICE}/{_PAID_FOR}(?P<short>/)(?={_EACH})"), " per "),
    (re.compile(r"\bby\s(?P<short>vol\.)(?=\s[a-z(]|[,;)])"), "volume"),
    (re.compile(r"\bby\s(?P<short>vol)(?=\.(?:\s*\Z|\s[A-Z]))"), "volume"),
    (re.compile(r"\bby\s(?P<short>wt\.)(?=\s[a-z(]|[,;)])"), "weight"),
    (re.compile(r"\bby\s(?P<short>wt)(?=\.(?:\s*\Z|\s[A-Z]))"), "weight"),
    (
        re.compile(
            r"\d(?P<short>\s?MP)(?=\s(?:main\s|front\s|rear\s|full-frame\s)?"
            r"(?:cameras?|sensors?|images?|photos?|stills?|resolution|files?)(?!\w))"
        ),
        " megapixel",
    ),
    # a whole number of them may be patients ("12 pts. were seen")
    (re.compile(r"\d\.\d+\s(?P<short>pts\.)(?=\s[a-z(]|[,;)])"), "points"),
    (re.compile(r"\d\.\d+\s(?P<short>pts)(?=\.(?:\s*\Z|\s[A-Z]))"), "points"),
    (re.compile(r"\(1\s(?P<short>in\.)(?=\))"), "inch"),
    (re.compile(r"\(\d+(?:\.\d+)?\s(?P<short>in\.)(?=\))"), "inches"),
    (re.compile(r"\bin\.\sto\s1\s(?P<short>in)(?=\.(?:\s*\Z|\s[A-Z]))"), "inch"),
    # a whole number may end its sentence with the word "in" ("He put 5 in. Pipes were laid.")
    (
        re.compile(
            r"(?:\bin\.\sto\s\d+|(?<![\w.,/-])\d{1,3}\.\d+)\s(?P<short>in)(?=\.(?:\s*\Z|\s[A-Z]))"
        ),
        "inches",
    ),
    (re.compile(r"(?<![\w.,/-])\d{1,3}(?:\.\d+)?\s(?P<short>in\.)(?=\sto\s\d)"), "inches"),
    # law, classics, linguistics and economics (#3049)
    (
        re.compile(
            r"\b(?:[Uu]nder|[Ii]n|[Bb]y|[Oo]f|[Ss]ee|[Ww]ith|[Tt]o|[Aa]nd)\s(?P<short>s\.?)"
            r"(?=\s\d+[A-Z]?(?:\(\d+\)|(?:\([a-z]\))?\sof\sthe\s(?:[A-Z]\w+\s){0,6}Act(?!\w)))"
        ),
        "section",
    ),
    (re.compile(r"(?<![\w.])(?P<short>reg\.)(?=\s\d)"), "regulation"),
    (re.compile(r"(?<![\w.])(?P<short>regs\.)(?=\s\d)"), "regulations"),
    (re.compile(r"\b\d{1,2}(?:th|st|nd|rd|d)\s(?P<short>Cir\.)(?=\s(?:1[89]|20)\d\d)"), "Circuit"),
    (re.compile(r"(?<=\bD\.C\.\s)(?P<short>Cir\.)(?=\s(?:1[89]|20)\d\d)"), "Circuit"),
    (re.compile(r"(?<=\d\s)(?P<short>n\.\s?)(?=\d{1,3}(?!\w|[.,]\d))"), "note "),
    (re.compile(r"(?<=\d\s)(?P<short>nn\.\s?)(?=\d{1,3}(?!\w|[.,]\d))"), "notes "),
    (re.compile(r"\((?P<short>l\.)(?=\s\d+[),;])"), "line"),
    # "210 ff." are folios; "4.70ff." with no author before it a decimal to a second run
    (re.compile(r"(?<![\w.,])\d{1,4}(?P<short>ff\.)(?![\w.])"), " and following"),
    (
        re.compile(rf"(?:{classics.places('en')})\s\d+\.\d{{1,4}}(?P<short>\s?ff\.)(?![\w.])"),
        " and following",
    ),
    (
        re.compile(
            r"(?<![\w.(])(?P<short>Ps)(?=\s\d{1,3}(?!\w|[:.]\d)"
            r"(?!\s(?:trials?|participants?|was|were|saw|did|had)))"
        ),
        "Psalm",
    ),
    (
        re.compile(r"(?<!\d\s)(?<![\w.])(?P<short>fl\.)(?=\s(?:ca?\.\s?)?\d{2,4}(?!\w|[.,]\d))"),
        "flourished",
    ),
    (re.compile(r"(?<![\w.])(?P<short>elev\.)(?=\s(?:ca?\.\s?|~)?\d)"), "elevation"),
    (re.compile(r"(?<![\w.])(?P<short>anom\.)(?=\s[+\u2212-]?\d)"), "anomaly"),
    (re.compile(r"(?<![\w.])(?P<short>idx\.)(?=\s[+\u2212-]?\d)"), "index"),
    (re.compile(r"[$\u00a3\u20ac]\d+(?:\.\d+)?\s(?P<short>est\.)(?!\s?[\dc])"), "estimated"),
    (re.compile(r"(?<![\w.])(?P<short>s\.e\.)(?=\s?(?:=\s?)?[.\d])"), "standard error"),
    *(
        # no "J. Eng. mech."
        (
            re.compile(
                rf"(?<![\w.])(?<![A-Z]\.\s)(?P<short>{short}\.)(?!\s(?:and|or)\s)(?=\s\*?[a-z\u00e0-\u024f])"
            ),
            name,
        )
        for short, name in (
            *(("Lat", "Latin"), ("Eng", "English"), ("Gk", "Greek"), ("Skt", "Sanskrit")),
            *(("Ger", "German"), ("Fr", "French")),
        )
    ),
    *_each_time("en"),
    # a mass in GeV/c\u00b2 (#3047)
    (re.compile(r"[kMGT]?eV(?P<short>/c)(?![\w\u00b2^])"), " per c"),
    (re.compile(r"[kMGT]?eV(?P<short>/c(?:\u00b2|\^2))(?!\w)"), " per c squared"),
    # "I\u00b2" within a sentence; "Phase I\u00b2 was" has a footnote
    (re.compile(r"[a-z,;:)]\sI(?P<short>\u00b2)(?=\s?[=<>\u2248\u2264\u2265])"), " squared"),
    (
        re.compile(
            r"(?:[,;:]|\b(?:and|the|but|that|where|und|das|dass|aber|wobei))\sI(?P<short>\u00b2)"
            r"(?=\s(?:was|is|statistics?|values?|war|ist|lag)(?!\w))"
        ),
        " squared",
    ),
    (re.compile(r"(?<!\w)k(?:cat|_cat)(?P<short>/)(?=K[mM](?!\w))"), " over "),
    # everyday texts: adverts, recipes, opening hours, forecasts (#3044)
    (
        re.compile(
            r"\b(?:[Aa]n?|[Tt]he|[Tt]his|[Tt]hat|[Ee]ach|[Ee]very|[Oo]ne)\s(?:\d+(?:\.\d+)?\s?[xX\u00d7]\s?){1,2}\d+(?:\.\d+)?\s"
            r"(?P<short>in\.)(?=\s(?!(?:long|wide|high|deep|tall|thick|across|and|or|in|on|by|is|was"
            r"|are|were|to|for|with|from|at|that|which|has|had|per)\b)[a-z]{3})"
        ),
        "inch",
    ),
    (
        re.compile(
            r"(?<![\d.,/\u2013-])1\s(?P<short>in\.)"
            r"(?=\s(?:long|wide|thick|tall|high|deep|across|in\sdiameter)(?!\w))"
        ),
        "inch",
    ),
    *(
        (re.compile(rf"\d\s?(?:hrs?|hours?)(?P<short>\.?/{short}\.?)(?!\w)"), f" per {word}")
        for short, word in (("wk", "week"), ("mo", "month"), ("yr", "year"))
    ),
    (re.compile(r"\d\s?hrs?(?P<short>\./)(?=(?:week|day|month|year)(?!\w))"), " per "),
    (re.compile(r"\d\+\s(?P<short>yrs?\.?)(?!\w)"), "years"),
    # ... a book's, while "rose 12 pp. in May" is percentage points
    (
        re.compile(
            r"(?:\b(?:has|have|had|runs?\sto|(?:book|volume|work|total)\sof|ed\.|edition|book|volume"
            r"|hardback|paperback)|[,;:+(.])"
            r"\s(?:(?:over|about|some)\s)?[1-9]\d{1,3}\s(?P<short>pp\.)(?=[,;:)]|\s\(|\s(?!to\b)[a-z]|\s*\Z)"
        ),
        "pages",
    ),
    (re.compile(r"(?:pp\.|pages|\bed\.|\d),\s(?P<short>hbk\.?)(?!\w)"), "hardback"),
    (re.compile(r"(?:pp\.|pages|\bed\.|\d),\s(?P<short>p(?:p?b|b)k\.?)(?!\w)"), "paperback"),
    (
        re.compile(
            r"(?<![\w.])(?P<short>b\.)(?=\s(?:1[5-9]|20)\d\d(?:,\s[A-Z]|\s(?:in|at|near)\s))"
        ),
        "born",
    ),
    *(
        (re.compile(rf"\b\d+\s(?P<short>{short}\.)(?=\s[a-z])"), word)
        for short, word in (
            ("lg", "large"),
            ("sm", "small"),
            ("doz", "dozen"),
            ("pkgs", "packages"),
        )
    ),
    (re.compile(r"(?<![\d.,/])1\s(?P<short>pkg\.)(?=\s[a-z(])"), "package"),
    (re.compile(r"\d\s(?P<short>pkg\.)(?=\s[a-z(])"), "packages"),
    (
        re.compile(
            r"(?<=\d)(?P<short>\"|\u2033|\u201d)(?=\sof\s(?:rain|snow|water|ice|sleet)(?!\w))"
        ),
        " inches",
    ),
    (
        re.compile(r"\bBP\s(?:(?:of|was|is|=)\s)?\d{2,3}(?P<short>/)(?=\d{2,3}(?![\d/]|\smm))"),
        " over ",
    ),
    *(
        (
            re.compile(
                rf"\b[Ww]inds?\s(?:from\s(?:the\s)?)?(?P<short>{sign})(?=\s(?:at|around|to|with|under|\d))"
            ),
            word,
        )
        for sign, word in (
            *(("N", "north"), ("S", "south"), ("E", "east"), ("W", "west")),
            *(("NE", "northeast"), ("NW", "northwest"), ("SE", "southeast"), ("SW", "southwest")),
        )
    ),
    # a day before its hours, "Sat 9\u20131", and before the holidays
    *(
        (
            re.compile(
                rf"(?<![\w.])(?P<short>{short}\.?)(?=:?\s\d{{1,2}}(?::\d\d)?\s?(?:[ap]\.?m\.?)?\s?(?:[\u2013-]|to\s)\s?\d"
                r"|\s(?:&|and)\s(?:public\s|bank\s|federal\s)?holidays?(?!\w))"
            ),
            word,
        )
        for short, word in (
            *(("Mon", "Monday"), ("Tues?", "Tuesday"), ("Weds?", "Wednesday")),
            *(
                ("Thu(?:rs?)?", "Thursday"),
                ("Fri", "Friday"),
                ("Sat", "Saturday"),
                ("Sun", "Sunday"),
            ),
        )
    ),
    # editions (#3029)
    (re.compile(r"\d(?:st|nd|rd|th)\s(?:rev\.\s)?(?P<short>ed\.)(?!\w)"), "edition"),
    (re.compile(r"\d(?:st|nd|rd|th)\s(?P<short>rev\.)(?=\sed\.)"), "revised"),
    (re.compile(r"\b[Rr]ev(?:\.|ised)\s(?P<short>ed\.)(?!\w)"), "edition"),
    (re.compile(r"\((?P<short>rev\.)(?=\s(?:&|and)\s(?:enl|exp|corr)\.)"), "revised"),
    (re.compile(r"\brev\.\s(?P<short>&)(?=\s(?:enl|exp|corr)\.)"), "and"),
    (re.compile(r"\brev\.\s(?:&|and)\s(?P<short>enl\.)(?!\w)"), "enlarged"),
    (re.compile(r"\brev\.\s(?:&|and)\s(?P<short>exp\.)(?!\w)"), "expanded"),
    (re.compile(r"\brev\.\s(?:&|and)\s(?P<short>corr\.)(?!\w)"), "corrected"),
    # screens, kitchens, homes and roads (#3028)
    *(
        (re.compile(rf"(?<![\w.])(?P<short>{short}\.?)(?=\s['\u2019]\d\d(?!\w))"), month)
        for short, month in _MONTHS_EN
    ),
    *(
        (
            re.compile(
                r"\d\s?(?:mi\.|mi|miles?|km|kilomet(?:er|re)s?|m|met(?:er|re)s?|yards|yd|ft|feet)"
                rf"\s(?P<short>{short})(?=\sof\s(?:the\s)?[A-Za-z])"
            ),
            said,
        )
        for short, said in _COMPASS_EN
    ),
    (
        re.compile(
            r"\d[\u00bc-\u00be]?\s?[\u00d7x]\s?\d{1,3}[\u00bc-\u00be]?\s(?P<short>in\.)"
            r"(?=\s[a-z(]|[,;:)])"
        ),
        "inches",
    ),
    (
        re.compile(rf"\d(?:\s\d/\d|[\u00bc-\u00be\u2150-\u215e])\s(?P<short>[cC]\.){IN_A_BOWL}"),
        "cups",
    ),
    *(
        (
            re.compile(
                r"(?:\b[tbq]\.\s?i\.\s?d\.|\bdaily|\b[ap]\.c\.|\btablets?|\bcapsules?|\bdoses?|\dmg|\smg)"
                rf",?\s(?:and\s)?(?P<short>{short})(?!\w)"
            ),
            said,
        )
        for short, said in (
            ("p\\.c\\.", "after meals"),
            ("a\\.c\\.", "before meals"),
            ("h\\.s\\.", "at bedtime"),
        )
    ),
    (re.compile(r"(?<=\d\s)(?P<short>bdrms\.)"), "bedrooms"),
    (re.compile(r"(?<=\d\s)(?P<short>bdrm\.)"), "bedroom"),
    (
        re.compile(
            r"(?<=\d\s)(?P<short>pt\.\s)(?=(?:type|fonts?|bold|italics?|letters|Garamond|Times|Arial"
            r"|Helvetica|Courier|Calibri|Palatino|Georgia|Verdana|Baskerville)(?!\w))"
        ),
        "point ",
    ),
    (re.compile(r"\b(?:1st|2nd|First|Second)\s(?P<short>Lt\.)(?=\s[a-z])"), "Lieutenant"),
    (re.compile(r"\b(?:1st|2nd|First|Second)\s(?P<short>Lt\.\s)(?=[A-Z])"), "Lieutenant "),
    (re.compile(r"(?<![\w.])(?<!\d\s)(?P<short>Ft\.\s)(?=[A-Z][a-z]{2})"), "Fort "),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Pt\.\s)(?=(?:Reyes|Pleasant|Barrow|Arena|Lobos|Loma|Roberts|Judith"
            r"|Pelee|Conception|Dume|Mugu|Sur|Lookout)(?!\w))"
        ),
        "Point ",
    ),
    # medicine, manuscripts and calendars (#3027)
    (re.compile(r"\b(?:[Ii]n|of)\s\d+/\d+\s(?P<short>pts)(?!\w)"), "patients"),
    (re.compile(r"\b[Tt]he\s(?P<short>(?:MS|ms)\.)(?=\s\((?:fols?|ff?|p|pp)\.)"), "manuscript"),
    (re.compile(r"\b1[4-9]\d\d\s\((?P<short>O\.\s?S\.)(?=[),;])"), "Old Style"),
    (re.compile(r"\b1[4-9]\d\d\s\((?P<short>N\.\s?S\.)(?=[),;])"), "New Style"),
    (re.compile(r"\d\s?[ck]?m\s(?P<short>b\.\s?s\.\s?f\.)(?!\w)"), "below the sea floor"),
    # law, finance and engineering (#3026)
    (re.compile(r"(?<![\w.])(?P<short>Pub\.\s?L\.)(?=\s(?:No\.\s)?\d{2,3}-\d)"), "Public Law"),
    (re.compile(r"(?<![\w.])(?P<short>P\.\s?L\.)(?=\s(?:No\.\s)?\d{2,3}-\d)"), "Public Law"),
    (
        re.compile(
            r"(?<!\bthis\s)(?<!\bthat\s)(?<!\bany\s)(?<!\beach\s)(?<!\bwhich\s)(?<!\bevery\s)(?<!\beither\s)"
            r"\b[Cc]ase\s(?P<short>no\.)(?=\s\d)"
        ),
        "number",
    ),
    (re.compile(r"\b[Cc]ases\s(?P<short>nos\.)(?=\s\d)"), "numbers"),
    (
        re.compile(r"(?<![\w.])(?P<short>App(?:l)?\.\s[Nn]os?\.)(?=\s\d+/\d\d)"),
        "Application number",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>Fed\.\s?R\.\s?Civ\.\s?P\.)(?=\s\d)"),
        "Federal Rule of Civil Procedure",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>Fed\.\s?R\.\s?Crim\.\s?P\.)(?=\s\d)"),
        "Federal Rule of Criminal Procedure",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>Fed\.\s?R\.\s?Evid\.)(?=\s\d)"),
        "Federal Rule of Evidence",
    ),
    (re.compile(r"\bC\.\s?F\.\s?R\.\s(?P<short>pt\.)(?=\s\d)"), "part"),
    (re.compile(r"\bC\.\s?F\.\s?R\.\s(?P<short>pts\.)(?=\s\d)"), "parts"),
    (
        re.compile(
            r"\b(?:[Ss]upra|[Ii]nfra|[Ii]bid\.,?|[Oo]p\.\s?cit\.,?)\s(?P<short>n\.)(?=\s\d)"
        ),
        "note",
    ),
    (
        re.compile(
            r"\b(?:by|gained|shed)\s\d[\d,]*(?:\.\d+)?\s(?P<short>pts)(?=[,;)]|\s[a-z]|\.(?:\s|\Z))"
        ),
        "points",
    ),
    (re.compile(r"[+\u2212-]\d+(?:\.\d+)?\s(?P<short>pts)(?!\w)"), "points"),
    (re.compile(r"\d\s?m{1,2}\s(?P<short>c/c)(?!\w)"), "centre to centre"),
    (re.compile(r"\d\s?mm\s(?P<short>\u00d8)(?![\w\d])"), "diameter"),
    (
        re.compile(r"(?<=\d)(?P<short>-ch)(?=\s(?:coil|array|head|receive|system|EEG|probe))"),
        "-channel",
    ),
    # shipping, music, crafts and history (#3024)
    (re.compile(r"(?<=\d\s)(?P<short>nmi)(?![\w/])"), "nautical miles"),
    (re.compile(r"(?<=\d\s)(?P<short>nmi/d(?:ay)?)(?!\w)"), "nautical miles per day"),
    (re.compile(r"(?<=\d)(?P<short>-nmi)(?=\s[a-z])"), " nautical mile"),
    (re.compile(r"(?<![\w.])(?P<short>Stn\.)(?=\s\d)"), "Station"),
    (re.compile(r"(?<![\w.])(?P<short>stn\.)(?=\s\d)"), "station"),
    (re.compile(r"(?<![\w.])(?P<short>Stns\.)(?=\s\d)"), "Stations"),
    (re.compile(r"(?<![\w.])(?P<short>stns\.)(?=\s\d)"), "stations"),
    (re.compile(r"(?<![\w.])(?P<short>bb\.)(?=\s\d{1,3}\s?[\u2013-]\s?\d)"), "bars"),
    (re.compile(r"(?<=\b[A-G])(?P<short>\u266f)(?=\w)"), " sharp "),
    (re.compile(r"(?<=\b[A-G])(?P<short>\u266f)(?!\w)"), " sharp"),
    (re.compile(r"(?<=\b[A-G])(?P<short>\u266d)(?=\w)"), " flat "),
    (re.compile(r"(?<=\b[A-G])(?P<short>\u266d)(?!\w)"), " flat"),
    (
        re.compile(
            r"(?<=\d\s)(?P<short>sts\.?)(?=[,;)]|\s(?:[\u00d7x=]|and|per|to|wide|on|over)(?!\w))"
        ),
        "stitches",
    ),
    (re.compile(r"(?<=\d(?:st|nd|rd|th)[\s-])(?P<short>c(?:ent)?\.)(?=\s?BCE(?!\w))"), "century"),
    # after a preposition or a verb: "a. 3 g, b. 4 g and c. 5 g" is a list
    (
        re.compile(
            r"(?:\b(?:of|at|to|from|is|was|were|by|for|some|over|with|lies|about|after)\s|[(\u2248~])(?P<short>c\.\s?)"
            r"(?=\d[\d,.]*\s?(?:\u00b0\s?[CF]|[km\u00b5\u03bc]?g|[kcm]?m[\u00b2\u00b3]?|[mM]?[lL]|ha|h|min|days|weeks|months|hours|minutes|ft|feet|miles?|acres|hectares|tonnes|tons|(?:kilo|centi|milli)?met(?:re|er)s)(?![\w/]))"
        ),
        "circa ",
    ),
    # climate, music, art and sport (#2988)
    (re.compile(r"(?:\A|[.!?]\s)(?P<short>Op\.)(?=\s?\d)"), "Opus"),
    (re.compile(r"(?<!\w)(?P<short>\u266a\s?=\s?)(?=\d)"), "eighth note equals "),
    (re.compile(r"(?<![\w.])(?P<short>rel\.)(?=\sto\s(?:\d|the\s))"), "relative"),
    (re.compile(r"(?<![\w.])(?P<short>pre-ind\.)(?=\s[a-z])"), "pre-industrial"),
    (
        re.compile(
            r"\b(?:[Ss]igned|dated|inscribed|inscr\.)(?:\s(?:and|&)\s\w+)?\s(?P<short>l\.\s?r\.)(?=\s[a-z(\d\u2669\u266a]|\s?\[[^\]]*\]\s?[a-z(\d,;\u2669\u266a]|[,;:)])"
        ),
        "lower right",
    ),
    (
        re.compile(
            r"\b(?:[Ss]igned|dated|inscribed|inscr\.)(?:\s(?:and|&)\s\w+)?\s(?P<short>l\.\s?r\.\s)(?=['\u2018\u201c])"
        ),
        "lower right ",
    ),
    (
        re.compile(
            r"\b(?:[Ss]igned|dated|inscribed|inscr\.)(?:\s(?:and|&)\s\w+)?\s(?P<short>l\.\s?r)(?=\.\s*(?:\[[^\]]*\]\s*)?(?:\Z|[A-Z]))"
        ),
        "lower right",
    ),
    (
        re.compile(
            r"\b(?:[Ss]igned|dated|inscribed|inscr\.)(?:\s(?:and|&)\s\w+)?\s(?P<short>l\.\s?l\.)(?=\s[a-z(\d\u2669\u266a]|\s?\[[^\]]*\]\s?[a-z(\d,;\u2669\u266a]|[,;:)])"
        ),
        "lower left",
    ),
    (
        re.compile(
            r"\b(?:[Ss]igned|dated|inscribed|inscr\.)(?:\s(?:and|&)\s\w+)?\s(?P<short>l\.\s?l\.\s)(?=['\u2018\u201c])"
        ),
        "lower left ",
    ),
    (
        re.compile(
            r"\b(?:[Ss]igned|dated|inscribed|inscr\.)(?:\s(?:and|&)\s\w+)?\s(?P<short>l\.\s?l)(?=\.\s*(?:\[[^\]]*\]\s*)?(?:\Z|[A-Z]))"
        ),
        "lower left",
    ),
    (
        re.compile(
            r"\b(?:[Ss]igned|dated|inscribed|inscr\.)(?:\s(?:and|&)\s\w+)?\s(?P<short>u\.\s?r\.)(?=\s[a-z(\d\u2669\u266a]|\s?\[[^\]]*\]\s?[a-z(\d,;\u2669\u266a]|[,;:)])"
        ),
        "upper right",
    ),
    (
        re.compile(
            r"\b(?:[Ss]igned|dated|inscribed|inscr\.)(?:\s(?:and|&)\s\w+)?\s(?P<short>u\.\s?r\.\s)(?=['\u2018\u201c])"
        ),
        "upper right ",
    ),
    (
        re.compile(
            r"\b(?:[Ss]igned|dated|inscribed|inscr\.)(?:\s(?:and|&)\s\w+)?\s(?P<short>u\.\s?r)(?=\.\s*(?:\[[^\]]*\]\s*)?(?:\Z|[A-Z]))"
        ),
        "upper right",
    ),
    (
        re.compile(
            r"\b(?:[Ss]igned|dated|inscribed|inscr\.)(?:\s(?:and|&)\s\w+)?\s(?P<short>u\.\s?l\.)(?=\s[a-z(\d\u2669\u266a]|\s?\[[^\]]*\]\s?[a-z(\d,;\u2669\u266a]|[,;:)])"
        ),
        "upper left",
    ),
    (
        re.compile(
            r"\b(?:[Ss]igned|dated|inscribed|inscr\.)(?:\s(?:and|&)\s\w+)?\s(?P<short>u\.\s?l\.\s)(?=['\u2018\u201c])"
        ),
        "upper left ",
    ),
    (
        re.compile(
            r"\b(?:[Ss]igned|dated|inscribed|inscr\.)(?:\s(?:and|&)\s\w+)?\s(?P<short>u\.\s?l)(?=\.\s*(?:\[[^\]]*\]\s*)?(?:\Z|[A-Z]))"
        ),
        "upper left",
    ),
    (re.compile(r"(?:[(,]\s?)(?P<short>b/w)(?=\s?[,;)])"), "black and white"),
    (
        re.compile(
            r"\b(?:[Aa]n?|[Tt]he|\d+|[Ii]n)\s(?P<short>b/w)(?=\s(?:films?|photos?|photographs?|photography|prints?|images?|movies?|pictures?|plates?|illustrations?|version|footage)(?!\w))"
        ),
        "black and white",
    ),
    (re.compile(r"\((?P<short>dir\.\s)(?=[A-Z]\.|[A-Z][a-z]+\s[A-Z])"), "directed by "),
    (re.compile(r"\((?P<short>dir\.)(?=\sby\s[A-Z])"), "directed"),
    (re.compile(r"(?<=\d\s)(?P<short>ff\.)(?=,\s\d+\s?[\u00d7x]\s?\d)"), "folios"),
    (
        re.compile(
            r"\b(?:scored|added|averaged|won\sby|lost\sby)\s\d+(?:\.\d+)?\s(?P<short>pts\.)(?=\s[a-z(\d\u2669\u266a]|\s?\[[^\]]*\]\s?[a-z(\d,;\u2669\u266a]|[,;:)])"
        ),
        "points",
    ),
    (
        re.compile(
            r"\b(?:scored|added|averaged|won\sby|lost\sby)\s\d+(?:\.\d+)?\s(?P<short>pts)(?=\.\s*(?:\[[^\]]*\]\s*)?(?:\Z|[A-Z]))"
        ),
        "points",
    ),
    (
        re.compile(
            r"(?<=\d\s)(?P<short>rebs\.)(?=\s[a-z(\d\u2669\u266a]|\s?\[[^\]]*\]\s?[a-z(\d,;\u2669\u266a]|[,;:)])"
        ),
        "rebounds",
    ),
    (re.compile(r"(?<=\d\s)(?P<short>rebs)(?=\.\s*(?:\[[^\]]*\]\s*)?(?:\Z|[A-Z]))"), "rebounds"),
    (
        re.compile(
            r"(?<=\d\s)(?P<short>asts\.)(?=\s[a-z(\d\u2669\u266a]|\s?\[[^\]]*\]\s?[a-z(\d,;\u2669\u266a]|[,;:)])"
        ),
        "assists",
    ),
    (re.compile(r"(?<=\d\s)(?P<short>asts)(?=\.\s*(?:\[[^\]]*\]\s*)?(?:\Z|[A-Z]))"), "assists"),
    (re.compile(r"(?<=\d\s)(?P<short>pts\.)(?=,\s\d+\s(?:reb|ast))"), "points"),
    (re.compile(r"(?<![\w/])(?<!\d\s)(?P<short>w/)(?=\s[+\u2212-]\d)"), "with"),
    (re.compile(r"(?<![\w.])(?P<short>Bft)(?=\s(?:\d|1[0-2])(?!\d))"), "Beaufort"),
    (re.compile(r"(?<=\d\s)(?P<short>Bft)(?!\w)"), "Beaufort"),
    (re.compile(r"(?<=\d)(?P<short>\s(?:E|en|En)%)(?!\w|\s?\[)"), " energy percent"),
    # studies, workshops and regiments (#2986)
    (re.compile(r"(?<!\w)(?P<short>Mage)(?=\s?[=(])"), "M age"),
    (re.compile(r"(?<!\w)(?P<short>SDage)(?=\s?[=(])"), "SD age"),
    (re.compile(r"(?<!\w)(?P<short>Mdnage)(?=\s?[=(])"), "Median age"),
    (re.compile(r"\d\s(?P<short>r/min)(?![\w/])"), "revolutions per minute"),
    (re.compile(r"\b(?:was|were)\s(?P<short>b\.)(?=\s(?:in\s)?1\d\d\d(?!\d))"), "born"),
    (
        re.compile(
            r"\b(?:b\.|born)\s(?:in\s)?1\d\d\d[^.;]{0,40}?(?:,|\sand)\s(?P<short>m\.)(?=\s(?:in\s)?1\d\d\d(?!\d))"
        ),
        "married",
    ),
    (
        re.compile(
            r"\b(?:b\.|born)\s(?:in\s)?1\d\d\d[^.;]{0,40}?(?:,\sm\.\s(?:in\s)?1\d\d\d[^.;]{0,40}?)?(?:,|\sand)\s(?P<short>d\.)(?=\s(?:in\s)?1\d\d\d(?!\d))"
        ),
        "died",
    ),
    (
        re.compile(
            r"\d(?:st|nd|rd|th)\s(?P<short>Bn\.?)(?=\s[a-z(\d]|\s?\[[^\]]*\]\s?[a-z(\d,;]|[,;)])"
        ),
        "Battalion",
    ),
    (
        re.compile(r"\d(?:st|nd|rd|th)\s(?P<short>Bn)(?=\.\s*(?:\[[^\]]*\]\s*)?(?:\Z|[A-Z]))"),
        "Battalion",
    ),
    (
        re.compile(
            r"\d(?:st|nd|rd|th)\s(?P<short>Regt\.?)(?=\s[a-z(\d]|\s?\[[^\]]*\]\s?[a-z(\d,;]|[,;)])"
        ),
        "Regiment",
    ),
    (
        re.compile(r"\d(?:st|nd|rd|th)\s(?P<short>Regt)(?=\.\s*(?:\[[^\]]*\]\s*)?(?:\Z|[A-Z]))"),
        "Regiment",
    ),
    (
        re.compile(
            r"\b(?:[Tt]he|[Hh]is|[Tt]heir|[Oo]ur|[Aa]|[Ee]ach)\s(?P<short>regt\.)(?=\s[a-z(]|[,;)])"
        ),
        "regiment",
    ),
    (re.compile(r"(?<![\w.])(?P<short>cols)(?=\s\d+\s?[\u2013-]\s?\d)"), "columns"),
    (re.compile(r"(?<![\w.])(?P<short>fos?\.)(?=\s\d{1,3}[rv]?\s?[\u2013-]\s?\d)"), "folios"),
    (re.compile(r"(?<![\w.])(?P<short>fo\.)(?=\s\d{1,3}[rv]?(?![\w\u2013-]))"), "folio"),
    (
        re.compile(
            r"\d\s(?:Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec)(?P<short>\.\sN\.\s?S\.)(?!\w)"
        ),
        " New Style",
    ),
    (
        re.compile(
            r"\d\s(?:Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec)(?P<short>\.\sO\.\s?S\.)(?!\w)"
        ),
        " Old Style",
    ),
    (
        re.compile(
            r"\d\s(?:January|February|March|April|May|June|July|August|September|October|November|December)\s(?P<short>N\.\s?S\.)(?!\w)"
        ),
        "New Style",
    ),
    (
        re.compile(
            r"\d\s(?:January|February|March|April|May|June|July|August|September|October|November|December)\s(?P<short>O\.\s?S\.)(?!\w)"
        ),
        "Old Style",
    ),
    (re.compile(r"\b1[5-9]\d\d\s\(?(?P<short>N\.\s?S\.)(?!\w)"), "New Style"),
    (re.compile(r"\b1[5-9]\d\d\s\(?(?P<short>O\.\s?S\.)(?!\w)"), "Old Style"),
    *((re.compile(_A_WORD_OF_IT.format(name=name)), said) for name, said in _LANGUAGES.items()),
    (
        re.compile(r"\b\d+(?:st|nd|rd|th|d)\s(?P<short>St\.)(?=\s[a-z]|,|\Z)"),
        "Street",
    ),  # "42nd St."
    # studies, regiments, kitchens and farms (#2939)
    (re.compile(r"(?:(?<=\bperson-)|(?<=\bpatient-))(?P<short>yrs\.?)(?!\w)"), "years"),
    (re.compile(r"(?:(?<=\bperson-)|(?<=\bpatient-))(?P<short>yr\.?)(?!\w)"), "year"),
    (
        re.compile(
            r"\b(?:[Mm]edian|[Mm]ean|[Aa]verage|[Ff]ollow-?up|[Ss]urvival|[Aa]ges?)\b[^.;:()=]{0,40}\s"
            r"(?!1\s)\d+(?:\.\d+)?\s(?P<short>y)(?=\s[(\[]|[,;)]"
            r"|\.?\s*\Z|\.\s[A-Z]|\s(?:in|for|after|of|and|with|at|among)\s)"
        ),
        "years",
    ),
    (re.compile(r"\b(?:was|were)\s(?P<short>b\.)(?=\s(?:in|at|on|near)\s[A-Z])"), "born"),
    (
        re.compile(
            r"(?<!\b\w\sand\s)(?<!\b\w\.\sand\s)(?:(?<=\band\s)|(?<=\bhe\s)|(?<=\bshe\s)|(?<=\bHe\s)"
            r"|(?<=\bShe\s)|(?<=\bwho\s))(?P<short>d\.)(?=\s(?:in|at|near)\s(?!Fig|Tab|Sect|Panel|Eq|Part)[A-Z])"
        ),
        "died",
    ),
    *(
        (re.compile(rf"(?<![\w.])(?P<short>{short})(?=\s[a-z(\[]|[,;)]|\s*\Z)"), rank)
        for short, rank in (
            (r"Lt\.\sCol\.", "Lieutenant Colonel"),
            (r"Lt\.\sGen\.", "Lieutenant General"),
            (r"Maj\.\sGen\.", "Major General"),
            (r"Brig\.\sGen\.", "Brigadier General"),
        )
    ),
    *(
        (re.compile(rf"(?<![\w.])(?P<short>{short}\s)(?=(?:[A-Z]\.\s?){{0,2}}[A-Z][a-z])"), rank)
        for short, rank in (
            (r"Lt\.\sCol\.", "Lieutenant Colonel "),
            (r"Lt\.\sGen\.", "Lieutenant General "),
            (r"Maj\.\sGen\.", "Major General "),
            (r"Brig\.\sGen\.", "Brigadier General "),
        )
    ),
    (
        re.compile(
            r"\b\d+(?:st|nd|rd|th)\s(?:[A-Z][a-z]+\s){0,2}(?P<short>Div\.)(?=\s[a-z]|[,;)]|\s*\Z)"
        ),
        "Division",
    ),
    (
        re.compile(
            r"\b(?:[Aa]nnual|[Mm]onthly|[Mm]ean|[Aa]verage|[Tt]otal|[Ss]ummer|[Ww]inter|[Dd]aily|[Ss]easonal)"
            r"\s(?P<short>precip\.)(?=\s[a-z(]|[,;)])"
        ),
        "precipitation",
    ),
    (re.compile(r"(?<![\d.,/])1\s(?P<short>qt\.)(?=\sof\s)"), "quart"),
    (re.compile(r"(?<![\d.,/])(?!1\s)\d+\s(?P<short>qts?\.)(?=\sof\s)"), "quarts"),
    (
        re.compile(
            r"(?<![\d.,/])(?!1\s)\d[\d.]*\s(?P<short>fl\.?\soz\.?)(?=\sof\s|[,;)]|\.?\s*\Z)"
        ),
        "fluid ounces",
    ),
    (re.compile(r"(?<![\w.])(?P<short>pres\.)(?=\s(?:tense|participle|perfect)(?!\w))"), "present"),
    (
        re.compile(r"(?:(?<=\d%\s)|(?<=percent\s)|(?<=per\scent\s))(?P<short>y-o-y)(?!\w)"),
        "year over year",
    ),
    (
        re.compile(r"(?:(?<=\d%\s)|(?<=percent\s)|(?<=per\scent\s))(?P<short>m-o-m)(?!\w)"),
        "month over month",
    ),
    (re.compile(r"\b(?:[Tt]he|in)\s(?P<short>vol\.)(?=\sof\s(?:the|an?)\s)"), "volume"),
    (re.compile(r"\b(?:[Tt]he|in)\s(?P<short>dia\.)(?=\sof\s)"), "diameter"),
    (re.compile(r"(?<=\d)\smi(?P<short>\.)(?=\s(?:[NS]{1,2}[EW]|[NSEW]|[EW][NS][EW])\sof\s)"), ""),
    # religion, shipping, the sky and crafts (#2972)
    (re.compile(r"\d\s(?P<short>nm)(?=\s(?:off|from|north|south|east|west))"), "nautical miles"),
    (
        re.compile(
            r"\b(?:[Ll]at|[Ll]ong)(?:\.|itude)\s[\d.]+(?:\sdegrees\s|\s?\u00b0\s?)(?P<short>N\.)(?=\s[a-z]|,)"
        ),
        "north",
    ),
    (
        re.compile(
            r"\b(?:[Ll]at|[Ll]ong)(?:\.|itude)\s[\d.]+(?:\sdegrees\s|\s?\u00b0\s?)(?P<short>S\.)(?=\s[a-z]|,)"
        ),
        "south",
    ),
    (
        re.compile(
            r"\b(?:[Ll]at|[Ll]ong)(?:\.|itude)\s[\d.]+(?:\sdegrees\s|\s?\u00b0\s?)(?P<short>E\.)(?=\s[a-z]|,)"
        ),
        "east",
    ),
    (
        re.compile(
            r"\b(?:[Ll]at|[Ll]ong)(?:\.|itude)\s[\d.]+(?:\sdegrees\s|\s?\u00b0\s?)(?P<short>W\.)(?=\s[a-z]|,)"
        ),
        "west",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Pss\.)(?=\s\d)"), "Psalms"),
    (re.compile(r"(?<![\w.])(?P<short>Ps\.)(?=\s\d{1,3}(?![\d:]))"), "Psalm"),
    (
        re.compile(
            r"(?<![\w.])(?P<short>SS\.\s)(?=[A-Z][a-z]+(?:,\s[A-Z][a-z]+)*,?\sand\s[A-Z][a-z])"
        ),
        "Saints ",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Bp\.\s)(?=[A-Z][a-z])"), "Bishop "),
    (re.compile(r"(?<![\w.])(?P<short>Abp\.\s)(?=[A-Z][a-z])"), "Archbishop "),
    (re.compile(r"(?<![\w.])(?P<short>mag\.)(?=\s\d)"), "magnitude"),
    (re.compile(r"\bgas\s(?P<short>mk\.)(?=\s\d)"), "mark"),
    (
        re.compile(
            r"\d\s(?P<short>pc)(?=\s(?:away|distant)(?!\w)|\s(?:or|and|to)\s[\d.]+\s(?:[kM]pc|kiloparsecs|megaparsecs)(?!\w))"
        ),
        "parsecs",
    ),
    (re.compile(r"\bapprox(?:\.|imate)\s(?P<short>dist\.)(?!\w)"), "distance"),
    (re.compile(r"\d[\u2013-]\d\son\s(?P<short>pens\.?)(?!\w)"), "penalties"),
    # money, law, offices and kitchens (#2970)
    (re.compile(r"\d\s(?P<short>cts\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d]|[,;:)])"), "cents"),
    (re.compile(r"\d\s(?P<short>cts)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"), "cents"),
    (
        re.compile(
            r"\b(?:GDP|GNP|GNI|[Ii]ncome|[Cc]onsumption|[Ee]missions|[Ss]pending|[Oo]utput)\s(?P<short>p\.\s?c\.)(?!\s?\w\.)(?=\s[a-z(\[]|[,;)])"
        ),
        "per capita",
    ),
    (re.compile(r"(?<![\w.])(?P<short>subsec\.)(?=\s[\d(])"), "subsection"),
    (re.compile(r"(?<![\w.])(?P<short>subsecs\.)(?=\s[\d(])"), "subsections"),
    (re.compile(r"(?<![\w.])(?P<short>cls\.)(?=\s\d)"), "clauses"),
    (
        re.compile(r"\b(?:[Ss]ee|[Uu]nder|[Ii]n|[Bb]y|[Tt]o|and|of)\s(?P<short>cl\.)(?=\s\d)"),
        "clause",
    ),
    (re.compile(r"(?<![\w.])(?P<short>sched\.)(?=\s\d)"), "schedule"),
    (re.compile(r"(?<![\w.])(?P<short>Sched\.)(?=\s\d)"), "Schedule"),
    (
        re.compile(r"\b(?:[Ss]ee|[Uu]nder|[Ii]n|[Bb]y|[Tt]o|and|of)\s(?P<short>Reg\.)(?=\s\d)"),
        "Regulation",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Reg\.\s)(?=\((?:EU|EC|EEC)\))"), "Regulation "),
    (re.compile(r"(?<![\w.])(?P<short>Regs\.)(?=\s\d)"), "Regulations"),
    (re.compile(r"(?<![\w.])(?P<short>Dir\.)(?=\s\d+/\d+)"), "Directive"),
    (re.compile(r"(?<![\w.])(?P<short>Dir\.\s)(?=\((?:EU|EC|EEC)\))"), "Directive "),
    (re.compile(r"\b[Tt]he\s(?P<short>Ct\.\sApp\.)(?=\s[a-z])"), "Court of Appeals"),
    (re.compile(r"\b[Tt]he\s(?P<short>Sup\.\sCt\.)(?=\s[a-z])"), "Supreme Court"),
    (re.compile(r"\b[Tt]he\s(?P<short>Hon\.\s)(?=(?:[A-Z]\.\s)*[A-Z][a-z])"), "Honourable "),
    (
        re.compile(
            r"(?:\b[a-z]+|,)\s(?P<short>Rep\.\s)(?=[A-Z][a-z]+(?:\s[a-z(\[]|[,;)]|\.?\s*\Z))"
        ),
        "Representative ",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Assn\.)(?=\s(?:of|for)\s)"), "Association"),
    # a journal's name, whole before its parts (#3041)
    (
        re.compile(r"(?<![\w.])(?P<short>Proc\.\sNatl\.\sAcad\.\sSci\.\s)(?=U\.?S)"),
        "Proceedings of the National Academy of Sciences ",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>Proc\.\sNatl\.\sAcad\.\sSci\.)(?!\sU\.?S)"),
        "Proceedings of the National Academy of Sciences",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Natl\.\s)(?=[A-Z])"), "National "),
    # a volume's editors and a conference's papers: the voice does not say "eds" and "Symp" (#3041)
    (re.compile(r"\((?P<short>[Ee]ds\.?)(?=\))"), "editors"),
    (re.compile(r"\((?P<short>[Ee]d\.)(?=\))"), "editor"),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Proc\.\s)(?=(?:of\s|\d{1,3}(?:st|nd|rd|th)\s|(?:IEEE|ACM|AAAI)(?!\w)"
            r"|Int\.|Symp\.|Conf\.))"
        ),
        "Proceedings ",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Int\.\s)(?=Conf\.|Symp\.|Workshop)"), "International "),
    (
        re.compile(
            r"(?:\d(?:st|nd|rd|th)|Int\.|Proc\.|Annual|IEEE|ACM)\s(?P<short>Conf\.\s)(?=[A-Za-z])"
        ),
        "Conference ",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Symp\.\s)(?=[A-Za-z])"), "Symposium "),
    (re.compile(r"(?:IEEE|ACM)\s(?P<short>Trans\.)(?=\son\s)"), "Transactions"),
    (re.compile(r"\b[Tt]he\s(?P<short>Comm\.)(?=\son\s)"), "Committee"),
    (re.compile(rf"(?<![\w.,/])1\s(?P<short>[cC]\.){IN_A_BOWL}"), "cup"),
    (re.compile(rf"(?<![\w.,/])(?:[2-9]|1\d)\s(?P<short>[cC]\.){IN_A_BOWL}"), "cups"),
    (re.compile(rf"(?<![\w.,/])1\s(?P<short>T\.){IN_A_BOWL}"), "tablespoon"),
    (re.compile(rf"(?<![\w.,/])(?:[2-9]|1\d)\s(?P<short>T\.){IN_A_BOWL}"), "tablespoons"),
    (re.compile(rf"(?<![\w.,/])1\s(?P<short>t\.){IN_A_BOWL}"), "teaspoon"),
    (re.compile(rf"(?<![\w.,/])(?:[2-9]|1\d)\s(?P<short>t\.){IN_A_BOWL}"), "teaspoons"),
    (
        re.compile(
            r"(?<![\w.,])(?:[2-9]|\d\d+)\s(?P<short>sts\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d]|[,;:)])"
        ),
        "stitches",
    ),
    (
        re.compile(
            r"(?<![\w.,])(?:[2-9]|\d\d+)\s(?P<short>sts)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"
        ),
        "stitches",
    ),
    (re.compile(r"\d\s(?P<short>kts\.?)(?=\s(?:in|of|at|and|from|to|with)(?!\w)|[,;)])"), "knots"),
    (re.compile(r"\d\s(?P<short>fms?\.)(?=\s(?:of|deep)(?!\w))"), "fathoms"),
    # books, addresses, workshops and computing (#2968)
    (re.compile(r"\bp\.?\s?\d+,\s(?:and\s)?(?P<short>n\.)(?=\s\d)"), "note"),
    (re.compile(r"\bpage\s\d+,\s(?:and\s)?(?P<short>n\.)(?=\s\d)"), "note"),
    (re.compile(r"(?<![\w.])(?P<short>nn\.)(?=\s\d)"), "notes"),
    (re.compile(r"(?<![\w.])(?P<short>cols\.)(?=\s\d)"), "columns"),
    (re.compile(r"(?<![\w.])(?P<short>tbl\.)(?=\s\d)"), "table"),
    (re.compile(r"(?<![\w.])(?P<short>Tbl\.)(?=\s\d)"), "Table"),
    (re.compile(r"(?<![\w.])(?P<short>apps\.\s)(?=[A-Z\d](?!\w))"), "appendices "),
    (
        re.compile(
            r"(?<![\w.])(?P<short>suppl\.)(?=\s(?:tables?|figures?|figs?\.|materials?|data|files?|notes?|text)(?!\w))"
        ),
        "supplementary",
    ),
    (re.compile(r"\b(?:Suppl\.|Supplementary)\s(?P<short>Mat\.)(?!\w)"), "Material"),
    (re.compile(r"\d,\s(?P<short>iss\.)(?=\s\d)"), "issue"),
    (re.compile(r"(?<![\w.])(?P<short>Repr\.)(?=\s(?:in\s)?\d{4})"), "Reprinted"),
    (re.compile(r"(?<![\w.])(?P<short>repr\.)(?=\s(?:in\s)?\d{4})"), "reprinted"),
    (
        re.compile(r"(?<![\w.])(?P<short>orig\.\spubl\.)(?=\s(?:in|as|by|\d))"),
        "originally published",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Trans\.)(?=\sby\s)"), "Translated"),
    (re.compile(r"[a-z,;(\d]\s?(?P<short>trans\.)(?=\sby\s)"), "translated"),
    (
        re.compile(
            r"(?<![\w.])(?P<short>pers\.\s?comm\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d]|[,;:)])"
        ),
        "personal communication",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>pers\.\s?comm)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"),
        "personal communication",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>unpubl\.)(?=\s(?:data|results?|manuscripts?|observations?|work|thesis|report)(?!\w))"
        ),
        "unpublished",
    ),
    (re.compile(r"[,;]\s(?P<short>in\sprep\.)(?=\s[a-z]|[,;)]|\s*\Z)"), "in preparation"),
    (re.compile(r"\bPh\.?D\.?\s(?P<short>diss\.)(?!\w)"), "dissertation"),
    (re.compile(r"\d(?:st|nd|rd|th)\s(?P<short>fl\.)(?=\s[a-z(\[]|[,;)]|\s*\Z)"), "floor"),
    (re.compile(r"\b[A-Z][a-z]+\s(?P<short>Rd\.)(?=\s[a-z(]|[,;)])"), "Road"),
    (re.compile(r"\b[A-Z][a-z]+\s(?P<short>Blvd\.)(?=\s[a-z(]|[,;)])"), "Boulevard"),
    (re.compile(r"(?<![\w.])(?P<short>Apt\.)(?=\s\d)"), "Apartment"),
    (re.compile(r"(?<![\w.])(?P<short>tel\.)(?=\s(?:no\.\s)?[+(\d])"), "telephone"),
    (re.compile(r"(?<![\w.])(?P<short>ext\.)(?=\s\d)"), "extension"),
    (re.compile(r"(?<![\w.])(?P<short>Attn\.?\s)(?=[A-Z])"), "Attention "),
    (re.compile(r"(?<![\w.])(?P<short>Attn\.?)(?=:)"), "Attention"),
    (re.compile(r"(?<![\w/])(?P<short>c/o)(?=\s[A-Z])"), "care of"),
    (re.compile(r"\d\s?(?P<short>VDC)(?!\w)"), "volts DC"),
    (re.compile(r"\d\s?(?P<short>VAC)(?!\w)"), "volts AC"),
    (re.compile(r"\d\s?(?P<short>req/s)(?!\w)"), "requests per second"),
    (re.compile(r"\d\s?[a-z\u00b5\u03bc]{1,3}(?P<short>/op)(?![\w/-]|\.\w)"), " per operation"),
    (re.compile(r"\d\s?[a-z\u00b5\u03bc]{1,3}(?P<short>/iter)(?![\w/-]|\.\w)"), " per iteration"),
    (re.compile(r"\d\s(?P<short>pcs\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d]|[,;:)])"), "pieces"),
    (re.compile(r"\d\s(?P<short>pcs)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"), "pieces"),
    (re.compile(r"\b(?:[Tt]he|[Aa]|[Ii]n)\s(?P<short>qty\.)(?!\w)"), "quantity"),
    (re.compile(r"(?<![\w.])(?P<short>acct\.)(?=\s(?:no\.|number))"), "account"),
    (re.compile(r"(?<![\w.])(?P<short>Acct\.)(?=\s(?:no\.|number))"), "Account"),
    (re.compile(r"(?<![\w.])(?P<short>inv\.)(?=\s(?:no\.|number))"), "invoice"),
    (re.compile(r"\bapprox(?:\.|imate)\s(?P<short>wt\.)(?!\w)"), "weight"),
    (re.compile(rf"\d\s(?P<short>in\.)(?=\s{_PARTS_BY_INCH})"), "inch"),
    (re.compile(rf"\d/(?:2|4|8|16|32)(?P<short>[\"\u2033\u201d])(?=\s{_PARTS_BY_INCH})"), " inch"),
    # history, music, biology and statistics (#2965)
    (
        re.compile(
            r"(?:\(|\b(?:[Hh]e|[Ss]he|[Tt]hey|[Ww]ho|[Rr]eigned|[Ll]ived|,)\s)(?P<short>fl\.)(?=\s(?:c\.\s|ca\.\s|circa\s)?\d{3,4}(?!\d))"
        ),
        "flourished",
    ),
    (
        re.compile(
            r"(?:\(|\b(?:[Hh]e|[Ss]he|[Ww]ho)\s)(?P<short>r\.)(?=\s(?:c\.\s|ca\.\s|circa\s)?\d{3,4}(?!\d))"
        ),
        "reigned",
    ),
    (re.compile(r"(?<![\w.])(?P<short>fols\.)(?=\s\d)"), "folios"),
    (re.compile(r"(?<![\w.])(?P<short>MSS\.)(?=\s\d)"), "manuscripts"),
    (
        re.compile(
            r"(?:\b(?:[Ss]ee|in|of|from|and|the|[Tt]he|[Ii]n|as|to)\s|[(,]\s?)(?P<short>MS\.)(?=\s\d)"
        ),
        "manuscript",
    ),
    (
        re.compile(
            r"(?:\bch\.|\bchapter|\bbk\.|\bbook|\bvol\.|\bvolume)\s\d+,?\s(?:and\s)?(?P<short>pt\.)(?=\s(?:\d|[IVX]+\b))"
        ),
        "part",
    ),
    (re.compile(r"\d\s(?P<short>secs)(?![\w.])"), "seconds"),
    (re.compile(r"\d\s(?P<short>secs\.)(?=\s[a-z(\[]|[,;)])"), "seconds"),
    (re.compile(r"\d\s(?P<short>secs)(?=\.(?:\s*\Z|\s[A-Z]))"), "seconds"),
    *(
        (re.compile(rf"{_IN_A_KEY}(?P<short>{short}){after}"), said)
        for short, said in (("maj", "major"), ("min", "minor"))
        for short, after in (
            (rf"{short}\.", r"(?=\s[a-z(\[\u00b1]|[,;:)])"),
            (short, r"(?=\.(?:\s*\Z|\s[A-Z]))"),
        )
    ),
    (re.compile(r"\d\s?(?:m|ft|metres|meters|feet)\s(?P<short>asl)(?!\w)"), "above sea level"),
    (
        re.compile(
            r"\b[A-Z][a-z]{3,}\s(?P<short>spp\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d\u00b1=<>]|[,;:)])"
        ),
        "species",
    ),
    (
        re.compile(r"\b[A-Z][a-z]{3,}\s(?P<short>spp)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"),
        "species",
    ),
    (
        re.compile(r"\b[A-Z][a-z]{3,}\s(?P<short>sp\.)(?=\s(?!z\s|nov|n\.)[a-z(\[]|[,;:)])"),
        "species",
    ),
    (re.compile(r"\b[A-Z][a-z]{3,}\s(?P<short>sp)(?=\.(?:\s*\Z|\s[A-Z]))"), "species"),
    (re.compile(rf"{_BELOW_A_SPECIES}(?P<short>subsp\.)(?=\s[a-z]{{3}})"), "subspecies"),
    (re.compile(rf"{_BELOW_A_SPECIES}(?P<short>ssp\.)(?=\s[a-z]{{3}})"), "subspecies"),
    (re.compile(rf"{_BELOW_A_SPECIES}(?P<short>var\.)(?=\s[a-z]{{3}})"), "variety"),
    (
        re.compile(
            r"(?<![\w.])(?P<short>sp\.\s?nov\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d\u00b1=<>]|[,;:)])"
        ),
        "new species",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>sp\.\s?nov)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"),
        "new species",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>gen\.\s?nov\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d\u00b1=<>]|[,;:)])"
        ),
        "new genus",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>gen\.\s?nov)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"),
        "new genus",
    ),
    (re.compile(r"(?<![\w.])(?P<short>[Cc]hrs\.)(?=\s\d)"), "chromosomes"),
    (re.compile(r"\d\s?(?P<short>dpf)(?!\w)"), "days post-fertilization"),
    (
        re.compile(
            r"(?<![\w.])(?P<short>s\.\s?e\.\s?m\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d\u00b1=<>]|[,;:)])"
        ),
        "standard error of the mean",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>s\.\s?e\.\s?m)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"),
        "standard error of the mean",
    ),
    (
        re.compile(
            r"(?:\u00b1\s?|\b(?:[Tt]he|minus|and|or|one|1|2|[Aa])\s|[(,]\s?)(?P<short>s\.\s?d\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d\u00b1=<>]|[,;:)])"
        ),
        "standard deviation",
    ),
    (
        re.compile(
            r"(?:\u00b1\s?|\b(?:[Tt]he|minus|and|or|one|1|2|[Aa])\s|[(,]\s?)(?P<short>s\.\s?d)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"
        ),
        "standard deviation",
    ),
    (
        re.compile(r"(?:\d\s|\b[Tt]he\s|\(|\bwith\s)(?P<short>d\.\s?f\.)(?=\s(?:=|[a-z])|[,;)])"),
        "degrees of freedom",
    ),
    (re.compile(r"(?<![\w.])(?P<short>d\.\s?f\.)(?=\s=)"), "degrees of freedom"),
    (
        re.compile(
            r"(?:[2-9]|\d\d|\.\d)\s(?P<short>s\.\s?d\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d\u00b1=<>]|[,;:)])"
        ),
        "standard deviations",
    ),
    (
        re.compile(
            r"(?:[2-9]|\d\d|\.\d)\s(?P<short>s\.\s?d)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"
        ),
        "standard deviations",
    ),
    (
        re.compile(
            r"\b(?:[Tt]he|[Oo]ur|[Ii]ts|and|[Oo]n)\s(?P<short>r\.\s?h\.\s?s\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d\u00b1=<>]|[,;:)])"
        ),
        "right-hand side",
    ),
    (
        re.compile(
            r"\b(?:[Tt]he|[Oo]ur|[Ii]ts|and|[Oo]n)\s(?P<short>r\.\s?h\.\s?s)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"
        ),
        "right-hand side",
    ),
    (
        re.compile(
            r"\b(?:[Tt]he|[Oo]ur|[Ii]ts|and|[Oo]n)\s(?P<short>l\.\s?h\.\s?s\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d\u00b1=<>]|[,;:)])"
        ),
        "left-hand side",
    ),
    (
        re.compile(
            r"\b(?:[Tt]he|[Oo]ur|[Ii]ts|and|[Oo]n)\s(?P<short>l\.\s?h\.\s?s)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"
        ),
        "left-hand side",
    ),
    (
        re.compile(
            r"\b(?:holds?|converges?|equal|finite|defined|zero|true|vanish(?:es)?|unique|differentiable|continuous)\s(?P<short>a\.\s?e\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d\u00b1=<>]|[,;:)])"
        ),
        "almost everywhere",
    ),
    (
        re.compile(
            r"\b(?:holds?|converges?|equal|finite|defined|zero|true|vanish(?:es)?|unique|differentiable|continuous)\s(?P<short>a\.\s?e)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"
        ),
        "almost everywhere",
    ),
    (
        re.compile(
            r"(?:a\.\s?e\.|everywhere)\s(?:and|or)\s(?P<short>a\.\s?s\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d\u00b1=<>]|[,;:)])"
        ),
        "almost surely",
    ),
    (
        re.compile(
            r"(?:a\.\s?e\.|everywhere)\s(?:and|or)\s(?P<short>a\.\s?s)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"
        ),
        "almost surely",
    ),
    # clauses, chemistry and case notes (#2962)
    (re.compile(rf"{_REFERRED}(?P<short>cl\.)(?=\s\d)"), "clause"),
    (re.compile(rf"{_REFERRED}(?P<short>cls\.)(?=\s\d)"), "clauses"),
    (re.compile(r"(?<![\w.])(?P<short>paras\.)(?=\s\d)"), "paragraphs"),
    (re.compile(r"(?<![\w.])(?P<short>reg\.)(?=\s(?:[Nn]o\.|[Nn]umber))"), "registration"),
    (re.compile(r"(?<![\w.])(?P<short>Reg\.)(?=\s(?:[Nn]o\.|[Nn]umber))"), "Registration"),
    (
        re.compile(
            r"\d(?P<short>[ -]yo)"
            r"(?=\s(?:\w+\s)?(?:man|woman|male|female|boy|girl|patient|lady|gentleman|child)(?!\w))"
        ),
        "-year-old",
    ),
    (re.compile(r"\d\s(?P<short>gtts?\.)(?=\s[a-z])"), "drops"),
    (re.compile(r"\d\s(?P<short>gtts?)(?![\w.])"), "drops"),
    (re.compile(r"(?<![\w.])(?P<short>Hx)(?=\sof\s)"), "History"),
    (re.compile(r"(?<![\w.])(?P<short>hx)(?=\sof\s)"), "history"),
    (
        re.compile(
            r"\b(?:[Tt]he|[Aa]|[Hh]is|[Hh]er|[Ff]inal)\s(?P<short>[Dd]x)(?!\w)(?!\s(?:operator|argument|term|notation|factor|direction|part|integra))"
        ),
        "diagnosis",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>conc\.\s)(?=(?:HCl|HNO|HF|HBr|H2SO|H\u2082SO|H3PO|NH3|NH4OH|hydrochloric|nitric|sul(?:f|ph)uric|acetic|aqueous|ammonia))"
        ),
        "concentrated ",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>sat\.\s)(?=(?:aq\.|aqueous|brine|solutions?|[A-Z][A-Za-z]*\d|NaCl|NaOH|HCl|KCl|KOH|LiCl|\w+\ssolutions?))"
        ),
        "saturated ",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>satd\.\s)(?=(?:aq\.|aqueous|brine|solutions?|[A-Z][A-Za-z]*\d|NaCl|NaOH|HCl|KCl|KOH|LiCl|\w+\ssolutions?))"
        ),
        "saturated ",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>aq\.\s)(?=(?:phases?|layers?|solutions?|extracts?|medi(?:um|a)|buffers?|workup|[A-Z][A-Za-z]*\d|NaCl|NaOH|HCl|KCl|KOH|LiCl)(?!\w))"
        ),
        "aqueous ",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>org\.\s)(?=(?:phases?|layers?|solvents?|extracts?|chemistry|compounds?|carbon)(?!\w))"
        ),
        "organic ",
    ),
    (re.compile(r"(?<![\w.])(?P<short>mol\.\s?wt\.)(?=\s[a-z(=\d]|[,;)])"), "molecular weight"),
    (re.compile(r"(?<![\w.])(?P<short>Calcd\.?)(?=\s(?:for|\())"), "Calculated"),
    (re.compile(r"(?<![\w.])(?P<short>calcd\.?)(?=\s(?:for|\())"), "calculated"),
    (re.compile(r"(?:\u00b0C|Celsius)\s\((?P<short>dec\.)(?=\))"), "with decomposition"),
    (re.compile(r"\b(?:[Aa]t|to)\s(?P<short>r\.\s?t\.)(?=\s[a-z(]|[,;)])"), "room temperature"),
    (
        re.compile(r"\b(?:by|rose|fell|up|down|cut)\s(?:about\s)?\d{1,3}(?P<short>\sbps)(?!\w)"),
        " basis points",
    ),
    # everyday words (#2960)
    (re.compile(r"\b[Tt]he\s(?P<short>pop\.)(?=\sof\s)"), "population"),
    (re.compile(r"\b[Tt]he\s(?P<short>trans\.)(?=\s(?:of|by|is|was)\s)"), "translation"),
    (
        re.compile(r"\b(?:[Tt]he|[Tt]his)\s(?P<short>para\.)(?=\s(?:of|on|is|was|above|below)\s)"),
        "paragraph",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>med\.)(?=\s(?:schools?|students?|staff|history|records?|care)(?!\w))"
        ),
        "medical",
    ),
    (re.compile(r"(?<![\w.])(?P<short>usu\.)(?=\s[a-z(])"), "usually"),
    (re.compile(r"(?<![\w.])(?P<short>occas\.)(?=\s[a-z(])"), "occasionally"),
    (
        re.compile(
            r"\b(?:is|are|was|were|will|would|has|have|had|it|and|most)\s(?P<short>prob\.)(?=\s[a-z(])"
        ),
        "probably",
    ),
    (
        re.compile(
            r"\b(?:is|are|was|were|will|would|has|have|had|it|and|most)\s(?P<short>poss\.)(?=\s[a-z(])"
        ),
        "possibly",
    ),
    (
        re.compile(r"\b(?:is|are|was|were|has\sbeen|have\sbeen)\s(?P<short>freq\.)(?=\s[a-z])"),
        "frequently",
    ),
    (
        re.compile(
            r"\b(?:is|are|was|were|has\sbeen|have\sbeen)\s(?P<short>orig\.)(?=\s(?:\w+(?:ed|en|wn|lt|ld)|from|a|an|the|in|by)\s)"
        ),
        "originally",
    ),
    (re.compile(r"(?<![\w/])(?P<short>b/c)(?=\s(?!ratio|curve)[a-z])"), "because"),
    (re.compile(r"(?<![\w/])(?P<short>w/in)(?=\s)"), "within"),
    (
        re.compile(
            r"(?<![\w.])(?P<short>abs\.)(?=\s(?:values?|errors?|differences?|zero|numbers?|risks?|temperatures?|terms|humidity)(?!\w))"
        ),
        "absolute",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>adj\.)(?=\s(?:values?|means?|models?|odds|rates?|p(?:-values?)?|r)(?!\w))"
        ),
        "adjusted",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>gen\.)(?=\s(?:managers?|rules?|public|ideas?|elections?|population|theory|practitioners?|hospitals?|assembly)(?!\w))"
        ),
        "general",
    ),
    (re.compile(r"(?<![\w.])(?P<short>corr\.)(?=\sauthors?(?!\w))"), "corresponding"),
    (re.compile(r"(?<![\w.])(?P<short>corr\.)(?=\scoeff)"), "correlation"),
    (re.compile(r"\b[Tt]he\s(?P<short>pct\.)(?=\sof\s)"), "percentage"),
    (re.compile(r"\b[Tt]he\s(?P<short>nos\.)(?=\sof\s)"), "numbers"),
    (re.compile(r"\b[Tt]he\s(?P<short>assoc\.)(?=\sof\s)"), "association"),
    (
        re.compile(
            r"\b(?:[Tt]he|[Aa]n)\s(?P<short>assoc\.)(?=\s(?:editors?|professors?|directors?|members?)(?!\w))"
        ),
        "associate",
    ),
    (re.compile(r"\b(?:[Tt]he|[Aa])\s(?P<short>pres\.)(?=\sof\s)"), "president"),
    (
        re.compile(
            r"\b(?:[Tt]he|[Aa])\s(?P<short>sec\.)(?=\sof\s(?:state|defen[cs]e|the\s(?:treasury|interior))(?!\w))"
        ),
        "secretary",
    ),
    (re.compile(r"\b[Tt]he\s(?P<short>ch\.)(?=\s(?:on|about)\s)"), "chapter"),
    (re.compile(r"\b[Tt]he\s(?P<short>hist\.)(?=\sof\s)"), "history"),
    (re.compile(r"\b[Tt]he\s(?P<short>geog\.)(?=\sof\s)"), "geography"),
    (re.compile(r"(?<![\w.])(?P<short>Assoc\.\s)(?=Prof\b)"), "Associate "),
    (re.compile(r"(?<![\w.])(?P<short>Asst\.\s)(?=Prof\b)"), "Assistant "),
    (re.compile(r"[a-z],\s(?P<short>Esq\.)(?!\w)"), "Esquire"),
    # music, wards, words and weather (#2958)
    (re.compile(r"\b1-in-\d+-(?P<short>yr)(?!\w)"), "year"),
    (re.compile(r"\bmm\.\s\d[\d\s,\u2013-]*(?:and|&)\s(?P<short>m\.)(?=\s\d)"), "measure"),
    (re.compile(r"\bmeasures\s\d[\d\s,to]*(?:and|&)\s(?P<short>m\.)(?=\s\d)"), "measure"),
    (re.compile(r"\b(?:[Tt]he|and|&|first|second|solo)\s(?P<short>vn\.)(?!\w)"), "violin"),
    (re.compile(r"\b(?:[Tt]he|and|&|solo)\s(?P<short>vc\.)(?!\w)"), "cello"),
    (re.compile(r"(?:%|\bpercent)\s(?P<short>r\.\s?h\.)(?!\w)"), "relative humidity"),
    (
        re.compile(
            r"\bin\s(?P<short>m)(?=\s(?:a\.\s?s\.\s?l\.|b\.\s?s\.\s?l\.|(?:above|below)\ssea\slevel))"
        ),
        "metres",
    ),
    (re.compile(r"(?<=[a-z]\s)(?P<short>b\.\s?s\.\s?l\.)(?!\w)"), "below sea level"),
    (re.compile(r"(?<![\w/])(?P<short>f/u)(?![\w/])"), "follow-up"),
    (re.compile(r"(?<![\w/])(?P<short>h/o)(?=\s[A-Za-z])"), "history of"),
    (
        re.compile(
            r"(?<![\w.])(?P<short>pts\.)(?=\s(?:(?:were|was)\s(?:lost|randomi[sz]ed|enrolled|treated|excluded"
            r"|recruited|followed|discharged|admitted)|received|underwent|died|withdrew|developed|presented)(?!\w))"
        ),
        "patients",
    ),
    (
        re.compile(
            r"\b(?:1st|2nd|3rd|\dth|first|second|third|last|final|stressed|unstressed)\s(?P<short>syl\.)(?!\w)"
        ),
        "syllable",
    ),
    (re.compile(r"(?<![\w.])(?P<short>pres\.\sind\.)(?!\w)"), "present indicative"),
    (re.compile(r"(?<![\w.])(?P<short>pres\.\ssubj\.)(?!\w)"), "present subjunctive"),
    (re.compile(r"(?<![\w.])(?P<short>pres\.\spart\.)(?!\w)"), "present participle"),
    (
        re.compile(
            r"\b(?:[Aa]nnual|[Aa]ir|[Ss]urface|[Ww]ater|[Rr]oom|[Bb]ody|[Aa]mbient|[Mm]ax\.|[Mm]aximum|[Gg]lobal)\s(?P<short>temp\.)(?!\w)"
        ),
        "temperature",
    ),
    (re.compile(r"(?<=\d\s)(?P<short>fols\.)(?!\s?\d|\w)"), "folios"),
    (
        re.compile(
            r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s(?:\d{1,2},?\s)?1[5-9]\d\d,?\s\(?"
            r"(?P<short>N\.\s?S\.)(?!\w)"
        ),
        "New Style",
    ),
    (
        re.compile(
            r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s(?:\d{1,2},?\s)?1[5-9]\d\d,?\s\(?"
            r"(?P<short>O\.\s?S\.)(?!\w)"
        ),
        "Old Style",
    ),
    (
        re.compile(
            r"(?<![\w.,\u2013-])\d{2,4}[a-f]\d?(?P<short>\u2013)(?=\d{2,4}[a-f]\d?(?![\w\u2013-]))"
        ),
        " to ",
    ),
    # proofs, grammar, engineering and buildings (#2956)
    (re.compile(r"\b(?:was|were|been|be)\s(?P<short>excl\.)(?!\sof\s)(?!\w)"), "excluded"),
    (
        re.compile(
            r"\b(?:converges?|holds?|bounded|finite|continuous|unique)\s(?P<short>a\.s\.)(?!\w)"
        ),
        "almost surely",
    ),
    (
        re.compile(r"\b(?:[Tt]he|[Aa]|[Ee]ach)\s(?P<short>r\.v\.\s)(?=[A-Z](?:[\s_,)]|\Z))"),
        "random variable ",
    ),
    (re.compile(r"\b[Tt]he\s(?P<short>rhs\.?)(?!\w)"), "right-hand side"),
    (re.compile(r"\b[Tt]he\s(?P<short>lhs\.?)(?!\w)"), "left-hand side"),
    (re.compile(r"(?<![\w.])(?P<short>grp\.)(?!\w)"), "group"),
    (re.compile(r"(?<![\w.])(?P<short>grps\.)(?!\w)"), "groups"),
    (re.compile(r"\bis\s(?P<short>cont\.)(?=\s(?:on|at|in|for)\s)"), "continuous"),
    (re.compile(r"\b(?:is|are|was|were)\s(?P<short>masc\.)(?!\w)"), "masculine"),
    (re.compile(r"\b(?:is|are|was|were)\s(?P<short>fem\.)(?!\w)"), "feminine"),
    (re.compile(r"\b(?:is|are|was|were)\s(?P<short>neut\.)(?!\w)"), "neuter"),
    (re.compile(r"\b[Tt]he\s(?P<short>pl\.)(?=\s(?:ends?|is|of|form|has|takes)\s)"), "plural"),
    (
        re.compile(
            r"(?<![\w.])(?P<short>min\.)(?=\s(?:temp\.|temperature|wage|value|number|age|distance|pressure)(?!\w))"
        ),
        "minimum",
    ),
    (re.compile(r"\b(?:min\.|minimum|mean)\s(?P<short>temp\.)(?!\w)"), "temperature"),
    (re.compile(r"\b[Mm]ean\s(?P<short>diff\.)(?!\w)"), "difference"),
    (re.compile(r"(?<![\w.])(?P<short>op\.\samps?\.)(?!\w)"), "operational amplifier"),
    (re.compile(r"\d\s?g(?:rams)?\sof\s(?P<short>prot\.)(?!\w)"), "protein"),
    (re.compile(r"\bon\s(?P<short>agg\.)(?!\w)"), "aggregate"),
    (re.compile(r"\b(?:a|no|any|with)\s(?P<short>hx)(?=\sof\s)"), "history"),
    (re.compile(r"\b[Tt]he\s(?P<short>ms\.)(?=\s(?:was|is|has)\s)"), "manuscript"),
    (
        re.compile(
            r"\b(?:was|were|been)\s(?P<short>rev\.)(?=\s(?:in|by|and|for|twice)\s|[,;)]|\s*\Z)"
        ),
        "revised",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Bldg\.)(?=\s[A-Z]?\d)"), "Building"),
    (re.compile(r"\b(?:per|a|\d)\s(?P<short>doz\.)(?!\w)"), "dozen"),
    (re.compile(r"\d\s?(?:mm|cm|m|in)\s(?P<short>thk\.)(?!\w)"), "thick"),
    # laboratories, proofs and firms (#2954)
    (re.compile(r"\d\.\d+\spp(?P<short>\.)(?=\s[a-z])"), ""),
    (re.compile(r"\b[Aa]d\s(?P<short>lib\.)(?!\w)"), "libitum"),
    (
        re.compile(
            r"\b(?:[Cc]olumn|[Ll]iquid|[Gg]as|[Gg]el|[Ff]lash|[Ll]ayer|[Aa]ffinity|[Ee]xclusion)\s"
            r"(?P<short>chromatogr\.)(?!\w)"
        ),
        "chromatography",
    ),
    (re.compile(r"\((?P<short>lit\.)(?=\s\d[^()]{0,24}(?:\u00b0|degrees))"), "literature"),
    (re.compile(r"(?<![\w.])(?P<short>w\.\s?h\.\s?p\.)(?!\w)"), "with high probability"),
    (re.compile(r"\b(?:1st|2nd|3rd|4th)\s(?P<short>qtr\.)(?!\w)"), "quarter"),
    (re.compile(r"\d\s(?P<short>empl\.)(?!\w)"), "employees"),
    (re.compile(r"(?<![\w.])(?P<short>coll\.\sno\.)(?=\s[A-Z]{0,3}\d)"), "collection number"),
    (re.compile(r"(?<![\w.])(?P<short>Coll\.\sno\.)(?=\s[A-Z]{0,3}\d)"), "Collection number"),
    # papers in economics, medicine and geography (#2950)
    (re.compile(r"(?:\d|\b(?:of|all|the))\s(?P<short>obs\.)(?!\w)"), "observations"),
    (re.compile(r"(?<![\w.])(?P<short>Std\.)(?=\s(?:errors?|dev|deviations?)(?!\w))"), "Standard"),
    (re.compile(r"(?<![\w.])(?P<short>std\.)(?=\s(?:errors?|dev|deviations?)(?!\w))"), "standard"),
    (re.compile(r"\d\s(?:std\.|standard)\s(?P<short>dev\.)(?!\w)"), "deviations"),
    (re.compile(r"(?<!\d\s)\b(?:[Ss]td\.|[Ss]tandard)\s(?P<short>dev\.)(?!\w)"), "deviation"),
    *(
        (
            re.compile(
                rf"\d\s?(?:mg|mcg|g|mL|ml|U|units|milligrams?|grams?|micrograms?)\s(?:(?:PO|SC|IV|IM|po|sc|iv|im|by\smouth)\s)?(?P<short>{often})(?!\w)"
            ),
            said,
        )
        for often, said in (
            ("qd", "once daily"),
            ("bid", "twice daily"),
            ("tid", "three times daily"),
            ("qid", "four times daily"),
        )
    ),
    (re.compile(r"(?<![\w.])(?P<short>Temp\.)(?=\s\d)"), "Temperature"),
    (re.compile(r"(?<![\w.])(?P<short>Temps\.)(?=\s(?:\d|[a-z]))"), "Temperatures"),
    (re.compile(r"(?<![\w.])(?P<short>temps\.)(?=\s(?:\d|[a-z]))"), "temperatures"),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Pt\.)(?=\s(?:was|is|had|has|presented|reported|denie[ds]|complained)\s)"
        ),
        "Patient",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Lat\.)(?=\s\d+(?:\.\d+)?\s?\u00b0)"), "Latitude"),
    (re.compile(r"(?<![\w.])(?P<short>lat\.)(?=\s\d+(?:\.\d+)?\s?\u00b0)"), "latitude"),
    (re.compile(r"(?<![\w.])(?P<short>Long\.)(?=\s\d+(?:\.\d+)?\s?\u00b0)"), "Longitude"),
    (re.compile(r"(?<![\w.])(?P<short>long\.)(?=\s\d+(?:\.\d+)?\s?\u00b0)"), "longitude"),
    (re.compile(r"(?<=\w-)(?P<short>dep\.)(?=\s[a-z])"), "dependent"),
    (re.compile(r"(?<![\w.])(?P<short>indep\.)(?=\s[a-z])"), "independent"),
    # trials, grammar and proofs (#2947)
    (re.compile(r"(?<![\w./-])(?P<short>iff)(?=\s\S)"), "if and only if"),
    (re.compile(r"(?<![\w.])(?P<short>s\.e\.)(?=\s?=|\sof\s|\))"), "standard error"),
    (re.compile(r"(?<![\w.])(?P<short>Lat\.)(?=\s(?:and|or)\s(?:Gk|Gr|Greek))"), "Latin"),
    (re.compile(r"\b[A-Z][a-z]+\s(?P<short>l\.)(?=\s\d{1,5}(?![\d.]))"), "line"),
    (re.compile(r"\b[A-Z][a-z]+\s(?P<short>ll\.)(?=\s\d{1,5}(?!\d))"), "lines"),
    *(
        (
            re.compile(
                rf"(?<![\w.])(?P<short>{digit}{short}\.?)(?=\s(?:forms?|verbs?|pronouns?|endings?|suffix(?:es)?"
                r"|subjects?|markers?|agreement|present|past|indicative|subjunctive)(?!\w))"
            ),
            f"{person} person {number}",
        )
        for digit, person in ((1, "first"), (2, "second"), (3, "third"))
        for short, number in (("sg", "singular"), ("pl", "plural"))
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>Pts\.)(?=\s(?:with|without|who|were|received|aged|on)\s)"),
        "Patients",
    ),
    # with its space, or the full stop would stay before the capital of "Likert" (#3049)
    (re.compile(r"(?<=\d-)(?P<short>pt\.\s)(?=(?:scale|Likert|rating|font|type)(?!\w))"), "point "),
    (re.compile(r"\d\s[a-z]{3,}s(?P<short>/d)(?![\w/])"), " per day"),
    # ships, genes, offices and family trees (#2944)
    (re.compile(r"(?<=\bper\s)(?:yr|hr|sec|min|wk|mo)(?P<short>\.)(?=\s[a-z])"), ""),
    (re.compile(r"(?<=\d)\s(?P<short>in\.)(?=\sper\s|\sof\s(?:rain|snow|water)(?!\w))"), "inches"),
    (re.compile(r"(?<![\w.])(?P<short>chr\.)(?=\s?(?:\d{1,2})(?:[pq]|\b))"), "chromosome"),
    (re.compile(r"(?:\A|[.!?]\s)(?P<short>Chr\.)(?=\s?(?:\d{1,2})(?:[pq]|\b))"), "Chromosome"),
    (
        re.compile(r"(?<![\w.])(?<![.!?]\s)(?<!\A)(?P<short>Chr\.)(?=\s?(?:\d{1,2})(?:[pq]|\b))"),
        "chromosome",
    ),
    (re.compile(r"(?<![\w.])(?P<short>chr\.\s?)(?=[XY](?:[pq]|\b))"), "chromosome "),
    (re.compile(r"(?<=\d)(?<!\s1)(?P<short>\sac\.)(?=\s(?:in|of|and)\s|[,;)])"), " acres"),
    *(
        (
            re.compile(
                rf"\b(?:[Ii]n|[Ss]ince|[Uu]ntil|[Bb]y|[Ff]rom|and|to)\s(?P<short>{short}\.)(?=\s[a-z])"
            ),
            month,
        )
        for short, month in (
            ("Jan", "January"),
            ("Feb", "February"),
            ("Apr", "April"),
            ("Aug", "August"),
            ("Sept?", "September"),
            ("Oct", "October"),
            ("Nov", "November"),
            ("Dec", "December"),
        )
    ),
    *(
        (re.compile(rf"\b(?:[Tt]he|[Aa])\s(?P<short>{short}\.)(?=\s(?:{after})(?!\w))"), said)
        for short, after, said in (
            ("max", "is|was|of", "maximum"),
            ("min", "is|was|of", "minimum"),
            ("co", "is|was|has|had|will|grew|made", "company"),
            ("dept", "is|was|has|had|chair|head|of", "department"),
            ("anon", "reviewers?|referees?|author|reader", "anonymous"),
        )
    ),
    (re.compile(r"(?<![\w.])(?P<short>repr\.)(?=\s(?:in|by|from|as)\s)"), "reprinted"),
    (
        re.compile(
            r"\b(?:[Tt]heir|[Hh]is|[Hh]er|[Aa]|[Tt]he|only|eldest|youngest)\s(?P<short>dau\.\s)(?=[A-Z][a-z])"
        ),
        "daughter ",
    ),
    (
        re.compile(
            r"\b(?:[Tt]heir|[Hh]is|[Hh]er|[Aa]|[Tt]he|only|eldest|youngest)\s(?P<short>dau\.)(?=\sof\s)"
        ),
        "daughter",
    ),
    # doses, roads, vases and grammar (#2941)
    (
        re.compile(
            r"(?:daily|weekly|hourly|[bt]\.?i\.?d\.?|q\.?[id]\.?d?\.?|tab(?:let)?s?\.?)\s(?P<short>x\s)"
            r"(?=\d+\s(?:days?|d|weeks?|wks?\.?|months?)(?!\w))"
        ),
        "for ",
    ),
    (re.compile(r"(?<![\w.])(?P<short>p\.\s?r\.\s?n\.)(?!\w)"), "as needed"),
    (re.compile(r"\bin\s(?P<short>dia\.)(?=\s[a-z(\[]|[,;)]|\s*\Z|\s[A-Z][a-z])"), "diameter"),
    (re.compile(r"(?<=\d)(?P<short>\shp)(?![\w/])"), " horsepower"),
    (re.compile(r"(?<![\w.])(?P<short>Hwy\.)(?=\s\d)"), "Highway"),
    (re.compile(r"(?<=[a-z]\s)(?P<short>btw\.)(?=\s(?:[\w.]+\s){1,3}and\s)"), "between"),
    (
        re.compile(r"(?<![\w.])(?P<short>Rep\.\s)(?=(?:[A-Z][\w'\u2019-]*\.?\s){1,3}\([RDI]-)"),
        "Representative ",
    ),
    *(
        (re.compile(rf"(?:(?<=\()|(?<=,\s)){short}(?=\s\d+(?:\.\d+)?\s(?:cm|mm|m|in|ft)\b)"), said)
        for short, said in (
            (r"(?P<short>h\.)", "height"),
            (r"(?P<short>w\.)", "width"),
            (r"(?P<short>l\.)", "length"),
            (r"(?P<short>diam\.)", "diameter"),
        )
    ),
    (re.compile(r"(?<![\w.])(?P<short>ver\.)(?=\s\d)"), "version"),
    (re.compile(r"\b\d+(?:st|nd|rd|th)\s(?P<short>Fl\.)(?=\s[a-z(\[]|[,;)]|\s*\Z)"), "Floor"),
    (re.compile(r"\b[Tt]he\s(?P<short>pl\.)(?=\sof\s)"), "plural"),
    (re.compile(r"\b[Tt]he\s(?P<short>sing\.)(?=\sof\s)"), "singular"),
    (
        re.compile(
            r"\b(?:[Tt]he|[Aa]n|[Tt]his)\s(?P<short>adj\.)"
            r"(?=\s(?:follows|precedes|is|comes|takes|agrees|modifies|has|stands)\s)"
        ),
        "adjective",
    ),
    *_SUNS["en"],
    *_PER_ONE["en"],
    *((re.compile(_TITLED.format(title=title)), f"{said} ") for title, said in _TITLES.items()),
    *(
        (re.compile(_PLAINLY_TITLED.format(title=title)), f"{said} ")
        for title, said in _PLAIN_TITLES.items()
    ),
    (re.compile(r"(?<![\w.])(?P<short>ca?\.)(?=\sAD\s\d)"), "circa"),
    (re.compile(rf"(?<![\w.])1\s(?P<short>tab\.){_TAKEN}"), "tablet"),
    (re.compile(rf"\d\s(?P<short>tabs?\.){_TAKEN}"), "tablets"),
    (_CALIBRATED_YEARS, "calibrated years"),
    (_CALIBRATED_THOUSANDS, "calibrated thousand years"),
    (re.compile(rf"(?P<short>{_CALIBRATED})"), "calibrated"),
    (_CARBON_YEARS, "years"),
    (re.compile(_YEARS_BP + r"(?P<short>BP)(?!\w)"), "before present"),
    (re.compile(r"\bka\s(?P<short>b2k)(?!\w)"), "before the year 2000"),
    _AND_MORE,
    # "7 lbs. 3 oz.", "2 hrs. 30 min." (#2878)
    (re.compile(r"(?<=\d)\slbs?(?P<short>\.)(?=\s\d{1,2}\soz)"), ""),
    (re.compile(r"(?<=\d)\s(?:hrs?|h)(?P<short>\.)(?=\s\d{1,2}\smin)"), ""),
    (re.compile(r"(?<=\d)\smins?(?P<short>\.)(?=\s\d{1,2}\ssec)"), ""),
    (
        re.compile(
            r"(?<=\d)(?P<short>m)(?=\s(?:people|ppl|users|inhabitants|residents|children|women|men"
            r"|workers|voters|adults|jobs|households|customers|copies|refugees|deaths|years)(?!\w))"
        ),
        " million",
    ),
    *(
        (re.compile(rf"(?<=\d)(?P<short>\u00a2/{unit})(?!\w)"), f" cents per {name}")
        for unit, name in (
            ("g", "gram"),
            ("kg", "kilogram"),
            ("L", "litre"),
            ("min", "minute"),
            ("kWh", "kilowatt hour"),
            ("mile", "mile"),
        )
    ),
    # the pace of a run: "4:30 min/mile", "5:30 min/km" (#2878)
    (re.compile(r"(?<=\d:\d\d\smin)(?P<short>/mi(?:le)?)(?!\w)"), " per mile"),
    (re.compile(r"(?<=\d:\d\d\smin)(?P<short>/km)(?!\w)"), " per kilometre"),
    (re.compile(r"(?<=\d\s)(?P<short>figs\.)"), "figures"),
    (re.compile(r"(?<=\bpercentage\s)(?P<short>pts?\.?)(?!\w)"), "points"),
    (re.compile(r"(?<![\w.])(?P<short>no\.)(?=\sof\s)"), "number"),
    (re.compile(r"\b[A-Z][a-z]+\s(?P<short>St\.)(?=\s[a-z(]|[,;)])"), "Street"),
    (re.compile(r"(?<![\w.])(?P<short>bldg\.)"), "building"),
    (re.compile(r"(?<![\w.])(?P<short>govt\.)"), "government"),
    (re.compile(r"(?<![\w.])(?P<short>misc\.)"), "miscellaneous"),
    # growth rates, bars and rooms (#2888)
    (
        re.compile(r"(?:(?<=\d%\s)|(?<=percent\s)|(?<=per\scent\s))(?P<short>q/q|qoq|QoQ)(?!\w)"),
        "quarter over quarter",
    ),
    (
        re.compile(r"(?:(?<=\d%\s)|(?<=percent\s)|(?<=per\scent\s))(?P<short>mom|MoM)(?!\w)"),
        "month over month",
    ),
    (re.compile(r"(?<=\d(?:st|nd|rd|th)\s)(?P<short>mvt\.)"), "movement"),
    (re.compile(r"(?<!\d\s)(?<![\w.])(?P<short>mm\.)(?=\s\d+\s?[\u2013-]\s?\d)"), "measures"),
    (re.compile(r"(?<![\w.])(?P<short>Rm\.)(?=\s\d)"), "Room"),
    (re.compile(r"\b[Vv]ol\.\s[\dIVX]+,\s(?P<short>pt\.)(?=\s[\dIVX])"), "part"),
    # lab reports and news (#2884)
    (re.compile(r"(?<=\d)(?<!/\d)(?<!/\d\d)(?P<short>-in\.)(?=\s[a-z])"), "-inch"),
    (re.compile(r"[$\u00a3\u20ac]\d[\d,.]*(?P<short>/gal)(?!\w)"), " per gallon"),
    (re.compile(r"(?<=\d\s)(?P<short>kn)(?!\w)"), "knots"),
    (re.compile(r"[$\u00a3\u20ac]\d[\d,.]*\s(?P<short>ea\.)"), "each"),
    (re.compile(r"(?<=\d\s)(?P<short>pts)(?=\s\(\d+\s?[mfMF](?!\w))"), "patients"),
    (re.compile(r"\b[nN]\s?=\s?\d+\s(?P<short>pts)(?!\w)"), "patients"),
    (re.compile(r"(?<![\w.])(?P<short>Acc\.\sto)(?!\w)"), "According to"),
    (re.compile(r"(?<![\w.])(?P<short>acc\.\sto)(?!\w)"), "according to"),
    (re.compile(r"(?<![\w.])(?P<short>publ\.)(?=\s(?:in|by|on)\s)"), "published"),
    (re.compile(r"\b[Tt]he\s(?P<short>Pres\.)(?=\sof\s)"), "President"),
    (re.compile(r"\b[Tt]he\s(?P<short>temp\.)(?=\s[a-z])"), "temperature"),
    (re.compile(r"(?<![\d.])1\s(?P<short>equiv\.)"), "equivalent"),
    (re.compile(r"(?<=\d\s)(?<!(?<![\d.])1\s)(?P<short>equiv\.)"), "equivalents"),
    (re.compile(r"(?<![\w.])(?P<short>M\.p\.)(?=:?\s\d)"), "Melting point"),
    (re.compile(r"(?<![\w.])(?P<short>m\.p\.)(?=:?\s\d)"), "melting point"),
    (re.compile(r"(?<![\w.])(?P<short>para\.)(?=\s\d)"), "paragraph"),
    # "$1.2M/yr", "WWII", "9am-5pm" (#2882)
    *(
        (
            re.compile(rf"[$\u00a3\u20ac]\d[\d,.]*(?P<short>\s?(?:{sign})/{per})(?!\w)"),
            f" {great} per {name}",
        )
        for sign, great in (("[kK]", "thousand"), ("[mM]n?", "million"), ("bn|[bB]", "billion"))
        for per, name in (("(?:yr|year)", "year"), ("(?:mo|month)", "month"), ("day", "day"))
    ),
    (re.compile(r"(?<!\w)(?P<short>WW(?:II|2))(?!\w)"), "World War Two"),
    (re.compile(r"(?<!\w)(?P<short>WW(?:I|1))(?!\w)"), "World War One"),
    (
        re.compile(
            r"(?:(?<=\d[ap]m)|(?<=\d\s[ap]m))(?P<short>-)(?=\d{1,2}(?::\d\d)?\s?[ap]m(?!\w))"
        ),
        " to ",
    ),
    # "the 3rd pers. sg.", "300/sq mi" (#2880)
    (re.compile(r"(?<=(?:st|nd|rd)\s)(?P<short>pers\.\ssg\.)"), "person singular"),
    (re.compile(r"(?<=(?:st|nd|rd)\s)(?P<short>pers\.\spl\.)"), "person plural"),
    # "3x/week", "3-4x/week" (#2898)
    (
        re.compile(rf"(?<![\w.,/^])\d{{1,2}}(?P<short>-)(?=\d{{1,2}}[ \u00a0]?[x\u00d7]/{_EACH})"),
        " to ",
    ),
    (
        re.compile(rf"(?<![\w.,/^])\d{{1,2}}(?P<short>[ \u00a0]?x/)(?={_EACH})"),
        " times per ",
    ),
    # ... whose "\u00d7" is the units step's
    (re.compile(rf"(?:(?<=\d\u00d7)|(?<=\d[ \u00a0]\u00d7))(?P<short>/)(?={_EACH})"), "per "),
    # "\u00a330/sq ft", "30 USD per sq ft" (#2895)
    *(
        (
            re.compile(rf"(?:(?<=\d)|(?<=\b[A-Z]{{3}}))(?P<short>/sq\.?\s{unit})(?!\w)"),
            f" per square {one}",
        )
        for unit, one in _ONE_SQUARE.items()
    ),
    *(
        (re.compile(rf"(?<=\bper\s)(?P<short>sq\.?\s{unit})(?!\w)"), f"square {one}")
        for unit, one in _ONE_SQUARE.items()
    ),
    # but "2nd Ed. by", "Rev. Ed. by"
    (
        re.compile(
            r"(?<![\w.])(?<!\d(?:st|nd|rd|th)\s)(?<!\b[A-Z][a-z]{2}\.\s)(?P<short>Ed\.)(?=\sby\s)"
        ),
        "Edited",
    ),
    (re.compile(r"(?<=,\s)(?P<short>ed\.)(?=\sby\s)"), "edited"),
    (re.compile(r"(?<![\w.])(?P<short>Qty\.)(?=\s\d)"), "Quantity"),
    (re.compile(r"(?<![\w.])(?P<short>qty\.)(?=\s\d)"), "quantity"),
    # "$15/head" (#2876)
    (
        re.compile(
            r"[$\u00a3\u20ac]\d[\d,.]*(?P<short>/)(?=(?:head|person|night|child|adult|student|patient"
            r"|guest|capita|household|barrel|share)(?!\w))"
        ),
        " per ",
    ),
    # "5 ft. 3 in. of rain": neither full stop ends a sentence (#2870)
    (re.compile(r"(?<=\d\sft)(?P<short>\.)(?=\s(?:\d|1[01])\sin(?!\w))"), ""),
    (
        re.compile(
            r"\b(?:ft\.?|feet)\s(?:[02-9]|1[01])\s(?P<short>in\.)"
            r"(?=\s(?!(?:long|wide|thick|tall|high|deep|across|in\sdiameter)\b)[a-z])"
        ),
        "inches",
    ),
    (
        re.compile(
            r"\b(?:ft\.?|feet)\s1\s(?P<short>in\.)"
            r"(?=\s(?!(?:long|wide|thick|tall|high|deep|across|in\sdiameter)\b)[a-z])"
        ),
        "inch",
    ),
    # "the pt. was seen", "500 mg PO", "fol. 12r-13v" (#2870)
    (re.compile(r"(?<=\b[Tt]he\s)(?P<short>pt\.)(?=\s(?!of\b)[a-z])"), "patient"),
    (re.compile(rf"{_DOSED}(?P<short>PO)(?!\w)"), "by mouth"),
    (re.compile(rf"{_DOSED}(?P<short>IV)(?!\w|\s(?:and|or|to)\s[IVX])"), "intravenously"),
    (re.compile(rf"(?<![\w.])(?P<short>fol\.|f\.)(?=\s?{_LEAF}(?!\s?[\u2013-]\s?\d))"), "folio"),
    (re.compile(rf"(?<![\w.])(?P<short>Fol\.)(?=\s?{_LEAF}(?!\s?[\u2013-]\s?\d))"), "Folio"),
    (re.compile(rf"(?<![\w.])(?P<short>fols\.|ff\.)(?=\s?{_LEAF})"), "folios"),
    (
        re.compile(rf"(?<![\w.])(?P<short>fol\.|f\.)(?=\s?{_LEAF}\s?[\u2013-]\s?\d)"),
        "folios",
    ),
    (re.compile(rf"(?<!\w){_LEAF}(?P<short>\s?[\u2013-]\s?)(?={_LEAF})"), " to "),
    (re.compile(r"(?<![\w.])(?P<short>a\.\s?k\.\s?a\.|aka\.?)(?!\w)"), "also known as"),
    (re.compile(r"(?<=\d(?:st|nd|rd|th)\s)(?P<short>[Gg]en\.?)(?=\s[a-zA-Z])"), "generation"),
    (re.compile(r"(?<=\()(?P<short>trans\.\s)(?=[A-Z])"), "translated by "),
    # "the #1 cause", "1st-3rd grade" (#2832)
    (re.compile(r"(?<![\w&#/])(?P<short>#)(?=[1-9]\d{0,2}(?![\w.,/-]\w|\w))"), "number "),
    (
        re.compile(r"(?<![\w-])\d+(?:st|nd|rd|th)(?P<short>-)(?=\d+(?:st|nd|rd|th)(?![\w-]))"),
        " to ",
    ),
    # "Univ. of Oslo", "Dept. of Health", "No. of patients", "Vit. D" (#2828)
    (re.compile(r"(?<![\w.])(?P<short>Univ\.)(?=\sof\s)"), "University"),
    (re.compile(r"(?<![\w.])(?P<short>Dept\.)(?=\sof\s)"), "Department"),
    (re.compile(r"(?<![\w.])(?P<short>dept\.)(?=\sof\s)"), "department"),
    (re.compile(r"(?<![\w.])(?P<short>No\.)(?=\sof\s)"), "Number"),
    # glued to its number the voice says the word "no" (#3039)
    (re.compile(r"(?<![\w.])(?P<short>No\.)(?=[1-9]\d{0,4}(?![\w/]|\.\d))"), "Number "),
    (re.compile(r"(?<=,\s)(?P<short>no\.)(?=[1-9]\d{0,4}(?![\w/]|\.\d))"), "number "),
    (re.compile(r"(?<![\w.])(?P<short>Vit\.\s)(?=[A-EK]\d{0,2}(?!\w))"), "Vitamin "),
    (re.compile(r"(?<![\w.])(?P<short>vit\.\s)(?=[A-EK]\d{0,2}(?!\w))"), "vitamin "),
    # "excl. VAT", "1.2 bn euros", "2-3x per week" (#2824)
    (re.compile(r"(?<![\w.])(?P<short>excl\.[ \u00a0])(?=\w)"), "excluding "),
    (re.compile(r"(?<![\w.])(?P<short>Excl\.[ \u00a0])(?=\w)"), "Excluding "),  # (#2826)
    (re.compile(r"(?<![\w.])(?P<short>repr\.)(?=[ \u00a0](?:1[5-9]|20)\d\d(?!\d))"), "reprinted"),
    (re.compile(r"(?<![\w.])(?P<short>bk\.)(?=[ \u00a0]\d)"), "book"),
    (re.compile(r"(?<![\w.])(?P<short>Bk\.)(?=[ \u00a0]\d)"), "Book"),
    (
        re.compile(
            r"(?<![\w.,])\d+(?:[.,]\d+)*(?P<short>[ \u00a0]bn(?:\.(?=\s[a-z]))?)(?![\w/^-])"
        ),
        " billion",
    ),
    (
        re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)*(?P<short>[ \u00a0]mn\.)(?=\s[a-z])"),
        " million",
    ),
    (
        re.compile(
            r"\b[Pp]op(?:\.|ulation)\s(?:of\s)?\d+(?:\.\d+)?"
            r"(?P<short>[ \u00a0]m)(?![\w/^\u00b2\u00b3])"
        ),
        " million",
    ),
    (re.compile(rf"(?<![\w.,/^])\d{{1,2}}(?P<short>-)(?=\d{{1,2}}[ \u00a0]?x{_OFTEN})"), " to "),
    (
        re.compile(rf"(?<![\w.,/^])\d{{1,2}}[\u2013-]\d{{1,2}}(?P<short>[ \u00a0]?x){_OFTEN}"),
        " times",
    ),
    # "5 in. long", never the end of a sentence (#2822)
    (
        re.compile(
            r"(?<=[\d\u00bc-\u00be][ \u00a0])(?P<short>in\.)"
            r"(?=[ \u00a0](?:long|wide|thick|tall|high|deep|across|in[ \u00a0]diameter)(?!\w))"
        ),
        "inches",
    ),
    # "(ll. 12-15)", "Act 3, Sc. 2", "1/10th the size", "50\u00a2" (#2819)
    (
        re.compile(r"(?<![\w.])(?P<short>ll\.)(?=[ \u00a0]?\d+[ \u00a0]?[\u2013-][ \u00a0]?\d)"),
        "lines",
    ),
    (
        re.compile(r"\bAct[ \u00a0][\dIV]+,[ \u00a0](?P<short>[Ss]c\.)(?=[ \u00a0]?[\dIVXivx])"),
        "Scene",
    ),
    (re.compile(r"(?<![\w/.,-])(?P<short>1/10th)(?![\w/-])"), "one tenth"),
    (re.compile(r"(?<![\w/.,-])(?P<short>1/100th)(?![\w/-])"), "one hundredth"),
    (
        re.compile(
            r"(?<![\w.,])(?!1\u00a2)\d{1,2}(?:\.\d{1,3})?(?P<short>\s?\u00a2)(?!\w|/[a-zA-Z])"
        ),
        " cents",
    ),
    # "09:30 h", "the 2nd/3rd grade" (#2771)
    (re.compile(r"(?<=\d:\d\d\s)(?P<short>h)(?![\w/])"), "hours"),
    (
        re.compile(r"(?<![\w/])\d+(?:st|nd|rd|th)(?P<short>/)(?=\d+(?:st|nd|rd|th)(?![\w/]))"),
        " and ",
    ),
    # "c. 30% of men", "c. 500 BC", "Louis XIV (r. 1643-1715)", "5% y/y", "800 m a.s.l." (#2776)
    (
        re.compile(
            r"(?<![\w.])(?<!\d[a-z]{2}\s)(?P<short>c\.\s?)"
            r"(?=\d[\d,.]*(?:\s?%|k?\s(?:percent|per cent|BCE?|AD|CE|years|people|men|women"
            r"|ppl\.|children|soldiers|inhabitants|patients|copies|members|deaths)(?!\w)))"
        ),
        "circa ",
    ),
    (re.compile(r"(?<=\()(?P<short>r\.\s)(?=[1-9]\d{2,3}(?!\d|[.,]\d))"), "reigned "),
    (
        re.compile(r"(?:(?<=\d%\s)|(?<=percent\s)|(?<=per\scent\s))(?P<short>y/y|yoy|YoY)(?!\w)"),
        "year over year",
    ),
    (re.compile(r"(?<=[a-z]\s)(?P<short>a\.\s?s\.\s?l\.)(?!\w)"), "above sea level"),
    # water, fields, animals and flight (#2982)
    (
        re.compile(
            r"\d\s?(?:m|ft|metres|meters|feet|foot)\s(?P<short>a\.\s?g\.\s?l\.|agl|AGL)(?!\w)"
        ),
        "above ground level",
    ),
    (
        re.compile(
            r"\d\s?(?:m|ft|metres|meters|feet|foot)\s(?P<short>b\.\s?g\.\s?l\.|bgl|BGL)(?!\w)"
        ),
        "below ground level",
    ),
    (
        re.compile(
            r"\d\s?(?:bu\.?|lbs?|oz|kg|g|t|tons?|tonnes?|gal|plants?|trees?|seeds?|head|cows?)(?P<short>/ac)(?![\w/^]|\.\s[a-z(]|\.[,;)])"
        ),
        " per acre",
    ),
    (
        re.compile(
            r"\d\s?(?:bu\.?|lbs?|oz|kg|g|t|tons?|tonnes?|gal|plants?|trees?|seeds?|head|cows?)(?P<short>/ac\.)(?=\s[a-z(]|[,;)])"
        ),
        " per acre",
    ),
    (
        re.compile(
            r"(?<![\w.,/-])1\s(?P<short>ac)(?=(?:\s(?:[(\[]|(?:of|and|or|in|with|were|was|is|are|at|per|plots?|fields?|farms?|sites?|lots?|parcels?|tracts?)(?!\w))|[,;:)])|\.(?:\s*\Z|\s[A-Z]))"
        ),
        "acre",
    ),
    (
        re.compile(
            r"(?<![\w.,/-])(?!1\s)\d[\d.,]*\s(?P<short>ac)(?=(?:\s(?:[(\[]|(?:of|and|or|in|with|were|was|is|are|at|per|plots?|fields?|farms?|sites?|lots?|parcels?|tracts?)(?!\w))|[,;:)])|\.(?:\s*\Z|\s[A-Z]))"
        ),
        "acres",
    ),
    (
        re.compile(
            r"(?<![\w.,/-])1\s(?P<short>ac\.)(?=(?:\s(?:[(\[]|(?:of|and|or|in|with|were|was|is|are|at|per|plots?|fields?|farms?|sites?|lots?|parcels?|tracts?)(?!\w))|[,;:)]))"
        ),
        "acre",
    ),
    (
        re.compile(
            r"(?<=\d\s)(?P<short>cmol(?:\(\+\)|c)(?:/kg|\skg\s?(?:[-\u2212\u2013]1|\u207b\u00b9)))(?!\w)"
        ),
        "centimoles of charge per kilogram",
    ),
    (re.compile(r"\d\s?(?:km|m|cm|mm|\u00b5m|\u03bcm|nm)(?P<short>/px)(?!\w)"), " per pixel"),
    (re.compile(r"(?<![\w.,/-])\d{1,3}(?P<short>-y)(?=-old(?!\w))"), "-year"),
    # computing, economics, theology (#2984)
    (
        re.compile(r"(?<![\w.])(?P<short>[Vv]al\.)(?=\s(?:acc|loss|accuracy|set|error)(?!\w))"),
        "validation",
    ),
    (
        re.compile(
            r"\b(?:[Tt]op-\d+|[Oo]verall|[Vv]al\.|[Vv]alidation|[Tt]est|[Tt]rain|[Tt]raining|[Mm]ean|[Bb]alanced|[Cc]lassification|[Bb]est)\s(?P<short>acc\.)(?=\s(?:[a-z(\[\d$€£]|US\$)|[,;)])"
        ),
        "accuracy",
    ),
    (re.compile(r"(?<![\w.])(?P<short>coeff\.)(?=\s(?:[a-z(\[=\d$€£]|US\$)|[,;)])"), "coefficient"),
    (re.compile(r"(?<![\w.])(?P<short>coeffs\.)(?=\s[a-z(=]|[,;)])"), "coefficients"),
    (
        re.compile(r"(?:m/m|q/q|y/y|over\s(?:month|quarter|year)),?\s(?P<short>s\.a\.)(?!\w)"),
        "seasonally adjusted",
    ),
    (
        re.compile(
            r"\d\s(?P<short>pts)(?=\s(?:higher|lower|above|below|more|less|better|worse|ahead|behind)(?!\w))"
        ),
        "points",
    ),
    (
        re.compile(
            r"(?<![\d.,])1\s(?P<short>pt)(?=\s(?:higher|lower|above|below|more|less|better|worse|ahead|behind)(?!\w))"
        ),
        "point",
    ),
    (re.compile(r"\d\s?(?P<short>tok/s)(?!\w)"), "tokens per second"),
    (re.compile(r"\bST\s(?:I{1,3}(?:-I{1,2})?|Suppl\.),?\s(?P<short>q\.)(?=\s\d)"), "question"),
    (re.compile(r"\bq\.\s\d{1,3},\s(?P<short>a\.)(?=\s\d)"), "article"),
    (re.compile(r"\bq\.\s\d{1,3},\s(?P<short>aa\.)(?=\s\d)"), "articles"),
    # rocks, stars, languages and manuscripts (#2979)
    (
        re.compile(
            r"\b(?:old|[Aa]ges?|aged|dated|zircons?|gneiss(?:es)?|granites?|crust|cratons?|million\syears|billion\syears|Archa?ean|Proterozoic)\b(?:[^.;!?]|\.(?!\s[A-Z][a-z])){0,90}?\d\s?(?P<short>Ga)(?!\w|\s?(?:%|content|doping|atoms?|ions?))"
        ),
        "billion years",
    ),
    (
        re.compile(
            r"\b(?:old|[Aa]ges?|aged|dated|zircons?|gneiss(?:es)?|granites?|crust|cratons?|million\syears|billion\syears|Archa?ean|Proterozoic)\b(?:[^.;!?]|\.(?!\s[A-Z][a-z])){0,90}?\d\s?Ga\b(?:[^.;!?]|\.(?!\s[A-Z][a-z])){0,90}?\d\s?(?P<short>Ga)(?!\w|\s?(?:%|content|doping|atoms?|ions?))"
        ),
        "billion years",
    ),
    (
        re.compile(
            r"(?<=\d\s)(?P<short>Ga)(?=\s(?:old|ago|zircons?|gneiss(?:es)?|crust|granites?|rocks?)(?!\w))"
        ),
        "billion years",
    ),
    (
        re.compile(
            r"\b(?:magnitudes?|brightness|[UBVRIJHK]-band)\b(?:[^.;!?]|\.(?!\s[A-Z][a-z])){0,90}?\d\s(?P<short>mag)(?!\w)"
        ),
        "magnitudes",
    ),
    (re.compile(r"(?<=\d%\s)(?P<short>CrI)(?!\w)"), "credible interval"),
    (re.compile(r"(?<=\d%\s)(?P<short>CrIs)(?!\w)"), "credible intervals"),
    (re.compile(r"(?<![\w.,/])\d(?:\.\d)?(?P<short>/)(?=(?:5|10)\sstars?(?!\w))"), " out of "),
    (
        re.compile(
            r"\b(?:masc\.|fem\.|neut\.|masculine|feminine|neuter)\s(?P<short>sg\.)(?!\s*\Z|\s[A-Z]|\w)"
        ),
        "singular",
    ),
    (
        re.compile(
            r"\b(?:masc\.|fem\.|neut\.|masculine|feminine|neuter)\s(?P<short>sg)(?=\.(?:\s*\Z|\s[A-Z]))"
        ),
        "singular",
    ),
    (
        re.compile(
            r"\b(?:masc\.|fem\.|neut\.|masculine|feminine|neuter)\s(?P<short>pl\.)(?!\s*\Z|\s[A-Z]|\w)"
        ),
        "plural",
    ),
    (
        re.compile(
            r"\b(?:masc\.|fem\.|neut\.|masculine|feminine|neuter)\s(?P<short>pl)(?=\.(?:\s*\Z|\s[A-Z]))"
        ),
        "plural",
    ),
    (re.compile(r"(?<![\w.])(?P<short>1\s?sg\.)(?!\s*\Z|\s[A-Z]|\w)"), "first person singular"),
    (re.compile(r"(?<![\w.])(?P<short>1\s?sg)(?=\.(?:\s*\Z|\s[A-Z]))"), "first person singular"),
    (re.compile(r"(?<![\w.])(?P<short>1\s?pl\.)(?!\s*\Z|\s[A-Z]|\w)"), "first person plural"),
    (re.compile(r"(?<![\w.])(?P<short>1\s?pl)(?=\.(?:\s*\Z|\s[A-Z]))"), "first person plural"),
    (re.compile(r"(?<![\w.])(?P<short>2\s?sg\.)(?!\s*\Z|\s[A-Z]|\w)"), "second person singular"),
    (re.compile(r"(?<![\w.])(?P<short>2\s?sg)(?=\.(?:\s*\Z|\s[A-Z]))"), "second person singular"),
    (re.compile(r"(?<![\w.])(?P<short>2\s?pl\.)(?!\s*\Z|\s[A-Z]|\w)"), "second person plural"),
    (re.compile(r"(?<![\w.])(?P<short>2\s?pl)(?=\.(?:\s*\Z|\s[A-Z]))"), "second person plural"),
    (re.compile(r"(?<![\w.])(?P<short>3\s?sg\.)(?!\s*\Z|\s[A-Z]|\w)"), "third person singular"),
    (re.compile(r"(?<![\w.])(?P<short>3\s?sg)(?=\.(?:\s*\Z|\s[A-Z]))"), "third person singular"),
    (re.compile(r"(?<![\w.])(?P<short>3\s?pl\.)(?!\s*\Z|\s[A-Z]|\w)"), "third person plural"),
    (re.compile(r"(?<![\w.])(?P<short>3\s?pl)(?=\.(?:\s*\Z|\s[A-Z]))"), "third person plural"),
    (re.compile(r"(?:(?<=\()|(?<=,\s))(?P<short>pst\.)(?=\s[a-z])"), "past tense"),
    (
        re.compile(
            r"\b(?:[Ii]n|[Ff]rom|and|or)\s(?P<short>Gk\.)(?=\s(?:and|or|the|is|it|this|we)(?!\w)|[,;)])"
        ),
        "Greek",
    ),
    (
        re.compile(
            r"\b(?:had|has|have|with|numbered|held)\s(?P<short>c\.\s)(?=\d{1,3}(?:,\d{3})+(?!\d))"
        ),
        "circa ",
    ),
    (re.compile(r"(?<![\w.])(?P<short>c\.\s)(?=\d[\d,]*\sinh\.)"), "circa "),
    (re.compile(r"(?<=\d\s)(?P<short>inh\.)(?!\s*\Z|\s[A-Z]|\w)"), "inhabitants"),
    (re.compile(r"(?<=\d\s)(?P<short>inh)(?=\.(?:\s*\Z|\s[A-Z]))"), "inhabitants"),
    (
        re.compile(
            r"\b(?:has|have|had|with|contains|comprises)\s\d{1,4}\s(?P<short>ff\.)(?!\s*\Z|\s[A-Z]|\w)"
        ),
        "folios",
    ),
    (
        re.compile(
            r"\b(?:has|have|had|with|contains|comprises)\s\d{1,4}\s(?P<short>ff)(?=\.(?:\s*\Z|\s[A-Z]))"
        ),
        "folios",
    ),
    # music, schools (#2975)
    (
        re.compile(
            r"(?<=\b[A-G])(?P<short>\u266d)(?=[\s-](?:minor|major|clarinets?|trumpets?|horns?)(?!\w))"
        ),
        " flat",
    ),
    (re.compile(r"(?<!\w)(?P<short>\u2669\s?=\s?)(?=\d)"), "quarter note equals "),
    (
        re.compile(
            r"\b(?:[Ii]n|[Aa]t|[Ff]rom|[Uu]ntil)\s(?P<short>m\.)(?=\s\d{1,4}(?!\w|[.,]\d|\s?[%/]))"
        ),
        "measure",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Gr\.)(?=\s(?:[1-9]|1[0-2])\s?[\u2013-]\s?\d)"), "Grades"),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Gr\.)(?=\s(?:[1-9]|1[0-2])(?![\w\u2013-]|[.,]\d|\s?[%/\u2013-]))"
        ),
        "Grade",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Yrs\.?)(?=\s\d{1,2}(?!\d))"), "Years"),
    (re.compile(r"(?<=\d\s)(?P<short>cr\.\s?hrs\.)(?!\s*\Z|\s[A-Z]|\w)"), "credit hours"),
    (re.compile(r"(?<=\d\s)(?P<short>cr\.\s?hrs)(?=\.(?:\s*\Z|\s[A-Z]))"), "credit hours"),
    # a key, a work, a school year, a clock time, a compound's constants (#2783)
    (re.compile(r"(?<=\b[A-G])(?P<short>[#♯])(?=[\s-](?:minor|major)(?!\w))"), " sharp"),
    (re.compile(r"(?<![\w.])(?P<short>[Oo]p\.)(?=\s?\d)"), "opus"),
    (re.compile(r"\b[Oo]p\.\s?\d+,?\s(?P<short>[Nn]o\.)(?=\s?\d)"), "number"),
    (re.compile(r"(?<!\w)(?P<short>Yr)(?=\s(?:[1-9]|1[0-3])(?![\w.,]\w))"), "Year"),
    (re.compile(r"(?<=\d:\d\d\s)(?P<short>hrs\.?)(?!\w)"), "hours"),
    (re.compile(r"(?<=\b[Tt]he\s)(?P<short>m\.\s?p\.)(?=\s[a-z\d])"), "melting point"),
    (re.compile(r"(?<=\b[Tt]he\s)(?P<short>b\.\s?p\.)(?=\s[a-z\d])"), "boiling point"),
    (
        re.compile(r"(?<![\w.])(?P<short>temp\.)(?=\s(?:of|was|is|were|at|range|in)(?!\w))"),
        "temperature",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>Temp\.)(?=\s(?:of|was|is|were|at|range|in)(?!\w))"),
        "Temperature",
    ),
    # a mountain, a street, a country's people, a founding year (#2785)
    (re.compile(r"(?<![\w.])(?P<short>Mt\.\s)(?=[A-Z][a-z])"), "Mount "),
    (re.compile(r"(?<=\d(?:st|nd|rd|th)\s)(?P<short>Ave\.)(?!\w)"), "Avenue"),
    (re.compile(r"(?<=\()(?P<short>[Pp]op\.\s)(?=\d)"), "population "),
    (re.compile(r"(?<=\()(?P<short>[Ee]st\.\s)(?=(?:1\d|20)\d\d(?!\d))"), "established "),
    (re.compile(r"(?<=\()(?P<short>[Cc]ont['\u2019]d\.?)(?=\))"), "continued"),
    # a cook's measures, a table's column, a statistic (#2786)
    (re.compile(rf"{_MIXED}\s(?P<short>tbsps?\.?)(?!\w)"), "tablespoons"),
    (re.compile(rf"{_MIXED}\s(?P<short>tsps?\.?)(?!\w)"), "teaspoons"),
    (re.compile(r"(?<![\d.,/])(?:1|\d/\d)\s(?P<short>tbsp\.?)(?!\w)"), "tablespoon"),
    (re.compile(r"(?<![\d.,/])(?:1|\d/\d)\s(?P<short>tsp\.?)(?!\w)"), "teaspoon"),
    (re.compile(r"(?<![\d.,/])(?!1\s)\d[\d.]*\s(?P<short>tbsps?\.?)(?!\w)"), "tablespoons"),
    (re.compile(r"(?<![\d.,/])(?!1\s)\d[\d.]*\s(?P<short>tsps?\.?)(?!\w)"), "teaspoons"),
    (re.compile(r"(?<![\w.])(?P<short>col\.)(?=\s\d)"), "column"),
    (re.compile(r"(?<![\w.])(?P<short>[Aa]dj\.\s?)(?=R|r(?:\u00b2|\^2))"), "adjusted "),
    # "60% RH", "3 Gt CO2-eq" (#2779)
    (re.compile(r"(?:(?<=\d%\s)|(?<=percent\s))(?P<short>RH|rh)(?!\w)"), "relative humidity"),
    (re.compile(r"(?<=\bCO[2₂])(?P<short>[-\s]?eq\.?|e)(?!\w)"), " equivalent"),
    # "a risk of 1/1,000", "72 bpm", "fn. 5" (#2772)
    (
        re.compile(
            r"(?<![\w/.,])1(?P<short>/)(?=\d{1,3}(?:,\d{3})+(?!\w|[,./]\d|/|\s(?:scale|sec|mm|s\b)"
            r"|\sof\s(?:the|an?|its)\b))"
        ),
        " in ",
    ),
    (re.compile(r"(?<=\d\s)(?P<short>bpm)(?!\w)"), "beats per minute"),
    (re.compile(r"(?<![\w.])(?P<short>fn\.)(?=\s\d)"), "footnote"),
    (re.compile(r"(?<![\w.])(?P<short>fns\.)(?=\s\d)"), "footnotes"),
    (re.compile(r"(?<![\w/])(?P<short>w/o(?:ut)?)(?=\s[^\W_])"), "without"),
    (re.compile(r"(?:(?<=\sand\s)|(?<=\sor\s))(?P<short>w/o)(?=\Z|[.,;)](?!\w))"), "without"),
    # not "w/w", "w/v" (by weight) nor "5 w/ 3"
    (re.compile(r"(?<![\w/])(?<!\d\s)(?P<short>w/\s)(?=[^\W\d_][^\W_]|\d)"), "with "),
    (re.compile(r"(?<![\w/])(?<!\d\s)(?P<short>w/)(?=[^\W\d_]{4})(?!out\b)"), "with "),
    (re.compile(r"(?<![\w.])(?P<short>ppl\.)(?!\w)"), "people"),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Suppl?\.\s)(?=(?:Tables?|Tabs?\.|Fig(?:ure)?s?(?!\w)|Materials?"
            r"|Methods|Data|Notes?|Files?|Information)(?!\w))"
        ),
        "Supplementary ",
    ),
    # "stirred at r.t.", "the melting pt.", "see st. 3" (#2918)
    (re.compile(r"\b(?:at|to|from|below|above)\s(?P<short>r\.\s?t\.)(?!\w)"), "room temperature"),
    # "stirred at RT for 2 h", "10 mg/kg b.w.", "p.o. or i.v. daily" (#3088)
    (
        re.compile(rf"\b{_KEPT_EN}\b[^.;()]{{0,40}}?\s(?:at|to)\s(?P<short>RT|rt)(?!\w)"),
        "room temperature",
    ),
    (
        re.compile(
            r"\b(?:at|to)\s(?P<short>RT|rt)(?=\sovernight|\sfor\s\d[\d.\u2013-]*\s?(?:h|min|d|hours?"
            r"|minutes?|days?)(?!\w)|\s\(\d)"
        ),
        "room temperature",
    ),
    (re.compile(rf"{_PER_KILOGRAM_EN}(?P<short>b\.\s?w\.)(?=\s[a-z(\d]|[,;)])"), "body weight"),
    (re.compile(rf"{_PER_KILOGRAM_EN}(?P<short>b\.\s?w)(?=\.(?:\s*\Z|\s[A-Z]))"), "body weight"),
    (re.compile(rf"{_PER_KILOGRAM_EN}(?P<short>bw|BW)(?!\w)"), "body weight"),
    (
        re.compile(
            r"(?<!\w)(?:p\.\s?o\.|i\.\s?p\.|s\.\s?c\.|i\.\s?m\.|orally|by\smouth|intraperitoneally"
            r"|subcutaneously)\s(?:or|and)\s(?P<short>i\.\s?v\.)(?=\s[a-z(]|[,;)])"
        ),
        "intravenously",
    ),
    (
        re.compile(r"\b(?:[Mm]elting|[Bb]oiling|[Ff]reezing|[Ff]lash)\s(?P<short>pt\.)(?!\w)"),
        "point",
    ),
    (
        re.compile(r"(?:\b(?:[Ss]ee|[Ii]n|and)\s|\bcf\.\s|\()(?P<short>st\.)(?=\s\d{1,2}(?!\d))"),
        "stanza",
    ),
    (re.compile(r"(?<![\w.])(?P<short>sts\.)(?=\s\d)"), "stanzas"),
    # after a name's own number: "an A100 w/ 80 GB", "GPT-4 w/ 8 heads" (#2912)
    (
        re.compile(r"\b[A-Za-z]+-?\d{1,4}\s(?P<short>w/\s)(?=[^\W\d_][^\W_]|\d)"),
        "with ",
    ),
    (re.compile(r"(?<![\w/])(?P<short>w/in)(?![\w/-])"), "within"),
    # "sig." where what follows tells its form
    (
        re.compile(
            r"(?<![\w.])(?P<short>sig\.)(?=\s(?:different|higher|lower|greater|larger|smaller|more"
            r"|less|better|worse|correlated|associated|related|increased|decreased|improved"
            r"|reduced)(?!\w))"
        ),
        "significantly",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>sig\.)(?=\s(?:at|difference|effect|increase|decrease"
            r"|interaction|correlation|predictor|result|main|change|improvement)s?(?!\w))"
        ),
        "significant",
    ),
    (re.compile(r"(?<![\w.])(?P<short>sig\.)(?=\slevels?(?!\w))"), "significance"),
    (
        re.compile(r"\b(?:is|are|was|were|not|be|been)\s(?P<short>sig\.)(?=\s?[(,;])"),
        "significant",
    ),
    (re.compile(r"(?<![\w.])(?P<short>coef\.)(?!\w)"), "coefficient"),
    (re.compile(r"(?<![\w.])(?P<short>coefs\.)(?!\w)"), "coefficients"),
    # before a sign another step reads as words ("w/ \u22653"), as a second run sees it; a space
    # there is that step's (#2860)
    (re.compile(rf"(?<![\w/])(?<!\d\s)(?P<short>w/)(?=\s{_SIGN_AND_NUMBER})"), "with"),
    (re.compile(rf"(?<![\w/])(?<!\d\s)(?P<short>w/)(?={_SIGN_AND_NUMBER})"), "with "),
    (re.compile(rf"(?:(?<=\d\s)|{_AFTER_A_COUNT})(?P<short>mos\.)"), "months"),
    # "max. 5 days", "max. temperature", "min. 3 weeks", but "at min. 3" and "5 min." (#2835)
    (re.compile(r"(?<![\w.])(?P<short>max\.)(?=\s(?:\d|[a-z]{3}))"), "maximum"),
    (re.compile(r"(?<![\w.])(?P<short>Max\.)(?=\s\d)"), "Maximum"),
    (
        re.compile(r"(?<![\w.])(?<!\d\s)(?<!\b[Aa]t\s)(?<!\bper\s)(?P<short>min\.)(?=\s\d)"),
        "minimum",
    ),
    (
        re.compile(
            r"(?:(?<=[%\d]\s)|(?<=percent\s)|(?<=per\scent\s)"
            r"|(?<=[mb]illion\s)|(?<=\d[mkMKB]\s)|(?<=\dbn\s))(?P<short>p\.\s?a\.)"
        ),
        "per year",
    ),
    (re.compile(r"(?<![\w.])(?<!\d[a-z]{2}\s)(?P<short>c\.\s?)(?=(?:1\d|20)\d\d\b)"), "circa "),
    (
        re.compile(
            r"(?<=\d(?:st|nd|rd|th)[\s-])(?P<short>c(?:ent)?\.)(?!\s?\d|\s?(?:A\.?D|B\.?C|C\.?E))"
        ),
        "century",
    ),
    (
        re.compile(
            r"(?<=\d(?:st|nd|rd|th)[\s-])(?P<short>c(?:ent)?\.\s)(?=(?:A\.?D|B\.?C|C\.?E)(?!\w))"
        ),
        "century ",
    ),
)
_LIFE_YEAR = (
    r"(?:c\.\s?|ca\.\s?|circa\s)?(?:\d{1,2}\s[A-Z][a-z]+\s|[A-Z][a-z]+\s\d{1,2},\s)?"
    r"(?:1\d|20)\d\d\b"
)
_LIFE = re.compile(rf"(?P<lead>[(;,]\s?)(?P<short>[bd]\.\s?)(?={_LIFE_YEAR})")
# "He was b. 1879 in Ulm and d. 1955." (#2935)
_WAS_BORN = re.compile(rf"\b(?:was|were)\s(?P<short>b\.\s?)(?={_LIFE_YEAR})")
_AND_DIED = re.compile(
    rf"\b(?:b\.|born)\s?{_LIFE_YEAR}[^.;()]{{0,40}}\sand\s(?P<short>d\.\s?)(?={_LIFE_YEAR})"
)
_BORN = {"b": "born ", "d": "died "}

# a book's extent: "300 S. m. 20 Abb. u. 5 Tab."; a label has its number after it ("Abb. 3")
_BOOK = {"S.": "Seiten", "m.": "mit", "Abb.": "Abbildungen", "Tab.": "Tabellen"}
_COUNTED = r"(?:zahlr\. |\d+ )(?:farb\. )?(?:Abb|Tab)\."
_EXTENT = re.compile(
    r"(?<=\d )(?P<short>(?:Abb|Tab)\.)(?!\s?\d)"
    rf"|(?<=\d )(?P<pages>S\.)(?=,? (?:(?:m\.|mit|u\.|und) )?{_COUNTED})"
    rf"|(?<=\d S\. )(?P<with>m\.)(?= {_COUNTED})"
)

# "11 Kapitel I Abb.": the numeral is read "1", and a second run counts by it (#3034)
_EXTENT_AFTER_ROMAN = re.compile(
    r"\d (?:Kapitel|Abschnitt|Teil|Band) [IVXLC]+ (?P<short>(?:Abb|Tab)\.)(?!\s?\d)"
)

# ... but the number of a power, a source or a label counts nothing: "10 hoch 2 Abb.", "Quelle 1
# Abb.", "Kapitel 2 Abb.", "Kapitel 2 und 3 Abb.", "S. 3 Abb." (#2860)
_NO_COUNT = re.compile(
    r"\b(?:hoch|Quellen?|Konfidenzintervalle?)"
    r"(?:,? (?:\d+|minus|Komma|bis|und|oder|beziehungsweise))+ \Z"
    r"|(?<!\d )\b(?:Kapitel|Kap\.|Abschnitt|Tabelle|Tab\.|Abbildung|Abb\.|Teil|Band|Bd\.|Nummer"
    r"|Phase|Stufe|Stadium|Typ|Grad|Klasse|Gruppe|Serie|Fall|Nr\.)"
    r" \d+(?:(?:,| und| oder| bis|,? beziehungsweise) \d+)* \Z"
    r"|(?<!\d )\b(?:Seiten?|S\.) \d+(?: ?[\u2013-] ?\d+| bis \d+)? \Z"
)


# a person's title, a week, a death and a count with no number before it (#2753); "Fr., 5.3."
# and "Fr. 5.3." are the day
# "i. v." starts no longer form, but another way or "u." may follow it: "p. o. u. i. v."
_NO_LONGER = r"(?!\s?(?!u\.|p\.\s?o\.|i\.\s?[vm]\.|s\.\s?c\.|v\.\s?Chr|z\.\s?Hd)[^\W\d]\.)"
_MONTHS = "Januar|Februar|März|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember"
_A_TITLE = r"(?:Dr|Prof|Dipl|Mag)\."
# a name after a short form, and no new sentence: "Bhf. Zoo", but "am Bhf. Dort"
_A_NAME = (
    r"(?!(?:Der|Die|Das|Dem|Den|Er|Sie|Es|Wir|Ich|Man|Dann|Danach|Dort|Da|Hier|In|Im|Am|An|Auf"
    r"|Ein|Eine|Einen|Einem|Auch|Doch|Und|Aber|Als|Nach|Von|Vom|Mit|Für|Bei|Seit|Sein|Seine|Ihr"
    r"|Ihre|Diese[rsnm]?|Alle|Wenn|Weil|So|Nun|Heute|Später|Zu|Zum|Zur|Um|Bis|Ab|Aus)\b)"
    r"[A-ZÄÖÜ][a-zäöüß]"
)
_FORMER = (
    r"\b(?:Oberst|Oberstleutnant|Oberstlt\.|Hauptmann|Hptm\.|Major|Maj\.|Leutnant|Lt\.|Olt\.|Gen\."
    r"|Admiral|Botschafter(?:in)?"
    r"|Direktor(?:in)?|Richter(?:in)?|Bürgermeister(?:in)?|General\w*|\w*[Mm]inister(?:in)?"
    r"|\w*[Kk]anzler(?:in)?|\w*[Pp]räsident(?:in)?|Staatssekretär(?:in)?)\s"
)
_ON_A_DATE = r"(?=\s\d{1,2}\.\s?(?:\d{1,2}\.|Jan|Feb|März|Apr|Mai|Jun|Jul|Aug|Sep|Okt|Nov|Dez))"
_TENSES = (
    ("Pr\u00e4s", "Pr\u00e4sens"),
    ("Pr\u00e4t", "Pr\u00e4teritum"),
    ("Perf", "Perfekt"),
    ("Fut", "Futur"),
)
_OF_A_MAN = (
    r"\b(?:[Dd]er|[Dd]e[nm]|[Ii]m|[Vv]om|[Zz]um|[Bb]eim|[Ee]in|[Ee]ine[nm]|[Aa]m|[Dd]iese[rnm]"
    r"|[Aa]nderen)\s"
)
_WHO_PRINTS = "(?:Wissensch|Akadem|Univers|Autor|Buch|Kunst|Zeitschr|Nation)"
_GERMAN: tuple[tuple[re.Pattern[str], str], ...] = (
    # Datenbl\u00e4tter und Preislisten (#3052)
    (
        re.compile(r"\d\s?(?:\u20ac|Euro)(?P<short>/)(?=(?:Nutzer|Person|Sitzplatz|Lizenz)(?!\w))"),
        " pro ",
    ),
    (
        re.compile(
            rf"\d\s?(?:\u20ac|Euro)/(?:Nutzer|Person|Sitzplatz|Lizenz)(?P<short>/)(?={_JE})"
        ),
        " pro ",
    ),
    (re.compile(r"\d-(?P<short>MP)(?=-[A-Z\u00c4\u00d6\u00dc][a-z])"), "Megapixel"),
    (
        re.compile(
            r"\b(?:[Kk]amera|[Ss]ensor|[Ff]oto|[Aa]ufl\u00f6sung|[Bb]ild)[^.!?]{0,60}?\d(?P<short>\s?MP)(?![\w-])"
        ),
        " Megapixel",
    ),
    (re.compile(r"\d(?P<short>\s?MP)(?=\s(?:Aufl\u00f6sung|Kamera))"), " Megapixel"),
    # clinic, history and interviews (#3049)
    (
        re.compile(
            r"\b[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df]{2,}\s(?P<short>re\.)(?=[,;:)]|\s[a-z\u00e4\u00f6\u00fc(])"
        ),
        "rechts",
    ),
    (
        re.compile(
            r"\b[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df]{2,}\s(?P<short>li\.)(?=[,;:)]|\s[a-z\u00e4\u00f6\u00fc(])"
        ),
        "links",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Taf\.\s?)(?=\d|[IVXL]+(?!\w))"), "Tafel "),
    (re.compile(r"\d\.?\s(?P<short>Sem\.)(?!\w)"), "Semester"),
    *(
        (
            re.compile(
                r"(?<!\d,\s)(?<![\w.])(?P<short>Z\.)(?=\s?\d{2,}\s?(?:[\u2013-]|bis|und|u\.)\s?\d)"
                if many
                else r"(?<!\d,\s)(?<![\w.])(?P<short>Z\.)(?=\s?\d{2,}[),;])"
            ),
            "Zeilen" if many else "Zeile",
        )
        for many in (True, False)
    ),
    (re.compile(r"[A-Z]\d+,\s(?P<short>Z\.)(?=\s?\d+\s?[\u2013-]\s?\d)"), "Zeilen"),
    (re.compile(r"[A-Z]\d+,\s(?P<short>Z\.)(?=\s?\d+[),;])"), "Zeile"),
    (
        re.compile(
            r"(?<!\b[Ii]m\s)(?<!\w)(?P<short>\u00d8)(?=\s?\d+(?:,\d+)?\s?(?:Min(?:\.|uten)|min|Std\.|h"
            r"|Stunden|Tagen?|Jahren?|Sek(?:\.|unden)|Punkten?|\u20ac|Euro|%|Prozent|Personen|kg|km/h"
            r"|\u00b0C)(?!\w))"
        ),
        "im Durchschnitt",
    ),
    *_each_time("de"),
    # a mass in GeV/c\u00b2 (#3047)
    (re.compile(r"[kMGT]?eV(?P<short>/c)(?![\w\u00b2^])"), " pro c"),
    (re.compile(r"[kMGT]?eV(?P<short>/c(?:\u00b2|\^2))(?!\w)"), " pro c Quadrat"),
    # "I\u00b2" within a sentence; "Phase I\u00b2 was" has a footnote
    (re.compile(r"[a-z,;:)]\sI(?P<short>\u00b2)(?=\s?[=<>\u2248\u2264\u2265])"), " Quadrat"),
    (
        re.compile(
            r"(?:[,;:]|\b(?:and|the|but|that|where|und|das|dass|aber|wobei))\sI(?P<short>\u00b2)"
            r"(?=\s(?:was|is|statistics?|values?|war|ist|lag)(?!\w))"
        ),
        " Quadrat",
    ),
    (re.compile(r"(?<!\w)k(?:cat|_cat)(?P<short>/)(?=K[mM](?!\w))"), " durch "),
    # screens, homes, roads and school (#3028)
    *(
        (re.compile(rf"(?<![\w.])(?P<short>{short}\.?)(?=\s['\u2019]\d\d(?!\w))"), month)
        for short, month in _MONTHS_DE
    ),
    (
        re.compile(
            r"\b[Dd](?:ie|er)\s(?:(?:fr\u00fchen|sp\u00e4ten|mittleren|goldenen|wilden)\s)?"
            r"(?:(?:1\d)?\d0er\s(?:u\.|und)\s)?(?:1\d)?\d0er\s(?P<short>J\.)(?=\s[a-z\u00e4\u00f6\u00fc(]|[,;:)])"
        ),
        "Jahre",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Zi\.)(?=\s\d{1,4}(?![\w.,\u2013-]))"), "Zimmer"),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Ausf\.)(?=\s\d{1,3}[a-z]?\s(?:(?:auf|an|von)\s)?der\s(?:A\s?\d|Autobahn))"
        ),
        "Ausfahrt",
    ),
    (re.compile(r"\bA\s?\d{1,3},?\s(?P<short>Ausf\.)(?=\s)"), "Ausfahrt"),
    *(
        (re.compile(rf"(?<![\w.])(?P<short>{short}\.)(?=\s\d{{1,3}}[a-z]?{after})"), said)
        for short, one, many in (
            ("Aufg", "Aufgabe", "Aufgaben"),
            ("\u00dcb", "\u00dcbung", "\u00dcbungen"),
        )
        for after, said in ((_MORE_OF_IT, many), (f"(?!{_MORE_OF_IT})", one))
    ),
    (re.compile(r"(?<![\w.])(?P<short>insges\.)"), "insgesamt"),
    (re.compile(r"(?<![\w.])(?P<short>Insges\.)"), "Insgesamt"),
    (re.compile(r"(?<![\w.])(?P<short>Luftdr\.)"), "Luftdruck"),
    (
        re.compile(
            r"\b(?:[Dd]er|[Dd]en|[Dd]em|[Ii]m|[Bb]eim|[Vv]om|[Zz]um)\s(?P<short>Ums\.)(?!\w)"
        ),
        "Umsatz",
    ),
    (
        re.compile(
            r"(?:\b(?:[Ii]m|[Dd]em|[Vv]om|[Zz]um|[Bb]eim|[Gg]egen\u00fcber|[Dd]as)|(?<!\w)[Gg]g\u00fc\.)\s"
            r"(?P<short>Vorj\.)(?!\w)"
        ),
        "Vorjahr",
    ),
    (re.compile(r"\b[Dd]es\s(?P<short>Vorj\.)(?!\w)"), "Vorjahres"),
    (
        re.compile(r"\b[Ii]n\s(?P<short>Vertr\.\sv\.\s)(?=[A-Z\u00c4\u00d6\u00dc])"),
        "Vertretung von ",
    ),
    (
        re.compile(
            r"\b[Bb]is\s(?P<short>z\.\s)(?=\d{1,2}\.\s|(?:Jahres|Monats|Wochen|Quartals|Semester)?"
            r"(?:[Ee]nde|[Aa]nfang|[Ss]chluss|[Bb]eginn|[Mm]itte))"
        ),
        "zum ",
    ),
    # medicine, manuscripts and calendars (#3027)
    (
        re.compile(
            r"(?<![\w.])(?P<short>art\.\s)(?=(?:Hypertonie|Hypertension|Hypotonie|Verschluss|Embolie|Thrombose|Blut|Druck)[a-z]*)"
        ),
        "arterielle ",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>ven\.\s)(?=(?:Thrombose|Embolie|Insuffizienz|Thromboembolie)[a-z]*)"
        ),
        "ven\u00f6se ",
    ),
    (re.compile(r"(?<![\w.])(?P<short>(?:Leuk|Leuko)\.)(?=\s\d)"), "Leukozyten"),
    (re.compile(r"(?<![\w.])(?P<short>(?:Thr|Thrombo)\.)(?=\s\d)"), "Thrombozyten"),
    (re.compile(r"(?<=\d\s)(?P<short>Tg\.)(?=\s[a-z\u00e4\u00f6\u00fc]|[,;)])"), "Tage"),
    (
        re.compile(r"\b(?:wurde|wurden|wird|werden|und|,)\s(?P<short>zentrif\.)(?!\w)"),
        "zentrifugiert",
    ),
    (
        re.compile(r"(?:-mal|\bmal|fach|\bwurden?|\bnicht)\s(?P<short>wiederh\.)(?!\w)"),
        "wiederholt",
    ),
    (re.compile(r"\b1[4-9]\d\d,?\s\(?(?P<short>a\.\s?St\.)(?!\w)"), "alten Stils"),
    (re.compile(r"\b1[4-9]\d\d,?\s\(?(?P<short>n\.\s?St\.)(?!\w)"), "neuen Stils"),
    (re.compile(r"\b[Dd]ie\s(?P<short>Hs\.)(?=\s\((?:Bl|fol|S)\.)"), "Handschrift"),
    (
        re.compile(
            r"\b(?:[Dd](?:ie|er|en|iese[rn]?)|\d)\s(?P<short>Hss\.\s)(?=[A-Z](?:,|\s(?:und|bis|sowie)))"
        ),
        "Handschriften ",
    ),
    # the course of an illness or a day, else the publisher
    (re.compile(r"\b[Ii]m\sweiteren\s(?P<short>Verl\.)(?!\w)"), "Verlauf"),
    (
        re.compile(
            rf"{_OF_A_MAN}(?P<short>Verl\.)(?=\s(?:de[rs]|dieser|einer|eines|von)\s(?!{_WHO_PRINTS}))"
        ),
        "Verlauf",
    ),
    (
        re.compile(
            rf"{_OF_A_MAN}(?P<short>Verl\.)(?=\s[a-z\u00e4\u00f6\u00fc(]|[,;)])"
            rf"(?!\s(?:de[rs]|dieser|einer|eines|von)\s(?!{_WHO_PRINTS}))"
        ),
        "Verlag",
    ),
    # law, housing, places and engineering (#3026)
    (re.compile(r"(?<=\d\.\s)(?P<short>Ps\.\s)(?=(?:Sg|Pl)\.|Singular|Plural)"), "Person "),
    (re.compile(r"\d\.\sPs\.\s(?P<short>Sg\.)(?!\w)"), "Singular"),
    (re.compile(r"\d\.\sPs\.\s(?P<short>Pl\.)(?!\w)"), "Plural"),
    (re.compile(r"\bk?m\s(?P<short>Luftl\.)(?!\w)"), "Luftlinie"),
    (re.compile(r"(?<![\w.,])1\s(?P<short>OG)(?!\w)"), "Obergeschoss"),
    (re.compile(r"(?<![\w.,])1\s(?P<short>UG)(?!\w)"), "Untergeschoss"),
    (re.compile(r"(?<![\w.,])[2-9]\s(?P<short>OG)(?!\w)"), "Obergeschosse"),
    (re.compile(r"(?<![\w.,])[2-9]\s(?P<short>UG)(?!\w)"), "Untergeschosse"),
    (re.compile(r"\b(?:[Dd]ie|[Dd]er|[Ee]iner?)\s(?P<short>Fa\.\s)(?=[A-ZÄÖÜ][a-zäöü])"), "Firma "),
    (re.compile(r"(?<![\w.])(?P<short>Rg\.\s)(?=(?:Nr\.|Nummer)\s\d)"), "Rechnung "),
    (
        re.compile(
            r"\b(?:[Dd]ie|[Dd]er|[Ee]iner?)\s(?P<short>Rev\.\s)(?=(?:des|der|wurde|war|ist|hat)\s)"
        ),
        "Revision ",
    ),
    (
        re.compile(r"\bum\s\d+\s(?P<short>Bp\.)(?=\s(?:auf|über|unter|höher|niedriger)\s)"),
        "Basispunkte",
    ),
    (re.compile(r"\d\s?mm\s(?P<short>\u00d8)(?![\w\d])"), "Durchmesser"),
    # shipping, nursing, music, crafts and history (#3024)
    (
        re.compile(
            r"(?<![\w.,])\d{1,3}(?:,\d+)?(?P<short>[\"\u2033\u201d])"
            r"(?=-[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc])"
        ),
        " Zoll",
    ),
    (re.compile(rf"{_MIXED}\s(?P<short>EL)(?!\w)"), "Essl\u00f6ffel"),
    (re.compile(rf"{_MIXED}\s(?P<short>TL)(?!\w)"), "Teel\u00f6ffel"),
    (re.compile(r"(?<![\w.])(?P<short>Stat\.)(?=\s\d{1,3}(?!\d))"), "Station"),
    (re.compile(r"\b[Dd]ie\s(?P<short>Tabl\.)(?!\w)"), "Tabletten"),
    (re.compile(r"(?<![\w.,])1\s(?P<short>Tabl\.)(?!\s?\d|\w)"), "Tablette"),
    (
        re.compile(r"(?<![\w.,])(?:[02-9]|\d{2,}|\d+[.,]\d+)\s(?P<short>Tabl\.)(?!\s?\d|\w)"),
        "Tabletten",
    ),
    (
        re.compile(r"(?<=\dx\s)(?P<short>w\u00f6\.)(?=\s[a-z\u00e4\u00f6\u00fc(\d]|[,;:)])"),
        "w\u00f6chentlich",
    ),
    (
        re.compile(r"(?<=\dx\s)(?P<short>w\u00f6)(?=\.\s*(?:\Z|[A-Z\u00c4\u00d6\u00dc]))"),
        "w\u00f6chentlich",
    ),
    (
        re.compile(
            r"\b[Dd]ie\s(?P<short>T\.)(?=\s\d{1,3}(?:\s?[\u2013-]\s?|\s(?:bis|und)\s)\d{1,3}(?![\d.,]\d|\w))"
        ),
        "Takte",
    ),
    (
        re.compile(
            r"\b(?:Thema|Motiv|Melodie|Akkord|Coda|Reprise|Exposition|Durchf\u00fchrung|Kadenz)\s\((?P<short>T\.)(?=\s\d{1,3}(?:\s?[\u2013-]\s?\d{1,3})?\s?\))"
        ),
        "Takt",
    ),
    *(
        (re.compile(rf"(?<![\w-])(?P<short>{sign})(?={after})"), said + gap)
        for sign, said in (
            *{"C\u266f": "Cis", "D\u266f": "Dis", "E\u266f": "Eis", "F\u266f": "Fis"}.items(),
            *{"G\u266f": "Gis", "A\u266f": "Ais", "H\u266f": "His"}.items(),
            *{"C\u266d": "Ces", "D\u266d": "Des", "E\u266d": "Es", "F\u266d": "Fes"}.items(),
            *{"G\u266d": "Ges", "A\u266d": "As", "B\u266d": "B"}.items(),
        )
        for after, gap in ((r"\w", " "), (r"\W|\Z", ""))
    ),
    (
        re.compile(
            r"(?<![\w.])(?<!\d\s)(?P<short>Kg\.\s)(?=[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df]+\s(?:[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df]+\s)?(?:[IVX]+\.|v\.\s|von\s|der\s))"
        ),
        "K\u00f6nig ",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Ks\.\s)(?=[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df]+\s(?:[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df]+\s)?(?:[IVX]+\.|v\.\s|von\s|der\s))"
        ),
        "Kaiser ",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Kgn\.\s)(?=[A-Z][a-z])"), "K\u00f6nigin "),
    (re.compile(r"(?<![\w.])(?P<short>Ksn\.\s)(?=[A-Z][a-z])"), "Kaiserin "),
    (re.compile(r"(?<=\d\s)(?P<short>Fd\./cm)(?![\w\u00b2\u00b3/])"), "F\u00e4den pro Zentimeter"),
    (re.compile(r"(?<=\d\s)(?P<short>Fd\.)(?=\s(?:pro|je|auf|in|und)\s)"), "F\u00e4den"),
    # "Anf. Mai", "Anf. 2020", "Anf. der 1990er Jahre"; "bes. für Kinder" (#2935)
    (
        re.compile(
            r"(?<![\w.])(?P<short>Anf\.\s)(?=(?:(?:d\.|der|des|dieses|1\d{3}|20\d\d)(?!\w)"
            rf"|(?:{_MONTHS})(?!\w)|(?:Jan|Febr?|Mrz|Apr|Jun|Jul|Aug|Sept?|Okt|Nov|Dez)\.))"
        ),
        "Anfang ",
    ),
    (re.compile(r"(?<![\w.])(?P<short>bes\.)(?=\s(?!von?(?!\w))[a-zäöü]{2})"), "besonders"),
    (
        re.compile(r"(?<=[a-zäöüß\d][,(]\s)(?P<short>bes\.\s)(?=(?:[A-ZÄÖÜ][a-zäöü]|S\.\s\d))"),
        "besonders ",
    ),
    # weather, laboratory, farm and map (#2939)
    (re.compile(r"(?<![\w.])(?P<short>Dtld\.)"), "Deutschland"),
    (re.compile(r"(?<![\w.])(?P<short>i\.\s?A\.\s?v\.)(?=\s\d)"), "im Alter von"),
    (
        re.compile(r"(?<![\w.])(?P<short>i\.\s?J\.)(?=\s(?:zuvor|davor|danach|darauf)(?!\w))"),
        "im Jahr",
    ),
    (re.compile(r"(?<![\w.])(?P<short>i\.\s?Vj\.)(?!\w)"), "im Vorjahr"),
    (re.compile(r"\b(?:[Ii]m|[Dd]em|[Vv]om|[Zz]um|[Bb]eim)\s(?P<short>Vj\.)(?!\w)"), "Vorjahr"),
    (
        re.compile(
            r"(?<=\d\s)(?P<short>Tr\.)(?=\s(?:konz\.|verd\.|\w+e\s[A-Z]|[A-Z][a-z]+(?:s\u00e4ure|\u00f6l)))"
        ),
        "Tropfen",
    ),
    (re.compile(r"(?<![\w.-])(?P<short>Mio\.)(?=-[A-Z\u00c4\u00d6\u00dc])"), "Millionen"),
    (re.compile(r"(?<![\w.-])(?P<short>Mrd\.)(?=-[A-Z\u00c4\u00d6\u00dc])"), "Milliarden"),
    (re.compile(r"(?<=\d\s)(?P<short>Hm)(?!\w)"), "H\u00f6henmeter"),
    (
        re.compile(r"(?<!\w)(?<!\bm\s)(?<!Meter\s)(?P<short>\u00fc\.\s?N\.)(?!\s?[N\d])"),
        "\u00fcber Nacht",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Bev\.)(?=\s[a-z\u00e4\u00f6\u00fc])"), "Bev\u00f6lkerung"),
    (
        re.compile(
            r"\bDie\s(?P<short>Pat\.)(?=\s(?:war|ist|hat|hatte|wurde|wird|erhielt|klagte|zeigte|litt|bekam"
            r"|konnte|musste|gab|berichtete|starb|kam|nahm)(?!\w))"
        ),
        "Patientin",
    ),
    # water, fields, animals and flight (#2982)
    (
        re.compile(
            r"(?<=\d\s)(?P<short>cmol(?:\(\+\)|c)(?:/kg|\skg\s?(?:[-\u2212\u2013]1|\u207b\u00b9)))(?!\w)"
        ),
        "Zentimol Ladung pro Kilogramm",
    ),
    (
        re.compile(
            r"\b(?:liegt|liegen|lag|lagen|betr\u00e4gt|betragen|betrug|betrugen|ist|sind|war|waren|fielen|fallen|erreicht|erreichte)\s(?P<short>i\.\s?M\.)(?=\s[a-z])"
        ),
        "im Mittel",
    ),
    (re.compile(r"\b[Aa]d\s(?P<short>lib\.)(?!\w)"), "libitum"),
    (re.compile(r"(?<=\()(?P<short>m\.\s?k\.)(?=[,)])"), "männlich kastriert"),
    (re.compile(r"(?<=\()(?P<short>w\.\s?k\.)(?=[,)])"), "weiblich kastriert"),
    (
        re.compile(r"\b[Bb]ei\s[\d.,\u2013-]+\s?%\s(?P<short>rel\.\sLF)(?!\w)"),
        "relativer Luftfeuchte",
    ),
    # computing, economics, theology (#2984)
    (re.compile(r"\b(?:[Gg]gü\.|[Gg]egenüber)\s(?P<short>d\.\s)(?=V[jqm]\.)"), "dem "),
    (
        re.compile(r"\b(?:[Gg]gü\.|[Gg]egenüber)\s(?:(?:d\.|dem)\s)?(?P<short>Vj\.)(?!\w)"),
        "Vorjahr",
    ),
    (
        re.compile(r"\b(?:[Gg]gü\.|[Gg]egenüber)\s(?:(?:d\.|dem)\s)?(?P<short>Vq\.)(?!\w)"),
        "Vorquartal",
    ),
    (
        re.compile(r"\b(?:[Gg]gü\.|[Gg]egenüber)\s(?:(?:d\.|dem)\s)?(?P<short>Vm\.)(?!\w)"),
        "Vormonat",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>saisonber\.)(?=\s(?:um|auf|bei|nur|stieg|sank|lag|fiel|\d|\[|€)|[,;)])"
        ),
        "saisonbereinigt",
    ),
    (re.compile(r"(?<![\w.])(?P<short>eff\.)(?=\s\d[\d.,]*\s?%)"), "effektiv"),
    (re.compile(r"(?<![\w.])(?P<short>ders\.)(?=[,:]\s)"), "derselbe"),
    (re.compile(r"(?<![\w.])(?P<short>Ders\.)(?=[,:]\s)"), "Derselbe"),
    (
        re.compile(
            r"\b(?:Thomas|Anselm|Nikolaus|Nicolaus|Bernhard|Wilhelm|Albert|Hildegard|Erasmus|Franz|Hugo|Isidor|Duns|Johannes)\s(?P<short>v\.\s)(?=(?:Aquin|Canterbury|Kues|Cues|Clairvaux|Ockham|Köln|Bingen|Rotterdam|Assisi|Sankt|St\.|Sevilla|Salisbury)(?!\w))"
        ),
        "von ",
    ),
    (
        re.compile(
            r"\d[a-z]?(?:\sff?\.)?\s(?P<short>par\.\s)(?=(?:Mt|Mk|Lk|Joh|Matthäus|Markus|Lukas|Johannes)\s\d)"
        ),
        "parallel ",
    ),
    (re.compile(r"\b[Dd]er\s(?:[A-ZÄÖÜ]\w+-)(?P<short>Koeff\.)(?=\s[a-z(]|[,;)])"), "Koeffizient"),
    (
        re.compile(
            r"\bS(?:Th|\.\s?th\.|T)\s(?:I{1,3}(?:-I{1,2})?|Suppl\.),?\s(?P<short>q\.)(?=\s\d)"
        ),
        "Quaestio",
    ),
    (re.compile(r"\bq\.\s\d{1,3},\s(?P<short>a\.)(?=\s\d)"), "Artikel"),
    (re.compile(r"\bq\.\s\d{1,3},\s(?P<short>aa\.)(?=\s\d)"), "Artikel"),
    # climate, music, art and sport (#2988)
    (re.compile(r"(?<!\w)(?P<short>\u2669)(?=\s?=\s?\d|\sgleich\s\d)"), "Viertelnote"),
    (re.compile(r"(?<!\w)(?P<short>\u266a)(?=\s?=\s?\d|\sgleich\s\d)"), "Achtelnote"),
    (re.compile(r"(?<=\d\sUhr\s)(?P<short>OZ)(?!\w)"), "Ortszeit"),
    (re.compile(r"(?<![\w.])(?P<short>Bft)(?=\s(?:\d|1[0-2])(?!\d))"), "Beaufort"),
    (re.compile(r"(?<=\d)(?P<short>\s(?:E|En)%)(?!\w|\s?\[)"), " Energieprozent"),
    (
        re.compile(
            r"\b(?:an|in|mit|nach|von)\s\d\s(?P<short>Tg\./Wo\.)(?=\s[a-z\u00e4\u00f6\u00fc(\d\u2669\u266a]|\s?\[[^\]]*\]\s?[a-z\u00e4\u00f6\u00fc(\d,;\u2669\u266a]|[,;:)])"
        ),
        "Tagen pro Woche",
    ),
    (
        re.compile(
            r"\b(?:an|in|mit|nach|von)\s\d\s(?P<short>Tg\./Wo)(?=\.\s*(?:\[[^\]]*\]\s*)?(?:\Z|[A-Z]))"
        ),
        "Tagen pro Woche",
    ),
    (
        re.compile(
            r"(?<!\ban\s)(?<!\bin\s)(?<!\bmit\s)(?<!\bnach\s)(?<!\bvon\s)\b[2-7]\s(?P<short>Tg\./Wo\.)(?=\s[a-z\u00e4\u00f6\u00fc(\d\u2669\u266a]|\s?\[[^\]]*\]\s?[a-z\u00e4\u00f6\u00fc(\d,;\u2669\u266a]|[,;:)])"
        ),
        "Tage pro Woche",
    ),
    (
        re.compile(
            r"(?<!\ban\s)(?<!\bin\s)(?<!\bmit\s)(?<!\bnach\s)(?<!\bvon\s)\b[2-7]\s(?P<short>Tg\./Wo)(?=\.\s*(?:\[[^\]]*\]\s*)?(?:\Z|[A-Z]))"
        ),
        "Tage pro Woche",
    ),
    (
        re.compile(
            r"\d(?P<short>\s?x/Wo\.)(?=\s[a-z\u00e4\u00f6\u00fc(\d\u2669\u266a]|\s?\[[^\]]*\]\s?[a-z\u00e4\u00f6\u00fc(\d,;\u2669\u266a]|[,;:)])"
        ),
        " mal pro Woche",
    ),
    (re.compile(r"\d(?P<short>\s?x/Wo)(?=\.\s*(?:\[[^\]]*\]\s*)?(?:\Z|[A-Z]))"), " mal pro Woche"),
    (
        re.compile(r"(?<![\w.])(?P<short>rest\.)(?=\s(?:\d{1,2}\.\s?\d{1,2}\.\s?)?1\d\d\d(?!\d))"),
        "restauriert",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>umgeb\.)(?=\s(?:\d{1,2}\.\s?\d{1,2}\.\s?)?1\d\d\d(?!\d))"),
        "umgebaut",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>Erb\.)(?=\s(?:\d{1,2}\.\s?\d{1,2}\.\s?)?1\d\d\d(?!\d))"),
        "Erbaut",
    ),
    (
        re.compile(
            r"\b1\d\d\d\s(?P<short>zerst\.)(?=\s[a-z(\d\u2669\u266a]|\s?\[[^\]]*\]\s?[a-z(\d,;\u2669\u266a]|[,;:)])"
        ),
        "zerstört",
    ),
    (re.compile(r"\b1\d\d\d\s(?P<short>zerst)(?=\.\s*(?:\[[^\]]*\]\s*)?(?:\Z|[A-Z]))"), "zerstört"),
    (re.compile(r"(?<=\u00d6l)(?P<short>/(?:Lw|Lwd|Leinw)\.)(?!\w)"), " auf Leinwand"),
    (re.compile(r"\bauf\s(?P<short>Leinw\.)(?!\w)"), "Leinwand"),
    (
        re.compile(
            r"\b(?:Aquarell|Kreide|Bleistift|Tusche|Gouache|Kohle|Pastell|\u00d6l|Feder|Tempera)\sauf\s(?P<short>Pap\.)(?!\w)"
        ),
        "Papier",
    ),
    (re.compile(r"(?<![\w/])(?P<short>s/w)(?=\s?[,;)])"), "schwarz-weiß"),
    (
        re.compile(
            r"(?<![\w/])(?P<short>s/w)(?=-(?:Foto|Film|Bild|Abb|Aufnahme|Kopie|Druck|Version|Fernseh)\w*)"
        ),
        "Schwarz-Weiß",
    ),
    (
        re.compile(
            r"\bden\s(?P<short>T\.)(?=\s\d{1,3}(?:[^.;!?]|\bT\.|\bff?\.|\d\.(?=\s[a-zS])){0,50}?\b(?:Satz(?:es)?|Oboen?|Fl\u00f6ten?|Horn|H\u00f6rner|Klarinetten?|Fagott|Trompeten?|Pauken?|Celli|Bratschen?|Violinen?)(?!\w))"
        ),
        "Takten",
    ),
    (
        re.compile(
            r"(?<!\bden\s)(?<![\w.])(?P<short>T\.)(?=\s\d{1,3}(?:[^.;!?]|\bT\.|\bff?\.|\d\.(?=\s[a-zS])){0,50}?\b(?:Satz(?:es)?|Oboen?|Fl\u00f6ten?|Horn|H\u00f6rner|Klarinetten?|Fagott|Trompeten?|Pauken?|Celli|Bratschen?|Violinen?)(?!\w))"
        ),
        "Takt",
    ),
    (re.compile(r"\d\s(?:[kMG]?t|[GTP]g)\sCO[2\u2082](?P<short>e)(?!\w)"), "-Äquivalente"),
    (re.compile(r"(?<![\w.])(?P<short>sign\.)(?=\s(?:[ou]\.\s?[rl]\.|unten|oben))"), "signiert"),
    (re.compile(r"(?<![\w.])(?P<short>bez\.)(?=\s(?:[ou]\.\s?[rl]\.|oben|unten))"), "bezeichnet"),
    # studies, workshops and regiments (#2986)
    (re.compile(r"(?<!\w)(?P<short>MAlter)(?=\s?[=(])"), "M Alter"),
    (re.compile(r"(?<!\w)(?P<short>SDAlter)(?=\s?[=(])"), "SD Alter"),
    (re.compile(r"\d\s(?P<short>Rtlr\.)(?!\w)"), "Reichstaler"),
    (re.compile(r"(?:Rtlr\.|Reichstaler)\s\d{1,2}\s(?P<short>Gr\.)(?!\w)"), "Groschen"),
    (
        re.compile(
            r"(?:Rtlr\.|Reichstaler)\s\d{1,2}\s(?:Gr\.|Groschen)\s\d{1,2}\s(?P<short>Pf\.)(?!\w)"
        ),
        "Pfennig",
    ),
    (
        re.compile(
            r"\d\s(?P<short>Mg\.\s)(?=(?:Land|Wald|Acker|Wiesen?|Weide|Heide|Moor|gro\u00df|Ackerland|Garten)(?!\w))"
        ),
        "Morgen ",
    ),
    (
        re.compile(
            r"(?:\d\.|\b[IVX]+\.|\b[Dd]as|\b[Ee]in|\b[Dd]em|\w+te)\s(?P<short>Btl(?:\.(?=\s[a-z(\d]|\s?\[[^\]]*\]\s?[a-z(\d,;]|[,;)])|(?=\.\s*(?:\[[^\]]*\]\s*)?\Z)))"
        ),
        "Bataillon",
    ),
    (
        re.compile(
            r"(?:\d\.|\b[IVX]+\.|\b[Dd]as|\b[Ee]in|\b[Dd]em|\w+te)\s(?P<short>Rgt(?:\.(?=\s[a-z(\d]|\s?\[[^\]]*\]\s?[a-z(\d,;]|[,;)])|(?=\.\s*(?:\[[^\]]*\]\s*)?\Z)))"
        ),
        "Regiment",
    ),
    (re.compile(r"\b[Dd]ie\s(?:1\d)?\d0er\s(?:u\.|und)\s(?:1\d)?\d0er\s(?P<short>J\.)"), "Jahre"),
    (
        re.compile(
            r"\b(?:Jan|Feb|Apr|Jun|Jul|Aug|Sept?|Okt|Nov|Dez)\.\s(?P<short>d\.\s?J\.)(?!\w)"
        ),
        "dieses Jahres",
    ),
    (re.compile(r"(?<!\w)(?P<short>Westdtl\.)(?!\w)"), "Westdeutschland"),
    (re.compile(r"(?<!\w)(?P<short>Ostdtl\.)(?!\w)"), "Ostdeutschland"),
    (
        re.compile(r"(?:\d\.|\b[Dd]er|\b[Dd]ie|\b[Ee]iner|\w+te)\s(?P<short>Sitzg\.)(?!\w)"),
        "Sitzung",
    ),
    # rocks, stars, languages and archives (#2979)
    (
        re.compile(
            r"\b(?:alt|Alter|datiert|Zirkone?n?|Gneise?|Granite?|Kruste|Kratons?|Millionen\sJahre|Milliarden\sJahre|Archaikum|Proterozoikum)\b(?:[^.;!?]|\.(?!\s[A-Z][a-z])){0,90}?\d\s?(?P<short>Ga)(?!\w|\s?(?:%|content|doping|atoms?|ions?))"
        ),
        "Milliarden Jahre",
    ),
    (
        re.compile(
            r"\b(?:alt|Alter|datiert|Zirkone?n?|Gneise?|Granite?|Kruste|Kratons?|Millionen\sJahre|Milliarden\sJahre|Archaikum|Proterozoikum)\b(?:[^.;!?]|\.(?!\s[A-Z][a-z])){0,90}?\d\s?Ga\b(?:[^.;!?]|\.(?!\s[A-Z][a-z])){0,90}?\d\s?(?P<short>Ga)(?!\w|\s?(?:%|content|doping|atoms?|ions?))"
        ),
        "Milliarden Jahre",
    ),
    (
        re.compile(
            r"\b(?:Helligkeit|Magnituden?|Stern)\b(?:[^.;!?]|\.(?!\s[A-Z][a-z])){0,90}?\d\s(?P<short>mag)(?!\w)"
        ),
        "Magnituden",
    ),
    (re.compile(r"(?<![\w.,/])\d(?P<short>/)(?=(?:5|10)\sSterne?n?(?!\w))"), " von "),
    (
        re.compile(
            r"\b(?:ist|sind|war|waren|Subst\.|Substantiv|Nomen|Wort|immer|meist)\s(?P<short>mask\.)(?!\s*\Z|\s[A-Z]|\w)"
        ),
        "maskulin",
    ),
    (
        re.compile(
            r"\b(?:ist|sind|war|waren|Subst\.|Substantiv|Nomen|Wort|immer|meist)\s(?P<short>mask)(?=\.(?:\s*\Z|\s[A-Z]))"
        ),
        "maskulin",
    ),
    (
        re.compile(r"\b(?:[Dd]er|[Zz]ur|[Dd]ieser|[Jj]ener)\s(?P<short>Zt\.)(?!\s*\Z|\s[A-Z]|\w)"),
        "Zeit",
    ),
    (
        re.compile(r"\b(?:[Dd]er|[Zz]ur|[Dd]ieser|[Jj]ener)\s(?P<short>Zt)(?=\.(?:\s*\Z|\s[A-Z]))"),
        "Zeit",
    ),
    (
        re.compile(r"\b(?:[Dd]as|[Dd]em|[Ee]in|[Ii]m|[Jj]edes)\s(?P<short>Obj\.)(?=\s[a-z]|[,;)])"),
        "Objekt",
    ),
    (re.compile(r"\b(?:[Dd]as|[Dd]em|[Ee]in|[Ii]m|[Jj]edes)\s(?P<short>Obj\.\s)(?=\()"), "Objekt "),
    (re.compile(r"(?<=\d\s)(?P<short>Frgm\.)(?!\s*\Z|\s[A-Z]|\w)"), "Fragmente"),
    (re.compile(r"(?<=\d\s)(?P<short>Frgm)(?=\.(?:\s*\Z|\s[A-Z]))"), "Fragmente"),
    (re.compile(r"(?<=\d\s)(?P<short>Bll\.)(?!\s*\Z|\s[A-Z]|\w)"), "Blätter"),
    (re.compile(r"(?<=\d\s)(?P<short>Bll)(?=\.(?:\s*\Z|\s[A-Z]))"), "Blätter"),
    (re.compile(r"(?<![\w.])(?P<short>auf\sLw\.)(?!\w)"), "auf Leinwand"),
    (re.compile(r"(?<![\w.])(?P<short>gest\.)(?=\seb(?:d\.|enda))"), "gestorben"),
    (re.compile(r"(?<=\d\s)(?P<short>lfd\.\s?m)(?![\w.])"), "laufende Meter"),
    (re.compile(r"(?<=\d\s)(?P<short>lfd\.\s?m)(?=\.(?:\s*\Z|\s[A-Z]))"), "laufende Meter"),
    (
        re.compile(r"\b(?:ist|sind|war|waren|wurden?)\s(?P<short>verz\.)(?!\s*\Z|\s[A-Z]|\w)"),
        "verzeichnet",
    ),
    (
        re.compile(r"\b(?:ist|sind|war|waren|wurden?)\s(?P<short>verz)(?=\.(?:\s*\Z|\s[A-Z]))"),
        "verzeichnet",
    ),
    (re.compile(r"\b[Dd](?:ie|er|iese[rn]?)\s(?P<short>Hs\.)(?=\s[a-z])"), "Handschrift"),
    (re.compile(r"\b[Dd](?:ie|er|iese[rn]?)\s(?P<short>Hs\.\s)(?=Cod\.)"), "Handschrift "),
    (
        re.compile(
            r"\b(?:[Dd](?:ie|er|en|iese[rn]?)|\d)\s(?P<short>Hss\.)(?!\w|\s[A-Z](?:,|\s(?:und|bis|sowie)))"
        ),
        "Handschriften",
    ),
    # music and ball games (#2975)
    (
        re.compile(
            r"\b(?:Streicher|Bl\u00e4ser|Thema|Motiv|Melodie|Akkord|Dominante|Tonika|Partitur|Klavier|Violinen?|Orchester|Coda|Reprise|Exposition|Durchf\u00fchrung|Kadenz|Sonate|Fuge|Bass|Sopran|Tenor)(?:[^.;!?]|(?<=\d)\.|\.(?!\s[A-Z][a-z])){0,90}?\bden\s(?P<short>T\.)(?=\s\d)"
        ),
        "Takten",
    ),
    (
        re.compile(
            r"\b(?:Streicher|Bl\u00e4ser|Thema|Motiv|Melodie|Akkord|Dominante|Tonika|Partitur|Klavier|Violinen?|Orchester|Coda|Reprise|Exposition|Durchf\u00fchrung|Kadenz|Sonate|Fuge|Bass|Sopran|Tenor)(?:[^.;!?]|(?<=\d)\.|\.(?!\s[A-Z][a-z])){0,90}?\bT\.\s\d[^.;:!?]{0,40}?\bden\s(?P<short>T\.)(?=\s\d)"
        ),
        "Takten",
    ),
    (
        re.compile(
            r"\b(?:Streicher|Bl\u00e4ser|Thema|Motiv|Melodie|Akkord|Dominante|Tonika|Partitur|Klavier|Violinen?|Orchester|Coda|Reprise|Exposition|Durchf\u00fchrung|Kadenz|Sonate|Fuge|Bass|Sopran|Tenor)(?:[^.;!?]|(?<=\d)\.|\.(?!\s[A-Z][a-z])){0,90}?\bT\.\s\d[^.;:!?]{0,40}?(?<!\bden)\s(?P<short>T\.)(?=\s\d)"
        ),
        "Takt",
    ),
    (
        re.compile(
            r"\b(?:Streicher|Bl\u00e4ser|Thema|Motiv|Melodie|Akkord|Dominante|Tonika|Partitur|Klavier|Violinen?|Orchester|Coda|Reprise|Exposition|Durchf\u00fchrung|Kadenz|Sonate|Fuge|Bass|Sopran|Tenor)(?:[^.;!?]|(?<=\d)\.|\.(?!\s[A-Z][a-z])){0,90}?(?<!\bden)\s(?P<short>T\.)(?=\s\d)"
        ),
        "Takt",
    ),
    (re.compile(r"(?<!\w)(?P<short>\u2669\s?=\s?)(?=\d)"), "Viertelnote gleich "),
    (
        re.compile(
            r"\b(?:zur|[Dd]er|[12]\.|ersten?|zweiten?)\s(?P<short>Hz\.)(?!\s*\Z|\s[A-Z]|\w)"
        ),
        "Halbzeit",
    ),
    (
        re.compile(
            r"\b(?:zur|[Dd]er|[12]\.|ersten?|zweiten?)\s(?P<short>Hz)(?=\.(?:\s*\Z|\s[A-Z]))"
        ),
        "Halbzeit",
    ),
    # a doctorate's grade, percentage points (#2973)
    (
        re.compile(r"\b(?:[Ss]umma|[Mm]agna)\s(?P<short>c\.\s?l\.)(?=\s[a-z(\[\u00fc]|[,;)])"),
        "cum laude",
    ),
    (
        re.compile(r"\b(?:[Ss]umma|[Mm]agna)\s(?P<short>c\.\s?l)(?=\.(?:\s*\Z|\s[A-Z]))"),
        "cum laude",
    ),
    # religion, shipping, crafts and art (#2972)
    (
        re.compile(
            r"\d\s(?P<short>sm)(?=\s(?:vor|von|n\u00f6rdlich|s\u00fcdlich|\u00f6stlich|westlich|bis|weit|entfernt|lang)(?!\w))"
        ),
        "Seemeilen",
    ),
    (
        re.compile(
            r"\b(?:[Mm]it|[Vv]on|[Bb]ei|[Bb]is\szu|etwa|rund)\s\d+(?:,\d+)?\s(?P<short>kn)(?!\w)"
        ),
        "Knoten",
    ),
    (re.compile(r"\d\s(?P<short>kn)(?=\s(?:Fahrt|Wind|Geschwindigkeit)(?!\w))"), "Knoten"),
    (
        re.compile(
            r"(?:\u00b0|\bGrad)\s?(?P<short>n\.\s?Br\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d]|[,;:)])"
        ),
        "n\u00f6rdlicher Breite",
    ),
    (
        re.compile(
            r"(?:\u00b0|\bGrad)\s?(?P<short>n\.\s?Br)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"
        ),
        "n\u00f6rdlicher Breite",
    ),
    (
        re.compile(
            r"(?:\u00b0|\bGrad)\s?(?P<short>s\.\s?Br\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d]|[,;:)])"
        ),
        "s\u00fcdlicher Breite",
    ),
    (
        re.compile(
            r"(?:\u00b0|\bGrad)\s?(?P<short>s\.\s?Br)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"
        ),
        "s\u00fcdlicher Breite",
    ),
    (
        re.compile(
            r"(?:\u00b0|\bGrad)\s?(?P<short>\u00f6\.\s?L\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d]|[,;:)])"
        ),
        "\u00f6stlicher L\u00e4nge",
    ),
    (
        re.compile(
            r"(?:\u00b0|\bGrad)\s?(?P<short>\u00f6\.\s?L)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"
        ),
        "\u00f6stlicher L\u00e4nge",
    ),
    (
        re.compile(
            r"(?:\u00b0|\bGrad)\s?(?P<short>w\.\s?L\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d]|[,;:)])"
        ),
        "westlicher L\u00e4nge",
    ),
    (
        re.compile(
            r"(?:\u00b0|\bGrad)\s?(?P<short>w\.\s?L)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"
        ),
        "westlicher L\u00e4nge",
    ),
    (
        re.compile(
            r"\b(?:[Ss]iehe|[Vv]gl\.|[Vv]ergleiche|[Zz]u|[Aa]us|[Ii]n|[Nn]ach|und)\s(?P<short>Ps\.?)(?=\s\d{1,3}(?![\d,]))"
        ),
        "Psalm",
    ),
    (re.compile(r"(?<![\w.])(?P<short>hll\.\s)(?=[A-Z])"), "heiligen "),
    (re.compile(r"(?<![\w.])(?P<short>Hll\.\s)(?=[A-Z])"), "Heiligen "),
    (re.compile(r"(?<![\w.])(?P<short>Ebf\.\s)(?=[A-Z][a-z\u00fc\u00f6\u00e4])"), "Erzbischof "),
    (re.compile(r"\b(?:Pl\.|Platz)\s\d+\s(?:und|oder)\s(?P<short>Rg\.)(?=\s\d)"), "Rang"),
    (re.compile(r"\b(?:auf|Auf|von|bis)\s(?P<short>Rg\.)(?=\s\d)"), "Rang"),
    (re.compile(r"\bGas,?\s(?P<short>St\.)(?=\s\d)"), "Stufe"),
    (
        re.compile(r"\d\s(?P<short>M\.)(?=\s(?:re\.|li\.|rechts|links|abn\.|zun\.|str\.))"),
        "Maschen",
    ),
    (re.compile(r"(?:\bM\.|\bMaschen)\s(?P<short>re\.)(?!\w)"), "rechts"),
    (re.compile(r"(?:\bM\.|\bMaschen)\s(?P<short>li\.)(?!\w)"), "links"),
    (re.compile(r"(?:\bM\.|\bMaschen)\s(?P<short>abn\.)(?!\w)"), "abnehmen"),
    (re.compile(r"(?:\bM\.|\bMaschen)\s(?P<short>zun\.)(?!\w)"), "zunehmen"),
    (
        re.compile(
            r"\b(?:[Ii]n\sder|[Dd]ie|[Jj]eder?)\s(?:\d+\.|\w+)\s(?P<short>R\.)(?=\s\d+\s(?:M\.|Maschen))"
        ),
        "Reihe",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Hob\.\s)(?=[IVX]+[a-z]?:\d)"), "Hoboken "),
    (re.compile(r"(?<![\w.])(?P<short>a\.\sLw\.)(?!\w)"), "auf Leinwand"),
    (re.compile(r"(?<![\w.])(?P<short>Bleist\.)(?!\w)"), "Bleistift"),
    (re.compile(r"(?<![\w.])(?P<short>a\.\sPap\.)(?!\w)"), "auf Papier"),
    # money, law, kitchens and railways (#2970)
    (re.compile(r"(?<![\w$])(?P<short>US-\$)(?!\w|\s?\d)"), "US-Dollar"),
    (
        re.compile(r"(?:\d|Mio\.|Mrd\.|Millionen|Milliarden|Tausend)\s(?P<short>A\$)(?!\w)"),
        "australische Dollar",
    ),
    (
        re.compile(r"(?:\d|Mio\.|Mrd\.|Millionen|Milliarden|Tausend)\s(?P<short>C\$)(?!\w)"),
        "kanadische Dollar",
    ),
    (re.compile(r"\d\s(?P<short>MEUR)(?!\w)"), "Millionen Euro"),
    (re.compile(r"\d\s(?P<short>Rbl\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d]|[,;:)])"), "Rubel"),
    (re.compile(r"\d\s(?P<short>Rbl)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"), "Rubel"),
    (re.compile(r"\d\s(?P<short>Kop\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d]|[,;:)])"), "Kopeken"),
    (re.compile(r"\d\s(?P<short>Kop)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"), "Kopeken"),
    (re.compile(r"\d\s(?P<short>Ct\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d]|[,;:)])"), "Cent"),
    (re.compile(r"\d\s(?P<short>Ct)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"), "Cent"),
    (
        re.compile(
            r"\b(?:BIP|BSP|BNE|Einkommen|Verbrauch|Konsum|Emissionen)\s(?P<short>p\.\s?c\.)(?!\s?\w\.)(?=\s[a-z(\[]|[,;)])"
        ),
        "pro Kopf",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>BT-Dr(?:uck)?s\.)(?=\s(?:Nr\.\s)?\d+/\d+)"),
        "Bundestagsdrucksache",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>BR-Dr(?:uck)?s\.)(?=\s(?:Nr\.\s)?\d+/\d+)"),
        "Bundesratsdrucksache",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>LT-Dr(?:uck)?s\.)(?=\s(?:Nr\.\s)?\d+/\d+)"),
        "Landtagsdrucksache",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Dr(?:uck)?s\.)(?=\s(?:Nr\.\s)?\d+/\d+)"), "Drucksache"),
    (
        re.compile(r"(?<![\w.])(?P<short>VO)(?=\s(?:\((?:EU|EG|EWG)\)|Nr\.\s\d|\d+/\d+))"),
        "Verordnung",
    ),
    (re.compile(r"(?<![\w.])(?P<short>RL)(?=\s(?:\((?:EU|EG|EWG)\)\s)?\d+/\d+)"), "Richtlinie"),
    (re.compile(r"(?<![\w.])(?P<short>ABl\.\s)(?=(?:[LC]\s?\d|Nr\.|\d|E[UG]))"), "Amtsblatt "),
    (
        re.compile(r"\b(?:ist|war|sind|waren|noch|und|oder)\s(?P<short>led\.)(?=\s[a-z(\[]|[,;)])"),
        "ledig",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>ev\.-luth\.)(?=\s[a-z\u00fc]|[,;)])"),
        "evangelisch-lutherisch",
    ),
    (re.compile(r"(?<![\w.,])1\s(?P<short>Msp\.\s)(?=[A-Z])"), "Messerspitze "),
    (re.compile(r"(?:[2-9])\s(?P<short>Msp\.\s)(?=[A-Z])"), "Messerspitzen "),
    (
        re.compile(
            r"\d\s(?P<short>Bd\.\s)(?=(?:Petersilie|Schnittlauch|Dill|Basilikum|Minze|Koriander|Radieschen|Suppengr\u00fcn|Fr\u00fchlingszwiebeln|M\u00f6hren|Kr\u00e4uter)(?!\w))"
        ),
        "Bund ",
    ),
    (
        re.compile(
            r"\d\s(?P<short>St\.\s)(?=(?:Eier|\u00c4pfel|Zwiebeln|Tomaten|Kuchen|Butter|K\u00e4se|Brot)(?!\w))"
        ),
        "St\u00fcck ",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Abf\.)(?=\s\d{1,2}[.:]\d\d(?!\d))"), "Abfahrt"),
    (re.compile(r"(?<![\w.])(?P<short>Ank\.)(?=\s\d{1,2}[.:]\d\d(?!\d))"), "Ankunft"),
    (re.compile(r"\bHalle\s(?P<short>a\.\s?d\.\s?S\.)(?=\s[a-z(\[]|[,;)])"), "an der Saale"),
    (re.compile(r"\bRothenburg\s(?P<short>o\.\s?d\.\s?T\.)(?=\s[a-z(\[]|[,;)])"), "ob der Tauber"),
    (re.compile(r"\bFreiburg\s(?P<short>i\.\s?Br\.)(?=\s[a-z(\[]|[,;)])"), "im Breisgau"),
    (
        re.compile(r"\b(?:[Dd]ie|[Ee]iner?|[Pp]ro|[Jj]e|1)\s(?P<short>Fl\.)(?=\s[a-zA-Z(])"),
        "Flasche",
    ),
    # books, offices and workshops (#2968)
    (re.compile(r"(?<![\w.])(?P<short>Spp\.)(?=\s\d)"), "Spalten"),
    (re.compile(r"(?<![\w.])(?P<short>\u00dcbers\.\sv\.\s)(?=[A-Z])"), "\u00dcbersetzt von "),
    (
        re.compile(r"(?<![\w.(\[])(?P<short>o\.\s?J\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d]|[,;:)])"),
        "ohne Jahr",
    ),
    (
        re.compile(r"(?<![\w.(\[])(?P<short>o\.\s?J)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"),
        "ohne Jahr",
    ),
    (
        re.compile(
            r"(?<![\w.(\[])(?P<short>o\.\s?O\.)(?=\s(?!u\.\s?J)[a-z\u00e4\u00f6\u00fc(\d]|[,;)])"
        ),
        "ohne Ort",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>pers\.\s?Mitt\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d]|[,;:)])"
        ),
        "pers\u00f6nliche Mitteilung",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>pers\.\s?Mitt)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"),
        "pers\u00f6nliche Mitteilung",
    ),
    (
        re.compile(r",\s[Ii]n\s(?P<short>Vorb\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d]|[,;:)])"),
        "Vorbereitung",
    ),
    (
        re.compile(r",\s[Ii]n\s(?P<short>Vorb)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"),
        "Vorbereitung",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Phil\.\s)(?=Diss)"), "Philosophische "),
    (
        re.compile(r"\d{4},\s(?P<short>masch\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d]|[,;:)])"),
        "maschinenschriftlich",
    ),
    (
        re.compile(r"\d{4},\s(?P<short>masch)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"),
        "maschinenschriftlich",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Dipl\.-Kfm\.)(?!\w)"), "Diplom-Kaufmann"),
    (re.compile(r"[a-z\u00e4\u00f6\u00fc\u00df]{3}(?P<short>pl\.)(?=\s\d)"), "platz"),
    (re.compile(r"(?<![\w.])(?P<short>Durchw\.)(?=\s\d)"), "Durchwahl"),
    (re.compile(r"(?<![\w.])(?P<short>Z\.\s?Hd\.\s)"), "Zu H\u00e4nden "),
    (
        re.compile(
            r"\b(?:Min\.|Ministerium|Bundesmin\.|Bundesministerium|Inst\.|Institut|Abt\."
            r"|Abteilung|Zentrum|Lehrstuhl|Verband|Verein|Gesellschaft|Ges\.|Amt|Bundesamt|Landesamt)"
            r"\s(?P<short>f\.)(?=\s[A-Z\u00c4\u00d6\u00dc])"
        ),
        "f\u00fcr",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Bundesmin\.)(?!\w)"), "Bundesministerium"),
    (re.compile(r"(?<!\bdes\s)(?<![\w.])(?P<short>Vizebgm\.)(?!\w)"), "Vizeb\u00fcrgermeister"),
    (
        re.compile(
            r"(?<!\b[Dd]e[mns]\s)(?<!\b(?:vom|zum)\s)(?<!\bbeim\s)(?<![\w.])(?P<short>Reg\.-Pr\u00e4s\.)(?!\w)"
        ),
        "Regierungspr\u00e4sident",
    ),
    (
        re.compile(
            r"\b(?:[Dd]ie|[Dd]er)\s(?P<short>Stadtverw\.)(?=\s[a-z\u00e4\u00f6\u00fc(]|[,;)])"
        ),
        "Stadtverwaltung",
    ),
    (
        re.compile(r"\b(?:[Dd]ie|[Dd]er)\s(?P<short>Verw\.)(?=\s[a-z\u00e4\u00f6\u00fc(]|[,;)])"),
        "Verwaltung",
    ),
    (re.compile(r"[a-z](?P<short>geschw\.)(?=\s[a-z(]|[,;)])"), "geschwindigkeit"),
    (re.compile(r"(?<![\w.])(?P<short>Durchm\.)(?!\w)"), "Durchmesser"),
    (
        re.compile(r"\b[Dd]ie\s(?P<short>max\.\szul\.\s)(?=[A-Z\u00c4\u00d6\u00dc])"),
        "maximal zul\u00e4ssige ",
    ),
    (
        re.compile(r"\bDer\s(?P<short>max\.\szul\.\s)(?=[A-Z\u00c4\u00d6\u00dc])"),
        "maximal zul\u00e4ssige ",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Best\.)(?=-N(?:r\.|ummer))"), "Bestell"),
    (re.compile(r"(?<![\w.])(?P<short>Art\.)(?=-N(?:r\.|ummer))"), "Artikel"),
    (re.compile(r"(?<![\w.])(?P<short>Rechn\.)(?=-N(?:r\.|ummer))"), "Rechnungs"),
    (re.compile(r"(?<![\w.])(?P<short>Kd\.)(?=-N(?:r\.|ummer))"), "Kunden"),
    (re.compile(r"(?<![\w.])(?P<short>Wi\.-Sem\.)(?!\w)"), "Wintersemester"),
    (re.compile(r"(?<![\w.])(?P<short>So\.-Sem\.)(?!\w)"), "Sommersemester"),
    # manuscripts, biology, statistics and prices (#2965)
    (re.compile(r"(?:\u00fc\.|\u00fcber)\s(?P<short>NN)(?![\w-])"), "Normalnull"),
    (re.compile(r"(?<![\w.])(?P<short>Bl\.)(?=\s\d)"), "Blatt"),
    (
        re.compile(
            r"\b(?:[Ss]iehe|[Ii]n|[Aa]us|[Vv]gl\.|[Vv]ergleiche|[Dd]ie|[Dd]er|[Dd]en|und)\s(?P<short>Hss\.)(?=\s\d)"
        ),
        "Handschriften",
    ),
    (
        re.compile(
            r"\b(?:[Ss]iehe|[Ii]n|[Aa]us|[Vv]gl\.|[Vv]ergleiche|[Dd]ie|[Dd]er|[Dd]en)\s(?P<short>Hs\.)(?=\s\d)"
        ),
        "Handschrift",
    ),
    (
        re.compile(
            r"\b[A-Z][a-z]{3,}\s(?P<short>spp\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d\u00b1=<>]|[,;:)])"
        ),
        "Spezies",
    ),
    (
        re.compile(r"\b[A-Z][a-z]{3,}\s(?P<short>spp)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"),
        "Spezies",
    ),
    (
        re.compile(
            r"\b[A-Z][a-z]{3,}\s(?P<short>sp\.)(?=\s(?!z\s|nov|n\.)[a-z\u00e4\u00f6\u00fc(\[]|[,;:)])"
        ),
        "Spezies",
    ),
    (
        re.compile(r"\b[A-Z][a-z]{3,}\s(?P<short>sp)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"),
        "Spezies",
    ),
    (re.compile(rf"{_BELOW_A_SPECIES}(?P<short>subsp\.)(?=\s[a-z]{{3}})"), "Subspezies"),
    (re.compile(rf"{_BELOW_A_SPECIES}(?P<short>ssp\.)(?=\s[a-z]{{3}})"), "Subspezies"),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Standardabw\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d\u00b1=<>]|[,;:)])"
        ),
        "Standardabweichung",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>Standardabw)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"),
        "Standardabweichung",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Gleichg\.)(?=\s(?:\d|\(\d))"), "Gleichung"),
    (re.compile(r"(?<![\w.])(?P<short>gdw\.)(?=\s)"), "genau dann wenn"),
    (re.compile(r"(?<![\w.])(?P<short>Def\.-Bereich)"), "Definitionsbereich"),
    (re.compile(r"(?<![\w.])(?P<short>bezgl\.)(?!\w)"), "bez\u00fcglich"),
    (
        re.compile(
            r"\b(?:gilt|gelten|ist|sind|wird|werden|kann|muss|hat)\s(?P<short>i\.\s?A\.)(?=\s(?:nicht|kein\w*|nur|auch|schon|immer|gr\u00f6\u00dfer|kleiner|gleich|falsch|wahr)(?!\w))"
        ),
        "im Allgemeinen",
    ),
    (
        re.compile(
            r"(?:\u20ac|Euro|St\.|St\u00fcck)\s(?P<short>p\.\s?P\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d\u00b1=<>]|[,;:)])"
        ),
        "pro Person",
    ),
    (
        re.compile(
            r"(?:\u20ac|Euro|St\.|St\u00fcck)\s(?P<short>p\.\s?P)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"
        ),
        "pro Person",
    ),
    (
        re.compile(
            r"(?:\u20ac|Euro)\s(?P<short>p\.\s?M\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d\u00b1=<>]|[,;:)])"
        ),
        "pro Monat",
    ),
    (
        re.compile(r"(?:\u20ac|Euro)\s(?P<short>p\.\s?M)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"),
        "pro Monat",
    ),
    (
        re.compile(
            r"\b[Ii]m\s(?P<short>EG)(?=\s(?:und|oder|sowie|ist|sind|liegt|befinde\w+|wohnt|links|rechts)(?!\w)|\s?[(\[]|[.,;)]|\s*\Z)"
        ),
        "Erdgeschoss",
    ),
    # old money, case notes and the law (#2962)
    (
        re.compile(r"\d\s(?P<short>fl\.)(?=\s(?:[a-z\u00e4\u00f6\u00fc]|\d+\s(?:kr|Kr|x|\u00df)))"),
        "Gulden",
    ),
    (
        re.compile(
            r"(?:Gulden|fl\.),?\s(?:und\s)?\d+\s(?P<short>kr\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d]|[,;)])"
        ),
        "Kreuzer",
    ),
    (
        re.compile(
            r"(?:Gulden|fl\.),?\s(?:und\s)?\d+\s(?P<short>kr)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"
        ),
        "Kreuzer",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>b\.\s?Bed\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d]|[,;)])"),
        "bei Bedarf",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>b\.\s?Bed)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"),
        "bei Bedarf",
    ),
    (
        re.compile(
            r"\b(?:war|waren|ist|sind|weiter|Befund|weitgehend|klinisch|sonst|Thorax|Abdomen|EKG|Sono|CT|MRT)\s(?P<short>o\.\s?B\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d]|[,;)])"
        ),
        "ohne Befund",
    ),
    (
        re.compile(
            r"\b(?:war|waren|ist|sind|weiter|Befund|weitgehend|klinisch|sonst|Thorax|Abdomen|EKG|Sono|CT|MRT)\s(?P<short>o\.\s?B)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"
        ),
        "ohne Befund",
    ),
    (re.compile(r"\d(?P<short>-j\.)(?=\s[a-z\u00e4\u00f6\u00fc(]|[,;)])"), "-j\u00e4hrig"),
    (re.compile(r"(?<![\w.])(?P<short>Bds\.)(?=\s[a-z\u00e4\u00f6\u00fc])"), "Beidseits"),
    (
        re.compile(r"(?<![\w.])(?P<short>m\.\s?w\.\s?N\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d]|[,;)])"),
        "mit weiteren Nachweisen",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>m\.\s?w\.\s?N)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"),
        "mit weiteren Nachweisen",
    ),
    (re.compile(r"\b[Dd]ie\s(?P<short>a\.\s?A\.)(?=\s[a-z\u00fc(]|[,;)])"), "andere Ansicht"),
    (
        re.compile(r"\b(?:[Dd]er|[Ee]iner)\s(?P<short>a\.\s?A\.)(?=\s[a-z\u00fc(]|[,;)])"),
        "anderen Ansicht",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>a\.\s?A\.)(?=\s(?:ist|sind|war|aber|noch|wohl)(?!\w))"),
        "anderer Ansicht",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>A\.\s?A\.)(?=\s(?:ist|sind|war|aber|noch|wohl)(?!\w))"),
        "Anderer Ansicht",
    ),
    (re.compile(r"\d\s(?P<short>a\.\s?E\.)(?=\s[a-z\u00fc(]|[,;)])"), "am Ende"),
    (
        re.compile(r"(?<![\w.])(?P<short>I\.\s?V\.\s?m\.)(?=\s(?:\u00a7|Art|Abs|Paragraf))"),
        "In Verbindung mit",
    ),
    (re.compile(r"\b(?:[Dd]er|[Dd]ie)\s(?P<short>Bekl\.)(?=\s[a-z\u00fc(]|[,;)])"), "Beklagte"),
    (re.compile(r"\b(?:[Dd]e[mns])\s(?P<short>Bekl\.)(?=\s[a-z\u00fc(]|[,;)])"), "Beklagten"),
    (re.compile(r"\d\s(?P<short>Rp\.)(?=\s[a-z\u00e4\u00f6\u00fc(\[\d]|[,;)])"), "Rappen"),
    (re.compile(r"\d\s(?P<short>Rp)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"), "Rappen"),
    # everyday words after an article, and names (#2960)
    (
        re.compile(
            r"(?<![\w.])(?<!Dr\.\s)(?<!Doktor\s)(?P<short>med\.)(?=\s(?!dent\.|vet\.|habil\.)[a-z\u00e4\u00f6\u00fc])"
        ),
        "medizinisch",
    ),
    *(
        (
            re.compile(
                rf"\b(?:[Dd]ie|[Dd]er|[Ee]iner?|[Zz]ur|[Dd]ieser?|[Ii]hre[r]?|[Ss]einer?)\s(?P<short>{short}\.)(?=\s[a-z\u00e4\u00f6\u00fc(]|[,;)])"
            ),
            full,
        )
        for short, full in (
            ("Entf", "Entfernung"),
            ("Geschw", "Geschwindigkeit"),
            ("Ges", "Gesellschaft"),
            ("Zschr", "Zeitschrift"),
            ("Ztg", "Zeitung"),
            ("Slg", "Sammlung"),
            ("Lfg", "Lieferung"),
            ("Bibl", "Bibliothek"),
            ("Beh", "Behandlung"),
            ("Unters", "Untersuchung"),
            ("Th", "Therapie"),
            ("Op", "Operation"),
            ("\u00dcbers", "\u00dcbersetzung"),
        )
    ),
    *(
        (
            re.compile(
                rf"\b(?:[Dd]er|[Dd]e[nm]|[Ii]m|[Vv]om|[Zz]um|[Bb]eim|[Ee]in|[Ee]ine[nm]|[Aa]m|[Dd]iese[rnm]|[Aa]nderen)\s(?P<short>{short}\.)(?=\s[a-z\u00e4\u00f6\u00fc(]|[,;)])"
            ),
            full,
        )
        for short, full in (
            ("Ldkr", "Landkreis"),
            ("Lkr", "Landkreis"),
            ("Nachm", "Nachmittag"),
            ("Vorm", "Vormittag"),
            ("Stellv", "Stellvertreter"),
            ("Sekr", "Sekret\u00e4r"),
            ("Zeitr", "Zeitraum"),
            ("Schriftst", "Schriftsteller"),
        )
    ),
    *(
        (
            re.compile(
                rf"\b(?:[Dd]as|[Dd]em|[Ii]m|[Vv]om|[Zz]um|[Bb]eim|[Aa]m|[Ee]in|[Ee]inem|[Dd]iese[sm])\s(?P<short>{short}\.)(?=\s[a-z\u00e4\u00f6\u00fc(]|[,;)])"
            ),
            full,
        )
        for short, full in (
            ("Inst", "Institut"),
            ("Sem", "Seminar"),
            ("Zit", "Zitat"),
            ("Exempl", "Exemplar"),
            ("Min", "Ministerium"),
        )
    ),
    (re.compile(r"\b[Dd]er\s(?P<short>Vors\.)(?=\s[a-z(]|[,;)])"), "Vorsitzende"),
    (re.compile(r"\b[Dd]er\s(?P<short>Min\.)(?=\s[a-z(]|[,;)])"), "Minister"),
    (re.compile(r"\b[Dd]er\s(?P<short>Pr\u00e4s\.)(?=\s[a-z(]|[,;)])"), "Pr\u00e4sident"),
    (
        re.compile(
            r"\b[Dd]er\s(?P<short>Art\.)(?=\s(?:ist|war|wurde|wird|hat|zeigt|beschreibt)\s)"
        ),
        "Artikel",
    ),
    (
        re.compile(r"\b[Dd]er\s(?P<short>Abs\.)(?=\s(?:ist|war|wurde|wird|hat|regelt|lautet)\s)"),
        "Absatz",
    ),
    (
        re.compile(r"\b[Dd]as\s(?P<short>Stat\.\s)(?=(?:Bundesamt|Landesamt|Amt|Jahrbuch))"),
        "Statistische ",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Reg\.-Bez\.)(?=\s[a-z]|[,;)])"), "Regierungsbezirk"),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Reg\.-Bez\.\s)(?=[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df])"
        ),
        "Regierungsbezirk ",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Lit\.-Verz\.)(?!\w)"), "Literaturverzeichnis"),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Lkr\.\s)(?=[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df])"
        ),
        "Landkreis ",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Ldkr\.\s)(?=[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df])"
        ),
        "Landkreis ",
    ),
    (
        re.compile(
            r"\b(?:[Dd]er|[Ii]m)\s(?P<short>Bez\.\s)(?=[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df])"
        ),
        "Bezirk ",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Fam\.\s)(?=[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df])"
        ),
        "Familie ",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Gebr\.\s)(?=[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df])"
        ),
        "Gebr\u00fcder ",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Mag\.\s)(?=[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df])"
        ),
        "Magister ",
    ),
    (
        re.compile(
            r"(?<![\w.])(?<!Die\s)(?<!die\s)(?P<short>Ing\.\s)(?=[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df])"
        ),
        "Ingenieur ",
    ),
    (
        re.compile(
            r"\b[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df-]+\s(?P<short>jun\.)(?=\s[a-z\u00e4\u00f6\u00fc(]|[,;)])"
        ),
        "junior",
    ),
    (
        re.compile(
            r"\b[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df-]+\s(?P<short>sen\.)(?=\s[a-z\u00e4\u00f6\u00fc(]|[,;)])"
        ),
        "senior",
    ),
    # music, wards, manuscripts, buildings and meetings (#2958)
    (re.compile(r"(?<![\w.])(?P<short>i\.\s?M\.)(?=\s\d(?!:\d))"), "im Mittel"),
    (re.compile(r"(?<![\w.])(?P<short>i\.\s?M\.)(?=\s1\s?:\s?\d)"), "im Ma\u00dfstab"),
    (
        re.compile(
            r"\b(?:[Dd]ie|[Dd]er|[Ee]ine[r]?|[Dd]iese[r]?)\s(?P<short>Hs\.)(?=\s[a-z]|[,;)])"
        ),
        "Handschrift",
    ),
    (re.compile(r"(?<=\d\s)(?P<short>Bl\.)(?!\w|\s?\d)"), "Blatt"),
    (re.compile(r"\b1[5-9]\d\d\s\(?(?P<short>n\.\s?St\.)(?!\w)"), "neuen Stils"),
    (re.compile(r"\b1[5-9]\d\d\s\(?(?P<short>a\.\s?St\.)(?!\w)"), "alten Stils"),
    (
        re.compile(
            r"\b(?:ist|sind|war|waren|wird|werden|wurden?)\s[^.;:!?]{0,60}\s(?P<short>verpfl\.)(?!\w)"
        ),
        "verpflichtet",
    ),
    (
        re.compile(r"\b[Dd]ie\s(?P<short>Beschl\.)(?=\s(?:wurden|werden|sind|waren)\s)"),
        "Beschl\u00fcsse",
    ),
    (re.compile(r"\b[Dd]er\s(?P<short>Beschl\.)(?=\s(?:wurde|wird|ist|war)\s)"), "Beschluss"),
    (
        re.compile(
            r"(?:\b[Ii]m|\b[Dd]as|\b[Ll]t\.|\b[Ss]\.|\bsiehe|\b[Ll]aut|\b[Vv]gl\.)\s(?P<short>Prot\.)(?!\w|\sS\.\s?\d)"
        ),
        "Protokoll",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Prot\.\s)(?=S\.\s?\d)"), "Protokoll "),
    (re.compile(r"\b(?:1\d|20)\d\d\s(?P<short>err\.)(?!\w)"), "errichtet"),
    (re.compile(r"\b(?:1\d|20)\d\d\s(?P<short>umgeb\.)(?!\w)"), "umgebaut"),
    (re.compile(r"\b(?:1\d|20)\d\d\s(?P<short>abger\.)(?!\w)"), "abgerissen"),
    (re.compile(r"\b(?:1\d|20)\d\d\s(?P<short>renov\.)(?!\w)"), "renoviert"),
    (
        re.compile(r"\bauf\s(?:pH\s)?\d[\d,]*\s(?:\S{1,4}\s)?(?P<short>eingest\.)(?!\w)"),
        "eingestellt",
    ),
    (
        re.compile(
            r"\b(?:[Dd]ie|[Dd]er|[Ee]iner?|[Dd]ieser?)\s(?P<short>Gde\.)(?!\w|\s[A-Z\u00c4\u00d6\u00dc])"
        ),
        "Gemeinde",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Gde\.\s)(?=[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc])"
        ),
        "Gemeinde ",
    ),
    (re.compile(r"(?<![\w.])(?P<short>tlw\.)(?!\w)"), "teilweise"),
    (
        re.compile(
            r"\b(?:[Dd]ie|[Ee]ine|[Dd]iese|[Dd]er)\s(?P<short>Veranst\.)(?=\s(?:ist|findet|fand|beginnt|war|wird)\s)"
        ),
        "Veranstaltung",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>jew\.)(?=\s(?:am|im|um|in|von|vom|f\u00fcr|mit|nach|zu|zum|zur|bei|ab)\s)"
        ),
        "jeweils",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Vl\.)(?=\s(?:und|u\.)\s(?:Vc|Va|Vla|Br)\.|,\s(?:Va|Vla|Vc|Br)\.)"
        ),
        "Violine",
    ),
    (
        re.compile(
            r"(?:\bVl\.|\bV[l]?a\.|\bBr\.|\bVioline)\s?(?:und|u\.|,)\s(?P<short>Vc\.)(?!\w)"
        ),
        "Violoncello",
    ),
    (
        re.compile(
            r"\b(?:h\u00e4ngt|steht|findet|fand|tagt|sitzt|Sitzung|Seminar|Vorlesung|Sprechstunde|Unterricht|B\u00fcro)(?!\w)[^.;!?]{0,40}\s(?P<short>R\.)(?=\s\d)"
        ),
        "Raum",
    ),
    *(
        (
            re.compile(rf"(?<=\d\.\s)(?P<short>{day}\.)(?=\s(?:im|des|eines|jeden)\s)"),
            full,
        )
        for day, full in (
            ("Mo", "Montag"),
            ("Di", "Dienstag"),
            ("Mi", "Mittwoch"),
            ("Do", "Donnerstag"),
            ("Fr", "Freitag"),
            ("Sa", "Samstag"),
        )
    ),
    *(
        (
            re.compile(
                rf"(?:\b(?:Pr\u00e4[st]|Perf|Fut)\.|\b(?:Pr\u00e4sens|Pr\u00e4teritum|Perfekt|Futur))\s(?P<short>{mood}\.)(?!\w)"
            ),
            full,
        )
        for mood, full in (
            ("Ind", "Indikativ"),
            ("Konj", "Konjunktiv"),
            ("Akt", "Aktiv"),
            ("Pass", "Passiv"),
        )
    ),
    # mathematics, grammar, food and law (#2956)
    (re.compile(r"(?<![\w.])(?P<short>konv\.)(?=\s(?:gegen|f\.\s?[s\u00fc]\.))"), "konvergiert"),
    (
        re.compile(
            r"\b(?:wurden?|worden|ist|sind)\s(?:(?:\d{4}|\w+\.?)\s){0,3}(?P<short>publ\.)(?!\w)"
        ),
        "publiziert",
    ),
    (
        re.compile(
            r"\b(?:wurden?|worden|ist|sind)\s(?:(?:\d{4}|\w+\.?)\s){0,3}(?P<short>eingest\.)(?!\w)"
        ),
        "eingestellt",
    ),
    (re.compile(r"\b[Dd]as\s(?P<short>Ms\.)(?!\w)"), "Manuskript"),
    (
        re.compile(
            r"\b(?:Sg\.|Pl\.|Singular|Plural)\s(?P<short>Pr\u00e4s\.)(?!\w|\s(?:Ind|Konj|Akt|Pass)\.)"
        ),
        "Pr\u00e4sens",
    ),
    (
        re.compile(
            r"\b[Ii]m\s(?P<short>Pl\.)(?!\w|\s(?:Pr\u00e4[st]|Perf|Fut|Ind|Konj|Akt|Pass)\.)"
        ),
        "Plural",
    ),
    (re.compile(r"\b(?:Jh\.|Jahrhundert|\d{4})\s(?P<short>bel\.)(?!\w)"), "belegt"),
    (
        re.compile(r"\b(?:[Dd]ie|[Ee]ine|[Dd]er)\s(?P<short>Fkt\.)(?=\s(?:[a-zA-Z]\s|ist\s))"),
        "Funktion",
    ),
    (re.compile(r"\bist\s(?P<short>stet\.)(?!\w)"), "stetig"),
    (re.compile(r"(?<![\w.])(?P<short>Herzfr\.)(?!\w)"), "Herzfrequenz"),
    (re.compile(r"\b[Ii]m\s(?P<short>\u00d8)(?!\w)"), "Durchschnitt"),
    (
        re.compile(
            r"\d\s[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc]+/min(?P<short>(?<=[a-z]/min)\.)(?=\s[a-z\u00e4\u00f6\u00fc])"
        ),
        "",
    ),
    (re.compile(r"\d\s?g\s(?P<short>Eiw\.)(?!\w)"), "Eiwei\u00df"),
    (re.compile(r"\d\s?g\s(?P<short>Ballastst\.)(?!\w)"), "Ballaststoffe"),
    (
        re.compile(r"\b(?:mittl\.|mittleren?|durchschnittlichen?)\s(?P<short>Diff\.)(?!\w)"),
        "Differenz",
    ),
    (re.compile(r"(?<![\w.])(?P<short>i\.\s?d\.\sAnamn\.)(?!\w)"), "in der Anamnese"),
    (re.compile(r"\b(?:je|pro)\s(?P<short>St\.)(?!\w)"), "St\u00fcck"),
    (re.compile(r"(?<![\w.])(?P<short>Dtzd\.)(?!\w)"), "Dutzend"),
    (re.compile(r"\b(?:[Dd]ie|[Dd]er|[Ee]ine)\s(?P<short>Abt\.)(?=\s[a-z])"), "Abteilung"),
    (re.compile(r"(?<![\w.])(?P<short>Mindestl\.)(?!\w)"), "Mindestlohn"),
    (re.compile(r"\b(?:[Dd]as|[Dd]iese[sm]|[Ii]m)\s(?P<short>Verf\.)(?!\w)"), "Verfahren"),
    # laboratories, medicine, law and schools (#2954)
    (
        re.compile(
            r"(?<![\w.])(?P<short>a\.\s?d\.)(?=\s(?:\w+ten\sJahrhundert|\d{1,2}\.\s?(?:Jh|Jahrh)))"
        ),
        "aus dem",
    ),
    *(
        (
            re.compile(
                rf"\b(?:[1-4]\.|(?:erste|zweite|dritte|vierte)[ns]?)\s(?P<short>{quarter})(?=\s\d)"
            ),
            "Quartal",
        )
        for quarter in (r"Qu\.", r"Quart\.", r"Qrt\.")
    ),
    *(
        (re.compile(rf"(?<![\w.])(?P<short>{side})(?=\s(?:von|vom|des|der|davon)(?!\w))"), said)
        for side, said in (
            (r"sw\.", "s\u00fcdwestlich"),
            (r"nw\.", "nordwestlich"),
            (r"s\u00f6\.", "s\u00fcd\u00f6stlich"),
            (r"n\u00f6\.", "nord\u00f6stlich"),
        )
    ),
    (re.compile(r"(?:%|\bProzent)\s(?P<short>Ausb\.)(?!\w)"), "Ausbeute"),
    (re.compile(r"\((?P<short>Lit\.)(?=\s\d[^()]{0,24}(?:\u00b0|Grad))"), "Literatur"),
    (re.compile(r"(?<![\w.])(?P<short>i\.\s?Vak\.)(?!\w)"), "im Vakuum"),
    (re.compile(r"\bpH(?:-Wert)?\s(?P<short>v\.)(?=\s\d)"), "von"),
    (
        re.compile(r"(?<![\w.])(?P<short>jew\.)(?=\s(?:\d|eine?[mnrs]?\s|zwei|drei|vier))"),
        "jeweils",
    ),
    (
        re.compile(
            r"\b(?:[Ii]n|[Nn]ach|[Gg]em\u00e4\u00df)\s(?P<short>st\.\s)(?=Rspr\.|Rechtsprechung)"
        ),
        "st\u00e4ndiger ",
    ),
    (re.compile(r"\b(?:[Dd]ie|ist)\s(?P<short>st\.\s)(?=Rspr\.|Rechtsprechung)"), "st\u00e4ndige "),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Ma\u00dfn\.)(?=\s(?:wurde|wird|ist|war|gilt|tritt|dient)\s)"
        ),
        "Ma\u00dfnahme",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Ma\u00dfn\.)(?=\s(?:wurden|werden|sind|waren|gelten|treten|dienen)\s)"
        ),
        "Ma\u00dfnahmen",
    ),
    (
        re.compile(
            r"\b(?:wurden?|wird|werden)\s(?:nochmals\s|erneut\s)?(?:bis|um)\s(?:[^.;:!?]|(?<=\d)\.){1,40}\s(?P<short>verl\.)(?!\w)"
        ),
        "verl\u00e4ngert",
    ),
    (re.compile(r"\d\s(?P<short>Sch\u00fcl\.)(?!\w)"), "Sch\u00fcler"),
    (re.compile(r"\d\s(?P<short>Lehrkr\.)(?!\w)"), "Lehrkr\u00e4fte"),
    (
        re.compile(r"(?<![\w.])(?P<short>fragm\.)(?=\s(?:erhalten|\u00fcberliefert))"),
        "fragmentarisch",
    ),
    # papers in statistics, laboratories, libraries and buildings (#2950)
    (re.compile(r"(?<=\d\s)(?P<short>Beob\.)(?!\w)"), "Beobachtungen"),
    (re.compile(r"(?<![\w.])(?P<short>Std\.-F)(?=ehler)"), "Standardf"),
    (re.compile(r"(?<![\w.])(?P<short>Std\.-A)(?=bweichung)"), "Standarda"),
    (re.compile(r"(?<![\w.])(?P<short>Std\.-Abw\.)(?!\w)"), "Standardabweichung"),
    (
        re.compile(
            r"(?<![\w.])(?<!\d\s)(?P<short>m\.)(?=\s(?:weniger|mehr|mindestens|wenig|viel|dem|der|den|einem|einer)\s)"
        ),
        "mit",
    ),
    (re.compile(r"(?<![\w.])(?P<short>halbj\.)(?=\s[a-z]|[,;)]|\s*\Z)"), "halbj\u00e4hrlich"),
    (
        re.compile(
            r"\b[Dd]ie\s(?P<short>Abb\.)(?=\s(?:zeigt|ist|stellt|gibt|re\.|li\.|rechts|links|oben|unten)(?!\w))"
        ),
        "Abbildung",
    ),
    (
        re.compile(r"\b(?:Abb\.|Abbildung|Bild|Foto|oben|unten)\s(?P<short>re\.)(?=\s[a-z]|[,;)])"),
        "rechts",
    ),
    (
        re.compile(r"\b(?:Abb\.|Abbildung|Bild|Foto|oben|unten)\s(?P<short>li\.)(?=\s[a-z]|[,;)])"),
        "links",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>v\.)(?=\s(?:au\u00dfen|innen|oben|unten|hinten|vorne?|rechts|links|dort|hier)(?!\w))"
        ),
        "von",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>v\.)(?=\s\d{1,2}(?:[:.]\d\d)?(?:\sUhr)?\s?(?:[\u2013-]|bis)\s?\d{1,2}(?:[:.]\d\d)?\s(?:Uhr|h)(?!\w))"
        ),
        "von",
    ),
    (
        re.compile(r"\d{4}\s(?P<short>b\.)(?=\s\d{1,2}\.\s?(?:\d{1,2}\.|[A-Z]))"),
        "bis",
    ),
    (
        re.compile(
            r"\b(?:[Bb]zgl\.|[Bb]ez\u00fcglich|[Ww]egen|[Ww]g\.|[Tt]rotz|[Ww]\u00e4hrend|[Hh]insichtlich)\s(?P<short>d\.\s)"
            r"(?=[A-Z\u00c4\u00d6\u00dc]\w+(?:en|ung|heit|keit|tion|t\u00e4t)(?!\w))"
        ),
        "der ",
    ),
    (
        re.compile(
            r"\b(?:[Ee]s|[Ee]r|[Dd](?:as|er)\s[A-Z\u00c4\u00d6\u00dc]\w+)\s(?P<short>entst\.)(?=\s(?:um|im|in|aus|durch|nach|vor|ab|zwischen|\d{4})(?!\w))"
        ),
        "entstand",
    ),
    (
        re.compile(r"\b(?:wurden?|worden|bereits|\d{4})\s(?P<short>ver\u00f6ff\.)(?!\w)"),
        "ver\u00f6ffentlicht",
    ),
    # trials, grammar, manuscripts, law and proofs (#2947)
    (
        re.compile(r"(?:/kg|\bpro\sKilogramm)\s(?P<short>KG/(?:Tag|d))(?!\w)"),
        "K\u00f6rpergewicht pro Tag",
    ),
    (re.compile(r"(?:/kg|\bpro\sKilogramm)\s(?P<short>KGW?)(?![\w/])"), "K\u00f6rpergewicht"),
    # "2 h bei RT ger\u00fchrt" (#3088)
    (
        re.compile(rf"\b{_KEPT_DE}\b[^.;()]{{0,40}}?\s(?:bei|auf)\s(?P<short>RT)(?!\w)"),
        "Raumtemperatur",
    ),
    (
        re.compile(
            r"\bbei\s(?P<short>RT)(?=\s(?:\u00fcber\sNacht|f\u00fcr\s\d|\(\d|[a-z\u00e4\u00f6\u00fc]{0,12}"
            r"(?:ger\u00fchrt|inkubiert|gelagert|getrocknet|aufbewahrt)\b))"
        ),
        "Raumtemperatur",
    ),
    (re.compile(r"\b(?:in|auf)\s[2-9]\s(?P<short>ED)(?!\w)"), "Einzeldosen"),
    (
        re.compile(
            r"(?:\A|[.!?:]\s)(?P<short>Pat\.)(?=\s(?:mit|ohne|unter|ab|\u00fcber|erhielten|wurden|waren|hatten"
            r"|sind|werden|haben)\s)"
        ),
        "Patienten",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>ausgeschl\.)(?=[,;)]|\s[a-z]|\s*\Z|\s(?:Der|Die|Das|Es|Sie|Er|Wir|In|Im)\s)"
        ),
        "ausgeschlossen",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>geschl\.)(?=[,;)]|\s(?:und|oder|wurden?|war|ist)\s|\s*\Z)"
        ),
        "geschlossen",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Ind\.\s)(?=(?:Perf|Pr\u00e4s|Pr\u00e4t)\.)"), "Indikativ "),
    (re.compile(r"(?<![\w.])(?P<short>Konj\.\s)(?=(?:Perf|Pr\u00e4s|Pr\u00e4t)\.)"), "Konjunktiv "),
    (re.compile(r"(?<![\w.])(?P<short>Part\.\s)(?=(?:Perf|Pr\u00e4s)\.)"), "Partizip "),
    (
        re.compile(
            r"\b(?:Part\.|Partizip|Ind\.|Indikativ|Konj\.|Konjunktiv)\s(?P<short>Perf\.)(?!\w)"
        ),
        "Perfekt",
    ),
    (
        re.compile(
            r"\b(?:Part\.|Partizip|Ind\.|Indikativ|Konj\.|Konjunktiv)\s(?P<short>Pr\u00e4s\.)(?!\w|\s(?:Ind|Konj|Akt|Pass)\.)"
        ),
        "Pr\u00e4sens",
    ),
    *(
        (
            re.compile(
                r"\b(?:[Ii]m|[Vv]om|[Zz]um|[Bb]eim|[Dd]em)\s\w+(?:\.|en)\s(?:und|oder|u\.|bis\szum)\s"
                rf"(?P<short>{short}\.)(?!\w|\s{_A_NAME})"
            ),
            f"{name}en",
        )
        for short, name in (
            ("Ahd", "Althochdeutsch"),
            ("Mhd", "Mittelhochdeutsch"),
            ("Nhd", "Neuhochdeutsch"),
            ("Lat", "Lateinisch"),
            ("Griech", "Griechisch"),
        )
    ),
    (
        re.compile(
            r"(?:\b(?:[Dd](?:er|ie)|[Dd]iese[rn]?|[Ee]iner?|\w{2,}(?:sche|ste|ite|eue)[nr]?)|\b\d\d?\.|\b(?:frz|dt|engl|lat|krit)\.)"
            r"\s(?P<short>Ausg\.)(?!\w|\s(?:sind|waren|wurden|haben)\s)"
        ),
        "Ausgabe",
    ),
    (re.compile(r"(?<![\w.])(?<!\d\s)(?P<short>Hs\.\s)(?=[A-Z](?![\w.]))"), "Handschrift "),
    (re.compile(r"\b(?:[Ii]n|[Aa]b|[Zz]u)\s(?P<short>V\.)(?=\s\d)"), "Vers"),
    (
        re.compile(
            rf"(?<![\w.])(?<!\b[Ii]m\s)(?P<short>Gen\.\s)(?!(?:Sg|Pl|Sing|Plur|Singular|Plural|Part|Attr)\w*)(?={_A_NAME})"
        ),
        "General ",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>a\.\s?A\.)(?=\s(?:ist|sind|war|nur|aber|jedoch|wohl|dagegen)\s)"
        ),
        "anderer Ansicht",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>O\.\s?B\.\s?d\.\s?A\.)(?!\w)"),
        "Ohne Beschr\u00e4nkung der Allgemeinheit",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>o\.\s?B\.\s?d\.\s?A\.)(?!\w)"),
        "ohne Beschr\u00e4nkung der Allgemeinheit",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>def\.)(?=\s(?:ist|sind|wird|werden|als|durch)(?!\w))"),
        "definiert",
    ),
    (
        re.compile(
            r"\b(?:[Ee]iner|[Ee]ine[mn]|[Dd]e[rmn]|[Mm]it)\s[\w]+-(?P<short>stuf\.\s?)(?!\w\.)"
        ),
        "stufigen ",
    ),
    (re.compile(r"\b(?:[Ee]ine|[Dd]ie)\s[\w]+-(?P<short>stuf\.\s?)(?!\w\.)"), "stufige "),
    (
        re.compile(
            r"\b[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df]{2,}(?P<short>temp\.)(?!\w)"
        ),
        "temperatur",
    ),
    (re.compile(r"\bKfz(?P<short>/24\s?h)(?!\w)"), " pro 24 Stunden"),
    (re.compile(r"\b[Dd]ie\s(?P<short>Tab\.)(?=\s(?:zeigen|enthalten|geben|sind)\s)"), "Tabellen"),
    (
        re.compile(
            r"\b[Dd](?:ie|er)\s(?P<short>Tab\.)(?=\s(?!(?:zeigen|enthalten|geben|sind)\s)[a-z])"
        ),
        "Tabelle",
    ),
    (re.compile(r"\b(?:je|pro)\s(?P<short>Gr\.)(?!\w|\s\d)"), "Gruppe"),
    *(
        (re.compile(rf"\b{before}\s(?P<short>Stat\.\s)(?=(?:Bundes|Landes)amt)"), f"{said} ")
        for before, said in (
            ("(?:[Ll]aut|[Nn]ach|[Vv]on)", "Statistischem"),
            ("(?:[Vv]om|[Dd]e[ms]|[Bb]eim|[Ii]m|[Zz]um)", "Statistischen"),
            ("[Dd]as", "Statistische "),
        )
    ),
    # offices, houses, clubs and the book trade (#2944)
    (
        re.compile(
            r"\b(?:[Ee]s|[Ee]r|[Dd](?:as|er)\s[A-Z\u00c4\u00d6\u00dc]\w+)\s(?P<short>ersch\.)"
            r"(?=\s(?:in\s|im\s)?(?:1[5-9]|20)\d\d(?!\d))"
        ),
        "erschien",
    ),
    (re.compile(r"(?<![\w.])(?P<short>nachgedr\.)(?!\w)"), "nachgedruckt"),
    (re.compile(r"(?<![\w.])(?P<short>ungedr\.)(?!\w)"), "ungedruckt"),
    (re.compile(r"\b(?:[Dd]ie|[Dd]er|[Ee]ine[rn]?)\s(?P<short>Vorl\.)(?=\s[a-z])"), "Vorlesung"),
    (
        re.compile(
            r"(?:\b(?:[Aa]nz|Z)ahl|\bAnteil|%|\bProzent)\s(?P<short>d\.\s)(?=[A-Z\u00c4\u00d6\u00dc]\w{2,}|[a-z]+n\s[A-Z\u00c4\u00d6\u00dc])"
        ),
        "der ",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>i\.\s?d\.\s)"
            r"(?=(?:N\u00e4he|Stadt|Schweiz|T\u00fcrkei|Schule|Klinik|Kirche|Praxis|Literatur|Forschung|Mitte|Nacht|Woche)(?!\w))"
        ),
        "in der ",
    ),
    *(
        (
            re.compile(
                rf"\b(?:[Ii]m|[Aa]b|[Ss]eit|[Bb]is|[Ee]nde|[Aa]nfang|[Mm]itte)\s(?P<short>{short}\.)(?=\s[a-z\u00e4\u00f6\u00fc])"
            ),
            month,
        )
        for short, month in (
            ("Jan", "Januar"),
            ("Febr?", "Februar"),
            ("Apr", "April"),
            ("Aug", "August"),
            ("Sept?", "September"),
            ("Okt", "Oktober"),
            ("Nov", "November"),
            ("Dez", "Dezember"),
        )
    ),
    (re.compile(r"(?<![\w.])(?P<short>heir\.)(?=\s(?:\d{4}|am\s|in\s|im\s))"), "heiratete"),
    (
        re.compile(r"\d(?::|\szu\s)\d{1,2}\s(?P<short>i\.\s?E\.)(?!\w)"),
        "im Elfmeterschie\u00dfen",
    ),
    (re.compile(r"(?<=\d\s[mcd]m\s)(?P<short>gr\.)(?!\w)"), "gro\u00df"),
    (re.compile(r"(?<=\d\sm\s)(?P<short>gr\.)(?!\w)"), "gro\u00df"),
    (re.compile(r"\b(?:wurde|worden|\d{4})\s(?P<short>gegr\.)(?!\s\d|\w)"), "gegr\u00fcndet"),
    (re.compile(r"\b(?:ist|sind|bereits|war|waren)\s(?P<short>vergr\.)(?!\w)"), "vergriffen"),
    (re.compile(r"(?<=\d\s)(?P<short>Ex\.)(?=\s[a-z]|[,;)]|\s*\Z)"), "Exemplare"),
    (re.compile(r"(?<![\w.])(?P<short>Min\.-Pr\u00e4s\.)(?!\w)"), "Ministerpr\u00e4sident"),
    (
        re.compile(r"\b(?:[Dd]e[rmn]|[Zz]um|[Vv]om)\s(?P<short>Bgm\.)(?!\w|\s[A-Z])"),
        "B\u00fcrgermeister",
    ),
    (
        re.compile(
            r"\b(?:[Dd]e[rmn]|[Zz]um|[Vv]om)\s(?P<short>Bgm\.\s)(?=[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc])"
        ),
        "B\u00fcrgermeister ",
    ),
    (re.compile(r"\b(?:[Dd]e[rmn]|[Ff]reier)\s(?P<short>Eintr\.)(?=\s[a-z])"), "Eintritt"),
    (re.compile(r"(?<![\w.])(?P<short>Einl\.)(?=\s(?:ab|um|ist)\s)"), "Einlass"),
    (
        re.compile(r"\b(?:[Dd]ie|[Aa]lle|[Uu]nsere|[Vv]iele)\s(?P<short>Mitgl\.)(?=\s[a-z])"),
        "Mitglieder",
    ),
    (re.compile(r"(?:\u20ac|\bEUR|\bEuro)\s(?P<short>mtl\.)(?!\w)"), "monatlich"),
    (re.compile(r"(?<!\b1\s)(?<=\d\s)(?P<short>UE)(?!\w)"), "Unterrichtseinheiten"),
    (re.compile(r"(?<![\w.])(?P<short>Wfl\.)(?!\w)"), "Wohnfl\u00e4che"),
    (re.compile(r"(?<![\w.])(?P<short>Gr(?:un)?dst\.)(?!\w)"), "Grundst\u00fcck"),
    # court, church, museum, grammar, kitchen and sport (#2941)
    (re.compile(r"(?<=\d\s)(?P<short>EW)(?![\w/])"), "Einwohner"),
    (
        re.compile(
            r"(?<![\w.])(?P<short>a\.\s?d\.\s)(?=(?:Elbe|Donau|Saale|Weser|Oder|Ruhr|Mosel|Lahn|Isar|Iller"
            r"|Spree|Havel|Aller|Ilm|Unstrut|Mulde|Sieg|Fulda|Werra|Aisch|Dosse|Enns|Ybbs|Drau|Mur)(?!\w))"
        ),
        "an der ",
    ),
    *(
        (re.compile(rf"\b{article}\s(?P<short>Kl\.)(?=[^.;:!?]*\sBekl\.)"), said)
        for article, said in (
            ("[Dd]er", "Kl\u00e4ger"),
            ("[Dd]ie", "Kl\u00e4gerin"),
            ("[Dd]em", "Kl\u00e4ger"),
        )
    ),
    (re.compile(r"(?:(?<=\d\s)|(?<=\d\.\s))(?P<short>i\.\s?K\.)(?!\w)"), "in Kraft"),
    (re.compile(r"(?<=\d\s)(?P<short>Pp\.)(?!\w)"), "Prozentpunkte"),
    (re.compile(r"(?<=\d\s[mcdk]m\s)(?P<short>lg\.)(?!\w)"), "lang"),
    (re.compile(r"(?<=\d\s[mcdk]m\s)(?P<short>br\.)(?!\w)"), "breit"),
    (re.compile(r"(?<=\d\sm\s)(?P<short>lg\.)(?!\w)"), "lang"),
    (re.compile(r"(?<=\d\sm\s)(?P<short>br\.)(?!\w)"), "breit"),
    (re.compile(r"(?<![\w.])(?P<short>a(?:uf|\.)\sLwd\.)(?!\w)"), "auf Leinwand"),
    (re.compile(r"(?<![\w.])(?P<short>Dm\.)(?=\s\d)"), "Durchmesser"),
    *(
        (re.compile(rf"(?:(?<=\()|(?<=,\s)){short}(?=\s\d+(?:,\d+)?\s(?:cm|mm|m)\b)"), said)
        for short, said in (
            (r"(?P<short>H\.)", "H\u00f6he"),
            (r"(?P<short>B\.)", "Breite"),
            (r"(?P<short>L\.)", "L\u00e4nge"),
            (r"(?P<short>T\.)", "Tiefe"),
        )
    ),
    *(
        (re.compile(rf"(?<![\w.])(?P<short>{short}\.\s)(?=(?:Sg|Pl|Singular|Plural)(?!\w))"), said)
        for short, said in _CASES_DE
    ),
    *(
        (
            re.compile(
                rf"\b(?:Nom\.|Gen\.|Dat\.|Akk\.|Nominativ|Genitiv|Dativ|Akkusativ)\s(?P<short>{short}\.)(?!\w)"
            ),
            said,
        )
        for short, said in (("Sg", "Singular"), ("Pl", "Plural"))
    ),
    (re.compile(r"\b(?:ist|sind)\s(?P<short>mask\.)(?!\w)"), "maskulin"),
    (re.compile(r"\b(?:ist|sind)\s(?P<short>fem\.)(?!\w)"), "feminin"),
    (
        re.compile(r"\b(?:[Dd]as|[Dd]em|[Ee]in|[Ee]inem|[Jj]edes)\s(?P<short>Adj\.)(?!\w)"),
        "Adjektiv",
    ),
    (
        re.compile(r"\b(?:[Dd]as|[Dd]em|[Ee]in|[Ee]inem|[Jj]edes)\s(?P<short>Subst\.)(?!\w)"),
        "Substantiv",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Pfr\.\s)(?=[A-Z\u00c4\u00d6\u00dc][a-z])"), "Pfarrer "),
    (re.compile(r"(?<![\w.])(?P<short>Kpl\.\s)(?=[A-Z\u00c4\u00d6\u00dc][a-z])"), "Kaplan "),
    (
        re.compile(
            r"\b(?:[Hh]l\.|[Hh]eilige[nr]?)\s[A-Z]\w+\s(?P<short>v\.\s)(?=[A-Z\u00c4\u00d6\u00dc][a-z])"
        ),
        "von ",
    ),
    (re.compile(r"(?<!\b1\s)(?<=\d\s)(?P<short>Wdh\.)(?!\w)"), "Wiederholungen"),
    (re.compile(r"(?<=\b1\s)(?P<short>Wdh\.)(?!\w)"), "Wiederholung"),
    (
        re.compile(r"(?<=\b1\s)(?P<short>Pr\.\s)(?=(?:Salz|Zucker|Pfeffer|Zimt|Muskat)(?!\w))"),
        "Prise ",
    ),
    (
        re.compile(r"(?<=\d\s)(?P<short>Pr\.\s)(?=(?:Salz|Zucker|Pfeffer|Zimt|Muskat)(?!\w))"),
        "Prisen ",
    ),
    (
        re.compile(
            r"(?<=\d\s)(?P<short>P(?:c?k|ck?)\.\s)"
            r"(?=(?:Hefe|Trockenhefe|Backpulver|Vanillezucker|Vanillinzucker|Puddingpulver|Sahnesteif)(?!\w))"
        ),
        "P\u00e4ckchen ",
    ),
    (
        re.compile(
            r"\d(?::|\szu\s)\d{1,2}(?:\s\(\d{1,2}(?::|\szu\s)\d{1,2}(?:[,;]\s?\d{1,2}(?::|\szu\s)\d{1,2})*\))?"
            r"\s(?P<short>n\.\s?V\.)(?!\w)"
        ),
        "nach Verl\u00e4ngerung",
    ),
    (
        re.compile(r"\b(?:Min\.|Minuten|Std\.|Stunden?)\s(?P<short>Versp\.)(?!\w)"),
        "Versp\u00e4tung",
    ),
    (
        re.compile(
            r"\b(?:[ABLK]\s?\d+|\w*(?:[Ss]tra\u00dfe|[Ss]trecke|[Bb]r\u00fccke|[Tt]unnel|[Ww]eg))\s(?:ist|war|bleibt)\s"
            r"(?P<short>gesp\.)(?!\w)"
        ),
        "gesperrt",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>So\.)(?=\s(?:\d{1,2}(?:[.:]\d\d)?\sUhr|geschl)(?!\w))"),
        "Sonntag",
    ),
    (
        re.compile(
            r"\b(?:(?:Mo|Di|Mi|Do|Fr|Sa|So)\.?|\w+tags?|Mittwochs?)\s(?P<short>geschl\.)(?!\w)"
        ),
        "geschlossen",
    ),
    *_SUNS["de"],
    *_PER_ONE["de"],
    # "bis z. 31.12.2025", "n. d. Essen", "2. Etg.", "im 3. OG", "3-Zi.-Whg." (#2928)
    (re.compile(r"(?<=[a-zäöüß]\s)(?P<short>z\.)(?=\s\d{1,2}\.(?:\s?\d|\s[A-ZÄÖÜ]))"), "zum"),
    (
        re.compile(r"(?<![\w.])(?P<short>n\.\s?d\.\s)(?=(?:Essen|Frühstück)(?!\w))"),
        "nach dem ",
    ),
    (re.compile(r"(?<=\d\.\s)(?P<short>Etg\.)(?!\w)"), "Etage"),
    (re.compile(r"(?<=\d\.\s)(?P<short>OG)(?!\w)"), "Obergeschoss"),
    (re.compile(r"(?<=\d\.\s)(?P<short>UG)(?!\w)"), "Untergeschoss"),
    (re.compile(r"(?<=Zi\.-|mer-)(?P<short>Whg\.)(?!\w)"), "Wohnung"),
    (_CALIBRATED_YEARS, "kalibrierte Jahre"),
    (_CALIBRATED_THOUSANDS, "kalibrierte tausend Jahre"),
    (re.compile(rf"(?P<short>{_CALIBRATED})"), "kalibriert"),
    (re.compile(_YEARS_BP + r"(?P<short>BP)(?!\w)"), "vor heute"),
    (
        re.compile(
            r"(?:\b(?:ka|kyr|Ma|Jahren?)|\bJ\.|\d{3} a)\s(?P<short>v\.\s?h\.)(?!\s?[A-ZÄÖÜ]?\w)"
        ),
        "vor heute",
    ),
    # "3x/Woche" and a signature (#2898); "i. A." elsewhere may be "im Allgemeinen"
    (
        re.compile(rf"(?<![\w.,/^])\d{{1,2}}(?P<short>-)(?=\d{{1,2}}[ \u00a0]?[x\u00d7]/{_JE})"),
        " bis ",
    ),
    (re.compile(rf"(?<![\w.,/^])\d{{1,2}}(?P<short>[ \u00a0]?x/)(?={_JE})"), " mal pro "),
    *(
        (
            re.compile(
                rf"(?:\A(?={form}\s{_A_NAME})|(?<![\w.])(?={form}\s{_A_TITLE}))(?P<short>{form}\s)"
            ),
            said,
        )
        for form, said in (
            (r"gez\.", "gezeichnet "),
            (r"i\.\s?A\.", "im Auftrag "),
            (r"i\.\s?V\.", "in Vertretung "),
        )
    ),
    (re.compile(rf"(?:(?<=\d\u00d7)|(?<=\d[ \u00a0]\u00d7))(?P<short>/)(?={_JE})"), "pro "),
    # a book, a map, a person, a lecture (#2895)
    (
        re.compile(r"(?<![\w.])(?P<short>gez\.\sv\.\s)(?=[A-Z\u00c4\u00d6\u00dc])"),
        "gezeichnet von ",
    ),
    (re.compile(r"(?<![\w.])(?P<short>gez\.)(?=\svon\s)"), "gezeichnet"),
    (
        re.compile(r"(?<![\w.])(?P<short>ersch\.)(?=\s(?:in\s|im\s)?(?:1[5-9]|20)\d\d(?!\d))"),
        "erschienen",
    ),
    (
        re.compile(r"\b(?:ist|war|sind|waren|nicht|bereits)\s(?P<short>verh\.)(?=\s[a-z]|[,;)])"),
        "verheiratet",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Joh\.\sSeb\.\s)(?=[A-Z])"), "Johann Sebastian "),
    (re.compile(r"\b(?:[Ii]n|[Ii]m)\s(?P<short>HS)(?=\s\d{1,3}(?!\w|[.,]\d))"), "H\u00f6rsaal"),
    (re.compile(r"(?<=\d:\d\d\smin)(?P<short>/km)(?!\w)"), " pro Kilometer"),
    # law, verse, music and lectures (#2888)
    (re.compile(r"\d\.\s(?P<short>HZ)(?!\w)"), "Halbzeit"),
    (
        re.compile(
            r"(?<![\w.])(?P<short>i\.\s?d\.)(?=\s(?:Regel|Nacht|Folge|Praxis|Tat|Mitte|\d\.\s(?:HZ|H\u00e4lfte|Halbzeit)"
            r"|[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df]+(?:ung|heit|keit|schaft|tion|t\u00e4t))(?!\w))"
        ),
        "in der",
    ),
    (re.compile(r"\bDer\s(?P<short>Kl\.)(?=\s[a-z\u00e4\u00f6\u00fc])"), "Kl\u00e4ger"),
    (
        re.compile(r"\b(?:[Dd]em|[Dd]en|[Vv]om|[Bb]eim|[Zz]um)\s(?P<short>Kl\.)(?!\s?[\dIVX])"),
        "Kl\u00e4ger",
    ),
    (re.compile(r"\b[Dd]es\s(?P<short>Kl\.)(?!\s?[\dIVX])"), "Kl\u00e4gers"),
    (re.compile(r"\b(?:Der|[Dd]ie)\s(?P<short>Bekl\.)"), "Beklagte"),
    (
        re.compile(r"\b(?:[Dd]em|[Dd]en|[Dd]es|[Vv]om|[Bb]eim|[Zz]um)\s(?P<short>Bekl\.)"),
        "Beklagten",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Beschl\.)(?=\s(?:v\.|vom)\s?\d)"), "Beschluss"),
    (re.compile(r"(?<=,\s)(?P<short>V\.)(?=\s\d{1,5}(?:\s?[\u2013-]\s?\d|\sff?\.))"), "Vers"),
    (re.compile(r"(?<=,\s)V\.\s\d{1,5}\s(?P<short>f\.)(?!\s?\w\.)"), "folgende"),
    (re.compile(r"\bSatz,\s(?P<short>T\.)(?=\s\d)"), "Takt"),
    # lab reports and news (#2884)
    (re.compile(r"%\s(?P<short>d\.\s?Th\.)"), "der Theorie"),
    (
        re.compile(r"(?<![\w.])(?P<short>Ausb\.)(?=:|\s\d|\s(?:betrug|lag|von|war)(?!\w))"),
        "Ausbeute",
    ),
    (re.compile(r"(?<![\d,])1\s(?P<short>\u00c4q\.)"), "\u00c4quivalent"),
    (re.compile(r"(?<=\d\s)(?<!(?<![\d,])1\s)(?P<short>\u00c4q\.)"), "\u00c4quivalente"),
    (re.compile(r"(?<![\w.])(?P<short>Schmelzpkt\.)"), "Schmelzpunkt"),
    (re.compile(r"(?<![\w.])(?P<short>Siedepkt\.)"), "Siedepunkt"),
    (re.compile(r"(?<![\w.])(?P<short>Dtl\.)"), "Deutschland"),
    (re.compile(r"\bauf\s(?P<short>Pl\.)(?=\s\d)"), "Platz"),
    (re.compile(r"(?<=\bEU-)(?P<short>Komm\.)"), "Kommission"),
    (
        re.compile(
            r"\b(?:[Ll]aut|[Ll]t\.|[Nn]ach|[Vv]on|[Bb]ei)\s(?P<short>Statist\.\s)(?=Bundesamt)"
        ),
        "Statistischem ",
    ),
    (re.compile(r"\b[Dd]as\s(?P<short>Statist\.\s)(?=Bundesamt)"), "Statistische "),
    (
        re.compile(
            r"\b(?:[Dd]e[sm]|[VvBb](?:om|eim)|[IiAaZz]u?m)\s(?P<short>Statist\.\s)(?=Bundesamt)"
        ),
        "Statistischen ",
    ),
    # "um 0,3 PP", "erm. 5 \u20ac", "in den 80er J.", "im 2. WK" (#2882)
    (
        re.compile(r"(?:\d,\d+|\bum\s\d+|[+\u2212-]\d+)\s(?P<short>PP)(?![\w-])"),
        "Prozentpunkte",
    ),
    (re.compile(r"(?<![\w.])(?P<short>erm\.)(?=:?\s\d)"), "erm\u00e4\u00dfigt"),
    (
        re.compile(r"(?<=\d\s)(?P<short>P(?:ck|ckg|kg)\.)"),
        "P\u00e4ckchen",
    ),
    (re.compile(r"(?<=\d\.\s)(?P<short>Abschn\.)(?!\s\d)"), "Abschnitt"),
    (
        re.compile(
            r"\b[Dd]en\s(?:(?:frühen|späten|mittleren|goldenen|wilden)\s)?"
            r"(?:(?:1\d)?\d0er\s(?:u\.|und)\s)?(?:1\d)?\d0er\s(?P<short>J\.)"
        ),
        "Jahren",
    ),
    (
        re.compile(
            r"(?<!\b[Dd]en\s)(?<!en\sfr\u00fchen\s)(?<!en\ssp\u00e4ten\s)(?<!en\smittleren\s)"
            r"(?<!en\sgoldenen\s)(?<!en\swilden\s)(?<!0er\su\.\s)(?<!0er\sund\s)(?<!\w)\d0er\s"
            r"(?P<short>J\.)"
        ),
        "Jahre",
    ),
    (re.compile(r"\b[Dd]es\s[12]\.\s(?P<short>WK)(?!\w)"), "Weltkriegs"),
    (re.compile(r"(?<!\b[Dd]es\s)[12]\.\s(?P<short>WK)(?!\w)"), "Weltkrieg"),
    (re.compile(r"(?<![\w.])(?P<short>Kg\.\sv\.)(?=\s[A-Z\u00c4\u00d6\u00dc])"), "K\u00f6nig von"),
    (re.compile(r"(?<![\w.])(?P<short>Hzg\.\sv\.)(?=\s[A-Z\u00c4\u00d6\u00dc])"), "Herzog von"),
    # "S. 3, Z. 5", "3,50 DM", "gegr. 1900", "wg. Krankheit" (#2878)
    (
        re.compile(
            r"\b(?:S\.|Seite|Sp\.|Spalte)\s\d+,\s(?P<short>Z\.)(?=\s?\d+\s?(?:[\u2013-]|bis|und|u\.)\s?\d)"
        ),
        "Zeilen",
    ),
    (
        re.compile(
            r"\b(?:S\.|Seite|Sp\.|Spalte)\s\d+,\s(?P<short>Z\.)(?=\s?\d+(?!\s?(?:[\u2013-]|bis|und|u\.)\s?\d|\d))"
        ),
        "Zeile",
    ),
    (
        re.compile(
            r"(?:(?<=\d\s)|(?<=Mio\.\s)|(?<=Mrd\.\s))(?<!yp.\d\s)(?<!T\d\s)(?P<short>DM)(?![\w-])"
        ),
        "D-Mark",
    ),
    (re.compile(r"(?:(?<=\d\s)|(?<=Mio\.\s))(?P<short>Ew\.)"), "Einwohner"),
    (re.compile(r"(?<![\w.])(?P<short>gegr\.)(?=\s(?:\d|im\s|am\s|von\s|durch\s))"), "gegründet"),
    (
        re.compile(r"(?<![\w.])(?P<short>erb\.)(?=\s(?:\d|um\s\d|im\s|am\s|von\s|durch\s))"),
        "erbaut",
    ),
    (re.compile(r"(?<![\w.])(?P<short>wg\.)(?=\s(?:[A-ZÄÖÜ]|de[rs]\s|einer))"), "wegen"),
    (re.compile(r"(?<![\w.])(?P<short>zzt\.)"), "zurzeit"),
    (re.compile(r"(?<![\w.])(?P<short>Zzt\.)"), "Zurzeit"),
    (re.compile(r"(?<=\bmit\s\d\s)(?P<short>Zi\.)"), "Zimmern"),
    (re.compile(r"(?<=\d\s)(?<!\bmit\s\d\s)(?P<short>Zi\.)"), "Zimmer"),
    (re.compile(r"(?<![\w.-])(?P<short>Whg\.)"), "Wohnung"),
    (re.compile(r"(?<=\d\s)(?P<short>Pkte\.)"), "Punkte"),
    (re.compile(r"(?<![\w.])(?P<short>Tel\.)(?=:?\s?[\d+(])"), "Telefon"),
    # "15 \u20ac/Pers.", "Zit. n. Meier", "Bundesamt f. Statistik" (#2876)
    (re.compile(r"(?<![\w.])(?P<short>Zit\.\sn\.)(?=\s)"), "Zitiert nach"),
    (re.compile(r"(?<![\w.])(?P<short>zit\.\sn\.)(?=\s)"), "zitiert nach"),
    (
        re.compile(
            r"\b(?:\w*[Aa]mt|\w*[Ii]nstitut|\w*[Aa]nstalt|\w*[Zz]entrum|\w*[Mm]inisterium|\w*[Zz]entrale"
            r"|Verein|Gesellschaft|Zeitschrift|Lehrstuhl|Klinik|Abteilung|Stiftung)\s"
            r"(?P<short>f\.)(?=\s)"
        ),
        "f\u00fcr",
    ),
    # a month, a year, a thousand years (#2870)
    (re.compile(r"(?<=\d\.\s)(?P<short>d\.\s?M\.)(?!\w)"), "dieses Monats"),
    (
        re.compile(
            rf"\b(?:{_MONTHS}|Anfang|Anf\.|Mitte|Ende|Frühjahr|Frühling|Sommer|Herbst|Winter|Quartal"
            r"|Halbjahr)\s(?P<short>d\.\s?J\.)(?!\w)"
        ),
        "dieses Jahres",
    ),
    (re.compile(r"(?<=\d\.\s)(?P<short>Jts\.)(?!\w)"), "Jahrtausends"),
    (re.compile(r"(?<=\d\.\s)(?P<short>Jt\.)(?!\w)"), "Jahrtausend"),
    # a patient whose article tells the number; "die Pat." may be one or several
    (
        re.compile(rf"(?:(?<=\bDer\s)|(?<=\b[Ee]in\s))(?P<short>Pat\.)(?!\w|\s{_A_NAME})"),
        "Patient",
    ),
    (
        re.compile(rf"(?:(?<=\bDer\s)|(?<=\b[Ee]in\s))(?P<short>Pat\.\s)(?={_A_NAME})"),
        "Patient ",
    ),
    (
        re.compile(
            r"\b(?:[Dd]e[mns]|[Ee]ine[mns]|[Aa]lle[nr]?|[Vv]iele[nr]?|[Ee]inige[nr]?|[Mm]ehrere[nr]?)"
            r"\s(?P<short>Pat\.)(?!\w)"
        ),
        "Patienten",
    ),
    (
        re.compile(
            r"\b(?:[Ii]m|[Dd]e[mnr]|[Ss]iehe|[Ss]\.|[Vv]gl\.)\s(?P<short>Anh\.)(?!\w|\s?\d)"
        ),
        "Anhang",
    ),
    # "30 % der Pat.", "die Pat. wurden", "12 Bde.", "in 2 Bdn.", "Anl. 3", "die Anl. zu" (#2912)
    (re.compile(r"[\d%]\sder\s(?P<short>Pat\.)(?!\w)"), "Patienten"),
    (
        re.compile(
            r"\b[Dd]ie\s(?P<short>Pat\.)(?=\s(?:wurden|waren|hatten|haben|sind|werden|erhielten"
            r"|bekamen|zeigten|litten|konnten|mussten|sollten|nahmen|gaben)(?!\w))"
        ),
        "Patienten",
    ),
    (re.compile(r"(?<=\d\s)(?P<short>Bde\.)(?!\w|\s?\d)"), "B\u00e4nde"),
    (re.compile(r"(?<![\w.])(?P<short>Bdn\.)(?!\w)"), "B\u00e4nden"),
    (re.compile(r"(?<![\w.])(?P<short>Anl\.)(?=\s\d)"), "Anlage"),
    (re.compile(r"\b(?:[Dd]ie|[Dd]er|[Zz]ur)\s(?P<short>Anl\.)(?=\szu[mr]?\s)"), "Anlage"),
    (re.compile(rf"(?<![\w.])(?P<short>p\.\s?o\.){_NO_LONGER}"), "per os"),
    # a manuscript's leaves, a letter's reader, a station, a direction, an office left
    (re.compile(rf"(?<![\w.])(?P<short>Bl\.)(?=\s?{_LEAF})"), "Blatt"),
    (re.compile(rf"(?<![\w.])(?P<short>[Ff]ols?\.)(?=\s?{_LEAF})"), "Folio"),
    (re.compile(rf"(?<!\w){_LEAF}(?P<short>\s?[\u2013-]\s?)(?={_LEAF})"), " bis "),
    (re.compile(rf"(?<![\w.])(?P<short>z\.\s?Hd\.)(?!\w|\s{_A_NAME})"), "zu Händen"),
    (re.compile(rf"(?<![\w.])(?P<short>z\.\s?Hd\.\s)(?={_A_NAME})"), "zu Händen "),
    (re.compile(rf"(?<![\w.])(?<!\b[Dd]es\s)(?P<short>Bhf\.)(?!\w|\s{_A_NAME})"), "Bahnhof"),
    (re.compile(rf"(?<![\w.])(?<!\b[Dd]es\s)(?P<short>Bhf\.\s)(?={_A_NAME})"), "Bahnhof "),
    (
        re.compile(
            r"\b(?:nörd|süd|öst|west|(?:nord|süd)(?:öst|west))l(?:\.|ich)\s(?P<short>v\.\s)(?=[A-ZÄÖÜ])"
        ),
        "von ",
    ),
    (re.compile(rf"{_FORMER}(?P<short>a\.\s?D\.)(?!\w|\s{_A_NAME})"), "außer Dienst"),
    (re.compile(rf"{_FORMER}(?P<short>a\.\s?D\.\s)(?={_A_NAME})"), "außer Dienst "),
    (
        re.compile(
            rf"\b(?:Pfarrer|Lehrer|Pastor|Professor)(?:in)?\s(?P<short>i\.\s?R\.)(?!\w|\s{_A_NAME})"
        ),
        "im Ruhestand",
    ),
    (
        re.compile(
            rf"\b(?:Pfarrer|Lehrer|Pastor|Professor)(?:in)?\s(?P<short>i\.\s?R\.\s)(?={_A_NAME})"
        ),
        "im Ruhestand ",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Vit\.\s)(?=[A-EK]\d{0,2}(?!\w))"), "Vitamin "),  # (#2828)
    (re.compile(r"(?<![\w.])(?P<short>Z\.\s?n\.\s)(?=[A-Z\u00c4\u00d6\u00dc])"), "Zustand nach "),
    # "\u00fcbers. v. Kurz" (#2826)
    (
        re.compile(r"(?<![\w.])(?P<short>\u00fcbers\.\sv\.\s)(?=[A-Z\u00c4\u00d6\u00dc])"),
        "\u00fcbersetzt von ",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Nrn\.)(?=[ \u00a0]?\d)"), "Nummern"),  # (#2819)
    (
        re.compile(r"\bAkt[ \u00a0][\dIV]+,[ \u00a0](?P<short>Sz\.)(?=[ \u00a0]?[\dIV])"),
        "Szene",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Fr\.\s)(?=[A-ZÄÖÜ][a-zäöüß]{2}|Dr\.|Prof\.)"), "Frau "),
    (re.compile(r"(?<![\w.])(?P<short>Hr\.\s)(?=[A-ZÄÖÜ][a-zäöüß]{2}|Dr\.|Prof\.)"), "Herr "),
    (re.compile(r"(?<![\w.])(?P<short>Hrn\.\s)(?=[A-ZÄÖÜ][a-zäöüß]{2}|Dr\.|Prof\.)"), "Herrn "),
    # an issue after its volume, a school's level, a tax (#2771)
    (
        re.compile(
            r"\b(?:Bd\.|Jg\.|Band|Jahrgang)\s(?:\d+|[IVXL]+)(?:\s\(\d{4}\))?,"
            r"\s(?P<short>H\.)(?=\s?\d)"
        ),
        "Heft",
    ),
    (re.compile(r"(?<![\w.])(?<!\d\s)(?P<short>Sek\.\sII)(?!\w|\.\w)"), "Sekundarstufe 2"),
    (re.compile(r"(?<![\w.])(?<!\d\s)(?P<short>Sek\.\sI)(?!\w|\.\w)"), "Sekundarstufe 1"),
    (re.compile(r"(?<!\w)(?P<short>MwSt\.?)(?!\w)"), "Mehrwertsteuer"),
    # people of a club, a station, rooms, a government, the lawyers' views (#2862)
    _AND_MORE,
    (re.compile(r"(?<=\d\d\s)(?P<short>Mitgl\.)"), "Mitglieder"),
    (
        re.compile(r"(?<![\w.])(?<!\d\s)(?P<short>Mitgl\.)(?=\s(?:des|der|im|in|beim)\s)"),
        "Mitglied",
    ),
    (
        re.compile(rf"(?<![\w.])(?<!\b[Dd]es\s)(?P<short>Hbf(?!\.)|Hbf\.(?!\s{_A_NAME}))(?!\w)"),
        "Hauptbahnhof",
    ),
    (re.compile(rf"(?<![\w.])(?<!\b[Dd]es\s)(?P<short>Hbf\.\s)(?={_A_NAME})"), "Hauptbahnhof "),
    (re.compile(r"(?<=\d-)(?P<short>Zi\.)(?=-)"), "Zimmer"),
    (re.compile(r"(?<=\b(?:Bundes|Landes|Staats))(?P<short>reg\.)(?!\w)"), "regierung"),
    (
        re.compile(r"\b(?:[Nn]ach|[Mm]it|[Ee]ntgegen|[Vv]on|[Gg]emäß)\s(?P<short>h\.\s?M\.)(?!\w)"),
        "herrschender Meinung",
    ),
    (re.compile(r"\b[Dd]er\s(?P<short>h\.\s?M\.)(?!\w)"), "herrschenden Meinung"),
    (re.compile(r"(?:(?<=\b[Dd]ie\s)|(?<=\())(?P<short>h\.\s?M\.)(?!\w)"), "herrschende Meinung"),
    (
        re.compile(
            r"(?<![\w.])(?P<short>a\.\s?A\.\s)"
            r"(?=(?:[A-ZÄÖÜ]{2,}|etwa|wohl|noch|aber|hingegen|jedoch|nur)(?!\w))"
        ),
        "anderer Ansicht ",
    ),
    # a height, a ruler's years, a poem's verse (#2776)
    (
        re.compile(
            r"(?:(?<=Meter\s)|(?<=Metern\s)|(?<=\d\sm\s))(?P<short>ü\.\s?(?:d\.\s?)?M\.)(?!\w)"
        ),
        "über dem Meer",
    ),
    (
        re.compile(r"(?:(?<=Meter\s)|(?<=Metern\s)|(?<=\d\sm\s))(?P<short>ü\.\s?)(?=NN|NHN)"),
        "über ",
    ),
    (re.compile(r"(?<=\()(?P<short>reg\.\s)(?=(?:(?:von|ab|seit)\s)?\d{3})"), "regierte "),
    # a work, a class, a school year, a match, a telephone, a compound's constants (#2783)
    (re.compile(r"(?<![\w.])(?P<short>[Oo]p\.)(?=\s?\d)"), "Opus"),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Kl\.)(?=\s(?:[1-9]|1[0-3])(?![\d.,]\d|\s?[\u2013-]\s?\d|\s(?:und|bis|u\.)\s\d))"
        ),
        "Klasse",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Kl\.)(?=\s(?:[1-9]|1[0-3])(?:\s?[\u2013-]\s?|\s(?:und|bis|u\.)\s)(?:[1-9]|1[0-3])(?!\d|\sJahre?\b))"
        ),
        "Klassen",
    ),
    (re.compile(r"(?<![\w.])(?P<short>SJ|Schulj\.)(?=\s(?:19|20)\d\d/)"), "Schuljahr"),
    (re.compile(r"(?<=\d:\d\s)(?P<short>n\.\s?V\.)(?!\w)"), "nach Verlängerung"),
    (re.compile(r"(?<=\d:\d\s)(?P<short>n\.\s?E\.)(?!\w)"), "nach Elfmeterschießen"),
    (re.compile(r"(?<![\w.])(?P<short>Schmp\.|Smp\.)(?!\w)"), "Schmelzpunkt"),
    (re.compile(r"(?<![\w.])(?P<short>Sdp\.)(?!\w)"), "Siedepunkt"),
    (re.compile(r"(?<![\w.])(?P<short>Temp\.)(?=\s(?:[a-zäöü]|\d))"), "Temperatur"),
    # a dose, percentage points, the author; "der Verf." may be "der Verfassung" (#2918)
    (re.compile(r"(?<![\w.,])1\s(?P<short>Tbl\.)(?!\s?\d|\w)"), "Tablette"),
    (
        re.compile(r"(?<![\w.,])(?:[02-9]|\d{2,}|\d+[.,]\d+)\s(?P<short>Tbl\.)(?!\s?\d|\w)"),
        "Tabletten",
    ),
    (re.compile(r"(?<![\w.,])1(?P<short>\s?%-Pkt\.)(?!\w)"), " Prozentpunkt"),
    (
        re.compile(
            r"(?<![\w.,])(?:[02-9]|\d{2,}|\d+[.,]\d+|\d+[\u2013-]\d+)(?P<short>\s?%-Pkte?\.)(?!\w)"
        ),
        " Prozentpunkte",
    ),
    (re.compile(r"(?<!\w)(?:Der|[Dd]em|[Vv]om)\s(?P<short>Verf\.)(?!\w)"), "Verfasser"),
    (re.compile(r"\b[Dd]es\s(?P<short>Verf\.)(?!\w)"), "Verfassers"),
    (re.compile(r"(?<=\d\s)(?P<short>Mitarb\.)(?!\w)"), "Mitarbeiter"),
    (re.compile(r"(?<=\()(?P<short>V\.)(?=\s\d{1,5}(?:\s?[\u2013-]\s?\d|\sff?\.))"), "Vers"),
    # light years, the year before, points, people of a study and their mean (#2785)
    (
        re.compile(
            r"(?:(?<=\d\s)|(?<=Mio\.\s)|(?<=Mrd\.\s)|(?<=Millionen\s)|(?<=Milliarden\s))"
            r"(?P<short>Lj\.)(?!\w)"
        ),
        "Lichtjahre",
    ),
    (re.compile(r"(?:(?<=ggü\.\s)|(?<=gegenüber\s)|(?<=\())(?P<short>Vj\.)(?!\w)"), "Vorjahr"),
    (re.compile(r"(?<![\w.])(?P<short>Gj\.|GJ)(?=\s(?:19|20)\d\d(?!\d))"), "Geschäftsjahr"),
    (re.compile(r"(?<=\d\s)(?P<short>Pkt\.)(?!\s?\d|\w)"), "Punkte"),
    (re.compile(r"(?<![\w.])(?P<short>Vpn(?:\.(?=\s[a-z(]|,))?)(?!\w)"), "Versuchspersonen"),
    (
        re.compile(
            r"\b[DdIi](?:er|em|en|m)\s(?P<short>MW)(?=\s(?:lag|liegt|war|ist|betrug|von|der)\b)"
        ),
        "Mittelwert",
    ),
    # a cook's measures, patients counted, a professor, a dose's way, a statistic (#2786)
    (re.compile(r"(?<=\d\s)(?P<short>EL)(?=\s[A-ZÄÖÜa-zäöü])"), "Esslöffel"),
    (re.compile(r"(?<=\d\s)(?P<short>TL)(?=\s[A-ZÄÖÜa-zäöü])"), "Teelöffel"),
    (re.compile(r"(?<=\d\s)(?P<short>Pat\.)(?!\w)"), "Patienten"),
    (re.compile(r"(?<![\w.])(?P<short>Prof\.)(?=\s(?:für|an|am)(?!\w))"), "Professor"),
    (re.compile(r"(?<![\w.])(?P<short>i\.\s?p\.)(?!\s?\w\.)"), "intraperitoneal"),
    (re.compile(r"(?<=\b[Dd]as\s)(?P<short>korr\.\s?)(?=R)"), "korrigierte "),
    (re.compile(r"(?<![\w.])(?<!\b[Dd]as\s)(?P<short>korr\.\s?)(?=R)"), "korrigiertes "),
    # the air's moisture, the greenhouse gases (#2779)
    (
        re.compile(r"(?:(?<=\d\s%\s)|(?<=\d%\s)|(?<=Prozent\s))(?P<short>r\.\s?F\.|rF|rH)(?!\w)"),
        "relativer Feuchte",
    ),
    (re.compile(r"(?<=\bCO[2₂])(?P<short>[-\s]?(?:Äq\.?|[Ee]q\.?))(?!\w)"), "-Äquivalente"),
    # a town by its river or land, no pair of names (#2779)
    *(
        (re.compile(rf"\b(?:{towns})(?P<short>/{by})(?![\w/])"), f" {said} {by}")
        for towns, by, said in (
            ("Halle|Jena|Naumburg|Merseburg|Bernburg", "Saale", "an der"),
            ("Limburg|Marburg|Wetzlar|Gießen", "Lahn", "an der"),
            ("Mülheim|Witten|Hattingen", "Ruhr", "an der"),
            ("Rothenburg", "Tauber", "ob der"),
            ("Offenbach|Hanau", "Main", "am"),
            ("Ludwigshafen|Neuss", "Rhein", "am"),
            ("Landsberg", "Lech", "am"),
            ("Neustadt", "Weinstraße", "an der"),
            ("Freiburg", "Breisgau", "im"),
            ("Kempten", "Allgäu", "im"),
            ("Weiden", "Oberpfalz", "in der"),
        )
    ),
    # people counted, a time, and how a drug is given (#2772)
    (re.compile(r"(?:(?<=\d\s)|(?<=Mio\.\s)|(?<=Millionen\s))(?P<short>Einw\.)"), "Einwohner"),
    (
        re.compile(
            r"\b(?:mit|von|bei)\s(?:(?:rund|etwa|ca\.|knapp|über|fast)\s)?\d[\d.]*"
            r"(?P<short>\sEw\.|\sEinw\.|\sEW(?![\w/]))"
        ),
        " Einwohnern",
    ),
    (re.compile(r"(?<![\w.])(?P<short>gg\.)(?=\s\d{1,2}(?:[:.]\d\d)?\sUhr)"), "gegen"),
    (re.compile(rf"(?<![\w.])(?P<short>i\.\s?v\.){_NO_LONGER}(?!\s{_A_NAME})"), "intravenös"),
    (
        re.compile(rf"(?<![\w.])(?P<short>i\.\s?m\.){_NO_LONGER}(?!\s{_A_NAME})"),
        "intramuskul\u00e4r",
    ),
    # a town by its river, a ruling, a semester, a type's Roman number (#2764)
    (re.compile(r"(?<=\bFrankfurt)(?P<short>/(?:Main(?!\w)|M\.)|\sa\.\s?M\.)"), " am Main"),
    (
        re.compile(r"(?<=\bFrankfurt)(?P<short>/(?:Oder(?!\w)|O\.)|\sa\.\s?d\.\s?O\.)"),
        " an der Oder",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Urt\.)(?=\s(?:v\.|vom)\s)"), "Urteil"),
    (re.compile(r"(?<![\w.])(?P<short>Rdnr\.|Rdn\.)(?=\s\d)"), "Randnummer"),
    (re.compile(r"(?<![\w.])(?<!%-)(?P<short>Pkt\.)(?=\s\d)"), "Punkt"),
    (re.compile(r"(?<![\w.])(?P<short>Pos\.)(?=\s\d)"), "Position"),
    (re.compile(r"(?<![\w.])(?P<short>Std\./)(?=(?:Woche|Tag|Monat)(?!\w))"), "Stunden pro "),
    (
        re.compile(
            r"(?P<short>(?<=\b[Ii]m\s)WS|(?<![\w.])(?:WiSe|WS(?=\s20\d\d/\d\d(?!\d))))(?=\s(?:19|20)\d\d)"
        ),
        "Wintersemester",
    ),
    (re.compile(r"(?<![\w.])(?P<short>WS|WiSe)(?=\s\d\d/\d\d(?![\d/]))"), "Wintersemester"),
    (re.compile(r"(?<=\b[Ii]m\s)(?P<short>SS|SoSe)(?=\s\d\d(?![\d/]))"), "Sommersemester"),
    (
        # "WS 2019/20, SS 2020": from 2000 on it is no other SS (#3088)
        re.compile(
            r"(?P<short>(?<=\b[Ii]m\s)SS|(?<![\w.])(?:SoSe|(?<!\b[Dd]ie\s)(?<!\b[Dd]er\s)SS(?=\s20)))"
            r"(?=\s(?:19|20)\d\d(?!\d))"
        ),
        "Sommersemester",
    ),
    (re.compile(r"(?<=\bTyp-)(?P<short>I)(?=-[A-ZÄÖÜ])"), "1"),
    (re.compile(r"(?<=\bTyp-)(?P<short>II)(?=-[A-ZÄÖÜ])"), "2"),
    (re.compile(r"(?<=\bTyp-)(?P<short>III)(?=-[A-ZÄÖÜ])"), "3"),
    (re.compile(r"(?<=\bTyp-)(?P<short>IV)(?=-[A-ZÄÖÜ])"), "4"),
    # a place, a street and its number, titles and taxes (#2757); "5 St." are pieces
    (re.compile(r"(?<![\w.])(?<!\d\s)(?P<short>St\.\s)(?=[A-ZÄÖÜ][a-zäöüß]{2})"), "Sankt "),
    (
        re.compile(
            r"(?<![\w.])(?<!siehe\s)(?<!Siehe\s)(?<!s\.\s)(?<!gl\.\s)(?<!\b[Ii]n\s)"
            r"(?P<short>Str\.)(?=\s\d)(?!\s\d{1,2},\sV\.|\s\d+[a-z]?,\s\d{5}(?!\d))"
        ),
        "Straße",
    ),
    (re.compile(r"(?P<short>Str\.)(?=\s\d+[a-z]?,\s\d{5}(?!\d))"), "Straße"),
    # a poem's stanza, after "siehe" or before its verse (#2918)
    (
        re.compile(
            r"(?:(?<=siehe\s)|(?<=Siehe\s)|(?<=s\.\s)|(?<=gl\.\s)|(?<=\b[Ii]n\s))"
            r"(?P<short>Str\.)(?=\s\d)(?!\s\d{1,2},\sV\.|\s\d+[a-z]?,\s\d{5})"
        ),
        "Strophe",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Str\.)(?=\s\d{1,2},\sV\.)"), "Strophe"),
    (
        re.compile(
            r"(?<![\w.])Str\.\s\d{1,2},\s(?P<short>V\.)(?=\s\d{1,3}(?!\s?[\u2013-]|\sf|\d))"
        ),
        "Vers",
    ),
    (re.compile(r"(?<=[a-zäöüß])(?P<short>str\.)(?=\s\d)"), "straße"),
    (re.compile(r"(?<![\w.])(?P<short>Dipl\.-Ing\.\s)(?=[A-ZÄÖÜ][a-zäöüß])"), "Diplom-Ingenieur "),
    (re.compile(r"(?<![\w.])(?P<short>Univ\.-)(?=Prof\.)"), "Universitäts-"),
    (re.compile(r"(?<![\w.])(?P<short>USt\.)(?!-|\w)"), "Umsatzsteuer"),
    (re.compile(r"(?<![\w.])(?P<short>BGBl\.\s)(?=I|\d)"), "Bundesgesetzblatt "),
    (re.compile(r"(?<![\w.])(?P<short>gest\.)(?=\s(?:am\s)?\d)"), "gestorben"),
    (re.compile(r"(?<![\w.])(?P<short>lfd\.\s?)(?=Nr\.|Nummer)"), "laufende "),
    (re.compile(r"(?<![\w.])(?P<short>Lfd\.\s?)(?=Nr\.|Nummer)"), "Laufende "),
    (re.compile(r"(?:(?<=\b[lL]fd\.\s)|(?<=\b[lL]aufende\s))(?P<short>Nr\.)(?!\s?\d)"), "Nummer"),
    # "am Do., d. 5. Mai", "Bonn, d. 5. Mai 2019", "die Anz. der Fälle", "Bj. 1995" (#2930)
    (re.compile(rf"\b[Aa]m\s[A-Z][a-z]+\.?,\s(?P<short>d\.){_ON_A_DATE}"), "dem"),
    (re.compile(rf"(?<=\b[Aa]m\s[A-Z][a-z]\.,\s)(?P<short>d\.){_ON_A_DATE}"), "dem"),
    (re.compile(rf"[a-zäöüß],\s(?P<short>d\.){_ON_A_DATE}"), "den"),
    (re.compile(r"(?<![\w.])(?P<short>Anz\.)(?=\s(?:der|d\.|an|von)\s)"), "Anzahl"),
    (re.compile(r"(?<![\w.])(?P<short>Bj\.)(?=\s(?:19|20)\d\d(?!\d))"), "Baujahr"),
    (re.compile(r"(?<=\d\s)(?P<short>Bft)(?!\w)"), "Beaufort"),
    (re.compile(r"\bKap(?:\.|itel)\s\d+(?:\.\d+)*\s(?P<short>f\.)(?!\s?\w\.)"), "folgende"),
    (
        re.compile(r"(?<![\w.])(?P<short>KW)(?=\s?(?:[1-9]|[1-4]\d|5[0-3])(?![\w.,]\w))"),
        "Kalenderwoche",
    ),
    (
        re.compile(
            r"(?<![\w.])(?<![\d½¼¾]\s)(?P<short>Mio\.\s)(?=(?!Zum\sBeispiel)[A-ZÄÖÜ][a-zäöüß]|US-|€|EUR)"
        ),
        "Millionen ",
    ),
    (
        re.compile(
            r"(?<![\w.])(?<![\d½¼¾]\s)(?P<short>Mrd\.\s)(?=(?!Zum\sBeispiel)[A-ZÄÖÜ][a-zäöüß]|US-|€|EUR)"
        ),
        "Milliarden ",
    ),
    (
        re.compile(
            r"(?<![\w.])(?<![\d½¼¾]\s)(?P<short>Tsd\.\s)(?=(?!Zum\sBeispiel)[A-ZÄÖÜ][a-zäöüß]|US-|€|EUR)"
        ),
        "Tausend ",
    ),
)

# "§§ 5-7": English says "section section", German nothing (#2729)
_SECTIONS = re.compile(r"(?P<short>§\s?§\s?)(?=\d)")
# the list reads "im Sinne des" before one paragraph
_IN_THE_SENSE = re.compile(r"(?<![\w.])i\.\s?S\.\s?d\.(?=\s?\u00a7\s?\u00a7)")
_SENTENCE_START = re.compile(r"(?:\A|[.!?]\s)\Z")
_ARTICLE = re.compile(
    r"(?<![\w.])(?<!\b[Mm]odern )(?<!\b[Ff]ine )(?P<short>(?:Art|art|Arts|arts)\.\s?)"
    r"(?=\d+(?:\(|[a-z]?(?!\w)))"
)


# read before the word list, whose reading is the usual one: "in Min. 3" is a minute, "Min. 3
# Personen" a minimum, and "52\u00b0 n\u00f6rdl. Breite" has the ending of "n\u00f6rdlicher" (#2771)
# what "V. a." suspects; before any other noun it is "Vor allem"
_DIAGNOSIS = (
    r"(?:[a-z\u00e4\u00f6\u00fc\u00df]+e[nrs]?\s){0,2}"
    r"[A-Z\u00c4\u00d6\u00dc]?[a-z\u00e4\u00f6\u00fc-]*(?i:itis|\u00e4mie|pathie|infarkt|pneumonie|embolie|karzinom"
    r"|tumor|fraktur|sepsis|sarkom|lymphom|syndrom|insuffizienz|ruptur|thrombose|sklerose|zirrhose"
    r"|tuberkulose|psychose|apoplex)(?!\w)"
)
_OF_THE = (
    r"\b(?:[Dd]es|(?:H\u00e4lfte|Anfang|Ende|Mitte|Beginn|Wende)\sd\.)\s\d{1,2}\."
    r"(?:(?:\s(?:und|bis|oder|u\.)\s|\s?[\u2013-]\s?)\d{1,2}\.)?\s"
)
# "die pH-abh. Aktivit\u00e4t", "mo. u. mi." (#2950)
# "die ges. NaCl-L\u00f6sung": saturated, where "ges." is mostly "gesamt" (#2962)
_SATURATED = re.compile(
    r"(?<![\w.])ges\.\s(?=(?:[\w\u2080-\u2089]+-)?L\u00f6sung|Kochsalz"
    r"|(?:NaCl|NaHCO|NH4Cl|K2CO|KCl|w\u00e4ss))"
)
# "die med. Daten", but "Dr. med. Meier" (#2960)
_MEDICAL = re.compile(rf"(?<![\w.])(?<!Dr\.\s)(?<!Doktor\s)med\.\s(?={_A_NAME})")
_DEPENDING = re.compile(r"(?<![\w-])[\w-]+-(?P<short>abh\.\s)(?=[A-Z\u00c4\u00d6\u00dc])")
_SMALL_DAYS = re.compile(
    r"(?<![\w.])(?<!\bbis\s)(?:mo|di|mi|do|fr|sa)\.(?:,\s(?:di|mi|do|fr|sa)\.)*\s(?:u\.|und|oder|bis)\s(?:di|mi|do|fr|sa|so)\.(?!\w)"
)
# "di.\u2013fr.", "au\u00dfer mo." (#3070)
_FROM_DAY_TO_DAY = re.compile(
    r"(?<![\w.])(?P<first>(?:mo|di|mi|do|fr|sa)\.)(?:\s?[\u2013-]\s?)(?P<last>(?:di|mi|do|fr|sa|so)\.)(?!\w)"
)
_BUT_ON_A_DAY = re.compile(r"\b[Aa]u\u00dfer\s(?P<day>(?:mo|di|mi|do|fr|sa|so)\.)(?!\w)")
_ON_DAYS = {
    **{"mo.": "montags", "di.": "dienstags", "mi.": "mittwochs", "do.": "donnerstags"},
    **{"fr.": "freitags", "sa.": "samstags", "so.": "sonntags"},
}
# "eine i. v. Injektion", before what is given (#2947)
_WAY_OF_A_DOSE = re.compile(rf"(?<![\w.])(?:i\.\s?[vm]\.|s\.\s?c\.)\s(?={_A_NAME})")
_WAYS = {"iv": "intraven\u00f6se", "im": "intramuskul\u00e4re", "sc": "subkutane"}
_NO_EDITOR = r"(?<!\b[Dd](?:er|ie|en|em|es)\s)(?<!\b(?:als|und|ein)\s)"
_PLACE = (
    r"(?=\s(?:S\.|Seiten?|Kap\.|Kapitel|Abschn\.|Abschnitt|Abb\.|Tab\."
    r"|Anm\.|Fn\.|Rn\.|Nr\.|\u00a7)\s?\d)"
)
# a language as a noun after its article: "aus dem Frz.", "ins Dt."; "im Engl. Garten" (#2937)
_LANGUAGES_DE = {
    **{"Frz": "Franz\u00f6sisch", "Franz": "Franz\u00f6sisch", "Engl": "Englisch", "Dt": "Deutsch"},
    **{"Lat": "Lateinisch", "Griech": "Griechisch", "Ital": "Italienisch", "Span": "Spanisch"},
    **{"Russ": "Russisch", "Poln": "Polnisch", "Hebr": "Hebr\u00e4isch", "Arab": "Arabisch"},
    **{"Niederl": "Niederl\u00e4ndisch", "Port": "Portugiesisch", "T\u00fcrk": "T\u00fcrkisch"},
    **{"Ahd": "Althochdeutsch", "Mhd": "Mittelhochdeutsch", "Nhd": "Neuhochdeutsch"},
}
# officers, whose "Lt." is no "laut"
_RANKS_DE = {
    r"Gen\.-Lt\.": "Generalleutnant",
    r"Gen\.-Maj\.": "Generalmajor",
    r"Gen\.-Oberst": "Generaloberst",
    r"Oberst-?[Ll]t\.": "Oberstleutnant",
    r"Lt\.\sd\.\s?R\.": "Leutnant der Reserve",
    r"Oblt\.": "Oberleutnant",
    r"Hptm\.": "Hauptmann",
    r"Uffz\.": "Unteroffizier",
}
_OF_A_TIME = (
    r"(?:H\u00e4lfte|Drittel|Viertel|Anfang|Ende|Mitte|Beginn|Wende|Verlauf|Lauf|Laufe|Zeit|Tag)"
)
_DOCTORS = (
    ("med", "med"),
    (r"med\.\sdent", "med dent"),
    (r"med\.\svet", "med vet"),
    ("phil", "phil"),
    ("jur", "jur"),
    ("iur", "jur"),
    ("theol", "theol"),
    (r"rer\.\snat", "rer nat"),
    (r"rer\.\spol", "rer pol"),
    (r"rer\.\soec", "rer oec"),
    (r"rer\.\snat\.\shabil", "rer nat habil"),
    (r"med\.\shabil", "med habil"),
    (r"phil\.\shabil", "phil habil"),
)
_BEFORE_THE_LIST = (
    # a dose's adults, while "erw. Aufl." is "erweiterte Auflage" (#3043)
    (
        re.compile(
            r"(?<![\w.])(?P<short>Erw\.)(?=:|\s(?:u\.|und|/)\s(?:Jgdl|Jugendl|Kdr|Kinder)|\sab\s\d+\s(?:J\.|Jahr))"
        ),
        "Erwachsene",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Jgdl\.)(?!\w)"), "Jugendliche"),
    # a bound book, not a birth: "456 S., geb., 29,90 \u20ac"
    (re.compile(r"\d(?P<short>\sS\.)(?=,\s(?:geb|kart|brosch|br|ISBN|\d+\sAbb))"), " Seiten"),
    (
        re.compile(
            r"(?:\d\s(?:S\.|Seiten)|Hardcover|Leinen|Abb\.|Abbildungen),\s(?P<short>geb\.)(?!\s\d)"
        ),
        "gebunden",
    ),
    (re.compile(r"(?<![\w.])(?P<short>geb\.)(?=,\s\d+,\d\d\s?(?:\u20ac|EUR|Euro))"), "gebunden"),
    (re.compile(r"(?<![\w.])(?P<short>dh\.)(?=\s[a-z\u00e4\u00f6\u00fc])"), "das hei\u00dft"),
    (re.compile(r"(?<![\w.])(?P<short>So\.)(?=\s(?:u\.|und)\s[Ff]eiertag)"), "sonntags"),
    (re.compile(r"(?<![\w.])(?P<short>jew\.)(?=\s[a-z\u00e4\u00f6\u00fc])"), "jeweils"),
    (re.compile(r"(?<![\w.])(?P<short>Wdh\.)(?=\s(?:am|im|der|des|vom|um|in)\s)"), "Wiederholung"),
    (
        re.compile(r"[a-z\u00e4\u00f6\u00fc\u00df](?P<short>\sn\.\s?B\.)(?=\s[a-z]|[,;)])"),
        " nach Bedarf",
    ),
    (re.compile(r"\((?P<short>li\.)(?=\)|,\s)"), "links"),
    (re.compile(r"\((?P<short>re\.)(?=\)|,\s)"), "rechts"),
    (
        re.compile(r"\b(?:wohnt|wohnhaft|klingeln|arbeitet|angestellt)\s(?P<short>b\.\s)(?=[A-Z])"),
        "bei ",
    ),
    # a wind's direction and a part of a land, while "NO" alone is nitric oxide
    *(
        (re.compile(before + rf"(?P<short>{sign})" + after), words + ending)
        for before, after, ending in (
            (r"\b[Ww]ind[^.;:!?]{0,30}?\s(?:aus|nach|von)\s", r"(?![\w\u2080-\u2089])", ""),
            (r"\bim\s", r"(?=\s(?:der|des|von)\s)", "en"),
        )
        for sign, words in (
            *(("NW", "Nordwest"), ("NO", "Nordost"), ("SW", "S\u00fcdwest"), ("SO", "S\u00fcdost")),
        )
    ),
    # "(Geb. 12)" is a building, "Geb. 12 \u20ac" a fee; "Geb. 12. Mai", "Geb. 1802" a birth (#3028)
    (
        re.compile(r"(?<![\w.])(?P<short>Geb\.)(?=:?\s\d+(?:,\d\d)?\s?(?:\u20ac|Euro|EUR))"),
        "Geb\u00fchr",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Geb\.)(?=\s\d{1,3}(?:[a-zA-Z](?!\w))?"
            r"(?![\w\u2013/-]|[.,]\d|\s?[\u20ac$]"
            r"|\.\s?(?:\d|Jan|Feb|M\u00e4r|Apr|Mai|Jun|Jul|Aug|Sep|Okt|Nov|Dez)"
            r"|\s(?:Euro|EUR)))"
        ),
        "Geb\u00e4ude",
    ),
    # where a picture is signed, before the list reads "u." as "und" (#2988)
    (re.compile(r"(?<![\w.])(?P<short>Sign\.\s(?:u\.|und)\sdat\.)(?!\w)"), "Signiert und datiert"),
    (
        re.compile(
            r"\b(?:[Ss]igniert|[Ss]ign\.|[Dd]atiert|[Dd]at\.|[Bb]ezeichnet|[Bb]ez\.)\s(?P<short>u\.\s?r\.)(?=\s[a-z(\d\u2669\u266a]|\s?\[[^\]]*\]\s?[a-z(\d,;\u2669\u266a]|[,;:)])"
        ),
        "unten rechts",
    ),
    (
        re.compile(
            r"\b(?:[Ss]igniert|[Ss]ign\.|[Dd]atiert|[Dd]at\.|[Bb]ezeichnet|[Bb]ez\.)\s(?P<short>u\.\s?r\.\s)(?=[\u201e\u201a\u00bb])"
        ),
        "unten rechts ",
    ),
    (
        re.compile(
            r"\b(?:[Ss]igniert|[Ss]ign\.|[Dd]atiert|[Dd]at\.|[Bb]ezeichnet|[Bb]ez\.)\s(?P<short>u\.\s?r)(?=\.\s*(?:\[[^\]]*\]\s*)?(?:\Z|[A-Z]))"
        ),
        "unten rechts",
    ),
    (
        re.compile(
            r"\b(?:[Ss]igniert|[Ss]ign\.|[Dd]atiert|[Dd]at\.|[Bb]ezeichnet|[Bb]ez\.)\s(?P<short>u\.\s?l\.)(?=\s[a-z(\d\u2669\u266a]|\s?\[[^\]]*\]\s?[a-z(\d,;\u2669\u266a]|[,;:)])"
        ),
        "unten links",
    ),
    (
        re.compile(
            r"\b(?:[Ss]igniert|[Ss]ign\.|[Dd]atiert|[Dd]at\.|[Bb]ezeichnet|[Bb]ez\.)\s(?P<short>u\.\s?l\.\s)(?=[\u201e\u201a\u00bb])"
        ),
        "unten links ",
    ),
    (
        re.compile(
            r"\b(?:[Ss]igniert|[Ss]ign\.|[Dd]atiert|[Dd]at\.|[Bb]ezeichnet|[Bb]ez\.)\s(?P<short>u\.\s?l)(?=\.\s*(?:\[[^\]]*\]\s*)?(?:\Z|[A-Z]))"
        ),
        "unten links",
    ),
    (
        re.compile(
            r"\b(?:[Ss]igniert|[Ss]ign\.|[Dd]atiert|[Dd]at\.|[Bb]ezeichnet|[Bb]ez\.)\s(?P<short>o\.\s?r\.)(?=\s[a-z(\d\u2669\u266a]|\s?\[[^\]]*\]\s?[a-z(\d,;\u2669\u266a]|[,;:)])"
        ),
        "oben rechts",
    ),
    (
        re.compile(
            r"\b(?:[Ss]igniert|[Ss]ign\.|[Dd]atiert|[Dd]at\.|[Bb]ezeichnet|[Bb]ez\.)\s(?P<short>o\.\s?r\.\s)(?=[\u201e\u201a\u00bb])"
        ),
        "oben rechts ",
    ),
    (
        re.compile(
            r"\b(?:[Ss]igniert|[Ss]ign\.|[Dd]atiert|[Dd]at\.|[Bb]ezeichnet|[Bb]ez\.)\s(?P<short>o\.\s?r)(?=\.\s*(?:\[[^\]]*\]\s*)?(?:\Z|[A-Z]))"
        ),
        "oben rechts",
    ),
    (
        re.compile(
            r"\b(?:[Ss]igniert|[Ss]ign\.|[Dd]atiert|[Dd]at\.|[Bb]ezeichnet|[Bb]ez\.)\s(?P<short>o\.\s?l\.)(?=\s[a-z(\d\u2669\u266a]|\s?\[[^\]]*\]\s?[a-z(\d,;\u2669\u266a]|[,;:)])"
        ),
        "oben links",
    ),
    (
        re.compile(
            r"\b(?:[Ss]igniert|[Ss]ign\.|[Dd]atiert|[Dd]at\.|[Bb]ezeichnet|[Bb]ez\.)\s(?P<short>o\.\s?l\.\s)(?=[\u201e\u201a\u00bb])"
        ),
        "oben links ",
    ),
    (
        re.compile(
            r"\b(?:[Ss]igniert|[Ss]ign\.|[Dd]atiert|[Dd]at\.|[Bb]ezeichnet|[Bb]ez\.)\s(?P<short>o\.\s?l)(?=\.\s*(?:\[[^\]]*\]\s*)?(?:\Z|[A-Z]))"
        ),
        "oben links",
    ),
    # "Vertrag v. 24. Okt. 1648" (#2986)
    (
        re.compile(
            r"(?<![\w.])(?P<short>v\.\s)(?=\d{1,2}\.\s(?:Jan|Feb|M\u00e4r|Apr|Jun|Jul|Aug|Sept?|Okt|Nov|Dez)\.)"
        ),
        "vom ",
    ),
    # before the list reads "u." as "und"; pages with their "f." glued on (#2984)
    (re.compile(r"(?<![\w.])(?P<short>u\.\s?ö\.)(?!\w)"), "und öfter"),
    (re.compile(r"(?:\bSS?\.\s?|\bSeiten?\s)\d{1,4}(?P<short>ff?\.)(?!\w)"), " folgende"),
    (re.compile(r"\d\s?ff?\.(?:,|\sund|\su\.)\s\d{1,4}(?P<short>ff?\.)(?!\w)"), " folgende"),
    (re.compile(r"\d\s?ff?\.(?:,|\sund|\su\.)\s\d{1,4}\s(?P<short>ff?\.)(?!\w)"), "folgende"),
    # a height, before the list reads "u." as "und" (#2982)
    (
        re.compile(r"(?:(?<=Meter\s)|(?<=Metern\s)|(?<=\d\sm\s))(?P<short>u\.\s?)(?=NN|NHN)"),
        "unter ",
    ),
    (
        re.compile(
            r"(?:(?<=Meter\s)|(?<=Metern\s)|(?<=\d\sm\s))(?P<short>u\.\s?(?:d\.\s?)?M\.)(?!\w)"
        ),
        "unter dem Meer",
    ),
    (
        re.compile(r"(?:(?<=Meter\s)|(?<=Metern\s)|(?<=\d\sm\s))(?P<short>u\.\s?GOK)(?!\w)"),
        "unter Geländeoberkante",
    ),
    (
        re.compile(r"(?:(?<=Meter\s)|(?<=Metern\s)|(?<=\d\sm\s))(?P<short>u\.\s?GOF)(?!\w)"),
        "unter Geländeoberfläche",
    ),
    (
        re.compile(r"(?:(?<=Meter\s)|(?<=Metern\s)|(?<=\d\sm\s))(?P<short>ü\.\s?GOK)(?!\w)"),
        "über Geländeoberkante",
    ),
    (
        re.compile(r"(?:(?<=Meter\s)|(?<=Metern\s)|(?<=\d\sm\s))(?P<short>ü\.\s?GOF)(?!\w)"),
        "über Geländeoberfläche",
    ),
    (
        re.compile(
            r"(?:(?<=Meter\s)|(?<=Metern\s)|(?<=\d\sm\s))(?P<short>\u00fc\.\s?(?:Gr|G)\.)(?!\w)"
        ),
        "über Grund",
    ),
    (
        re.compile(r"(?:(?<=Meter\s)|(?<=Metern\s)|(?<=\d\sm\s))(?P<short>\u00fc\.\s?PN)(?!\w)"),
        "über Pegelnull",
    ),
    # before the list reads "Lat.", "germ." and "Nr." (#2979)
    (
        re.compile(
            r"\b(?:[Ii]m|[Vv]om|[Zz]um|[Bb]eim|[Dd]em)\s\w+(?:\.|en)\s(?:und|oder|u\.)\s(?P<short>Lat\.)(?=\s[a-z(]|[,;)])"
        ),
        "Lateinischen",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>Cod\.\sPal\.\sgerm\.)(?=\s\d)"),
        "Codex Palatinus germanicus",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Cod\.\sPal\.\slat\.)(?=\s\d)"), "Codex Palatinus latinus"),
    (re.compile(r"(?<![\w.])(?P<short>Inv\.-Nr\.)(?=\s?[\dA-Z])"), "Inventarnummer"),
    # a drawing with its artist's name and year (#2972)
    (re.compile(r"(?<![\w.])(?P<short>sign\.\s(?:u\.|und)\sdat\.)(?!\w)"), "signiert und datiert"),
    # a train's platform after its time, no equation (#2970)
    (re.compile(r"\bUhr(?:\s\d{1,2})?(?:,|\s(?:auf|von|an))?\s(?P<short>Gl\.)(?=\s\d)"), "Gleis"),
    # a book without a place and a year, whose "u." the list reads (#2968)
    (
        re.compile(
            r"(?<![\w.])(?P<short>o\.\s?O\.\su\.\s?J\.)(?!\w|\s*\Z|\s[A-Z\u00c4\u00d6\u00dc])"
        ),
        "ohne Ort und Jahr",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>o\.\s?O\.\su\.\s?J)(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc]))"
        ),
        "ohne Ort und Jahr",
    ),
    # what the list would read "und", and a doctor's subject (#2960)
    (re.compile(r"\b(?:[Dd]ie|[Dd]er|[Ee]iner?|[Zz]ur)\s(?P<short>Einl\.)(?!\w)"), "Einleitung"),
    (
        re.compile(
            r"\b(?:[Dd]ie|[Dd]er|[Ee]iner?|[Zz]ur|[Hh]ohe[rn]?|[Nn]iedrige[rn]?)\s(?P<short>Konz\.)(?!\w|\s[A-Z\u00c4\u00d6\u00dc])"
        ),
        "Konzentration",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>u\.\s?E\.)(?!\w|\s[A-Z\u00c4\u00d6\u00dc])"),
        "unseres Erachtens",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>m\.\s?W\.)(?!\w|\s[A-Z\u00c4\u00d6\u00dc])"),
        "meines Wissens",
    ),
    (re.compile(r"(?<![\w.])(?P<short>u\.\s?dgl\.)(?!\w)"), "und dergleichen"),
    *(
        rule
        for subject, said in _DOCTORS
        for rule in (
            # the full stop stays where the sentence ends: "Sie ist Dr. med."
            (
                re.compile(
                    rf"(?<![\w.])(?P<short>Dr\.\s{subject})(?=\.(?:\s*\Z|\s(?!{_A_NAME})[A-Z\u00c4\u00d6\u00dc]))"
                ),
                f"Doktor {said}",
            ),
            (
                re.compile(rf"(?<![\w.])(?P<short>Dr\.\s{subject}\.\s)(?={_A_NAME})"),
                f"Doktor {said} ",
            ),
            (
                re.compile(
                    rf"(?<![\w.])(?P<short>Dr\.\s{subject}\.)(?=\s(?!dent\.|vet\.|habil\.)[a-z\u00e4\u00f6\u00fc(\[]|[,;)])"
                ),
                f"Doktor {said}",
            ),
        )
    ),
    (re.compile(rf"(?<![\w.])(?P<short>s\.\s?c\.){_NO_LONGER}(?!\s{_A_NAME})"), "subkutan"),
    *(
        (re.compile(rf"(?<![\w.])(?P<short>{tense}\.\s)(?=(?:Ind|Konj|Akt|Pass)\.)"), f"{full} ")
        for tense, full in _TENSES
    ),
    # almost surely, what was revised, and a tense after its number (#2956)
    (
        re.compile(
            r"\b(?:konv\.|konvergier\w+|gilt|gelten|endlich|stetig|=\s0)\s(?P<short>f\.\s?s\.)(?!\w)"
        ),
        "fast sicher",
    ),
    (re.compile(r"(?<![\w.])(?P<short>f\.\s?\u00fc\.)(?!\w)"), "fast \u00fcberall"),
    (
        re.compile(
            r"(?:f\.\s?\u00fc\.|fast\s\u00fcberall)\s(?:und|oder)\s(?P<short>f\.\s?s\.)(?!\w)"
        ),
        "fast sicher",
    ),
    (
        re.compile(
            r"\b(?:wurden?|worden|ist|sind)\s(?:(?:\d{4}|\w+\.?)\s){0,3}(?P<short>\u00fcberarb\.)(?!\w|\s(?:Aufl|Ausg|Fass|Vers|Neu))"
        ),
        "\u00fcberarbeitet",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>Sg\.\s)(?=(?:Pr\u00e4[st]|Perf|Fut|Ind|Konj|Akt|Pass)\.)"),
        "Singular ",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>Pl\.\s)(?=(?:Pr\u00e4[st]|Perf|Fut|Ind|Konj|Akt|Pass)\.)"),
        "Plural ",
    ),
    # a building, no birth (#2950)
    (
        re.compile(
            r"\b(?:[Dd]as|[Ii]m|[Vv]om|[Dd]em|[Ii]ns|[Zz]um|[Bb]eim|[Ee]in|[Ee]inem)\s(?P<short>Geb\.)(?!\w)"
        ),
        "Geb\u00e4ude",
    ),
    (re.compile(r"\b(?:[Dd]es|[Ee]ines)\s(?P<short>Geb\.)(?!\w)"), "Geb\u00e4udes"),
    # the tense and an office (#2947)
    (re.compile(r"\b[Ii]m\s(?P<short>hist\.\sPr\u00e4s\.)(?!\w)"), "historischen Pr\u00e4sens"),
    (re.compile(r"\b[Dd]as\s(?P<short>hist\.\sPr\u00e4s\.)(?!\w)"), "historische Pr\u00e4sens"),
    (
        re.compile(r"\b(?:als|ein|von)\s(?P<short>hist\.\sPr\u00e4s\.)(?!\w)"),
        "historisches Pr\u00e4sens",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Gem\.)(?=-[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc])"
        ),
        "Gemeinde",
    ),
    # a parish, no "gem\u00e4\u00df" (#2941)
    (
        re.compile(
            r"\b(?:[Dd](?:ie|er)|[Ee]iner?|[Jj]eder?)\s(?P<short>Gem\.)"
            r"(?!\s?\u00a7|\s[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc])"
        ),
        "Gemeinde",
    ),
    (
        re.compile(
            r"\b(?:[Dd](?:ie|er)|[Ee]iner?|[Jj]eder?)\s(?P<short>Gem\.\s)"
            r"(?=[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc])"
        ),
        "Gemeinde ",
    ),
    (
        re.compile(
            r"\b(?:[Aa]us|[Ss]eit|[Vv]or|[Nn]ach|[Ii]n|[Mm]it)\s(?P<short>d\.\s)(?=\d{1,2}\.\s(?:Jh|Jahrhundert))"
        ),
        "dem ",
    ),
    (
        re.compile(
            r"\b\w+[s\u00df]te[nrms]?\s(?:[A-Z\u00c4\u00d6\u00dc][\w-]+\s)?(?P<short>Dtl(?:d)?\.)"
        ),
        "Deutschlands",
    ),
    # "1. H\u00e4lfte d. 18. Jh.", "Mitte d. Jahres" (#2939)
    (
        re.compile(
            rf"\b{_OF_A_TIME}\s(?P<short>d\.\s)(?=\d{{1,2}}\.\s(?:Jh|Jahrhunderts|Jahrtausends|Bandes)"
            r"|Jahres(?!\w)|Monats(?!\w)|Krieges(?!\w))"
        ),
        "des ",
    ),
    (
        re.compile(
            r"\b(?:[Ii]n|[Aa]us|[Nn]ach|[Vv]on|f\u00fcr|und)\s(?P<short>\u00d6sterr\.)(?!\s[A-Z])"
        ),
        "\u00d6sterreich",
    ),
    *(
        (
            re.compile(rf"\b{article}\s(?P<short>{short}\.)(?!\w|\s{_A_NAME})"),
            f"{name}e{ending}",
        )
        for article, ending in (
            (r"(?:[IiAa]m|[VvBb](?:om|eim)|[Zz]um|[Dd]e[ms])", "n"),
            (r"(?:[Dd]as|[Ii]ns|[Aa]ufs|[Ff]\u00fcrs)", ""),
        )
        for short, name in _LANGUAGES_DE.items()
    ),
    *(
        (re.compile(rf"(?<![\w.-])(?P<short>{short}\s)(?={_A_NAME})"), f"{rank} ")
        for short, rank in _RANKS_DE.items()
    ),
    *(
        (re.compile(rf"(?<![\w.-])(?P<short>{short})(?!\w|\s{_A_NAME})"), rank)
        for short, rank in _RANKS_DE.items()
    ),
    (re.compile(r"(?<=\d\.\s)(?P<short>Kl\.)(?!\w|\s\d)"), "Klasse"),
    # "Hrsg. von Meier", but "die Hrsg. von Band 2" (#2895)
    (re.compile(rf"(?<![\w.]){_NO_EDITOR}(?P<short>(?:Hrsg|Hg)\.)(?=\svon\s)"), "Herausgegeben"),
    (re.compile(r"(?<![\w.])(?P<short>(?:hrsg|hg)\.)(?=\svon\s)"), "herausgegeben"),
    # "um 10 s. t.", which the list reads "siehe" (#2888)
    (
        re.compile(r"(?:\d\sUhr\s|\d[\u2013-]\d{1,2}\s|\b[Uu]m\s\d{1,2}\s)(?P<short>c\.\s?t\.)"),
        "cum tempore",
    ),
    (
        re.compile(r"(?:\d\sUhr\s|\d[\u2013-]\d{1,2}\s|\b[Uu]m\s\d{1,2}\s)(?P<short>s\.\s?t\.)"),
        "sine tempore",
    ),
    # "vgl. a. F. des \u00a7 3", "vgl. a. A. BGH", which the list reads "vergleiche auch" (#2916)
    (
        re.compile(
            r"(?<![\w.])(?P<short>vgl\.\s?a\.\s?F\.)(?=\s(?:des|der|von|\u00a7|Art\.|Abs\.)|[),;])"
        ),
        "vergleiche alte Fassung",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>vgl\.\s?a\.\s?A\.\s)"
            r"(?=(?:[A-Z\u00c4\u00d6\u00dc]{2,}|etwa|wohl|noch|aber|hingegen|jedoch|nur)(?!\w))"
        ),
        "vergleiche andere Ansicht ",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Vgl\.\s?a\.\s?F\.)(?=\s(?:des|der|von|\u00a7|Art\.|Abs\.)|[),;])"
        ),
        "Vergleiche alte Fassung",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Vgl\.\s?a\.\s?A\.\s)"
            r"(?=(?:[A-Z\u00c4\u00d6\u00dc]{2,}|etwa|wohl|noch|aber|hingegen|jedoch|nur)(?!\w))"
        ),
        "Vergleiche andere Ansicht ",
    ),
    # "s. o. S. 9": the sentence goes on (#2888)
    (re.compile(rf"(?<![\w.])(?P<short>s\.\s?o\.){_PLACE}"), "siehe oben"),
    (re.compile(rf"(?<![\w.])(?P<short>s\.\s?u\.){_PLACE}"), "siehe unten"),
    (re.compile(rf"(?<![\w.])(?P<short>s\.\s?a\.\s?o\.){_PLACE}"), "siehe auch oben"),
    (re.compile(rf"(?<![\w.])(?P<short>s\.\s?a\.\s?u\.){_PLACE}"), "siehe auch unten"),
    # a track, not an equation: "ab Gl. 7", "Der ICE steht auf Gl. 12" (#2884)
    (re.compile(r"\b[Aa]b\s(?P<short>Gl\.)(?=\s\d)"), "Gleis"),
    (
        re.compile(
            r"\b(?:\w*[Zz]\u00fcge?|ICE|IC|RE|RB|S-Bahn|Bahnhof|Bf\.|Hbf\.?|Uhr)(?!\w)[^.;:!?]{0,50}"
            r"\b(?:auf|von|an|am|zu)\s(?P<short>Gl\.)(?=\s\d)"
        ),
        "Gleis",
    ),
    # "die 3. Pers. Sg." (#2880)
    (
        re.compile(
            r"(?<=\d\.\s)(?P<short>Pers\.\sSg\.)(?!\s(?:Pr\u00e4[st]|Perf|Fut|Ind|Konj|Akt|Pass)\.)"
        ),
        "Person Singular",
    ),
    (
        re.compile(
            r"(?<=\d\.\s)(?P<short>Pers\.\sPl\.)(?!\s(?:Pr\u00e4[st]|Perf|Fut|Ind|Konj|Akt|Pass)\.)"
        ),
        "Person Plural",
    ),
    (
        re.compile(
            r"(?<=\d\.\s)(?P<short>Pers\.\s)(?=Singular|Plural|(?:Sg|Pl)\.\s(?:Pr\u00e4[st]|Perf|Fut|Ind|Konj|Akt|Pass)\.)"
        ),
        "Person ",
    ),
    (re.compile(r"(?<=\d\.\s)(?P<short>Pers\.)(?!\s(?:Sg\.|Pl\.|Singular|Plural))"), "Person"),
    (re.compile(rf"(?<![\w.])(?P<short>V\.\s?a\.\s)(?={_DIAGNOSIS})"), "Verdacht auf "),  # (#2828)
    # "Die S. 12\u201315 fehlen" (#2812)
    (
        re.compile(
            r"(?<!\w)(?:[Dd]ie|[Dd]en|[Dd]er) (?P<short>S\.)"
            r"(?=[ \u00a0]?\d+[ \u00a0]?(?:[\u2013\u2014-]|bis|und)[ \u00a0]?\d)"
        ),
        "Seiten",
    ),
    # "Erw. ab 18", "2 Erw.", but "2., erw. Aufl." (#2862)
    (
        re.compile(
            r"(?:(?<=\d\s)|(?<![\w.])(?=Erw\.\s(?:(?:ab|bis|über|unter)\s\d|(?:u\.|und)\sKinder|\d[\d,]*\s?(?:€|Euro|EUR))))"
            r"(?P<short>Erw\.)(?!\s(?:Aufl|Ausg|Neu)|\w)"
        ),
        "Erwachsene",
    ),
    # "auf 37 °C erw.", "des 3. Jh." (#2870)
    (re.compile(r"(?:°\s?C|Grad\sCelsius)\s(?P<short>erw\.)(?!\s(?:Aufl|Ausg)|\w)"), "erwärmt"),
    (re.compile(rf"{_OF_THE}(?P<short>Jh\.)(?!\w)"), "Jahrhunderts"),
    (re.compile(rf"{_OF_THE}(?P<short>Jt\.)(?!\w)"), "Jahrtausends"),
    (re.compile(r"(?<=[\w\u20ac])(?P<short>/)(?=Pers\.)"), " pro "),
    (re.compile(r"(?<=[\w\u20ac]/)(?P<short>Pers\.)"), "Person"),
    (re.compile(r"\b(?:pro|je)\s(?P<short>Pers\.)"), "Person"),  # the list reads "Personen" (#2783)
    (re.compile(r"(?<![\w.])(?P<short>Lsg\.\s)(?=(?:[A-Z]|\d+)(?!\w))"), "Lösung "),  # "Lsg. A"
    (
        re.compile(
            r"\b(?:[Ii]n|[Aa]b|[Bb]is|[Nn]ach|[Vv]on|[Zz]u|[Bb]ei)\s(?P<short>Min\.)(?=\s\d)"
        ),
        "Minute",
    ),
    *(
        (
            re.compile(rf"(?<=[\d\u00b0\u2032'\"]\s)(?P<short>{short}\.\s)(?={line})"),
            f"{short}icher ",
        )
        for short, line in (
            ("n\u00f6rdl", "Breite"),
            ("s\u00fcdl", "Breite"),
            ("\u00f6stl", "L\u00e4nge"),
            ("westl", "L\u00e4nge"),
        )
    ),
)


# "n. s. Effekte": the adjective before its noun, whose full stop ends no sentence (#2779)
_REVISED = re.compile(r"(?<![\w.])bearb\.\s(?=(?:(?:und|u\.)\s[a-zäöü]+\.?\s)?(?:Aufl|Ausg))")
# "der li. Arm", "am re. Knie", before a part of the body only (#2835)
_BODY = (
    r"(?:arm|bein|hand|fu\u00df|knie|schulter|h\u00fcfte?|auge|ohr|lungen?|niere|ventrikel|vorhof"
    r"|schenkel|finger|zehe|brust|mamma|hemisph\u00e4re|lappen|leiste|seite|ellenbogen|handgelenk"
    r"|sprunggelenk|h\u00fcftgelenk|kniegelenk|hoden|ovar|leber\w*|unterlappen|oberlappen)"
)
_ONE_SIDE = re.compile(
    r"(?<![\w.])(?P<short>(?P<side>li|re)\.\s)"
    r"(?=(?:(?:und|oder|u\.|bzw\.)\s(?:li|re)\.\s)?(?P<noun>[A-Z\u00c4\u00d6\u00dc]\w*))"
    rf"(?=[^A-Z\u00c4\u00d6\u00dc]*\w*?(?i:{_BODY})(?:e?s|en?|er|n)?(?!\w))"
)
# ... after a word that tells its case: "Schmerz re. Bein" of a note tells none
_SIDE_AFTER = re.compile(
    r"(?<!\w)(?:(?i:d(?:er|ie|as|en|em|es)|[ai]m|vom|zum|zur|beim|[msdk]?eine?[nmrs]?|ihre?[nmrs]?"
    r"|unsere?[nmrs]?|jede[nmrs]?)|(?:li|re)\.\s(?:und|oder|u\.|bzw\.))\s\Z"
)
_SIDES = {"li": "linke", "re": "rechte"}
# "ein 54-j. Mann", "die 54-j\u00e4hr. Frau" (#2835)
# "die max. Tiefe", "ein min. Abstand"; with no such word before it only a noun that tells its
# gender: "(max. Tiefe 251 m)" (#2930)
_LARGEST = re.compile(
    r"(?<![\w.])(?<!\d\s)(?:(?P<told>(?<=\b(?i:der|die|das|dem|den|des|ein)\s)|(?<=\b(?i:eine)\s)"
    r"|(?<=\b(?i:eine[rmns])\s)))?(?P<short>(?P<word>max|min)\.\s)"
    r"(?=[A-ZÄÖÜ][a-zäöüß]{3})(?(told)|(?=\w*(?:ung|heit|keit|tion|tät|tur|zahl|tiefe|höhe|länge"
    r"|breite|dauer|größe|last|menge|Tiefe|Höhe|Länge|Breite|Dauer|Größe|Last|Menge)(?!\w)))"
)
# "eine bes. Rolle", "in den bes. Fällen"; after "die" and "ein" the ending is unclear (#2935)
_SPECIAL = re.compile(
    r"\b(?:(?P<one>[Ee]ine)|[Dd]e[mns]|k?ein(?:e[mns])|[Ee]iner)\s(?P<short>bes\.\s)"
    r"(?=[A-ZÄÖÜ][a-zäöüß]{3})"
)
# "der hl. Franz", "in dest. Wasser", but "5 hl. Wein" is hectolitres (#2941)
# "Hl. Abendmahl So., 10 h": no article before it (#3108)
_HOLY_ALONE = re.compile(r"(?:\A|[.:;,(]\s?|\n)\Z")
_HOLY_THINGS = re.compile(r"\s?(?:Abendmahl|Land|Grab|Kreuz|Jahr)(?!\w)")
_BEFORE_ITS_NOUN = re.compile(
    r"(?<![\w.])(?<!\d\s)(?P<short>(?:(?P<holy>[Hh]l\.)|dest\.)\s)(?=[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc])"
)
# "die ev. Kirche"; "ev." elsewhere may be "eventuell" (#2939)
_PROTESTANT = re.compile(
    r"(?<![\w.])(?P<short>ev\.\s)(?=(?:\w*[Kk]irchen?|Gemeinden?|Pfarr\w+|Theolog\w+|Christen)(?!\w))"
)
_LARGEST_WORDS = {"max": "maximale", "min": "minimale"}
_OF_YEARS = re.compile(
    r"(?<![\w.,/-])(?P<age>\d{1,3}-?)(?P<short>(?:j|j\u00e4hr)\.\s)(?=[A-Z\u00c4\u00d6\u00dc][a-z])"
)
# "die Rendite 10-j. Anleihen": of several, a genitive without its article (#3070)
_OF_THE_AGED = re.compile(
    r"\b(?:Rendite|Zins(?:en|s\u00e4tze|satz)?|Kurse?|Anteil|Zahl|Gruppe|Betreuung|Entwicklung"
    r"|Behandlung|Verhalten|Eltern|Mutter|M\u00fctter|Versorgung|Leistung(?:en)?)\s\Z"
)
_NOT_SIGNIFICANT = re.compile(
    r"(?<![\w.])(?P<short>n\.\s?s\.\s)(?=(?:Effekte?n?|Unterschiede?n?|Ergebnisse?n?|Trends?"
    r"|Korrelation(?:en)?|Interaktion(?:en)?|Zusammenh[aä]nge?n?|Anstieg|Abnahme|Zunahme)(?!\w))"
)


# "Karl d. Gr.", "Cranach d. Ä.", "Bruegel d. J.": only after a name known with a byname, as "der
# Bericht d. J." is a year. The byname takes the case of its name, which a preposition or the
# name's own ending tells; else it is read as the subject's (#2870)
_WOMEN = r"Katharina|Agrippina|Faustina|Drusilla|Julia"
_NAMES = (
    r"Karl|Friedrich|Otto|Alexander|Konstantin|Peter|Theoderich|Iwan|Gregor|Leo|Ludwig|Albrecht"
    r"|Alfred|Knut|Kasimir|Stefan|Stephan|Justinian|Sargon|Gustav\sAdolf|Cranach|Holbein"
    r"|Bruegel|Brueghel|Breughel|Merian|Teniers|Moltke|Pitt|Seneca|Scipio|Cato"
)
_NAMES_IN_S = (
    r"Herodes|Kyros|Dareios|Ramses|Antiochos|Mithridates|Pompeius|Theodosius|Basilius|Albertus"
    r"|Plinius|Drusus|Dionysios"
)
_BYNAME = re.compile(
    r"(?:(?<!\w)(?P<before>[a-zäöüß]+|[A-ZÄÖÜ][a-zäöüß]{1,5})\s)?(?:[A-ZÄÖÜ][a-zäöüß]+\s)??"
    rf"(?<!\w)(?:(?P<woman>{_WOMEN})|{_NAMES}|{_NAMES_IN_S})(?P<owns>s(?=[\s,]))?"
    r"(?:\s[IVX]+\.)?,?\s\(?(?P<short>d\.\s?(?P<which>Gr|Ä|J)\.)(?!\w)"
)
_BYNAMES = {"Gr": "Große", "Ä": "Ältere", "J": "Jüngere"}
_DATIVE = {"von", "unter", "mit", "bei", "nach", "seit", "zu", "vor", "gegenüber", "neben"}
_ACCUSATIVE = {"für", "gegen", "durch", "ohne", "um", "über"}
_UNTOLD = {"an", "auf", "in", "hinter", "zwischen"}  # dative or accusative


def _bynames(text: str) -> Iterator[ShortForm]:
    for match in _BYNAME.finditer(text):
        before, woman = (match["before"] or "").lower(), match["woman"] is not None
        if before in _UNTOLD:
            continue
        if match["owns"] or before == "des":
            article, ending = "der" if woman else "des", "n"
        elif before in _DATIVE:
            article, ending = "der" if woman else "dem", "n"
        elif before in _ACCUSATIVE:
            article, ending = "die" if woman else "den", "" if woman else "n"
        else:
            article, ending = "die" if woman else "der", ""
        yield ShortForm(*match.span("short"), f"{article} {_BYNAMES[match['which']]}{ending}")


@cache
def _lettered(rules: str) -> tuple[tuple[tuple[str, ...], re.Pattern[str], str], ...]:
    """The rules of a table, each with the ways its short form can be printed."""
    table = {
        **{"en": _ENGLISH, "de": _GERMAN, "before the list": _BEFORE_THE_LIST},
        **{"classics en": classics.names("en"), "classics de": classics.names("de")},
        **{"adverts en": adverts.ENGLISH, "adverts de": adverts.GERMAN},
        **{"adverts before the list": adverts.CERTAIN_GERMAN, "homes": adverts.HOMES},
        "adverts en before the list": (
            *notices.ENGLISH,
            *paperwork.ENGLISH,
            *adverts.CERTAIN_ENGLISH,
            *daily_life.CERTAIN_ENGLISH,
        ),
        "daily life before the list": (
            *notices.GERMAN,
            *paperwork.GERMAN,
            *daily_life.CERTAIN_GERMAN,
        ),
        **{"laboratories en": laboratories.ENGLISH, "laboratories de": laboratories.GERMAN},
        **{"daily life en": daily_life.ENGLISH, "daily life de": daily_life.GERMAN},
        **{"tongues en": tongues.ENGLISH, "tongues de": tongues.GERMAN},
        **{"lives en": lives.ENGLISH, "lives de": lives.GERMAN},
    }[rules]
    return tuple((printed_ways(pattern), pattern, words) for pattern, words in table)


def _matches(rules: str, text: str) -> Iterator[tuple[re.Match[str], str]]:
    """Each match of a table's rules with the words it is read as, rule by rule. Hundreds of
    rules each scan the whole text, and few of their short forms are in it: looking for the
    letters first is many times faster (#2952, #3020)."""
    letters = without_spaces(text)
    for ways, pattern, words in _lettered(rules):
        for way in ways:  # a plain loop: `any` takes three times as long
            if way in letters:
                for match in pattern.finditer(text):
                    yield match, words
                break


# adjectives read after an article and before a noun: "the std. value", "a rel. increase" (#2960)
_ADJECTIVES_EN = {
    **{"orig": "original", "std": "standard", "est": "estimated", "rel": "relative"},
    **{"equiv": "equivalent", "tot": "total", "cum": "cumulative", "asst": "assistant"},
    **{"intl": "international", "natl": "national", "tech": "technical", "sci": "scientific"},
    **{"chem": "chemical", "biol": "biological", "phys": "physical", "math": "mathematical"},
    **{"econ": "economic", "pol": "political", "soc": "social", "psych": "psychological"},
    **{"Brit": "British", "Amer": "American", "Eur": "European", "Ital": "Italian"},
    **{"Lat": "Latin", "Gk": "Greek", "Heb": "Hebrew", "Skt": "Sanskrit", "Russ": "Russian"},
    **{"Jap": "Japanese", "Chin": "Chinese", "Ger": "German", "Fr": "French", "Eng": "English"},
    **{"Span": "Spanish", "mfg": "manufacturing"},
}
# nouns read after an article: "the dir. of sales"; not "ed." (edition, editor) or "vol."
_NOUNS_EN = {
    **{"univ": "university", "inst": "institute", "assn": "association", "mgr": "manager"},
    **{"dir": "director", "intro": "introduction", "bibliog": "bibliography"},
    **{"biblio": "bibliography", "chap": "chapter", "sect": "section"},
    **{"fig": "figure", "eq": "equation", "ref": "reference", "refs": "references"},
    **{"def": "definition", "defs": "definitions", "expt": "experiment", "expts": "experiments"},
    **{"calc": "calculation", "meas": "measurement", "lang": "language", "co": "company"},
    **{"corp": "corporation", "hosp": "hospital", "rm": "room", "apt": "apartment"},
    **{"yr": "year", "mo": "month", "wk": "week", "hr": "hour", "amt": "amount"},
    **{"conc": "concentration", "freq": "frequency", "wt": "weight", "ht": "height"},
    **{"transl": "translation", "publ": "publication"},
    **{"eds": "editors", "mkt": "market", "diff": "difference"},
    **{"capt": "captain"},
}
_NO_NOUN_NEXT = (
    r"(?:is|was|are|were|has|had|have|of|and|or|in|on|at|for|to|from|by|with|that|which|will|would|can"
    r"|could|may|might|must|then|than|as|but|because|if|when|while|so|not|also|rose|fell|grew|left|ends?)"
)
_ARTICLE_EN = (
    r"\b(?:[Tt]he|[Aa]n?|[Tt]his|[Tt]hese|[Tt]hose|[Ii]ts|[Tt]heir|[Hh]is|[Hh]er|[Oo]ur|[Mm]y|[Ee]ach"
    r"|[Ee]very|[Nn]o|[Aa]nother)\s"
)
_AFTER_ARTICLE_EN = (
    (
        re.compile(
            rf"{_ARTICLE_EN}(?P<short>(?P<word>{'|'.join(_ADJECTIVES_EN)})\.)"
            rf"(?=\s(?!{_NO_NOUN_NEXT}\b)[a-z]{{3}})"
        ),
        _ADJECTIVES_EN,
    ),
    (
        re.compile(rf"{_ARTICLE_EN}(?P<short>(?P<word>{'|'.join(_NOUNS_EN)})\.)(?=\s[a-z(]|[,;)])"),
        _NOUNS_EN,
    ),
)
_CONCENTRATED = re.compile(r"\s(?:\w+ic\s)?(?:acids?|solutions?|ammonia|hydrochloric|nitric)\b")


def _apart(found: list[ShortForm]) -> Iterator[ShortForm]:
    """The short forms in text order without one that overlaps the form before it: edits of one
    step that overlap make the whole step fail ("c. 1500 people", two rules, #2925)."""
    end = 0
    for form in sorted(found):
        if form.start >= end:
            yield form
            end = form.end


# "Resp. rate was 16/min", no "respectively" (#3027)
_BREATHS = re.compile(
    r"(?<![\w.])(?P<short>[Rr]esp\.)(?=\s(?:rate|failure|distress|tract|infection|system|depression|symptoms|acidosis|alkalosis)s?(?!\w))"
)


def _aged(text: str, match: re.Match[str]) -> str:
    if _OF_THE_AGED.search(text, max(0, match.start() - 40), match.start()):
        return "j\u00e4hriger"
    return declined("j\u00e4hrige", text, match.start("age"), match.end("short") - 1)


def certain_forms(text: str, language: str) -> Iterator[ShortForm]:
    """The short forms read before the word list's own reading of them, in text order."""
    if language not in ("en", "de"):
        return
    yield from _apart(
        [
            ShortForm(*form)
            for form in (
                *spelled_formulas(text),
                *sexes(text, language),
                *daily_life.tonnes(text, language),
            )
        ]
    )
    ancient = [
        ShortForm(*match.span("short"), words)
        for rules in (f"classics {language}", f"lives {language}")
        for match, words in _matches(rules, text)
    ]
    ancient += [ShortForm(*word) for word in tongues.cited_words(text, language)]
    if language == "en":
        ancient += [
            ShortForm(
                *match.span("short"), "Approximate" if match["short"][0] == "A" else "approximate"
            )
            for match in _APPROXIMATE.finditer(text)
        ]
        ancient += [
            ShortForm(
                *match.span("short"), "Respiratory" if match["short"][0] == "R" else "respiratory"
            )
            for match in _BREATHS.finditer(text)
        ]
        ancient += [
            ShortForm(*match.span("short"), words)
            for match, words in _matches("adverts en before the list", text)
        ]
        yield from _apart(ancient)
    if language == "de":
        yield from _apart([ShortForm(*quantity) for quantity in quantities_de(text)])
        not_significant = (match.span("short") for match in _NOT_SIGNIFICANT.finditer(text))
        found = [
            ShortForm(start, end, declined("nicht signifikante", text, start, end - 1) + " ")
            for start, end in not_significant
        ]
        found += [
            ShortForm(
                *m.span(),
                declined(_WAYS[m[0][0] + m[0].rstrip()[-2]], text, m.start(), m.end() - 1) + " ",
            )
            for m in _WAY_OF_A_DOSE.finditer(text)
        ]
        # "neu bearb. Aufl.", but "bearb. v. Müller" is no adjective
        found += (
            ShortForm(*match.span(), declined("bearbeitete", text, *match.span()) + " ")
            for match in _REVISED.finditer(text)
        )
        found += (
            ShortForm(start, end, declined(_SIDES[match["side"]], text, start, end - 1) + " ")
            for match in _ONE_SIDE.finditer(text)
            for start, end in (match.span("short"),)
            if _SIDE_AFTER.search(text, max(0, start - 16), start)
        )
        found += (
            ShortForm(
                *match.span("short"),
                declined(_LARGEST_WORDS[match["word"]], text, match.start(), match.end() - 1) + " ",
            )
            for match in _LARGEST.finditer(text)
        )
        found += (
            ShortForm(
                *match.span("short"), declined("evangelische", text, *match.span("short")) + " "
            )
            for match in _PROTESTANT.finditer(text)
        )
        for match in _BEFORE_ITS_NOUN.finditer(text):
            reads = "heilige" if match["holy"] else "destillierte"
            said = declined(reads, text, *match.span("short")) + " "
            capital = match["short"][0] == "H"
            if said == "heilige " and _HOLY_ALONE.search(
                text, max(0, match.start() - 3), match.start()
            ):
                neuter = _HOLY_THINGS.match(text, match.end("short"))
                said = "heiliges " if neuter else said
            found.append(
                ShortForm(*match.span("short"), said[0].upper() + said[1:] if capital else said)
            )
        found += (
            ShortForm(
                *match.span("short"),
                "besondere " if match["one"] else "besonderen ",
            )
            for match in _SPECIAL.finditer(text)
        )
        found += (
            ShortForm(*match.span("short"), _aged(text, match) + " ")
            for match in _OF_YEARS.finditer(text)
        )
        found += (
            ShortForm(*match.span("short"), words)
            for rules in (
                "before the list",
                "adverts before the list",
                "daily life before the list",
            )
            for match, words in _matches(rules, text)
        )
        yield from _apart(found + ancient)


# "428-348 BC": the years before an era count down, so nothing else reads their hyphen (#2826)
_ERA_RANGE = re.compile(
    r"(?<![\w.,/-])(?P<high>\d{1,4})(?P<short>-)(?P<low>\d{1,4})"
    r"\s(?:BCE?(?!\w)|B\.\s?C\.|v\.\s?Chr\.|v\.\s?u\.\s?Z\.)"
)
_VERSE_RANGE = re.compile(r"-(?=[1-9]\d{0,2}(?![\d:]|[.,/-]\d|[^\W\d_]))")


# "How-to guides -- recipes" (#3036): the voices make no pause for hyphens typed as a dash. Before
# a date ("0.5.14 -- 2024/12/16", "5 May -- 2024-12-16") a dash would be read "to", so it is a
# comma
_TYPED_DASH = re.compile(
    r"(?<=[^\W_])(?P<date>\s-{2,3})(?=\s(?:19|20)\d\d(?P<by>[-/])\d\d(?P=by)\d\d(?!\d))"
    r"|(?<=[^\W\d_])[)\]\"'\u201c\u201d\u2019.!?]?(?P<short>\s-{2,3})(?=\s[^\W_])"
    r"|(?<=\d)[)\]\"%]?(?P<number>\s-{2,3})(?=\s[^\W\d_])"
)


# "pp. 75--174" (#3039), as TeX sources and BibTeX print a range
_TYPED_RANGE = re.compile(
    r"(?<![\w,/-])(?<!\d\.)(?<!(?<!\d):)(?P<a>\d{1,5})(?P<dash>--)(?P<b>\d{1,5})(?![\w/:-]|[.,]\d)"
)
# "Social Networks 30(2):136-145" (#3039): glued to its colon the voice says a page digit by digit
_ISSUE_PAGES = re.compile(
    r"(?<![\w.])\d{1,4}\(\d{1,3}(?:[-\u2013]\d{1,3})?\)(?P<colon>:)(?P<a>\d{1,5})"
    r"(?:(?P<dash>[-\u2013])(?P<b>\d{1,5}))?(?![\w/:-]|[.,]\d)"
)


def _typed_ranges(text: str, language: str) -> Iterator[ShortForm]:
    """The ranges of pages a source prints glued or with two hyphens."""
    to = " to " if language == "en" else " bis "
    for match in (*_TYPED_RANGE.finditer(text), *_ISSUE_PAGES.finditer(text)):
        if match["dash"] and int(match["a"]) >= int(match["b"]):
            continue
        if match.re is _ISSUE_PAGES:
            yield ShortForm(*match.span("colon"), ": ")
        if match["dash"]:
            yield ShortForm(*match.span("dash"), to)


def _typed_dashes(text: str) -> Iterator[ShortForm]:
    """The dashes typed as two or three hyphens between words, as the dash they stand for."""
    for match in _TYPED_DASH.finditer(text):
        for group, words in (("date", ","), ("short", " \u2013"), ("number", " \u2013")):
            if match[group]:
                start, end = match.span(group)
                # the line break after it is a space, or the line-end hyphen rule takes it away
                broken = text[end] == "\n"
                yield ShortForm(start, end + broken, words + " " * broken)


def _hyphens_read_to(text: str, language: str) -> Iterator[ShortForm]:
    """The hyphens of a range of years before an era and of Bible verses ("John 3:16-18")."""
    words = {"en": " to ", "de": " bis "}[language]
    for match in _ERA_RANGE.finditer(text):
        if int(match["high"]) > int(match["low"]):
            yield ShortForm(*match.span("short"), words)
    if language == "en":  # the German numbers step reads "Joh 3,16-18"
        for verse in verses(text, language):
            end = verse.pairs[0][1]
            over_chapters = len(verse.pairs) == 2 and text[end : verse.pairs[1][0]] == "-"
            if over_chapters or (len(verse.pairs) == 1 and _VERSE_RANGE.match(text, end)):
                yield ShortForm(end, end + 1, words)


# "Act III, sc. ii, l. 56": beside its scene an act's numeral is a number (#2912)
_SCENE = re.compile(
    r"\bAct[ \u00a0](?P<act>[IVX]{1,5}|\d{1,2}),?[ \u00a0](?:[Ss]c\.|[Ss]cene)[ \u00a0]?"
    r"(?P<scene>[IVX]{1,5}|[ivx]{1,5}|\d{1,2})(?!\w)(?:,?[ \u00a0](?P<line>l\.)(?=[ \u00a0]?\d))?"
)


# "see p. 5", "pp. 12 ff.", "vol. ii": the voice says "pee" and "vol" (#3029). No p-value
# ("p. 05"), no "5 p. 10", and a Roman number only in small or only in capital letters
_ROMAN = r"(?:x{0,3}(?:ix|iv|v?i{1,3}|v)|x{1,3}|X{0,3}(?:IX|IV|V?I{1,3}|V)|X{1,3})"
_PAGE = re.compile(
    r"(?<![\w.])(?<!\d\s)(?P<short>(?P<word>pp?|[Pp]p|[Pp]gs?|[Vv]ols?)\.(?P<gap>\s?)"
    rf"(?:(?P<roman>{_ROMAN})(?:\s?[\u2013-]\s?(?P<last>{_ROMAN}))?(?![\w.\u2013-]*\w)|(?=[1-9]\d{{0,3}}(?!\d|\s?%|\.\d|/\d{{1,2}}/\d|\s[A-Z][a-z]+\s\d{{4}}))))"
)
_PAGE_WORDS = {
    **{"p": "page", "pp": "pages", "pg": "page", "pgs": "pages"},
    **{"vol": "volume", "vols": "volumes"},
}
_AND_ON = re.compile(r"(?:\bpp?\.\s?|\bpages?\s)\d{1,4}(?P<short>\s?ff?\.)(?!\w)")


def _pages(text: str) -> Iterator[ShortForm]:
    for match in _PAGE.finditer(text):
        word = _PAGE_WORDS[match["word"].lower()]
        if match["word"][0].isupper():
            word = word.capitalize()
        if match["roman"]:
            last = f" to {roman_value(match['last'].upper())}" if match["last"] else ""
            first = roman_value(match["roman"].upper())
            yield ShortForm(*match.span("short"), f"{word} {first}{last}")
        else:
            yield ShortForm(
                match.start(), match.end("word") + 1, word + (" " if not match["gap"] else "")
            )
    for match in _AND_ON.finditer(text):
        yield ShortForm(*match.span("short"), " and following")


def _scenes(text: str) -> Iterator[ShortForm]:
    for match in _SCENE.finditer(text):
        numerals = [part for part in ("act", "scene") if not match[part].isdecimal()]
        values = [roman_value(match[part].upper()) for part in numerals]
        if 0 in values:
            continue  # "Act IIX": a misprint stays as printed
        for part, value in zip(numerals, values, strict=True):
            yield ShortForm(*match.span(part), str(value))
        if match["line"]:
            yield ShortForm(*match.span("line"), "line")


# "£3 4s. 6d.", "12s. a week", "6d. a day": shillings and pence (#2986)
_A_TIME = r"(?=\s(?:an?|per|each|the)(?!\w))"
_SHILLINGS = re.compile(
    r"(?P<pounds>£\d[\d,]*(?P<gap>,?\s))?(?<![\w.,/])(?P<s>\d{1,2})(?P<shillings>s(?P<stop>\.)?)"
    r"(?:(?P<and>\s)(?P<d>\d{1,2})(?P<pence>d(?(stop)\.)))?(?!\w)"
)
_PENCE = re.compile(rf"(?<![\w.,/])(?P<d>\d{{1,2}})(?P<pence>d\.){_A_TIME}")
_A_RATE = re.compile(_A_TIME)


def _old_money(text: str) -> Iterator[ShortForm]:
    for match in _SHILLINGS.finditer(text):
        if not match["pounds"] and not match["d"] and not _A_RATE.match(text, match.end()):
            continue  # "12s." alone may be seconds
        if not match["stop"] and not (match["pounds"] and match["d"]):
            continue  # "2s 6d"
        if match["pounds"]:
            yield ShortForm(*match.span("gap"), ", ")
        yield ShortForm(
            *match.span("shillings"), " shilling" if match["s"] == "1" else " shillings"
        )
        if match["d"]:
            yield ShortForm(*match.span("and"), " and ")
            yield ShortForm(*match.span("pence"), " penny" if match["d"] == "1" else " pence")
    for match in _PENCE.finditer(text):
        yield ShortForm(*match.span("pence"), " penny" if match["d"] == "1" else " pence")


# "children aged 3;6 to 5;11": years and months, as studies of child language print them (#2986)
_OF_AGE = re.compile(
    r"\b(?:M|SD)?(?:[Aa]ges?|[Aa]ged|[Aa]lters?|[Cc]hild(?:ren)?|[Kk]ind(?:er|ern)?)\b[^.!?]{0,60}?\d;\d"
    r"|\d;\d{1,2}\s(?:years|Jahre|J\.)"
)
_AGE = re.compile(
    r"(?<![\w;.,])(?P<years>[1-9]|1\d)(?P<mark>;)(?P<months>\d|1[01])(?!\w|;|[.,]\d)"
    r"(?P<unit>\s(?:years|Jahren?|J\.(?!\s*\Z|\s+[A-Z])|J(?=\.))(?!\w))?"
)
# "scored 3;4 and 5;12 points": a year has twelve months
_NO_AGE = re.compile(r"\d;(?:1[2-9]|[2-9]\d)(?!\d)|\d;\d\d?\s(?:points?|Punkten?)(?!\w)")
_TO_AGE = re.compile(r"\b(?:von|bis|mit|ab|nach|unter|über|zwischen|und)\s\Z")


# the strings of a score: "2 vlns., vla., vc.", "2 Vl., Va., Vc. und Kb." (#2988)
_STRINGS: dict[str, tuple[re.Pattern[str], dict[str, str]]] = {
    "en": (
        re.compile(
            r"(?P<n>(?<![\w.,])\d\s)?(?<![\w.])(?P<short>vlns?\.?|vns?\.?|vlas?\.?|vcs?\.?|db\.?)"
            r"(?=\s*(?P<next>[,;:)&]|\Z|and\s|II?(?!\w)))"
        ),
        {
            "vl": "violin",
            "vn": "violin",
            "vln": "violin",
            "vla": "viola",
            "vc": "cello",
            "db": "double bass",
        },
    ),
    "de": (
        re.compile(
            r"(?P<n>(?<![\w.,])\d\s)?(?<![\w.])(?P<short>(?:Vln|Vl|Vla|Va|Vc|Kb)\.)"
            r"(?=\s*(?P<next>[,;:)&]|\Z|und\s|u\.\s|sowie\s|II?(?!\w)|geschrieben))"
        ),
        {
            **{"vl": "Violine", "vln": "Violine", "vla": "Viola", "va": "Viola"},
            **{"vc": "Violoncello", "kb": "Kontrabass"},
        },
    ),
}
_MORE_STRINGS = {"Violoncello": "Violoncelli", "Kontrabass": "Kontrab\u00e4sse", "Viola": "Violen"}


def _strings(text: str, language: str) -> Iterator[ShortForm]:
    """The strings where two different ones are printed: "vc." alone may be anything."""
    pattern, names = _STRINGS[language]
    found: list[tuple[re.Match[str], str]] = []
    for match in pattern.finditer(text):
        letters = match["short"].rstrip(".").lower()
        found.append((match, names.get(letters.rstrip("s")) or names["vl"]))
    if len({name for _, name in found}) < 2 and not re.search(r"\bvln\.?\sII?(?!\w)", text):
        return
    for match, name in found:
        many = (match["n"] or "1").strip() != "1"
        if many:
            name = _MORE_STRINGS.get(name, name + ("s" if language == "en" else "n"))
        # the full stop that ends the text stays; one before "I" would, with its space outside
        start, end = match.span("short")
        if (match["next"] or "").startswith("I"):
            yield ShortForm(start, match.start("next"), f"{name} ")
        else:
            yield ShortForm(start, end - (not match["next"] and text[end - 1] == "."), name)


def _ages(text: str, language: str) -> Iterator[ShortForm]:
    if ";" not in text or not _OF_AGE.search(text) or _NO_AGE.search(text):
        return
    for match in _AGE.finditer(text):
        one_year, one_month = match["years"] == "1", match["months"] == "1"
        if language == "en":
            years, months = "year" if one_year else "years", "month" if one_month else "months"
        else:
            dative = "n" if _TO_AGE.search(text, max(0, match.start() - 12), match.start()) else ""
            years = "Jahr" if one_year else f"Jahre{dative}"
            months = "Monat" if one_month else f"Monate{dative}"
        yield ShortForm(*match.span("mark"), f" {years} ")
        end = match.end("months")
        yield ShortForm(end, match.end(), f" {months}")


def short_forms(text: str, language: str) -> Iterator[ShortForm]:
    """The short forms of `text` whose surroundings make them certain, each with its full stop
    and the words read, in text order."""
    found = list(_weekdays(text, language)) if language in _DAYS else []
    if language == "en":
        found += [
            ShortForm(*match.span("short"), words)
            for rules in ("adverts en", "laboratories en", "daily life en", "tongues en", "en")
            for match, words in _matches(rules, text)
        ]
        found += [
            ShortForm(
                *match.span("short"),
                "concentrated"
                if match["word"] == "conc" and _CONCENTRATED.match(text, match.end())
                else words[match["word"]],
            )
            for pattern, words in _AFTER_ARTICLE_EN
            for match in pattern.finditer(text)
        ]
        found += [
            ShortForm(*match.span("short"), _BORN[match["short"][0]])
            for match in _LIFE.finditer(text)
            if text.rfind("(", max(0, match.start() - 80), match.start() + 1) >= 0
        ]
        found += [
            ShortForm(*match.span("short"), _BORN[match["short"][0]])
            for pattern in (_WAS_BORN, _AND_DIED)
            for match in pattern.finditer(text)
        ]
        found += _scenes(text)
        found += _pages(text)
        found += _old_money(text)
        found += [ShortForm(*match.span("stop"), "") for match in _unit_stop().finditer(text)]
        for match in _ARTICLE.finditer(text):
            words = "articles " if "s" in match[0] else "article "
            capital = match[0][0].isupper()
            found.append(ShortForm(*match.span("short"), words.capitalize() if capital else words))
    if language in ("en", "de"):
        found += _spaced_ratios(text, language)
        found += _ages(text, language)
        found += _strings(text, language)
        found += _settled_units(text, language)
        found += _hyphens_read_to(text, language)
        found += [ShortForm(*form) for form in laboratories.of_a_field(text, language)]
        found += [ShortForm(*form) for form in stitches.stitches(text, language)]
        found += [ShortForm(*form) for form in notices.sides(text, language)]
        found += [ShortForm(*form) for form in typed_minus(plain_letters(text))]
        if language == "de":
            found += [ShortForm(*form) for form in adverts.inches_in_german(text)]
        found += _typed_dashes(text)
        found += _typed_ranges(text, language)
        for match in _SECTIONS.finditer(text):
            starts = _SENTENCE_START.search(text[max(0, match.start() - 2) : match.start()])
            words = "Paragrafen " if language == "de" else "Sections " if starts else "sections "
            found.append(ShortForm(*match.span("short"), words))
    if language == "de":
        # "am Fr. Danach": the day, no person
        read = {at for form in found for at in range(form.start, form.end)}
        found += [
            ShortForm(*match.span("short"), words)
            for rules in (
                "adverts de",
                *(("homes",) if adverts.lets_a_home(text) else ()),
                "laboratories de",
                "daily life de",
                "tongues de",
                "de",
            )
            for match, words in _matches(rules, text)
            if read.isdisjoint(range(*match.span()))
        ]
        found += [
            ShortForm(*match.span(), _BOOK[match[0]])
            for match in _EXTENT.finditer(text)
            if not _NO_COUNT.search(text, max(0, match.start() - 40), match.start())
        ]
        found += [
            ShortForm(*match.span("short"), _BOOK[match["short"]])
            for match in _EXTENT_AFTER_ROMAN.finditer(text)
        ]
        found += [
            ShortForm(
                m.start("short"),
                m.end(),
                declined("abh\u00e4ngige", text, m.start(), m.end() - 1) + " ",
            )
            for m in _DEPENDING.finditer(text)
        ]
        found += [
            ShortForm(
                m.start(), m.end(), declined("ges\u00e4ttigte", text, m.start(), m.end() - 1) + " "
            )
            for m in _SATURATED.finditer(text)
        ]
        found += [
            ShortForm(
                m.start(), m.end(), declined("medizinische", text, m.start(), m.end() - 1) + " "
            )
            for m in _MEDICAL.finditer(text)
        ]
        found += [
            ShortForm(pair.start() + day.start(), pair.start() + day.end(), _ON_DAYS[day[0]])
            for pair in _SMALL_DAYS.finditer(text)
            for day in re.finditer(r"(?:mo|di|mi|do|fr|sa|so)\.", pair[0])
        ]
        found += [
            ShortForm(*match.span(), f"{_ON_DAYS[match['first']]} bis {_ON_DAYS[match['last']]}")
            for match in _FROM_DAY_TO_DAY.finditer(text)
        ]
        found += [
            ShortForm(*match.span("day"), _ON_DAYS[match["day"]])
            for match in _BUT_ON_A_DAY.finditer(text)
        ]
        found += _bynames(text)
        found += [ShortForm(*m.span(), "im Sinne der") for m in _IN_THE_SENSE.finditer(text)]
    yield from _apart(found)


@cache
def _unit_stop() -> re.Pattern[str]:
    """The full stop of a unit after a number, before a word that goes on with the sentence.
    A single letter may name a part of a figure ("Fig. 3 h. the")."""
    listed = units("en")
    forms = {
        form
        for unit in (listed.units if listed else ())
        for form in unit.printed
        if form.replace("-", "").isalpha() and len(form) > 1 and not unit.per_only
    }
    names = "|".join(sorted(forms, key=len, reverse=True))
    names += r"|sq\.?\s(?:ft|yds?|mi|in|km|cm)|cu\.?\s(?:ft|yds?|in)"
    # ... before a comma, and before any noun after a hyphen: "10-yr. Treasuries" (#2941);
    # before a bracket that ends inside the sentence, and in a rate: "850 mm/yr. in" (#2954)
    return re.compile(
        rf"(?:(?:(?<=\d)[\s-]?|(?<=\d/))(?:{names})(?=\.(?:\)?\s[a-z]|[,;]"
        r"|\s\((?:[a-z][^()]{0,60}|(?:IQR|SD|SE|CI|95)[^()]{0,60})\)(?:[.,;]|\s[a-z])"
        # ... and before the same length or weight in another unit: "30 mi. (48 km)" (#3044)
        r"|\s\((?:about\s|approx\.\s|ca?\.\s|~)?\d[\d.,]*\s?[a-z\u00b0][^()]{0,20}\)))"
        rf"|(?<=[A-Za-z\u00b2\u00b3]/)(?:{names}|dec|[smhd])(?=\.\s[a-z])"
        r"|(?<=\d)\s?(?:[br]pm|kts?)(?=\.\s[a-z])"
        r"|(?<=\d)\sm(?=\.\s(?:long|wide|high|tall|deep|thick|away|across|above|below)\b)"
        rf"|(?<=\d)-(?:{names})(?=\.\s[A-Z][a-z]))(?P<stop>\.)"
    )


@cache
def _day(language: str) -> re.Pattern[str]:
    names = "|".join(sorted(_DAYS[language], key=len, reverse=True))
    return re.compile(rf"(?<![\w.])(?P<day>{names})(?P<stop>\.)?(?!\w)")


@cache
def _join(language: str) -> re.Pattern[str]:
    """What stands between two weekdays of a list or a range."""
    date = rf"(?:,?\s{_DATE[language]})?"
    return re.compile(
        rf"(?P<dash>\s?[-\u2013\u2014]\s?)|{date}(?:,?\s(?:{_AND[language]})\s|,\s|\s?[/&]\s?)"
    )


def _runs(slashes: Sequence[int]) -> list[list[int]]:
    """The slashes of each list of days: two or three characters apart ("Di/Mi/Fr")."""
    runs: list[list[int]] = []
    for at in slashes:
        if runs and at - runs[-1][-1] <= 4:
            runs[-1].append(at)
        else:
            runs.append([at])
    return runs


def _weekdays(text: str, language: str) -> Iterator[ShortForm]:
    names, join = _DAYS[language], _join(language)
    days = list(_day(language).finditer(text))
    together: set[int] = set()
    slashes: list[int] = []
    for first, second in pairwise(days):
        between = join.fullmatch(text, first.end(), second.start())
        if between is None:
            continue
        dash = between["dash"] is not None
        slash = between[0] == "/"  # "Mon/Wed/Fri" (#3024)
        # "Do, so" and "Sat and Sun" may be words: two full stops, a dash or a slash make days
        if not (dash or slash or (first["stop"] and second["stop"])):
            continue
        if slash and language == "de":
            slashes.append(first.end())
        together |= {first.start(), second.start()}
        if dash:
            yield ShortForm(first.end(), second.start(), _TO[language])
    # the slashes step reads "Mo/Do", and in German no list of three so short: "Di/Mi/Fr"
    for chain in _runs(slashes):
        if len(chain) > 1:
            yield from (ShortForm(at, at + 1, ", ") for at in chain[:-1])
            yield ShortForm(chain[-1], chain[-1] + 1, " und ")
    if together:  # "Mo-Fr um 7 Uhr, Sa u. So": the text names days already (#2786)
        for first, second in pairwise(days):
            between = text[first.end() : second.start()]
            if between in (" u. ", " und ", " and ", " & ", "/"):
                together |= {first.start(), second.start()}
    for match in days:
        alone = match["stop"] and (
            _BEFORE[language].search(text, max(0, match.start() - 12), match.start())
            or _DATE_AFTER[language].match(text, match.end())
        )
        hours = _OPEN[language].match(text, match.end())
        if hours and match["day"] == "So" and not _AFTER_HOURS.match(text, hours.end()):
            hours = None  # "So 10\u201312 h schlief er"
        # "9am-5pm" is read after any word, by a rule of its own
        if hours and language == "en" and text[hours.start("dash") - 1] != "m":
            yield ShortForm(*hours.span("dash"), " to ")
        if match.start() in together or alone or hours:
            yield ShortForm(*match.span(), names[match["day"]])
