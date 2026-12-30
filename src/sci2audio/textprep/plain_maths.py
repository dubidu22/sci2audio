"""Formulas typed in plain text (#3038): "a * b", "x**2", "2^n", "A^T", "n/2", "dy/dx", "5 +/- 2"
and "an m x n matrix". The voices do not say these signs as maths: "n/2" was heard as "n two".

Only a sign whose neighbours leave one meaning is read: a letter or a number on its own on each
side. "HLA-A*02", "x/y plane", "S/N", "w/o", "x^k" (often the k-th step) and "R^n" stay as
printed."""

from __future__ import annotations

import re
from collections.abc import Iterator

from sci2audio.textprep.fractions_in_context import fractions_in_context
from sci2audio.textprep.letter_fractions import fractions_of_letters
from sci2audio.textprep.notation import OVER_DE, OVER_EN, Candidate, plain_letters, unit_follows
from sci2audio.textprep.short_forms import ShortForm

_WORDS = {
    "en": {
        **{"sized": " by "},
        **{"times": " times ", "over": " over ", "power": " to the power of ", "minus": "minus "},
        **{
            "transpose": " transposed",
            "either": "plus or minus",
            "by": " by ",
            "partial": "partial",
        },
    },
    "de": {
        **{"sized": " mal "},
        **{"times": " mal ", "over": " durch ", "power": " hoch ", "minus": "minus "},
        **{"transpose": " transponiert", "either": "plus minus", "by": " nach ", "partial": "del"},
    },
}
_SQUARES = {"en": {"2": " squared", "3": " cubed"}, "de": {"2": " Quadrat"}}

_GREEK = "\u03b1-\u03c9"
# no "w" ("w/2 eggs") nor "c", and of the capitals none that numbers a unit or a flu ("A/2")
_DIVIDED = rf"(?:pi|[abdghkmnpqrtxyz{_GREEK}NLT])"
_DIVISOR = rf"(?:[nkpqxyzrftNKT{_GREEK}]|(?<=\b1/)e)"  # but "Principles, 9/e" is an edition
_NOT_IN_A_WORD = r"(?<![\w/.^*\\|\])}'\u2019-])"

_TIMES = re.compile(
    # "3 * 4", "3*4"; "a * b", "2 * (n + 1)"; but "5 * p < 0.05" is a legend's star
    r"(?<![\w.,])(?<!(?<!\d)\*)\d+(?:[.,]\d+)?(?P<numbers>\s?\*\s?)(?=\d)"
    r"|(?:(?<!\w)[^\W_]{1,2}|\d|[)\]])(?P<spaced>\s\*\s)"
    r"(?!p\s?(?:[<=\u2264]|less|equals|kleiner|gleich))(?=[^\W\d_]{1,2}(?!\w)|\d|\()"
    r"|(?<![\w*-])[a-zA-Z](?P<letters>\*)(?=[a-zA-Z](?![\w*]))"
)
_POWER = re.compile(
    r"(?:(?<![\w^*.])(?P<letter>[a-zA-Z])|(?<![\w^*])\d+)"
    r"(?P<power>\*\*(?P<sign>[\u2212-]?)(?P<exponent>\d{1,3}|[a-zA-Z]))(?![\w*^(/]|[.,]\d)"
)
# "0^\u00c2" is "0^A-hat" after a first run
_MARKS_SAID = "|".join(sorted({*OVER_EN.values(), *OVER_DE.values()}))
_LETTER_POWER = re.compile(
    r"(?:(?<![\w^*.,])(?:\d{1,3}|[aeqrxyz])|\))"
    r"(?P<power>\^(?:\{(?P<braced>[\u2212-]?[a-zA-Z])\}|\((?P<paren>[\u2212-]?[a-zA-Z])\)"
    rf"|(?P<bare>[\u2212-]?[a-zA-Z])))(?!-(?:{_MARKS_SAID})(?!\w))"
    r"(?![\w^({/]|[.,]\d|\s(?:squared|cubed|to\sthe\spower|Quadrat|hoch)\b)"
)
# "x^0.5", "Re^0.5", "t^-1.5": the exponent is left as printed for the numbers step (#3047)
_NUMBERS_OF_A_FLOW = r"(?:Re|Nu|Pr|Ra|Gr|Pe|Sc|Sh|We)"
_BROKEN_POWER = re.compile(
    rf"(?:(?<![\w^*.,\\])(?<!\d[ \u00a0])(?<!\bper )(?<!\bpro )(?<!\bje )(?:[a-zA-Z{_GREEK}]"
    rf"|{_NUMBERS_OF_A_FLOW}|\d{{1,3}})|(?<![\w.,\u2212-])[1-9]\d{{0,2}}(?:[.,]\d+)?[xX]10)"
    r"(?P<power>\^(?P<sign>[\u2212-]?))"
    r"(?P<exponent>\d{1,2}[.,]\d{1,3})(?![\w^*(/:\u00b7\u22c5\u2013-]|[.,]\d)"
)
# "2 kg m^-1,5" and "2 m/s^1,5" are one unit
_UNITS_BEFORE = re.compile(r"\d[ \u00a0]?(?:[^\W\d_]{1,3}[ \u00a0\u00b7\u22c5/])+\Z")
_FLOW_POWER = re.compile(
    rf"(?<![\w^*.,\\]){_NUMBERS_OF_A_FLOW}(?P<power>\^(?P<sign>[\u2212-]?))"
    r"(?P<exponent>\d)(?![\w^*(/]|[.,]\d)"
)
# "E = mc\u00b2", "\u03c0r\u00b2": the square goes on the last letter; "yr\u00b2" is a unit
_PRODUCT_POWER = re.compile(
    rf"(?<![a-zA-Z{_GREEK}/])(?!yr|hr|ly|ft|pt|kt|ct|cc|ac|qt)"
    rf"[a-zM{_GREEK}][crtvxyz](?P<power>[\u00b2\u00b3])(?!\w)"
)
_FUNCTION = r"(?:sin|cos|tan|cot|sec|csc|sinh|cosh|tanh|log|ln)"
# "(a + b)^2", "f(x)^2", "sin^2 x"; what a note's mark may follow is no base: "(Smith)^2" (#3090)
_CLOSED_POWER = re.compile(
    rf"(?:(?P<bracket>[)\]])|(?<![\w\\])(?!(?<=[a-z]/)sec){_FUNCTION})"
    r"(?P<power>\^(?:\{(?P<braced>[\u2212-]?\d{1,3})\}|\((?P<paren>[\u2212-]?\d{1,3})\)"
    r"|(?P<bare>[\u2212-]?\d{1,3})))"
    r"(?![\w^({]|[.,]\d|\s(?:squared|cubed|to\sthe\spower|Quadrat|hoch)\b)"
)
# "sin\u00b2 2x", "tan\u00b3 x"
_FUNCTION_POWER = re.compile(
    # "2 m per sec\u00b2 here" is a second's
    rf"(?<![\w\\])(?!(?<=per )sec|(?<=[a-z]/)sec|sec.\s[^\W\d_]{{2}})"
    rf"{_FUNCTION}(?P<power>[\u00b2\u00b3])"
    r"(?=\s?[\w(])"
)
# "t\u00b2/2", "x^2/2": both signs at once, since the line keeps the square from being read (#3108)
_SQUARE_OVER = re.compile(
    rf"(?<![\w/.^])(?<!\d\s)(?!m){_DIVIDED}(?:(?P<power>[\u00b2\u00b3])(?P<over>/)(?=\d{{1,3}}(?![\w/]|[.,]\d))"
    # "x^2/3" may be x to the two thirds
    r"|(?P<two>\^2)/(?=\d{0,2}[02468](?![\w/]|[.,]\d))|(?P<three>\^3)/(?=[369](?![\w/]|[.,]\d)))"
)
_OPERATOR = re.compile(
    r"[+\u2212\u00b1\u00b7*/\u2215\u221a^]|\s-\s|[=<>]|(?<![\w-])(?:\d|[a-z])-(?:\d|[a-z])(?![\w-])"
)
_LOOK_BRACKET = 120
_TRANSPOSE = re.compile(r"(?:(?<![\w^*.])[A-Zuvwxyb]|[)\]])(?P<short>\^(?:T|\{T\}))(?![\w^({])")
_OVER_A_NUMBER = re.compile(
    rf"(?:{_NOT_IN_A_WORD}(?:\d{{0,2}}(?=\u03c0))?{_DIVIDED}|(?<=[\w)][)\]]))(?P<over>/)"
    r"(?=(?:[2-9]|[1-9]\d{1,2})(?P<end>)(?![\w/%\u00b0^*(]|[.,:-]\d|,\s?(?:\.\.|\u2026))"
    # "(-b \u00b1 \u221ad)/2a", "b/2a" (#3110); "/2h" and "/2s" are a time's
    r"|[2-9][abcnpqrxyz\u03c0\u03c3\u03bb](?![\w/]))"
)
_NUMBER_OVER = re.compile(
    rf"(?<![\w/.,:^*\u2013-])\d{{1,2}}(?P<over>/)(?={_DIVISOR}(?!\w|[/(.]\S|-(?!noise|Rauschen)|\*))"
)
_LETTERS_OVER = re.compile(
    rf"{_NOT_IN_A_WORD}(?:k(?=/[nN])|n(?=/[kNK])|K(?=/N)|p(?=/q))(?P<over>/)"
)
_DERIVATIVE = re.compile(
    rf"(?<![\w/])(?P<d>[d\u2202])(?P<of>[a-zA-Z{_GREEK}]?)/(?P=d)(?P<by>[a-zA-Z{_GREEK}])(?![\w/])"
)
_DIVISION = re.compile(
    r"(?<=[\w)\]}'\u2032])\s?\u2215\s?(?=[\w(\[{\u221a\u2202-])"
)  # a fraction (#3089)
_PLUS_OR_MINUS = re.compile(
    r"(?<![^\s(\[])(?P<short>\+/?[\u2212-])(?=\s?\d|\s(?:SD|SEM|SE|CI|[a-z](?!\w)))"
)
_ANY_SIGN = re.compile(r"[*^/\u2215\u00b2\u00b3]|\+[\u2212-]| x ")
_THINGS = (
    r"(?:matri(?:x|ces|zen)|arrays?|grids?|tables?|tensors?|identity|blocks?|sub-?matri(?:x|ces)"
    r"|Matri(?:x|zen)|Tabellen?|Gitter|Einheitsmatrix)"
)
_SIDE = r"(?:[a-zA-Z]|\d{1,4})"
_SIZE = re.compile(rf"(?<![\w.*/^-]){_SIDE}(?: x {_SIDE})+(?=[ -](?:[a-z]+ )?{_THINGS}(?!\w))")


def plain_maths(text: str, language: str) -> list[ShortForm]:
    """The signs of the formulas typed in `text`, in words, none over another."""
    if not _ANY_SIGN.search(text):
        return []
    text = plain_letters(text)
    kept: list[ShortForm] = []
    for form in sorted([*_read(text, language), *fractions_in_context(text, language)]):
        if not kept or kept[-1].end <= form.start:
            kept.append(form)
    return kept


def typed_powers(text: str, language: str) -> Iterator[Candidate]:
    """The powers whose exponent is read with its sign ("x**2", "x^0,5"), for the numbers step:
    the abbreviations step never touches a digit."""
    if not _ANY_SIGN.search(text):
        return
    text = plain_letters(text)
    words, squares = _WORDS[language], _SQUARES[language]
    found = []
    for match in _POWER.finditer(text):
        square = squares.get(match["exponent"]) if match["letter"] and not match["sign"] else None
        plain = words["power"] + words["minus"] * bool(match["sign"]) + match["exponent"]
        found.append((*match.span("power"), square or plain))
    for match in _BROKEN_POWER.finditer(text):
        whole, comma, broken = match["exponent"].partition(",")
        if not comma or language != "de":
            continue  # "0,5" is no number right after "^" on the first run
        units = _UNITS_BEFORE.search(text, max(0, match.start() - 16), match.start())
        if not (units and unit_follows(text, units.start() + 1, language)):
            minus = words["minus"] * bool(match["sign"])
            said = f"{words['power']}{minus}{whole} Komma {' '.join(broken)}"
            found.append((match.start("power"), match.end("exponent"), said))
    for match in _CLOSED_POWER.finditer(text):
        if match["bracket"] and not _holds_maths(text, match.start()):
            continue
        exponent = match["braced"] or match["paren"] or match["bare"]
        number = exponent.lstrip("\u2212-")
        plain = words["power"] + words["minus"] * (number != exponent) + number
        found.append((*match.span("power"), squares.get(exponent) or plain))
    for match in _SQUARE_OVER.finditer(text):
        raised = "2" if match["power"] == "\u00b2" or match["two"] else "3"
        said = (squares.get(raised) or words["power"] + raised) + words["over"]
        start = match.start("power" if match["power"] else match.lastgroup or 0)
        found.append((start, match.end(), said))
    for match in _FUNCTION_POWER.finditer(text):
        raised = "2" if match["power"] == "\u00b2" else "3"
        said = squares.get(raised) or words["power"] + raised
        glued = text[match.end() : match.end() + 1].isalnum()
        found.append((*match.span("power"), said + " " * glued))
    for match in _PRODUCT_POWER.finditer(text):
        if match["power"] == "\u00b3" and "3" not in squares:
            found.append((*match.span("power"), f"{words['power']}3"))
    for start, end, said in found:
        yield Candidate(start, end, said, f'power "{text[start:end]}" read as "{said.strip()}"')


def _read(text: str, language: str) -> Iterator[ShortForm]:
    words = _WORDS[language]
    for match in _TIMES.finditer(text):
        yield ShortForm(*match.span(match.lastgroup or 0), words["times"])
    for match in _LETTER_POWER.finditer(text):
        exponent = match["braced"] or match["paren"] or match["bare"]
        base, letter = match.group()[0], exponent[-1]
        if not base.isdigit() and base not in "e)" and letter not in "nmp":
            continue
        if letter == "T" and not base.isdigit():
            continue
        minus = words["minus"] * (len(exponent) > 1)
        yield ShortForm(*match.span("power"), words["power"] + minus + letter)
    for pattern in (_BROKEN_POWER, _FLOW_POWER):
        for match in pattern.finditer(text):
            said = words["power"] + words["minus"] * bool(match["sign"])
            if "," not in match["exponent"]:
                yield ShortForm(*match.span("power"), said)
    for match in _PRODUCT_POWER.finditer(text):
        square = _SQUARES[language].get("2" if match["power"] == "\u00b2" else "3")
        if square:
            yield ShortForm(*match.span("power"), square)
    for match in _TRANSPOSE.finditer(text):
        yield ShortForm(*match.span("short"), words["transpose"])
    for match in _OVER_A_NUMBER.finditer(text):
        if not unit_follows(text, match.end("end"), language):
            yield ShortForm(*match.span("over"), words["over"])
    for pattern in (_NUMBER_OVER, _LETTERS_OVER):
        for match in pattern.finditer(text):
            yield ShortForm(*match.span("over"), words["over"])
    for match in _DIVISION.finditer(text):
        yield ShortForm(*match.span(), words["over"])
    for start, end, said in fractions_of_letters(text, language):
        yield ShortForm(start, end, said)
    for match in _DERIVATIVE.finditer(text):
        d = "d" if match["d"] == "d" else words["partial"]
        of = f"{d} {match['of']}".strip()
        yield ShortForm(*match.span(), f"{of}{words['by']}{d} {match['by']}")
    for match in _PLUS_OR_MINUS.finditer(text):
        glued = text[match.end() : match.end() + 1].isdigit()
        yield ShortForm(*match.span("short"), words["either"] + " " * glued)
    for match in _SIZE.finditer(text):
        for sign in re.finditer(r" x ", match.group()):
            at = match.start() + sign.start()
            yield ShortForm(at, at + 3, words["sized"])


def _holds_maths(text: str, end: int) -> bool:
    """True if the bracket that closes at `end` holds an operator or one letter."""
    opened, closing = 0, text[end]
    opening = "(" if closing == ")" else "["
    for at in range(end, max(-1, end - _LOOK_BRACKET), -1):
        opened += (text[at] == closing) - (text[at] == opening)
        if not opened:
            inside = text[at + 1 : end].strip()
            return (len(inside) == 1 and inside.isalpha()) or _OPERATOR.search(inside) is not None
    return False
