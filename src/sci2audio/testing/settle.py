"""The settle check (#1522, spec #1515): what a second round of the text steps would change.

Every built-in step proposes its edits on the printed text (D-57) and reads a block as a
second run would only as far as the view module (`textprep.readings`) predicts what the other
steps do. This check measures how far that prediction is from what they did: after one round
over a document, each step reads every block with the edits the other steps accepted applied
(removals cut out, replacements shown as their words) and proposes its edits again. Wherever
its edits there differ from its own accepted edits of the first round, a second round would
change the block: a disagreement, with its block, its span on the printed text, the step,
and the other steps involved. A step reads its own text as printed, so what it would read
differently over its own words (#1355) is a second run's question (`scripts/second_run.py`),
not this one's.

A step's view is the script of the other steps' accepted edits (`core.apply_edits`), and
positions go between it and the printed text through that script's pieces, each of which
names the printed span it stands for, as read-along and `textprep.read_over` map them: no
second "read without, map back" mapping beside the view module's. The lines keep their ids,
boxes and run tags where their text is kept, so marks, hidden runs, inline code and raised
exponents read as in the first round.

A measurement for tests, the script beside `scripts/second_run.py` and the corpus benchmark:
nothing in the program calls it, and it changes no output. Its numbers decide whether the
runner should build views in rounds ("settled views", #1515), which it does not do.
"""

from __future__ import annotations

import bisect
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from time import perf_counter

from sci2audio.core import (
    Block,
    Document,
    Edit,
    EditKind,
    Part,
    ScriptPiece,
    Span,
    TextLine,
    TextRun,
    apply_edits,
)
from sci2audio.testing.documents import _rebuilt_label
from sci2audio.textprep import (
    BUILT_IN_STEPS,
    DEFAULT_SWITCHED_OFF,
    PAUSE_MARK,
    Category,
    Stage,
    StepContext,
    StepRun,
    TextStep,
    run_steps,
)


@dataclass(frozen=True)
class Disagreement:
    """Where a step's edits on its view of a block differ from its first-round edits: the
    span on the printed text, what the step read there in the first round (`was`) and what it
    would read in a second round (`would_be`), both over its view, and the other steps
    involved (`others`): those whose accepted edits, applied alone, make the step disagree
    there too, which may stand in another block (a note the links step empties, a reference
    list the reference-list step removes); where no one step does, those whose edits in the
    block touch or overlap the span, else lie nearest to it."""

    step: str
    others: tuple[str, ...]
    span: Span
    was: str
    would_be: str

    @property
    def block(self) -> int:
        return self.span.block


@dataclass(frozen=True)
class SettleReport:
    """What a second round would change in one document, and what each round cost.

    `blocks` counts the document's blocks, `steps` the steps checked, `first_round` and
    `extra_round` are seconds: the first round is the runner over the document, the extra
    round is building every step's view and running the step on it. `problems` names a step
    that failed on its view; it is not compared."""

    disagreements: tuple[Disagreement, ...]
    blocks: int
    steps: tuple[str, ...]
    first_round: float
    extra_round: float
    problems: tuple[str, ...] = ()

    @property
    def changed_blocks(self) -> frozenset[int]:
        """The blocks a second round would change."""
        return frozenset(found.block for found in self.disagreements)

    def pairs(self) -> Counter[tuple[str, str]]:
        """How often each step disagrees beside each other step: (the step that would read
        differently, another step involved; "" where none is found)."""
        return Counter(
            (found.step, other) for found in self.disagreements for other in found.others or ("",)
        )


def settle_check(
    document: Document,
    context: StepContext,
    steps: Sequence[TextStep] = BUILT_IN_STEPS,
    switched_off: Collection[Category] = DEFAULT_SWITCHED_OFF,
) -> SettleReport:
    """Run the steps over `document` once, then each step again over its view of the blocks
    built from the edits the other steps accepted, and report where its edits would differ.

    Steps of a switched-off category, or not handling the job's language, change nothing and
    are not checked; nor are move steps, whose moves read no text: they place a note by the
    marks the other steps remove, and change no block's reading. A block another step's
    block edit takes is not compared: the runner gives it no further edit (D-105).
    """
    started = perf_counter()
    first = run_steps(document, context, steps, switched_off, strict=True)
    first_round = perf_counter() - started
    stage = {step.id: step.stage for step in steps}
    claimed = {
        edit.span.block: edit.step for edit in first.accepted if stage[edit.step] is Stage.BLOCK
    }
    checked = [
        step
        for step in steps
        if step.handles(context.language)
        and step.category not in switched_off
        and step.stage is not Stage.MOVE
    ]
    by_step: dict[str, list[Edit]] = {}
    for edit in first.accepted:
        if edit.kind is not EditKind.MOVE:
            by_step.setdefault(edit.step, []).append(edit)
    extra_round = 0.0
    found: list[Disagreement] = []
    problems: list[str] = []
    for step in checked:
        started = perf_counter()
        others = [edit for other, edits in by_step.items() if other != step.id for edit in edits]
        view = _View(document, others)
        second = run_steps(view.document, context, [step], switched_off)
        extra_round += perf_counter() - started
        if second.problems:
            problems += [f"{problem.step}: {problem.message}" for problem in second.problems]
            continue
        mine = _compared(step.id, first, second, view, claimed)
        if mine:
            alone = {other: edits for other, edits in by_step.items() if other != step.id}
            mine = _attributed(step, mine, first, alone, context, switched_off, claimed)
        found += mine
    return SettleReport(
        tuple(found),
        len(document.blocks),
        tuple(step.id for step in checked),
        first_round,
        extra_round,
        tuple(problems),
    )


def _attributed(
    step: TextStep,
    found: Sequence[Disagreement],
    first: StepRun,
    alone: Mapping[str, Sequence[Edit]],
    context: StepContext,
    switched_off: Collection[Category],
    claimed: Mapping[int, str],
) -> list[Disagreement]:
    """The disagreements with the other steps that cause them: each other step's accepted
    edits applied alone, the step run again, and the steps whose view makes it disagree at a
    span that touches or overlaps the disagreement's. Not timed: the measurement of a second
    round is the round itself, this is only its explanation."""
    caused: dict[str, list[Span]] = {}
    for other, edits in alone.items():
        view = _View(first.document, edits)
        second = run_steps(view.document, context, [step], switched_off)
        if not second.problems:
            spans = [each.span for each in _compared(step.id, first, second, view, claimed)]
            caused[other] = spans
    attributed = []
    for each in found:
        causes = tuple(
            other
            for other, spans in caused.items()
            if any(_touch(span, each.span) for span in spans)
        )
        attributed.append(replace(each, others=causes) if causes else each)
    return attributed


def _touch(a: Span, b: Span) -> bool:
    return a.block == b.block and a.start <= b.end and b.start <= a.end


def _compared(
    step: str, first: StepRun, second: StepRun, view: _View, claimed: Mapping[int, str]
) -> list[Disagreement]:
    """The step's disagreements: its first-round accepted edits, put on its view, against the
    edits it makes on the view, block by block, the differing ones joined where they touch."""
    was: dict[int, set[_Key]] = {}
    for edit in first.accepted:
        if edit.step == step:
            was.setdefault(edit.span.block, set()).add(view.key(edit))
    now: dict[int, set[_Key]] = {}
    for edit in second.accepted:
        now.setdefault(edit.span.block, set()).add(_key(edit))
    found = []
    for block in sorted(was.keys() | now.keys()):
        if claimed.get(block, step) != step:
            continue
        before, after = was.get(block, set()), now.get(block, set())
        for start, end in _joined(before ^ after):
            found.append(
                Disagreement(
                    step,
                    view.near(block, start, end),
                    view.printed(block, start, end),
                    view.read(block, start, end, before),
                    view.read(block, start, end, after),
                )
            )
    return found


@dataclass(frozen=True, order=True)
class _Key:
    """An edit of the step being checked, on its view of a block."""

    start: int
    end: int
    kind: EditKind
    replacement: str


def _key(edit: Edit) -> _Key:
    return _Key(edit.span.start, edit.span.end, edit.kind, edit.replacement)


def _joined(keys: Iterable[_Key]) -> list[tuple[int, int]]:
    """The keys' spans, those that overlap or touch joined."""
    spans: list[list[int]] = []
    for key in sorted(keys):
        if spans and key.start <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], key.end)
        else:
            spans.append([key.start, key.end])
    return [(start, end) for start, end in spans]


@dataclass(frozen=True)
class _Piece:
    """A script piece of the view, where its text starts in the view's block text (`at`),
    whether it is printed text kept, and the other step's edit it comes from."""

    piece: ScriptPiece
    at: int
    kept: bool
    edit: Edit | None

    @property
    def start(self) -> int:
        return self.piece.span.start

    @property
    def end(self) -> int:
        return self.piece.span.end

    @property
    def stop(self) -> int:
        return self.at + len(self.piece.text)


@dataclass
class _View:
    """One step's view of a document: every block read with the other steps' accepted edits
    (`others`) applied, as a document the step can run on."""

    original: Document
    others: Sequence[Edit]
    pieces: dict[int, list[_Piece]] = field(init=False)
    document: Document = field(init=False)

    def __post_init__(self) -> None:
        by_span = {(edit.span.block, edit.span.start, edit.span.end): edit for edit in self.others}
        edited = {edit.span.block for edit in self.others}
        self.pieces = {}
        for piece in apply_edits(self.original, self.others):
            block = piece.span.block
            own = self.pieces.setdefault(block, [])
            at = own[-1].stop if own else 0
            printed = self.original.blocks[block].text[piece.span.start : piece.span.end]
            kept = not piece.pause and piece.text == printed
            span = (block, piece.span.start, piece.span.end)
            own.append(_Piece(piece, at, kept, None if kept else by_span.get(span)))
        self.document = self._made(edited)

    # ---- positions between the printed text and the view --------------------------------

    def key(self, edit: Edit) -> _Key:
        """A first-round edit of the step on the view. The step's accepted edits never
        overlap the others', so their ends fall on kept text or between pieces."""
        block, length = edit.span.block, len(self.original.blocks[edit.span.block].text)
        if edit.span.start == 0 and edit.span.end == length and length:
            return _Key(0, self._length(block), edit.kind, edit.replacement)
        start = self.at(block, edit.span.start, after=True)
        end = max(start, self.at(block, edit.span.end, after=False))
        return _Key(start, end, edit.kind, edit.replacement)

    def at(self, block: int, position: int, *, after: bool) -> int:
        """Where a printed position stands in the view: past an insertion there for the
        start of a span (`after`), before it for an end."""
        found = []
        pieces = self.pieces.get(block, [])
        for piece in pieces:
            if piece.start <= position <= piece.end:
                if piece.kept:
                    found.append(piece.at + position - piece.start)
                else:
                    if position == piece.start:
                        found.append(piece.at)
                    if position == piece.end:
                        found.append(piece.stop)
        if not found:  # in removed text
            return next((p.at for p in pieces if p.start >= position), self._length(block))
        return max(found) if after else min(found)

    def printed(self, block: int, start: int, end: int) -> Span:
        """The printed span a span of the view stands for; words of another step's edit
        stand for that edit's whole span."""
        first = self._printed_at(block, start, after=True)
        return Span(block, first, max(first, self._printed_at(block, end, after=False)))

    def _printed_at(self, block: int, position: int, *, after: bool) -> int:
        found = []
        for piece in self.pieces.get(block, []):
            if piece.at <= position <= piece.stop:
                if piece.kept:
                    found.append(piece.start + position - piece.at)
                elif position == piece.at:
                    found.append(piece.start)
                elif position == piece.stop:
                    found.append(piece.end)
                else:  # inside the words of another step's edit
                    found.append(piece.start if after else piece.end)
        if not found:
            return 0 if after else len(self.original.blocks[block].text)
        return max(found) if after else min(found)

    def near(self, block: int, start: int, end: int) -> tuple[str, ...]:
        """The other steps whose accepted edits in the block touch or overlap the view's span
        from `start` to `end`, else those whose edits lie nearest to it."""
        regions = []
        for edit in self.others:
            if edit.span.block != block:
                continue
            low = self.at(block, edit.span.start, after=False)
            high = max(low, self.at(block, edit.span.end, after=True))
            regions.append((max(0, low - end, start - high), edit.span.start, edit.step))
        if not regions:
            return ()
        nearest = min(distance for distance, _, _ in regions)
        return tuple(
            dict.fromkeys(step for distance, _, step in sorted(regions) if distance == nearest)
        )

    def read(self, block: int, start: int, end: int, keys: Iterable[_Key]) -> str:
        """The view's text from `start` to `end` with the edits of the keys inside it applied."""
        text = self.document.blocks[block].text
        read, at = [], start
        for key in sorted(key for key in keys if start <= key.start and key.end <= end):
            read.append(text[at : key.start])
            if key.kind is EditKind.REPLACE:
                read.append(key.replacement)
            elif key.kind is EditKind.PAUSE:
                read.append(PAUSE_MARK)
            elif key.kind is EditKind.ASK:
                read.append(text[key.start : key.end])
            at = key.end
        read.append(text[at:end])
        return "".join(read)

    def _length(self, block: int) -> int:
        pieces = self.pieces.get(block, [])
        return pieces[-1].stop if pieces else 0

    # ---- the view as a document ---------------------------------------------------------

    def _made(self, edited: Collection[int]) -> Document:
        """The document with each edited block's text the view's, its lines rewritten so
        their kept text keeps its runs (tags, sizes, boxes) and another step's words come as
        a plain run where the edit starts in the line. A line left empty keeps its printed
        text, so a step reading the runs passes it over, as it does any line not where its
        part says."""
        items = self.original.content.items()
        lines: dict[str, TextLine] = {}
        blocks: list[Block] = []
        for index, block in enumerate(self.original.blocks):
            if index not in edited:
                blocks.append(block)
                continue
            pieces = self.pieces.get(index, [])
            text = "".join(piece.piece.text for piece in pieces)
            parts, last = [], 0
            for part in block.parts:
                item = items[part.item][1]
                start = None
                if isinstance(item, TextLine) and _in_place(block, part, item):
                    made = _line(block, part.start, item, pieces)
                    if made is not None and text[made[1] :].startswith(made[0].text):
                        lines[item.id] = made[0]
                        start = made[1]
                if start is None:
                    start = self.at(index, part.start, after=True)
                last = max(last, start)
                parts.append(Part(part.item, last))
            label = _rebuilt_label(block, [piece.piece for piece in pieces], text)
            blocks.append(replace(block, text=text, parts=tuple(parts), label=label))
        pages = tuple(
            replace(page, lines=tuple(lines.get(line.id, line) for line in page.lines))
            for page in self.original.content.pages
        )
        content = replace(self.original.content, pages=pages)
        return replace(self.original, content=content, blocks=tuple(blocks))


def _in_place(block: Block, part: Part, line: TextLine) -> bool:
    return block.text[part.start : part.start + len(line.text)] == line.text


def _line(
    block: Block, start: int, line: TextLine, pieces: Sequence[_Piece]
) -> tuple[TextLine, int] | None:
    """The line as the view reads it and where it starts in the view's text, or None if
    nothing of it is left."""
    end = start + len(line.text)
    runs: list[tuple[int, int, TextRun]] = []
    at = start
    for run in line.runs:
        runs.append((at, at + len(run.text), run))
        at += len(run.text)
    starts = [run_start for run_start, _, _ in runs]
    made: list[TextRun] = []
    begins: int | None = None
    for piece in pieces:
        if piece.kept:
            low, high = max(piece.start, start), min(piece.end, end)
            for run_start, run_end, run in runs:
                a, b = max(low, run_start), min(high, run_end)
                if a < b:
                    if begins is None:
                        begins = piece.at + a - piece.start
                    made.append(replace(run, text=block.text[a:b]))
        elif piece.piece.text and start <= piece.start < end:
            run = runs[bisect.bisect_right(starts, piece.start) - 1][2]
            if begins is None:
                begins = piece.at
            made.append(TextRun(piece.piece.text, run.font, run.size, run.bold, run.italic))
    if begins is None:
        return None
    return TextLine(line.id, tuple(made), line.box), begins
