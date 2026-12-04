"""A term the paper defines, introduced and then said in full (#346, #1701, D-573).

A paper that writes "Multi-Layer Perceptron (MLP)" defines a term. The voice reads the bracket
with a bridge ("Multi-Layer Perceptron, abbreviated as MLP,") and says each later "MLP" in
full, while the text shown stays as printed. A term the paper does not define is read as
printed: no list of meanings is shipped (D-573).

A definition is the form `Long Form (ABBR)` inside one block (spec of #346, decisions 4 to 8):

- the bracket holds the short form alone, or with a plural "s" ("(MLPs)");
- the short form is 2 to 10 letters with at least two capitals;
- each of its letters, in order, is the first letter of a word of the long form. The parts of
  a hyphenated word are words, and a part after a hyphen may give no letter ("pre-trained
  language models (PLMs)", a word split at a line end); so may a small word ("of", "and",
  "for", "the", "in"). The long form starts at the start of the word that gives the first
  letter and is the shortest that fits.

Anything looser defines nothing and is read as printed: letters from inside a word, digits
("T5A"), a bracket holding more ("(MLP; Rosenblatt, 1958)"). A wrong definition would be
heard through a whole paper, which is why the match is strict. English only so far (#1702
adds German and the form `ABBR (Long Form)`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# words a long form may hold that give the short form no letter, by language
SMALL_WORDS = {"en": frozenset({"of", "and", "for", "the", "in"})}

_LETTER = r"[^\W\d_]"
# a bracket holding letters only, right after a word, with at most one space or line break
_BRACKET = re.compile(rf"(?<={_LETTER})([ \u00a0\n]?)\(({_LETTER}{{2,11}})\)")
# what a long form is made of: words, the white space between them, and hyphens (one at a
# line end with its line break); any other character ends it
_TOKEN = re.compile(
    rf"(?P<word>{_LETTER}+)|(?P<gap>[ \u00a0\n]+)|(?P<hyphen>[-\u2010]\n?)|(?P<other>.)",
    re.DOTALL,
)
_SHORT_LENGTH = range(2, 11)
_WINDOW = 400  # characters before a bracket in which its long form is looked for


@dataclass(frozen=True)
class Definition:
    """One `Long Form (ABBR)` in a text: the short form without a plural "s", the long form
    as printed with its white space collapsed, and where both stand."""

    short: str
    long: str
    plural: bool  # the bracket holds the short form with a plural "s"
    start: int  # of the long form
    bracket: int  # of the white space before the bracket, or of the bracket
    end: int  # after the bracket

    @property
    def key(self) -> str:
        """What two definitions of one short form are compared by: the letters of the long
        form without case and a plural "s" at its end, so a word split at a line end
        ("gram-" / "mar") and a plural ("grammars") are the same long form."""
        return re.sub(r"[-\u2010\s]+", "", self.long).lower().removesuffix("s")


@dataclass(frozen=True)
class _Word:
    text: str
    start: int
    part: bool  # stands after a hyphen: the later part of a hyphenated or split word


def find_definitions(text: str, language: str) -> list[Definition]:
    """The definitions in `text`, in order; none in a language without small words here."""
    small = SMALL_WORDS.get(language.split("-", 1)[0].lower())
    if small is None:
        return []
    found = []
    for match in _BRACKET.finditer(text):
        held = match.group(2)
        words = _words_before(text, match.start())
        for short, plural in _short_forms(held):
            first = _fit(short, words, small)
            if first is not None:
                start = words[first].start
                long = " ".join(text[start : match.start()].split())
                found.append(Definition(short, long, plural, start, match.start(), match.end()))
                break
    return found


def _short_forms(held: str) -> list[tuple[str, bool]]:
    """What a bracket's letters may be: the short form, or it with a plural "s"."""
    forms = [(held, False)]
    if held.endswith("s") and held[-2].isupper():
        forms.append((held[:-1], True))
    return [
        (short, plural)
        for short, plural in forms
        if len(short) in _SHORT_LENGTH and sum(letter.isupper() for letter in short) >= 2
    ]


def _words_before(text: str, end: int) -> list[_Word]:
    """The words that run up to `end` with only white space and hyphens between them, the
    nearest first."""
    begin = max(0, end - _WINDOW)
    tokens = list(_TOKEN.finditer(text, begin, end))
    if begin and tokens and tokens[0].lastgroup == "word":
        tokens = tokens[1:]  # maybe the end of a word cut by the window
    words: list[_Word] = []
    wanted = "word"
    for number in range(len(tokens) - 1, -1, -1):
        token = tokens[number]
        kind = token.lastgroup
        if wanted == "word":
            if kind != "word":
                break
            before = tokens[number - 1].lastgroup if number else None
            words.append(_Word(token.group(), token.start(), part=before == "hyphen"))
            wanted = "between"
        elif kind in ("gap", "hyphen"):
            wanted = "word"
        else:
            break
    return words


def _fit(short: str, words: list[_Word], small: frozenset[str]) -> int | None:
    """The index in `words` (nearest first) of the word a long form for `short` starts at,
    the shortest one, or None: every letter is the first of a word, in order."""

    def starts(letter: int, at: int) -> int | None:
        if at >= len(words):
            return None
        word = words[at]
        best = None
        if word.text[0].lower() == short[letter].lower():
            if letter == 0:
                if not word.part:
                    return at
            else:
                best = starts(letter - 1, at + 1)
        # the word nearest the bracket gives the last letter, unless it is the rest of a
        # split word ("Evalua-" / "tion (PLUE)")
        if word.part or (at and word.text.lower() in small):
            skipped = starts(letter, at + 1)
            if skipped is not None and (best is None or skipped < best):
                best = skipped
        return best

    return starts(len(short) - 1, 0)
