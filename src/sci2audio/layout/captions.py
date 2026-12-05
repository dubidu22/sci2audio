"""Captions: the text that names a table, figure, algorithm or code listing (Issue #21
step 3, D-85; #281).

A caption is a text block that opens with "Figure", "Fig.", "Table", "Algorithm" or
"Listing" (or the German "Abbildung", "Abb.", "Tabelle", "Tab.", "Algorithmus", "Listing" or
"Quelltext", #235, #281) and a
number ("3", "A.2", "S1"), and then either a colon or a full stop ("Table 2: …",
"Figure 1. …"), or the label set in bold and the rest of its line not ("Algorithm 1 CKY").
Running text that opens the same way ("Figure 1 gives the accuracy …") is neither and
stays a paragraph. The caption's label is "Table 2", "Figure 1" or "Algorithm 3", as
printed. An algorithm's caption ends where its numbered lines ("1: …") start; those stay
a paragraph for now (the pseudocode is #38). A listing's caption ends where its first line
set wholly in a typewriter font starts, with another such line right under it: those lines
are the listing's (#281). A single such line is the caption's, a code name wrapped onto a
line of its own (#603), and a caption whose own first line is so set is not cut. A
typewriter line larger than the body text is no code, so it cuts nothing, and in a typed
document (mostly typewriter type, `code.BodyText`, #794) no line is code, so no listing's
caption is cut (#832). A table's or figure's caption is never cut. Which block a caption
names (`describes`) is set with the placeholders in PR D (D-86); a listing's caption names
its CODE block (`code`).

IEEE prints a table's label on a line of its own, in capitals with a Roman numeral, and its
title on the line below it, both centred over the table ("TABLE I", then "Heading Numbers in
Three Common Styles", #1765). A block that is only such a label, centred in its column, with
the next block a centred paragraph right under it, is one caption with it: label "TABLE I".
Off the middle, or with no title under it, it stays a paragraph.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Mapping
from dataclasses import replace

from sci2audio.core import Block, BlockKind, Box, Content, Part, TextLine
from sci2audio.layout.code import LISTING, BodyText, monospace_line
from sci2audio.layout.geometry import union
from sci2audio.layout.settings import LayoutSettings
from sci2audio.layout.split import line_starts, split_at

# English and German names, for a document in any language (#235, D-506): "Abb. 1" never
# opens an English caption, and a German paper read as English still has its captions.
# "Algorithmus" starts with "Algorithm", so it is an algorithm's caption. German names a
# listing "Listing" too.
_NAMES = (
    "Figure|Fig\\.|Table|Algorithm|Listing|FIGURE|FIG\\.|TABLE|ALGORITHM|LISTING"
    "|Abbildung|Abb\\.|Tabelle|Tab\\.|Algorithmus|Quelltext"
    "|ABBILDUNG|ABB\\.|TABELLE|TAB\\.|ALGORITHMUS|QUELLTEXT"
)
# the label, then what follows it: a colon or full stop before white, or anything else
_LABEL = re.compile(rf"(?P<label>(?:{_NAMES})\s(?:[A-Z]\.?)?\d{{1,3}}(?:\.\d{{1,2}})*)(?P<rest>.*)")
_PUNCT = re.compile(r"[:.](?:\s|$)")
# a numbered line of pseudocode: "1:", "12:"
_CODE_LINE = re.compile(r"\d{1,3}:(?:\s|$)")
_ALGORITHM = ("Algorithm", "ALGORITHM")
# IEEE's table label on a line of its own, over its title (#1765)
_ROMAN_TABLE = re.compile(r"TABLE [IVXLC]+")


def find_captions(
    blocks: list[Block],
    content: Content,
    body: BodyText,
    columns: Mapping[str, tuple[float, float]] | None = None,
    settings: LayoutSettings | None = None,
) -> list[Block]:
    """The blocks with each caption marked (kind CAPTION, its label), an algorithm's
    numbered lines or a listing's code lines cut off into a paragraph of their own; `body`
    is the document's judgement of code (`code.body_text`), the one `find_code` uses.
    `columns` gives each line of running text its column's edges, for IEEE's centred table
    labels (#1765)."""
    lines = {line.id: line for page in content.pages for line in page.lines}
    blocks = _roman_tables(blocks, lines, columns or {}, (settings or LayoutSettings()).align)
    out: list[Block] = []
    for block in blocks:
        if block.kind is BlockKind.CAPTION:
            out.append(block)
            continue
        label = caption_label(block, lines) if block.kind is BlockKind.PARAGRAPH else None
        if label is None:
            out.append(block)
            continue
        if label.startswith(LISTING):
            cuts = [] if body.typed else _listing_starts(block, lines, body.size)
        else:
            starts = line_starts(block)[1:] if label.startswith(_ALGORITHM) else []
            cuts = [k for k in starts if _CODE_LINE.match(block.text, k)]
        caption, *code = split_at(block, cuts[:1])
        out += [replace(caption, kind=BlockKind.CAPTION, label=label), *code]
    return out


def _roman_tables(
    blocks: list[Block],
    lines: Mapping[str, TextLine],
    columns: Mapping[str, tuple[float, float]],
    align: float,
) -> list[Block]:
    """The blocks with each IEEE table label joined to the title under it as one caption
    (module docstring, #1765); `align` em is how far off its column's middle a centred line
    may stand."""
    out: list[Block] = []
    k = 0
    while k < len(blocks):
        block, title = blocks[k], blocks[k + 1] if k + 1 < len(blocks) else None
        label = _box(block, lines)
        if (
            title is not None
            and block.kind is BlockKind.PARAGRAPH
            and title.kind is BlockKind.PARAGRAPH
            and _ROMAN_TABLE.fullmatch(block.text.strip())
            and label is not None
            and _centred(block, label, lines, columns, align)
            and (first := _box(title, lines, first=True)) is not None
            and _centred(title, first, lines, columns, align)
            and 0 <= first.y0 - label.y0 <= 2 * (label.y1 - label.y0)
        ):
            text = f"{block.text}\n{title.text}"
            shift = len(block.text) + 1
            parts = (*block.parts, *(Part(p.item, p.start + shift) for p in title.parts))
            out.append(Block(BlockKind.CAPTION, text, parts, label=block.text.strip()))
            k += 2
            continue
        out.append(block)
        k += 1
    return out


def _box(block: Block, lines: Mapping[str, TextLine], first: bool = False) -> Box | None:
    """The box of the block's lines, or of its first printed line only."""
    ends = line_starts(block)[1:] if first else []
    stop = ends[0] if ends else len(block.text) + 1
    boxes = [
        box
        for part in block.parts
        if part.start < stop and (box := getattr(lines.get(part.item), "box", None)) is not None
    ]
    return union(boxes) if boxes else None


def _centred(
    block: Block,
    box: Box,
    lines: Mapping[str, TextLine],
    columns: Mapping[str, tuple[float, float]],
    align: float,
) -> bool:
    """True if the box stands in the middle of the block's column, white on each side,
    within `align` em of the block's text size."""
    edges = next((columns[p.item] for p in block.parts if p.item in columns), None)
    if edges is None:
        return False
    sizes = [run.size for p in block.parts if p.item in lines for run in lines[p.item].runs]
    reach = align * max(sizes, default=0.0)
    left, right = edges
    return box.x0 - left > reach and abs((box.x0 + box.x1) / 2 - (left + right) / 2) <= reach


def _listing_starts(block: Block, lines: dict[str, TextLine], size: float) -> list[int]:
    """Where a listing starts in a caption's text: each printed line set wholly in a
    typewriter font with another such line after it (#603). A caption whose first line is
    so set is never cut: its first cut is at 0."""
    starts = line_starts(block)
    typed = [True] * len(starts)
    seen = [False] * len(starts)
    for part in block.parts:
        if part.item in lines:
            k = bisect_right(starts, part.start) - 1
            seen[k] = True
            typed[k] = typed[k] and monospace_line(lines[part.item], size)
    typed = [t and s for t, s in zip(typed, seen, strict=True)]
    if typed[0]:
        return [0]
    return [starts[k] for k in range(1, len(starts) - 1) if typed[k] and typed[k + 1]]


def starts_with_label(text: str) -> bool:
    """True if the text opens with a caption label ("Algorithm 1", "Table 3 (continued)",
    "Abb. 2"), whatever follows it: a line at the page's edge that does is no running head
    (#156)."""
    return _LABEL.match(text.strip()) is not None


def caption_label(block: Block, lines: dict[str, TextLine]) -> str | None:
    """The caption label the block opens with, or None if it is not a caption."""
    found = _LABEL.match(block.text)
    if found is None:
        return None
    label, rest = found["label"], found["rest"]
    if _PUNCT.match(rest) or (rest[:1].isspace() and _bold_label(block, lines, label)):
        return label
    return None


def opens_caption(line: TextLine) -> bool:
    """True if the line opens as a caption does ("Table 2: …", "Algorithm 3 CKY" with the
    label in bold): a paragraph never runs on into it."""
    block = Block(BlockKind.PARAGRAPH, line.text, (Part(line.id),))
    return caption_label(block, {line.id: line}) is not None


def _bold_label(block: Block, lines: dict[str, TextLine], label: str) -> bool:
    """True if the first line sets the label in bold and some of the rest of it not."""
    first = lines.get(block.parts[0].item) if block.parts else None
    if first is None:
        return False
    done, bold, plain = 0, True, False
    for run in first.runs:
        if done < len(label):
            bold = bold and (run.bold or not run.text.strip())
        elif run.text.strip():
            plain = plain or not run.bold
        done += len(run.text)
    return bold and plain
