"""The stored answers of one document: `choices.json` in its work folder (#1645).

What a decider answered is kept so that a second run, resume, the player and the finished
audiobook's script take the same readings without a request, and nothing paid for is
asked again. The file also counts what the document's requests have cost, per model: the
spending limit is for the document, all jobs told.

The file is rewritten in full, atomically, after every reply. A file that is missing or
cannot be read as this format counts as empty: the spots are asked again, nothing fails.
It is not part of the chunk cache, so cleaning a work folder keeps it.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import asdict
from pathlib import Path

from sci2audio.app.chooser import REFUSED, Chooser
from sci2audio.app.cost import Usage
from sci2audio.app.files import write_text_atomically
from sci2audio.app.prompt import SCHEMA
from sci2audio.app.settings import JobSettings

CHOICES_FILE = "choices.json"
FORMAT = "sci2audio-choices"
VERSION = 1
_ANSWERS = frozenset(
    [*SCHEMA["properties"]["answers"]["items"]["properties"]["choice"]["enum"], REFUSED]
)
_COUNTS = tuple(asdict(Usage()))


def stored_only(settings: JobSettings, work: Path) -> Chooser | None:
    """The chooser of a job that sends no request: it takes the answers stored in the work
    folder and never writes there, so it needs no lock. None when the job has the AI
    chooser off."""
    if not settings.ai:
        return None
    return Chooser(settings.ai_model, ChoiceFile(work / CHOICES_FILE))


class ChoiceFile:
    """A `ChoiceStore` on one file. It is read once, when first used; a job that writes
    holds the work folder's lock, so no other writer changes it meanwhile."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._answers: dict[str, str] | None = None
        self._spent: dict[str, Usage] = {}

    def get(self, key: str) -> str | None:
        return self._read().get(key)

    def put(self, model: str, answers: Mapping[str, str], usage: Usage) -> None:
        """Add these answers and this usage of `model`, and write the file."""
        stored = self._read()
        stored.update(answers)
        self._spent[model] = self._spent.get(model, Usage()) + usage
        data = {
            "format": FORMAT,
            "version": VERSION,
            "answers": stored,
            "spent": {name: asdict(used) for name, used in self._spent.items()},
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(data, ensure_ascii=False, indent=1) + "\n"
        write_text_atomically(self.path, text, overwrite=True)

    def spent(self) -> Mapping[str, Usage]:
        self._read()
        return dict(self._spent)

    def stamp(self) -> str:
        """A hash of the stored answers, "" when there are none. What a request cost is
        not in it: spending changes no reading."""
        answers = self._read()
        if not answers:
            return ""
        canonical = json.dumps(answers, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(canonical.encode()).hexdigest()

    def _read(self) -> dict[str, str]:
        if self._answers is None:
            self._answers, self._spent = _load(self.path)
        return self._answers


def _load(path: Path) -> tuple[dict[str, str], dict[str, Usage]]:
    """The file's answers and spending, or nothing of either if any of it is not as this
    version writes it: half a file is not trusted."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, {}
    if (
        not isinstance(data, dict)
        or data.get("format") != FORMAT
        or data.get("version") != VERSION
        or isinstance(data.get("version"), bool)
    ):
        return {}, {}
    answers, spent = data.get("answers"), data.get("spent")
    if not isinstance(answers, dict) or not isinstance(spent, dict):
        return {}, {}
    if not all(isinstance(answer, str) and answer in _ANSWERS for answer in answers.values()):
        return {}, {}
    usage: dict[str, Usage] = {}
    for model, counts in spent.items():
        if not isinstance(counts, dict) or set(counts) != set(_COUNTS):
            return {}, {}
        if not all(
            isinstance(count, int) and not isinstance(count, bool) and count >= 0
            for count in counts.values()
        ):
            return {}, {}
        usage[model] = Usage(**counts)
    return dict(answers), usage
