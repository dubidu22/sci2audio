"""A capture found again when only single letters, accents and signs of its sentence
changed (#2465): a document laid out again by a newer version reads maths letters an older
one missed ("properties of ̂ are" is now "properties of ̂𝜃 are"), so the sentence the
capture holds is no longer printed word for word. It is looked for a second time by its
words of three or more letters, in the same order, and found only where exactly one
sentence of the document fits."""

from __future__ import annotations

import time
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


def timed(work: Callable[[], object]) -> float:
    began = time.process_time()
    work()
    return time.process_time() - began


def checked_placements() -> tuple[Callable[[], object], Callable[[], object]]:
    document, spans, anchors = long_paper()
    assert len(anchors) == 500

    def now() -> list[tuple[Anchor, int | None, str]]:
        return locate(anchors, lambda a: a, document, spans)

    def today() -> list[tuple[Anchor, int | None, str]]:
        with pytest.MonkeyPatch.context() as patched:
            patched.setattr(placing._Finder, "_near", lambda self, needle: None)
            return now()

    assert [state for _, _, state in now()].count("not-found") == 100
    assert [state for _, _, state in today()].count("not-found") == 300
    return now, today


def test_the_second_look_finds_200_more_of_500_captures_in_a_long_paper() -> None:
    checked_placements()


@pytest.mark.quarantined(
    issue=2571, reason="CPU time ratio varies across runs on Windows and Linux"
)
def test_500_captures_in_a_long_paper_place_in_todays_time() -> None:
    """Within a fifth of the time placing them took before the second look (#2465), when
    the sentences it finds were not found. Each way is timed seven times, in turns, and the
    fastest of each counts, so a busy machine slows both alike."""
    now, today = checked_placements()
    times: dict[str, list[float]] = {"now": [], "today": []}
    for _ in range(7):
        times["now"].append(timed(now))
        times["today"].append(timed(today))
    assert min(times["now"]) <= min(times["today"]) * 1.2
