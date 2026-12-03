"""The AI chooser in the server (#1659, ADR 0002): off by default, so a server asks no
model; turned on in Settings through `PUT /api/v1/settings`; a job asks only with the
switch, a key and a spending limit. The decider is always a fake here, every test runs
with the network blocked (`offline`), and no test reads a key of this computer."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from audio_fakes import FakeVoice
from chooser_helpers import FakeDecider
from cli_helpers import FakeSource
from fastapi import FastAPI
from fastapi.testclient import TestClient
from web_helpers import (
    ORIGIN,
    browser,
    make_config,
    offline,  # noqa: F401 - fixture
    wait,
)

from sci2audio.app.choices import CHOICES_FILE
from sci2audio.app.claude import HOST, KEY_VARIABLE, claude_source
from sci2audio.app.cost import CHEAPER_MODEL, DEFAULT_MODEL, MODEL_NAMES, PRICES, PRICES_DATE
from sci2audio.web import create_app

pytestmark = pytest.mark.usefixtures("offline")

# two chapters, one unsure spot each: a bracket that may cite a source or give a date
BOOK = (
    "# Alpha\n\nWe met again (Summer, 2019) at the lake. It was warm.\n\n"
    "# Beta\n\nThey left early (Winter, 2020) for the hills.\n"
)
SECRET = "sk-ant-test-0123456789-never-shown"  # noqa: S105 - no key of anyone: made up for these tests


class Server:
    def __init__(self, tmp_path: Path, missing: str = "", source: Any = "fake") -> None:
        self.config = make_config(tmp_path)
        self.fake = FakeSource(FakeDecider("b"), missing)
        self.voice = FakeVoice()
        self.app: FastAPI = create_app(
            self.config,
            voice=lambda models_dir: self.voice.source(),
            decider=self.fake.source() if source == "fake" else source,
        )

    @property
    def calls(self) -> int:
        assert isinstance(self.fake.decider, FakeDecider)
        return len(self.fake.decider.calls)

    def client(self) -> TestClient:
        client = browser(self.app, self.config)
        client.headers["Origin"] = ORIGIN  # as the page's own script sends
        return client

    def work(self, document: str) -> Path:
        found = self.app.state.sci2audio.store.get(document)
        assert found is not None
        return Path(found.folder)


@pytest.fixture
def server(tmp_path: Path) -> Server:
    return Server(tmp_path)


def saved(client: TestClient) -> dict[str, Any]:
    return dict(client.get("/api/v1/settings").json()["settings"])


def turn_on(client: TestClient, **more: Any) -> None:
    response = client.put("/api/v1/settings", json={**saved(client), "ai": True, **more})
    assert response.status_code == 200, response.text


def open_book(client: TestClient) -> str:
    response = client.post(
        "/api/v1/documents", files={"file": ("book.md", BOOK.encode(), "text/markdown")}
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def job(client: TestClient, kind: str, document: str, **settings: Any) -> dict[str, Any]:
    """The job once it has ended; an audio job replaces the audiobook of an earlier one."""
    body = {"kind": kind, "document": document, "settings": {"language": "en", **settings}}
    if kind == "audio":
        body["overwrite"] = True
    response = client.post("/api/v1/jobs", json=body)
    assert response.status_code == 202, response.text
    return wait(client, response.json()["id"])


# --- off by default ----------------------------------------------------------------------


def test_a_server_as_shipped_has_it_off_and_asks_nothing(server: Server) -> None:
    client = server.client()
    got = client.get("/api/v1/settings").json()
    assert got["settings"]["ai"] is False
    assert got["settings"]["ai_model"] == DEFAULT_MODEL
    assert got["ai"] == {
        "available": True,
        "key": True,
        "sdk": True,
        "host": HOST,
        "prices_date": PRICES_DATE,
        "models": [
            {
                "id": model,
                "name": MODEL_NAMES[model],
                "input": PRICES[model].input,
                "output": PRICES[model].output,
            }
            for model in PRICES
        ],
    }
    document = open_book(client)
    assert job(client, "script", document)["state"] == "done"
    assert job(client, "audio", document)["state"] == "done"
    for path in ("/", "/settings", "/privacy", f"/documents/{document}"):
        assert client.get(path).status_code == 200, path
    assert server.calls == 0
    assert server.fake.made == []
    assert not (server.work(document) / CHOICES_FILE).exists()


def test_a_server_made_without_a_source_says_no_key(tmp_path: Path) -> None:
    server = Server(tmp_path, source=None)
    got = server.client().get("/api/v1/settings").json()["ai"]
    assert (got["available"], got["key"]) == (False, False)


@pytest.mark.parametrize(
    ("missing", "key", "sdk"), [("key", False, True), ("library", True, False)]
)
def test_the_answer_says_what_is_missing(
    tmp_path: Path, missing: str, key: bool, sdk: bool
) -> None:
    server = Server(tmp_path, missing=missing)
    got = server.client().get("/api/v1/settings").json()["ai"]
    assert (got["available"], got["key"], got["sdk"]) == (False, key, sdk)


def test_a_source_that_fails_reads_as_none(tmp_path: Path) -> None:
    def broken() -> bool:
        raise RuntimeError("no")

    source = FakeSource(FakeDecider("b")).source()
    server = Server(tmp_path, source=type(source)(source.make, broken, HOST, broken))  # type: ignore[arg-type]
    client = server.client()
    assert client.get("/api/v1/settings").json()["ai"]["available"] is False
    assert client.get("/settings").status_code == 200


# --- the switch ----------------------------------------------------------------------------


def test_the_switch_and_the_model_are_saved(server: Server) -> None:
    client = server.client()
    turn_on(client, ai_model=CHEAPER_MODEL)
    assert saved(client)["ai"] is True
    assert saved(client)["ai_model"] == CHEAPER_MODEL
    kept = json.loads(server.config.config_file.read_text(encoding="utf-8"))
    assert kept["ai"] is True
    assert kept["ai_model"] == CHEAPER_MODEL
    assert server.calls == 0


@pytest.mark.parametrize("value", ["true", 1, 0, None, "on", [True]])
def test_the_switch_takes_only_true_or_false(server: Server, value: Any) -> None:
    client = server.client()
    response = client.put("/api/v1/settings", json={**saved(client), "ai": value})
    assert response.status_code == 422, response.text
    assert saved(client)["ai"] is False


def test_an_unknown_model_is_refused(server: Server) -> None:
    client = server.client()
    response = client.put("/api/v1/settings", json={**saved(client), "ai_model": "gpt-9"})
    assert response.status_code == 422, response.text
    assert "ai_model" in response.json()["message"]
    assert saved(client)["ai_model"] == DEFAULT_MODEL


def test_the_switch_needs_the_token_and_the_origin(server: Server) -> None:
    anonymous = TestClient(server.app, base_url=ORIGIN)
    assert anonymous.get("/api/v1/settings").status_code == 401
    assert anonymous.put("/api/v1/settings", json={"ai": True}).status_code == 401
    client = browser(server.app, server.config)  # the cookie, but no Origin
    assert client.put("/api/v1/settings", json={"ai": True}).status_code == 403
    assert not server.config.config_file.exists()


# --- the key ---------------------------------------------------------------------------------


def test_the_key_is_in_no_answer_page_or_file(tmp_path: Path) -> None:
    """The real source with a made-up key: nothing the server answers or writes holds it.
    No job with a spending limit runs here, so the source never makes a client."""
    server = Server(tmp_path, source=claude_source({KEY_VARIABLE: SECRET}))
    client = server.client()
    turn_on(client)
    document = open_book(client)
    assert job(client, "script", document)["state"] == "done"
    assert job(client, "audio", document)["state"] == "done"  # no limit: no request
    seen = [client.get("/api/v1/settings").text, client.get("/openapi.json").text]
    seen += [client.get(f"/api/v1/documents/{document}/report").text]
    for path in ("/", "/settings", "/privacy", f"/documents/{document}"):
        for language in ("en", "de"):
            client.cookies.set("sci2audio-language", language)
            answer = client.get(path)
            assert answer.status_code == 200, path
            seen.append(answer.text)
    for folder in (server.config.config_file.parent, server.config.work_root):
        seen += [
            file.read_text(encoding="utf-8", errors="replace")
            for file in folder.rglob("*")
            if file.is_file()
        ]
    assert len(seen) > 12
    for text in seen:
        assert SECRET not in text
        assert SECRET[:12] not in text


# --- the Settings page -----------------------------------------------------------------------


def panel(page: str) -> str:
    return page.split('aria-labelledby="ai-head"')[1].split("</section>")[0]


def test_settings_shows_the_switch_off_by_default(server: Server) -> None:
    page = panel(server.client().get("/settings").text)
    assert 'id="settings-ai"' in page
    assert "checked" not in page.split('id="settings-ai"')[1].split(">")[0]
    assert f'<option value="{DEFAULT_MODEL}" selected>' in page
    assert f'<option value="{CHEAPER_MODEL}">' in page
    assert 'href="/privacy#ai"' in page
    assert KEY_VARIABLE in page
    assert PRICES_DATE in page
    assert "http" not in page  # no web address in a template


def test_settings_shows_what_was_saved_and_what_is_missing(tmp_path: Path) -> None:
    server = Server(tmp_path, missing="key")
    client = server.client()
    turn_on(client, ai_model=CHEAPER_MODEL)
    page = panel(client.get("/settings").text)
    assert "checked" in page.split('id="settings-ai"')[1].split(">")[0]
    assert f'<option value="{CHEAPER_MODEL}" selected>' in page
    status = page.split('id="ai-status"')[1].split("</p>")[0]
    assert f"No key was found in {KEY_VARIABLE}" in status
    library = Server(tmp_path / "second", missing="library")
    status = panel(library.client().get("/settings").text).split('id="ai-status"')[1]
    assert "is not installed" in status.split("</p>")[0]


def test_settings_in_german(server: Server) -> None:
    client = server.client()
    client.cookies.set("sci2audio-language", "de")
    page = panel(client.get("/settings").text)
    assert "KI-Auswahl" in page
    assert "Ein Schlüssel wurde in ANTHROPIC_API_KEY gefunden" in page
    assert "0,10" in page  # the cheaper model's price with the German decimal sign


# --- jobs ------------------------------------------------------------------------------------


def test_an_audio_job_without_a_limit_runs_and_asks_nothing(server: Server) -> None:
    client = server.client()
    document = open_book(client)
    ended = job(client, "audio", document, ai=True)
    assert ended["state"] == "done", ended
    assert ended["settings"]["ai"] is True
    assert "ai_limit" not in ended["settings"]
    assert server.calls == 0
    assert not (server.work(document) / CHOICES_FILE).exists()


def test_an_audio_job_with_a_limit_asks_the_fake(server: Server) -> None:
    client = server.client()
    document = open_book(client)
    ended = job(client, "audio", document, ai=True, ai_model=CHEAPER_MODEL, ai_limit=0.5)
    assert ended["state"] == "done", ended
    assert server.calls == 1
    assert server.fake.made == [CHEAPER_MODEL]
    kept = json.loads((server.work(document) / CHOICES_FILE).read_text(encoding="utf-8"))
    assert sorted(kept["answers"].values()) == ["b", "b"]
    # the second job of the same document replays the answers
    again = job(client, "audio", document, ai=True, ai_model=CHEAPER_MODEL, ai_limit=0.5)
    assert again["state"] == "done", again
    assert server.calls == 1


def test_a_script_job_never_asks(server: Server) -> None:
    client = server.client()
    turn_on(client)
    document = open_book(client)
    assert job(client, "script", document)["state"] == "done"
    report = client.get(f"/api/v1/documents/{document}/report").json()
    assert report["chooser"]["spots"] == 2
    assert server.calls == 0
    assert server.fake.made == []


def test_a_limit_of_zero_asks_nothing(server: Server) -> None:
    client = server.client()
    document = open_book(client)
    assert job(client, "audio", document, ai=True, ai_limit=0.0)["state"] == "done"
    assert server.calls == 0


@pytest.mark.parametrize("limit", ['"proposed"', "-0.5", "NaN", "Infinity", "true", '"0.5"'])
def test_a_limit_that_is_no_amount_is_refused(server: Server, limit: str) -> None:
    client = server.client()
    document = open_book(client)
    body = (
        f'{{"kind": "audio", "document": "{document}", '
        f'"settings": {{"ai": true, "ai_limit": {limit}}}}}'
    )
    response = client.post(
        "/api/v1/jobs", content=body, headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 422, response.text
    assert server.calls == 0
