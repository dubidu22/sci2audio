"""Job settings and the settings file (#70, playbook 3.4)."""

import json
import re
from dataclasses import fields, replace
from pathlib import Path

import pytest

from sci2audio.app import (
    EVERY_CHAPTER,
    JobSettings,
    board_form,
    default_config_file,
    job_settings,
    load_settings,
    record_form,
    save_settings,
    saved_form,
)
from sci2audio.app import config as config_module
from sci2audio.app.cost import CHEAPER_MODEL, DEFAULT_MODEL, MODEL_NAMES, PRICES
from sci2audio.app.settings import chapters_data
from sci2audio.textprep import DEFAULT_SWITCHED_OFF, Category


def test_the_defaults() -> None:
    settings = JobSettings()
    assert settings.language == ""
    assert settings.switched_off == DEFAULT_SWITCHED_OFF == {Category.FOOTNOTE_TEXTS}  # D-142
    assert settings.chapters is None
    assert (settings.voice, settings.speed, settings.output_folder) == ("", 1.0, None)
    assert (settings.letter_pace, settings.letter_speed) == ("normal", 1.0)  # as before #295


@pytest.mark.parametrize(
    ("pace", "letter_speed"), [("normal", 1.0), ("slower", 0.7), ("slowest", 0.5)]
)
def test_each_letter_pace_gives_its_letter_speed(pace: str, letter_speed: float) -> None:
    """#295 (D-554): the paces measured in the issue."""
    assert JobSettings(letter_pace=pace).letter_speed == letter_speed


def test_values_are_normalised() -> None:
    settings = JobSettings(
        switched_off=[Category.CITATIONS],  # type: ignore[arg-type]
        chapters=[2, 0, 2],  # type: ignore[arg-type]
        speed=2,
        output_folder="out",  # type: ignore[arg-type]
    )
    assert settings.switched_off == frozenset({Category.CITATIONS})
    assert settings.chapters == (2, 0)  # the person's order, each chapter once (#119)
    assert settings.speed == 2.0
    assert isinstance(settings.speed, float)
    assert settings.output_folder == Path("out")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("language", "English"),
        ("language", "en_GB"),
        ("switched_off", frozenset({"citations"})),
        ("chapters", frozenset({-1})),
        ("chapters", frozenset({True})),
        ("speed", 0.4),
        ("speed", 2.5),
        ("speed", float("nan")),
        ("speed", True),
        ("speed", "1"),
        ("voice", 3),
        ("letter_pace", "fast"),
        ("letter_pace", ""),
        ("letter_pace", 0.7),
        ("letter_pace", None),
        ("subtitles", 1),
        ("subtitles", "yes"),
        ("subtitles", None),
        ("plugins", "no"),
        ("plugins", 0),
        ("ai", 1),
        ("ai", "yes"),
        ("ai", None),
        ("ai_model", "gpt"),
        ("ai_model", ""),
        ("ai_model", None),
        ("ai_model", ["claude-opus-5-5"]),
        ("ai_limit", -1),
        ("ai_limit", -0.01),
        ("ai_limit", float("nan")),
        ("ai_limit", float("inf")),
        ("ai_limit", True),
        ("ai_limit", "1"),
        ("ai_limit", "Proposed"),
    ],
)
def test_bad_values_are_refused(field: str, value: object) -> None:
    with pytest.raises(ValueError, match=field.split("_")[0]):
        JobSettings(**{field: value})  # type: ignore[arg-type]


@pytest.mark.parametrize("language", ["en", "en-GB", "de", "pt-BR", "zh-Hant-TW"])
def test_language_tags_are_accepted(language: str) -> None:
    assert JobSettings(language=language).language == language


def test_the_file_keeps_every_setting_but_the_chosen_chapters(tmp_path: Path) -> None:
    # the plugin switch belongs to one job, like the chapters (#667), the limit too (#1650)
    kept = {f.name for f in fields(JobSettings)} - {"chapters", "plugins", "ai_limit"}
    assert set(config_module.KEPT) == kept
    settings = JobSettings(
        language="en-GB",
        switched_off=frozenset({Category.CITATIONS, Category.LINKS}),
        chapters=frozenset({1}),
        voice="af_heart",
        speed=1.25,
        letter_pace="slowest",
        subtitles=True,
        output_folder=tmp_path / "Hörbücher",
    )
    file = tmp_path / "config" / "settings.json"
    save_settings(settings, file)
    loaded, warnings = load_settings(file)
    assert warnings == []
    assert loaded == JobSettings(
        language="en-GB",
        switched_off=frozenset({Category.CITATIONS, Category.LINKS}),
        voice="af_heart",
        speed=1.25,
        letter_pace="slowest",
        subtitles=True,
        output_folder=tmp_path / "Hörbücher",
    )
    data = json.loads(file.read_text(encoding="utf-8"))
    assert data["letter_pace"] == "slowest"
    assert data["subtitles"] is True
    assert data["version"] == 1
    assert "chapters" not in data
    assert data["switched_off"] == ["citations", "links"]


def test_a_missing_file_gives_the_defaults_without_a_warning(tmp_path: Path) -> None:
    assert load_settings(tmp_path / "none.json") == (JobSettings(), [])


def test_a_file_from_before_subtitles_reads_them_as_off(tmp_path: Path) -> None:
    file = tmp_path / "settings.json"
    file.write_text('{"version": 1, "voice": "af_heart"}', encoding="utf-8")
    assert load_settings(file) == (JobSettings(voice="af_heart"), [])
    file.write_text('{"version": 1, "subtitles": "on"}', encoding="utf-8")
    settings, warnings = load_settings(file)
    assert settings.subtitles is False
    assert warnings == ["setting 'subtitles' ignored: expected true or false, got 'on'"]


def test_a_file_without_the_switches_starts_from_the_default_ones(tmp_path: Path) -> None:
    file = tmp_path / "settings.json"
    file.write_text('{"version": 1, "voice": "af_heart"}', encoding="utf-8")
    settings, warnings = load_settings(file)
    assert (settings.switched_off, warnings) == (DEFAULT_SWITCHED_OFF, [])  # D-142
    file.write_text('{"version": 1, "switched_off": []}', encoding="utf-8")
    assert load_settings(file)[0].switched_off == frozenset()  # every category on, as chosen


def test_a_file_from_before_the_acronyms_reads_them_on(tmp_path: Path) -> None:
    """A file written before the category existed (#1701) names what was off then: the new
    category is on, as by default."""
    file = tmp_path / "settings.json"
    file.write_text('{"version": 1, "switched_off": ["references", "code"]}', encoding="utf-8")
    settings, warnings = load_settings(file)
    assert (settings.switched_off, warnings) == ({Category.REFERENCES, Category.CODE}, [])
    assert Category.ACRONYMS not in DEFAULT_SWITCHED_OFF


@pytest.mark.parametrize(
    ("text", "warning"),
    [
        ("{not json", "damaged"),
        ("[1, 2]", "does not hold settings"),
        (b"\xff\xfe".decode("latin-1"), "damaged"),
    ],
)
def test_a_broken_file_gives_the_defaults_and_a_warning(
    tmp_path: Path, text: str, warning: str
) -> None:
    file = tmp_path / "settings.json"
    file.write_text(text, encoding="utf-8")
    settings, warnings = load_settings(file)
    assert settings == JobSettings()
    assert len(warnings) == 1
    assert warning in warnings[0]


def test_a_deeply_nested_file_gives_the_defaults_and_a_warning(tmp_path: Path) -> None:
    file = tmp_path / "settings.json"
    file.write_text("[" * 100_000 + "]" * 100_000, encoding="utf-8")
    settings, warnings = load_settings(file)
    assert settings == JobSettings()
    assert warnings == ["the settings file is damaged (nested too deeply); using the defaults"]


@pytest.mark.parametrize("version", [True, 1.0, "1", None])
def test_only_the_number_1_is_version_1(tmp_path: Path, version: object) -> None:
    file = tmp_path / "settings.json"
    file.write_text(json.dumps({"version": version, "speed": 1.5}), encoding="utf-8")
    settings, warnings = load_settings(file)
    assert settings == JobSettings(speed=1.5)
    assert warnings == [f"the settings file has version {version!r}; reading what fits"]


def test_an_unreadable_file_gives_the_defaults_and_a_warning(tmp_path: Path) -> None:
    file = tmp_path / "settings.json"
    file.write_bytes(b"\xff\xfe\x00bad")
    settings, warnings = load_settings(file)
    assert settings == JobSettings()
    assert "can't be read" in warnings[0]


def test_bad_fields_fall_back_one_by_one(tmp_path: Path) -> None:
    file = tmp_path / "settings.json"
    data = {
        "version": 1,
        "language": "en-GB",
        "switched_off": ["citations", "no-such-category"],
        "voice": 7,
        "speed": 9,
        "letter_pace": "fast",
        "output_folder": "",
        "chapters": [1, 2],
        "colour": "blue",
    }
    file.write_text(json.dumps(data), encoding="utf-8")
    settings, warnings = load_settings(file)
    assert settings == JobSettings(language="en-GB")
    assert len(warnings) == 7
    assert any("'letter_pace'" in w for w in warnings)
    assert any("'colour'" in w for w in warnings)
    assert any("'chapters'" in w for w in warnings)


@pytest.mark.parametrize("folder", ["books", "./books", "../books", "books/audio", "."])
def test_a_relative_output_folder_in_the_file_gives_the_default_and_a_warning(
    tmp_path: Path, folder: str
) -> None:
    """#1620: the file has no folder of its own to be relative to, so a relative one would
    land wherever the program was started."""
    file = tmp_path / "settings.json"
    file.write_text(json.dumps({"version": 1, "output_folder": folder}), encoding="utf-8")
    settings, warnings = load_settings(file)
    assert settings == JobSettings()
    assert warnings == [f"setting 'output_folder' ignored: expected a full path, got {folder!r}"]


def test_another_version_is_read_as_far_as_it_fits(tmp_path: Path) -> None:
    file = tmp_path / "settings.json"
    file.write_text(json.dumps({"version": 2, "speed": 1.5}), encoding="utf-8")
    settings, warnings = load_settings(file)
    assert settings == JobSettings(speed=1.5)
    assert warnings == ["the settings file has version 2; reading what fits"]


def test_saving_is_all_or_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    file = tmp_path / "settings.json"
    save_settings(JobSettings(speed=1.5), file)
    before = file.read_bytes()

    def full(*args: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("sci2audio.app.files.os.fsync", full)
    with pytest.raises(OSError, match="No space"):
        save_settings(JobSettings(speed=0.75), file)
    assert file.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == [file.name]  # no partial file left


def test_the_settings_file_lives_in_the_users_config_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []

    def config_path(appname: str, appauthor: object, roaming: bool) -> Path:
        calls.append((appname, appauthor, roaming))
        return tmp_path / appname

    monkeypatch.setattr(config_module.platformdirs, "user_config_path", config_path)
    assert default_config_file() == tmp_path / "sci2audio" / "settings.json"
    assert calls == [("sci2audio", False, True)]


def test_the_real_config_folder_is_named_for_sci2audio() -> None:
    file = default_config_file()
    assert file.name == "settings.json"
    assert file.parent.name == "sci2audio"


def test_a_file_from_before_the_letter_pace_reads_normal(tmp_path: Path) -> None:
    """Settings saved by v1.0 have no letter_pace (#295)."""
    file = tmp_path / "settings.json"
    file.write_text(json.dumps({"version": 1, "speed": 1.5}), encoding="utf-8")
    assert load_settings(file) == (JobSettings(speed=1.5), [])


def test_the_chapters_keep_the_persons_order() -> None:
    """#119: `chapters` is the order to read them in; a set (no order of its own) is read
    in printed order, as before."""
    assert JobSettings(chapters=(3, 1, 2)).chapters == (3, 1, 2)
    assert JobSettings(chapters=(3, 1, 3, 1)).chapters == (3, 1)
    assert JobSettings(chapters=frozenset({3, 1, 2})).chapters == (1, 2, 3)
    assert JobSettings(chapters={2, 0}).chapters == (0, 2)  # type: ignore[arg-type]
    assert JobSettings(chapters=()).chapters == ()
    assert JobSettings(chapters=None).chapters is None
    assert JobSettings(chapters=(2, 0)) != JobSettings(chapters=(0, 2))


def test_plugins_must_be_true_or_false() -> None:
    assert JobSettings().plugins is True
    assert JobSettings(plugins=False).plugins is False
    with pytest.raises(ValueError, match="plugins"):
        JobSettings(plugins="no")  # type: ignore[arg-type]


def test_the_plugin_switch_is_not_kept(tmp_path: Path) -> None:
    file = tmp_path / "settings.json"
    save_settings(JobSettings(plugins=False), file)
    assert "plugins" not in json.loads(file.read_text(encoding="utf-8"))
    assert load_settings(file)[0].plugins is True


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("language", 7),
        ("switched_off", "citations"),
        ("chapters", "1-3"),  # not kept, so never read from the file (#119)
        ("voice", ["af_heart"]),
        ("speed", "fast"),
        ("speed", True),
        pytest.param("speed", 10**400, id="speed-too-big-for-a-float"),  # crashed before
        ("letter_pace", {"pace": "slower"}),
        ("subtitles", "on"),
        ("plugins", "no"),  # not kept, so never read from the file (#667)
        ("ai", "on"),
        ("ai", 1),
        ("ai_model", 5),
        ("ai_model", "gpt"),
        ("ai_limit", 0.5),  # not kept, so never read from the file (#1650)
        ("output_folder", 3),
        # longer than the API takes, so `GET /settings` could not show it (#1619)
        pytest.param("language", "en" + "-abcdefgh" * 7, id="language-over-64"),
        pytest.param("voice", "v" * 65, id="voice-over-64"),
        pytest.param("output_folder", "/" + "f" * 4096, id="output-folder-over-4096"),
    ],
)
def test_a_wrong_typed_setting_gives_its_default_and_a_warning(
    tmp_path: Path, key: str, value: object
) -> None:
    """#1103: each value is checked against its field's type before it becomes a setting."""
    file = tmp_path / "settings.json"
    file.write_text(json.dumps({"version": 1, key: value}), encoding="utf-8")
    settings, warnings = load_settings(file)
    assert settings == JobSettings()
    assert len(warnings) == 1
    assert f"{key!r}" in warnings[0]


def test_every_chapter_is_a_choice_of_its_own_and_never_kept(tmp_path: Path) -> None:
    """#112, D-139: "every chapter" is one job's choice; the file neither keeps nor gives it."""
    settings = JobSettings(chapters=EVERY_CHAPTER)
    assert settings.chapters is EVERY_CHAPTER
    file = tmp_path / "settings.json"
    save_settings(settings, file)
    assert "chapters" not in json.loads(file.read_text(encoding="utf-8"))
    file.write_text(json.dumps({"version": 1, "chapters": "every"}), encoding="utf-8")
    loaded, _ = load_settings(file)
    assert loaded.chapters is None


def test_every_chapter_unresolved_has_no_json_form() -> None:
    """#112: a record or report keeps the document's indices, never the bare choice."""
    assert chapters_data((2, 0)) == [2, 0]
    assert chapters_data(None) is None
    with pytest.raises(ValueError, match="indices"):
        chapters_data(EVERY_CHAPTER)


def test_a_job_takes_no_chapters_or_plugin_switch_from_the_saved_settings() -> None:
    """#1556: the chapters and the plugin switch are one job's choices, whatever `saved` holds."""
    saved = JobSettings(language="de", chapters=(1,), plugins=False)
    assert job_settings(saved, {}) == JobSettings(language="de")
    chosen = {"chapters": EVERY_CHAPTER, "plugins": False, "output_folder": None}
    assert job_settings(saved, chosen) == JobSettings(
        language="de", chapters=EVERY_CHAPTER, plugins=False
    )


def test_a_job_choice_is_checked_and_must_name_a_setting() -> None:
    with pytest.raises(ValueError, match="speed must be between"):
        job_settings(JobSettings(), {"speed": 9.0})
    with pytest.raises(TypeError):
        job_settings(JobSettings(), {"narrator": "me"})


def test_the_forms_of_every_chapter_unresolved() -> None:
    """The saved form never names the chapters, so it keeps a job's settings before they
    are resolved; the record and board forms keep indices only (#112)."""
    settings = JobSettings(chapters=EVERY_CHAPTER)
    assert "chapters" not in saved_form(settings)
    for form in (record_form, board_form):
        with pytest.raises(ValueError, match="indices"):
            form(settings)


# ---- the AI switch, its model and one job's limit (#1650) -----------------------------------


def test_the_ai_switch_is_off_with_the_default_model_and_no_limit() -> None:
    settings = JobSettings()
    assert (settings.ai, settings.ai_model, settings.ai_limit) == (False, DEFAULT_MODEL, None)
    assert DEFAULT_MODEL in PRICES
    assert CHEAPER_MODEL in PRICES
    assert set(MODEL_NAMES) == set(PRICES)


@pytest.mark.parametrize("model", list(PRICES))
def test_every_priced_model_is_a_model_to_choose(model: str) -> None:
    assert JobSettings(ai_model=model).ai_model == model


@pytest.mark.parametrize(
    ("given", "kept"), [(None, None), ("proposed", "proposed"), (0, 0.0), (2, 2.0), (0.35, 0.35)]
)
def test_the_limit_is_none_the_proposed_one_or_dollars(given: object, kept: object) -> None:
    limit = JobSettings(ai_limit=given).ai_limit  # type: ignore[arg-type]
    assert limit == kept
    assert type(limit) is type(kept)


def test_the_limit_is_one_jobs_and_never_kept(tmp_path: Path) -> None:
    file = tmp_path / "settings.json"
    saved = JobSettings(ai=True, ai_model=CHEAPER_MODEL, ai_limit=0.5)
    save_settings(saved, file)
    assert "ai_limit" not in json.loads(file.read_text(encoding="utf-8"))
    loaded, warnings = load_settings(file)
    assert (loaded, warnings) == (JobSettings(ai=True, ai_model=CHEAPER_MODEL), [])
    # a job takes the switch and the model from the saved settings, the limit never
    assert job_settings(saved, {}) == loaded
    assert job_settings(saved, {"ai_limit": "proposed"}).ai_limit == "proposed"


def test_a_file_from_before_the_ai_switch_reads_it_as_off(tmp_path: Path) -> None:
    file = tmp_path / "settings.json"
    file.write_text('{"version": 1, "voice": "bm_george"}', encoding="utf-8")
    settings, warnings = load_settings(file)
    assert warnings == []
    assert (settings.ai, settings.ai_model, settings.ai_limit) == (False, DEFAULT_MODEL, None)


def test_the_forms_name_the_switch_and_the_model_last_and_only_when_on() -> None:
    off, on = JobSettings(), JobSettings(ai=True)
    for form in (saved_form, record_form):
        assert not {"ai", "ai_model", "ai_limit"} & set(form(off))
    # the board names the switch also when off: a job started again from it never takes the
    # one saved since (#2410)
    assert list(board_form(off).items())[-1] == ("ai", False)
    assert not {"ai_model", "ai_limit"} & set(board_form(off))
    assert list(record_form(on).items())[-2:] == [("ai", True), ("ai_model", "claude-opus-5-5")]
    assert list(record_form(replace(on, plugins=False)))[-3:] == ["plugins", "ai", "ai_model"]
    assert list(saved_form(on).items())[-1] == ("ai", True)
    limited = replace(on, ai_model=CHEAPER_MODEL, ai_limit=1)
    assert list(saved_form(limited).items())[-2:] == [("ai", True), ("ai_model", CHEAPER_MODEL)]
    assert "ai_limit" not in record_form(limited)
    assert list(board_form(limited).items())[-3:] == [
        ("ai", True),
        ("ai_model", CHEAPER_MODEL),
        ("ai_limit", 1.0),
    ]


def test_the_full_term_is_said_once_per_chapter_by_default() -> None:
    """#1703: the first hearing of a term in each chapter is in full."""
    settings = JobSettings()
    assert (settings.acronym_full_uses, settings.acronym_scope) == (1, "chapter")
    assert JobSettings(acronym_full_uses=5, acronym_scope="audiobook").acronym_full_uses == 5


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("acronym_full_uses", 0),
        ("acronym_full_uses", 6),
        ("acronym_full_uses", True),
        ("acronym_full_uses", 1.0),
        ("acronym_scope", "paragraph"),
        ("acronym_scope", "Chapter"),
    ],
)
def test_acronym_settings_out_of_range_are_refused(field: str, value: object) -> None:
    with pytest.raises(ValueError, match=field):
        JobSettings(**{field: value})  # type: ignore[arg-type]


def test_a_file_and_a_record_from_before_the_acronym_settings_read_the_defaults(
    tmp_path: Path,
) -> None:
    """#1703: the settings are named only when not their default, so every file and record
    made before reads as before, and loads with the defaults."""
    file = tmp_path / "settings.json"
    file.write_text('{"version": 1, "letter_pace": "slower"}', encoding="utf-8")
    settings, warnings = load_settings(file)
    assert (settings.acronym_full_uses, settings.acronym_scope, warnings) == (1, "chapter", [])
    for form in (saved_form, record_form):
        assert not {"acronym_full_uses", "acronym_scope"} & set(form(JobSettings()))
    # a job started again from the board is as it was, whatever has been saved since (#2410)
    board = board_form(JobSettings())
    assert (board["acronym_full_uses"], board["acronym_scope"]) == (1, "chapter")
    changed = JobSettings(acronym_full_uses=3, acronym_scope="audiobook")
    for form in (saved_form, record_form, board_form):
        data = form(changed)
        assert (data["acronym_full_uses"], data["acronym_scope"]) == (3, "audiobook")
    save_settings(changed, file)
    assert load_settings(file) == (changed, [])


# ---- kinds skipped silently (#2329, spec #2294 decision 17) ---------------------------------

SILENT = frozenset({Category.FORMULAS, Category.TABLES_AND_FIGURES, Category.CODE})


def test_the_three_notice_kinds_can_be_skipped_silently_and_nothing_is_by_default() -> None:
    assert JobSettings().skipped_silently == frozenset()
    assert JobSettings(skipped_silently=SILENT).skipped_silently == SILENT
    given = JobSettings(skipped_silently={Category.CODE})  # type: ignore[arg-type]
    assert given.skipped_silently == frozenset({Category.CODE})
    assert hash(given)  # kept as a frozenset, so the settings stay hashable


@pytest.mark.parametrize("category", sorted(set(Category) - SILENT))
def test_any_other_kind_skipped_silently_is_refused(category: Category) -> None:
    with pytest.raises(ValueError, match=r"skipped_silently .*code, formulas, tables-and-figures"):
        JobSettings(switched_off=frozenset(), skipped_silently=frozenset({category}))


def test_a_name_that_is_no_category_is_not_skipped_silently() -> None:
    with pytest.raises(ValueError, match="skipped_silently"):
        JobSettings(skipped_silently=frozenset({"code"}))  # type: ignore[arg-type]


def test_a_kind_both_switched_off_and_skipped_silently_is_refused() -> None:
    both = frozenset({Category.CODE, Category.FORMULAS})
    with pytest.raises(ValueError, match="either switched off or skipped silently: code"):
        JobSettings(switched_off=frozenset({Category.CODE}), skipped_silently=both)


def test_the_kinds_skipped_silently_are_written_only_when_there_are_some(tmp_path: Path) -> None:
    """Every settings file, report and record made before reads as before."""
    for form in (saved_form, record_form):
        assert "skipped_silently" not in form(JobSettings())
    silent = JobSettings(skipped_silently=SILENT)
    for form in (saved_form, record_form, board_form):
        assert form(silent)["skipped_silently"] == ["code", "formulas", "tables-and-figures"]
    file = tmp_path / "settings.json"
    save_settings(silent, file)
    assert load_settings(file) == (silent, [])
    # a job started again from the board is as it was, whatever has been saved since
    assert board_form(JobSettings())["skipped_silently"] == []


@pytest.mark.parametrize("silent_first", [True, False])
def test_a_settings_file_naming_a_kind_both_ways_keeps_the_switch(
    tmp_path: Path, silent_first: bool
) -> None:
    both = [("skipped_silently", ["code", "formulas"]), ("switched_off", ["code", "links"])]
    data = {"version": 1, **dict(both if silent_first else reversed(both)), "speed": 1.5}
    file = tmp_path / "settings.json"
    file.write_text(json.dumps(data), encoding="utf-8")
    settings, warnings = load_settings(file)
    assert settings == JobSettings(
        switched_off=frozenset({Category.CODE, Category.LINKS}),
        skipped_silently=frozenset({Category.FORMULAS}),
        speed=1.5,
    )
    assert len(warnings) == 1
    assert "'skipped_silently'" in warnings[0]
    assert "code" in warnings[0]
    assert "formulas" not in warnings[0]


@pytest.mark.parametrize("value", ["code", ["links"], ["no-such"], [1], {"code": True}, None])
def test_a_wrong_skipped_silently_in_the_settings_file_is_left_out(
    tmp_path: Path, value: object
) -> None:
    file = tmp_path / "settings.json"
    file.write_text(json.dumps({"version": 1, "skipped_silently": value}), encoding="utf-8")
    settings, warnings = load_settings(file)
    assert settings == JobSettings()
    assert len(warnings) == 1
    assert "'skipped_silently' ignored" in warnings[0]


def test_a_jobs_choice_of_one_list_takes_its_kinds_out_of_the_saved_other_one() -> None:
    """The job's own choice wins over the saved one, as for every setting; only a job that
    names a kind in both lists itself is refused."""
    code, formulas = frozenset({Category.CODE}), frozenset({Category.FORMULAS})
    silent = JobSettings(skipped_silently=code | formulas)
    off = job_settings(silent, {"switched_off": code})
    assert (off.switched_off, off.skipped_silently) == (code, formulas)
    read = JobSettings(switched_off=code | formulas)
    quiet = job_settings(read, {"skipped_silently": code})
    assert (quiet.switched_off, quiet.skipped_silently) == (formulas, code)
    assert job_settings(silent, {}) == silent
    with pytest.raises(ValueError, match="either switched off or skipped silently"):
        job_settings(JobSettings(), {"switched_off": code, "skipped_silently": code})


# ---- the user's own footnote hints (#2334, spec #2294 decision 18) --------------------------


def test_the_footnote_hints_are_kept_per_language_and_hashable() -> None:
    assert JobSettings().footnote_hints == ()
    given = {"en": "Note {number}.", "de": ""}
    settings = JobSettings(footnote_hints=given)  # type: ignore[arg-type]
    assert settings.footnote_hints == (("de", ""), ("en", "Note {number}."))
    assert settings == JobSettings(footnote_hints=settings.footnote_hints)
    assert hash(settings) != hash(JobSettings())


def test_a_documents_language_takes_its_primary_languages_hint() -> None:
    hints = {"en": "Note {number}.", "de": ""}
    settings = JobSettings(footnote_hints=hints)  # type: ignore[arg-type]
    for language in ("en", "en-GB", "EN-us"):
        assert settings.footnote_hint(language) == "Note {number}."
    assert settings.footnote_hint("de-AT") == ""
    assert settings.footnote_hint("fr") is None
    assert JobSettings().footnote_hint("en") is None


def test_a_hint_heard_as_the_languages_own_is_no_entry() -> None:
    own = {"en": "Footnote {number}.", "de": "Fu\u00dfnote {number}."}
    assert JobSettings(footnote_hints=own) == JobSettings()  # type: ignore[arg-type]
    # white space at the ends is never spoken
    spaced = {"en": " Footnote {number}. ", "de": " Anmerkung {number}. "}
    kept = JobSettings(footnote_hints=spaced).footnote_hints  # type: ignore[arg-type]
    assert kept == (("de", "Anmerkung {number}."),)
    # another language's own words are a hint like any other
    swapped = {"de": "Footnote {number}."}
    assert JobSettings(footnote_hints=swapped).footnote_hints  # type: ignore[arg-type]


WRONG_HINTS = [
    ({"en": "Note {num}"}, "footnote_hints en: The footnote hint may hold no braces"),
    ({"en": "N" * 81}, "footnote_hints en: The footnote hint is 81 characters long"),
    ({"de": "Note\n{number}"}, "footnote_hints de: The footnote hint must be one line"),
    ({"de": "{number}."}, "footnote_hints de: The footnote hint needs a word"),
    ({"en": "Note\x00 {number}."}, "footnote_hints en: The footnote hint may hold no control"),
    ({"en": None}, "footnote_hints en: expected text, got None"),
    ({"en-GB": "Note {number}."}, "footnote_hints takes a text for en, de, got 'en-GB'"),
    ({"fr": "Note {number}."}, "footnote_hints takes a text for en, de, got 'fr'"),
]


@pytest.mark.parametrize(("hints", "message"), WRONG_HINTS)
def test_a_hint_that_fails_the_check_is_refused(hints: object, message: str) -> None:
    with pytest.raises(ValueError, match="^" + re.escape(message)):
        JobSettings(footnote_hints=hints)  # type: ignore[arg-type]


def test_every_wrong_hint_is_named() -> None:
    """Settings marks each field whose text is refused (#2336)."""
    both = {"en": "{number}", "de": "Note {number} {number}"}
    with pytest.raises(ValueError, match=r"^footnote_hints en: .* footnote_hints de: .*once only"):
        JobSettings(footnote_hints=both)  # type: ignore[arg-type]


@pytest.mark.parametrize("hints", [["en"], "en", None, 3])
def test_hints_of_another_shape_are_refused(hints: object) -> None:
    with pytest.raises(ValueError, match="footnote_hints must name a text for each language"):
        JobSettings(footnote_hints=hints)  # type: ignore[arg-type]


def test_the_hints_are_written_only_when_there_are_some(tmp_path: Path) -> None:
    """Every settings file, report and record made before reads as before."""
    own = JobSettings(footnote_hints=(("en", "Footnote {number}."),))
    for form in (saved_form, record_form):
        assert "footnote_hints" not in form(JobSettings())
        assert "footnote_hints" not in form(own)
    changed = JobSettings(footnote_hints=(("de", ""), ("en", "Note {number}.")))
    for form in (saved_form, record_form, board_form):
        # every changed language's, whichever the job reads
        assert form(changed)["footnote_hints"] == {"de": "", "en": "Note {number}."}
    file = tmp_path / "settings.json"
    save_settings(changed, file)
    assert load_settings(file) == (changed, [])
    # a job started again from the board is as it was, whatever has been saved since
    assert board_form(JobSettings())["footnote_hints"] == {}


@pytest.mark.parametrize(("hints", "message"), WRONG_HINTS)
def test_a_hint_that_fails_the_check_is_left_out_of_the_file_read_and_stays_in_it(
    tmp_path: Path, hints: dict[str, object], message: str
) -> None:
    """The other language's hint is right and is kept."""
    other = "de" if "en" in hints else "en"
    data = {"version": 1, "footnote_hints": {**hints, other: "Aside {number}."}, "speed": 1.5}
    file = tmp_path / "settings.json"
    file.write_text(json.dumps(data), encoding="utf-8")
    before = file.read_bytes()
    settings, warnings = load_settings(file)
    assert settings == JobSettings(speed=1.5, footnote_hints=((other, "Aside {number}."),))
    assert len(warnings) == 1
    assert warnings[0].startswith(f"setting 'footnote_hints' ignored: {message}")
    assert file.read_bytes() == before


@pytest.mark.parametrize("value", [["en", "Note"], "Note {number}.", None, 1])
def test_hints_of_another_shape_in_the_settings_file_are_left_out(
    tmp_path: Path, value: object
) -> None:
    file = tmp_path / "settings.json"
    file.write_text(json.dumps({"version": 1, "footnote_hints": value}), encoding="utf-8")
    settings, warnings = load_settings(file)
    assert settings == JobSettings()
    assert len(warnings) == 1
    assert "'footnote_hints' ignored" in warnings[0]


def test_a_jobs_own_hints_replace_the_saved_ones() -> None:
    saved = JobSettings(footnote_hints=(("en", "Note {number}."),))
    assert job_settings(saved, {}) == saved
    assert job_settings(saved, {"footnote_hints": {}}) == JobSettings()
    german = job_settings(saved, {"footnote_hints": {"de": ""}})
    assert german.footnote_hints == (("de", ""),)
