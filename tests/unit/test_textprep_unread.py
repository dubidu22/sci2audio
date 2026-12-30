"""The second-run view: a step's blocks as a second run reads them, without the unread spans
the built-in steps remove (#1515, #1516). Checked through the view's interface and against
what each owning step proposes when run alone; the second-run tests check the listening
script through the runner."""
# ruff: noqa: RUF001, RUF002 (the texts hold the accents and superscripts the steps read through)

import ast
import importlib
from collections.abc import Callable, Iterator, Sequence
from dataclasses import fields, replace
from pathlib import Path

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from sci2audio.core import Block, BlockKind, Document, Edit, EditKind, Section, Span, TextLine
from sci2audio.testing import make_document
from sci2audio.textprep import BUILT_IN_STEPS, StepContext, readings, run_steps
from sci2audio.textprep.characters import ACCENTS, INVISIBLE, SOFT_HYPHEN
from sci2audio.textprep.footnotes import hint_spans
from sci2audio.textprep.readings import (
    Read,
    ReadingsError,
    ReadingsLoopError,
    Row,
    Unread,
    UnreadError,
    kinds,
    questions,
    readings_of,
    rows,
    second_run,
    unread_in,
    unread_spans,
)
from sci2audio.textprep.runner import Status
from sci2audio.textprep.steps import Category

EN = StepContext("en")
STEPS = {step.id: step for step in BUILT_IN_STEPS}

# ---- the table ---------------------------------------------------------------------------


def _said(reads: Sequence[Read]) -> list[str]:
    said = []
    for read in reads:
        notes = [
            note
            for note, on in (
                ("regardless of the switches", read.regardless),
                ("in the whole tag", read.whole_tag),
                ("apart", read.apart),
                ("left in", read.left_in),
            )
            if on
        ]
        said.append(read.kind.value + (f" ({', '.join(notes)})" if notes else ""))
    return said


def _described(row: Row) -> dict[str, list[str]]:
    described = {"reads": _said(row.reads)}
    described |= {f"set {name}": _said(reads) for name, reads in row.sets.items()}
    described |= {f"view of {step}": _said([read]) for step, read in row.views.items()}
    if row.rules:
        described["rules"] = _said(row.rules)
    return described


MARKS = [
    "footnote marks",
    "hidden runs",
    "affiliation marks",
    "superscript citations",
    "back-links",
    "note labels",
]
CLEAN_UP = "clean-up characters (regardless of the switches)"
CITATIONS_READ = [
    "hidden runs",
    "dropped accents (apart)",
    "joined accents (apart)",
    "footnote marks (apart)",
    "hidden runs",
    "affiliation marks",
    "superscript citations",
    "back-links",
    "note labels",
]
ANYWAY = "regardless of the switches"

# what each step read through before the view (#1516): the old helpers each step called.
# Since then: the abbreviations step's rules ask where citations go (#405), the units
# step's what the links step removes (#540), and the numbers step's rules both, as the units
# step's (#1735); the statistics step finds the abbreviations in the abbreviations step's
# own view, with the accents dropped after them (#1742). Every step that read the marks, and the
# citations step, reads a note without its back-links (#1568), and all but the links step
# without its label (#2353). No step asks for links in the job's whole tag: a tag with a
# region reads them as its language (#1567). The links step reads past the marks, as the
# steps after it do, so the citations step finds its links in its own reading, with the
# marks left out (#1492).
READ_THROUGH_TODAY = {
    "abbreviations": {
        "reads": [*MARKS, CLEAN_UP],
        "rules": [f"links ({ANYWAY})", f"citation guess ({ANYWAY})"],
    },
    # new with its step (#1701): a bracket as a second run sees it, the citations gone
    "acronyms": {"reads": [*MARKS, "citation guess", CLEAN_UP]},
    # its rules judge a slash past an accent dropped after a word read (#1390); its view
    # past a citation that goes (#1422)
    "slashes": {"reads": [*MARKS, "citation guess", CLEAN_UP], "rules": ["dropped accents"]},
    "units": {
        "reads": [*MARKS, CLEAN_UP],
        "rules": [f"citation guess ({ANYWAY})", f"links ({ANYWAY})"],
    },
    "numbers": {
        "reads": [*MARKS, CLEAN_UP],
        "set editions": ["links", *MARKS, CLEAN_UP],
        "set minus": [*MARKS, "citation guess", CLEAN_UP],
        "rules": [f"citation guess ({ANYWAY})", f"links ({ANYWAY})"],
    },
    "statistics": {
        "reads": [*MARKS, "dropped accents", CLEAN_UP],
        "set derivation": ["hidden runs"],
        "set operands": [*MARKS, "citation guess", "links", "dropped accents", CLEAN_UP],
        "set abbreviations": [*MARKS, CLEAN_UP],
        # "CI" after a percentage past a removed citation (#1423)
        "set citations": [*MARKS, "dropped accents", "citation guess", CLEAN_UP],
        "view of links": ["links"],
        "rules": [f"links ({ANYWAY})"],
    },
    "citations": {
        "reads": CITATIONS_READ,
        "set links": [*CITATIONS_READ, f"links ({ANYWAY}, left in)"],
        "rules": [f"links ({ANYWAY})", CLEAN_UP],
    },
    # a note of nothing but links goes whole with its label, read by the step itself (#2045)
    "links": {"reads": MARKS[:-1]},
    # its rules find a hyphen at a line end past the accents and the clean-up characters the
    # Unicode step removes (#1948, #2128)
    "line-end-hyphens": {
        "reads": [],
        "set signs": [CLEAN_UP],
        "rules": ["dropped accents", "clean-up characters"],
    },
    "unicode-clean-up": {
        "reads": [],
        "rules": [
            f"links ({ANYWAY})",
            f"citation guess ({ANYWAY}, in the whole tag)",
        ],
    },
    "footnote-places": {"reads": ["superscript citations", f"footnote marks ({ANYWAY})"]},
}


def test_each_step_s_row_names_the_unread_spans_it_read_through_before_the_view() -> None:
    assert {step: _described(row) for step, row in rows().items()} == READ_THROUGH_TODAY


def test_every_row_is_a_built_in_step_and_every_kind_is_removed_by_one() -> None:
    assert set(rows()) <= set(STEPS)
    for name, kind in kinds().items():
        assert STEPS[kind.owner].category is kind.category, name
    assert set(kinds()) == set(Unread)
    assert [name for name, kind in kinds().items() if kind.guess] == [Unread.CITATION_GUESS]


def test_the_clean_up_characters_are_read_through_last() -> None:
    """They are judged by what is read beside them, after every other kind is left out."""
    for row in rows().values():
        for reads in (row.reads, *row.sets.values()):
            kinds_read = [read.kind for read in reads]
            if Unread.CLEAN_UP in kinds_read:
                assert kinds_read.index(Unread.CLEAN_UP) == len(kinds_read) - 1


# ---- refusals ---------------------------------------------------------------------------

PAPER = make_document([(BlockKind.PARAGRAPH, "See Fig. 3 at https://x.org/a here.")])


def test_a_step_without_a_row_is_refused() -> None:
    with pytest.raises(UnreadError, match="no-such-step"):
        second_run("no-such-step", PAPER, EN)


def test_a_kind_a_set_or_a_view_the_row_does_not_name_is_refused() -> None:
    view = next(second_run("abbreviations", PAPER, EN).blocks())
    with pytest.raises(UnreadError, match="links"):
        view.unread(Unread.LINKS)
    with pytest.raises(UnreadError, match="editions"):
        view.through("editions")
    with pytest.raises(UnreadError, match='view of "links"'):
        view.takes("links", [])
    assert issubclass(UnreadError, ReadingsError)  # refused as an undeclared readings question


@pytest.mark.parametrize(
    "made",
    [
        lambda read: Edit(Span(0, 0, len(read) + 1), EditKind.REPLACE, "r", "abbreviations", "x"),
        lambda read: Edit(Span(1, 0, 1), EditKind.REPLACE, "r", "abbreviations", "x"),
        lambda read: Edit(Span(0, 1, 1), EditKind.PAUSE, "r", "abbreviations"),
    ],
    ids=["past the text", "another block", "a pause"],
)
def test_an_edit_that_cannot_be_put_back_is_a_programming_error(
    made: Callable[[str], Edit],
) -> None:
    view = next(second_run("abbreviations", PAPER, EN).blocks())
    with pytest.raises(ValueError, match="edit"):
        view.edits(lambda read: [made(read)])


def test_a_stand_in_has_the_length_of_the_block_s_text() -> None:
    view = next(second_run("units", PAPER, EN).blocks())
    with pytest.raises(ValueError, match="length"):
        view.standing_in("short")
    assert view.standing_in(view.printed.upper()).read == view.printed.upper()


def test_a_kind_found_for_a_whole_document_is_not_asked_in_one_text() -> None:
    with pytest.raises(UnreadError, match="whole document"):
        unread_in(Unread.HIDDEN_RUNS, "text", "en")


def test_a_guess_has_no_step_that_removes_just_it() -> None:
    with pytest.raises(UnreadError, match="guess"):
        unread_spans(Unread.CITATION_GUESS, PAPER, EN)


# ---- loops ------------------------------------------------------------------------------


def _reached(start: str) -> set[str]:
    asked, seen, todo = questions(), set(), [start]
    while todo:
        for needed in asked[todo.pop()]:
            if needed not in seen:
                seen.add(needed)
                todo.append(needed)
    return seen


def test_no_question_of_readings_and_unread_spans_asks_itself_along_any_chain() -> None:
    asked = questions()
    assert all(set(needed) <= set(asked) for needed in asked.values())

    def walk(question: str, path: tuple[str, ...]) -> None:
        assert question not in path, " → ".join((*path, question))
        for needed in asked[question]:
            walk(needed, (*path, question))

    for question in asked:
        walk(question, ())


def test_the_citation_guess_asks_only_for_links_and_never_for_the_units_step() -> None:
    """#1515: the units step asks the guess (#1032), so the guess must never ask the units
    step's readings, as the citations step's own finder does. Of the unread spans it asks
    only links, which ask only the abbreviations step's readings with every link still in
    the text, which ask nothing (#1116); the clean-up characters its rules read through ask
    nothing."""
    asked = questions()["citation guess"]
    kinds_asked = [question for question in asked if question in kinds()]
    assert kinds_asked == ["links", "clean-up characters"]
    assert {question: questions()[question] for question in kinds_asked} == {
        "links": (readings.BEFORE_LINKS,),
        "clean-up characters": (),
    }
    assert questions()[readings.BEFORE_LINKS] == ()
    assert "units" not in _reached("citation guess")
    assert "citation guess" in _reached("units")


@pytest.mark.parametrize(
    ("text", "english", "german"),
    [
        ("It is 5 kg (Smith, 2019) > 3x here.", [(10, 24)], [(10, 24)]),
        (
            "Weights of 3 kg (Lee et al., 2020; Roe, 2021) rose to 4 mg/kg.",
            [(15, 45)],
            [(15, 45)],
        ),
        (
            "See https://x.org/a (Smith, 2019), e.g. here [1, 2].",
            [(20, 35), (44, 51)],
            [(19, 33), (44, 51)],
        ),
        ("Es wiegt 5 kg (Müller u. a., 2019) z.B.(Müller, 2019)00X.", [], [(13, 34), (39, 53)]),
        # read without the accents the Unicode step drops or joins, put back over them; an
        # aside run of citations is one span, its "and" in it (#1392)
        (
            "By Garc´ıa (´Marasovic, 2019) and (Lee´, 2020) here.",
            [(10, 46)],
            [(10, 29), (33, 46)],
        ),
        (
            "See https://x.org/a´ (Smith, 2019) [1, 2] Now.",
            [(21, 42)],
            [(20, 41)],
        ),
        # only a removed link before it, the run starts the sentence: before a lower-case
        # word it is the subject, its names read (#2017); German keeps "See" as a word
        (
            "See https://x.org/a´ (Smith, 2019) [1, 2] now.",
            [(21, 22), (27, 34)],
            [(20, 41)],
        ),
    ],
)
def test_the_citation_guess_answers_through_the_module_without_asking_the_units_step(
    text: str, english: list[tuple[int, int]], german: list[tuple[int, int]], clean_caches: None
) -> None:
    """Through the module the guess's questions are checked against its entry: a question
    for the units step's readings would be refused. Its answers are those the citations
    module gave before the module read the guess's text (#1521)."""
    assert unread_in(Unread.CITATION_GUESS, text, "en") == tuple(english)
    assert unread_in(Unread.CITATION_GUESS, text, "de") == tuple(german)


def test_the_citation_guess_is_kept_by_the_edition_signal_too(clean_caches: None) -> None:
    """One text asked with and without the document's edition signal gets two answers: the
    page pair goes only where the document cites two editions (D-812, #2094)."""
    text = "1998 (153/150)."
    assert unread_in(Unread.CITATION_GUESS, text, "de") == ()
    assert unread_in(Unread.CITATION_GUESS, text, "de", editions=True) == ((4, 14),)
    assert unread_in(Unread.CITATION_GUESS, text, "de") == ()
    # a text's own edition pair is the signal without the document's (#1414)
    own = "1998 (1988/2019, 153/150)."
    assert unread_in(Unread.CITATION_GUESS, own, "de") == ((4, 25),)


def test_a_view_asks_the_citation_guess_with_the_document_s_edition_signal() -> None:
    """A step's view cuts what the citations step removes, which knows the signal in another
    block (#2094)."""
    blocks = ["Ruthard (1988/2019) beschreibt es.", "1998 (153/150) hier."]
    document = make_document([(BlockKind.PARAGRAPH, text) for text in blocks], "de")
    view = second_run("acronyms", document, StepContext("de")).block(1)
    assert view.unread(Unread.CITATION_GUESS) == ((4, 14),)
    alone = make_document([(BlockKind.PARAGRAPH, blocks[1])], "de")
    view = second_run("acronyms", alone, StepContext("de")).block(0)
    assert view.unread(Unread.CITATION_GUESS) == ()


@pytest.fixture
def clean_caches() -> Iterator[None]:
    caches = (readings._read, readings._links, readings._guess)
    for cached in caches:
        cached.cache_clear()
    yield
    for cached in caches:
        cached.cache_clear()


def test_a_loop_between_readings_and_unread_spans_is_refused_naming_them(
    monkeypatch: pytest.MonkeyPatch, clean_caches: None
) -> None:
    def asking(text: str, language: str) -> tuple[readings.Reading, ...]:
        unread_in(Unread.LINKS, text, language)
        return ()

    def links(*_: object) -> tuple[tuple[int, int], ...]:
        readings_of("asking", "5 kg", "en")
        return ()

    monkeypatch.setitem(readings._finders(), "asking", readings.Finder(asking, ("links",)))
    real = kinds()[Unread.LINKS]
    monkeypatch.setitem(
        readings._KINDS,
        Unread.LINKS,
        readings.Kind(real.owner, real.category, real.placement, asks=("asking",)),
    )
    monkeypatch.setattr(readings, "_links", links)
    with pytest.raises(ReadingsLoopError) as refused:
        readings_of("asking", "5 kg", "en")
    assert refused.value.steps == ("asking", "links", "asking")
    assert "asking → links → asking" in str(refused.value)


def test_the_guess_asking_the_units_step_would_be_refused(
    monkeypatch: pytest.MonkeyPatch, clean_caches: None
) -> None:
    def guess(text: str, language: str, editions: bool) -> tuple[tuple[int, int], ...]:
        readings_of("units", text, language)
        return ()

    monkeypatch.setattr(readings, "_guess", guess)
    with pytest.raises(ReadingsError, match=r'"citation guess" asks for "units"'):
        unread_in(Unread.CITATION_GUESS, "5 kg (Smith, 2019)", "en")


def test_a_step_s_readings_ask_the_kinds_its_rules_name() -> None:
    """The abbreviations step's readings ask where the links step removes text (#253), which
    its row names, and so do the numbers step's (#1735); the acronyms step's readings name no
    kind."""
    assert readings._may_ask("abbreviations", Unread.LINKS)
    assert readings._may_ask("numbers", Unread.LINKS)
    assert not readings._may_ask("acronyms", Unread.LINKS)
    assert readings._may_ask("citation guess", "statistics")
    assert not readings._may_ask("citation guess", "units")


# ---- a block read through the view -------------------------------------------------------


def _words(step: str, reason: str = "a word") -> Callable[[str], list[Edit]]:
    """Rules that read every word of the text handed to them as "W"."""

    def rules(read: str) -> list[Edit]:
        found, at = [], 0
        for word in read.split(" "):
            if word:
                found.append(Edit(Span(0, at, at + len(word)), EditKind.REPLACE, reason, step, "W"))
            at += len(word) + 1
        return found

    return rules


def test_a_result_over_a_hidden_run_comes_back_in_the_pieces_beside_it() -> None:
    """#445: "e.[13]g." reads "for example" on both runs."""
    document = make_document(
        [(BlockKind.PARAGRAPH, "So e.[13]g. here")], tags={0: [(5, 9, "hidden")]}
    )
    view = next(second_run("abbreviations", document, EN).blocks())
    assert view.read == "So e.g. here"
    assert view.edits(_words("abbreviations"))[1:3] == [
        Edit(Span(0, 3, 5), EditKind.REPLACE, "a word", "abbreviations", "W"),
        Edit(Span(0, 9, 11), EditKind.REMOVE, "a word", "abbreviations"),
    ]


def test_a_result_takes_in_the_clean_up_characters_inside_it() -> None:
    """#159: a soft hyphen or zero-width space no longer hides "Fig." until a second run."""
    document = make_document([(BlockKind.PARAGRAPH, "See Fig\u200b. 3")])
    view = next(second_run("abbreviations", document, EN).blocks())
    assert view.read == "See Fig. 3"
    assert view.unread(Unread.CLEAN_UP) == ((7, 8),)
    assert view.edits(_words("abbreviations"))[1].span == Span(0, 4, 9)


def test_a_result_at_a_letter_starts_at_the_accent_joined_to_it() -> None:
    """#1329: "´Marasovic" is one name; the accent goes with its letter."""
    document = make_document([(BlockKind.PARAGRAPH, "By ´Marasovic here")])
    view = next(second_run("citations", document, EN).blocks())
    assert view.unread(Unread.JOINED_ACCENTS) == ((3, 4),)
    assert view.read == "By Marasovic here"
    assert view.edits(_words("citations"))[1].span == Span(0, 3, 13)


def test_a_mark_inside_a_hidden_run_goes_with_that_run() -> None:
    """In the citations step's view the hidden run is cut once, the marks it holds with it
    (#341); a view of marks only lists both."""
    text = "Noise matters1 here."
    document = make_document(
        [(BlockKind.PARAGRAPH, text), Block(BlockKind.FOOTNOTE, "1 A note.", label="1")],
        tags={
            0: [
                (6, 13, "hidden"),
                (13, 14, ("hidden", "sup", "role:doc-noteref", "link:b1l0")),
                (14, 15, "hidden"),
            ]
        },
    )
    citations = second_run("citations", document, EN).block(0)
    assert citations.unread(Unread.HIDDEN_RUNS) == ((5, 14),)
    assert citations.unread(Unread.FOOTNOTE_MARKS) == ()
    abbreviations = second_run("abbreviations", document, EN).block(0)
    assert abbreviations.unread(Unread.HIDDEN_RUNS) == ((5, 14),)
    assert abbreviations.unread(Unread.FOOTNOTE_MARKS) == ((13, 14),)


def test_signs_look_past_only_the_removals_the_job_enables() -> None:
    texts = ["x ≤ ((Smith, 2019)) / Table.", "≤https://a.org/xi.e.´ =", "∗⇒[1]−3.5"]
    document = make_document([(BlockKind.PARAGRAPH, text) for text in texts])
    off = StepContext("en", switched_off=frozenset({Category.LINKS, Category.CITATIONS}))
    on = second_run("statistics", document, EN)
    kept = second_run("statistics", document, off)
    assert on.block(0).through("operands").read == "x ≤ / Table."
    assert kept.block(0).through("operands").read == texts[0]
    assert on.block(1).through("operands").read == "≤ ="
    assert kept.block(1).through("operands").read == "≤https://a.org/xi.e. ="
    assert second_run("numbers", document, EN).block(2).through("minus").read == "∗⇒−3.5"
    assert second_run("numbers", document, off).block(2).through("minus").read == texts[2]


def test_the_kinds_follow_the_job_s_switches_unless_the_row_takes_them_regardless() -> None:
    document = make_document(
        [(BlockKind.PARAGRAPH, "So e.[13]g. here x ¯ 3\u200b.")], tags={0: [(5, 9, "hidden")]}
    )
    off = StepContext("en", switched_off=frozenset({Category.PAGE_FURNITURE, Category.CHARACTERS}))
    view = next(second_run("statistics", document, off).blocks())
    assert view.unread(Unread.HIDDEN_RUNS) == ()
    assert view.unread(Unread.DROPPED_ACCENTS) == ()
    assert view.unread(Unread.CLEAN_UP) == ((19, 20), (22, 23))  # taken regardless


def test_a_row_that_takes_the_clean_up_characters_with_the_switch_reads_them_when_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    document = make_document([(BlockKind.PARAGRAPH, "So x ¯ 3\u200b.")])
    off = StepContext("en", switched_off=frozenset({Category.CHARACTERS}))
    monkeypatch.setitem(readings._ROWS, "slashes", Row(reads=(Read(Unread.CLEAN_UP),)))
    view = next(second_run("slashes", document, off).blocks())
    assert view.read == document.blocks[0].text
    assert view.unread(Unread.CLEAN_UP) == ()
    assert next(second_run("slashes", document, EN).blocks()).read == "So x  3."


def test_whether_the_links_step_takes_a_piece_is_answered_in_its_own_view() -> None:
    """#567: the statistics step asks it of a reading cut by a hidden run."""
    text = "Data [x]https://x.org/a here"
    document = make_document([(BlockKind.PARAGRAPH, text)], tags={0: [(5, 8, "hidden")]})
    view = next(second_run("statistics", document, EN).blocks())
    inside = Edit(Span(0, 11, 13), EditKind.REMOVE, "r", "statistics")
    beside = Edit(Span(0, 0, 4), EditKind.REMOVE, "r", "statistics")
    assert view.takes("links", [beside, inside])
    assert not view.takes("links", [beside])
    links_off = StepContext("en", switched_off=frozenset({Category.LINKS}))
    assert not next(second_run("statistics", document, links_off).blocks()).takes("links", [inside])


def test_another_named_set_reads_the_same_block_through_other_kinds() -> None:
    text = "Data at https://x.org/a (1988/2019) at 153/150."
    document = make_document([(BlockKind.PARAGRAPH, text)])
    view = next(second_run("numbers", document, EN).blocks())
    assert view.read == text
    editions = view.through("editions")
    assert editions.unread(Unread.LINKS) == unread_spans(Unread.LINKS, document, EN)[0]
    assert editions.read == "Data (1988/2019) at 153/150."


# ---- placement (#434, #445) ---------------------------------------------------------------

_PIECES = st.sampled_from(
    [
        "word",
        "e.g.",
        "x",
        "5",
        "Fig.",
        "¯",
        "´",
        "\u200b",
        "\u00ad",
        "\u00ad\n",
        " ",
        "  ",
        ".",
        "a¨",
    ]
)


@st.composite
def _cut_blocks(draw: st.DrawFn) -> Document:
    """A paragraph of words, clean-up characters and accents, some runs of it hidden."""
    text, ranges = "", []
    for piece in draw(st.lists(_PIECES, min_size=1, max_size=16)):
        if draw(st.integers(0, 4)) == 0 and piece.strip() and "\n" not in piece:
            ranges.append((len(text), len(text) + len(piece), "hidden"))
        text += piece
    return make_document([(BlockKind.PARAGRAPH, text)], tags={0: ranges})


# a hidden run that starts with an accent the characters step drops: two cut spans start at
# the same place, the hidden run and the accent (#1584)
_ACCENT_HIDDEN = make_document([(BlockKind.PARAGRAPH, "ab´.cd")], tags={0: [(2, 4, "hidden")]})


@given(_cut_blocks(), st.sampled_from(["abbreviations", "statistics", "links"]))
@example(_ACCENT_HIDDEN, "abbreviations")
@example(_ACCENT_HIDDEN, "statistics")
def test_no_edit_overlaps_a_cut_span_and_a_result_across_one_comes_back_in_pieces(
    document: Document, step: str
) -> None:
    view = next(second_run(step, document, EN).blocks())
    reads = rows()[step].reads
    cut = [
        span
        for read in reads
        if kinds()[read.kind].placement is readings.Placement.CUT
        for span in view.unread(read.kind)
    ]
    absorbed = (
        {s for s, _ in view.unread(Unread.CLEAN_UP)}
        if Unread.CLEAN_UP in {r.kind for r in reads}
        else set()
    )
    found = _words(step)(view.read)
    placed = view.pieces(_words(step))
    assert len(placed) == len(found)
    for result, pieces in zip(found, placed, strict=True):
        assert pieces[0].kind is EditKind.REPLACE
        assert pieces[0].replacement == "W"
        assert all(p.kind is EditKind.REMOVE and p.reason == "a word" for p in pieces[1:])
        for piece in pieces:
            assert not any(s < piece.span.end and piece.span.start < e for s, e in cut), piece
        assert [p.span.start for p in pieces] == sorted(p.span.start for p in pieces)
        printed = "".join(
            document.blocks[0].text[at]
            for p in pieces
            for at in range(p.span.start, p.span.end)
            if at not in absorbed
        )
        assert printed == view.read[result.span.start : result.span.end]
        crossed = any(
            pieces[0].span.start < s and e <= pieces[-1].span.end for s, e in cut if s < e
        )
        assert (len(pieces) > 1) == crossed


@pytest.mark.parametrize(
    ("text", "cut", "made", "pieces"),
    [
        # one span inside: the first piece keeps the replacement, the rest is removed (#445)
        ("e.Xg.", [(2, 3)], None, [(0, 2, "R"), (3, 5, "")]),
        ("aXbYc", [(1, 2), (3, 4)], None, [(0, 1, "R"), (2, 3, ""), (4, 5, "")]),
        # overlapping or touching spans are one: no empty piece between them
        ("aXYb", [(1, 3), (2, 3)], None, [(0, 1, "R"), (3, 4, "")]),
        ("aXYb", [(1, 2), (2, 3)], None, [(0, 1, "R"), (3, 4, "")]),
        ("aXYb", [(1, 2), (1, 1), (2, 3)], None, [(0, 1, "R"), (3, 4, "")]),
        # whatever their order and nesting: one starting where another does, one inside
        # another, one starting inside another and ending after it (#1584)
        ("aXYb", [(1, 2), (1, 3)], None, [(0, 1, "R"), (3, 4, "")]),
        ("aXYZb", [(1, 4), (2, 3)], None, [(0, 1, "R"), (4, 5, "")]),
        ("aXYZb", [(1, 4), (1, 2), (2, 3)], None, [(0, 1, "R"), (4, 5, "")]),
        ("aXYZb", [(1, 3), (2, 4)], None, [(0, 1, "R"), (4, 5, "")]),
        ("aXYbZc", [(1, 2), (1, 3), (4, 5)], None, [(0, 1, "R"), (3, 4, ""), (5, 6, "")]),
        ("ab", [(1, 1)], None, [(0, 2, "R")]),  # an empty span cuts nothing
        ("aXbc", [(1, 2), (3, 3)], None, [(0, 1, "R"), (2, 4, "")]),
        # a span at the start or the end lies outside the result, which is not cut
        ("Xab", [(0, 1)], None, [(1, 3, "R")]),
        ("abX", [(2, 3)], None, [(0, 2, "R")]),
        # the clean-up characters are taken in, not cut around (D-150)
        ("a­b", [], None, [(0, 3, "R")]),
        ("a​bXc", [(3, 4)], None, [(0, 3, "R"), (4, 5, "")]),
        # an insertion (an empty result) is put back where it stands in print, never dropped
        ("aXb", [(1, 2)], [(1, 1)], [(2, 2, "R")]),
        ("ab13cd", [(2, 4)], [(2, 2), (4, 4)], [(4, 4, "R"), (6, 6, "R")]),
    ],
)
def test_a_result_is_put_back_in_the_pieces_beside_the_spans_it_crosses(
    monkeypatch: pytest.MonkeyPatch,
    text: str,
    cut: list[tuple[int, int]],
    made: list[tuple[int, int]] | None,
    pieces: list[tuple[int, int, str]],
) -> None:
    """Where the view cuts a result, with the spans it cuts placed by hand as hidden runs: a
    result over the whole text read, or the insertions `made`."""
    real = readings._producers()
    placed = {0: list(cut)}
    fake = replace(real, hidden=lambda *_: placed, marks=lambda *_: ({}, placed, {}, {}))
    monkeypatch.setattr(readings, "_producers", lambda: fake)
    reads = (Read(Unread.HIDDEN_RUNS), Read(Unread.CLEAN_UP, regardless=True))
    monkeypatch.setitem(readings._ROWS, "slashes", Row(reads=reads))
    view = second_run("slashes", make_document([(BlockKind.PARAGRAPH, text)]), EN).block(0)

    def rules(read: str) -> list[Edit]:
        spans = made if made is not None else [(0, len(read))]
        return [Edit(Span(0, s, e), EditKind.REPLACE, "why", "slashes", "R") for s, e in spans]

    found = view.edits(rules)
    assert [(e.span.start, e.span.end, e.replacement) for e in found] == pieces
    assert {e.reason for e in found} == {"why"}


# ---- agreement: each kind is what its own step removes ------------------------------------

# a tag with a region reads as its language unless a rule says otherwise (#1567)
LANGUAGE_TAGS = ["en", "de", "de-AT", "de-DE", "en-GB"]

_TEXT = st.sampled_from(
    ["Noise", "matters", "before.", "e.g.", "Fig. 3", "5 kg", "´", "¨", "Garc´ıa", "´e", "x ¯ 3",
     "\u200b", "\u00ad", "lo\u00ad\ngo", "https://x.org/a", "see https://x.org/b,", "doi:10.1/x",
     "matters¹", "before.²", "shown³", "noise¹,²", " ", " ", ", ", "Ann", "and",
     "(siehe https://x.org/c)", "vgl. https://x.org/d"]
)  # fmt: skip
_ROLES = st.sampled_from(["plain", "plain", "plain", "hidden", "page", "noteref", "sup", "back"])
_BACK_LINK = ("a", "role:doc-backlink", "link:b0l0")
_TAGS = {
    "hidden": ("span", "hidden"),
    "page": ("span", "epub:pagebreak", "role:doc-pagebreak"),
    "sup": ("sup",),
    "back": _BACK_LINK,  # a back-link outside a note is read (#1568)
}
# the note the noterefs link to, and where its back-links stand: none, after its text (glued
# or not, one or two), or its number as one at its start
_NOTES = st.sampled_from(
    [
        ("9 A note.", ()),
        ("9 A note. \u21a9\ufe0e", ((10, 12),)),
        ("9 A note.\u21a9", ((9, 10),)),
        ("9 A note. \u21a9 \u21a9", ((10, 11), (12, 13))),
        ("9 A note. [back]", ((10, 16),)),
        ("9 A note.", ((0, 1),)),
    ]
)


@st.composite
def _kind_documents(draw: st.DrawFn) -> Document:
    """A title block (an author with an affiliation mark), body paragraphs of words, links,
    accents and clean-up characters, some runs hidden, page breaks, noterefs, raised or
    tagged as back-links, a numbered reference list or none, and the note the noterefs link
    to, with its back-links or none (#1568)."""
    body = draw(st.integers(1, 3))
    listed = draw(st.sampled_from([0, 3]))
    note = 1 + body + (1 + listed if listed else 0)
    blocks: list[Block | tuple[BlockKind, str]] = [Block(BlockKind.PARAGRAPH, "Ann Lee1")]
    tags: dict[int, list[tuple[int, int, str | tuple[str, ...]]]] = {0: [(7, 8, "sup")]}
    for number in range(1, body + 1):
        text, ranges = "", []
        for piece, role in draw(st.lists(st.tuples(_TEXT, _ROLES), min_size=1, max_size=10)):
            if role != "plain" and piece.strip() and "\n" not in piece:
                tag = _TAGS.get(role, ("sup", "role:doc-noteref", f"link:b{note}l0"))
                ranges.append((len(text), len(text) + len(piece), tag))
            text += piece
        blocks.append((BlockKind.PARAGRAPH, text))
        tags[number] = ranges
    sections = []
    if listed:
        start = len(blocks)
        blocks.append((BlockKind.HEADING, "References"))
        blocks += [
            (BlockKind.PARAGRAPH, f"{n}. Doe, J. Study {n}. J. Ex. {n}, 1–9.")
            for n in range(1, listed + 1)
        ]
        sections = [Section("References", 1, start, len(blocks))]
    text, back_links = draw(_NOTES)
    blocks.append(Block(BlockKind.FOOTNOTE, text, label="9"))
    tags[note] = [(start, end, _BACK_LINK) for start, end in back_links]
    tag = draw(st.sampled_from(LANGUAGE_TAGS))
    return make_document(blocks, tag, tags=tags, sections=sections)


def _removed(document: Document, step: str, off: frozenset[Category]) -> list[Edit]:
    """The edits the step proposes alone that the runner accepts, in document order."""
    run = run_steps(document, StepContext(document.language), [STEPS[step]], off, strict=True)
    return [o.edit for o in run.outcomes if o.status is Status.ACCEPTED]


def _by_block(spans: Sequence[tuple[int, int, int]]) -> dict[int, tuple[tuple[int, int], ...]]:
    found: dict[int, list[tuple[int, int]]] = {}
    for block, start, end in sorted(spans):
        found.setdefault(block, []).append((start, end))
    return {block: tuple(spans) for block, spans in found.items()}


def _owned(
    kind: Unread, document: Document, off: frozenset[Category]
) -> dict[int, tuple[tuple[int, int], ...]]:
    """The spans of `kind` its owning step removes when run alone: its remove edits, and of
    the Unicode step's edits the accents it drops, the accents it joins and the invisible
    characters and soft hyphens it leaves out; of the footnotes step's remove edits, those of
    back-link runs are the back-links and the others the marks; of the citations step's, its
    superscript citations; of its introductions, those that take a printed label out, and the
    hints the notes already start with, which a second run sees in a label's place, are the
    note labels."""
    edits = _removed(document, kinds()[kind].owner, off)
    if kind is Unread.NOTE_LABELS:
        hints = hint_spans(document, StepContext(document.language, switched_off=off))
        return _by_block(
            [
                (e.span.block, e.span.start, e.span.end)
                for e in edits
                if e.span.end > e.span.start
                and e.reason.endswith(("is introduced by its mark", "no footnote hint is set"))
            ]
            + [(index, start, end) for index, spans in hints.items() for start, end in spans]
        )
    if kind in (Unread.FOOTNOTE_MARKS, Unread.BACK_LINKS):
        back = _back_link_characters(document)
        edits = [
            e
            for e in edits
            if e.kind is EditKind.REMOVE
            and (kind is Unread.BACK_LINKS)
            is all(
                (e.span.block, at) in back
                for at in range(e.span.start, e.span.end)
                if not document.blocks[e.span.block].text[at].isspace()
            )
        ]
    text = {e: document.blocks[e.span.block].text[e.span.start : e.span.end] for e in edits}
    if kind is Unread.DROPPED_ACCENTS:
        chosen = [e for e in edits if e.kind is EditKind.REMOVE and text[e] in ACCENTS]
    elif kind is Unread.JOINED_ACCENTS:
        return _by_block(
            [
                (e.span.block, at, at + 1)
                for e in edits
                if e.kind is EditKind.REPLACE
                for at in range(e.span.start, e.span.end)
                if document.blocks[e.span.block].text[at] in ACCENTS
            ]
        )
    elif kind is Unread.CLEAN_UP:
        return _by_block(
            [
                (e.span.block, at, at + 1)
                for e in edits
                for at in range(e.span.start, e.span.end)
                if _cleaned(document.blocks[e.span.block].text, at)
            ]
        )
    elif kind is Unread.SUPERSCRIPT_CITATIONS:
        # the citations step also removes asides its own rules find, such as a bracket its
        # links leave empty ("Noise(siehe https://x.org/c)", #1909): only its superscript
        # citations are this kind
        chosen = [
            e
            for e in edits
            if e.kind is EditKind.REMOVE and e.reason.startswith("superscript citation ")
        ]
    else:
        chosen = [e for e in edits if e.kind is EditKind.REMOVE]
    return _by_block([(e.span.block, e.span.start, e.span.end) for e in chosen])


def _back_link_characters(document: Document) -> set[tuple[int, int]]:
    """(block, offset) of every character in a run tagged as a back-link."""
    items = document.content.items()
    found = set()
    for index, block in enumerate(document.blocks):
        for part in block.parts:
            line = items[part.item][1]
            if not isinstance(line, TextLine):
                continue
            at = part.start
            for run in line.runs:
                if "role:doc-backlink" in run.tags:
                    found |= {(index, offset) for offset in range(at, at + len(run.text))}
                at += len(run.text)
    return found


def _cleaned(text: str, at: int) -> bool:
    """An invisible character, a soft hyphen or the line break a soft hyphen takes."""
    return (
        text[at] in INVISIBLE
        or text[at] == SOFT_HYPHEN
        or text[at - 1 : at + 1] == SOFT_HYPHEN + "\n"
    )


def _module(
    kind: Unread, document: Document, off: frozenset[Category]
) -> dict[int, tuple[tuple[int, int], ...]]:
    found = unread_spans(kind, document, StepContext(document.language, switched_off=off))
    if kind is Unread.CLEAN_UP:  # its stray accents are judged without readings: a guess
        return _by_block(
            [
                (block, start, end)
                for block, spans in found.items()
                for start, end in spans
                if _cleaned(document.blocks[block].text, start)
            ]
        )
    return found


AGREEING = [kind for kind in Unread if not kinds()[kind].guess]
# every switch the kinds follow, on, and each off alone: a kind's own (it reads nothing) and
# the others its finder depends on (superscript citations judged without the hidden runs or
# the marks of a switch that is off, affiliation marks without the footnote marks)
SWITCHES = {
    "all on": frozenset(),
    **{
        f"{category.value} off": frozenset({category})
        for category in dict.fromkeys(kind.category for kind in kinds().values())
    },
}


# links glued to the brackets around them: the citations step removes the brackets the links
# leave empty, an empty aside and no superscript citation (#1909)
_LINKS_IN_GLUED_BRACKETS = make_document(
    [
        Block(BlockKind.PARAGRAPH, "Ann Lee1"),
        (
            BlockKind.PARAGRAPH,
            "Noise(siehe https://x.org/c)\u200bvgl. https://x.org/d(siehe https://x.org/c)",
        ),
        Block(BlockKind.FOOTNOTE, "9 A note.", label="9"),
    ],
    "de",
    tags={0: [(7, 8, "sup")]},
)


@pytest.mark.parametrize("switches", list(SWITCHES))
@pytest.mark.parametrize("kind", AGREEING, ids=str)
@given(document=_kind_documents())
@example(document=_LINKS_IN_GLUED_BRACKETS)
def test_each_kind_is_what_its_own_step_removes_when_run_alone(
    kind: Unread, switches: str, document: Document
) -> None:
    off = SWITCHES[switches]
    assert _module(kind, document, off) == _owned(kind, document, off)


def _every_kind() -> Document:
    """A document holding every kind that is not a guess (superscript citations in three
    places, the gate's floor: #1506)."""
    body = (
        "Noise matters¹ and was shown before.² It held.³ See https://x.org/a here. Garc´ıa "
        "said x ¯ 3 "
        "lo\u00adgo\u200b now. Note9 here [hidden] end."
    )
    mark, hidden = body.index("Note9") + 4, body.index("[hidden]")
    blocks: list[Block | tuple[BlockKind, str]] = [
        Block(BlockKind.PARAGRAPH, "Ann Lee1"),
        (BlockKind.PARAGRAPH, body),
        (BlockKind.HEADING, "References"),
        *((BlockKind.PARAGRAPH, f"{n}. Doe, J. Study {n}. J. Ex. {n}, 1–9.") for n in (1, 2, 3)),
        Block(BlockKind.FOOTNOTE, "9 A note. \u21a9", label="9"),
    ]
    tags: dict[int, list[tuple[int, int, str | tuple[str, ...]]]] = {
        0: [(7, 8, "sup")],
        1: [
            (mark, mark + 1, ("sup", "role:doc-noteref", "link:b6l0")),
            (hidden, hidden + 8, "hidden"),
        ],
        6: [(10, 11, _BACK_LINK)],
    }
    return make_document(blocks, tags=tags, sections=[Section("References", 1, 2, 6)])


@pytest.mark.parametrize("switches", list(SWITCHES))
@pytest.mark.parametrize("kind", AGREEING, ids=str)
def test_each_kind_is_found_and_is_what_its_own_step_removes(kind: Unread, switches: str) -> None:
    """The property is not empty: each kind is found in this document whenever its own
    switch is on, whichever other switch is off."""
    document = _every_kind()
    off = SWITCHES[switches]
    found = _module(kind, document, off)
    assert bool(found) is (kinds()[kind].category not in off)
    assert found == _owned(kind, document, off)


_LINKED = st.sampled_from(
    ["Die Daten", "Data", "S.", "sind hier.", "are here.", ",", "´", "(Müller, 2019)",
     "https://x.org/a", "(siehe https://x.org/b)", "siehe https://x.org/c", "vgl. https://x.org/d",
     "(see https://x.org/e)", "see https://x.org/f", "unter https://x.org/g", "at https://x.org/h"]
)  # fmt: skip


def _asking_for_links() -> list[tuple[str, Read]]:
    """Every entry of the table that asks where the links step removes text: in a step's
    view, its other sets and views, or its rules."""
    return [
        (step, read)
        for step, row in rows().items()
        for read in (
            *row.reads,
            *(read for reads in row.sets.values() for read in reads),
            *row.views.values(),
            *row.rules,
        )
        if read.kind is Unread.LINKS
    ]


@pytest.mark.parametrize("tag", LANGUAGE_TAGS)
@given(pieces=st.lists(_LINKED, min_size=1, max_size=8))
def test_every_asker_is_told_the_links_the_links_step_removes_in_any_tag(
    tag: str, pieces: list[str]
) -> None:
    """#1567: a step that asked in the job's whole tag ("de-AT") was told the links of the
    English lead words, where the links step removes those of its language ("(siehe …)")."""
    text = " ".join(pieces)
    document = make_document([(BlockKind.PARAGRAPH, text)], tag)
    removed = _owned(Unread.LINKS, document, frozenset()).get(0, ())
    language = tag.split("-", 1)[0].lower()
    assert _asking_for_links()
    for step, read in _asking_for_links():
        asked = tag if read.whole_tag else language
        assert unread_in(Unread.LINKS, text, asked) == removed, step
    # the links finder reads any form of the tag as its language
    assert unread_in(Unread.LINKS, text, tag) == removed


# ---- the steps that read through the view ------------------------------------------------


def test_the_abbreviations_step_reads_through_its_row(monkeypatch: pytest.MonkeyPatch) -> None:
    """Its row is the one place that says what it reads through: without the hidden runs in
    it, "e.[13]g." is no abbreviation to the step (#445)."""
    document = make_document(
        [(BlockKind.PARAGRAPH, "So e.[13]g. here")], tags={0: [(5, 9, "hidden")]}
    )
    step = STEPS["abbreviations"]
    assert [(e.span, e.kind) for e in step.find(document, EN)] == [
        (Span(0, 3, 5), EditKind.REPLACE),
        (Span(0, 9, 11), EditKind.REMOVE),
    ]
    monkeypatch.setitem(readings._ROWS, "abbreviations", Row(reads=(Read(Unread.CLEAN_UP),)))
    assert step.find(document, EN) == []


def test_the_abbreviations_step_assembles_no_unread_spans_and_maps_no_positions() -> None:
    """It imports no other step's unread spans and no mapping helper; its rules ask where
    the links step removes text (#1116) and where citations go (#405) through the readings
    module, as the units step's rules ask them."""
    import ast
    from pathlib import Path

    from sci2audio import textprep

    source = Path(textprep.__file__).parent / "abbreviations.py"
    imported = {
        f"{node.module}.{alias.name}"
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8")))
        if isinstance(node, ast.ImportFrom) and node.module
        for alias in node.names
    }
    others = {name for name in imported if name.startswith("sci2audio.textprep.")}
    assert (
        others
        - {
            # words only: an adjective's ending (#2665), month and Bible book names (#2669, #2668)
            # #3033: the boxes a Markdown block starts with, no removal and no position
            "sci2audio.textprep.boxes.boxes",
            # #3038: the signs of formulas typed in plain text, no removal and no position
            "sci2audio.textprep.plain_maths.plain_maths",
            # #3051: the signs of formulas inside a sentence, no removal and no position
            "sci2audio.textprep.inline_maths.inline_maths",
            "sci2audio.textprep.declension.declined",
            "sci2audio.textprep.months.month_readings",
            "sci2audio.textprep.verses.verses",
            # words only: "in Min. 3", read before the word list (#2771)
            "sci2audio.textprep.short_forms.certain_forms",
            # words only: weekdays, "w/o", "b. 1685" (#2710)
            "sci2audio.textprep.short_forms.short_forms",
            # whether a link starts close by, before the links step is asked (#253)
            "sci2audio.textprep.links.find_links",
            # the printed shape of "s. u. a.", which the units step leaves alone too (#2268)
            "sci2audio.textprep.notation.SEE_CHAIN_DE",
            "sci2audio.textprep.readings.Reading",
            "sci2audio.textprep.readings.Unread",  # #405: the citation guess, asked in a text
            "sci2audio.textprep.readings.second_run",
            "sci2audio.textprep.readings.unread_in",  # #405
            "sci2audio.textprep.steps.Category",
            "sci2audio.textprep.steps.Stage",
            "sci2audio.textprep.steps.StepContext",
            "sci2audio.textprep.steps.TextStep",
            "sci2audio.textprep.wordlists.Abbreviation",
            "sci2audio.textprep.wordlists.abbreviations",
            # words only: whether a word that opens a sentence follows, "5 Pers. Danach" (#2876)
            "sci2audio.textprep.wordlists.opens_sentence",
        }
        == set()
    )


def _imported(module: str) -> tuple[set[str], set[str]]:
    """What a step module imports from other modules, at its top and inside its functions."""
    import ast
    from pathlib import Path

    from sci2audio import textprep

    tree = ast.parse((Path(textprep.__file__).parent / f"{module}.py").read_text("utf-8"))
    local = {
        f"{node.module}.{alias.name}"
        for function in ast.walk(tree)
        if isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef)
        for node in ast.walk(function)
        if isinstance(node, ast.ImportFrom) and node.module
        for alias in node.names
    }
    every = {
        f"{node.module}.{alias.name}"
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
        for alias in node.names
    }
    return every, local


# ---- the guard: unread spans are reached through the module only (#1515) -------------------

# each step function the module reaches a kind of unread span through, from which that
# step's own removals come too
PRODUCERS = frozenset(
    {
        "sci2audio.textprep.characters.dropped_accents",
        "sci2audio.textprep.characters.joined_accents",
        "sci2audio.textprep.citations.citation_removals",
        "sci2audio.textprep.footnotes.marks_by_kind",
        "sci2audio.textprep.furniture.hidden_removals",
        "sci2audio.textprep.links.link_removals",
    }
)
# the public step functions those producers find their spans by: one reached directly reads
# past the table as much as a producer
FOUND_BY = frozenset(
    {
        "sci2audio.textprep.characters.dropped_at",
        "sci2audio.textprep.footnotes.AffiliationMarkStep.marks",
        "sci2audio.textprep.footnotes.FootnoteStep.marked",
        "sci2audio.textprep.footnotes.found_marks",
        "sci2audio.textprep.footnotes.superscript_citations",
        "sci2audio.textprep.furniture.HiddenRunStep.find",
        "sci2audio.textprep.links.link_edits",
    }
)
GUARDED = PRODUCERS | FOUND_BY
# the fields of the module's producers that find no unread span: which blocks are prose,
# what the module judges the clean-up characters by itself, and whether a document cites
# two editions, which the citation guess is told (#2094), and where a raised power stands and
# how it is written, which stays in the text (#3060)
NOT_PRODUCERS = frozenset(
    {"prose", "invisible", "soft_hyphen", "accents", "may_go", "is_stray", "signal"}
    | {"raised", "superscripts"}
)

# (step module, producer of another step module) it may import, with the reason
EXCEPTIONS = {
    # #193, #100: the table's entry for the superscript citations asks the hidden runs
    # (`kinds()["superscript citations"].asks`: footnote marks, hidden runs, affiliation
    # marks), and the footnotes module's producer (`marks_by_kind`, `_taken`) finds them with
    # the marks, once, so a superscript a hidden run takes is no citation: the module's way to
    # the hidden runs the table names, not a step reading past it
    ("footnotes", "sci2audio.textprep.furniture.HiddenRunStep.find"): "#193, #100",
}


@pytest.mark.parametrize("name", sorted(GUARDED))
def test_every_guarded_name_resolves(name: str) -> None:
    """A renamed producer fails here instead of silently leaving the guard."""
    module, _, attributes = name.removeprefix("sci2audio.textprep.").partition(".")
    found: object = importlib.import_module(f"sci2audio.textprep.{module}")
    for attribute in attributes.split("."):
        found = getattr(found, attribute)
    assert callable(found)


def test_the_guard_names_every_producer_the_module_reaches() -> None:
    reached = readings._producers()
    named = {field.name: getattr(reached, field.name) for field in fields(reached)}
    assert set(named) >= NOT_PRODUCERS
    producers = [found for name, found in named.items() if name not in NOT_PRODUCERS]
    assert {f"{f.__module__}.{f.__name__}" for f in producers} == PRODUCERS


def _names_reached(source: str, package: str) -> set[str]:
    """Every dotted name `source`, a module of `package`, imports (at its top or inside its
    functions, absolute or relative) or reaches as an attribute of a module it imports."""
    tree = ast.parse(source)
    names: dict[str, str] = {}
    reached: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:
                parts = package.split(".")
                parts = parts[: len(parts) - (node.level - 1)]
                module = ".".join([*parts, *([node.module] if node.module else [])])
            for alias in node.names:
                reached.add(f"{module}.{alias.name}")
                names[alias.asname or alias.name] = f"{module}.{alias.name}"
        elif isinstance(node, ast.Import):
            for alias in node.names:
                reached.add(alias.name)
                top = alias.name.split(".")[0]
                names[alias.asname or top] = alias.name if alias.asname else top
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and (base := _dotted(node.value, names)):
            reached.add(f"{base}.{node.attr}")
    return reached


def _dotted(node: ast.expr, names: dict[str, str]) -> str | None:
    if isinstance(node, ast.Name):
        return names.get(node.id)
    if isinstance(node, ast.Call):  # a method of a step made there: "HiddenRunStep().find"
        return _dotted(node.func, names)
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value, names)
        return None if base is None else f"{base}.{node.attr}"
    return None


def _producers_imported(source: str, module: str) -> set[str]:
    """The producers of other step modules, and the functions they find by, that the step
    module `module` reaches: from their own module, or from any other module of the package
    that imports them in turn (a re-export, "from .abbreviations import link_removals")."""
    reached = {
        name
        for name in _names_reached(source, "sci2audio.textprep")
        if name.startswith("sci2audio.textprep.")
    }
    found = set()
    for producer in GUARDED:
        owner, _, tail = producer.removeprefix("sci2audio.textprep.").partition(".")
        if owner != module and any(name.endswith(f".{tail}") for name in reached):
            found.add(producer)
    return found


def test_no_step_module_reaches_another_step_module_s_unread_span_producer() -> None:
    """A step reads other steps' unread spans through the view (`readings`), whose table says
    which it reads through; a producer imported directly would read past the table, the
    seam #1515 closed. Each exception is named with its reason (`EXCEPTIONS`)."""
    from sci2audio import textprep

    folder = Path(textprep.__file__).parent
    modules = sorted(path for path in folder.glob("*.py") if path.stem != "readings")
    assert len(modules) > 20
    found = {
        (path.stem, name)
        for path in modules
        for name in _producers_imported(path.read_text(encoding="utf-8"), path.stem)
    }
    assert found == set(EXCEPTIONS)


@pytest.mark.parametrize(
    ("source", "found"),
    [
        ("from sci2audio.textprep.links import link_removals\n", True),
        ("from sci2audio.textprep.links import link_removals as spans\n", True),
        ("def f():\n    from sci2audio.textprep.furniture import hidden_removals\n", True),
        ("from .footnotes import marks_by_kind\n", True),
        ("from . import footnotes\nfootnotes.marks_by_kind(d, c)\n", True),
        ("from sci2audio.textprep import citations as c\nc.citation_removals\n", True),
        ("import sci2audio.textprep.links as found\nfound.link_removals\n", True),
        ("import sci2audio\nsci2audio.textprep.links.link_removals\n", True),
        ("from sci2audio.textprep.links import find_links\n", False),
        ("from sci2audio.textprep.readings import unread_in\n", False),
        ("from sci2audio.textprep.characters import dropped_accents\n", False),  # its own
    ],
)
def test_the_guard_sees_each_form_of_reaching_a_producer(source: str, found: bool) -> None:
    assert bool(_producers_imported(source, "characters")) is found


@pytest.mark.parametrize(
    ("source", "found"),
    [
        ("from sci2audio.textprep.characters import dropped_at\n", True),
        ("from sci2audio.textprep.links import link_edits\n", True),
        ("from sci2audio.textprep.footnotes import found_marks\n", True),
        ("from . import footnotes\nfootnotes.superscript_citations(d, c)\n", True),
        (
            "from sci2audio.textprep.furniture import HiddenRunStep\nHiddenRunStep().find(d, c)\n",
            True,
        ),
        (
            "from sci2audio.textprep.furniture import HiddenRunStep\nHiddenRunStep.find(s, d, c)\n",
            True,
        ),
        ("from sci2audio.textprep import furniture\nfurniture.HiddenRunStep().find(d, c)\n", True),
        # a producer re-exported by a module that imports it
        ("from sci2audio.textprep.abbreviations import link_removals\n", True),
        ("from .abbreviations import link_removals as spans\n", True),
        ("from sci2audio.textprep import abbreviations\nabbreviations.link_removals\n", True),
        ("from sci2audio.textprep import link_removals\n", True),
        # the step itself, as the registry lists it, and what it says of itself
        ("from sci2audio.textprep.furniture import HiddenRunStep\n", False),
        ("from sci2audio.textprep.furniture import HiddenRunStep\nHiddenRunStep.category\n", False),
        ("from sci2audio.textprep.links import find_links\n", False),
    ],
)
def test_the_guard_sees_the_functions_producers_find_by_and_a_re_export(
    source: str, found: bool
) -> None:
    assert bool(_producers_imported(source, "units")) is found


@pytest.mark.parametrize("module", ["units", "characters"])
def test_a_step_asking_where_others_remove_text_imports_no_step_module_inside_its_functions(
    module: str,
) -> None:
    """The units step asked where the citations step removes text, the Unicode step where
    the links and citations steps do, through function-local imports of those steps and
    caches of their own; the module answers both now (#1517, #1519)."""
    _, local = _imported(module)
    assert {name for name in local if name.startswith("sci2audio.textprep.")} == set()


def test_the_links_step_s_edits_and_its_unread_spans_come_from_one_finder() -> None:
    """What other steps read through is the spans of the edits the step proposes: both come
    from `links.link_edits`, no private method is called from outside (#1515)."""
    from sci2audio.textprep import links

    text = "Code: https://x.org/a. See doi:10.1/x here, and www.b.org."
    document = make_document([(BlockKind.PARAGRAPH, text)])
    proposed = STEPS["links"].find(document, EN)
    assert proposed == links.link_edits(0, text, BlockKind.PARAGRAPH, "", "en")
    assert unread_spans(Unread.LINKS, document, EN) == {
        0: tuple((edit.span.start, edit.span.end) for edit in proposed)
    }
    assert not hasattr(links.LinkStep, "_block_edits")


def test_the_units_step_reads_through_its_row(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without the footnote mark glued to it, "kg1" is a unit after a number (#316)."""
    document = make_document(
        [
            (BlockKind.PARAGRAPH, "Data of 5 kg1 here."),
            Block(BlockKind.FOOTNOTE, "1 A note.", label="1"),
        ],
        tags={0: [(12, 13, ("sup", "role:doc-noteref", "link:b1l0"))]},
    )
    step = STEPS["units"]
    assert [(e.span, e.replacement) for e in step.find(document, EN)] == [
        (Span(0, 10, 12), "kilograms")
    ]
    monkeypatch.setitem(readings._ROWS, "units", Row(reads=(Read(Unread.CLEAN_UP),)))
    assert step.find(document, EN) == []


def test_a_view_cuts_its_kinds_but_not_the_clean_up_characters_it_absorbs() -> None:
    """A step writing a stand-in for a block leaves what the view cuts as printed (#576); the
    numbers step's set `editions` cuts the links too (D-812)."""
    text = "Data at https://x.org/a (1988/2019) [x] at 153\u200b/150."
    hidden = text.index("[x]")
    document = make_document(
        [(BlockKind.PARAGRAPH, text)], tags={0: [(hidden, hidden + 3, "hidden")]}
    )
    view = next(second_run("numbers", document, EN).blocks())
    runs = unread_spans(Unread.HIDDEN_RUNS, document, EN)[0]
    assert view.cut() == runs == ((hidden - 1, hidden + 3),)  # with the space before it
    links = unread_spans(Unread.LINKS, document, EN)[0]
    assert view.through("editions").cut() == tuple(sorted([*links, *runs]))


_NOTEREF = ("hidden", "sup", "role:doc-noteref", "link:b1l0")


@pytest.mark.parametrize(
    ("text", "tags", "run", "pieces"),
    [
        # the mark inside the run, " [x]1"
        (
            "Noise matters (Smith, [x]1 2019) here.",
            [(22, 25, "hidden"), (25, 26, _NOTEREF), (26, 27, "hidden")],
            (21, 26),
            [(13, 21), (26, 32)],
        ),
        # the mark at the run's start, "1[x]": cut apart from the run, the citation's second
        # piece would start inside it
        (
            "Noise matters (Smith,1[x] 2019) here.",
            [(21, 22, _NOTEREF), (22, 25, "hidden")],
            (21, 25),
            [(13, 21), (25, 31)],
        ),
    ],
    ids=["inside", "at the start"],
)
def test_the_citations_step_cuts_a_citation_once_around_a_hidden_run_holding_a_mark(
    text: str,
    tags: list[tuple[int, int, str | tuple[str, ...]]],
    run: tuple[int, int],
    pieces: list[tuple[int, int]],
) -> None:
    """#341: the footnote mark inside the hidden run goes with that run, in the module's view
    of the step, and the citation comes back in the pieces beside the run."""
    document = make_document(
        [(BlockKind.PARAGRAPH, text), Block(BlockKind.FOOTNOTE, "1 A note.", label="1")],
        tags={0: tags},
    )
    view = second_run("citations", document, EN).block(0)
    assert view.unread(Unread.HIDDEN_RUNS) == (run,)
    assert view.unread(Unread.FOOTNOTE_MARKS) == ()
    assert view.read == "Noise matters (Smith, 2019) here."
    assert [(e.span, e.kind) for e in STEPS["citations"].find(document, EN)] == [
        (Span(0, start, end), EditKind.REMOVE) for start, end in pieces
    ]


def test_a_view_finds_the_hidden_runs_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """The links step's row reads the hidden runs alone, which are found without the marks;
    a row reading the marks too finds the hidden runs with them, once."""
    from sci2audio.textprep import furniture

    found = []
    real = furniture.HiddenRunStep.find

    def counted(step: object, document: Document, context: StepContext) -> list[Edit]:
        found.append(document)
        return real(step, document, context)  # type: ignore[arg-type]

    monkeypatch.setattr(furniture.HiddenRunStep, "find", counted)
    document = make_document(
        [(BlockKind.PARAGRAPH, "Noise matters (Smith, [x] 2019) at https://x.org/a here.")],
        tags={0: [(22, 25, "hidden")]},
    )
    for step in ("citations", "links", "statistics"):
        found.clear()
        STEPS[step].find(document, EN)
        assert len(found) == 1, step


def test_a_view_hands_out_where_its_characters_stand_as_a_tuple() -> None:
    view = second_run("citations", PAPER, EN).block(0)
    assert isinstance(view.kept, tuple)
    assert view.kept == tuple(range(len(PAPER.blocks[0].text) + 1))
