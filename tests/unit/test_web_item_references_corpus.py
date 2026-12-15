"""Where the sample texts refer to their own items (#2472, #2338): how many references
resolve to an item, per sample and kind, outside captions, footnotes, furniture and the
items' own text. Every one counted here was read and found right when the counts were
pinned (15 Dec 2026); a change in a count means a reference found or lost, to be read and
named in the PR. No audio is needed: the Listen page finds them in the document."""

from __future__ import annotations

from collections import Counter
from functools import cache
from pathlib import Path

import pytest

from sci2audio.app import find_chapters
from sci2audio.core import Document
from sci2audio.extraction import extract_epub, extract_markdown, extract_pdf, extract_text
from sci2audio.layout import build_document
from sci2audio.web.item_references import named_items
from sci2audio.web.player import item_named

pytestmark = [pytest.mark.slow, pytest.mark.timeout(600)]

CORPUS = Path(__file__).resolve().parents[1] / "corpus"
READERS = {
    ".pdf": extract_pdf,
    ".epub": extract_epub,
    ".md": extract_markdown,
    ".txt": extract_text,
}
SAMPLES = sorted(
    path
    for folder in ("papers", "epub", "markdown", "text")
    for path in (CORPUS / folder).iterdir()
    if path.suffix in READERS
)
KINDS = ("figure", "table", "algorithm", "formula")
# per sample: figures, tables, algorithms, formulas; every other sample has none
COUNTS = {
    "acl2023-chi-plue": (0, 9, 0, 0),
    "acl2023-hardt-ellipsis": (11, 5, 0, 0),
    "acl2023-nowak-prefix-probabilities": (2, 0, 12, 17),
    "arxiv2017-maass-privacyscore": (1, 0, 0, 0),  # German
    "arxiv2021-jones-scaling-laws": (11, 7, 0, 0),
    "arxiv2024-arsiwalla-qualia-meaning": (0, 2, 0, 16),
    "arxiv2024-liu-orbital-hall": (2, 0, 0, 2),
    "arxiv2026-qiu-bilevel": (10, 1, 7, 35),
    "computo2025-alquier-regmmd": (0, 0, 0, 3),
    "sci2audio-ieee-sample": (0, 2, 0, 1),
}


@cache
def document(path: Path) -> Document:
    return build_document(READERS[path.suffix](path))


def test_the_corpus_holds_19_samples() -> None:
    assert len(SAMPLES) == 19
    assert set(COUNTS) <= {path.stem for path in SAMPLES}
    assert sum(sum(counts) for counts in COUNTS.values()) == 156


@pytest.mark.parametrize("path", SAMPLES, ids=[path.stem for path in SAMPLES])
def test_the_references_of_each_sample_resolve_as_read(path: Path) -> None:
    found = Counter(name.kind for name in named_items(document(path)))
    assert tuple(found[kind] for kind in KINDS) == COUNTS.get(path.stem, (0, 0, 0, 0))
    assert set(found) <= set(KINDS)


def test_a_formula_restated_in_an_appendix_is_named_by_the_chapter_of_its_reference() -> None:
    """Decision 12: nowak prints Eq. (11) in section 3 (block 62) and again in Appendix A
    (block 146); the text's reference names the first, the appendix's the second, with
    every item placed in reading order."""
    paper = document(CORPUS / "papers" / "acl2023-nowak-prefix-probabilities.pdf")
    chapters = find_chapters(paper)
    placed = {n: float(n) for n, block in enumerate(paper.blocks) if block.is_placeholder}
    elevens = [
        name
        for name in named_items(paper)
        if paper.blocks[name.block].text[name.start : name.end] == "Eq. (11)"
    ]
    assert [name.items for name in elevens] == [(62, 146), (62, 146)]
    assert [item_named(name, chapters, placed, float(name.block)) for name in elevens] == [
        62,
        146,
    ]
