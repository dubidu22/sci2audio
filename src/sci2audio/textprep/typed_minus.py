"""A minus typed as a hyphen or an en dash (#3105): "n - 1", "(x - y)^2", "y = a-b", "y = -x".

Both voices say the minus sign and leave the hyphen out, so "n - 1" was heard as "n one". A dash
stands between two operands in a range and a compound too ("Lanes A - B", "x-y plane"), so it is
read only where the rest of the formula shows it is one."""

from __future__ import annotations

import re
from collections.abc import Iterator

_GREEK = "\u03b1-\u03c9\u0393\u0394\u0398\u039b\u03a3\u03a6\u03a8\u03a9"
_LETTER = rf"[a-zA-Z{_GREEK}]"
_INSIDE = r"[^()\[\]\n]{1,24}"
_FUNCTION = (
    r"(?:sin|cos|tan|log|ln|exp|max|min|det|tr|Var|Cov|Pr)\s?(?:\(" + _INSIDE + r"\)|[a-z](?!\w))"
)
_CALL = rf"{_LETTER}(?:\({_INSIDE}\)|\[{_INSIDE}\])"
_SYMBOL = (
    rf"(?:(?:\d{{1,4}}(?:[.,]\d+)?)?{_LETTER}|[A-Z]?\u0394[A-Z]|[\u03bb\u03bc][A-Z]|\d{{1,2}}[abcxyz]{{2,3}})(?:_\{{\w{{1,3}}\}}|_\w{{1,2}}|[\u2080-\u2089]{{1,3}})?"
    r"['\u2032]?(?:\^\{[\u2212-]?\w{1,2}\}|\^\w|[\u00b2\u00b3])?"
)
_NUMBER = r"\d{1,6}(?:[.,]\d{1,6})?"
_GROUP = rf"\({_INSIDE}\)"
_TERM = rf"(?:{_FUNCTION}|{_CALL}|{_SYMBOL}|{_NUMBER}|{_GROUP})(?!\w)"
_JOINT = r"(?: [-+\u2212\u2013*/\u00b7\u00d7] |[-+\u2212\u2013*/\u00b7])"
_A_FUNCTION = re.compile(rf"{_CALL}|{_FUNCTION}")
_CHAIN = re.compile(rf"(?<![\w.,:'\u2019/&?=^_\\\u2212\u2013-]){_TERM}(?:{_JOINT}{_TERM}){{1,11}}")
_AFTER_EQUALS = re.compile(rf"(?<=[=<>\u2264\u2265\u2248])\s?{_TERM}(?:{_JOINT}{_TERM}){{1,11}}")
_PART = re.compile(rf"(?P<joint>{_JOINT})|(?P<term>{_TERM})")
# "Chapter 1 - X = 3", "Team A - B = 3 goals": a label's, but "Then 1 - x = 3" is none
_LABEL_BEFORE = re.compile(
    r"\b(?!(?:Here|Then|So|Now|Thus|Hence|And|But|If|Since|With|Let|Take|Where|When|For|That|Hier"
    r"|Dann|Also|Wenn|Da|Mit|Sei|Nun|Aus|F\u00fcr)\s)"
    r"(?:[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc]+|chapter|section|step|figure|table|part|study"
    r"|experiment|case|phase|day|week|team|group|type|lane|panel|class|grade)s?\.?\s\Z"
)
_EQUALS_BEFORE = re.compile(r"(?:[=<>\u2264\u2265\u2248]\s?)\Z")
_EQUALS_AFTER = re.compile(r"\s?[=<>\u2264\u2265\u2248]")
_IN_A_LINK = re.compile(r"(?:[?&]\S*|://\S*)\Z")
# a statistic's own letter after a dash: "Group A - n = 12", "(n = 12 - p = 0.03)"
_REPORTED = re.compile(r"[nNpPrRtFdz]\Z")
_WORD_NEXT = re.compile(r"\s[^\W\d_]{2}")
_A_THING = re.compile(
    r"[ -](?:planes?|ax[ie]s|directions?|coordinates?|space|chromosomes?|diagrams?|plots?|Ebenen?"
    r"|Achsen?|Richtung|Koordinaten|Diagramme?)(?!\w)"
)
_BEFORE_A_GROUP = re.compile(rf"(?:[=<>+*/\u00b7\u2212]\s?|(?<!\w){_LETTER}|[)\]])\Z")
_AFTER_A_GROUP = re.compile(r"\s?[\^*/!\u00b2\u00b3\u00b7]|[(\[]|\s[+=<>]")
_WHOLE_GROUP = re.compile(rf"(?P<open>[(\[])(?P<in>{_TERM}(?:{_JOINT}{_TERM}){{1,7}})[)\]]")
_A_SUBSCRIPT = re.compile(r"[_\u2080-\u2089]")
_A_POWER = re.compile(r"[\^\u00b2\u00b3]")
_ROMAN = frozenset("ivxIVX")
_PANELS = frozenset("abcdefghABCDEFGH")
# "n - 1", and glued where no unit's power is meant ("kg m-1")
_ONE_LESS = re.compile(
    r"(?<![\w.,:'\u2019/&?=_\\\u2212\u2013-])(?:[nN](?P<n> [-\u2013] )\d|n(?P<two>[-\u2013])2"
    r"|(?:[nijk]|(?:(?<=time )|(?<=step )|(?<=Zeitpunkt )|(?<=Schritt ))t)(?P<glued>[-\u2013])1"
    r"|[ijkmt](?P<spaced> [-\u2013] )1)(?![\w:/\u2013-]|[.,]\d)"  # "k-1/2" is a fraction's
)
_REST_OF_ONE = re.compile(
    r"(?<![\w.,:/\u2212\u2013-])(?<!\b[Ff]igure )(?<!\b[Tt]able )(?<!\b[A-Z][a-z]{2}\. )"
    r"(?<!\bStep )1(?P<dash> [-\u2013] |[-\u2013])"
    r"[pq\u03b1\u03b2\u03b4\u03b5\u03c1](?:\^2|\u00b2)?(?![\w-]|\s?[=<>])"
)
_GREEK_OF_A_NAME = re.compile(r"(?:[A-Z]{2}\w*|[Ii]nterleukin|[Ii]ntegrin)\s\Z")
_NAMED = r"(?:sin|cos|tan|log|ln|exp|sinh|cosh|tanh|erf|arctan)"
# "y = -x", "f(-x)", "exp(-x)", "(-b + c)", "[-a, a]", "(-\u221e, 0]", "the -log(p) value"
_OF_A_LETTER = re.compile(
    rf"(?:(?:[=<>\u2264\u2265\u2248]\s?|(?<!\w)(?:{_LETTER}|{_NAMED})\()(?P<short>[-\u2013])(?={_LETTER}(?![\w-]))"
    rf"|(?<=[(\[])(?P<first>[-\u2013])(?={_LETTER}\s[-+\u2212\u00b1]\s|(?P<end>{_LETTER}),\s?(?P=end)[)\]]|\u221e)"
    rf"|(?<=\s)(?P<infinite>[-\u2013])(?=\u221e|{_NAMED}(?:_?\d+)?\(|[a-z{_GREEK}]\s[=<>\u2264\u2265]\s))"
)
# "|a - b|", "\u2016x - y\u2016"
_BARS = re.compile(
    rf"(?<![\w|\u2016])(?P<open>[|\u2016]{{1,2}})(?P<in>{_TERM}(?:{_JOINT}{_TERM}){{1,7}})(?P=open)(?![\w|\u2016])"
)
# "x_{t-1}", "a_{i,j-1}"
_AN_INDEX = re.compile(r"[_^]\{(?:\w(?:[-+\u2013]\d)?,?){1,4}\}")
_IN_AN_INDEX = re.compile(r"(?<=[a-zA-Z])[-\u2013](?=\d)")


def typed_minus(text: str) -> Iterator[tuple[int, int, str]]:
    """Each dash that is a minus, as its start, end and words."""
    if "-" not in text and "\u2013" not in text:
        return
    found = {
        span for find in (_chains, _groups, _between_bars, _by_themselves) for span in find(text)
    }
    for start, end in sorted(found):
        yield start, end, " minus "
    for match in _OF_A_LETTER.finditer(text):
        if not _linked(text, match.start()):
            yield *match.span(_named(match)), "minus "


def _named(match: re.Match[str]) -> str:
    """The group of the dash that matched; "end" is only the interval's letter."""
    return next(name for name in ("short", "first", "infinite") if match[name])


def _linked(text: str, at: int) -> bool:
    return _IN_A_LINK.search(text, max(0, at - 200), at) is not None


def _chains(text: str) -> Iterator[tuple[int, int]]:
    for pattern in (_CHAIN, _AFTER_EQUALS):
        for match in pattern.finditer(text):
            if _linked(text, match.start()) or _A_THING.match(text, match.end()):
                continue
            terms, joints = _parts(text, *match.span())
            if _is_a_formula(text, match.start(), match.end(), terms, joints):
                yield from _minuses(text, terms, joints)


def _groups(text: str) -> Iterator[tuple[int, int]]:
    """The dashes of a bracket that holds one formula: "(x-y)/2", "E[X - Y]", "(n - 1)"."""
    for match in _WHOLE_GROUP.finditer(text):
        terms, joints = _parts(text, *match.span("in"))
        said = [text[slice(*term)] for term in terms]
        shown = _AFTER_A_GROUP.match(text, match.end()) or (
            _BEFORE_A_GROUP.search(text, max(0, match.start() - 3), match.start())
        )
        spaced = all(end - start > 1 for start, end in joints)
        if shown or (spaced and not _PANELS & set(said) and not _all_roman_or_capital(said)):
            yield from _minuses(text, terms, joints)


def _between_bars(text: str) -> Iterator[tuple[int, int]]:
    for match in _BARS.finditer(text) if "|" in text or "\u2016" in text else ():
        yield from _minuses(text, *_parts(text, *match.span("in")))
    for match in _AN_INDEX.finditer(text):
        yield from (dash.span() for dash in _IN_AN_INDEX.finditer(text, *match.span()))


def _by_themselves(text: str) -> Iterator[tuple[int, int]]:
    for match in _ONE_LESS.finditer(text):
        yield match.span(match.lastgroup or 0)
    for match in _REST_OF_ONE.finditer(text):
        if not _GREEK_OF_A_NAME.search(text, max(0, match.start() - 16), match.start()):
            yield match.span("dash")


_Spans = list[tuple[int, int]]


def _parts(text: str, start: int, end: int) -> tuple[_Spans, _Spans]:
    """The operands from `start` to `end` and the signs between them."""
    terms: _Spans = []
    joints: _Spans = []
    at = start + (text[start] == " ")
    while at < end and (part := _PART.match(text, at, end)):
        # an operand and a sign take turns, so "-" after a sign is never one
        (terms if part["term"] else joints).append(part.span())
        at = part.end()
    return terms, joints


def _is_a_formula(text: str, start: int, end: int, terms: _Spans, joints: _Spans) -> bool:
    if _EQUALS_BEFORE.search(text, max(0, start - 2), start + 1):
        return True
    said = [text[slice(*term)] for term in terms]
    if _EQUALS_AFTER.match(text, end):
        labelled = _LABEL_BEFORE.search(text, max(0, start - 24), start)
        return labelled is None or not (said[0].isdigit() or said[0].isupper())
    signs = {text[slice(*joint)].strip() for joint in joints}
    if signs & set("+*\u00b7\u00d7"):
        glued = {len(text[slice(*joint)]) == 1 for joint in joints}
        return len(glued) == 1 and (glued == {False} or not any(map(str.isupper, said)))
    if any(text[slice(*joint)][0] != " " for joint in joints):
        return False
    first, last = said[0], said[-1]
    if all(_A_FUNCTION.fullmatch(term) for term in (first, last)):
        return True
    if all(_A_SUBSCRIPT.search(term) and term[0].islower() for term in (first, last)):
        return True
    if _A_POWER.search(first) and not text[max(0, start - 2) : start].strip().isdigit():
        return True
    return all(len(term) == 1 and term.isalpha() for term in said) and (
        not _PANELS & set(said) and not _all_roman_or_capital(said) and "s" not in said
    )


def _all_roman_or_capital(said: list[str]) -> bool:
    if len(said) < 2 or not all(map(str.isalpha, said)):
        return False
    return set(said) <= _ROMAN or all(map(str.isupper, said))


def _minuses(text: str, terms: _Spans, joints: _Spans) -> Iterator[tuple[int, int]]:
    for index, (start, end) in enumerate(joints[: len(terms) - 1]):
        if text[start:end].strip() not in ("-", "\u2013"):
            continue
        left, right = text[slice(*terms[index])], text[slice(*terms[index + 1])]
        if left[-1].isdigit() and right[0].isdigit() and left[0].isdigit():
            continue  # "3 - 5"
        after = terms[index + 1][1]
        if right in ("a", "A", "I") and _WORD_NEXT.match(text, after):
            continue  # "D - a review"
        if _REPORTED.fullmatch(right) and _EQUALS_AFTER.match(text, after) and end - start > 1:
            continue
        if end - start == 1 and left.isdigit() and right[0].isupper():
            continue  # "3-D"
        yield start, end
