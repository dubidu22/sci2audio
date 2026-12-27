"""The paper's glossary on the pages (#1706, spec on #346, decision 19): the terms the paper
defines as Prepare's review list and the Listen page's panel name them, and the stretches
of the text where the Listen page marks a printed short form for its tooltip. Prepare reads
the `glossary.json` of the analysis on screen (#1705); the Listen page builds its own from
the audiobook's run, as it draws the marks, so a later analysis changes neither (#444).

Meanings come from the paper or the listener, never from sci2audio (D-573).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from sci2audio.app import JobError, read_glossary
from sci2audio.core import Document
from sci2audio.textprep import Glossary


@dataclass(frozen=True)
class TermRow:
    """One term as the pages list it: the short form, the long form the voice says, and
    where the paper defines it first: the page as printed ("" where none is known) and the
    chapter's title ("" where it is in none)."""

    short: str
    long: str
    page: str
    chapter: str
    provenance: str = "paper"
    say: str = ""
    frequency: str | None = None


def glossary_of(work: Path) -> Glossary | None:
    """The glossary of the last analysis in `work`; None where there is none, or one this
    version cannot read (an analysis made before #1705 wrote none): the pages then show no
    terms rather than fail."""
    try:
        return read_glossary(work)
    except JobError:
        return None


def term_rows(glossary: Glossary, chapters: Iterable[tuple[int, int, str]]) -> list[TermRow]:
    """The glossary's terms in its order; `chapters` are each chapter's first block, the
    block after its last and its title."""
    spans = list(chapters)
    rows = []
    for term in glossary.terms:
        at = term.defined_at
        say = term.say if term.frequency is not None else ""
        if at is None:
            rows.append(
                TermRow(term.short, term.long, "", "", term.provenance, say, term.frequency)
            )
            continue
        page = at.printed_page or ("" if at.page is None else str(at.page))
        chapter = next((title for start, end, title in spans if start <= at.block < end), "")
        rows.append(
            TermRow(term.short, term.long, page, chapter, term.provenance, say, term.frequency)
        )
    return rows


def term_marks(glossary: Glossary, document: Document) -> dict[int, list[tuple[int, int, int]]]:
    """By block, the stretches (start, end, the term's number) where a use of a term is
    printed, in order and never overlapping. A use is marked only where the block holds its
    form at its place: a glossary written for another state of the file marks nothing it
    does not fit."""
    found: dict[int, list[tuple[int, int, int]]] = {}
    for number, term in enumerate(glossary.terms):
        for use in term.uses:
            if not 0 <= use.block < len(document.blocks) or use.start >= use.end:
                continue
            if document.blocks[use.block].text[use.start : use.end] != use.form:
                continue
            found.setdefault(use.block, []).append((use.start, use.end, number))
    for block, stretches in found.items():
        kept: list[tuple[int, int, int]] = []
        for stretch in sorted(stretches):
            if not kept or stretch[0] >= kept[-1][1]:
                kept.append(stretch)
        found[block] = kept
    return found
