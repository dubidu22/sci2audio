"""Characters a voice would stumble on, read as plain text (IN-04, FX-04, D-153).

PDF text keeps ligatures (ﬁ), mathematical letters (𝑥, 𝐀), soft hyphens, invisible
characters such as the zero-width space, and accents that TeX set apart from their letter
("Garc´ıa"). This step proposes one `replace` or `remove` edit per run of neighbouring
characters of the same kind, each with a reason that names them; the block text never
changes (D-57). White space is left alone: every kind of space is already read as one plain
space by `spoken_text` and the utterance cutter (D-151).

The step runs last among the inline steps (D-150): every other rule that rewrites the same
text wins, and writes plain text itself.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from sci2audio.core import BlockKind, Document, Edit, EditKind, Span
from sci2audio.textprep.readings import ending_at, readings_of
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
_GRAVE = "`"  # never composed: TeX quotes ("`word'") and code use it before a letter
# after a letter only these are an accent without its letter: a diaeresis, tilde, circumflex
# or macron there may decorate a symbol in maths ("x\u02dc", "i\u02c6"; ruled by Colin, #127)
_STRAY_AFTER_LETTER = frozenset("\u00b4" + _GRAVE)
_MARKS = frozenset(ACCENTS) | {_GRAVE}
_MARK = re.compile("[" + re.escape("".join(sorted(_MARKS))) + "]")
_SUPERSCRIPT_DIGITS = frozenset("\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079")
_GRAVE_FOUND = re.compile("`")
_OPENS_CODE = frozenset("([{\"'\u201c\u2018\u00ab\u2039")  # a grave after these may open code
# the steps whose readings a grave after what they read follows ("i.e.` y", "5°` y")
_READING_STEPS = ("abbreviations", "units", "statistics", "numbers")
_VOWELS = "aeiou"  # TeX sets a circumflex on these ("J´erˆome"); on others it is a maths hat
_DOTLESS = {"\u0131": "i", "\u0237": "j"}  # TeX puts accents on ı and ȷ
_LETTERLIKE_FIRST, _LETTERLIKE_LAST = "\u2100", "\u214f"  # the Letterlike Symbols block
_INFORMATION_SOURCE = "\u2139"  # ℹ: a letterlike symbol, but not a letter in text
# "it´s", "we´re": an acute used as an apostrophe, not an accent on the letter after it
_CONTRACTION = re.compile(r"(?:s|t|d|m|re|ve|ll)(?![^\W\d_])")

_CANDIDATE = re.compile(
    "[\ufb00-\ufb06\U0001d400-\U0001d7ff\u2100-\u214f"
    + re.escape(SOFT_HYPHEN + "".join(sorted(INVISIBLE)) + "".join(sorted(_MARKS)))
    + "]"
)


def is_stray(
    text: str,
    i: int,
    before: str,
    after: str,
    *,
    earlier: str = "",
    later: str = "",
    read_as_words: bool = False,
    before_dropped: bool = False,
    language: str | None = None,
) -> bool:
    """Whether the spacing accent at `i` composes onto nothing, from what is read beside it:
    `before` and `after` ("" at a text's edge), `earlier` before `before`, `later` after
    `after`.

    The other steps read through what this step leaves out (`notation.through_unread`), so a
    second run finds what they found (#67, #550): they ask this too, with the same neighbours.
    Only this step knows `read_as_words`: another step reads the letter before as words
    ("00X¸" is "00 times"), and those steps read through this; and so `before_dropped`, that
    an accent before a grave goes for that reason ("5 m´`").
    """
    accent = text[i]
    if accent not in _MARKS:
        return False
    if accent == _GRAVE:
        before_goes = before_dropped or _set_apart(earlier, _GRAVE)
        return _stray_grave(
            text, i, before, after, earlier, later, before_goes, read_as_words, language
        )
    if before in ACCENTS or after in ACCENTS or after.isalnum():
        return False
    # set apart or next to a sign ("¯±0"), a grave included ("a`´"); a sign this or another
    # step reads as words gets a space before it, and the accent must read the same (#67)
    if not before.isalnum() or read_as_words:
        return True
    if after == _GRAVE:
        return False  # "x´`": the grave stays (an accent is before it), or a second run drops it
    return _letter_like(before) and accent in _STRAY_AFTER_LETTER


def _stray_grave(
    text: str,
    i: int,
    before: str,
    after: str,
    earlier: str,
    later: str,
    before_goes: bool,
    read_as_words: bool,
    language: str | None,
) -> bool:
    """A grave is dropped only right after a letter ("Marasovic` Swabha"), or where another
    step reads what is before it as words that end in one ("i.e.` y" as "that is"), after
    which a second run finds it after a letter (`read_as_words`); after a bracket, a sign or
    a digit it stays, as do both graves of inline code or a TeX quote (`_code_graves`). An
    accent beside it that this step drops is looked past ("a`´ b", "5 m´`")."""
    if i in _code_graves(text, language):
        return False
    if before in ACCENTS and before_goes:
        before = earlier  # "5 m´`": the acute goes, so the grave follows "m"
    if after in ACCENTS and _set_apart(_GRAVE, later):
        after = later  # "a`´ b": the acute goes, so the grave ends the word
    if _GRAVE in (before, after) or before in ACCENTS or after in ACCENTS or after.isalnum():
        return False
    return _letter_like(before) or read_as_words


def _set_apart(before: str, after: str) -> bool:
    """True if an accent between these two is dropped as set apart (`is_stray`)."""
    return all(not c.isalnum() and c not in ACCENTS for c in (before, after))


def _letter_like(char: str) -> bool:
    """A letter, or a superscript digit: "R²´" reads "R squared´", where a second run finds
    the accent after a letter. A subscript or a circled digit is read as printed."""
    return char.isalpha() or char in _SUPERSCRIPT_DIGITS


def dropped_at(text: str, i: int, language: str | None = None) -> bool:
    """True if this step drops the spacing accent at `i` as one without its letter: a step
    that reads a word must read it without that accent, as a second run does (#127).

    Without `language` it is judged as `notation._stray_accent` judges it, without other
    steps' readings and removals: a step those readings ask must not ask them in turn."""
    if text[i : i + 1] not in _MARKS:
        return False
    return _is_dropped(text, i, language)


def dropped_accents(text: str, language: str | None = None) -> list[tuple[int, int]]:
    """The spans of the lone accents this step drops from `text`, in order (`dropped_at`)."""
    return [(at, at + 1) for at in _graves_and_accents(text) if dropped_at(text, at, language)]


def _graves_and_accents(text: str) -> list[int]:
    return [found.start() for found in _MARK.finditer(text)]


@lru_cache(maxsize=256)
def _code_graves(text: str, language: str | None = None) -> frozenset[int]:
    """The graves of inline code and TeX quotes, which this step never drops: one after the
    text's start, white space or an opening bracket or quote, with anything after it, opens
    (a space too: "`(Smith, 2019) x`" reads "` x`" once the citation goes); the next grave
    after a character closes it ("`$HOME`", "`don't`", "``quote''").
    An opening grave with no closing one before the next opens is a TeX quote that an
    apostrophe closes ("`word' and `x`"). With `language`, a letter the units step reads as
    words with a space after them counts as that space ("3x`x`" reads "3 times `x`"). Found
    once per block, as every grave in it asks."""
    code: set[int] = set()
    opened = None
    for found in _GRAVE_FOUND.finditer(text):
        at = found.start()
        # as read: past the accents this step drops ("´`z.B." is "`z.B." on a second run)
        k = _skip_back(text, at - 1)
        while k >= 0 and text[k] in ACCENTS and _is_dropped(text, k, None):
            k = _skip_back(text, k - 1)
        before, after = text[k : k + 1] if k >= 0 else "", text[at + 1 : at + 2]
        if opened is not None and before and not before.isspace():
            code.update((opened, at))
            opened = None
            continue
        if language is not None and before.isalpha():
            reading = ending_at(readings_of("units", text, language), k + 1)
            before = reading.words[-1:] if reading is not None and reading.words else before
        if (not before or before.isspace() or before in _OPENS_CODE) and after:
            opened = at  # code once a grave closes it
    return frozenset(code)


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
        for index, block in enumerate(document.blocks):
            for run in _runs(block.text, context.language):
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


def _runs(text: str, language: str) -> list[_Run]:
    """The runs to change in a block's text, in order and without overlap."""
    runs: list[_Run] = []
    position = 0
    for match in _CANDIDATE.finditer(text):
        start = match.start()
        if start < position:  # taken by the previous unit (an accent and its letter)
            continue
        unit = _unit(text, start, language)
        if unit is None:
            continue
        position = unit.end
        last = runs[-1] if runs else None
        # a soft hyphen that took its line break ends a run: what follows is the next line;
        # lone accents stay one edit each, so one another step's edit takes ("https://a.org/x´"
        # in a link) does not set aside the one after it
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


def _unit(text: str, i: int, language: str | None) -> _Run | None:
    """What to do with the character at `i` (and the one after it, for an accent)."""
    char = text[i]
    if char == SOFT_HYPHEN:
        # before a line break it marks where the word was split: join it
        end = i + 2 if text[i + 1 : i + 2] == "\n" else i + 1
        return _Run("soft", i, end, "")
    if char in INVISIBLE:
        return _Run("invisible", i, i + 1, "")
    if char in _MARKS:
        return _accent(text, i, language)
    folded = unicodedata.normalize("NFKC", char)
    if "\ufb00" <= char <= "\ufb06":
        return _Run("ligature", i, i + 1, folded)
    if len(folded) != 1 or folded == char:
        return None  # unassigned, or nothing plainer to read
    if "\U0001d400" <= char <= "\U0001d7ff":
        return _Run("math", i, i + 1, folded)
    # letterlike symbols (ℓ ℎ ℝ): only those that are one plain letter
    if char != _INFORMATION_SOURCE and folded.isascii() and folded.isalpha():
        return _Run("math", i, i + 1, folded)
    return None


def _accent(text: str, i: int, language: str | None) -> _Run | None:
    """An accent before its letter becomes the accented letter; a stray one is dropped.

    Invisible characters and soft hyphens between the accent and its neighbours are looked
    through (and taken into the edit), since they are not read either.
    """
    char = text[i]
    j = _skip_forward(text, i + 1)
    k = _skip_back(text, i - 1)
    if language is not None and text[j : j + 1].strip() and char in _STRAY_AFTER_LETTER:
        # a link glued after it goes, after which a second run finds what follows the link
        j = _past_link(text, j, language)
    after = text[j : j + 1]
    before = text[k : k + 1] if k >= 0 else ""
    # the letter as it will be read: a ligature or math letter after the accent is folded too
    folded = _unit(text, j, language) if after and after not in _MARKS else None
    letters = folded.replacement if folded and folded.kind in ("ligature", "math") else after
    letter, rest = _DOTLESS.get(letters[:1], letters[:1]), letters[1:]
    if letter.isascii() and letter.isalpha():
        if char == _GRAVE:
            return None
        inside_word = before.isalpha()
        if char == _CIRCUMFLEX and not (inside_word and letter.lower() in _VOWELS):
            return None  # "ˆj", "vˆy": a hat in maths (#98)
        if char == "\u00b4" and inside_word and _CONTRACTION.match(_read_on(text, j)):
            return None  # "it´s": an apostrophe
        composed = unicodedata.normalize("NFC", letter + ACCENTS[char])
        if len(composed) == 1:
            return _Run("accent", i, j + 1, composed + rest)
        return None
    e = _skip_back(text, k - 1) if k > 0 else -1
    earlier = text[e] if e >= 0 else ""
    later_at = _skip_forward(text, j + 1) if j < len(text) else len(text)
    later = text[later_at : later_at + 1]
    # only an accent after a letter, or a grave after what may be read as words, asks how
    # other steps read it (#550); `language` is None where the asker is one of the steps
    # those readings ask (`dropped_at`)
    # a grave after an accent this step drops follows what is before that accent
    dropped = char == _GRAVE and before in ACCENTS and _is_dropped(text, k, language)
    words = False
    if char != _GRAVE:
        words = language is not None and (
            _read_as_words(text, k, language)
            # "5 m3´" reads "5 cubic metres´": after a digit read as words, as after a letter
            or (before.isdigit() and _read_before_grave(text, k, language, False).isalpha())
        )
    elif language is not None:
        # as read: past an accent this step drops, and past what another step reads or
        # removes right before it ("i.e.` y", "x (Smith, 2019)` y", "https://a.org/x`(…")
        before = _read_before_grave(text, k, language, dropped)
        earlier, dropped = "", False
    if is_stray(
        text,
        i,
        before,
        after,
        earlier=earlier,
        later=later,
        read_as_words=words,
        before_dropped=dropped,
        language=language,
    ):
        return _Run("stray", i, i + 1, "")
    return None


def _is_dropped(text: str, k: int, language: str | None) -> bool:
    run = _accent(text, k, language)
    return run is not None and run.kind == "stray"


def _read_as_words(text: str, k: int, language: str) -> bool:
    """True if the letter at `k` is read as words by the units step ("X" as "times").

    A second run finds an accent after it after those words and a space ("00X¸" reads
    "00 times ¸"), so the first run leaves it out too (#550).
    """
    if k < 0 or not text[k].isalpha():
        return False
    return ending_at(readings_of("units", text, language), k + 1) is not None


def _read_before_grave(text: str, k: int, language: str, dropped: bool) -> str:
    """The character a second run finds before a grave whose printed neighbour is at `k`
    (`dropped`: an accent this step drops): the last of the words another step reads there
    ("i.e." as "that is", "5°" as "5 degrees", "(Smith, 2019)" as "Smith"), or what is
    before a link or citation another step removes ("x (Smith, 2019)` y") or an accent this
    step drops ("5 m´`"); the printed one where nothing is read instead."""
    for _ in range(len(text)):  # each step moves back over one removal or accent
        if k < 0:
            return ""
        edited = _edit_ending(text, k + 1, language)
        if edited is not None:
            start, words = edited
            if words:
                return words.rstrip()[-1:]
            k, dropped = _skip_back(text, start - 1), False
        # past one this step drops: the first as the step judges it, the ones before as
        # `notation` judges them, since those would ask back here through their neighbours
        elif text[k] in ACCENTS and (dropped or _is_dropped(text, k, None)):
            k, dropped = _skip_back(text, k - 1), False
        else:
            break
    if k < 0:
        return ""
    printed = text[k]
    if not printed.isspace() and not _letter_like(printed):
        # the readings of the text as those steps read it, without the accents this step
        # drops ("s´." is "siehe" once the acute goes)
        read, kept = _without_dropped(text)
        at = kept.index(k) if k in kept else -1
        for step in _READING_STEPS:
            reading = ending_at(readings_of(step, read, language), at + 1) if at >= 0 else None
            if reading is not None and reading.words.rstrip():
                return reading.words.rstrip()[-1]
    return printed


@lru_cache(maxsize=256)
def _without_dropped(text: str) -> tuple[str, tuple[int, ...]]:
    """`text` without the lone accents this step drops, as `notation` judges them, and where
    each of its characters stands in `text`."""
    kept = tuple(at for at in range(len(text)) if not dropped_at(text, at))
    return "".join(text[at] for at in kept), kept


def _edit_ending(text: str, end: int, language: str) -> tuple[int, str] | None:
    """Where a link or citation another step removes or reads up to `end` starts, and
    what it reads there ("" where it is removed), if one does."""
    for start, stop, words in _edits(text, language):
        if stop == end:
            return start, words
    return None


def _past_link(text: str, j: int, language: str) -> int:
    """`j`, or the end of a link the links step removes from there ("Marasovic´https://…"),
    past the accents this step drops right after it ("x`https://a.org/x`")."""
    for start, end in _links(text, language):
        if start == j:
            j = _skip_forward(text, end)
            while text[j : j + 1] in _MARKS and _is_dropped(text, j, None):
                j = _skip_forward(text, j + 1)
            return j
    return j


@lru_cache(maxsize=256)
def _links(text: str, language: str) -> tuple[tuple[int, int], ...]:
    """Where the links step removes text in a paragraph of `text` alone, in order."""
    from sci2audio.textprep.links import link_removals  # see `_edits`

    return tuple(link_removals(text, BlockKind.PARAGRAPH, "", language))


@lru_cache(maxsize=256)
def _edits(text: str, language: str) -> tuple[tuple[int, int, str], ...]:
    """Where the links and citations steps remove or read text in a paragraph of `text`
    alone, and what they read there ("" where they remove it), in order."""
    # those steps read their text through this one's: the one local import of them here
    from sci2audio.textprep.citations import citation_edits

    found = {(start, end, "") for start, end in _links(text, language)}
    found |= {*citation_edits(text, language)}
    return tuple(sorted(found))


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
