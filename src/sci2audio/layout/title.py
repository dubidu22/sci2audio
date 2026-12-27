"""The document's title as page 1 prints it, for a file that states none (#2849).

A PDF made with Word often has no title in its metadata, and its audiobook was then named
after the file ("bartmann"). The title is what page 1 sets largest above the first heading:
one paragraph of at least two words, clearly larger than the body text. Two paragraphs of
that size, or a page of one size, name nothing. A note's mark in the title is set smaller, or
is a sign after it, and is left out.
"""

import re
from collections.abc import Sequence

from sci2audio.core import Block, BlockKind, Content, Section
from sci2audio.layout.headings import block_style, title
from sci2audio.layout.settings import LayoutSettings

_MARKS = re.compile(r"[\s*\u2217\u2020\u2021\u00a7\u00b6\u00b9\u00b2\u00b3\u2070-\u2079]+\Z")
_WORD = re.compile(r"[^\W\d_]{2,}")


def printed_title(
    content: Content,
    blocks: Sequence[Block],
    sections: Sequence[Section],
    body: float,
    settings: LayoutSettings,
) -> str:
    """The title page 1 prints; "" where the file states one or page 1 shows none clearly."""
    if content.metadata.title.strip() or not content.pages:
        return ""
    lines = {line.id: line for line in content.pages[0].lines}
    end = sections[0].start if sections else len(blocks)
    sizes = {
        k: block_style(block, lines, settings).size
        for k, block in enumerate(blocks[:end])
        if block.kind is BlockKind.PARAGRAPH and all(part.item in lines for part in block.parts)
    }
    largest = max(sizes.values(), default=0.0)
    if largest <= (1 + settings.size_change) * body:
        return ""
    least = (1 - settings.size_change) * largest
    found = [k for k, size in sizes.items() if size >= least]
    if len(found) != 1:
        return ""
    texts = (
        "".join(run.text for run in lines[part.item].runs if run.size >= least)
        for part in blocks[found[0]].parts
    )
    printed = _MARKS.sub("", title("\n".join(texts)))
    short = len(printed) <= settings.title_length
    return printed if short and len(_WORD.findall(printed)) > 1 else ""
