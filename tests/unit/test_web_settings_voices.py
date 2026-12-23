"""Settings (D-139 through the API) and the voice list and download with consent (D-203)."""

from __future__ import annotations

import errno
import hashlib
import json
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, BinaryIO

import pytest
from fastapi import FastAPI
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from web_helpers import (
    app_and_config,
    browser,
    make_config,
    offline,  # noqa: F401 - fixture
    program,
    wait,
)

from sci2audio.textprep import Category
from sci2audio.voices import (
    ENGLISH_VOICES,
    VOICES,
    DownloadPlan,
    NetworkError,
    RemoteFile,
    download_plan,
)
from sci2audio.voices import download as download_module
from sci2audio.web import api, create_app
from sci2audio.web.tasks import plan_digest

pytestmark = pytest.mark.usefixtures("offline")


@pytest.fixture
def server(tmp_path: Path) -> tuple[FastAPI, Any]:
    return app_and_config(tmp_path)


# --- settings ---------------------------------------------------------------------------


def test_settings_start_from_the_defaults_with_every_choice(server: tuple[FastAPI, Any]) -> None:
    app, config = server
    data = program(app, config).get("/api/v1/settings").json()
    assert data["settings"] == {
        "language": "",
        "switched_off": ["footnote-texts"],
        "skipped_silently": [],
        "voice": "",
        "speed": 1.0,
        "letter_pace": "normal",
        "acronym_full_uses": 1,
        "acronym_scope": "chapter",
        "footnote_hints": {},
        "subtitles": False,
        "output_folder": None,
        "ai": False,
        "ai_model": "claude-opus-5-5",
    }
    assert data["warnings"] == []
    assert [c["id"] for c in data["categories"]] == [str(c) for c in Category]
    assert {c["id"]: c["label"] for c in data["categories"]}["links"] == (
        "URLs, DOIs and e-mail addresses"
    )
    assert [c["id"] for c in data["categories"] if not c["on_by_default"]] == ["footnote-texts"]
    assert data["speed"] == {"min": 0.5, "max": 2.0}
    assert len(data["voices"]) == len(ENGLISH_VOICES) + 1 == 29  # with Thorsten (#211)
    assert data["voices"][-1] == {
        "id": "dm_thorsten",
        "name": "Thorsten",
        "language": "de-DE",
        "gender": "male",
    }
    assert data["default_voice"] == "af_heart"
    assert data["default_output_folder"] == str(config.output_folder)


def test_settings_are_saved_to_the_settings_file(server: tuple[FastAPI, Any]) -> None:
    app, config = server
    client = program(app, config)
    folder = str(config.output_folder.parent / "books")
    chosen = {
        "language": "en-GB",
        "switched_off": ["links", "citations"],
        "skipped_silently": ["tables-and-figures", "code"],
        "voice": "bm_george",
        "speed": 1.25,
        "letter_pace": "slower",
        "acronym_full_uses": 2,
        "acronym_scope": "audiobook",
        "footnote_hints": {"en": "", "de": "Anmerkung {number}."},
        "subtitles": True,
        "output_folder": folder,
        "ai": True,
        "ai_model": "claude-haiku-5-5",
    }
    response = client.put("/api/v1/settings", json=chosen)
    assert response.status_code == 200
    assert response.json() == {
        **chosen,
        "switched_off": ["citations", "links"],
        "skipped_silently": ["code", "tables-and-figures"],
    }
    saved = json.loads(config.config_file.read_text(encoding="utf-8"))
    assert saved["voice"] == "bm_george"
    assert saved["letter_pace"] == "slower"
    assert saved["subtitles"] is True
    assert (saved["acronym_full_uses"], saved["acronym_scope"]) == (2, "audiobook")
    assert saved["footnote_hints"] == chosen["footnote_hints"]
    assert saved["output_folder"] == folder
    assert (saved["ai"], saved["ai_model"]) == (True, "claude-haiku-5-5")
    assert client.get("/api/v1/settings").json()["settings"] == response.json()


def test_a_broken_settings_file_is_reported_not_fatal(server: tuple[FastAPI, Any]) -> None:
    app, config = server
    config.config_file.parent.mkdir(parents=True)
    config.config_file.write_text("[" * 100_000, encoding="utf-8")
    data = program(app, config).get("/api/v1/settings").json()
    assert data["settings"]["speed"] == 1.0
    assert data["warnings"]
    assert "damaged" in data["warnings"][0]


@pytest.mark.parametrize(
    "kept",
    [
        pytest.param({"language": "en" + "-abcdefgh" * 7}, id="language-over-64"),
        pytest.param({"voice": "v" * 65}, id="voice-over-64"),
        pytest.param({"output_folder": "/" + "f" * 4096}, id="output-folder-over-4096"),
    ],
)
def test_a_saved_value_too_long_for_the_api_is_left_out_not_a_500(
    server: tuple[FastAPI, Any], kept: dict[str, str]
) -> None:
    """#1619: the file loaded, the model refused the value on the way out (500)."""
    app, config = server
    config.config_file.parent.mkdir(parents=True)
    config.config_file.write_text(json.dumps({"version": 1, **kept}), encoding="utf-8")
    response = program(app, config).get("/api/v1/settings")
    assert response.status_code == 200, response.text
    (key,) = kept
    assert response.json()["settings"][key] in ("", None)
    assert [w for w in response.json()["warnings"] if repr(key) in w]


@pytest.mark.parametrize(
    "body",
    [
        {"speed": 3},
        {"speed": "fast"},
        {"speed": True},  # was read as 1.0; found by Schemathesis in #295
        {"letter_pace": "fast"},
        {"letter_pace": 0.7},
        {"subtitles": 1},  # strict: only true or false
        {"subtitles": "yes"},
        {"switched_off": ["nothing"]},
        {"voice": "xx_nobody"},
        {"language": "English!"},
        {"output_folder": "relative"},
        {"output_folder": "/books\u0000/x"},
        {"language": "en" + "-abcdefgh" * 7},  # 65 characters (#1619)
        {"voice": "v" * 65},
        {"output_folder": "/" + "f" * 4096},  # 4097 characters
        {"chapters": [1]},  # not a kept setting
        {"ai": 1},  # strict: only true or false
        {"ai": "on"},
        {"ai_model": "gpt"},
        {"ai_model": None},
        {"ai_limit": 0.5},  # one job's, not a kept setting
        {"unknown": True},
    ],
)
def test_wrong_settings_are_refused_and_not_saved(
    server: tuple[FastAPI, Any], body: dict[str, Any]
) -> None:
    app, config = server
    response = program(app, config).put("/api/v1/settings", json=body)
    assert response.status_code == 422
    assert response.json()["error"] == "invalid"
    assert response.json()["message"]
    assert not config.config_file.exists()


def test_a_settings_file_that_cant_be_written(
    server: tuple[FastAPI, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    app, config = server

    def full(settings: Any, file: Path) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(api, "save_settings", full)
    response = program(app, config).put("/api/v1/settings", json={})
    assert response.status_code == 507
    assert "No space left" in response.json()["message"]


JSON = st.recursive(
    st.none()
    | st.booleans()
    | st.floats(allow_nan=False, allow_infinity=False)
    | st.integers()
    | st.text(max_size=8),
    lambda inner: (
        st.lists(inner, max_size=4) | st.dictionaries(st.text(max_size=8), inner, max_size=4)
    ),
    max_leaves=12,
)
HINTS = st.dictionaries(
    st.sampled_from(["en", "de", "en-GB", "fr"]),
    st.sampled_from(["", "Note {number}.", "Footnote {number}.", " Aside ", "{number}", "Note {"])
    | st.text(max_size=8)
    | st.integers(78, 82).map("N".__mul__),
)
SETTINGS = st.fixed_dictionaries(
    {},
    optional={
        "language": st.sampled_from(["", "en", "en-GB", "de", "x"]) | st.text(max_size=6),
        "switched_off": st.lists(st.sampled_from([*map(str, Category), "nothing"]), max_size=4),
        "voice": st.sampled_from(["", "af_heart", "bm_lewis", "nobody"]),
        "speed": st.floats(0.0, 3.0) | st.integers(-1, 3),
        "letter_pace": st.sampled_from(["normal", "slower", "slowest", "fast", ""]),
        "subtitles": st.booleans() | st.sampled_from([0, 1, "true", None]),
        "ai": st.booleans() | st.sampled_from([0, 1, "true", None]),
        "ai_model": st.sampled_from(["claude-opus-5-5", "claude-haiku-5-5", "gpt", "", None]),
        "output_folder": st.none()
        | st.sampled_from(["/books", "books", "", "/a\u0000b"])
        | st.text(max_size=8).map(lambda text: "/" + text),
        "footnote_hints": HINTS | st.none(),
        "other": JSON,
    },
)


@settings(suppress_health_check=[HealthCheck.function_scoped_fixture], deadline=None)
@given(body=SETTINGS | JSON)
def test_any_settings_body_is_saved_and_read_back_or_refused(tmp_path: Path, body: Any) -> None:
    config = make_config(tmp_path / hashlib.sha256(repr(body).encode()).hexdigest()[:12])
    client = program(create_app(config), config)
    response = client.put("/api/v1/settings", json=body)
    assert response.status_code in (200, 422), response.text
    if response.status_code == 200:
        assert client.get("/api/v1/settings").json()["settings"] == response.json()
    else:
        assert not config.config_file.exists()


# a settings file as a hand or another version may leave it: right values, wrong ones, and
# texts on either side of the API's limits (#1619)
LONG = st.integers(60, 70) | st.integers(4090, 4100)
SETTINGS_FILE = st.fixed_dictionaries(
    {},
    optional={
        "version": st.sampled_from([1, 2, None, True]),
        "language": st.from_regex(r"\A[a-z]{2,3}(?:-[A-Za-z0-9]{2,8}){0,12}\Z")
        | LONG.map(lambda n: "en" + "-ab" * (n // 3)),
        "switched_off": st.lists(st.sampled_from([*map(str, Category), "nothing"]), max_size=20),
        "voice": st.sampled_from(["", "af_heart", "dm_thorsten", "nobody"]) | LONG.map("v".__mul__),
        "speed": st.floats(0.0, 3.0) | st.integers(-1, 3),
        "letter_pace": st.sampled_from(["normal", "slower", "slowest", "fast"]),
        "acronym_full_uses": st.integers(0, 6),
        "acronym_scope": st.sampled_from(["chapter", "audiobook", "book"]),
        "footnote_hints": HINTS | JSON,
        "subtitles": st.booleans() | st.just("on"),
        "output_folder": st.none()
        | st.sampled_from(["", "/books", "books"])
        | LONG.map(lambda n: "/" + "f" * (n - 1)),
        "ai": st.booleans(),
        "ai_model": st.sampled_from(["claude-opus-5-5", "claude-haiku-5-5", "gpt"])
        | LONG.map("m".__mul__),
        "other": JSON,
    },
)


@settings(suppress_health_check=[HealthCheck.function_scoped_fixture], deadline=None)
@given(data=SETTINGS_FILE | JSON)
def test_every_settings_file_the_reader_takes_is_shown(
    server: tuple[FastAPI, Any], data: Any
) -> None:
    """#1619: `GET /settings` and the Settings page answer for whatever the file holds."""
    app, config = server
    config.config_file.parent.mkdir(parents=True, exist_ok=True)
    config.config_file.write_text(json.dumps(data), encoding="utf-8")
    response = program(app, config).get("/api/v1/settings")
    assert response.status_code == 200, response.text
    assert browser(app, config).get("/settings").status_code == 200


# --- voices -----------------------------------------------------------------------------


def test_the_voice_list_shows_the_whole_download_before_anything_happens(
    server: tuple[FastAPI, Any],
) -> None:
    app, config = server
    data = program(app, config).get("/api/v1/voices").json()
    plan = download_plan()
    assert [v["id"] for v in data["voices"]] == [v.id for v in VOICES]
    assert data["installed"] is False
    assert data["installed_languages"] == []
    assert data["plan"]["digest"] == plan_digest(plan)
    assert data["plan"]["total_bytes"] == data["plan"]["missing_bytes"] == plan.total_bytes
    assert len(data["plan"]["files"]) == len(plan.files)
    assert all(f["licence"] and f["sha256"] and f["size"] > 0 for f in data["plan"]["files"])
    assert data["plan"]["licences"] == list(plan.licences)
    hosts = data["plan"]["hosts"]
    assert hosts == [
        "github.com",
        "huggingface.co",
        "objects.githubusercontent.com (GitHub's download server)",
        "Hugging Face's download servers (its CDN and LFS/Xet storage)",
    ]
    assert not config.models_dir.exists()


def test_the_voice_list_names_the_installed_languages(
    server: tuple[FastAPI, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """D-468: with only the English pack in place, English is installed, German is not."""
    app, config = server
    german = list(download_plan(["de"]).files)
    monkeypatch.setattr(api, "missing_files", lambda folder: german)
    data = program(app, config).get("/api/v1/voices").json()
    assert data["installed"] is False
    assert data["installed_languages"] == ["en"]
    assert data["plan"]["missing_bytes"] == sum(f.size for f in german)


def test_the_voice_list_checks_the_files_once(
    server: tuple[FastAPI, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1553: one look at the files answers the whole response, so a download running
    meanwhile cannot make it say "not every pack is installed" beside every pack installed."""
    app, config = server
    asked: list[Path] = []
    german = list(download_plan(["de"]).files)

    def missing(folder: Path) -> list[RemoteFile]:
        asked.append(folder)
        return german if len(asked) == 1 else []

    monkeypatch.setattr(api, "missing_files", missing)
    data = program(app, config).get("/api/v1/voices").json()
    assert asked == [config.models_dir]
    assert data["installed"] is False
    assert data["installed_languages"] == ["en"]


def test_the_digest_changes_with_any_file_of_the_plan() -> None:
    plan = download_plan()
    first = plan.files[0]
    changed = RemoteFile(first.url, first.target, first.size + 1, first.sha256, first.licence)
    other = DownloadPlan((changed, *plan.files[1:]), plan.total_bytes + 1, plan.licences)
    assert plan_digest(plan) != plan_digest(other)
    assert plan_digest(plan) == plan_digest(download_plan())


class FakeServer:
    """Serves bytes from memory in blocks of 100; `on_block` can stop or break it."""

    def __init__(self, served: dict[str, bytes]) -> None:
        self.served = served
        self.fetched: list[str] = []
        self.on_block: Callable[[str, int], None] | None = None

    def __call__(self, url: str, out: BinaryIO, on_bytes: Callable[[int], None]) -> None:
        self.fetched.append(url)
        data = self.served[url]
        for start in range(0, len(data), 100):
            if self.on_block:
                self.on_block(url, start)
            out.write(data[start : start + 100])
            on_bytes(len(data[start : start + 100]))


SERVED = {"https://example.test/a.bin": b"a" * 1000, "https://example.test/b.bin": b"b" * 500}


@pytest.fixture
def small_plan(monkeypatch: pytest.MonkeyPatch) -> DownloadPlan:
    files = tuple(
        RemoteFile(
            url,
            f"voice/{url.rsplit('/', 1)[1]}",
            len(data),
            hashlib.sha256(data).hexdigest(),
            "MIT",
        )
        for url, data in SERVED.items()
    )
    plan = DownloadPlan(files, sum(f.size for f in files), ("MIT",))
    monkeypatch.setattr(download_module, "download_plan", lambda: plan)
    monkeypatch.setattr(api, "download_plan", lambda: plan)
    return plan


def voices_app(tmp_path: Path, fake: FakeServer) -> tuple[Any, Any]:
    config = make_config(tmp_path)
    app = create_app(config, fetch=fake)
    return program(app, config), config


def test_no_download_without_consent(tmp_path: Path, small_plan: DownloadPlan) -> None:
    fake = FakeServer(SERVED)
    client, config = voices_app(tmp_path, fake)
    digest = plan_digest(small_plan)
    for body, status, kind in (
        ({"consent": False, "plan": digest}, 422, "no-consent"),
        # only `true` is consent: nothing that pydantic's lax mode would turn into it
        *(
            ({"consent": loose, "plan": digest}, 422, "invalid")
            for loose in ("yes", "on", "true", "1", 1, 1.0, [True], {"yes": True}, None)
        ),
        ({"plan": digest}, 422, "invalid"),
        ({"consent": True}, 422, "invalid"),
        ({"consent": True, "plan": "0" * 64}, 409, "stale-plan"),
        # the real plan, not the one the server shows here: agreed to something else
        ({"consent": True, "plan": plan_digest(download_plan())}, 409, "stale-plan"),
    ):
        response = client.post("/api/v1/voices/download", json=body)
        assert (response.status_code, response.json()["error"]) == (status, kind), body
    assert fake.fetched == []
    assert client.get("/api/v1/jobs").json() == []
    assert not config.models_dir.exists()


def test_the_download_with_consent_puts_the_files_in_place(
    tmp_path: Path, small_plan: DownloadPlan
) -> None:
    fake = FakeServer(SERVED)
    gate = threading.Event()
    fake.on_block = lambda url, start: None if gate.wait(10) else pytest.fail("gate")
    client, config = voices_app(tmp_path, fake)
    response = client.post(
        "/api/v1/voices/download", json={"consent": True, "plan": plan_digest(small_plan)}
    )
    assert response.status_code == 202
    job = response.json()
    assert job["id"] == "voices-1"
    assert job["kind"] == "voices"
    assert job["document"] is None
    assert job["cancellable"] is True  # held at the first block: still running
    gate.set()
    done = wait(client, job["id"])
    assert done["state"] == "done", done
    assert done["cancellable"] is False
    assert done["progress"] == {"phase": "done"}
    assert (config.models_dir / "voice" / "a.bin").read_bytes() == SERVED[
        "https://example.test/a.bin"
    ]
    assert fake.fetched == list(SERVED)
    assert client.get("/api/v1/voices").json()["installed"] is True
    again = client.post(
        "/api/v1/voices/download", json={"consent": True, "plan": plan_digest(small_plan)}
    )
    assert wait(client, again.json()["id"])["state"] == "done"
    assert fake.fetched == list(SERVED)  # nothing fetched twice


def test_download_progress_counts_bytes(tmp_path: Path, small_plan: DownloadPlan) -> None:
    fake = FakeServer(SERVED)
    gate = threading.Event()
    reached = threading.Event()

    def pause(url: str, start: int) -> None:
        if url.endswith("b.bin") and start == 0:
            reached.set()
            assert gate.wait(10)

    fake.on_block = pause
    client, _ = voices_app(tmp_path, fake)
    job = client.post(
        "/api/v1/voices/download", json={"consent": True, "plan": plan_digest(small_plan)}
    ).json()
    assert reached.wait(10)
    progress = client.get(f"/api/v1/jobs/{job['id']}").json()["progress"]
    assert progress == {
        "phase": "downloading",
        "bytes_done": 1000,
        "bytes_total": 1500,
        "file": "voice/a.bin",
    }
    gate.set()
    assert wait(client, job["id"])["state"] == "done"


def test_cancelling_the_download_keeps_no_part_file(
    tmp_path: Path, small_plan: DownloadPlan
) -> None:
    fake = FakeServer(SERVED)
    gate = threading.Event()
    reached = threading.Event()

    def pause(url: str, start: int) -> None:
        if start == 300:
            reached.set()
            assert gate.wait(10)

    fake.on_block = pause
    client, config = voices_app(tmp_path, fake)
    job = client.post(
        "/api/v1/voices/download", json={"consent": True, "plan": plan_digest(small_plan)}
    ).json()
    assert reached.wait(10)
    response = client.post(f"/api/v1/jobs/{job['id']}/cancel")
    assert response.status_code == 202
    gate.set()
    done = wait(client, job["id"])
    assert done["state"] == "cancelled"
    assert done["error"]["error"] == "cancelled"
    assert list(config.models_dir.rglob("*.part")) == []
    assert not (config.models_dir / "voice" / "a.bin").exists()
    assert fake.fetched == ["https://example.test/a.bin"]


@pytest.mark.parametrize(
    ("error", "kind"),
    [(NetworkError("could not download: no route to host"), "network")],
)
def test_a_failed_download_is_reported(
    tmp_path: Path, small_plan: DownloadPlan, error: Exception, kind: str
) -> None:
    fake = FakeServer(SERVED)

    def broken(url: str, start: int) -> None:
        raise error

    fake.on_block = broken
    client, config = voices_app(tmp_path, fake)
    job = client.post(
        "/api/v1/voices/download", json={"consent": True, "plan": plan_digest(small_plan)}
    ).json()
    done = wait(client, job["id"])
    assert done["state"] == "failed"
    assert done["error"] == {"error": kind, "message": str(error)}
    assert list(config.models_dir.rglob("*.part")) == []


def test_a_full_disk_during_the_download_is_reported(
    tmp_path: Path, small_plan: DownloadPlan, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeServer(SERVED)

    def full(url: str, start: int) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    fake.on_block = full
    client, _ = voices_app(tmp_path, fake)
    job = client.post(
        "/api/v1/voices/download", json={"consent": True, "plan": plan_digest(small_plan)}
    ).json()
    done = wait(client, job["id"])
    assert done["state"] == "failed"
    assert done["error"]["error"] == "download-failed"
    assert "disk space" in done["error"]["message"]


def test_qwen_plan_requires_separate_consent_and_supported_mac(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sci2audio.voices import qwen_setup

    fake = FakeServer(SERVED)
    client, _ = voices_app(tmp_path, fake)
    digest = plan_digest(qwen_setup.plan())
    route = "/api/v1/voices/download"
    monkeypatch.setattr(qwen_setup, "offered", lambda: False)
    assert client.post(route, json={"consent": True, "plan": digest}).status_code == 409
    monkeypatch.setattr(qwen_setup, "offered", lambda: True)
    assert client.post(route, json={"consent": False, "plan": digest}).status_code == 422
    assert client.post(route, json={"consent": True, "plan": "x" * 64}).status_code == 409
    assert fake.fetched == []
    assert client.get("/api/v1/jobs").json() == []
