"""How often a term the paper defines is said in full (#346, #1703, D-573, design 5.4).

The acronyms step says every use of a defined term in full: it cannot know which blocks
other steps take out, which chapters are chosen or where a note is heard. So the app chooses
after the run, on the run's script: in the chosen chapters, in the order they are read, and
in each chapter in the order the script reads it (`StepRun.read_at`: a footnote where its
mark is), it counts the hearings of each term per scope, a chapter or the audiobook. A
hearing is a use said in full, a definition (the bridge is the paper's own text and is
always read), or the long form written out in the text, in either number and any case. The
first `full_uses` hearings in a scope are said in full; every later use is kept short
(`Status.KEPT_SHORT`) and read as printed, or as the pronunciation list says it ("BERT" as
"Bert", #1704): that reading is an edit of its own beside the use kept short. A term of the
list's [spelled] table, which the voice would say as an ordinary word ("WEIRD"), is never kept
short: it is said in full wherever it can be (spec decision 15 of #346).

What the script does not read counts as nothing: a chapter not chosen, a block or a stretch
another step took out or reads otherwise, inline code, and an edit set aside or switched
off. A long form is counted inside one block only, and the definition's own long form, next
to its bridge, is the definition's one hearing. The choice changes only the status of uses,
so the script after it holds no bracket and no term a second run would say in full again
where the first kept it short.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import replace

from sci2audio.core import ScriptPiece, Span
from sci2audio.textprep.acronyms import AcronymStep, Heard, heard, said_when_kept_short
from sci2audio.textprep.personal import Abbreviation
from sci2audio.textprep.runner import Outcome, Status, StepRun, inline_code
from sci2audio.textprep.wordlists import acronym_list

ACRONYM_SCOPES = ("chapter", "audiobook")  # where hearings are counted
ACRONYM_FULL_USES = range(1, 6)  # how many hearings in a scope are said in full
_GAP = "\0"  # stands for what may not be read as part of a written-out long form


def choose_expansions(
    run: StepRun,
    chapters: Sequence[range],
    full_uses: int = 1,
    scope: str = "chapter",
    *,
    personal: Sequence[Abbreviation] = (),
) -> StepRun:
    """`run` with every use of a defined term past the first `full_uses` hearings in its
    scope kept short. `chapters` are the chosen chapters' blocks, in the order they are read.
    The run itself when no use is said in full; ValueError for a setting out of range."""
    if (
        not isinstance(full_uses, int)
        or isinstance(full_uses, bool)
        or full_uses not in ACRONYM_FULL_USES
    ):
        raise ValueError(f"full_uses must be 1 to 5, got {full_uses!r}")
    if scope not in ACRONYM_SCOPES:
        raise ValueError(f"scope must be one of {', '.join(ACRONYM_SCOPES)}, got {scope!r}")
    document = run.document
    preferences = {entry.short: entry.say for entry in personal if entry.pronunciation}
    frequency = {entry.short: entry.full for entry in personal}
    corrected = {entry.short for entry in personal if entry.source == "document"}
    found: dict[Span, tuple[int, Heard]] = {}
    for number, outcome in enumerate(run.outcomes):
        edit = outcome.edit
        if outcome.status is Status.ACCEPTED and edit.step == AcronymStep.id:
            text = document.blocks[edit.span.block].text
            form = text[edit.span.start : edit.span.end]
            say = preferences.get(form, preferences.get(form.removesuffix("s")))
            said = heard(text, edit, document.language, say)
            # A different paper definition is not a hearing of a correction.
            # The selected long form still counts as written text.
            if said is not None and not (said.definition and said.short in corrected):
                found[edit.span] = (number, said)
    forms: dict[str, set[str]] = {}
    for _, said in found.values():
        if not said.definition:
            forms.setdefault(said.short, set()).update(said.forms)
    if not forms:
        return run
    written = {short: _written(long_forms) for short, long_forms in forms.items()}
    pieces = run.script()
    code = inline_code(document)
    spelled = acronym_list(document.language).spelled
    kept: set[int] = set()
    counts: dict[str, int] = {}
    for chapter in chapters:
        if scope == "chapter":
            counts = {}
        for _, short, number in _hearings(run, pieces, chapter, found, written, code):
            mode = frequency.get(short, "default")
            if number is not None and (
                mode == "never"
                or (
                    mode == "default" and short not in spelled and counts.get(short, 0) >= full_uses
                )
            ):
                kept.add(number)
            else:
                counts[short] = counts.get(short, 0) + 1
    if not kept:
        return run
    outcomes: list[Outcome] = []
    for number, outcome in enumerate(run.outcomes):
        if number not in kept:
            outcomes.append(outcome)
            continue
        outcomes.append(replace(outcome, status=Status.KEPT_SHORT))
        edit = outcome.edit
        key = found[edit.span][1].short
        say = preferences.get(key, "letters" if key in spelled else None)
        short = said_when_kept_short(
            document.blocks[edit.span.block].text, edit, document.language, say
        )
        if short is not None:
            outcomes.append(Outcome(short, outcome.category, Status.ACCEPTED))
    return replace(run, outcomes=tuple(outcomes))


def _written(long_forms: set[str]) -> re.Pattern[str]:
    """A long form written out as words of their own, in any case, its words apart by any
    white space; the longest form first, so a plural is not cut to its singular."""
    alternatives = [
        r"[\s\u00a0]+".join(re.escape(word) for word in form.split())
        for form in sorted(long_forms, key=lambda form: (-len(form), form))
    ]
    return re.compile(rf"(?<!\w)(?:{'|'.join(alternatives)})(?!\w)", re.IGNORECASE)


def _hearings(
    run: StepRun,
    pieces: Sequence[ScriptPiece],
    chapter: range,
    found: dict[Span, tuple[int, Heard]],
    written: dict[str, re.Pattern[str]],
    code: dict[int, list[tuple[int, int]]],
) -> list[tuple[int, str, int | None]]:
    """The hearings of the chapter in reading order: where each is in the chapter's read
    text, its term, and the outcome's number for a use said in full (None for a definition
    or a long form written out)."""
    document = run.document
    text: list[str] = []
    at = 0
    events: list[tuple[int, str, int | None]] = []
    bridges: list[tuple[int, str]] = []  # where each definition's bridge is, and its term
    last = None
    for piece in pieces:
        block = piece.span.block
        if run.read_at(block) not in chapter:
            continue
        if block != last:  # a long form is counted inside one block only
            last = block
            text.append(_GAP)
            at += 1
        mine = found.get(piece.span)
        if piece.pause or mine is not None:
            if mine is not None:
                number, said = mine
                if said.definition:
                    bridges.append((at, said.short))
                    events.append((at, said.short, None))
                else:
                    events.append((at, said.short, number))
            text.append(_GAP)
            at += 1
            continue
        read = piece.text
        printed = document.blocks[block].text
        span = piece.span
        if read == printed[span.start : span.end]:  # kept text: inline code is no hearing
            for start, end in code.get(block, ()):
                low, high = max(start, span.start), min(end, span.end)
                if low < high:
                    count = high - low
                    offset = low - span.start
                    read = read[:offset] + _GAP * count + read[offset + count :]
        text.append(read)
        at += len(read)
    joined = "".join(text)
    for short, pattern in written.items():
        own = [where for where, term in bridges if term == short]
        for match in pattern.finditer(joined):
            if not any(_beside(joined, match, where) for where in own):
                events.append((match.start(), short, None))
    return sorted(events, key=lambda event: event[0])


def _beside(text: str, match: re.Match[str], bridge: int) -> bool:
    """Whether a long form stands next to a definition's bridge, with only white space
    between: it is the definition's own long form, heard with it."""
    if match.end() <= bridge:
        return not text[match.end() : bridge].strip()
    return match.start() > bridge and not text[bridge + 1 : match.start()].strip()
