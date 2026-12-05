"""An audiobook's `audio.json` or read-along file that is not UTF-8 is a broken file like any
other (#1579): every page, route, job and `sci2audio listen` answers as it does for the same
file that is not JSON, word for word, and no request fails. Before #1579 the library, the
Prepare and Listen pages and the chapters API answered 500, a new audio job failed as
`internal` and `sci2audio listen` called it a bug.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from audiobook_builder import Bench, Built, book_text, command_line, finished
from fastapi.testclient import TestClient
from web_helpers import ORIGIN, wait
from web_helpers import offline as offline

import sci2audio.web

pytestmark = pytest.mark.usefixtures("offline")

PAGES = {
    "library": "/",
    "prepare": "/documents/{key}",
    "listen": "/documents/{key}/listen",
    "documents API": "/api/v1/documents/{key}",
    "documents list API": "/api/v1/documents",
    "chapters API": "/api/v1/documents/{key}/chapters",
    "captures page": "/captures",
}


def _record(work: Path, folder: Path) -> Path:
    return work / "audio.json"


def _readalong(work: Path, folder: Path) -> Path:
    return next(folder.glob("*.readalong.json"))


FILES: dict[str, Callable[[Path, Path], Path]] = {"audio.json": _record, "read-along": _readalong}


def _not_utf8(path: Path) -> None:
    """Put a byte that is never UTF-8 in front of the file."""
    path.write_bytes(b"\xff" + path.read_bytes())


def _not_json(path: Path) -> None:
    """The file broken as before #1579 too, text but not JSON: its first byte made an `x`,
    so a file `_not_utf8` made keeps its size, which the pages tell."""
    path.write_bytes(b"x" + path.read_bytes()[1:])


def _told(bench: Bench, key: str) -> dict[str, tuple[int, Any]]:
    """Each page's and route's status and body as the server sends them."""
    headers = {"Authorization": f"Bearer {bench.config.token}"}
    sent = TestClient(bench.app, base_url=ORIGIN, headers=headers, raise_server_exceptions=False)
    told: dict[str, tuple[int, Any]] = {}
    for name, path in PAGES.items():
        answer = sent.get(path.format(key=key))
        is_json = answer.headers.get("content-type", "").startswith("application/json")
        told[name] = (answer.status_code, answer.json() if is_json else answer.text)
    return told


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(tmp_path)


@pytest.mark.parametrize("file", FILES)
def test_the_pages_and_routes_answer_as_for_a_file_that_is_not_json(
    bench: Bench, file: str
) -> None:
    key = bench.open()
    book = finished(bench, key)
    path = FILES[file](book.work, book.folder)
    _told(bench, key)  # the pages seen once, so both rounds show the document as recent
    _not_utf8(path)
    not_utf8 = _told(bench, key)
    _not_json(path)
    assert not_utf8 == _told(bench, key)
    assert all(status < 500 for status, _ in not_utf8.values())


@pytest.mark.parametrize("file", FILES)
def test_the_library_shows_every_other_document(bench: Bench, file: str) -> None:
    other = bench.open(book_text(("Delta", "Epsilon")), "other.md")
    key = bench.open()
    book = finished(bench, key)
    _not_utf8(FILES[file](book.work, book.folder))
    answer = bench.client.get("/")
    assert answer.status_code == 200
    assert "other.md" in answer.text
    assert f"/documents/{other}" in answer.text


@pytest.mark.parametrize("overwrite", [False, True])
@pytest.mark.parametrize("file", FILES)
def test_a_new_audio_job_runs_as_on_a_file_that_is_not_json(
    tmp_path: Path, file: str, overwrite: bool
) -> None:
    """Each kind of damage in a bench of its own: the job's end, its error and the book it
    leaves are the same (#1579)."""
    ended: list[tuple[Any, ...]] = []
    for damage in (_not_utf8, _not_json):
        bench = Bench(tmp_path / damage.__name__)
        key = bench.open()
        book: Built = finished(bench, key)
        damage(FILES[file](book.work, book.folder))
        body = {"kind": "audio", "document": key, "settings": {}, "overwrite": overwrite}
        answer = bench.client.post("/api/v1/jobs", json=body)
        assert answer.status_code == 202, answer.text
        job = wait(bench.client, answer.json()["id"])
        plays = bench.client.get(f"/api/v1/documents/{key}").json()["has_audio"]
        ended.append((job["state"], job.get("error"), plays))
    assert ended[0] == ended[1]
    assert (ended[0][1] or {}).get("error") != "internal"


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Each server start `sci2audio listen` asks for, instead of a real one."""
    calls: list[dict[str, Any]] = []

    def run(**kwargs: Any) -> int:
        calls.append(kwargs)
        return 0

    monkeypatch.setattr(sci2audio.web, "run", run)
    return calls


@pytest.mark.parametrize("file", FILES)
def test_sci2audio_listen_says_what_it_says_of_a_file_that_is_not_json(
    tmp_path: Path, started: list[dict[str, Any]], file: str
) -> None:
    job, source, cli = command_line(tmp_path)
    path = FILES[file](job.work, job.folder)
    _not_utf8(path)
    not_utf8 = cli("listen", source, "-o", job.folder, "--no-browser")
    _not_json(path)
    not_json = cli("listen", source, "-o", job.folder, "--no-browser")
    told = (not_utf8.code, not_utf8.out, not_utf8.err)
    assert told == (not_json.code, not_json.out, not_json.err)
    assert "this is a bug" not in not_utf8.err
    assert started == []
