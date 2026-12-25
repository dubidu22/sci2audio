"""An equation table: a table that prints nothing but display formulas and their numbers, as
LaTeXML writes an equation or an aligned group (#2479, decisions 11 to 13).

`formulas_of` reads the lines of a run of table lines as formulas, one a number, or as none:
then it stays a table with its notice. The reader tells which row a line stands in
(`extraction.markup.PageReader.in_row`), so that a number whose cell spans the rows of its
formula, as LaTeXML writes it, takes them all. It is a table wherever a doubt is left: words
or a header in it, a formula with two numbers, numbers that do not rise (values in brackets),
or several cells of maths with neither a number nor a sign that relates two sides (a grid of
symbols and values).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from itertools import pairwise

from sci2audio.core import Block, TextLine
from sci2audio.layout.maths import aside_number, display_number

_RELATION = re.compile(
    "[=<>\u2208\u2209\u220b\u221d\u223c-\u228b\u2190-\u21ff\u27f5-\u27ff\u2a7d\u2a7e\u2254]"
)
_DIGITS = re.compile(r"(\d+)")


@dataclass
class Formula:
    """The lines of one formula of an equation table, and its number ("" for none)."""

    lines: list[TextLine] = field(default_factory=list)
    number: str = ""
    maths: bool = False
    row: int = 0  # the row its number stands in, and the last one that number spans
    last: int = 0

    def add(self, cell: _Cell) -> None:
        self.lines.append(cell.line)
        self.maths = self.maths or cell.maths
        if cell.number:
            self.number, self.row, self.last = cell.number, cell.row, cell.last


@dataclass
class _Cell:
    line: TextLine
    maths: bool  # else it holds only a number, a stop or both
    number: str
    starts: bool  # the first line of a table
    row: int
    last: int  # the last row its cell spans


def formulas_of(lines: list[TextLine]) -> list[Formula]:
    """The formulas the lines of a run of table lines are, each line in one of them, in the
    file's order; [] where they are a table."""
    cells = _cells(lines)
    tables: list[list[_Cell]] = []
    for cell in cells:
        # a table without maths holds the number of the one beside it
        if not tables or (cell.starts and _maths(tables[-1])):
            tables.append([])
        tables[-1].append(cell)
    if len(tables) > 1 and not _maths(tables[-1]):
        beside = tables.pop()  # popped first: an index into `tables` counts from its end
        tables[-1] += beside
    found: list[Formula] = []
    for table in tables:
        formulas = _formulas(table)
        if not formulas:
            return []
        found += formulas
    return found


def _maths(cells: list[_Cell]) -> bool:
    return any(cell.maths for cell in cells)


def _cells(lines: list[TextLine]) -> list[_Cell]:
    """The lines with their rows; [] if one is neither maths nor a number or a stop."""
    cells: list[_Cell] = []
    row = 0
    for line in lines:
        if any("th" in run.tags for run in line.runs):
            return []
        number = display_number(line)
        maths = number is not None
        if number is None:
            number = aside_number(line)
        if number is None:
            return []
        down = _told(line, "row:")
        row += int(down) if down.isdecimal() else 1
        last = row + int(_told(line, "rows:") or 1) - 1
        cells.append(_Cell(line, maths, number, down == "new", row, last))
    return cells


def _told(line: TextLine, name: str) -> str:
    """What the reader's tag `name` says of the line's place in its table, or ""."""
    tags = line.runs[0].tags
    return next((tag[len(name) :] for tag in tags if tag.startswith(name)), "")


def _formulas(cells: list[_Cell]) -> list[Formula]:
    """The formulas of one table: the lines up to and with a number, or from one number to
    the next where the numbers stand before their formulas."""
    leads = _leads(cells)
    found: list[Formula] = []
    for cell in cells:
        last = found[-1] if found else None
        if last is None:
            starts = True
        elif leads:
            starts = bool(cell.number)
        elif not last.number:
            starts = False
        elif cell.maths or cell.number:
            starts = bool(cell.number) or not last.row < cell.row <= last.last
        else:
            starts = False  # a stop
        if starts:
            found.append(Formula())
        found[-1].add(cell)
    if not all(formula.maths for formula in found):
        return []  # a number too many
    numbers = [_order(formula.number) for formula in found if formula.number]
    if any(b <= a for a, b in pairwise(numbers)):
        return []
    if not numbers and sum(cell.maths for cell in cells) > 1:
        text = "".join(cell.line.text for cell in cells)
        return found if _RELATION.search(text) else []
    return found


def _leads(cells: list[_Cell]) -> bool:
    """True if the numbers stand before their formulas: the first one does, in its row or as
    the table's first line."""
    for n, cell in enumerate(cells):
        if cell.number:
            before = n > 0 and cells[n - 1].row == cell.row
            after = n + 1 < len(cells) and cells[n + 1].row == cell.row
            return not cell.maths and not before and (n == 0 or after)
    return False


def _order(number: str) -> list[str | int]:
    """What sorts numbers as printed: "2" before "10", "2a" before "2b"."""
    parts = _DIGITS.split(number)
    return [int(part) if n % 2 else part for n, part in enumerate(parts)]


def drawable_cells(block: Block, lines: Mapping[str, TextLine]) -> tuple[str, ...]:
    """The lines of maths, by id, that stand in cells of one equation table and may be drawn
    together for the formula `block`, beside lines that hold only its number or its stop; ()
    for a formula of one line (`maths.drawable_line`) and for any other."""
    found = [lines.get(part.item) for part in block.parts]
    maths: list[str] = []
    for line in found:
        if line is None:
            return ()
        if aside_number(line) is not None:
            continue
        if display_number(line) is None or not _told(line, "row:"):
            return ()
        maths.append(line.id)
    return tuple(maths) if len(maths) > 1 else ()
