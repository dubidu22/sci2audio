"""The figures pane kept as the listener left it (#2317, spec #2294 decisions 19, 22 and 23).

Minimising, restoring or resizing the pane, by its buttons or its handle, by pointer or
keyboard, is kept in a cookie for every document and the next start. The page opens in
that state with no visible jump. A kept choice wins over the narrow window's start state;
a document with nothing for the pane still opens minimised; no start state is ever kept.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from playwright.sync_api import Page, Route, expect
from test_figures_pane import PLAIN, TWO_CHAPTERS, frames, minimised, open_book
from test_figures_resize import HANDLE, sizes, within_limits
from test_player import listen_to
from test_player_figures import figure_pdf

from conftest import Live, at_rest, check_axe
from sci2audio.web.i18n import FIGURES_PANE_COOKIE

LAYOUT = "/api/v1/player/layout"


def kept(page: Page) -> str | None:
    """The cookie's value, after checking it is the page's own and out of its scripts' reach."""
    for cookie in page.context.cookies():
        if cookie["name"] == FIGURES_PANE_COOKIE:
            assert cookie["httpOnly"] is True
            assert cookie["sameSite"] == "Strict"
            return cookie["value"]
    return None


def keep(page: Page, live: Live, value: str) -> None:
    """The cookie as the route sets it (#2317)."""
    page.context.add_cookies(
        [
            {
                "name": FIGURES_PANE_COOKIE,
                "value": value,
                "url": live.url,
                "httpOnly": True,
                "sameSite": "Strict",
            }
        ]
    )


def watch_puts(page: Page) -> list[str]:
    """Every layout the page asks to keep from now on, as its request body."""
    sent: list[str] = []
    page.on(
        "request",
        lambda request: (
            sent.append(request.post_data or "") if request.url.endswith(LAYOUT) else None
        ),
    )
    return sent


def open_another(page: Page, live: Live, tmp_path: Path, name: str, data: bytes) -> str:
    """Open a second document's Listen page from the library; its address."""
    page.goto(live.url + "/")
    at_rest(page)
    listen_to(page, live, tmp_path / name, data)
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    return page.url


def reload(page: Page) -> None:
    page.reload()
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    frames(page)


def is_layout(response: Any) -> bool:
    return bool(response.url.endswith(LAYOUT))


def test_a_minimised_pane_is_found_minimised_on_another_document_and_after_a_reload(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    first = page.url
    assert kept(page) is None  # opening the page keeps nothing
    minimise = page.locator("#figures .area-minimise")
    with page.expect_response(is_layout) as answer:
        minimise.click()
    assert answer.value.status == 200
    assert kept(page) == "minimised"
    open_another(page, live, tmp_path, "chart.pdf", figure_pdf())
    assert minimised(page)
    # the PDF's figure shows in the text, as with the pane minimised by hand (#2300)
    expect(page.locator("#text img.figure")).to_be_visible()
    reload(page)
    assert minimised(page)
    with page.expect_response(is_layout):
        page.locator("#figures .area-restore").click()
    assert kept(page) == "shown"
    page.goto(first)
    at_rest(page)
    frames(page)
    assert not minimised(page)
    assert not live.outside


def test_a_dragged_width_is_found_again_after_a_reload(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    page.set_viewport_size({"width": 1440, "height": 900})
    frames(page)
    before = sizes(page)
    box = page.locator(HANDLE).bounding_box()
    assert box is not None
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    sent = watch_puts(page)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x - 60, y, steps=4)
    page.mouse.move(x - 100, y, steps=4)
    frames(page)
    assert sent == []  # nothing is sent while the handle moves
    with page.expect_response(is_layout):
        page.mouse.up()
    dragged = sizes(page)
    assert dragged["pane"] > before["pane"] + 90, (before, dragged)
    share = round(dragged["pane"] / dragged["window"] * 100)
    assert kept(page) == f"shown:{share}"
    assert len(sent) == 1
    reload(page)
    again = sizes(page)
    # the cookie keeps a whole percent of the window: the same width, give or take half one
    assert abs(again["pane"] - dragged["pane"]) <= dragged["window"] / 200 + 1, (dragged, again)
    assert abs(again["pane"] - share / 100 * again["window"]) <= 1, again
    assert again["now"] == share
    within_limits(again)
    # a double-click returns the default width, which is kept as no width
    with page.expect_response(is_layout):
        page.locator(HANDLE).dblclick()
    assert kept(page) == "shown"
    reload(page)
    assert abs(sizes(page)["pane"] - 360) < 1  # the default from 1440 px
    assert not live.outside


def test_the_handles_keys_are_kept_once_they_rest(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    page.set_viewport_size({"width": 1440, "height": 900})
    frames(page)
    sent = watch_puts(page)
    page.locator(HANDLE).focus()
    with page.expect_response(is_layout):
        for _ in range(4):
            page.keyboard.press("ArrowLeft")
    assert len(sent) == 1  # one request once the keys rest, not one per press
    share = sizes(page)["now"]
    assert kept(page) == f"shown:{share}"
    # Enter folds the pane, and the fold keeps the width for when it comes back
    with page.expect_response(is_layout):
        page.keyboard.press("Enter")
    assert minimised(page)
    assert kept(page) == f"minimised:{share}"
    reload(page)
    assert minimised(page)
    page.locator("#figures .area-restore").click()
    frames(page)
    assert abs(sizes(page)["pane"] - share / 100 * sizes(page)["window"]) <= 1
    assert not live.outside


def held_back(route: Route) -> None:
    """player.js held back: the page as the stylesheet draws it before the script runs."""
    route.fulfill(status=200, content_type="text/javascript", body="")


def test_the_page_opens_in_its_kept_state_with_no_visible_jump(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """The class and the width the page is drawn with are those player.js keeps: what shows
    before the script runs is what shows after it."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    listen = page.url
    for width, value in ((1440, "shown:30"), (1280, "shown:26"), (1700, "shown:20")):
        page.set_viewport_size({"width": width, "height": 900})
        keep(page, live, value)
        page.route(re.compile(r".*/static/player\.js$"), held_back)
        page.goto(listen)
        at_rest(page)
        frames(page)
        drawn = sizes(page)
        assert not minimised(page)
        page.unroute(re.compile(r".*/static/player\.js$"))
        reload(page)
        run = sizes(page)
        assert abs(drawn["pane"] - run["pane"]) <= 1, (width, drawn, run)
        share = int(value.split(":")[1])
        assert abs(run["pane"] - share / 100 * run["window"]) <= 1, (width, run)
    # minimised, the bar is drawn before the script runs
    keep(page, live, "minimised:30")
    page.route(re.compile(r".*/static/player\.js$"), held_back)
    page.goto(listen)
    at_rest(page)
    assert minimised(page)
    assert page.locator("#figures").bounding_box()["width"] <= 56  # type: ignore[index]
    page.unroute(re.compile(r".*/static/player\.js$"))
    assert not live.outside


def test_a_kept_choice_wins_over_the_narrow_start_and_no_start_state_is_kept(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 23: under 1100 px the pane starts minimised and follows the window,
    unless a choice was kept; a document with nothing for the pane opens minimised
    whatever was kept. Neither start state writes the cookie."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    listen = page.url
    sent = watch_puts(page)
    page.set_viewport_size({"width": 1050, "height": 900})
    reload(page)
    assert minimised(page)  # the narrow start, no choice kept
    page.set_viewport_size({"width": 1200, "height": 900})
    frames(page)
    frames(page)
    assert not minimised(page)  # it follows the window until a choice
    assert sent == []
    assert kept(page) is None
    keep(page, live, "shown")
    page.set_viewport_size({"width": 1050, "height": 900})
    reload(page)
    assert not minimised(page)  # the kept choice wins
    found = sizes(page)
    assert not found["sideways"], found
    page.set_viewport_size({"width": 1200, "height": 900})
    frames(page)
    page.set_viewport_size({"width": 1050, "height": 900})
    frames(page)
    frames(page)
    assert not minimised(page)
    keep(page, live, "minimised")
    page.set_viewport_size({"width": 1440, "height": 900})
    reload(page)
    assert minimised(page)
    # nothing for the pane: minimised, whatever was kept, and the width waits for it
    keep(page, live, "shown:30")
    open_another(page, live, tmp_path, "plain.md", PLAIN)
    assert minimised(page)
    assert sent == []
    assert kept(page) == "shown:30"
    page.locator("#figures .area-restore").click()
    frames(page)
    assert abs(sizes(page)["pane"] - 0.3 * sizes(page)["window"]) <= 1
    page.goto(listen)
    at_rest(page)
    assert not minimised(page)
    assert not live.outside


def test_a_kept_width_stays_within_its_limits_and_passes_axe(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 19: the widest share kept, 60%, is held between the pane's minimum, 60%
    of the window and the text's 40ch, at 1024, 1280 and 1700 px, in light, dark and German."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    keep(page, live, "shown:60")
    for language in ("en", "de"):
        if language == "de":
            page.set_extra_http_headers({"Accept-Language": "de"})
        for width in (1024, 1280, 1700):
            page.set_viewport_size({"width": width, "height": 900})
            reload(page)
            assert not minimised(page)
            within_limits(sizes(page))
            check_axe(page, f"listen with a kept width, {language}, {width} px")
    keep(page, live, "minimised:60")
    reload(page)
    assert minimised(page)
    check_axe(page, "listen with the pane kept minimised, de, 1700 px")
    page.set_extra_http_headers({})
    assert not live.outside
