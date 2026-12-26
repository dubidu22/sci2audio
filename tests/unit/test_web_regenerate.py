"""An audiobook made again in place with the settings it was made with (#2349, #2344),
through `POST /api/v1/jobs` with `regenerate: true`: what it is made with and where, what it
refuses, a stop and its Resume, and the person's own files. With the fake voice and the real
ffmpeg on a few seconds of audio (D-118); which settings and which refusal are decided in
`app.regenerate`, tested over plain values in `test_app_regenerate.py`."""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import pytest
from audio_fakes import FakeVoice
from audiobook_builder import command_line
from cli_helpers import Cli
from epub_maker import make_epub
from pdf_maker import Text, make_pdf
from test_app_chapter_match import run_together
from test_captures_pinned import entry, write_captures
from test_web_ai import BOOK, Server
from test_web_listen_growing import three_chapters
from test_web_player import player_data, work_of
from test_web_position import heard
from web_helpers import (
    book_folder,
    make_config,
    offline,  # noqa: F401 - fixture
    program,
    upload,
    voices_installed,  # noqa: F401 - fixture
    wait,
)

from sci2audio import __version__
from sci2audio.app import audio, regenerate
from sci2audio.app.audiobook import Bounds, Position, book_key
from sci2audio.app.choices import CHOICES_FILE
from sci2audio.app.chooser import DeciderSource
from sci2audio.app.playable import read_record, settings_key
from sci2audio.app.playable import write_record as write_chapters
from sci2audio.extraction.markup import PageReader
from sci2audio.layout import tagged
from sci2audio.web import audiobook as web_audiobook
from sci2audio.web import create_app, player, tasks
from sci2audio.web.audiobook import Audiobook, audiobook_of
from sci2audio.web.jobs import JobRecord
from sci2audio.web.player import POSITION, REGENERATE, write_position, write_record
from sci2audio.web.project import PROJECT, audiobook_folder, read_project

pytestmark = pytest.mark.usefixtures("offline", "voices_installed")

OLDER = "1.4.9"
FIRST = "Introduction"  # what is read first: nothing is written while the voice is at it
INTRODUCTION = "Things happen and more."  # a sentence of the first chapter
METHODS = "We measured it twice."  # one of the second
RESULTS = "It worked well."  # one of the third
OWN = "my notes.txt"
# a person's captures: of a sentence the book has, and of one it has not
CAPTURES = [
    entry(
        "00000000000000a1", "note", {"block": 1, "start": 0, "end": 22, "text": "Things"}, "Ask."
    ),
    entry("00000000000000a2", "mark", {"block": 0, "start": 0, "end": 11, "text": "Not in here"}),
]


@dataclass
class Shelf:
    """A server over folders in `root` with one three-chapter PDF and a fake voice that
    waits at the sentence `held` until `gate` is set."""

    root: Path
    doc: str = ""  # a new server on the folders of one that had this document
    paper: bytes = field(default_factory=three_chapters)
    name: str = "paper.pdf"
    held: str = ""
    reached: threading.Event = field(default_factory=threading.Event)
    gate: threading.Event = field(default_factory=threading.Event)

    def __post_init__(self) -> None:
        self.voice = FakeVoice(on_speak=self._at_gate)
        self.config = make_config(self.root)
        self.client = program(
            create_app(self.config, voice=lambda models_dir: self.voice.source()), self.config
        )
        self.doc = self.doc or str(upload(self.client, self.paper, self.name)["id"])
        self.work = work_of(self.config, self.doc)

    def _at_gate(self, text: str) -> None:
        if self.held and self.held in text:
            self.reached.set()
            assert self.gate.wait(60)

    @property
    def folder(self) -> Path:
        return book_folder(self.config.output_folder)

    def post(self, **body: Any) -> Any:
        return self.client.post(
            "/api/v1/jobs", json={"kind": "audio", "document": self.doc, **body}
        )

    def start(self, **body: Any) -> str:
        answer = self.post(**body)
        assert answer.status_code == 202, answer.text
        return str(answer.json()["id"])

    def made(self, version: str = __version__, **settings: Any) -> None:
        """The audiobook, made by `version` with `settings` as the job's choices."""
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(audio, "__version__", version)
            patch.setattr(tasks, "__version__", version)
            done = wait(self.client, self.start(settings=settings))
        assert done["state"] == "done", done["error"]

    def regenerated(self, **body: Any) -> dict[str, Any]:
        done = wait(self.client, self.start(regenerate=True, **body))
        assert done["state"] == "done", done["error"]
        return done

    def sounds_otherwise(self) -> None:
        """Another version of the voice, so every file made from now on has other bytes."""
        self.voice.version, self.voice.samples_per_character = "fake-2", 20

    def speaks_again(self) -> None:
        """The chunks spoken are gone, so the same voice reads every sentence again."""
        shutil.rmtree(self.work / "chunks")

    def saved(self, **changes: Any) -> None:
        """Settings changed on the settings page."""
        now = self.client.get("/api/v1/settings").json()["settings"]
        answer = self.client.put("/api/v1/settings", json={**now, **changes})
        assert answer.status_code == 200, answer.text

    def record(self) -> dict[str, Any]:
        return dict(json.loads((self.work / "audio.json").read_text(encoding="utf-8")))

    def rewrite(self, change: Callable[[dict[str, Any]], Any]) -> None:
        """`audio.json` as another version wrote it."""
        data = self.record()
        change(data)
        (self.work / "audio.json").write_text(json.dumps(data), encoding="utf-8")

    def captured(self) -> bytes:
        """The person's captures, in a layout sci2audio never writes."""
        return write_captures(self.work, self.doc, CAPTURES)

    def captures(self) -> bytes:
        return (self.work / "captures.json").read_bytes()

    # -- the listening position (#2350)

    def stopped(self, at: str = METHODS, **body: Any) -> dict[str, Any]:
        """An audio job cancelled while the voice reads the sentence `at`, with the chapters
        before its chapter made."""
        self.held = at
        self.reached.clear()
        self.gate.clear()
        job = self.start(**body)
        assert self.reached.wait(60)
        assert self.client.post(f"/api/v1/jobs/{job}/cancel").status_code == 202
        self.gate.set()
        ended = wait(self.client, job)
        self.held = ""
        assert ended["state"] == "cancelled", ended["error"]
        return ended

    def page(self) -> str:
        answer = self.client.get(f"/documents/{self.doc}/listen")
        assert answer.status_code == 200, answer.text
        return str(answer.text)

    def stamp(self) -> str:
        return str(player_data(self.page())["audiobook"])

    def book(self, folder: Path | None = None) -> Audiobook:
        return audiobook_of(self.work, self.doc, [folder or self.folder])

    def within(self, text: str, book: Audiobook | None = None) -> tuple[Position, Position]:
        """Where the sentence `text` starts and its middle, in the audiobook now."""
        sentences = (book or self.book()).sentences
        assert sentences is not None
        blocks, starts = sentences.document.blocks, Bounds.of(sentences.readalong).starts
        chunk = next(
            c
            for c in sentences.readalong.chunks
            if blocks[c.span.block].text[c.span.start : c.span.end] == text
        )

        def at(time: float) -> Position:
            index = (book or self.book()).index_at(chunk.chapter)
            return Position(chunk.chapter, time, index, time - starts[chunk.chapter])

        return at(chunk.start), at((chunk.start + chunk.end) / 2)

    def save(self, position: Position, stamp: str) -> Any:
        """The player's save of `position` from a page drawn with `stamp`."""
        body = {"chapter": position.chapter, "time": position.time, "audiobook": stamp}
        return self.client.post(f"/api/v1/documents/{self.doc}/position", json=body)

    def listened(self, text: str = METHODS) -> bytes:
        """The person stopped in the sentence `text`, as the player keeps it."""
        answer = self.save(self.within(text)[1], self.stamp())
        assert answer.status_code == 204, answer.text
        return self.position()

    def position(self) -> bytes:
        return (self.work / POSITION).read_bytes()

    def kept(self) -> dict[str, Any] | None:
        path = self.work / POSITION
        return dict(json.loads(path.read_text(encoding="utf-8"))) if path.exists() else None

    def waiting(self) -> dict[str, Any] | None:
        """What an unfinished Regenerate keeps of the old book."""
        path = self.work / REGENERATE
        return dict(json.loads(path.read_text(encoding="utf-8"))) if path.exists() else None


def files(*folders: Path) -> dict[str, bytes]:
    return {str(p): p.read_bytes() for f in folders for p in sorted(f.rglob("*")) if p.is_file()}


def running(monkeypatch: pytest.MonkeyPatch, version: str) -> None:
    """The version of sci2audio that runs, where the job and the function read it."""
    for module in (audio, tasks, regenerate, web_audiobook):
        monkeypatch.setattr(module, "__version__", version)


# ---- what is made, and where -----------------------------------------------------------------


def test_a_book_is_made_again_in_its_folder_with_its_own_settings(tmp_path: Path) -> None:
    """Its settings, output settings and planned chapters, into the folder it is in though
    the saved output folder is another now; nothing of the body is used (#2344 decisions 4,
    5), and the person's own file stays."""
    shelf = Shelf(tmp_path)
    shelf.made(OLDER, speed=1.2, voice="bm_george", chapters=[0, 2], letter_pace="slower")
    record = read_record(shelf.work)
    assert record is not None
    assert record.made is not None
    made = {**record.made, "output": {**record.made["output"], "m4b": True, "chapter_pause": 3.0}}
    write_chapters(shelf.work, replace(record, made=made, settings=settings_key(made)))
    (shelf.folder / OWN).write_bytes(b"mine")
    captures = shelf.captured()
    before = {p.name for p in shelf.folder.iterdir()}
    moved = tmp_path / "another output"
    shelf.saved(speed=0.8, output_folder=str(moved))
    done = shelf.regenerated(
        settings={"speed": 2.0, "chapters": [1], "output_folder": str(tmp_path / "third")},
        overwrite=False,
        keep_settings=True,
    )
    settings = shelf.record()["settings"]
    assert (settings["speed"], settings["letter_pace"]) == (1.2, "slower")
    assert (settings["chapters"], settings["voice"]) == ([0, 2], "bm_george")
    assert shelf.record()["sci2audio"] == __version__
    again = read_record(shelf.work)
    assert again is not None
    assert again.made is not None
    assert again.made["output"] == made["output"]
    assert {p.name for p in shelf.folder.iterdir()} == before | {"paper.m4b"}
    assert (shelf.folder / OWN).read_bytes() == b"mine"
    assert shelf.captures() == captures
    assert not moved.exists()
    assert not (tmp_path / "third").exists()
    assert {f["folder"] for f in done["files"]} == {str(shelf.folder)}
    # what the job says of itself: the settings it ran with, and that it replaced the book
    assert (done["regenerate"], done["overwrite"], done["keep_settings"]) == (True, True, False)
    assert done["settings"]["speed"] == 1.2
    assert done["settings"]["output_folder"] == str(shelf.config.output_folder)
    # nothing is said of captures or the position (#2344 decision 10)
    assert not [k for k in done["progress"] if "capture" in k or "position" in k]


def test_a_book_in_the_shared_output_folder_gets_a_folder_of_its_own(tmp_path: Path) -> None:
    """Made before 1.4.0, its files are in the output folder itself, beside other
    documents' (D-749): they all stay, and the new book goes where Replace puts it."""
    shelf = Shelf(tmp_path)
    shelf.made(OLDER, speed=1.2)
    shared = shelf.config.output_folder
    for path in shelf.folder.iterdir():
        path.rename(shared / path.name)
    shelf.folder.rmdir()
    (shelf.work / PROJECT).unlink()
    write_record(shelf.work, shelf.doc, shared)
    (shared / "Another paper - 01 Start.mp3").write_bytes(b"another document's")
    before = {p.name: p.read_bytes() for p in shared.iterdir()}
    assert player_data(shelf.client.get(f"/documents/{shelf.doc}/listen").text)["chunks"]
    shelf.regenerated()
    assert {p.name: p.read_bytes() for p in shared.iterdir() if p.is_file()} == before
    assert {p.name for p in shelf.folder.iterdir()} == set(before) - {
        "Another paper - 01 Start.mp3"
    }
    assert shelf.record()["settings"]["speed"] == 1.2


def test_a_folder_replaced_by_a_link_is_not_written_into(tmp_path: Path) -> None:
    """The project's folder is a link to somewhere else now: those files stay as they are."""
    from project_helpers import can_link

    if not can_link(tmp_path):
        pytest.skip("this system makes no links here")
    shelf = Shelf(tmp_path)
    shelf.made(OLDER)
    elsewhere = tmp_path / "elsewhere"
    shelf.folder.rename(elsewhere)
    shelf.folder.symlink_to(elsewhere, target_is_directory=True)
    before = files(elsewhere)
    shelf.sounds_otherwise()
    shelf.regenerated()
    assert files(elsewhere) == before


def test_the_folder_the_book_is_in_is_taken_not_a_newer_one_of_the_project(
    tmp_path: Path,
) -> None:
    """The folder was away, a file in its place, while a job ran and stopped, so that job
    made `paper (2)`; now it is back, and the book is in the older one of the two."""
    shelf = Shelf(tmp_path)
    shelf.made(OLDER)
    away = tmp_path / "away"
    shelf.folder.rename(away)
    shelf.folder.write_bytes(b"")
    newer = audiobook_folder(shelf.work, shelf.doc, "paper.pdf", shelf.config.output_folder)
    shelf.folder.unlink()
    away.rename(shelf.folder)
    assert newer != shelf.folder
    before = files(shelf.folder)
    shelf.sounds_otherwise()
    shelf.regenerated()
    after = files(shelf.folder)
    assert after.keys() == before.keys()
    assert not [name for name in after if after[name] == before[name]]
    assert files(newer) == {}


# ---- a setting the book's record lacks ---------------------------------------------------------


def test_a_book_of_the_running_version_keeps_what_it_left_at_its_default(tmp_path: Path) -> None:
    shelf = Shelf(tmp_path)
    shelf.made()
    assert "acronym_full_uses" not in shelf.record()["settings"]
    shelf.saved(acronym_full_uses=3, acronym_scope="audiobook", ai=True)
    shelf.regenerated()
    settings = shelf.record()["settings"]
    assert not {"acronym_full_uses", "acronym_scope", "ai", "ai_model"} & set(settings)


def test_a_stopped_regenerate_keeps_the_defaults_whatever_is_saved_since(tmp_path: Path) -> None:
    """#2410 for a Regenerate: stopped and resumed with other settings saved each time, the
    book's own are read from its record, and the board names them at their defaults too."""
    shelf = Shelf(tmp_path)
    shelf.made()
    shelf.speaks_again()
    shelf.saved(acronym_full_uses=3, acronym_scope="audiobook", ai=True)
    paused = shelf.stopped(regenerate=True)
    shelf.saved(acronym_full_uses=5)
    done = resumed(shelf, paused)
    own = {"acronym_full_uses": 1, "acronym_scope": "chapter", "ai": False}
    for job in (paused, done):
        assert {name: job["settings"][name] for name in own} == own
    assert not {*own, "ai_model"} & set(shelf.record()["settings"])


def test_a_book_made_before_a_setting_is_made_with_the_saved_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """1.5.0 is the last release without the acronym settings."""
    shelf = Shelf(tmp_path)
    shelf.made("1.5.0")
    shelf.saved(acronym_full_uses=3, acronym_scope="audiobook")
    running(monkeypatch, "1.6.0")
    shelf.regenerated()
    settings = shelf.record()["settings"]
    assert (settings["acronym_full_uses"], settings["acronym_scope"]) == (3, "audiobook")
    # its own record says so now: the next one takes it from there, not the saved one
    shelf.saved(acronym_full_uses=5)
    shelf.regenerated()
    assert shelf.record()["settings"]["acronym_full_uses"] == 3


def test_a_book_of_1_4_1_is_made_again_from_its_audio_json(tmp_path: Path) -> None:
    """1.4.1 kept no chapter record: the settings are those `audio.json` names, the files
    those kinds it names, and what it does not say is the saved value."""
    shelf = Shelf(tmp_path)
    choices = {"language": "en-GB", "voice": "bm_george", "speed": 1.3, "letter_pace": "slowest"}
    shelf.made("1.4.1", **choices, switched_off=["links"], chapters=[2, 0])
    readalong = next(shelf.folder.glob("*.readalong.json"))
    data = json.loads(readalong.read_text(encoding="utf-8"))
    data["m4b"] = "paper.m4b"  # 1.4.1's job wrote the M4B too
    readalong.write_text(json.dumps(data), encoding="utf-8")
    (shelf.folder / "paper.m4b").write_bytes(b"an old M4B")
    shelf.rewrite(lambda record: record["files"].update(m4b="paper.m4b"))
    (shelf.work / "chapters.json").unlink()
    shutil.rmtree(shelf.work / "spoken")
    shelf.saved(speed=0.7, acronym_full_uses=4, subtitles=True)
    shelf.regenerated()
    record = shelf.record()
    expected = {**choices, "switched_off": ["links"], "chapters": [2, 0]}
    assert {k: record["settings"][k] for k in expected} == expected
    assert record["settings"]["acronym_full_uses"] == 4
    assert record["files"]["m4b"] == "paper.m4b"
    assert (shelf.folder / "paper.m4b").read_bytes() != b"an old M4B"
    assert len(record["files"]["mp3"]) == 2
    assert record["files"]["subtitles"]


# ---- the refusals -----------------------------------------------------------------------------


def _unreadable(shelf: Shelf) -> None:
    record = read_record(shelf.work)
    assert record is not None
    made = {**(record.made or {}), "settings": ["speed"]}
    write_chapters(shelf.work, replace(record, made=made, settings=settings_key(made)))
    shelf.rewrite(lambda data: data["settings"].update(speed="fast"))


@pytest.mark.parametrize(
    ("change", "kind"),
    [
        (lambda s: s.rewrite(lambda d: d.update(sci2audio="999.0.0")), "newer-audiobook"),
        (lambda s: s.rewrite(lambda d: d.update(sci2audio="unknown")), "newer-audiobook"),
        (lambda s: s.folder.rename(s.folder.with_name("moved")), "no-audiobook"),
        (_unreadable, "settings-unreadable"),
        (lambda s: s.rewrite(lambda d: d.update(version=2)), "settings-unreadable"),
    ],
    ids=["newer", "no-version", "no-folder", "settings", "a-later-record"],
)
def test_a_refused_book_starts_no_job_and_changes_no_file(
    tmp_path: Path, change: Any, kind: str
) -> None:
    shelf = Shelf(tmp_path)
    shelf.made()
    shelf.captured()
    change(shelf)
    before = files(shelf.work, shelf.config.output_folder)
    jobs = len(shelf.client.get("/api/v1/jobs").json())
    answer = shelf.post(regenerate=True, overwrite=True)
    assert (answer.status_code, answer.json()["error"]) == (409, kind), answer.text
    assert len(shelf.client.get("/api/v1/jobs").json()) == jobs
    assert files(shelf.work, shelf.config.output_folder) == before


def test_a_document_never_made_has_no_audiobook_to_make_again(tmp_path: Path) -> None:
    answer = Shelf(tmp_path).post(regenerate=True)
    assert (answer.status_code, answer.json()["error"]) == (409, "no-audiobook")


def test_a_command_line_book_is_refused(tmp_path: Path) -> None:
    job, _source, _cli = command_line(tmp_path)
    config = make_config(tmp_path / "server", outside=(job,))
    client = program(create_app(config), config)
    before = files(job.work, job.folder)
    body = {"kind": "audio", "document": job.id, "regenerate": True}
    answer = client.post("/api/v1/jobs", json=body)
    assert (answer.status_code, answer.json()["error"]) == (409, "command-line-audiobook")
    assert client.get("/api/v1/jobs").json() == []
    assert files(job.work, job.folder) == before


def test_a_running_job_and_an_unknown_document_answer_as_for_any_job(tmp_path: Path) -> None:
    shelf = Shelf(tmp_path)
    unknown = shelf.client.post(
        "/api/v1/jobs", json={"kind": "audio", "document": "0" * 16, "regenerate": True}
    )
    assert (unknown.status_code, unknown.json()["error"]) == (404, "not-found")
    shelf.held = INTRODUCTION
    job = shelf.start()
    assert shelf.reached.wait(60)
    # its own job is making the book: that is the answer, not that there is no book yet
    answer = shelf.post(regenerate=True)
    shelf.gate.set()
    wait(shelf.client, job)
    assert (answer.status_code, answer.json()["error"]) == (409, "busy")


# ---- a stop and its Resume ---------------------------------------------------------------------


def resumed(shelf: Shelf, paused: dict[str, Any]) -> dict[str, Any]:
    """Resume as the card sends it: the job's own settings and choices (app.js)."""
    return shelf.regenerated(
        settings=paused["settings"],
        overwrite=paused["overwrite"],
        keep_settings=paused["keep_settings"],
    )


def test_a_stopped_regenerate_is_finished_with_the_settings_it_started_with(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Stopped in its second chapter it leaves a partly new book. Resume takes the settings
    from that book's chapter record, not today's saved ones; the person's captures and a
    file of their own in the folder stay byte for byte throughout."""
    shelf = Shelf(tmp_path)
    shelf.made("1.5.0", speed=1.2, chapters=[0, 1])
    captures = shelf.captured()
    (shelf.folder / OWN).write_bytes(b"mine")
    names = {p.name for p in shelf.folder.iterdir()}
    running(monkeypatch, "1.6.0")
    shelf.voice.version = "fake-2"  # every sentence is spoken again
    shelf.saved(acronym_full_uses=3)
    shelf.held = METHODS
    job = shelf.start(regenerate=True)
    assert shelf.reached.wait(60)
    assert shelf.client.post(f"/api/v1/jobs/{job}/cancel").status_code == 202
    shelf.gate.set()
    paused = wait(shelf.client, job)
    assert (paused["state"], paused["regenerate"]) == ("cancelled", True)
    assert len(paused["progress"]["playable"]) == 1
    assert not (shelf.work / "audio.json").exists()  # partly new (D-119)
    assert (shelf.captures(), (shelf.folder / OWN).read_bytes()) == (captures, b"mine")
    shelf.saved(acronym_full_uses=5, speed=0.8)
    resumed(shelf, paused)
    settings = shelf.record()["settings"]
    assert (settings["speed"], settings["chapters"]) == (1.2, [0, 1])
    assert settings["acronym_full_uses"] == 3
    assert {p.name for p in shelf.folder.iterdir()} == names
    assert (shelf.captures(), (shelf.folder / OWN).read_bytes()) == (captures, b"mine")


def test_a_regenerate_stopped_while_its_first_chapter_is_written_is_finished_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its first file took the old records with it (D-119), and no chapter is recorded yet,
    so no book is found: Resume goes on in the folder it was being made in all the same."""
    shelf = Shelf(tmp_path)
    shelf.made(OLDER, speed=1.2)
    shelf.saved(output_folder=str(tmp_path / "another output"))
    names = {p.name for p in shelf.folder.iterdir()}
    add = audio._Chapters._add

    def stopped(*args: Any, **kwargs: Any) -> Any:
        args[0]._writer()  # the old records are gone, the chapter's files not written
        raise audio.JobCancelledError("the job was cancelled")

    monkeypatch.setattr(audio._Chapters, "_add", stopped)
    paused = wait(shelf.client, shelf.start(regenerate=True))
    assert paused["state"] == "cancelled"
    record = read_record(shelf.work)
    assert record is not None
    assert (record.complete, record.chapters) == (False, ())
    assert not (shelf.work / "audio.json").exists()
    monkeypatch.setattr(audio._Chapters, "_add", add)
    resumed(shelf, paused)
    assert shelf.record()["settings"]["speed"] == 1.2
    assert {p.name for p in shelf.folder.iterdir()} == names


# ---- a version that finds the document's chapters differently (#2396) --------------------------

CONCLUSION = "We are done with it."


def four_chapters() -> bytes:
    lines = [("Introduction", INTRODUCTION), ("Methods", METHODS)]
    lines += [("Results", RESULTS), ("Conclusion", CONCLUSION)]
    parts = []
    for n, (title, sentence) in enumerate(lines):
        parts.append(Text(title, 72, 80 + 60 * n, size=14))
        parts.append(Text(sentence, 72, 100 + 60 * n, size=11))
    return make_pdf(parts)


@contextmanager
def finding(**titles: str) -> Iterator[None]:
    """A version that finds the headings named here under another title, "" not at all."""
    read = audio.read_document

    def reading(*args: Any, **kwargs: Any) -> Any:
        document = read(*args, **kwargs)
        named = [(titles.get(s.title, s.title), s) for s in document.sections]
        return replace(document, sections=tuple(replace(s, title=t) for t, s in named if t))

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(audio, "read_document", reading)
        yield


def chapter_titles(shelf: Shelf) -> list[str]:
    """The chapters the book reads, in its order."""
    record = read_record(shelf.work)
    assert record is not None
    assert [c.index for c in record.chapters] == list(record.planned)
    return [c.title for c in record.chapters]


def test_a_heading_found_before_the_planned_chapters_moves_them_and_the_position(
    tmp_path: Path,
) -> None:
    """The indices the record holds name other chapters now: "Methods" would be made, which
    the person left out then as a part of the introduction, and "Conclusion" lost."""
    for gone in (False, True):
        shelf = Shelf(tmp_path / str(gone), paper=four_chapters())
        with finding(Methods=""):
            shelf.made(OLDER, chapters=[1, 2])
        assert chapter_titles(shelf) == ["Results", "Conclusion"]
        shelf.listened(CONCLUSION)
        kept = shelf.kept()
        assert kept is not None
        assert kept["index"] == 2
        if gone:
            without_its_sentence(shelf, CONCLUSION)
        shelf.sounds_otherwise()
        spoken = len(shelf.voice.texts)
        done = shelf.regenerated()
        assert chapter_titles(shelf) == ["Results", "Conclusion"]
        assert shelf.record()["settings"]["chapters"] == [2, 3]
        assert not [text for text in shelf.voice.texts[spoken:] if METHODS in text]
        told, now = done["progress"]["position"], shelf.kept()
        assert (told["placed"], told["index"]) == ("chapter" if gone else "sentence", 3)
        assert now is not None
        assert (now["chapter"], now["index"]) == (1, 3)


def test_a_position_keeps_its_chapter_over_a_stop_and_yet_another_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its index is the old book's until the new one is whole, whatever the runs between
    called its chapter."""
    shelf = Shelf(tmp_path, paper=four_chapters())
    with finding(Introduction="Preface", Methods=""):
        shelf.made(OLDER, chapters=[1, 2])
    shelf.listened(CONCLUSION)
    without_its_sentence(shelf, CONCLUSION)
    shelf.sounds_otherwise()
    running(monkeypatch, "1.6.0")
    with finding(Introduction="Preface"):
        shelf.stopped(CONCLUSION, regenerate=True)
    record = read_record(shelf.work)
    assert record is not None
    assert record.planned == (2, 3)
    assert shelf.waiting() is not None
    running(monkeypatch, "1.7.0")
    shelf.voice.version = "fake-3"
    with finding(Methods=""):
        assert shelf.regenerated()["progress"]["position"]["placed"] == "chapter"
    assert chapter_titles(shelf) == ["Results", "Conclusion"]
    now = shelf.kept()
    assert now is not None
    assert now["index"] == 2


# ---- the old book's files under other names (#2407) ---------------------------------------------

OLD_RESULTS, OLD_CONCLUSION = "paper - 02 Results.mp3", "paper - 03 Conclusion.mp3"
NEW_BOOK = {"paper - 03 Results.mp3", "paper - 04 Conclusion.mp3", "paper.readalong.json"}


def renumbered(root: Path) -> Shelf:
    """An older version's book of two chapters whose numbers are others now, with a file of
    the person's own beside it."""
    shelf = Shelf(root, paper=four_chapters())
    with finding(Methods=""):
        shelf.made(OLDER, chapters=[1, 2])
    assert {OLD_RESULTS, OLD_CONCLUSION} < {p.name for p in shelf.folder.iterdir()}
    (shelf.folder / OWN).write_bytes(b"mine")
    return shelf


def recorded(shelf: Shelf) -> set[str]:
    """The files the project's record will delete with the project (D-750)."""
    project = read_project(shelf.work, shelf.doc)
    assert project is not None
    return {f.name for audiobook in project.audiobooks for f in audiobook.files}


@pytest.mark.parametrize("replacing", [False, True], ids=["Regenerate", "Replace"])
@pytest.mark.parametrize("other_voice", [False, True], ids=["same voice", "another voice"])
def test_the_old_files_of_renumbered_chapters_go_and_the_persons_stay(
    tmp_path: Path, replacing: bool, other_voice: bool
) -> None:
    shelf = renumbered(tmp_path)
    captures = shelf.captured()
    if other_voice:
        shelf.sounds_otherwise()
    if replacing:
        done = wait(shelf.client, shelf.start(settings={"chapters": [2, 3]}, overwrite=True))
        assert done["state"] == "done", done["error"]
    else:
        done = shelf.regenerated()
    assert {p.name for p in shelf.folder.iterdir()} == NEW_BOOK | {OWN}
    assert (shelf.folder / OWN).read_bytes() == b"mine"
    assert shelf.captures() == captures
    assert "stayed" not in done["progress"]
    assert recorded(shelf) == NEW_BOOK
    (shelf.folder / OWN).unlink()
    answer = shelf.client.delete(f"/api/v1/documents/{shelf.doc}?keep_audiobook=false")
    assert answer.status_code == 200, answer.text
    assert answer.json()["kept"] == []
    assert not shelf.folder.exists()


def test_a_stopped_regenerate_deletes_nothing_and_resume_cleans_up(tmp_path: Path) -> None:
    shelf = renumbered(tmp_path)
    before = files(shelf.folder)
    shelf.sounds_otherwise()
    paused = shelf.stopped(CONCLUSION, regenerate=True)
    now = files(shelf.folder)
    old = [str(shelf.folder / name) for name in (OLD_RESULTS, OLD_CONCLUSION, OWN)]
    assert [now[path] for path in old] == [before[path] for path in old]
    resumed(shelf, paused)
    assert {p.name for p in shelf.folder.iterdir()} == NEW_BOOK | {OWN}


def test_an_old_file_that_cannot_be_deleted_is_told_and_goes_with_the_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Held open by another program, which Windows refuses to delete; elsewhere the refusal
    is patched in."""
    shelf = renumbered(tmp_path)
    real = os.unlink

    def unlink(path: Any, *args: Any, **kwargs: Any) -> None:
        if Path(path).name == OLD_RESULTS:
            raise PermissionError(13, "The process cannot access the file", str(path))
        real(path, *args, **kwargs)

    with (shelf.folder / OLD_RESULTS).open("rb"), monkeypatch.context() as patch:
        if os.name != "nt":
            patch.setattr(os, "unlink", unlink)
        done = shelf.regenerated()
    assert done["progress"]["stayed"] == [OLD_RESULTS]
    assert {p.name for p in shelf.folder.iterdir()} == NEW_BOOK | {OWN, OLD_RESULTS}
    for language, said in (
        ("en", "1 file of the old audiobook could not be deleted"),
        ("de", "1 Datei des alten H\u00f6rbuchs lie\u00df sich nicht l\u00f6schen"),
    ):
        shelf.client.cookies.set("sci2audio-language", language)
        card = shelf.client.get(f"/jobs/{done['id']}").text.split('id="job-stayed"')[1]
        told = card.split("</ul>")[0]
        assert said in told
        assert f"<li>{OLD_RESULTS}</li>" in told
    assert recorded(shelf) == NEW_BOOK | {OLD_RESULTS}
    answer = shelf.client.delete(f"/api/v1/documents/{shelf.doc}?keep_audiobook=false")
    assert answer.status_code == 200, answer.text
    assert [Path(k["path"]).name for k in answer.json()["kept"]] == [OWN]
    assert [p.name for p in shelf.folder.iterdir()] == [OWN]


# ---- the old files of a book made before 1.5.0 (#2451) ----------------------------------------

EVERY_NEW = {"paper - 01 Introduction.mp3", "paper - 02 Methods.mp3"} | NEW_BOOK


def before_150(root: Path) -> Shelf:
    """The book of `renumbered` as a version before 1.5.0 left it: no chapter record, only
    `audio.json` and the files the project's record noted."""
    shelf = renumbered(root)
    (shelf.work / "chapters.json").unlink()
    assert {OLD_RESULTS, OLD_CONCLUSION} < recorded(shelf)
    return shelf


def removed(shelf: Shelf) -> list[str]:
    """Remove the document with its audiobook: the names of what stayed."""
    answer = shelf.client.delete(f"/api/v1/documents/{shelf.doc}?keep_audiobook=false")
    assert answer.status_code == 200, answer.text
    return [Path(k["path"]).name for k in answer.json()["kept"]]


@pytest.mark.parametrize("other_voice", [False, True], ids=["same voice", "another voice"])
def test_a_book_before_150_made_with_every_chapter_leaves_no_old_file(
    tmp_path: Path, other_voice: bool
) -> None:
    shelf = before_150(tmp_path)
    if other_voice:
        shelf.sounds_otherwise()
    done = wait(shelf.client, shelf.start(settings={"chapters": [0, 1, 2, 3]}, overwrite=True))
    assert done["state"] == "done", done["error"]
    assert {p.name for p in shelf.folder.iterdir()} == EVERY_NEW | {OWN}
    assert (shelf.folder / OWN).read_bytes() == b"mine"
    assert "left" not in done["progress"]
    assert recorded(shelf) == EVERY_NEW
    assert removed(shelf) == [OWN]


@pytest.mark.parametrize("replacing", [False, True], ids=["Regenerate", "Replace"])
def test_a_book_before_150_made_with_some_chapters_keeps_its_old_files_and_says_so(
    tmp_path: Path, replacing: bool
) -> None:
    """Nothing says which chapter an old file holds; they go with the project."""
    shelf = before_150(tmp_path)
    shelf.sounds_otherwise()
    if replacing:
        done = wait(shelf.client, shelf.start(settings={"chapters": [2, 3]}, overwrite=True))
        assert done["state"] == "done", done["error"]
    else:
        done = shelf.regenerated()
    old = sorted([OLD_RESULTS, OLD_CONCLUSION])
    assert {p.name for p in shelf.folder.iterdir()} == NEW_BOOK | {OWN, *old}
    assert sorted(done["progress"]["left"]) == old
    assert "stayed" not in done["progress"]
    for language, said in (
        ("en", "2 files of the old audiobook are still in the folder"),
        ("de", "2 Dateien des alten H\u00f6rbuchs liegen noch im Ordner"),
    ):
        shelf.client.cookies.set("sci2audio-language", language)
        card = shelf.client.get(f"/jobs/{done['id']}").text.split('id="job-left"')[1]
        told = card.split("</ul>")[0]
        assert said in told
        assert all(f"<li>{name}</li>" in told for name in old)
    assert recorded(shelf) == NEW_BOOK | set(old)
    assert removed(shelf) == [OWN]


def test_a_stopped_run_of_a_book_before_150_deletes_nothing_and_its_resume_does(
    tmp_path: Path,
) -> None:
    shelf = before_150(tmp_path)
    before = files(shelf.folder)
    shelf.sounds_otherwise()
    every = {"chapters": [0, 1, 2, 3]}
    paused = shelf.stopped(CONCLUSION, settings=every, overwrite=True)
    now = files(shelf.folder)
    old = [str(shelf.folder / name) for name in (OLD_RESULTS, OLD_CONCLUSION, OWN)]
    assert [now[path] for path in old] == [before[path] for path in old]
    done = wait(shelf.client, shelf.start(settings=paused["settings"], overwrite=True))
    assert done["state"] == "done", done["error"]
    assert {p.name for p in shelf.folder.iterdir()} == EVERY_NEW | {OWN}


# ---- chapters that can't be found again (#2396) --------------------------------------------------


@pytest.mark.parametrize(
    ("then", "now"),
    [
        ({}, {"Results": ""}),  # a planned heading gone
        ({"Methods": ""}, {}),  # one found inside a planned chapter: its text would be lost
        # as many of that title as then, but the first is another chapter now
        (
            {"Conclusion": "Results"},
            {"Methods": "Results", "Results": "Methods", "Conclusion": "Results"},
        ),
    ],
    ids=["gone", "found inside", "a title that occurs twice"],
)
@pytest.mark.parametrize("partly_new", [False, True])
def test_chapters_found_otherwise_stop_the_job_before_anything_is_replaced(
    tmp_path: Path, then: dict[str, str], now: dict[str, str], partly_new: bool
) -> None:
    shelf = Shelf(tmp_path, paper=four_chapters())
    with finding(**then):
        shelf.made(OLDER)
        shelf.listened(INTRODUCTION)
        shelf.sounds_otherwise()
        if partly_new:
            shelf.stopped(CONCLUSION, regenerate=True)
    shelf.captured()
    (shelf.folder / OWN).write_bytes(b"mine")
    before, page = files(shelf.work, shelf.folder), shelf.page()
    assert ('id="resume"' in page) is not partly_new
    spoken = len(shelf.voice.texts)
    with finding(**now):
        ended = wait(shelf.client, shelf.start(regenerate=True))
    assert ended["state"] == "failed"
    assert ended["error"]["error"] == "chapters-differ"
    assert "make the audiobook anew from Prepare" in ended["error"]["message"]
    assert files(shelf.work, shelf.folder) == before
    assert len(shelf.voice.texts) == spoken
    assert player_data(shelf.page()) == player_data(page)
    assert ('id="resume"' in shelf.page()) is not partly_new
    # the same would happen again, so the card sends the person to a new Make below it
    card = shelf.client.get(f"/jobs/{ended['id']}").text.split('id="making"')[1]
    card = card.split("</section>")[0]
    assert "finds the document\u2019s chapters differently" in card
    assert "The audiobook is as it was" in card
    assert 'id="job-again"' not in card
    assert 'id="again-hint"' not in card
    assert 'id="cache-free"' in card
    with finding(**then):  # nothing is lost: the version that made it still makes it again
        shelf.regenerated()


def test_the_default_chapters_of_an_older_book_stay_those_it_read(tmp_path: Path) -> None:
    """A book made before 1.5.0 with the default choice: a heading this version finds in
    what was left out then is left out again, and so is one it no longer knows as the list
    of references."""
    shelf = Shelf(tmp_path, paper=four_chapters())
    with finding(Results="References", Conclusion=""):
        shelf.made("1.4.1")
    assert shelf.record()["settings"]["chapters"] is None
    (shelf.work / "chapters.json").unlink()
    shutil.rmtree(shelf.work / "spoken")
    with finding(Results="References"):
        shelf.regenerated()
    assert chapter_titles(shelf) == ["Introduction", "Methods"]
    assert shelf.record()["settings"]["chapters"] == [0, 1]


# ---- the voice and the AI chooser ----------------------------------------------------------------


def test_another_engine_version_speaks_every_sentence_again(tmp_path: Path) -> None:
    """The chunk key holds the engine version (#2344 decision 9)."""
    shelf = Shelf(tmp_path)
    shelf.made()
    spoken = len(shelf.voice.spoken)
    shelf.voice.version = "fake-2"
    progress = shelf.regenerated()["progress"]
    assert (progress["spoken"], progress["reused"]) == (spoken, 0)


def test_a_book_made_with_the_ai_chooser_takes_its_stored_answers_and_asks_nothing(
    tmp_path: Path,
) -> None:
    """Not even whether there is a key; `offline` blocks the network as well."""
    server = Server(tmp_path)
    client = server.client()
    found = client.post(
        "/api/v1/documents", files={"file": ("book.md", BOOK.encode(), "text/markdown")}
    )
    doc = str(found.json()["id"])
    body = {"kind": "audio", "document": doc, "settings": {"ai": True, "ai_limit": 1.0}}
    made = wait(client, client.post("/api/v1/jobs", json=body).json()["id"])
    assert made["state"] == "done", made["error"]
    work = server.work(doc)
    assert server.calls > 0
    stored = (work / CHOICES_FILE).read_bytes()
    script = [text for text, _, _ in server.voice.spoken]
    server.voice.spoken.clear()
    server.voice.version = "fake-2"
    asked: list[str] = []  # the job takes a source that raises as one without a key
    state = server.app.state.sci2audio
    state.decider = DeciderSource(
        make=lambda model: asked.append("make"),  # type: ignore[arg-type,return-value]
        available=lambda: bool(asked.append("available")),  # type: ignore[func-returns-value]
        missing=lambda: "",
        in_environment=lambda: True,
    )
    again = client.post("/api/v1/jobs", json={"kind": "audio", "document": doc, "regenerate": True})
    assert again.status_code == 202, again.text
    done = wait(client, again.json()["id"])
    assert done["state"] == "done", done["error"]
    settings = json.loads((work / "audio.json").read_text(encoding="utf-8"))["settings"]
    assert settings["ai"] is True
    assert asked == []
    assert [text for text, _, _ in server.voice.spoken] == script  # the answers are heard
    assert (work / CHOICES_FILE).read_bytes() == stored


def test_the_command_line_has_no_regenerate(tmp_path: Path) -> None:
    """Web only (#2344 decision 11)."""
    cli = Cli(tmp_path / "cli")
    for command in ("", "convert", "listen"):
        result = cli(*([command] if command else []), "--help")
        assert "regenerate" not in (result.out + result.err).lower()


# ---- the listening position (#2350, #2344 decisions 5 to 7) ----------------------------------


def older_and_heard(root: Path, text: str = METHODS, **settings: Any) -> Shelf:
    """A book an older version made, heard up to the sentence `text`; what is made from now
    on sounds otherwise, so its times are others."""
    shelf = Shelf(root)
    shelf.voice.samples_per_character = 200
    shelf.made(OLDER, **settings)
    shelf.listened(text)
    shelf.sounds_otherwise()
    shelf.voice.samples_per_character = 400
    return shelf


def kept_with_todays_key(root: Path) -> Shelf:
    """`older_and_heard`, the position kept before #2348 with the key of the settings alone,
    and the same voice from now on: nothing but the version of sci2audio changes."""
    shelf = older_and_heard(root)
    record, kept = read_record(shelf.work), shelf.kept()
    assert record is not None
    assert kept is not None
    kept["audiobook"] = book_key(record)
    (shelf.work / POSITION).write_text(json.dumps(kept), encoding="utf-8")
    shelf.voice.version = "fake-1"
    shelf.speaks_again()
    return shelf


def test_the_position_moves_to_the_start_of_its_sentence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The place is kept in `regenerate.json` before any other file is written, moved before
    the job says it is done, and Listen opened right then offers it."""
    shelf = older_and_heard(tmp_path)
    old, kept = shelf.stamp(), shelf.kept()
    captures = shelf.captured()
    before = files(shelf.work, shelf.config.output_folder)
    seen: dict[str, Any] = {}
    run, report = tasks.JobRunner.run_audio, JobRecord.report

    def starting(*args: Any, **kwargs: Any) -> Any:
        seen["waiting"] = shelf.waiting()
        now = files(shelf.work, shelf.config.output_folder)
        seen["written"] = {name for name in now if now[name] != before.get(name)}
        return run(*args, **kwargs)

    def reported(job: JobRecord, progress: dict[str, Any]) -> None:
        report(job, progress)
        if progress["phase"] == "done":
            seen.setdefault("page", shelf.page())

    monkeypatch.setattr(tasks.JobRunner, "run_audio", starting)
    monkeypatch.setattr(JobRecord, "report", reported)
    done = shelf.regenerated()
    assert kept is not None
    waiting = seen["waiting"]
    assert waiting["stamps"][0] == old
    assert waiting["anchor"]["text"] == METHODS
    assert (waiting["index"], waiting["within"]) == (kept["index"], kept["within"])
    assert seen["written"] == {str(shelf.work / REGENERATE)}
    start = shelf.within(METHODS)[0]
    assert start.time != kept["time"]
    assert shelf.kept() == {
        "format": "sci2audio-web-position",
        "version": 1,
        "document": shelf.doc,
        "audiobook": shelf.stamp(),
        "chapter": start.chapter,
        "time": start.time,
        "index": start.index,
        "within": start.within,
    }
    assert shelf.stamp() != old
    assert done["progress"]["position"] == {
        "placed": "sentence",
        "index": start.index,
        "within": start.within,
    }
    assert shelf.waiting() is None
    assert 'id="resume"' in seen["page"]
    assert f'data-time="{start.time}"' in seen["page"]
    assert shelf.captures() == captures


def without_its_sentence(shelf: Shelf, sentence: str = METHODS) -> None:
    """The old book's laid-out document read another sentence where the paper, laid out
    anew, has `sentence`."""
    path = shelf.work / "document.json"
    text = path.read_text(encoding="utf-8")
    assert sentence in text
    path.write_text(text.replace(sentence, "We weighed it thrice."[: len(sentence)]), "utf-8")


def test_a_position_whose_sentence_is_gone_lands_at_its_chapter_and_time(tmp_path: Path) -> None:
    shelf = older_and_heard(tmp_path)
    kept = shelf.kept()
    assert kept is not None
    without_its_sentence(shelf)
    done = shelf.regenerated()
    starts = Bounds.of(shelf.book().sentences.readalong).starts  # type: ignore[union-attr]
    now = shelf.kept()
    assert now is not None
    assert (now["chapter"], now["index"], now["within"]) == (1, 1, kept["within"])
    assert now["time"] == starts[1] + kept["within"]
    assert now["audiobook"] == shelf.stamp()
    place = {"placed": "chapter", "index": 1, "within": kept["within"]}
    assert done["progress"]["position"] == place
    assert 'id="resume"' in shelf.page()


def test_a_chapter_shorter_than_the_time_in_it_is_taken_from_its_start(tmp_path: Path) -> None:
    shelf = older_and_heard(tmp_path)
    without_its_sentence(shelf)
    shelf.voice.samples_per_character = 1  # a chapter of a fraction of its old length
    done = shelf.regenerated()
    starts = Bounds.of(shelf.book().sentences.readalong).starts  # type: ignore[union-attr]
    now = shelf.kept()
    assert now is not None
    assert (now["index"], now["within"], now["time"]) == (1, 0.0, starts[1])
    assert done["progress"]["position"] == {"placed": "chapter", "index": 1, "within": 0.0}


def test_a_position_of_a_chapter_the_book_has_no_longer_goes_to_the_start(tmp_path: Path) -> None:
    shelf = Shelf(tmp_path)
    shelf.made(OLDER, chapters=[0, 1])
    shelf.listened()
    kept = shelf.kept()
    assert kept is not None
    (shelf.work / POSITION).write_text(json.dumps({**kept, "index": 2}), encoding="utf-8")
    done = shelf.regenerated()
    assert done["progress"]["position"] == {"placed": "start", "index": 0, "within": 0.0}
    assert (shelf.kept(), shelf.waiting()) == (None, None)
    assert 'id="resume"' not in shelf.page()


def test_a_position_in_a_chapter_whose_file_is_gone_lands_in_it_made_again(tmp_path: Path) -> None:
    """A finished book that plays its other chapters (#1296): nothing says which sentence the
    person was in, but the chapter comes back."""
    shelf = older_and_heard(tmp_path)
    kept = shelf.kept()
    assert kept is not None
    next(shelf.folder.glob("*02*.mp3")).unlink()
    assert shelf.book().plays is not None
    done = shelf.regenerated()
    place = {"placed": "chapter", "index": 1, "within": kept["within"]}
    assert done["progress"]["position"] == place


def test_without_a_kept_position_nothing_is_moved_or_said(tmp_path: Path) -> None:
    """Also with a record of another audiobook there, which goes as by any Make (#153)."""
    shelf = Shelf(tmp_path)
    shelf.made(OLDER)
    write_position(shelf.work, shelf.doc, "f" * 16, Position(1, 3.0))
    shelf.held = INTRODUCTION
    shelf.sounds_otherwise()
    job = shelf.start(regenerate=True)
    assert shelf.reached.wait(60)
    waiting = shelf.waiting()
    shelf.gate.set()
    done = wait(shelf.client, job)
    assert waiting is not None
    assert waiting["stamps"]
    assert (waiting["anchor"], waiting["index"], waiting["within"]) == (None, None, None)
    assert "position" not in done["progress"]
    assert (shelf.kept(), shelf.waiting()) == (None, None)


def test_a_book_without_a_chapter_record_keeps_its_place_too(tmp_path: Path) -> None:
    """1.4.1 kept none, so its position holds no chapter index: the chapter is the one of the
    document its sentences are in. Its stamp is the read-along file's hash."""
    for gone, placed in ((False, "sentence"), (True, "chapter")):
        shelf = Shelf(tmp_path / placed)
        shelf.made("1.4.1", chapters=[1, 2])
        (shelf.work / "chapters.json").unlink()
        shutil.rmtree(shelf.work / "spoken")
        shelf.listened()
        kept = shelf.kept()
        assert kept is not None
        assert (kept["chapter"], "index" in kept) == (0, False)
        if gone:
            without_its_sentence(shelf)
        shelf.sounds_otherwise()
        done = shelf.regenerated()
        start = shelf.within(METHODS)[0]
        told = done["progress"]["position"]
        assert (told["placed"], told["index"]) == (placed, 1)
        assert told["within"] == (kept["time"] if gone else start.within)
        now = shelf.kept()
        assert now is not None
        assert (now["index"], now["within"]) == (1, told["within"])


def test_a_book_in_the_shared_output_folder_keeps_its_place(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The old book is read where it is, not in the folder the new one gets, and before that
    folder is written into the project's record."""
    shelf = older_and_heard(tmp_path)
    shared = shelf.config.output_folder
    for path in shelf.folder.iterdir():
        path.rename(shared / path.name)
    shelf.folder.rmdir()
    (shelf.work / PROJECT).unlink()
    write_record(shelf.work, shelf.doc, shared)
    seen: list[bool] = []

    def own_folder(*args: Any) -> Path:
        seen.append((shelf.work / REGENERATE).exists())
        return audiobook_folder(*args)

    monkeypatch.setattr(tasks, "audiobook_folder", own_folder)
    done = shelf.regenerated()
    assert seen == [True]
    assert done["progress"]["position"]["placed"] == "sentence"
    now, start = shelf.kept(), shelf.within(METHODS)[0]
    assert now is not None
    assert now["time"] == start.time


def test_an_unchanged_book_keeps_its_position_as_it_is(tmp_path: Path) -> None:
    """The same settings, voice and version: the new book has the old one's stamp."""
    shelf = Shelf(tmp_path)
    shelf.made()
    before, stamp = shelf.listened(), shelf.stamp()
    done = shelf.regenerated()
    assert shelf.stamp() == stamp
    assert shelf.position() == before
    assert "position" not in done["progress"]
    assert shelf.waiting() is None


def refused(answer: Any, kind: str = "other-audiobook") -> None:
    assert (answer.status_code, answer.json()["error"]) == (409, kind), answer.text


def capture(shelf: Shelf, stamp: str) -> Any:
    body = {"type": "mark", "chunk": 1, "audiobook": stamp, "text": ""}
    return shelf.client.post(f"/api/v1/documents/{shelf.doc}/captures", json=body)


@pytest.mark.parametrize("version", [OLDER, __version__])
def test_the_old_book_takes_no_save_while_it_is_made_again(tmp_path: Path, version: str) -> None:
    """A Listen page drawn for the old book, before the first file of the new one is written
    and after it; a capture only after it (#2466). The new book's own stamp counts from its
    first chapter on, also where it is the old one's (the running version's book): that save
    is kept, but it is short of the old place, which wins once the book is whole (#2464)."""
    shelf = Shelf(tmp_path)
    shelf.made(version)
    before, old = shelf.listened(), shelf.stamp()
    captures = shelf.captured()
    early = shelf.within(INTRODUCTION)[1]
    shelf.held = INTRODUCTION
    shelf.speaks_again()
    job = shelf.start(regenerate=True)
    assert shelf.reached.wait(60)
    assert (shelf.work / "audio.json").exists()  # the old book is whole yet
    # a capture is kept then (#2466, test_web_captures_api); the old book still plays, so the
    # refusal of its place does not say that it was made again (#2556)
    refused(shelf.save(early, old), "regenerating")
    assert 'id="resume"' not in shelf.page()
    shelf.reached.clear()
    shelf.held = METHODS
    gate, shelf.gate = shelf.gate, threading.Event()
    gate.set()
    assert shelf.reached.wait(60)
    assert not (shelf.work / "audio.json").exists()  # the first chapter is the new book's
    new = shelf.stamp()
    assert (new == old) is (version == __version__)
    if new != old:
        refused(shelf.save(early, old))
        refused(capture(shelf, old))
    assert (shelf.position(), shelf.captures()) == (before, captures)
    assert shelf.save(early, new).status_code == 204
    saved = shelf.position()
    assert saved != before
    assert 'id="resume"' in shelf.page()
    shelf.gate.set()
    done = wait(shelf.client, job)
    assert done["state"] == "done", done["error"]
    assert done["progress"]["position"]["placed"] == "sentence"
    now = shelf.kept()
    assert now is not None
    assert (now["audiobook"], now["time"]) == (shelf.stamp(), shelf.within(METHODS)[0].time)
    assert shelf.waiting() is None
    assert shelf.captures() == captures


RUNNING_OLD = (
    "This audiobook is being regenerated. Until its first new chapter is ready you hear the"
    " earlier one: captures made in it are kept, where you stop listening in it is not."
)
RUNNING = "This audiobook is being regenerated. Its chapters play as they are ready."


def regenerating_said(page: str) -> str | None:
    found = re.search(r'<p class="note" id="regenerating-note">([^<]*)</p>', page)
    return None if found is None else html.unescape(found.group(1))


def regenerating_events(page: str) -> str | None:
    found = re.search(r'<script id="player-data" type="application/json">(.*?)</script>', page)
    assert found is not None
    data = json.loads(found.group(1))
    reg = data.get("regenerating")
    return None if not isinstance(reg, dict) else reg.get("events")


def test_listen_says_while_a_regenerate_runs(tmp_path: Path) -> None:
    """#2466, #2500: until the Regenerate writes its first file the old book plays, Listen says
    what that means for the captures and the place, and hands the job's events URL to player.js
    so it can update the line at the first ready chapter; from then on the new book's chapters
    play as they come. Nothing is said once it is done, nor while an ordinary Make runs."""
    shelf = Shelf(tmp_path)
    shelf.made(OLDER)
    before_page = shelf.page()
    assert regenerating_said(before_page) is None
    assert regenerating_events(before_page) is None
    shelf.held = INTRODUCTION
    shelf.speaks_again()
    job = shelf.start(regenerate=True)
    assert shelf.reached.wait(60)
    assert (shelf.work / "audio.json").exists()  # the old book plays yet
    replacing_page = shelf.page()
    assert regenerating_said(replacing_page) == RUNNING_OLD
    assert regenerating_events(replacing_page) == f"/api/v1/jobs/{job}/events"
    shelf.reached.clear()
    shelf.held = METHODS
    gate, shelf.gate = shelf.gate, threading.Event()
    gate.set()
    assert shelf.reached.wait(60)
    growing_page = shelf.page()
    assert regenerating_said(growing_page) == RUNNING
    assert regenerating_events(growing_page) is None
    shelf.gate.set()
    assert wait(shelf.client, job)["state"] == "done"
    done_page = shelf.page()
    assert regenerating_said(done_page) is None
    assert regenerating_events(done_page) is None
    shelf.held, shelf.gate = INTRODUCTION, threading.Event()
    shelf.reached.clear()
    shelf.speaks_again()
    job = shelf.start(overwrite=True)
    assert shelf.reached.wait(60)
    make_page = shelf.page()
    assert regenerating_said(make_page) is None
    assert regenerating_events(make_page) is None
    shelf.gate.set()
    assert wait(shelf.client, job)["state"] == "done"


def test_a_stopped_regenerate_keeps_the_position_for_the_run_that_finishes_it(
    tmp_path: Path,
) -> None:
    """Also after the server was closed. The running version made the partly new book, so
    what waits is the old book's place, not read again (#2344 decision 5)."""
    shelf = older_and_heard(tmp_path)
    before, old = shelf.position(), shelf.stamp()
    captures = shelf.captured()
    shelf.stopped(regenerate=True)
    assert (shelf.position(), shelf.captures()) == (before, captures)
    waiting = (shelf.work / REGENERATE).read_bytes()
    assert 'id="resume"' not in shelf.page()
    refused(shelf.save(Position(0, 1.0), old))
    refused(capture(shelf, old))
    again = Shelf(tmp_path, shelf.doc)  # a new server on the same folders
    again.sounds_otherwise()
    again.speaks_again()
    again.held = METHODS
    job = again.start(regenerate=True)
    assert again.reached.wait(60)
    assert (again.work / REGENERATE).read_bytes() == waiting
    again.gate.set()
    done = wait(again.client, job)
    assert done["state"] == "done", done["error"]
    start = again.within(METHODS)[0]
    place = {"placed": "sentence", "index": start.index, "within": start.within}
    assert done["progress"]["position"] == place
    now = again.kept()
    assert now is not None
    assert (now["audiobook"], now["time"]) == (again.stamp(), start.time)
    assert again.waiting() is None
    assert again.captures() == captures


def test_a_regenerate_stopped_with_no_chapter_yet_still_knows_the_place(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its first file took the old records with it, so the partly new book plays nothing."""
    shelf = older_and_heard(tmp_path)
    add = audio._Chapters._add

    def stopped(*args: Any, **kwargs: Any) -> Any:
        args[0]._writer()
        raise audio.JobCancelledError("the job was cancelled")

    monkeypatch.setattr(audio._Chapters, "_add", stopped)
    wait(shelf.client, shelf.start(regenerate=True))
    assert shelf.waiting() is not None
    monkeypatch.setattr(audio._Chapters, "_add", add)
    assert shelf.regenerated()["progress"]["position"]["placed"] == "sentence"


@pytest.mark.parametrize("ending", ["stopped", "failed"])
def test_a_regenerate_that_ends_before_its_first_file_changes_nothing(
    tmp_path: Path, ending: str
) -> None:
    shelf = older_and_heard(tmp_path)
    before = files(shelf.work, shelf.folder)
    if ending == "stopped":
        shelf.stopped(FIRST, regenerate=True)
    else:
        shelf.voice.fail_on = lambda text: True
        assert wait(shelf.client, shelf.start(regenerate=True))["state"] == "failed"
    after = files(shelf.work, shelf.folder)
    assert {name: after.get(name) for name in before} == before
    assert shelf.waiting() is None
    assert 'id="resume"' in shelf.page()
    assert shelf.save(shelf.within(INTRODUCTION)[1], shelf.stamp()).status_code == 204


def test_a_record_a_crash_left_beside_a_whole_book_hides_nothing_and_is_replaced(
    tmp_path: Path,
) -> None:
    """The app was killed before the first file of the new book: the old one is whole and no
    job runs. The person listens on, and the next Regenerate takes the place of now."""
    shelf = older_and_heard(tmp_path)
    stamps = shelf.book().stamps
    player.PositionSaves().start_regenerate(
        shelf.work, shelf.doc, lambda left: player.Regenerating(stamps, None, 2, 0.5)
    )
    assert 'id="resume"' in shelf.page()
    record = read_record(shelf.work)
    assert record is not None
    write_position(shelf.work, shelf.doc, book_key(record), heard(shelf.client, shelf.doc))
    assert 'id="resume"' in shelf.page()  # one kept before #2348 is the book's too
    shelf.listened()
    assert shelf.regenerated()["progress"]["position"]["placed"] == "sentence"
    now = shelf.kept()
    assert now is not None
    assert now["time"] == shelf.within(METHODS)[0].time


def test_a_book_an_older_version_left_growing_keeps_its_place(tmp_path: Path) -> None:
    """A stopped ordinary Make, then an upgrade: the book plays its first chapters."""
    shelf = Shelf(tmp_path)
    with pytest.MonkeyPatch.context() as patch:
        running(patch, OLDER)
        shelf.stopped(RESULTS)
        shelf.listened()
    old = shelf.stamp()
    shelf.sounds_otherwise()
    shelf.stopped(FIRST, regenerate=True)
    assert shelf.waiting() is None
    assert 'id="resume"' in shelf.page()
    shelf.stopped(regenerate=True)
    waiting = shelf.waiting()
    assert waiting is not None
    assert (waiting["stamps"][0], waiting["anchor"]["text"]) == (old, METHODS)
    assert shelf.regenerated()["progress"]["position"]["placed"] == "sentence"


@pytest.mark.parametrize("heard_since", [False, True])
def test_a_partly_new_book_left_by_another_version_adds_its_stamps_and_its_newer_place(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, heard_since: bool
) -> None:
    """Regenerated by one version, stopped, and made again by the next: what was heard in
    the partly new book is the newer place; with nothing heard there, the first one stays."""
    shelf = older_and_heard(tmp_path)
    first = shelf.stamp()
    running(monkeypatch, "1.6.0")
    shelf.stopped(regenerate=True)
    second = shelf.stamp()
    if heard_since:
        shelf.listened(INTRODUCTION)
    running(monkeypatch, "1.7.0")
    shelf.voice.version = "fake-3"
    shelf.stopped(regenerate=True)
    waiting = shelf.waiting()
    assert waiting is not None
    assert {first, second} <= set(waiting["stamps"])
    assert 'id="resume"' not in shelf.page()
    assert shelf.regenerated()["progress"]["position"]["placed"] == "sentence"
    now = shelf.kept()
    assert now is not None
    assert now["time"] == shelf.within(INTRODUCTION if heard_since else METHODS)[0].time


def test_a_chapter_taken_as_it_is_is_the_new_books_at_once(tmp_path: Path) -> None:
    """Only the version differs and the first chapter's chunks are there, so its files are
    taken as they are (#723): the partly new book plays it under its own stamp all the same,
    and the old book's place still waits."""
    shelf = older_and_heard(tmp_path)
    shelf.voice.version, shelf.voice.samples_per_character = "fake-1", 200
    old = shelf.stamp()
    first = json.loads((shelf.work / "spoken" / "0.json").read_text(encoding="utf-8"))
    stays = {shelf.work / chunk[0] for chunk in first["chunks"]}
    for chunk in set((shelf.work / "chunks").rglob("*.wav")) - stays:
        chunk.unlink()
    files_before = files(shelf.folder)
    shelf.stopped(regenerate=True)
    name = next(n for n in files_before if "01" in Path(n).name and n.endswith(".mp3"))
    assert files(shelf.folder)[name] == files_before[name]
    assert shelf.stamp() != old
    assert shelf.waiting() is not None
    assert 'id="resume"' not in shelf.page()
    assert shelf.save(shelf.within(INTRODUCTION)[1], shelf.stamp()).status_code == 204


@pytest.mark.parametrize("stamp", ["own", "today"])
def test_an_ordinary_make_gives_a_waiting_record_up_at_its_first_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stamp: str
) -> None:
    """A Regenerate whose move could not be written left its record beside the whole new
    book, so nothing waits to be finished and an ordinary Make runs. Its first write gives
    the record up, with a position under an old stamp, also the settings-only key, which the
    new book still reads as its own (#2348): a Replace with the same settings would carry it
    over at its old time (#153, #2344 decision 7). Before that write it deletes nothing
    (#2464)."""
    shelf = (older_and_heard if stamp == "own" else kept_with_todays_key)(tmp_path)

    def full(*args: Any, **kwargs: Any) -> None:
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(player, "write_position", full)
        shelf.regenerated()
    position, waiting = shelf.position(), shelf.waiting()
    assert waiting is not None
    shelf.speaks_again()
    shelf.held = FIRST
    shelf.reached.clear()
    shelf.gate.clear()
    job = shelf.start(overwrite=True)
    assert shelf.reached.wait(60)
    assert (shelf.position(), shelf.waiting()) == (position, waiting)
    shelf.held = ""
    shelf.gate.set()
    assert wait(shelf.client, job)["state"] == "done"
    assert (shelf.kept(), shelf.waiting()) == (None, None)
    assert "position" not in shelf.regenerated()["progress"]
    assert shelf.kept() is None


def test_what_was_heard_in_the_partly_new_book_stays_through_a_refused_make(
    tmp_path: Path,
) -> None:
    """An ordinary Make is refused while a stopped Regenerate waits (#2464), so it changes
    nothing; the run that finishes the Regenerate then weighs what was heard against the old
    place, which is further."""
    shelf = older_and_heard(tmp_path)
    shelf.stopped(regenerate=True)
    before = shelf.kept()
    shelf.listened(INTRODUCTION)
    saved, waiting = shelf.position(), shelf.waiting()
    assert shelf.kept() != before
    assert shelf.post(overwrite=True).status_code == 409
    assert (shelf.position(), shelf.waiting()) == (saved, waiting)
    shelf.regenerated()
    now = shelf.kept()
    assert now is not None
    assert now["time"] == shelf.within(METHODS)[0].time


def test_a_place_that_cannot_be_kept_stops_the_job_before_anything_is_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shelf = older_and_heard(tmp_path)
    before = files(shelf.work, shelf.folder)

    def full(*args: Any, **kwargs: Any) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(player, "_write_regenerating", full)
    ended = wait(shelf.client, shelf.start(regenerate=True))
    assert ended["state"] == "failed"
    assert "listening position" in ended["error"]["message"]
    assert files(shelf.work, shelf.folder) == before
    assert 'id="resume"' in shelf.page()


def test_a_move_that_fails_leaves_the_book_made_and_the_place_for_the_next_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The old position is never offered in the new book meanwhile, though it counts the
    settings-only key as its own."""
    shelf = older_and_heard(tmp_path)

    def full(*args: Any, **kwargs: Any) -> None:
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(player, "write_position", full)
        assert "position" not in shelf.regenerated()["progress"]
    assert shelf.waiting() is not None
    assert 'id="resume"' not in shelf.page()
    shelf.voice.version = "fake-3"
    assert shelf.regenerated()["progress"]["position"]["placed"] == "sentence"
    now = shelf.kept()
    assert now is not None
    assert now["time"] == shelf.within(METHODS)[0].time


# ---- the place over a stopped, a refused and a partial remake (#2464) ------------------------


GENERATE = ('class="sm generate"', 'id="generate-rest"')


def waits_to_be_finished(root: Path) -> Shelf:
    """`older_and_heard`, then a Regenerate stopped once its first chapter is made: the book
    is partly new, and the old book's place waits in `regenerate.json`."""
    shelf = older_and_heard(root)
    shelf.stopped(regenerate=True)
    assert shelf.waiting() is not None
    return shelf


def test_a_book_waiting_to_be_finished_offers_finish_and_no_generate(tmp_path: Path) -> None:
    """The partly new book has chapters not made yet. Generate would add them in an ordinary
    job, which gives the Regenerate up: the old book's records went with its first file."""
    shelf = waits_to_be_finished(tmp_path)
    listen = shelf.page()
    prepare = shelf.client.get(f"/documents/{shelf.doc}").text
    for page in (listen, prepare):
        assert "Finish regenerating…" in page
        assert not [button for button in GENERATE if button in page]
    assert 'class="sm regenerate-opens"' in listen  # in the side panel, where Generate was


@pytest.mark.parametrize(
    "body",
    [
        {"settings": {"chapters": [1, 2]}, "keep_settings": True},  # Generate the remaining
        {"settings": {"chapters": [1, 2]}, "overwrite": True},  # the card's Replace
        {"overwrite": True},  # a Make anew
    ],
)
def test_an_ordinary_job_is_refused_while_a_regenerate_waits(
    tmp_path: Path, body: dict[str, Any]
) -> None:
    shelf = waits_to_be_finished(tmp_path)
    before = files(shelf.work, shelf.config.output_folder)
    answer = shelf.post(**body)
    assert (answer.status_code, answer.json()["error"]) == (409, "regenerate-waits"), answer.text
    assert "Finish regenerating" in answer.json()["message"]
    assert files(shelf.work, shelf.config.output_folder) == before
    done = shelf.regenerated()
    assert done["progress"]["position"]["placed"] == "sentence"


def crash_left_a_record(shelf: Shelf) -> bytes:
    """A Regenerate killed before its first file: its record stands beside the whole book."""
    stamps = shelf.book().stamps
    player.PositionSaves().start_regenerate(
        shelf.work, shelf.doc, lambda left: player.Regenerating(stamps, None, 1, 0.5)
    )
    return (shelf.work / REGENERATE).read_bytes()


@pytest.mark.parametrize("ending", ["refused", "failed"])
def test_a_job_that_ends_before_it_writes_deletes_neither_record(
    tmp_path: Path, ending: str
) -> None:
    shelf = older_and_heard(tmp_path)
    waiting = crash_left_a_record(shelf)
    position = shelf.position()
    if ending == "refused":  # without Replace, by a voice that sounds otherwise now (#726)
        ended = wait(shelf.client, shelf.start())
        assert ended["error"]["error"] == "settings-changed"
    else:
        shelf.voice.fail_on = lambda text: True
        ended = wait(shelf.client, shelf.start(overwrite=True))
    assert ended["state"] == "failed"
    assert (shelf.work / REGENERATE).read_bytes() == waiting
    assert shelf.position() == position


@pytest.mark.parametrize("further", [False, True])
def test_trying_the_new_book_while_it_is_made_keeps_the_old_place(
    tmp_path: Path, further: bool
) -> None:
    """Seconds of the partly new book from its start lose nothing: the old place wins once
    the book is whole, and Listen offers it. Listening further than it is newer listening."""
    shelf = older_and_heard(tmp_path)
    shelf.held = RESULTS
    job = shelf.start(regenerate=True)
    assert shelf.reached.wait(60)
    new = shelf.stamp()
    tried = shelf.within(METHODS)[1] if further else shelf.within(INTRODUCTION)[1]
    assert shelf.save(tried, new).status_code == 204
    saved = shelf.position()
    shelf.gate.set()
    done = wait(shelf.client, job)
    assert done["state"] == "done", done["error"]
    page = shelf.page()
    if further:
        assert "position" not in done["progress"]
        assert shelf.position() == saved
        return
    start = shelf.within(METHODS)[0]
    place = {"placed": "sentence", "index": start.index, "within": start.within}
    assert done["progress"]["position"] == place
    now = shelf.kept()
    assert now is not None
    assert (now["audiobook"], now["time"]) == (shelf.stamp(), start.time)
    assert f'data-time="{start.time}"' in page


@pytest.mark.parametrize("found", ["sentence", "chapter"])
def test_a_chapter_added_to_an_older_book_moves_the_place_as_a_regenerate_does(
    tmp_path: Path, found: str
) -> None:
    """The Generate button of a chapter not made yet: this version makes the book on under
    its own stamp, so the old time moves to its sentence, else to its chapter and time
    (#2344 decision 6), rather than going (#726, D-909)."""
    shelf = Shelf(tmp_path)
    shelf.made(OLDER, chapters=[0, 1])
    shelf.listened()
    kept = shelf.kept()
    assert kept is not None
    if found == "chapter":
        without_its_sentence(shelf)
    done = wait(shelf.client, shelf.start(settings={"chapters": [2]}, keep_settings=True))
    assert done["state"] == "done", done["error"]
    now = shelf.kept()
    assert now is not None
    assert now["audiobook"] == shelf.stamp()
    if found == "sentence":
        start = shelf.within(METHODS)[0]
        assert (now["index"], now["time"]) == (start.index, start.time)
    else:
        assert (now["index"], now["within"]) == (1, kept["within"])
    assert done["progress"]["position"]["placed"] == found
    assert 'id="resume"' in shelf.page()


def test_a_place_in_a_book_whose_read_along_file_is_gone_keeps_its_chapter_and_time(
    tmp_path: Path,
) -> None:
    """As where `document.json` or the chapter's MP3 is gone."""
    shelf = older_and_heard(tmp_path)
    kept = shelf.kept()
    assert kept is not None
    next(shelf.folder.glob("*.readalong.json")).unlink()
    assert shelf.book().plays is None
    done = shelf.regenerated()
    place = {"placed": "chapter", "index": 1, "within": kept["within"]}
    assert done["progress"]["position"] == place
    now = shelf.kept()
    assert now is not None
    assert (now["audiobook"], now["index"], now["within"]) == (shelf.stamp(), 1, kept["within"])
    assert 'id="position-note"' in shelf.page()


# ---- a chapter whose title holds a formula (#2479) ----------------------------------------------


def formula_title(root: Path) -> Shelf:
    """A book of an EPUB whose reader read a formula's annotation too, made with chosen
    chapters and heard in the one whose title holds the formula."""
    maths = "<math><semantics><mi>x</mi><annotation>x</annotation></semantics></math>"
    chapters = {"Introduction": INTRODUCTION, f"Bounds on {maths}": METHODS, "Results": RESULTS}
    paper = make_epub(*(f"<h1>{t}</h1><p>{text}</p>" for t, text in chapters.items()))
    shelf = Shelf(root, paper=paper, name="paper.epub")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(PageReader, "older", True)
        shelf.made(OLDER, chapters=[1, 2])
    assert chapter_titles(shelf) == ["Bounds on xx", "Results"]
    shelf.listened(METHODS)
    shelf.sounds_otherwise()
    return shelf


@pytest.mark.parametrize("gone", [False, True])
def test_a_chapter_whose_title_loses_its_annotation_is_made_again(
    tmp_path: Path, gone: bool
) -> None:
    """Its chapters and the position stay, also where the sentence heard is another now."""
    shelf = formula_title(tmp_path)
    if gone:
        without_its_sentence(shelf)
    done = shelf.regenerated()
    assert chapter_titles(shelf) == ["Bounds on x", "Results"]
    assert shelf.record()["settings"]["chapters"] == [1, 2]
    told = done["progress"]["position"]
    assert (told["placed"], told["index"]) == ("chapter" if gone else "sentence", 1)


@pytest.mark.parametrize("gone", [False, True])
@pytest.mark.parametrize("contents", [False, True])
def test_a_chapter_with_a_fraction_in_its_title_is_made_again(
    tmp_path: Path, contents: bool, gone: bool
) -> None:
    """The title "Rate 12" is "Rate 1/2" now, in its heading or in the table of contents."""
    half = "<math><mfrac><mn>1</mn><mn>2</mn></mfrac></math>"
    chapters = {"Introduction": INTRODUCTION, f"Rate {half}": METHODS, "Results": RESULTS}
    if contents:
        entries = "".join(
            f'<li><a href="c{n}.xhtml">{title}</a></li>' for n, title in enumerate(chapters, 1)
        )
        paper = make_epub(*(f"<p>{x}</p>" for x in chapters.values()), nav_entries=entries)
    else:
        paper = make_epub(*(f"<h1>{t}</h1><p>{x}</p>" for t, x in chapters.items()))
    shelf = Shelf(tmp_path, paper=paper, name="paper.epub")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(PageReader, "older", True)
        patch.setattr("sci2audio.extraction.epub.MathsText.pieces", run_together)
        shelf.made(OLDER, chapters=[1, 2])
    assert chapter_titles(shelf) == ["Rate 12", "Results"]
    shelf.listened(METHODS)
    shelf.sounds_otherwise()
    if gone:
        without_its_sentence(shelf)
    done = shelf.regenerated()
    assert chapter_titles(shelf) == ["Rate 1/2", "Results"]
    assert shelf.record()["settings"]["chapters"] == [1, 2]
    told = done["progress"]["position"]
    assert (told["placed"], told["index"]) == ("chapter" if gone else "sentence", 1)


@pytest.mark.parametrize("cut", [False, True])
def test_a_book_whose_sentences_a_display_formula_cuts_now_is_made_again(
    tmp_path: Path, cut: bool
) -> None:
    """A display formula has a block of its own now, so the blocks after it have other
    numbers: the chapters and the position stay, also in the sentence that is two now."""
    maths = '<math display="block"><mi>x</mi><annotation>x</annotation></math>'
    chapters = {"Introduction": INTRODUCTION, f"Bounds on {maths}": METHODS, "Results": RESULTS}
    paper = make_epub(
        *(f"<h1>{t}</h1><p>The law {maths} holds.</p><p>{x}</p>" for t, x in chapters.items())
    )
    shelf = Shelf(tmp_path, paper=paper, name="paper.epub")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(PageReader, "older", True)
        shelf.made(OLDER, chapters=[1, 2])
    shelf.listened("The law xx holds." if cut else METHODS)
    shelf.sounds_otherwise()
    done = shelf.regenerated()
    assert chapter_titles(shelf) == ["Bounds on x", "Results"]
    told = done["progress"]["position"]
    assert (told["placed"], told["index"]) == ("chapter" if cut else "sentence", 1)
    now = shelf.kept()
    assert now is not None
    if not cut:
        assert now["time"] == shelf.within(METHODS)[0].time


def test_a_book_whose_equation_table_is_formulas_now_is_made_again(tmp_path: Path) -> None:
    """One notice of a table became one a formula, so every block after it has another
    number: the chapters stay, and the position stays at its sentence."""
    cells = "<td><math><mi>{0}</mi></math></td><td><math><mo>=</mo><mi>b</mi></math></td>"
    rows = "".join(
        f"<tr>{cells.format(name)}<td>({n})</td></tr>" for n, name in enumerate("xyz", 1)
    )
    chapters = {"Introduction": INTRODUCTION, "Methods": METHODS, "Results": RESULTS}
    paper = make_epub(
        *(f"<h1>{t}</h1><p>We have</p><table>{rows}</table><p>{x}</p>" for t, x in chapters.items())
    )
    shelf = Shelf(tmp_path, paper=paper, name="paper.epub")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(PageReader, "older", True)
        patch.setattr(tagged, "_equations", lambda units: units)
        shelf.made(OLDER, chapters=[1, 2])
    old = json.loads((shelf.work / "document.json").read_text(encoding="utf-8"))
    assert [b["kind"] for b in old["blocks"]].count("table") == 3
    shelf.listened(METHODS)
    shelf.sounds_otherwise()
    done = shelf.regenerated()
    new = json.loads((shelf.work / "document.json").read_text(encoding="utf-8"))
    assert [b["kind"] for b in new["blocks"]].count("formula") == 9
    assert chapter_titles(shelf) == ["Methods", "Results"]
    told = done["progress"]["position"]
    assert (told["placed"], told["index"]) == ("sentence", 1)
    now = shelf.kept()
    assert now is not None
    assert now["time"] == shelf.within(METHODS)[0].time
