"""The reading document the layout stage builds from the extracted content (D-63).

Layout decides the reading order, groups the extracted items into `Block`s, gives each a
kind and builds the `Section` tree. Every extracted item ends up in exactly one block, so
nothing is lost silently; page furniture is a block kind that a text step removes with a
marked edit (TP-01). After layout nothing changes the document: text steps point into it
with `Span`s, so the original stays available for read-along and the "what changed" report.
"""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from sci2audio.core.content import Content


class SpanError(ValueError):
    """A span that does not lie inside the text of its block."""


class BlockKind(StrEnum):
    """What a block is. Tables, formulas, figures (D-55) and code blocks (D-542) are
    placeholders: a short notice is read instead of their text."""

    PARAGRAPH = "paragraph"
    HEADING = "heading"
    FOOTNOTE = "footnote"
    CAPTION = "caption"
    LIST_ITEM = "list_item"
    FURNITURE = "furniture"  # running heads, page and line numbers, side stamps
    TABLE = "table"
    FORMULA = "formula"
    FIGURE = "figure"  # images, charts, diagrams
    CODE = "code"  # a program listing (D-542)


PLACEHOLDER_KINDS = frozenset(
    {BlockKind.TABLE, BlockKind.FORMULA, BlockKind.FIGURE, BlockKind.CODE}
)

# kinds that can carry a printed label (#21): a heading number, footnote mark, caption
# label, formula number or list marker; a table or figure is named by its caption
LABELLED_KINDS = frozenset(
    {
        BlockKind.HEADING,
        BlockKind.FOOTNOTE,
        BlockKind.CAPTION,
        BlockKind.FORMULA,
        BlockKind.LIST_ITEM,
    }
)


class FurnitureRole(StrEnum):
    """What a furniture block is (#31), named as in the corpus truth files."""

    PAGE_NUMBER = "page-number"
    RUNNING_HEAD = "running-head"  # a line repeated at the top or foot of pages
    FOOTER = "footer"  # a one-off venue or licence line
    SIDE_STAMP = "side-stamp"  # e.g. the arXiv id along the margin
    LINE_NUMBER = "line-number"
    CONTENTS = "contents"  # a printed table of contents
    SIDEBAR = "sidebar"  # e.g. the JOSS metadata column


@dataclass(frozen=True)
class Part:
    """An extracted item a block is made of, and where its text starts in the block's text."""

    item: str  # id of a TextLine, Picture or Drawing in the content
    start: int = 0


@dataclass(frozen=True)
class Block:
    """One unit of the reading order: its kind, its text and the items it came from.

    The text is the block's lines joined by line breaks, as layout found them; joining
    hyphenated words is a text step (TP-02). A placeholder's text is whatever text its items
    hold, possibly none; a text step proposes the spoken notice that replaces it (D-55).
    """

    kind: BlockKind
    text: str
    parts: tuple[Part, ...] = ()  # in reading order, starts not decreasing
    describes: int | None = None  # a caption: index of the table, formula or figure block
    role: FurnitureRole | None = None  # furniture: what it is, if known
    # the identifier printed with the block, as printed and found in its text: "2.1"
    # (heading), "*" (footnote mark), "Table 2" (caption), "12" (formula number, without
    # brackets), "(a)" (list marker); "" when none is printed
    label: str = ""

    def __post_init__(self) -> None:
        starts = [part.start for part in self.parts]
        if starts != sorted(starts) or (
            starts and not 0 <= starts[0] <= starts[-1] <= len(self.text)
        ):
            raise ValueError(f"part starts must increase within the text, got {starts}")
        if self.describes is not None and self.kind is not BlockKind.CAPTION:
            raise ValueError(f"only a caption describes another block, not a {self.kind}")
        if self.role is not None and self.kind is not BlockKind.FURNITURE:
            raise ValueError(f"only furniture has a furniture role, not a {self.kind}")
        if self.label:
            self._check_label()

    def _check_label(self) -> None:
        if self.kind not in LABELLED_KINDS:
            raise ValueError(f"a {self.kind} carries no label, got {self.label!r}")
        if self.label != self.label.strip() or len(self.label.splitlines()) != 1:
            raise ValueError(f"a label is one trimmed line, got {self.label!r}")
        if self.label not in self.text:
            raise ValueError(f"label {self.label!r} is not printed in the block's text")

    @property
    def is_placeholder(self) -> bool:
        """True for tables, formulas, figures and code blocks, which are not read out."""
        return self.kind in PLACEHOLDER_KINDS

    def part_at(self, offset: int) -> Part | None:
        """The part whose text holds the character at `offset` (read-along), if any."""
        found = None
        for part in self.parts:
            if part.start <= offset:
                found = part
        return found


@dataclass(frozen=True)
class Span:
    """Characters `start` up to (not including) `end` of block number `block`.

    An empty span (start == end) marks a position, e.g. where a pause goes.
    """

    block: int  # index into Document.blocks
    start: int
    end: int

    def __post_init__(self) -> None:
        if not 0 <= self.start <= self.end or self.block < 0:
            raise SpanError(f"span needs block >= 0 and 0 <= start <= end, got {self}")


@dataclass(frozen=True)
class Section:
    """A heading and the blocks under it: blocks `start` up to (not including) `end`.

    Children lie inside their parent, in order and without overlap. `publisher` marks
    front matter about the edition (a cover, an imprint, the issue's contents) that the file's
    outline names but no printed heading starts: such a section starts at its page's first
    block and holds no heading (#456).
    """

    title: str
    level: int  # 1 = top level
    start: int
    end: int
    children: tuple[Section, ...] = ()
    publisher: bool = False  # the publisher's front matter, found through the outline (#456)

    def __post_init__(self) -> None:
        if self.level < 1 or not 0 <= self.start <= self.end:
            raise ValueError(f"section {self.title!r} needs level >= 1 and start <= end")
        _check_ranges(self.children, self.start, self.end, f"section {self.title!r}")
        if any(child.level <= self.level for child in self.children):
            raise ValueError(f"children of section {self.title!r} must have a deeper level")


def _check_ranges(sections: tuple[Section, ...], start: int, end: int, where: str) -> None:
    position = start
    for section in sections:
        if section.start < position or section.end > end:
            raise ValueError(f"{where}: section {section.title!r} overlaps or lies outside")
        position = section.end


@dataclass(frozen=True)
class PageStart:
    """Where a printed page starts in the reading document (#135): the page's label as
    printed ("xii", "47") and the place of its first character, a block's index and the
    characters of that block's text before it. Made from the file's page markers
    (`Document.page_starts`)."""

    label: str
    block: int  # index into Document.blocks
    offset: int

    def __post_init__(self) -> None:
        if not self.label or self.block < 0 or self.offset < 0:
            raise ValueError(f"a page start needs a label, block >= 0 and offset >= 0, got {self}")


def printed_page_at(starts: Sequence[PageStart], block: int, offset: int) -> str:
    """The printed page that holds the character at `offset` of block `block`: the label of
    the last of `starts` (in reading order, as `Document.page_starts` gives them) at or
    before it; "" before the first one and where there are none."""
    places = [(start.block, start.offset) for start in starts]
    found = bisect_right(places, (block, offset))
    return starts[found - 1].label if found else ""


class LanguageSource(StrEnum):
    """Where a document's language came from (D-494)."""

    SETTING = "setting"  # the person chose it for the job
    FILE = "file"  # the file states it
    TEXT = "text"  # guessed from the text (the file states none, or states the other one, D-496)
    FALLBACK = "fallback"  # nothing stated and the text did not tell: English


# the languages layout can tell apart by their text (D-495)
GUESSED_LANGUAGES = ("en", "de")


@dataclass(frozen=True)
class LanguageGuess:
    """What the text says about its language: how many of its words are common German and
    common English words (articles, pronouns, conjunctions and the like), and the language
    they point to, or "" when they don't point clearly to one (D-495)."""

    language: str  # "en", "de", or "" when the text does not tell
    words: int  # words looked at
    german: int  # common German words among them
    english: int  # common English words among them

    def __post_init__(self) -> None:
        if self.language and self.language not in GUESSED_LANGUAGES:
            raise ValueError(f"a guess is one of {GUESSED_LANGUAGES} or '', not {self.language!r}")
        if min(self.words, self.german, self.english) < 0:
            raise ValueError("a language guess cannot count fewer than no words")
        if self.german + self.english > self.words:
            raise ValueError(f"{self.german} + {self.english} common words in {self.words} words")


@dataclass(frozen=True)
class Document:
    """The extracted content in reading order: blocks, sections, and the content itself."""

    content: Content
    language: str  # BCP 47 tag, e.g. "en" or "en-GB"
    blocks: tuple[Block, ...]
    sections: tuple[Section, ...] = ()
    # the page label each page prints ("39", "xii"; "" where it prints none), page by
    # page; empty when not known
    page_labels: tuple[str, ...] = ()
    # where `language` came from and what the text said about it (D-494); None when not
    # recorded (a document built by hand, a job saved before v1.1)
    language_source: LanguageSource | None = None
    language_guess: LanguageGuess | None = None  # set whenever the text was looked at
    # the title page 1 prints, where the file states none (#2849); "" when none was found, and
    # in a document saved before v1.7
    title: str = ""

    def __post_init__(self) -> None:
        if not self.language:
            raise ValueError("document language must be set, e.g. 'en'")
        self._check_language()
        used = Counter(part.item for block in self.blocks for part in block.parts)
        known = self.content.items().keys()
        if unknown := sorted(used.keys() - known):
            raise ValueError(f"blocks point at items the content doesn't have: {unknown}")
        if missing := sorted(known - used.keys()):
            raise ValueError(f"items in no block (nothing may be lost): {missing}")
        if doubled := sorted(item for item, n in used.items() if n > 1):
            raise ValueError(f"items in more than one block: {doubled}")
        for index, block in enumerate(self.blocks):
            target = block.describes
            if target is not None and not (
                0 <= target < len(self.blocks) and self.blocks[target].is_placeholder
            ):
                raise ValueError(f"caption {index} must describe a table, formula or figure")
        _check_ranges(self.sections, 0, len(self.blocks), "document")
        pages = len(self.content.pages)
        if self.page_labels and len(self.page_labels) != pages:
            raise ValueError(f"{len(self.page_labels)} page labels for {pages} pages")

    def _check_language(self) -> None:
        primary = self.language.split("-")[0].lower()
        guess = self.language_guess
        if self.language_source is LanguageSource.TEXT and (
            guess is None or guess.language != primary
        ):
            raise ValueError(f"language {self.language!r} is not what the text was guessed as")
        if self.language_source is LanguageSource.FALLBACK and self.language != "en":
            raise ValueError(
                f"a document whose text did not tell is read as 'en', not {self.language!r}"
            )

    def page_label(self, number: int) -> str:
        """The label printed on page `number` (counted from 1), or "" if none is known.

        Raise ValueError for a page the document doesn't have.
        """
        if not 1 <= number <= len(self.content.pages):
            raise ValueError(f"page {number} is not in 1..{len(self.content.pages)}")
        return self.page_labels[number - 1] if self.page_labels else ""

    def page_starts(self) -> tuple[PageStart, ...]:
        """Where each printed page starts that the file marks in its text (an EPUB's page
        markers, #135), in reading order; empty for a file without markers. A marker after
        the last item of its page starts its printed page at the block after it, and none
        when no block follows."""
        if not any(page.markers for page in self.content.pages):
            return ()
        places = {
            part.item: (index, part.start)
            for index, block in enumerate(self.blocks)
            for part in block.parts
        }
        found = []
        last = -1  # the last block holding an item of the pages so far
        for page in self.content.pages:
            on_page = [places[item.id][0] for item in (*page.lines, *page.pictures, *page.drawings)]
            last = max([last, *on_page])
            for marker in page.markers:
                if not marker.item:
                    block, offset = last + 1, 0
                else:
                    block, start = places[marker.item]
                    offset = min(start + marker.offset, len(self.blocks[block].text))
                if block < len(self.blocks):
                    found.append(PageStart(marker.label, block, offset))
        found.sort(key=lambda start: (start.block, start.offset))
        return tuple(found)

    def check_span(self, span: Span) -> None:
        """Raise SpanError unless the span lies inside the text of its block."""
        if span.block >= len(self.blocks):
            raise SpanError(f"{span} points at block {span.block}; there are {len(self.blocks)}")
        if span.end > len(self.blocks[span.block].text):
            length = len(self.blocks[span.block].text)
            raise SpanError(f"{span} ends after the block's text ({length} characters)")

    def text_of(self, span: Span) -> str:
        """The original text a span covers."""
        self.check_span(span)
        return self.blocks[span.block].text[span.start : span.end]
