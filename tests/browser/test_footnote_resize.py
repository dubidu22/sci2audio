"""The footnote strip's handle (#2312, spec #2294 decision 19).

Between the text and the footnote strip a handle makes the strip taller or shorter: dragged
by the pointer, or focused and moved by the Up and Down keys. Enter folds the strip away and
brings it back, a double-click returns it to its default height of 20% of the window. The
strip stays between its head with two lines of note text and 40% of the window, and the
text above it keeps at least 200 px; the handle stops at whichever comes first. The height
is held as the strip's share of the window, which #2318 keeps for every document.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from playwright.sync_api import Page, Route, expect
from test_figures_pane import frames, move_to
from test_follow_voice import settle
from test_footnote_strip import (
    layout_requests,
    notes_of,
    open_notes,
    strip_minimised,
    wait_shown,
    wait_strip_kept,
)
from test_player import highlighted

from conftest import Live, at_rest, check_axe, drag_by, tab_key

HANDLE = "#footnotes-handle"


def sizes(page: Page) -> dict[str, Any]:
    """The strip's height, the least it may take (its head and two lines of note text), the
    text's room above it, the window, the handle's values."""
    found: dict[str, Any] = page.evaluate(
        """() => {
            const strip = document.getElementById('footnotes');
            const box = strip.getBoundingClientRect();
            const dock = document.getElementById('dock');
            const pinned = getComputedStyle(dock).position === 'fixed';
            const head = strip.querySelector('.area-head');
            const list = document.getElementById('footnotes-list');
            const item = list.querySelector('li.strip-item');
            const shown = !item.hidden;
            item.hidden = false;
            const line = parseFloat(getComputedStyle(item).lineHeight);
            item.hidden = !shown;
            const style = getComputedStyle(list);
            const handle = document.getElementById('footnotes-handle');
            const value = (name) => handle.hasAttribute(name)
                ? Number(handle.getAttribute(name)) : null;
            return {
                strip: box.height, top: box.top, line,
                head: head.getBoundingClientRect().height,
                lines: list.clientHeight - parseFloat(style.paddingTop)
                    - parseFloat(style.paddingBottom),
                window: document.documentElement.clientHeight,
                dock: pinned ? dock.getBoundingClientRect().height : 0,
                docktop: pinned ? dock.getBoundingClientRect().top : innerHeight,
                pinned: getComputedStyle(strip).position === 'sticky',
                now: value('aria-valuenow'), min: value('aria-valuemin'),
                max: value('aria-valuemax'),
            };
        }"""
    )
    return found


def at_size(page: Page, width: int, height: int) -> None:
    page.set_viewport_size({"width": width, "height": height})
    frames(page)
    frames(page)


def press(page: Page, key: str) -> dict[str, Any]:
    page.keyboard.press(key)
    frames(page)
    return sizes(page)


def within_limits(found: dict[str, Any]) -> None:
    # at least its head and two lines of note text
    assert found["lines"] >= 2 * found["line"] - 1, found
    # at most 40% of the window, and the text above keeps 200 px, unless the minimum
    # leaves it less
    if found["now"] > found["min"]:
        assert found["strip"] <= 0.4 * found["window"] + 1, found
        assert found["window"] - found["dock"] - found["strip"] >= 200 - 1, found
    assert found["min"] <= found["now"] <= found["max"], found


def at_a_note(page: Page) -> None:
    """The voice at the first note: the strip shows note text, not its quiet line."""
    (a, *_rest) = notes_of(page)
    move_to(page, a["show"][0] + 0.001)
    wait_shown(page, [a["block"]])


def low_window(page: Page, width: int) -> int:
    """A window `width` px wide and low enough that the text's 200 px come before 40% of it,
    with room above the strip's minimum: the dock still pinned where it can be, else so low
    that the dock follows the text and the 200 px count from the window's foot."""
    at_size(page, width, 900)
    dock = sizes(page)["dock"]
    assert dock > 0
    height = int((dock + 190) / 0.6)  # 40% then lies 10 px past the 200 px at least
    return height if height >= 4 * dock else 320


def least(found: dict[str, Any]) -> bool:
    """The strip shows its head and two lines of note text, and not a third."""
    return 2 * found["line"] - 1 <= found["lines"] < 3 * found["line"]


def test_the_handle_is_a_named_horizontal_separator_that_says_the_strips_share(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_notes(page, live, tmp_path)
    handle = page.get_by_role("separator", name="Resize the footnote strip")
    expect(handle).to_be_visible()
    expect(handle).to_have_attribute("aria-orientation", "horizontal")
    expect(handle).to_have_attribute("aria-controls", "footnotes")
    expect(handle).to_have_attribute("tabindex", "0")
    expect(handle).not_to_have_attribute("aria-disabled", "true")
    found = sizes(page)
    assert found["now"] == round(found["strip"] / found["window"] * 100), found
    # 40% of the window comes before the text's 200 px here
    assert found["max"] == 40, found
    page.locator(HANDLE).focus()
    smallest = press(page, "Home")
    assert found["min"] == round(smallest["strip"] / found["window"] * 100), (found, smallest)
    # on the strip's edge toward the text, as wide as the strip
    strip, edge = page.locator("#footnotes").bounding_box(), page.locator(HANDLE).bounding_box()
    assert strip is not None
    assert edge is not None
    assert edge["y"] < strip["y"] < edge["y"] + edge["height"], (strip, edge)
    assert abs(edge["width"] - strip["width"]) < 1, (strip, edge)
    # in Tab order between the text and the strip's head, whose first control is an arrow (#2314)
    page.locator("#footnotes-back").focus()
    page.keyboard.press(f"Shift+{tab_key(page)}")
    expect(handle).to_be_focused()
    page.keyboard.press(tab_key(page))
    expect(page.locator("#footnotes-back")).to_be_focused()
    assert not live.outside


def test_the_default_height_is_a_fifth_of_the_window(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_notes(page, live, tmp_path)
    for width, height in ((1024, 768), (1024, 900), (1440, 900), (1440, 1100)):
        at_size(page, width, height)
        found = sizes(page)
        assert abs(found["strip"] - 0.2 * height) < 1, (width, height, found)
        assert found["now"] == 20, found
        within_limits(found)
        assert found["pinned"], found
    assert not live.outside


def test_the_keys_move_the_handle_and_never_the_sentence(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Up and Down by 16 px, with Shift by 64 px, Home and End to the minimum and the
    maximum; Left and Right do nothing: neither the strip, nor the sentence, nor the page."""
    page = signed_in
    open_notes(page, live, tmp_path)
    at_a_note(page)
    sentence = highlighted(page)
    page.locator(HANDLE).focus()
    start = sizes(page)["strip"]
    assert abs(press(page, "ArrowUp")["strip"] - (start + 16)) < 1
    assert abs(press(page, "ArrowDown")["strip"] - start) < 1
    assert abs(press(page, "Shift+ArrowUp")["strip"] - (start + 64)) < 1
    assert abs(press(page, "Shift+ArrowDown")["strip"] - start) < 1
    assert abs(press(page, "ArrowDown")["strip"] - (start - 16)) < 1
    smallest = press(page, "Home")
    assert least(smallest), smallest
    assert smallest["now"] == smallest["min"], smallest
    assert abs(press(page, "ArrowDown")["strip"] - smallest["strip"]) < 1  # it stops there
    most = press(page, "End")
    assert most["now"] == most["max"] == 40, most
    assert abs(most["strip"] - 0.4 * most["window"]) < 1, most
    within_limits(most)
    assert most["pinned"], most
    assert abs(press(page, "ArrowUp")["strip"] - most["strip"]) < 1  # and at the maximum
    settle(page)  # the page glides back to the sentence after the strip got its new height
    scrolled = page.evaluate("() => scrollY")
    for key in ("ArrowLeft", "ArrowRight", "ArrowLeft", "Shift+ArrowRight"):
        assert abs(press(page, key)["strip"] - most["strip"]) < 1, key
    settle(page)
    assert page.evaluate("() => scrollY") == scrolled
    expect(page.locator("#back-to-reading")).to_be_hidden()
    assert highlighted(page) == sentence
    expect(page.locator(HANDLE)).to_be_focused()
    assert not live.outside


def test_the_text_above_keeps_200_px_in_a_low_window(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Where the text's 200 px come before 40% of the window, the handle stops there; the
    strip stays pinned, above the dock where the dock is pinned."""
    page = signed_in
    open_notes(page, live, tmp_path)
    at_a_note(page)
    for width in (1024, 1440):
        at_size(page, width, low_window(page, width))
        page.locator(HANDLE).focus()
        most = press(page, "End")
        assert most["strip"] < 0.4 * most["window"] - 1, most
        assert abs(most["window"] - most["dock"] - most["strip"] - 200) < 1, most
        assert most["now"] == most["max"], most
        assert most["pinned"], most
        assert most["top"] >= 200 - 1, most
        assert most["top"] + most["strip"] <= most["docktop"] + 1, most
        within_limits(most)
        assert abs(press(page, "ArrowUp")["strip"] - most["strip"]) < 1
        page.mouse.dblclick(*handle_centre(page))
    assert not live.outside


def test_enter_folds_the_strip_and_brings_it_back_at_its_height(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_notes(page, live, tmp_path)
    sent = layout_requests(page)
    handle = page.locator(HANDLE)
    handle.focus()
    taller = press(page, "Shift+ArrowUp")
    folded = press(page, "Enter")
    assert strip_minimised(page)
    expect(handle).to_be_focused()
    expect(handle).to_be_visible()  # beside the bar, where Enter brings the strip back
    expect(handle).to_have_attribute("aria-valuetext", "Minimised")
    assert folded["strip"] <= 48, folded
    back = press(page, "Enter")
    assert not strip_minimised(page)
    expect(handle).to_be_focused()
    expect(handle).not_to_have_attribute("aria-valuetext", "Minimised")
    assert abs(back["strip"] - taller["strip"]) < 1, (back, taller)
    # an arrow on the bar's handle brings the strip back and moves it
    press(page, "Enter")
    assert strip_minimised(page)
    moved = press(page, "ArrowUp")
    assert not strip_minimised(page)
    assert abs(moved["strip"] - (taller["strip"] + 16)) < 1, moved
    # the head's own button folds it too, and the handle follows
    page.locator("#footnotes .area-minimise").click()
    expect(handle).to_have_attribute("aria-valuetext", "Minimised")
    page.locator("#footnotes .area-restore").click()
    frames(page)
    assert abs(sizes(page)["strip"] - moved["strip"]) < 1
    # every change is kept for every document (#2318), the last one last
    wait_strip_kept(page, f"shown:{sizes(page)['now']}")
    assert {json.loads(body)["area"] for body in sent} == {"footnotes"}
    assert not live.outside


def handle_centre(page: Page) -> tuple[float, float]:
    box = page.locator(HANDLE).bounding_box()
    assert box is not None
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def drag(page: Page, by: float) -> dict[str, Any]:
    drag_by(page, *handle_centre(page), 40, by)
    frames(page)
    return sizes(page)


def test_a_drag_moves_the_handle_within_its_limits_and_selects_no_text(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_notes(page, live, tmp_path)
    at_a_note(page)
    for width in (1024, 1440):
        at_size(page, width, 900)
        start = sizes(page)
        taller = drag(page, -100)
        assert abs(taller["strip"] - (start["strip"] + 100)) < 2, (start, taller)
        assert page.evaluate("() => getSelection().toString()") == ""
        shorter = drag(page, 60)
        assert abs(shorter["strip"] - (taller["strip"] - 60)) < 2, (taller, shorter)
        smallest = drag(page, 900)  # down past the window's foot
        assert least(smallest), smallest
        assert smallest["now"] == smallest["min"], smallest
        most = drag(page, -1200)  # up past the window's top
        assert most["now"] == most["max"], most
        within_limits(most)
        assert page.evaluate("() => getSelection().toString()") == ""
        assert not strip_minimised(page)
        expect(page.locator(HANDLE)).to_be_focused()
        page.mouse.dblclick(*handle_centre(page))
        frames(page)
    assert not live.outside


def test_a_double_click_returns_the_default_height(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_notes(page, live, tmp_path)
    drag(page, -120)
    assert abs(sizes(page)["strip"] - (0.2 * 900 + 120)) < 2
    page.mouse.dblclick(*handle_centre(page))
    frames(page)
    found = sizes(page)
    assert abs(found["strip"] - 0.2 * 900) < 1, found
    assert not strip_minimised(page)
    assert page.evaluate("() => getSelection().toString()") == ""
    # and from the bar, it brings the strip back at that height
    page.locator(HANDLE).focus()
    press(page, "Shift+ArrowUp")
    page.locator("#footnotes .area-minimise").click()
    page.mouse.dblclick(*handle_centre(page))
    frames(page)
    assert not strip_minimised(page)
    assert abs(sizes(page)["strip"] - 0.2 * 900) < 1
    assert not live.outside


def test_the_height_lasts_for_the_page_and_a_window_resize_keeps_the_limits(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_notes(page, live, tmp_path)
    notes = notes_of(page)
    low = low_window(page, 1024)
    at_size(page, 1440, 900)
    page.locator(HANDLE).focus()
    moved = press(page, "Shift+ArrowUp")
    share = moved["strip"] / moved["window"]
    # the voice moves on, Focus listening comes and goes: the height stays
    move_to(page, notes[1]["show"][0] + 0.001)
    wait_shown(page, [notes[1]["block"], notes[2]["block"]])
    page.locator("#focus-on").click()
    expect(page.locator("#footnotes")).to_be_hidden()
    page.locator("#focus-off").click()
    expect(page.locator("#footnotes")).to_be_visible()
    frames(page)
    assert abs(sizes(page)["strip"] - moved["strip"]) < 1
    # a taller window: the share is kept where the limits allow it
    at_size(page, 1440, 1000)
    found = sizes(page)
    assert abs(found["strip"] - share * 1000) < 1.5, (share, found)
    within_limits(found)
    # at its tallest, then in other windows: the share is kept, held between the limits
    page.locator(HANDLE).focus()
    tallest = press(page, "End")
    share = tallest["strip"] / tallest["window"]
    at_limit = set()
    for width, height in ((1024, 768), (1024, low), (1440, 900), (1440, 1000)):
        at_size(page, width, height)
        found = sizes(page)
        within_limits(found)
        assert found["pinned"], (width, height, found)
        if abs(found["strip"] - share * height) > 1.5:
            assert found["now"] in (found["min"], found["max"]), (width, height, found)
            at_limit.add(height)
    assert low in at_limit  # where the text's 200 px bite
    assert abs(found["strip"] - tallest["strip"]) < 1.5  # back in its window, back where it was
    assert not live.outside


def test_the_handle_waits_for_the_script(signed_in: Page, live: Live, tmp_path: Path) -> None:
    """Drawn disabled until player.js wires it (#350): no focus, no values to lie with."""
    page = signed_in
    open_notes(page, live, tmp_path)
    held: list[Route] = []
    page.route("**/static/player.js", lambda route: held.append(route))
    page.reload(wait_until="commit")
    page.wait_for_function("() => document.getElementById('footnotes-handle') !== null")
    page.wait_for_function("() => document.readyState !== 'loading'")
    drawn = page.evaluate(
        """() => { const h = document.getElementById('footnotes-handle');
            return [h.getAttribute('aria-disabled'), h.tabIndex, h.hasAttribute('tabindex')]; }"""
    )
    assert drawn == ["true", -1, False]
    assert held, "player.js was not requested"
    held[0].continue_()
    page.wait_for_function(
        """() => { const h = document.getElementById('footnotes-handle');
            return !h.hasAttribute('aria-disabled') && h.tabIndex === 0
                && h.hasAttribute('aria-valuenow'); }"""
    )
    page.unroute("**/static/player.js")
    assert not live.outside


def test_axe_passes_with_the_handle_in_light_dark_and_german(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """At 1024 and 1440 px, with the handle focused, the strip shown and minimised."""
    page = signed_in
    open_notes(page, live, tmp_path)
    at_a_note(page)
    for language in ("en", "de"):
        if language == "de":
            page.set_extra_http_headers({"Accept-Language": "de"})
            page.reload()
            at_rest(page)
            at_a_note(page)
            expect(
                page.get_by_role("separator", name="Höhe des Fußnotenstreifens ändern")
            ).to_be_visible()
        for width in (1024, 1440):
            at_size(page, width, 800)
            page.locator(HANDLE).focus()
            for folded in (False, True):
                if strip_minimised(page) != folded:
                    page.keyboard.press("Enter")
                frames(page)
                assert strip_minimised(page) is folded
                assert not page.evaluate("() => document.documentElement.scrollWidth > innerWidth")
                state = "minimised" if folded else "shown"
                check_axe(page, f"listen, the strip's handle, {state}, {language}, {width} px")
            page.keyboard.press("Enter")
    page.set_extra_http_headers({})
    assert not live.outside
