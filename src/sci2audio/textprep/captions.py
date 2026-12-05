"""A pause after a caption label printed on a line of its own (#1781).

IEEE prints a table's label on a line of its own and its title on the line below, with no
punctuation between them ("TABLE I", then "Heading Numbers in Three Common Styles"); layout
makes both one caption (#1765). Read as printed, the label runs into the title. This step
proposes a marked colon after the label (D-57), so it is heard the way "Table 2:" is: after
any caption whose label stands first and alone on its line, with the title on a later line
opening with a letter, a digit, an opening bracket or an opening quote. Where a full stop,
colon or other mark stands between them, the mark gives the pause, and nothing changes.

A colon rather than a pause edit (#1792): the voice makes its own colon pause, while a pause
edit ends the utterance and adds the voice's silence at both ends to it, measured with
Kokoro at 1.3 s in English and 0.9 s in German, against 0.25 s and 0.06 s after "Table 2:".

Both runs read it alike: a second run's caption prints its label as the first run read it,
with the colon after it ("TABLE 1:"), so the colon gives the pause and nothing is added.
"""

from __future__ import annotations

import re
import unicodedata

from sci2audio.core import BlockKind, Document, Edit, EditKind, Span
from sci2audio.textprep.steps import Category, Stage, StepContext, TextStep

# the rest of the label's line, blank, then the line break and the title's first character
_TITLE_BELOW = re.compile(r"[^\S\n]*\n\s*(\S)")
# a title opening with one of these has no punctuation between it and the label
_OPENING = frozenset({"Ps", "Pi"})


class CaptionPauseStep(TextStep):
    """Colon after a caption label printed on a line of its own above its title."""

    id = "caption-pauses"
    languages = ("en", "de")
    category = Category.TABLES_AND_FIGURES
    stage = Stage.INLINE

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        edits = []
        for index, block in enumerate(document.blocks):
            label = block.label
            if block.kind is not BlockKind.CAPTION or not label:
                continue
            if not block.text.startswith(label):
                continue
            title = _TITLE_BELOW.match(block.text, len(label))
            if title is None or not _opens_a_title(title.group(1)):
                continue
            edits.append(
                Edit(
                    Span(index, len(label), len(label)),
                    EditKind.REPLACE,
                    reason="caption label on its own line: read as 'Table 2:'",
                    step=self.id,
                    replacement=":",
                )
            )
        return edits


def _opens_a_title(char: str) -> bool:
    """True unless the character is a mark that already gives the pause (".", ":", a dash)."""
    if char in "\"'":
        return True  # a straight quote opens the title as a curly one does
    category = unicodedata.category(char)
    return not category.startswith("P") or category in _OPENING
