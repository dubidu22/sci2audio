"""Where a document's captures show in one of its audiobooks (#1540, ADR-008 2.1 item 3),
worked out from values, with no file read: the captures and the document's sentence map in
that audiobook (`app.sentences`), or none when the document has no audiobook now. It is in
`app`, where code may combine the document, the read-along and the text steps (ADR-008
2.3): the Listen page, the Captures page and the capture routes place captures with these
functions alone, and the exports order them with the same finder (`finder`).

A capture holds the printed sentence (its anchor), never a place in one audiobook. An
anchor is tied to the text: its sentence's block, its character offsets in that block's
text and the text itself as printed. It is found again in the document the audiobook was
made from (`locate`), so a capture outlives a new audiobook and a changed layout, and shown
at its sentence's first piece (#480, #520). None is ever left out (ADR-008): one whose
sentence this audiobook does not read is `not-read`, one whose text the document no longer
holds is `not-found`, and with no audiobook each is `no-audiobook`, in the file's order, so
that it can still be removed and put back (#398). The stored anchor is never rewritten.

A sentence no longer printed word for word is looked for a second time by its words of three
or more letters (#2465): a newer version reads maths letters an older one missed, and the
one sentence of the document with the same words in the same order is the capture's.

A sentence holds one capture of each type (ADR-008 2.2 B). That is judged when a capture is
written, in the audiobook at hand (`holder`, `clashes`), or in the document when there is
none (#934): it is no rule of the file, whose anchors are never rewritten, so a new
audiobook that cuts the sentences otherwise may show two of a type on one sentence.

A listening position is carried into another audiobook of the document the same way
(#2347): as the anchor of its sentence (`sentence_at`), found again with the capture finder
(`start_of`).
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

from sci2audio.app.audiobook import Bounds, Position
from sci2audio.app.sentences import SentenceMap
from sci2audio.core import Anchor, Capture, CaptureType, Document, Span, SpanError

State = Literal["found", "not-read", "not-found"]


# ---- finding a sentence again ----------------------------------------------------------


def _normal(text: str) -> tuple[str, list[int]]:
    """The text as it reads, with where each of its characters stands in `text`: soft
    hyphens and a hyphen that joins a word across a line end left out, every run of white
    space one space, none at either end."""
    out: list[str] = []
    where: list[int] = []
    at, size = 0, len(text)
    while at < size:
        char = text[at]
        if char == "­":
            at += 1
            continue
        if char == "-" and text[at + 1 : at + 2] == "\n" and text[at + 2 : at + 3].islower():
            at += 2
            continue
        if char.isspace():
            if out and out[-1] != " ":
                out.append(" ")
                where.append(at)
            at += 1
            continue
        out.append(char)
        where.append(at)
        at += 1
    if out and out[-1] == " ":
        out.pop()
        where.pop()
    return "".join(out), where


# A maths letter (U+1D400 to U+1D7FF) is a word of its own, so "𝑃𝑛𝜃" is three single
# letters, not a word of three; a combining accent belongs to the letter before it.
# Matches words of at least `LONG_WORD` base characters, or shorter words with a non-ASCII
# base character (such as a ligature whose compatibility form reaches `LONG_WORD`).
_ACCENTS = "\u0300-\u036f\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f"
_MATHS = "\U0001d400-\U0001d7ff"
LONG_WORD = 3  # letters or digits a word needs to count in the second look (#2465)
_BASE = f"[^\\W_{_MATHS}][{_ACCENTS}]*"
_WORD = re.compile(
    f"(?:{_BASE}){{{LONG_WORD},}}|(?:{_BASE})*[^\\x00-\\x7f\\W_{_MATHS}](?:{_BASE})*"
)
_COMPLEX_WORD = re.compile(f"[{_ACCENTS}]|[^\\x00-\\x7f\\W_{_MATHS}]")
_ASCII_WORD = re.compile(rf"[A-Za-z0-9]{{{LONG_WORD},}}")


def _long_words(text: str) -> list[tuple[str, int, int]]:
    """The words of `text` of at least `LONG_WORD` letters or digits, each without its
    accents and in compatibility form, with where it starts and ends in `text`."""
    if not _COMPLEX_WORD.search(text):
        return [(match.group(), match.start(), match.end()) for match in _ASCII_WORD.finditer(text)]
    out = []
    for match in _WORD.finditer(text):
        word = match.group()
        if word.isascii():
            out.append((word, match.start(), match.end()))
        else:
            bare = unicodedata.normalize("NFKD", word)
            key = "".join(char for char in bare if not unicodedata.combining(char))
            if len(key) >= LONG_WORD:
                out.append((key, match.start(), match.end()))
    return out


def _long_word_keys(text: str) -> list[str]:
    """The keys of `_long_words(text)`, without offsets."""
    if not _COMPLEX_WORD.search(text):
        return _ASCII_WORD.findall(text)
    out: list[str] = []
    for word in _WORD.findall(text):
        if word.isascii():
            out.append(word)
        else:
            bare = unicodedata.normalize("NFKD", word)
            key = "".join(char for char in bare if not unicodedata.combining(char))
            if len(key) >= LONG_WORD:
                out.append(key)
    return out


def _occurrences(hay: str, needle: str) -> list[int]:
    found: list[int] = []
    at = hay.find(needle)
    while at >= 0:
        found.append(at)
        at = hay.find(needle, at + 1)
    return found


class _Finder:
    """Looks for anchors in one document; each block is made readable once."""

    def __init__(self, document: Document) -> None:
        self.texts = [block.text for block in document.blocks]
        self._normal: dict[int, tuple[str, list[int]]] = {}
        self._words: dict[int, list[tuple[str, int, int]]] = {}
        self._word_keys: list[list[str]] = []
        self._index: dict[str, list[tuple[int, int]]] | None = None
        self._joined: tuple[str, list[tuple[int, int]]] | None = None

    def normal(self, block: int) -> tuple[str, list[int]]:
        if block not in self._normal:
            self._normal[block] = _normal(self.texts[block])
        return self._normal[block]

    def find(self, anchor: Anchor) -> tuple[int, int, int] | None:
        """(block, start, end) of the anchor's sentence in this document, or None."""
        found = self.place(anchor)
        return None if found is None else found[0]

    def place(self, anchor: Anchor) -> tuple[tuple[int, int, int], tuple[int, int]] | None:
        """As `find`, and (block, start) of the sentence's first character: a sentence the
        layout now splits is placed in the block holding most of it, but it starts in an
        earlier one, and an export names the page where it starts (#399)."""
        needle = _normal(anchor.text)[0]
        if not needle:
            return None
        count = len(self.texts)
        # 1. the same place, with the same text
        if 0 <= anchor.block < count and anchor.end <= len(self.texts[anchor.block]):
            here = self.texts[anchor.block][anchor.start : anchor.end]
            if _normal(here)[0] == needle:
                return (anchor.block, anchor.start, anchor.end), (anchor.block, anchor.start)
        # 2. the same text in one block, nearest the old block (and its old offset)
        for block in sorted(range(count), key=lambda b: (abs(b - anchor.block), b)):
            hay, where = self.normal(block)
            starts = _occurrences(hay, needle)
            if starts:
                best = min(starts, key=lambda s: abs(where[s] - anchor.start))
                first = where[best]
                return (block, first, where[best + len(needle) - 1] + 1), (block, first)
        # 3. the same text across neighbouring blocks (a sentence the layout now splits)
        found = self._across(anchor, needle)
        if found is not None:
            return found
        # 4. the same words, where only single letters, accents and signs differ (#2465)
        return self._near(needle)

    def words(self, block: int) -> list[tuple[str, int, int]]:
        """The block's long words (`_long_words`), each with its offsets in the block."""
        if block not in self._words:
            text, where = self.normal(block)
            self._words[block] = [
                (key, where[start], where[end - 1] + 1) for key, start, end in _long_words(text)
            ]
        return self._words[block]

    def _near(self, needle: str) -> tuple[tuple[int, int, int], tuple[int, int]] | None:
        """The one stretch of one block whose long words are the needle's, in its order and
        with no other long word between them, from its first to its last; None if no block
        or more than one stretch has them. A newer version reads maths letters an older one
        missed (#2465), so only words of `LONG_WORD` letters or more count: a maths letter,
        an accent or a sign may differ. The whole document is looked in, not the blocks near
        the old one: a newer layout numbers them otherwise (in the paper of #2465 a sentence
        moved by up to 80 blocks), and a second fit anywhere means none, as a wrong place is
        worse than none."""
        keys = _long_word_keys(needle)
        if not keys:
            return None
        if self._index is None:  # built once, and only when an anchor needs it
            built: defaultdict[str, list[tuple[int, int]]] = defaultdict(list)
            self._word_keys = []
            for block in range(len(self.texts)):
                bkeys = _long_word_keys(self.normal(block)[0])
                self._word_keys.append(bkeys)
                for at, key in enumerate(bkeys):
                    built[key].append((block, at))
            self._index = built
        index = self._index
        rarest = min(range(len(keys)), key=lambda n: len(index.get(keys[n], ())))
        fits: list[tuple[int, int]] = []
        size = len(keys)
        for block, at in index.get(keys[rarest], ()):
            first = at - rarest
            if first >= 0 and self._word_keys[block][first : first + size] == keys:
                fits.append((block, first))
        if len(fits) != 1:
            return None
        ((block, first),) = fits
        words = self.words(block)
        start, end = words[first][1], words[first + size - 1][2]
        return (block, start, end), (block, start)

    def _across(
        self, anchor: Anchor, needle: str
    ) -> tuple[tuple[int, int, int], tuple[int, int]] | None:
        if self._joined is None:
            hay: list[str] = []
            owner: list[tuple[int, int]] = []  # per character of the joined text: (block, raw)
            for block in range(len(self.texts)):
                text, where = self.normal(block)
                if not text:
                    continue
                if hay:
                    hay.append(" ")
                    owner.append((-1, -1))
                hay.extend(text)
                owner.extend((block, raw) for raw in where)
            self._joined = ("".join(hay), owner)
        joined, owner = self._joined
        starts = _occurrences(joined, needle)
        if not starts:
            return None
        start = min(
            starts,
            key=lambda s: (abs(owner[s][0] - anchor.block), owner[s][0], owner[s][1]),
        )
        stretch = [o for o in owner[start : start + len(needle)] if o[0] >= 0]
        shares: dict[int, list[int]] = {}
        for block, raw in stretch:
            shares.setdefault(block, []).append(raw)
        block = max(shares, key=lambda b: (len(shares[b]), -b))
        raws = shares[block]
        return (block, raws[0], raws[-1] + 1), stretch[0]


def finder(document: Document) -> Callable[[Anchor], tuple[int, int] | None]:
    """Where an anchor's sentence starts in `document` now, as (block, offset), or None:
    found as `locate` finds it, so an export (#399) orders captures as the pages place them
    and names the page where each sentence starts."""
    places = _Finder(document)

    def start(anchor: Anchor) -> tuple[int, int] | None:
        found = places.place(anchor)
        return None if found is None else found[1]

    return start


def locate[T](
    items: Sequence[T], anchor: Callable[[T], Anchor], document: Document, spans: Sequence[Span]
) -> list[tuple[T, int | None, State]]:
    """Each item, by its anchor, where this audiobook reads it (`spans`: the read-along's
    chunks, in order), in reading order: found ones by their chunk, then those whose text
    this audiobook does not read, then those not found, each group in the given order. The
    sentence shown is the chunk that overlaps the found place most (the first on a tie).
    No item is ever left out."""
    finder = _Finder(document)
    by_block: dict[int, list[tuple[int, Span]]] = {}
    for number, span in enumerate(spans):
        if span.start < span.end:
            by_block.setdefault(span.block, []).append((number, span))
    found: list[tuple[int, int, tuple[T, int | None, State]]] = []
    unread: list[tuple[T, int | None, State]] = []
    lost: list[tuple[T, int | None, State]] = []
    for order, item in enumerate(items):
        where = finder.find(anchor(item))
        if where is None:
            lost.append((item, None, "not-found"))
            continue
        block, start, end = where
        best, most = None, 0
        for number, span in by_block.get(block, ()):
            overlap = min(end, span.end) - max(start, span.start)
            if overlap > most:
                best, most = number, overlap
        if best is None:
            unread.append((item, None, "not-read"))
        else:
            found.append((best, order, (item, best, "found")))
    found.sort(key=lambda entry: (entry[0], entry[1]))
    return [entry[2] for entry in found] + unread + lost


def same_sentence(anchor: Anchor, others: Sequence[Anchor], document: Document | None) -> bool:
    """Whether one of `others` stands on the sentence `anchor` stands on, with no audiobook
    to place them in (#934): two anchors that overlap in one block count as one sentence,
    whatever their offsets. Sentences never overlap, but a pane item's anchor may span two
    (its caption's bare label and the next, #2470), so a Quote on the label's sentence alone
    counts as on the item's: accepted, as an audiobook judges by the sentence a capture is
    placed at. Each is found in `document` first, as its text may have moved; one not found
    there is no sentence of it. Without a document, their own places count."""
    finder = None if document is None else _Finder(document)

    def where(item: Anchor) -> tuple[int, int, int] | None:
        return (item.block, item.start, item.end) if finder is None else finder.find(item)

    here = where(anchor)
    if here is None:
        return False
    block, start, end = here
    for other in others:
        there = where(other)
        if there is not None and there[0] == block and min(end, there[2]) > max(start, there[1]):
            return True
    return False


# ---- placing ----------------------------------------------------------------------------

Placement = Literal["found", "not-read", "not-found", "no-audiobook"]


@dataclass(frozen=True)
class Placed:
    """A capture, the first chunk of the sentence it shows at (None unless `found`), and
    its placement."""

    capture: Capture
    chunk: int | None
    placement: Placement


def place(captures: Sequence[Capture], sentences: SentenceMap | None) -> list[Placed]:
    """Every capture placed in the audiobook of `sentences`. The found ones come first, in
    the order of the chunk each overlaps most (`locate`), captures on one chunk in
    the given order, and each is then shown at its sentence's first chunk: so on a sentence
    read in several pieces they follow the piece they overlap most, not the given order.
    Then those not read, then those not found, each in the given order. With no sentence
    map, every one is `no-audiobook`, in the given order."""
    if sentences is None:
        return [Placed(capture, None, "no-audiobook") for capture in captures]
    found = locate(captures, lambda c: c.anchor, sentences.document, sentences.spans)
    return [
        Placed(capture, None if chunk is None else sentences.first(chunk), where)
        for capture, chunk, where in found
    ]


def holder(
    captures: Sequence[Capture], sentences: SentenceMap, chunk: int, kind: CaptureType
) -> Capture | None:
    """The capture of `kind` that holds the sentence chunk `chunk` is a piece of, if any: of
    those placed at that sentence, the first. The sentence is the one the page showed at
    `chunk`, not where an anchor would be found again, so a mark pressed on any piece
    answers the mark the page shows there."""
    first = sentences.first(chunk)
    of_kind = [c for c in captures if c.type is kind]
    return next((p.capture for p in place(of_kind, sentences) if p.chunk == first), None)


def clashes(
    capture: Capture, captures: Sequence[Capture], within: SentenceMap | Document | None
) -> bool:
    """Whether `capture`, put back among `captures`, would give its sentence a second
    capture of its type. One with its very anchor and type always would. Else it is judged
    in the audiobook of a sentence map: the holder of the sentence it is placed at, none if
    this audiobook does not read it or its text is gone; with no audiobook, in the document
    (#934): an anchor of its type that overlaps it there, each found there first (#955),
    which a pane item's anchor over two sentences may do (#2470, `same_sentence`); with no
    document either, by the anchors' own places."""
    if any(c.anchor == capture.anchor and c.type is capture.type for c in captures):
        return True
    if not isinstance(within, SentenceMap):
        of_kind = [c.anchor for c in captures if c.type is capture.type]
        return same_sentence(capture.anchor, of_kind, within)
    (placed,) = place([capture], within)
    if placed.chunk is None:
        return False
    return holder(captures, within, placed.chunk, capture.type) is not None


# ---- the sentence a figures pane item is captured at (#2470) ----------------------------
# An item of the figures pane (a figure, table, formula or code block) is captured as the
# sentence that names it: its caption's first sentence the voice reads, else its own
# (#2342). A caption opening with a sentence that is only its label ("Fig. 2.") runs on to
# the next sentence, so the quote both names its figure and says something. The page's data
# and the capture route both ask `item_sentences`, so they never disagree.


@dataclass(frozen=True)
class ItemSentence:
    """Where a pane item's capture stands: `chunk`, the first chunk of the sentence the
    capture shows at (as `place` places `anchor`); `opens`, the first chunk of the sentence
    the anchor starts in, mostly `chunk`; and the anchor itself."""

    chunk: int
    opens: int
    anchor: Anchor


def item_sentences(sentences: SentenceMap, blocks: Iterable[int]) -> dict[int, ItemSentence]:
    """The sentence each item of `blocks` (placeholder blocks of the document) is captured
    at, by block. The captions that describe it are looked at first, in document order, then
    the item's own block: the first of them the audiobook reads a sentence of gives the
    anchor, its first read sentence. One that holds no letter or digit beyond the block's
    label runs on, from the same start, to the end of the first read sentence of the block
    that does; a caption that is only its label keeps the label. An item none of whose
    blocks is read (a picture with neither text nor caption, an item skipped silently that
    has no caption), and a block that is no item, is left out."""
    document = sentences.document
    count = len(document.blocks)
    captions: dict[int, list[int]] = {}
    for number, block in enumerate(document.blocks):
        if block.describes is not None:
            captions.setdefault(block.describes, []).append(number)
    read = _read_sentences(sentences)
    anchors: dict[int, tuple[int, Anchor]] = {}
    for item in dict.fromkeys(blocks):
        if not 0 <= item < count or not document.blocks[item].is_placeholder:
            continue
        for block in (*captions.get(item, ()), item):
            if read.get(block):
                anchors[item] = _item_anchor(sentences, block, read[block])
                break
    placed = locate(list(anchors.items()), lambda entry: entry[1][1], document, sentences.spans)
    found: dict[int, ItemSentence] = {}
    for (item, (opens, anchor)), chunk, _ in placed:
        if chunk is not None:
            found[item] = ItemSentence(sentences.first(chunk), opens, anchor)
    return {item: found[item] for item in anchors if item in found}


def _read_sentences(sentences: SentenceMap) -> dict[int, list[int]]:
    """By block, the first chunks of the sentences read in it, in reading order: those that
    start in it and lie in it whole, so a sentence's anchor is its own text."""
    chunks = sentences.readalong.chunks
    out: dict[int, list[int]] = {}
    for number, chunk in enumerate(chunks):
        span = chunk.span
        first = sentences.first(number)
        if span.start >= span.end or first != number:
            continue
        pieces = chunks[first : sentences.lasts[number] + 1]
        if any(piece.span.block != span.block for piece in pieces):
            continue
        try:
            sentences.anchor(number)
        except SpanError:
            continue
        out.setdefault(span.block, []).append(number)
    return out


def _item_anchor(sentences: SentenceMap, block: int, firsts: list[int]) -> tuple[int, Anchor]:
    """The first chunk of the block's first read sentence and the item's anchor there."""
    opens = firsts[0]
    head = sentences.anchor(opens)
    label = "".join(sentences.document.blocks[block].label.split())
    if _says_more(head.text, label):
        return opens, head
    for first in firsts[1:]:
        tail = sentences.anchor(first)
        text = sentences.document.blocks[block].text[head.start : tail.end]
        # the whole run is asked too: the label itself may be cut ("Fig." and "1.")
        if tail.end > head.end and _says_more(tail.text, "") and _says_more(text, label):
            return opens, Anchor(block, head.start, tail.end, text)
    return opens, head


def _says_more(text: str, label: str) -> bool:
    """Whether `text` holds a letter or digit beyond `label`, white space left out of both;
    the label's beginning alone does not."""
    bare = "".join(text.split())
    if label.startswith(bare):
        return False
    if label:
        bare = bare.replace(label, "", 1)
    return any(char.isalnum() for char in bare)


# ---- a listening position in another audiobook (#2347) ---------------------------------
# A Regenerate replaces the book a position was saved in (#2344): the position is kept as
# its sentence's anchor in the old book and found again by it in the new one, so the
# listener lands on the sentence they were in, not on whatever the new book reads at the
# old time. None from either sends the caller to the chapter and time (decision 6).


def sentence_at(position: Position, old: SentenceMap) -> Anchor | None:
    """The anchor of the sentence `position` is in, in the audiobook of `old` (its chapter
    and time alone count): the sentence of the last chunk of its chapter that reads text
    and starts at or before its time, so a pause, a gap or the end of a chapter belongs to
    the sentence read before it. None if the position does not fit this audiobook, comes
    before its chapter's first text, or its sentence has no anchor of its own: one the
    document does not hold (SpanError), or one whose pieces lie in more than one block,
    whose span `SentenceMap.sentence` builds from the first block and the last piece's end
    (a silent piece joined to the sentence before it, `sentence_starts`), so it is not that
    sentence's text."""
    data = old.readalong
    if not Bounds.of(data).fits(position):
        return None
    here = None
    for number, chunk in enumerate(data.chunks):
        span = chunk.span
        if (
            chunk.chapter == position.chapter
            and span.start < span.end
            and chunk.start <= position.time
        ):
            here = number
    if here is None:
        return None
    pieces = data.chunks[old.first(here) : old.lasts[here] + 1]
    if len({piece.span.block for piece in pieces}) > 1:
        return None
    try:
        return old.anchor(here)
    except SpanError:
        return None


def start_of(anchor: Anchor, new: SentenceMap) -> Position | None:
    """Where the sentence of `anchor` starts in the audiobook of `new`: the read-along
    chapter and start time of its first piece. It is found as a capture with that anchor
    is (`locate`), so a sentence the layout moved, cut or printed twice lands where the
    Captures page shows it. None if the document no longer holds its text (`not-found`)
    or this audiobook does not read it (`not-read`)."""
    ((_, chunk, _),) = locate([anchor], lambda a: a, new.document, new.spans)
    if chunk is None:
        return None
    first = new.readalong.chunks[new.first(chunk)]
    return Position(first.chapter, first.start)
