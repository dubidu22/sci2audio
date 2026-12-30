"""Short forms of astronomy, laboratories, particle physics and excavations (#3056): "RA 05h 34m",
"a 1\u2033 slit", "\u00b1 0.5 (stat.)", "1.0 equiv"; German "in abs. THF", "28 d unter Wasser",
"Pbn.". Each is read only where the words or numbers beside it settle it: "fb" is femtobarns only
in a sentence of cross sections, and "d." a depth only after a diameter."""

from __future__ import annotations

import re
from collections.abc import Iterator

Rule = tuple[re.Pattern[str], str]

_FREE = r"(?<![\w./-])"
_ERROR = r"[\u00b1+\u2212\u2013-]\s?\d+(?:[.,]\d+)?\s?(?:\w+\s)?\("
# words of the sky: alone, "slit", "aperture" and "resolution" may be a workshop's or a screen's
_SKY = re.compile(
    r"\b(?:[Ss]eeing(?=[ \u00a0](?:of|was|is|von|betrug|lag|conditions)\b)"
    r"|[Pp]arallax\w*|[Pp]roper\smotions?"
    r"|[Pp]hotomet\w+|[Ss]pectrograph\w*|[Ss]pektrograph\w*|[Aa]stronom\w+|[Gg]alax(?:y|ies)|[Gg]alaxien?"
    r"|[Qq]uasars?|FWHM|PSF|VLT|HST|ALMA|JWST|VLA|SDSS)(?!\w)"
)
_BARNS = re.compile(
    r"\b(?:[Cc]ross[\s-]sections?|[Ll]uminosit(?:y|ies)|TeV|[Ww]irkungsquerschnitte?s?"
    r"|[Ll]uminosit\u00e4t)(?!\w)"
)
_SPUN = re.compile(
    r"\b(?:spun|centrifug\w+|pellet\w*|zentrifugiert\w*|[Zz]entrifugation)(?!\w)", re.IGNORECASE
)

ENGLISH: tuple[Rule, ...] = (
    (re.compile(r"\d\s?[m\u00b5\u03bc]?g/kg\s\((?P<short>p\.\s?o\.)(?=\))"), "by mouth"),
    (
        re.compile(r"\d\s?M[\u2609\u2299]\s(?P<short>yr\u207b\u00b9|yr[-\u2212]1|/\s?yr)(?!\w)"),
        "per year",
    ),
    (re.compile(r"\d(?P<short>\s?RJ)(?!\w)"), " Jupiter radii"),
    (
        re.compile(rf"{_FREE}(?P<short>RA)(?=:?\s\d\d\s?h(?!\w)|:?\s\d\d:\d\d:\d\d)"),
        "right ascension",
    ),
    (
        re.compile(rf"{_FREE}(?P<short>Dec\.?)(?=:?\s[+\u2212-]\s?\d\d(?:\s?\u00b0|:\d\d:\d\d))"),
        "declination",
    ),
    (re.compile(r"\b[A-Z]\w?\s?=\s?[\u2212-]?\d+\.\d+\s(?P<short>mag)(?!\w)"), "magnitudes"),
    (re.compile(r"(?<![\d.])1\s(?P<short>equiv\.?)(?=\s[a-z(\[=\u00b1\d]|[,;)])"), "equivalent"),
    (
        re.compile(
            r"(?<![\d.])(?!1\s)\d+(?:\.\d+)?\s(?P<short>equiv\.?)(?=\s[a-z(\[=\u00b1\d]|[,;)])"
        ),
        "equivalents",
    ),
    (re.compile(r"\(\d+(?:\.\d+)?\s(?P<short>M)(?=\s(?:solution\s)?in\s[A-Za-z])"), "molar"),
    (re.compile(r"\b(?P<short>Anal\.)(?=\scalcd)"), "Analysis"),
    (re.compile(rf"{_ERROR}(?P<short>stat\.?)(?=\))"), "statistical"),
    (re.compile(rf"{_ERROR}(?P<short>sys[t]?\.?)(?=\))"), "systematic"),
    (re.compile(r"\d\s?%\s(?P<short>C\.\s?L\.)(?=\s[a-z(\[=\u00b1\d]|[,;)])"), "confidence level"),
    (re.compile(r"\d\s?%\s(?P<short>C\.\s?L)(?=\.(?:\s*\Z|\s[A-Z]))"), "confidence level"),
    (
        re.compile(r"\d\s?%\sof\s(?:the\s)?(?P<short>var\.)(?=\s[a-z(\[=\u00b1\d]|[,;)])"),
        "variance",
    ),
    (re.compile(r"\d\s?%\sof\s(?:the\s)?(?P<short>var)(?=\.(?:\s*\Z|\s[A-Z]))"), "variance"),
    (
        re.compile(rf"{_FREE}(?P<short>alt\.)(?=\s(?:ca\.\s)?\d[\d,.]*\s?(?:m|ft)(?!\w))"),
        "altitude",
    ),
    (
        re.compile(rf"{_FREE}(?P<short>Alt\.)(?=\s(?:ca\.\s)?\d[\d,.]*\s?(?:m|ft)(?!\w))"),
        "Altitude",
    ),
    (re.compile(r"\d\s(?P<short>psu)(?!\w)"), "practical salinity units"),
    (
        re.compile(
            r"(?:\u00f8|\u00d8|\bdiam(?:eter|\.)|\bdia\.)\s\d[\d.]*\s?(?:c?m|mm)[,;]\s"
            r"(?P<short>d\.)(?=\s\d)"
        ),
        "depth",
    ),
    (
        re.compile(
            r"\d\s(?:mg|g|kg|\u00b5g|\u03bcg)\s(?:NO|CO"
            r"|SO)[x\u2093\d\u2082]?(?P<short>/km)(?!\w)"
        ),
        " per kilometre",
    ),
)

_GAS = r"(?:NO|CO|SO)[x\u2093\d\u2082]?"
_SOLVENT = (
    r"(?:THF|DMF|DCM|EtOH|MeOH|Et2O|Ethanol|Methanol|Ether|Diethylether|Toluol|Benzol|Pyridin"
    r"|Dioxan|Alkohol|Dichlormethan|Tetrahydrofuran)"
)
_WINDS = {
    **{"NO": "Nordost", "NW": "Nordwest", "SO": "S\u00fcdost", "SW": "S\u00fcdwest"},
    **{"N": "Nord", "S": "S\u00fcd", "O": "Ost", "W": "West"},
}
_DAYS_IN = (
    r"(?:nach|unter|lang|bei|alt|sp\u00e4ter|vor|post|gelagert|bebr\u00fctet|inkubiert|kultiviert"
    r"|getrocknet|ausgeh\u00e4rtet|stehen\sgelassen)(?!\w)"
)
# after these the units step has the dative, "nach 28 Tagen"
_NO_DATIVE = "".join(
    rf"(?<!\b{word}\s)" for word in ("nach", "seit", "vor", "in", "von", "bei", "mit", "binnen")
)

GERMAN: tuple[Rule, ...] = (
    (
        re.compile(rf"{_FREE}(?P<short>RA)(?=:?\s\d\d\s?h(?!\w)|:?\s\d\d:\d\d:\d\d)"),
        "Rektaszension",
    ),
    (
        re.compile(
            rf"{_FREE}(?P<short>De[kc]\.?)(?=:?\s[+\u2212-]\s?\d\d(?:\s?\u00b0|:\d\d:\d\d))"
        ),
        "Deklination",
    ),
    (re.compile(rf"{_ERROR}(?P<short>stat\.?)(?=\))"), "statistisch"),
    (re.compile(rf"{_ERROR}(?P<short>sys[t]?\.?)(?=\))"), "systematisch"),
    (
        re.compile(rf"{_NO_DATIVE}(?<![\d.,/])(?!1\s)\d{{1,3}}\s(?P<short>d)(?=\s{_DAYS_IN})"),
        "Tage",
    ),
    (re.compile(rf"\d\s(?:mg|g|kg|\u00b5g|\u03bcg)\s{_GAS}(?P<short>/km)(?!\w)"), " pro Kilometer"),
    (re.compile(rf"\bin\s(?P<short>abs\.\s)(?={_SOLVENT}(?!\w))"), "absolutem "),
    (
        re.compile(
            r"\b\u00dcberst(?:and|\u00e4nde)\s(?:\w+\s){0,2}(?P<short>abgen\.)"
            r"(?=\s[a-z(\[=\u00b1\d]|[,;)])"
        ),
        "abgenommen",
    ),
    (
        re.compile(
            r"\b\u00dcberst(?:and|\u00e4nde)\s(?:\w+\s){0,2}(?P<short>abgen)"
            r"(?=\.(?:\s*\Z|\s[A-Z]))"
        ),
        "abgenommen",
    ),
    (re.compile(r"\bB\.\s\d[\d,]*\s?(?:c?m|mm)[,;]\s(?P<short>D\.)(?=\s\d)"), "Dicke"),
    (
        re.compile(
            r"(?:\d|\b[Dd]ie|\b[Dd]er|\b[Aa]lle)\s(?P<short>Pbn\.)(?=\s[a-z(\[=\u00b1\d]|[,;)])"
        ),
        "Probanden",
    ),
    (
        re.compile(r"(?:\d|\b[Dd]ie|\b[Dd]er|\b[Aa]lle)\s(?P<short>Pbn)(?=\.(?:\s*\Z|\s[A-Z]))"),
        "Probanden",
    ),
    (re.compile(rf"{_FREE}(?P<short>Bef\.)(?=\s\d)"), "Befund"),
    (re.compile(r"\d\s?%\s(?:der|d\.)\s(?P<short>Var\.)(?=\s[a-z(\[=\u00b1\d]|[,;)])"), "Varianz"),
    (re.compile(r"\d\s?%\s(?:der|d\.)\s(?P<short>Var)(?=\.(?:\s*\Z|\s[A-Z]))"), "Varianz"),
    (re.compile(r"\bFaktor(?:en)?\s\d[^.;]{0,20}\((?P<short>EW)(?=\s(?:=\s)?\d)"), "Eigenwert"),
    (
        re.compile(r"\d\s(?:kWh/)?m[\u00b33]\s(?P<short>i\.\s?N\.)(?=\s[a-z(\[=\u00b1\d]|[,;)])"),
        "im Normzustand",
    ),
    (
        re.compile(r"\d\s(?:kWh/)?m[\u00b33]\s(?P<short>i\.\s?N)(?=\.(?:\s*\Z|\s[A-Z]))"),
        "im Normzustand",
    ),
    (re.compile(r"\d\s(?P<short>Vbh)(?!\w)"), "Vollbenutzungsstunden"),
    (re.compile(r"(?:\A|(?<=[.;]\s))(?P<short>Th\.)(?=:\s[A-Z\u00c4\u00d6\u00dc])"), "Therapie"),
    (re.compile(r"(?<=\()(?P<short>Perg\.)(?=[,;)])"), "Pergament"),
    (re.compile(r"(?<=\()(?P<short>Pap\.)(?=,\s\d+\s(?:Bl|S|Bll)\.)"), "Papier"),
    (re.compile(r"\d\s?(?:cal|kalibriert)\s(?P<short>BC)(?!\w)"), "vor Christus"),
    (re.compile(r"\d\s?(?:cal|kalibriert)\s(?P<short>AD)(?!\w)"), "nach Christus"),
    *(
        rule
        for wind, words in _WINDS.items()
        for rule in (
            (
                re.compile(
                    rf"\bvon\s(?P<short>{wind})"
                    rf"(?=\s(?:nach|bis)\s(?:NO|NW|SO|SW|N|S|O|W)(?!\w))"
                ),
                words,
            ),
            (
                re.compile(
                    rf"\bvon\s(?:NO|NW|SO|SW|N|S|O|W)\s(?:na"
                    rf"ch|bis)\s(?P<short>{wind})(?!\w|\.\w)"
                ),
                words,
            ),
        )
    ),
)

_ARCSECONDS = re.compile(
    r"(?<![\w.,\u2032'\u00b0])(?P<n>\d+(?:[.,]\d+)?)(?P<sign>\u2033)(?!\w|-?[ \u00a0]?-?"
    r"(?:telescopes?|refractors?|reflectors?|mirrors?|eyepieces?|tubes?|pipes?|screens?|displays?"
    r"|monitors?|lens(?:es)?|Teleskope?|Refraktor|Spiegel|Okular|Rohr|Monitor|Bildschirm|Display)\b)"
)
# "a 2\u2033 slit" is "a 2 arcsecond slit"
_OF_SO_MANY = re.compile(
    r"\s(?:slits?|apertures?|beams?|fib(?:re|er)s?|pixels?|radius|resolution|field)\b"
)
_FEMTOBARNS = re.compile(
    r"(?<=[\d)])(?P<short>\s(?P<unit>[fp]b)(?P<inverse>\u207b\u00b9|-1)?)(?!\w)"
)
_SUPERNATANT = re.compile(r"\bthe\s(?P<short>sup\.?)(?=\s(?:was|were|is)(?!\w))")
_SAID = {
    "en": {"f": "femtobarn", "p": "picobarn", "inverse": "inverse ", "s": "s"},
    "de": {"f": "Femtobarn", "p": "Pikobarn", "inverse": "inverse ", "s": ""},
}


def of_a_field(text: str, language: str) -> Iterator[tuple[int, int, str]]:
    """The forms a word elsewhere in the text settles, with where they stand and what they say."""
    said = _SAID[language]
    if "\u2033" in text and _SKY.search(text):
        for match in _ARCSECONDS.finditer(text):
            one = match["n"] == "1" or _OF_SO_MANY.match(text, match.end()) is not None
            words = (
                (" arcsecond" if one else " arcseconds")
                if language == "en"
                else (" Bogensekunde" if one else " Bogensekunden")
            )
            yield *match.span("sign"), words
    if _BARNS.search(text):
        for match in _FEMTOBARNS.finditer(text):
            inverse = said["inverse"] if match["inverse"] else ""
            yield *match.span("short"), f" {inverse}{said[match['unit'][0]]}{said['s']}"
    if language == "en" and _SPUN.search(text):
        for match in _SUPERNATANT.finditer(text):
            yield *match.span("short"), "supernatant"
