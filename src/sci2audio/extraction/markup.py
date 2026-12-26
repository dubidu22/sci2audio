"""Read one HTML or XHTML document into the lines and pictures of a page (D-306 to D-310).

Shared by the EPUB reader (one spine document per page) and the Markdown reader, which renders
Markdown to HTML first (D-340), so both give layout the same shape: one text line per block
element, made of styled runs whose tags are the markup around them (D-307), bold and italic
from the HTML default rendering (D-308), pictures with their alternative text and `ref`,
`Page.order` for where they stand between the lines, and the page-break markers with the
place where each stands (#135). The annotation beside a formula, which repeats it, is not
read, MathML with a namespace prefix is read as without, and a display formula is a line of
its own, as a browser shows it (#2479). The HTML parser is a copy of CPython 3.13.18's
(`htmlparser`), so broken markup reads the same on every Python version (#175); it recovers
from malformed markup and never expands custom entities or fetches anything.
"""

from __future__ import annotations

import posixpath
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from urllib.parse import unquote, urlsplit

from sci2audio.core import Page, PageMarker, Picture, TextLine, TextRun
from sci2audio.extraction.htmlparser import HTMLParser, endtagopen, locatetagend
from sci2audio.extraction.mathml import ANNOTATIONS, MAX_BOOK, Cell, Formula, table_of
from sci2audio.extraction.mathtext import MathsText

MAX_TAGGED = 100  # nested elements that add tags; deeper ones add none
MAX_TAGS = 200  # tags one element carries, its ancestors' included; more are left out
# lines, pieces of text and pictures read from one book (#158, #174, D-579): a book at the
# limit took about 180 MB to read and 560 MB with layout; The Time Machine holds 873
MAX_ITEMS = 1_000_000
# tags, comments and declarations read from one book (#329, D-777): each costs about 11 µs
# whether or not it holds text, so empty elements were bounded only by bytes (a 64 MB chapter
# of "<p></p>" took 105 s); twice MAX_ITEMS, as real books hold fewer tags than items (The
# Time Machine 0.65 per item), and 2,000,000 empty elements take about 22 s
MAX_MARKUP = 2_000_000
# characters of one line as the file stores them (#329, D-777): a paragraph costs about 16
# times its size to read (one of 64 MB took 1 GB), and layout and the text steps get none longer
MAX_LINE = 4_000_000
# characters of one start or end tag, its "<" and ">" included (#329, D-783): the
# parser's tag regex costs about 150 times a tag's size (one of 8 MB took 1.3 GB), before any
# other limit sees it; The Time Machine's longest tag holds 272
MAX_TAG = 1_000_000

# HTML block elements (and SVG text): each one ends the line before it and starts a new one.
_BLOCKS = frozenset(
    {
        *("address", "article", "aside", "blockquote", "body", "caption", "center", "dd"),
        *("details", "dialog", "dir", "div", "dl", "dt", "fieldset", "figcaption", "figure"),
        *("footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hgroup", "hr"),
        *("html", "legend", "li", "main", "menu", "nav", "ol", "p", "pre", "search"),
        *("section", "summary", "table", "tbody", "td", "text", "tfoot", "th", "thead"),
        *("tr", "ul"),
    }
)
_VOID = frozenset(
    {
        *("area", "base", "br", "col", "embed", "hr", "img", "input", "image", "link"),
        *("meta", "param", "source", "track", "wbr"),
    }
)
_SKIPPED = frozenset({"head", "script", "style", "template"})
_BOLD = frozenset({"b", "strong", "th", "h1", "h2", "h3", "h4", "h5", "h6"})
_ITALIC = frozenset({"i", "em", "cite", "dfn", "var", "address"})
# a printed page's label ("xii", "A-12") is short: a longer one is not a page label, as for
# a PDF's page-label table (#41)
MAX_PAGE_LABEL = 64
_PAGE_BREAK_TYPE, _PAGE_BREAK_ROLE = "pagebreak", "doc-pagebreak"
_WHITE_CHARS = " \t\n\r\f"  # HTML's ASCII white space; a no-break space is text
_WHITE = re.compile(f"[{_WHITE_CHARS}]+")

# a <math display="block"> in one of these stays in its line: two lines would be two headings
# or captions, and a <pre> keeps the lines it was typed in (#2479)
_KEEPS_FORMULA = ("h1", "h2", "h3", "h4", "h5", "h6", "caption", "figcaption", "pre")
_DISPLAY = "display:block"  # the tag of a display formula, for layout
_HIDDEN = frozenset({"hidden", "aria-hidden"})
# the end of a sentence, a clause or a bracket around a formula
_STOP = r"(?:[)\]}\u00bb\u201d\u2019\"']+[.,;:!?\u2026]?|[.,;:!?\u2026])"
# right after a display formula it stays on the formula's line, or the next paragraph would
# start with ", where"
_STOP_AFTER = re.compile(rf"\s*{_STOP}(?=\s|$)")
_NUMBER = r"\((?:[A-Z]\.?)?\d{1,3}(?:\.\d{1,2})*[a-z]?\)"  # "(2)", "(16a)", "(A.2)"
# maths ("\0" for each run) and beside it only one number and a stop. `layout.maths` has the
# pattern too, as no stage may import another; a test runs both over the same lines
_ALONE = re.compile(
    rf"\s*(?:{_NUMBER}\s*)?\0[\0\s]*(?:{_STOP}\s*)?"
    rf"|\s*\0[\0\s]*(?:{_STOP}\s*)?{_NUMBER}\s*(?:{_STOP}\s*)?"
)

# a line of a table that may hold a formula's number or stop: layout decides, from its rows
_NO_WORDS = re.compile(rf"\W*(?:{_NUMBER}\W*)?")
_ASIDE_LENGTH = 40  # characters
_MAX_SPAN = 99  # rows or columns one cell is taken to span
_MAX_COLUMNS = 40  # of a table whose cells are drawn as one formula
_SPAN = re.compile(r"\d{1,5}")
_CELL_ALIGN = re.compile(r"(?:^|\s)ltx_align_(left|right)(?:\s|$)")  # as LaTeXML names it


def clean_path(path: str) -> str | None:
    """A path inside the zip, normalised; None if it leaves the zip's root."""
    path = posixpath.normpath(path.lstrip("/"))
    if path in (".", "") or path.startswith("../") or path == "..":
        return None
    return path


def resolve(base: str, href: str) -> tuple[str | None, str]:
    """The zip path and fragment an `href` in the file at `base` points at; the path is None
    when the link leaves the book (a web address, mail, or a path outside the zip) and for
    an address that cannot be parsed at all (e.g. "http://[x")."""
    try:
        parts = urlsplit(href)
    except ValueError:
        return None, ""
    fragment = unquote(parts.fragment)
    if parts.scheme or parts.netloc:
        return None, fragment
    if not parts.path:
        return base, fragment
    return clean_path(posixpath.join(posixpath.dirname(base), unquote(parts.path))), fragment


def maths_name(tag: str, inside: bool) -> str:
    """The name of a MathML element without its namespace prefix ("m:mi" is "mi", #2479),
    whatever the prefix: a <math>, and `inside` one every element. Any other as it is."""
    name = tag.rsplit(":", 1)[-1]
    return name if inside or name == "math" else tag


def fold(text: str) -> str:
    return _WHITE.sub(" ", text).strip(" ")


def formula_alone(runs: tuple[TextRun, ...]) -> bool:
    """True if a line of these runs prints maths and nothing else but one number and a stop.
    What the file hides (the copy of a formula that KaTeX draws) is not printed."""
    printed = (
        "\0" if "math" in run.tags else run.text.replace("\0", " ")
        for run in runs
        if _HIDDEN.isdisjoint(run.tags)
    )
    return _ALONE.fullmatch("".join(printed)) is not None


# ---- the text of one HTML document -------------------------------------------------------


@dataclass
class Anchors:
    """Where each anchor of the book lands, for links and the outline, filled while reading."""

    pages: dict[str, int] = field(default_factory=dict)  # zip path → page number
    items: dict[tuple[str, str], str] = field(default_factory=dict)  # (path, id) → item id
    links: list[tuple[str, str | None, str]] = field(default_factory=list)  # base, path, frag

    def target(self, path: str | None, fragment: str) -> str | None:
        """`link:` target for a place in the book: an item id, or "p<n>" for a whole page."""
        if path is None or path not in self.pages:
            return None
        if fragment:
            return self.items.get((path, fragment))
        return f"p{self.pages[path]}"


@dataclass
class _Element:
    name: str
    tags: tuple[str, ...]  # its own tags and its ancestors', outermost first
    bold: bool
    italic: bool
    tagged: int  # elements on the way down that added tags, this one included


@dataclass
class _Marker:
    """A page-break marker being read (#135): the label its attributes state, else the text
    it holds, and its place once the line it stands in has ended."""

    label: str  # as `aria-label` or `title` states it; "" when neither does
    cut: int | None = None  # pieces of the line being read that came before it
    item: str = ""
    offset: int = 0
    text: list[str] = field(default_factory=list)  # what it holds, read only without a label
    length: int = 0

    def hold(self, text: str) -> None:
        if self.length <= MAX_PAGE_LABEL:  # more than a label holds is not kept
            self.text.append(text)
            self.length += len(text)

    def marker(self) -> PageMarker | None:
        label = self.label or fold("".join(self.text))
        if not label or len(label) > MAX_PAGE_LABEL:
            return None
        return PageMarker(label, self.item, self.offset)


_LINK = "\x00link:"  # a placeholder tag, replaced once every page is read


class TooMuchText(Exception):
    """A book holds more than its `Budget` allows; the reader turns it into its own
    `ExtractionError` message. `kind` names the limit: "items" (`MAX_ITEMS`), "markup"
    (`MAX_MARKUP`), "line" (`MAX_LINE`) or "tag" (`MAX_TAG`)."""

    def __init__(self, limit: int, kind: str = "items") -> None:
        super().__init__(limit, kind)
        self.limit, self.kind = limit, kind

    def message(self, what: str) -> str | None:
        """The end of the error message for the markup and line limits ("the EPUB holds
        ..."), `what` naming the file kind; None for the item limit, which each reader words
        itself."""
        if self.kind == "markup":
            return (
                f"the {what} holds too much markup to read (more than {self.limit:,} tags,"
                " comments and declarations)"
            )
        if self.kind == "line":
            return f"the {what} holds a paragraph longer than {self.limit:,} characters"
        if self.kind == "tag":
            return f"the {what} holds a tag longer than {self.limit:,} characters"
        return None


def check_line(length: int) -> None:
    """TooMuchText if a line (or an alternative text, or an outline label) of `length`
    characters is longer than `MAX_LINE`."""
    if length > MAX_LINE:
        raise TooMuchText(MAX_LINE, "line")


class TagLimitedParser(HTMLParser):
    """The copied parser, with each start and end tag checked against `MAX_TAG` before the
    parser's own regex runs over the whole tag (#329, D-783). The check matches the
    same regex only up to the limit (`endpos`, so a normal tag copies nothing); a check for
    the next ">" would not do, as a quoted ">" (`<p a=">" a a ...>`) does not end the tag."""

    def check_for_whole_start_tag(self, i: int) -> int:
        _check_tag(self.rawdata, i, 1)  # the parser calls this only before a letter
        return super().check_for_whole_start_tag(i)

    def parse_endtag(self, i: int) -> int:
        if endtagopen.match(self.rawdata, i):  # else a bogus comment, found by its ">"
            _check_tag(self.rawdata, i, 2)
        return super().parse_endtag(i)


def _check_tag(rawdata: str, i: int, skip: int) -> None:
    """TooMuchText if the tag starting at `i` (its name `skip` characters in) is longer than
    `MAX_TAG` characters."""
    match = locatetagend.match(rawdata, i + skip, i + MAX_TAG + 1)
    if match is not None and match.end() > i + MAX_TAG:
        raise TooMuchText(MAX_TAG, "tag")


class Budget:
    """The items read from one book, shared by all its pages: lines, pieces of text and
    pictures, and also each `id` and each link, which are kept for the whole book. A piece
    of text is counted as the file stores it, before pieces of the same style merge into one
    run, so one long line is bounded too; white space that is folded away is never kept and
    counts nothing. The open elements are bounded by the same limit.

    The markup read is counted on its own (`MAX_MARKUP`): every start tag, every end tag that
    closes no open element (one that does is paid for by its start tag), and every comment,
    declaration, processing instruction and CDATA section, so a file of empty elements is
    bounded too (#329)."""

    def __init__(self) -> None:
        self.limit = MAX_ITEMS  # read once, so a book keeps the limits it started with
        self.markup_limit = MAX_MARKUP
        self.used = 0
        self.markup = 0

    def spend(self) -> None:
        self.used += 1
        if self.used > self.limit:
            raise TooMuchText(self.limit)

    def spend_markup(self) -> None:
        self.markup += 1
        if self.markup > self.markup_limit:
            raise TooMuchText(self.markup_limit, "markup")


@dataclass
class Recorder:
    """The formulas of the lines `wanted`, recorded while `PageReader` reads (#2474): each
    wanted line's text, to pair it with a record's, and for each line whose <math> elements
    can all be drawn (`mathml.Formula`), with no other text beside them than a number and a
    stop (`formula_alone`), their cleaned markup. Shared by all pages of a book: once its
    markup passes `MAX_BOOK` characters, its later formulas stay text.

    With `older` the reader gives the lines as it did before #2479, for a record made then:
    annotations read as text, prefixed MathML under the names the file writes, and a display
    formula in the line it stands in.

    `cells` keeps where in its table each line of `found` stands, for `join`."""

    wanted: frozenset[str]
    older: bool = False
    texts: dict[str, str] = field(default_factory=dict)
    found: dict[str, str] = field(default_factory=dict)
    cells: dict[str, Cell] = field(default_factory=dict)
    size: int = 0

    def keep(self, line: TextLine, formulas: list[str | None], cell: Cell | None) -> None:
        if line.id not in self.wanted:
            return
        self.texts[line.id] = line.text
        drawn = [markup for markup in formulas if markup is not None]
        if not formulas or len(drawn) != len(formulas) or self.size > MAX_BOOK:
            return
        if not formula_alone(line.runs):
            return
        markup = "".join(drawn)
        self.size += len(markup)
        self.found[line.id] = markup
        if cell is not None and len(drawn) == 1:
            self.cells[line.id] = cell

    def join(self, groups: Iterable[tuple[str, ...]]) -> None:
        """The lines of each group, cells of one formula of an equation table, drawn as one
        formula under the group's first line; none of them where one cannot be (#2479)."""
        for group in groups:
            parts = [
                (self.cells[line], self.found[line])
                for line in group
                if line in self.cells and line in self.found
            ]
            for line in group:
                self.found.pop(line, None)
            markup = table_of(parts) if len(parts) == len(group) else None
            if markup is not None and self.size <= MAX_BOOK:
                self.size += len(markup)
                self.found[group[0]] = markup


@dataclass
class _Svg:
    """An open <svg>: its title's pieces of text and the pictures it holds (indexes)."""

    title: list[str] = field(default_factory=list)
    pictures: list[int] = field(default_factory=list)
    length: int = 0  # characters of the title, bounded as a line is (#329)


class _Table:
    """An open <table>: the row and the cell being read, and the row of its last line."""

    __slots__ = (
        *("align", "column", "columns", "covered", "free", "line_row", "number", "row", "rows"),
    )

    def __init__(self, number: int) -> None:
        self.number = number  # counted on the page, for `Cell`
        self.row = self.line_row = 0
        self.column = self.free = 0  # the open cell's first column, the first one after it
        self.rows = self.columns = 1  # what the open cell spans
        self.align = ""
        self.covered: dict[int, int] = {}  # a column that a cell above spans → its last row

    def start_row(self) -> None:
        self.row += 1
        self.free = 0

    def start_cell(self, attrs: dict[str, str | None]) -> None:
        self.rows, self.columns = _span(attrs, "rowspan"), _span(attrs, "colspan")
        while self.covered.get(self.free, -1) >= self.row:
            self.free += 1
        self.column, self.free = self.free, min(self.free + self.columns, _MAX_COLUMNS)
        if self.rows > 1:
            last = self.row + self.rows - 1
            self.covered.update(dict.fromkeys(range(self.column, self.free), last))
        found = _CELL_ALIGN.search(attrs.get("class") or "")
        self.align = found[1] if found else (attrs.get("align") or "").strip().lower()

    def cell(self) -> Cell | None:
        """Where the line being read stands; None in a column too far to the right."""
        if self.column + self.columns > _MAX_COLUMNS:
            return None
        return Cell(self.number, self.row, self.column, self.rows, self.columns, self.align)


def _span(attrs: dict[str, str | None], name: str) -> int:
    """The rows or columns a cell spans; "0" is every row that follows."""
    value = (attrs.get(name) or "").strip()
    if not _SPAN.fullmatch(value):
        return 1
    return min(int(value) or _MAX_SPAN, _MAX_SPAN)


class PageReader(TagLimitedParser):
    """One spine document into lines and pictures, in the order the file stores them.

    Work per element and per piece of text does not grow with the nesting depth, so a
    deeply nested hostile file is read in linear time. Every item read is spent from
    `budget` (one per book), and equal tag tuples are kept once (#158).
    """

    def __init__(
        self, number: int, path: str, anchors: Anchors, budget: Budget | None = None
    ) -> None:
        super().__init__(convert_charrefs=True)
        self.number, self.path, self.anchors = number, path, anchors
        self.budget = budget if budget is not None else Budget()
        self.interned: dict[tuple[str, ...], tuple[str, ...]] = {}  # tags of kept pieces
        self.stack: list[_Element] = []
        self.open: Counter[str] = Counter()  # open elements by name
        self.svgs: list[_Svg] = []  # the open <svg>s
        self.segments: list[tuple[str, tuple[str, ...], bool, bool]] = []
        self.lines: list[TextLine] = []
        self.pictures: list[Picture] = []
        self.order: list[str] = []
        self.waiting: list[Picture] = []  # pictures inside the line being read
        # the `data:` address of each picture that has one, by its id, once a caller sets a
        # dict here (#1121); None keeps none, so reading a file holds no address in memory
        self.embedded: dict[str, str] | None = None
        self.pending: list[str] = []  # anchors waiting for the next item
        self.markers: list[_Marker] = []  # the page-break markers, in the file's order
        self.unplaced: list[_Marker] = []  # markers waiting for the next item
        self.inline: list[_Marker] = []  # markers inside the line being read
        self.holding: list[tuple[int, _Marker]] = []  # open markers read for their text
        self.continues = False  # the next line continues an element after a <br>
        self.in_line = False  # text that is kept came since the last line ended (#328)
        self.line_length = 0  # characters of the line being read, as the file stores them
        # the formulas of the wanted lines, once a caller sets a recorder here (#2474); None
        # records none, so reading a book builds no formula
        self.recorder: Recorder | None = None
        self.annotation = 0  # the place on the stack, from 1, of the open annotation, or 0
        self.formula: Formula | None = None  # the <math> being read, while recording
        self.formula_depth = 0  # its place on the stack, counted from 1
        self.formulas: list[str | None] = []  # of the line being read; None: not drawable
        self.maths: MathsText | None = None  # the <math> being read, to write it on its line
        self.maths_depth = 0  # its place on the stack, counted from 1
        self.display = 0  # the place on the stack, from 1, of the open display formula, or 0
        self.typed = False  # it is TeX, not a <math>
        self.opening = False  # nothing of it is read yet: the line before it is still open
        self.displayed = False  # the line being read is a display formula that has ended
        self.anchored = 0  # the anchors in `pending` that came before the line's last words
        self.tables: list[_Table] = []  # the open <table>s
        self.tables_read = 0
        self.last_table: _Table | None = None  # the one the last line stands in

    def read(self, text: str) -> None:
        self.feed(text)
        self.close()
        self.flush()

    def page(self) -> Page:
        for anchor in self.pending:  # anchors after the last item point at the whole page
            self.anchors.items.setdefault((self.path, anchor), f"p{self.number}")
        # a marker after the last item keeps no item: its page starts after this one
        markers = tuple(found for marker in self.markers if (found := marker.marker()))
        return Page(
            self.number,
            lines=tuple(self.lines),
            pictures=tuple(self.pictures),
            order=tuple(self.order),
            markers=markers,
        )

    @property
    def skipping(self) -> bool:
        return self.annotation > 0 or any(self.open[name] for name in _SKIPPED)

    @property
    def older(self) -> bool:
        return self.recorder is not None and self.recorder.older

    def named(self, tag: str) -> str:
        return tag if self.older else maths_name(tag, self.open["math"] > 0)

    # -- parser callbacks

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.start(self.named(tag), dict(attrs))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = self.named(tag)
        self.start(tag, dict(attrs))
        if tag not in _VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if not self.open[tag]:  # one open under its prefix is outside maths
            tag = self.named(tag)
        if not self.open[tag]:  # closes nothing: not paid for by a start tag
            self.budget.spend_markup()
            return
        if tag in _BLOCKS and not self.skipping:
            self.flush()
            self.continues = False
        while self.stack:
            element, noted = self.stack.pop(), self.annotation
            self.closed(element)
            if element.name == tag:
                return
            if noted and not self.skipping and tag in _BLOCKS:
                self.flush()  # it closes a block around an annotation left open
                self.continues = False

    def handle_comment(self, data: str) -> None:
        self.budget.spend_markup()

    def handle_decl(self, decl: str) -> None:
        self.budget.spend_markup()

    def handle_pi(self, data: str) -> None:
        self.budget.spend_markup()

    def unknown_decl(self, data: str) -> None:
        self.budget.spend_markup()
        if data.startswith("CDATA["):  # XHTML may wrap text in a CDATA section
            self.handle_data(data[len("CDATA[") :])

    def handle_data(self, data: str) -> None:
        if self.skipping:
            return
        if self.formula is not None:
            self.formula.text(data)
        if self.open["title"] and self.svgs:
            svg = self.svgs[-1]  # an SVG's title is its pictures' alternative text
            svg.length += len(data)
            check_line(svg.length)
            svg.title.append(data)
            return
        if self.open["pre"]:  # (a line feed right after <pre> gives an empty line: none)
            first, *rest = data.split("\n")
            self.add(first)
            for piece in rest:
                self.flush(continued=True)
                self.add(piece)
            return
        self.add(data)

    # -- building

    def start(self, tag: str, attrs: dict[str, str | None]) -> None:
        self.budget.spend_markup()
        parent = self.stack[-1] if self.stack else None
        if tag in ANNOTATIONS and self.open["math"] and not self.skipping and not self.older:
            self.annotation = len(self.stack) + 1
        if self.skipping or tag in _SKIPPED:
            if self.formula is not None and not self.annotation:
                self.formula.fail()  # a script, a style or a head inside it
            elif self.formula is not None and tag not in _VOID:
                self.formula.start(tag, attrs)  # which drops the annotation by itself
            if tag not in _VOID:
                self.push(_Element(tag, parent.tags if parent else (), False, False, 0))
            return
        if tag in _BLOCKS or tag == "br":
            self.flush(continued=tag == "br")
            if tag != "br":
                self.continues = False
        if anchor := attrs.get("id"):
            self.budget.spend()  # kept for the whole book, in `anchors.items`
            self.pending.append(anchor)
        marker = self.page_break(attrs)
        if tag in ("img", "image"):
            self.picture(attrs)
        if tag in _VOID:
            if self.formula is not None:
                self.formula.void(tag)
            return
        tagged = parent.tagged if parent else 0
        own: tuple[str, ...] = ()
        inherited = parent.tags if parent else ()
        if tag not in ("html", "body") and tagged < MAX_TAGGED:
            own, tagged = self.tags(tag, attrs)[: MAX_TAGS - len(inherited)], tagged + 1
        self.push(
            _Element(
                tag,
                inherited + own,
                tag in _BOLD or bool(parent and parent.bold),
                tag in _ITALIC or bool(parent and parent.italic),
                tagged,
            )
        )
        if self.formula is not None:
            self.formula.start(tag, attrs)
        elif tag == "math" and self.recorder is not None:
            self.formula, self.formula_depth = Formula(attrs), len(self.stack)
        if self.maths is not None:
            self.maths.start(tag, attrs, len(self.stack))
        elif tag == "math" and not self.older and not self.open["pre"]:
            self.maths, self.maths_depth = MathsText(attrs, len(self.stack)), len(self.stack)
        if self.displays(tag, attrs):
            self.display, self.opening, self.typed = len(self.stack), True, tag != "math"
        if tag == "svg":
            self.svgs.append(_Svg())
        if tag == "table":
            self.tables_read += 1
            self.tables.append(_Table(self.tables_read))
        elif self.tables and tag == "tr":
            self.tables[-1].start_row()
        elif self.tables and tag in ("td", "th"):
            self.tables[-1].start_cell(attrs)
        if marker is not None and not marker.label:
            self.holding.append((len(self.stack), marker))

    def displays(self, tag: str, attrs: dict[str, str | None]) -> bool:
        """True if the element just opened is a display formula with a line of its own: a
        <math>, or the TeX of a Markdown file, which stays in its cell in a table. One the
        file hides breaks no line: its sentence is read without it."""
        return (
            _is_block(tag, attrs)
            and not self.older
            and self.open["math"] == (tag == "math")  # not inside another
            and (tag == "math" or not (self.open["td"] or self.open["th"]))
            and not any(self.open[name] for name in _KEEPS_FORMULA)
            and _HIDDEN.isdisjoint(self.stack[-1].tags)
        )

    def page_break(self, attrs: dict[str, str | None]) -> _Marker | None:
        """The marker an element with a page-break token starts (#135), placed where the
        element starts: inside the line being read, or before the next item. Its label is
        its `aria-label`, else its `title` (the accessible name, as a screen reader takes
        it), white space folded."""
        if (
            _PAGE_BREAK_TYPE not in (attrs.get("epub:type") or "").split()
            and _PAGE_BREAK_ROLE not in (attrs.get("role") or "").split()
        ):
            return None
        self.budget.spend()  # kept for the whole book
        label = fold(attrs.get("aria-label") or "") or fold(attrs.get("title") or "")
        marker = _Marker(label)
        self.markers.append(marker)
        if self.in_line:
            marker.cut = len(self.segments)
            self.inline.append(marker)
        else:
            self.unplaced.append(marker)
        return marker

    def push(self, element: _Element) -> None:
        if len(self.stack) >= self.budget.limit:  # unclosed elements: one limit for all
            raise TooMuchText(self.budget.limit)
        self.stack.append(element)
        self.open[element.name] += 1

    def closed(self, element: _Element) -> None:
        while self.holding and self.holding[-1][0] > len(self.stack):
            self.holding.pop()
        if self.formula is not None:
            if len(self.stack) < self.formula_depth:  # its <math> ended
                self.formulas.append(self.formula.markup())
                self.formula = None
            else:
                self.formula.end()
        if self.maths is not None:
            self.maths.end(len(self.stack))
            if len(self.stack) < self.maths_depth:
                self.write_maths()
                self.maths = None
        if len(self.stack) < self.display:  # the display formula ended
            self.displayed = not self.opening and bool(self.segments)
            self.display, self.opening = 0, False
        self.open[element.name] -= 1
        if not self.open[element.name]:  # names of closed elements are not kept
            del self.open[element.name]
        if element.name == "svg" and self.svgs and not self.skipping:
            svg = self.svgs.pop()
            alt = fold("".join(svg.title))
            for index in svg.pictures:
                self.pictures[index] = replace(self.pictures[index], alt=alt)
        if element.name == "table" and self.tables and not self.skipping:
            self.tables.pop()
        if len(self.stack) < self.annotation:
            self.annotation = 0

    def tags(self, tag: str, attrs: dict[str, str | None]) -> tuple[str, ...]:
        found = [tag]
        if _is_block(tag, attrs) and not self.older:
            found.append(_DISPLAY)
        if anchor := attrs.get("id"):
            found.append(f"#{anchor}")
        found += [f"epub:{token}" for token in (attrs.get("epub:type") or "").split()]
        found += [f"role:{token}" for token in (attrs.get("role") or "").split()]
        if language := (attrs.get("lang") or attrs.get("xml:lang") or "").strip():
            found.append(f"lang:{language}")
        if "hidden" in attrs:
            found.append("hidden")
        if (attrs.get("aria-hidden") or "").strip().lower() == "true":
            found.append("aria-hidden")
        if tag == "a" and (href := attrs.get("href")) is not None:
            path, fragment = resolve(self.path, href)
            self.budget.spend()  # kept for the whole book, in `anchors.links`
            self.anchors.links.append((href, path, fragment))
            found.append(f"{_LINK}{len(self.anchors.links) - 1}")
        return tuple(found)

    def picture(self, attrs: dict[str, str | None]) -> None:
        source = attrs.get("src") or attrs.get("xlink:href") or attrs.get("href") or ""
        ref = ""
        if source and not source.startswith("data:"):
            path, _ = resolve(self.path, source)
            ref = path if path is not None else source
        self.budget.spend()
        number = len(self.pictures) + 1
        picture = Picture(f"p{self.number}-i{number}", alt=attrs.get("alt") or "", ref=ref)
        if self.embedded is not None and source.startswith("data:"):
            self.embedded[picture.id] = source
        if self.svgs:
            self.svgs[-1].pictures.append(len(self.pictures))
        self.pictures.append(picture)
        if self.in_line:  # inside a line: placed after that line
            self.waiting.append(picture)
            self.anchored = len(self.pending)
        else:
            self.place(picture.id)

    def add(self, text: str) -> None:
        if not text:
            return
        if self.folded_away(text):  # it does not start a line either: a picture after it
            return  # goes before the line, as a browser shows it (#328)
        for _, marker in self.holding:
            marker.hold(text)
        if (self.opening or self.displayed) and self.printed(text):
            if not self.opening and (stop := _STOP_AFTER.match(text)):
                if self.typed:  # its line holds the TeX alone, by which it is drawn
                    self.part()
                self.segment(stop.group())
                text = text[stop.end() :]
            self.opening = False
            self.part()
            if not text or self.folded_away(text):
                return
        self.segment(text)

    def printed(self, text: str) -> bool:
        """True for text a person sees here: no white space, and nothing the file hides."""
        return _WHITE.fullmatch(text) is None and not (
            self.stack and _HIDDEN & set(self.stack[-1].tags)
        )

    def segment(self, text: str) -> None:
        """Keep a piece of text of the line being read."""
        if self.pending and _WHITE.fullmatch(text) is None:
            self.anchored = len(self.pending)
        self.in_line = True
        self.line_length += len(text)
        check_line(self.line_length)
        self.budget.spend()
        top = self.stack[-1] if self.stack else None
        tags = self.intern(top.tags) if top else ()
        if self.maths is not None:
            self.maths.text(text, len(self.segments))
        self.segments.append((text, tags, bool(top and top.bold), bool(top and top.italic)))

    def write_maths(self) -> None:
        """The pieces of the <math> being read, which end the line so far, written with their
        parts kept apart (`mathtext`, #2479)."""
        if self.maths is None:
            return
        written = self.maths.pieces()
        first = self.maths.first
        self.maths.cut()
        if first is None:
            return
        raw = self.segments[first:]
        self.segments[first:] = [(text, *raw[mark - first][1:]) for text, mark in written]
        self.line_length += sum(len(text) for text, _ in written) - sum(len(s[0]) for s in raw)
        check_line(self.line_length)
        for marker in self.inline:  # it stands before the first piece that came after it
            if (cut := marker.cut or 0) > first:
                after = (n for n, (_, mark) in enumerate(written) if mark >= cut)
                marker.cut = first + next(after, len(written))

    def folded_away(self, text: str) -> bool:
        """White space that `_runs` would drop: outside <pre>, at the start of a line or
        after a piece that ends in white space."""
        return (
            not self.open["pre"]
            and _WHITE.fullmatch(text) is not None
            and (not self.segments or self.segments[-1][0][-1] in _WHITE_CHARS)
        )

    def intern(self, tags: tuple[str, ...]) -> tuple[str, ...]:
        """One tuple for equal tags: 200,000 children of a parent with 200 tags would
        otherwise each keep a copy (#158). Only tags of kept pieces are interned, so
        this holds no more tuples than the budget allows."""
        return self.interned.setdefault(tags, tags)

    def part(self) -> None:
        """End the line being read where a display formula starts or has ended. An anchor or a
        page marker after its last words belongs to what comes next, so that a link to the
        formula finds the formula."""
        formula, self.formula = self.formula, None  # the one that starts is not cut
        words = len(self.segments)
        while words and _WHITE.fullmatch(self.segments[words - 1][0]):
            words -= 1
        first = len(self.inline)
        while first and (self.inline[first - 1].cut or 0) >= words:
            first -= 1
        anchors, markers = self.pending[self.anchored :], self.inline[first:]
        del self.pending[self.anchored :], self.inline[first:]
        self.flush()
        for marker in markers:
            marker.cut = None
        self.pending += anchors
        self.unplaced += markers
        self.formula = formula

    def flush(self, continued: bool = False) -> None:
        """End the line being read; `continued` when a <br> or a line feed in <pre> ends it."""
        self.write_maths()
        if self.formula is not None:  # a formula cut by a line break or a block element
            self.formula.fail()
            self.formulas.append(None)
        keep_white = self.open["pre"] > 0
        runs = _runs(self.segments, keep_white)
        cuts = _cuts(self.segments, keep_white) if self.inline and runs else []
        inline, self.inline = self.inline, []
        self.segments = []
        self.in_line = False
        self.line_length = 0
        if runs:
            self.budget.spend()
            if place := self.in_row(runs):
                runs[0] = replace(runs[0], tags=self.intern((*runs[0].tags, *place)))
            if self.continues:
                runs = [replace(run, tags=self.intern((*run.tags, "br"))) for run in runs]
            line = TextLine(f"p{self.number}-l{len(self.lines) + 1}", tuple(runs))
            self.lines.append(line)
            text = line.text
            for marker in inline:
                offset = min(cuts[marker.cut or 0], len(text))
                if not keep_white and text[offset : offset + 1] == " ":
                    offset += 1  # the page starts with the word after the space
                marker.item, marker.offset = line.id, offset
            self.place(line.id)
            self.continues = continued
            if self.recorder is not None:
                cell = self.tables[-1].cell() if self.tables else None
                self.recorder.keep(line, self.formulas, cell)
        else:
            self.unplaced += inline  # a line of white space only: the next item's
            if not continued:
                self.continues = False
        for picture in self.waiting:
            self.place(picture.id)
        self.waiting = []
        self.formulas, self.displayed = [], False

    def in_row(self, runs: list[TextRun]) -> tuple[str, ...]:
        """The tags that tell layout which row of a table a line of maths, or one that may
        hold a formula's number, stands in (#2479): `row:new` for the first line of a table,
        else `row:<rows after the line before>`, and `rows:<n>` in a cell that spans n rows.
        Counted from the line before, so that a long table repeats few tags."""
        table, before = self.tables[-1] if self.tables else None, self.last_table
        self.last_table = table
        if table is None or self.older:
            return ()
        down = "new" if table is not before else str(table.row - table.line_row)
        table.line_row = table.row
        if not any("math" in run.tags for run in runs):
            text = "".join(run.text for run in runs[: _ASIDE_LENGTH + 1])
            if len(text) > _ASIDE_LENGTH or not _NO_WORDS.fullmatch(text):
                return ()
        return (f"row:{down}", *((f"rows:{table.rows}",) if table.rows > 1 else ()))

    def place(self, item: str) -> None:
        self.order.append(item)
        for anchor in self.pending:
            self.anchors.items.setdefault((self.path, anchor), item)
        self.pending, self.anchored = [], 0
        for marker in self.unplaced:
            marker.item = item
        self.unplaced = []


def _is_block(tag: str, attrs: dict[str, str | None]) -> bool:
    """True for a display formula: a <math>, or an element that `markdown` marks as one."""
    if (attrs.get("display") or "").strip().lower() != "block":
        return False
    return tag == "math" or "math" in (attrs.get("role") or "").split()


def _runs(
    segments: list[tuple[str, tuple[str, ...], bool, bool]], keep_white: bool
) -> list[TextRun]:
    """Runs from the pieces of one line, white space folded as a browser shows it (D-306)."""
    pieces: list[list] = []
    for text, tags, bold, italic in segments:
        if not keep_white:
            text = _WHITE.sub(" ", text)
            if text.startswith(" ") and (not pieces or pieces[-1][0].endswith(" ")):
                text = text[1:]
        if text:
            pieces.append([text, tags, bold, italic])
    if not keep_white:
        while pieces and not pieces[0][0].strip(" "):
            pieces.pop(0)
        while pieces and not pieces[-1][0].strip(" "):
            pieces.pop()
        if pieces:
            pieces[0][0] = pieces[0][0].lstrip(" ")
            pieces[-1][0] = pieces[-1][0].rstrip(" ")
    elif not "".join(piece[0] for piece in pieces).strip():
        return []
    runs: list[TextRun] = []
    for text, tags, bold, italic in pieces:
        if not text:
            continue
        if runs and (runs[-1].tags, runs[-1].bold, runs[-1].italic) == (tags, bold, italic):
            runs[-1] = replace(runs[-1], text=runs[-1].text + text)
        else:
            runs.append(TextRun(text, bold=bold, italic=italic, tags=tags))
    return runs


def _cuts(segments: list[tuple[str, tuple[str, ...], bool, bool]], keep_white: bool) -> list[int]:
    """How many characters of the line `_runs` makes come from the first n pieces, for each
    n: the white space folded as there, but for the spaces `_runs` takes off the line's
    end. One pass, so a line of many markers is read in linear time."""
    cuts = [0]
    spaced = True  # the line so far is empty or ends in a space
    for text, *_ in segments:
        if not keep_white:
            text = _WHITE.sub(" ", text)
            if text.startswith(" ") and spaced:
                text = text[1:]
        if text:
            spaced = text.endswith(" ")
        cuts.append(cuts[-1] + len(text))
    return cuts


def resolve_links(pages: tuple[Page, ...], anchors: Anchors) -> tuple[Page, ...]:
    """Each link placeholder becomes `link:<item id>` (or `link:p<n>`) for a place in the
    book that was read, else `href:<as stored>` (D-307)."""
    if not anchors.links:
        return pages
    names = []
    for href, path, fragment in anchors.links:
        target = anchors.target(path, fragment)
        names.append(f"link:{target}" if target else f"href:{href}")

    def tag(value: str) -> str:
        return names[int(value[len(_LINK) :])] if value.startswith(_LINK) else value

    def resolved(run: TextRun) -> TextRun:
        if not any(value.startswith(_LINK) for value in run.tags):
            return run
        return replace(run, tags=tuple(map(tag, run.tags)))

    out = []
    for page in pages:
        lines = tuple(replace(line, runs=tuple(map(resolved, line.runs))) for line in page.lines)
        out.append(replace(page, lines=lines))
    return tuple(out)
