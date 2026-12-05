"""Doubts: what a text step reports beside its edits where its rule cannot be sure (#1645).

A rule that cannot tell two readings apart from the letters alone ("(Sommer, 2019)": a
source or a season) still decides, as it always did, and says so in a `Doubt`: the spot,
one question, the readings it could take (`Option`) and the one it took by itself (`rule`).
A doubt changes nothing: the edits are the rule's own. Only a run whose `StepContext`
carries a choice for the doubt's id makes the rule emit the edits of that option instead,
so the rule stays the one place that knows how a reading is said.

A doubt's id is made of the printed text's offsets and never of a choice, so the same spot
has the same id in the run that asks and in the run that applies the answer.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise

from sci2audio.core import Document, Edit, Span

MAX_OPTIONS = 4  # the most readings one doubt may offer


@dataclass(frozen=True)
class Option:
    """One reading a doubt offers."""

    id: str  # "a".."d", unique in its doubt, in a stable order
    label: str  # written by the rule, e.g. "a citation of a source"


@dataclass(frozen=True)
class Doubt:
    """A spot where a step's rule is not sure which of its readings is meant."""

    id: str  # f"{step}:{kind}:{block}:{start}-{end}" on the printed text
    step: str
    kind: str  # what the doubt is about, e.g. "citation-or-date"
    span: Span  # non-empty, printed; holds every edit of the step that differs by option
    question: str  # written by the rule, one sentence
    options: tuple[Option, ...]  # 2 to MAX_OPTIONS
    rule: str  # the id of the option the rule takes by itself

    def __post_init__(self) -> None:
        if not 2 <= len(self.options) <= MAX_OPTIONS:
            raise ValueError(
                f"a doubt needs 2 to {MAX_OPTIONS} options, got {len(self.options)} ({self.id})"
            )
        ids = [option.id for option in self.options]
        if len(set(ids)) != len(ids):
            raise ValueError(f"a doubt names an option id twice: {ids} ({self.id})")
        if self.rule not in ids:
            raise ValueError(
                f"a doubt's rule must be one of its options {ids}, got {self.rule!r} ({self.id})"
            )
        if not self.question.strip():
            raise ValueError(f"a doubt needs a question ({self.id})")
        if not all(option.label.strip() for option in self.options):
            raise ValueError(f"every option of a doubt needs a label ({self.id})")
        if self.span.start >= self.span.end:
            raise ValueError(f"a doubt's span may not be empty, got {self.span} ({self.id})")
        wanted = doubt_id(self.step, self.kind, self.span)
        if self.id != wanted:
            raise ValueError(f"a doubt's id must be {wanted!r}, got {self.id!r}")

    def offers(self, option: str) -> bool:
        """True if `option` is the id of one of this doubt's options."""
        return any(option == offered.id for offered in self.options)


def doubt_id(step: str, kind: str, span: Span) -> str:
    """The id of a step's doubt of this kind over this span of the printed text."""
    return f"{step}:{kind}:{span.block}:{span.start}-{span.end}"


def choices_moved(
    choices: Sequence[tuple[str, str]], places: Mapping[int, Sequence[int]]
) -> tuple[tuple[str, str], ...]:
    """The choices (doubt id, option id) of a document for a smaller one made of some of its
    blocks: `places` gives each block's positions there, by its position in the document. A
    choice whose doubt id names no block in `places` is left out, as is an id that names no
    block at all; the pairs come sorted, as `StepContext.choices` keeps them."""
    moved = []
    for doubt, option in choices:
        head, _, rest = doubt.rpartition(":")
        head, _, block = head.rpartition(":")
        if not head or not block.isdigit():
            continue
        moved.extend((f"{head}:{place}:{rest}", option) for place in places.get(int(block), ()))
    return tuple(sorted(moved))


@dataclass(frozen=True)
class Findings:
    """What a step reports for a document: its edits, and the doubts beside them."""

    edits: list[Edit]
    doubts: tuple[Doubt, ...] = ()


def check_doubts(document: Document, doubts: Sequence[object], step: str) -> tuple[Doubt, ...]:
    """The doubts of one step in document order; raise ValueError unless each names the
    step, lies inside its block and overlaps no other of them."""
    checked: list[Doubt] = []
    for doubt in doubts:
        if not isinstance(doubt, Doubt):
            raise ValueError(f"doubts must be Doubt records, got {type(doubt).__name__}")
        if doubt.step != step:
            raise ValueError(f"a doubt names step {doubt.step!r}, not {step!r}")
        span = doubt.span
        if not 0 <= span.block < len(document.blocks) or span.end > len(
            document.blocks[span.block].text
        ):
            raise ValueError(f"a doubt's span {span} is outside its block ({doubt.id})")
        checked.append(doubt)
    checked.sort(key=lambda doubt: (doubt.span.block, doubt.span.start, doubt.span.end))
    for before, after in pairwise(checked):
        if before.span.block == after.span.block and after.span.start < before.span.end:
            raise ValueError(f"two doubts of a step overlap: {before.id} and {after.id}")
    return tuple(checked)
