# ruff: noqa: RUF001  (dashes, quotes and symbols are meant as papers print them)
"""Citations, URLs, DOIs and e-mail addresses on the corpus papers (#66, D-167 to D-175).

The golden file lists, per paper, every edit the `links` and `citations` steps propose: the
block, the text as printed with 20 characters on each side, what is read instead and what
became of the edit, so a reviewer can check each one against the PDF and a later change
shows as a small diff. Accept a wanted change with `uv run pytest --snapshot-update` and
explain it in the PR.
"""

import re
from functools import cache
from pathlib import Path

import pytest
from syrupy.assertion import SnapshotAssertion

from sci2audio.core import BlockKind, Document
from sci2audio.extraction import extract_pdf
from sci2audio.layout import build_document
from sci2audio.textprep import (
    DEFAULT_SWITCHED_OFF,
    Category,
    Status,
    StepContext,
    StepRun,
    is_reference_title,
    run_steps,
    spoken_text,
)
from sci2audio.textprep.references import unheaded_list

pytestmark = pytest.mark.timeout(120)

PAPERS = sorted((Path(__file__).resolve().parents[1] / "corpus" / "papers").glob("*.pdf"))
IDS = [paper.stem for paper in PAPERS]
STEPS = ("links", "citations")

# Corpus tests that skip the German paper until the step they check speaks German, with the
# Issue that teaches it (#235, D-509); that Issue removes the entries.
GERMAN_PAPERS = {"arxiv2017-maass-privacyscore", "zfpp2026-bartmann-klimaethik"}
GERMAN_LATER: dict[str, int] = {}  # #101 taught both steps German


def papers(test: str) -> list:
    """The corpus papers for this test, the German paper skipped if the test waits."""
    issue = GERMAN_LATER.get(test)
    return [
        pytest.param(
            paper,
            id=paper.stem,
            marks=pytest.mark.skip(reason=f"waits for #{issue}: the step speaks no German yet")
            if issue and paper.stem in GERMAN_PAPERS
            else (),
        )
        for paper in PAPERS
    ]


PLACEHOLDERS = {BlockKind.FURNITURE, BlockKind.TABLE, BlockKind.FORMULA, BlockKind.FIGURE}
LEFT = re.compile(
    r"https?:|www\.|\S@\S|\b10\.\d{4,9}/|arxiv:\d|"  # links
    r"(?<![\w)\]])\[\s*[1-9]\d{0,3}(?:\s*[-–,;]\s*[1-9]\d{0,3})*\s*\]",  # numeric citations
    re.IGNORECASE,
)
# what a careless removal leaves behind; no repair may add one of these
LEFTOVERS = (" .", " ,", " ;", "()", "( )", "[]", " at.", " at,", ":.", " in.", " by.", "..")


@cache
def document(paper: Path) -> Document:
    return build_document(extract_pdf(paper))


@cache
def run(paper: Path, *, off: bool = False) -> StepRun:
    doc = document(paper)
    switched_off = DEFAULT_SWITCHED_OFF | ({Category.CITATIONS, Category.LINKS} if off else set())
    return run_steps(doc, StepContext(doc.language), switched_off=switched_off, strict=True)


def said(paper: Path, *, off: bool = False) -> list[str]:
    script = run(paper, off=off).script()
    by_block: list[list] = [[] for _ in document(paper).blocks]
    for piece in script:
        by_block[piece.span.block].append(piece)
    return [spoken_text(pieces) for pieces in by_block]


def reference_list(doc: Document) -> set[int]:
    blocks: set[int] = set()

    def walk(sections: tuple) -> None:
        for section in sections:
            if is_reference_title(section.title):
                blocks.update(range(section.start, section.end))
            walk(section.children)

    walk(doc.sections)
    # a list printed without a heading (Liu, #92, D-646), as the reference-list step finds it
    return blocks or set(unheaded_list(doc.blocks))


def shown(text: str) -> str:
    return re.sub(r"\s+", " ", text)


@pytest.mark.parametrize("paper", papers("test_every_citation_and_link_edit_is_as_recorded"))
def test_every_citation_and_link_edit_is_as_recorded(
    paper: Path, snapshot: SnapshotAssertion
) -> None:
    doc = document(paper)
    lines = []
    for outcome in run(paper).outcomes:
        edit = outcome.edit
        if edit.step not in STEPS:
            continue
        text = doc.blocks[edit.span.block].text
        before = shown(text[max(edit.span.start - 20, 0) : edit.span.start])
        after = shown(text[edit.span.end : edit.span.end + 20])
        printed = shown(text[edit.span.start : edit.span.end])
        lines.append(
            f"{edit.span.block} {edit.step} {outcome.status}: "
            f"…{before}[{printed}]{after}… -> {edit.replacement!r}"
        )
    assert lines == snapshot


@pytest.mark.parametrize(
    "paper", papers("test_no_link_or_numeric_citation_is_read_outside_the_reference_list")
)
def test_no_link_or_numeric_citation_is_read_outside_the_reference_list(paper: Path) -> None:
    doc = document(paper)
    skip = reference_list(doc)
    left = [
        (index, match.group())
        for index, text in enumerate(said(paper))
        if index not in skip and doc.blocks[index].kind not in PLACEHOLDERS
        for match in LEFT.finditer(text)
    ]
    assert left == []


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_no_repair_leaves_a_broken_sentence_behind(paper: Path) -> None:
    on, off = said(paper), said(paper, off=True)
    for index, (now, before) in enumerate(zip(on, off, strict=True)):
        for leftover in LEFTOVERS:
            assert now.count(leftover) <= before.count(leftover), (index, leftover, now)


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_narrative_citations_keep_their_names(paper: Path) -> None:
    on = said(paper)
    for edit in run(paper).accepted:
        if edit.step == "citations" and edit.reason.startswith("year of the citation"):
            names = re.search(r'"(.*?) \(', edit.reason)
            assert names is not None
            assert names.group(1).split()[-1] in on[edit.span.block], edit.reason


# Accepted edits outside reference lists, Liu's list without a heading included (#92, D-646):
# links, citations, of the citations those read as references, and names kept. A subject
# citation is two or more edits.
COUNTS = {
    "acl2023-chi-plue": (4, 48, 0, 15),
    "acl2023-hardt-ellipsis": (3, 17, 0, 8),
    "acl2023-nowak-prefix-probabilities": (2, 29, 0, 15),
    # 10 alphanumeric keys ("[MH17]", #254), three of them read ("in Quelle MH17")
    "arxiv2017-maass-privacyscore": (15, 10, 3, 0),
    # its e-mail address and the URL of footnote 1; bracketed citations in its running text
    "arxiv2021-jones-scaling-laws": (2, 46, 0, 0),
    "arxiv2024-arsiwalla-qualia-meaning": (1, 93, 16, 0),
    "arxiv2024-liu-orbital-hall": (0, 43, 4, 0),
    # the three e-mail addresses of its page 1; two citations are read since #2580, the
    # subjects of "For example, [28] approximates" and "In particular, [37] develop"
    "arxiv2026-qiu-bilevel": (3, 57, 2, 0),
    # the e-mail address of its page 1 (its DOI there is a footer since #1960), and its
    # author-year citations in brackets, "(Huber 1992)"
    "computo2025-alquier-regmmd": (1, 71, 0, 0),
    # the two e-mail addresses and five ORCID links of its author notes on page 5; the
    # citation on page 4 whose paragraph was cut inside it is read whole since #2100
    "elife2026-fine-theory": (7, 37, 0, 0),
    # its two grant numbers in brackets go too (#285)
    "joss2021-waskom-seaborn": (1, 10, 0, 0),
    "joss2022-biggs-pymedphys": (0, 5, 0, 0),
    # its reference list, under its "References" heading since #1763, adds none
    "sci2audio-ieee-sample": (0, 3, 0, 0),
    # the raised citations, which name all 32 entries of its list
    "sci2audio-sample-superscript-citations": (0, 18, 0, 0),
    # author-year citations with a bare page, "(Jamieson 2014, 4)" (#2846), one of them a
    # name's, "Dunja Krause (2018, 509)"
    "zfpp2026-bartmann-klimaethik": (0, 87, 0, 1),
}


# One case per paper: reading them all in one took 17 to 21 s and, on a slow runner, more
# than a fast test may (#3008).
@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_the_paper_has_the_citations_and_links_the_plan_counted(paper: Path) -> None:
    links = citations = references = names = 0
    skip = reference_list(document(paper))
    for outcome in run(paper).outcomes:
        edit = outcome.edit
        if (
            edit.step not in STEPS
            or edit.span.block in skip
            or outcome.status is not Status.ACCEPTED
        ):
            continue
        links += edit.step == "links"
        citations += edit.step == "citations"
        references += edit.reason.endswith("(TP-04)") and "read as" in edit.reason
        names += edit.reason.startswith("year of the citation")
    assert (links, citations, references, names) == COUNTS[paper.stem]


# The superscript-citation sample (#1505): every citation as the page prints it, in reading
# order, from its LaTeX source (`tests/corpus/latex/`).
SUPERSCRIPT_SAMPLE = PAPERS[0].parent / "sci2audio-sample-superscript-citations.pdf"
PRINTED_CITATIONS = (
    *("1", "2", "3,4", "5–8", "9", "10", "9,11–13", "14", "15", "16,17", "18–21", "22"),
    *("23", "24,25", "26–28", "29", "30", "31,32"),
)


def running_text(paper: Path, *, off: bool = False) -> list[str]:
    """What is read of the paper's running text: its paragraphs from the first heading on,
    outside the reference list (so not the title block, its affiliation marks or a heading's
    number)."""
    doc = document(paper)
    first = next(k for k, block in enumerate(doc.blocks) if block.kind is BlockKind.HEADING)
    skip = reference_list(doc)
    return [
        text
        for index, text in enumerate(said(paper, off=off))
        if index > first and index not in skip and doc.blocks[index].kind is BlockKind.PARAGRAPH
    ]


def numbers_in(read: str) -> list[str]:
    """The numbers read, in order; the project's name ("sci2audio") holds none."""
    return re.findall(r"[0-9]+", read.replace("sci2audio", ""))


def test_each_superscript_citation_of_the_sample_is_removed_once_as_printed() -> None:
    doc = document(SUPERSCRIPT_SAMPLE)
    removed = [
        (doc.blocks[edit.span.block].text[edit.span.start : edit.span.end].strip(), edit.reason)
        for edit in run(SUPERSCRIPT_SAMPLE).accepted
        if edit.step == "citations"
    ]
    assert removed == [
        (
            printed,
            f'superscript citation "{printed}" is not read; '
            "the numbered reference list holds it (TP-03)",
        )
        for printed in PRINTED_CITATIONS
    ]


def test_the_sample_reads_no_citation_number_but_its_exponent_and_unit() -> None:
    read = " ".join(running_text(SUPERSCRIPT_SAMPLE))
    # the only numbers left are the unit's and the exponent's, read as they are today
    assert numbers_in(read) == ["5", "10", "3"]
    assert "a bedroom of 5 square metres with its window open" in read
    assert "about 10 to the power of 3 cells of this region were counted" in read
    # the words around each citation are unchanged: no doubled space, no lost or doubled
    # punctuation
    for sentence in (
        "Noise affects sleep in cities. Earlier work found the same effect in mice and in rats. ",
        "each of them has been studied on its own. What the studies share",
        "the number of such events matters more than their loudness and that a quiet night",
        "with sound meters placed in bedrooms. Larger surveys followed, and reviews summed",
        "where they are loudest.",
        "a larger room facing a courtyard. Closing the window helped",
    ):
        assert sentence in read
    assert "  " not in read
    assert all(leftover not in read for leftover in LEFTOVERS)


def test_the_samples_affiliation_marks_are_no_citations() -> None:
    doc = document(SUPERSCRIPT_SAMPLE)
    first = next(k for k, block in enumerate(doc.blocks) if block.kind is BlockKind.HEADING)
    edits = run(SUPERSCRIPT_SAMPLE).accepted
    assert [e.step for e in edits if e.span.block < first and e.step in STEPS] == []
    marks = [e.reason for e in edits if e.span.block < first and e.step == "affiliation-marks"]
    assert marks == [f'affiliation mark "{mark}" is not read' for mark in "1212"]


def test_with_citations_off_the_sample_reads_every_cited_number() -> None:
    read = " ".join(running_text(SUPERSCRIPT_SAMPLE, off=True))
    cited = re.findall(r"[0-9]+", " ".join(PRINTED_CITATIONS))
    assert sorted(numbers_in(read)) == sorted([*cited, "5", "10", "3"])
