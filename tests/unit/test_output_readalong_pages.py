"""The read-along file names where each printed page starts (#135): the optional `pages`
key, which a file without page markers leaves out, so every other file stays as it was."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import readalong_v1_0
from output_helpers import RATE, make_job

from sci2audio.core import AudioChunk, PageStart, Span
from sci2audio.output import (
    BookWriter,
    Chapter,
    OutputSettings,
    Pause,
    ReadAlongError,
    Spoken,
    read_readalong,
    readalong,
    write_audiobook,
)
from sci2audio.output.timeline import plan_timeline

PAGES = (PageStart("xii", 0, 0), PageStart("1", 1, 3), PageStart("2", 4, 0))


def built(pages: tuple[PageStart, ...] = ()) -> readalong.ReadAlong:
    pieces = [
        Spoken(AudioChunk(Span(0, 0, 9), "c/0.wav", 0.1), Pause.PARAGRAPH),
        Spoken(AudioChunk(Span(1, 0, 7), "c/1.wav", 0.1), Pause.PARAGRAPH),
    ]
    timeline = plan_timeline([Chapter("One", 0)], pieces, [2400, 4800], RATE, OutputSettings())
    return readalong.build(timeline, pieces, "Book.m4b", ["Book - 01 One.mp3"], pages)


def test_pages_are_written_as_printed_with_their_place_and_survive_the_file() -> None:
    data = built(PAGES)
    raw = json.loads(readalong.to_json(data))
    assert raw["pages"] == [
        {"label": "xii", "block": 0, "start_char": 0},
        {"label": "1", "block": 1, "start_char": 3},
        {"label": "2", "block": 4, "start_char": 0},
    ]
    assert list(raw)[-1] == "pages"  # after the keys a file had before
    assert readalong.from_json(readalong.to_json(data)) == data
    assert data.pages == PAGES


def test_a_book_without_page_markers_writes_the_file_as_before() -> None:
    data = built()
    text = readalong.to_json(data)
    assert "pages" not in json.loads(text)
    assert text == readalong_v1_0.to_json(readalong_v1_0.from_json(text))
    assert readalong.from_json(text).pages == ()


def test_the_released_version_1_reader_reads_a_file_with_pages() -> None:
    data = built(PAGES)
    old = readalong_v1_0.from_json(readalong.to_json(data))
    assert [(c.start, c.end) for c in old.chunks] == [(c.start, c.end) for c in data.chunks]


@pytest.mark.parametrize(
    "pages",
    [
        "xii",
        [{"label": "", "block": 0, "start_char": 0}],
        [{"label": 12, "block": 0, "start_char": 0}],
        [{"label": "1", "block": -1, "start_char": 0}],
        [{"label": "1", "block": 0}],
    ],
)
def test_broken_pages_are_refused(pages: object) -> None:
    raw = json.loads(readalong.to_json(built()))
    raw["pages"] = pages
    with pytest.raises(ReadAlongError):
        readalong.from_json(json.dumps(raw))


def test_both_writers_put_the_pages_into_the_file(tmp_path: Path) -> None:
    job = make_job(tmp_path / "job")
    whole = write_audiobook(
        job.folder, tmp_path / "whole", job.chapters, job.spoken, job.book, pages=PAGES
    )
    assert read_readalong(whole.readalong).pages == PAGES
    writer = BookWriter(
        job.folder, tmp_path / "parts", job.book, [c.title for c in job.chapters], pages=PAGES
    )
    firsts = [c.first for c in job.chapters]
    for number, (first, stop) in enumerate(
        zip(firsts, [*firsts[1:], len(job.spoken)], strict=True), start=1
    ):
        writer.add(number, job.spoken[first:stop])
        assert read_readalong(writer.targets.readalong).pages == PAGES  # while it grows too
    assert read_readalong(writer.finish().readalong).pages == PAGES
    assert (tmp_path / "parts" / whole.readalong.name).read_bytes() == whole.readalong.read_bytes()
