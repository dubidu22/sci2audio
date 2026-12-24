"""A capture found again when only single letters, accents and signs of its sentence
changed (#2465): a document laid out again by a newer version reads maths letters an older
one missed ("properties of ̂ are" is now "properties of ̂𝜃 are"), so the sentence the
capture holds is no longer printed word for word. It is looked for a second time by its
words of three or more letters, in the same order, and found only where exactly one
sentence of the document fits."""

from __future__ import annotations

import re
import sys
import threading
from collections import Counter
from collections.abc import Callable, Sequence

import pytest
from test_web_player import readalong

from sci2audio.app import placing
from sci2audio.app.audiobook import Position
from sci2audio.app.placing import finder, locate, place, start_of
from sci2audio.app.sentences import sentence_map
from sci2audio.core import Anchor, Capture, CaptureType, Document, Span
from sci2audio.testing.documents import make_document

BEFORE = "A sentence before it."
AFTER = "And one after it."


def paragraph(sentence: str) -> str:
    return f"{BEFORE} {sentence} {AFTER}"


def spans_of(block: int, text: str, sentences: Sequence[str]) -> list[tuple[int, int, int]]:
    out = []
    for sentence in sentences:
        start = text.index(sentence)
        out.append((block, start, start + len(sentence)))
    return out


def new_book(sentence: str, blocks_before: int = 1) -> tuple[Document, list[tuple[int, int, int]]]:
    """The document laid out again, the changed sentence read in a paragraph of three, after
    `blocks_before` headings, each read too."""
    headings = [("heading", f"Heading number {n}") for n in range(blocks_before)]
    text = paragraph(sentence)
    document = make_document([*headings, ("paragraph", text)])
    spans = [(n, 0, len(f"Heading number {n}")) for n in range(blocks_before)]
    spans += spans_of(blocks_before, text, [BEFORE, sentence, AFTER])
    return document, spans


def mark(anchor: Anchor) -> Capture:
    return Capture("0" * 16, CaptureType.MARK, "2026-12-02T10:00:00Z", "", anchor, "")


def old_anchor(printed: str) -> Anchor:
    """The sentence as an older version printed it, alone in its block."""
    return Anchor(0, 0, len(printed), printed)


# old as the older version printed it, new as this one does (the evidence of #2465)
CHANGED = [
    pytest.param(
        "Asymptotic and non-asymptotic properties of ̂ are studied in (Alquier and Gerber 2024).",
        "Asymptotic and non-asymptotic properties of ̂\U0001d703 are studied in (Alquier "
        "and Gerber 2024).",
        id="a maths letter under its accent",
    ),
    pytest.param(
        "By default, the median heuristic is used to choose (the median\nheuristic was used "
        "successfully in many applications).",
        "By default, the median heuristic is used to choose \U0001d6fe (the median heuristic "
        "was used successfully in many applications).",
        id="a maths letter added",
    ),
    pytest.param(
        "In particular, when the kernel is bounded, this estimator enjoys very strong "
        "robustness\nproperties.",
        "In particular, when the kernel \U0001d458 is bounded, this estimator enjoys very "
        "strong robustness properties.",
        id="a line end and a maths letter",
    ),
    pytest.param(
        "The theory suggests that ̂ reg is more robust than ̃ reg, say ( > 5 000).",
        "The theory suggests that ̂\U0001d703reg is more robust than ̃\U0001d703reg, "
        "say \U0001d45b (\U0001d45b > 5 000).",
        id="maths letters before a word and signs",
    ),
    pytest.param(
        "Let 1, … , be -valued random variables, as shown in (Cherief-Abdellatif 2022).",
        "Let \U0001d44b1, … , \U0001d44b\U0001d45b be \U0001d4b3-valued random variables, as "
        "shown in (Chérief-Abdellatif 2022).",
        id="letters with digits, and an accent on a word",
    ),
]


def pair(n: int) -> tuple[str, str]:
    old, new = CHANGED[n].values
    return str(old), str(new)


@pytest.mark.parametrize(("old", "new"), CHANGED)
def test_a_sentence_whose_maths_letters_changed_is_found_at_its_sentence(
    old: str, new: str
) -> None:
    document, spans = new_book(new)
    sentences = sentence_map(document, readalong(spans, joins=()))
    assert place([mark(old_anchor(old))], sentences)[0].chunk == 2
    assert place([mark(old_anchor(old))], sentences)[0].placement == "found"
    # the place found lies in that sentence, which an export names the page of
    start = finder(document)(old_anchor(old))
    assert start is not None
    sentence = spans[2]
    assert start[0] == sentence[0]
    assert sentence[1] <= start[1] < sentence[2]


def test_a_sentence_read_in_pieces_shows_at_its_first_piece() -> None:
    old, new = pair(1)
    document, spans = new_book(new)
    block, start, end = spans[2]
    cut = new.index("(the")
    pieces = [*spans[:2], (block, start, start + cut - 1), (block, start + cut, end), spans[3]]
    sentences = sentence_map(document, readalong(pieces, joins=(3,)))
    (placed,) = place([mark(old_anchor(old))], sentences)
    assert (placed.chunk, placed.placement) == (2, "found")


def test_the_stored_capture_is_not_rewritten() -> None:
    old, new = pair(0)
    document, spans = new_book(new)
    capture = mark(old_anchor(old))
    (placed,) = place([capture], sentence_map(document, readalong(spans)))
    assert placed.placement == "found"
    assert placed.capture is capture
    assert placed.capture.anchor == Anchor(0, 0, len(old), old)


def test_a_listening_position_lands_on_its_sentence() -> None:
    old, new = pair(2)
    document, spans = new_book(new)
    assert start_of(old_anchor(old), sentence_map(document, readalong(spans))) == Position(0, 2.0)


def test_a_sentence_far_from_its_old_block_is_found_too() -> None:
    """A newer layout numbers the blocks otherwise: in the paper of #2465 a sentence's block
    moved by up to 80, so the whole document is looked in, and one fit in all of it counts."""
    old, new = pair(0)
    document, spans = new_book(new, blocks_before=120)
    (placed,) = place([mark(old_anchor(old))], sentence_map(document, readalong(spans)))
    assert (placed.chunk, placed.placement) == (121, "found")


OLD = "All these works provide strong evidence that ̂ is very robust to contamination."
NEW = "All these works provide strong evidence that ̂\U0001d703 is very robust to contamination."


@pytest.mark.parametrize(
    "new",
    [
        NEW.replace("strong", "weak"),
        NEW.replace("very ", ""),
        NEW.replace("very robust", "robust very"),
        NEW.replace("is very", "and very"),  # a word of three letters is no single letter
        NEW.replace("contamination", "contaminations"),
    ],
    ids=["a word changed", "a word left out", "the order changed", "a word added", "a longer word"],
)
def test_a_sentence_whose_words_changed_is_not_found(new: str) -> None:
    document, spans = new_book(new)
    (placed,) = place([mark(old_anchor(OLD))], sentence_map(document, readalong(spans)))
    assert (placed.chunk, placed.placement) == (None, "not-found")


def test_two_sentences_that_fit_mean_not_found() -> None:
    """Printed twice, even far apart: a wrong place is worse than none."""
    text = paragraph(NEW)
    twice = NEW.replace("\U0001d703", "\U0001d465")
    document = make_document([("paragraph", text), ("paragraph", f"Again: {twice}")])
    spans = [*spans_of(0, text, [BEFORE, NEW, AFTER]), (1, 0, len(twice) + 7)]
    (placed,) = place(
        [mark(Anchor(0, 22, 22 + len(OLD), OLD))], sentence_map(document, readalong(spans))
    )
    assert placed.placement == "not-found"
    assert finder(document)(Anchor(0, 22, 22 + len(OLD), OLD)) is None


def test_a_sentence_with_no_word_of_three_letters_is_not_looked_for_again() -> None:
    old = "( , ̂ ) + 2 ."
    document, spans = new_book("\U0001d451(\U0001d443, \U0001d443̂) + 2 \U0001d45b.")
    (placed,) = place([mark(old_anchor(old))], sentence_map(document, readalong(spans)))
    assert placed.placement == "not-found"


def test_a_sentence_printed_word_for_word_is_found_as_before() -> None:
    """The second look comes last: the same text, even far away, is found by the first."""
    document, spans = new_book(NEW)
    found = locate([old_anchor(NEW)], lambda a: a, document, [Span(*s) for s in spans])
    assert found == [(old_anchor(NEW), 2, "found")]


# ---- speed: 500 captures in a long paper ---------------------------------------------------


def long_paper() -> tuple[Document, list[Span], list[Anchor]]:
    """300 paragraphs of six sentences, each with maths letters, and 500 anchors on them as
    an older version printed them: two of five with their maths letters missing, one of five
    whose sentence is gone, the others word for word."""
    texts, spans, anchors = [], [], []
    letters = ["\U0001d465", "\U0001d703", "\U0001d45b", "\U0001d6fe"]
    for block in range(300):
        said = [
            f"Lemma {1000 + block} part {k} shows that {letters[k % 4]} bounds estimator "
            f"{10000 + block * 6 + k} uniformly over {letters[(k + 1) % 4]} samples."
            for k in range(6)
        ]
        text = " ".join(said)
        texts.append(("paragraph", text))
        spans += spans_of(block, text, said)
        if block % 3 == 0 and len(anchors) < 500:
            for k, sentence in enumerate(said[:5]):
                start = text.index(sentence)
                kind = (block + k) % 5
                if kind in (0, 1):
                    printed = sentence.replace(letters[k % 4] + " ", "").replace(
                        letters[(k + 1) % 4] + " ", ""
                    )
                elif kind == 2:
                    printed = f"A sentence {block} {k} that this paper no longer prints."
                else:
                    printed = sentence
                anchors.append(Anchor(block + 2, start, start + len(printed), printed))
    return make_document(texts), [Span(*span) for span in spans], anchors[:500]


Place = tuple[tuple[int, int, int], tuple[int, int]] | None
Near = Callable[[placing._Finder, str], Place]
Paper = tuple[Document, list[Span], list[Anchor]]
SECOND_LOOK: Near = placing._Finder._near

# The second look may add a fifth to the time of placing (#2465). Its instructions are the
# dearer ones (a regex over a block, a list compare, against the loop over characters that
# most of the rest is), so the fifth of the time is this share of the instructions: measured
# together, 4.3% more instructions took 14 to 16% more time on Linux, Windows and macOS alike
# (#2571).
MOST_MORE_INSTRUCTIONS = 0.055


@pytest.fixture(scope="module")
def paper() -> Paper:
    document, spans, anchors = long_paper()
    assert len(anchors) == 500
    return document, spans, anchors


def lost_with(near: Near, paper: Paper) -> int:
    """Places the 500 captures with `near` as the second look; how many are not found."""
    document, spans, anchors = paper
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(placing._Finder, "_near", near)
        placed = locate(anchors, lambda a: a, document, spans)
    return [state for _, _, state in placed].count("not-found")


def no_second_look(finder: placing._Finder, needle: str) -> None:
    return None


def instructions(work: Callable[[], object]) -> int:
    """How many bytecode instructions this thread runs in `work`: the same number on a busy
    machine as on an idle one, where a time is not (#2571)."""
    monitoring, here, count = sys.monitoring, threading.get_ident(), 0

    def one_more(code: object, offset: int) -> None:
        nonlocal count
        if threading.get_ident() == here:
            count += 1

    tool, event = monitoring.PROFILER_ID, monitoring.events.INSTRUCTION
    monitoring.use_tool_id(tool, "instructions of a test")
    try:
        monitoring.register_callback(tool, event, one_more)
        monitoring.set_events(tool, event)
        work()
    finally:
        monitoring.set_events(tool, monitoring.events.NO_EVENTS)
        monitoring.register_callback(tool, event, None)
        monitoring.free_tool_id(tool)
    return count


def more_instructions(near: Near, paper: Paper) -> float:
    """The share `near` adds to the instructions of placing with no second look."""
    now = instructions(lambda: lost_with(near, paper))
    before = instructions(lambda: lost_with(no_second_look, paper))
    return now / before - 1


def reads_words_once(near: Near, paper: Paper) -> bool:
    """Whether the words of each block, and of each capture, are read at most once. One
    instruction reads a whole text, however long, so `instructions` alone would miss it."""
    keys: Counter[str] = Counter()
    offsets: Counter[str] = Counter()
    read_keys, read_offsets = placing._long_word_keys, placing._long_words

    def counted_keys(text: str) -> list[str]:
        keys[text] += 1
        return read_keys(text)

    def counted_offsets(text: str) -> list[tuple[str, int, int]]:
        offsets[text] += 1
        return read_offsets(text)

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(placing, "_long_word_keys", counted_keys)
        patched.setattr(placing, "_long_words", counted_offsets)
        lost_with(near, paper)
    document, _, anchors = paper
    blocks = Counter(block.text for block in document.blocks)
    assert keys
    assert offsets
    return keys <= blocks + Counter(a.text for a in anchors) and offsets <= blocks


def test_the_second_look_finds_200_more_of_500_captures_in_a_long_paper(paper: Paper) -> None:
    assert lost_with(SECOND_LOOK, paper) == 100
    assert lost_with(no_second_look, paper) == 300


def test_500_captures_in_a_long_paper_place_in_todays_time(paper: Paper) -> None:
    """Within a fifth of the time placing them took before the second look (#2465), when
    the sentences it finds were not found, judged by the work done and not by a clock."""
    assert more_instructions(SECOND_LOOK, paper) <= MOST_MORE_INSTRUCTIONS


def test_500_captures_in_a_long_paper_read_its_words_once(paper: Paper) -> None:
    assert reads_words_once(SECOND_LOOK, paper)


def an_index_for_each_capture(finder: placing._Finder, needle: str) -> Place:
    finder._index = None
    return SECOND_LOOK(finder, needle)


def the_offsets_for_each_capture(finder: placing._Finder, needle: str) -> Place:
    finder._words.clear()
    return SECOND_LOOK(finder, needle)


def every_place_of_the_first_word(finder: placing._Finder, needle: str) -> Place:
    found = SECOND_LOOK(finder, needle)
    keys = placing._long_word_keys(needle)
    assert finder._index is not None
    fits = [
        block
        for block, at in finder._index.get(keys[0], ())
        if finder._word_keys[block][at : at + len(keys)] == keys
    ]
    return found if len(fits) == 1 else None


def a_pattern_over_every_block(finder: placing._Finder, needle: str) -> Place:
    words = map(re.escape, placing._long_word_keys(needle))
    pattern = re.compile(r"\W+(?:\w{1,2}\W+)*".join(words))
    fits = [
        (block, match)
        for block in range(len(finder.texts))
        for match in pattern.finditer(finder.normal(block)[0])
    ]
    if len(fits) != 1:
        return None
    ((block, match),) = fits
    where = finder.normal(block)[1]
    start = where[match.start()]
    return (block, start, where[match.end() - 1] + 1), (block, start)


@pytest.mark.parametrize("slow", [every_place_of_the_first_word, a_pattern_over_every_block])
def test_a_second_look_that_searches_too_much_is_over_the_time(slow: Near, paper: Paper) -> None:
    assert lost_with(slow, paper) == 100
    assert more_instructions(slow, paper) > MOST_MORE_INSTRUCTIONS


@pytest.mark.parametrize("slow", [an_index_for_each_capture, the_offsets_for_each_capture])
def test_a_second_look_that_reads_words_again_is_seen(slow: Near, paper: Paper) -> None:
    assert lost_with(slow, paper) == 100
    assert not reads_words_once(slow, paper)
