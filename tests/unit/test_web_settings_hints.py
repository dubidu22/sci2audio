"""Settings' Footnote hint group (#2336, spec #2294 decision 18): the page holds the saved
words for each language, or the language's own where none are saved."""

from __future__ import annotations

import html
import re
from pathlib import Path

import pytest
from web_helpers import app_and_config, browser

from sci2audio.app import JobSettings, save_settings
from sci2audio.web.i18n import load_table

OWN = {"en": "Footnote {number}.", "de": "Fußnote {number}."}


def page_with(tmp_path: Path, hints: dict[str, str], interface: str = "en") -> str:
    app, config = app_and_config(tmp_path)
    save_settings(JobSettings(footnote_hints=tuple(hints.items())), config.config_file)
    client = browser(app, config)
    client.cookies.set("sci2audio-language", interface)
    return client.get("/settings").text


def attributes(tag: str) -> dict[str, str]:
    return {name: html.unescape(value) for name, value in re.findall(r'([\w-]+)="([^"]*)"', tag)}


def field(page: str, language: str) -> dict[str, str]:
    found = re.search(rf'<input [^>]*id="settings-footnote-hint-{language}"[^>]*>', page)
    assert found is not None
    return attributes(found[0])


@pytest.mark.parametrize(
    ("saved", "shown"),
    [
        ({}, OWN),
        ({"en": "Note {number}."}, {**OWN, "en": "Note {number}."}),
        ({"en": "Note", "de": "Anmerkung {number}:"}, {"en": "Note", "de": "Anmerkung {number}:"}),
        ({"de": ""}, {**OWN, "de": ""}),  # no hint is a choice, not a missing one
        ({"en": 'The "note" <b> &amp; {number}'}, {**OWN, "en": 'The "note" <b> &amp; {number}'}),
    ],
)
def test_the_page_holds_the_saved_texts(
    tmp_path: Path, saved: dict[str, str], shown: dict[str, str]
) -> None:
    page = page_with(tmp_path, saved)
    assert {language: field(page, language)["value"] for language in OWN} == shown
    for language, own in OWN.items():
        # what its button fills in
        assert field(page, language)["data-default"] == own
        assert field(page, language)["lang"] == language


@pytest.mark.parametrize("interface", ["en", "de"])
def test_the_help_line_says_what_the_text_does(tmp_path: Path, interface: str) -> None:
    page = page_with(tmp_path, {}, interface)
    found = re.search(r'<p class="hint" id="footnote-hint-help">(.*?)</p>', page)
    assert found is not None
    said = html.unescape(found[1])
    assert said == load_table(interface)["settings.footnote_hint_help"]
    assert "{number}" in said
    for part in {
        "en": (
            "is the note\u2019s number",
            "without a number",
            "empty",
            "as written",
            "after the change",
        ),
        "de": ("Nummer der Fußnote", "ohne Nummer", "leer", "wie er geschrieben", "nach der Ände"),
    }[interface]:
        assert part in said
