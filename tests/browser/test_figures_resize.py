"""The figures pane's handle (#2301, spec #2294 decision 19).

Between the text and the figures pane a handle makes the pane wider or narrower: dragged by
the pointer, or focused and moved by the arrow keys. Enter folds the pane away and brings it
back, a double-click returns it to its default width. The pane stays between 240 px and 60%
of the window, and the text keeps about 40ch. The pane's width is its column: the gutter the
handle stands in and the pane beside it. The width lasts for the page, held as the pane's
share of the window (#2317 remembers it).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from playwright.sync_api import Page, Route, expect
from test_figures_pane import TWO_CHAPTERS, frames, minimised, move_to, open_book, shows
from test_follow_voice import settle
from test_player import highlighted

from conftest import Live, drag_by, tab_key

HANDLE = "#figures-handle"


def sizes(page: Page) -> dict[str, Any]:
    """The pane's column, the text's width and 40ch of it, the window, the handle's values."""
    found: dict[str, Any] = page.evaluate(
        """() => {
            const pane = document.getElementById('figures');
            const box = pane.getBoundingClientRect();
            const text = document.getElementById('text');
            const zero = document.createElement('span');
            zero.textContent = '0';
            text.append(zero);
            const ch = zero.getBoundingClientRect().width;
            zero.remove();
            const handle = document.getElementById('figures-handle');
            const value = (name) => handle.hasAttribute(name)
                ? Number(handle.getAttribute(name)) : null;
            return {
                pane: box.width + parseFloat(getComputedStyle(pane).marginLeft),
                text: text.getBoundingClientRect().width, ch,
                window: document.documentElement.clientWidth,
                now: value('aria-valuenow'), min: value('aria-valuemin'),
                max: value('aria-valuemax'),
                sideways: document.documentElement.scrollWidth > innerWidth,
            };
        }"""
    )
    return found


def at_width(page: Page, width: int, panel_open: bool = False) -> None:
    page.set_viewport_size({"width": width, "height": 900})
    frames(page)
    if width >= 1280:
        open_now = page.locator("#panel-toggle").get_attribute("aria-expanded") == "true"
        if open_now != panel_open:
            page.locator("#panel-toggle").click()
    frames(page)
    frames(page)


def press(page: Page, key: str) -> dict[str, Any]:
    page.keyboard.press(key)
    frames(page)
    return sizes(page)


def within_limits(found: dict[str, Any]) -> None:
    assert found["pane"] >= 240 - 1, found
    assert found["pane"] <= 0.6 * found["window"] + 1, found
    # the text keeps 40ch, unless the pane's minimum leaves it less
    if found["pane"] > 240 + 1:
        assert found["text"] >= 40 * found["ch"] - 1, found
    assert not found["sideways"], found
    assert found["min"] <= found["now"] <= found["max"], found


def test_the_handle_is_a_named_vertical_separator_that_says_the_panes_share(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    at_width(page, 1440)
    handle = page.get_by_role("separator", name="Resize the figures pane")
    expect(handle).to_be_visible()
    expect(handle).to_have_attribute("aria-orientation", "vertical")
    expect(handle).to_have_attribute("aria-controls", "figures")
    expect(handle).to_have_attribute("tabindex", "0")
    expect(handle).not_to_have_attribute("aria-disabled", "true")
    found = sizes(page)
    assert found["now"] == round(found["pane"] / found["window"] * 100), found
    assert found["min"] == round(240 / found["window"] * 100), found
    # the text's 40ch comes before 60% of the window here
    room = found["pane"] + found["text"] - 40 * found["ch"]
    assert found["max"] == round(min(room, 0.6 * found["window"]) / found["window"] * 100)
    # in Tab order between the text and the pane's own buttons
    page.locator("#figures .area-minimise").focus()
    page.keyboard.press(f"Shift+{tab_key(page)}")
    expect(handle).to_be_focused()
    assert not live.outside


def test_the_default_width_is_320_px_and_360_px_from_1440_px(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    for width, panel_open, wanted in (
        (1280, False, 320),
        (1439, False, 320),
        (1440, False, 360),
        (1800, True, 360),
    ):
        at_width(page, width, panel_open)
        found = sizes(page)
        assert abs(found["pane"] - wanted) < 1, (width, found)
        within_limits(found)
    # where the text would drop under 40ch, the pane gives way down to its minimum
    at_width(page, 1150)
    found = sizes(page)
    assert found["pane"] < 320, found
    within_limits(found)
    assert not live.outside


def test_the_keys_move_the_handle_and_never_the_sentence(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Left and Right by 16 px, with Shift by 64 px, Home and End to the minimum and the
    maximum; Up and Down neither move the sentence nor stop the page following the voice."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    at_width(page, 1440)
    events = shows(page)
    move_to(page, events[0][0] + 0.2)
    page.wait_for_function("() => document.querySelector('[aria-current=true]') !== null")
    sentence = highlighted(page)
    page.locator(HANDLE).focus()
    start = sizes(page)["pane"]
    assert abs(press(page, "ArrowLeft")["pane"] - (start + 16)) < 1
    assert abs(press(page, "ArrowRight")["pane"] - start) < 1
    assert abs(press(page, "Shift+ArrowLeft")["pane"] - (start + 64)) < 1
    assert abs(press(page, "Shift+ArrowRight")["pane"] - start) < 1
    assert abs(press(page, "ArrowRight")["pane"] - (start - 16)) < 1
    least = press(page, "Home")
    assert abs(least["pane"] - 240) < 1, least
    assert least["now"] == least["min"]
    assert abs(press(page, "ArrowRight")["pane"] - 240) < 1  # it stops at the minimum
    most = press(page, "End")
    assert most["now"] == most["max"], most
    within_limits(most)
    assert abs(most["text"] - 40 * most["ch"]) < 2, most  # the text's 40ch came first
    assert abs(press(page, "ArrowLeft")["pane"] - most["pane"]) < 1  # and at the maximum
    settle(page)  # the page glides back to the sentence after the text got its new width
    scrolled = page.evaluate("() => scrollY")
    for key in ("ArrowUp", "ArrowDown", "ArrowUp"):
        assert abs(press(page, key)["pane"] - most["pane"]) < 1
    settle(page)
    assert page.evaluate("() => scrollY") == scrolled
    expect(page.locator("#back-to-reading")).to_be_hidden()
    assert highlighted(page) == sentence
    expect(page.locator(HANDLE)).to_be_focused()
    assert not live.outside


def test_enter_folds_the_pane_and_brings_it_back_at_its_width(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    at_width(page, 1440)
    handle = page.locator(HANDLE)
    handle.focus()
    wider = press(page, "Shift+ArrowLeft")
    folded = press(page, "Enter")
    assert minimised(page)
    expect(handle).to_be_focused()
    expect(handle).to_be_visible()  # beside the bar, where Enter brings the pane back
    expect(handle).to_have_attribute("aria-valuetext", "Minimised")
    assert folded["pane"] <= 56, folded
    back = press(page, "Enter")
    assert not minimised(page)
    expect(handle).to_be_focused()
    expect(handle).not_to_have_attribute("aria-valuetext", "Minimised")
    assert abs(back["pane"] - wider["pane"]) < 1, (back, wider)
    # an arrow on the bar's handle brings the pane back and moves it
    press(page, "Enter")
    assert minimised(page)
    moved = press(page, "ArrowLeft")
    assert not minimised(page)
    assert abs(moved["pane"] - (wider["pane"] + 16)) < 1, moved
    # the bar's own button folds it too, and the handle follows
    page.locator("#figures .area-minimise").click()
    expect(handle).to_have_attribute("aria-valuetext", "Minimised")
    assert not live.outside


def handle_centre(page: Page) -> tuple[float, float]:
    box = page.locator(HANDLE).bounding_box()
    assert box is not None
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def drag(page: Page, by: float) -> dict[str, Any]:
    drag_by(page, *handle_centre(page), by, 40)
    frames(page)
    return sizes(page)


def test_a_drag_moves_the_handle_within_its_limits_and_selects_no_text(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    at_width(page, 1440)
    start = sizes(page)
    wider = drag(page, -100)
    assert abs(wider["pane"] - (start["pane"] + 100)) < 2, (start, wider)
    assert page.evaluate("() => getSelection().toString()") == ""
    narrower = drag(page, 60)
    assert abs(narrower["pane"] - (wider["pane"] - 60)) < 2, (wider, narrower)
    least = drag(page, 900)  # across the pane, past the window's edge
    assert abs(least["pane"] - 240) < 1, least
    most = drag(page, -1200)  # far across the text
    assert most["now"] == most["max"], most
    within_limits(most)
    assert page.evaluate("() => getSelection().toString()") == ""
    assert not minimised(page)
    assert not live.outside


def test_a_double_click_returns_the_default_width(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    at_width(page, 1440)
    drag(page, -120)
    assert abs(sizes(page)["pane"] - 480) < 2
    x, y = handle_centre(page)
    page.mouse.dblclick(x, y)
    frames(page)
    found = sizes(page)
    assert abs(found["pane"] - 360) < 1, found
    assert not minimised(page)
    assert page.evaluate("() => getSelection().toString()") == ""
    assert not live.outside


def test_a_window_resize_keeps_the_limits_and_the_panes_share(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    at_width(page, 1800, panel_open=True)
    page.locator(HANDLE).focus()
    moved = press(page, "ArrowLeft")
    share = moved["pane"] / moved["window"]
    # a narrower window: the share is kept where the limits allow it
    at_width(page, 1700, panel_open=True)
    found = sizes(page)
    assert abs(found["pane"] - share * 1700) < 1.5, (share, found)
    within_limits(found)
    # at its widest, then in other windows: the share is kept, held between the limits
    page.locator(HANDLE).focus()
    widest = press(page, "End")
    share = widest["pane"] / widest["window"]
    at_limit = set()
    for width, panel_open in (
        (1280, False),
        (1150, False),
        (1440, False),
        (1800, True),
        (1700, True),
    ):
        at_width(page, width, panel_open)
        found = sizes(page)
        within_limits(found)
        if abs(found["pane"] - share * width) > 1.5:
            assert found["now"] in (found["min"], found["max"]), (width, found)
            at_limit.add(width)
    assert 1150 in at_limit  # where the text's 40ch bites
    assert abs(found["pane"] - widest["pane"]) < 1.5  # back in its window, back where it was
    assert not live.outside


def test_the_handle_waits_for_the_script(signed_in: Page, live: Live, tmp_path: Path) -> None:
    """Drawn disabled until player.js wires it (#350): no focus, no values to lie with."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    held: list[Route] = []
    page.route("**/static/player.js", lambda route: held.append(route))
    page.reload(wait_until="commit")
    page.wait_for_function("() => document.getElementById('figures-handle') !== null")
    page.wait_for_function("() => document.readyState !== 'loading'")
    drawn = page.evaluate(
        """() => { const h = document.getElementById('figures-handle');
            return [h.getAttribute('aria-disabled'), h.tabIndex, h.hasAttribute('tabindex')]; }"""
    )
    assert drawn == ["true", -1, False]
    assert held, "player.js was not requested"
    held[0].continue_()
    page.wait_for_function(
        """() => { const h = document.getElementById('figures-handle');
            return !h.hasAttribute('aria-disabled') && h.tabIndex === 0
                && h.hasAttribute('aria-valuenow'); }"""
    )
    page.unroute("**/static/player.js")
    assert not live.outside
