"""Items reached at one moment, and the size of the newest pictures in the figures pane
(#2463, spec #2294 decision 5 and user story 6).

Items whose show events share a moment (formulas skipped silently side by side) are one
newest group: in reading order from top to bottom, all large; earlier items stay smaller
below, newest first. The newest item's picture grows with the pane up to its own pixel
width, and a tall one never pushes its own name, Enlarge button or caption out of view.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from pdf_maker import Rect, Text, make_pdf
from playwright.sync_api import Page, Route, expect
from test_figures_pane import frames, move_to, shows, wait_shown
from test_player import listen_to

from conftest import Live, at_rest
from sci2audio.app import JobSettings, save_settings
from sci2audio.app.settings import SILENT_KINDS

NEWEST = re.compile(r"\bnewest\b")

# two formulas side by side, a sentence, then three: each run is reached at one moment when
# formulas are skipped silently
DERIVATION = (
    b"# One\n\nThe book starts here.\n\n$$\na = 1\n$$\n\n$$\nb = 2\n$$\n\n"
    b"The text goes on between them.\n\n$$\nc = 3\n$$\n\n$$\nd = 4\n$$\n\n$$\ne = 5\n$$\n\n"
    b"The book ends after the derivation.\n"
)


def open_silent(page: Page, live: Live, tmp_path: Path, name: str, data: bytes) -> None:
    save_settings(JobSettings(skipped_silently=SILENT_KINDS), live.config.config_file)
    page.set_viewport_size({"width": 1280, "height": 900})
    listen_to(page, live, tmp_path / name, data)
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()


def newest(page: Page) -> list[int]:
    """The blocks of the items drawn as the newest, top to bottom."""
    found: list[int] = page.evaluate(
        """() => [...document.querySelectorAll('#figures-list > li.newest:not([hidden])')]
            .map((item) => Number(item.dataset.block))"""
    )
    return found


def printed_sizes(page: Page) -> list[float]:
    found: list[float] = page.evaluate(
        """() => [...document.querySelectorAll('#figures-list > li:not([hidden]) .printed')]
            .map((text) => parseFloat(getComputedStyle(text).fontSize))"""
    )
    return found


def test_items_reached_at_one_moment_stand_in_reading_order_and_all_large(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_silent(page, live, tmp_path, "derivation.md", DERIVATION)
    events = shows(page)
    assert len(events) == 5
    times = [at for at, *_ in events]
    a, b, c, d, e = (block for _, _, block, _ in events)
    # the first two share a moment, the last three another
    assert times[0] == times[1] < times[2] == times[3] == times[4]
    move_to(page, times[0] + 0.2)
    wait_shown(page, [a, b])
    assert newest(page) == [a, b]
    move_to(page, times[2] + 0.2)
    wait_shown(page, [c, d, e, a, b])
    assert newest(page) == [c, d, e]
    sizes = printed_sizes(page)
    assert sizes[0] == sizes[1] == sizes[2] > sizes[3] == sizes[4]
    # seeking back and forth gives the same order
    move_to(page, 0)
    wait_shown(page, [])
    move_to(page, times[2] + 0.2)
    wait_shown(page, [c, d, e, a, b])
    move_to(page, times[0] + 0.2)
    wait_shown(page, [a, b])
    assert newest(page) == [a, b]
    move_to(page, times[2] + 0.2)
    wait_shown(page, [c, d, e, a, b])
    assert newest(page) == [c, d, e]
    assert not live.outside


# ---- the size of the newest picture -----------------------------------------------------


def small_figure_pdf() -> bytes:
    """A figure printed about 210 px wide, whose crop holds about 470 pixels across."""
    return make_pdf(
        [
            Text("Introduction", 72, 80, size=14),
            Text("Things happen and the chart below shows them.", 72, 100, size=11),
            Rect(100, 150, 250, 250),
            Text("Figure 1: A small chart.", 100, 270, size=9),
            Text("More text follows the figure here.", 72, 320, size=11),
        ]
    )


def tall_figure_pdf() -> bytes:
    """A figure as tall as its page, between two pages of text."""
    return make_pdf(
        [Text("The next page shows a tall chart.", 72, 80, size=11)],
        [
            Rect(150, 40, 350, 740),
            Text("Figure 1: A tall chart.", 150, 760, size=9),
        ],
        [Text("More text follows the tall chart here.", 72, 80, size=11)],
    )


def open_figure(page: Page, live: Live, tmp_path: Path, data: bytes, width: int = 1280) -> None:
    page.set_viewport_size({"width": width, "height": 900})
    listen_to(page, live, tmp_path / "chart.pdf", data)
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    events = shows(page)
    assert len(events) == 1
    move_to(page, events[0][0] + 0.2)
    wait_shown(page, [events[0][2]])
    page.wait_for_function(
        "() => document.querySelector('#figures-list > li.newest img.figure')?.naturalWidth > 0"
    )


def drawn(page: Page) -> dict[str, Any]:
    """The newest picture's printed, drawn and own widths, and the room its item gives it:
    `drawn` with its frame, as `room` counts it, `inner` the pixels inside the frame."""
    found: dict[str, Any] = page.evaluate(
        """() => {
            const picture = document.querySelector('#figures-list > li.newest img.figure');
            return { printed: Number(picture.getAttribute('width')),
                     drawn: picture.getBoundingClientRect().width,
                     inner: picture.clientWidth,
                     own: picture.naturalWidth,
                     room: picture.parentElement.clientWidth };
        }"""
    )
    return found


def resize_pane(page: Page, key: str) -> None:
    page.locator("#figures-handle").focus()
    page.keyboard.press(key)
    frames(page)
    frames(page)


def test_the_newest_picture_grows_with_the_pane_up_to_its_own_pixel_width(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_figure(page, live, tmp_path, small_figure_pdf(), width=1800)
    start = drawn(page)
    assert start["printed"] < start["room"] < start["own"]
    # at the default width the picture fills its item, larger than printed and still sharp
    assert abs(start["drawn"] - start["room"]) < 1
    resize_pane(page, "End")  # as wide as the pane goes
    widest = drawn(page)
    assert widest["room"] > widest["own"]
    assert abs(widest["inner"] - widest["own"]) <= 1  # never past its own pixels
    resize_pane(page, "Home")  # as narrow as the pane goes
    narrowest = drawn(page)
    assert narrowest["room"] < start["room"]
    assert abs(narrowest["drawn"] - narrowest["room"]) < 1
    assert not live.outside


def box_of_newest(page: Page) -> list[float]:
    found: list[float] = page.evaluate(
        """() => {
            const box = document.querySelector('#figures-list > li.newest img.figure')
                .getBoundingClientRect();
            return [box.width, box.height];
        }"""
    )
    return found


def test_the_newest_picture_has_its_size_before_it_arrives(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """A crop's own width and shape are known before its picture arrives, so the pane does
    not move under the listener when it does: in a wide pane, where the crop's own pixels
    set its width, and in a narrow one, where the pane does."""
    page = signed_in
    open_figure(page, live, tmp_path, small_figure_pdf(), width=1800)
    held: list[Route] = []

    def hold(route: Route) -> None:
        held.append(route)

    for key in ("End", "Home"):
        held.clear()
        page.route("**/figures/**", hold)
        # the load event waits for the text's own pictures, held too, in WebKit
        page.reload(wait_until="domcontentloaded")
        at_rest(page)
        expect(page.locator("#timeline")).to_be_enabled()
        resize_pane(page, key)
        move_to(page, shows(page)[0][0] + 0.2)
        page.wait_for_function("() => document.querySelector('#figures-list > li.newest')")
        frames(page)
        before = box_of_newest(page)
        page.unroute("**/figures/**")
        for route in held:
            route.continue_()
        page.wait_for_function(
            "() => document.querySelector('#figures-list > li.newest img.figure').naturalWidth > 0"
        )
        frames(page)
        after = box_of_newest(page)
        assert abs(before[0] - after[0]) <= 1, (before, after)
        assert abs(before[1] - after[1]) <= 1, (before, after)
    assert not live.outside


def in_view(page: Page) -> dict[str, Any]:
    """Whether the newest item's name, Enlarge button and caption are in view: inside the
    pane's list and above the player's bar, with the page scrolled so the pane stands at
    the top of the window, as it does while the text follows the voice."""
    found: dict[str, Any] = page.evaluate(
        """() => {
            window.scrollBy(0, document.getElementById('figures').getBoundingClientRect().top);
            const list = document.getElementById('figures-list');
            const item = list.querySelector('li.newest');
            const box = (element) => element.getBoundingClientRect();
            const view = box(list);
            const dock = parseFloat(getComputedStyle(document.documentElement)
                .getPropertyValue('--dock-h')) || 0;
            const bottom = Math.min(view.bottom, window.innerHeight - dock);
            const inside = (element) => box(element).top >= view.top - 0.5
                && box(element).bottom <= bottom + 0.5;
            return { top: list.scrollTop, pane: box(document.getElementById('figures')).top,
                     name: inside(item.querySelector('.pane-play > span')),
                     enlarge: inside(item.querySelector('.pane-enlarge')),
                     caption: inside(item.querySelector('.pane-caption')),
                     picture: box(item.querySelector('img.figure')).height };
        }"""
    )
    return found


def test_a_tall_newest_picture_leaves_its_name_buttons_and_caption_in_view(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_figure(page, live, tmp_path, tall_figure_pdf())
    expect(page.locator("#figures-list > li.newest .pane-caption")).to_have_text(
        "Figure 1: A tall chart."
    )
    for key in ("Home", "End"):  # the narrowest pane and the widest
        resize_pane(page, key)
        found = in_view(page)
        assert found["top"] == 0
        assert abs(found["pane"]) < 1
        assert found["name"], found
        assert found["enlarge"], found
        assert found["caption"], found
        assert found["picture"] > 300  # still a picture to look at
    assert not live.outside
