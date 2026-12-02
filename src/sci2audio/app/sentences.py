"""A document's sentences in one audiobook, the sentence map (#1540, #480, #520): the
read-along's chunks grouped into the sentences the Listen page shows, once, from the
laid-out document and the read-along alone. The player's view, the capture routes and both
capture pages use the one value, so the page, the player and the captures never group the
chunks differently. It is in `app`, where code may combine the document, the read-along and
the text steps (ADR-008 2.3), so the exports and the command line can use it without the
web layer; nothing here reads a file.
"""

from __future__ import annotations

from dataclasses import dataclass

from sci2audio.core import Anchor, Document, Span, SpanError
from sci2audio.output import ReadAlong
from sci2audio.textprep import unspoken


def sentence_starts(readalong: ReadAlong, document: Document) -> list[int]:
    """For each chunk, the first chunk of the sentence it is a piece of (#480): itself, unless
    the read-along says it `joins` the chunk before it and the page can show the two as one,
    which is when both read text of the same block, the chunk before is the one the page
    draws just before it there, and neither is skipped as empty or overlapping (as the
    Listen page's view in `web.player` skips them). Any other `joins` is ignored, so a
    hand-made or broken file can't make the page, the captures and the player group the
    chunks differently.

    A chunk whose span says nothing (`silent_chunks`: a lone "-" of an audiobook made
    before #652) leads the sentence after it in its block when it opens it
    (`leading_chunks`, #869), as the page draws it; any other is a piece of the sentence
    before it in its chapter; a run of them that opens a chapter leads the sentence after
    it. So Previous and Next never stop inside a sentence the page shows as one."""
    chunks = readalong.chunks
    silent = silent_chunks(document, readalong)
    leaders = leading_chunks(readalong, silent)
    kept_before: dict[int, int | None] = {}  # a drawn chunk -> the drawn chunk before it
    by_block: dict[int, list[int]] = {}
    for n, chunk in enumerate(chunks):
        by_block.setdefault(chunk.span.block, []).append(n)
    for numbers in by_block.values():
        position = 0
        last: int | None = None
        for n in sorted(numbers, key=lambda n: (chunks[n].span.start, n)):
            span = chunks[n].span
            if span.start == span.end or span.start < position or n in silent:
                continue
            kept_before[n] = last
            last, position = n, span.end
    starts: list[int] = []
    leading = False  # every chunk of the chapter so far says nothing (#652)
    for n, chunk in enumerate(chunks):
        follows = chunk.joins and n > 0 and n in kept_before and kept_before[n] == n - 1
        same_chapter = n > 0 and chunks[n - 1].chapter == chunk.chapter
        if same_chapter and (leading or n - 1 in leaders or (n in silent and n not in leaders)):
            # ends the silent run that opens the chapter, is led by the marker before it,
            # or says nothing and leads nothing
            follows = True
        leading = n in silent and (leading or not same_chapter)
        starts.append(starts[n - 1] if follows else n)
    return starts


@dataclass(frozen=True)
class SentenceMap:
    """A document's sentences in one audiobook (#1540): the read-along's chunks grouped by
    `sentence_starts`, once, for the player's view and the captures alike, so they never
    group them differently. `spans` are the chunks' spans in order; `firsts` holds each
    chunk's sentence by its first piece; `lasts` the last piece of each chunk's sentence.
    Built by `sentence_map`."""

    document: Document
    readalong: ReadAlong
    spans: tuple[Span, ...]
    firsts: tuple[int, ...]
    lasts: tuple[int, ...]

    def first(self, chunk: int) -> int:
        """The first piece of the sentence chunk `chunk` is a piece of."""
        return self.firsts[chunk]

    def sentence(self, chunk: int) -> Span:
        """The whole sentence chunk `chunk` is a piece of: from its first piece's start to its
        last piece's end (#480). SpanError for a chunk that is no piece of a sentence: none of
        this audiobook, one that reads no text (a pause), or a sentence the document has
        not."""
        chunks = self.readalong.chunks
        if not 0 <= chunk < len(chunks) or chunks[chunk].span.start >= chunks[chunk].span.end:
            raise SpanError(f"chunk {chunk} is no piece of a sentence")
        head, tail = chunks[self.firsts[chunk]].span, chunks[self.lasts[chunk]].span
        span = Span(head.block, head.start, tail.end)
        self.document.check_span(span)
        return span

    def anchor(self, chunk: int) -> Anchor:
        """The anchor of the sentence chunk `chunk` is a piece of: its printed text. SpanError
        as `sentence`."""
        span = self.sentence(chunk)
        text = self.document.blocks[span.block].text[span.start : span.end]
        return Anchor(span.block, span.start, span.end, text)


def sentence_map(document: Document, readalong: ReadAlong) -> SentenceMap:
    """The sentences of `document` in the audiobook `readalong` reads. Never raises: a chunk
    that is no piece of a sentence is refused when it is asked for."""
    firsts = sentence_starts(readalong, document)
    last_of: dict[int, int] = {}
    for n, first in enumerate(firsts):
        last_of[first] = n
    return SentenceMap(
        document,
        readalong,
        tuple(chunk.span for chunk in readalong.chunks),
        tuple(firsts),
        tuple(last_of[first] for first in firsts),
    )


def silent_chunks(document: Document, readalong: ReadAlong) -> frozenset[int]:
    """The chunks whose span holds text with nothing to speak (#652): a lone "-", a bullet
    or a bracket an audiobook made before the cutter left them out. A placeholder's chunk
    never is: it may read a notice for printed text of only brackets ("{ }"). Spans are
    checked by the caller (`document.check_span`); one outside its block is not silent."""
    out = set()
    for n, chunk in enumerate(readalong.chunks):
        span = chunk.span
        if span.start < span.end and 0 <= span.block < len(document.blocks):
            block = document.blocks[span.block]
            if (
                not block.is_placeholder
                and span.end <= len(block.text)
                and unspoken(block.text[span.start : span.end])
            ):
                out.add(n)
    return frozenset(out)


def leading_chunks(readalong: ReadAlong, silent: frozenset[int]) -> frozenset[int]:
    """The silent chunks that lead the sentence after them (#869), as the cutter has put a
    list marker with the item it opens since #855: the next chunk is in the same block and
    chapter, the page draws it right after this one there (empty and overlapping spans
    are not drawn), and it has something to say or leads in turn. The Listen page's view in
    `web.player` and `sentence_starts` both follow this one rule, so the highlight and
    Previous, Next and the captures never put such a chunk in different sentences."""
    chunks = readalong.chunks
    by_block: dict[int, list[int]] = {}
    for n, chunk in enumerate(chunks):
        by_block.setdefault(chunk.span.block, []).append(n)
    after: dict[int, int] = {}  # a chunk drawn or silent -> the next such in its block
    for numbers in by_block.values():
        position = 0
        last: int | None = None
        for n in sorted(numbers, key=lambda n: (chunks[n].span.start, n)):
            span = chunks[n].span
            if span.start == span.end or span.start < position:
                continue
            if last is not None:
                after[last] = n
            last = n
            if n not in silent:
                position = span.end
    out: set[int] = set()
    for n in sorted(silent, reverse=True):
        follower = n + 1
        if (
            after.get(n) == follower
            and chunks[follower].chapter == chunks[n].chapter
            and (follower not in silent or follower in out)
        ):
            out.add(n)
    return frozenset(out)
