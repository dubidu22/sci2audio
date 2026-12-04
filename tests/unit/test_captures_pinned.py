"""What the Listen page and the Captures page show of a document's captures today, pinned
before #1540 moves the placing of captures into one sentence map and one placing module
(#1541): every capture with its sentence and its state (found, not read, not found, no
audiobook), in today's order, and the rows of a document whose audiobook is gone, which
can still be removed and put back (#398).

Everything is read as a person meets it: the Listen page's data block and its words, the
Captures page's rows, and the API's answers. The captures file is a person's file, written
here with fixed ids and times and in a compact layout sci2audio never writes, so a rewrite
by any page or answer would show in its bytes. `test_captures_pinned_off.py` pins capturing
off, `test_captures_pinned_routes.py` the capture routes and `test_captures_pinned_exports.py`
the files.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest
from audio_fakes import FakeVoice
from pdf_maker import Rect, Text, make_pdf
from web_helpers import (
    FakeClock,
    events,
    make_config,
    offline,  # noqa: F401 - fixture
    program,
    upload,
    wait,
)

from sci2audio.web import create_app

pytestmark = pytest.mark.usefixtures("offline")


# ---- reading a page as a person does -------------------------------------------------------
# Kept here, not imported from the route and page tests, which #1540 may restructure.

VOID = {"area", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr"}


class Node:
    def __init__(self, tag: str, attrs: dict[str, str | None], parent: Node | None) -> None:
        self.tag, self.attrs, self.parent = tag, attrs, parent
        self.children: list[Node] = []
        self.words: list[str] = []

    @property
    def classes(self) -> list[str]:
        return (self.attrs.get("class") or "").split()

    @property
    def text(self) -> str:
        return " ".join(" ".join(self.words + [c.text for c in self.children]).split())

    @property
    def hidden(self) -> bool:
        """Hidden itself or inside something hidden."""
        node: Node | None = self
        while node is not None:
            if "hidden" in node.attrs:
                return True
            node = node.parent
        return False

    def all(self, cls: str = "", tag: str = "") -> list[Node]:
        found = []
        for child in self.children:
            if (not cls or cls in child.classes) and (not tag or child.tag == tag):
                found.append(child)
            found += child.all(cls, tag)
        return found

    def one(self, cls: str = "", tag: str = "") -> Node:
        (found,) = self.all(cls, tag)
        return found

    def by_id(self, wanted: str) -> Node | None:
        for node in [self, *self.all()]:
            if node.attrs.get("id") == wanted:
                return node
        return None


class Tree(HTMLParser):
    def __init__(self, html: str) -> None:
        super().__init__()
        self.root = Node("root", {}, None)
        self.at = self.root
        self.feed(html)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = Node(tag, dict(attrs), self.at)
        self.at.children.append(node)
        if tag not in VOID:
            self.at = node

    def handle_endtag(self, tag: str) -> None:
        node: Node | None = self.at
        while node is not None and node.tag != tag:
            node = node.parent
        if node is not None and node.parent is not None:
            self.at = node.parent

    def handle_data(self, data: str) -> None:
        self.at.words.append(data)


def player_data(page: str) -> dict[str, Any]:
    """The Listen page's data block, which player.js draws from."""
    found = re.search(
        r'<script id="player-data" type="application/json">(.*?)</script>', page, re.S
    )
    assert found is not None
    data: dict[str, Any] = json.loads(found[1])
    return data


LONG = (
    "The first long sentence of the methods runs on across several printed lines,",
    "naming every step we took with the samples in the cold room of the old lab;",
    "it then goes on to say how each sample was weighed, labelled and stored again,",
    "how the scales were checked against a known weight before and after each day,",
    "and how two of us read every label aloud to each other before it was written,",
    "so that no sample could be confused with another one later in the analysis.",
)


def sleep_pdf() -> bytes:
    """Two pages, a chapter each. The first sentence of Methods is longer than a chunk, so
    the audiobook reads it in two pieces (#480): chunks 3 and 4 are one sentence."""
    first: list[Text | Rect] = [
        Text("Introduction", 72, 80, size=14),
        Text("Sleep came late on the first night.", 72, 100, size=11),
    ]
    second: list[Text | Rect] = [Text("Methods", 72, 80, size=14)]
    second += [Text(line, 72, 100 + 14 * n, size=11) for n, line in enumerate(LONG)]
    second.append(Text("We measured reaction times twice.", 72, 220, size=11))
    return make_pdf(first, second)


# the sentences of sleep.pdf as the analysis prints them, block by block
INTRO = {"block": 0, "start": 0, "end": 12, "text": "Introduction"}
NIGHT = {"block": 1, "start": 0, "end": 35, "text": "Sleep came late on the first night."}
METHODS = {"block": 2, "start": 0, "end": 7, "text": "Methods"}
WHOLE = {"block": 3, "start": 0, "end": 463, "text": "\n".join(LONG)}
TWICE = {"block": 4, "start": 0, "end": 33, "text": "We measured reaction times twice."}
LOST = {"block": 0, "start": 0, "end": 12, "text": "Not in here."}  # no such sentence

CREATED = "2026-11-30T08:00:00Z"
CHANGED = "2026-11-30T09:30:00Z"

# sleep.pdf's captures in the order of its file, which is not reading order
SLEEP_CAPTURES = (
    ("00000000000000a1", "quote", TWICE, ""),
    ("00000000000000a2", "mark", WHOLE, ""),
    ("00000000000000a3", "note", WHOLE, "=1+1, ask Sam."),
    ("00000000000000a4", "mark", NIGHT, ""),
    ("00000000000000a5", "note", LOST, "Still mine."),
    ("00000000000000a6", "quote", NIGHT, ""),
)


def entry(capture_id: str, kind: str, anchor: dict[str, Any], text: str = "") -> dict[str, Any]:
    """A capture as `captures.json` holds it; a note's `changed` lies after its `created`."""
    changed = CHANGED if kind == "note" else CREATED
    return {
        "id": capture_id,
        "type": kind,
        "created": CREATED,
        "changed": changed,
        "anchor": dict(anchor),
        "text": text,
    }


def write_captures(work: Path, document: str, entries: list[dict[str, Any]]) -> bytes:
    """`captures.json` as a person's file: version 1, without line breaks, which sci2audio
    never writes. Its bytes."""
    data = {"format": "sci2audio-captures", "version": 1, "document": document, "captures": entries}
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    (work / "captures.json").write_bytes(raw)
    return raw


@dataclass
class Shelf:
    """A server with its folders in `root`, a fake voice and a clock the tests move. With
    `held`, the voice waits at the sentence holding that text until `release`: the chapters
    before it are playable while the job runs (the gated growing fixture, #724)."""

    root: Path
    held: str = ""
    opened: threading.Event = field(default_factory=threading.Event)

    def __post_init__(self) -> None:
        self.clock = FakeClock()
        self.config = make_config(self.root)
        voice = FakeVoice(on_speak=self._at_gate)
        self.app = create_app(
            self.config, voice=lambda models_dir: voice.source(), clock=self.clock
        )
        self.client = program(self.app, self.config)

    def _at_gate(self, text: str) -> None:
        if self.held and self.held in text:
            self.opened.wait(60)

    def release(self) -> None:
        self.opened.set()

    def opened_as(self, data: bytes, name: str) -> str:
        """A document opened through the API, nothing made of it yet."""
        return str(upload(self.client, data, name)["id"])

    def started(self, key: str) -> str:
        """An audio job of the document, started through the API: its id."""
        body = {"kind": "audio", "document": key, "settings": {}}
        job = self.client.post("/api/v1/jobs", json=body)
        assert job.status_code == 202, job.text
        return str(job.json()["id"])

    def made(self, data: bytes, name: str) -> str:
        """A document opened and made into an audiobook through the API, the job ended."""
        key = self.opened_as(data, name)
        done = json.loads(events(self.client, self.started(key))[-1][1])
        assert done["state"] == "done", done
        return key

    def prepared(self, key: str) -> None:
        """The document's script job (Prepare), the job ended: it writes about.json."""
        job = self.client.post("/api/v1/jobs", json={"kind": "script", "document": key})
        assert job.status_code == 202, job.text
        assert wait(self.client, job.json()["id"])["state"] == "done"

    def dated(self, key: str, when: float) -> None:
        """The document's source file dated `when`: the store lists the newest first."""
        for source in (self.work(key) / "source").iterdir():
            os.utime(source, (when, when))

    def sleep(self) -> str:
        """sleep.pdf with its audiobook and SLEEP_CAPTURES."""
        key = self.made(sleep_pdf(), "sleep.pdf")
        self.captured(key, [entry(*c) for c in SLEEP_CAPTURES])
        return key

    def captured(self, key: str, entries: list[dict[str, Any]]) -> bytes:
        return write_captures(self.work(key), key, entries)

    def work(self, key: str) -> Path:
        return self.config.work_root / key

    def remade(self, key: str, chapters: list[int]) -> None:
        """The audiobook made again of only `chapters`, the job ended."""
        body = {
            "kind": "audio",
            "document": key,
            "overwrite": True,
            "settings": {"chapters": chapters},
        }
        job = self.client.post("/api/v1/jobs", json=body)
        assert job.status_code == 202, job.text
        assert json.loads(events(self.client, job.json()["id"])[-1][1])["state"] == "done"

    def listen(self, key: str) -> str:
        answer = self.client.get(f"/documents/{key}/listen")
        assert answer.status_code == 200, answer.text
        return answer.text

    def captures_page(self, **query: str) -> Node:
        answer = self.client.get("/captures", params=query)
        assert answer.status_code == 200, answer.text
        return Tree(answer.text).root


def listen_shows(shelf: Shelf, key: str) -> dict[str, Any]:
    """What the Listen page shows of the captures: the data block's three fields player.js
    draws the rows and the dock from, the Captures tab's words, and the notice of capturing
    off (None without one)."""
    page = shelf.listen(key)
    data = player_data(page)
    tab = re.search(r'<button[^>]*id="tab-captures"[^>]*>(.*?)</button>', page, re.S)
    assert tab is not None
    notice = Tree(page).root.by_id("captures-broken")
    return {
        "captures": data["captures"],
        "captures_off": data["captures_off"],
        "captures_file": data["captures_file"],
        "tab": tab[1],
        "notice": None if notice is None else notice.text,
    }


def chapter_shows(shelf: Shelf, key: str, n: int) -> dict[str, Any]:
    """The captures fields of a chapter the Listen page fetches while its book grows (#724)."""
    answer = shelf.client.get(f"/documents/{key}/listen/chapters/{n}")
    assert answer.status_code == 200, answer.text
    data = answer.json()
    return {k: data[k] for k in ("captures", "captures_off", "captures_file")}


def group_shows(root: Node, key: str) -> dict[str, Any] | None:
    """One document's group on the Captures page as a person reads it (None: not listed):
    its heading, the count under it, the notice of capturing off, and each row with its
    words, its sentence, its note, where it plays or why it does not, and its buttons."""
    group = root.by_id(f"group-{key}")
    if group is None:
        return None
    notes = group.all("note")
    return {
        "hidden": group.hidden,
        "off": group.attrs.get("data-off"),
        "title": group.one(tag="h2").text,
        "count": group.one("gm").text,
        "notice": notes[0].text if notes else None,
        "rows": [
            {
                "id": row.attrs.get("data-capture"),
                "kind": row.attrs.get("data-kind"),
                "label": row.one("cp-kind").text,
                "where": (row.all("cp-at") or row.all("cp-state"))[0].text,
                "sentence": row.one("cp-text").text,
                "note": " ".join(n.text for n in row.all("cp-note")),
                "listen": [a.attrs.get("href") for a in row.all(tag="a")],
                "buttons": [[b.text, "hidden" in b.attrs] for b in row.all(tag="button")],
            }
            for row in group.all("capture-row")
        ],
    }


# ---- the pinned answers ----------------------------------------------------------------------

KEY = "<key>"  # the document's id in an address


def keyless(value: Any, key: str) -> Any:
    """`value` with the document's id written as KEY, so the pins hold for any id."""
    return json.loads(json.dumps(value, ensure_ascii=False).replace(key, KEY))


def shown(sentence: dict[str, Any]) -> str:
    """A sentence as a Captures page row shows it: quoted, its line breaks as spaces."""
    return f"“{' '.join(sentence['text'].split())}”"


def placed(
    capture_id: str, kind: str, anchor: dict[str, Any], text: str, chunk: int | None, state: str
) -> dict[str, Any]:
    """A capture in the Listen page's data block."""
    return {
        "id": capture_id,
        "type": kind,
        "sentence": anchor["text"],
        "text": text,
        "chunk": chunk,
        "state": state,
    }


def row(
    capture_id: str, kind: str, anchor: dict[str, Any], note: str, where: str, *, listen: bool
) -> dict[str, Any]:
    """A row of the Captures page in English."""
    label = {"mark": "Mark", "note": "Note", "quote": "Quote to cite"}[kind]
    return {
        "id": capture_id,
        "kind": kind,
        "label": label,
        "where": where,
        "sentence": shown(anchor),
        "note": note,
        "listen": [f"/documents/{KEY}/listen#capture-{capture_id}"] if listen else [],
        # a note's Edit (#1727) before Remove; Restore waits hidden (#704)
        "buttons": [*([["Edit note", False]] if kind == "note" else []), *BUTTONS],
    }


BUTTONS = [["Remove", False], ["Restore", True]]


NOT_READ = "Not read in this audiobook. The sentence and what you wrote are kept."
NOT_FOUND = "Not found in this audiobook. The sentence and what you wrote are kept."
NO_AUDIOBOOK = "This document has no audiobook now. The sentence and what you wrote are kept."


@pytest.fixture
def shelf(tmp_path: Path) -> Shelf:
    return Shelf(tmp_path)


def test_the_whole_audiobook_places_each_capture_at_its_sentence(shelf: Shelf) -> None:
    """Found by chunk, a sentence read in two pieces at its first (#480), the one not found
    last. The Listen page keeps the file's order on a sentence; the Captures page puts the
    dock's order there (note, quote, mark)."""
    key = shelf.sleep()
    before = (shelf.work(key) / "captures.json").read_bytes()
    whole = listen_shows(shelf, key)
    assert whole == {
        "captures": [
            placed("00000000000000a4", "mark", NIGHT, "", 1, "found"),
            placed("00000000000000a6", "quote", NIGHT, "", 1, "found"),
            placed("00000000000000a2", "mark", WHOLE, "", 3, "found"),
            placed("00000000000000a3", "note", WHOLE, "=1+1, ask Sam.", 3, "found"),
            placed("00000000000000a1", "quote", TWICE, "", 5, "found"),
            placed("00000000000000a5", "note", LOST, "Still mine.", None, "not-found"),
        ],
        "captures_off": "",
        "captures_file": "",
        "tab": "Captures (6)",
        "notice": None,
    }
    fields = {k: whole[k] for k in ("captures", "captures_off", "captures_file")}
    for n in (0, 1):  # the chapter route of a finished book places them the same way
        assert chapter_shows(shelf, key, n) == fields
    root = shelf.captures_page()
    assert keyless(group_shows(root, key), key) == {
        "hidden": False,
        "off": None,
        "title": "sleep.pdf",
        "count": "6 captures",
        "notice": None,
        "rows": [
            row("00000000000000a6", "quote", NIGHT, "", "Chapter 1 · 0:03", listen=True),
            row("00000000000000a4", "mark", NIGHT, "", "Chapter 1 · 0:03", listen=True),
            row(
                "00000000000000a3", "note", WHOLE, "=1+1, ask Sam.", "Chapter 2 · 0:06", listen=True
            ),
            row("00000000000000a2", "mark", WHOLE, "", "Chapter 2 · 0:06", listen=True),
            row("00000000000000a1", "quote", TWICE, "", "Chapter 2 · 0:07", listen=True),
            row("00000000000000a5", "note", LOST, "Still mine.", NOT_FOUND, listen=False),
        ],
    }
    summary = root.by_id("captures-summary")
    assert summary is not None
    assert summary.text == "6 captures from 1 document"
    assert (shelf.work(key) / "captures.json").read_bytes() == before


def test_an_audiobook_of_one_chapter_lists_the_others_as_not_read(shelf: Shelf) -> None:
    """Made again of Methods alone (#472): its chunks are numbered anew, the captures of
    Introduction are not read and follow those found, the one not found comes last."""
    key = shelf.sleep()
    before = (shelf.work(key) / "captures.json").read_bytes()
    shelf.remade(key, [1])
    assert listen_shows(shelf, key) == {
        "captures": [
            placed("00000000000000a2", "mark", WHOLE, "", 1, "found"),
            placed("00000000000000a3", "note", WHOLE, "=1+1, ask Sam.", 1, "found"),
            placed("00000000000000a1", "quote", TWICE, "", 3, "found"),
            placed("00000000000000a4", "mark", NIGHT, "", None, "not-read"),
            placed("00000000000000a6", "quote", NIGHT, "", None, "not-read"),
            placed("00000000000000a5", "note", LOST, "Still mine.", None, "not-found"),
        ],
        "captures_off": "",
        "captures_file": "",
        "tab": "Captures (6)",
        "notice": None,
    }
    group = keyless(group_shows(shelf.captures_page(), key), key)
    assert group["rows"] == [
        row("00000000000000a3", "note", WHOLE, "=1+1, ask Sam.", "Chapter 1 · 0:03", listen=True),
        row("00000000000000a2", "mark", WHOLE, "", "Chapter 1 · 0:03", listen=True),
        row("00000000000000a1", "quote", TWICE, "", "Chapter 1 · 0:04", listen=True),
        row("00000000000000a4", "mark", NIGHT, "", NOT_READ, listen=False),
        row("00000000000000a6", "quote", NIGHT, "", NOT_READ, listen=False),
        row("00000000000000a5", "note", LOST, "Still mine.", NOT_FOUND, listen=False),
    ]
    assert (shelf.work(key) / "captures.json").read_bytes() == before


def test_the_captures_page_in_german(shelf: Shelf) -> None:
    key = shelf.sleep()
    shelf.client.cookies.set("sci2audio-language", "de")
    group = group_shows(shelf.captures_page(), key)
    assert group is not None
    assert group["count"] == "6 Fundstücke"
    buttons = [["Entfernen", False], ["Wiederherstellen", True]]
    edited = [["Notiz bearbeiten", False], *buttons]  # #1727
    assert [(r["label"], r["where"], r["buttons"]) for r in group["rows"]] == [
        ("Zitat zum Belegen", "Kapitel 1 · 0:03", buttons),
        ("Marke", "Kapitel 1 · 0:03", buttons),
        ("Notiz", "Kapitel 2 · 0:06", edited),
        ("Marke", "Kapitel 2 · 0:06", buttons),
        ("Zitat zum Belegen", "Kapitel 2 · 0:07", buttons),
        (
            "Notiz",
            "In diesem Hörbuch nicht gefunden. "
            "Der Satz und was Sie geschrieben haben bleiben erhalten.",
            edited,
        ),
    ]
    assert listen_shows(shelf, key)["tab"] == "Fundstücke (6)"


# ---- a document whose audiobook is gone (#398) -------------------------------------------------


def held(
    capture_id: str, kind: str, anchor: dict[str, Any], text: str, at: int, seal: str
) -> dict[str, Any]:
    """A removal's answer for a document without an audiobook: the capture with state
    `no-audiobook`, and its whole record and place for Restore (#704)."""
    changed = CHANGED if kind == "note" else CREATED
    return {
        "id": capture_id,
        "type": kind,
        "created": CREATED,
        "changed": changed,
        "sentence": anchor["text"],
        "text": text,
        "chunk": None,
        "state": "no-audiobook",
        "page": None,
        "record": {
            "type": kind,
            "created": CREATED,
            "changed": changed,
            "anchor": dict(anchor),
            "text": text,
            "at": at,
            "seal": seal,
        },
    }


def test_without_an_audiobook_every_row_says_so_in_the_files_order(shelf: Shelf) -> None:
    key = shelf.sleep()
    (shelf.work(key) / "audio.json").unlink()  # the person removed the audiobook's record
    before = (shelf.work(key) / "captures.json").read_bytes()
    assert keyless(group_shows(shelf.captures_page(), key), key) == {
        "hidden": False,
        "off": None,
        "title": "sleep.pdf",
        "count": "6 captures",
        "notice": None,
        "rows": [
            row(capture_id, kind, anchor, text, NO_AUDIOBOOK, listen=False)
            for capture_id, kind, anchor, text in SLEEP_CAPTURES
        ],
    }
    shelf.client.cookies.set("sci2audio-language", "de")
    german = group_shows(shelf.captures_page(), key)
    assert german is not None
    assert {r["where"] for r in german["rows"]} == {
        "Dieses Dokument hat gerade kein Hörbuch. "
        "Der Satz und was Sie geschrieben haben bleiben erhalten."
    }
    assert (shelf.work(key) / "captures.json").read_bytes() == before


def test_without_an_audiobook_a_row_is_removed_and_put_back(shelf: Shelf) -> None:
    """#398, #704: a removal answers 200 with state `no-audiobook`, Undo 201 and Restore
    200 with the same answer, each in its place in the file. Adding a capture needs an
    audiobook: 404. A note's text changes without one, as the Captures page edits what it
    lists (#1727): 200 with state `no-audiobook`."""
    key = shelf.sleep()
    work, client = shelf.work(key), shelf.client
    (work / "audio.json").unlink()
    url = f"/api/v1/documents/{key}/captures"
    removed = client.delete(f"{url}/00000000000000a3")
    assert removed.status_code == 200
    seal = removed.json()["record"]["seal"]
    assert re.fullmatch("[0-9a-f]{64}", seal)
    assert removed.json() == held("00000000000000a3", "note", WHOLE, "=1+1, ask Sam.", 2, seal)
    assert ids_listed(shelf, key) == [
        "00000000000000a1",
        "00000000000000a2",
        "00000000000000a4",
        "00000000000000a5",
        "00000000000000a6",
    ]
    back = client.post(f"{url}/00000000000000a3/restore")
    assert (back.status_code, back.json()) == (201, removed.json())
    assert ids_listed(shelf, key) == [c[0] for c in SLEEP_CAPTURES]
    gone = client.delete(f"{url}/00000000000000a1")
    seal = gone.json()["record"]["seal"]
    assert (gone.status_code, gone.json()) == (
        200,
        held("00000000000000a1", "quote", TWICE, "", 0, seal),
    )
    shelf.clock.advance(10_000)  # long after the toast's Undo
    late = client.post(f"{url}/00000000000000a1/restore")
    assert (late.status_code, late.json()) == (
        410,
        {"error": "undo-expired", "message": "the capture can no longer be put back"},
    )
    put = client.put(f"{url}/00000000000000a1", json=gone.json()["record"])
    assert (put.status_code, put.json()) == (200, gone.json())
    file = json.loads((work / "captures.json").read_text(encoding="utf-8"))
    assert file["captures"] == [entry(*c) for c in SLEEP_CAPTURES]
    refused = {"error": "not-found", "message": "sleep.pdf has no audiobook"}
    add = client.post(url, json={"type": "mark", "chunk": 0, "audiobook": "0" * 16})
    assert (add.status_code, add.json()) == (404, refused)
    note = client.patch(f"{url}/00000000000000a3", json={"text": "x"})
    assert note.status_code == 200, note.text
    said = {k: note.json()[k] for k in ("id", "type", "text", "chunk", "state", "page")}
    assert said == {
        "id": "00000000000000a3",
        "type": "note",
        "text": "x",
        "chunk": None,
        "state": "no-audiobook",
        "page": None,
    }
    file = json.loads((work / "captures.json").read_text(encoding="utf-8"))
    assert [c["text"] for c in file["captures"] if c["id"] == "00000000000000a3"] == ["x"]


def ids_listed(shelf: Shelf, key: str) -> list[str]:
    group = group_shows(shelf.captures_page(), key)
    assert group is not None
    return [r["id"] for r in group["rows"]]


def test_an_unreadable_document_record_counts_as_no_audiobook(shelf: Shelf) -> None:
    """The captures' audiobook needs the document record too (#1540 keeps this): with it
    unreadable, the routes and the Captures page treat the document as having none."""
    key = shelf.sleep()
    (shelf.work(key) / "document.json").write_text("{broken", encoding="utf-8")
    url = f"/api/v1/documents/{key}/captures"
    add = shelf.client.post(url, json={"type": "mark", "chunk": 0, "audiobook": "0" * 16})
    assert (add.status_code, add.json()) == (
        404,
        {"error": "not-found", "message": "sleep.pdf has no audiobook"},
    )
    assert {r["where"] for r in group_shows(shelf.captures_page(), key)["rows"]} == {  # type: ignore[index]
        NO_AUDIOBOOK
    }
    removed = shelf.client.delete(f"{url}/00000000000000a1")
    seal = removed.json()["record"]["seal"]
    assert (removed.status_code, removed.json()) == (
        200,
        held("00000000000000a1", "quote", TWICE, "", 0, seal),
    )


# ---- while the audiobook grows (#724) ----------------------------------------------------------


def test_while_the_book_grows_the_chapter_not_made_yet_is_not_read(tmp_path: Path) -> None:
    """The job waits inside Methods, Introduction is playable: the captures of Methods are
    placed as not read in the book as it is now, on the page, in the chapter the page
    fetches, and on the Captures page. The job is let go and has ended before the test
    does."""
    shelf = Shelf(tmp_path, held=TWICE["text"])
    key = shelf.opened_as(sleep_pdf(), "sleep.pdf")
    before = shelf.captured(key, [entry(*c) for c in SLEEP_CAPTURES])
    job = shelf.started(key)
    try:
        deadline = time.monotonic() + 60
        while not playable(shelf, job):
            # clock-bound: the wait's way out after 60 s; the first chapter takes a second
            assert time.monotonic() < deadline, shelf.client.get(f"/api/v1/jobs/{job}").json()
            time.sleep(0.02)
        assert playable(shelf, job) == [0]
        shown = listen_shows(shelf, key)
        assert shown == {
            "captures": [
                placed("00000000000000a4", "mark", NIGHT, "", 1, "found"),
                placed("00000000000000a6", "quote", NIGHT, "", 1, "found"),
                # those not read in the file's order, not the document's
                placed("00000000000000a1", "quote", TWICE, "", None, "not-read"),
                placed("00000000000000a2", "mark", WHOLE, "", None, "not-read"),
                placed("00000000000000a3", "note", WHOLE, "=1+1, ask Sam.", None, "not-read"),
                placed("00000000000000a5", "note", LOST, "Still mine.", None, "not-found"),
            ],
            "captures_off": "",
            "captures_file": "",
            "tab": "Captures (6)",
            "notice": None,
        }
        fields = {k: shown[k] for k in ("captures", "captures_off", "captures_file")}
        assert chapter_shows(shelf, key, 0) == fields
        later = shelf.client.get(f"/documents/{key}/listen/chapters/1")
        assert (later.status_code, later.json()) == (
            404,
            {"error": "not-found", "message": "no such chapter yet"},
        )
        group = keyless(group_shows(shelf.captures_page(), key), key)
        assert group["rows"] == [
            row("00000000000000a6", "quote", NIGHT, "", "Chapter 1 · 0:03", listen=True),
            row("00000000000000a4", "mark", NIGHT, "", "Chapter 1 · 0:03", listen=True),
            row("00000000000000a1", "quote", TWICE, "", NOT_READ, listen=False),
            row("00000000000000a2", "mark", WHOLE, "", NOT_READ, listen=False),
            row("00000000000000a3", "note", WHOLE, "=1+1, ask Sam.", NOT_READ, listen=False),
            row("00000000000000a5", "note", LOST, "Still mine.", NOT_FOUND, listen=False),
        ]
    finally:
        shelf.release()
        assert wait(shelf.client, job)["state"] == "done"
    assert (shelf.work(key) / "captures.json").read_bytes() == before


def playable(shelf: Shelf, job: str) -> list[int]:
    """The chapters the running job has made playable, as its progress says."""
    progress = shelf.client.get(f"/api/v1/jobs/{job}").json().get("progress") or {}
    return list(progress.get("playable") or [])
