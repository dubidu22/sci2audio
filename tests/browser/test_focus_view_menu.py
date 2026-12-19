"""The View button in Focus listening (#2323, spec #2294 decisions 21 and 24).

Its menu, in the Focus view's top row beside Close, holds the figures pane and the footnote
strip as switches, Leave Focus listening and a link to Settings, also with the keys switched
off. Focus itself shows neither area: a switch changes what the page shows after it, and the
status line says so, as keys G and B do there (#2319). Esc closes the open menu first and
leaves Focus only when pressed again. The menu is the sheet's own (#2320), in the style of
test_view_menu.py.
"""

from __future__ import annotations

from pathlib import Path

from playwright.sync_api import Locator, Page, expect
from test_area_keys import open_both
from test_figures_pane import frames, minimised
from test_focus import focusing, nobody_focused
from test_footnote_strip import strip_minimised
from test_view_menu import button as sheet_button
from test_view_menu import checked as sheet_checked
from test_view_menu import menu as sheet_menu

from conftest import Live, at_rest, check_axe, tab_key

NAMES = ("Figures pane", "Footnote strip", "Leave Focus listening", "Settings…")
GERMAN = ("Abbildungsbereich", "Fußnotenstreifen", "Fokus-Hören verlassen", "Einstellungen …")


def button(page: Page) -> Locator:
    return page.locator("#focus-view-button")


def menu(page: Page) -> Locator:
    return page.locator("#focus-view-menu")


def items(page: Page) -> Locator:
    return menu(page).locator('[role="menuitem"], [role="menuitemcheckbox"]')


def item(page: Page, name: str) -> Locator:
    return items(page).filter(has=page.locator(".view-label", has_text=name))


def enter_focus(page: Page) -> None:
    page.locator("#focus-on").click()
    assert focusing(page)
    expect(page.locator("#focus-view")).to_be_focused()
    closed(page)


def open_menu(page: Page) -> None:
    button(page).click()
    expect(menu(page)).to_be_visible()
    expect(button(page)).to_have_attribute("aria-expanded", "true")


def closed(page: Page) -> None:
    expect(menu(page)).to_be_hidden()
    expect(button(page)).to_have_attribute("aria-expanded", "false")


def checked(page: Page, figures: bool, footnotes: bool) -> None:
    for view, on in (("figures", figures), ("footnotes", footnotes)):
        switch = menu(page).locator(f'[data-view="{view}"]')
        expect(switch).to_have_attribute("role", "menuitemcheckbox")
        expect(switch).to_have_attribute("aria-checked", "true" if on else "false")


def no_area_shown(page: Page) -> None:
    assert focusing(page)
    expect(page.locator("#figures")).to_be_hidden()
    expect(page.locator("#footnotes")).to_be_hidden()


def test_the_switches_change_what_shows_after_focus_and_say_so(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decisions 21 and 24: the menu's items by name; each switch folds its area or
    brings it back for the page after Focus, the status line says so, and Focus goes on
    showing neither; both menus show the change."""
    page = signed_in
    open_both(page, live, tmp_path)
    expect(button(page)).to_be_hidden()  # it stands in Focus only
    enter_focus(page)
    expect(button(page)).to_be_visible()
    expect(button(page)).to_have_accessible_name("View")
    expect(sheet_button(page)).to_be_hidden()
    message = page.locator("#message")
    open_menu(page)
    expect(items(page)).to_have_count(4)
    for at, name in enumerate(NAMES):
        expect(items(page).nth(at)).to_have_accessible_name(name)
    checked(page, True, True)
    item(page, "Figures pane").click()
    closed(page)
    expect(button(page)).to_be_focused()
    expect(message).to_be_visible()
    expect(message).to_have_text("The figures pane will be minimised after Focus listening.")
    checked(page, False, True)
    no_area_shown(page)
    open_menu(page)
    item(page, "Footnote strip").click()
    expect(message).to_have_text("The footnote strip will be minimised after Focus listening.")
    checked(page, False, False)
    no_area_shown(page)
    open_menu(page)
    item(page, "Leave Focus listening").click()
    assert not focusing(page)
    expect(page.locator("#focus-view")).to_be_hidden()
    expect(page.locator("#focus-on")).to_be_focused()
    assert minimised(page)
    assert strip_minimised(page)
    expect(page.locator("#figures .area-restore")).to_be_visible()
    expect(page.locator("#footnotes .area-restore")).to_be_visible()
    sheet_checked(page, False, False, False)
    # and back, the status line saying the other way round; G by key checks the switch too
    enter_focus(page)
    checked(page, False, False)
    open_menu(page)
    item(page, "Figures pane").click()
    expect(message).to_have_text("The figures pane will be shown after Focus listening.")
    open_menu(page)
    item(page, "Footnote strip").click()
    expect(message).to_have_text("The footnote strip will be shown after Focus listening.")
    page.keyboard.press("g")
    checked(page, False, True)
    page.keyboard.press("g")
    checked(page, True, True)
    no_area_shown(page)
    page.keyboard.press("Escape")
    assert not focusing(page)
    frames(page)
    assert not minimised(page)
    assert not strip_minimised(page)
    sheet_checked(page, True, True, False)
    assert not live.outside


def test_esc_closes_the_open_menu_first_and_then_leaves_focus(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """One Esc closes the menu, with the focus in it or elsewhere; the next leaves Focus.
    Leaving Focus another way with the menu open closes the menu with it, so neither Focus
    nor the sheet comes back with an open menu."""
    page = signed_in
    open_both(page, live, tmp_path)
    enter_focus(page)
    open_menu(page)
    expect(item(page, "Figures pane")).to_be_focused()
    page.keyboard.press("Escape")
    closed(page)
    assert focusing(page)
    expect(button(page)).to_be_focused()
    # the focus out of the open menu, as after a press on the line between its items
    open_menu(page)
    nobody_focused(page)
    expect(menu(page)).to_be_visible()
    page.keyboard.press("Escape")
    closed(page)
    assert focusing(page)
    expect(button(page)).to_be_focused()
    page.keyboard.press("Escape")
    assert not focusing(page)
    expect(page.locator("#focus-on")).to_be_focused()
    # F leaves Focus with the menu open, and opens Focus with the sheet's menu open, the
    # focus out of the menu both times: no focus leaves it, which would close it by itself
    enter_focus(page)
    open_menu(page)
    nobody_focused(page)
    page.keyboard.press("f")
    assert not focusing(page)
    closed(page)
    expect(page.locator("#focus-on")).to_be_focused()
    sheet_button(page).click()
    expect(sheet_menu(page)).to_be_visible()
    nobody_focused(page)
    page.keyboard.press("f")
    expect(page.locator("#focus-view")).to_be_focused()
    closed(page)
    page.keyboard.press("f")
    expect(sheet_menu(page)).to_be_hidden()
    expect(sheet_button(page)).to_have_attribute("aria-expanded", "false")
    assert not live.outside


def test_the_menu_works_by_keyboard_and_opens_settings(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """The menu-button pattern of the sheet's menu: ArrowDown and ArrowUp open it at either
    end, the arrows wrap, Enter chooses, Tab moves on to Close beside it; the Settings link
    opens Settings."""
    page = signed_in
    open_both(page, live, tmp_path)
    enter_focus(page)
    page.keyboard.press(tab_key(page))
    expect(button(page)).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(item(page, "Figures pane")).to_be_focused()
    page.keyboard.press("ArrowUp")
    expect(item(page, "Settings…")).to_be_focused()
    page.keyboard.press(tab_key(page))
    closed(page)
    expect(page.locator("#focus-off")).to_be_focused()
    button(page).focus()
    page.keyboard.press("ArrowUp")
    page.keyboard.press("ArrowUp")
    expect(item(page, "Leave Focus listening")).to_be_focused()
    page.keyboard.press("Enter")
    assert not focusing(page)
    expect(page.locator("#focus-on")).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator("#focus-view")).to_be_focused()
    open_menu(page)
    item(page, "Settings…").click()
    page.wait_for_url(f"{live.url}/settings")
    assert not live.outside


def test_the_button_stands_there_with_the_keys_switched_off(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 21: the View button needs no keys. With them on, each item offers its
    own, Leave Focus listening both F and Esc; with them off only Esc is left, which leaves
    Focus either way (#394)."""
    page = signed_in
    open_both(page, live, tmp_path)
    enter_focus(page)
    open_menu(page)
    leave = item(page, "Leave Focus listening")
    expect(item(page, "Figures pane")).to_have_attribute("aria-keyshortcuts", "G")
    expect(item(page, "Figures pane").locator("kbd")).to_have_text("G")
    expect(item(page, "Footnote strip")).to_have_attribute("aria-keyshortcuts", "B")
    expect(item(page, "Footnote strip").locator("kbd")).to_have_text("B")
    expect(leave).to_have_attribute("aria-keyshortcuts", "F Escape")
    expect(leave.locator("kbd")).to_have_text(["F", "Esc"])
    expect(item(page, "Settings…").locator("kbd")).to_have_count(0)
    listen = page.url.removeprefix(live.url)
    page.goto(f"{live.url}/appearance?keys=off&back={listen}")
    expect(page.locator("html")).to_have_attribute("data-keys", "off")
    at_rest(page)
    enter_focus(page)
    expect(page.locator(".focus-foot")).to_have_count(0)
    expect(button(page)).to_be_visible()
    open_menu(page)
    expect(menu(page).locator("kbd")).to_have_text(["Esc"])
    expect(leave).to_have_attribute("aria-keyshortcuts", "Escape")
    item(page, "Figures pane").click()
    expect(page.locator("#message")).to_have_text(
        "The figures pane will be minimised after Focus listening."
    )
    open_menu(page)
    page.keyboard.press("Escape")
    closed(page)
    assert focusing(page)
    open_menu(page)
    leave.click()
    assert not focusing(page)
    assert minimised(page)
    page.goto(f"{live.url}/appearance?keys=on&back={listen}")
    expect(page.locator("html")).not_to_have_attribute("data-keys", "off")
    assert not live.outside


def test_axe_passes_in_focus_with_the_menu_open_and_closed(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """axe in Focus listening in light, dark and German at 1024, 1280 and 1700 px, the menu
    open and closed; the open menu stays inside the window, the button stands beside Close on
    the top row, and the page does not scroll sideways."""
    page = signed_in
    open_both(page, live, tmp_path)
    for language, names, view in (("en", NAMES, "View"), ("de", GERMAN, "Ansicht")):
        if language == "de":
            page.set_extra_http_headers({"Accept-Language": "de"})
            page.reload()
            at_rest(page)
        enter_focus(page)
        expect(button(page)).to_have_accessible_name(view)
        for width in (1024, 1280, 1700):
            page.set_viewport_size({"width": width, "height": 900})
            frames(page)
            shown = button(page).bounding_box()
            close = page.locator("#focus-off").bounding_box()
            assert shown is not None
            assert close is not None
            middle = shown["y"] + shown["height"] / 2
            assert abs(middle - (close["y"] + close["height"] / 2)) < 1
            assert 0 < close["x"] - (shown["x"] + shown["width"]) <= 24
            check_axe(page, f"focus, view menu closed, {language}, {width} px")
            open_menu(page)
            for at, name in enumerate(names):
                expect(items(page).nth(at)).to_have_accessible_name(name)
            box = menu(page).bounding_box()
            assert box is not None
            assert box["x"] >= 0
            assert box["x"] + box["width"] <= width
            assert not page.evaluate("() => document.documentElement.scrollWidth > innerWidth")
            check_axe(page, f"focus, view menu open, {language}, {width} px")
            page.keyboard.press("Escape")
            closed(page)
        page.keyboard.press("Escape")
        assert not focusing(page)
    page.set_extra_http_headers({})
    page.set_viewport_size({"width": 1280, "height": 720})
    assert not live.outside
