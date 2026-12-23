"""Consistent names across Prepare, Listen, Settings, Privacy, and the settings-changed card
(#2469):

1. The settings-changed card names every setting and value in the words of Prepare, in the
   interface's language (EN and DE): no record key, no raw voice id, no "default", and no
   spurious voice change when the default voice matches the chosen voice. Every setting of
   JobSettings and OutputSettings is covered so a new one cannot be forgotten.
2. Listen's Changes tab names all three choices ("Say it is skipped", "Skip silently",
   "Read as printed" and German equivalents) in the words of Prepare.
3. Prepare's introduction and Listen's changes_hint fit the three choices.
4. One name for the footnote hint across Settings, Prepare, Changes, the handbook and the
   README (EN and DE); German "Seitenleiste" means only the Listen side panel.
5. German privacy.output matches the English one about replaced and deleted audiobook files.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

import pytest
from test_web_listen import make, page_of, server

from sci2audio.app.cost import DEFAULT_MODEL, PRICES
from sci2audio.app.reuse import MadeWith
from sci2audio.app.settings import NOT_RECORDED, SETTING_NAMES, SILENT_KINDS, JobSettings
from sci2audio.output import BookInfo, OutputSettings
from sci2audio.textprep import Category
from sci2audio.voices import DEFAULT_VOICE, VOICES
from sci2audio.web.i18n import COOKIE, strings
from sci2audio.web.settings_diff import HANDLED_OUTPUT, HANDLED_SETTINGS, format_settings_changes

ROOT = Path(__file__).resolve().parents[2]
RECORD_KEYS = (
    "settings ",
    "output ",
    "skipped_silently",
    "switched_off",
    "letter_pace",
    "acronym_full_uses",
    "acronym_scope",
    "footnote_hints",
    "ai_model",
    "chapter_pause",
    "heading_pause",
    "paragraph_pause",
    "pause_edit",
    "clause_pause",
    "sentence_pause",
    "mp3_bitrate",
    "aac_bitrate",
)
RAW_VOICE_IDS = tuple(v.id for v in VOICES)


class _StubVoice:
    def engine_of(self, voice_id: str) -> str:
        return "kokoro"

    def version_of(self, voice_id: str) -> str:
        return "0.19"


def _made(
    settings: JobSettings | None = None,
    *,
    voice_id: str = DEFAULT_VOICE,
    output: OutputSettings | None = None,
) -> dict[str, Any]:
    raw = MadeWith.for_run(
        settings or JobSettings(),
        _StubVoice(),  # type: ignore[arg-type]
        voice_id,
        output or OutputSettings(),
        BookInfo("A Paper", ("Author",), "en"),
    ).raw
    assert raw is not None
    return raw


def test_every_job_and_output_setting_is_accounted_for() -> None:
    """Adding a new field to JobSettings or OutputSettings fails this test until the
    settings-changed card formats it in the interface's language (#2469)."""
    recorded_job_settings = set(SETTING_NAMES) - set(NOT_RECORDED) - {"chapters"}
    assert recorded_job_settings == set(HANDLED_SETTINGS)
    output_fields = {f.name for f in dataclasses.fields(OutputSettings)}
    assert output_fields == set(HANDLED_OUTPUT)


def _other_model() -> str:
    return next(model for model in PRICES if model != DEFAULT_MODEL)


def _other_voice() -> str:
    return next(v.id for v in VOICES if v.id != DEFAULT_VOICE)


@pytest.mark.parametrize("lang", ["en", "de"])
@pytest.mark.parametrize(
    ("name", "old_raw", "new_raw"),
    [
        ("language", _made(JobSettings(language="")), _made(JobSettings(language="de"))),
        (
            "switched_off_switch",
            _made(JobSettings()),
            _made(
                JobSettings(switched_off=frozenset({Category.FOOTNOTE_TEXTS, Category.CITATIONS}))
            ),
        ),
        (
            "switched_off_three_choice",
            _made(JobSettings()),
            _made(JobSettings(switched_off=frozenset({Category.FOOTNOTE_TEXTS, Category.CODE}))),
        ),
        (
            "skipped_silently",
            _made(JobSettings()),
            _made(JobSettings(skipped_silently=frozenset({Category.FORMULAS}))),
        ),
        (
            "voice",
            _made(JobSettings(voice=DEFAULT_VOICE), voice_id=DEFAULT_VOICE),
            _made(JobSettings(voice=_other_voice()), voice_id=_other_voice()),
        ),
        ("speed", _made(JobSettings(speed=1.0)), _made(JobSettings(speed=1.2))),
        (
            "letter_pace",
            _made(JobSettings(letter_pace="normal")),
            _made(JobSettings(letter_pace="slower")),
        ),
        (
            "acronym_full_uses",
            _made(JobSettings(acronym_full_uses=1)),
            _made(JobSettings(acronym_full_uses=3)),
        ),
        (
            "acronym_scope",
            _made(JobSettings(acronym_scope="chapter")),
            _made(JobSettings(acronym_scope="audiobook")),
        ),
        (
            "footnote_hints_custom",
            _made(JobSettings()),
            _made(JobSettings(footnote_hints=(("en", "Note {number}."),))),
        ),
        (
            "footnote_hints_empty",
            _made(JobSettings()),
            _made(JobSettings(footnote_hints=(("en", ""),))),
        ),
        ("plugins", _made(JobSettings(plugins=True)), _made(JobSettings(plugins=False))),
        ("ai", _made(JobSettings(ai=False)), _made(JobSettings(ai=True))),
        (
            "ai_model",
            _made(JobSettings(ai=True, ai_model=DEFAULT_MODEL)),
            _made(JobSettings(ai=True, ai_model=_other_model())),
        ),
        (
            "subtitles",
            _made(output=OutputSettings(subtitles=False)),
            _made(output=OutputSettings(subtitles=True)),
        ),
        (
            "mp3_m4b",
            _made(output=OutputSettings(mp3=True, m4b=True)),
            _made(output=OutputSettings(mp3=False, m4b=True)),
        ),
        (
            "chapter_pause",
            _made(output=OutputSettings(chapter_pause=2.0)),
            _made(output=OutputSettings(chapter_pause=3.0)),
        ),
        (
            "heading_pause",
            _made(output=OutputSettings(heading_pause=1.0)),
            _made(output=OutputSettings(heading_pause=1.5)),
        ),
        (
            "paragraph_pause",
            _made(output=OutputSettings(paragraph_pause=0.6)),
            _made(output=OutputSettings(paragraph_pause=0.8)),
        ),
        (
            "pause_edit",
            _made(output=OutputSettings(pause_edit=0.5)),
            _made(output=OutputSettings(pause_edit=0.9)),
        ),
        (
            "clause_pause",
            _made(output=OutputSettings(clause_pause=0.25)),
            _made(output=OutputSettings(clause_pause=0.4)),
        ),
        (
            "sentence_pause",
            _made(output=OutputSettings(sentence_pause=0.3)),
            _made(output=OutputSettings(sentence_pause=0.5)),
        ),
        (
            "mp3_bitrate",
            _made(output=OutputSettings(mp3_bitrate="64k")),
            _made(output=OutputSettings(mp3_bitrate="128k")),
        ),
        (
            "aac_bitrate",
            _made(output=OutputSettings(aac_bitrate="64k")),
            _made(output=OutputSettings(aac_bitrate="128k")),
        ),
    ],
)
def test_every_setting_change_uses_prepare_words_without_internal_names(
    lang: str, name: str, old_raw: dict[str, Any], new_raw: dict[str, Any]
) -> None:
    s = strings(lang)
    lines = format_settings_changes(old_raw, new_raw, s)
    assert lines, f"expected a change line for {name} in {lang}"
    joined = "\n".join(lines)
    for key in RECORD_KEYS:
        assert key not in joined, f"internal key {key!r} leaked for {name} ({lang}): {joined}"
    for voice_id in RAW_VOICE_IDS:
        assert voice_id not in joined, (
            f"raw voice id {voice_id!r} leaked for {name} ({lang}): {joined}"
        )
    assert "default" not in joined.lower(), f"'default' leaked for {name} ({lang}): {joined}"


@pytest.mark.parametrize("lang", ["en", "de"])
def test_default_voice_matching_chosen_voice_is_not_reported_as_changed(lang: str) -> None:
    """When the first run left voice empty (so the default voice spoke) and the second run
    explicitly named that same voice, no voice change is shown (#2469)."""
    old = _made(JobSettings(voice=""), voice_id=DEFAULT_VOICE)
    new = _made(
        JobSettings(
            voice=DEFAULT_VOICE,
            skipped_silently=frozenset({Category.FORMULAS}),
            switched_off=frozenset({Category.FOOTNOTE_TEXTS, Category.CODE}),
        ),
        voice_id=DEFAULT_VOICE,
    )
    s = strings(lang)
    lines = format_settings_changes(old, new, s)
    assert len(lines) == 2
    assert any(
        s("category_silent.formulas") in line and s("check.choice_silent") in line for line in lines
    )
    assert any(
        s("category_silent.code") in line and s("check.choice_printed") in line for line in lines
    )
    assert not any(s("voice.choose") in line for line in lines)


@pytest.mark.parametrize("lang", ["en", "de"])
def test_listen_changes_tab_names_all_three_choices_in_prepare_words(
    tmp_path: Path, lang: str
) -> None:
    """Listen's Changes tab uses Prepare's exact names for all three choices: Say it is
    skipped, Skip silently, Read as printed (and German equivalents) (#2469)."""
    s = strings(lang)
    text = "# Chapter One\n\nA sentence.\n\n$$\nx = 1\n$$\n\n```python\nx = 1\n```\n"
    client, _config = server(tmp_path)
    with client:
        made = make(
            client,
            text.encode(),
            "paper.md",
            skipped_silently=["formulas"],
            switched_off=["footnote-texts", "code"],
        )
        assert made["job"]["state"] == "done", made["job"]
        doc = made["doc"]["id"]
        page = page_of(client, doc, language=lang)
        panel = page.split('id="panel-changes"')[1].split('id="glossary"')[0]
        assert s("category_silent.tables-and-figures") in panel
        assert s("check.choice_notice") in panel
        assert s("category_silent.formulas") in panel
        assert s("check.choice_silent") in panel
        assert s("category_silent.code") in panel
        assert s("check.choice_printed") in panel
        # The old verbose descriptions with "skipped with a short notice" must not appear
        for kind in SILENT_KINDS:
            assert s(f"category.{kind}") not in panel


@pytest.mark.parametrize("lang", ["en", "de"])
def test_prepare_intro_and_listen_changes_hint_fit_three_choices(lang: str) -> None:
    s = strings(lang)
    switches_hint = s("check.switches_hint")
    changes_hint = s("listen.changes_hint")
    assert s("check.choice_printed") in switches_hint
    if lang == "en":
        assert "A change you switch in Prepare" not in changes_hint
    else:
        assert "umschalten" not in changes_hint


def test_footnote_hint_has_one_name_and_german_seitenleiste_means_one_thing() -> None:
    en = strings("en")
    de = strings("de")
    # English: "footnote hint" everywhere (Settings, Prepare, Changes, README, handbook)
    assert en("settings.footnote_hint") == "Footnote hint"
    assert "footnote hint" in en("check.language_hint").lower()
    assert "footnote introduction" not in en("check.language_hint").lower()
    assert "footnote hint" in en("category.footnotes").lower()
    assert "notes introduced" not in en("category.footnotes").lower()
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "footnote hint" in readme.lower()
    handbook = (ROOT / "docs/handbook/index.html").read_text(encoding="utf-8")
    assert "footnote-introduction" not in handbook.lower()

    # German: "Hinweis vor einer Fußnote" everywhere
    assert de("settings.footnote_hint") == "Hinweis vor einer Fußnote"
    assert "Hinweis vor einer Fußnote" in de("check.language_hint")
    assert "Ankündigungen der Fußnoten" not in de("check.language_hint")
    assert "Hinweis vor einer Fußnote" in de("category.footnotes")
    assert "Fußnoten angekündigt" not in de("category.footnotes")

    # German "Seitenleiste" means only the Listen side panel, not the left nav rail
    assert "Seitenleiste" not in de("settings.updates_newer")


def test_german_privacy_output_matches_english_about_replacing_and_deleting() -> None:
    de = strings("de")
    output = de("privacy.output")
    assert de("job.replace") in output
    assert de("making.replace_all") in output
    assert de("regenerate.now") in output
    assert "löscht" in output


def test_settings_changed_job_page_renders_prepare_words_in_en_and_de(tmp_path: Path) -> None:
    """Reproduces #2469 end-to-end: an audiobook made with default voice, then a second run
    with Formulas skipped silently, Code blocks read as printed, and the same default voice
    named explicitly. The English and German /jobs/{id} pages show Prepare's words, no voice
    line, no internal record keys, and no hardcoded lang="en"."""
    from test_web_add_chapters import audio, project

    client, _config, doc, _gate = project(tmp_path, [0])
    done = audio(
        client,
        doc,
        [1],
        settings={
            "voice": DEFAULT_VOICE,
            "skipped_silently": ["formulas"],
            "switched_off": ["footnote-texts", "code"],
        },
    )
    assert done["state"] == "failed"
    assert done["error"]["error"] == "settings-changed"

    for lang in ("en", "de"):
        s = strings(lang)
        client.cookies.set(COOKIE, lang)
        page = client.get(f"/jobs/{done['id']}").text
        block = page.split('id="job-changes"')[1].split("</ul>")[0]
        assert 'lang="en"' not in block
        assert s("category_silent.formulas") in block
        assert s("check.choice_silent") in block
        assert s("category_silent.code") in block
        assert s("check.choice_printed") in block
        assert s("voice.choose") not in block
        for key in RECORD_KEYS:
            assert key not in block
        for voice_id in RAW_VOICE_IDS:
            assert voice_id not in block
