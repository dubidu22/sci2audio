"""When the figures pane asks for its pictures (#2461, spec #2294 decisions 5 and 9).

A jump in a paper with many figures shows every item reached at once. Their pictures, all
asked for at once from the server the audio comes from, held the voice back for seconds
(25 s for a long paper). Now a picture is asked for only once its item is in or near the
pane's view, and not while the audio still waits for its file or its seek; the next item or
two are asked for shortly before their time, so a picture is there when its item shows.
The checks count requests, never seconds.
"""

from __future__ import annotations

import re
from pathlib import Path

from pdf_maker import Rect, Text, make_pdf
from playwright.sync_api import Page, Request, Route, expect
from test_figures_pane import WIDE, move_to, shows, wait_shown
from test_player import listen_to, wait_for_seek

from conftest import Live, at_rest

FIGURES = 14


def many_figures_pdf(count: int = FIGURES) -> bytes:
    """`count` pages, each with a sentence, a chart and its caption."""
    return make_pdf(
        *[
            [
                Text(f"Page {n} shows a chart.", 72, 80, size=11),
                Rect(100, 150, 400, 350),
                Text(f"Figure {n}: Chart {n}.", 100, 370, size=9),
            ]
            for n in range(1, count + 1)
        ]
    )


def figure_block(request: Request) -> int | None:
    found = re.search(r"/figures/(\d+)/\d+$", request.url)
    return int(found[1]) if found else None


def open_many(page: Page, live: Live, tmp_path: Path) -> list[int]:
    """Opens the paper's Listen page with the pane beside the text; returns the blocks whose
    pictures the page asks for, in the order asked."""
    page.set_viewport_size(WIDE)
    listen_to(page, live, tmp_path / "charts.pdf", many_figures_pdf())
    at_rest(page)
    asked: list[int] = []

    def seen(request: Request) -> None:
        block = figure_block(request)
        if block is not None:
            asked.append(block)

    page.on("request", seen)
    return asked


def near_view(page: Page) -> list[int]:
    """The blocks of the shown items whose pictures stand in the pane's view or within half
    its height above or below it."""
    found: list[int] = page.evaluate(
        """() => {
            const list = document.getElementById('figures-list');
            const box = list.getBoundingClientRect();
            const margin = box.height / 2;
            return [...list.querySelectorAll('.pane-item:not([hidden]) img.figure')]
                .filter((image) => {
                    const at = image.getBoundingClientRect();
                    return at.bottom >= box.top - margin && at.top <= box.bottom + margin;
                })
                .map((image) => Number(image.closest('.pane-item').dataset.block));
        }"""
    )
    return found


def frames(page: Page, count: int = 4) -> None:
    page.evaluate(
        """(count) => new Promise((done) => {
            const next = (left) => left ? requestAnimationFrame(() => next(left - 1)) : done();
            next(count);
        })""",
        count,
    )


def test_a_page_drawn_asks_for_no_picture_of_the_pane(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Every item is drawn hidden with its picture's address held back: the page asks for
    none until the voice reaches an item."""
    page = signed_in
    asked = open_many(page, live, tmp_path)
    page.reload()
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    frames(page)
    assert asked == []
    images = page.locator("#figures-list img.figure")
    expect(images).to_have_count(FIGURES)
    assert all(
        src is None for src in images.evaluate_all("(i) => i.map((e) => e.getAttribute('src'))")
    )
    assert not live.outside


def test_after_a_jump_only_the_pictures_near_the_view_are_asked_for_after_the_audio(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """A jump to the end shows every item at once: while the audio's file is still on its
    way no picture is asked for, and then only those in or near the pane's view."""
    page = signed_in
    asked = open_many(page, live, tmp_path)
    held: list[Route] = []
    page.route("**/audiobook/**", lambda route: held.append(route))
    # Opened again, not reloaded: Firefox's new page shares the audio the page it replaces
    # still holds, and asks for none. The load event waits for the audio's data in WebKit.
    address = page.url
    page.goto("about:blank")
    page.goto(address, wait_until="domcontentloaded")
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    page.wait_for_function("() => document.getElementById('audio').getAttribute('src')")
    events = shows(page)
    assert len(events) == FIGURES
    move_to(page, events[-1][0] + 0.2)
    wait_shown(page, [event[2] for event in reversed(events)])
    frames(page)
    assert asked == []  # the audio first
    assert held
    page.unroute("**/audiobook/**")
    for route in held:
        route.continue_()
    near = near_view(page)
    assert 0 < len(near) < FIGURES
    page.wait_for_function(
        """(blocks) => blocks.every((block) => {
            const image = document.querySelector(
                `#figures-list .pane-item[data-block="${block}"] img.figure`);
            return image.complete && image.naturalWidth > 0;
        })""",
        arg=near,
    )
    frames(page)
    assert sorted(asked) == sorted(near)  # each once, and none far from the view
    # scrolled to, the next ones are asked for
    page.locator("#figures-list").evaluate("(list) => { list.scrollTop = list.scrollHeight; }")
    last = events[0][2]
    page.wait_for_function(
        """(block) => { const image = document.querySelector(
            `#figures-list .pane-item[data-block="${block}"] img.figure`);
            return image.complete && image.naturalWidth > 0; }""",
        arg=last,
    )
    assert asked.count(last) == 1
    assert not live.outside


def test_the_next_items_pictures_are_there_when_they_show(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """While the voice plays towards an item, its picture is asked for a little before its
    time, so it shows with its item; an item further on is not asked for yet."""
    page = signed_in
    asked = open_many(page, live, tmp_path)
    events = shows(page)
    target = events[3]
    later = [event[2] for event in events[6:]]
    # record, as the item shows, whether its picture was there already
    page.evaluate(
        """(block) => {
            const item = document.querySelector(`#figures-list .pane-item[data-block="${block}"]`);
            window.shownLoaded = null;
            new MutationObserver((_, watcher) => {
                if (item.hidden) return;
                const image = item.querySelector('img.figure');
                window.shownLoaded = Boolean(image.complete && image.naturalWidth > 0);
                watcher.disconnect();
            }).observe(item, { attributes: true, attributeFilter: ['hidden'] });
        }""",
        target[2],
    )
    move_to(page, max(target[0] - 3, 0))
    page.locator("#play").click()
    page.wait_for_function("() => window.shownLoaded !== null", timeout=30_000)
    assert page.evaluate("() => window.shownLoaded") is True
    assert not set(asked) & set(later)
    page.locator("#play").click()
    assert not live.outside


def test_with_the_pane_minimised_a_jump_asks_for_no_picture_of_it(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_many(page, live, tmp_path)
    page.locator("#figures .area-minimise").click()
    expect(page.locator("#figures")).to_have_class(re.compile(r"\bminimised\b"))
    events = shows(page)
    move_to(page, events[-1][0] + 0.2)
    wait_for_seek(page)
    frames(page)
    pane = page.locator("#figures-list img.figure").evaluate_all(
        "(images) => images.filter((i) => i.getAttribute('src')).length"
    )
    assert pane == 0
    assert not live.outside


def test_every_picture_has_its_size_before_it_arrives(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """The earlier items' pictures too: in WebKit one without its address stood only as high
    as its alt text, about 30 px, and grew to 112 px when it came, so the list moved under
    the listener with every picture (#2518)."""
    page = signed_in
    open_many(page, live, tmp_path)
    held: list[Route] = []
    page.route("**/figures/**", lambda route: held.append(route))
    events = shows(page)
    move_to(page, events[-1][0] + 0.2)
    wait_shown(page, [event[2] for event in reversed(events)])
    frames(page)
    boxes = """() => [...document.querySelectorAll(
            '#figures-list .pane-item:not([hidden]) img.figure')].map((image) => {
        const box = image.getBoundingClientRect();
        return [box.width, box.height, image.complete && image.naturalWidth > 0];
    })"""
    before = page.evaluate(boxes)
    assert held  # some are asked for, none has come
    page.unroute("**/figures/**")
    for route in held:
        route.continue_()
    page.wait_for_function(f"() => ({boxes})().filter((box) => box[2]).length >= {len(held)}")
    frames(page)
    after = page.evaluate(boxes)
    for (width, height, _), (now_width, now_height, came) in zip(before, after, strict=True):
        if came:
            assert abs(width - now_width) <= 1, (before, after)
            assert abs(height - now_height) <= 1, (before, after)
    assert not live.outside
