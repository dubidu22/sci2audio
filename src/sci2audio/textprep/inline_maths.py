"""Signs of a formula inside a sentence that the voices drop or misread (#3051).

"\u2016x\u2016" was heard as "x", "p(y|x)" as "p y x", "n \u2192 0" as "n right arrow 0".
A sign is read where what stands around it leaves one meaning. "|N|" of a capital letter may be
the size of a set, a determinant or an absolute value: it is read only where the text tells of a
size. "\u27e8u, v\u27e9" (a pair or an inner product) and other arrows stay as printed."""

from __future__ import annotations

import re
from collections.abc import Iterator

from sci2audio.textprep.notation import Candidate, plain_letters
from sci2audio.textprep.short_forms import ShortForm
from sci2audio.textprep.typed_formulas import typed_formulas

_WORDS = {
    "en": {
        "norm": "the {0}norm of ",
        "value": "the absolute value of ",
        "size": "the size of ",
        "times": " times the size of ",
        "squared": " squared",
        "given": " given ",
        "such": " such that ",
        "to": " goes to ",
        "from": " from ",
        "into": " to ",
        "maps": " maps to ",
        "becomes": " becomes ",
        "limit": "the limit as {0} goes to {1} of ",
        "integral": "the integral from {0} to {1} of ",
        "over": "the {0} over {1} of ",
        "row": "the {0} from {1} equals {2} to {3} of ",
        "sum": "sum",
        "product": "product",
        "union": "union",
        "intersection": "intersection",
        "direct sum": "direct sum",
        "tensor product": "tensor product",
        "up": " rounded up",
        "down": " rounded down",
        "inverse": " to the power of minus 1 ",
        "inverse of": "inverse {0}",
        "inverse one": " inverse",
        "values": " times the absolute value of ",
        "above": "greater than ",
        "standard": " naught",
        "by": " over ",
        "of": " of ",
        "infinity": "infinity",
        "+": "plus",
        "-": "minus",
        "=": "equals",
    },
    "de": {
        "norm": "{0}Norm von ",
        "value": "Betrag von ",
        "size": "Gr\u00f6\u00dfe von ",
        "times": " mal Gr\u00f6\u00dfe von ",
        "squared": " Quadrat",
        "given": " gegeben ",
        "such": " mit ",
        "to": " gegen ",
        "from": " von ",
        "into": " nach ",
        "maps": " wird abgebildet auf ",
        "becomes": " wird zu ",
        "limit": "Limes f\u00fcr {0} gegen {1} von ",
        "integral": "Integral von {0} bis {1} \u00fcber ",
        "over": "{0} \u00fcber {1} von ",
        "row": "{0} von {1} gleich {2} bis {3} \u00fcber ",
        "sum": "Summe",
        "product": "Produkt",
        "union": "Vereinigung",
        "intersection": "Durchschnitt",
        "direct sum": "direkte Summe",
        "tensor product": "Tensorprodukt",
        "up": " aufgerundet",
        "down": " abgerundet",
        "inverse": " hoch minus 1 ",
        "inverse of": "{0} hoch minus 1 ",
        "inverse one": " hoch minus 1 ",
        "values": " mal Betrag von ",
        "above": "gr\u00f6\u00dfer als ",
        "standard": " Null",
        "by": " durch ",
        "of": " von ",
        "infinity": "Unendlich",
        "+": "plus",
        "-": "minus",
        "=": "gleich",
    },
}
# "the norm \u2016x\u2016" is "the norm of x", said once
_NAMED = {
    "en": re.compile(r"\b[Tt]he (?P<word>[a-z ]+?)\s\Z"),
    "de": re.compile(r"\b(?P<word>[A-Z\u00d6]\w+)\s\Z"),
}

_KINDS = {
    **dict.fromkeys("\u2211\u03a3", "sum"),
    **dict.fromkeys("\u220f\u03a0", "product"),
    "\u22c3": "union",
    "\u22c2": "intersection",
    "\u2a01": "direct sum",
    "\u2a02": "tensor product",
}
_GREEK = "\u0391-\u03c9\u03d5\u03f5"
_DIGITS = "0123456789"
_LOWERED = dict(
    zip(
        "\u2080\u2081\u2082\u2083\u2084\u2085\u2086\u2087\u2088\u2089\u208a\u208b\u208c"
        "\u2090\u2091\u2092\u2093\u2095\u2096\u2097\u2098\u2099\u209a\u209b\u209c"
        "\u1d62\u2c7c\u1d63\u1d64\u1d65",
        _DIGITS + "+-=" + "aeoxhklmnpst" + "ijruv",
        strict=True,
    )
)
_RAISED = dict(
    zip(
        "\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079"
        "\u207f\u1d50\u1d4f\u1d40\u207b\u221e",
        _DIGITS + "nmkT-\u221e",
        strict=True,
    )
)
_LOW = "".join(_LOWERED)
_LOW_LETTERS = "".join(low for low, plain in _LOWERED.items() if plain.isalpha())
_HIGH = "".join(_RAISED)

_OPERAND = r"[\w(\[{|\u2016\u2225\u2308\u230a\u2207\u2202\u222b\u2211\u220f\u221a\u2212-]"
_DIGIT = re.compile(r"[0-9]")
_ANY_DIGIT = re.compile(r"\d|.[\u00b2\u00b3]|[\u00b2\u00b3].")
_NORM = re.compile(r"[\u2016\u2225]|(?<!\|)\|\|(?!\|)")
# the square after a lowered digit is the numbers step's
_NORM_END = re.compile(
    r"(?P<index>[\u2081\u2082\u2083\u209a](?![a-zA-Z0-9]))|(?P<infinity>\u221e)?(?P<power>\u00b2)?"
)
# typed: "||x||_2", "||x||^2", "||x||_{2}^{2}"
_TYPED_NORM_END = re.compile(
    r"(?:_\{?(?:(?P<index>[12pF])|(?P<infinity>\u221e))\}?)?(?P<power>\^\{?2\}?)?(?!\w)|"
)
_TYPED_NORM = re.compile(r"(?<![\w|])\|\|(?=[^\s|])")
_SAID = re.compile(r"\s(?:[a-z]{2,}|[A-Z][a-z]+)\s|,\s")
_COMPUTED = re.compile(r"[(+\u2212\u22c5\u00b7\u2207-]")
# the inside of bars: a small or Greek letter, or a difference; no word ("|name|"), no table cell
_ONE = (
    rf"[\u2207\u2202]?[a-z\u00e0-\u017f{_GREEK}](?:[\w{_LOW}]|[\u2032'\u0302\u0304](?!\w))?"
    r"(?:\([^()|]{1,12}\))?"
)
_REST = rf"(?:\s?[\u2212+*-]\s?[\w{_LOW}()^.]{{1,12}}){{0,3}}"
_OPENED = r"(?<![\w|\]}\u27e9])(?P<open>\|)"
_CLOSED = r"(?P<close>\|)(?P<power>[\u00b2\u00b3\u2074-\u2079])?(?![\w|\u27e8\u27e9])"
_VALUE = re.compile(rf"{_OPENED}(?=(?:[\u2212-]?{_ONE}{_REST}|[\u2212-]\d[\d.,]*){_CLOSED})")
# "|a||b| cos \u03b8", a product; "|a||b|" alone may be the cells of a table (#3114)
_VALUES = re.compile(
    rf"(?<=[=\u2264\u2265<>\u2248]\s)(?P<some>(?:\|[a-z{_GREEK}][{_LOW}]?\|){{2,3}})(?![\w|])"
    rf"|(?<![\w|])(?P<more>(?:\|[a-z{_GREEK}][{_LOW}]?\|){{2,3}})(?=\s?(?:[=\u2264\u2265<>\u2248]|cos|sin))"
)
_POWER = r"(?:[\u00b2\u00b3\u2074-\u2079]|\^(?:\{\d\}|\d))?"
_ONE_SIZE = rf"\|[A-Z\u0393-\u03a9][\w{_LOW}]?\|{_POWER}"
# one size, or a product of them beside its factor: "O(|V||E|)", "O(n|V|)", "2|E|" (#3070)
_SIZES = re.compile(
    rf"(?<![\w|\]}}\u27e9])(?P<factor>[a-zA-Z0-9]{{0,2}}{_POWER})"
    rf"(?P<sizes>(?:{_ONE_SIZE})+)(?![\w|\u27e8\u27e9])"
)
_BAR = re.compile(r"\|")
_OF_A_SIZE = re.compile(
    r"(?i:\b(?:sizes?|cardinalit\w+|number\s(?:of|(?=\|))|length|anzahl|gr\u00f6\u00dfe|l\u00e4nge"
    r"|vertices|edges|nodes|states|knoten|kanten|zust\u00e4nde)(?!\w))"
    r"|M\u00e4chtigkeit|(?<!\w)[O\u0398\u03a9]\("
)
_OF_A_DETERMINANT = re.compile(r"(?i:determinant|matri(?:x|ces|zen))")
# "the cardinality |A|" is the cardinality of A, "a graph of size |V|" one of size V
_SIZE_NAMED = {
    "en": re.compile(
        r"(?P<of>\b(?:of|with)\s(?:\w+\s)?)?\b(?:size|cardinality|length|number|count)\s\Z"
    ),
    "de": re.compile(
        r"(?P<of>\b(?:der|mit)\s)?\b(?:Gr\u00f6\u00dfe|M\u00e4chtigkeit|L\u00e4nge|Anzahl|Zahl)\s\Z"
    ),
}
# "a graph with |V| vertices" has V vertices
_COUNTED = re.compile(
    r"\s(?:vertices|nodes|edges|elements|states|symbols|tokens|words|items|samples|points|classes"
    r"|features|users|actions|Knoten|Kanten|Elementen?|Zust\u00e4nden?|Symbolen?|Klassen"
    r"|W\u00f6rtern?|Punkten?)(?!\w)"
)
_OF_WHAT = {
    "en": re.compile(r"\sof\s"),
    "de": re.compile(r"\s(?:de[rs]|von|aller)\s"),
}
_SENTENCE = re.compile(r"[.!?]\s+(?=[A-Z\u00c4\u00d6\u00dc])")
_GIVEN = re.compile(
    rf"(?<!\w)(?:(?:Pr?|[pqEHI\u03c0\u2119\ud835\udd3c]|Var|Cov)[\w{_LOW}]?\s?[(\[]"
    # "P(|x| > t | y)": the bars of a value inside are no "given"
    r"(?:[^()\[\]|]|\|[^|\s][^|]{0,12}\|){1,40}?(?P<bar>\s?\|\s?)"
    rf"|[A-Za-z{_GREEK}]\([^()\[\]|]{{1,30}}?(?P<spaced>\s\|\s))(?=[^()\[\]|]{{1,60}}[)\]])"
)
_SUCH_THAT = re.compile(
    r"\{[^{}|:]{1,40}?(?:(?P<bar>\s?\|\s?)|(?P<colon>\s:\s))(?=[^{}|]{0,80}?[=<>\u2264\u2265\u2208\u2260][^{}|]{0,80}\})"
)
_TO_A_LIMIT = re.compile(
    rf"(?<![\w.])[A-Za-z{_GREEK}][{_LOW}]?(?P<arrow>\s?(?:\u2192|->)\s?)(?=[+\u2212-]?\u221e|0(?![\w.,]\d|\w)|[a-z{_GREEK}]\u2080)"
)
_MAP = re.compile(
    rf"(?<!\w)[A-Za-z{_GREEK}](?:[\dA-Z{_LOW}]|\u2032)?(?P<colon>\s?[:\u2236]\s?)"
    # no words: "Step a: Go \u2192 next"; a PDF's "Rdu" is a space with its raised letters
    rf"(?=(?![A-QS-Z][a-z]|[a-z]{{2}})[^\s:\u2192.;)][^:\u2192;.]{{0,30}}?(?P<arrow>\s?\u2192\s?){_OPERAND})"
)
# PDF fonts give the arrow with a foot as "7" and "\u2192"
_MAPS_TO = re.compile(
    r"(?<=[\w)\]\u2032|\u2016\u2225\u2309\u230b])(?P<arrow>\s7\u2192\s?)"
    rf"(?={_OPERAND})"
)
# an algorithm's step, "x \u2190 x + 1", "S \u2190 0"; "A \u2190 B" may be a reaction (#3052)
_BECOMES = re.compile(
    rf"(?<![\w.])(?P<name>[A-Za-z{_GREEK}][\w{_LOW}\u2032]{{0,2}})(?:"
    # a PDF's long arrow is printed in pieces, "\u2190\u2212"; glued, the minus is the value's
    r"(?P<arrow>\s\u2190[\u2212-]*\s)(?=[\u2212-]?(?P=name)(?![^\W\u00b2\u00b3])|[01\u2205]\s?(?:[.,;)]|\Z))"
    r"|(?P<glued>\u2190)(?=[\u2212-]?(?P=name)(?![^\W\u00b2\u00b3])))"
)
# simple limits only: "\u222b_{e^x}^{n/2}" stays for the eye
_LIMIT = (
    r"\{{(?![^{{}}]*[A-Za-z]{{3}})"  # nor a word: "y-hat" is a second run's
    r"(?P<{0}b>[A-Za-z0-9\u0391-\u03c9\u221e\u2212+,() \u2080-\u209c\u1d62-\u1d65-]{{1,8}})\}}"
    r"|(?P<{0}w>[A-Za-z0-9\u0391-\u03c9\u221e])"
)
_INTEGRAL = re.compile(
    rf"\u222b(?:(?P<low>[{_LOW}]+)(?P<high>[{_HIGH}]+)|_(?:{_LIMIT.format('a')})\^(?:{_LIMIT.format('b')}))\s?"
)
_SUM = re.compile(
    rf"(?P<sign>[\u2211\u03a3\u220f\u03a0\u22c2\u22c3\u2a01\u2a02])(?P<index>[{_LOW_LETTERS}])(?:\u208c(?P<first>[\u2080-\u2089]+)(?P<last>[{_HIGH}]+))?"
    rf"\s?(?={_OPERAND})"
)
_INDEX = re.compile(
    rf"(?<=[A-Za-z{_GREEK}\u00b2\u00b3\])])(?P<index>[{_LOW_LETTERS}](?:[{_LOW_LETTERS}]|[\u208a\u208b\u208c]?[\u2080-\u2089]+)*)"
)
_LIM = re.compile(
    rf"\blim\s?(?:_\{{?)?(?P<of>[a-zA-Z{_GREEK}{_LOW_LETTERS}])\s?(?:\u2192|->)\s?(?P<to>[+\u2212-]?\u221e|0|[a-z]\u2080?)"
    rf"\}}?\s?(?={_OPERAND})"
)
_ROUNDED = re.compile(r"[\u2308\u230a][^\u2308-\u230b]{1,40}(?P<end>[\u2309\u230b])")
_MINUS_ONE = r"(?:\u207b\u00b9|\^\{[\u2212-]1\}|\^\([\u2212-]1\)|\^[\u2212-]1(?!\d))"
_FUNCTION = r"(?:sinh?|cosh?|tanh?|coth?|sec|csc)"
_INVERSE_FUNCTION = re.compile(rf"(?<![\w.])(?P<name>{_FUNCTION}){_MINUS_ONE}(?=\s?[(\w])")
_INVERSE_OF_ONE = re.compile(rf"(?<![\w.])[fgh\u03c6\u03c8](?P<short>{_MINUS_ONE})(?=\()")
_FUNCTION_OVER = re.compile(
    rf"(?<!\w)(?:{_FUNCTION}|ln|log|exp)\s?(?:\([a-z{_GREEK}]\)|[a-z{_GREEK}]\)?)(?P<short>\s?/\s?)"
    rf"(?=(?:[a-z{_GREEK}]|ln|log|sin|cos)(?!\w))"
)
# R's column "Pr(>|t|)"
_TAIL = re.compile(r"(?<!\w)Pr?\((?P<short>>\s?)(?=\|?[tzFTZ\u03c7]\|?\s?[)\u00b2])")
# "\u0394G\u00b0", "\u0394H\u00b0f": the value under standard conditions, no degrees
_STANDARD = re.compile(
    r"(?<!\w)(?:[\u0394\u2206][a-z]{0,3}[GHSE][a-z]{0,3}|E(?=\u00b0\s?=))(?P<short>\u00b0)(?![\dCFK])"
)
_INVERSE_BESIDE = re.compile(r"(?<![\w.])(?<!\d )[A-Z](?P<short>\u207b\u00b9)(?=[a-zA-Z](?!\w))")
_SQUARE_BESIDE = re.compile(r"(?<=[\u03c3\u03a3])(?P<short>\u00b2)(?=I(?!\w))")
# "N(0, \u03c3\u00b2)": the numbers step takes a power after a comma for a note's number
_VARIANCE = re.compile(
    r"(?<!\w)(?:N[a-z]?|LN|Normal|\U0001d4a9)\s?\((?:[^()]|\([^()]{0,20}\)){1,40}?,\s?"
    r"[\u03c3\u03c4\u03c9\u03b4s](?P<short>\u00b2)(?=\s?\))"
)
_SQUARE_OVER = re.compile(rf"(?<!\w)[a-zA-Z{_GREEK}]\u00b2(?P<short>/)(?=[nNkKmT](?!\w))")


def inline_maths(text: str, language: str) -> list[ShortForm]:
    """The signs of the formulas inside `text`, in words, none over another. Those said with a
    digit are the numbers step's (`numbered_maths`): no other step adds one."""
    return [form for form in _all_signs(text, language) if not _numbered(text, form)]


def _numbered(text: str, form: ShortForm) -> bool:
    return bool(
        _DIGIT.search(form.words)
        or _ANY_DIGIT.search(text, form.start, form.end)
        or "\u207b\u00b9" in text[form.start : form.end]
    )


def _all_signs(text: str, language: str) -> list[ShortForm]:
    kept: list[ShortForm] = []
    for whole in sorted(_read(plain_letters(text), language)):
        form = _before_the_space(text, whole)
        if not kept or kept[-1].end <= form.start:
            kept.append(form)
    return kept


def _said_whole(text: str, language: str) -> str:
    """`text` with its signs in words: a limit is read in one piece with its integral."""
    said, at = "", 0
    for form in _all_signs(text, language):
        said += text[at : form.start] + form.words
        at = form.end
    return said + text[at:]


def _before_the_space(text: str, form: ShortForm) -> ShortForm:
    """`form` without its last space, which the next sign's words may take: "\u2211 \u2207f"."""
    if form.words.endswith(" ") and text[form.start : form.end][-1:].isspace():
        return ShortForm(form.start, form.end - 1, form.words[:-1])
    return form


def _read(text: str, language: str) -> Iterator[ShortForm]:
    words = _WORDS[language]
    if _NORM.search(text):
        yield from _norms(text, language)
    if "|" in text or "{" in text:
        yield from _bars(text, language)
    if "\u2192" in text or "->" in text:
        for match in _LIM.finditer(text):
            of = _plain(match["of"], _LOWERED)
            said = words["limit"].format(of, match["to"])
            yield _once(text, match.start(), match.end(), said, language)
        for match in _TO_A_LIMIT.finditer(text):
            yield ShortForm(*match.span("arrow"), words["to"])
        for match in _MAP.finditer(text):
            yield ShortForm(*match.span("colon"), words["from"])
            yield ShortForm(*match.span("arrow"), words["into"])
        for match in _MAPS_TO.finditer(text):
            yield ShortForm(*match.span("arrow"), words["maps"])
    for match in _SUM.finditer(text):
        kind = words[_KINDS[match["sign"]]]
        index = _LOWERED[match["index"]]
        if match["first"]:
            first, last = _plain(match["first"], _LOWERED), _plain(match["last"], _RAISED)
            said = words["row"].format(kind, index, first, last)
        else:
            said = words["over"].format(kind, index)
        yield _once(text, match.start(), match.end(), said, language)
    for match in _INDEX.finditer(text):
        letters = _plain(match["index"], _LOWERED)
        if letters.isalpha() and len(letters) > 2:
            said = f" {letters}"  # "v\u2098\u2090\u2093" is "v max"
        else:  # "x\u1d62\u2c7c", "a\u2099\u208a\u2081"
            said = "".join(
                f" {words.get(part, part)}" for part in re.findall(r"[a-z=+-]|\d+", letters)
            )
        after = text[match.end() : match.end() + 1]
        yield ShortForm(*match.span("index"), said + " " * (after.isalnum() or after == "("))
    for match in _ROUNDED.finditer(text):
        up = match[0][0] == "\u2308"
        if up == (match["end"] == "\u2309"):
            yield ShortForm(match.start(), match.start() + 1, "")
            yield ShortForm(*match.span("end"), words["up" if up else "down"])
    for match in _INVERSE_FUNCTION.finditer(text):
        yield ShortForm(*match.span(), words["inverse of"].format(match["name"]))
    for match in _INVERSE_OF_ONE.finditer(text):
        yield ShortForm(*match.span("short"), words["inverse one"])
    for match in _FUNCTION_OVER.finditer(text):
        yield ShortForm(*match.span("short"), words["by"])
    for match in _TAIL.finditer(text):
        yield ShortForm(*match.span("short"), words["above"])
    for match in _STANDARD.finditer(text):
        after = text[match.end() : match.end() + 1]
        yield ShortForm(*match.span("short"), words["standard"] + " " * after.isalnum())
    for match in _INVERSE_BESIDE.finditer(text):
        yield ShortForm(*match.span("short"), words["inverse"])
    for match in _VARIANCE.finditer(text):
        yield ShortForm(*match.span("short"), words["squared"])
    for match in _SQUARE_BESIDE.finditer(text):
        yield ShortForm(*match.span("short"), words["squared"] + " ")
    for match in _SQUARE_OVER.finditer(text):
        yield ShortForm(*match.span("short"), words["by"])
    for start, end, said in typed_formulas(text, language):
        if said.startswith("the ") and text[max(0, start - 4) : start].lower() == "the ":
            said = said.removeprefix("the ")  # "the max_{x} f(x)"
        whole = said[:1].isalpha() and said not in ("th", "te", "ter", "ten")
        yield _once(text, start, end, said, language) if whole else ShortForm(start, end, said)


def _norms(text: str, language: str) -> Iterator[ShortForm]:
    words = _WORDS[language]
    start = 0
    for stop in (*(end.end() for end in _SENTENCE.finditer(text)), len(text)):
        signs = [match.span() for match in _NORM.finditer(text, start, stop)]
        start = stop
        if len(signs) % 2:
            continue  # "KL(p \u2225 q)", "a \u2225 b"
        for (opened, begins), (closed, ends) in zip(signs[::2], signs[1::2], strict=True):
            inside = text[begins:closed]
            if not inside.strip() or len(inside) > 80:
                continue
            typed = begins - opened == 2
            if typed and not _TYPED_NORM.search(text, max(0, opened - 1), begins + 1):
                continue  # "a || b", code's "or"
            spaced = inside[0].isspace() and inside[-1].isspace()
            if spaced and (_SAID.search(inside) or not _COMPUTED.search(inside)):
                continue  # "a \u2225 b and c \u2225 d" are parallel
            end = (_TYPED_NORM_END if text[ends : ends + 1] in "_^" else _NORM_END).match(
                text, ends
            )
            if end is None:  # it matches the empty string too
                continue
            index = words["infinity"] if end["infinity"] else _plain(end["index"] or "", _LOWERED)
            kind = "" if not index else f"{index}-"
            named = words["norm"].format(kind)
            if inside.strip() in "\u22c5\u00b7\u2022":  # "let \u2016 \u22c5 \u2016 denote"
                bare = named.removesuffix(words["of"])
                follows = text[ends : ends + 1]
                yield _once(text, opened, ends, bare + " " * follows.isalnum(), language)
                continue
            # a PDF sets the signs apart: "\u2225 \u2207f(x) \u2225"
            named = named.rstrip() if inside[0].isspace() else named
            yield _once(text, opened, begins, named, language)
            said = words["squared"] if end["power"] else ""
            follows = text[end.end() : end.end() + 1]
            yield ShortForm(closed, end.end(), said + " " * follows.isalnum())


def _bars(text: str, language: str) -> Iterator[ShortForm]:
    words = _WORDS[language]
    if _SIZES.search(text):
        start = 0
        for stop in (*(end.end() for end in _SENTENCE.finditer(text)), len(text)):
            if _OF_A_SIZE.search(text, start, stop) and not (
                _OF_A_DETERMINANT.search(text, start, stop)
            ):
                for match in _SIZES.finditer(text, start, stop):
                    yield from _sizes(text, match, language)
            start = stop
    for match in _VALUE.finditer(text):
        yield _once(text, *match.span("open"), words["value"], language)
        # its power is the numbers step's ("|N|\u00b3", `closed_powers`)
        yield ShortForm(*match.span("close"), "")
    for match in _VALUES.finditer(text):
        bars = [bar.start() for bar in _BAR.finditer(text, *match.span(match.lastgroup or 0))]
        for opened, closed in zip(bars[::2], bars[1::2], strict=True):
            first = opened == bars[0]
            said = words["value" if first else "values"]
            yield (
                _once(text, opened, opened + 1, said, language)
                if first
                else ShortForm(opened, opened + 1, said)
            )
            yield ShortForm(closed, closed + 1, "")
    for match in _GIVEN.finditer(text):
        yield ShortForm(*match.span("bar" if match["bar"] else "spaced"), words["given"])
    for match in _SUCH_THAT.finditer(text):
        yield ShortForm(*match.span("bar" if match["bar"] else "colon"), words["such"])


def _sizes(text: str, match: re.Match[str], language: str) -> Iterator[ShortForm]:
    words = _WORDS[language]
    bars = [bar.start() for bar in _BAR.finditer(text, *match.span("sizes"))]
    counts = len(bars) == 2 and _COUNTED.match(text, match.end()) is not None
    for opened, closed in zip(bars[::2], bars[1::2], strict=True):
        if counts:
            said = " " if opened > match.start() else ""
        elif opened > match.start():
            said = words["times"]
        elif named := _SIZE_NAMED[language].search(text, max(0, opened - 32), opened):
            told = named["of"] or _OF_WHAT[language].match(text, match.end())
            said = "" if told else words["of"].lstrip()
        else:
            said = words["size"]
        yield ShortForm(opened, opened + 1, said)
        # its power is the numbers step's ("|N|\u00b3", `closed_powers`)
        yield ShortForm(closed, closed + 1, "")


def numbered_maths(text: str, language: str) -> Iterator[Candidate]:
    """The signs said with a digit, an integral's limits, and an algorithm's arrow, which the
    numbers step would else join out of its pieces."""
    plain = plain_letters(text)
    for form in _all_signs(text, language):
        if _numbered(text, form):
            yield _candidate(text, form)
    for match in _BECOMES.finditer(plain) if "\u2190" in plain else ():
        span = match.span("arrow" if match["arrow"] else "glued")
        yield _candidate(text, ShortForm(*span, _WORDS[language]["becomes"]))
    for match in _INTEGRAL.finditer(plain) if "\u222b" in plain else ():
        if match["low"]:
            low, high = _plain(match["low"], _LOWERED), _plain(match["high"], _RAISED)
        else:
            low, high = match["ab"] or match["aw"], match["bb"] or match["bw"]
        low, high = _said_whole(low, language), _said_whole(high, language)
        minus = _WORDS[language]["-"] + " "
        low, high = (re.sub(r"\A[\u2212-]", minus, limit) for limit in (low, high))
        said = _WORDS[language]["integral"].format(low, high)
        form = _once(text, match.start(), match.end(), said, language)
        yield _candidate(text, _before_the_space(text, form))


def _candidate(text: str, form: ShortForm) -> Candidate:
    printed = text[form.start : form.end].strip()
    return Candidate(*form, f'"{printed}" read as "{form.words.strip()}"')


def _once(text: str, start: int, end: int, said: str, language: str) -> ShortForm:
    """The words for a sign, without those said right before it: "the norm \u2016x\u2016"."""
    named = _NAMED[language].search(text, max(0, start - 24), start)
    bare = said.removeprefix("the ")
    if named and bare.startswith(f"{named['word']} "):
        said = bare.removeprefix(f"{named['word']} ")
    elif text[start - 1 : start].isalnum() and start:
        said = f" {said}"
    return ShortForm(start, end, said)


def _plain(signs: str, letters: dict[str, str]) -> str:
    return "".join(letters.get(sign, sign) for sign in signs)
