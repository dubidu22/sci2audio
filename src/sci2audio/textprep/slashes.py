"""A slash between words, read as "and" (#653, D-816).

"Menschen/Gruppen" reaches the voice as printed, which reads a pause or "Schrägstrich". This
step reads it "Menschen und Gruppen", "people/groups" "people and groups", with spaces around
the slash too; three words or more are a list ("Schulen, Vereine und Einrichtungen"). A short
list of opposites reads "oder" / "or" ("ja/nein", "yes/no"); a hyphen fragment keeps its
hyphen ("Sozial-/Kulturpädagogik" is "Sozial- und Kulturpädagogik"). English and German only:
another language keeps the slash.

Every part is a word as a second run reads it: two letters or more, one of them lower case and
one a vowel, glued to no other sign, no join word itself ("und/oder", "and/or",
"bzw./oder"), and no rate: no word of one after the first part ("Euro/Monat", "pro
Kopf/Jahr", "words/min", but "max/min" is a pair), and no pair of a currency or measure word
after a number ("3 dollars/user", "5 Euro/Nutzer": a quantity per something; "30
parents/teachers" and "2 Theory/Practice" read "and"). Such a quantity after a number, and a
count of things before what they are counted for, reads "per" ("5 Euro pro Nutzer", "100 cells per
well", #2742). An abbreviation or a unit the steps
before this one read counts by its words ("z. B./u. a." is "zum Beispiel/unter anderem"
then, so "Beispiel" and "unter"; "€/Monat" is "Euro/Monat"). German gender forms stay as
printed, in any case and doubled ("Lehrer/innen", "Lehrer/Innen", "Kolleg/inn/en"; "ein/e"
and "Lehrer/-innen" have no word after the slash). So are numbers, dates, units, links, paths
and acronyms ("1998/2019", "km/h", "docs/kb", "TCP/IP"); the steps that read them run first
and win where they edit. A statistic read by name counts by its words as an abbreviation does:
"Mai/χ²(1)=1" is "Mai und Chi-Quadrat …", as a second run reads "Mai/Chi-Quadrat" (#1328).
So does a sign read as a word, on either side: "Wert/=1" is "Wert und gleich 1", as a second
run reads "Wert/ gleich 1" (#1449). An accent the Unicode step drops after such a reading
is no sign between it and the slash: "00X¨/here" is "00 times and here", as a second run
reads "00 times /here", though the X is read "times" only because of the accent (#1390).
Names glued to a slash before a bracket the citations step takes for a narrative citation's
year stay as printed too ("Heydorn/Koneffke (1964)", "Smith/Jones (in press)", #455). A
citation the citations step removes is no sign between a word and the slash: "Table / [1]
Table." is "Table and Table.", as a second run reads "Table / Table." (#1422).
"""

from __future__ import annotations

import bisect
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from functools import cache

from sci2audio.core import Document, Edit, EditKind, Span
from sci2audio.textprep.citations import WORDS as CITATION_WORDS
from sci2audio.textprep.readings import Reading, Unread, readings_of, second_run, unread_in
from sci2audio.textprep.steps import Category, Stage, StepContext, TextStep
from sci2audio.textprep.wordlists import units


@dataclass(frozen=True)
class SlashWords:
    """The words of one language this step says and looks for, lower case."""

    joined: str  # what the last slash of a list reads as: "and"
    either: str  # what the slash of a pair of opposites reads as: "or"
    opposites: frozenset[frozenset[str]]  # pairs read with `either`, in either order
    joins: frozenset[str]  # a join word is no part: "and/or" stays
    signs: frozenset[str]  # nor a sign's name: "plus/minus" is "±", which the numbers step reads
    rates: frozenset[str]  # a rate's word after a slash is no part: "Euro/Monat" stays
    # a currency or measure word after a number starts a rate whatever follows: "3 dollars/user"
    quantities: frozenset[str]
    per: str  # what the slash of an amount per something reads as (#2742)
    counted: frozenset[str]  # what amounts are given per, besides `rates`: "10 mg/patient"
    plurals: re.Pattern[str]  # the things counted before it: "100 cells/well"
    suffixes: frozenset[str] = frozenset()  # gender forms after a capital word: "Lehrer/innen"


# two forms of one word, of which one holds: "der/die Lizenzgeber ist/sind" (#3042)
_ONE_FORM_EN = [
    frozenset(pair.split("/"))
    for pair in ["is/are", "was/were", "has/have", "does/do", "this/these", "that/those"]
]
_ONE_FORM_DE = [
    frozenset(pair.split("/"))
    for pairs in (
        "der/die der/die/das die/das den/die dem/der des/der dessen/deren ein/eine einen/eine",
        "einem/einer eines/einer kein/keine keinen/keine keinem/keiner dieser/diese diesen/diese",
        "diesem/dieser dieses/dieser jeder/jede jeden/jede jedem/jeder welcher/welche mein/meine",
        "dein/deine zum/zur beim/bei ist/sind war/waren hat/haben wird/werden wurde/wurden",
        "kann/k\u00f6nnen",
    )
    for pair in pairs.split()
]


WORDS = {
    "en": SlashWords(
        joined="and",
        either="or",
        opposites=frozenset({
            frozenset({"yes", "no"}), frozenset({"true", "false"}), frozenset({"pass", "fail"}),
            frozenset({"on", "off"}), frozenset({"present", "absent"}), frozenset({"sir", "madam"}),
            # one person, of whom one pronoun holds (#2761)
            frozenset({"he", "she"}), frozenset({"his", "her"}), frozenset({"him", "her"}),
            frozenset({"his", "hers"}), frozenset({"himself", "herself"}),
            frozenset({"he", "she", "they"}),
            *_ONE_FORM_EN,
        }),
        joins=frozenset({"and", "or", "nor", "either", "neither", "respectively"}),
        signs=frozenset({"plus", "minus"}),
        rates=frozenset({
            "second", "minute", "hour", "day", "week", "month", "quarter", "year", "semester",
            "sec", "secs", "min", "mins", "hr", "hrs", "wk", "wks", "mo", "yr", "yrs",
            "head", "capita", "person", "piece",
        }),
        quantities=frozenset({
            "dollar", "dollars", "euro", "euros", "pound", "pounds", "cent", "cents", "franc",
            "francs", "yen", "metre", "metres", "meter", "meters", "kilometre", "kilometres",
            "kilometer", "kilometers", "mile", "miles", "litre", "litres", "liter", "liters",
            "gram", "grams", "kilogram", "kilograms", "calories", "kilocalories",
            "hours", "joules", "kilojoules", "megajoules", "gigajoules", "tonnes",
        }),
        per="per",
        counted=frozenset({
            "well", "lane", "tube", "plate", "dish", "flask", "vial", "reaction", "patient",
            "participant", "subject", "animal", "mouse", "rat", "group", "dose", "plant", "cell",
            "sample", "site", "visit", "session", "trial", "block", "user", "household", "slide",
            "field", "eye", "cage", "litter", "injection", "tablet", "serving", "meal", "arm",
            "condition", "class", "node", "image", "sentence", "document", "query", "student",
            # #2880
            "night", "shift", "page", "room", "ward", "nest", "tree", "bed", "bottle", "capsule",
            "cup", "cycle", "episode", "game", "item", "lap", "match", "order", "package", "pack",
            "question", "row", "run", "sheet", "shot", "step", "task", "team", "ticket", "trip",
            "vehicle", "word", "worker", "employee", "farm", "school", "family", "village",
            "colony", "branch", "leaf", "flower", "seed", "egg", "embryo", "customer", "article",
            "tooth", "root", "quadrant",  # #2982
            "token", "epoch", "iteration", "frame",  # #2984
            "unit", "bag", "box", "request", "call", "operation", "seat", "core", "server",  # #3052
            "cow", "sow", "pig", "hen", "bird", "calf", "ewe", "horse", "fish",
        }),
        plurals=re.compile(r"[a-z]{2,}s|mice|people|children|men|women|bacteria|larvae"),
    ),
    "de": SlashWords(
        joined="und",
        either="oder",
        opposites=frozenset({
            frozenset({"ja", "nein"}), frozenset({"richtig", "falsch"}),
            frozenset({"wahr", "falsch"}), frozenset({"an", "aus"}),
            # one person, of whom one pronoun holds (#2761)
            frozenset({"er", "sie"}), frozenset({"sein", "ihr"}), frozenset({"seine", "ihre"}),
            frozenset({"seinen", "ihren"}), frozenset({"seinem", "ihrem"}),
            frozenset({"seiner", "ihrer"}), frozenset({"seines", "ihres"}),
            frozenset({"er", "sie", "es"}), frozenset({"ihm", "ihr"}), frozenset({"ihn", "sie"}),
            *_ONE_FORM_DE,
        }),
        joins=frozenset({
            "und", "oder", "bzw", "beziehungsweise", "sowie", "entweder", "weder", "noch",
        }),
        signs=frozenset({"plus", "minus"}),
        rates=frozenset({
            "sekunde", "minute", "stunde", "tag", "woche", "monat", "quartal", "jahr",
            "semester", "sek", "min", "kopf", "person", "einwohner", "stück",
        }),
        quantities=frozenset({
            "euro", "dollar", "cent", "franken", "pfund", "meter", "kilometer", "liter",
            "gramm", "kilogramm", "kalorien", "kilokalorien",
        }),
        per="pro",
        counted=frozenset({
            "well", "platte", "röhrchen", "reaktion", "patient", "patientin", "teilnehmer",
            "proband", "tier", "maus", "ratte", "gruppe", "dosis", "pflanze", "zelle", "probe",
            "besuch", "sitzung", "nutzer", "haushalt", "käfig", "auge", "injektion", "tablette",
            "portion", "mahlzeit", "klasse", "bild", "satz", "dokument", "anfrage",
            # #2880
            "nacht", "schicht", "seite", "zimmer", "station", "bett", "nest", "baum", "feld",
            "fahrt", "flug", "spiel", "runde", "durchgang", "aufgabe", "item", "frage", "wort",
            "familie", "schule", "betrieb", "mitarbeiter", "fahrzeug", "packung", "flasche",
            "glas", "tasse", "kapsel", "zyklus", "versuch", "test", "zeile", "blatt", "blüte",
            "kolonie", "gemeinde", "kunde", "artikel", "team", "termin",
            "zahn", "wurzel", "quadrant",  # #2982
            "token", "epoche", "iteration",  # #2984
            "einheit", "sack", "aufruf", "kern", "server", "sitzplatz", "karton",  # #3052
            "kuh", "sau", "schwein", "huhn", "henne", "kalb", "schaf", "pferd", "vogel",
        }),
        plurals=re.compile(r"[A-ZÄÖÜ][a-zäöüß]+"),  # any noun: "5 Mäuse/Gruppe"
        suffixes=frozenset({"innen", "in", "inn"}),  # "inn" of a double form: "Kolleg/inn/en"
    ),
}  # fmt: skip

# a slash, maybe with one space on either side; a line break stays a line break
_SLASH = r"[ \u00a0]?/[ \u00a0]?"
_PART = r"[^\W\d_]{2,}"
# a list of parts joined by slashes, glued to no other sign at either end: not inside a path,
# an address or a code ("/usr/bin", "a.org/b", "C:\Daten/x"); a part before a slash may end in
# a hyphen ("Sozial-/")
_LIST = re.compile(rf"(?<![\w@\\/.:\-])(?:{_PART}-?{_SLASH})+{_PART}(?![\w@\\]|{_SLASH}|[.:]\w)")
_SEPARATOR = re.compile(_SLASH)
# "/k\u00e6t/ in", "file /etc/hosts": a slash with a space before it only opens a transcription or a
# path, which the next slash, with none before it, closes or goes on with (#2937)
_OPENED = re.compile(rf"[ \u00a0]/{_PART}-?/")
# names before a bracket of years are the citations step's ("Heydorn/Koneffke (1964)", #455):
# glued to the slash they are no name to it and the bracket stays; read "und", a second run
# would take "Heydorn und Koneffke (1964)" for a citation and drop the bracket. A stand-in for
# the year ("in press") and a possessive ("Jones's (2019)") count as they do for that step.
_CITED_AFTER = {
    language: re.compile(
        rf"(?:[\u2019']s?)?\s*\(\s*(?:(?:1[5-9]|20)\d\d|{CITATION_WORDS[language].undated})",
        re.IGNORECASE,
    )
    for language in WORDS
}
# a currency or measure word right after a number is a quantity per something:
# "3 dollars/user"; a section number, a label's number, a year or a count of people is no
# quantity ("2 Theory/Practice", "Table 2 inputs/outputs", "30 parents/teachers")
_NUMBER_BEFORE = re.compile(r"\d[ \u00a0]+\Z")
_WATTS = re.compile(r"\d[ \u00a0]+[a-z]*watt[ \u00a0]\Z")  # "3 kilowatt hours/person" (#2958)
# "100 cells/well", "100 viable cells/well"; a label's number counts nothing
_COUNT_BEFORE = re.compile(
    r"(?<![\w.])(?:\d[\d.,]*[\u00b2\u00b3\u00b9\u2070\u2074-\u2079]*"
    r"|[Tt]wo|[Tt]hree|[Ff]our|[Ff]ive|[Ss]ix|[Ee]ight|[Tt]en|[Zz]wei|[Dd]rei|[Vv]ier|[Ff]ünf|[Zz]ehn)"
    r"[ \u00a0](?:[a-zäöüß]+[ \u00a0])?\Z"
)
_LABEL = re.compile(
    r"(?<!\w)(?:Tab(?:le|elle|\.)|Fig(?:ure|\.)|Abb(?:ildung|\.)|Section|Abschnitt|Chapter|Kapitel"
    r"|Study|Studie|Experiment|Group|Gruppe)[ \u00a0]\S+[ \u00a0](?:[a-zäöüß]+[ \u00a0])?\Z"
)
# "10\u2076 cells/mL": a unit after the slash of a count, which the units step reads after a number
_COUNT_PER_UNIT = re.compile(
    r"(?:(?<=[\d\u00b2\u00b3\u00b9\u2070\u2074-\u2079][ \u00a0])|(?<=\d[kKM][ \u00a0])"
    # "100k docs/s", and as a second run sees it (#3052)
    r"|(?<=\bthousand[ \u00a0])|(?<=\bmillion[ \u00a0])"
    r"|(?<=\bTausend[ \u00a0])|(?<=\bMillionen[ \u00a0]))"
    r"(?P<noun>[^\W\d_]{3,}|I?U|IE|[CP]FU)"
    r"/(?P<unit>mL|ml|L|l|[µμ][Ll]|dL|dl|min|h|s|kg|mg|g"
    r"|(?:[mcdk]?m)[\u00b2\u00b3]|mm|cm|km|ha|hr|yr|wk)(?![\w/^\u207a\u207b\u00b2\u00b3\u00b9-])"
)
# "n=12/group", also as a second run reads its sign (#2748)
_GROUP_SIZE = {
    "en": re.compile(
        r"(?<!\w)[nN][ \u00a0]?(?:=|equals)[ \u00a0]?\d+(?P<slash>/)(?P<one>[^\W\d_]+)"
    ),
    "de": re.compile(
        r"(?<!\w)[nN][ \u00a0]?(?:=|gleich)[ \u00a0]?\d+(?P<slash>/)(?P<one>[^\W\d_]+)"
    ),
}
# "max/min" is a pair of bounds, not a maximum per minute
_BOUNDS = frozenset({"max"})
# the rates a second run would read in full after "per"
_RATES_IN_FULL = {
    **dict.fromkeys(("sec", "secs"), "second"),
    **dict.fromkeys(("min", "mins"), "minute"),
    **dict.fromkeys(("hr", "hrs"), "hour"),
    **dict.fromkeys(("wk", "wks"), "week"),
    "mo": "month",
    **dict.fromkeys(("yr", "yrs"), "year"),
    "Sek": "Sekunde",
}
# "100 U/mL": units of an enzyme or a drug. German "U/min" is the speed of a motor (#2743)
_DOSES = {
    "en": {
        "U": "units", "IU": "international units", "CFU": "colony-forming units",
        "PFU": "plaque-forming units",
    },
    "de": {"U": "Einheiten", "IE": "internationale Einheiten"},
}  # fmt: skip
_ONE_DE = {"U": "Einheit", "IE": "internationale Einheit"}
_ONE_BEFORE = re.compile(r"(?<![\d.,])1[ \u00a0]\Z")
_VOWELS = frozenset("aeiouäöüàáâãåæèéêëìíîïòóôõøùúûœ")  # not "y": "jzy/Ex" is maths


class SlashStep(TextStep):
    """Read a slash between words as "and"."""

    id = "slashes"
    languages = ("en", "de")
    category = Category.CHARACTERS
    stage = Stage.INLINE

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        language = context.language.split("-", 1)[0].lower()
        words = WORDS.get(language)
        if words is None:
            return []
        edits = []
        for view in second_run(self.id, document, context).blocks():
            if "/" not in view.block.text:
                continue
            edits += view.edits(lambda read, index=view.index: _found(index, read, words, language))
        return edits


def _found(index: int, text: str, words: SlashWords, language: str) -> Iterator[Edit]:
    """The step's edits in one block's text, read past the readings before the slashes."""
    view = _View(text, language)
    read = set()
    for match in _COUNT_PER_UNIT.finditer(view.text):
        noun = match["noun"]
        doses = _DOSES[language].get(noun)
        if doses and _ONE_BEFORE.search(view.text, max(0, match.start() - 4), match.start()):
            doses = doses.removesuffix("s") if language == "en" else _ONE_DE[noun]
        if doses is None and (
            not words.plurals.fullmatch(noun)
            or noun.lower() in words.quantities | _measures(language)
        ):
            continue
        if _LABEL.search(view.text, max(0, match.start() - 40), match.start()):
            continue
        first, slash, end = (view.at(at) for at in (match.start(), match.end("noun"), match.end()))
        name = _unit_name(match["unit"], language)
        if first is None or slash is None or end is None or not name:
            continue
        read.add(match.end("noun"))
        if doses:
            reason = f'"{noun}" read as "{doses}"'
            yield Edit(Span(index, first, slash), EditKind.REPLACE, reason, SlashStep.id, doses)
        yield _said_per(index, slash, slash + 1, match.group(), words.per)
        reason = f'"{match["unit"]}" read as "{name}"'
        yield Edit(Span(index, slash + 1, end), EditKind.REPLACE, reason, SlashStep.id, name)
    for match in _GROUP_SIZE[language].finditer(view.text):
        start, end = view.at(match.start("slash")), view.at(match.end("slash"))
        if start is not None and end is not None and match["one"].lower() in words.counted:
            yield _said_per(index, start, end, match.group(), words.per)
    for match in _LIST.finditer(view.text):
        if any(match.start() < at < match.end() for at in read) or _OPENED.search(match.group()):
            continue
        shown = re.split(_SLASH, match.group())  # "Sozial-", "Kulturpädagogik"
        parts = [part.removesuffix("-") for part in shown]
        per = _per(view.text, match.start(), parts, words, language)
        if view.text[match.end() : match.end() + 1] == "." and view.text[match.end() + 1 :].strip():
            # "3 Meter/Sek. schnell": the full stop may be the short form's
            per = "" if parts[1] in _RATES_IN_FULL else per
        if per:
            start = view.at(match.start() + len(shown[0]))
            end = view.at(match.end() - len(shown[1]))
            last, per_word = view.at(match.end()), _RATES_IN_FULL.get(parts[1])
            if start is None or end is None or (per_word and last is None):
                continue
            yield _said_per(index, start, end, view.printed(match.start(), match.end()), per)
            if per_word and last is not None:
                reason = f'"{parts[1]}" read as "{per_word}"'
                yield Edit(Span(index, end, last), EditKind.REPLACE, reason, SlashStep.id, per_word)
            continue
        if not _a_list(parts, words) or _a_rate(view.text, match.start(), parts, words):
            continue
        # spaced ("Smith / Jones (2019)"), the name before the bracket stands alone, so the
        # bracket is a citation on both runs and the slash may be read
        glued = not _SEPARATOR.findall(match.group())[-1].endswith((" ", "\u00a0"))
        if glued and _CITED_AFTER[language].match(view.text, match.end()):
            continue
        said = _said(parts, words)
        printed = view.printed(match.start(), match.end())
        spoken = _spoken(shown, said)
        reason = f'slash between words "{printed}" read as "{spoken}"'
        for separator, replacement in zip(_SEPARATOR.finditer(match.group()), said, strict=True):
            low, high = match.start() + separator.start(), match.start() + separator.end()
            start, end = view.at(low), view.at(high)
            # a space a reading's words begin or end with is the reading's: "Wert/=1" is "Wert/
            # gleich 1" in the view, and the reading says the space before "gleich" (#1449)
            if end is None and view.text[high - 1] in " \u00a0":
                end, replacement = view.at(high - 1), replacement.removesuffix(" ")
            if start is None and view.text[low] in " \u00a0":
                start, replacement = view.at(low + 1), replacement.removeprefix(" ")
            if start is None or end is None:
                continue
            yield Edit(Span(index, start, end), EditKind.REPLACE, reason, SlashStep.id, replacement)


def _said_per(index: int, start: int, end: int, printed: str, per: str) -> Edit:
    reason = f'slash of an amount "{printed}" read as "{per}"'
    return Edit(Span(index, start, end), EditKind.REPLACE, reason, SlashStep.id, f" {per} ")


def _per(text: str, start: int, parts: Sequence[str], words: SlashWords, language: str) -> str:
    """The word for the slash of a pair that is an amount per something, or "" for none: "10
    milligrams/patient", "100 cells/well", "per day/patient"."""
    if len(parts) != 2:
        return ""
    first, second = parts[0], parts[1].lower()
    before = text[max(0, start - 40) : start]
    if before.endswith((f" {words.per} ", f" {words.per}\u00a0")):
        return words.per if second in words.counted | words.rates else ""
    if second not in words.counted | words.rates or _LABEL.search(before):
        return ""
    if first.lower() in words.quantities | _measures(language):
        return words.per if _NUMBER_BEFORE.search(before) or _WATTS.search(before) else ""
    counts = words.plurals.fullmatch(first) and first.lower() not in _BOUNDS
    return words.per if counts and _COUNT_BEFORE.search(before) else ""


@cache
def _unit_name(printed: str, language: str) -> str:
    if printed[-1] in "\u00b2\u00b3":  # "300 cells/mm\u00b3" (#2779)
        square, name = printed[-1] == "\u00b2", _unit_name(printed[:-1], language)
        if language == "de":
            return f"{'Quadrat' if square else 'Kubik'}{name.lower()}"
        return f"{'square' if square else 'cubic'} {name}"
    listed = units(language)
    return next((u.singular for u in (listed.units if listed else ()) if printed in u.printed), "")


@cache
def _measures(language: str) -> frozenset[str]:
    """The unit list's names, lower case: "milligrams", "Mikroliter"."""
    listed = units(language)
    names = (
        name for unit in (listed.units if listed else ()) for name in (unit.singular, unit.plural)
    )
    return frozenset(name.lower() for name in names)


def _a_list(parts: Sequence[str], words: SlashWords) -> bool:
    """True if every part is a word a slash joins to the next as "and"."""
    for number, part in enumerate(parts):
        low = part.lower()
        if part == part.upper() or not _VOWELS & set(low) or low in words.joins | words.signs:
            return False  # "TCP/IP", "docs/kb", "und/oder", "plus/minus"
        if number and low in words.rates and parts[number - 1].lower() not in _BOUNDS:
            return False  # "Euro/Monat": a rate, "Euro pro Monat"
        if number and low in words.suffixes and parts[number - 1][:1].isupper():
            return False  # "Lehrer/innen", "Lehrer/Innen": a gender form, out of scope (D-816)
    return True


def _a_rate(text: str, start: int, parts: Sequence[str], words: SlashWords) -> bool:
    """True if a pair of a currency or measure word stands right after a number: "3
    dollars/user", "5 Euro/Nutzer"."""
    return (
        len(parts) == 2
        and parts[0].lower() in words.quantities
        and bool(_NUMBER_BEFORE.search(text, max(0, start - 4), start))
    )


def _said(parts: Sequence[str], words: SlashWords) -> list[str]:
    """What each slash reads as: ", " between the parts of a list, then "and"."""
    low = [part.lower() for part in parts]
    # "2 Std./\u00fcber Nacht" is a choice too (#3123)
    overnight = low[-1] == "\u00fcber" and low[0] in ("std.", "std", "stunden", "stunde")
    either = frozenset(low) in words.opposites or overnight
    last = words.either if either else words.joined
    return [", "] * (len(parts) - 2) + [f" {last} "]


def _spoken(parts: Sequence[str], said: Sequence[str]) -> str:
    return "".join(part + gap for part, gap in zip(parts, [*said, ""], strict=True))


class _View:
    """The block's text with what the statistics, numbers, units and abbreviations steps read
    there put in, as a second run sees it ("z. B./u. a." as "zum Beispiel/unter anderem"),
    without the accents the Unicode step drops, and the way back to the printed text."""

    def __init__(self, text: str, language: str) -> None:
        pieces: list[str] = []
        # each piece: where it starts in the view, its length there, its printed span, and
        # whether it is printed text (as long in both) or a reading's words
        self._pieces: list[tuple[int, int, int, int, bool]] = []
        printed = view = 0
        for reading in [
            *_readings(text, language),
            Reading(len(text), len(text), "", Category.CHARACTERS),
        ]:
            kept = text[printed : reading.start]
            self._pieces.append((view, len(kept), printed, reading.start, True))
            view += len(kept)
            if reading.end > reading.start:
                self._pieces.append((view, len(reading.words), reading.start, reading.end, False))
                view += len(reading.words)
            pieces += [kept, reading.words]
            printed = reading.end
        self.text = "".join(pieces)
        self._printed = text

    def at(self, position: int) -> int | None:
        """The printed position of the view's `position`, or None inside a reading's words."""
        for view, length, start, _, kept in self._pieces:
            if kept and view <= position <= view + length:
                return start + position - view
        return None

    def printed(self, start: int, end: int) -> str:
        """The printed text the view's `start` to `end` comes from, whole readings included."""
        low = high = None
        for view, length, first, last, kept in self._pieces:
            if low is None and view <= start < view + length:
                low = first + start - view if kept else first
            if view < end <= view + length:
                high = first + end - view if kept else last
        return self._printed[low:high]


def _readings(text: str, language: str) -> list[Reading]:
    """The readings of the statistics, numbers, units and abbreviations steps, apart, an earlier
    step's where they overlap, as the steps run in that order, and the accents the Unicode
    step drops beside them."""
    taken: list[Reading] = []
    starts: list[int] = []
    for step in ("statistics", "numbers", "units", "abbreviations"):
        for reading in readings_of(step, text, language):
            at = bisect.bisect_right(starts, reading.start)
            if (at and taken[at - 1].end > reading.start) or (
                at < len(taken) and taken[at].start < reading.end
            ):
                continue
            taken.insert(at, reading)
            starts.insert(at, reading.start)
    return _past_dropped(taken, unread_in(Unread.DROPPED_ACCENTS, text, language))


def _past_dropped(readings: list[Reading], dropped: Sequence[tuple[int, int]]) -> list[Reading]:
    """`readings` with each accent the Unicode step drops read as nothing: taken into a
    reading right before it, or a reading of no words of its own.

    The accents are judged on the printed text, where they make the units step read an X
    before them as "times", and left out after that, as a second run no longer sees them:
    "00X¨/here" is "00 times /here" then, whose slash joins two words (#1390). Taken into
    the reading before it, the accent leaves no place between it and the slash, so the
    slash's edit starts at the slash, after the accent the Unicode step removes.
    """
    ends = {reading.end: at for at, reading in enumerate(readings)}
    found = list(readings)
    for start, end in dropped:
        if any(reading.start < end and start < reading.end for reading in found):
            continue  # a reading holds it: "˚A" read as "ångström"
        at = ends.pop(start, None)
        if at is None:
            found.append(Reading(start, end, "", Category.CHARACTERS))
            continue
        reading = found[at]
        found[at] = Reading(reading.start, end, reading.words, reading.category)
        ends[end] = at
    return sorted(found, key=lambda reading: reading.start)
