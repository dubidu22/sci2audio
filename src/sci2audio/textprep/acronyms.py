"""A term the paper defines, introduced and then said in full (#346, #1701, #1702, D-573).

A paper that writes "Multi-Layer Perceptron (MLP)" or "MLP (Multi-Layer Perceptron)" defines a
term. The voice reads the bracket with a bridge ("Multi-Layer Perceptron, abbreviated as
MLP,", "MLP, short for Multi-Layer Perceptron,"; German ", kurz TLS," and "TLS, kurz für
Transport-Layer-Security,") and says each use in full, before the definition too, while the
text shown stays as printed. A term the paper does not define is read as printed: no list of
meanings is shipped (D-573).

A definition stands inside one block (spec of #346, decisions 4 to 8):

- the bracket's first item is the short form, alone or with a plural "s" ("(MLPs)"), or the
  long form; it may go on after that item with ";" or "," ("(RNNGs; Dyer et al., 2016)", the
  ruling of 4 Dec 2026 on #1701), and what follows is the citations step's;
- the short form is 2 to 10 letters with at least two capitals;
- each of its letters, in order, is the first letter of a word of the long form. The parts of
  a hyphenated word are words, and a part after a hyphen may give no letter ("pre-trained
  language models (PLMs)", a word split at a line end); so may a small word ("of", "and",
  "for", "the", "in", "on"; German "der", "des", "für", "und", "von" and, for an English
  name, all of the English ones but "in"). Before the bracket the long form starts at the
  start of the word that gives the first letter and is the shortest that fits; inside it, it
  is the whole first item.
- before the bracket the long form may be printed as a list of three items or more, parted by
  commas and maybe "and" or "or" ("und", "oder") before its last item ("Western, Educated,
  Industrialized, Rich, and Democratic (WEIRD)", the ruling of 4 Dec 2026 on #1747): the list
  word gives no letter, every other word gives one, and a part after a hyphen one or none.

Anything looser defines nothing and is read as printed: letters from inside a word, in German
too ("Strafgesetzbuch (StGB)"), digits ("T5A"), a bracket that goes on with words ("(VP
ellipsis)"). A wrong definition would be heard through a whole paper, which is why the match
is strict. So a definition in inline code or the reference list defines nothing, and a short
form defined twice with different long forms gets both bridges and no use said in full.

A loose definition (#1707) is still read as printed, and reported as a doubt over its long form
and bracket: its short form's letters come in order from the long form, some from inside a word
("Strafgesetzbuch (StGB)", "eXtensible Markup Language (XML)"), a hyphen joins two letter
groups of its short form and gives no letter ("LeGo-BiO (Lower-level Agnostic Bilevel
Optimization)", #1974), or its bracket holds the short form and more words ("Support Vector
Machine (SVM classifier)"). Chosen a definition, it gets its bridge there and nothing else: no
use is said in full from it, as for a short form defined twice, so every option's edits stay
inside the doubt's span. A short form the paper defines strictly raises no such doubt: its
uses, inside the loose bracket too, are said in full.

A use is the short form as a word of its own: glued to no letter, digit, slash or full stop
inside a name. In English it may carry a plural "s" (said on the long form's head noun,
"regions of interest"), a possessive or a hyphen before a small word ("MLP-based" is
"Multi-Layer Perceptron based"), and "a" or "an" before it is chosen again for the long form,
the edit covering the article. A term defined in the plural is said in the singular only
where taking the ending off gives back the printed plural. In German a use is said in full
only where no ending can change: a long form of one word, defined in the singular, the bare
short form, and no genitive article or preposition before it. Wherever a rule cannot be sure
(an irregular plural, an article the first letters do not decide), the use is read as
printed. The long form is said as the other inline steps read it at the definition
(`readings.read_in_place`), in its printed case, so a second run finds the words the first
run wrote and no bracket: it proposes nothing (D-577). A maths letter in it is said as the
characters step reads it where the use stands, so a letter slanted after its number at the
definition is plain at a use after no number (#1772) and slanted at a use right after one
(#1785). A plain letter that is the long form's first word, no unit at the definition, is
written slanted at a use right after a number or after "per", where a second run would read
it plain as a unit (#1795). Only a capital the long form has from
the start of its sentence is said small inside a sentence, and a use that starts a sentence
is said with a capital, so the cutter still finds the sentence there.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace
from functools import cache

from sci2audio.core import Document, Edit, EditKind, Span
from sci2audio.textprep.characters import maths_letters_plain
from sci2audio.textprep.doubts import Doubt, Findings, Option, doubt_id
from sci2audio.textprep.notation import italic
from sci2audio.textprep.personal import Abbreviation
from sci2audio.textprep.readings import (
    BlockView,
    Reading,
    inline_code_in,
    read_in_place,
    second_run,
)
from sci2audio.textprep.references import listed_blocks
from sci2audio.textprep.steps import Category, Stage, StepContext, TextStep
from sci2audio.textprep.utterances import sentence_starts
from sci2audio.textprep.wordlists import acronym_list

# words a long form may hold that give the short form no letter, by language
SMALL_WORDS = {
    "en": frozenset({"of", "and", "for", "the", "in", "on"}),
    # and those of the English names a German text defines, "Intergovernmental Panel on Climate
    # Change (IPCC)" (#2853); not "in", which is German too
    "de": frozenset({"der", "des", "für", "und", "von", "of", "and", "for", "the", "on"}),
}
# words that may stand before the last item of a long form printed as a list, giving no letter
LIST_WORDS = {
    "en": frozenset({"and", "or"}),
    "de": frozenset({"und", "oder"}),
}

_LETTER = r"[^\W\d_]"
# a bracket that starts with letters only, right after a word, with at most one space or line
# break, and closes after them or goes on with ";" or ","
_BRACKET = re.compile(rf"(?<={_LETTER})([ \u00a0\n]?)\(({_LETTER}{{2,11}})(?=[);,])")
# a short form standing as a word of its own before a bracket that starts with a letter
_SHORT_FIRST = re.compile(
    rf"(?<![\w\-\u2010/\\@.'\u2019])({_LETTER}{{2,11}})([ \u00a0\n]?)\((?={_LETTER})"
)
_REST = 400  # characters after the short form in which a bracket that goes on must close
# what a long form is made of: words, the white space between them, and hyphens (one at a
# line end with its line break); any other character ends it
_TOKEN = re.compile(
    rf"(?P<word>{_LETTER}+)|(?P<gap>[ \u00a0\n]+)|(?P<hyphen>[-\u2010]\n?)|(?P<other>.)",
    re.DOTALL,
)
# what a bridge says in place of the bracket's opening, by language (spec decision 9): after
# a long form, and after a short form, where it opens the long form
BRIDGES = {"en": ", abbreviated as {short}", "de": ", kurz {short}"}
SHORT_FIRST_BRIDGES = {"en": ", short for ", "de": ", kurz für "}
# after these no closing comma is said, so no ",." is heard
_NO_COMMA_BEFORE = frozenset(".,;:!?)]}\u2013\u2014")
# a bare use stands glued to no letter, digit, hyphen, slash, at sign or apostrophe, and to no
# full stop inside a name ("MLP.py")
_GLUED = r"\w/\\@\-\u2010\u2011\u2013'\u2019"
_ARTICLE_BEFORE = re.compile(r"(?<![^\W\d_])([Aa]n?)[ \u00a0\n]+\Z")
_APOSTROPHES = "'\u2019"
_HYPHENS = "-\u2010"
# English: the word before these is a long form's head noun ("regions of interest")
_AFTER_THE_HEAD = frozenset({"of", "for", "in"})
# English head nouns whose plural a rule cannot be sure of ("analyses", "corpora", "spectra",
# "matrices", "criteria", "women", "leaves", "potatoes", "epochs"), or that may have none
# ("processing")
_PLURAL_UNSURE = (
    "is", "us", "um", "ix", "ex", "a", "o", "f", "fe", "man", "ing", "rion", "enon", "och",
    "mach", "z",
)  # fmt: skip
# English plurals whose singular may or may not end in "e" ("policies"/"movies",
# "analyses"/"databases", "indexes"/"axes", "approaches"/"caches"), or in "f" ("leaves")
_SINGULAR_UNSURE = ("ss", "ies", "ses", "xes", "zes", "ches", "shes", "ves", "us", "is")
# English words after "a"/"an" whose sound the first letters do not tell
_ARTICLE_UNSURE = ("hour", "honest", "honor", "honour", "heir", "herb", "eu", "ewe")
# German: before these a masculine or neuter noun takes a genitive ending ("des
# Domain-Name-Systems"); the determiners in "-es" may be nominative too, read as printed alike
_GENITIVE_BEFORE = frozenset({
    "des", "eines", "dieses", "jenes", "jedes", "keines", "meines", "deines", "seines",
    "ihres", "unseres", "eures", "welches", "manches", "wegen", "trotz", "während",
    "aufgrund", "anhand", "mittels", "infolge", "innerhalb", "außerhalb", "oberhalb",
    "unterhalb", "bezüglich", "hinsichtlich", "zugunsten", "seitens", "statt", "anstatt",
    "angesichts", "anlässlich", "mangels", "kraft", "laut", "gemäß", "abzüglich",
    "zuzüglich", "einschließlich", "ausschließlich", "inklusive", "exklusive", "jenseits",
    "diesseits", "unweit",
})  # fmt: skip
# German: a small word ending like a declined adjective, which may stand between a genitive
# article and its noun ("des alten DNS")
_DECLINED = re.compile(r"[a-zäöüß]+(?:e|en|em|er|es)")
_SHORT_LENGTH = range(2, 11)
# a listed short form as a word of its own: glued to no letter, digit, slash or at sign, and
# to no full stop inside a name after it ("BERT.py"), maybe with a plural "s"; a hyphen, an
# apostrophe or a full stop may stand before it (a removed citation may leave "e.g.BERT")
_ALONE_BEFORE = r"\w/\\@"
_ALONE_AFTER = r"(?![\w/\\@]|\.\w)"
_WINDOW = 400  # characters before a bracket in which its long form is looked for
# a bracket whose first item is a short form and more words ("(SVM classifier)",
# "(TLS-Protokoll)"): a loose definition at best (#1707)
_BRACKET_MORE = re.compile(
    rf"(?<={_LETTER})([ \u00a0\n]?)\(({_LETTER}{{2,11}})(?=[ \u00a0\-\u2010]{_LETTER})"
)
# a short form of two letter groups joined by one hyphen ("LeGo-BiO"), in a bracket after its
# long form or before a bracket that holds it: a loose definition at best, the hyphen giving
# no letter (#1974)
_HYPHENATED = rf"{_LETTER}+[-\u2010]{_LETTER}+"
_BRACKET_HYPHENATED = re.compile(rf"(?<={_LETTER})([ \u00a0\n]?)\(({_HYPHENATED})(?=[);,])")
_SHORT_FIRST_HYPHENATED = re.compile(
    rf"(?<![\w\-\u2010/\\@.'\u2019])({_HYPHENATED})([ \u00a0\n]?)\((?={_LETTER})"
)
# the doubt a loose definition raises (#1707), and its options: the rule's own first
DOUBT = "loose-definition"
NOT_A_DEFINITION = "a"
A_DEFINITION = "b"


@dataclass(frozen=True)
class Definition:
    """One definition in a text: the short form without a plural "s", the long form as
    printed with its white space collapsed, and where both stand. `Long Form (ABBR)` by
    default; `ABBR (Long Form)` with `short_first`."""

    short: str
    long: str
    plural: bool  # the short form is printed with a plural "s"
    start: int  # of what comes first: the long form, or the short form with `short_first`
    bracket: int  # of the white space before the bracket, or of the bracket
    inside: int  # of the bracket's first item: the short form, or the long form
    rest: int  # after the first item: of the closing bracket, or of the ";" or "," it goes on with
    end: int  # after the bracket
    short_first: bool = False
    # the long form as matched: `long` with its maths letters as the characters step reads
    # them there, as a second run finds it (#1786)
    plain: str = field(kw_only=True)

    @property
    def key(self) -> str:
        """What two definitions of one short form are compared by: the letters of the long
        form as matched, without case and a plural "s" at its end, so a word split at a line
        end ("gram-" / "mar"), a plural ("grammars"), a list printed with commas or without
        and a letter printed slanted or plain where both are read plain are the same long
        form."""
        return re.sub(r"[-\u2010\s,]+", "", self.plain).lower().removesuffix("s")

    @property
    def long_span(self) -> tuple[int, int]:
        """Where the long form is printed."""
        return (self.inside, self.rest) if self.short_first else (self.start, self.bracket)

    @property
    def short_span(self) -> tuple[int, int]:
        """Where the short form is printed, with its plural "s"."""
        return (self.start, self.bracket) if self.short_first else (self.inside, self.rest)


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
    # the letters are matched as the characters step reads them, as a second run finds them
    # (#1786): "𝑚 Mean Error (MME)" is "m Mean Error"; a letter it keeps slanted stays
    plain = maths_letters_plain(text, language.split("-", 1)[0].lower())
    found = []
    for match in _BRACKET.finditer(text):
        held = match.group(2)
        end = _closed(text, match.end())
        if end is None:
            continue
        if text.startswith(SHORT_FIRST_BRIDGES[language.split("-", 1)[0].lower()], match.end()):
            continue  # "(TLS, short for ...)": this step's own words for a bracket in it (#2838)
        words = _words_before(plain, match.start())
        listed: list[_Word | None] | None = None
        for short, plural in _short_forms(held):
            first = _fit(short, words, small)
            start = None if first is None else words[first].start
            if start is None and "," in text[max(0, match.start() - _WINDOW) : match.start()]:
                if listed is None:
                    listed = _list_before(plain, match.start())
                start = _list_start(short, listed, LIST_WORDS[language.split("-", 1)[0].lower()])
            if start is not None:
                long = " ".join(text[start : match.start()].split())
                found.append(
                    Definition(
                        short,
                        long,
                        plural,
                        start,
                        match.start(),
                        match.start(2),
                        match.end(),
                        end,
                        plain=" ".join(plain[start : match.start()].split()),
                    )
                )
                break
    for match in _SHORT_FIRST.finditer(text):
        held = match.group(1)
        inside = match.end()
        item = _words_inside(plain, inside)
        if item is None:
            continue
        words, rest = item
        end = _closed(text, rest)
        if end is None:
            continue
        for short, plural in _short_forms(held):
            if len(words) - 1 in _fits(short, words, small):
                long = " ".join(text[inside:rest].split())
                found.append(
                    Definition(
                        short,
                        long,
                        plural,
                        match.start(),
                        match.end(1),
                        inside,
                        rest,
                        end,
                        True,
                        plain=" ".join(plain[inside:rest].split()),
                    )
                )
                break
    return sorted(found, key=lambda definition: definition.start)


def defines_short_form(text: str, start: int, language: str) -> bool:
    """True if the short form at `start` is defined there by the bracket after it: "CI
    (Continuous Integration)" (#2652)."""
    return any(
        found.short_first and found.start == 0
        for found in find_definitions(text[start : start + _WINDOW], language)
    )


def find_loose_definitions(
    text: str, language: str, strict: Sequence[Definition] | None = None
) -> list[Definition]:
    """The loose definitions in `text`, in order (#1707): brackets the strict match of
    `find_definitions` (or `strict`, what it found in `text`) does not take, where the short
    form's letters come in order from the long form and some come from inside a word
    ("Strafgesetzbuch (StGB)", "eXtensible Markup Language (XML)"), or where a hyphen joins
    two letter groups of the short form ("LeGo-BiO", #1974), or where the bracket holds the
    short form and more words ("Support Vector Machine (SVM classifier)"). The step reads
    them as printed and asks whether they define their short forms."""
    language = language.split("-", 1)[0].lower()
    small = SMALL_WORDS.get(language)
    if small is None:
        return []
    if strict is None:
        strict = find_definitions(text, language)
    opened = {found.inside - 1 for found in strict}  # where each strict bracket opens
    plain = maths_letters_plain(text, language)
    found: list[Definition] = []
    # a hyphenated short form is the bracket's one short form: its first letter group alone
    # is not asked about there
    for match in _BRACKET_HYPHENATED.finditer(text):
        end = _closed(text, match.end())
        if match.start(2) - 1 not in opened and end is not None:
            found += _loose_before(text, plain, match, match.end(), end, small, more=False)
    found += _loose_after(text, plain, _SHORT_FIRST_HYPHENATED, opened, small)
    opened |= {each.inside - 1 for each in found}
    for match in _BRACKET.finditer(text):
        end = _closed(text, match.end())
        if match.start(2) - 1 not in opened and end is not None:
            found += _loose_before(text, plain, match, match.end(), end, small, more=False)
    for match in _BRACKET_MORE.finditer(text):
        item = _words_inside(plain, match.end(2))
        end = None if item is None else _closed(text, item[1])
        if match.start(2) - 1 not in opened and end is not None:
            found += _loose_before(text, plain, match, match.end(2), end, small, more=True)
    found += _loose_after(text, plain, _SHORT_FIRST, opened, small)
    kept: list[Definition] = []
    for each in sorted(found, key=lambda definition: definition.start):
        if not any(each.start < other.end and other.start < each.end for other in [*strict, *kept]):
            kept.append(each)
    return kept


def _loose_after(
    text: str, plain: str, pattern: re.Pattern[str], opened: set[int], small: frozenset[str]
) -> list[Definition]:
    """The loose definitions whose short form `pattern` finds before a bracket that holds
    their long form, of no bracket in `opened`."""
    found: list[Definition] = []
    for match in pattern.finditer(text):
        inside = match.end()
        item = None if inside - 1 in opened else _words_inside(plain, inside)
        if item is None:
            continue
        words, rest = item
        end = _closed(text, rest)
        if end is None:
            continue
        for short, plural in _short_forms(match.group(1)):
            letters = _letters(short)
            if len(words) <= _most_words(letters) and _loose(letters, words[::-1], small, plain):
                found.append(
                    Definition(
                        short,
                        " ".join(text[inside:rest].split()),
                        plural,
                        match.start(),
                        match.end(1),
                        inside,
                        rest,
                        end,
                        True,
                        plain=" ".join(plain[inside:rest].split()),
                    )
                )
                break
    return found


def _loose_before(
    text: str,
    plain: str,
    match: re.Match[str],
    rest: int,
    end: int,
    small: frozenset[str],
    *,
    more: bool,
) -> list[Definition]:
    """The loose definition whose bracket `match` opens before its long form, or none: a
    bracket that holds `more` than the short form may have a strict long form too."""
    words = _words_before(plain, match.start())
    for short, plural in _short_forms(match.group(2)):
        first = _fit(short, words, small) if more else None
        if first is None:
            first = _loose_fit(_letters(short), words, small, plain)
        if first is not None:
            start = words[first].start
            return [
                Definition(
                    short,
                    " ".join(text[start : match.start()].split()),
                    plural,
                    start,
                    match.start(),
                    match.start(2),
                    rest,
                    end,
                    plain=" ".join(plain[start : match.start()].split()),
                )
            ]
    return []


def _most_words(short: str) -> int:
    """The most words a loose long form may have (Schwartz and Hearst, 2003)."""
    return min(len(short) + 5, 2 * len(short))


def _loose_fit(short: str, words: list[_Word], small: frozenset[str], text: str) -> int | None:
    """The index in `words` (nearest first) of the word a loose long form for `short` starts
    at, the shortest one, or None."""
    for first in range(min(len(words), _most_words(short))):
        if _loose(short, words[first::-1], small, text):
            return first
    return None


def _loose(short: str, words: Sequence[_Word], small: frozenset[str], text: str) -> bool:
    """Whether `words`, in reading order, are a loose long form for `short`: its first letter
    is the first word's first letter, or a capital inside that word ("eXtensible"); each
    later letter, in order, is any letter of a later place, in any case; and every word gives
    a letter but a small word and the later part of a hyphenated word, the last word
    unless it is the rest of a word split at a line end."""
    head = words[0]
    if head.part or head.text.lower() in small:
        return False
    last = len(words) - 1

    def needs(at: int) -> bool:
        word = words[at]
        if at == last:
            return not (word.part and text[word.start - 1 : word.start] == "\n")
        return not (word.part or word.text.lower() in small)

    @cache
    def fits(letter: int, at: int, place: int, gave: bool) -> bool:
        word = words[at].text
        if letter == len(short):
            return (gave or not needs(at)) and not any(map(needs, range(at + 1, len(words))))
        if place == len(word):
            if at == last or (needs(at) and not gave):
                return False
            return fits(letter, at + 1, 0, False)
        if word[place].lower() == short[letter].lower() and fits(letter + 1, at, place + 1, True):
            return True
        return fits(letter, at, place + 1, gave)

    word = head.text
    places = [0] if word[0].lower() == short[0].lower() else []
    places += [at for at in range(1, len(word)) if word[at].isupper() and word[at] == short[0]]
    return any(fits(1, 0, place + 1, True) for place in places)


def _closed(text: str, rest: int) -> int | None:
    """Where the bracket whose first item ends at `rest` ends, or None if it never closes:
    brackets inside what follows the first item close first ("(MLP; see Smith (2019))")."""
    depth = 1
    for at in range(rest, min(len(text), rest + _REST)):
        if text[at] == "(":
            depth += 1
        elif text[at] == ")":
            depth -= 1
            if not depth:
                return at + 1
    return None


def _short_forms(held: str) -> list[tuple[str, bool]]:
    """What a bracket's letters may be: the short form, or it with a plural "s"; a hyphen in
    it counts as no letter (#1974)."""
    forms = [(held, False)]
    if held.endswith("s") and held[-2].isupper():
        forms.append((held[:-1], True))
    return [
        (short, plural)
        for short, plural in forms
        if len(_letters(short)) in _SHORT_LENGTH and sum(map(str.isupper, short)) >= 2
    ]


def _letters(short: str) -> str:
    """A short form's letters: a hyphenated one ("LeGo-BiO") without its hyphen."""
    return short.replace("-", "").replace("\u2010", "")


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


def _list_before(text: str, end: int) -> list[_Word | None]:
    """The words that run up to `end` with white space, hyphens, and a comma glued to the
    word before it and followed by white space between them, the nearest first; None stands
    for each comma."""
    begin = max(0, end - _WINDOW)
    tokens = list(_TOKEN.finditer(text, begin, end))
    if begin and tokens and tokens[0].lastgroup == "word":
        tokens = tokens[1:]
    found: list[_Word | None] = []
    wanted = "word"
    for number in range(len(tokens) - 1, -1, -1):
        token = tokens[number]
        kind = token.lastgroup
        if wanted in ("word", "word or comma") and kind == "word":
            before = tokens[number - 1].lastgroup if number else None
            found.append(_Word(token.group(), token.start(), part=before == "hyphen"))
            wanted = "between"
        elif wanted == "word or comma" and token.group() == ",":
            found.append(None)
            wanted = "word"
        elif wanted == "between" and kind in ("gap", "hyphen"):
            wanted = "word or comma" if kind == "gap" else "word"
        else:
            break
    while found and found[-1] is None:
        found.pop()
    return found


def _list_start(
    short: str, listed: Sequence[_Word | None], list_words: frozenset[str]
) -> int | None:
    """Where a long form for `short` printed as a list starts in `listed` (`_list_before`),
    the shortest one, or None. A list has three items or more, parted by commas and maybe a
    list word ("and", "or") before its last item, which gives no letter; every other word
    gives the next letter, and a part after a hyphen gives one or none (spec of #346, the
    ruling of 4 Dec 2026 on #1747). Nothing but words, white space, hyphens and commas stands
    in it, so it lies inside one sentence."""

    @cache
    def start(at: int, letter: int, parted: int, comma: bool, listing: str) -> int | None:
        # `parted` counts the commas and the list word crossed, a list word and the comma
        # before it once; `listing` is "" before the list word, "just" right after it, then
        # "past"
        if at >= len(listed):
            return None
        word = listed[at]
        if word is None:
            more = listing != "just"
            return start(at + 1, letter, parted + more, True, listing and "past")
        if not word.part and word.text.lower() in list_words:
            # only before the last item, which has a word
            if parted or listing or not at:
                return None
            return start(at + 1, letter, 1, comma, "just")
        listing = listing and "past"
        ways: list[int | None] = []
        if word.text[0].lower() == short[letter].lower():
            if letter:
                ways.append(start(at + 1, letter - 1, parted, comma, listing))
            elif not word.part and comma and parted >= 2:
                ways.append(at)
        if word.part:
            ways.append(start(at + 1, letter, parted, comma, listing))
        return min((way for way in ways if way is not None), default=None)

    first = start(0, len(short) - 1, 0, False, "")
    word = None if first is None else listed[first]
    return None if word is None else word.start


def _words_inside(text: str, begin: int) -> tuple[list[_Word], int] | None:
    """The words a bracket's first item holds from `begin`, the nearest the bracket's end
    first, and where the item ends: at the closing bracket, or at the ";" or "," it goes on
    with. None if anything but words, white space and hyphens stands before that."""
    words: list[_Word] = []
    before = None
    for token in _TOKEN.finditer(text, begin, min(len(text), begin + _WINDOW)):
        kind = token.lastgroup
        if kind == "word":
            words.append(_Word(token.group(), token.start(), part=before == "hyphen"))
        elif kind == "other":
            if token.group() in ");," and before == "word":
                return words[::-1], token.start()
            return None
        before = kind
    return None


def _fit(short: str, words: list[_Word], small: frozenset[str]) -> int | None:
    """The index in `words` (nearest first) of the word a long form for `short` starts at,
    the shortest one, or None: every letter is the first of a word, in order."""
    return min(_fits(short, words, small), default=None)


def _fits(short: str, words: list[_Word], small: frozenset[str]) -> frozenset[int]:
    """Every index in `words` (nearest first) a long form for `short` may start at."""

    @cache
    def starts(letter: int, at: int) -> frozenset[int]:
        if at >= len(words):
            return frozenset()
        word = words[at]
        found: frozenset[int] = frozenset()
        if word.text[0].lower() == short[letter].lower():
            if letter == 0:
                if not word.part:
                    found = frozenset({at})
            else:
                found = starts(letter - 1, at + 1)
        # the word nearest the bracket gives the last letter, unless it is the rest of a
        # split word ("Evalua-" / "tion (PLUE)")
        if word.part or (at and word.text.lower() in small):
            found |= starts(letter, at + 1)
        return found

    return starts(len(short) - 1, 0)


@dataclass(frozen=True)
class _Term:
    """A term said in full: its short form, and its long form as said in the singular and
    in the plural, None where no rule is sure of it."""

    short: str
    singular: str | None
    plural: str | None


def matching_entries(
    document: Document, entries: Sequence[Abbreviation]
) -> tuple[Abbreviation, ...]:
    """Only matching keys in this language may enter the job context."""
    language = document.language.split("-", 1)[0].lower()
    if not entries or language not in BRIDGES:
        return ()
    paper = _Paper.of(document, StepContext(document.language), language)
    defined = {found.short for _, found in paper.defined}
    code = inline_code_in(document)
    return tuple(
        replace(entry, meaning="", source="paper")
        if entry.short in defined and entry.source == "list"
        else entry
        for entry in entries
        if entry.language == language
        and (
            entry.short not in defined
            or entry.source != "list"
            or entry.full != "default"
            or entry.explicit_say
            or entry.say != "voice"
        )
        and any(
            not any(
                low < use.end() and use.start() < high for low, high in code.get(view.index, ())
            )
            for view in paper.views
            if entry.short in view.block.text
            for use in _alone(entry.short).finditer(view.block.text)
        )
    )


def _personal_terms(context: StepContext) -> list[_Term]:
    terms = []
    for entry in context.personal:
        if not entry.meaning:
            continue
        long = entry.meaning
        if entry.language == "de":
            terms.append(_Term(entry.short, long if len(long.split()) == 1 else None, None))
        else:
            terms.append(_Term(entry.short, long, _plural(long)))
    return terms


class AcronymStep(TextStep):
    """Read a definition's bracket with a bridge and say each use in full."""

    id = "acronyms"
    languages = ("en", "de")
    category = Category.ACRONYMS
    stage = Stage.INLINE

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        return self.examine(document, context).edits

    def examine(self, document: Document, context: StepContext) -> Findings:
        """The step's edits, and a doubt at each loose definition (#1707): the rule reads it
        as printed, and a run that chooses it a definition adds its bridge there, never a
        use said in full, so every option's edits stay inside the doubt's span."""
        language = context.language.split("-", 1)[0].lower()
        if language not in BRIDGES:
            return Findings([])
        paper = _Paper.of(document, context, language)
        firsts = _firsts(paper.defined)
        shorts = frozenset(found.short for _, found in paper.defined)
        terms = [
            _term(found, long, language)
            for (_, found), long in zip(firsts, paper.said(firsts, in_place=True), strict=True)
        ]
        own = _personal_terms(context)
        if own:
            replaced = {t.short for t in own}
            terms = [term for term in terms if term.short not in replaced]
            terms.extend(own)
        listed = acronym_list(language)
        respelled = [*listed.said, *(short for short in listed.spelled if short in shorts)]
        doubts: list[Doubt] = []
        bridged: dict[int, list[Definition]] = {}
        for view in paper.views:
            for found in paper.loose.get(view.index, ()):
                doubt = _loose_doubt(view, found, language)
                doubts.append(doubt)
                if context.chosen(doubt.id) == A_DEFINITION:
                    bridged.setdefault(view.index, []).append(found)
        edits = []
        for view in paper.views:
            text = view.block.text
            if terms or "(" in text or any(short in text for short in respelled):
                edits += view.edits(
                    lambda read, at=view.index: _found(
                        at, read, language, terms, shorts, bridged.get(at, ()), context.personal
                    )
                )
        return Findings(edits, tuple(doubts))


def _loose_doubt(view: BlockView, found: Definition, language: str) -> Doubt:
    """The doubt of a loose definition in the text `view` reads: over its long form and its
    bracket, with the reading it would have as a definition in option b's label."""
    text = view.read
    bridge, _ = _bridge(0, text, found, language)
    said = text[found.start : found.end]
    for edit in sorted(bridge, key=lambda edit: -edit.span.start):
        start, end = edit.span.start - found.start, edit.span.end - found.start
        said = said[:start] + (edit.replacement or "") + said[end:]
    span = Span(view.index, *view.printed_span(found.start, found.end))
    form = text[slice(*found.short_span)]
    bracket = text[found.inside - 1 : found.end]
    return Doubt(
        doubt_id(AcronymStep.id, DOUBT, span),
        AcronymStep.id,
        DOUBT,
        span,
        f'Does "{bracket}" define the short form "{form}"?',
        (
            Option(NOT_A_DEFINITION, "not a definition, read as printed"),
            Option(A_DEFINITION, f'a definition, read as "{" ".join(said.split())}"'),
        ),
        NOT_A_DEFINITION,
    )


_Spans = tuple[tuple[int, int], tuple[int, int], tuple[int, int]]


@dataclass(frozen=True)
class _Paper:
    """The definitions the step finds in a document, read as a second run reads them, and
    where each is printed: for the step's edits and for the glossary (#1705)."""

    document: Document
    context: StepContext
    views: list[BlockView]
    defined: list[tuple[int, Definition]]  # each definition, with its block, in text order
    # of each definition, by its block and bracket: the long form as printed, the short form
    # as printed, and the whole definition, each a (start, end) of the block's printed text
    printed: dict[tuple[int, int], _Spans]
    opening: frozenset[tuple[int, int]]  # the long forms that start a sentence
    # each block's loose definitions (#1707), of no short form the paper defines strictly
    loose: dict[int, list[Definition]]

    @classmethod
    def of(cls, document: Document, context: StepContext, language: str) -> _Paper:
        listed = listed_blocks(document, context.language)
        views = [
            view
            for view in second_run(AcronymStep.id, document, context).blocks()
            if view.index not in listed
        ]
        code = inline_code_in(document)
        defined: list[tuple[int, Definition]] = []
        printed: dict[tuple[int, int], _Spans] = {}
        opening: set[tuple[int, int]] = set()
        loose: dict[int, list[Definition]] = {}
        for view in views:
            if "(" not in view.block.text:
                continue
            starts: frozenset[int] | None = None
            strict = find_definitions(view.read, language)

            def in_code(found: Definition, view: BlockView = view) -> bool:
                start, end = view.printed_span(found.start, found.end)
                return any(low < end and start < high for low, high in code.get(view.index, ()))

            for found in find_loose_definitions(view.read, language, strict):
                if not in_code(found):
                    loose.setdefault(view.index, []).append(found)
            for found in strict:
                if in_code(found):
                    continue
                start, end = view.printed_span(found.start, found.end)
                defined.append((view.index, found))
                printed[view.index, found.bracket] = (
                    view.printed_span(*found.long_span),
                    view.printed_span(*found.short_span),
                    (start, end),
                )
                if found.short_first:
                    continue
                if starts is None:
                    starts = sentence_starts(view.read, language)
                if found.start in starts:
                    opening.add((view.index, found.bracket))
        shorts = {found.short for _, found in defined}
        loose = {
            block: kept
            for block, found in loose.items()
            if (kept := [each for each in found if each.short not in shorts])
        }
        return cls(document, context, views, defined, printed, frozenset(opening), loose)

    def long_form(self, block: int, found: Definition) -> str:
        """A definition's long form as printed in its block."""
        return self.document.blocks[block].text[slice(*self.printed[block, found.bracket][0])]

    def said(self, firsts: Sequence[tuple[int, Definition]], in_place: bool = False) -> list[str]:
        """Each definition's long form as the other inline steps read it where it is printed,
        as said inside a sentence: what a use says in full. Its maths letters are plain where
        the characters step reads them so in the long form alone; `in_place` keeps them as
        read at the definition, for each use to judge where it stands (#1785)."""
        if not firsts:
            return []
        blocks = self.document.blocks
        wanted = [(blocks[block], self.long_form(block, found)) for block, found in firsts]
        said = read_in_place(self.document, self.context, wanted, without=AcronymStep.id)
        language = self.context.language
        return [
            _inside_a_sentence(
                long if in_place else maths_letters_plain(long, language),
                (block, found.bracket) in self.opening,
            )
            for (block, found), long in zip(firsts, said, strict=True)
        ]


@dataclass(frozen=True)
class DefinedTerm:
    """A term the paper defines, as the glossary names it (#1705): one per short form and
    long form, at its first definition with that long form."""

    short: str  # without a plural "s"
    said: str  # the long form as said inside a sentence, in the number it is defined in
    printed: str  # the long form as printed at the first definition, white space collapsed
    singular: str | None  # as a use says it, where the step says it in full; else None
    plural: str | None
    first: Span | None  # the first definition: from what comes first to after the bracket
    definitions: tuple[Span, ...]  # the short form as printed in each of its definitions
    in_full: bool  # False for a short form defined with two long forms: no use is said in full


def defined_terms(document: Document, context: StepContext) -> list[DefinedTerm]:
    """The terms the paper defines, in the order of their first definitions: those the step
    says in full, with the long forms it says, and those of a short form defined with two
    long forms, which it introduces and never says in full (spec decision 7)."""
    language = context.language.split("-", 1)[0].lower()
    if language not in BRIDGES:
        return []
    paper = _Paper.of(document, context, language)
    firsts = _firsts(paper.defined)
    said = dict(zip(firsts, paper.said(firsts), strict=True))
    groups: dict[tuple[str, str], list[tuple[int, Definition]]] = {}
    for block, found in paper.defined:
        groups.setdefault((found.short, found.key), []).append((block, found))
    others = [group[0] for group in groups.values() if group[0] not in said]
    said.update(zip(others, paper.said(others), strict=True))
    out = []
    for group in groups.values():
        block, found = group[0]
        long = said[block, found]
        override = any(e.short == found.short and e.meaning for e in context.personal)
        term = _term(found, long, language) if (block, found) in firsts and not override else None
        _, _, whole = paper.printed[block, found.bracket]
        out.append(
            DefinedTerm(
                short=found.short,
                said=_listed(long, language),
                printed=" ".join(paper.long_form(block, found).split()),
                singular=None if term is None else term.singular,
                plural=None if term is None else term.plural,
                first=Span(block, *whole),
                definitions=tuple(
                    Span(at, *paper.printed[at, each.bracket][1]) for at, each in group
                ),
                in_full=term is not None,
            )
        )
    entries = {entry.short: entry for entry in context.personal}
    for own in _personal_terms(context):
        entry = entries[own.short]
        out.append(
            DefinedTerm(own.short, entry.meaning, "", own.singular, own.plural, None, (), True)
        )
    return out


def find_readings(text: str, language: str) -> list[Reading]:
    """The step's readings in `text` alone, in text order: the bridge of each definition in
    it and the uses of the terms it defines, the long form as printed. The step's edits come
    from the same rules, given the whole document's terms and each long form as the other
    steps read it."""
    return [
        Reading(edit.span.start, edit.span.end, edit.replacement or "", AcronymStep.category)
        for edit in _found(0, text, language, None)
    ]


def _firsts(defined: Sequence[tuple[int, Definition]]) -> list[tuple[int, Definition]]:
    """The first definition of each term a use is said in full for, with its block: none for
    a short form defined with two long forms (spec decision 7)."""
    keys: dict[str, set[str]] = {}
    first: dict[str, tuple[int, Definition]] = {}
    for block, found in defined:
        keys.setdefault(found.short, set()).add(found.key)
        first.setdefault(found.short, (block, found))
    return [first[short] for short in first if len(keys[short]) == 1]


def _term(found: Definition, long: str, language: str) -> _Term:
    """The term a definition makes, its long form as said, with an acronym of the list's
    [said] table in it said as a word, as it is where it is printed. German: only a long form
    of one word, defined in the singular, is said, where no ending can change (spec decision
    11)."""
    long = _listed(long, language)
    if language == "de":
        one_word = not found.plural and len(long.split()) == 1
        return _Term(found.short, long if one_word else None, None)
    if found.plural:
        return _Term(found.short, _singular(long), long)
    return _Term(found.short, long, _plural(long))


def _found(
    index: int,
    text: str,
    language: str,
    terms: Sequence[_Term] | None,
    defined: frozenset[str] | None = None,
    bridged: Sequence[Definition] = (),
    personal: Sequence[Abbreviation] = (),
) -> Iterator[Edit]:
    """The step's one finder: its edits in one block's text, in text order. `terms` gives
    each term said in full, its long form as said, and `defined` every short form the paper
    defines; None for a text that stands alone, whose own definitions say. `bridged` are the
    loose definitions chosen definitions there (#1707): each gets its bridge and nothing
    more."""
    language = language.split("-", 1)[0].lower()
    if language not in BRIDGES:
        return
    definitions = find_definitions(text, language) if "(" in text else []
    if defined is None:
        defined = frozenset(found.short for found in definitions)
    if terms is None:
        opening = sentence_starts(text, language) if definitions else frozenset()
        terms = [
            _term(found, _inside_a_sentence(found.long, opens), language)
            for _, found in _firsts([(0, found) for found in definitions])
            for opens in [not found.short_first and found.start in opening]
        ]
    edits = []
    taken: list[tuple[int, int]] = []
    for found in [*definitions, *bridged]:
        bridge, spans = _bridge(index, text, found, language)
        edits += bridge
        taken += spans
    starts: frozenset[int] | None = None
    for term in terms:
        if term.singular is None and term.plural is None:
            continue
        for use in _use(term.short).finditer(text):
            found = _form(text, use, term, language)
            if found is None:
                continue
            start, end, said, long = found
            if any(low < end and start < high for low, high in taken):
                continue
            # a letter written slanted after its number at the definition, a variable as
            # chosen there (#1772), is read where the use stands, as a second run reads it:
            # plain after no number, slanted right after one (#1785)
            said = _plain_in_place(text, start, end, said, language)
            long = maths_letters_plain(long, language)
            if start == use.start():
                if starts is None:
                    starts = sentence_starts(text, language)
                # the cutter takes a small letter after a full stop for no sentence's start
                if start in starts:
                    said = said[:1].upper() + said[1:]
            said = _slanted_in_place(text, start, end, said, language)
            source = "as the paper defines it"
            for entry in personal:
                if entry.short == term.short and entry.meaning:
                    source = "from your list" if entry.source == "list" else "for this document"
                    break
            reason = f'"{use.group()}" is said in full, {source}: "{long}"'
            edits.append(_replace(index, start, end, said, reason))
            taken.append((start, end))
    # what is still said short, as the list says it: a [said] acronym wherever it stands, a
    # [spelled] one where the paper defines it
    listed = acronym_list(language)
    choices = {entry.short: entry.say for entry in personal if entry.pronunciation}
    for short in dict.fromkeys(
        [*choices, *listed.said, *(short for short in listed.spelled if short in defined)]
    ):
        if short not in text:
            continue
        for use in _alone(short).finditer(text):
            start, end = use.span()
            if any(low < end and start < high for low, high in taken):
                continue
            if short in choices:
                if chosen := _pronounce(index, start, use.group(), language, choices[short]):
                    edits.append(chosen)
                    taken.append((start, end))
                continue
            said = _said_form(use.group(), language, defined=True) or use.group()
            edits.append(_replace(index, start, end, said, _said_reason(use.group(), said)))
            taken.append((start, end))
    yield from sorted(edits, key=lambda edit: edit.span.start)


_DECIMAL_AFTER_A_NUMBER = re.compile(r"\d\)[.,]\d")


def _bridge(
    index: int, text: str, found: Definition, language: str
) -> tuple[list[Edit], list[tuple[int, int]]]:
    """The edits that read a definition's bracket with its bridge, and the stretches of
    `text` they take."""
    following = text[found.end :].lstrip()[:1]
    comma = "" if not following or following in _NO_COMMA_BEFORE else ","
    # a word or number glued to the bracket is kept apart from it: "15)5" is no "15,5"; a
    # raised mark ("¹", "ᵃ") stays glued to what it marks (#1972)
    glued = text[found.end : found.end + 1]
    raised = unicodedata.category(glued) == "Lm" if glued else False
    if comma and (glued.isdecimal() or (glued.isalpha() and not raised)):
        comma = ", "
    # and so is a decimal glued to it after a number: "15),5" is no "15,5" (#2860)
    if _DECIMAL_AFTER_A_NUMBER.match(text, found.end - 2):
        comma = ", "
    form = text[slice(*found.short_span)]
    short = _said_form(form, language, defined=True)
    edits = []
    if found.short_first:
        said = SHORT_FIRST_BRIDGES[language]
        long = text[found.inside : found.rest]
        reason = f'the definition "{form} ({long})" is read "{short or form}{said}{long}"'
        if short is not None:
            edits.append(_replace(index, found.start, found.bracket, short, reason))
        edits.append(_replace(index, found.bracket, found.inside, said, reason))
        taken = [(found.start, found.inside), (found.end - 1, found.end)]
    else:
        said = BRIDGES[language].format(short=short or form)
        reason = f'the definition "({form})" is read "{said}"'
        taken = [(found.bracket, found.rest)]
        if found.rest == found.end - 1:
            edits.append(_replace(index, found.bracket, found.end, said + comma, reason))
            return edits, taken
        # the bracket goes on: what follows the short form stays, between commas
        edits.append(_replace(index, found.bracket, found.rest, said, reason))
    close = Span(index, found.end - 1, found.end)
    if comma:
        edits.append(Edit(close, EditKind.REPLACE, reason, AcronymStep.id, comma))
    else:
        edits.append(Edit(close, EditKind.REMOVE, reason, AcronymStep.id))
    return edits, taken


def dotted(short: str) -> str:
    """A short form said letter by letter, a dot between its letters ("W.E.I.R.D"): both
    voices spell it (measured, #1704). No dot after the last letter, so none is doubled
    before a printed full stop and none is taken for a sentence's end."""
    return ".".join(short)


def said_short(short: str, language: str, defined: bool) -> str | None:
    """How a short form without a plural "s" is said where it is said short, as the list
    says it: a [said] acronym as its word ("BERT" as "Bert"); a [spelled] one with dots, where
    the paper defines it (`defined`); None for as printed."""
    listed = acronym_list(language)
    if short in listed.said:
        return listed.said[short]
    if defined and short in listed.spelled:
        return dotted(short)
    return None


def _said_form(form: str, language: str, defined: bool) -> str | None:
    """`said_short` of a printed form that may carry a plural "s". English says an "s"
    glued to a dotted form's last letter as the letter S (measured), so it becomes "'s"
    there, which it says as the ending; German says a plural "s" after letters as the letter
    S in "PCs" too, so it stays."""
    short = _singular_short(form)
    said = said_short(short, language, defined)
    if said is None or form == short:
        return said
    dots = language.split("-", 1)[0].lower() == "en" and said == dotted(short)
    return said + ("'s" if dots else form[len(short) :])


def _said_reason(form: str, said: str) -> str:
    if said.startswith(dotted(_singular_short(form))):
        return f'"{form}" is said letter by letter, "{said}": the voice would say it as a word'
    return f'"{form}" is said "{said}", as researchers say it'


@cache
def _alone(short: str) -> re.Pattern[str]:
    """A listed short form as a word of its own, maybe with a plural "s"."""
    return re.compile(rf"(?<![{_ALONE_BEFORE}]){re.escape(short)}s?{_ALONE_AFTER}")


def _listed(text: str, language: str) -> str:
    """`text` with each [said] acronym of the list said as its word."""
    for short in acronym_list(language).said:
        if short in text:
            text = _alone(short).sub(
                lambda match: _said_form(match.group(), language, False) or match.group(), text
            )
    return text


def _pronounce(index: int, start: int, form: str, language: str, say: str) -> Edit | None:
    if say == "voice":
        return None
    short = _singular_short(form)
    if say == "letters":
        ending = "'s" if language.startswith("en") else "s"
        said = dotted(short) + (ending if form != short else "")
    else:
        said = (acronym_list(language).said.get(short) or short.capitalize()) + form[len(short) :]
    return _replace(
        index, start, start + len(form), said, f'"{form}" is pronounced "{said}" by your choice'
    )


def said_when_kept_short(
    text: str, edit: Edit, language: str, say: str | None = None
) -> Edit | None:
    """For an edit of this step that says a use in full and is kept short, read as printed:
    the edit that says its short form as the list's [said] table does ("BERT" as "Bert"),
    over the short form alone, or None where the printed form is what is said."""
    start, end = edit.span.start, edit.span.end
    printed = text[start:end]
    article = _ARTICLE_AT_START.match(printed)
    offset = start + (article.end() if article else 0)
    form = text[offset:end].rstrip(_HYPHENS)
    if say is not None:
        return _pronounce(edit.span.block, offset, form, language, say)
    said = _said_form(form, language, defined=False)
    if said is None:
        return None
    return _replace(edit.span.block, offset, offset + len(form), said, _said_reason(form, said))


def _use(short: str) -> re.Pattern[str]:
    """The short form as a word of its own, with a plural "s" or none."""
    return re.compile(rf"(?<![{_GLUED}.]){re.escape(short)}(s?)")


def _form(
    text: str, use: re.Match[str], term: _Term, language: str
) -> tuple[int, int, str, str] | None:
    """What a use says, and the span it says it over, or None where it is read as printed:
    the start (the article's where one is chosen), the end, the said words, and the long form
    in the number said."""
    plural = bool(use.group(1))
    after = text[use.end() : use.end() + 3]
    end, tail = use.end(), ""
    if after[:1] and after[:1] in _APOSTROPHES:
        # a possessive: "MLP's", "MLPs'"
        possessive = after[1:2] == "s" and not plural
        if not (possessive or plural) or re.match(r"\w", after[1 + possessive : 2 + possessive]):
            return None
        if language != "en":
            return None
    elif after[:1] and after[:1] in _HYPHENS:
        # a compound: "MLP-based" is "Multi-Layer Perceptron based"
        if plural or language != "en" or not after[1:2].islower():
            return None
        end, tail = end + 1, " "
    elif re.match(rf"[{_GLUED}]|\.\w", after):
        return None
    if language == "de" and (plural or _genitive_before(text, use.start())):
        return None
    long = term.plural if plural else term.singular
    if long is None:
        return None
    start = use.start()
    if language == "en":
        article = _ARTICLE_BEFORE.search(text, max(0, start - 4), start)
        if article is not None:
            chosen = None if plural else _article(maths_letters_plain(long, language))
            if chosen is None:
                return None
            if article.group(1)[0].isupper():
                chosen = chosen.capitalize()
            return article.start(), end, chosen + " " + long + tail, long
    return start, end, long + tail, long


def _plain_in_place(text: str, start: int, end: int, said: str, language: str) -> str:
    """`said`, written over `text` from `start` to `end`, with its maths letters plain where
    the characters step reads them so there."""
    if said.isascii():
        return said
    written = text[:start] + said + text[end:]
    return maths_letters_plain(written, language)[start : start + len(said)]


def _slanted_in_place(text: str, start: int, end: int, said: str, language: str) -> str:
    """`said`, written over `text` from `start` to `end`, with a plain letter that is its
    first word slanted where the characters step keeps it slanted there: right after a
    number or after "per", where a second run reads the plain letter as a unit (#1795)."""
    letter = said[:1]
    if not (letter.isascii() and letter.isalpha()) or said[1:2].isalnum():
        return said
    slanted = italic(letter) + said[1:]
    written = text[:start] + slanted + text[end:]
    if maths_letters_plain(written, language)[start] == letter:
        return said
    return slanted


def _article(long: str) -> str | None:
    """ "a" or "an" before an English long form, or None where its first letters do not tell
    its first sound: a letter said by its name ("X-ray", "HTTP"), "hour", "European",
    "one-shot" against "onerous", "unified" against "unsupervised"."""
    first = re.split(r"[\s,\-\u2010]+", long, maxsplit=1)[0]
    if len(first) < 2 or not first.isalpha() or first.isupper():
        return None
    word = first.lower()
    if word.startswith(_ARTICLE_UNSURE):
        return None
    if word[0] in "ai":
        return "an"
    if word[0] == "e":
        return "an"
    if word[0] == "o":
        if word in ("one", "once"):
            return "a"
        return None if word.startswith("on") and word[2:3] == "e" else "an"
    if word[0] == "u":
        return "an" if word.startswith("un") and word[2:3] not in "aeiouy" else None
    return "a"


def _head(words: list[str]) -> int:
    """The index of an English long form's head noun: the word before the first "of", "for"
    or "in", or the last word."""
    for at, word in enumerate(words[1:], 1):
        if word in _AFTER_THE_HEAD:
            return at - 1
    return len(words) - 1


def _plural(long: str) -> str | None:
    """An English long form in the plural, the plural on its head noun, or None where the
    rule is not sure of it: a list has no head noun ("Western, Educated, ..., and
    Democratic")."""
    if "," in long:
        return None
    words = long.split(" ")
    at = _head(words)
    *parts, last = re.split(r"([-\u2010])", words[at])
    plural = _plural_word(last)
    if plural is None:
        return None
    words[at] = "".join(parts) + plural
    return " ".join(words)


def _plural_word(word: str) -> str | None:
    if not word.isalpha() or not word[-1].islower():
        return None
    lower = word.lower()
    if lower.endswith(_PLURAL_UNSURE):
        return None
    if lower.endswith("s"):
        return word + "es" if lower.endswith("ss") else None
    if lower.endswith(("x", "ch", "sh")):
        return word + "es"
    if lower.endswith("y") and lower[-2:-1] not in ("a", "e", "i", "o", "u"):
        return word[:-1] + "ies"
    return word + "s"


def _singular(long: str) -> str | None:
    """An English long form printed in the plural, in the singular: only where taking its
    head noun's "s" off gives a word whose plural is the printed one (spec decision 11); a
    list has no head noun."""
    if "," in long:
        return None
    words = long.split(" ")
    at = _head(words)
    *parts, last = re.split(r"([-\u2010])", words[at])
    lower = last.lower()
    if not lower.endswith("s") or lower.endswith(_SINGULAR_UNSURE):
        return None
    if _plural_word(last[:-1]) != last:
        return None
    words[at] = "".join(parts) + last[:-1]
    return " ".join(words)


def _genitive_before(text: str, start: int) -> bool:
    """Whether a German genitive article or preposition stands before `start`, maybe with
    declined adjectives between ("des alten DNS"), so the noun may take an ending."""
    for word in reversed(re.findall(r"[^\W\d_]+", text[max(0, start - 80) : start])[-4:]):
        lower = word.lower()
        if lower in _GENITIVE_BEFORE:
            return True
        if not (word.islower() and _DECLINED.fullmatch(word)):
            return False
    return False


def _inside_a_sentence(long: str, opens: bool) -> str:
    """A long form as said inside a sentence, its white space collapsed. One printed at a
    sentence's start (`opens`) has its first letter small where that capital is the
    sentence's alone ("Natural language understanding (NLU)"); a capital on a later word or
    inside the first ("Hidden Markov Models", "RoBERTa models") is the term's own and stays."""
    long = " ".join(long.split())
    first, *rest = re.split(r"[\s\-\u2010]+", long)
    if not opens or first[1:] != first[1:].lower() or any(word[:1].isupper() for word in rest):
        return long
    return long[:1].lower() + long[1:]


def _replace(index: int, start: int, end: int, said: str, reason: str) -> Edit:
    return Edit(Span(index, start, end), EditKind.REPLACE, reason, AcronymStep.id, said)


@dataclass(frozen=True)
class Heard:
    """What one of the step's edits makes heard of a term: its definition, or a use said in
    full with the long form in the forms it may be written out in (#1703)."""

    short: str  # the short form, without a plural "s"
    definition: bool
    forms: tuple[str, ...] = ()  # a use: the long form as said, in each number a rule is sure of


_ARTICLE_AT_START = re.compile(r"[Aa]n?[ \u00a0\n]+")


def heard(text: str, edit: Edit, language: str, say: str | None = None) -> Heard | None:
    """What `edit`, an edit of this step in a block of `text`, makes heard, found again from
    its printed span: a bracket is a definition's bridge, a short form a use; None for the
    closing bracket of a definition and any other edit. `choose_expansions` counts by it."""
    if edit.step != AcronymStep.id or edit.kind is not EditKind.REPLACE:
        return None
    start, end = edit.span.start, edit.span.end
    printed = text[start:end]
    if say is not None and edit == _pronounce(edit.span.block, start, printed, language, say):
        return None
    if edit.replacement == _said_form(printed, language, defined=True):
        return None  # a short form said as the list says it: no hearing of its long form
    if "(" in printed:
        held = re.search(rf"\(({_LETTER}+)", printed)
        if held is None:  # `ABBR (Long Form)`: the short form stands right before the bracket
            held = re.search(rf"({_LETTER}+)\Z", text[:start])
        return None if held is None else Heard(_singular_short(held.group(1)), True)
    article = _ARTICLE_AT_START.match(printed)
    form = printed[article.end() if article else 0 :].rstrip(_HYPHENS)
    if not form[:1].isalpha():
        return None
    said = edit.replacement or ""
    if article:  # the article chosen for the long form is no part of it
        said = said.split(None, 1)[-1]
    said = " ".join(said.split())
    plural = form != _singular_short(form)
    other = None
    if language.split("-", 1)[0].lower() == "en":
        other = _singular(said) if plural else _plural(said)
    return Heard(_singular_short(form), False, tuple(f for f in (said, other) if f))


def _singular_short(form: str) -> str:
    """A short form without its plural "s" ("MLPs" is "MLP")."""
    return form[:-1] if len(form) > 2 and form[-1] == "s" and form[-2].isupper() else form
