"""How far the citation guess strays from the citations step (#1510).

The units and Unicode steps ask where the citations step removes text through a guess
(`readings.Unread.CITATION_GUESS`) that judges a block's text alone, so that it never asks
the units step's readings, which ask it in turn (#1515). The ruling is to keep the guess as
it is and pin how far it strays: here every place the guess and the step's own remove edits
differ is listed with its cause, on the corpus sample and on a made-up block for each cause,
and a difference not listed fails. Whether the guess is brought in line with the step is
decided later, with the numbers of the settle check (#1522).

The two steps ask the guess in two forms: the units step in the job's language without its
region ("de" for "de-AT"), the Unicode step in the job's whole language tag ("de-AT", its
row's `whole_tag`). The corpus comparison asks in both forms against the same recorded
differences; each made-up block asks as the units step does. Both forms read a tag's
language words ("de-AT" as "de", #1495), so they agree on a regional tag.
"""
# ruff: noqa: RUF001 (the made-up blocks hold accents and superscripts)

import os
from collections import Counter
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import pytest

from sci2audio.core import Block, BlockKind, Document, EditKind, Section
from sci2audio.extraction import extract_epub, extract_markdown, extract_pdf, extract_text
from sci2audio.layout import build_document
from sci2audio.testing import SAMPLE_DOCUMENTS, make_document
from sci2audio.textprep import DEFAULT_SWITCHED_OFF, Category, Status, StepContext, run_steps
from sci2audio.textprep.citations import CitationStep
from sci2audio.textprep.readings import Unread, unread_in

GUESS = "guess only"  # the guess removes it, the step does not
STEP = "step only"  # the step removes it, the guess does not

# why the guess and the step differ: what the step knows and the guess does not
READINGS = "no other steps' readings"  # the units step's, which ask the guess (#1032, #1329)
HIDDEN = "hidden runs and marks"  # the step reads without the hidden runs and marks (#341)
SUPERSCRIPTS = "superscript citations"  # found from the file's tags and the list (#100)
KEYS = "reference-list keys"  # the keys the document's entries print (#254, #377)
EDITIONS = "edition signal"  # the document cites two editions: page pairs cite (D-812)
BLOCK = "block kind and label"  # the step reads only the blocks read as prose
SWITCHES = "switches"  # the job's category switches (#628)
PIECES = "pieces beside a dropped accent"  # the step's edit is cut around it (#127)
CAUSES = (READINGS, HIDDEN, SUPERSCRIPTS, KEYS, EDITIONS, BLOCK, SWITCHES, PIECES)

# the two forms in which steps ask the guess
AS_UNITS = "as the units step asks"  # in the job's language without its region
AS_UNICODE = "as the Unicode step asks"  # in the job's whole language tag


def _differences(
    document: Document,
    switched_off: frozenset[Category] = DEFAULT_SWITCHED_OFF,
    asked: str = AS_UNITS,
) -> Counter[tuple[str, str]]:
    """Each span, as printed, that the guess, `asked` in one of the two forms, finds in a
    block's text and the citations step, run alone on the document, does not remove there,
    or the other way round; a span is the same only with the same start and end."""
    run = run_steps(document, StepContext(document.language), [CitationStep()], switched_off)
    removed: dict[int, set[tuple[int, int]]] = {}
    for outcome in run.outcomes:
        edit = outcome.edit
        if outcome.status is Status.ACCEPTED and edit.kind is EditKind.REMOVE:
            removed.setdefault(edit.span.block, set()).add((edit.span.start, edit.span.end))
    whole = asked == AS_UNICODE
    language = document.language if whole else document.language.split("-", 1)[0].lower()
    found: Counter[tuple[str, str]] = Counter()
    for index, block in enumerate(document.blocks):
        guess = set(unread_in(Unread.CITATION_GUESS, block.text, language))
        step = removed.get(index, set())
        found.update((GUESS, block.text[start:end]) for start, end in guess - step)
        found.update((STEP, block.text[start:end]) for start, end in step - guess)
    return found


# ---- made-up blocks, one or more for each cause ------------------------------------------


@dataclass(frozen=True)
class _Case:
    """A made-up document where the guess strays for one cause, the differences it shows,
    and the same text without that cause, where the guess and the step agree."""

    cause: str
    strays: Document
    differences: tuple[tuple[str, str], ...]
    agrees: Document
    switched_off: frozenset[Category] = DEFAULT_SWITCHED_OFF
    asked: str = AS_UNITS


_NOTEREF = ("sup", "role:doc-noteref", "link:b1l0")
_NOTE = Block(BlockKind.FOOTNOTE, "1 A note.", label="1")
_LISTED = [
    (BlockKind.HEADING, "References"),
    (BlockKind.PARAGRAPH, "1. Doe, J. Study 1. J. Ex. 1, 1–9."),
    (BlockKind.PARAGRAPH, "2. Roe, J. Study 2. J. Ex. 2, 1–9."),
]
_RAISED = "Noise was shown before.1 and later.2 Again.1"  # three places: the gate (#1506)
_KEYED = "As shown [MH17], it holds."
_PAGES = "As said (153/150), it holds."
_JOINED = "Then it and https://x.org/a (Lee, 2019) and more."
_GERMAN = "So ist es (Müller u. a., 2019)."

CASES = {
    # the units step reads "1 kg" as "ein Kilogramm", so a second run finds "[1]" glued to a
    # word, which the step removes; the guess cannot ask that reading (#1032)
    "a reading of the units step": _Case(
        READINGS,
        make_document([(BlockKind.PARAGRAPH, "Es sind [1]1 kg hier.")], "de"),
        ((STEP, "[1]"),),
        make_document([(BlockKind.PARAGRAPH, "Es sind [1]1 Äpfel hier.")], "de"),
    ),
    "a hidden run inside a citation": _Case(
        HIDDEN,
        make_document(
            [(BlockKind.PARAGRAPH, "Noise matters (Smith, [x] 2019) here.")],
            tags={0: [(22, 25, "hidden")]},
        ),
        ((STEP, " (Smith,"), (STEP, " 2019)")),
        make_document([(BlockKind.PARAGRAPH, "Noise matters (Smith, [x] 2019) here.")]),
    ),
    # without the mark "CI [1, 2]" is an interval, which stays (#341)
    "a footnote mark before a bracket": _Case(
        HIDDEN,
        make_document(
            [(BlockKind.PARAGRAPH, "So CI¹ [1, 2] here."), _NOTE], tags={0: [(5, 6, _NOTEREF)]}
        ),
        ((GUESS, " [1, 2]"),),
        make_document([(BlockKind.PARAGRAPH, "So CI [1, 2] here."), _NOTE]),
    ),
    "raised numbers of a numbered list": _Case(
        SUPERSCRIPTS,
        make_document(
            [(BlockKind.PARAGRAPH, _RAISED), *_LISTED],
            tags={0: [(23, 24, "sup"), (35, 36, "sup"), (43, 44, "sup")]},
            sections=[Section("References", 1, 1, 4)],
        ),
        ((STEP, "1"), (STEP, "2"), (STEP, "1")),
        make_document(
            [(BlockKind.PARAGRAPH, _RAISED), *_LISTED], sections=[Section("References", 1, 1, 4)]
        ),
    ),
    # the entry's own label goes too, as the step reads a reference list's text
    "a key the reference list prints": _Case(
        KEYS,
        make_document(
            [
                (BlockKind.PARAGRAPH, _KEYED),
                (BlockKind.HEADING, "References"),
                (BlockKind.PARAGRAPH, "[MH17] Maass, M.: A study. 2017."),
            ],
            sections=[Section("References", 1, 1, 3)],
        ),
        ((STEP, " [MH17]"), (STEP, "[MH17] ")),
        make_document([(BlockKind.PARAGRAPH, _KEYED)]),
    ),
    "a page pair where two editions are cited": _Case(
        EDITIONS,
        make_document(
            [
                (BlockKind.PARAGRAPH, "Heydorn (1974/2004) wrote it."),
                (BlockKind.PARAGRAPH, _PAGES),
            ],
            "de",
        ),
        ((STEP, " (153/150)"),),
        make_document([(BlockKind.PARAGRAPH, _PAGES)], "de"),
    ),
    "a running head": _Case(
        BLOCK,
        make_document([Block(BlockKind.FURNITURE, "Biggs et al. (2022). A paper.")]),
        ((GUESS, " (2022)."),),
        make_document([(BlockKind.PARAGRAPH, "Biggs et al. (2022). A paper.")]),
    ),
    # its notice is read in its place
    "a table": _Case(
        BLOCK,
        make_document([(BlockKind.TABLE, "Mean (Smith, 2019) 5")]),
        ((GUESS, " (Smith, 2019)"),),
        make_document([(BlockKind.PARAGRAPH, "Mean (Smith, 2019) 5")]),
    ),
    "the citations switched off": _Case(
        SWITCHES,
        make_document([(BlockKind.PARAGRAPH, "Shown (Smith, 2019) here.")]),
        ((GUESS, " (Smith, 2019)"),),
        make_document([(BlockKind.PARAGRAPH, "Shown (Smith, 2019) here.")]),
        DEFAULT_SWITCHED_OFF | {Category.CITATIONS},
    ),
    # with the links read, no join word goes past a link (#628)
    "the links switched off": _Case(
        SWITCHES,
        make_document([(BlockKind.PARAGRAPH, _JOINED)]),
        ((GUESS, " and"),),
        make_document([(BlockKind.PARAGRAPH, _JOINED)]),
        DEFAULT_SWITCHED_OFF | {Category.LINKS},
    ),
    "a dropped accent inside a citation": _Case(
        PIECES,
        make_document([(BlockKind.PARAGRAPH, "By Garc´ıa (Lee´, 2020) here.")]),
        ((GUESS, " (Lee´, 2020)"), (STEP, " (Lee"), (STEP, ", 2020)")),
        make_document([(BlockKind.PARAGRAPH, "By García (Lee, 2020) here.")]),
    ),
}


@pytest.mark.parametrize("case", CASES.values(), ids=list(CASES))
def test_the_guess_strays_from_the_step_for_each_known_cause(case: _Case) -> None:
    assert _differences(case.strays, case.switched_off, case.asked) == Counter(case.differences)
    assert _differences(case.agrees, asked=case.asked) == Counter()  # without the cause


@pytest.mark.parametrize("asked", [AS_UNITS, AS_UNICODE])
@pytest.mark.parametrize("tag", ["de", "de-AT", "de-DE"])
def test_the_guess_reads_a_regional_tag_by_its_language(tag: str, asked: str) -> None:
    # asked in the whole tag, the guess once judged "de-AT" with English words, where "u. a."
    # is no citation word; it reads its language's words in any tag, as the step does (#1495)
    document = make_document([(BlockKind.PARAGRAPH, _GERMAN)], tag)
    assert _differences(document, asked=asked) == Counter()


def test_every_known_cause_has_a_made_up_block() -> None:
    assert {case.cause for case in CASES.values()} == set(CAUSES)
    assert {cause for *_, cause in ON_THE_CORPUS} <= set(CAUSES)


# ---- the corpus sample ---------------------------------------------------------------------

# (document, side, the span as printed, how often, cause): every difference on the corpus and
# the sample documents, whichever are read
ON_THE_CORPUS = (
    ("arxiv2017-maass-privacyscore.pdf", STEP, " [EN16]", 2, KEYS),
    ("arxiv2017-maass-privacyscore.pdf", STEP, " [Fa14]", 1, KEYS),
    ("arxiv2017-maass-privacyscore.pdf", STEP, " [Ho16, Ma16]", 1, KEYS),
    ("arxiv2017-maass-privacyscore.pdf", STEP, " [MH17]", 1, KEYS),
    ("arxiv2017-maass-privacyscore.pdf", STEP, " [Ro14, Ro17]", 1, KEYS),
    ("arxiv2017-maass-privacyscore.pdf", STEP, " [Ze15]", 1, KEYS),
    # the reference list's own entry labels
    ("arxiv2017-maass-privacyscore.pdf", STEP, "[EN16] ", 1, KEYS),
    ("arxiv2017-maass-privacyscore.pdf", STEP, "[Fa14] ", 1, KEYS),
    ("arxiv2017-maass-privacyscore.pdf", STEP, "[Ho16] ", 1, KEYS),
    ("arxiv2017-maass-privacyscore.pdf", STEP, "[MH17] ", 1, KEYS),
    ("arxiv2017-maass-privacyscore.pdf", STEP, "[Ma16] ", 1, KEYS),
    ("arxiv2017-maass-privacyscore.pdf", STEP, "[Ro14] ", 1, KEYS),
    ("arxiv2017-maass-privacyscore.pdf", STEP, "[Ro17] ", 1, KEYS),
    ("arxiv2017-maass-privacyscore.pdf", STEP, "[Ze15] ", 1, KEYS),
    # the running head "Biggs et al. (2022). PyMedPhys: …" on four pages
    ("joss2022-biggs-pymedphys.pdf", GUESS, " (2022).", 4, BLOCK),
    # R's sessionInfo() printout in a CODE block: "[1] LC_CTYPE=C.UTF-8 … [4] LC_COLLATE …"
    # and the vector indices that follow
    ("computo2025-alquier-regmmd.pdf", GUESS, "\n[1]", 4, BLOCK),
    ("computo2025-alquier-regmmd.pdf", GUESS, "\n[4]", 1, BLOCK),
    ("computo2025-alquier-regmmd.pdf", GUESS, "\n[5]", 1, BLOCK),
    ("computo2025-alquier-regmmd.pdf", GUESS, "\n[7]", 1, BLOCK),
    ("computo2025-alquier-regmmd.pdf", GUESS, "\n[9]", 1, BLOCK),
    ("computo2025-alquier-regmmd.pdf", GUESS, "\n[10]", 1, BLOCK),
    ("computo2025-alquier-regmmd.pdf", GUESS, "\n[13]", 1, BLOCK),
    # the running head "Journal of Examples (2024) 3:1-9"
    ("furniture.txt", GUESS, " (2024)", 1, BLOCK),
    ("paper.txt", GUESS, " (2024)", 1, BLOCK),
    # every raised citation of the superscript-citation sample (#1505): the guess, judging
    # the text alone, sees plain digits after a word or a full stop
    *(
        ("sci2audio-sample-superscript-citations.pdf", STEP, printed, 1, SUPERSCRIPTS)
        for printed in (
            *("1", "2", "3,4", "5–8", "9", "10", "9,11–13", "14", "15", "16,17", "18–21"),
            *("22", "23", "24,25", "26–28", "29", "30", "31,32"),
        )
    ),
)

CORPUS = Path(__file__).resolve().parents[1] / "corpus"
# under the ci and dev profiles a fixed set: the German paper whose keys its reference list
# prints, a paper with running heads that cite, and two without a difference
SAMPLED = (
    "acl2023-chi-plue.pdf",
    "arxiv2017-maass-privacyscore.pdf",
    "joss2022-biggs-pymedphys.pdf",
    "sci2audio-sample-note.md",
)
_READ = {".pdf": extract_pdf, ".md": extract_markdown, ".txt": extract_text, ".epub": extract_epub}


def _corpus_paths() -> list[Path]:
    paths = sorted((CORPUS / "papers").glob("*.pdf"))
    for pattern in ("markdown/*.md", "text/*.txt", "epub/*.epub"):
        paths += sorted(CORPUS.glob(pattern))
    return paths


@cache
def _documents() -> tuple[tuple[str, Document], ...]:
    nightly = os.environ.get("HYPOTHESIS_PROFILE") == "nightly"
    corpus = [
        (path.name, build_document(_READ[path.suffix](path)))
        for path in _corpus_paths()
        if nightly or path.name in SAMPLED
    ]
    return (*corpus, *((d.content.source.name, d) for d in SAMPLE_DOCUMENTS))


@pytest.mark.parametrize("asked", [AS_UNITS, AS_UNICODE])
@pytest.mark.deep
def test_the_guess_strays_from_the_step_on_the_corpus_only_where_recorded(asked: str) -> None:
    """A failure names each document whose differences are not the recorded ones. A new
    difference is a regression of the guess or the step, unless a new sample document or a
    corrected truth file explains it: then add its row to `ON_THE_CORPUS` with its cause, and
    a made-up block for a cause not yet listed. A recorded difference gone is the guess
    brought closer to the step: remove its row."""
    documents = _documents()
    assert len({name for name, _ in documents}) == len(documents)  # no name read twice
    read = dict(documents)
    found = {name: _differences(document, asked=asked) for name, document in read.items()}
    recorded: dict[str, Counter[tuple[str, str]]] = {name: Counter() for name in read}
    for name, side, printed, count, _ in ON_THE_CORPUS:
        if name in read:
            recorded[name][side, printed] += count
    assert found == recorded


def test_the_recorded_differences_name_documents_that_exist() -> None:
    names = {path.name for path in _corpus_paths()}
    names |= {document.content.source.name for document in SAMPLE_DOCUMENTS}
    assert {name for name, *_ in ON_THE_CORPUS} <= names
    assert set(SAMPLED) <= names
