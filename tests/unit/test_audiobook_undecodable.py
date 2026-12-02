"""What a person meets today when an audiobook's `audio.json` or read-along file is not
UTF-8 (#1579, #1532).

The old readers do not catch the decoding error, so the request fails where they read the
file: the library, the Prepare and Listen pages and the chapters API answer 500, and
`sci2audio listen` calls it a bug. The audiobook object reads such a file as broken; until
#1579 is ruled, the callers moving onto it keep today's failure with
`Audiobook.raise_undecodable`, and these tests pin it as it is. The documents API reads
such an `audio.json` as a record that can't be read, which is no audiobook (#1529).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from audiobook_builder import Bench, command_line, finished
from fastapi.testclient import TestClient
from web_helpers import ORIGIN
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
}


def _undecodable(path: Path) -> None:
    """Put a byte that is never UTF-8 in front of the file."""
    path.write_bytes(b"\xff" + path.read_bytes())


def _told(bench: Bench, key: str) -> dict[str, Any]:
    """Each page's and route's status as the server sends it, with the error raised in the
    server for a failure; and the documents API's `has_audio`."""
    headers = {"Authorization": f"Bearer {bench.config.token}"}
    sent = TestClient(bench.app, base_url=ORIGIN, headers=headers, raise_server_exceptions=False)
    told: dict[str, Any] = {}
    for name, path in PAGES.items():
        status = sent.get(path.format(key=key)).status_code
        told[name] = status
        if status == 500:
            with pytest.raises(Exception) as raised:  # noqa: PT011 - which one is what is pinned
                bench.client.get(path.format(key=key))
            told[name] = (500, type(raised.value).__name__)
    told["has_audio"] = sent.get(f"/api/v1/documents/{key}").json()["has_audio"]
    return told


FAILS = (500, "UnicodeDecodeError")
TOLD = {
    "library": FAILS,
    "prepare": FAILS,
    "listen": FAILS,
    "documents API": 200,
    "documents list API": 200,
    "chapters API": FAILS,
    "has_audio": True,
}


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(tmp_path)


def test_an_audio_record_that_is_not_utf8(bench: Bench) -> None:
    key = bench.open()
    _undecodable(finished(bench, key).work / "audio.json")
    assert _told(bench, key) == TOLD | {"has_audio": False}


def test_a_readalong_file_that_is_not_utf8(bench: Bench) -> None:
    key = bench.open()
    _undecodable(next(finished(bench, key).folder.glob("*.readalong.json")))
    assert _told(bench, key) == TOLD


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Each server start `sci2audio listen` asks for, instead of a real one."""
    calls: list[dict[str, Any]] = []

    def run(**kwargs: Any) -> int:
        calls.append(kwargs)
        return 0

    monkeypatch.setattr(sci2audio.web, "run", run)
    return calls


@pytest.mark.parametrize("file", ["audio.json", "read-along"])
def test_sci2audio_listen_on_a_file_that_is_not_utf8(
    tmp_path: Path, started: list[dict[str, Any]], file: str
) -> None:
    job, source, cli = command_line(tmp_path)
    readalong = next(job.folder.glob("*.readalong.json"))
    _undecodable(job.work / "audio.json" if file == "audio.json" else readalong)
    result = cli("listen", source, "-o", job.folder, "--no-browser")
    assert (result.code, result.out, len(started)) == (1, "", 0)
    assert result.err.startswith(
        "sci2audio: unexpected error, this is a bug in sci2audio (UnicodeDecodeError: "
    )
