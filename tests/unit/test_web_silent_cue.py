"""The cue for an item skipped silently (#2340, spec #2294 decision 17): its cookie, the choice
on the Settings page, and what the Listen page is told. That it is given when the voice passes
such an item, and only then, is in `tests/browser/test_silent_cue.py`."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from silent_books import make_silent
from starlette.requests import Request
from test_web_listen import SHOWING, page_of
from test_web_player import make, player_data, server
from web_helpers import anonymous, app_and_config, browser

from sci2audio.textprep import Category
from sci2audio.web.i18n import SILENT_CUE_COOKIE, SILENT_CUES, known_silent_cue, silent_cue_of

FORM = re.compile(r'<form [^>]*id="silent-cue"[^>]*>.*?</form>', re.S)


def asking(cookie: str | None) -> Request:
    headers = [] if cookie is None else [(b"cookie", f"{SILENT_CUE_COOKIE}={cookie}".encode())]
    return Request({"type": "http", "headers": headers})


@pytest.mark.parametrize(
    ("cookie", "cue"),
    [
        ("flash", "flash"),
        ("none", "none"),
        (None, "flash"),
        ("", "flash"),
        ("on", "flash"),
        ("None", "flash"),
        ("flash,none", "flash"),
    ],
)
def test_an_unknown_value_reads_as_the_default(cookie: str | None, cue: str) -> None:
    assert SILENT_CUES[0] == "flash"
    assert silent_cue_of(asking(cookie)) == cue


def test_only_the_known_values_are_kept() -> None:
    assert [known_silent_cue(value) for value in SILENT_CUES] == list(SILENT_CUES)
    assert [known_silent_cue(text) for text in (None, "", "on", "FLASH", "<b>")] == [None] * 5


def pressed(page: str) -> dict[str, str]:
    """Each choice of the Settings page by its value: pressed or not."""
    form = FORM.search(page)
    assert form is not None
    found = re.findall(
        r'<button type="submit" name="silent_cue" value="(\w+)" aria-pressed="(\w+)">', form[0]
    )
    return dict(found)


@pytest.mark.parametrize(
    ("language", "name", "flash", "none"),
    [
        ("en", "Cue for an item skipped silently", "Flash the figures pane", "None"),
        (
            "de",
            "Zeichen für ein still übersprungenes Element",
            "Abbildungsbereich aufleuchten lassen",
            "Keines",
        ),
    ],
)
def test_settings_offers_the_cue_and_keeps_it(
    tmp_path: Path, language: str, name: str, flash: str, none: str
) -> None:
    app, config = app_and_config(tmp_path)
    client = browser(app, config)
    client.cookies.set("sci2audio-language", language)
    page = client.get("/settings").text
    form = FORM.search(page)
    assert form is not None
    assert pressed(page) == {"flash": "true", "none": "false"}
    for words in (name, flash, none):
        assert words in form[0]
    answer = client.get(
        "/appearance", params={"silent_cue": "none", "back": "/settings"}, follow_redirects=False
    )
    assert (answer.status_code, answer.headers["location"]) == (303, "/settings")
    (cookie,) = answer.headers.get_list("set-cookie")
    assert cookie.startswith(f"{SILENT_CUE_COOKIE}=none;")
    assert "HttpOnly" in cookie
    assert "samesite=strict" in cookie.lower()
    assert "Max-Age=31536000" in cookie
    assert pressed(client.get("/settings").text) == {"flash": "false", "none": "true"}
    # anything else is not kept
    client.get("/appearance", params={"silent_cue": "loud", "back": "/settings"})
    assert pressed(client.get("/settings").text) == {"flash": "false", "none": "true"}


def test_the_form_comes_back_to_its_own_place(tmp_path: Path) -> None:
    """The choice stands far down the page: the browser goes back there, not to the top."""
    app, config = app_and_config(tmp_path)
    client = browser(app, config)
    form = FORM.search(client.get("/settings").text)
    assert form is not None
    back = re.search(r'name="back" value="([^"]*)"', form[0])
    assert back is not None
    answer = client.get(
        "/appearance", params={"silent_cue": "none", "back": back[1]}, follow_redirects=False
    )
    assert answer.headers["location"] == "/settings#silent-cue"


def test_the_cue_needs_the_start_cookie(tmp_path: Path) -> None:
    app, _config = app_and_config(tmp_path)
    answer = anonymous(app).get("/appearance", params={"silent_cue": "none"})
    assert answer.status_code == 401
    assert "set-cookie" not in answer.headers


def cue_of(page: str) -> str | None:
    """The cue the Listen page's element names."""
    found = re.search(r'<div class="listen[^"]*" id="listen"[^>]*>', page)
    assert found is not None
    cue = re.search(r' data-silent-cue="(\w+)"', found[0])
    return cue[1] if cue else None


def test_the_listen_page_is_told_the_cue_and_the_items(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A real job that skipped tables and code silently, and says its formula: the page names
    the silent items, and the cue as it was last chosen on any document."""
    make_silent(monkeypatch, Category.TABLES_AND_FIGURES, Category.CODE)
    client, _config = server(tmp_path)
    with client:
        doc = make(client, SHOWING, "paper.md")["doc"]["id"]
        page = page_of(client, doc)
        data: dict[str, Any] = player_data(page)
        blocks = [block for _, _, block, _ in data["shows"]]
        assert len(blocks) == 3
        assert data["silent"] == blocks[1:]
        assert cue_of(page) == "flash"
        assert cue_of(page_of(client, doc, **{"silent-cue": "none"})) == "none"
        assert cue_of(page_of(client, doc, **{"silent-cue": "loud"})) == "flash"


def test_an_audiobook_made_without_skip_silently_names_no_item(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    with client:
        doc = make(client, SHOWING, "paper.md")["doc"]["id"]
        data = player_data(page_of(client, doc))
        assert len(data["shows"]) == 3
        assert data["silent"] == []
