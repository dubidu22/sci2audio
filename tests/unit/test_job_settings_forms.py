"""Which job setting belongs in which record form, held as plain data (#1555), so a setting
forgotten somewhere fails here: a field of `JobSettings` the data does not name, a record
form that leaves out a setting the data puts in it, an API model that does not name it, a
command-line flag that does not reach it.

The data is the state of the code as it is, absences included, each with its reason; the
three record forms are the saved form (the settings file), the form of the report and the
job record, and the form the job board shows. Every form is read where a person or a
program meets it: the settings file `save_settings` writes, the report and job record a
script job writes, the job the API's POST /jobs answers with, the OpenAPI document, and
the command line run with its arguments."""

from __future__ import annotations

import io
import json
from dataclasses import dataclass, field, fields, replace
from enum import Enum
from pathlib import Path
from typing import Any

import pytest
from audio_fakes import FakeVoice
from fastapi.testclient import TestClient
from web_helpers import (
    make_config,
    offline,  # noqa: F401 - fixture
    pdf_bytes,
    program,
    upload,
    wait,
)

from sci2audio.app import (
    AudioJob,
    JobError,
    JobRunner,
    JobSettings,
    ScriptJob,
    board_form,
    load_settings,
    record_form,
    run_script_job,
    save_settings,
)
from sci2audio.app.cost import CHEAPER_MODEL, DEFAULT_MODEL
from sci2audio.app.settings import LETTER_PACES
from sci2audio.cli import CliEnv, run
from sci2audio.textprep import (
    BUILT_IN_STEPS,
    DEFAULT_SWITCHED_OFF,
    FOOTNOTE_HINT_MAX,
    WORDING,
    Category,
)
from sci2audio.web import ServerConfig, create_app

pytestmark = pytest.mark.usefixtures("offline")

SAVED = "saved"
RECORD = "report and job record"
BOARD = "board"
FORMS = (SAVED, RECORD, BOARD)


class Kept(Enum):
    """Whether a record form writes a setting."""

    ALWAYS = "always"
    NEVER = "never"
    WHEN_OFF = "only when off"  # a switch that is on by default
    WHEN_ON = "only when on"  # a switch that is off by default
    WHEN_CHANGED = "only when not its default"
    WHEN_AI = "only when the AI switch is on"
    WHEN_AI_AND_SET = "only when the AI switch is on and the setting is set"


ALWAYS, NEVER, WHEN_OFF = Kept.ALWAYS, Kept.NEVER, Kept.WHEN_OFF
WHEN_ON, WHEN_CHANGED = Kept.WHEN_ON, Kept.WHEN_CHANGED
WHEN_AI, WHEN_AI_AND_SET = Kept.WHEN_AI, Kept.WHEN_AI_AND_SET
SCRIPT_AND_CONVERT = ("script", "convert")
CONVERT = ("convert",)
# a full path on every system, never made: no test here writes into it
BOOKS = Path(Path.cwd().anchor) / "sci2audio-books"


@dataclass(frozen=True)
class Setting:
    """One field of `JobSettings`: a value other than its default, how every record form
    writes that value, which forms write it (with the reason for each it is not always in),
    and the command-line arguments that choose that value, with the commands taking them
    (or, for a setting with no flag, `why_no_flag`). `also` names, per command, the other
    settings those arguments set with it."""

    other: Any
    written: Any
    saved: Kept
    record: Kept
    board: Kept
    flags: tuple[str, ...]
    commands: tuple[str, ...]
    why: dict[str, str] = field(default_factory=dict)
    why_no_flag: str = ""
    also: dict[str, dict[str, Any]] = field(default_factory=dict)

    def kept(self, form: str) -> Kept:
        return {SAVED: self.saved, RECORD: self.record, BOARD: self.board}[form]


WHY_CHAPTERS_UNSAVED = (
    "the chosen chapters belong to one document: the settings file never keeps them (playbook 3.4)"
)
WHY_PLUGINS_UNSAVED = "one job's choice, like the chapters: the settings file never keeps it (#688)"
WHY_PLUGINS_WHEN_OFF = (
    "named only when off, so every record made with the plugins reads as before (#667)"
)
WHY_SUBTITLES_NOT_IN_THE_REPORT = (
    "#1557: the report and the job record keep what the job decides about the text and the "
    "speech; subtitles are a choice of which files are written, kept for making the same "
    "audiobook again in the made-with record through the output settings"
)
WHY_NO_FOLDER_IN_THE_REPORT = "a folder is machine-specific and not part of what the job decides"
WHY_AI_WHEN_ON = (
    "named only when on, so every settings file, report and record made without the AI "
    "chooser reads as before, and the made-with hash of such an audiobook stays (#1650)"
)
WHY_AI_MODEL_SAVED_WHEN_CHANGED = (
    "the settings file names the model only when it is not the default, so a file saved "
    "before the AI chooser comes back byte for byte; it keeps a model chosen while the "
    "switch is off (#1650)"
)
WHY_AI_MODEL_WITH_THE_SWITCH = (
    "the model decides nothing while the switch is off: named only with it, the default "
    "model too, so a record says which model its readings came from (#1650)"
)
WHY_AI_LIMIT_ONE_JOB = (
    "the spending limit is agreed for one job, never saved: the settings file never keeps "
    "it (#1650)"
)
WHY_AI_LIMIT_NOT_RECORDED = (
    "the limit decides how much is asked, not how a spot reads: the report and the job "
    "record leave it out, and it is not in the made-with hash (#1650)"
)
WHY_AI_LIMIT_ON_THE_BOARD = (
    "Resume and Make it again send it back; named only when the switch is on and a limit "
    "is set, so a job without the AI chooser reads as before (#1650)"
)
WHY_ACRONYMS_WHEN_CHANGED = (
    "named only when not its default, so every settings file, report and record made before "
    "#1703 reads as before, and the made-with hash of such an audiobook stays"
)
WHY_SILENT_WHEN_SOME = (
    "named only when a kind is skipped silently, so every settings file, report and record "
    "made before #2329 reads as before, and the made-with hash of such an audiobook stays"
)
WHY_HINTS_WHEN_SOME = (
    "named only when a language has a hint of the user's own, so every settings file, report "
    "and record made before #2334 reads as before, and the made-with hash of such an "
    "audiobook stays"
)
# `convert --ai` without a limit takes the proposed one; the model and the limit are only
# taken with --ai, which they therefore come with (#1658)
PROPOSED = {"ai_limit": "proposed"}

SETTINGS: dict[str, Setting] = {
    "language": Setting(
        other="de",
        written="de",
        saved=ALWAYS,
        record=ALWAYS,
        board=ALWAYS,
        flags=("--language", "de"),
        commands=SCRIPT_AND_CONVERT,
    ),
    "switched_off": Setting(
        other=DEFAULT_SWITCHED_OFF | {Category.CITATIONS, Category.LINKS},
        written=["citations", "footnote-texts", "links"],
        saved=ALWAYS,
        record=ALWAYS,
        board=ALWAYS,
        flags=("--off", "citations,links"),
        commands=SCRIPT_AND_CONVERT,
    ),
    "skipped_silently": Setting(
        other=frozenset({Category.CODE, Category.TABLES_AND_FIGURES}),
        written=["code", "tables-and-figures"],
        saved=WHEN_CHANGED,
        record=WHEN_CHANGED,
        board=ALWAYS,
        flags=("--skip-silently", "code,tables-and-figures"),
        commands=SCRIPT_AND_CONVERT,
        why={SAVED: WHY_SILENT_WHEN_SOME, RECORD: WHY_SILENT_WHEN_SOME},
    ),
    "chapters": Setting(
        other=(1, 0),
        written=[1, 0],
        saved=NEVER,
        record=ALWAYS,
        board=ALWAYS,
        flags=("--chapters", "2,1"),
        commands=SCRIPT_AND_CONVERT,
        why={SAVED: WHY_CHAPTERS_UNSAVED},
    ),
    "voice": Setting(
        other="bm_george",
        written="bm_george",
        saved=ALWAYS,
        record=ALWAYS,
        board=ALWAYS,
        flags=("--voice", "bm_george"),
        commands=CONVERT,
    ),
    "speed": Setting(
        other=1.5,
        written=1.5,
        saved=ALWAYS,
        record=ALWAYS,
        board=ALWAYS,
        flags=("--speed", "1.5"),
        commands=CONVERT,
    ),
    "letter_pace": Setting(
        other="slowest",
        written="slowest",
        saved=ALWAYS,
        record=ALWAYS,
        board=ALWAYS,
        flags=("--letter-pace", "slowest"),
        commands=CONVERT,
    ),
    "acronym_full_uses": Setting(
        other=3,
        written=3,
        saved=WHEN_CHANGED,
        record=WHEN_CHANGED,
        board=WHEN_CHANGED,
        flags=("--acronym-full-uses", "3"),
        commands=SCRIPT_AND_CONVERT,
        why={
            SAVED: WHY_ACRONYMS_WHEN_CHANGED,
            RECORD: WHY_ACRONYMS_WHEN_CHANGED,
            BOARD: WHY_ACRONYMS_WHEN_CHANGED,
        },
    ),
    "acronym_scope": Setting(
        other="audiobook",
        written="audiobook",
        saved=WHEN_CHANGED,
        record=WHEN_CHANGED,
        board=WHEN_CHANGED,
        flags=("--acronym-scope", "audiobook"),
        commands=SCRIPT_AND_CONVERT,
        why={
            SAVED: WHY_ACRONYMS_WHEN_CHANGED,
            RECORD: WHY_ACRONYMS_WHEN_CHANGED,
            BOARD: WHY_ACRONYMS_WHEN_CHANGED,
        },
    ),
    "footnote_hints": Setting(
        other=(("de", "Anmerkung {number}."), ("en", "")),
        written={"de": "Anmerkung {number}.", "en": ""},
        saved=WHEN_CHANGED,
        record=WHEN_CHANGED,
        board=ALWAYS,
        flags=(),
        commands=(),
        why={SAVED: WHY_HINTS_WHEN_SOME, RECORD: WHY_HINTS_WHEN_SOME},
        why_no_flag="set once in Settings, one text per language (spec decision 18)",
    ),
    "subtitles": Setting(
        other=True,
        written=True,
        saved=ALWAYS,
        record=NEVER,
        board=ALWAYS,
        flags=("--subtitles",),
        commands=CONVERT,
        why={RECORD: WHY_SUBTITLES_NOT_IN_THE_REPORT},
    ),
    "plugins": Setting(
        other=False,
        written=False,
        saved=NEVER,
        record=WHEN_OFF,
        board=WHEN_OFF,
        flags=("--no-plugins",),
        commands=SCRIPT_AND_CONVERT,
        why={
            SAVED: WHY_PLUGINS_UNSAVED,
            RECORD: WHY_PLUGINS_WHEN_OFF,
            BOARD: WHY_PLUGINS_WHEN_OFF + "; Resume and Make it again send it back (#688)",
        },
    ),
    "output_folder": Setting(
        other=BOOKS,
        written=str(BOOKS),
        saved=ALWAYS,
        record=NEVER,
        board=ALWAYS,
        flags=("--output", str(BOOKS)),
        commands=SCRIPT_AND_CONVERT,
        why={RECORD: WHY_NO_FOLDER_IN_THE_REPORT},
    ),
    "ai": Setting(
        other=True,
        written=True,
        saved=WHEN_ON,
        record=WHEN_ON,
        board=WHEN_ON,
        flags=("--ai",),
        commands=SCRIPT_AND_CONVERT,
        why={SAVED: WHY_AI_WHEN_ON, RECORD: WHY_AI_WHEN_ON, BOARD: WHY_AI_WHEN_ON},
        also={"convert": PROPOSED},
    ),
    "ai_model": Setting(
        other=CHEAPER_MODEL,
        written=CHEAPER_MODEL,
        saved=WHEN_CHANGED,
        record=WHEN_AI,
        board=WHEN_AI,
        flags=("--ai", "--ai-model", CHEAPER_MODEL),
        commands=SCRIPT_AND_CONVERT,
        why={
            SAVED: WHY_AI_MODEL_SAVED_WHEN_CHANGED,
            RECORD: WHY_AI_MODEL_WITH_THE_SWITCH,
            BOARD: WHY_AI_MODEL_WITH_THE_SWITCH,
        },
        also={"script": {"ai": True}, "convert": {"ai": True, **PROPOSED}},
    ),
    "ai_limit": Setting(
        other=0.5,
        written=0.5,
        saved=NEVER,
        record=NEVER,
        board=WHEN_AI_AND_SET,
        flags=("--ai", "--ai-limit", "0.5"),
        commands=CONVERT,
        why={
            SAVED: WHY_AI_LIMIT_ONE_JOB,
            RECORD: WHY_AI_LIMIT_NOT_RECORDED,
            BOARD: WHY_AI_LIMIT_ON_THE_BOARD,
        },
        also={"convert": {"ai": True}},
    ),
}

# more flags of a setting than the one in its row: (setting, arguments, the value chosen)
MORE_FLAGS: tuple[tuple[str, tuple[str, ...], Any], ...] = (
    ("switched_off", ("--on", "footnote-texts"), frozenset()),
    ("output_folder", ("-o", str(BOOKS)), BOOKS),
)

# Each form's keys in the order it writes them, for the settings with every value other
# than its default (OTHER) and for the defaults; the settings file and the chapter record on
# disk keep this order byte for byte.
SAVED_KEYS = [
    "version",
    "language",
    "switched_off",
    "skipped_silently",
    "voice",
    "speed",
    "letter_pace",
    "acronym_full_uses",
    "acronym_scope",
    "footnote_hints",
    "subtitles",
    "output_folder",
    "ai",
    "ai_model",
]
SAVED_KEYS_OF_THE_DEFAULTS = [
    "version",
    "language",
    "switched_off",
    "voice",
    "speed",
    "letter_pace",
    "subtitles",
    "output_folder",
]
RECORD_KEYS = [
    "language",
    "switched_off",
    "skipped_silently",
    "chapters",
    "voice",
    "speed",
    "letter_pace",
    "acronym_full_uses",
    "acronym_scope",
    "footnote_hints",
    "plugins",
    "ai",
    "ai_model",
]
RECORD_KEYS_OF_THE_DEFAULTS = [
    "language",
    "switched_off",
    "chapters",
    "voice",
    "speed",
    "letter_pace",
]
BOARD_KEYS = [
    "language",
    "switched_off",
    "skipped_silently",
    "chapters",
    "voice",
    "speed",
    "letter_pace",
    "acronym_full_uses",
    "acronym_scope",
    "footnote_hints",
    "subtitles",
    "output_folder",
    "plugins",
    "ai",
    "ai_model",
    "ai_limit",
]
BOARD_KEYS_OF_THE_DEFAULTS = [
    "language",
    "switched_off",
    "skipped_silently",
    "chapters",
    "voice",
    "speed",
    "letter_pace",
    "footnote_hints",
    "subtitles",
    "output_folder",
]

OTHER = JobSettings(**{name: setting.other for name, setting in SETTINGS.items()})
DEFAULTS = JobSettings()


def in_form(form: str, settings: JobSettings) -> set[str]:
    """The settings the data says `form` writes for `settings`."""
    named = set()
    for name, setting in SETTINGS.items():
        kept = setting.kept(form)
        changed = getattr(settings, name) != getattr(DEFAULTS, name)
        if (
            kept is ALWAYS
            or (kept in (WHEN_OFF, WHEN_ON, WHEN_CHANGED) and changed)
            or (kept is WHEN_AI and settings.ai)
            or (kept is WHEN_AI_AND_SET and settings.ai and changed)
        ):
            named.add(name)
    return named


def written(form: str) -> dict[str, Any]:
    """The values of OTHER that `form` writes, as the data says it writes them."""
    return {name: SETTINGS[name].written for name in in_form(form, OTHER)}


def check_form(form: str, data: dict[str, Any], settings: JobSettings, keys: list[str]) -> None:
    assert list(data) == keys
    assert set(data) - {"version"} == in_form(form, settings)
    if settings == OTHER:
        assert {name: data[name] for name in in_form(form, OTHER)} == written(form)


# ---- the data -------------------------------------------------------------------------------


def test_the_data_names_every_job_setting() -> None:
    assert sorted(f.name for f in fields(JobSettings)) == sorted(SETTINGS)


@pytest.mark.parametrize("name", list(SETTINGS))
def test_each_setting_has_a_value_other_than_its_default(name: str) -> None:
    assert getattr(OTHER, name) == SETTINGS[name].other
    assert getattr(OTHER, name) != getattr(DEFAULTS, name)


@pytest.mark.parametrize("name", list(SETTINGS))
def test_each_setting_left_out_of_a_form_says_why(name: str) -> None:
    setting = SETTINGS[name]
    partly = {form for form in FORMS if setting.kept(form) is not ALWAYS}
    assert set(setting.why) == partly
    assert all(setting.why.values())


@pytest.mark.parametrize("name", list(SETTINGS))
def test_each_setting_has_a_flag_or_says_why_not(name: str) -> None:
    setting = SETTINGS[name]
    if setting.flags or setting.commands:
        assert setting.flags
        assert setting.commands
        assert not setting.why_no_flag
    else:
        assert setting.why_no_flag


def test_the_subtitles_are_saved_and_on_the_board_but_not_in_the_report() -> None:
    subtitles = SETTINGS["subtitles"]
    assert (subtitles.saved, subtitles.record, subtitles.board) == (ALWAYS, NEVER, ALWAYS)
    assert subtitles.why[RECORD].startswith("#1557:")


def test_the_pinned_key_orders_name_what_the_data_puts_in_each_form() -> None:
    assert set(SAVED_KEYS) - {"version"} == in_form(SAVED, OTHER)
    assert set(SAVED_KEYS_OF_THE_DEFAULTS) - {"version"} == in_form(SAVED, DEFAULTS)
    assert set(RECORD_KEYS) == in_form(RECORD, OTHER)
    assert set(RECORD_KEYS_OF_THE_DEFAULTS) == in_form(RECORD, DEFAULTS)
    assert set(BOARD_KEYS) == in_form(BOARD, OTHER)
    assert set(BOARD_KEYS_OF_THE_DEFAULTS) == in_form(BOARD, DEFAULTS)


# ---- the saved form -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("settings", "keys"),
    [(OTHER, SAVED_KEYS), (DEFAULTS, SAVED_KEYS_OF_THE_DEFAULTS)],
    ids=["other", "defaults"],
)
def test_the_saved_form(tmp_path: Path, settings: JobSettings, keys: list[str]) -> None:
    file = tmp_path / "settings.json"
    save_settings(settings, file)
    check_form(SAVED, json.loads(file.read_text(encoding="utf-8")), settings, keys)


def test_the_settings_file_brings_back_every_saved_setting_byte_for_byte(tmp_path: Path) -> None:
    file, again = tmp_path / "settings.json", tmp_path / "again.json"
    save_settings(OTHER, file)
    loaded, warnings = load_settings(file)
    assert warnings == []
    unsaved = {n: getattr(DEFAULTS, n) for n, s in SETTINGS.items() if s.saved is NEVER}
    assert loaded == replace(OTHER, **unsaved)
    save_settings(loaded, again)
    assert again.read_bytes() == file.read_bytes()


# the settings file of the defaults, as every version before the AI switch wrote it (#1650)
DEFAULTS_FILE = """{
  "version": 1,
  "language": "",
  "switched_off": [
    "footnote-texts"
  ],
  "voice": "",
  "speed": 1.0,
  "letter_pace": "normal",
  "subtitles": false,
  "output_folder": null
}
"""
AI_LINES = {
    "defaults": "",
    "on": ',\n  "ai": true',
    "on-cheaper": f',\n  "ai": true,\n  "ai_model": "{CHEAPER_MODEL}"',
    "off-cheaper": f',\n  "ai_model": "{CHEAPER_MODEL}"',
}


@pytest.mark.parametrize(
    ("settings", "lines"),
    [
        (DEFAULTS, "defaults"),
        (JobSettings(ai=True), "on"),
        (JobSettings(ai=True, ai_model=CHEAPER_MODEL), "on-cheaper"),
        (JobSettings(ai_model=CHEAPER_MODEL), "off-cheaper"),
    ],
    ids=list(AI_LINES),
)
def test_the_settings_file_with_the_ai_switch_reads_as_before_plus_its_own_lines(
    tmp_path: Path, settings: JobSettings, lines: str
) -> None:
    file, again = tmp_path / "settings.json", tmp_path / "again.json"
    save_settings(settings, file)
    expected = DEFAULTS_FILE.replace("null\n}", "null" + AI_LINES[lines] + "\n}")
    assert file.read_text(encoding="utf-8") == expected
    loaded, warnings = load_settings(file)
    assert (loaded, warnings) == (settings, [])
    save_settings(loaded, again)
    assert again.read_bytes() == file.read_bytes()


def test_the_default_model_is_named_in_a_record_only_with_the_switch(tmp_path: Path) -> None:
    on = JobSettings(ai=True)
    assert on.ai_model == DEFAULT_MODEL == "claude-opus-5-5"
    assert list(record_form(on)) == [*RECORD_KEYS_OF_THE_DEFAULTS, "ai", "ai_model"]
    assert record_form(on)["ai_model"] == DEFAULT_MODEL
    assert list(board_form(on)) == [*BOARD_KEYS_OF_THE_DEFAULTS, "ai", "ai_model"]
    # a model or a limit chosen while the switch is off is in no record and not on the board
    off = JobSettings(ai_model=CHEAPER_MODEL, ai_limit=0.5)
    assert record_form(off) == record_form(DEFAULTS)
    assert board_form(off) == board_form(DEFAULTS)
    assert board_form(replace(on, ai_limit="proposed"))["ai_limit"] == "proposed"


# ---- the form of the report and the job record ----------------------------------------------


def two_chapters(folder: Path) -> Path:
    source = folder / "note.md"
    source.write_text("# One\n\nThe first part.\n\n# Two\n\nThe second part.\n", encoding="utf-8")
    return source


@pytest.mark.parametrize(
    ("settings", "keys"),
    [(OTHER, RECORD_KEYS), (DEFAULTS, RECORD_KEYS_OF_THE_DEFAULTS)],
    ids=["other", "defaults"],
)
def test_the_report_and_job_record_form(
    tmp_path: Path, settings: JobSettings, keys: list[str]
) -> None:
    # the folder is not in this form, so the files may go where the test can clean them up
    own = replace(settings, output_folder=tmp_path / "books")
    job = run_script_job(two_chapters(tmp_path), own, tmp_path / "work")
    report = json.loads(job.files.report_json.read_text(encoding="utf-8"))
    record = json.loads(job.files.record.read_text(encoding="utf-8"))
    check_form(RECORD, report["settings"], settings, keys)
    check_form(RECORD, record["settings"], settings, keys)


# ---- the board form and the API -------------------------------------------------------------


class RecordingRunner(JobRunner):
    """Keeps the settings each job is given and ends the job there, before any work."""

    def __init__(self) -> None:
        super().__init__(BUILT_IN_STEPS)
        self.seen: list[JobSettings] = []

    def run_script(
        self, source: Path, settings: JobSettings, work: Path, **kwargs: Any
    ) -> ScriptJob:
        self.seen.append(settings)
        raise JobError("the test keeps the settings and stops here")

    def run_audio(self, source: Path, settings: JobSettings, work: Path, **kwargs: Any) -> AudioJob:
        self.seen.append(settings)
        raise JobError("the test keeps the settings and stops here")


def server(tmp_path: Path, runner: JobRunner | None = None) -> tuple[TestClient, ServerConfig]:
    config = make_config(tmp_path)
    return program(create_app(config, runner=runner), config), config


@pytest.mark.parametrize(
    ("chosen", "settings", "keys"),
    [
        ({name: s.written for name, s in SETTINGS.items()}, OTHER, BOARD_KEYS),
        ({}, DEFAULTS, BOARD_KEYS_OF_THE_DEFAULTS),
    ],
    ids=["other", "defaults"],
)
def test_the_board_form_and_the_settings_a_job_of_the_api_is_given(
    tmp_path: Path, chosen: dict[str, Any], settings: JobSettings, keys: list[str]
) -> None:
    runner = RecordingRunner()
    client, _ = server(tmp_path, runner)
    document = upload(client, pdf_bytes())
    body = {"kind": "script", "document": document["id"], "settings": chosen}
    response = client.post("/api/v1/jobs", json=body)
    assert response.status_code == 202, response.text
    job = response.json()
    check_form(BOARD, job["settings"], settings, keys)
    assert wait(client, job["id"])["settings"] == job["settings"]
    # a script job of the interface writes into the document's own folder, whatever is chosen
    assert [replace(seen, output_folder=settings.output_folder) for seen in runner.seen] == [
        settings
    ]


# A job that chooses nothing is given the saved settings, the ones never saved at their
# defaults: an overlay that ignores a saved value, or a flag whose default is a value
# instead of "not given", fails here.
SAVED_OTHER = replace(OTHER, chapters=None, plugins=True, ai_limit=None)
BOARD_KEYS_OF_THE_SAVED = [key for key in BOARD_KEYS if key not in ("plugins", "ai_limit")]


def test_a_job_of_the_api_that_chooses_nothing_keeps_every_saved_setting(tmp_path: Path) -> None:
    runner = RecordingRunner()
    client, config = server(tmp_path, runner)
    save_settings(OTHER, config.config_file)
    document = upload(client, pdf_bytes())
    body = {"kind": "script", "document": document["id"], "settings": {}}
    response = client.post("/api/v1/jobs", json=body)
    assert response.status_code == 202, response.text
    job = response.json()
    board = job["settings"]
    assert list(board) == BOARD_KEYS_OF_THE_SAVED
    assert board == {**{name: SETTINGS[name].written for name in board}, "chapters": None}
    wait(client, job["id"])
    # a script job of the interface writes into the document's own folder; the board shows
    # the saved one
    assert [replace(seen, output_folder=BOOKS) for seen in runner.seen] == [SAVED_OTHER]


def test_the_api_saves_and_shows_every_saved_setting(tmp_path: Path) -> None:
    client, config = server(tmp_path)
    saved = {name: s.written for name, s in SETTINGS.items() if s.saved is not NEVER}
    response = client.put("/api/v1/settings", json=saved)
    assert response.status_code == 200, response.text
    assert response.json() == saved
    assert client.get("/api/v1/settings").json()["settings"] == saved
    on_disk, warnings = load_settings(config.config_file)
    assert warnings == []
    unsaved = {n: getattr(DEFAULTS, n) for n, s in SETTINGS.items() if s.saved is NEVER}
    assert on_disk == replace(OTHER, **unsaved)


def openapi(tmp_path: Path) -> dict[str, Any]:
    client, _ = server(tmp_path)
    spec: dict[str, Any] = client.get("/openapi.json").json()
    return spec


def resolved(spec: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    """The object schema `schema` names, through a $ref and an anyOf or allOf of one."""
    if "$ref" in schema:
        name = schema["$ref"].removeprefix("#/components/schemas/")
        return resolved(spec, spec["components"]["schemas"][name])
    for key in ("anyOf", "allOf"):
        refs = [s for s in schema.get(key, []) if "$ref" in s]
        if refs:
            assert len(refs) == 1, schema
            return resolved(spec, refs[0])
    return schema


def body_of(spec: dict[str, Any], path: str, method: str) -> dict[str, Any]:
    request = spec["paths"][path][method]["requestBody"]["content"]["application/json"]
    return resolved(spec, request["schema"])


def answer_of(spec: dict[str, Any], path: str, method: str) -> dict[str, Any]:
    response = spec["paths"][path][method]["responses"]["200"]["content"]["application/json"]
    return resolved(spec, response["schema"])


def api_models(spec: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The API's models of job settings, by where a person or a program meets them."""
    return {
        "PUT /settings body": body_of(spec, "/api/v1/settings", "put"),
        "PUT /settings answer": answer_of(spec, "/api/v1/settings", "put"),
        "GET /settings answer": resolved(
            spec, answer_of(spec, "/api/v1/settings", "get")["properties"]["settings"]
        ),
        "POST /jobs body": resolved(
            spec, body_of(spec, "/api/v1/jobs", "post")["properties"]["settings"]
        ),
    }


def test_the_api_models_name_the_settings_of_the_data(tmp_path: Path) -> None:
    saved = sorted(name for name, s in SETTINGS.items() if s.saved is not NEVER)
    named = {
        where: sorted(model["properties"]) for where, model in api_models(openapi(tmp_path)).items()
    }
    assert named == {
        "PUT /settings body": saved,
        "PUT /settings answer": saved,
        "GET /settings answer": saved,
        # a job's choices: every setting, the ones never saved included
        "POST /jobs body": sorted(SETTINGS),
    }


def choices(schema: dict[str, Any]) -> list[str]:
    """The values an enum allows, also when it may be null."""
    if "enum" in schema:
        return list(schema["enum"])
    found = [s["enum"] for s in schema.get("anyOf", []) if "enum" in s]
    assert len(found) == 1, schema
    return list(found[0])


def test_the_letter_pace_choices_of_the_api_are_the_apps(tmp_path: Path) -> None:
    spec = openapi(tmp_path)
    models = {
        **api_models(spec),
        "POST /voices/preview body": body_of(spec, "/api/v1/voices/preview", "post"),
    }
    found = {where: choices(model["properties"]["letter_pace"]) for where, model in models.items()}
    assert found == {where: list(LETTER_PACES) for where in models}


def test_the_footnote_hints_of_the_api_have_the_hint_checks_limits(tmp_path: Path) -> None:
    """#2334: the languages with words of their own and the longest hint the check takes."""
    found = {}
    for where, model in api_models(openapi(tmp_path)).items():
        hints = model["properties"]["footnote_hints"]
        (schema,) = [s for s in hints.get("anyOf", [hints]) if s.get("type") == "object"]
        limits = (schema["propertyNames"]["enum"], schema["additionalProperties"]["maxLength"])
        found[where] = limits
    assert found == {where: (list(WORDING), FOOTNOTE_HINT_MAX) for where in found}
    assert len(found) == 4


# ---- the command line -----------------------------------------------------------------------


def cli_env(tmp_path: Path, runner: JobRunner, err: io.StringIO) -> CliEnv:
    def ask(question: str) -> str:
        raise EOFError

    return CliEnv(
        out=io.StringIO(),
        err=err,
        ask=ask,
        interactive=False,
        live=False,
        runner=runner,
        config_file=lambda: tmp_path / "config" / "settings.json",
        models_folder=lambda: tmp_path / "models",
        work_folder=lambda source: tmp_path / "work",
        voice_source=lambda models: FakeVoice().source(),
        missing_voice_files=lambda models: [],
    )


FLAG_CASES = [
    pytest.param(name, setting.flags, setting.other, command, id=f"{name}-{command}")
    for name, setting in SETTINGS.items()
    for command in setting.commands
] + [
    pytest.param(name, flags, value, command, id=f"{name}-{flags[0]}-{command}")
    for name, flags, value in MORE_FLAGS
    for command in SETTINGS[name].commands
]


@pytest.mark.parametrize(("name", "flags", "value", "command"), FLAG_CASES)
def test_each_flag_reaches_the_job_settings(
    tmp_path: Path, name: str, flags: tuple[str, ...], value: Any, command: str
) -> None:
    assert value != getattr(DEFAULTS, name)
    source = two_chapters(tmp_path)
    runner = RecordingRunner()
    err = io.StringIO()
    code = run([command, str(source), *flags], cli_env(tmp_path, runner, err))
    assert code != 0  # the runner stopped the job
    assert "the test keeps the settings" in err.getvalue()
    also = SETTINGS[name].also.get(command, {})
    assert runner.seen == [replace(DEFAULTS, **{**also, name: value})]


@pytest.mark.parametrize("command", SCRIPT_AND_CONVERT)
def test_a_command_given_no_setting_flags_keeps_every_saved_setting(
    tmp_path: Path, command: str
) -> None:
    source = two_chapters(tmp_path)
    runner = RecordingRunner()
    env = cli_env(tmp_path, runner, io.StringIO())
    save_settings(OTHER, env.config_file())
    assert run([command, str(source)], env) != 0  # the runner stopped the job
    # but for the AI switch: only the command's own --ai turns the chooser on (#1658)
    assert runner.seen == [replace(SAVED_OTHER, ai=False)]
