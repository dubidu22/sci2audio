"""Captures through the API and the Listen page (#397, ADR-008): N, Q and M at the page's
sentence, one of each type per sentence, a note's text, removal with Undo, the refusals
that leave `captures.json` as it is, and the Settings page's sounds switch."""

from __future__ import annotations

import errno
import hashlib
import html
import json
import re
from pathlib import Path
from typing import Any

import pytest
from audio_fakes import FakeVoice
from test_web_player import make, player_data, work_of
from web_helpers import (
    FakeClock,
    book_folder,
    browser,
    events,
    make_config,
    markers_text,
    offline,  # noqa: F401 - fixture
    program,
    voices_installed,  # noqa: F401 - fixture
    wait,
)

from sci2audio.app.captures import CAPTURES, MARKERS
from sci2audio.web import create_app
from sci2audio.web.captures import UNDO_SECONDS

pytestmark = pytest.mark.usefixtures("offline")


def page_data(client: Any, doc: str) -> dict[str, Any]:
    return player_data(client.get(f"/documents/{doc}/listen").text)


def sentences(data: dict[str, Any]) -> list[int]:
    return [n for n, chunk in enumerate(data["chunks"]) if chunk[3]]


def capture(
    client: Any, doc: str, kind: str, chunk: int, stamp: str, text: str = "", status: int = 201
) -> Any:
    body = {"type": kind, "chunk": chunk, "audiobook": stamp, "text": text}
    answer = client.post(f"/api/v1/documents/{doc}/captures", json=body)
    assert answer.status_code == status, answer.text
    return answer.json()


def file_of(work: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((work / CAPTURES).read_text(encoding="utf-8"))
    return data


@pytest.fixture
def listening(tmp_path: Path) -> dict[str, Any]:
    """An audiobook with a mark and a note on its second sentence and a quote on its third."""
    clock = FakeClock()
    voice = FakeVoice()
    config = make_config(tmp_path)
    app = create_app(config, voice=lambda models_dir: voice.source(), clock=clock)
    client = program(app, config)
    doc = make(client)["doc"]["id"]
    data = page_data(client, doc)
    first, second = sentences(data)[1:3]
    mark = capture(client, doc, "mark", first, data["audiobook"])
    note = capture(client, doc, "note", first, data["audiobook"], "Ask Sam.")
    quote = capture(client, doc, "quote", second, data["audiobook"])
    work = work_of(config, doc)
    return {
        "app": app,
        "client": client,
        "config": config,
        "doc": doc,
        "data": data,
        "chunks": (first, second),
        "ids": {"mark": mark["id"], "note": note["id"], "quote": quote["id"]},
        "work": work,
        "clock": clock,
        "bytes": (work / CAPTURES).read_bytes(),
    }


def test_captures_are_kept_and_shown_on_the_page_by_their_sentence(
    listening: dict[str, Any],
) -> None:
    client, doc, ids = listening["client"], listening["doc"], listening["ids"]
    first, second = listening["chunks"]
    data = page_data(client, doc)
    assert data["captures_off"] == ""
    assert [(c["id"], c["type"], c["chunk"], c["state"], c["text"]) for c in data["captures"]] == [
        (ids["mark"], "mark", first, "found", ""),  # the page puts them in the dock's order
        (ids["note"], "note", first, "found", "Ask Sam."),
        (ids["quote"], "quote", second, "found", ""),
    ]
    saved = file_of(listening["work"])
    assert [c["type"] for c in saved["captures"]] == ["mark", "note", "quote"]
    assert saved["captures"][0]["anchor"]["text"] == data["captures"][0]["sentence"]
    assert not (listening["work"] / MARKERS).exists()
    page = client.get(f"/documents/{doc}/listen").text
    assert "Captures (3)" in page
    # the dock's four keys in the design's order (#1691)
    keys = (("note", "N"), ("quote", "Q"), ("card", "C"), ("mark", "M"))
    for kind, letter in keys:
        assert f'id="capture-{kind}" data-kind="{kind}"' in page
        assert f'aria-keyshortcuts="{letter}"' in page
    places = [page.index(f'id="capture-{kind}" data-kind="{kind}"') for kind, _ in keys]
    assert places == sorted(places)
    # a card is pressed for nothing: like N, C opens a box
    card = page[places[2] : page.index("</button>", places[2])]
    assert "aria-pressed" not in card


def test_one_capture_of_each_type_per_sentence(listening: dict[str, Any]) -> None:
    client, doc, data = listening["client"], listening["doc"], listening["data"]
    first = listening["chunks"][0]
    same = capture(client, doc, "mark", first, data["audiobook"], status=200)
    assert same["id"] == listening["ids"]["mark"]
    # a second note is refused, never answered with the first one: its text would be lost
    # while the page said it was saved (ADR-008 2.2 B)
    note = capture(client, doc, "note", first, data["audiobook"], "Other.", status=409)
    assert note["error"] == "note-exists"
    assert (listening["work"] / CAPTURES).read_bytes() == listening["bytes"]


def test_wrong_requests_are_refused_and_the_file_kept(listening: dict[str, Any]) -> None:
    client, doc, data = listening["client"], listening["doc"], listening["data"]
    url = f"/api/v1/documents/{doc}/captures"
    stamp = data["audiobook"]
    other = client.post(url, json={"type": "mark", "chunk": 1, "audiobook": "0" * 16})
    assert (other.status_code, other.json()["error"]) == (409, "other-audiobook")
    beyond = client.post(
        url, json={"type": "mark", "chunk": len(data["chunks"]), "audiobook": stamp}
    )
    assert (beyond.status_code, beyond.json()["error"]) == (422, "no-such-sentence")
    chunk = sentences(data)[3]
    for body in (
        {"type": "card", "chunk": chunk, "audiobook": stamp},  # a card holds its back (#1691)
        {"type": "card", "chunk": chunk, "audiobook": stamp, "text": " \n "},
        {"type": "card", "chunk": chunk, "audiobook": stamp, "text": "x" * 4001},
        {"type": "mark", "chunk": chunk, "audiobook": stamp, "text": "x"},
        {"type": "note", "chunk": chunk, "audiobook": stamp},
        {"type": "note", "chunk": chunk, "audiobook": stamp, "text": "a\x00b"},
        {"type": "note", "chunk": chunk, "audiobook": stamp, "text": "x" * 4001},
    ):
        assert client.post(url, json=body).status_code == 422, body
    assert (listening["work"] / CAPTURES).read_bytes() == listening["bytes"]


@pytest.mark.parametrize(
    ("case", "end"),
    [
        ("an empty span", lambda span: span["start_char"]),
        ("past the block's end", lambda _: 10_000),
    ],
    ids=["empty", "outside"],
)
def test_a_chunk_whose_span_is_empty_or_outside_the_document_is_no_sentence(
    listening: dict[str, Any], case: str, end: Any
) -> None:
    """The route refuses it itself (422), never through the file's read-back guard (503),
    and the file is unchanged (from the v1.3 marker route's test, #887)."""
    client, doc, config = listening["client"], listening["doc"], listening["config"]
    [path] = book_folder(config.output_folder).glob("*.readalong.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    chunk = sentences(listening["data"])[0]  # a sentence without a capture
    assert chunk not in listening["chunks"]
    span = data["chunks"][chunk]
    span["end_char"] = end(span)
    path.write_text(json.dumps(data), encoding="utf-8")
    body = {
        "type": "mark",
        "chunk": chunk,
        "audiobook": hashlib.sha256(path.read_bytes()).hexdigest()[:16],
    }
    answer = client.post(f"/api/v1/documents/{doc}/captures", json=body)
    assert (answer.status_code, answer.json()["error"]) == (422, "no-such-sentence"), case
    assert (listening["work"] / CAPTURES).read_bytes() == listening["bytes"]


def test_a_card_is_captured_with_its_back_one_per_sentence_and_its_back_changes(
    listening: dict[str, Any],
) -> None:
    """C at a sentence (#1691): the card's back is the person's text, its front the
    sentence as printed; a second card on the sentence is refused, never answered with the
    first, so the back typed is never lost; its back changes as a note's text does."""
    client, doc, data = listening["client"], listening["doc"], listening["data"]
    first = listening["chunks"][0]
    url = f"/api/v1/documents/{doc}/captures"
    card = capture(client, doc, "card", first, data["audiobook"], "Who is Sam?")
    assert (card["type"], card["text"], card["state"]) == ("card", "Who is Sam?", "found")
    saved = file_of(listening["work"])
    assert saved["version"] == 2  # a file that holds a card (#1690)
    [stored] = [c for c in saved["captures"] if c["type"] == "card"]
    assert stored["anchor"]["text"] == card["sentence"]
    before = (listening["work"] / CAPTURES).read_bytes()
    again = capture(client, doc, "card", first, data["audiobook"], "Other.", status=409)
    assert again["error"] == "card-exists"
    assert (listening["work"] / CAPTURES).read_bytes() == before
    changed = client.patch(f"{url}/{card['id']}", json={"text": "Who is Kim?"})
    assert (changed.status_code, changed.json()["text"]) == (200, "Who is Kim?")
    assert changed.json()["sentence"] == card["sentence"]  # the front is never changed
    for body in ({"text": ""}, {"text": "  "}, {"text": "x" * 4001}):
        assert client.patch(f"{url}/{card['id']}", json=body).status_code == 422, body
    page = page_data(client, doc)
    assert [c["type"] for c in page["captures"] if c["chunk"] == first] == ["mark", "note", "card"]


def test_a_notes_text_changes_and_a_mark_takes_none(listening: dict[str, Any]) -> None:
    client, doc, ids = listening["client"], listening["doc"], listening["ids"]
    url = f"/api/v1/documents/{doc}/captures"
    changed = client.patch(f"{url}/{ids['note']}", json={"text": "Ask Kim."})
    assert (changed.status_code, changed.json()["text"]) == (200, "Ask Kim.")
    mark = client.patch(f"{url}/{ids['mark']}", json={"text": "x"})
    assert (mark.status_code, mark.json()["error"]) == (422, "invalid")
    for body in ({"text": ""}, {"text": "x" * 4001}, {"text": "a\x00b"}):
        assert client.patch(f"{url}/{ids['note']}", json=body).status_code == 422
    missing = client.patch(f"{url}/{'f' * 16}", json={"text": "x"})
    assert (missing.status_code, missing.json()["error"]) == (404, "not-found")


def test_remove_and_undo_within_ten_minutes_then_never(listening: dict[str, Any]) -> None:
    client, doc, clock = listening["client"], listening["doc"], listening["clock"]
    quote = listening["ids"]["quote"]
    url = f"/api/v1/documents/{doc}/captures/{quote}"
    removed = client.delete(url)
    assert (removed.status_code, removed.json()["type"]) == (200, "quote")
    assert quote not in (listening["work"] / CAPTURES).read_text(encoding="utf-8")
    clock.advance(UNDO_SECONDS - 1)
    back = client.post(f"{url}/restore")
    assert (back.status_code, back.json()) == (201, removed.json())
    assert (listening["work"] / CAPTURES).read_bytes() == listening["bytes"]
    client.delete(url)
    clock.advance(UNDO_SECONDS + 1)
    late = client.post(f"{url}/restore")
    assert (late.status_code, late.json()["error"]) == (410, "undo-expired")


def test_undo_after_the_sentence_got_that_type_again_is_refused(
    listening: dict[str, Any],
) -> None:
    client, doc, data = listening["client"], listening["doc"], listening["data"]
    mark = listening["ids"]["mark"]
    client.delete(f"/api/v1/documents/{doc}/captures/{mark}")
    capture(client, doc, "mark", listening["chunks"][0], data["audiobook"])
    clash = client.post(f"/api/v1/documents/{doc}/captures/{mark}/restore")
    assert (clash.status_code, clash.json()["error"]) == (409, "captured-again")


def test_a_broken_captures_file_is_named_on_the_page_and_never_written(
    listening: dict[str, Any],
) -> None:
    client, doc, data, work = (listening[k] for k in ("client", "doc", "data", "work"))
    (work / CAPTURES).write_text("{broken", encoding="utf-8")
    shown = page_data(client, doc)
    assert (shown["captures"], shown["captures_off"]) == ([], "unreadable")
    assert shown["captures_file"] == str(work / CAPTURES)
    page = client.get(f"/documents/{doc}/listen").text
    assert 'id="captures-broken"' in page
    refused = client.post(
        f"/api/v1/documents/{doc}/captures",
        json={"type": "quote", "chunk": listening["chunks"][0], "audiobook": data["audiobook"]},
    )
    assert (refused.status_code, refused.json()["error"]) == (409, "captures-unreadable")
    assert (work / CAPTURES).read_text(encoding="utf-8") == "{broken"


def test_markers_not_carried_over_turn_capturing_off_and_stay(tmp_path: Path) -> None:
    """ADR-008 2.1 item 5: no captures.json is written beside a markers.json the carry-over
    (#475) has not read."""
    voice = FakeVoice()
    config = make_config(tmp_path)
    client = program(create_app(config, voice=lambda models_dir: voice.source()), config)
    doc = make(client)["doc"]["id"]
    work = work_of(config, doc)
    (work / MARKERS).write_text('{"a person\'s": "markers"}', encoding="utf-8")
    data = page_data(client, doc)
    assert (data["captures"], data["captures_off"]) == ([], "markers")
    refused = client.post(
        f"/api/v1/documents/{doc}/captures",
        json={"type": "mark", "chunk": sentences(data)[0], "audiobook": data["audiobook"]},
    )
    assert (refused.status_code, refused.json()["error"]) == (409, "markers-not-carried")
    assert not (work / CAPTURES).exists()


@pytest.mark.parametrize(
    ("language", "words"),
    [
        ("en", "Your markers from an earlier version could not be carried over"),
        ("de", "Ihre Markierungen aus einer früheren Version ließen sich nicht übernehmen"),
    ],
)
def test_a_refused_carry_over_names_markers_json_on_the_page(
    tmp_path: Path, language: str, words: str
) -> None:
    """#911: the notice of a carry-over refused (`capture.markers`) names markers.json by
    its path (`captures_file`), never captures.json, in English and German."""
    voice = FakeVoice()
    config = make_config(tmp_path)
    client = program(create_app(config, voice=lambda models_dir: voice.source()), config)
    client.cookies.set("sci2audio-language", language)
    doc = make(client)["doc"]["id"]
    work = work_of(config, doc)
    (work / MARKERS).write_text('{"a person\'s": "markers"}', encoding="utf-8")
    data = page_data(client, doc)
    assert (data["captures_off"], data["captures_file"]) == ("markers", str(work / MARKERS))
    page = client.get(f"/documents/{doc}/listen").text
    note = re.search(r'<p class="note" id="captures-broken">(.*?)</p>', page, re.S)
    assert note is not None
    said = html.unescape(note[1])
    assert words in said
    assert said.endswith(str(work / MARKERS))
    assert CAPTURES not in said
    assert not (work / CAPTURES).exists()


def full_disk_while_carrying_over(monkeypatch: pytest.MonkeyPatch) -> None:
    """The carry-over's write of captures.json meets a full disk (#910)."""
    from sci2audio.app import files

    def full(partial: Path, content: str | bytes) -> None:
        partial.write_bytes(b"")
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(files, "_write_partial", full)


@pytest.mark.parametrize(
    ("language", "words"),
    [
        ("en", "could not be saved as captures"),
        ("de", "ließen sich nicht als Fundstücke speichern"),
    ],
)
def test_a_carry_over_that_cannot_be_written_is_named_as_such(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, language: str, words: str
) -> None:
    """#910: a full disk during the carry-over is not an unreadable captures.json; the page
    names markers.json, which is left as it was, and no captures.json is there."""
    voice = FakeVoice()
    config = make_config(tmp_path)
    client = program(create_app(config, voice=lambda models_dir: voice.source()), config)
    client.cookies.set("sci2audio-language", language)
    doc = make(client)["doc"]["id"]
    work = work_of(config, doc)
    raw = markers_text(doc, []).encode("utf-8")
    (work / MARKERS).write_bytes(raw)
    full_disk_while_carrying_over(monkeypatch)
    data = page_data(client, doc)
    assert (data["captures"], data["captures_off"]) == ([], "unsaved")
    assert data["captures_file"] == str(work / MARKERS)
    page = client.get(f"/documents/{doc}/listen").text
    note = re.search(r'<p class="note" id="captures-broken">(.*?)</p>', page, re.S)
    assert note is not None
    assert words in html.unescape(note[1])
    assert str(work / MARKERS) in html.unescape(note[1])
    assert "captures.json" not in note[1]
    refused = client.post(
        f"/api/v1/documents/{doc}/captures",
        json={"type": "mark", "chunk": sentences(data)[0], "audiobook": data["audiobook"]},
    )
    assert (refused.status_code, refused.json()["error"]) == (503, "captures-not-saved")
    assert (work / MARKERS).read_bytes() == raw
    assert not (work / CAPTURES).exists()
    assert not [p for p in work.iterdir() if p.name.endswith(".partial")]


def test_a_capture_on_text_the_new_audiobook_does_not_read_is_kept_and_listed(
    listening: dict[str, Any],
) -> None:
    """Only the chosen chapters are read (#472): a capture in another one is listed as not
    read, never dropped (ADR-008 2.1 item 3)."""
    client, doc, ids = listening["client"], listening["doc"], listening["ids"]
    assert len(listening["data"]["chapters"]) >= 2
    body = {"kind": "audio", "document": doc, "overwrite": True, "settings": {"chapters": [1]}}
    job = client.post("/api/v1/jobs", json=body)
    assert json.loads(events(client, job.json()["id"])[-1][1])["state"] == "done"
    shown = page_data(client, doc)
    assert [(c["id"], c["state"]) for c in shown["captures"]] == [
        (ids["quote"], "found"),  # the second chapter's heading
        (ids["mark"], "not-read"),
        (ids["note"], "not-read"),
    ]
    assert (listening["work"] / CAPTURES).read_bytes() == listening["bytes"]


def test_the_capture_routes_need_the_token_and_the_origin(listening: dict[str, Any]) -> None:
    from fastapi.testclient import TestClient
    from web_helpers import ORIGIN

    app, config, doc = listening["app"], listening["config"], listening["doc"]
    url = f"/api/v1/documents/{doc}/captures"
    body = {"type": "quote", "chunk": listening["chunks"][0], "audiobook": "0" * 16}
    assert TestClient(app, base_url=ORIGIN).post(url, json=body).status_code == 401
    foreign = browser(app, config).post(url, json=body, headers={"Origin": "http://evil.test"})
    assert foreign.status_code == 403
    assert (listening["work"] / CAPTURES).read_bytes() == listening["bytes"]


def test_the_sounds_switch_is_on_until_switched_off(listening: dict[str, Any]) -> None:
    client, doc = listening["client"], listening["doc"]
    assert 'data-sounds="on"' in client.get(f"/documents/{doc}/listen").text
    settings = client.get("/settings").text
    assert 'id="settings-sounds" name="sounds" value="on"' in settings
    assert "checked" in settings.split('id="settings-sounds"')[1].split(">")[0]
    off = client.get("/appearance", params={"sounds": "off", "back": "/settings"})
    assert off.status_code == 200  # followed back to Settings
    assert client.cookies.get("sci2audio-sounds") == "off"
    assert 'data-sounds="on"' not in client.get(f"/documents/{doc}/listen").text
    client.get("/appearance", params={"sounds": "loud", "back": "/settings"})
    assert client.cookies.get("sci2audio-sounds") == "off"  # anything else is not kept


# ---- Restore from the Captures page (#704) -----------------------------------------------------


def test_a_removal_answers_the_whole_capture_and_its_place_for_restore(
    listening: dict[str, Any],
) -> None:
    client, doc, work = listening["client"], listening["doc"], listening["work"]
    note = listening["ids"]["note"]
    stored = next(c for c in file_of(work)["captures"] if c["id"] == note)
    removed = client.delete(f"/api/v1/documents/{doc}/captures/{note}").json()
    record = removed["record"]
    assert record["at"] == 1
    assert {k: v for k, v in record.items() if k not in ("at", "seal")} == {
        k: v for k, v in stored.items() if k != "id"
    }
    assert "Ask Sam." not in (work / CAPTURES).read_text(encoding="utf-8")


def test_restore_writes_it_back_identical_long_after_undo_but_never_after_a_restart(
    listening: dict[str, Any],
) -> None:
    client, doc, clock = listening["client"], listening["doc"], listening["clock"]
    work, config = listening["work"], listening["config"]
    url = f"/api/v1/documents/{doc}/captures"
    for kind in ("note", "mark"):
        removed = client.delete(f"{url}/{listening['ids'][kind]}").json()
        clock.advance(UNDO_SECONDS * 3)  # the toast's Undo is long gone
        late = client.post(f"{url}/{removed['id']}/restore")
        assert late.json()["error"] == "undo-expired"
        back = client.put(f"{url}/{removed['id']}", json=removed["record"])
        assert (back.status_code, back.json()) == (200, removed)
        assert (work / CAPTURES).read_bytes() == listening["bytes"]
    removed = client.delete(f"{url}/{listening['ids']['quote']}").json()
    without = (work / CAPTURES).read_bytes()
    again = program(create_app(config, clock=FakeClock()), config)  # a new server run
    late = again.put(f"{url}/{removed['id']}", json=removed["record"])
    assert (late.status_code, late.json()["error"]) == (422, "restore-unsealed")  # its own key
    assert (work / CAPTURES).read_bytes() == without
    back = client.put(f"{url}/{removed['id']}", json=removed["record"])
    assert back.status_code == 200, back.text
    twice = client.put(f"{url}/{removed['id']}", json=removed["record"])
    assert twice.status_code == 200  # there as it is: nothing changes
    assert (work / CAPTURES).read_bytes() == listening["bytes"]


def test_restore_writes_only_a_sealed_record_this_run_removed(listening: dict[str, Any]) -> None:
    """The page holds the record, so the server seals it: a record a page made up, one
    changed in any field, one for another id or document, or one without its seal is
    refused, and the file is left as it is (#704)."""
    client, doc, work = listening["client"], listening["doc"], listening["work"]
    url = f"/api/v1/documents/{doc}/captures"
    removed = client.delete(f"{url}/{listening['ids']['note']}").json()
    record = removed["record"]
    assert len(record["seal"]) == 64
    flipped = "1" if record["seal"][-1] == "0" else "0"  # always another seal, never the same
    without = (work / CAPTURES).read_bytes()
    forged = {
        "type": "note",
        "created": "yesterday",
        "changed": "yesterday",
        "anchor": {"block": 999999, "start": 0, "end": 5, "text": "Never said."},
        "text": "Invented.",
        "at": 0,
    }
    refused = [
        ("e" * 16, forged),  # a capture never removed
        ("e" * 16, {**forged, "seal": "0" * 64}),
        (removed["id"], {k: v for k, v in record.items() if k != "seal"}),
        (removed["id"], {**record, "text": "Changed."}),
        (removed["id"], {**record, "created": "yesterday"}),
        (removed["id"], {**record, "at": 2}),
        (removed["id"], {**record, "anchor": {**record["anchor"], "block": 999999}}),
        (removed["id"], {**record, "seal": record["seal"][:-1] + flipped}),
        (listening["ids"]["mark"], record),  # another id
    ]
    for capture_id, body in refused:
        answer = client.put(f"{url}/{capture_id}", json=body)
        assert (answer.status_code, answer.json()["error"]) == (422, "restore-unsealed"), body
    assert (work / CAPTURES).read_bytes() == without
    other = make(client, name="other.pdf")["doc"]["id"]
    elsewhere = client.put(f"/api/v1/documents/{other}/captures/{removed['id']}", json=record)
    assert elsewhere.json()["error"] == "restore-unsealed"  # sealed for its own document
    huge = {**record, "anchor": {**record["anchor"], "text": "x" * 3_000_000}}
    too_big = client.put(f"{url}/{removed['id']}", json=huge)
    assert too_big.status_code in (413, 422)
    assert too_big.json()["error"] in ("too-large", "invalid"), too_big.text
    assert client.put(f"{url}/{removed['id']}", json=record).status_code == 200
    assert (work / CAPTURES).read_bytes() == listening["bytes"]


def test_restore_refuses_what_the_file_cannot_hold_and_a_sentence_captured_again(
    listening: dict[str, Any],
) -> None:
    client, doc, data = listening["client"], listening["doc"], listening["data"]
    work = listening["work"]
    url = f"/api/v1/documents/{doc}/captures"
    removed = client.delete(f"{url}/{listening['ids']['mark']}").json()
    without = (work / CAPTURES).read_bytes()
    record = removed["record"]
    for wrong in (
        {**record, "type": "card"},
        {**record, "text": "x"},  # a mark holds no text
        {**record, "anchor": {**record["anchor"], "start": 9, "end": 2}},
        {**record, "anchor": {**record["anchor"], "text": ""}},
        {**record, "created": "x" * 41},
        {**record, "at": -1},
        {**record, "extra": 1},
    ):
        answer = client.put(f"{url}/{removed['id']}", json=wrong)
        assert answer.status_code == 422, (wrong, answer.text)
    assert client.put(f"{url}/not-an-id", json=record).status_code == 422
    assert (work / CAPTURES).read_bytes() == without
    capture(client, doc, "mark", listening["chunks"][0], data["audiobook"])
    clash = client.put(f"{url}/{removed['id']}", json=record)
    assert (clash.status_code, clash.json()["error"]) == (409, "captured-again")


def test_a_restore_that_cannot_be_written_says_so_and_leaves_the_file(
    listening: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    from sci2audio.app import captures as app_captures

    client, doc, work = listening["client"], listening["doc"], listening["work"]
    url = f"/api/v1/documents/{doc}/captures"
    removed = client.delete(f"{url}/{listening['ids']['quote']}").json()
    without = (work / CAPTURES).read_bytes()

    def full(texts: Any, *, overwrite: bool) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    with monkeypatch.context() as patched:
        patched.setattr(app_captures, "write_texts", full)
        failed = client.put(f"{url}/{removed['id']}", json=removed["record"])
    assert (failed.status_code, failed.json()["error"]) == (503, "captures-not-saved")
    assert (work / CAPTURES).read_bytes() == without
    back = client.put(f"{url}/{removed['id']}", json=removed["record"])
    assert back.status_code == 200
    assert (work / CAPTURES).read_bytes() == listening["bytes"]


def test_restore_needs_the_token_and_the_origin(listening: dict[str, Any]) -> None:
    from fastapi.testclient import TestClient
    from web_helpers import ORIGIN

    app, config, doc = listening["app"], listening["config"], listening["doc"]
    client = listening["client"]
    url = f"/api/v1/documents/{doc}/captures/{listening['ids']['quote']}"
    record = client.delete(url).json()["record"]
    without = (listening["work"] / CAPTURES).read_bytes()
    assert TestClient(app, base_url=ORIGIN).put(url, json=record).status_code == 401
    foreign = browser(app, config).put(url, json=record, headers={"Origin": "http://evil.test"})
    assert foreign.status_code == 403
    assert browser(app, config).put(url, json=record).status_code == 403  # a cookie alone
    assert (listening["work"] / CAPTURES).read_bytes() == without


def test_a_capture_from_a_page_left_open_across_a_remake_by_another_version_is_refused(
    tmp_path: Path,
) -> None:
    """#2348: a book made by 1.4.0, a Listen page drawn for it, the book made again with
    the same settings by the running version: a capture from that page is one for another
    audiobook, refused, and `captures.json` keeps its bytes (#2344 decisions 7, 8)."""
    from test_web_position import OLD_VERSION, made_by, remade

    from sci2audio import __version__

    voice = FakeVoice()
    config = make_config(tmp_path)
    client = program(create_app(config, voice=lambda models_dir: voice.source()), config)
    doc = made_by(client, OLD_VERSION)["doc"]["id"]
    data = page_data(client, doc)  # the page left open
    first, second = sentences(data)[1:3]
    capture(client, doc, "mark", first, data["audiobook"])
    work = work_of(config, doc)
    before = (work / CAPTURES).read_bytes()
    remade(client, doc, __version__)
    assert page_data(client, doc)["audiobook"] != data["audiobook"]
    late = capture(client, doc, "quote", second, data["audiobook"], status=409)
    assert late["error"] == "other-audiobook"
    assert (work / CAPTURES).read_bytes() == before


@pytest.mark.usefixtures("voices_installed")
def test_a_page_of_the_book_a_regenerate_replaced_captures_nothing(tmp_path: Path) -> None:
    """#2350: once a Regenerate has written the first file of the new book, a capture from a
    page drawn for the old book is refused, also after the run was stopped, and
    `captures.json` stays as it is; the partly new book takes captures. Before that file,
    while the old book still plays, a capture is kept (#2466)."""
    from test_web_regenerate import METHODS, older_and_heard

    shelf = older_and_heard(tmp_path)
    old, captures = shelf.stamp(), shelf.captured()
    shelf.stopped(METHODS, regenerate=True)
    late = capture(shelf.client, shelf.doc, "quote", 1, old, status=409)
    assert late["error"] == "other-audiobook"
    assert shelf.captures() == captures
    capture(shelf.client, shelf.doc, "quote", 1, shelf.stamp())


def regenerating(tmp_path: Path) -> tuple[Any, str, str, dict[str, Any]]:
    """A book an older version made, a Regenerate of it held before it writes its first file,
    and its Listen page drawn before the Regenerate began: the shelf, the job, the old
    book's stamp and that page's data."""
    from test_web_regenerate import FIRST, older_and_heard

    shelf = older_and_heard(tmp_path)
    shelf.captured()
    data = page_data(shelf.client, shelf.doc)
    shelf.held = FIRST
    job = shelf.start(regenerate=True)
    assert shelf.reached.wait(60)
    assert (shelf.work / "audio.json").exists()  # the old book is whole yet
    return shelf, job, data["audiobook"], data


@pytest.mark.usefixtures("voices_installed")
def test_a_capture_while_a_regenerate_makes_its_first_chapter_is_kept_in_the_new_book(
    tmp_path: Path,
) -> None:
    """#2466: the old book plays until the new one's first chapter is written, and a capture
    from its page is kept: it is anchored to the text, so the new book places it again like
    every capture made before the Regenerate. A second one on that sentence is the first."""
    from test_web_regenerate import METHODS

    shelf, job, old, _ = regenerating(tmp_path)
    read = shelf.book().sentences
    assert read is not None
    blocks = read.document.blocks
    chunk = next(
        n
        for n, c in enumerate(read.readalong.chunks)
        if blocks[c.span.block].text[c.span.start : c.span.end] == METHODS
    )
    made = capture(shelf.client, shelf.doc, "note", chunk, old, text="Mine.")
    assert (made["state"], made["sentence"], made["text"]) == ("found", METHODS, "Mine.")
    again = capture(shelf.client, shelf.doc, "mark", chunk, old)
    assert again["sentence"] == METHODS
    there = capture(shelf.client, shelf.doc, "mark", chunk, old, status=200)
    assert there["id"] == again["id"]
    shelf.gate.set()
    done = wait(shelf.client, job)
    assert done["state"] == "done", done["error"]
    now = page_data(shelf.client, shelf.doc)
    assert now["audiobook"] != old
    kept = {c["id"]: c for c in now["captures"]}
    for each in (made, again):
        placed = kept[each["id"]]
        assert (placed["state"], placed["sentence"]) == ("found", METHODS)
        assert now["chunks"][placed["chunk"]][3]  # a sentence of the new book's text


@pytest.mark.usefixtures("voices_installed")
def test_a_capture_after_the_regenerate_began_to_replace_the_book_is_refused_so(
    tmp_path: Path,
) -> None:
    """#2466: the laid-out document the old book's sentences are read from is no longer the
    one the Regenerate found when it began: what was read may be half old, half new, so the
    capture is refused, with the reason, and `captures.json` keeps its bytes."""
    import os

    shelf, job, old, _ = regenerating(tmp_path)
    before = shelf.captures()
    laid_out = shelf.work / "document.json"
    written = laid_out.with_name("document.json.new")
    written.write_bytes(laid_out.read_bytes())
    os.replace(written, laid_out)  # as the job's first write puts its own in place
    late = capture(shelf.client, shelf.doc, "quote", 1, old, status=409)
    assert late["error"] == "regenerating"
    assert shelf.captures() == before
    shelf.gate.set()
    assert wait(shelf.client, job)["state"] == "done"
