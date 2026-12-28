"""The paper's glossary (#346, #1705, design 5.3): the terms it defines and what is heard of
each use, for the player's glossary panel and tooltips.

It is built from the final run, after `choose_expansions`, so it says what the script says:
a use is `full` where the long form is said there, `introduced` at a definition read with
its bridge, `short` where it is read as printed (or as the pronunciation list says it, or as
another step reads it), `printed` everywhere the "Acronyms" category is switched off, and
`not_read` in a chapter not chosen or where no step leaves it to be said (furniture, the
reference list taken out). A use is the short form as a word of its own, its plural "s"
with it, wherever it is printed; the definitions of the term are its uses too. A short form
defined with two long forms gives one term per long form, each holding its own definitions:
its other uses are no one term's, since the paper does not say which it means.

The data is versioned like the job's other records: a reader refuses a format or version it
does not know, with a message a person can act on.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from sci2audio.core import Document, ScriptPiece, Span, printed_page_at
from sci2audio.textprep.acronyms import _GLUED, AcronymStep, DefinedTerm, defined_terms, heard
from sci2audio.textprep.runner import Outcome, Status, StepRun
from sci2audio.textprep.steps import Category, StepContext
from sci2audio.textprep.wordlists import acronym_list

GLOSSARY_FORMAT = "sci2audio-glossary"
GLOSSARY_VERSION = 1
PERSONAL_GLOSSARY_VERSION = 2


class GlossaryError(ValueError):
    """Data that is not a glossary this version reads; the message says why."""


class UseHeard(StrEnum):
    """What the listener hears at one use of a term."""

    FULL = "full"  # the long form
    INTRODUCED = "introduced"  # a definition, read with its bridge
    SHORT = "short"  # the short form: as printed, as the list says it, or as a step reads it
    PRINTED = "printed"  # as printed: the "Acronyms" category is switched off
    NOT_READ = "not_read"  # a chapter not chosen, or a place the script does not read


@dataclass(frozen=True)
class DefinedAt:
    """Where a term is first defined: the block, its characters from the first form to after
    the bracket, the page (counted from 1; None where the block has no page) and the page's
    printed label ("" where none is known)."""

    block: int
    start: int
    end: int
    page: int | None
    printed_page: str


@dataclass(frozen=True)
class TermUse:
    """One use of a term: where its short form is printed, as printed ("MLPs"), the chapter
    it is heard in (its number among all the book's chapters, from 0) and what is heard."""

    block: int
    start: int
    end: int
    form: str
    chapter: int | None
    heard: UseHeard


@dataclass(frozen=True)
class GlossaryTerm:
    """A term the paper defines."""

    short: str  # without a plural "s"
    long: str  # as said: the singular where the step says it, else as said at its definition
    long_as_printed: str  # at the first definition, white space collapsed
    plural: str | None  # as said, where a rule is sure of it
    source: str  # "paper": defined in the text
    say: str  # "voice", "word" (the list's [said] table) or "letters" (its [spelled] table)
    defined_at: DefinedAt | None
    uses: tuple[TermUse, ...]  # in printed order
    provenance: str = "paper"
    frequency: str | None = None


@dataclass(frozen=True)
class Glossary:
    """The terms of one paper, in the order of their first definitions."""

    language: str
    terms: tuple[GlossaryTerm, ...]


def build_glossary(
    run: StepRun, context: StepContext, chapters: Sequence[range], chosen: Collection[int]
) -> Glossary:
    """The glossary of the run's document. `run` is the final run, after `choose_expansions`;
    `context` the one it was made with (language, switches, choices); `chapters` every
    chapter's blocks in printed order, numbered from 0; `chosen` the numbers of those read."""
    document = run.document
    language = context.language.split("-", 1)[0].lower()
    terms = defined_terms(document, context)
    if not terms:
        return Glossary(document.language, ())
    pieces: dict[int, list[ScriptPiece]] = {}
    for piece in run.script():
        if not piece.pause:
            pieces.setdefault(piece.span.block, []).append(piece)
    mine: dict[int, list[Outcome]] = {}
    for outcome in run.outcomes:
        if outcome.edit.step == AcronymStep.id:
            mine.setdefault(outcome.edit.span.block, []).append(outcome)
    where = _Where(
        run,
        chapters,
        chosen,
        pieces,
        mine,
        Category.ACRONYMS in context.switched_off,
        {entry.short: entry.say for entry in context.personal if entry.pronunciation},
    )
    listed = acronym_list(language)
    out = []
    entries = {entry.short: entry for entry in context.personal}
    definitions = {(t.short, span.block, span.start) for t in terms for span in t.definitions}
    for term in terms:
        uses = (
            where.uses(term, language)
            if term.in_full
            else [where.use(span, term, True, language) for span in term.definitions]
        )
        say = "word" if term.short in listed.said else "voice"
        if term.short in listed.spelled:
            say = "letters"
        out.append(
            GlossaryTerm(
                short=term.short,
                long=term.singular or term.said,
                long_as_printed=term.printed,
                plural=term.plural,
                source="paper" if term.first else "user",
                say=where.preferences.get(term.short, say),
                defined_at=_defined_at(document, term.first) if term.first else None,
                uses=tuple(
                    u
                    for u in uses
                    if term.first or (term.short, u.block, u.start) not in definitions
                ),
                provenance="paper" if term.first else entries[term.short].source,
                frequency=entries[term.short].full
                if term.short in entries and term.in_full
                else None,
            )
        )
    return Glossary(document.language, tuple(out))


class _Where:
    """What is heard at a place: the chapter it is read in and what the script says there."""

    def __init__(
        self,
        run: StepRun,
        chapters: Sequence[range],
        chosen: Collection[int],
        pieces: Mapping[int, list[ScriptPiece]],
        mine: Mapping[int, list[Outcome]],
        off: bool,
        preferences: Mapping[str, str],
    ) -> None:
        self.preferences = preferences
        self.run, self.chapters, self.chosen = run, chapters, chosen
        self.pieces, self.mine, self.off = pieces, mine, off

    def uses(self, term: DefinedTerm, language: str) -> list[TermUse]:
        """Every use of a term the step says in full, in printed order."""
        definitions = {(span.block, span.start) for span in term.definitions}
        pattern = re.compile(rf"(?<![{_GLUED}.]){re.escape(term.short)}s?(?!\w)")
        out = []
        for index, block in enumerate(self.run.document.blocks):
            if term.short not in block.text:
                continue
            for found in pattern.finditer(block.text):
                span = Span(index, *found.span())
                out.append(self.use(span, term, (index, span.start) in definitions, language))
        return out

    def use(self, span: Span, term: DefinedTerm, definition: bool, language: str) -> TermUse:
        printed = self.run.document.blocks[span.block].text
        form = printed[span.start : span.end]
        chapter = self.chapter(self.run.read_at(span.block))
        return TermUse(
            span.block,
            span.start,
            span.end,
            form,
            chapter,
            self.heard(span, form, term, definition, chapter, language),
        )

    def chapter(self, block: int) -> int | None:
        for number, blocks in enumerate(self.chapters):
            if block in blocks:
                return number
        return None

    def heard(
        self,
        span: Span,
        form: str,
        term: DefinedTerm,
        definition: bool,
        chapter: int | None,
        language: str,
    ) -> UseHeard:
        if chapter is None or chapter not in self.chosen:
            return UseHeard.NOT_READ
        said = self.said(span).lower()
        longs = [long.lower() for long in (term.singular, term.plural, term.said) if long]
        in_full = any(long in said for long in longs)
        if not in_full and _letters(form) not in _letters(said):
            return UseHeard.NOT_READ
        if self.off:
            return UseHeard.PRINTED
        text = self.run.document.blocks[span.block].text
        statuses = set()
        for outcome in self.mine.get(span.block, ()):
            edit = outcome.edit.span
            # a definition's bridge may only touch its short form: "MLP (Multi-Layer ..."
            if not (edit.start < span.end and span.start < edit.end) and not (
                definition and edit.start <= span.end and span.start <= edit.end
            ):
                continue
            what = heard(text, outcome.edit, language, self.preferences.get(term.short))
            if what is not None and what.definition == definition:
                statuses.add(outcome.status)
        if definition:
            return UseHeard.INTRODUCED if Status.ACCEPTED in statuses else UseHeard.SHORT
        if Status.KEPT_SHORT in statuses:
            return UseHeard.SHORT
        if Status.ACCEPTED in statuses:
            return UseHeard.FULL
        return UseHeard.FULL if in_full else UseHeard.SHORT

    def said(self, span: Span) -> str:
        """What the script says over the span: kept text as printed, and each replacement
        that touches it whole."""
        printed = self.run.document.blocks[span.block].text
        out = []
        for piece in self.pieces.get(span.block, ()):
            at = piece.span
            if not (at.start < span.end and span.start < at.end):
                continue
            if piece.text == printed[at.start : at.end]:
                out.append(printed[max(at.start, span.start) : min(at.end, span.end)])
            else:
                out.append(piece.text)
        return "".join(out)


def _letters(text: str) -> str:
    return "".join(char for char in text.lower() if char.isalnum())


def _defined_at(document: Document, span: Span) -> DefinedAt:
    """Where a span is printed, as the report names it: a file that marks where its printed
    pages start names the printed page by them (#135, #1718)."""
    part = document.blocks[span.block].part_at(span.start)
    page = document.content.items()[part.item][0].number if part else None
    starts = document.page_starts()
    if starts:
        printed = printed_page_at(starts, span.block, span.start)
    else:
        printed = document.page_label(page) if page is not None else ""
    return DefinedAt(span.block, span.start, span.end, page, printed)


# ---- the file's form ------------------------------------------------------------------------


def glossary_data(glossary: Glossary) -> dict[str, Any]:
    """The glossary as JSON data (`glossary.json`)."""
    personal = any(term.source == "user" or term.frequency is not None for term in glossary.terms)
    return {
        "format": GLOSSARY_FORMAT,
        "version": PERSONAL_GLOSSARY_VERSION if personal else GLOSSARY_VERSION,
        "language": glossary.language,
        "terms": [
            {
                "short": term.short,
                "long": term.long,
                "long_as_printed": term.long_as_printed,
                "plural": term.plural,
                "source": term.source,
                "say": term.say,
                **(
                    {"provenance": term.provenance, "frequency": term.frequency} if personal else {}
                ),
                "defined_at": None
                if term.defined_at is None
                else {
                    "block": term.defined_at.block,
                    "start": term.defined_at.start,
                    "end": term.defined_at.end,
                    "page": term.defined_at.page,
                    "printed_page": term.defined_at.printed_page,
                },
                "uses": [
                    {
                        "block": use.block,
                        "start": use.start,
                        "end": use.end,
                        "form": use.form,
                        "chapter": use.chapter,
                        "heard": str(use.heard),
                    }
                    for use in term.uses
                ],
            }
            for term in glossary.terms
        ],
    }


def glossary_from_data(data: object) -> Glossary:
    """A glossary from its JSON data; GlossaryError for anything else, or a version this
    sci2audio does not read."""
    if not isinstance(data, dict) or data.get("format") != GLOSSARY_FORMAT:
        raise GlossaryError("this file is not a sci2audio glossary")
    version = data.get("version")
    if type(version) is not int or version not in (GLOSSARY_VERSION, PERSONAL_GLOSSARY_VERSION):
        raise GlossaryError(
            f"the glossary is of version {version!r}, and this sci2audio reads version "
            f"{GLOSSARY_VERSION} or {PERSONAL_GLOSSARY_VERSION}: "
            "prepare the script again to write it anew"
        )
    try:
        return Glossary(
            _text(data["language"]), tuple(_term(term, version) for term in _list(data["terms"]))
        )
    except (KeyError, TypeError, ValueError) as error:
        raise GlossaryError(
            f"the glossary is damaged ({error}): prepare the script again to write it anew"
        ) from error


def _term(data: object, version: int) -> GlossaryTerm:
    if not isinstance(data, dict):
        raise TypeError("a term is not an object")
    at = data["defined_at"]
    provenance = "paper" if version == GLOSSARY_VERSION else _text(data["provenance"])
    if provenance not in ("paper", "list", "document"):
        raise ValueError("unknown provenance")
    if data["source"] != ("paper" if provenance == "paper" else "user"):
        raise ValueError("source and provenance disagree")
    if not isinstance(at, dict) and (at is not None or provenance == "paper"):
        raise TypeError("defined_at is not an object")
    frequency = None if version == GLOSSARY_VERSION else data.get("frequency")
    if frequency not in (None, "default", "always", "never") or data["say"] not in (
        "letters",
        "voice",
        "word",
    ):
        raise ValueError("invalid abbreviation settings")
    plural = data["plural"]
    return GlossaryTerm(
        short=_text(data["short"]),
        long=_text(data["long"]),
        long_as_printed=_text(data["long_as_printed"]),
        plural=None if plural is None else _text(plural),
        source=_text(data["source"]),
        say=_text(data["say"]),
        provenance=provenance,
        frequency=frequency,
        defined_at=None
        if at is None
        else DefinedAt(
            _number(at["block"]),
            _number(at["start"]),
            _number(at["end"]),
            None if at["page"] is None else _number(at["page"]),
            _text(at["printed_page"]),
        ),
        uses=tuple(_use(use) for use in _list(data["uses"])),
    )


def _use(data: object) -> TermUse:
    if not isinstance(data, dict):
        raise TypeError("a use is not an object")
    chapter = data["chapter"]
    return TermUse(
        _number(data["block"]),
        _number(data["start"]),
        _number(data["end"]),
        _text(data["form"]),
        None if chapter is None else _number(chapter),
        UseHeard(data["heard"]),
    )


def _text(value: object) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{value!r} is not a text")
    return value


def _number(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise TypeError(f"{value!r} is not a number from 0")
    return value


def _list(value: object) -> list[object]:
    if not isinstance(value, list):
        raise TypeError(f"{value!r} is not a list")
    return value
