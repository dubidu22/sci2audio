"""Listening while the audiobook is still being made (#724, LW-02): the Listen page plays
the chapters the audio job has finished (#723), lists every chapter asked for with its state,
hands out each new chapter as it becomes playable, and keeps the listening position and the
markers across the growth and the end of the job.

A real audio job with the fake voice and real ffmpeg (a few seconds, allowed in the fast
tier) on a three-chapter PDF; the voice waits at a gate inside the third chapter, so the
first two are playable while the job still runs.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest
from audio_fakes import FakeVoice
from pdf_maker import Text, make_pdf
from test_app_audio_chapters import damage, run, stopped_in
from test_web_player import noted_pdf, player_data, server, work_of
from web_helpers import (
    events,
    offline,  # noqa: F401 - fixture
    program,
    set_capture,
    upload,
    wait,
)

from sci2audio import __version__
from sci2audio.app import AudioProgress, JobSettings, Phase
from sci2audio.app import audio as audio_job
from sci2audio.app import audiobook as app_book
from sci2audio.app.audiobook import AUDIO_RECORD, Made, book_key
from sci2audio.app.playable import read_record
from sci2audio.voices import EngineError
from sci2audio.web import create_app, player
from sci2audio.web.audiobook import audiobook_of
from sci2audio.web.player import RECORD as WEB_RECORD

GATE_TEXT = "It worked well."
TITLES = ["Introduction", "Methods", "Results"]


def three_chapters() -> bytes:
    return make_pdf(
        [
            Text("Introduction", 72, 80, size=14),
            Text("Things happen and more.", 72, 100, size=11),
            Text("Methods", 72, 140, size=14),
            Text("We measured it twice.", 72, 160, size=11),
            Text("Results", 72, 200, size=14),
            Text(GATE_TEXT, 72, 220, size=11),
        ]
    )


@dataclass
class Growing:
    """A server whose audio job waits inside the third chapter, the first two playable."""

    client: Any
    config: Any
    doc: str
    job: str
    gate: threading.Event

    @property
    def work(self) -> Path:
        return work_of(self.config, self.doc)

    def page(self) -> str:
        answer = self.client.get(f"/documents/{self.doc}/listen")
        assert answer.status_code == 200, answer.text
        return answer.text

    def data(self) -> dict[str, Any]:
        return player_data(self.page())

    def finish(self) -> dict[str, Any]:
        self.gate.set()
        return wait(self.client, self.job)

    def stop(self) -> dict[str, Any]:
        """Pause the job (the web's cancel) while it waits at the gate."""
        answer = self.client.post(f"/api/v1/jobs/{self.job}/cancel")
        assert answer.status_code in (200, 202), answer.text
        return self.finish()


def playable(client: Any, job: str) -> list[int]:
    progress = client.get(f"/api/v1/jobs/{job}").json().get("progress") or {}
    return list(progress.get("playable") or [])


def start_growing(
    tmp_path: Path,
    ready: int = 2,
    gate_text: str = GATE_TEXT,
    data: bytes | None = None,
    name: str = "paper.pdf",
    **settings: Any,
) -> Growing:
    """`data` is the file the job reads, named `name` (else the three-chapter PDF);
    `settings` are the job's."""
    gate = threading.Event()

    def at_gate(text: str) -> None:
        if gate_text in text:
            gate.wait(60)

    client, config = server(tmp_path, FakeVoice(on_speak=at_gate))
    doc = upload(client, data or three_chapters(), name)["id"]
    body = {"kind": "audio", "document": doc, "settings": settings}
    job = client.post("/api/v1/jobs", json=body).json()["id"]
    deadline = time.monotonic() + 60
    while len(playable(client, job)) < ready:
        # clock-bound: the wait loop's way out after 60 s; the two chapters take a second
        assert time.monotonic() < deadline, client.get(f"/api/v1/jobs/{job}").json()
        time.sleep(0.02)
    return Growing(client, config, doc, job, gate)


@pytest.fixture
def growing(tmp_path: Path) -> Iterator[Growing]:
    found = start_growing(tmp_path)
    try:
        yield found
    finally:
        found.gate.set()
        wait(found.client, found.job)


def fragment(book: Growing, n: int) -> Any:
    return book.client.get(f"/documents/{book.doc}/listen/chapters/{n}")


# ---- the page while the job runs -----------------------------------------------------------


def test_the_listen_page_plays_the_first_chapter_while_the_job_runs(growing: Growing) -> None:
    text = growing.page()
    assert '<script src="/static/player.js" defer></script>' in text
    assert "read by a synthetic voice (Heart)" in text
    data = player_data(text)
    assert data["mode"] == "mp3"
    assert [c["title"] for c in data["chapters"]] == TITLES[:2]
    assert data["growing"]["events"] == f"/api/v1/jobs/{growing.job}/events"
    for _start, _end, chapter, element in data["chunks"]:
        assert f'id="{element}"' in text
        assert chapter in (0, 1)
    for chapter in data["chapters"]:
        audio = growing.client.get(f"/api/v1/documents/{growing.doc}/audiobook/{chapter['file']}")
        assert audio.status_code == 200
        assert audio.headers["content-type"] == "audio/mpeg"
    # the job is still at its third chapter: nothing of it is written yet
    record = read_record(growing.work)
    assert record is not None
    assert not record.complete
    assert not (growing.work / "audio.json").exists()


def test_the_chapter_list_shows_every_planned_chapter_with_its_state(growing: Growing) -> None:
    text = growing.page()
    planned = player_data(text)["growing"]["planned"]
    assert [(p["title"], p["state"], p["chapter"]) for p in planned] == [
        ("Introduction", "ready", 0),
        ("Methods", "ready", 1),
        ("Results", "generating", None),
    ]
    assert text.count('class="chapter-button"') == 2
    assert 'class="chapter-later" data-index="2"' in text
    assert 'chapter-state">being generated<' in text
    assert 'chapter-state">not generated<' not in text
    # the lines the page says as the book grows are there, in a live region
    assert 'id="growing-status" class="visually-hidden" aria-live="polite"' in text
    assert 'id="waiting"' in text


# what a screen reader hears, its frame in the interface's language (#2460)
NOTE_1 = '<span lang="en">(read as “</span>Note 1.<span lang="en">”)</span>'
IN_FULL = '<span lang="en">(read as “</span>Multi-Layer Perceptron<span lang="en">”)</span>'


def test_a_growing_book_shows_the_footnote_hint_its_job_speaks(tmp_path: Path) -> None:
    """#2335: drawn with the web's note until the job's own record is written; a hint saved
    meanwhile is for audiobooks made after it."""
    data = noted_pdf([Text("Methods", 72, 72, size=16), Text(GATE_TEXT, 72, 100)])
    book = start_growing(tmp_path, ready=1, data=data, footnote_hints={"en": "Note {number}."})
    try:
        assert NOTE_1 in book.page()
        saved = book.client.put("/api/v1/settings", json={"footnote_hints": {"en": "Remark"}})
        assert saved.status_code == 200, saved.text
        assert NOTE_1 in book.page()
    finally:
        book.gate.set()
        wait(book.client, book.job)
    assert NOTE_1 in book.page()


def test_a_growing_book_marks_the_abbreviations_as_its_job_reads_them(tmp_path: Path) -> None:
    """#2436: with 3 uses said in full, the second and third use in a chapter are said in
    full while the job runs as once it is done, whatever is saved meanwhile."""
    data = make_pdf(
        [
            Text("Introduction", 72, 80, size=14),
            Text("A Multi-Layer Perceptron (MLP) is ours. The MLP works. The MLP is old.", 72, 100),
            Text("Methods", 72, 140, size=14),
            Text("We measured it twice.", 72, 160),
            Text("Results", 72, 200, size=14),
            Text(GATE_TEXT, 72, 220),
        ]
    )
    book = start_growing(tmp_path, data=data, acronym_full_uses=3)
    try:
        assert book.page().count(IN_FULL) == 2
        saved = book.client.put("/api/v1/settings", json={"acronym_full_uses": 2})
        assert saved.status_code == 200, saved.text
        assert book.page().count(IN_FULL) == 2
    finally:
        book.gate.set()
        wait(book.client, book.job)
    assert book.page().count(IN_FULL) == 2


def test_chapters_not_ready_read_not_generated_once_the_job_stopped(tmp_path: Path) -> None:
    book = start_growing(tmp_path)
    final = book.stop()
    assert final["state"] == "cancelled", final
    text = book.page()
    data = player_data(text)
    assert [c["title"] for c in data["chapters"]] == TITLES[:2]
    assert [p["state"] for p in data["growing"]["planned"]] == ["ready", "ready", "missing"]
    assert data["growing"]["events"] == ""  # no job to follow
    assert 'chapter-state">not generated<' in text
    assert 'chapter-state">being generated<' not in text


# ---- each new chapter ------------------------------------------------------------------------


def test_the_chapter_fragment_continues_the_chunk_numbers(growing: Growing) -> None:
    data = growing.data()
    for n, chapter in enumerate(data["chapters"]):
        answer = fragment(growing, n)
        assert answer.status_code == 200, answer.text
        part = answer.json()
        assert part["chapter"] == chapter
        assert part["first"] == chapter["first"]
        end = data["chapters"][n + 1]["first"] if n + 1 < len(data["chapters"]) else None
        assert part["chunks"] == data["chunks"][chapter["first"] : end]
        assert part["sentences"] == data["sentences"][chapter["first"] : end]
        assert part["html"].startswith(f'<section class="sheet-chapter" id="chapter-{n}">')
        for _start, _end, _chapter, element in part["chunks"]:
            assert f'id="{element}"' in part["html"]
        assert part["audiobook"] == data["audiobook"]
        assert part["growing"]["planned"] == data["growing"]["planned"]
    # once the job is done, the book's next chapter continues where the page stopped
    growing.finish()
    last = fragment(growing, 2).json()
    assert last["first"] == len(data["chunks"])
    assert last["chapter"]["start"] == pytest.approx(data["chunks"][-1][1], abs=0.5)
    assert "growing" not in last


FIGURED = (
    b"# Introduction\n\nThings happen.\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n"
    b"# Methods\n\nWe measured it.\n\n```\nprint(1)\n```\n\n"
    b"# Results\n\n" + GATE_TEXT.encode() + b"\n\n$$\nE = mc^2\n$$\n"
)


def test_the_chapter_fragment_holds_its_own_show_events(tmp_path: Path) -> None:
    """#2295: each chapter's fragment holds the show events of its own items, as the
    page's data block holds them, and a chapter that arrives brings its own."""
    book = start_growing(tmp_path, data=FIGURED, name="paper.md")
    try:
        data = book.data()
        shows = data["shows"]
        assert len(shows) == 2  # the table and the code block; the formula's chapter waits
        for n, chapter in enumerate(data["chapters"]):
            end = data["chapters"][n + 1]["first"] if n + 1 < len(data["chapters"]) else None
            part = fragment(book, n).json()
            own = [s for s in shows if chapter["first"] <= s[1] < (end or len(data["chunks"]))]
            assert part["shows"] == own
            assert len(own) == 1
        book.finish()
        last = fragment(book, 2).json()
        (formula,) = last["shows"]
        assert formula[1] >= last["first"]
        assert formula[3] == "placed"
    finally:
        book.gate.set()
        wait(book.client, book.job)


REFERRING = (
    b"# Introduction\n\nThings happen.\n\n$$\na = b \\tag{1}\n$$\n\n$$\nc = d \\tag{2}\n$$\n\n"
    b"# Methods\n\nWe measured it, as Eq. (1) shows.\n\n"
    b"# Results\n\n" + GATE_TEXT.encode() + b" Then Eq. (2) holds.\n"
)


def test_a_chapter_fragment_holds_its_referenced_events_and_earlier_ones_stay(
    tmp_path: Path,
) -> None:
    """#2472: a chapter's fragment holds the referenced events of its own chunks, also for
    an item of an earlier chapter, and the events of the chapters drawn before stay the
    same when a chapter arrives."""
    book = start_growing(tmp_path, data=REFERRING, name="paper.md")
    try:
        data = book.data()
        drawn = data["shows"]
        assert [show[3] for show in drawn] == ["placed", "placed", "referenced"]
        (methods,) = fragment(book, 1).json()["shows"]
        assert methods == drawn[2]
        assert methods[2] == drawn[0][2]  # Eq. (1), placed in the chapter before
        assert methods[1] >= data["chapters"][1]["first"]
        book.finish()
        done = book.data()["shows"]
        assert done[: len(drawn)] == drawn
        (results,) = fragment(book, 2).json()["shows"]
        assert results == done[-1]
        assert results[2:] == [drawn[1][2], "referenced"]  # Eq. (2), of the first chapter
    finally:
        book.gate.set()
        wait(book.client, book.job)


def pane_items(html: str) -> dict[int, str]:
    """Each figures pane item's HTML, by its block."""
    found = re.findall(r'<li class="pane-item" data-block="(\d+)" hidden>(.*?)</li>', html, re.S)
    return {int(block): item for block, item in found}


def test_the_chapter_fragment_brings_its_pane_items_and_their_notices_beside(
    tmp_path: Path,
) -> None:
    """#2304: each chapter's fragment brings the figures pane's items of its show events,
    drawn as the page draws them, and its text draws their notices as the page does while
    the pane is beside it (#2300); a chapter that arrives brings its own."""
    book = start_growing(tmp_path, data=FIGURED, name="paper.md")
    try:
        page = book.page()
        drawn = pane_items(page)
        assert len(drawn) == 2  # the table and the code block; the formula's chapter waits
        for n in range(len(book.data()["chapters"])):
            part: dict[str, Any] = fragment(book, n).json()
            own = [show[2] for show in part["shows"]]
            assert pane_items(part["pane"]) == {block: drawn[block] for block in own}
            for block in own:
                assert f'id="beside-{block}"' in part["html"]
                assert f'id="beside-{block}"' in page
        book.finish()
        last = fragment(book, 2).json()
        ((_, _, formula, _),) = last["shows"]
        assert list(pane_items(last["pane"])) == [formula]
        assert "E = mc^2" in pane_items(last["pane"])[formula]
        assert f'aria-labelledby="beside-{formula} pane-name-{formula}"' in last["html"]
    finally:
        book.gate.set()
        wait(book.client, book.job)


def test_a_chapter_not_ready_has_no_fragment(growing: Growing) -> None:
    assert fragment(growing, 2).status_code == 404
    assert fragment(growing, -1).status_code == 404
    assert growing.client.get(f"/documents/{growing.doc}/listen/chapters/x").status_code == 422
    assert growing.client.get("/documents/0123456789abcdef/listen/chapters/0").status_code == 404


def test_only_the_recorded_files_of_ready_chapters_are_served(growing: Growing) -> None:
    data = growing.data()
    folder = Path(json.loads((growing.work / WEB_RECORD).read_text())["folder"])
    url = f"/api/v1/documents/{growing.doc}/audiobook/"
    record = read_record(growing.work)
    assert record is not None
    readalong = next(f.name for f in record.book if f.name.endswith(".readalong.json"))
    assert growing.client.get(url + readalong).status_code == 200
    # a file in the folder that the record does not name is never served
    (folder / "paper - 03 Results.mp3").write_bytes(b"not ours")
    (folder / "notes.txt").write_text("not ours")
    for name in ("paper - 03 Results.mp3", "notes.txt", "../audiobook.json"):
        assert growing.client.get(url + name).status_code == 404, name
    # a ready chapter's MP3 of another size is not the book's: nothing of the book is served
    mp3 = folder / data["chapters"][0]["file"]
    mp3.write_bytes(mp3.read_bytes() + b"x")
    assert growing.client.get(url + data["chapters"][1]["file"]).status_code == 404


def test_a_readalong_file_the_record_does_not_vouch_for_shows_no_growing_view(
    growing: Growing,
) -> None:
    folder = Path(json.loads((growing.work / WEB_RECORD).read_text())["folder"])
    readalong = next(folder.glob("*.readalong.json"))
    readalong.write_text(readalong.read_text() + " ", encoding="utf-8")
    text = growing.page()
    assert 'id="listen-problem"' in text
    assert 'id="player-data"' not in text
    assert fragment(growing, 0).status_code == 404


def test_the_chapters_that_play_stay_served_while_the_job_puts_the_next_step_in_place(
    growing: Growing, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each step puts the new read-along file in place before the chapter record names it,
    and the finished book's records come after the last one (#1145): a page that plays the
    book meanwhile still gets its chapters' MP3s and fragments, with the same stamp. A 404
    there left the player waiting on a file that never loaded."""
    data = growing.data()
    url = f"/api/v1/documents/{growing.doc}/audiobook/"
    kept = ("first", "chunks", "chapter", "html", "audiobook")
    before = [{k: fragment(growing, n).json()[k] for k in kept} for n in range(2)]
    seen: list[tuple[str, int, bool]] = []  # what was asked, its status, the fragment unchanged
    between: list[bool] = []  # a look while the record still names the new read-along pending

    def look() -> None:
        record = read_record(growing.work)
        between.append(
            record is not None and any(f.name.endswith(".readalong.json") for f in record.pending)
        )
        for n, chapter in enumerate(data["chapters"]):
            seen.append(
                (chapter["file"], growing.client.get(url + chapter["file"]).status_code, True)
            )
            part = fragment(growing, n)
            same = part.status_code == 200 and {k: part.json()[k] for k in kept} == before[n]
            seen.append((f"fragment {n}", part.status_code, same))

    def looked_first(original: Any) -> Any:
        def call(*args: Any, **kwargs: Any) -> Any:
            look()
            return original(*args, **kwargs)

        return call

    monkeypatch.setattr(audio_job, "write_record", looked_first(audio_job.write_record))
    monkeypatch.setattr(audio_job, "_write_records", looked_first(audio_job._write_records))
    assert growing.finish()["state"] == "done"
    assert any(between)  # the looks did come while a read-along was pending
    assert all(before[n]["audiobook"] == data["audiobook"] for n in range(2))
    assert [s for s in seen if s[1] != 200 or not s[2]] == []


def test_a_request_that_read_the_record_before_a_step_and_its_file_after_looks_again(
    growing: Growing, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A request reads the chapter record first and the read-along file later: a step can
    record and put its new read-along file in place between the two (#1145). The record it
    read does not vouch for that file yet; a second look reads the record after the file."""
    first = growing.data()["chapters"][0]["file"]
    url = f"/api/v1/documents/{growing.doc}/audiobook/{first}"
    written: list[Any] = []  # every chapter record the job writes, in order
    answers: list[int] = []
    real = app_book.read_record

    def recording(record_of: Any) -> Any:
        def call(work: Path, record: Any) -> None:
            last = written[-1].pending if written else ()
            if not answers and any(f.name.endswith(".readalong.json") for f in last):
                # the step's read-along file is in place now; the request reads the record
                # as it was before the step vouched for that file
                reads = iter([written[-2]])
                monkeypatch.setattr(app_book, "read_record", lambda w: next(reads, None) or real(w))
                answers.append(growing.client.get(url).status_code)
                monkeypatch.setattr(app_book, "read_record", real)
            record_of(work, record)
            written.append(record)

        return call

    monkeypatch.setattr(audio_job, "write_record", recording(audio_job.write_record))
    assert growing.finish()["state"] == "done"
    assert answers == [200]


@pytest.mark.parametrize(
    "spoil",
    [
        lambda work: (work / "chapters.json").write_text("{}", encoding="utf-8"),
        lambda work: (work / "chapters.json").unlink(),
        lambda work: (work / WEB_RECORD).unlink(),
        lambda work: (work / WEB_RECORD).write_text(
            json.dumps({**json.loads((work / WEB_RECORD).read_text()), "made": {"voice": 1}}),
            encoding="utf-8",
        ),
        lambda work: (work / WEB_RECORD).write_text(
            json.dumps({**json.loads((work / WEB_RECORD).read_text()), "document": "f" * 16}),
            encoding="utf-8",
        ),
    ],
    ids=["broken-record", "no-record", "no-web-record", "broken-made", "other-document"],
)
def test_a_broken_or_foreign_chapter_record_shows_no_growing_view(
    growing: Growing, spoil: Any
) -> None:
    """Its job still runs, so the page says the audiobook is being made (#1640), where it
    said there was none yet."""
    spoil(growing.work)
    text = growing.page()
    assert 'id="player-data"' not in text
    assert "The audiobook of this document is being made." in text
    assert "There is no audiobook of this document yet." not in text


def test_the_finished_audiobook_wins_over_a_growing_record(growing: Growing) -> None:
    final = growing.finish()
    assert final["state"] == "done", final
    text = growing.page()
    data = player_data(text)
    assert "growing" not in data
    assert [c["title"] for c in data["chapters"]] == TITLES
    assert 'chapter-state">' not in text
    assert 'class="chapter-later"' not in text
    # once the book is done, audio.json says what it is made with, not the web's record
    assert "made" not in json.loads((growing.work / WEB_RECORD).read_text())


# ---- the listening position (#153) and the markers (#474) ---------------------------------------


def test_the_stamp_stays_while_the_book_grows_and_when_it_is_done(growing: Growing) -> None:
    folder = Path(json.loads((growing.work / WEB_RECORD).read_text())["folder"])
    readalong = next(folder.glob("*.readalong.json"))
    during = growing.data()["audiobook"]
    assert during != hashlib.sha256(readalong.read_bytes()).hexdigest()[:16]
    record = read_record(growing.work)
    assert record is not None
    assert during == book_key(record, __version__)  # the version that makes it (#2348)
    growing.finish()
    assert growing.data()["audiobook"] == during


def test_a_position_kept_mid_run_is_offered_after_the_job_is_done(growing: Growing) -> None:
    data = growing.data()
    at = data["chapters"][1]["start"] + 0.2
    body = {"chapter": 1, "time": at, "audiobook": data["audiobook"]}
    answer = growing.client.post(f"/api/v1/documents/{growing.doc}/position", json=body)
    assert answer.status_code == 204, answer.text
    assert 'id="resume"' in growing.page()  # offered on the growing book itself
    assert growing.finish()["state"] == "done"
    page = growing.page()
    assert 'id="resume"' in page
    assert 'data-chapter="1"' in page
    # the library's shelf offers it too (#389)
    assert (growing.work / player.POSITION).is_file()


def test_an_audiobook_without_a_chapter_record_keeps_the_readalong_stamp(
    growing: Growing,
) -> None:
    growing.finish()
    (growing.work / "chapters.json").unlink()
    folder = Path(json.loads((growing.work / WEB_RECORD).read_text())["folder"])
    readalong = next(folder.glob("*.readalong.json"))
    assert growing.data()["audiobook"] == hashlib.sha256(readalong.read_bytes()).hexdigest()[:16]


def test_captures_in_a_chapter_that_just_arrived_get_their_sentence(growing: Growing) -> None:
    data = growing.data()
    chunk = data["chapters"][1]["first"] + 1  # the second chapter's sentence
    set_capture(growing.client, growing.doc, "quote", chunk, data["audiobook"])
    part = fragment(growing, 1).json()
    placed = [c for c in part["captures"] if c["chunk"] is not None]
    assert [c["chunk"] for c in placed] == [chunk]
    assert placed[0]["sentence"] == "We measured it twice."
    # the page follows the job's events, which say which chapters are playable
    assert playable(growing.client, growing.job) == [0, 1]
    growing.finish()
    final = [json.loads(data) for name, data in events(growing.client, growing.job) if name]
    assert final[-1]["state"] == "done"


# ---- after a restart (#1059) ---------------------------------------------------------------
#
# A paused, failed or restarted job leaves its playable chapters in `chapters.json` and no
# `audio.json`, which only the job's end writes. The next run of the server has no job on
# its board, so nothing but the folder says a chapter can be played.

LISTEN_NONE = "Listen · No audio yet"


def restart(book: Growing) -> Any:
    """The next run of sci2audio on the same folders: its board holds no job."""
    app = create_app(book.config, voice=lambda models_dir: FakeVoice().source())
    return program(app, book.config)


def listen_tab(client: Any, doc: str) -> str:
    """The Listen tab on the document's Prepare page, as drawn."""
    answer = client.get(f"/documents/{doc}")
    assert answer.status_code == 200, answer.text
    found = re.search(r'<(a|span)[^>]*id="tab-listen".*?</\1>', answer.text, re.S)
    assert found is not None, answer.text
    return found[0]


def test_after_a_restart_the_chapters_made_open_the_listen_tab_and_play(tmp_path: Path) -> None:
    # held inside chapter 2, so only chapter 1 is playable when the job is paused
    book = start_growing(tmp_path, ready=1, gate_text="We measured it twice.")
    assert book.stop()["state"] == "cancelled"
    record = read_record(book.work)
    assert record is not None
    assert not record.complete
    assert [c.title for c in record.chapters] == TITLES[:1]
    assert not (book.work / AUDIO_RECORD).exists()

    client = restart(book)
    tab = listen_tab(client, book.doc)
    assert tab.startswith(f'<a href="/documents/{book.doc}/listen" id="tab-listen"'), tab
    assert LISTEN_NONE not in tab
    answer = client.get(f"/documents/{book.doc}/listen")
    assert answer.status_code == 200, answer.text
    data = player_data(answer.text)
    assert [c["title"] for c in data["chapters"]] == TITLES[:1]
    assert data["growing"]["events"] == ""  # no job to follow
    audio = client.get(f"/api/v1/documents/{book.doc}/audiobook/{data['chapters'][0]['file']}")
    assert audio.status_code == 200
    assert audio.content


def test_after_a_restart_a_book_with_no_playable_chapter_has_no_audio_yet(
    tmp_path: Path,
) -> None:
    # held inside chapter 1: nothing is playable when the job is paused
    book = start_growing(tmp_path, ready=0, gate_text="Things happen and more.")
    assert book.stop()["state"] == "cancelled"
    record = read_record(book.work)
    assert record is None or not record.chapters

    tab = listen_tab(restart(book), book.doc)
    assert tab.startswith('<span class="tab-off" id="tab-listen"'), tab
    assert LISTEN_NONE in tab


def test_after_a_restart_a_finished_audiobook_opens_the_listen_tab_as_before(
    tmp_path: Path,
) -> None:
    book = start_growing(tmp_path)
    assert book.finish()["state"] == "done"
    assert (book.work / AUDIO_RECORD).is_file()

    client = restart(book)
    tab = listen_tab(client, book.doc)
    assert tab.startswith(f'<a href="/documents/{book.doc}/listen" id="tab-listen"'), tab
    data = player_data(client.get(f"/documents/{book.doc}/listen").text)
    assert "growing" not in data
    assert [c["title"] for c in data["chapters"]] == TITLES


def library_row(client: Any, doc: str, language: str = "en") -> str:
    """The document's row in the library, as drawn in `language`."""
    client.cookies.set("sci2audio-language", language)
    answer = client.get("/")
    assert answer.status_code == 200, answer.text
    return answer.text.split(f'<tr id="row-{doc}"')[1].split("</tr>")[0]


def chip_of(row: str) -> str:
    found = re.search(r'<span class="chip[^"]*" data-state="[^"]*">.*?</span>', row, re.S)
    assert found is not None, row
    return found[0]


def test_after_a_restart_the_library_shows_the_chapters_made_as_partly_listenable(
    tmp_path: Path,
) -> None:
    """Colin's case (#1066): chapters on disk and no `audio.json`, so not yet "Ready", but
    more than "Checked, no audio yet", since the row already opens the Listen page."""
    book = start_growing(tmp_path, ready=1, gate_text="We measured it twice.")
    assert book.stop()["state"] == "cancelled"
    assert not (book.work / AUDIO_RECORD).exists()

    client = restart(book)
    row = library_row(client, book.doc)
    assert f'href="/documents/{book.doc}/listen"' in row
    chip = chip_of(row)
    assert chip.startswith('<span class="chip ready" data-state="partly">'), chip
    assert '<use href="#i-play"' in chip  # an icon beside the words, never colour alone
    assert "1 of 3 chapters ready" in chip
    assert "Not started" in row  # the Listened column, as for any audiobook
    assert "1 von 3 Kapiteln bereit" in chip_of(library_row(client, book.doc, "de"))


def test_after_a_restart_a_finished_audiobook_shows_as_ready_in_the_library(
    tmp_path: Path,
) -> None:
    book = start_growing(tmp_path)
    assert book.finish()["state"] == "done"

    chip = chip_of(library_row(restart(book), book.doc))
    assert chip.startswith('<span class="chip ready" data-state="ready">'), chip
    assert "Ready" in chip
    assert "chapter" not in chip


def test_after_a_restart_a_book_with_no_playable_chapter_shows_as_before_in_the_library(
    tmp_path: Path,
) -> None:
    book = start_growing(tmp_path, ready=0, gate_text="Things happen and more.")
    assert book.stop()["state"] == "cancelled"

    row = library_row(restart(book), book.doc)
    assert f'href="/documents/{book.doc}"' in row
    chip = chip_of(row)
    # the audio job was asked for without an analysis first, so no report was written
    assert chip.startswith('<span class="chip idle" data-state="new">'), chip
    assert "Not analysed yet" in chip


@pytest.mark.parametrize(
    ("how", "overwrite"),
    [("intact", False), ("missing", False), ("truncated", True), ("readalong", True)],
)
def test_a_resume_reports_only_chapters_the_listen_page_opens_before_the_voice_loads(
    tmp_path: Path, how: str, overwrite: bool
) -> None:
    """The app's playable chapters on a resume (#1065) agree with the Listen page: every
    chapter the job reports while the voice loads is in the book the page finds then. An
    app test (`test_app_audio_chapters`) cannot ask the web layer, so the check is here."""
    stopped_in(tmp_path, "Gamma")
    work, out, doc = tmp_path / "work", tmp_path / "out", "0123456789abcdef"
    made = Made(voice="af_heart", switched_off=frozenset(), plugins=frozenset(), version="1")
    player.write_record(work, doc, out, made)  # as the web notes it on the first chapter
    damage(tmp_path, how)
    seen: list[tuple[tuple[int, ...], tuple[int, ...]]] = []

    def progress(event: AudioProgress) -> None:
        if event.phase is Phase.LOADING_VOICE:
            book = audiobook_of(work, doc, [out]).plays  # what the Listen page plays
            found: tuple[int, ...] = ()
            if book is not None:
                assert book.growing is not None
                found = tuple(c.index for c in book.growing.chapters)
            seen.append((event.playable, found))

    run(tmp_path, FakeVoice(), progress=progress, overwrite=overwrite)
    ((reported, found),) = seen
    assert set(reported) <= set(found)
    assert reported == ((0, 1) if how == "intact" else ())


@pytest.mark.parametrize("record", [True, False], ids=["audio.json", "no audio.json"])
def test_adding_to_a_finished_book_reports_its_chapters_only_while_the_page_opens_it(
    tmp_path: Path, record: bool
) -> None:
    """A finished book is played from its `audio.json`, not from the chapter record (#1074):
    without it the Listen page finds no book at all, so a run adding chapter 3 to chapters
    1 and 2 reports none of them before its first file. The document id is the real one,
    since the page refuses an `audio.json` made from another source."""
    run(tmp_path, FakeVoice(), settings=JobSettings(chapters=(0, 1)))
    work, out = tmp_path / "work", tmp_path / "out"
    doc = hashlib.sha256((tmp_path / "in" / "book.md").read_bytes()).hexdigest()[:16]
    if not record:
        (work / AUDIO_RECORD).unlink()
    seen: list[tuple[tuple[int, ...], tuple[int, ...]]] = []

    def progress(event: AudioProgress) -> None:
        if event.phase is Phase.LOADING_VOICE:
            chapters = read_record(work)
            assert chapters is not None
            assert chapters.complete  # the earlier book, not yet touched by this run
            book = audiobook_of(work, doc, [out]).plays  # what the Listen page plays
            found: tuple[int, ...] = ()
            if book is not None:
                assert book.growing is None
                assert book.located.folder == out
                mp3s = set(book.record.mp3s)
                found = tuple(
                    c.index
                    for c in chapters.chapters
                    if any(f.name in mp3s for f in c.files if f.name.endswith(".mp3"))
                )
            seen.append((event.playable, found))

    run(tmp_path, FakeVoice(), progress=progress, settings=JobSettings(chapters=(0, 1, 2)))
    ((reported, found),) = seen
    assert set(reported) <= set(found)
    assert reported == ((0, 1) if record else ())


# ---- the made-with note on a resume (#1073) ------------------------------------------------


def resumed_after_an_update(
    book: Growing, monkeypatch: pytest.MonkeyPatch, voice: FakeVoice
) -> dict[str, Any]:
    """Resume the paused job in the next run of sci2audio, a newer version, with `voice`."""
    paused = book.stop()
    assert paused["state"] == "cancelled"
    monkeypatch.setattr("sci2audio.web.tasks.__version__", "99.0")
    app = create_app(book.config, voice=lambda models_dir: voice.source())
    client = program(app, book.config)
    body = {
        "kind": "audio",
        "document": book.doc,
        "settings": paused["settings"],
        "overwrite": paused["overwrite"],
    }
    answer = client.post("/api/v1/jobs", json=body)
    assert answer.status_code == 202, answer.text
    return wait(client, answer.json()["id"])


def test_a_resume_whose_voice_fails_to_load_leaves_the_earlier_note_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The chapters reported while the voice loads are the earlier run's, so the note of
    what the book is made with stays the earlier run's too: this run made none of them.
    The making card still offers them from the voice-loading step (#1065). Held inside
    chapter 2, the earlier run left chapter 1 playable and chapter 3 still to speak."""
    book = start_growing(tmp_path, ready=1, gate_text="We measured it twice.")
    note = (book.work / WEB_RECORD).read_bytes()
    assert json.loads(note)["made"]["sci2audio"] != "99.0"
    voice = FakeVoice(fail_to_make=EngineError("the model file is damaged"))
    failed = resumed_after_an_update(book, monkeypatch, voice)
    assert failed["state"] == "failed"
    assert failed["progress"]["phase"] == "loading-voice"
    assert failed["progress"]["playable"] == [0]
    assert (book.work / WEB_RECORD).read_bytes() == note


def test_a_resume_notes_its_version_once_its_first_chapter_is_playable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The resume takes chapter 1 as the earlier run left it, and notes what it makes the
    book with only once chapter 2, the first it writes itself, is playable."""
    book = start_growing(tmp_path, ready=1, gate_text="We measured it twice.")
    earlier = audiobook_of(book.work, book.doc, []).look.made  # the web record's note
    assert earlier is not None
    noted: list[tuple[Made, list[int]]] = []
    write = player.write_record

    def noting(work: Path, document_id: str, folder: Path, made: Any = None) -> None:
        if made is not None:
            chapters = read_record(work)
            noted.append((made, [c.index for c in chapters.chapters] if chapters else []))
        write(work, document_id, folder, made)

    monkeypatch.setattr("sci2audio.web.audiobook.write_record", noting)
    done = resumed_after_an_update(book, monkeypatch, FakeVoice())
    assert done["state"] == "done", done["error"]
    assert noted == [(replace(earlier, plugins=frozenset(), version="99.0"), [0, 1])]
