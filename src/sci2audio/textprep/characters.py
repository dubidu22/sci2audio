"""Characters a voice would stumble on, read as plain text (IN-04, FX-04, D-153).

PDF text keeps ligatures (ﬁ), mathematical letters (𝑥, 𝐀), soft hyphens, invisible
characters such as the zero-width space, and accents that TeX set apart from their letter
("Garc´ıa"). This step proposes one `replace` or `remove` edit per run of neighbouring
characters of the same kind, each with a reason that names them; the block text never
changes (D-57). White space is left alone: every kind of space is already read as one plain
space by `spoken_text` and the utterance cutter (D-151).

The step runs last among the inline steps (D-150): every other rule that rewrites the same
text wins, and writes plain text itself.

One mathematical letter stays as printed (#1087): a slanted one ("2 𝑚 + 1") that the units
step would read as a unit once it is plain, or as "times" ("1𝑥", #1730). Slanted, it is a
variable to that step on every run; plain, a second run would read "2 metres + 1". The
voices say it as its plain letter.
So do the letters of the slanted alphabets among the letterlike symbols ("ℎ", the italic h)
and a slanted letter after "per", "pro" or "je" ("per 𝑚", #1709).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from sci2audio.core import Document, Edit, EditKind, Span
from sci2audio.textprep.notation import SLANTED_LETTERLIKE, is_typed_prime, upright
from sci2audio.textprep.readings import (
    Unread,
    edition_signal,
    ending_at,
    holding,
    readings_of,
    through_clean_up,
    unread_in,
    words_of,
)
from sci2audio.textprep.steps import ANY_LANGUAGE, Category, Stage, StepContext, TextStep

SOFT_HYPHEN = "\u00ad"

# Format characters that show nothing and say nothing. ZWJ and ZWNJ (U+200D, U+200C) are not
# here: they carry meaning in emoji and in some scripts.
INVISIBLE = frozenset(
    "\u180e"  # Mongolian vowel separator (formerly a space)
    "\u200b"  # zero width space
    "\u200e\u200f"  # left-to-right and right-to-left marks
    "\u202a\u202b\u202c\u202d\u202e"  # bidirectional embeddings and overrides
    "\u2060"  # word joiner
    "\u2061\u2062\u2063\u2064"  # invisible function application, times, separator, plus
    "\u2066\u2067\u2068\u2069"  # bidirectional isolates
    "\ufeff"  # zero width no-break space (byte order mark)
)

# Spacing accents as TeX sets them before a letter, and the combining mark each stands for.
ACCENTS = {
    "\u00b4": "\u0301",  # ´ acute
    "\u00a8": "\u0308",  # ¨ diaeresis
    "\u02da": "\u030a",  # ˚ ring
    "\u02c7": "\u030c",  # ˇ caron
    "\u02dc": "\u0303",  # ˜ tilde
    "\u00af": "\u0304",  # ¯ macron
    "\u02d8": "\u0306",  # ˘ breve
    "\u02d9": "\u0307",  # ˙ dot above
    "\u00b8": "\u0327",  # ¸ cedilla
    "\u02db": "\u0328",  # ˛ ogonek
    "\u02dd": "\u030b",  # ˝ double acute
    "\u02c6": "\u0302",  # ˆ circumflex: only inside a word, a hat on a symbol is maths
}
_CIRCUMFLEX = "\u02c6"
_ACUTE = "\u00b4"
_SUPERSCRIPT_DIGITS = frozenset("\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079")
_ACCENT = re.compile("[" + re.escape("".join(sorted(ACCENTS))) + "]")
# the steps whose readings an acute after a digit follows ("5 m3´" as "5 cubic metres´")
_READING_STEPS = ("abbreviations", "units", "statistics", "numbers")
_VOWELS = "aeiou"  # TeX sets a circumflex on these ("J´erˆome"); on others it is a maths hat
_DOTLESS = {"\u0131": "i", "\u0237": "j"}  # TeX puts accents on ı and ȷ
_LETTERLIKE_FIRST, _LETTERLIKE_LAST = "\u2100", "\u214f"  # the Letterlike Symbols block
_INFORMATION_SOURCE = "\u2139"  # ℹ: a letterlike symbol, but not a letter in text
# "it´s", "we´re": an acute used as an apostrophe, not an accent on the letter after it
_CONTRACTION = re.compile(r"(?:s|t|d|m|re|ve|ll)(?![^\W\d_])")

_CLEAN_UP = re.escape(SOFT_HYPHEN + "".join(sorted(INVISIBLE)) + "".join(ACCENTS))
MAY_GO = re.compile(f"[{_CLEAN_UP}]")  # what a second run may read a text without
_CANDIDATE = re.compile(f"[\ufb00-\ufb06\U0001d400-\U0001d7ff\u2100-\u214f{_CLEAN_UP}]")


def clear_of_soft_line_end(text: str, start: int, end: int) -> int:
    """Where another step's removal of text[start:end] starts: past the line break right
    after a soft hyphen, so this step drops the hyphen with its break, as a second run, the
    removed text gone, drops it; a removal that took the break would set that edit aside and
    leave the hyphen on the first run alone (#1407, #2050). A removal that is the break alone
    keeps it, as nothing would be left to remove."""
    if (
        end > start + 1
        and text[start : start + 1] == "\n"
        and text[start - 1 : start] == SOFT_HYPHEN
    ):
        return start + 1
    return start


def is_stray(text: str, i: int, before: str, after: str, *, read_as_words: bool = False) -> bool:
    """Whether the spacing accent at `i` composes onto nothing, from what is read beside it
    ("" at a text's edge): `before` past the accents right before it, which are not read or
    stand with it on its letter, and `after` with the character after that when it is an
    accent.

    The other steps read through what this step leaves out (the clean-up characters of the
    second-run view, `readings`), so a second run finds what they found (#67, #550): they ask
    this too, with the same neighbours.
    Only this step knows `read_as_words`: another step reads what is before the accent as
    words ("00X¸" is "00 times"), and those steps read through this.
    """
    after, beyond = after[:1], after[1:2]
    if text[i] not in ACCENTS or (text[i] == _ACUTE and is_typed_prime(text, i)):
        return False
    if after in ACCENTS:
        # judged without the readings of other steps: the accent after it joins the letter
        # after it whenever they compose (#1350)
        letter = _DOTLESS.get(beyond, unicodedata.normalize("NFKC", beyond)[:1])
        return not (letter.isascii() and letter.isalpha() and _stacked(text[i], after, letter))
    if after.isalnum():
        return False
    # set apart or next to a sign ("¯±0"); a sign this or another step reads as words gets a
    # space before it, and the accent must read the same either way (#67)
    if not before.isalnum() or read_as_words:
        return True
    # after a letter only the acute: a diaeresis, tilde, circumflex or macron there may
    # decorate a symbol in maths ("x˜", "iˆ"; ruled by Colin, #127)
    return _letter_like(before) and text[i] == _ACUTE


def _stacked(outer: str, inner: str, letter: str) -> str:
    """The one character the two accents and `letter` make ("¨´u" is "ǘ"), or "" if they
    make none. TeX may print either accent first, so both orders are tried."""
    for marks in (ACCENTS[outer] + ACCENTS[inner], ACCENTS[inner] + ACCENTS[outer]):
        composed = unicodedata.normalize("NFC", letter + marks)
        if len(composed) == 1:
            return composed
    return ""


def _letter_like(char: str) -> bool:
    """A letter, or a superscript digit: "R²´" reads "R squared´", where a second run finds
    the accent after a letter. A subscript or a circled digit is read as printed."""
    return char.isalpha() or char in _SUPERSCRIPT_DIGITS


def dropped_at(text: str, i: int, language: str | None = None) -> bool:
    """True if this step drops the spacing accent at `i` as one without its letter: a step
    that reads a word must read it without that accent, as a second run does (#127).

    Without `language` it is judged without other steps' readings and removals, as the
    citation guess reads its text (`readings`): a step those readings ask must not ask them
    in turn."""
    if text[i : i + 1] not in ACCENTS:
        return False
    return _is_dropped(text, i, language)


def dropped_accents(text: str, language: str | None = None) -> list[tuple[int, int]]:
    """The spans of the lone accents this step drops from `text`, in order (`dropped_at`)."""
    return [
        (found.start(), found.end())
        for found in _ACCENT.finditer(text)
        if dropped_at(text, found.start(), language)
    ]


def spaced_past_dropped(text: str, i: int, language: str) -> bool:
    """True if lone accents this step drops stand right before `i`, after a letter the units
    step reads as words and a space ("3x¸[2]" as "3 times [2]"): a second run finds a space
    before what stands at `i`, where the text without the accents glues it to that letter
    (#550, #2192). The units step reads the letter so only past an accent it sees: one
    dropped on the text alone ("3x´[2]") is read through, and the letter stays glued."""
    k = _skip_back(text, i - 1)
    seen = False
    while k >= 0 and text[k] in ACCENTS:
        if not _is_dropped(text, k, language):
            return False
        seen = seen or not _is_dropped(text, k, None)
        k = _skip_back(text, k - 1)
    return seen and _read_as_spaced_words(text, k, language)


def joined_accents(text: str, language: str | None = None) -> list[tuple[int, int]]:
    """The spans of the spacing accents this step joins to the letter after them, in order:
    "Garc´ıa" reads "García", so a step that judges a word by its letters ("´Marasovic" a
    name) reads it without them, as a second run finds one letter there (#1329)."""
    joined = []
    position = 0
    for match in _CANDIDATE.finditer(text):
        start = match.start()
        if start < position:  # taken by the previous unit, as `_runs` takes it
            continue
        unit = _unit(text, start, language)
        if unit is None:
            continue
        position = unit.end
        if unit.kind == "accent":
            # stacked accents ("¨´u") both join the letter
            joined.extend((at, at + 1) for at in range(start, unit.end) if text[at] in ACCENTS)
    return joined


@dataclass
class _Run:
    """Neighbouring characters of one kind and what is read instead."""

    kind: str
    start: int
    end: int
    replacement: str


class UnicodeStep(TextStep):
    """Ligatures, math letters, soft hyphens, invisible characters and TeX accents."""

    id = "unicode-clean-up"
    languages = (ANY_LANGUAGE,)
    category = Category.CHARACTERS
    stage = Stage.INLINE

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        edits = []
        # an accent before a page pair the citations step removes is judged past it, as
        # before any citation that goes, where the document cites two editions (D-812, #2094)
        editions = edition_signal(document)
        for index, block in enumerate(document.blocks):
            for run in _runs(block.text, context.language, editions):
                original = block.text[run.start : run.end]
                kind = EditKind.REPLACE if run.replacement else EditKind.REMOVE
                edits.append(
                    Edit(
                        Span(index, run.start, run.end),
                        kind,
                        reason=_reason(run, original),
                        step=self.id,
                        replacement=run.replacement,
                    )
                )
        return edits


def _runs(text: str, language: str, editions: bool = False) -> list[_Run]:
    """The runs to change in a block's text, in order and without overlap."""
    runs: list[_Run] = []
    position = 0
    for match in _CANDIDATE.finditer(text):
        start = match.start()
        if start < position:  # taken by the previous unit (an accent and its letter)
            continue
        unit = _unit(text, start, language, editions)
        if unit is None:
            continue
        position = unit.end
        last = runs[-1] if runs else None
        # a soft hyphen that took its line break ends a run: what follows is the next line;
        # lone accents stay one edit each, so one that another step's edit takes (an accent
        # the links step takes into a URL) does not set aside the one after it
        if (
            last
            and last.kind == unit.kind
            and unit.kind != "stray"
            and last.end == unit.start
            and text[last.end - 1] != "\n"
        ):
            last.end = unit.end
            last.replacement += unit.replacement
        else:
            runs.append(unit)
    return runs


def _unit(text: str, i: int, language: str | None, editions: bool = False) -> _Run | None:
    """What to do with the character at `i` (and the one after it, for an accent);
    `editions` is the document's edition signal, where the step knows the document."""
    char = text[i]
    if char == SOFT_HYPHEN:
        # before a line break it marks where the word was split: join it
        end = i + 2 if text[i + 1 : i + 2] == "\n" else i + 1
        return _Run("soft", i, end, "")
    if char in INVISIBLE:
        return _Run("invisible", i, i + 1, "")
    if char in ACCENTS:
        return _accent(text, i, language, editions)
    folded = unicodedata.normalize("NFKC", char)
    if "\ufb00" <= char <= "\ufb06":
        return _Run("ligature", i, i + 1, folded)
    if len(folded) != 1 or folded == char:
        return None  # unassigned, or nothing plainer to read
    return _maths_letter(text, i, char, language)


# as many slanted letters after a number as the units step asks about one by one in a block
# (its `_BLOCK_SLANTED`): a block with more is read once, with all of them plain
_ONE_BY_ONE = 8
# as far before a letter as the units step looks for its number: two characters between
# them, or a hyphen
_NUMBER_NEAR = 3


# as far before a letter as the units step's words before a unit with no number reach
_PER_NEAR = 8


@lru_cache(maxsize=8)
def _after_per(language: str) -> re.Pattern[str]:
    """The units step's words before a unit with no number ("per", "pro", "je"), as it
    finds them, right before the end of the text searched."""
    words = words_of("units", language).per
    if not words:
        return re.compile(r"(?!)")
    return re.compile(rf"(?<![\w-])(?:{'|'.join(map(re.escape, words))}) \Z")


def maths_letters_plain(text: str, language: str) -> str:
    """`text` with its maths letters plain where the step reads them so, same length: a
    slanted letter the step keeps (#1087) stays. What a second run makes of a text written
    as it stands, such as a long form said at a use (#1772)."""
    if text.isascii():
        return text
    letters = list(text)
    for at, char in enumerate(text):
        if (run := _maths_letter(text, at, char, language)) is not None:
            letters[at] = run.replacement
    return "".join(letters)


def _maths_letter(text: str, i: int, char: str, language: str | None) -> _Run | None:
    """The run that reads the maths or letterlike letter at `i` plain, or None where it is no
    such letter or a slanted one the step keeps."""
    folded = unicodedata.normalize("NFKC", char)
    if len(folded) != 1 or folded == char:
        return None
    if "\U0001d400" <= char <= "\U0001d7ff":
        if language is not None and i in _variables(text, language):
            return None
        return _Run("math", i, i + 1, folded)
    # letterlike symbols (ℓ ℎ ℝ): only those that are one plain letter
    if char != _INFORMATION_SOURCE and folded.isascii() and folded.isalpha():
        if char in SLANTED_LETTERLIKE and language is not None and i in _variables(text, language):
            return None
        return _Run("math", i, i + 1, folded)
    return None


@lru_cache(maxsize=256)
def _variables(text: str, language: str) -> frozenset[int]:
    """`_slanted_variables` of `text` read without the clean-up characters, as the units
    step reads it and a second run finds it: a soft hyphen or a zero-width space is no gap
    between a word and the number glued to it ("ff\u00ad1𝑥" is "ff1𝑥", #1780)."""
    found = through_clean_up(
        text, lambda read: ((at, at + 1) for at in _slanted_variables(read, language))
    )
    return frozenset(start for start, _ in found)


def _slanted_variables(text: str, language: str) -> frozenset[int]:
    """Where a slanted maths letter stands right after a number that the units step would
    read as a unit, or as the start of one, once it is plain ("2 𝑚 + 1", "5 𝑚²", "a 3-𝑚
    pole"; "1𝑥", which it reads "times", #1730): a variable, which stays as printed so that
    a second run finds it slanted too (#1087). A letter further into a unit is read plain
    ("5 𝐦/𝑠" is "5 metres/s").

    Each letter is judged with the others still slanted, as the units step judges the one
    it has a doubt about (#1655), so a letter it asks about is always one of these."""
    per = _after_per(language)
    near = [
        at
        for at, char in enumerate(text)
        if (
            ("\U0001d400" <= char <= "\U0001d7ff" and upright(char) == char)
            or char in SLANTED_LETTERLIKE
        )
        and len(unicodedata.normalize("NFKC", char)) == 1
        and (
            any(before.isdigit() for before in upright(text[max(0, at - _NUMBER_NEAR) : at]))
            or per.search(text, max(0, at - _PER_NEAR), at) is not None
        )
    ]
    if not near:
        return frozenset()

    def read_plain(letters: list[int]) -> set[int]:
        plain = list(text)
        for at in letters:
            plain[at] = unicodedata.normalize("NFKC", text[at])
            # an accent after it that joins the next letter makes one word of both, no unit:
            # "1𝑥´a" is "1xá" (#2843)
            joins = _accent(text, at + 1, None) if text[at + 1 : at + 2] in ACCENTS else None
            if joins is not None and joins.kind == "accent":
                plain[at + 1] = joins.replacement[0]
        found = readings_of("units", "".join(plain), language)
        starts = {reading.start for reading in found}
        return {at for at in letters if at in starts}

    if len(near) > _ONE_BY_ONE:
        return frozenset(read_plain(near))
    return frozenset(at for at in near if read_plain([at]))


def _accent(text: str, i: int, language: str | None, editions: bool = False) -> _Run | None:
    """An accent before its letter becomes the accented letter; a stray one is dropped.

    Invisible characters and soft hyphens between the accent and its neighbours are looked
    through (and taken into the edit), since they are not read either.
    """
    char = text[i]
    if char == _ACUTE and is_typed_prime(text, i):
        return None
    j = _skip_forward(text, i + 1)
    k = _skip_back(text, i - 1)
    if k >= 0 and text[k] in ACCENTS:
        return _after_accents(text, i, k, language, editions)
    past = _past_removals(text, j, language, editions) if language is not None else j
    if past != j and text[past : past + 1].isalnum():
        # links and citations glued after it go, and a second run finds the accent before
        # what follows them: joined to a letter there, which this run cannot do across
        # them, so it is not read (#1329, #1833)
        return _Run("stray", i, i + 1, "")
    if language is not None and text[j : j + 1].strip() and char == _ACUTE:
        # a link glued after it goes, after which a second run finds what follows the link
        j = _past_link(text, j, language)
    if language is not None and (past := _past_citations(text, j, language, editions)) != j:
        # a citation glued after it goes, and a second run finds the accent before what
        # follows: joined to a letter there, which this run cannot do across the citation,
        # so it is not read (#1329)
        if text[past : past + 1].isalnum():
            return _Run("stray", i, i + 1, "")
        j = past
    after = text[j : j + 1]
    before = text[k : k + 1] if k >= 0 else ""
    if after in ACCENTS:
        return _before_an_accent(text, i, j, language, editions)
    if after in ("\u00aa", "\u00ba"):
        return _Run("stray", i, i + 1, "")  # no letter: an ordinal's sign, "2\u00aa" (#2758)
    # the letter as it will be read: a ligature or math letter after the accent is folded too
    folded = _unit(text, j, language, editions) if after and after not in ACCENTS else None
    letters = folded.replacement if folded and folded.kind in ("ligature", "math") else after
    letter, rest = _DOTLESS.get(letters[:1], letters[:1]), letters[1:]
    if letter.isascii() and letter.isalpha():
        # after a letter another step reads as words and a space ("2X´s" as "2 times ´s")
        # the accent stands after that space, as a second run finds it (#1329); a unit's
        # words end in its last letter ("5 kg´s" as "5 kilograms´s")
        inside_word = before.isalpha() and not (
            language is not None and _read_as_spaced_words(text, k, language)
        )
        if char == _CIRCUMFLEX and not (inside_word and letter.lower() in _VOWELS):
            return None  # "ˆj", "vˆy": a hat in maths (#98)
        if char == "\u00b4" and inside_word and _CONTRACTION.match(_read_on(text, j)):
            return None  # "it´s": an apostrophe
        composed = unicodedata.normalize("NFC", letter + ACCENTS[char])
        if len(composed) != 1:
            return None
        if language is not None and _read_by_another(text, i, j, language):
            # "´z.B." reads "´zum Beispiel", which a second run would join: another step
            # reads the letter, so none is left for the accent (#1329)
            return _Run("stray", i, i + 1, "")
        return _Run("accent", i, j + 1, composed + rest)
    if language is not None and after.isnumeric() and _read_by_another(text, i, j, language):
        # "\u00b4\u00bcL" reads "a quarter of a litre", whose letter a second run would join (#2860)
        return _Run("stray", i, i + 1, "")
    # only an accent after a letter or digit asks how other steps read it (#550);
    # `language` is None where the asker is one of the steps those readings ask
    words = language is not None and (
        _read_as_words(text, k, language)
        # "5 m3´" reads "5 cubic metres´": after a digit read as words, as after a letter
        or (char == _ACUTE and before.isdigit() and _reads_as_letter(text, k, language))
    )
    if is_stray(text, i, before, after, read_as_words=words):
        return _Run("stray", i, i + 1, "")
    return None


def _after_accents(
    text: str, i: int, k: int, language: str | None, editions: bool = False
) -> _Run | None:
    """The accent at `i`, right after the accent at `k`, judged without the accents right
    before it, as a second run finds it: they are not read, or stand with it on its letter,
    so another step may read what is before them otherwise ("10 kHz˘ˆ" is "10 kHzˆ", a hat
    on a symbol then; #1350)."""
    while k >= 0 and text[k] in ACCENTS:
        k = _skip_back(text, k - 1)
    past = text[: k + 1] + text[i:]
    if text[i] == _ACUTE and is_typed_prime(past, k + 1):
        return _Run("stray", i, i + 1, "")  # "x¸´ = 3": no step saw a prime there (#3055)
    run = _accent(past, k + 1, language, editions)
    if run is None:
        return None
    shift = i - (k + 1)
    return _Run(run.kind, run.start + shift, run.end + shift, run.replacement)


def _before_an_accent(
    text: str, i: int, j: int, language: str | None, editions: bool = False
) -> _Run:
    """The accent at `i`, right before the accent at `j`: both stand on the letter the one at
    `j` joins when the three make one character ("¨´u" reads "ǘ"); else the one at `i` is not
    read. Kept, a second run would find it beside what the one at `j` leaves ("´¸cf." as
    "´compare", then "ćompare"; #1350). Across a removed citation or link it joins nothing,
    as a lone accent does there (#1329)."""
    inner = _accent(text, j, language, editions)
    if inner is not None and inner.kind == "accent" and j == _skip_forward(text, i + 1):
        letter = unicodedata.normalize("NFD", inner.replacement[:1])[:1]
        composed = _stacked(text[i], text[j], letter)
        if composed:
            return _Run("accent", i, inner.end, composed + inner.replacement[1:])
    return _Run("stray", i, i + 1, "")


def _is_dropped(text: str, k: int, language: str | None) -> bool:
    run = _accent(text, k, language)
    return run is not None and run.kind == "stray"


def _unit_ends_at(text: str, k: int, language: str, *, spaced: bool = False) -> bool:
    """Check the same cleaned text the units step sees, retaining printed offsets."""
    spans = through_clean_up(
        text,
        lambda read: (
            (r.start, r.end)
            for r in readings_of("units", read, language)
            if not spaced or r.words[-1:].isspace()
        ),
    )
    return any(end == k + 1 for _, end in spans)


def _read_as_words(text: str, k: int, language: str) -> bool:
    """True if the letter at `k` is read as words by the units step ("X" as "times").

    A second run finds an accent after it after those words and a space ("00X¸" reads
    "00 times ¸"), so the first run leaves it out too (#550).
    """
    if k < 0 or not text[k].isalpha():
        return False
    return _unit_ends_at(text, k, language)


def _read_as_spaced_words(text: str, k: int, language: str) -> bool:
    """True if the letter at `k` is read by the units step as words with a space after
    them ("X" as " times ")."""
    if k < 0 or not text[k].isalpha():
        return False
    return _unit_ends_at(text, k, language, spaced=True)


def _read_by_another(text: str, i: int, j: int, language: str) -> bool:
    """True if another step's reading holds the letter at `j` but not the accent at `i`, so
    its edit wins over this step's joining the two and leaves the accent printed. One that
    holds both reads the accent too ("˚A" as "ångström").

    Asked in the text without the accents this step drops, as those steps and a second run
    read it: a dropped accent glued after "z.B." does not stop the abbreviation (#2194)."""
    read, kept = _without_dropped(text)
    if i in kept and j in kept:
        at_i, at_j = kept.index(i), kept.index(j)
    else:
        read, at_i, at_j = text, i, j
    for step in _READING_STEPS:
        found = holding(readings_of(step, read, language), at_j)
        if found is not None and found.start > at_i:
            return True
    return False


def _reads_as_letter(text: str, k: int, language: str) -> bool:
    """True if what ends at `k` is read by another step as words that end in a letter, in
    the text as those steps read it, without the accents this step drops."""
    read, kept = _without_dropped(text)
    if k not in kept:
        return False
    at = kept.index(k)
    for step in _READING_STEPS:
        reading = ending_at(readings_of(step, read, language), at + 1)
        if reading is not None and reading.words.rstrip()[-1:].isalpha():
            return True
    return False


@lru_cache(maxsize=256)
def _without_dropped(text: str) -> tuple[str, tuple[int, ...]]:
    """`text` without the lone accents this step drops, judged on the text alone, without
    other steps' readings (`dropped_at` without a language), and where each of its
    characters stands in `text`."""
    kept = tuple(at for at in range(len(text)) if not dropped_at(text, at))
    return "".join(text[at] for at in kept), kept


def _past_link(text: str, j: int, language: str) -> int:
    """`j`, or the end of a link the links step removes from there ("Marasovic´https://…"),
    past the accents this step drops right after it."""
    for start, end in unread_in(Unread.LINKS, text, language.split("-", 1)[0].lower()):
        if start == j:
            j = _skip_forward(text, end)
            while text[j : j + 1] in ACCENTS and _is_dropped(text, j, None):
                j = _skip_forward(text, j + 1)
            return j
    return j


def _past_removals(text: str, j: int, language: str, editions: bool = False) -> int:
    """`j`, or the end of the links and citations removed one after another from there
    ("(siehe https://…)(Smith, 2019)"), as `_past_link` and `_past_citations` find each."""
    while True:
        past = _past_citations(text, j, language, editions)
        if text[past : past + 1].strip():
            past = _past_link(text, past, language)
        if past == j:
            return j
        j = past


def _past_citations(text: str, j: int, language: str, editions: bool = False) -> int:
    """`j`, or the end of the citations the citations step removes whole one after another
    from there ("(Smith, 2019)[2]"), the white space each takes before it included, past
    the accents this step drops right after them. Not the end of a removal inside a
    citation the accent is part of ("Marasovic\u00b4, 2019)")."""
    removals = unread_in(Unread.CITATION_GUESS, text, language, editions=editions)
    start = j
    while True:
        end = next(
            (end for at, end in removals if at == j and text[at:end].lstrip()[:1] in ("(", "[")),
            None,
        )
        if end is None:
            break
        j = end
    if j == start:
        return j
    # the white space after a citation at a block's start goes with it only when nothing is
    # read before it, which the accent judged here decides: it is judged before that space
    while text[j - 1].isspace():
        j -= 1
    while text[j : j + 1] in ACCENTS and _is_dropped(text, j, None):
        j = _skip_forward(text, j + 1)
    return j


def _skip_forward(text: str, j: int) -> int:
    """The first position from `j` on that is not an unread character."""
    while j < len(text):
        if text[j] in INVISIBLE:
            j += 1
        elif text[j] == SOFT_HYPHEN:
            j += 2 if text[j + 1 : j + 2] == "\n" else 1
        else:
            break
    return j


def _skip_back(text: str, k: int) -> int:
    """The last position from `k` back that is not an unread character; -1 if none."""
    while k >= 0:
        if text[k] in INVISIBLE or text[k] == SOFT_HYPHEN:
            k -= 1
        elif text[k] == "\n" and text[k - 1 : k] == SOFT_HYPHEN:
            k -= 2
        else:
            break
    return k


def _read_on(text: str, j: int, length: int = 4) -> str:
    """The next few letters from `j` as they will be read, folded.

    Unread characters are left out. An accent joins the letter after it when they compose
    ("ℓˇℓ" reads "lľ", as this step makes it, #160), else it is dropped, so it never ends a
    word.
    """
    read = []
    j = _skip_forward(text, j)
    while j < len(text) and len(read) < length:
        if text[j] in ACCENTS:
            k = _skip_forward(text, j + 1)
            letter = unicodedata.normalize("NFKC", text[k : k + 1])[:1]
            letter = _DOTLESS.get(letter, letter)
            composed = unicodedata.normalize("NFC", letter + ACCENTS[text[j]]) if letter else ""
            if len(composed) == 1 and letter.isascii() and letter.isalpha():
                read.append(composed)
                j = _skip_forward(text, k + 1)
                continue
        else:
            read.append(text[j])
        j = _skip_forward(text, j + 1)
    return unicodedata.normalize("NFKC", "".join(read))[:length]


def _shown(text: str) -> str:
    """Text for a reason: without the characters that are not read."""
    return "".join(c for c in text if c not in INVISIBLE and c not in (SOFT_HYPHEN, "\n"))


def _reason(run: _Run, original: str) -> str:
    if run.kind == "ligature":
        return f'ligature "{original}" read as "{run.replacement}"'
    if run.kind == "math":
        if any(_LETTERLIKE_FIRST <= char <= _LETTERLIKE_LAST for char in original):
            # "K" (Kelvin sign) looks like "K": name the characters (#98)
            return f'mathematical characters {_names(original)} read as "{run.replacement}"'
        return f'mathematical characters "{original}" read as "{run.replacement}"'
    if run.kind == "accent":
        shown = _shown(original)
        return f'accent printed apart from its letter: "{shown}" read as "{run.replacement}"'
    if run.kind == "stray":
        return f'accent mark "{original}" without its letter not read'
    if run.kind == "soft":
        if original.endswith("\n"):
            return "soft hyphen at a line end: the word is joined"
        return "soft hyphen not read"
    return f"invisible character not read: {_names(original)}"


def _names(text: str) -> str:
    """Each distinct character of `text` by code point and name, in order."""
    return ", ".join(
        f"U+{ord(char):04X} {unicodedata.name(char, 'format character')}"
        for char in dict.fromkeys(text)
    )
