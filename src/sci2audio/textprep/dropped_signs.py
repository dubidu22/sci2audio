"""Signs of formulas that both voices drop without a word (#3063).

"30\u25e6 C" was heard as "30 C", "x* is" as "x is", "A \u2216 B" as "A B". Most signs between two
operands are in the tables of the statistics step (`notation.SilentMarks`); here are the ones a
table cannot tell: a star or a dagger on a symbol, which on a word is a note's mark, "\u22a5" and
"\u2225", which are a relation, a direction or a thing of their own, a sign named in a list
("(G, \u2218)"), and the signs before an angle, a triangle or a derivative.
"""

from __future__ import annotations

import re
from bisect import bisect_left
from collections.abc import Iterator, Mapping
from types import MappingProxyType

from sci2audio.textprep.notation import Candidate, padded

_WORDS: Mapping[str, Mapping[str, str]] = MappingProxyType(
    {
        "en": {
            "star": "star",
            "dagger": "dagger",
            "ket": "ket",
            "bra": "bra",
            "third": "triple prime",
            "at right angles": "perpendicular to",
            "parallel": "parallel to",
            "independent": "independent of",
            "across": "perpendicular",
            "along": "parallel",
            "\u22a5": "bottom",
            "\u22a4": "top",
            "\u2223": "divides",
            "\u2224": "does not divide",
            "\u25b3": "triangle",
            "\u2220": "angle",
            "\u2221": "angle",
            "\u2202": "partial",
            "\u2118": "power set of",
            "\u2295": "circled plus",
            "\u2297": "circled times",
            "\u2299": "circled dot",
            "\u2296": "circled minus",
            "\u2218": "ring operator",
        },
        "de": {
            "star": "Stern",
            "dagger": "Kreuz",
            "ket": "Ket",
            "bra": "Bra",
            "third": "drei Strich",
            "at right angles": "senkrecht zu",
            "parallel": "parallel zu",
            "independent": "unabh\u00e4ngig von",
            "across": "senkrecht",
            "along": "parallel",
            "\u22a5": "Falsum",
            "\u22a4": "Verum",
            "\u2223": "teilt",
            "\u2224": "teilt nicht",
            "\u25b3": "Dreieck",
            "\u2220": "Winkel",
            "\u2221": "Winkel",
            "\u2202": "del",
            "\u2118": "Potenzmenge von",
            "\u2295": "Plus im Kreis",
            "\u2297": "Mal im Kreis",
            "\u2299": "Punkt im Kreis",
            "\u2296": "Minus im Kreis",
            "\u2218": "Ringoperator",
        },
    }
)
_GREEK = "\u0391-\u03c9\u03d5\u03f5"
_STARS = "*\u2217\u22c6"
# one letter that stands alone, with its index or without ("x", "\u03b1", "x\u2081")
_SYMBOL = rf"(?<![\w.'\u2019{_STARS}\u2020\u2021])(?P<symbol>[A-Za-z{_GREEK}])[\u2080-\u2089]?"
_OPERATOR = (
    r"[=\u2260<>\u2264\u2265\u2248\u2243\u2245\u223c+\u2212\u00b1\u00d7\u00b7\u22c5\u2208\u2209"
    r"\u2282\u2286\u222a\u2229|\u2016\u2225\u27e8\u27e9/]"
)
# "x*", "y\u2217(x)", "p* < 0.05", "A* search"; "x*y" is a product, "\u03b1 \u2217\u21d2 \u03b2" an
# arrow's star
_STARRED = re.compile(
    rf"{_SYMBOL}(?P<mark>[{_STARS}])(?![\w{_STARS}\u2020^\u2191]|\s?[\u21d2\u21d0\u21d4\u27f9])"
)
_A_PAGE = r"(?:,\s(?:pp?\.|S\.)\s?\d+(?:\s?[\u2013-]\s?\d+)?)?"
# "f(x)\u2217"; after a citation too ("A [1]\u2217"), which leaves "A\u2217" to a second run
_STARRED_CALL = re.compile(
    rf"(?<![\w.'\u2019])[A-Za-z{_GREEK}](?:\([^()\n]{{1,60}}\)|\[[^\[\]\n]{{1,60}}\]"
    rf"|\s\[\d[\d,;\s\u2013-]{{0,20}}{_A_PAGE}\]|\s\([^()\n]{{1,60}}\d{{4}}[a-z]?{_A_PAGE}\))+"
    rf"(?P<mark>[{_STARS}])(?![\w{_STARS}\u2020^\u2191(]|\[(?!\d)|\s?[\u21d2\u21d0\u21d4\u27f9])"
)
# "a\u2020", "y\u2020(x)", "A\u2020A"
_DAGGERED = re.compile(rf"{_SYMBOL}(?P<mark>\u2020)(?![{_STARS}\u2020\u2021])")
_IN_A_FORMULA = re.compile(rf"\s?{_OPERATOR}|\(|\s?[^\W\d_](?![^\W\d_])|-?(?:algebra|Algebra)")
_OF_AN_OPERATOR = re.compile(
    r"(?i:\b(?:operators?|matri(?:x|ces|zen)|adjoint|conjugate|operatoren|adjungierten?))\s\Z"
)
_AFTER_A_SIGN = re.compile(rf"(?:{_OPERATOR}\s?|[(\[{{\u27e8])\Z")
# a capital with a mark after one of these is a label with a note's mark ("vitamin C*",
# "Group A\u2020")
_LABELLED = re.compile(
    r"(?i:\b(?:vitamins?|hepatitis|influenza|groups?|types?|grades?|class(?:es)?|figures?|figs?\.?"
    r"|tables?|tab\.?|append(?:ix|ices)|sections?|parts?|categor(?:y|ies)|cohorts?|arms?|panels?"
    r"|phases?|stages?|levels?|versions?|scenarios?|experiments?|stud(?:y|ies)|school|plan"
    r"|vitamine?|gruppen?|typ(?:en)?|klassen?|abbildung|abb\.|tabellen?|anhang|abschnitt"
    r"|teil|kategorien?|kohorten?|arme?|stufen?|stadium|studien?|szenario|schule))[ \u00a0]\Z"
)
_THIRD = re.compile(rf"(?<![\w\u2032\u2033])[A-Za-z{_GREEK}](?P<mark>\u2034|\u2032{{3}})(?!\u2032)")

# "\u22a5" and "\u2225" with the same space on both sides are a relation, glued to a letter alone
# a direction ("k\u22a5 and k\u2225")
_SHORT = rf"[A-Za-z{_GREEK}][\w\u2080-\u2089]{{0,2}}"
_RELATED = re.compile(
    rf"(?<![\w\u2225\u2016|])(?:{_SHORT}|\d{{1,6}})[\u2032*]?(?P<mark>(?P<gap>\s?)"
    rf"(?P<sign>\u22a5\u22a5|\u2aeb|[\u22a5\u2225\u2223\u2224])(?P=gap))"
    rf"(?=(?:{_SHORT}|\d{{1,6}})(?![\w\u2225\u2016]))"
)
_DIRECTED = re.compile(
    rf"(?<![\w\u2225\u2016|])[A-Za-z{_GREEK}](?P<mark>[\u22a5\u2225])"
    r"(?=\s(?!\s?[\u2225\u2016])|[,;.:)\]]|\Z)"
)
_NORM = re.compile("[\u2225\u2016]")
_LONGEST_NORM = 80
_ON_A_LETTER = re.compile(rf"(?:(?<=[^\w])|\A)[A-Za-z{_GREEK}]\Z")
_GIVEN = re.compile(r"[^|\u2223]{0,20}[|\u2223]")
_BEFORE_A_THING = (
    r"=\u2260\u2264\u2265\u2227\u2228\u22a2\u22a8\u2192\u21d2\u21d4\u00ac\u222a\u2208\u2291"
)
_THING = re.compile(
    rf"(?:(?<=[(\[{{\u27e8{_BEFORE_A_THING}])|(?<=[{_BEFORE_A_THING},] ))"
    r"(?P<sign>[\u22a5\u22a4])(?![\w(])"
)
# "\u25b3ABC", "\u2220ABC", "\u2220\u03b1", "5\u222030\u00b0"
_SHAPE = re.compile(
    rf"(?P<mark>(?P<sign>[\u25b3\u2220\u2221])\s?)"
    rf"(?=[A-Z{_GREEK}](?![^\W\d_A-Z{_GREEK}])|(?<=\u2220)[(\d\u2212-])"
)
# "\u2202E", "\u2202\u03a9"; "\u2202E/\u2202x" is read whole (`plain_maths`)
_PARTIAL = re.compile(
    rf"(?<![/\d\u2202])(?<!\u2202.)(?<!\u2202.[\u00b2\u00b3])(?P<mark>(?P<sign>\u2202)\s?)"
    rf"(?=[A-Za-z{_GREEK}][A-Za-z\d\u2080-\u2089]{{0,3}}(?![\w\u2080-\u2089])(?!\s?/))"
)
_POWER_SET = re.compile(rf"(?P<sign>\u2118)(?=\s?\([A-Z{_GREEK}])")
# a sign named as a thing: "(G, \u2218)", "\u27e8A, \u2295, \u2297, 0, 1\u27e9"
_LISTED = re.compile(
    r"(?:(?<=[(\u27e8\[{,;])(?<!\^\{)|(?<=[,;]\s))"
    r"(?P<sign>[\u2295\u2297\u2299\u2296\u2218\u25e6*\u2217\u22c6])"
    r"(?=\s?[,;)\u27e9\]}])"
)
_ANY = re.compile(
    rf"[{_STARS}\u2020\u2034\u22a5\u22a4\u2225\u2223\u2224\u2aeb\u25b3\u2220\u2221\u2202\u2118"
    r"\u27e8\u27e9\u2295\u2297\u2299\u2296\u2218\u25e6]|\u2032{3}"
)

# "|\u03c8\u27e9", "\u27e8\u03c6|\u03c8\u27e9", "\u27e8\u03c8|H|\u03c8\u27e9", "\u27e8\u03c6|";
# "\u27e8a, b | c\u27e9" is no state (#3102)
_STATE = r"[^\s|\u27e8\u27e9,;]{1,12}"
_KET = re.compile(
    rf"(?:(?P<bra>\u27e8){_STATE}(?:(?P<first>\s?\|\s?){_STATE}(?P<second>\s?\|\s?)|(?P<bar>\|))"
    rf"|(?P<alone>\|)){_STATE}(?P<ket>\u27e9)"
)
_LEFT_OPEN = re.compile(r"\u27e8[^\u27e8\u27e9]{0,40}\Z")
_BRA = re.compile(rf"(?P<bra>\u27e8){_STATE}(?P<bar>\|)(?![\w(|])")

_MARKS = re.compile(rf"[{_STARS}\u2020\u2032\u2034\u22a5]")
_LOOK_BRACKET = 200  # characters before a sign looked through for the bracket it stands in
_OPEN_BRACKET = re.compile(r"[(\u27e8\[{][^()\u27e8\u27e9\[\]{}]*\Z")
_LOOK = 24  # characters before the end of a mark that tell whether it is read


def dropped_signs(plain: str, language: str) -> list[Candidate]:
    """The signs of `plain` that both voices drop and no table reads, in words."""
    if not _ANY.search(plain):
        return []
    return [
        Candidate(start, end, words, f'"{plain[start:end].strip()}" read as "{words.strip()}"')
        for start, end, words in _read(plain, _WORDS[language])
    ]


def ends_marked_symbol(plain: str, end: int) -> bool:
    """True if a mark read in words ends at `end` ("x*", "a\u2020"): a second run sees a word there,
    so an "=" after it has its operand."""
    if not _MARKS.match(plain, max(0, end - 1)):
        return False
    start = max(0, end - _LOOK)
    return any(sign.end == end - start for sign in dropped_signs(plain[start : end + 8], "en"))


def _read(plain: str, words: Mapping[str, str]) -> Iterator[tuple[int, int, str]]:
    for match in _STARRED.finditer(plain):
        if not _is_label(plain, match):
            yield _after(plain, match, words["star"])
    for match in _STARRED_CALL.finditer(plain):
        yield _after(plain, match, words["star"])
    for match in _DAGGERED.finditer(plain):
        formula = _IN_A_FORMULA.match(plain, match.end()) or _AFTER_A_SIGN.search(
            plain, max(0, match.start() - 3), match.start()
        )
        formula = formula or _OF_AN_OPERATOR.search(
            plain, max(0, match.start() - 16), match.start()
        )
        if (formula or match["symbol"].islower()) and not _is_label(plain, match):
            yield _after(plain, match, words["dagger"])
    yield from _states(plain, words)
    for match in _THIRD.finditer(plain):
        yield _after(plain, match, words["third"])
    for match in _RELATED.finditer(plain):
        said = _relation(plain, match, words)
        if said:
            yield (*match.span("mark"), padded(plain, *match.span("mark"), said))
    bars = [bar.start() for bar in _NORM.finditer(plain)]
    for match in _DIRECTED.finditer(plain):
        if match["mark"] == "\u2225" and _is_of_a_norm(plain, bars, match.start("mark")):
            continue
        yield _after(plain, match, words["across" if match["mark"] == "\u22a5" else "along"])
    for pattern in (_THING, _POWER_SET, _LISTED):
        for match in pattern.finditer(plain):
            if pattern is _LISTED and not _opened(plain, match.start()):
                continue  # "this,[3]\u2217, too": a second run sees "this,\u2217, too"
            sign = "\u2218" if match["sign"] == "\u25e6" else match["sign"]
            said = words["star"] if sign in _STARS else words[sign]
            yield (*match.span("sign"), padded(plain, *match.span("sign"), said).lstrip())
    for pattern in (_SHAPE, _PARTIAL):
        for match in pattern.finditer(plain):
            yield (*match.span("mark"), padded(plain, *match.span("mark"), words[match["sign"]]))


def _states(plain: str, words: Mapping[str, str]) -> Iterator[tuple[int, int, str]]:
    """The kets and bras of quantum mechanics; what stands inside them stays as printed."""
    read = set()
    for match in _KET.finditer(plain):
        bar = "alone" if match["alone"] else "second" if match["second"] else "bar"
        if match["alone"] and _LEFT_OPEN.search(plain, max(0, match.start() - 41), match.start()):
            continue  # the end of a product that is not read whole
        if match["bra"]:
            read.add(match.start())
            yield (*match.span("bra"), padded(plain, *match.span("bra"), words["bra"]))
        if bar == "second":
            yield (*match.span("first"), " ")
        yield (*match.span(bar), padded(plain, *match.span(bar), words["ket"]))
        yield (*match.span("ket"), " " * plain[match.end() : match.end() + 1].isalnum())
    for match in _BRA.finditer(plain):
        if match.start() not in read:
            yield (*match.span("bra"), padded(plain, *match.span("bra"), words["bra"]))
            yield (*match.span("bar"), "")


def _opened(plain: str, at: int) -> bool:
    return _OPEN_BRACKET.search(plain, max(0, at - _LOOK_BRACKET), at) is not None


def _is_of_a_norm(plain: str, bars: list[int], at: int) -> bool:
    """True for the closing bar of a norm ("\u2225Ax \u2212 b\u2225") and for an opening one after a
    letter ("E h\u2225 nabla f(x)\u2225"): its other bar is on no letter alone, as in
    "k\u2225 and q\u2225"."""
    index = bisect_left(bars, at)
    other = index - 1 if index % 2 else index + 1
    if other == len(bars) or abs(bars[other] - at) > _LONGEST_NORM:
        return False
    apart = plain[bars[other] + 1 : bars[other] + 2].strip() in ("", *",;.:)]")
    return not (apart and _ON_A_LETTER.search(plain, max(0, bars[other] - 2), bars[other]))


def _after(plain: str, match: re.Match[str], said: str) -> tuple[int, int, str]:
    """A mark glued to its symbol, in words, with a space before what is glued after it."""
    start, end = match.span("mark")
    glued = re.match(r"[\w(\[{|\u2016\u2225\u27e8]", plain[end : end + 1])
    return start, end, f" {said}" + " " * bool(glued)


def _is_label(plain: str, match: re.Match[str]) -> bool:
    before = plain[max(0, match.start() - 14) : match.start()]
    return match["symbol"].isupper() and _LABELLED.search(before) is not None


def _relation(plain: str, match: re.Match[str], words: Mapping[str, str]) -> str:
    """The words of a sign between two operands, "" where it is none: inside a bracket
    "\u2225" and "\u2223" part what a function is given ("KL(p \u2225 q)")."""
    sign, before = match["sign"], plain[max(0, match.start() - _LOOK_BRACKET) : match.start()]
    inside = any(before.count(left) > before.count(right) for left, right in ("()", "[]", "{}"))
    if sign == "\u22a5":
        given = _GIVEN.match(plain, match.end())
        return words["independent" if given else "at right angles"]
    if sign in ("\u22a5\u22a5", "\u2aeb"):
        return words["independent"]
    if inside or not (match["gap"] or sign == "\u2224"):
        return ""
    return words["parallel"] if sign == "\u2225" else words[sign]
