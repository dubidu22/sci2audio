"""The #64 steps on the corpus papers, on `apply_edits` output until the script job (#70).

No formula, table or figure text is read: each placeholder reads its notice, named as the
truth files name the item. No reference list is read. Every footnote is introduced, and
every footnote mark is left out of the running text; the golden file lists each removed mark
with the text around it, so a reviewer can check it against the PDFs. Accept a wanted change
with `uv run pytest --snapshot-update` and explain it in the PR.
"""

import re
import tomllib
from collections import Counter
from functools import cache
from pathlib import Path

import pytest
from syrupy.assertion import SnapshotAssertion
from test_layout_corpus import NOT_YET_FORMULAS

from sci2audio.core import BlockKind, Document, EditKind, Section
from sci2audio.extraction import extract_epub, extract_markdown, extract_pdf, extract_text
from sci2audio.layout import build_document
from sci2audio.testing import rebuilt_from_script
from sci2audio.textprep import (
    Status,
    StepContext,
    StepRun,
    is_reference_title,
    run_steps,
    spoken_text,
    whole_block,
    wording_for,
)
from sci2audio.textprep.notation import roman_value
from sci2audio.textprep.references import unheaded_list

pytestmark = pytest.mark.timeout(120)

CORPUS = Path(__file__).resolve().parents[1] / "corpus"
PAPERS = sorted((CORPUS / "papers").glob("*.pdf"))
IDS = [paper.stem for paper in PAPERS]

# Corpus tests that skip the German paper until the step they check speaks German, with the
# Issue that teaches it (#235, D-509); that Issue removes the entries. Empty since #212: the
# notice and footnote steps speak German.
GERMAN_PAPERS = {"arxiv2017-maass-privacyscore", "zfpp2026-bartmann-klimaethik"}
GERMAN_LATER: dict[str, int] = {}
# Truth items layout does not find yet, as (paper, heading or caption label), each with the
# Issue that finds it. The IEEE sample's "TABLE I" is found since #1765; no heading since
# #1763 found the IEEE sample's "References"; Qiu's Table 1, with text wrapping beside it,
# is found since #1955.
NOT_YET_HEADINGS: dict[tuple[str, str], int] = {}
NOT_YET_CAPTIONS: dict[tuple[str, str], int] = {}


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


@cache
def document(paper: Path) -> Document:
    return build_document(extract_pdf(paper))


@cache
def run(paper: Path) -> StepRun:
    doc = document(paper)
    return run_steps(doc, StepContext(doc.language), strict=True)


@cache
def spoken(paper: Path) -> tuple[str, ...]:
    script = run(paper).script()
    return tuple(
        spoken_text(p for p in script if p.span.block == index)
        for index in range(len(document(paper).blocks))
    )


def truth(paper: Path) -> dict:
    return tomllib.loads((CORPUS / "truth" / f"{paper.stem}.toml").read_text(encoding="utf-8"))


def label_read(label: str, language: str) -> str:
    """A truth caption label as a notice reads it: with the first word in full, and a Roman
    numeral after it as a number, as the caption itself is read (R1, D-185): IEEE's
    "TABLE I" is read "TABLE 1" (#1765)."""
    word, space, number = wording_for(language).label(label).partition(" ")
    value = roman_value(number)
    return f"{word}{space}{value}" if value else f"{word}{space}{number}"


@pytest.mark.parametrize(
    "paper", papers("test_no_placeholder_text_is_read_and_each_notice_names_the_truth_item")
)
def test_no_placeholder_text_is_read_and_each_notice_names_the_truth_item(paper: Path) -> None:
    doc, said = document(paper), spoken(paper)
    wording = wording_for(doc.language)  # the notices are in the paper's language (#212)
    notices = [said[i] for i, block in enumerate(doc.blocks) if block.is_placeholder]
    unnamed = {notice: kind for kind, notice in wording.unnamed.items()}
    endings = (wording.skipped_one.format(""), wording.skipped_many.format(""))
    names: Counter[str] = Counter()
    kinds: Counter[BlockKind] = Counter()
    for notice in notices:
        if notice in unnamed:
            kinds[unnamed[notice]] += 1
            continue
        ending = next(e for e in endings if notice.endswith(e))
        listed = notice.removesuffix(ending)
        assert "\n" not in listed
        names.update(
            re.split(f"{re.escape(wording.list_comma)}|{re.escape(wording.list_and)}", listed)
        )
    facts = truth(paper)
    expected: Counter[str] = Counter()
    for key in ("tables", "figures", "algorithms"):
        expected.update(
            label_read(label, doc.language)
            for entry in facts.get(key, [])
            for label in entry["labels"]
            if label and (paper.stem, label) not in NOT_YET_CAPTIONS
        )
    expected.update(
        wording.formula.format(number)
        for entry in facts.get("formula_numbers", [])
        for number in entry["numbers"]
    )
    unnumbered = {e["page"]: e["count"] for e in facts.get("unnumbered_formulas", [])}
    for (stem, page), (today, _issue) in NOT_YET_FORMULAS.items():  # read as paragraphs
        if stem == paper.stem:
            unnumbered[page] = today
    assert kinds[BlockKind.FORMULA] == sum(unnumbered.values())
    assert names == expected


# The captions whose label stands on a line of its own over its title, with no punctuation
# between them, by paper: each gets a colon after its label, its pause (#1781, #1792). Every
# other caption prints a full stop or colon after its label, or its title on the label's line.
PAUSED_LABELS: dict[str, list[str]] = {
    "arxiv2021-jones-scaling-laws": ["TABLE I", "TABLE II", "TABLE III", "TABLE IV"],
    "sci2audio-ieee-sample": ["TABLE I"],
}


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_a_caption_label_on_a_line_of_its_own_is_followed_by_a_pause(paper: Path) -> None:
    doc, done = document(paper), run(paper)
    paused = [
        doc.blocks[edit.span.block].label
        for edit in done.edits(Status.ACCEPTED)
        if edit.step == "caption-pauses"
    ]
    assert paused == PAUSED_LABELS.get(paper.stem, [])
    facts = truth(paper)
    printed = {
        label for key in ("tables", "figures") for e in facts.get(key, []) for label in e["labels"]
    }
    assert set(paused) <= printed
    for label in paused:  # read "TABLE 1:", then its title
        block = next(b for b in doc.blocks if b.label == label)
        script = [p for p in done.script() if p.span.block == doc.blocks.index(block)]
        heard = spoken_text(script, show_pauses=True)
        assert heard.startswith(f"{label_read(label, doc.language)}: "), heard


def all_sections(sections: tuple[Section, ...]) -> list[Section]:
    return [s for section in sections for s in (section, *all_sections(section.children))]


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_no_reference_list_is_read(paper: Path) -> None:
    doc, said = document(paper), spoken(paper)
    sections = [s for s in all_sections(doc.sections) if is_reference_title(s.title)]
    headings = [
        h["text"]
        for h in truth(paper)["headings"]
        if (paper.stem, h["text"]) not in NOT_YET_HEADINGS
    ]
    # every paper that prints a reference-list heading has its section found
    assert len(sections) == sum(is_reference_title(h) for h in headings)
    for section in sections:
        for index in range(section.start, section.end):
            if doc.blocks[index].kind is not BlockKind.FOOTNOTE:
                assert said[index] == "", (index, doc.blocks[index].text[:60])
        # what follows the list (appendices) is read
        assert section.end == len(doc.blocks) or any(said[section.end :])


def test_liu_s_list_without_a_heading_is_not_read_and_its_body_is() -> None:
    """#92, D-646: Liu (PRL, revtex) prints its list without a heading, entries [1] to [81]
    in its last 81 blocks (page furniture among them), its one note as entry [59]; no other
    corpus paper uses the rule.
    The list is found by its first entry, so a change to how the body is cut into blocks
    (#454, #322) does not move it."""
    (paper,) = [paper for paper in PAPERS if paper.stem == "arxiv2024-liu-orbital-hall"]
    doc, said = document(paper), spoken(paper)
    (first,) = [i for i, block in enumerate(doc.blocks) if block.text.startswith("[1] ")]
    last = len(doc.blocks) - 1
    listed = [i for i in range(first, last + 1) if doc.blocks[i].kind is not BlockKind.FURNITURE]
    assert unheaded_list(doc.blocks) == listed
    assert "[81] " in doc.blocks[last].text[:6]
    assert last - first + 1 == 81
    assert all(said[i] == "" for i in listed)
    assert said[first - 1].startswith("Acknowledgments.")
    # every other paper heads its list, so the rule is not used there; a paper whose
    # heading is not found yet reads its list (`NOT_YET_HEADINGS`)
    waiting = {stem for stem, _ in NOT_YET_HEADINGS}
    for other in PAPERS:
        if other != paper and other.stem not in waiting:
            sections = all_sections(document(other).sections)
            assert any(is_reference_title(s.title, document(other).language) for s in sections)


@pytest.mark.parametrize("paper", papers("test_every_footnote_is_introduced_and_its_mark_left_out"))
def test_every_footnote_is_introduced_and_its_mark_left_out(
    paper: Path, snapshot: SnapshotAssertion
) -> None:
    doc, said = document(paper), spoken(paper)
    items = doc.content.items()
    notes = {}
    # a note holding nothing but its mark and links reads nothing at all (D-168, #66)
    only_links = {
        edit.span.block
        for edit in run(paper).accepted
        if edit.step == "links" and edit.span == whole_block(doc, edit.span.block)
    }
    if paper.stem == "computo2025-alquier-regmmd":
        # its "Corresponding author: <e-mail>" holds only its mark, a label and a link (#2045)
        noted = [i for i in sorted(only_links) if doc.blocks[i].kind is BlockKind.FOOTNOTE]
        assert [doc.blocks[i].label for i in noted] == ["\N{ASTERISK OPERATOR}"]
    for index, block in enumerate(doc.blocks):
        if block.kind is BlockKind.FOOTNOTE:
            if index in only_links:
                assert said[index] == ""
            else:
                assert said[index].startswith(wording_for(doc.language).footnote_unnamed[:-1]), (
                    said[index][:60]
                )
            if block.label:
                notes[(items[block.parts[0].item][0].number, block.label)] = index
    removed = []
    for edit in run(paper).accepted:
        if edit.step == "footnotes" and edit.kind is EditKind.REMOVE:
            text = doc.blocks[edit.span.block].text
            before = text[max(edit.span.start - 12, 0) : edit.span.start].replace("\n", " ")
            after = text[edit.span.end : edit.span.end + 12].replace("\n", " ")
            removed.append(f"{before}[{text[edit.span.start : edit.span.end]}]{after}")
    # each labelled note's mark is found in the running text, once (all 44 on the corpus)
    assert len(removed) == len(notes)
    assert removed == snapshot


def test_the_corpus_has_the_footnote_marks_the_plan_counted() -> None:
    labelled = {
        german: sum(
            1 for paper in PAPERS if (paper.stem in GERMAN_PAPERS) == german
            for b in document(paper).blocks if b.kind is BlockKind.FOOTNOTE and b.label
        )
        for german in (False, True)
    }  # fmt: skip
    # the German paper: 29 notes and one star (#235); the IEEE sample's note since #1765,
    # Jones's three since #1697, regMMD's since #1961; the philosophy paper's one, on its
    # title (#468)
    assert labelled == {False: 44, True: 31}


# every corpus document, not only the papers: the EPUB, Markdown and text samples carry labels
# and footnotes of their own (#353)
_EXTRACT = {".pdf": extract_pdf, ".epub": extract_epub, ".md": extract_markdown,
            ".txt": extract_text}  # fmt: skip
DOCUMENTS = sorted(
    path for folder in ("papers", "epub", "markdown", "text")
    for path in (CORPUS / folder).iterdir() if path.suffix in _EXTRACT
)  # fmt: skip


@pytest.mark.parametrize("path", DOCUMENTS, ids=[path.name for path in DOCUMENTS])
def test_every_corpus_document_reads_the_same_on_a_second_run(path: Path) -> None:
    """#202 (D-575), #324: each corpus document's script, run through the text steps again,
    reads the same: no step joins the parts of a fraction (liu) or reads anything
    differently the second time, and a caption label a step spelled out ("Abb. 1", maass)
    still names its figure (as the runner's property checks on made-up documents). Only a
    caption's label is rebuilt as the script reads it; a footnote's mark is never mapped
    into its introduction (#353)."""
    doc = build_document(_EXTRACT[path.suffix](path))
    script = run_steps(doc, StepContext(doc.language), strict=True).script()
    rebuilt = rebuilt_from_script(doc, script)
    changed = [
        (index, block.kind, block.label, again.label)
        for index, (block, again) in enumerate(zip(doc.blocks, rebuilt.blocks, strict=True))
        if again.label and again.label != block.label
    ]
    assert all(kind is BlockKind.CAPTION for _, kind, _, _ in changed), changed
    second = run_steps(rebuilt, StepContext(doc.language), strict=True).script()
    for index in range(len(doc.blocks)):
        first_read = [piece for piece in script if piece.span.block == index]
        second_read = [piece for piece in second if piece.span.block == index]
        assert spoken_text(second_read, show_pauses=True) == spoken_text(
            first_read, show_pauses=True
        ), index
