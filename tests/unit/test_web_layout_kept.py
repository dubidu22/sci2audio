"""The figures pane's and the footnote strip's layout kept for every document (#2317,
#2318, spec #2294 decision 22): the cookies' reading, the route that sets them, and the
Listen page that starts from them.

Each area has its cookie. It holds the area's state, `shown` or `minimised`, and once the
listener sized it, its size as a whole percent of the window: the pane's width, at most
60, `minimised:35`; the strip's height, at most 40. Anything else is no choice.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from test_web_listen import page_of
from test_web_pane import MARKDOWN, pane_of
from test_web_player import make, player_data, server
from web_helpers import ORIGIN, anonymous, app_and_config, browser, program

from sci2audio.web.i18n import (
    FIGURES_PANE_COOKIE,
    FOOTNOTE_STRIP_COOKIE,
    PANE_MAX_SHARE,
    SKIP_NOTES_COOKIE,
    STRIP_MAX_SHARE,
    AreaChoice,
    area_text,
    known_area,
)

ROUTE = "/api/v1/player/layout"
PLAIN = b"# One\n\nJust text here.\n"


@pytest.mark.parametrize(
    ("text", "choice"),
    [
        ("shown", AreaChoice(minimised=False, size=None)),
        ("minimised", AreaChoice(minimised=True, size=None)),
        ("shown:35", AreaChoice(minimised=False, size=35)),
        ("minimised:9", AreaChoice(minimised=True, size=9)),
        ("shown:1", AreaChoice(minimised=False, size=1)),
        ("shown:60", AreaChoice(minimised=False, size=60)),
        (None, None),
        ("", None),
        ("open", None),
        ("Shown", None),
        (" shown", None),
        ("shown ", None),
        ("shown:", None),
        (":35", None),
        ("shown:0", None),
        ("shown:61", None),  # wider than the pane may be
        ("shown:100", None),
        ("shown:035", None),  # a whole percent is written as one
        ("shown:+35", None),
        ("shown:-5", None),
        ("shown:35.5", None),
        ("shown:3e1", None),
        ("shown:35:1", None),
        ("shown:٣٥", None),  # Arabic-Indic digits are no percent here
        ("minimised,shown", None),
        ("shown" * 20, None),
    ],
)
def test_the_cookie_takes_only_known_states_and_whole_percents(
    text: str | None, choice: AreaChoice | None
) -> None:
    assert known_area(text, PANE_MAX_SHARE) == choice


@pytest.mark.parametrize(
    ("text", "choice"),
    [
        ("shown", AreaChoice(minimised=False, size=None)),
        ("minimised", AreaChoice(minimised=True, size=None)),
        ("shown:25", AreaChoice(minimised=False, size=25)),
        ("minimised:12", AreaChoice(minimised=True, size=12)),
        ("shown:1", AreaChoice(minimised=False, size=1)),
        ("shown:40", AreaChoice(minimised=False, size=40)),
        ("shown:41", None),  # taller than the strip may be (spec decision 19)
        ("shown:60", None),  # the pane's most is no height
        ("shown:0", None),
        ("shown:025", None),
        ("minimised:", None),
        ("hidden", None),
        (None, None),
    ],
)
def test_the_strip_s_cookie_takes_only_known_states_and_whole_percents_up_to_40(
    text: str | None, choice: AreaChoice | None
) -> None:
    assert STRIP_MAX_SHARE == 40
    assert known_area(text, STRIP_MAX_SHARE) == choice


@given(st.text(max_size=24), st.sampled_from([PANE_MAX_SHARE, STRIP_MAX_SHARE]))
def test_any_cookie_is_a_choice_that_reads_back_or_none(text: str, most: int) -> None:
    choice = known_area(text, most)
    if choice is not None:
        assert choice.size is None or 1 <= choice.size <= most
        assert area_text(choice) == text  # nothing else reads as a choice
        assert known_area(area_text(choice), most) == choice


COOKIES = {"figures": FIGURES_PANE_COOKIE, "footnotes": FOOTNOTE_STRIP_COOKIE}


@pytest.mark.parametrize(
    ("body", "kept"),
    [
        ({"area": "figures", "state": "minimised", "size": 35}, "minimised:35"),
        ({"area": "figures", "state": "shown", "size": 60}, "shown:60"),
        ({"area": "figures", "state": "shown", "size": 1}, "shown:1"),
        ({"area": "figures", "state": "shown", "size": None}, "shown"),
        ({"area": "figures", "state": "minimised"}, "minimised"),
        # the strip, its height at most 40% of the window (#2318)
        ({"area": "footnotes", "state": "minimised", "size": 25}, "minimised:25"),
        ({"area": "footnotes", "state": "shown", "size": 40}, "shown:40"),
        ({"area": "footnotes", "state": "shown", "size": 1}, "shown:1"),
        ({"area": "footnotes", "state": "shown", "size": None}, "shown"),
        ({"area": "footnotes", "state": "minimised"}, "minimised"),
    ],
)
def test_the_route_keeps_the_choice_in_an_httponly_strict_cookie(
    tmp_path: Path, body: dict[str, Any], kept: str
) -> None:
    app, config = app_and_config(tmp_path)
    response = browser(app, config).put(ROUTE, json=body, headers={"Origin": ORIGIN})
    assert response.status_code == 200
    assert response.json() == {"size": None, **body}
    # the area's own cookie, and only it: the other area's choice stands
    assert len(response.headers.get_list("set-cookie")) == 1
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIES[body['area']]}={kept};")
    attributes = {part.strip().lower() for part in cookie.split(";")[1:]}
    assert "httponly" in attributes
    assert "samesite=strict" in attributes
    assert "path=/" in attributes
    assert "max-age=31536000" in attributes  # one year, like the Settings page's


@pytest.mark.parametrize(
    "body",
    [
        {"area": "strip", "state": "shown"},
        {"area": "Footnotes", "state": "shown"},
        {"area": None, "state": "shown"},
        {"area": "footnotes", "state": "open"},
        {"area": "footnotes", "state": "shown", "size": 41},  # taller than the strip may be
        {"area": "footnotes", "state": "minimised", "size": 60},
        {"area": "footnotes", "state": "shown", "size": 0},
        {"area": "footnotes", "state": "shown", "size": 12.5},
        {"area": "footnotes", "state": "shown", "size": "12"},
        {"area": "footnotes", "state": "shown", "more": 1},
        {"area": "figures", "state": "open"},
        {"area": "figures", "state": "Shown"},
        {"area": "figures", "state": None},
        {"area": "figures"},
        {"state": "shown"},
        {"area": "figures", "state": "shown", "size": 0},
        {"area": "figures", "state": "shown", "size": 61},
        {"area": "figures", "state": "shown", "size": -3},
        {"area": "figures", "state": "shown", "size": 35.5},
        {"area": "figures", "state": "shown", "size": "35"},
        {"area": "figures", "state": "shown", "size": True},  # strict: true is no width
        {"area": "figures", "state": "shown", "more": 1},
        ["figures", "shown"],
        {},
    ],
)
def test_an_unknown_value_is_refused_and_nothing_is_kept(tmp_path: Path, body: Any) -> None:
    app, config = app_and_config(tmp_path)
    response = program(app, config).put(ROUTE, json=body)
    assert response.status_code == 422
    assert response.json()["error"] == "invalid"
    assert "set-cookie" not in response.headers


@pytest.mark.parametrize("area", ["figures", "footnotes"])
def test_the_route_needs_the_token(tmp_path: Path, area: str) -> None:
    app, _config = app_and_config(tmp_path)
    response = anonymous(app).put(ROUTE, json={"area": area, "state": "minimised"})
    assert response.status_code == 401
    assert "set-cookie" not in response.headers


def test_a_reset_expires_both_layout_cookies_and_no_other(tmp_path: Path) -> None:
    """#2322, spec #2294 decision 22: no choice is left for either area. Skip footnotes is no
    part of the layout, so its cookie stands."""
    app, config = app_and_config(tmp_path)
    client = browser(app, config)
    client.headers["Origin"] = ORIGIN
    for area in COOKIES:
        client.put(ROUTE, json={"area": area, "state": "minimised", "size": 35})
    client.put("/api/v1/player/skip-footnotes", json={"skip": True})
    response = client.delete(ROUTE)
    assert response.status_code == 204
    assert response.content == b""
    expired = response.headers.get_list("set-cookie")
    assert [cookie.split("=")[0] for cookie in expired] == list(COOKIES.values())
    for cookie in expired:
        attributes = {part.strip().lower() for part in cookie.split(";")[1:]}
        # the same path and flags as the cookie it expires, so a browser drops that one
        assert {"max-age=0", "path=/", "httponly", "samesite=strict"} <= attributes
    assert not {*client.cookies} & {*COOKIES.values()}
    assert SKIP_NOTES_COOKIE in client.cookies
    assert client.delete(ROUTE).status_code == 204  # nothing kept: nothing to lose


def test_a_reset_needs_the_token_and_the_page_s_own_origin(tmp_path: Path) -> None:
    app, config = app_and_config(tmp_path)
    for client, origin, status in (
        (anonymous(app), ORIGIN, 401),
        (browser(app, config), "http://evil.example", 403),
    ):
        response = client.delete(ROUTE, headers={"Origin": origin})
        assert response.status_code == status
        assert "set-cookie" not in response.headers


# ---- the Listen page drawn as the listener left it ------------------------------------------


def head_of(page: str) -> str:
    """The figures pane's opening tag."""
    found = re.search(r'<section class="figures-pane[^"]*" id="figures"[^>]*>', pane_of(page))
    assert found is not None
    return found[0]


def listen_tag(page: str) -> str:
    """The Listen page's opening tag, up to its other switches (#392, #397)."""
    found = re.search(
        r'<div class="listen[^"]*" id="listen"[^>]*?(?= data-announce| data-sounds|>)', page
    )
    assert found is not None
    return found[0]


def test_without_a_cookie_the_page_is_drawn_as_before(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    with client:
        figured = make(client, MARKDOWN, "notes.md")["doc"]["id"]
        plain = make(client, PLAIN, "plain.md")["doc"]["id"]
        assert head_of(page_of(client, figured)) == (
            '<section class="figures-pane" id="figures" aria-labelledby="figures-heading">'
        )
        assert head_of(page_of(client, plain)) == (
            '<section class="figures-pane minimised" id="figures"'
            ' aria-labelledby="figures-heading">'
        )
        assert listen_tag(page_of(client, figured)) == '<div class="listen has-figures" id="listen"'
        # a cookie that is no choice is none
        for broken in ("open", "shown:61", "<b>", "shown:35.5"):
            page = page_of(client, figured, **{"figures-pane": broken})
            assert "data-kept" not in head_of(page), broken
            assert "data-pane-size" not in listen_tag(page), broken


def test_the_page_opens_in_the_kept_state_with_the_kept_width(tmp_path: Path) -> None:
    """The state is the pane's class and the width a data attribute the stylesheet draws, so
    the page opens as it was left before player.js runs (no visible jump)."""
    client, _config = server(tmp_path)
    with client:
        doc = make(client, MARKDOWN, "notes.md")["doc"]["id"]
        page = page_of(client, doc, **{"figures-pane": "minimised:35"})
        assert head_of(page) == (
            '<section class="figures-pane minimised" id="figures" data-kept="minimised"'
            ' aria-labelledby="figures-heading">'
        )
        assert listen_tag(page) == (
            '<div class="listen has-figures" id="listen" data-pane-size="35"'
        )
        page = page_of(client, doc, **{"figures-pane": "shown"})
        assert head_of(page) == (
            '<section class="figures-pane" id="figures" data-kept="shown"'
            ' aria-labelledby="figures-heading">'
        )
        assert "data-pane-size" not in listen_tag(page)
        german = page_of(client, doc, **{"figures-pane": "shown:42", "language": "de"})
        assert 'data-kept="shown"' in head_of(german)
        assert 'data-pane-size="42"' in listen_tag(german)


def test_a_document_with_nothing_for_the_pane_opens_minimised_whatever_is_kept(
    tmp_path: Path,
) -> None:
    """Spec decision 23: the start state of a document with nothing for the pane holds; the
    kept width waits for the pane to be brought back."""
    client, _config = server(tmp_path)
    with client:
        doc = make(client, PLAIN, "plain.md")["doc"]["id"]
        page = page_of(client, doc, **{"figures-pane": "shown:35"})
        assert head_of(page) == (
            '<section class="figures-pane minimised" id="figures" data-kept="shown"'
            ' aria-labelledby="figures-heading">'
        )
        assert 'data-pane-size="35"' in listen_tag(page)


def test_the_page_knows_which_areas_have_nothing_to_show_whatever_is_kept(tmp_path: Path) -> None:
    """Reset layout (#2322) puts each area back to the state it starts in with no choice kept;
    a page drawn minimised by a kept choice must tell that from one with nothing to show."""
    client, _config = server(tmp_path)
    with client:
        noted = MARKDOWN.replace(b"End.", b"End.[^a]\n\n[^a]: A note.")
        full = make(client, noted, "both.md")["doc"]["id"]
        plain = make(client, PLAIN, "plain.md")["doc"]["id"]
        for doc, empty in ((full, False), (plain, True)):
            for kept in ("", "minimised:35", "shown"):
                page = page_of(client, doc, **{"figures-pane": kept, "footnote-strip": kept})
                assert player_data(page)["empty"] == {"figures": empty, "footnotes": empty}


def test_the_stylesheet_draws_every_kept_width_between_the_minimum_and_60_percent() -> None:
    """Spec decision 19: each whole percent the cookie may hold has its rule, and the width
    it gives is clamped between the pane's readable minimum and 60% of the window."""
    css = (
        Path(__file__).parents[2] / "src" / "sci2audio" / "web" / "static" / "app.css"
    ).read_text(encoding="utf-8")
    shares = {
        int(n): int(v)
        for n, v in re.findall(
            r'\.listen\[data-pane-size="(\d+)"\] \{ --pane-share: (\d+)vw; \}', css
        )
    }
    assert shares == {n: n for n in range(1, PANE_MAX_SHARE + 1)}
    clamped = "clamp(240px, var(--pane-share), 60vw)"
    assert f".listen[data-pane-size] {{ --pane: var(--pane-size, {clamped}); }}" in css


# ---- the footnote strip drawn as the listener left it (#2318) -------------------------------

NOTED = b"# Paper\n\nIt works.[^a] Done.\n\n[^a]: A short note.\n"


def strip_tag(page: str) -> str:
    """The footnote strip's opening tag."""
    found = re.search(r'<section class="footnote-strip[^"]*" id="footnotes"[^>]*>', page)
    assert found is not None
    return found[0]


def test_without_a_strip_cookie_the_strip_is_drawn_as_before(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    with client:
        noted = make(client, NOTED, "notes.md")["doc"]["id"]
        plain = make(client, PLAIN, "plain.md")["doc"]["id"]
        assert strip_tag(page_of(client, noted)) == (
            '<section class="footnote-strip" id="footnotes" aria-labelledby="footnotes-heading">'
        )
        assert strip_tag(page_of(client, plain)) == (
            '<section class="footnote-strip minimised" id="footnotes"'
            ' aria-labelledby="footnotes-heading">'
        )
        # a cookie that is no choice is none, a height past 40% included
        for broken in ("open", "shown:41", "shown:60", "<b>", "shown:25.5"):
            page = page_of(client, noted, **{"footnote-strip": broken})
            assert strip_tag(page) == (
                '<section class="footnote-strip" id="footnotes"'
                ' aria-labelledby="footnotes-heading">'
            ), broken


def test_the_strip_opens_in_its_kept_state_with_its_kept_height(tmp_path: Path) -> None:
    """The state is the strip's class and the height a data attribute the stylesheet draws,
    so the page opens as it was left before player.js runs."""
    client, _config = server(tmp_path)
    with client:
        doc = make(client, NOTED, "notes.md")["doc"]["id"]
        page = page_of(client, doc, **{"footnote-strip": "minimised:30"})
        assert strip_tag(page) == (
            '<section class="footnote-strip minimised" id="footnotes" data-strip-size="30"'
            ' aria-labelledby="footnotes-heading">'
        )
        page = page_of(client, doc, **{"footnote-strip": "shown"})
        assert strip_tag(page) == (
            '<section class="footnote-strip" id="footnotes" aria-labelledby="footnotes-heading">'
        )
        page = page_of(client, doc, **{"footnote-strip": "minimised"})
        assert strip_tag(page).startswith('<section class="footnote-strip minimised" id=')
        german = page_of(client, doc, **{"footnote-strip": "shown:40", "language": "de"})
        assert strip_tag(german) == (
            '<section class="footnote-strip" id="footnotes" data-strip-size="40"'
            ' aria-labelledby="footnotes-heading">'
        )


def test_a_document_without_notes_opens_the_strip_minimised_whatever_is_kept(
    tmp_path: Path,
) -> None:
    """Spec decisions 16 and 23: the start state of a document with no footnote holds; the
    kept height waits for the strip to be brought back."""
    client, _config = server(tmp_path)
    with client:
        doc = make(client, PLAIN, "plain.md")["doc"]["id"]
        page = page_of(client, doc, **{"footnote-strip": "shown:30"})
        assert strip_tag(page) == (
            '<section class="footnote-strip minimised" id="footnotes" data-strip-size="30"'
            ' aria-labelledby="footnotes-heading">'
        )


def test_each_area_opens_from_its_own_cookie_alone(tmp_path: Path) -> None:
    """The pane's kept choice never moves the strip, and the strip's never moves the pane."""
    client, _config = server(tmp_path)
    with client:
        both = make(client, MARKDOWN.replace(b"End.", b"End.[^a]\n\n[^a]: A note."), "both.md")
        doc = both["doc"]["id"]
        page = page_of(client, doc, **{"figures-pane": "minimised:35"})
        assert 'class="figures-pane minimised"' in head_of(page)
        assert strip_tag(page) == (
            '<section class="footnote-strip" id="footnotes" aria-labelledby="footnotes-heading">'
        )
        client.cookies.clear()
        page = page_of(client, doc, **{"footnote-strip": "minimised:30"})
        assert head_of(page) == (
            '<section class="figures-pane" id="figures" aria-labelledby="figures-heading">'
        )
        assert listen_tag(page) == '<div class="listen has-figures" id="listen"'
        assert strip_tag(page).startswith(
            '<section class="footnote-strip minimised" id="footnotes" data-strip-size="30"'
        )


def test_the_stylesheet_draws_every_kept_height_between_two_lines_and_40_percent() -> None:
    """Spec decision 19: each whole percent the strip's cookie may hold has its rule, and the
    height it gives is clamped between the strip's two lines and 40% of the window."""
    css = (
        Path(__file__).parents[2] / "src" / "sci2audio" / "web" / "static" / "app.css"
    ).read_text(encoding="utf-8")
    shares = {
        int(n): int(v)
        for n, v in re.findall(
            r'\.footnote-strip\[data-strip-size="(\d+)"\] \{ --strip-share: (\d+)vh; \}', css
        )
    }
    assert shares == {n: n for n in range(1, STRIP_MAX_SHARE + 1)}
    assert "height: var(--strip-size, clamp(6rem, var(--strip-share, 20vh), 40vh));" in css
