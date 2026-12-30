"""Each short-form rule looks for its letters before it scans a text (#2952)."""

import re
import tomllib
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from sci2audio.textprep import short_forms
from sci2audio.textprep.printed_ways import (
    NOT_KNOWN,
    _past,
    _short_group,
    printed_ways,
    without_spaces,
)

TABLES = {
    "en": short_forms._ENGLISH,
    "de": short_forms._GERMAN,
    "before the list": short_forms._BEFORE_THE_LIST,
}
_KNOWN = [rule for table in TABLES.values() for rule, _ in table if printed_ways(rule) != NOT_KNOWN]
REGRESSION = Path(__file__).parents[1] / "regression"


def _strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        value = list(value.values())
    return [text for part in value for text in _strings(part)] if isinstance(value, list) else []


@pytest.mark.parametrize(
    ("name", "table"),
    [("english.toml", "en"), ("german.toml", "de"), ("german.toml", "before the list")],
)
def test_looking_for_the_letters_first_loses_no_match(name: str, table: str) -> None:
    cases = _strings(tomllib.loads((REGRESSION / name).read_text(encoding="utf-8")))
    # in small pieces: in one long text every short form is somewhere, and nothing is skipped
    pieces = ["\n".join(cases[start : start + 40]) for start in range(0, len(cases), 40)]
    for piece in pieces:
        found = [
            (match.re, match.span(), said) for match, said in short_forms._matches(table, piece)
        ]
        assert found == [
            (rule, match.span(), said)
            for rule, said in TABLES[table]
            for match in rule.finditer(piece)
        ]


@pytest.mark.parametrize("table", TABLES)
def test_nearly_every_rule_knows_its_letters(table: str) -> None:
    unknown = [rule.pattern for rule, _ in TABLES[table] if printed_ways(rule) == NOT_KNOWN]
    assert len(unknown) <= len(TABLES[table]) / 20, unknown


@pytest.mark.parametrize(
    ("pattern", "ways"),
    [
        (r"(?<=\d\s)(?P<short>Beob\.)(?!\w)", ["Beob."]),
        (r"(?P<short>Part\.\s)(?=[A-Z])", ["Part."]),
        (r"(?P<short>std\.|Std\.)", ["Std.", "std."]),
        (r"(?P<short>[Ss]td\.)", ["Std.", "std."]),
        (r"(?P<short>Sept?\.)", ["Sep.", "Sept."]),
        (r"(?P<short>Abb\.?)", ["Abb"]),  # "Abb." holds it
        (r"(?P<short>o\.\s?J\.)(?!\w)", ["o.J."]),
        (r"(?P<short>Gr(?:un)?dst\.)", ["Grdst.", "Grundst."]),
        ("(?P<short>\\s?[\\u2013-][ \\u00a0]?)(?=\\d)", ["-", "\u2013"]),
        (r"(?P<short>/(?:Oder(?!\w)|O\.))", ["/O.", "/Oder"]),
        (r"(?P<short>\s{1,2}ha\b)", ["ha"]),
        (r"[)|](?P<short>obs\.)", ["obs."]),
    ],
)
def test_the_ways_a_short_form_is_printed(pattern: str, ways: list[str]) -> None:
    assert list(printed_ways(re.compile(pattern))) == ways


@pytest.mark.parametrize(
    "pattern",
    [
        r"(?P<short>\w+\.)",
        r"(?P<short>[a-z]\.)",
        r"(?P<short>[^x]\.)",
        r"(?P<short>a+\.)",
        r"(?P<short>a?)b",
        r"(?i:the)\s(?P<short>obs\.)",
        r"(?i)(?P<short>obs\.)",
        r"(?P<short>obs\.)?x",  # it need not be there
        r"(?:(?P<short>obs\.)|x)",
        r"(?P<short>obs\.)|x",
        r"(?=(?P<short>obs\.))",
        r"(?P<short>(?:a|b|c|d|e)(?:a|b|c|d|e)(?:a|b|c|d|e)\.)",  # 125 ways
        r"obs\.",
    ],
)
def test_what_is_not_certain_is_not_known(pattern: str) -> None:
    assert printed_ways(re.compile(pattern)) == NOT_KNOWN


@given(st.sampled_from(_KNOWN), st.data())
def test_every_text_a_way_is_missing_from_has_no_match(
    rule: re.Pattern[str], data: st.DataObject
) -> None:
    """The short group alone, as the regex engine itself prints it: each print holds a way."""
    source = rule.pattern
    start = _short_group(source)
    short = re.sub(r"\(\?<?[=!][^()]*\)", "", source[start : _past(source, start)])
    try:
        printed = data.draw(st.from_regex(short, fullmatch=True))
    except re.error:
        return
    assert any(way in without_spaces(printed) for way in printed_ways(rule)), (short, printed)
