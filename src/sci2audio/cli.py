"""The command line (#72, WI-03): `script`, `convert`, `voices`, `clean`, `listen` and `ui`.

    sci2audio script FILE           the listening script and the report; no voice needed
    sci2audio convert FILE          the audiobook; running it again continues (WI-02)
    sci2audio voices                the voices, and whether their files are installed
    sci2audio voices download       shows what it fetches, then asks first (VA-03)
    sci2audio clean FILE            removes FILE's speech cache
    sci2audio listen FILE           opens FILE's audiobook in the player (#154)

Every command is one row of `COMMANDS`: a function that adds its arguments and a function
that runs it (D-211). `main` builds the real `CliEnv`; tests call `run` with their own. The
command line reads the settings file as defaults and never writes it (D-213), counts
chapters from 1 (D-214), prints progress on stderr and the result on stdout (D-220), and
ends with one of the exit codes in `Exit` (D-212), never with a traceback.

Nothing here opens a network connection except `voices download`, after consent, through
`voices.download_voice_files` (Q12, D-221), and the AI chooser of a `convert` given `--ai`,
through the decider source handed to the job (`app.claude`, ADR 0002). The saved switch
never turns the chooser on here: a command sends text out only when its own line says so.
`sci2audio.web` and the voice engine are only imported when a command needs them, so
`sci2audio --version` starts at once.
"""

from __future__ import annotations

import argparse
import contextlib
import math
import multiprocessing
import os
import sys
import threading
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from enum import IntEnum
from gettext import gettext as _
from pathlib import Path
from typing import IO, TYPE_CHECKING, Any, TextIO
from urllib.parse import urlsplit

from sci2audio import __version__
from sci2audio.app import (
    EVERY_CHAPTER,
    AudioJob,
    AudioProgress,
    JobBusyError,
    JobCancelledError,
    JobError,
    JobRunner,
    JobSettings,
    OutputExistsError,
    Phase,
    ScriptJob,
    ScriptResult,
    SettingsChangedError,
    UnreadableFileError,
    UnsupportedFileError,
    VoiceSource,
    clean_work_folder,
    default_config_file,
    default_models_folder,
    encoding_warning,
    file_id,
    job_settings,
    kept_settings,
    kokoro_voice,
    language_warning,
    load_settings,
    own_warnings_only,
    script_files,
)
from sci2audio.app.audio import kept_personal
from sci2audio.app.audiobook import Audiobook, AudiobookState, audiobook_in
from sci2audio.app.choices import CHOICES_FILE, ChoiceFile
from sci2audio.app.chooser import DeciderSource, Spending
from sci2audio.app.chunks import CHUNKS, cache_size
from sci2audio.app.claude import KEY_VARIABLE, claude_source
from sci2audio.app.cost import CHEAPER_MODEL, MODEL_NAMES, PRICES
from sci2audio.app.keystore import SystemKeyStore
from sci2audio.app.lock import HeldFolder
from sci2audio.app.personal import read_rules
from sci2audio.app.pictures import ALL_DATA, keep_pictures
from sci2audio.app.projects import project_work_folder
from sci2audio.app.readability import (
    picture_pages,
    picture_warning,
    recovered_pages,
    recovered_warning,
)
from sci2audio.app.report import (
    PLUGINS_OFF,
    model_figures,
    plugins_line,
    plugins_off,
    spending_problem,
)
from sci2audio.app.settings import (
    LETTER_PACES,
    MAX_SPEED,
    MIN_SPEED,
    SETTING_NAMES,
    SILENT_KINDS,
    EveryChapter,
)
from sci2audio.core import Document
from sci2audio.output import OutputSettings
from sci2audio.textprep import (
    ACRONYM_FULL_USES,
    ACRONYM_SCOPES,
    BUILT_IN_STEPS,
    Category,
    Status,
)
from sci2audio.textprep.personal import Abbreviation
from sci2audio.voices import (
    DEFAULT_VOICE,
    DEFAULT_VOICES,
    PACKS,
    VOICES,
    DownloadError,
    DownloadPlan,
    NetworkError,
    RemoteFile,
    download_plan,
    download_voice_files,
    installed_languages,
    missing_files,
)
from sci2audio.voices.download import Fetch

if TYPE_CHECKING:
    from _typeshed import SupportsWrite

PROG = "sci2audio"


class Exit(IntEnum):
    """The exit codes (D-212); the README lists them."""

    OK = 0
    FAILED = 1  # any other failure: a write, the disk, ffmpeg, the voice, the download
    USAGE = 2  # a bad option or value (argparse uses 2 too)
    NOT_FOUND = 3  # FILE does not exist or is not a file
    UNSUPPORTED = 4  # a file type sci2audio can't read
    UNREADABLE = 5  # damaged, password-protected or can't be opened
    NO_VOICE = 6  # the voice files are not installed
    EXISTS = 7  # output files exist and --overwrite was not given
    BUSY = 8  # another sci2audio job is working on this file
    INTERRUPTED = 130  # Ctrl-C (128 + SIGINT)


EXIT_CODES_HELP = """\
exit codes:
  0    done (problems listed in the report do not change it)
  1    failed for another reason (a write, the disk, ffmpeg, the voice, the download)
  2    a bad option or value
  3    the file does not exist or is not a file
  4    a file type sci2audio can't read
  5    the file is damaged, protected or can't be opened, or its text can't be read
  6    the voice files are not installed (run: sci2audio voices download)
  7    output files exist (add --overwrite), or the audiobook's chapters were made with
       other settings (add --keep-settings or --overwrite)
  8    another sci2audio job is working on this file
  130  stopped with Ctrl-C
"""

# Where the two download hosts send the files (D-141); shown before consent.
REDIRECT_HOSTS = {
    "huggingface.co": "its CDN and its LFS/Xet storage",
    "github.com": "objects.githubusercontent.com",
}


class CliError(Exception):
    """Stops a command with a message and an exit code."""

    def __init__(self, message: str, code: Exit) -> None:
        super().__init__(message)
        self.code = code


@dataclass
class CliEnv:
    """Everything a command touches outside its arguments, so tests can replace it."""

    out: TextIO
    err: TextIO
    ask: Callable[[str], str]  # asks a question on the terminal; EOFError without one
    interactive: bool  # a person can answer questions (stdin is a terminal)
    live: bool  # stderr is a terminal: progress is rewritten in one line
    # None: made by `job_runner` when a job starts, so a command that runs no job, and a job
    # with --no-plugins, never imports an installed plugin (#667)
    runner: JobRunner | None = None
    config_file: Callable[[], Path] = default_config_file
    models_folder: Callable[[], Path] = default_models_folder
    work_folder: Callable[[Path], Path] = project_work_folder  # moves an old folder (D-748)
    voice_source: Callable[[Path], VoiceSource] = kokoro_voice
    missing_voice_files: Callable[[Path], list[RemoteFile]] = missing_files
    fetch: Fetch | None = None  # the download's fetch; None = the real one
    # where the AI chooser's deciders come from; None: there is none, as without a key.
    # Only `real` sets it, so no test and no other caller can spend on a person's key
    decider: DeciderSource | None = None

    def job_runner(self, settings: JobSettings) -> JobRunner:
        """The runner for a job with `settings`: the one given, else one made now, from the
        built-in steps alone when the job's plugins are off."""
        if self.runner is not None:
            return self.runner
        if not settings.plugins:
            return JobRunner(BUILT_IN_STEPS)
        self.runner = JobRunner()
        return self.runner

    @classmethod
    def real(cls) -> CliEnv:
        for stream in (sys.stdout, sys.stderr):
            _never_fail_on_characters(stream)
        return cls(
            out=sys.stdout,
            err=sys.stderr,
            ask=_ask,
            interactive=_is_terminal(sys.stdin),
            live=_is_terminal(sys.stderr),
            # the system keychain is opened only when a command with --ai looks for a key
            decider=claude_source(os.environ, SystemKeyStore()),
        )


def _ask(question: str) -> str:
    """Ask on stderr and read the answer from stdin; EOFError at the end of input."""
    sys.stderr.write(question)
    sys.stderr.flush()
    line = sys.stdin.readline()
    if not line:
        raise EOFError
    return line


def _never_fail_on_characters(stream: IO[str]) -> None:
    """A console that can't show a character prints "?" instead of failing (D-225).

    A redirected stdout on Windows uses the locale's code page (cp1252), which lacks many
    letters of names and maths; the encoding stays as it is, so pipes and files keep the
    system's choice."""
    reconfigure = getattr(stream, "reconfigure", None)
    if reconfigure is not None:
        with contextlib.suppress(ValueError, OSError):
            reconfigure(errors="replace")


def _is_terminal(stream: IO[str] | None) -> bool:
    try:
        return stream is not None and stream.isatty()
    except (ValueError, OSError):
        return False


# ---- parsing --------------------------------------------------------------------------


class _Formatter(argparse.HelpFormatter):
    """Wraps one-paragraph texts; keeps texts with line breaks (the epilogs) as written."""

    def _fill_text(self, text: str, width: int, indent: str) -> str:
        if "\n" in text.strip():
            return text
        return super()._fill_text(text, width, indent)

    def _format_action_invocation(self, action: argparse.Action) -> str:
        # Python 3.13 names the value of `-o, --output` once, 3.12 after each form; the help
        # reads the same on both, so every option that takes a value is written the 3.12 way.
        if not action.option_strings or action.nargs == 0:
            return super()._format_action_invocation(action)
        value = self._format_args(action, self._get_default_metavar_for_optional(action))
        return ", ".join(f"{option} {value}" for option in action.option_strings)


class _Parser(argparse.ArgumentParser):
    """argparse, writing to the env's streams instead of sys.stdout and sys.stderr."""

    def __init__(self, *args: Any, env: CliEnv, **kwargs: Any) -> None:
        kwargs.setdefault("formatter_class", _Formatter)
        super().__init__(*args, **kwargs)
        self.env = env

    def _print_message(self, message: str, file: SupportsWrite[str] | None = None) -> None:
        if not message:
            return
        if file is None or file is sys.stdout:
            file = self.env.out
        elif file is sys.stderr:
            file = self.env.err
        file.write(message)

    def _check_value(self, action: argparse.Action, value: Any) -> None:
        # Python 3.13 quotes the choices of an invalid-choice error, 3.12 does not; the
        # quoted form is written on both, as it matches the quoted value just before it.
        choices = action.choices
        if choices is None:
            return
        if value not in (iter(choices) if isinstance(choices, str) else choices):
            listed = ", ".join(repr(str(choice)) for choice in choices)
            message = _("invalid choice: %(value)r (choose from %(choices)s)")
            raise argparse.ArgumentError(action, message % {"value": str(value), "choices": listed})

    def subcommands(self, **kwargs: Any) -> argparse._SubParsersAction[_Parser]:
        return self.add_subparsers(parser_class=_parser_class(self.env), **kwargs)


def _parser_class(env: CliEnv) -> type[_Parser]:
    # argparse takes a class for its subparsers, not a function, and gives it no env
    class _Subparser(_Parser):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, env=env, **kwargs)

    return _Subparser


def chapter_numbers(text: str) -> tuple[int, ...] | None:
    """`--chapters`: "all" (None here, EVERY_CHAPTER in the settings, #112) or numbers
    and ranges counted from 1 ("1,3-5"), as `JobSettings.chapters` indices from 0, in the
    order given (#119; a chapter named twice is read where it is first named)."""
    if text.strip().lower() == "all":
        return None
    numbers: dict[int, None] = {}
    for part in text.split(","):
        part = part.strip()
        first, dash, last = part.partition("-")
        try:
            low = int(first)
            high = int(last) if dash else low
        except ValueError:
            raise argparse.ArgumentTypeError(
                f"{part!r} is not a chapter number; use numbers and ranges like 1,3-5, or all"
            ) from None
        if low < 1 or high < low:
            raise argparse.ArgumentTypeError(
                f"{part!r}: chapters are counted from 1, and a range goes upwards"
            )
        if high - low > 10_000:
            raise argparse.ArgumentTypeError(f"{part!r}: that range is too long")
        numbers.update(dict.fromkeys(range(low - 1, high)))
    return tuple(numbers)


def _chosen_chapters(text: str) -> tuple[int, ...] | EveryChapter:
    """`--chapters` as the job takes it: "all" is EVERY_CHAPTER, which the job resolves when
    it reads the file, so the file is read once and only after every check that needs no
    reading (D-222, #112)."""
    numbers = chapter_numbers(text)
    return EVERY_CHAPTER if numbers is None else numbers


def categories(text: str) -> frozenset[Category]:
    """`--on` / `--off`: one or more category names, comma-separated."""
    return _named(text, tuple(Category), "unknown category {name!r}; the categories are: {known}")


NOTICE_KINDS = tuple(category for category in Category if category in SILENT_KINDS)


def silent_kinds(text: str) -> frozenset[Category]:
    """`--skip-silently`: as `categories`, but only the kinds read as a notice (#2330)."""
    return _named(
        text,
        NOTICE_KINDS,
        "{name!r} cannot be skipped silently; the categories that can are: {known}",
    )


def _named(text: str, known: Sequence[Category], refusal: str) -> frozenset[Category]:
    """The categories `text` names, all of them in `known`; `refusal` says which is not."""
    found = set()
    for name in text.split(","):
        name = name.strip().lower()
        if name not in known:
            names = ", ".join(category.value for category in known)
            raise argparse.ArgumentTypeError(refusal.format(name=name, known=names))
        found.add(Category(name))
    return frozenset(found)


def speed(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        value = float("nan")
    if not MIN_SPEED <= value <= MAX_SPEED:  # also false for nan
        raise argparse.ArgumentTypeError(
            f"the speed must be a number from {MIN_SPEED} to {MAX_SPEED}, got {text!r}"
        )
    return value


def _full_uses(text: str) -> int:
    """The value of --acronym-full-uses: a whole number from 1 to 5 (#1703)."""
    try:
        value = int(text)
    except ValueError:
        value = 0
    if value not in ACRONYM_FULL_USES:
        raise argparse.ArgumentTypeError(
            f"the number must be a whole number from 1 to 5, got {text!r}"
        )
    return value


def dollars(text: str) -> float:
    """The value of --ai-limit: dollars, 0 or more."""
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not math.isfinite(value) or value < 0:
        raise argparse.ArgumentTypeError(f"{text!r} is not an amount in dollars, 0 or more")
    return value


def _categories_help() -> str:
    lines = ["text-step categories (for --on, --off and --skip-silently):"]
    for category in Category:
        start = "on" if category.on_by_default else "off"
        lines.append(f"  {category.value:<20} {category.label} (starts {start})")
    lines.append(
        '  "on" means sci2audio handles that kind of text (e.g. citations are left out);\n'
        '  "off" means it is read as printed.\n'
        "  formulas, tables-and-figures and code have three choices:\n"
        '    --on             a notice says it is skipped, e.g. "A formula is skipped."\n'
        "    --off            it is read as printed\n"
        "    --skip-silently  it is left out with no notice; the report lists it"
    )
    return "\n".join(lines)


def _add_job_options(parser: _Parser) -> None:
    """The options `script` and `convert` share. An option that chooses a setting is stored
    under the setting's name, None when it is not given, so `_settings` lays exactly the
    options given over the saved settings."""
    parser.add_argument("file", type=Path, metavar="FILE", help="the file to read")
    parser.add_argument(
        "-o",
        "--output",
        dest="output_folder",
        type=Path,
        metavar="FOLDER",
        help="where the files go (default: next to FILE)",
    )
    parser.add_argument(
        "--chapters",
        type=_chosen_chapters,
        metavar="LIST",
        default=argparse.SUPPRESS,
        help="chapters to read, counted from 1 as `script` lists them, in the order "
        "given: 1,3-5 or 3,1 or all (default: every chapter but the reference list)",
    )
    parser.add_argument(
        "--on",
        type=categories,
        action="append",
        default=[],
        metavar="CATEGORY",
        help="switch a text-step category on (repeat, or separate with commas)",
    )
    parser.add_argument(
        "--off",
        type=categories,
        action="append",
        default=[],
        metavar="CATEGORY",
        help="switch a text-step category off: its text is read as printed",
    )
    parser.add_argument(
        "--skip-silently",
        type=silent_kinds,
        action="append",
        default=[],
        metavar="CATEGORY",
        help="leave out formulas, tables-and-figures or code with no notice (repeat, or "
        "separate with commas)",
    )
    parser.add_argument(
        "--acronym-full-uses",
        type=_full_uses,
        metavar="N",
        help="say a term the text defines in full the first N times it is heard, 1 to 5, "
        "and as printed after that (default: as saved, else 1)",
    )
    parser.add_argument(
        "--acronym-scope",
        choices=ACRONYM_SCOPES,
        help="count those times per chapter or over the whole audiobook "
        "(default: as saved, else chapter)",
    )
    parser.add_argument(
        "--language",
        metavar="TAG",
        help="the text's language, also of its spoken notices: en, en-GB, de, ... "
        "(default: the file's own, else guessed from the text: en or de)",
    )
    parser.add_argument("--overwrite", action="store_true", help="replace existing output files")
    parser.add_argument(
        "--work-folder",
        type=Path,
        metavar="FOLDER",
        help="the job's working folder (default: the project folder in the data folder)",
    )
    parser.add_argument(
        "--ignore-settings",
        action="store_true",
        help="use the built-in defaults, not the settings saved by the interface",
    )
    parser.add_argument(
        "--no-plugins",
        dest="plugins",
        action="store_false",
        default=None,
        help="run only the built-in text steps, without installed text-step plugins",
    )
    parser.add_argument(
        "--ai",
        action="store_true",
        default=None,
        help="let the AI chooser decide the spots the rules are unsure of, among the "
        f"readings the rules offer; needs the ai extra and a key in {KEY_VARIABLE} or "
        "stored in Settings (default: off, whatever the saved settings say)",
    )
    parser.add_argument(
        "--ai-model",
        choices=tuple(PRICES),
        metavar="ID",
        help=f"with --ai: the model to ask, {' or '.join(PRICES)} (default: as saved, "
        "else the first)",
    )
    parser.add_argument("-q", "--quiet", action="store_true", help="no progress lines")


def _add_models_option(parser: _Parser, *, default: Any = None) -> None:
    parser.add_argument(
        "--models-folder",
        type=Path,
        metavar="FOLDER",
        default=default,
        help="where the voice files are (default: in the user's data folder)",
    )


def add_script(parser: _Parser) -> None:
    """With --ai, `script` shows what asking would cost and sends nothing."""
    _add_job_options(parser)


def add_convert(parser: _Parser) -> None:
    _add_job_options(parser)
    parser.add_argument(
        "--voice", metavar="ID", help=f"a voice from `{PROG} voices` (default: {DEFAULT_VOICE})"
    )
    parser.add_argument(
        "--speed", type=speed, metavar="X", help=f"{MIN_SPEED} to {MAX_SPEED} (default: 1.0)"
    )
    parser.add_argument(
        "--letter-pace",
        choices=tuple(LETTER_PACES),
        help="how fast letters the voice spells out, as in NLP, are read (default: normal)",
    )
    parser.add_argument(
        "--format",
        choices=("both", "m4b", "mp3"),
        default="both",
        help="M4B with chapter marks, one MP3 per chapter, or both (default: both)",
    )
    parser.add_argument(
        "--subtitles",
        action=argparse.BooleanOptionalAction,
        help="also write SRT and WebVTT subtitles: a pair per chapter MP3 and one for the M4B "
        "(default: as saved, else off)",
    )
    parser.add_argument(
        "--ai-limit",
        type=dollars,
        metavar="DOLLARS",
        help="with --ai: the most the document's requests may cost in all, earlier runs "
        "counted (default: the limit proposed, which lets every request through)",
    )
    parser.add_argument(
        "--with-script",
        action="store_true",
        help="also write the listening script and the report",
    )
    parser.add_argument(
        "--keep-settings",
        action="store_true",
        help="add chapters with the settings the audiobook's other chapters were made with, "
        "not the current ones",
    )
    _add_models_option(parser)


def add_voices(parser: _Parser) -> None:
    _add_models_option(parser)
    actions = parser.subcommands(dest="action", metavar="ACTION")
    download = actions.add_parser(
        "download",
        help="download the voice files (about 680 MB), after showing what and asking",
        description="Download the voice files: the Kokoro model with its English voices and "
        "the spaCy English model (about 355 MB), and the German Kokoro model with the voice "
        "Thorsten (about 330 MB). Shows every source, size and licence first, then asks.",
    )
    _add_models_option(download, default=argparse.SUPPRESS)  # keeps `voices --models-folder`
    download.add_argument(
        "-y", "--yes", action="store_true", help="agree to the download without being asked"
    )
    download.add_argument(
        "--language",
        choices=PACKS,
        action="append",
        help="only the voice files of this language; repeat for more (default: every language)",
    )


def add_clean(parser: _Parser) -> None:
    parser.add_argument("file", type=Path, metavar="FILE", help="the file whose speech cache goes")
    parser.add_argument(
        "--work-folder",
        type=Path,
        metavar="FOLDER",
        help="the job's working folder (default: the project folder in the data folder)",
    )


def add_listen(parser: _Parser) -> None:
    parser.add_argument("file", type=Path, metavar="FILE", help="the file `convert` read")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        metavar="FOLDER",
        help="the folder `convert` wrote the audiobook into (default: as for convert)",
    )
    parser.add_argument(
        "--work-folder",
        type=Path,
        metavar="FOLDER",
        help="the job's working folder (default: the project folder in the data folder)",
    )
    parser.add_argument(
        "--ignore-settings",
        action="store_true",
        help="do not take the output folder from the settings file",
    )
    parser.add_argument(
        "--no-browser", action="store_true", help="only print the link; do not open a browser"
    )


def add_ui(parser: _Parser) -> None:
    parser.add_argument(
        "--no-browser", action="store_true", help="only print the link; do not open a browser"
    )


@dataclass(frozen=True)
class Command:
    name: str
    help: str
    description: str
    add_arguments: Callable[[_Parser], None]
    run: Callable[[argparse.Namespace, CliEnv], Exit]
    epilog: Callable[[], str] | None = None


def build_parser(env: CliEnv) -> _Parser:
    parser = _Parser(
        prog=PROG,
        env=env,
        description="Turn scientific texts into faithful, offline audiobooks.",
        epilog=EXIT_CODES_HELP,
    )
    parser.add_argument("--version", action="version", version=f"{PROG} {__version__}")
    commands = parser.subcommands(dest="command", metavar="COMMAND")
    for command in COMMANDS:
        sub = commands.add_parser(
            command.name,
            help=command.help,
            description=command.description,
            epilog=command.epilog() if command.epilog else None,
        )
        command.add_arguments(sub)
        sub.set_defaults(run=command.run)
    return parser


# ---- the shared job set-up --------------------------------------------------------------


def _source(file: Path) -> Path:
    if not file.exists():
        raise CliError(f"{file}: no such file", Exit.NOT_FOUND)
    if not file.is_file():
        raise CliError(f"{file}: not a file", Exit.NOT_FOUND)
    return file


def _work_folder(args: argparse.Namespace, env: CliEnv, source: Path) -> Path:
    if args.work_folder is not None:
        return args.work_folder
    try:
        return env.work_folder(source)
    except OSError as error:
        raise CliError(
            f"{source}: cannot be read ({error.strerror or error})", Exit.UNREADABLE
        ) from error


def _settings(args: argparse.Namespace, env: CliEnv) -> JobSettings:
    """The settings file's choices (D-213), with this run's options on top. `--on`, `--off`
    and `--skip-silently` change the saved choice of the categories they name and of no
    other; `--on` also brings back the notice of a kind saved as skipped silently (#2330)."""
    saved = JobSettings()
    if not args.ignore_settings:
        saved, warnings = load_settings(env.config_file())
        for warning in warnings:
            env.err.write(f"{PROG}: warning: {warning}\n")
    on = frozenset().union(*args.on)
    off = frozenset().union(*args.off)
    silent = frozenset().union(*args.skip_silently)
    for both, words in (
        (on & off, "switched both on and off"),
        (on & silent, "switched on and skipped silently"),
        (off & silent, "switched off and skipped silently"),
    ):
        if both:
            names = ", ".join(sorted(category.value for category in both))
            raise CliError(f"{names}: {words}; choose one", Exit.USAGE)
    given = vars(args)
    chosen = {name: given[name] for name in SETTING_NAMES if given.get(name) is not None}
    if "output_folder" in chosen:
        # `-o` is relative to where the person is; the job is given it in full, so nothing
        # it writes or records depends on where it looks from (#1620)
        chosen["output_folder"] = chosen["output_folder"].absolute()
    chosen["switched_off"] = (saved.switched_off - on - silent) | off
    chosen["skipped_silently"] = (saved.skipped_silently - on - off) | silent
    for option in ("ai_model", "ai_limit"):
        if given.get(option) is not None and not args.ai:
            flag = "--" + option.replace("_", "-")
            raise CliError(f"{flag} is for a run with --ai", Exit.USAGE)
    # the saved switch never turns the chooser on here (ADR 0002): only this command's
    # own --ai does, so no saved setting sends text out of a run that did not name it
    chosen["ai"] = bool(args.ai)
    if args.ai and "ai_limit" in given and given["ai_limit"] is None:
        chosen["ai_limit"] = "proposed"  # `convert`: `script` sends nothing and has no limit
    try:
        return job_settings(saved, chosen)
    except ValueError as error:
        raise CliError(str(error), Exit.USAGE) from error


def _listed(settings: JobSettings) -> tuple[int, ...]:
    """The chapter numbers the person gave: every chapter names none the document lacks."""
    return settings.chapters if isinstance(settings.chapters, tuple) else ()


def _document_warnings(env: CliEnv, result: ScriptResult) -> None:
    """Say when a PDF has pages of pictures only (#186) or pages read from their letters'
    shapes (#618, #1086), when a text file's encoding was a guess (D-346), and when the text
    did not tell its language or overruled the file's (D-498; a clear guess is only in the
    report). The PDF warnings are the report's own, in its order."""
    content = result.document.content
    pictures = picture_pages(content)
    recovered = recovered_pages(content)
    for warning in (
        picture_warning(pictures) if pictures else None,
        recovered_warning(recovered) if recovered else None,
        encoding_warning(content.source),
        language_warning(result.document),
    ):
        if warning:
            env.err.write(f"{PROG}: warning: {warning}\n")


def _ignored(env: CliEnv, ignored: Sequence[int], count: int) -> None:
    for index in ignored:
        env.err.write(
            f"{PROG}: warning: there is no chapter {index + 1} (the document has chapters "
            f"1 to {count}); ignored\n"
        )


# ---- progress ---------------------------------------------------------------------------

PHASE_TEXT = {
    Phase.READING: "Reading the file",
    Phase.LAYOUT: "Finding the reading order",
    Phase.TEXT_STEPS: "Preparing the text",
    Phase.CHOOSING: "Deciding unsure spots with AI",
    Phase.LOADING_VOICE: "Loading the voice",
    Phase.SPEAKING: "Speaking",
    Phase.ENCODING: "Writing the audio files",
    Phase.WRITING: "Writing the script and the report",
}


class Progress:
    """Progress lines on stderr (D-220): one line rewritten in place on a terminal; one
    line per phase and per chapter otherwise; nothing with --quiet. Thread-safe."""

    def __init__(self, env: CliEnv, quiet: bool) -> None:
        self.env = env
        self.quiet = quiet
        self.width = 0  # of the line shown in place
        self.last = ""  # the last line written without a terminal
        self.lock = threading.Lock()
        self.ai_told = False  # the chooser's plan was shown

    def show(self, text: str, *, key: str | None = None) -> None:
        """Show `text`; without a terminal only when `key` (default: the text) changed."""
        if self.quiet:
            return
        with self.lock:
            if self.env.live:
                pad = " " * max(0, self.width - len(text))
                self.env.err.write(f"\r{text}{pad}")
                self.width = len(text)
            else:
                key = text if key is None else key
                if key != self.last:
                    self.env.err.write(text + "\n")
                    self.last = key
            self.env.err.flush()

    def end(self) -> None:
        """Finish the line shown in place, before other output."""
        with self.lock:
            if self.width:
                self.env.err.write("\n")
                self.env.err.flush()
                self.width = 0

    def phase(self, phase: Phase) -> None:
        if phase in PHASE_TEXT:
            self.show(PHASE_TEXT[phase] + " ...")

    def pages(self, page: int, total: int) -> None:
        """A PDF's pages as they are read (#343); without a terminal, one line per tenth."""
        self.show(f"Reading page {page} of {total}", key=f"page {page * 10 // total}")

    def note(self, text: str) -> None:
        """A line of its own that stays, between the progress lines."""
        if self.quiet:
            return
        self.end()
        with self.lock:
            self.env.err.write(text + "\n")
            self.env.err.flush()

    def ai(self, spending: Spending) -> None:
        """The AI chooser's plan once, then where it stands after each reply."""
        if not self.ai_told:
            self.ai_told = True
            self.note(_ai_plan(spending))
        if spending.requests_done:
            tokens = _tokens(spending)
            limit = "" if spending.limit is None else f" of ${spending.limit:.2f}"
            self.show(
                f"AI: {spending.decided} of {spending.to_ask} decided, {tokens:,} tokens, "
                f"{_about(spending.cost)}{limit}",
                key="ai",
            )

    def audio(self, event: AudioProgress) -> None:
        if event.phase is Phase.READING and event.pages:
            self.pages(event.page, event.pages)
            return
        if event.ai is not None:
            self.phase(event.phase)
            self.ai(event.ai)
            return
        if event.phase is not Phase.SPEAKING or event.chapter is None:
            self.phase(event.phase)
            return
        left = _minutes(event.seconds_left)
        # counted among the chapters spoken, in the order read, as the web card counts
        # them (#432, D-695); the line names the chapter of the sentence just spoken
        number = event.chapter_number
        text = (
            f"Speaking chapter {number} of {event.chapters}, {_short(event.chapter_title)}: "
            f"{event.chunks_done} of {event.chunks_total} sentences, {left}"
        )
        self.show(text, key=f"chapter {number}")

    def download(self, done: int, total: int, target: str) -> None:
        name = target.rsplit("/", 1)[-1]
        tenth = done * 10 // total if total else 10
        self.show(f"Downloading: {_mb(done)} of {_mb(total)} ({name})", key=f"{name} {tenth}")


def _minutes(seconds: float | None) -> str:
    if seconds is None:
        return "measuring the speed"
    if seconds < 90:
        return "about a minute left"
    if seconds < 90 * 60:
        return f"about {round(seconds / 60)} min left"
    return f"about {seconds / 3600:.1f} hours left"


def _short(title: str, limit: int = 40) -> str:
    title = " ".join(title.split())
    return title if len(title) <= limit else title[: limit - 3] + "..."


def _about(amount: float) -> str:
    """An amount in dollars as the AI chooser's lines say it: an estimate, to the cent."""
    if amount <= 0:
        return "$0.00"
    return "under $0.01" if amount < 0.005 else f"about ${amount:.2f}"


def _tokens(spending: Spending) -> int:
    usage = spending.usage
    return usage.input + usage.output + usage.cache_read + usage.cache_write


def _spots(count: int) -> str:
    return "1 unsure spot" if count == 1 else f"{count} unsure spots"


def _ai_plan(spending: Spending) -> str:
    """What the chooser is about to ask, what that is expected to cost, and its limit."""
    limit = spending.limit
    if limit is None:
        within = "no limit given"
    elif limit == spending.proposed:
        within = f"limit ${limit:.2f} (proposed)"
    else:
        within = f"limit ${limit:.2f} (proposed: ${spending.proposed:.2f})"
    return (
        f"AI: {_spots(spending.to_ask)}, {MODEL_NAMES[spending.model]}, "
        f"{_about(spending.estimate)}; {within}"
    )


def _mb(size: int) -> str:
    return f"{size / 1_000_000:,.1f} MB" if size < 10_000_000 else f"{size / 1_000_000:,.0f} MB"


def _duration(seconds: float) -> str:
    whole = round(seconds)
    hours, rest = divmod(whole, 3600)
    return f"{hours}:{rest // 60:02d}:{rest % 60:02d}"


# ---- script -----------------------------------------------------------------------------


def _personal(
    args: argparse.Namespace, env: CliEnv, settings: JobSettings, work: Path
) -> tuple[Abbreviation, ...]:
    if args.ignore_settings or Category.ACRONYMS in settings.switched_off:
        return ()
    try:
        return read_rules(env.config_file().parent, work)
    except ValueError as error:
        raise CliError(f"{error}. Fix the list or use --ignore-settings.", Exit.USAGE) from error


def run_script_command(args: argparse.Namespace, env: CliEnv) -> Exit:
    source = _source(args.file)
    settings = _settings(args, env)
    work = _work_folder(args, env, source)
    progress = Progress(env, args.quiet)
    try:
        job = env.job_runner(settings).run_script(
            source,
            settings,
            work,
            overwrite=args.overwrite,
            progress=progress.phase,
            pages=progress.pages,
            personal=_personal(args, env, settings, work),
        )
    finally:
        progress.end()
    _keep_pictures(env, source, job.result.document, work)
    _print_script(env, job)
    return Exit.OK


def _keep_pictures(env: CliEnv, source: Path, document: Document, work: Path) -> None:
    """Keep the pictures a Markdown file names or holds for the player, once the job has
    read the file and made its working folder (#579, #1121), and name each one left out."""
    for ref, why in keep_pictures(source, document.content, work).left_out:
        if ref == ALL_DATA:
            what = "the pictures the file holds as data: addresses are"
        else:
            what = f"the picture {ref!r} is"
        env.err.write(f"{PROG}: warning: {what} left out of the player: {why}\n")


def _print_script(env: CliEnv, job: ScriptJob) -> None:
    out = env.out
    report = job.report
    _document_warnings(env, job.result)
    _ignored(env, job.result.ignored_chapters, len(report.chapters))
    out.write("Chapters (choose with --chapters):\n")
    for entry in report.chapters:
        mark = "x" if entry.selected else " "
        note = "  (reference list)" if entry.chapter.references else ""
        if entry.chapter.publisher and not note:
            note = "  (publisher's page)"  # #190
        said = f"{entry.utterances} sentences" if entry.selected else "not read"
        title = _short(entry.chapter.title, 60)
        out.write(f"  {entry.chapter.index + 1:>3}  [{mark}]  {title}  {said}{note}\n")
    # as `applied`, of the chapters read only; a count's own number is of the whole document
    read = {entry.chapter.index for entry in report.chapters if entry.selected}
    silent = Counter(
        edit.category
        for edit in report.edits
        if edit.status is Status.SKIPPED_SILENTLY and edit.chapter in read
    )
    heard = [count for count in report.counts if count.applied or silent[count.category]]
    if heard:
        out.write("Edits that change what is heard:\n")
        for count in heard:
            numbers = [str(count.applied)] if count.applied else []
            if left_out := silent[count.category]:
                numbers.append(f"{left_out} skipped silently")
            out.write(f"  {count.category.label}: {', '.join(numbers)}\n")
    if report.plugins:
        out.write(plugins_line(report).removesuffix(".") + "\n")
    if plugins_off(report):
        out.write(PLUGINS_OFF.removesuffix(".") + "\n")
    if report.chooser is not None:
        # the job's own model first, with the limit a `convert --ai` would propose
        mine = report.chooser.mine
        others = [figures for figures in report.chooser.models if figures is not mine]
        costs = "; ".join(
            [
                f"{MODEL_NAMES[mine.model]} {_about(mine.estimate)}, proposed limit "
                f"${mine.proposed_limit:.2f}",
                *(f"{MODEL_NAMES[other.model]} {_about(other.estimate)}" for other in others),
            ]
        )
        spending = report.chooser.spending
        out.write(
            f"AI: {_spots(spending.spots)}, {spending.stored} already decided; {costs} "
            f"(prices of {spending.prices_date})\n"
        )
    for step, message in report.problems:
        env.err.write(f"{PROG}: warning: the text step {step} failed and was left out: {message}\n")
    out.write("Wrote:\n")
    for path in job.files.outputs:
        out.write(f"  {path}\n")


# ---- convert ----------------------------------------------------------------------------


def run_convert_command(args: argparse.Namespace, env: CliEnv) -> Exit:
    source = _source(args.file)
    models = args.models_folder or env.models_folder()
    # a job needs only its own language's voice pack (D-468): stop here when there is
    # none at all; the job stops before any speech when its language's pack is missing
    if not installed_languages(models, env.missing_voice_files):
        raise CliError(
            f"the voice files are not installed in {models}; run `{PROG} voices download` first",
            Exit.NO_VOICE,
        )
    voice = env.voice_source(models)
    settings = _settings(args, env)
    voice_id = settings.voice or voice.default_voice
    if voice_id not in voice.voices:
        raise CliError(
            f"there is no voice {voice_id!r}; `{PROG} voices` lists the voices", Exit.USAGE
        )
    work = _work_folder(args, env, source)
    personal = _personal(args, env, settings, work)
    lacking_ai = _ai_lacks(env) if settings.ai else ""
    if lacking_ai:
        # before any work, so a run of an hour is not started in the belief that it asks.
        # The key alone gets nothing asked once this run is through: its finished audiobook
        # is refused before the chooser asks (D-163); a run stopped earlier asks without
        # --overwrite, hence "once"
        env.err.write(
            f"{PROG}: warning: {lacking_ai}: the AI chooser sends no request and the rules "
            "decide the unsure spots that have no stored answer; to have them asked, "
            f"{_AI_REMEDY.get(lacking_ai, 'set the key')} and run again, with --overwrite "
            f"once this run has finished its audiobook (`{PROG} script --ai` shows how many "
            "there are without making audio)\n"
        )
    output = OutputSettings(mp3=args.format != "m4b", m4b=args.format != "mp3")
    existing: list[str] = []
    if args.with_script and not args.overwrite:
        # all or nothing: refuse an existing script before any work, as the audio job
        # refuses an existing audiobook before any speech (D-163); the audio job runs
        # first, so a refused audiobook leaves no new script behind. A set only partly
        # there is what a run killed between the script's renames leaves (#1253): only
        # the finished audiobook of this run may finish it, checked below before any speech
        targets = script_files(source, settings, work).outputs
        existing = [path.name for path in targets if path.exists()]
        if len(existing) == len(targets):
            raise OutputExistsError(
                f"these files exist already: {', '.join(existing)}; choose to replace them"
            )
    progress = Progress(env, args.quiet)
    # one runner call holds the working folder's lock from the audio to the script, so no
    # other job replaces the audiobook in between (#1294)
    hold = env.job_runner(settings).holding(work) if args.with_script else contextlib.nullcontext()
    with hold as held:
        if args.with_script and not args.overwrite:
            # a run stopped in its script phase leaves its finished audiobook (#723): when it
            # is what this run would make, only the script is written (#115)
            found = env.job_runner(settings).finished_audio(
                source,
                settings,
                work,
                personal=personal,
                voice=voice,
                output_settings=output,
                keep_settings=args.keep_settings,
                progress=progress.phase,
                held=held,
            )
            if found is not None:
                return _script_for_the_audiobook(
                    args, env, progress, (source, settings, work), found, held, personal
                )
            if existing:
                progress.end()
                raise OutputExistsError(
                    f"these files exist already: {', '.join(existing)}; choose to replace them"
                )
        script: ScriptJob | None = None
        try:
            job = _audio_in_thread(
                env,
                progress,
                (source, settings, work),
                voice,
                output,
                (args.overwrite, args.keep_settings),
                held,
                personal,
            )
            if args.with_script:
                # the audio was made with the settings the chapters were made with when they
                # are kept, so the script and report are too, or they would not match it (#766)
                keeps = args.keep_settings and not args.overwrite  # --overwrite: all anew
                script_settings = kept_settings(work, settings) if keeps else settings
                if not args.overwrite:
                    # the audio holds the chapters made before and this run's, in book order,
                    # also without --keep-settings when the settings are the same: the script
                    # covers what the audio holds (#784, #808); the chosen numbers the
                    # document lacks stay, so the report still warns of them
                    held_chapters = tuple(
                        c.chapter.index for c in job.result.chapters if c.selected
                    )
                    known = {c.chapter.index for c in job.result.chapters}
                    lacking = tuple(i for i in _listed(settings) if i not in known)
                    script_settings = replace(script_settings, chapters=(*held_chapters, *lacking))
                script = env.job_runner(script_settings).run_script(
                    source,
                    script_settings,
                    work,
                    personal=job.result.context.personal,
                    overwrite=args.overwrite,
                    progress=progress.phase,
                    pages=progress.pages,
                    held=held,
                )
        finally:
            progress.end()
    _keep_pictures(env, source, job.result.document, work)
    if job.ai is not None:
        if settings.ai:
            _ai_outcome(env, progress, job, work, warned=bool(lacking_ai))
        elif job.ai.to_ask:
            # --keep-settings took the switch from the chapters made before; this run's
            # own line did not name it, so nothing was sent
            left = job.ai.to_ask
            env.err.write(
                f"{PROG}: warning: the audiobook's other chapters were made with the AI "
                f"chooser; without --ai it asks nothing, so {_spots(left)} of this run "
                f"{'is' if left == 1 else 'are'} read as the rules decide\n"
            )
    _print_audio(env, job, script, work)
    return Exit.OK


_AI_LACKS = {"library": "the ai extra is not installed"}
_AI_REMEDY = {_AI_LACKS["library"]: "install the ai extra"}


_NO_KEY = f"no key in {KEY_VARIABLE} or in the system keychain"


def _ai_lacks(env: CliEnv) -> str:
    """What this run lacks to ask a model, in words, "" for nothing."""
    source = env.decider
    if source is None:
        return _NO_KEY
    try:
        if source.available():
            return ""
        lacks = source.missing() if source.missing is not None else ""
    except Exception:  # as the job takes it: a source that fails is none
        lacks = ""
    return _AI_LACKS.get(lacks, _NO_KEY)


def _ai_outcome(env: CliEnv, progress: Progress, job: AudioJob, work: Path, warned: bool) -> None:
    """On stderr: the chooser's plan if the job never came to show it (no request was
    sent), and why it left spots to the rules."""
    spending = job.ai
    if spending is None or not spending.to_ask:
        return
    if not progress.ai_told:
        progress.note(_ai_plan(spending))
    if not spending.stopped or (warned and spending.stopped == "no-key"):
        return
    env.err.write(f"{PROG}: warning: {spending_problem(spending)}\n")
    if spending.stopped != "limit" or spending.model == CHEAPER_MODEL:
        return
    # a fresh look at the file: it holds what this job's requests stored
    figures = model_figures(job.result, ChoiceFile(work / CHOICES_FILE))
    cheaper = next((found for found in figures if found.model == CHEAPER_MODEL), None)
    if cheaper is not None:
        env.err.write(
            f"{PROG}: warning: with this limit not every unsure spot is decided by "
            f"{MODEL_NAMES[spending.model]}; {MODEL_NAMES[CHEAPER_MODEL]} would cost "
            f"{_about(cheaper.estimate).removeprefix('about ')} (--ai-model {CHEAPER_MODEL})\n"
        )


def _script_for_the_audiobook(
    args: argparse.Namespace,
    env: CliEnv,
    progress: Progress,
    job: tuple[Path, JobSettings, Path],  # source, settings, working folder
    chapters: tuple[int, ...],
    held: HeldFolder | None,
    personal: tuple[Abbreviation, ...],
) -> Exit:
    """Write the script and report of the finished audiobook in place, which this run would
    make as it is: of the chapters it holds, with the settings they were made with."""
    source, settings, work = job
    # the chosen numbers the document lacks stay, so the report warns of them as a whole
    # run's does (#810); every other chosen one is among those the audiobook holds
    lacking = tuple(i for i in _listed(settings) if i not in chapters)
    if args.keep_settings:
        settings = kept_settings(work, settings)
        personal = kept_personal(work)
    settings = replace(settings, chapters=(*chapters, *lacking))
    try:
        # the files a run killed between their renames put in place are kept when they
        # hold just this script and report; any other is refused (#1253)
        script = env.job_runner(settings).run_script(
            source,
            settings,
            work,
            personal=personal,
            progress=progress.phase,
            pages=progress.pages,
            finish=True,
            held=held,
        )
    finally:
        progress.end()
    _keep_pictures(env, source, script.result.document, work)
    env.out.write(
        "The audiobook in place was made with these settings, so only its script and report "
        "were written.\n"
    )
    _print_script(env, script)
    return Exit.OK


def _audio_in_thread(
    env: CliEnv,
    progress: Progress,
    inputs: tuple[Path, JobSettings, Path],  # source, settings, working folder
    voice: VoiceSource,
    output: OutputSettings,
    choices: tuple[bool, bool],  # overwrite, keep the settings the chapters were made with
    held: HeldFolder | None,
    personal: tuple[Abbreviation, ...],
) -> AudioJob:
    """Run the audio job in a worker thread, so the first Ctrl-C can ask it to stop at its
    next cancel point (D-219); a second Ctrl-C stops at once. A worker still running then
    keeps the working folder's lock `held` gives it until it ends (#1294)."""
    source, settings, work = inputs
    cancel = threading.Event()
    finished = threading.Event()
    outcome: dict[str, Any] = {}
    overwrite, keep_settings = choices

    def work_on() -> None:
        try:
            outcome["job"] = env.job_runner(settings).run_audio(
                source,
                settings,
                work,
                personal=personal,
                voice=voice,
                output_settings=output,
                overwrite=overwrite,
                keep_settings=keep_settings,
                progress=progress.audio,
                cancel=cancel,
                # only a job this command turned the chooser on for gets a decider
                decider=env.decider if settings.ai else None,
                held=held,
            )
        except BaseException as error:  # handed to the main thread
            outcome["error"] = error
        finally:
            finished.set()

    worker = threading.Thread(target=work_on, name="sci2audio-audio-job", daemon=True)
    try:
        worker.start()  # inside the try: a Ctrl-C while it starts is a first Ctrl-C too
        _wait(finished)
    except KeyboardInterrupt:
        if worker.ident is None:  # it never started: nothing to stop politely
            raise
        cancel.set()
        progress.end()
        env.err.write(f"{PROG}: stopping after the current sentence; finished sentences are kept\n")
        env.err.flush()
        _wait(finished)  # a second Ctrl-C ends the program here
    if "error" in outcome:
        raise outcome["error"]
    job: AudioJob = outcome["job"]
    return job


def _wait(finished: threading.Event) -> None:
    """Wait in short steps, so Ctrl-C is seen at once on every system. (Thread.join can't
    be used: interrupted, it may report a running thread as finished before Python 3.13.)"""
    while not finished.wait(0.1):
        pass


def _print_audio(env: CliEnv, job: AudioJob, script: ScriptJob | None, work: Path) -> None:
    out = env.out
    _document_warnings(env, job.result)
    _ignored(env, job.result.ignored_chapters, len(job.result.chapters))
    total = job.spoken + job.reused
    out.write(
        f"Spoke {job.spoken} of {total} sentences, reused {job.reused} from the last run; "
        f"the book is {_duration(job.duration)} long.\n"
    )
    if job.ai is not None:
        out.write(_ai_result(job.ai) + "\n")
    if job.cover_dropped is not None:
        env.err.write(
            f"{PROG}: warning: the EPUB's cover picture is left out of the audiobook: "
            f"{_COVER_DROPPED[job.cover_dropped.reason]}\n"
        )
    for file in job.stayed:
        env.err.write(
            f"{PROG}: warning: this file of the old audiobook could not be deleted (it may be "
            f"open in another program or read-only): {job.written.readalong.parent / file.name}\n"
        )
    for item in job.skipped:
        page = f" on page {item.printed_page or item.page}" if item.page else ""
        env.err.write(
            f"{PROG}: warning: the voice could not say this sentence{page}, so it is left out: "
            f"{_short(item.text, 60)!r} ({item.error})\n"
        )
    out.write("Wrote:\n")
    files = [
        *([job.written.m4b] if job.written.m4b else []),
        *job.written.mp3s,
        *job.written.subtitles,
        job.written.readalong,
    ]
    if script is not None:
        files += list(script.files.outputs)
    for path in files:
        out.write(f"  {path}\n")
    if cache := cache_size(work):
        out.write(
            f"The speech cache in {work} holds {_mb(cache)}; it makes a rerun quick. "
            f"`{PROG} clean {_quoted(job.result.document.content.source.name)}` removes it.\n"
        )


# why a declared cover is not in the audiobook (#1397), by `DropReason`
_COVER_DROPPED = {
    "unsupported": "it is not a JPEG, PNG, GIF or WebP picture",
    "too_large": "it is larger than the cover limits (20 MB, 10,000 pixels a side, 25 megapixels)",
    "damaged": "it is damaged or could not be used",
}


def _ai_result(spending: Spending) -> str:
    """What the AI chooser did in this job and what it cost."""
    if not spending.spots:
        return "AI: no unsure spots"
    if not spending.to_ask:
        return f"AI: {_spots(spending.spots)}, all decided before; nothing was sent"
    return (
        f"AI: {spending.decided} decided, {_tokens(spending):,} tokens, "
        f"{_about(spending.cost)} (estimate, prices of {spending.prices_date})"
    )


def _quoted(name: str) -> str:
    return f'"{name}"' if any(c.isspace() or c in "'\"$&|;<>()" for c in name) else name


# ---- voices -----------------------------------------------------------------------------


def run_voices_command(args: argparse.Namespace, env: CliEnv) -> Exit:
    models = args.models_folder or env.models_folder()
    if args.action == "download":
        return _download(args, env, models)
    out = env.out
    engines = "Kokoro-82M + Qwen3" if any(v.id == "qwen_f1" for v in VOICES) else "Kokoro-82M"
    out.write(f"Voices ({engines}, English and German):\n")
    out.write(f"  {'ID':<12} {'NAME':<10} {'ACCENT':<7} GENDER\n")
    language_defaults = {v: k for k, v in DEFAULT_VOICES.items() if v != DEFAULT_VOICE}
    for voice in VOICES:
        default = "  (default)" if voice.id == DEFAULT_VOICE else ""
        if voice.id in language_defaults:
            default = f"  (default for {_LANGUAGE_NAMES[language_defaults[voice.id]]})"
        out.write(
            f"  {voice.id:<12} {voice.name:<10} {voice.language:<7} {voice.gender}{default}\n"
        )
    out.write(
        "A voice reads only texts in its own language; for a text in another language, "
        "that language's default voice reads.\n"
    )
    missing = env.missing_voice_files(models)
    if missing:
        size = sum(f.size for f in missing)
        installed = installed_languages(models, lambda _: missing)
        packs = [_LANGUAGE_NAMES[p] for p in PACKS if p not in installed]
        out.write(
            f"The voice files for {' and '.join(packs)} are not installed in {models} "
            f"({_mb(size)} to download).\n"
            f"Run `{PROG} voices download` to see what is fetched and to agree to it.\n"
        )
    else:
        out.write(f"The voice files are installed in {models}.\n")
    return Exit.OK


_LANGUAGE_NAMES = {"en": "English", "de": "German"}


def describe_download(plan: DownloadPlan, missing: Sequence[RemoteFile], models: Path) -> str:
    """What the download fetches, from where and under which licence (VA-03, D-221)."""
    lines = [f"The voice download puts these files into {models}:"]
    groups: dict[str, list[RemoteFile]] = {}
    for file in plan.files:
        groups.setdefault(file.licence, []).append(file)
    for licence, files in groups.items():
        hosts = sorted({urlsplit(f.url).hostname or "?" for f in files})
        size = sum(f.size for f in files)
        noun = "file" if len(files) == 1 else "files"
        lines.append(f"- {len(files)} {noun}, {_mb(size)}, from {', '.join(hosts)}")
        lines.append(f"  {licence}")
    lines.append(f"In total {_mb(plan.total_bytes)}.")
    hosts = sorted({urlsplit(f.url).hostname or "" for f in plan.files} & REDIRECT_HOSTS.keys())
    if hosts:
        served = "; ".join(f"{host} from {REDIRECT_HOSTS[host]}" for host in hosts)
        lines.append(f"The hosts hand the files out from their download servers: {served}.")
    lines.append(
        "Every file is checked against its SHA-256 checksum. Nothing about you or your "
        "files is sent."
    )
    if len(missing) < len(plan.files):
        lines.append(
            f"{len(plan.files) - len(missing)} files are in place already; "
            f"{_mb(sum(f.size for f in missing))} remain."
        )
    return "\n".join(lines) + "\n"


def _download(args: argparse.Namespace, env: CliEnv, models: Path) -> Exit:
    languages = tuple(dict.fromkeys(args.language or PACKS))
    plan = download_plan(languages)
    missing = [f for f in env.missing_voice_files(models) if f.pack in languages]
    if not missing:
        env.out.write(f"The voice files are installed in {models}; nothing to download.\n")
        return Exit.OK
    # the plan and the question go to stderr, beside the progress: with stdout redirected
    # to a file the person still sees what they are asked to agree to
    env.err.write(describe_download(plan, missing, models))
    env.err.flush()
    if not args.yes:
        if not env.interactive:
            raise CliError(
                "the voice download needs your agreement: run it in a terminal, "
                "or add --yes to agree on the command line",
                Exit.USAGE,
            )
        size = _mb(sum(f.size for f in missing))
        try:
            answer = env.ask(f"Download about {size} now? [y/N] ")
        except EOFError:
            answer = ""
        if answer.strip().lower() not in ("y", "yes"):
            env.out.write("Nothing was downloaded.\n")
            return Exit.FAILED
    progress = Progress(env, quiet=False)
    try:
        download_voice_files(
            models, progress=progress.download, fetch=env.fetch, languages=languages
        )
    except (NetworkError, DownloadError) as error:
        progress.end()
        raise CliError(
            f"{error}; the files finished so far are kept, so running the download again continues",
            Exit.FAILED,
        ) from error
    finally:
        progress.end()
    env.out.write(f"The voice files are installed in {models}.\n")
    return Exit.OK


# ---- clean ------------------------------------------------------------------------------


def run_clean_command(args: argparse.Namespace, env: CliEnv) -> Exit:
    source = _source(args.file)
    work = _work_folder(args, env, source)
    if not (work / CHUNKS).exists():
        env.out.write(f"{source.name} has no speech cache; nothing to remove.\n")
        return Exit.OK
    freed = clean_work_folder(work)
    env.out.write(f"Removed the speech cache of {source.name} ({_mb(freed)}).\n")
    return Exit.OK


# ---- listen -----------------------------------------------------------------------------

_LISTEN_ERRORS: dict[str, tuple[str, Exit]] = {
    "listen.no_audiobook": (
        "no audiobook of {name} in {work}; run `" + PROG + " convert` first",
        Exit.NOT_FOUND,
    ),
    "listen.other_version": (
        "the audiobook in {work} was made from another version of {name}; run `"
        + PROG
        + " convert` again",
        Exit.FAILED,
    ),
    "listen.broken": ("the record of the audiobook in {work} can't be read", Exit.FAILED),
    "listen.missing": ("the audiobook files are not in {folder}", Exit.NOT_FOUND),
    "listen.changed": (
        "the files in {folder} now belong to another audiobook; run `" + PROG + " convert` again",
        Exit.FAILED,
    ),
}


def _listen_problem(book: Audiobook, document: str) -> str | None:
    """Why `sci2audio listen` can't open `book`, the audiobook of the file `document` in the
    one folder given, as a key of `_LISTEN_ERRORS`; None when it can. It opens what plays:
    a finished audiobook whose files are all there, or the chapters an unfinished run made
    so far, as the Listen page plays them (#1530); its laid-out document must be readable."""
    current = book.plays
    if current is None:
        cause = book.cause
        key = "listen.no_audiobook" if cause is None else cause.key
        if key == "listen.broken" and book.recorded_source not in (None, document):
            return "listen.other_version"
        return key
    return "listen.broken" if book.laid_out is None else None


def run_listen_command(args: argparse.Namespace, env: CliEnv) -> Exit:
    """Open the audiobook `convert` made of FILE in the player (#154). The folders are
    named as for `convert`: `--work-folder` or the project folder, `-o` or the settings
    file's output folder or the file's own folder. Nothing is taken from a path written in
    a file, and the server serves these two folders read-only (D-295). FILE itself goes to
    the server too, read only for the player's figures (#580)."""
    source = _source(args.file)
    work = _work_folder(args, env, source).absolute()
    folder = args.output
    if folder is None and not args.ignore_settings:
        folder = load_settings(env.config_file())[0].output_folder
    folder = (folder or source.absolute().parent).absolute()
    try:
        document = file_id(source)  # streamed, and read once with the default work folder
    except OSError as error:
        raise CliError(
            f"{source}: cannot be read ({error.strerror or error})", Exit.UNREADABLE
        ) from error
    book = audiobook_in(work, document, folder)
    problem = _listen_problem(book, document)
    if problem is not None:
        message, code = _LISTEN_ERRORS.get(problem, _LISTEN_ERRORS["listen.broken"])
        raise CliError(message.format(name=source.name, work=work, folder=folder), code)
    import sci2audio.web  # the web framework only for this command; `run` looked up late

    job = sci2audio.web.OutsideJob(document, source.name, work, folder, source.absolute())
    listed = book.listed
    if listed is not None and listed.chapters is not None and book.state is AudiobookState.PARTIAL:
        made, planned = listed.chapters
        env.out.write(
            f"{source.name}: its audiobook, {made} of {planned} chapters, is on the start page "
            f"of the interface; the files of the others are no longer in {folder}.\n"
        )
    elif listed is not None and listed.chapters is not None:  # a book still growing
        made, planned = listed.chapters
        env.out.write(
            f"{source.name}: its audiobook so far, {made} of {planned} chapters, is on the "
            "start page of the interface.\n"
        )
    else:
        env.out.write(f"{source.name}: its audiobook is on the start page of the interface.\n")
    return Exit(sci2audio.web.run(open_browser=not args.no_browser, outside=(job,)))


# ---- ui ---------------------------------------------------------------------------------


def run_ui_command(args: argparse.Namespace, env: CliEnv) -> Exit:
    from sci2audio.web import run as serve  # loads the web framework only for this command

    return Exit(serve(open_browser=not args.no_browser))


COMMANDS: tuple[Command, ...] = (
    Command(
        "script",
        "write the listening script and the report (no voice needed)",
        "Read FILE and write what the voice would say (FILE.script.txt) and the report of "
        "every change (FILE.report.json, FILE.report.md). Lists the chapters to choose from.",
        add_script,
        run_script_command,
        _categories_help,
    ),
    Command(
        "convert",
        "make the audiobook: an M4B with chapters, an MP3 per chapter and a read-along file",
        "Make the audiobook of FILE. Running the same command again continues an interrupted "
        "run: sentences already spoken are taken from the speech cache.",
        add_convert,
        run_convert_command,
        _categories_help,
    ),
    Command(
        "voices",
        "list the voices; `voices download` installs their files",
        "List the voices and whether their files are installed. `voices download` shows "
        "what it fetches and asks before anything is downloaded.",
        add_voices,
        run_voices_command,
    ),
    Command(
        "clean",
        "remove the speech cache of FILE",
        "Remove the speech cache of FILE (the spoken sentences kept for a quick rerun). The "
        "audiobook and the records stay.",
        add_clean,
        run_clean_command,
    ),
    Command(
        "listen",
        "open the audiobook `convert` made in the player, with the text",
        "Open the audiobook `convert` made of FILE in the sci2audio interface (127.0.0.1 "
        "only): the player shows the text and follows the reading. Name the folders as for "
        "convert. The interface only plays it; press Ctrl-C to stop it.",
        add_listen,
        run_listen_command,
    ),
    Command(
        "ui",
        "open the sci2audio interface in your browser (it stays on this computer)",
        "Start the sci2audio interface on this computer (127.0.0.1 only) and open it in "
        "your browser. Press Ctrl-C to stop it.",
        add_ui,
        run_ui_command,
    ),
)


# ---- running ----------------------------------------------------------------------------

_JOB_ERRORS: tuple[tuple[type[JobError], Exit, str], ...] = (
    (UnsupportedFileError, Exit.UNSUPPORTED, ""),
    (UnreadableFileError, Exit.UNREADABLE, ""),
    # before its base class: the other choice is to keep the settings (#726)
    (SettingsChangedError, Exit.EXISTS, " (add --keep-settings or --overwrite)"),
    (OutputExistsError, Exit.EXISTS, " (add --overwrite)"),
    (JobBusyError, Exit.BUSY, ""),
    (JobCancelledError, Exit.INTERRUPTED, "; run the same command again to continue"),
)


def _job_error(error: JobError) -> tuple[str, Exit]:
    for kind, code, hint in _JOB_ERRORS:
        if isinstance(error, kind):
            return f"{error}{hint}", code
    return str(error), Exit.FAILED


def run(argv: Sequence[str] | None, env: CliEnv) -> int:
    """Parse `argv`, run the command and return its exit code (argparse may exit with 0
    for --help and --version, or 2 for a bad option)."""
    parser = build_parser(env)
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help(env.err)
        return int(Exit.USAGE)
    try:
        return int(args.run(args, env))
    except CliError as error:
        return _fail(env, str(error), error.code)
    except JobError as error:
        message, code = _job_error(error)
        return _fail(env, message, code)
    except KeyboardInterrupt:
        return _fail(env, "stopped; run the same command again to continue", Exit.INTERRUPTED)
    except Exception as error:  # a bug: one line, never a traceback (D-212)
        return _fail(
            env,
            f"unexpected error, this is a bug in sci2audio ({type(error).__name__}: {error})",
            Exit.FAILED,
        )


def _fail(env: CliEnv, message: str, code: Exit) -> int:
    env.err.write(f"{PROG}: {message}\n")
    env.err.flush()
    return int(code)


def main(argv: Sequence[str] | None = None) -> int:
    own_warnings_only()  # sci2audio's own warnings, never a library's (#143)
    # A packaged build starts itself again for each PDF reader process (D-581); this hands
    # such a start to the reader. In a plain Python install it does nothing.
    multiprocessing.freeze_support()
    return run(argv, CliEnv.real())


if __name__ == "__main__":
    raise SystemExit(main())
