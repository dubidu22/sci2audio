"""The settings file: the person's choices kept between runs (playbook 3.4).

A JSON file in the user's configuration folder (`default_config_file`, from platformdirs).
Only the command line and the server read and write it; a job gets its settings passed in
and never touches the file. The chosen chapters are not kept: they belong to one document.
A missing, unreadable or broken file never stops the program: what can't be read falls
back to the default, with a warning the caller shows.
"""

from __future__ import annotations

import hashlib
import json
import time
from functools import lru_cache
from pathlib import Path
from typing import TypedDict

import platformdirs

from sci2audio.app.files import write_text_atomically
from sci2audio.app.settings import (
    CONFIG_VERSION,
    FOLDER_LIMIT,
    MAX_SPEED,
    MIN_SPEED,
    NAME_LIMIT,
    SAVED_SETTINGS,
    JobSettings,
    saved_form,
)
from sci2audio.textprep import Category
from sci2audio.voices import available_voices

CONFIG_NAME = "settings.json"
KEPT = SAVED_SETTINGS  # the settings the file keeps


class _Kept(TypedDict, total=False):
    """Kept settings read from the file, each already of its JobSettings field's type."""

    language: str
    switched_off: frozenset[Category]
    skipped_silently: frozenset[Category]
    voice: str
    speed: float
    letter_pace: str
    acronym_full_uses: int
    acronym_scope: str
    footnote_hints: tuple[tuple[str, str], ...]
    subtitles: bool
    output_folder: Path | None
    ai: bool
    ai_model: str


def default_config_file() -> Path:
    """Where the settings file lives: the user's configuration folder for sci2audio.

    Windows `%APPDATA%\\sci2audio`, macOS `~/Library/Application Support/sci2audio`,
    Linux `$XDG_CONFIG_HOME/sci2audio` (usually `~/.config/sci2audio`).
    """
    folder = platformdirs.user_config_path("sci2audio", appauthor=False, roaming=True)
    return folder / CONFIG_NAME


def default_models_folder() -> Path:
    """Where the voice setup puts the voice files (D-164): the user's data folder, not the
    cache, so a system clean-up never deletes the 355 MB download."""
    return platformdirs.user_data_path("sci2audio", appauthor=False) / "models"


def default_projects_root() -> Path:
    """The folder that holds one project data folder per document (D-747, #469): the
    user's data folder, so no system clean-up deletes a project's markers, position or copy
    of the file, and not Documents, which is often synced. macOS `~/Library/Application
    Support/sci2audio/projects`, Linux `~/.local/share/sci2audio/projects`, Windows
    `%LOCALAPPDATA%\\sci2audio\\projects`."""
    return platformdirs.user_data_path("sci2audio", appauthor=False) / "projects"


def default_legacy_root() -> Path:
    """Where the working folders were before #469 (D-164): `<user cache>/sci2audio/jobs`.
    Only the migration (`app.projects`) and the listing of a folder not moved yet read it."""
    return platformdirs.user_cache_path("sci2audio", appauthor=False) / "jobs"


def default_work_folder(source: Path) -> Path:
    """The working folder of a job (D-164, D-747): one per source file, named by the first
    16 hex digits of the file's SHA-256, in the projects root. The same file under another
    name or in another folder gets the same folder, so its chunks are used again.
    Raises OSError if the file can't be read. Pure: it moves nothing; the command line
    uses `app.projects.project_work_folder`, which first moves an old folder over."""
    return default_projects_root() / file_id(source)


# A file changed less than this long ago is hashed again on every call: a rewrite in place
# within the file system's clock tick (about 16 ms on Windows) keeps its time and size, so
# they cannot tell the two versions apart yet (as git treats "racy" files).
RACY_NS = 2_000_000_000


def file_id(source: Path) -> str:
    """The first 16 hex digits of the file's SHA-256 (D-198), read in 1 MB blocks. Kept
    while the file's identity, time and size stay, so `sci2audio listen` and the working
    folder read a big file once (#154); a file changed in the last two seconds is read
    each time. Raises OSError if the file can't be read."""
    stat = source.stat()
    path = str(source.absolute())
    if time.time_ns() - stat.st_mtime_ns < RACY_NS:
        return _hash(path)
    return _file_id(path, (stat.st_ino, stat.st_mtime_ns, stat.st_size))


@lru_cache(maxsize=16)
def _file_id(path: str, version: tuple[int, int, int]) -> str:
    return _hash(path)


def _hash(path: str) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()[:16]


def settings_from_data(data: object) -> tuple[JobSettings, list[str]]:
    """Settings from the file's data, and a warning for everything that was left out."""
    if not isinstance(data, dict):
        return JobSettings(), ["the settings file does not hold settings; using the defaults"]
    warnings = []
    version = data.get("version")
    if type(version) is not int or version != CONFIG_VERSION:  # true is not version 1
        warnings.append(f"the settings file has version {version!r}; reading what fits")
    values: _Kept = {}
    for key, value in data.items():
        if key == "version":
            continue
        if key not in KEPT:
            warnings.append(f"unknown setting {key!r} ignored")
            continue
        if key == "footnote_hints":
            values["footnote_hints"], wrong = _footnote_hints(value)
            warnings += wrong
            continue
        try:
            one = _convert(key, value)
            JobSettings(**one)  # check it on its own
        except (TypeError, ValueError) as error:
            warnings.append(f"setting {key!r} ignored: {error}")
        else:
            values.update(one)
    # each is right on its own; together a kind in both keeps its switch, so nothing that
    # was read as printed goes missing without a word (#2329)
    silent = values.get("skipped_silently", frozenset())
    if both := silent & values.get("switched_off", frozenset()):
        names = ", ".join(sorted(both))
        warnings.append(f"setting 'skipped_silently' ignored for {names}: also switched off")
        values["skipped_silently"] = silent - both
    return JobSettings(**values), warnings


def load_settings(file: Path) -> tuple[JobSettings, list[str]]:
    """The settings kept in `file`, and warnings; the defaults if there is no file."""
    try:
        text = file.read_text(encoding="utf-8")
    except FileNotFoundError:
        return JobSettings(), []
    except (OSError, UnicodeDecodeError) as error:
        return JobSettings(), [f"the settings file can't be read ({error}); using the defaults"]
    try:
        data = json.loads(text)
    except (ValueError, RecursionError) as error:  # JSONDecodeError; nesting too deep
        detail = error if isinstance(error, ValueError) else "nested too deeply"
        return JobSettings(), [f"the settings file is damaged ({detail}); using the defaults"]
    return settings_from_data(data)


def save_settings(settings: JobSettings, file: Path) -> None:
    """Keep the settings in `file`, all or nothing (OSError if it can't be written)."""
    file.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(saved_form(settings), ensure_ascii=False, indent=2) + "\n"
    write_text_atomically(file, text, overwrite=True)


def _convert(key: str, value: object) -> _Kept:
    if key == "switched_off":
        return {"switched_off": _categories(value)}
    if key == "skipped_silently":
        return {"skipped_silently": _categories(value)}
    if key == "output_folder":
        if value is None:
            return {"output_folder": None}
        if not isinstance(value, str) or not value:
            raise ValueError(f"expected a folder, got {value!r}")
        folder = Path(_within(value, FOLDER_LIMIT))
        if not folder.is_absolute():
            # the file has no folder of its own to be relative to: a relative one would
            # land wherever the program was started (#1620)
            raise ValueError(f"expected a full path, got {value!r}")
        return {"output_folder": folder}
    if key == "subtitles":
        if not isinstance(value, bool):
            raise ValueError(f"expected true or false, got {value!r}")
        return {"subtitles": value}
    if key == "ai":
        if not isinstance(value, bool):
            raise ValueError(f"expected true or false, got {value!r}")
        return {"ai": value}
    if key == "speed":
        return {"speed": _speed(value)}
    if key == "acronym_full_uses":
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"expected a whole number, got {value!r}")
        return {"acronym_full_uses": value}
    if not isinstance(value, str):
        raise ValueError(f"expected text, got {value!r}")
    if key == "language":
        return {"language": _within(value, NAME_LIMIT)}
    if key == "voice":
        # a name the voice table does not know (a file edited by hand, a voice of an older
        # version) is no saved voice: every voice chosen for a text then starts from none
        # (#1625). Names are matched as written.
        if value and value not in {voice.id for voice in available_voices()}:
            raise ValueError(f"there is no voice {value!r}")
        return {"voice": _within(value, NAME_LIMIT)}
    if key == "letter_pace":
        return {"letter_pace": value}
    if key == "acronym_scope":
        return {"acronym_scope": value}
    if key == "ai_model":
        return {"ai_model": _within(value, NAME_LIMIT)}
    raise ValueError(f"{key!r} is not a kept setting")


def _footnote_hints(value: object) -> tuple[tuple[tuple[str, str], ...], list[str]]:
    """The file's footnote hints, and a warning for each left out: one language's wrong hint
    takes no other's with it (#2334)."""
    kept: tuple[tuple[str, str], ...] = ()
    warnings = []
    # what is no mapping is refused whole, in the settings' own words
    entries = (
        [{language: hint} for language, hint in value.items()]
        if isinstance(value, dict)
        else [value]
    )
    for entry in entries:
        try:
            kept += JobSettings(footnote_hints=entry).footnote_hints  # type: ignore[arg-type]
        except ValueError as error:
            warnings.append(f"setting 'footnote_hints' ignored: {error}")
    return kept, warnings


def _categories(value: object) -> frozenset[Category]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError(f"expected a list of category names, got {value!r}")
    return frozenset(Category(name) for name in value)


def _within(text: str, limit: int) -> str:
    if len(text) > limit:
        raise ValueError(f"expected at most {limit} characters, got {len(text)}")
    return text


def _speed(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):  # true is not 1.0
        raise ValueError(f"expected a number, got {value!r}")
    try:
        return float(value)
    except OverflowError:  # JSON numbers have no size limit; floats do
        raise ValueError(
            f"speed must be between {MIN_SPEED} and {MAX_SPEED}, got a number too big"
        ) from None
