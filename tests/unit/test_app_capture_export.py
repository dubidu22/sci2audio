# ruff: noqa: RUF001  (the sentences are as papers print them)
"""Writing captures as Markdown (Obsidian), RIS (Zotero) and CSV (#399, ADR-008 2.1 item 7,
2.2 A and C): each format pinned as exact text, quotes and notes verbatim (D-57), a CSV
cell that cannot run as a formula, RIS line breaks that never read as a tag, the reference
holding only what the document states, never overwriting a file without being asked, no
network, and writes under faults (tests.md: file writing)."""

from __future__ import annotations

import csv
import errno
import io
import os
import re
import shutil
import socket
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from sci2audio.app import capture_export as module
from sci2audio.app import files
from sci2audio.app.capture_export import (
    ENGLISH,
    ExportedCapture,
    ExportedDocument,
    ExportFormat,
    ExportLabels,
    PageFinder,
    Reference,
    anki_text,
    csv_text,
    export_captures,
    file_name,
    file_stem,
    markdown_text,
    reference_of,
    ris_text,
    written,
)
from sci2audio.core import (
    Anchor,
    Block,
    BlockKind,
    Capture,
    CaptureType,
    Content,
    Document,
    Metadata,
    Page,
    PageMarker,
    Part,
    Source,
    SourceFormat,
    TextLine,
    TextRun,
)
from sci2audio.testing import NetworkUsedError, no_network

TIME = "2026-11-20T19:04:00Z"
QUOTE_SENTENCE = "Sleep loss lowered recall by 12 % (p < .01)."
NOTE_SENTENCE = "Runs on\nto page two."
MARK_SENTENCE = "=SUM(A1:A3) is not a formula here."
NOTE = 'Compare with "Ode 2021", p. 3'


def capture(number: int, kind: CaptureType, sentence: str, text: str = "") -> Capture:
    anchor = Anchor(number, 0, len(sentence), sentence)
    return Capture(f"{number:016x}", kind, TIME, TIME, anchor, text)


SLEEP = ExportedDocument(
    Reference("Sleep and memory", ("Ana Ruiz", "Ben Ode"), "2024", "10.1234/sleep.5"),
    (
        ExportedCapture(capture(1, CaptureType.QUOTE, QUOTE_SENTENCE), 4),
        ExportedCapture(capture(2, CaptureType.NOTE, NOTE_SENTENCE, NOTE), 5),
        ExportedCapture(capture(3, CaptureType.MARK, MARK_SENTENCE)),
    ),
)
BOOK = ExportedDocument(
    Reference("Ein Buch"),
    (ExportedCapture(capture(4, CaptureType.QUOTE, "Größe: α ≥ 0,5.")),),
)


# ---- the three formats, pinned ----------------------------------------------------------------


def test_the_csv_is_the_plain_table_of_adr_008() -> None:
    assert csv_text([SLEEP, BOOK]) == (
        "document,type,page,sentence,text\r\n"
        "Sleep and memory,quote,4,Sleep loss lowered recall by 12 % (p < .01).,\r\n"
        'Sleep and memory,note,5,"Runs on\nto page two.","Compare with ""Ode 2021"", p. 3"\r\n'
        "Sleep and memory,mark,,'=SUM(A1:A3) is not a formula here.,\r\n"
        'Ein Buch,quote,,"Größe: α ≥ 0,5.",\r\n'
    )


def test_the_ris_file_is_one_new_item_per_document_with_a_note_per_capture() -> None:
    assert ris_text([SLEEP, BOOK]) == (
        "TY  - GEN\r\n"
        "TI  - Sleep and memory\r\n"
        "AU  - Ana Ruiz\r\n"
        "AU  - Ben Ode\r\n"
        "PY  - 2024\r\n"
        "DO  - 10.1234/sleep.5\r\n"
        "N1  - Quote · p. 4\r\n"
        " Sleep loss lowered recall by 12 % (p < .01).\r\n"
        "N1  - Note · p. 5\r\n"
        " Runs on\r\n"
        " to page two.\r\n"
        " \r\n"
        ' Compare with "Ode 2021", p. 3\r\n'
        "N1  - Mark\r\n"
        " =SUM(A1:A3) is not a formula here.\r\n"
        "ER  - \r\n"
        "\r\n"
        "TY  - GEN\r\n"
        "TI  - Ein Buch\r\n"
        "N1  - Quote\r\n"
        " Größe: α ≥ 0,5.\r\n"
        "ER  - \r\n"
    )


def test_the_markdown_file_has_a_section_per_document_and_per_capture() -> None:
    assert markdown_text([SLEEP, BOOK]) == (
        "# Sleep and memory\n"
        "\n"
        "## Quote · p. 4\n"
        "\n"
        "> Sleep loss lowered recall by 12 % (p < .01).\n"
        "\n"
        "## Note · p. 5\n"
        "\n"
        "> Runs on\n"
        "> to page two.\n"
        "\n"
        'Compare with "Ode 2021", p. 3\n'
        "\n"
        "## Mark\n"
        "\n"
        "> =SUM(A1:A3) is not a formula here.\n"
        "\n"
        "# Ein Buch\n"
        "\n"
        "## Quote\n"
        "\n"
        "> Größe: α ≥ 0,5.\n"
    )


def test_the_words_of_the_labels_are_the_callers() -> None:
    german = ExportLabels(mark="Markierung", note="Notiz", quote="Zitat", page="S. {page}")
    assert "## Zitat · S. 4\n" in markdown_text([SLEEP], german)
    assert "N1  - Notiz · S. 5\r\n" in ris_text([SLEEP], german)
    assert ",quote,4," in csv_text([SLEEP])  # the CSV's type is data, never translated


def test_a_ris_file_with_no_document_is_empty_and_a_csv_has_its_header() -> None:
    assert ris_text([]) == ""
    assert markdown_text([]) == ""
    assert csv_text([]) == "document,type,page,sentence,text\r\n"


# ---- CSV: formulas ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("cell", "written"),
    [
        ("=1+1", "'=1+1"),
        ("+49 30 1234", "'+49 30 1234"),
        ("-0.3 in the first trial", "'-0.3 in the first trial"),
        ("@SUM(A1)", "'@SUM(A1)"),
        ("\tTabbed", "'\tTabbed"),
        ("\rReturn", '"\'\rReturn"'),
        ('-"x", y', '"\'-""x"", y"'),
        ("a = b", "a = b"),
        ("'quoted'", "'quoted'"),
    ],
)
def test_a_cell_that_could_run_as_a_formula_gets_one_apostrophe_in_front(
    cell: str, written: str
) -> None:
    document = ExportedDocument(
        Reference(cell), (ExportedCapture(capture(1, CaptureType.NOTE, cell, cell)),)
    )
    row = csv_text([document]).split("\r\n", 1)[1]
    assert row == f"{written},note,,{written},{written}\r\n"


@given(st.text(min_size=1, max_size=40).filter(lambda t: "\x00" not in t))
def test_every_csv_cell_reads_back_verbatim_after_its_guard(text: str) -> None:
    document = ExportedDocument(
        Reference(text), (ExportedCapture(capture(1, CaptureType.NOTE, text, text), 7),)
    )
    rows = list(csv.reader(io.StringIO(csv_text([document]), newline="")))
    assert rows[0] == ["document", "type", "page", "sentence", "text"]
    cells = rows[1]
    assert cells[1:3] == ["note", "7"]
    for cell in (cells[0], cells[3], cells[4]):
        assert not cell.startswith(("=", "+", "-", "@", "\t", "\r"))
        guarded = text.startswith(("=", "+", "-", "@", "\t", "\r"))
        assert cell == ("'" + text if guarded else text)


# ---- RIS: line breaks ------------------------------------------------------------------------

TAG = re.compile(r"[A-Z][A-Z0-9] {1,2}-")  # as Zotero reads a tag line; stricter readers want two


def test_a_line_inside_a_note_that_looks_like_a_tag_does_not_start_a_line() -> None:
    note = "ER  - not the end\nTY  - GEN\r\nAU - Someone\rKW  - x"
    document = ExportedDocument(
        Reference("T"), (ExportedCapture(capture(1, CaptureType.NOTE, "S.", note)),)
    )
    assert ris_text([document]) == (
        "TY  - GEN\r\n"
        "TI  - T\r\n"
        "N1  - Note\r\n"
        " S.\r\n"
        " \r\n"
        " ER  - not the end\r\n"
        " TY  - GEN\r\n"
        " AU - Someone\r\n"
        " KW  - x\r\n"
        "ER  - \r\n"
    )


def test_a_title_or_author_with_a_line_break_is_continued_the_same_way() -> None:
    document = ExportedDocument(Reference("Part one\nPart two", ("A\nB",)))
    assert ris_text([document]) == (
        "TY  - GEN\r\nTI  - Part one\r\n Part two\r\nAU  - A\r\n B\r\nER  - \r\n"
    )


def test_a_sentence_ending_in_a_carriage_return_keeps_the_line_end_after_it() -> None:
    document = ExportedDocument(
        Reference("T"), (ExportedCapture(capture(1, CaptureType.NOTE, "Ends in CR\r", "\n0")),)
    )
    assert ris_text([document]) == (
        "TY  - GEN\r\nTI  - T\r\nN1  - Note\r\n Ends in CR\r\n \r\n \r\n \r\n 0\r\nER  - \r\n"
    )


BREAKS = re.compile(r"\r\n|[\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029]")
"""Every line break a reader may take as one (`str.splitlines`)."""


def _read_ris(text: str) -> list[tuple[str, str]]:
    """The tag lines of a RIS text with their values, continuation lines joined by "\\n".
    The text is cut at every line break a reader may see, so a break left inside a value
    shows as a line of its own, which must be a tag line, a continuation or a blank line
    between records."""
    fields: list[tuple[str, str]] = []
    for line in BREAKS.split(text):
        if TAG.match(line):
            fields.append((line[:2], line[6:]))
        elif line.startswith(" "):
            tag, value = fields[-1]
            fields[-1] = (tag, value + "\n" + line[1:])
        else:
            assert line == ""
    return fields


BREAK_CHARACTERS = {
    "LF": "\n",
    "CR": "\r",
    "CRLF": "\r\n",
    "VT": "\v",
    "FF": "\f",
    "FS": "\x1c",
    "GS": "\x1d",
    "RS": "\x1e",
    "NEL": "\x85",
    "LS": "\u2028",
    "PS": "\u2029",
}


@pytest.mark.parametrize("brk", BREAK_CHARACTERS.values(), ids=BREAK_CHARACTERS.keys())
def test_every_kind_of_line_break_continues_on_a_line_of_its_own(brk: str) -> None:
    sentence, note = f"One{brk}ER  - two", f"Three{brk}TY  - four"
    document = ExportedDocument(
        Reference(f"T{brk}AU  - x"),
        (ExportedCapture(capture(1, CaptureType.NOTE, sentence, note)),),
    )
    assert ris_text([document]) == (
        "TY  - GEN\r\nTI  - T\r\n AU  - x\r\n"
        "N1  - Note\r\n One\r\n ER  - two\r\n \r\n Three\r\n TY  - four\r\n"
        "ER  - \r\n"
    )
    markdown = markdown_text([document])
    assert "> One\n> ER  - two\n\nThree\nTY  - four\n" in markdown
    assert "# T AU  - x\n" in markdown
    assert BREAKS.sub("", markdown.replace("\n", "")) == markdown.replace("\n", "")


@example(sentence="\r", note="\n0")  # a found case: "\r" and the next line end are two breaks
@given(
    st.text(min_size=1, max_size=60),
    st.text(max_size=60).filter(lambda t: "\x00" not in t),
)
def test_no_line_of_any_note_or_sentence_reads_as_a_tag(sentence: str, note: str) -> None:
    kind = CaptureType.NOTE if note else CaptureType.QUOTE
    document = ExportedDocument(
        Reference(sentence), (ExportedCapture(capture(1, kind, sentence, note)),)
    )
    text = ris_text([document])
    fields = _read_ris(text)
    assert [tag for tag, _ in fields] == ["TY", "TI", "N1", "ER"]
    assert fields[1][1] == BREAKS.sub("\n", sentence)
    label = "Note" if note else "Quote"
    body = BREAKS.sub("\n", sentence) + ("\n\n" + BREAKS.sub("\n", note) if note else "")
    assert fields[2][1] == f"{label}\n{body}"


def test_the_type_is_gen_since_extraction_records_no_type() -> None:
    assert ris_text([SLEEP]).startswith("TY  - GEN\r\n")
    assert ris_text([SLEEP]).count("TY  - ") == 1


# ---- verbatim (D-57) -------------------------------------------------------------------------


@pytest.mark.parametrize("form", [ExportFormat.MARKDOWN, ExportFormat.RIS, ExportFormat.CSV])
def test_sentences_and_notes_are_written_verbatim(tmp_path: Path, form: ExportFormat) -> None:
    sentence = "*p* < .05, [Fig. 2] & `x_1` — #tag {α} \\ ü"
    note = "My # note with <b>tags</b> and $x$"
    document = ExportedDocument(
        Reference("R"), (ExportedCapture(capture(1, CaptureType.NOTE, sentence, note), 2),)
    )
    path = export_captures(tmp_path, "out", form, [document])
    text = path.read_bytes().decode("utf-8-sig")
    assert sentence in text
    assert note in text


# ---- the reference: only what the document states --------------------------------------------


def content(kind: SourceFormat, metadata: Metadata, name: str = "paper", pages: int = 1) -> Content:
    suffix = {"pdf": "pdf", "epub": "epub", "markdown": "md", "text": "txt"}[kind.value]
    return Content(
        Source(f"{name}.{suffix}", kind), tuple(Page(n) for n in range(1, pages + 1)), metadata
    )


def test_the_reference_holds_authors_year_and_doi_as_extraction_found_them() -> None:
    metadata = Metadata("File title", ("Ana Ruiz",), "2024-03-01", "doi:10.1234/x.5")
    found = reference_of("Library title", content(SourceFormat.EPUB, metadata))
    assert found == Reference("Library title", ("Ana Ruiz",), "2024", "10.1234/x.5")


@pytest.mark.parametrize(
    ("identifier", "doi"),
    [
        ("10.1234/x.5", "10.1234/x.5"),
        ("https://doi.org/10.1234/x.5", "10.1234/x.5"),
        ("DOI: 10.1234/x.5", "10.1234/x.5"),
        ("978-3-16-148410-0", ""),
        ("arXiv:2101.00001", ""),
        ("urn:uuid:1234", ""),
        ("", ""),
    ],
)
def test_only_a_doi_is_written_as_the_doi(identifier: str, doi: str) -> None:
    found = reference_of("T", content(SourceFormat.MARKDOWN, Metadata(identifier=identifier)))
    assert found.doi == doi


def test_a_pdf_states_no_year_since_its_date_is_when_the_file_was_made() -> None:
    metadata = Metadata("T", ("Ana Ruiz",), "2015-06-01")
    assert reference_of("T", content(SourceFormat.PDF, metadata)).year == ""


@pytest.mark.parametrize(("date", "year"), [("2024", "2024"), ("1987-05", "1987"), ("May", "")])
def test_the_year_is_the_dates_first_four_digits(date: str, year: str) -> None:
    assert reference_of("T", content(SourceFormat.EPUB, Metadata(date=date))).year == year


def test_nothing_the_document_does_not_state_is_written() -> None:
    document = ExportedDocument(reference_of("Bare", content(SourceFormat.TEXT, Metadata())))
    assert ris_text([document]) == "TY  - GEN\r\nTI  - Bare\r\nER  - \r\n"


def test_a_reference_needs_a_title_and_no_empty_author() -> None:
    with pytest.raises(ValueError, match="title"):
        Reference("")
    with pytest.raises(ValueError, match="author"):
        Reference("T", ("",))
    with pytest.raises(ValueError, match="page"):
        ExportedCapture(capture(1, CaptureType.MARK, "S."), 0)


# ---- the page on which the sentence starts ----------------------------------------------------


def two_pages(kind: SourceFormat = SourceFormat.PDF) -> Document:
    lines = (
        TextLine("a", (TextRun("Intro"),)),
        TextLine("b", (TextRun("Runs on"),)),
        TextLine("c", (TextRun("to page two."),)),
    )
    pages = (Page(1, lines[:2]), Page(2, lines[2:]))
    if kind is not SourceFormat.PDF:
        pages = (Page(1, lines, order=("a", "b", "c")),)
    source = Source("two.pdf" if kind is SourceFormat.PDF else "two.epub", kind)
    blocks = (
        Block(BlockKind.PARAGRAPH, "Intro", (Part("a"),)),
        Block(BlockKind.PARAGRAPH, "Runs on\nto page two.", (Part("b"), Part("c", 8))),
    )
    return Document(Content(source, pages), "en", blocks)


def test_the_page_is_the_pdf_page_on_which_the_sentence_starts() -> None:
    pages = PageFinder(two_pages())
    assert pages.page(0, 0) == 1
    assert pages.page(1, 0) == 1  # the sentence runs on to page 2 but starts on page 1
    assert pages.page(1, 8) == 2
    assert pages.page(9, 0) is None  # not found in this document


def test_an_epub_markdown_or_text_has_no_page() -> None:
    assert PageFinder(two_pages(SourceFormat.EPUB)).page(1, 8) is None


def marked_epub() -> Document:
    """`two_pages` as an EPUB whose page markers say "xii" starts at "Runs on" and "=1"
    inside the second line."""
    plain = two_pages(SourceFormat.EPUB)
    (page,) = plain.content.pages
    marked = replace(page, markers=(PageMarker("xii", "b"), PageMarker("=1", "c", 3)))
    return replace(plain, content=replace(plain.content, pages=(marked,)))


def test_an_epub_with_page_markers_names_the_printed_page_as_printed() -> None:
    """#135: the page is the label of the last marker at or before the sentence's start."""
    pages = PageFinder(marked_epub())
    assert pages.page(0, 0) is None  # before the first marker: not known
    assert pages.page(1, 0) == "xii"
    assert pages.page(1, 10) == "xii"
    assert pages.page(1, 11) == "=1"
    assert pages.page(9, 0) is None


def test_a_printed_page_reaches_each_file_as_printed_and_never_as_a_formula() -> None:
    mark = capture(9, CaptureType.MARK, "Runs on to page two.")
    roman = ExportedDocument(Reference("Two"), (ExportedCapture(mark, "xii"),))
    assert "## Mark · p. xii\n" in markdown_text([roman])
    assert "N1  - Mark · p. xii\r\n" in ris_text([roman])
    assert csv_text([roman]).splitlines()[1] == "Two,mark,xii,Runs on to page two.,"
    formula = ExportedDocument(Reference("Two"), (ExportedCapture(mark, "=1"),))
    assert csv_text([formula]).splitlines()[1] == "Two,mark,'=1,Runs on to page two.,"


def test_a_printed_page_is_never_empty() -> None:
    with pytest.raises(ValueError, match="page"):
        ExportedCapture(capture(9, CaptureType.MARK, "Runs on."), "")


# ---- the file: name, folder, never overwriting ------------------------------------------------


def test_each_format_is_written_to_the_given_folder_under_its_extension(tmp_path: Path) -> None:
    files_written = {
        form: export_captures(tmp_path, "Sleep", form, [SLEEP]) for form in ExportFormat
    }
    names = {"Sleep.md", "Sleep.ris", "Sleep.csv", "Sleep-anki.txt"}
    assert {path.name for path in files_written.values()} == names
    assert (
        files_written[ExportFormat.CSV].read_bytes() == b"\xef\xbb\xbf" + csv_text([SLEEP]).encode()
    )
    assert files_written[ExportFormat.RIS].read_bytes() == ris_text([SLEEP]).encode()
    assert files_written[ExportFormat.MARKDOWN].read_bytes() == markdown_text([SLEEP]).encode()
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "Sleep-anki.txt",
        "Sleep.csv",
        "Sleep.md",
        "Sleep.ris",
    ]


def test_the_labels_reach_the_file(tmp_path: Path) -> None:
    german = ExportLabels(mark="Markierung", note="Notiz", quote="Zitat", page="S. {page}")
    path = export_captures(tmp_path, "x", ExportFormat.MARKDOWN, [SLEEP], labels=german)
    assert "## Zitat · S. 4" in path.read_text(encoding="utf-8")
    assert ENGLISH.quote == "Quote"


def test_an_existing_file_is_never_overwritten_without_being_asked(tmp_path: Path) -> None:
    target = tmp_path / "Sleep.ris"
    target.write_bytes(b"the person's own file")
    with pytest.raises(FileExistsError) as refused:
        export_captures(tmp_path, "Sleep", ExportFormat.RIS, [SLEEP])
    assert refused.value.filename == str(target)
    assert target.read_bytes() == b"the person's own file"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Sleep.ris"]


def test_a_file_that_appears_during_the_write_is_not_overwritten(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "Sleep.csv"
    real = files._write_partial

    def racing(partial: Path, content: str | bytes) -> None:
        real(partial, content)
        target.write_bytes(b"another program's file")

    monkeypatch.setattr(files, "_write_partial", racing)
    with pytest.raises(FileExistsError):
        export_captures(tmp_path, "Sleep", ExportFormat.CSV, [SLEEP])
    assert target.read_bytes() == b"another program's file"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Sleep.csv"]


def test_an_existing_file_is_replaced_when_the_person_said_so(tmp_path: Path) -> None:
    target = tmp_path / "Sleep.md"
    target.write_bytes(b"old")
    assert export_captures(tmp_path, "Sleep", ExportFormat.MARKDOWN, [SLEEP], overwrite=True)
    assert target.read_text(encoding="utf-8") == markdown_text([SLEEP])


symlinks = pytest.mark.skipif(
    sys.platform == "win32", reason="a symbolic link needs a privilege on Windows"
)


@symlinks
@pytest.mark.parametrize("dangling", [False, True], ids=["live", "dangling"])
def test_a_link_at_the_target_is_refused_without_overwrite(tmp_path: Path, dangling: bool) -> None:
    pointed = tmp_path / "elsewhere.txt"
    if not dangling:
        pointed.write_bytes(b"the person's own file")
    folder = tmp_path / "export"
    folder.mkdir()
    link = folder / "Sleep.ris"
    link.symlink_to(pointed)
    with pytest.raises(FileExistsError):
        export_captures(folder, "Sleep", ExportFormat.RIS, [SLEEP])
    assert link.is_symlink()
    assert os.readlink(link) == str(pointed)
    assert pointed.exists() is not dangling
    if not dangling:
        assert pointed.read_bytes() == b"the person's own file"
    assert sorted(p.name for p in folder.iterdir()) == ["Sleep.ris"]


@symlinks
@pytest.mark.parametrize("dangling", [False, True], ids=["live", "dangling"])
def test_overwrite_replaces_the_link_never_the_file_it_points_to(
    tmp_path: Path, dangling: bool
) -> None:
    pointed = tmp_path / "elsewhere.txt"
    if not dangling:
        pointed.write_bytes(b"the person's own file")
    folder = tmp_path / "export"
    folder.mkdir()
    link = folder / "Sleep.ris"
    link.symlink_to(pointed)
    export_captures(folder, "Sleep", ExportFormat.RIS, [SLEEP], overwrite=True)
    assert not link.is_symlink()
    assert link.read_bytes() == ris_text([SLEEP]).encode()
    assert pointed.exists() is not dangling
    if not dangling:
        assert pointed.read_bytes() == b"the person's own file"
    assert sorted(p.name for p in folder.iterdir()) == ["Sleep.ris"]


def test_a_folder_that_is_not_there_is_refused(tmp_path: Path) -> None:
    with pytest.raises(NotADirectoryError):
        export_captures(tmp_path / "gone", "x", ExportFormat.CSV, [SLEEP])
    (tmp_path / "file").write_bytes(b"")
    with pytest.raises(NotADirectoryError):
        export_captures(tmp_path / "file", "x", ExportFormat.CSV, [SLEEP])


@pytest.mark.parametrize("stem", ["", "a/b", "..", "a\\b", "CON", " x", "x.", "a\nb", "a:b"])
def test_a_name_that_is_not_a_safe_file_name_is_refused(tmp_path: Path, stem: str) -> None:
    with pytest.raises(ValueError, match="file name"):
        export_captures(tmp_path, stem, ExportFormat.CSV, [SLEEP])
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    ("title", "stem"),
    [
        ("Sleep and memory", "Sleep and memory"),
        ('A/B: "C" <d>?*|\\', "A B C d"),
        ("Line\nbreak\ttab", "Line break tab"),
        ("..hidden.", "hidden"),
        ("CON", "_CON"),
        ("nul.txt", "_nul.txt"),
        ("com1", "_com1"),
        ("COM0", "_COM0"),
        ("lpt0.x", "_lpt0.x"),
        ("COM\u00b9", "_COM\u00b9"),
        ("com\u00b2", "_com\u00b2"),
        ("LPT\u00b3.pdf", "_LPT\u00b3.pdf"),
        ("CONIN$", "_CONIN$"),
        ("conout$.txt", "_conout$.txt"),
        ("COM10", "COM10"),
        ("CONIN", "CONIN"),
        ("Console", "Console"),
        ("", "captures"),
        ("???", "captures"),
        ("Größe α", "Größe α"),
    ],
)
def test_a_title_becomes_a_safe_file_name(title: str, stem: str) -> None:
    assert file_stem(title) == stem
    assert file_stem(stem) == stem


def test_a_long_title_is_cut_to_fit_any_file_system() -> None:
    stem = file_stem("ü" * 300)
    assert len(stem.encode("utf-8")) <= module.STEM_BYTES
    assert file_stem(stem) == stem


# ---- no network --------------------------------------------------------------------------------


def test_no_export_makes_a_network_call(tmp_path: Path) -> None:
    with no_network() as attempts:
        for form in ExportFormat:
            export_captures(tmp_path, "Sleep", form, [SLEEP, BOOK])
    assert attempts == []
    with no_network(), pytest.raises(NetworkUsedError):  # the guard itself works
        socket.getaddrinfo("example.org", 443)


# ---- faults (tests.md: file writing) ------------------------------------------------------------


def test_a_full_disk_leaves_no_file_and_no_partial_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(partial: Path, content: str | bytes) -> None:
        assert isinstance(content, bytes)
        partial.write_bytes(content[: len(content) // 2])
        raise OSError(errno.ENOSPC, "No space left on device", str(partial))

    monkeypatch.setattr(files, "_write_partial", full)
    with pytest.raises(OSError, match="No space"):
        export_captures(tmp_path, "Sleep", ExportFormat.RIS, [SLEEP])
    assert list(tmp_path.iterdir()) == []


def test_a_full_disk_keeps_the_old_file_when_replacing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "Sleep.csv"
    target.write_bytes(b"old")

    def full(partial: Path, content: str | bytes) -> None:
        raise OSError(errno.ENOSPC, "No space left on device", str(partial))

    monkeypatch.setattr(files, "_write_partial", full)
    with pytest.raises(OSError, match="No space"):
        export_captures(tmp_path, "Sleep", ExportFormat.CSV, [SLEEP], overwrite=True)
    assert target.read_bytes() == b"old"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Sleep.csv"]


def test_a_folder_removed_during_the_write_leaves_nothing_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "export"
    folder.mkdir()
    real = files._write_partial

    def removed(partial: Path, content: str | bytes) -> None:
        real(partial, content)
        shutil.rmtree(folder)

    monkeypatch.setattr(files, "_write_partial", removed)
    with pytest.raises(FileNotFoundError):
        export_captures(folder, "Sleep", ExportFormat.MARKDOWN, [SLEEP])
    assert list(tmp_path.iterdir()) == []


def test_a_crash_before_the_rename_leaves_the_old_file_and_no_partial_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "Sleep.md"
    target.write_bytes(b"old")

    def killed(*args: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(files, "_commit", killed)
    with pytest.raises(KeyboardInterrupt):
        export_captures(tmp_path, "Sleep", ExportFormat.MARKDOWN, [SLEEP], overwrite=True)
    assert target.read_bytes() == b"old"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Sleep.md"]


# ---- cards (#1692, the cards spec on #702) ---------------------------------------------------

CARD_FRONT = "Recall fell by 12 %\tin the α-group."
CARD_BACK = 'How much did recall fall?\n"12 %", in the α-group.'
STUDY = ExportedDocument(
    Reference("Sleep and  memory: a study", ("Ana Ruiz",), "2024"),
    (
        ExportedCapture(capture(1, CaptureType.QUOTE, QUOTE_SENTENCE), 4),
        ExportedCapture(capture(5, CaptureType.CARD, CARD_FRONT, CARD_BACK), 6),
        ExportedCapture(capture(2, CaptureType.NOTE, NOTE_SENTENCE, NOTE), 5),
        ExportedCapture(capture(6, CaptureType.CARD, "#1 is sleep.", "What comes first?")),
    ),
)
ONLY_CARD = ExportedDocument(
    Reference("Ein Buch"),
    (ExportedCapture(capture(7, CaptureType.CARD, "Größe: α ≥ 0,5.", "Wie groß?")),),
)


def test_the_anki_file_is_a_line_per_card_front_back_and_tags() -> None:
    """Anki's own text import: its header lines, then front, back and tags by tabs. A tab
    or a line break inside a field is one space; a field holding a double quote, or opening
    with `#`, is quoted as Anki reads it, so no card is taken for a header line."""
    assert anki_text([STUDY, BOOK, ONLY_CARD]) == (
        "#separator:tab\n"
        "#html:false\n"
        "#tags column:3\n"
        "Recall fell by 12 % in the α-group.\t"
        '"How much did recall fall? ""12 %"", in the α-group."\t'
        "sci2audio Sleep_and_memory:_a_study\n"
        '"#1 is sleep."\tWhat comes first?\tsci2audio Sleep_and_memory:_a_study\n'
        "Größe: α ≥ 0,5.\tWie groß?\tsci2audio Ein_Buch\n"
    )


def test_an_anki_file_without_a_card_holds_its_header_only() -> None:
    assert anki_text([SLEEP, BOOK]) == "#separator:tab\n#html:false\n#tags column:3\n"
    assert anki_text([]) == "#separator:tab\n#html:false\n#tags column:3\n"


_fields = st.text(
    st.characters(exclude_categories=("Cs",), exclude_characters="\x00"), min_size=1, max_size=40
)


@given(_fields, _fields.filter(lambda back: bool(back.strip())), _fields)
@example("#separator:comma", '"', "a\tb")
@example("a\r\nb", "c d", "e\x0bf")
def test_every_card_is_one_line_of_three_fields_whatever_it_holds(
    front: str, back: str, title: str
) -> None:
    document = ExportedDocument(
        Reference(title), (ExportedCapture(capture(1, CaptureType.CARD, front, back)),)
    )
    *header, line, last = anki_text([document]).split("\n")
    assert header == ["#separator:tab", "#html:false", "#tags column:3"]
    assert last == ""
    assert not line.startswith("#")
    (row,) = csv.reader(io.StringIO(line, newline=""), delimiter="\t")
    assert len(row) == 3
    flat = str.maketrans(dict.fromkeys("\t\n\r\x0b\x0c\x1c\x1d\x1e\x85  ", " "))
    assert row[0] == front.replace("\r\n", " ").translate(flat)
    assert row[1] == back.replace("\r\n", " ").translate(flat)
    assert row[2].split(" ")[0] == "sci2audio"
    assert len(row[2].split(" ")) <= 2  # the title is one tag, or none if it is all white space


def test_the_markdown_file_has_the_cards_in_a_section_of_their_own_per_document() -> None:
    assert markdown_text([STUDY, BOOK, ONLY_CARD]) == (
        "# Sleep and  memory: a study\n"
        "\n"
        "## Quote · p. 4\n"
        "\n"
        "> Sleep loss lowered recall by 12 % (p < .01).\n"
        "\n"
        "## Note · p. 5\n"
        "\n"
        "> Runs on\n"
        "> to page two.\n"
        "\n"
        'Compare with "Ode 2021", p. 3\n'
        "\n"
        "## Cards\n"
        "\n"
        "### Card · p. 6\n"
        "\n"
        "> Recall fell by 12 %\tin the α-group.\n"
        "\n"
        "How much did recall fall?\n"
        '"12 %", in the α-group.\n'
        "\n"
        "### Card\n"
        "\n"
        "> #1 is sleep.\n"
        "\n"
        "What comes first?\n"
        "\n"
        "# Ein Buch\n"
        "\n"
        "## Quote\n"
        "\n"
        "> Größe: α ≥ 0,5.\n"
        "\n"
        "# Ein Buch\n"
        "\n"
        "## Cards\n"
        "\n"
        "### Card\n"
        "\n"
        "> Größe: α ≥ 0,5.\n"
        "\n"
        "Wie groß?\n"
    )
    german = ExportLabels(card="Karte", cards="Karten", page="S. {page}")
    assert "## Karten\n\n### Karte · S. 6\n" in markdown_text([STUDY], german)


def test_a_card_is_a_csv_row_of_type_card_with_its_back_in_the_text_column() -> None:
    header, *rows = list(csv.reader(io.StringIO(csv_text([STUDY]), newline="")))
    assert header == ["document", "type", "page", "sentence", "text"]  # ADR-008 2.2 C: unchanged
    assert rows[1] == ["Sleep and  memory: a study", "card", "6", CARD_FRONT, CARD_BACK]
    assert rows[3] == [
        "Sleep and  memory: a study",
        "card",
        "",
        "#1 is sleep.",
        "What comes first?",
    ]


def test_the_ris_file_leaves_cards_out() -> None:
    """RIS is for a source and what was noted on it; a card is a question for review."""
    without = ExportedDocument(STUDY.reference, (STUDY.captures[0], STUDY.captures[2]))
    assert ris_text([STUDY]) == ris_text([without])
    assert "Card" not in ris_text([STUDY, ONLY_CARD])
    assert ris_text([ONLY_CARD]) == "TY  - GEN\r\nTI  - Ein Buch\r\nER  - \r\n"


def test_what_a_format_writes_is_what_it_counts() -> None:
    cards = written(ExportFormat.ANKI, [STUDY, BOOK, ONLY_CARD])
    assert [len(d.captures) for d in cards] == [2, 1]
    assert [d.reference.title for d in cards] == ["Sleep and  memory: a study", "Ein Buch"]
    assert all(c.capture.type is CaptureType.CARD for d in cards for c in d.captures)
    sources = written(ExportFormat.RIS, [STUDY, BOOK, ONLY_CARD])
    assert [len(d.captures) for d in sources] == [2, 1]
    for form in (ExportFormat.MARKDOWN, ExportFormat.CSV):
        assert written(form, [STUDY, BOOK, ONLY_CARD]) == [STUDY, BOOK, ONLY_CARD]


def test_the_anki_file_is_named_after_its_stem_and_never_replaced_without_a_yes(
    tmp_path: Path,
) -> None:
    assert file_name("Sleep", ExportFormat.ANKI) == "Sleep-anki.txt"
    assert file_name("Sleep", ExportFormat.CSV) == "Sleep.csv"
    path = export_captures(tmp_path, "Sleep", ExportFormat.ANKI, [STUDY])
    assert path == tmp_path / "Sleep-anki.txt"
    assert path.read_bytes() == anki_text([STUDY]).encode("utf-8")  # no byte-order mark
    with pytest.raises(FileExistsError):
        export_captures(tmp_path, "Sleep", ExportFormat.ANKI, [ONLY_CARD])
    assert path.read_bytes() == anki_text([STUDY]).encode("utf-8")
    export_captures(tmp_path, "Sleep", ExportFormat.ANKI, [ONLY_CARD], overwrite=True)
    assert path.read_bytes() == anki_text([ONLY_CARD]).encode("utf-8")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Sleep-anki.txt"]


@pytest.mark.parametrize("form", [ExportFormat.MARKDOWN, ExportFormat.CSV])
def test_a_cards_front_and_back_are_written_verbatim(tmp_path: Path, form: ExportFormat) -> None:
    front = "*p* < .05, [Fig. 2] & `x_1` — #tag {α} \\ ü"
    back = "My # answer with <b>tags</b> and $x$"
    document = ExportedDocument(
        Reference("R"), (ExportedCapture(capture(1, CaptureType.CARD, front, back), 2),)
    )
    text = export_captures(tmp_path, "out", form, [document]).read_bytes().decode("utf-8-sig")
    assert front in text
    assert back in text
    anki = export_captures(tmp_path, "out", ExportFormat.ANKI, [document]).read_text("utf-8")
    assert f"{front}\t{back}\tsci2audio R\n" in anki
