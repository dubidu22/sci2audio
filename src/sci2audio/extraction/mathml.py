"""An EPUB's MathML formula, rebuilt from allow-lists for the player to draw (#2474).

The markup comes from the book, so nothing of it passes through as it stands: `Formula`
builds a small tree from the reader's events (`markup.PageReader` with a `Recorder`) and
`Formula.markup` writes new markup from it, with only the elements and attributes listed
here, each attribute's value matched against a fixed pattern and every piece of text
escaped. A formula that cannot be drawn faithfully is not drawn at all: one element outside
the list, a wrong number of children, loose text between elements, a formula cut by a line
break or a block element, more than `MAX_DEPTH` levels or `MAX_ELEMENTS` elements keep the
whole formula as its text (decision 5 of #2474). Depth and count are checked while the tree
is built, so a hostile book never reaches Python's recursion limit.

`mathvariant` is written as Unicode's mathematical letters (bold v as U+1D42F, double-struck R
as U+211D), the table built from Unicode's own data: Chromium ignores every `mathvariant`
but `normal`, so a vector would look like a plain letter. Words in `mtext` stay plain
letters, as a screen reader spells mathematical letters one by one.
"""

from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass, field
from functools import cache

MAX_DEPTH = 60  # levels of one formula, its <math> included
MAX_ELEMENTS = 5_000  # elements of one formula, its <math> included
# characters of cleaned markup kept for one book; past it the later formulas stay text
MAX_BOOK = 20_000_000

_TOKENS = frozenset({"mi", "mn", "mo", "mtext"})
_LAYOUT = frozenset(
    {
        *("mrow", "mfrac", "msqrt", "mroot", "mstyle", "mpadded", "mphantom", "msub"),
        *("msup", "msubsup", "munder", "mover", "munderover", "mmultiscripts"),
        *("mprescripts", "none", "mtable", "mtr", "mtd", "mspace"),
    }
)
_READ = _TOKENS | _LAYOUT | {"semantics", "mfenced"}  # read inside <math>; written: below
# they repeat their formula in TeX, StarMath or content MathML, and are never read (#2479)
ANNOTATIONS = frozenset({"annotation", "annotation-xml"})
_INLINE = frozenset({"span", "b", "i", "em", "strong"})  # inside <mtext>: their text only
_CHILDREN = {
    **dict.fromkeys(("mfrac", "mroot", "msub", "msup", "munder", "mover"), 2),
    **dict.fromkeys(("msubsup", "munderover"), 3),
    **dict.fromkeys(("mspace", "none", "mprescripts"), 0),
}

_BOOLEAN = re.compile(r"true|false")
_LENGTH = re.compile(
    r"[+-]?(?:\d{1,2}(?:\.\d{1,6})?|\.\d{1,6})(?:em|ex|px|in|cm|mm|pt|pc)|0|\d{1,3}(?:\.\d{1,6})?%"
)
_SPACE_WORDS = ("veryverythin", "verythin", "thin", "medium", "thick", "verythick", "veryverythick")


def _named_spaces() -> dict[str, str]:
    """The old named spaces of MathML 2 ("thinmathspace" ...), each as n/18 em."""
    found: dict[str, str] = {}
    for n, word in enumerate(_SPACE_WORDS, 1):
        size = f"{n / 18:.4f}".rstrip("0") + "em"
        found[f"{word}mathspace"] = size
        found[f"negative{word}mathspace"] = f"-{size}"
    return found


_THICKNESS = {"thin": "0.5px", "medium": "1px", "thick": "2px"}
_ALIGN = re.compile(r"left|center|right")


@dataclass(frozen=True)
class _Pattern:
    """An attribute's allowed values: a regular expression matched whole, and keywords
    written as another value."""

    pattern: re.Pattern[str]
    named: dict[str, str] = field(default_factory=dict)

    def clean(self, value: str) -> str | None:
        value = value.strip()
        lowered = value.lower()
        if lowered in self.named:
            return self.named[lowered]
        if self.pattern.fullmatch(lowered):
            return lowered
        return None


_FLAG = _Pattern(_BOOLEAN)
_SIZE = _Pattern(_LENGTH, _named_spaces())
_EVERY = {
    "displaystyle": _FLAG,
    "scriptlevel": _Pattern(re.compile(r"[+-]?\d{1,2}")),
    "dir": _Pattern(re.compile(r"ltr|rtl")),
}
_OWN: dict[str, dict[str, _Pattern]] = {
    "mo": {
        "form": _Pattern(re.compile(r"prefix|infix|postfix")),
        **dict.fromkeys(
            ("fence", "separator", "stretchy", "symmetric", "largeop", "movablelimits"), _FLAG
        ),
        **dict.fromkeys(("lspace", "rspace", "minsize", "maxsize"), _SIZE),
    },
    "mspace": dict.fromkeys(("width", "height", "depth"), _SIZE),
    "mpadded": dict.fromkeys(("width", "height", "depth", "lspace", "voffset"), _SIZE),
    "mfrac": {"linethickness": _Pattern(_LENGTH, _THICKNESS)},
    "mover": {"accent": _FLAG},
    "munder": {"accentunder": _FLAG},
    "munderover": {"accent": _FLAG, "accentunder": _FLAG},
    "mtd": dict.fromkeys(("rowspan", "columnspan"), _Pattern(re.compile(r"[1-9]\d?"))),
}
# the app's own classes for a cell's alignment: its stylesheet aligns them (never
# -webkit-left, with which WebKit misplaces operators); read back as what they mean
_CELL_CLASSES = {"left": "cell-left", "right": "cell-right"}
_CLASS_ALIGN = {name: align for align, name in _CELL_CLASSES.items()}

_WHITE = re.compile(r"[ \t\n\r\f]+")
_OPENING = '<math display="block"'  # what the markup of every formula starts with


class _Undrawable(Exception):
    """The formula cannot be drawn faithfully: it keeps its text."""


@dataclass
class _Node:
    name: str
    attrs: dict[str, str]
    children: list[_Node | str] = field(default_factory=list)


_DROPPED = _Node("annotation", {})  # an annotation in a <semantics>, which is not drawn


class Formula:
    """One <math> element as the reader meets it: `start`, `end` and `text` in the order of
    the file, every start matched by an end, as the reader's own stack closes them; `void`
    for an element that has no end; `fail` when the reader sees it cut. `markup` writes it
    once its <math> has ended, None if it cannot be drawn."""

    def __init__(self, attrs: dict[str, str | None]) -> None:
        self.root = _Node("math", _attributes(attrs))
        self.stack: list[_Node] = [self.root]
        self.count = 1
        self.failed = False
        self.ignoring = 0  # open elements inside an annotation, which is dropped whole

    def fail(self) -> None:
        self.failed = True

    def start(self, name: str, attrs: dict[str, str | None]) -> None:
        if self.failed:
            return
        if self.ignoring:
            self.ignoring += 1
            return
        top = self.stack[-1]
        if name in ANNOTATIONS and top.name == "semantics":
            top.children.append(_DROPPED)
            self.ignoring = 1
            return
        inline = name in _INLINE and top.name in _INLINE | {"mtext"}
        if not inline and (name not in _READ or top.name in _TOKENS | _INLINE):
            self.failed = True
            return
        self.count += 1
        if self.count > MAX_ELEMENTS or len(self.stack) >= MAX_DEPTH:
            self.failed = True
            return
        node = _Node(name, _attributes(attrs))
        top.children.append(node)
        self.stack.append(node)

    def void(self, name: str) -> None:
        """An element the reader keeps no end of (an image, a line break)."""
        if not self.ignoring:
            self.failed = True

    def end(self) -> None:
        if self.failed:
            return
        if self.ignoring:
            self.ignoring -= 1
            return
        if len(self.stack) > 1:
            self.stack.pop()

    def text(self, data: str) -> None:
        if self.failed or self.ignoring:
            return
        top = self.stack[-1]
        if top.name in _TOKENS or top.name in _INLINE:
            top.children.append(data)
        elif _WHITE.sub("", data):
            self.failed = True  # loose text between elements

    def markup(self) -> str | None:
        if self.failed or len(self.stack) != 1:
            return None
        out: list[str] = []
        try:
            _write_children(self.root.children, out, _variant(self.root, ""))
        except _Undrawable:
            return None
        attributes = _written({"display": "block", **_kept(self.root)})
        return f"<math{attributes}>{''.join(out)}</math>"


@dataclass(frozen=True)
class Cell:
    """Where a formula stands in a table of its page: the table, its row there, the first
    column, how many rows and columns the cell spans, and how it is aligned."""

    table: int
    row: int
    column: int
    rows: int = 1
    columns: int = 1
    align: str = ""


def table_of(cells: list[tuple[Cell, str]]) -> str | None:
    """One <math> from the formulas of several cells of one table, each as `Formula.markup`
    wrote it: an <mtr> for each row that holds one, an <mtd> for each cell, empty where the
    table is between them. None for cells of two tables, for two formulas in one place, and
    past `MAX_ELEMENTS` elements (#2479)."""
    if len({cell.table for cell, _ in cells}) != 1:
        return None
    ends: dict[int, int] = {}  # each row that holds a formula → its last column
    for cell, _ in cells:
        ends[cell.row] = 0
    first = min(cell.column for cell, _ in cells)
    places: dict[tuple[int, int], Cell] = {}
    written: dict[Cell, str] = {}
    for cell, markup in cells:
        spanned = [row for row in range(cell.row, cell.row + cell.rows) if row in ends]
        for row in spanned:
            ends[row] = max(ends[row], cell.column + cell.columns - 1)
            for column in range(cell.column, cell.column + cell.columns):
                if places.setdefault((row, column), cell) is not cell:
                    return None
        attributes = {"displaystyle": "true"}
        if len(spanned) > 1:
            attributes["rowspan"] = str(len(spanned))
        if cell.columns > 1:
            attributes["columnspan"] = str(cell.columns)
        if cell.align in _CELL_CLASSES:
            attributes["class"] = _CELL_CLASSES[cell.align]
        inside = markup.removeprefix(_OPENING).removesuffix("</math>")
        written[cell] = f"<mtd{_written(attributes)}><mrow{inside}</mrow></mtd>"
    out = [f"{_OPENING}><mtable>"]
    for row in sorted(ends):
        out.append("<mtr>")
        for column in range(first, ends[row] + 1):
            here = places.get((row, column))
            if here is None:
                out.append("<mtd></mtd>")
            elif (here.row, here.column) == (row, column):
                out.append(written[here])
        out.append("</mtr>")
    out.append("</mtable></math>")
    drawn = "".join(out)
    return drawn if drawn.count("</") <= MAX_ELEMENTS else None


def _attributes(attrs: dict[str, str | None]) -> dict[str, str]:
    return {name: value for name, value in attrs.items() if value is not None}


def _kept(node: _Node) -> dict[str, str]:
    """The node's attributes that are allowed on it, each with its value matched, in the
    order they are listed here."""
    allowed = {**_EVERY, **_OWN.get(node.name, {})}
    kept: dict[str, str] = {}
    for name, pattern in allowed.items():
        if name in node.attrs and (value := pattern.clean(node.attrs[name])) is not None:
            kept[name] = value
    return kept


def _written(attributes: dict[str, str]) -> str:
    return "".join(f' {name}="{html.escape(value)}"' for name, value in attributes.items())


def _variant(node: _Node, inherited: str) -> str:
    return node.attrs.get("mathvariant", inherited).strip().lower() or inherited


def _elements(children: list[_Node | str]) -> list[_Node]:
    """The child elements; text between them is white space, checked as it was read."""
    return [child for child in children if isinstance(child, _Node)]


def _write_children(children: list[_Node | str], out: list[str], variant: str) -> None:
    for child in _elements(children):
        _write(child, out, variant)


def _write(node: _Node, out: list[str], variant: str) -> None:
    name = node.name
    if name == _DROPPED.name:
        raise _Undrawable  # only <semantics> holds an annotation, and leaves it out
    if name == "semantics":
        first, *rest = _elements(node.children) or [_DROPPED]
        if first is _DROPPED or any(child is not _DROPPED for child in rest):
            raise _Undrawable
        _write(first, out, variant)
        return
    if name == "mfenced":
        _write(_fenced(node), out, variant)
        return
    if name in ("mtr", "mtd", "mprescripts", "none"):
        raise _Undrawable  # only inside a table or an <mmultiscripts>, written there
    children = _elements(node.children)
    if name in _CHILDREN and len(children) != _CHILDREN[name]:
        raise _Undrawable
    variant = _variant(node, variant) if name == "mstyle" else variant
    kept = _kept(node)
    if name in _TOKENS:
        own = _variant(node, variant)
        text = "".join(_text(node))
        text = _WHITE.sub(" ", text).strip(" ")
        if name != "mtext":
            text = _styled(text, own)
        if name == "mi" and own == "normal":
            kept["mathvariant"] = "normal"
        out.append(f"<{name}{_written(kept)}>{html.escape(text, quote=False)}</{name}>")
        return
    out.append(f"<{name}{_written(kept)}>")
    if name == "mtable":
        _write_table(node, out, variant)
    elif name == "mmultiscripts":
        _write_scripts(children, out, variant)
    else:
        for child in children:
            _write(child, out, variant)
    out.append(f"</{name}>")


def _text(node: _Node) -> list[str]:
    """A token's text, the text of the inline elements inside an <mtext> included."""
    found: list[str] = []
    stack: list[_Node | str] = [node]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            found.append(item)
        else:
            stack.extend(reversed(item.children))
    return found


def _fenced(node: _Node) -> _Node:
    """<mfenced> as the <mrow> it stands for: Chromium does not draw it and would lose the
    brackets. Its separators are its characters without white space, the last one repeating."""
    opening = node.attrs.get("open", "(")
    closing = node.attrs.get("close", ")")
    separators = _WHITE.sub("", node.attrs.get("separators", ","))
    row: list[_Node | str] = []
    if opening.strip():
        row.append(_Node("mo", {}, [opening.strip()]))
    for n, child in enumerate(_elements(node.children)):
        if n and separators:
            row.append(_Node("mo", {}, [separators[min(n - 1, len(separators) - 1)]]))
        row.append(child)
    if closing.strip():
        row.append(_Node("mo", {}, [closing.strip()]))
    return _Node("mrow", {}, row)


def _aligns(node: _Node) -> list[str]:
    value = node.attrs.get("columnalign", "")
    found = [word for word in value.lower().split() if _ALIGN.fullmatch(word)]
    return found if len(found) == len(value.split()) else []


def _write_table(table: _Node, out: list[str], variant: str) -> None:
    columns = _aligns(table)
    for row in _elements(table.children):
        if row.name != "mtr":
            raise _Undrawable
        own = _aligns(row) or columns
        out.append(f"<mtr{_written(_kept(row))}>")
        column = 0
        for cell in _elements(row.children):
            if cell.name != "mtd":
                raise _Undrawable
            align = (_aligns(cell) or [_at(own, column)])[0]
            align = _CLASS_ALIGN.get(cell.attrs.get("class", "").strip(), align)
            kept = _kept(cell)
            column += int(kept.get("columnspan", "1"))
            if align in _CELL_CLASSES:
                kept["class"] = _CELL_CLASSES[align]
            out.append(f"<mtd{_written(kept)}>")
            for child in _elements(cell.children):
                _write(child, out, variant)
            out.append("</mtd>")
        out.append("</mtr>")


def _at(aligns: list[str], column: int) -> str:
    """A row's or table's alignment of `column`: its last value repeats; "" for none."""
    return aligns[min(column, len(aligns) - 1)] if aligns else ""


def _write_scripts(children: list[_Node], out: list[str], variant: str) -> None:
    """<mmultiscripts>: a base, then pairs of scripts, before and after one <mprescripts>."""
    if not children or children[0].name in ("mprescripts", "none"):
        raise _Undrawable
    marks = [n for n, child in enumerate(children) if child.name == "mprescripts"]
    if len(marks) > 1:
        raise _Undrawable
    cut = marks[0] if marks else len(children)
    if (cut - 1) % 2 or (len(children) - cut - (1 if marks else 0)) % 2:
        raise _Undrawable
    _write(children[0], out, variant)
    for child in children[1:]:
        if child.name in ("mprescripts", "none"):
            if _elements(child.children):
                raise _Undrawable
            out.append(f"<{child.name}></{child.name}>")
        else:
            _write(child, out, variant)


def _styled(text: str, variant: str) -> str:
    table = _letters().get(variant)
    if not table:
        return text
    return "".join(table.get(character, character) for character in text)


_VARIANTS = (  # MathML's name of each style, longest first, by the words Unicode names it with
    ("SANS-SERIF BOLD ITALIC", "sans-serif-bold-italic"),
    ("SANS-SERIF BOLD", "bold-sans-serif"),
    ("SANS-SERIF ITALIC", "sans-serif-italic"),
    ("SANS-SERIF", "sans-serif"),
    ("BOLD ITALIC", "bold-italic"),
    ("BOLD SCRIPT", "bold-script"),
    ("BOLD FRAKTUR", "bold-fraktur"),
    ("DOUBLE-STRUCK", "double-struck"),
    ("MONOSPACE", "monospace"),
    ("FRAKTUR", "fraktur"),
    ("SCRIPT", "script"),
    ("ITALIC", "italic"),
    ("BOLD", "bold"),
)
_LETTERLIKE = (
    ("SCRIPT ", "script"),
    ("BLACK-LETTER ", "fraktur"),
    ("DOUBLE-STRUCK ", "double-struck"),
)
_LATIN = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


@cache
def _letters() -> dict[str, dict[str, str]]:
    """Each `mathvariant`'s characters, from Unicode's data: a character of U+1D400 to
    U+1D7FF whose decomposition is `<font>` of a plain one, its style from its name. The
    places that block leaves empty for letters Unicode had already (italic h, double-struck
    R, script L ...) are filled from U+2100 to U+214F: the character there of that letter
    whose name names that style or none (italic h is "PLANCK CONSTANT")."""
    table: dict[str, dict[str, str]] = {}
    letterlike: dict[str, list[tuple[str, str | None]]] = {}
    for code in range(0x2100, 0x2150):
        character = chr(code)
        base = _font_of(character)
        if base is None:
            continue
        name = unicodedata.name(character, "")
        style = next((v for words, v in _LETTERLIKE if name.startswith(words)), None)
        if name.startswith("DOUBLE-STRUCK ITALIC"):
            continue  # no style of MathML's
        letterlike.setdefault(base, []).append((character, style))
        if style is not None:
            table.setdefault(style, {}).setdefault(base, character)
    for code in range(0x1D400, 0x1D800):
        character = chr(code)
        name = unicodedata.name(character, "")
        base = _font_of(character)
        if name.startswith("MATHEMATICAL ") and base is not None:
            rest = name[len("MATHEMATICAL ") :]
            style = next((v for words, v in _VARIANTS if rest.startswith(words + " ")), None)
            if style is not None:
                table.setdefault(style, {})[base] = character
        elif not name and code < 0x1D400 + 52 * 13:  # a place left empty: a Latin letter
            place = code - 0x1D400
            style = _VARIANTS_IN_ORDER[place // 52]
            letter = _LATIN[place % 52]
            found = [c for c, s in letterlike.get(letter, []) if s in (style, None)]
            if len(found) == 1:
                table.setdefault(style, {})[letter] = found[0]
    return table


# the order of the styles of the Latin letters from U+1D400 on, 52 letters each
_VARIANTS_IN_ORDER = (
    *("bold", "italic", "bold-italic", "script", "bold-script", "fraktur", "double-struck"),
    *("bold-fraktur", "sans-serif", "bold-sans-serif", "sans-serif-italic"),
    *("sans-serif-bold-italic", "monospace"),
)


def _font_of(character: str) -> str | None:
    """The plain character `character` is a font form of, by Unicode's decomposition."""
    decomposition = unicodedata.decomposition(character)
    if not decomposition.startswith("<font> "):
        return None
    codes = decomposition.split()[1:]
    return "".join(chr(int(code, 16)) for code in codes) if len(codes) == 1 else None
