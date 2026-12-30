"""Chemical formulas letter by letter (#3072). Both voices say "CaCO3" as "kah ko three" and
"NO2" as "no two"; with dots between its letters, as the acronyms step writes "W.E.I.R.D", each
spells it. Capitals that no voice takes for a word ("H2SO4", "CO2") stay as printed."""

from __future__ import annotations

import re
from collections.abc import Iterator

from sci2audio.textprep.notation import Candidate

_ELEMENT_NAMES = """
He Li Be Ne Na Mg Al Si Cl Ar Ca Sc Ti Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr Rb Sr Zr Nb Mo Tc Ru
Rh Pd Ag Cd In Sn Sb Te Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta Re Os Ir Pt Au
Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa Np Pu Am Cm H B C N O F P S K V Y I W U
"""
_ELEMENT = rf"(?:{'|'.join(_ELEMENT_NAMES.split())})"
_COUNT = r"(?:\d{1,2}|[\u2080-\u2089]{1,2})"
_PART = rf"{_ELEMENT}{_COUNT}?"
_FORMULA = re.compile(
    rf"(?<![\w.@\\_])(?:{_PART}|[(\[](?:{_PART}){{1,4}}[)\]]{_COUNT}?){{2,12}}"
    r"(?![a-zA-Z_@\\]|\d|\.(?:\w|\d)|\()"
)
_LETTERS = re.compile(r"[A-Za-z]{2,}")
_NAME_BEFORE = re.compile(r"(?<![a-zA-Z])(?P<name>[A-Z][a-zA-Z]+)-\Z")
_VOWEL = re.compile(r"[aeiouAEIOU]")
# names and short forms said as words, and "SARS-CoV-2"
_SAID = frozenset(
    {"HeLa", "HeNe", "NaN", "LiPo", "CoCo", "CoV", "BiP", "NiCo", "PoP", "CrI", "BeOS", "InFO"}
)
# a word to a voice before a number: "NO2", "SO4", "PO4", "NOx", in German "KNO3", and the
# oxygen of a patient, "SaO2" and "FiO2"
_WORDS = re.compile(
    r"(?<![\w.@/\\_-])(?P<short>NO|SO|PO|KNO|SaO|FiO)(?=(?:[2-4]|[\u2082-\u2084]"
    r"|x)(?![a-zA-Z0-9_]))"
)
# an element's charge: "Na+", "Ca2+", "Fe\u00b3\u207a"
_ION = re.compile(
    r"(?<![\w.@/\\_-])(?P<short>Na|Ca|Fe|Cu|Co|Ni|Al|Li|Ti|Ag|Au|Ba|La|Ga|Ra|Pa|Mo|Se|Si|Sn|In)"
    r"(?=\d?[+\u207a]|[\u00b2-\u00b3\u2074]\u207a"
    r"|[\u2070\u00b9\u00b2\u00b3\u2074]?[\u207a])(?![+]{2})"
)
# an element that a noun names: "the Fe content", "Na-Kan\u00e4le"
_ELEMENT_OF = re.compile(
    r"(?<![\w.@/\\_-])(?P<short>Na|Ca|Fe|Cu|Ni|Ti|Ag|Ga|Mo|Si)"
    r"(?=[ -](?:ions?|atoms?|contents?|concentrations?|doping|vacanc(?:y|ies)|oxides?|electrodes?"
    r"|nanoparticles?|surfaces?|films?|wafers?|substrates?|alloys?|Ionen|Atomen?|Gehalte?"
    r"|Konzentration(?:en)?|Elektroden?|Oberfl\u00e4chen?|Kan\u00e4len?|Schicht(?:en)?"
    r"|Legierung(?:en)?)(?!\w))"
)
_SIGNS = {
    "en": {"\u2640": "female", "\u2642": "male"},
    "de": {"\u2640": "weiblich", "\u2642": "m\u00e4nnlich"},
}


# "the half-life t\u2081/\u2082", "t1/2"
_HALF = re.compile(
    r"(?<!\w)(?:[t\u03c4]|(?<=half-life )T|(?<=Halbwertszeit )T)"
    r"(?P<half>_?\{?1/2\}?|\u2081/\u2082|\u00bd)(?![\w/]|[.,]\d)"
)
# "10^\u22123 M, i.e.": of a solution
_MOLAR = re.compile(
    r"(?<![\w.,])10(?:\^\{?[\u2212-][1-9]\d?\}?"
    r"|\u207b[\u00b9\u00b2\u00b3\u2074-\u2079][\u2070\u00b9\u00b2\u00b3\u2074-\u2079]?)"
    r"(?P<short>\s?M)(?![\w/-]|\.\w)"
)
_YEARS = re.compile(r"\u00b1\s?\d+(?:[.,]\d+)?\s(?P<short>y)(?=[,;)])")
_PER_ONE = {
    "en": re.compile(
        r"\d\s?(?:[km]?eV|kJ|J|kcal|[mn\u00b5\u03bc]?g|pg|copies)(?P<short>/)"
        r"(?=(?:atom|molecule|cell|bond|ion|photon|person|plant|animal|well|dish)(?!\w))"
    ),
    "de": re.compile(
        r"\d\s?(?:[km]?eV|kJ|J|kcal|[mn\u00b5\u03bc]?g|pg|Kopien)(?P<short>/)"
        r"(?=(?:Atom|Molek\u00fcl|Zelle|Bindung|Ion|Photon|Person|Pflanze|Tier|Napf|Schale)(?!\w))"
    ),
}


# "2H\u2082 + O\u2082 \u2192 2H\u2082O": the arrow between two formulas of a reaction, which a voice
# says as "right arrow", and any "\u21cc", which it leaves out (#3095)
_CHARGE = r"[\u00b2\u00b3\u2074]?[\u207a\u207b]"
_SPECIES = (
    rf"(?:\d{{1,2}}\s?)?(?:e\u207b|(?:{_PART}|[(\[](?:{_PART}){{1,4}}[)\]]{_COUNT}?){{1,12}}(?:{_CHARGE})?)"
    r"(?:\s?\((?:aq|s|l|g)\))?"
)
_REACTION = re.compile(
    rf"(?<![\w.@/\\-])(?P<left>{_SPECIES})\s?(?P<arrow>[\u2212-]{{0,3}}[\u2192\u27f6]|-{{1,2}}>)\s?"
    rf"(?=(?P<right>{_SPECIES})(?![\w@/\\]|-\w))"
)
_BALANCE = re.compile(
    r"(?<=[A-Z\d\u2080-\u2089\u207a\u207b)\]*])\s?(?P<arrow>[\u21cc\u21cb\u21c4])\s?(?=[A-Z\d(\[])"
)
_AFTER_A_BALANCE = re.compile(
    r"[\u21cc\u21cb\u21c4][^.;:!?\u2192\n]{1,40}?(?<=[A-Z\d\u2080-\u2089\u207a\u207b)\]*])\s?"
    r"(?P<arrow>\u2192)\s?(?=[A-Z\d(\[])"
)
_PARTS = re.compile(_PART)
_GIVES = {"en": " gives ", "de": " ergibt "}
_BALANCED = {"en": " in equilibrium with ", "de": " im Gleichgewicht mit "}


def _is_compound(species: str) -> bool:
    """True for "H\u2082O", "NaCl" and "Na\u207a", but not for symbols: "C\u2081", "NP", "K"."""
    if re.search(_CHARGE, species):
        return True
    formula = re.sub(r"\A\d{1,2}\s?|\s?\([a-z]+\)\Z", "", species)
    return (
        len(_PARTS.findall(formula)) > 1 and re.search(r"[a-z\d\u2080-\u2089]", formula) is not None
    )


def reactions(text: str, language: str) -> Iterator[Candidate]:
    """The arrows of chemical reactions, also printed in pieces, before `arrows` joins those."""
    for match in _REACTION.finditer(text):
        if _is_compound(match["left"]) or _is_compound(match["right"]):
            yield _arrow(text, match, _GIVES[language])
    for match in _BALANCE.finditer(text):
        yield _arrow(text, match, _BALANCED[language])
    for match in _AFTER_A_BALANCE.finditer(text):
        if not _REACTION.search(text, match.start(), match.end() + 12):
            yield _arrow(text, match, _GIVES[language])


def _arrow(text: str, match: re.Match[str], said: str) -> Candidate:
    """The arrow of `match` read as `said`, with a space on each side."""
    start, end = match.span("arrow")
    words = said[text[start - 1].isspace() : -1 if text[end : end + 1].isspace() else None]
    return Candidate(start, end, words, f'"{match["arrow"]}" read as "{said.strip()}"')


def molar_signs(text: str) -> set[int]:
    """Where an "M" that `formula_amounts` reads as molar starts, its space counted."""
    return {match.start("short") for match in _MOLAR.finditer(text)}


def formula_amounts(text: str, language: str) -> Iterator[Candidate]:
    """A half-life's index, a concentration after a power of ten, and an amount per atom."""
    german = language == "de"
    said = " einhalb" if german else " one half"
    for match in _HALF.finditer(text):
        yield _read(match, "half", said)
    for match in _MOLAR.finditer(text):
        yield _read(match, "short", " Molar" if german else " molar")
    for match in _YEARS.finditer(text) if not german else ():
        yield _read(match, "short", "years")
    for match in _PER_ONE[language].finditer(text):
        yield _read(match, "short", " pro " if german else " per ")


def _read(match: re.Match[str], group: str, said: str) -> Candidate:
    printed = match[group].strip()
    return Candidate(*match.span(group), said, f'"{printed}" read as "{said.strip()}"')


def _spelled(letters: str) -> str:
    return ".".join(letters.upper())


def spelled_formulas(text: str) -> Iterator[tuple[int, int, str]]:
    """The letters of each formula a voice would say as a word, with dots between them."""
    for match in _FORMULA.finditer(text):
        name = match[0]
        # "SAs" and "PCs" are plurals of capitals
        if name in _SAID or name.removesuffix("s").isupper():
            continue
        # the end of a name, "LeGo-BiO"; "GaAs-AlAs" and "n-GaAs" are of formulas
        first = _NAME_BEFORE.search(text, max(0, match.start() - 24), match.start())
        if first and name.isalpha() and not _FORMULA.fullmatch(first["name"]):
            continue
        for run in _LETTERS.finditer(text, *match.span()):
            # "HCl" and "MgCl2" are spelled as they stand
            if not run[0].isupper() and _VOWEL.search(run[0]):
                yield *run.span(), _spelled(run[0])
    for pattern in (_WORDS, _ION, _ELEMENT_OF):
        for match in pattern.finditer(text):
            dot = "." if text[match.end() : match.end() + 1] == "x" else ""  # "N.O.x"
            yield *match.span("short"), _spelled(match["short"]) + dot


def sexes(text: str, language: str) -> Iterator[tuple[int, int, str]]:
    """The signs of the sexes, which the voices call "female sign" and "Frauensymbol"."""
    for at, sign in enumerate(text):
        if sign in _SIGNS[language]:
            before = "" if at == 0 or text[at - 1] in " (" else " "
            after = " " if text[at + 1 : at + 2].isalnum() else ""
            yield at, at + 1, f"{before}{_SIGNS[language][sign]}{after}"
