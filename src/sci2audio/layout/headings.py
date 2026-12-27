"""Headings and the section tree (Issue #21 step 3).

A heading is a short block set apart from the running text: bold, or set larger than the
body text. Its printed number ("2.1", "A.3") gives its level, one per part; numbered
headings of one level share one style, so a short bold line in another style (a table's
header row, a checklist entry) is not one of them. A heading without a number counts at
level 1 when it is set like the numbered level-1 headings ("References"), when its whole
text is a usual section name ("Abstract"), or when it is set more prominently than any
numbered heading after the first of them: a common title over the appendices, which then
move one level down. A document without numbered headings takes its heading styles from
the short, larger-than-body lines that stand over running text more than once; the most
prominent style is level 1.

Some styles (IEEE) number their sections with Roman numerals and their subsections with
letters: "II. Method", then "A. Setup" (#49). A Roman number is a heading number only with
a dot after it, and only when the document's Roman numbers, in reading order, count up from
"I" without a gap or a repeat, at least `heading_repeats` of them, and Arabic numbers do not
number the document (fewer than `heading_repeats` of them, and no more than the Roman ones:
else "I." and "II." are a bold list inside an Arabic section). Then each is a level-1
number, kept as printed ("IV"); a letter written with a dot is one level deeper ("A" at
level 2, "A.1" at level 3), and an Arabic number is no heading number. A single letter that
is not the next Roman number in the count ("I" or "V" after "H" or "U") stays a letter. A
heading the outline adds (rule 4 below) is read the same way: a Roman number only when it
is the next after the Roman sections before it, a letter only with its dot, an Arabic
number not at all. In a document numbered in Arabic, a letter still numbers an appendix at
level 1. Under a lettered subsection, a number with a closing parenthesis ("1) Hardware") is
one level deeper than the letter, kept as printed ("1)", #798). The letter must be a heading
the font rules keep, in the same Roman section: before the first such letter of a Roman
section, and in a document that is not Roman, "1)" is no heading number, so a "1)" list item
stays a list item unless it is set like these headings. The "1)" numbers take their style
from each other, not from the letters at their depth ("A.1.", #918). The outline reads them
the same way. Such a heading may be run into its paragraph ("1) Hardware: The board …"):
extraction gives the bold or italic "1) Hardware:" a line of its own (#826), and a block that
opens with it is read as the heading and the rest (#963). The heading counts only as such a
"1)" number, may end in its colon and be set in italic, and its title drops the colon; when
the rules don't take it, its block stays whole, as printed.

IEEE may set its headings in the body text's font and size: the sections centred in
small capitals, which the font does not name, the subsections in italics (#1763). Then no
font rule keeps them, and they are found by their number and their place instead. A line of
its own, centred in its column, that opens with a Roman number, its dot and a space is a
section number, when at least `heading_repeats` such lines count up as the Roman sections do
above. Beside them, a line of its own centred in its column whose whole text is one of
`back_matter_names` ("Acknowledgment", "References", "Appendix") is a level-1 heading
without a number. Under such a heading a line of its own opening with a letter and its dot,
the letters in running order from "A" under each, is a subsection when it is set apart from
the body text: in italics, or followed by a new paragraph. "1)" headings under these
letters are found as under any other. A document none of whose lines is placed so stays
with the font rules alone, and so does one whose placed lines do not count up.

In such a document a subsection heading may stand at the foot of a column, under a
paragraph that goes on at the top of the next column (#1778, Jones p8). The paragraph
builder reads the heading's line into that paragraph, so a paragraph's last printed line,
a line of its own opening with a letter and its dot, with no more below it in its column on
its page than the lines of the one paragraph read after it, is cut off and judged as any
other letter: it stays a heading only when it is the next letter in running order, set
apart from the body text. Then the paragraph it interrupted goes on with the next column's
first line, when that line is no heading and goes on with the sentence: it opens in lower
case, or the paragraph does not end in a full stop ("!" and "?" count, a full stop after
an abbreviation does not). A cut not taken is joined again, as printed.

A heading stands over text no larger than the body text, or over another heading: the
title, the authors and their affiliations at the top of a paper are not headings. Nor is an
unnumbered line right under the title, before the first heading: a subtitle, or the title in
a second language (#2848). One of `section_names` ("Abstract") still is. The body
size these rules measure against leaves out the abstract and the reference list, which a
journal may set smaller than the running text, so that a long reference list does not make
the running text under each heading "larger" (#1808). Each is found by the name over it, a
block whose whole text is one of `unmeasured_names`, and runs over the paragraphs and list
items after it while they keep the size of the first of them and none of them is short and
bold, as a heading is. Where nothing else is left, every line counts.

A heading may also be marked by a rule drawn under it rather than by its style (#48, D-385
to D-391). In a document that numbers its headings, after the first of them, a block that
may be a heading, has no number and holds a rule under its last line is a level-1 heading,
also after a common title over the appendices, whose shift goes on for the numbered headings
after it ("ACL 2023 Responsible NLP Checklist", set like the subsections, with a rule under
it across the page). The rule is one of the block's own graphic parts, where the graphics
step put it (#58, D-90): at most `line_width` em thick, its top between the middle of the
last row and `heading_rule_gap` em below it, across the whole row and at least
`heading_rule_reach` em longer than its words at one end, so an underline of the words
themselves (a link) does not count. The last row is the block's lines that stand at its
last line's height: a table's header row split into cells is measured as one row.

The file's own outline (PDF bookmarks, #24) is a second signal, used after the font rules and
settled by these rules (D-270 to D-272):

1. The font rules go first and are never undone: every heading they find stays, with its
   level and printed number, whatever the outline says (outlines are often partial).
2. An outline entry adds a heading the font rules missed when exactly one paragraph block
   on the entry's page has the entry's title as its whole text: compared after NFKC, case
   folding and folding white space, with a printed number taken off the front of the block
   (and of the entry, if it has one). No match, or more than one, and the entry is ignored;
   so is an entry with no letters.
3. A single top entry with entries under it names the document, not a heading: it is
   skipped and the entries under it move up one level. An entry whose text is the file's
   own title is skipped too, and so is one that names a second title under the title:
   Word writes it into the outline when it has a heading's paragraph style (#2848).
4. An added heading's level comes from its printed number when it has one, one level
   deeper after a common title over the appendices as for the font rules, else from the
   entry's level after rule 3; when both found a heading, the font rules' level stands.
   When two entries name the same block, the first one decides its level.
5. An entry that names the publisher's front matter ("Cover", "Impressum",
   "Inhaltsverzeichnis": `front_matter_names`) on a page without a heading starts a
   level-1 section marked as the publisher's (#456, D-755): a publisher section from the
   outline starts at its page's first block. It ends at the next heading or at the first
   block of the next page any outline entry points to, so the article's own title page
   after it stays out of it; with neither after it, it ends with its own page. Entries
   are taken in page order; the first such section, with no heading before it, starts at
   block 0, so a repository's cover sheet before it joins it. Front matter never holds the
   whole document, and is found only through the outline, never by the pages' looks.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, replace

from sci2audio.core import Block, BlockKind, Box, Content, OutlineEntry, Section, TextLine
from sci2audio.layout.geometry import body_size, run_in_head, same_row, union
from sci2audio.layout.rows import full_stop
from sci2audio.layout.settings import LayoutSettings
from sci2audio.layout.split import split_at

# a printed heading number: "2", "2.1", "A", "A.1", with an optional dot, before the title
_NUMBER = re.compile(r"(?P<label>(?:\d{1,2}|[A-Z])(?:\.\d{1,2})*)\.?\s+(?=\w)")


_ROMAN = r"(?=[IVXL])(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})"

# a heading that is only a Roman numeral: "II", "IV.", "XII"
_NUMERAL = re.compile(_ROMAN + r"\.?")

# a printed Roman section number with its dot, before the title: "IV. Results" (#49)
_ROMAN_NUMBER = re.compile(rf"(?P<label>{_ROMAN})\.\s+(?=\w)")

# a letter numbering a subsection under a Roman section, with its dot: "A. Setup", "A.1."
_LETTER_NUMBER = re.compile(r"(?P<label>[A-Z](?:\.\d{1,2})*)\.\s+(?=\w)")

# a number under a lettered subsection, with its closing parenthesis: "1) Hardware" (#798)
_PAREN_NUMBER = re.compile(r"(?P<label>\d{1,2}\))\s+(?=\w)")

_ROMAN_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}


@dataclass(frozen=True, order=True)
class Style:
    """How a block's letters are set: the size most of them have, and if they are bold.
    Styles order by prominence: larger, then bold."""

    size: float
    bold: bool


@dataclass(frozen=True)
class _Text:
    """A text block in reading order, with its place among all blocks and its style."""

    index: int
    block: Block
    style: Style


def find_headings(
    blocks: list[Block],
    content: Content,
    body: float,
    settings: LayoutSettings,
    columns: dict[str, tuple[float, float]],
) -> tuple[list[Block], tuple[Section, ...]]:
    """The blocks with their headings marked (kind, printed number as label), and the
    section tree the headings make. `columns` gives each line of running text its column's
    left and right edge.

    In a document whose sections are found by their place (#1763), a subsection heading
    read into the paragraph above it at the foot of a column is cut off it, and that
    paragraph goes on in the next column (`_feet`, #1778): the rules are asked again with
    those cuts, and a cut the letter rules do not take is joined again, as printed."""
    lines = {line.id: line for page in content.pages for line in page.lines}
    body = body_size(content, unmeasured(blocks, lines, settings)) or body
    found = _Found.of(blocks, content, lines, body, settings, columns)
    if found.rules.placed:
        cut, feet = _feet(blocks, content, lines, columns, settings)
        if feet:
            again = _Found.of(cut, content, lines, body, settings, columns)
            found = again.footed(feet)
    out = list(found.blocks)
    heads = []
    for index, (level, label) in sorted(found.levels.items()):
        out[index] = replace(found.blocks[index], kind=BlockKind.HEADING, label=label)
        name = title(found.blocks[index].text)
        heads.append((index, level, name[:-1].rstrip() if index in found.run_in else name))
    front = front_matter(found.blocks, content, sorted(found.levels), settings)
    heads += [(start, 1, name) for start, (_, name) in front.items()]
    tree = section_tree(sorted(heads), len(found.blocks))
    return out, _publisher(tree, {start: end for start, (end, _) in front.items()})


@dataclass(frozen=True)
class _Found:
    """What the heading rules found: the blocks (run-in headings cut off their paragraphs
    where the rules took them), the headings' levels and printed numbers by block index,
    the indices of the run-in headings, and the rules themselves."""

    blocks: list[Block]
    levels: dict[int, tuple[int, str]]
    run_in: set[int]
    rules: _Headings

    @staticmethod
    def of(
        whole: list[Block],
        content: Content,
        lines: dict[str, TextLine],
        body: float,
        settings: LayoutSettings,
        columns: dict[str, tuple[float, float]],
    ) -> _Found:
        blocks, heads_at = _run_ins(whole, lines, settings)
        found = [
            (index, block, block_style(block, lines, settings))
            for index, block in enumerate(blocks)
            if (block.kind is BlockKind.PARAGRAPH or _numbered_item(block)) and block.text.strip()
        ]
        sizes = _same_sizes([style.size for _, _, style in found], settings.same_size)
        texts = [
            _Text(index, block, Style(sizes[style.size], style.bold))
            for index, block, style in found
        ]
        drawings = {d.id: d.box for page in content.pages for d in page.drawings}
        rules = _Headings(texts, body, settings, lines, drawings, set(heads_at.values()), columns)
        levels = rules.levels()
        levels |= _from_outline(texts, content, levels, rules)
        blocks, levels, run_in = _rejoin(whole, blocks, heads_at, levels)
        return _Found(blocks, levels, run_in, rules)

    def footed(self, feet: list[_Foot]) -> _Found:
        """What was found with the cuts at the feet of columns (`_feet`): a cut heading the
        rules took as a letter in running order stays cut, and the paragraph it interrupted
        takes in the block it goes on with, unless that block is a heading; any other cut
        is joined again, as printed."""
        blocks, levels = self.blocks, self.levels
        at = {block.parts[0].item: k for k, block in enumerate(blocks) if block.parts}
        in_order = {self.rules.texts[k].block.parts[0].item for k in self.rules.in_order}
        joins: dict[int, int] = {}  # a block's index -> the index of the block it goes on
        for foot in feet:
            head = at.get(foot.head)
            if not head or blocks[head - 1].parts[-1].item != foot.before:
                continue  # (another rule cut the block differently: it stays as found)
            if head not in levels or foot.head not in in_order:
                joins[head] = head - 1
            elif foot.goes_on is not None and at.get(foot.goes_on) not in (None, *levels):
                joins[at[foot.goes_on]] = head - 1
        out: list[Block] = []
        moved: dict[int, int] = {}  # index before the joins -> index after them
        for k, block in enumerate(blocks):
            if k in joins:
                into = joins[k]
                while into in joins:  # (a block that went on in one before it)
                    into = joins[into]
                out[moved[into]] = _joined(out[moved[into]], block)
            else:
                moved[k] = len(out)
                out.append(block)
        kept = {moved[k]: level for k, level in levels.items() if k in moved}
        return _Found(out, kept, {moved[k] for k in self.run_in if k in moved}, self.rules)


@dataclass(frozen=True)
class _Foot:
    """A heading line cut off the foot of a column from the paragraph it was read into
    (`_feet`): the ids of its line and of the paragraph's line before it, and of the first
    line of the block the paragraph goes on with in the next column, if it does."""

    head: str
    before: str
    goes_on: str | None


def _feet(
    blocks: list[Block],
    content: Content,
    lines: dict[str, TextLine],
    columns: dict[str, tuple[float, float]],
    settings: LayoutSettings,
) -> tuple[list[Block], list[_Foot]]:
    """The blocks with each paragraph whose last printed line may be a subsection heading at
    the foot of a column cut before that line, and the cuts (#1778, Jones p8). The line is a
    line of its own that opens with a letter and its dot ("C. "), and below it in its column
    on its page stand at most the lines of the one paragraph block read right after it; the
    heading rules judge its letter and its looks (`_Headings._placed`). The paragraph goes
    on with the block read next, past that one and the page's furniture, when that block is
    a paragraph whose first line opens the next column and goes on with the sentence: it
    opens in lower case, or the paragraph does not end a sentence (`full_stop`)."""
    pages = {line.id: page.number for page in content.pages for line in page.lines}
    out: list[Block] = []
    feet: list[_Foot] = []
    for index, block in enumerate(blocks):
        cut = _foot_line(block, lines, settings)
        below = _under(cut, block, lines, columns, pages) if cut is not None else None
        under = blocks[index + 1] if index + 1 < len(blocks) else None
        if cut is None or below is None or (below and not _holds(under, below)):
            out.append(block)
            continue
        paragraph, head = split_at(block, [block.parts[cut].start])
        after = _next(blocks, index + (1 if below else 0))
        goes_on = None
        if after is not None and _goes_on(paragraph, blocks[after], block, lines, columns, pages):
            goes_on = blocks[after].parts[0].item
        out += [paragraph, head]
        feet.append(_Foot(block.parts[cut].item, block.parts[cut - 1].item, goes_on))
    return out, feet


def _foot_line(block: Block, lines: dict[str, TextLine], settings: LayoutSettings) -> int | None:
    """Where the paragraph's last printed line starts among its parts, if that line is a
    line of its own opening with a letter and its dot after a line break (`_feet`)."""
    if block.kind is not BlockKind.PARAGRAPH or len(block.parts) < 2:
        return None
    boxes = [lines[p.item].box if p.item in lines else None for p in block.parts]
    last = boxes[-1]
    if last is None:
        return None
    first = len(boxes) - 1
    while first > 0 and (box := boxes[first - 1]) is not None:
        if not same_row(box, last, settings.row_overlap):
            break
        first -= 1
    start = block.parts[first].start
    text = block.text[start:]
    if first == 0 or block.text[start - 1 : start] != "\n" or "\n" in text:
        return None
    return first if _LETTER_NUMBER.match(text) else None


def _under(
    cut: int,
    block: Block,
    lines: dict[str, TextLine],
    columns: dict[str, tuple[float, float]],
    pages: dict[str, int],
) -> list[str] | None:
    """The lines of running text below the block's line that starts at part `cut`, in its
    column on its page; None if that line's place is not known."""
    item = block.parts[cut].item
    edges, box = columns.get(item), lines[item].box
    if edges is None or box is None:
        return None
    return [
        other
        for other, found in columns.items()
        if found == edges
        and other in lines
        and pages.get(other) == pages[item]
        and (place := lines[other].box) is not None
        and (place.y0 + place.y1) / 2 > box.y1
    ]


def _holds(block: Block | None, items: list[str]) -> bool:
    """True if the block is a paragraph and holds all these lines."""
    return (
        block is not None
        and block.kind is BlockKind.PARAGRAPH
        and set(items) <= {part.item for part in block.parts}
    )


def _next(blocks: list[Block], index: int) -> int | None:
    """The index of the first block after `index` that is not the page's furniture."""
    return next(
        (k for k in range(index + 1, len(blocks)) if blocks[k].kind is not BlockKind.FURNITURE),
        None,
    )


def _goes_on(
    paragraph: Block,
    after: Block,
    block: Block,
    lines: dict[str, TextLine],
    columns: dict[str, tuple[float, float]],
    pages: dict[str, int],
) -> bool:
    """True if the paragraph cut off the foot of its column (`_feet`) goes on with the
    block read after the heading's: a paragraph whose first line is the first of another
    column, going on with the sentence."""
    if after.kind is not BlockKind.PARAGRAPH or not after.parts:
        return False
    first, foot = after.parts[0].item, block.parts[-1].item
    edges, box = columns.get(first), lines[first].box if first in lines else None
    if edges is None or box is None:
        return False
    page, at = pages.get(first), pages.get(foot)
    if page is None or at is None or page not in (at, at + 1):
        return False
    if (edges, page) == (columns.get(foot), at):
        return False  # (the same column)
    above = [
        other
        for other, found in columns.items()
        if found == edges
        and other in lines
        and pages.get(other) == page
        and (place := lines[other].box) is not None
        and (place.y0 + place.y1) / 2 < box.y0
    ]
    opening = after.text.lstrip()[:1]
    return not above and (opening.islower() or not full_stop(paragraph.text))


def _joined(upper: Block, lower: Block) -> Block:
    """The upper block with the lower one's lines after its own, a line break between."""
    shift = len(upper.text) + 1
    parts = upper.parts + tuple(replace(p, start=p.start + shift) for p in lower.parts)
    return replace(upper, text=f"{upper.text}\n{lower.text}", parts=parts)


def unmeasured(
    blocks: list[Block], lines: dict[str, TextLine], settings: LayoutSettings
) -> frozenset[str]:
    """The ids of the lines of each abstract and reference list, which the body size leaves
    out (module docstring, #1808): the block that names it and the paragraphs and list items
    after it while they keep the size of the first of them and none is short and bold or a
    heading. Other blocks between them (furniture, a figure, a footnote) are passed over."""
    names = {name.casefold() for name in settings.unmeasured_names}
    out: set[str] = set()
    inside = False
    size = 0.0  # the size of the first block under the name
    for block in blocks:
        if not block.text.strip():
            continue
        if title(block.text).casefold() in names:
            out |= {part.item for part in block.parts}
            inside, size = True, 0.0
            continue
        if block.kind is BlockKind.HEADING:
            inside = False
        if not inside or block.kind not in (BlockKind.PARAGRAPH, BlockKind.LIST_ITEM):
            continue
        style = block_style(block, lines, settings)
        size = size or style.size
        if abs(style.size - size) > settings.size_change * size or (
            style.bold and brief(block.text, settings)
        ):
            inside = False
            continue
        out |= {part.item for part in block.parts}
    return frozenset(out)


def brief(text: str, settings: LayoutSettings, run_in: bool = False) -> bool:
    """True if the text is as short as a heading, whatever its style: a few short lines with
    at least two letters, not ending as a sentence or a lead-in does; a heading run into its
    paragraph may end in its colon."""
    words = text.strip()
    return (
        words.count("\n") < settings.heading_lines
        and len(words.split()) <= settings.heading_words
        and sum(ch.isalpha() for ch in words) >= settings.heading_letters
        and (run_in or not words.endswith((".", ":", ";", ",")))
    )


def _run_ins(
    blocks: list[Block], lines: dict[str, TextLine], settings: LayoutSettings
) -> tuple[list[Block], dict[int, int]]:
    """The blocks with each block that opens with a heading run into its paragraph
    (`geometry.run_in_head`) cut in two: the heading, then the rest as a paragraph. Also,
    by the index of each cut block, the index of its heading among the blocks returned. The
    rest is the line extraction cut off the heading's printed line, on its row: an emphasised
    "1) Hardware:" alone on its row goes on with the lines under it, as in
    `Paragraphs.continues`."""
    out: list[Block] = []
    heads: dict[int, int] = {}
    for index, block in enumerate(blocks):
        parts = block.parts
        if (
            block.kind in (BlockKind.PARAGRAPH, BlockKind.LIST_ITEM)
            and len(parts) > 1
            and parts[0].item in lines
            and parts[1].start > 0
            and run_in_head(lines[parts[0].item])
            and _on_one_row(lines[parts[0].item], lines.get(parts[1].item), settings)
        ):
            paragraph = replace(block, kind=BlockKind.PARAGRAPH, label="")
            pieces = split_at(paragraph, [parts[1].start])
            if len(pieces) == 2:
                heads[index] = len(out)
                out += pieces
                continue
        out.append(block)
    return out, heads


def _on_one_row(head: TextLine, rest: TextLine | None, settings: LayoutSettings) -> bool:
    if rest is None or head.box is None or rest.box is None:
        return False
    return same_row(head.box, rest.box, settings.row_overlap)


def _rejoin(
    whole: list[Block],
    cut: list[Block],
    heads_at: dict[int, int],
    levels: dict[int, tuple[int, str]],
) -> tuple[list[Block], dict[int, tuple[int, str]], set[int]]:
    """The blocks as `find_headings` gives them: each cut block (`_run_ins`) whose heading
    the rules took stays cut, any other is whole again, as printed. Also the headings'
    levels by their new block index, and the indices of the run-in headings kept."""
    out: list[Block] = []
    moved: dict[int, int] = {}  # index among the cut blocks -> index among those returned
    kept: set[int] = set()
    at = 0
    for index, block in enumerate(whole):
        head = heads_at.get(index)
        if head is None:
            moved[at] = len(out)
            out.append(block)
        elif head in levels:
            kept.add(len(out))
            moved[head], moved[head + 1] = len(out), len(out) + 1
            out += cut[head : head + 2]
        else:
            out.append(block)
        at += 1 if head is None else 2
    found = {moved[k]: level for k, level in levels.items() if k in moved}
    return out, found, kept


# a list item's label as `lists` gives it for a numbered marker: "1." or "1)"
_NUMBERED_ITEM = re.compile(r"\d{1,2}[.)]")


def _numbered_item(block: Block) -> bool:
    """True for a one-line list item numbered "1." or "1)": lists are found before headings,
    so a numbered heading set like a list marker ("1. Introduction" over "2. Related work")
    is a list item by now. The heading rules judge it as they judge a paragraph; one they
    don't take stays a list item (#54)."""
    return (
        block.kind is BlockKind.LIST_ITEM
        and _NUMBERED_ITEM.fullmatch(block.label or "") is not None
        and "\n" not in block.text.strip()
    )


def front_matter(
    blocks: list[Block], content: Content, heads: list[int], settings: LayoutSettings
) -> dict[int, tuple[int, str]]:
    """The publisher's front matter the outline names (#456, module docstring): by start
    block, its end and the entry's title. An entry whose title is one of
    `front_matter_names` starts at the first block of its page, when no heading stands on
    that page; it ends at the next heading or at the first block of the next page an
    outline entry points to, whichever comes first, or with neither at the end of its own
    page. Entries are taken in page order; the first of them, with no heading before it,
    starts at block 0: a repository's cover sheet before it joins it. When they would hold
    the whole document together, there is none. Nothing is found by the pages' looks, so a file
    without an outline has no front matter."""
    names = {title_key(name) for name in settings.front_matter_names}
    pages = {item.id: page.number for page in content.pages for item in page.lines}
    page_of = [next((pages[p.item] for p in b.parts if p.item in pages), None) for b in blocks]
    first: dict[int, int] = {}  # page number -> its first block
    for index, number in enumerate(page_of):
        if number is not None:
            first.setdefault(number, index)
    headed = {page_of[k] for k in heads}
    starts = [  # each outline entry that points at a page with blocks: its first block
        (first[entry.page], entry.title)
        for entry in content.outline
        if entry.page is not None and entry.page in first
    ]
    found: dict[int, tuple[int, str]] = {}
    for start, text in sorted(starts, key=lambda entry: entry[0]):  # by page (stable)
        if title_key(text).rstrip(".: ") not in names or page_of[start] in headed:
            continue
        later = [other for other, _ in starts if other > start]  # any entry, by page
        bounds = [*(h for h in heads if h > start), *later]
        # nothing bounds it: its own page only, never the rest of the document
        after = (k for k in range(start, len(blocks)) if page_of[k] not in (None, page_of[start]))
        end = min(bounds) if bounds else next(after, len(blocks))
        if not found and not any(h < start for h in heads):
            start = 0
        if not any(s <= start < e for s, (e, _) in found.items()):
            found[start] = (end, text.strip())
    if sum(end - start for start, (end, _) in found.items()) == len(blocks):
        return {}  # front matter never holds the whole document, in one section or many
    return found


def _publisher(tree: tuple[Section, ...], front: dict[int, int]) -> tuple[Section, ...]:
    """The tree with each front-matter section cut to its end and marked as the
    publisher's; the deeper headings it took in follow it at the top level."""
    out: list[Section] = []
    for section in tree:
        if section.start in front:
            out.append(replace(section, end=front[section.start], children=(), publisher=True))
            out += section.children
        else:
            out.append(section)
    return tuple(out)


def title(text: str) -> str:
    """A heading's lines as one line. After a hyphen at a line's end the next line goes on
    without a space; the hyphen goes too if the next line starts in lower case (it only
    split a word), as the corpus truth writes headings."""
    found = ""
    for line in text.strip().split("\n"):
        line = line.strip()
        if found[-2:-1].isalpha() and found.endswith("-"):
            found = (found[:-1] if line[:1].islower() else found) + line
        else:
            found = f"{found} {line}" if found else line
    return found


def block_style(block: Block, lines: dict[str, TextLine], settings: LayoutSettings) -> Style:
    """The size most of the block's letters have; bold if nearly all letters in that size
    are (a footnote mark in another size doesn't count)."""
    runs = [run for part in block.parts if part.item in lines for run in lines[part.item].runs]
    letters: Counter[float] = Counter()
    for run in runs:
        letters[run.size] += len(run.text.strip())
    if not letters:
        return Style(0.0, False)
    size = letters.most_common(1)[0][0]
    total = sum(len(run.text.strip()) for run in runs if run.size == size)
    bold = sum(len(run.text.strip()) for run in runs if run.size == size and run.bold)
    return Style(size, bool(total) and bold >= settings.heading_bold * total)


def _same_sizes(sizes: list[float], share: float) -> dict[float, float]:
    """Each size mapped to the smallest size of its group: sizes less than `share` apart
    (11.94 and 12.0 point) are one size, so they make one style."""
    found: dict[float, float] = {}
    first = None
    for size in sorted(set(sizes)):
        if first is None or size - first >= share * size:
            first = size
        found[size] = first
    return found


class _Headings:
    """Decides which text blocks are headings, and their levels."""

    def __init__(
        self,
        texts: list[_Text],
        body: float,
        settings: LayoutSettings,
        lines: dict[str, TextLine],
        drawings: dict[str, Box],
        run_ins: set[int],
        columns: dict[str, tuple[float, float]],
    ) -> None:
        self.texts = texts
        self.run_ins = run_ins  # block indices of headings run into paragraphs (`_run_ins`)
        self.body = body
        self.settings = settings
        self.lines = lines
        self.drawings = drawings
        self.columns = columns
        font = [k for k, text in enumerate(texts) if self._short(text)]
        self.second_title: int | None = None  # block index of a second title (#2848)
        # the letters `_placed` met in running order under a section found by its place
        self.in_order: set[int] = set()
        placed = self._placed(set(font))
        self.short = sorted({*font, *placed})
        self._number()
        if placed and not self.roman:  # placed lines count only as Roman sections do
            self.short, placed, self.in_order = font, set(), set()
            self._number()
        # found by their place, not their font: no style vote decides on them (small
        # capitals may set most letters of one in a smaller size than the next one's)
        self.placed = placed
        if self.roman:
            self._parenthesised()

    def _number(self) -> None:
        """Reads the printed numbers of the blocks that may be headings (`short`): their
        depths, and whether Roman numbers or letters number the document."""
        texts, settings = self.texts, self.settings
        numbers = {
            k: found["label"]
            for k in self.short
            if (found := _NUMBER.match(texts[k].block.text.strip()))
        }
        # a capital letter is a number only where letters number headings ("A", "A.1",
        # "B"), not in a title that starts with a one-letter word ("A Note on Ethics")
        letters = {label for label in numbers.values() if label[0].isalpha()}
        self.lettered = len(letters) >= settings.heading_repeats
        # the block index of a common title over the appendices: numbered headings after it
        # are one level deeper (set by `levels`)
        self.shift_from: int | None = None
        if not self.lettered:
            numbers = {k: label for k, label in numbers.items() if not label[0].isalpha()}
        # each number's depth: one per part, or as in a Roman document (module docstring)
        self.depths = {k: _depth(label) for k, label in numbers.items()}
        # the Roman section numbers by block index, with their values (`_roman`)
        self.sections: dict[int, int] = {}
        # the lettered subsections of a Roman document kept as headings, by block index,
        # with their depths (set by `_parenthesised`, cut to the headings by `levels`)
        self.letters: dict[int, int] = {}
        # each "1)" number of a Roman document, with the letter it stands under (positions
        # in `texts`; set by `_parenthesised`)
        self.under: dict[int, int] = {}
        arabic = sum(label[0].isdigit() for label in numbers.values())
        roman = self._roman(arabic)
        self.roman = roman is not None
        if roman is not None:
            self.lettered = True
            numbers, self.depths = roman
        self.numbers = numbers

    def _roman(self, arabic: int) -> tuple[dict[int, str], dict[int, int]] | None:
        """The numbers and depths of a document that numbers its sections in Roman, or None
        if it does not (module docstring); `arabic` is how many Arabic numbers it has."""
        numbers: dict[int, str] = {}
        depths: dict[int, int] = {}
        sections: dict[int, int] = {}
        for k in self.short:
            text = self.texts[k].block.text.strip()
            found = _ROMAN_NUMBER.match(text)
            if found is not None and _roman_value(found["label"]) == len(sections) + 1:
                numbers[k], depths[k] = found["label"], 1
                sections[self.texts[k].index] = len(sections) + 1
            elif found is not None and len(found["label"]) > 1:
                return None  # a Roman number out of sequence
            elif sections and (letter := _LETTER_NUMBER.match(text)):
                numbers[k], depths[k] = letter["label"], _depth(letter["label"]) + 1
        count = len(sections)
        if count < self.settings.heading_repeats:
            return None
        if arabic >= self.settings.heading_repeats or arabic > count:
            return None  # Arabic numbers number the document; "I." and "II." are a list
        self.sections = sections
        return numbers, depths

    def depth(self, index: int, label: str) -> int | None:
        """A printed number's depth at block `index`, for a heading the outline adds: in a
        Roman document a Roman number is depth 1 when it is the next one after the Roman
        sections before the block, as the font rules count them; a number with a closing
        parenthesis is one deeper than the last letter after the last of those sections,
        and no number (None) without such a letter; any other number there is a letter, one
        level deeper than its parts."""
        if not self.roman:
            return _depth(label)
        if label.endswith(")"):
            section = max((at for at in self.sections if at < index), default=-1)
            letter = max((at for at in self.letters if section < at < index), default=None)
            return None if letter is None else self.letters[letter] + 1
        before = max((value for at, value in self.sections.items() if at < index), default=0)
        if _NUMERAL.fullmatch(label) and _roman_value(label) == before + 1:
            return 1
        return _depth(label) + 1

    def levels(self) -> dict[int, tuple[int, str]]:
        """Each heading's block index, with its level and printed number ("" if none)."""
        numbered = len(self.numbers) >= self.settings.heading_repeats
        found = self._numbered() if numbered else self._unnumbered()
        found |= self._numeral_one(found)
        # a heading run into its paragraph is only ever a "1)" under a letter (#963)
        found = {
            k: level
            for k, level in found.items()
            if self.texts[k].index not in self.run_ins or k in self.under
        }
        kept = self._over_text(found)
        # a "1)" under a letter that is no heading has no letter over it, so it is none
        # either (#918); dropping it may drop the heading over it, so go on until none is
        while lost := {k for k in kept if k in self.under and self.under[k] not in kept}:
            found = {k: level for k, level in found.items() if k not in lost}
            kept = self._over_text(found)
        heads = {self.texts[k].index for k in kept}
        self.letters = {at: depth for at, depth in self.letters.items() if at in heads}
        return {self.texts[k].index: level for k, level in kept.items()}

    def _over_text(self, found: dict[int, tuple[int, str]]) -> dict[int, tuple[int, str]]:
        """The headings found that stand over body text or another heading, from the end."""
        kept: dict[int, tuple[int, str]] = {}
        second = self._second_title(found)
        self.second_title = None if second is None else self.texts[second].index
        for k in sorted(found, reverse=True):
            if k == second:
                continue
            after = k + 1
            if after < len(self.texts) and after not in kept and self._larger(self.texts[after]):
                continue
            kept[k] = found[k]
        return kept

    def _second_title(self, found: dict[int, tuple[int, str]]) -> int | None:
        """The first heading found, when it is a second title instead (#2848): without a
        number, no section name, and right under text set larger than itself that is no
        heading, the title."""
        first = min(found, default=0)
        if not first or found[first][1] or self._named(first):
            return None
        over, own = self.texts[first - 1], self.texts[first]
        larger = over.style.size > (1 + self.settings.size_change) * own.style.size
        return first if larger and self._larger(over) else None

    def _kind(self, k: int) -> tuple[int, bool]:
        """The kind of number at `k`: its depth, and if it is a "1)" number, which votes for
        its style apart from the letters of its depth ("A.1.", #918)."""
        return self.depths[k], k in self.under

    def _styles(self) -> dict[tuple[int, bool], Style]:
        """The style of each kind of number (`_kind`): the one most of its numbers have."""
        votes: dict[tuple[int, bool], Counter[Style]] = {}
        for k in self.numbers:
            votes.setdefault(self._kind(k), Counter())[self.texts[k].style] += 1
        return {kind: vote.most_common(1)[0][0] for kind, vote in votes.items()}

    def _parenthesised(self) -> None:
        """Adds the "1)" numbers of a Roman document to its numbers (#798): one level deeper
        than the last letter in its own Roman section that is set in its depth's style (a
        letter the font rules keep). Those letters are recorded for the outline (`depth`). A
        "1)" without such a letter is no number, so it takes no part in the style vote; the
        "1)" numbers vote among themselves (`_kind`), so the letters keep these styles."""
        styles = self._styles()  # of the Roman numbers and letters only
        under: int | None = None  # the last such letter in this Roman section
        for k in self.short:
            index, label = self.texts[k].index, self.numbers.get(k)
            text = self.texts[k].block.text.strip()
            if index in self.sections:
                under = None
            elif label is not None and self._styled(k, styles):
                self.letters[index], under = self.depths[k], k
            elif label is None and under is not None and (item := _PAREN_NUMBER.match(text)):
                self.numbers[k], self.depths[k] = item["label"], self.depths[under] + 1
                self.under[k] = under

    def _numbered(self) -> dict[int, tuple[int, str]]:
        """Headings in a document that numbers them: each depth of number in one style."""
        styles = self._styles()
        top = styles[min(styles)]
        found: dict[int, tuple[int, str]] = {}
        shift = 0  # one more level for each heading under a common title (appendices)
        started = False  # the first numbered heading has come
        for k in self.short:
            style, label = self.texts[k].style, self.numbers.get(k)
            if label is not None and self._styled(k, styles):
                found[k] = (self.depths[k] + shift, label)
                started = True
            elif label is None and started and style > max(styles.values()):
                found[k], shift = (1, ""), 1
                if self.shift_from is None:  # the shift starts at the first such title
                    self.shift_from = self.texts[k].index
            elif label is None and started and self._ruled(k):
                found[k] = (1, "")  # a part of its own: no shift, which goes on after it
            elif label is None and (style == top or self._named(k) or k in self.placed):
                found[k] = (1 + shift, "")
        return found

    def _styled(self, k: int, styles: dict[tuple[int, bool], Style]) -> bool:
        """True if the numbered block is set in the style of its kind of number, or was
        found by its place (`_placed`)."""
        return k in self.placed or styles[self._kind(k)] == self.texts[k].style

    def _unnumbered(self) -> dict[int, tuple[int, str]]:
        """Headings in a document that numbers none: the larger-than-body styles that stand
        over running text more than once, the most prominent at level 1."""
        over_text = Counter(
            self.texts[k].style
            for k in self.short
            if self._larger(self.texts[k]) and not self._over_larger(k)
        )
        styles = sorted(
            (s for s, n in over_text.items() if n >= self.settings.heading_repeats), reverse=True
        )
        level = {style: n for n, style in enumerate(styles, start=1)}
        return {
            k: (level.get(self.texts[k].style, 1), self.numbers.get(k, ""))
            for k in self.short
            if self.texts[k].style in level or self._named(k)
        }

    def _numeral_one(self, found: dict[int, tuple[int, str]]) -> dict[int, tuple[int, str]]:
        """A block that is only the Roman numeral "I", set like a heading that is only a Roman
        numeral ("II", "III"), at that heading's level (#459). It has one letter, too few for
        `_short`, which keeps a bold table number or a list label out. Found headings are
        all bold or larger than the body, so the style match is all the check it needs."""
        levels = {
            self.texts[k].style: level
            for k, (level, _) in found.items()
            if _NUMERAL.fullmatch(self.texts[k].block.text.strip())
        }
        return {
            k: (levels[text.style], "")
            for k, text in enumerate(self.texts)
            if k not in found
            and text.style in levels
            and text.block.text.strip().rstrip(".") == "I"
        }

    def _short(self, text: _Text) -> bool:
        """True if the block may be a heading: a few short lines with at least two letters,
        bold or larger than the body text, not ending as a sentence or a lead-in does. A
        heading run into its paragraph (bold or italic, ending in a colon) may be one too."""
        run_in = text.index in self.run_ins
        return self._brief(text, run_in) and (text.style.bold or self._larger(text) or run_in)

    def _brief(self, text: _Text, run_in: bool = False) -> bool:
        """True if the block is as short as a heading, whatever its style (`_short`)."""
        return brief(text.block.text, self.settings, run_in)

    def _placed(self, font: set[int]) -> set[int]:
        """The blocks, other than the `font` rules' candidates, that may be IEEE headings by
        their number and place (#1763, module docstring): the centred Roman sections, when
        there are at least `heading_repeats` of them, the centred back matter beside them,
        and the letters in running order under either, set apart from the body text.
        Whether the Roman numbers count up is left to `_roman`."""
        lone = [
            k
            for k, text in enumerate(self.texts)
            if k not in font and "\n" not in text.block.text.strip() and self._brief(text)
        ]
        centred = [k for k in lone if self._centred(k)]
        romans = {k for k in centred if _ROMAN_NUMBER.match(self.texts[k].block.text.strip())}
        if len(romans) < self.settings.heading_repeats:
            return set()
        names = {title_key(name) for name in self.settings.back_matter_names}
        tops = romans | {k for k in centred if title_key(self.texts[k].block.text) in names}
        found = set(tops)
        candidates = set(lone)
        expected: str | None = None  # the next letter, from "A" under each such heading
        for k, text in enumerate(self.texts):
            words = text.block.text.strip()
            if k in tops or (k in font and _ROMAN_NUMBER.match(words)):
                expected = "A"
            elif (
                expected is not None
                and (letter := _LETTER_NUMBER.match(words)) is not None
                and letter["label"] == expected
                and (k in font or (k in candidates and self._apart(k)))
            ):
                found |= {k} - font
                self.in_order.add(k)
                expected = chr(ord(expected) + 1)
        return found

    def _centred(self, k: int) -> bool:
        """True if the block's line stands in the middle of its column, white on each side."""
        block = self.texts[k].block
        boxes = [self.lines[part.item].box for part in block.parts if part.item in self.lines]
        edges = next((self.columns[p.item] for p in block.parts if p.item in self.columns), None)
        if edges is None or not boxes or any(box is None for box in boxes):
            return False
        line = union([box for box in boxes if box is not None])
        reach = self.settings.align * self.body
        left, right = edges
        middle = (line.x0 + line.x1) / 2
        return line.x0 - left > reach and abs(middle - (left + right) / 2) <= reach

    def _apart(self, k: int) -> bool:
        """True if the block is set apart from the body text: wholly in italics, or followed
        by a new paragraph."""
        text = self.texts[k]
        runs = [
            run
            for part in text.block.parts
            if part.item in self.lines
            for run in self.lines[part.item].runs
            if run.text.strip()
        ]
        if runs and all(run.italic for run in runs):
            return True
        after = self.texts[k + 1] if k + 1 < len(self.texts) else None
        return (
            after is not None
            and after.index == text.index + 1
            and after.block.kind is BlockKind.PARAGRAPH
        )

    def _ruled(self, k: int) -> bool:
        """True if the block holds a rule drawn under its last row (module docstring)."""
        block, em, settings = self.texts[k].block, self.body, self.settings
        boxes = [self.lines[part.item].box for part in block.parts if part.item in self.lines]
        last = boxes[-1] if boxes else None
        if last is None:
            return False
        # the last row: the block's lines that stand at the last one's height (a table's
        # header split into cells is one row; #180)
        line = union([box for box in boxes if box and last.y0 <= (box.y0 + box.y1) / 2 <= last.y1])
        rules = (self.drawings[part.item] for part in block.parts if part.item in self.drawings)
        return any(
            rule.y1 - rule.y0 <= settings.line_width * em
            and (line.y0 + line.y1) / 2 <= rule.y0 <= line.y1 + settings.heading_rule_gap * em
            and rule.x0 <= line.x0 + settings.align * em
            and rule.x1 >= line.x1 - settings.align * em
            and max(line.x0 - rule.x0, rule.x1 - line.x1) >= settings.heading_rule_reach * em
            for rule in rules
        )

    def _larger(self, text: _Text) -> bool:
        return text.style.size > (1 + self.settings.size_change) * self.body

    def _over_larger(self, k: int) -> bool:
        """True if the next text block is set larger than the body text."""
        return k + 1 < len(self.texts) and self._larger(self.texts[k + 1])

    def _named(self, k: int) -> bool:
        """True if the block's whole text is a usual section name ("Abstract")."""
        name = title(self.texts[k].block.text).casefold()
        return name in {n.casefold() for n in self.settings.section_names}


def _from_outline(
    texts: list[_Text], content: Content, found: dict[int, tuple[int, str]], rules: _Headings
) -> dict[int, tuple[int, str]]:
    """Headings the outline adds to those the font rules `found`, by block index, with their
    level and printed number (rules 2 to 4 in the module docstring)."""
    lettered, roman = rules.lettered, rules.roman
    pages = {item.id: page.number for page in content.pages for item in page.lines}
    candidates: dict[tuple[int, str], list[tuple[int, str]]] = {}
    for text in texts:
        page = next((pages[p.item] for p in text.block.parts if p.item in pages), None)
        if page is None:
            continue
        label, rest = printed_number(title(text.block.text), lettered, roman)
        candidates.setdefault((page, title_key(rest)), []).append((text.index, label))
    added: dict[int, tuple[int, str]] = {}
    for entry in outline_entries(content):
        if entry.page is None:
            continue
        number = printed_number(entry.title.strip(), lettered, roman)[1]
        keys = {title_key(entry.title), title_key(number)}
        matches = {m for key in keys for m in candidates.get((entry.page, key), [])}
        if len(matches) != 1:
            continue
        ((index, label),) = matches
        if index not in found and index not in added and index != rules.second_title:
            shift = int(rules.shift_from is not None and index > rules.shift_from)
            depth = rules.depth(index, label) if label else None
            if depth is None:  # no number, or a "1)" with no letter over it: no number
                added[index] = (entry.level, "")
            else:
                added[index] = (depth + shift, label)
    return added


def outline_entries(content: Content) -> list[OutlineEntry]:
    """The outline entries that may name a heading, with a title root taken off (rule 3)."""
    entries = list(content.outline)
    tops = [entry for entry in entries if entry.level == 1]
    if len(tops) == 1 and len(entries) > 1:
        entries = [replace(entry, level=entry.level - 1) for entry in entries[1:]]
    document = title_key(content.metadata.title)
    return [
        entry
        for entry in entries
        if any(ch.isalpha() for ch in entry.title) and title_key(entry.title) != document
    ]


def printed_number(text: str, lettered: bool, roman: bool = False) -> tuple[str, str]:
    """The printed number at the front of a heading and the rest; ("", text) if it has none.
    A capital letter counts only where letters number the headings (`lettered`); a Roman
    number with its dot ("IV.") only where Roman numbers do (`roman`), and there only it,
    a letter with its dot or a number with a closing parenthesis ("1)") is a number, as for
    the font rules (module docstring; `_Headings.depth` says where "1)" counts)."""
    if roman:
        found = _ROMAN_NUMBER.match(text) or _LETTER_NUMBER.match(text) or _PAREN_NUMBER.match(text)
        return ("", text) if found is None else (found["label"], text[found.end() :])
    found = _NUMBER.match(text)
    if found is None or (found["label"][0].isalpha() and not lettered):
        return "", text
    return found["label"], text[found.end() :]


def title_key(text: str) -> str:
    """The text as outline titles and printed headings are compared: NFKC, case folded,
    white space folded."""
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def _depth(label: str) -> int:
    """A printed number's depth: one per part (`_Headings.depth` reads a Roman document)."""
    return label.count(".") + 1


def _roman_value(numeral: str) -> int:
    """The value of a Roman numeral as `_ROMAN` reads it: "XIV" is 14."""
    values = [_ROMAN_VALUES[ch] for ch in numeral]
    after = [*values[1:], 0]
    return sum(-v if v < next_one else v for v, next_one in zip(values, after, strict=True))


def section_tree(heads: list[tuple[int, int, str]], end: int) -> tuple[Section, ...]:
    """The section tree: a heading's section runs to the next heading of its level or
    above (or `end`), and holds the deeper ones in between."""
    out = []
    k = 0
    while k < len(heads):
        index, level, name = heads[k]
        j = k + 1
        while j < len(heads) and heads[j][1] > level:
            j += 1
        stop = heads[j][0] if j < len(heads) else end
        out.append(Section(name, level, index, stop, section_tree(heads[k + 1 : j], stop)))
        k = j
    return tuple(out)
