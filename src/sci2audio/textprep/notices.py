"""Short forms of recipes, notices and orders (#3123): "2 hrs./overnight", "Exp. date", "LxWxH";
German "Mit S. u. Pf. abschm.", "Geb. C", "10 St. p. P.", "(BxHxT)"."""

from __future__ import annotations

import re
from collections.abc import Iterator

Rule = tuple[re.Pattern[str], str]

_FREE = r"(?<![\w./-])"
_ENDS = r"(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc\[]))"
_GOES_ON = r"(?=[,;:)]|\s[a-z\u00e4\u00f6\u00fc(\d])"


def _words(*pairs: tuple[str, str]) -> Iterator[Rule]:
    """Each short form with its stop where the sentence goes on, without it where one ends."""
    for short, words in pairs:
        yield re.compile(rf"{_FREE}(?P<short>{short}\.){_GOES_ON}"), words
        yield re.compile(rf"{_FREE}(?P<short>{short}){_ENDS}"), words


def _labels(*pairs: tuple[str, str]) -> Iterator[Rule]:
    for short, words in pairs:
        yield re.compile(rf"{_FREE}(?P<short>{short}\.)(?=:)"), words


ENGLISH: tuple[Rule, ...] = (
    (re.compile(r"\d(?P<short>[\"\u2033]\s?dia\.)(?=[,;)]|\s[a-z])"), " inches in diameter"),
    (
        re.compile(r"\d\s?(?:cm|mm|in\.|inch(?:es)?)\s(?P<short>dia\.)(?=[,;)]|\s[a-z])"),
        "in diameter",
    ),
    (re.compile(r"\d\s?(?P<short>hrs?\.?/)(?=overnight(?!\w))"), "hours or "),
    (re.compile(r"\bhours?(?P<short>/)(?=overnight(?!\w))"), " or "),
    (re.compile(rf"{_FREE}(?P<short>[Mm]ed\.)(?=-(?:low|high)(?!\w))"), "medium"),
    (re.compile(rf"{_FREE}(?P<short>S\s?&\s?P)(?=\sto\staste(?!\w))"), "salt and pepper"),
    (re.compile(r"\b[Ss]eason(?:ed)?\swith\s(?P<short>S\s?&\s?P)(?!\w)"), "salt and pepper"),
    (re.compile(rf"{_FREE}(?P<short>Pls\.?\s)(?=[A-Za-z])"), "Please "),
    (re.compile(rf"{_FREE}(?P<short>pls\.?)(?=\s[a-z])"), "please"),
    (re.compile(rf"{_FREE}(?P<short>S[Zz]\.)(?=\s(?:\d|(?:X{{0,3}}[SL]|M)(?!\w)))"), "Size"),
    (re.compile(rf"{_FREE}(?P<short>sz\.)(?=\s(?:\d|(?:X{{0,3}}[SL]|M)(?!\w)))"), "size"),
    (re.compile(rf"{_FREE}(?P<short>Approx\.\s[Dd]ims?\.)(?=:)"), "Approximate dimensions"),
    (re.compile(rf"{_FREE}(?P<short>Dims?\.)(?=:|\s\d)"), "Dimensions"),
    (re.compile(rf"{_FREE}(?P<short>purch\.)(?=\sof\s)"), "purchase"),
    (re.compile(rf"{_FREE}(?P<short>Exp\.)(?=\sdate(?!\w))"), "Expiration"),
    (re.compile(rf"{_FREE}(?P<short>exp\.)(?=\sdate(?!\w))"), "expiration"),
    (re.compile(rf"{_FREE}(?P<short>Req['\u2019]d\.?)(?=:)"), "Required"),
    (
        re.compile(r"\b(?:yrs?\.?|years?['\u2019]?)\s(?P<short>exp\.)(?=[,;)]|\s(?:in|with|as)\s)"),
        "experience",
    ),
    (re.compile(rf"\b(?:yrs?\.?|years?['\u2019]?)\s(?P<short>exp){_ENDS}"), "experience"),
    (re.compile(rf"\b[A-Z]\w*\s(?P<short>Dept){_ENDS}"), "Department"),
    (
        re.compile(r"\b[A-Z]\w*\s(?P<short>Dept\.)(?=[,;)]|\s(?:is|was|has|will|at|in|and|for)\s)"),
        "Department",
    ),
)

_KITCHEN = (
    *(
        ("abschm", "abschmecken"),
        ("verqu", "verquirlen"),
        ("anbr", "anbraten"),
        ("aufk", "aufkochen"),
    ),
    *(("hinzuf", "hinzuf\u00fcgen"), ("goldbr", "goldbraun"), ("Hackfl", "Hackfleisch")),
)
_OFFICE = (
    *(
        ("Pers\\.-Abt", "Personalabteilung"),
        ("Versandk", "Versandkosten"),
        ("R\u00fcckm", "R\u00fcckmeldung"),
    ),
    ("Mindestbest", "Mindestbestellung"),
)
_TOWNS = (
    ("Bln", "Berlin"),
    ("Hbg", "Hamburg"),
    ("Mchn", "M\u00fcnchen"),
    ("Ffm", "Frankfurt am Main"),
)

GERMAN: tuple[Rule, ...] = (
    *_words(*_KITCHEN, *_OFFICE),
    *_labels(
        *(
            ("Vorb", "Vorbereitung"),
            ("Vorauss", "Voraussetzung"),
            ("Anz", "Anzahl"),
            ("Gew", "Gewicht"),
        ),
    ),
    (
        re.compile(
            r"[a-z\u00e4\u00f6\u00fc\u00df]\s(?P<short>m\.)"
            r"(?=\s(?:\d+|\u00bd|etwas|wenig)\s?(?:[TE]L|k?g|m?l|Pr\.|Prisen?|Salz|Wasser|Zucker|\u00d6l|Butter)(?!\w))"
        ),
        "mit",
    ),
    (
        re.compile(r"\d\s?[cm]?m\s(?P<short>[\u00d8\u00f8\u2205])(?=[,;.)]|\s[a-z]|\Z)"),
        "Durchmesser",
    ),
    (
        re.compile(rf"{_FREE}(?P<short>S\.\s?(?:u\.|und)\s?Pf\.)(?=[,;)]|\s[a-z])"),
        "Salz und Pfeffer",
    ),
    (re.compile(rf"{_FREE}(?P<short>S\.\s?(?:u\.|und)\s?Pf){_ENDS}"), "Salz und Pfeffer"),
    (re.compile(r"\b(?:Hackfl\.|Hackfleisch|Hack)\s\((?P<short>gem\.)(?=\))"), "gemischt"),
    (re.compile(r"\b(?:[Jj]e|[Pp]ro)\s(?P<short>Port\.)(?!\w)"), "Portion"),
    # "Zi. 204, Geb. C"; "Geb. M\u00fcller" is a name at birth
    (
        re.compile(rf"{_FREE}(?P<short>Geb\.\s)(?=[A-Z](?:[,;)]|\s\d|\.(?:\s|\Z)|\s*\Z))"),
        "Geb\u00e4ude ",
    ),
    *(
        (re.compile(rf"(?<!\d)\d{{5}}\s(?P<short>{short}{stop}){after}"), town)
        for short, town in _TOWNS
        for stop, after in ((r"\.", _GOES_ON), ("", _ENDS))
    ),
    (re.compile(r"\d\s(?P<short>St\.)(?=\s(?:p\.\s?P|pro\sPerson|je\s))"), "St\u00fcck"),
    (re.compile(r"%\s(?P<short>Rab\.)(?=[,;)]|\s[a-z])"), "Rabatt"),
    (re.compile(rf"%\s(?P<short>Rab){_ENDS}"), "Rabatt"),
    (re.compile(rf"{_FREE}(?P<short>Haltb\.)(?=\sbis\s)"), "Haltbar"),
    (re.compile(rf"{_FREE}(?P<short>haltb\.)(?=\sbis\s)"), "haltbar"),
    (re.compile(r"\d\+?\s(?P<short>J\.\sErf\.)(?=[,;)]|\s[a-z])"), "Jahre Erfahrung"),
    (re.compile(rf"\d\+?\s(?P<short>J\.\sErf){_ENDS}"), "Jahre Erfahrung"),
)

_SIDES = {
    "en": {"L": "length", "W": "width", "H": "height", "D": "depth"},
    "de": {"L": "L\u00e4nge", "B": "Breite", "H": "H\u00f6he", "T": "Tiefe"},
}
_BY = {"en": " by ", "de": " mal "}
_NAMED_SIDES = re.compile(
    r"(?<![\w./-])(?P<short>[LWBHDT](?:\s?[x\u00d7]\s?[LWBHDT]){1,2})(?![\w./-])"
)


def sides(text: str, language: str) -> Iterator[tuple[int, int, str]]:
    """The names of a thing's sides, "(LxWxH)" and "(B x H x T)"."""
    named = _SIDES[language]
    for match in _NAMED_SIDES.finditer(text):
        letters = re.findall(r"[A-Z]", match["short"])
        if len(letters) == 2 and " " in match["short"]:
            continue  # "an L x W matrix"
        if len(set(letters)) == len(letters) and all(letter in named for letter in letters):
            yield *match.span("short"), _BY[language].join(named[letter] for letter in letters)
