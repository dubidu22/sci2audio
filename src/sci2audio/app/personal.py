"""The listener's local list of meanings (#347). Read a whole file or reject it."""

import json
import tomllib
from collections.abc import Mapping
from dataclasses import asdict
from pathlib import Path
from threading import Lock

from sci2audio.app.files import write_text_atomically
from sci2audio.textprep.personal import Abbreviation


def read_list(folder: Path) -> tuple[Abbreviation, ...]:
    path = folder / "abbreviations.toml"
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return ()
    except (OSError, ValueError) as error:
        raise ValueError(f"{path}: {error}") from error
    if type(data.get("version")) is not int or data["version"] != 1:
        raise ValueError(f"{path}: expected version = 1")
    if extra := data.keys() - {"version", "entry"}:
        raise ValueError(f"{path}: unknown setting {min(extra)}")
    rows = data.get("entry", [])
    if not isinstance(rows, list):
        raise ValueError(f"{path}: use [[entry]] for each abbreviation")
    found: dict[tuple[str, str], Abbreviation] = {}
    for number, row in enumerate(rows, 1):
        try:
            if not isinstance(row, dict) or row.keys() - {"language", "short", "meaning", "say"}:
                raise ValueError("expected language, short, meaning and optional say")
            term = Abbreviation(**row, explicit_say="say" in row)
            key = term.language, term.short
            if key in found:
                raise ValueError(f"duplicate {term.language} {term.short}")
            found[key] = term
        except (TypeError, ValueError) as error:
            raise ValueError(f"{path}: entry {number}: {error}") from error
    return tuple(found.values())


def personal_data(entries: tuple[Abbreviation, ...]) -> dict[str, object]:
    """Only matched entries belong to an audiobook. Keep legacy hashes for empty lists."""
    return {"personal": [asdict(entry) for entry in entries]} if entries else {}


def recorded_personal(data: Mapping[str, object]) -> tuple[Abbreviation, ...]:
    rows = data.get("personal", [])
    if not isinstance(rows, list):
        raise ValueError("invalid abbreviation record")
    try:
        return tuple(Abbreviation(**row) for row in rows)
    except TypeError as error:
        raise ValueError("invalid abbreviation entry") from error


_OVERRIDES = "glossary-overrides.json"
_write_lock = Lock()
Overrides = dict[tuple[str, str], dict[str, str]]


def _resolve(
    language: str, short: str, fields: dict[str, str], base: Abbreviation | None = None
) -> Abbreviation:
    if fields.keys() - {"meaning", "say", "full"} or not all(
        isinstance(v, str) for v in fields.values()
    ):
        raise ValueError("expected meaning, say or full")
    if fields.get("say") == "inherit":
        raise ValueError("omit say to inherit")
    return Abbreviation(
        language,
        short,
        fields.get("meaning", base.meaning if base else ""),
        fields.get("say", base.say if base else "inherit"),
        fields.get("full", "default"),
        "document" if "meaning" in fields else "list" if base else "paper",
        "say" in fields or (base is not None and base.explicit_say),
    )


def read_overrides(work: Path) -> Overrides:
    path = work / _OVERRIDES
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if (
            not isinstance(data, dict)
            or data.keys() != {"version", "entries"}
            or type(data["version"]) is not int
            or data["version"] != 1
            or not isinstance(data["entries"], list)
        ):
            raise ValueError("expected version 1 and entries")
        result: Overrides = {}
        for row in data["entries"]:
            if not isinstance(row, dict):
                raise ValueError("expected an entry")
            language, short = row.pop("language"), row.pop("short")
            _resolve(language, short, row)
            if (language, short) in result or not row:
                raise ValueError(f"duplicate or empty override for {language} {short}")
            result[language, short] = row
        return result
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, TypeError, KeyError) as error:
        raise ValueError(f"{path}: {error}") from error


def save_override(work: Path, language: str, short: str, fields: dict[str, str]) -> None:
    """Replace one sparse row. An empty row restores all inherited settings."""
    _resolve(language, short, fields)
    with _write_lock:
        rows = read_overrides(work)
        if fields:
            rows[language, short] = fields
        else:
            rows.pop((language, short), None)
        entries = [
            {"language": lang, "short": key, **row} for (lang, key), row in sorted(rows.items())
        ]
        write_text_atomically(
            work / _OVERRIDES,
            json.dumps({"version": 1, "entries": entries}, ensure_ascii=False, indent=2) + "\n",
            overwrite=True,
        )


def read_rules(folder: Path, work: Path) -> tuple[Abbreviation, ...]:
    entries = {(e.language, e.short): e for e in read_list(folder)}
    for key, fields in read_overrides(work).items():
        entries[key] = _resolve(*key, fields, entries.get(key))
    return tuple(entries.values())
