"""The built-in text steps, in the order they run.

The order is coarse to fine: every block step (whole-block edits) comes before every inline
step (edits inside a block), and when two edits overlap the earlier step's edit wins (Q15).
`check_registry` enforces the stage order; the order inside each stage is a choice, written
here so every rule PR places its step deliberately. Planned order for v1.0:

- block: page furniture (#63), reference list, placeholder notices for formulas, tables and
  figures, footnote texts (#64)
- inline: hidden runs and inline page-break markers (#193), first so that nothing inside
  them wins over them; URLs, DOIs and e-mail addresses, citations (#66), footnote marks
  (#64), affiliation marks of the title block (#93), statistics
  then numbers (#67, D-190), symbols and units, abbreviations (#68), the paper's own
  acronyms (#346), and last characters and
  hyphenation (#65): a one-character fix placed earlier would block the rules after it, so it
  only applies where no other rule rewrote the text (D-150). So the rules before it see the
  printed characters (ligatures, maths letters, TeX accents set apart, "eV˚A") and must
  match those forms themselves; after them only the pause after a caption label on a line
  of its own (#1781), which takes no text
- move (#213): footnote places, which reads each footnote after the sentence holding its
  mark; moves run last, so they never block a rule about the text

No built-in v1.0 step proposes `ask` edits (the interface has no way to answer them before
UC-04); the conformance test enforces it. Plugins (`sci2audio.text_steps`, #216) run after
the built-in steps of their stage (`plugins.installed_steps`).
"""

from __future__ import annotations

from collections.abc import Sequence

from sci2audio.textprep.abbreviations import AbbreviationStep
from sci2audio.textprep.acronyms import AcronymStep
from sci2audio.textprep.captions import CaptionPauseStep
from sci2audio.textprep.characters import UnicodeStep
from sci2audio.textprep.citations import CitationStep
from sci2audio.textprep.footnotes import (
    AffiliationMarkStep,
    FootnotePlaceStep,
    FootnoteStep,
    FootnoteTextStep,
)
from sci2audio.textprep.furniture import FurnitureStep, HiddenRunStep
from sci2audio.textprep.hyphens import LineEndHyphenStep
from sci2audio.textprep.links import LinkStep
from sci2audio.textprep.numbers import NumbersStep
from sci2audio.textprep.placeholders import (
    CodeNoticeStep,
    FormulaNoticeStep,
    TableFigureNoticeStep,
)
from sci2audio.textprep.references import ReferenceListStep
from sci2audio.textprep.slashes import SlashStep
from sci2audio.textprep.statistics import StatisticsStep
from sci2audio.textprep.steps import Stage, TextStep, step_problems
from sci2audio.textprep.units import UnitStep

BUILT_IN_STEPS: tuple[TextStep, ...] = (
    FurnitureStep(),
    ReferenceListStep(),
    FormulaNoticeStep(),
    TableFigureNoticeStep(),
    CodeNoticeStep(),
    FootnoteTextStep(),
    HiddenRunStep(),
    LinkStep(),
    CitationStep(),
    FootnoteStep(),
    AffiliationMarkStep(),
    StatisticsStep(),
    NumbersStep(),
    # units then abbreviations (#68), after the numbers and statistics steps (#67, D-190)
    UnitStep(),
    AbbreviationStep(),
    # the paper's own terms after every step that reads a short form of its own ("95% CI",
    # a unit, a Roman numeral), which wins an overlap, and before the slashes (#346)
    AcronymStep(),
    # a slash between words after every step that reads a slash of its own (#653)
    SlashStep(),
    # characters and hyphenation stay the last inline steps (D-150)
    UnicodeStep(),
    LineEndHyphenStep(),
    # a pause after a caption label last: an empty edit that loses to any reading over the
    # label's end, so it never takes text from a rule (#1781)
    CaptionPauseStep(),
    # moves last: a footnote is read after the sentence with its mark (#213, D-558)
    FootnotePlaceStep(),
)


def check_registry(steps: Sequence[TextStep]) -> None:
    """Raise ValueError unless the steps can run in this order.

    Each step's attributes are valid, the ids are unique, every block step comes before
    every inline step and every move step comes after both (#213).
    """
    problems = []
    seen: set[str] = set()
    last: dict[Stage, str] = {}  # stage -> the first step seen of it
    for step in steps:
        problems += [f"{step!r}: {problem}" for problem in step_problems(step)]
        step_id = getattr(step, "id", "")
        if step_id in seen:
            problems.append(f"step id {step_id!r} is used twice")
        seen.add(step_id)
        stage = getattr(step, "stage", None)
        if not isinstance(stage, Stage):
            continue
        for later in _STAGES[_STAGES.index(stage) + 1 :]:
            if later in last:
                problems.append(
                    f"{stage} step {step_id!r} comes after {later} step {last[later]!r}; "
                    f"{_RUN_ORDER}"
                )
                break
        last.setdefault(stage, step_id)
    if problems:
        raise ValueError("invalid text-step order: " + "; ".join(problems))


_STAGES = (Stage.BLOCK, Stage.INLINE, Stage.MOVE)
_RUN_ORDER = "block steps run first, move steps last"
