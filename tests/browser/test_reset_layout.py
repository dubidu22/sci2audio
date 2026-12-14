"""Reset layout in a real browser (#2322, spec #2294 decisions 16, 21, 22 and 23).

One command, in the Listen page's View menu and in Settings' Layout section, undoes every
resize and hide of the figures pane and the footnote strip. The Listen page shows its default
layout at once, with no reload, and the next one opens as with no choice made: the pane
follows a narrow window again, and an area with nothing to show is minimised. The status line
says the layout was reset. Settings' button works without the script too.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from playwright.sync_api import Browser, Page, expect
from test_area_keys import open_both
from test_figures_kept import keep as keep_pane
from test_figures_kept import kept as pane_kept
from test_figures_kept import reload, watch_puts
from test_figures_pane import PLAIN, frames, minimised, open_book
from test_figures_resize import sizes as pane_sizes
from test_footnote_kept import cookie as strip_kept
from test_footnote_kept import keep as keep_strip
from test_footnote_resize import sizes as strip_sizes
from test_footnote_strip import strip_minimised
from test_settings_layout import height, pane_switch, settings, strip_switch, width
from test_view_menu import button, checked, closed, item, open_menu, panel_open

from conftest import Live, at_rest, check_axe, saving
from sci2audio.web.i18n import COOKIE, SKIP_NOTES_COOKIE

LAYOUT = "/api/v1/player/layout"
SAID = {"en": "The layout was reset.", "de": "Das Layout wurde zurückgesetzt."}
NAME = {"en": "Reset layout", "de": "Layout zurücksetzen"}


def reset(page: Page, language: str = "en") -> None:
    """Choose Reset layout in the View menu, and wait until both cookies are gone."""
    open_menu(page)
    with saving(page, LAYOUT) as answer:
        item(page, NAME[language]).click()
    assert answer.value.request.method == "DELETE"
    assert answer.value.status == 204
    frames(page)
    expect(page.locator("#message")).to_have_text(SAID[language])


def nothing_kept(page: Page) -> None:
    assert pane_kept(page) is None
    assert strip_kept(page) is None


def drawn(page: Page) -> tuple[int, int]:
    """The pane's width and the strip's height, in whole px."""
    return round(pane_sizes(page)["pane"]), round(strip_sizes(page)["strip"])


def resize_both(page: Page) -> None:
    for handle, key in (("#figures-handle", "ArrowLeft"), ("#footnotes-handle", "ArrowUp")):
        page.locator(handle).focus()
        with saving(page, LAYOUT):
            page.keyboard.press(f"Shift+{key}")
    frames(page)


def test_reset_in_the_view_menu_undoes_every_resize_and_hide_at_once(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_both(page, live, tmp_path)
    frames(page)
    default = drawn(page)
    page.evaluate("() => { window.notReloaded = true; }")
    resize_both(page)
    wide, tall = drawn(page)
    assert wide > default[0] + 50
    assert tall > default[1] + 50
    for area in ("figures", "footnotes"):
        with saving(page, LAYOUT):
            page.locator(f"#{area} .area-minimise").click()
    assert (pane_kept(page) or "").startswith("minimised:")
    assert (strip_kept(page) or "").startswith("minimised:")
    reset(page)
    # the default layout, on the page as it is
    closed(page)
    expect(button(page)).to_be_focused()
    checked(page, True, True, False)
    assert not minimised(page)
    assert not strip_minimised(page)
    assert drawn(page) == default
    assert page.evaluate("() => window.notReloaded") is True
    nothing_kept(page)
    # sized but shown: the sizes alone go back
    resize_both(page)
    assert drawn(page) == (wide, tall)
    reset(page)
    assert drawn(page) == default
    nothing_kept(page)
    # and the next page opens so, with nothing kept by the reset's own changes
    reload(page)
    assert drawn(page) == default
    checked(page, True, True, False)
    nothing_kept(page)
    assert not live.outside


def test_a_size_not_yet_kept_is_not_kept_after_the_reset(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """The handle's keys are kept once they rest for 0.4 s: a reset before then drops them."""
    page = signed_in
    open_both(page, live, tmp_path)
    page.clock.install()
    page.locator("#figures-handle").focus()
    page.keyboard.press("ArrowLeft")
    page.locator("#footnotes-handle").focus()
    page.keyboard.press("ArrowUp")
    sent = watch_puts(page)
    reset(page)
    page.clock.run_for(1_000)
    frames(page)
    assert len(sent) == 1, sent  # the reset itself
    nothing_kept(page)


def test_a_reset_gives_back_the_narrow_window_s_start_state(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 23: with no choice left, the pane starts minimised under 1100 px and
    follows the window across that width again, also on a page opened with a kept choice."""
    page = signed_in
    open_both(page, live, tmp_path)
    listen = page.url
    keep_pane(page, live, "shown:30")
    page.set_viewport_size({"width": 1050, "height": 900})
    page.goto(listen)
    at_rest(page)
    frames(page)
    assert not minimised(page)  # the kept choice wins
    reset(page)
    assert minimised(page)
    checked(page, False, True, False)
    for wide, folded in ((1280, False), (1024, True), (1440, False)):
        page.set_viewport_size({"width": wide, "height": 900})
        frames(page)
        frames(page)
        assert minimised(page) is folded, wide
    assert round(pane_sizes(page)["pane"]) == 360  # the default from 1440 px
    nothing_kept(page)
    # a choice made after the reset stands again
    with saving(page, LAYOUT):
        page.locator("#figures .area-minimise").click()
    page.set_viewport_size({"width": 1050, "height": 900})
    frames(page)
    page.set_viewport_size({"width": 1280, "height": 900})
    frames(page)
    assert minimised(page)
    assert pane_kept(page) == "minimised"


def test_a_reset_minimises_an_area_with_nothing_to_show(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decisions 8 and 16: the automatic start state of a document with no figure and no
    footnote, also where the page was opened with both areas kept shown."""
    page = signed_in
    open_book(page, live, tmp_path, "plain.md", PLAIN)
    for area in ("figures", "footnotes"):
        with saving(page, LAYOUT):
            page.locator(f"#{area} .area-restore").click()
    assert pane_kept(page) == "shown"
    assert strip_kept(page) == "shown"
    reset(page)
    assert minimised(page)
    assert strip_minimised(page)
    nothing_kept(page)


def test_a_reset_closes_the_side_panel_and_leaves_skip_footnotes(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """The side panel is closed in the default layout (spec decision 23), where it stands
    beside the pane; Skip footnotes is no part of the layout."""
    page = signed_in
    open_both(page, live, tmp_path)
    page.set_viewport_size({"width": 1700, "height": 900})
    frames(page)
    default = drawn(page)
    with saving(page, "/api/v1/player/skip-footnotes"):
        page.locator("#skip-notes").click()
    page.locator("#panel-toggle").click()
    assert panel_open(page)
    reset(page)
    assert not panel_open(page)
    expect(button(page)).to_be_focused()
    checked(page, True, True, False)
    assert drawn(page) == default
    expect(page.locator("#skip-notes")).to_be_checked()
    skipping = [c["value"] for c in page.context.cookies() if c["name"] == SKIP_NOTES_COOKIE]
    assert skipping == ["on"]


def test_a_reset_that_fails_is_told(signed_in: Page, live: Live, tmp_path: Path) -> None:
    """The choices are still kept then, so the status line must not say they are gone."""
    page = signed_in
    open_both(page, live, tmp_path)
    with saving(page, LAYOUT):
        page.keyboard.press("g")
    page.route("**" + LAYOUT, lambda route: route.fulfill(status=500, body=""))
    open_menu(page)
    item(page, "Reset layout").click()
    expect(page.locator("#message")).not_to_be_empty()
    expect(page.locator("#message")).not_to_have_text(SAID["en"])
    assert pane_kept(page) == "minimised"
    page.unroute("**" + LAYOUT)
    reset(page)
    nothing_kept(page)


def test_reset_in_settings_undoes_every_resize_and_hide(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_both(page, live, tmp_path)
    frames(page)
    listen = page.url
    default = drawn(page)
    resize_both(page)
    for key in ("g", "b"):
        with saving(page, LAYOUT):
            page.keyboard.press(key)
    settings(page, live)
    expect(pane_switch(page)).not_to_be_checked()
    expect(width(page)).not_to_have_value("")
    again = page.get_by_role("button", name="Reset layout", exact=True)
    again.focus()
    with saving(page, LAYOUT) as answer:
        page.keyboard.press("Enter")
    assert answer.value.request.method == "DELETE"
    expect(page.locator("#message")).to_have_text(SAID["en"])
    for switch in (pane_switch(page), strip_switch(page)):
        expect(switch).to_be_checked()
    for size in (width(page), height(page)):
        expect(size).to_have_value("")
    expect(again).to_be_focused()  # the page was not loaded again
    nothing_kept(page)
    page.goto(listen)
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    frames(page)
    assert drawn(page) == default
    checked(page, True, True, False)
    nothing_kept(page)
    assert not live.outside


def test_a_reset_in_settings_drops_a_size_typed_just_before_it(signed_in: Page, live: Live) -> None:
    """The click on Reset layout leaves the field, which saves it: the reset comes after it.
    A size outside its limits is never saved, and the reset clears it as well."""
    page = signed_in
    for typed in ("35", "61"):
        settings(page, live)
        width(page).fill(typed)
        page.get_by_role("button", name="Reset layout", exact=True).click()
        expect(page.locator("#message")).to_have_text(SAID["en"])
        expect(width(page)).to_have_value("")
        nothing_kept(page)


def test_a_reset_in_settings_that_fails_is_told(signed_in: Page, live: Live) -> None:
    page = signed_in
    settings(page, live)
    with saving(page, LAYOUT):
        strip_switch(page).click()
    page.route("**" + LAYOUT, lambda route: route.fulfill(status=500, body=""))
    page.get_by_role("button", name="Reset layout", exact=True).click()
    expect(page.locator("#message")).not_to_be_empty()
    expect(page.locator("#message")).not_to_have_text(SAID["en"])
    assert strip_kept(page) == "minimised"


def test_without_the_script_settings_resets_the_layout(browser: Browser, live: Live) -> None:
    context = browser.new_context(java_script_enabled=False)
    try:
        page = context.new_page()
        page.goto(live.start_url)
        keep_pane(page, live, "minimised:35")
        keep_strip(page, live, "minimised:25")
        page.goto(live.url + "/settings")
        expect(pane_switch(page)).not_to_be_checked()
        with saving(page, "/layout"):
            page.get_by_role("button", name="Reset layout", exact=True).click()
        page.wait_for_url(live.url + "/settings")
        nothing_kept(page)
        expect(pane_switch(page)).to_be_checked()
        expect(strip_switch(page)).to_be_checked()
        expect(width(page)).to_have_value("")
        expect(height(page)).to_have_value("")
    finally:
        context.close()


@pytest.mark.parametrize("language", ["en", "de"])
def test_the_reset_layout_passes_axe_in_light_and_dark(
    signed_in: Page, live: Live, tmp_path: Path, language: str
) -> None:
    """The Listen page after a reset and Settings, at 1024, 1280 and 1700 px, the status line
    saying it in the page's language."""
    page = signed_in
    open_both(page, live, tmp_path)
    page.context.add_cookies([{"name": COOKIE, "value": language, "url": live.url}])
    listen = page.url
    for wide in (1024, 1280, 1700):
        page.set_viewport_size({"width": wide, "height": 900})
        keep_pane(page, live, "minimised:45")
        keep_strip(page, live, "minimised:35")
        page.goto(listen)
        at_rest(page)
        reset(page, language)
        checked(page, wide >= 1100, True, False)
        assert not pane_sizes(page)["sideways"]
        check_axe(page, f"listen after Reset layout, {language}, {wide} px")
        page.goto(live.url + "/settings")
        at_rest(page)
        with saving(page, LAYOUT):
            page.get_by_role("button", name=NAME[language], exact=True).click()
        expect(page.locator("#message")).to_have_text(SAID[language])
        assert page.evaluate(
            "() => document.documentElement.scrollWidth <= document.documentElement.clientWidth"
        )
        check_axe(page, f"settings after Reset layout, {language}, {wide} px")
