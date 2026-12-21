"""API and HTML job page tests for M4B chapter marks for figures and tables (#2476)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_web_book import ask, built, made, server
from web_helpers import book_folder, offline, upload, wait  # noqa: F401 - fixture

pytestmark = pytest.mark.usefixtures("offline")

CORPUS_IEEE = (
    Path(__file__).resolve().parents[1] / "corpus" / "papers" / "sci2audio-ieee-sample.pdf"
)


def _made_ieee(client: TestClient, chapters: list[int] | None = None) -> dict[str, Any]:
    doc = upload(client, CORPUS_IEEE.read_bytes(), CORPUS_IEEE.name)
    settings = {} if chapters is None else {"chapters": chapters}
    for kind in ("script", "audio"):
        job = client.post(
            "/api/v1/jobs", json={"kind": kind, "document": doc["id"], "settings": settings}
        )
        assert job.status_code == 202, job.text
        assert wait(client, job.json()["id"])["state"] == "done"
    return doc


def _ieee_folder(output_folder: Path) -> Path:
    return next(p for p in output_folder.iterdir() if p.is_dir())


def test_figure_marks_202_then_200_and_plain_stays_separate(tmp_path: Path) -> None:
    app, client, config = server(tmp_path)
    doc = _made_ieee(client, chapters=[0, 1, 2])
    folder = _ieee_folder(config.output_folder)

    # Request with figure_marks=True -> 202
    first = ask(client, doc["id"], kind="m4b", figure_marks=True)
    assert first.status_code == 202, first.text
    job = first.json()["job"]
    board_job = app.state.sci2audio.board.get(job["id"])
    assert board_job is not None
    assert board_job.settings is not None
    assert board_job.settings.get("figure_marks") is True
    done = wait(client, job["id"])
    assert done["state"] == "done", done["error"]
    marks_name = done["progress"]["name"]
    assert marks_name.endswith(" (figures).m4b")
    assert done["progress"]["figure_marks"] > 0
    assert (folder / marks_name).is_file()

    # Job page shows the marks count
    page = client.get(f"/jobs/{job['id']}")
    assert page.status_code == 200
    assert 'id="book-marks-note"' in page.text
    assert str(done["progress"]["figure_marks"]) in page.text

    # Second request with figure_marks=True -> 200 with the same name
    second = ask(client, doc["id"], kind="m4b", figure_marks=True)
    assert second.status_code == 200, second.text
    assert second.json() == {"name": marks_name, "partial": False, "job": None}

    # Plain request (without figure_marks) never gets the file with marks -> 202
    plain_resp = ask(client, doc["id"], kind="m4b")
    assert plain_resp.status_code == 202, plain_resp.text
    plain_job = plain_resp.json()["job"]
    plain_board = app.state.sci2audio.board.get(plain_job["id"])
    assert plain_board is not None
    assert plain_board.settings is not None
    assert "figure_marks" not in plain_board.settings
    plain_done = wait(client, plain_job["id"])
    assert plain_done["state"] == "done", plain_done["error"]
    assert "figure_marks" not in plain_done["progress"]
    plain_name = plain_done["progress"]["name"]
    assert plain_name.endswith(".m4b")
    assert "(figures)" not in plain_name
    assert (folder / plain_name).is_file()
    assert (folder / marks_name).is_file()

    # Plain job page shows no marks note
    plain_page = client.get(f"/jobs/{plain_job['id']}")
    assert plain_page.status_code == 200
    assert 'id="book-marks-note"' not in plain_page.text


def test_mp3_with_figure_marks_is_422(tmp_path: Path) -> None:
    _, client, _ = server(tmp_path)
    doc = made(client)
    resp = ask(client, doc["id"], kind="mp3", figure_marks=True)
    assert resp.status_code == 422


def test_no_marks_document_shows_no_marks_note(tmp_path: Path) -> None:
    _, client, _ = server(tmp_path)
    doc = made(client)  # plain paper with no figures/tables
    done = built(client, doc["id"], kind="m4b", figure_marks=True)
    assert done["progress"]["figure_marks"] == 0
    assert "(figures)" not in done["progress"]["name"]
    page = client.get(f"/jobs/{done['id']}")
    assert page.status_code == 200
    assert 'id="book-marks-note"' in page.text
    assert "no figure or table" in page.text.lower()


def test_partial_with_figure_marks_is_named_partial_figures(tmp_path: Path) -> None:
    _, client, config = server(tmp_path)
    doc = upload(client, CORPUS_IEEE.read_bytes(), CORPUS_IEEE.name)
    assert (
        wait(
            client,
            client.post("/api/v1/jobs", json={"kind": "script", "document": doc["id"]}).json()[
                "id"
            ],
        )["state"]
        == "done"
    )
    # Build chapters [0, 1, 2] then interrupt after first two? Easier: hold after chapter 0,
    # or make chapters [0, 1, 2] via audio job and delete one chapter's MP3 so it is missing!
    job = client.post(
        "/api/v1/jobs",
        json={"kind": "audio", "document": doc["id"], "settings": {"chapters": [0, 1, 2, 3]}},
    )
    assert job.status_code == 202
    assert wait(client, job.json()["id"])["state"] == "done"
    folder = _ieee_folder(config.output_folder)
    # Remove the last chapter's MP3 so chapter 3 is missing (partial book of 0, 1, 2)
    mp3s = sorted(folder.glob("*.mp3"))
    mp3s[-1].unlink()

    done = built(client, doc["id"], kind="m4b", partial_ok=True, figure_marks=True)
    assert done["progress"]["partial"] is True
    assert done["progress"]["name"].endswith(" (partial, figures).m4b")
    assert (folder / done["progress"]["name"]).is_file()


def test_removing_project_with_audiobook_files_removes_figures_m4b(tmp_path: Path) -> None:
    _, client, config = server(tmp_path)
    doc = _made_ieee(client, chapters=[0, 1, 2])
    folder = _ieee_folder(config.output_folder)
    done = built(client, doc["id"], kind="m4b", figure_marks=True)
    marks_file = folder / done["progress"]["name"]
    assert marks_file.is_file()

    removed = client.delete(f"/api/v1/documents/{doc['id']}?keep_audiobook=false")
    assert removed.status_code == 200, removed.text
    assert not marks_file.exists()
