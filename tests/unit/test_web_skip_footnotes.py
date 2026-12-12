"""Skip footnotes kept for every document and the next start (#2308, spec #2294 decision 11):
the cookie's reading, the route that sets it, and the Listen page drawn in the kept state.

The cookie holds `on` or `off`; a missing cookie and any other value count as off.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from test_web_listen import page_of
from test_web_player import make, server
from web_helpers import ORIGIN, anonymous, app_and_config, browser, program

from sci2audio.web.i18n import SKIP_NOTES, SKIP_NOTES_COOKIE, known_skip_notes

ROUTE = "/api/v1/player/skip-footnotes"
NOTED = b"# Paper\n\nIt works.[^a] Done.\n\n[^a]: A short note.\n"


@pytest.mark.parametrize(
    ("text", "skip"),
    [
        ("on", True),
        ("off", False),
        (None, False),
        ("", False),
        ("ON", False),
        ("On", False),
        (" on", False),
        ("on ", False),
        ("true", False),
        ("1", False),
        ("yes", False),
        ("onon", False),
        ("<b>", False),
    ],
)
def test_only_on_switches_it_on(text: str | None, skip: bool) -> None:
    assert known_skip_notes(text) is skip


@given(st.text(max_size=12))
def test_any_other_cookie_counts_as_off(text: str) -> None:
    assert known_skip_notes(text) is (text == "on")


@pytest.mark.parametrize(("skip", "kept"), [(True, "on"), (False, "off")])
def test_the_route_keeps_the_switch_in_an_httponly_strict_cookie(
    tmp_path: Path, skip: bool, kept: str
) -> None:
    app, config = app_and_config(tmp_path)
    response = browser(app, config).put(ROUTE, json={"skip": skip}, headers={"Origin": ORIGIN})
    assert response.status_code == 200
    assert response.json() == {"skip": skip}
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{SKIP_NOTES_COOKIE}={kept};")
    assert kept in SKIP_NOTES
    attributes = {part.strip().lower() for part in cookie.split(";")[1:]}
    assert "httponly" in attributes
    assert "samesite=strict" in attributes
    assert "path=/" in attributes
    assert "max-age=31536000" in attributes  # one year, like the Settings page's


@pytest.mark.parametrize(
    "body",
    [
        {"skip": "on"},
        {"skip": 1},  # strict: 1 is no switch
        {"skip": 0},
        {"skip": "true"},
        {"skip": None},
        {},
        {"skip": True, "more": 1},
        [True],
        True,
    ],
)
def test_an_unknown_value_is_refused_and_nothing_is_kept(tmp_path: Path, body: Any) -> None:
    app, config = app_and_config(tmp_path)
    response = program(app, config).put(ROUTE, json=body)
    assert response.status_code == 422
    assert response.json()["error"] == "invalid"
    assert "set-cookie" not in response.headers


def test_the_route_needs_the_token(tmp_path: Path) -> None:
    app, _config = app_and_config(tmp_path)
    response = anonymous(app).put(ROUTE, json={"skip": True})
    assert response.status_code == 401
    assert "set-cookie" not in response.headers


def switch_of(page: str) -> str:
    """The Skip footnotes switch as the server draws it."""
    found = re.search(r'<input [^>]*id="skip-notes"[^>]*>', page)
    assert found is not None
    return found[0]


def test_the_listen_page_draws_the_switch_in_the_kept_state(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    with client:
        doc = make(client, NOTED, "notes.md")["doc"]["id"]
        drawn = switch_of(page_of(client, doc))
        assert " checked" not in drawn
        # the browser's own form restore would flip it after load: the server's state stands
        assert 'autocomplete="off"' in drawn
        assert " checked" in switch_of(page_of(client, doc, **{"skip-footnotes": "on"}))
        for other in ("off", "ON", "1", "<b>", ""):
            drawn = switch_of(page_of(client, doc, **{"skip-footnotes": other}))
            assert " checked" not in drawn, other
        german = page_of(client, doc, **{"skip-footnotes": "on", "language": "de"})
        assert " checked" in switch_of(german)
