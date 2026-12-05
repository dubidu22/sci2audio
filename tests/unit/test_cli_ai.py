"""`--ai`, `--ai-model` and `--ai-limit` on the command line (#1658): the AI chooser runs
only for a command that names it, `script` shows what asking would cost and sends nothing,
`convert` asks within the limit and says what it spent. Every decider is a fake; nothing
opens a connection and no key is read."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from chooser_helpers import Brackets, FakeDecider, MemoryKeys
from cli_helpers import Cli, FakeSource

from sci2audio.app import JobSettings, save_settings
from sci2audio.app.chooser import DeciderSource, Reply
from sci2audio.app.claude import claude_source
from sci2audio.app.cost import CHEAPER_MODEL, DEFAULT_MODEL, PRICES_DATE, Usage
from sci2audio.cli import CliEnv
from sci2audio.testing import no_network

BOOK = (
    "# Alpha\n\nWe met again (Summer, 2019) at the lake. It was warm.\n\n"
    "# Beta\n\nThey left early (Winter, 2020) for the hills.\n"
)
# big enough that one request uses up a limit of a few cents
COSTLY = Usage(5000, 1000, requests=1)
STORED = "sk-ant-test-2718281828-stored-in-settings"  # made up: no key of anyone


@pytest.fixture(autouse=True)
def _offline() -> Iterator[None]:
    with no_network() as attempts:
        yield
    assert attempts == []


@pytest.fixture
def source(tmp_path: Path) -> Path:
    path = tmp_path / "in" / "book.md"
    path.parent.mkdir(parents=True)
    path.write_text(BOOK, encoding="utf-8", newline="\n")
    return path


def cli_with(tmp_path: Path, decider: FakeDecider | None = None, **more: Any) -> Cli:
    fake = FakeSource(decider or FakeDecider("b"), more.pop("missing", ""))
    return Cli(tmp_path, steps=[Brackets()], decider=fake, **more)


def calls(cli: Cli) -> int:
    assert cli.decider is not None
    assert isinstance(cli.decider.decider, FakeDecider)
    return len(cli.decider.decider.calls)


def one_request_per_question(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sci2audio.app.chooser.QUESTIONS_PER_REQUEST", 1)


def record(cli: Cli, source: Path) -> dict[str, Any]:
    return json.loads((cli.work(source) / "audio.json").read_text(encoding="utf-8"))


# --- the chooser runs only for a command that names it -----------------------------------


@pytest.mark.parametrize("command", ["script", "convert"])
def test_without_the_option_a_saved_switch_asks_nothing(
    tmp_path: Path, source: Path, command: str
) -> None:
    cli = cli_with(tmp_path)
    save_settings(JobSettings(ai=True, ai_model=CHEAPER_MODEL), cli.config)
    result = cli(command, source, "-o", tmp_path / "out", "--language", "en")
    assert result.code == 0, result.err
    assert calls(cli) == 0
    assert cli.decider is not None
    assert cli.decider.made == []
    assert "AI" not in result.out + result.err
    assert not (cli.work(source) / "choices.json").exists()


def test_the_real_environment_is_the_only_one_with_the_real_source(tmp_path: Path) -> None:
    assert CliEnv.__dataclass_fields__["decider"].default is None
    assert Cli(tmp_path).make_env(None, None).decider is None  # type: ignore[arg-type]
    real = CliEnv.real().decider
    assert isinstance(real, DeciderSource)
    assert real.host


# --- the key stored in Settings (#1689) ---------------------------------------------------


class StoredKey:
    """The real source on an empty environment, with a key store in memory."""

    def __init__(self, keys: MemoryKeys) -> None:
        self.keys = keys
        self.made: list[str] = []

    def source(self) -> DeciderSource:
        return claude_source({}, self.keys)


@pytest.mark.parametrize("command", ["script", "convert"])
def test_a_command_without_ai_never_looks_in_the_store(
    tmp_path: Path, source: Path, command: str
) -> None:
    keys = MemoryKeys(STORED)
    cli = Cli(tmp_path, steps=[Brackets()], decider=StoredKey(keys))  # type: ignore[arg-type]
    save_settings(JobSettings(ai=True), cli.config)  # the saved switch alone opens nothing
    result = cli(command, source, "-o", tmp_path / "out", "--language", "en")
    assert result.code == 0, result.err
    assert keys.calls == []


def test_with_ai_the_stored_key_is_found(tmp_path: Path, source: Path) -> None:
    keys = MemoryKeys(STORED)
    cli = Cli(tmp_path, steps=[Brackets()], decider=StoredKey(keys))  # type: ignore[arg-type]
    flags = ("-o", tmp_path / "out", "--language", "en", "--ai", "--ai-limit", "0")
    result = cli("convert", source, *flags)  # a limit of zero: nothing is sent
    assert result.code == 0, result.err
    assert "get" in keys.calls
    assert "no key" not in result.err
    assert STORED not in result.out + result.err


def test_a_store_that_fails_is_no_key_and_its_words_are_not_printed(
    tmp_path: Path, source: Path
) -> None:
    keys = MemoryKeys(STORED, failing="keychain locked: sk-ant-from-the-error")
    cli = Cli(tmp_path, steps=[Brackets()], decider=StoredKey(keys))  # type: ignore[arg-type]
    result = cli("convert", source, "-o", tmp_path / "out", "--language", "en", "--ai")
    assert result.code == 0, result.err
    assert "warning: no key in ANTHROPIC_API_KEY or in the system keychain" in result.err
    assert "keychain locked" not in result.out + result.err
    assert "sk-ant-from-the-error" not in result.out + result.err


# --- script: the figures, and nothing sent ------------------------------------------------


def test_script_shows_what_asking_would_cost_and_sends_nothing(
    tmp_path: Path, source: Path
) -> None:
    cli = cli_with(tmp_path)
    result = cli("script", source, "-o", tmp_path / "out", "--language", "en", "--ai")
    assert result.code == 0, result.err
    assert calls(cli) == 0
    assert cli.decider is not None
    assert cli.decider.made == []
    line = next(line for line in result.out.splitlines() if line.startswith("AI: "))
    assert line == (
        "AI: 2 unsure spots, 0 already decided; Claude Opus 5.5 about $0.01, proposed limit "
        f"$0.10; Claude Haiku 5.5 under $0.01 (prices of {PRICES_DATE})"
    )
    assert "warning" not in result.err
    assert not (cli.work(source) / "choices.json").exists()


def test_script_names_the_model_chosen_first(tmp_path: Path, source: Path) -> None:
    cli = cli_with(tmp_path)
    result = cli(
        "script",
        source,
        "-o",
        tmp_path / "out",
        "--language",
        "en",
        "--ai",
        "--ai-model",
        CHEAPER_MODEL,
    )
    assert result.code == 0, result.err
    assert "; Claude Haiku 5.5 under $0.01, proposed limit $0.10; Claude Opus 5.5 about" in (
        result.out
    )


# --- convert ------------------------------------------------------------------------------


def test_convert_proposes_a_limit_asks_and_says_what_it_spent(tmp_path: Path, source: Path) -> None:
    cli = cli_with(tmp_path)
    result = cli("convert", source, "-o", tmp_path / "out", "--language", "en", "--ai")
    assert result.code == 0, result.err
    assert calls(cli) == 1
    assert cli.decider is not None
    assert cli.decider.made == [DEFAULT_MODEL]
    err = result.err.splitlines()
    assert "Deciding unsure spots with AI ..." in err
    assert "AI: 2 unsure spots, Claude Opus 5.5, about $0.01; limit $0.10 (proposed)" in err
    assert "AI: 2 of 2 decided, 120 tokens, under $0.01 of $0.10" in err
    assert err.index("AI: 2 of 2 decided, 120 tokens, under $0.01 of $0.10") < err.index(
        "Loading the voice ..."
    )
    assert "warning" not in result.err
    assert (
        f"AI: 2 decided, 120 tokens, under $0.01 (estimate, prices of {PRICES_DATE})"
        in result.out.splitlines()
    )
    assert record(cli, source)["ai"]["limit"] == 0.1
    # option b keeps the brackets: the voice says them
    assert any("Summer, 2019" in text for text in cli.voice.texts)


def test_a_second_convert_asks_nothing_and_says_so(tmp_path: Path, source: Path) -> None:
    cli = cli_with(tmp_path)
    assert cli("convert", source, "-o", tmp_path / "out", "--language", "en", "--ai").code == 0
    result = cli(
        "convert", source, "-o", tmp_path / "out", "--language", "en", "--ai", "--overwrite"
    )
    assert result.code == 0, result.err
    assert calls(cli) == 1
    assert "AI: 2 unsure spots, all decided before; nothing was sent" in result.out.splitlines()
    assert "AI:" not in result.err


def test_the_live_line_is_rewritten_in_place(tmp_path: Path, source: Path) -> None:
    cli = cli_with(tmp_path, live=True)
    result = cli("convert", source, "-o", tmp_path / "out", "--language", "en", "--ai")
    assert result.code == 0, result.err
    assert "\nAI: 2 unsure spots, Claude Opus 5.5, about $0.01; limit $0.10 (proposed)\n" in (
        result.err
    )
    assert "\rAI: 2 of 2 decided, 120 tokens, under $0.01 of $0.10" in result.err


def test_quiet_shows_no_progress_of_the_chooser_but_the_result(
    tmp_path: Path, source: Path
) -> None:
    cli = cli_with(tmp_path)
    result = cli("convert", source, "-o", tmp_path / "out", "--language", "en", "--ai", "-q")
    assert result.code == 0, result.err
    assert result.err == ""
    assert "AI: 2 decided" in result.out


def test_a_limit_below_the_proposal_names_the_cheaper_model(
    tmp_path: Path, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    one_request_per_question(monkeypatch)
    cli = cli_with(tmp_path, FakeDecider("b", usage=lambda questions: COSTLY))
    result = cli(
        "convert", source, "-o", tmp_path / "out", "--language", "en", "--ai", "--ai-limit", "0.03"
    )
    assert result.code == 0, result.err
    assert calls(cli) == 1  # of the two the proposed limit would have let through
    err = result.err.splitlines()
    assert "AI: 2 unsure spots, Claude Opus 5.5, about $0.01; limit $0.03 (proposed: $0.10)" in err
    assert (
        "sci2audio: warning: The AI chooser stopped at its spending limit of $0.03: 1 unsure "
        "spot was not asked about and is read as the rules decide."
    ) in err
    assert (
        "sci2audio: warning: with this limit not every unsure spot is decided by Claude Opus "
        "5.5; Claude Haiku 5.5 would cost under $0.01 (--ai-model claude-haiku-5-5)"
    ) in err
    assert (
        f"AI: 1 decided, 6,000 tokens, about $0.04 (estimate, prices of {PRICES_DATE})"
        in result.out.splitlines()
    )
    assert record(cli, source)["ai"]["stopped"] == "limit"


def test_a_limit_too_low_for_any_request_still_says_what_was_planned(
    tmp_path: Path, source: Path
) -> None:
    cli = cli_with(tmp_path)
    result = cli(
        "convert", source, "-o", tmp_path / "out", "--language", "en", "--ai", "--ai-limit", "0"
    )
    assert result.code == 0, result.err
    assert calls(cli) == 0
    err = result.err.splitlines()
    assert "AI: 2 unsure spots, Claude Opus 5.5, about $0.01; limit $0.00 (proposed: $0.10)" in err
    assert "Deciding unsure spots with AI ..." not in err
    assert any("stopped at its spending limit of $0.00: 2 unsure spots" in line for line in err)
    assert "AI: 0 decided, 0 tokens, $0.00" in result.out


def test_the_cheaper_model_is_not_recommended_to_itself(tmp_path: Path, source: Path) -> None:
    cli = cli_with(tmp_path)
    flags = ("--language", "en", "--ai", "--ai-model", CHEAPER_MODEL, "--ai-limit", "0")
    result = cli("convert", source, "-o", tmp_path / "out", *flags)
    assert result.code == 0, result.err
    assert "Claude Haiku 5.5, under $0.01; limit $0.00 (proposed: $0.10)" in result.err
    assert "--ai-model" not in result.err


@pytest.mark.parametrize(
    ("missing", "words", "remedy"),
    [
        ("key", "no key in ANTHROPIC_API_KEY or in the system keychain", "set the key"),
        ("library", "the ai extra is not installed", "install the ai extra"),
    ],
)
def test_without_a_key_or_the_library_the_rules_decide(
    tmp_path: Path, source: Path, missing: str, words: str, remedy: str
) -> None:
    cli = cli_with(tmp_path, missing=missing)
    result = cli("convert", source, "-o", tmp_path / "out", "--language", "en", "--ai")
    assert result.code == 0, result.err
    assert calls(cli) == 0
    assert cli.decider is not None
    assert cli.decider.made == []
    warnings = [line for line in result.err.splitlines() if "warning" in line]
    assert warnings == [
        f"sci2audio: warning: {words}: the AI chooser sends no request and the rules decide "
        f"the unsure spots that have no stored answer; to have them asked, {remedy} and run "
        "again, with --overwrite once this run has finished its audiobook (`sci2audio script "
        "--ai` shows how many there are without making audio)"
    ]
    assert result.err.index("warning") < result.err.index("Reading the file")
    assert "AI: 0 decided, 0 tokens, $0.00" in result.out
    # the rule removes the brackets
    assert not any("Summer, 2019" in text for text in cli.voice.texts)


def test_what_the_warning_advises_gets_the_spots_asked(tmp_path: Path, source: Path) -> None:
    cli = cli_with(tmp_path, missing="key")
    flags = ("-o", tmp_path / "out", "--language", "en", "--ai")
    assert cli("convert", source, *flags).code == 0
    counted = cli("script", source, *flags)
    assert counted.code == 0, counted.err
    assert "AI: 2 unsure spots, 0 already decided" in counted.out
    assert cli.decider is not None
    cli.decider.missing = ""
    # the finished audiobook is refused before anything is asked: the key alone is not enough
    refused = cli("convert", source, *flags)
    assert refused.code == 7
    assert calls(cli) == 0
    asked = cli("convert", source, *flags, "--overwrite")
    assert asked.code == 0, asked.err
    assert calls(cli) == 1
    assert "AI: 2 of 2 decided" in asked.err


def test_an_environment_without_a_source_is_one_without_a_key(tmp_path: Path, source: Path) -> None:
    cli = Cli(tmp_path, steps=[Brackets()])
    result = cli("convert", source, "-o", tmp_path / "out", "--language", "en", "--ai")
    assert result.code == 0, result.err
    assert (
        "warning: no key in ANTHROPIC_API_KEY or in the system keychain: the AI chooser sends "
        "no request" in result.err
    )


@pytest.mark.parametrize(
    ("failure", "words"),
    [
        (Reply({}, failure="key", stop=True), "stopped because the API key was refused"),
        (RuntimeError("boom"), "stopped because a request failed"),
    ],
)
def test_a_failing_service_leaves_the_spots_to_the_rules(
    tmp_path: Path, source: Path, failure: object, words: str
) -> None:
    cli = cli_with(tmp_path, FakeDecider("b", {1: failure}))
    result = cli("convert", source, "-o", tmp_path / "out", "--language", "en", "--ai")
    assert result.code == 0, result.err
    assert calls(cli) == 1
    assert (
        f"sci2audio: warning: The AI chooser {words}: 2 unsure spots were not asked about "
        "and are read as the rules decide."
    ) in result.err.splitlines()
    assert "AI: 0 decided, 0 tokens, $0.00" in result.out
    assert "Traceback" not in result.err


def test_with_script_the_second_run_asks_nothing_and_the_report_has_the_rows(
    tmp_path: Path, source: Path
) -> None:
    cli = cli_with(tmp_path)
    out = tmp_path / "out"
    result = cli("convert", source, "-o", out, "--language", "en", "--ai", "--with-script")
    assert result.code == 0, result.err
    assert calls(cli) == 1
    assert cli.decider is not None
    assert cli.decider.made == [DEFAULT_MODEL]
    report = json.loads((out / "book.report.json").read_text(encoding="utf-8"))
    assert [row["by"] for row in report["chooser"]["rows"]] == ["ai", "ai"]
    assert report["chooser"]["to_ask"] == 0
    assert "Summer, 2019" in (out / "book.script.txt").read_text(encoding="utf-8")
    assert "no API key" not in (out / "book.report.md").read_text(encoding="utf-8")
    assert sum(line.startswith("AI: ") for line in result.out.splitlines()) == 1


def test_chapters_added_with_kept_settings_but_without_the_option_ask_nothing(
    tmp_path: Path, source: Path
) -> None:
    cli = cli_with(tmp_path)
    out = ("-o", tmp_path / "out", "--language", "en")
    assert cli("convert", source, *out, "--chapters", "1", "--ai").code == 0
    assert calls(cli) == 1
    result = cli("convert", source, *out, "--chapters", "2", "--keep-settings")
    assert result.code == 0, result.err
    assert calls(cli) == 1
    assert (
        "sci2audio: warning: the audiobook's other chapters were made with the AI chooser; "
        "without --ai it asks nothing, so 1 unsure spot of this run is read as the rules decide"
    ) in result.err.splitlines()
    assert "AI: 0 decided, 0 tokens, $0.00" in result.out


# --- usage ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("argv", "words"),
    [
        (("script", "--ai-model", CHEAPER_MODEL), "--ai-model is for a run with --ai"),
        (("convert", "--ai-model", CHEAPER_MODEL), "--ai-model is for a run with --ai"),
        (("convert", "--ai-limit", "1"), "--ai-limit is for a run with --ai"),
        (("convert", "--ai", "--ai-limit", "-1"), "--ai-limit"),
        (("convert", "--ai", "--ai-limit", "nan"), "--ai-limit"),
        (("convert", "--ai", "--ai-limit", "inf"), "--ai-limit"),
        (("convert", "--ai", "--ai-limit", "proposed"), "--ai-limit"),
        (("convert", "--ai", "--ai-limit", "a lot"), "--ai-limit"),
        (("convert", "--ai", "--ai-model", "claude-nobody-1"), "--ai-model"),
        (("script", "--ai", "--ai-limit", "1"), "--ai-limit"),
    ],
)
def test_usage_errors(tmp_path: Path, source: Path, argv: tuple[str, ...], words: str) -> None:
    cli = cli_with(tmp_path)
    result = cli(argv[0], source, "-o", tmp_path / "out", "--language", "en", *argv[1:])
    assert result.code == 2
    assert words in result.err
    assert calls(cli) == 0
    assert not (tmp_path / "out").exists()
