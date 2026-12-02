"""The made-with record read through one typed view (#1526): the raw data stays what is
hashed and written back, and every answer is the one the readers it replaced gave. And the
whole-book judgement over plain values (#1527), each refusal in today's words."""

from __future__ import annotations

import copy
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from audio_fakes import FakeVoice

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
from sci2audio.app.reuse import BookVerdict, MadeWith, WholeBook, judge_whole_book, reading_order
from sci2audio.output import BookInfo, OutputSettings
from sci2audio.textprep import Category

EARLIER_VERSION = (
    "the chapters made so far were made by an earlier version of sci2audio, which did not "
    "keep their settings; choose to replace them"
)
UNREADABLE_SETTINGS = (
    "the settings the chapters made so far were made with cannot be read; choose to replace them"
)
# what the chapters of a job with the default settings and the fake voice are made with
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


def test_a_runs_made_with_record_keeps_the_version_of_its_own_voice() -> None:
    voice = replace(FakeVoice().source(), versions={"af_heart": "fake-1-heart"})
    run = MadeWith.for_run(JobSettings(), voice, "af_heart", JOB_OUTPUT, book())
    assert run.raw is not None
    assert run.raw["voice"] == ["fake", "fake-1-heart", "af_heart"]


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
    raw = made(
        lambda data: data["settings"].update(
            speed=1.2, voice="af_heart", plugins=False, letter_pace="slower"
        )
    )
    kept, output = MadeWith(raw).kept_settings(ASKED)
    assert kept == JobSettings(
        language="",
        switched_off=frozenset({Category.FOOTNOTE_TEXTS}),
        chapters=ASKED.chapters,
        voice="af_heart",
        speed=1.2,
        letter_pace="slower",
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
    assert kept_settings_or_own(tmp_path, ASKED) == replace(
        ASKED, voice="", switched_off=frozenset({Category.FOOTNOTE_TEXTS})
    )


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
    # the whole message, not a part of it: the book builder words its own refusal
    with pytest.raises(ValueError, match=r"^the book details cannot be read$"):
        MadeWith(made(change)).book_details()
    with pytest.raises(ValueError, match=r"^a version 1 record keeps no book details$"):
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
    with pytest.raises(OutputExistsError) as raised:
        MadeWith(None).changes(MadeWith(made()))
    assert (type(raised.value), str(raised.value)) == (OutputExistsError, EARLIER_VERSION)
    with pytest.raises(OutputExistsError) as raised:
        MadeWith(made()).settings_changed(MadeWith(None))
    assert (type(raised.value), str(raised.value)) == (OutputExistsError, EARLIER_VERSION)


def test_a_view_is_compared_and_hashed_as_itself_not_by_its_data() -> None:
    # it holds the record's own dictionary, which can change under it
    view, same_data = MadeWith(made()), MadeWith(made())
    assert view == view
    assert view != same_data
    assert len({view, view, same_data}) == 2


def test_the_output_settings_kept_are_the_records_not_the_jobs() -> None:
    raw = made(lambda data: data["output"].update(subtitles=True, chapter_pause=3.0))
    kept, output = MadeWith(raw).kept_settings(ASKED)
    assert kept.subtitles is True
    assert output == replace(OutputSettings(m4b=False), subtitles=True, chapter_pause=3.0)


# ---- the whole book: what a run does with the earlier work of its book (#1527) ------------

TITLES = ("Alpha", "Beta", "Gamma")
THIS_RUN = MadeWith(made())
OTHER_RUN = MadeWith(made(lambda data: data["settings"].update(speed=1.2)))
NEWER_VOICE = MadeWith(made(lambda data: data.update(voice=["fake", "fake-2", "af_heart"])))
READALONG = RecordedFile("book.readalong.json", 9, SHA)


def files_of(index: int) -> tuple[RecordedFile, ...]:
    return (RecordedFile(f"book - {index + 1:02} {TITLES[index]}.mp3", 9, SHA),)


def earlier(
    made_chapters: tuple[int, ...],
    *,
    complete: bool = True,
    order: str = "book",
    planned: tuple[int, ...] | None = None,
    raw: dict[str, Any] | None = MADE,
    fileless: tuple[int, ...] = (),
) -> ChapterRecord:
    """A record of the chapters `made_chapters` (one MP3 each) and `fileless` (no file of
    their own, as in an audiobook of an M4B alone); version 1 for `raw=None`."""
    chapters = [PlayableChapter(i, TITLES[i], i + 1, "f" * 64, files_of(i)) for i in made_chapters]
    chapters += [PlayableChapter(i, TITLES[i], i + 1, "f" * 64) for i in fileless]
    return ChapterRecord(
        complete,
        MADE_SHA256,
        made_chapters + fileless if planned is None else planned,
        tuple(chapters),
        book=(READALONG,),
        order=order,
        made=copy.deepcopy(raw),
    )


def own_files(record: ChapterRecord) -> set[str]:
    return {f.name for f in (*record.book, *(f for c in record.chapters for f in c.files))}


def judge(
    record: ChapterRecord | None,
    chosen: tuple[int, ...],
    *,
    run: MadeWith = THIS_RUN,
    this_book: bool = True,
    owned: set[str] | None = None,
    overwrite: bool = False,
    keep: bool = False,
    whole: bool = False,
) -> WholeBook:
    if owned is None:
        owned = own_files(record) if record is not None else set()
    return judge_whole_book(
        record,
        run,
        chosen,
        this_book=this_book,
        owned=owned,
        overwrite=overwrite,
        keep_settings=keep,
        whole=whole,
    )


# None said, not left to the default: a verdict with other chapters makes the job read those
FRESH = WholeBook(BookVerdict.FRESH, None)
REPLACE = WholeBook(BookVerdict.REPLACE, None)
FINISHED = WholeBook(BookVerdict.FINISHED, None)
RESUME = WholeBook(BookVerdict.RESUME, None)


def resume(*chapters: int) -> WholeBook:
    return WholeBook(BookVerdict.RESUME, chapters)


def add(*chapters: int) -> WholeBook:
    return WholeBook(BookVerdict.ADD, chapters)


@pytest.mark.parametrize(
    ("record", "chosen", "kwargs", "expected"),
    [
        # no record
        (None, (0, 1), {}, FRESH),
        (None, (1, 0), {"keep": True, "whole": True}, FRESH),
        (None, (0, 1), {"overwrite": True}, REPLACE),
        # another book's record: its files are any other files
        (earlier((0,)), (0, 1), {"this_book": False}, FRESH),
        (earlier((0,)), (0, 1), {"this_book": False, "run": OTHER_RUN}, FRESH),
        (earlier((0,), raw=None), (0, 1), {"this_book": False}, FRESH),
        (earlier((2, 0), order="chosen"), (0, 1), {"this_book": False}, FRESH),
        (earlier((0,)), (0, 1), {"this_book": False, "overwrite": True}, REPLACE),
        # version 1, with nothing of it still the job's own, or replaced
        (earlier((0,), raw=None), (0, 1), {"owned": set()}, FINISHED),
        (earlier((0,), raw=None, complete=False), (0, 1), {"owned": set()}, RESUME),
        (earlier((0,), raw=None), (0, 1), {"overwrite": True}, REPLACE),
        # an unfinished run under the same settings: the chapters made and the chosen ones
        (earlier((0,), complete=False), (1, 2), {}, resume(0, 1, 2)),
        (earlier((0, 2), complete=False), (1,), {}, resume(0, 1, 2)),
        (earlier((0, 1), complete=False), (0,), {}, resume(0, 1)),
        (earlier((0, 1), complete=False), (0, 1), {"keep": True}, resume(0, 1)),
        (earlier((), complete=False), (0, 1), {}, RESUME),
        # ... read in the order chosen, the same chapters again
        (earlier((2,), complete=False, order="chosen", planned=(2, 0)), (2, 0), {}, RESUME),
        # a finished audiobook with nothing to add
        (earlier((0, 1)), (0, 1), {}, FINISHED),
        (earlier((0, 1)), (1,), {}, FINISHED),
        (earlier((0, 1)), (), {}, FINISHED),
        (earlier((0, 1)), (0, 1), {"keep": True}, FINISHED),
        (earlier((2, 0), order="chosen"), (2, 0), {}, FINISHED),
        # ... and with something to add, in printed order
        (earlier((0,)), (2,), {}, add(0, 2)),
        (earlier((0, 2)), (1,), {}, add(0, 1, 2)),
        (earlier((1,)), (0, 1, 2), {"keep": True}, add(0, 1, 2)),
        # overwrite: whatever the record says
        (earlier((0,)), (0, 1), {"overwrite": True}, REPLACE),
        (earlier((0,)), (0, 1), {"overwrite": True, "run": OTHER_RUN}, REPLACE),
        (earlier((2, 0), order="chosen"), (0, 1), {"overwrite": True}, REPLACE),
        (earlier((0,), complete=False), (1,), {"overwrite": True, "keep": True}, REPLACE),
        # no file still the job's own: nothing is taken, so nothing is compared
        (earlier((0,)), (0, 1), {"owned": set()}, FINISHED),
        (earlier((0,)), (0, 1), {"owned": {"book.readalong.json"}, "run": OTHER_RUN}, FINISHED),
        (earlier((0,), complete=False), (2, 0), {"owned": set(), "run": OTHER_RUN}, RESUME),
        (earlier((2, 0), order="chosen"), (0, 1), {"owned": set()}, FINISHED),
        # a chapter counts as made only with all its files still the job's own
        (earlier((0, 1)), (0, 1), {"owned": {"book - 01 Alpha.mp3"}}, add(0, 1)),
        # an audiobook of an M4B alone: its chapters have no file of their own
        (earlier((), fileless=(0, 1)), (0, 1), {}, FINISHED),
        (earlier((), fileless=(0, 1)), (0, 1), {"run": OTHER_RUN}, FINISHED),
        # ... the finished check takes it whole, comparing it all the same
        (earlier((), fileless=(0, 1)), (0, 1), {"whole": True}, add(0, 1)),
        (earlier((), fileless=(0, 1)), (), {"whole": True}, FINISHED),
        (earlier((), fileless=(1, 0), order="chosen"), (1, 0), {"whole": True}, FINISHED),
        (earlier((), fileless=(0,), complete=False), (0,), {"whole": True}, resume(0)),
        (earlier((0, 1)), (0, 1), {"whole": True}, FINISHED),
        (earlier((0,)), (0, 1), {"whole": True}, add(0, 1)),
    ],
)
def test_the_whole_book_judgement(
    record: ChapterRecord | None,
    chosen: tuple[int, ...],
    kwargs: dict[str, Any],
    expected: WholeBook,
) -> None:
    assert judge(record, chosen, **kwargs) == expected


PRINTED_ORDER = (
    "chapters are added only to an audiobook read in printed order, and this one is read in "
    "the order chosen; choose to replace them"
)
SPEED_CHANGED = (
    "the chapters made so far were made with other settings (settings speed: 1.0, now 1.2); "
    "keep the settings they were made with, or choose to replace them all"
)
VOICE_NOT_MATCHED = (
    "the chapters made so far cannot be matched: voice: fake, fake-1, af_heart, now fake, "
    "fake-2, af_heart; choose to replace them"
)
NEWER_VOICE_OTHER_LANGUAGE = MadeWith(
    made(lambda data: data.update(voice=["fake", "fake-2", "af_heart"], book=["book", [], "de"]))
)
TWO_NOT_MATCHED = (
    "the chapters made so far cannot be matched: book: book, none, en, now book, none, de; "
    "voice: fake, fake-1, af_heart, now fake, fake-2, af_heart; choose to replace them"
)


@pytest.mark.parametrize(
    ("record", "chosen", "kwargs", "expected"),
    [
        # version 1, with a chapter still the job's own
        (earlier((0,), raw=None), (0, 1), {}, (OutputExistsError, EARLIER_VERSION)),
        (earlier((0,), raw=None), (0, 1), {"keep": True}, (OutputExistsError, EARLIER_VERSION)),
        (
            earlier((0,), raw=None, complete=False),
            (0,),
            {},
            (OutputExistsError, EARLIER_VERSION),
        ),
        (
            earlier((), raw=None, fileless=(0,)),
            (0,),
            {"whole": True},
            (OutputExistsError, EARLIER_VERSION),
        ),
        # other settings, not kept and kept
        (earlier((0,)), (0, 1), {"run": OTHER_RUN}, (SettingsChangedError, SPEED_CHANGED)),
        (
            earlier((0,), complete=False),
            (0,),
            {"run": OTHER_RUN},
            (SettingsChangedError, SPEED_CHANGED),
        ),
        (
            earlier((0,)),
            (0, 1),
            {"run": NEWER_VOICE, "keep": True},
            (OutputExistsError, VOICE_NOT_MATCHED),
        ),
        (
            earlier((0,)),
            (0, 1),
            {"run": NEWER_VOICE_OTHER_LANGUAGE, "keep": True},
            (OutputExistsError, TWO_NOT_MATCHED),
        ),
        (
            earlier((), fileless=(0, 1)),
            (0, 1),
            {"run": OTHER_RUN, "whole": True},
            (SettingsChangedError, SPEED_CHANGED),
        ),
        # settings are compared before the order
        (
            earlier((2, 0), order="chosen"),
            (0, 2),
            {"run": OTHER_RUN},
            (SettingsChangedError, SPEED_CHANGED),
        ),
        # read in the order chosen, on either side
        (earlier((2, 0), order="chosen"), (0, 2), {}, (OutputExistsError, PRINTED_ORDER)),
        (earlier((2, 0), order="chosen"), (2, 0, 1), {}, (OutputExistsError, PRINTED_ORDER)),
        (earlier((2, 0), order="chosen"), (2,), {}, (OutputExistsError, PRINTED_ORDER)),
        (earlier((0,)), (2, 0), {}, (OutputExistsError, PRINTED_ORDER)),
        (earlier((0, 2)), (2, 0), {"keep": True}, (OutputExistsError, PRINTED_ORDER)),
        (
            earlier((2,), complete=False, order="chosen", planned=(2, 0)),
            (2,),
            {},
            (OutputExistsError, PRINTED_ORDER),
        ),
        (
            earlier((), fileless=(1, 0), order="chosen"),
            (0, 1),
            {"whole": True},
            (OutputExistsError, PRINTED_ORDER),
        ),
    ],
)
def test_the_whole_book_judgement_refuses_in_todays_words(
    record: ChapterRecord,
    chosen: tuple[int, ...],
    kwargs: dict[str, Any],
    expected: tuple[type[Exception], str],
) -> None:
    with pytest.raises(OutputExistsError) as raised:
        judge(record, chosen, **kwargs)
    assert (type(raised.value), str(raised.value)) == expected


def test_the_settings_refusal_carries_both_made_with_records() -> None:
    record = earlier((0,))
    with pytest.raises(SettingsChangedError) as raised:
        judge(record, (0, 1), run=OTHER_RUN)
    assert raised.value.old is record.made
    assert raised.value.new is OTHER_RUN.raw
    assert raised.value.changes == ["settings speed: 1.0, now 1.2"]


@pytest.mark.parametrize(
    ("chosen", "order"),
    [((), "book"), ((1,), "book"), ((0, 2), "book"), ((2, 0), "chosen"), ((0, 2, 1), "chosen")],
)
def test_the_order_read_is_printed_unless_the_choice_says_otherwise(
    chosen: tuple[int, ...], order: str
) -> None:
    assert reading_order(chosen) == order


def test_a_chapter_counts_as_made_only_with_every_file_of_it_still_the_jobs_own() -> None:
    mp3, srt = "book - 01 Alpha.mp3", "book - 01 Alpha.srt"
    files = (RecordedFile(mp3, 9, SHA), RecordedFile(srt, 9, SHA))
    alpha = PlayableChapter(0, "Alpha", 1, "f" * 64, files)
    record = ChapterRecord(True, MADE_SHA256, (0,), (alpha,), made=made())
    assert judge(record, (0, 1), owned={mp3, srt}) == add(0, 1)
    assert judge(record, (0, 1), owned={mp3}) == FINISHED
    assert judge(record, (0, 1), owned={srt}, run=OTHER_RUN) == FINISHED
