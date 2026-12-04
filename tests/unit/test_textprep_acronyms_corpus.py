"""The definition finder against the truth of the corpus papers (#346, #1701, phase 0).

The truth files list every abbreviation a paper explains, drafted by reading the paper
(`tests/corpus/truth/README.md`). The bar of the spec: no false definition, and at least 80%
of the true ones found. The finder reads the blocks that are read aloud: no furniture, no
placeholder and no reference list. English papers only; the German paper waits for #1702.
"""

import re
import tomllib
from functools import cache
from pathlib import Path

import pytest

from sci2audio.core import Document
from sci2audio.extraction import extract_pdf
from sci2audio.layout import build_document
from sci2audio.textprep import ReferenceListStep, StepContext
from sci2audio.textprep.acronyms import find_definitions
from sci2audio.textprep.placeholders import read_as_prose

pytestmark = pytest.mark.timeout(120)

CORPUS = Path(__file__).resolve().parents[1] / "corpus"
GERMAN = {"arxiv2017-maass-privacyscore"}  # #1702
PAPERS = [paper for paper in sorted((CORPUS / "papers").glob("*.pdf")) if paper.stem not in GERMAN]
BAR = 0.8


@cache
def document(paper: Path) -> Document:
    return build_document(extract_pdf(paper))


def _key(short: str, long: str) -> tuple[str, str]:
    """A short form without its plural "s" and the letters of its long form, as two
    definitions of one term are compared."""
    if short.endswith("s") and short[-2:-1].isupper():
        short = short[:-1]
    return short, re.sub(r"[-\u2010\s]+", "", long).lower().removesuffix("s")


@cache
def found(paper: Path) -> frozenset[tuple[str, str]]:
    doc = document(paper)
    context = StepContext(doc.language)
    listed = {edit.span.block for edit in ReferenceListStep().find(doc, context)}
    return frozenset(
        _key(definition.short, definition.long)
        for index, block in enumerate(doc.blocks)
        if index not in listed and read_as_prose(block, context)
        for definition in find_definitions(block.text, "en")
    )


@cache
def true(paper: Path) -> frozenset[tuple[str, str]]:
    with (CORPUS / "truth" / f"{paper.stem}.toml").open("rb") as file:
        truth = tomllib.load(file)
    return frozenset(_key(entry["short"], entry["long"]) for entry in truth["abbreviation"])


@pytest.mark.parametrize("paper", PAPERS, ids=lambda paper: paper.stem)
def test_the_finder_finds_no_false_definition(paper: Path) -> None:
    assert found(paper) - true(paper) == set()


def test_the_finder_finds_four_in_five_of_the_true_definitions() -> None:
    wanted = sum(len(true(paper)) for paper in PAPERS)
    missed = {paper.stem: sorted(true(paper) - found(paper)) for paper in PAPERS}
    hits = wanted - sum(len(terms) for terms in missed.values())
    assert hits / wanted >= BAR, (
        f"{hits} of {wanted} found ({hits / wanted:.0%}); missed: "
        f"{ {stem: terms for stem, terms in missed.items() if terms} }"
    )
