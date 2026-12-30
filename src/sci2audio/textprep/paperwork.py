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


# "signed on 7/iv/1949", an insect's label "12.vii.1998" (#3118)
_ROMAN_MONTHS = (
    *(("i", "January"), ("ii", "February"), ("iii", "March"), ("iv", "April"), ("v", "May")),
    *(("vi", "June"), ("vii", "July"), ("viii", "August"), ("ix", "September"), ("x", "October")),
    *(("xi", "November"), ("xii", "December")),
)
_TROOPS = (("Inf", "Infanterie"), ("Art", "Artillerie"), ("Pz", "Panzer"), ("Kav", "Kavallerie"))
_UNITS_OF_TROOPS = (
    ("Rgt", "Regiment"),
    ("Div", "Division"),
    ("Btl", "Bataillon"),
    ("Brig", "Brigade"),
)
_PEOPLE_S = (
    ("D", "d", "ichte"),
    ("W", "w", "achstum"),
    ("Z", "z", "ahl"),
    ("E", "e", "ntwicklung"),
)
_BUILT = (("erb", "erbaut"), ("san", "saniert"), ("ren", "renoviert"), ("gegr", "gegr\u00fcndet"))
_A_YEAR = r"(?<!\d)(?:1\d|20)\d\d(?:/\d\d)?"
# short forms of a paper (#3117)
_A_WORK = (
    r"(?:Studien?|Arbeit|Buch|Artikel|Aufsatz|Untersuchung|Werk|Roman|Gedicht|Theorie|Modell|Definition|Ansatz"
    r"|Methode|Beitrag|Text|Film|Idee|Messungen|Daten|Ergebnisse)"
)
_KEPT_AT = (
    r"\b(?:lag|liegt|lagen|liegen|gelagert|ger\u00fchrt|inkubiert|gehalten|wurden?|bleibt|blieb)"
)
_CLEARLY = r"\b(?:war|waren|ist|sind|nicht|hoch|stat\.|statistisch|sehr|sich|wurden?|jeweils)\s"
_SUBJECTS = (
    *(("Soz", "Soziologie"), ("Psychol", "Psychologie"), ("P\u00e4d", "P\u00e4dagogik")),
    *(("Gesch", "Geschichte"), ("Phil", "Philosophie")),
)

ENGLISH: tuple[Rule, ...] = (
    *(
        (
            re.compile(
                rf"(?<![\w.,/])(?:0?[1-9]|[12]\d|3[01])(?P<short>(?P<sep>[./-])(?:{short}|{short.upper()})(?P=sep))"
                r"(?=(?:1[5-9]|20)\d\d(?![\w/]))"
            ),
            f" {month} ",
        )
        for short, month in _ROMAN_MONTHS
    ),
    (re.compile(rf"{_FREE}(?P<short>Rt\.?\sHon\.\s)(?=the\s|[A-Z])"), "Right Honourable "),
    (re.compile(rf"{_FREE}(?P<short>Orig\.\spub\.)(?=\s(?:in|as|by|\d))"), "Originally published"),
    (re.compile(rf"{_FREE}(?P<short>orig\.\spub\.)(?=\s(?:in|as|by|\d))"), "originally published"),
    (
        re.compile(
            r"\b(?:[Tt]he|[Tt]his|[Aa])\s(?P<short>mt\.)(?=\s(?:is|was|rises|rose|stands|lies)\s)"
        ),
        "mountain",
    ),
    (re.compile(rf"{_FREE}(?P<short>pop\.)(?=\s(?:density|growth|size)(?!\w))"), "population"),
    (re.compile(rf"{_FREE}(?P<short>Pop\.)(?=\s(?:density|growth|size)(?!\w))"), "Population"),
    (
        re.compile(r"\b(?:were|was|is|are|remained)\s(?P<short>n\.\s?s\.)(?=[,;)]|\s[a-z(])"),
        "not significant",
    ),
    (re.compile(rf"\b(?:were|was|is|are|remained)\s(?P<short>n\.\s?s){_ENDS}"), "not significant"),
    (re.compile(rf"{_FREE}(?P<short>Corresp\.)(?=\s[Aa]uthor)"), "Corresponding"),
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
    *(
        (
            re.compile(rf"{_FREE}(?P<short>{troop}\.-{unit}\.)(?=\s\d|[,;)]|\s[a-z])"),
            f"{troops}-{units}",
        )
        for troop, troops in _TROOPS
        for unit, units in _UNITS_OF_TROOPS
    ),
    *(
        (re.compile(rf"{_FREE}(?P<short>Bev\.-{capital})(?={rest})"), f"Bev\u00f6lkerungs{small}")
        for capital, small, rest in _PEOPLE_S
    ),
    *(
        (re.compile(rf"{_A_YEAR}\s(?P<short>{short}{stop}){after}"), words)
        for short, words in _BUILT
        for stop, after in (
            (r"\.", r"(?=[,;)]|\s(?:und|von|als|im|in|f\u00fcr|durch)\s)"),
            ("", _ENDS),
        )
    ),
    (
        re.compile(rf"{_FREE}(?P<short>unterz\.)(?=[,;)]|\s(?:und|wurde|am|von|in|durch)\s)"),
        "unterzeichnet",
    ),
    (re.compile(rf"{_FREE}(?P<short>unterz){_ENDS}"), "unterzeichnet"),
    (re.compile(rf"{_FREE}(?P<short>Einw\.)(?=:)"), "Einwohner"),
    (re.compile(rf"{_FREE}(?P<short>z\.\s?Vj\.)(?!\w)"), "zum Vorjahr"),
    (
        re.compile(
            r"\b[A-Z][a-z\u00e4\u00f6\u00fc\u00df]+\s[IVX]+\.\s(?P<short>v\.\s)(?=[A-Z\u00c4\u00d6\u00dc][a-z])"
        ),
        "von ",
    ),
    (re.compile(rf"{_FREE}(?P<short>Mhd\.)(?=\s[\u201e\u201a\u00bb*])"), "Mittelhochdeutsch"),
    (re.compile(rf"{_FREE}(?P<short>mhd\.)(?=\s[\u201e\u201a\u00bb*])"), "mittelhochdeutsch"),
    (
        re.compile(
            rf"\b{_A_WORK}\s(?P<short>v\.\s)(?=[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df]+)"
        ),
        "von ",
    ),
    (re.compile(rf"{_KEPT_AT}\s(?P<short>b\.)(?=\s(?:ca\.\s|etwa\s)?\d)"), "bei"),
    (
        re.compile(r"(?<![\w.])(?P<short>b(?:\.|ei)\sRT)(?=[,;.)]|\s[a-z\u00e4\u00f6\u00fc(])"),
        "bei Raumtemperatur",
    ),
    (
        re.compile(
            rf"{_CLEARLY}(?P<short>sign\.)(?!\s(?:und|u\.)\s(?:dat|bez|num))(?=[,;)]|\s[a-z\u00e4\u00f6\u00fc(])"
        ),
        "signifikant",
    ),
    (
        re.compile(
            rf"{_CLEARLY}(?P<short>sign)(?=\.(?:\s*\Z|\s(?:Der|Die|Das|Es|Im|In|Ein|Eine|Dies|Diese|Bei)\s))"
        ),
        "signifikant",
    ),
    (
        re.compile(
            r"\b(?:[Dd]ie|[Dd]er|[Dd]iese|[Ee]ine|[Kk]eine)\s(?P<short>Korr\.)(?=\s[a-z\u00e4\u00f6\u00fc(])"
        ),
        "Korrelation",
    ),
    *(
        (
            re.compile(rf"{_FREE}(?P<short>Zeitschr\.\sf(?:\.|\u00fcr)\s{short}\.)(?=\s\d|[,;)])"),
            f"Zeitschrift f\u00fcr {words}",
        )
        for short, words in _SUBJECTS
    ),
    (
        re.compile(rf"{_FREE}(?P<short>m\.\se\.\sNachw\.\sv(?:\.|on)\s)(?=[A-Z])"),
        "mit einem Nachwort von ",
    ),
    (
        re.compile(rf"{_FREE}(?P<short>m\.\se\.\sVorw\.\sv(?:\.|on)\s)(?=[A-Z])"),
        "mit einem Vorwort von ",
    ),
    (
        re.compile(rf"{_FREE}(?P<short>m\.\se\.\sEinl\.\sv(?:\.|on)\s)(?=[A-Z])"),
        "mit einer Einleitung von ",
    ),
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
