"""Where TeX's American hyphenation patterns let a typesetter break an English word (ADR 0003).

The line-end hyphens step asks this only where its own rules fall back to joining (rule 6): a
TeX-set paper breaks a word at a line end only where the patterns allow it, so a hyphen at a
break the patterns forbid is one the author wrote ("burn-in": "burnin" has no break after
"burn", #1336). The patterns are `data/en/hyph-en-us.tex` from hyph-utf8 (Kuiken's
`ushyphmax`, Liang's and Knuth's patterns with his exceptions), shipped unmodified with its
notice (FSFAP-no-warranty-disclaimer, `THIRD_PARTY_LICENSES.md`), read by Liang's algorithm
here, so no dependency is needed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache
from importlib.resources import files

PATTERN_FILE = "hyph-en-us.tex"
_BODY = r"\\{name}\s*\{{(?P<body>[^}}]*)\}}"


@dataclass(frozen=True)
class Patterns:
    """Liang's patterns and the exceptions of one pattern file."""

    patterns: dict[str, tuple[int, ...]]  # letters -> the value before each and after the last
    exceptions: dict[str, frozenset[int]]  # a word -> its breaks, as `breaks` gives them
    longest: int  # letters of the longest pattern

    def breaks(self, word: str) -> frozenset[int]:
        """The places `word` may be broken at: k for a break between `word[:k]` and
        `word[k:]`, 0 < k < len(word). Case does not count; a word with anything but the
        letters a to z has none the patterns could know, so none are given."""
        word = word.lower()
        if not re.fullmatch("[a-z]+", word):
            return frozenset()
        if word in self.exceptions:
            return self.exceptions[word]
        dotted = f".{word}."
        values = [0] * (len(dotted) + 1)
        for start in range(len(dotted)):
            for end in range(start + 1, min(len(dotted), start + self.longest) + 1):
                found = self.patterns.get(dotted[start:end])
                if found is not None:
                    for offset, value in enumerate(found):
                        if value > values[start + offset]:
                            values[start + offset] = value
        # the place before word[k] is the place before dotted[k + 1]
        return frozenset(k for k in range(1, len(word)) if values[k + 1] % 2)


def parse(text: str) -> Patterns:
    """The patterns and exceptions of a TeX pattern file (`\\patterns{...}`,
    `\\hyphenation{...}`), its comments left out."""
    plain = "\n".join(line.split("%", 1)[0] for line in text.splitlines())
    patterns: dict[str, tuple[int, ...]] = {}
    for token in _body(plain, "patterns").split():
        letters = re.sub(r"\d", "", token)
        values = [0] * (len(letters) + 1)
        at = 0
        for char in token:
            if char.isdigit():
                values[at] = int(char)
            else:
                at += 1
        patterns[letters] = tuple(values)
    exceptions = {}
    for token in _body(plain, "hyphenation").split():
        parts = token.lower().split("-")
        places = [len("".join(parts[:index])) for index in range(1, len(parts))]
        exceptions["".join(parts)] = frozenset(places)
    return Patterns(patterns, exceptions, max(map(len, patterns)))


def _body(text: str, name: str) -> str:
    match = re.search(_BODY.format(name=name), text)
    if match is None:
        raise ValueError(f"no \\{name} in the pattern file")
    return match.group("body")


@cache
def american() -> Patterns:
    """TeX's American English patterns, read once."""
    source = files("sci2audio.textprep") / "data" / "en" / PATTERN_FILE
    return parse(source.read_text("ascii"))
