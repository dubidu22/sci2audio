"""An audiobook made again in place with the settings it was made with (#2349, #2344),
through `POST /api/v1/jobs` with `regenerate: true`: what it is made with and where, what it
refuses, a stop and its Resume, and the person's own files. With the fake voice and the real
ffmpeg on a few seconds of audio (D-118); which settings and which refusal are decided in
`app.regenerate`, tested over plain values in `test_app_regenerate.py`."""

from __future__ import annotations

import json
import shutil
import threading
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import pytest
from audio_fakes import FakeVoice
from audiobook_builder import command_line
from cli_helpers import Cli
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
    wait,
)

from sci2audio import __version__
from sci2audio.app import audio, regenerate
from sci2audio.app.choices import CHOICES_FILE
from sci2audio.app.chooser import DeciderSource
from sci2audio.app.playable import read_record, settings_key
from sci2audio.app.playable import write_record as write_chapters
from sci2audio.web import create_app, tasks
from sci2audio.web.player import POSITION, write_position, write_record
from sci2audio.web.project import PROJECT, audiobook_folder

pytestmark = pytest.mark.usefixtures("offline")

OLDER = "1.4.9"
INTRODUCTION = "Things happen and more."  # a sentence of the first chapter
METHODS = "We measured it twice."  # one of the second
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
    held: str = ""
    reached: threading.Event = field(default_factory=threading.Event)
    gate: threading.Event = field(default_factory=threading.Event)

    def __post_init__(self) -> None:
        self.voice = FakeVoice(on_speak=self._at_gate)
        self.config = make_config(self.root)
        self.client = program(
            create_app(self.config, voice=lambda models_dir: self.voice.source()), self.config
        )
        self.doc = str(upload(self.client, three_chapters())["id"])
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


def files(*folders: Path) -> dict[str, bytes]:
    return {str(p): p.read_bytes() for f in folders for p in sorted(f.rglob("*")) if p.is_file()}


def running(monkeypatch: pytest.MonkeyPatch, version: str) -> None:
    """The version of sci2audio that runs, where the job and the function read it."""
    for module in (audio, tasks, regenerate):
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


# ---- the voice, the AI chooser, the position -----------------------------------------------------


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


@pytest.mark.parametrize(("version", "kept"), [(OLDER, False), (__version__, True)])
def test_the_listening_position_is_treated_as_by_an_ordinary_make(
    tmp_path: Path, version: str, kept: bool
) -> None:
    """Another version's book gets a new stamp (#2348), so its position goes (#153) until
    #2350 keeps it; the running version's, with the same settings and voice, the same one."""
    shelf = Shelf(tmp_path)
    shelf.made(version, speed=1.2)
    page = player_data(shelf.client.get(f"/documents/{shelf.doc}/listen").text)
    write_position(shelf.work, shelf.doc, page["audiobook"], heard(shelf.client, shelf.doc))
    shelf.regenerated()
    assert (shelf.work / POSITION).exists() is kept
    again = shelf.client.get(f"/documents/{shelf.doc}/listen").text
    assert ('id="resume"' in again) is kept
    assert (player_data(again)["audiobook"] == page["audiobook"]) is kept


def test_the_command_line_has_no_regenerate(tmp_path: Path) -> None:
    """Web only (#2344 decision 11)."""
    cli = Cli(tmp_path / "cli")
    for command in ("", "convert", "listen"):
        result = cli(*([command] if command else []), "--help")
        assert "regenerate" not in (result.out + result.err).lower()
