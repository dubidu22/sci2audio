"""A MathML formula as one line of text, its parts kept apart as the page prints them (#2479).

MathML stores the parts of a formula as elements side by side, so their text alone runs
together: "12" for a half, "mc2" for m c². `MathsText` is told what the reader meets in a
<math> and says how to write it: "1/2", "m c^2", "√(a + b)", "2 ≤ x". Only signs, brackets
and spaces are added, never a word, and what is added goes to the piece of text beside it, so
every piece keeps the tags of its element.

The spelling is what the text steps read best, in English and German. A letter right after a
number stays joined to it ("2xy"): with a space, "2x y" is read "2 times y" and "2k g" "2
thousand g". For the same reason "min" stays joined between a number and a letter.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field

MAX_DEPTH = 60  # levels written by their meaning; what is nested deeper keeps its plain text

_TOKENS = frozenset({"mi", "mn", "mo", "mtext", "ms"})
_WHITE = re.compile(r"[ \t\n\r\f]+")
_INVISIBLE = re.compile("[\u2061-\u2064]")  # function application, invisible times and the like
# signs of Unicode's category Sm that stand before one operand, beside it or around it
_NOT_BETWEEN = frozenset(
    "\u00ac\u2044\u221a\u221b\u221c\u2200\u2202\u2203\u2204\u2205\u2206\u2207\u220f\u2210\u2211"
    "\u2218\u221e\u2220\u2223\u2225|"
)
_BETWEEN = frozenset("-\u00b7\u2217")  # signs between two operands that are not Sm
_LARGE = re.compile("[\u220f-\u2211\u222b-\u2233\u22c0-\u22c3\u2a00-\u2a1c]")  # sums, integrals
# names of functions that take what stands below them as a sum does
_BOUNDED = frozenset(
    {
        "lim",
        "liminf",
        "limsup",
        "max",
        "min",
        "sup",
        "inf",
        "argmax",
        "argmin",
        "arg max",
        "arg min",
    }
)
# ... and others that a number may follow: "ln 2", "sin 2x"
_FUNCTIONS = _BOUNDED | frozenset(
    {"log", "ln", "lg", "exp", "sin", "cos", "tan", "cot", "sec", "csc", "sinh", "cosh", "tanh"}
    | {"arcsin", "arccos", "arctan", "det", "gcd", "deg", "dim", "ker", "arg"}
)
_CELESTIAL = ("\u2299", "\u2609", "\u2295")  # the Sun's and the Earth's, after M, R or L (#3089)
_NORM = "\u2016"
_DIVISION = "\u2215"
_NUMBER = re.compile(r"[+\u2212-]?[\d.,]+")
_DERIVATIVE = re.compile(r"(?P<d>[d\u2202])(?: ?[^\W\d_])?/(?P=d) ?[^\W\d_]")
# an upright letter after a number and a space is its unit ("4 K"), a slanted one a quantity
_UPRIGHT_UNITS = frozenset("KmsgAVWJNCFHTLhM\u03a9\u2126\u00c5\u212b")
_SIGNS = "+-\u2212\u00b1\u2213"
_SPACES = " \t\n\r\f"
_COMMAS = (",", ";")
_LEADING = ("(", "[", "{", "\u27e8", "|", "\u221a")
_RAISED = "(\u2212-"  # what an exponent may start with, besides a letter or a digit
_OPENING, _CLOSING = "([{\u27e8", ")]}\u27e9"
# right after a number it is read "ohms": "2(\u03a9/m)" is no unit, "2\u03a9/m" is one
_OHM = ("\u03a9", "\u2126")
_ION = re.compile(r"\d*[+\u2212-]")  # a charge: "Ca2+"
_ORDINALS = frozenset({"th", "st", "nd", "rd", "te", "ten", "ter", "tes"})  # "nth", "n-te"
# a name that is a unit's after a number: joined to what follows, no unit is read
_UNIT_NAMES = frozenset({"min"})
_ONE_WORD = re.compile(r"\w+(?:[.,]\d+)*")
_WIDTH = re.compile(r"\s*(\d*\.?\d+)\s*em\s*")
_WIDE = 0.5  # em, from which a space the file sets separates: more than one around an operator
_NO_LINE = re.compile(r"\s*0+(?:\.0*)?\s*(?:[a-z]{2}|%)?\s*", re.IGNORECASE)


@dataclass
class _Text:
    text: str
    mark: int | None  # which piece of the reader's it is; None for a sign an element stands for


@dataclass
class _Node:
    name: str
    attrs: dict[str, str | None]
    depth: int
    children: list[_Node | _Text] = field(default_factory=list)


@dataclass
class _Part:
    """A part of the formula, written, and what decides the space beside it."""

    pieces: list[_Text] = field(default_factory=list)
    first: str = ""  # its first and last character
    last: str = ""
    single: bool = False  # one number, letter or name, with or without a sign
    operator: bool = False  # nothing but a sign that may stand between two operands
    signed: bool = False  # ends in a sign with nothing before it to stand between
    waiting: bool = False  # ends in a sign that stands between two operands
    comma: str = ""  # ends in a comma: the character before it, or "," for none
    unit: bool = False  # a unit's letter, or the Sun's mass, as the file sets it
    joined: bool = False  # ends in a number and letters right after it: "2x"
    fraction: bool = False
    raised: bool = False  # ends in an exponent or a root's operand
    indexed: bool = False  # ends in a digit as an index
    # where the operand of a root or the limit of an integral that it ends in starts, of its
    # pieces: it gets brackets where a letter follows
    single_from: int = 0
    before: bool = False  # a space stands before it, or after it, whatever is there
    after: bool = False

    def write(self, text: str, mark: int | None = None) -> None:
        if text:
            self.pieces.append(_Text(text, mark))
            self.first = self.first or text[0]
            self.last = text[-1]

    @property
    def text(self) -> str:
        return "".join(piece.text for piece in self.pieces)

    def take(self, part: _Part) -> None:
        self.pieces += part.pieces
        self.first = self.first or part.first
        self.last = part.last or self.last


class MathsText:
    """One <math> as the reader meets it: `start` with the number of open elements, this one
    included; `text` with the piece of the line it is; `end` with how many are open still."""

    def __init__(self, attrs: dict[str, str | None], depth: int) -> None:
        self.stack = [_Node("math", attrs, depth)]
        self.first: int | None = None  # the first piece of the line that is its own

    def start(self, name: str, attrs: dict[str, str | None], depth: int) -> None:
        node = _Node(name, attrs, depth)
        self.stack[-1].children.append(node)
        self.stack.append(node)

    def end(self, depth: int) -> None:
        while len(self.stack) > 1 and self.stack[-1].depth > depth:
            self.stack.pop()

    def close(self, name: str) -> None:
        """As `end`, for a reader that keeps no stack: the innermost open element `name`."""
        for n in range(len(self.stack) - 1, 0, -1):
            if self.stack[n].name == name:
                del self.stack[n:]
                return

    def text(self, text: str, mark: int) -> None:
        self.stack[-1].children.append(_Text(text, mark))
        if self.first is None:
            self.first = mark

    def cut(self) -> None:
        """Forget what was read, as a line ended inside the <math>: its elements stay open."""
        for node, inner in zip(self.stack, [*self.stack[1:], None], strict=True):
            node.children = [] if inner is None else [inner]
        self.first = None

    def pieces(self) -> list[tuple[str, int]]:
        """The text and the reader's piece it comes from, in the order it is written."""
        found: list[tuple[str, int]] = []
        added = ""  # an opening bracket or a root: it goes with what follows
        for piece in _line(self.stack[0], 0, False).pieces:
            if piece.mark is not None:
                found.append((added + piece.text, piece.mark))
                added = ""
            elif added or not found or piece.text in _LEADING:
                added += piece.text
            else:
                found[-1] = (found[-1][0] + piece.text, found[-1][1])
        if added and found:
            found[-1] = (found[-1][0] + added, found[-1][1])
        return found


def _line(node: _Node | _Text, depth: int, joined: bool) -> _Part:
    """One element written; `joined` when a number, or one with letters, stands before it."""
    if isinstance(node, _Text):
        return _token([node], "", {}, joined)
    name, elements = node.name, [c for c in node.children if isinstance(c, _Node)]
    if name in _TOKENS or depth >= MAX_DEPTH:
        return _token(_texts(node), name, node.attrs, joined)
    if name == "mphantom":
        return _Part()
    if name == "mspace":
        width = _WIDTH.fullmatch(node.attrs.get("width") or "")
        return _Part(after=width is not None and float(width[1]) >= _WIDE)
    depth += 1
    if name == "mfrac" and len(elements) == 2:
        return _fraction(node, elements, depth, joined)
    if name in ("msup", "msubsup", "msub") and len(elements) == (3 if name == "msubsup" else 2):
        return _scripts(name, elements, depth, joined)
    if name in ("munder", "mover", "munderover"):
        base, *beside = elements or [_Node("mrow", {}, depth)]
        written = _line(base, depth, joined)
        if name != "mover" and beside and _is_bounded(written):
            return _bounds(written, beside, depth)
        out = _limits(written, beside, depth, "" if joined else " ")
        out.before = out.after = not joined  # "2k \u00af g" would be read "2 thousand g"
        return out
    if name == "mtable":
        return _spaced(_line(element, depth, False) for element in elements)
    if name in ("mtr", "mlabeledtr"):
        return _spaced(_line(element, depth, False) for element in elements)
    if name == "msqrt":
        return _root(None, _run(node.children, depth, False))
    if name == "mroot" and len(elements) == 2:
        return _root(_line(elements[1], depth, False), _line(elements[0], depth, False))
    if name == "mfenced":
        return _run(_fenced(node, elements), depth, joined)
    return _run(node.children, depth, joined)


def _texts(node: _Node) -> list[_Text]:
    """Every piece of text in the element, however deep."""
    found: list[_Text] = []
    stack: list[_Node | _Text] = [node]
    while stack:
        item = stack.pop()
        if isinstance(item, _Text):
            found.append(item)
        elif item.name != "mphantom":
            stack.extend(reversed(item.children))
    return found


def _token(texts: list[_Text], name: str, attrs: dict[str, str | None], joined: bool) -> _Part:
    """The text of one identifier, number, operator or piece of prose (<mtext>): the white
    space at its ends is dropped as a browser does, but beside prose it still separates."""
    part = _Part()
    spaced = True
    for piece in texts:
        text = _WHITE.sub(" ", _INVISIBLE.sub("", piece.text))
        part.write(text.removeprefix(" ") if spaced else text, piece.mark)
        spaced = part.last in ("", " ")
    ended = part.last == " "
    if ended:
        part.pieces[-1].text = part.pieces[-1].text[:-1]
        part.pieces = [piece for piece in part.pieces if piece.text]
    text = part.text
    if not text:
        return _Part()
    part.last = text[-1]
    part.single = len(text) == 1 or _ONE_WORD.fullmatch(text) is not None
    part.joined = joined and (text in _UNIT_NAMES or (len(text) == 1 and text.isalpha()))
    if name == "mi" and (attrs.get("mathvariant") or "").strip().lower() == "normal":
        part.unit = text in _UPRIGHT_UNITS
    if name == "mtext":
        part.before, part.after = texts[0].text[:1] in _SPACES, ended
    elif name == "mo":
        form = (attrs.get("form") or "").strip().lower()
        fence = (attrs.get("fence") or "").strip().lower() == "true"
        part.operator = form in ("", "infix") and not fence and all(map(_between, text))
        part.signed = part.operator or (form == "prefix" and text in _SIGNS)
        part.comma = "," if text in _COMMAS else ""
        part.before = part.after = len(text) > 1 and text.isalpha()  # "mod"
    return part


def _between(character: str) -> bool:
    """True for a sign that stands between two operands: "+", "=", "≤", "→"."""
    return character in _BETWEEN or (
        character not in _NOT_BETWEEN
        and (unicodedata.category(character) == "Sm" or "\u2190" <= character <= "\u21ff")
        and _LARGE.match(character) is None
    )


def _run(children: Iterable[_Node | _Text], depth: int, joined: bool) -> _Part:
    """Elements side by side."""
    out = _Part()
    count = 0
    children = list(children)
    for n, child in enumerate(children):
        part = _line(child, depth, _joins(out) if count else joined)
        if (
            part.text == "/"
            and 0 < n < len(children) - 1
            and _divides(*children[n - 1 : n + 2 : 2])
        ):
            part.pieces[0].text = part.first = part.last = _DIVISION
        named = isinstance(child, _Node) and part.text in _FUNCTIONS
        if not part.pieces:
            out.after = out.after or part.after
        elif count:
            single = count == 1 and out.signed and part.single
            _add(out, part)
            out.single = single
        else:
            part.before = part.before or out.after
            out = part
        count += bool(part.pieces)
        if named and n + 1 < len(children) and _digit(_first(children[n + 1])):
            out.after = True
    return out


def _first(node: _Node | _Text) -> str:
    text = "".join(piece.text for piece in _texts(node)) if isinstance(node, _Node) else node.text
    return text.strip()[:1]


def _divides(over: _Node | _Text, under: _Node | _Text) -> bool:
    """True if a "/" between the two is heard only when it is said: not in "1/2", "km/h" or
    "\u2202f/\u2202x", which the steps read as they stand."""
    if not isinstance(over, _Node) or not isinstance(under, _Node):
        return False
    for side in (over, under):
        if side.name == "mtext":
            return False
        text = "".join(piece.text for piece in _texts(side)).strip()
        upright = (side.attrs.get("mathvariant") or "").strip().lower() == "normal"
        if side.name == "mi" and (upright or len(text) > 1):
            return False
    return not (over.name == under.name == "mn" or _first(under) in "d\u2202")


def _joins(out: _Part) -> bool:
    """True if a letter would be joined to a number at the end of `out`."""
    parted = out.after or out.fraction or out.raised or out.indexed
    return (out.joined or _digit(out.last)) and not parted


def _add(out: _Part, part: _Part) -> None:
    """`part` after `out`, with the space that keeps them apart."""
    if out.single_from and _unit(out, part):
        # "\u221a2 g" is read "\u221a2 grams", and "\u221a2g" is the root of both
        out.pieces.insert(out.single_from, _Text("(", None))
        out.write(")")
    binary = part.operator and not out.signed and not out.waiting and out.last not in _OPENING
    gap = binary or _apart(out, part)
    before = out.last
    if gap:
        out.write(" ")
    out.take(part)
    out.single = out.operator = False
    out.signed, out.waiting = part.signed and not binary, binary or part.waiting
    out.comma = before if part.comma and len(part.text) == 1 else part.comma
    out.joined = part.joined and not gap
    out.fraction, out.raised, out.indexed = part.fraction, part.raised, part.indexed
    out.single_from = part.single_from and len(out.pieces) - len(part.pieces) + part.single_from
    out.after = part.after


def _apart(out: _Part, part: _Part) -> bool:
    """True if a space stands between the two."""
    a, b = out.last, part.first
    if out.signed or a in _OPENING or b in _CLOSING or part.comma == b or b in ".!":
        return False
    if out.after or part.before:
        return out.indexed or out.fraction or not _unit(out, part)
    if out.waiting:
        return True
    if out.comma:  # "0,05" may be one number
        return not (_digit(out.comma) and _digit(b))
    if _digit(a) and _digit(b):
        return True
    if out.fraction or out.raised:
        return b.isalnum()
    if out.indexed and b.islower():  # "x1 x2", but "H2O"
        return True
    if b.isalpha():
        return a.isalpha() and not out.joined
    return _digit(b) and part.fraction and (a.isalpha() or a in _CLOSING)


def _digit(character: str) -> bool:
    return character.isdecimal()


def _fraction(node: _Node, elements: list[_Node], depth: int, joined: bool) -> _Part:
    over, under = _line(elements[0], depth, joined), _line(elements[1], depth, False)
    if _NO_LINE.fullmatch(node.attrs.get("linethickness") or ""):
        return _spaced([over, under])
    if _DERIVATIVE.fullmatch(f"{over.text}/{under.text}"):  # "dy/dx", not "(d y)/(d x)"
        out = _without_spaces(over)
        out.write("/")
        out.take(_without_spaces(under))
        out.single, out.fraction, out.joined = False, True, False
        return out
    # "2k/s" may be read "2 thousand", "2\u03a9/m" with its unit
    apart = joined and over.last.isalpha()
    out = _grouped(over)
    # the voices leave out the "/" of "a/b", so a fraction of letters gets the sign that the
    # steps read "over" (#3089); "1/2" is a half, "\u03a9/m" a unit
    units = over.unit or under.unit or over.last in _OHM or under.last in _OHM
    numbers = _NUMBER.fullmatch(over.text) and _NUMBER.fullmatch(under.text)
    out.write("/" if units or numbers else _DIVISION)
    out.take(_grouped(under))
    out.single, out.fraction, out.joined = False, True, False
    return _bracket(out) if apart else out


def _without_spaces(part: _Part) -> _Part:
    for piece in part.pieces:
        piece.text = piece.text.replace(" ", "")
    part.pieces = [piece for piece in part.pieces if piece.text]
    return part


def _scripts(name: str, elements: list[_Node], depth: int, joined: bool) -> _Part:
    """An index, an exponent or both beside their base."""
    out = _line(elements[0], depth, joined)
    if _is_bounded(out):  # the limits of a sum or an integral
        if name == "msup":
            return _limits(out, elements[1:], depth, " ")
        return _bounds(out, elements[1:], depth)
    if name != "msup":
        joined = _joins(out) if out.pieces else joined
        index = _line(elements[1], depth, joined)
        # "x1^2" is not read as a power, "x 1^2" is
        charged = name == "msubsup" and _is_charge(elements[2], depth)  # "NO3\u2212"
        index.before = (
            name == "msubsup" and out.last.isalpha() and not joined and not charged
        ) or (out.last in _CLOSING and index.first.isalpha())  # "f(z) i"
        if out.last == _NORM and index.pieces:  # "\u2016x\u2016_2", "\u2016f\u2016_{L^2}"
            _braced(out, "_", index, always=not index.single)
        elif index.text in _CELESTIAL:
            out.take(index)
            out.unit = out.before = True
        elif out.pieces and index.pieces:
            _add(out, index)
        else:
            out.take(index)
        out.indexed, out.after = _digit(out.last), False
    if name != "msub":
        out = _raise(out, _line(elements[-1], depth, False))
    out.single = out.single and len(out.pieces) == 1
    out.operator = out.signed = out.waiting = False
    return out


def _is_charge(exponent: _Node, depth: int) -> bool:
    return _ION.fullmatch("".join(_line(exponent, depth, False).text.split())) is not None


def _is_bounded(base: _Part) -> bool:
    return _LARGE.fullmatch(base.last) is not None or base.text in _BOUNDED


def _bounds(base: _Part, beside: list[_Node], depth: int) -> _Part:
    """A sum, an integral, a limit or a maximum with what stands below and above it, as it is
    typed: "\u2211_{i = 1}^{n}" is heard as "the sum from i equals 1 to n of" (#3089)."""
    out = _Part(before=True, after=True)
    out.take(base)
    for sign, element in zip("_^", beside, strict=False):
        _braced(out, sign, _line(element, depth, False), always=True)
    return out


def _braced(out: _Part, sign: str, part: _Part, *, always: bool) -> None:
    if part.pieces:
        out.write(sign + "{" * always)
        out.take(part)
        if always:
            out.write("}")


def _limits(base: _Part, beside: list[_Node], depth: int, between: str) -> _Part:
    """What stands above and below its base, after it."""
    limits = [_grouped(_line(element, depth, False)) for element in beside]
    out = _spaced([base, *limits], between)
    if limits and limits[-1].single:
        out.single_from = len(out.pieces) - len(limits[-1].pieces)
    return out


def _raise(out: _Part, exponent: _Part) -> _Part:
    """The exponent after its base: with "^" where it is one, and as printed for a prime, a
    star, a degree sign, a charge or the end of an ordinal."""
    first, text = exponent.first, "".join(exponent.text.split())
    joined = text in _ORDINALS or _ION.fullmatch(text) is not None
    if joined:
        for piece in exponent.pieces:
            piece.text = piece.text.replace(" ", "")
    if joined or not out.pieces or not (first.isalnum() or first in _RAISED):
        out.take(exponent)
        out.joined = False
        return out
    ohm = out.joined and out.last in _OHM
    number = _digit(out.last) and _digit(exponent.last)
    out.write("^")
    out.take(_grouped(exponent))
    out.joined = out.indexed = False
    out.raised = not number
    return _bracket(out) if ohm else out


def _root(index: _Part | None, operand: _Part) -> _Part:
    """ "√2", "∛8" and, as no sign says it, "n√x"."""
    out = _Part()
    text = "" if index is None else index.text
    if index is not None and text == "3":
        out.write("\u221b", index.pieces[0].mark)
    else:
        if index is not None and text != "2":
            out.take(_grouped(index))
            out.before = True
        out.write("\u221a", index.pieces[0].mark if index is not None and text == "2" else None)
    out.single_from = 0 if _bracketed(operand) or not operand.single else len(out.pieces)
    out.take(_grouped(operand))
    out.raised = True
    return out


def _grouped(part: _Part) -> _Part:
    """`part` in brackets, unless it is one number or letter or has them already."""
    return part if part.single or not part.pieces or _bracketed(part) else _bracket(part)


def _bracket(part: _Part) -> _Part:
    out = _Part()
    out.write("(")
    out.take(part)
    out.write(")")
    return out


def _bracketed(part: _Part) -> bool:
    if part.first != "(" or part.last != ")":
        return False
    open_brackets = 0
    text = part.text
    for n, character in enumerate(text):
        open_brackets += (character == "(") - (character == ")")
        if not open_brackets:
            return n == len(text) - 1
    return False


def _spaced(parts: Iterable[_Part], between: str = " ") -> _Part:
    """Parts with a space between them, and beside them; but not between a number and a
    letter, which would be read as its unit."""
    out = _Part(before=True, after=True)
    for part in parts:
        if part.pieces:
            if out.pieces and not _unit(out, part):
                out.write(between)
            out.take(part)
    return out


def _unit(out: _Part, part: _Part) -> bool:
    """True if a letter in `part` would be read as the unit of a number that ends `out`:
    "1 m" is a metre."""
    return (
        not part.unit and _digit(out.last) and part.first.isalpha() and not part.text[1:2].isalpha()
    )


def _fenced(node: _Node, elements: list[_Node]) -> Iterator[_Node]:
    """<mfenced> as the row it stands for; its last separator repeats."""

    def sign(text: str) -> _Node:
        return _Node("mo", {"fence": "true"}, 0, [_Text(text, None)])

    opening, closing = node.attrs.get("open", "(") or "", node.attrs.get("close", ")") or ""
    separators = _WHITE.sub("", node.attrs.get("separators", ",") or "")
    yield sign(opening)
    for n, element in enumerate(elements):
        if n and separators:
            yield sign(separators[min(n, len(separators)) - 1])
        yield element
    yield sign(closing)
