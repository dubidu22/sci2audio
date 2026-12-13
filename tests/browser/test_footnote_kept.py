"""The footnote strip kept as the listener left it (#2318, spec #2294 decisions 16, 19, 22 and
23).

Minimising, restoring or resizing the strip, by its buttons or its handle, by pointer or
keyboard, is kept in a cookie of its own for every document and the next start. The page
opens in that state with no visible jump. A document with no footnote still opens with the
strip minimised, and that start state is never kept. The figures pane's kept choice and
the strip's never move each other.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from playwright.sync_api import Page, Route, expect
from test_figures_pane import frames, minimised
from test_footnote_resize import HANDLE, drag, sizes, within_limits
from test_footnote_strip import PLAIN, open_notes, strip_minimised
from test_player import listen_to

from conftest import Live, at_rest, check_axe
from sci2audio.web.i18n import FIGURES_PANE_COOKIE, FOOTNOTE_STRIP_COOKIE

LAYOUT = "/api/v1/player/layout"
# a second document with notes, and one with a figure and a note, for the pane beside it
OTHER = b"# Other\n\nA claim stands here.[^z] Then more.\n\n[^z]: Its note.\n"
BOTH = (
    b"# Both\n\nA sentence comes first.[^n]\n\n```\nprint(1)\n```\n\nThe end follows the code.\n"
    b"\n[^n]: The only note.\n"
)


def cookie(page: Page, name: str = FOOTNOTE_STRIP_COOKIE) -> str | None:
    """The cookie's value, after checking it is the page's own and out of its scripts' reach."""
    for found in page.context.cookies():
        if found["name"] == name:
            assert found["httpOnly"] is True
            assert found["sameSite"] == "Strict"
            return found["value"]
    return None


def keep(page: Page, live: Live, value: str, name: str = FOOTNOTE_STRIP_COOKIE) -> None:
    """The cookie as the route sets it."""
    page.context.add_cookies(
        [{"name": name, "value": value, "url": live.url, "httpOnly": True, "sameSite": "Strict"}]
    )


def watch_puts(page: Page) -> list[dict[str, Any]]:
    """Every layout the page asks to keep from now on, as its request body."""
    sent: list[dict[str, Any]] = []
    page.on(
        "request",
        lambda request: (
            sent.append(json.loads(request.post_data or "null"))
            if request.url.endswith(LAYOUT)
            else None
        ),
    )
    return sent


def is_layout(response: Any) -> bool:
    return bool(response.url.endswith(LAYOUT))


def reload(page: Page) -> None:
    page.reload()
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    frames(page)


def open_another(page: Page, live: Live, tmp_path: Path, name: str, data: bytes) -> str:
    """Open another document's Listen page from the library; its address."""
    page.goto(live.url + "/")
    at_rest(page)
    listen_to(page, live, tmp_path / name, data)
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    frames(page)
    return page.url


def test_a_minimised_strip_is_found_minimised_on_another_document_and_after_a_reload(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_notes(page, live, tmp_path)
    first = page.url
    assert cookie(page) is None  # opening the page keeps nothing
    with page.expect_response(is_layout) as answer:
        page.locator("#footnotes .area-minimise").click()
    assert answer.value.status == 200
    assert cookie(page) == "minimised"
    assert cookie(page, FIGURES_PANE_COOKIE) is None  # the pane's choice is not the strip's
    open_another(page, live, tmp_path, "other.md", OTHER)
    assert strip_minimised(page)
    # minimised, the note shows in the text as today (spec decision 15)
    expect(page.locator("#text .s", has_text="Its note.")).to_be_visible()
    reload(page)
    assert strip_minimised(page)
    with page.expect_response(is_layout):
        page.locator("#footnotes .area-restore").click()
    assert cookie(page) == "shown"
    page.goto(first)
    at_rest(page)
    frames(page)
    assert not strip_minimised(page)
    assert not live.outside


def test_a_dragged_height_is_found_again_after_a_reload(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_notes(page, live, tmp_path)
    before = sizes(page)
    sent = watch_puts(page)
    with page.expect_response(is_layout):
        dragged = drag(page, -80)
    assert dragged["strip"] > before["strip"] + 70, (before, dragged)
    assert len(sent) == 1  # once the drag ends, not on each move
    share = round(dragged["strip"] / dragged["window"] * 100)
    assert sent == [{"area": "footnotes", "state": "shown", "size": share}]
    assert cookie(page) == f"shown:{share}"
    open_another(page, live, tmp_path, "other.md", OTHER)
    elsewhere = sizes(page)
    assert abs(elsewhere["strip"] - share / 100 * elsewhere["window"]) <= 1, elsewhere
    reload(page)
    again = sizes(page)
    # the cookie keeps a whole percent of the window: the same height, give or take half one
    assert abs(again["strip"] - dragged["strip"]) <= dragged["window"] / 200 + 1, (dragged, again)
    assert abs(again["strip"] - share / 100 * again["window"]) <= 1, again
    assert again["now"] == share
    within_limits(again)
    # a double-click returns the default height, a fifth of the window, kept as no height
    with page.expect_response(is_layout):
        page.locator(HANDLE).dblclick()
    assert cookie(page) == "shown"
    reload(page)
    assert abs(sizes(page)["strip"] - 0.2 * sizes(page)["window"]) <= 1
    assert not live.outside


def test_the_handles_keys_are_kept_once_they_rest_and_enter_keeps_the_fold(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_notes(page, live, tmp_path)
    sent = watch_puts(page)
    page.locator(HANDLE).focus()
    with page.expect_response(is_layout):
        for _ in range(4):
            page.keyboard.press("ArrowUp")
    assert len(sent) == 1  # one request once the keys rest, not one per press
    share = sizes(page)["now"]
    assert cookie(page) == f"shown:{share}"
    # Enter folds the strip, and the fold keeps the height for when it comes back
    with page.expect_response(is_layout):
        page.keyboard.press("Enter")
    assert strip_minimised(page)
    assert cookie(page) == f"minimised:{share}"
    reload(page)
    assert strip_minimised(page)
    with page.expect_response(is_layout):
        page.locator("#footnotes .area-restore").click()
    frames(page)
    found = sizes(page)
    assert abs(found["strip"] - share / 100 * found["window"]) <= 1, found
    assert cookie(page) == f"shown:{share}"
    assert not live.outside


def held_back(route: Route) -> None:
    """player.js held back: the page as the stylesheet draws it before the script runs."""
    route.fulfill(status=200, content_type="text/javascript", body="")


PLAYER = re.compile(r".*/static/player\.js$")


def strip_height(page: Page) -> float:
    found: float = page.evaluate(
        "() => document.getElementById('footnotes').getBoundingClientRect().height"
    )
    return found


def test_the_page_opens_in_its_kept_state_with_no_visible_jump(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """The class and the height the page is drawn with are those player.js keeps: what shows
    before the script runs is what shows after it, at 1024, 1280 and 1700 px wide."""
    page = signed_in
    open_notes(page, live, tmp_path)
    listen = page.url
    for width, value in ((1024, "shown:30"), (1280, "shown:25"), (1700, "shown:35")):
        page.set_viewport_size({"width": width, "height": 900})
        keep(page, live, value)
        page.route(PLAYER, held_back)
        page.goto(listen)
        at_rest(page)
        frames(page)
        drawn = strip_height(page)
        assert not strip_minimised(page)
        page.unroute(PLAYER)
        reload(page)
        run = sizes(page)
        assert abs(drawn - run["strip"]) <= 1, (width, drawn, run)
        share = int(value.split(":")[1])
        assert abs(run["strip"] - share / 100 * run["window"]) <= 1, (width, run)
    # minimised, the bar is drawn before the script runs
    keep(page, live, "minimised:30")
    page.route(PLAYER, held_back)
    page.goto(listen)
    at_rest(page)
    assert strip_minimised(page)
    assert strip_height(page) <= 48
    page.unroute(PLAYER)
    assert not live.outside


def test_a_document_without_notes_opens_minimised_whatever_is_kept_and_keeps_nothing(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decisions 16 and 23: the start state holds over a kept "shown", is never kept
    itself, and the kept height waits for the strip to be brought back."""
    page = signed_in
    sent = watch_puts(page)
    keep(page, live, "shown:30")
    open_notes(page, live, tmp_path, "plain.md", PLAIN)
    assert strip_minimised(page)
    reload(page)
    assert strip_minimised(page)
    assert sent == []
    assert cookie(page) == "shown:30"
    with page.expect_response(is_layout):
        page.locator("#footnotes .area-restore").click()
    frames(page)
    window = page.evaluate("() => document.documentElement.clientHeight")
    assert abs(strip_height(page) - 0.3 * window) <= 1, (strip_height(page), window)
    assert sent == [{"area": "footnotes", "state": "shown", "size": 30}]
    reload(page)
    assert strip_minimised(page)  # still the start state of a document with no note
    assert not live.outside


def test_the_pane_and_the_strip_keep_their_choices_apart(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_notes(page, live, tmp_path, "both.md", BOTH)
    assert not minimised(page)
    assert not strip_minimised(page)
    keep(page, live, "shown:30", FIGURES_PANE_COOKIE)
    reload(page)  # the page starts from the pane's kept width
    with page.expect_response(is_layout):
        page.locator("#footnotes .area-minimise").click()
    assert cookie(page) == "minimised"
    assert cookie(page, FIGURES_PANE_COOKIE) == "shown:30"
    with page.expect_response(is_layout):
        page.locator("#figures .area-minimise").click()
    assert cookie(page, FIGURES_PANE_COOKIE) == "minimised:30"
    assert cookie(page) == "minimised"
    with page.expect_response(is_layout):
        page.locator("#footnotes .area-restore").click()
    assert cookie(page) == "shown"
    assert cookie(page, FIGURES_PANE_COOKIE) == "minimised:30"
    reload(page)
    assert minimised(page)
    assert not strip_minimised(page)
    assert not live.outside


def test_a_kept_height_stays_within_its_limits_and_passes_axe(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 19: the tallest share kept, 40%, is held between two lines, 40% of the
    window and the text's 200 px, at 1024, 1280 and 1700 px, in light, dark and German."""
    page = signed_in
    open_notes(page, live, tmp_path)
    keep(page, live, "shown:40")
    for language in ("en", "de"):
        if language == "de":
            page.set_extra_http_headers({"Accept-Language": "de"})
        for width in (1024, 1280, 1700):
            page.set_viewport_size({"width": width, "height": 800})
            reload(page)
            assert not strip_minimised(page)
            within_limits(sizes(page))
            check_axe(page, f"listen with a kept strip height, {language}, {width} px")
    keep(page, live, "minimised:40")
    reload(page)
    assert strip_minimised(page)
    check_axe(page, "listen with the strip kept minimised, de, 1700 px")
    page.set_extra_http_headers({})
    assert not live.outside
