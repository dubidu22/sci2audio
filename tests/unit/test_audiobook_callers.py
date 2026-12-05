"""What the documents API, the job tasks and `sci2audio listen` answer today in the cases
the pins of #1533 leave open (#1537, #1532), before they ask the audiobook module.

Each pins today's answer: a finished book without a chapter record whose `audio.json` is not
UTF-8 (the chapters API answers 200, as with one, #1579); what the documents API reads for
`has_audio` (each record once, to tell one that can't be read, #1529), also in a working
folder that can't be listed; `sci2audio listen` on a web document's book that is still
growing in the working folder it shares (#1530); and the web's own record as a job writes
it, while it runs and once it is done. And that a job's end looks at the audiobook afresh.
"""

from __future__ import annotations

import json
import os
import pathlib
import sys
import threading
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from audiobook_builder import Bench, command_line, finished, growing, save_output_folder
from cli_helpers import Cli
from fastapi.testclient import TestClient
from web_helpers import ORIGIN, book_folder, wait
from web_helpers import offline as offline

import sci2audio.app.audiobook as module
import sci2audio.web
from sci2audio import __version__
from sci2audio.app import JobCancelledError, load_settings
from sci2audio.app.audiobook import Position
from sci2audio.web.audiobook import Audiobooks
from sci2audio.web.player import write_position

pytestmark = pytest.mark.usefixtures("offline")

RECORDS = ("audio.json", "chapters.json", "audiobook.json", "project.json", "document.json")


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(tmp_path / "server")


@pytest.fixture
def key(bench: Bench) -> str:
    return bench.open()


def _sent(bench: Bench) -> TestClient:
    """The server's answers as a browser gets them, a failure as 500 (not raised here)."""
    headers = {"Authorization": f"Bearer {bench.config.token}"}
    return TestClient(bench.app, base_url=ORIGIN, headers=headers, raise_server_exceptions=False)


# ---- the chapters API -----------------------------------------------------------------------


def test_a_book_without_a_chapter_record_and_an_audio_record_not_utf8(
    bench: Bench, key: str
) -> None:
    """As made before #723: the chapter states are None before `audio.json` is read, so the
    chapters API answers 200 with no state; a book with a chapter record answers 200 too
    (#1579, `test_audiobook_undecodable.py`)."""
    work = finished(bench, key).work
    (work / "chapters.json").unlink()
    (work / "audio.json").write_bytes(b"\xff" + (work / "audio.json").read_bytes())
    answer = _sent(bench).get(f"/api/v1/documents/{key}/chapters")
    assert answer.status_code == 200
    assert [c["state"] for c in answer.json()] == [None, None, None]


# ---- the documents API's has_audio ----------------------------------------------------------


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> Counter[Path]:
    """Every file opened while the test runs, counted by path."""
    counted: Counter[Path] = Counter()
    original = pathlib.Path.open

    def counting(self: Path, *args: Any, **kwargs: Any) -> Any:
        counted[self] += 1
        return original(self, *args, **kwargs)

    monkeypatch.setattr(pathlib.Path, "open", counting)
    return counted


@pytest.mark.parametrize("path", ["/api/v1/documents", "/api/v1/documents/{key}"])
def test_has_audio_reads_each_record_once_and_not_the_laid_out_document(
    bench: Bench, key: str, opened: Counter[Path], path: str
) -> None:
    """`has_audio` is whether a finished record can be read (#1529), so the records are
    read, each once; the list asks it of every document, so the laid-out document, large
    and not needed for it, is not read."""
    work = finished(bench, key).work
    opened.clear()
    answer = bench.client.get(path.format(key=key)).json()
    assert (answer[0] if isinstance(answer, list) else answer)["has_audio"] is True
    once = dict.fromkeys(RECORDS, 1) | {"document.json": 0}
    assert {name: opened[work / name] for name in RECORDS} == once


@pytest.fixture
def unlistable(bench: Bench, key: str) -> Iterator[Path]:
    """The document's working folder, which can be gone through but not listed."""
    work = finished(bench, key).work
    work.chmod(0o300)
    try:
        yield work
    finally:
        work.chmod(0o700)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
@pytest.mark.parametrize("path", ["/api/v1/documents", "/api/v1/documents/{key}"])
def test_has_audio_in_a_working_folder_that_cannot_be_listed(
    bench: Bench, key: str, unlistable: Path, path: str
) -> None:
    answer = _sent(bench).get(path.format(key=key))
    assert answer.status_code == 200
    found = answer.json()
    assert (found[0] if isinstance(found, list) else found)["has_audio"] is True


# ---- sci2audio listen -----------------------------------------------------------------------


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Each server start `sci2audio listen` asks for, instead of a real one."""
    calls: list[dict[str, Any]] = []

    def run(**kwargs: Any) -> int:
        calls.append(kwargs)
        return 0

    monkeypatch.setattr(sci2audio.web, "run", run)
    return calls


def test_sci2audio_listen_on_a_growing_book_the_web_is_making(
    bench: Bench, key: str, tmp_path: Path, started: list[dict[str, Any]]
) -> None:
    """#1530: the web's book of the same file, with a chapter playable, in the working
    folder `listen` is given: `listen` opens the chapters made so far, by what the run's own
    chapter record says the book is made with."""
    book = growing(bench, key, 1)
    source = bench.document(key).source
    cli = Cli(tmp_path / "cli")
    result = cli("listen", source, "--work-folder", book.work, "-o", book.folder, "--no-browser")
    assert (result.code, result.err) == (0, "")
    assert result.out == (
        f"{source.name}: its audiobook so far, 1 of 3 chapters, is on the start page of the "
        "interface.\n"
    )
    assert len(started) == 1


def test_sci2audio_listen_on_a_finished_book_the_web_made(
    bench: Bench, key: str, tmp_path: Path, started: list[dict[str, Any]]
) -> None:
    book = finished(bench, key)
    source = bench.document(key).source
    cli = Cli(tmp_path / "cli")
    result = cli("listen", source, "--work-folder", book.work, "-o", book.folder, "--no-browser")
    assert (result.code, result.err) == (0, "")
    assert len(started) == 1


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_sci2audio_listen_on_a_working_folder_that_cannot_be_read(
    bench: Bench, key: str, tmp_path: Path, started: list[dict[str, Any]]
) -> None:
    book = finished(bench, key)
    source = tmp_path / "in" / "paper.md"
    source.parent.mkdir()
    source.write_bytes(bench.document(key).source.read_bytes())
    cli = Cli(tmp_path / "cli")
    book.work.chmod(0o000)
    try:
        result = cli(
            "listen", source, "--work-folder", book.work, "-o", book.folder, "--no-browser"
        )
    finally:
        book.work.chmod(0o700)
    said = result.err.replace(str(book.work), "<work>")
    assert (result.code, said) == (
        1,
        "sci2audio: the record of the audiobook in <work> can't be read\n",
    )
    assert started == []


# ---- the web's own record as a job writes it ------------------------------------------------


def _record(folder: Path, key: str, made: dict[str, Any] | None = None) -> str:
    data: dict[str, Any] = {
        "format": "sci2audio-web-audiobook",
        "version": 1,
        "document": key,
        "folder": str(folder),
    }
    if made is not None:
        data["made"] = made
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def test_the_web_record_while_a_job_runs_and_once_it_is_done(bench: Bench, key: str) -> None:
    book = growing(bench, key, 1)
    made = {
        "voice": "af_heart",
        "switched_off": ["footnote-texts"],
        "plugins": [],
        "sci2audio": __version__,
    }
    assert (book.work / "audiobook.json").read_text(encoding="utf-8") == _record(
        book.folder, key, made
    )
    book = finished(bench, key)
    assert (book.work / "audiobook.json").read_text(encoding="utf-8") == _record(book.folder, key)


class _Stopping:
    """What the job body asks of a job, stopped once `ready` chapters play (None: never)."""

    def __init__(self, ready: int | None) -> None:
        self.ready = ready
        self.cancel = threading.Event()

    def report(self, data: dict[str, Any]) -> None:
        if self.ready is not None and len(data.get("playable") or ()) >= self.ready:
            self.cancel.set()


def _made(bench: Bench, key: str, *, ready: int | None = None, **how: Any) -> None:
    """The web's audio job of the document with the saved settings and the `how` of the
    form (`overwrite`, `keep_settings`, any setting), run here and stopped once `ready`
    chapters play, as the Stop button leaves a job that is still running."""
    overwrite, keep = how.pop("overwrite", False), how.pop("keep_settings", False)
    saved, _ = load_settings(bench.config.config_file)
    settings = replace(saved, **{"chapters": None, "plugins": True, **how})
    work = bench.state.audio_work(bench.document(key), settings, overwrite, keep)
    try:
        work(_Stopping(ready))
    except JobCancelledError:
        assert ready is not None, "the job stopped though nobody asked it to"
    else:
        assert ready is None, "the job ended before it was stopped"


def _made_with(*switched_off: str) -> dict[str, Any]:
    """The note of what the book is made with, as a job of the saved voice writes it."""
    return {
        "voice": "af_heart",
        "switched_off": list(switched_off),
        "plugins": [],
        "sci2audio": __version__,
    }


def _web_record(work: Path) -> str:
    return (work / "audiobook.json").read_text(encoding="utf-8")


def test_the_web_record_of_a_book_made_again(bench: Bench, key: str) -> None:
    book = finished(bench, key)
    _made(bench, key, ready=1, overwrite=True, switched_off=frozenset())
    assert _web_record(book.work) == _record(book.folder, key, _made_with())
    _made(bench, key, overwrite=True, switched_off=frozenset())
    assert _web_record(book.work) == _record(book.folder, key)


def test_the_web_record_while_chapters_are_added(bench: Bench, key: str) -> None:
    _made(bench, key, chapters=(0,))
    book = bench.built(key)
    assert _web_record(book.work) == _record(book.folder, key)
    _made(bench, key, ready=2, chapters=(1, 2), keep_settings=True)
    made = _made_with("footnote-texts")
    assert _web_record(book.work) == _record(book.folder, key, made)
    _made(bench, key, chapters=(1, 2), keep_settings=True)
    assert _web_record(book.work) == _record(book.folder, key)


def test_the_web_record_of_a_book_made_in_another_folder(
    bench: Bench, key: str, tmp_path: Path
) -> None:
    first = finished(bench, key)
    elsewhere = tmp_path / "elsewhere"
    save_output_folder(bench, elsewhere)
    _made(bench, key, ready=1, overwrite=True, output_folder=elsewhere)
    folder = book_folder(elsewhere, "paper.md")
    made = _made_with("footnote-texts")
    assert _web_record(first.work) == _record(folder, key, made)
    _made(bench, key, overwrite=True, output_folder=elsewhere)
    assert _web_record(first.work) == _record(folder, key)


# ---- the job thread looks afresh ------------------------------------------------------------


class _Job:
    """What the job body asks of a job: somewhere to report, and whether to stop."""

    cancel = threading.Event()

    def report(self, data: dict[str, Any]) -> None:
        pass


def test_a_job_looks_at_the_audiobook_afresh_after_it_wrote_it(bench: Bench, key: str) -> None:
    """The audiobook a request saw before the job is not the one the job's end looks at: a
    position kept in the book before is forgotten once a new one is made (#153), while the
    request's object still says what it saw then (one observation)."""
    work = finished(bench, key).work
    seen = Audiobooks(bench.state)(key)
    assert seen is not None
    before = seen.stamps
    write_position(work, key, before[0], Position(0, 0.5))
    saved, _ = load_settings(bench.config.config_file)
    again = replace(saved, chapters=None, plugins=True, speed=1.5)  # made again, replaced
    bench.state.audio_work(bench.document(key), again, True)(_Job())
    assert not (work / "position.json").exists()
    after = Audiobooks(bench.state)(key)
    assert after is not None
    assert after.stamps[0] != before[0]
    assert seen.stamps == before


# ---- a working folder that can be entered but not listed, or not entered at all -------------
# The old readers read a working folder's records by name, so a folder that can be entered
# reads as any other, and one that can't be entered reads as broken records.

POSIX_USER = sys.platform != "win32" and os.geteuid() != 0
needs_permissions = pytest.mark.skipif(not POSIX_USER, reason="POSIX permissions, not as root")


@contextmanager
def mode(folder: Path, bits: int) -> Iterator[None]:
    folder.chmod(bits)
    try:
        yield
    finally:
        folder.chmod(0o700)


def _answers(bench: Bench, key: str, book: Any, stamp: str) -> dict[str, Any]:
    """Each moved route's status (and what it sends that tells the case apart)."""
    sent = _sent(bench)
    mp3 = sorted(book.folder.glob("*.mp3"))[0].name
    told: dict[str, Any] = {}
    chapters = sent.get(f"/api/v1/documents/{key}/chapters")
    told["chapters"] = (
        chapters.status_code,
        [c["state"] for c in chapters.json()] if chapters.status_code == 200 else None,
    )
    told["audio file"] = sent.get(f"/api/v1/documents/{key}/audiobook/{mp3}").status_code
    body = {"chapter": 0, "time": 0.5, "audiobook": stamp}
    position = sent.post(f"/api/v1/documents/{key}/position", json=body)
    told["position"] = (
        position.status_code,
        position.json().get("error") if position.content else None,
    )
    built = sent.post(f"/api/v1/documents/{key}/book", json={"kind": "mp3", "partial_ok": False})
    # the job it starts, until it has ended: whether it could build in that folder
    ended = wait(sent, built.json()["job"]["id"])["state"] if built.status_code == 202 else None
    told["book"] = (built.status_code, ended)
    document = sent.get(f"/api/v1/documents/{key}")
    told["document"] = (
        document.status_code,
        document.json().get("has_audio") if document.status_code == 200 else None,
    )
    return told


@needs_permissions
@pytest.mark.parametrize("bits", [0o311, 0o111], ids=["0o311", "0o111"])
def test_the_routes_in_a_working_folder_that_cannot_be_listed(
    bench: Bench, key: str, bits: int
) -> None:
    book = finished(bench, key)
    seen = Audiobooks(bench.state)(key)
    assert seen is not None
    with mode(book.work, bits):
        told = _answers(bench, key, book, seen.stamps[0])
    assert told == {
        "chapters": (200, ["generated"] * 3),
        "audio file": 200,
        "position": (204, None) if bits == 0o311 else (503, "not-saved"),
        "book": (202, "done" if bits == 0o311 else "failed"),
        "document": (200, True),
    }


@needs_permissions
def test_the_routes_in_a_working_folder_that_cannot_be_entered(bench: Bench, key: str) -> None:
    book = finished(bench, key)
    seen = Audiobooks(bench.state)(key)
    assert seen is not None
    with mode(book.work, 0o000):
        told = _answers(bench, key, book, seen.stamps[0])
    assert told == {
        "chapters": (404, None),
        "audio file": 404,
        "position": (404, "not-found"),
        "book": (404, None),
        "document": (404, None),
    }


@needs_permissions
@pytest.mark.parametrize("bits", [0o311, 0o000], ids=["0o311", "0o000"])
def test_a_command_line_audiobook_in_a_working_folder_it_cannot_list(
    tmp_path: Path, started: list[dict[str, Any]], bits: int
) -> None:
    """The routes of a command-line audiobook, and `sci2audio listen` of it."""
    job, source, cli = command_line(tmp_path)
    bench = Bench(tmp_path / "server", outside=(job,))
    seen = Audiobooks(bench.state)(job.id)
    assert seen is not None
    stamp = seen.stamps[0]
    mp3 = sorted(job.folder.glob("*.mp3"))[0].name
    sent = _sent(bench)
    with mode(job.work, bits):
        audio = sent.get(f"/api/v1/documents/{job.id}/audiobook/{mp3}").status_code
        body = {"chapter": 0, "time": 0.5, "audiobook": stamp}
        position = sent.post(f"/api/v1/documents/{job.id}/position", json=body).status_code
        result = cli("listen", source, "-o", job.folder, "--no-browser")
    said = result.err.replace(str(job.work), "<work>")
    if bits == 0o311:
        assert (audio, position, result.code, said, len(started)) == (200, 204, 0, "", 1)
    else:
        assert (audio, position, result.code, said, len(started)) == (
            404,
            404,
            1,
            "sci2audio: the record of the audiobook in <work> can't be read\n",
            0,
        )


@needs_permissions
def test_a_job_in_a_working_folder_that_cannot_be_listed_forgets_the_old_position(
    bench: Bench, key: str
) -> None:
    work = finished(bench, key).work
    seen = Audiobooks(bench.state)(key)
    assert seen is not None
    write_position(work, key, seen.stamps[0], Position(0, 0.5))
    saved, _ = load_settings(bench.config.config_file)
    again = replace(saved, chapters=None, plugins=True, speed=1.5)
    with mode(work, 0o311):
        bench.state.audio_work(bench.document(key), again, True)(_Job())
        gone = not (work / "position.json").exists()
    assert gone


# ---- a read-along file that can't be read for its stamp ------------------------------------


@needs_permissions
def test_a_job_logs_the_systems_error_when_the_read_along_file_cannot_be_read_for_its_stamp(
    bench: Bench, key: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A book kept by its read-along file's hash (no chapter record names it) whose file
    can't be read when its stamp is asked: the job's two looks at the audiobook log why,
    in the system's words, as `stamp_of` raises them when it reads the file again (#153,
    #726)."""
    book = finished(bench, key)
    (book.work / "chapters.json").unlink()
    taken: list[Path] = []
    hashed = module._DiskFile.sha256.fget
    assert hashed is not None

    def unreadable(file: Any) -> str | None:
        path = file._path
        if not path.name.endswith(".readalong.json"):
            return hashed(file)
        path.chmod(0)  # read for its contents, then no more: the hash can't be taken
        taken.append(path)
        return None

    monkeypatch.setattr(module._DiskFile, "sha256", property(unreadable))
    try:
        _made(bench, key, overwrite=True, speed=1.5)
    finally:
        for path in taken:
            path.chmod(0o644)
    said = {
        record.getMessage().split(": ", 1)[0]: record.getMessage().split(": ", 1)[1]
        for record in caplog.records
        if "listening position" in record.getMessage()
    }
    assert sorted(said) == [
        "could not forget the listening position",
        "could not keep the listening position by its chapter",
    ]
    for text in said.values():
        assert text.startswith("[Errno 13] Permission denied: "), text
        assert ".readalong.json" in text, text
