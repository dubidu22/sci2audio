"""An EPUB's page markers through an audio job (#135): the read-along file names where each
printed page starts, and the saved document keeps the markers for a later citation; the
report and a skipped line name the printed page they mark (#1718)."""

from __future__ import annotations

import json
from pathlib import Path

from audio_fakes import FakeVoice
from epub_maker import make_epub
from test_app_audio_job import run
from test_app_report import Fixed
from test_epub_page_markers_golden import BACK, CHAPTER, FRONT

from sci2audio.app import JobSettings, build_report, prepare_script, report_data
from sci2audio.app.capture_export import PageFinder
from sci2audio.core import Document, Edit, EditKind, PageStart, Span
from sci2audio.core.export import from_data
from sci2audio.extraction import read_epub
from sci2audio.layout import build_document
from sci2audio.output import read_readalong


def test_the_read_along_file_and_the_saved_document_name_the_printed_pages(
    tmp_path: Path,
) -> None:
    source = tmp_path / "markers.epub"
    source.write_bytes(make_epub(FRONT, CHAPTER, BACK))
    job = run(source, tmp_path, FakeVoice())
    pages = read_readalong(job.written.readalong).pages
    assert pages == job.result.document.page_starts()
    assert pages[:2] == (PageStart("xi", 0, 0), PageStart("xii", 1, 80))
    assert [page.label for page in pages] == ["xi", "xii", "1", "2", "3", "4"]
    raw = json.loads(job.written.readalong.read_text(encoding="utf-8"))
    assert raw["pages"][1] == {"label": "xii", "block": 1, "start_char": 80}
    saved = from_data(Document, json.loads(job.document_file.read_text(encoding="utf-8")))
    assert saved == job.result.document
    assert PageFinder(saved).page(3, 112) == "2"  # a capture's citation, from the saved job


def test_a_document_saved_before_page_markers_still_loads(tmp_path: Path) -> None:
    """A job saved by an earlier version holds no `markers` key: it reads as a document
    without markers."""
    source = tmp_path / "plain.epub"
    source.write_bytes(make_epub("<h1>One</h1><p>A short book without page markers.</p>"))
    job = run(source, tmp_path, FakeVoice())
    text = job.document_file.read_text(encoding="utf-8")
    assert '"markers"' not in text
    assert "pages" not in json.loads(job.written.readalong.read_text(encoding="utf-8"))
    assert from_data(Document, json.loads(text)).page_starts() == ()


def marked_document() -> Document:
    return build_document(read_epub(make_epub(FRONT, CHAPTER, BACK), "markers.epub"))


def test_the_report_names_the_marked_printed_page_of_each_edit() -> None:
    """#1718: where the file marks its printed pages, an edit's `printed_page` is the page
    the markers name at its first character, not the spine document's label; before the
    first marker of a book it would be unknown, as for a capture (#135)."""
    edits = [
        Edit(Span(1, 0, 4), EditKind.REMOVE, "test", "x"),  # "This", on page xi
        Edit(Span(1, 80, 83), EditKind.REMOVE, "test", "x"),  # "and", where xii starts
        Edit(Span(3, 112, 116), EditKind.REMOVE, "test", "x"),  # "less", page 2
        Edit(Span(4, 52, 53), EditKind.REMOVE, "test", "x"),  # the printed "3"
        Edit(Span(6, 0, 7), EditKind.REMOVE, "test", "x"),  # "Nothing", page 4
    ]
    report = build_report(prepare_script(marked_document(), JobSettings(), [Fixed("t", edits)]), {})
    where = [(e.where.span.block, e.where.printed_page) for e in report.edits]
    assert where == [(1, "xi"), (1, "xii"), (3, "2"), (4, "3"), (6, "4")]
    assert report_data(report)["edits"][2]["printed_page"] == "2"


def test_an_epub_without_markers_names_its_pages_as_before() -> None:
    plain = make_epub("<h1>One</h1><p>A short book.</p>")
    document = build_document(read_epub(plain, "plain.epub"))
    edits = [Edit(Span(1, 0, 1), EditKind.REMOVE, "test", "x")]
    report = build_report(prepare_script(document, JobSettings(), [Fixed("t", edits)]), {})
    (edit,) = report.edits
    assert (edit.where.page, edit.where.printed_page) == (1, document.page_label(1))


def test_a_skipped_line_names_the_marked_printed_page(tmp_path: Path) -> None:
    source = tmp_path / "markers.epub"
    source.write_bytes(make_epub(FRONT, CHAPTER, BACK))
    job = run(source, tmp_path, FakeVoice(fail_on=lambda text: text.startswith("Nothing")))
    (skipped,) = job.skipped
    assert skipped.text == "Nothing here was taken from another book."
    assert skipped.printed_page == "4"
    record = json.loads(job.record.read_text())
    assert record["skipped"][0]["printed_page"] == "4"
