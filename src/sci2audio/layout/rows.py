"""Rows: the printed lines of running text, and the rules about them that know nothing of
figures (#1548): whether a row goes on with the rows before it in their style, runs on to
its column's edge, ends a sentence or a word broken by a hyphen, is a plot's ticks, or
stands right under another. They are one value per document (`row_rules`), so the
paragraph builder and the search for a figure's text ask the same rules.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Sequence, Set
from dataclasses import dataclass, replace
from statistics import median

from sci2audio.core import Box, TextLine
from sci2audio.layout.captions import opens_caption
from sci2audio.layout.code import BodyText, body_text, monospace, monospace_line, only_links
from sci2audio.layout.geometry import boxed, reference_label, run_in_head, same_row
from sci2audio.layout.settings import LayoutSettings

# a list item lettered "i." to "viii." or "a." to "z." (`lists` knows "i)", "(i)", "a)", "(a)")
_LETTERED_ITEM = re.compile(r"(?:[ivxl]{1,4}|[a-z])[.)]\s")
# what may end a line inside a word, a compound or a range: hyphens (as the hyphen step
# reads them, a soft one too) and the en dash of a range (1990 to 2000)
_HYPHENS = "-\u2010\u00ad\u2013"
# what may close a sentence after its full stop: quotes (English and German, #958),
# guillemets either way round, brackets
_CLOSING = "\"'\u201c\u201d\u2018\u2019\u00ab\u00bb\u2039\u203a)]"
# common abbreviations, each read before its full stop
_ABBREVIATED = (
    r"z\.\s?B|d\.\s?h|u\.\s?a|et\s+al|e\.\s?g|i\.\s?e|vgl|bzw|sog|ca|cf|vs"
    r"|Fig|Figs|Abb|Tab|Eq|Eqs|Ref|Refs|Nr|No|Sec|Abschn|Kap|S|p|pp"
)
_BEFORE_WORD = r"(?:^|[\s(\[\u201e\u201c\"'])"
# a full stop that ends a common abbreviation or a number, not a sentence (#945)
_ABBREVIATION = re.compile(rf"{_BEFORE_WORD}(?:{_ABBREVIATED}|\d+)\.$")
# the same without a number's: a sentence often ends in one ("in 2019.", #2060)
_ABBREVIATED_WORD = re.compile(rf"{_BEFORE_WORD}(?:{_ABBREVIATED})\.$")


@dataclass(frozen=True)
class Row:
    """One printed line of running text: its pieces left to right, and its column's edges."""

    pieces: tuple[TextLine, ...]
    box: Box
    left: float
    right: float
    page: int
    size: float
    bold: bool
    bars: tuple[Box, ...] = ()  # drawings meeting the row's box: fraction bars (#202)

    @property
    def text(self) -> str:
        return " ".join(piece.text for piece in self.pieces)


def row_rules(
    rows: Sequence[Row], settings: LayoutSettings, body: BodyText | None = None
) -> RowRules:
    """The rules for a document's rows, in reading order; `body` is the document's judgement
    of its text (`code.body_text`; if not given, judged from the rows)."""
    judged = body or body_text(piece for row in rows for piece in row.pieces)
    earlier, later = _neighbours(rows)
    return RowRules(
        settings,
        tuple(rows),
        _pitch(rows, settings) or settings.line_pitch,
        judged.size,
        judged.typed,
        earlier,
        later,
    )


@dataclass(frozen=True, eq=False)
class RowRules:
    """What the rows of one document tell about each other, whatever figures stand among
    them. Some rules look at the rows read right before and after a row (`earlier`,
    `later`): those of all the rows, or of the rows read when some are not (`skipping`)."""

    settings: LayoutSettings
    rows: tuple[Row, ...]  # the document's rows in reading order
    pitch: float  # the usual distance from one line to the next, in units of their size
    body: float  # the body text's size
    typed: bool  # set mostly in a typewriter font (a typed memo)
    earlier: dict[int, Row]  # the row read before, by id
    later: dict[int, Row]  # the row read after, by id

    def skipping(self, skipped: Set[int]) -> RowRules:
        """The rules with the rows of `skipped` (by id) not read: the rows on either side of
        them meet (a figure's labels read into its block, #932)."""
        earlier, later = _neighbours([row for row in self.rows if id(row) not in skipped])
        return replace(self, earlier=earlier, later=later)

    def continues(self, rows: list[Row], next_row: Row, spacing: bool = True) -> bool:
        """True if the next row goes on with the paragraph whose rows these are; `spacing`:
        also check the white between them if the next row stands right under the last."""
        last = rows[-1]
        size = max(last.size, next_row.size)
        if abs(last.size - next_row.size) > self.settings.size_change * size:
            return False
        if not _split_word(last, next_row) and self._breaks(rows, next_row):
            return False  # (a paragraph does not end inside a word)
        if self._listing(last, next_row) or self._code_line(last) or self._code_line(next_row):
            return False
        first = next_row.pieces[0]
        if run_in_head(first) and len(next_row.pieces) > 1:
            return False  # (a heading run into its paragraph starts one, #963)
        if self._opens_entry(next_row):
            return False  # (a reference entry starts one, a one-line entry ended too, #1949)
        if not below(last, next_row, self.settings) and opens_caption(first):
            return False  # (a float's caption read after the text wrapping beside it, #1955)
        return (
            not spacing or not below(last, next_row, self.settings) or self.close_by(last, next_row)
        )

    def _opens_entry(self, row: Row) -> bool:
        """True if the row is a reference entry's first line with its label cut off the
        front (IEEEtran, #1949): its first piece is a reference label, its words follow,
        and a row right above or under it is one too or starts where its words do (the
        entry's hanging indent). A one-line entry's last line is its first, so no outdent
        tells where the next entry starts. A citation cut off the front of a line of
        running text has rows around it that start at the column's edge, further out."""
        if len(row.pieces) < 2 or not reference_label(row.pieces[0]):
            return False
        words, reach = boxed(row.pieces[1]).x0, self.settings.align * row.size
        earlier, after = self.earlier.get(id(row)), self.later.get(id(row))
        around = [earlier] if earlier is not None and self.stacked(earlier, row) else []
        around += [after] if after is not None and self.stacked(row, after) else []
        return any(
            abs(other.box.x0 - words) <= reach
            or (len(other.pieces) > 1 and reference_label(other.pieces[0]))
            for other in around
        )

    def runs_on(self, row: Row) -> bool:
        """True if the row fills its column from edge to edge, as running text does."""
        slack = self.settings.fill_slack * row.size
        return row.box.x0 - row.left <= slack and row.right - row.box.x1 <= slack

    def smaller(self, row: Row, than: Row) -> bool:
        return row.size < (1 - self.settings.size_change) * than.size

    def ticks(self, row: Row) -> bool:
        """True if the row is two or more pieces, each apart from the next by white at least
        a `gutter` wide: a plot's ticks across it, not running text, whose words stand a
        space apart (#933)."""
        white = self.settings.gutter * row.size
        pieces = [boxed(piece) for piece in row.pieces]
        return len(pieces) > 1 and all(b.x0 - a.x1 >= white for a, b in itertools.pairwise(pieces))

    def stacked(self, upper: Row, lower: Row) -> bool:
        """True if the lower row stands right under the upper one, with no more white
        between them than the usual line spacing."""
        return below(upper, lower, self.settings) and self.close_by(upper, lower)

    def close_by(self, upper: Row, lower: Row) -> bool:
        """True if no more white than the usual line spacing stands between the rows."""
        pitch = min(lower.box.y0 - upper.box.y0, lower.box.y1 - upper.box.y1)
        return pitch <= (self.pitch + self.settings.paragraph_space) * max(upper.size, lower.size)

    def _short(self, row: Row, next_row: Row) -> bool:
        """True if the row ends short of the right edge of its text: the column's, or the
        edge that it and a row next to it end at (a narrower block, as an abstract)."""
        window = [r for r in (self.earlier.get(id(row)), row, next_row) if r]
        slack = [r.right - r.box.x1 for r in window]
        reach = self.settings.align * row.size
        aligned = [
            a
            for i, a in enumerate(slack)
            for j, b in enumerate(slack)
            if i != j and abs(a - b) <= reach
        ]
        edge = min(aligned, default=0.0)
        return row.right - row.box.x1 - edge > self.settings.short_line * row.size

    def _listing(self, last: Row, row: Row) -> bool:
        """True if a listing starts at the row (#599): it is set wholly in a typewriter font
        and the paragraph's last row is not, and another such row stands right under it. A
        lone such row is the paragraph's (a code name wrapped onto a line of its own, #603),
        and so are links and any row of a typed document."""
        if self.typed or not self._monospace(row) or self._monospace(last):
            return False
        after = self.later.get(id(row))
        return (
            after is not None
            and self.stacked(row, after)
            and self._monospace(after)
            and not only_links(f"{row.text}\n{after.text}")
        )

    def _code_line(self, row: Row) -> bool:
        """True if the row is a lone code line set at a code indent (#787): wholly in a
        typewriter font, right under a row that does not end in one, stopping short of its
        column's right edge, and further in than the row above it and the row under it (if any)
        by a paragraph indent or more (a listing's next line, at the same indent, is not; it is
        `_listing`'s). A code name wrapped onto a line of its own starts at the paragraph's
        left edge (#603); a paragraph's first line at its indent, wholly in a typewriter
        font, runs on to the column's edge and is read with it (PR #831). The rest of a
        link or a code name the row above ends in is no code line (a reference's URL
        broken onto its hanging indent), nor are links, nor any row of a typed document."""
        if self.typed or not self._monospace(row) or only_links(row.text):
            return False
        earlier, after = self.earlier.get(id(row)), self.later.get(id(row))
        if earlier is None or not self.stacked(earlier, row):
            return False
        if row.right - row.box.x1 <= self.settings.fill_slack * row.size:
            return False  # (a paragraph's indented first line runs to the edge: it is read)
        shown = [run for piece in earlier.pieces for run in piece.runs if run.text.strip()]
        if shown and monospace(shown[-1].font):
            return False  # (inline code or a link broken over the line's end, or a listing's row)
        step = self.settings.indent * row.size
        inset = row.box.x0 - row.left
        return all(inset - (r.box.x0 - r.left) >= step for r in (earlier, after) if r)

    def _monospace(self, row: Row) -> bool:
        return all(monospace_line(piece, self.body) for piece in row.pieces)

    def _breaks(self, rows: list[Row], next_row: Row) -> bool:
        """True if a change of weight, a short line, an indent or an outdent ends the
        paragraph before the next row. A short row that ends inside a sentence, with a row
        right under it that goes on in lower case, is no paragraph's end (#454, D-719); an
        indent or an outdent still is. In lines set flush right or centred, a ragged left
        edge is no indent or outdent, in centred lines a short line is no paragraph's end,
        and a change between italic and upright ends the paragraph (#454)."""
        last = rows[-1]
        if last.bold != next_row.bold and not self._head_goes_on(last, next_row):
            return True
        if self._display(rows):
            return False
        shape = self._aligned(last, next_row)
        if shape is not None and _italic(last) != _italic(next_row):
            return True  # (an italic affiliation, then an upright date under it)
        short = (
            shape != "centred" and not self._goes_on(rows, next_row) and self._short(last, next_row)
        )
        return short or (
            shape is None and (self._indented(rows, next_row) or self._outdented(rows, next_row))
        )

    def _head_goes_on(self, last: Row, next_row: Row) -> bool:
        """True if a bold run-in head too long for its line goes on in the next row: the
        last row is bold, fills its column and ends no sentence, and the next row, right
        under it, opens in bold and goes on in roman ("Task 2) Adversarial" then
        "Training. We next …", Qiu p9, #1939)."""
        shown = [run for piece in next_row.pieces for run in piece.runs if run.text.strip()]
        return (
            last.bold
            and not next_row.bold
            and bool(shown)
            and shown[0].bold
            and self.runs_on(last)
            and not ends(last)
            and self.stacked(last, next_row)
        )

    def _goes_on(self, rows: list[Row], next_row: Row) -> bool:
        """True if the next row stands right under the last and goes on with its sentence in
        lower case (`_inside`), and the paragraph is no caption: under a caption's last line
        a float's own lines start (an algorithm's "for" or "return"). Then a short last row
        does not end the paragraph."""
        last = rows[-1]
        return (
            _inside(last, next_row)
            and self.stacked(last, next_row)
            and not opens_caption(rows[0].pieces[0])
        )

    def _aligned(self, last: Row, next_row: Row) -> str | None:
        """The rows' shape around the break (the two before it and the one after it, standing
        under each other): "right" if they end at one edge and start at three or more places, and
        none of them fills its column: lines set flush right, as a motto. "centred" if
        instead their middles line up. None otherwise: a paragraph's first-line indent or a
        hanging indent starts its rows at two places only, and justified rows fill their
        column."""
        if not self.stacked(last, next_row):
            return None
        window = [last, next_row]
        before, after = self.earlier.get(id(last)), self.later.get(id(next_row))
        if before is not None and self.stacked(before, last):
            window.insert(0, before)
        if after is not None and self.stacked(next_row, after):
            window.append(after)
        reach = self.settings.align * max(row.size for row in window)
        if len(window) < 3 or any(self._fills(row) for row in window):
            return None  # (justified rows fill their column: a list's entries)
        if len(_places([row.box.x0 for row in window], reach)) < 3:
            return None
        if len(_places([row.box.x1 for row in window], reach)) == 1:
            return "right"
        middles = [(row.box.x0 + row.box.x1) / 2 for row in window]
        return "centred" if len(_places(middles, reach)) == 1 else None

    def _fills(self, row: Row) -> bool:
        """True if the row starts and ends within `fill_slack` of its column's edges, on
        either side of them, as justified text does. A row reaching further past an edge
        stands out of its column: a centred block's longest line, inside which a gutter that
        one line may cross begins (an author's e-mail, Qiu p1, #1978)."""
        slack = self.settings.fill_slack * row.size
        return abs(row.box.x0 - row.left) <= slack and abs(row.right - row.box.x1) <= slack

    def _display(self, rows: list[Row]) -> bool:
        """True for the lines of a title or heading: bold, or bigger than the body text with
        none of them filling its column. Their lines are often centred or ragged, so only a
        change of style or white ends them. Rows that fill their column are running text,
        though bigger than a body size that a longer reference list or abstract in smaller
        type sets (#1835): a short line or an indent still ends their paragraph."""
        last = rows[-1]
        bigger = last.size > (1 + self.settings.size_change) * self.body
        return last.bold or (bigger and not any(self.runs_on(row) for row in rows))

    def _outdented(self, rows: list[Row], row: Row) -> bool:
        """True if the row starts further out than the paragraph's last row, and that row is
        not its first: a new entry of a list with hanging indents (as references). The first
        row under a drop capital, back at the column's edge, is none (#2100)."""
        last = rows[-1]
        step = self.settings.indent * row.size
        return (
            len(rows) > 1
            and (last.box.x0 - last.left) - (row.box.x0 - row.left) >= step
            and not self._beside_capital(rows[0], last)
        )

    def _beside_capital(self, first: Row, row: Row) -> bool:
        """True if the first row opens with a drop capital that indents the row: a single
        letter much larger than the row's, its box reaching down past the row's middle."""
        opening = first.pieces[0]
        letter = opening.runs[0]
        return (
            len(letter.text.strip()) == 1
            and letter.text.strip().isalpha()
            and letter.size >= self.settings.drop_capital * row.size
            and first.page == row.page
            and boxed(opening).y1 > (row.box.y0 + row.box.y1) / 2
        )

    def _indented(self, rows: list[Row], row: Row) -> bool:
        """True if the row is the indented first line of a paragraph: it starts further in
        than the two rows before it, and the row after it is back at the left. In a list
        with hanging indents, only the first line of an entry stands out. A paragraph of one
        line at the left is the first line of such an entry: the row further in goes on
        with it. The paragraph's own first line may be indented too, so it is not one of
        the rows compared with."""
        last = rows[-1]
        if len(rows) < 2:
            return False
        step = self.settings.indent * row.size
        inset = row.box.x0 - row.left
        two_back = self.earlier.get(id(last))
        before = [r for r in (last, two_back) if r and r is not rows[0]]
        after = self.later.get(id(row))
        return all(inset - (r.box.x0 - r.left) >= step for r in before) and (
            after is None or inset - (after.box.x0 - after.left) >= step
        )


def _neighbours(rows: Sequence[Row]) -> tuple[dict[int, Row], dict[int, Row]]:
    """Each row's row read before it and row read after it, by id."""
    earlier = {id(b): a for a, b in itertools.pairwise(rows)}
    later = {id(a): b for a, b in itertools.pairwise(rows)}
    return earlier, later


def _split_word(row: Row, next_row: Row) -> bool:
    """True if the row ends in a word split by a hyphen ("gram-") that the next row goes on
    with in lower case ("mar")."""
    end, start = row.text.rstrip(), next_row.text.lstrip()
    return end[-2:-1].isalpha() and end.endswith("-") and start[:1].islower()


def hyphen_end(row: Row) -> bool:
    """True if the row ends in a hyphen or an en dash (`_HYPHENS`) with no white space
    right before it, after any character: a word, a compound or a range broken over the
    line's end, whatever the next row opens with ("Corona-" "Pandemie", "„Bio“-"
    "Lebensmittel", a range's "1990" and en dash, "2000"). A dash after a space stands
    between words."""
    end = row.text.rstrip()
    before = end[-2:-1]
    return end[-1:] in _HYPHENS and bool(before) and not before.isspace()


def sentence_end(row: Row) -> bool:
    """True if the row ends a sentence: in ".", "!", "?" or ":", or in closing quotes,
    guillemets or brackets right after one (`_CLOSING`, #958). A full stop after a common
    abbreviation or a number ("z. B.", "et al.", "Fig.", "3.") ends none (#945)."""
    text = row.text.rstrip().rstrip(_CLOSING)
    return text.endswith((".", "!", "?", ":")) and not _ABBREVIATION.search(text)


def full_stop(text: str) -> bool:
    """True if the text ends a sentence: in ".", "!" or "?", or in closing quotes,
    guillemets or brackets right after one; not in the full stop of a common abbreviation
    or a number (as `sentence_end`, but a colon ends no sentence here)."""
    text = text.rstrip().rstrip(_CLOSING)
    return text.endswith((".", "!", "?")) and not _ABBREVIATION.search(text)


def abbreviation_end(row: Row) -> bool:
    """True if the row ends in the full stop of a common abbreviation, before any closing
    quotes or brackets ("z. B.", "et al.", "Fig."): no sentence end (#945). A number's full
    stop counts as a sentence's here ("line 9.")."""
    return bool(_ABBREVIATED_WORD.search(row.text.rstrip().rstrip(_CLOSING)))


def ends(row: Row) -> bool:
    """True if the row ends a sentence or a proof, or announces what follows (a colon)."""
    return (
        row.text.rstrip()
        .rstrip(_CLOSING)
        .endswith((".", "!", "?", ":", "\u25a0", "\u220e", "\u25a1"))
    )


def below(upper: Row, lower: Row, settings: LayoutSettings) -> bool:
    """True if the lower row stands under the upper one in the same column of one page."""
    return (
        upper.page == lower.page
        and (upper.left, upper.right) == (lower.left, lower.right)
        and lower.box.y0 > upper.box.y0
        and not same_row(upper.box, lower.box, settings.row_overlap)
    )


def _inside(row: Row, next_row: Row) -> bool:
    """True if the row ends inside a sentence, in a letter, a comma, a semicolon, an open
    bracket or a slash (a link broken at a line's end), and the next row goes on with it in
    lower case: a break there is a line of a motto or a poem, not a new paragraph (#454,
    D-719). A heading, a caption or a list entry starts upper case, a figure or a mark, so it
    is not joined this way; nor is a row ending in a digit (a table's cell, a number), nor
    a list item lettered "i." or "a." ("e.g." and "i.e." go on)."""
    end, start = row.text.rstrip()[-1:], next_row.text.lstrip()
    return (
        (end.isalpha() or end in ",;(/") and start[:1].islower() and not _LETTERED_ITEM.match(start)
    )


def _italic(row: Row) -> bool:
    """True if most of the row's letters are set in italic (a leading upright mark, as an
    affiliation's "1", does not make it upright)."""
    runs = [run for piece in row.pieces for run in piece.runs]
    letters = sum(len(run.text) for run in runs)
    return 2 * sum(len(run.text) for run in runs if run.italic) > letters


def _places(edges: list[float], reach: float) -> list[float]:
    """The distinct places among these edges: edges closer than `reach` to the one before
    them, in order, are one place."""
    found: list[float] = []
    for edge in sorted(edges):
        if not found or edge - found[-1] > reach:
            found.append(edge)
    return found


def _pitch(rows: Sequence[Row], settings: LayoutSettings) -> float:
    """The usual distance from one line to the next, in units of their size."""
    found = [
        min(b.box.y0 - a.box.y0, b.box.y1 - a.box.y1) / a.size
        for a, b in itertools.pairwise(rows)
        if a.size and below(a, b, settings) and abs(a.size - b.size) < settings.same_size * a.size
    ]
    return median(found) if found else 0.0
