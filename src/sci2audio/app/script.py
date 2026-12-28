"""From the laid-out document to the listening script of the chosen chapters (Q6).

The text steps run on the whole document, whatever chapters are chosen, so the report is
complete and a chapter choice needs no second analysis. The chapter choice applies when
the script is cut into utterances: only the chosen chapters' pieces are cut, and the
report marks the edits in the other chapters as not spoken. A block a move reads elsewhere
belongs to the chapter it is read in (`StepRun.read_at`, #213).

How often a term the paper defines is said in full is chosen on the final run, once the
chapters and their order are known (`choose_expansions`, #1703): the steps say every use in
full, and the uses past the job's `acronym_full_uses` in each scope are read as printed.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from sci2audio.app.chapters import Chapter, find_chapters, selected
from sci2audio.app.chooser import Chooser, Choosing, choose
from sci2audio.app.settings import JobSettings
from sci2audio.core import Block, BlockKind, Document, ScriptPiece
from sci2audio.textprep import (
    BUILT_IN_STEPS,
    DEFAULT_MAX_CHARS,
    Category,
    Glossary,
    StepContext,
    StepRun,
    TextStep,
    Utterance,
    build_glossary,
    choose_expansions,
    cut_utterances,
    run_steps,
)
from sci2audio.textprep.acronyms import matching_entries
from sci2audio.textprep.personal import Abbreviation, UnstableMeaning
from sci2audio.textprep.readings import read_in_place


@dataclass(frozen=True)
class ChapterScript:
    """A chapter, whether it is chosen, and what the voice says in it (nothing if not)."""

    chapter: Chapter
    selected: bool
    utterances: tuple[Utterance, ...] = ()

    @property
    def spoken(self) -> int:
        """How many utterances the voice speaks (pauses not counted)."""
        return sum(not utterance.pause for utterance in self.utterances)


@dataclass(frozen=True)
class ScriptResult:
    """Everything the script job worked out for one document, before anything is written."""

    run: StepRun  # every proposed edit and what became of it; `run.document` is the document
    # every chapter: in printed order, or, when the person chose another order (#119), the
    # chosen ones in that order and then the others in printed order
    chapters: tuple[ChapterScript, ...]
    ignored_chapters: tuple[int, ...] = ()  # chosen indices the document doesn't have
    # what the AI chooser did (#1645); None when the job has it off or was handed none
    choosing: Choosing | None = None
    # what the final run was made with: the language, the switches and the choices
    context: StepContext = field(kw_only=True)

    @property
    def reordered(self) -> bool:
        """True if the chapters are read in another order than printed (#119)."""
        indices = [c.chapter.index for c in self.chapters]
        return indices != sorted(indices)

    @property
    def document(self) -> Document:
        return self.run.document

    @property
    def utterances(self) -> tuple[Utterance, ...]:
        """Every utterance of the chosen chapters, in order."""
        return tuple(u for chapter in self.chapters for u in chapter.utterances)

    def glossary(self) -> Glossary:
        """The terms the paper defines and what is heard of each use, in the chapters as
        chosen (#1705); a chapter's number is its place in printed order."""
        printed = sorted(self.chapters, key=lambda script: script.chapter.index)
        return build_glossary(
            self.run,
            self.context,
            [range(script.chapter.start, script.chapter.end) for script in printed],
            {script.chapter.index for script in printed if script.selected},
        )

    def chapter_of(self, block: int) -> ChapterScript:
        """The chapter that holds block number `block`."""
        for chapter in self.chapters:
            if chapter.chapter.holds(block):
                return chapter
        raise ValueError(f"block {block} is in no chapter")


def prepare_script(
    document: Document,
    settings: JobSettings,
    steps: Sequence[TextStep] = BUILT_IN_STEPS,
    max_chars: int = DEFAULT_MAX_CHARS,
    *,
    chooser: Chooser | None = None,
    personal: tuple[Abbreviation, ...] = (),
) -> ScriptResult:
    """Run the text steps on the whole document and cut the chosen chapters' script.

    With a `chooser` and the job's AI switch on, the doubts the steps report are settled
    first (#1645): stored answers are taken, the chooser's decider is asked about the rest
    of the chosen chapters within its limit, and the steps run a second time with the
    choices. A doubt that only shows in that second run keeps its rule: there is no third.
    The uses of a defined term past the job's `acronym_full_uses` are then kept short. The
    steps are handed the user's own footnote hint for the document's language (#2334).
    """
    context = StepContext(
        language=document.language,
        personal=()
        if Category.ACRONYMS in settings.switched_off
        else matching_entries(document, personal),
        switched_off=settings.switched_off,
        footnote_hint=settings.footnote_hint(document.language),
    )
    supplied = [e for e in context.personal if e.meaning]
    if supplied:
        # A supplied meaning has no printed definition for the inline steps to read.
        # Check it before either the chooser or a voice can see an unstable expansion.
        wanted = [(Block(BlockKind.PARAGRAPH, e.meaning), e.meaning) for e in supplied]
        readings = read_in_place(document, context, wanted, printed_if_left_out=False)
        for entry, reading in zip(supplied, readings, strict=True):
            if reading != entry.meaning or reading == entry.short:
                file = (
                    "glossary-overrides.json"
                    if entry.source == "document"
                    else "abbreviations.toml"
                )
                raise UnstableMeaning(f"{file}: write the meaning of {entry.short} as spoken words")
    switched_off, silent = settings.switched_off, settings.skipped_silently
    run = run_steps(document, context, steps, switched_off, skipped_silently=silent)
    chapters = find_chapters(document)
    chosen, ignored = selected(chapters, settings.chapters)
    choosing = None
    if chooser is not None and settings.ai:
        first = run
        read = [chapters[index] for index in chosen]
        choosing, choices = choose(
            chooser,
            first,
            lambda block: any(chapter.holds(first.read_at(block)) for chapter in read),
        )
        if choices:
            context = replace(context, choices=choices)
            run = run_steps(document, context, steps, switched_off, skipped_silently=silent)
    run = choose_expansions(
        run,
        [range(chapters[index].start, chapters[index].end) for index in chosen],
        settings.acronym_full_uses,
        settings.acronym_scope,
        personal=context.personal,
    )
    pieces = run.script()
    scripts = {}
    for chapter in chapters:
        if chapter.index in chosen:
            mine = _pieces_in(chapter, pieces, run)
            utterances = cut_utterances(document, mine, max_chars=max_chars)
            scripts[chapter.index] = ChapterScript(chapter, True, utterances)
        else:
            scripts[chapter.index] = ChapterScript(chapter, False)
    order = [c.index for c in chapters]
    if list(chosen) != sorted(chosen):  # another order than printed (#119)
        order = [*chosen, *(n for n in order if n not in set(chosen))]
    return ScriptResult(run, tuple(scripts[n] for n in order), ignored, choosing, context=context)


def _pieces_in(chapter: Chapter, pieces: Sequence[ScriptPiece], run: StepRun) -> list[ScriptPiece]:
    """The chapter's pieces in reading order: a block moved elsewhere (a footnote read at its
    mark, #213) belongs to the chapter it is read in, not the one it is printed in."""
    return [piece for piece in pieces if chapter.holds(run.read_at(piece.span.block))]


def speakable(result: ScriptResult, max_chars: int = DEFAULT_MAX_CHARS) -> tuple[int, ...]:
    """The indices of the book's chapters that have something to say, in printed order,
    chosen or not (D-903: a chapter's number is its place among them). A chapter not
    chosen is cut into utterances here, without speaking them; the text steps already ran
    on the whole document."""
    pieces = result.run.script()
    out = []
    for script in sorted(result.chapters, key=lambda c: c.chapter.index):
        if script.selected:
            said = script.spoken > 0
        else:
            mine = _pieces_in(script.chapter, pieces, result.run)
            cut = cut_utterances(result.document, mine, max_chars=max_chars)
            said = any(not utterance.pause for utterance in cut)
        if said:
            out.append(script.chapter.index)
    return tuple(out)
