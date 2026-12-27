"""The listener's local list of meanings (#347). Read a whole file or reject it."""

import tomllib
from collections.abc import Mapping
from dataclasses import asdict
from pathlib import Path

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
            term = Abbreviation(**row)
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
