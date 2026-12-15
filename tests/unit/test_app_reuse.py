"""The made-with record read through one typed view (#1526): the raw data stays what is
hashed and written back, and every answer is the one the readers it replaced gave. And the
judgements over plain values: the whole book (#1527), the files in a run's way and each
chapter (#1528), each refusal in today's words."""

from __future__ import annotations

import copy
import json
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from audio_fakes import FakeVoice
from hypothesis import given
from hypothesis import strategies as st

from sci2audio.app import (
    JobSettings,
    OutputExistsError,
    SettingsChangedError,
    kept_settings_or_own,
)
from sci2audio.app.audio import JOB_OUTPUT
from sci2audio.app.cost import CHEAPER_MODEL, DEFAULT_MODEL
from sci2audio.app.playable import (
    RECORD,
    ChapterRecord,
    PlayableChapter,
    RecordedFile,
    read_record,
    write_record,
)
from sci2audio.app.reuse import (
    LAST_WITHOUT,
    BookVerdict,
    ChapterJudgement,
    ChapterVerdict,
    MadeWith,
    PlannedChapter,
    WholeBook,
    judge_chapters,
    judge_existing_files,
    judge_whole_book,
    kept_files,
    reading_order,
    saved_where_missing,
)
from sci2audio.app.settings import NOT_RECORDED, SETTING_NAMES, record_form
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


def test_a_run_with_the_ai_switch_on_is_made_with_other_settings() -> None:
    voice = FakeVoice().source()

    def run(settings: JobSettings) -> MadeWith:
        return MadeWith.for_run(settings, voice, "af_heart", JOB_OUTPUT, book())

    # a model or a limit chosen while the switch is off changes nothing (#1650)
    off = run(JobSettings(ai_model=CHEAPER_MODEL, ai_limit=0.5))
    assert (off.raw, off.key) == (MADE, MADE_SHA256)
    on = run(JobSettings(ai=True))
    assert on.raw == {
        **MADE,
        "settings": {**MADE["settings"], "ai": True, "ai_model": DEFAULT_MODEL},
    }
    assert on.key != MADE_SHA256
    # the limit is how much is asked, not what the chapters are made with
    assert run(JobSettings(ai=True, ai_limit=0.5)).key == on.key
    assert run(JobSettings(ai=True, ai_model=CHEAPER_MODEL)).key not in (on.key, MADE_SHA256)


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


@pytest.mark.parametrize(
    "details", [{"title": "book"}, None, 7], ids=["a-mapping", "null", "a-number"]
)
def test_book_details_that_cannot_be_compared_refuse_as_settings_that_cannot_be_read(
    details: Any,
) -> None:
    # a mapping raised a bare KeyError or TypeError here, a null or a number TypeError (#1572)
    view = MadeWith(made(lambda data: data.update(book=details)))
    with pytest.raises(OutputExistsError) as raised:
        view.same_book(book())
    assert (type(raised.value), str(raised.value)) == (OutputExistsError, UNREADABLE_SETTINGS)


def test_book_details_of_another_shape_that_compare_still_answer_as_before() -> None:
    # a text slices as a list does: never this book, as before (#1572 refuses only what
    # raised)
    assert MadeWith(made(lambda data: data.update(book="book"))).same_book(book()) is False
    assert MadeWith(made(lambda data: data.update(book=[]))).same_book(book()) is False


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


def test_a_record_without_the_ai_fields_keeps_the_switch_off() -> None:
    asked = replace(ASKED, ai=True, ai_model=CHEAPER_MODEL, ai_limit=0.5)
    kept, _ = MadeWith(made()).kept_settings(asked)
    # the limit is the job's, like the chapters and the folder
    assert (kept.ai, kept.ai_model, kept.ai_limit) == (False, DEFAULT_MODEL, 0.5)
    loose = MadeWith(made()).kept_or_own(asked)
    assert (loose.ai, loose.ai_model, loose.ai_limit) == (False, DEFAULT_MODEL, 0.5)


def test_a_record_made_with_the_ai_switch_keeps_it_and_its_model() -> None:
    raw = made(lambda data: data["settings"].update(ai=True, ai_model=CHEAPER_MODEL))
    kept, _ = MadeWith(raw).kept_settings(ASKED)
    assert (kept.ai, kept.ai_model, kept.ai_limit) == (True, CHEAPER_MODEL, None)
    loose = MadeWith(raw).kept_or_own(ASKED)
    assert (loose.ai, loose.ai_model) == (True, CHEAPER_MODEL)


def test_a_record_naming_a_model_this_version_has_no_price_for_is_not_read() -> None:
    raw = made(lambda data: data["settings"].update(ai=True, ai_model="claude-later"))
    with pytest.raises(OutputExistsError) as raised:
        MadeWith(raw).kept_settings(ASKED)
    assert str(raised.value) == UNREADABLE_SETTINGS
    assert MadeWith(raw).kept_or_own(ASKED) == ASKED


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


def _list_bitrate(data: dict[str, Any]) -> None:
    data["output"]["mp3_bitrate"] = ["64k"]


def _pause_beyond_float(data: dict[str, Any]) -> None:
    data["output"]["chapter_pause"] = 10**400  # JSON keeps an integer of any size


def _speed_beyond_float(data: dict[str, Any]) -> None:
    data["settings"]["speed"] = 10**400


@pytest.mark.parametrize(
    "change",
    [
        lambda data: data.pop("settings"),
        lambda data: data.pop("output"),
        _list_bitrate,
        _pause_beyond_float,
        _speed_beyond_float,
    ],
    ids=["no-settings", "no-output", "list-bitrate", "pause-beyond-float", "speed-beyond-float"],
)
def test_a_record_damaged_past_the_shapes_once_caught_refuses_the_kept_settings(
    change: Any,
) -> None:
    # a whole part missing raised a bare KeyError, a list bit rate AttributeError and a
    # number past a float OverflowError, which the command line reported as bugs (#1572)
    with pytest.raises(OutputExistsError) as raised:
        MadeWith(made(change)).kept_settings(ASKED)
    assert (type(raised.value), str(raised.value)) == (OutputExistsError, UNREADABLE_SETTINGS)


# ---- the saved values for what a record lacks, only for a Regenerate (#2349) ----------------

SAVED = JobSettings(
    language="de",
    switched_off=frozenset({Category.CITATIONS}),
    chapters=(1,),
    voice="bm_george",
    speed=0.9,
    letter_pace="slowest",
    acronym_full_uses=3,
    acronym_scope="audiobook",
    footnote_hints=(("en", "Aside {number}."),),
    output_folder=Path("elsewhere"),
    ai=True,
    ai_model=CHEAPER_MODEL,
)
ALWAYS_WRITTEN = frozenset({"language", "switched_off", "voice", "speed", "letter_pace"})
SINCE_150 = frozenset(
    {
        "skipped_silently",
        "acronym_full_uses",
        "acronym_scope",
        "footnote_hints",
        "ai",
        "ai_model",
    }
)


@pytest.mark.parametrize(
    ("made_with", "running", "expected"),
    [
        ("1.5.0", "1.5.0", ALWAYS_WRITTEN),  # the running version's: a missing key is a default
        ("1.5.0", "1.6.0", ALWAYS_WRITTEN | SINCE_150),  # the last release without them
        ("1.5.0.dev3", "1.6.0", ALWAYS_WRITTEN | SINCE_150),
        ("1.4.1", "1.5.0", ALWAYS_WRITTEN | SINCE_150 | {"plugins"}),
        ("1.6.0", "1.7.0", ALWAYS_WRITTEN),  # it had them all
        ("", "1.5.0", ALWAYS_WRITTEN | SINCE_150 | {"plugins"}),  # named none: before v1.0
    ],
)
def test_a_missing_setting_takes_the_saved_value_only_where_the_version_lacked_it(
    made_with: str, running: str, expected: frozenset[str]
) -> None:
    assert saved_where_missing(made_with, running) == expected


def test_every_setting_a_record_leaves_out_at_its_default_names_its_last_release_without() -> None:
    """A setting written only when not its default, added later without a line in the table,
    would be read as its default for a book made before it."""
    recorded = set(record_form(JobSettings(ai=True))) | set(record_form(JobSettings()))
    recorded |= set(record_form(JobSettings(plugins=False, acronym_full_uses=2)))
    recorded |= set(record_form(JobSettings(acronym_scope="audiobook")))
    recorded |= set(record_form(JobSettings(skipped_silently=frozenset({Category.CODE}))))
    recorded |= set(record_form(JobSettings(footnote_hints=(("en", ""),))))
    assert recorded - {"chapters"} == ALWAYS_WRITTEN | set(LAST_WITHOUT)
    assert {name for name in SETTING_NAMES if name not in NOT_RECORDED} == recorded


def test_the_fallback_gives_the_saved_value_for_a_key_the_record_lacks() -> None:
    def older(data: dict[str, Any]) -> None:
        del data["settings"]["letter_pace"]
        data["settings"]["speed"] = 1.2

    saved = saved_where_missing("1.5.0", "1.6.0")
    kept, output = MadeWith(made(older)).kept_settings(SAVED, saved=saved)
    assert kept == replace(
        SAVED, language="", switched_off=frozenset({Category.FOOTNOTE_TEXTS}), voice="", speed=1.2
    )
    assert output == JOB_OUTPUT


def test_a_key_the_record_has_is_never_the_saved_value() -> None:
    raw = made(
        lambda data: data["settings"].update(acronym_full_uses=2, ai=True, ai_model=DEFAULT_MODEL)
    )
    kept, _ = MadeWith(raw).kept_settings(SAVED, saved=saved_where_missing("1.4.1", "1.5.0"))
    assert (kept.acronym_full_uses, kept.acronym_scope) == (2, "audiobook")
    assert (kept.ai, kept.ai_model) == (True, DEFAULT_MODEL)


def test_adding_chapters_reads_every_missing_key_as_its_fixed_default() -> None:
    """`keep_settings` (#726) passes no fallback: the chapters added are as the others."""
    kept, _ = MadeWith(made()).kept_settings(SAVED)
    assert (kept.acronym_full_uses, kept.acronym_scope) == (1, "chapter")
    assert (kept.ai, kept.ai_model, kept.plugins) == (False, DEFAULT_MODEL, True)
    with pytest.raises(OutputExistsError):
        MadeWith(made(lambda data: data["settings"].pop("speed"))).kept_settings(SAVED)


def test_the_webs_note_takes_the_acronym_settings_the_chapters_were_made_with() -> None:
    """#2436: a growing book is marked as its job reads the abbreviations. A record without
    them was made with the defaults, whatever is asked; one no job writes is not read."""
    asked = replace(ASKED, acronym_full_uses=2, acronym_scope="audiobook")
    raw = made(lambda data: data["settings"].update(acronym_full_uses=3))
    kept = MadeWith(raw).kept_or_own(asked)
    assert (kept.acronym_full_uses, kept.acronym_scope) == (3, "chapter")
    plain = MadeWith(made()).kept_or_own(asked)
    assert (plain.acronym_full_uses, plain.acronym_scope) == (1, "chapter")
    for broken in ({"acronym_full_uses": 9}, {"acronym_scope": "page"}):
        raw = made(lambda data, broken=broken: data["settings"].update(broken))
        assert MadeWith(raw).kept_or_own(asked) is asked


@pytest.mark.parametrize("part", [[], "language", None, 3])
def test_settings_of_another_shape_are_not_read_as_all_missing(part: Any) -> None:
    raw = made(lambda data: data.update(settings=part))
    with pytest.raises(OutputExistsError) as raised:
        MadeWith(raw).kept_settings(SAVED, saved=saved_where_missing("1.4.1", "1.5.0"))
    assert str(raised.value) == UNREADABLE_SETTINGS


# ---- the kinds skipped silently (#2329) ------------------------------------------------

CODE, FORMULAS = frozenset({Category.CODE}), frozenset({Category.FORMULAS})


def test_a_record_keeps_the_kinds_its_chapters_skipped_silently() -> None:
    raw = made(lambda data: data["settings"].update(skipped_silently=["code"]))
    asked = replace(ASKED, skipped_silently=FORMULAS)
    assert MadeWith(raw).kept_settings(asked)[0].skipped_silently == CODE
    assert MadeWith(raw).kept_or_own(asked).skipped_silently == CODE
    # a record without the key was made with none
    assert MadeWith(made()).kept_settings(asked)[0].skipped_silently == frozenset()
    assert MadeWith(made()).kept_or_own(asked).skipped_silently == frozenset()


def test_the_kinds_kept_replace_the_jobs_own_switches_too() -> None:
    """The job reads code as printed and the chapters skip it silently: no pair of the two."""
    raw = made(lambda data: data["settings"].update(skipped_silently=["code"], switched_off=[]))
    asked = replace(ASKED, switched_off=CODE)
    loose = MadeWith(raw).kept_or_own(asked)
    assert (loose.switched_off, loose.skipped_silently) == (frozenset(), CODE)


def test_a_book_made_before_the_setting_is_made_again_with_the_saved_kinds() -> None:
    """A kind the record switched off stays read as printed, also when it is saved as
    skipped silently since: what the record names wins (#2349)."""
    raw = made(lambda data: data["settings"].update(switched_off=["code"]))
    asked = replace(ASKED, skipped_silently=CODE | FORMULAS)
    missing = saved_where_missing("1.5.0", "1.6.0")
    kept, _ = MadeWith(raw).kept_settings(asked, saved=missing)
    assert (kept.switched_off, kept.skipped_silently) == (CODE, FORMULAS)


@pytest.mark.parametrize("broken", ["code", ["links"], ["no-such"], ["footnote-texts"], [["code"]]])
def test_a_record_naming_kinds_no_job_skips_silently_is_not_read(broken: Any) -> None:
    raw = made(lambda data: data["settings"].update(skipped_silently=broken))
    with pytest.raises(OutputExistsError) as raised:
        MadeWith(raw).kept_settings(ASKED)
    assert str(raised.value) == UNREADABLE_SETTINGS
    assert MadeWith(raw).kept_or_own(ASKED) is ASKED


def test_the_made_with_hash_moves_only_with_a_kind_skipped_silently() -> None:
    def key(settings: JobSettings) -> str:
        output = OutputSettings(m4b=False)
        return MadeWith.for_run(
            settings, FakeVoice().source(), "af_heart", output, BookInfo("book", (), "en")
        ).key

    assert key(JobSettings()) == MADE_SHA256
    assert key(JobSettings(skipped_silently=CODE)) != MADE_SHA256


# ---- the footnote hints (#2334) ----------------------------------------------------------

NOTE = (("en", "Note {number}."),)


def test_a_record_keeps_every_languages_hint_its_chapters_were_made_with() -> None:
    raw = made(lambda data: data["settings"].update(footnote_hints={"en": "", "de": "Anm."}))
    asked = replace(ASKED, footnote_hints=NOTE)
    assert MadeWith(raw).kept_settings(asked)[0].footnote_hints == (("de", "Anm."), ("en", ""))
    assert MadeWith(raw).kept_or_own(asked).footnote_hints == (("de", "Anm."), ("en", ""))
    # a record without the key was made with the languages' own words
    assert MadeWith(made()).kept_settings(asked)[0].footnote_hints == ()
    assert MadeWith(made()).kept_or_own(asked).footnote_hints == ()


def test_a_book_made_before_the_hints_is_made_again_with_the_saved_ones() -> None:
    """A Regenerate (#2344 decision 4); a book of a version with the setting keeps its own."""
    asked = replace(ASKED, footnote_hints=NOTE)
    before = saved_where_missing("1.5.0", "1.6.0")
    assert MadeWith(made()).kept_settings(asked, saved=before)[0].footnote_hints == NOTE
    since = saved_where_missing("1.6.0", "1.7.0")
    assert MadeWith(made()).kept_settings(asked, saved=since)[0].footnote_hints == ()


@pytest.mark.parametrize(
    "broken", [["en"], "Note", None, {"fr": "Note"}, {"en": 3}, {"en": "{number}"}]
)
def test_a_record_holding_hints_no_job_writes_is_not_read(broken: Any) -> None:
    raw = made(lambda data: data["settings"].update(footnote_hints=broken))
    with pytest.raises(OutputExistsError) as raised:
        MadeWith(raw).kept_settings(ASKED)
    assert str(raised.value) == UNREADABLE_SETTINGS
    assert MadeWith(raw).kept_or_own(ASKED) is ASKED


def test_the_made_with_hash_moves_only_with_a_hint_of_the_users_own() -> None:
    def key(hints: Any) -> str:
        return MadeWith.for_run(
            JobSettings(footnote_hints=hints),
            FakeVoice().source(),
            "af_heart",
            OutputSettings(m4b=False),
            BookInfo("book", (), "en"),
        ).key

    assert key({}) == key({"en": "Footnote {number}."}) == MADE_SHA256
    assert len({key({}), key(NOTE), key({"en": ""}), key({"de": "Anm."})}) == 4


@pytest.mark.parametrize(
    ("before", "now", "changes"),
    [
        (None, {"en": "Note 1"}, ['settings footnote_hints en: default, now "Note 1"']),
        ({"en": "Note 1"}, None, ['settings footnote_hints en: "Note 1", now default']),
        ({"de": "Anm."}, {"de": ""}, ['settings footnote_hints de: "Anm.", now empty']),
        (
            {"de": "Anm.", "en": ""},
            {"en": "Note"},
            [
                'settings footnote_hints de: "Anm.", now default',
                'settings footnote_hints en: empty, now "Note"',
            ],
        ),
        ({"de": "Anm."}, {"de": "Anm."}, []),
        # a damaged record is still compared
        (["en"], {"en": "Note"}, ["settings footnote_hints: en, now {'en': 'Note'}"]),
    ],
)
def test_the_changes_name_each_languages_hint(before: Any, now: Any, changes: list[str]) -> None:
    """An empty hint speaks none: it is never called the default."""

    def having(hints: Any) -> MadeWith:
        if hints is None:
            return MadeWith(made())
        return MadeWith(made(lambda data: data["settings"].update(footnote_hints=hints)))

    assert having(before).changes(having(now)) == changes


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
        _list_bitrate,
        _pause_beyond_float,
        lambda data: data.pop("output"),
    ],
    ids=[
        "no-book",
        "book-of-two",
        "empty-title",
        "unknown-output-field",
        "list-bitrate",
        "pause-beyond-float",
        "no-output",
    ],
)
def test_book_details_that_cannot_be_read_raise_value_error(change: Any) -> None:
    # the whole message, not a part of it: the book builder words its own refusal
    with pytest.raises(ValueError, match=r"^the book details cannot be read$"):
        MadeWith(made(change)).book_details()
    with pytest.raises(ValueError, match=r"^a version 1 record keeps no book details$"):
        MadeWith(None).book_details()


# ---- a record damaged in any way (#1572) ---------------------------------------------------

# any value JSON holds, an integer past a float's range among them
_JSON_LEAF = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(),
    st.just(10**400),
    st.floats(allow_nan=False),
    st.text(max_size=8),
)
_JSON = st.recursive(
    _JSON_LEAF,
    lambda inner: (
        st.lists(inner, max_size=3) | st.dictionaries(st.text(max_size=8), inner, max_size=3)
    ),
    max_leaves=6,
)


def _places(data: Any, path: tuple[Any, ...] = ()) -> Iterator[tuple[Any, ...]]:
    """Every place in `data`, as the keys and indices leading to it."""
    yield path
    items = (
        data.items()
        if isinstance(data, dict)
        else enumerate(data)
        if isinstance(data, list)
        else ()
    )
    for key, value in items:
        yield from _places(value, (*path, key))


@st.composite
def damaged_records(draw: st.DrawFn) -> dict[str, Any]:
    """MADE with a few places removed or given a value of another kind."""
    data = made()
    for _ in range(draw(st.integers(1, 3))):
        places = [p for p in _places(data) if p]
        if not places:
            break
        *parents, last = draw(st.sampled_from(places))
        holder = data
        for key in parents:
            holder = holder[key]
        if draw(st.booleans()):
            del holder[last]
        else:
            holder[last] = draw(_JSON)
    return data


def _answer(ask: Callable[[], Any]) -> Any:
    """What `ask` gives, or the refusal it raises; any other error fails the test."""
    try:
        return ask()
    except ValueError as error:  # OutputExistsError is not one
        return (ValueError, str(error))
    except OutputExistsError as error:
        return (type(error), str(error))


@given(damaged_records())
def test_a_damaged_record_gives_an_answer_or_one_of_the_two_refusals(raw: dict[str, Any]) -> None:
    view = MadeWith(raw)
    unreadable = (OutputExistsError, UNREADABLE_SETTINGS)
    kept = _answer(lambda: view.kept_settings(ASKED))
    assert kept == unreadable or [type(k) for k in kept] == [JobSettings, OutputSettings]
    assert type(view.kept_or_own(ASKED)) is JobSettings
    assert _answer(lambda: view.same_book(book())) in (True, False, unreadable)
    details = _answer(view.book_details)
    assert details == (ValueError, "the book details cannot be read") or [
        type(d) for d in details
    ] == [BookInfo, OutputSettings]
    # what differs is said in words, whatever the record holds
    assert isinstance(view.changes(MadeWith(made())), list)
    assert isinstance(view.settings_changed(MadeWith(made())), SettingsChangedError)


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


# ---- the files a run keeps, and those in its way (#1528) ------------------------------------

OWNED = frozenset({"book - 01 Alpha.mp3", "book.readalong.json"})
ANOTHER_BOOKS = "b" * 64  # the settings key of another book's chapters


@pytest.mark.parametrize(
    ("record", "verdict", "run", "expected"),
    [
        (None, BookVerdict.FRESH, THIS_RUN, frozenset()),
        (None, BookVerdict.REPLACE, THIS_RUN, frozenset()),
        # another book's record: its settings are never this run's
        (replace(earlier((0,)), settings=ANOTHER_BOOKS), BookVerdict.FRESH, THIS_RUN, frozenset()),
        # ... unless a hand made it so; then only a finished one's files are not kept
        (earlier((0,)), BookVerdict.FRESH, THIS_RUN, frozenset()),
        (earlier((0,), complete=False), BookVerdict.FRESH, THIS_RUN, OWNED),
        # made with other settings: nothing is the run's own, even when it replaces them all
        (earlier((0,)), BookVerdict.REPLACE, OTHER_RUN, frozenset()),
        (earlier((0,), complete=False), BookVerdict.RESUME, OTHER_RUN, frozenset()),
        (earlier((0,)), BookVerdict.FINISHED, OTHER_RUN, frozenset()),
        # an unfinished run: its files are the run's own
        (earlier((0,), complete=False), BookVerdict.RESUME, THIS_RUN, OWNED),
        (earlier((0,), complete=False), BookVerdict.REPLACE, THIS_RUN, OWNED),
        # a finished audiobook: replaced only with overwrite (D-163), or added to (#726)
        (earlier((0,)), BookVerdict.FINISHED, THIS_RUN, frozenset()),
        (earlier((0,)), BookVerdict.ADD, THIS_RUN, OWNED),
        (earlier((0,)), BookVerdict.REPLACE, THIS_RUN, OWNED),
        # version 1: its hash is compared as any other
        (earlier((0,), raw=None, complete=False), BookVerdict.RESUME, THIS_RUN, OWNED),
        (earlier((0,), raw=None), BookVerdict.FINISHED, THIS_RUN, frozenset()),
    ],
)
def test_the_files_a_run_keeps_as_its_own(
    record: ChapterRecord | None, verdict: BookVerdict, run: MadeWith, expected: frozenset[str]
) -> None:
    assert kept_files(record, run, verdict, OWNED) == expected


def test_the_files_a_run_keeps_are_only_those_still_its_own() -> None:
    record = earlier((0, 1), complete=False)
    assert kept_files(record, THIS_RUN, BookVerdict.RESUME, {"book - 01 Alpha.mp3"}) == {
        "book - 01 Alpha.mp3"
    }


TARGETS = ("book - 01 Alpha.mp3", "book - 02 Beta.mp3", "book.m4b", "book.readalong.json")


@pytest.mark.parametrize(
    ("existing", "kept"),
    [
        ((), ()),
        ((), TARGETS),
        (TARGETS, TARGETS),
        (
            ("book - 01 Alpha.mp3", "book.readalong.json"),
            ("book - 01 Alpha.mp3", "book.readalong.json"),
        ),
        (("notes.txt", "book - 03 Gamma.mp3"), ()),  # not in this run's way
    ],
    ids=["none", "none-kept", "all-kept", "some-kept", "others"],
)
def test_files_in_the_way_that_are_all_the_runs_own_refuse_nothing(
    existing: tuple[str, ...], kept: tuple[str, ...]
) -> None:
    assert judge_existing_files(TARGETS, set(existing), set(kept)) is None


@pytest.mark.parametrize(
    ("existing", "kept", "named"),
    [
        (TARGETS, (), "book - 01 Alpha.mp3, book - 02 Beta.mp3, book.m4b, book.readalong.json"),
        (
            ("book.readalong.json", "book - 02 Beta.mp3"),
            (),
            "book - 02 Beta.mp3, book.readalong.json",
        ),
        (TARGETS, ("book - 01 Alpha.mp3", "book.readalong.json"), "book - 02 Beta.mp3, book.m4b"),
        (("book.m4b",), ("book - 01 Alpha.mp3",), "book.m4b"),
    ],
    ids=["all", "in-the-runs-order", "all-but-the-kept", "one"],
)
def test_files_in_the_way_that_are_not_the_runs_own_are_refused_naming_them(
    existing: tuple[str, ...], kept: tuple[str, ...], named: str
) -> None:
    with pytest.raises(OutputExistsError) as raised:
        judge_existing_files(TARGETS, set(existing), set(kept))
    assert (type(raised.value), str(raised.value)) == (
        OutputExistsError,
        f"these files exist already: {named}; choose to replace them",
    )


# ---- each chapter: taken as it is, spoken again, or new (#1528) -----------------------------

PRINT = "f" * 64  # the fingerprint `earlier` records for every chapter
TAKEN, AGAIN, NEW = ChapterVerdict.TAKEN, ChapterVerdict.AGAIN, ChapterVerdict.NEW


def planned(*chapters: int, numbers: tuple[int, ...] | None = None) -> tuple[PlannedChapter, ...]:
    """The plan of `chapters`, each numbered as in printed order and with its one MP3."""
    numbered = numbers or tuple(i + 1 for i in chapters)
    return tuple(
        PlannedChapter(i, n, frozenset({f"book - {n:02} {TITLES[i]}.mp3"}))
        for i, n in zip(chapters, numbered, strict=True)
    )


class Lookup:
    """A fingerprint lookup over values, noting each chapter it is asked for."""

    def __init__(self, prints: dict[int, str | None] | None = None) -> None:
        self.prints = prints
        self.asked: list[int] = []

    def __call__(self, index: int) -> str | None:
        self.asked.append(index)
        return PRINT if self.prints is None else self.prints.get(index)


def each(
    record: ChapterRecord | None,
    plan: tuple[PlannedChapter, ...],
    verdict: BookVerdict,
    lookup: Lookup,
    *,
    run: MadeWith = THIS_RUN,
    owned: set[str] | None = None,
) -> list[tuple[int, ChapterVerdict]]:
    if owned is None:
        owned = own_files(record) if record is not None else set()
    judged = judge_chapters(record, run, plan, verdict, owned=owned, fingerprint=lookup)
    return [(j.index, j.verdict) for j in judged]


@pytest.mark.parametrize(
    ("record", "plan", "verdict", "kwargs", "expected", "asked"),
    [
        # no record, or another book's: every chapter is new and nothing is timed
        (None, planned(0, 1), BookVerdict.FRESH, {}, [(0, NEW), (1, NEW)], []),
        (None, planned(0, 1), BookVerdict.REPLACE, {}, [(0, NEW), (1, NEW)], []),
        # replacing, the record is not asked whose it is: another book's chapter at the same
        # index is spoken again, never taken
        (
            replace(earlier((0,)), settings=ANOTHER_BOOKS),
            planned(0, 1),
            BookVerdict.REPLACE,
            {},
            [(0, AGAIN), (1, NEW)],
            [],
        ),
        (
            replace(earlier((0,)), settings=ANOTHER_BOOKS),
            planned(0, 1),
            BookVerdict.FRESH,
            {},
            [(0, NEW), (1, NEW)],
            [],
        ),
        # an unfinished run under the same settings: the chapter made is taken, the rest new
        (
            earlier((0,), complete=False),
            planned(0, 1),
            BookVerdict.RESUME,
            {},
            [(0, TAKEN), (1, NEW)],
            [0],
        ),
        (
            earlier((0, 1), complete=False),
            planned(0, 1),
            BookVerdict.RESUME,
            {},
            [(0, TAKEN), (1, TAKEN)],
            [0, 1],
        ),
        # adding to a finished audiobook: the chapters made are taken, the added ones new
        (earlier((0,)), planned(0, 2), BookVerdict.ADD, {}, [(0, TAKEN), (2, NEW)], [0]),
        (
            earlier((0, 2)),
            planned(0, 1, 2),
            BookVerdict.ADD,
            {},
            [(0, TAKEN), (1, NEW), (2, TAKEN)],
            [0, 2],
        ),
        # replaced, under the same settings: a chapter that is still the same is taken (#723)
        (earlier((0, 1)), planned(0, 1), BookVerdict.REPLACE, {}, [(0, TAKEN), (1, TAKEN)], [0, 1]),
        # ... under other settings: none is taken, and none is timed
        (
            earlier((0, 1)),
            planned(0, 1),
            BookVerdict.REPLACE,
            {"run": OTHER_RUN},
            [(0, AGAIN), (1, AGAIN)],
            [],
        ),
        # a finished audiobook as the finished check asks it, every file still the job's own
        (
            earlier((0, 1)),
            planned(0, 1),
            BookVerdict.FINISHED,
            {},
            [(0, TAKEN), (1, TAKEN)],
            [0, 1],
        ),
        # a file no longer the job's own
        (
            earlier((0, 1), complete=False),
            planned(0, 1),
            BookVerdict.RESUME,
            {"owned": {"book - 02 Beta.mp3"}},
            [(0, AGAIN), (1, TAKEN)],
            [1],
        ),
        (
            earlier((0,)),
            planned(0, 1),
            BookVerdict.REPLACE,
            {"owned": set()},
            [(0, AGAIN), (1, NEW)],
            [],
        ),
        # a chunk missing from the cache: the lookup gives nothing
        (
            earlier((0, 1), complete=False),
            planned(0, 1),
            BookVerdict.RESUME,
            {"prints": {0: PRINT, 1: None}},
            [(0, TAKEN), (1, AGAIN)],
            [0, 1],
        ),
        # another fingerprint: the text, a plugin or the cover changed
        (
            earlier((0, 1), complete=False),
            planned(0, 1),
            BookVerdict.RESUME,
            {"prints": {0: "e" * 64, 1: PRINT}},
            [(0, AGAIN), (1, TAKEN)],
            [0, 1],
        ),
        # a chapter renumbered: its files and fingerprint are another chapter's
        (
            earlier((0, 2), complete=False),
            planned(0, 2, numbers=(1, 2)),
            BookVerdict.RESUME,
            {},
            [(0, TAKEN), (2, AGAIN)],
            [0],
        ),
        # ... even with no file of its own to tell, as in an audiobook of an M4B alone
        (
            earlier((), fileless=(0,), complete=False),
            (PlannedChapter(0, 2, frozenset()),),
            BookVerdict.RESUME,
            {},
            [(0, AGAIN)],
            [],
        ),
        # a chapter with other files
        (
            earlier((0,), complete=False),
            (PlannedChapter(0, 1, frozenset({"book - 01 Alpha.mp3", "book - 01 Alpha.srt"})),),
            BookVerdict.RESUME,
            {},
            [(0, AGAIN)],
            [],
        ),
        (
            earlier((0,), complete=False),
            (PlannedChapter(0, 1, frozenset()),),
            BookVerdict.RESUME,
            {},
            [(0, AGAIN)],
            [],
        ),
        # a version 1 run resumed: its record notes no chapter, only files pending
        (
            earlier((), raw=None, complete=False),
            planned(0, 1),
            BookVerdict.RESUME,
            {},
            [(0, NEW), (1, NEW)],
            [],
        ),
        # an audiobook of an M4B alone: a chapter without files of its own is compared all the
        # same, whatever is the job's own
        (
            earlier((), fileless=(0, 1)),
            (PlannedChapter(0, 1, frozenset()), PlannedChapter(1, 2, frozenset())),
            BookVerdict.FINISHED,
            {"owned": set()},
            [(0, TAKEN), (1, TAKEN)],
            [0, 1],
        ),
    ],
)
def test_the_chapter_judgement(
    record: ChapterRecord | None,
    plan: tuple[PlannedChapter, ...],
    verdict: BookVerdict,
    kwargs: dict[str, Any],
    expected: list[tuple[int, ChapterVerdict]],
    asked: list[int],
) -> None:
    options = {k: v for k, v in kwargs.items() if k != "prints"}
    lookup = Lookup(kwargs.get("prints"))
    assert each(record, plan, verdict, lookup, **options) == expected
    assert lookup.asked == asked


@pytest.mark.parametrize(
    ("record", "chosen", "kwargs", "expected", "asked"),
    [
        # a finished audiobook without overwrite: its files are not the job's to keep (D-163)
        (earlier((0, 1)), (0, 1), {}, [(0, AGAIN), (1, AGAIN)], []),
        # ... with overwrite, the chapters still the same are taken (#723)
        (earlier((0, 1)), (0, 1), {"overwrite": True}, [(0, TAKEN), (1, TAKEN)], [0, 1]),
        # ... adding to it
        (earlier((0,)), (0, 2), {}, [(0, TAKEN), (2, NEW)], [0]),
        # an unfinished run
        (earlier((0,), complete=False), (0, 1), {}, [(0, TAKEN), (1, NEW)], [0]),
        # nothing of a finished audiobook still the job's own: nothing compared, nothing taken
        (earlier((0, 1)), (0, 1), {"owned": set()}, [(0, AGAIN), (1, AGAIN)], []),
        # another book's
        (
            replace(earlier((0,)), settings=ANOTHER_BOOKS),
            (0, 1),
            {"this_book": False},
            [(0, NEW), (1, NEW)],
            [],
        ),
        # ... replaced: overwrite answers before the record is asked whose it is
        (
            replace(earlier((0,)), settings=ANOTHER_BOOKS),
            (0, 1),
            {"this_book": False, "overwrite": True},
            [(0, AGAIN), (1, NEW)],
            [],
        ),
    ],
)
def test_each_chapter_as_the_audio_job_asks_after_the_whole_book(
    record: ChapterRecord,
    chosen: tuple[int, ...],
    kwargs: dict[str, Any],
    expected: list[tuple[int, ChapterVerdict]],
    asked: list[int],
) -> None:
    owned = kwargs.get("owned", own_files(record))
    options = {k: v for k, v in kwargs.items() if k != "owned"}
    whole = judge(record, chosen, owned=owned, **options)
    plan = planned(*(whole.chapters or chosen))
    kept = kept_files(record, THIS_RUN, whole.verdict, owned)
    lookup = Lookup()
    judged = judge_chapters(record, THIS_RUN, plan, whole.verdict, owned=kept, fingerprint=lookup)
    assert [(j.index, j.verdict) for j in judged] == expected
    assert lookup.asked == asked


def test_a_chapter_taken_as_it_is_carries_its_recorded_entry() -> None:
    record = earlier((0, 1), complete=False)
    judged = list(
        judge_chapters(
            record,
            THIS_RUN,
            planned(0, 1),
            BookVerdict.RESUME,
            owned=own_files(record),
            fingerprint=Lookup({1: PRINT}),
        )
    )
    assert judged == [
        ChapterJudgement(0, AGAIN),
        ChapterJudgement(1, TAKEN, record.chapters[1]),
    ]


@pytest.mark.parametrize("stale_last", [True, False], ids=["stale-entry-last", "stale-entry-first"])
def test_a_chapter_recorded_twice_is_taken_on_the_entry_that_matches_and_timed_once(
    stale_last: bool,
) -> None:
    record = earlier((0,), complete=False)
    alpha = record.chapters[0]
    stale = replace(alpha, fingerprint="0" * 64)
    entries = (alpha, stale) if stale_last else (stale, alpha)
    record = replace(record, chapters=entries)
    lookup = Lookup()
    judged = list(
        judge_chapters(
            record,
            THIS_RUN,
            planned(0),
            BookVerdict.RESUME,
            owned=own_files(record),
            fingerprint=lookup,
        )
    )
    assert judged == [ChapterJudgement(0, TAKEN, alpha)]
    assert lookup.asked == [0]


def test_of_two_entries_that_match_the_later_is_taken() -> None:
    record = earlier((0,), complete=False)
    alpha = record.chapters[0]
    again = replace(alpha, spoken="c" * 64)
    record = replace(record, chapters=(alpha, again))
    judged = list(
        judge_chapters(
            record,
            THIS_RUN,
            planned(0),
            BookVerdict.RESUME,
            owned=own_files(record),
            fingerprint=Lookup(),
        )
    )
    assert judged == [ChapterJudgement(0, TAKEN, again)]


def test_the_chapters_are_judged_one_at_a_time_so_an_asker_can_stop_at_the_first() -> None:
    record = earlier((0, 1), complete=False)
    lookup = Lookup({0: None, 1: PRINT})
    judged = judge_chapters(
        record,
        THIS_RUN,
        planned(0, 1),
        BookVerdict.RESUME,
        owned=own_files(record),
        fingerprint=lookup,
    )
    assert lookup.asked == []
    assert next(judged) == ChapterJudgement(0, AGAIN)
    assert lookup.asked == [0]
