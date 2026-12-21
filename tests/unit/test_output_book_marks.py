"""Chapter marks inside a book M4B (#2476): placed at each marked chunk's `pause_start`,
with no gap and no overlap, leaving the audio untouched."""

from __future__ import annotations

import subprocess
from dataclasses import replace
from itertools import pairwise
from pathlib import Path

import pytest
from output_helpers import (
    RATE,
    chapters_of,
    ffmetadata,
    ffmpeg_exe,
    make_job,
)
from test_output_book import book_chapters
from test_output_chapters import REAL

from sci2audio.output import (
    BookKind,
    BookMark,
    OutputSettings,
    Pause,
    book_file_name,
    book_subtitles,
    write_book_file,
)
from sci2audio.output.timeline import plan_timeline
from sci2audio.output.write import _inspect_all, _trim_joins


def decoded_pcm(path: Path) -> bytes:
    result = subprocess.run(
        [ffmpeg_exe(), "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-"],
        capture_output=True,
        check=True,
    )
    return result.stdout


def test_two_chapter_m4b_with_marks_has_marks_in_order_at_pause_start(tmp_path: Path) -> None:
    job = make_job(
        tmp_path / "job",
        frames=((4800, 2400, 3600), (2400, 3600, 4800)),
        titles=("Introduction", "Methods"),
    )
    settings = OutputSettings()
    plain_chapters = book_chapters(job)
    marked_chapters = [
        replace(plain_chapters[0], marks=(BookMark("Fig. 1 · Introduction", 2),)),
        replace(
            plain_chapters[1],
            marks=(
                BookMark("Table 1 · Methods", 1),
                BookMark("Fig. 2 · Methods", 2),
            ),
        ),
    ]
    out = tmp_path / "out"
    plain_target = book_file_name(out, job.book.title, BookKind.M4B)
    marked_target = book_file_name(out, job.book.title, BookKind.M4B, figures=True)
    assert marked_target.name == "A Study of Tones (figures).m4b"

    write_book_file(job.folder, plain_target, plain_chapters, job.book, settings)
    write_book_file(job.folder, marked_target, marked_chapters, job.book, settings)

    audio = _trim_joins(_inspect_all(job.folder, job.spoken), job.chapters, job.spoken)
    timeline = plan_timeline(job.chapters, job.spoken, [a.kept for a in audio], RATE, settings)

    got = chapters_of(ffmetadata(marked_target))
    expected_starts = [
        (timeline.chunks[0].pause_start, "Introduction"),
        (timeline.chunks[2].pause_start, "Fig. 1 · Introduction"),
        (timeline.chunks[3].pause_start, "Methods"),
        (timeline.chunks[4].pause_start, "Table 1 · Methods"),
        (timeline.chunks[5].pause_start, "Fig. 2 · Methods"),
    ]
    assert [title for _, _, title in got] == [title for _, title in expected_starts]
    for (start, end, _), (expected_start, _) in zip(got, expected_starts, strict=True):
        assert start == expected_start
        assert end > start
    for (_, end, _), (next_start, _, _) in pairwise(got):
        assert end == next_start
    assert got[-1][1] == timeline.total
    assert decoded_pcm(marked_target) == decoded_pcm(plain_target)


def test_book_file_name_with_figures_and_partial(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    assert book_file_name(out, "Tones", BookKind.M4B, figures=True).name == "Tones (figures).m4b"
    partial_fig = book_file_name(out, "Tones", BookKind.M4B, partial=True, figures=True)
    assert partial_fig.name == "Tones (partial, figures).m4b"
    assert [p.name for p in book_subtitles(partial_fig)] == [
        "Tones (partial, figures).srt",
        "Tones (partial, figures).vtt",
    ]


def test_marks_validation_errors(tmp_path: Path) -> None:
    job = make_job(
        tmp_path / "job",
        frames=((4800, 2400, 3600),),
        titles=("Only",),
    )
    base = book_chapters(job)[0]
    target = tmp_path / "out" / "book.m4b"

    # chunk 0 is the chapter's own mark
    with pytest.raises(ValueError, match="chunk 1 or later"):
        write_book_file(
            job.folder,
            target,
            [replace(base, marks=(BookMark("Fig. 1 · Only", 0),))],
            job.book,
            ffmpeg=REAL,
        )

    # chunk out of range
    with pytest.raises(ValueError, match="only 3"):
        write_book_file(
            job.folder,
            target,
            [replace(base, marks=(BookMark("Fig. 1 · Only", 3),))],
            job.book,
            ffmpeg=REAL,
        )

    # out of order or duplicate chunk
    with pytest.raises(ValueError, match="increasing chunks"):
        write_book_file(
            job.folder,
            target,
            [replace(base, marks=(BookMark("Fig. 2 · Only", 2), BookMark("Fig. 1 · Only", 1)))],
            job.book,
            ffmpeg=REAL,
        )
    with pytest.raises(ValueError, match="increasing chunks"):
        write_book_file(
            job.folder,
            target,
            [replace(base, marks=(BookMark("Fig. 1 · Only", 1), BookMark("Fig. 2 · Only", 1)))],
            job.book,
            ffmpeg=REAL,
        )

    # MP3 with marks
    with pytest.raises(ValueError, match="M4B"):
        write_book_file(
            job.folder,
            tmp_path / "out" / "book.mp3",
            [replace(base, marks=(BookMark("Fig. 1 · Only", 1),))],
            job.book,
            kind=BookKind.MP3,
            ffmpeg=REAL,
        )


def test_mark_that_would_leave_zero_length_stretch_is_left_out(tmp_path: Path) -> None:
    # Chunk 1 has 0 length and chunk 2 has Pause.NONE -> chunk 1 and chunk 2 share pause_start,
    # and chunk 3 has 0 length with Pause.NONE at the end -> pause_start == chapter end.
    job = make_job(
        tmp_path / "job",
        frames=((4800, 0, 2400, 0),),
        pauses=(Pause.NONE, Pause.NONE, Pause.NONE, Pause.NONE),
        titles=("Zero",),
    )
    base = book_chapters(job)[0]
    marked = replace(
        base,
        marks=(
            BookMark("Fig. 1 · Zero", 1),
            BookMark("Fig. 2 · Zero", 2),  # same pause_start as chunk 1 -> zero-length before it
            BookMark("Fig. 3 · Zero", 3),  # at chapter end -> zero-length stretch for it
        ),
    )
    target = tmp_path / "out" / "zero.m4b"
    write_book_file(job.folder, target, [marked], job.book, OutputSettings(chapter_pause=0.5))
    got = chapters_of(ffmetadata(target))
    assert [title for _, _, title in got] == ["Zero", "Fig. 1 · Zero"]
    for start, end, _ in got:
        assert end > start
