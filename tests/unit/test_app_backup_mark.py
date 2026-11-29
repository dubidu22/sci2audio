"""The speech cache carries the marks backup tools skip (#531): a `CACHEDIR.TAG` on every
system and, on macOS, Time Machine's exclusion; setting them never fails a job. The rules
are tested on hand-made caches; two jobs show the audio job wires them in."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from audio_fakes import FakeVoice
from pdf_maker import Text, make_pdf
from project_helpers import can_link

from sci2audio.app import JobError, JobSettings, clean_work_folder, run_audio_job
from sci2audio.app import chunks as chunks_module
from sci2audio.app.chunks import CACHEDIR_TAG, CHUNKS, cache_size, mark_cache
from sci2audio.output import OutputSettings
from sci2audio.voices import EngineError

SIGNATURE = b"Signature: 8a477f597d28d172789f06886806bc55"  # https://bford.info/cachedir/
EXCLUDE = "com.apple.metadata:com_apple_backup_excludeItem"
on_macos = pytest.mark.skipif(sys.platform != "darwin", reason="Time Machine is macOS only")


def cache(work: Path) -> Path:
    """A speech cache as a job leaves it before #531: two chunks, no marks."""
    folder = work / CHUNKS
    for name, data in (("ab/ab01.wav", b"RIFF one"), ("cd/cd02.wav", b"RIFF another one")):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)
    return folder


def small_pdf(folder: Path) -> Path:
    path = folder / "note.pdf"
    lines = ("A short note.", "It has two lines.")
    path.write_bytes(
        make_pdf([Text(line, 72, 100 + 14 * n, size=11) for n, line in enumerate(lines)])
    )
    return path


def run(folder: Path, voice: FakeVoice) -> object:
    return run_audio_job(
        small_pdf(folder),
        JobSettings(output_folder=folder / "out"),
        folder / "work",
        voice=voice.source(),
        output_settings=OutputSettings(m4b=False),
        overwrite=True,
    )


def exclusion(folder: Path) -> str | None:
    """The folder's Time Machine exclusion attribute in hex, None when it has none.
    (`tmutil isexcluded` says "[Excluded]" for any folder under the system's temporary
    folders, so it cannot tell whether the mark was set.)"""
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


# ---- the rules, on hand-made caches -----------------------------------------------------


def test_marking_a_cache_puts_a_cache_directory_tag_in_it(tmp_path: Path) -> None:
    folder = cache(tmp_path)
    mark_cache(tmp_path)
    assert (folder / CACHEDIR_TAG).read_bytes().startswith(SIGNATURE)


def test_a_broken_tag_is_written_again(tmp_path: Path) -> None:
    folder = cache(tmp_path)
    (folder / CACHEDIR_TAG).write_bytes(b"Signa")  # a write cut off
    mark_cache(tmp_path)
    assert (folder / CACHEDIR_TAG).read_bytes().startswith(SIGNATURE)


def test_marking_a_folder_with_no_cache_makes_none(tmp_path: Path) -> None:
    mark_cache(tmp_path)
    assert not (tmp_path / CHUNKS).exists()


def test_the_tag_does_not_count_in_the_cache_size(tmp_path: Path) -> None:
    cache(tmp_path)
    before = cache_size(tmp_path)
    mark_cache(tmp_path)
    assert cache_size(tmp_path) == before == len(b"RIFF one") + len(b"RIFF another one")


def test_freeing_the_cache_frees_its_size_and_removes_the_tag_with_it(tmp_path: Path) -> None:
    cache(tmp_path)
    mark_cache(tmp_path)
    size = cache_size(tmp_path)
    assert clean_work_folder(tmp_path) == size
    assert not (tmp_path / CHUNKS).exists()


def test_marks_that_cannot_be_set_are_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def refuse(folder: Path) -> None:
        raise OSError(13, "Permission denied")

    monkeypatch.setattr(chunks_module, "_write_tag", refuse)
    monkeypatch.setattr(chunks_module, "_exclude_from_time_machine", refuse)
    caplog.set_level(logging.WARNING)
    folder = cache(tmp_path)
    mark_cache(tmp_path)
    assert not (folder / CACHEDIR_TAG).exists()
    assert caplog.records == []


@on_macos
def test_on_macos_a_cache_gets_the_exclusion_tmutil_sets(tmp_path: Path) -> None:
    folder = cache(tmp_path)
    reference = tmp_path / "reference"
    reference.mkdir()
    tmutil("addexclusion", str(reference))
    assert exclusion(folder) is None
    mark_cache(tmp_path)
    assert exclusion(reference) is not None
    assert exclusion(folder) == exclusion(reference)


@on_macos
def test_on_macos_a_refused_exclusion_is_an_os_error_and_marking_ignores_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = cache(tmp_path)
    monkeypatch.setattr(chunks_module, "_setxattr", lambda: lambda *args: -1)
    with pytest.raises(OSError, match=str(folder)):
        chunks_module._exclude_from_time_machine(folder)  # pyright: ignore[reportPrivateUsage]
    mark_cache(tmp_path)
    assert exclusion(folder) is None
    assert (folder / CACHEDIR_TAG).is_file()  # the tag is set all the same


# ---- the audio job ----------------------------------------------------------------------


def test_a_job_marks_the_cache_it_makes_and_one_from_before_the_change(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(tmp_path, FakeVoice())
    folder = tmp_path / "work" / CHUNKS
    tag = folder / CACHEDIR_TAG
    assert tag.read_bytes().startswith(SIGNATURE)
    tag.unlink()  # as a cache made before #531 has it
    if sys.platform == "darwin":
        tmutil("removeexclusion", str(folder))
    voice = FakeVoice()
    run(tmp_path, voice)  # every chunk from the cache: the voice is never made
    assert voice.made == 0
    assert tag.read_bytes().startswith(SIGNATURE)
    if sys.platform == "darwin":
        assert exclusion(folder) is not None
    assert capsys.readouterr() == ("", "")


def test_a_job_whose_voice_fails_to_load_leaves_no_speech_cache(tmp_path: Path) -> None:
    """`sci2audio clean` then still says there is no speech cache (it looks for `chunks/`)."""
    with pytest.raises(JobError, match="could not be loaded"):
        run(tmp_path, FakeVoice(fail_to_make=EngineError("no model")))
    assert not (tmp_path / "work" / CHUNKS).exists()


def test_a_linked_cache_folder_or_tag_is_never_written_through(tmp_path: Path) -> None:
    if not can_link(tmp_path):
        pytest.skip("this user can't make links")
    outside = tmp_path / "outside"
    outside.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    os.symlink(outside, work / CHUNKS, target_is_directory=True)
    mark_cache(work)
    assert list(outside.iterdir()) == []
    other = tmp_path / "other"
    folder = cache(other)
    target = tmp_path / "elsewhere.txt"
    target.write_bytes(b"not a tag")
    os.symlink(target, folder / CACHEDIR_TAG)
    mark_cache(other)
    assert target.read_bytes() == b"not a tag"


def test_a_job_whose_marks_cannot_be_set_finishes_and_prints_nothing(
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
    job = run(tmp_path, FakeVoice())
    assert job.spoken > 0  # type: ignore[attr-defined]
    assert any((tmp_path / "out").glob("*.mp3"))
    assert not (tmp_path / "work" / CHUNKS / CACHEDIR_TAG).exists()
    assert capsys.readouterr() == ("", "")
    assert caplog.records == []


def test_a_tag_with_a_second_hard_link_is_replaced_not_written_through(tmp_path: Path) -> None:
    folder = cache(tmp_path)
    other = tmp_path / "other.txt"
    other.write_bytes(b"Signa")  # a cut-off tag, with another name for the same file
    try:
        os.link(other, folder / CACHEDIR_TAG)
    except OSError:
        pytest.skip("no hard links here")
    mark_cache(tmp_path)
    assert other.read_bytes() == b"Signa"
    assert (folder / CACHEDIR_TAG).read_bytes().startswith(SIGNATURE)
    assert [p.name for p in folder.iterdir() if p.is_file()] == [CACHEDIR_TAG]  # no temp file


@on_macos
def test_on_macos_an_exclusion_already_set_is_not_written_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache(tmp_path)
    mark_cache(tmp_path)

    def never(*args: object) -> int:
        raise AssertionError("setxattr called for an exclusion already set")

    monkeypatch.setattr(chunks_module, "_setxattr", lambda: never)
    mark_cache(tmp_path)


@on_macos
def test_on_macos_the_exclusion_never_follows_a_link(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "link"
    os.symlink(target, link, target_is_directory=True)
    chunks_module._exclude_from_time_machine(link)  # pyright: ignore[reportPrivateUsage]
    assert exclusion(target) is None
