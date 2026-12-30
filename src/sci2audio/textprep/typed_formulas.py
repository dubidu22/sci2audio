"""Formulas typed with braces, as in Markdown and abstracts (#3066): "\u2211_{i=1}^n x_i",
"e^{i\u03c0}", "\u2202\u00b2u/\u2202x\u00b2", "\u2207\u00b7F", "n!", "sqrt(2)".

Only the marks are put in words ("_{" and "}^{" and "}"); what stands inside them is left to the
other rules, so a number or a sign in there is read as anywhere else."""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from types import MappingProxyType

_WORDS: Mapping[str, Mapping[str, str]] = MappingProxyType(
    {
        "en": {
            "\u2211": "sum",
            "\u03a3": "sum",
            "\u220f": "product",
            "\u03a0": "product",
            "\u22c3": "union",
            "\u22c2": "intersection",
            "\u2a01": "direct sum",
            "\u2a02": "tensor product",
            "\u222b": "integral",
            "max": "maximum",
            "min": "minimum",
            "sup": "supremum",
            "inf": "infimum",
            "argmax": "arg max",
            "argmin": "arg min",
            "over": "the {0} over ",
            "from": "the {0} from ",
            "to": " to ",
            "of": " of ",
            "each": " of ",
            "power": " to the power of ",
            "minus": "minus ",
            "star": " star",
            "th": "th",
            "by": " by ",
            "d": "d",
            "\u2202": "partial",
            "nabla": "nabla",
            "dot": "nabla dot ",
            "factorial": " factorial",
            "root": "the square root of ",
            "cube root": "the cube root of ",
            "nth root": "the nth root of ",
            "and": " and ",
            "given": " given ",
            "over it": " over ",
            "times": " times ",
            "over all": "the sum of ",
            "transposed": " transposed",
        },
        "de": {
            "\u2211": "Summe",
            "\u03a3": "Summe",
            "\u220f": "Produkt",
            "\u03a0": "Produkt",
            "\u22c3": "Vereinigung",
            "\u22c2": "Durchschnitt",
            "\u2a01": "direkte Summe",
            "\u2a02": "Tensorprodukt",
            "\u222b": "Integral",
            "max": "Maximum",
            "min": "Minimum",
            "sup": "Supremum",
            "inf": "Infimum",
            "argmax": "Argmax",
            "argmin": "Argmin",
            "over": "{0} \u00fcber ",
            "from": "{0} von ",
            "to": " bis ",
            "of": " von ",
            "each": " \u00fcber ",
            "power": " hoch ",
            "minus": "minus ",
            "star": " Stern",
            "th": "-te",
            "by": " nach ",
            "d": "d",
            "\u2202": "del",
            "nabla": "Nabla",
            "dot": "Nabla Punkt ",
            "factorial": " Fakult\u00e4t",
            "root": "Wurzel aus ",
            "cube root": "dritte Wurzel aus ",
            "nth root": "n-te Wurzel aus ",
            "and": " und ",
            "given": " gegeben ",
            "over it": " durch ",
            "times": " mal ",
            "over all": "Summe \u00fcber ",
            "transposed": " transponiert",
        },
    }
)
# a power on a symbol, and the order of a derivative: "d squared x", German "d zwei x"
_POWERS = {
    "en": {"2": " squared", "3": " cubed", "4": " to the power of 4", "n": " to the power of n"},
    "de": {"2": " Quadrat", "3": " hoch 3", "4": " hoch 4", "n": " hoch n"},
}
_ORDERS = {"en": _POWERS["en"], "de": {"2": " zwei", "3": " drei", "4": " vier", "n": " n"}}
_PLAIN = {"\u00b2": "2", "\u00b3": "3", "\u2074": "4", "\u207f": "n"}

_GREEK = "\u0391-\u03c9\u03d5\u03f5"
_LETTER = rf"[A-Za-z{_GREEK}]"
_OPERAND = r"[\w(\[{|\u2016\u2225\u2308\u230a\u2207\u2202\u222b\u2211\u220f\u221a\u2212-]"
_INSIDE = r"[^{}\n]{1,30}"
_HIGH = rf"\{{(?P<high>{_INSIDE})\}}|(?P<one>[A-Za-z0-9\u221e])(?![\w^])"
_NAMES = r"(?<![\w.\\])(?:arg\s?)?(?:max|min)|(?<![\w.\\])(?:sup|inf)"
_BOUND = re.compile(
    rf"(?P<head>(?P<sign>[\u2211\u03a3\u220f\u03a0\u22c2\u22c3\u2a01\u2a02\u222b]|{_NAMES})_"
    rf"(?:\{{(?=[^{{}}\n]{{1,30}}\}})|(?={_LETTER}(?!\w))))"
    rf"(?:(?<=\{{)(?P<low>{_INSIDE})\}}|(?P<single>{_LETTER}))"
    rf"(?P<up>\^(?:{_HIGH}))?(?P<gap>\s?)(?={_OPERAND})"
)

# "x^{n+1}", "e^{i\u03c0}"; on a word it is a mark of a note or an affiliation
_RAISED = re.compile(
    rf"(?:(?<![A-Za-z{_GREEK}\\]){_LETTER}|(?<=[\d)\]|}}]))(?P<open>\^\{{)"
    r"(?P<inside>[^{}\n]{1,24})(?P<close>\})"
)
_RAISED_BRACKET = re.compile(
    rf"(?:(?<![\w\\]){_LETTER}|(?<=\))|(?<![\w.,^])\d{{1,3}})(?P<sign>\^)"
    r"(?=\((?P<inside>[^()\n]{2,24})\))"
)
_INVERSE = re.compile(
    r"(?<=[A-Za-z\u2080-\u2089\u1d40^}][)\]])(?P<power>\^\{[\u2212-](?P<digit>\d)\}|\^[\u2212-](?P<bare>\d))"
    r"(?![\w^]|[.,]\d)"
)
_BY_ITSELF = re.compile(r"[+\u2212-]?(?:\d+|[A-Za-z])")  # `plain_maths` and the numbers step
_DECIMAL = re.compile(r"[+\u2212-]?\d+[.,]\d+")
_LETTERS = re.compile(rf"{_LETTER}{{2,4}}")
_OF_ONE = re.compile(rf"{_LETTER}_[A-Za-z0-9]|\|[A-Za-z]\|")  # "e^{z_i}", "2^{|A|}"
_COMPUTED = re.compile(r"[+\u2212/=*\u00b7\u22c5-]")
_HYPHEN = re.compile(r"(?<=[\w)])\s?-\s?(?=[\w(])")
_FRACTION = re.compile(r"[+\u2212-]?\d+/\d+")  # the numbers step's: "to the power of 1 half"
_WORD = re.compile(r"(?!sin|cos|tan|log|exp|min|max)[^\W\d_]{3,}")
_STAR = re.compile(rf"(?<![\w\\]){_LETTER}(?P<mark>\^\{{?[*\u2217\u22c6]\}}?)(?![\w*])")
_TH = re.compile(r"(?<![\w\\])[ijkmnN](?P<mark>\^\{?th\}?|\^\{?te[nr]?\}?)(?!\w)")
_LOWERED = re.compile(
    rf"(?<![\\])(?P<base>{_LETTER})(?P<open>_\{{)"
    r"(?P<inside>[^{}\n]{1,16})(?P<close>\})"
    r"(?P<power>\^\{?[23]\}?(?![\w^}])|[\u00b2\u00b3](?![\w^}]))?"
)
# "x_i^2", "x\u2081\u00b2"; "SO\u2084\u00b2\u207b" is an ion
_POWER_OF_ONE_WITH_AN_INDEX = re.compile(
    rf"(?<![\w\\]){_LETTER}(?:_[A-Za-z0-9]|[\u2080-\u2089\u1d62-\u1d65\u2090-\u209c\u2c7c])"
    r"(?P<power>\^\{?(?P<typed>[23])\}?|(?P<raised>[\u00b2\u00b3]))(?![\w^}\u207a\u207b])"
)
# a slash of a formula: after a computed bracket, a power, an index or a function's value, or
# before a computed bracket or a root; "(a)/(b)", "author(s)/editor" and "m^2/s" stay
_RATIO_NUMBER = r"\d{1,3}"
_ONE = rf"(?:\d{{1,3}})?{_LETTER}(?:_[A-Za-z0-9]|[\u2080-\u2089\u1d62-\u1d65\u2090-\u209c\u2c7c])?"
_CALCULATED = r"\((?=[^()\n]*[\w)\u00b2]\s?[+\u2212\u00b7\u22c5^-]\s?[\w(\u221a])[^()\n]{3,40}\)"
_VALUE = rf"(?<![\w.]){_LETTER}\([^()\s]{{1,8}}\)"
_BELOW_THE_LINE = rf"(?=(?:{_ONE}|\d{{1,3}})(?!\w|\.\w)|{_LETTER}?\(|\u221a)"
_OVER = re.compile(
    rf"(?:(?:{_CALCULATED}|{_VALUE})|(?<![\w./\\])(?<!(?<!/)\d\s){_LETTER}(?:_[A-Za-z0-9]|[\u2080-\u2089]))"
    rf"(?P<over>\s?/\s?){_BELOW_THE_LINE}"
    rf"|(?<![\w./]){_ONE}(?P<before>/)(?={_CALCULATED}|\u221a)"
    r"|(?<=\})(?P<braced>\s?/\s?)(?=[\w(\u221a\u2211\u220f\u222b])"
    rf"|(?<![\w.,/]){_RATIO_NUMBER}(?P<number>/)(?={_CALCULATED}|\u221a)"
)
# "1/n\u00b2", "k/r\u00b2", "GMm/r\u00b2", "1/\u03bb\u2081"; no unit ("m/s\u00b2"), and
# after "n/a", "y/n", "S/N", "m/z", "b/c" and "w/v" the digit is a note's mark (#3102)
_UNDER = (
    r"(?:(?<!n/)a|(?<!y/)(?<!S/)[nN]|(?<!b/)c|(?<!m/)z|(?<![wv]/)[vw]"
    rf"|[bdefklpqrtuxyDLRTZ{_GREEK}])"
)
_OVER_A_POWER = re.compile(
    r"(?<![\w./\\^,])(?<!(?<!/)\d\s)"
    rf"(?:\d{{1,3}}(?:[.,]\d{{1,3}})?|\d{{0,3}}(?:GMm?|Gm|\u210f|\u0127|{_LETTER}))"
    # "1/(2x)", "Q/(4\u03c0\u03b5\u2080r\u00b2)"
    rf"(?P<over>/)(?=\(\d{{1,3}}(?:{_LETTER}[\u2080-\u2089]?){{1,4}}[\u00b2\u00b3]?\)"
    rf"|\d{{0,2}}(?:{_UNDER}[\u00b2\u00b3](?![\w^}}\u207a\u207b/]|[.,]\d)"
    r"|[a-z\u03b1-\u03c9](?:_[a-z\d]|[\u2080-\u2089\u1d62-\u1d65\u2090-\u209c\u2c7c]+)(?![\w^/])))"
)
# "\u221a2/2": the numbers step leaves a pair after a root (#3102)
_ROOT_OVER = re.compile(
    rf"\u221a(?:\d{{1,3}}|{_LETTER})(?P<over>/)(?=(?:\d{{1,3}}|{_LETTER})(?![\w/^]|[.,]\d))"
)
# "p^2/2m", "x^n/n!", "v\u00b2/c\u00b2"; "in m^2/s" is a unit
_POWER_OVER = re.compile(
    rf"(?<![\w.,/^\\])(?<!(?<!/)\d\s)(?:\d{{1,3}})?(?:(?![msglhdt](?:\^|\u00b2|\u00b3))[a-zA-Z{_GREEK}]"
    r"|mc|[km]v|[a-z][rxyz](?<!yr|hr))"
    r"(?P<power>\^\{?(?P<order>[23nkp])\}?|(?P<raised>[\u00b2\u00b3]))(?P<over>\s?/\s?)"
    # "x^2/3" may be the power 2/3
    rf"(?=\d{{0,3}}{_LETTER}(?![A-Za-z]|\.\w)|\(|(?<=[\u00b2\u00b3]/)\d{{1,3}}(?!\w|\.\w))"
)

_POWERED = re.compile(
    rf"\d{{0,3}}[a-z]?{_LETTER}(?P<power>\^\{{?[23]\}}?|[\u00b2\u00b3])(?![\w^}}\u207a\u207b/]|[.,]\d)"
)

# "E = mc^2", "\u03c0r^2", "2x^2 + 3xy^2": the square goes on the last letter; "5 kg^2" is a unit's
_POWER_IN_A_PRODUCT = re.compile(
    r"(?<![A-Za-z_.,/^\\])(?<!(?<!/)\d\s)(?:\d{0,3}[abcknpqruvwxyz\u03b1-\u03c9]|(?:\d{0,3}(?:mc|\u03c0r|[a-z\u03b1-\u03c9][crtvxyz](?<!yr|hr|ly|ft|pt|kt|ct|cc|ac|qt))))"
    r"(?P<power>\^\{?(?P<typed>[23])\}?)(?![\w^}({/]|[.,]\w)"
)

_ORDER = r"(?:[\u00b2\u00b3\u2074\u207f]|\^[2-4n](?!\w)|\^\{[2-4n]\})"
_TOP_ORDER = r"(?:[\u00b2\u00b3\u2074\u207f]|\^[2-4n]|\^\{[2-4n]\})"
_BELOW = rf"[a-z{_GREEK}]{_ORDER}?"
_DERIVATIVE = re.compile(
    rf"(?<![\w/])(?P<d>[d\u2202])(?P<order>{_TOP_ORDER})\s?(?P<of>{_LETTER}?)"
    rf"(?P<at>\([a-z, ]{{1,8}}\))?\s?/\s?(?P<below>(?P=d){_BELOW}(?:\s?(?P=d){_BELOW})*)"
    r"(?![\w/^\u00b2\u00b3])"
)
_BY_ONE = re.compile(rf"[d\u2202](?P<by>[a-z{_GREEK}])(?P<order>{_ORDER})?")
_LOWERED_PARTIAL = re.compile(
    rf"(?<![\w\\])\u2202_(?:\{{(?P<braced>[a-z{_GREEK}]{{1,3}})\}}|(?P<one>[a-z{_GREEK}]))"
    r"(?![\w^\u00b2])(?P<gap>\s?)(?=[\w(\u2202])"
)
_DIVERGENCE = re.compile(r"\u2207\s?[\u00b7\u22c5\u2219]\s?(?=[\w(])")
# the statistics step reads "\u2207" before a raised digit, and not before a caret
_LAPLACIAN = re.compile(r"(?:(?<=\u2207)\u00b2|(?P<typed>\u2207\^\{?2\}?))\s?(?=[\w(\u2207])")

_FACTORIAL = re.compile(
    r"(?:(?<![\w.'\u2019])(?:[2-9]|[1-9]\d)?[bcjkmnpqrzN]"
    r"|(?<![\w.,])\d{1,3}(?=!\s?[=/\u00b7\u00d7\u2248])|(?<=/)\d{1,3}"
    r"|\([a-zN]\s?[+\u2212-]\s?[a-z0-9]{1,2}\))(?P<mark>!)(?![!=\w])"
)
_ROOT = re.compile(r"(?<![\w\\.])sqrt(?P<open>\()(?P<inside>[^()\n]{1,30})(?P<close>\))")
_OTHER_ROOT = re.compile(
    r"(?P<cube>\u221b|\u00b3\u221a)\s?(?=[\w(])|(?P<nth>\u207f\u221a)\s?(?=[\w(])"
)
_TIMES_A_DERIVATIVE = re.compile(
    r"(?<=/[d\u2202][a-z])(?P<mark>\s?[\u00b7\u22c5\u2219]\s?)(?=[d\u2202])"
)
# a capital sigma set for the sign of a sum: "(1/n) \u03a3 x_i"
_SUM_OF = re.compile(
    r"(?<!\w)(?P<mark>\u03a3\s?)(?=[A-Za-z](?:_[a-z](?!\w)|[\u1d62-\u1d65\u2c7c]))"
)
_TRANSPOSED = re.compile(r"(?<![A-Za-z\\])[A-Z]{2,3}(?P<mark>\^(?:T|\{T\}))(?![\w^({])")
_BOTH = re.compile(r"(?<=[\w)\]])(?P<mark>\s&&\s)(?=[\w(!])")
_INDEPENDENT_GIVEN = re.compile(
    r"(?:\u22a5\u22a5?|\u2aeb)\s?(?:[A-Z]\w{0,2}|[a-z]\d?)(?P<mark>\s?[|\u2223]\s?)"
    r"(?=(?:[A-Z]\w{0,2}|[a-z]\d?)(?![\w|]))"
)
_SIGNS = re.compile(
    r"[_^/\u03a3]|\u2202|\u2207|!|sqrt|[\u221a\u221b]|&&|[\u22a5\u2aeb]|[\u00b2\u00b3]"
)


def typed_formulas(text: str, language: str) -> Iterator[tuple[int, int, str]]:
    """Each mark of a typed formula in `text`: where it stands, and its words."""
    if not _SIGNS.search(text):
        return
    words = _WORDS[language]
    bounds = [match.span() for match in _BOUND.finditer(text)]
    yield from _bounds(text, words)
    for form in (*_raised(text, words), *_lowered(text, language)):
        # "}^{n-1}" of a sum is its upper bound, and "n_{x" of "min_{x" no index
        if not any(start <= form[0] < end for start, end in bounds):
            yield form
    yield from _derivatives(text, language)
    for match in _FACTORIAL.finditer(text):
        yield (*match.span("mark"), words["factorial"] + _apart(text, match.end()))
    for match in _ROOT.finditer(text):
        simple = match["inside"].isalnum()
        yield match.start(), match.end("open") - (not simple), words["root"]
        if simple:
            yield (*match.span("close"), _apart(text, match.end()))
    for match in _OTHER_ROOT.finditer(text):
        yield (*match.span(), words["cube root" if match["cube"] else "nth root"])
    for match in _OVER.finditer(text):
        for group in ("over", "before", "braced", "number"):
            if match[group]:
                yield (*match.span(group), words["over it"])
                yield from _power_below(text, match.end(group), language)
    for pattern in (_OVER_A_POWER, _ROOT_OVER):
        for match in pattern.finditer(text):
            yield (*match.span("over"), words["over it"])
            yield from _power_below(text, match.end("over"), language)
    for match in _POWER_OVER.finditer(text):
        power = _POWERS[language].get(match["order"] or _order(match["raised"] or ""))
        said = power or f"{words['power']}{match['order']}"
        yield match.start("power"), match.end("over"), said + words["over it"]
        yield from _power_below(text, match.end("over"), language)
    for match in _TIMES_A_DERIVATIVE.finditer(text):
        yield (*match.span("mark"), words["times"])
    for match in _SUM_OF.finditer(text):
        yield (*match.span("mark"), words["over all"])
    for match in _TRANSPOSED.finditer(text):
        yield (*match.span("mark"), words["transposed"])
    for match in _BOTH.finditer(text):
        yield (*match.span("mark"), words["and"])
    for match in _INDEPENDENT_GIVEN.finditer(text):
        yield (*match.span("mark"), words["given"])


def ends_typed_mark(text: str, end: int) -> bool:
    """True if a mark read in words ends at `end` ("n!", "x^*"): an "=" after it has its operand."""
    pattern = {"!": _FACTORIAL, "*": _STAR}.get(text[end - 1 : end])
    return pattern is not None and any(
        match.end() == end for match in pattern.finditer(text, max(0, end - 12), end + 4)
    )


def _apart(text: str, end: int) -> str:
    """A space where a letter, a digit or a bracket is glued to what ended at `end`."""
    after = text[end : end + 1]
    return " " if after.isalnum() or after == "(" else ""


def _power_below(text: str, start: int, language: str) -> Iterator[tuple[int, int, str]]:
    """The power of the symbol right after a slash that is read, "v\u00b2/c\u00b2": the other rules
    see a slash before it, as in a unit."""
    match = _POWERED.match(text, start)
    if match:
        yield (*match.span("power"), _POWERS[language][_order(match["power"])])


def _bounds(text: str, words: Mapping[str, str]) -> Iterator[tuple[int, int, str]]:
    for match in _BOUND.finditer(text):
        if match["sign"] == "\u222b" and match["up"]:
            continue  # read whole, with both limits (`inline_maths`)
        kind = words[match["sign"].replace(" ", "")]
        yield (*match.span("head"), words["from" if match["up"] else "over"].format(kind))
        inside = "low" if match["low"] else "single"
        if not match["up"]:
            yield match.end(inside), match.end(), words["of"]
        elif match["high"]:
            yield match.end(inside), match.start("high"), words["to"]
            yield match.end("high"), match.end(), words["each"]
        else:
            yield match.end(inside), match.end(), f"{words['to']}{match['one']}{words['each']}"
        for group in (inside, "high"):
            yield from _minus_signs(text, *match.span(group), words)


def _minus_signs(
    text: str, start: int, end: int, words: Mapping[str, str]
) -> Iterator[tuple[int, int, str]]:
    """The hyphens between the operands of a computed bound or exponent: "n-1"."""
    for match in _HYPHEN.finditer(text, max(0, start), max(0, end)):
        yield (*match.span(), f" {words['minus']}")


def _raised(text: str, words: Mapping[str, str]) -> Iterator[tuple[int, int, str]]:
    for match in _STAR.finditer(text):
        yield (*match.span("mark"), words["star"] + _apart(text, match.end()))
    for match in _TH.finditer(text):
        ending = match["mark"].strip("^{}")
        yield (*match.span("mark"), ending if ending == "th" else f"-{ending}")
    for match in _RAISED.finditer(text):
        inside = match["inside"]
        ending = inside in ("*", "\u2217", "\u22c6", "th", "te", "ter", "ten")
        if ending or _BY_ITSELF.fullmatch(inside) or _WORD.search(inside):
            continue
        base = text[match.start("open") - 1]
        power = (
            _DECIMAL.fullmatch(inside)
            or _OF_ONE.fullmatch(inside)
            or (
                base == "e" or base.isdigit()
                if _LETTERS.fullmatch(inside)
                else _COMPUTED.search(inside)
            )
        )
        numbered = re.fullmatch(r"\([\w+\u2212-]{1,5}\)", inside)
        if numbered or _LETTERS.fullmatch(inside) or power:
            minus = inside[0] in "\u2212-" and not numbered
            said = words["power"] + words["minus"] * minus if power and not numbered else " "
            yield match.start("open"), match.end("open") + minus, said
            yield (*match.span("close"), _apart(text, match.end()))
            yield from _minus_signs(text, *match.span("inside"), words)
    for match in _INVERSE.finditer(text):
        digit = match["digit"] or match["bare"]
        said = f"{words['power']}{words['minus']}{digit}"
        yield (*match.span("power"), said + _apart(text, match.end()))
    for match in _RAISED_BRACKET.finditer(text):
        inside = match["inside"]
        alone = _BY_ITSELF.fullmatch(inside) or _FRACTION.fullmatch(inside)
        if not alone and _COMPUTED.search(inside) and not _WORD.search(inside):
            yield (*match.span("sign"), words["power"])
            yield from _minus_signs(text, *match.span("inside"), words)


def _lowered(text: str, language: str) -> Iterator[tuple[int, int, str]]:
    powers = _POWERS[language]
    for match in _LOWERED.finditer(text):
        if match["base"] in "xX" and match["inside"][0].isdigit():
            continue  # "x 10" would be "times 10" on a second run
        yield (*match.span("open"), " ")
        power = match["power"]
        said = powers[_order(power)] if power else ""
        yield match.start("close"), match.end(), said + _apart(text, match.end())
    for match in _POWER_OF_ONE_WITH_AN_INDEX.finditer(text):
        yield (*match.span("power"), powers[_order(match["power"])])
    for match in _POWER_IN_A_PRODUCT.finditer(text):
        yield (*match.span("power"), powers[match["typed"]])


def _derivatives(text: str, language: str) -> Iterator[tuple[int, int, str]]:
    words, powers, orders = _WORDS[language], _POWERS[language], _ORDERS[language]
    for match in _DERIVATIVE.finditer(text):
        d = words[match["d"]]
        of = f" {match['of']}" * bool(match["of"]) + (match["at"] or "")
        below = " ".join(
            f"{d} {one['by']}{powers[_order(one['order'])] if one['order'] else ''}"
            for one in _BY_ONE.finditer(match["below"])
        )
        yield (*match.span(), f"{d}{orders[_order(match['order'])]}{of}{words['by']}{below}")
    for match in _LOWERED_PARTIAL.finditer(text):
        by = " ".join(match["braced"] or match["one"])
        yield (*match.span(), f"{words[chr(0x2202)]} {by} ")
    for match in _DIVERGENCE.finditer(text):
        yield (*match.span(), words["dot"])
    for match in _LAPLACIAN.finditer(text):
        squared = f"{powers['2'].strip()} "
        yield (*match.span(), f"{words['nabla']} {squared}" if match["typed"] else squared)


def _order(printed: str) -> str:
    """The digit or "n" of a raised "\u00b2", "^2" or "^{2}"."""
    sign = printed.strip("^{}")
    return _PLAIN.get(sign, sign)
