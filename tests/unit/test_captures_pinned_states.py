"""What the capture routes, the Captures page, the captures' Markdown and the whole-book
file routes answer in each situation an audiobook can be in, pinned before #1546 moves the
captures onto the audiobook object and #1538 removes the old lookup and its caches.

The situations are those of `test_audiobook_told.py`, built with `audiobook_builder`: a
whole book, one growing while its job runs and once it is stopped, one of a single chapter,
none, a chapter's MP3 or every file deleted, a broken record, a record of another version,
the folder moved, the read-along file deleted, unreadable or not UTF-8, `audio.json` not
UTF-8, no chapter record (a book made before #723), an unreadable document record, and a
command-line audiobook. In each, a person's captures file is written with fixed ids and
times, and every route is asked in one fixed order: the Captures page, a new capture and
the toggle of one there, a page drawn for another audiobook, a note's text, a removal with
its Undo, a removal written back, the Markdown of the captures, each audiobook file (whole
and from a range) and the whole book as one M4B. What the routes leave in the captures file
is pinned too. A new capture's id and times are made when it is set, and a seal with this
server run's key, so those are pinned by their form.
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from audiobook_builder import (
    TITLES,
    Bench,
    book_text,
    break_record,
    command_line,
    end_job,
    finished,
    growing,
    made_from,
    move_folder,
    real_job,
    remove_every_file,
    remove_one_mp3,
)
from test_captures_pinned import Tree, group_shows, player_data
from web_helpers import offline as offline
from web_helpers import wait

from sci2audio.web import captures as captures_module

pytestmark = pytest.mark.usefixtures("offline")

CREATED = "2026-11-30T08:00:00Z"
CHANGED = "2026-11-30T09:30:00Z"
ALPHA = {"block": 1, "start": 0, "end": 30, "text": "The chapter Alpha starts here."}
BETA_END = {"block": 3, "start": 30, "end": 48, "text": "It ends with Beta."}
GAMMA = {"block": 5, "start": 0, "end": 30, "text": "The chapter Gamma starts here."}
LOST = {"block": 1, "start": 0, "end": 30, "text": "Not in here."}  # no such sentence

# the book's captures in the order of its file, which is not reading order
CAPTURES = (
    ("00000000000000b3", "quote", GAMMA, ""),
    ("00000000000000b1", "mark", ALPHA, ""),
    ("00000000000000b4", "note", LOST, "Still mine."),
    ("00000000000000b2", "note", BETA_END, "Ask Sam."),
)
NAMES = (  # the files of the book's audiobook
    "paper - 01 Alpha.mp3",
    "paper - 02 Beta.mp3",
    "paper - 03 Gamma.mp3",
    "paper.readalong.json",
)
TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
NEW = "<new id>"
KEY = "<key>"


def _captured(work: Path, document: str) -> None:
    """`captures.json` as a person's file: compact, which sci2audio never writes."""
    entries = [
        {
            "id": capture_id,
            "type": kind,
            "created": CREATED,
            "changed": CHANGED if kind == "note" else CREATED,
            "anchor": dict(anchor),
            "text": text,
        }
        for capture_id, kind, anchor, text in CAPTURES
    ]
    data = {"format": "sci2audio-captures", "version": 1, "document": document, "captures": entries}
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    (work / "captures.json").write_bytes(raw)


def _said(sent: Any, key: str) -> tuple[Any, ...]:
    """An answer as pinned: a refusal by its status, kind and message; a capture by its
    status, id (a new one's by its form), where it is placed, its page and, for a removal,
    its place in the file (the seal, made with this server run's key, by its form); the
    whole book by its status, file name, whether it is partial and whether a job builds it.
    The document's key in a message is written as KEY."""
    body = sent.json()
    if sent.status_code >= 400:
        return (sent.status_code, body["error"], body["message"].replace(key, KEY))
    if "state" in body:
        capture_id = body["id"]
        if not capture_id.startswith("00000000000000b"):
            assert re.fullmatch("[0-9a-f]{16}", capture_id), body
            assert TIME.fullmatch(body["created"]), body
            assert body["changed"] == body["created"], body
            capture_id = NEW
        said = (sent.status_code, capture_id, body["chunk"], body["state"], body["page"])
        record = body.get("record")
        if record is None:
            return said
        assert re.fullmatch("[0-9a-f]{64}", record["seal"]), record
        return (*said, record["at"])
    if "partial" in body:
        return (sent.status_code, body["name"], body["partial"], body["job"] is not None)
    return (sent.status_code, body["count"], body["text"])


class _Asker:
    """The server's client: a failure in the server is answered as 500 with the error it
    raised. A route that fails does so before it writes."""

    def __init__(self, bench: Bench, key: str) -> None:
        self.client = bench.client
        self.key = key

    def __call__(self, method: str, url: str, **kwargs: Any) -> tuple[Any, tuple[Any, ...]]:
        try:
            sent = self.client.request(method, url, **kwargs)
        except Exception as error:  # which one is what is pinned
            return None, (500, type(error).__name__)
        return sent, (sent.status_code,) if method == "GET" else _said(sent, self.key)

    def files(self, key: str, name: str) -> tuple[Any, ...]:
        """A file of the audiobook, whole and from a range (the player seeks)."""
        url = f"/api/v1/documents/{key}/audiobook/{name}"
        return (*self("GET", url)[1], *self("GET", url, headers={"Range": "bytes=0-9"})[1])


def _page(sent: Any, key: str) -> Any:
    """The document's group on the Captures page: hidden, capturing off, its count and
    notice, and each row's id, where it plays or why not, and whether it links to Listen."""
    group = group_shows(Tree(sent.text).root, key)
    if group is None:
        return None
    rows = tuple((r["id"], r["where"], bool(r["listen"])) for r in group["rows"])
    return (group["hidden"], group["off"], group["count"], group["notice"], rows)


def told(bench: Bench, key: str, work: Path) -> dict[str, Any]:
    """Every answer in its fixed order, with what the captures file holds after them."""
    ask = _Asker(bench, key)
    url = f"/api/v1/documents/{key}/captures"
    found: dict[str, Any] = {}
    page, found["page"] = ask("GET", "/captures")
    if page is not None:
        found["page"] = _page(page, key)
    listen, found["listen"] = ask("GET", f"/documents/{key}/listen")
    stamp = "0" * 16
    if listen is not None and 'id="player-data"' in listen.text:
        stamp = player_data(listen.text)["audiobook"]
        found["listen"] = "plays"
    for name, kind in (("add", "quote"), ("toggle", "mark")):
        found[name] = ask("POST", url, json={"type": kind, "chunk": 1, "audiobook": stamp})[1]
    found["other"] = ask("POST", url, json={"type": "mark", "chunk": 1, "audiobook": "f" * 16})[1]
    found["note"] = ask("PATCH", f"{url}/00000000000000b2", json={"text": "Ask Sam again."})[1]
    found["remove"] = ask("DELETE", f"{url}/00000000000000b3")[1]
    found["undo"] = ask("POST", f"{url}/00000000000000b3/restore")[1]
    removed, found["removed"] = ask("DELETE", f"{url}/00000000000000b4")
    if removed is not None and removed.status_code == 200:
        found["put"] = ask("PUT", f"{url}/00000000000000b4", json=removed.json()["record"])[1]
    markdown = bench.client.get(f"/api/v1/captures/markdown?document={key}")
    found["markdown"] = (markdown.status_code, markdown.json().get("text"))
    found["files"] = tuple(ask.files(key, name) for name in NAMES)
    book = f"/api/v1/documents/{key}/book"
    built, found["book"] = ask("POST", book, json={"kind": "m4b"})
    if built is not None and built.status_code == 202:
        assert wait(bench.client, built.json()["job"]["id"])["state"] == "done"
        again, found["book again"] = ask("POST", book, json={"kind": "m4b"})
        found["book file"] = ask.files(key, again.json()["name"])
    kept = json.loads((work / "captures.json").read_text(encoding="utf-8"))["captures"]
    found["kept"] = tuple(
        (c["id"] if c["id"].startswith("00000000000000b") else NEW, c["text"]) for c in kept
    )
    return found


# ---- the situations ----------------------------------------------------------------------------


def _undecodable(path: Path) -> None:
    path.write_bytes(b"\xff" + path.read_bytes())


def _readalong(bench: Bench, key: str) -> Path:
    return next(bench.built(key).folder.glob("*.readalong.json"))


def _one_chapter(bench: Bench, key: str) -> None:
    body = {"kind": "audio", "document": key, "settings": {"chapters": [0]}}
    answer = bench.client.post("/api/v1/jobs", json=body)
    assert answer.status_code == 202, answer.text
    assert wait(bench.client, answer.json()["id"])["state"] == "done"


def _no_chapter_record(bench: Bench, key: str) -> None:
    finished(bench, key)
    (bench.document(key).folder / "chapters.json").unlink()


def _unreadable_readalong(bench: Bench, key: str) -> None:
    finished(bench, key)
    _readalong(bench, key).chmod(0)


SITUATIONS: dict[str, Callable[[Bench, str], object]] = {
    "whole": finished,
    "growing-stopped": lambda bench, key: growing(bench, key, 1),
    "one-chapter": _one_chapter,
    "none": lambda bench, key: None,
    "one-mp3-gone": lambda bench, key: remove_one_mp3(finished(bench, key)),
    "every-file-gone": lambda bench, key: remove_every_file(finished(bench, key)),
    "broken-record": lambda bench, key: break_record(finished(bench, key)),
    "other-version": lambda bench, key: made_from(bench, key, book_text(extra="More.")),
    "folder-moved": lambda bench, key: move_folder(finished(bench, key)),
    "readalong-gone": lambda bench, key: (finished(bench, key), _readalong(bench, key).unlink()),
    "readalong-unreadable": _unreadable_readalong,
    "readalong-not-utf8": lambda bench, key: (
        finished(bench, key),
        _undecodable(_readalong(bench, key)),
    ),
    "record-not-utf8": lambda bench, key: _undecodable(finished(bench, key).work / "audio.json"),
    "no-chapter-record": _no_chapter_record,
    "document-unreadable": lambda bench, key: (
        finished(bench, key).work / "document.json"
    ).write_text("{broken", encoding="utf-8"),
}

NO_PERMISSIONS = sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0)


# ---- the answers, as they are today -------------------------------------------------------------

NOT_READ = "Not read in this audiobook. The sentence and what you wrote are kept."
NOT_FOUND = "Not found in this audiobook. The sentence and what you wrote are kept."
NO_AUDIOBOOK = "This document has no audiobook now. The sentence and what you wrote are kept."
OTHER = (409, "other-audiobook", "the audiobook was made again since this page")
NOT_HERE = (404, "not-found", "paper.md has no audiobook")
FAILS = (500, "UnicodeDecodeError")
SERVED, GONE = (200, 206), (404, 404)
EVERY = (SERVED, SERVED, SERVED, SERVED)
FIRST = (SERVED, GONE, GONE, SERVED)  # the first chapter's MP3 and the read-along file
TWO = (SERVED, GONE, SERVED, SERVED)  # all but the second chapter's MP3 (#1296)
BUILT = {"book": (202, None, False, True), "book again": (200, "paper.m4b", False, False)}
BUILT_FILE = {**BUILT, "book file": SERVED}


def _md(title: str, *sections: tuple[str, str, str]) -> tuple[int, str]:
    """The captures' Markdown: a heading per capture, its sentence quoted, a note's text."""
    parts = [f"# {title}\n"]
    for heading, sentence, text in sections:
        parts.append(f"## {heading}\n\n> {sentence}\n" + (f"\n{text}\n" if text else ""))
    return (200, "\n".join(parts))


A, B, G, L = ALPHA["text"], BETA_END["text"], GAMMA["text"], LOST["text"]
# placed in the document: reading order, those not found last
READ_AFTER = _md(
    "paper",
    ("Quote", A, ""),
    ("Mark", A, ""),
    ("Note", B, "Ask Sam again."),
    ("Quote", G, ""),
    ("Note", L, "Still mine."),
)
READ_UNCHANGED = _md(
    "paper", ("Mark", A, ""), ("Note", B, "Ask Sam."), ("Quote", G, ""), ("Note", L, "Still mine.")
)
# a note's text changes without an audiobook too (#1727)
READ_NOTED = _md(
    "paper",
    ("Mark", A, ""),
    ("Note", B, "Ask Sam again."),
    ("Quote", G, ""),
    ("Note", L, "Still mine."),
)
# no document to place them in: the file's order
FILES_ORDER = _md(
    "paper",
    ("Quote", G, ""),
    ("Mark", A, ""),
    ("Note", L, "Still mine."),
    ("Note", B, "Ask Sam again."),
)

PAGE_WHOLE = (
    False,
    None,
    "4 captures",
    None,
    (
        ("00000000000000b1", "Chapter 1 · 0:03", True),
        ("00000000000000b2", "Chapter 2 · 0:06", True),
        ("00000000000000b3", "Chapter 3 · 0:09", True),
        ("00000000000000b4", NOT_FOUND, False),
    ),
)
PAGE_FIRST = (
    False,
    None,
    "4 captures",
    None,
    (
        ("00000000000000b1", "Chapter 1 · 0:03", True),
        ("00000000000000b3", NOT_READ, False),
        ("00000000000000b2", NOT_READ, False),
        ("00000000000000b4", NOT_FOUND, False),
    ),
)
# #1296: Alpha and Gamma play, Gamma as the second chapter of what plays; Beta is not read
PAGE_TWO = (
    False,
    None,
    "4 captures",
    None,
    (
        ("00000000000000b1", "Chapter 1 · 0:03", True),
        ("00000000000000b3", "Chapter 2 · 0:06", True),
        ("00000000000000b2", NOT_READ, False),
        ("00000000000000b4", NOT_FOUND, False),
    ),
)
PAGE_NONE = (
    False,
    None,
    "4 captures",
    None,
    tuple((c[0], NO_AUDIOBOOK, False) for c in CAPTURES),
)
KEPT_AFTER = (
    ("00000000000000b3", ""),
    ("00000000000000b1", ""),
    ("00000000000000b4", "Still mine."),
    ("00000000000000b2", "Ask Sam again."),
    (NEW, ""),
)
KEPT_UNCHANGED = tuple((c[0], c[3]) for c in CAPTURES)
KEPT_NOTED = tuple(
    (i, "Ask Sam again." if i == "00000000000000b2" else t) for i, t in KEPT_UNCHANGED
)


def _plays(page: Any, note: int | None, gamma: int | None, **more: Any) -> dict[str, Any]:
    """The answers where an audiobook plays: Alpha's sentence is chunk 1; Beta's last
    sentence and Gamma's first are at `note` and `gamma`, or not read (None)."""
    beta = "found" if note is not None else "not-read"
    state = "found" if gamma is not None else "not-read"
    return {
        "page": page,
        "listen": "plays",
        "add": (201, NEW, 1, "found", None),
        "toggle": (200, "00000000000000b1", 1, "found", None),
        "other": OTHER,
        "note": (200, "00000000000000b2", note, beta, None),
        "remove": (200, "00000000000000b3", gamma, state, None, 0),
        "undo": (201, "00000000000000b3", gamma, state, None, 0),
        "removed": (200, "00000000000000b4", None, "not-found", None, 2),
        "put": (200, "00000000000000b4", None, "not-found", None, 2),
        "markdown": READ_AFTER,
        **more,
        "kept": KEPT_AFTER,
    }


def _plays_nothing(**more: Any) -> dict[str, Any]:
    """The answers where nothing plays: no capture is added; each is removed and put back
    as having no audiobook (#398), and a note's text changes as having none (#1727)."""
    return {
        "page": PAGE_NONE,
        "listen": (200,),
        "add": NOT_HERE,
        "toggle": NOT_HERE,
        "other": NOT_HERE,
        "note": (200, "00000000000000b2", None, "no-audiobook", None),
        "remove": (200, "00000000000000b3", None, "no-audiobook", None, 0),
        "undo": (201, "00000000000000b3", None, "no-audiobook", None, 0),
        "removed": (200, "00000000000000b4", None, "no-audiobook", None, 2),
        "put": (200, "00000000000000b4", None, "no-audiobook", None, 2),
        "markdown": READ_NOTED,
        "files": (GONE, GONE, GONE, GONE),
        "book": (404, "not-found", "paper.md has no audiobook yet"),
        **more,
        "kept": KEPT_NOTED,
    }


def _fails() -> dict[str, Any]:
    """A file that is not UTF-8 fails every route that finds the audiobook (#1579)."""
    return {
        "page": FAILS,
        "listen": FAILS,
        **dict.fromkeys(("add", "toggle", "other", "note", "remove", "undo", "removed"), FAILS),
        "markdown": READ_UNCHANGED,
        "files": ((*FAILS, *FAILS),) * 4,
        "book": FAILS,
        "kept": KEPT_UNCHANGED,
    }


PINNED: dict[str, dict[str, Any]] = {
    "whole": _plays(PAGE_WHOLE, 5, 7, files=EVERY, **BUILT_FILE),
    "growing-stopped": _plays(
        PAGE_FIRST,
        None,
        None,
        files=FIRST,
        book=(409, "missing-chapters", "these chapters are not made yet: Beta, Gamma"),
    ),
    "growing-running": _plays(
        PAGE_FIRST,
        None,
        None,
        files=FIRST,
        book=(409, "busy", "a job is running; wait until it has finished"),
    ),
    "one-chapter": _plays(PAGE_FIRST, None, None, files=FIRST, **BUILT_FILE),
    "none": _plays_nothing(markdown=FILES_ORDER),
    # #1296: the chapters left play; the gone one is not made, so no whole book holds it
    "one-mp3-gone": _plays(
        PAGE_TWO,
        None,
        4,
        files=TWO,
        book=(409, "missing-chapters", "these chapters are not made yet: Beta"),
    ),
    "every-file-gone": _plays_nothing(),
    "broken-record": _plays_nothing(),
    "other-version": _plays_nothing(),
    "folder-moved": _plays_nothing(),
    "readalong-gone": _plays_nothing(),
    "readalong-unreadable": _plays_nothing(),
    "readalong-not-utf8": _fails(),
    "record-not-utf8": _fails(),
    # a book made before #723: its stamp is the read-along file's hash
    "no-chapter-record": _plays(
        PAGE_WHOLE,
        5,
        7,
        files=EVERY,
        book=(
            409,
            "not-buildable",
            "this audiobook was made by an earlier version of sci2audio; make it again to "
            "download it as one file",
        ),
    ),
    # the files play; the captures need the document record too
    "document-unreadable": _plays_nothing(markdown=FILES_ORDER, files=EVERY, **BUILT_FILE),
    "command-line": _plays(
        PAGE_WHOLE,
        5,
        7,
        markdown=(200, READ_AFTER[1].replace("# paper\n", "# paper.md\n", 1)),
        files=EVERY,
        book=(404, "not-found", f"no document {KEY}; open the file again"),
    ),
}


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(tmp_path)


@pytest.mark.parametrize("situation", list(SITUATIONS))
def test_each_route_answers_as_today(bench: Bench, situation: str) -> None:
    if situation == "readalong-unreadable" and NO_PERMISSIONS:
        pytest.skip("a file the owner can't read needs permissions as on macOS and Linux")
    key = bench.open()
    SITUATIONS[situation](bench, key)
    work = bench.document(key).folder
    _captured(work, key)
    assert told(bench, key, work) == PINNED[situation]


@pytest.fixture
def held(bench: Bench) -> Iterator[str]:
    """The book opened and its real audio job held in its second chapter, the first
    playable; the job is let go and has ended before the test does."""
    key = bench.open()
    client = bench.client
    job = real_job(bench, key, hold_in=TITLES[1])
    try:
        yield key
    finally:
        end_job(bench, job, client)


def test_while_the_book_grows_each_route_answers_as_today(bench: Bench, held: str) -> None:
    work = bench.document(held).folder
    _captured(work, held)
    assert told(bench, held, work) == PINNED["growing-running"]


def test_a_command_line_audiobook_answers_as_today(tmp_path: Path) -> None:
    job, _, _ = command_line(tmp_path)
    bench = Bench(tmp_path / "server", outside=(job,))
    _captured(job.work, job.document)
    assert told(bench, job.id, job.work) == PINNED["command-line"]


# ---- what a request finds remembered from an earlier one -----------------------------------------
# The situations above are made before the first request, so nothing is remembered yet. Here
# a book made before #723 (no chapter record: its stamp is the read-along file's hash) is
# asked first, its read-along file settled so that it is remembered by its version, and
# then the file changes in a way its version does not show.

SETTLED = 10 * 2_000_000_000  # ns: well past the window in which a file is read afresh


def _asked_once(bench: Bench, key: str) -> tuple[str, Path, int]:
    """The book whole, its chapter record gone, its read-along file settled, and asked once
    by the Listen page and by a capture route: the stamp the page was drawn for, the
    read-along file and the time it is dated."""
    book = finished(bench, key)
    (book.work / "chapters.json").unlink()
    readalong = next(book.folder.glob("*.readalong.json"))
    when = os.stat(readalong).st_mtime_ns - SETTLED
    os.utime(readalong, ns=(when, when))
    _captured(book.work, key)
    stamp = player_data(bench.client.get(f"/documents/{key}/listen").text)["audiobook"]
    url = f"/api/v1/documents/{key}/captures"
    toggle = bench.client.post(url, json={"type": "mark", "chunk": 1, "audiobook": stamp})
    assert toggle.status_code == 200, toggle.text
    return stamp, readalong, when


def _unreadable_after(readalong: Path, when: int) -> None:
    readalong.chmod(0)


def _rewritten_in_place(readalong: Path, when: int) -> None:
    """The same file (inode), size and time, other bytes: its version does not tell."""
    raw = bytearray(readalong.read_bytes())
    at = raw.rindex(b" ") if b" " in raw else len(raw) - 1
    raw[at : at + 1] = b"\t" if raw[at : at + 1] == b" " else b" "
    with readalong.open("r+b") as stream:
        stream.write(bytes(raw))
    os.utime(readalong, ns=(when, when))


CHANGES: dict[str, Callable[[Path, int], None]] = {
    "unreadable": _unreadable_after,
    "rewritten-in-place": _rewritten_in_place,
}
# the capture routes hash the read-along file afresh for the stamp of a book without a
# chapter record: one that can't be read is no audiobook, one with other bytes another
REMEMBERED = {
    "unreadable": {
        "add": NOT_HERE,
        "toggle": NOT_HERE,
        "note": (200, "00000000000000b2", None, "no-audiobook", None),  # #1727
        "remove": (200, "00000000000000b3", None, "no-audiobook", None, 0),
        "kept": KEPT_NOTED[1:],  # the quote removed, the note changed
    },
    "rewritten-in-place": {
        "add": OTHER,
        "toggle": OTHER,
        "note": (200, "00000000000000b2", 5, "found", None),
        "remove": (200, "00000000000000b3", 7, "found", None, 0),
        "kept": (  # the quote removed, the note changed
            ("00000000000000b1", ""),
            ("00000000000000b4", "Still mine."),
            ("00000000000000b2", "Ask Sam again."),
        ),
    },
}


@pytest.mark.parametrize("change", list(CHANGES))
def test_a_read_along_file_changed_after_it_was_remembered(bench: Bench, change: str) -> None:
    if change == "unreadable" and NO_PERMISSIONS:
        pytest.skip("a file the owner can't read needs permissions as on macOS and Linux")
    key = bench.open()
    stamp, readalong, when = _asked_once(bench, key)
    CHANGES[change](readalong, when)
    try:
        ask = _Asker(bench, key)
        url = f"/api/v1/documents/{key}/captures"
        found = {
            "add": ask("POST", url, json={"type": "quote", "chunk": 1, "audiobook": stamp})[1],
            "toggle": ask("POST", url, json={"type": "mark", "chunk": 1, "audiobook": stamp})[1],
            "note": ask("PATCH", f"{url}/00000000000000b2", json={"text": "Ask Sam again."})[1],
            "remove": ask("DELETE", f"{url}/00000000000000b3")[1],
        }
        work = bench.document(key).folder
        kept = json.loads((work / "captures.json").read_text(encoding="utf-8"))["captures"]
        found["kept"] = tuple((c["id"], c["text"]) for c in kept)
    finally:
        readalong.chmod(0o644)
    assert found == REMEMBERED[change]


def test_a_put_back_is_judged_in_the_document_record_as_it_reads_in_the_lock(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The book plays, but its document record can't be read when the request starts, so
    the captures have no audiobook to be placed in; by the time the store checks a put-back
    it can be read again, and the put-back is judged in it: another mark of the same
    sentence, kept at a place only the document resolves, refuses it."""
    key = bench.open()
    work = finished(bench, key).work
    good = (work / "document.json").read_bytes()
    _captured(work, key)
    url = f"/api/v1/documents/{key}/captures/00000000000000b1"
    removed = bench.client.delete(url)
    assert removed.status_code == 200, removed.text
    again = {
        "id": "00000000000000f1",
        "type": "mark",
        "created": CREATED,
        "changed": CREATED,
        "anchor": {**ALPHA, "block": 3},  # moved: only the document finds its sentence
        "text": "",
    }
    data = {"format": "sci2audio-captures", "version": 1, "document": key, "captures": [again]}
    before = json.dumps(data, separators=(",", ":")).encode("utf-8")
    (work / "captures.json").write_bytes(before)
    (work / "document.json").write_bytes(b"{broken")
    change = captures_module.CaptureBook.change

    def readable_again(self: Any, *args: Any) -> Any:
        (work / "document.json").write_bytes(good)
        return change(self, *args)

    monkeypatch.setattr(captures_module.CaptureBook, "change", readable_again)
    put = bench.client.put(url, json=removed.json()["record"])
    assert (put.status_code, put.json()["error"]) == (409, "captured-again")
    assert (work / "captures.json").read_bytes() == before
