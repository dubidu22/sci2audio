"""Where a document's captures show in one of its audiobooks (#1540, ADR-008 2.1 item 3),
worked out from values, with no file read: the captures and the document's sentence map in
that audiobook, or none when the document has no audiobook now.

A capture holds the printed sentence (its anchor), never a place in one audiobook. It is
found again in the document the audiobook was made from (`markers.locate`) and shown at its
sentence's first piece (#480, #520). None is ever left out (ADR-008): one whose sentence
this audiobook does not read is `not-read`, one whose text the document no longer holds is
`not-found`, and with no audiobook each is `no-audiobook`, in the file's order, so that it
can still be removed and put back (#398).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from sci2audio.core import Capture
from sci2audio.web.markers import locate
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
