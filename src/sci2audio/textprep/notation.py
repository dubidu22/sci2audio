# ruff: noqa: RUF002, RUF003
# (minus signs, dashes, primes and math letters are what these rules are about)
"""Shared helpers for the number and statistics steps (#67): candidate edits and folding.

Each of those steps runs several small rules over a block's text. A rule proposes
`Candidate`s; `pick` keeps them in rule order and drops any that overlaps one already kept,
so a step never returns two edits on the same text (the conformance suite checks that).
`fold` maps mathematical and letterlike letters to their plain letter without changing the
length, so a rule written for "p < .05" also finds "𝑝 < .05"; the edit then covers the
original characters.
"""

from __future__ import annotations

import bisect
import re
import unicodedata
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from functools import cache

from sci2audio.core import Edit, EditKind, Span
from sci2audio.textprep.characters import ACCENTS, INVISIBLE, SOFT_HYPHEN
from sci2audio.textprep.wordlists import units


@dataclass(frozen=True)
class Candidate:
    """A replacement one rule proposes: the span in the block, what to read, and why."""

    start: int
    end: int
    replacement: str
    reason: str


def pick(candidates: Iterable[Candidate]) -> list[Candidate]:
    """The candidates that do not overlap an earlier one, in text order.

    Candidates come in rule order (the more specific rule first); a later candidate that
    shares a character with a kept one is dropped.
    """
    # the kept candidates never overlap, so sorted by start their ends are in order too, and
    # only the neighbours of a new candidate's place can overlap it (linear on long blocks)
    starts: list[int] = []
    kept: list[Candidate] = []
    for candidate in candidates:
        at = bisect.bisect_right(starts, candidate.start)
        if at and _overlap(kept[at - 1], candidate):
            continue
        following = at
        while following < len(kept) and kept[following].start < candidate.end:
            if _overlap(kept[following], candidate):
                break
            following += 1
        else:
            starts.insert(at, candidate.start)
            kept.insert(at, candidate)
    return kept


# an arrow printed in pieces: PDF text gives a long arrow ("\\longleftarrow",
# "\\longrightarrow") as an arrow and a minus sign, "←−", "−→", "←−→", and a longer one or a
# vector ("\\overrightarrow{AB}") with more minus signs, "−−→", "←−−" (#593); also
# glued to its variables ("X−→α"). The voices read "left minus" and "minus right"; one arrow
# is "left arrow", "right arrow" ("Linkspfeil", "Rechtspfeil"), never "minus" (#527). A long
# double arrow ("\\Longrightarrow") comes as an equals sign and an arrow, "=⇒", "⇐=", "⇐=⇒"
# or "⇐⇒"; the voices read "=⇒" "equals" ("gleich"), which flips the meaning (#590)
_TWO_GLYPH_ARROW = re.compile("←\u2212+→|←\u2212+|\u2212+→|⇐=*⇒|⇐=+|=+⇒")
# the minus signs of a pieced left arrow right before `\Z`: the numbers step reads "←−" as
# "←", so they are no part of the sign after them on a second run ("←−=1" is "←=1", #924)
LEFT_ARROW_TAIL = re.compile("←\u2212+\\Z")
# the double arrows of logic the statistics step reads (#796): printed in pieces (#590), or in
# ASCII, but not as part of a longer ASCII run ("=>>"). The units step shares it: an "=" of
# an arrow is no operator around "2x" (#843)
DOUBLE_ARROW = r"⇐=*⇒|⇐=+|=+⇒|[⇒⇐⇔]|(?:<=>|=>)(?![<>=])"
# characters that make an ASCII "<", ">" or "=" part of an arrow or a doubled sign ("<<",
# "=<", "->"); "⇐=" is a long double arrow the numbers step reads as "⇐" (#590). The
# statistics step leaves such a sign as printed, and the units step must agree that it stays
# a sign on a second run, so both share this one set (#1013)
ARROW_JOINS = frozenset("<>=-\u2212!:~|\u21d0")
# a numeric citation's number ("12", "3a") and item ("2–6"): the citations step removes square
# brackets of them (D-171), and the statistics step must know which brackets a second run no
# longer sees after a negation sign (#1246), so both share this one shape
CITATION_NUMBER = r"[1-9]\d{0,3}(?:[a-z](?![\w-]))?"
CITATION_ITEM = rf"{CITATION_NUMBER}(?:\s*[-\u2013\u2014]\s*{CITATION_NUMBER})?"
_PIECED_LEFT_DOUBLE_END = re.compile("⇐=+\\Z")


def in_ascii_run(text: str, start: int, arrow: str) -> bool:
    """True if the ASCII arrow `arrow` ("=>", "<=>") found at `start` follows a "<", ">" or
    "=" ("==>", ">=>"): part of a longer ASCII run, no arrow of logic. The "=" that ends a
    pieced arrow ("⇐=<=>") is no part of the run before a "<", nor is the "=" of a "≠"
    printed as a slash and "=" ("̸==>", "̸=<=>"): the statistics step reads that sign as
    words, so a second run sees the arrow after a word (#970). The statistics and units
    steps both ask this, so neither reads an arrow the other does not (#843)."""
    if arrow[:1] not in ("<", "=") or arrow[-1:] != ">" or not start:
        return False
    if text[start - 1] == "=" and text[start - 2 : start - 1] == "\u0338":
        return False
    if arrow[0] == "=":
        # an "=" after "⇐" or "⇐=" is a piece of that arrow ("⇐==>" is "⇐==" and ">" to the
        # statistics step, which takes "⇐=+" whole), so its ">" is an operator there (#984)
        return text[start - 1] in "<>=⇐"
    if text[start - 1] not in "<>=":
        return False
    return not _PIECED_LEFT_DOUBLE_END.search(text, max(0, start - 64), start)


# the one arrow for each first and last glyph of a run
_ONE_ARROW = {
    ("←", "→"): "↔",
    ("←", "\u2212"): "←",
    ("\u2212", "→"): "→",
    ("⇐", "⇒"): "⇔",
    ("⇐", "="): "⇐",
    ("=", "⇒"): "⇒",
}


def _one_arrow(glyphs: str) -> str:
    """The one arrow a run of glyphs prints: "←−−→" is "↔", "←−−" "←", "−−→" "→", "=⇒" "⇒"."""
    return _ONE_ARROW[glyphs[0], glyphs[-1]]


def as_one_arrow(text: str, found: Sequence[Candidate]) -> str:
    """The text with each arrow `arrows` found written as its one arrow, repeated to the
    printed length, so other rules decide on a first run as a second run will (spans stay
    valid): "←−1:1" is "←←1:1" to them, as "←1:1" is on a second run (#593)."""
    pieces = []
    at = 0
    for candidate in found:
        one = candidate.replacement * (candidate.end - candidate.start)
        pieces += [text[at : candidate.start], one]
        at = candidate.end
    return "".join([*pieces, text[at:]])


def arrows(text: str) -> list[Candidate]:
    """Arrows printed as an arrow and a minus or equals sign, read as one arrow (#527, #590)."""
    found = []
    for match in _TWO_GLYPH_ARROW.finditer(text):
        one = _one_arrow(match[0])
        reason = f'arrow printed in pieces "{match[0]}" read as one arrow "{one}"'
        found.append(Candidate(*match.span(), one, reason))
    return found


def _overlap(a: Candidate, b: Candidate) -> bool:
    return not (b.end <= a.start or b.start >= a.end)


def to_edits(block: int, candidates: Iterable[Candidate], step: str) -> list[Edit]:
    """One `replace` edit per candidate (a candidate with no replacement removes its span)."""
    return [
        Edit(
            Span(block, c.start, c.end),
            EditKind.REPLACE if c.replacement else EditKind.REMOVE,
            reason=c.reason,
            step=step,
            replacement=c.replacement,
        )
        for c in candidates
    ]


def _plain(char: str) -> str:
    code = ord(char)
    if 0x1D400 <= code <= 0x1D7FF or 0x2100 <= code <= 0x214F:
        folded = unicodedata.normalize("NFKC", char)
        if len(folded) == 1:
            return folded
    return char


# the maths alphabets set slanted or ornate: their letters are variables, not units (ISO 80000)
_SLANTED = ("ITALIC", "SCRIPT", "FRAKTUR", "DOUBLE-STRUCK")


def upright(text: str) -> str:
    """The text with upright maths letters and digits as plain ones ("𝐬" as "s", "𝟏" as "1");
    same length. An italic one ("𝑠") stays: it names a variable, and units are set upright."""
    if text.isascii():
        return text
    return "".join(_upright_char(char) for char in text)


@cache
def _upright_char(char: str) -> str:
    if "\U0001d400" <= char <= "\U0001d7ff":
        name = unicodedata.name(char, "")
        folded = unicodedata.normalize("NFKC", char)
        if len(folded) == 1 and not any(style in name for style in _SLANTED):
            return folded
    return char


def fold(text: str) -> str:
    """The text with math and letterlike letters as plain letters; same length, same digits."""
    if text.isascii():
        return text
    return "".join(_plain(char) for char in text)


def padded(text: str, start: int, end: int, words: str) -> str:
    """`words` with a space on each side where a word would otherwise touch it.

    The span has taken the spaces around the sign, so "p < .05" and "p<.05" both read
    "p less than .05"; no space goes after an opening or before a closing bracket.
    """
    before = text[start - 1] if start > 0 else " "
    after = text[end] if end < len(text) else " "
    lead = "" if before.isspace() or before in "([{" else " "
    trail = "" if after.isspace() or after in ")]},;:" else " "
    return f"{lead}{words}{trail}"


def through_unread(
    text: str,
    rules: Callable[[str], list[Candidate]],
    unread: Sequence[tuple[int, int]] = (),
) -> list[Candidate]:
    """`rules` run on the text as it is read: without the characters the Unicode step (#65)
    removes, which runs last (D-150). A soft hyphen or a zero-width space inside "3:\u00ad4",
    or a stray accent in "x <¯ 3", would otherwise hide a ratio or a sign that a second run,
    after the clean-up, finds. `unread` are more ranges a step removes, such as the footnote
    marks the footnotes step found ("bzw.¹", #316, D-577). The candidates' spans are mapped
    back onto the printed text, taking in the characters the Unicode step removes; a span with
    `unread` ranges inside is cut into the pieces beside them (`_around`), since an earlier
    step removes those ranges and a candidate over them would be set aside (#445)."""
    skipped = {at for start, end in unread for at in range(start, end)}
    kept: list[int] = []
    at = 0
    while at < len(text):
        char = text[at]
        if at in skipped or char in INVISIBLE:
            at += 1
        elif char == SOFT_HYPHEN:
            at += 2 if text[at + 1 : at + 2] == "\n" else 1
        else:
            kept.append(at)
            at += 1
    kept = [at for n, at in enumerate(kept) if not _stray_accent(text, kept, n)]
    if len(kept) == len(text):
        return rules(text)
    read = "".join(text[i] for i in kept)
    kept.append(len(text))
    found = []
    for c in rules(read):
        start = kept[c.start]
        end = kept[c.end - 1] + 1 if c.end > c.start else kept[c.start]
        found += _around(Candidate(start, end, c.replacement, c.reason), unread)
    return found


def _around(candidate: Candidate, unread: Sequence[tuple[int, int]]) -> list[Candidate]:
    """The candidate in pieces beside the `unread` ranges inside it, as
    `furniture.edits_around` places a link around a page-break marker (#434): the first piece
    keeps the replacement, the others are removed with the same reason. "e.[13]g." reads "for
    example" on the first run as on the second, which no longer sees the marker (#445)."""
    pieces, at = [], candidate.start
    # overlapping or touching ranges need no joining: a range that starts before `at` is
    # passed over, and one that starts at `at` adds no empty piece
    for skip_start, skip_end in sorted(unread):
        if at <= skip_start < skip_end <= candidate.end:
            if skip_start > at:
                pieces.append((at, skip_start))
            at = skip_end
    if at < candidate.end or not pieces:
        pieces.append((at, candidate.end))
    return [
        Candidate(s, e, candidate.replacement if n == 0 else "", candidate.reason)
        for n, (s, e) in enumerate(pieces)
    ]


def edits_through_unread(
    block: int,
    text: str,
    rules: Callable[[str], Iterable[Edit]],
    step: str,
    unread: Sequence[tuple[int, int]] = (),
) -> list[Edit]:
    """`through_unread` for a step whose rules make `replace` edits of one block directly
    (units, abbreviations; #159): a soft hyphen or zero-width space before "kg" no longer
    hides the unit until a second run."""

    def candidates(read: str) -> list[Candidate]:
        found = []
        for edit in rules(read):
            if edit.kind is not EditKind.REPLACE or not edit.replacement:
                raise ValueError(f"only replace edits can be mapped back, got {edit!r}")
            found.append(Candidate(edit.span.start, edit.span.end, edit.replacement, edit.reason))
        return found

    return to_edits(block, through_unread(text, candidates, unread), step)


def _stray_accent(text: str, kept: list[int], n: int) -> bool:
    """True for an accent the Unicode step drops: no letter, digit or accent on either side,
    looking past unread characters (as `characters._accent` does)."""
    if text[kept[n]] not in ACCENTS:
        return False
    before = text[kept[n - 1]] if n else ""
    after = text[kept[n + 1]] if n + 1 < len(kept) else ""
    return all(not c.isalnum() and c not in ACCENTS for c in (before, after))


# a German court's file number ("VI ZR 8/14", "1 BvR 209/83", "3-10 O 86/12"): a chamber
# number (Roman or Arabic), a register of one to five letters and number/year. The number and
# unit steps leave it as printed: "8/14" is no fraction, the "W" of "13 W 17/12" no watt.
FILE_NUMBER_DE = (
    r"(?<![\w/.,])(?:[IVX]{1,6}|\d{1,3}(?:-\d{1,3})?)\s+[A-ZÄÖÜ][A-Za-zäöü]{0,4}"
    r"\s+\d{1,5}/\d{2}(?:\d{2})?(?![\w/])"
)

_NEXT_TOKEN = re.compile(r"\s{1,2}(\S+)")
_UNIT_LOOK = 40  # longer than any unit's printed form and the letter after it


@cache
def _unit_start(language: str) -> re.Pattern[str]:
    listed = units(language)
    forms = sorted({f for unit in listed.units for f in unit.printed} if listed else (), key=len)
    # a form that ends in a letter, maybe before its full stop ("m", "Std.", "Mio."), is a word
    words = "|".join(re.escape(f) for f in reversed(forms) if _ends_in_letter(f)) or "(?!)"
    signs = "|".join(re.escape(f) for f in reversed(forms) if not _ends_in_letter(f)) or "(?!)"
    # a sign stays a unit before a letter too ("2,5%x", "2,5%zwölfter", #269), unless an
    # adjective is made of it ("2,5%ige Lösung") or a compass point follows a degree sign
    # ("52,5°N", "13,4°NNO": coordinates, read as before)
    return re.compile(
        rf"(?:{words})(?![^\W\d_])"
        rf"|(?:{signs})(?!ig(?:e[mnrs]?)?\b)(?!(?<=°)[NSOWE]{{1,3}}(?![^\W\d_]))"
    )


def _ends_in_letter(form: str) -> bool:
    return form.rstrip(".")[-1:].isalpha()


def unit_follows(text: str, end: int, language: str) -> bool:
    """True if a letter is glued at `end`, or a unit of the language's list follows it.

    A rule whose reading ends in a number ("1 bis 2", "zwölfter März 2019") does not apply
    there: the units step would read that number and the unit on a second run ("2 N").
    """
    if end < len(text) and text[end].isalnum():
        return True
    if _unit_start(language).match(text, end):
        return True  # a sign glued on: "[1; 2]%"
    token = _NEXT_TOKEN.match(text, end)
    # an upright maths letter is the unit it shows: "𝐦" is "m" to the units step (#1083)
    return token is not None and _unit_base(language).match(upright(token.group(1))) is not None


def unit_starts_at(text: str, position: int, language: str) -> bool:
    """True if a unit of the language's list starts at `position`, maybe with a power ("s"
    in "s⁻¹", "m" in "m²"), an upright maths letter as the plain one ("𝐦")."""
    near = upright(text[position : position + _UNIT_LOOK])
    return _unit_base(language).match(near) is not None


@cache
def _unit_base(language: str) -> re.Pattern[str]:
    return re.compile(_unit_start(language).pattern.replace("(?![^\\W\\d_])", _NO_LETTER))


_NO_LETTER = "(?![^\\W\\d_\u2070\u00b9\u00b2\u00b3\u2074-\u2079])"
