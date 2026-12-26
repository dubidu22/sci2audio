"""What the English front end (misaki) would leave unsaid (#2705).

misaki gives a token no sound where spaCy tags it as punctuation, unless it is all letters. The
small spaCy model often tags a negative number so: "The value -3 fell" was said "The value
fell". It also reads "[a](b)" as markup of its own and drops "(b)".

`sounding_pipeline` corrects the tags of such tokens on their way from spaCy to misaki;
`no_markup` hands "[a](b)" over as "(a)(b)".
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from typing import Any

# part of the English voice's version in the chunk cache key: raised when a change here makes a
# text sound different, so that no audio with a gap is used again
ENGLISH_TAGS = 1

# misaki's `PUNCT_TAGS`; of the tokens tagged "$" only a number is wrong ("equals -80,"): it says
# a currency sign after its amount
_SILENT_TAGS = frozenset([".", ",", "-LRB-", "-RRB-", "``", '""', "''", ":", "$", "#", "NFP"])
_NUMBER = re.compile(r"[+\-\u2212]?[\d.,]*\d[\d.,]*")
_MARKUP = re.compile(r"\[([^\]]+)\](?=\([^)]*\))")


def sounding[Tokens: Iterable[Any]](tokens: Tokens) -> Tokens:
    """`tokens` with a tag that lets misaki say each one that is more than punctuation."""
    for token in tokens:
        if token.tag_ in _SILENT_TAGS:
            token.tag_ = _tag(token.text, token.tag_)
    return tokens


def _tag(text: str, tag: str) -> str:
    if _NUMBER.fullmatch(text):
        return "CD"
    # said already; "'s" is no word of its own
    if tag == "$" or text.isalpha() or text[0] in "'\u2019":
        return tag
    if any(char.isalnum() for char in text):
        return "NNP"
    if any(unicodedata.category(char).startswith("S") or char in "%&@" for char in text):
        return "SYM"
    return tag


def sounding_pipeline(pipeline: Any) -> Any:
    """kokoro's English `pipeline`, its front end given corrected tags."""
    tagger = pipeline.g2p.nlp
    pipeline.g2p.nlp = lambda text: sounding(tagger(text))
    return pipeline


def no_markup(text: str) -> str:
    """`text` with "[a](b)" as "(a)(b)", one character for one, so no offset moves."""
    return _MARKUP.sub(r"(\1)", text)
