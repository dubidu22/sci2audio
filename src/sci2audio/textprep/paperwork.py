"""Short forms of forms, letters and small ads (#3113): "Offer exp. 12/31", "Qty.: 3",
"your ltr. of May 3"; German "Geb.-Dat.: 3.4.1980", "Mit frdl. Gr\u00fc\u00dfen", "100 g enth. 5 g
Fett". Each is read only where the word or number beside it settles it."""

from __future__ import annotations

import re
from collections.abc import Iterator

Rule = tuple[re.Pattern[str], str]

_FREE = r"(?<![\w./-])"
_ENDS = r"(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc\[]))"
_MONEY = r"(?=\s?[$\u00a3\u20ac]\d)"


def _labels(*pairs: tuple[str, str]) -> Iterator[Rule]:
    """What stands before the colon of a line in a form: "Qty.:", "Staatsangeh.:"."""
    for short, words in pairs:
        yield re.compile(rf"{_FREE}(?P<short>{short})(?=:)"), words


ENGLISH: tuple[Rule, ...] = (
    (
        re.compile(
            r"\b(?:[Oo]ffer|[Cc]oupon|[Vv]oucher|[Dd]eal|[Cc]ode|[Cc]ard|[Ll]icen[cs]e|[Pp]olicy)\s"
            r"(?P<short>exp\.)(?=:?\s(?:on\s)?(?:\d|[A-Z][a-z]{2}))"
        ),
        "expires",
    ),
    (
        re.compile(rf"{_FREE}(?P<short>Avail\.)(?=\s(?:now|from|immediately|\d|[A-Z][a-z]{{2}}))"),
        "Available",
    ),
    (
        re.compile(rf"{_FREE}(?P<short>avail\.)(?=\s(?:now|from|immediately|\d|[A-Z][a-z]{{2}}))"),
        "available",
    ),
    (re.compile(rf"\b(?:incl(?:\.|uding|udes)?|plus|\+)\s(?P<short>utils){_ENDS}"), "utilities"),
    (
        re.compile(r"\b(?:incl(?:\.|uding|udes)?|plus|\+)\s(?P<short>utils\.)(?=[,;)]|\s[a-z(])"),
        "utilities",
    ),
    (re.compile(r"(?<![\w.])(?P<short>btwn\.?)(?=\s(?:\d|the\s|[A-Z]))"), "between"),
    *_labels(("Qty\\.?", "Quantity"), ("Amt\\.?", "Amount"), ("Descr?\\.", "Description")),
    (re.compile(rf"{_FREE}(?P<short>Reg\.){_MONEY}"), "Regular"),
    (re.compile(rf"{_FREE}(?P<short>Reg\.\s)(?=No\.?\s\d)"), "Registration "),
    (
        re.compile(
            rf"{_FREE}(?P<short>Min\.)(?=\s(?:order|purchase|stay|deposit|age|spend|bid)(?!\w))"
        ),
        "Minimum",
    ),
    (re.compile(rf"\bper\s(?P<short>cust){_ENDS}"), "customer"),
    (re.compile(r"\bper\s(?P<short>cust\.)(?=[,;)]|\s[a-z(])"), "customer"),
    (re.compile(rf"{_FREE}(?P<short>chs\.)(?=\s\d)"), "chapters"),
    (re.compile(rf"{_FREE}(?P<short>Chs\.)(?=\s\d)"), "Chapters"),
    (
        re.compile(
            rf"{_FREE}(?P<short>Elev\.)(?=:?\s\d[\d,.]*\s?(?:ft|feet|m|metres|meters)(?!\w))"
        ),
        "Elevation",
    ),
    (
        re.compile(
            rf"{_FREE}(?P<short>elev\.)(?=:?\s\d[\d,.]*\s?(?:ft|feet|m|metres|meters)(?!\w))"
        ),
        "elevation",
    ),
    (re.compile(rf"{_FREE}(?P<short>Pop\.)(?=:?\s\d{{1,3}}(?:,\d{{3}})+)"), "Population"),
    (re.compile(rf"{_FREE}(?P<short>pop\.)(?=:?\s\d{{1,3}}(?:,\d{{3}})+)"), "population"),
    (re.compile(r"\((?:1[5-9]|20)\d\d\s(?P<short>est\.)(?=\))"), "estimate"),
    (
        re.compile(
            rf"{_FREE}(?P<short>Est\.)(?=\s(?:delivery|arrival|cost|value|time|price|completion|population)(?!\w))"
        ),
        "Estimated",
    ),
    (re.compile(rf"{_FREE}(?P<short>Ht\.)(?=:?\s\d)"), "Height"),
    (re.compile(rf"{_FREE}(?P<short>Wt\.)(?=:?\s\d)"), "Weight"),
    (
        re.compile(
            r"\b(?:[Tt]he|[Aa]|[Oo]ur|[Yy]our|[Nn]ext|[Tt]his)\s(?P<short>mtg\.)(?=\s[a-z@])"
        ),
        "meeting",
    ),
    (
        re.compile(rf"\b(?:[Tt]he|[Aa]|[Oo]ur|[Yy]our|[Nn]ext|[Tt]his)\s(?P<short>mtg){_ENDS}"),
        "meeting",
    ),
    *(
        (re.compile(rf"\b(?:is|on|until|by|from|to)\s(?P<short>{day})(?=\s(?:@|at\s)\s?\d)"), words)
        for day, words in (
            *(("Mon\\.", "Monday"), ("Tues?\\.", "Tuesday"), ("Wed\\.", "Wednesday")),
            *(("Thu(?:rs?)?\\.", "Thursday"), ("Fri\\.", "Friday"), ("Sat\\.", "Saturday")),
        )
    ),
    (
        re.compile(
            rf"{_FREE}(?P<short>Asst\.\s)(?=(?:Mgr|Manager|Dir|Director|Prof|Professor|Sec|Secretary|Coach|Editor|Ed\.))"
        ),
        "Assistant ",
    ),
    (
        re.compile(
            r"\b(?:Asst\.|Assistant|General|Gen\.|Sales|Product|Project|Office|Store|Branch)\s(?P<short>Mgr\.)(?=[,;:)]|\s)"
        ),
        "Manager",
    ),
    (
        re.compile(rf"{_FREE}(?P<short>Mktg\.\s)(?=(?:Dept|Department|Mgr|Manager|Dir|Director))"),
        "Marketing ",
    ),
    (re.compile(rf"\b(?:Mktg\.|Marketing)\s(?P<short>Dept){_ENDS}"), "Department"),
    (
        re.compile(
            r"\b(?:[Yy]our|[Mm]y|[Oo]ur|[Tt]he)\s(?P<short>ltr\.)(?=\s(?:of|dated|to|from)(?!\w))"
        ),
        "letter",
    ),
)

GERMAN: tuple[Rule, ...] = (
    *_labels(
        *(("Geb\\.[ -]?Dat\\.", "Geburtsdatum"), ("Verw\\.[ -]?[Zz]weck", "Verwendungszweck")),
        *(("Fam\\.[ -]?[Ss]tand", "Familienstand"), ("Staatsangeh\\.", "Staatsangeh\u00f6rigkeit")),
        *(("Betr\\.", "Betreff"), ("Anl\\.", "Anlagen")),
    ),
    (re.compile(r"\bFam\.[ -]?[Ss]tand:\s(?P<short>verh\.)(?=,)"), "verheiratet"),
    (re.compile(rf"\bFam\.[ -]?[Ss]tand:\s(?P<short>verh){_ENDS}"), "verheiratet"),
    (re.compile(rf"\bverh\.,\s(?!1\s)\d\s(?P<short>Kd){_ENDS}"), "Kinder"),
    (re.compile(r"\bverh\.,\s(?!1\s)\d\s(?P<short>Kd\.)(?=[,;)]|\s[a-z])"), "Kinder"),
    (re.compile(rf"{_FREE}(?P<short>Mitgl\.-?Nr\.)(?=:?\s\d)"), "Mitgliedsnummer"),
    (re.compile(r"\d\s?(?:g|ml|Gramm|Milliliter)\s(?P<short>enth\.)(?=:?\s\d)"), "enthalten"),
    (
        re.compile(r"\b(?:Portion|St\u00fcck|Riegel|Tablette|Kapsel)\s(?P<short>enth\.)(?=:?\s\d)"),
        "enth\u00e4lt",
    ),
    (re.compile(r"\d\s?(?:g|Gramm)\s(?P<short>KH)(?!\w)"), "Kohlenhydrate"),
    (
        re.compile(
            r"\b(?:Bad|WC|K\u00fc\.|K\u00fcche|EBK|Zi\.|Zimmer)(?:,\s|\sund\s|\su\.\s|\s\+\s)(?P<short>Blk\.)(?=[,;)]|\s[a-z])"
        ),
        "Balkon",
    ),
    (
        re.compile(
            rf"\b(?:Bad|WC|K\u00fc\.|K\u00fcche|EBK|Zi\.|Zimmer)(?:,\s|\sund\s|\su\.\s|\s\+\s)(?P<short>Blk){_ENDS}"
        ),
        "Balkon",
    ),
    (re.compile(r"(?<![\w.-])(?P<short>Sa\.)(?=\s(?:u\.\sSo\.\s)?n\.\s?V\.)"), "Samstag"),
    (
        re.compile(
            rf"(?:\bSa\.|\bSo\.|\bUhr,?|\bTermine?|\bBesichtigung|\bSamstag)\s(?P<short>n\.\s?V){_ENDS}"
        ),
        "nach Vereinbarung",
    ),
    (
        re.compile(
            r"(?:\bSa\.|\bSo\.|\bUhr,?|\bTermine?|\bBesichtigung|\bSamstag)\s(?P<short>n\.\s?V\.)(?=[,;)]|\s[a-z])"
        ),
        "nach Vereinbarung",
    ),
    (
        re.compile(
            rf"{_FREE}(?P<short>Ausg\.\s)(?=(?:Nord|S\u00fcd|Ost|West|links|rechts|[A-Z]\b))"
        ),
        "Ausgang ",
    ),
    (re.compile(rf"\b(?:dann|gleich|Stra\u00dfe|Ampel)\s(?P<short>re){_ENDS}"), "rechts"),
    (re.compile(rf"\b(?:dann|gleich|Stra\u00dfe|Ampel)\s(?P<short>li){_ENDS}"), "links"),
    (re.compile(rf"{_FREE}(?P<short>Postf\.)(?=\s\d)"), "Postfach"),
    (
        re.compile(
            r"\b(?:Ihr|Ihrem|Unser|Unserem|unser|unserem|Das|das|Mein|mein)\s(?P<short>Schr\.)(?=\s(?:v\.|vom|an)(?!\w))"
        ),
        "Schreiben",
    ),
    (re.compile(r"\b[Mm]it\s(?P<short>frdl\.\s)(?=Gr)"), "freundlichen "),
    (
        re.compile(r"Gr\u00fc\u00dfen,?\s(?P<short>i\.\s?A\.\s)(?=[A-Z\u00c4\u00d6\u00dc])"),
        "im Auftrag ",
    ),
    (re.compile(rf"{_FREE}(?P<short>Lief\.)(?=\s(?:frei\s|ab\s|bis\s|in\s\d))"), "Lieferung"),
    (
        re.compile(
            rf"{_FREE}(?P<short>Fb\.)(?=:?\s(?:blau|rot|gr\u00fcn|gelb|schwarz|wei\u00df|grau|braun|beige|rosa|orange|lila|t\u00fcrkis))"
        ),
        "Farbe",
    ),
)
