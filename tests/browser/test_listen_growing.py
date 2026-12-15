"""Listening while the audiobook is still being made (#724, LW-02), in the browser: "Start
listening" on the job card once the first chapter is playable, each new chapter added to the
open Listen page without a reload, the player waiting at the end of the last chapter and going
on by itself, the announcements, the keys, the listening position and axe-core.

The fake voice holds a sentence at a gate (`Hold`), so a chapter is playable while the job
still runs; every test opens the gate before it ends, so the server can stop.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from pdf_maker import Rect, Text, make_pdf
from playwright.sync_api import Page, Route, expect
from test_figures_pane import frames, minimised, move_to, shown, wait_shown
from test_web_listen_growing import three_chapters

from conftest import Hold, Live, at_rest, check_axe, open_side_panel, settled, tab_key

PDF = {"name": "paper.pdf", "mimeType": "application/pdf", "buffer": three_chapters()}
PER_CHARACTER = 600  # samples at 24 kHz: 25 ms a character, a sentence lasts about half a second
# chunks: each chapter's title, then its sentence. After 2 the second chapter's title waits
# (the first chapter is playable); after 4 the third chapter's title (two are)
FIRST_READY = 2
TWO_READY = 4


@contextmanager
def making(page: Page, live: Live, after: int, paper: dict[str, Any] = PDF) -> Iterator[Hold]:
    """Open the three-chapter `paper` and start its audiobook; the voice holds after `after`
    chunks until the block ends (or the test opens the gate)."""
    live.install_voice()
    live.voice.samples_per_character = PER_CHARACTER
    hold = Hold(after=after)
    live.voice.fail_on = hold
    try:
        page.set_input_files("#file", files=[paper])
        page.get_by_role("button", name="Open and analyse").click()
        page.wait_for_url(re.compile(r"/documents/[0-9a-f]{16}"))
        expect(page.locator("#summary")).to_be_visible()
        settled(page)
        at_rest(page)
        page.get_by_role("button", name="Make the audiobook").click()
        page.wait_for_url(re.compile(r"/jobs/[0-9a-f]{16}-audio-\d+"))
        assert hold.reached.wait(60)
        yield hold
    finally:
        hold.gate.set()


def open_listen(page: Page) -> None:
    expect(page.locator("#start-listening")).to_be_visible()
    page.get_by_role("link", name="Start listening").click()
    page.wait_for_url(re.compile(r"/documents/[0-9a-f]{16}/listen$"))
    at_rest(page)
    expect(page.locator("#play")).to_be_enabled()


def chapter_buttons(page: Page) -> list[str]:
    return [text.strip() for text in page.locator(".chapter-button .ot").all_inner_texts()]


def test_start_listening_appears_and_opens_the_first_chapter(signed_in: Page, live: Live) -> None:
    page = signed_in
    with making(page, live, FIRST_READY):
        expect(page.locator("#start-listening")).to_have_text("Start listening")
        open_listen(page)
        assert chapter_buttons(page) == ["Introduction"]
        later = page.locator("li.chapter-later")
        expect(later).to_have_count(2)
        expect(later.nth(0)).to_contain_text("Methods")
        expect(later.nth(0)).to_contain_text("being generated")
        expect(page.locator("#now")).to_contain_text("Introduction")
        page.locator("#play").click()
        expect(page.locator("#text .s.now")).to_have_count(1)
        assert page.evaluate("() => !document.getElementById('audio').paused")


def test_a_chapter_that_becomes_ready_appears_without_a_reload(signed_in: Page, live: Live) -> None:
    page = signed_in
    with making(page, live, FIRST_READY) as hold:
        open_listen(page)
        page.evaluate("() => { window.sameLoad = true; }")
        hold.gate.set()
        expect(page.locator(".chapter-button")).to_have_count(3, timeout=60_000)
        assert chapter_buttons(page) == ["Introduction", "Methods", "Results"]
        expect(page.locator("li.chapter-later")).to_have_count(0)
        expect(page.locator("#chapter-2")).to_contain_text("It worked well.")
        expect(page.locator("#growing-status")).to_have_text(
            re.compile(r"^Chapter 3 is ready\. Results$")
        )
        assert page.evaluate("() => window.sameLoad === true")
        # the timeline holds the whole book now
        data = page.evaluate("() => Number(document.getElementById('timeline').max)")
        assert data > 0
        open_side_panel(page)  # closed until P or its button (#2302)
        page.locator('.chapter-button[data-chapter="2"]').click()
        expect(page.locator("#now")).to_contain_text("Results")
        expect(page.locator("#chapter-2 .s.now")).to_have_count(1)


def test_the_player_waits_for_the_next_chapter_and_goes_on_by_itself(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    with making(page, live, FIRST_READY) as hold:
        open_listen(page)
        # the last sentence of the only chapter: it ends, and the next is not there yet
        page.locator("#chapter-0 .s", has_text="Things happen").click()
        waiting = page.locator("#waiting")
        expect(waiting).to_be_visible(timeout=20_000)
        expect(waiting).to_have_text(re.compile(r"^The next chapter is still being generated\."))
        assert page.evaluate("() => document.getElementById('audio').ended")
        hold.gate.set()
        expect(waiting).to_be_hidden(timeout=60_000)
        expect(page.locator("#now")).to_contain_text("Methods")
        expect(page.locator("#chapter-1 .s.now")).to_have_count(1, timeout=20_000)


def test_chapter_ready_is_announced_and_reachable_by_keyboard(signed_in: Page, live: Live) -> None:
    page = signed_in
    # the first chapter's sentence waits, so the card is drawn before any chapter is ready;
    # then each chunk takes a while, so the card stays while the keys reach its link
    with making(page, live, 1) as hold:
        expect(page.locator("#start-listening-box")).to_be_hidden()
        live.voice.on_speak = lambda text: time.sleep(1.5)
        hold.gate.set()
        expect(page.locator("#job-status")).to_have_text("Chapter 1 is ready.", timeout=30_000)
        link = page.locator("#start-listening")
        expect(link).to_be_visible()
        tab = tab_key(page)
        for _ in range(40):
            if page.evaluate("() => document.activeElement?.id") == "start-listening":
                break
            page.keyboard.press(tab)
        expect(link).to_be_focused()
        page.keyboard.press("Enter")
        page.wait_for_url(re.compile(r"/listen$"))
        at_rest(page)
        expect(page.locator("#play")).to_be_enabled()
        expect(page.locator("#growing-status")).to_have_text(
            re.compile(r"^Chapter 2 is ready\. Methods$"), timeout=60_000
        )
        # the new chapter's button takes the focus by the keys and plays it by Enter, in the
        # side panel P opens (#2302)
        page.keyboard.press("p")
        expect(page.locator("#context")).to_be_visible()
        for _ in range(80):
            if page.evaluate("() => document.activeElement?.dataset?.chapter") == "1":
                break
            page.keyboard.press(tab)
        expect(page.locator('.chapter-button[data-chapter="1"]')).to_be_focused()
        page.keyboard.press("Enter")
        expect(page.locator("#now")).to_contain_text("Methods")


def test_the_position_and_read_along_work_while_the_book_grows(signed_in: Page, live: Live) -> None:
    page = signed_in
    with making(page, live, TWO_READY):
        open_listen(page)
        assert chapter_buttons(page) == ["Introduction", "Methods"]
        sentence = page.locator("#chapter-1 .s", has_text="We measured it twice.")
        with page.expect_response(re.compile(r"/api/v1/documents/[^/]+/position$")):
            sentence.click()
        expect(sentence).to_have_class(re.compile(r"\bnow\b"))
        page.locator("#play").click()  # pause
        page.reload()
        at_rest(page)
        expect(page.locator("#resume")).to_be_visible()
        expect(page.locator("#resume-text")).to_contain_text("chapter 2")
        page.locator("#resume-continue").click()
        expect(page.locator("#now")).to_contain_text("Methods")


def test_the_growing_listen_page_has_no_axe_problems(signed_in: Page, live: Live) -> None:
    page = signed_in
    with making(page, live, FIRST_READY):
        expect(page.locator("#start-listening")).to_be_visible()
        check_axe(page, "job card with Start listening")
        open_listen(page)
        check_axe(page, "Listen page of a growing book")
        page.locator("#chapter-0 .s", has_text="Things happen").click()
        expect(page.locator("#waiting")).to_be_visible(timeout=20_000)
        check_axe(page, "Listen page waiting for the next chapter")


# ---- a chapter added brings its figures into the pane (#2304) -------------------------------


def figured(first: bool) -> dict[str, Any]:
    """The three chapters with a chart in the second, and in the first too if `first`."""
    chart = [Text("Things happen and the chart below shows them.", 72, 100, size=11)]
    if first:
        chart += [
            Rect(100, 120, 400, 200),
            Text("Figure 1: A chart of things.", 100, 215, size=9),
        ]
    second = "2" if first else "1"
    data = make_pdf(
        [
            Text("Introduction", 72, 80, size=14),
            *chart,
            Text("More text ends the introduction.", 72, 240, size=11),
            Text("Methods", 72, 280, size=14),
            Text("We measured it twice.", 72, 300, size=11),
            Text("Then we measured it once more.", 72, 320, size=11),
            Text("The chart below shows what we measured.", 72, 340, size=11),
            Rect(100, 360, 400, 460),
            Text(f"Figure {second}: A chart of what we measured.", 100, 475, size=9),
            Text("More text follows the figure here.", 72, 500, size=11),
            Text("Results", 72, 540, size=14),
            Text("It worked well.", 72, 560, size=11),
        ]
    )
    return {"name": "paper.pdf", "mimeType": "application/pdf", "buffer": data}


# the first chapter's chunks: its title, its sentences, a chart's notice and caption; the
# voice holds inside the second chapter, so the first alone plays
LATE_FIGURE_READY = 3
BOTH_FIGURES_READY = 6


def items(page: Page) -> list[int]:
    """The blocks of every item the pane holds, shown or not."""
    found: list[int] = page.evaluate(
        """() => [...document.querySelectorAll('#figures-list > li')]
            .map((item) => Number(item.dataset.block))"""
    )
    return found


def fragment_shows(page: Page, n: int) -> list[list[Any]]:
    """The show events of chapter `n`, as its fragment brings them."""
    found: list[list[Any]] = page.evaluate(
        """async (n) => {
            const data = JSON.parse(document.getElementById('player-data').textContent);
            return (await (await fetch(data.growing.chapter + n)).json()).shows;
        }""",
        n,
    )
    return found


def page_shows(page: Page) -> list[list[Any]]:
    found: list[list[Any]] = page.evaluate(
        "() => JSON.parse(document.getElementById('player-data').textContent).shows"
    )
    return found


def test_a_chapter_added_brings_its_figure_into_the_pane_at_its_event(
    signed_in: Page, live: Live
) -> None:
    """Spec decisions 4, 5, 7 and 8: the item waits hidden until the voice reaches it, the
    pane keeps its start state, and its crop leaves the text as any other item's."""
    page = signed_in
    with making(page, live, LATE_FIGURE_READY, figured(first=False)) as hold:
        page.set_viewport_size({"width": 1280, "height": 900})
        open_listen(page)
        assert page_shows(page) == []
        assert items(page) == []
        # the chapter still planned holds a figure: the pane starts shown, with its line
        assert not minimised(page)
        first = page.locator("#figures-first")
        expect(first).to_be_visible()
        hold.gate.set()
        expect(page.locator(".chapter-button")).to_have_count(3, timeout=60_000)
        ((at, _, block, reason),) = fragment_shows(page, 1)
        assert reason == "placed"
        assert items(page) == [block]
        assert shown(page) == []
        assert not minimised(page)
        expect(first).to_be_visible()
        # its crop leaves the text, and its notice's button is wired
        figure = page.locator("#chapter-1 .notice img.figure")
        expect(figure).to_have_count(1)
        expect(figure).to_be_hidden()
        button = page.locator(f"#chapter-1 .shown-beside[data-block='{block}']")
        expect(button).to_be_visible()
        expect(button).to_be_enabled()
        # not before its event
        move_to(page, at - 0.3)
        frames(page)
        assert shown(page) == []
        move_to(page, at + 0.2)
        wait_shown(page, [block])
        expect(first).to_be_hidden()
        item = page.locator(f"#figures-list > li[data-block='{block}']")
        expect(item.locator(".pane-play")).to_be_enabled()
        expect(item.locator(".pane-enlarge")).to_be_enabled()
        expect(item.locator("img.figure")).to_be_visible()
        # Shown beside brings it to the top from before its event too
        move_to(page, at - 0.3)
        wait_shown(page, [])
        button.click()
        wait_shown(page, [block])
        # minimised, its crop shows in the text as today
        page.locator("#figures .area-minimise").click()
        page.locator("#chapter-1 .notice").scroll_into_view_if_needed()
        expect(figure).to_be_visible()
        expect(button).to_be_hidden()
    assert not live.outside


def tied(at: float) -> Any:
    """A route handler: the second chapter's fragment with its events at `at`."""

    def handle(route: Route) -> None:
        answer = route.fetch()
        part = answer.json()
        for event in part["shows"]:
            event[0] = at
        route.fulfill(response=answer, body=json.dumps(part))

    return handle


@pytest.mark.parametrize("tie", [False, True], ids=["later", "tie"])
def test_the_events_a_chapter_brings_keep_the_pane_in_time_and_reading_order(
    signed_in: Page, live: Live, tie: bool
) -> None:
    """The added events sort after the page's own by time, ties in reading order: two items
    shown from one moment are one newest group, the earlier in the book on top (#2463). A
    pane the listener minimised stays so, its crop in the text."""
    page = signed_in
    with making(page, live, BOTH_FIGURES_READY, figured(first=True)) as hold:
        open_listen(page)
        ((before, _, old, _),) = page_shows(page)
        page.locator("#figures .area-minimise").click()
        assert minimised(page)
        if tie:
            page.route(re.compile(r"/listen/chapters/1$"), tied(before))
        hold.gate.set()
        expect(page.locator(".chapter-button")).to_have_count(3, timeout=60_000)
        assert minimised(page)
        expect(page.locator("#chapter-1 .notice img.figure")).to_have_count(1)
        page.locator("#chapter-1 .notice").scroll_into_view_if_needed()
        expect(page.locator("#chapter-1 .notice img.figure")).to_be_visible()
        page.locator("#figures .area-restore").click()
        expect(page.locator("#chapter-1 .notice img.figure")).to_be_hidden()
        new = next(block for block in items(page) if block != old)
        at = before if tie else fragment_shows(page, 1)[0][0]
        if not tie:
            assert at > before
            move_to(page, before + 0.2)
            wait_shown(page, [old])
        move_to(page, at + 0.2)
        wait_shown(page, [old, new] if tie else [new, old])
        expect(page.locator("#figures-list > li.newest")).to_have_count(2 if tie else 1)
        move_to(page, max(before - 0.3, 0))
        wait_shown(page, [])
    assert not live.outside


@pytest.mark.parametrize("language", ["en", "de"])
def test_axe_passes_with_a_chapter_added(signed_in: Page, live: Live, language: str) -> None:
    """In light and dark (`check_axe`), at 1024, 1280 and 1440 px, its item shown."""
    page = signed_in
    with making(page, live, LATE_FIGURE_READY, figured(first=False)) as hold:
        if language == "de":
            page.set_extra_http_headers({"Accept-Language": "de"})
        open_listen(page)
        hold.gate.set()
        expect(page.locator(".chapter-button")).to_have_count(3, timeout=60_000)
        ((at, _, block, _),) = fragment_shows(page, 1)
        move_to(page, at + 0.2)
        wait_shown(page, [block])
        if language == "de":
            expect(page.locator("#chapter-1 .shown-beside")).to_have_text("Daneben gezeigt")
        for width in (1024, 1280, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            frames(page)
            expect(page.locator("#figures")).to_be_visible()
            check_axe(page, f"growing Listen page with a chapter added, {language}, {width} px")
    page.set_extra_http_headers({})
    page.set_viewport_size({"width": 1280, "height": 720})
    assert not live.outside
