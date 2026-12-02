"""Where a document's captures show in one of its audiobooks (#1540, ADR-008 2.1 item 3),
worked out from values, with no file read: the captures and the document's sentence map in
that audiobook, or none when the document has no audiobook now.

A capture holds the printed sentence (its anchor), never a place in one audiobook. It is
found again in the document the audiobook was made from (`markers.locate`) and shown at its
sentence's first piece (#480, #520). None is ever left out (ADR-008): one whose sentence
this audiobook does not read is `not-read`, one whose text the document no longer holds is
`not-found`, and with no audiobook each is `no-audiobook`, in the file's order, so that it
can still be removed and put back (#398).

A sentence holds one capture of each type (ADR-008 2.2 B). That is judged when a capture is
written, in the audiobook at hand (`holder`, `clashes`), or in the document when there is
none (#934): it is no rule of the file, whose anchors are never rewritten, so a new
audiobook that cuts the sentences otherwise may show two of a type on one sentence.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from sci2audio.core import Capture, CaptureType, Document
from sci2audio.web.markers import locate, same_sentence
from sci2audio.web.player import SentenceMap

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
    the order of the chunk each overlaps most (`markers.locate`), captures on one chunk in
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
    (#934): sentences never overlap, so an anchor of its type that overlaps it there, each
    found there first (#955); with no document either, by the anchors' own places."""
    if any(c.anchor == capture.anchor and c.type is capture.type for c in captures):
        return True
    if not isinstance(within, SentenceMap):
        of_kind = [c.anchor for c in captures if c.type is capture.type]
        return same_sentence(capture.anchor, of_kind, within)
    (placed,) = place([capture], within)
    if placed.chunk is None:
        return False
    return holder(captures, within, placed.chunk, capture.type) is not None
