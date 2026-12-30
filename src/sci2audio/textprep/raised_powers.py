"""Powers after a letter, a bracket or a bar (#3060): which raised digits are one ("x" and a
raised "2"), and not a note's mark ("vitamin C" and a raised "2"), and the typed ones the
numbers step's other rules leave: "(x + y)\u00b2", "|N|\u00b3", "2x\u00b3", "log\u00b2 n"."""

from __future__ import annotations

import re
from collections.abc import Iterator
from itertools import chain

from sci2audio.textprep.notation import HATTED, SUPER_DIGIT, Candidate

_GREEK = "\u03b1-\u03c9"
_LETTERS = f"a-zA-Z{_GREEK}\u211d\u2102\u2124\u2115"
_EXPONENT = re.compile(r"[2-9]|[1-9]\d")
_SIGN = r"[=+\u2212\u00b1\u00d7\u00b7\u22c5*/<>\u2264\u2265\u2248\u2208\u2192\u2211\u222b|\u2016]"
_SIGN_BEFORE = re.compile(rf"(?:{_SIGN}|\s-)\s?\Z|(?<![{_LETTERS}])[{_LETTERS}]\(\Z")
_SIGN_AFTER = re.compile(rf"\s?(?:{_SIGN}|-\s)")
# "x", "2x", "mc", "\u03c0r": the letters a power stands on, a number before them or none
_BASE = re.compile(
    rf"(?<![\w.,])(?:\d{{1,3}})?(?:[{_LETTERS}]|(?!yr|hr|ly|ft|pt|kt|ct|cc|ac|qt|at|or|et|my)"
    rf"[a-zM{_GREEK}][crtvxyz])\Z"
)
_KNOWN = re.compile(r"(?<!\w)(?:mc|\u03c0r)\Z")
_LONE = re.compile(rf"(?<![\w.,'\u2019])[{_LETTERS}]\Z")
# a letter after one of these names a thing: "vitamin C", "type I", "Gruppe A"
_NAMED = re.compile(
    r"(?i:\b(?:vitamine?|hepatitis|types?|groups?|class|categor(?:y|ies)|plans?|factors?|figures?"
    r"|fig\.|appendix|sections?|tables?|panels?|parts?|phases?|grades?|stages?|proteins?|schools?"
    r"|options?|versions?|models?|strains?|cases?|sites?|points?|steps?|levels?|chapters?|items?"
    r"|notes?|cohorts?|arms?|samples?|experiments?|stud(?:y|ies)|typ(?:en)?|gruppen?|klassen?"
    r"|kategorien?|abbildung|abb\.|anhang|abschnitt|tabelle|tab\.|teil|phasen?|stufen?"
    r"|proteine?|variante|modelle?|stamm|fall|punkt|schritt|kapitel|probe|faktor|artikel))\s\Z"
)
_NAME_BEFORE = re.compile(r"(?<!\w)(?P<name>[^\W\d_a-z]\w+),?\s\Z")
_NO_NAME = re.compile(
    r"The|An|Our|This|That|Adjusted|Partial|Where|With|If|For|Let|Then|As|And|So|Since|Thus|Here"
    r"|Der|Die|Das|Ein|Eine|Mit|Wenn|Da|Also|F\u00fcr|Und|Aus|Wo|Hier|Sei"
)
_IN_BRACKETS = 80
# a bracket holds a sum, a product or a function's letter, and no word beside a function's name
_WORD = re.compile(r"(?!sin|cos|tan|log|exp|min|max|det|var|mod)[^\W\d_]{3,}", re.IGNORECASE)
_BARRED = r"\|[^|\s](?:[^|\n]{0,40}[^|\s])?\|"
_BARS = re.compile(rf"{_BARRED}\Z")

_NOT_ONE = "\u00b2\u00b3\u2074-\u2079"
_RAISED = f"(?:[{_NOT_ONE}]|[\u00b9{_NOT_ONE}][\u2070\u00b9{_NOT_ONE}])"
_END = r"(?![\w\u207a\u207b^\u2070\u00b9\u00b2\u00b3\u2074-\u2079])"
_AFTER_BRACKET = re.compile(rf"\)(?P<exp>{_RAISED}){_END}")
_AFTER_BARS = re.compile(rf"{_BARRED}(?P<exp>{_RAISED}){_END}")
# "|V|^2", "|x|^{-1}", "|x|^p": after bars no rule for a typed power has a letter to stand on
_TYPED = r"[+\u2212-]?(?:\d{1,3}(?:[.,]\d{1,2})?|[a-z])"
_TYPED_AFTER_BARS = re.compile(
    rf"{_BARRED}(?P<exp>\^(?:\{{{_TYPED}\}}|{_TYPED}))(?![\w^{{\u207a\u207b]|[.,]\d)"
)
_AFTER_NUMBER = re.compile(rf"(?<![\w.,^/])\d{{1,3}}[abcknpqrtuvwxyz](?P<exp>{_RAISED}){_END}")
_OF_A_FUNCTION = re.compile(r"\b(?:sin|cos|tan|log|ln)(?P<exp>[\u00b2\u00b3])(?=\s?[(\w])")
# "x\u00b2y", "2x\u00b3z", "\u03c3\u00b2y": a letter follows, so the power stands inside a product
# or before an index. No unit's: "W/m\u00b2K", "5 A\u00b2s"; "\u03b7\u00b2" is an effect's size
_BEFORE_A_LETTER = re.compile(
    rf"(?:(?<![\w.,/^\u00b7\u22c5])|(?<=[\u00b2\u00b3])|(?<![\w.,^])\d{{1,3}})"
    rf"(?!H\u00b2O|\u03b7\u00b2)[a-ln-zA-Z{_GREEK}](?P<exp>[\u00b2\u00b3\u2074-\u2079])"
    # one letter, also with a hat ("\u03c3\u00b2\u00db", #3098), a product of variables or a
    # function, and no word: the rules for "Phase I" and "Kapitel I" find none glued to a digit
    # on the first run
    rf"(?=(?:[a-zA-Z{_GREEK}]|[abcnuvxyz{_GREEK}]{{2,3}}|sin|cos|tan|log|ln|exp|adj|d[xtyrz])"
    rf"(?![a-zA-Z{_GREEK}\d_])|[{HATTED}](?![a-zA-Z{_GREEK}\d_'\u2019])"
    r"|[\u2090-\u209c\u1d62-\u1d65\u2c7c])"
)
_AFTER_AN_AMOUNT = re.compile(r"\d\s[A-Zdhs]\Z")
# "x^2y^2", "a^{3}b", "3x^2y"; "e^2x" may be meant as "e^{2x}" and stays
_TYPED_BEFORE_A_LETTER = re.compile(
    rf"(?:(?<![\w.,/^\u00b7\u22c5\\])|(?<=[a-zA-Z{_GREEK}]\^[2-9])|(?<=[a-zA-Z{_GREEK}]\^\{{[2-9]\}})"
    rf"|(?<![\w.,/^])\d{{1,3}})[a-df-ln-zA-Z{_GREEK}]"
    rf"(?P<exp>\^(?:[2-9]|\{{[2-9]\}}))(?=[a-zA-Z{_GREEK}](?:\^[\d{{]|(?![\w^/{{])))"
)
_LAST_TYPED = re.compile(
    rf"[a-zA-Z{_GREEK}](?P<exp>\^(?:\d{{1,2}}|\{{\d{{1,2}}\}}))(?![\w^{{}}/]|[.,]\d)"
)
# the last letter of "x\u00b2y\u00b2", right after a power read: a second run finds it alone (#3083)
_LAST_OF_A_PRODUCT = re.compile(
    rf"(?!H\u00b2O|\u03b7\u00b2)[a-zA-Z{_GREEK}]"
    r"(?P<exp>[\u207a\u207b]?[\u2070\u00b9\u00b2\u00b3\u2074-\u2079]+)(?![\w\u207a\u207b\u2070\u00b9\u00b2\u00b3\u2074-\u2079])"
)


# "a C\u00b2 function", "f is C\u00b9", "C\u00b9(\u03a9)": how often a function can be derived,
# no power; "C^{1,1}" is one by its comma
# (#3074)
_CLASS = re.compile(
    r"(?<![\w.,/^])C(?P<exp>[\u2070\u00b9\u00b2\u00b3\u2074-\u2079]|\^(?:[0-9k\u221e]"
    r"|\{[0-9k\u221e](?:,\s?[\w\u221e])?\}))"
    r"(?![\w^])"
)
_OF_A_CLASS = re.compile(
    r"[ -](?:functions?|maps?|mappings?|curves?|surfaces?|diffeomorphisms?|smooth(?:ness)?"
    r"|regularity"
    r"|norms?|manifolds?|bound(?:ary|aries)|paths?|class|continu\w+|solutions?|vector fields?"
    r"|Funktion(?:en)?|Abbildung(?:en)?|Kurven?|Norm|Fl\u00e4chen?|L\u00f6sung(?:en)?"
    r"|Diffeomorphismus|Rand"
    r"|Mannigfaltigkeit(?:en)?)(?!\w)|\((?:\[|[\u03a9\u211dUK]\)?|\\bar)"
)
_CLASS_BEFORE = re.compile(
    r"(?:\b(?:class|Klasse|smoothness|piecewise|st\u00fcckweise|locally|lokal)"
    r"|(?<!\w)[f-hu-w\u03c6\u03c8\u03b3] (?:is|be|are|ist|sei)(?: (?:also|only|even|auch|nur"
    r"|sogar|in))?"
    r"|\b(?:functions?|maps?|curves?|Funktion|Abbildung|Kurve|boundary) (?:is|be|are|ist|sei)) \Z"
)
_G_IS = re.compile(r"(?<!\w)[f-hu-w\u03c6\u03c8\u03b3] \Z")
_GOES_ON = re.compile(r"\s?[+\u2212*/=<>\u00b7\u22c5-]")


def function_classes(text: str, language: str) -> Iterator[Candidate]:
    """The class of a smooth function, "C\u00b9" as "C 1" and "C^\u221e" as "C infinity"."""
    endless = "unendlich" if language == "de" else "infinity"
    for match in _CLASS.finditer(text):
        before = (max(0, match.start() - 24), match.start())
        named = (
            "," in match["exp"]
            or _OF_A_CLASS.match(text, match.end())
            or (
                not _GOES_ON.match(text, match.end())
                and (
                    _CLASS_BEFORE.search(text, *before)
                    or (
                        language == "de"
                        and re.match(
                            r" (?:ist|sei|sind)(?!\w)", text[match.end() : match.end() + 6]
                        )
                        and _G_IS.search(text, *before)
                    )
                )
            )
        )
        if named:
            words = f" {exponent_printed(match).replace(chr(0x221E), endless)}"
            yield Candidate(*match.span("exp"), words, f'class "{match[0]}" read as "C{words}"')


def is_power(text: str, start: int, end: int) -> bool:
    """True if the raised digits at `start` to `end` are a power of the letter, the bracket or
    the bars before them, and no mark of a note or a source."""
    if not _EXPONENT.fullmatch(text, start, end) or text[end : end + 1].isdigit():
        return False
    before = text[max(0, start - _IN_BRACKETS) : start]
    if before.endswith(")"):
        return _holds_maths(before, len(before) - 1)
    if before.endswith("|"):
        return _BARS.search(before) is not None
    base = _BASE.search(before)
    if base and (_SIGN_BEFORE.search(before[: base.start()]) or _SIGN_AFTER.match(text, end)):
        return not _NAMED.search(before[: base.start()])
    if _KNOWN.search(before) and text[start:end] == "2":
        return True
    lone = _LONE.search(before)
    if lone is None or text[start:end] not in ("2", "3", "4"):
        return False
    ahead = before[: lone.start()]
    if _NAMED.search(ahead):
        return False
    if lone[0] in "aABCD":
        return False
    name = _NAME_BEFORE.search(ahead)
    return not (lone[0].isupper() and name and _NO_NAME.fullmatch(name["name"]) is None)


def _holds_maths(text: str, close: int) -> bool:
    """True if the bracket that closes at `close` holds a sum or a function's argument."""
    depth = 0
    for at in range(close, max(-1, close - _IN_BRACKETS), -1):
        depth += (text[at] == ")") - (text[at] == "(")
        if depth == 0:
            inside = text[at + 1 : close]
            of_a_function = re.search(rf"(?<![^\W_])(?:[{_LETTERS}]|sin|cos|log)\Z", text[:at])
            return not _WORD.search(inside) and bool(
                re.search(rf"{_SIGN}|\s-\s", inside) or (of_a_function and inside)
            )
    return False


def exponent_printed(match: re.Match[str]) -> str:
    """The exponent of one of the `closed_powers`, its raised digits as plain ones."""
    printed = match["exp"].removeprefix("^").strip("{}")
    return "".join(SUPER_DIGIT.get(c, c) for c in printed)


def closed_powers(text: str) -> Iterator[re.Match[str]]:
    """The typed powers after a bracket, bars, a number's letter or a function's name; the
    group `exp` is the exponent."""
    for match in _AFTER_BRACKET.finditer(text):
        if _holds_maths(text, match.start()):
            yield match
    for pattern in (_AFTER_BARS, _AFTER_NUMBER, _OF_A_FUNCTION):
        yield from pattern.finditer(text)
    if "|^" in text:
        yield from _TYPED_AFTER_BARS.finditer(text)
    for match in chain(_BEFORE_A_LETTER.finditer(text), _TYPED_BEFORE_A_LETTER.finditer(text)):
        if not _AFTER_AN_AMOUNT.search(text, max(0, match.start("exp") - 4), match.start("exp")):
            yield match
            last = _LAST_OF_A_PRODUCT.match(text, match.end("exp")) or _LAST_TYPED.match(
                text, match.end("exp")
            )
            if last:
                yield last
