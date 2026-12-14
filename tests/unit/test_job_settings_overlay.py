"""What a job is given when its choices are laid over the saved settings, for each input
form (the command line, the API's job route, the route that saves the settings and the
voice preview), and the exact bytes of the record forms those choices end in.

A choice left out keeps the saved value, a choice given sets it (an empty one included),
the chapters and the plugin switch are never taken from the settings file, and a wrong
value is refused with its message: a usage error on the command line, a 422 from the API.
Read where a person or a program meets them, so these hold whichever function lays the
choices over the saved settings (#1556); `test_job_settings_forms.py` (#1555) holds which
setting is in which form."""

from __future__ import annotations

import io
import json
from dataclasses import replace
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
    EVERY_CHAPTER,
    AudioJob,
    JobError,
    JobRunner,
    JobSettings,
    ScriptJob,
    load_settings,
    save_settings,
)
from sci2audio.cli import CliEnv, run
from sci2audio.textprep import BUILT_IN_STEPS, DEFAULT_SWITCHED_OFF, Category
from sci2audio.web import ServerConfig, api, create_app

pytestmark = pytest.mark.usefixtures("offline")

# full paths on every system, never made: no test here writes into them
DRIVE = Path(Path.cwd().anchor)
BOOKS = DRIVE / "sci2audio-books"
ELSEWHERE = DRIVE / "sci2audio-elsewhere"

# the saved settings: every one that is saved at a value other than its default
SAVED = JobSettings(
    language="de",
    switched_off=DEFAULT_SWITCHED_OFF | {Category.CITATIONS, Category.LINKS},
    voice="bm_george",
    speed=1.5,
    letter_pace="slowest",
    subtitles=True,
    output_folder=BOOKS,
)
DEFAULTS = JobSettings()

SAVED_FILE = (
    "{\n"
    '  "version": 1,\n'
    '  "language": "de",\n'
    '  "switched_off": [\n'
    '    "citations",\n'
    '    "footnote-texts",\n'
    '    "links"\n'
    "  ],\n"
    '  "voice": "bm_george",\n'
    '  "speed": 1.5,\n'
    '  "letter_pace": "slowest",\n'
    '  "subtitles": true,\n'
    f'  "output_folder": {json.dumps(str(BOOKS))}\n'
    "}\n"
)
DEFAULTS_FILE = (
    "{\n"
    '  "version": 1,\n'
    '  "language": "",\n'
    '  "switched_off": [\n'
    '    "footnote-texts"\n'
    "  ],\n"
    '  "voice": "",\n'
    '  "speed": 1.0,\n'
    '  "letter_pace": "normal",\n'
    '  "subtitles": false,\n'
    '  "output_folder": null\n'
    "}\n"
)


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


# ---- the record forms' bytes ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("settings", "text"),
    [(SAVED, SAVED_FILE), (DEFAULTS, DEFAULTS_FILE)],
    ids=["saved", "defaults"],
)
def test_the_settings_file_is_written_byte_for_byte(
    tmp_path: Path, settings: JobSettings, text: str
) -> None:
    file = tmp_path / "settings.json"
    save_settings(settings, file)
    assert file.read_bytes() == text.encode("utf-8")
    # the chosen chapters and the plugin switch never reach the file
    save_settings(replace(settings, chapters=(1, 0), plugins=False), file)
    assert file.read_bytes() == text.encode("utf-8")


def test_a_settings_file_written_by_hand_comes_back_byte_for_byte(tmp_path: Path) -> None:
    file = tmp_path / "settings.json"
    file.write_text(SAVED_FILE, encoding="utf-8")
    loaded, warnings = load_settings(file)
    assert (loaded, warnings) == (SAVED, [])
    save_settings(loaded, file)
    assert file.read_text(encoding="utf-8") == SAVED_FILE


def test_the_chapters_and_the_plugin_switch_in_a_settings_file_are_ignored(tmp_path: Path) -> None:
    file = tmp_path / "settings.json"
    data = json.loads(SAVED_FILE)
    file.write_text(json.dumps({**data, "chapters": [1], "plugins": False}), encoding="utf-8")
    assert load_settings(file) == (
        SAVED,
        ["unknown setting 'chapters' ignored", "unknown setting 'plugins' ignored"],
    )


# ---- the command line -----------------------------------------------------------------------


def two_chapters(folder: Path) -> Path:
    source = folder / "note.md"
    source.write_text("# One\n\nThe first part.\n\n# Two\n\nThe second part.\n", encoding="utf-8")
    return source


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


def given_on_the_command_line(
    tmp_path: Path, command: str, flags: list[str], saved: str | None = SAVED_FILE
) -> tuple[list[JobSettings], int, str]:
    """The settings the job is given, the exit code and what was written to stderr."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    source = two_chapters(tmp_path)
    runner, err = RecordingRunner(), io.StringIO()
    env = cli_env(tmp_path, runner, err)
    if saved is not None:
        env.config_file().parent.mkdir(parents=True)
        env.config_file().write_text(saved, encoding="utf-8")
    code = run([command, str(source), *flags], env)
    return runner.seen, code, err.getvalue()


CLI_CHOICES = [
    ("script", [], {}),
    ("convert", [], {}),
    ("script", ["--language", "en"], {"language": "en"}),
    ("script", ["--language", ""], {"language": ""}),
    ("convert", ["--language", "en-GB"], {"language": "en-GB"}),
    # --on and --off change the saved switches, they do not replace them
    ("script", ["--on", "citations"], {"switched_off": SAVED.switched_off - {Category.CITATIONS}}),
    ("script", ["--off", "code"], {"switched_off": SAVED.switched_off | {Category.CODE}}),
    (
        "convert",
        ["--on", "links,citations", "--off", "code", "--off", "tables-and-figures"],
        {"switched_off": DEFAULT_SWITCHED_OFF | {Category.CODE, Category.TABLES_AND_FIGURES}},
    ),
    ("script", ["--chapters", "2,1"], {"chapters": (1, 0)}),
    ("script", ["--chapters", "all"], {"chapters": EVERY_CHAPTER}),
    ("convert", ["--chapters", "3-4"], {"chapters": (2, 3)}),
    ("script", ["--no-plugins"], {"plugins": False}),
    ("convert", ["--no-plugins"], {"plugins": False}),
    ("script", ["-o", str(ELSEWHERE)], {"output_folder": ELSEWHERE}),
    ("convert", ["--output", str(ELSEWHERE)], {"output_folder": ELSEWHERE}),
    # `-o` names a folder from where the person is, and the job is given it in full (#1620)
    ("script", ["-o", ""], {"output_folder": Path().absolute()}),
    ("convert", ["--voice", "af_heart"], {"voice": "af_heart"}),
    ("convert", ["--voice", ""], {"voice": ""}),
    ("convert", ["--speed", "1"], {"speed": 1.0}),
    ("convert", ["--speed", "0.5"], {"speed": 0.5}),
    ("convert", ["--letter-pace", "normal"], {"letter_pace": "normal"}),
    ("convert", ["--subtitles"], {"subtitles": True}),
    ("convert", ["--no-subtitles"], {"subtitles": False}),
    (
        "convert",
        ["--language", "en", "--voice", "af_heart", "--speed", "2", "--no-subtitles", "-o", "/"],
        {"language": "en", "voice": "af_heart", "speed": 2.0, "subtitles": False},
    ),
]


@pytest.mark.parametrize(("command", "flags", "changes"), CLI_CHOICES)
def test_a_flag_given_sets_its_setting_and_one_left_out_keeps_the_saved_one(
    tmp_path: Path, command: str, flags: list[str], changes: dict[str, Any]
) -> None:
    if "/" in flags:  # the drive's own root, whatever the system calls it
        flags = [str(DRIVE) if flag == "/" else flag for flag in flags]
        changes = {**changes, "output_folder": DRIVE}
    seen, code, err = given_on_the_command_line(tmp_path, command, flags)
    assert code == 1, err  # the runner stopped the job
    assert seen == [replace(SAVED, **changes)]


@pytest.mark.parametrize("command", ["script", "convert"])
def test_off_reads_as_printed_a_kind_saved_as_skipped_silently(
    tmp_path: Path, command: str
) -> None:
    """#2329: the run's own choice wins over the saved one."""
    saved = SAVED_FILE.replace(
        '  "voice": ', '  "skipped_silently": ["code", "formulas"],\n  "voice": '
    )
    seen, _, err = given_on_the_command_line(tmp_path, command, ["--off", "code"], saved=saved)
    assert seen == [
        replace(
            SAVED,
            switched_off=SAVED.switched_off | {Category.CODE},
            skipped_silently=frozenset({Category.FORMULAS}),
        )
    ], err


@pytest.mark.parametrize("command", ["script", "convert"])
def test_a_command_uses_the_saved_footnote_hints_and_ignore_settings_none(
    tmp_path: Path, command: str
) -> None:
    """#2334: there is no flag, only the saved settings."""
    hints = '  "footnote_hints": {"de": "", "en": "Note {number}."},\n  "voice": '
    saved = SAVED_FILE.replace('  "voice": ', hints)
    seen, _, err = given_on_the_command_line(tmp_path, command, [], saved=saved)
    assert seen == [replace(SAVED, footnote_hints=(("de", ""), ("en", "Note {number}.")))], err
    flags = ["--ignore-settings"]
    seen, _, err = given_on_the_command_line(tmp_path / "again", command, flags, saved=saved)
    assert seen == [DEFAULTS], err


@pytest.mark.parametrize("command", ["script", "convert"])
def test_ignore_settings_lays_the_flags_over_the_defaults(tmp_path: Path, command: str) -> None:
    seen, _, _ = given_on_the_command_line(tmp_path, command, ["--ignore-settings"])
    assert seen == [DEFAULTS]
    seen, _, _ = given_on_the_command_line(
        tmp_path / "again", command, ["--ignore-settings", "--on", "footnote-texts"]
    )
    assert seen == [replace(DEFAULTS, switched_off=frozenset())]


def test_a_command_with_no_settings_file_gets_the_defaults(tmp_path: Path) -> None:
    seen, _, err = given_on_the_command_line(tmp_path, "script", [], saved=None)
    assert seen == [DEFAULTS]
    assert "warning" not in err


def test_the_chapters_and_the_plugin_switch_are_never_taken_from_the_settings_file(
    tmp_path: Path,
) -> None:
    data = {**json.loads(SAVED_FILE), "chapters": [1], "plugins": False}
    seen, _, err = given_on_the_command_line(tmp_path, "script", [], saved=json.dumps(data))
    assert seen == [SAVED]
    assert err.startswith(
        "sci2audio: warning: unknown setting 'chapters' ignored\n"
        "sci2audio: warning: unknown setting 'plugins' ignored\n"
    )


CLI_REFUSED = [
    (
        "script",
        ["--language", "x y"],
        "sci2audio: language must be a tag like 'en' or 'en-GB', got 'x y'\n",
    ),
    (
        "convert",
        ["--language", "en_GB"],
        "sci2audio: language must be a tag like 'en' or 'en-GB', got 'en_GB'\n",
    ),
    (
        "script",
        ["--on", "links", "--off", "links,code"],
        "sci2audio: links: switched both on and off; choose one\n",
    ),
    (
        "script",
        ["--language", "x y", "--on", "code,links", "--off", "links", "--off", "code"],
        "sci2audio: code, links: switched both on and off; choose one\n",
    ),
]


@pytest.mark.parametrize(("command", "flags", "message"), CLI_REFUSED)
def test_a_wrong_choice_is_a_usage_error_with_todays_message(
    tmp_path: Path, command: str, flags: list[str], message: str
) -> None:
    seen, code, err = given_on_the_command_line(tmp_path, command, flags)
    assert (seen, code, err) == ([], 2, message)


ARGPARSE_REFUSED = [
    (
        ["--speed", "9"],
        "sci2audio convert: error: argument --speed: the speed must be a number from 0.5 to "
        "2.0, got '9'\n",
    ),
    (
        ["--letter-pace", "fast"],
        # how argparse quotes the choices differs between Python versions
        "sci2audio convert: error: argument --letter-pace: invalid choice: 'fast' (choose from ",
    ),
    (
        ["--off", "nothing"],
        "sci2audio convert: error: argument --off: unknown category 'nothing'; the categories "
        "are: page-furniture, characters, footnotes, footnote-texts, citations, links, "
        "formulas, tables-and-figures, code, references, abbreviations, acronyms, "
        "numbers-and-units\n",
    ),
    (
        ["--chapters", "0"],
        "sci2audio convert: error: argument --chapters: '0': chapters are counted from 1, and "
        "a range goes upwards\n",
    ),
]


@pytest.mark.parametrize(("flags", "last_line"), ARGPARSE_REFUSED)
def test_a_wrong_flag_value_is_refused_before_the_settings_are_read(
    tmp_path: Path, flags: list[str], last_line: str
) -> None:
    runner, stderr = RecordingRunner(), io.StringIO()
    with pytest.raises(SystemExit) as stopped:
        run(["convert", str(two_chapters(tmp_path)), *flags], cli_env(tmp_path, runner, stderr))
    assert (stopped.value.code, runner.seen) == (2, [])
    err = stderr.getvalue()
    assert err.startswith("usage: sci2audio convert ")
    assert err.splitlines(keepends=True)[-1].startswith(last_line)


RELATIVE_FILE = SAVED_FILE.replace(json.dumps(str(BOOKS)), json.dumps("books"))
RELATIVE_WARNING = "setting 'output_folder' ignored: expected a full path, got 'books'"


@pytest.mark.parametrize(
    ("flag", "folder"), [("books", "books"), ("../books", "../books"), (".", ".")]
)
def test_a_relative_folder_after_o_is_taken_from_where_the_person_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flag: str, folder: str
) -> None:
    """#1620: the job is given the folder in full, so nothing it writes or records depends
    on where the job itself looks from."""
    here = tmp_path / "here"
    here.mkdir()
    monkeypatch.chdir(here)
    seen, code, err = given_on_the_command_line(tmp_path, "convert", ["-o", flag])
    assert code == 1, err
    assert seen == [replace(SAVED, output_folder=(here / folder).absolute())]
    assert seen[0].output_folder is not None
    assert seen[0].output_folder.is_absolute()


def test_a_relative_folder_in_the_settings_file_is_left_out_with_a_warning(
    tmp_path: Path,
) -> None:
    seen, code, err = given_on_the_command_line(tmp_path, "script", [], saved=RELATIVE_FILE)
    assert code == 1, err
    assert seen == [replace(SAVED, output_folder=None)]
    assert err.startswith(f"sci2audio: warning: {RELATIVE_WARNING}\n")


def test_a_relative_folder_in_the_settings_file_writes_nothing_where_the_program_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    here = tmp_path / "here"
    (here / "books").mkdir(parents=True)
    monkeypatch.chdir(here)
    source = two_chapters(tmp_path)
    err = io.StringIO()
    env = cli_env(tmp_path, JobRunner(BUILT_IN_STEPS), err)
    env.config_file().parent.mkdir(parents=True)
    env.config_file().write_text(
        json.dumps({"version": 1, "output_folder": "books"}), encoding="utf-8"
    )
    assert run(["script", str(source)], env) == 0, err.getvalue()
    assert (tmp_path / "note.script.txt").is_file()
    assert [path.relative_to(here) for path in here.rglob("*")] == [Path("books")]
    assert RELATIVE_WARNING in err.getvalue()


# ---- the API --------------------------------------------------------------------------------


def server(
    tmp_path: Path, runner: JobRunner | None = None, **options: Any
) -> tuple[TestClient, ServerConfig]:
    config = make_config(tmp_path)
    return program(create_app(config, runner=runner, **options), config), config


def started(
    tmp_path: Path, chosen: dict[str, Any], kind: str = "script", saved: str | None = SAVED_FILE
) -> tuple[Any, list[JobSettings]]:
    """POST /jobs's answer for a job of `kind` that chooses `chosen` over the saved settings,
    and the settings the runner was given."""
    runner = RecordingRunner()
    client, config = server(tmp_path, runner, voice=lambda models: FakeVoice().source())
    if saved is not None:
        config.config_file.parent.mkdir(parents=True)
        config.config_file.write_text(saved, encoding="utf-8")
    document = upload(client, pdf_bytes())
    body = {"kind": kind, "document": document["id"], "settings": chosen}
    response = client.post("/api/v1/jobs", json=body)
    if response.status_code == 202:
        wait(client, response.json()["id"])
    return response, runner.seen


SAVED_BOARD = {
    "language": "de",
    "switched_off": ["citations", "footnote-texts", "links"],
    "skipped_silently": [],
    "chapters": None,
    "voice": "bm_george",
    "speed": 1.5,
    "letter_pace": "slowest",
    "acronym_full_uses": 1,
    "acronym_scope": "chapter",
    "footnote_hints": {},
    "subtitles": True,
    "output_folder": str(BOOKS),
    "ai": False,
}

API_CHOICES = [
    ({}, {}),
    # null is "not given", as a field left out
    (
        {
            "language": None,
            "switched_off": None,
            "skipped_silently": None,
            "chapters": None,
            "voice": None,
            "speed": None,
            "letter_pace": None,
            "acronym_full_uses": None,
            "acronym_scope": None,
            "footnote_hints": None,
            "subtitles": None,
            "output_folder": None,
            "plugins": None,
            "ai": None,
            "ai_model": None,
            "ai_limit": None,
        },
        {},
    ),
    ({"language": "en"}, {"language": "en"}),
    ({"language": ""}, {"language": ""}),
    ({"switched_off": []}, {"switched_off": frozenset()}),
    (
        {"switched_off": ["code", "citations", "code"]},
        {"switched_off": frozenset({Category.CODE, Category.CITATIONS})},
    ),
    (
        {"skipped_silently": ["code", "formulas", "code"]},
        {"skipped_silently": frozenset({Category.CODE, Category.FORMULAS})},
    ),
    ({"skipped_silently": []}, {}),
    ({"chapters": [1, 0, 1]}, {"chapters": (1, 0)}),
    ({"chapters": []}, {"chapters": ()}),
    ({"voice": "af_heart"}, {"voice": "af_heart"}),
    ({"voice": ""}, {"voice": ""}),
    ({"speed": 1}, {"speed": 1.0}),
    ({"speed": 0.75}, {"speed": 0.75}),
    ({"letter_pace": "normal"}, {"letter_pace": "normal"}),
    (
        {"footnote_hints": {"en": "Note {number}.", "de": ""}},
        {"footnote_hints": (("de", ""), ("en", "Note {number}."))},
    ),
    ({"footnote_hints": {"en": "Footnote {number}."}}, {}),
    ({"footnote_hints": {}}, {}),
    ({"subtitles": False}, {"subtitles": False}),
    ({"output_folder": str(ELSEWHERE)}, {"output_folder": ELSEWHERE}),
    # an empty output folder is a choice too: the default one, not the saved one
    ({"output_folder": ""}, {"output_folder": None}),
    ({"plugins": True}, {}),
    ({"plugins": False}, {"plugins": False}),
    ({"ai": False}, {}),
    ({"ai": True}, {"ai": True}),
    # a model or a limit chosen for a job with the switch off is the job's and not shown
    ({"ai_model": "claude-haiku-5-5"}, {"ai_model": "claude-haiku-5-5"}),
    ({"ai_limit": 0.5}, {"ai_limit": 0.5}),
    (
        {"ai": True, "ai_model": "claude-haiku-5-5", "ai_limit": 1},
        {"ai": True, "ai_model": "claude-haiku-5-5", "ai_limit": 1.0},
    ),
    ({"ai": True, "ai_limit": 0}, {"ai": True, "ai_limit": 0.0}),
]


def board_of(settings: JobSettings) -> dict[str, Any]:
    """The board form of `settings`, written out by hand."""
    board: dict[str, Any] = {
        "language": settings.language,
        "switched_off": sorted(str(c) for c in settings.switched_off),
        "skipped_silently": sorted(str(c) for c in settings.skipped_silently),
        "chapters": None if settings.chapters is None else list(settings.chapters),  # type: ignore[arg-type]
        "voice": settings.voice,
        "speed": settings.speed,
        "letter_pace": settings.letter_pace,
        "acronym_full_uses": settings.acronym_full_uses,
        "acronym_scope": settings.acronym_scope,
        "footnote_hints": dict(settings.footnote_hints),
        "subtitles": settings.subtitles,
        "output_folder": None if settings.output_folder is None else str(settings.output_folder),
    }
    if not settings.plugins:
        board["plugins"] = False
    board["ai"] = settings.ai
    if settings.ai:
        board["ai_model"] = settings.ai_model
        if settings.ai_limit is not None:
            board["ai_limit"] = settings.ai_limit
    return board


@pytest.mark.parametrize(("chosen", "changes"), API_CHOICES)
def test_a_job_of_the_api_lays_its_choices_over_the_saved_settings(
    tmp_path: Path, chosen: dict[str, Any], changes: dict[str, Any]
) -> None:
    response, seen = started(tmp_path, chosen)
    assert response.status_code == 202, response.text
    settings = replace(SAVED, **changes)
    board = response.json()["settings"]
    assert list(board.items()) == list(board_of(settings).items())
    # a script job of the interface writes into the document's own folder
    assert [replace(given, output_folder=settings.output_folder) for given in seen] == [settings]


def test_the_board_of_the_saved_settings_reads_as_written(tmp_path: Path) -> None:
    response, _ = started(tmp_path, {})
    assert list(response.json()["settings"].items()) == list(SAVED_BOARD.items())


def test_an_audio_job_of_the_api_lays_its_choices_over_the_saved_settings(
    tmp_path: Path,
) -> None:
    # the job itself stops before the runner (no voice files): the board shows what it is given
    response, _ = started(
        tmp_path, {"voice": "af_heart", "chapters": [0], "plugins": False}, kind="audio"
    )
    assert response.status_code == 202, response.text
    settings = replace(SAVED, voice="af_heart", chapters=(0,), plugins=False)
    assert list(response.json()["settings"].items()) == list(board_of(settings).items())


def test_a_job_started_again_from_the_board_keeps_its_own_kinds_skipped_silently(
    tmp_path: Path,
) -> None:
    """#2329: Resume and Make it again send the board form back, so a job made with none
    skipped silently stays so when the choice was saved since."""
    saved = SAVED_FILE.replace('  "voice": ', '  "skipped_silently": ["code"],\n  "voice": ')
    _, seen = started(tmp_path, dict(SAVED_BOARD), saved=saved)
    assert [given.skipped_silently for given in seen] == [frozenset()]


def test_a_job_started_again_from_the_board_keeps_its_own_footnote_hints(tmp_path: Path) -> None:
    """#2334: as its kinds skipped silently, whatever hint was saved since."""
    saved = SAVED_FILE.replace('  "voice": ', '  "footnote_hints": {"de": "Anm."},\n  "voice": ')
    _, seen = started(tmp_path, {}, saved=saved)
    assert [given.footnote_hints for given in seen] == [(("de", "Anm."),)]
    _, seen = started(tmp_path / "again", dict(SAVED_BOARD), saved=saved)
    assert [given.footnote_hints for given in seen] == [()]


def test_a_job_started_again_from_the_board_keeps_its_own_acronym_settings_and_ai_switch(
    tmp_path: Path,
) -> None:
    """#2410: as its kinds skipped silently, so a job made with the defaults never takes a
    choice saved since, and never turns the AI chooser on by itself (ADR 0002)."""
    since = {"acronym_full_uses": 3, "acronym_scope": "audiobook", "ai": True}
    saved = json.dumps({**json.loads(SAVED_FILE), **since})

    def named(given: JobSettings) -> dict[str, Any]:
        return {name: getattr(given, name) for name in since}

    _, seen = started(tmp_path, {}, saved=saved)
    assert [named(given) for given in seen] == [since]
    response, seen = started(tmp_path / "again", dict(SAVED_BOARD), saved=saved)
    assert [named(given) for given in seen] == [
        {"acronym_full_uses": 1, "acronym_scope": "chapter", "ai": False}
    ]
    assert list(response.json()["settings"].items()) == list(SAVED_BOARD.items())


def test_a_job_of_the_api_takes_no_chapters_or_plugin_switch_from_the_settings_file(
    tmp_path: Path,
) -> None:
    data = {**json.loads(SAVED_FILE), "chapters": [1], "plugins": False}
    response, seen = started(tmp_path, {}, saved=json.dumps(data))
    assert list(response.json()["settings"].items()) == list(SAVED_BOARD.items())
    assert [replace(given, output_folder=BOOKS) for given in seen] == [SAVED]


def test_a_relative_folder_in_the_settings_file_gives_an_api_job_the_default_folder(
    tmp_path: Path,
) -> None:
    response, seen = started(tmp_path, {}, kind="audio", saved=RELATIVE_FILE)
    assert response.status_code == 202, response.text
    # the server's default folder, which holds a folder per audiobook
    assert [given.output_folder.parent for given in seen if given.output_folder] == [
        tmp_path / "out"
    ]
    client, _ = server(tmp_path)
    answer = client.get("/api/v1/settings").json()
    assert (answer["settings"]["output_folder"], answer["warnings"]) == (None, [RELATIVE_WARNING])


def test_a_job_of_the_api_with_no_settings_file_gets_the_defaults(tmp_path: Path) -> None:
    response, seen = started(tmp_path, {}, saved=None)
    assert list(response.json()["settings"].items()) == list(board_of(DEFAULTS).items())
    assert [replace(given, output_folder=None) for given in seen] == [DEFAULTS]


def refused(message: str) -> dict[str, str]:
    return {"error": "invalid", "message": message}


# the three notice kinds can be skipped silently, and none that is also switched off (#2329)
SILENT_REFUSED: list[tuple[dict[str, Any], dict[str, str]]] = [
    (
        {"skipped_silently": ["code", "links"]},
        refused("skipped_silently must hold only code, formulas, tables-and-figures, got links"),
    ),
    (
        {"skipped_silently": ["code", "formulas"], "switched_off": ["code"]},
        refused("a category is either switched off or skipped silently: code"),
    ),
]

# a footnote hint says what is wrong with it, or with its language (#2334)
HINTS_REFUSED: list[tuple[dict[str, Any], dict[str, str]]] = [
    (
        {"footnote_hints": {"en": "Note {number} of {number}"}},
        refused("footnote_hints en: The footnote hint may hold {number} once only."),
    ),
    (
        {"footnote_hints": {"de": "Note\n{number}"}},
        refused("footnote_hints de: The footnote hint must be one line."),
    ),
]

API_REFUSED = [
    *SILENT_REFUSED,
    *HINTS_REFUSED,
    (
        {"footnote_hints": {"en": "N" * 81}},
        refused("settings.footnote_hints.en: String should have at most 80 characters"),
    ),
    (
        {"footnote_hints": {"fr": "Note {number}."}},
        refused("settings.footnote_hints.fr.[key]: Input should be 'en' or 'de'"),
    ),
    (
        {"language": "x y"},
        refused("language must be a tag like 'en' or 'en-GB', got 'x y'"),
    ),
    ({"voice": "nobody"}, refused("unknown voice 'nobody'")),
    (
        {"output_folder": "books"},
        refused("output_folder must be a full path, got 'books'"),
    ),
    (
        {"output_folder": f"{BOOKS}\0"},
        refused("output_folder must not contain a NUL character"),
    ),
    ({"speed": 9}, refused("speed must be between 0.5 and 2.0, got 9.0")),
    ({"speed": 0.25}, refused("speed must be between 0.5 and 2.0, got 0.25")),
    ({"chapters": [-1]}, refused("chapters must be indices >= 0, got [-1]")),
    # the voice is checked first, then the folder, then the settings themselves
    ({"output_folder": "books", "voice": "nobody"}, refused("unknown voice 'nobody'")),
    ({"language": "x y", "voice": "nobody"}, refused("unknown voice 'nobody'")),
    (
        {"language": "x y", "output_folder": "books"},
        refused("output_folder must be a full path, got 'books'"),
    ),
    (
        {"language": "x y", "speed": 9},
        refused("language must be a tag like 'en' or 'en-GB', got 'x y'"),
    ),
    (
        {"chapters": [-1], "speed": 9},
        refused("chapters must be indices >= 0, got [-1]"),
    ),
    (
        {"letter_pace": "fast"},
        refused("settings.letter_pace: Input should be 'normal', 'slower' or 'slowest'"),
    ),
    ({"plugin": False}, refused("settings.plugin: Extra inputs are not permitted")),
    ({"subtitles": 1}, refused("settings.subtitles: Input should be a valid boolean")),
    ({"ai": 1}, refused("settings.ai: Input should be a valid boolean")),
    (
        {"ai_model": "gpt"},
        refused("ai_model must be one of claude-opus-5-5, claude-haiku-5-5, got 'gpt'"),
    ),
    # the proposed limit is the command line's to ask for: the interface sends dollars
    ({"ai_limit": "proposed"}, refused("settings.ai_limit: Input should be a valid number")),
    ({"ai_limit": "0.5"}, refused("settings.ai_limit: Input should be a valid number")),
    ({"ai_limit": True}, refused("settings.ai_limit: Input should be a valid number")),
    (
        {"ai_limit": -0.01},
        refused("settings.ai_limit: Input should be greater than or equal to 0"),
    ),
]


@pytest.mark.parametrize(("chosen", "answer"), API_REFUSED)
def test_a_wrong_choice_of_a_job_is_a_422_with_todays_body(
    tmp_path: Path, chosen: dict[str, Any], answer: dict[str, str]
) -> None:
    response, seen = started(tmp_path, chosen)
    assert (response.status_code, response.json(), seen) == (422, answer, [])


# ---- the route that saves the settings ------------------------------------------------------


SAVED_ANSWER = {
    "language": "de",
    "switched_off": ["citations", "footnote-texts", "links"],
    "skipped_silently": [],
    "voice": "bm_george",
    "speed": 1.5,
    "letter_pace": "slowest",
    "acronym_full_uses": 1,
    "acronym_scope": "chapter",
    "footnote_hints": {},
    "subtitles": True,
    "output_folder": str(BOOKS),
    "ai": False,
    "ai_model": "claude-opus-5-5",
}
DEFAULTS_ANSWER = {
    "language": "",
    "switched_off": ["footnote-texts"],
    "skipped_silently": [],
    "voice": "",
    "speed": 1.0,
    "letter_pace": "normal",
    "acronym_full_uses": 1,
    "acronym_scope": "chapter",
    "footnote_hints": {},
    "subtitles": False,
    "output_folder": None,
    "ai": False,
    "ai_model": "claude-opus-5-5",
}


def test_the_saved_settings_are_saved_and_shown_byte_for_byte(tmp_path: Path) -> None:
    client, config = server(tmp_path)
    response = client.put("/api/v1/settings", json=SAVED_ANSWER)
    assert response.status_code == 200, response.text
    assert list(response.json().items()) == list(SAVED_ANSWER.items())
    assert config.config_file.read_text(encoding="utf-8") == SAVED_FILE
    shown = client.get("/api/v1/settings").json()
    assert list(shown["settings"].items()) == list(SAVED_ANSWER.items())
    assert shown["warnings"] == []


def test_a_setting_the_body_leaves_out_is_saved_at_its_default(tmp_path: Path) -> None:
    """The body of PUT /settings is every saved setting: what it leaves out is the model's
    default, not the saved value."""
    client, config = server(tmp_path)
    save_settings(SAVED, config.config_file)
    response = client.put("/api/v1/settings", json={"language": "en"})
    assert response.status_code == 200, response.text
    assert list(response.json().items()) == list({**DEFAULTS_ANSWER, "language": "en"}.items())
    assert config.config_file.read_text(encoding="utf-8") == DEFAULTS_FILE.replace(
        '"language": ""', '"language": "en"'
    )
    response = client.put("/api/v1/settings", json={})
    assert list(response.json().items()) == list(DEFAULTS_ANSWER.items())
    assert config.config_file.read_text(encoding="utf-8") == DEFAULTS_FILE


@pytest.mark.parametrize("empty", ["", None])
def test_an_empty_output_folder_is_saved_as_none(tmp_path: Path, empty: str | None) -> None:
    client, config = server(tmp_path)
    save_settings(SAVED, config.config_file)
    response = client.put("/api/v1/settings", json={**SAVED_ANSWER, "output_folder": empty})
    assert response.json()["output_folder"] is None
    assert load_settings(config.config_file)[0] == replace(SAVED, output_folder=None)


PUT_REFUSED = [
    *SILENT_REFUSED,
    *HINTS_REFUSED,
    (
        {"footnote_hints": {"en": "N" * 81}},
        refused("footnote_hints.en: String should have at most 80 characters"),
    ),
    (
        {"footnote_hints": {"fr": "Note {number}."}},
        refused("footnote_hints.fr.[key]: Input should be 'en' or 'de'"),
    ),
    (
        {"language": "x y"},
        refused("language must be a tag like 'en' or 'en-GB', got 'x y'"),
    ),
    ({"voice": "nobody"}, refused("unknown voice 'nobody'")),
    (
        {"output_folder": "books"},
        refused("output_folder must be a full path, got 'books'"),
    ),
    ({"speed": 9}, refused("speed must be between 0.5 and 2.0, got 9.0")),
    ({"voice": "nobody", "output_folder": "books"}, refused("unknown voice 'nobody'")),
    (
        {"language": "x y", "output_folder": "books"},
        refused("output_folder must be a full path, got 'books'"),
    ),
    ({"chapters": [1]}, refused("chapters: Extra inputs are not permitted")),
    ({"plugins": False}, refused("plugins: Extra inputs are not permitted")),
    ({"ai_limit": 0.5}, refused("ai_limit: Extra inputs are not permitted")),
    (
        {"ai_model": "gpt"},
        refused("ai_model must be one of claude-opus-5-5, claude-haiku-5-5, got 'gpt'"),
    ),
]


@pytest.mark.parametrize(("body", "answer"), PUT_REFUSED)
def test_a_wrong_saved_setting_is_a_422_with_todays_body_and_saves_nothing(
    tmp_path: Path, body: dict[str, Any], answer: dict[str, str]
) -> None:
    client, config = server(tmp_path)
    save_settings(SAVED, config.config_file)
    response = client.put("/api/v1/settings", json={**SAVED_ANSWER, **body})
    assert (response.status_code, response.json()) == (422, answer)
    assert config.config_file.read_text(encoding="utf-8") == SAVED_FILE


# ---- the voice preview ----------------------------------------------------------------------


@pytest.fixture
def installed(monkeypatch: pytest.MonkeyPatch) -> None:
    """The voice files count as installed (the fake voice needs none)."""
    monkeypatch.setattr(api, "missing_files", lambda folder: [])


@pytest.mark.usefixtures("installed")
def test_the_preview_ignores_the_saved_settings_and_shows_its_own(tmp_path: Path) -> None:
    client, config = server(tmp_path, voice=lambda models: FakeVoice().source())
    save_settings(SAVED, config.config_file)
    response = client.post("/api/v1/voices/preview", json={})
    assert response.status_code == 202, response.text
    board = response.json()["settings"]
    assert list(board.items()) == [("voice", ""), ("speed", 1.0), ("letter_pace", "normal")]
    wait(client, response.json()["id"])
    body = {"voice": "af_heart", "speed": 2, "letter_pace": "slower"}
    response = client.post("/api/v1/voices/preview", json=body)
    board = response.json()["settings"]
    assert list(board.items()) == [("voice", "af_heart"), ("speed", 2.0), ("letter_pace", "slower")]


@pytest.mark.usefixtures("installed")
@pytest.mark.parametrize(
    ("body", "answer"),
    [
        ({"voice": "nobody"}, refused("unknown voice 'nobody'")),
        ({"speed": 9}, refused("speed must be between 0.5 and 2.0, got 9.0")),
        ({"voice": "nobody", "speed": 9}, refused("unknown voice 'nobody'")),
        ({"language": "en"}, refused("language: Extra inputs are not permitted")),
    ],
)
def test_a_wrong_preview_choice_is_a_422_with_todays_body(
    tmp_path: Path, body: dict[str, Any], answer: dict[str, str]
) -> None:
    client, _ = server(tmp_path, voice=lambda models: FakeVoice().source())
    response = client.post("/api/v1/voices/preview", json=body)
    assert (response.status_code, response.json()) == (422, answer)
