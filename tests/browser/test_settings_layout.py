"""Settings' Layout section in a real browser (#2321, spec #2294 decision 22): the figures
pane and the footnote strip shown or minimised and sized for every document, saved on change
by the script and by its Save button without it; what the Listen page changes shows here."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Browser, Locator, Page, expect
from test_area_keys import open_both
from test_figures_kept import kept as pane_kept
from test_figures_kept import reload
from test_figures_pane import frames, minimised
from test_figures_resize import sizes
from test_footnote_kept import cookie as strip_kept
from test_footnote_strip import strip_minimised

from conftest import Live, at_rest, check_axe, inside, saving
from sci2audio.web.i18n import COOKIE

LAYOUT = "/api/v1/player/layout"


def outside(url: str, live: Live) -> None:
    if not inside(url, live.url):
        live.outside.append(url)


def settings(page: Page, live: Live) -> None:
    page.goto(live.url + "/settings")
    at_rest(page)
    # app.js has wired the section: it saves on change and hides its buttons
    expect(page.locator("#layout-figures .save-line")).to_be_hidden()
    expect(page.locator("#layout-footnotes .save-line")).to_be_hidden()


def pane_switch(page: Page) -> Locator:
    return page.get_by_role("switch", name="Figures pane")


def strip_switch(page: Page) -> Locator:
    return page.get_by_role("switch", name="Footnote strip")


def width(page: Page) -> Locator:
    return page.get_by_role("spinbutton", name="Width of the figures pane")


def height(page: Page) -> Locator:
    return page.get_by_role("spinbutton", name="Height of the footnote strip")


def test_a_change_saves_itself_and_the_next_listen_page_shows_it(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_both(page, live, tmp_path)
    listen = page.url
    page.set_viewport_size({"width": 1440, "height": 900})
    settings(page, live)
    expect(pane_switch(page)).to_be_checked()  # the default layout, before any choice
    expect(strip_switch(page)).to_be_checked()
    expect(width(page)).to_have_value("")
    expect(height(page)).to_have_value("")
    with saving(page, LAYOUT):
        strip_switch(page).click()
    assert strip_kept(page) == "minimised"
    assert pane_kept(page) is None  # the other area stands
    width(page).fill("30")
    with saving(page, LAYOUT):
        page.keyboard.press("Enter")
    assert pane_kept(page) == "shown:30"
    page.goto(listen)
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    frames(page)
    assert not minimised(page)
    found = sizes(page)
    assert abs(found["pane"] - 0.3 * found["window"]) <= 1, found
    assert strip_minimised(page)
    # an emptied size is the default again
    settings(page, live)
    expect(width(page)).to_have_value("30")
    width(page).fill("")
    with saving(page, LAYOUT):
        width(page).blur()
    assert pane_kept(page) == "shown"
    with saving(page, LAYOUT):
        pane_switch(page).click()
    assert pane_kept(page) == "minimised"
    page.goto(listen)
    at_rest(page)
    assert minimised(page)


def test_the_keyboard_steps_through_the_sizes_and_keeps_its_place(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    settings(page, live)
    with saving(page, LAYOUT):
        height(page).fill("20")
        height(page).blur()
    height(page).focus()
    for step in ("21", "22"):
        with saving(page, LAYOUT):
            page.keyboard.press("ArrowUp")
        expect(height(page)).to_have_value(step)
    expect(height(page)).to_be_focused()  # the page was not loaded again
    page.wait_for_load_state("networkidle")
    assert strip_kept(page) == "shown:22"
    pane_switch(page).focus()
    with saving(page, LAYOUT):
        page.keyboard.press("Space")
    expect(pane_switch(page)).to_be_focused()
    expect(pane_switch(page)).not_to_be_checked()
    assert pane_kept(page) == "minimised"


def test_a_size_outside_its_limits_is_not_saved(signed_in: Page, live: Live) -> None:
    page = signed_in
    sent: list[str] = []
    page.on("request", lambda request: sent.append(request.url) if LAYOUT in request.url else None)
    for field, value in ((width(page), "61"), (height(page), "41"), (width(page), "0")):
        settings(page, live)
        field.fill(value)
        page.keyboard.press("Enter")
        assert field.evaluate("field => field.validity.valid") is False
        frames(page)
    assert sent == []
    assert pane_kept(page) is None
    assert strip_kept(page) is None


def test_a_size_is_kept_when_a_link_is_the_next_click(signed_in: Page, live: Live) -> None:
    """Leaving the field saves it, and the click that left it opens another page at once."""
    page = signed_in
    settings(page, live)
    width(page).fill("35")
    # Playwright's WebKit cancels the page's keepalive request as the page leaves while its
    # requests are routed, which WebKit itself does not (#2517): the fence is lifted for the
    # click, and a request outside the server is still noted, which fails the test
    assert live.outside == []
    page.unroute("**/*")
    page.on("request", lambda request: outside(request.url, live))
    page.locator('a[href="/"]').first.click()
    page.wait_for_url(live.url + "/")
    settings(page, live)
    expect(width(page)).to_have_value("35")


def test_a_failed_save_is_told(signed_in: Page, live: Live) -> None:
    page = signed_in
    settings(page, live)
    page.route("**" + LAYOUT, lambda route: route.fulfill(status=500, body=""))
    strip_switch(page).click()
    expect(page.locator("#message")).not_to_be_empty()
    page.unroute("**" + LAYOUT)
    with saving(page, LAYOUT):  # and the next change is sent all the same
        strip_switch(page).click()
    assert strip_kept(page) == "shown"


def test_a_change_on_the_listen_page_shows_in_the_section(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """By key, bar button, handle and View menu, also when Back leads to Settings."""
    page = signed_in
    open_both(page, live, tmp_path)
    listen = page.url
    with saving(page, LAYOUT):
        page.keyboard.press("g")
    settings(page, live)
    expect(pane_switch(page)).not_to_be_checked()
    expect(strip_switch(page)).to_be_checked()
    page.goto(listen)
    reload(page)
    with saving(page, LAYOUT):
        page.locator("#footnotes .area-minimise").click()
    with saving(page, LAYOUT):
        page.locator("#view-button").click()
        page.locator('#view-menu [data-view="figures"]').click()
    page.locator("#figures-handle").focus()
    with saving(page, LAYOUT):
        page.keyboard.press("ArrowLeft")
    share = page.locator("#figures-handle").get_attribute("aria-valuenow")
    page.go_back()  # to the Settings page shown before, with its switches as they were then
    page.wait_for_url(live.url + "/settings")
    expect(pane_switch(page)).to_be_checked()
    expect(width(page)).to_have_value(str(share))
    expect(strip_switch(page)).not_to_be_checked()


def test_without_the_script_the_forms_save_and_come_back(
    browser: Browser, live: Live, browser_context_args: dict[str, Any]
) -> None:
    context = browser.new_context(**browser_context_args, java_script_enabled=False)
    try:
        page = context.new_page()
        page.goto(live.start_url)
        page.goto(live.url + "/settings")
        form = page.locator("#layout-figures")
        pane_switch(page).uncheck()
        width(page).fill("35")
        with saving(page, "/layout"):
            form.get_by_role("button", name="Save").click()
        page.wait_for_url(live.url + "/settings")
        assert pane_kept(page) == "minimised:35"
        assert strip_kept(page) is None
        expect(pane_switch(page)).not_to_be_checked()
        expect(width(page)).to_have_value("35")
        pane_switch(page).check()
        with saving(page, "/layout"):
            form.get_by_role("button", name="Save").click()
        page.wait_for_url(live.url + "/settings")
        assert pane_kept(page) == "shown:35"
        expect(pane_switch(page)).to_be_checked()
    finally:
        context.close()


@pytest.mark.parametrize("language", ["en", "de"])
def test_the_section_in_each_language_fits_and_passes_axe(
    signed_in: Page, live: Live, language: str
) -> None:
    """At 1024 px and wider, in light and dark."""
    page = signed_in
    page.context.add_cookies([{"name": COOKIE, "value": language, "url": live.url}])
    names = {
        "en": ("Layout of the Listen page", "Figures pane", "Footnote strip",
               "Width of the figures pane", "Height of the footnote strip"),
        "de": ("Layout der Seite „Anhören“", "Abbildungsbereich", "Fußnotenstreifen",
               "Breite des Abbildungsbereichs", "Höhe des Fußnotenstreifens"),
    }[language]  # fmt: skip
    for wide in (1024, 1280, 1700):
        page.set_viewport_size({"width": wide, "height": 900})
        settings(page, live)
        section = page.get_by_role("region", name=names[0])
        expect(section.get_by_role("heading", level=2)).to_have_text(names[0])
        for name in names[1:3]:
            expect(section.get_by_role("switch", name=name, exact=True)).to_be_visible()
        for name in names[3:]:
            expect(section.get_by_role("spinbutton", name=name, exact=True)).to_be_visible()
        # the side panel's state is never remembered, so it has no switch here
        expect(section.get_by_role("switch")).to_have_count(2)
        assert page.evaluate(
            "() => document.documentElement.scrollWidth <= document.documentElement.clientWidth"
        )
        check_axe(page, f"settings with the layout section, {language}, {wide} px")
    assert re.search(r"1 (to|bis) 60", section.inner_text())


@pytest.mark.parametrize("wide", [1280, 1440, 1700])
def test_the_first_step_starts_from_the_default_size(
    signed_in: Page, live: Live, tmp_path: Path, wide: int
) -> None:
    """#2468: an empty field is the default size, so Up makes the area one step larger than
    the Listen page's default and Down one smaller, never its smallest. Below 1280 px the
    Listen page narrows the pane to the room the text leaves it, which Settings cannot
    measure: there its default is the pane's own, before that fit."""
    page = signed_in
    open_both(page, live, tmp_path)
    page.set_viewport_size({"width": wide, "height": 800})
    page.reload()
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    pane = int(page.locator("#figures-handle").get_attribute("aria-valuenow") or "0")
    strip = int(page.locator("#footnotes-handle").get_attribute("aria-valuenow") or "0")
    assert pane > 1
    assert strip > 1
    settings(page, live)
    width(page).focus()
    with saving(page, LAYOUT):
        page.keyboard.press("ArrowUp")
    expect(width(page)).to_have_value(str(pane + 1))
    page.wait_for_load_state("networkidle")
    assert pane_kept(page) == f"shown:{pane + 1}"
    height(page).focus()
    with saving(page, LAYOUT):
        page.keyboard.press("ArrowDown")
    expect(height(page)).to_have_value(str(strip - 1))
    page.wait_for_load_state("networkidle")
    assert strip_kept(page) == f"shown:{strip - 1}"


@pytest.mark.parametrize(
    ("language", "words"),
    [("en", "Not saved. Width of the figures pane"), ("de", "Nicht gespeichert. Breite des")],
)
def test_a_refused_size_is_marked_and_told(
    signed_in: Page, live: Live, language: str, words: str
) -> None:
    page = signed_in
    page.context.add_cookies([{"name": COOKIE, "value": language, "url": live.url}])
    sent: list[str] = []
    page.on("request", lambda request: sent.append(request.url) if LAYOUT in request.url else None)
    settings(page, live)
    field = page.locator("#layout-figures-size")
    switch = page.locator("#layout-figures-shown")
    valid_edge = field.evaluate("field => getComputedStyle(field).borderTopColor")
    field.fill("80")
    page.keyboard.press("Tab")  # leaving the field
    expect(field).to_have_attribute("aria-invalid", "true")
    expect(page.locator("#message")).to_contain_text(words)
    expect(page.locator("#message")).to_contain_text("60")
    assert field.evaluate("field => getComputedStyle(field).borderTopColor") != valid_edge
    field.fill("90")
    page.keyboard.press("Enter")  # pressing Enter in it says so too, and no bubble hides it
    expect(field).to_have_attribute("aria-invalid", "true")
    frames(page)
    assert sent == []
    assert pane_kept(page) is None
    # the switch beside it is still saved, with the size kept before
    with saving(page, LAYOUT):
        switch.click()
    assert pane_kept(page) == "minimised"
    # emptying a refused field clears its error mark at once
    field.fill("")
    expect(field).not_to_have_attribute("aria-invalid", "true")
    field.fill("30")
    with saving(page, LAYOUT):
        page.keyboard.press("Tab")
    expect(field).not_to_have_attribute("aria-invalid", "true")
    assert pane_kept(page) == "minimised:30"
    # Reset layout drops that size too: a refused number afterwards falls back to the default
    with saving(page, LAYOUT):
        page.locator("#layout-reset button").click()
    assert pane_kept(page) is None
    field.fill("80")
    page.keyboard.press("Tab")
    expect(field).to_have_attribute("aria-invalid", "true")
    with saving(page, LAYOUT):
        switch.click()
    assert pane_kept(page) == "minimised"
