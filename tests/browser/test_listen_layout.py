"""The Listen page's default layout (#2302, spec #2294 decision 23).

The page opens with the text and the figures pane side by side at every desktop width. The
side panel (Changes, Chapters, Captures) stays closed until P or its button: below 1700 px
it opens over the pane, from 1700 px beside it. Under 1100 px the pane starts minimised; a
choice the listener made on the page wins over that start state. The capture flags end
before the pane or the panel, whichever is nearer.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from playwright.sync_api import Page, expect
from test_captures import at_sentence, flags_at
from test_figures_pane import (
    TWO_CHAPTERS,
    column,
    frames,
    layout,
    minimised,
    move_to,
    open_book,
    shows,
)
from test_listen import uncovered

from conftest import Live, at_rest, check_axe, tab_key
from sci2audio.web.i18n import FIGURES_PANE_COOKIE

WIDTHS = (1024, 1280, 1440, 1700)


def at_width(page: Page, width: int, height: int = 900) -> None:
    page.set_viewport_size({"width": width, "height": height})
    # the width's change events come with a frame; a key before them would race them
    frames(page)
    frames(page)


def still(page: Page) -> None:
    """Wait until the page has not scrolled for five frames. A move or a focus scrolls it
    smoothly, and axe run mid-scroll saw the text passing under the footnote strip as
    covering the strip's Skip footnotes switch, or the switch as covering a button of the
    text (#2307, on Linux CI): what is checked is the layout at rest."""
    page.evaluate(
        """() => new Promise((done) => {
            let last = null;
            let same = 0;
            const step = () => {
                const now = document.scrollingElement.scrollTop;
                same = now === last ? same + 1 : 0;
                last = now;
                if (same >= 5) done();
                else requestAnimationFrame(step);
            };
            requestAnimationFrame(step);
        })"""
    )


def boxes(page: Page) -> dict[str, Any]:
    """Where the text, the pane and the panel stand, and how the panel stands."""
    found: dict[str, Any] = page.evaluate(
        """() => {
            const box = (id) => {
                const e = document.getElementById(id);
                const r = e.getBoundingClientRect();
                return getComputedStyle(e).display === 'none' || !r.width ? null
                    : {left: r.left, right: r.right, width: r.width, top: r.top,
                       bottom: r.bottom, position: getComputedStyle(e).position};
            };
            const sheet = document.querySelector('.sheet').getBoundingClientRect().width;
            return {text: box('text'), sheet, pane: box('figures'), panel: box('context')};
        }"""
    )
    return found


def test_the_side_panel_starts_closed_at_every_width_and_is_not_remembered(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 23: closed until P, at every width, and a reload closes it again."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    toggle = page.locator("#panel-toggle")
    panel = page.locator("#context")
    for width in (*WIDTHS, 1800):
        at_width(page, width)
        page.reload()
        at_rest(page)
        expect(page.locator("#timeline")).to_be_enabled()
        frames(page)
        expect(panel).to_be_hidden()
        expect(toggle).to_have_attribute("aria-expanded", "false")
        expect(toggle).to_have_accessible_name("Show the side panel")
        expect(page.locator("#figures")).to_be_visible()
        toggle.click()
        expect(panel).to_be_visible()
        expect(toggle).to_have_attribute("aria-expanded", "true")
        expect(toggle).to_have_accessible_name("Hide the side panel")
    # opened, then the page again: closed (not remembered)
    page.reload()
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    expect(panel).to_be_hidden()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    assert not live.outside


def test_below_1700_px_the_panel_opens_over_the_pane(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 23: P or the button opens the panel over the pane; the sheet keeps its
    width, Esc closes it, and the focus never goes under it (#444)."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    toggle = page.locator("#panel-toggle")
    panel = page.locator("#context")
    for width in (1024, 1280, 1440, 1699):
        at_width(page, width)
        before = boxes(page)
        assert before["panel"] is None, (width, before)
        assert before["pane"] is not None, (width, before)
        # P opens it over the pane, with the focus on its tab
        page.locator("#next-sentence").focus()
        page.keyboard.press("p")
        expect(panel).to_be_visible()
        expect(page.locator("#tab-outline")).to_be_focused()
        found = boxes(page)
        assert found["panel"]["position"] == "fixed", (width, found)
        assert found["sheet"] == before["sheet"], (width, before, found)
        assert found["pane"] == before["pane"], (width, before, found)
        # over the pane: it covers the pane's right edge
        assert found["panel"]["left"] < found["pane"]["right"] <= found["panel"]["right"] + 1
        # Esc closes it; the focus goes to its button, which nothing covers then
        page.keyboard.press("Escape")
        expect(panel).to_be_hidden()
        expect(toggle).to_be_focused()
        expect(toggle).to_have_attribute("aria-expanded", "false")
        assert uncovered(page)
        # by the button, and out of it by Tab: it closes, and the focus is under nothing
        toggle.click()
        expect(panel).to_be_visible()
        page.locator("#follow").focus()
        page.keyboard.press(tab_key(page))
        expect(panel).to_be_hidden()
        assert uncovered(page)
        # Shift+Tab before its first control: the button it covered, open no longer
        toggle.click()
        expect(page.locator("#tab-outline")).to_be_focused()
        page.keyboard.press(f"Shift+{tab_key(page)}")
        expect(panel).to_be_hidden()
        assert uncovered(page)
    assert not live.outside


def test_from_1700_px_the_panel_opens_beside_the_pane(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 23: text, pane and panel side by side, the text at 40ch or more."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    toggle = page.locator("#panel-toggle")
    for width in (1700, 1800, 2200):
        at_width(page, width)
        if toggle.get_attribute("aria-expanded") != "true":
            toggle.click()
        frames(page)
        found = boxes(page)
        size = layout(page)
        assert found["panel"] is not None, (width, found)
        assert found["panel"]["position"] == "sticky", (width, found)
        assert found["text"]["right"] <= found["pane"]["left"], (width, found)
        assert found["pane"]["right"] <= found["panel"]["left"], (width, found)
        assert size["text"]["width"] >= 40 * size["ch"], (width, size)
        assert not size["sideways"], (width, size)
    # the button hides it again, and the pane keeps its place
    toggle.click()
    frames(page)
    found = boxes(page)
    assert found["panel"] is None, found
    assert found["pane"] is not None, found
    assert not live.outside


def test_from_1100_px_the_pane_stands_beside_the_text_whatever_the_panel_does(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#2297's interim rule goes: from 1100 px the pane is beside the text, open, with the
    panel open or closed, and the text keeps its measure where the pane's minimum allows."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    toggle = page.locator("#panel-toggle")
    for width in (1100, 1280, 1440, 1700, 1800):
        at_width(page, width)
        for panel_open in (False, True):
            if (toggle.get_attribute("aria-expanded") == "true") != panel_open:
                toggle.click()
            frames(page)
            assert not minimised(page), (width, panel_open)
            expect(page.locator("#figures-list")).to_be_visible()
            found = layout(page)
            assert not found["sideways"], (width, panel_open)
            assert found["pane"] is not None, (width, panel_open, found)
            assert found["pane"]["left"] >= found["text"]["right"], (width, found)
            if found["pane"]["width"] > 241:
                assert found["text"]["width"] >= 40 * found["ch"] - 1, (width, found)
        page.keyboard.press("Escape")  # an overlay closes before the next width
        if toggle.get_attribute("aria-expanded") == "true":
            toggle.click()
    assert not live.outside


def test_under_1100_px_the_pane_starts_minimised_and_a_choice_wins(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 23: the narrow window's start state follows the window until the
    listener chooses; from then on their choice stands at every width."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    restore = page.locator("#figures .area-restore")
    minimise = page.locator("#figures .area-minimise")
    # opened under 1100 px: a bar, which restores like any other
    at_width(page, 1024)
    page.reload()
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    assert minimised(page)
    expect(restore).to_be_visible()
    expect(page.locator("#figures-list")).to_be_hidden()
    assert column(page, "#figures")["width"] <= 56
    # no choice yet: a wider window shows the pane, a narrower one folds it again
    at_width(page, 1280)
    assert not minimised(page)
    at_width(page, 1099)
    assert minimised(page)
    # the listener brings it back: it stays at every width
    restore.click()
    assert not minimised(page)
    expect(minimise).to_be_focused()
    for width in (1280, 1024, 1060):
        at_width(page, width)
        assert not minimised(page), width
        assert not layout(page)["sideways"], width
    # and folds it at 1280 px: it stays folded, also back under 1100 px and wider again
    at_width(page, 1280)
    minimise.click()
    for width in (1024, 1440, 1800):
        at_width(page, width)
        assert minimised(page), width
    # the choice is kept for the next page (#2317): opened again, it is still folded
    at_width(page, 1150)
    page.reload()
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    assert minimised(page)
    # opened from 1100 px with no choice kept: shown, and a narrower window folds it while
    # nobody chose
    page.context.clear_cookies(name=FIGURES_PANE_COOKIE)
    page.reload()
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    assert not minimised(page)
    at_width(page, 1024)
    assert minimised(page)
    # the handle is a choice too: Enter brings the pane back for good
    page.locator("#figures-handle").focus()
    page.keyboard.press("Enter")
    assert not minimised(page)
    at_width(page, 1280)
    at_width(page, 1024)
    assert not minimised(page)
    assert not live.outside


def test_the_flags_end_before_the_pane_or_the_panel_whichever_is_nearer(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#1691: a capture's flags stand in the gutter right of the text and never under the
    pane, its bar, or the panel beside them."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    toggle = page.locator("#panel-toggle")
    for width, panel_open, folded in (
        (1800, True, False),
        (1800, True, True),
        (1700, False, False),
        (1440, True, False),
        (1280, False, True),
        (1024, False, True),
    ):
        at_width(page, width)
        if minimised(page) != folded:
            page.locator("#figures .area-minimise" if folded else "#figures .area-restore").click()
        frames(page)
        sentence = at_sentence(page, 1)
        for key in "qm":
            page.keyboard.press(key)
        if panel_open:
            toggle.click()  # the button, so the focus stays out of the panel's keys
            frames(page)
        flags = flags_at(page, sentence)
        assert [flag["kind"] for flag in flags] == ["quote", "mark"], (width, flags)
        found = boxes(page)
        nearest = min(
            area["left"]
            for area in (found["pane"], found["panel"])
            if area is not None and area["position"] == "sticky"
        )
        for flag in flags:
            assert flag["x"] + flag["width"] <= nearest, (width, panel_open, flag, found)
        if panel_open:
            page.keyboard.press("Escape")
            if toggle.get_attribute("aria-expanded") == "true":
                toggle.click()
        page.evaluate("() => document.activeElement.blur()")
        for key in "qm":  # take them back for the next width
            page.keyboard.press(key)
    assert not live.outside


def test_axe_passes_at_each_width_in_light_dark_and_german(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """At 1024, 1280, 1440 and 1700 px, the panel closed and open, light and dark
    (`check_axe`), in English and German."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    events = shows(page)
    toggle = page.locator("#panel-toggle")
    for language in ("en", "de"):
        if language == "de":
            page.set_extra_http_headers({"Accept-Language": "de"})
            page.reload()
            at_rest(page)
            expect(page.locator("#figures-heading")).to_have_text("Abbildungen")
        for width in WIDTHS:
            at_width(page, width)
            move_to(page, events[-1][0] + 0.2)
            frames(page)
            expect(page.locator("#figures")).to_be_visible()
            still(page)
            check_axe(page, f"listen, the panel closed, {language}, {width} px")
            toggle.click()
            expect(page.locator("#context")).to_be_visible()
            still(page)
            check_axe(page, f"listen, the panel open, {language}, {width} px")
            page.keyboard.press("Escape")
            if toggle.get_attribute("aria-expanded") == "true":
                toggle.click()
            expect(page.locator("#context")).to_be_hidden()
    page.set_extra_http_headers({})
    page.set_viewport_size({"width": 1280, "height": 720})
