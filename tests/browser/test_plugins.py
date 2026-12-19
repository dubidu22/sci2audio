"""The text-step plugins in a real browser (#668, #685, #688): the document page lists the
plugins an analysis ran with and offers a switch to run without them, and the privacy page
names the installed ones and what a plugin can do; all pass axe, the privacy page in
English and German."""

from __future__ import annotations

from playwright.sync_api import Page, expect
from test_flow import open_paper, update
from web_helpers import plugin_steps

from conftest import Live, check_axe, tab_key
from sci2audio.app import JobRunner


def with_plugin(live: Live) -> None:
    live.state.runner = JobRunner(plugin_steps())


def test_the_document_page_lists_its_plugins_and_passes_axe(signed_in: Page, live: Live) -> None:
    page = signed_in
    with_plugin(live)
    open_paper(page, live)
    plugins = page.locator("#plugins")
    expect(plugins).to_contain_text("ampersand-and")
    expect(plugins).to_contain_text("sci2audio-example 0.1")
    check_axe(page, "document page with a text-step plugin")


def test_the_plugin_switch_works_by_keyboard_and_passes_axe(signed_in: Page, live: Live) -> None:
    page = signed_in
    with_plugin(live)
    open_paper(page, live)
    switch = page.get_by_role("switch", name="Run without text-step plugins")
    expect(switch).not_to_be_checked()
    check_axe(page, "document page with the plugin switch")
    # reached with Tab from the control before it: the closed line of the kinds of change
    # this paper has none of (#1513)
    page.locator("#kinds-empty summary").focus()
    page.keyboard.press(tab_key(page))
    expect(switch).to_be_focused()
    page.keyboard.press("Space")
    expect(switch).to_be_checked()
    expect(page.locator("#changed")).to_be_visible()  # a new analysis shows what it changes
    update(page)
    expect(page.locator("#plugins")).to_contain_text("switched off for this analysis")
    expect(page.locator("#plugins")).not_to_contain_text("ampersand-and")
    expect(switch).to_be_checked()
    check_axe(page, "document page with the plugins switched off")


def test_the_privacy_page_names_the_plugin_and_passes_axe(signed_in: Page, live: Live) -> None:
    page = signed_in
    page.goto(live.url + "/privacy")
    expect(page.locator("#plugins-installed")).to_contain_text("No text-step plugins are installed")
    with_plugin(live)
    page.reload()
    expect(page.locator("#plugins-installed")).to_contain_text("ampersand-and")
    check_axe(page, "privacy page with a text-step plugin")
    page.goto(live.url + "/language?language=de&back=/privacy")
    expect(page.locator("html")).to_have_attribute("lang", "de")
    expect(page.locator("#plugins-installed")).to_contain_text("ampersand-and")
    check_axe(page, "privacy page with a text-step plugin, German")
