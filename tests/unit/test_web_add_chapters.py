"""Generating the remaining chapters later (#726, LW-04) through the web: every chapter of
the book listed with its state on the project page, the Listen page and the API, "Generate"
and "Generate the remaining chapters" starting an audio job in the same project, other
settings ending the job before any speech with both choices offered (D-909), the book's
stamp kept as chapters are added, and a listening position kept by its chapter (D-909).
With the fake voice and the real ffmpeg on a few seconds of audio (D-118)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from audio_fakes import FakeVoice
from test_web_library import rail_of, row_of
from test_web_listen_growing import GATE_TEXT, TITLES, three_chapters
from test_web_player import player_data, server, work_of
from test_web_position import Waiting
from web_helpers import (
    book_folder,
    offline,  # noqa: F401 - fixture
    upload,
    wait,
)

from sci2audio import __version__
from sci2audio.app.audiobook import Judgement, book_key, legacy_book_key
from sci2audio.app.playable import read_record
from sci2audio.web.player import POSITION

pytestmark = pytest.mark.usefixtures("offline")


class Gate:
    """The voice waits inside the Results chapter while `closed`."""

    def __init__(self) -> None:
        self.open = threading.Event()
        self.open.set()
        self.reached = threading.Event()

    def __call__(self, text: str) -> None:
        if GATE_TEXT in text and not self.open.is_set():
            self.reached.set()
            assert self.open.wait(60)


def project(tmp_path: Path, chapters: list[int], **settings: Any) -> tuple[Any, Any, str, Gate]:
    """A project whose analysis ran and whose audiobook holds the chapters given."""
    gate = Gate()
    client, config = server(tmp_path, FakeVoice(on_speak=gate))
    doc = upload(client, three_chapters())["id"]
    script = client.post("/api/v1/jobs", json={"kind": "script", "document": doc})
    assert wait(client, script.json()["id"])["state"] == "done"
    done = audio(client, doc, chapters, **settings)
    assert done["state"] == "done", done["error"]
    return client, config, doc, gate


def start(client: Any, doc: str, chapters: list[int], **body: Any) -> str:
    settings = {"chapters": chapters, **body.pop("settings", {})}
    answer = client.post(
        "/api/v1/jobs", json={"kind": "audio", "document": doc, "settings": settings, **body}
    )
    assert answer.status_code == 202, answer.text
    return str(answer.json()["id"])


def audio(client: Any, doc: str, chapters: list[int], **body: Any) -> dict[str, Any]:
    return wait(client, start(client, doc, chapters, **body))


def states(client: Any, doc: str) -> list[tuple[str, str | None]]:
    chapters = client.get(f"/api/v1/documents/{doc}/chapters").json()
    return [(c["title"], c["state"]) for c in chapters]


def files(folder: Path) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()}


def test_the_chapters_list_their_states(tmp_path: Path) -> None:
    client, _config, doc, _gate = project(tmp_path, [0])
    assert states(client, doc) == [
        ("Introduction", "generated"),
        ("Methods", "not-generated"),
        ("Results", "not-generated"),
    ]
    # the project page: each chapter's state, Generate for those not made, and the rest
    page = client.get(f"/documents/{doc}").text
    assert re.search(r'id="chapter-state-0"[^>]*>generated<', page)
    assert re.search(r'id="chapter-state-1"[^>]*>not generated<', page)
    assert page.count('class="sm generate"') == 2
    assert 'data-chapter="1"' in page
    assert 'data-chapter="2"' in page
    rest = re.search(r'<button[^>]*id="generate-rest"[^>]*>', page)
    assert rest is not None
    assert 'data-chapters="[1, 2]"' in rest[0]
    # the Listen page: the made chapter plays, the others are rows with their state
    listen = client.get(f"/documents/{doc}/listen").text
    assert listen.count('class="chapter-button"') == 1
    assert 'class="chapter-later" data-index="1"' in listen
    assert 'class="chapter-later" data-index="2"' in listen
    assert listen.count('chapter-state">not generated<') == 2
    assert listen.count('class="sm generate"') == 2
    assert 'id="generate-rest"' in listen


def test_a_deleted_chapter_mp3_reads_as_not_generated_and_the_others_as_generated(
    tmp_path: Path,
) -> None:
    """#770: a made chapter's MP3 deleted from the audiobook folder leaves the book
    unplayable as a whole, but each chapter's state is still read from the chapter record
    and the project's folder: that one is offered again, the others stay generated, and
    generating it makes only that chapter."""
    client, config, doc, _gate = project(tmp_path, [0, 1, 2])
    folder = book_folder(config.output_folder)
    (folder / "paper - 02 Methods.mp3").unlink()
    before = files(folder)
    assert states(client, doc) == [
        ("Introduction", "generated"),
        ("Methods", "not-generated"),
        ("Results", "generated"),
    ]
    page = client.get(f"/documents/{doc}").text
    assert re.search(r'id="chapter-state-1"[^>]*>not generated<', page)
    assert page.count('class="sm generate"') == 1
    assert re.search(r'<button type="button" class="sm generate" data-chapter="1"', page)
    rest = re.search(r'<button[^>]*id="generate-rest"[^>]*>', page)
    assert rest is not None
    assert 'data-chapters="[1]"' in rest[0]
    # what the Listen page shows for a book with a file gone is #1069's (next in this set)
    done = audio(client, doc, [1])
    assert done["state"] == "done", done["error"]
    after = files(folder)
    assert "paper - 02 Methods.mp3" in after
    for name in ("paper - 01 Introduction.mp3", "paper - 03 Results.mp3"):
        assert after[name] == before[name]  # not made again
    assert states(client, doc) == [(title, "generated") for title in TITLES]


@pytest.mark.parametrize("language", ["en", "de"])
def test_the_listen_page_offers_a_deleted_chapter_again_and_the_tab_leads_there(
    tmp_path: Path, language: str
) -> None:
    """#1244 (#770's Listen-page half): with one made chapter's MP3 deleted the Listen page
    offers Generate for that one and includes it in "Generate the remaining chapters"; the
    document page's Listen tab leads there instead of reading "No audio yet". #1296 changed
    the rest: the chapters left play with read-along, the deleted one is a row in its place
    with Generate, and no note says that chapters' files are gone (it said so, with no
    player, before)."""
    client, config, doc, _gate = project(tmp_path, [0, 1, 2])
    client.cookies.set("sci2audio-language", language)
    (book_folder(config.output_folder) / "paper - 02 Methods.mp3").unlink()
    listen = client.get(f"/documents/{doc}/listen").text
    assert 'id="listen-problem"' not in listen
    data = player_data(listen)
    assert [(c["title"], c["index"]) for c in data["chapters"]] == [
        ("Introduction", 0),
        ("Results", 2),
    ]
    assert data["chapters"][1]["start"] == pytest.approx(3.015, abs=0.002)  # no gap
    assert {chunk[2] for chunk in data["chunks"]} == {0, 1}
    assert listen.count('class="sm generate"') == 1
    assert re.search(r'<button type="button" class="sm generate" data-chapter="1"', listen)
    rest = re.search(r'<button[^>]*id="generate-rest"[^>]*>', listen)
    assert rest is not None
    assert 'data-chapters="[1]"' in rest[0]
    assert re.findall(r'class="chapter-later" data-index="(\d)"', listen) == ["1"]
    assert re.findall(r'class="chapter-button" data-chapter="(\d)"', listen) == ["0", "1"]
    head = client.get(f"/documents/{doc}").text.split('<header class="paper-head">')[1]
    head = head.split("</header>")[0]
    assert f'<a href="/documents/{doc}/listen" id="tab-listen">' in head
    assert 'class="tab-off"' not in head


@pytest.mark.parametrize(
    ("language", "partly", "not_started"),
    [
        ("en", "2 of 3 chapters ready", "Not started"),
        ("de", "2 von 3 Kapiteln bereit", "Nicht begonnen"),
    ],
)
def test_a_finished_book_with_a_chapter_file_deleted_reads_partly_in_the_library(
    tmp_path: Path, language: str, partly: str, not_started: str
) -> None:
    """#1304 (ruled by Colin): the library row shows the "partly" chip of a part-made book
    (#1066). #1296: the chapters left play, so the row and the rail's "Reading and recent"
    lead to the Listen page, the row with the length of what plays; the shelf item says
    how far it was heard, as a growing book's does (decided under #1296). Before, both led
    to the document page and the shelf said "2 of 3 chapters ready", since nothing played.
    #1834: the shelf item says that too, with the length of what plays, so the listener
    sees the book is partial before pressing play."""
    client, config, doc, _gate = project(tmp_path, [0, 1, 2])
    client.cookies.set("sci2audio-language", language)
    client.get(f"/documents/{doc}/listen")  # opened: on the shelf
    (book_folder(config.output_folder) / "paper - 02 Methods.mp3").unlink()
    page = client.get("/").text
    row = row_of(page, doc)
    assert '<span class="chip ready" data-state="partly">' in row
    assert partly in row
    assert f'<a class="title" href="/documents/{doc}/listen">' in row
    meta = re.search(r'<span class="meta">(.*?)</span>', row, re.S)
    assert meta is not None
    assert "1\N{NO-BREAK SPACE}min" in meta[1]  # what plays: two chapters of about 3 s
    shelf = rail_of(page)
    assert f'<a href="/documents/{doc}/listen" class="recent"' in shelf
    assert not_started in shelf
    assert partly in shelf
    item = shelf.split(f'<a href="/documents/{doc}/listen" class="recent"')[1].split("</a>")[0]
    assert '<span class="chip ready" data-state="partly">' in item
    assert "1\N{NO-BREAK SPACE}min" in item  # the length of what plays, as on the row


def _save(client: Any, doc: str, chapter: int, within: float) -> dict[str, Any]:
    """Save a position `within` seconds into the chapter at `chapter` of what plays, as
    the page saves it; the page's data."""
    data = player_data(client.get(f"/documents/{doc}/listen").text)
    shown = data["chapters"][chapter]
    body = {
        "chapter": chapter,
        "time": shown["start"] + within,
        "audiobook": data["audiobook"],
        "index": shown["index"],
        "within": within,
    }
    answer = client.post(f"/api/v1/documents/{doc}/position", json=body)
    assert answer.status_code == 204, answer.text
    return data


def test_a_position_on_the_book_with_a_chapter_gone_is_kept_once_it_is_made_again(
    tmp_path: Path,
) -> None:
    """#1296 decision 3: a position saved in Results on the book that plays without
    Methods is offered in Results, at the same time inside it, once Methods is made again;
    the stamp is the book's key throughout."""
    client, config, doc, _gate = project(tmp_path, [0, 1, 2])
    whole = player_data(client.get(f"/documents/{doc}/listen").text)["audiobook"]
    (book_folder(config.output_folder) / "paper - 02 Methods.mp3").unlink()
    within = 0.3
    data = _save(client, doc, 1, within)
    assert data["audiobook"] == whole
    assert resume_of(client.get(f"/documents/{doc}/listen").text) == (
        1,
        pytest.approx(data["chapters"][1]["start"] + within, abs=0.01),
    )
    assert audio(client, doc, [1])["state"] == "done"
    data = player_data(client.get(f"/documents/{doc}/listen").text)
    assert [c["title"] for c in data["chapters"]] == TITLES
    assert data["audiobook"] == whole
    chapter, at = resume_of(client.get(f"/documents/{doc}/listen").text)
    assert chapter == 2
    assert at == pytest.approx(data["chapters"][2]["start"] + within, abs=0.01)


def test_a_position_on_the_whole_book_is_kept_on_the_book_with_a_chapter_gone(
    tmp_path: Path,
) -> None:
    """#1296 decision 3, the other way: a position in Results on the whole book is offered
    in Results at the same time inside it once Methods' file is gone, in the library and on
    the shelf too; one in Methods is not offered, as that chapter does not play."""
    client, config, doc, _gate = project(tmp_path, [0, 1, 2])
    within = 0.3
    _save(client, doc, 2, within)
    folder = book_folder(config.output_folder)
    methods = folder / "paper - 02 Methods.mp3"
    kept = methods.read_bytes()
    methods.unlink()
    data = player_data(client.get(f"/documents/{doc}/listen").text)
    at = data["chapters"][1]["start"] + within
    assert resume_of(client.get(f"/documents/{doc}/listen").text) == (
        1,
        pytest.approx(at, abs=0.01),
    )
    listen = client.get(f"/documents/{doc}/listen").text
    length = re.search(r'id="timeline" min="0" max="([^"]*)"', listen)
    assert length is not None
    page = client.get("/").text
    assert f"{int(100 * at / float(length[1]))}\N{NO-BREAK SPACE}% listened" in row_of(page, doc)
    assert 'id="shelf-continue"' in rail_of(page)
    # a position in the chapter that does not play is not offered anywhere
    methods.write_bytes(kept)
    _save(client, doc, 1, within)
    methods.unlink()
    assert 'id="resume-continue"' not in client.get(f"/documents/{doc}/listen").text
    page = client.get("/").text
    assert 'id="shelf-continue"' not in rail_of(page)


def test_continue_listening_on_the_book_with_a_chapter_gone_says_it_is_partly_ready(
    tmp_path: Path,
) -> None:
    """#1834 (decided under it): the shelf's Continue listening leads to play as its recent
    item does, so it too says "2 of 3 chapters ready" with the length of what plays; a
    whole book's Continue listening says neither."""
    client, config, doc, _gate = project(tmp_path, [0, 1, 2])
    _save(client, doc, 2, 0.3)

    def continued() -> str:
        rail = rail_of(client.get("/").text)
        return rail.split('id="shelf-continue"')[1].split("</a>")[0]

    assert "chapters ready" not in continued()
    assert 'class="chip' not in continued()
    (book_folder(config.output_folder) / "paper - 02 Methods.mp3").unlink()
    item = continued()
    assert '<span class="chip ready" data-state="partly">' in item
    assert "2 of 3 chapters ready" in item
    assert "1\N{NO-BREAK SPACE}min" in item


def test_a_capture_on_the_book_with_a_chapter_gone_is_on_its_sentence_once_it_is_made_again(
    tmp_path: Path,
) -> None:
    """#1296: captures are kept by their sentence, so one made in Results while Methods'
    file is gone is on the same sentence of the whole book once Methods is made again."""
    client, config, doc, _gate = project(tmp_path, [0, 1, 2])
    (book_folder(config.output_folder) / "paper - 02 Methods.mp3").unlink()
    data = player_data(client.get(f"/documents/{doc}/listen").text)
    first = data["chapters"][1]["first"]
    body = {"type": "mark", "chunk": first, "audiobook": data["audiobook"], "text": ""}
    answer = client.post(f"/api/v1/documents/{doc}/captures", json=body)
    assert answer.status_code == 201, answer.text
    made = answer.json()
    assert (made["chunk"], made["state"]) == (first, "found")
    assert audio(client, doc, [1])["state"] == "done"
    whole = player_data(client.get(f"/documents/{doc}/listen").text)
    (shown,) = [c for c in whole["captures"] if c["id"] == made["id"]]
    assert shown["chunk"] == whole["chapters"][2]["first"]
    assert shown["sentence"] == made["sentence"]


def test_the_whole_book_file_never_holds_a_chapter_whose_file_is_gone(tmp_path: Path) -> None:
    """#1296 decision 6: the download dialog lists the gone chapter as missing, as for a
    part-made book; the file built before from every chapter is not offered, and the one
    built holds only the chapters that play."""
    client, config, doc, _gate = project(tmp_path, [0, 1, 2])
    book = f"/api/v1/documents/{doc}/book"
    answer = client.post(book, json={"kind": "mp3"})
    assert answer.status_code == 202, answer.text
    done = wait(client, answer.json()["job"]["id"])
    assert done["state"] == "done", done["error"]
    whole = done["progress"]["name"]
    (book_folder(config.output_folder) / "paper - 02 Methods.mp3").unlink()
    answer = client.post(book, json={"kind": "mp3"})
    assert answer.status_code == 409, answer.text
    assert answer.json()["error"] == "missing-chapters"
    assert answer.json()["chapters"] == ["Methods"]
    answer = client.post(book, json={"kind": "mp3", "partial_ok": True})
    assert answer.status_code == 202, answer.text
    assert answer.json()["partial"] is True
    done = wait(client, answer.json()["job"]["id"])
    assert done["state"] == "done", done["error"]
    assert done["progress"]["missing"] == ["Methods"]
    assert done["progress"]["name"] != whole
    assert "partial" in done["progress"]["name"]
    assert client.get(f"/api/v1/documents/{doc}/audiobook/{whole}").status_code == 404


def test_a_finished_book_with_every_chapter_file_deleted_reads_as_analysed(
    tmp_path: Path,
) -> None:
    """#1304: with every chapter's file gone nothing is made, so the #1260 reading stays."""
    client, config, doc, _gate = project(tmp_path, [0, 1, 2])
    client.get(f"/documents/{doc}/listen")
    for mp3 in book_folder(config.output_folder).glob("*.mp3"):
        mp3.unlink()
    page = client.get("/").text
    row = row_of(page, doc)
    assert '<span class="chip idle" data-state="analysed">' in row
    assert "chapters ready" not in row
    assert "Checked, no audio yet" in rail_of(page)


def test_with_the_read_along_file_deleted_nothing_is_offered_and_the_tab_reads_no_audio(
    tmp_path: Path,
) -> None:
    """#1244: every chapter's MP3 still there but the read-along file gone: no chapter is
    missing, so there is nothing to generate; the Listen page says to make the audiobook
    again and the document page's tab reads "No audio yet", as before #1244 (#1069)."""
    client, config, doc, _gate = project(tmp_path, [0, 1, 2])
    for readalong in book_folder(config.output_folder).glob("*.readalong.json"):
        readalong.unlink()
    listen = client.get(f"/documents/{doc}/listen").text
    problem = re.search(r'<p class="note" id="listen-problem">([^<]*)</p>', listen)
    assert problem is not None
    assert "Make the audiobook again" in problem[1]
    assert 'class="sm generate"' not in listen
    assert 'id="generate-rest"' not in listen
    assert 'class="made-chapters"' not in listen
    head = client.get(f"/documents/{doc}").text.split('<header class="paper-head">')[1]
    head = head.split("</header>")[0]
    assert '<span class="tab-off" id="tab-listen">' in head
    assert "Listen · No audio yet" in head


def test_with_every_chapter_mp3_deleted_the_project_has_no_audiobook(tmp_path: Path) -> None:
    """#770: with no chapter's files left, there is nothing to add to, as before. The
    chapters API says each chapter is not generated, as the chapter record is there (#1640;
    it said nothing of any)."""
    client, config, doc, _gate = project(tmp_path, [0, 1])
    folder = book_folder(config.output_folder)
    for mp3 in folder.glob("*.mp3"):
        mp3.unlink()
    assert {state for _title, state in states(client, doc)} == {"not-generated"}
    page = client.get(f"/documents/{doc}").text
    assert 'id="generate-rest"' not in page
    assert 'id="chapter-state-' not in page  # no job runs: the page draws no state


def test_a_chapter_file_changed_after_it_was_made_reads_as_not_generated(tmp_path: Path) -> None:
    """A chapter counts as generated only while its files are the ones the chapter record
    vouches for: one edited in place, its size kept, is offered again."""
    client, config, doc, _gate = project(tmp_path, [0, 1])
    folder = book_folder(config.output_folder)
    methods = folder / "paper - 02 Methods.mp3"
    data = bytearray(methods.read_bytes())
    data[-1] ^= 0xFF
    methods.write_bytes(bytes(data))
    stamp = methods.stat().st_mtime_ns + 5_000_000_000
    os.utime(methods, ns=(stamp, stamp))
    assert states(client, doc) == [
        ("Introduction", "generated"),
        ("Methods", "not-generated"),
        ("Results", "not-generated"),
    ]
    page = client.get(f"/documents/{doc}").text
    assert re.search(r'id="chapter-state-1"[^>]*>not generated<', page)
    assert re.search(r'<button type="button" class="sm generate" data-chapter="1"', page)
    rest = re.search(r'<button[^>]*id="generate-rest"[^>]*>', page)
    assert rest is not None
    assert 'data-chapters="[1, 2]"' in rest[0]


def test_a_project_without_an_audiobook_lists_no_states(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    doc = upload(client, three_chapters())["id"]
    script = client.post("/api/v1/jobs", json={"kind": "script", "document": doc})
    assert wait(client, script.json()["id"])["state"] == "done"
    assert [state for _title, state in states(client, doc)] == [None, None, None]
    page = client.get(f"/documents/{doc}").text
    assert 'class="sm generate"' not in page
    assert 'id="generate-rest"' not in page


def test_generate_one_chapter_starts_a_job_in_the_same_project(tmp_path: Path) -> None:
    client, config, doc, _gate = project(tmp_path, [0])
    folder = book_folder(config.output_folder)
    before = files(folder)
    first = next(name for name in before if name.endswith(".mp3"))
    done = audio(client, doc, [2], keep_settings=True)
    assert done["state"] == "done", done["error"]
    assert done["keep_settings"] is True
    # the same project folder, the first chapter's file untouched, the new one beside it
    after = files(folder)
    assert after[first] == before[first]
    assert sorted(n for n in after if n.endswith(".mp3")) == [
        "paper - 01 Introduction.mp3",
        "paper - 03 Results.mp3",
    ]
    assert done["progress"]["reused"] > 0
    assert states(client, doc) == [
        ("Introduction", "generated"),
        ("Methods", "not-generated"),
        ("Results", "generated"),
    ]


def test_generate_the_remaining_chapters_chooses_every_missing_one(tmp_path: Path) -> None:
    client, config, doc, _gate = project(tmp_path, [1])
    page = client.get(f"/documents/{doc}").text
    rest = re.search(r'id="generate-rest"[^>]*data-chapters="([^"]*)"', page)
    if rest is None:
        rest = re.search(r'data-chapters="([^"]*)"[^>]*id="generate-rest"', page)
    assert rest is not None
    chosen = json.loads(rest[1])
    assert chosen == [0, 2]
    done = audio(client, doc, chosen, keep_settings=True)
    assert done["state"] == "done", done["error"]
    assert [state for _title, state in states(client, doc)] == ["generated"] * 3
    # played in the book's order, whatever order they were made in
    data = player_data(client.get(f"/documents/{doc}/listen").text)
    assert [c["title"] for c in data["chapters"]] == TITLES
    assert "growing" not in data
    page = client.get(f"/documents/{doc}").text
    assert 'id="generate-rest"' not in page
    assert 'class="sm generate"' not in page
    assert len([n for n in files(book_folder(config.output_folder)) if n.endswith(".mp3")]) == 3


def test_changed_settings_end_the_job_with_both_choices(tmp_path: Path) -> None:
    client, config, doc, _gate = project(tmp_path, [0])
    folder = book_folder(config.output_folder)
    before = files(folder)
    done = audio(client, doc, [1], settings={"speed": 1.2})
    assert done["state"] == "failed"
    error = done["error"]
    assert error["error"] == "settings-changed"
    assert any(change.startswith("settings speed: 1.0, now 1.2") for change in error["changes"])
    assert files(folder) == before  # nothing spoken, nothing written
    # the job page names what differs in Prepare's words and offers both choices (#2469)
    page = client.get(f"/jobs/{done['id']}").text
    assert "Speed: 1 times, now 1.2 times" in page
    assert re.search(r'<button[^>]*id="job-keep-settings"', page)
    assert re.search(r'<button[^>]*id="job-replace"', page)
    assert set(error) == {"error", "message", "changes"}


def test_keep_settings_starts_the_job_with_the_old_settings(tmp_path: Path) -> None:
    client, config, doc, _gate = project(tmp_path, [0])
    work = work_of(config, doc)
    record = read_record(work)
    assert record is not None
    assert record.made is not None
    old = record.made
    done = audio(client, doc, [1], settings={"speed": 1.2}, keep_settings=True)
    assert done["state"] == "done", done["error"]
    assert done["keep_settings"] is True
    assert done["error"] is None
    record = read_record(work)
    assert record is not None
    assert record.made == old  # the new chapter was made with the speed the first had
    assert [c.index for c in record.chapters] == [0, 1]
    # Replace instead makes every chapter anew with the settings given
    replaced = audio(client, doc, [0, 1], settings={"speed": 1.2}, overwrite=True)
    assert replaced["state"] == "done", replaced["error"]
    record = read_record(work)
    assert record is not None
    assert record.made is not None
    assert record.made["settings"]["speed"] == 1.2


def test_generate_notes_the_projects_settings_not_the_forms(tmp_path: Path) -> None:
    """Generate keeps the project's settings, whatever the form holds now: the web's record
    of what the book is made with, written while the job runs, says the project's."""
    client, config, doc, gate = project(tmp_path, [0])
    work = work_of(config, doc)
    made_first = json.loads((work / "audio.json").read_text(encoding="utf-8"))
    kept = sorted(made_first["settings"]["switched_off"])
    other = sorted({"citations", "links"} ^ set(kept))
    assert other != kept
    gate.open.clear()
    job = start(client, doc, [1, 2], settings={"switched_off": other}, keep_settings=True)
    try:
        assert gate.reached.wait(60)
        record = json.loads((work / "audiobook.json").read_text(encoding="utf-8"))
        assert record["made"]["switched_off"] == kept
        assert record["made"]["voice"] == made_first["voice"]
    finally:
        gate.open.set()
    done = wait(client, job)
    assert done["state"] == "done", done["error"]
    made_last = json.loads((work / "audio.json").read_text(encoding="utf-8"))
    assert sorted(made_last["settings"]["switched_off"]) == kept


def test_the_stamp_stays_when_a_chapter_is_added(tmp_path: Path) -> None:
    client, config, doc, _gate = project(tmp_path, [0])
    stamp = player_data(client.get(f"/documents/{doc}/listen").text)["audiobook"]
    record = read_record(work_of(config, doc))
    assert record is not None
    assert stamp == book_key(record, __version__)  # the version that made it (#2348)
    assert audio(client, doc, [2], keep_settings=True)["state"] == "done"
    assert player_data(client.get(f"/documents/{doc}/listen").text)["audiobook"] == stamp
    # Replace is another audiobook: another stamp
    replaced = audio(client, doc, [0, 2], settings={"speed": 1.2}, overwrite=True)
    assert replaced["state"] == "done", replaced["error"]
    assert player_data(client.get(f"/documents/{doc}/listen").text)["audiobook"] != stamp


def resume_of(page: str) -> tuple[int, float]:
    found = re.search(r'id="resume-continue"[^>]*data-chapter="(\d+)" data-time="([^"]+)"', page)
    assert found is not None, "no offer to continue"
    return int(found[1]), float(found[2])


def test_a_position_after_an_added_chapter_keeps_its_place_in_its_chapter(
    tmp_path: Path,
) -> None:
    client, config, doc, _gate = project(tmp_path, [0, 2])
    data = player_data(client.get(f"/documents/{doc}/listen").text)
    results = data["chapters"][1]
    assert results["title"] == "Results"
    within = 0.3
    body = {"chapter": 1, "time": results["start"] + within, "audiobook": data["audiobook"]}
    answer = client.post(f"/api/v1/documents/{doc}/position", json=body)
    assert answer.status_code == 204, answer.text
    assert audio(client, doc, [1], keep_settings=True)["state"] == "done"
    data = player_data(client.get(f"/documents/{doc}/listen").text)
    assert [c["title"] for c in data["chapters"]] == TITLES
    chapter, at = resume_of(client.get(f"/documents/{doc}/listen").text)
    assert chapter == 2  # Results, now after Methods
    assert at == pytest.approx(data["chapters"][2]["start"] + within, abs=0.01)
    # a page drawn before Methods was added saves by its own chapter: the server places it
    stale = {**body, "index": 2, "within": within}
    answer = client.post(f"/api/v1/documents/{doc}/position", json=stale)
    assert answer.status_code == 204, answer.text
    assert resume_of(client.get(f"/documents/{doc}/listen").text)[0] == 2
    saved = json.loads((work_of(config, doc) / POSITION).read_text())
    assert (saved["chapter"], saved["index"]) == (2, 2)
    assert saved["within"] == pytest.approx(within)


def test_a_position_saved_before_this_version_is_still_offered_and_kept(tmp_path: Path) -> None:
    """A position kept with the old stamp (settings and planned chapters) and without its
    chapter's index is offered as before, and an added chapter does not lose it (D-909)."""
    client, config, doc, _gate = project(tmp_path, [0, 2])
    work = work_of(config, doc)
    record = read_record(work)
    assert record is not None
    data = player_data(client.get(f"/documents/{doc}/listen").text)
    results = data["chapters"][1]
    old_stamp = hashlib.sha256(
        json.dumps([record.settings, list(record.planned)], separators=(",", ":")).encode()
    ).hexdigest()[:16]
    assert old_stamp != data["audiobook"]
    old = {
        "format": "sci2audio-web-position",
        "version": 1,
        "document": doc,
        "audiobook": old_stamp,
        "chapter": 1,
        "time": results["start"] + 0.3,
    }
    (work / POSITION).write_text(json.dumps(old) + "\n", encoding="utf-8")
    assert resume_of(client.get(f"/documents/{doc}/listen").text) == (1, old["time"])
    assert audio(client, doc, [1], keep_settings=True)["state"] == "done"
    data = player_data(client.get(f"/documents/{doc}/listen").text)
    chapter, at = resume_of(client.get(f"/documents/{doc}/listen").text)
    assert chapter == 2
    assert at == pytest.approx(data["chapters"][2]["start"] + 0.3, abs=0.01)


def test_a_position_saved_before_this_version_is_shown_in_the_library_and_on_the_shelf(
    tmp_path: Path,
) -> None:
    """The library row and the rail's shelf read a position kept with the old stamp as
    the Listen page does (D-909): how far it was heard, and Continue listening, before and
    after a chapter is added; one kept with any other stamp is not the book's."""
    client, config, doc, _gate = project(tmp_path, [0, 2])
    work = work_of(config, doc)
    record = read_record(work)
    assert record is not None
    results = player_data(client.get(f"/documents/{doc}/listen").text)["chapters"][1]
    old_stamp = legacy_book_key(record)
    old = {
        "format": "sci2audio-web-position",
        "version": 1,
        "document": doc,
        "audiobook": "ffffffffffffffff",
        "chapter": 1,
        "time": results["start"] + 0.3,
    }

    def keep(stamp: str) -> None:
        (work / POSITION).write_text(json.dumps({**old, "audiobook": stamp}) + "\n")

    def shown() -> tuple[bool, bool]:
        page = client.get("/").text
        listened = "% listened" in row_of(page, doc)
        return listened, 'id="shelf-continue"' in rail_of(page)

    keep("ffffffffffffffff")
    assert shown() == (False, False)
    keep(old_stamp)
    assert shown() == (True, True)
    assert audio(client, doc, [1], keep_settings=True)["state"] == "done"
    assert shown() == (True, True)


def test_a_save_while_the_job_keeps_the_position_by_chapter_is_not_lost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#790: the audio job reads the kept position, then writes it again with its chapter's
    index. A save by the player that lands between the read and the write is the newer
    place and must survive: the read and the write take one turn with the player's saves.
    The job goes on once the save waits on the lock or is written (#849): no clock decides
    which comes first."""
    client, _config, doc, _gate = project(tmp_path, [0, 2])
    data = player_data(client.get(f"/documents/{doc}/listen").text)
    results = data["chapters"][1]
    body = {"chapter": 1, "time": results["start"] + 0.3, "audiobook": data["audiobook"]}
    assert client.post(f"/api/v1/documents/{doc}/position", json=body).status_code == 204
    settled = threading.Event()  # the save waits on the lock, or has been written
    client.app.state.sci2audio.positions.lock = Waiting(settled)
    answers: list[int] = []
    newer = {**body, "time": results["start"] + 0.4}

    def save() -> None:
        answers.append(client.post(f"/api/v1/documents/{doc}/position", json=newer).status_code)
        settled.set()

    saver = threading.Thread(target=save)
    original = Judgement.index_at

    def save_in_between(book: Judgement, n: int) -> int | None:
        # the job has read the position: the player saves a newer place now
        monkeypatch.setattr(Judgement, "index_at", original)
        saver.start()
        assert settled.wait(timeout=60)  # only a hang fails here, not the outcome
        return original(book, n)

    monkeypatch.setattr(Judgement, "index_at", save_in_between)
    assert audio(client, doc, [1], keep_settings=True)["state"] == "done"
    saver.join(timeout=60)
    assert not saver.is_alive()
    assert answers == [204]
    data = player_data(client.get(f"/documents/{doc}/listen").text)
    chapter, at = resume_of(client.get(f"/documents/{doc}/listen").text)
    assert chapter == 2  # Results, now after Methods
    assert at == pytest.approx(data["chapters"][2]["start"] + 0.4, abs=0.01)  # the newer place


def test_adding_to_a_finished_project_shows_the_growing_view_until_done(tmp_path: Path) -> None:
    client, _config, doc, gate = project(tmp_path, [0])
    gate.open.clear()
    job = start(client, doc, [1, 2], keep_settings=True)
    try:
        assert gate.reached.wait(60)
        deadline = time.monotonic() + 60
        while True:
            page = client.get(f"/documents/{doc}/listen").text
            data = player_data(page)
            if len(data.get("chapters", [])) == 2:
                break
            # clock-bound: the wait loop's way out after 60 s; Methods takes a second
            assert time.monotonic() < deadline
            time.sleep(0.05)
        assert data["growing"]["events"] == f"/api/v1/jobs/{job}/events"
        planned = data["growing"]["planned"]
        assert [(p["title"], p["state"]) for p in planned] == [
            ("Introduction", "ready"),
            ("Methods", "ready"),
            ("Results", "generating"),
        ]
        assert 'class="sm generate"' not in page  # one job at a time
        assert states(client, doc) == [
            ("Introduction", "generated"),
            ("Methods", "generated"),
            ("Results", "generating"),
        ]
        project_page = client.get(f"/documents/{doc}").text
        assert re.search(r'id="chapter-state-2"[^>]*>being generated<', project_page)
    finally:
        gate.open.set()
    assert wait(client, job)["state"] == "done"
    data = player_data(client.get(f"/documents/{doc}/listen").text)
    assert "growing" not in data
    assert [c["title"] for c in data["chapters"]] == TITLES


def test_chapters_the_analysis_left_out_can_be_generated(tmp_path: Path) -> None:
    """The analysis counts what is said only in the chapters it was asked for: one it left
    out may still say something, so it gets Generate."""
    client, _config, doc, _gate = project(tmp_path, [0])
    body = {"kind": "script", "document": doc, "settings": {"chapters": [0]}}
    script = client.post("/api/v1/jobs", json=body)
    assert wait(client, script.json()["id"])["state"] == "done"
    chapters = client.get(f"/api/v1/documents/{doc}/chapters").json()
    assert [(c["selected"], c["utterances"] > 0) for c in chapters] == [
        (True, True),
        (False, False),
        (False, False),
    ]
    page = client.get(f"/documents/{doc}").text
    assert page.count('class="sm generate"') == 2
    assert 'data-chapters="[1, 2]"' in page


def test_adding_paused_mid_chapter_resumes_with_the_same_choice(tmp_path: Path) -> None:
    """Pause (the web's cancel) while a chapter is added, then Resume as the card does: the
    paused job's keep_settings goes with it, the chapters made stay, nothing is mixed."""
    client, config, doc, gate = project(tmp_path, [0])
    gate.open.clear()
    job = start(client, doc, [1, 2], settings={"speed": 1.2}, keep_settings=True)
    try:
        assert gate.reached.wait(60)
        cancel = client.post(f"/api/v1/jobs/{job}/cancel")
        assert cancel.status_code == 202, cancel.text
    finally:
        gate.open.set()
    paused = wait(client, job)
    assert paused["state"] == "cancelled"
    assert paused["keep_settings"] is True
    assert states(client, doc) == [
        ("Introduction", "generated"),
        ("Methods", "generated"),
        ("Results", "not-generated"),
    ]
    # the card's data carries the choice on: Resume sends it back
    page = client.get(f"/jobs/{job}").text
    assert 'data-keep-settings="true"' in page
    resumed = audio(
        client, doc, paused["settings"]["chapters"], settings=paused["settings"], keep_settings=True
    )
    assert resumed["state"] == "done", resumed["error"]
    assert [state for _title, state in states(client, doc)] == ["generated"] * 3
    record = read_record(work_of(config, doc))
    assert record is not None
    assert record.made is not None
    assert record.made["settings"]["speed"] == 1.0  # all three as the first was made
