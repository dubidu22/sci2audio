"""The capture routes' statuses, kinds and bodies, pinned before #1540 moves who holds a
sentence and whether a capture put back clashes out of the API (#1541): a new capture
(201), the 200 that answers a mark or quote already on the sentence (the page toggles), a
note that exists, no such sentence, another audiobook, a missing capture, an expired undo,
the limits, a refused text, and a file that can't be written.

sleep.pdf's audiobook reads six chunks: 0 Introduction, 1 "Sleep came late…", 2 Methods,
3 and 4 the two pieces of one long sentence, 5 "We measured…". Its captures file holds
SLEEP_CAPTURES. A new capture's id and times are made when it is set, so those three are
pinned by their form; everything else is literal.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import pytest
from test_captures_pinned import (
    CHANGED,
    CREATED,
    INTRO,
    LOST,
    METHODS,
    NIGHT,
    TWICE,
    WHOLE,
    Shelf,
    entry,
    player_data,
)
from web_helpers import offline  # noqa: F401

pytestmark = pytest.mark.usefixtures("offline")

TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
NOW = "<now>"
NEW = "<new id>"
# the model refuses a lone surrogate before the store's own check of a note's text could
UNPARSED = "text: Input should be a valid string, unable to parse raw data as a unicode string"
JSON = {"Content-Type": "application/json"}  # sent as JSON escapes: a lone surrogate too


@pytest.fixture
def sleep(tmp_path: Path) -> dict[str, Any]:
    shelf = Shelf(tmp_path)
    key = shelf.sleep()
    stamp = player_data(shelf.listen(key))["audiobook"]
    return {
        "shelf": shelf,
        "client": shelf.client,
        "key": key,
        "url": f"/api/v1/documents/{key}/captures",
        "stamp": stamp,
        "file": shelf.work(key) / "captures.json",
    }


def add(sleep: dict[str, Any], kind: str, chunk: int, text: str = "", **more: Any) -> Any:
    body = {"type": kind, "chunk": chunk, "audiobook": sleep["stamp"], "text": text, **more}
    return sleep["client"].post(sleep["url"], json=body)


def answer(
    capture_id: str,
    kind: str,
    anchor: dict[str, Any],
    text: str,
    chunk: int | None,
    state: str,
    page: int | None,
) -> dict[str, Any]:
    """A capture as the routes answer it: where this audiobook shows it, and its PDF page."""
    changed = CHANGED if kind == "note" else CREATED
    return {
        "id": capture_id,
        "type": kind,
        "created": CREATED,
        "changed": changed,
        "sentence": anchor["text"],
        "text": text,
        "chunk": chunk,
        "state": state,
        "page": page,
    }


def made_now(body: dict[str, Any]) -> dict[str, Any]:
    """A new capture's answer with its id and times, made when it was set, by their form."""
    assert re.fullmatch("[0-9a-f]{16}", body["id"]), body
    assert TIME.fullmatch(body["created"]), body
    assert body["changed"] == body["created"], body
    return {**body, "id": NEW, "created": NOW, "changed": NOW}


def sealed(body: dict[str, Any], at: int) -> dict[str, Any]:
    """A removal's answer with its seal, made with this server run's key, by its form."""
    record = body["record"]
    assert re.fullmatch("[0-9a-f]{64}", record["seal"]), record
    assert record["at"] == at
    return {**body, "record": {**record, "seal": "<seal>"}}


def record(kind: str, anchor: dict[str, Any], text: str, at: int) -> dict[str, Any]:
    """What a removal answers for Restore, its seal by its form."""
    changed = CHANGED if kind == "note" else CREATED
    return {
        "type": kind,
        "created": CREATED,
        "changed": changed,
        "anchor": dict(anchor),
        "text": text,
        "at": at,
        "seal": "<seal>",
    }


def error(kind: str, message: str) -> dict[str, str]:
    return {"error": kind, "message": message}


# ---- adding ------------------------------------------------------------------------------------


def test_a_new_capture_answers_201_and_is_written_last(sleep: dict[str, Any]) -> None:
    mark = add(sleep, "mark", 0)
    assert (mark.status_code, made_now(mark.json())) == (
        201,
        {**answer(NEW, "mark", INTRO, "", 0, "found", 1), "created": NOW, "changed": NOW},
    )
    note = add(sleep, "note", 5, "Why twice?")
    assert (note.status_code, made_now(note.json())) == (
        201,
        {**answer(NEW, "note", TWICE, "Why twice?", 5, "found", 2), "created": NOW, "changed": NOW},
    )
    quote = add(sleep, "quote", 2)
    assert (quote.status_code, made_now(quote.json())) == (
        201,
        {**answer(NEW, "quote", METHODS, "", 2, "found", 2), "created": NOW, "changed": NOW},
    )
    held = json.loads(sleep["file"].read_text(encoding="utf-8"))["captures"]
    assert [c["id"] for c in held[6:]] == [mark.json()["id"], note.json()["id"], quote.json()["id"]]
    assert [c["anchor"] for c in held[6:]] == [INTRO, TWICE, METHODS]


def test_a_new_capture_from_a_sentences_second_piece_holds_the_whole_sentence(
    sleep: dict[str, Any],
) -> None:
    """Chunk 4 is the second piece of the long sentence (#480): the capture is answered at
    its first chunk, and the anchor written is the whole sentence, not the piece."""
    quote = add(sleep, "quote", 4)
    assert (quote.status_code, made_now(quote.json())) == (
        201,
        {**answer(NEW, "quote", WHOLE, "", 3, "found", 2), "created": NOW, "changed": NOW},
    )
    held = json.loads(sleep["file"].read_text(encoding="utf-8"))["captures"]
    assert [(c["id"], c["type"], c["anchor"]) for c in held[6:]] == [
        (quote.json()["id"], "quote", WHOLE)
    ]
    again = add(sleep, "quote", 3)  # the first piece finds it: the page toggles
    assert (again.status_code, again.json()) == (200, quote.json())


@pytest.mark.parametrize(
    ("kind", "chunk", "there"),
    [
        ("mark", 3, answer("00000000000000a2", "mark", WHOLE, "", 3, "found", 2)),
        ("mark", 4, answer("00000000000000a2", "mark", WHOLE, "", 3, "found", 2)),  # a piece
        ("quote", 1, answer("00000000000000a6", "quote", NIGHT, "", 1, "found", 1)),
    ],
    ids=["mark", "mark-on-a-piece", "quote"],
)
def test_a_mark_or_quote_on_a_sentence_that_has_one_answers_it_with_200(
    sleep: dict[str, Any], kind: str, chunk: int, there: dict[str, Any]
) -> None:
    """The page toggles: it removes what it is answered. Nothing is written."""
    before = sleep["file"].read_bytes()
    got = add(sleep, kind, chunk)
    assert (got.status_code, got.json()) == (200, there)
    assert sleep["file"].read_bytes() == before


@pytest.mark.parametrize("chunk", [3, 4], ids=["first-piece", "second-piece"])
def test_a_new_note_on_a_sentence_that_has_one_is_refused(
    sleep: dict[str, Any], chunk: int
) -> None:
    before = sleep["file"].read_bytes()
    got = add(sleep, "note", chunk, "Other.")
    assert (got.status_code, got.json()) == (
        409,
        error("note-exists", "the sentence has a note already"),
    )
    assert sleep["file"].read_bytes() == before


def test_no_such_sentence_another_audiobook_and_no_such_document(sleep: dict[str, Any]) -> None:
    before = sleep["file"].read_bytes()
    beyond = add(sleep, "mark", 6)
    assert (beyond.status_code, beyond.json()) == (
        422,
        error("no-such-sentence", "the audiobook has no such sentence"),
    )
    other = add(sleep, "mark", 0, audiobook="0" * 16)
    assert (other.status_code, other.json()) == (
        409,
        error("other-audiobook", "the audiobook was made again since this page"),
    )
    client, missing = sleep["client"], "f" * 16
    url = f"/api/v1/documents/{missing}/captures"
    nowhere = error("not-found", f"no document {missing}")
    body = {"type": "mark", "chunk": 0, "audiobook": sleep["stamp"]}
    a_record = {**record("mark", INTRO, "", 0), "seal": ""}
    for method, path, sent in (
        ("POST", url, body),
        ("PATCH", f"{url}/{'e' * 16}", {"text": "x"}),
        ("DELETE", f"{url}/{'e' * 16}", None),
        ("POST", f"{url}/{'e' * 16}/restore", None),
        ("PUT", f"{url}/{'e' * 16}", a_record),
    ):
        got = client.request(method, path, json=sent)
        assert (got.status_code, got.json()) == (404, nowhere), (method, path)
    assert sleep["file"].read_bytes() == before


@pytest.mark.parametrize(
    ("sent", "status", "said"),
    [
        (
            {"type": "mark", "text": "x"},
            422,
            error("invalid", "a mark holds no text; only a note does"),
        ),
        (
            {"type": "quote", "text": " "},
            422,
            error("invalid", "a quote holds no text; only a note does"),
        ),
        (
            {"type": "note"},
            422,
            error("invalid", "a note holds text; an empty note is removed instead"),
        ),
        (
            {"type": "note", "text": " \n"},
            422,
            error("invalid", "a note holds text; an empty note is removed instead"),
        ),
        (
            {"type": "note", "text": "a\ud800b"},
            422,
            error(
                "invalid",
                UNPARSED,
            ),
        ),
        (
            {"type": "note", "text": "a\x00b"},
            422,
            error("invalid", "text: String should match pattern '^[^\\x00]*$'"),
        ),
        (
            {"type": "note", "text": "x" * 4001},
            422,
            error("invalid", "text: String should have at most 4000 characters"),
        ),
        (  # a card holds its back (#1691); a type it does not know is still refused
            {"type": "card"},
            422,
            error("invalid", "a card holds text; an empty card is removed instead"),
        ),
        (
            {"type": "flashcard"},
            422,
            error("invalid", "type: Input should be 'mark', 'note', 'quote' or 'card'"),
        ),
        (
            {"type": "mark", "chunk": -1},
            422,
            error("invalid", "chunk: Input should be greater than or equal to 0"),
        ),
    ],
    ids=[
        "mark",
        "quote",
        "note-empty",
        "note-blank",
        "surrogate",
        "nul",
        "too-long",
        "card",
        "unknown-type",
        "negative",
    ],
)
def test_a_refused_text_or_field_is_422_and_nothing_is_written(
    sleep: dict[str, Any], sent: dict[str, Any], status: int, said: dict[str, str]
) -> None:
    before = sleep["file"].read_bytes()
    body = {"chunk": 0, "audiobook": sleep["stamp"], **sent}
    got = sleep["client"].post(sleep["url"], content=json.dumps(body), headers=JSON)
    assert (got.status_code, got.json()) == (status, said)
    assert sleep["file"].read_bytes() == before


# ---- a note's text -----------------------------------------------------------------------------


def test_a_notes_text_changes_and_other_captures_and_texts_are_refused(
    sleep: dict[str, Any],
) -> None:
    client, url = sleep["client"], sleep["url"]
    note = f"{url}/00000000000000a3"
    before = sleep["file"].read_bytes()
    same = client.patch(note, json={"text": "=1+1, ask Sam."})
    assert (same.status_code, same.json()) == (
        200,
        answer("00000000000000a3", "note", WHOLE, "=1+1, ask Sam.", 3, "found", 2),
    )
    assert sleep["file"].read_bytes() == before  # the same text is no change: nothing written
    for capture_id, kind in (("00000000000000a2", "mark"), ("00000000000000a1", "quote")):
        refused = client.patch(f"{url}/{capture_id}", json={"text": "x"})
        assert (refused.status_code, refused.json()) == (
            422,
            error("invalid", f"a {kind} holds no text"),
        )
    for text, said in (
        ("", "text: String should have at least 1 character"),
        (" ", "a note holds text; an empty note is removed instead"),
        (
            "a\ud800",
            UNPARSED,
        ),
    ):
        refused = client.patch(note, content=json.dumps({"text": text}), headers=JSON)
        assert (refused.status_code, refused.json()) == (422, error("invalid", said)), text
    missing = client.patch(f"{url}/{'f' * 16}", json={"text": "x"})
    assert (missing.status_code, missing.json()) == (
        404,
        error("not-found", f"no capture {'f' * 16}"),
    )
    assert sleep["file"].read_bytes() == before
    changed = client.patch(note, json={"text": "Ask Kim."})
    assert changed.status_code == 200
    body = changed.json()
    assert TIME.fullmatch(body["changed"])
    assert body["changed"] != CHANGED
    assert {**body, "changed": NOW} == {
        **answer("00000000000000a3", "note", WHOLE, "Ask Kim.", 3, "found", 2),
        "changed": NOW,
    }


def test_a_capture_id_that_is_no_id_is_refused(sleep: dict[str, Any]) -> None:
    got = sleep["client"].delete(f"{sleep['url']}/not-an-id")
    assert (got.status_code, got.json()) == (
        422,
        error("invalid", "path.capture_id: String should match pattern '^[0-9a-f]{16}$'"),
    )


# ---- removal, Undo and Restore -----------------------------------------------------------------


def test_removal_undo_and_its_expiry(sleep: dict[str, Any]) -> None:
    shelf, client, url = sleep["shelf"], sleep["client"], sleep["url"]
    mark = f"{url}/00000000000000a4"
    removed = client.delete(mark)
    assert (removed.status_code, sealed(removed.json(), 3)) == (
        200,
        {
            **answer("00000000000000a4", "mark", NIGHT, "", 1, "found", 1),
            "record": record("mark", NIGHT, "", 3),
        },
    )
    again = client.delete(mark)
    assert (again.status_code, again.json()) == (
        404,
        error("not-found", "no capture 00000000000000a4"),
    )
    back = client.post(f"{mark}/restore")
    assert (back.status_code, back.json()) == (201, removed.json())
    expired = error("undo-expired", "the capture can no longer be put back")
    twice = client.post(f"{mark}/restore")
    assert (twice.status_code, twice.json()) == (410, expired)  # it is there: nothing kept
    never = client.post(f"{url}/{'e' * 16}/restore")
    assert (never.status_code, never.json()) == (410, expired)  # never removed: not 404
    client.delete(mark)
    shelf.clock.advance(600)
    in_time = client.post(f"{mark}/restore")
    assert in_time.status_code == 201
    client.delete(mark)
    shelf.clock.advance(601)
    late = client.post(f"{mark}/restore")
    assert (late.status_code, late.json()) == (410, expired)
    put = client.put(mark, json=removed.json()["record"])
    assert (put.status_code, put.json()) == (200, removed.json())
    held = json.loads(sleep["file"].read_text(encoding="utf-8"))["captures"]
    assert [c["id"] for c in held] == [f"00000000000000a{n}" for n in range(1, 7)]


def test_a_sentence_captured_again_refuses_undo_and_restore(sleep: dict[str, Any]) -> None:
    client, url = sleep["client"], sleep["url"]
    removed = client.delete(f"{url}/00000000000000a4").json()
    assert add(sleep, "mark", 1).status_code == 201
    before = sleep["file"].read_bytes()
    clash = error("captured-again", "the sentence has a mark again")
    undo = client.post(f"{url}/00000000000000a4/restore")
    assert (undo.status_code, undo.json()) == (409, clash)
    restore = client.put(f"{url}/00000000000000a4", json=removed["record"])
    assert (restore.status_code, restore.json()) == (409, clash)
    assert sleep["file"].read_bytes() == before


def test_restore_refuses_an_unsealed_record_and_another_capture_under_its_id(
    sleep: dict[str, Any],
) -> None:
    client, url = sleep["client"], sleep["url"]
    note = f"{url}/00000000000000a3"
    removed = client.delete(note).json()
    assert sealed(removed, 2)["record"] == record("note", WHOLE, "=1+1, ask Sam.", 2)
    forged = client.put(note, json={**removed["record"], "text": "Changed."})
    assert (forged.status_code, forged.json()) == (
        422,
        error("restore-unsealed", "only a capture this server removed can be written back"),
    )
    back = client.put(note, json=removed["record"])
    assert (back.status_code, back.json()) == (200, removed)
    same = client.put(note, json=removed["record"])
    assert (same.status_code, same.json()) == (200, removed)  # there as it is: nothing changes
    assert client.patch(note, json={"text": "Ask Kim."}).status_code == 200
    there = client.put(note, json=removed["record"])
    assert (there.status_code, there.json()) == (
        409,
        error("capture-there", "capture 00000000000000a3 is there with other content"),
    )


# ---- the limits --------------------------------------------------------------------------------


def lost(n: int, kind: str = "mark", text: str = "") -> dict[str, Any]:
    return entry(f"{n:016x}", kind, LOST, text)


def test_a_document_holds_at_most_6000_captures(sleep: dict[str, Any]) -> None:
    shelf, key = sleep["shelf"], sleep["key"]
    before = shelf.captured(key, [lost(n) for n in range(6000)])
    full = add(sleep, "quote", 0)
    assert (full.status_code, full.json()) == (
        422,
        error("too-many-captures", "a document holds at most 6000 captures"),
    )
    assert sleep["file"].read_bytes() == before


def test_a_captures_file_holds_at_most_six_million_bytes(sleep: dict[str, Any]) -> None:
    """A file under the limit as the person's file is, which the next note would take past
    it in the layout sci2audio writes."""
    shelf, key = sleep["shelf"], sleep["key"]
    before = shelf.captured(key, [lost(n, "note", "x" * 4000) for n in range(1420)])
    assert len(before) < 6_000_000
    too_large = add(sleep, "note", 0, "y" * 4000)
    assert (too_large.status_code, too_large.json()) == (
        422,
        error("captures-too-large", "the captures file would be larger than 6000000 bytes"),
    )
    assert sleep["file"].read_bytes() == before


@pytest.mark.skipif(
    sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="a folder no one may write into: not on Windows, and root writes there",
)
def test_a_captures_file_that_cannot_be_written_is_503_and_stays(sleep: dict[str, Any]) -> None:
    work = sleep["file"].parent
    before = sleep["file"].read_bytes()
    work.chmod(0o555)
    try:
        got = add(sleep, "mark", 0)
        removed = sleep["client"].delete(f"{sleep['url']}/00000000000000a1")
    finally:
        work.chmod(0o755)
    unsaved = error("captures-not-saved", "the captures could not be saved: Permission denied")
    assert (got.status_code, got.json()) == (503, unsaved)
    assert (removed.status_code, removed.json()) == (503, unsaved)
    assert sleep["file"].read_bytes() == before
