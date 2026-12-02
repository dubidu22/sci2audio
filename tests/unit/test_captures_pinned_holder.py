"""Who holds a sentence for a capture type, and whether a capture put back clashes, pinned
through the routes before #1544 makes them two functions beside placing: a sentence read in
two pieces (#480) with captures on the whole of it, on its first piece and on its last; two
captures of one type on one sentence; each type; and Undo and Restore with the audiobook,
with an audiobook that does not read the sentence, and with none (#934, #955).

sleep.pdf's audiobook reads its long Methods sentence (block 3) in two chunks, 3 and 4:
HEAD is the printed text of chunk 3, TAIL that of chunk 4. A capture on a piece is one a
person's file may hold (made by hand, or by a version that anchored pieces); the page only
ever writes the whole sentence (`test_captures_pinned_routes.py`).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from test_captures_pinned import (
    CHANGED,
    CREATED,
    LONG,
    LOST,
    NIGHT,
    WHOLE,
    Shelf,
    entry,
    player_data,
)
from web_helpers import offline  # noqa: F401

pytestmark = pytest.mark.usefixtures("offline")

HEAD = {"block": 3, "start": 0, "end": 152, "text": "\n".join(LONG[:2])}
TAIL = {"block": 3, "start": 153, "end": 463, "text": "\n".join(LONG[2:])}
LATE = {"block": 1, "start": 0, "end": 15, "text": "Sleep came late"}  # a piece of NIGHT
MOVED = {**WHOLE, "block": 7}  # the whole sentence's text, under a block that is gone
ELSEWHERE = {**LOST, "block": 1}  # text no block holds, at another place

B1, B2, OTHER = "00000000000000b1", "00000000000000b2", "e" * 16


def made(tmp_path: Path, entries: list[dict[str, Any]]) -> tuple[Shelf, str]:
    """sleep.pdf with its audiobook, its captures file holding `entries` alone."""
    shelf = Shelf(tmp_path)
    key = shelf.sleep()
    shelf.captured(key, entries)
    return shelf, key


def add(shelf: Shelf, key: str, kind: str, chunk: int) -> Any:
    stamp = player_data(shelf.listen(key))["audiobook"]
    text = "Other." if kind == "note" else ""
    body = {"type": kind, "chunk": chunk, "audiobook": stamp, "text": text}
    return shelf.client.post(f"/api/v1/documents/{key}/captures", json=body)


def answer(capture_id: str, kind: str, anchor: dict[str, Any], text: str) -> dict[str, Any]:
    """A capture on the long sentence as the routes answer it: at its first chunk, page 2."""
    return {
        "id": capture_id,
        "type": kind,
        "created": CREATED,
        "changed": CHANGED if kind == "note" else CREATED,
        "sentence": anchor["text"],
        "text": text,
        "chunk": 3,
        "state": "found",
        "page": 2,
    }


def file_of(shelf: Shelf, key: str) -> bytes:
    return (shelf.work(key) / "captures.json").read_bytes()


# ---- who holds a sentence (add) ----------------------------------------------------------------


@pytest.mark.parametrize("anchor", [WHOLE, HEAD, TAIL], ids=["whole", "first-piece", "last-piece"])
@pytest.mark.parametrize("kind", ["mark", "quote", "note"])
def test_a_capture_on_the_sentence_or_either_piece_holds_it_for_its_type(
    tmp_path: Path, kind: str, anchor: dict[str, Any]
) -> None:
    """From either chunk of the sentence: a mark or quote is answered with 200 (the page
    toggles), a new note is refused; nothing is written. A capture of another type is no
    holder: the new one is written, on the whole sentence."""
    text = "Mine." if kind == "note" else ""
    shelf, key = made(tmp_path, [entry(B1, kind, anchor, text)])
    before = file_of(shelf, key)
    for chunk in (3, 4):
        got = add(shelf, key, kind, chunk)
        if kind == "note":
            assert (got.status_code, got.json()) == (
                409,
                {"error": "note-exists", "message": "the sentence has a note already"},
            ), chunk
        else:
            assert (got.status_code, got.json()) == (200, answer(B1, kind, anchor, text)), chunk
    assert file_of(shelf, key) == before
    other = "quote" if kind == "mark" else "mark"
    new = add(shelf, key, other, 4)
    assert (new.status_code, new.json()["chunk"], new.json()["sentence"]) == (
        201,
        3,
        WHOLE["text"],
    )
    held = json.loads(file_of(shelf, key))["captures"]
    assert [(c["id"], c["type"], c["anchor"]) for c in held] == [
        (B1, kind, anchor),
        (new.json()["id"], other, WHOLE),
    ]


@pytest.mark.parametrize(
    ("first", "second", "holder"),
    [
        (HEAD, TAIL, B1),
        (TAIL, HEAD, B2),
        (WHOLE, HEAD, B2),
        (HEAD, WHOLE, B1),
        (WHOLE, TAIL, B1),
        (TAIL, WHOLE, B1),
    ],
    ids=["head-tail", "tail-head", "whole-head", "head-whole", "whole-tail", "tail-whole"],
)
@pytest.mark.parametrize("kind", ["mark", "quote"])
def test_of_two_captures_of_a_type_on_one_sentence_the_first_placed_holds_it(
    tmp_path: Path, kind: str, first: dict[str, Any], second: dict[str, Any], holder: str
) -> None:
    """Placed by the chunk each overlaps most (the whole sentence overlaps its last piece
    most), the file's order among those on one chunk: the first of them is answered, from
    either chunk."""
    shelf, key = made(tmp_path, [entry(B1, kind, first), entry(B2, kind, second)])
    before = file_of(shelf, key)
    anchor = first if holder == B1 else second
    for chunk in (3, 4):
        got = add(shelf, key, kind, chunk)
        assert (got.status_code, got.json()) == (200, answer(holder, kind, anchor, "")), chunk
    assert file_of(shelf, key) == before


def test_captures_on_other_sentences_or_not_found_hold_no_sentence(tmp_path: Path) -> None:
    shelf, key = made(
        tmp_path,
        [entry(B1, "mark", NIGHT), entry(B2, "mark", LOST), entry(OTHER, "mark", ELSEWHERE)],
    )
    new = add(shelf, key, "mark", 3)
    assert (new.status_code, new.json()["chunk"], new.json()["state"]) == (201, 3, "found")


# ---- whether a capture put back clashes (Undo, Restore) ----------------------------------------


def clashed(kind: str) -> dict[str, str]:
    return {"error": "captured-again", "message": f"the sentence has a {kind} again"}


def without_audiobook(shelf: Shelf, key: str) -> None:
    (shelf.work(key) / "audio.json").unlink()


def without_document(shelf: Shelf, key: str) -> None:
    without_audiobook(shelf, key)
    (shelf.work(key) / "document.json").write_text("{broken", encoding="utf-8")


def of_one_chapter(shelf: Shelf, key: str) -> None:
    shelf.remade(key, [1])  # Methods alone: the Introduction is not read


BOOKS = {
    "audiobook": lambda shelf, key: None,
    "one-chapter": of_one_chapter,
    "no-audiobook": without_audiobook,
    "no-document": without_document,
}

CLASHES = [
    # in the audiobook: the sentence the page shows, its pieces joined
    ("audiobook", ("mark", WHOLE), ("mark", HEAD), True),
    ("audiobook", ("mark", WHOLE), ("mark", TAIL), True),
    ("audiobook", ("mark", HEAD), ("mark", TAIL), True),
    ("audiobook", ("mark", TAIL), ("mark", WHOLE), True),
    ("audiobook", ("note", WHOLE), ("note", HEAD), True),
    ("audiobook", ("quote", WHOLE), ("mark", HEAD), False),
    ("audiobook", ("mark", WHOLE), ("mark", NIGHT), False),
    ("audiobook", ("mark", WHOLE), ("mark", MOVED), True),
    ("audiobook", ("note", LOST), ("note", LOST), True),
    ("audiobook", ("note", LOST), ("note", ELSEWHERE), False),
    # an audiobook that does not read the sentence: only the same anchor clashes
    ("one-chapter", ("mark", NIGHT), ("mark", LATE), False),
    ("one-chapter", ("mark", NIGHT), ("mark", NIGHT), True),
    # no audiobook: anchors that overlap in the document (#934), found there first (#955)
    ("no-audiobook", ("mark", WHOLE), ("mark", HEAD), True),
    ("no-audiobook", ("mark", WHOLE), ("mark", TAIL), True),
    ("no-audiobook", ("mark", HEAD), ("mark", TAIL), False),
    ("no-audiobook", ("mark", NIGHT), ("mark", LATE), True),
    ("no-audiobook", ("mark", WHOLE), ("mark", NIGHT), False),
    ("no-audiobook", ("quote", WHOLE), ("mark", HEAD), False),
    ("no-audiobook", ("mark", WHOLE), ("mark", MOVED), True),
    ("no-audiobook", ("note", LOST), ("note", LOST), True),
    ("no-audiobook", ("note", LOST), ("note", ELSEWHERE), False),
    # no audiobook and no readable document: the stored places
    ("no-document", ("mark", WHOLE), ("mark", HEAD), True),
    ("no-document", ("mark", WHOLE), ("mark", MOVED), False),
    ("no-document", ("mark", HEAD), ("mark", TAIL), False),
]


def _name(anchor: dict[str, Any]) -> str:
    names = {"whole": WHOLE, "head": HEAD, "tail": TAIL, "night": NIGHT, "late": LATE}
    names |= {"moved": MOVED, "lost": LOST, "elsewhere": ELSEWHERE}
    return next(name for name, value in names.items() if value == anchor)


@pytest.mark.parametrize(
    ("book", "removed", "other", "clash"),
    CLASHES,
    ids=[f"{book}-{r[0]}-{_name(r[1])}-{o[0]}-{_name(o[1])}" for book, r, o, _ in CLASHES],
)
def test_a_capture_put_back_clashes_with_one_of_its_type_on_its_sentence(
    tmp_path: Path,
    book: str,
    removed: tuple[str, dict[str, Any]],
    other: tuple[str, dict[str, Any]],
    clash: bool,
) -> None:
    """A capture is removed, the file then holds `other` alone, and the removed one is put
    back by Restore (PUT) and by Undo: both are refused 409 with nothing written on a
    clash; else Restore answers 200 and puts it first, where it stood, and Undo, after it
    is removed again, 201."""
    kind, anchor = removed
    text = "Mine." if kind == "note" else ""
    shelf, key = made(tmp_path, [entry(B1, kind, anchor, text)])
    BOOKS[book](shelf, key)
    url = f"/api/v1/documents/{key}/captures/{B1}"
    gone = shelf.client.delete(url)
    assert gone.status_code == 200, gone.text
    other_text = "Theirs." if other[0] == "note" else ""
    shelf.captured(key, [entry(OTHER, other[0], other[1], other_text)])
    before = file_of(shelf, key)
    put = shelf.client.put(url, json=gone.json()["record"])
    if clash:
        assert (put.status_code, put.json()) == (409, clashed(kind))
        undo = shelf.client.post(f"{url}/restore")
        assert (undo.status_code, undo.json()) == (409, clashed(kind))
        assert file_of(shelf, key) == before
        return
    assert (put.status_code, put.json()) == (200, gone.json())
    assert [c["id"] for c in json.loads(file_of(shelf, key))["captures"]] == [B1, OTHER]
    again = shelf.client.delete(url)
    assert again.status_code == 200, again.text
    undo = shelf.client.post(f"{url}/restore")
    assert (undo.status_code, undo.json()) == (201, again.json())
    assert [c["id"] for c in json.loads(file_of(shelf, key))["captures"]] == [B1, OTHER]
