# ruff: noqa: RUF001, RUF002, RUF003
# (minus signs, dashes, primes and math letters are what these rules are about)
"""Shared helpers for the number and statistics steps (#67): candidate edits and folding.

Each of those steps runs several small rules over a block's text. A rule proposes
`Candidate`s; `pick` keeps them in rule order and drops any that overlaps one already kept,
so a step never returns two edits on the same text (the conformance suite checks that).
`fold` maps mathematical and letterlike letters to their plain letter without changing the
length, so a rule written for "p < .05" also finds "𝑝 < .05"; the edit then covers the
original characters.

The English and German rules of both steps (numbers.py and numbers_de.py, statistics.py and
statistics_de.py) share what is the same in both languages from here: the Roman numerals,
the powers' superscripts and words, a range's reason, the squared statistics and the odds
ratio (#1118), so a fix to one of them reaches both languages. What differs on purpose stays
in each language's module, which says why.
"""

from __future__ import annotations

import bisect
import calendar
import re
import unicodedata
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import cache

from sci2audio.core import Edit, EditKind, Span
from sci2audio.textprep.clock_lists import clock_lists
from sci2audio.textprep.verses import read_pair, verses
from sci2audio.textprep.wordlists import abbreviations, opens_sentence, units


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
DOUBLE_ARROW = r"⇐=*⇒|⇐=+|=+⇒|[⇒⇐⇔⟹⟸⟺]|(?:<=>|=>)(?![<>=])"
# every arrow a later step reads from pieces: the single (#593) and double ones (#590), and the
# ASCII ones; a removal must not glue two signs into one of them (#2166)
PIECED_ARROW = re.compile(f"{_TWO_GLYPH_ARROW.pattern}|{DOUBLE_ARROW}")
# characters that make an ASCII "<", ">" or "=" part of an arrow or a doubled sign ("<<",
# "=<", "->"); "⇐=" is a long double arrow the numbers step reads as "⇐" (#590). The
# statistics step leaves such a sign as printed, and the units step must agree that it stays
# a sign on a second run, so both share this one set (#1013)
ARROW_JOINS = frozenset("<>=-\u2212!:~|\u21d0")
# a numeric citation's number ("12", "3a") and item ("2–6"): the citations step removes square
# brackets of them (D-171), and the statistics step must know which brackets a second run no
# longer sees after a negation sign (#1246), so both share this one shape. No "x" after it:
# "2x" is a factor, as everywhere else (#1429)
CITATION_NUMBER = r"[1-9]\d{0,3}(?:[a-wyz](?![\w-]))?"
CITATION_ITEM = rf"{CITATION_NUMBER}(?:\s*[-\u2013\u2014]\s*{CITATION_NUMBER})?"
# the equals signs of a pieced left double arrow right before `\Z`: the numbers step reads
# "⇐=" as "⇐", so they are no sign of their own on a second run (#984, #1408)
PIECED_LEFT_DOUBLE_END = re.compile("⇐=+\\Z")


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
    return not PIECED_LEFT_DOUBLE_END.search(text, max(0, start - 64), start)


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


def one_arrow_at_end(text: str) -> str:
    """`text` with a left arrow printed in pieces at its end ("←−", "←−−", "⇐=") cut to its one
    arrow ("←", "⇐"): the numbers step reads it so, and a second run sees only that arrow, so
    the sign before a bracket is judged on it, never on its last piece (#1408, #2180). A right
    arrow in pieces ends in its arrow already."""
    tail = LEFT_ARROW_TAIL.search(text) or PIECED_LEFT_DOUBLE_END.search(text)
    return text[: tail.start() + 1] if tail else text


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


_MATHS_LETTER = re.compile("[\U0001d400-\U0001d7ff\u2100-\u214f]")  # all `_plain` changes


def _plain(char: str) -> str:
    code = ord(char)
    if 0x1D400 <= code <= 0x1D7FF or 0x2100 <= code <= 0x214F:
        folded = unicodedata.normalize("NFKC", char)
        if len(folded) == 1:
            return folded
    return char


# the maths alphabets set slanted or ornate: their letters are variables, not units (ISO 80000)
_SLANTED = ("ITALIC", "SCRIPT", "FRAKTUR", "DOUBLE-STRUCK")
# the letters of those alphabets that Unicode gives among the letterlike symbols, in the gaps
# of U+1D400 to U+1D7FF ("ℎ" is the italic h, "ℛ" the script R, "ℭ" the fraktur C, "ℝ" the
# double-struck R): variables as the alphabets' other letters are (#1709). Not "ℓ", the litre
# sign, nor the upright kelvin sign "K".
SLANTED_LETTERLIKE = frozenset(
    char
    for char in map(chr, range(0x2100, 0x2150))
    if len(plain := unicodedata.normalize("NFKC", char)) == 1
    and plain.isascii()
    and plain.isalpha()
    and char != "ℓ"
    and any(
        style in unicodedata.name(char, "")
        for style in ("SCRIPT", "BLACK-LETTER", "DOUBLE-STRUCK", "PLANCK CONSTANT")
    )
)


def slanted_letter(char: str) -> bool:
    """True for a maths letter set slanted or ornate ("𝑚", "𝓂", "𝔪", "𝕞", "ℎ"): a variable
    to the units step, which `upright` leaves as printed."""
    if "\U0001d400" <= char <= "\U0001d7ff":
        return char.isalpha() and _upright_char(char) == char
    return char in SLANTED_LETTERLIKE


def italic(letter: str) -> str:
    """The mathematical italic form of a plain ASCII letter ("m" as "𝑚"; "h" as "ℎ", the
    letterlike sign Unicode gives the italic h in place of U+1D455)."""
    if letter == "h":
        return "ℎ"
    case = "SMALL" if letter.islower() else "CAPITAL"
    return unicodedata.lookup(f"MATHEMATICAL ITALIC {case} {letter.upper()}")


def upright(text: str) -> str:
    """The text with upright maths letters and digits as plain ones ("𝐬" as "s", "𝟏" as "1");
    same length. An italic one ("𝑠") stays: it names a variable, and units are set upright."""
    if text.isascii():
        return text
    return "".join(_upright_char(char) for char in text)


def plain_letters(text: str) -> str:
    """The text with every maths letter as the plain one, italic too: a formula's sign is judged
    by the letters beside it ("\U0001d465 \u2192 0"); same length (#3052)."""
    return text if text.isascii() else text.translate(_plain_letters())


@cache
def _plain_letters() -> dict[int, str]:
    codes = [
        *range(0x1D400, 0x1D800),
        *map(ord, "\u2102\u210d\u2115\u2119\u211a\u211d\u2124\u2113"),
    ]
    folded = ((code, unicodedata.normalize("NFKC", chr(code))) for code in codes)
    # a relation's bar and the long arrows are the short ones to a rule (#3063)
    signs = {0x2223: "|", 0x27F6: "\u2192", 0x27F5: "\u2190"}
    return {code: letter for code, letter in folded if len(letter) == 1} | signs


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
    if text.isascii() or _MATHS_LETTER.search(text) is None:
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


# a German court's file number ("VI ZR 8/14", "1 BvR 209/83", "3-10 O 86/12"): a chamber
# number (Roman or Arabic), a register of one to five letters and number/year. The number and
# unit steps leave it as printed: "8/14" is no fraction, the "W" of "13 W 17/12" no watt.
# The chamber never starts inside a longer number joined by a hyphen: "03-12 Die 1/12" in
# "2019-03-12 Die 1/12" is a date's end, and a second run would read the fraction (#1128).
FILE_NUMBER_DE = (
    r"(?<![\w/.,])(?<!\d-)(?:[IVX]{1,6}|\d{1,3}(?:-\d{1,3})?)\s+(?!Uhr\b)[A-ZÄÖÜ][A-Za-zäöü]{0,4}"
    r"\s+\d{1,5}/\d{2}(?:\d{2})?(?![\w/])"
)

# not after a full stop, but for one that ends a word: the abbreviations step reads "Abb.1:1"
# as "Abbildung 1:1", so a second run must decide as the first ("x.5" is the variable x).
# Rules that look for a letter before a number let an "x" stand there ("1x1:1"), since the
# units step may read it "mal". German only: English keeps no number glued to a stop.
STOP_DE = (
    r"(?:(?<!\.)|(?<=[^\W\d_xX]\.)|(?<=[^\W\d_][xX]\.)|(?<=\d[xX]\.)"
    # after a power too: "5 m^2.45:1" is "5 Quadratmeter.45:1" after the units step
    r"|(?<=\^\d\.)|(?<=\^\d\d\.)|(?<=\}\.)|(?<=[⁰¹²³⁴⁵⁶⁷⁸⁹]\.)"
    # and after "×", which the units step reads "mal"
    r"|(?<=×\.))"
)

# "s. u. a.": a chain that means neither "siehe unten" nor anything a rule could say, so the
# abbreviations step reads no part of it and the units step no "s" after a number (#2268);
# "s. u. a. a. O." is "siehe unten am angegebenen Ort"
SEE_CHAIN_DE = r"s\.\s?u\.\s?a\.(?!\w|\s?a\.\s?O\.)"

# --- N9 ISO dates ----------------------------------------------------------------------------
# One shape per language, shared by the numbers step that reads the date and the units step
# that reads no unit after its day ("2019-03-12 W" is no "12 Watt", #2057), so the two never
# disagree on where a date is.
_ISO_DATES = {
    # "2024/12/16" as well, as the year first has one meaning, but not inside a path (#3034);
    # after an en dash too, which the range rule reads "to": a second run sees "to 2019-03-05"
    # ("2019-03-01–2019-03-05", "3–1999-02-01", #957)
    "en": re.compile(
        r"(?<![\w.:/-])(?P<y>1[5-9]\d\d|20\d\d)(?P<by>[-/])\n?(?P<m>0[1-9]|1[0-2])(?P=by)"
        r"\n?(?P<d>0[1-9]|[12]\d|3[01])(?!(?<=/\d\d)/)"
        r"(?![\w⁺⁻^-]|[.,]\d)"  # not before a power: "2019-03-12⁻⁴" is no date
    ),
    # after an en dash too, which the range rule reads "bis": a second run sees
    # "bis 2019-03-05" (#957)
    "de": re.compile(
        r"(?<![^\WxX])(?<![:/-])(?<!\d,)"
        + STOP_DE
        + r"(?P<y>1[5-9]\d\d|20\d\d)(?P<by>[-/])\n?(?P<m>0[1-9]|1[0-2])(?P=by)\n?"
        r"(?P<d>0[1-9]|[12]\d|3[01])(?!(?<=/\d\d)/)"
        # a letter after it: the numbers step decides (`numbers_de._year_left_alone`)
        r"(?![\d_]|[⁺⁻^-]|[.,:/]\d)"
    ),
}


def iso_dates(text: str, language: str) -> Iterator[re.Match[str]]:
    """The ISO dates in `text`, in text order, in the shape of the language ("en", "de"),
    whose day the month has: where the numbers step reads a date unless what is around it
    forbids, and where the units step reads no unit after the day (#2057). Nothing for
    another language."""
    pattern = _ISO_DATES.get(language)
    if pattern is None:
        return
    for match in pattern.finditer(text):
        year, month, day = int(match["y"]), int(match["m"]), int(match["d"])
        if day <= calendar.monthrange(year, month)[1]:
            yield match


_NEXT_TOKEN = re.compile(r"\s{1,2}(\S+)")
# an accent printed apart that goes on a word, as a PDF gives it: "4 m\u00a8annliche" (#2860)
ACCENT_IN_A_WORD = re.compile(
    "[\u00a8\u00b4][aeiouyAEIOUY]|\u02dc[nNaoAO]|\u00b8[cCsS]|\u02c7[a-zA-Z]"
)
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
    if token is None:
        return False
    base = _unit_base(language).match(upright(token.group(1)))
    return base is not None and not ACCENT_IN_A_WORD.match(text, token.start(1) + base.end())


# a telephone number after the word that says it is one, left whole: "Tel. 555-1234" (#2928)
_PHONE = re.compile(
    r"(?<!\w)(?:Tel\.|[Tt]elephone|Telefon(?:nummer)?|[Pp]hone(?:\snumber)?|[Ff]ax|Telefax"
    r"|Faxnummer|Mobil"
    r"|Mobile|Handy|Hotline)(?:-?(?:Nr\.|Nummer|No\.|number))?:?\s?"
    r"(?P<number>[+(]?\d[\d()/.\u2010-\u2013 \u00a0-]{3,}\d)(?![\w%])"
)


# ... or whose groups say so: "(212) 555-1234", "+1 212 555-1234", "+44 20 7946 0958" (#3039)
_PHONE_BY_GROUPS = re.compile(
    r"(?<![\w.,/-])(?:\(\d{3}\)\s?\d{3}-\d{4}|\+\d{1,3}[ .-]\(?\d{2,4}\)?[ .-]\d{3,4}[.-]\d{4}"
    r"|\+\d{1,3} \d{2,4} \d{4} ?\d{3,4})(?![\w%-]|[.,]\d)"
)


def phone_numbers(text: str) -> list[tuple[int, int]]:
    """The spans of the telephone numbers in `text`, where no range or grouped number is read."""
    named = [match.span("number") for match in _PHONE.finditer(text)]
    return named + [match.span() for match in _PHONE_BY_GROUPS.finditer(text)]


# "12,500 cal BP", "4500 cal yr BP", "3200 cal BC": a calibrated age, no calories (#2923)
CALIBRATED = re.compile(
    r"(?<![\w.])cal\.?(?=\s(?:(?P<unit>k?a|kyrs?|yrs?|years|Jahre|J\.)\s)?"
    r"(?:BP|BCE?|AD|CE|[vn]\.\s?Chr\.|(?:vor|nach)\sChristus)(?!\w))"
)

# "2,5 %-Pkt.", which the abbreviations step reads "Prozentpunkte" (#2918)
PERCENT_POINTS = re.compile(r"\s?%-Pkte?\.")


def unit_starts_at(text: str, position: int, language: str) -> bool:
    """True if a unit of the language's list starts at `position`, maybe with a power ("s"
    in "s⁻¹", "m" in "m²"), an upright maths letter as the plain one ("𝐦")."""
    near = upright(text[position : position + _UNIT_LOOK])
    return _unit_base(language).match(near) is not None


@cache
def _unit_base(language: str) -> re.Pattern[str]:
    return re.compile(_unit_start(language).pattern.replace("(?![^\\W\\d_])", _NO_LETTER))


_NO_LETTER = "(?![^\\W\\d_\u2070\u00b9\u00b2\u00b3\u2074-\u2079])"


# --- the twins of the English and German rules (#1118) ---------------------------------------
# every look back before a match reads at most this many characters, so a long block takes
# linear time (#132); what the rules look for before a number is a few words
WINDOW = 64


def text_before(text: str, at: int) -> str:
    """The text just before `at`: at most `WINDOW` characters."""
    return text[max(0, at - WINDOW) : at]


# powers
SUPERSCRIPTS = "⁰¹²³⁴⁵⁶⁷⁸⁹"
SUPER_DIGIT = {char: str(n) for n, char in enumerate(SUPERSCRIPTS)}
# a power ends where its superscripts end: "10⁶⁻⁴" is no power the voice could say
SUPER = f"[⁺⁻]?[{SUPERSCRIPTS}]+(?![⁺⁻^])"
RAISED = "[⁰¹²³⁴⁵⁶⁷⁸⁹]"
# what a unit's power is not said for, by the language's decimal mark, since print does not
# say what is meant or half of it would be a wrong power: a chain of powers ("m^2^3", #2281),
# and a decimal power with a number, a ratio's colon, an "x" or another letter glued after it
# ("s^2,5-3", "m^-1.5:3", "s^2,5x", #2285). The match runs to the end of what is glued.
_ONE_POWER = (
    r"(?:\^(?:\{[+\u2212-]?\d++\}|\([+\u2212-]?\d++\)|[+\u2212-]?\d++)"
    f"|[⁺⁻]?[{SUPERSCRIPTS}]++)"
)
UNSAID_UNIT_POWER = {
    mark: re.compile(
        rf"{_ONE_POWER}(?:{_ONE_POWER}|\^)+"
        rf"|\^[\u2212-]?(?:0|[1-9]\d*+){re.escape(mark)}\d++"
        r"(?:[\w⁺⁻^]|[.,](?=\w)|:(?=\d)|-\n?(?=\d))+"
    )
    for mark in ".,"
}
# the letters of a unit right before its power, a micro or degree sign with them
UNIT_LETTERS_BEFORE = re.compile(r"(?:\u00b0|[^\W\d_])+\Z")
# right after a number's power, and right after a power of ten: "110⁴", "3.10⁴", "3,10⁴" or
# "x10⁴" is no power of ten
AFTER_A_POWER = "|".join(f"(?<=\\d{sign}{RAISED}{{{n}}})" for sign in ("", "[⁺⁻]") for n in (1, 2))
AFTER_A_POWER_OF_TEN = "|".join(
    f"(?<=(?<![\\w.,])10{sign}{RAISED}{{{n}}})" for sign in ("", "[⁺⁻]") for n in (1, 2)
)
# a signed power of a bracketed term, "(I − P)⁻¹" (an inverse), its raise printed or in its
# run (#589, #815); not before a letter or digit, which may go on the power ("(x)⁻¹y")
BRACKET_POWER = re.compile(
    r"(?P<base>[)\]])(?P<exp>[⁺⁻][" + SUPERSCRIPTS + r"]+)(?![\w⁺⁻^" + SUPERSCRIPTS + "])"
)
_CARET_BRACKET = re.compile(r"\^\([+\u2212-]?\d{1,9}\)\Z")


def bracket_powers(text: str) -> Iterator[re.Match[str]]:
    """The powers of a bracketed term, but none after a caret's bracket: a chain of powers is
    left as printed ("10^(10)\u207b\u2074", #2222), as "10^{10}\u207b\u2074" is."""
    for match in BRACKET_POWER.finditer(text):
        end = match.end("base")
        if _CARET_BRACKET.search(text, max(0, end - 13), end) is None:
            yield match


# a minus sign glued to a number before a power's base joins the two ("10−4⁻⁴")
GLUED_MINUS = re.compile(r"\d\u2212\Z")
# the squared letters the statistics step reads ("R squared", "R Quadrat"), as no power
SQUARED_STATISTICS = frozenset("Rrηωεχ")


def exponent_words(exponent: str) -> str:
    """An exponent's digits, superscript or not, after "minus " if it is negative: both
    languages say "minus"."""
    digits = "".join(SUPER_DIGIT.get(c, c) for c in exponent)
    if digits[:1] in "⁻\u2212-":
        return f"minus {digits[1:]}"
    return digits[1:] if digits[:1] in "⁺+" else digits


_LEFT_NUMBER = re.compile(r"[\d.,]*\d\Z")
_RIGHT_NUMBER = re.compile(r"[\u2212-]?[\d.,]*\d")


def range_reason(text: str, start: int, end: int, word: str) -> str:
    """The reason for a range's dash from `start` to `end` read as `word` ("to", "bis"): it
    quotes the range as printed, with the numbers on both sides."""
    left = _LEFT_NUMBER.search(text_before(text, start))
    right = _RIGHT_NUMBER.match(text, end)
    printed = (left.group() if left else "") + text[start:end] + (right.group() if right else "")
    return f'range "{" ".join(printed.split())}" read with "{word}"'


# --- English ranges (N2) -------------------------------------------------------------------
# the numbers step reads the dash "to", and the units step ends a label list at it, as a
# second run sees "to" there (#617): one rule for both; a list after a label word runs on
# over that "to", so its end is a label's number on both runs (#1366)
RANGE_TO_EN = "to"
# an en dash or figure dash, spaces allowed around it, or an em dash without spaces; a
# hyphen-minus that ends a line before a digit signs the second number too, as the hyphens
# step joins that line and a second run sees "–-1" (#2193)
_DASH_RANGE = re.compile(r"(?<=\d)(?P<dash>\s*[–‒]\s*|—)(?=[−-]?\.?\d|-\n\d)")
# ... between a number's power and a power of ten: "10⁴–10⁶ K" is "10 to the power of 4 to
# 10 to the power of 6 kelvin", as German reads it (#822); the power before it is read too
# PDF text often prints that dash as a hyphen-minus, and LaTeX sets one typed in math mode as a
# minus sign: unspaced between two powers of ten either is the range too ("10⁴-10⁶ K", #1243;
# "10⁴−10⁶ K", #1288), while "10⁴ - 10⁶" and "2²-1" may be a difference, and "110⁴", "3.10⁴"
# or "x10⁴" is no power of ten
POWER_RANGE = re.compile(
    f"(?P<dash>(?:{AFTER_A_POWER})"
    # its second power may be signed, as the second number of `_DASH_RANGE` is (#2276)
    + r"(?:\s*[–‒]\s*|—)(?=(?:[−-]\n?)?10)"
    + f"|(?:{AFTER_A_POWER_OF_TEN})"
    + r"[-−]\n?(?=10))(?=(?:[−-]\n?)?10[⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹])"
)
# a letter (no digit) glued to a number; the hyphen ranges of both languages read their range
# before one only where the units step reads a unit there (#1932)
# ... or a slash and a unit, a rate ("20-30/min", #2666)
GLUED_LETTER = re.compile(r"/?[^\W\d_]")
# a hyphen between two plain numbers that are not part of a longer chain; after a full stop
# only an abbreviation's (`english_ranges`). A letter glued to the second number ends the
# chain too, but `english_ranges` reads the range only where a unit is glued there
_HYPHEN_RANGE = re.compile(
    r"(?<![\w,/:-])(?<!-\n)(?P<a>\d{1,4}(?:\.\d+)?)(?P<dash>-\n?)(?P<b>\d{1,4}(?:\.\d+)?)"
    r"(?:(?![\w/:-]|[.,]\d)|(?=" + GLUED_LETTER.pattern + "))"
)
# a year and the last two digits of a later one ("the 2019-20 season", "1914-18"). "2010-12" may
# be a month, and after a name in capitals ("ISO 1990-95") it is a number of its own; a Roman
# numeral ("World War II 1939-45") or a semester's or business year's short form is no such name
# (#2914)
_NAME_IN_CAPITALS = re.compile(
    r"(?<![^\W\d_])(?!(?:[IVX]+|WS|SS|GJ|SJ|FY|AY)[ \u00a0])[A-Z]{2,}[ \u00a0]\Z"
)


def short_year_range(text: str, start: int, first: float, second: str) -> bool:
    """True if a hyphen range of the numbers `first` and `second` that starts at `start` is one
    of years, the second in its last two digits."""
    return (
        1500 <= first < 2100
        and re.fullmatch(r"\d\d", second) is not None
        and int(second) > max(12, first % 100)
        and _NAME_IN_CAPITALS.search(text, max(0, start - 16), start) is None
    )


# ... which a comma glued to it stops, as "1,000-2,000" holds grouped digits; but a comma list
# of small whole numbers after a label ("Figures 1-3,5-8", "Fig.1-3,5–8") is read as the en
# dash list is (#1867): a leading zero ("000"), a decimal, a number of four digits or a letter
# in it is no such list, nor is one with a falling pair, a score or a code ("3-1")
_LIST_ITEM = r"[1-9]\d{0,2}(?:[-‒–—][1-9]\d{0,2})?"
_LIST_JOIN = r"(?:, ?|,? (?:and|or|&) )"
_COMMA_LIST = re.compile(
    rf"(?<![\w,/:-]){_LIST_ITEM}(?:{_LIST_JOIN}{_LIST_ITEM})*(?![\w/:-]|[.,]\d)"
)
_LIST_PAIR = re.compile(r"(?P<a>\d+)(?P<dash>[-‒–—])(?P<b>\d+)")
_WORD_BEFORE = re.compile(r"(?<![\w.])(?P<word>[^\W\d_][\w.]*) \Z")
_PAGES = frozenset({"p.", "pp.", "pg.", "pgs.", "no."})


# A range glued to a word's full stop ("own.5–8", "bedrooms.9,11–13") is a superscript
# citation's shape (#100) even once a second run has lost its raise, so it is the citations
# step's to judge: the numbers step leaves its whole run as printed and no range rule reads
# its dashes, on any run (#1807). After a word of one
# or two letters ("pp.", "Nr.") the range is a page's or a number's, as no citation is taken
# to follow it without a raise, and so after an abbreviation the abbreviations step may read
# glued ("Fig.5–8" is "Figure 5–8", whose range a second run reads). German reads a hyphen
# range after a full stop, so its hyphen joins the run too ("Haus.5-8", #1856). English's
# hyphen range rule reads none there but an abbreviation's or a page's (#1839, #1883), yet a
# run that starts with a hyphen would end before an en dash, which a range rule would then
# read ("own.1-3,5–8"), so its hyphen joins the run as well (#1861).
def _glued_pattern(dashes: str) -> re.Pattern[str]:
    return re.compile(
        r"(?<!\w)(?P<word>[^\W\d_]{3,}\.)"
        rf"(?P<numbers>\d+(?:,\d+)*[{dashes}]\d+(?:[,{dashes}]\d+)*)"
    )


_GLUED_TO_A_WORD = {"en": _glued_pattern("‒–—-"), "de": _glued_pattern("‒–—-")}


@cache
def _abbreviated(language: str) -> tuple[str, ...]:
    """The language's abbreviations that end in a full stop, lower case, as printed."""
    listed = abbreviations(language) or ()
    forms = {form.lower() for entry in listed for form in entry.printed if form.endswith(".")}
    return tuple(sorted(forms))


def _is_abbreviation(text: str, stop: int, language: str) -> bool:
    """True if the text up to `stop` ends in one of the language's abbreviations."""
    return any(
        len(form) <= stop
        and text[stop - len(form) : stop].lower() == form
        and not text[max(0, stop - len(form) - 1) : stop - len(form)].isalpha()
        for form in _abbreviated(language)
    )


def _is_glued_label(text: str, stop: int) -> bool:
    """True if the English text up to `stop` ends in a listed abbreviation or in one of `_PAGES`,
    after which a glued range is a figure's or a page's (#1839, #1883, #3039)."""
    return _is_abbreviation(text, stop, "en") or any(
        text[max(0, stop - len(form)) : stop].lower() == form
        and not text[max(0, stop - len(form) - 1) : stop - len(form)].isalpha()
        for form in _PAGES
    )


def glued_to_a_word(text: str, language: str) -> list[tuple[int, int]]:
    """The spans of the runs of numbers with a range in them glued to a word's full stop, in
    order, which no rule reads in `language`."""
    return [
        match.span("numbers")
        for match in _GLUED_TO_A_WORD[language].finditer(text)
        if not _is_abbreviation(text, match.end("word"), language)
        # "part VIII.5\u20137" numbers a section, as "part II.5\u20137" does (#3052)
        and not _NUMERAL_END.search(match["word"])
    ]


def _glued_run_from(glued: Sequence[tuple[int, int]], at: int) -> tuple[int, int]:
    """The last of the `glued_to_a_word` runs that starts at or before `at`, or (0, 0)."""
    i = bisect.bisect_left(glued, (at + 1,)) - 1
    return glued[i] if i >= 0 else (0, 0)


def in_a_glued_run(glued: Sequence[tuple[int, int]], at: int) -> bool:
    """True if `at` lies inside one of the `glued_to_a_word` runs, after its first digit."""
    start, end = _glued_run_from(glued, at)
    return start < at < end


def outside_glued_runs(
    found: Sequence[Candidate], glued: Sequence[tuple[int, int]]
) -> list[Candidate]:
    """The candidates that lie in none of the `glued_to_a_word` runs."""
    kept = []
    for candidate in found:
        start, end = _glued_run_from(glued, candidate.start)
        if not start <= candidate.start < candidate.end <= end:
            kept.append(candidate)
    return kept


# "Case No. 19-1392": a year and a running number, no range (#2828); "Pub. L. 111-148": a
# Congress and its law (#3026)
_CASE_NUMBER = re.compile(
    r"(?:(?<!\w)No\.\s|\b[Cc]ase\s(?:no\.|[Nn]umber)\s|\b[Dd]ocket\s(?:no\.|[Nn]umber)\s)"
    r"\d\d-\d{3,5}(?![\w-])"
    r"|(?:\bPub\.\s?L\.|\bP\.\s?L\.|\bPublic\sLaw)\s(?:(?:[Nn]o\.|[Nn]umber)\s)?"
    r"\d{2,3}-\d{1,3}(?![\w-])"
)


# "6-4, 3-6, 7-5" and "3-6 7-6(5) 6-4": a row of scores if one of its pairs falls (#2930)
_SCORES = re.compile(
    r"(?<![\w.,/-])\d{1,2}-\d{1,2}(?:\(\d{1,2}\))?"
    r"(?:(?:,\s|,?\sand\s|\s)\d{1,2}-\d{1,2}(?:\(\d{1,2}\))?)+(?![\w%-]|[.,]\d)"
)


def _scores(text: str) -> list[tuple[int, int]]:
    """The spans of the rows of scores in `text`, whose pairs are no ranges."""
    found = []
    for match in _SCORES.finditer(text):
        pairs = re.findall(r"(\d+)-(\d+)", match.group())
        if any(int(a) > int(b) for a, b in pairs):
            found.append(match.span())
    return found


# "1,000-2,000 people", "$500-1,000": the voice says the second number as a row of zeros (#3109)
_GROUPED_RANGE = re.compile(
    r"(?<![\w.,:/\u2212\u2013-])(?P<a>\d{1,3}(?:,\d{3})*)(?P<dash>-)"
    r"[$\u20ac\u00a3]?(?P<b>\d{1,3}(?:,\d{3})+)(?![\w-]|[.,]\d)"
)


def english_ranges(text: str, unit_at: Callable[[int], bool] = lambda _: False) -> list[Candidate]:
    """Each English range's dash read as " to " ("3–5" as "3 to 5"), but in a run of numbers
    glued to a word's full stop (`glued_to_a_word`). A hyphen range with a letter glued to it
    is read only where `unit_at` says the units step reads a unit from that letter."""
    glued = glued_to_a_word(text, "en")
    found = []
    for match in (*_DASH_RANGE.finditer(text), *POWER_RANGE.finditer(text)):
        start, end = match.span("dash")
        if in_a_glued_run(glued, start):
            continue
        found.append(
            Candidate(start, end, f" {RANGE_TO_EN} ", range_reason(text, start, end, RANGE_TO_EN))
        )
    cases = {match.end() for match in _CASE_NUMBER.finditer(text)}
    scores = _scores(text)
    for match in _HYPHEN_RANGE.finditer(text):
        if match.end() in cases or in_a_glued_run(scores, match.start("dash")):
            continue
        if standard_year(text, match):
            continue  # "IEEE Std 754-2008" (#3039)
        first = float(match["a"])
        if first >= float(match["b"]) and not short_year_range(
            text, match.start(), first, match["b"]
        ):
            continue  # "3-1" is a score or a code, not a range
        if GLUED_LETTER.match(text, match.end()) and not unit_at(match.end()):
            # "1-3a" is a label's or a code's; but "1-3cm" is a range, as a second run reads
            # "1-3 centimetres", and as "1–3cm" is (#1932)
            continue
        if text[match.start() - 1 : match.start()] == "." and not _is_glued_label(
            text, match.start()
        ):
            # "1.2.3-4" is a dotted number's last part; but "Fig.5-8" is read as "Fig.5–8" is,
            # as the abbreviations step reads it "Figure 5-8", whose range a second run reads,
            # and "pp.5-8" as "pp.5–8" is, so one page range does not read two ways
            continue
        start, end = match.span("dash")
        found.append(
            Candidate(start, end, f" {RANGE_TO_EN} ", range_reason(text, start, end, RANGE_TO_EN))
        )
    read = {candidate.start for candidate in found}
    grouped = (
        match.start("dash")
        for match in _GROUPED_RANGE.finditer(text)
        if int(match["a"].replace(",", "")) < int(match["b"].replace(",", ""))
    )
    for start in (*grouped, *_label_list_hyphens(text)):
        if start not in read:
            found.append(
                Candidate(
                    start,
                    start + 1,
                    f" {RANGE_TO_EN} ",
                    range_reason(text, start, start + 1, RANGE_TO_EN),
                )
            )
    return found


# "(4)\u2013(6)", "(a)\u2013(c)", "(i)-(iii)": two bracketed labels of one kind, the second later
_BRACKET_RANGE = re.compile(
    r"(?<![\w)\]])\((?:(?P<a>\d{1,3})|(?P<c>[a-z])|(?P<e>[ivx]{1,5}))\)"
    r"(?P<dash>\s?[\u2013\u2014-]\s?)"
    r"\((?:(?P<b>\d{1,3})|(?P<d>[a-z])|(?P<f>[ivx]{1,5}))\)(?![\w(\[])"
)


def bracket_ranges(text: str, word: str) -> list[Candidate]:
    """The dash between two bracketed labels read as `word`: "Equations (4) to (6)" (#2671)."""
    found = []
    for match in _BRACKET_RANGE.finditer(text):
        first, second = match["a"] or match["c"] or match["e"], match["b"] or match["d"]
        second = second or match["f"]
        numbers = match["a"] is not None and match["b"] is not None
        romans = all(set(label) <= set("ivx") for label in (first, second))
        letters = match["c"] is not None and match["d"] is not None
        if (
            (numbers and int(first) < int(second))
            or (letters and first < second)
            or (romans and roman_value(first.upper()) < roman_value(second.upper()))
        ):
            start, end = match.span("dash")
            printed = f"({first}){match['dash']}({second})"
            reason = f'range "{printed}" read with "{word}"'
            found.append(Candidate(start, end, f" {word} ", reason))
    return found


# a caret power that is a fraction: in brackets ("x^(1/2)", "x^{-2/3}"), or a bare "^1/2",
# since nobody prints a power of 1; "x^3/2" may be the cube over two and stays the other rules'
# (#2673). Not after a power, whose chain is left as printed, nor before what may go on it.
FRACTION_POWER = re.compile(
    r"\^(?:(?P<open>[({])(?P<sign>[\u2212-]?)(?P<n>[1-9])/(?P<d>[2-9])[)}]"
    r"|(?P<minus>[\u2212-]?)1/(?P<root>[2-9])(?![:/]|-(?![^\W\d_])|[.,]\d))"
    r"(?![\w\u207a\u207b^" + SUPERSCRIPTS + "])"
)
_FRACTION_NAMES = {
    "en": (["half", "third", "quarter", "fifth", "sixth", "seventh", "eighth", "ninth"], "s"),
    "de": (
        ["halb", "Drittel", "Viertel", "Fünftel", "Sechstel", "Siebtel", "Achtel", "Neuntel"],
        "",
    ),
}


def fraction_powers(text: str, language: str, power: str) -> list[Candidate]:
    """Each caret power that is a fraction, said after the `power` words: "x^(1/2)" is "x to
    the power of 1 half", "x hoch ein halb" (#2673)."""
    names, many = _FRACTION_NAMES[language]
    found = []
    for match in FRACTION_POWER.finditer(text):
        base = text[max(0, match.start() - 2) : match.start()]
        if not base or not (base[-1].isalnum() or base[-1] in ")]}") or base[0] == "^":
            continue
        n, d = int(match["n"] or 1), int(match["d"] or match["root"])
        name = names[d - 2]
        if n > 1:
            name = {"half": "halves", "halb": "Halbe"}.get(name, name + many)
        count = "ein" if n == 1 and language == "de" else str(n)
        minus = "minus " if match["sign"] or match["minus"] else ""
        words = f" {power} {minus}{count} {name}"
        reason = f'power "{match.group()}" read as "{words.strip()}"'
        found.append(Candidate(match.start(), match.end(), words, reason))
    return found


# a whole number and a fraction printed after it: "2 1/2", "2\u00bd" (#2685)
_FRACTION_SIGNS = {
    "\u00bd": (1, 2),
    "\u00bc": (1, 4),
    "\u00be": (3, 4),
    "\u2153": (1, 3),
    "\u2154": (2, 3),
}
_MIXED = re.compile(
    # after the colon of a ratio, which is read "to" ("1:1 \u00bc"), but after no other
    r"(?<![\w.,/^\u2013\u2212-])(?<!(?<!\d):)(?<!\d )(?<!\d hundert )(?P<whole>[1-9]\d?)"
    rf"(?:[ \u00a0]?(?P<sign>[{''.join(_FRACTION_SIGNS)}])|[ \u00a0](?P<n>[1-7])/(?P<d>[2348]))"
    # before a hyphen in "2 1/2-year-old", "2\u00bd-j\u00e4hrig" (#2898)
    r"(?![\w/:\u207a\u207b^]|-(?!(?:year|month|week|day|hour|minute|mile|inch|foot|fold)(?!\w)"
    r"|(?:j\u00e4hrig|monatig|w\u00f6chig|t\u00e4gig|st\u00fcndig|min\u00fctig|fach))|[.,]\d)"
)


# ... and a range with such a number at an end: "1\u20131\u00bd", "\u00bd\u20131" (#2751)
_SIGNED_END = rf"(?:\d\d?[ \u00a0]?)?[{''.join(_FRACTION_SIGNS)}]|[1-9]\d?[ \u00a0][1-7]/[2348]"
_MIXED_RANGE = re.compile(
    r"(?<![\w.,/:^\u2013\u2212-])(?<!\d )"
    rf"(?:(?P<a>{_SIGNED_END})[ \u00a0]?[\u2013-][ \u00a0]?(?P<b>{_SIGNED_END}|[1-9]\d?)"
    rf"|(?P<c>[1-9]\d?)[ \u00a0]?[\u2013-][ \u00a0]?(?P<d>{_SIGNED_END}))"
    r"(?![\w/:\u207a\u207b^\u2013-]|[.,]\d)"
)
_END_PARTS = re.compile(r"(?P<whole>\d*?)[ \u00a0]?(?:(?P<sign>[^\d\s/])|(?P<n>\d)/(?P<d>\d))\Z")


def _range_end(printed: str, language: str) -> str:
    """One end of a range in words: "1\u00bd" is "1 and a half", "\u00bd" "half"; "2" stays."""
    parts = _END_PARTS.fullmatch(printed)
    if parts is None:
        return printed
    n, d = _FRACTION_SIGNS.get(parts["sign"] or "") or (int(parts["n"]), int(parts["d"]))
    if parts["whole"]:
        return _mixed_words(int(parts["whole"]), n, d, language)
    if d == 2:
        return "ein halb" if language == "de" else "half"
    names, many = _FRACTION_NAMES[language]
    if n == 1:
        return f"{'ein' if language == 'de' else 'a'} {names[d - 2]}"
    return f"{n} {names[d - 2]}{many}"


def _mixed_words(whole: int, n: int, d: int, language: str) -> str:
    names, many = _FRACTION_NAMES[language]
    if language == "de":
        if 2 * n == d and whole in _HALVES_DE:
            return f"{_HALVES_DE[whole]}einhalb"
        return f"{whole} und {'ein' if n == 1 else n} {names[d - 2]}"
    return f"{whole} and {f'a {names[d - 2]}' if n == 1 else f'{n} {names[d - 2]}{many}'}"


def mixed_numbers(text: str, language: str) -> list[Candidate]:
    """Each whole number with a fraction, said as one number: "2 1/2" is "2 and a half",
    "zweieinhalb" (#2685). After a label word ("Table 2 1/3 of") they are two numbers."""
    found = []
    for match in _MIXED_RANGE.finditer(text):
        if "/" in match.group() and slash_labels(text, match.start(), language):
            continue
        ends = (match["a"] or match["c"], match["b"] or match["d"])
        first, last = (_range_end(end, language) for end in ends)
        words = f"{first} {'bis' if language == 'de' else 'to'} {last}"
        reason = f'"{match.group()}" read as "{words}"'
        found.append(Candidate(match.start(), match.end(), words, reason))
    for match in _MIXED.finditer(text):
        sign = _FRACTION_SIGNS.get(match["sign"] or "")
        n, d = sign or (int(match["n"]), int(match["d"]))
        if n >= d or (sign is None and slash_labels(text, match.start(), language)):
            continue
        words = _mixed_words(int(match["whole"]), n, d, language)
        reason = f'"{match.group()}" read as "{words}"'
        found.append(Candidate(match.start(), match.end(), words, reason))
    return found


_HALVES_DE = dict(
    enumerate("ein zwei drei vier fünf sechs sieben acht neun zehn elf zwölf".split(), 1)  # noqa: SIM905
)


# a number in a computer's notation for powers of ten: "2.3e-5", "1e-4", "1.5E6", "1e6"; a
# capital "E" with neither a sign nor a decimal part may be a name ("3E8")
_E_NUMBER = (
    r"(?:\d{1,3}(?:[.,]\d{1,6})?(?:e|E(?=[+\u2212-]))|\d{1,3}[.,]\d{1,6}E)[+\u2212-]?0{0,2}\d{1,3}"
)
_E_NUMBERS = re.compile(
    rf"(?<![\w.,/:^\u2013-])(?P<first>{_E_NUMBER})(?:\s?[\u2013-]\s?(?P<last>{_E_NUMBER}))?"
    r"(?![\w\u207a\u207b^/:\u2013\u2212-]|[.,]\w)"
)


def e_numbers(text: str, language: str, times: str, power: str, to: str) -> list[Candidate]:
    """Each number in "e" notation, or a range of two, said as a power of ten: "2.3e-5" is
    "2.3 times 10 to the power of minus 5" (#2684)."""
    found = []
    for match in _E_NUMBERS.finditer(text):
        if slash_labels(text, match.start(), language):
            continue  # "Fig. 1e-4": the figure's part
        ends = [
            _e_words(end, language, times, power) for end in (match["first"], match["last"]) if end
        ]
        words = f" {to} ".join(ends)
        reason = f'"{match.group()}" read as "{words}"'
        found.append(Candidate(match.start(), match.end(), words, reason))
    return found


def _e_words(number: str, language: str, times: str, power: str) -> str:
    mantissa, exponent = re.split("[eE]", number)
    whole, _, fraction = mantissa.replace(",", ".").partition(".")
    if fraction and language == "de":
        said = f"{whole} Komma {' '.join(fraction)}"
    elif fraction.endswith("0"):  # as a decimal with trailing zeros reads (N4)
        said = f"{whole} point {' '.join(fraction)}"
    else:
        said = mantissa
    minus = "minus " if exponent[0] in "\u2212-" else ""
    ten = f"10 {power} {minus}{int(exponent.lstrip('+\u2212-'))}"
    return ten if said == "1" else f"{said} {times} {ten}"


# "Psalm 23,1-4": a hyphen before one digit, which the range rule leaves (#3108)
_TO_A_VERSE = re.compile(r"-[1-9](?![\w,.:/-]\d|\w|-)")


def verse_candidates(text: str, language: str) -> list[Candidate]:
    """The chapter and verse of each Bible verse, set apart by a comma (#2668)."""
    found = list(verses(text, language))
    ranges = [
        Candidate(end, end + 1, " bis ", f'"-" of verses "{text[start:end]}-" read as "bis"')
        for verse in found
        if language == "de"
        for start, end in verse.pairs[:1]
        if (_TO_A_VERSE.match(text, end) if len(verse.pairs) == 1 else text[end] == "-")
    ]
    return ranges + [
        Candidate(start, end, words, f'verse "{text[start:end]}" read as "{words}"')
        for verse in found
        for start, end in verse.pairs
        if (words := read_pair(text[start:end]))
    ]


def _label_list_hyphens(text: str) -> list[int]:
    """Where the hyphens of each comma list of ranges after a label stand (`_COMMA_LIST`)."""
    found = []
    for match in _COMMA_LIST.finditer(text):
        pairs = list(_LIST_PAIR.finditer(match.group()))
        if "," not in match.group() or not pairs or not _after_a_label(text, match.start()):
            continue
        if any(int(pair["a"]) >= int(pair["b"]) for pair in pairs):
            continue
        found += [match.start() + pair.start("dash") for pair in pairs if pair["dash"] == "-"]
    return found


def _after_a_label(text: str, start: int) -> bool:
    """True if a label word or a listed abbreviation stands right before `start`, glued to an
    abbreviation's or a page's full stop as "Fig.5-8" and "pp.5-8" are read (#1839, #1883), or
    after a space."""
    if text[start - 1 : start] == ".":
        return _is_glued_label(text, start)
    word = _WORD_BEFORE.search(text, max(0, start - 24), start)
    if word is None:
        return False
    listed = units("en")
    labels = listed.labels if listed is not None else frozenset()
    lowered = word["word"].lower()
    return lowered in labels or lowered in _PAGES or _is_abbreviation(text, word.end("word"), "en")


# the words of a mark over a symbol (#2709). The units step knows them: the "m" of "5 m-hat" is
# no metre on a second run
OVER_EN = {
    "\u0302": "hat",
    "\u0303": "tilde",
    "\u0304": "bar",
    "\u0305": "bar",
    "\u0307": "dot",
    "\u20d7": "vector",
}
OVER_DE = {
    "\u0302": "Dach",
    "\u0303": "Tilde",
    "\u0304": "quer",
    "\u0305": "quer",
    "\u0307": "Punkt",
    "\u20d7": "Vektor",
}

# Roman numerals
# not a letter with a mark over it, printed or read: "Section \u00ce" is "Section I-hat" (#2895)
_MARK_WORDS = "|".join(sorted({*OVER_EN.values(), *OVER_DE.values()}))
_NO_MARK = rf"(?!(?!\u0338\s?=)[\u0300-\u036f\u20d7]|-(?:{_MARK_WORDS})(?!\w))"
ROMAN = r"[IVX]{1,6}" + _NO_MARK
# a hyphen, an en dash, an em dash or any other dash (the Unicode hyphens, the figure dash,
# the horizontal bar and the minus sign, as #1239 lists them for citations), spaced or not,
# joins two numerals alike: the extracted text keeps the glyph a PDF had, not what a
# typographer meant by it; `numbers_de.dash_run_read` decides in code which dash is a range
# and which lone letter after it is a word (#1231)
RUN_SEP = r"\s*[/\u2010-\u2015\u2212-]\s*"
# a full stop between a numeral and a dash, as "Chapters I. — II." prints a range: it goes
# with the numeral's reading, so the run reads as "Chapters I — II" does (#1300); only the
# English run admits it, German leaves "Kapitel I. — II." as printed whole (#996)
_NUMERAL_END = re.compile(rf"(?:\A|[a-z]){ROMAN}\.\Z")  # "VIII." and "partVIII."
STOP_DASH = r"\.(?=\s*[\u2010-\u2015\u2212-])"
# a run never ends in a full stop, so one after a numeral inside it is a stop the English run
# admits before a dash (`STOP_DASH`) or a list joint (#2089), read with the numeral
ROMAN_PART = re.compile(r"(?P<numeral>" + ROMAN + r")\.?|(?P<sep>" + RUN_SEP + r")")
_VALID_ROMAN = re.compile(r"\A(?P<tens>X{0,3})(?P<units>IX|IV|V?I{0,3})\Z")
_UNITS = {"": 0, "I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9}


def roman_value(numeral: str) -> int:
    """A Roman numeral's value, 1 to 39; 0 for none ("IIX", "")."""
    match = _VALID_ROMAN.match(numeral)
    if not match or not numeral:
        return 0
    return 10 * len(match["tens"]) + _UNITS[match["units"]]


def roman_candidates(
    parts: Sequence[re.Match[str]], offset: int, keyword: str, slash: str, dash: str
) -> list[Candidate]:
    """A run's numerals read as digits, a "/" between them read as `slash` and any other
    separator as `dash`: the `ROMAN_PART`s of a run that starts at `offset` in the text,
    after `keyword` as printed."""
    found = []
    for part in parts:
        start, end = offset + part.start(), offset + part.end()
        if part is parts[-1]:
            end = offset + part.end("numeral")  # "Chapter II. — I argue": its stop stays
        if part["numeral"]:
            value = str(roman_value(part["numeral"]))
            reason = f'Roman numeral "{part["numeral"]}" after "{keyword}" read as "{value}"'
            found.append(Candidate(start, end, value, reason))
        else:
            sep = part["sep"].strip()
            words = slash if sep == "/" else dash
            reason = f'"{sep}" between Roman numerals read as "{words.strip()}"'
            found.append(Candidate(start, end, words, reason))
    return found


# "Section IV.2", "Kap. IV.2 und IV.3" (#2898): the numbers of a part, whose first is Roman
_PART_LABELS = {
    "en": r"[Ss]ections?|[Cc]hapters?|[Pp]arts?|[Tt]ables?|[Ff]igures?|[Aa]ppendix|[Tt]heorems?"
    r"|[Ll]emmas?|[Pp]ropositions?|[Cc]orollary|[Dd]efinitions?|[Ee]quations?"
    r"|(?:[Ss]ects?|[Ss]ecs?|[Cc]h|[Cc]hap|[Ff]igs?|[Tt]abs?|[Aa]pp|[Ee]qs?)\.",
    "de": r"Abschnitten?|Abschnitte?|Kapiteln?|Tabellen?|Abbildung(?:en)?|Anhang|Teil|Satz"
    r"|Definition|Beispiel|Gleichung(?:en)?|Formel|(?:Abb|Tab|Kap|Abschn|Anh|Gl)\.",
}


@cache
def _part_numbers(language: str) -> re.Pattern[str]:
    number = rf"{ROMAN}(?:\.\d{{1,2}}){{1,3}}"
    joint = r"und|oder|bis" if language == "de" else r"and|or|to"
    # what a first run says for "XIV.2,5", "XIV.1:1", "XIV.10\u2076" and "XIV.1\u2013.45":
    # no part numbers on a second run either (#2860)
    said = {"de": r"Komma \d|zu \d|hoch\b|bis \d+ Komma", "en": r"to the power\b|to \.\d"}[language]
    sign = "" if language == "de" else r"|(?<!\u00a7)(?<!\u00a7\s)\u00a7"
    return re.compile(
        rf"(?:(?<![\w.-])(?:{_PART_LABELS[language]}){sign})[ \u00a0]?"
        rf"(?P<run>{number}(?:(?:,? (?:{joint}) |, ?|[\u2013-]){number})*)"
        r"(?![\w%/:^\u00b0\u00d7\u207a\u207b\u2013-]|[.,]\d"
        rf"| ?[%\u00b0\u00d7]| (?:{said}))"
    )


_PART_PIECE = re.compile(rf"(?P<number>(?P<numeral>{ROMAN})(?P<rest>[.\d]+))|(?P<dash>[\u2013-])")


def part_numbers(text: str, language: str) -> list[Candidate]:
    """Each part number that opens with a Roman numeral, in digits (`_PART_LABELS`)."""
    found = []
    for match in _part_numbers(language).finditer(text):
        for piece in _PART_PIECE.finditer(match["run"]):
            at = match.start("run")
            if piece["dash"]:
                words = " bis " if language == "de" else " to "
            elif value := roman_value(piece["numeral"]):
                rest = piece["rest"]
                words = f"{value}{rest.replace('.', ' Punkt ') if language == 'de' else rest}"
            else:
                break
            if piece["numeral"] and language != "de":
                numeral = piece["numeral"]
                start, end = at + piece.start("numeral"), at + piece.end("numeral")
                digits = str(roman_value(numeral))
                reason = f'Roman numeral "{numeral}" in "{piece.group()}" read as "{digits}"'
                found.append(Candidate(start, end, digits, reason))
                continue
            reason = f'"{piece.group()}" read as "{words.strip()}"'
            found.append(Candidate(at + piece.start(), at + piece.end(), words, reason))
    return found


# statistics: an operator the step reads, as a lookahead, which makes a plain "R2" or "OR" a
# statistic; PDFs give "≠" as "=" and a combining long solidus, in either order
OPERATOR_AHEAD = r"\s*(?:\u0338=|=\u0338|[=<>≤⩽≦≥⩾≧≠≪≫])"
THEN_OPERATOR = f"(?={OPERATOR_AHEAD})"
# a test statistic that a df bracket may follow ("t(34)", "χ2(1, N = 100)")
TEST_STATISTIC = r"(?<![\w′'])(?:[tFrHUWzG]|χ[2²]?|X2|[Cc]hi2)"
# a Latin "X2" or "chi2" before a df bracket and "=" is a chi-square, as "χ2" is, in either
# language (#1120, #2694)
LATIN_CHI = re.compile(r"(?<![\w′'])(?:X2|[Cc]hi2)(?= ?\(\s*\d[^()]*\)\s*=)")
# the letter may carry a "p" for partial (ηp², η²p)
_SQUARED = re.compile(
    r"(?<![\w′'])(?P<name>[Rrηωεχ])(?P<p1>p)?(?:(?P<sup>²)|(?P<two>2))(?P<p2>p)?(?![\w²])"
)
_THEN_OPERATOR_OR_DF = re.compile(f"(?:{OPERATOR_AHEAD}|\\s*\\()")
_ODDS_RATIO = re.compile(
    r"(?<![\w′'])OR(?![\w′'])(?:"
    + THEN_OPERATOR
    # "OR 1.5 (95% CI 1.1-2.0)" (#3114)
    + r"|(?=\s\d{1,2}[.,]\d{1,2}[,;]?\s\(?9[059]\s?%[\s-]?[CK]I(?!\w)))"
)
# a bracket, "=" or ":" after "CI" makes it a confidence interval
BEFORE_CI_THING = re.compile(r"\s*[\[(=:]")
MAX_JOINED_INTERVALS = 8  # intervals read after one "CIs", so a long list costs linear time
# the degrees of freedom of an index a PDF lost: "F2,27 = 4.9" (#3056);
# "F1,2 = 0" may be an entry of a matrix
DF_OF_A_LOST_INDEX = re.compile(
    r"(?<![\w.,/-])F(?P<paren>(?P<a>\d{1,2}),\s?(?P<b>[4-9]|\d{2,4})(?P<n>(?!))?)"
    r"(?=\s?[=<>\u2264\u2265]\s?\d)"
)


def squared(text: str, plain: str, names: Mapping[str, str], partial: str) -> list[Candidate]:
    """R², η², ηp², ω², ε² and χ² read with their `names`, a partial η² with `partial` before
    its name; with a plain 2, as PDFs give it, only before an operator or a df bracket; and a
    Latin "X2" before a df bracket read as χ²."""
    found = [
        Candidate(*m.span(), names["χ"], f'"{m.group()}" read as "{names["χ"]}"')
        for m in LATIN_CHI.finditer(plain)
    ]
    for match in _SQUARED.finditer(plain):
        if match["two"] and not _THEN_OPERATOR_OR_DF.match(plain, match.end()):
            continue
        is_partial = bool(match["p1"] or match["p2"])
        if is_partial and match["name"] != "η":
            continue
        words = (partial if is_partial else "") + names[match["name"]]
        start, end = match.span()
        found.append(Candidate(start, end, words, f'"{text[start:end]}" read as "{words}"'))
    return found


@dataclass(frozen=True)
class SilentMarks:
    """The words of the marks both voices skip (#2701)."""

    language: str
    prime: str
    towards: str  # between the two ends of a strand: "5\u2032\u21923\u2032" is "5 prime to 3 prime"
    double_prime: str
    check: str
    cross: str
    tilde: str
    distributed: str
    transposed: str
    times: str
    between: Mapping[str, str]  # an operator between two operands, with its words
    before: Mapping[str, str]  # a sign before its operand, with its word
    over: Mapping[str, str]  # a combining mark over a symbol, with its word
    h_bar: str
    powers: Mapping[str, str]  # after a mark: "x̄²"


# a prime is a symbol's: after one or two letters, or up to four characters with a capital, a
# Greek letter or a digit among them ("Eq′", "um′q", "x1′"), before no word. It is an apostrophe
# in "don′t", "Einstein′s", "authors′" and "l′homme", a quote in "′a′";
# "\u00bd\u2033" is an inch (#3058)
_PRIME = re.compile(
    r"(?<![\w\u2032\u2033])(?![\u00bc-\u00be\u2150-\u215e])(?P<symbol>[^\W\d_][^\W_]{0,3})"
    r"(?P<mark>\u2032{1,2}|\u2033)"
    r"(?![\u2032\u2033])(?!(?:[a-z]{2}|[A-Z][a-z]|[stmd]\b))"
)
# the same typed with an apostrophe or, as Word does, with an acute ("f'(x)", "y'' + y = 0",
# "f´(x)", #1330): only after one letter that no quote opens and no number counts, and before
# its bracket or a sign, or after the word for a function. Elsewhere it is an apostrophe, a quote
# or feet, and an acute there is a stray accent (#127)
_TYPED_PRIME = re.compile(
    r"(?:(?<=[Ff]unction )|(?<=derivative )|(?<=Funktion )|(?<=ableitung )|(?<=Ableitung )"
    r"|(?<=funktion ))[A-Za-z\u0391-\u03c9](?P<named>['\u2019\u00b4]{1,2})(?=[ .,;:)](?!['\u2019]))"
    r"|(?<![\w'\u2018\u2019\u201a\u201b`\u00b4\u2032.])(?<!\d[ \u00a0])"
    # "p´<.05" is a p value with a stray accent
    r"(?![pP]['\u2019\u00b4]{1,2} ?[=<>\u2264\u2265])[A-Za-z\u0391-\u03c9]"
    r"(?P<mark>['\u2019\u00b4]{1,2})(?=\([^\W_][^()]{0,15}(?:\([^()]{0,10}\)[^()]{0,6})?\)"
    r"|[ \u00a0]?(?:[<>]=|[=<>\u2264\u2265])(?![=<>])|[ \u00a0][+\u2212-][ \u00a0][^\W_])"
)
# the ends of a strand of DNA: "5′-end", "3′ UTR", "5′ to 3′"; "6′" alone is feet or minutes
_STRAND_END = re.compile(
    r"(?<![\w.,\u00b0])(?<!\u00b0 )[2-5](?P<mark>\u2032)"
    r"(?=\s?(?:-\s?[^\W\d_]|\u2192|(?:ends?|Enden?|UTRs?|cap|Cap|overhangs?|terminus|termini"
    r"|flank\w*|splice|untranslated|exonuclease|phosphates?|hydroxyl|\u00dcberh\u00e4ng\w*|(?:to|nach"
    r"|zu)\s[2-5]\u2032)(?!\w)))"
    r"|(?<=[2-5]\u2032 to )[2-5](?P<last>\u2032)|(?<=[2-5]\u2032\u2192)[2-5](?P<after>\u2032)"
    # typed with an apostrophe (#2720), where neither feet nor a quoted number can stand
    r"|(?<![\w.,'\u2018\u201a])[35](?P<typed>['\u2019])"
    r"(?=\s?(?:-\s?[^\W\d_]|(?:ends?|Enden?|UTRs?|cap|Cap)(?!\w)))"
    r"|(?<![\w.,'])5(?P<from>['\u2019])(?= to 3['\u2019])|(?<=5['\u2019] to )3(?P<to>['\u2019])"
    r"|(?<=[ACGTUN]{3}-)[35](?P<tail>['\u2019\u2032])(?!\w)"
)
# two of them: the direction of a strand ("5'\u21923'", "5\u2032-3\u2032", "5'-to-3'") or two
# positions ("3',5'-cyclic", "the 5' and 3' ends"), which the voices skip whole (#2740)
_STRANDS = re.compile(
    r"(?<![\w.,'\u2018\u2019\u201a\u2032\u00b0])(?<!\u00b0 )(?P<first>[2-5])['\u2019\u2032]"
    r"(?P<between>(?P<towards>\s?(?:\u2192|->)\s?|[-\u2010\u2011\u2013]|-to-| nach | zu )"
    r"|, ?(?=[2-5]['\u2019\u2032]-)"
    r"|(?P<both> (?:and|und) )(?=[2-5]['\u2019\u2032]\s?-?(?:ends?|termin\w+|UTRs?|sides?|regions?"
    r"|positions?|carbons?|sites?|Enden?|Positionen)(?!\w)))"
    r"(?P<last>[2-5])['\u2019\u2032](?![\w'\"\u2019\u201d\u2032\u2033]"
    r"| ?(?:tall|high|wide|long|deep)(?!\w))"
)
_CHECKS = "\u2713\u2714\u2611"
_CROSSES = "\u2717\u2718\u2612"
# "X ∼ N(0, 1)": a capital with a round bracket is a distribution, but not under an expectation
# ("EX∼P(...)") nor before a bracket of prose ("A ∼ B (see Fig. 2)"); any other "∼" between two
# operands may mean "of the order of" or an equivalence, so it keeps its name
_TILDE_BETWEEN = re.compile(
    r"(?:(?<=[^\W\d_])|(?<=[|\u2016\u2225\u2309\u230b]))(?P<space>\s?)(?P<sign>[\u223c~])"
    # the space is the next sign's, which is read in words itself
    r"(?:(?=\s?[\u2207\u2211\u222b])"
    r"|\s?(?=(?P<drawn>[^\W\d_a-z][^\W\d_]{0,11}\s?\((?![A-Za-z]{2,}[\s.]))|[^\W\d_]"
    r"|[|\u2016\u2225]))"
)


_EXPECTATION = re.compile(r"(?<!\w)[E\U0001d53c][^\W_]{1,5}\Z")
# what a sign before the tilde is read as, on the second run: "x \u2264 ~N(0, 1)" (D-577); no
# variable, so nothing is distributed. A drawn tilde after "times" is left on the first run
_NO_VARIABLE = re.compile(
    r"(?<!\w)(?:plus|minus|equals|than|to|of|and|or|all|exists|by"
    r"|gleich|als|ungleich|von|und|oder|alle|gibt|durch"
    r"|(?P<left>approximately|times|degrees?|ungef\u00e4hr|mal|Grad))\Z"
)


# an operator between two operands, or "about" before a number alone ("(≲5 %)"); ":=" is one, but
# before a square bracket it is left to the citations step as "=" is. A sign that is read as
# words may follow: "6 \u00f7 ~2" is "6 divided by about 2" (#2860)
_AFTER_OPERATOR = (
    r"(?=[\w(\[{\u27e8|\u2016\u2225\u2308\u230a\u222b\u00ac\u2200\u2203\u2204\u2211\u220f\u2207\u2202\u221a\u221e\u22a4\u22a5\u2220\u25b3\u22c2\u22c3"
    r"\u2205+\u2212-]|[.,]\d|[~\u2248\u2264\u2265\u00d7]|[$\u00a3\u20ac\u00a5]\d)"
)
_RAISED = "\u2070\u00b9\u00b2\u00b3\u2074-\u2079"
_BETWEEN = re.compile(
    # a letter's mark, loose or combined, stands between it and the sign ("x\u00af \u00f7 2", #2860)
    r"(?:(?<=[\w)\]}\u27e9\u2032\u2033|\u2016\u2225\u2309\u230b\u22a4\u00d7])"
    r"|(?<=[^\W\d_][\u02c6\u00af\u02dc\u0302-\u0304\u0307]))\s?"
    # "5 M\u2295 of rock", "1.4 M\u2299": the signs of the Earth and the Sun (#3056, #3088)
    rf"(?!(?:(?<=[\d{_RAISED}][MRL])|(?<=[\d{_RAISED}]\s[MRL]))[\u2295\u2299])"
    r"(?!(?<=(?<!\w)[MRL])\u2299(?![\w(]))"  # "in units of M\u2299"
    r"(?!(?<=\d)[\u25e6\u2218]"
    r"|[\u25e6\u2218][CF](?!\w))(?P<sign>[\u2227\u2228\u2218\u00f7\u2272\u2273\u2243\u2245\u2295\u2297\u2299\u21a6\u27fc\u2254\u225c\u225d"
    r"\u2296\u25e6\u22c6\u22a2\u22a8\u2216\u228e\u2294\u2293\u22c8\u22c9\u22ca"
    r"\u227b\u227a\u2ab0\u2aaf\u227d\u227c]|:=(?!\s?\[))"
    rf"(?:(?=\s?\[)|\s?{_AFTER_OPERATOR})"
    r"|(?P<about>[\u2272\u2273\u2243\u2245])\s?(?=[+\u2212-]?[.,]?\d)"
)
_NUMBER_AHEAD = re.compile(r"[+\u2212-]?[.,]?\d")
# "¬B": glued to a letter alone; before a bracket or a word it may have nothing to
# negate, which the arrows' rule judges (#853, #1302), and so may one after "<", which stays
# before a sign. A citation between goes ("¬[1]B", "¬(Smith, 2019)B", "¬[Smith 2019]B")
_CITED = (
    r"(?:\[\d[\d\s,;.\u2013A-Za-z-]*\]|\([^()]{0,80}\d{4}[a-z]?\)"
    r"|\[[A-Z][^\[\]()]{0,80}\s\d{4}[a-z]?\])"
)
# a minus printed as an en dash, glued to its number (#2887); one between two numbers is a range.
# It stands right after a comparison sign ...
# a dash glued to a digit is a range's: ruled out first, as a long run has many (#2920)
_DASH_NUMBER = re.compile(r"(?<!\d)\u2013(?=[.,]?\d)")
_SIGN_BEFORE_DASH = re.compile(r"[=<>\u2264\u2265\u2a7d\u2a7e\u2248\u2260~][ \u00a0]?\Z")
# ... or an opening bracket, a comma inside one or a short word that a number follows, unless a
# dash after the number closes a pair round words ("\u20133 of 5\u2013")
_PLACE_BEFORE_DASH = re.compile(
    r"(?:(?<!\w)(?i:between|from|of|to|by|at|than|and|or|was|is|CI"
    r"|von|zwischen|bei|auf|um|bis|als|und|oder|war|ist|KI)[ \u00a0]?"
    r"|[(\[{]|[(\[{][^()\[\]{}]{1,60}[,;][ \u00a0]?)\Z"
)
_PAIR_OF_DASHES = re.compile(
    r"\u2013\d*(?:[.,]\d+|(?: (?:point|Komma))(?: \d)+)?(?:[ \u00a0][^\W_]+){0,3}"
    r"[ \u00a0]?[\u2013\u2014](?![ \u00a0]?[\u2212\u2013-]?[.,]?\d)"
)
# a year alone in its bracket is a life's end: "(\u20131945)"
_DEATH_YEAR = re.compile(r"\(\u2013\d{4}\)")
# a citation or a link between goes, and a second run no longer sees it; a dash glued to a bracket
# ("KI [1; 2]\u20133") is no minus
_GONE_BEFORE_DASH = re.compile(rf"[ \u00a0](?:{_CITED}|https?://\S{{1,120}})[ \u00a0]\Z")
_LOOK_DASH = 200  # characters looked through for all of that


def dash_minuses(text: str) -> list[Candidate]:
    """The en dashes that print a number's minus, each read as "minus"."""
    return [
        Candidate(*match.span(), "minus ", '"\u2013" before a number read as "minus"')
        for match in _DASH_NUMBER.finditer(text)
        if _is_minus(text, match.start())
    ]


def _is_minus(text: str, dash: int) -> bool:
    before = text[max(0, dash - _LOOK_DASH) : dash]
    while (gone := _GONE_BEFORE_DASH.search(before)) is not None:
        before = before[: gone.start()] + " "
    if _SIGN_BEFORE_DASH.search(before):
        return True
    return (
        _PLACE_BEFORE_DASH.search(before) is not None
        and _PAIR_OF_DASHES.match(text, dash) is None
        and not _DEATH_YEAR.match(text, max(0, dash - 1))
    )


# a letter with its mark in one character, which is read "I-hat" before a number too
HATTED = "".join(
    letter
    for letter in map(chr, range(0xC0, 0x1EFA))
    if letter not in "\u00f1\u00d1"
    and re.fullmatch("[A-Za-z][\u0302\u0303\u0304\u0307]", unicodedata.normalize("NFD", letter))
)
_CITES_JOINED = r"(?:\s(?:(?:and|or|und|oder)\s)?|\s?&\s?)"
_BEFORE = re.compile(
    rf"(?<!(?<![-=])[<>])(?P<sign>\u00ac)(?=\u00ac{{0,9}}(?:{_CITED}(?:{_CITES_JOINED}{_CITED})*)*(?:[{HATTED}](?=\d)|[^\W\d_]"
    r"(?![^\W\u00b2\u00b3\u00b9\u2070-\u209c])))"
    # one with its index is read whole ("the sum over i of", `inline_maths`)
    r"|(?P<large>[\u2211\u220f\u22c2\u22c3\u2a01\u2a02\u22c0\u22c1\u222e])(?!_[{A-Za-z])(?![\u1d62-\u1d65\u2090-\u209c\u2c7c][\s\u208c\w(|])"
    r"(?:(?=\s?=)|\s?(?=[\w(\[{\u27e8|\u2200\u2203]))"
)
# a dot is a product between two numbers or single letters with a space on each side: "3·4" is a
# decimal in British journals, "Nature · 2020" a line of a masthead, "· · ·" an omission,
# "5 N · m" a unit and "A · B. Smith" two names
_INDEXES = "\u00b2\u00b3\u2080-\u2089\u1d62-\u1d65\u2090-\u209c\u2c7c"
_DOT = re.compile(
    r"(?:(?:(?<=\d)|(?<=(?<![^\W_])(?<!\d\s)[^\W\d_]))(?: [\u00b7\u22c5\u2219] |[\u22c5\u2219])"
    r"(?=\d|[^\W\d_](?!\w|\.\s?[^\W\d_]))"
    # an index, a norm or a value beside it (#3051)
    rf"|(?:(?<=[^\W\d_][{_INDEXES}])|(?<=[\u22a4\u1d40])"
    # ... but "\u2016 \u22c5 \u2016" is the norm itself
    r"|(?<=[^\s(,;][|\u2016\u2225]))\s?[\u22c5\u2219]\s?(?=[^\W\d_](?![^\W\d_])"
    rf"|[^\W\d_][{_INDEXES}]|[|\u2016\u2225\u2207])"
    rf"|(?<=(?<![^\W_])(?<!\d\s)[^\W\d_])\s?[\u22c5\u2219]\s?(?=[^\W\d_][{_INDEXES}\u1d40\u22a4]"
    rf"|[|\u2016\u2225\u2207]))"
)
# "x\u22a4y", "(AB)\u22a4", "A\u1d40", "(1, 2)\u1d40"
_TRANSPOSED = re.compile(r"(?<=[^\W_])[\u22a4\u1d40]|(?<=[)\]])[\u22a4\u1d40]")


def marked_symbols(language: str) -> str:
    """A pattern of a number and a symbol with the mark over it said ("5 m-hat")."""
    words = "|".join(sorted({*(OVER_DE if language == "de" else OVER_EN).values()}))
    return rf"(?<![\d.,])\d+(?:[.,]\d+)*[ \u00a0\u2009\u202f\u2007\n]?[^\W\d_]-(?:{words})(?!\w)"


# A mark over a symbol tells an estimate or a mean from the value itself (#2709): over a single
# letter ("θ̂", "P̂n", "ŷ"), or loose beside a short symbol, as a PDF gives it ("ρˆ", "ˆg0",
# "y¯(x)"). A word's accent has more letters around it ("rôle", "Muˆller") or stands on the vowel
# that ends a short one ("ko¯", the rule of Go). A loose mark between two symbols may belong to
# either ("x˜ y"), and one after a quantity or a power is no symbol's ("5 °Cˆ", "R²ˆ")
_LOOSE = {"\u02c6": "\u0302", "\u00af": "\u0304", "\u02dc": "\u0303"}
_SYMBOL = r"[^\W\d_\u00b2\u00b3\u00b9\u2070-\u209c]"
_OVER = re.compile(
    r"(?<![^\W\d_\u00b2\u00b3\u00b9\u2070-\u209c])"  # "x\u00b2x\u0302" (#3098)
    rf"{_SYMBOL}(?P<over>[\u0302\u0303\u0304\u0305\u0307\u20d7])"
    rf"(?![\u0300-\u036f]|{_SYMBOL}{{2}})"
    r"|(?<![\w\u00b0])(?<!\d\s)(?![A-Za-z][aeiou][\u02c6\u00af\u02dc])"
    rf"{_SYMBOL}{{1,2}}(?P<after>[\u02c6\u00af\u02dc])"
    r"(?![\u0300-\u036f]|[^\W\d_]|\s[^\W\d_](?![^\W\d_]))"
    # after the "x" of a product too, which is a word on a second run: "2x¯g" is "2 times bar g"
    r"|(?:(?<![\w\u0300-\u036f])(?<!\d\s(?=[\u00af\u02dc]))(?<!/(?=[\u00af\u02dc]))"
    r"|(?<=\d[xX])(?=[\u00af\u02dc]))"
    r"(?P<ahead>[\u0302\u0303\u0304\u02c6\u00af\u02dc])"
    r"(?=[\u0370-\u03ff]|[A-Za-z](?![^\W\d_]{2}))"
)
# ... or loose between a number or a slash and a symbol: "3 ¯x" is no "3 bars x", "2/¯x" no "2
# per bar". A hat there may be a power sign ("2ˆn")
_AFTER_NUMBER = re.compile(
    r"(?<=[\d/])(?:(?<=\d)[ \n])?(?P<over>[\u00af\u02dc])(?P<letter>[A-Za-z\u0391-\u03c9])"
    r"(?![\w\u0300-\u036f])"
)
# not a name's initial ("Â. Smith"), nor "ñ", which is a letter of its own
_MARKED_LETTER = re.compile(
    r"(?<![^\W\d_\u00b2\u00b3\u00b9\u2070-\u209c])(?<![\u00a8\u00af\u00b4\u00b8\u02c6\u02c7\u02d8-\u02dd])(?![\u00f1\u00d1])[^\x00-\x7f\W\d_](?![^\W\d_\u00b2\u00b3\u00b9\u2070\u2074-\u2079]|[\u0300-\u036f'\u2019])"
    # nor before a number with its "x", unit, fraction or currency, which its words would part
    # from the letter, so that a second run read those: "\u00d40X", "\u00c20K" (#2855, #2860)
    r"(?!\d+(?:[.,]\d+)*(?:[^\W\d_\u00b2\u00b3\u00b9\u2070-\u209c]"
    r"|[$\u00a3\u20ac\u00a5%\u2030\u00b0]|\sx\s?\d))"
)
_POWER_AFTER = re.compile(
    r"[\u207a\u207b]?[\u00b2\u00b3\u00b9\u2070\u2074-\u2079]+(?![\d_\u2070-\u207f])"
)


# a surname before its initial, at the end of a block: "Müller, Â."
_SURNAME_BEFORE = re.compile(r"[^\W\d_a-z][^\W\d_]+,? \Z")


def _is_initial(plain: str, start: int, end: int, language: str) -> bool:
    """True for a capital whose full stop is a name's initial ("Â. Müller") and not the end of a
    sentence ("We take Ĥ.", "We use Ŷ. Then ...", #2733)."""
    if plain[end : end + 1] != ".":
        return False
    if not plain[end + 1 :].strip():
        return _SURNAME_BEFORE.search(plain, max(0, start - 40), start) is not None
    return not opens_sentence(plain, end + 1, language)


# a letter of a language, no symbol with a hat: "Mhd. \u00e2", "the long vowel \u014d" (#3094)
_A_SOUND_BEFORE = re.compile(
    r"(?:(?<!\w)(?:[AaMmNnFf]hd|[Ll]at|[Gg]erm|[Ii]dg|[Gg]ot|[Ss]kr|[Ss]kt|[Ff]rz|[Rr]um|[Pp]ort)\."
    r"|(?:[Hh]ochdeutsch|(?<!\w)(?:Lateinisch|lateinisch|Germanisch|germanisch|Latin|Romanian|Sanskrit"
    r"|[Vv]okals?|[Ll]auts?|[Bb]uchstaben?|[Ll]ange[ns]?|[Kk]urze[ns]?|[Ll]etters?|[Vv]owels?|[Ss]ounds?"
    r"|[Ll]ong|[Ss]hort))(?!\w))\s\Z"
)


def _marks_over(plain: str, said: SilentMarks) -> Iterator[tuple[int, int, str]]:
    """The marks over a symbol, each with the words that replace it. A raised number after
    one goes with it: no other rule sees a power of a word ("\u03a3\u0302\u207b\u00b9")."""

    def after(at: int, words: str) -> tuple[int, str]:
        power = _POWER_AFTER.match(plain, at)
        if power:
            raised = power.group()
            read = said.powers.get(raised) or f"{said.powers['^']} {exponent_words(raised)}"
            apart = " " if plain[power.end() : power.end() + 1].isalpha() else ""
            return power.end(), f"{words} {read}{apart}"
        return at, f"{words} " if plain[at : at + 1].isalnum() else words

    for m in _OVER.finditer(plain):
        kind = m.lastgroup or "over"
        word = said.over[_LOOSE.get(m[kind], m[kind])]
        if kind == "ahead":
            yield *m.span(kind), f"{word} "
        else:
            yield m.start(kind), *after(m.end(kind), f"-{word}")
    for m in _AFTER_NUMBER.finditer(plain):
        yield m.start("over"), *after(m.end(), f"{m['letter']}-{said.over[_LOOSE[m['over']]]}")
    for m in _MARKED_LETTER.finditer(plain):
        letter, *marks = unicodedata.normalize("NFD", m.group())
        initial = letter.isupper() and _is_initial(plain, *m.span(), said.language)
        if _A_SOUND_BEFORE.search(plain, max(0, m.start() - 24), m.start()):
            continue
        if letter.isascii() and len(marks) == 1 and marks[0] in said.over and not initial:
            yield m.start(), *after(m.end(), f"{letter}-{said.over[marks[0]]}")


# "ℏ", which `fold` makes "ħ": alone or beside a symbol ("eℏ", "ℏω"), not in a Maltese word
_H_BAR = re.compile(r"(?<![^\W\d_]{2})\u0127(?![^\W\d_]{2})")


def is_typed_prime(text: str, at: int) -> bool:
    """True for the character at `at` that is a prime typed as an apostrophe or an acute, which
    is read, so the acute there is no stray accent (#1330)."""
    for start in (at - 1, at - 2):
        match = _TYPED_PRIME.match(text, start) if start >= 0 else None
        if match and match.start(match.lastgroup or "mark") <= at < match.end():
            return True
    return False


# "Let X ~ N(0, 1)", "Set x := 5", "Sei x := 5": no "is" after the verb (#3109)
_NO_WORD = (
    r"(?![a-z]{3,}(?!\w)|(?:us|be|is|of|to|so|we|it|if|or|as|at|by|in|on|no)(?!\w))"
    r"[^\s.;:=<>~\u2254\u225c\u225d]{1,24}"
)
_NAMED = rf"(?:{_NO_WORD}\s){{0,4}}{_NO_WORD}"
_ORDERED = re.compile(
    # "the set A = {1, 2}" is a thing
    r"\b(?P<verb>[Ll]et|Set|(?:[Ww]e|[Tt]hen|and|also|can)\sset|[Dd]efine|[Ss]ei(?:en)?|[Ss]etzen?|[Dd]efiniere)\s"
    # "Let x := 3 and y := 4"
    rf"(?:{_NAMED}\s?(?::?=|[~\u2254\u225c\u225d<>\u2264\u2265\u2260\u2208\u2272\u2273\u2248\u2282\u2286])\s?{_NAMED}(?:,\s|,?\s(?:and|und)\s)){{0,3}}"
    rf"(?!\d)(?P<last>{_NAMED})\s?\Z"
)


# not "equals", which the other steps know as the reading of "=" on a second run
_A_RELATION = ("is ", "ist ", "less ", "greater ", "element ")
# "Let A \u2208 S be a matrix", "Let y \u2208 S denote the weights": the verb is further on
_VERB_AHEAD = re.compile(
    r"(?:[^.;]|\.(?=\d)){0,80}?(?:(?<!\bmay)(?<!\bcan)(?<!\bmust)(?<!\bwill)(?<!\bto)(?<!\bshould)"
    r"(?<!\bcould)(?<!\bwould)(?<!\bmight)\sbe"
    r"|\s(?:denote|represent|stand|satisfy|index|indicate|describe|have|contain|minimi[sz]e|maximi[sz]e"
    r"|parametri[sz]e|parameteri[sz]e|correspond|consist))(?!\w)"
)


def _in_a_bracket(text: str) -> bool:
    """True if a bracket opened in `text` is still open at its end."""
    return any(text.count(a) > text.count(b) for a, b in ("()", "[]", "{}"))


def in_an_order(plain: str, start: int, words: str, language: str) -> str:
    """The words of a sign at `start` as they stand after "Let", "Set" and "Sei"."""
    if not words.startswith(_A_RELATION):
        return words
    order = _ORDERED.search(plain, max(0, start - 120), start)
    if order is None:
        return words
    verb, defined = order["verb"].lower(), words.endswith(("defined as", "definiert als"))
    if language == "de":
        if verb in ("sei", "seien"):
            return words.removeprefix("ist ")
        return "gleich" if defined and verb.startswith("setze") else words
    if verb == "let":
        if _in_a_bracket(plain[order.start() : start]):
            return words
        if _VERB_AHEAD.match(plain, start):
            return words.removeprefix("is ")
        if words.startswith("element "):
            several = "," in plain[order.start("last") : start]
            return "be elements of" if several else "be an element of"
        return "be " + words.removeprefix("is ")
    if verb.endswith("set") and defined:
        return "equal to"
    return "as" if defined and verb == "define" else words


def silent_marks(plain: str, said: SilentMarks) -> list[Candidate]:
    """The marks both voices skip read as words (#2701): the prime of a symbol and of a strand's
    end, a check mark and a cross, and "\u223c" between two operands."""
    found = []

    def add(start: int, end: int, words: str, operator: bool = False) -> None:
        reason = f'"{plain[start:end].strip()}" read as "{words}"'
        if operator:
            # no space goes before a comma but one that starts a number: "p≲,05" (#2656)
            apart = " " if re.match(r",\d", plain[end : end + 2]) else ""
            found.append(Candidate(start, end, padded(plain, start, end, words) + apart, reason))
            return
        lead = " " if re.match(r"[^\s(\[{]", plain[max(0, start - 1) : start]) else ""
        trail = (
            " "
            if re.match(r"[\w(\[{|\u2016\u2225\u2207\u2211\u222b]", plain[end : end + 1])
            else ""
        )
        found.append(Candidate(start, end, f"{lead}{words}{trail}", reason))

    for m in _PRIME.finditer(plain):
        symbol = m["symbol"]
        if len(symbol) > 2 and symbol.islower() and symbol.isascii():
            continue
        add(*m.span("mark"), said.prime if m["mark"] == "\u2032" else said.double_prime)
    for m in _TYPED_PRIME.finditer(plain):
        mark = m.lastgroup or "mark"
        add(*m.span(mark), said.prime if len(m[mark]) == 1 else said.double_prime)
    pairs = [m for m in _STRANDS.finditer(plain) if m["first"] != m["last"]]
    for m in pairs:
        between = f" {said.towards} " if m["towards"] else m["both"] or ", "
        words = f"{m['first']} {said.prime}{between}{m['last']} {said.prime}"
        found.append(Candidate(*m.span(), words, f'"{m.group()}" read as "{words}"'))
    for m in _STRAND_END.finditer(plain):
        start, end = m.span(m.lastgroup or "mark")
        if not any(pair.start() <= start < pair.end() for pair in pairs):
            add(start, end, said.prime)
    for m in re.finditer(f"[{_CHECKS}{_CROSSES}]", plain):
        add(*m.span(), said.check if m.group() in _CHECKS else said.cross)
    for m in _TILDE_BETWEEN.finditer(plain):
        sign_said = _NO_VARIABLE.search(plain, max(0, m.start() - 16), m.start())
        if sign_said and sign_said["left"]:
            continue
        drawn = m["drawn"] and not sign_said
        if m["sign"] == "~" and not (drawn and m["space"]):
            continue
        expected = _EXPECTATION.search(plain, max(0, m.start() - 8), m.start())
        words = said.distributed if drawn and not expected else said.tilde
        add(*m.span(), in_an_order(plain, m.start(), words, said.language))
    for m in _BETWEEN.finditer(plain):
        sign = m["sign"] or m["about"]
        if sign == "\u2245" and _NUMBER_AHEAD.match(plain, m.end()):
            sign = "\u2243"  # "x ≅ 3" is no congruence
        words = in_an_order(plain, m.start(), said.between[sign], said.language)
        add(*m.span(), words, operator=True)
    for m in _BEFORE.finditer(plain):
        words = said.before[m["sign"] or m["large"]]
        if m["large"] and plain[: m.start()].endswith(f"{words} "):
            words = "von" if said.language == "de" else "of"  # "the sum \u2211 x" names it already
        add(*m.span(), words, operator=True)
    for m in _DOT.finditer(plain):
        add(*m.span(), said.times, operator=True)
    for m in _H_BAR.finditer(plain):
        lead = " " if plain[max(0, m.start() - 1) : m.start()].isalnum() else ""
        trail = " " if re.match(r"[\w(\[{]", plain[m.end() : m.end() + 1]) else ""
        words = f"{lead}{said.h_bar}{trail}"
        found.append(Candidate(*m.span(), words, f'"\u210f" read as "{said.h_bar}"'))
    for start, end, words in _marks_over(plain, said):
        reason = f'"{plain[start:end]}" read as "{words.strip(" -")}"'
        found.append(Candidate(start, end, words, reason))
    for m in _TRANSPOSED.finditer(plain):
        add(*m.span(), said.transposed)
    return found


_EMPTY_SET = re.compile(
    r"\u2205(?!(?<!\w\u2205)[ \u00a0]?\d+(?:[.,]\d+)?[ \u00a0]?"
    r"(?:mm|cm|m|nm|[\u00b5\u03bc]m|km|in)(?!\w))"
)


def empty_sets(plain: str, words: str) -> list[Candidate]:
    """Each "\u2205" read as `words`: it is a thing, not a relation, so it needs nothing beside it
    (#2698). A sign beside it brings its own space. Before a length it is a diameter, which the
    numbers step reads (#2776)."""
    found = []
    for m in _EMPTY_SET.finditer(plain):
        lead = " " if plain[max(0, m.start() - 1) : m.start()].isalnum() else ""
        trail = " " if plain[m.end() : m.end() + 1].isalnum() else ""
        reason = f'"{m.group()}" read as "{words}"'
        found.append(Candidate(m.start(), m.end(), f"{lead}{words}{trail}", reason))
    return found


def odds_ratios(plain: str, words: str) -> list[Candidate]:
    """Each "OR" before an operator read as `words`; elsewhere it is the word "or"."""
    return [
        Candidate(m.start(), m.end(), words, f'"OR" read as "{words}"')
        for m in _ODDS_RATIO.finditer(plain)
    ]


# --- English ratios (N7, D-186) ----------------------------------------------------------
# the numbers step reads the colon "to", and the units step reads a unit after the number
# behind it, as a second run reads it after "3 to 4" (#565): one rule for both
UNSIGNED = r"\d+(?:\.\d+)?"
# the grouped number of a scale or dilution, after "1:" only: "1:10,000" (#2694)
SCALE = r"\d{1,3}(?:,\d{3})+"
# a ratio not after a hyphen: "10-23:3" is a hyphenated pair, left as printed; before or after
# a number's glued "x" only where the caller says the units step reads it (`x_read`). A
# braced or bracketed exponent's closing bracket counts as such a number, as `_AFTER_X` in
# `numbers.py` treats it: the x after "10^{-3}" is read when this step reads it (#1906, #2560)
_RATIO = re.compile(
    r"(?:(?<![\w.:/,-])(?<!-\n)"
    r"|(?<=[\d" + SUPERSCRIPTS + r"})][xX])|(?<=[\d" + SUPERSCRIPTS + r"})] [xX]))"
    r"(?P<a>" + UNSIGNED + r"):(?P<b>(?<=(?<!\d)1:)" + SCALE + "|" + UNSIGNED + r")"
    # not before another ":", but before a ":=", which is read as words ("2:1:=q", #2860)
    r"(?:(?![\w/^]|:(?!=)|[.,]\d)|(?P<x>(?=[xX])))"
)
_TIME_BEFORE = re.compile(
    r"(?i:\b(?:at|from|until|till|by|before|after|around|between|and|to)\s+)\Z"
    # "dep. FRA 10:15" and, as a second run sees it, "departing FRA 10:15" (#3059)
    r"|\b(?i:dep\.|arr\.|depart(?:s|ing|ure)|arriv(?:es|ing|al)):?\s(?:[A-Z]{3}\s)?\Z"
    # "HW 06:12", and "high water 06:12" on a second run (#3107)
    r"|\b(?:HW|LW|[Hh]igh\s(?:water|tide)|[Ll]ow\s(?:water|tide)|[Ss]un(?:rise|set)):?\s\Z"
)
_TIME_AFTER = re.compile(
    r"\s*(?:[ap]\.?m\b\.?|h\b|hrs?\b|hours?\b|o'clock|(?:UTC|GMT|CES?T|E[SD]T|P[SD]T)\b)",
    re.IGNORECASE,
)
# the start of a range of clock times: "9:15\u201317:30" (#2694)
_TIME_RANGE_BEFORE = re.compile(r"(?<![\w.:,/-])(?:[01]?\d|2[0-4]):[0-5]\d\s*[\u2013\u2014]\s*\Z")
# a range after "8:64" makes it a volume and its pages; "to" is how the numbers step reads
# that range
_RANGE_AFTER = re.compile(r"\s*(?:[\u2013\u2012\u2014-]|--|\s+to\s)\s*\d")
# ... but "1:1,000\u20131:5,000" is a range of scales, both read
_SCALE_RANGE_AFTER = re.compile(r"\s*[\u2013\u2014]\s*1:(?:\d{3}|\d{1,3},\d{3})")


# a duration, "23:45 min": no ratio (#2810)
_DURATION_AFTER = {
    "en": re.compile(r"(?<=:[0-5]\d)\s*(?:mins?|minutes?|hours?)\b"),
    "de": re.compile(r"(?<=:[0-5]\d)\s*(?:min|Min|Minuten|Std|Stunden|h)\b"),
}
# "from 3:1 to 2:1": two ratios, no volume and its pages, and no clock times (#2810)
_FROM_BEFORE = re.compile(r"\b[Ff]rom\s+\Z")
_TO_A_RATIO = re.compile(
    r"\s*(?:[\u2013\u2012\u2014-]|\s+to\s)\s*\d+(?:\.\d+)?:(?![0-5]\d(?!\d))\d+(?![\w:/^]|[.,]\d)"
)


def is_duration(text: str, end: int, language: str) -> bool:
    """True if the colon pair that ends at `end` is minutes or hours, "23:45 min"."""
    return _DURATION_AFTER[language].match(text, end) is not None


def ratios(text: str, x_read: Callable[[str, int], bool] | None = None) -> list[Candidate]:
    """Each English ratio's colon read as " to " ("3:1" as "3 to 1").

    A ratio glued before an "x" is read only if `x_read(text, end)` says the units step reads
    that x "times": a second run finds "3:1 times 2" and reads the ratio there (#1850). So is
    one glued after a number's x, `end` then where that number ends: "1x2:1" is "1 times 2:1"
    on a second run (#1875). The units step, which the numbers step's `x_read` asks, passes
    its own look at the x; without `x_read` no such ratio is read."""
    found = []
    for match in _RATIO.finditer(text):
        if match["x"] is not None and (x_read is None or not x_read(text, match.end())):
            continue  # "3:0x2": the units step leaves the x as printed, so is the ratio
        number_end = _number_before_x(text, match.start())
        if number_end is not None and (x_read is None or not x_read(text, number_end)):
            continue  # "0x2:1": likewise
        scales = match["a"] == "1" and _SCALE_RANGE_AFTER.match(text, match.end())
        to_a_ratio = _TO_A_RATIO.match(text, match.end()) and _FROM_BEFORE.search(
            text_before(text, match.start())
        )
        if _RANGE_AFTER.match(text, match.end()) and not scales and not to_a_ratio:
            continue  # "8:64–77": a volume and its pages
        if (
            _is_time(text, match)
            or is_duration(text, match.end(), "en")
            or standard_year(text, match)
        ):
            continue
        start = match.start() + len(match["a"])
        words = f"{match['a']} to {match['b']}"
        found.append(
            Candidate(start, start + 1, " to ", f'ratio "{match.group()}" read as "{words}"')
        )
    return found


# "ISO 9001:2015", "DIN EN ISO 13485:2016", "ISO/IEC 27001:2022": a standard's number and its
# year, which are no ratio (#2658)
_STANDARD_BODY = r"(?:ISO|IEC|DIN|EN|IEEE|ASTM|ANSI|BS|NF|VDE|ÖNORM)"
_STANDARD_BEFORE = re.compile(
    rf"(?<![\w-]){_STANDARD_BODY}(?:[ /-]{_STANDARD_BODY})*[ \n](?:(?:Std\.?|[Ss]tandard)[ \n])?\Z"
)
_STANDARD_NUMBER = re.compile(
    rf"(?<![\w-]){_STANDARD_BODY}(?:[ /-]{_STANDARD_BODY})*[ \n]{UNSIGNED}:\Z"
)
_STANDARD_YEAR = re.compile(r"(?:19|20)\d\d")


def standard_year(text: str, match: re.Match[str]) -> bool:
    """True if the ratio or the hyphen range matched is a standard's number and its year."""
    return bool(
        _STANDARD_YEAR.fullmatch(match["b"])
        and _STANDARD_BEFORE.search(text_before(text, match.start()))
    )


# words that number things beside the units step's own labels, and those of its labels that
# take a fraction ("the number 1/2", "in 1/2 of the cases", "Satz 1/2" is one)
_MORE_LABELS = {
    "en": frozenset({"grade", "grades", "class", "category", "categories", "day", "days", "week"})
    | {"weeks", "windows", "macos", "ios", "android", "question", "questions", "volume", "vol."}
    | {"issue", "vols.", "january", "february", "march", "april", "june", "july"}
    | {"august", "september", "october", "november", "december"},
    "de": frozenset({"grad", "grade", "kategorie", "kategorien", "tag", "tage", "woche"})
    | {"wochen", "windows", "macos", "ios", "android", "stadium", "stadien", "note", "ausgabe"}
    | {"punkt", "punkte", "studienphase"},
}
_NO_SLASH_LABELS = frozenset({"number", "numbers", "set", "sets", "case", "cases", "fall"})
_LABEL_BEFORE_SLASH = re.compile(r"(?<![\w-])(?P<word>[^\W\d_]+\.?)[ \n]\Z")


def slash_labels(text: str, start: int, language: str) -> bool:
    """True if the two numbers with a slash at `start` stand after a word that numbers things:
    "grade 3/4 toxicity", "Windows 10/11", "Phase 2/3" (#2663)."""
    word = _LABEL_BEFORE_SLASH.search(text_before(text, start))
    if word is None:
        return False
    label, listed = word["word"].lower(), units(language)
    known = _MORE_LABELS[language] | (listed.labels if listed else frozenset())
    return label in known and label not in _NO_SLASH_LABELS


def after_standard(before: str) -> bool:
    """True if `before` ends in a standard's number and the colon before its year."""
    return _STANDARD_NUMBER.search(before) is not None


def _number_before_x(text: str, start: int) -> int | None:
    """Where the number ends whose "x" stands right before the ratio at `start` ("1x" or
    "1 x" before "2:1"), or None if no x does."""
    if text[start - 1 : start] not in ("x", "X"):
        return None
    return start - 2 if text[start - 2 : start - 1] == " " else start - 1


def _is_time(text: str, match: re.Match[str]) -> bool:
    listed = clock_lists(text, "en").get(match.start("a"))
    if listed is not None:
        return listed
    hours, minutes = match["a"], match["b"]
    if not (hours.isdigit() and minutes.isdigit() and len(minutes) == 2):
        return False
    if int(hours) > 24 or int(minutes) > 59:
        return False
    if minutes.startswith("0"):
        return True  # "14:00", "8:05": no ratio is printed so
    return bool(
        _TIME_BEFORE.search(text_before(text, match.start()))
        or _TIME_RANGE_BEFORE.search(text_before(text, match.start()))
        or _TIME_AFTER.match(text, match.end())
    )
