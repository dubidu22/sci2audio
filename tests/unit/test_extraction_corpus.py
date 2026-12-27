"""PDF extraction on the corpus papers: the ground truth and golden files (Issue #23, D-60).

Extraction decides nothing, so the truth files (#16) are checked only for what must be
*recorded*: the page count, the title, every verbatim sentence and every piece of furniture on
its page. Order, headings and furniture removal are checked in the layout tests.

The outline (PDF bookmarks, #24) is checked entry by entry as stored, and against the truth
headings: every entry names a truth heading once its printed number is taken off, except the
entries listed in `NOT_TRUTH_HEADINGS` with their reason (D-269).

The golden files show the metadata and the outline, then each line's text and style and
each picture and drawing with its box, page by page. Accept a
wanted change with `uv run pytest --snapshot-update` and explain the diff in the PR.

A font the PDF doesn't embed (the arXiv stamp's Times-Roman) is drawn with a substitute font
that differs between Linux, macOS and Windows, and so do the boxes of its text; the golden files
leave those boxes out, so they match on every system. The text and style are still checked.
"""

import ctypes
import re
import tomllib
from functools import cache
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as raw
import pytest
from syrupy.assertion import SnapshotAssertion

from sci2audio.core import Content, OutlineEntry, Page, TextLine
from sci2audio.extraction import extract_pdf

pytestmark = pytest.mark.timeout(120)

CORPUS = Path(__file__).resolve().parents[1] / "corpus"
PAPERS = sorted((CORPUS / "papers").glob("*.pdf"))
IDS = [paper.stem for paper in PAPERS]


# Each corpus paper's bookmarks as stored (titles with their spaces, level, page), matched
# against the truth headings by the test below. The ACL papers have none.
OUTLINES: dict[str, tuple[OutlineEntry, ...]] = {
    "acl2023-chi-plue": (),
    "acl2023-hardt-ellipsis": (),
    "acl2023-nowak-prefix-probabilities": (),
    "arxiv2017-maass-privacyscore": (  # the LNI class keeps the printed numbers
        OutlineEntry("1 Einleitung", 1, 1),
        OutlineEntry("2 Verwandte Arbeiten", 1, 2),
        OutlineEntry("3 PrivacyScore im Überblick", 1, 3),
        OutlineEntry("4 Sicherheits- und Privatheitstests", 1, 5),
        OutlineEntry("5 Ethische Fragestellungen", 1, 6),
        OutlineEntry("6 Rechtliche Fragestellungen", 1, 6),
        OutlineEntry("7 Schlussbemerkungen", 1, 12),
    ),
    # IEEEtran's bookmarks (#1697): numbers in hyperref's own form ("II-A", "III-B1", "A1"),
    # titles as typed, where the page prints them in small capitals; ACKNOWLEDGEMENTS and
    # REFERENCES have none
    "arxiv2021-jones-scaling-laws": (
        OutlineEntry("I Introduction", 1, 1),
        OutlineEntry("II Background", 1, 1),
        OutlineEntry("II-A Scaling Laws", 2, 1),
        OutlineEntry("II-B AlphaZero", 2, 1),
        OutlineEntry("II-C Hex", 2, 2),
        OutlineEntry("II-D Ratings and Elo", 2, 2),
        OutlineEntry("III Methods", 1, 2),
        OutlineEntry("III-A AlphaZero", 2, 2),
        OutlineEntry("III-B Models", 2, 3),
        OutlineEntry("III-B1 Board size", 3, 3),
        OutlineEntry("III-B2 Agent architecture", 3, 3),
        OutlineEntry("III-B3 Run length", 3, 3),
        OutlineEntry("III-B4 Snapshots", 3, 3),
        OutlineEntry("III-C Evaluation", 2, 3),
        OutlineEntry("III-C1 Hyperparameters", 3, 3),
        OutlineEntry("III-D Hardware", 2, 4),
        OutlineEntry("III-E Curve fitting", 2, 4),
        OutlineEntry("IV Results", 1, 4),
        OutlineEntry("IV-A Frontier parameters", 2, 4),
        OutlineEntry("IV-A1 Slope", 3, 4),
        OutlineEntry("IV-A2 Perfect play", 3, 4),
        OutlineEntry("IV-A3 Takeoff", 3, 4),
        OutlineEntry("IV-A4 Random play", 3, 4),
        OutlineEntry("IV-B Predictive errors", 2, 4),
        OutlineEntry("IV-C Train-test trade-off", 2, 4),
        OutlineEntry("V Discussion", 1, 5),
        OutlineEntry("Appendix", 1, 7),
        OutlineEntry("A AlphaZero Implementation", 2, 7),
        OutlineEntry("A1 Small networks", 3, 7),
        OutlineEntry("A2 Vectorization", 3, 7),
        OutlineEntry("A3 Regularized tree search", 3, 7),
        OutlineEntry("A4 Large batches", 3, 7),
        OutlineEntry("A5 Small buffer", 3, 7),
        OutlineEntry("A6 Validity", 3, 7),
        OutlineEntry("B Handling Non-Transitivity", 2, 8),
        OutlineEntry("C Alternate curve models", 2, 8),
        OutlineEntry("D Software", 2, 8),
    ),
    # Typst's bookmarks (#1698): titles without their printed numbers; "Abstract" has none,
    # and two subsections share the title "Dataset and model"
    "computo2025-alquier-regmmd": (
        OutlineEntry("Introduction", 1, 2),
        OutlineEntry("Statistical background", 1, 3),
        OutlineEntry("Parametric estimation", 2, 3),
        OutlineEntry("Regression", 2, 4),
        OutlineEntry("Package content and implementation", 1, 4),
        OutlineEntry("Overview of the function mmd_est", 2, 5),
        OutlineEntry("Overview of the function mmd_reg", 2, 7),
        OutlineEntry("Kernels and bandwidth parameters", 2, 8),
        OutlineEntry("Optimization methods", 2, 8),
        OutlineEntry("Available models", 2, 10),
        OutlineEntry("Detailed examples", 1, 10),
        OutlineEntry("Toy example: robust estimation in the univariate Gaussian model", 2, 10),
        OutlineEntry("Robust linear regression", 2, 15),
        OutlineEntry("Dataset and model", 3, 15),
        OutlineEntry("Data preparation", 3, 16),
        OutlineEntry("OLS estimation", 3, 16),
        OutlineEntry("MMD estimation with the default settings", 3, 17),
        OutlineEntry("Tuning the fit in MMD estimation", 3, 18),
        OutlineEntry("Robust Poisson regression", 2, 19),
        OutlineEntry("Dataset and model", 3, 19),
        OutlineEntry("GLM estimation", 3, 19),
        OutlineEntry("MMD estimation with default setting", 3, 19),
        OutlineEntry("Conclusion", 1, 21),
        OutlineEntry("References", 1, 21),
        OutlineEntry("Session information", 1, 23),
    ),
    "arxiv2024-arsiwalla-qualia-meaning": (
        OutlineEntry("Introduction", 1, 2),
        OutlineEntry("Subjective Meaning in Phenomenology of Experience", 1, 4),
        OutlineEntry("Do Raw Feels Have Subjective Meaning? ", 1, 9),
        OutlineEntry("The Formal Structure of Meaning", 1, 11),
        OutlineEntry("Discussion ", 1, 18),
    ),
    "arxiv2024-liu-orbital-hall": (
        OutlineEntry(
            "Dominance of extrinsic scattering mechanisms in the orbital Hall effect: graphene,"
            " transition metal dichalcogenides and topological antiferromagnets",
            1,
            1,
        ),
        OutlineEntry("Abstract", 2, 1),
        OutlineEntry("References", 2, 4),
    ),
    # the NeurIPS preprint style's bookmarks (#1699): titles without their printed numbers;
    # Abstract, Acknowledgements and References have none, and two pairs of headings share a
    # title ("Deep Hyper-Representation" in A.1 and A.2, and D's and E's "Descent in the …")
    "arxiv2026-qiu-bilevel": (
        OutlineEntry("Introduction", 1, 1),
        OutlineEntry("Related Work", 1, 3),
        OutlineEntry("The LeGo-BiO Algorithm", 1, 4),
        OutlineEntry("Theoretical Performance Analysis", 1, 6),
        OutlineEntry("Assumptions", 2, 6),
        OutlineEntry("Main Convergence Results", 2, 7),
        OutlineEntry("Numerical Experiments", 1, 8),
        OutlineEntry("Conclusion", 1, 10),
        OutlineEntry("Experimental Details and Additional Results", 1, 13),
        OutlineEntry("Additional Experimental Results", 2, 13),
        OutlineEntry("Deep Hyper-Representation", 3, 13),
        OutlineEntry("Experimental Details", 2, 14),
        OutlineEntry("Deep Hyper-Representation", 3, 14),
        OutlineEntry("Adversarial Training", 3, 15),
        OutlineEntry("Data Weighting for LLM Alignment", 2, 15),
        OutlineEntry("Discussion", 1, 16),
        OutlineEntry("Coordinate-Wise Design", 2, 16),
        OutlineEntry("Extension to Set-Valued LL Solutions", 2, 16),
        OutlineEntry("Supporting Lemmas", 1, 17),
        OutlineEntry("Theoretical Analysis for LeGo-BiO in Deterministic Setting", 1, 19),
        OutlineEntry("Descent in the Upper-Level Objective Function", 2, 19),
        OutlineEntry("Descent in the Gradient Approximation Error", 2, 19),
        OutlineEntry("Descent in the Potential Function", 2, 21),
        OutlineEntry("Proof of Theorem 4.6", 2, 22),
        OutlineEntry("Theoretical Analysis for LeGo-BiO in Stochastic Setting", 1, 22),
        OutlineEntry("Descent in the Upper-Level Objective Function", 2, 22),
        OutlineEntry("Descent in the Gradient Approximation Error", 2, 24),
        OutlineEntry("Descent in the Potential Function", 2, 25),
        OutlineEntry("Proof of Theorem 4.8", 2, 26),
        OutlineEntry("Broader Impacts", 1, 27),
    ),
    # eLife's bookmarks (#1871): the title as the single top entry, the headings under it
    "elife2026-fine-theory": (
        OutlineEntry("The power of theory in the life\N{NO-BREAK SPACE}sciences", 1, 1),
        OutlineEntry("What is a theory?", 2, 1),
        OutlineEntry("Darwin, the theoretical biologist", 2, 2),
        OutlineEntry("Schrödinger and the information age of biology", 2, 2),
        OutlineEntry("Theory in the age of cell-resolved computational biology", 2, 3),
        OutlineEntry("Changes to the practice of biology", 2, 4),
        OutlineEntry("Acknowledgements", 2, 5),
        OutlineEntry("References", 2, 5),
    ),
    "joss2021-waskom-seaborn": (
        OutlineEntry("Summary", 1, 1),
        OutlineEntry("Statement of need", 1, 1),
        OutlineEntry("Example", 1, 1),
        OutlineEntry("Overview", 1, 2),
        OutlineEntry("Acknowledgements", 1, 4),
        OutlineEntry("References", 1, 4),
    ),
    "joss2022-biggs-pymedphys": (
        OutlineEntry("Summary", 1, 1),
        OutlineEntry("Statement of need", 1, 1),
        OutlineEntry("Acknowledgements", 1, 2),
        OutlineEntry("References", 1, 2),
    ),
    "sci2audio-ieee-sample": (),  # typeset without hyperref: no bookmarks (#799)
    "sci2audio-sample-superscript-citations": (),  # without hyperref too (#1505)
    "zfpp2026-bartmann-klimaethik": (  # Word's: every paragraph with a heading's style
        OutlineEntry(
            "How climate ethics is rethinking its subject matter: On the conceptualization of "
            "climate change",
            1,
            1,
        ),
        OutlineEntry("1 Einleitung", 1, 2),
        OutlineEntry("2 Der Klimawandel – ein „Hyperobjekt“?", 1, 3),  # noqa: RUF001
        OutlineEntry("3 Ethik des Klimawandels – Das distributive Paradigma", 1, 6),  # noqa: RUF001
        OutlineEntry("4 Klimaverantwortung und strukturelle Ungerechtigkeit", 1, 10),
        OutlineEntry("5 Nonanthropozentrismus und Biodiversität", 1, 14),
        OutlineEntry("6 Fazit", 1, 17),
        OutlineEntry("Literatur", 1, 18),
        OutlineEntry("Leere Seite", 1, 24),
    ),
}
# Outline entries that are not truth headings, with the reason (D-269). The liu paper is set in
# PRL style: its truth has no headings at all.
NOT_TRUTH_HEADINGS = {
    # the paper's title, as the single top entry over the rest (a "title root")
    ("arxiv2024-liu-orbital-hall", 1): "title",
    # bookmarks for headings the page does not print
    ("arxiv2024-liu-orbital-hall", 2): "not printed",
    ("arxiv2024-liu-orbital-hall", 3): "not printed",
    ("elife2026-fine-theory", 1): "title",
    ("zfpp2026-bartmann-klimaethik", 1): "the title in English",
    # the bookmark of the blank last page
    ("zfpp2026-bartmann-klimaethik", 9): "not printed",
}
PRINTED_NUMBER = re.compile(r"^(?:\d+|[A-Z])(?:\.\d+)* ")  # "2.1 ", "A ": at the start only
# IEEE's printed numbers, "IV. ", "A. ", "1) " (#1697); the bookmark of each holds hyperref's
# form of the number, "IV ", "IV-A ", "IV-A1 ", and in the appendix "A ", "A1 "
IEEE_PRINTED_NUMBER = re.compile(r"^(?:[IVXL]+\.|[A-Z]\.|\d{1,2}\)) ")
IEEE_OUTLINE_NUMBER = re.compile(r"^(?:[IVXL]+(?:-[A-Z]\d*)?|[A-Z]\d*) ")
# Words of the verbatim sentences not yet recorded, as (paper, page, word in `letters`), each
# with the Issue that records them. Empty since #1764: the IEEE sample's maths letters
# (unicode-math), outside the Basic Multilingual Plane, are read.
NOT_YET_RECORDED: dict[tuple[str, int, str], int] = {}


@cache
def content(paper: Path) -> Content:
    return extract_pdf(paper)


def truth(paper: Path) -> dict:
    return tomllib.loads((CORPUS / "truth" / f"{paper.stem}.toml").read_text(encoding="utf-8"))


def squeezed(text: str) -> str:
    """The text without any white space, so spacing differences don't matter."""
    return re.sub(r"\s+", "", text)


def letters(text: str) -> str:
    """Only letters and digits, lower case: hyphens and spaces at line ends don't matter."""
    return "".join(ch for ch in text.casefold() if ch.isalnum())


def page_text(page: Page) -> str:
    return " ".join(line.text for line in page.lines)


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_every_page_is_recorded(paper: Path) -> None:
    assert len(content(paper).pages) == truth(paper)["pages"]


@pytest.mark.parametrize(
    ("name", "creator", "producer"),
    [
        ("elife2026-fine-theory", "Adobe InDesign 15.1 (Windows)", "Adobe PDF Library 15.0"),
        ("acl2023-chi-plue", "LaTeX with hyperref", "pdfTeX-1.40.25"),
        ("arxiv2026-qiu-bilevel", "arXiv GenPDF (tex2pdf:07e334b)", "pikepdf 8.15.1"),
    ],
)
def test_the_programs_that_made_the_file_are_recorded(
    name: str, creator: str, producer: str
) -> None:
    """As the file's Creator and Producer state them: the line-end hyphen step trusts TeX's
    patterns only on a file a TeX program made (#2097)."""
    meta = content(CORPUS / "papers" / f"{name}.pdf").metadata
    assert (meta.creator, meta.producer) == (creator, producer)


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_the_title_is_on_page_one(paper: Path) -> None:
    """As the truth writes it: a hyphen that only splits a word at a line's end left out
    (regMMD's "maxi-/mum", #1698)."""
    title = truth(paper)["title"]
    first = content(paper).pages[0]
    joined = re.sub(r"(?<=\w)-\n(?=\w)", "", "\n".join(line.text for line in first.lines))
    assert squeezed(title) in squeezed(page_text(first)) or squeezed(title) in squeezed(joined)


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_furniture_is_recorded_on_its_pages(paper: Path) -> None:
    # Recorded, not yet marked: layout makes these furniture blocks.
    pages = content(paper).pages
    missing = [
        (item["text"], number)
        for item in truth(paper)["furniture"]
        for number in item["pages"]
        if squeezed(item["text"]) not in squeezed(page_text(pages[number - 1]))
    ]
    assert missing == []


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_every_word_of_the_verbatim_sentences_is_recorded(paper: Path) -> None:
    pages = content(paper).pages
    missing = []
    for item in truth(paper)["verbatim"]:
        start = item["page"] - 1
        lines = [line for page in pages[start : start + 2] for line in page.lines]
        stream = letters(" ".join(line.text for line in lines))
        for word in filter(None, map(letters, item["text"].split())):
            if word not in stream and not _split_across_lines(word, lines):
                missing.append((item["page"], word))
    # a known gap stays listed only while it is one
    assert missing == [(page, word) for stem, page, word in NOT_YET_RECORDED if stem == paper.stem]


def test_maths_letters_outside_the_bmp_are_read_word_for_word() -> None:
    """unicode-math sets the IEEE sample's maths letters as Unicode mathematical italics
    above U+FFFF, which PDFium gives as two UTF-16 code units each (#1764)."""
    paper = CORPUS / "papers" / "sci2audio-ieee-sample.pdf"
    sentence = next(v["text"] for v in truth(paper)["verbatim"] if v["where"] == "inline-maths")
    page = content(paper).pages[1]
    assert " ".join(sentence.split()) in " ".join(page_text(page).split())


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_the_outline_is_recorded_as_stored(paper: Path) -> None:
    assert content(paper).outline == OUTLINES[paper.stem]


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_each_outline_entry_names_a_truth_heading(paper: Path) -> None:
    """Allowing for the printed number, which the outline may leave out (arXiv, JOSS), keep
    (the LNI paper, #235) or write in its own form (IEEE, #1697), white space, and case (IEEE
    prints the section titles in small capitals, held as capitals); the entries that are not
    headings are named with their reason."""
    headings = {
        outline_key(text)
        for heading in truth(paper)["headings"]
        for number in (PRINTED_NUMBER, IEEE_PRINTED_NUMBER)
        for text in (heading["text"], number.sub("", heading["text"], count=1))
    }
    unmatched = [
        (k, entry.title)
        for k, entry in enumerate(content(paper).outline, 1)
        if outline_key(entry.title) not in headings
        and outline_key(IEEE_OUTLINE_NUMBER.sub("", entry.title, count=1)) not in headings
    ]
    assert unmatched == [
        (k, entry.title)
        for k, entry in enumerate(content(paper).outline, 1)
        if (paper.stem, k) in NOT_TRUTH_HEADINGS
    ]


# Each corpus paper's page-label table as stated (#41): the label of its first page, the rest
# counting up in numerals; None where the file has no table. Read from the files by hand.
STATED_LABELS: dict[str, int | None] = {
    "acl2023-chi-plue": 352,
    "acl2023-hardt-ellipsis": 39,
    "acl2023-nowak-prefix-probabilities": 57,
    "arxiv2017-maass-privacyscore": None,
    "arxiv2021-jones-scaling-laws": None,
    "arxiv2024-arsiwalla-qualia-meaning": None,
    "arxiv2024-liu-orbital-hall": 1,  # hyperref's table; the first page prints no number
    "arxiv2026-qiu-bilevel": None,
    "computo2025-alquier-regmmd": None,
    "elife2026-fine-theory": None,
    "joss2021-waskom-seaborn": None,
    "joss2022-biggs-pymedphys": None,
    "sci2audio-ieee-sample": None,
    "sci2audio-sample-superscript-citations": None,
    "zfpp2026-bartmann-klimaethik": None,
}


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_the_page_label_table_is_recorded_as_stated(paper: Path) -> None:
    pages = content(paper).pages
    first = STATED_LABELS[paper.stem]
    expected = [""] * len(pages) if first is None else [str(first + k) for k in range(len(pages))]
    assert [page.stated_label for page in pages] == expected


def test_a_printed_number_is_taken_off_the_front_only() -> None:
    """#133: nothing in the middle of a heading looks like a number to strip."""
    assert PRINTED_NUMBER.sub("", "2.1 Setup", count=1) == "Setup"
    assert PRINTED_NUMBER.sub("", "A Proofs", count=1) == "Proofs"
    checklist = "ACL 2023 Responsible NLP Checklist"
    assert PRINTED_NUMBER.sub("", checklist, count=1) == checklist


def test_an_ieee_number_is_taken_off_the_front_only() -> None:
    """#1697: the printed "IV. ", "A. ", "1) " and the bookmark's "IV-A1 ", "A1 ", not a
    title's first word."""
    for printed in ("IV. Results", "A. Results", "1) Results"):
        assert IEEE_PRINTED_NUMBER.sub("", printed, count=1) == "Results"
    for bookmark in ("IV Results", "IV-A Results", "IV-A1 Results", "A Results", "A1 Results"):
        assert IEEE_OUTLINE_NUMBER.sub("", bookmark, count=1) == "Results"
    assert IEEE_PRINTED_NUMBER.sub("", "Appendix A. Proofs", count=1) == "Appendix A. Proofs"
    assert IEEE_OUTLINE_NUMBER.sub("", "Acknowledgements", count=1) == "Acknowledgements"


def outline_key(text: str) -> str:
    return " ".join(text.split()).casefold()


def test_outlines_named_here_are_the_corpus_papers() -> None:
    assert sorted(OUTLINES) == IDS
    assert sorted(STATED_LABELS) == IDS
    assert all(stem in IDS for stem, _, _ in NOT_YET_RECORDED)
    assert all(stem in IDS for stem, _ in NOT_TRUTH_HEADINGS)


def _split_across_lines(word: str, lines: list[TextLine]) -> bool:
    """A word hyphenated at the end of one line or page and finished on another."""
    ends = [letters(line.text) for line in lines]
    return any(
        any(end.endswith(word[:cut]) for end in ends)
        and any(end.startswith(word[cut:]) for end in ends)
        for cut in range(1, len(word))
    )


@pytest.mark.parametrize("paper", PAPERS, ids=IDS)
def test_golden_file(paper: Path, snapshot: SnapshotAssertion) -> None:
    assert describe(content(paper), not_embedded(paper)) == snapshot


def not_embedded(paper: Path) -> frozenset[str]:
    """Names of the fonts the PDF uses without embedding them."""
    names: set[str] = set()

    def walk(handles: list) -> None:
        for handle in handles:
            kind = raw.FPDFPageObj_GetType(handle)
            if kind == raw.FPDF_PAGEOBJ_TEXT:
                font = raw.FPDFTextObj_GetFont(handle)
                if not raw.FPDFFont_GetIsEmbedded(font):
                    size = raw.FPDFFont_GetBaseFontName(font, None, 0)
                    buffer = ctypes.create_string_buffer(size)
                    raw.FPDFFont_GetBaseFontName(font, buffer, size)
                    names.add(re.sub(r"^[A-Z]{6}\+", "", buffer.value.decode()))
            elif kind == raw.FPDF_PAGEOBJ_FORM:
                count = raw.FPDFFormObj_CountObjects(handle)
                walk([raw.FPDFFormObj_GetObject(handle, i) for i in range(count)])

    document = pdfium.PdfDocument(paper)
    for page in document:
        walk(
            [
                raw.FPDFPage_GetObject(page.raw, i)
                for i in range(raw.FPDFPage_CountObjects(page.raw))
            ]
        )
        page.close()
    document.close()
    return frozenset(names)


def describe(content: Content, not_embedded: frozenset[str] = frozenset()) -> str:
    """The metadata and outline entries; each line with its box and the style of each run;
    pictures and drawings with their boxes (drawings since #5, D-399)."""
    meta = content.metadata
    out = [f"{content.source.name}  sha256 {content.source.sha256[:16]}"]
    out.append(
        f"metadata: title={meta.title!r} authors={list(meta.authors)} date={meta.date!r}"
        f" language={meta.language!r} creator={meta.creator!r} producer={meta.producer!r}"
    )
    out.extend(
        f"outline: level {entry.level}  page {entry.page}  {entry.title!r}"
        for entry in content.outline
    )
    for page in content.pages:
        out.append(
            f"== page {page.number}  {page.width:.0f} x {page.height:.0f}  "
            f"lines {len(page.lines)}  pictures {len(page.pictures)}  "
            f"drawings {len(page.drawings)}"
        )
        out.extend(
            f"{line.id}  "
            f"{'[box varies: font not embedded]' if _uses(line, not_embedded) else _box(line.box)}"
            f"  {_runs(line)}"
            for line in page.lines
        )
        out.extend(f"{picture.id}  {_box(picture.box)}  picture" for picture in page.pictures)
        out.extend(f"{drawing.id}  {_box(drawing.box)}  drawing" for drawing in page.drawings)
    return "\n".join(out) + "\n"


def _uses(line: TextLine, fonts: frozenset[str]) -> bool:
    return any(run.font in fonts for run in line.runs)


def _box(box: object) -> str:
    if box is None:
        return "[no box]"
    return "[" + " ".join(f"{getattr(box, name):.0f}" for name in ("x0", "y0", "x1", "y1")) + "]"


def _runs(line: TextLine) -> str:
    parts = []
    for run in line.runs:
        style = (
            f"{run.font} {run.size:g}" + (" b" if run.bold else "") + (" i" if run.italic else "")
        )
        parts.append(f"{{{style}}}{run.text}")
    return "".join(parts)
