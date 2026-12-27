"""Rules for the shared sample corpus in tests/corpus/ (Issue #3, PE-03).

Every sample text must be listed in tests/corpus/LICENSES.md with an allowed
licence, and the corpus must stay small enough to live in the repository.
"""

import re
import zipfile
from pathlib import Path

import pytest

CORPUS = Path(__file__).resolve().parents[1] / "corpus"
LICENSES = CORPUS / "LICENSES.md"

# Files in tests/corpus/ that are not sample texts.
NOT_SAMPLES = {"LICENSES.md"}
TRUTH = CORPUS / "truth"  # hand-checked ground truth about the samples (Issue #16)
PAPERS = CORPUS / "papers"  # the papers the truth, golden-file and conformance tests read

# SPDX identifiers (plus "public domain") allowed by .claude/rules/licences.md for texts.
ALLOWED_LICENCES = {
    "CC0-1.0",
    "CC-BY-2.0",
    "CC-BY-2.5",
    "CC-BY-3.0",
    "CC-BY-4.0",
    "public domain",
}

MAX_FILE_BYTES = 1_000_000  # no file over 1 MB
MAX_TOTAL_BYTES = 10_000_000  # whole corpus under 10 MB
# 13, not 10, so the three label-check papers (#1600) could join `papers/` once the pipeline
# read them (Colin, 6 Dec 2026: "Yes, raise to 13"; docs/decisions/2026-12-06-1944.md); 14
# for a paper hyphenated by InDesign, not TeX, that measures ADR 0003's switch (Colin, 7 Dec
# 2026, #1871); 15 for a German humanities paper with author-year citations (Colin,
# 27 Dec 2026: "yes rise the limit", #468)
MIN_PAPERS, MAX_PAPERS = 5, 15

REQUIRED_COLUMNS = ("File", "Title", "Authors", "Source", "Licence")


def split_row(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def table_lines() -> list[str]:
    return [
        line
        for line in LICENSES.read_text(encoding="utf-8").splitlines()
        if line.strip().startswith("|")
    ]


def read_licence_table() -> list[dict[str, str]]:
    """Return the rows of the Markdown table in LICENSES.md as dicts."""
    header, _separator, *rows = table_lines()
    columns = split_row(header)
    return [dict(zip(columns, split_row(row), strict=True)) for row in rows]


def listed_file(row: dict[str, str]) -> str:
    return row["File"].strip("`")


def sample_files() -> list[Path]:
    return sorted(
        path
        for path in CORPUS.rglob("*")
        if path.is_file() and path.name not in NOT_SAMPLES and TRUTH not in path.parents
    )


def relative(path: Path) -> str:
    return path.relative_to(CORPUS).as_posix()


def test_table_has_required_columns() -> None:
    header = split_row(table_lines()[0])
    for column in REQUIRED_COLUMNS:
        assert column in header, f"LICENSES.md table lacks the column {column!r}"


def test_every_file_is_listed() -> None:
    listed = {listed_file(row) for row in read_licence_table()}
    unlisted = [relative(path) for path in sample_files() if relative(path) not in listed]
    assert not unlisted, f"Files missing from tests/corpus/LICENSES.md: {unlisted}"


def test_every_listed_file_exists() -> None:
    missing = [
        listed_file(row)
        for row in read_licence_table()
        if not (CORPUS / listed_file(row)).is_file()
    ]
    assert not missing, f"Listed in LICENSES.md but not in tests/corpus/: {missing}"


def test_every_row_is_complete() -> None:
    for row in read_licence_table():
        empty = [column for column in REQUIRED_COLUMNS if not row[column]]
        assert not empty, f"{listed_file(row)}: empty columns {empty}"


def test_only_allowed_licences() -> None:
    refused = {
        listed_file(row): row["Licence"]
        for row in read_licence_table()
        if row["Licence"] not in ALLOWED_LICENCES
    }
    assert not refused, f"Licences not allowed for sample texts: {refused}"


def test_no_file_over_limit() -> None:
    too_big = {
        relative(path): path.stat().st_size
        for path in sample_files()
        if path.stat().st_size > MAX_FILE_BYTES
    }
    assert not too_big, f"Files over {MAX_FILE_BYTES} bytes: {too_big}"


def test_total_size_under_limit() -> None:
    total = sum(path.stat().st_size for path in sample_files())
    assert total < MAX_TOTAL_BYTES, f"Corpus is {total} bytes, limit {MAX_TOTAL_BYTES}"


def test_corpus_has_papers_and_an_epub() -> None:
    # `papers/` alone, as LICENSES.md states the rule: the count bounds what every corpus
    # test reads
    papers = [path for path in sample_files() if path.parent == PAPERS and path.suffix == ".pdf"]
    epubs = [path for path in sample_files() if path.suffix == ".epub"]
    assert MIN_PAPERS <= len(papers) <= MAX_PAPERS, f"{len(papers)} papers"
    assert epubs, "the corpus needs at least one public-domain EPUB"


def test_licenses_md_states_the_paper_count_the_test_checks() -> None:
    # A rule stated in prose drifts from its constant unless something reads both (#1944)
    stated = re.findall(r"\b(\d+) to (\d+) papers\b", LICENSES.read_text(encoding="utf-8"))
    assert stated, "LICENSES.md states no paper count"
    assert set(stated) == {(str(MIN_PAPERS), str(MAX_PAPERS))}, stated


HANDBOOK = CORPUS.parents[1] / "docs" / "handbook"


@pytest.mark.parametrize(
    "page",
    [HANDBOOK / "sections" / "tests.html", HANDBOOK / "index.html", HANDBOOK / "preview.html"],
    ids=lambda page: page.relative_to(HANDBOOK).as_posix(),
)
def test_the_handbook_states_the_paper_count_the_test_checks(page: Path) -> None:
    # The cap went to 14 while the handbook still said 13 (#2157); the built pages are checked
    # too, so a section changed without a rebuild shows up
    stated = re.findall(r"\b(\d+) to (\d+) papers\b", page.read_text(encoding="utf-8"))
    assert stated, f"{page.name} states no paper count"
    assert set(stated) == {(str(MIN_PAPERS), str(MAX_PAPERS))}, stated


def test_no_pdf_lies_outside_papers() -> None:
    """A PDF anywhere else would be counted by no rule and read by no test; `label-check/`
    went with its last paper (#1699)."""
    stray = [
        relative(path) for path in sample_files() if path.suffix == ".pdf" and path.parent != PAPERS
    ]
    assert not stray


def test_corpus_has_an_own_markdown_and_text_sample() -> None:
    """Written for sci2audio (#74, D-348), so no third-party text is needed for them."""
    assert [path.name for path in sample_files() if path.suffix == ".md"]
    assert [path.name for path in sample_files() if path.suffix == ".txt"]


@pytest.mark.parametrize("path", [p for p in sample_files() if p.suffix == ".pdf"], ids=relative)
def test_pdf_is_a_real_pdf(path: Path) -> None:
    # A failed download often saves an HTML error page under the .pdf name.
    assert path.read_bytes()[:5] == b"%PDF-"


@pytest.mark.parametrize("path", [p for p in sample_files() if p.suffix == ".epub"], ids=relative)
def test_epub_is_a_real_epub(path: Path) -> None:
    with zipfile.ZipFile(path) as epub:
        assert epub.namelist()[0] == "mimetype"
        assert epub.read("mimetype") == b"application/epub+zip"
