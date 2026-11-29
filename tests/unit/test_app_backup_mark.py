"""The speech cache carries the marks backup tools skip (#531): a `CACHEDIR.TAG` on every
system and, on macOS, Time Machine's exclusion; setting them never fails a job."""

from __future__ import annotations

import logging
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from audio_fakes import FakeVoice
from pdf_maker import Text, make_pdf

from sci2audio.app import JobSettings, clean_work_folder, run_audio_job
from sci2audio.app import chunks as chunks_module
from sci2audio.app.chunks import CACHEDIR_TAG, CHUNKS, cache_size
from sci2audio.output import OutputSettings

SIGNATURE = b"Signature: 8a477f597d28d172789f06886806bc55"  # https://bford.info/cachedir/


def small_pdf(folder: Path) -> Path:
    path = folder / "note.pdf"
    lines = ("A short note.", "It has two lines.")
    path.write_bytes(
        make_pdf([Text(line, 72, 100 + 14 * n, size=11) for n, line in enumerate(lines)])
    )
    return path


def run(source: Path, folder: Path, **kwargs: object) -> object:
    return run_audio_job(
        source,
        JobSettings(output_folder=folder / "out"),
        folder / "work",
        voice=FakeVoice().source(),
        output_settings=OutputSettings(),
        overwrite=True,
        **kwargs,  # type: ignore[arg-type]
    )


def test_a_job_puts_a_cache_directory_tag_in_the_speech_cache(tmp_path: Path) -> None:
    run(small_pdf(tmp_path), tmp_path)
    tag = tmp_path / "work" / CHUNKS / CACHEDIR_TAG
    assert tag.read_bytes().startswith(SIGNATURE)


def test_a_cache_from_before_the_change_gets_the_tag_on_the_next_job(tmp_path: Path) -> None:
    source = small_pdf(tmp_path)
    run(source, tmp_path)
    tag = tmp_path / "work" / CHUNKS / CACHEDIR_TAG
    tag.unlink()  # as a cache made before #531 has it
    run(source, tmp_path)  # every chunk is taken from the cache
    assert tag.read_bytes().startswith(SIGNATURE)


def test_a_broken_tag_is_written_again(tmp_path: Path) -> None:
    source = small_pdf(tmp_path)
    run(source, tmp_path)
    tag = tmp_path / "work" / CHUNKS / CACHEDIR_TAG
    tag.write_bytes(b"Signa")  # a write cut off
    run(source, tmp_path)
    assert tag.read_bytes().startswith(SIGNATURE)


def test_the_tag_does_not_count_in_the_cache_size(tmp_path: Path) -> None:
    run(small_pdf(tmp_path), tmp_path)
    work = tmp_path / "work"
    wavs = sum(path.stat().st_size for path in (work / CHUNKS).rglob("*.wav"))
    assert wavs > 0
    assert cache_size(work) == wavs


def test_freeing_the_cache_removes_the_tag_with_it(tmp_path: Path) -> None:
    run(small_pdf(tmp_path), tmp_path)
    work = tmp_path / "work"
    size = cache_size(work)
    assert clean_work_folder(work) == size
    assert not (work / CHUNKS).exists()
    assert cache_size(work) == 0


def test_marks_that_cannot_be_set_never_fail_the_job_or_print_anything(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    def refuse(folder: Path) -> None:
        raise OSError(13, "Permission denied")

    monkeypatch.setattr(chunks_module, "_write_tag", refuse)
    monkeypatch.setattr(chunks_module, "_exclude_from_time_machine", refuse)
    caplog.set_level(logging.WARNING)
    job = run(small_pdf(tmp_path), tmp_path)
    assert job.written.m4b is not None  # type: ignore[attr-defined]
    assert not (tmp_path / "work" / CHUNKS / CACHEDIR_TAG).exists()
    out = capsys.readouterr()
    assert (out.out, out.err) == ("", "")
    assert caplog.records == []


def test_a_job_that_speaks_nothing_makes_no_speech_cache(tmp_path: Path) -> None:
    """The mark never makes a cache folder of its own: `sci2audio clean` still says there
    is no speech cache when no job has spoken."""
    chunks_module.mark_cache(tmp_path)
    assert not (tmp_path / CHUNKS).exists()


EXCLUDE = "com.apple.metadata:com_apple_backup_excludeItem"


def exclusion(folder: Path) -> str | None:
    """The folder's Time Machine exclusion attribute in hex, None when it has none.
    (`tmutil isexcluded` says "[Excluded]" for any folder under the system's temporary
    folders, so it cannot tell whether the job set the mark.)"""
    xattr = shutil.which("xattr")
    assert xattr is not None
    shown = subprocess.run(
        [xattr, "-px", EXCLUDE, str(folder)], capture_output=True, text=True, check=False
    )
    return shown.stdout if shown.returncode == 0 else None


def tmutil(*args: str) -> None:
    program = shutil.which("tmutil")
    assert program is not None
    subprocess.run([program, *args], capture_output=True, check=True)


@pytest.mark.skipif(sys.platform != "darwin", reason="Time Machine is macOS only")
def test_on_macos_the_speech_cache_carries_the_exclusion_tmutil_sets(tmp_path: Path) -> None:
    run(small_pdf(tmp_path), tmp_path)
    reference = tmp_path / "reference"
    reference.mkdir()
    tmutil("addexclusion", str(reference))
    assert exclusion(reference) is not None
    assert exclusion(tmp_path / "work" / CHUNKS) == exclusion(reference)


@pytest.mark.skipif(sys.platform != "darwin", reason="Time Machine is macOS only")
def test_on_macos_a_cache_from_before_the_change_is_excluded_on_the_next_job(
    tmp_path: Path,
) -> None:
    source = small_pdf(tmp_path)
    run(source, tmp_path)
    folder = tmp_path / "work" / CHUNKS
    tmutil("removeexclusion", str(folder))  # as a cache made before #531 has it
    assert exclusion(folder) is None
    run(source, tmp_path)
    assert exclusion(folder) is not None
