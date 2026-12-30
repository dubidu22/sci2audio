"""Short forms of word histories, grammars, rocks, philosophers, schools and small print (#3062):
"Goth. fadar, OE f\u00e6der", "an acc. obj.", "Upper Cret.", "KrV A51/B75", "adm. $12"; German
"ahd. fater", "ein Akk.-Obj.", "den Ob. Jura", "Eintr. 12 \u20ac". Each is read only where the
words beside it settle it."""

from __future__ import annotations

import re
from collections.abc import Iterator

from sci2audio.textprep.notation import Candidate

Rule = tuple[re.Pattern[str], str]

_GOES_ON = r"(?=\s[a-z\u00e4\u00f6\u00fc\d=<>\u2264\u2265]|[,;:)])"
_ENDS = r"(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc\[]))"
_CAPITAL = r"(?=\s[A-Z\u00c4\u00d6\u00dc])"


def _shortened(before: str, short: str, words: str, after: str = _GOES_ON) -> Iterator[Rule]:
    """A short form with its full stop inside a sentence, and without it where one ends."""
    yield re.compile(rf"{before}(?P<short>{short}\.){after}"), words
    # the space goes with it, or the stop would stay before what looks like a new sentence
    yield re.compile(rf"{before}(?P<short>{short}\.\s)(?=\()"), f"{words} "
    yield re.compile(rf"{before}(?P<short>{short}){_ENDS}"), words


# the languages a word's history names: the old ones tell of it alone, the others only in a row
_OLD = {
    "en": {
        r"PIE": "Proto-Indo-European",
        r"PGmc\.?": "Proto-Germanic",
        r"Goth\.": "Gothic",
        r"OHG": "Old High German",
        r"MHG": "Middle High German",
        r"NHG": "New High German",
        r"OFris\.": "Old Frisian",
        r"OCS": "Old Church Slavonic",
        r"Skt\.": "Sanskrit",
        r"Lith\.": "Lithuanian",
    },
    "de": {
        r"[Ii]dg\.": "indogermanisch",
        r"[Uu]rgerm\.": "urgermanisch",
        r"[Gg]erm\.": "germanisch",
        r"[Gg]ot\.": "gotisch",
        r"[Aa]hd\.": "althochdeutsch",
        r"[Mm]hd\.": "mittelhochdeutsch",
        r"[Nn]hd\.": "neuhochdeutsch",
        r"[Aa]ltnord\.": "altnordisch",
        r"[Aa]s\u00e4chs\.": "alts\u00e4chsisch",
        r"[Mm]lat\.": "mittellateinisch",
        r"[Vv]lat\.": "vulg\u00e4rlateinisch",
        r"[Aa]frz\.": "altfranz\u00f6sisch",
        r"[Aa]ind\.": "altindisch",
    },
}
_OTHER = {
    "en": {
        r"OE": "Old English",
        r"ME": "Middle English",
        r"ON": "Old Norse",
        r"OS": "Old Saxon",
        r"OFr?\.?": "Old French",
        r"Lat\.": "Latin",
        r"Gk\.": "Greek",
        r"Du\.": "Dutch",
        r"Ger\.": "German",
        r"Fr\.": "French",
        r"Eng\.": "English",
        r"Sp\.": "Spanish",
        r"It\.": "Italian",
        r"Russ\.": "Russian",
    },
    "de": {
        r"[Ll]at\.": "lateinisch",
        r"[Gg]riech\.": "griechisch",
        r"[Ee]ngl\.": "englisch",
        r"[Ff]rz\.": "franz\u00f6sisch",
        r"[Ii]tal\.": "italienisch",
        r"[Ss]pan\.": "spanisch",
        r"[Nn]dl\.": "niederl\u00e4ndisch",
        r"[Dd]t\.": "deutsch",
        r"ae\.": "altenglisch",
        r"an\.": "altnordisch",
        r"as\.": "alts\u00e4chsisch",
        r"[Rr]uss\.": "russisch",
        r"[Ll]it\.": "litauisch",
    },
}
_QUOTED = (
    r"\s?[\u2018\u201a\u201c\u201e'\"\u00bb]"
    r"[^\u2018\u2019\u201c\u201d'\"\u00ab\n]{1,40}[\u2018\u2019\u201c\u201d'\"\u00ab]"
)
_ETYMA = {
    language: re.compile(
        rf"(?<![\w.*-])(?:(?P<old>{'|'.join(_OLD[language])})"
        rf"|(?P<other>{'|'.join(_OTHER[language])}))"
        rf"\s(?P<word>\*?[^\W\d_][^\s,;:<>=()]{{0,30}})(?P<gloss>{_QUOTED})?"
    )
    for language in ("en", "de")
}
_LINK = re.compile(
    r"\s?(?:[,;<>=\u2192]|\(|and|und|from|aus|whence|cf\.|vgl\.|\)|zu|to){1,2}"
    r"(?:\s(?:and|und|from|aus|cf\.|vgl\.))?\s"
)
_SIGN_OF_A_CHANGE = re.compile(r"[<>\u2192]\s?\Z")


def cited_words(text: str, language: str) -> Iterator[tuple[int, int, str]]:
    """The languages of the words of a word's history, each with its span and its name: in a
    row of them that shows a change, a gloss, a lost form or an old language."""
    row: list[re.Match[str]] = []
    for etymon in _ETYMA[language].finditer(text):
        if row and not _LINK.fullmatch(text, row[-1].end(), etymon.start()):
            yield from _named(text, row, language)
            row = []
        row.append(etymon)
    yield from _named(text, row, language)


def _named(text: str, row: list[re.Match[str]], language: str) -> Iterator[tuple[int, int, str]]:
    if not row:
        return
    between = text[row[0].start() : row[-1].end()]
    changes = bool(_SIGN_OF_A_CHANGE.search(text, max(0, row[0].start() - 3), row[0].start()))
    sure = (
        changes
        or re.search(r"[<>\u2192]", between) is not None
        or any(etymon["word"].startswith("*") or etymon["gloss"] for etymon in row)
        or (len(row) > 1 and any(etymon["old"] for etymon in row))
    )
    if not sure:
        return
    for etymon in row:
        kind = "old" if etymon["old"] else "other"
        names = (_OLD if etymon["old"] else _OTHER)[language]
        printed = etymon[kind]
        name = next(name for form, name in names.items() if re.fullmatch(form, printed))
        if language == "de" and printed[0].isupper():
            name = name[0].upper() + name[1:]
        # with the space, or the stop of the short form would stay before a capital
        yield etymon.start(kind), etymon.end(kind) + 1, f"{name} "


_PERIOD = (
    r"(?=(?:Precambrian|Cambrian|Ordovician|Silurian|Devonian|Carboniferous|Permian|Triassic"
    r"|Jurassic|Cretaceous|Pala?eocene|Eocene|Oligocene|Miocene|Pliocene|Pleistocene)(?!\w))"
)
_ROCK = (
    r"(?:f|m|c)\.-gr\.\s|-grained\s|\b(?:Jurassic|Triassic|Cretaceous|Cambrian|Devonian|Permian"
    r"|Carboniferous|Cret\.|gr[ae]y|calc\.|red|massive|bedded)\s"
)
_CASE = (
    r"(?=\s(?:case|obj\.|object|sg\.|pl\.|sing\.|plur\.|singular|plural|form|forms|ending|noun"
    r"|pronoun|of\s(?:interest|possession|means|agent|respect))(?!\w))"
)
_AMERICAN = r"(?:\b(?:in|both|of|and|or|nor|not|to|from|between)\s|\()"

ENGLISH: tuple[Rule, ...] = (
    (
        re.compile(r"\b(?:Upper|Lower|Middle|Early|Late)\s(?P<short>Cret\.)(?=[\s,;)])"),
        "Cretaceous",
    ),
    (re.compile(rf"\bthe\s(?P<short>U\.\s){_PERIOD}"), "Upper "),
    (re.compile(rf"\bthe\s(?P<short>L\.\s){_PERIOD}"), "Lower "),
    (re.compile(rf"\bthe\s(?P<short>M\.\s){_PERIOD}"), "Middle "),
    (re.compile(r"(?<![\w.-])(?P<short>f\.-gr\.)(?=\s[a-z])"), "fine-grained"),
    (re.compile(r"(?<![\w.-])(?P<short>m\.-gr\.)(?=\s[a-z])"), "medium-grained"),
    (re.compile(r"(?<![\w.-])(?P<short>c\.-gr\.)(?=\s[a-z])"), "coarse-grained"),
    *_shortened(rf"(?:{_ROCK})", r"ss", "sandstone", r"(?=\s(?:and|with|of|or)(?!\w)|[,;)])"),
    *_shortened(
        rf"(?:{_ROCK})", r"l(?:st|s)", "limestone", r"(?=\s(?:and|with|of|or)(?!\w)|[,;)])"
    ),
    *_shortened(
        rf"(?:{_ROCK}|\b(?:ss|sst|lst|siltst)\.\sand\s)",
        r"sh",
        "shale",
        r"(?=\s(?:and|with|of|or)(?!\w)|[,;)])",
    ),
    *_shortened(rf"(?:{_ROCK}|\bgy\.\s)", r"siltst", "siltstone"),
    (re.compile(r"\b(?:the|The)\s(?P<short>Fm\.)(?=\s?[(a-z])"), "Formation"),
    *_shortened(r"\b[A-Z][a-z]{3,}\s", "Fm", "Formation"),
    (re.compile(rf"(?<![\w.])(?P<short>acc\.){_CASE}"), "accusative"),
    (re.compile(rf"(?<![\w.])(?P<short>dat\.){_CASE}"), "dative"),
    (re.compile(rf"(?<![\w.])(?P<short>gen\.){_CASE}"), "genitive"),
    (re.compile(rf"(?<![\w.])(?P<short>nom\.){_CASE}"), "nominative"),
    *_shortened(r"\b(?:acc|dat|gen|dir|indir)\.\s", r"obj", "object", r"(?=\s[a-z]|[,;:)])"),
    (re.compile(rf"{_AMERICAN}(?P<short>AmE)(?!\w)"), "American English"),
    (re.compile(rf"{_AMERICAN}(?P<short>BrE)(?!\w)"), "British English"),
    (re.compile(r"(?<!\w)(?P<short>KrV)(?=,?\s[AB]\s?[\dvxl])"), "Critique of Pure Reason"),
    (re.compile(r"(?<!\w)(?P<short>KpV)(?=,?\s[AV\d]\s?\d)"), "Critique of Practical Reason"),
    (re.compile(r"\bHegel,?\s(?P<short>PhG)(?=,?\s\u00a7?\s?\d)"), "Phenomenology of Spirit"),
    (re.compile(r"\bAristotle,?\s(?P<short>Metaph\.)(?=\s[\u0391-\u03a9\dIVX])"), "Metaphysics"),
    (re.compile(r"(?:\A|[.?!]\s)(?P<short>Q\.)(?=\s\d{1,3}[:.)]\s)"), "Question"),
    (re.compile(r"\(\d{1,3}\s(?P<short>pts\.)(?=\s?(?:each)?\))"), "points"),
    (re.compile(r"\b(?:[Tt]he|[Yy]our|[Mm]y|[Tt]his)\s(?P<short>hw\.)(?=\s[a-z])"), "homework"),
    (re.compile(r"[(;,]\s?(?P<short>adm\.)(?=\s(?:\$|\u00a3|\u20ac|free))"), "admission"),
    (re.compile(r"[$\u00a3\u20ac]\d+,\s(?P<short>srs\.)(?=\s[$\u00a3\u20ac])"), "seniors"),
    *_shortened(r"\b\d{1,3}(?:st|nd|rd|th)\s", "Cong", "Congress"),
    (
        re.compile(r"(?<![\w.])(?P<short>mp\.?|m\.\s?pt\.)(?=\s[\u2212-]?\d+(?:\.\d+)?\s?\u00b0)"),
        "melting point",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>b\.\s?p\.|bp\.?|b\.\s?pt\.)(?=\s[\u2212-]?\d+(?:\.\d+)?\s?\u00b0)"
        ),
        "boiling point",
    ),
    (
        re.compile(r"\b(?:at|by|from|until|around|before|after)\s[0-2]\d[0-5]\d(?P<short>Z)(?!\w)"),
        " Zulu",
    ),
    (re.compile(r"(?<![\w.])(?P<short>rep\.)(?=\sfrom\s(?:\*|row|rnd))"), "repeat"),
    (re.compile(r"\bin\s(?P<short>st\.\sst\.)(?=\s[a-z]|[,;])"), "stocking stitch"),
    (re.compile(r"\bfat\s\([^()]{0,30}\d\s?g\s(?P<short>sat\.)(?=[,)])"), "saturated"),
    (re.compile(r"\d\s?%\s(?P<short>DV)(?!\w)"), "of the daily value"),
    (re.compile(r"\b(?:use|with)\s(?P<short>Gr\.)(?=\s\d{1,2}(?:\.\d)?\sbolts?)"), "grade"),
)

_DECLINED = {
    "en": "(?:den|dem|des|einen|einem|eines|im|am|vom|zum|vom)",
    "e": "(?:der|das|die|ein|eine)",
}
_JURA = (
    r"(?=(?:Jura|Trias|Kreide|Perm|Devon|Karbon|Silur|Kambrium|Ordovizium|Buntsandstein"
    r"|Muschelkalk|Keuper)(?!\w))"
)
_BY = r"(?=\s(?:der|des|die|den|dem|zur|zum|\u00fcber|vom|v\.|f\u00fcr)(?!\w))"

GERMAN: tuple[Rule, ...] = (
    *(
        (re.compile(rf"\b{articles}\s(?P<short>{short}\.\s){_JURA}"), f"{word}{ending} ")
        for ending, articles in _DECLINED.items()
        for short, word in (("Ob", "Ober"), ("Unt", "Unter"), ("Mittl", "Mittler"))
    ),
    (
        re.compile(r"\b(?:[Aa]us|[Mm]it|[Vv]on|[Ii]n)\s(?P<short>feink\.\s)(?=Sandst)"),
        "feink\u00f6rnigem ",
    ),
    (
        re.compile(r"\b(?:[Aa]us|[Mm]it|[Vv]on|[Ii]n)\s(?P<short>grobk\.\s)(?=Sandst)"),
        "grobk\u00f6rnigem ",
    ),
    *_shortened(
        r"(?:k\.|k\u00f6rniger?|k\u00f6rnige[nms]|der|dem|den|aus|und|roter|Roter)\s",
        "Sandst",
        "Sandstein",
    ),
    *_shortened(
        r"(?:Sandst\.|Sandstein|Kalkst\.|der|dem|den|aus)\s(?:und\s)?", "Tonst", "Tonstein"
    ),
    *_shortened(
        r"(?:Sandst\.|Sandstein|Tonst\.|der|dem|den|aus)\s(?:und\s)?", "Kalkst", "Kalkstein"
    ),
    (re.compile(r"\b[Dd](?:ie|er)\s(?P<short>Fm\.)(?=\s?[(a-z])"), "Formation"),
    (re.compile(r"\d\s?\u00b0\s(?P<short>SO)(?!\w)"), "S\u00fcdost"),
    (re.compile(r"\d\s?\u00b0\s(?P<short>NO)(?!\w)"), "Nordost"),
    (re.compile(r"\d\s?\u00b0\s(?P<short>SW)(?!\w)"), "S\u00fcdwest"),
    (re.compile(r"\d\s?\u00b0\s(?P<short>NW)(?!\w)"), "Nordwest"),
    (re.compile(r"(?<!\w)(?P<short>Akk\.-Obj\.)(?=\s[a-z(\d=]|[,;:)])"), "Akkusativobjekt"),
    (re.compile(r"(?<!\w)(?P<short>Akk\.-Obj)(?=\.(?:\s*\Z|\s[A-Z]))"), "Akkusativobjekt"),
    (re.compile(r"(?<!\w)(?P<short>Dat\.-Obj\.)(?=\s[a-z(\d=]|[,;:)])"), "Dativobjekt"),
    (re.compile(r"(?<!\w)(?P<short>Dat\.-Obj)(?=\.(?:\s*\Z|\s[A-Z]))"), "Dativobjekt"),
    (re.compile(r"\b(?:im|den|der|mit)\s(?P<short>Akk\.)(?=\s[a-z(]|[,;:)])"), "Akkusativ"),
    (re.compile(r"\b(?:im|den|der|mit)\s(?P<short>Dat\.)(?=\s[a-z(]|[,;:)])"), "Dativ"),
    (re.compile(r"(?<!\w)(?P<short>KrV)(?=,?\s[AB]\s?[\dvxl])"), "Kritik der reinen Vernunft"),
    (re.compile(r"(?<!\w)(?P<short>KpV)(?=,?\s[AV\d]\s?\d)"), "Kritik der praktischen Vernunft"),
    (
        re.compile(r"\bHegel,?\s(?P<short>PhG)(?=,?\s\u00a7?\s?\d)"),
        "Ph\u00e4nomenologie des Geistes",
    ),
    (re.compile(r"\bAristoteles,?\s(?P<short>Metaph\.)(?=\s[\u0391-\u03a9\dIVX])"), "Metaphysik"),
    (re.compile(r"\bPlaton,?\s(?P<short>Pol\.)(?=\s\d{3}[a-e])"), "Politeia"),
    (re.compile(r"\((?:\d|1\d|[2-9]\d)\s(?P<short>P\.)(?=\))"), "Punkte"),
    (
        re.compile(
            r"\b(?:max\.|maximal|mind\.|mindestens|bis\szu|ca\."
            r"|zirka)\s\d{1,4}\s(?P<short>TN)(?!\w)"
        ),
        "Teilnehmer",
    ),
    *_shortened(r"\b(?:mit|[Dd]er|[Dd]em|[Dd]en)\s", "Notendurchschn", "Notendurchschnitt"),
    *_shortened(r"\b(?:[Dd]er|[Ee]in|[Dd]en|[Dd]em)\s", "Gesetzentw", "Gesetzentwurf"),
    *_shortened(r"\bwurden?\s[^;\n]{0,50}\s", "angen", "angenommen", r"(?=[,;)])"),
    (
        re.compile(r"(?<![\w.])(?P<short>Eintr\.)(?=\s(?:\d+(?:,\d\d)?\s?\u20ac|frei|ab\s\d))"),
        "Eintritt",
    ),
    (re.compile(r"[,;(]\s?(?P<short>Ki\.)(?=\s(?:bis|unter|ab|\d))"), "Kinder"),
    *_shortened(
        r"\b(?:t\u00e4glich|t\u00e4gl\.|sonntags|ganzj\u00e4hrig|ist|hat|Uhr)\s",
        "ge\u00f6ffn",
        "ge\u00f6ffnet",
    ),
    (
        re.compile(r"(?<!\w)(?P<short>Ausf\.)(?=\s\d{1,3}(?:[a-z])?(?:[,;)]|\s[a-z\u00fc]))"),
        "Ausfahrt",
    ),
    *_shortened(r"\b(?:[Zz]um|[Aa]m|[Vv]om|[Dd]er|[Dd]en|[Ee]in)\s", "Parkpl", "Parkplatz"),
    (re.compile(r"\((?P<short>Forts\.)(?=\))"), "Fortsetzung"),
    *_shortened(
        r"\b(?:stieg|sank|fiel|wuchs)\sder\s", "Abs", "Absatz", r"(?=\s(?:um|auf|im|in|von)\s)"
    ),
    *_shortened(r"\bihre[r]?\s", "Tochterges", "Tochtergesellschaften"),
    (
        re.compile(
            r"\bbesch\u00e4ftig(?:t|en|te|ten)\s(?:rund\s|etwa\s"
            r"|ca\.\s)?\d[\d.\u202f ]*\s(?P<short>MA)(?!\w)"
        ),
        "Mitarbeiter",
    ),
    (
        re.compile(r"(?:\A|[.;(]\s?)(?P<short>Bek\.\sd\.\s)(?=BM[A-Z][A-Za-z]*\s)"),
        "Bekanntmachung des ",
    ),
    *_shortened(r"(?<![\w.])", r"vertr\.\sd\.\sd\.\sBgm", "vertreten durch den B\u00fcrgermeister"),
    (
        re.compile(r"(?<![\w.])(?P<short>vertr\.\sd\.)(?=\s(?:den|die|das|ihren)\s)"),
        "vertreten durch",
    ),
    *_shortened(r"\bdes\s", "Gemeinder", "Gemeinderats"),
    (
        re.compile(r"\b[Nn]icht\s(?P<short>einn\.)(?=\s(?:bei|w\u00e4hrend|vor|nach|in)\s)"),
        "einnehmen",
    ),
    (
        re.compile(r"\bbei\s(?P<short>\u00dcberempfindl\.\sgg\.\s)(?=[A-Z\u00c4\u00d6\u00dc])"),
        "\u00dcberempfindlichkeit gegen ",
    ),
    (re.compile(r"\bbei\s(?P<short>\u00dcberempfindl\.)(?=\sgegen\s)"), "\u00dcberempfindlichkeit"),
    (
        re.compile(
            r"(?:\A|[.!]\s)(?P<short>Verk\.)(?=\s(?:gut|neu|sch\u00f6ne|gebr|wenig|mein|\d))"
        ),
        "Verkaufe",
    ),
    (re.compile(r"\bgut\s(?P<short>erh\.\sKinderwg\.)(?=[,;\s]|\Z)"), "erhaltenen Kinderwagen"),
    (re.compile(r"[,;]\s(?P<short>Selbstabh\.)(?=[,;)]|\s*\Z|\s[a-z])"), "Selbstabholer"),
    (re.compile(r"\b(?:gern|gerne|m\u00f6gl\.|m\u00f6glichst)\s(?P<short>m\.\s)(?=[A-Z])"), "mit "),
    (
        re.compile(r"(?<![\w.])(?P<short>dav\.\sges\.\sFetts\.)(?=\s(?:\d|<))"),
        "davon ges\u00e4ttigte Fetts\u00e4uren",
    ),
    (re.compile(r"\bZeugnis:[^\n]{0,60}(?P<short>Ma\.)(?=\s[1-6])"), "Mathematik"),
    (re.compile(r"\bZeugnis:[^\n]{0,60}(?P<short>Sp\.)(?=\s(?:[1-6]|befr|gut|sehr))"), "Sport"),
    (re.compile(r"\bZeugnis:[^\n]{0,60}(?P<short>befr)(?=\.(?:[,;]|\s*\Z))"), "befriedigend"),
    (
        re.compile(r"\b[Dd](?:er|en|em)\s(?P<short>Koeff\.)(?=\s[a-z\u00e4\u00f6\u00fc(])"),
        "Koeffizient",
    ),
    (re.compile(r"[(,;]\s?(?P<short>Standardf\.)(?=\s\d)"), "Standardfehler"),
    (re.compile(r",\s(?P<short>sign\.)(?=\sauf\sde[mr]\s)"), "signifikant"),
    (re.compile(r"(?<![\w.])(?P<short>Pflanzabst\.)(?=\s(?:\d|ca\.|von|etwa))"), "Pflanzabstand"),
    (re.compile(r"(?<![\w.])(?P<short>sonn\.\s)(?=Standort(?!\w))"), "sonniger "),
    (re.compile(r"\bSchrauben\s(?P<short>FK)(?=\s\d{1,2}\.\d)"), "Festigkeitsklasse"),
    (re.compile(r"(?<!\w)\d{1,3}\s(?P<short>M\sre)(?=[,;.\s])"), "Maschen rechts"),
    (re.compile(r"(?<!\w)\d{1,3}\s(?P<short>M\sli)(?=[,;.\s])"), "Maschen links"),
    (
        re.compile(
            r"\b(?:stets|immer|fortlaufend|fortl\.)\s(?P<short>wdh\.)(?=\s(?:bis|ab)\s|[,;)]|\s*\Z)"
        ),
        "wiederholen",
    ),
    (re.compile(r"\bglatt\s(?P<short>re\sstr)(?=\.(?:\s*\Z|\s[A-Z]))"), "rechts stricken"),
    (re.compile(r"\bglatt\s(?P<short>re\sstr\.)(?=\s[a-z]|[,;])"), "rechts stricken"),
)


_WAYS = {"N": "Nord", "S": "S\u00fcd", "O": "Ost", "E": "Ost", "W": "West"}
_BEARING = re.compile(r"(?<![\w.])(?P<from>[NS])(?P<number>\d{1,2})\s?\u00b0\s?(?P<to>[OEW])(?!\w)")
_PAGES_OF_PLATO = re.compile(r"(?<![\w.,])\d{2,4}[a-e](?P<dash>[\u2013-])\d{2,4}[a-e](?!\w)")


def bearings_de(text: str) -> Iterator[Candidate]:
    """ "N45\u00b0O" as "Nord 45 Grad Ost", and "514a\u2013520a" as a range (#3062)."""
    for match in _BEARING.finditer(text):
        words = f"{_WAYS[match['from']]} {match['number']} Grad {_WAYS[match['to']]}"
        yield Candidate(*match.span(), words, f'"{match.group()}" read as "{words}"')
    for match in _PAGES_OF_PLATO.finditer(text):
        yield Candidate(*match.span("dash"), " bis ", f'range "{match.group()}" read with "bis"')
