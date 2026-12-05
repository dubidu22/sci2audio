"""The AI chooser in the server (#1659, ADR 0002): off by default, so a server asks no
model; turned on in Settings through `PUT /api/v1/settings`; a job asks only with the
switch, a key and a spending limit. The decider is always a fake here, every test runs
with the network blocked (`offline`), and no test reads a key of this computer."""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any

import pytest
from audio_fakes import FakeVoice
from chooser_helpers import FakeDecider, MemoryKeys, MemoryStore
from cli_helpers import FakeSource
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_web_player import readalong, record
from web_helpers import (
    ORIGIN,
    anonymous,
    browser,
    make_config,
    offline,  # noqa: F401 - fixture
    wait,
)

from sci2audio import __version__
from sci2audio.app.audiobook import Made
from sci2audio.app.choices import CHOICES_FILE
from sci2audio.app.chooser import questions_of
from sci2audio.app.claude import HOST, KEY_VARIABLE, claude_source
from sci2audio.app.cost import CHEAPER_MODEL, DEFAULT_MODEL, MODEL_NAMES, PRICES, PRICES_DATE
from sci2audio.testing.documents import make_document
from sci2audio.textprep import BUILT_IN_STEPS
from sci2audio.web import create_app, pages
from sci2audio.web.i18n import strings
from sci2audio.web.jobs import JobKind, JobRecord
from sci2audio.web.player import (
    RECORD,
    Answers,
    StepRuns,
    _settled,
    _steps_key,
    build_view,
    web_record_of,
    write_record,
)

pytestmark = pytest.mark.usefixtures("offline")

# two chapters, one unsure spot each: a bracket that may cite a source or give a date
BOOK = (
    "# Alpha\n\nWe met again (Summer, 2019) at the lake. It was warm.\n\n"
    "# Beta\n\nThey left early (Winter, 2020) for the hills.\n"
)
SECRET = "sk-ant-test-0123456789-never-shown"  # noqa: S105 - no key of anyone: made up for these tests


class Server:
    def __init__(
        self, tmp_path: Path, missing: str = "", source: Any = "fake", keys: Any = None
    ) -> None:
        self.config = make_config(tmp_path)
        self.fake = FakeSource(FakeDecider("b"), missing)
        self.voice = FakeVoice()
        self.app: FastAPI = create_app(
            self.config,
            voice=lambda models_dir: self.voice.source(),
            decider=self.fake.source() if source == "fake" else source,
            keys=keys,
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


# --- the job card (#1660) --------------------------------------------------------------------

NBSP = "\u00a0"


def spending(**changes: Any) -> dict[str, Any]:
    """The chooser's figures as an audio job's progress carries them: 34 of 96 decided."""
    figures = {
        "model": DEFAULT_MODEL,
        "spots": 100,
        "stored": 4,
        "to_ask": 96,
        "decided": 34,
        "requests": 5,
        "requests_done": 2,
        "usage": {
            "input": 12000,
            "output": 300,
            "cache_read": 30,
            "cache_write": 10,
            "requests": 2,
        },
        "cost": 0.11,
        "spent_before": 0.0,
        "estimate": 0.13,
        "proposed": 0.5,
        "limit": 0.5,
        "stopped": "",
        "prices_date": PRICES_DATE,
    }
    return {**figures, **changes}


def test_the_running_card_has_no_ai_line_without_the_chooser() -> None:
    for progress in ({"phase": "speaking", "chapters": 2}, {"phase": "speaking", "ai": None}):
        assert pages._running_lines(strings("en"), progress)["ai"] == ""


def test_the_running_card_says_what_the_chooser_decided_and_spent() -> None:
    progress = {"phase": "choosing", "ai": spending()}
    english = pages._running_lines(strings("en"), progress)
    assert english["head"] == "Deciding unsure spots with AI"
    assert english["ai"] == "AI: 34 of 96 unsure spots decided, 12340 tokens, about $0.11 of $0.50"
    german = pages._running_lines(strings("de"), progress)
    assert german["ai"] == (
        f"KI: 34 von 96 unsicheren Stellen entschieden, 12340 Token, etwa 0,11{NBSP}$ "
        f"von 0,50{NBSP}$"
    )
    one = pages._running_lines(strings("en"), {"ai": spending(to_ask=1, decided=1, cost=0.001)})
    assert one["ai"] == "AI: 1 of 1 unsure spot decided, 12340 tokens, under $0.01 of $0.50"


@pytest.mark.parametrize(
    ("stopped", "english", "german"),
    [
        (
            "limit",
            "the limit was reached: 62 spots left to the rules",
            "die Grenze ist erreicht: 62 Stellen bleiben den Regeln",
        ),
        (
            "no-key",
            "no model could be asked on this computer: 62 spots left to the rules",
            "auf diesem Computer konnte kein Modell gefragt werden: 62 Stellen bleiben den Regeln",
        ),
        (
            "network",
            "the service could not be reached: 62 spots left to the rules",
            "der Dienst war nicht zu erreichen: 62 Stellen bleiben den Regeln",
        ),
        (
            "something-new",
            "a request failed: 62 spots left to the rules",
            "eine Anfrage ist fehlgeschlagen: 62 Stellen bleiben den Regeln",
        ),
    ],
)
def test_the_running_card_says_why_the_chooser_stopped(
    stopped: str, english: str, german: str
) -> None:
    progress = {"phase": "speaking", "ai": spending(stopped=stopped)}
    start = "AI: 34 of 96 unsure spots decided, 12340 tokens, about $0.11 of $0.50; "
    assert pages._running_lines(strings("en"), progress)["ai"] == start + english
    assert pages._running_lines(strings("de"), progress)["ai"].endswith("; " + german)


def test_every_reason_the_chooser_stops_for_has_its_words() -> None:
    for language in ("en", "de"):
        table = strings(language).table
        for why in pages.AI_STOPS:
            assert f"ai.stopped_{why}" in table, (language, why)
    reasons = {why.replace("_", "-") for why in pages.AI_STOPS}
    assert reasons >= {"limit", "no-limit", "no-key", "cancelled", "key", "model", "billing"}
    assert reasons >= {"rate", "network", "error"}


def test_a_line_that_cannot_be_read_is_left_out() -> None:
    for ai in ("yes", {"to_ask": "many"}, {"usage": 3}, []):
        assert pages._running_lines(strings("en"), {"phase": "choosing", "ai": ai})["ai"] == ""


def reports(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Every progress an audio job reports from here on, in order."""
    seen: list[dict[str, Any]] = []
    report = JobRecord.report

    def noted(self: JobRecord, progress: dict[str, Any]) -> None:
        if self.kind is JobKind.AUDIO:
            seen.append(progress)
        report(self, progress)

    monkeypatch.setattr(JobRecord, "report", noted)
    return seen


def card(client: TestClient, ended: dict[str, Any]) -> str:
    page = client.get(f"/jobs/{ended['id']}")
    assert page.status_code == 200, page.text
    return page.text.split('id="making"', 1)[1].split("</section>", 1)[0]


def ai_line(text: str) -> str:
    assert text.count('id="job-ai"') == 1, text
    return html.unescape(text.split('id="job-ai"', 1)[1].split(">", 1)[1].split("</p>", 1)[0])


def test_the_job_tells_the_cost_while_it_runs_and_when_it_is_done(
    server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = reports(monkeypatch)
    client = server.client()
    document = open_book(client)
    ended = job(client, "audio", document, ai=True, ai_limit=0.5)
    assert ended["state"] == "done", ended
    choosing = [progress for progress in seen if progress["phase"] == "choosing"]
    assert choosing, seen
    assert choosing[0]["ai"]["decided"] == 0
    assert choosing[-1]["ai"]["decided"] == 2
    # the figures stay on the card while the chapters are spoken, and on a paused or failed one
    later = seen[seen.index(choosing[-1]) + 1 : -1]
    assert later
    assert all(progress["ai"] == choosing[-1]["ai"] for progress in later)
    final = ended["progress"]["ai"]
    assert (final["spots"], final["decided"], final["stopped"]) == (2, 2, "")
    assert final["usage"]["input"] + final["usage"]["output"] == 120
    assert ai_line(card(client, ended)) == (
        f"AI: 2 of 2 unsure spots decided, 120 tokens, under $0.01 "
        f"(estimate, prices of {PRICES_DATE})"
    )
    client.cookies.set("sci2audio-language", "de")
    assert ai_line(card(client, ended)) == (
        f"KI: 2 von 2 unsicheren Stellen entschieden, 120 Token, unter 0,01{NBSP}$ "
        f"(Schätzung, Preise vom {PRICES_DATE})"
    )


def test_a_job_without_the_chooser_tells_nothing_of_it(
    server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = reports(monkeypatch)
    client = server.client()
    document = open_book(client)
    ended = job(client, "audio", document)
    assert ended["state"] == "done", ended
    assert "ai" not in ended["progress"]
    assert all(progress.get("ai") is None for progress in seen)
    text = card(client, ended)
    assert "job-ai" not in text
    assert "AI" not in text


def test_the_done_card_says_when_no_model_could_be_asked(tmp_path: Path) -> None:
    server = Server(tmp_path, missing="key")
    client = server.client()
    document = open_book(client)
    ended = job(client, "audio", document, ai=True, ai_limit=0.5)
    assert ended["state"] == "done", ended
    assert ended["progress"]["ai"]["stopped"] == "no-key"
    assert ai_line(card(client, ended)) == (
        f"AI: 0 of 2 unsure spots decided, 0 tokens, $0.00 (estimate, prices of {PRICES_DATE}); "
        "no model could be asked on this computer: 2 spots left to the rules"
    )


def test_the_done_card_says_when_everything_was_decided_before(server: Server) -> None:
    client = server.client()
    document = open_book(client)
    job(client, "audio", document, ai=True, ai_limit=0.5)
    again = job(client, "audio", document, ai=True, ai_limit=0.5)
    assert again["state"] == "done", again
    assert ai_line(card(client, again)) == (
        "AI: 2 unsure spots, all decided before, so nothing was sent"
    )


def test_a_paused_card_keeps_the_figures() -> None:
    lines = pages._ai_done(strings("en"), spending(stopped="cancelled"))
    assert lines == (
        f"AI: 34 of 96 unsure spots decided, 12340 tokens, about $0.11 "
        f"(estimate, prices of {PRICES_DATE}); the job was stopped: 62 spots left to the rules"
    )
    assert pages._ai_done(strings("en"), spending(spots=0, to_ask=0, decided=0)) == (
        "AI: no unsure spots in this text"
    )
    assert pages._ai_done(strings("en"), None) == ""


# --- the check table (#1660) -----------------------------------------------------------------


def test_the_check_table_tags_a_change_a_model_decided() -> None:
    edit = {"kind": "replace", "status": "accepted", "spoken": True, "original": "(Name, 2019)"}
    plain = pages._row({**edit, "said": "in 2019"}, {}, strings("en"))
    assert (plain.status, plain.decided) == ("applied", False)
    decided = {**edit, "said": "in 2019", "decided": {"by": DEFAULT_MODEL}}
    assert pages._row(decided, {}, strings("en")).decided is True
    assert pages._row({**edit, "decided": "yes"}, {}, strings("en")).decided is False


def test_prepare_lists_what_a_model_decided_to_read_as_printed(server: Server) -> None:
    client = server.client()
    turn_on(client)
    document = open_book(client)
    assert job(client, "script", document)["state"] == "done"
    before = client.get(f"/documents/{document}").text
    assert 'id="ai-decided"' not in before  # nothing is decided yet
    job(client, "audio", document, ai=True, ai_limit=0.5)
    assert job(client, "script", document)["state"] == "done"
    page = client.get(f"/documents/{document}").text
    assert page.count('id="ai-decided"') == 1
    block = page.split('id="ai-decided"', 1)[1].split("</details>", 1)[0]
    assert "Decided by AI (2)" in block
    assert block.count("<li>") == 2
    assert "(Summer, 2019)" in block
    assert "a date or period, read as printed" in block
    client.cookies.set("sci2audio-language", "de")
    german = client.get(f"/documents/{document}").text
    assert "Von der KI entschieden (2)" in german.split('id="ai-decided"', 1)[1]


def test_prepare_has_no_such_list_with_the_chooser_off(server: Server) -> None:
    client = server.client()
    document = open_book(client)
    assert job(client, "script", document)["state"] == "done"
    assert "ai-decided" not in client.get(f"/documents/{document}").text


# --- Listen (#1660) --------------------------------------------------------------------------


def listen(client: TestClient, document: str) -> str:
    page = client.get(f"/documents/{document}/listen")
    assert page.status_code == 200, page.text
    return page.text


def runs(server: Server) -> int:
    return len(server.app.state.sci2audio.step_runs)


def test_listen_shows_a_bracket_the_model_kept_as_read(server: Server) -> None:
    client = server.client()
    document = open_book(client)
    assert job(client, "audio", document)["state"] == "done"
    by_the_rules = listen(client, document)
    assert by_the_rules.count('<s class="cut">') == 2  # the rules remove both brackets
    assert job(client, "audio", document, ai=True, ai_limit=0.5)["state"] == "done"
    asked = server.calls
    decided = listen(client, document)
    assert '<s class="cut">' not in decided  # the fake reads both as dates, as printed
    assert "(Summer, 2019)" in decided
    kept = runs(server)
    assert listen(client, document) == decided
    assert runs(server) == kept  # the second load reuses the kept run
    assert server.calls == asked  # and Listen never asks
    assert server.fake.made == [DEFAULT_MODEL]


def test_listen_makes_a_new_run_when_the_stored_answers_change(server: Server) -> None:
    client = server.client()
    document = open_book(client)
    assert job(client, "audio", document, ai=True, ai_limit=0.5)["state"] == "done"
    assert '<s class="cut">' not in listen(client, document)
    kept = runs(server)
    file = server.work(document) / CHOICES_FILE
    stored = json.loads(file.read_text(encoding="utf-8"))
    first = sorted(stored["answers"])[0]
    stored["answers"][first] = "a"
    file.write_text(json.dumps(stored), encoding="utf-8")
    assert listen(client, document).count('<s class="cut">') == 1
    assert runs(server) == kept + 1
    file.unlink()  # no stored answer: the rules' own reading
    assert listen(client, document).count('<s class="cut">') == 2


def test_listen_reads_no_stored_answer_for_an_audiobook_made_without_the_chooser(
    server: Server,
) -> None:
    client = server.client()
    document = open_book(client)
    assert job(client, "audio", document, ai=True, ai_limit=0.5)["state"] == "done"
    assert job(client, "audio", document)["state"] == "done"  # made again, by the rules
    assert (server.work(document) / CHOICES_FILE).exists()
    assert listen(client, document).count('<s class="cut">') == 2


# a defined long form holding a doubt: the rule reads the "m" after "2" as metres, the fake
# answers "b", a variable read as printed, and the long form's reading takes the choice
# (#1754, #1758)
DEFINED = "Here x = 2 m Mean Error (MME) holds. The MME fell.\n"


def glossary_entry(page: str) -> str:
    entry = page.split('id="glossary-term-0"', 1)[1].split("</div>", 1)[0]
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", entry.split(">", 1)[1])).split())


def test_listen_names_a_term_as_the_stored_answers_read_its_long_form(server: Server) -> None:
    client = server.client()
    response = client.post(
        "/api/v1/documents", files={"file": ("paper.md", DEFINED.encode(), "text/markdown")}
    )
    assert response.status_code == 201, response.text
    document = str(response.json()["id"])
    assert job(client, "audio", document)["state"] == "done"
    assert glossary_entry(listen(client, document)).startswith("MME metres Mean Error")
    assert job(client, "audio", document, ai=True, ai_limit=0.5)["state"] == "done"
    assert server.calls == 1
    page = listen(client, document)
    assert "read as “metres”" not in page  # the voice said the "m" as printed
    # the panel, and the tooltip, which shows the panel's entry
    assert glossary_entry(page).startswith("MME m Mean Error")
    assert glossary_entry(listen(client, document)) == glossary_entry(page)  # the kept run


def test_a_view_drawn_without_a_kept_run_names_the_term_as_the_stored_answers_read_it() -> None:
    document = make_document([("paragraph", DEFINED.strip())])
    run = _settled(document, frozenset(), BUILT_IN_STEPS).run
    [(doubt, question)] = questions_of(run, DEFAULT_MODEL)
    store = MemoryStore({question.key: "b"})
    data = readalong([(0, 0, len(DEFINED.strip()))])
    played = record(chunks=1, made_with=__version__, switched_off=frozenset())
    view = build_view(document, played, data, BUILT_IN_STEPS, answers=Answers(DEFAULT_MODEL, store))
    assert doubt.doubt.rule == "a"  # the rule's unit, "metres"
    assert [(row.short, row.long) for row in view.glossary] == [("MME", "m Mean Error")]


def test_the_kept_runs_key_is_as_before_without_the_chooser() -> None:
    document = make_document([("paragraph", "We met again (Summer, 2019) at the lake.")])
    kept = StepRuns()
    run = kept.settled(("id", "digest", "stamp"), document, frozenset(), BUILT_IN_STEPS)
    assert list(kept._runs) == [
        (("id", "digest", "stamp"), frozenset(), _steps_key(BUILT_IN_STEPS), __version__)
    ]
    assert kept.settled(("id", "digest", "stamp"), document, frozenset(), BUILT_IN_STEPS) is run
    answers = Answers(DEFAULT_MODEL, MemoryStore())
    other = kept.settled(("id", "digest", "stamp"), document, frozenset(), BUILT_IN_STEPS, answers)
    assert other is not run
    assert len(kept) == 2
    assert list(other.run.accepted) == list(run.run.accepted)


def test_the_webs_record_names_the_chooser_only_when_it_is_on(tmp_path: Path) -> None:
    off = Made("af_heart", frozenset(), frozenset(), "1.0")
    write_record(tmp_path, "0123456789abcdef", tmp_path / "out", off)
    text = (tmp_path / RECORD).read_text(encoding="utf-8")
    assert "ai" not in json.loads(text)["made"]
    assert web_record_of(text, "0123456789abcdef")[1] == off
    on = Made("af_heart", frozenset(), frozenset(), "1.0", ai=True, ai_model=CHEAPER_MODEL)
    write_record(tmp_path, "0123456789abcdef", tmp_path / "out", on)
    text = (tmp_path / RECORD).read_text(encoding="utf-8")
    assert web_record_of(text, "0123456789abcdef")[1] == on
    # a note whose chooser part is not as written reads as made without it
    data = json.loads(text)
    data["made"]["ai"] = "yes"
    assert web_record_of(json.dumps(data), "0123456789abcdef")[1] == off


# --- the key stored in the system keychain (#1689) -------------------------------------------

STORED = "sk-ant-test-5555555555-kept-in-the-keychain"
NAMED = "sk-ant-test-7777777777-in-the-variable"
TROUBLE = "keychain says: user canceled (sk-ant-trouble-text)"


def keyed(tmp_path: Path, keys: MemoryKeys, environ: dict[str, str] | None = None) -> Server:
    """A server with the real source on a made-up environment and a store in memory."""
    return Server(tmp_path, source=claude_source(environ or {}, keys), keys=keys)


def status_of(page: str) -> str:
    return html.unescape(panel(page).split('id="ai-status">')[1].split("</p>")[0])


def key_form(page: str) -> str:
    return panel(page).split('id="ai-key"')[1].split("</form>")[0]


def test_with_the_switch_off_nothing_looks_in_the_store(tmp_path: Path) -> None:
    keys = MemoryKeys(STORED)
    server = keyed(tmp_path, keys)
    client = server.client()
    page = client.get("/settings").text
    assert 'id="ai-key"' in panel(page)
    assert key_form(page).split(">")[0].endswith(" hidden")  # drawn, not shown
    assert status_of(page).startswith(f"No key was found in {KEY_VARIABLE}")  # as before
    assert client.get("/api/v1/settings").json()["ai"]["key"] is False
    view = client.get("/api/v1/ai/key").json()
    assert view["shown"] is False
    assert (view["stored"], view["usable"]) == (False, False)
    document = open_book(client)
    assert job(client, "script", document)["state"] == "done"
    assert job(client, "audio", document, ai_limit=1.0)["state"] == "done"
    for path in ("/", f"/documents/{document}", "/privacy"):
        assert client.get(path).status_code == 200
    assert keys.calls == []


def test_a_page_of_a_report_made_with_the_chooser_reads_no_store_once_it_is_off(
    tmp_path: Path,
) -> None:
    keys = MemoryKeys(STORED)
    server = keyed(tmp_path, keys)
    client = server.client()
    turn_on(client)
    document = open_book(client)
    assert job(client, "script", document)["state"] == "done"
    response = client.put("/api/v1/settings", json={**saved(client), "ai": False})
    assert response.status_code == 200
    keys.calls.clear()
    assert client.get(f"/documents/{document}").status_code == 200
    assert client.get("/api/v1/settings").status_code == 200
    assert keys.calls == []


def test_with_the_switch_on_the_field_is_shown_empty(tmp_path: Path) -> None:
    keys = MemoryKeys(STORED)
    client = keyed(tmp_path, keys).client()
    turn_on(client)
    form = key_form(client.get("/settings").text)
    assert " hidden" not in form.split(">")[0]
    field = form.split('id="settings-ai-key"')[1].split(">")[0]
    assert 'type="password"' in form.split('id="settings-ai-key"')[0].split("<input")[-1] + field
    assert 'autocomplete="off"' in field
    assert "value=" not in field
    assert 'id="ai-key-remove"' in form
    assert " hidden" not in form.split('id="ai-key-remove"')[1].split(">")[0]


def test_storing_a_key_puts_it_once_and_the_answer_does_not_hold_it(tmp_path: Path) -> None:
    keys = MemoryKeys()
    client = keyed(tmp_path, keys).client()
    turn_on(client)
    remove = key_form(client.get("/settings").text).split('id="ai-key-remove"')[1]
    assert remove.split(">")[0].endswith(" hidden")  # nothing stored yet
    keys.calls.clear()
    response = client.post("/api/v1/ai/key", json={"key": f"  {STORED}\n"})
    assert response.status_code == 200, response.text
    assert keys.calls.count("put") == 1
    assert keys.key == STORED
    assert STORED not in response.text
    assert response.json()["stored"] is True
    assert "system keychain is used" in response.json()["status"]
    assert "system keychain is used" in status_of(client.get("/settings").text)


@pytest.mark.parametrize(
    "body",
    [
        {"key": "sk-ant secret-with-a-space"},
        {"key": "sk-ant-sécret-not-ascii"},
        {"key": "sk-ant-" + "s" * 600},
        {"key": "sk-ant-secret\u0000control"},
        {"key": ""},
        {"key": "   "},
        {"key": 4242424242},
        {"key": ["sk-ant-secret-in-a-list"]},
        {"key": {"sk-ant-secret-as-a-name": 1}},
        {"other": "sk-ant-secret-elsewhere"},
    ],
)
def test_a_key_that_is_no_key_is_refused_without_repeating_it(
    tmp_path: Path, body: dict[str, Any]
) -> None:
    keys = MemoryKeys()
    client = keyed(tmp_path, keys).client()
    turn_on(client)
    keys.calls.clear()
    response = client.post("/api/v1/ai/key", json=body)
    assert response.status_code == 422, response.text
    assert "put" not in keys.calls
    for value in body.values():
        for part in re.findall(r"[\w-]{6,}", json.dumps(value)):
            assert part not in response.text
    assert "secret" not in response.text


def test_a_body_that_is_no_json_is_refused_without_repeating_it(tmp_path: Path) -> None:
    keys = MemoryKeys()
    client = keyed(tmp_path, keys).client()
    turn_on(client)
    response = client.post(
        "/api/v1/ai/key",
        content=b'{"key": "sk-ant-secret-unterminated',
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 422, response.text
    assert "secret" not in response.text
    assert "put" not in keys.calls


def test_storing_needs_the_token_and_the_origin(tmp_path: Path) -> None:
    keys = MemoryKeys()
    server = keyed(tmp_path, keys)
    turn_on(server.client())
    body = {"key": STORED}
    assert anonymous(server.app).post("/api/v1/ai/key", json=body).status_code == 401
    cookie_only = browser(server.app, server.config)  # no Origin
    assert cookie_only.post("/api/v1/ai/key", json=body).status_code == 403
    assert cookie_only.delete("/api/v1/ai/key").status_code == 403
    other = browser(server.app, server.config)
    other.headers["Origin"] = "http://127.0.0.1:1"
    assert other.post("/api/v1/ai/key", json=body).status_code == 403
    assert "put" not in keys.calls
    assert "remove" not in keys.calls


def test_removing_the_key_removes_it(tmp_path: Path) -> None:
    keys = MemoryKeys(STORED)
    client = keyed(tmp_path, keys).client()
    turn_on(client)
    response = client.delete("/api/v1/ai/key")
    assert response.status_code == 200, response.text
    assert keys.calls.count("remove") == 1
    assert keys.key == ""
    assert response.json()["stored"] is False
    assert status_of(client.get("/settings").text).startswith("No key was found")


def test_with_the_switch_off_the_key_is_neither_stored_nor_removed(tmp_path: Path) -> None:
    keys = MemoryKeys(STORED)
    client = keyed(tmp_path, keys).client()
    for response in (
        client.post("/api/v1/ai/key", json={"key": NAMED}),
        client.delete("/api/v1/ai/key"),
    ):
        assert response.status_code == 409, response.text
        assert response.json()["error"] == "ai-off"
    assert keys.calls == []
    assert keys.key == STORED


def test_a_store_that_fails_is_no_key_and_its_words_show_nowhere(tmp_path: Path) -> None:
    keys = MemoryKeys(STORED, failing=TROUBLE)
    client = keyed(tmp_path, keys).client()
    turn_on(client)
    page = client.get("/settings")
    assert page.status_code == 200
    assert status_of(page.text).startswith("No key was found")
    stored = client.post("/api/v1/ai/key", json={"key": NAMED})
    removed = client.delete("/api/v1/ai/key")
    for response in (stored, removed):
        assert response.status_code == 503, response.text
        assert response.json()["error"] == "keychain-failed"
    for text in (page.text, stored.text, removed.text, client.get("/api/v1/ai/key").text):
        assert "user canceled" not in text
        assert "sk-ant-trouble-text" not in text
        assert NAMED not in text


def test_a_server_without_a_store_has_no_usable_keychain(tmp_path: Path) -> None:
    client = Server(tmp_path, source=claude_source({})).client()
    turn_on(client)
    view = client.get("/api/v1/ai/key").json()
    assert (view["shown"], view["usable"], view["stored"]) == (True, False, False)
    response = client.post("/api/v1/ai/key", json={"key": NAMED})
    assert response.status_code == 503
    assert response.json()["error"] == "keychain-failed"


@pytest.mark.parametrize(
    ("environ", "stored", "can", "english", "german"),
    [
        (
            {KEY_VARIABLE: NAMED},
            "",
            True,
            f"The key in {KEY_VARIABLE} is used.",
            f"Der Schlüssel in {KEY_VARIABLE} wird verwendet.",
        ),
        (
            {KEY_VARIABLE: NAMED},
            STORED,
            True,
            f"The key in {KEY_VARIABLE} is used. The key stored in the system keychain is used "
            f"when {KEY_VARIABLE} is not set.",
            f"Der Schlüssel in {KEY_VARIABLE} wird verwendet. Der im Schlüsselbund des Systems "
            f"gespeicherte Schlüssel wird verwendet, wenn {KEY_VARIABLE} nicht gesetzt ist.",
        ),
        (
            {},
            STORED,
            True,
            "The key stored in the system keychain is used.",
            "Der im Schlüsselbund des Systems gespeicherte Schlüssel wird verwendet.",
        ),
        (
            {},
            "",
            True,
            f"No key was found in {KEY_VARIABLE} or in the system keychain.",
            f"Weder in {KEY_VARIABLE} noch im Schlüsselbund des Systems wurde ein Schlüssel "
            "gefunden.",
        ),
        (
            {},
            "",
            False,
            "This computer has no system keychain sci2audio can use",
            "Dieser Computer hat keinen Schlüsselbund, den sci2audio verwenden kann",
        ),
    ],
)
def test_the_status_names_where_the_key_comes_from(
    tmp_path: Path,
    environ: dict[str, str],
    stored: str,
    can: bool,
    english: str,
    german: str,
) -> None:
    keys = MemoryKeys(stored, can=can)
    client = keyed(tmp_path, keys, environ).client()
    turn_on(client)
    assert english in status_of(client.get("/settings").text)
    assert english in client.get("/api/v1/ai/key").json()["status"]
    client.cookies.set("sci2audio-language", "de")
    assert german in status_of(client.get("/settings").text)
    assert german in client.get("/api/v1/ai/key").json()["status"]
    form = key_form(client.get("/settings").text)
    assert f'data-usable="{"yes" if can else "no"}"' in form
    if not can:
        assert KEY_VARIABLE in status_of(client.get("/settings").text)
        assert "docs/installing.md" in status_of(client.get("/settings").text)


def test_the_stored_key_is_in_no_page_answer_or_file(tmp_path: Path) -> None:
    """A sentinel key in the store: nothing the server answers or writes holds it."""
    keys = MemoryKeys()
    server = keyed(tmp_path, keys)
    client = server.client()
    turn_on(client)
    stored = client.post("/api/v1/ai/key", json={"key": STORED})
    assert stored.status_code == 200
    document = open_book(client)
    assert job(client, "script", document)["state"] == "done"
    assert job(client, "audio", document)["state"] == "done"  # no limit: no request
    seen = [stored.text, client.get("/api/v1/settings").text, client.get("/openapi.json").text]
    seen += [client.get("/api/v1/ai/key").text]
    seen += [client.get(f"/api/v1/documents/{document}/report").text]
    for path in ("/", "/settings", "/privacy", f"/documents/{document}"):
        for language in ("en", "de"):
            client.cookies.set("sci2audio-language", language)
            answer = client.get(path)
            assert answer.status_code == 200, path
            seen.append(answer.text)
    seen.append(client.delete("/api/v1/ai/key").text)
    for folder in (server.config.config_file.parent, server.config.work_root):
        seen += [
            file.read_text(encoding="utf-8", errors="replace")
            for file in folder.rglob("*")
            if file.is_file()
        ]
    assert server.config.config_file.is_file()
    assert len(seen) > 14
    for text in seen:
        assert STORED not in text
        assert STORED[:16] not in text
        assert STORED[-12:] not in text
