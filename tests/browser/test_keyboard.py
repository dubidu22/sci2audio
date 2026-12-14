"""The main flow with the keyboard alone (AQ-01, #8; D-257): Tab, Shift+Tab, Space, Enter
and the arrow keys. Every stop shows a visible focus ring, the focus lands on the result of
each action, and Tab never gets stuck."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect
from test_flow import PDF, open_coded, open_paper
from test_make_while_analysing import held_after_the_report

from conftest import Hold, Live, settled, tab_key

MAX_TABS = 80


def focused(page: Page) -> dict[str, str]:
    return page.evaluate(
        """() => {
            const el = document.activeElement;
            const style = getComputedStyle(el);
            return {
                tag: el.tagName.toLowerCase(),
                id: el.id || "",
                text: (el.innerText || el.value || el.getAttribute("aria-label") || "").trim(),
                outline: style.outlineStyle,
                width: style.outlineWidth,
            };
        }"""
    )


def tab_to(page: Page, wanted: str, *, back: bool = False) -> None:
    """Press Tab (or Shift+Tab) until the focused element matches `wanted` (an id, or the
    start of its text); each stop on the way must show its focus ring."""
    key = f"Shift+{tab_key(page)}" if back else tab_key(page)
    for _ in range(MAX_TABS):
        page.keyboard.press(key)
        now = focused(page)
        if now["tag"] not in ("body", "html"):
            assert now["outline"] != "none", now  # a visible focus ring
            assert float(now["width"].removesuffix("px")) >= 2, now
        if now["id"] == wanted or now["text"].startswith(wanted):
            return
    raise AssertionError(f"{wanted!r} can't be reached with {key}")


def press_on(page: Page, wanted: str, key: str = "Enter", **kwargs: bool) -> None:
    tab_to(page, wanted, **kwargs)
    page.keyboard.press(key)


def test_the_three_choices_of_a_notice_kind_by_keyboard(signed_in: Page, live: Live) -> None:
    """#2331: one stop for the group, on the choice marked; the arrow keys choose, and Tab
    leaves the group."""
    page = signed_in
    open_coded(page, live)
    tab_to(page, "category-code-notice")
    for key, choice in (
        ("ArrowDown", "silent"),
        ("ArrowRight", "printed"),
        ("ArrowLeft", "silent"),
    ):
        page.keyboard.press(key)
        expect(page.locator(f"#category-code-{choice}")).to_be_checked()
        now = focused(page)
        assert now["id"] == f"category-code-{choice}"
        assert now["outline"] != "none", now  # a visible focus ring
    expect(page.locator("#changed")).to_be_visible()
    page.keyboard.press(tab_key(page))
    assert not focused(page)["id"].startswith("category-code-")
    page.keyboard.press(f"Shift+{tab_key(page)}")
    assert focused(page)["id"] == "category-code-silent"  # back on the choice made
    press_on(page, "Update the analysis")
    expect(page.locator("#changed")).to_be_hidden()
    expect(page.locator("#step-check")).to_be_focused()
    settled(page)
    expect(page.locator("#counts-code")).to_have_text("2 skipped silently")


def test_the_main_flow_by_keyboard(signed_in: Page, live: Live) -> None:
    page = signed_in
    # Playwright catches the file chooser only once it has told the browser to, and it
    # does that in the background when the first "filechooser" listener comes. With the
    # listener added by `expect_file_chooser` the Space below can reach the page first: the
    # browser then opens its own chooser and the test waits in vain. A listener from the
    # start has it in place long before.
    page.on("filechooser", lambda chooser: None)
    tab_to(page, "Skip to the content")  # the first stop
    page.keyboard.press("Enter")
    tab_to(page, "file")
    with page.expect_file_chooser() as chooser:
        page.keyboard.press("Space")
    chooser.value.set_files(files=[PDF])
    press_on(page, "Open and analyse")
    page.wait_for_url(re.compile(r"/documents/[0-9a-f]{16}"))
    expect(page.locator("#summary")).to_be_visible()
    settled(page)

    # a chapter, a switch (in the page's order: the chapters come first, #391), then the
    # update; the focus comes back to the step's heading
    press_on(page, "chapter-1", "Space")
    expect(page.locator("#chapter-1")).not_to_be_checked()
    press_on(page, "category-citations", "Space")
    expect(page.locator("#category-citations")).not_to_be_checked()
    press_on(page, "Update the analysis")
    expect(page.locator("#changed")).to_be_hidden()
    expect(page.locator("#step-check")).to_be_focused()
    settled(page)  # the page may reload once more when the analysis ends (#411)
    expect(page.locator("#counts-citations")).to_contain_text("1 switched off")

    # a list of changes opens with Enter and its table scrolls by keyboard
    press_on(page, "Show 2 changes: Reference list: left out")
    expect(page.locator("details").filter(has_text="Reference list")).to_have_attribute("open", "")

    # the start button explains itself instead of doing nothing silently
    press_on(page, "make")
    expect(page.locator("#message")).to_have_text("Set up the voice first.")
    expect(page.locator("#message")).to_be_focused()

    # the voice setup, back by Shift+Tab to the link
    press_on(page, "Set up the voice", back=True)
    page.wait_for_url(re.compile(r"/voice$"))
    press_on(page, "voice-consent", "Space")
    press_on(page, "Download the voice")
    page.wait_for_url(re.compile(r"/jobs/voices-\d+"))
    expect(page.locator("#result")).to_be_focused()

    # home by the header link, the document by its link
    press_on(page, "sci2audio", back=True)
    page.wait_for_url(live.url + "/")
    press_on(page, "paper")  # its title from the analysis, first on the rail's shelf (#389)
    page.wait_for_url(re.compile(r"/documents/[0-9a-f]{16}"))

    tab_to(page, "speed")
    for _ in range(4):
        page.keyboard.press("ArrowRight")
    expect(page.locator("#speed-exact")).to_have_value("1.04")  # 0.01 a step (#651)
    # the field beside it: Tab reaches it, and the arrows step it as the slider (#651)
    tab_to(page, "speed-exact")
    page.keyboard.press("PageUp")
    expect(page.locator("#speed-exact")).to_have_value("1.14")
    expect(page.locator("#speed")).to_have_value("1.14")
    # the pace of spelled-out abbreviations: one stop for the group, arrows choose (#295)
    tab_to(page, "letter-pace-normal")
    page.keyboard.press("ArrowDown")
    expect(page.locator("#letter-pace-slower")).to_be_checked()
    expect(page.locator("#letter-pace-slower")).to_be_focused()
    press_on(page, "Listen")
    expect(page.locator("#preview-audio")).to_be_focused()
    press_on(page, "make")
    page.wait_for_url(re.compile(r"/jobs/[0-9a-f]{16}-audio-\d+"))
    expect(page.locator("#result")).to_have_text("Your audiobook is ready")
    expect(page.locator("#result")).to_be_focused()
    press_on(page, "Free the speech cache")  # opens its confirm (D-733)
    press_on(page, "Delete the speech cache")
    expect(page.locator("#message")).to_be_focused()
    expect(page.locator("#message")).to_have_text("The speech cache is empty.")


def test_the_end_of_the_audiobook_job_leaves_the_focus_where_the_person_moved_it(
    signed_in: Page, live: Live
) -> None:
    """The page reloads when the job ends; it puts the focus on the result only while the
    person has not moved it. One who went on to another control while the book was made
    finds the focus there again, not taken back to the result (#1147)."""
    page = signed_in
    live.install_voice()
    open_paper(page, live)
    hold = Hold(after=0)
    live.voice.fail_on = hold
    try:
        page.locator("#make").click()
        page.wait_for_url(re.compile(r"/jobs/[0-9a-f]{16}-audio-\d+"))
        assert hold.reached.wait(10)
        tab_to(page, "speed")  # the person moves on while the book is made
    finally:
        hold.gate.set()
    expect(page.locator("#result")).to_have_text("Your audiobook is ready")
    page.wait_for_load_state("load")
    page.wait_for_timeout(500)  # whatever the browser does once the page has loaded
    expect(page.locator("#result")).not_to_be_focused()
    expect(page.locator("#speed")).to_be_focused()
    assert page.evaluate("() => location.hash") == ""


def test_the_end_of_a_job_on_its_own_page_leaves_the_focus_where_the_person_moved_it(
    signed_in: Page, live: Live
) -> None:
    """The same on the job page of the voice download (#1147)."""
    page = signed_in
    live.fetch.delay = 0.5  # the download runs until the person has moved
    page.goto(live.url + "/voice")
    page.get_by_role("checkbox", name=re.compile("I agree")).check()
    page.get_by_role("button", name="Download the voice").click()
    page.wait_for_url(re.compile(r"/jobs/voices-\d+"))
    expect(page.locator("#job-bar")).to_be_visible()
    tab_to(page, "nav-library")
    live.fetch.delay = 0
    expect(page.locator("#result")).to_have_text(
        "The voice is installed. Nothing needs to be downloaded."
    )
    page.wait_for_load_state("load")
    page.wait_for_timeout(500)
    expect(page.locator("#result")).not_to_be_focused()
    expect(page.locator("#nav-library")).to_be_focused()
    assert page.evaluate("() => location.hash") == ""


def test_the_end_of_the_analysis_leaves_the_focus_where_the_person_moved_it(
    signed_in: Page, live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The document page drawn while its analysis runs reloads when the analysis ends; it
    puts the focus on the step's heading only while the person has not moved it. One who
    went on to the voice settings finds the focus there again (#2024, the rule of #1147)."""
    page = signed_in
    written, gate = held_after_the_report(monkeypatch)
    try:
        page.set_input_files("#file", files=[PDF])
        page.get_by_role("button", name="Open and analyse").click()
        page.wait_for_url(re.compile(r"/documents/[0-9a-f]{16}"))
        assert written.wait(30)
        page.reload()  # drawn in the window: the report is there, the analysis still runs
        expect(page.locator("#document[data-events]")).to_have_count(1)
        expect(page.locator("#choose-all")).to_be_enabled()  # the page's script has run
        tab_to(page, "speed")  # the person moves on while the analysis runs
    finally:
        gate.set()
    settled(page)
    page.wait_for_timeout(500)  # whatever the browser does once the page has loaded
    expect(page.locator("#step-check")).not_to_be_focused()
    expect(page.locator("#speed")).to_be_focused()
    assert page.evaluate("() => location.hash") == ""


def test_the_end_of_an_update_leaves_the_focus_where_the_person_moved_it(
    signed_in: Page, live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same after Update: the focus Update puts on the message is the page's, so a
    person who waits still ends on the step's heading (`test_flow.update`), and one who went
    on to the voice settings while the analysis ran keeps their place (#2024)."""
    page = signed_in
    open_paper(page, live)
    page.get_by_role("checkbox", name=re.compile("^References")).check()
    written, gate = held_after_the_report(monkeypatch)
    try:
        press_on(page, "update")
        expect(page.locator("#message")).to_be_focused()
        assert written.wait(30)
        tab_to(page, "speed")
    finally:
        gate.set()
    expect(page.locator("#changed")).to_be_hidden()  # the page came back with a new report
    settled(page)
    page.wait_for_timeout(500)
    expect(page.locator("#step-check")).not_to_be_focused()
    expect(page.locator("#speed")).to_be_focused()
    assert page.evaluate("() => location.hash") == ""


def test_tab_goes_round_every_page_without_a_trap(signed_in: Page, live: Live) -> None:
    page = signed_in
    page.set_input_files("#file", files=[PDF])
    page.get_by_role("button", name="Open and analyse").click()
    page.wait_for_url(re.compile(r"/documents/[0-9a-f]{16}"))
    expect(page.locator("#summary")).to_be_visible()
    settled(page)
    # the document page without its `#step-check`: going to the same address with a
    # fragment only moves to the anchor, and the Tab order would start there (#138)
    document = page.url.split("#", 1)[0]
    for path in (document, live.url + "/", live.url + "/voice"):
        page.goto(path)
        stops = []
        for _ in range(MAX_TABS * 2):
            page.keyboard.press(tab_key(page))
            now = focused(page)
            if now["tag"] == "body":
                break
            stop = (now["tag"], now["id"], now["text"][:30])
            if stops and stops[-1] == stop:
                # Firefox: the press after the page's last stop leaves focus in place (on
                # its way to the browser's own controls); the next one reaches the body.
                # A trap that never lets go still fails below, a cycle at the set (#205).
                continue
            stops.append(stop)
        else:
            raise AssertionError(f"Tab never left {path}: {stops[-5:]}")
        assert stops[0][2] == "Skip to the content"
        assert len(stops) == len(set(stops)), "a stop came twice in one round"
        tabbed = page.evaluate(
            "() => [...document.querySelectorAll('[tabindex]')].map(e => e.tabIndex)"
        )
        assert all(index <= 0 for index in tabbed)  # no tabindex above 0
