"""No number loses its sound in the English voice, whatever the tagger calls it (#2705)."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from sci2audio.voices.english_tags import no_markup, sounding


@dataclass
class Token:
    text: str
    tag_: str


@pytest.mark.parametrize(
    ("text", "tag", "kept"),
    [
        ("-3", ":", "CD"),
        ("-10", ".", "CD"),
        ("+4", "NFP", "CD"),
        ("-80", "$", "CD"),
        ("Davinci-003", "''", "NNP"),
        ("Contact_ZIP", "NFP", "NNP"),
        ("+", ".", "SYM"),
        ("→", "NFP", "SYM"),
        ("%", "''", "SYM"),
    ],
)
def test_a_token_with_a_sound_is_no_punctuation(text: str, tag: str, kept: str) -> None:
    [token] = sounding([Token(text, tag)])
    assert token.tag_ == kept


@pytest.mark.parametrize(
    ("text", "tag"),
    [
        ("-3", "CD"),  # a tag that keeps the sound stays
        ("word", "NN"),
        (".", "."),
        ("--", ":"),
        ("…", ":"),
        ("(", "-LRB-"),
        ("”", "''"),
        ("$", "$"),  # misaki says a currency after its amount
        ("\u2019s", "''"),
        ("US$", "$"),
        ("x", "NFP"),  # all letters: misaki says it
    ],
)
def test_any_other_token_keeps_its_tag(text: str, tag: str) -> None:
    [token] = sounding([Token(text, tag)])
    assert token.tag_ == tag


@pytest.mark.parametrize(
    ("printed", "given"),
    [
        ("mean [0.5](2) here", "mean (0.5)(2) here"),
        ("E[X](t) and F[f](x)", "E(X)(t) and F(f)(x)"),
        ("[a] (b)", "[a] (b)"),
        ("from [0, 1] on", "from [0, 1] on"),
        ("[a](b", "[a](b"),
    ],
)
def test_brackets_side_by_side_are_no_markup(printed: str, given: str) -> None:
    assert no_markup(printed) == given
    assert len(given) == len(printed)  # no offset into the text moves
