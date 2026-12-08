"""Layout on the corpus papers, checked against the hand-made ground truth (Issue #21, D-60).

Step 1 of #21 (D-67): furniture, columns and reading order; a verbatim sentence reads in
order. Step 2: paragraphs; a verbatim sentence comes out word for word inside one block,
across column and page breaks, footnotes and floats, and each heading is a block of its own.
Step 3: the headings are the truth headings, with their levels and printed numbers, and the
section tree follows them; the footnotes are the truth footnotes, with their marks; the
captions are the truth's table, figure and algorithm captions, with their labels; the
tables, figures and algorithms are placeholder blocks that their captions name; each display
formula is a FORMULA block with its printed number, if it has one (PR D2, D-93).

The golden files list every block with its kind, label, the block a caption names, page, its
graphics where they stand in its text and its text (line breaks shown as \\n), then the section
tree. The graphics are written in braces as runs of graphic parts read one after another at one
place: "p1-d7@119" or "p3-d1..p3-d9 (9)@0" (#58, D-334).
Accept a wanted change with `uv run pytest --snapshot-update` and explain the diff in the PR.
"""

import itertools
import re
import tomllib
import unicodedata
from functools import cache
from pathlib import Path

import pytest
from syrupy.assertion import SnapshotAssertion

from sci2audio.core import Block, BlockKind, Document, FurnitureRole, Section, TextLine
from sci2audio.extraction import extract_pdf
from sci2audio.layout import build_document
from sci2audio.layout.build import columns_per_page

pytestmark = pytest.mark.timeout(120)

CORPUS = Path(__file__).resolve().parents[1] / "corpus"
PAPERS = sorted((CORPUS / "papers").glob("*.pdf"))
IDS = [paper.stem for paper in PAPERS]
MAX_GAPS = 2  # times a sentence may be interrupted: a float, a footnote, a page's top
MAX_SKIPPED_LINES = 10  # lines in one gap (2 at most in the corpus since #34)
# Sentences not yet inside one block, each with the Issue that brings it there. The IEEE
# sample's are read since #1764 (its maths letters, outside the Basic Multilingual Plane);
# regMMD's page 9, with lines holding more R than words, since #1963. The eLife paper's
# (#1871): a sentence over its page break is cut by the running head read between (#2098),
# and one where the lines beside its drop capital end (#2100).
NOT_YET_ONE_BLOCK: dict[tuple[str, int, str], int] = {
    (
        "elife2026-fine-theory",
        1,
        "Kuhnian paradigms are theoretical commitments that define legitimate problems and "
        "solutions, and importantly, are inextricably linked to the social influences of a "
        "particular period in scientific history (Kuhn, 1962).",
    ): 2098,
    (
        "elife2026-fine-theory",
        1,
        "While this trope may apply to present-day experimental biology, we argue that a "
        "careful consideration of the power of theory in shaping past breakthroughs in "
        "biology offers a different perspective.",
    ): 2100,
}
# Sentences not yet read in order, each with the Issue that brings it there. Empty since #1764.
NOT_YET_IN_ORDER: dict[tuple[str, int, str], int] = {}
MIN_START = 8  # letters a sentence's start must have at a line's end to be found there
# Pages whose column count is not yet the truth's: the count layout gives today, and the
# Issue that brings it to the truth. The labels of the PrivacyScore diagram, in three
# columns above its caption, are no longer counted since #238 (D-508). Qiu's page 25 of
# displays counts one since #1954, and its page 5, with Algorithm 1 ruled at the right and
# the text wrapping on its left, since #1955.
NOT_YET_COLUMNS: dict[tuple[str, int], tuple[int, int]] = {}
# Truth headings not yet found, each with the Issue that brings it there. Empty since #1763:
# the IEEE sample's headings, set at body size in small capitals and italics, are found by
# their number and place; the ACL checklist titles by the rule drawn under them since #48
# (D-385).
NOT_YET_HEADINGS: dict[tuple[str, str], int] = {}
# Truth footnotes, and caption labels of truth tables and figures, not yet found, as
# (paper, page, mark or label), each with the Issue that brings it there. The IEEE sample's
# footnote, printed without a rule, and its "TABLE I" are found since #1765. Empty since
# #1961: regMMD's corresponding-author note, under a rule below its table of contents.
NOT_YET_FOOTNOTES: dict[tuple[str, int, str], int] = {}
# Empty since #1955: Qiu's Table 1, at the right of page 9 with the text wrapping on its
# left, is read after that text, its caption its own.
NOT_YET_CAPTIONS: dict[tuple[str, int, str], int] = {}
# Truth furniture not yet in furniture blocks, as (paper, page, kind): every item of that
# kind on that page, each with the Issue that brings it there. Empty since #1942, when the
# part of regMMD's table of contents on page 2 became contents too; regMMD's journal lines
# on page 1 are footers since #1960, and the preprint style's "Preprint." at the foot of
# Qiu's page 1 since #1956. The eLife paper's banner on page 1 and its running head on pages
# 2 to 7 are read (#1871, #2098).
NOT_YET_FURNITURE: dict[tuple[str, int, str], int] = {
    ("elife2026-fine-theory", 1, "footer"): 2098,
    **{("elife2026-fine-theory", page, "running-head"): 2098 for page in range(2, 8)},
}
# Truth furniture in furniture blocks of another role, as (paper, page, kind): the role layout
# gives today, and the Issue that brings it to the truth's. The eLife paper's page numbers,
# "1 of 7", are running heads today (#1871, #2099).
NOT_YET_ROLES: dict[tuple[str, int, str], tuple[str, int]] = {
    ("elife2026-fine-theory", page, "page-number"): ("running-head", 2099) for page in range(1, 8)
}
# Pages whose FIGURE or unnumbered FORMULA blocks are not yet the truth's: the count layout
# gives today, and the Issue that brings it to the truth (#1698). Empty since #1962:
# regMMD's page-1 banner with the journal's logo is no figure; its displays are formulas
# since #1943. The eLife paper's logo and its open-access and licence marks, drawn in shapes
# at the top of page 1, are four figures today (#1871).
NOT_YET_FIGURES: dict[tuple[str, int], tuple[int, int]] = {("elife2026-fine-theory", 1): (4, 2102)}
NOT_YET_FORMULAS: dict[tuple[str, int], tuple[int, int]] = {}
# Algorithms printed inside a figure, by page: the figure, and the algorithms it holds,
# whose FIGURE block is the figure's (D-89).
ALGORITHMS_IN_FIGURES = {
    ("acl2023-nowak-prefix-probabilities", 3): ("Figure 1", ("Algorithm 1", "Algorithm 2")),
}
# Truth figures printed with an equation number: the FORMULA with that number holds them (D-93).
NUMBERED_AS_FORMULAS = {("arxiv2024-arsiwalla-qualia-meaning", 16): "4"}
LINE_WIDTH = 10.0  # points: a drawing this thin is a line (`line_width` em at 10 point)
# "2.1 Setup", "A Proofs", and IEEE's "IV. Results", "A. Setup", "1) Hardware" (#1763)
PRINTED_NUMBER = re.compile(r"((?:\d+|[A-Z])(?:\.\d+)*|[IVXL]+(?=\. )|\d{1,2}\))\.? ")
RUN_IN_NUMBER = re.compile(r"\d{1,2}\) ")  # IEEE's third level, run into its paragraph


@cache
def document(paper: Path) -> Document:
    return build_document(extract_pdf(paper))


def truth(paper: Path) -> dict:
    return tomllib.loads((CORPUS / "truth" / f"{paper.stem}.toml").read_text(encoding="utf-8"))


def squeezed(text: str) -> str:
    return re.sub(r"\s+", "", text)


def letters(text: str) -> str:
    """Only letters and digits, lower case: hyphens and spaces at line ends don't matter."""
    return "".join(ch for ch in text.casefold() if ch.isalnum())


def page_of(doc: Document, block: Block) -> int:
    items = doc.content.items()
    return items[block.parts[0].item][0].number


def expected_columns(paper: Path) -> list[int]:
    """The truth's columns per page, with the counts layout gives today where not yet."""
    expected = list(truth(paper)["columns"])
    for (stem, page), (count, _issue) in NOT_YET_COLUMNS.items():
        if stem == paper.stem:
            expected[page - 1] = count
    return expected


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_columns_per_page(paper: Path) -> None:
    assert columns_per_page(document(paper).content) == expected_columns(paper)


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_nested_columns_per_page(paper: Path) -> None:
    """A page without a column cut again inside (#32) counts as many nested columns as
    plain ones; a page with one counts what the truth's `nested_columns` gives (#982)."""
    expected = expected_columns(paper)
    for entry in truth(paper)["nested_columns"]:
        expected[entry["page"] - 1] = entry["count"]
    assert columns_per_page(document(paper).content, nested=True) == expected


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_furniture_is_only_in_furniture_blocks(paper: Path) -> None:
    doc = document(paper)
    on_page: dict[tuple[int, bool], list[str]] = {}
    for block in doc.blocks:
        if block.parts and block.text:
            key = (page_of(doc, block), block.kind is BlockKind.FURNITURE)
            on_page.setdefault(key, []).append(block.text)
    wrong, gaps = [], set()
    for item in truth(paper)["furniture"]:
        text = squeezed(item["text"])
        for number in item["pages"]:
            furniture = [squeezed(t) for t in on_page.get((number, True), [])]
            read = [squeezed(t) for t in on_page.get((number, False), [])]
            found = None
            if not _made_of(text, furniture):
                found = ("not furniture", number, item["text"])
            elif len(text) >= 4 and any(text in t for t in read):  # "12" may be read elsewhere
                found = ("also read", number, item["text"])
            if found and (paper.stem, number, item["kind"]) in NOT_YET_FURNITURE:
                gaps.add((paper.stem, number, item["kind"]))
            elif found:
                wrong.append(found)
    assert wrong == []
    # a gap that closes shows here, so its entry is taken out
    assert gaps == {key for key in NOT_YET_FURNITURE if key[0] == paper.stem}


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_furniture_blocks_hold_only_furniture(paper: Path) -> None:
    """The other direction: no body text is taken for furniture (and dropped from the script)."""
    doc = document(paper)
    known: dict[int, list[str]] = {}
    for item in truth(paper)["furniture"]:
        for number in item["pages"]:
            known.setdefault(number, []).append(letters(item["text"]))
    wrong = [
        (page_of(doc, block), block.text)
        for block in doc.blocks
        if block.kind is BlockKind.FURNITURE
        and letters(block.text)
        and not any(letters(block.text) in text for text in known.get(page_of(doc, block), []))
    ]
    assert wrong == []


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_furniture_blocks_have_the_truth_role(paper: Path) -> None:
    """#31: each truth furniture item has a piece in a block with its role, and a block
    that is a piece of an item has the item's role, unless it is a piece of another item
    of its own role on that page (a page number "2" in a contents line "1 Introduction 2").
    Every truth kind is a `FurnitureRole`, and every furniture block has a role."""
    doc = document(paper)
    blocks = [
        (page_of(doc, block), squeezed(block.text), block.role.value)
        for block in doc.blocks
        if block.role and block.text.strip()
    ]
    items = [
        (number, squeezed(item["text"]), FurnitureRole(item["kind"]).value)
        for item in truth(paper)["furniture"]
        for number in item["pages"]
        if (paper.stem, number, item["kind"]) not in NOT_YET_FURNITURE
    ]
    unnamed = [b.text for b in doc.blocks if b.kind is BlockKind.FURNITURE and b.role is None]
    wrong = []
    for number, text, kind in items:
        pieces = [(t, role) for page, t, role in blocks if page == number and _same_piece(t, text)]
        gap = NOT_YET_ROLES.get((paper.stem, number, kind))
        if gap is not None:
            # every piece has the role of today: a gap that closes shows here, so its entry
            # is taken out
            if {role for _, role in pieces} != {gap[0]}:
                wrong.append(("not the role of today", number, kind, text))
            continue
        if kind not in {role for _, role in pieces}:
            wrong.append(("no block with its role", number, kind, text))
        for piece, role in pieces:
            other = any(p == number and k == role and piece in t for p, t, k in items)
            if role != kind and not other:
                wrong.append((f"a piece is {role}", number, kind, text))
    assert wrong == []
    assert unnamed == []  # every furniture block says what it is


def _same_piece(block: str, item: str) -> bool:
    """True if the block holds the item or a piece of it (an item may span lines); a short
    text such as a page number must match whole."""
    return (
        block == item or (len(block) >= 4 and block in item) or (len(item) >= 4 and item in block)
    )


# The pages that print no page number but take the label their file's page-label table
# states (#41), by paper: page -> label. Every corpus table is pinned in
# `test_extraction_corpus.STATED_LABELS`; on all other pages with a table label the page
# prints its number.
TABLE_LABELS: dict[str, dict[int, str]] = {"arxiv2024-liu-orbital-hall": {1: "1"}}
PAGE_OF = re.compile(r" of \d+$")  # the page count after a page number, "1 of 7"


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_pages_carry_their_printed_page_numbers(paper: Path) -> None:
    """#31: the page numbers the truth lists are the pages' labels. A page without one is
    labelled with the number its running head prints at its start or end when that number
    is the page's number plus one offset on every page whose head has such a number (#535,
    PrivacyScore: "2 Max Maass, ...", "PrivacyScore 3"); the pages in `TABLE_LABELS` take
    the label their file's page-label table states (#41); other pages have none."""
    doc = document(paper)
    furniture = truth(paper)["furniture"]
    printed = {
        # eLife prints "1 of 7": the page's label is its number (#1871)
        number: PAGE_OF.sub("", item["text"])
        for item in furniture
        if item["kind"] == "page-number"
        for number in item["pages"]
    }
    in_heads = {  # page -> numbers at the start or end of its running head, with their offset
        number: [(int(n), int(n) - number) for n in re.findall(r"^\d+|\d+$", item["text"])]
        for item in furniture
        if item["kind"] == "running-head" and len(item["pages"]) == 1
        for number in item["pages"]
    }
    offsets = {offset for found in in_heads.values() for _, offset in found}
    heads = {page: str(found[0][0]) for page, found in in_heads.items() if found}
    if len(offsets) != 1 or len(heads) < 2:
        heads = {}
    stated = TABLE_LABELS.get(paper.stem, {})
    expected = [
        printed.get(p.number) or heads.get(p.number) or stated.get(p.number, "")
        for p in doc.content.pages
    ]
    assert list(doc.page_labels) == expected


def _made_of(text: str, pieces: list[str]) -> bool:
    """True if the text is made up of whole pieces (a furniture text may span several lines)."""
    if any(text in piece for piece in pieces):
        return True
    for piece in sorted(pieces, key=len, reverse=True):
        if piece and piece in text:
            text = text.replace(piece, "", 1)
    return not text


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_verbatim_sentences_read_in_order(paper: Path) -> None:
    doc = document(paper)
    lines = [
        (number, letters(text))
        for b in doc.blocks
        if b.kind is not BlockKind.FURNITURE and b.text
        for number, text in printed_lines(doc, b)
    ]
    missing = [
        (item["page"], item["text"])
        for item in truth(paper)["verbatim"]
        if not _reads_in_order(letters(item["text"]), item["page"], lines)
    ]
    assert missing == [(page, text) for stem, page, text in NOT_YET_IN_ORDER if stem == paper.stem]


def printed_lines(doc: Document, block: Block) -> list[tuple[int, str]]:
    """The block's lines (its text between line breaks), each with the page it stands on."""
    items = doc.content.items()
    found = []
    for k, part in enumerate(block.parts):
        if k == 0 or block.text[part.start - 1] == "\n":
            found.append((items[part.item][0].number, part.start))
    ends = [start - 1 for _, start in found[1:]] + [len(block.text)]
    return [
        (number, block.text[start:end]) for (number, start), end in zip(found, ends, strict=True)
    ]


def _reads_in_order(target: str, page: int, lines: list[tuple[int, str]]) -> bool:
    """The sentence starts at the end of (or inside) a line on its page and goes on line by
    line in reading order. It may be interrupted at most `MAX_GAPS` times (a float, a
    footnote or the next page's top), each time by at most `MAX_SKIPPED_LINES` lines; two
    columns read in turn, line by line, interrupt it far more often."""
    for start, (number, text) in enumerate(lines):
        if number != page or not text:
            continue
        if target in text:
            return True
        cut = next((k for k in range(len(target), 0, -1) if text.endswith(target[:k])), 0)
        if cut and _goes_on(target[cut:], lines[start + 1 :], strict=cut < MIN_START):
            return True
    return False


def _goes_on(rest: str, lines: list[tuple[int, str]], strict: bool) -> bool:
    """The rest of a sentence follows in these lines. `strict`: its start was too short to be
    sure of, so the very next line must go on with it."""
    skipped, gaps = 0, 0
    for _, text in lines:
        if not text:
            continue
        if text.startswith(rest):
            return True
        if rest.startswith(text):
            rest, skipped, strict = rest[len(text) :], 0, False
            if not rest:
                return True
            continue
        if strict:
            return False
        if skipped == 0:
            gaps += 1
        skipped += 1
        if gaps > MAX_GAPS or skipped > MAX_SKIPPED_LINES:
            return False
    return False


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_verbatim_sentences_are_inside_one_block(paper: Path) -> None:
    """Word for word in one paragraph (spaces may be line breaks, and a word may be split
    by a hyphen at a line's end): not cut by a column or page break, a footnote, a
    figure or a table, nor by a wide gap that split one of its lines (#27)."""
    blocks = [b.text for b in doc_blocks(paper)]
    cut = {
        (paper.stem, item["page"], item["text"])
        for item in truth(paper)["verbatim"]
        if not any(word_for_word(item["text"]).search(text) for text in blocks)
    }
    assert cut == {key for key in NOT_YET_ONE_BLOCK if key[0] == paper.stem}


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_each_heading_is_a_block_of_its_own(paper: Path) -> None:
    """No heading is joined with the text before or after it, nor split (step 3 of #21
    gives these blocks their kind)."""
    blocks = [b.text.strip() for b in doc_blocks(paper)]
    joined_or_split = [
        heading["text"]
        for heading in truth(paper)["headings"]
        if (paper.stem, heading["text"]) not in NOT_YET_HEADINGS
        and not any(heading_block(heading["text"]).fullmatch(text) for text in blocks)
    ]
    assert joined_or_split == []


def heading_block(heading: str) -> re.Pattern[str]:
    """A truth heading as its block holds it: word for word (`word_for_word`), a run-in "1)"
    heading with the colon it prints after its title, which the truth drops (#963, #1763)."""
    found = word_for_word(heading)
    return re.compile(found.pattern + ":") if RUN_IN_NUMBER.match(heading) else found


def flattened(sections: tuple[Section, ...]) -> list[Section]:
    """The sections in reading order, each before its children."""
    return [s for section in sections for s in (section, *flattened(section.children))]


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_each_outline_entry_naming_a_truth_heading_is_its_heading_block(paper: Path) -> None:
    """#24: an outline entry whose title is a truth heading (its printed number taken off)
    falls on that HEADING block on its page; the other entries (the liu paper's title and
    its two bookmarks for unprinted headings) add no heading, so the truth stays met."""
    doc = document(paper)
    names: dict[str, set[str]] = {}  # two headings may share a title (regMMD, #1698)
    for heading in truth(paper)["headings"]:
        name = " ".join(PRINTED_NUMBER.sub("", heading["text"], count=1).split())
        names.setdefault(name, set()).add(heading["text"])
    pages = {item: page.number for item, (page, _) in doc.content.items().items()}
    on_pages = {
        (pages[block.parts[0].item], block.text.replace("\n", " "))
        for block in doc.blocks
        if block.kind is BlockKind.HEADING
    }
    missed = [
        entry
        for entry in doc.content.outline
        if (name := " ".join(entry.title.split())) in names
        and not any((entry.page, heading) in on_pages for heading in names[name])
    ]
    assert missed == []


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_the_sections_are_the_truth_headings(paper: Path) -> None:
    """Every truth heading, with its level and nothing else, in reading order (step 3)."""
    expected = [
        (heading["text"], heading["level"])
        for heading in truth(paper)["headings"]
        if (paper.stem, heading["text"]) not in NOT_YET_HEADINGS
    ]
    found = [(section.title, section.level) for section in flattened(document(paper).sections)]
    assert found == expected


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_each_section_starts_at_its_heading_with_its_printed_number(paper: Path) -> None:
    """Exception (#456, D-755): a publisher section from the outline starts at its page's
    first block; it has no heading. The corpus papers have none."""
    doc = document(paper)
    pages = {item: page.number for item, (page, _) in doc.content.items().items()}
    firsts: dict[int, int] = {}
    for index, block in enumerate(doc.blocks):
        if block.parts:
            firsts.setdefault(pages[block.parts[0].item], index)
    publisher = [s.start for s in flattened(doc.sections) if s.publisher]
    assert set(publisher) <= set(firsts.values()) | {0}
    sections = [s for s in flattened(doc.sections) if not s.publisher]
    headings = [i for i, block in enumerate(doc.blocks) if block.kind is BlockKind.HEADING]
    assert [section.start for section in sections] == headings
    expected = [
        heading["text"]
        for heading in truth(paper)["headings"]
        if (paper.stem, heading["text"]) not in NOT_YET_HEADINGS
    ]
    labels = [doc.blocks[section.start].label for section in sections]
    assert labels == printed_numbers(expected)


def printed_numbers(texts: list[str]) -> list[str]:
    """The number each heading prints: digits always, a capital letter only where more
    than one heading is numbered by letters ("A", "A.1"), not a title's one-letter first
    word ("A Note on Ethics")."""
    found = [number[1] if (number := PRINTED_NUMBER.match(text)) else "" for text in texts]
    letters = {number for number in found if number[:1].isalpha()}
    return [n if not n[:1].isalpha() or len(letters) > 1 else "" for n in found]


def test_printed_numbers_follow_the_truth_text() -> None:
    assert printed_numbers(["Abstract", "1 Intro", "2.1 Set", "A Proofs", "A.1 Lemma"]) == [
        "",
        "1",
        "2.1",
        "A",
        "A.1",
    ]
    assert printed_numbers(["1 Intro", "A Note on Ethics"]) == ["1", ""]
    ieee = ["I. Intro", "II. Method", "A. Setup", "1) Hardware", "IV. Results", "References"]
    assert printed_numbers(ieee) == ["I", "II", "A", "1)", "IV", ""]


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_the_footnotes_are_the_truth_footnotes(paper: Path) -> None:
    """Every note below a footnote rule is a footnote block with its mark as printed, page
    by page in reading order, and nothing else is a footnote (step 3, PR C1)."""
    doc = document(paper)
    found: dict[int, list[str]] = {}
    for block in doc.blocks:
        if block.kind is BlockKind.FOOTNOTE:
            found.setdefault(page_of(doc, block), []).append(block.label)
    expected: dict[int, list[str]] = {}
    for note in truth(paper)["footnotes"]:
        for mark in note["marks"]:
            if (paper.stem, note["page"], mark) not in NOT_YET_FOOTNOTES:
                expected.setdefault(note["page"], []).append(mark)
    assert found == expected


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_a_footnote_caption_or_list_item_opens_with_its_label(paper: Path) -> None:
    opening = {BlockKind.FOOTNOTE, BlockKind.CAPTION, BlockKind.LIST_ITEM}
    for block in document(paper).blocks:
        if block.kind in opening:
            assert block.text.lstrip().startswith(block.label)


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_the_captions_are_the_truth_captions(paper: Path) -> None:
    """Every caption label in the truth's tables, figures and algorithms is a caption block
    on its page, and nothing else is a caption (step 3, PR C2; "" is a figure without a
    caption)."""
    doc = document(paper)
    found: dict[int, list[str]] = {}
    for block in doc.blocks:
        if block.kind is BlockKind.CAPTION:
            found.setdefault(page_of(doc, block), []).append(block.label)
    expected: dict[int, list[str]] = {}
    for key in ("tables", "figures", "algorithms"):
        for entry in truth(paper).get(key, []):
            labels = [
                label
                for label in entry["labels"]
                if label and found_yet(paper, entry["page"], label)
            ]
            if labels:
                expected.setdefault(entry["page"], []).extend(labels)
    assert {page: sorted(labels) for page, labels in found.items()} == {
        page: sorted(labels) for page, labels in expected.items()
    }


def placeholders(doc: Document, kind: BlockKind) -> dict[int, int]:
    """How many blocks of the kind each page holds."""
    found: dict[int, int] = {}
    for block in doc.blocks:
        if block.kind is kind:
            found[page_of(doc, block)] = found.get(page_of(doc, block), 0) + 1
    return found


def found_yet(paper: Path, page: int, label: str) -> bool:
    """Whether layout should find the truth caption label: not a known gap."""
    return (paper.stem, page, label) not in NOT_YET_CAPTIONS


def truth_count(paper: Path, key: str) -> dict[int, int]:
    counts = {
        entry["page"]: sum(found_yet(paper, entry["page"], label) for label in entry["labels"])
        for entry in truth(paper).get(key, [])
    }
    return {page: count for page, count in counts.items() if count}


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_the_tables_are_the_truth_tables(paper: Path) -> None:
    """Each truth table is one TABLE block on its page (step 3, PR D1)."""
    assert placeholders(document(paper), BlockKind.TABLE) == truth_count(paper, "tables")


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_the_figures_are_the_truth_figures_and_algorithms(paper: Path) -> None:
    """Each truth figure is one FIGURE block on its page, and so is each algorithm, unless
    it is printed inside a figure (nowak's Figure 1 holds Algorithms 1 and 2, D-89)."""
    expected = truth_count(paper, "figures")
    for page, count in truth_count(paper, "algorithms").items():
        _, inside = ALGORITHMS_IN_FIGURES.get((paper.stem, page), ("", ()))
        expected[page] = expected.get(page, 0) + count - len(inside)
    for stem, page in NUMBERED_AS_FORMULAS:
        if stem == paper.stem:
            expected[page] -= 1
    for (stem, page), (today, _issue) in NOT_YET_FIGURES.items():
        if stem == paper.stem:
            expected[page] = today
    assert placeholders(document(paper), BlockKind.FIGURE) == {
        k: n for k, n in expected.items() if n
    }


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_the_code_blocks_are_the_truth_code_blocks(paper: Path) -> None:
    """Each code listing is one CODE block on its page; a monospace URL is not one (#280)."""
    expected = {entry["page"]: entry["count"] for entry in truth(paper)["code_blocks"]}
    assert placeholders(document(paper), BlockKind.CODE) == expected


def test_algorithms_inside_figures_share_the_figure_block() -> None:
    """The captions of an algorithm printed inside a figure name the figure's block."""
    for (stem, page), (figure, algorithms) in ALGORITHMS_IN_FIGURES.items():
        doc = document(CORPUS / "papers" / f"{stem}.pdf")
        named = {
            block.label: block.describes
            for block in doc.blocks
            if block.kind is BlockKind.CAPTION and page_of(doc, block) == page
        }
        assert named[figure] is not None
        assert [named[label] for label in algorithms] == [named[figure]] * len(algorithms)


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_each_truth_caption_names_a_block_of_its_kind(paper: Path) -> None:
    """Every caption label in the truth's tables, figures and algorithms names (`describes`)
    a TABLE (for a table) or FIGURE block on its page (step 3, PR D1, D-86)."""
    doc = document(paper)
    named = {}
    for block in doc.blocks:
        if block.kind is BlockKind.CAPTION and block.describes is not None:
            target = doc.blocks[block.describes]
            named[(page_of(doc, block), block.label)] = (page_of(doc, target), target.kind)
    wrong = []
    for key in ("tables", "figures", "algorithms"):
        for entry in truth(paper).get(key, []):
            kind = BlockKind.TABLE if key == "tables" else BlockKind.FIGURE
            for label in filter(None, entry["labels"]):
                if not found_yet(paper, entry["page"], label):
                    continue
                if named.get((entry["page"], label)) != (entry["page"], kind):
                    wrong.append((entry["page"], label))
    assert wrong == []


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_no_figure_is_only_lines(paper: Path) -> None:
    """A rule, a frame or an arrow alone is not a figure (#51): each FIGURE block holds a
    picture, a drawing thicker than a line, or text."""
    doc = document(paper)
    items = doc.content.items()
    for block in doc.blocks:
        if block.kind is BlockKind.FIGURE:
            boxes = [items[part.item][1].box for part in block.parts]
            thick = [b for b in boxes if b and min(b.x1 - b.x0, b.y1 - b.y0) > LINE_WIDTH]
            pictures = [p for p in block.parts if p.item in pictures_of(doc)]
            assert block.text or thick or pictures, block.parts


def pictures_of(doc: Document) -> set[str]:
    return {picture.id for page in doc.content.pages for picture in page.pictures}


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_the_formula_numbers_are_the_truth_numbers(paper: Path) -> None:
    """Each numbered display formula is one FORMULA block labelled with its number as
    printed, in reading order, page by page (step 3, PR D2, D-93)."""
    expected = {
        e["page"]: e["numbers"] for e in truth(paper).get("formula_numbers", []) if e["numbers"]
    }
    doc = document(paper)
    found: dict[int, list[str]] = {}
    for block in doc.blocks:
        if block.kind is BlockKind.FORMULA and block.label:
            found.setdefault(page_of(doc, block), []).append(block.label)
    assert found == expected


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_the_unnumbered_formulas_are_the_truth_formulas(paper: Path) -> None:
    """Each display formula printed without a number is one FORMULA block without a label."""
    expected = {e["page"]: e["count"] for e in truth(paper).get("unnumbered_formulas", [])}
    for (stem, page), (today, _issue) in NOT_YET_FORMULAS.items():
        if stem == paper.stem:
            expected[page] = today
    expected = {page: count for page, count in expected.items() if count}
    doc = document(paper)
    found: dict[int, int] = {}
    for block in doc.blocks:
        if block.kind is BlockKind.FORMULA and not block.label:
            found[page_of(doc, block)] = found.get(page_of(doc, block), 0) + 1
    assert found == expected


def test_a_figure_numbered_as_a_formula_is_held_by_that_formula() -> None:
    """The truth figure printed with an equation number is in the FORMULA with that number."""
    for (stem, page), number in NUMBERED_AS_FORMULAS.items():
        doc = document(CORPUS / "papers" / f"{stem}.pdf")
        formula = next(
            block
            for block in doc.blocks
            if block.kind is BlockKind.FORMULA
            and block.label == number
            and page_of(doc, block) == page
        )
        assert [p for p in formula.parts if p.item in pictures_of(doc)]


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_each_line_stands_in_its_block_as_found(paper: Path) -> None:
    """Every printed line's text stands at its part's place in its block's text, as found:
    no letter dropped or added when blocks are cut and kept (D-57)."""
    doc = document(paper)
    items = doc.content.items()
    wrong = []
    for block in doc.blocks:
        for part in block.parts:
            item = items[part.item][1]
            if isinstance(item, TextLine):
                found = block.text[part.start : part.start + len(item.text)]
                if found != item.text:
                    wrong.append((part.item, item.text, found))
    assert wrong == []


# Formulas whose every printed piece the #61 checked, by the items they hold:
# nowak's Eq. (14), two rows each with its limits; arsiwalla's Eq. (2), a diagram of six
# terms joined by eight arrows.
WHOLE_FORMULAS = {
    ("acl2023-nowak-prefix-probabilities", "14"): {f"p4-l{k}" for k in range(16, 26)},
    ("arxiv2024-arsiwalla-qualia-meaning", "2"): (
        {f"p13-l{k}" for k in range(14, 23)} | {f"p13-d{k}" for k in range(1, 9)}
    ),
}


@pytest.mark.parametrize(("paper", "label"), sorted(WHOLE_FORMULAS), ids=str)
def test_a_formula_holds_all_its_pieces(paper: str, label: str) -> None:
    doc = document(CORPUS / "papers" / f"{paper}.pdf")
    found = [b for b in doc.blocks if b.kind is BlockKind.FORMULA and b.label == label]
    assert len(found) == 1
    assert {part.item for part in found[0].parts} == WHOLE_FORMULAS[paper, label]


def test_qiu_s_last_lines_of_maths_stay_in_their_sentences() -> None:
    """Qiu p24 ends two sentences in a line of maths under a full prose line, at the
    paragraph's spacing, its subscripts outnumbering its base letters: each is the
    paragraph's last line, not a paragraph of its own (#2020)."""
    doc = document(CORPUS / "papers" / "arxiv2026-qiu-bilevel.pdf")
    for lead, maths in (("p24-l12", "p24-l13"), ("p24-l45", "p24-l46")):
        found = [b for b in doc.blocks if maths in {part.item for part in b.parts}]
        assert len(found) == 1
        assert found[0].kind is BlockKind.PARAGRAPH
        assert lead in {part.item for part in found[0].parts}, found[0].text
        assert found[0].text.endswith("Lemma C.3 with\nByt−1 = By,jt = By."), found[0].text  # noqa: RUF001 (as Qiu prints it)


def test_the_known_gaps_name_real_truth_items() -> None:
    """A known gap names a truth item of its kind on its page, and a page's count today
    differs from the truth's, so the lists can't hide a typo."""
    for stem, page, kind in [*NOT_YET_FURNITURE, *NOT_YET_ROLES]:
        items = truth(CORPUS / "papers" / f"{stem}.pdf")["furniture"]
        assert any(i["kind"] == kind and page in i["pages"] for i in items), (stem, page, kind)
    for (_stem, _page, kind), (today, _issue) in NOT_YET_ROLES.items():
        assert today != kind
    for gaps, key in ((NOT_YET_FIGURES, "figures"), (NOT_YET_FORMULAS, "unnumbered_formulas")):
        for (stem, page), (today, _issue) in gaps.items():
            entries = truth(CORPUS / "papers" / f"{stem}.pdf")[key]
            counts = {e["page"]: len(e.get("labels", [])) or e.get("count", 0) for e in entries}
            assert counts.get(page, 0) != today, (stem, page, key)
    for (stem, page), (today, _issue) in NOT_YET_COLUMNS.items():  # Qiu's, #1699
        assert truth(CORPUS / "papers" / f"{stem}.pdf")["columns"][page - 1] != today
    for stem, page, label in NOT_YET_CAPTIONS:
        facts = truth(CORPUS / "papers" / f"{stem}.pdf")
        labels = [
            name
            for key in ("tables", "figures", "algorithms")
            for entry in facts.get(key, [])
            if entry["page"] == page
            for name in entry["labels"]
        ]
        assert label in labels, (stem, page, label)


def test_headings_not_yet_found_are_still_in_the_truth() -> None:
    """A known gap names a real truth heading, so the list can't hide a typo."""
    for stem, text in NOT_YET_HEADINGS:
        paper = CORPUS / "papers" / f"{stem}.pdf"
        assert text in [heading["text"] for heading in truth(paper)["headings"]]
        assert text not in [section.title for section in flattened(document(paper).sections)]


def test_the_underbrace_in_nowak_footnote_1_stands_in_its_line() -> None:
    """#58 (D-329, D-332): nowak p1's underbrace of "n times", drawn in two halves inside
    footnote 1's line "| {z }" (p1-l48), is read just after that line, not after footnote 2."""
    paper = CORPUS / "papers" / "acl2023-nowak-prefix-probabilities.pdf"
    doc = document(paper)
    note = next(b for b in doc.blocks if b.kind is BlockKind.FOOTNOTE and b.label == "1")
    items = [p.item for p in note.parts]
    at = items.index("p1-l48")
    assert items[at + 1 : at + 3] == ["p1-d7", "p1-d8"]
    end = note.parts[at].start + len("| {z }")
    assert {p.start for p in note.parts[at + 1 : at + 3]} == {end}


def word_for_word(sentence: str) -> re.Pattern[str]:
    """The sentence as a block may hold it: any white space where it has a space, and a
    line break after a hyphen, or after a letter that a hyphen and a line break may follow
    (the truth drops a hyphen that only splits a word)."""
    pattern = []
    for ch in sentence:
        if ch.isspace():
            pattern.append(r"\s+")
        elif ch == "-":
            pattern.append(r"-\n?")
        else:
            pattern.append(re.escape(ch) + (r"(?:-\n)?" if ch.isalpha() else ""))
    return re.compile("".join(pattern))


def doc_blocks(paper: Path) -> list[Block]:
    return [b for b in document(paper).blocks if b.kind is not BlockKind.FURNITURE]


def graphic_runs(block: Block, lines: set[str]) -> str:
    """The block's graphic parts as runs read one after another at one place in its text:
    "p1-d7@119", or "p3-d1..p3-d9 (9)@0" for a longer run ("" if it holds no graphic)."""
    runs = []
    for (graphic, start), group in itertools.groupby(
        block.parts, key=lambda part: (part.item not in lines, part.start)
    ):
        if not graphic:
            continue
        found = list(group)
        first, last = found[0].item, found[-1].item
        runs.append(
            f"{first}@{start}" if first == last else f"{first}..{last} ({len(found)})@{start}"
        )
    return " ".join(runs)


# Liu's inline fractions in running text (#202): numerator and denominator as each paragraph
# reads them. The first five were joined before D-575 ("eℏ2me", "1ℏ", "∂Emq∂q", "iℏ", "eEℏ");
# the last three already read with a space (digits under digits, #128, or white printed).
LIU_FRACTIONS = (
    "µB = eℏ 2me . The",
    "= 1 ℏ ∂Emq ∂q δm,m′",  # noqa: RUF001 (as liu prints it)
    "+ i ℏ",
    "Eq = eE ℏ · iRmm′q",  # noqa: RUF001 (as liu prints it)
    "σextOH = 21 22σtotOH",  # noqa: RUF001 (as liu prints it)
    "Lˆ = m0 4 (rˆ",  # noqa: RUF001 (as liu prints it)
    "i∂δ(q−q′) ∂qδm,m′",  # noqa: RUF001 (as liu prints it)
    "cos ϕ∂Θ(EF−Eq) ∂Eq",  # noqa: RUF001 (as liu prints it)
)


def test_liu_s_inline_fractions_read_their_parts_apart() -> None:
    paper = CORPUS / "papers" / "arxiv2024-liu-orbital-hall.pdf"
    paragraphs = [
        b.text.replace("\n", " ") for b in document(paper).blocks if b.kind is BlockKind.PARAGRAPH
    ]
    for printed in LIU_FRACTIONS:
        assert any(printed in text for text in paragraphs), printed


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_golden_file(paper: Path, snapshot: SnapshotAssertion) -> None:
    assert golden_text(paper.name, document(paper)) == snapshot


def golden_text(name: str, doc: Document) -> str:
    """Every block of the document, one per line, then the section tree (also used for the
    documents without positions, #75)."""
    lines = {line.id for page in doc.content.pages for line in page.lines}
    out = [f"{name}  language {doc.language}  blocks {len(doc.blocks)}"]
    out.append("page labels  " + " ".join(label or "-" for label in doc.page_labels))
    for index, block in enumerate(doc.blocks):
        first, last = block.parts[0].item, block.parts[-1].item
        items = first if first == last else f"{first}..{last} ({len(block.parts)})"
        text = block.text.replace("\n", "\\n")  # one block per line of the golden file
        kind = f"{block.kind.value}/{block.role.value}" if block.role else block.kind.value
        kind += f" ({block.label})" if block.label else ""
        kind += f" -> {block.describes}" if block.describes is not None else ""
        drawn = graphic_runs(block, lines)
        drawn = f"  {{{drawn}}}" if drawn else ""
        out.append(f"{index}  p{page_of(doc, block)}  {kind}  [{items}]{drawn}  {text}")
    out.append("sections")
    for section in flattened(doc.sections):
        indent = "  " * section.level
        out.append(
            f"{indent}{section.level}  blocks {section.start}-{section.end}  {section.title}"
        )
    return "\n".join(out) + "\n"


# Printed lines of the corpus that #125 and #126 put right, read as the page prints them:
# an accent drawn as its own glyph on its letter, and a line under a tall brace on its own
# (#671). No truth sentence covers them, so a golden update alone could undo it.
ACUTE, CARON, DASH = (unicodedata.lookup(n) for n in ("ACUTE ACCENT", "CARON", "EN DASH"))
PRINTED_AS_ON_THE_PAGE = {
    "acl2023-chi-plue": (
        "Suchin Gururangan, Ana Marasović, Swabha\n",
        f"({{SOUPS}} 2016), pages\n321{DASH}340.",
        f"({{USENIX}} Security 18), pages\n531{DASH}548.",
    ),
    "acl2023-hardt-ellipsis": ("Ana Marasović, Noah A\nSmith, and Matt Gardner.",),
    "arxiv2024-liu-orbital-hall": (
        f"J. Železn{ACUTE}y, I. M. Miron, T. Jungwirth,\nJ. Sinova",
        "L. Šmejkal,\nT. Jungwirth",
    ),
}


@pytest.mark.parametrize("stem", sorted(PRINTED_AS_ON_THE_PAGE))
def test_accents_and_lines_under_braces_read_as_printed(stem: str) -> None:
    (paper,) = [p for p in PAPERS if p.stem == stem]
    texts = [block.text for block in document(paper).blocks]
    for printed in PRINTED_AS_ON_THE_PAGE[stem]:
        assert any(printed in text for text in texts), printed
    lines = [line for text in texts for line in text.split("\n")]
    assert not any(line.strip() in (ACUTE, CARON) for line in lines)
    assert not any(line.endswith((f" {ACUTE}", f",{ACUTE}", f" {CARON}")) for line in lines)
