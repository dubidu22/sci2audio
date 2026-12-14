"""The window's own View menu, as far as the page goes (#2324, spec #2294 decision 21).

On macOS an item of the window's menu runs one fixed expression in the page (`run_js`), and a
receiver in app.js, there on every page, does what the item says: on the Listen page what the
View button's items do, Reset layout everywhere, and nothing where a page has no such area.
The menu itself is AppKit's: its unit tests are in tests/unit/test_web_window.py.
"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Page, Response, expect
from test_area_keys import focused_id, open_both
from test_figures_kept import keep as keep_pane
from test_figures_pane import frames, minimised
from test_focus import focusing
from test_footnote_kept import keep as keep_strip
from test_footnote_strip import strip_minimised
from test_reset_layout import LAYOUT, SAID, nothing_kept
from test_settings_layout import height, pane_switch, settings, strip_switch, width
from test_view_menu import panel_open

from conftest import Live, at_rest
from sci2audio.web.i18n import KEYS_COOKIE
from sci2audio.web.view_menu import PAGE_STATE, view_script


def choose(page: Page, view: str) -> None:
    """Choose an item of the window's menu: the expression its action gives `run_js`."""
    page.evaluate(view_script(view))


def reset(page: Page) -> None:
    """Choose Reset layout and wait for its own request: the changes made before it are kept
    first, one request after the other."""

    def drops(answer: Response) -> bool:
        return urlsplit(answer.url).path == LAYOUT and answer.request.method == "DELETE"

    with page.expect_response(drops) as answer:
        choose(page, "reset")
    assert answer.value.status == 204


def state(page: Page) -> dict[str, bool]:
    """What the app asks each page it shows, to enable the menu's items."""
    found: dict[str, bool] = json.loads(page.evaluate(PAGE_STATE))
    return found


def has_areas(page: Page) -> bool:
    return state(page)["areas"]


def test_each_item_acts_on_the_listen_page(signed_in: Page, live: Live, tmp_path: Path) -> None:
    page = signed_in
    open_both(page, live, tmp_path)
    assert state(page) == {"areas": True, "keys": True}
    page.locator("#play").focus()
    choose(page, "figures")
    assert minimised(page)
    assert not strip_minimised(page)
    choose(page, "footnotes")
    assert strip_minimised(page)
    choose(page, "figures")
    choose(page, "footnotes")
    assert not minimised(page)
    assert not strip_minimised(page)
    assert focused_id(page) == "play"  # as the keys, they leave the focus where it was
    choose(page, "panel")
    assert panel_open(page)
    choose(page, "panel")
    assert not panel_open(page)
    choose(page, "figures")
    reset(page)
    assert not minimised(page)
    expect(page.locator("#message")).to_have_text(SAID["en"])
    nothing_kept(page)


def test_focus_listening_is_entered_and_left_by_its_item(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """The window's menu is there in Focus listening too, so its item does what F does, and
    the others what their keys do there: the areas change for after it, and the side panel
    stays closed, as P does nothing there."""
    page = signed_in
    open_both(page, live, tmp_path)
    choose(page, "focus")
    assert focusing(page)
    choose(page, "figures")
    expect(page.locator("#message")).to_have_text(
        "The figures pane will be minimised after Focus listening."
    )
    choose(page, "panel")
    assert focusing(page)
    choose(page, "focus")
    assert not focusing(page)
    assert minimised(page)
    assert not panel_open(page)


def test_the_page_says_when_its_keys_are_off(signed_in: Page, live: Live, tmp_path: Path) -> None:
    """The menu then shows no keys; its items act all the same."""
    page = signed_in
    open_both(page, live, tmp_path)
    page.context.add_cookies([{"name": KEYS_COOKIE, "value": "off", "url": live.url}])
    page.reload()
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    assert state(page) == {"areas": True, "keys": False}
    choose(page, "figures")
    assert minimised(page)


def test_no_area_changes_behind_an_open_dialog(signed_in: Page, live: Live, tmp_path: Path) -> None:
    """As with the keys (#394): the dialog covers the page, so a change would go unseen."""
    page = signed_in
    open_both(page, live, tmp_path)
    page.keyboard.press("?")
    expect(page.locator("dialog[open]")).to_be_visible()
    for view in ("figures", "footnotes", "panel", "focus"):
        choose(page, view)
    page.keyboard.press("Escape")
    expect(page.locator("dialog[open]")).to_have_count(0)
    assert not minimised(page)
    assert not strip_minimised(page)
    assert not panel_open(page)
    assert not focusing(page)


def test_off_the_listen_page_reset_layout_works_and_the_areas_do_nothing(
    signed_in: Page, live: Live
) -> None:
    page = signed_in  # the library
    assert not has_areas(page)
    keep_pane(page, live, "minimised:35")
    keep_strip(page, live, "minimised:25")
    for view in ("figures", "footnotes", "panel", "focus"):
        choose(page, view)
    reset(page)
    expect(page.locator("#message")).to_have_text(SAID["en"])
    nothing_kept(page)


def test_reset_layout_shows_in_settings_when_it_is_open(signed_in: Page, live: Live) -> None:
    """Settings shows the default layout at once; what is typed elsewhere on it and not yet
    saved stays, as it does with Settings' own button."""
    page = signed_in
    keep_pane(page, live, "minimised:35")
    keep_strip(page, live, "minimised:25")
    settings(page, live)
    assert not has_areas(page)
    expect(pane_switch(page)).not_to_be_checked()
    folder = page.locator("#settings-folder")
    folder.fill("/typed/not/saved")
    reset(page)
    expect(page.locator("#message")).to_have_text(SAID["en"])
    for switch in (pane_switch(page), strip_switch(page)):
        expect(switch).to_be_checked()
    for size in (width(page), height(page)):
        expect(size).to_have_value("")
    expect(folder).to_have_value("/typed/not/saved")
    nothing_kept(page)
    page.reload()
    at_rest(page)
    frames(page)
    expect(pane_switch(page)).to_be_checked()


def test_a_reset_by_the_menu_that_fails_is_told(signed_in: Page, live: Live) -> None:
    page = signed_in
    page.route("**" + LAYOUT, lambda route: route.fulfill(status=500, body=""))
    choose(page, "reset")
    expect(page.locator("#message")).not_to_be_empty()
    expect(page.locator("#message")).not_to_have_text(SAID["en"])


def test_a_page_without_the_receiver_is_left_alone(page: Page) -> None:
    """The window's first blank page and the start link have no script: no error there."""
    page.goto("about:blank")
    for view in ("figures", "reset"):
        choose(page, view)
    assert not has_areas(page)
