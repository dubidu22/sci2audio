"""Format of the hand-checked ground truth in tests/corpus/truth/ (Issue #16, D-60).

Each corpus file has exactly one truth file, and every truth file follows the format documented in
tests/corpus/truth/README.md. These tests check the shape only; whether the values are right is
checked by hand against the PDF or EPUB.
"""

import re
import tomllib
from pathlib import Path
from typing import Any

import pytest

CORPUS = Path(__file__).resolve().parents[1] / "corpus"
TRUTH = CORPUS / "truth"
# Papers kept for the label check alone (#1600): no truth file yet, because layout does not
# read them as their pages print and a truth file states the page, not the output.
LABEL_CHECK = CORPUS / "label-check"

SAMPLE_SUFFIXES = {".pdf", ".epub", ".md", ".txt"}
DRAFT_SOURCES = {"pdf", "epub", "latex", "markdown", "text"}
VERBATIM_PLACES = {
    "plain",
    "column-break",
    "page-break",
    "hyphenation",
    "footnote-mark",
    "inline-maths",
}
FURNITURE_KINDS = {
    "running-head",
    "page-number",
    "line-number",
    "side-stamp",
    "footer",
    "sidebar",
    "contents",
}
# Labelled items listed by page: key -> (field holding the labels, may a label be "").
PAGE_GROUPS = {
    "footnotes": ("marks", True),  # "" is a note without a mark
    "tables": ("labels", True),  # "" is a table without a caption
    "figures": ("labels", True),
    "algorithms": ("labels", False),
    "formula_numbers": ("numbers", False),
}
MIN_VERBATIM, MAX_VERBATIM = 3, 7  # 5 plus a footnote mark and inline maths (#39)

COMMON_KEYS = {"file", "drafted_from", "title"}
PAPER_KEYS = COMMON_KEYS | {
    "pages",
    "columns",
    "nested_columns",
    "headings",
    "furniture",
    *PAGE_GROUPS,
    "unnumbered_formulas",
    "code_blocks",
    "verbatim",
    "abbreviation",
}
EPUB_KEYS = COMMON_KEYS | {"chapters", "endnotes", "abbreviation"}
OWN_KEYS = COMMON_KEYS | {
    *("headings", "footnotes", "tables", "code_blocks", "figures", "formulas", "verbatim"),
    "abbreviation",
}
OWN_PLACES = {"plain", "hyphenation", "footnote-mark", "inline-maths"}  # one page


def sample_files() -> list[Path]:
    return sorted(
        path
        for path in CORPUS.rglob("*")
        if path.is_file()
        and path.suffix in SAMPLE_SUFFIXES
        and TRUTH not in path.parents
        and LABEL_CHECK not in path.parents
        and path.name != "LICENSES.md"
    )


def truth_files() -> list[Path]:
    return sorted(TRUTH.glob("*.toml"))


def load(path: Path) -> dict[str, Any]:
    with path.open("rb") as file:
        return tomllib.load(file)


def is_text(value: object) -> bool:
    return isinstance(value, str) and value.strip() == value and value != ""


def is_count(value: object) -> bool:
    return type(value) is int and value >= 0


def check_pages(pages: object, last_page: int, where: str) -> None:
    assert isinstance(pages, list), f"{where}: pages must be a list"
    assert pages, f"{where}: pages must not be empty"
    for page in pages:
        assert type(page) is int, f"{where}: page {page!r} is not a whole number"
        assert 1 <= page <= last_page, f"{where}: page {page} outside 1..{last_page}"


def check_page_order(groups: list[dict[str, Any]], key: str) -> None:
    group_pages = [group["page"] for group in groups]
    assert group_pages == sorted(set(group_pages)), f"{key}: one entry per page, in page order"


def check_page_groups(
    groups: object, key: str, field: str, may_be_empty: bool, last_page: int
) -> None:
    """A list of { page, <field> = [labels] } with labels as printed."""
    assert isinstance(groups, list), f"{key} must be a list (empty if none)"
    for group in groups:
        assert set(group) == {"page", field}, f"{key} entries need page and {field}: {group}"
        check_pages([group["page"]], last_page, key)
        labels = group[field]
        assert isinstance(labels, list), f"{key}.{field} must be a list"
        assert labels, f"{key}: leave out pages without entries"
        for label in labels:
            assert isinstance(label, str), f"{key}: label {label!r} must be text"
            if label or not may_be_empty:
                assert is_text(label), f"{key}: label {label!r} must be non-empty, no outer spaces"
    check_page_order(groups, key)


def check_nested_columns(nested: object, columns: list[int], last_page: int) -> None:
    """A list of { page, count }: only the pages whose nested count is more than `columns`."""
    assert isinstance(nested, list), "nested_columns must be a list (empty if none)"
    for entry in nested:
        assert isinstance(entry, dict), f"nested_columns entries are {{ page, count }}: {entry!r}"
        assert set(entry) == {"page", "count"}, f"nested_columns needs page, count: {entry}"
        check_pages([entry["page"]], last_page, "nested_columns")
        assert is_count(entry["count"]), f"nested_columns: count must be a whole number: {entry}"
        # a page whose columns are not cut again inside has no entry: its count is `columns`
        assert entry["count"] > columns[entry["page"] - 1], (
            f"nested_columns: leave out pages without a nested cut: {entry}"
        )
    check_page_order(nested, "nested_columns")


def check_abbreviations(entries: object, place: str | None) -> None:
    """A list of { short, long } tables, each with `place` ("page", "chapter") if given: the
    abbreviations a corpus file explains (#1701), one entry per short form and meaning."""
    assert isinstance(entries, list), "abbreviation must be a list (empty if none is explained)"
    keys = {"short", "long"} | ({place} if place else set())
    for entry in entries:
        assert isinstance(entry, dict), f"abbreviation entries are tables: {entry!r}"
        assert set(entry) == keys, f"abbreviation needs {sorted(keys)}: {entry}"
        for key in ("short", "long"):
            assert is_text(entry[key]), f"abbreviation: {key} must be non-empty text: {entry}"
            assert "\n" not in entry[key], f"abbreviation: {key} is one line: {entry}"
        assert entry["short"] != entry["long"], f"abbreviation explains nothing: {entry}"
    explained = [(entry["short"], entry["long"]) for entry in entries]
    assert len(set(explained)) == len(explained), "abbreviation lists a short form twice"


@pytest.mark.parametrize(
    "entries",
    [
        {"short": "MLP"},
        ["MLP"],
        [{"short": "MLP", "long": "Multi-Layer Perceptron"}],
        [{"short": "MLP", "long": "", "page": 1}],
        [{"short": "MLP", "long": "MLP", "page": 1}],
        [{"short": "MLP", "long": "Multi-Layer Perceptron", "page": 1}] * 2,
    ],
    ids=repr,
)
def test_a_malformed_abbreviation_section_fails_with_a_message(entries: object) -> None:
    with pytest.raises(AssertionError, match="abbreviation"):
        check_abbreviations(entries, "page")


def footnote_marks(truth: dict[str, Any], page: int) -> set[str]:
    """The printed marks of the footnotes on a page, without the notes that have none."""
    return {
        mark
        for group in truth["footnotes"]
        if group["page"] == page
        for mark in group["marks"]
        if mark
    }


@pytest.mark.parametrize("entry", [3, [3], "3", {"page": 1}], ids=repr)
def test_a_malformed_nested_columns_entry_fails_with_a_message(entry: object) -> None:
    with pytest.raises(AssertionError, match="nested_columns"):
        check_nested_columns([entry], [2, 2], 2)


def test_a_footnote_mark_counts_only_as_a_whole_number() -> None:
    """#82: the mark "1" is no mark inside "2019" or "[124]"; beside a word or a stop it is."""
    assert not has_mark("as shown in 2019.", "1")
    assert not has_mark("see [124] for more", "1")
    assert not has_mark("it took 41 nights", "4")
    assert has_mark("sleep.1 Then", "1")
    assert has_mark("night4 and day", "4")
    assert has_mark("the end* of it", "*")
    assert has_mark("both 4,5 hold", "5")


def has_mark(text: str, mark: str) -> bool:
    """Whether `text` holds the footnote mark `mark` as printed: never as part of a longer
    run of digits, so "1" is not found in "2019" or "[124]" (#82)."""
    return re.search(rf"(?<!\d){re.escape(mark)}(?!\d)", text) is not None


def test_every_corpus_file_has_one_truth_file() -> None:
    expected = {path.stem for path in sample_files()}
    found = {path.stem for path in truth_files()}
    assert not expected - found, f"Corpus files without a truth file: {sorted(expected - found)}"
    assert not found - expected, f"Truth files without a corpus file: {sorted(found - expected)}"


def test_a_label_check_paper_has_no_truth_file() -> None:
    """Its truth file comes with the move into `papers/`, in the PR that makes layout read
    it (#1600); a truth file here would be compared with nothing."""
    kept = {path.stem for path in LABEL_CHECK.glob("*.pdf")}
    assert kept, "tests/corpus/label-check/ holds no paper"
    assert not kept & {path.stem for path in truth_files()}


@pytest.mark.parametrize("path", truth_files(), ids=lambda path: path.name)
def test_truth_file_names_its_corpus_file(path: Path) -> None:
    truth = load(path)
    assert is_text(truth.get("file")), "file must be a path below tests/corpus/"
    corpus_file = CORPUS / truth["file"]
    assert corpus_file.is_file(), f"{truth['file']} does not exist"
    assert corpus_file.stem == path.stem, f"{path.name} must be named after {truth['file']}"
    assert TRUTH not in corpus_file.parents


@pytest.mark.parametrize("path", truth_files(), ids=lambda path: path.name)
def test_truth_file_has_common_keys(path: Path) -> None:
    truth = load(path)
    assert is_text(truth.get("title")), "title must be non-empty text"
    sources = truth.get("drafted_from")
    assert isinstance(sources, list), "drafted_from must be a list"
    assert sources, "drafted_from must name at least one source"
    assert set(sources) <= DRAFT_SOURCES, f"unknown sources {set(sources) - DRAFT_SOURCES}"
    assert len(set(sources)) == len(sources), "drafted_from lists a source twice"


def truth_for(suffix: str) -> list[Path]:
    stems = {path.stem for path in sample_files() if path.suffix == suffix}
    return [path for path in truth_files() if path.stem in stems]


PAPERS = truth_for(".pdf")
EPUBS = truth_for(".epub")
OWN = truth_for(".md") + truth_for(".txt")


@pytest.mark.parametrize("path", PAPERS, ids=lambda path: path.name)
def test_paper_truth_follows_format(path: Path) -> None:
    truth = load(path)
    assert set(truth) == PAPER_KEYS, (
        f"missing {sorted(PAPER_KEYS - set(truth))}, unknown {sorted(set(truth) - PAPER_KEYS)}"
    )
    assert "pdf" in truth["drafted_from"]

    pages = truth["pages"]
    assert type(pages) is int, "pages must be a whole number"
    assert pages >= 1, "pages must be at least 1"
    columns = truth["columns"]
    assert isinstance(columns, list), "columns must be a list"
    assert len(columns) == pages, "one columns entry per page"
    assert set(columns) <= {1, 2}, "columns per page must be 1 or 2"
    check_nested_columns(truth["nested_columns"], columns, pages)

    headings = truth["headings"]
    assert isinstance(headings, list), "headings must be a list (empty if the paper has none)"
    for heading in headings:
        assert set(heading) == {"level", "text"}, f"heading needs level and text: {heading}"
        assert heading["level"] in {1, 2, 3}, f"heading level must be 1 to 3: {heading}"
        assert is_text(heading["text"]), f"heading text must be non-empty: {heading}"

    for key, (field, may_be_empty) in PAGE_GROUPS.items():
        check_page_groups(truth[key], key, field, may_be_empty, pages)
    for number in (n for group in truth["formula_numbers"] for n in group["numbers"]):
        assert not number.startswith("("), f"write equation number {number!r} without brackets"

    for key in ("unnumbered_formulas", "code_blocks"):  # how many on each page
        counted = truth[key]
        assert isinstance(counted, list), f"{key} must be a list (empty if none)"
        for group in counted:
            assert set(group) == {"page", "count"}, f"{key} needs page, count: {group}"
            check_pages([group["page"]], pages, key)
            assert is_count(group["count"]), "count must be a whole number"
            assert group["count"] >= 1, f"leave out pages without {key}"
        check_page_order(counted, key)

    verbatim = truth["verbatim"]
    assert MIN_VERBATIM <= len(verbatim) <= MAX_VERBATIM, f"{len(verbatim)} verbatim sentences"
    for entry in verbatim:
        assert set(entry) == {"where", "page", "text"}, f"verbatim needs where, page, text: {entry}"
        assert entry["where"] in VERBATIM_PLACES, f"unknown verbatim place {entry['where']!r}"
        check_pages([entry["page"]], pages, f"verbatim {entry['text'][:30]!r}")
        assert is_text(entry["text"]), "verbatim text must be non-empty, without outer spaces"
        assert "\n" not in entry["text"], "verbatim text is one line: line breaks become spaces"
        assert len(entry["text"].split()) >= 6, f"verbatim text too short: {entry['text']!r}"
        if entry["where"] == "footnote-mark":
            marks = footnote_marks(truth, entry["page"])
            assert any(has_mark(entry["text"], mark) for mark in marks), (
                f"no footnote mark of page {entry['page']} ({sorted(marks)}) in {entry['text']!r}"
            )

    for entry in truth["furniture"]:
        assert set(entry) == {"kind", "pages", "text"}, (
            f"furniture needs kind, pages, text: {entry}"
        )
        assert entry["kind"] in FURNITURE_KINDS, f"unknown furniture kind {entry['kind']!r}"
        check_pages(entry["pages"], pages, f"furniture {entry['text']!r}")
        assert is_text(entry["text"]), "furniture text must be non-empty, without outer spaces"

    check_abbreviations(truth["abbreviation"], "page")
    explained_on = [entry["page"] for entry in truth["abbreviation"]]
    check_pages(explained_on or [1], pages, "abbreviation")
    assert explained_on == sorted(explained_on), "abbreviation: entries in page order"


@pytest.mark.parametrize("path", EPUBS, ids=lambda path: path.name)
def test_epub_truth_follows_format(path: Path) -> None:
    truth = load(path)
    assert set(truth) == EPUB_KEYS, (
        f"missing {sorted(EPUB_KEYS - set(truth))}, unknown {sorted(set(truth) - EPUB_KEYS)}"
    )
    assert "epub" in truth["drafted_from"]

    chapters = truth["chapters"]
    assert isinstance(chapters, list), "chapters must be a list"
    assert chapters, "chapters must not be empty"
    assert all(is_text(chapter) for chapter in chapters), "chapter titles must be non-empty"

    for note in truth["endnotes"]:
        assert set(note) == {"chapter", "text"}, f"endnote needs chapter and text: {note}"
        assert note["chapter"] in chapters, f"endnote names unknown chapter {note['chapter']!r}"
        assert is_text(note["text"]), "endnote text must be non-empty"

    check_abbreviations(truth["abbreviation"], "chapter")
    for entry in truth["abbreviation"]:
        assert entry["chapter"] in chapters, f"abbreviation names unknown chapter: {entry}"


@pytest.mark.parametrize("path", OWN, ids=lambda path: path.name)
def test_own_sample_truth_follows_format(path: Path) -> None:
    """The own Markdown and text samples (#74, D-348): one page, so nothing names a page."""
    truth = load(path)
    assert set(truth) == OWN_KEYS, (
        f"missing {sorted(OWN_KEYS - set(truth))}, unknown {sorted(set(truth) - OWN_KEYS)}"
    )
    assert truth["drafted_from"] == ["markdown" if truth["file"].endswith(".md") else "text"]
    for heading in truth["headings"]:
        assert set(heading) == {"level", "text"}, f"heading needs level and text: {heading}"
        assert heading["level"] in range(1, 7), f"heading level must be 1 to 6: {heading}"
        assert is_text(heading["text"]), f"heading text must be non-empty: {heading}"
    for note in truth["footnotes"]:
        assert set(note) == {"mark", "text"}, f"footnote needs mark and text: {note}"
        assert is_text(note["mark"]), f"footnote mark must be non-empty: {note}"
        assert is_text(note["text"]), f"footnote text must be non-empty: {note}"
    assert is_count(truth["tables"]), "tables must be a whole number"
    assert is_count(truth["code_blocks"]), "code_blocks must be a whole number"
    assert all(isinstance(alt, str) for alt in truth["figures"]), "figures are alt texts"
    for formula in truth["formulas"]:
        assert set(formula) == {"display", "text"}, f"formula needs display and text: {formula}"
        assert type(formula["display"]) is bool, f"display must be true or false: {formula}"
        assert is_text(formula["text"]), f"formula text must be non-empty: {formula}"
    check_abbreviations(truth["abbreviation"], None)
    verbatim = truth["verbatim"]
    assert MIN_VERBATIM <= len(verbatim) <= MAX_VERBATIM, f"{len(verbatim)} verbatim sentences"
    for entry in verbatim:
        assert set(entry) == {"where", "text"}, f"verbatim needs where and text: {entry}"
        assert entry["where"] in OWN_PLACES, f"unknown verbatim place {entry['where']!r}"
        assert is_text(entry["text"]), "verbatim text must be non-empty, without outer spaces"
        assert len(entry["text"].split()) >= 6, f"verbatim text too short: {entry['text']!r}"
