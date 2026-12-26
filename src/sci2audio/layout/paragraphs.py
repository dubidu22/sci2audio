"""Paragraphs: the lines of the reading order joined into blocks (Issue #21 step 2, #27).

Extraction ends a line at a wide gap (#27), so one printed line may come as several pieces
on one baseline. Pieces next to each other in one column are one line again, unless the
white between them lines up with white in the row above or below: then they are the cells
of a table or a list and stay apart; a list's dash or bullet printed apart from its words
is no cell, but opens its item's line (#856).

A line's size is the size most of its letters have, so a footnote mark or a subscript does
not change it; it is bold if nearly all its letters are and it ends in bold words, so a bold
run-in head ("Definition 1.") does not make it bold, nor do citations set in bold between
marks that are not (#2100). A paragraph ends where the next line
is set in another size or weight, where the line before it stops short of its column's
edge, where the next line is indented as a first line (or, in a list with hanging indents,
starts further out), or where more white than the usual line spacing stands between the
two; never inside a word split by a hyphen at a line's end, and not at a short line that
ends inside a sentence when the line right under it goes on in lower case (#454). Lines set
flush right or centred (a motto, a title page's affiliation) start at many places: there a
ragged left edge is no indent or outdent, in centred lines a short line ends nothing, and a
change between italic and upright ends the paragraph (#454).
A paragraph goes on across a column or page break when its last line fills the column and
the next column starts with a line in the same style that is not indented. Figures and
furniture met while a paragraph is open wait until it closes, and so does text that
interrupts it (`Paragraphs`): a paragraph is never cut by a footnote or a float. Notes may
stand under no rule (IEEE's conference class, #1697): smaller lines right under the
paragraph's last line interrupt it as a note when they and every line under them in their
column on the page are smaller, the notes at the column's foot. Text under
a float's caption in a column printed between the paragraph's column and the one it would
go on in is no float's but that column's: the paragraph ends before it, and the columns are
read in their order (#966). Of what waited, the marks drawn in the paragraph's own lines (a
fraction bar) come out first, right after it (#648). Only running text is joined: which
rows are a figure's text (a gutter figure's labels and caption, the labels on a figure at a
column's top) is decided before (`figure_text`); such rows interrupt a paragraph and never
go on with one, a gutter figure's labels are read into its block (#932), and the paragraph
open at a gutter figure ends there (#905).
A listing starts a block of its own (#599): a line set wholly in a typewriter font, after a
line of the paragraph that is not, with another such line right under it on the line
pitch, ends the paragraph, so code printed right under a full line is not read as prose.
A single such line is the paragraph's: a code name wrapped onto a line of its own, with
prose or more white under it (a caption's last line, #603), unless it starts at a code
indent (#787): further in than the prose line right above it and the one under it, by a
paragraph indent or more. A wrapped code name starts at the paragraph's left edge, so the
indent tells the two apart; such a line is a block of its own, and the prose under it
starts the next one. Links are no listing, and in a document set mostly in a typewriter
font (a typed memo) nothing is. Whether a document is typed and its body size are the one
judgement `code.find_code` uses too (`code.body_text`, #794).
A row that opens with a heading run into its paragraph, cut off its printed line by
extraction ("1) Hardware:" then "The board …", `geometry.run_in_head`, #963), starts a
paragraph: the headings step may take the heading out of it.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Sequence

from sci2audio.core import Block, BlockKind, Box, Part, TextLine, TextRun
from sci2audio.layout.captions import opens_caption
from sci2audio.layout.code import BodyText, monospace
from sci2audio.layout.figure_text import FigureText, Held, Role, Unit, figure_text
from sci2audio.layout.geometry import (
    Bars,
    boxed,
    fraction_bar,
    holds,
    letter_size,
    minor,
    reference_label,
    same_row,
    separators,
    union,
)
from sci2audio.layout.maths import is_math_font, number_alone
from sci2audio.layout.order import Element
from sci2audio.layout.rows import (
    Row,
    RowRules,
    abbreviation_end,
    below,
    ends,
    hyphen_end,
    row_rules,
)
from sci2audio.layout.settings import LayoutSettings

# a list item's dash or bullet, printed apart from its words (#856)
_ITEM_MARKS = frozenset("-\u2010\u2012\u2013\u2014\u2022\u25e6\u25aa\u2023\u2043\u00b7\u2219")
# what besides a letter may open the words after it: a quote, an opening bracket, a digit
_ITEM_OPENS = frozenset("\"'\u201c\u201e\u2018\u201a\u00ab\u00bb\u2039\u203a([{0123456789")
# a table cell a dash leads as a minus (#985): a number, then only numbers, signs and units
# of up to three letters ("3 ms", "0.5 (0.1)", "1.5 ± 0.2"), where an item goes on in words;
# a short English or German word that joins numbers ("2 of 5", "3 bis 5") is no unit (#1002);
# matched as printed, since a unit may be spelled as a word in capitals ("A", the ampere)
_JOINING = (
    "a|an|and|as|at|by|for|in|of|on|or|per|the|to"
    "|als|am|auf|aus|bei|bis|im|je|mit|pro|um|und|von|vor|zu|zum|zur"
)
_NUMBER = re.compile(
    r"\d[\d.,]*(?:\s*(?:[\d.,()\[\]%±/+-]"
    rf"|(?<![^\W\d_])(?!(?:{_JOINING})\b)[^\W\d_]{{1,3}}\b))*"
)
# the marks between and around citations; no comma, since a title page may set its authors in
# bold and the commas between them not, and no dash, which a bold font may lack (#2100)
_CITATION_MARKS = frozenset(";()[]")
# what the paragraph builder emits: a paragraph's block, or a held unit as the slot of its
# block: a figure's labels are known only when every contingent run has settled, so its
# block is made once, at the end (#1551)
_Emitted = Block | Held


def rows_of(
    ordered: list[Element],
    edges: dict[int, tuple[float, float]],
    settings: LayoutSettings,
    size: float,
    bars: Bars | None = None,
) -> list[list[Element]]:
    """The page's text lines grouped into printed lines: neighbours in the reading order on
    one baseline in one column (`edges` gives each element's column edges). A loose line or
    mark read between two pieces of one printed line, inside that line (a fraction bar, an
    icon by a name), does not end the line: it is read just after it (#163, D-438). The
    line is the piece before the mark and the pieces read after it on one line with that
    piece: two fraction bars side by side, read as one graphic, reach past the first
    numerator (liu p4, #648). The denominator of a fraction in the line, under one of the
    page's `bars`, is in the line too, and is read right after its numerator (#322).
    `size` is the body text's size."""
    bars = bars or Bars()
    found: list[list[Element]] = []
    after: list[Element] = []  # marks drawn inside the printed line being read
    following = _following_lines(ordered)
    for element in ordered:
        last = found[-1] if found else None
        latest = last[-1] if last and last[-1].line is not None else None
        if element.line is None:
            ahead = following[id(element)]
            rest = (
                _rest_of_line(ordered, ahead, latest, edges, settings)
                if latest is not None and ahead is not None
                else []
            )
            if (
                latest is not None
                and rest
                and holds(union([latest.box, *(e.box for e in rest)]), element.box)
                and inline_mark(element, size, settings)
            ):
                after.append(element)
                continue
        elif latest is not None and (
            (_one_line(latest, element, edges, settings) and _on_row(found[-1], element, settings))
            or _denominator(found[-1], element, edges, settings, size, bars)
        ):
            found[-1].append(element)
            continue
        found += [[mark] for mark in after]
        after = []
        found.append([element])
    found += [[mark] for mark in after]
    return [_fractions_in_order(group, settings, size, bars) for group in found]


def _over(bar: Box, upper: Element, lower: Element, settings: LayoutSettings, size: float) -> bool:
    """True if the bar is a fraction bar over the first letters of `lower` with `upper`
    over it (#202), and those first letters start inside the bar's width: a word under a
    brace drawn as two short rules starts beside them (Nowak p10, #322)."""
    if upper.line is None or lower.line is None:
        return False
    first = _first_letters(lower.line)
    reach = settings.fraction_inside * size
    return (
        bar.x0 - reach <= first.x0
        and first.x1 <= bar.x1 + reach
        and fraction_bar(
            bar, upper.line, lower.line, size, settings.fraction_bar, settings.fraction_reach
        )
    )


def _first_letters(piece: TextLine) -> Box:
    boxes = [run.box for run in piece.runs if run.box is not None and run.text.strip()]
    return boxes[0] if boxes else boxed(piece)


def _denominator(
    group: list[Element],
    element: Element,
    edges: dict[int, tuple[float, float]],
    settings: LayoutSettings,
    size: float,
    bars: Bars,
) -> bool:
    """True if the text piece read after the printed line `group` is the denominator of a
    fraction whose numerator is in it (#322, liu p2 "e gs g over 12 pi"): under a bar that
    stands inside the height of the line read so far. A table's rule stands under its line,
    not inside it."""
    texts = [e for e in group if e.line is not None]
    if element.line is None or not texts or edges[id(texts[-1])] != edges[id(element)]:
        return False
    line = union([e.box for e in texts])
    inside = [b for b in bars.meeting(line) if line.y0 < (b.y0 + b.y1) / 2 < line.y1]
    return any(_over(bar, upper, element, settings, size) for bar in inside for upper in texts)


def _fractions_in_order(
    group: list[Element], settings: LayoutSettings, size: float, bars: Bars
) -> list[Element]:
    """The printed line's pieces from left to right, except that a numerator is read just
    before its denominator when it starts further right (liu p2 "me over m*", #322)."""
    pieces = sorted(group, key=lambda e: e.box.x0)
    near = bars.meeting(union([e.box for e in pieces])) if len(pieces) > 1 else ()
    if not near:
        return pieces
    placed: set[int] = set()
    found: list[Element] = []
    for k, lower in enumerate(pieces):
        if id(lower) in placed:
            continue
        for upper in pieces[k + 1 :]:
            if id(upper) not in placed and any(
                _over(bar, upper, lower, settings, size) for bar in near
            ):
                found.append(upper)
                placed.add(id(upper))
                break
        found.append(lower)  # never looked at again: numerators are sought to its right
    return found


def inline_mark(element: Element, size: float, settings: LayoutSettings) -> bool:
    """True for graphics read as one that are a loose line or mark (`geometry.minor`), the
    kind that stands in a line of text."""
    boxes = [g.box for g in element.graphics if g.box]
    mark, width = settings.mark_height * size, settings.line_width * size
    return bool(boxes) and minor(boxes, mark, width)


def _one_line(
    a: Element, b: Element, edges: dict[int, tuple[float, float]], settings: LayoutSettings
) -> bool:
    """True if two text pieces read one after the other are one printed line."""
    return edges[id(a)] == edges[id(b)] and same_row(a.box, b.box, settings.row_overlap)


def _on_row(row: list[Element], piece: Element, settings: LayoutSettings) -> bool:
    """True if the text piece's base letters overlap those of the row's pieces so far
    (`_band`). A piece on one line with the piece before it joins the row only if this
    holds too: measured against the row as a whole and by its letters, not its box, a
    piece reaching into the line below (a brace whose box hangs 7 pt under the baseline,
    a tall accent) does not take that line into the row (#126)."""
    pieces = [e for e in row if e.line is not None]
    return same_row(_band(pieces, settings), _band([piece], settings), settings.row_overlap)


def _band(pieces: list[Element], settings: LayoutSettings) -> Box:
    """Where the pieces' base letters stand across the line: the median top and bottom, by
    letters, of the runs set within `same_size` of their largest size (a script is smaller,
    and in "0[n(-1)" outnumbers the base letters); a piece whose runs have no box counts as
    one run with the piece's box."""
    found: list[tuple[float, Box, int]] = []  # size, box, letters
    for piece in pieces:
        if piece.line is None:
            continue
        runs = [
            (r.size, r.box, len(r.text.strip()))
            for r in _past_drop_capital(piece.line.runs, settings)
            if r.box is not None and r.text.strip()
        ]
        if runs:
            found += runs
        else:
            letters = len(piece.line.text.strip()) or 1
            found.append((letter_size(piece.line.runs), piece.box, letters))
    largest = max(size for size, _, _ in found)
    base = [(box, n) for size, box, n in found if size >= (1 - settings.same_size) * largest]
    weights = [n for _, n in base]
    top = _weighted_median([box.y0 for box, _ in base], weights)
    bottom = _weighted_median([box.y1 for box, _ in base], weights)
    return Box(min(p.box.x0 for p in pieces), top, max(p.box.x1 for p in pieces), bottom)


def _past_drop_capital(runs: Sequence[TextRun], settings: LayoutSettings) -> Sequence[TextRun]:
    """A line's runs without the drop capital that opens it: the capital reaches down over the
    next lines, its own line's other letters do not (#2650)."""
    if not runs:
        return runs
    letter, rest = runs[0], runs[1:]
    capital = len(letter.text.strip()) == 1 and letter.text.strip().isalpha()
    if not capital or not any(r.box is not None and r.text.strip() for r in rest):
        return runs
    return rest if letter.size >= settings.drop_capital * letter_size(rest) else runs


def _weighted_median(values: list[float], weights: list[int]) -> float:
    pairs = sorted(zip(values, weights, strict=True))
    half, total = sum(weights) / 2, 0
    for value, weight in pairs:
        total += weight
        if total >= half:
            return value
    return pairs[-1][0]


def _following_lines(ordered: list[Element]) -> dict[int, int | None]:
    """Where in the reading order the text line read next after each element stands, if
    there is one."""
    found: dict[int, int | None] = {}
    ahead: int | None = None
    for k in range(len(ordered) - 1, -1, -1):
        found[id(ordered[k])] = ahead
        if ordered[k].line is not None:
            ahead = k
    return found


def _rest_of_line(
    ordered: list[Element],
    start: int,
    latest: Element,
    edges: dict[int, tuple[float, float]],
    settings: LayoutSettings,
) -> list[Element]:
    """The text pieces read from `start` on that stand on one printed line with `latest`,
    up to the first element that does not (a mark, the next line)."""
    found: list[Element] = []
    k = start
    while k < len(ordered) and ordered[k].line is not None:
        if not _one_line(latest, ordered[k], edges, settings):
            break
        found.append(ordered[k])
        k += 1
    return found


def split_cells(
    groups: list[list[Element]],
    edges: dict[int, tuple[float, float]],
    settings: LayoutSettings,
) -> list[list[Element]]:
    """Pieces of one baseline with white between them that lines up with white between the
    pieces of the printed line above or below (in the same column, close by) are cells of a
    table or a list: each stays a line of its own. A wide gap in running text has letters
    above and below it. A list's dash or bullet printed apart from its words is no cell
    but opens its item (#856), unless a line of its column is no such item (#985) or the
    column's lines do not mostly open with words (#1005). A word space after a script
    stacked back under the letters before it is no cell's white, even where two lines have
    one at the same place (`_after_script`, Qiu p6, #2019), and the white before a display's
    equation number is no cell's white for the line under or over it (`_before_number`, Qiu
    p20, #2111)."""
    text = [g for g in groups if g[0].line is not None]
    position = {id(g): k for k, g in enumerate(text)}
    cuts: dict[int, list[int]] = {}
    # the lines whose white lines up with the white after a line's first piece
    after_first: dict[int, list[int]] = {}
    for group in groups:
        if len(group) < 2:
            continue
        index = position[id(group)]
        near = [
            other
            for other in (_nearest(text, index, -1, edges), _nearest(text, index, 1, edges))
            if other and _close(other, group)
        ]
        cuts[index], reach = [], group[0].box.x1
        before = -float("inf")  # where the letters ended before the piece before this one
        for k, piece in enumerate(group[1:], start=1):
            # the white starts where the letters so far end (a subscript may stand below
            # the end of the piece before it)
            middle = (reach + piece.box.x0) / 2
            lined_up = [
                position[id(other)]
                for other in near
                if _white(other, middle)
                and not _before_number(other, middle, piece, edges[id(other[0])], settings)
            ]
            if (
                piece.box.x0 > reach
                and lined_up
                and not _after_script(group[k - 1], piece, before, reach, settings)
            ):
                cuts[index].append(k)
                if k == 1:
                    after_first[index] = lined_up
            before, reach = reach, max(reach, piece.box.x1)
    led = {index for index in after_first if _dash_led(text[index], cuts[index])}
    worded = {index for index in led if not _NUMBER.fullmatch(_words(text[index]))}
    items = _dash_items(led, worded, after_first)
    out: list[list[Element]] = []
    for group in groups:
        index = position.get(id(group), -1)
        found = cuts.get(index, [])[1 if index in items else 0 :]
        out += [group[a:b] for a, b in itertools.pairwise([0, *found, len(group)])]
    return out


def _before_number(
    row: list[Element],
    x: float,
    piece: Element,
    edges: tuple[float, float],
    settings: LayoutSettings,
) -> bool:
    """True if x falls in the white before a display's equation number in `row`, white no
    table cell's: the row's last piece is a bracketed number alone ending within
    `number_reach` of the column's right edge, no other piece of the row is one, `piece` (the
    piece after the gap x stands in, in the line next to `row`) is none either, and the white
    is `number_white` times as wide as that gap or wider (Qiu p20, #2111). A table's column of
    bracketed numbers (standard errors, "(12)") lines up with numbers, a row of them is a
    table's, and its white is about as wide as the gaps beside it."""
    last = row[-1]
    if last.line is None or number_alone(last.line) is None:
        return False
    start = max(e.box.x1 for e in row[:-1])
    reach = settings.number_reach * letter_size(last.line.runs)
    gap = 2 * (piece.box.x0 - x)  # x stands in the middle of the gap before `piece`
    return (
        start < x < last.box.x0
        and last.box.x1 >= edges[1] - reach
        and not any(e.line is not None and number_alone(e.line) for e in row[:-1])
        and (piece.line is None or number_alone(piece.line) is None)
        and last.box.x0 - start >= settings.number_white * gap
    )


def _after_script(
    script: Element, piece: Element, before: float, reach: float, settings: LayoutSettings
) -> bool:
    """True if `piece` follows a script stacked back under the letters before it (it starts
    left of `before`, where they end, and is set smaller than `piece`) after white narrower
    than the gap at which extraction ends a line. Extraction cut the line at the script's
    step back and again at the white after the script itself (#27): the white after the
    line's letters is a word space (Qiu p6 "Bfy,j" over "t", then "denote", #2019)."""
    if script.line is None or piece.line is None:
        return False
    size = letter_size(piece.line.runs)
    small = letter_size(script.line.runs) < (1 - settings.size_change) * size
    return script.box.x0 < before and small and piece.box.x0 - reach < settings.line_gap * size


def _dash_led(group: list[Element], cuts: list[int]) -> bool:
    """True if the printed line is a list dash or bullet, or a reference list's label (#1949),
    white, and its item's words as one cell that opens with a letter, a quote, a bracket or
    a digit (#856, #985); a dash before more than one cell is a table's. A dash before a
    bare number ("- 3 ms") is led too, but is a list's only among lines that mostly open
    with words (`_dash_items`, #1005)."""
    mark = group[0].line
    words = _words(group)
    return (
        cuts == [1]
        and mark is not None
        and (mark.text.strip() in _ITEM_MARKS or reference_label(mark))
        and (words[:1].isalpha() or words[:1] in _ITEM_OPENS)
    )


def _words(group: list[Element]) -> str:
    """The printed text after a line's first piece."""
    return " ".join(e.line.text for e in group[1:] if e.line is not None).strip()


def _dash_items(led: set[int], worded: set[int], lined_up: dict[int, list[int]]) -> set[int]:
    """The lines of `led` whose dash opens their item: the lines whose white after the first
    piece lines up, read from row to row, make a column, and the column is a list's only if
    each of its lines is dash-led and most of them open with words (`worded`). One line that
    is not dash-led (a table's head, a "+" among the dashes) makes it a table's, and so do
    dashes before numbers alone ("- 3 ms", "- 0.5"): every dash in it is a cell (#985). One
    or two number items among worded ones ("- 10 min") are items of the list (#1005)."""
    items: set[int] = set()
    seen: set[int] = set()
    for start in sorted(led):
        if start in seen:
            continue
        column: set[int] = set()
        stack = [start]
        while stack:
            index = stack.pop()
            if index not in column:
                column.add(index)
                stack += lined_up.get(index, []) if index in led else []
        seen |= column
        if column <= led and 2 * len(column & worded) > len(column):
            items |= column
    return items


def _nearest(
    groups: list[list[Element]], index: int, step: int, edges: dict[int, tuple[float, float]]
) -> list[Element] | None:
    """The next printed line in the same column, up (`step` -1) or down (+1)."""
    column = edges[id(groups[index][0])]
    k = index + step
    while 0 <= k < len(groups):
        if edges[id(groups[k][0])] == column:
            return groups[k]
        k += step
    return None


def _close(a: list[Element], b: list[Element]) -> bool:
    """True if the two printed lines are at most about one line apart."""
    top_a, top_b = min(e.box.y0 for e in a), min(e.box.y0 for e in b)
    bottom_a, bottom_b = max(e.box.y1 for e in a), max(e.box.y1 for e in b)
    height = max(bottom_a - top_a, bottom_b - top_b)
    return max(top_a, top_b) - min(bottom_a, bottom_b) <= height


def _white(group: list[Element], x: float) -> bool:
    """True if x falls in white between two pieces of the printed line."""
    inside = group[0].box.x0 < x < group[-1].box.x1
    return inside and not any(e.box.x0 <= x <= e.box.x1 for e in group)


def make_row(
    group: list[Element],
    edges: tuple[float, float],
    page: int,
    settings: LayoutSettings,
    bars: Bars | None = None,
    body: float = 0.0,
) -> Row:
    """The printed line these pieces make, in the column with these edges, and those of
    the page's `bars` that meet its box (a fraction bar between its pieces, #202); `body`
    is the body text's size, if known (`_size`)."""
    pieces = tuple(e.line for e in group if e.line is not None)
    runs = [run for piece in pieces for run in piece.runs]
    box = union([e.box for e in group])
    return Row(
        pieces,
        box,
        edges[0],
        edges[1],
        page,
        _size(runs, settings, body) or settings.body_size,
        _bold(runs, settings),
        bars.meeting(box) if bars is not None else (),
    )


def _size(runs: list[TextRun], settings: LayoutSettings, body: float) -> float:
    """The size most of the letters have. In a line that holds prose (letters in a
    proportional font) the typewriter runs are not weighed: code inside a sentence may be
    set a size smaller than the words around it, and a line holding more code than words
    is still a line of its paragraph (regMMD's R calls, 10 point in 10.9 point text, #1963).
    In a line with letters at the `body` size, the letters set in a math font smaller than
    that are scripts and are not weighed either: a line of maths may hold more subscripts
    than base letters, and is still a line of its paragraph (Qiu p24, #2020)."""
    other = [run for run in runs if not monospace(run.font)]
    if any(ch.isalpha() for run in other for ch in run.text):
        runs = other
    smaller = (1 - settings.size_change) * body
    if any(run.size >= smaller and run.text.strip() for run in runs):
        runs = [
            run
            for run in runs
            if run.size >= smaller or not is_math_font(run.font, settings.math_fonts)
        ]
    return letter_size(runs)


def _bold(runs: list[TextRun], settings: LayoutSettings) -> bool:
    """True if nearly all the letters are bold and the line ends in bold words: a line that
    opens with a bold run-in head ("Definition 1.") and goes on in regular words is not.
    In a line mostly set in another font the typewriter runs are not weighed: a code name
    in a bold title is set in a typewriter font that may have no bold cut (#1698). Nor is a
    line whose bold runs stand between marks of regular weight ("(Hempel, 1966; Nagel,
    1961; ...)" set as bold links, #2100): a heading sets its own marks in its weight."""
    other = [run for run in runs if not monospace(run.font)]
    if 2 * sum(len(run.text) for run in other) > sum(len(run.text) for run in runs):
        runs = other
    letters = sum(len(run.text) for run in runs)
    bold = sum(len(run.text) for run in runs if run.bold)
    worded = [run for run in runs if any(ch.isalpha() for ch in run.text)]
    ends_bold = not worded or worded[-1].bold
    return (
        bool(letters)
        and bold > settings.bold_share * letters
        and ends_bold
        and not _bold_citations(runs)
    )


def _bold_citations(runs: list[TextRun]) -> bool:
    """True if regular `_CITATION_MARKS` alone part two bold runs of the line."""
    printed = [run for run in runs if run.text.strip()]
    return any(
        before.bold
        and after.bold
        and not marks.bold
        and set("".join(marks.text.split())) <= _CITATION_MARKS
        for before, marks, after in zip(printed, printed[1:], printed[2:], strict=False)
    )


def paragraphs(
    units: list[Unit], settings: LayoutSettings, body: BodyText | None = None
) -> list[Block]:
    """The document's rows joined into paragraphs, with the other blocks in their places;
    `body` is the document's judgement of its text (`code.body_text`; if not given, judged
    from the rows). The document build takes these steps one by one (`build_document`)."""
    rules = row_rules([unit for unit in units if isinstance(unit, Row)], settings, body)
    return Paragraphs(units, rules, figure_text(units, rules)).blocks()


class Paragraphs:
    """Joins rows into paragraph blocks, holding figures and furniture while one is open.

    A paragraph whose last line fills its column may be interrupted at a column or page
    break, a figure or a wider white space: by a footnote, a table, a caption or a display
    formula. It is then set aside and goes on with the first row in its own style that
    continues it after the interruption; the interruption follows the paragraph. Running
    text in the paragraph's size, or a heading, ends the wait.

    Which rows are a figure's text is decided before (`figure_text`): the builder joins
    running text, and only settles each contingent run when it reaches it (`_settle`). A
    figure goes out as a slot, filled with its labels when all runs have settled (`_fill`).
    """

    def __init__(self, units: list[Unit], rules: RowRules, text: FigureText) -> None:
        self.settings = rules.settings
        self.units = units
        self.out: list[_Emitted] = []
        self.open: list[Row] = []  # the paragraph being read
        self.waiting: list[_Emitted] = []  # figures and furniture met while it is open
        self.aside: list[Row] = []  # an interrupted paragraph
        self.held: list[_Emitted] = []  # the interruption, in order: it follows the paragraph
        self.marks: set[int] = set()  # marks drawn in a waiting paragraph's lines, by id
        self.figure = False  # a figure came since the last row
        self.marked = False  # the interruption holds a figure or smaller letters
        self.caption: Row | None = None  # the caption that opened the interruption
        self.text = text
        # the contingent runs that are their figure's text, by the id of their first row
        self.settled: set[int] = set()
        self.rules = rules
        folded = text.labelled(self.settled)
        if folded:
            self.rules = rules.skipping(folded)

    def _settle(self, row: Row) -> None:
        """Settles the contingent run that starts at the row, if one does, by the one
        question it asks: would the row, read as any other, set a paragraph aside (#958)?
        If the run is its figure's text, its labels are read into the figure's block, as
        after a sentence end (`_fill`), and the paragraph open there ends at the figure, as
        it would at the first of them (#1017), unless the run waits for it
        (`Contingent.ends_paragraph`, #1044, #61)."""
        run = self.text.run(row)
        if run is None:
            return
        after_float = self.figure and opens_caption(row.pieces[0])
        if not run.joins(self._sets_aside(row, after_float)):
            return
        self.settled.add(id(row))
        if not run.labels:
            return
        self.rules = self.rules.skipping(self.text.labelled(self.settled))
        if run.ends_paragraph(bool(self.open) and hyphen_end(self.open[-1])):
            self._finish()

    def blocks(self) -> list[Block]:
        for unit in self.units:
            if isinstance(unit, Held):
                if self.text.between_paragraphs(unit):
                    self._finish()
                    if self.aside:
                        self._release()
                self._hold(unit)
                continue
            self._settle(unit)
            if self.text.role(unit, self.settled) is Role.LABEL:
                continue
            self._take(unit)
            self.figure = False
        self._finish()
        if self.aside:
            self._release()
        return [self._fill(emitted) for emitted in self.out]

    def _fill(self, emitted: _Emitted) -> Block:
        """The block that goes out in the slot: a figure with the labels read into it, once
        every contingent run has settled."""
        if isinstance(emitted, Block):
            return emitted
        labels = self.text.labels_of(emitted, self.settled)
        return _with_labels(emitted.block, list(labels), self.settings) if labels else emitted.block

    def _take(self, row: Row) -> None:
        # a caption right after a float (a formula across the page, #34) starts afresh
        after_float = self.figure and opens_caption(row.pieces[0])
        if self.open and not after_float and self.continues(self.open, row):
            self.open.append(row)
            if self.aside and not self._interrupts(row, self.aside[-1]) and not self._float(row):
                self._release()  # running text in the paragraph's style: it won't go on
            elif self.aside:
                self.marked |= self.rules.smaller(row, self.aside[-1])
        elif self.aside and self._resumes(row):
            self._finish()
            self.open, self.waiting = [*self.aside, row], self.held
            self.aside, self.held = [], []
            self.caption = None
        elif self.aside and self._interrupts(row, self.aside[-1]):
            self._finish()
            self.open = [row]
            self.marked |= self.rules.smaller(row, self.aside[-1])
        elif self.open and not self.aside and self._pauses(row):
            self.aside, self.held = self.open, self.waiting
            self.open, self.waiting = [row], []
            self.marked = self.figure or self.rules.smaller(row, self.aside[-1])
            self.caption = row if after_float else None
        elif self.aside and self._float(row):
            self._finish()
            self.open = [row]
        else:
            self._finish()
            if self.aside:
                self._release()
            self.open = [row]

    def _sets_aside(self, row: Row, after_float: bool) -> bool:
        """True if a paragraph is set aside, or the row, read as any other, would set the
        open one aside to go on after it: the question a contingent run asks (`_settle`)."""
        if self.aside:
            return True
        joins = bool(self.open) and not after_float and self.continues(self.open, row)
        return bool(self.open) and not joins and self._pauses(row)

    def _float(self, row: Row) -> bool:
        """True if the row belongs to the float whose caption interrupted the paragraph
        (an algorithm's lines under its caption): the rest of the caption's column on its
        page."""
        caption = self.caption
        return caption is not None and row.page == caption.page and row.left == caption.left

    def _hold(self, unit: Held) -> None:
        """A figure or furniture waits for the open paragraph. A formula stands where it is
        printed: it ends the open paragraph, unless the paragraph runs on from an earlier
        page and the formula stands at this page's top (#34). A mark drawn in a line waits
        too, but is no figure (#163)."""
        kind = unit.block.kind
        if unit.inline and self.open:
            self.waiting.append(unit)
            self.marks.add(id(unit))
            return
        if self.open and kind is BlockKind.FORMULA and unit.page == self.open[-1].page:
            self._finish()
            self._emit([unit])
        elif self.open:
            self.waiting.append(unit)
            floats = (BlockKind.FIGURE, BlockKind.FORMULA)
            self.figure |= kind in floats
            self.marked |= bool(self.aside) and kind in floats
        else:
            self._emit([unit])

    def _emit(self, blocks: list[_Emitted]) -> None:
        (self.held if self.aside else self.out).extend(blocks)

    def _finish(self) -> None:
        """The open paragraph ends: it comes out, then what waited for it."""
        if self.open:
            self._emit([_paragraph(self.open, self.settings), *self._after(self.waiting)])
        self.open, self.waiting = [], []

    def _release(self) -> None:
        """The set-aside paragraph won't go on: it comes out, then what interrupted it."""
        self.out += [_paragraph(self.aside, self.settings), *self._after(self.held)]
        self.aside, self.held = [], []
        self.caption = None

    def _after(self, blocks: list[_Emitted]) -> list[_Emitted]:
        """What waited for a paragraph, the marks drawn in its own lines first: they are
        read just after their line (#163), so a page number or a float that waited for the
        paragraph does not come between it and them and take them (liu p4, #648)."""
        ours = {id(block) for block in blocks} & self.marks
        self.marks -= ours
        return [b for b in blocks if id(b) in ours] + [b for b in blocks if id(b) not in ours]

    def _pauses(self, row: Row) -> bool:
        """True if the open paragraph is running text that could go on and the row interrupts
        it after a figure or a column or page break (a footnote, a float at a page's top)."""
        last = self.open[-1]
        if len(self.open) < 2 or last.bold or not self.rules.runs_on(last):
            return False
        if ends(last) and not abbreviation_end(last):
            return False  # (an abbreviation ends no sentence, as figure text reads it, #2060)
        if self._gutter(row) or self._gutter(last):
            return False  # (a figure's rows in a gutter neither set aside nor are, #958)
        if not self._interrupts(row, last):
            return False
        return self.figure or not below(last, row, self.settings) or self._notes(row, last)

    def _notes(self, row: Row, last: Row) -> bool:
        """True if the row and every row read after it in its column on its page are set
        smaller than the paragraph's last row: notes at the column's foot, which a class
        may print without a rule over them (IEEE's conference class, #1697)."""
        under: Row | None = row
        while under is not None and below(last, under, self.settings):
            if not self.rules.smaller(under, last):
                return False
            under = self.rules.later.get(id(under))
        return True

    def _resumes(self, row: Row) -> bool:
        """True if the row goes on with the set-aside paragraph as running text (it fills its
        column, and the next row goes on with it), apart from an interruption that held a
        figure or smaller letters, on the same page or the next, and not under a bold heading."""
        last = self.aside[-1]
        earlier, after = self.rules.earlier.get(id(row)), self.rules.later.get(id(row))
        return (
            self.marked
            and row.page <= last.page + 1
            and self.rules.runs_on(row)
            and (after is None or self.continues([row], after))  # not a formula's full row
            and (earlier is None or (not earlier.bold and self._apart(earlier, row)))
            and self.continues(self.aside, row, spacing=False)
            and not self._column_between(row)
        )

    def _column_between(self, row: Row) -> bool:
        """True if the lines read under the caption that interrupted the set-aside paragraph
        stand in a column between the paragraph's and the row's: the text of a middle
        column under a figure, printed between its neighbours. Read after the row, it would
        leave the page's order (#966). A float's own lines under its caption (an algorithm's,
        a note's) stand in the column the paragraph runs on from or goes on in (nowak p5:
        on the next page, left of where it goes on), and still wait for it, as does the
        caption alone (#61, #958). A word, compound or range broken by a hyphen or an en
        dash over the break (`hyphen_end`) is never cut: the steps that mend or read it
        work only inside one block."""
        last, first = self.aside[-1], self.open[0] if self.open else None
        return (
            first is not None
            and not hyphen_end(last)
            and first is not self.caption
            and self._float(first)
            and last.right <= first.left
            and first.right <= row.left
        )

    def _apart(self, upper: Row, lower: Row) -> bool:
        """True if a figure, a column or page break or more white than usual parts them."""
        return (
            self.figure
            or not below(upper, lower, self.settings)
            or not self.rules.close_by(upper, lower)
        )

    def _interrupts(self, row: Row, paragraph: Row) -> bool:
        """True if the row may stand inside the paragraph's text: smaller letters, or a row
        no bigger that is not running text (a table cell, a formula), or a row of a figure in
        a wide gutter."""
        if self.rules.smaller(row, paragraph) or self._gutter(row):
            return True
        bigger = row.size > (1 + self.settings.size_change) * paragraph.size
        return not bigger and not self.rules.runs_on(row)

    def continues(self, rows: list[Row], next_row: Row, spacing: bool = True) -> bool:
        """True if the next row goes on with the paragraph whose rows these are
        (`RowRules.continues`), and their roles do not part them (`FigureText.separated`):
        the two are running text, or both a figure's text of one kind (in a gutter, at a
        column's top), and a gutter figure's labels do not go on in its caption (#933);
        `spacing`: also check the white between them if the next row stands right under
        the last."""
        if self.text.separated(rows[-1], next_row, self.settled):
            return False
        return self.rules.continues(rows, next_row, spacing)

    def _gutter(self, row: Row) -> bool:
        """True if the row is a gutter figure's text, which interrupts a paragraph and never
        sets one aside (#905, #958)."""
        return self.text.role(row, self.settled) is Role.GUTTER


def _with_labels(figure: Block, labels: list[Row], settings: LayoutSettings) -> Block:
    """The figure's block with its labels read into it: their text, and its graphics at its
    start (#932)."""
    text = _paragraph(labels, settings)
    graphics = tuple(Part(p.item) for p in figure.parts)
    return Block(BlockKind.FIGURE, text.text, graphics + text.parts)


def _paragraph(rows: list[Row], settings: LayoutSettings) -> Block:
    """The rows' text, lines joined by a line break and the pieces of a line by a space
    where the page prints one (`separators`)."""
    text, parts = "", []
    for n, row in enumerate(rows):
        joins = separators(
            row.pieces,
            row.size,
            settings.word_space,
            settings.stack_reach,
            row.bars,
            settings.fraction_bar,
            settings.fraction_reach,
        )
        for k, piece in enumerate(row.pieces):
            text += "\n" if n and not k else joins[k]
            parts.append(Part(piece.id, len(text)))
            text += piece.text
    return Block(BlockKind.PARAGRAPH, text, tuple(parts))
