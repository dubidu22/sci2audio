"""The made-with record read through one typed view (#1526): the raw data stays what is
hashed and written back, and every answer is the one the readers it replaced gave."""

from __future__ import annotations

import copy
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from audio_fakes import FakeVoice
from test_app_refusals import EARLIER_VERSION, MADE, MADE_SHA256, UNREADABLE_SETTINGS

from sci2audio.app import (
    JobSettings,
    OutputExistsError,
    SettingsChangedError,
    kept_settings_or_own,
)
from sci2audio.app.audio import JOB_OUTPUT
from sci2audio.app.playable import (
    RECORD,
    ChapterRecord,
    PlayableChapter,
    RecordedFile,
    read_record,
    write_record,
)
from sci2audio.app.reuse import MadeWith
from sci2audio.output import BookInfo, OutputSettings
from sci2audio.textprep import Category

SHA = "a" * 64
CHAPTER = PlayableChapter(0, "Alpha", 1, "f" * 64, (RecordedFile("book - 01 Alpha.mp3", 9, SHA),))
ASKED = JobSettings(chapters=(1,), output_folder=Path("elsewhere"), speed=0.9, voice="bm_george")


def made(change: Any = None) -> dict[str, Any]:
    data = copy.deepcopy(MADE)
    if change is not None:
        change(data)
    return data


def record(raw: dict[str, Any] | None) -> ChapterRecord:
    return ChapterRecord(True, MADE_SHA256, (0,), (CHAPTER,), made=raw)


# ---- the raw data is the source of truth -------------------------------------------------


def test_a_version_2_record_read_through_the_view_and_written_back_is_byte_identical(
    tmp_path: Path,
) -> None:
    # a field this version does not know stays, as it does in the hash
    raw = made(lambda data: data["settings"].update(later="kept"))
    write_record(tmp_path, record(raw))
    stored = (tmp_path / RECORD).read_bytes()
    read = read_record(tmp_path)
    assert read is not None
    view = MadeWith.of(read)
    assert view.raw is read.made
    write_record(tmp_path, replace(read, made=view.raw))
    assert (tmp_path / RECORD).read_bytes() == stored


def test_a_version_1_record_read_through_the_view_is_written_back_as_before(
    tmp_path: Path,
) -> None:
    file = {"name": "book - 01 Alpha.mp3", "bytes": 9, "sha256": SHA}
    chapter = {"index": 0, "title": "Alpha", "number": 1, "fingerprint": "f" * 64}
    stored = {
        "format": "sci2audio-chapters",
        "version": 1,
        "complete": True,
        "settings": MADE_SHA256,
        "planned": [0],
        "chapters": [{**chapter, "files": [file]}],
        "book": [],
        "pending": [],
    }
    (tmp_path / RECORD).write_text(json.dumps(stored), encoding="utf-8")
    read = read_record(tmp_path)
    assert read is not None
    view = MadeWith.of(read)
    assert view.raw is None
    assert not view.known
    write_record(tmp_path, replace(read, made=view.raw))
    expected = {
        **{k: v for k, v in stored.items() if k != "chapters"},
        "version": 2,
        "chapters": [{**chapter, "files": [file], "spoken": ""}],
        "order": "book",
        "made": None,
        "built": [],
    }
    order = ["format", "version", "complete", "settings", "planned", "chapters", "book"]
    order += ["pending", "order", "made", "built"]
    text = json.dumps({k: expected[k] for k in order}, ensure_ascii=False, indent=2) + "\n"
    assert (tmp_path / RECORD).read_text(encoding="utf-8") == text


def test_a_runs_made_with_record_is_what_its_chapters_record_keeps() -> None:
    voice = FakeVoice().source()
    run = MadeWith.for_run(JobSettings(chapters=(0, 2)), voice, "af_heart", JOB_OUTPUT, book())
    assert run.raw == MADE
    assert run.key == MADE_SHA256


def book(title: str = "book", authors: tuple[str, ...] = ()) -> BookInfo:
    return BookInfo(title, authors)


# ---- the same book ----------------------------------------------------------------------


def test_the_same_book_is_its_title_and_authors() -> None:
    view = MadeWith(made(lambda data: data.update(book=["Book", ["A", "B"], "de"])))
    assert view.same_book(book("Book", ("A", "B")))
    assert not view.same_book(book("Book", ("A",)))
    assert not view.same_book(book("Other", ("A", "B")))
    assert MadeWith(made(lambda data: data.pop("book"))).same_book(book()) is False


def test_a_version_1_record_does_not_say_which_book_it_is() -> None:
    assert MadeWith(None).same_book(book()) is None


# ---- the kept settings, refusing ----------------------------------------------------------


def test_the_kept_settings_are_those_the_chapters_were_made_with() -> None:
    raw = made(lambda data: data["settings"].update(speed=1.2, voice="af_heart", plugins=False))
    kept, output = MadeWith(raw).kept_settings(ASKED)
    assert kept == JobSettings(
        language="",
        switched_off=frozenset({Category.FOOTNOTE_TEXTS}),
        chapters=ASKED.chapters,
        voice="af_heart",
        speed=1.2,
        plugins=False,
        output_folder=ASKED.output_folder,
    )
    assert output == JOB_OUTPUT


def test_a_record_without_the_plugins_field_keeps_them_on() -> None:
    kept, _ = MadeWith(made()).kept_settings(replace(ASKED, plugins=False))
    assert kept.plugins is True
    assert MadeWith(made()).kept_or_own(replace(ASKED, plugins=False)).plugins is True


def test_a_version_1_record_refuses_the_kept_settings_as_made_by_an_earlier_version() -> None:
    with pytest.raises(OutputExistsError) as raised:
        MadeWith(None).kept_settings(ASKED)
    assert (type(raised.value), str(raised.value)) == (OutputExistsError, EARLIER_VERSION)


def _bogus_output(data: dict[str, Any]) -> None:
    data["output"]["bogus"] = 1


def _output_not_a_mapping(data: dict[str, Any]) -> None:
    data["output"] = ["subtitles"]


@pytest.mark.parametrize(
    "change", [_bogus_output, _output_not_a_mapping], ids=["unknown-field", "not-a-mapping"]
)
def test_an_unreadable_output_part_refuses_the_kept_settings_and_not_the_loose_ones(
    change: Any,
) -> None:
    raw = made(change)
    with pytest.raises(OutputExistsError) as raised:
        MadeWith(raw).kept_settings(ASKED)
    assert (type(raised.value), str(raised.value)) == (OutputExistsError, UNREADABLE_SETTINGS)
    # the loose form reads no output part: the job's settings with the four it gives
    loose = MadeWith(raw).kept_or_own(ASKED)
    assert loose == replace(ASKED, voice="", switched_off=frozenset({Category.FOOTNOTE_TEXTS}))


@pytest.mark.parametrize("part", ["settings", "output"])
def test_a_record_missing_a_whole_part_raises_a_key_error_as_it_always_did(part: str) -> None:
    with pytest.raises(KeyError):
        MadeWith(made(lambda data: data.pop(part))).kept_settings(ASKED)


# ---- the kept settings, never refusing --------------------------------------------------


def test_the_loose_form_gives_the_four_fields_the_web_needs_and_nothing_else() -> None:
    raw = made(
        lambda data: data["settings"].update(
            language="de", voice="af_heart", switched_off=[], speed=1.5, plugins=False
        )
    )
    assert MadeWith(raw).kept_or_own(ASKED) == replace(
        ASKED, language="de", voice="af_heart", switched_off=frozenset(), plugins=False
    )


@pytest.mark.parametrize(
    "change",
    [
        lambda data: data.pop("settings"),
        lambda data: data["settings"].pop("voice"),
        lambda data: data["settings"].update(switched_off=["no-such-category"]),
        lambda data: data["settings"].update(language="not a tag"),
        lambda data: data.update(settings=["language"]),
    ],
    ids=["no-settings", "no-voice", "unknown-category", "bad-language", "not-a-mapping"],
)
def test_the_loose_form_gives_the_jobs_own_settings_when_the_record_cannot(change: Any) -> None:
    assert MadeWith(made(change)).kept_or_own(ASKED) is ASKED


def test_the_loose_form_reads_past_what_the_refusing_one_needs() -> None:
    raw = made(lambda data: data["settings"].pop("speed"))
    with pytest.raises(OutputExistsError):
        MadeWith(raw).kept_settings(ASKED)
    assert MadeWith(raw).kept_or_own(ASKED) == replace(
        ASKED, voice="", switched_off=frozenset({Category.FOOTNOTE_TEXTS})
    )


def test_a_version_1_record_gives_the_jobs_own_settings_in_the_loose_form() -> None:
    assert MadeWith(None).kept_or_own(ASKED) is ASKED


def test_the_loose_kept_settings_of_a_working_folder(tmp_path: Path) -> None:
    assert kept_settings_or_own(tmp_path, ASKED) is ASKED  # no record
    write_record(tmp_path, replace(record(made()), chapters=()))
    assert kept_settings_or_own(tmp_path, ASKED) is ASKED  # no chapter made
    write_record(tmp_path, record(None))
    assert kept_settings_or_own(tmp_path, ASKED) is ASKED  # version 1: never refuses
    write_record(tmp_path, record(made(_bogus_output)))
    assert kept_settings_or_own(tmp_path, ASKED).voice == ""


# ---- the book builder -------------------------------------------------------------------


def test_the_book_details_are_those_the_chapters_were_made_with() -> None:
    raw = made(lambda data: data.update(book=["Book", ["A"], "de"]))
    assert MadeWith(raw).book_details() == (BookInfo("Book", ("A",), "de"), JOB_OUTPUT)


@pytest.mark.parametrize(
    "change",
    [
        lambda data: data.pop("book"),
        lambda data: data.update(book=["book", []]),
        lambda data: data["book"].__setitem__(0, " "),
        _bogus_output,
    ],
    ids=["no-book", "book-of-two", "empty-title", "unknown-output-field"],
)
def test_book_details_that_cannot_be_read_raise_value_error(change: Any) -> None:
    with pytest.raises(ValueError, match="cannot be read"):
        MadeWith(made(change)).book_details()
    with pytest.raises(ValueError, match="version 1"):
        MadeWith(None).book_details()


# ---- what differs -----------------------------------------------------------------------


def test_the_settings_changed_error_carries_both_raw_records() -> None:
    old = MadeWith(made())
    new = MadeWith(made(lambda data: data["settings"].update(speed=1.2)))
    error = old.settings_changed(new)
    assert type(error) is SettingsChangedError
    assert error.old is old.raw
    assert error.new is new.raw
    assert error.changes == ["settings speed: 1.0, now 1.2"] == old.changes(new)
    assert str(error) == (
        "the chapters made so far were made with other settings (settings speed: 1.0, now "
        "1.2); keep the settings they were made with, or choose to replace them all"
    )


def test_what_differs_from_a_version_1_record_cannot_be_said() -> None:
    with pytest.raises(OutputExistsError, match="earlier version"):
        MadeWith(None).changes(MadeWith(made()))


def test_the_output_settings_kept_are_the_records_not_the_jobs() -> None:
    raw = made(lambda data: data["output"].update(subtitles=True, chapter_pause=3.0))
    kept, output = MadeWith(raw).kept_settings(ASKED)
    assert kept.subtitles is True
    assert output == replace(OutputSettings(m4b=False), subtitles=True, chapter_pause=3.0)
