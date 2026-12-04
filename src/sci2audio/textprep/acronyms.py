"""A term the paper defines, introduced and then said in full (#346, #1701, D-573).

A paper that writes "Multi-Layer Perceptron (MLP)" defines a term. The voice reads the bracket
with a bridge ("Multi-Layer Perceptron, abbreviated as MLP,") and says each later "MLP" in
full, while the text shown stays as printed. A term the paper does not define is read as
printed: no list of meanings is shipped (D-573).

A definition is the form `Long Form (ABBR)` inside one block (spec of #346, decisions 4 to 8):

- the bracket holds the short form alone, or with a plural "s" ("(MLPs)"), or goes on after
  it with ";" or "," ("(RNNGs; Dyer et al., 2016)", the ruling of 4 Dec 2026 on #1701): the
  short form is the bracket's first item, and what follows is the citations step's;
- the short form is 2 to 10 letters with at least two capitals;
- each of its letters, in order, is the first letter of a word of the long form. The parts of
  a hyphenated word are words, and a part after a hyphen may give no letter ("pre-trained
  language models (PLMs)", a word split at a line end); so may a small word ("of", "and",
  "for", "the", "in"). The long form starts at the start of the word that gives the first
  letter and is the shortest that fits.

Anything looser defines nothing and is read as printed: letters from inside a word, digits
("T5A"), a bracket that goes on with words ("(VP ellipsis)"). A wrong definition would be
heard through a whole paper, which is why the match is strict. So a definition in inline
code or the reference list defines nothing, and a short form defined twice with different long
forms gets both bridges and no use said in full. English only so far (#1702 adds German and
the form `ABBR (Long Form)`).

A use is the short form as its bracket prints it ("PLMs" after "(PLMs)"), a word of its own
after the definition: glued to no letter, digit, hyphen, slash or apostrophe, and not after
"a" or "an", which would need the other article before the long form. Plurals, possessives,
compounds and the article are #1702's; until then they are read as printed. The long form is
said as the other inline steps read it at the definition (`readings.read_in_place`), in its
printed case, so a second run finds the words the first run wrote and no bracket: it
proposes nothing (D-577). Only a capital the long form has from the start of its sentence is
said small inside a sentence, and a use that starts a sentence is said with a capital, so the
cutter still finds the sentence there.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass

from sci2audio.core import Document, Edit, EditKind, Span
from sci2audio.textprep.readings import Reading, inline_code_in, read_in_place, second_run
from sci2audio.textprep.references import listed_blocks
from sci2audio.textprep.steps import Category, Stage, StepContext, TextStep
from sci2audio.textprep.utterances import sentence_starts

# words a long form may hold that give the short form no letter, by language
SMALL_WORDS = {"en": frozenset({"of", "and", "for", "the", "in"})}

_LETTER = r"[^\W\d_]"
# a bracket that starts with letters only, right after a word, with at most one space or line
# break, and closes after them or goes on with ";" or ","
_BRACKET = re.compile(rf"(?<={_LETTER})([ \u00a0\n]?)\(({_LETTER}{{2,11}})(?=[);,])")
_REST = 400  # characters after the short form in which a bracket that goes on must close
# what a long form is made of: words, the white space between them, and hyphens (one at a
# line end with its line break); any other character ends it
_TOKEN = re.compile(
    rf"(?P<word>{_LETTER}+)|(?P<gap>[ \u00a0\n]+)|(?P<hyphen>[-\u2010]\n?)|(?P<other>.)",
    re.DOTALL,
)
# what a bridge says in place of the bracket's opening, by language (spec decision 9)
BRIDGES = {"en": ", abbreviated as {short}"}
# after these no closing comma is said, so no ",." is heard
_NO_COMMA_BEFORE = frozenset(".,;:!?)]}\u2013\u2014")
# a bare use stands glued to no letter, digit, hyphen, slash, at sign or apostrophe, and to no
# full stop inside a name ("MLP.py")
_GLUED = r"\w/\\@\-\u2010\u2011\u2013'\u2019"
_ARTICLE_BEFORE = re.compile(r"(?<![^\W\d_])[Aa]n?[ \u00a0\n]+\Z")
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
    rest: int  # after the short form: of the closing bracket, or of the ";" or "," it goes on with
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
        end = _closed(text, match.end())
        if end is None:
            continue
        words = _words_before(text, match.start())
        for short, plural in _short_forms(held):
            first = _fit(short, words, small)
            if first is not None:
                start = words[first].start
                long = " ".join(text[start : match.start()].split())
                found.append(
                    Definition(short, long, plural, start, match.start(), match.end(), end)
                )
                break
    return found


def _closed(text: str, rest: int) -> int | None:
    """Where the bracket whose short form ends at `rest` ends, or None if it never closes:
    brackets inside what follows the short form close first ("(MLP; see Smith (2019))")."""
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


class AcronymStep(TextStep):
    """Read a definition's bracket with a bridge and say each later bare use in full."""

    id = "acronyms"
    languages = ("en",)
    category = Category.ACRONYMS
    stage = Stage.INLINE

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        language = context.language.split("-", 1)[0].lower()
        if language not in BRIDGES:
            return []
        listed = listed_blocks(document, context.language)
        views = [
            view
            for view in second_run(self.id, document, context).blocks()
            if view.index not in listed
        ]
        code = inline_code_in(document)
        defined: list[tuple[int, Definition]] = []
        printed: dict[tuple[int, int], tuple[int, int]] = {}  # of each long form
        opening: set[tuple[int, int]] = set()  # the long forms that start a sentence
        for view in views:
            if "(" not in view.block.text:
                continue
            starts: frozenset[int] | None = None
            for found in find_definitions(view.read, language):
                start, end = view.printed_span(found.start, found.end)
                if any(low < end and start < high for low, high in code.get(view.index, ())):
                    continue
                defined.append((view.index, found))
                printed[view.index, found.bracket] = view.printed_span(found.start, found.bracket)
                if starts is None:
                    starts = sentence_starts(view.read, language)
                if found.start in starts:
                    opening.add((view.index, found.bracket))
        terms = _terms(defined)
        if not terms:
            # no use to say in full: the bridges alone, which need no long form
            return [
                edit
                for view in views
                if "(" in view.block.text
                for edit in view.edits(lambda read, at=view.index: _found(at, read, language, {}))
            ]
        blocks = document.blocks
        wanted = [
            (blocks[block], blocks[block].text[slice(*printed[block, found.bracket])])
            for block, found in terms.values()
        ]
        said = read_in_place(document, context, wanted, without=self.id)
        longs = {
            form: _inside_a_sentence(long, (block, found.bracket) in opening)
            for (form, (block, found)), long in zip(terms.items(), said, strict=True)
        }
        edits = []
        for view in views:
            known = {
                form: (longs[form], found.end if block == view.index else 0)
                for form, (block, found) in terms.items()
                if block <= view.index
            }
            edits += view.edits(lambda read, at=view.index, k=known: _found(at, read, language, k))
        return edits


def find_readings(text: str, language: str) -> list[Reading]:
    """The step's readings in `text` alone, in text order: the bridge of each definition in
    it and the uses of the terms it defines, the long form as printed. The step's edits come
    from the same rules, given the whole document's terms and each long form as the other
    steps read it."""
    return [
        Reading(edit.span.start, edit.span.end, edit.replacement or "", AcronymStep.category)
        for edit in _found(0, text, language, None)
    ]


def _terms(defined: Sequence[tuple[int, Definition]]) -> dict[str, tuple[int, Definition]]:
    """The terms a use is said in full for, each by the form its first definition's bracket
    prints, with that definition and its block: none for a short form defined with two long
    forms (spec decision 7)."""
    keys: dict[str, set[str]] = {}
    first: dict[str, tuple[int, Definition]] = {}
    for block, found in defined:
        keys.setdefault(found.short, set()).add(found.key)
        first.setdefault(found.short, (block, found))
    return {
        found.short + ("s" if found.plural else ""): (block, found)
        for short, (block, found) in first.items()
        if len(keys[short]) == 1
    }


def _found(
    index: int, text: str, language: str, known: Mapping[str, tuple[str, int]] | None
) -> Iterator[Edit]:
    """The step's one finder: its edits in one block's text, in text order. `known` gives
    each term said in full here, by its form, with its long form as said and where in this
    text its uses start; None for a text that stands alone, whose own definitions say."""
    bridge = BRIDGES.get(language.split("-", 1)[0].lower())
    if bridge is None:
        return
    definitions = find_definitions(text, language) if "(" in text else []
    if known is None:
        opening = sentence_starts(text, language) if definitions else frozenset()
        known = {
            form: (_inside_a_sentence(found.long, found.start in opening), found.end)
            for form, (_, found) in _terms([(0, found) for found in definitions]).items()
        }
    edits = []
    for found in definitions:
        form = text[found.bracket : found.rest].lstrip().removeprefix("(")
        said = bridge.format(short=form)
        reason = f'the definition "({form})" is read "{said}"'
        following = text[found.end :].lstrip()[:1]
        comma = "" if not following or following in _NO_COMMA_BEFORE else ","
        if found.rest == found.end - 1:
            edits.append(_replace(index, found.bracket, found.end, said + comma, reason))
            continue
        # the bracket goes on: what follows the short form stays, between commas
        edits.append(_replace(index, found.bracket, found.rest, said, reason))
        close = Span(index, found.end - 1, found.end)
        if comma:
            edits.append(Edit(close, EditKind.REPLACE, reason, AcronymStep.id, comma))
        else:
            edits.append(Edit(close, EditKind.REMOVE, reason, AcronymStep.id))
    taken = [(found.bracket, found.rest) for found in definitions]
    starts: frozenset[int] | None = None
    for form, (long, begin) in known.items():
        reason = f'"{form}" is said in full, as the paper defines it: "{long}"'
        for use in _uses(form).finditer(text, begin):
            if any(low < use.end() and use.start() < high for low, high in taken):
                continue
            if _ARTICLE_BEFORE.search(text, max(0, use.start() - 4), use.start()):
                continue
            if starts is None:
                starts = sentence_starts(text, language)
            # the cutter takes a small letter after a full stop for no sentence's start
            said = long[:1].upper() + long[1:] if use.start() in starts else long
            edits.append(_replace(index, use.start(), use.end(), said, reason))
            taken.append(use.span())
    yield from sorted(edits, key=lambda edit: edit.span.start)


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


def _uses(form: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![{_GLUED}.]){re.escape(form)}(?![{_GLUED}]|\.\w)")
