"""German quantities shortened with a full stop (#3067): "2 Pfd. Mehl", "mit 2 Pkt. Vorsprung",
"5 Thlr. und 10 Gr.", "20 Fr. Eintritt", "4 J. Erfahrung".

The full stop goes where the sentence goes on: before a small letter, a number or the thing
that is counted, and not before a word that opens a sentence."""

from __future__ import annotations

import re
from collections.abc import Iterator

from sci2audio.textprep.notation import Candidate

# "nach 30 J. Krieg", "2 Pfd. Mehl": a noun where no new sentence starts
_OPENERS = (
    r"Der|Die|Das|Dem|Den|Des|Er|Sie|Es|Wir|Ich|Man|Dann|Danach|Dort|Da|Dabei|Damit|Hier"
    r"|In|Im|Am|An|Auf|Ein|Eine|Einen|Einem|Einer|Auch|Doch|Und|Aber|Als|Nach|Von|Vom|Mit|F\u00fcr|Bei"
    r"|Beim|Seit|Sein|Seine|Ihr|Ihre|Diese[rsnm]?|Alle|Wenn|Weil|So|Nun|Heute|Sp\u00e4ter|Zu|Zum|Zur|Um"
    r"|Bis|Ab|Aus|Unter|\u00dcber|Vor|Zwischen|W\u00e4hrend|Dieses|Jede[rsnm]?|Beide|Nur|Kein\w*|Insgesamt"
)
FILLED = (
    rf"\s(?!(?:{_OPENERS})(?!\w))[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df]+"
    r"(?!\w|\s(?:ist|sind|war|waren|wurden?|haben|hatten?)(?!\w))"
)
_GOES_ON = rf"(?=\s*[,;:)\]]|\s+[(\u2013a-z\u00e4\u00f6\u00fc\u00df\d]|{FILLED})"
# years spent: "5 J. Haft", "4 J. Berufserfahrung", where a joule is none
YEARS_SPENT = re.compile(
    r"J\.(?=\s(?:\w*[Ee]rfahrung|\w*[Hh]aft|Gef\u00e4ngnis|Zuchthaus|\w*[Gg]arantie|\w*[Ll]aufzeit"
    r"|Bew\u00e4hrung|\w*[Pp]raxis|\w*[Aa]usbildung|Lehre|Lehrzeit|Ehe|Studium|\w*[Dd]ienst|Pause"
    r"|\w*[Ff]reiheitsstrafe|\w*[Bb]eobachtung|Follow-up|\w*[Kk]rieg|Wartezeit|Lebenserwartung"
    r"|Abstand|Unterschied|Differenz|Mitgliedschaft|Aufenthalt|Alter|Therapie)(?!\w))"
)

# short form: one, more than one, more than one in the dative
_COUNTED = {
    "Pfd": ("Pfund", "Pfund", "Pfund"),
    "Mtr": ("Meter", "Meter", "Metern"),
    "Ltr": ("Liter", "Liter", "Litern"),
    "Ztr": ("Zentner", "Zentner", "Zentnern"),
    "Kg": ("Kilogramm", "Kilogramm", "Kilogramm"),
    "Mk": ("Mark", "Mark", "Mark"),
    "Thlr": ("Taler", "Taler", "Talern"),
    "Rthlr": ("Reichstaler", "Reichstaler", "Reichstalern"),
    "Dtzd": ("Dutzend", "Dutzend", "Dutzend"),
    "Pkt": ("Punkt", "Punkte", "Punkten"),
    "Tbl": ("Tablette", "Tabletten", "Tabletten"),
    "Tabl": ("Tablette", "Tabletten", "Tabletten"),
    "EL": ("Essl\u00f6ffel", "Essl\u00f6ffel", "Essl\u00f6ffeln"),
    "TL": ("Teel\u00f6ffel", "Teel\u00f6ffel", "Teel\u00f6ffeln"),
}
# these mean something else without the thing they count: "20 Fl." may be florins, "Bl." a page
_COUNTED_BEFORE_A_THING = {
    "Fl": ("Flasche", "Flaschen", "Flaschen"),
    "Ds": ("Dose", "Dosen", "Dosen"),
    "Bl": ("Blatt", "Blatt", "Blatt"),
    "Be": ("Becher", "Becher", "Bechern"),
    "Gl": ("Glas", "Gl\u00e4ser", "Gl\u00e4sern"),
    "Rl": ("Rolle", "Rollen", "Rollen"),
    "Sch": ("Scheibe", "Scheiben", "Scheiben"),
    "Tg": ("Tag", "Tage", "Tagen"),
    "Mt": ("Monat", "Monate", "Monaten"),
}
_N = (
    r"(?<![\w.,/])(?P<n>(?:\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)(?:\s?[/\u2013-]\s?\d+)?\s?[\u00bc-\u00be]?"
    r"|[\u00bc-\u00be])\s?"
)
_SHORT = re.compile(rf"{_N}(?P<short>(?P<word>{'|'.join(_COUNTED)})\.)(?!\w|[-/\u2013])")
_SHORT_BEFORE_A_THING = re.compile(
    rf"{_N}(?P<short>(?P<word>{'|'.join(_COUNTED_BEFORE_A_THING)})\.)(?={FILLED})"
)
_ON = re.compile(_GOES_ON)
# "Er wiegt 80 Kg. Peter wiegt": the wrong letters of "kg" mostly end a sentence
_ON_IN_SMALL = re.compile(r"\s*[,;:)\]]|\s+[(\u2013a-z\u00e4\u00f6\u00fc\u00df\d]")
_ONE = re.compile(r"1|1/\d+|[\u00bc-\u00be]")
_DATIVE = re.compile(
    r"\b(?:mit|von|nach|bei|seit|vor|aus|zu|ab|in)\s(?:(?:etwa|rund|ca\.|je|fast|\u00fcber|nur)\s)?\Z",
    re.IGNORECASE,
)
# "5 Thlr. und 10 Gr.", "3 Mk. 50 Pf."
_SMALL_COIN = re.compile(
    r"\b(?P<coin>R?[Tt]h?lr\.|Taler[n]?|Mk\.|Mark|M\.),?\s(?:und\s|u\.\s)?\d{1,2}\s?"
    r"(?P<short>(?P<word>Gr|Sgr|Pf|Pfg)\.)(?!\w)"
)
_COIN_WORDS = {"Gr": "Groschen", "Sgr": "Silbergroschen", "Pf": "Pfennig", "Pfg": "Pfennig"}
# Swiss francs, where money is told; "um 12 Fr. Meier" is a woman's name, "Mo. 8, Fr. 9" a day
_MONEY = (
    r"(?:[Kk]ostet\w*|[Zz]ahlt?\w*|[Bb]ezahl\w*|[Vv]erdien\w*|[Pp]reis\w*|[Bb]etr[a\u00e4]g\w*"
    r"|[Bb]u(?:ss|\u00df)en?|[Ll]ohn|[Gg]eb\u00fchr\w*|[Ee]intritt|[Mm]iete|[Ww]ert|[Kk]osten|[Ff]\u00fcr"
    r"|[Ss]chuldet\w*|[Ss]pende\w*|[Gg]ewinn\w*|[Kk]redit|[Ss]teuer\w*|\u00e0|je|pro)"
)
_MONEY_BEFORE = re.compile(rf"(?<!\w){_MONEY}(?:\s[\w.]+){{0,3}}\s\Z")
_MONEY_AFTER = (
    r"\s(?:Eintritt|Bu(?:ss|\u00df)e|Miete|Lohn|Geb\u00fchr|Trinkgeld|Gewinn|Verlust|Schulden|Rabatt"
    r"|Umsatz|Steuern?|Strafe|Zuschlag|Pfand|Depot|Kosten|Spesen)(?!\w)"
)
_FRANCS = re.compile(
    r"(?<![\w.,:])(?P<n>\d+(?:['\u2019]\d{3})*(?:[.,]\d\d)?)\s(?P<short>Fr\.)"
    rf"(?:(?={_MONEY_AFTER})|(?P<open>(?=\s+[(\u2013a-z\u00e4\u00f6\u00fc]|\s*[,;:)]|\s*\Z"
    rf"|\s(?:{_OPENERS})(?!\w))))"
)
_WEEKDAY = re.compile(r"(?<!\w)(?:Mo|Di|Mi|Do|Sa|So)\.?(?!\w)")
_FRANCS_BEFORE = re.compile(
    r"(?<!\w)(?P<all>Fr\.\s?(?P<whole>\d{1,3}(?:['\u2019]\d{3})*|\d+)"
    r"(?:\.(?P<cents>\d\d)|(?P<none>\.[\u2013\u2014-]+)))(?![\w\u2013:]|[.,]\d|\sUhr|-\d)"
)


def quantities_de(text: str) -> Iterator[tuple[int, int, str]]:
    """The shortened quantities of `text`, with the full stop where the sentence goes on."""
    for pattern, table in (
        (_SHORT, _COUNTED),
        (_SHORT_BEFORE_A_THING, _COUNTED_BEFORE_A_THING),
    ):
        for match in pattern.finditer(text):
            one, many, dative = table[match["word"]]
            words = many
            if _ONE.fullmatch(match["n"].strip()):
                words = one
            elif _DATIVE.search(text, max(0, match.start() - 24), match.start()):
                words = dative
            yield _whole(text, match, words)
    for match in _SMALL_COIN.finditer(text):
        yield _whole(text, match, _COIN_WORDS[match["word"]])
    for match in _FRANCS.finditer(text):
        before = text[max(0, match.start() - 60) : match.start()]
        told = _MONEY_BEFORE.search(before) or re.search(r"[.,]\d\d\Z", match["n"])
        if (match["open"] is None or told) and not _WEEKDAY.search(before):
            yield _whole(text, match, "Franken")


def _whole(text: str, match: re.Match[str], words: str) -> tuple[int, int, str]:
    start, end = match.span("short")
    if (_ON_IN_SMALL if match["short"] == "Kg." else _ON).match(text, end) is None:
        return start, end - 1, words
    # with its space: a stop before a capital letter is kept otherwise
    apart = text[end : end + 1].isspace()
    return start, end + apart, words + " " * apart


def francs_before(text: str) -> Iterator[Candidate]:
    """ "Fr. 3.50" and "Fr. 20.\u2013" where money is told, as such a price is said."""
    for match in _FRANCS_BEFORE.finditer(text):
        before = text[max(0, match.start() - 60) : match.start()]
        if match["none"] or _MONEY_BEFORE.search(before):
            cents = match["cents"]
            whole = re.sub(r"\D", "", match["whole"])
            said = f"{'ein' if whole == '1' else whole} Franken"
            if cents and cents != "00":
                said += f" {int(cents)}"
            yield Candidate(*match.span("all"), said, f'"{match["all"]}" read as "{said}"')
