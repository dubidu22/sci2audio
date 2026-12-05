"""Every refusal the reuse of earlier chapters can raise, pinned word for word at the jobs'
own interface, and the chapter record pinned byte for byte (#1524, #1526).

Written against the code as it stood before the made-with record and the reuse judgements
moved into one module, so the move is checked against what was, not against itself. A
change to one of these messages, or to the record's bytes, is a change a person sees."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any

import pytest
from audio_fakes import FakeVoice
from epub_maker import Item, make_epub

from sci2audio.app import (
    JobError,
    JobSettings,
    OutputExistsError,
    SettingsChangedError,
    build_book,
    kept_settings,
    run_audio_job,
)
from sci2audio.app.audio import finished_audiobook
from sci2audio.app.playable import RECORD, read_record, spoken_path, write_record
from sci2audio.output import Ffmpeg, OutputSettings, find_ffmpeg
from sci2audio.output import chapters as chapters_module

TITLES = ("Alpha", "Beta", "Gamma")
TIME_MACHINE = (
    Path(__file__).resolve().parents[1] / "corpus" / "epub" / "wells-the-time-machine.epub"
)
BOOK = "\n\n".join(f"# {t}\n\nThe chapter {t} starts here. It ends with {t}." for t in TITLES)

EARLIER_VERSION = (
    "the chapters made so far were made by an earlier version of sci2audio, which did not "
    "keep their settings; choose to replace them"
)
UNREADABLE_SETTINGS = (
    "the settings the chapters made so far were made with cannot be read; choose to replace them"
)
PRINTED_ORDER = (
    "chapters are added only to an audiobook read in printed order, and this one is read in "
    "the order chosen; choose to replace them"
)
BOOK_EARLIER_VERSION = (
    "the chapters were made by an earlier version of sci2audio, which did not keep what the "
    "whole audiobook is built from; make the chapters again"
)
BOOK_UNREADABLE = "the chapter record of this audiobook cannot be read; make the chapters again"
BOOK_NOTHING_MADE = "no chapter of this audiobook is made yet; make its chapters first"

# what the chapters of `run(folder, FakeVoice(), …)` are made with, as their record keeps it
MADE: dict[str, Any] = {
    "settings": {
        "language": "",
        "switched_off": ["footnote-texts"],
        "voice": "",
        "speed": 1.0,
        "letter_pace": "normal",
    },
    "voice": ["fake", "fake-1", "af_heart"],
    "output": {
        "chapter_pause": 2.0,
        "heading_pause": 1.0,
        "paragraph_pause": 0.6,
        "pause_edit": 0.5,
        "clause_pause": 0.25,
        "sentence_pause": 0.3,
        "mp3": True,
        "m4b": False,
        "mp3_bitrate": "64k",
        "aac_bitrate": "64k",
        "subtitles": False,
    },
    "book": ["book", [], "en"],
}
MADE_SHA256 = "3397b32a22b49072d5186ca34dc2217c6c74ae5a8dd9ad0b97a19cf15e7b0422"


def source(folder: Path) -> Path:
    path = folder / "in" / "book.md"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(BOOK, encoding="utf-8", newline="\n")
    return path


def run(folder: Path, voice: FakeVoice, chapters: tuple[int, ...], **kwargs: Any) -> Any:
    settings = JobSettings(
        chapters=chapters, output_folder=folder / "out", **kwargs.pop("settings", {})
    )
    return run_audio_job(source(folder), settings, folder / "work", voice=voice.source(), **kwargs)


def finished(folder: Path, chapters: tuple[int, ...], **kwargs: Any) -> tuple[int, ...] | None:
    settings = JobSettings(chapters=chapters, output_folder=folder / "out")
    return finished_audiobook(
        source(folder), settings, folder / "work", voice=FakeVoice().source(), **kwargs
    )


def record_data(folder: Path) -> dict[str, Any]:
    return json.loads((folder / "work" / RECORD).read_text(encoding="utf-8"))


def change_record(folder: Path, change: Any) -> None:
    """Change the stored record as `change(data)` does, as a hand or another program might."""
    data = record_data(folder)
    change(data)
    (folder / "work" / RECORD).write_text(json.dumps(data), encoding="utf-8")


def as_version_1(data: dict[str, Any]) -> None:
    """The record as #723 (version 1) wrote it."""
    for key in ("order", "made", "built"):
        del data[key]
    for chapter in data["chapters"]:
        del chapter["spoken"]
    data["version"] = 1


def refusal(error: pytest.ExceptionInfo[BaseException]) -> tuple[type[BaseException], str]:
    return type(error.value), str(error.value)


# ---- the audio job ---------------------------------------------------------------------


def test_a_finished_audiobook_is_refused_naming_its_files(tmp_path: Path) -> None:
    run(tmp_path, FakeVoice(), (0, 1))
    with pytest.raises(OutputExistsError) as raised:
        run(tmp_path, FakeVoice(), (0, 1))
    assert refusal(raised) == (
        OutputExistsError,
        "these files exist already: book - 01 Alpha.mp3, book - 02 Beta.mp3, "
        "book.readalong.json; choose to replace them",
    )


def test_a_file_that_is_not_the_jobs_own_is_refused_naming_it(tmp_path: Path) -> None:
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "book - 02 Beta.mp3").write_bytes(b"the person's")
    with pytest.raises(OutputExistsError) as raised:
        run(tmp_path, FakeVoice(), (0, 1))
    assert refusal(raised) == (
        OutputExistsError,
        "these files exist already: book - 02 Beta.mp3; choose to replace them",
    )


def test_other_settings_are_refused_with_both_made_with_records(tmp_path: Path) -> None:
    run(tmp_path, FakeVoice(), (0,))
    stored = record_data(tmp_path)["made"]
    with pytest.raises(SettingsChangedError) as raised:
        run(tmp_path, FakeVoice(), (1,), settings={"speed": 1.2})
    assert refusal(raised) == (
        SettingsChangedError,
        "the chapters made so far were made with other settings (settings speed: 1.0, now "
        "1.2); keep the settings they were made with, or choose to replace them all",
    )
    error = raised.value
    assert isinstance(error, SettingsChangedError)
    assert error.old == stored == MADE
    assert error.new == {**MADE, "settings": {**MADE["settings"], "speed": 1.2}}
    assert error.changes == ["settings speed: 1.0, now 1.2"]


@pytest.mark.parametrize("keep", [False, True], ids=["plain", "keep-settings"])
def test_a_version_1_record_is_refused_as_made_by_an_earlier_version(
    tmp_path: Path, keep: bool
) -> None:
    run(tmp_path, FakeVoice(), (0,))
    change_record(tmp_path, as_version_1)
    with pytest.raises(OutputExistsError) as raised:
        run(tmp_path, FakeVoice(), (1,), keep_settings=keep)
    assert refusal(raised) == (OutputExistsError, EARLIER_VERSION)


def test_keeping_settings_a_voice_update_cannot_bring_back_is_refused_naming_it(
    tmp_path: Path,
) -> None:
    run(tmp_path, FakeVoice(), (0,))
    with pytest.raises(OutputExistsError) as raised:
        run(tmp_path, FakeVoice(version="fake-2"), (1,), keep_settings=True)
    assert refusal(raised) == (
        OutputExistsError,
        "the chapters made so far cannot be matched: voice: fake, fake-1, af_heart, now "
        "fake, fake-2, af_heart; choose to replace them",
    )


@pytest.mark.parametrize(
    ("made", "chosen"),
    [((2, 0), (1,)), ((0,), (2, 0))],
    ids=["chosen-then-more", "book-then-chosen"],
)
def test_adding_outside_printed_order_is_refused(
    tmp_path: Path, made: tuple[int, ...], chosen: tuple[int, ...]
) -> None:
    run(tmp_path, FakeVoice(), made)
    with pytest.raises(OutputExistsError) as raised:
        run(tmp_path, FakeVoice(), chosen)
    assert refusal(raised) == (OutputExistsError, PRINTED_ORDER)


def _unknown_output_field(data: dict[str, Any]) -> None:
    data["made"]["output"]["bogus"] = 1


def _no_speed(data: dict[str, Any]) -> None:
    del data["made"]["settings"]["speed"]


def _bad_category(data: dict[str, Any]) -> None:
    data["made"]["settings"]["switched_off"] = ["no-such-category"]


def _list_bitrate(data: dict[str, Any]) -> None:
    # raised a bare AttributeError before #1572
    data["made"]["output"]["mp3_bitrate"] = ["64k"]


UNREADABLE = [_unknown_output_field, _no_speed, _bad_category, _list_bitrate]
UNREADABLE_IDS = ["unknown-output-field", "no-speed", "unknown-category", "list-bitrate"]


@pytest.mark.parametrize("change", UNREADABLE, ids=UNREADABLE_IDS)
def test_keeping_settings_that_cannot_be_read_is_refused(tmp_path: Path, change: Any) -> None:
    run(tmp_path, FakeVoice(), (0,))
    change_record(tmp_path, change)
    with pytest.raises(OutputExistsError) as raised:
        run(tmp_path, FakeVoice(), (1,), keep_settings=True)
    assert refusal(raised) == (OutputExistsError, UNREADABLE_SETTINGS)


# ---- the kept settings the command line asks for -----------------------------------------


def test_the_kept_settings_of_a_version_1_record_are_refused(tmp_path: Path) -> None:
    run(tmp_path, FakeVoice(), (0,))
    change_record(tmp_path, as_version_1)
    with pytest.raises(OutputExistsError) as raised:
        kept_settings(tmp_path / "work", JobSettings(chapters=(1,)))
    assert refusal(raised) == (OutputExistsError, EARLIER_VERSION)


@pytest.mark.parametrize("change", UNREADABLE, ids=UNREADABLE_IDS)
def test_kept_settings_that_cannot_be_read_are_refused(tmp_path: Path, change: Any) -> None:
    run(tmp_path, FakeVoice(), (0,))
    change_record(tmp_path, change)
    with pytest.raises(OutputExistsError) as raised:
        kept_settings(tmp_path / "work", JobSettings(chapters=(1,)))
    assert refusal(raised) == (OutputExistsError, UNREADABLE_SETTINGS)


@pytest.mark.parametrize("part", ["settings", "output"])
def test_the_kept_settings_of_a_made_with_record_missing_a_whole_part_are_refused(
    tmp_path: Path, part: str
) -> None:
    # a bare KeyError before #1572, which the command line reported as a bug
    run(tmp_path, FakeVoice(), (0,))
    change_record(tmp_path, lambda data: data["made"].pop(part))
    with pytest.raises(OutputExistsError) as raised:
        kept_settings(tmp_path / "work", JobSettings(chapters=(1,)))
    assert refusal(raised) == (OutputExistsError, UNREADABLE_SETTINGS)


# ---- the finished check of `convert --with-script` ----------------------------------------


@pytest.mark.parametrize("change", UNREADABLE, ids=UNREADABLE_IDS)
def test_the_finished_check_keeping_settings_that_cannot_be_read_refuses(
    tmp_path: Path, change: Any
) -> None:
    # a known quirk (#1524): the check refuses here instead of answering None
    run(tmp_path, FakeVoice(), (0, 1))
    assert finished(tmp_path, (0, 1), keep_settings=True) == (0, 1)
    change_record(tmp_path, change)
    with pytest.raises(OutputExistsError) as raised:
        finished(tmp_path, (0, 1), keep_settings=True)
    assert refusal(raised) == (OutputExistsError, UNREADABLE_SETTINGS)


@pytest.mark.parametrize("keep", [False, True], ids=["plain", "keep-settings"])
def test_the_finished_check_of_a_version_1_record_answers_none(tmp_path: Path, keep: bool) -> None:
    run(tmp_path, FakeVoice(), (0, 1))
    change_record(tmp_path, as_version_1)
    assert finished(tmp_path, (0, 1), keep_settings=keep) is None


# ---- the whole book built on request -----------------------------------------------------


def test_building_the_book_with_nothing_made_is_refused(tmp_path: Path) -> None:
    with pytest.raises(JobError) as raised:
        build_book(tmp_path / "work", tmp_path / "out")
    assert refusal(raised) == (JobError, BOOK_NOTHING_MADE)


def test_building_the_book_of_a_version_1_record_is_refused(tmp_path: Path) -> None:
    run(tmp_path, FakeVoice(), (0,))
    change_record(tmp_path, as_version_1)
    with pytest.raises(JobError) as raised:
        build_book(tmp_path / "work", tmp_path / "out")
    assert refusal(raised) == (JobError, BOOK_EARLIER_VERSION)


def _book_of_two(data: dict[str, Any]) -> None:
    data["made"]["book"] = ["book", []]


def _unknown_book_output_field(data: dict[str, Any]) -> None:
    data["made"]["output"]["bogus"] = 1


def _no_book(data: dict[str, Any]) -> None:
    del data["made"]["book"]


def _empty_title(data: dict[str, Any]) -> None:
    data["made"]["book"][0] = " "


@pytest.mark.parametrize(
    "change",
    [_book_of_two, _unknown_book_output_field, _no_book, _empty_title, _list_bitrate],
    ids=["book-of-two", "unknown-output-field", "no-book", "empty-title", "list-bitrate"],
)
def test_building_the_book_from_a_record_that_cannot_be_read_is_refused(
    tmp_path: Path, change: Any
) -> None:
    run(tmp_path, FakeVoice(), (0,))
    change_record(tmp_path, change)
    with pytest.raises(JobError) as raised:
        build_book(tmp_path / "work", tmp_path / "out")
    assert refusal(raised) == (JobError, BOOK_UNREADABLE)


# ---- the chapter record, byte for byte ---------------------------------------------------


def test_the_record_after_an_add_is_the_one_a_whole_run_writes(tmp_path: Path) -> None:
    run(tmp_path / "added", FakeVoice(), (0,))
    run(tmp_path / "added", FakeVoice(), (2,))
    run(tmp_path / "whole", FakeVoice(), (0, 2))
    added = (tmp_path / "added" / "work" / RECORD).read_bytes()
    assert added == (tmp_path / "whole" / "work" / RECORD).read_bytes()
    data = json.loads(added)
    assert (data["version"], data["settings"], data["made"]) == (2, MADE_SHA256, MADE)
    assert data["planned"] == [0, 2]


def _version_1_unfinished(data: dict[str, Any]) -> None:
    """A version 1 run stopped while its first chapters' files were still pending."""
    as_version_1(data)
    data["complete"] = False
    data["pending"] = [f for c in data["chapters"] for f in c["files"]]
    data["chapters"] = []


def test_the_record_after_a_version_1_resume_is_the_one_a_whole_run_writes(
    tmp_path: Path,
) -> None:
    run(tmp_path / "resumed", FakeVoice(), (0, 1))
    change_record(tmp_path / "resumed", _version_1_unfinished)
    voice = FakeVoice()
    run(tmp_path / "resumed", voice, (0, 1))
    assert voice.spoken == []  # every chunk from the cache
    run(tmp_path / "whole", FakeVoice(), (0, 1))
    resumed = (tmp_path / "resumed" / "work" / RECORD).read_bytes()
    assert resumed == (tmp_path / "whole" / "work" / RECORD).read_bytes()
    data = json.loads(resumed)
    assert (data["version"], data["settings"], data["made"]) == (2, MADE_SHA256, MADE)


def test_a_version_2_record_read_and_written_again_is_byte_identical(tmp_path: Path) -> None:
    run(tmp_path, FakeVoice(), (0, 2))
    stored = (tmp_path / "work" / RECORD).read_bytes()
    record = read_record(tmp_path / "work")
    assert record is not None
    write_record(tmp_path / "work", record)
    assert (tmp_path / "work" / RECORD).read_bytes() == stored


def test_a_version_1_record_read_and_written_again_is_written_as_version_2_without_made_with(
    tmp_path: Path,
) -> None:
    run(tmp_path, FakeVoice(), (0, 2))
    change_record(tmp_path, as_version_1)
    stored = record_data(tmp_path)
    record = read_record(tmp_path / "work")
    assert record is not None
    write_record(tmp_path / "work", record)
    expected = {
        "format": "sci2audio-chapters",
        "version": 2,
        "complete": stored["complete"],
        "settings": stored["settings"],
        "planned": stored["planned"],
        "chapters": [{**c, "spoken": ""} for c in stored["chapters"]],
        "book": stored["book"],
        "pending": stored["pending"],
        "order": "book",
        "made": None,
        "built": [],
    }
    text = json.dumps(expected, ensure_ascii=False, indent=2) + "\n"
    assert (tmp_path / "work" / RECORD).read_bytes() == text.encode("utf-8")
    again = read_record(tmp_path / "work")
    assert again is not None
    write_record(tmp_path / "work", again)
    assert (tmp_path / "work" / RECORD).read_bytes() == text.encode("utf-8")


# ---- a whole part of the made-with record missing, where settings are kept (#1527) ---------


@pytest.mark.parametrize("part", ["settings", "output"])
def test_a_job_keeping_settings_of_a_record_missing_a_whole_part_is_refused(
    tmp_path: Path, part: str
) -> None:
    # a bare KeyError before #1572, as `kept_settings` above
    run(tmp_path, FakeVoice(), (0,))
    change_record(tmp_path, lambda data: data["made"].pop(part))
    with pytest.raises(OutputExistsError) as raised:
        run(tmp_path, FakeVoice(), (1,), keep_settings=True)
    assert refusal(raised) == (OutputExistsError, UNREADABLE_SETTINGS)


@pytest.mark.parametrize("part", ["settings", "output"])
def test_the_finished_check_keeping_settings_of_a_record_missing_a_whole_part_refuses_alike(
    tmp_path: Path, part: str
) -> None:
    run(tmp_path, FakeVoice(), (0, 1))
    change_record(tmp_path, lambda data: data["made"].pop(part))
    with pytest.raises(OutputExistsError) as raised:
        finished(tmp_path, (0, 1), keep_settings=True)
    assert refusal(raised) == (OutputExistsError, UNREADABLE_SETTINGS)


# ---- book details that cannot be compared (#1572) ------------------------------------------


def _book_as_mapping(data: dict[str, Any]) -> None:
    # raised a bare KeyError or TypeError in the same-book check before #1572
    data["made"]["book"] = {"title": "book", "authors": []}


@pytest.mark.parametrize("keep", [False, True], ids=["plain", "keep-settings"])
def test_a_job_on_a_record_whose_book_details_cannot_be_compared_is_refused(
    tmp_path: Path, keep: bool
) -> None:
    run(tmp_path, FakeVoice(), (0,))
    change_record(tmp_path, _book_as_mapping)
    with pytest.raises(OutputExistsError) as raised:
        run(tmp_path, FakeVoice(), (1,), keep_settings=keep)
    assert refusal(raised) == (OutputExistsError, UNREADABLE_SETTINGS)


@pytest.mark.parametrize("keep", [False, True], ids=["plain", "keep-settings"])
def test_the_finished_check_of_a_record_whose_book_details_cannot_be_compared_refuses(
    tmp_path: Path, keep: bool
) -> None:
    run(tmp_path, FakeVoice(), (0, 1))
    change_record(tmp_path, _book_as_mapping)
    with pytest.raises(OutputExistsError) as raised:
        finished(tmp_path, (0, 1), keep_settings=keep)
    assert refusal(raised) == (OutputExistsError, UNREADABLE_SETTINGS)


def test_a_job_replacing_a_record_whose_book_details_cannot_be_compared_replaces_it(
    tmp_path: Path,
) -> None:
    # the refusal says to replace them, so replacing is never refused for it; the same-book
    # check is not asked, as replacing answers before it (#1572)
    run(tmp_path, FakeVoice(), (0,))
    change_record(tmp_path, _book_as_mapping)
    run(tmp_path, FakeVoice(), (1,), overwrite=True)
    assert record_data(tmp_path)["made"] == MADE


# ---- the audio job, when no chapter made so far is still its own (#1527) -------------------


def _change_alpha(folder: Path) -> None:
    (folder / "out" / "book - 01 Alpha.mp3").write_bytes(b"changed by hand")


def test_other_settings_with_no_chapter_still_the_jobs_own_refuse_the_files_not_the_settings(
    tmp_path: Path,
) -> None:
    # nothing made so far is taken, so the settings are not compared: the files in the way
    # are refused as any other files
    run(tmp_path, FakeVoice(), (0,))
    _change_alpha(tmp_path)
    with pytest.raises(OutputExistsError) as raised:
        run(tmp_path, FakeVoice(), (1,), settings={"speed": 1.2})
    assert refusal(raised) == (
        OutputExistsError,
        "these files exist already: book.readalong.json; choose to replace them",
    )


def test_a_version_1_record_with_no_chapter_still_the_jobs_own_refuses_the_files(
    tmp_path: Path,
) -> None:
    run(tmp_path, FakeVoice(), (0,))
    change_record(tmp_path, as_version_1)
    _change_alpha(tmp_path)
    with pytest.raises(OutputExistsError) as raised:
        run(tmp_path, FakeVoice(), (1,))
    assert refusal(raised) == (
        OutputExistsError,
        "these files exist already: book.readalong.json; choose to replace them",
    )


M4B_ONLY = OutputSettings(mp3=False, m4b=True)


@pytest.mark.parametrize("settings", [{}, {"speed": 1.2}], ids=["same-settings", "other-settings"])
def test_an_m4b_only_audiobook_is_not_added_to_and_refuses_its_files_not_the_settings(
    tmp_path: Path, settings: dict[str, Any]
) -> None:
    # its chapters have no files of their own, so none counts as made
    run(tmp_path, FakeVoice(), (0,), output_settings=M4B_ONLY)
    with pytest.raises(OutputExistsError) as raised:
        run(tmp_path, FakeVoice(), (0, 1), output_settings=M4B_ONLY, settings=settings)
    assert refusal(raised) == (
        OutputExistsError,
        "these files exist already: book.m4b, book.readalong.json; choose to replace them",
    )


# ---- what the finished check answers (#1527) ----------------------------------------------


def check(
    folder: Path, chosen: tuple[int, ...], voice: FakeVoice | None = None, **kwargs: Any
) -> tuple[int, ...] | None:
    settings = JobSettings(
        chapters=chosen, output_folder=folder / "out", **kwargs.pop("settings", {})
    )
    return finished_audiobook(
        source(folder), settings, folder / "work", voice=(voice or FakeVoice()).source(), **kwargs
    )


def _another_book(data: dict[str, Any]) -> None:
    data["made"]["book"][0] = "another book"


@pytest.mark.parametrize(
    ("made", "chosen", "expected"),
    [
        ((0, 1), (0, 1), (0, 1)),
        ((0, 1), (0,), (0, 1)),  # within those made: the whole audiobook in place
        ((0, 1), (7,), (0, 1)),  # no chapter the text has: as within
        ((0,), (0, 1), None),  # one to add
        ((2, 0), (2, 0), (2, 0)),
        ((2, 0), (0, 2), None),
        ((0, 1), (1, 0), None),
    ],
    ids=[
        "same",
        "within",
        "none-known",
        "beyond",
        "chosen-same",
        "chosen-then-book",
        "book-then-chosen",
    ],
)
def test_the_finished_check_answers_by_the_chapters_and_their_order(
    tmp_path: Path, made: tuple[int, ...], chosen: tuple[int, ...], expected: Any
) -> None:
    run(tmp_path, FakeVoice(), made)
    assert check(tmp_path, chosen) == expected


def test_the_finished_check_answers_none_for_other_settings(tmp_path: Path) -> None:
    run(tmp_path, FakeVoice(), (0, 1))
    assert check(tmp_path, (0, 1), settings={"speed": 1.2}) is None
    assert check(tmp_path, (0, 1), FakeVoice(version="fake-2"), keep_settings=True) is None
    assert check(tmp_path, (0, 1), keep_settings=True, settings={"speed": 1.2}) == (0, 1)


def test_the_finished_check_answers_none_for_another_books_record(tmp_path: Path) -> None:
    run(tmp_path, FakeVoice(), (0, 1))
    change_record(tmp_path, _another_book)
    assert check(tmp_path, (0, 1)) is None


def test_the_finished_check_answers_none_when_a_file_it_vouches_for_changed(
    tmp_path: Path,
) -> None:
    run(tmp_path, FakeVoice(), (0, 1))
    _change_alpha(tmp_path)
    assert check(tmp_path, (0, 1)) is None


def test_the_finished_check_answers_none_when_its_record_vouches_for_no_file(
    tmp_path: Path,
) -> None:
    def no_files(data: dict[str, Any]) -> None:
        data["book"] = []
        for chapter in data["chapters"]:
            chapter["files"] = []

    run(tmp_path, FakeVoice(), (0, 1))
    change_record(tmp_path, no_files)
    assert check(tmp_path, (0, 1)) is None


@pytest.mark.parametrize(
    ("made", "chosen", "settings", "expected"),
    [
        ((0, 1), (0, 1), {}, None),  # no chapter has files: none is within those made
        ((0, 1), (7,), {}, (0, 1)),
        ((0, 1), (7,), {"speed": 1.2}, None),
        ((1, 0), (1, 0), {}, (1, 0)),
        ((1, 0), (0, 1), {}, None),
        ((1, 0), (1, 0), {"speed": 1.2}, None),
    ],
    ids=[
        "book",
        "none-known",
        "none-known-other-settings",
        "chosen-same",
        "chosen-other",
        "chosen-other-settings",
    ],
)
def test_the_finished_check_of_an_m4b_only_audiobook_compares_it_whole(
    tmp_path: Path,
    made: tuple[int, ...],
    chosen: tuple[int, ...],
    settings: dict[str, Any],
    expected: Any,
) -> None:
    run(tmp_path, FakeVoice(), made, output_settings=M4B_ONLY)
    assert all(not c["files"] for c in record_data(tmp_path)["chapters"])
    got = check(tmp_path, chosen, output_settings=M4B_ONLY, settings=settings)
    assert got == expected


# ---- a refusal comes before the script is prepared (#1527) --------------------------------


def _record_as_chosen_order(data: dict[str, Any]) -> None:
    data["order"] = "chosen"


SPEED_CHANGED = (
    "the chapters made so far were made with other settings (settings speed: 1.0, now 1.2); "
    "keep the settings they were made with, or choose to replace them all"
)
VOICE_NOT_MATCHED = (
    "the chapters made so far cannot be matched: voice: fake, fake-1, af_heart, now fake, "
    "fake-2, af_heart; choose to replace them"
)


@pytest.mark.parametrize(
    ("change", "chosen", "kwargs", "expected"),
    [
        (None, (1,), {"settings": {"speed": 1.2}}, (SettingsChangedError, SPEED_CHANGED)),
        (as_version_1, (1,), {}, (OutputExistsError, EARLIER_VERSION)),
        (
            None,
            (1,),
            {"keep_settings": True, "version": "fake-2"},
            (OutputExistsError, VOICE_NOT_MATCHED),
        ),
        (_record_as_chosen_order, (0, 1), {}, (OutputExistsError, PRINTED_ORDER)),
    ],
    ids=["other-settings", "version-1", "not-matched", "printed-order"],
)
def test_the_job_refuses_after_reading_and_before_the_script_is_prepared(
    tmp_path: Path,
    change: Any,
    chosen: tuple[int, ...],
    kwargs: dict[str, Any],
    expected: tuple[type[BaseException], str],
) -> None:
    run(tmp_path, FakeVoice(), (0,))
    if change is not None:
        change_record(tmp_path, change)
    phases: list[str] = []
    options = {k: v for k, v in kwargs.items() if k != "version"}
    voice = FakeVoice(version=kwargs.get("version", "fake-1"))
    with pytest.raises(expected[0]) as raised:
        run(tmp_path, voice, chosen, progress=lambda event: phases.append(event.phase), **options)
    assert refusal(raised) == expected
    assert phases == ["reading", "layout"]
    assert voice.spoken == []


# ---- each chapter: taken as it is or made again, by the job and the finished check (#1528) --


class Counting(Ffmpeg):
    """The real ffmpeg, noting the file each run writes."""

    def __init__(self) -> None:
        super().__init__(find_ffmpeg())
        object.__setattr__(self, "written", [])

    def run(self, args, feed=()):  # type: ignore[no-untyped-def]
        self.written.append(Path(args[-1]).name)  # type: ignore[attr-defined]
        return super().run(args, feed)


def encoded(ffmpeg: Counting) -> list[str]:
    """The chapter MP3s a run encoded: those it did not take as they were."""
    names = [n for n in ffmpeg.written if n.endswith(".mp3.partial")]  # type: ignore[attr-defined]
    return [n.removeprefix(".").removesuffix(".partial") for n in names]


def tried(texts: list[str], cannot: str) -> Any:
    """A voice that cannot speak a sentence holding `cannot`, noting every text it is asked."""

    def fails(text: str) -> bool:
        texts.append(text)
        return cannot in text

    return fails


def test_with_every_sentence_spoken_the_finished_check_and_a_replacing_run_take_every_chapter(
    tmp_path: Path,
) -> None:
    run(tmp_path, FakeVoice(), (0, 1, 2))
    assert finished(tmp_path, (0, 1, 2)) == (0, 1, 2)
    voice, ffmpeg = FakeVoice(), Counting()
    run(tmp_path, voice, (0, 1, 2), overwrite=True, ffmpeg=ffmpeg)
    assert voice.spoken == []
    assert encoded(ffmpeg) == []


def test_a_chunk_missing_from_the_cache_turns_both_away_from_its_chapter(tmp_path: Path) -> None:
    run(tmp_path, FakeVoice(), (0, 1, 2))
    spoken = json.loads(spoken_path(tmp_path / "work", 1).read_text(encoding="utf-8"))
    chunk = next(file for file, *_, text, _ in spoken["chunks"] if "ends with Beta" in text)
    (tmp_path / "work" / chunk).unlink()
    assert finished(tmp_path, (0, 1, 2)) is None
    voice, ffmpeg = FakeVoice(), Counting()
    run(tmp_path, voice, (0, 1, 2), overwrite=True, ffmpeg=ffmpeg)
    assert voice.texts == ["It ends with Beta."]
    assert encoded(ffmpeg) == ["book - 02 Beta.mp3"]


def test_a_sentence_the_voice_could_not_speak_is_left_out_by_the_check_and_tried_by_a_rerun(
    tmp_path: Path,
) -> None:
    # as ruled in #1523: the finished check times the chapter as it was made (#1252), a rerun
    # tries the sentence again and so makes its chapter again
    texts: list[str] = []
    run(tmp_path, FakeVoice(fail_on=tried(texts, "ends with Beta")), (0, 1, 2))
    assert [t for t in texts if "ends with Beta" in t] == ["It ends with Beta."]
    assert finished(tmp_path, (0, 1, 2)) == (0, 1, 2)
    texts.clear()
    ffmpeg = Counting()
    run(
        tmp_path,
        FakeVoice(fail_on=tried(texts, "ends with Beta")),
        (0, 1, 2),
        overwrite=True,
        ffmpeg=ffmpeg,
    )
    assert texts == ["It ends with Beta."]
    assert encoded(ffmpeg) == ["book - 02 Beta.mp3"]


def test_a_chapter_with_a_sentence_the_voice_could_not_speak_is_made_again_when_adding(
    tmp_path: Path,
) -> None:
    texts: list[str] = []
    run(tmp_path, FakeVoice(fail_on=tried(texts, "ends with Beta")), (0, 1))
    texts.clear()
    ffmpeg = Counting()
    run(tmp_path, FakeVoice(fail_on=tried(texts, "ends with Beta")), (2,), ffmpeg=ffmpeg)
    assert [t for t in texts if "Beta" in t] == ["It ends with Beta."]
    assert encoded(ffmpeg) == ["book - 02 Beta.mp3", "book - 03 Gamma.mp3"]


def _alpha_twice(stale_last: bool) -> Any:
    """A record holding chapter Alpha twice, once with a fingerprint no run gives: only a
    hand can write it, as the job replaces a chapter's entry."""

    def change(data: dict[str, Any]) -> None:
        alpha, *rest = data["chapters"]
        stale = {**alpha, "fingerprint": "0" * 64}
        data["chapters"] = [alpha, stale, *rest] if stale_last else [stale, alpha, *rest]

    return change


@pytest.mark.parametrize(
    ("stale_last", "expected"),
    [(True, None), (False, (0, 1))],
    ids=["stale-entry-last", "stale-entry-first"],
)
def test_a_chapter_recorded_twice_is_judged_by_the_finished_check_on_its_last_entry(
    tmp_path: Path, stale_last: bool, expected: Any
) -> None:
    run(tmp_path, FakeVoice(), (0, 1))
    change_record(tmp_path, _alpha_twice(stale_last))
    assert finished(tmp_path, (0, 1)) == expected


@pytest.mark.parametrize("stale_last", [True, False], ids=["stale-entry-last", "stale-entry-first"])
def test_a_chapter_recorded_twice_is_taken_by_the_job_on_either_entry(
    tmp_path: Path, stale_last: bool
) -> None:
    run(tmp_path, FakeVoice(), (0, 1))
    change_record(tmp_path, _alpha_twice(stale_last))
    ffmpeg = Counting()
    run(tmp_path, FakeVoice(), (0, 1), overwrite=True, ffmpeg=ffmpeg)
    assert encoded(ffmpeg) == []


# ---- the chapters' fingerprints, digest for digest (#1528) ----------------------------------


def test_the_chapters_fingerprints_are_these_digests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # the version of sci2audio is part of every fingerprint, so a release would change them.
    # Red here means every chapter made before is spoken again after an upgrade: find why,
    # do not just write the new digests in
    monkeypatch.setattr(chapters_module, "__version__", "0.0.0")
    run(tmp_path, FakeVoice(), (0, 1, 2))
    assert [c["fingerprint"] for c in record_data(tmp_path)["chapters"]] == [
        "02a0f98f95ae7e1076b5b9cdb150a596bfa528bf0e72608bb7c8cfe194f470b0",
        "2b949b140c037ea128e5247361dbc08586d35f10308ac8eaa6e831ebfc67f18d",
        "59fbd800ac6731f3c823b56054c59ba23f5e49e89b810d47be37ab66b1cabe76",
    ]


def test_a_chapters_fingerprint_with_a_cover_is_this_digest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # as above: red means every chapter made before is spoken again after an upgrade
    monkeypatch.setattr(chapters_module, "__version__", "0.0.0")
    with zipfile.ZipFile(TIME_MACHINE) as archive:
        cover = archive.read("epub/images/cover.jpg")
    source = tmp_path / "book.epub"
    item = Item("cover", "cover.jpg", "image/jpeg", "cover-image", cover, False)
    source.write_bytes(make_epub("<p>A short book.</p><p>It has two lines.</p>", items=[item]))
    settings = JobSettings(output_folder=tmp_path / "out")
    run_audio_job(source, settings, tmp_path / "work", voice=FakeVoice().source())
    assert (tmp_path / "work" / "cover.jpg").read_bytes() == cover
    assert [c["fingerprint"] for c in record_data(tmp_path)["chapters"]] == [
        "9d10766f63f3b19ad683fe66d5b70734c52589e52d0c393ed3fbd0cfd845fc3e"
    ]
