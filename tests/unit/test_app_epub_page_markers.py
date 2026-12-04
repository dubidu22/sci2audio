"""An EPUB's page markers through an audio job (#135): the read-along file names where each
printed page starts, and the saved document keeps the markers for a later citation."""

from __future__ import annotations

import json
from pathlib import Path

from audio_fakes import FakeVoice
from epub_maker import make_epub
from test_app_audio_job import run
from test_epub_page_markers_golden import BACK, CHAPTER, FRONT

from sci2audio.app.capture_export import PageFinder
from sci2audio.core import Document, PageStart
from sci2audio.core.export import from_data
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
