"""Temporary characterisation of the second-run view (#1516): on the corpus sample, each step
that reads through unread spans gets from the view the spans it assembled itself before the
view, and its results are put back where its old helpers put them. The test reaches into
each step's old helpers, as it must, and goes with them (#1521)."""
# ruff: noqa: RUF001 (the made-up documents hold accents and superscripts)

import itertools
import os
from collections.abc import Callable, Iterator
from functools import cache
from pathlib import Path

import pytest

from sci2audio.core import Block, BlockKind, Document, Edit, EditKind, Section, Span
from sci2audio.extraction import extract_epub, extract_markdown, extract_pdf, extract_text
from sci2audio.layout import build_document
from sci2audio.testing import SAMPLE_DOCUMENTS, make_document
from sci2audio.textprep import (
    BUILT_IN_STEPS,
    DEFAULT_SWITCHED_OFF,
    StepContext,
    characters,
    citations,
)
from sci2audio.textprep.footnotes import (
    AffiliationMarkStep,
    FootnoteStep,
    as_superscripts,
    found_marks,
    raised_exponents,
    superscript_citations,
)
from sci2audio.textprep.furniture import (
    HiddenRunStep,
    edits_around,
    hidden_removals,
    read_around,
    unread_spans,
)
from sci2audio.textprep.links import link_removals
from sci2audio.textprep.notation import Candidate, pieces_through_unread
from sci2audio.textprep.placeholders import read_as_prose
from sci2audio.textprep.readings import (
    BlockView,
    Read,
    Unread,
    rows,
    second_run,
    unread_in,
)
from sci2audio.textprep.steps import Category

CORPUS = Path(__file__).resolve().parents[1] / "corpus"
# under the ci and dev profiles a fixed set that holds every kind the corpus holds: footnote
# and affiliation marks, links, joined accents, clean-up characters, German and en-GB
SAMPLED = (
    "acl2023-chi-plue.pdf",
    "arxiv2017-maass-privacyscore.pdf",
    "arxiv2024-liu-orbital-hall.pdf",
    "sci2audio-sample-note.md",
    "wells-the-time-machine.epub",
)
_READ = {".pdf": extract_pdf, ".md": extract_markdown, ".txt": extract_text, ".epub": extract_epub}
SWITCHES = [DEFAULT_SWITCHED_OFF, frozenset(), frozenset(Category)]
STEPS = {step.id: step for step in BUILT_IN_STEPS}


def _made_up() -> list[Document]:
    """What the corpus lacks: hidden runs, page breaks, superscript citations and dropped
    accents, beside every other kind, in English and German."""
    found = []
    for language in ("en", "de"):
        body = (
            "Noise matters¹ and was shown before.² See https://x.org/a here, e.[13]g. x ¯ 3 "
            "Garc´ıa (Marasovic´, 2019) lo\u00adgo\u200b now. Note9 here [hidden] end. 5 m¸ = 3."
        )
        mark, hidden = body.index("Note9") + 4, body.index("[hidden]")
        cut = body.index("[13]")
        blocks: list[Block | tuple[BlockKind, str]] = [
            Block(BlockKind.PARAGRAPH, "Ann Lee1"),
            (BlockKind.PARAGRAPH, body),
            (BlockKind.HEADING, "References"),
            *(
                (BlockKind.PARAGRAPH, f"{n}. Doe, J. Study {n}. J. Ex. {n}, 1–9.")
                for n in (1, 2, 3)
            ),
            Block(BlockKind.FOOTNOTE, "9 A note.", label="9"),
        ]
        tags: dict[int, list[tuple[int, int, str | tuple[str, ...]]]] = {
            0: [(7, 8, "sup")],
            1: [
                (cut, cut + 4, ("span", "epub:pagebreak", "role:doc-pagebreak")),
                (mark, mark + 1, ("sup", "role:doc-noteref", "link:b6l0")),
                (hidden, hidden + 8, "hidden"),
            ],
        }
        sections = [Section("References", 1, 2, 6)]
        found.append(make_document(blocks, language, tags=tags, sections=sections))
    return found


@cache
def _documents() -> tuple[Document, ...]:
    nightly = os.environ.get("HYPOTHESIS_PROFILE") == "nightly"
    paths = sorted((CORPUS / "papers").glob("*.pdf"))
    for pattern in ("markdown/*.md", "text/*.txt", "epub/*.epub"):
        paths += sorted(CORPUS.glob(pattern))
    corpus = [
        build_document(_READ[path.suffix](path))
        for path in paths
        if nightly or path.name in SAMPLED
    ]
    return (*corpus, *SAMPLE_DOCUMENTS, *_made_up())


def _old_marks_and_citations(
    document: Document, context: StepContext
) -> tuple[dict[int, list[tuple[int, int]]], dict[int, list[tuple[int, int]]]]:
    """`footnotes.marks_and_citations` as it was before the view (76fb93f), frozen here: it
    is now made from `marks_by_kind`, which the view reads too, so it cannot stand for the
    old set on its own."""
    marks = found_marks(document, context)
    removed: dict[int, list[tuple[int, int]]] = {}
    for index, spans in marks.items():
        removed.setdefault(index, []).extend(spans)
    found: list[Edit] = []
    hidden = HiddenRunStep.category not in context.switched_off
    if hidden:
        found += HiddenRunStep().find(document, context)
    affiliations = AffiliationMarkStep.category not in context.switched_off
    if affiliations:
        found += AffiliationMarkStep().marks(document, marks)
    for edit in found:
        removed.setdefault(edit.span.block, []).append((edit.span.start, edit.span.end))
    taken = removed if hidden and affiliations else None
    cited = superscript_citations(document, context, taken)
    for index, spans in cited.items():
        removed.setdefault(index, []).extend(spans)
    return removed, cited


def _old_link_spans(
    block: Block, hidden: list[tuple[int, int]], language: str
) -> list[tuple[int, int]]:
    """`statistics._link_spans` as it was before the statistics step read through the view
    (#1518), frozen here: the links the step asked about, read around the hidden runs."""
    text, kept = read_around(block.text, hidden)
    return [
        (kept[start], kept[end - 1] + 1 if end > start else kept[start])
        for start, end in link_removals(text, block.kind, block.label, language)
    ]


def test_the_sample_holds_every_kind_but_the_guess() -> None:
    documents = _documents()
    held = set()
    for document in documents:
        context = StepContext(document.language, switched_off=frozenset())
        for view in second_run("citations", document, context).blocks():
            for read in rows()["citations"].reads:
                if view.unread(read.kind):
                    held.add(read.kind)
            if view.through("marked").unread(Unread.LINKS):
                held.add(Unread.LINKS)
            if (
                second_run("line-end-hyphens", document, context)
                .block(view.index)
                .through("signs")
                .unread(Unread.CLEAN_UP)
            ):
                held.add(Unread.CLEAN_UP)
    assert held == set(Unread) - {Unread.CITATION_GUESS}


def _cases(step: str) -> Iterator[tuple[Document, StepContext]]:
    for document in _documents():
        if not STEPS[step].handles(document.language):
            continue
        for off in SWITCHES:
            yield document, StepContext(document.language, switched_off=off)


def _cut(view: BlockView) -> list[tuple[int, int]]:
    """The spans the view cuts results around: every kind of its set placed so."""
    reads = view._entries()
    kinds = dict.fromkeys(r.kind for r in reads if r.kind not in _NOT_CUT)
    return sorted(span for kind in kinds for span in view.unread(kind))


_NOT_CUT = (Unread.CLEAN_UP, Unread.JOINED_ACCENTS)


def _word_edits(step: str, index: int) -> Callable[[str], list[Edit]]:
    def rules(read: str) -> list[Edit]:
        return [
            Edit(Span(index, c.start, c.end), EditKind.REPLACE, c.reason, step, c.replacement)
            for c in _word_candidates(read)
        ]

    return rules


def _word_candidates(read: str) -> list[Candidate]:
    """A result for every word of the text handed over, and one across each pair of words,
    so results cross whatever is left out between them."""
    words, at = [], 0
    for word in read.split(" "):
        if word:
            words.append((at, at + len(word)))
        at += len(word) + 1
    found = [Candidate(s, e, "W", "word") for s, e in words]
    found += [Candidate(a, d, "WW", "pair") for (a, _), (_, d) in itertools.pairwise(words)]
    return found


def _as_pieces(pieces: list[tuple[Candidate, ...]]) -> list[tuple[tuple[int, int, str], ...]]:
    return [tuple((c.start, c.end, c.replacement) for c in group) for group in pieces]


def _view_pieces(view: BlockView, step: str) -> list[tuple[tuple[int, int, str], ...]]:
    return [
        tuple((e.span.start, e.span.end, e.replacement) for e in group)
        for group in view.pieces(_word_edits(step, view.index))
    ]


@pytest.mark.deep
@pytest.mark.parametrize("step", ["abbreviations", "slashes", "units"])
def test_a_step_reading_through_the_marks_gets_them_and_its_pieces(step: str) -> None:
    for document, context in _cases(step):
        marks = _old_marks_and_citations(document, context)[0]
        exponents = raised_exponents(document)
        run = second_run(step, document, context)
        for view in run.blocks():
            index = view.index
            text = view.printed
            if step == "units":
                text = as_superscripts(text, exponents.get(index, ()))
                view = view.standing_in(text)
            unread = marks.get(index, ())
            assert _cut(view) == sorted(unread)
            old = pieces_through_unread(text, _word_candidates, unread)
            assert _view_pieces(view, step) == _as_pieces(old)


@pytest.mark.deep
def test_the_numbers_step_gets_its_marks_and_its_editions_set() -> None:
    for document, context in _cases("numbers"):
        marks = _old_marks_and_citations(document, context)[0]
        raised = raised_exponents(document)
        language = context.language.split("-", 1)[0].lower()
        for view in second_run("numbers", document, context).blocks():
            index, block = view.index, view.block
            unread = marks.get(index, ())
            spans = [
                (start, end)
                for start, end in raised.get(index, ())
                if not any(s < end and start < e for s, e in unread)
            ]
            text = as_superscripts(block.text, spans)
            view = view.standing_in(text)
            assert _cut(view) == sorted(unread)
            assert _view_pieces(view, "numbers") == _as_pieces(
                pieces_through_unread(text, _word_candidates, unread)
            )
            links_go = Category.LINKS not in context.switched_off
            links = link_removals(text, block.kind, block.label, language) if links_go else []
            gone = sorted([*unread, *links])
            editions = view.through("editions")
            assert _cut(editions) == gone
            assert _view_pieces(editions, "numbers") == _as_pieces(
                pieces_through_unread(text, _word_candidates, gone)
            )


@pytest.mark.deep
def test_the_statistics_step_gets_its_marks_accents_links_and_derivation_set() -> None:
    for document, context in _cases("statistics"):
        marks = _old_marks_and_citations(document, context)[0]
        hidden = hidden_removals(document, context)
        for view in second_run("statistics", document, context).blocks():
            index, block = view.index, view.block
            unread = [*marks.get(index, ()), *characters.unread_accents(block.text, context)]
            assert _cut(view) == sorted(unread)
            assert _view_pieces(view, "statistics") == _as_pieces(
                pieces_through_unread(block.text, _word_candidates, unread)
            )
            asked = rows()["statistics"].views["links"]
            made = view._made((*rows()["links"].reads, asked))
            if Category.LINKS not in context.switched_off:
                old = _old_link_spans(block, hidden.get(index, []), context.language)
                assert list(made.by_kind[Unread.LINKS]) == old
            else:
                assert list(made.by_kind[Unread.LINKS]) == []
            derivation = view.through("derivation")
            assert derivation.read == read_around(block.text, hidden.get(index, []))[0]


@pytest.mark.deep
def test_the_citations_step_gets_its_two_views_links_and_superscript_citations() -> None:
    for document, context in _cases("citations"):
        hidden = unread_spans(document, context)
        marks, cited = _old_marks_and_citations(document, context)
        characters_read = Category.CHARACTERS not in context.switched_off
        language = context.language.split("-", 1)[0].lower()
        for view in second_run("citations", document, context).blocks():
            index, block = view.index, view.block
            if not block.text.strip():
                continue
            unread = hidden.get(index, [])
            joined = (
                citations._joined_outside(block.text, context.language, unread)
                if characters_read
                else []
            )
            marked = view.through("marked")
            assert sorted(
                [*marked.unread(Unread.HIDDEN_RUNS), *marked.unread(Unread.DROPPED_ACCENTS)]
            ) == sorted(unread)
            assert list(marked.unread(Unread.JOINED_ACCENTS)) == joined
            assert list(view.unread(Unread.JOINED_ACCENTS)) == joined
            with_marks, kept_marks = read_around(block.text, sorted([*unread, *joined]))
            assert marked.read == with_marks
            links = [
                (kept_marks[s], kept_marks[e - 1] + 1 if e > s else kept_marks[s])
                for s, e in link_removals(with_marks, block.kind, block.label, language)
            ]
            assert list(marked.unread(Unread.LINKS)) == links
            unread = citations._with_marks(unread, marks.get(index, []))
            assert _cut(view) == unread
            text, kept = read_around(block.text, sorted([*unread, *joined]))
            assert view.read == text
            assert list(view.unread(Unread.SUPERSCRIPT_CITATIONS)) == cited.get(index, [])
            # its rules read a bracket's interval through the clean-up characters (#208)
            each = pieces_through_unread(
                text, lambda read: [Candidate(at, at + 1, "c", "c") for at in range(len(read))]
            )
            left_in = {group[0].start for group in each}
            cleaned = {start for start, _ in unread_in(Unread.CLEAN_UP, text, language)}
            assert cleaned == set(range(len(text))) - left_in
            found = _word_edits("citations", index)(text)
            old = citations._with_joined(edits_around(found, kept, unread), joined)
            assert view.edits(_word_edits("citations", index)) == old


@pytest.mark.deep
def test_the_links_step_reads_without_the_hidden_runs() -> None:
    for document, context in _cases("links"):
        hidden = hidden_removals(document, context)
        for view in second_run("links", document, context).blocks():
            unread = hidden.get(view.index, [])
            text, kept = read_around(view.block.text, unread)
            assert _cut(view) == sorted(unread)
            assert view.read == text
            found = _word_edits("links", view.index)(text)
            assert view.edits(_word_edits("links", view.index)) == edits_around(found, kept, unread)


@pytest.mark.deep
def test_the_line_end_hyphens_step_reads_its_signs_through_the_clean_up_characters() -> None:
    """Its rules read the printed text; where the German statistics step reads a sign after
    a split word is asked through the clean-up characters (`hyphens._signs_read`)."""
    for document, context in _cases("line-end-hyphens"):
        run = second_run("line-end-hyphens", document, context)
        for index, block in enumerate(document.blocks):
            assert run.block(index).read == block.text
            view = run.block(index).through("signs")
            assert _view_pieces(view, "line-end-hyphens") == _as_pieces(
                pieces_through_unread(block.text, _word_candidates)
            )


@pytest.mark.deep
def test_the_footnote_places_step_reads_without_marks_and_superscript_citations() -> None:
    for document, context in _cases("footnote-places"):
        _, pairs = FootnoteStep().marked(document, context)
        removed: dict[int, list[tuple[int, int]]] = {
            index: list(spans) for index, spans in superscript_citations(document, context).items()
        }
        for edit, _ in pairs:
            removed.setdefault(edit.span.block, []).append((edit.span.start, edit.span.end))
        run = second_run("footnote-places", document, context)
        for index in range(len(document.blocks)):
            view = run.block(index)
            module = [
                *view.unread(Unread.SUPERSCRIPT_CITATIONS),
                *view.unread(Unread.FOOTNOTE_MARKS),
            ]
            assert module == removed.get(index, [])


@pytest.mark.deep
def test_the_kinds_rules_ask_about_in_a_text_are_what_they_asked_before() -> None:
    """The Unicode step asks where links and guessed citations go, the units step where the
    guess goes, the abbreviations and statistics steps where links go: in a text alone."""
    for document in _documents():
        tag = document.language
        for block in document.blocks:
            text = block.text
            if not text.strip() or len(text) > 2000:
                continue
            # the Unicode step's own caches of them before the view (`characters._links`,
            # `characters._citations`)
            assert unread_in(Unread.LINKS, text, tag) == tuple(
                link_removals(text, BlockKind.PARAGRAPH, "", tag)
            )
            assert unread_in(Unread.CITATION_GUESS, text, tag) == tuple(
                citations.citation_removals(text, tag)
            )
            # the units step's own cache of it before the view (`units._citation_removals`)
            assert unread_in(Unread.CITATION_GUESS, text, "en") == tuple(
                citations.citation_removals(text, "en")
            )
            assert unread_in(Unread.LINKS, text, tag, block.kind, block.label) == tuple(
                link_removals(text, block.kind, block.label, tag)
            )
            # the German statistics step's interval after a removed link (`ci_runs_de`)
            assert unread_in(Unread.LINKS, text, "de") == tuple(
                link_removals(text, BlockKind.PARAGRAPH, "", "de")
            )


def test_every_row_s_rules_are_read_with_the_switches_aside() -> None:
    """What a step's rules ask about inside a text was never asked with the job's switches."""
    assert all(read.regardless for row in rows().values() for read in row.rules)
    assert Read(Unread.LINKS, regardless=True) in rows()["statistics"].rules


def test_the_sample_prose_blocks_are_the_view_s_blocks() -> None:
    for document in _documents()[:3]:
        context = StepContext(document.language)
        assert [view.index for view in second_run("abbreviations", document, context).blocks()] == [
            index for index, block in enumerate(document.blocks) if read_as_prose(block, context)
        ]
