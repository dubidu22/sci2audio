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
_VERB_AFTER = re.compile(r"\s(?P<verb>[a-z\u00e4\u00f6\u00fc\u00df]+en|sind)(?![\w-])")
_NO_VERBS = frozenset(
    {"zwischen", "neben", "gegen", "wegen", "oben", "unten", "au\u00dfen", "innen", "eben", "neuen"}
    | {"morgen", "inzwischen", "dagegen", "deswegen", "hingegen", "wen", "den"}
)
_FEMININE = ("ung", "heit", "keit", "schaft", "ion", "tät", "ik", "ie", "enz", "anz", "ur", "e")
_NEUTER = ("chen", "lein", "um", "ment", "tum")


def declined(reads: str, text: str, start: int, end: int) -> str:
    """`reads`, an adjective with the ending "-e", with the ending it takes at `start`."""
    return reads[:-1] + _ending(text, start, end)


def _ending(text: str, start: int, end: int) -> str:
    following = _AFTER.match(text, end)
    noun = following["word"] if following else ""
    if following and (following["goes_on"] or noun[:1].islower()):
        # "die sog. freien Berufe", "im sog. Dritten Reich": the next adjective has it already
        adjective = _ADJECTIVE.fullmatch(noun)
        if adjective is not None and (noun[0].islower() or _capital_after(text, following)):
            return adjective["ending"]
    before = _BEFORE.search(text, max(0, start - _LOOK_BACK), start)
    if before is None:
        return "e"
    word, earlier = before["word"].lower(), before["earlier"] or ""
    if word in _ALWAYS_EN or _EIN_EN.fullmatch(word):
        return "en"
    if word == "der":
        genitive = earlier[:1].isupper() or earlier.lower() in _WITH_DER
        return "en" if genitive or noun.endswith(_FEMININE) else "e"
    if _EITHER.fullmatch(word):
        if noun.endswith(("en", "ln", "rn", "s")):
            return "en"
        # "die o. g. Punkte gelten": a verb of many right after a noun in "-e" (#2672)
        verb = _VERB_AFTER.match(text, following.end("word")) if following else None
        return "en" if verb and verb["verb"] not in _NO_VERBS else "e"
    if _EIN_BARE.fullmatch(word):
        return "es" if noun.endswith(_NEUTER) else "er"
    return "en" if word in _DATIVE else "e"


def _capital_after(text: str, following: re.Match[str]) -> bool:
    return text[following.end() - 1].isupper()
