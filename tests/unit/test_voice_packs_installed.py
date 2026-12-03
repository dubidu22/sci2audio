"""Which voice packs are installed (D-468, #1553): every asker gives the same answer for the
same models folder, whatever lies in it. A pack is installed when every one of its files is
in place; a pack partly downloaded, or with a file of the wrong size, is not."""

from __future__ import annotations

import html
import json
import re
import shutil
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from audio_fakes import FakeVoice
from cli_helpers import Cli, small_pdf
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st
from pdf_maker import Text, make_pdf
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

from sci2audio.app import JobSettings, VoiceSource, kokoro_voice, load_settings, save_settings
from sci2audio.voices import (
    VOICES,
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
    voice = FakeVoice(german=True)  # the pages ask it which voice reads a German text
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


# The Prepare page starts with the voice a job on the text speaks with (D-469, #1554): the
# saved voice when it speaks the text's language, else that language's default; a language
# with no default keeps the saved voice, else the default voice. "gone" is a saved voice no
# source has any more (a settings file written by an older version, or by hand): it counts
# as no saved voice (#1625).
TEXT_LANGUAGES = ("en", "en-GB", "de", "de-AT", "fr", "not a tag")
PAGE_VOICE = [
    ("", "en", "af_heart"),
    ("", "de", "dm_thorsten"),
    ("", "fr", "af_heart"),
    ("bm_george", "en", "bm_george"),
    ("bm_george", "de", "dm_thorsten"),  # a voice of another language
    ("bm_george", "fr", "bm_george"),
    ("dm_thorsten", "en-GB", "af_heart"),
    ("dm_thorsten", "de-AT", "dm_thorsten"),
    ("dm_thorsten", "fr", "dm_thorsten"),
    ("dm_thorsten", "not a tag", "af_heart"),  # the page reads a tag it can't use as English
    ("gone", "en", "af_heart"),
    ("gone", "de", "dm_thorsten"),
    ("gone", "fr", "af_heart"),
]


class PreparePage:
    """One analysed document on a server with `voice` as its voice source; the text's
    language is the report's, set by `show`, and the saved voice is the settings file's."""

    def __init__(self, tmp_path: Path, voice: Any = None) -> None:
        self.config = make_config(tmp_path)
        app = create_app(self.config) if voice is None else create_app(self.config, voice=voice)
        self.client = browser(app, self.config)
        self.client.headers["Origin"] = ORIGIN
        self.document = analysed(self.client, "")
        found = app.state.sci2audio.store.get(self.document)
        assert found is not None
        self.report = found.report_file
        lay_out(self.config.models_dir, "english")

    def show(self, saved: str, language: str) -> str:
        save_settings(JobSettings(voice=saved), self.config.config_file)
        return self.read(language)

    def read(self, language: str) -> str:
        """The page of a text in `language`, with the settings file as it lies there."""
        report = json.loads(self.report.read_text(encoding="utf-8"))
        report["language"] = language
        self.report.write_text(json.dumps(report), encoding="utf-8")
        response = self.client.get(f"/documents/{self.document}")
        assert response.status_code == 200, (self.config.config_file.read_text(), language)
        return response.text


def chosen_voice(page: str) -> str | None:
    select = re.search(r'<select id="voice".*?</select>', page, re.S)
    assert select is not None
    found = re.findall(r'<option value="([^"]+)"[^>]* selected>', select[0])
    assert len(found) <= 1, found
    return found[0] if found else None


def test_the_prepare_page_starts_with_the_voice_a_job_speaks_with(tmp_path: Path) -> None:
    page = PreparePage(tmp_path)
    for saved, language, shown in PAGE_VOICE:
        markup = page.show(saved, language)
        assert chosen_voice(markup) == shown, (saved, language)
        # only English is installed: making waits for the German pack (D-468)
        blocked = re.search(r'id="make" disabled data-blocked="([^"]*)"', markup)
        assert blocked is not None
        assert blocked[1] == ("needs_voice" if shown == "dm_thorsten" else ""), (saved, language)


def test_the_prepare_page_and_the_voice_source_agree_on_every_voice_and_language(
    tmp_path: Path,
) -> None:
    page = PreparePage(tmp_path)
    source = kokoro_voice(page.config.models_dir)
    for saved in ("", *(voice.id for voice in VOICES)):
        for language in TEXT_LANGUAGES:
            spoken = source.voice_for(saved, language if language != "not a tag" else "en")
            assert chosen_voice(page.show(saved, language)) == spoken, (saved, language)


def test_the_prepare_page_asks_the_servers_voice_source(tmp_path: Path) -> None:
    """A test voice reaches the page by the seam the jobs use (#1554): the page shows the
    voice the server's source would speak the text with, not one of its own choosing."""
    voice = FakeVoice()

    def british(models_dir: Path) -> VoiceSource:
        return replace(
            voice.source(),
            languages={"af_heart": "en-US", "bm_george": "en-GB"},
            defaults={"en": "bm_george"},
        )

    page = PreparePage(tmp_path, british)
    assert chosen_voice(page.show("", "en")) == "bm_george"
    assert chosen_voice(page.show("af_heart", "en-US")) == "af_heart"
    assert chosen_voice(page.show("dm_thorsten", "en")) == "bm_george"
    assert chosen_voice(page.show("", "de")) == "af_heart"  # the source speaks no German


# A saved voice the voice table does not know (#1625): a settings file written by hand or
# by an older version. It counts as no saved voice wherever a voice is chosen for a text,
# and the file stays as it is. Names are matched as they are written, so "AF_HEART" is
# unknown too.
UNKNOWN_VOICES = ("gone", "AF_HEART")
NO_DEFAULT_VOICE = ("fr", "deu", "zh-Hans-CN")  # languages the voice source has no voice for
KNOWN_VOICES = tuple(voice.id for voice in VOICES)


def save_by_hand(file: Path, voice: object) -> str:
    """The settings file as a person's editor leaves it, and its text."""
    text = json.dumps({"version": 1, "voice": voice})
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")
    return text


def test_the_prepare_page_answers_for_a_saved_voice_the_voice_table_does_not_know(
    tmp_path: Path,
) -> None:
    page = PreparePage(tmp_path)
    for saved in UNKNOWN_VOICES:
        for language in NO_DEFAULT_VOICE:
            assert chosen_voice(page.show(saved, language)) == "af_heart", (saved, language)


def test_the_prepare_page_answers_for_every_saved_voice_and_language(tmp_path: Path) -> None:
    """Whatever the settings file says the voice is and whatever tag the report holds, the
    page answers, and with the voice the source speaks the reader's voice and that
    language with."""
    page = PreparePage(tmp_path)
    file = page.config.config_file
    source = kokoro_voice(page.config.models_dir)
    names = st.sampled_from(("", *KNOWN_VOICES, *UNKNOWN_VOICES)) | st.text()
    voices = names | st.none() | st.integers() | st.lists(names, max_size=2)
    tags = st.sampled_from((*TEXT_LANGUAGES[:-1], *NO_DEFAULT_VOICE)) | st.from_regex(
        r"[A-Za-z]{2,3}(-[A-Za-z0-9]{1,8}){0,3}", fullmatch=True
    )

    # a page takes about 0.2 s to build: 30 keeps the test well inside the fast suite's
    # 30 s for one test under every profile
    @given(voices, tags)
    @settings(deadline=None, max_examples=30)
    def check(saved: object, language: str) -> None:
        text = save_by_hand(file, saved)
        read = load_settings(file)[0].voice
        assert read in ("", *KNOWN_VOICES)
        assert chosen_voice(page.read(language)) == source.voice_for(read, language)
        assert file.read_text(encoding="utf-8") == text

    check()


def test_the_voice_source_takes_a_voice_it_does_not_have_as_none() -> None:
    for source in (FakeVoice().source(), FakeVoice(german=True).source()):
        for language in (*TEXT_LANGUAGES, *NO_DEFAULT_VOICE):
            for chosen in UNKNOWN_VOICES:
                spoken = source.voice_for(chosen, language)
                assert spoken == source.voice_for("", language), (chosen, language)
                assert spoken in source.voices


def test_the_settings_reader_warns_of_a_voice_the_voice_table_does_not_know(
    tmp_path: Path,
) -> None:
    file = tmp_path / "settings.json"
    for saved in UNKNOWN_VOICES:
        text = save_by_hand(file, saved)
        assert load_settings(file) == (
            JobSettings(),
            [f"setting 'voice' ignored: there is no voice {saved!r}"],
        )
        assert file.read_text(encoding="utf-8") == text  # the reader writes nothing
    for saved in ("", *KNOWN_VOICES):
        save_by_hand(file, saved)
        assert load_settings(file) == (JobSettings(voice=saved), [])


def hand_edited_server(tmp_path: Path) -> tuple[TestClient, Any, FakeVoice]:
    config = make_config(tmp_path)
    voice = FakeVoice(german=True)
    client = browser(create_app(config, voice=lambda models_dir: voice.source()), config)
    client.headers["Origin"] = ORIGIN
    lay_out(config.models_dir, "both")
    return client, config, voice


def test_a_preview_never_reads_the_saved_voice(tmp_path: Path) -> None:
    """The preview sounds out the voice it is asked for, else the default voice (D-249)."""
    client, config, voice = hand_edited_server(tmp_path)
    for saved in UNKNOWN_VOICES:
        text = save_by_hand(config.config_file, saved)
        voice.spoken.clear()
        job = client.post("/api/v1/voices/preview", json={})
        assert job.status_code == 202, job.text
        assert wait(client, job.json()["id"])["state"] == "done"
        assert {spoken for _, spoken, _ in voice.spoken} == {"af_heart"}
        asked = client.post("/api/v1/voices/preview", json={"voice": saved})
        assert (asked.status_code, asked.json()["message"]) == (422, f"unknown voice {saved!r}")
        assert config.config_file.read_text(encoding="utf-8") == text


def test_the_page_the_preview_and_a_job_name_the_same_voice(tmp_path: Path) -> None:
    """For one saved voice and one language of the text: the voice the Prepare page starts
    with is the one its preview sounds out and the one a job started with no voice of its
    own speaks with; an unknown saved voice gives what no saved voice gives."""
    client, config, voice = hand_edited_server(tmp_path)

    def named(document: str, language: str) -> tuple[str | None, set[str], set[str]]:
        on_page = chosen_voice(client.get(f"/documents/{document}").text)
        voice.spoken.clear()
        preview = client.post("/api/v1/voices/preview", json={"voice": on_page})
        assert preview.status_code == 202, preview.text
        assert wait(client, preview.json()["id"])["state"] == "done"
        previewed = {spoken for _, spoken, _ in voice.spoken}
        # without its kept chunks the job speaks every sentence again, so the fake voice
        # hears which voice it was asked for
        assert client.delete(f"/api/v1/documents/{document}/chunks").status_code == 204
        voice.spoken.clear()
        body = {"kind": "audio", "document": document, "overwrite": True}
        started = client.post("/api/v1/jobs", json={**body, "settings": {"language": language}})
        assert started.status_code == 202, started.text
        job = wait(client, started.json()["id"])
        assert job["state"] == "done", job["error"]
        return on_page, previewed, {spoken for _, spoken, _ in voice.spoken}

    for language, spoken in (("en", "af_heart"), ("de", "dm_thorsten"), ("fr", "af_heart")):
        document = analysed(client, language)
        for saved in ("", *UNKNOWN_VOICES):
            text = save_by_hand(config.config_file, saved)
            assert named(document, language) == (spoken, {spoken}, {spoken}), (saved, language)
            assert config.config_file.read_text(encoding="utf-8") == text


def test_the_command_line_warns_of_an_unknown_saved_voice_and_speaks(tmp_path: Path) -> None:
    cli = Cli(tmp_path)
    for saved in UNKNOWN_VOICES:
        # a file of its own each time: its working folder holds no chunk spoken before
        source = small_pdf(tmp_path / "in", name=f"{saved}.pdf")
        text = save_by_hand(cli.config, saved)
        cli.voice.spoken.clear()
        out = tmp_path / "out" / saved
        result = cli("convert", source, "-q", "-o", out, "--language", "en")
        assert result.code == 0, result.err
        assert result.err == (
            f"sci2audio: warning: setting 'voice' ignored: there is no voice {saved!r}\n"
        )
        assert {spoken for _, spoken, _ in cli.voice.spoken} == {"af_heart"}
        assert cli.config.read_text(encoding="utf-8") == text
        asked = cli("convert", source, "-q", "-o", out, "--voice", saved)
        assert asked.code == 2
        assert f"there is no voice {saved!r}; `sci2audio voices` lists the voices" in asked.err


# A report whose language tag is not well-formed (#1663): sci2audio writes none, so only a
# hand edit makes one. A job never reads the report's tag: it lays the document out again
# with the language its settings name (the setting, else what the file states, else what
# the text shows, else English) and speaks that document's language. The page reads such a
# report the same way, from what it still tells: the setting it was made with, else its
# guess from the text, else English.
MISSING = object()  # the report has no "language" at all
BROKEN_TAGS = ("not a tag", "en_GB", "", MISSING)


def analysed_german_text(client: TestClient) -> str:
    """A document whose text shows it is German, analysed with the automatic language."""
    lines = (
        "Einleitung",
        "Die Messung ist nicht mit dem Verfahren der Gruppe und auch nicht mit einem",
        "anderen Verfahren zu vergleichen, weil die Werte durch das Rauschen und die",
        "Temperatur der Probe bei jedem Versuch von den Werten der Gruppe abweichen.",
    )
    data = make_pdf([Text(line, 72, 80 + 20 * n, size=11) for n, line in enumerate(lines)])
    doc = upload(client, data, "deutsch.pdf")
    job = client.post("/api/v1/jobs", json={"kind": "script", "document": doc["id"]}).json()
    assert wait(client, job["id"])["state"] == "done"
    return str(doc["id"])


def report_file(client: TestClient, document: str) -> Path:
    found = client.app.state.sci2audio.store.get(document)  # type: ignore[attr-defined]
    assert found is not None
    return Path(found.report_file)


def write_tag(file: Path, tag: object) -> dict[str, Any]:
    """The report with `tag` as its language, as a person's editor leaves it."""
    report: dict[str, Any] = json.loads(file.read_text(encoding="utf-8"))
    if tag is MISSING:
        report.pop("language", None)
    else:
        report["language"] = tag
    file.write_text(json.dumps(report), encoding="utf-8")
    return report


def named_from_the_page(
    client: TestClient, voice: FakeVoice, document: str
) -> tuple[str | None, set[str], set[str], set[str]]:
    """The voice the Prepare page starts with, the languages it marks the text's own words
    with, the voice its preview sounds out, and the voice a job speaks with that is started
    as the page's Make button starts it: with the page's voice and the language the report
    on the page was made with."""
    markup = client.get(f"/documents/{document}").text
    on_page = chosen_voice(markup)
    marked = set(re.findall(r'class="ct" lang="([^"]*)"', markup))
    voice.spoken.clear()
    preview = client.post("/api/v1/voices/preview", json={"voice": on_page})
    assert preview.status_code == 202, preview.text
    assert wait(client, preview.json()["id"])["state"] == "done"
    previewed = {spoken for _, spoken, _ in voice.spoken}
    report = json.loads(report_file(client, document).read_text(encoding="utf-8"))
    # without its kept chunks the job speaks every sentence again, so the fake voice hears
    # which voice it was asked for
    assert client.delete(f"/api/v1/documents/{document}/chunks").status_code == 204
    voice.spoken.clear()
    made_with = {"language": report["settings"]["language"], "voice": on_page}
    body = {"kind": "audio", "document": document, "overwrite": True, "settings": made_with}
    started = client.post("/api/v1/jobs", json=body)
    assert started.status_code == 202, started.text
    job = wait(client, started.json()["id"])
    assert job["state"] == "done", job["error"]
    return on_page, marked, previewed, {spoken for _, spoken, _ in voice.spoken}


def test_a_report_tag_that_is_not_well_formed_on_the_page_and_in_a_job(tmp_path: Path) -> None:
    """The page reads the document's language as the job does that its Make button starts,
    and both name the voice of that language."""
    client, _, voice = hand_edited_server(tmp_path)
    documents = (
        (analysed(client, ""), "fallback", "en", "af_heart"),
        (analysed(client, "de"), "setting", "de", "dm_thorsten"),
        (analysed_german_text(client), "text", "de", "dm_thorsten"),
    )
    for document, source, language, own in documents:
        file = report_file(client, document)
        assert write_tag(file, BROKEN_TAGS[0])["language_source"] == source
        for tag in BROKEN_TAGS:
            write_tag(file, tag)
            named = named_from_the_page(client, voice, document)
            assert named == (own, {language}, {own}, {own}), (source, tag)


def test_the_page_the_preview_and_a_job_name_the_same_voice_for_every_report_tag(
    tmp_path: Path,
) -> None:
    """Whatever tag a report holds and whatever voice is saved: the voice the Prepare page
    starts with is the one its preview sounds out and the one the job speaks with that its
    Make button starts. A well-formed tag is in a report sci2audio wrote, of an analysis
    with that language; any other is written into one by hand."""
    client, config, voice = hand_edited_server(tmp_path)
    edited = (analysed(client, ""), analysed(client, "de"), analysed_german_text(client))
    written = st.sampled_from(("en", "en-GB", "de", "de-AT", "fr", "deu")) | st.from_regex(
        r"[a-z]{2,3}(-[A-Za-z0-9]{2,8}){0,2}", fullmatch=True
    )
    no_tag = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{1,8})*$")
    by_hand = (
        st.sampled_from(BROKEN_TAGS)
        | st.text().filter(lambda text: not no_tag.match(text))
        | st.none()
        | st.integers()
    )
    saved_voices = st.sampled_from(("", "af_heart", "bm_george", "dm_thorsten", *UNKNOWN_VOICES))

    # an analysis, a page, a preview and a job take about half a second together: 12 keeps
    # the test well inside the fast suite's 30 s for one test under every profile
    @given(saved_voices, written | st.tuples(st.sampled_from(edited), by_hand))
    @settings(deadline=None, max_examples=12)
    def check(saved: str, held: str | tuple[str, object]) -> None:
        save_by_hand(config.config_file, saved)
        if isinstance(held, str):
            document = analysed(client, held)
            report = json.loads(report_file(client, document).read_text(encoding="utf-8"))
            assert report["language"] == held
        else:
            document, tag = held
            write_tag(report_file(client, document), tag)
        on_page, _, previewed, spoken = named_from_the_page(client, voice, document)
        assert on_page is not None
        assert (previewed, spoken) == ({on_page}, {on_page}), (saved, held)

    check()


def test_a_job_refuses_a_language_setting_that_is_not_a_tag_and_reads_none_as_automatic(
    tmp_path: Path,
) -> None:
    """The only tag a job is handed is its language setting: one that is not a tag is
    refused by name before any work; an empty or a missing one is automatic."""
    client, _, voice = hand_edited_server(tmp_path)
    document = analysed(client, "")
    body = {"kind": "audio", "document": document, "overwrite": True}
    for tag in ("not a tag", "en_GB", "x", "deutsch"):
        refused = client.post("/api/v1/jobs", json={**body, "settings": {"language": tag}})
        assert (refused.status_code, refused.json()) == (
            422,
            {
                "error": "invalid",
                "message": f"language must be a tag like 'en' or 'en-GB', got {tag!r}",
            },
        )
    for settings_ in ({"language": ""}, {}):
        assert client.delete(f"/api/v1/documents/{document}/chunks").status_code == 204
        voice.spoken.clear()
        started = client.post("/api/v1/jobs", json={**body, "settings": settings_})
        assert started.status_code == 202, started.text
        assert wait(client, started.json()["id"])["state"] == "done"
        assert {spoken for _, spoken, _ in voice.spoken} == {"af_heart"}
