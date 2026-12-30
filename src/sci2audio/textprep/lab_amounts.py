"""Amounts of the laboratory whose short forms the unit list cannot tell: the speed of a centrifuge
(#2743), kinds of percent and an age in years (#2744), basis points and a light cycle (#2750).

"10,000 g" is a weight, unless a centrifuge ran at it: "spun at 10,000 g for 5 min" is "10,000
times g". A lone "y" is mostly a variable, so it is "years" only where an age or a time is told."""

from __future__ import annotations

import re
from collections.abc import Iterator

from sci2audio.textprep.notation import Candidate

_CENTRIFUGE = re.compile(
    r"(?i:centrifug|zentrifug|supernatant|überstand|\bpellet|\bspun\b|\bspin\b)|\bRCF\b"
)
_TIMES_G = re.compile(
    r"(?<![\w.,/])(?P<at>(?:at|bei|mit|with|@)[ \u00a0])?(?P<n>\d[\d.,]*)(?P<g>[ \u00a0]?g)"
    r"(?![\w/^\u00b7\u207a\u207b\u00b2\u00b3\u00b9-])(?![ \u00a0](?:of|\d))"
)
_SENTENCE_END = re.compile(r"(?<!\d-yr)[.!?][ \u00a0\n]+(?=[^\W\d_a-z])")
_SPEED = {
    "en": (
        re.compile(r"(?<=[\d\u00bc-\u00be\u2150-\u215e])(?P<speed>[ \u00a0]?rpm)(?!\w)"),
        "revolutions per minute",
    ),
    "de": (
        re.compile(
            r"(?<=[\d\u00bc-\u00be\u2150-\u215e])(?P<speed>[ \u00a0]?(?:rpm|U/[Mm]in))(?!\w)"
        ),
        "Umdrehungen pro Minute",
    ),
}
_KINDS = {
    "en": {"wt": "weight", "vol": "volume", "mol": "mole", "at": "atomic"},
    "de": {
        "wt": "Gewichts", "gew": "Gewichts", "vol": "Volumen", "mol": "Mol", "at": "Atom",
        "ma": "Massen", "m": "Massen",
    },
}  # fmt: skip
_PERCENT = {
    "en": re.compile(r"(?<=\d)(?P<all>[ \u00a0]?(?P<kind>wt|vol|mol|at)\.?[ \u00a0-]?%)(?!\w)"),
    "de": re.compile(
        r"(?<=\d)(?P<all>[ \u00a0]?(?P<kind>wt|[Gg]ew|[Vv]ol|[Mm]ol|[Aa]t|Ma|M)"
        r"(?:\.?-[ \u00a0]?|\.[ \u00a0]?|(?<!M)(?<!Ma))%)(?!\w)"
    ),
}
_PARTS = {
    "en": {"v": "volume", "vol": "volume", "w": "weight", "wt": "weight", "m": "mass"},
    "de": {"v": "Volumen", "vol": "Volumen", "w": "Gewicht", "wt": "Gewicht", "m": "Masse"},
}
# "(v/v)" in brackets, or after a percent or a ratio: "10% w/w", "1:1 v/v"
_SHARE = re.compile(
    r"(?:(?<=\()|(?<=%[ \u00a0])|(?<=:\d[ \u00a0]))(?P<all>(?P<a>v|vol|w|wt|m)/(?P<b>v|vol|w|wt|m))"
    r"(?![\w/])"
)
# "sales rose 0.2% m/m" is growth, "a 5% m/m solution" a share of mass (#2888)
_GROWN = re.compile(
    r"(?i:\b(?:rose|risen|rises?|rising|fell|fallen|falls?|grew|grown|grows?|growth|gain(?:ed"
    r"|s)?|climbed"
    r"|dropped|slipped|declined?|declines|up|down|cpi|ppi|gdp|inflation|sales"
    r"|prices)\b)[^.;!?]*(?:\.\d[^.;!?]*)*\Z"
)
# no bare "than" and no sign: "3x < 2y" is "3 times less than 2y" on a second run
_AGE_WORD = (
    r"(?:[Aa]ged?(?: of| range| between)?|for|after|within|over|under|every|last|past|least"
    r"|(?:older|younger|longer|more) than|about|by|median|mean|of)"
)
# "45 y/o", "a 45 y/o man" (#2776)
_YEARS_OLD = re.compile(
    r"(?<![\w.,/])(?P<a>(?<=\ba )|(?<=\ban ))?\d{1,3}"
    r"(?P<all>[ \u00a0-]?(?:y/o|y\.[ \u00a0]?o(?:\.(?=[ \u00a0][a-z]|[,;:)]))?))(?!\w)"
    r"(?P<noun>(?=[ \u00a0](?:man|woman|male|female|boy|girl|child|patient|infant)(?!\w)))?"
)
# "aged \u226565 y", printed or with the sign's words, as a second run sees it (#2816)
_AGED_BEYOND = re.compile(
    r"(?<!\w)[Aa]ged?[ \u00a0]?"
    r"(?:[<>]=?|[\u2264\u2265\u2a7d\u2a7e]|(?:greater|less) than(?: or equal to)?)"
    r"[ \u00a0]?(?P<n>\d{1,3})(?P<y>[ \u00a0]?y)(?![\w/^\u00b2\u00b3\u207a\u207b-])"
)
# "5.7 \u00d7 10\u00b3 y", printed or with the power's words: years where a time is told (#2816)
_POWER_OF_YEARS = re.compile(
    r"(?<![\w.,^])10(?:[\u2070\u00b9\u00b2\u00b3\u2074-\u2079]{1,2}|\^\d{1,2}|\^\{\d{1,2}\}"
    r"| to the power of \d{1,2})(?P<y>[ \u00a0]?y)"
    r"(?![\w/^\u00b2\u00b3\u207a\u207b-]|[ \u00a0][+=\u2212-])"
)
_A_TIME = re.compile(
    r"(?i:\b(?:half-li(?:fe|ves)|lifetimes?|ages?|old|took|takes?|lasts?|lasted|timescales?|ago"
    r"|duration|decay(?:s|ed)?|years?)\b)"
)
_YEARS = re.compile(
    # "of 3 y" in "to the power of 3 y" is no time by itself (#2816)
    rf"(?:(?<!\w)(?<!power )(?P<before>{_AGE_WORD}(?:[ \u00a0](?:was|is))?)[ \u00a0]?"
    # signs read "about", "approximately" and "is implied by": "~3.5y" (#2860)
    r"|(?P<sign>[~\u223c\u2248\u21d0])[ \u00a0]?)?"
    r"(?<![\w.,])(?:\d+(?:\.\d+)?(?P<to> ?[\u2012-\u2014-] ?"
    r"| to | and | or ))?(?P<n>\d+(?:\.\d+)?)(?P<y>[ \u00a0]?y)(?![\w/^\u00b2\u00b3\u207a\u207b-])"
    r"(?P<after> (?:old|follow|of (?:age|follow|treatment)|later|ago|earlier|duration|survival)"
    r"|(?=\Z|[.,;:)](?!\w)| (?:https?://|[(\[])"  # a bracket, or a link or citation that goes
    r"| (?:and|or|in|with|were|was|had|after|before|at|from|on|to|the|who)(?!\w)))?"
)


# "[3] [4] y" is "references 3 and 4 y", a source's number and no time (#2860)
_OF_SOURCES = re.compile(r"\breferences? (?:\d+(?:, | and | or | to ))*\Z")

# basis points where the sentence tells of interest; "bps" is also bits per second (#2750)
_POINTS = {
    "en": re.compile(r"(?<=\d)(?P<all>[ \u00a0]?bps)(?!\w)"),
    "de": re.compile(
        r"(?<=\d)(?P<all>[ \u00a0]?(?:bps|Bp)(?:\.(?=[ \u00a0][a-zäöü(\u2013]|[,;)]))?)(?!\w)"
    ),
}
_INTEREST = re.compile(
    r"(?i:\b(?:rates?|yields?|spreads?|interest|inflation|bonds?|monetary|tighten\w*|the fed|ecb"
    r"|\w*zins\w*|renditen?|geldpolitik\w*|\w*anleihen?|ezb)\b)"
)
# "raised rates by 25 bp"; a length of DNA is in base pairs (#2776)
_BP = re.compile(r"(?<=\d)(?P<all>[ \u00a0]?bp)(?!\w)")
_CHANGED_BY = re.compile(r"\bby[ \u00a0](?:\d+(?:[ \u00a0]?[\u2013-][ \u00a0]?| to | or ))?\d+\Z")
# ... "the 10-yr yield fell 12 bp to 4.05%": what moved is named before it (#3047)
_MOVED = re.compile(
    r"\b(?:yields?|rates?|spreads?)\b[^.;]{0,40}\b(?:fell|rose|up|down|gained|lost|dropped|climbed"
    r"|widened|narrowed|tightened|eased|slipped|jumped|added|shed)[ \u00a0](?:by[ \u00a0])?\d+\Z"
)
# "a 2\u00b0 antibody", "a 1\u00b0 alcohol", "3\u00b0 burns": an order, no angle (#3047)
_ORDER = re.compile(
    r"(?<![\w.,])(?P<all>(?P<n>[123])[ \u00a0]?\u00b0)"
    r"(?=(?:(?:[ \u00a0](?:and|or)[ \u00a0]|/)[123][ \u00a0]?\u00b0)?"
    r"[ \u00a0](?:(?P<burn>burns?(?!\w))|(?:antibod(?:y|ies)|Abs?"
    r"|amines?|amides?|alcohols?|carbocations?|carbons?|metabolites?|infections?|prevention"
    r"|endpoints?"
    r"|outcomes?|hyperparathyroidism|hypothyroidism)(?!\w)))"
)
_ORDERS = ("primary", "secondary", "tertiary"), ("first-degree", "second-degree", "third-degree")
# "T>C", "c.76A>T" where the block tells of variants; else "A>C" compares two letters (#3047)
_BASE_CHANGE = re.compile(r"(?<![A-Za-z>])[ACGT](?P<all>>)(?=[ACGT](?![\w>]))")
# "chr7", "chrX:1,000-2,000" (#3047)
_CHROMOSOME = re.compile(
    r"(?<!\w)(?P<chr>chr)(?:\d{1,2}|[XYM])(?!\w)"
    r"(?:(?P<at>:)(?P<start>\d(?:[\d,.]*\d)?)(?:(?P<to>[\u2013-])(?=\d))?)?"
)
_VARIANTS = re.compile(
    r"\b(?:SNPs?|SNVs?|rs\d{3,}|[cgm]\.\d+)(?![a-z])"
    r"|(?i:\b(?:variants?|\w*mutation\w*|alleles?|polymorphi\w+|substitutions?|transitions?"
    r"|transversions?|genotyp\w+|nucleotides?|varianten?|allele?n?|nukleotid\w*)\b)"
)
_GENES = re.compile(
    r"(?i:\b(?:\w*dna|rna|pcr|genes?|genom\w*|sequenc\w*|primers?|polymerase|bases?|amplicons?"
    r"|reads?|fragments?|exons?|introns?|deletions?|insertions?|mutation\w*)\b)"
)
_BITS = re.compile(r"(?i:\b(?:modem|baud|bits?|bit rate|network|bandwidth|throughput|datenrate)\b)")
_CYCLE = re.compile(
    r"(?<![\w.,:/])(?P<a>\d\d?)(?P<all>(?:[ \u00a0-]?h)?[ \u00a0]?[/:][ \u00a0]?"
    r"(?P<b>\d\d?)[ \u00a0-]?h)"
    r"(?=[ \u00a0-](?:light|dark|day|night|L[:/]D|photoperiod|cycle|hell|Hell|Licht|Tag|Dunkel"
    r"|Rhythmus|Zyklus))"
)
_AT = re.compile(r"(?<=[^\s@][ \u00a0])(?P<all>@)(?=[ \u00a0]?\d)")
_OVERNIGHT = re.compile(r"(?<=[ \u00a0(])(?P<all>o/n|O/N)(?=\Z|[.,;)]|[ \u00a0](?!ratio))")
_TIME_DE = re.compile(
    r"(?<!\w)(?:[Uu]m|[Aa]b|[Gg]egen)[ \u00a0]"
    r"(?P<all>(?P<h>[01]?\d|2[0-3])[:.](?P<m>[0-5]\d)[ \u00a0]?h)(?!\w)"
)


# "2 N HCl": the strength of an acid or a base, no force (#2753)
_NORMAL = re.compile(
    r"(?<=\d)(?P<all>[ \u00a0]N)(?=[ \u00a0](?:HCl|NaOH|KOH|LiOH|H[2\u2082]SO[4\u2084]|HNO[3\u2083]"
    r"|HClO[4\u2084]|NH[4\u2084]OH|TFA|[Aa]cetic|[Hh]ydrochloric|[Ss]ulfuric|[Nn]itric"
    r"|[Pp]erchloric"
    r"|[Ss]odium|[Pp]otassium|Salz|Schwefel|Salpeter|Essig|Natronlauge|Kalilauge))"
)
_SCANNER = r"(?:scanner|MR|magnet|Magnet|Scanner|field|system|whole|head|Feld|Tomograph|Ganzkörper)"
_TESLA = re.compile(
    rf"(?<=\d)(?:(?P<beside>[ \u00a0]?-?T)(?=[ \u00a0-]{_SCANNER})"
    r"|(?P<alone>[ \u00a0]T)(?=\Z|[.,;)](?!\w)|[ \u00a0](?!cells?|lymph|Zell|regul|help)[a-z]{2}))"
)
_MAGNET = re.compile(r"(?i:\b(?:f?MRI|MRT|MRS|NMR|magnet\w*|scanners?|tomogra\w*)\b)")
_DIAMETER = re.compile(
    r"(?<![\w])(?P<all>[\u00d8\u00f8\u2300\u2205][ \u00a0]?)"
    r"(?=\d+(?:[.,]\d+)?[ \u00a0]?(?:mm|cm|m|nm|[\u00b5\u03bc]m|km|in)(?!\w))"
)
_POINT_TIME = re.compile(
    r"(?<![\w.,])(?:1[0-2]|[1-9])(?P<all>\.)"
    r"(?=[0-5]\d[ \u00a0]?(?:[ap](?:\.m\.|m(?!\w))|[AP]M(?!\w)))"
)


# "230 V/50 Hz", "7.5 L/100 km"
_MAINS = re.compile(r"(?<=\d[ \u00a0]V)(?P<all>/(?P<n>[56]0)[ \u00a0]?Hz)(?!\w)")
_USED_UP = re.compile(
    r"(?:(?<=\d[ \u00a0][lL])|(?<=\d[ \u00a0]kWh))"
    r"(?P<all>[ \u00a0]?/[ \u00a0]?100[ \u00a0]?km)(?![\w/])"
)
# "25 \u00b0C/60% RH" (#2835)
_AT_HUMIDITY = re.compile(
    r"(?<=\u00b0C)(?P<all>[ \u00a0]?/[ \u00a0]?(?P<n>\d\d?)[ \u00a0]?%)"
    r"(?=[ \u00a0]?(?:RH|rh|r\. ?[FH]\.|rF)(?!\w))"
)
# "a rate of 10\u22123 s\u22121": a power set small in print; it falls, so it is no range, which
# "10\u221212 m" may be. A hyphen counts only before a unit that has a power itself (#2986)
_LONE_POWER = re.compile(
    r"(?<![\w.,/^:\u2013\u2212-])10(?P<all>(?:"
    r"\u2212(?P<low>[1-9])(?=[ \u00a0](?:s|min|h|d|M|mol|m|cm|g|kg|Pa|mbar|bar|Torr|S|W|J|K|N|C)"
    r"(?!\w))"
    r"|\u2212(?P<molar>[1-9]\d?)(?=[ \u00a0](?:M|mol)(?!\w))"
    r"|-(?P<hyphen>[1-9])(?=[ \u00a0](?:(?:s|min|h|d|m|cm|M|yr|a) ?[\u2212-]1(?!\d)"
    r"|mol/[Ll](?!\w)))"
    r"))"
)
# "aged at 540 \u00b0C/4 h", "a 5 V/2 A supply" (#2986)
_FOR_A_TIME = re.compile(
    r"(?<=\d[ \u00a0]\u00b0C)(?P<all>[ \u00a0]?/[ \u00a0]?(?P<n>\d+(?:[.,]\d+)?)"
    r"[ \u00a0]?(?P<unit>h|min|s))(?![\w/])"
)
# blood cells: "150 K/\u00b5L", no kelvin (#3027)
_CELLS = re.compile(r"(?<=\d)(?P<all>[ \u00a0]?(?P<many>[KkM])/(?:[\u00b5\u03bcu][lL]))(?![\w/^])")
_VOLTS_AMPERES = re.compile(
    r"(?<=\d[ \u00a0]V)(?P<all>[ \u00a0]?/[ \u00a0]?(?P<n>\d+(?:[.,]\d+)?)"
    r"[ \u00a0]?(?P<unit>m?A))(?![\w/])"
)
_A_NUMBER_OF_VOLTS = re.compile(r"(?<!\w)[Aa]n?[ \u00a0][\d.,]+[ \u00a0]V\Z")
_BESIDE = {
    "en": {
        **{"h": ("hour", "hours"), "min": ("minute", "minutes"), "s": ("second", "seconds")},
        **{"A": ("ampere", "amperes"), "mA": ("milliampere", "milliamperes")},
    },
    "de": {
        **{"h": ("Stunde", "Stunden"), "min": ("Minute", "Minuten"), "s": ("Sekunde", "Sekunden")},
        **{"A": ("Ampere", "Ampere"), "mA": ("Milliampere", "Milliampere")},
    },
}
_GAUGE = re.compile(r"(?<=\d[ \u00a0]bar)(?P<all>[ \u00a0]?\((?P<kind>[ga])\))")
# "36 GtCO2/yr", "10 GtC/yr"; of "36 Gt CO2/a", whose "Gt" is a unit, the rate alone (#2988)
_A_GAS = r"(?:CO[2\u2082]|CH[4\u2084]|N[2\u2082]O)"
_EMITTED = re.compile(
    # not glued to a ratio, "3:3tN": as printed it stays one, a second run reads it (#3098)
    r"(?<=\d)(?P<all>(?:[ \u00a0]|(?<!\d:\d)(?<!\d:\d\d))(?P<size>[kMG]?t|[GTP]g)"
    rf"(?P<what>{_A_GAS}|[CN](?![A-Za-z]))(?P<eq>[ -]?(?:eq\.?|\u00c4q\.?|e)(?!\w))?"
    r"(?P<rate>/(?:yr|a)(?![\w/])|[ \u00a0](?:yr|a)[\u2212-]1(?!\d))?)(?!\w)"
)
_GAS_RATE = re.compile(
    rf"(?<=\d)[ \u00a0](?:[kMG]?t|[GTP]g)[ \u00a0]{_A_GAS}(?:[ -]?(?:eq\.?|\u00c4q\.?|e))?"
    r"(?P<all>/(?:yr|a)(?![\w/]))"
)
_SIZES = {
    **{"t": ("tonne", "Tonne"), "kt": ("kilotonne", "Kilotonne")},
    **{"Mt": ("megatonne", "Megatonne"), "Gt": ("gigatonne", "Gigatonne")},
    **{"Gg": ("gigagram", "Gigagramm"), "Tg": ("teragram", "Teragramm")},
    **{"Pg": ("petagram", "Petagramm")},
}
_CARBON = {"C": ("carbon", "Kohlenstoff"), "N": ("nitrogen", "Stickstoff")}


def emission_at(text: str, at: int) -> bool:
    """True if a mass of a gas is read right after the number that ends at `at` ("2,5tCO2")."""
    return _EMITTED.match(text, at) is not None


def _emissions(text: str, language: str) -> Iterator[Candidate]:
    german = language == "de"
    for match in _EMITTED.finditer(text):
        size = _SIZES[match["size"]][german]
        if not _ONE.search(text, max(0, match.start() - 2), match.start()):
            size += ("" if size.endswith("gramm") else "n") if german else "s"
        gas = _CARBON.get(match["what"], (match["what"],) * 2)[german]
        said = f"{size} {gas}"
        if match["eq"]:
            said += "-\u00c4quivalente" if german else " equivalent"
        if match["rate"]:
            said += " pro Jahr" if german else " per year"
        yield _read(match, "all", said)
    for match in _GAS_RATE.finditer(text):
        yield _read(match, "all", "pro Jahr" if german else "per year")


_SQUARE = re.compile(
    r"(?<=\d)(?P<all>[ \u00a0](?P<power>sq|cu)\.?[ \u00a0](?P<unit>km|cm|m|ft|mi|in|yd))(?![\w/])"
)
_A_NUMBER = re.compile(r"(?<!\w)an?[ \u00a0][\d.,]+\Z")  # "a 5 sq m room"
_ONE = re.compile(r"(?<![\w.,/-])1\Z")
_A_THING = re.compile(r"[ \u00a0][a-z]{3}")
_SQUARES = {
    **{"m": "metres", "km": "kilometres", "cm": "centimetres"},
    **{"ft": "feet", "mi": "miles", "in": "inches", "yd": "yards"},
}


def _everyday(text: str, language: str) -> Iterator[Candidate]:
    """A mains supply, a car's consumption and English square units (#2832)."""
    german = language == "de"
    for match in _MAINS.finditer(text):
        yield _read(
            match,
            "all",
            f"{'bei' if german else 'at'} {match['n']} {'Hertz' if german else 'hertz'}",
        )
    for match in _USED_UP.finditer(text):
        yield _read(match, "all", "pro 100 Kilometer" if german else "per 100 kilometres")
    for match in _AT_HUMIDITY.finditer(text):
        yield _read(match, "all", f"bei {match['n']} Prozent" if german else f"at {match['n']}%")
    for match in _CELLS.finditer(text):
        thousand = match["many"] in "Kk"
        if german:
            words = f"{'Tausend' if thousand else 'Millionen'} pro Mikroliter"
        else:
            words = f"{'thousand' if thousand else 'million'} per microlitre"
        yield _read(match, "all", words)
    yield from _emissions(text, language)
    for match in _LONE_POWER.finditer(text):
        exponent = match["low"] or match["molar"] or match["hyphen"]
        yield _read(match, "all", f"{'hoch' if german else 'to the power of'} minus {exponent}")
    for match in (*_FOR_A_TIME.finditer(text), *_VOLTS_AMPERES.finditer(text)):
        one, many = _BESIDE["de" if german else "en"][match["unit"]]
        number = match["n"].replace(".", ",") if german else match["n"]
        whole, _, decimals = number.partition(",") if german else (number, "", "")
        said = f"{whole} Komma {' '.join(decimals)}" if decimals else number
        # "a 5 V/2 A supply"
        thing = _A_NUMBER_OF_VOLTS.search(text, max(0, match.start() - 14), match.start())
        said = f", {said} {one if number == '1' or thing else many}"
        yield Candidate(*match.span("all"), said, f'"{match["all"]}" read as "{said}"')
    for match in _GAUGE.finditer(text):
        words = ("\u00dcberdruck", "absolut") if german else ("gauge", "absolute")
        yield _read(match, "all", words[match["kind"] == "a"])
    if german:
        return
    for match in _SQUARE.finditer(text):
        unit = _SQUARES[match["unit"]]
        if _ONE.search(text, max(0, match.start() - 2), match.start()) or (
            _A_NUMBER.search(text, 0, match.start()) and _A_THING.match(text, match.end())
        ):
            unit = {"feet": "foot", "inches": "inch"}.get(unit, unit.removesuffix("s"))
        yield _read(match, "all", f"{'square' if match['power'] == 'sq' else 'cubic'} {unit}")


def _lab_words(text: str, language: str) -> Iterator[Candidate]:
    """A solution's strength, a magnet's field, a diameter and an English time with a point."""
    german = language == "de"
    for match in _NORMAL.finditer(text):
        yield _read(match, "all", "normal")
    for match in _TESLA.finditer(text):
        group = "beside" if match["beside"] else "alone"
        if group == "beside" or _told(_MAGNET, text, match):
            joint = "-" if "-" in match[group] else " "
            yield Candidate(
                *match.span(group), f"{joint}{'Tesla' if german else 'tesla'}", '"T" read'
            )
    for match in _DIAMETER.finditer(text):
        said = "Durchmesser" if german else "diameter"
        yield Candidate(*match.span(), f"{said} ", f'"{match[0].strip()}" read as "{said}"')
    if not german:
        for match in _POINT_TIME.finditer(text):
            yield Candidate(*match.span("all"), ":", "a time, no decimal")


# "a ratio of 3:2:1", no time of day (#2779)
_SHARES = re.compile(
    r"(?<![\w.:/,-])(?!\d\d?:[0-5]\d:[0-5]\d(?!\d))\d+(?::\d+){2,4}(?![\w:/^]|[.,]\d)"
)
_MIXED = re.compile(
    r"(?i:\b(?:ratios?|mixtures?|mixed|molar|proportions?|\w*verhältnis\w*|mischung\w*|gemischt|im"
    r" molverhältnis|randomi[sz]\w*|allocat\w+|assigned|splits?|zugeteilt|aufgeteilt|zuordnung"
    r"|allokation)\b|v/v|w/w)"
)
# "12 A at 230 V": a current beside its voltage; "50 rev/s"; German "(±2 d)" (#2791)
_CURRENT = {
    "en": re.compile(r"(?<=\d)(?P<all>[ \u00a0]A)(?=\s(?:at|and)\s\d[\d.,]*\s?k?V(?!\w))"),
    "de": re.compile(r"(?<=\d)(?P<all>[ \u00a0]A)(?=\s(?:bei|und)\s\d[\d.,]*\s?k?V(?!\w))"),
}
_TURNS = re.compile(r"(?<=\d)(?P<all>[ \u00a0]rev/(?P<per>s|min))(?![\w/])")
_DAYS_ABOUT = re.compile(r"±\s?(?P<n>\d{1,3})(?P<all>[ \u00a0]d)(?=\))")
_MEGATONNES = re.compile(
    r"(?<=\d)(?P<all>[ \u00a0]Mt)"
    r"(?=[ \u00a0](?:CO|C(?!\w)|of|carbon|oil|coal|methane|Kohle|Öl|Methan))"
)

# how much a collider has measured: "139 fb\u207b\u00b9" (#2958)
_LUMINOSITY = re.compile(
    r"(?<=\d)(?P<all>[ \u00a0](?P<many>[afpn])b(?:\u207b\u00b9|\^?[-\u2212]1))(?![\w^\u00b7])"
)
_BARNS = {"a": "atto", "f": "femto", "p": "pico", "n": "nano"}


# distances in space (#2785); "AU" is also a unit of absorbance
_LIGHT_YEARS = re.compile(r"(?<=\d)(?P<all>[ \u00a0](?P<many>[kMG]?)ly)(?![\w/^\u00b2\u00b3])")
_MANY = {"": "", "k": "thousand ", "M": "million ", "G": "billion "}
_PER_TIME = {"s": "second", "min": "minute"}
_SUN_DISTANCE = {
    "en": re.compile(r"(?<=\d)(?P<all>[ \u00a0]AU)(?![\w/^])"),
    "de": re.compile(r"(?<=\d)(?P<all>[ \u00a0]AE)(?![\w/^])"),
}
_SPACE = re.compile(
    r"(?i:\b(?:\w*planet\w*|orbit\w*|stars?|sun|solar|comets?|asteroids?|earth|jupiter|\w*disks?"
    r"|kreist|umlauf\w*|\w*bahn|sterne?n?|sonne|\w*systems?|kometen?|erde|umkreis\w*)\b)"
)


def _amounts_told(text: str, language: str) -> Iterator[Candidate]:
    """What only the words around it tell: shares and megatonnes (#2779)."""
    german = language == "de"
    for match in _SHARES.finditer(text):
        if _told(_MIXED, text, match):
            for colon in re.finditer(":", match[0]):
                at = match.start() + colon.start()
                yield Candidate(at, at + 1, " zu " if german else " to ", f'"{match[0]}": shares')
    for match in () if german else _LIGHT_YEARS.finditer(text):
        yield _read(match, "all", f"{_MANY[match['many']]}light years")
    for match in _SUN_DISTANCE[language].finditer(text):
        if _told(_SPACE, text, match):
            yield _read(match, "all", "Astronomische Einheiten" if german else "astronomical units")
    for match in _CURRENT[language].finditer(text):
        yield _read(match, "all", "Ampere" if german else "amperes")
    for match in () if german else _TURNS.finditer(text):
        yield _read(match, "all", f"revolutions per {_PER_TIME[match['per']]}")
    for match in _LUMINOSITY.finditer(text):
        barn = _BARNS[match["many"]]
        inverse = f"inverse {barn.capitalize()}barn" if german else f"inverse {barn}barns"
        yield _read(match, "all", inverse)
    for match in _DAYS_ABOUT.finditer(text) if german else ():
        yield _read(match, "all", "Tag" if match["n"] == "1" else "Tage")
    for match in _MEGATONNES.finditer(text):
        yield _read(match, "all", "Megatonnen" if german else "megatonnes")


# how often and by which way a dose is given (#2757); the capitals without full stops only
# right after a dose, where "BID" and "QD" are no names
_UNIT_OF_DOSE = (
    r"(?:(?:mg|g|mL|ml|L|IU|U|[\u00b5\u03bcm]g)(?:/(?:kg|m\u00b2|m2|day|d|h)){0,2}"
    r"|units?|tablets?|tabs?\.)"
)
_OFTEN = {"q.d.": "once daily", "b.i.d.": "twice daily", "t.i.d.": "three times daily"}
_OFTEN |= {"q.i.d.": "four times daily"}
_OFTEN |= {"b.i.w.": "twice a week", "t.i.w.": "three times a week"}  # #3024
_OFTEN |= {"q.o.d.": "every other day", "q.a.m.": "every morning", "q.p.m.": "every evening"}
_OFTEN |= {"q.h.s.": "at bedtime"}
_ROUTES = {"i.v.": "intravenous", "i.m.": "intramuscular", "s.c.": "subcutaneous"}
_ROUTES |= {"i.p.": "intraperitoneal", "i.t.": "intrathecal"}
_DOTTED = "|".join(re.escape(form) for form in (*_OFTEN, *_ROUTES, "p.o."))
_DOSING = re.compile(rf"(?<![\w.])(?P<all>{_DOTTED})(?!\w)")
_DOSING_CAPITALS = re.compile(
    rf"(?<=\d)[ \u00a0]?{_UNIT_OF_DOSE}[ \u00a0](?P<all>BID|TID|QID|QD|bid|tid|qid|qd)(?!\w)"
)
# "q8h" (#2776), "q3w", "q6wk" (#3024)
_EVERY = re.compile(r"(?<![\w.])(?P<all>q(?P<n>[2-9]|[1-9]\d)(?P<unit>h|d|wk?))(?!\w)")
_DOSE_BEFORE = re.compile(rf"\d[ \u00a0]?{_UNIT_OF_DOSE}(?:[ \u00a0][\w.]+)?[ \u00a0]\Z")
_GIVEN = re.compile(
    r"[ \u00a0](?:injections?|infusions?|administration|bolus|doses?|dosing|route|treatment"
    r"|therapy|fluids?|antibiotics?|catheters?|access|line)(?!\w)"
)
# "was given i.v.", "was injected s.c. or i.m." (#2962)
_GIVEN_BEFORE = re.compile(
    r"(?<!\w)(?:given|administered|injected|infused|delivered|applied)[ \u00a0]"
    r"(?:[\w.,]+[ \u00a0]){0,4}\Z"
)
_STOPS = re.compile(r"\Z|[ \u00a0](?!(?:BID|TID|QID|QD)\b)[A-Z]")
_TWO_VALUES = re.compile(
    r"(?<![\w.,/])(?P<a>\d+)/(?P<b>\d+)[ \u00a0](?P<unit>ms|V|mg|kHz|MHz|Hz)"
    r"(?![\w/\u00b2\u207b^]|[ \u00b7]\w[\u207b^])"
)
_VALUES = {"ms": ("milliseconds", "Millisekunden"), "V": ("volts", "Volt")}
_VALUES |= {"mg": ("milligrams", "Milligramm"), "Hz": ("hertz", "Hertz")}
_VALUES |= {"kHz": ("kilohertz", "Kilohertz"), "MHz": ("megahertz", "Megahertz")}


def _doses(text: str, language: str) -> Iterator[Candidate]:
    """English words for how a dose is given, and the unit after two values with a slash."""
    german = language == "de"
    for match in _TWO_VALUES.finditer(text):
        if int(match["a"]) > int(match["b"]):  # "1/2 mg" is a fraction
            said = _VALUES[match["unit"]][german]
            yield Candidate(*match.span("unit"), said, f'"{match["unit"]}" read as "{said}"')
    if german:
        return
    for match in _EVERY.finditer(text):
        said = f"every {match['n']} { {'h': 'hours', 'd': 'days'}.get(match['unit'], 'weeks') }"
        yield Candidate(*match.span("all"), said, f'"{match["all"]}" read as "{said}"')
    for match in _DOSING_CAPITALS.finditer(text):
        yield Candidate(*match.span("all"), _OFTEN[".".join(match["all"].lower()) + "."], "a dose")
    for match in _DOSING.finditer(text):
        form, given = match["all"], _GIVEN.match(text, match.end())
        dose = _DOSE_BEFORE.search(text, max(0, match.start() - 40), match.start())
        how = _GIVEN_BEFORE.search(text, max(0, match.start() - 60), match.start())
        if form not in _OFTEN and dose is None and given is None and how is None:
            continue
        said = _OFTEN.get(form) or (
            ("oral" if given else "by mouth")
            if form == "p.o."
            else _ROUTES[form] + ("" if given else "ly")
        )
        end = match.end() - (_STOPS.match(text, match.end()) is not None)
        yield Candidate(match.start(), end, said, f'"{form}" read as "{said}"')


# the panels of a figure: "Figs. 2A-C and 3d-f", "panels A-C", no chain "3a-b-c" (#2761)
_PANELS = re.compile(
    r"(?<!\w)(?:(?:[Ff]igs?\.|[Ff]igures?|[Tt]ables?|Abb\.|Abbildung(?:en)?|Tab\.|Tabellen?)"
    r"[ \u00a0]S?\d+(?:[A-Za-z]|[ \u00a0][A-Ha-h](?=[\u2013\u2014-]))"
    r"|(?:[Pp]anels?|Teil(?:e|en)?|Bildteile?n?)[ \u00a0][A-Za-z])"
    r"(?:[\u2013\u2014-]\d*[A-Za-z]"
    r"(?![^\W\u00b2\u00b3\u00b9\u2070-\u2079]|\.\w|[\u2013\u2014-])"
    r"|(?:,|,?[ \u00a0](?:and|und|&))[ \u00a0]?"
    r"S?\d*[A-Za-z](?!\w))*"
)
_PANEL_RANGE = re.compile(
    r"(?<![A-RT-Za-z])(?P<n>\d*)(?P<a>[A-Za-z])(?P<all>[\u2013\u2014-])"
    r"(?P<m>\d*)(?P<b>[A-Za-z])(?!\w)"
)


def _panels(text: str, language: str) -> Iterator[Candidate]:
    """The dash of a range of a figure's panels, one letter to a later one of its case."""
    said = " bis " if language == "de" else " to "
    for label in _PANELS.finditer(text):
        for match in _PANEL_RANGE.finditer(text, label.start(), label.end()):
            a, b = match["a"], match["b"]
            if a < b and a.isupper() == b.isupper() and match["m"] in ("", match["n"]):
                yield Candidate(*match.span("all"), said, f'"{match[0]}": a range of panels')


# "10 a.m. to 5 p.m." and vertebrae, "L4 to L5", printed with a dash; "the C3-C4 bond" joins atoms
_CLOCK_RANGE = re.compile(
    r"(?<=[ap]\.m\.)(?P<all>[ \u00a0]?[\u2013\u2014-][ \u00a0]?)"
    r"(?=\d\d?(?::\d\d)?[ \u00a0]?[ap]\.m\.|noon|midnight)"
)
_LEVELS = re.compile(
    r"(?<![\w\u2013-])(?:C|Th?|L|S)\d\d?(?P<all>\u2013)(?:C|Th?|L|S)\d\d?"
    r"(?![\w\u2013-]|[.,]\d|[ \u00a0](?:bonds?|linkages?|Bindung))"
)


# "participants P1\u2013P7": a row of three or more, as "H1\u2013H2" are two (#3049)
_ROW = re.compile(
    r"(?<![\w\u2013-])(?P<letter>[A-BD-KM-RU-Z])(?P<a>\d{1,3})(?P<all>\u2013)"
    r"(?P=letter)(?P<b>\d{1,3})"
    r"(?![\w\u2013-]|[.,]\d|[ \u00a0](?:bonds?|linkages?|Bindung))"
)
# "37 \u00b0C/5% CO\u2082" in an incubator (#3049)
_IN_A_GAS = re.compile(
    r"(?:(?<=\d[ \u00a0]\u00b0C)|(?<=\d\u00b0C))(?P<all>[ \u00a0]?/[ \u00a0]?)"
    r"(?P<n>\d+(?:[.,]\d+)?)"
    r"(?P<percent>[ \u00a0]?%)(?=[ \u00a0](?:CO|O|N)[2\u2082](?!\w))"
)


def _levels(text: str, language: str) -> Iterator[Candidate]:
    said = " bis " if language == "de" else " to "
    for match in _ROW.finditer(text):
        if int(match["b"]) - int(match["a"]) >= 2:
            yield Candidate(*match.span("all"), said, "a range")
    for match in _IN_A_GAS.finditer(text):
        if language == "de":  # no step reads "5 %" right after "/"
            whole, _, broken = match["n"].partition(",")
            percent = f" und {whole}{' Komma ' + ' '.join(broken) if broken else ''} Prozent"
            yield Candidate(*match.span(), percent, f'"{match[0]}" read as "{percent.strip()}"')
        else:
            yield Candidate(*match.span("all"), " and ", f'"{match["all"]}" read as "and"')
    for pattern in (_LEVELS, _CLOCK_RANGE) if language == "en" else (_LEVELS,):
        for match in pattern.finditer(text):
            yield Candidate(*match.span("all"), said, "a range")


def _short_forms(text: str, language: str) -> Iterator[Candidate]:
    """Basis points, a light cycle, "@" before a number, "o/n" and a German time with "h"."""
    german = language == "de"
    for match in _POINTS[language].finditer(text):
        if _told(_INTEREST, text, match) and not _told(_BITS, text, match):
            yield _read(match, "all", "Basispunkte" if german else "basis points")
    for match in () if german else _BP.finditer(text):
        by = _CHANGED_BY.search(text, max(0, match.start() - 24), match.start())
        moved = _MOVED.search(text, max(0, match.start() - 80), match.start())
        moved = moved and not _GENES.search(moved.group())
        told = by and _told(_INTEREST, text, match) and not _told(_GENES, text, match)
        if moved or told:
            yield _read(match, "all", "basis points")
    for match in () if german else _ORDER.finditer(text):
        said = _ORDERS[match["burn"] is not None][int(match["n"]) - 1]
        yield Candidate(*match.span("all"), said, f'"{match["all"]}" read as "{said}"')
    for match in _base_changes(text):
        said = "zu" if german else "to"
        yield Candidate(*match.span("all"), f" {said} ", f'">" read as "{said}"')
    for match in _CHROMOSOME.finditer(text):
        name = "Chromosom" if german else "chromosome"
        yield Candidate(*match.span("chr"), f"{name} ", f'"chr" read as "{name}"')
        if match["at"] and german and "." in match["start"]:
            place = match["start"].replace(".", "")  # no step reads "1.000" right after ":"
            said, span = f", {place}", (match.start("at"), match.end("start"))
            yield Candidate(*span, said, f'":{match["start"]}" read as "{said}"')
        elif match["at"]:
            yield Candidate(*match.span("at"), ", ", '":" before a place read as a pause')
        if match["to"]:
            said = "bis" if german else "to"
            yield Candidate(*match.span("to"), f" {said} ", f'"{match["to"]}" read as "{said}"')
    for match in _CYCLE.finditer(text):
        if int(match["a"]) + int(match["b"]) == 24:
            said = f"zu {match['b']} Stunden" if german else f"to {match['b']} hour"
            yield _read(match, "all", said)
    for match in _AT.finditer(text):
        said = "bei" if german else "at"
        after = "" if text[match.end()].isspace() else " "
        yield Candidate(*match.span(), said + after, f'"@" read as "{said}"')
    if german:
        for match in _TIME_DE.finditer(text):
            minutes = f" {int(match['m'])}" if int(match["m"]) else ""
            said = f"{int(match['h'])} Uhr{minutes}"
            yield Candidate(*match.span("all"), said, f'"{match["all"]}" read as "{said}"')
        return
    for match in _OVERNIGHT.finditer(text):
        yield Candidate(*match.span(), "overnight", f'"{match[0]}" read as "overnight"')


# "the wt.% of carbon", with no number before it (#2939)
_PERCENT_OF = re.compile(r"\b[Tt]he\s(?P<all>(?P<kind>wt|vol|mol|at)\.?\s?%)(?!\w)")


def lab_amounts(text: str, language: str) -> Iterator[Candidate]:
    """The amounts of this module in `text`; `language` is "en" or "de"."""
    for match in _TIMES_G.finditer(text):
        n = int(re.sub(r"\D", "", re.sub(r"[.,]\d{1,2}\Z", "", match["n"])) or 0)
        if (n >= 1000 or (n >= 50 and match["at"])) and _told(_CENTRIFUGE, text, match):
            yield _read(match, "g", "times g" if language == "en" else "mal g")
    pattern, words = _SPEED[language]
    for match in pattern.finditer(text):
        yield _read(match, "speed", words)
    for match in _PERCENT[language].finditer(text):
        kind = _KINDS[language][match["kind"].lower()]
        yield _read(match, "all", f"{kind} percent" if language == "en" else f"{kind}prozent")
    for match in _PERCENT_OF.finditer(text) if language == "en" else ():
        said = f"{_KINDS['en'][match['kind']]} percent"
        yield Candidate(*match.span("all"), said, f'"{match["all"]}" read as "{said}"')
    names, per = _PARTS[language], "per" if language == "en" else "pro"
    for match in _SHARE.finditer(text):
        said = f"{names[match['a']]} {per} {names[match['b']]}"
        if language == "en" and match["all"] == "m/m":
            before = text[max(0, match.start() - 60) : match.start()]
            if _GROWN.search(before):
                said = "month over month"
        yield Candidate(*match.span("all"), said, f'"{match["all"]}" read as "{said}"')
    yield from _short_forms(text, language)
    yield from _lab_words(text, language)
    yield from _everyday(text, language)
    yield from _doses(text, language)
    yield from _amounts_told(text, language)
    yield from _panels(text, language)
    yield from _levels(text, language)
    if language != "en":
        return
    for match in _YEARS_OLD.finditer(text):
        before_noun = match["noun"] is not None or match["a"] is not None
        said = "-year-old" if before_noun else " years old"
        yield Candidate(
            *match.span("all"), said, f'"{match["all"].strip(" -")}" read as "{said.strip(" -")}"'
        )
    yield from years_told(text)


def years_told(text: str) -> Iterator[Candidate]:
    """Each lone "y" that is years, where the text tells an age or a time."""
    read = set()  # "aged ≥65 y old" is told twice, and read once
    for match in _AGED_BEYOND.finditer(text):
        read.add(match.start("y"))
        yield _read(match, "y", "years")
    for match in _POWER_OF_YEARS.finditer(text):
        if _told(_A_TIME, text, match):
            read.add(match.start("y"))
            yield _read(match, "y", "years")
    for match in _YEARS.finditer(text):
        if match.start("y") in read or _OF_SOURCES.search(text[: match.start("n")][-64:]):
            continue
        # "for 5 y", "5 y old", "18 to 65 y"; not "5 y + 3", nor "for 5 y values"
        told = match["before"] or match["sign"] or match["to"]
        if match["after"] or (match["after"] is not None and told):
            yield _read(match, "y", "year" if match["n"] == "1" else "years")


def _base_changes(text: str) -> Iterator[re.Match[str]]:
    """The exchanged bases in the sentences that tell of variants, each sentence asked once."""
    start = 0
    for stop in (*(end.end() for end in _SENTENCE_END.finditer(text)), len(text)):
        if _BASE_CHANGE.search(text, start, stop) and _VARIANTS.search(text, start, stop):
            yield from _BASE_CHANGE.finditer(text, start, stop)
        start = stop


def _told(pattern: re.Pattern[str], text: str, match: re.Match[str]) -> bool:
    """True if the sentence around `match` holds the pattern's words."""
    ends = [end.end() for end in _SENTENCE_END.finditer(text)]
    start = max((end for end in ends if end <= match.start()), default=0)
    stop = min((end for end in ends if end > match.end()), default=len(text))
    return pattern.search(text, start, stop) is not None


def _read(match: re.Match[str], group: str, said: str) -> Candidate:
    return Candidate(*match.span(group), f" {said}", f'"{match[group].strip()}" read as "{said}"')
