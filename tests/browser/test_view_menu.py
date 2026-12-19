"""The View button on the Listen page (#2320, spec #2294 decisions 19 and 21).

Its menu holds every view switch of the page, so a browser, which has no window menu, has
them too: the figures pane, the footnote strip and the side panel as switches, Focus
listening, Reset layout (#2322, test_reset_layout.py), and a link to Settings. Each item
calls the code its key calls. The switches'
checked states follow every change to their area, also one made by key, bar button or
handle. The menu follows the APG menu-button pattern. Key caps and `aria-keyshortcuts` show
only while the keys are on. In the style of test_area_keys.py.
"""

from __future__ import annotations

from pathlib import Path

from playwright.sync_api import Locator, Page, expect
from test_area_keys import focused_id, open_both
from test_figures_pane import frames, minimised
from test_focus import focusing, nobody_focused
from test_footnote_strip import strip_minimised

from conftest import Live, at_rest, check_axe, tab_key

NAMES = (
    "Figures pane",
    "Footnote strip",
    "Side panel",
    "Focus listening",
    "Reset layout",
    "Settings…",
)
GERMAN = (
    "Abbildungsbereich",
    "Fußnotenstreifen",
    "Seitenleiste",
    "Fokus-Hören",
    "Layout zurücksetzen",
    "Einstellungen …",
)


def button(page: Page) -> Locator:
    return page.locator("#view-button")


def menu(page: Page) -> Locator:
    return page.locator("#view-menu")


def items(page: Page) -> Locator:
    return menu(page).locator('[role="menuitem"], [role="menuitemcheckbox"]')


def item(page: Page, name: str) -> Locator:
    return items(page).filter(has=page.locator(".view-label", has_text=name))


def switch(page: Page, view: str) -> Locator:
    return page.locator(f'#view-menu [data-view="{view}"]')


def open_menu(page: Page) -> None:
    button(page).click()
    expect(menu(page)).to_be_visible()
    expect(button(page)).to_have_attribute("aria-expanded", "true")


def closed(page: Page) -> None:
    expect(menu(page)).to_be_hidden()
    expect(button(page)).to_have_attribute("aria-expanded", "false")


def panel_open(page: Page) -> bool:
    return page.locator("#panel-toggle").get_attribute("aria-expanded") == "true"


def checked(page: Page, figures: bool, footnotes: bool, panel: bool) -> None:
    for view, on in (("figures", figures), ("footnotes", footnotes), ("panel", panel)):
        expect(switch(page, view)).to_have_attribute("aria-checked", "true" if on else "false")


def test_the_menu_holds_every_view_switch_and_each_acts(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 21: Figures pane, Footnote strip, Side panel, Focus listening, Reset
    layout and Settings..., each doing what its key does; a chosen item closes the menu."""
    page = signed_in
    open_both(page, live, tmp_path)
    expect(button(page)).to_be_enabled()
    expect(button(page)).to_have_accessible_name("View")
    closed(page)
    open_menu(page)
    names = items(page)
    expect(names).to_have_count(6)
    for at, name in enumerate(NAMES):
        expect(names.nth(at)).to_have_accessible_name(name)
    for view in ("figures", "footnotes", "panel"):
        expect(switch(page, view)).to_have_attribute("role", "menuitemcheckbox")
    for view in ("focus", "reset"):  # actions, not switches
        expect(switch(page, view)).to_have_attribute("role", "menuitem")
    checked(page, True, True, False)
    # the figures pane folds and comes back, kept as a press of its button is
    item(page, "Figures pane").click()
    closed(page)
    assert minimised(page)
    assert not strip_minimised(page)
    expect(button(page)).to_be_focused()
    checked(page, False, True, False)
    open_menu(page)
    item(page, "Figures pane").click()
    assert not minimised(page)
    checked(page, True, True, False)
    # the footnote strip
    open_menu(page)
    item(page, "Footnote strip").click()
    closed(page)
    assert strip_minimised(page)
    assert not minimised(page)
    checked(page, True, False, False)
    open_menu(page)
    item(page, "Footnote strip").click()
    assert not strip_minimised(page)
    # the side panel: below 1700 px over the pane, with the focus in it, as its toggle opens it
    open_menu(page)
    item(page, "Side panel").click()
    closed(page)
    assert panel_open(page)
    expect(page.locator("#context")).to_be_visible()
    checked(page, True, True, True)
    page.keyboard.press("Escape")
    assert not panel_open(page)
    checked(page, True, True, False)
    # from 1700 px beside the pane: the item opens it and closes it again
    page.set_viewport_size({"width": 1700, "height": 900})
    frames(page)
    open_menu(page)
    item(page, "Side panel").click()
    assert panel_open(page)
    open_menu(page)
    expect(switch(page, "panel")).to_have_attribute("aria-checked", "true")
    item(page, "Side panel").click()
    assert not panel_open(page)
    expect(button(page)).to_be_focused()
    page.set_viewport_size({"width": 1440, "height": 900})
    # Focus listening
    open_menu(page)
    item(page, "Focus listening").click()
    assert focusing(page)
    expect(page.locator("#focus-view")).to_be_focused()
    page.keyboard.press("Escape")
    assert not focusing(page)
    # Settings... goes to Settings
    open_menu(page)
    item(page, "Settings…").click()
    page.wait_for_url(f"{live.url}/settings")
    assert not live.outside


def test_the_switches_follow_every_change_made_elsewhere(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decisions 19 and 21: a key, a bar button or a handle changes an area, and its
    switch in the menu says so, the menu open or closed."""
    page = signed_in
    open_both(page, live, tmp_path)
    checked(page, True, True, False)
    nobody_focused(page)
    page.keyboard.press("g")
    checked(page, False, True, False)
    page.keyboard.press("b")
    checked(page, False, False, False)
    page.locator("#figures .area-restore").click()
    checked(page, True, False, False)
    page.locator("#footnotes .area-restore").click()
    checked(page, True, True, False)
    page.locator("#figures .area-minimise").click()
    checked(page, False, True, False)
    handle = page.locator("#figures-handle")
    handle.focus()
    page.keyboard.press("Enter")
    assert not minimised(page)
    checked(page, True, True, False)
    page.locator("#footnotes-handle").focus()
    page.keyboard.press("Enter")
    checked(page, True, False, False)
    page.keyboard.press("Enter")
    checked(page, True, True, False)
    # the side panel by P and by its own toggle
    nobody_focused(page)
    page.keyboard.press("p")
    checked(page, True, True, True)
    page.keyboard.press("p")
    checked(page, True, True, False)
    page.locator("#panel-toggle").click()
    checked(page, True, True, True)
    page.locator("#panel-close").click()
    checked(page, True, True, False)
    # with the menu open, a key still acts, and the open menu shows it
    open_menu(page)
    page.keyboard.press("g")
    expect(switch(page, "figures")).to_have_attribute("aria-checked", "false")
    assert minimised(page)
    expect(menu(page)).to_be_visible()
    page.keyboard.press("Escape")
    closed(page)
    expect(button(page)).to_be_focused()
    page.keyboard.press("g")
    checked(page, True, True, False)
    assert not live.outside


def test_the_menu_follows_the_menu_button_pattern(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """APG menu button: Enter, Space and ArrowDown open the menu on its first item, ArrowUp
    on its last; the arrows move and wrap, Home and End go to the ends; Esc closes it with
    the focus back on the button; Tab closes it and moves on. Space and Enter choose an
    item; a press outside closes the menu."""
    page = signed_in
    open_both(page, live, tmp_path)
    view = button(page)
    first = item(page, "Figures pane")
    last = item(page, "Settings…")
    for opener in ("Enter", " ", "ArrowDown"):
        view.focus()
        page.keyboard.press(opener)
        expect(menu(page)).to_be_visible()
        expect(first).to_be_focused()
        page.keyboard.press("Escape")
        closed(page)
        expect(view).to_be_focused()
    page.keyboard.press("ArrowUp")
    expect(last).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(first).to_be_focused()  # wraps
    page.keyboard.press("ArrowUp")
    expect(last).to_be_focused()  # wraps
    page.keyboard.press("ArrowUp")
    expect(item(page, "Reset layout")).to_be_focused()
    page.keyboard.press("Home")
    expect(first).to_be_focused()
    page.keyboard.press("End")
    expect(last).to_be_focused()
    for _ in range(2):
        page.keyboard.press("ArrowDown")
    expect(item(page, "Footnote strip")).to_be_focused()
    # Space chooses the switch, Enter too; the menu closes, the focus back on the button
    page.keyboard.press(" ")
    closed(page)
    assert strip_minimised(page)
    expect(view).to_be_focused()
    assert not focusing(page)
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")
    expect(item(page, "Footnote strip")).to_be_focused()
    page.keyboard.press("Enter")
    closed(page)
    assert not strip_minimised(page)
    expect(view).to_be_focused()
    # Tab closes it and moves on to Focus, beside the button; Shift+Tab back before it
    page.keyboard.press("Enter")
    expect(first).to_be_focused()
    page.keyboard.press(tab_key(page))
    closed(page)
    expect(page.locator("#focus-on")).to_be_focused()
    view.focus()
    page.keyboard.press("Enter")
    page.keyboard.press(f"Shift+{tab_key(page)}")
    closed(page)
    assert focused_id(page) not in ("view-button", "BODY")
    # a press outside closes it, and the focus is not pulled back
    open_menu(page)
    page.locator(".ai-notice").click()
    closed(page)
    # the focus leaving it otherwise closes it too
    open_menu(page)
    page.locator("#play").focus()
    closed(page)
    # the button again closes it
    open_menu(page)
    button(page).click()
    closed(page)
    # Enter on the link goes to Settings
    view.focus()
    page.keyboard.press("ArrowUp")
    expect(last).to_be_focused()
    page.keyboard.press("Enter")
    page.wait_for_url(f"{live.url}/settings")
    assert not live.outside


def test_the_keys_show_only_while_they_are_on_and_the_items_work_either_way(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """The key caps and `aria-keyshortcuts` G, B, P and F while the keys are on, none while
    they are off; the items work by pointer and keyboard either way."""
    page = signed_in
    open_both(page, live, tmp_path)
    open_menu(page)
    for view, letter in (("figures", "G"), ("footnotes", "B"), ("panel", "P"), ("focus", "F")):
        expect(switch(page, view)).to_have_attribute("aria-keyshortcuts", letter)
        expect(switch(page, view).locator("kbd")).to_have_text(letter)
        expect(switch(page, view).locator("kbd")).to_be_visible()
    page.keyboard.press("Escape")
    listen = page.url.removeprefix(live.url)
    page.goto(f"{live.url}/appearance?keys=off&back={listen}")
    expect(page.locator("html")).to_have_attribute("data-keys", "off")
    at_rest(page)
    open_menu(page)
    expect(menu(page).locator("kbd")).to_have_count(0)
    expect(menu(page).locator("[aria-keyshortcuts]")).to_have_count(0)
    item(page, "Figures pane").click()
    assert minimised(page)
    button(page).focus()
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    closed(page)
    assert not minimised(page)
    page.goto(f"{live.url}/appearance?keys=on&back={listen}")
    expect(page.locator("html")).not_to_have_attribute("data-keys", "off")
    assert not live.outside


def test_axe_passes_with_the_menu_open_and_closed(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """axe on the Listen page in light, dark and German at 1024, 1280 and 1700 px, the menu
    open and closed; the open menu stays inside the window and the page does not scroll
    sideways."""
    page = signed_in
    open_both(page, live, tmp_path)
    for language, names in (("en", NAMES), ("de", GERMAN)):
        if language == "de":
            page.set_extra_http_headers({"Accept-Language": "de"})
            page.reload()
            at_rest(page)
            expect(button(page)).to_have_accessible_name("Ansicht")
        for width in (1024, 1280, 1700):
            page.set_viewport_size({"width": width, "height": 900})
            frames(page)
            check_axe(page, f"listen, view menu closed, {language}, {width} px")
            open_menu(page)
            listed = items(page)
            for at, name in enumerate(names):
                expect(listed.nth(at)).to_have_accessible_name(name)
            box = menu(page).bounding_box()
            assert box is not None
            assert box["x"] >= 0
            assert box["x"] + box["width"] <= width
            assert not page.evaluate("() => document.documentElement.scrollWidth > innerWidth")
            check_axe(page, f"listen, view menu open, {language}, {width} px")
            page.keyboard.press("Escape")
            closed(page)
    page.set_extra_http_headers({})
    page.set_viewport_size({"width": 1280, "height": 720})
    assert not live.outside
