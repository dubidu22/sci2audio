"""The definition finder against the truth of the corpus papers (#346, #1701, phase 0; both
forms and German, #1702).

The truth files list every abbreviation a paper explains, drafted by reading the paper
(`tests/corpus/truth/README.md`). The bar of the spec: no false definition, and at least 80%
of the true ones found. The finder reads the blocks that are read aloud: no furniture, no
placeholder and no reference list, in each paper's language. The bar of 80% is the English
papers'; the German paper's short forms mostly take letters from inside a compound ("StGB",
"DSGVO"), which the strict match refuses (`docs/decisions/2026-12-04-1702.md`), so its count
is pinned where it was measured and its precision is held like every paper's.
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
from sci2audio.textprep.acronyms import AcronymStep, find_definitions, find_loose_definitions
from sci2audio.textprep.placeholders import read_as_prose

pytestmark = pytest.mark.timeout(120)

CORPUS = Path(__file__).resolve().parents[1] / "corpus"
GERMAN = {"arxiv2017-maass-privacyscore", "zfpp2026-bartmann-klimaethik"}
PAPERS = sorted((CORPUS / "papers").glob("*.pdf"))
ENGLISH = [paper for paper in PAPERS if paper.stem not in GERMAN]
BAR = 0.8
# measured on 4 Dec 2026 (#1702): TLS, HSTS, DNS and CDNs of the PrivacyScore paper's 11. The
# philosophy paper (#468) defines five, one of them strictly (IPCC, #2853), the others loosely
# ("Treibhausgase (THG)")
GERMAN_FOUND = 4
# False definitions found while a paper's reference list is not yet found, by paper, each with
# the Issue that finds it. Empty since #1763 found the IEEE sample's "References" heading, so
# its entry [2], "Web Content Accessibility Guidelines (WCAG)", is no longer read as prose.
NOT_YET_LISTED: dict[str, tuple[frozenset[tuple[str, str]], int]] = {}


@cache
def document(paper: Path) -> Document:
    return build_document(extract_pdf(paper))


def _key(short: str, long: str) -> tuple[str, str]:
    """A short form without its plural "s" and the letters of its long form, as two
    definitions of one term are compared."""
    if short.endswith("s") and short[-2:-1].isupper():
        short = short[:-1]
    return short, re.sub(r"[-\u2010\s]+", "", long).lower().removesuffix("s")


def _read_aloud(paper: Path) -> list[str]:
    """The texts of the paper's blocks that are read aloud: no furniture, no placeholder and
    no reference list."""
    doc = document(paper)
    context = StepContext(doc.language)
    listed = {edit.span.block for edit in ReferenceListStep().find(doc, context)}
    return [
        block.text
        for index, block in enumerate(doc.blocks)
        if index not in listed and read_as_prose(block, context)
    ]


@cache
def found(paper: Path) -> frozenset[tuple[str, str]]:
    language = document(paper).language
    return frozenset(
        _key(definition.short, definition.long)
        for text in _read_aloud(paper)
        for definition in find_definitions(text, language)
    )


@cache
def proposed(paper: Path) -> frozenset[tuple[str, str]]:
    """The loose definitions the finder proposes (#1707), in the blocks read aloud."""
    language = document(paper).language
    return frozenset(
        _key(definition.short, definition.long)
        for text in _read_aloud(paper)
        for definition in find_loose_definitions(text, language)
    )


def refused(paper: Path) -> frozenset[tuple[str, str]]:
    """The true definitions the strict match refuses by decision and the loose finder
    proposes as doubts (#1974): they count toward neither side of the strict bar."""
    return (true(paper) & proposed(paper)) - found(paper)


@cache
def true(paper: Path) -> frozenset[tuple[str, str]]:
    with (CORPUS / "truth" / f"{paper.stem}.toml").open("rb") as file:
        truth = tomllib.load(file)
    return frozenset(_key(entry["short"], entry["long"]) for entry in truth["abbreviation"])


@pytest.mark.parametrize("paper", PAPERS, ids=lambda paper: paper.stem)
def test_the_finder_finds_no_false_definition(paper: Path) -> None:
    not_yet, _issue = NOT_YET_LISTED.get(paper.stem, (frozenset(), 0))
    assert found(paper) - true(paper) == not_yet


def test_the_finder_finds_four_in_five_of_the_true_definitions() -> None:
    wanted = sum(len(true(paper) - refused(paper)) for paper in ENGLISH)
    missed = {paper.stem: sorted(true(paper) - found(paper) - refused(paper)) for paper in ENGLISH}
    hits = wanted - sum(len(terms) for terms in missed.values())
    assert hits / wanted >= BAR, (
        f"{hits} of {wanted} found ({hits / wanted:.0%}); missed: "
        f"{ {stem: terms for stem, terms in missed.items() if terms} }"
    )


@pytest.mark.parametrize("paper", PAPERS, ids=lambda paper: paper.stem)
def test_a_true_definition_left_out_of_the_bar_is_a_loose_doubt(paper: Path) -> None:
    """Each true definition the bar leaves out is not found strictly, and the step asks
    about it at one of its brackets at least (#1974)."""
    doc = document(paper)
    context = StepContext(doc.language)
    asked = {
        _key(definition.short, definition.long)
        for doubt in AcronymStep().examine(doc, context).doubts
        for definition in find_loose_definitions(
            doc.blocks[doubt.span.block].text[doubt.span.start : doubt.span.end], doc.language
        )
    }
    assert not refused(paper) & found(paper)
    assert refused(paper) <= asked, sorted(refused(paper) - asked)


def test_the_finder_finds_the_german_paper_s_strict_definitions() -> None:
    paper = CORPUS / "papers" / "arxiv2017-maass-privacyscore.pdf"
    assert document(paper).language.startswith("de")
    assert len(found(paper) & true(paper)) >= GERMAN_FOUND, sorted(true(paper) - found(paper))
