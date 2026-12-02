"""Which voice packs are installed (D-468, #1553): every asker gives the same answer for the
same models folder, whatever lies in it. A pack is installed when every one of its files is
in place; a pack partly downloaded, or with a file of the wrong size, is not."""

from __future__ import annotations

import html
import re
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from audio_fakes import FakeVoice
from cli_helpers import Cli, small_pdf
from fastapi.testclient import TestClient
from voice_fakes import FakeFactory, isolate_environment
from web_helpers import (
    ORIGIN,
    browser,
    make_config,
    offline,  # noqa: F401 - fixture
    paper_bytes,
    upload,
    wait,
)

from sci2audio.app import kokoro_voice
from sci2audio.voices import (
    EngineConfig,
    ModelNotFoundError,
    create_kokoro_engine,
    download_plan,
    installed_languages,
    missing_files,
)
from sci2audio.voices.download import SPACY_MODEL, SPACY_MODEL_VERSION
from sci2audio.web import create_app

pytestmark = pytest.mark.usefixtures("offline")

NAMES = {"en": "English", "de": "German"}

# what lies in the models folder, and the packs installed with it
STATES: dict[str, tuple[str, ...]] = {
    "nothing": (),
    "english": ("en",),
    "german": ("de",),
    "english, german partly downloaded": ("en",),
    "english, german with a file of the wrong size": ("en",),
    "both": ("en", "de"),
}


def _put(models: Path, pack: str, *, short: str | None = None, absent: str | None = None) -> None:
    """The pack's files at their right sizes, nothing written in them; `short` names a file
    one byte short, `absent` one that is only a `.part` file (a download stopped in it)."""
    for file in download_plan([pack]).files:
        path = models / file.target
        if file.unpack:
            record = path / f"{SPACY_MODEL}-{SPACY_MODEL_VERSION}.dist-info" / "RECORD"
            record.parent.mkdir(parents=True, exist_ok=True)
            record.write_text("", encoding="utf-8")
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        if file.target.endswith(absent or "\0"):
            path = path.with_name(path.name + ".part")
        with path.open("wb") as stream:
            stream.truncate(file.size - 1 if file.target.endswith(short or "\0") else file.size)


def lay_out(models: Path, state: str) -> None:
    """The models folder as `state` names it, from an empty one."""
    shutil.rmtree(models, ignore_errors=True)
    models.mkdir(parents=True)
    if state in ("english", "both") or state.startswith("english, german"):
        _put(models, "en")
    if state in ("german", "both"):
        _put(models, "de")
    if state == "english, german partly downloaded":
        _put(models, "de", absent="model.pth")
    if state == "english, german with a file of the wrong size":
        _put(models, "de", short="model.pth")


def states(models: Path) -> Iterator[tuple[str, tuple[str, ...]]]:
    for state, installed in STATES.items():
        lay_out(models, state)
        yield state, installed


def test_the_voices_stage_answers(tmp_path: Path) -> None:
    for state, installed in states(tmp_path / "models"):
        assert installed_languages(tmp_path / "models") == installed, state


def test_the_voice_source_answers_for_each_voice(tmp_path: Path) -> None:
    models = tmp_path / "models"
    for state, installed in states(models):
        source = kokoro_voice(models)
        assert source.installed("af_heart") is ("en" in installed), state
        assert source.installed("bm_george") is ("en" in installed), state
        assert source.installed("dm_thorsten") is ("de" in installed), state


def test_the_engine_answers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The engine starts with any pack installed and loads the configured language's model
    only when that language's pack is installed; with none it refuses before loading."""
    isolate_environment(monkeypatch)
    models = tmp_path / "models"
    for state, installed in states(models):
        for language, code, pack in (("en-US", "a", "en"), ("de-DE", "d", "de")):
            factory = FakeFactory()
            config = EngineConfig(language=language)
            if not installed:
                missing = missing_files(models)
                with pytest.raises(ModelNotFoundError) as refused:
                    create_kokoro_engine(models, config, pipeline_factory=factory)
                assert str(refused.value) == (
                    f"{len(missing)} voice file(s) are missing in {models}, for example "
                    f"{missing[0].target}; run the voice download first"
                ), state
                assert factory.pipelines == {}, state
                continue
            create_kokoro_engine(models, config, pipeline_factory=factory)
            assert set(factory.pipelines) == ({code} if pack in installed else set()), (
                state,
                language,
            )


def server(tmp_path: Path) -> tuple[TestClient, Any]:
    config = make_config(tmp_path)
    voice = FakeVoice()
    client = browser(create_app(config, voice=lambda models_dir: voice.source()), config)
    client.headers["Origin"] = ORIGIN
    return client, config


def test_the_voices_api_answers(tmp_path: Path) -> None:
    client, config = server(tmp_path)
    for state, installed in states(config.models_dir):
        data = client.get("/api/v1/voices").json()
        assert data["installed_languages"] == list(installed), state
        assert data["installed"] is (installed == ("en", "de")), state
        missing = sum(f.size for f in missing_files(config.models_dir))
        assert data["plan"]["missing_bytes"] == missing, state


def test_a_preview_answers(tmp_path: Path) -> None:
    client, config = server(tmp_path)
    for state, installed in states(config.models_dir):
        for voice, pack in (("af_heart", "en"), ("dm_thorsten", "de")):
            response = client.post("/api/v1/voices/preview", json={"voice": voice})
            if pack in installed:
                assert response.status_code == 202, (state, voice, response.text)
                assert wait(client, response.json()["id"])["state"] == "done"
            else:
                assert response.status_code == 409, (state, voice)
                assert response.json()["error"] == "voice-missing"


def test_the_library_and_the_voices_page_answer(tmp_path: Path) -> None:
    client, config = server(tmp_path)
    for state, installed in states(config.models_dir):
        index = client.get("/").text
        voices = client.get("/voice").text
        missing = ", ".join(NAMES[p] for p in ("en", "de") if p not in installed)
        if installed == ("en", "de"):
            assert 'id="voice-notice"' not in index, state
            assert 'id="voice-installed"' in voices, state
        elif installed:
            assert "<strong>Not every voice is installed yet.</strong>" in index, state
            assert f"Missing: {missing}." in index, state
            assert 'id="voice-installed"' not in voices, state
        else:
            assert "The voice isn\N{RIGHT SINGLE QUOTATION MARK}t installed yet." in index, state
            assert "Not every voice is installed yet." not in index, state
            assert 'id="voice-installed"' not in voices, state
        for pack in ("en", "de"):
            panel = voices.split(f'<section class="pack" id="pack-{pack}"')[1]
            chip = panel.split("</header>")[0]
            if pack in installed:
                assert ">Installed</span>" in chip, (state, pack)
            else:
                assert ">Not installed</span>" in chip, (state, pack)


def analysed(client: TestClient, language: str) -> str:
    doc = upload(client, paper_bytes(), f"{language or 'auto'}.pdf")
    settings = {"language": language} if language else {}
    body = {"kind": "script", "document": doc["id"], "settings": settings}
    job = client.post("/api/v1/jobs", json=body).json()
    assert wait(client, job["id"])["state"] == "done"
    return str(doc["id"])


def test_the_document_page_answers(tmp_path: Path) -> None:
    """The page starts with the voice a job would speak with (D-469); a French text has no
    default voice, so it starts with the saved voice, whose pack decides."""
    client, config = server(tmp_path)
    english, german, french = (analysed(client, language) for language in ("", "de", "fr"))
    cases = [(english, "en"), (german, "de"), (french, "en")]
    for state, installed in states(config.models_dir):
        for doc, pack in cases:
            page = client.get(f"/documents/{doc}").text
            _check_document(page, state, installed, pack)
    saved = client.put("/api/v1/settings", json={"voice": "dm_thorsten"})
    assert saved.status_code == 200, saved.text
    for state, installed in states(config.models_dir):
        page = client.get(f"/documents/{french}").text
        assert re.search(r'<option value="dm_thorsten"[^>]* selected>', page), state
        _check_document(page, state, installed, "de")


def _check_document(page: str, state: str, installed: tuple[str, ...], pack: str) -> None:
    blocked = re.search(r'id="make" disabled data-blocked="([^"]*)"', page)
    assert blocked is not None
    assert blocked[1] == ("" if pack in installed else "needs_voice"), (state, pack)
    assert ('id="preview"' in page) is bool(installed), state
    missing = ", ".join(NAMES[p] for p in ("en", "de") if p not in installed)
    callouts = re.findall(r'<div class="callout warn">.*?</div></div>', html.unescape(page), re.S)
    said = [c for c in callouts if "is not installed yet." in c]
    if not installed:
        assert len(said) == 1, state
        assert "The voice is not installed yet." in said[0], state
    elif missing:
        assert len(said) == 1, state
        assert f"The voice for {missing} is not installed yet." in said[0], state
    else:
        assert said == [], state


def test_the_command_line_stops_only_when_no_pack_is_installed(tmp_path: Path) -> None:
    """D-468: a job needs only its own language's pack; with none at all it stops early."""
    cli = Cli(tmp_path, missing=missing_files)
    source = small_pdf(tmp_path / "in")
    for state, installed in states(cli.models):
        out = tmp_path / "out" / state.replace(",", "").replace(" ", "-")
        result = cli("convert", source, "-q", "-o", out, "--chapters", "all")
        if installed:
            assert result.code == 0, (state, result.err)
        else:
            assert result.code == 6, state
            assert result.err == (
                f"sci2audio: the voice files are not installed in {cli.models}; "
                "run `sci2audio voices download` first\n"
            )
