"""Settings' Layout section (#2321, spec #2294 decision 22): the figures pane and the footnote
strip shown or minimised, and their sizes, for every document.

Its two GET forms work without the script and go to `/layout`, which sets the cookies the
Listen page's own route sets (#2317, #2318), each area's alone.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from test_web_layout_kept import head_of, listen_tag, strip_tag
from test_web_listen import page_of
from test_web_pane import MARKDOWN
from test_web_player import make, server
from web_helpers import ORIGIN, anonymous, app_and_config, browser

from sci2audio.web.i18n import FIGURES_PANE_COOKIE, FOOTNOTE_STRIP_COOKIE, load_table


def client_of(tmp_path: Path) -> Any:
    client = browser(*app_and_config(tmp_path))
    client.headers["Origin"] = ORIGIN
    return client


def section_of(page: str) -> str:
    """The Layout section of the Settings page."""
    found = re.search(r'<section class="panel" aria-labelledby="layout-head">.*?</section>', page,
                      re.DOTALL)  # fmt: skip
    assert found is not None
    return found[0]


def form_of(page: str, area: str) -> str:
    found = re.search(rf'<form [^>]*id="layout-{area}".*?</form>', section_of(page), re.DOTALL)
    assert found is not None
    return found[0]


def field(form: str, name: str, kind: str) -> str:
    found = re.search(rf'<input type="{kind}"[^>]* name="{name}"[^>]*>', form)
    assert found is not None
    return found[0]


# ---- the route ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("query", "cookies"),
    [
        ("area=figures&state=shown", {FIGURES_PANE_COOKIE: "shown"}),
        ("area=figures&state=minimised&size=", {FIGURES_PANE_COOKIE: "minimised"}),
        # the switch on: its own "shown" comes after the hidden "minimised" and wins
        ("area=figures&state=minimised&state=shown&size=35", {FIGURES_PANE_COOKIE: "shown:35"}),
        ("area=figures&state=minimised&size=60", {FIGURES_PANE_COOKIE: "minimised:60"}),
        ("area=footnotes&state=shown&size=1", {FOOTNOTE_STRIP_COOKIE: "shown:1"}),
        ("area=footnotes&state=minimised&size=40", {FOOTNOTE_STRIP_COOKIE: "minimised:40"}),
        ("area=footnotes&state=shown&size=41", {}),  # taller than the strip may be
        ("area=figures&state=shown&size=61", {}),  # wider than the pane may be
        ("area=figures&state=shown&size=0", {}),
        ("area=figures&state=shown&size=-5", {}),
        ("area=figures&state=shown&size=35.5", {}),
        ("area=figures&state=shown&size=wide", {}),
        ("area=figures&state=shown%3A35", {}),  # a state is a state, never the cookie's text
        ("area=figures&state=open&size=35", {}),
        ("area=figures&size=35", {}),
        ("area=panel&state=shown", {}),  # the side panel's state is not remembered
        ("area=Figures&state=shown", {}),
        ("state=shown&size=35", {}),
        ("reset=some", {}),
        ("theme=dark", {}),  # the Appearance section's choices are not this route's
        ("", {}),
    ],
)
def test_the_route_keeps_only_known_choices(
    tmp_path: Path, query: str, cookies: dict[str, str]
) -> None:
    response = client_of(tmp_path).get(f"/layout?back=/settings&{query}", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/settings"
    set_cookies = response.headers.get_list("set-cookie")
    assert {c.split("=")[0]: c.split("=")[1].split(";")[0] for c in set_cookies} == cookies
    for cookie in set_cookies:
        assert "HttpOnly" in cookie
        assert "SameSite=strict" in cookie
        assert "Max-Age=31536000" in cookie
        assert "Path=/" in cookie


def test_a_reset_expires_both_cookies_and_comes_back(tmp_path: Path) -> None:
    """#2322: no choice is left for either area, so the default layout applies again."""
    client = client_of(tmp_path)
    client.get("/layout?area=figures&state=minimised&size=35")
    client.get("/layout?area=footnotes&state=shown&size=25")
    response = client.get("/layout?reset=all&back=/settings", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/settings"
    expired = response.headers.get_list("set-cookie")
    assert [cookie.split("=")[0] for cookie in expired] == [
        FIGURES_PANE_COOKIE,
        FOOTNOTE_STRIP_COOKIE,
    ]
    for cookie in expired:
        for attribute in ("Max-Age=0", "Path=/", "HttpOnly", "SameSite=strict"):
            assert attribute in cookie
    page = client.get("/settings").text
    for area in ("figures", "footnotes"):
        assert field(form_of(page, area), "state", "checkbox").endswith(" checked>")
        assert 'value=""' in field(form_of(page, area), "size", "number")


@pytest.mark.parametrize("back", ["https://example.com/", "//example.com", "/\\x", None])
def test_the_route_goes_back_only_to_this_server(tmp_path: Path, back: str | None) -> None:
    params = {"area": "figures", "state": "shown"} | ({} if back is None else {"back": back})
    response = client_of(tmp_path).get("/layout", params=params, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"


@pytest.mark.parametrize("choice", ["area=figures&state=minimised", "reset=all"])
def test_the_route_is_guarded_like_the_appearance(tmp_path: Path, choice: str) -> None:
    app, config = app_and_config(tmp_path)
    asked = f"/layout?{choice}"
    outsider = anonymous(app).get(asked, follow_redirects=False)
    assert outsider.status_code == 401
    client = browser(app, config)
    client.headers["Origin"] = ORIGIN
    cross = client.get(asked, headers={"Sec-Fetch-Site": "cross-site"}, follow_redirects=False)
    assert cross.status_code == 403
    elsewhere = client.get(asked, headers={"Origin": "http://evil.example"}, follow_redirects=False)
    assert elsewhere.status_code == 403
    for refused in (outsider, cross, elsewhere):
        assert "set-cookie" not in refused.headers


# ---- the section -------------------------------------------------------------------------


def test_the_section_shows_the_default_layout_before_any_choice(tmp_path: Path) -> None:
    page = client_of(tmp_path).get("/settings").text
    for area, most in (("figures", 60), ("footnotes", 40)):
        form = form_of(page, area)
        assert 'method="get" action="/layout"' in form
        assert '<input type="hidden" name="back" value="/settings">' in form
        assert f'<input type="hidden" name="area" value="{area}">' in form
        # the hidden "minimised" comes before the switch, so a switch that is on wins
        assert form.index('name="state" value="minimised"') < form.index('role="switch"')
        switch = field(form, "state", "checkbox")
        assert 'value="shown"' in switch
        assert switch.endswith(" checked>")  # spec decision 23: both areas show by default
        size = field(form, "size", "number")
        assert f'min="1" max="{most}" step="1" value=""' in size


def test_the_section_shows_how_each_area_was_left(tmp_path: Path) -> None:
    """Whatever set the cookie: the Listen page's route or this section's."""
    client = client_of(tmp_path)
    put = client.put(
        "/api/v1/player/layout", json={"area": "figures", "state": "minimised", "size": 35}
    )
    assert put.status_code == 200
    page = client.get("/settings").text
    figures = form_of(page, "figures")
    assert "checked" not in field(figures, "state", "checkbox")
    assert 'value="35"' in field(figures, "size", "number")
    footnotes = form_of(page, "footnotes")  # the other area stands
    assert field(footnotes, "state", "checkbox").endswith(" checked>")
    assert 'value=""' in field(footnotes, "size", "number")
    page = client.get("/layout?area=footnotes&state=minimised&size=25&back=/settings").text
    footnotes = form_of(page, "footnotes")
    assert "checked" not in field(footnotes, "state", "checkbox")
    assert 'value="25"' in field(footnotes, "size", "number")
    assert 'value="35"' in field(form_of(page, "figures"), "size", "number")


def test_a_forged_cookie_counts_as_no_choice(tmp_path: Path) -> None:
    client = client_of(tmp_path)
    client.cookies.set(FIGURES_PANE_COOKIE, "minimised:61")
    client.cookies.set(FOOTNOTE_STRIP_COOKIE, '"><script>')
    page = client.get("/settings").text
    for area in ("figures", "footnotes"):
        assert field(form_of(page, area), "state", "checkbox").endswith(" checked>")
        assert 'value=""' in field(form_of(page, area), "size", "number")


def test_the_next_listen_page_opens_as_the_section_says(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    with client:
        noted = MARKDOWN.replace(b"End.", b"End.[^a]\n\n[^a]: A note.")
        doc = make(client, noted, "both.md")["doc"]["id"]
        client.get("/layout?area=figures&state=minimised&state=shown&size=42&back=/settings")
        client.get("/layout?area=footnotes&state=minimised&size=30&back=/settings")
        page = page_of(client, doc)
        assert 'class="figures-pane"' in head_of(page)
        assert 'data-pane-size="42"' in listen_tag(page)
        assert 'class="footnote-strip minimised"' in strip_tag(page)
        assert 'data-strip-size="30"' in strip_tag(page)


def test_the_section_has_reset_layout(tmp_path: Path) -> None:
    """A form of its own, so it works without the script (#2322, spec decision 22)."""
    for language in ("en", "de"):
        client = client_of(tmp_path / language)
        client.cookies.set("sci2audio-language", language)
        form = form_of(client.get("/settings").text, "reset")
        table = load_table(language)
        assert 'method="get" action="/layout"' in form
        assert '<input type="hidden" name="back" value="/settings">' in form
        assert '<input type="hidden" name="reset" value="all">' in form
        assert f">{table['listen.view_reset']}</button>" in form
        assert table["settings.layout_reset_hint"] in form


def test_the_side_panel_is_not_in_the_section(tmp_path: Path) -> None:
    """Its open state is never remembered (#2302, spec decision 23)."""
    section = section_of(client_of(tmp_path).get("/settings").text)
    assert re.findall(r'name="area" value="(\w+)"', section) == ["figures", "footnotes"]
    assert load_table("en")["listen.panel"] not in section


@pytest.mark.parametrize("language", ["en", "de"])
def test_the_section_speaks_the_page_s_language(tmp_path: Path, language: str) -> None:
    client = client_of(tmp_path)
    client.cookies.set("sci2audio-language", language)
    section = section_of(client.get("/settings").text)
    table = load_table(language)
    assert f'<h2 id="layout-head">{table["settings.layout"]}</h2>' in section
    for key in ("listen.view_figures", "listen.view_footnotes"):
        assert f">{table[key]}</label>" in section
    for key in ("settings.layout_width", "settings.layout_height"):
        assert f">{table[key]}</label>" in section


def test_the_privacy_page_names_settings_as_a_place_that_sets_both_cookies() -> None:
    for language, place in (("en", "or on the Settings page"), ("de", "oder auf der Seite Einst")):
        assert load_table(language)["privacy.cookies"].count(place) == 2


def test_the_privacy_page_says_what_reset_layout_deletes() -> None:
    """#2322: the two cookies end before their year."""
    for language in ("en", "de"):
        table = load_table(language)
        assert table["listen.view_reset"] in table["privacy.cookies"].rsplit("shown:25", 1)[1]
