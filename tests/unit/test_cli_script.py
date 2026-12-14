"""`sci2audio script` (#72, WI-03): the files, the chapter list, the options, and the
settings file read as defaults but never written (D-213, D-214, D-215, D-216)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from importlib.metadata import EntryPoint
from pathlib import Path

import pytest
from cli_helpers import CORPUS, SEABORN, Cli, files_in, small_pdf
from pdf_maker import Mark, Text, image_only_pdf, joined_pdf, make_pdf, outlined_pdf, twin_pdf
from syrupy.assertion import SnapshotAssertion
from test_app_job import TWIN_LINES
from test_layout_language import ENGLISH, GERMAN

from sci2audio.app import JobSettings, run_script_job
from sci2audio.cli import chapter_numbers
from sci2audio.extraction.pdf import OUTLINE_DEPTH
from sci2audio.textprep import Category, installed_steps
from sci2audio.textprep.plugins import PLUGIN_GROUP

TIME_MACHINE = CORPUS / "epub" / "wells-the-time-machine.epub"

SCRIPT_FILES = [
    "joss2021-waskom-seaborn.report.json",
    "joss2021-waskom-seaborn.report.md",
    "joss2021-waskom-seaborn.script.txt",
]


@pytest.fixture
def cli(tmp_path: Path) -> Cli:
    return Cli(tmp_path)


def report(folder: Path, name: str = "joss2021-waskom-seaborn") -> dict:
    return json.loads((folder / f"{name}.report.json").read_text(encoding="utf-8"))


def test_writes_the_same_files_as_the_script_job(cli: Cli, tmp_path: Path) -> None:
    result = cli("script", SEABORN, "-o", tmp_path / "out", "--ignore-settings")
    assert result.code == 0, result.err
    assert files_in(tmp_path / "out") == SCRIPT_FILES
    run_script_job(SEABORN, JobSettings(output_folder=tmp_path / "job"), tmp_path / "job-work")
    for name in SCRIPT_FILES:
        assert (tmp_path / "out" / name).read_text(encoding="utf-8") == (
            tmp_path / "job" / name
        ).read_text(encoding="utf-8")
    assert (cli.work(SEABORN) / "job.json").is_file()  # the work folder of D-216


def test_prints_the_chapters_to_choose_from(
    cli: Cli, tmp_path: Path, snapshot: SnapshotAssertion
) -> None:
    result = cli("script", SEABORN, "-o", tmp_path, "-q")
    assert result.code == 0
    assert result.err == ""  # -q: no progress
    # the snapshot pins what layout and the chapter rules decide (numbers, marks, titles,
    # the reference-list note); sentence and edit counts change with every text step, so
    # they are checked here as positive numbers and left out of the snapshot
    chapters, edits = result.out.split("Wrote:")[0].split("Edits that change what is heard:\n")
    counts = [int(n) for n in re.findall(r"(\d+) sentences", chapters)]
    assert len(counts) == 6
    assert all(n > 0 for n in counts)
    assert re.sub(r"\d+ sentences", "N sentences", chapters) == snapshot
    assert edits.splitlines()[0].startswith("  Page furniture: ")
    for name in SCRIPT_FILES:
        assert str(tmp_path / name) in result.out


def test_progress_lines_without_a_terminal(cli: Cli, tmp_path: Path) -> None:
    result = cli("script", SEABORN, "-o", tmp_path)
    assert result.err.splitlines() == [
        "Reading the file ...",
        "Reading page 1 of 4",  # the PDF's pages as they are read (#343)
        "Reading page 2 of 4",
        "Reading page 3 of 4",
        "Reading page 4 of 4",
        "Finding the reading order ...",
        "Preparing the text ...",
        "Writing the script and the report ...",
    ]


def test_progress_on_a_terminal_is_one_line(tmp_path: Path) -> None:
    result = Cli(tmp_path, live=True)("script", SEABORN, "-o", tmp_path)
    assert result.code == 0
    assert result.err.count("\n") == 1
    assert result.err.endswith("\n")
    assert result.err.count("\r") == 8  # four phases and four pages (#343)
    assert "\rReading page 4 of 4" in result.err


def test_files_go_next_to_the_file_by_default(cli: Cli, tmp_path: Path) -> None:
    source = tmp_path / "in" / SEABORN.name
    source.parent.mkdir()
    shutil.copy(SEABORN, source)
    assert cli("script", source, "-q").code == 0
    assert files_in(source.parent) == sorted([SEABORN.name, *SCRIPT_FILES])


@pytest.mark.parametrize(
    ("chosen", "indices"),
    [("2", [1]), ("1,3-4", [0, 2, 3]), ("all", [0, 1, 2, 3, 4, 5, 6])],
)
def test_chapters_are_counted_from_one(
    cli: Cli, tmp_path: Path, chosen: str, indices: list[int]
) -> None:
    assert cli("script", SEABORN, "-o", tmp_path, "-q", "--chapters", chosen).code == 0
    data = report(tmp_path)
    assert data["settings"]["chapters"] == indices
    assert [c["index"] for c in data["chapters"] if c["selected"]] == indices


def test_a_chapter_the_document_lacks_is_a_warning_in_its_own_numbers(
    cli: Cli, tmp_path: Path
) -> None:
    result = cli("script", SEABORN, "-o", tmp_path, "-q", "--chapters", "1,9")
    assert result.code == 0
    assert result.err == (
        "sci2audio: warning: there is no chapter 9 (the document has chapters 1 to 7); ignored\n"
    )
    # the report itself has no other kind of warning, so the cli's own line replaces it
    assert len(report(tmp_path)["warnings"]) == 1


@pytest.mark.parametrize(
    ("text", "indices"),
    [
        ("1", (0,)),
        (" 2 , 4-5 ", (1, 3, 4)),
        ("3-3", (2,)),
        ("ALL", None),
        ("3,1-2", (2, 0, 1)),  # the order given (#119)
        ("2,1,2", (1, 0)),  # each chapter once, where first named
    ],
)
def test_chapter_numbers(text: str, indices: tuple[int, ...] | None) -> None:
    assert chapter_numbers(text) == indices


@pytest.mark.parametrize("text", ["0", "3-1", "x", "1,,2", "-2", "1-", "1-99999"])
def test_bad_chapter_numbers_are_a_usage_error(cli: Cli, tmp_path: Path, text: str) -> None:
    result = cli("script", SEABORN, "-o", tmp_path, "--chapters", text)
    assert result.code == 2
    assert "argument --chapters" in result.err
    assert files_in(tmp_path) == []


def test_categories_switch_on_and_off(cli: Cli, tmp_path: Path) -> None:
    result = cli(
        "script",
        SEABORN,
        "-o",
        tmp_path,
        "-q",
        "--off",
        "citations,links",
        "--on",
        "footnote-texts",
    )
    assert result.code == 0
    assert report(tmp_path)["settings"]["switched_off"] == ["citations", "links"]


def test_an_unknown_category_lists_the_known_ones(cli: Cli, tmp_path: Path) -> None:
    result = cli("script", SEABORN, "--off", "maths")
    assert result.code == 2
    assert "unknown category 'maths'" in result.err
    assert all(category.value in result.err for category in Category)


def test_the_same_category_on_and_off_is_a_usage_error(cli: Cli, tmp_path: Path) -> None:
    result = cli("script", SEABORN, "-o", tmp_path, "--on", "citations", "--off", "citations")
    assert (result.code, result.err) == (
        2,
        "sci2audio: citations: switched both on and off; choose one\n",
    )
    assert files_in(tmp_path) == []


# ---- --skip-silently (#2330, spec #2294 decision 17) -----------------------------------------

KINDS = ["formulas", "tables-and-figures", "code"]


def with_items(folder: Path) -> Path:
    """A Markdown file with a table, a code block and a formula, prose between them."""
    source = folder / "in" / "note.md"
    source.parent.mkdir()
    source.write_text(
        "# One\n\nThe scores follow.\n\n| Group | Mean |\n|---|---|\n| A | 1.2 |\n\n"
        "The program follows.\n\n```\nprint(1)\n```\n\n"
        "# Two\n\nThe law follows.\n\n$$E = mc^2$$\n\nIt holds.\n",
        encoding="utf-8",
    )
    return source


@pytest.mark.parametrize(
    "flags",
    [
        ("--skip-silently", "formulas,Tables-and-Figures", "--skip-silently", "code"),
        ("--skip-silently", "formulas, tables-and-figures,code"),
    ],
)
def test_skip_silently_takes_the_three_notice_kinds(
    cli: Cli, tmp_path: Path, flags: tuple[str, ...]
) -> None:
    result = cli("script", with_items(tmp_path), "-o", tmp_path, "-q", *flags)
    assert result.code == 0, result.err
    assert report(tmp_path, "note")["settings"]["skipped_silently"] == sorted(KINDS)


@pytest.mark.parametrize("command", ["script", "convert"])
@pytest.mark.parametrize("name", ["citations", "code,links", "maths", ""])
def test_skip_silently_refuses_any_other_category_and_lists_the_three(
    cli: Cli, tmp_path: Path, command: str, name: str
) -> None:
    result = cli(command, SEABORN, "-o", tmp_path / "out", "--skip-silently", name)
    assert result.code == 2
    refused = name.removeprefix("code,")
    assert result.err.endswith(
        f"argument --skip-silently: {refused!r} cannot be skipped silently; the categories "
        "that can are: formulas, tables-and-figures, code\n"
    )
    assert files_in(tmp_path / "out") == []


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("saved", ["said", "printed", "silent"])
def test_each_flag_makes_its_choice_over_the_saved_one(
    cli: Cli, tmp_path: Path, kind: str, saved: str
) -> None:
    """Say it is skipped, Read as printed and Skip silently, whatever is saved; the choices
    saved for the other kinds stay."""
    others = [other for other in KINDS if other != kind]
    off, silent = [others[0]], [others[1]]
    chosen = {
        "said": (off, silent),
        "printed": ([*off, kind], silent),
        "silent": (off, [*silent, kind]),
    }
    text = write_settings(
        cli,
        {"version": 1, "switched_off": chosen[saved][0], "skipped_silently": chosen[saved][1]},
    )
    source = with_items(tmp_path)
    for flag, choice in (("--on", "said"), ("--off", "printed"), ("--skip-silently", "silent")):
        out = tmp_path / flag
        result = cli("script", source, "-o", out, "-q", flag, kind)
        assert result.code == 0, result.err
        assert "ignored" not in result.err  # the saved choices were all taken
        settings = report(out, "note")["settings"]
        assert (settings["switched_off"], settings["skipped_silently"]) == (
            sorted(chosen[choice][0]),
            sorted(chosen[choice][1]),
        )
    assert cli.config.read_text(encoding="utf-8") == text  # never written (D-213)


@pytest.mark.parametrize(
    ("flags", "message"),
    [
        (
            ("--on", "code,formulas", "--skip-silently", "formulas,code"),
            "code, formulas: switched on and skipped silently; choose one",
        ),
        (
            ("--off", "code,links", "--skip-silently", "code"),
            "code: switched off and skipped silently; choose one",
        ),
        (
            ("--on", "code", "--off", "code", "--skip-silently", "code"),
            "code: switched both on and off; choose one",
        ),
    ],
)
def test_one_category_in_two_of_the_three_flags_is_a_usage_error(
    cli: Cli, tmp_path: Path, flags: tuple[str, ...], message: str
) -> None:
    result = cli("script", SEABORN, "-o", tmp_path, *flags)
    assert (result.code, result.err) == (2, f"sci2audio: {message}\n")
    assert files_in(tmp_path) == []


def test_a_kind_skipped_silently_has_no_notice_and_is_reported_as_left_out(
    cli: Cli, tmp_path: Path
) -> None:
    source = with_items(tmp_path)

    def script(name: str, *flags: str) -> tuple[str, str]:
        result = cli("script", source, "-o", tmp_path / name, "-q", *flags)
        assert result.code == 0, result.err
        assert not cli.config.exists()  # a run without a settings file makes none
        return (tmp_path / name / "note.script.txt").read_text(encoding="utf-8"), result.out

    said, _ = script("said")
    silent, _ = script("silent", "--skip-silently", "tables-and-figures")
    assert "A table is skipped." in said
    assert "table is skipped" not in silent
    assert "Group" not in silent  # nor is it read as printed
    for spoken in ("The scores follow.", "The program follows.", "A formula is skipped."):
        assert spoken in silent
    data = report(tmp_path / "silent", "note")
    (table,) = [edit for edit in data["edits"] if edit["category"] == "tables-and-figures"]
    assert (table["status"], table["said"]) == ("skipped-silently", "")
    assert "Group" in table["original"]
    assert data["counts"]["tables-and-figures"]["skipped_silently"] == 1


def test_the_printed_summary_names_what_the_read_chapters_skip_silently(
    cli: Cli, tmp_path: Path
) -> None:
    flags = ("--skip-silently", "formulas,tables-and-figures")
    result = cli("script", with_items(tmp_path), "-o", tmp_path, "-q", "--chapters", "1", *flags)
    edits = result.out.split("Edits that change what is heard:\n")[1].split("Wrote:")[0]
    # the formula is in the chapter not read; the code block has its notice
    assert edits == "  Tables and figures: 1 skipped silently\n  Code blocks: 1\n"


def test_a_bad_language_tag_is_a_usage_error(cli: Cli, tmp_path: Path) -> None:
    result = cli("script", SEABORN, "-o", tmp_path, "--language", "English")
    assert result.code == 2
    assert "language must be a tag" in result.err


def test_existing_files_are_kept_without_overwrite(cli: Cli, tmp_path: Path) -> None:
    assert cli("script", SEABORN, "-o", tmp_path, "-q").code == 0
    (tmp_path / SCRIPT_FILES[2]).write_text("mine", encoding="utf-8")
    result = cli("script", SEABORN, "-o", tmp_path, "-q")
    assert result.code == 7
    assert "add --overwrite" in result.err
    assert (tmp_path / SCRIPT_FILES[2]).read_text(encoding="utf-8") == "mine"
    assert cli("script", SEABORN, "-o", tmp_path, "-q", "--overwrite").code == 0
    assert (tmp_path / SCRIPT_FILES[2]).read_text(encoding="utf-8") != "mine"


def write_settings(cli: Cli, data: dict) -> str:
    cli.config.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data)
    cli.config.write_text(text, encoding="utf-8")
    return text


def test_the_settings_file_gives_the_defaults(cli: Cli, tmp_path: Path) -> None:
    saved = tmp_path / "saved"
    text = write_settings(
        cli, {"version": 1, "switched_off": ["citations"], "output_folder": str(saved)}
    )
    assert cli("script", SEABORN, "-q").code == 0
    assert report(saved)["settings"]["switched_off"] == ["citations"]
    assert cli.config.read_text(encoding="utf-8") == text  # never written (D-213)


def test_options_override_the_settings_file(cli: Cli, tmp_path: Path) -> None:
    write_settings(cli, {"version": 1, "switched_off": ["citations"], "output_folder": "x"})
    assert cli("script", SEABORN, "-q", "-o", tmp_path, "--on", "citations").code == 0
    assert report(tmp_path)["settings"]["switched_off"] == []


def test_ignore_settings_uses_the_built_in_defaults(cli: Cli, tmp_path: Path) -> None:
    write_settings(cli, {"version": 1, "switched_off": ["citations"]})
    assert cli("script", SEABORN, "-q", "-o", tmp_path, "--ignore-settings").code == 0
    assert report(tmp_path)["settings"]["switched_off"] == ["footnote-texts"]


def test_a_broken_settings_file_only_warns(cli: Cli, tmp_path: Path) -> None:
    cli.config.parent.mkdir(parents=True)
    cli.config.write_text("{not json", encoding="utf-8")
    result = cli("script", SEABORN, "-q", "-o", tmp_path)
    assert result.code == 0
    assert result.err.startswith("sci2audio: warning: the settings file is damaged")
    assert cli.config.read_text(encoding="utf-8") == "{not json"


def test_no_settings_file_is_made(cli: Cli, tmp_path: Path) -> None:
    assert cli("script", SEABORN, "-q", "-o", tmp_path).code == 0
    assert not cli.config.exists()


def test_the_work_folder_option(cli: Cli, tmp_path: Path) -> None:
    work = tmp_path / "mine"
    assert cli("script", SEABORN, "-q", "-o", tmp_path, "--work-folder", work).code == 0
    assert (work / "job.json").is_file()
    assert not cli.work(SEABORN).exists()


def test_a_small_pdf(cli: Cli, tmp_path: Path) -> None:
    source = small_pdf(tmp_path / "in")
    result = cli("script", source, "-q")
    assert result.code == 0, result.err
    script = (source.parent / "note.script.txt").read_text(encoding="utf-8")
    assert "A short note." in script


GUESSED = (
    "sci2audio: warning: old notes.txt is not saved as UTF-8; it was read as Windows-1252, "
    "a guess. If letters look wrong, save it as UTF-8 and open it again.\n"
)


def test_a_text_file_read_by_a_guessed_encoding_is_named(cli: Cli, tmp_path: Path) -> None:
    """D-346: the report says so, and so does the command line."""
    source = tmp_path / "old notes.txt"
    source.write_bytes("Café notes in an old file.\n".encode("cp1252"))
    result = cli("script", source, "-o", tmp_path / "out", "-q")
    assert result.code == 0, result.err
    assert GUESSED in result.err
    plain = tmp_path / "notes.txt"
    plain.write_text("Café notes in UTF-8.\n", encoding="utf-8")
    result = cli("script", plain, "-o", tmp_path / "out2", "-q")
    assert result.code == 0, result.err
    assert "UTF-8" not in result.err  # (four words don't tell their language: D-495 warns)


def test_a_scanned_page_is_named(cli: Cli, tmp_path: Path) -> None:
    """#186: the command line prints the report's warning for a page of pictures only."""
    plain = make_pdf(
        [Text("A plain line of English text that reads well.", 72, 100 + 14 * k) for k in range(8)]
    )
    source = tmp_path / "scans.pdf"
    source.write_bytes(joined_pdf(plain, image_only_pdf()))
    result = cli("script", source, "-o", tmp_path / "out", "-q", "--language", "en")
    assert result.code == 0, result.err
    assert (
        "sci2audio: warning: Page 2 holds no text, only pictures (a scanned page?), so nothing "
        "on it is read.\n"
    ) in result.err


SCANNED = (
    "sci2audio: warning: Page 3 holds no text, only pictures (a scanned page?), so nothing on "
    "it is read.\n"
)
RECOGNISED = (
    "sci2audio: warning: The text of page 2 was recognised from the shapes of its letters: the "
    "PDF's fonts give glyph numbers there instead of letters. The recognised text may hold "
    "mistakes.\n"
)
PLAIN = [Text("A plain line of English text that reads well.", 72, 100 + 14 * k) for k in range(8)]


@pytest.mark.parametrize("command", ["script", "convert"])
def test_pages_read_from_letter_shapes_are_named(cli: Cli, tmp_path: Path, command: str) -> None:
    """#1086: the command line prints the report's warning for pages whose letters were
    recognised from their shapes (#618), after the picture one, in the report's order."""
    source = tmp_path / "twin.pdf"
    source.write_bytes(joined_pdf(make_pdf(PLAIN), twin_pdf(TWIN_LINES), image_only_pdf()))
    result = cli(command, source, "-o", tmp_path / "out", "-q", "--language", "en")
    assert result.code == 0, result.err
    assert result.err.count(RECOGNISED) == 1
    assert result.err.index(SCANNED) < result.err.index(RECOGNISED)


@pytest.mark.parametrize("command", ["script", "convert"])
def test_a_pdf_without_pages_read_from_letter_shapes_warns_of_nothing(
    cli: Cli, tmp_path: Path, command: str
) -> None:
    source = tmp_path / "plain.pdf"
    source.write_bytes(joined_pdf(make_pdf(PLAIN), make_pdf(PLAIN)))
    result = cli(command, source, "-o", tmp_path / "out", "-q", "--language", "en")
    assert result.code == 0, result.err
    assert result.err == ""


def test_the_language_warnings_are_printed_once_and_a_clear_guess_is_not(
    cli: Cli, tmp_path: Path
) -> None:
    """D-498: the command line prints the fallback and the override warning, nothing for a
    clear guess (that is in the report)."""
    short = tmp_path / "short.txt"
    short.write_text("Ein kurzer Satz.\n", encoding="utf-8")
    result = cli("script", short, "-o", tmp_path / "a", "-q")
    assert result.code == 0, result.err
    fallback = "sci2audio could not tell from the text whether it is English or German"
    assert result.err.count(fallback) == 1
    assert result.err.count("warning:") == 1

    tagged = tmp_path / "tagged.md"
    tagged.write_text(f"---\nlang: en\n---\n\n{GERMAN}\n", encoding="utf-8")
    result = cli("script", tagged, "-o", tmp_path / "b", "-q")
    assert result.code == 0, result.err
    override = (
        "The file says its language is en, but its text is German, so it is read in German. "
        "To read it as en, set the language to en (on the command line: --language en)."
    )
    assert result.err.count(override) == 1
    assert result.err.count("warning:") == 1

    english = tmp_path / "english.txt"
    english.write_text(f"{ENGLISH}\n", encoding="utf-8")
    result = cli("script", english, "-o", tmp_path / "c", "-q")
    assert result.code == 0, result.err
    assert "warning" not in result.err


def test_chapters_are_read_in_the_order_given(cli: Cli, tmp_path: Path) -> None:
    """#119: `--chapters 3,1` reads chapter 3 first; the records keep the order, and the
    report and the script say it is not printed order."""
    assert cli("script", SEABORN, "-o", tmp_path, "-q", "--chapters", "3,1").code == 0
    data = report(tmp_path)
    assert data["settings"]["chapters"] == [2, 0]
    assert [c["index"] for c in data["chapters"] if c["selected"]] == [2, 0]
    job = json.loads((cli.work(SEABORN) / "job.json").read_text(encoding="utf-8"))
    assert job["settings"]["chapters"] == [2, 0]
    markdown = (tmp_path / "joss2021-waskom-seaborn.report.md").read_text(encoding="utf-8")
    assert "Read in the chosen order, not as printed: 3. " in markdown
    script = (tmp_path / "joss2021-waskom-seaborn.script.txt").read_text(encoding="utf-8")
    assert script.index("# 3. ") < script.index("# 1. ")


def test_a_publishers_page_is_listed_as_not_read(cli: Cli, tmp_path: Path) -> None:
    result = cli("script", TIME_MACHINE, "-o", tmp_path, "-q")
    assert result.code == 0
    lines = result.out.split("Edits that change what is heard:")[0].splitlines()
    colophon = next(line for line in lines if "Colophon" in line)
    assert re.fullmatch(r"\s+17  \[ \]  Colophon  not read  \(publisher's page\)", colophon)
    epilogue = next(line for line in lines if "Epilogue" in line)
    assert "[x]" in epilogue


AMPERSAND = EntryPoint("ampersand-and", "example_text_plugin:AmpersandStep", PLUGIN_GROUP)


def test_no_plugins_runs_only_the_built_in_steps(tmp_path: Path) -> None:
    """`--no-plugins` (#667): the job runs the built-in steps only, and says so."""
    cli = Cli(tmp_path, steps=installed_steps(entry_points=[AMPERSAND]))
    source = small_pdf(tmp_path / "in", ["Salt & pepper are on the table."])
    on = cli("script", source, "-o", tmp_path / "on")
    off = cli("script", source, "-o", tmp_path / "off", "--no-plugins")
    assert (on.code, off.code) == (0, 0), off.err
    assert "Salt and pepper" in (tmp_path / "on" / "note.script.txt").read_text(encoding="utf-8")
    assert "Salt & pepper" in (tmp_path / "off" / "note.script.txt").read_text(encoding="utf-8")
    with_plugins, without = report(tmp_path / "on", "note"), report(tmp_path / "off", "note")
    assert [p["step"] for p in with_plugins["plugins"]] == ["ampersand-and"]
    assert "plugins" not in with_plugins["settings"]
    assert "plugins" not in without
    assert without["settings"]["plugins"] is False
    line = "Text-step plugins: switched off for this job."
    assert line in (tmp_path / "off" / "note.report.md").read_text(encoding="utf-8")
    assert line.removesuffix(".") in off.out
    assert "switched off" not in on.out


class CountingPoint:
    """An installed entry point that counts how often its plugin is imported."""

    name = "ampersand-and"
    value = "example_text_plugin:AmpersandStep"
    group = PLUGIN_GROUP
    dist = None

    def __init__(self) -> None:
        self.loads = 0

    def load(self) -> type:
        from example_text_plugin import AmpersandStep

        self.loads += 1
        return AmpersandStep


def test_no_plugins_never_imports_a_plugin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """`--no-plugins` keeps plugin code out of the process, not only out of the job
    (#667): a plugin whose import hangs or exits cannot stop the command."""
    from sci2audio.textprep import plugins

    point = CountingPoint()
    monkeypatch.setattr(plugins, "entry_points", lambda **kwargs: [point])
    source = small_pdf(tmp_path / "in", ["Salt & pepper are on the table."])
    off = Cli(tmp_path / "off")("script", source, "-o", tmp_path / "off" / "out", "--no-plugins")
    assert off.code == 0, off.err
    assert point.loads == 0
    on = Cli(tmp_path / "on")("script", source, "-o", tmp_path / "on" / "out")
    assert on.code == 0, on.err
    assert point.loads == 1
    script = (tmp_path / "on" / "out" / "note.script.txt").read_text(encoding="utf-8")
    assert "Salt and pepper" in script


def test_a_command_that_runs_no_job_imports_no_plugin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sci2audio.textprep import plugins

    point = CountingPoint()
    monkeypatch.setattr(plugins, "entry_points", lambda **kwargs: [point])
    assert Cli(tmp_path)("voices").code == 0
    assert point.loads == 0


def nested(depth: int) -> Mark:
    """One bookmark with a chain of `depth - 1` children, each inside the one before."""
    mark = Mark("deepest", 2)
    for level in range(depth - 1):
        mark = Mark(f"level {depth - 1 - level}", 1, (mark,))
    return mark


@pytest.mark.parametrize(
    ("marks", "circular", "said"),
    [
        pytest.param(
            (Mark("a", 1, (Mark("b", 2),)), Mark("c", 2)),
            True,
            "A circular bookmark reference",
            id="looped",
        ),
        pytest.param((nested(OUTLINE_DEPTH + 2),), False, "Maximum recursion depth", id="deep"),
    ],
)
def test_a_librarys_own_warning_is_not_printed(
    tmp_path: Path, marks: tuple[Mark, ...], circular: bool, said: str
) -> None:
    """#143: pypdfium2 logs a warning while it reads a damaged or very deep outline, in the
    reader's child process. The command line, started as a person starts it, prints only
    its own lines."""
    pdf = tmp_path / "outlined.pdf"
    pdf.write_bytes(outlined_pdf(2, marks, circular=circular))
    argv = [sys.executable, "-m", "sci2audio.cli", "script", str(pdf), "-o", str(tmp_path / "out")]
    argv += ["--work-folder", str(tmp_path / "work"), "--language", "en", "--ignore-settings"]
    ran = subprocess.run(argv, capture_output=True, text=True, check=False, timeout=120)
    assert ran.returncode == 0, ran.stderr
    assert said not in ran.stderr
    assert "Reading the file ..." in ran.stderr  # its own progress lines stay
    assert (tmp_path / "out" / "outlined.script.txt").exists()
