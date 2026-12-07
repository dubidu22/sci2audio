"""`sci2audio convert` (#72, WI-03, WI-02) with the fake voice and the real ffmpeg (a few
seconds of audio, as #71's tests): the files, resume, the options, Ctrl-C (D-219), the
voice checks before any work (D-222) and one job per file (D-212)."""

from __future__ import annotations

import _thread
import json
import struct
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path
from typing import Any

import pytest
from audio_fakes import FakeVoice
from cli_helpers import CORPUS, Cli, files_in, small_pdf
from epub_maker import Item, make_epub
from output_helpers import chapters_of, ffmetadata, tags_of
from syrupy.assertion import SnapshotAssertion
from test_cli_script import AMPERSAND

from sci2audio import __version__
from sci2audio import cli as cli_module
from sci2audio.app import job as job_module
from sci2audio.app.lock import work_folder_lock
from sci2audio.textprep import installed_steps
from sci2audio.voices import RemoteFile

LINES = (
    "The first sentence is here.",
    "A second sentence follows it.",
    "Then comes a third one.",
    "And a fourth to end with.",
)
BOOK = ["note - 01 note.mp3", "note.m4b", "note.readalong.json"]


@pytest.fixture
def cli(tmp_path: Path) -> Cli:
    return Cli(tmp_path)


@pytest.fixture
def source(tmp_path: Path) -> Path:
    return small_pdf(tmp_path / "in", LINES)


def audio_record(cli: Cli, source: Path) -> dict:
    return json.loads((cli.work(source) / "audio.json").read_text(encoding="utf-8"))


def test_writes_the_audiobook(cli: Cli, source: Path, tmp_path: Path) -> None:
    out = tmp_path / "book"
    result = cli("convert", source, "-o", out)
    assert result.code == 0, result.err
    assert files_in(out) == BOOK
    assert all((out / name).stat().st_size > 0 for name in BOOK)
    spoken = len(cli.voice.spoken)
    assert spoken > 0
    assert f"Spoke {spoken} of {spoken} sentences, reused 0 from the last run" in result.out
    for name in BOOK:
        assert str(out / name) in result.out
    assert "sci2audio clean note.pdf" in result.out  # the cache hint (D-210)
    assert "Speaking chapter 1 of 1, note:" in result.err


def test_running_again_reuses_every_sentence(cli: Cli, source: Path, tmp_path: Path) -> None:
    out = tmp_path / "book"
    assert cli("convert", source, "-o", out, "-q").code == 0
    spoken = len(cli.voice.spoken)
    again = cli("convert", source, "-o", out, "-q")
    assert again.code == 7
    assert "add --overwrite" in again.err
    assert len(cli.voice.spoken) == spoken  # refused before any speech
    replaced = cli("convert", source, "-o", out, "-q", "--overwrite")
    assert replaced.code == 0
    assert f"Spoke 0 of {spoken} sentences, reused {spoken}" in replaced.out
    assert len(cli.voice.spoken) == spoken
    assert cli.voice.made == 1  # the cached rerun never made the engine


def test_m4b_only(cli: Cli, source: Path, tmp_path: Path) -> None:
    assert cli("convert", source, "-o", tmp_path / "b", "-q", "--format", "m4b").code == 0
    assert files_in(tmp_path / "b") == ["note.m4b", "note.readalong.json"]


def test_mp3_only(cli: Cli, source: Path, tmp_path: Path) -> None:
    assert cli("convert", source, "-o", tmp_path / "b", "-q", "--format", "mp3").code == 0
    assert files_in(tmp_path / "b") == ["note - 01 note.mp3", "note.readalong.json"]


def test_subtitles(cli: Cli, source: Path, tmp_path: Path) -> None:
    result = cli("convert", source, "-o", tmp_path / "b", "--subtitles")
    assert result.code == 0, result.err
    subtitles = ["note - 01 note.srt", "note - 01 note.vtt", "note.srt", "note.vtt"]
    assert files_in(tmp_path / "b") == sorted([*BOOK, *subtitles])
    for name in subtitles:
        assert str(tmp_path / "b" / name) in result.out
    vtt = (tmp_path / "b" / "note.vtt").read_text(encoding="utf-8")
    assert vtt.startswith("WEBVTT\n\n00:00:02.000 --> ")
    assert "The first sentence is here." in vtt
    assert audio_record(cli, source)["files"]["subtitles"] == subtitles


def test_subtitles_follow_the_settings_file_unless_switched_off(
    cli: Cli, source: Path, tmp_path: Path
) -> None:
    cli.config.parent.mkdir(parents=True, exist_ok=True)
    cli.config.write_text('{"version": 1, "subtitles": true}', encoding="utf-8")
    assert cli("convert", source, "-o", tmp_path / "a", "-q", "--format", "mp3").code == 0
    assert files_in(tmp_path / "a") == [
        "note - 01 note.mp3",
        "note - 01 note.srt",
        "note - 01 note.vtt",
        "note.readalong.json",
    ]
    assert cli("convert", source, "-o", tmp_path / "b", "-q", "--no-subtitles").code == 0
    assert files_in(tmp_path / "b") == BOOK


def test_with_script(cli: Cli, source: Path, tmp_path: Path) -> None:
    result = cli("convert", source, "-o", tmp_path / "b", "-q", "--with-script")
    assert result.code == 0, result.err
    assert files_in(tmp_path / "b") == sorted(
        [*BOOK, "note.report.json", "note.report.md", "note.script.txt"]
    )
    assert str(tmp_path / "b" / "note.script.txt") in result.out


def test_voice_and_speed_reach_the_job(cli: Cli, source: Path, tmp_path: Path) -> None:
    result = cli("convert", source, "-o", tmp_path, "-q", "--voice", "bm_george", "--speed", "1.5")
    assert result.code == 0, result.err
    assert {(voice, speed) for _, voice, speed in cli.voice.spoken} == {("bm_george", 1.5)}
    record = audio_record(cli, source)
    assert (record["voice"], record["speed"]) == ("bm_george", 1.5)


def test_the_letter_pace_reaches_the_voice(cli: Cli, source: Path, tmp_path: Path) -> None:
    """#295: --letter-pace slower asks the voice for letter_speed 0.7; without the flag
    the request is the one from before (no letter_speed)."""
    result = cli("convert", source, "-o", tmp_path, "-q", "--letter-pace", "slower")
    assert result.code == 0, result.err
    assert set(cli.voice.letter_speeds) == {0.7}
    assert audio_record(cli, source)["settings"]["letter_pace"] == "slower"


def test_without_the_flag_the_voice_gets_no_letter_speed(
    cli: Cli, source: Path, tmp_path: Path
) -> None:
    assert cli("convert", source, "-o", tmp_path, "-q").code == 0
    assert set(cli.voice.letter_speeds) == {None}


def test_an_unknown_letter_pace_is_a_usage_error(cli: Cli, source: Path) -> None:
    result = cli("convert", source, "--letter-pace", "fast")
    assert result.code == 2
    assert "invalid choice: 'fast'" in result.err


def test_the_settings_file_gives_the_voice(cli: Cli, source: Path, tmp_path: Path) -> None:
    cli.config.parent.mkdir(parents=True)
    cli.config.write_text('{"version": 1, "voice": "bm_george", "speed": 0.8}', encoding="utf-8")
    assert cli("convert", source, "-o", tmp_path, "-q").code == 0
    assert {(voice, speed) for _, voice, speed in cli.voice.spoken} == {("bm_george", 0.8)}


@pytest.mark.parametrize("value", ["0.4", "2.5", "fast", "nan", "inf"])
def test_a_speed_out_of_range_is_a_usage_error(cli: Cli, source: Path, value: str) -> None:
    result = cli("convert", source, "--speed", value)
    assert result.code == 2
    assert "the speed must be a number from 0.5 to 2.0" in result.err


def test_an_unknown_voice_is_a_usage_error(cli: Cli, source: Path, tmp_path: Path) -> None:
    result = cli("convert", source, "-o", tmp_path / "b", "--voice", "zz_nobody")
    assert result.code == 2
    assert result.err == (
        "sci2audio: there is no voice 'zz_nobody'; `sci2audio voices` lists the voices\n"
    )
    assert cli.voice.made == 0
    assert not (tmp_path / "b").exists()


def test_missing_voice_files_stop_before_the_file_is_read(tmp_path: Path, source: Path) -> None:
    cli = Cli(tmp_path, voice_installed=False)
    result = cli("convert", source, "--chapters", "all")
    assert result.code == 6
    assert result.err == (
        f"sci2audio: the voice files are not installed in {cli.models}; "
        "run `sci2audio voices download` first\n"
    )
    assert not cli.work(source).exists()
    assert cli.voice.made == 0


def test_one_missing_voice_pack_does_not_stop_a_book(tmp_path: Path, source: Path) -> None:
    """D-468: only a job whose own pack is missing stops (in the job, before any speech)."""
    german = RemoteFile("https://example.test/de", "de/model.pth", 1, "0" * 64, "MIT", pack="de")
    cli = Cli(tmp_path, missing=lambda models: [german])
    result = cli("convert", source, "-q", "-o", tmp_path / "out", "--chapters", "all")
    assert result.code == 0, result.err
    assert cli.voice.spoken


def test_the_models_folder_option(tmp_path: Path, source: Path) -> None:
    seen: list[Path] = []

    def missing(models: Path) -> list:
        seen.append(models)
        return []

    cli = Cli(tmp_path, missing=missing)
    assert cli("convert", source, "-q", "-o", tmp_path, "--models-folder", tmp_path / "m").code == 0
    assert seen == [tmp_path / "m"]


def test_busy_while_another_job_holds_the_work_folder(
    cli: Cli, source: Path, tmp_path: Path
) -> None:
    with work_folder_lock(cli.work(source)):
        result = cli("convert", source, "-o", tmp_path / "b", "-q")
    assert result.code == 8
    assert "another sci2audio job is working on this file" in result.err
    assert cli.voice.spoken == []


STOPPING = "stopping after the current sentence"


def wait_for_stopping(cli: Cli) -> None:
    """Wait until the main thread has taken the Ctrl-C (its line is on stderr), so a test
    never depends on how fast a loaded machine handles it."""
    deadline = time.monotonic() + 10
    while cli.env is None or STOPPING not in cli.env.err.getvalue():  # type: ignore[attr-defined]
        # clock-bound: the wait loop's way out after 10 s; what it waits for is far quicker
        assert time.monotonic() < deadline, "the Ctrl-C was not taken within 10 s"
        time.sleep(0.01)


def test_ctrl_c_stops_after_the_current_sentence_and_the_rerun_continues(
    tmp_path: Path, source: Path
) -> None:
    interrupted = threading.Event()

    def press_ctrl_c(text: str) -> bool:
        if not interrupted.is_set():
            interrupted.set()
            _thread.interrupt_main()  # what Ctrl-C does: KeyboardInterrupt in the main thread
            wait_for_stopping(cli)  # the cancel event is set before this sentence ends
        return False

    cli = Cli(tmp_path, voice=FakeVoice(fail_on=press_ctrl_c))
    out = tmp_path / "b"
    result = cli("convert", source, "-o", out, "-q")
    assert result.code == 130
    assert "stopping after the current sentence; finished sentences are kept" in result.err
    assert result.err.endswith(
        "sci2audio: the job was cancelled; finished parts are kept for a rerun; "
        "run the same command again to continue\n"
    )
    first = len(cli.voice.spoken)
    assert first == 1  # the sentence being spoken was finished, then the job stopped
    assert files_in(out) == []

    again = Cli(tmp_path)
    result = again("convert", source, "-o", out, "-q")
    assert result.code == 0, result.err
    assert f"reused {first} from the last run" in result.out
    assert again.voice.texts == [text for text in LINES if text not in cli.voice.texts]


def test_a_second_ctrl_c_stops_at_once(tmp_path: Path, source: Path) -> None:
    """D-219: the first Ctrl-C asks the job to stop after the sentence; a second one does
    not wait for it."""
    pressed = threading.Event()
    second_pressed: list[float] = []

    def press_twice_then_take_long(text: str) -> bool:
        if not pressed.is_set():
            pressed.set()
            _thread.interrupt_main()
            wait_for_stopping(cli)  # the first Ctrl-C is taken; now the second
            second_pressed.append(time.monotonic())
            _thread.interrupt_main()
            threading.Event().wait(10)  # a sentence that takes long
        return False

    cli = Cli(tmp_path, voice=FakeVoice(fail_on=press_twice_then_take_long))
    result = cli("convert", source, "-o", tmp_path / "b", "-q")
    stopped = time.monotonic()
    # Counted from the second Ctrl-C, not from the start: reading the file takes seconds on a
    # loaded machine.
    # clock-bound: it did not wait for the sentence to end, which takes 10 s
    assert stopped - second_pressed[0] < 5
    assert result.code == 130
    assert result.err == (
        "sci2audio: stopping after the current sentence; finished sentences are kept\n"
        "sci2audio: stopped; run the same command again to continue\n"
    )
    assert not (tmp_path / "b").exists()


def test_after_a_second_ctrl_c_the_running_audio_job_keeps_the_work_folder_lock(
    tmp_path: Path, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With --with-script the command holds the lock for both steps (#1294); a second Ctrl-C
    ends the command while the audio job still runs in its thread, and the lock stays with
    that job until it ends, as its own lock did (D-219)."""
    from sci2audio.app import lock as lock_module

    monkeypatch.setattr(lock_module, "WINDOWS_GRACE", 0.0)  # a refusal is answered at once
    pressed = threading.Event()
    speak_on = threading.Event()

    def press_twice_then_wait(text: str) -> bool:
        if not pressed.is_set():
            pressed.set()
            _thread.interrupt_main()
            wait_for_stopping(cli)
            _thread.interrupt_main()
            speak_on.wait(60)
        return False

    cli = Cli(tmp_path, voice=FakeVoice(fail_on=press_twice_then_wait))
    try:
        result = cli("convert", source, "-o", tmp_path / "b", "-q", "--with-script")
        assert result.code == 130
        with pytest.raises(job_module.JobBusyError), work_folder_lock(cli.work(source)):
            pass
    finally:
        speak_on.set()
    deadline = time.monotonic() + 30
    while True:  # the job stops after its sentence and lets the lock go
        try:
            with work_folder_lock(cli.work(source)):
                break
        except job_module.JobBusyError:
            # clock-bound: the way out if the job never lets go; it does within a second
            assert time.monotonic() < deadline, "the stopped job kept the lock"
            time.sleep(0.05)


def test_an_unknown_voice_with_every_chapter_is_refused_before_reading(
    cli: Cli, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D-222: the voice is checked before the file is read, also with --chapters all; and
    `all` reads and lays out the file once, in the job (#112)."""
    laid_out: list[object] = []
    real = job_module.build_document

    def layout(*args: Any, **kwargs: Any) -> Any:
        laid_out.append(args[0])
        return real(*args, **kwargs)

    monkeypatch.setattr(job_module, "build_document", layout)
    result = cli("convert", source, "--voice", "zz_nobody", "--chapters", "all")
    assert result.code == 2
    assert laid_out == []
    assert cli("convert", source, "-q", "--chapters", "all").code == 0
    assert len(laid_out) == 1
    assert not hasattr(cli_module, "_all_chapters")


def test_every_chapter_takes_up_a_run_made_with_each_chapter_listed(
    cli: Cli, source: Path, tmp_path: Path
) -> None:
    """#112: in the records `all` is the list of every chapter, as it was before, so the
    finished audiobook of a run made with the list is this run's: only the script is
    written (#115), and it names the chapters as the list does."""
    out = tmp_path / "b"
    assert cli("convert", source, "-o", out, "-q", "--chapters", "1").code == 0
    listed = audio_record(cli, source)
    before, spoken = times(out), list(cli.voice.spoken)
    result = cli("convert", source, "-o", out, "-q", "--chapters", "all", "--with-script")
    assert result.code == 0, result.err
    assert cli.voice.spoken == spoken
    assert {name: times(out)[name] for name in before} == before
    assert audio_record(cli, source) == listed
    report = json.loads((out / "note.report.json").read_text(encoding="utf-8"))
    assert report["settings"]["chapters"] == [0]


SCRIPT = ["note.report.json", "note.report.md", "note.script.txt"]


def times(folder: Path) -> dict[str, int]:
    return {p.name: p.stat().st_mtime_ns for p in folder.iterdir()}


def test_with_script_on_the_finished_audiobook_of_this_run_writes_only_the_script(
    cli: Cli, source: Path, tmp_path: Path
) -> None:
    """The audiobook is finished and no script was written, as a run stopped in its script
    phase leaves it: the same command writes the script and report and touches no audio
    (#115, fix A ruled at triage on 26 Nov 2026)."""
    out = tmp_path / "b"
    assert cli("convert", source, "-o", out, "-q").code == 0
    before, spoken = times(out), list(cli.voice.spoken)
    result = cli("convert", source, "-o", out, "-q", "--with-script")
    assert result.code == 0, result.err
    assert files_in(out) == sorted([*BOOK, *SCRIPT])
    assert {name: time for name, time in times(out).items() if name in before} == before
    assert cli.voice.spoken == spoken  # nothing spoken, nothing encoded again
    assert "The audiobook in place was made with these settings" in result.out
    again = cli("convert", source, "-o", out, "-q", "--with-script")
    assert again.code == 7  # both are there now: replacing them needs --overwrite
    assert "note.script.txt" in again.err


@pytest.mark.parametrize("change", [("--speed", "1.2"), ("--voice", "bm_george")])
def test_with_script_refuses_an_audiobook_made_otherwise_and_writes_no_script(
    cli: Cli, source: Path, tmp_path: Path, change: tuple[str, str]
) -> None:
    """All or nothing: the audiobook exists, made with another speed or voice, the script
    doesn't (D-163)."""
    out = tmp_path / "b"
    assert cli("convert", source, "-o", out, "-q").code == 0
    before = times(out)
    result = cli("convert", source, "-o", out, "-q", "--with-script", *change)
    assert result.code == 7
    assert times(out) == before  # no script either


def test_with_script_and_keep_settings_writes_the_script_of_the_kept_settings(
    cli: Cli, source: Path, tmp_path: Path
) -> None:
    out = tmp_path / "b"
    assert cli("convert", source, "-o", out, "-q", "--speed", "1.2").code == 0
    before, spoken = times(out), list(cli.voice.spoken)
    result = cli("convert", source, "-o", out, "-q", "--with-script", "--keep-settings")
    assert result.code == 0, result.err
    assert files_in(out) == sorted([*BOOK, *SCRIPT])
    assert {name: time for name, time in times(out).items() if name in before} == before
    assert cli.voice.spoken == spoken
    report = json.loads((out / "note.report.json").read_text(encoding="utf-8"))
    assert report["settings"]["speed"] == 1.2


def test_with_script_refuses_a_changed_audiobook(cli: Cli, source: Path, tmp_path: Path) -> None:
    out = tmp_path / "b"
    assert cli("convert", source, "-o", out, "-q").code == 0
    (out / "note.m4b").write_bytes(b"another file now")
    result = cli("convert", source, "-o", out, "-q", "--with-script")
    assert result.code == 7
    assert not (out / "note.script.txt").exists()


def test_with_script_refuses_the_audiobook_of_a_text_changed_since(
    cli: Cli, source: Path, tmp_path: Path
) -> None:
    """Same settings, same files, but the text is not the one the audiobook speaks: this
    run's audio job would speak the changed chapter again, so it is not the audiobook this
    run would make (#1252)."""
    out, work = tmp_path / "b", tmp_path / "wf"
    assert cli("convert", source, "-o", out, "-q", "--work-folder", work).code == 0
    before = times(out)
    small_pdf(source.parent, [LINES[0].replace("e", "a", 1), *LINES[1:]])
    result = cli("convert", source, "-o", out, "-q", "--with-script", "--work-folder", work)
    assert result.code == 7, result.out
    assert times(out) == before  # no script of a text the audiobook does not speak


def test_with_script_refuses_the_audiobook_made_before_a_plugin_came(tmp_path: Path) -> None:
    """A text-step plugin installed since changes what the chapter says; the settings key
    does not name the plugins, the chapters' content does (#1252)."""
    out = tmp_path / "b"
    source = small_pdf(tmp_path / "in", ["Salt & pepper are on the table."])
    without = Cli(tmp_path, steps=installed_steps(entry_points=[]))
    assert without("convert", source, "-o", out, "-q").code == 0
    before = times(out)
    cli = Cli(tmp_path, steps=installed_steps(entry_points=[AMPERSAND]))
    result = cli("convert", source, "-o", out, "-q", "--with-script")
    assert result.code == 7, result.out
    assert times(out) == before


def test_with_script_takes_an_audiobook_with_a_sentence_the_voice_could_not_speak(
    tmp_path: Path, source: Path
) -> None:
    """A skipped sentence is never in the chunk cache: the chapter is timed without it, as
    the audiobook holds it (#1252)."""
    out = tmp_path / "b"
    cli = Cli(tmp_path, voice=FakeVoice(fail_on=lambda text: "third" in text))
    assert cli("convert", source, "-o", out, "-q").code == 0
    before, spoken = times(out), list(cli.voice.spoken)
    result = cli("convert", source, "-o", out, "-q", "--with-script")
    assert result.code == 0, result.err
    assert "only its script and report were written" in result.out
    assert files_in(out) == sorted([*BOOK, *SCRIPT])
    assert {name: time for name, time in times(out).items() if name in before} == before
    assert cli.voice.spoken == spoken


def test_with_script_on_the_finished_audiobook_keeps_the_chapters_the_file_lacks(
    cli: Cli, source: Path, tmp_path: Path
) -> None:
    """`--chapters 1,9` on a one-chapter file: the script written beside the finished
    audiobook warns of chapter 9 as a whole run does (#810, #1252)."""
    out = tmp_path / "b"
    assert cli("convert", source, "-o", out, "-q", "--chapters", "1,9").code == 0
    result = cli("convert", source, "-o", out, "-q", "--with-script", "--chapters", "1,9")
    assert result.code == 0, result.err
    assert "there is no chapter 9" in result.err
    fresh = tmp_path / "fresh" / "b"
    whole = Cli(tmp_path / "fresh")(
        "convert", source, "-o", fresh, "-q", "--with-script", "--chapters", "1,9"
    )
    assert whole.code == 0, whole.err
    for name in SCRIPT:  # the files a whole run writes, byte for byte
        assert (out / name).read_bytes() == (fresh / name).read_bytes(), name


def test_plain_convert_still_refuses_the_finished_audiobook(
    cli: Cli, source: Path, tmp_path: Path
) -> None:
    out = tmp_path / "b"
    assert cli("convert", source, "-o", out, "-q").code == 0
    before = times(out)
    result = cli("convert", source, "-o", out, "-q")
    assert result.code == 7
    assert times(out) == before


def test_a_script_phase_that_fails_while_writing_is_finished_by_the_rerun(
    cli: Cli, source: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fault injection: the disk is full as the script and report are written, after the
    audiobook was; the rerun of the same command writes them and nothing else (#115)."""
    from sci2audio.app import job as job_module

    real = job_module.write_texts
    calls: list[int] = []

    def full_disk(texts: Any, *, overwrite: bool, **noted: Any) -> None:
        calls.append(1)
        if len(calls) == 1:
            raise OSError(28, "No space left on device")
        real(texts, overwrite=overwrite, **noted)

    monkeypatch.setattr(job_module, "write_texts", full_disk)
    out = tmp_path / "b"
    failed = cli("convert", source, "-o", out, "-q", "--with-script")
    assert failed.code != 0
    assert files_in(out) == sorted(BOOK)  # the audiobook is in place, no script
    before, spoken = times(out), list(cli.voice.spoken)
    result = cli("convert", source, "-o", out, "-q", "--with-script")
    assert result.code == 0, result.err
    assert files_in(out) == sorted([*BOOK, *SCRIPT])
    assert {name: time for name, time in times(out).items() if name in before} == before
    assert cli.voice.spoken == spoken


_KILLED_IN_THE_SCRIPT_PHASE = """
import os, sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
from cli_helpers import Cli
from sci2audio.app import files

root, source, out, after = Path(sys.argv[2]), sys.argv[3], sys.argv[4], sys.argv[5]
real = files._commit

def commit(partial, target, overwrite):
    real(partial, target, overwrite)
    if target.name == after:
        os._exit(9)  # killed outright between two renames: no clean-up runs

files._commit = commit
Cli(root)("convert", source, "-o", out, "-q", "--with-script")
"""


@pytest.mark.parametrize("after", ["note.script.txt", "note.report.json"])
def test_a_script_phase_killed_between_its_renames_is_finished_by_the_rerun(
    tmp_path: Path, source: Path, after: str
) -> None:
    """Fault injection: the script phase killed outright after one of its files was put
    in place; the rerun of the same command writes the others, keeps the ones in place,
    and speaks nothing (#1253, #115)."""
    out = tmp_path / "b"
    here = str(Path(__file__).parent)
    args = [here, str(tmp_path), str(source), str(out), after]
    child = subprocess.run(
        [sys.executable, "-c", _KILLED_IN_THE_SCRIPT_PHASE, *args],
        capture_output=True,
        timeout=300,
    )
    assert child.returncode == 9, child.stderr
    renamed = ["note.script.txt", "note.report.json", "note.report.md"]  # in this order
    placed = renamed[: renamed.index(after) + 1]
    assert [n for n in files_in(out) if not n.startswith(".")] == sorted([*BOOK, *placed])
    # every file in place stays as it is; the killed run's partial files go (#1294)
    before = {name: time for name, time in times(out).items() if not name.endswith(".partial")}
    cli = Cli(tmp_path)
    result = cli("convert", source, "-o", out, "-q", "--with-script")
    assert result.code == 0, result.err
    assert [n for n in files_in(out) if not n.startswith(".")] == sorted([*BOOK, *SCRIPT])
    assert {name: time for name, time in times(out).items() if name in before} == before
    assert cli.voice.spoken == []
    # the killed run noted its partial files; the rerun, holding the lock, removes them
    # however young they are (#1294)
    assert [n for n in files_in(out) if n.endswith(".partial")] == []
    made = Cli(tmp_path / "fresh")
    fresh = tmp_path / "fresh" / "b"
    assert made("convert", source, "-o", fresh, "-q", "--with-script").code == 0
    for name in SCRIPT:
        assert (out / name).read_bytes() == (fresh / name).read_bytes(), name


@pytest.mark.parametrize("audio_first", [False, True], ids=["audio-then-script", "finished"])
def test_with_script_holds_the_work_folder_lock_from_the_audio_to_the_script(
    cli: Cli, source: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, audio_first: bool
) -> None:
    """No other job may replace the audiobook between the audio and the script step: one
    runner call holds the lock across both (#1294). `audio_first` makes the audiobook
    first, so the second run takes the finished-audio path (#115)."""
    from sci2audio.app import lock as lock_module
    from sci2audio.app import runner as runner_module

    monkeypatch.setattr(lock_module, "WINDOWS_GRACE", 0.0)  # a refusal is answered at once
    out = tmp_path / "b"
    if audio_first:
        assert cli("convert", source, "-o", out, "-q").code == 0
    real = runner_module.run_script_job
    refused: list[bool] = []

    def script_job(source: Path, settings: Any, work: Path, **kwargs: Any) -> Any:
        try:
            with work_folder_lock(work):  # what another job would try right now
                refused.append(False)
        except job_module.JobBusyError:
            refused.append(True)
        return real(source, settings, work, **kwargs)

    monkeypatch.setattr(runner_module, "run_script_job", script_job)
    result = cli("convert", source, "-o", out, "-q", "--with-script")
    assert result.code == 0, result.err
    assert refused == [True]
    assert files_in(out) == sorted([*BOOK, *SCRIPT])
    with work_folder_lock(cli.work(source)):  # and let go once the command is through
        pass


def test_with_script_refuses_a_script_half_in_place_that_is_not_this_runs(
    cli: Cli, source: Path, tmp_path: Path
) -> None:
    """Only what this run would write is taken as in place: a script of other text beside
    the finished audiobook is the person's, refused as before (D-163, #1253)."""
    out = tmp_path / "b"
    assert cli("convert", source, "-o", out, "-q").code == 0
    (out / "note.script.txt").write_text("Another script.\n", encoding="utf-8")
    before = times(out)
    result = cli("convert", source, "-o", out, "-q", "--with-script")
    assert result.code == 7
    assert "note.script.txt" in result.err
    assert times(out) == before
    assert (out / "note.script.txt").read_text(encoding="utf-8") == "Another script.\n"


def test_with_script_refuses_an_existing_script_before_any_speech(
    cli: Cli, source: Path, tmp_path: Path
) -> None:
    """All or nothing: the script exists, the audiobook doesn't."""
    out = tmp_path / "b"
    assert cli("script", source, "-o", out, "-q").code == 0
    before = {p.name: p.stat().st_mtime_ns for p in out.iterdir()}
    result = cli("convert", source, "-o", out, "-q", "--with-script")
    assert result.code == 7
    assert "note.script.txt" in result.err
    assert {p.name: p.stat().st_mtime_ns for p in out.iterdir()} == before
    assert cli.voice.spoken == []
    replaced = cli("convert", source, "-o", out, "-q", "--with-script", "--overwrite")
    assert replaced.code == 0, replaced.err
    assert files_in(out) == sorted([*BOOK, "note.report.json", "note.report.md", "note.script.txt"])


def test_progress_on_a_terminal(tmp_path: Path, source: Path) -> None:
    result = Cli(tmp_path, live=True)("convert", source, "-o", tmp_path / "b")
    assert result.code == 0
    assert "\rSpeaking chapter 1 of 1, note: 4 of 4 sentences" in result.err
    assert result.err.endswith("\n")


def test_the_progress_numbers_a_chapter_among_the_chapters_spoken(cli: Cli, tmp_path: Path) -> None:
    """#432: with chapter 2 left out, chapter 3 is the second chapter spoken, as on the
    web card (D-695)."""
    source = tmp_path / "in" / "three.md"
    source.parent.mkdir()
    parts = [f"# Part {n}\n\nThe text of part {n} is here. It has two sentences." for n in "ABC"]
    source.write_text("\n\n".join(parts), encoding="utf-8")
    result = cli("convert", source, "-o", tmp_path / "b", "--chapters", "1,3")
    assert result.code == 0, result.err
    assert "Speaking chapter 1 of 2, Part A:" in result.err
    assert "Speaking chapter 2 of 2, Part C:" in result.err
    assert "chapter 3" not in result.err


def test_nothing_to_read(cli: Cli, tmp_path: Path) -> None:
    source = small_pdf(tmp_path / "in", LINES)
    result = cli("convert", source, "-o", tmp_path / "b", "-q", "--chapters", "5")
    assert result.code == 1
    assert "there is nothing to read in the chosen chapters" in result.err
    assert "there is no chapter 5" not in result.out


def test_skipped_sentences_are_listed(tmp_path: Path, source: Path) -> None:
    cli = Cli(tmp_path, voice=FakeVoice(fail_on=lambda text: text.startswith("Then")))
    result = cli("convert", source, "-o", tmp_path / "b", "-q")
    assert result.code == 0, result.err
    assert (
        "sci2audio: warning: the voice could not say this sentence on page 1, so it is left "
        "out: 'Then comes a third one.'"
    ) in result.err


def test_a_guessed_encoding_is_named_when_converting(cli: Cli, tmp_path: Path) -> None:
    """D-346, as for `script`."""
    source = tmp_path / "in" / "old notes.txt"
    source.parent.mkdir()
    source.write_bytes("Café notes in an old file.\n".encode("cp1252"))
    result = cli("convert", source, "-o", tmp_path / "book", "-q")
    assert result.code == 0, result.err
    assert result.err.count("old notes.txt is not saved as UTF-8; it was read as Windows-1252") == 1


# ---- a PDF's pages while it is read (#343) and Ctrl-C while it is read (#344) ---------------


def test_the_pages_of_the_pdf_are_shown_as_it_is_read(
    cli: Cli, source: Path, tmp_path: Path
) -> None:
    result = cli("convert", source, "-o", tmp_path / "b")
    assert result.code == 0, result.err
    lines = result.err.splitlines()
    assert lines[:3] == [
        "Reading the file ...",
        "Reading page 1 of 1",
        "Finding the reading order ...",
    ]


def test_quiet_shows_no_pages(cli: Cli, source: Path, tmp_path: Path) -> None:
    result = cli("convert", source, "-o", tmp_path / "b", "-q", "--language", "en")
    assert result.code == 0, result.err
    assert result.err == ""  # no phase, no page; the language is given, so no warning


def test_without_a_terminal_a_long_pdf_shows_one_page_line_per_tenth(tmp_path: Path) -> None:
    from pdf_maker import Text, make_pdf

    book = tmp_path / "in" / "book.pdf"
    book.parent.mkdir()
    book.write_bytes(
        make_pdf(*([Text(f"Page {n} has words.", 72, 100, size=11)] for n in range(25)))
    )
    result = Cli(tmp_path)("script", book, "-o", tmp_path / "out")
    assert result.code == 0, result.err
    pages = [line for line in result.err.splitlines() if line.startswith("Reading page")]
    # a line when the tenth (page * 10 // 25) changes: pages 1, 3, 5, 8, 10, 13, 15, 18, 20, 23, 25
    assert pages == [f"Reading page {n} of 25" for n in (1, 3, 5, 8, 10, 13, 15, 18, 20, 23, 25)]


@pytest.mark.every_pdf_read
def test_ctrl_c_while_the_pdf_is_read_stops_the_reader_at_once(
    tmp_path: Path, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import reader_targets

    from sci2audio.extraction import pdf

    monkeypatch.setattr(pdf, "_read_file", reader_targets.hanging_read)
    started = source.parent / "started"

    def press_ctrl_c_once_reading() -> None:
        deadline = time.monotonic() + 60
        while not started.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        _thread.interrupt_main()

    threading.Thread(target=press_ctrl_c_once_reading, daemon=True).start()
    began = time.monotonic()
    result = Cli(tmp_path)("convert", source, "-o", tmp_path / "b", "-q")
    assert started.exists()
    # clock-bound: it did not wait for the reader's 30 s
    assert time.monotonic() - began < 25
    assert result.code == 130
    assert result.err.endswith(
        "sci2audio: the job was cancelled while the file was read; "
        "run the same command again to continue\n"
    )
    assert "damaged" not in result.err
    assert not (source.parent / "finished").exists()


@pytest.mark.every_pdf_read
@pytest.mark.skipif(sys.platform == "win32", reason="SIGINT to one child is POSIX only")
def test_ctrl_c_on_a_terminal_reaches_the_reader_too_and_still_reads_as_cancelled(
    tmp_path: Path, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A terminal's Ctrl-C reaches every process of the group: the reader child gets real
    SIGINTs from its start on, the program one KeyboardInterrupt (PR #366, D-628)."""
    import reader_targets

    from sci2audio.extraction import pdf

    monkeypatch.setattr(pdf, "_read_file", reader_targets.hanging_read)
    started = source.parent / "started"
    stop = threading.Event()

    def press_ctrl_c_once_reading() -> None:
        deadline = time.monotonic() + 60
        while not started.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        time.sleep(0.2)  # the child keeps getting SIGINTs on its page step
        _thread.interrupt_main()

    reader_targets.sigint_children(stop)
    threading.Thread(target=press_ctrl_c_once_reading, daemon=True).start()
    try:
        result = Cli(tmp_path)("convert", source, "-o", tmp_path / "b", "-q")
    finally:
        stop.set()
    assert started.exists()
    assert result.code == 130, result.err
    assert result.err.endswith(
        "sci2audio: the job was cancelled while the file was read; "
        "run the same command again to continue\n"
    )
    assert "cannot be read" not in result.err
    assert "damaged" not in result.err


def test_no_plugins_makes_the_audiobook_without_plugins(tmp_path: Path) -> None:
    """`convert --no-plugins` (#667) and the record of the plugins that made it (#669)."""
    steps = installed_steps(entry_points=[AMPERSAND])
    made = {}
    for name, flags in (("on", ()), ("off", ("--no-plugins",))):
        cli = Cli(tmp_path / name, steps=steps)
        source = small_pdf(tmp_path / name / "in", ["Salt & pepper are on the table."])
        result = cli("convert", source, "-o", tmp_path / name / "book", "-q", *flags)
        assert result.code == 0, result.err
        made[name] = json.loads((cli.work(source) / "audio.json").read_text(encoding="utf-8"))
    assert [p["step"] for p in made["on"]["plugins"]] == ["ampersand-and"]
    assert set(made["on"]["plugins"][0]) == {"step", "distribution", "version"}
    assert "plugins" not in made["on"]["settings"]
    assert "plugins" not in made["off"]
    assert made["off"]["settings"]["plugins"] is False


def test_convert_writes_the_same_files_as_before_chapters_became_playable_early(
    cli: Cli, tmp_path: Path, snapshot: SnapshotAssertion
) -> None:
    """#723: the job now writes each chapter as soon as it is spoken; the command line still
    writes the M4B and the same files. Pinned on main before that change: every file name,
    every text file whole, the read-along file, the job's record, and the tags and chapter
    marks of every audio file (raw MP3/M4B bytes differ between ffmpeg builds)."""
    source = tmp_path / "in" / "three.md"
    source.parent.mkdir()
    parts = [f"# Part {n}\n\nThe text of part {n} is here. It has two sentences." for n in "ABC"]
    source.write_text("\n\n".join(parts), encoding="utf-8", newline="\n")
    out = tmp_path / "b"
    result = cli("convert", source, "-o", out, "-q", "--subtitles", "--chapters", "1,3")
    assert result.code == 0, result.err
    record = audio_record(cli, source)
    record["sci2audio"] = "<version>"
    record["cache_bytes"] = "<size>"
    record["characters_per_second"] = "<measured>"
    files: dict[str, object] = {}
    for path in sorted(out.iterdir()):
        if path.suffix in (".mp3", ".m4b"):
            meta = ffmetadata(path)
            files[path.name] = {
                "tags": {
                    k: v.replace(__version__, "<version>")
                    for k, v in tags_of(meta).items()
                    if k != "encoder"
                },
                "chapters": chapters_of(meta),
            }
        else:
            files[path.name] = path.read_text(encoding="utf-8")
    assert {"files": files, "audio.json": record} == snapshot


@pytest.mark.every_pdf_read
def test_ctrl_c_that_ends_the_reader_while_it_starts_reads_as_cancelled(
    tmp_path: Path, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ctrl-C ends the reader child during its start (as on Windows, which cannot hold the
    signal back) and reaches the program a moment later: the job was cancelled, not a file
    that cannot be read (#367)."""
    import reader_targets

    from sci2audio.extraction import isolate, pdf

    folder = tmp_path / "target"
    folder.mkdir()
    monkeypatch.setattr(pdf, "_read_file", reader_targets.ends_while_starting(folder))
    monkeypatch.setattr(isolate, "_CANCEL_GRACE_SECONDS", 30.0)  # a busy machine is slow

    pressed = threading.Event()

    def press_ctrl_c_once_ended() -> None:
        deadline = time.monotonic() + 60
        while not (folder / "ended").exists() and time.monotonic() < deadline:
            time.sleep(0.005)
        _thread.interrupt_main()
        pressed.set()

    threading.Thread(target=press_ctrl_c_once_ended, daemon=True).start()
    try:
        result = Cli(tmp_path)("convert", source, "-o", tmp_path / "b", "-q")
        pressed.wait(70)
    except KeyboardInterrupt:  # before #367: the read had ended as unreadable
        pytest.fail("the read ended before the Ctrl-C reached the program")
    finally:
        reader_targets.forget_ends_while_starting(folder)
    assert (folder / "ended").exists()
    assert result.code == 130, result.err
    assert result.err.endswith(
        "sci2audio: the job was cancelled while the file was read; "
        "run the same command again to continue\n"
    )
    assert "cannot be read" not in result.err


# ---- a declared cover left out (#1397) ------------------------------------------------------


def epub_with_cover(folder: Path, cover: bytes | None) -> Path:
    items = (
        [] if cover is None else [Item("c", "cover.img", "image/jpeg", "cover-image", cover, False)]
    )
    folder.mkdir(parents=True)
    path = folder / "book.epub"
    path.write_bytes(make_epub("<p>A short book.</p><p>It has two lines.</p>", items=items))
    return path


WARNING = "sci2audio: warning: the EPUB's cover picture is left out of the audiobook: "


@pytest.mark.parametrize(
    ("cover", "why"),
    [
        pytest.param(b"<svg/>", "it is not a JPEG, PNG, GIF or WebP picture", id="unsupported"),
        pytest.param(
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR" + struct.pack(">II", 20_000, 20_000),
            "it is larger than the cover limits (20 MB, 10,000 pixels a side, 25 megapixels)",
            id="too-large",
        ),
        pytest.param(
            b"\xff\xd8\xff" + b"junk" * 100, "it is damaged or could not be used", id="damaged"
        ),
    ],
)
def test_a_dropped_cover_is_one_warning(tmp_path: Path, cover: bytes, why: str) -> None:
    dropped = Cli(tmp_path / "a")
    result = dropped(
        "convert", epub_with_cover(tmp_path / "a" / "in", cover), "-o", tmp_path / "a" / "b"
    )
    assert result.code == 0, result.err
    assert result.err.count(WARNING) == 1
    assert f"{WARNING}{why}\n" in result.err
    without = Cli(tmp_path / "z")
    plain = without(
        "convert", epub_with_cover(tmp_path / "z" / "in", None), "-o", tmp_path / "z" / "b"
    )
    assert plain.code == 0, plain.err
    assert "cover" not in plain.err
    # stdout is the same as for a book without a cover
    assert result.out.replace(str(tmp_path / "a"), "") == plain.out.replace(str(tmp_path / "z"), "")


def test_a_cover_that_is_used_gives_no_warning(tmp_path: Path, cli: Cli) -> None:
    with zipfile.ZipFile(CORPUS / "epub" / "wells-the-time-machine.epub") as archive:
        image = archive.read("epub/images/cover.jpg")
    result = cli("convert", epub_with_cover(tmp_path / "in", image), "-o", tmp_path / "b")
    assert result.code == 0, result.err
    assert "cover" not in result.err
