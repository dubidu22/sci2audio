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

This module is internal to text preparation; it is no part of the public text-step interface
(`sci2audio.textprep.api`).
"""

from __future__ import annotations

import bisect
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cache, lru_cache

from sci2audio.core import Block, Document, ScriptPiece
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
    months: tuple[str, ...] = ()  # the month names its dates are read with
    labels: frozenset[str] = frozenset()  # words making a number after them a label: "fig."
    # of the units step: its readings of a unit after a number ("degrees Celsius", "Meter",
    # "square metres", "Quadratmeter") and the words it says for a "1" before one ("ein")
    measures: frozenset[str] = frozenset()
    ones: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Finder:
    """A step's finder ("my readings in this block text, in this language"), the steps whose
    readings it asks for, and the step's words in a language."""

    read: Callable[[str, str], Sequence[Reading]]
    asks: tuple[str, ...] = ()
    words: Callable[[str], Words] = lambda _language: Words()


class ReadingsError(RuntimeError):
    """A step's finder asked for readings its entry in the table does not name."""


class ReadingsLoopError(ReadingsError):
    """A step's readings were asked for while they were being found."""

    def __init__(self, steps: Sequence[str]) -> None:
        self.steps = tuple(steps)
        super().__init__(
            f'the readings of "{self.steps[0]}" ask for themselves: {" → ".join(self.steps)}'
        )


def readings_of(step: str, text: str, language: str) -> tuple[Reading, ...]:
    """The readings of the built-in step `step` in the whole of `text`, in text order."""
    finders = _finders()
    if step not in finders:
        raise ReadingsError(f'no built-in step "{step}" offers readings')
    asking = _asking()
    if step in asking:
        raise ReadingsLoopError([*asking[asking.index(step) :], step])
    if asking and step not in finders[asking[-1]].asks:
        raise ReadingsError(
            f'the readings of "{asking[-1]}" ask for those of "{step}", which their entry in '
            "the readings table does not name"
        )
    asking.append(step)
    try:
        return _read(step, text, language)
    finally:
        asking.pop()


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
) -> list[str]:
    """Each (block, name) with the name as the built-in inline steps read it in that block,
    with the job's language and switches: a caption's label in its caption, as a second run
    names the figure by the caption's reading (#374, #370), or a formula's name in its own
    notice ("Formel 3 Punkt 2", #362). The blocks are read on their own, in a small document
    of them (a caption with the placeholder it describes). A name a replacement runs past,
    or one the steps leave out, keeps its printed form (D-707); with `printed_if_left_out`
    False, one the steps leave out reads "" (a figure's alt text that is only a link, #464)."""
    if not wanted:
        return []
    # the step table imports every step module, and those import this one
    from sci2audio.textprep.registry import BUILT_IN_STEPS
    from sci2audio.textprep.runner import run_steps

    blocks: list[Block] = []
    where = []
    described: dict[int, int] = {}  # a described placeholder's index here, by its own
    for block, _ in wanted:
        if (target := block.describes) is not None:
            if target not in described:
                described[target] = len(blocks)
                blocks.append(document.blocks[target])
            block = replace(block, describes=described[target])
        where.append(len(blocks))
        blocks.append(block)
    used = {part.item for block in blocks for part in block.parts}
    pages = tuple(
        replace(
            page,
            lines=tuple(line for line in page.lines if line.id in used),
            pictures=tuple(picture for picture in page.pictures if picture.id in used),
            drawings=tuple(drawing for drawing in page.drawings if drawing.id in used),
            order=tuple(item for item in page.order if item in used),
        )
        for page in document.content.pages
    )
    content = replace(document.content, pages=pages, outline=())
    small = replace(document, content=content, blocks=tuple(blocks), sections=())
    inline = [step for step in BUILT_IN_STEPS if step.stage is Stage.INLINE]
    script = run_steps(small, context, inline, context.switched_off).script()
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
def _read(step: str, text: str, language: str) -> tuple[Reading, ...]:
    return tuple(_finders()[step].read(text, language))


@cache
def _finders() -> dict[str, Finder]:
    # the steps import this module to ask for readings, so their finders can only be
    # reached once every step module is loaded: the one local import of step modules here
    from sci2audio.textprep import abbreviations, numbers, statistics, units

    return {
        # the units step asks where citations go, which asks whether an abbreviation before
        # one reads its full stop ("z.B.(Müller, 2019)00X", #1329)
        "units": Finder(
            units.find_readings, asks=("statistics", "abbreviations"), words=units.words
        ),
        # a finder sees one block's text, no document: in a document that names a derivation
        # the statistics step's edits say "derives" where its readings say "implies", and
        # read a starred arrow its readings leave as printed (#845)
        "statistics": Finder(
            statistics.find_readings, asks=("abbreviations",), words=statistics.words
        ),
        "abbreviations": Finder(abbreviations.find_readings),
        "numbers": Finder(
            numbers.find_readings,
            asks=("units", "statistics", "abbreviations"),
            words=numbers.words,
        ),
    }


_local = threading.local()  # each job's thread asks along its own chain


def _asking() -> list[str]:
    """The steps whose readings are being found in this thread, the first asker first."""
    if not hasattr(_local, "asking"):
        _local.asking = []
    return _local.asking
