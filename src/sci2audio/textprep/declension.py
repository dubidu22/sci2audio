"""The ending of a German adjective an abbreviation is read as: "im sog. Dritten Reich" is "im
sogenannten Dritten Reich" (#2665). The word before it decides, the next adjective where one
follows, and after "der", "die" and "ein" the look of the noun; no word list is needed."""

from __future__ import annotations

import re

_LOOK_BACK = 64
_BEFORE = re.compile(
    r"(?:(?P<earlier>[^\W\d_]+)\s+)?(?P<word>[^\W\d_]+)\s+[\"'\u201e\u201a\u00bb]?\Z"
)
_AFTER = re.compile(
    r"\s*[\"'\u201e\u201a\u00bb(]?(?P<word>[^\W\d_]+)"
    r"(?P<goes_on>\s+[\u201e\u201a\u00bb]?[^\W\d_])?"
)
# ... past the adjectives joined to this one: "die dt. und frz. Texte" (#2783)
_PAST_JOINED = re.compile(
    r"(?:(?:,|\s+(?:und|oder|u\.|bzw\.))\s+(?:(?:d(?:er|ie|as|en|em|es)|eine?[nrms]?)\s+)?"
    r"[a-z\u00e4\u00f6\u00fc\u00df]{2,}\.?){1,3}"
    r"\s+[\"'\u201e\u201a\u00bb(]?(?P<word>[A-Z\u00c4\u00d6\u00dc][^\W\d_]+)"
    r"(?P<goes_on>\s+[\u201e\u201a\u00bb]?[^\W\d_])?"
)
# "in der 4., neu bearb. Aufl.": the case comes from before the edition's number (#2828)
_IN_AN_EDITION = re.compile(
    r"(?<!\w)(?:(?:[Ii]n|[Aa]us|[Mm]it|[Nn]ach|[Vv]on|[Ss]eit|[Aa]b)\sder|[Zz]ur)"
    r"\s\d\d?\.,\s(?:[a-z\u00e4\u00f6\u00fc\u00df]+\.?,?\s){0,5}\Z"
)
_ADJECTIVE = re.compile(r"[^\W\d_]{2,}(?P<ending>e[nrsm]?)")
_ALWAYS_EN = frozenset(
    {"alle", "aller", "den", "dem", "des", "im", "am", "vom", "zum", "zur", "beim"}
)
_EIN = r"(?:k?ein|[md]ein|sein|unser|euer|ihr|irgendein)"
_EIN_BARE = re.compile(_EIN)
_EIN_EN = re.compile(rf"(?:{_EIN}|eur|dies|jen|jed|welch|solch|manch)e[mnr]|{_EIN}es")
# before a singular in "-e" and a plural in "-en": "die sog. Studie", "diese sog. Eliten"
_EITHER = re.compile(r"die|(?:dies|jen|kein|[mds]ein|unser|eur|ihr)e")
_DATIVE = frozenset({"mit", "von", "bei", "aus", "nach", "zu", "seit", "gegenüber", "in", "an"})
_WITH_DER = (
    _DATIVE
    | {"auf", "unter", "über", "vor", "hinter", "neben", "zwischen", "während"}
    | {
        "wegen",
        "trotz",
        "innerhalb",
        "außerhalb",
        "statt",
        "bezüglich",
        "hinsichtlich",
        "aufgrund",
    }
)
# plurals in "-e" and "-er" that no singular shares: "die dt. Texte" (#2783)
_PLURALS = (
    *("texte", "werte", "effekte", "ergebnisse", "punkte", "staaten", "f\u00e4lle", "l\u00e4nder"),
    *("modelle", "probleme", "systeme", "projekte", "konzepte", "begriffe", "gesetze", "briefe"),
    *(
        "romane",
        "prozesse",
        "unterschiede",
        "gr\u00fcnde",
        "schritte",
        "kr\u00e4fte",
        "verb\u00e4nde",
    ),
    *(
        "betriebe",
        "produkte",
        "m\u00e4rkte",
        "st\u00e4dte",
        "b\u00fccher",
        "bilder",
        "w\u00f6rter",
        "worte",
        "h\u00e4nde",
        "h\u00e4user",
        "d\u00f6rfer",
    ),
    # what papers count (#2954); not "tage", since "die Montage" is one
    *("tiere", "kinder", "m\u00e4nner", "jahre", "monate", "versuche", "vergleiche", "stoffe"),
    *("ans\u00e4tze", "abs\u00e4tze", "grunds\u00e4tze", "einfl\u00fcsse", "best\u00e4nde"),
    *("zust\u00e4nde", "umst\u00e4nde", "gegenst\u00e4nde", "st\u00e4mme", "felder", "glieder"),
    *("gebiete", "ger\u00e4te", "elemente", "instrumente", "experimente", "argumente"),
    *("dokumente", "medikamente", "merkmale", "signale", "metalle", "kristalle", "molek\u00fcle"),
    *("proteine", "enzyme", "hormone", "symptome", "verluste", "preise", "ziele", "beispiele"),
)
_VERB_AFTER = re.compile(r"\s(?P<verb>[a-z\u00e4\u00f6\u00fc\u00df]+en|sind)(?![\w-])")
_NO_VERBS = frozenset(
    {"zwischen", "neben", "gegen", "wegen", "oben", "unten", "au\u00dfen", "innen", "eben", "neuen"}
    | {"morgen", "inzwischen", "dagegen", "deswegen", "hingegen", "wen", "den"}
)
# feminine nouns that no plural shares: "in engl. Sprache", "aus dt. Produktion" (#2937)
_ONE_FEMININE = re.compile(
    r"\w*(?:(?<![Ss]pr)(?<![Ss]chw)ung|heit|keit|schaft|tion|sion|t\u00e4t|ik|ie|enz|(?<!t)(?<!T)anz|kultur|natur"
    r"|literatur|zeit|haft|hand|kraft|sicht|macht|schrift|kunst|[^\W\d_]{2}e)",
    re.IGNORECASE,
)
_ACIDS_AND_LYES = frozenset({"HCl", "HNO", "H", "HF", "HBr", "NaOH", "KOH"})  # "H" of "H2SO4"
_IN_ONE_PHRASE = re.compile(
    r"(?<!\w)(?P<word>[Mm]it|[Vv]on|[Bb]ei|[Aa]us|[Nn]ach|[Ss]eit|[Ii]n|[Aa]n)\s"
    r"[a-z\u00e4\u00f6\u00fc\u00df]+(?:\.|e[nrm])\s[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df]+\s(?:und|oder|sowie)\s\Z"
)
_FEMININE = ("ung", "heit", "keit", "schaft", "ion", "tät", "ik", "ie", "enz", "anz", "ur", "e")
# "der frz. Ausg.": nouns that are short forms themselves (#2947)
_FEMININE_SHORT = frozenset({"Ausg", "Aufl", "Hs", "\u00dcbers", "Rspr", "Lit"})
# neuter nouns by their last letters, the second with a plural of its own form (#2689)
_NEUTER_BOTH = ("chen", "lein", "verfahren", "nis", "spiel")
_NEUTER_ONE = (
    *("um", "ment", "recht", "werk", "wort", "modell", "system", "problem", "buch", "land"),
    *("reich", "ziel", "bild", "gebiet", "institut", "projekt", "konzept", "material"),
    *("personal", "gesetz", "wasser"),
)
_NEUTER = (*_NEUTER_BOTH, *_NEUTER_ONE)
_WEAK_NEUTER = frozenset({"das", "dieses", "jenes", "jedes", "welches", "manches"})
# "Karl Meier, dt. Physiker, starb": a person named beside the name
_PERSON_BESIDE = re.compile(
    r"\s+[A-Z\u00c4\u00d6\u00dc][^\W\d_]*(?:er|ist|or|ent|ant|oge|at)(?=[,.;)])"
)
_PERSON = re.compile(r"(?:er|ist|or|ent|ant|oge|at)\Z")
# "im dt. und engl. Recht": the adjective before, whose ending the second shares
_JOINED_ADJECTIVE = re.compile(
    r"(?<![\w-])(?P<word>[a-z\u00e4\u00f6\u00fc\u00df]{2,}(?P<dot>\.)?)(?:,|\s+(?:und|oder|u\.|bzw\.))\s+\Z"
)


# a noun ahead, past a second adjective ("dt. und engl. Recht") and those with an ending
_NOUN_AHEAD = re.compile(
    r"(?:(?:,|\s+(?:und|oder|u\.|bzw\.))\s+(?:(?:d(?:er|ie|as|en|em|es)|eine?[nrms]?)\s+)?"
    r"[^\W\d_]+\.?){0,3}"
    r"(?:\s+(?!(?:[kdsm]?ein|unser|ihr|dies|jen|jed|viel|all|wenig|mehrer)e)"
    r"[a-z\u00e4\u00f6\u00fc\u00df]{2,}e[nrsm]?)*"
    r"\s+[\"'\u201e\u201a\u00bb]?[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df]"
)


# "die dt. Wirtschaft wuchs um 1 %, die frz. um 2 %" (#2939)
_NATIONS = frozenset(
    {"deutsch", "englisch", "franz\u00f6sisch", "italienisch", "griechisch", "lateinisch"}
    | {"\u00f6sterreichisch"}
)
# "die dt. gef\u00fchrte Firma": how it is led
_DONE_SO = re.compile(
    r"\s(?:gef\u00fchrt|geschrieben|gesprochen|besetzt|finanziert|verfasst|sprechend|sprachig|kontrolliert)"
    r"e[mnrs]?(?!\w)"
)
_AFTER_ARTICLE = re.compile(
    r"(?<!\w)(?P<word>[Dd](?:er|ie|as|en|em|es)|[Ii]m|[Vv]om|[Zz]u[mr])\s\Z"
)
_NOUN_LEFT_OUT = re.compile(
    r"[,;)]|\s(?:um|auf|mit|bei|von|in|ist|sind|war|waren|hat|haben|nicht|dagegen|hingegen|jedoch|aber|nur"
    r"|sogar|wuchs|stieg|sank|fiel|lag)(?!\w)"
    r"|\s(?:und|oder|u\.|bzw\.)\s(?:d(?:er|ie|as|en|em|es)|im|vom|zu[mr])\s"
)


def declined(reads: str, text: str, start: int, end: int) -> str:
    """`reads`, an adjective with the ending "-e", with the ending it takes at `start`. One
    listed without an ending ("durchschnittlich") takes one before a noun only: "die durchschn.
    Dauer", "durchschn. drei Tage" (#2689)."""
    if _IN_AN_EDITION.search(text[max(0, start - _LOOK_BACK) : start]):
        return reads.removesuffix("e") + "en"
    if not reads.endswith("e"):
        if reads in _NATIONS and _DONE_SO.match(text, end):
            return reads
        if not _NOUN_AHEAD.match(text, end):
            alone = reads in _NATIONS and _NOUN_LEFT_OUT.match(text, end)
            if not (alone and _AFTER_ARTICLE.search(text, max(0, start - 16), start)):
                return reads
            reads += "e"
            before = _AFTER_ARTICLE.search(text, max(0, start - 16), start)
            weak = before is not None and before["word"].lower() in ("der", "die", "das")
            return reads if weak else reads + "n"
        reads += "e"
        if reads == "geborene":  # a woman's name at birth: "Anna Schmidt, geb. M\u00fcller"
            return reads
    return reads[:-1] + _ending(text, start, end)


def _ending(text: str, start: int, end: int) -> str:
    following = _PAST_JOINED.match(text, end) or _AFTER.match(text, end)
    noun = following["word"] if following else ""
    if following and (following["goes_on"] or noun[:1].islower()):
        # "die sog. freien Berufe", "im sog. Dritten Reich": the next adjective has it already
        adjective = _ADJECTIVE.fullmatch(noun)
        if adjective is not None and (noun[0].islower() or _capital_after(text, following)):
            return adjective["ending"]
    joined = _JOINED_ADJECTIVE.search(text, max(0, start - _LOOK_BACK), start)
    if joined is not None:
        if joined["dot"]:
            return _ending(text, joined.start(), end)
        ending = _ADJECTIVE.fullmatch(joined["word"])
        if ending is not None:
            return ending["ending"]
    if text[:start].rstrip().endswith((",", "(")) and _PERSON_BESIDE.match(
        text, following.start("word") - 1 if following else end
    ):
        return "er"
    if text[:start].endswith(("ist ", "war ", "wurde ")) and _PERSON.search(noun):
        return "er"  # "er war \u00f6sterr. Staatsb\u00fcrger"
    neuter_one = noun.lower().endswith(_NEUTER_ONE)
    before = _BEFORE.search(text, max(0, start - _LOOK_BACK), start)
    if before is None:
        return "es" if neuter_one else "e"
    word, earlier = before["word"].lower(), before["earlier"] or ""
    if word in ("und", "oder", "sowie") and (
        noun.endswith("n") or _ONE_FEMININE.fullmatch(noun)
    ):  # "aus griech. St\u00e4dten und dt. L\u00e4ndern" (#2937)
        phrase = _IN_ONE_PHRASE.search(text, max(0, start - _LOOK_BACK), start)
        word = phrase["word"].lower() if phrase else word
    if word in _ALWAYS_EN or _EIN_EN.fullmatch(word):
        return "en"
    if word == "der":
        genitive = earlier[:1].isupper() or earlier.lower() in _WITH_DER
        feminine = noun.endswith(_FEMININE) and noun != "Franz"  # "der hl. Franz" (#2941)
        feminine = feminine or noun in _FEMININE_SHORT
        return "en" if genitive or feminine else "e"
    if _EITHER.fullmatch(word):
        if noun.endswith(("en", "ln", "rn", "s")) and not noun.endswith("is"):
            return "en"
        if noun.lower().endswith(_PLURALS):
            return "en"
        # "die o. g. Punkte gelten": a verb of many right after a noun in "-e" (#2672)
        plural = following if following and noun.endswith(("e", "er")) else None
        verb = _VERB_AFTER.match(text, plural.end("word")) if plural else None
        return "en" if verb and verb["verb"] not in _NO_VERBS else "e"
    if _EIN_BARE.fullmatch(word):
        return "es" if noun.lower().endswith(_NEUTER) else "er"
    if word in ("in", "an") and noun.lower().endswith(_PLURALS):
        return "e"  # "in dt. St\u00e4dte ziehen"
    if word in _DATIVE:
        if noun in _ACIDS_AND_LYES:
            return "er"  # "mit konz. HCl", an acid or a lye (#2939)
        if _ONE_FEMININE.fullmatch(noun) and not noun.lower().endswith(_PLURALS):
            return "er"
        return "em" if neuter_one else "en"
    return "es" if neuter_one and word not in _WEAK_NEUTER else "e"


def _capital_after(text: str, following: re.Match[str]) -> bool:
    return text[following.end() - 1].isupper()
