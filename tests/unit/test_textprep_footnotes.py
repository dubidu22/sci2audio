"""Footnotes (TP-05, #64, Q2, D-142 to D-144): marks left out, notes introduced, and the
"Footnote texts" switch that leaves every note out."""

import copy
from dataclasses import replace

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st
from textprep_documents import Line, body, note, rule_documents, sized_document

from sci2audio.core import (
    Block,
    BlockKind,
    Box,
    Content,
    Document,
    Edit,
    EditKind,
    Page,
    Part,
    Source,
    SourceFormat,
    Span,
    TextLine,
    TextRun,
)
from sci2audio.testing import check_text_step, make_document, rebuilt_from_script
from sci2audio.textprep import (
    Category,
    FootnoteStep,
    FootnoteTextStep,
    Status,
    StepContext,
    cut_utterances,
    default_footnote_hint,
    footnote_hint_problem,
    run_steps,
    spoken_text,
    with_footnote_hint,
    wording_for,
)
from sci2audio.textprep.footnotes import FootnotePlaceStep, hint_spans

EN = StepContext("en")
STAR = "\u2217"  # the asterisk operator, as papers print a note mark


def read(document: Document, hint: str | None = None, **switches: object) -> list[str]:
    """Each block's spoken text after all built-in steps (empty for a block not read)."""
    context = StepContext(document.language, footnote_hint=hint)
    run = run_steps(document, context, strict=True, **switches)
    return [
        spoken_text(p for p in run.script() if p.span.block == index)
        for index in range(len(document.blocks))
    ]


def marked(text: str, mark: str, label: str | None = None) -> Document:
    """A paragraph whose `mark` (its last occurrence) is a superscript, and the note."""
    at = text.rindex(mark)
    label = mark if label is None else label
    return make_document(
        [(BlockKind.PARAGRAPH, text), Block(BlockKind.FOOTNOTE, f"{label} A note.", label=label)],
        tags={0: [(at, at + len(mark), "sup")]},
    )


# ---- introductions ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "label", "spoken"),
    [
        ("1 Measured twice.", "1", "Footnote 1. Measured twice."),
        ("12Measured twice.", "12", "Footnote 12. Measured twice."),  # no space after the mark
        ("a\nMeasured twice.", "a", "Footnote a. Measured twice."),
        (f"{STAR}Work done at home.", STAR, "Footnote. Work done at home."),  # a symbol is not read
        ("†‡ Two symbols.", "†‡", "Footnote. Two symbols."),
        ("  3 Leading space.", "3", "Footnote 3. Leading space."),
        ("A note without a mark.", "", "Footnote. A note without a mark."),
        ("Printed 4 later.", "4", "Footnote. Printed 4 later."),  # label not at the start
        ("Footnote 2 is already said.", "2", "Footnote 2 is already said."),
        ("Footnotes are discussed here.", "", "Footnote. Footnotes are discussed here."),
        ("1. Measured twice.", "1", "Footnote 1. Measured twice."),  # the "." goes with the mark
        ("1) Measured twice.", "1", "Footnote 1. Measured twice."),
        ("b.\nMeasured twice.", "b", "Footnote b. Measured twice."),
        ("2.", "2", "Footnote 2."),
        (f"{STAR}) Work done at home.", STAR, "Footnote. Work done at home."),
    ],
)
def test_each_note_is_introduced_once(text: str, label: str, spoken: str) -> None:
    document = make_document([Block(BlockKind.FOOTNOTE, text, label=label)])
    assert read(document) == [spoken]


def test_an_empty_or_blank_note_gets_no_introduction() -> None:
    document = make_document([(BlockKind.FOOTNOTE, ""), (BlockKind.FOOTNOTE, " \n ")])
    assert FootnoteStep().find(document, EN) == []


def test_the_introduction_replaces_the_mark_itself() -> None:
    document = make_document([Block(BlockKind.FOOTNOTE, "1 A note.", label="1")])
    (edit,) = FootnoteStep().find(document, EN)
    assert (edit.span, edit.kind, edit.replacement) == (Span(0, 0, 1), EditKind.REPLACE,
                                                        "Footnote 1.")  # fmt: skip
    assert edit.reason == "footnote 1 is introduced by its mark"


def test_a_point_or_parenthesis_after_the_mark_is_replaced_with_it() -> None:
    document = make_document([Block(BlockKind.FOOTNOTE, "1) A note.", label="1")])
    (edit,) = FootnoteStep().find(document, EN)
    assert (edit.span, edit.replacement) == (Span(0, 0, 2), "Footnote 1.")


# ---- marks in the running text -------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "mark", "spoken"),
    [
        ("The effect was small.1", "1", "The effect was small."),
        ("The effect was small1 in both.", "1", "The effect was small in both."),
        (f"Jane Doe{STAR}", STAR, "Jane Doe"),
        (f"Ahmad3{STAR} and others.", STAR, "Ahmad3 and others."),  # after an affiliation number
        ("as in the pack (2021).12 Then", "12", "as in the pack (2021). Then"),
        ("the string: 7", "7", "the string:"),  # set apart by a space (before #36)
        ("the “quoted”2 word", "2", "the “quoted” word"),
    ],
)
def test_a_superscript_mark_after_a_word_is_left_out(text: str, mark: str, spoken: str) -> None:
    assert read(marked(text, mark))[0] == spoken


@pytest.mark.parametrize(
    ("text", "mark", "spoken"),
    [
        # a one-letter variable: maths, and since #3060 a power
        ("in time N3 on dense grammars", "3", "in time N cubed on dense grammars"),
        ("in time O(|N |3) overall", "3", "in time O(|N |3) overall"),  # after a maths sign
        ("the sum x2", "2", "the sum x squared"),
        ("the cube of size3 + 1", "3", "the cube of size3 + 1"),  # an operator follows
        ("5 is first", "5", "5 is first"),  # nothing before it
    ],
)
def test_a_superscript_that_looks_like_maths_is_kept(text: str, mark: str, spoken: str) -> None:
    assert read(marked(text, mark))[0] == spoken_text_of(spoken)


def spoken_text_of(text: str) -> str:
    return " ".join(text.split())


def test_a_mark_needs_a_note_with_that_label() -> None:
    assert read(marked("The effect was small.1", "1", label="2"))[0] == "The effect was small.1"


def test_a_mark_needs_a_superscript_or_a_smaller_size() -> None:
    plain = make_document(
        [(BlockKind.PARAGRAPH, "Results1 hold."), Block(BlockKind.FOOTNOTE, "1 N.", label="1")]
    )
    assert read(plain)[0] == "Results1 hold."
    sized = sized_document(
        [body(1, ("Results", 10.0), ("1", 7.0), (" hold.", 10.0)), note(1, "1", " N.")]
    )
    assert read(sized)[0] == "Results hold."
    same_size = sized_document(
        [body(1, ("Results", 10.0), ("1", 10.0), (" hold.", 10.0)), note(1, "1", " N.")]
    )
    assert read(same_size)[0] == "Results1 hold."


def test_a_mark_is_matched_on_the_notes_page_only_and_once() -> None:
    document = sized_document(
        [
            body(1, ("Results", 10.0), ("1", 7.0), (" hold.", 10.0)),  # page 1: no note 1
            body(2, ("Noise", 10.0), ("1", 7.0), (" and sound", 10.0), ("1", 7.0)),
            note(2, "1", " The note."),
        ]
    )
    assert read(document)[:2] == ["Results1 hold.", "Noise and sound1"]


def test_marks_in_headings_captions_and_list_items_are_left_out_but_not_in_notes() -> None:
    lines = [
        Line(BlockKind.HEADING, 1, (("Introduction", 12.0), ("1", 8.0))),
        Line(BlockKind.LIST_ITEM, 1, (("(a) first item", 10.0), ("2", 7.0))),
        Line(BlockKind.FOOTNOTE, 1, (("3", 6.0), (" See note", 8.0), ("1", 5.0))),
        note(1, "1", " One."),
        note(1, "2", " Two."),
    ]
    assert read(sized_document(lines))[:3] == [
        "Introduction",
        "(a) first item",
        "Footnote. 3 See note1",  # a note without a label: introduced, its text untouched
    ]


def test_the_mark_edit_removes_only_the_mark() -> None:
    document = marked("The effect.1 It held.", "1")
    edits = [e for e in FootnoteStep().find(document, EN) if e.kind is EditKind.REMOVE]
    assert [(e.span, e.reason) for e in edits] == [
        (
            Span(0, 11, 12),
            "footnote mark 1 is not read; the note is read after the sentence that holds it",
        )
    ]


# ---- the two switches -----------------------------------------------------------------------


def test_switching_footnotes_off_reads_marks_and_notes_as_printed() -> None:
    document = marked("The effect was small.1", "1")
    assert read(document, switched_off={Category.FOOTNOTES, Category.FOOTNOTE_TEXTS}) == [
        "The effect was small.1",
        "1 A note.",
    ]


def test_turning_footnote_texts_on_leaves_every_note_out_and_the_marks_too() -> None:
    document = marked("The effect was small.1", "1")
    run = run_steps(document, EN, switched_off=(), strict=True)
    assert [spoken_text(p for p in run.script() if p.span.block == i) for i in (0, 1)] == [
        "The effect was small.",
        "",
    ]
    (intro,) = [o for o in run.outcomes if o.edit.step == "footnotes" and o.edit.span.block == 1]
    assert intro.status is Status.SET_ASIDE
    assert intro.won_by is not None
    assert intro.won_by.step == "footnote-texts"


def test_footnote_texts_removes_each_note_with_text_as_a_whole_block() -> None:
    document = make_document(
        [
            Block(BlockKind.FOOTNOTE, "1 One.", label="1"),
            (BlockKind.FOOTNOTE, ""),
            (BlockKind.FOOTNOTE, "Two."),
            (BlockKind.PARAGRAPH, "Body."),
        ]
    )
    edits = FootnoteTextStep().find(document, EN)
    assert [(e.span, e.kind, e.reason) for e in edits] == [
        (Span(0, 0, 6), EditKind.REMOVE, "footnote 1 is left out (all footnotes are left out)"),
        (Span(2, 0, 4), EditKind.REMOVE, "a footnote is left out (all footnotes are left out)"),
    ]


def test_notes_are_introduced_in_english_and_german_and_left_out_in_any_language() -> None:
    assert FootnoteStep().languages == ("en", "de")
    french = make_document([Block(BlockKind.FOOTNOTE, "1 Une note.", label="1")], "fr")
    run = run_steps(french, StepContext("fr"), switched_off=(), strict=True)
    assert "footnotes" in run.not_run
    assert [edit.step for edit in run.accepted] == ["footnote-texts"]


# ---- German (#212) -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "label", "spoken"),
    [
        ("1 Gemessen.", "1", "Fußnote 1. Gemessen."),
        ("1. Gemessen.", "1", "Fußnote 1. Gemessen."),
        (f"{STAR}Am Institut.", STAR, "Fußnote. Am Institut."),
        ("Eine Notiz ohne Zeichen.", "", "Fußnote. Eine Notiz ohne Zeichen."),
        ("Fußnote 2 steht schon da.", "2", "Fußnote 2 steht schon da."),  # introduced already
        ("Fußnoten folgen hier.", "", "Fußnote. Fußnoten folgen hier."),
    ],
)
def test_a_german_note_is_introduced_in_german(text: str, label: str, spoken: str) -> None:
    document = make_document([Block(BlockKind.FOOTNOTE, text, label=label)], "de-AT")
    assert read(document) == [spoken]


def test_a_german_mark_after_a_closing_quote_is_left_out() -> None:
    document = marked("der „Alexa Top 1 Million“9 und", "9")
    document = replace(document, language="de")
    assert read(document)[:2] == ["der „Alexa Top 1 Million“ und", "Fußnote 9. A note."]


def test_an_english_note_still_reads_footnote_after_the_german_row() -> None:
    document = make_document([Block(BlockKind.FOOTNOTE, "Fußnote 1 Text.", label="")])
    assert read(document) == ["Footnote. Fußnote 1 Text."]  # English checks its own word


# ---- the job's own hint (#2332, spec decision 18) ---------------------------------------------


NOTEREF = ("sup", "a", "role:doc-noteref", "link:b1l0")  # a mark linked to block 1


def hinted(text: str, label: str, language: str, linked: str = "") -> Document:
    """A paragraph and its note; with `linked`, a mark in the paragraph links to the note."""
    before = f"The effect.{linked} It held."
    at = before.index(linked) if linked else 0
    return make_document(
        [(BlockKind.PARAGRAPH, before), Block(BlockKind.FOOTNOTE, text, label=label)],
        language,
        tags={0: [(at, at + len(linked), NOTEREF)]} if linked else None,
    )


@pytest.mark.parametrize(
    ("language", "hint", "text", "label", "linked", "spoken"),
    [
        ("en", "Note {number}.", "1 Measured twice.", "1", "", "Note 1. Measured twice."),
        ("en", "Note {number}.", "a Measured twice.", "a", "", "Note a. Measured twice."),
        ("en", "Note {number}.", f"{STAR}Measured twice.", STAR, "", "Note. Measured twice."),
        ("en", "Note {number}.", "Measured twice.", "", "[2]", "Note 2. Measured twice."),
        ("en", "Note {number}.", "Measured twice.", "", "*", "Note. Measured twice."),
        ("en", "Note {number}.", "A note without a mark.", "", "", "Note. A note without a mark."),
        ("en", "Note {number}:", "1 Measured twice.", "1", "", "Note 1: Measured twice."),
        ("en", "Note {number}:", "† Measured twice.", "†", "", "Note: Measured twice."),
        ("en", "{number}. Note", "1 Measured twice.", "1", "", "1. Note Measured twice."),
        ("en", "{number}. Note", "† Measured twice.", "†", "", "Note Measured twice."),
        ("en", "Aside", "1 Measured twice.", "1", "", "Aside Measured twice."),  # no number
        ("de", "Anmerkung {number}.", "1 Gemessen.", "1", "", "Anmerkung 1. Gemessen."),
        ("de", "Anmerkung {number}.", "b Gemessen.", "b", "", "Anmerkung b. Gemessen."),
        ("de", "Anmerkung {number}.", f"{STAR}Gemessen.", STAR, "", "Anmerkung. Gemessen."),
        ("de", "Anmerkung {number}.", "Gemessen.", "", "(3)", "Anmerkung 3. Gemessen."),
        ("de", "Anmerkung {number}.", "Gemessen.", "", "†", "Anmerkung. Gemessen."),
    ],
)
def test_a_note_is_introduced_by_the_jobs_own_hint(
    language: str, hint: str, text: str, label: str, linked: str, spoken: str
) -> None:
    assert read(hinted(text, label, language, linked), hint)[1] == spoken


@pytest.mark.parametrize("language", ["en", "de"])
def test_no_hint_or_the_default_hint_reads_as_today(language: str) -> None:
    default = wording_for(language).footnote.replace("{}", "{number}")
    for text, label in [("1 Measured.", "1"), (f"{STAR}Measured.", STAR), ("Measured.", "")]:
        document = hinted(text, label, language)
        assert read(document, default) == read(document, None) == read(document)


@pytest.mark.parametrize(
    ("hint", "named", "unnamed"),
    [
        ("Note {number}.", "Note 1.", "Note."),
        ("Note {number}:", "Note 1:", "Note:"),  # the placeholder goes with the space before it
        ("Note  {number} here.", "Note  1 here.", "Note here."),
        ("{number}. Note", "1. Note", "Note"),  # an opening one with what follows it
        ("{number}: Anmerkung.", "1: Anmerkung.", "Anmerkung."),
        ("Note{number}.", "Note1.", "Note."),
        ("Aside.", "Aside.", "Aside."),  # no number: both alike
        ("  Note {number}.  ", "Note 1.", "Note."),  # white space at the ends is no word
        ("Note {number} {{x}}", "Note 1 {{x}}", "Note {{x}}"),  # unchecked: still no format
    ],
)
def test_the_hint_is_spoken_with_and_without_the_number(
    hint: str, named: str, unnamed: str
) -> None:
    wording = with_footnote_hint(wording_for("en"), hint)
    assert (wording.footnote.format("1"), wording.footnote_unnamed) == (named, unnamed)


def test_no_hint_keeps_the_languages_wording() -> None:
    for language in ("en", "de"):
        assert with_footnote_hint(wording_for(language), None) == wording_for(language)


@pytest.mark.parametrize(
    ("hint", "problem"),
    [
        ("Note {number}.", None),
        ("Fußnote {number}.", None),
        ("Aside.", None),  # the number need not be said
        ("", None),  # empty: no hint at all (#2333)
        ("N" * 80, None),
        ("N" * 81, "The footnote hint is 81 characters long; at most 80 fit."),
        (r"Note\n{number}", None),  # a backslash and an n are no line break
        ("Note\n{number}", "The footnote hint must be one line."),
        ("Note\t{number}", "The footnote hint may hold no control characters, such as a tab."),
        ("Note\x00", "The footnote hint may hold no control characters, such as a tab."),
        ("Note\ud800", "The footnote hint may hold no control characters, such as a tab."),
        ("Note {number}\u2028", "The footnote hint must be one line."),
        ("Note {number} of {number}", "The footnote hint may hold {number} once only."),
        ("Note {num}", "The footnote hint may hold no braces but those of {number}."),
        ("Note {number}}", "The footnote hint may hold no braces but those of {number}."),
        ("Note { number }", "The footnote hint may hold no braces but those of {number}."),
        ("{number}.", "The footnote hint needs a word besides {number}, such as Note."),
        ("   ", "The footnote hint needs a word besides {number}, such as Note."),
    ],
)
def test_the_hint_check_says_what_is_wrong(hint: str, problem: str | None) -> None:
    assert footnote_hint_problem(hint) == problem


@pytest.mark.parametrize("language", ["en", "de", "en-GB"])
def test_the_languages_own_hint_is_one_a_person_could_type(language: str) -> None:
    """#2334: typed in, it reads every note as without a hint of the job's own."""
    hint = default_footnote_hint(language)
    assert hint == ("Fu\u00dfnote {number}." if language == "de" else "Footnote {number}.")
    assert footnote_hint_problem(hint) is None
    assert with_footnote_hint(wording_for(language), hint) == wording_for(language)


def test_a_context_refuses_a_hint_the_check_refuses() -> None:
    with pytest.raises(ValueError, match="once only"):
        StepContext("en", footnote_hint="Note {number} of {number}")


def test_a_context_with_a_hint_copies_for_plugins() -> None:
    context = StepContext("de", footnote_hint="Anmerkung {number}.")
    assert copy.deepcopy(context) == context  # each plugin gets a copy (`plugins._run`)
    assert StepContext("en").footnote_hint is None


@pytest.mark.parametrize(
    ("text", "spoken"),
    [
        ("1 °C reicht.", "Anmerkung 1. Grad Celsius reicht."),  # standalone °C (#2353, #2382)
        ("1 Grad Celsius reicht.", "Anmerkung 1. Grad Celsius reicht."),
        ("1 Teil der Daten.", "Anmerkung 1. Teil der Daten."),
    ],
)
def test_a_german_hint_keeps_its_number_before_a_noun_on_the_second_run(
    text: str, spoken: str
) -> None:
    document = hinted(text, "1", "de", "")
    assert both_runs(document, "Anmerkung {number}.") == (spoken, spoken)


def test_no_step_reads_the_hint_a_note_starts_with_again() -> None:
    """A second run sees the hint as printed text: "Anm." is not read "Anmerkung" there, nor
    "1 m" "1 Meter", as the first run spoke neither (`hint_spans`, D-577)."""
    document = hinted("1 Grad Celsius.", "1", "de")
    assert both_runs(document, "Anm. {number}.") == ("Anm. 1. Grad Celsius.",) * 2
    assert both_runs(document, "Siehe {number} m:") == ("Siehe 1 m: Grad Celsius.",) * 2


def test_the_hint_is_kept_only_where_a_note_starts_with_it() -> None:
    text = "Note 1. Measured 5 km away."
    document = make_document([(BlockKind.PARAGRAPH, text), (BlockKind.FOOTNOTE, " " + text)], "en")
    context = StepContext("en", footnote_hint="Note {number}.")
    assert hint_spans(document, context) == {1: [(1, 7)]}  # "Note 1", in the note only
    off = replace(context, switched_off=frozenset({Category.FOOTNOTES}))
    assert hint_spans(document, off) == {}  # no hint is spoken, none is kept
    assert hint_spans(replace(document, language="fr"), StepContext("fr")) == {}


def both_runs(document: Document, hint: str | None = None) -> tuple[str, str]:
    """The note's spoken text on a first run and on a second run over its script (D-577)."""
    context = StepContext(document.language, footnote_hint=hint)
    first = run_steps(document, context, strict=True)
    second = run_steps(rebuilt_from_script(document, first.script()), context, strict=True)
    return tuple(  # type: ignore[return-value]
        spoken_text(p for p in run.script() if p.span.block == 1) for run in (first, second)
    )


_HINT_WORDS = st.sampled_from(
    ["Note", "Anmerkung", "Fußnote", "Aside", "See", "the", "note", "Anm.", "No.", "Nr.",
     "a", "s", "m", "Teil", "Grad", "number", "Endnote", "Remark", "z. B.", "p.", "Fig."]
)  # fmt: skip
_HINT_MARKS = st.sampled_from(["", ".", ":", ",", ";", " -", " \u2013"])
# what other steps read in printed text: signs, digits, units, ligatures, soft hyphens, quotes
_HINT_CHARACTERS = st.sampled_from(
    list("abcxyzABNäßé .,:;-\u2013()[]/%°&§0123456789'\"\u2019\ufb01\u00ad\u00a0")
)


@st.composite
def hints(draw: st.DrawFn) -> str:
    """A valid, non-empty hint: words, or any characters other steps read, maybe with the
    number."""
    if draw(st.booleans()):
        words = draw(st.lists(_HINT_WORDS, min_size=1, max_size=4))
        at = draw(st.integers(0, len(words)))
        parts = [*words[:at], *(["{number}"] if draw(st.booleans()) else []), *words[at:]]
        hint = " ".join(parts) + draw(_HINT_MARKS)
    else:
        hint = draw(st.text(_HINT_CHARACTERS, min_size=1, max_size=20))
        if draw(st.booleans()):
            at = draw(st.integers(0, len(hint)))
            hint = hint[:at] + "{number}" + hint[at:]
    assume(footnote_hint_problem(hint) is None)
    return hint


@given(
    hints(),
    st.sampled_from(["en", "de"]),
    st.sampled_from(
        [
            ("1 Measured twice.", "1"),
            ("a Grad Celsius.", "a"),
            (f"{STAR}teil der Daten.", STAR),
            ("12 m reicht.", "12"),
            ("Measured twice.", ""),
            ("2 s later.", "2"),
        ]
    ),
)
def test_any_valid_hint_reads_the_same_on_the_second_run(
    hint: str, language: str, note: tuple[str, str]
) -> None:
    """D-577: the hint is spoken as the job words it on both runs; on the second run the
    note starts with it, and no step reads it again (`footnotes.hint_spans`)."""
    first, second = both_runs(hinted(*note, language), hint)
    assert first == second


# ---- an empty hint (#2333, spec decision 18) --------------------------------------------------


@pytest.mark.parametrize("language", ["en", "de"])
@pytest.mark.parametrize(
    ("text", "label", "linked", "spoken"),
    [
        ("1 Measured twice.", "1", "", "Measured twice."),
        ("12Measured twice.", "12", "", "Measured twice."),  # no space after the mark
        ("1. Measured twice.", "1", "", "Measured twice."),  # its full stop goes with it
        ("a\nMeasured twice.", "a", "", "Measured twice."),
        (f"{STAR}Measured twice.", STAR, "", "Measured twice."),
        ("† Measured twice.", "†", "", "Measured twice."),
        ("Measured twice.", "", "[2]", "Measured twice."),  # only the linked mark names it
        ("Measured twice.", "", "*", "Measured twice."),
        ("A note without a mark.", "", "", "A note without a mark."),
        ("Printed 4 later.", "4", "", "Printed 4 later."),  # label not at the start
    ],
)
def test_an_empty_hint_speaks_no_hint_and_leaves_the_printed_mark_out(
    language: str, text: str, label: str, linked: str, spoken: str
) -> None:
    assert read(hinted(text, label, language, linked), "")[1] == spoken


def note_edits(document: Document, hint: str | None) -> list[Edit]:
    """The footnote step's edits in the note (block 1)."""
    context = StepContext(document.language, footnote_hint=hint)
    return [edit for edit in FootnoteStep().find(document, context) if edit.span.block == 1]


def test_an_empty_hint_removes_the_printed_mark_and_says_why() -> None:
    (edit,) = note_edits(hinted("1 Measured twice.", "1", "en"), "")
    assert (edit.kind, edit.span, edit.replacement) == (EditKind.REMOVE, Span(1, 0, 1), "")
    assert edit.reason == "footnote mark 1 is not read: no footnote hint is set"


@pytest.mark.parametrize(
    ("text", "label", "linked"),
    [
        ("A note without a mark.", "", ""),
        ("Measured twice.", "", "[2]"),
        ("Measured twice.", "", "*"),
        ("Printed 4 later.", "4", ""),
        ("Footnote 2 is already said.", "2", ""),  # the default words are only printed text
    ],
)
def test_an_empty_hint_puts_nothing_before_a_note_without_a_printed_mark(
    text: str, label: str, linked: str
) -> None:
    assert note_edits(hinted(text, label, "en", linked), "") == []


@pytest.mark.parametrize(
    ("text", "label"),
    [
        ("1998 was a dry year.", "1"),  # a digit mark does not run on into a digit
        ("and b were equal.", "a"),  # a letter mark not into a letter
        ("aMeasured twice.", "a"),
        ("12.5 mm fell.", "1"),
        ("1.5 mm fell.", "1"),  # nor into a decimal
        ("1,5 m reichen.", "1"),
    ],
)
def test_an_empty_hint_takes_no_mark_that_runs_on_into_the_note_s_word(
    text: str, label: str
) -> None:
    """A second run sees the note without its mark, its label still in the text (D-577)."""
    assert note_edits(hinted(text, label, "en"), "") == []


def test_the_default_hint_reads_a_mark_running_on_into_a_digit_as_today() -> None:
    """The boundary check is the empty hint's only: today's outputs stay as they are."""
    (edit,) = note_edits(hinted("1998 was a dry year.", "1", "en"), None)
    assert (edit.kind, edit.span) == (EditKind.REPLACE, Span(1, 0, 1))
    assert edit.replacement == "Footnote 1. "


@pytest.mark.parametrize(
    ("language", "text", "label", "spoken"),
    [
        ("en", "1 1998 was a dry year.", "1", "1998 was a dry year."),
        ("en", "1 1.5 mm fell.", "1", "1.5 millimetres fell."),
        ("en", "a and b were equal.", "a", "and b were equal."),
        ("en", "1. Measured twice.", "1", "Measured twice."),
        ("en", "Footnote 2 is already said.", "2", "Footnote 2 is already said."),
        ("en", "12 m reicht.", "12", "m reicht."),  # the label is no number (#2353)
        ("en", "2 s later.", "2", "s later."),
        ("de", "1 °C reicht.", "1", "Grad Celsius reicht."),
        ("de", "1 Teil der Daten.", "1", "Teil der Daten."),
        ("de", "a Grad Celsius.", "a", "Grad Celsius."),
        ("de", "1 3. Teil der Daten.", "1", "dritter Teil der Daten."),
    ],
)
def test_an_empty_hint_reads_the_same_on_the_second_run(
    language: str, text: str, label: str, spoken: str
) -> None:
    assert both_runs(hinted(text, label, language), "") == (spoken, spoken)


@pytest.mark.parametrize("language", ["en", "de"])
def test_an_empty_hint_leaves_the_marks_out_and_moves_the_notes_as_the_default_does(
    language: str,
) -> None:
    """Spec decisions 13 and 14: the note keeps its place after its mark's sentence and its
    FOOTNOTE block, for the strip and Skip footnotes; only the hint is not spoken."""
    document = marked("The effect was small.1 It held.", "1")
    empty, default = StepContext(language, footnote_hint=""), StepContext(language)
    moves = FootnotePlaceStep().find(document, empty)
    assert moves == FootnotePlaceStep().find(document, default)
    assert [(edit.span.block, edit.to) for edit in moves] == [(1, Span(0, 22, 22))]
    marks, today = (
        [edit for edit in FootnoteStep().find(document, context) if edit.span.block == 0]
        for context in (empty, default)
    )
    assert marks == today
    assert [edit.span for edit in marks] == [Span(0, 21, 22)]
    assert read(document, "") == ["The effect was small. It held.", "A note."]


def test_an_empty_hint_keeps_no_hint_where_a_note_starts_with_the_default_words() -> None:
    document = hinted("Footnote 1. Measured 5 km away.", "1", "en")
    assert hint_spans(document, StepContext("en", footnote_hint="")) == {}


# ---- the note's printed label is read with no word after it (#2353) -------------------------


@pytest.mark.parametrize(
    ("language", "text", "said"),
    [
        ("en", "1 J. Smith sent it.", ["Footnote 1.", "J. Smith sent it."]),
        ("de", "1 J. Müller schickte sie.", ["Fußnote 1.", "J. Müller schickte sie."]),
    ],
)
def test_a_notes_label_before_an_initial_is_no_number_of_a_unit(
    language: str, text: str, said: list[str]
) -> None:
    document = make_document([Block(BlockKind.FOOTNOTE, text, label="1")], language)
    run = run_steps(document, StepContext(language), strict=True)
    assert [utterance.text for utterance in cut_utterances(document, run.script())] == said


@pytest.mark.parametrize(
    ("language", "text", "label", "hint", "spoken"),
    [
        ("en", "1 J. Smith sent it.", "1", "Footnote {number}.", "Footnote 1. J. Smith sent it."),
        ("en", "1 J. Smith sent it.", "1", "", "J. Smith sent it."),
        ("en", "1. m was the slope.", "1", "Note {number}.", "Note 1. m was the slope."),
        ("en", "12 m was the slope.", "12", "", "m was the slope."),
        ("en", "2 s later.", "2", "", "s later."),
        ("en", "1 5 m apart.", "1", "Footnote {number}.", "Footnote 1. 5 metres apart."),
        ("de", "1 J. Müller schickte sie.", "1", "Fußnote {number}.",
         "Fußnote 1. J. Müller schickte sie."),
        ("de", "1 J. Müller schickte sie.", "1", "", "J. Müller schickte sie."),
        ("de", "1 m war die Steigung.", "1", "Anmerkung {number}:",
         "Anmerkung 1: m war die Steigung."),
    ],
)  # fmt: skip
def test_a_notes_label_is_read_with_no_word_after_it_on_both_runs(
    language: str, text: str, label: str, hint: str, spoken: str
) -> None:
    """The note's printed label is no number of its text: the hint or nothing stands for it,
    and no step reads it together with the word after it, on a first or a second run."""
    assert both_runs(hinted(text, label, language), hint) == (spoken, spoken)


@pytest.mark.parametrize(
    ("language", "text"),
    [("en", "4 https://example.org/a"), ("de", "4 https://example.org/a"),
     ("en", "4 Contact: a@b.org")],
)  # fmt: skip
def test_a_note_of_nothing_but_links_still_goes_whole_with_its_label(
    language: str, text: str
) -> None:
    """The links step judges the label itself: no lone "Footnote 4." is read (#2045)."""
    assert read(hinted(text, "4", language))[1] == ""


@pytest.mark.parametrize(
    ("language", "text", "label", "hint", "spoken"),
    [
        ("de", "2 1998 war ein trockenes Jahr.", "2", None,
         "Fußnote 2. 19 hundert 98 war ein trockenes Jahr."),
        ("de", "2 1998 war ein trockenes Jahr.", "2", "",
         "19 hundert 98 war ein trockenes Jahr."),
        ("de", "2. 1998 war ein trockenes Jahr.", "2", None,
         "Fußnote 2. 19 hundert 98 war ein trockenes Jahr."),
        ("de", "2) 1998 war ein trockenes Jahr.", "2", "",
         "19 hundert 98 war ein trockenes Jahr."),
        ("de", "21998 war ein trockenes Jahr.", "2", None,
         "Fußnote 2. 19 hundert 98 war ein trockenes Jahr."),
        ("de", "2 1. Mai 1998 war ein Feiertag.", "2", None,
         "Fußnote 2. erster Mai 19 hundert 98 war ein Feiertag."),
        ("de", "2 1. Mai 1998 war ein Feiertag.", "2", "",
         "erster Mai 19 hundert 98 war ein Feiertag."),
        ("de", "2 12.05.1998 war ein Dienstag.", "2", None,
         "Fußnote 2. zwölfter Mai 19 hundert 98 war ein Dienstag."),
        ("de", "2 3. Auflage.", "2", None, "Fußnote 2. dritte Auflage."),
        ("de", "2 3. Auflage.", "2", "", "dritte Auflage."),
        ("de", "2 5 km entfernt.", "2", None, "Fußnote 2. 5 Kilometer entfernt."),
        ("de", "2 5 km entfernt.", "2", "", "5 Kilometer entfernt."),
        ("en", "2 1998-05-12 was a Tuesday.", "2", None,
         "Footnote 2. 12 May 1998 was a Tuesday."),
        ("en", "2 1998-05-12 was a Tuesday.", "2", "",
         "12 May 1998 was a Tuesday."),
        ("en", "2 1998 samples were taken.", "2", None,
         "Footnote 2. 1,998 samples were taken."),
        ("en", "2 1998 samples were taken.", "2", "",
         "1,998 samples were taken."),
        ("en", "2 5 km away.", "2", None, "Footnote 2. 5 kilometres away."),
        ("en", "2 5 km away.", "2", "", "5 kilometres away."),
    ],
)  # fmt: skip
def test_a_notes_first_word_reads_without_its_printed_mark_on_both_runs(
    language: str, text: str, label: str, hint: str | None, spoken: str
) -> None:
    """#2376: a year, date, ordinal or unit opening a note after its printed mark reads on
    the first run as it does on the second, with the default hint and with an empty hint."""
    assert both_runs(hinted(text, label, language), hint) == (spoken, spoken)


# ---- superior figures and the printed asterisk (#212, D-519) ---------------------------------


BoxedRun = tuple[str, float, float] | tuple[str, float, float, float]


def boxed_lines(
    *lines: tuple[BoxedRun, ...], note_label: str = "4", language: str = "de"
) -> Document:
    """A PDF-like paragraph of these lines, each run (text, top, bottom[, size]) in 10 pt
    unless a size is given, and a note labelled `note_label` on the same page."""
    made_lines, text = [], ""
    for number, runs in enumerate(lines):
        x, made = 0.0, []
        for text_top_bottom in runs:
            run_text, top, bottom = text_top_bottom[:3]
            size = text_top_bottom[3] if len(text_top_bottom) == 4 else 10.0
            made.append(
                TextRun(run_text, size=size, box=Box(x, top, x + 5 * len(run_text), bottom))
            )
            x += 5 * len(run_text)
        made_lines.append(TextLine(f"l{number}", tuple(made)))
    parts, start = [], 0
    for line in made_lines:
        parts.append(Part(line.id, start))
        start += len(line.text) + 1
    text = "\n".join(line.text for line in made_lines)
    note_line = TextLine("n", (TextRun(f"{note_label} Eine Notiz.", size=8.0),))
    content = Content(Source("boxed.pdf", SourceFormat.PDF), (Page(1, (*made_lines, note_line)),))
    blocks = (
        Block(BlockKind.PARAGRAPH, text, tuple(parts)),
        Block(BlockKind.FOOTNOTE, note_line.text, (Part("n"),), label=note_label),
    )
    return Document(content=content, language=language, blocks=blocks)


def boxed(*runs: BoxedRun, note_label: str = "4", language: str = "de") -> Document:
    """A PDF-like paragraph of one line (see `boxed_lines`)."""
    return boxed_lines(tuple(runs), note_label=note_label, language=language)


@pytest.mark.parametrize("language", ["de", "en"])
def test_a_mark_raised_in_the_texts_own_size_is_left_out(language: str) -> None:
    document = boxed(("gezeigt hat.", 100, 110), ("4", 97, 107), (" Weiter", 100, 110),
                     language=language)  # fmt: skip
    assert read(document)[0] == "gezeigt hat. Weiter"


@pytest.mark.parametrize(
    "runs",
    [
        (("gezeigt hat.", 100, 110), ("4", 99.5, 109.5), (" Weiter", 100, 110)),  # 0.05 em
        (("gezeigt hat.", 100, 110), ("4", 100, 110), (" Weiter", 100, 110)),  # on the line
        (("gezeigt hat.", 100, 110), ("4", 85, 95)),  # above the run beside it, no band shared
        (("in time N", 100, 110), ("4", 97, 107)),  # one-letter variable: maths
    ],
)
def test_a_figure_not_raised_on_its_line_or_after_maths_is_kept(
    runs: tuple[tuple[str, float, float], ...],
) -> None:
    document = boxed(*runs)
    assert read(document)[0] == "".join(text for text, _, _ in runs)


@pytest.mark.parametrize("language", ["de", "en"])
def test_a_label_like_run_at_a_line_end_is_not_raised_by_the_next_lines_run(
    language: str,
) -> None:
    """#248: font boxes of lines one above the other overlap with normal leading; a run
    ending line 1 is not measured against the first run of line 2 (it would look raised by
    about 1 em)."""
    document = boxed_lines(
        (("Der Wert lag bei", 100, 111), ("4", 100, 111, 10.0)),
        (("Prozent in beiden Gruppen.", 110, 121),),
        language=language,
    )
    assert read(document)[0] == "Der Wert lag bei4\nProzent in beiden Gruppen.".replace("\n", " ")


@pytest.mark.parametrize("language", ["de", "en"])
def test_a_run_beside_a_subscript_is_not_raised(language: str) -> None:
    """#248: the rise is measured only against a neighbour in the text's size; a
    subscript set lower makes the normal run before it look raised."""
    document = boxed(
        ("die Werte", 100, 110), ("4", 100, 110), ("i", 104, 112, 7.0), (" danach", 100, 110),
        language=language,
    )  # fmt: skip
    assert read(document)[0] == "die Werte4i danach"


def test_a_printed_asterisk_marks_the_note_with_the_asterisk_operator() -> None:
    document = boxed(("Zulässigkeit", 100, 110), ("*", 97, 107), note_label=STAR)
    assert read(document) == ["Zulässigkeit", "Fußnote. Eine Notiz."]


# ---- properties ------------------------------------------------------------------------------


@given(rule_documents())
def test_both_steps_keep_the_contract_on_any_document(document: Document) -> None:
    for step in (FootnoteStep(), FootnoteTextStep()):
        check_text_step(step, [document], allow_ask=False)


@given(rule_documents())
def test_the_steps_keep_the_contract_in_german_and_remove_the_same_marks(
    document: Document,
) -> None:
    german = replace(document, language="de")
    for step in (FootnoteStep(), FootnoteTextStep()):
        check_text_step(step, [german], allow_ask=False)
    marks = [e for e in FootnoteStep().find(document, EN) if e.kind is EditKind.REMOVE]
    assert [
        e for e in FootnoteStep().find(german, StepContext("de")) if e.kind is EditKind.REMOVE
    ] == marks
    spoken = read(german)
    for index, block in enumerate(german.blocks):
        if block.kind is BlockKind.FOOTNOTE and block.text.strip():
            assert spoken[index].startswith("Fußnote")


@given(rule_documents())
def test_every_note_reads_from_footnote_and_no_superscript_label_after_a_word_stays(
    document: Document,
) -> None:
    spoken = read(document)
    assert spoken[0] == "results"  # the mark every generated document has is left out
    for index, block in enumerate(document.blocks):
        if block.kind is BlockKind.FOOTNOTE and block.text.strip():
            assert spoken[index].startswith("Footnote")
    # every edit the mark rule made removes exactly one note label
    labels = {b.label for b in document.blocks if b.kind is BlockKind.FOOTNOTE and b.label}
    for edit in FootnoteStep().find(document, EN):
        if edit.kind is EditKind.REMOVE:
            assert document.text_of(edit.span) in labels
