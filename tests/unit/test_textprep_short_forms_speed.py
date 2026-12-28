"""Each short-form rule looks for its letters before it scans a text (#2952)."""

import re
import tomllib
from pathlib import Path

import pytest

from sci2audio.textprep import short_forms

ENGLISH = [pattern for pattern, _ in short_forms._ENGLISH]
GERMAN = [pattern for pattern, _ in (*short_forms._GERMAN, *short_forms._BEFORE_THE_LIST)]
REGRESSION = Path(__file__).parents[1] / "regression"


def _strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        value = list(value.values())
    return [text for part in value for text in _strings(part)] if isinstance(value, list) else []


@pytest.mark.parametrize(("name", "rules"), [("english.toml", ENGLISH), ("german.toml", GERMAN)])
def test_looking_for_the_letters_first_loses_no_match(
    name: str, rules: list[re.Pattern[str]]
) -> None:
    cases = _strings(tomllib.loads((REGRESSION / name).read_text(encoding="utf-8")))
    # in small pieces: in one long text every short form is somewhere, and nothing is skipped
    pieces = ["\n".join(cases[start : start + 40]) for start in range(0, len(cases), 40)]
    for rule in filter(short_forms._printed, rules):  # any other rule always scans
        for piece in pieces:
            found = [match.span() for match in short_forms._matches(rule, piece)]
            assert found == [match.span() for match in rule.finditer(piece)], rule.pattern


@pytest.mark.parametrize("rules", [ENGLISH, GERMAN], ids=["en", "de"])
def test_most_rules_know_their_letters(rules: list[re.Pattern[str]]) -> None:
    assert len([rule for rule in rules if short_forms._printed(rule)]) > len(rules) / 2


@pytest.mark.parametrize(
    ("pattern", "letters"),
    [
        (r"(?<=\d\s)(?P<short>Beob\.)(?!\w)", "Beob."),
        (r"(?P<short>Part\.\s)(?=[A-Z])", "Part."),
        (r"(?P<short>std\.|Std\.)", ""),
        (r"(?P<short>Abb\.?)", ""),
        (r"(?i:the)\s(?P<short>obs\.)", ""),
        (r"(?i)(?P<short>obs\.)", ""),
    ],
)
def test_only_plain_letters_are_looked_for(pattern: str, letters: str) -> None:
    assert short_forms._printed(re.compile(pattern)) == letters
