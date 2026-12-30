"""What the built-in text steps read for a block's printed text, in one language (#1107).

Each step proposes its edits on the printed text, never on another step's output (D-57), so a
step that must read the same on a second run has to know the words other steps write. It asks
here: `readings_of("units", text, language)` gives the units step's readings of the whole
text, each a span, the words spoken and the step's category (GLOSSARY: reading). The words a
step says for its signs and names wherever it reads them, which a second run finds in their
place, come from `words_of` ("<" is "less than" to the statistics step).

Every built-in step that answers keeps its rules and offers them through one module-level
finder, from which its own edits come too, so what other steps expect of it and what it does
cannot drift apart. Answers are cached by step, text and the whole language tag, as a region
may name units otherwise ("meters" for en-US, "metres" for en-GB, #114). Readings assume the
default category switches, and plugins are never asked: the second-run guarantee covers the
built-in steps only.

A notice step asks one question more (#1117): how the built-in inline steps together read a
name in its block, with the job's language and switches (`read_in_place`: a caption's label,
a formula's notice, a figure's alt text). That answer is a reading of the whole inline set,
not of one step, so it comes from a run of that set on a small document of the blocks asked
about; asking here keeps the runner and the step table out of every step module.

What other steps remove is the other half of what a second run sees (#1515): a step reads its
blocks without the unread spans (GLOSSARY: unread span) the steps before and after it take
out. `second_run(step, document, context)` gives a step its prose blocks as a second run reads
them; a step hands a block's view its rules, which see only that text, and gets edits on the
printed text back. Which kinds of unread span a step reads through is its row in one table
(`rows`), beside the readings table, and how a kind is placed is the kind's own (`kinds`).
Unread spans follow the job's switches, where readings assume the defaults; a row names the
kinds it takes whatever the switches say (docs/decisions/2026-12-02-1516.md). Reading a
text without spans and putting results back on it happens here only: also for the citation
guess, whose text this module reads before the citations module's rules see it, and for
rules that read a text no view hands them (`through_clean_up`). Step modules reach other
steps' unread spans through this one only (#1116).

A step that proposes another step's reading (#1297): a built-in step may propose another
built-in step's reading, its words for a span, as an edit of its own only when all of these
hold.

1. Only the second run reads it: the other step leaves the span as printed in the printed
   text and reads it once this step's words stand before it (the "~" after "1 half"). Where
   the other step reads the span in the printed text already, this step leaves it alone.
   One case reads a span no run reads yet, by the owner's ruling (5 Dec 2026, #1903): the
   "x" after a fraction read with a word for its denominator ("1/2 x 3", "1 half x 3"), so
   that it reads as after "17 out of 20". Its words are asked over the printed denominator
   standing alone and a bounded window after it ("2 x 3"), not over "1 half", after which
   the units step reads no x.
2. It cannot ask back: the other step cannot ask this one, because this step asks it in
   `_finders()` and asking back would loop (`ReadingsLoopError`). That is the only reason to
   borrow rather than let the other step read the span.
3. The words are asked, never copied: they come from `readings_of(other, ...)` when the edit
   is proposed, over this step's own words and a bounded window after them, and are never
   written out in this step's tables; so the other step is in this step's `asks`.
4. One category: both steps are in the same category, so one switch keeps or drops both
   edits, as the readings' default switches assume. Steps in two categories may not borrow;
   such a reading needs another design (moving the rule, splitting the question) and an
   issue. `test_textprep_readings.py` checks it for the cases below.
5. The edit is this step's: the report shows it under this step, with a reason naming the
   borrowed reading ('"~" after a number read in words read as "about"'). Plugins are never
   asked, as for every reading.
6. Where it is done: only in the numbers step, in `numbers_de.tildes_read_after` (the units
   step's "~" after a number it reads in words, #1234), `numbers_de._arrows_read_after_dates`
   (the statistics step's arrow after a German date it reads in words, #1383) and
   `numbers._xs_read_after_dates` (the units step's "times" for an "x" after an ISO date it
   reads in words, #1500), `numbers._xs_read_after_fractions` (the same "times" for an "x"
   after a fraction it reads in words, #1903) and `numbers._xs_read_after_powers` (the same
   "times" for an "x" after a power it reads in words ending in a number, #1906) and
   `numbers._units_after_ratios` (that step's unit after a ratio by such an "x", #2563). A
   new case is added to this list, and to the category test, in the pull request that makes it.

This module is internal to text preparation; it is no part of the public text-step interface
(`sci2audio.textprep.api`).
"""

from __future__ import annotations

import bisect
import re
import threading
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import Enum, StrEnum
from functools import cache, lru_cache
from types import MappingProxyType

from sci2audio.core import Block, BlockKind, Document, Edit, EditKind, ScriptPiece, Span
from sci2audio.textprep.doubts import choices_moved
from sci2audio.textprep.steps import Category, Stage, StepContext


@dataclass(frozen=True, slots=True)
class Reading:
    """What one built-in step says for the printed text from `start` to `end`: `words`
    replace that span, as the step's edit does."""

    start: int
    end: int
    words: str
    category: Category


@dataclass(frozen=True)
class Words:
    """The words a step says for its signs and names in one language, wherever it reads them:
    what a second run finds where they were printed."""

    signs: Mapping[str, str] = field(default_factory=dict)  # "<": "less than"
    arrows: Mapping[str, str] = field(default_factory=dict)  # of logic, "⇒": "implies"
    names: frozenset[str] = frozenset()  # notation read by name: "R squared", "odds ratio"
    squared: frozenset[str] = frozenset()  # of those, a squared statistic's: "R squared"
    # readings of more than one word the step says whole: "to the power of", "ein Drittel"
    joined: frozenset[str] = frozenset()
    # words it writes right before a number it reads, but a sign's: the "mit" of "t mit 34
    # Freiheitsgraden" a df bracket reads, before which a second run must not see a year (#1688)
    before_number: frozenset[str] = frozenset()
    months: tuple[str, ...] = ()  # the month names its dates are read with
    labels: frozenset[str] = frozenset()  # words making a number after them a label: "fig."
    # of the units step: its readings of a unit after a number ("degrees Celsius", "Meter",
    # "square metres", "Quadratmeter") and the words it says for a "1" before one ("ein")
    measures: frozenset[str] = frozenset()
    ones: frozenset[str] = frozenset()
    # ... and the words after which it reads a unit with no number: "per", "pro", "je"
    per: tuple[str, ...] = ()


@dataclass(frozen=True)
class Finder:
    """A step's finder ("my readings in this block text, in this language"), the steps whose
    readings it asks for, and the step's words in a language. `kinds` names the kinds of
    unread span a finder asks about where no row of the table names them for it: a question
    that is not a step's own has no row (#2122). `editions` is the finder that reads the
    document's edition signal (D-812) as a keyword of its own, where the asker passes it: it
    asks the citation guess, which knows the signal only from the asker (#2094)."""

    read: Callable[..., Sequence[Reading]]
    asks: tuple[str, ...] = ()
    words: Callable[[str], Words] = lambda _language: Words()
    kinds: tuple[Unread, ...] = ()
    editions: bool = False


class ReadingsError(RuntimeError):
    """A step's finder asked for readings its entry in the table does not name."""


class ReadingsLoopError(ReadingsError):
    """A step's readings, or a kind of unread span, were asked for while being found."""

    def __init__(self, steps: Sequence[str]) -> None:
        self.steps = tuple(steps)
        super().__init__(
            f'the answer of "{self.steps[0]}" asks for itself: {" → ".join(self.steps)}'
        )


def readings_of(
    step: str, text: str, language: str, *, editions: bool = False
) -> tuple[Reading, ...]:
    """The readings of the built-in step `step` in the whole of `text`, in text order;
    `editions` is the document's edition signal, for a finder that reads it (`Finder`)."""
    finder = _finders().get(step)
    if finder is None:
        raise ReadingsError(f'no built-in step "{step}" offers readings')
    asking = _enter(step)
    try:
        return _read(step, text, language, editions and finder.editions)
    finally:
        asking.pop()


def _enter(name: str) -> list[str]:
    """`name` (a step's readings or a kind of unread span) put on this thread's chain of
    questions, and the chain: refused if it is being answered already (a loop) or if the
    answer asking for it does not name it in its entry."""
    asking = _asking()
    if name in asking:
        raise ReadingsLoopError([*asking[asking.index(name) :], name])
    if asking and not _may_ask(asking[-1], name):
        raise ReadingsError(
            f'the answer of "{asking[-1]}" asks for "{name}", which its entry in the readings '
            "table does not name"
        )
    asking.append(name)
    return asking


def _may_ask(asker: str, name: str) -> bool:
    """True if the answer of `asker` names `name` among what it asks: a step's readings
    through its readings entry and the kinds its rules ask about (`Row.rules`, or
    `Finder.kinds` for a question with no row), a kind of unread span through its own entry
    (`Kind.asks`)."""
    finder = _finders().get(asker)
    if finder is not None:
        if name in finder.asks or name in finder.kinds:
            return True
        row = rows().get(asker)
        return row is not None and any(read.kind == name for read in row.rules)
    kind = kinds().get(asker)
    return kind is not None and name in kind.asks


def words_of(step: str, language: str) -> Words:
    """The words the built-in step `step` says for its signs and names in `language`."""
    finders = _finders()
    if step not in finders:
        raise ReadingsError(f'no built-in step "{step}" offers readings')
    return finders[step].words(language)


def read_in_place(
    document: Document,
    context: StepContext,
    wanted: Sequence[tuple[Block, str]],
    *,
    printed_if_left_out: bool = True,
    without: str | None = None,
) -> list[str]:
    """Each (block, name) with the name as the built-in inline steps read it in that block,
    with the job's language and switches: a caption's label in its caption, as a second run
    names the figure by the caption's reading (#374, #370), or a formula's name in its own
    notice ("Formel 3 Punkt 2", #362). The blocks are read on their own, in a small document
    of them (a caption with the placeholder it describes), with the job's choices for the
    doubts in the paper's blocks among them, so a long form reads at its uses as a stored
    answer reads it at its definition, wherever it stands (#1758). A name a replacement
    runs past, or one the steps leave out, keeps its printed form (D-707); with
    `printed_if_left_out` False, one the steps leave out reads "" (a figure's alt text that
    is only a link, #464).
    `without` names an inline step that asks and is left out of the set: the acronyms step
    asks how the others read a long form, which it says at each use (#346)."""
    if not wanted:
        return []
    # the step table imports every step module, and those import this one
    from sci2audio.textprep.registry import BUILT_IN_STEPS
    from sci2audio.textprep.runner import run_steps

    blocks: list[Block] = []
    where = []
    described: dict[int, int] = {}  # a described placeholder's index here, by its own
    placed: dict[int, int] = {}  # a block asked about twice stands here once
    # a doubt's id names its block in the paper (#1758); a block made up for the question
    # (a formula's notice, an alt text) holds no spot a choice was made for
    in_paper: dict[int, int] = {}
    for index, block in enumerate(document.blocks):
        in_paper.setdefault(id(block), index)
    places: dict[int, list[int]] = {}
    for block, _ in wanted:
        if id(block) in placed:
            where.append(placed[id(block)])
            continue
        placed[id(block)] = len(blocks) + (
            block.describes is not None and block.describes not in described
        )
        if (target := block.describes) is not None:
            if target not in described:
                described[target] = len(blocks)
                places.setdefault(target, []).append(len(blocks))
                blocks.append(document.blocks[target])
            block_here = replace(block, describes=described[target])
        else:
            block_here = block
        if (index := in_paper.get(id(block))) is not None:
            places.setdefault(index, []).append(len(blocks))
        where.append(len(blocks))
        blocks.append(block_here)
    used = {part.item for block in blocks for part in block.parts}
    pages = tuple(
        replace(
            page,
            lines=tuple(line for line in page.lines if line.id in used),
            pictures=tuple(picture for picture in page.pictures if picture.id in used),
            drawings=tuple(drawing for drawing in page.drawings if drawing.id in used),
            order=tuple(item for item in page.order if item in used),
            markers=tuple(marker for marker in page.markers if marker.item in used),
        )
        for page in document.content.pages
    )
    content = replace(document.content, pages=pages, outline=())
    small = replace(document, content=content, blocks=tuple(blocks), sections=())
    inline = [step for step in BUILT_IN_STEPS if step.stage is Stage.INLINE and step.id != without]
    moved = replace(context, choices=choices_moved(context.choices, places))
    script = run_steps(small, moved, inline, context.switched_off).script()
    read = []
    for (block, name), position in zip(wanted, where, strict=True):
        start = block.text.find(name)
        own = [piece for piece in script if piece.span.block == position]
        reading = read_over(block.text, own, start, start + len(name)) if start >= 0 else None
        if reading is None:
            read.append(name)
        elif not printed_if_left_out and not any(char.isalnum() for char in reading):
            read.append("")
        else:
            read.append(" ".join(reading.split()) or name)
    return read


def inline_code_in(document: Document) -> Mapping[int, Sequence[tuple[int, int]]]:
    """Where each block holds inline code, as the runner finds it to drop the edits that
    touch it (#854): for a step that must know more than that its edit there is dropped (a
    term defined in inline code defines nothing, #346)."""
    # the runner imports every step module through the step table, as `read_in_place` says
    from sci2audio.textprep.runner import inline_code

    return inline_code(document)


def read_over(printed: str, script: Sequence[ScriptPiece], start: int, end: int) -> str | None:
    """What the script of one block reads over characters `start` to `end` of its printed
    text, or None if a replacement runs past either edge. Kept characters stay, and a
    replacement lying inside the span stands for its part ("Abb. 1" spelled out reads
    "Abbildung 1"). A pause adds nothing: it has no text and an empty span, so it reads as
    kept and empty. The notice steps name a figure by it, and the second-run check
    (`sci2audio.testing.rebuilt_from_script`) maps a caption's label by it (#324, D-707)."""
    read = []
    for piece in script:
        span = piece.span
        if span.end <= start or span.start >= end:
            continue
        if piece.text == printed[span.start : span.end]:  # kept as printed
            read.append(printed[max(start, span.start) : min(end, span.end)])
        elif start <= span.start and span.end <= end:
            read.append(piece.text)
        else:
            return None
    return "".join(read)


def holding(found: Sequence[Reading], position: int) -> Reading | None:
    """The reading whose span holds `position`, of one step's readings (in text order, apart),
    or None. Looked up by halves, so a long block's many questions stay fast."""
    index = bisect.bisect_right(found, position, key=_start) - 1
    if index >= 0 and found[index].end > position:
        return found[index]
    return None


def ending_at(found: Sequence[Reading], end: int) -> Reading | None:
    """The one of one step's readings that ends exactly at `end`, or None."""
    reading = last_before(found, end)
    return reading if reading is not None and reading.end == end else None


def read_in_full_to(text: str, position: int, language: str) -> Reading | None:
    """The abbreviations step's reading of the abbreviation whose full stop stands right
    before `position`, or None: "Max." in "Max.452" is "Maximal ", so a second run sees a
    word and a space there, never a point that starts a number glued to it (#1339, #2172).
    The one place the steps ask whether a point is such an abbreviation's end."""
    if position < 1 or text[position - 1] != ".":
        return None
    return ending_at(readings_of("abbreviations", text, language), position)


def last_before(found: Sequence[Reading], position: int) -> Reading | None:
    """The last of one step's readings that ends at `position` or before it, or None."""
    index = bisect.bisect_right(found, position, key=_end) - 1
    return found[index] if index >= 0 else None


def _end(reading: Reading) -> int:
    return reading.end


def first_from(found: Sequence[Reading], position: int) -> Reading | None:
    """The first of one step's readings that starts at `position` or after it, or None."""
    index = bisect.bisect_left(found, position, key=_start)
    return found[index] if index < len(found) else None


def _start(reading: Reading) -> int:
    return reading.start


def dependencies() -> dict[str, tuple[str, ...]]:
    """Each step in the table, with the steps whose readings its finder asks for."""
    return {step: finder.asks for step, finder in _finders().items()}


# a book's blocks, each in the few forms the steps read it in: the runner runs one step over
# every block before the next, and the later step's questions should still find the answers
@lru_cache(maxsize=8192)
def _read(step: str, text: str, language: str, editions: bool = False) -> tuple[Reading, ...]:
    if editions:
        return tuple(_finders()[step].read(text, language, editions=True))
    return tuple(_finders()[step].read(text, language))


@cache
def _finders() -> dict[str, Finder]:
    # the steps import this module to ask for readings, so their finders can only be
    # reached once every step module is loaded: the local imports of step modules are here,
    # and in `_producers` for the unread spans
    from sci2audio.textprep import abbreviations, acronyms, numbers, statistics, units

    return {
        # the units step asks where citations go, which asks whether an abbreviation before
        # one reads its full stop ("z.B.(Müller, 2019)00X", #1329)
        "units": Finder(
            units.find_readings,
            asks=("statistics", "abbreviations"),
            words=units.words,
            editions=True,
        ),
        # a finder sees one block's text, no document: in a document that names a derivation
        # the statistics step's edits say "derives" where its readings say "implies", and
        # read a starred arrow its readings leave as printed (#845)
        # the citation guess asks these, so they ask the abbreviations before citations: a
        # read abbreviation right before a sign has no citation after it (#405)
        "statistics": Finder(
            statistics.find_readings, asks=(BEFORE_CITATIONS,), words=statistics.words
        ),
        "abbreviations": Finder(abbreviations.find_readings),
        # with every citation still in the text: where citations go is decided with these,
        # and the step's own readings ask where citations go (#405)
        # they still look past links (#253), so they ask where links go (#2122)
        BEFORE_CITATIONS: Finder(
            abbreviations.find_readings_before_citations, kinds=(Unread.LINKS,)
        ),
        # with every link and citation still in the text: the links step asks whether an
        # abbreviation before a link reads its full stop, and the step's own readings ask
        # where links go (#1116)
        BEFORE_LINKS: Finder(abbreviations.find_readings_before_links),
        # a finder sees one block's text: it answers for the terms that text itself defines,
        # where the step knows the whole document's (#346)
        "acronyms": Finder(acronyms.find_readings),
        "numbers": Finder(
            numbers.find_readings,
            asks=("units", "statistics", "abbreviations"),
            words=numbers.words,
        ),
    }


# the abbreviations step's readings with every citation still in the text: a question of its
# own, which the citations step's rules ask (#405)
BEFORE_CITATIONS = "abbreviations before citations"
# ... and with every link still in the text too: a question of its own, which the links
# step's rules ask (#1116)
BEFORE_LINKS = "abbreviations before links"

_local = threading.local()  # each job's thread asks along its own chain


def _asking() -> list[str]:
    """The questions being answered in this thread (steps' readings, kinds of unread span),
    the first asker first."""
    if not hasattr(_local, "asking"):
        _local.asking = []
    return _local.asking


# ---- unread spans: what a second run no longer sees (#1515) ------------------------------


class Unread(StrEnum):
    """A kind of unread span (GLOSSARY): printed text a built-in text step removes, so a
    second run no longer sees it."""

    HIDDEN_RUNS = "hidden runs"  # and the inline page-break markers (#193)
    FOOTNOTE_MARKS = "footnote marks"
    AFFILIATION_MARKS = "affiliation marks"
    SUPERSCRIPT_CITATIONS = "superscript citations"
    DROPPED_ACCENTS = "dropped accents"  # lone accents the Unicode step drops (#127)
    JOINED_ACCENTS = "joined accents"  # accents it joins to the letter after them (#1329)
    CLEAN_UP = "clean-up characters"  # invisible characters, soft hyphens, stray accents
    LINKS = "links"
    CITATION_GUESS = "citation guess"  # where citations go, without units' readings (#1510)
    BACK_LINKS = "back-links"  # a note's links back to its mark (#1568)
    # a note's printed label, which its hint stands for, or the hint it starts with (#2353)
    NOTE_LABELS = "note labels"


class Placement(Enum):
    """How a result of a step's rules is put back on the printed text over a kind."""

    # in the pieces beside it, the first with the replacement, the others removed with the
    # same reason: the result then never overlaps the removing step's edit (#434, #445)
    CUT = "cut around"
    # taken into the result: the Unicode step runs last and loses to it (D-150)
    ABSORBED = "absorbed"
    # a result that starts at the letter starts at the accent, which goes with its letter,
    # or the Unicode step's edit of the two would leave the accent printed (#1329)
    WITH_LETTER = "with the letter after it"


@dataclass(frozen=True)
class Kind:
    """A kind of unread span: the built-in step that removes it, the category whose switch it
    follows, how a result over it is placed, whether it is found for a whole document at
    once (else in one text, asked by text and language), whether its finder asks in the
    job's whole language tag ("en-US") or its language ("en"), whether it is a guess at what
    its step removes, and what its finder asks for (readings and kinds)."""

    owner: str
    category: Category
    placement: Placement
    whole_document: bool = False
    by_tag: bool = False
    guess: bool = False
    asks: tuple[str, ...] = ()


@dataclass(frozen=True)
class Read:
    """A kind as one step reads through it."""

    kind: Unread
    regardless: bool = False  # taken whatever the job's switches say
    # asked in the job's whole language tag where its kind is asked in its language
    whole_tag: bool = False
    # from here on, a span that overlaps a cut span listed before goes with that span
    apart: bool = False
    # found and told, but left in the text the rules read, whatever its kind's placement: the
    # citations step reasons about the links the links step removes (whether only links stand
    # before a citation, #101), so its rules must see them where they are printed
    left_in: bool = False


@dataclass(frozen=True)
class Row:
    """What one built-in step reads through: the view of its blocks (`reads`), other named
    views of them (`sets`), the steps it asks whether their removal takes a result, each
    with how that removal is found for it (`views`), and the kinds its rules, and so its
    readings, ask about inside a text (`rules`). In a view, links and the citation guess are
    found in the text read without every kind left out before them; the accents are judged
    on the whole printed text (or its stand-in), as the Unicode step judges them."""

    reads: tuple[Read, ...] = ()
    sets: Mapping[str, tuple[Read, ...]] = field(default_factory=dict)
    views: Mapping[str, Read] = field(default_factory=dict)
    rules: tuple[Read, ...] = ()


class UnreadError(ReadingsError):
    """A step asked for unread spans its row in the table does not name."""


# an accent is dropped or joined as the other steps read the letter or digit beside it
# (#550, #1329), and as a link or a citation glued after it goes
_ACCENT_ASKS = ("abbreviations", "units", "statistics", "numbers", "links", "citation guess")

_KINDS: dict[str, Kind] = {
    Unread.HIDDEN_RUNS: Kind(
        "hidden-runs", Category.PAGE_FURNITURE, Placement.CUT, whole_document=True
    ),
    Unread.FOOTNOTE_MARKS: Kind(
        "footnotes", Category.FOOTNOTES, Placement.CUT, whole_document=True
    ),
    # a footnote mark stays the footnotes step's, which introduces its note (#93)
    Unread.AFFILIATION_MARKS: Kind(
        "affiliation-marks",
        Category.FOOTNOTES,
        Placement.CUT,
        whole_document=True,
        asks=("footnote marks",),
    ),
    # a superscript is no citation where it is a mark or hidden (#100)
    Unread.SUPERSCRIPT_CITATIONS: Kind(
        "citations",
        Category.CITATIONS,
        Placement.CUT,
        whole_document=True,
        asks=("footnote marks", "hidden runs", "affiliation marks"),
    ),
    Unread.DROPPED_ACCENTS: Kind(
        "unicode-clean-up", Category.CHARACTERS, Placement.CUT, by_tag=True, asks=_ACCENT_ASKS
    ),
    Unread.JOINED_ACCENTS: Kind(
        "unicode-clean-up",
        Category.CHARACTERS,
        Placement.WITH_LETTER,
        by_tag=True,
        asks=_ACCENT_ASKS,
    ),
    # its stray accents are judged on the text alone, without the readings the dropped
    # accents ask: a step those readings ask reads through it
    Unread.CLEAN_UP: Kind("unicode-clean-up", Category.CHARACTERS, Placement.ABSORBED),
    # whether an abbreviation before a link reads its full stop is asked of the abbreviations
    # step's readings with every link still in the text, as its own readings ask this (#1116)
    Unread.LINKS: Kind("links", Category.LINKS, Placement.CUT, asks=(BEFORE_LINKS,)),
    # judged without the units step's readings, which ask it (#1329, #1510): the citations
    # step's own finder asks them, so the guess may differ from what that step removes
    Unread.CITATION_GUESS: Kind(
        "citations",
        Category.CITATIONS,
        Placement.CUT,
        guess=True,
        # its rules read a bracket's interval through the clean-up characters (#208), which
        # ask nothing
        asks=("links", "clean-up characters", "statistics", BEFORE_CITATIONS),
    ),
    Unread.BACK_LINKS: Kind("footnotes", Category.FOOTNOTES, Placement.CUT, whole_document=True),
    Unread.NOTE_LABELS: Kind("footnotes", Category.FOOTNOTES, Placement.CUT, whole_document=True),
}


def kinds() -> Mapping[str, Kind]:
    """Every kind of unread span, by name (a read-only view of the table)."""
    return MappingProxyType(_KINDS)


# a note is read without its back-links, as a second run reads it: an abbreviation before a
# "↩" ends the note's sentence, and a "[1]" back to the mark is no citation (#1568); and
# without its label, the printed one or the hint a second run sees in its place: "1 J.
# Smith" is no "1 joule" (#2353)
_MARKS = (
    Read(Unread.FOOTNOTE_MARKS),
    Read(Unread.HIDDEN_RUNS),
    Read(Unread.AFFILIATION_MARKS),
    Read(Unread.SUPERSCRIPT_CITATIONS),
    Read(Unread.BACK_LINKS),
    Read(Unread.NOTE_LABELS),
)
# the links step judges a note's label itself: a note of nothing but links goes whole, its
# label with it, so no lone "Footnote 4." is read (#2045)
_MARKS_BUT_LABELS = tuple(read for read in _MARKS if read.kind is not Unread.NOTE_LABELS)
_CLEAN_UP = Read(Unread.CLEAN_UP, regardless=True)
# a mark inside a hidden run or on a dropped accent goes with it (#341)
_CITATIONS_READ = (
    Read(Unread.HIDDEN_RUNS),
    Read(Unread.DROPPED_ACCENTS, apart=True),
    Read(Unread.JOINED_ACCENTS, apart=True),
    Read(Unread.FOOTNOTE_MARKS, apart=True),
    Read(Unread.HIDDEN_RUNS),
    Read(Unread.AFFILIATION_MARKS),
    Read(Unread.SUPERSCRIPT_CITATIONS),
    Read(Unread.BACK_LINKS),
    Read(Unread.NOTE_LABELS),
)

# Each step's row reproduces the set it reads through before #1515 (#1516): where two rows
# differ, or a row takes a kind regardless of the switches or in the job's whole tag, that is
# how the step read until then, kept so nothing heard changes; closing a gap is one row's
# change with regression cases first.
_ROWS: dict[str, Row] = {
    "abbreviations": Row(
        reads=(*_MARKS, _CLEAN_UP),
        # an abbreviation before a link reads as before what follows it (#253), and so does
        # one before a citation (#405)
        rules=(Read(Unread.LINKS, regardless=True), Read(Unread.CITATION_GUESS, regardless=True)),
    ),
    # a bracket after a citation that goes, or with only citations after its short form, is
    # the bracket a second run sees ("(VPE)(Bos, 2011):", "(RNNGs; Dyer et al., 2016)", #1701)
    "acronyms": Row(reads=(*_MARKS, Read(Unread.CITATION_GUESS), _CLEAN_UP)),
    # a slash is judged past an accent dropped after a word another step reads, the accent
    # judged with that reading (#1390), and past a citation that goes, as a second run sees
    # it ("Table / [1] Table.", #1422)
    "slashes": Row(
        reads=(*_MARKS, Read(Unread.CITATION_GUESS), _CLEAN_UP),
        rules=(Read(Unread.DROPPED_ACCENTS),),
    ),
    "units": Row(
        reads=(*_MARKS, _CLEAN_UP),
        # a citation between a word and "<" goes, so the sign compares the word (#1032); a
        # unit after a removed link or citation is the unit of the number before it (#540,
        # #1710)
        rules=(Read(Unread.CITATION_GUESS, regardless=True), Read(Unread.LINKS, regardless=True)),
    ),
    "numbers": Row(
        reads=(*_MARKS, _CLEAN_UP),
        # a page pair after a removed link is read as after what stands before it (D-812)
        sets={
            "editions": (Read(Unread.LINKS), *_MARKS, _CLEAN_UP),
            "minus": (*_MARKS, Read(Unread.CITATION_GUESS), _CLEAN_UP),
        },
        # a four-digit number is a count by what follows it past a removed citation or link,
        # as the units step reads a unit there (#1735)
        rules=(Read(Unread.CITATION_GUESS, regardless=True), Read(Unread.LINKS, regardless=True)),
    ),
    "statistics": Row(
        # an accent dropped after a unit hides no sign (#1333)
        reads=(*_MARKS, Read(Unread.DROPPED_ACCENTS), _CLEAN_UP),
        # a derivation is named in the text without hidden runs (#845); an abbreviation is
        # read where the abbreviations step reads it, beside the accents the clean-up drops
        # only once it has read the abbreviation (#1742)
        sets={
            "derivation": (Read(Unread.HIDDEN_RUNS),),
            # The citation guess needs the printed link to decide whether it
            # takes a sentence stop with an undated citation (#2262).
            "operands": (
                *_MARKS,
                Read(Unread.CITATION_GUESS),
                Read(Unread.LINKS),
                Read(Unread.DROPPED_ACCENTS),
                _CLEAN_UP,
            ),
            "abbreviations": (*_MARKS, _CLEAN_UP),
            # "CI" after a percentage is judged past a citation the citations step removes,
            # as a second run sees it (#1423); only the step's edits do, since its readings,
            # which the citation guess asks, may not ask the guess back
            "citations": (
                *_MARKS,
                Read(Unread.DROPPED_ACCENTS),
                Read(Unread.CITATION_GUESS),
                _CLEAN_UP,
            ),
        },
        # a reading cut by a hidden run is set aside whole where a link takes a piece (#567)
        views={"links": Read(Unread.LINKS)},
        # a German interval's bracket after a removed link (#101)
        rules=(Read(Unread.LINKS, regardless=True),),
    ),
    "citations": Row(
        reads=_CITATIONS_READ,
        # the links the links step removes are found in the text this step reads, which
        # reads past the marks as it does (#1492), the switch aside (#628)
        sets={"links": (*_CITATIONS_READ, Read(Unread.LINKS, regardless=True, left_in=True))},
        # a bracket opens an interval as the statistics step reads it, through the clean-up
        # characters (#208)
        rules=(Read(Unread.LINKS, regardless=True), _CLEAN_UP),
    ),
    # a mark never changes what counts as a sentence of nothing but links (#434, #1492)
    "links": Row(reads=_MARKS_BUT_LABELS),
    # its rules read the printed text; only where the German statistics step reads a sign
    # after a word split at a line end is asked through the clean-up characters, and a hyphen
    # is found at a line end past the accents and the clean-up characters the Unicode step
    # removes before it (#1948, #2128)
    "line-end-hyphens": Row(
        sets={"signs": (_CLEAN_UP,)},
        rules=(Read(Unread.DROPPED_ACCENTS), Read(Unread.CLEAN_UP)),
    ),
    # an accent glued before a link or a citation is judged past it (#1329); the guess is
    # asked in the job's whole tag, as the citations step reads a unit's words by the tag's
    # region ("en-US", #1495), its other words by its language
    "unicode-clean-up": Row(
        rules=(
            Read(Unread.LINKS, regardless=True),
            Read(Unread.CITATION_GUESS, regardless=True, whole_tag=True),
        )
    ),
    # a note goes after the sentence that holds its mark, the sentence's end judged without
    # the marks and the superscript citations (#100, #213)
    "footnote-places": Row(
        reads=(Read(Unread.SUPERSCRIPT_CITATIONS), Read(Unread.FOOTNOTE_MARKS, regardless=True))
    ),
}


def rows() -> Mapping[str, Row]:
    """The table: each built-in step that reads through unread spans, with its row (a
    read-only view)."""
    return MappingProxyType(_ROWS)


def questions() -> dict[str, tuple[str, ...]]:
    """Every question the table knows, with the questions it asks: a step's readings (named
    by the step) ask readings and the kinds its rules ask about; a kind asks what its finder
    asks; a step's view ("<step> view") asks the kinds it reads through and the views it
    asks in. No question may ask itself along any chain (the loop check)."""
    asked: dict[str, tuple[str, ...]] = {
        name: tuple(dict.fromkeys(kind.asks)) for name, kind in kinds().items()
    }
    for step, finder in _finders().items():
        row = rows().get(step)
        rules = tuple(read.kind.value for read in row.rules) if row is not None else ()
        kinds_asked = tuple(kind.value for kind in finder.kinds)
        asked[step] = tuple(dict.fromkeys((*finder.asks, *rules, *kinds_asked)))
    for step, row in rows().items():
        reads = [*row.reads, *(read for found in row.sets.values() for read in found)]
        reads += [*row.views.values(), *row.rules]
        views = tuple(f"{other} view" for other in row.views)
        asked[f"{step} view"] = tuple(dict.fromkeys((*(r.kind.value for r in reads), *views)))
    return asked


def _every_read(row: Row) -> Iterator[Read]:
    """Each kind a row reads through: in its view, its sets and its rules, and in the views
    of other steps it asks in (that step's view and the kind asked)."""
    yield from row.reads
    for reads in row.sets.values():
        yield from reads
    for other, asked in row.views.items():
        yield from rows()[other].reads
        yield asked
    yield from row.rules


def unread_in(
    kind: Unread,
    text: str,
    language: str,
    block_kind: BlockKind = BlockKind.PARAGRAPH,
    label: str = "",
    *,
    editions: bool = False,
) -> tuple[tuple[int, int], ...]:
    """The spans of `kind`, a kind found in one text, that its step finds in a block of
    `block_kind` and `label` holding `text` alone, in order, whatever the job's switches say
    (a view applies them). Links and the citation guess are kept by text and language, the
    guess by the document's edition signal too (`editions`, which only it reads): an asker
    that knows the document passes it, as the citations step knows it (D-812, #2094)."""
    if kinds()[kind].whole_document:
        raise UnreadError(f'"{kind}" are found for a whole document, not in one text')
    asking = _enter(kind)
    try:
        if kind is Unread.LINKS:
            return _links(text, block_kind, label, language)
        if kind is Unread.CITATION_GUESS:
            return _guess(text, language, editions)
        if kind is Unread.DROPPED_ACCENTS:
            return tuple(_producers().dropped(text, language))
        if kind is Unread.JOINED_ACCENTS:
            return tuple(_producers().joined(text, language))
        kept = _kept(text, frozenset(), absorb=True)
        return _left_out(len(text), kept, frozenset())
    finally:
        asking.pop()


_NUMBER_GAP = " \u00a0\u2009\u202f\u2007\n"  # what may stand between a number and its unit


class Removed:
    """Where the links step and the citations step remove text in a block's text, found once
    and only when a link or a bracket may start right after a number: what follows a number
    past them is what a second run, without them, reads after it. So a unit after a removed
    link is its number's ("20 https://x.org/a km/h" is "20 km/h" then, #540), and so is one
    after a removed citation ("20 [12] km/h", "20 (Smith, 2019) km/h", #1710), an "x" read
    "times" (#1716), and the sign, unit or plural that makes a four-digit number a count
    ("1234 [12] = 5" is "1,234 equals 5", #1735). The units step reads a unit after a citation
    that stays, a source's number, as printed (`_numbers_a_source`, #405). Without
    `citations` only the links step's removals count: for a step the citation guess asks,
    which may not ask the guess in turn (the statistics step, #1853). `editions` is the
    document's edition signal, where the asker knows the document (`unread_in`, #2094)."""

    def __init__(
        self, text: str, language: str, *, citations: bool = True, editions: bool = False
    ) -> None:
        self._text = text
        self._language = language
        self._editions = editions
        self._links: dict[int, int] | None = None
        # no citation is removed where the guess is not asked
        self._citations: tuple[tuple[int, int], ...] | None = None if citations else ()
        self._left: dict[int, tuple[int, str]] = {}

    def past(self, end: int) -> tuple[int, bool]:
        """Where the text reads on after `end`: the end of the removals that start right
        there, one after another, or `end` itself; and whether white space is left between
        `end` and that place, where a removal starts at its bracket ("20(Smith, 2019) km/h"
        has none, "20 [12]km/h" has)."""
        stop, kept = self.left(end)
        return stop, bool(kept)

    def left(self, end: int) -> tuple[int, str]:
        """`past`, with the white space the removals leave between `end` and that place."""
        if end in self._left:
            return self._left[end]  # the units and the "x" between numbers ask the same ends
        at, kept = end, ""
        while True:
            stop = self._past_link(at)
            if stop == at:
                start, stop = self._past_citation(at)
                kept += self._text[at:start]
            if stop == at:
                self._left[end] = at, kept
                return at, kept
            at = stop

    def seen_after(self, end: int) -> str:
        """The text with the removals that start right at `end` cut out and the white space
        they leave kept: the text as a second run reads it after the number ending there. It
        is copied only where something is removed, which is rare."""
        stop, kept = self.left(end)
        if stop == end:
            return self._text
        return self._text[:end] + kept + self._text[stop:]

    def seen_before(self, start: int) -> tuple[str, bool]:
        """The text before `start` as a second run reads it there: with the citations and
        links removed right before `start`, one before another, cut out and the white space
        they leave kept ("gezeigt [12] 1987" is "gezeigt 1987" then, #1688); and whether only
        white space is left before it, as at a block's start ("Siehe https://x.org/ 1987")."""
        text = self._text
        at, kept = start, ""
        while True:
            stop = at
            removal = self._removal_ending(stop)
            if removal is None:
                stop = len(text[:at].rstrip())
                removal = self._removal_ending(stop) if stop < at else None
            if removal is None:
                break
            if at == start:
                kept = text[stop:start]
            at = removal
        if at == start:
            return text[:start], not text[:start].strip()
        return text[:at] + kept, not text[:at].strip()

    def _removal_ending(self, end: int) -> int | None:
        """The start of a citation or link removed that ends at `end`, if one does."""
        # a removal at a block's start takes the space after it: "[3] 1.234" (#2860)
        if self._text[max(0, end - 2) : end].rstrip()[-1:] in (")", "]"):
            if self._citations is None:
                self._citations = unread_in(
                    Unread.CITATION_GUESS, self._text, self._language, editions=self._editions
                )
            for start, stop in self._citations:
                if stop == end:
                    return start
        if _LINK_NEAR.search(self._text, 0, end):
            if self._links is None:
                self._links = dict(unread_in(Unread.LINKS, self._text, self._language))
            for start, stop in self._links.items():
                if stop == end and start < end:
                    return start
        return None

    def _past_link(self, end: int) -> int:
        if self._links is None:
            # cheap: the links step's pass over the text runs only once a link starts close by
            if not _LINK_NEAR.search(self._text, end, end + _LINK_LEAD):
                return end
            self._links = dict(unread_in(Unread.LINKS, self._text, self._language))
        return self._links.get(end, end)

    def _past_citation(self, end: int) -> tuple[int, int]:
        """Where the citation removed right after `end` starts and ends, or `end` twice: the
        removal takes the white space before its bracket or starts at the bracket, leaving
        that space."""
        text = self._text
        bracket = end
        while bracket < len(text) and bracket - end < 2 and text[bracket] in _NUMBER_GAP:
            bracket += 1
        if text[bracket : bracket + 1] not in ("(", "["):
            return end, end
        if self._citations is None:
            # the citation guess runs only once a bracket stands right after a number
            self._citations = unread_in(
                Unread.CITATION_GUESS, text, self._language, editions=self._editions
            )
        at = bisect.bisect_left(self._citations, (end, end))
        if at < len(self._citations):
            start, stop = self._citations[at]
            if start <= bracket < stop:
                return start, stop
        return end, end


_LINK_LEAD = 48  # white space, an opener and lead words the links step removes before a link
# what a link or an e-mail address may start with or hold early
_LINK_NEAR = re.compile(r"https?:|ftp:|mailto:|www\.|doi|@|[\w-]+(?:\.[\w-]+)+[/:]", re.I)


def through_clean_up(
    text: str, rules: Callable[[str], Iterable[tuple[int, int]]]
) -> list[tuple[int, int]]:
    """The spans `rules` find in `text` read without the clean-up characters, on `text`, each
    whole, the characters it holds taken in (D-150): for rules that read a text no step's view
    hands them, such as whether a bracket opens an interval, which the citations step's rules
    judge in any text they read, the citation guess's too (#208). The clean-up characters ask
    nothing, so nothing is checked for loops here."""
    kept = _kept(text, frozenset(), absorb=True)
    if len(kept) == len(text):
        return list(rules(text))
    read = "".join(text[at] for at in kept)
    kept.append(len(text))
    return [
        (kept[start], kept[end - 1] + 1 if end > start else kept[start])
        for start, end in rules(read)
    ]


def unread_spans(
    kind: Unread, document: Document, context: StepContext
) -> dict[int, tuple[tuple[int, int], ...]]:
    """The spans of `kind` in each block of `document` that holds any, as its own step finds
    and removes them with the job's switches: links in the text without the hidden runs, as
    the links step reads it, each in the pieces beside the hidden runs inside it. A guess
    has no step that removes just it and is refused."""
    entry = kinds()[kind]
    if entry.guess:
        raise UnreadError(f'"{kind}" is a guess: no step removes just it')
    if entry.category in context.switched_off:
        return {}
    if entry.whole_document:
        spans = _whole_document(document, context)[kind]
        return {index: tuple(found) for index, found in spans.items() if found}
    found: dict[int, tuple[tuple[int, int], ...]] = {}
    if kind is Unread.LINKS:
        run = second_run("links", document, context)
        for view in run.blocks():
            links = view._made((*rows()["links"].reads, Read(Unread.LINKS))).by_kind[Unread.LINKS]
            cut = view._here().cut
            pieces = [piece for start, end in links for piece in _pieces(start, end, cut)]
            if pieces:
                found[view.index] = tuple(pieces)
        return found
    for index, block in enumerate(document.blocks):
        if spans := unread_in(kind, block.text, context.language):
            found[index] = spans
    return found


def edition_signal(document: Document) -> bool:
    """True if `document` cites two editions of a work (D-812): the signal an asker that
    knows the document passes the citation guess (`unread_in`), as the citations step
    judges a page pair by it wherever in the document it stands (#2094)."""
    return _producers().signal(document)


def second_run(step: str, document: Document, context: StepContext) -> SecondRun:
    """The blocks of `document` as a second run reads them for the built-in step `step`,
    with the job's `context`: refused for a step with no row in the table."""
    row = rows().get(step)
    if row is None:
        raise UnreadError(f'no built-in step "{step}" has a row in the unread-span table')
    return SecondRun(step, row, document, context)


class SecondRun:
    """One step's view of one document's blocks. The kinds found for the whole document are
    found once, when a block first needs them, and kept for this view only."""

    def __init__(self, step: str, row: Row, document: Document, context: StepContext) -> None:
        self.step = step
        self.row = row
        self.document = document
        self.context = context
        self._whole: dict[str, dict[int, tuple[tuple[int, int], ...]]] | None = None
        self._hidden: dict[int, tuple[tuple[int, int], ...]] | None = None
        # a row whose only kinds found for the whole document are the hidden runs (the links
        # step's) finds them alone, without the marks and superscript citations; any other
        # row needs those too, and finding the hidden runs first would find them twice
        self._hidden_alone = {
            read.kind for read in _every_read(row) if _KINDS[read.kind].whole_document
        } <= {Unread.HIDDEN_RUNS}
        # the accents of a text, which two sets of one step read through alike
        self._in_text: dict[tuple[Unread, str, str], tuple[tuple[int, int], ...]] = {}
        self._regardless: dict[str, dict[int, tuple[tuple[int, int], ...]]] = {}
        self._editions: bool | None = None

    @property
    def editions(self) -> bool:
        """The document's edition signal (D-812), found once: the citation guess knows it as
        the citations step does, wherever in the document it stands (#2094)."""
        if self._editions is None:
            self._editions = edition_signal(self.document)
        return self._editions

    def blocks(self) -> Iterator[BlockView]:
        """Each block the inline steps read as a paragraph's (`read_as_prose`), in order."""
        prose = _producers().prose
        for index, block in enumerate(self.document.blocks):
            if prose(block, self.context):
                yield BlockView(self, index, block.text, None)

    def blocks_with_powers(self) -> Iterator[BlockView]:
        """`blocks`, a raised power written in superscripts in each, as it is printed ("x" and
        a raised "2" is "x\u00b2"), so its step reads it as a typed one (#3060). A mark that is
        cut from the text is no power."""
        raised = _producers().raised(self.document)
        for view in self.blocks():
            spans = raised.get(view.index, ())
            if spans:
                cut = view.cut()
                spans = [(s, e) for s, e in spans if not any(a < e and s < b for a, b in cut)]
                view = view.standing_in(_producers().superscripts(view.block.text, spans))
            yield view

    def block(self, index: int) -> BlockView:
        """The block at `index`, whatever its kind."""
        return BlockView(self, index, self.document.blocks[index].text, None)

    def whole(
        self, kind: Unread, regardless: bool = False
    ) -> Mapping[int, tuple[tuple[int, int], ...]]:
        """The spans of a kind found for the whole document, by block; with `regardless`,
        found as with its switch on."""
        return MappingProxyType(self._found(kind, regardless))

    def _found(self, kind: Unread, regardless: bool) -> dict[int, tuple[tuple[int, int], ...]]:
        category = _KINDS[kind].category
        if regardless and category in self.context.switched_off:
            if kind not in self._regardless:
                switched_off = self.context.switched_off - {category}
                context = replace(self.context, switched_off=switched_off)
                self._regardless[kind] = _whole_document(self.document, context)[kind]
            return self._regardless[kind]
        if self._whole is None and kind is Unread.HIDDEN_RUNS and self._hidden_alone:
            if self._hidden is None:
                found = _producers().hidden(self.document, self.context)
                self._hidden = {index: tuple(spans) for index, spans in found.items()}
            return self._hidden
        if self._whole is None:
            self._whole = _whole_document(self.document, self.context)
        return self._whole[kind]


class BlockView:
    """One block as a second run reads it for one step: `read` is the text the step's rules
    see, without the unread spans of its row's view (`name`, None for its blocks' view), and
    `printed` the block's text or the same-length stand-in the step gave for it."""

    def __init__(self, run: SecondRun, index: int, printed: str, name: str | None) -> None:
        self._run = run
        self.index = index
        self.block = run.document.blocks[index]
        self.printed = printed
        self.name = name
        self._made_here: _Made | None = None
        self._removed_by: dict[str, tuple[tuple[int, int], ...]] = {}

    @property
    def read(self) -> str:
        return self._here().read

    @property
    def kept(self) -> tuple[int, ...]:
        """Where each character of `read` stands in the printed text, with one more entry for
        its end: for the citations step, which holds two views of a block at once and maps its
        results through its own replacements."""
        return tuple(self._here().kept)

    def edits(self, rules: Callable[[str], Iterable[Edit]]) -> list[Edit]:
        """The edits `rules` make in `read`, on the printed text, each result in its pieces."""
        return [piece for pieces in self.pieces(rules) for piece in pieces]

    def pieces(self, rules: Callable[[str], Iterable[Edit]]) -> list[tuple[Edit, ...]]:
        """The edits `rules` make in `read`, each on the printed text in its pieces, kept
        together, so a step can accept or drop them as one (#567). A result over a cut kind
        comes back in the pieces beside it, the first with its replacement, the others
        removed with its reason; one over an absorbed kind takes it in."""
        made = self._here()
        return [made.placed(edit, self.index) for edit in rules(made.read)]

    def printed_span(self, start: int, end: int) -> tuple[int, int]:
        """Where the text from `start` to `end` of `read` stands in the printed text, from
        its first character to its last, with all that is left out between them: the spot
        of a doubt, which is named on the printed text (#1653)."""
        made = self._here()
        if not 0 <= start <= end <= len(made.read):
            raise ValueError(f"a span outside the text read: {start} to {end}")
        first = made.kept[start]
        return first, made.kept[end - 1] + 1 if end > start else first

    def standing_in(self, printed: str) -> BlockView:
        """This view with `printed` read in place of the block's text: a same-length stand-in
        the step reads instead ("10⁴" for a raised "4", #576)."""
        if len(printed) != len(self.block.text):
            raise ValueError("a stand-in for a block's text has the text's length")
        return BlockView(self._run, self.index, printed, self.name)

    def through(self, name: str) -> BlockView:
        """The same block read through another set its step's row names."""
        if name not in self._run.row.sets:
            raise UnreadError(f'the row of "{self._run.step}" names no set "{name}"')
        return BlockView(self._run, self.index, self.printed, name)

    def unread(self, kind: Unread) -> tuple[tuple[int, int], ...]:
        """The spans of `kind` this view reads through, on the printed text, in the order
        found: links and the citation guess in the text without the kinds left out before
        them, the accents on the whole printed text."""
        if all(read.kind != kind for read in self._entries()):
            raise UnreadError(f'the view of "{self._run.step}" reads through no "{kind}"')
        return tuple(self._here().by_kind[kind])

    def cut(self) -> tuple[tuple[int, int], ...]:
        """The spans of every kind this view cuts results around, on the printed text, in
        order: what a step's stand-in for the block leaves as printed, as a second run no
        longer sees it (a raised mark is no power, #576)."""
        if self._made_here is not None:
            return tuple(self._made_here.cut)
        return tuple(sorted(self._spans(self._entries()).cut))  # without reading the text

    def takes(self, step: str, pieces: Iterable[Edit]) -> bool:
        """True if what `step` removes, found in that step's own view of this block, claims
        the text of any of `pieces` as the runner judges it: an overlap, or the same
        position for two empty spans."""
        asked = self._run.row.views.get(step)
        if asked is None:
            raise UnreadError(f'the row of "{self._run.step}" names no view of "{step}"')
        if step not in self._removed_by:
            other = BlockView(self._run, self.index, self.block.text, None)
            found = other._spans((*rows()[step].reads, asked)).by_kind[asked.kind]
            self._removed_by[step] = tuple(found)
        removed = self._removed_by[step]
        return any(_claims(span, piece.span) for piece in pieces for span in removed)

    def _entries(self) -> tuple[Read, ...]:
        row = self._run.row
        return row.reads if self.name is None else row.sets[self.name]

    def _here(self) -> _Made:
        if self._made_here is None:
            self._made_here = self._made(self._entries())
        return self._made_here

    def _made(self, entries: Sequence[Read]) -> _Made:
        text = self.printed
        spans = self._spans(entries)
        if spans.without is not None and not spans.absorb:
            # a kind left in was found in this very text (the citations step's links)
            read, kept_end = spans.without
            accent_at = {end: start for start, end in spans.joined}
            return _Made(read, kept_end, sorted(spans.cut), accent_at, dict(spans.by_kind))
        skipped = frozenset(at for start, end in spans.removed for at in range(start, end))
        kept = _kept(text, skipped, spans.absorb)
        found: dict[str, Iterable[tuple[int, int]]] = dict(spans.by_kind)
        if spans.absorb:
            found[Unread.CLEAN_UP] = _LeftOut(len(text), kept, skipped)
        read = text if len(kept) == len(text) else "".join(text[at] for at in kept)
        accent_at = {end: start for start, end in spans.joined}
        return _Made(read, [*kept, len(text)], sorted(spans.cut), accent_at, found)

    def _spans(self, entries: Sequence[Read]) -> _Spans:
        run, text = self._run, self.printed
        context = run.context
        removed: list[tuple[int, int]] = []
        cut: list[tuple[int, int]] = []
        joined: list[tuple[int, int]] = []
        by_kind: dict[str, list[tuple[int, int]]] = {}
        before: list[tuple[int, int]] | None = None  # the cut spans an apart span goes with
        without: tuple[str, list[int]] | None = None
        without_at = -1
        absorb = False
        for read in entries:
            kind = _KINDS[read.kind]
            if read.apart:
                before = list(cut)
            spans: Sequence[tuple[int, int]] = ()
            if not read.regardless and kind.category in context.switched_off:
                pass
            elif read.kind is Unread.CLEAN_UP:
                absorb = True
            elif kind.whole_document:
                spans = run._found(read.kind, read.regardless).get(self.index, ())
            elif read.kind in (Unread.LINKS, Unread.CITATION_GUESS):
                seen, kept = without = _read_without(text, removed)
                without_at = len(removed)
                language = _language(context.language, kind.by_tag or read.whole_tag)
                editions = read.kind is Unread.CITATION_GUESS and run.editions
                spans = [
                    (kept[start], kept[end - 1] + 1 if end > start else kept[start])
                    for start, end in unread_in(
                        read.kind,
                        seen,
                        language,
                        self.block.kind,
                        self.block.label,
                        editions=editions,
                    )
                ]
            else:
                language = _language(context.language, kind.by_tag or read.whole_tag)
                asked = (read.kind, text, language)
                if asked not in run._in_text:
                    run._in_text[asked] = unread_in(read.kind, text, language)
                spans = run._in_text[asked]
            if before and spans and not read.left_in:
                spans = [s for s in spans if not any(a < s[1] and s[0] < b for a, b in before)]
            by_kind.setdefault(read.kind, []).extend(spans)
            if read.left_in:
                continue
            removed += spans
            if kind.placement is Placement.CUT:
                cut += spans
            elif kind.placement is Placement.WITH_LETTER:
                joined += spans
        # the text read without what is removed, where a kind found in it left nothing more out
        read_without = without if without_at == len(removed) else None
        return _Spans(removed, cut, joined, by_kind, absorb, read_without)


@dataclass(frozen=True)
class _Spans:
    """The unread spans of a view's kinds on the printed text, before its text is read: all
    it leaves out, those it cuts results around, the accents that go with the letter after
    them, the spans of each kind, and whether it absorbs the clean-up characters."""

    removed: Sequence[tuple[int, int]]
    cut: Sequence[tuple[int, int]]
    joined: Sequence[tuple[int, int]]
    by_kind: Mapping[str, Sequence[tuple[int, int]]]
    absorb: bool
    without: tuple[str, list[int]] | None = None


@dataclass(frozen=True)
class _Made:
    """A view's text, where each of its characters stands in the printed text (one more
    entry for its end), the cut spans in order, where an accent that goes with the letter
    after it starts (by where it ends), and the spans of each kind."""

    read: str
    kept: Sequence[int]
    cut: Sequence[tuple[int, int]]
    accent_at: Mapping[int, int]
    by_kind: Mapping[str, Iterable[tuple[int, int]]]

    def placed(self, edit: Edit, index: int) -> tuple[Edit, ...]:
        """`edit`, made on `read`, on the printed text in its pieces (`Placement`)."""
        span = edit.span
        if span.block != index or not 0 <= span.start <= span.end <= len(self.read):
            raise ValueError(f"an edit outside the text handed to the rules: {edit!r}")
        if edit.kind not in (EditKind.REPLACE, EditKind.REMOVE):
            raise ValueError(f"only replace and remove edits can be put back, got {edit!r}")
        if self.kept[-1] == len(self.read):
            return (edit,)  # nothing left out: the text read is the printed text
        start = self.kept[span.start]
        end = self.kept[span.end - 1] + 1 if span.end > span.start else start
        accent_at = self.accent_at
        placed = []
        pieces = _pieces(start, end, self.cut)
        if (
            len(pieces) > 1
            and pieces[-1] == (end - 1, end)
            and self.read[span.end - 1] == " "
            and edit.replacement.endswith(" ")
        ):
            # the space the words end with stays printed beyond what is left out: the step alone
            # leaves the accent of "A⇒¨ where" before it, no "¨where" (#2860)
            pieces.pop()
            edit = replace(edit, replacement=edit.replacement[:-1])
        for number, (piece_start, piece_end) in enumerate(pieces):
            if piece_start in accent_at:
                at = accent_at[piece_start]
                piece_start, piece_end = at, piece_end if piece_end > piece_start else at
            where = Span(index, piece_start, piece_end)
            if number == 0:
                placed.append(replace(edit, span=where))
            else:
                placed.append(Edit(where, EditKind.REMOVE, edit.reason, edit.step))
        return tuple(placed)


def _pieces(start: int, end: int, cut: Sequence[tuple[int, int]]) -> list[tuple[int, int]]:
    """The span from `start` to `end` in the pieces beside the `cut` spans (in order) inside
    it. Overlapping, nested or touching cut spans need no joining: one that ends where the
    piece under way starts or before is passed over, one that starts before it and ends after
    moves that start to its end, so no piece overlaps one, and one that starts where the piece
    does adds no empty piece (#1584)."""
    pieces, at = [], start
    for cut_start, cut_end in cut:
        if start <= cut_start < cut_end <= end and cut_end > at:
            if cut_start > at:
                pieces.append((at, cut_start))
            at = cut_end
    if at < end or not pieces:
        pieces.append((at, end))
    return pieces


def _claims(span: tuple[int, int], piece: Span) -> bool:
    start, end = span
    if start == end == piece.start == piece.end:
        return True
    return start < piece.end and piece.start < end


def _language(tag: str, whole: bool) -> str:
    return tag if whole else tag.split("-", 1)[0].lower()


def _read_without(text: str, removed: Sequence[tuple[int, int]]) -> tuple[str, list[int]]:
    skipped = frozenset(at for start, end in removed for at in range(start, end))
    kept = _kept(text, skipped, absorb=False)
    return "".join(text[at] for at in kept), [*kept, len(text)]


def _kept(text: str, skipped: frozenset[int], absorb: bool) -> list[int]:
    """Where each character a second run reads stands in `text`: not in `skipped`, and with
    `absorb` none of the characters the Unicode step removes last (D-150). A soft hyphen or a
    zero-width space inside "3:\u00ad4", or a stray accent in "x <¯ 3", would otherwise hide
    what a second run, after the clean-up, finds. A stray accent is judged by what is read
    beside it, as `characters.is_stray` judges it, without the readings of other steps."""
    producers = _producers() if absorb else None
    if producers is None or producers.may_go.search(text) is None:  # most texts (#3020)
        every = range(len(text))
        return [at for at in every if at not in skipped] if skipped else list(every)
    invisible, soft_hyphen, is_stray = (
        producers.invisible,
        producers.soft_hyphen,
        producers.is_stray,
    )
    kept: list[int] = []
    at = 0
    while at < len(text):
        char = text[at]
        if at in skipped or char in invisible:
            at += 1
        elif char == soft_hyphen:
            at += 2 if text[at + 1 : at + 2] == "\n" else 1
        else:
            kept.append(at)
            at += 1
    accents = producers.accents

    def before(n: int) -> str:
        # past the accents right before it, which are not read or stand with it on its
        # letter (#1350)
        while n > 0 and text[kept[n - 1]] in accents:
            n -= 1
        return text[kept[n - 1]] if n else ""

    def after(n: int) -> str:
        if n >= len(kept) - 1:
            return ""
        read = text[kept[n + 1]]
        # an accent after it joins the letter after that one, unless a removal stands
        # between them, across which no accent joins a letter (#1329)
        if read in accents and n + 2 < len(kept) and _together(kept[n : n + 3], skipped):
            read += text[kept[n + 2]]
        return read

    return [
        at
        for n, at in enumerate(kept)
        if text[at] not in accents or not is_stray(text, at, before(n), after(n))
    ]


def _together(positions: Sequence[int], skipped: frozenset[int]) -> bool:
    """True if nothing another step removes stands between the `positions`."""
    return not any(at in skipped for at in range(positions[0] + 1, positions[-1]))


def _left_out(
    length: int, kept: Sequence[int], skipped: frozenset[int]
) -> tuple[tuple[int, int], ...]:
    """The characters neither kept nor in `skipped`, one span each, in order."""
    read = set(kept)
    return tuple((at, at + 1) for at in range(length) if at not in read and at not in skipped)


class _LeftOut:
    """`_left_out`, found only when asked: a step that reads through the clean-up characters
    rarely asks where they are."""

    def __init__(self, length: int, kept: Sequence[int], skipped: frozenset[int]) -> None:
        self._args = (length, kept, skipped)

    def __iter__(self) -> Iterator[tuple[int, int]]:
        return iter(_left_out(*self._args))


@lru_cache(maxsize=256)
def _links(
    text: str, block_kind: BlockKind, label: str, language: str
) -> tuple[tuple[int, int], ...]:
    return tuple(_producers().links(text, block_kind, label, language))


@lru_cache(maxsize=256)
def _guess(text: str, language: str, editions: bool) -> tuple[tuple[int, int], ...]:
    # read as the citations step reads a block, without the lone accents the Unicode step
    # drops (#127), an accent it joins taken with its letter (#1329); both judged on the text
    # alone, as the readings that judge them otherwise ask the guess in turn (#1510)
    producers = _producers()
    joined = producers.joined(text, None)
    read, kept = _read_without(text, sorted([*producers.dropped(text, None), *joined]))
    links = unread_in(Unread.LINKS, read, language)
    accent_at = {end: start for start, end in joined}
    removals = []
    for start, end in producers.guess(read, links, language, editions):
        first = kept[start]
        last = kept[end - 1] + 1 if end > start else first
        removals.append((accent_at.get(first, first), last))
    return tuple(removals)


def _whole_document(
    document: Document, context: StepContext
) -> dict[str, dict[int, tuple[tuple[int, int], ...]]]:
    found = _producers().marks(document, context)
    names = (
        Unread.FOOTNOTE_MARKS,
        Unread.HIDDEN_RUNS,
        Unread.AFFILIATION_MARKS,
        Unread.SUPERSCRIPT_CITATIONS,
        Unread.BACK_LINKS,
        Unread.NOTE_LABELS,
    )
    return {
        name: {index: tuple(spans) for index, spans in by_block.items()}
        for name, by_block in zip(names, found, strict=True)
    }


@dataclass(frozen=True)
class _Producers:
    prose: Callable[[Block, StepContext], bool]
    marks: Callable[[Document, StepContext], tuple[dict[int, list[tuple[int, int]]], ...]]
    hidden: Callable[[Document, StepContext], dict[int, list[tuple[int, int]]]]
    # without a language, judged without other steps' readings
    dropped: Callable[[str, str | None], list[tuple[int, int]]]
    joined: Callable[[str, str | None], list[tuple[int, int]]]
    links: Callable[[str, BlockKind, str, str], list[tuple[int, int]]]
    # the guess's rules, on its text as read, with the links the links step removes there
    # and the document's edition signal
    guess: Callable[[str, Sequence[tuple[int, int]], str, bool], list[tuple[int, int]]]
    signal: Callable[[Document], bool]
    invisible: frozenset[str]
    soft_hyphen: str
    accents: frozenset[str]
    may_go: re.Pattern[str]  # any character of these three kinds
    is_stray: Callable[[str, int, str, str], bool]
    raised: Callable[[Document], dict[int, list[tuple[int, int]]]]
    superscripts: Callable[[str, Iterable[tuple[int, int]]], str]


@cache
def _producers() -> _Producers:
    # the step modules import this one: the finders of unread spans are reached once every
    # step module is loaded, as the readings' are (`_finders`)
    from sci2audio.textprep import characters, citations, footnotes, furniture, links, placeholders

    return _Producers(
        prose=placeholders.read_as_prose,
        marks=footnotes.marks_by_kind,
        hidden=furniture.hidden_removals,
        dropped=characters.dropped_accents,
        joined=characters.joined_accents,
        links=links.link_removals,
        guess=citations.citation_removals,
        signal=citations.edition_signal,
        invisible=characters.INVISIBLE,
        soft_hyphen=characters.SOFT_HYPHEN,
        accents=frozenset(characters.ACCENTS),
        may_go=characters.MAY_GO,
        is_stray=characters.is_stray,
        raised=footnotes.raised_exponents,
        superscripts=footnotes.as_superscripts,
    )
