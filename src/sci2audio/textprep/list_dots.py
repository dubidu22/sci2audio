"""The dots of a mathematical list or range (#2902): "k = 0, …, N" is "0 to N", "0, 1, . . . , N"
"0, 1, and so on to N" and "x1 + ... + xn" "x1 plus and so on plus xn". The voice says nothing
for them, and three spaced dots end a sentence. "to" holds for a list that falls too ("N, …, 1").

Dots of prose stay as printed: they stand between words, which are no short symbols."""

from __future__ import annotations

import re
from collections.abc import Iterator

from sci2audio.textprep.notation import Candidate, fold

_GAP = r"[ \u00a0]"
_POINT = r"[\u00b7\u22c5]"
_DOTS = rf"(?:\.{_GAP}?\.{_GAP}?\.|[\u2026\u22ef]|{_POINT}{_GAP}?{_POINT}{_GAP}?{_POINT})"
# short words that a two-letter symbol ("xn", "du") is not told apart from by its letters; "du" is
# one in German only
_NO_SYMBOL = {
    "en": r"(?i:am|an|as|at|be|by|do|go|he|if|in|is|it|me|my|no|of|on|or|so|to|up|us|we|oh|ok|a|I)",
    "de": r"(?i:ab|am|an|da|du|er|es|im|in|ja|je|ob|so|um|wo|zu|na|oh)",
}
_LETTER = r"[A-Za-z\u0370-\u03ff]"
_TOKEN = rf"(?:\d{{1,4}}|{_LETTER}{{1,2}}\d{{0,3}}|{_LETTER}[A-Z]{{1,2}})"
_CLOSERS = r"[)\]}|\u27e9]"
_OPENERS = r"[(\[{|\u27e8]"


def _pattern(language: str) -> re.Pattern[str]:
    no = _NO_SYMBOL[language]
    first = rf"(?<![\w.,/-])(?!{no}(?!\w))\d{{0,3}}{_TOKEN}{_CLOSERS}{{0,2}}"
    last = rf"(?={_OPENERS}{{0,2}}[\u2212-]?(?!{no}(?!\w)){_TOKEN}(?!\w|\.\w))"
    return re.compile(rf"(?P<first>{first})(?P<dots>{_GAP}?,?{_GAP}?{_DOTS}{_GAP}?,?{_GAP}?){last}")


_LISTS = {language: _pattern(language) for language in _NO_SYMBOL}
# what stands before the last item printed before the dots, where there are two or more: "0, 1,
# \u2026" and "(X1, Y1), (X2, Y2), \u2026", but not "(X1, Y1), \u2026"
_ITEM_BEFORE = re.compile(rf"(?:\d|{_LETTER}|{_CLOSERS}),{_GAP}?\Z")
_PAIR_BEFORE = re.compile(rf"\),{_GAP}?\([^()]{{1,30}}\Z")
_SUM = re.compile(rf"(?<=[\w)\]}}|])(?P<sum>{_GAP}?\+{_GAP}?{_DOTS}{_GAP}?\+{_GAP}?)(?=[\w(\[{{|])")
_PLAIN = re.compile(r"[A-Za-z]{1,2}\Z")


def list_dots(text: str, language: str) -> Iterator[Candidate]:
    """What the dots of each mathematical list are read as."""
    if not re.search(r"[.\u2026\u22ef\u00b7\u22c5]", text):
        return
    text = fold(text)  # slanted letters are plain on a second run
    german = language == "de"
    for match in _LISTS[language].finditer(text):
        dots = match["dots"]
        last = re.compile(_TOKEN).search(text, match.end())
        if (
            "," not in dots
            and _PLAIN.search(match["first"])
            and (last is None or _PLAIN.search(last.group()))
        ):
            continue  # "A ... B": two letters with no comma may be an omission
        before = _PAIR_BEFORE if match["first"].endswith(")") else _ITEM_BEFORE
        if before.search(text, max(0, match.start() - 40), match.start()):
            words = " und so weiter bis " if german else ", and so on to "
        else:
            words = " bis " if german else " to "
        yield _read(match, "dots", words)
    said = " plus und so weiter plus " if german else " plus and so on plus "
    for match in _SUM.finditer(text):
        yield _read(match, "sum", said)


def _read(match: re.Match[str], group: str, words: str) -> Candidate:
    printed = match[group].strip()
    return Candidate(*match.span(group), words, f'"{printed}" read as "{words.strip(" ,")}"')
