"""What a Roman numeral numbers, beyond the parts of a text (#3068): "factor VIII", "lead II",
"Act II", "Apollo XI", "Copper(II)", German "Hartz IV", "Steuerklasse III".

The English voice spells such a numeral ("vee eye eye eye"). After a noun a variable may follow
too ("group X", "factor V"), so there only a numeral of two letters or more is read."""

from __future__ import annotations

import re
from collections.abc import Iterator
from types import MappingProxyType

from sci2audio.textprep.notation import Candidate, roman_value

# numbered by custom, whatever the numeral: "Act V", "Article X"
_SURE = MappingProxyType(
    {
        "en": re.compile(
            r"act|scene|canto|article|title|annex|schedule|amendment|apollo|saturn|"
            r"gemini|theorem|lemma|proposition|corollary|axiom|postulate|lesson|episode|"
            r"season|movement|vatican|rocky|rambo|fantasy|civilization"
        ),
        "de": re.compile(
            r"akt|szene|aufzug|artikel|gesang|anlage|lektion|hartz|sgb|"
            r"sozialgesetzbuch|hauptteil|lemma|axiom"
        ),
    }
)
# a variable or a label may follow these: "factor X", "group V"
_LOOSE = MappingProxyType(
    {
        "en": re.compile(
            r"factor|complex|group|zone|lead|quadrant|region|mark|category|order|rule|"
            r"cycle|track|round|step|task|module|unit|panel|series|edition|"
            r"photosystem|collagen|angiotensin|antithrombin|nerve|period|equation|case|"
            r"method|scheme|model|polymerase|topoisomerase|hypothesis|criterion|protocol|"
            r"procedure|condition|cohort|arm|variant|isoform|subtype|degree|form|"
            r"fraction|peak|site|layer|area|sector|block|domain|motif|compound|"
            r"division|definition|plate|session|scenario|option|approach|algorithm|"
            r"question|aim|objective|count|claim|exhibit|paragraph|clause|tablet|burn"
        ),
        "de": re.compile(
            r"faktor(?:en)?|komplexe?|gruppen?|zonen?|ableitung(?:en)?|quadrant(?:en)?|"
            r"region(?:en)?|kategorien?|division(?:en)?|ordnung|regeln?|zyklus|runden?|"
            r"schritte?|aufgaben?|module?|einheit(?:en)?|staffel|folge|sitzung|serien?|"
            r"auflage|perioden?|fassung|gleichung(?:en)?|fall|methoden?|schema|modelle?|"
            r"grad|varianten?|versuche?|reihe|nummer|block|station|ebenen?|bereiche?|"
            r"los|pflegestufe|lohngruppe|entgeltgruppe|besoldungsgruppe|steuerklassen?|"
            r"hirnnerv(?:en)?|nerven|photosystem|angiotensin|antithrombin|kollagen|"
            r"protokoll|bedingung(?:en)?|kohorten?|schicht|bauabschnitt|buch|satz|"
            r"definition"
        ),
    }
)
_PLURALS = {
    **{"categories": "category", "hypotheses": "hypothesis", "criteria": "criterion"},
    **{"complexes": "complex", "annexes": "annex", "series": "series"},
}
# "the Act I cited" has the pronoun, "Act I of the play" the number
_A_FIRST = re.compile(r"[,.;:)]|\s(?:of|and|or|to|is|does|has|begins|ends|opens|closes)\b|\s*\Z")
_NOUN_AND_NUMERAL = re.compile(r"(?<!\w)(?P<noun>[^\W\d_]+) (?P<numeral>[IVX]{2,6})(?!\w)")
_NUMERALS = re.compile(r"[IVX]+")
_NEAR = 200
# "the unit IV antibiotics": into a vein
_INTO_A_VEIN = re.compile(
    r"\s(?:antibiotics|fluids?|drips?|lines?|access|infusions?|medications?|bolus|therapy|drugs?"
    r"|catheters?|injections?|contrast|glucose|saline|heparin|pumps?|bags?|poles?)(?!\w)"
)

_ELEMENTS = (
    r"(?:[Cc]opper|[Ii]ron|[Cc]obalt|[Nn]ickel|[Mm]anganese|[Cc]hromium|[Ll]ead|[Tt]in|[Mm]ercury"
    r"|[Gg]old|[Pp]latinum|[Pp]alladium|[Tt]itanium|[Vv]anadium|[Uu]ranium|[Aa]rsenic|[Cc]erium"
    r"|[Rr]uthenium|[Rr]hodium|[Ii]ridium|[Pp]lutonium"
    # "hexacyanoferrate(III)"
    r"|\w*(?:ferr|cobalt|platin|chrom|aur|mangan|cupr|nickel|rhod|ruthen|osm|irid|vanad|uran)ate?"
    r"|Kupfer|Eisen|Cobalt|Kobalt|Mangan|Chrom|Blei|Zinn|Quecksilber|Platin|Titan|Uran|Arsen|Cer"
    r"|Cu|Fe|Co|Ni|Mn|Cr|Pb|Sn|Hg|Au|Pt|Pd|Ti|V|U|As|Ce|Ru|Rh|Ir|Pu|Mo|W|Sb|Bi|Tl|Eu|Np|Ag)"
)
_OXIDATION = re.compile(rf"(?<![A-Za-z]){_ELEMENTS} ?\((?P<numeral>I{{1,3}}|IV|VI{{0,2}})\)")
_SUPER_BOWL = re.compile(r"\bSuper Bowls? (?P<numeral>(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3}))(?!\w)")
_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}


# "the type I error", "a phase I trial": before a thing it is no pronoun
_FIRST_OF_ITS_KIND = re.compile(
    r"\b(?:(?:[Tt]ype|[Cc]lass|[Ss]tage|[Gg]rade|[Gg]roup|[Cc]omplex|[Ff]actor|[Ss]chedule|[Ll]evel"
    r"|[Pp]hase|[Cc]ategory|[Rr]egion|[Pp]hotosystem|[Tt]opoisomerase) (?P<numeral>I)(?="
    r" (?:errors?|deficiency|diabetes|drugs?|introns?|inhibitors?|activity|receptors?|interferons?"
    r"|collagens?|supernovae?|recommendations?|evidence|patients|tumou?rs?|cancers?|disease"
    r"|hypersensitivity|superconductors?|restriction|enzymes?|subunits?|cells|molecules?"
    r"|antigens?|genes?|proteins?|fib(?:er|re)s?|substances?|areas?|lesions?|carcinomas?"
    r"|clinical|metabolism|obesity|melanomas?|malocclusion|devices?|error-)(?!\w))"
    r"|[Pp]hase (?P<first>I)(?= (?:trials?|stud(?:y|ies)|results|dose|data|safety)(?!\w)))"
)
# "class IIa", "stages IB\u2013IIIA", "factor Xa"; no "type ID"
_PIECE = r"(?:(?:IX|IV|VI{0,3}|XI{0,3}|I{1,3})(?:[a-c])?|(?:IX|IV|VI{1,3}|XI{1,3}|I{1,3})[A-C])"
_LETTERED = MappingProxyType(
    {
        language: re.compile(
            rf"(?<![\w-])(?:{nouns}) (?P<run>{_PIECE}(?:(?:, ?| (?:{words}) |, (?:{words}) |/"
            rf"| ?[\u2013-] ?){_PIECE})*)(?![\w(]|[.,]\d|-\w)"
        )
        for language, nouns, words in (
            (
                "en",
                r"[Ss]tages?|[Cc]lass(?:es)?|[Tt]ypes?|[Gg]rades?|[Pp]hases?|[Gg]roups?|[Ff]actors?"
                r"|[Cc]ategor(?:y|ies)|[Ss]ubtypes?|[Rr]egions?|[Zz]ones?|[Ll]evels?|SNe?"
                r"|[Ss]upernovae?|[Ss]ections?|[Pp]arts?|[Tt]ables?|[Ff]igures?",
                "and|or|to",
            ),
            (
                "de",
                r"Stadium|Stadien|Klassen?|Typ(?:en|s)?|Grade?|Phasen?|Gruppen?|Faktor(?:en|s)?"
                r"|Kategorien?|Stufen?|Zonen?|SNe?|Supernovae?|Abschnitte?|Teile?|Tabellen?"
                r"|Abbildung(?:en)?|Stadiums",
                "und|oder|bis",
            ),
        )
    }
)
_LETTERED_PIECE = re.compile(
    r"(?P<numeral>[IVX]+)(?P<letter>[a-cA-C])?(?!\w)|(?P<dash> ?[\u2013-] ?)"
)
# "Phase-II-Studie", "Hartz-IV-Empf\u00e4nger"
_COMPOUND = re.compile(
    r"(?<![\w-])(?:Phase|Typ|Hartz|Klasse|Faktor|Grad|Stadium|Stufe|Gruppe|Kategorie)"
    r"-(?P<numeral>[IVX]{1,5})(?=-[A-Z\u00c4\u00d6\u00dca-z\u00e4\u00f6\u00fc]{3})"
)
# "Hartz I bis IV", "Kapitel I bis V"
_UP_TO = re.compile(
    r"(?<![\w-])(?:Kapitel|Teile?|B\u00e4nde|Band|Phasen?|Typ(?:en)?|Klassen?|Stufen?|Abschnitte?"
    r"|Tabellen?|Abbildung(?:en)?|Hartz|Artikel|Szenen?|Akte?|Faktoren|Zonen?|Gruppen?|Grade?"
    r"|Kategorien?|SGB|B\u00fccher|Buch|Hirnnerven|Quadranten|Stadien|Stadium|Steuerklassen?)"
    r" (?P<first>[IVX]{1,5}) bis (?P<last>[IVX]{1,5})(?!\w|-\w|[\u2013/:(]|\.(?!\s*\Z))"
)
_LEIDEN = re.compile(r"\b(?:[Ff]actor|Faktor)[ -](?P<numeral>V)(?=[ -]Leiden(?!\w))")


def _singular(noun: str, language: str) -> str:
    noun = noun.lower()
    if language == "de":
        return noun
    return _PLURALS.get(noun, noun.removesuffix("s"))


def numbers_things(plain: str, keyword: str, run: tuple[int, int], language: str) -> bool:
    """True if the Roman numerals at `run`, right after the noun `keyword`, are its numbers."""
    start, end = run
    noun = _singular(keyword, language)
    sure = _SURE[language].fullmatch(noun) is not None
    if not sure and _LOOSE[language].fullmatch(noun) is None:
        return False
    numerals = _NUMERALS.findall(plain[start:end])
    if not sure and language == "en" and numerals == ["IV"] and _INTO_A_VEIN.match(plain, end):
        return False
    if numerals == ["I"] and language == "en" and _A_FIRST.match(plain, end) is None:
        return False
    # "case XXX" and "model XX" leave a name out
    if sure or any(len(numeral) > 1 and numeral.strip("X") for numeral in numerals):
        return True
    # "zone I and zone II": the letter is a number beside its next
    around = f"{plain[max(0, start - _NEAR) : start]}|{plain[end : end + _NEAR]}"
    return any(
        _singular(other["noun"], language) == noun and other["numeral"].strip("X")
        for other in _NOUN_AND_NUMERAL.finditer(around)
    )


def named_by_custom(keyword: str, language: str) -> bool:
    """True if a numeral after `keyword` is its number whatever follows ("Artikel V.")."""
    return _SURE[language].fullmatch(_singular(keyword, language)) is not None


def numbered_names(text: str, language: str) -> Iterator[Candidate]:
    """The Roman numerals that no noun list settles: of an oxidation state ("Fe(III)"), of a
    Super Bowl, with a letter ("class IIa"), and a lone one before a thing ("type I error")."""
    patterns = (
        (_OXIDATION, _LEIDEN, _SUPER_BOWL, _FIRST_OF_ITS_KIND)
        if language == "en"
        else (_OXIDATION, _LEIDEN, _COMPOUND)
    )
    if language == "de":
        for match in _UP_TO.finditer(text):
            if 0 < roman_value(match["first"]) < roman_value(match["last"]):
                for group in ("first", "last"):
                    yield from _number(match[group], match.start(group))
    for pattern in patterns:
        for match in pattern.finditer(text):
            for group in pattern.groupindex:
                if match[group]:
                    yield from _number(match[group], match.start(group))
    for match in _LETTERED[language].finditer(text):
        pieces = list(_LETTERED_PIECE.finditer(match["run"]))
        if not any(piece["letter"] for piece in pieces):
            continue
        for piece in pieces:
            if piece["numeral"]:
                yield from _number(piece["numeral"], match.start("run") + piece.start("numeral"))
            else:
                words = " bis " if language == "de" else " to "
                start, end = (match.start("run") + at for at in piece.span("dash"))
                yield Candidate(
                    start, end, words, f'"{piece[0].strip()}" read as "{words.strip()}"'
                )


def _number(numeral: str, start: int) -> Iterator[Candidate]:
    value = str(_value(numeral))
    if not set(numeral) & {"L", "C"} and roman_value(numeral) != int(value):
        return  # "Phase-IIX-Studie"
    yield Candidate(
        start, start + len(numeral), value, f'Roman numeral "{numeral}" read as "{value}"'
    )


def _value(numeral: str) -> int:
    values = [_VALUES[letter] for letter in numeral]
    return sum(
        -value if any(later > value for later in values[at + 1 : at + 2]) else value
        for at, value in enumerate(values)
    )
