"""The English regression cases (#4, PE-03): input blocks and the script they must give.

A case file is TOML with one `[[case]]` table per case:

    [[case]]
    id = "numeric-citations"      # unique, kebab-case
    audit = 2                     # row of the English audit (KB), 0 if not from it
    issue = 66                    # the issue whose rule handles it
    goal = "removed"              # what that rule must reach; a note, not exact wording
    language = "en"               # optional, default "en"
    blocks = [{ kind = "paragraph", text = "..." }]  # optional: role, label, describes
    sections = [{ title = "References", level = 1, start = 2, end = 5 }]  # optional
    switched_off = ["tables-and-figures"]  # optional: categories off besides the defaults
    skipped_silently = ["code"]   # optional: categories whose items read nothing (#2327)
    choices = [["units:unit-or-variable:0:9-12", "b"]]  # optional: stored answers (doubt id,
                                  # option id) for the first run only; a second run over its
                                  # script knows none, as in the app (#1772)
    producer = "pdfTeX-1.40.25"   # optional: the program the file names as its Producer,
                                  # such as a TeX program that set its lines (#2097)
    footnote_hint = "Note {number}."  # optional: the job's own footnote hint, on both runs
                                  # (#2332); absent, the language's own
    expected = ["..."]            # the script today, one line per block that is read (a
                                  # block read inside another splits its line, #213)
    utterances = ["...", "..."]   # optional: how the cutter cuts the script, where it matters

Every case must also read the same on a second run over the first run's script
(`read_twice`, D-577): the steps change nothing more.

`expected` pins what the built-in steps produce now. A rule PR changes the cases its rule
touches first (test-first) and the diff shows the before and after (tests.md).

A block may give `runs` in place of `text`: strings and `{ sup = "1" }` tables, joined into
the block's text, each `sup` a run of its own tagged as a superscript, as an EPUB or a PDF
mark set small gives it: `runs = ["The effect was small.", { sup = "1" }, " It held."]`.
A run may also be `{ text = "1", tags = ["sup", "role:doc-noteref", "link:b3l0"] }`: a run
of its own with these tags, as core records them (D-426). Line ids are `b<block>l<line>`, so
`link:b3l0` points at the first line of block 3. A block may give `page = 2` to stand on a
later page (pages never go back; blocks without `page` stand on page 1). A block may give
`pictures = ["A bar chart.", ""]`: the alt texts of its pictures, as an EPUB or Markdown
image gives them (#191).
Sections are flat (no children) and must cover blocks in order.
"""

from __future__ import annotations

import difflib
import re
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from sci2audio.core import (
    Block,
    BlockKind,
    Document,
    FurnitureRole,
    Metadata,
    ScriptPiece,
    Section,
)
from sci2audio.testing.documents import make_document, rebuilt_from_script
from sci2audio.textprep import (
    DEFAULT_SWITCHED_OFF,
    PAUSE_MARK,
    Category,
    StepContext,
    StepRun,
    cut_utterances,
    notice_read,
    run_steps,
    spoken_text,
)

_CASE_ID = re.compile(r"\A[a-z0-9]+(?:-[a-z0-9]+)*\Z")
_CASE_KEYS = {
    "id", "audit", "issue", "goal", "language", "blocks", "sections", "expected", "utterances",
    "switched_off", "choices", "producer", "footnote_hint", "skipped_silently",
}  # fmt: skip
_BLOCK_KEYS = {"kind", "text", "runs", "role", "label", "describes", "page", "pictures"}
_SECTION_KEYS = {"title", "level", "start", "end"}


@dataclass(frozen=True)
class Case:
    """One regression case."""

    id: str
    audit: int
    issue: int
    goal: str
    document: Document
    expected: tuple[str, ...]
    utterances: tuple[str, ...] | None = None  # None: not checked for this case
    # the categories the case runs without: the defaults and those the case names (#463)
    switched_off: frozenset[Category] = DEFAULT_SWITCHED_OFF
    # the stored answers of the first run, (doubt id, option id), sorted (#1772)
    choices: tuple[tuple[str, str], ...] = ()
    # the job's own footnote hint, which a second run of the same job uses too (#2332)
    footnote_hint: str | None = None
    # the categories whose block-stage edits the case's runs skip silently (#2327)
    skipped_silently: frozenset[Category] = frozenset()


def load_cases(path: Path) -> list[Case]:
    """Read and check a case file; raise ValueError naming the case that is wrong."""
    with path.open("rb") as file:
        data = tomllib.load(file)
    if set(data) != {"case"}:
        raise ValueError(f"{path.name}: expected only [[case]] tables, got {sorted(data)}")
    cases, seen = [], set()
    for number, raw in enumerate(data["case"], start=1):
        name = raw.get("id", f"number {number}")
        try:
            case = _case(raw)
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"{path.name}: case {name}: {error}") from error
        if case.id in seen:
            raise ValueError(f"{path.name}: case id {case.id!r} is used twice")
        seen.add(case.id)
        cases.append(case)
    return cases


def _case(raw: dict) -> Case:
    if unknown := set(raw) - _CASE_KEYS:
        raise ValueError(f"unknown keys {sorted(unknown)}")
    if not _CASE_ID.match(raw["id"]):
        raise ValueError(f"id must be kebab-case, got {raw['id']!r}")
    blocks, tags, pages, pictures = [], {}, {}, {}
    for number, given in enumerate(raw["blocks"]):
        if unknown := set(given) - _BLOCK_KEYS:
            raise ValueError(f"unknown block keys {sorted(unknown)}")
        text, tagged = _text(given)
        if tagged:
            tags[number] = tagged
        if "page" in given:
            page = given["page"]
            if isinstance(page, bool) or not isinstance(page, int) or page < 1:
                raise ValueError(f"page must be a whole number from 1, got {given['page']!r}")
            pages[number] = given["page"]
        if "pictures" in given:
            alts = given["pictures"]
            if not isinstance(alts, list) or not alts or not all(isinstance(a, str) for a in alts):
                raise ValueError(f"pictures must be a list of alt texts, got {alts!r}")
            pictures[number] = alts
        role = given.get("role")
        blocks.append(
            Block(
                BlockKind(given["kind"]),
                text,
                describes=given.get("describes"),
                role=FurnitureRole(role) if role else None,
                label=given.get("label", ""),
            )
        )
    sections = []
    for given in raw.get("sections", []):
        if unknown := set(given) - _SECTION_KEYS:
            raise ValueError(f"unknown section keys {sorted(unknown)}")
        sections.append(
            Section(given["title"], int(given["level"]), int(given["start"]), int(given["end"]))
        )
    expected = raw["expected"]
    if not isinstance(expected, list) or not all(isinstance(line, str) for line in expected):
        raise TypeError("expected must be a list of strings, one per block that is read")
    utterances = raw.get("utterances")
    if utterances is not None and (
        not isinstance(utterances, list) or not all(isinstance(u, str) for u in utterances)
    ):
        raise TypeError("utterances must be a list of strings")
    if not isinstance(raw["goal"], str) or not raw["goal"].strip():
        raise ValueError("goal must say what the owning issue's rule must reach")
    off = raw.get("switched_off", [])
    if not isinstance(off, list) or not all(isinstance(name, str) for name in off):
        raise TypeError("switched_off must be a list of category names")
    choices = raw.get("choices", [])
    if not isinstance(choices, list) or not all(
        isinstance(pair, list) and len(pair) == 2 and all(isinstance(i, str) for i in pair)
        for pair in choices
    ):
        raise TypeError('choices must be a list of ["doubt id", "option id"] pairs')
    silent = raw.get("skipped_silently", [])
    if not isinstance(silent, list) or not all(isinstance(name, str) for name in silent):
        raise TypeError("skipped_silently must be a list of category names")
    switched_off = DEFAULT_SWITCHED_OFF | {Category(name) for name in off}
    skipped_silently = frozenset(Category(name) for name in silent)
    if both := switched_off & skipped_silently:
        names = ", ".join(sorted(both))
        raise ValueError(f"a category is either switched off or skipped silently: {names}")
    producer = raw.get("producer", "")
    if not isinstance(producer, str):
        raise TypeError("producer must be a string")
    hint = raw.get("footnote_hint")
    if hint is not None and not isinstance(hint, str):
        raise TypeError("footnote_hint must be a string")
    return Case(
        id=raw["id"],
        audit=int(raw["audit"]),
        issue=int(raw["issue"]),
        goal=raw["goal"],
        document=make_document(
            blocks,
            raw.get("language", "en"),
            f"{raw['id']}.txt",
            tags=tags,
            sections=sections,
            pages=pages,
            pictures=pictures,
            metadata=Metadata(producer=producer),
        ),
        expected=tuple(expected),
        utterances=None if utterances is None else tuple(utterances),
        switched_off=switched_off,
        choices=tuple(sorted((doubt, option) for doubt, option in choices)),
        footnote_hint=hint,
        skipped_silently=skipped_silently,
    )


def _text(given: dict) -> tuple[str, list[tuple[int, int, str | tuple[str, ...]]]]:
    """A block's text and its tagged ranges, from `text` or from `runs`."""
    if ("text" in given) == ("runs" in given):
        raise ValueError("a block gives either text or runs")
    if "text" in given:
        return given["text"], []
    text, tagged = "", []
    for run in given["runs"]:
        if isinstance(run, str):
            text += run
        elif isinstance(run, dict) and set(run) == {"sup"} and run["sup"]:
            tagged.append((len(text), len(text) + len(run["sup"]), "sup"))
            text += run["sup"]
        elif (
            isinstance(run, dict)
            and set(run) == {"text", "tags"}
            and isinstance(run["text"], str)
            and run["text"]
            and isinstance(run["tags"], list)
            and run["tags"]
            and all(isinstance(tag, str) and tag for tag in run["tags"])
        ):
            tagged.append((len(text), len(text) + len(run["text"]), tuple(run["tags"])))
            text += run["text"]
        else:
            raise ValueError(
                'a run is a string or one of { sup = "..." } and '
                f'{{ text = "...", tags = [...] }}, got {run!r}'
            )
    return text, tagged


def render(run: StepRun) -> list[str]:
    """The script in reading order, one line per stretch of one block that is read; pauses
    show as "[pause]". A block read inside another (a footnote moved to its mark, #213)
    gives its own line and splits the other block's line in two."""
    stretches: list[list[ScriptPiece]] = []
    for piece in run.script():
        if not stretches or stretches[-1][-1].span.block != piece.span.block:
            stretches.append([])
        stretches[-1].append(piece)
    lines = [spoken_text(pieces, show_pauses=True) for pieces in stretches]
    return [line for line in lines if line]


def said(run: StepRun) -> list[str]:
    """The utterances the cutter makes of the script; pauses show as "[pause]"."""
    return [u.text or PAUSE_MARK for u in cut_utterances(run.document, run.script())]


def run_case(case: Case) -> StepRun:
    """The built-in steps on the case's document, strict, with the case's switches, stored
    answers and footnote hint."""
    context = StepContext(
        case.document.language, choices=case.choices, footnote_hint=case.footnote_hint
    )
    return run_steps(
        case.document,
        context,
        switched_off=case.switched_off,
        strict=True,
        skipped_silently=case.skipped_silently,
    )


def second_run(case: Case, first: StepRun) -> StepRun:
    """The built-in steps on the first run's script (`rebuilt_from_script`), with the case's
    switches and footnote hint and no stored answer, as a second run reads it (D-577): an
    answer's doubt id names the printed text of the first run (#1772)."""
    context = StepContext(
        case.document.language,
        switched_off=case.switched_off,
        footnote_hint=case.footnote_hint,
    )
    # a placeholder whose notice is off is read as printed, so it comes back as read (#463)
    read = [
        index
        for index, block in enumerate(case.document.blocks)
        if block.is_placeholder and not notice_read(block, context)
    ]
    return run_steps(
        rebuilt_from_script(case.document, first.script(), own_output=read),
        context,
        switched_off=case.switched_off,
        strict=True,
        skipped_silently=case.skipped_silently,
    )


def read_twice(case: Case) -> tuple[list[str], list[str]]:
    """Each block's text as a first run reads it and as a second run reads the first run's
    script (`second_run`), in block order; a block read inside another (a moved note, #213)
    counts where it is printed, so only the words are compared (D-577)."""
    first = run_case(case)
    second = second_run(case, first)
    return _by_block(first, len(case.document.blocks)), _by_block(second, len(case.document.blocks))


def cut_twice(case: Case) -> tuple[list[str], list[str]]:
    """The utterances the cutter makes of a first run's script and of a second run's
    (`second_run`): where the script is the same, the cuts should be too (#482)."""
    first = run_case(case)
    return said(first), said(second_run(case, first))


def _by_block(run: StepRun, count: int) -> list[str]:
    pieces: list[list[ScriptPiece]] = [[] for _ in range(count)]
    for piece in run.script():
        pieces[piece.span.block].append(piece)
    return [spoken_text(block, show_pauses=True) for block in pieces]


def diff(expected: Sequence[str], got: Sequence[str]) -> str:
    """A readable before/after of two scripts, line by line."""
    return "\n".join(
        difflib.unified_diff(
            list(expected), list(got), "expected", "got", lineterm="", n=len(expected)
        )
    )
