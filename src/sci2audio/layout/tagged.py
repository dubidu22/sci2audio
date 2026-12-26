"""Layout for documents without positions: EPUB, Markdown and plain text (#75, D-405 to D-418).

A document none of whose items has a box is read from its tags (D-405); the PDF rules,
which read positions and fonts, never see it. Extraction gives one text line per block
element, a line after a ``<br>`` (or a wrapped line of a text file) tagged ``br``, runs that
carry their markup as tags, and `Page.order` for where pictures stand (D-306 to D-311,
D-340 to D-344). Layout reads each page in that order:

- A line tagged ``br`` continues the element of the line just before it; any other line,
  a line after a picture, or a hidden line after a shown one (or the other way round)
  starts a new element, and so do words after a formula and a ``<br>``: the formula is not
  read, and they would be lost (#2479). An element's lines are joined by line breaks, as a
  PDF paragraph's are. Its kind comes from its first line's **context**: the tags all its
  runs share, so an emphasis or inline maths inside a paragraph does not change it.
- Kinds, the first that applies: a line tagged ``hidden`` or ``aria-hidden`` is furniture
  without a role, a ``nav`` (table of contents, landmarks, page list) is furniture
  ``contents``, a whole-line page
  break marker is ``page-number`` (D-411); a note (``doc-endnote``, ``epub:footnote``, ... or
  an ``li`` inside a notes list) is a FOOTNOTE, one block per note (D-414: it stays where the
  file puts it, whole, even where it holds a ``pre`` with ``code``, whose runs lose the
  ``pre`` so the text steps read them as printed, #890); table lines are one TABLE per run
  of them, a ``caption`` inside cut out as
  a CAPTION before it (D-412), but a run without a caption that holds only maths and
  equation numbers is FORMULAs, one a number (#2479, `equations`); SVG text is a FIGURE;
  then the innermost of ``h1``-``h6``
  (HEADING), ``figcaption`` (CAPTION), maths (FORMULA) and ``li`` (LIST_ITEM, D-415),
  except that maths inside a heading or a ``figcaption`` leaves it one. A line of maths
  with nothing beside it but one number "(2)" and the stop of its sentence is a FORMULA too,
  and a line that holds only those joins the formula just before it, or just after it where
  that has no number of its own (#2479, `_with_numbers`). A ``pre`` holding ``code`` (every
  fenced or indented Markdown code block) is CODE, a placeholder (D-542, D-544); a ``pre``
  alone (a poem, an address) keeps its lines as a PARAGRAPH, and so does everything else.
  Each picture is a FIGURE of its own with text "" (D-413), unless it stands between two
  lines of one table, note or SVG.
- A caption's lines in a row are one caption, unless a line opens with a caption label of
  its own ("Figure 3: ..."), which starts the next figure's caption.
- A caption describes a placeholder next to it, looking before or after first as its tag asks
  (before for ``figcaption``, after for a table's ``caption``): because the content carries no
  ``<figure>`` boundaries, it takes the first neighbour not yet taken whose kind fits its
  label's word (#2473), else the first not yet taken, a formula last, else the first (so a
  figure with two captions keeps both).
- Labels are printed in the text, as core asks: a heading's number as in PDF ("1.1"), a
  caption's label ("Table 2"), a display formula's number as PDF formulas have it ("(2)"
  after white space at its end, or beside it) or a TeX ``\\tag{2}``, a note's mark only where
  its text opens with the mark its noteref links to as a word of its own ("1 Text", "1.
  Text"; not "1984 ...") (D-406). A list item carries its marker as label where its text opens with
  one, as PDF list items do (#571): the bullets and numbering `lists` reads, and the
  plain-text bullets "-" and "*"; the marker stays in the text. A list marker that HTML
  numbering adds is not text, so a Markdown or EPUB item without a printed marker carries
  none.
- Heading levels are counted per page, an EPUB spine document or a whole Markdown file
  (D-407): the page's highest rank (``h1`` before ``h2``) gets the page's base level and each
  lower rank one more, gaps closed. The base level is the level of the first outline entry
  that points at the page (after the outline rules of #24), else the base of the page
  before, else 1; a heading an outline entry points at by its item takes that entry's level.
- Where a page has no heading, each outline entry pointing at it starts a section (D-408):
  at the block holding its item, or the page's first block. That block becomes the heading
  when its text is the entry's title (compared as in #24); otherwise the section is titled
  as the entry and starts at the block.
- A section title leaves out noteref marks ("Intro" for a heading printed "Intro1").
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

from sci2audio.core import (
    Block,
    BlockKind,
    Content,
    Document,
    FurnitureRole,
    Item,
    OutlineEntry,
    Page,
    Part,
    Section,
    TextLine,
)
from sci2audio.layout.captions import caption_label, opens_caption
from sci2audio.layout.equations import formulas_of
from sci2audio.layout.headings import (
    outline_entries,
    printed_number,
    section_tree,
    title,
    title_key,
)
from sci2audio.layout.language import choose_language
from sci2audio.layout.lists import printed_marker
from sci2audio.layout.maths import MATHS, aside_number, display_number
from sci2audio.layout.settings import LayoutSettings

# tags that are not element names: attribute tokens (D-307) and flags
_TOKENS = ("#", "epub:", "role:", "lang:", "link:", "href:", "display:", "row:", "rows:")
_FLAGS = frozenset({"br", "hidden", "aria-hidden"})
_HIDDEN = frozenset({"hidden", "aria-hidden"})
_NOTE = frozenset(
    {
        *("role:doc-endnote", "role:doc-footnote", "epub:endnote", "epub:footnote"),
        *("epub:rearnote", "epub:note"),
    }
)
_NOTES = frozenset({"role:doc-endnotes", "epub:endnotes", "epub:footnotes", "epub:rearnotes"})
_NOTE_REF = frozenset({"role:doc-noteref", "epub:noteref"})
_PAGE_BREAK = frozenset({"epub:pagebreak", "role:doc-pagebreak"})
_RANKS = {f"h{rank}": rank for rank in range(1, 7)}

# kinds whose element may hold a picture: one standing between two of their lines joins them
_HOLD_PICTURES = frozenset({BlockKind.TABLE, BlockKind.FOOTNOTE, BlockKind.FIGURE})
_BEFORE, _AFTER = -1, 1  # where a caption looks first for what it describes
_LABEL_KINDS = {
    "table": BlockKind.TABLE,
    "tabelle": BlockKind.TABLE,
    "tab.": BlockKind.TABLE,
    "listing": BlockKind.CODE,
    "quelltext": BlockKind.CODE,
    "figure": BlockKind.FIGURE,
    "fig.": BlockKind.FIGURE,
    "abbildung": BlockKind.FIGURE,
    "abb.": BlockKind.FIGURE,
}
# a plain-text bullet, followed by the item's text (#571): `lists` reads "-" too (#985), not "*"
_TEXT_BULLET = re.compile(r"[-*](?=[^\S\n]+\S)")
# plain text takes up to three digits as a list number (`extraction.text._NUMBERED`), where a
# PDF list's marker is one or two: `lists` keeps its own reading of PDF text
_LONG_NUMBER = re.compile(r"\d{3}[.)](?=[^\S\n]+\S)")


def positioned(content: Content) -> bool:
    """True if any item of the content has a box: then layout reads positions."""
    return any(
        item.box is not None
        for page in content.pages
        for item in (*page.lines, *page.pictures, *page.drawings)
    )


def build_tagged(content: Content, settings: LayoutSettings) -> Document:
    """The document of content without positions, read from its tags. Its `content` is the
    extracted one but for the tags of a ``pre`` holding ``code`` inside a note: those runs
    lose the ``pre`` (`_note_code_inline`): inside a note the code has no block of its own for
    the code notice, and the ``pre`` would keep the text steps from reading it as printed
    inline code (#890). A later comparison of the two contents must expect this."""
    items = content.items()
    units = [unit for page in content.pages for unit in _equations(_merged(_units(page, items)))]
    lines = {line.id: line for page in content.pages for line in page.lines}
    blocks = [_block(unit, lines) for unit in units]
    blocks = _described(blocks, units)
    blocks = _marked(blocks, lines)
    blocks, sections = _Sections(blocks, units, content, settings).build()
    language, source, guess = choose_language(content, settings)
    return Document(
        content=_note_code_inline(content, units),
        language=language,
        blocks=tuple(blocks),
        sections=sections,
        page_labels=tuple("" for _ in content.pages),
        language_source=source,
        language_guess=guess,
    )


def _note_code_inline(content: Content, units: list[_Unit]) -> Content:
    """The content with the code of each note read as inline code (#890). A note stays one
    FOOTNOTE block, as its mark's link and its place need; a ``pre`` holding ``code`` inside
    it has no block of its own for the code notice, so its runs lose the ``pre`` that keeps
    them from being inline code, and the text steps read them as printed (#854). Only tags
    change."""
    notes = {
        item.id
        for unit in units
        if unit.kind is BlockKind.FOOTNOTE
        for item in unit.items
        if isinstance(item, TextLine)
    }
    if not notes:
        return content
    return replace(
        content,
        pages=tuple(
            replace(page, lines=tuple(_without_pre(line, notes) for line in page.lines))
            for page in content.pages
        ),
    )


def _without_pre(line: TextLine, notes: set[str]) -> TextLine:
    if line.id not in notes:
        return line
    runs = tuple(
        replace(run, tags=tuple(tag for tag in run.tags if tag != "pre"))
        if _is_code([tag for tag in run.tags if _is_name(tag)])
        else run
        for run in line.runs
    )
    return replace(line, runs=runs)


# ---- elements --------------------------------------------------------------------------


@dataclass
class _Unit:
    """An element of the page (or a picture), with the kind its tags give."""

    kind: BlockKind
    page: int
    items: list[Item] = field(default_factory=list)
    key: tuple[str, ...] | None = None  # units in a row with one key are one block
    role: FurnitureRole | None = None
    rank: int = 0  # a heading's rank: 1 for h1
    looks: int = _BEFORE  # a caption: where it looks first for what it describes
    opens: bool = False  # a caption line that opens with its own label: a new caption
    joins: bool = False  # its line continues the one before it after a <br>
    aside: bool = False  # its line holds only a formula's number or stop
    number: str = ""  # a formula's, or an aside's


def _units(page: Page, items: dict[str, tuple[Page, Item]]) -> list[_Unit]:
    order = page.order or tuple(item.id for item in (*page.lines, *page.pictures, *page.drawings))
    units: list[_Unit] = []
    near: list[_Unit] = []  # the formulas in a row before this line, with their numbers
    after_line = False
    for item_id in order:
        item = items[item_id][1]
        if not isinstance(item, TextLine):
            units += _with_numbers(near)
            near = []
            units.append(_Unit(BlockKind.FIGURE, page.number, [item]))
            after_line = False
            continue
        last = (near or units)[-1] if after_line else None
        joins = (
            last is not None
            and "br" in item.runs[0].tags
            and _hidden(item) == _hidden(last.items[0])
        )
        after_line = True
        if joins and not near:
            units[-1].items.append(item)
            continue
        unit = _classified(item, page.number)
        unit.joins = joins
        if unit.kind is BlockKind.FORMULA or unit.aside:
            near.append(unit)
            continue
        units += _with_numbers(near)
        near = []
        if joins and units[-1].kind is not BlockKind.FORMULA:
            units[-1].items.append(item)
        else:
            units.append(unit)
    return units + _with_numbers(near)


def _with_numbers(near: list[_Unit]) -> list[_Unit]:
    """The lines `near`, one after the other, each a formula or a line that holds only a
    number or a stop, as units: a stop joins the formula before it, and so does a number where
    that has none yet. A number left over joins the formula right after it, if that got none.
    Where the lines start with a number and hold several formulas, or end with one, each
    number stands before its formula. Maths after a line break goes on with the formula
    before it, until that has its number (#2479)."""
    if not near:
        return []
    formulas = [unit.kind is BlockKind.FORMULA for unit in near]
    leads = bool(near[0].number) and not formulas[0] and (formulas[-1] or sum(formulas) > 1)
    units: list[_Unit] = []
    for k, unit in enumerate(near):
        last = units[-1] if units else None
        if last is None:
            joins = False
        elif last.kind is not BlockKind.FORMULA:
            joins = unit.joins and not formulas[k]
        elif formulas[k]:
            joins = unit.joins and not last.number
        else:
            follows = leads and formulas[min(k + 1, len(near) - 1)]
            joins = not (unit.number and (last.number or follows))
        if last is not None and joins:
            last.items += unit.items
            last.number = last.number or unit.number
        else:
            units.append(unit)
    found: list[_Unit] = []
    for unit in units:
        last = found[-1] if found else None
        if (
            last is not None
            and unit.kind is BlockKind.FORMULA
            and not unit.number
            and last.kind is not BlockKind.FORMULA
            and last.number
        ):
            unit.items = found.pop().items + unit.items
            unit.number = last.number
        found.append(unit)
    return found


def _merged(units: list[_Unit]) -> list[_Unit]:
    """Units in a row with one key as one; pictures between two of them join them."""
    out: list[_Unit] = []
    k = 0
    while k < len(units):
        unit = units[k]
        last = out[-1] if out else None
        if last is not None and last.key is not None and unit.key == last.key and not unit.opens:
            last.items += unit.items
        elif last is not None and last.key and last.kind in _HOLD_PICTURES and _picture(unit):
            j = k
            while j < len(units) and _picture(units[j]):
                j += 1
            if j < len(units) and units[j].key == last.key:
                for picture in units[k:j]:
                    last.items += picture.items
                k = j
                continue
            out.append(unit)
        else:
            out.append(unit)
        k += 1
    return out


def _equations(units: list[_Unit]) -> list[_Unit]:
    """Each table that is an equation table as its formulas (#2479): no caption stands beside
    it, and it holds nothing but maths and numbers (`equations.formulas_of`)."""
    out: list[_Unit] = []
    for k, unit in enumerate(units):
        lines = [item for item in unit.items if isinstance(item, TextLine)]
        if (
            unit.kind is BlockKind.TABLE
            and len(lines) == len(unit.items)
            and all(u.kind is not BlockKind.CAPTION for u in units[max(k - 1, 0) : k + 2])
            and (formulas := formulas_of(lines))
        ):
            out += [
                _Unit(BlockKind.FORMULA, unit.page, [*formula.lines], number=formula.number)
                for formula in formulas
            ]
        else:
            out.append(unit)
    return out


def _picture(unit: _Unit) -> bool:
    return unit.kind is BlockKind.FIGURE and unit.key is None


def _classified(line: TextLine, page: int) -> _Unit:
    context = _context(line)
    names = [tag for tag in context if _is_name(tag)]
    tags = set(context)
    unit = _Unit(BlockKind.PARAGRAPH, page, [line])
    if tags & _HIDDEN:
        unit.kind = BlockKind.FURNITURE
    elif "nav" in names:
        unit.kind, unit.role, unit.key = BlockKind.FURNITURE, FurnitureRole.CONTENTS, ("nav",)
    elif tags & _PAGE_BREAK:
        unit.kind, unit.role = BlockKind.FURNITURE, FurnitureRole.PAGE_NUMBER
    elif (note := _note_key(context)) is not None:
        unit.kind, unit.key = BlockKind.FOOTNOTE, note
    elif "table" in names:
        if "caption" in names[names.index("table") :]:
            unit.kind, unit.key, unit.looks = BlockKind.CAPTION, ("caption",), _AFTER
            unit.opens = opens_caption(line)
        else:
            unit.kind, unit.key = BlockKind.TABLE, ("table",)
    elif "svg" in names:
        unit.kind, unit.key = BlockKind.FIGURE, ("svg",)
    elif _is_code(names):
        unit.kind = BlockKind.CODE  # D-544
    else:
        titled = "figcaption" in context or any(tag in _RANKS for tag in context)
        for tag in reversed(context):
            if tag in MATHS and titled:
                continue  # maths inside a heading or a caption: that decides
            if tag in MATHS:
                unit.kind = BlockKind.FORMULA
            elif tag in _RANKS:
                unit.kind, unit.rank = BlockKind.HEADING, _RANKS[tag]
            elif tag == "figcaption":
                unit.kind, unit.key = BlockKind.CAPTION, ("figcaption",)
                unit.opens = opens_caption(line)
            elif tag == "li":
                unit.kind = BlockKind.LIST_ITEM
            else:
                continue
            break
        if unit.kind in (BlockKind.PARAGRAPH, BlockKind.LIST_ITEM, BlockKind.FORMULA):
            number = display_number(line)
            if number is not None:
                unit.kind, unit.number = BlockKind.FORMULA, number
            elif unit.kind is not BlockKind.FORMULA:
                number = aside_number(line)
                unit.aside, unit.number = number is not None, number or ""
    return unit


def _is_code(names: list[str]) -> bool:
    return "pre" in names and "code" in names[names.index("pre") :]


def _context(line: TextLine) -> tuple[str, ...]:
    """The tags all the line's runs share, outermost first, without a closing ``br``."""
    first, *rest = (run.tags for run in line.runs)
    size = len(first)
    for tags in rest:
        size = min(size, len(tags))
        size = next((k for k in range(size) if tags[k] != first[k]), size)
    shared = first[:size]
    while shared and shared[-1] == "br":
        shared = shared[:-1]
    return shared


def _is_name(tag: str) -> bool:
    return tag not in _FLAGS and not tag.startswith(_TOKENS)


def _hidden(item: Item) -> bool:
    """True for a line whose whole text is hidden."""
    return isinstance(item, TextLine) and bool(set(_context(item)) & _HIDDEN)


def _note_key(context: tuple[str, ...]) -> tuple[str, ...] | None:
    """The tags up to the note element's own, if the context is inside a note: an element
    with a note token, or an ``li`` inside a notes list."""
    in_notes = False
    names = [k for k, tag in enumerate(context) if _is_name(tag)]
    for n, k in enumerate(names):
        end = names[n + 1] if n + 1 < len(names) else len(context)
        own = set(context[k + 1 : end])
        if own & _NOTE or (in_notes and context[k] == "li"):
            return context[:end]
        in_notes = in_notes or bool(own & _NOTES)
    return None


# ---- blocks ----------------------------------------------------------------------------


def _block(unit: _Unit, lines: dict[str, TextLine]) -> Block:
    text, parts, with_line = "", [], False
    for item in unit.items:
        if isinstance(item, TextLine):
            if with_line:
                text += "\n"
            parts.append(Part(item.id, len(text)))
            text += item.text
            with_line = True
        else:
            parts.append(Part(item.id, len(text)))
    kind = unit.kind
    if kind is BlockKind.HEADING and not text.strip():
        kind = BlockKind.PARAGRAPH
    block = Block(kind, text, tuple(parts), role=unit.role)
    label = ""
    if kind is BlockKind.CAPTION:
        label = caption_label(block, lines) or ""
    elif kind is BlockKind.FORMULA:
        label = unit.number
    elif kind is BlockKind.LIST_ITEM:
        label = _list_marker(text)
    return Block(kind, text, tuple(parts), role=unit.role, label=label) if label else block


def _list_marker(text: str) -> str:
    """The marker a list item's text opens with, as PDF list items carry it (#571), or ""."""
    found = _TEXT_BULLET.match(text) or _LONG_NUMBER.match(text)
    return found.group(0) if found else printed_marker(text)


def _described(blocks: list[Block], units: list[_Unit]) -> list[Block]:
    """Each caption pointed at the placeholder next to it, if there is one.

    Because the extracted lines carry no ``<figure>`` boundaries, two items captioned above in
    a row leave the second ``figcaption`` right after the first item (#2473): an untaken
    neighbour whose kind fits the label's word comes first, then any untaken neighbour, a
    formula last (a display formula often ends the text before a figure, #2479), then the first
    neighbour so a single item with two captions keeps both.
    """
    out = list(blocks)
    taken: set[int] = set()
    for index, (block, unit) in enumerate(zip(blocks, units, strict=True)):
        if block.kind is not BlockKind.CAPTION:
            continue
        neighbours = [
            other
            for step in (unit.looks, -unit.looks)
            if 0 <= (other := index + step) < len(blocks) and blocks[other].is_placeholder
        ]
        if not neighbours:
            continue
        words = block.label.split()
        kind = _LABEL_KINDS.get(words[0].lower()) if words else None
        untaken = [n for n in neighbours if n not in taken]
        untaken.sort(key=lambda n: blocks[n].kind is BlockKind.FORMULA)
        fitting = [n for n in untaken if blocks[n].kind is kind]
        target = (fitting or untaken or neighbours)[0]
        out[index] = replace(block, describes=target)
        taken.add(target)
    return out


def _marked(blocks: list[Block], lines: dict[str, TextLine]) -> list[Block]:
    """Each note labelled with the mark its noteref links to, where its text starts with it."""
    marks: dict[str, str] = {}
    for line in lines.values():
        for run in line.runs:
            if not _NOTE_REF & set(run.tags):
                continue
            for tag in run.tags:
                if tag.startswith("link:") and run.text.strip():
                    marks.setdefault(tag[len("link:") :], run.text.strip())
    out = []
    for block in blocks:
        if block.kind is BlockKind.FOOTNOTE:
            mark = next((marks[p.item] for p in block.parts if p.item in marks), "")
            if mark and "\n" not in mark and _opens_with(block.text.lstrip(), mark):
                block = replace(block, label=mark)
        out.append(block)
    return out


def _opens_with(text: str, mark: str) -> bool:
    """True if the text opens with the mark as a word of its own: followed by its end, white
    space, or a "." or ")" and then white space ("1 Text", "1. Text"; not "1984 was")."""
    if not text.startswith(mark):
        return False
    rest = text[len(mark) :]
    return not rest or rest[0].isspace() or (rest[0] in ".)" and rest[1:2].strip() == "")


# ---- headings and sections -------------------------------------------------------------


class _Sections:
    """Heading levels and the section tree (D-407, D-408)."""

    def __init__(
        self,
        blocks: list[Block],
        units: list[_Unit],
        content: Content,
        settings: LayoutSettings,
    ) -> None:
        self.blocks = list(blocks)
        self.units = units
        self.content = content
        self.lines = {line.id: line for page in content.pages for line in page.lines}
        self.entries = [e for e in outline_entries(content) if e.page is not None]
        letters = {
            label
            for block in blocks
            if block.kind is BlockKind.HEADING
            and (label := printed_number(title(block.text), lettered=True)[0])[:1].isalpha()
        }
        self.lettered = len(letters) >= settings.heading_repeats

    def build(self) -> tuple[list[Block], tuple[Section, ...]]:
        heads: dict[int, tuple[int, str]] = {}  # block index → level, title
        base = 1
        firsts = {e.page: e.level for e in reversed(self.entries)}
        by_item = {e.item: e.level for e in reversed(self.entries) if e.item}
        on_page: dict[int, list[int]] = {}
        for k, unit in enumerate(self.units):
            on_page.setdefault(unit.page, []).append(k)
        entries: dict[int, list[OutlineEntry]] = {}
        for entry in self.entries:
            entries.setdefault(entry.page or 0, []).append(entry)
        for page in self.content.pages:
            base = firsts.get(page.number, base)
            indexes = on_page.get(page.number, [])
            headings = [k for k in indexes if self.blocks[k].kind is BlockKind.HEADING]
            if headings:
                ranks = sorted({self.units[k].rank for k in headings})
                for k in headings:
                    level = base + ranks.index(self.units[k].rank)
                    level = next(
                        (by_item[p.item] for p in self.blocks[k].parts if p.item in by_item),
                        level,
                    )
                    heads[k] = (level, self._labelled(k))
            elif indexes:
                holding = {p.item: k for k in indexes for p in self.blocks[k].parts}
                for entry in entries.get(page.number, []):
                    k = holding.get(entry.item) if entry.item else indexes[0]
                    if k is not None and k not in heads:
                        self._from_entry(entry, k, heads)
        found = [(k, level, name) for k, (level, name) in sorted(heads.items())]
        return self.blocks, section_tree(found, len(self.blocks))

    def _labelled(self, k: int) -> str:
        """Give heading `k` its printed number as label; its section title."""
        block = self.blocks[k]
        name = self._title(k)
        label = printed_number(name, self.lettered)[0]
        if label and label in block.text:  # a mark left out may have stood inside it
            self.blocks[k] = replace(block, label=label)
        return name

    def _title(self, k: int) -> str:
        """Block `k`'s text as a section title: its lines as one, without noteref marks
        ("Intro" for "Intro1"); its whole text if that leaves nothing."""
        lines = [self.lines[p.item] for p in self.blocks[k].parts if p.item in self.lines]
        text = "\n".join(
            "".join(run.text for run in line.runs if not _NOTE_REF & set(run.tags))
            for line in lines
        )
        return title(text) or title(self.blocks[k].text)

    def _from_entry(self, entry: OutlineEntry, k: int, heads: dict[int, tuple[int, str]]) -> None:
        """The section an outline entry starts at block `k`, on a page without headings."""
        block = self.blocks[k]
        if block.kind is BlockKind.PARAGRAPH and self._names(entry, k):
            self.blocks[k] = replace(block, kind=BlockKind.HEADING)
            heads[k] = (entry.level, self._labelled(k))
        else:
            heads[k] = (entry.level, " ".join(entry.title.split()))

    def _names(self, entry: OutlineEntry, k: int) -> bool:
        """True if the block's text is the entry's title (#24: a printed number may be taken
        off the front of either)."""
        text = self._title(k)
        mine = {title_key(text), title_key(printed_number(text, self.lettered)[1])}
        theirs = {
            title_key(entry.title),
            title_key(printed_number(entry.title.strip(), self.lettered)[1]),
        }
        return bool(mine & theirs)
