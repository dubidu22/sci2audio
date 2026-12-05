"""TeX's American hyphenation patterns and the Liang matcher that reads them (ADR 0003, #1870).

The pattern file ships unmodified with its notice (FSFAP-no-warranty-disclaimer); the matcher
gives the places a TeX-set paper may break a word at, as TeX does with these patterns and
Knuth's exceptions.
"""

import hashlib
from importlib.resources import files

import pytest
from hypothesis import given
from hypothesis import strategies as st

from sci2audio.textprep.hyphenation import PATTERN_FILE, american, parse

# hyph-utf8's hyph-en-us.tex, version 2005-05-30 (THIRD_PARTY_LICENSES.md)
SHA256 = "f4ffcd96c5cbc886bdad23f95dcae8edc3cd3620eae62f7946eceda97c4e68f8"
NOTICE = (
    "Copying and distribution of this file, with or without modification,\n"
    "%         are permitted in any medium without royalty provided the copyright\n"
    "%         notice and this notice are preserved."
)


def pattern_file() -> bytes:
    return (files("sci2audio.textprep") / "data" / "en" / PATTERN_FILE).read_bytes()


def shown(word: str) -> str:
    """The word with a hyphen at each place it may be broken at."""
    places = sorted(american().breaks(word))
    return "-".join(word[a:b] for a, b in zip([0, *places], [*places, len(word)], strict=True))


def test_the_pattern_file_ships_unmodified_with_its_notice() -> None:
    data = pattern_file()
    assert hashlib.sha256(data).hexdigest() == SHA256
    assert NOTICE in data.decode("ascii")
    assert "Copyright (C) 1990, 2004, 2005 Gerard D.C. Kuiken" in data.decode("ascii")


def test_every_pattern_and_exception_is_read() -> None:
    patterns = american()
    assert len(patterns.patterns) == 4938
    assert len(patterns.exceptions) == 14
    assert patterns.longest == 9


@pytest.mark.parametrize(
    ("word", "breaks"),
    [
        ("hyphenation", "hy-phen-ation"),  # Liang's own example
        ("information", "in-for-ma-tion"),
        ("children", "chil-dren"),
        ("concatenation", "con-cate-na-tion"),
        ("setup", "set-up"),
        ("sidejump", "side-jump"),
        # where the corpus papers' authors wrote the hyphen: no break there (#1336, ADR 0003)
        ("burnin", "burnin"),
        ("domainadaptive", "do-mainadap-tive"),
        ("contentaddressable", "con-tentad-dress-able"),
        ("passedthrough", "passedthrough"),
        ("followup", "fol-lowup"),
        ("women", "women"),
    ],
)
def test_the_patterns_break_these_words_so(word: str, breaks: str) -> None:
    assert shown(word) == breaks


@pytest.mark.parametrize(
    ("word", "breaks"),
    [("table", "ta-ble"), ("present", "present"), ("associates", "as-so-ciates")],
)
def test_knuths_exceptions_win_over_the_patterns(word: str, breaks: str) -> None:
    assert shown(word) == breaks


def test_case_does_not_count() -> None:
    assert shown("Information") == "In-for-ma-tion"
    assert american().breaks("BURNIN") == frozenset()


@pytest.mark.parametrize("word", ["naïve", "co2", "x-ray", "", "Schrödinger"])
def test_a_word_of_other_characters_than_a_to_z_has_no_known_break(word: str) -> None:
    assert american().breaks(word) == frozenset()


def test_a_small_file_reads_as_liangs_algorithm_reads_it() -> None:
    patterns = parse(
        "% a comment with \\patterns{ zz1zz }\n"
        "\\patterns{ % the start\n.a1b 2bc c3d\n}\n\\hyphenation{ ab-c-d }\n"
    )
    assert patterns.patterns == {".ab": (0, 0, 1, 0), "bc": (2, 0, 0), "cd": (0, 3, 0)}
    assert patterns.exceptions == {"abcd": frozenset({2, 3})}
    assert patterns.longest == 3
    assert patterns.breaks("ab") == frozenset({1})  # ".a1b": odd, a break
    assert patterns.breaks("abc") == frozenset()  # "2bc" outvotes it: even, none
    assert patterns.breaks("acd") == frozenset({2})  # "c3d"
    assert patterns.breaks("abcd") == frozenset({2, 3})  # the exception, not the patterns


@given(st.text("abcdefghijklmnopqrstuvwxyz", max_size=20))
def test_a_break_is_always_inside_the_word(word: str) -> None:
    assert all(0 < place < len(word) for place in american().breaks(word))
