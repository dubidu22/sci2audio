"""Capturing an item of the figures pane (#2470, #2342).

An item the audiobook reads some text of has a Capture button after its Enlarge button. Its
menu captures the item as Note, Quote, Card or Mark at the sentence that names it: its
caption's first sentence, with the label's next sentence when the first holds only the
label. The capture is an ordinary one: its flag stands in the text and on the item, its tick
on the timeline, its row in the side panel, and Undo takes it back.
"""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path
from typing import Any

import pytest
from pdf_maker import Rect, Text, make_pdf
from playwright.sync_api import Page, expect
from test_captures import flags_at, rows, staged_boxes, told
from test_figures_pane import frames, move_to, open_book, shows, wait_shown
from test_player import paused, wait_for_seek

from conftest import Live, at_rest, check_axe, open_side_panel, tab_key
from sci2audio.extraction.cover import png

CAPTION = "Fig. 1. A chart of things. It has bars."
QUOTED = "Fig. 1. A chart of things."


def chart_pdf() -> bytes:
    return make_pdf(
        [
            Text("Introduction", 72, 80, size=14),
            Text("Things happen and the chart below shows them.", 72, 100, size=11),
            Rect(100, 150, 400, 350),
            Text(CAPTION, 100, 370, size=9),
            Text("More text follows the figure here.", 72, 420, size=11),
            Text("And one more sentence ends the page.", 72, 440, size=11),
        ]
    )


def items(page: Page) -> list[list[Any]]:
    """The page's capturable items: [block, chunk, opens, text]."""
    found: list[list[Any]] = page.evaluate(
        "() => JSON.parse(document.getElementById('player-data').textContent).items"
    )
    return found


def item(page: Page, block: int) -> Any:
    return page.locator(f"#figures-list > li[data-block='{block}']")


def capture_button(page: Page, block: int) -> Any:
    return item(page, block).locator("button.pane-capture")


def menu(page: Page) -> Any:
    return page.locator("#item-capture-menu")


def entry(page: Page, name: str) -> Any:
    return (
        menu(page)
        .get_by_role("menuitem", name=name, exact=True)
        .or_(menu(page).get_by_role("menuitemcheckbox", name=name, exact=True))
    )


def element_of(page: Page, chunk: int) -> str:
    found: str = page.evaluate(
        "(n) => JSON.parse(document.getElementById('player-data').textContent).chunks[n][3]",
        chunk,
    )
    return found


def item_flags(page: Page, block: int) -> list[str]:
    found: list[str] = page.evaluate(
        """(b) => [...document.querySelectorAll(
            `#figures-list > li[data-block='${b}'] .pane-flags .flag`)]
            .map((flag) => [...flag.classList].find((c) => c.startsWith('f-')).slice(2))""",
        block,
    )
    return found


def audio_at(page: Page) -> tuple[bool, float]:
    found: list[Any] = page.evaluate(
        "() => { const a = document.getElementById('audio'); return [a.paused, a.currentTime]; }"
    )
    return bool(found[0]), float(found[1])


def english(page: Page) -> None:
    """The page again without the German `Accept-Language`, loaded anew. Not by a reload:
    WebKit's reload sends the request's headers as they were, the language a test dropped
    included (#2517)."""
    page.set_extra_http_headers({})
    page.goto(page.url)


def chart_book(page: Page, live: Live, tmp_path: Path) -> tuple[int, int, int, str]:
    """The chart's book opened with its figure in the pane; its item's row."""
    open_book(page, live, tmp_path, "chart.pdf", chart_pdf())
    ((block, chunk, opens, words),) = items(page)
    assert words == QUOTED
    ((at, _, shown_block, _),) = shows(page)
    assert shown_block == block
    move_to(page, at + 0.2)
    wait_shown(page, [block])
    wait_for_seek(page, at + 0.2)
    return block, chunk, opens, words


def test_by_keyboard_an_item_is_quoted_with_its_flags_and_the_audio_untouched(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    block, chunk, opens, _ = chart_book(page, live, tmp_path)
    button = capture_button(page, block)
    expect(button).to_be_enabled()
    expect(button).to_have_accessible_name("Capture Fig. 1")
    expect(button).to_have_attribute("aria-expanded", "false")
    # Tab: the item's name, its Enlarge button, its Capture button
    item(page, block).locator(".pane-play").focus()
    page.keyboard.press(tab_key(page))
    expect(item(page, block).locator(".pane-enlarge")).to_be_focused()
    page.keyboard.press(tab_key(page))
    expect(button).to_be_focused()
    # drawn left of Enlarge on the name's line
    capture_box, enlarge_box = (
        button.bounding_box(),
        item(page, block).locator(".pane-enlarge").bounding_box(),
    )
    assert capture_box is not None
    assert enlarge_box is not None
    assert capture_box["x"] + capture_box["width"] <= enlarge_box["x"] + 1
    assert abs(capture_box["y"] - enlarge_box["y"]) < 1
    # Enter opens the menu on its first entry, inside the item, below the button
    before = audio_at(page)
    page.keyboard.press("Enter")
    expect(menu(page)).to_be_visible()
    expect(button).to_have_attribute("aria-expanded", "true")
    expect(entry(page, "Note")).to_be_focused()
    assert page.evaluate(
        "(b) => document.querySelector(`#figures-list > li[data-block='${b}']`)"
        ".contains(document.getElementById('item-capture-menu'))",
        block,
    )
    # both boxes at one moment: a menu that would end below the list scrolls the list, the
    # button with it, as in WebKit while the picture has not arrived (#2517)
    menu_top, button_foot = page.evaluate(
        """() => [document.getElementById('item-capture-menu').getBoundingClientRect().top,
            document.querySelector("button.pane-capture[aria-expanded='true']")
                .getBoundingClientRect().bottom]"""
    )
    assert menu_top >= button_foot - 1
    # the arrows wrap, Home and End go to the ends
    page.keyboard.press("ArrowUp")
    expect(entry(page, "Mark")).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(entry(page, "Note")).to_be_focused()
    page.keyboard.press("End")
    expect(entry(page, "Mark")).to_be_focused()
    page.keyboard.press("Home")
    expect(entry(page, "Note")).to_be_focused()
    # Esc closes it and gives the focus back
    page.keyboard.press("Escape")
    expect(menu(page)).to_be_hidden()
    expect(button).to_be_focused()
    expect(button).to_have_attribute("aria-expanded", "false")
    # ArrowUp opens it on its last entry; Tab closes it and moves on from the button
    page.keyboard.press("ArrowUp")
    expect(entry(page, "Mark")).to_be_focused()
    page.keyboard.press(tab_key(page))
    expect(menu(page)).to_be_hidden()
    expect(button).not_to_be_focused()
    # choosing Quote saves it at the item's sentence; the focus on the Capture button
    button.focus()
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")
    expect(entry(page, "Quote")).to_be_focused()
    expect(entry(page, "Quote")).to_have_attribute("aria-checked", "false")
    page.keyboard.press("Enter")
    told(page, "Quote captured: page 1.")
    expect(menu(page)).to_be_hidden()
    expect(button).to_be_focused()
    assert audio_at(page) == before  # neither stopped, started nor moved
    sentence = element_of(page, chunk)
    assert [flag["kind"] for flag in flags_at(page, sentence)] == ["quote"]
    assert item_flags(page, block) == ["quote"]
    expect(item(page, block).locator(".pane-held")).to_have_text("Captured: Quote")
    expect(page.locator("#capture-ticks rect.f-quote")).to_have_count(1)
    assert opens != chunk  # the label's sentence opens the quote, the longer one holds it
    # while the voice reads, a capture neither stops it nor moves it back
    page.locator("#play").click()
    page.wait_for_function("() => !document.getElementById('audio').paused")
    start = audio_at(page)[1]
    button.focus()
    page.keyboard.press("ArrowUp")
    page.keyboard.press("Enter")
    told(page, "Marked: page 1.")
    still_paused, now = audio_at(page)
    assert not still_paused
    assert start <= now < start + 10
    assert not live.outside


def choose(page: Page, block: int, name: str) -> None:
    """Opens the item's Capture menu with the pointer and chooses `name`."""
    capture_button(page, block).click()
    expect(menu(page)).to_be_visible()
    entry(page, name).click()
    expect(menu(page)).to_be_hidden()


def chunk_start(page: Page, chunk: int) -> float:
    found: float = page.evaluate(
        "(n) => JSON.parse(document.getElementById('player-data').textContent).chunks[n][0]",
        chunk,
    )
    return found


def rest_at(page: Page, chunk: int) -> None:
    """The voice paused at the start of chunk `chunk`, nothing focused: a key acts there."""
    move_to(page, chunk_start(page, chunk) + 0.05)
    wait_for_seek(page)
    page.wait_for_function(
        "(id) => document.querySelector('#text .s.now')?.id === id", arg=element_of(page, chunk)
    )
    page.evaluate("() => document.activeElement?.blur()")


def test_quote_again_removes_it_undo_brings_it_back_and_the_panel_removes_its_flag(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    block, chunk, _, _ = chart_book(page, live, tmp_path)
    choose(page, block, "Quote")
    told(page, "Quote captured: page 1.")
    assert item_flags(page, block) == ["quote"]
    capture_button(page, block).click()
    expect(entry(page, "Quote")).to_have_attribute("aria-checked", "true")
    entry(page, "Quote").click()
    told(page, "Quote removed.")
    assert item_flags(page, block) == []
    expect(item(page, block).locator(".pane-flags")).to_have_count(0)
    page.locator("#capture-undo").click()
    told(page, "Put back.")
    assert item_flags(page, block) == ["quote"]
    choose(page, block, "Mark")
    told(page, "Marked: page 1.")
    assert item_flags(page, block) == ["quote", "mark"]
    expect(item(page, block).locator(".pane-held")).to_have_text("Captured: Quote, Mark")
    assert [f["kind"] for f in flags_at(page, element_of(page, chunk))] == ["quote", "mark"]
    open_side_panel(page)
    page.locator("#tab-captures").click()
    expect(rows(page)).to_have_count(2)
    quote_row = page.locator("#capture-list > li[data-kind='quote']")
    quote_row.get_by_role("button", name="Remove").click()
    expect(rows(page)).to_have_count(1)
    assert item_flags(page, block) == ["mark"]
    assert not live.outside


def test_a_key_on_the_captions_sentences_shows_on_the_item_and_its_menu(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    block, chunk, opens, _ = chart_book(page, live, tmp_path)
    # Q on the caption's sentence shows on the item
    rest_at(page, chunk)
    page.keyboard.press("q")
    told(page, "Quote captured: page 1.")
    assert item_flags(page, block) == ["quote"]
    capture_button(page, block).click()
    expect(entry(page, "Quote")).to_have_attribute("aria-checked", "true")
    page.keyboard.press("Escape")
    rest_at(page, chunk)
    page.keyboard.press("q")
    told(page, "Quote removed.")
    assert item_flags(page, block) == []
    # a quote set from the item: the dock's Quote key is pressed while its sentence is read
    choose(page, block, "Quote")
    rest_at(page, chunk)
    expect(page.locator("#capture-quote")).to_have_attribute("aria-pressed", "true")
    choose(page, block, "Quote")  # removed again
    expect(page.locator("#capture-quote")).to_have_attribute("aria-pressed", "false")
    # a quote on the bare "Fig. 1.", as a key kept it before #2471, shows on the item, and
    # its menu removes it
    quote_kept_earlier(page, live, opens)
    assert kept(page, live) == ["Fig. 1."]
    rest_at(page, opens)
    wait_shown(page, [block])
    assert item_flags(page, block) == ["quote"]
    assert [f["kind"] for f in flags_at(page, element_of(page, opens))] == ["quote"]
    choose(page, block, "Quote")
    told(page, "Quote removed.")
    assert item_flags(page, block) == []
    assert flags_at(page, element_of(page, opens)) == []
    assert not live.outside


def test_note_pauses_opens_the_box_over_the_pane_and_esc_comes_back_to_the_button(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    block, _, _, words = chart_book(page, live, tmp_path)
    page.set_viewport_size({"width": 1280, "height": 900})
    frames(page)
    page.locator("#play").click()
    page.wait_for_function("() => !document.getElementById('audio').paused")
    button = capture_button(page, block)
    button.focus()
    page.keyboard.press("Enter")
    expect(entry(page, "Note")).to_be_focused()
    page.keyboard.press("Enter")
    box = page.locator("#capture-composer textarea")
    expect(box).to_be_focused()
    assert paused(page)
    expect(page.locator("#capture-composer blockquote")).to_have_text(words)
    # the side panel lies over the pane below 1700 px (#2302)
    expect(page.locator("#context")).to_be_visible()
    page.keyboard.press("Escape")
    expect(button).to_be_focused()
    expect(page.locator("#capture-composer textarea")).to_have_count(0)
    expect(page.locator("#panel-toggle")).to_have_attribute("aria-expanded", "false")
    expect(button).to_be_visible()
    page.wait_for_function("() => !document.getElementById('audio').paused")  # goes on
    expect(page.locator("#capture-list > li")).to_have_count(0)
    # saved, it is kept; the menu then says Edit note and opens it
    choose(page, block, "Note")
    expect(box).to_be_focused()
    box.fill("Bars, not lines.")
    page.keyboard.press("Control+Enter")
    told(page, "Note saved: page 1.")
    assert item_flags(page, block) == ["note"]
    if not paused(page):
        page.locator("#play").click()
    capture_button(page, block).click()
    edit = menu(page).get_by_role("menuitem", name="Edit note", exact=True)
    expect(edit).to_be_visible()
    edit.click()
    opened = page.locator("#capture-list textarea")
    expect(opened).to_be_focused()
    expect(opened).to_have_value("Bars, not lines.")
    assert not live.outside


def test_a_letter_in_the_open_menu_captures_the_item_not_the_sentence_being_read(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    block, chunk, _, _ = chart_book(page, live, tmp_path)
    data = json.loads(page.locator("#player-data").text_content() or "{}")
    other = next(n for n, c in enumerate(data["chunks"]) if c[3] and n > chunk + 1)
    rest_at(page, other)
    capture_button(page, block).focus()
    page.keyboard.press("Enter")
    expect(entry(page, "Note")).to_be_focused()
    page.keyboard.press("q")
    told(page, "Quote captured: page 1.")
    expect(menu(page)).to_be_hidden()
    expect(capture_button(page, block)).to_be_focused()
    assert item_flags(page, block) == ["quote"]
    assert flags_at(page, element_of(page, other)) == []
    assert [f["kind"] for f in flags_at(page, element_of(page, chunk))] == ["quote"]
    # with the keys switched off the letters do nothing in the menu either
    page.context.add_cookies([{"name": "sci2audio-keys", "value": "off", "url": live.url}])
    page.reload()
    at_rest(page)
    move_to(page, chunk_start(page, chunk) + 0.05)
    wait_shown(page, [block])
    capture_button(page, block).focus()
    page.keyboard.press("Enter")
    expect(entry(page, "Note")).to_be_focused()
    expect(menu(page).locator("kbd")).to_have_count(0)
    page.keyboard.press("m")
    page.wait_for_timeout(300)
    expect(page.locator("#capture-toast")).to_be_hidden()
    expect(entry(page, "Note")).to_be_focused()
    assert item_flags(page, block) == ["quote"]
    assert not live.outside


def formulas(count: int = 8) -> bytes:
    parts = ["# Sums\n"]
    for n in range(1, count + 1):
        parts.append(f"Formula {n} comes now.\n\n$$\nx_{n} = {n} + y\n$$\n")
    parts.append("That was all.\n")
    return "\n".join(parts).encode()


def menu_fits(page: Page) -> dict[str, Any]:
    """How the open menu lies in the pane's list, its item and its entries in theirs."""
    found: dict[str, Any] = page.evaluate(
        """() => {
            const list = document.getElementById('figures-list').getBoundingClientRect();
            const menu = document.getElementById('item-capture-menu');
            const box = menu.getBoundingClientRect();
            const item = menu.closest('.pane-item').getBoundingClientRect();
            const entries = [...menu.querySelectorAll('button')].map((b) => {
                const own = b.getBoundingClientRect();
                return [...b.children].every((c) => {
                    const r = c.getBoundingClientRect();
                    return !r.width || (r.left >= own.left - 0.5 && r.right <= own.right + 0.5);
                }) && b.scrollWidth <= b.clientWidth;
            });
            return { inside: box.top >= list.top - 0.5 && box.bottom <= list.bottom + 0.5
                && box.left >= list.left - 0.5 && box.right <= list.right + 0.5,
                narrower: box.width <= item.width + 0.5, entries,
                caps: menu.querySelectorAll('kbd').length };
        }"""
    )
    return found


@pytest.mark.parametrize(
    "size", [{"width": 1280, "height": 800}, {"width": 1024, "height": 560}], ids=["1280", "1024"]
)
def test_the_last_items_menu_lies_whole_in_the_narrow_pane_in_german(
    signed_in: Page, live: Live, tmp_path: Path, size: dict[str, int]
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, "sums.md", formulas())
    page.set_extra_http_headers({"Accept-Language": "de"})
    page.reload()
    at_rest(page)
    page.set_viewport_size(size)
    frames(page)  # under 1100 px the pane starts minimised (#2302)
    if page.locator("#figures").evaluate("(p) => p.classList.contains('minimised')"):
        page.locator("#figures .area-restore").click()
    page.locator("#figures-handle").focus()
    page.keyboard.press("Home")  # the pane's least width, 240 px
    events = shows(page)
    assert len(events) == 8
    move_to(page, events[-1][0] + 0.2)
    wait_shown(page, [block for _, _, block, _ in reversed(events)])
    last = events[0][2]  # the oldest, at the list's end
    capture_button(page, last).scroll_into_view_if_needed()
    capture_button(page, last).focus()
    page.keyboard.press("Enter")
    expect(menu(page).get_by_role("menuitem", name="Notiz", exact=True)).to_be_focused()
    frames(page)
    found = menu_fits(page)
    assert found["inside"], found
    assert found["narrower"], found
    assert all(found["entries"]), found
    assert found["caps"] == 4
    # with a note and a card there, their long German names fit too
    page.keyboard.press("Escape")
    for kind, name in (("note", "Notiz"), ("card", "Karte")):
        choose(page, last, name)
        box = page.locator("#capture-composer textarea")
        expect(box).to_be_focused()
        box.fill("Summe.")
        page.keyboard.press("Control+Enter")
        expect(page.locator(f"#capture-list > li[data-kind='{kind}']")).to_have_count(1)
        page.locator("#panel-close").click()
    capture_button(page, last).focus()
    page.keyboard.press("Enter")
    for name in ("Notiz bearbeiten", "Karte bearbeiten"):
        expect(menu(page).get_by_role("menuitem", name=name, exact=True)).to_be_visible()
    frames(page)
    found = menu_fits(page)
    assert found["inside"], found
    assert found["narrower"], found
    assert all(found["entries"]), found
    assert found["caps"] == 4
    page.set_extra_http_headers({})
    assert not live.outside


def test_the_open_menu_stays_as_an_item_arrives_and_closes_when_its_item_goes(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    from test_figures_pane import TWO_CHAPTERS

    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    events = shows(page)
    formula, code, _ = (block for _, _, block, _ in events)
    move_to(page, events[0][0] + 0.2)
    wait_shown(page, [formula])
    capture_button(page, formula).focus()
    page.keyboard.press("Enter")
    page.keyboard.press("ArrowDown")
    expect(entry(page, "Quote")).to_be_focused()
    # a new item arrives on top: the menu stays open, with its focus, whole in view
    move_to(page, events[1][0] + 0.2)
    wait_shown(page, [code, formula])
    frames(page)
    expect(menu(page)).to_be_visible()
    expect(entry(page, "Quote")).to_be_focused()
    assert page.evaluate(
        """() => { const l = document.getElementById('figures-list').getBoundingClientRect();
            const m = document.getElementById('item-capture-menu').getBoundingClientRect();
            return m.top >= l.top - 0.5 && m.bottom <= l.bottom + 0.5; }"""
    )
    # Tab closes it and goes on from the button
    page.keyboard.press("Escape")
    capture_button(page, code).focus()
    page.keyboard.press("Enter")
    page.keyboard.press(tab_key(page))
    expect(menu(page)).to_be_hidden()
    expect(item(page, formula).locator(".pane-play")).to_be_focused()
    # a rewind that removes its item closes it, the focus on the pane's list
    capture_button(page, formula).focus()
    page.keyboard.press("Enter")
    expect(menu(page)).to_be_visible()
    move_to(page, events[0][0] - 0.3)
    wait_shown(page, [])
    expect(menu(page)).to_be_hidden()
    expect(page.locator("#figures-list")).to_be_focused()
    # minimising the pane closes it
    move_to(page, events[0][0] + 0.2)
    wait_shown(page, [formula])
    capture_button(page, formula).click()
    expect(menu(page)).to_be_visible()
    page.keyboard.press("g")
    expect(page.locator("#figures")).to_have_class(re.compile(r"\bminimised\b"))
    expect(menu(page)).to_be_hidden()
    expect(capture_button(page, formula)).to_have_attribute("aria-expanded", "false")
    # Focus listening shuts it too
    page.keyboard.press("g")
    capture_button(page, formula).click()
    expect(menu(page)).to_be_visible()
    page.keyboard.press("f")
    expect(menu(page)).to_be_hidden()
    page.keyboard.press("f")  # back on the sheet it is still closed
    expect(capture_button(page, formula)).to_be_visible()
    expect(menu(page)).to_be_hidden()
    expect(capture_button(page, formula)).to_have_attribute("aria-expanded", "false")
    assert not live.outside


def test_a_chapter_that_arrives_brings_items_that_can_be_captured(
    signed_in: Page, live: Live
) -> None:
    from test_listen_growing import LATE_FIGURE_READY, figured, making, open_listen

    page = signed_in
    with making(page, live, LATE_FIGURE_READY, figured(first=False)) as hold:
        page.set_viewport_size({"width": 1280, "height": 900})
        open_listen(page)
        assert items(page) == []
        hold.gate.set()
        expect(page.locator(".chapter-button")).to_have_count(3, timeout=60_000)
        ((at, _, block, _),) = shows_after(page)
        move_to(page, at + 0.2)
        wait_shown(page, [block])
        expect(capture_button(page, block)).to_be_enabled()
        choose(page, block, "Quote")
        told(page, "Quote captured: page 1.")
        assert item_flags(page, block) == ["quote"]
    assert not live.outside


def shows_after(page: Page) -> list[list[Any]]:
    """The show events the page holds now, a chapter that arrived included."""
    found: list[list[Any]] = page.evaluate(
        """async () => {
            const data = JSON.parse(document.getElementById('player-data').textContent);
            return (await (await fetch(data.growing.chapter + 1)).json()).shows;
        }"""
    )
    return found


def test_with_a_broken_captures_file_the_buttons_stay_disabled(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    block, _, _, _ = chart_book(page, live, tmp_path)
    document = page.url.split("/documents/")[1].split("/")[0]
    path = Path(live.config.work_root) / document / "captures.json"
    path.write_text("{broken", encoding="utf-8")
    page.reload()
    at_rest(page)
    ((at, _, _, _),) = shows(page)
    move_to(page, at + 0.2)
    wait_shown(page, [block])
    expect(item(page, block).locator(".pane-play")).to_be_enabled()
    expect(capture_button(page, block)).to_be_disabled()
    assert path.read_text(encoding="utf-8") == "{broken"


def test_an_item_without_a_sentence_has_no_button_and_enlarge_copies_none(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    bare = make_pdf(
        [
            Text("Introduction", 72, 80, size=14),
            Text("Things happen and the chart below shows them.", 72, 100, size=11),
            Rect(100, 150, 400, 350),
            Rect(100, 400, 400, 600),
            Text(CAPTION, 100, 620, size=9),
            Text("More text follows the figure here.", 72, 680, size=11),
        ]
    )
    open_book(page, live, tmp_path, "bare.pdf", bare)
    events = shows(page)
    move_to(page, events[-1][0] + 0.2)
    blocks = [block for _, _, block, _ in events]
    wait_shown(page, list(reversed(blocks)))
    captured = {row[0] for row in items(page)}
    lone = [block for block in blocks if block not in captured]
    assert lone, (blocks, captured)
    for block in blocks:
        expect(capture_button(page, block)).to_have_count(0 if block in lone else 1)
    named = next(block for block in blocks if block in captured)
    choose(page, named, "Quote")
    told(page, "Quote captured: page 1.")
    assert item_flags(page, named) == ["quote"]
    capture_button(page, named).click()  # its menu open while it is enlarged
    page.keyboard.press("Escape")
    item(page, named).locator(".pane-enlarge").click()
    dialog = page.locator("dialog#enlarged")
    expect(dialog).to_be_visible()
    expect(
        dialog.locator(".pane-capture, .pane-flags, .pane-held, [role='menu'], .flag")
    ).to_have_count(0)
    page.keyboard.press("Escape")
    assert not live.outside


@pytest.mark.parametrize("width", [1024, 1280, 1800])
def test_axe_passes_with_the_menu_open_and_flags_shown(
    signed_in: Page, live: Live, tmp_path: Path, width: int
) -> None:
    page = signed_in
    block, _, _, _ = chart_book(page, live, tmp_path)
    page.set_viewport_size({"width": width, "height": 900})
    frames(page)  # under 1100 px the pane starts minimised (#2302)
    if page.locator("#figures").evaluate("(p) => p.classList.contains('minimised')"):
        page.locator("#figures .area-restore").click()
    choose(page, block, "Quote")
    choose(page, block, "Mark")
    expect(item(page, block)).to_contain_text("Captured: Quote, Mark")
    for language, scheme in (("en", "light"), ("en", "dark"), ("de", "light")):
        if language == "de":
            page.set_extra_http_headers({"Accept-Language": "de"})
            page.reload()
            at_rest(page)
            ((at, _, _, _),) = shows(page)
            move_to(page, at + 0.2)
            wait_shown(page, [block])
        page.emulate_media(color_scheme=scheme)
        where = f"pane item capture, {language} {scheme} {width}"
        expect(item(page, block).locator(".pane-flags")).to_be_visible()
        check_axe(page, f"{where}, flags")
        capture_button(page, block).focus()
        page.keyboard.press("Enter")
        expect(menu(page)).to_be_visible()
        check_axe(page, f"{where}, menu open")
        page.keyboard.press("Escape")
    # what a screen reader is given
    english(page)
    page.emulate_media(color_scheme="light")
    at_rest(page)
    ((at, _, _, _),) = shows(page)
    move_to(page, at + 0.2)
    wait_shown(page, [block])
    expect(capture_button(page, block)).to_have_accessible_name("Capture Fig. 1")
    capture_button(page, block).click()
    expect(entry(page, "Quote")).to_be_checked()
    expect(entry(page, "Mark")).to_be_checked()
    expect(menu(page)).to_have_accessible_name("Capture")
    page.keyboard.press("Escape")
    snapshot = item(page, block).aria_snapshot()
    assert "Captured: Quote, Mark" in snapshot, snapshot
    assert not live.outside


# ---- the keys while a notice or a bare label is read (#2471) ----


AXIS = "Axis words inside"


def lettered_chart_pdf() -> bytes:
    """The chart's book with words the file holds inside the figure."""
    return make_pdf(
        [
            Text("Introduction", 72, 80, size=14),
            Text("Things happen and the chart below shows them.", 72, 100, size=11),
            Rect(100, 150, 400, 350),
            Text(AXIS, 150, 250, size=8),
            Text(CAPTION, 100, 370, size=9),
            Text("More text follows the figure here.", 72, 420, size=11),
            Text("And one more sentence ends the page.", 72, 440, size=11),
        ]
    )


def notice_chunk(page: Page, block: int) -> int:
    return int(page.locator(f"#b{block}.notice").get_attribute("data-chunk") or "")


def kept(page: Page, live: Live) -> list[str]:
    """The sentences of the document's captures, as the captures file keeps them."""
    document = page.url.split("/documents/")[1].split("/")[0]
    path = Path(live.config.work_root) / document / "captures.json"
    if not path.exists():
        return []
    return [each["anchor"]["text"] for each in json.loads(path.read_text("utf-8"))["captures"]]


def quote_kept_earlier(page: Page, live: Live, chunk: int) -> None:
    """A Quote on the sentence of chunk `chunk` alone, as a key on a notice or a bare label
    kept it before #2471; the page loaded again with it."""
    document = page.url.split("/documents/")[1].split("/")[0]
    data = json.loads(page.locator("#player-data").text_content() or "{}")
    answer = page.request.post(
        f"{live.url}/api/v1/documents/{document}/captures",
        data={"type": "quote", "chunk": chunk, "audiobook": data["audiobook"], "text": ""},
        headers={"Origin": live.url},
    )
    assert answer.status == 201, answer.text()
    page.reload()
    at_rest(page)


def play_at(page: Page, chunk: int) -> None:
    """The voice playing from the start of chunk `chunk`, a key pressed now in its first 1.2 s."""
    page.locator(f"#{element_of(page, chunk)}").evaluate(
        "(e) => (e.matches('.notice') ? e.querySelector('p') : e).click()"
    )
    page.wait_for_function("() => !document.getElementById('audio').paused")
    page.evaluate("() => document.activeElement?.blur()")


def dock(page: Page, kind: str) -> Any:
    return page.locator(f"#capture-{kind}")


def test_q_on_a_figures_notice_or_bare_label_quotes_its_caption(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    block, chunk, opens, _ = chart_book(page, live, tmp_path)
    caption = element_of(page, chunk)
    for at in (notice_chunk(page, block), opens):  # "Figure 1 is skipped." and "Fig. 1."
        rest_at(page, at)
        expect(dock(page, "quote")).to_have_attribute("aria-pressed", "false")
        page.keyboard.press("q")
        told(page, "Quote captured: page 1.")
        assert kept(page, live) == [QUOTED]
        assert [f["kind"] for f in flags_at(page, caption)] == ["quote"]
        assert page.locator("#capture-flags [data-for]").count() == 1  # at the caption alone
        assert item_flags(page, block) == ["quote"]
        expect(dock(page, "quote")).to_have_attribute("aria-pressed", "true")
        page.keyboard.press("q")
        told(page, "Quote removed.")
        assert kept(page, live) == []
        expect(dock(page, "quote")).to_have_attribute("aria-pressed", "false")
    # the dock's button does the same
    rest_at(page, notice_chunk(page, block))
    dock(page, "mark").click()
    told(page, "Marked: page 1.")
    assert kept(page, live) == [QUOTED]
    dock(page, "mark").click()
    told(page, "Mark removed.")
    # while the voice plays, in the first 1.2 s of the caption's next sentence, the label is
    # the sentence just heard
    play_at(page, chunk)
    page.keyboard.press("q")
    told(page, "Quote captured: page 1.")
    page.locator("#play").click()
    assert kept(page, live) == [QUOTED]
    rest_at(page, opens)
    page.keyboard.press("q")
    told(page, "Quote removed.")
    # the caption's next sentence is itself, as ever
    rest_at(page, chunk)
    page.keyboard.press("q")
    told(page, "Quote captured: page 1.")
    assert kept(page, live) == ["A chart of things."]
    assert not live.outside


def test_a_notice_quotes_the_caption_not_the_text_in_the_picture(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, "lettered.pdf", lettered_chart_pdf())
    ((block, chunk, opens, _),) = items(page)
    notice = notice_chunk(page, block)
    expect(page.locator(f"#b{block}")).to_contain_text(AXIS)  # what the key took before
    rest_at(page, notice)
    page.keyboard.press("q")
    told(page, "Quote captured: page 1.")
    assert kept(page, live) == [QUOTED]
    page.keyboard.press("q")
    told(page, "Quote removed.")
    # a quote kept earlier on the notice's own text, or on the bare label, counts as the
    # item's: the button is pressed on the notice, and Q takes it away
    for at, words in ((notice, AXIS), (opens, "Fig. 1.")):
        quote_kept_earlier(page, live, at)
        assert kept(page, live) == [words]
        rest_at(page, notice)
        expect(dock(page, "quote")).to_have_attribute("aria-pressed", "true")
        page.keyboard.press("q")
        told(page, "Quote removed.")
        assert kept(page, live) == []
        expect(dock(page, "quote")).to_have_attribute("aria-pressed", "false")
    assert chunk != opens
    assert not live.outside


def test_n_and_c_on_a_notice_open_the_box_on_the_caption(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    block, _, _, _ = chart_book(page, live, tmp_path)
    notice = notice_chunk(page, block)
    for key, kind in (("n", "note"), ("c", "card")):
        rest_at(page, notice)
        page.keyboard.press(key)
        box = page.locator("#capture-composer textarea")
        expect(box).to_be_focused()
        expect(page.locator("#capture-composer blockquote")).to_have_text(QUOTED)
        page.keyboard.press("Escape")  # the focus back where a key's box gives it
        expect(box).to_have_count(0)
        expect(dock(page, kind)).to_be_focused()
        rest_at(page, notice)
        page.keyboard.press(key)
        box.fill("Bars, not lines.")
        page.keyboard.press("Control+Enter")
        expect(page.locator(f"#capture-list > li[data-kind='{kind}']")).to_have_count(1)
        # it has one now: the key opens it
        rest_at(page, notice)
        page.keyboard.press(key)
        expect(page.locator("#capture-list textarea")).to_have_value("Bars, not lines.")
        page.keyboard.press("Escape")
        expect(page.locator("#capture-list textarea")).to_have_count(0)
    assert kept(page, live) == [QUOTED, QUOTED]
    assert not live.outside


def test_a_formulas_notice_without_a_caption_captures_its_own_text(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, "sums.md", formulas(2))
    (block, chunk, _, words), _ = items(page)
    assert chunk == notice_chunk(page, block)
    rest_at(page, chunk)
    page.keyboard.press("q")
    told(page, "Quote captured.")
    assert kept(page, live) == ["x_1 = 1 + y"]
    assert words == "x_1 = 1 + y"
    assert [f["kind"] for f in flags_at(page, f"b{block}")] == ["quote"]
    page.keyboard.press("q")
    told(page, "Quote removed.")
    assert not live.outside


def test_a_notice_with_nothing_to_capture_says_so_and_asks_the_server_nothing(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    picture = base64.b64encode(png(40, 20, b"\x20\x60\xa0" * 800, 120)).decode()
    book = (
        "# Charts\n\nThe chart comes now.\n\n"
        f"![A chart of things](data:image/png;base64,{picture})\n\n"
        "More text follows it here.\n"
    )
    open_book(page, live, tmp_path, "bare.md", book.encode())
    assert items(page) == []
    ((_, notice, block, _),) = shows(page)
    assert notice == notice_chunk(page, block)
    sent: list[str] = []
    page.on("request", lambda r: sent.append(r.url) if "/captures" in r.url else None)
    for language, words in (
        ("en", "This item holds no text to capture."),
        ("de", "Dieser Eintrag enthält keinen Text zum Festhalten."),
    ):
        page.set_extra_http_headers({"Accept-Language": language})
        page.reload()
        at_rest(page)
        for kind, key in (("quote", "q"), ("mark", "m"), ("note", "n"), ("card", "c")):
            for press in (
                lambda key=key: page.keyboard.press(key),
                lambda kind=kind: dock(page, kind).click(),
            ):
                page.evaluate("() => { document.getElementById('message').textContent = ''; }")
                rest_at(page, notice)
                expect(dock(page, kind)).to_be_enabled()
                press()
                expect(page.locator("#message")).to_have_text(words)
                told(page, words)
                expect(page.locator("#capture-undo")).to_be_hidden()
                expect(page.locator("#capture-composer textarea")).to_have_count(0)
    page.wait_for_timeout(300)
    assert sent == []
    english(page)
    at_rest(page)
    # while the voice plays, in the notice's first 1.2 s, the sentence just heard is captured
    play_at(page, notice)
    page.keyboard.press("q")
    told(page, "Quote captured.")
    page.locator("#play").click()
    assert kept(page, live) == ["The chart comes now."]
    assert not live.outside


def test_with_no_pane_shown_the_keys_on_a_notice_do_the_same_and_focus_shows_the_flag(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    block, _, opens, _ = chart_book(page, live, tmp_path)
    notice = notice_chunk(page, block)
    page.keyboard.press("g")
    expect(page.locator("#figures")).to_have_class(re.compile(r"\bminimised\b"))
    rest_at(page, notice)
    page.keyboard.press("q")
    told(page, "Quote captured: page 1.")
    assert kept(page, live) == [QUOTED]
    page.keyboard.press("q")
    told(page, "Quote removed.")
    # in Focus listening its flag stands beside the notice, and beside the bare label
    page.keyboard.press("f")
    expect(page.locator("#focus-view")).to_be_visible()
    expect(page.locator("#focus-flags .flag")).to_have_count(0)
    page.keyboard.press("q")
    told(page, "Quote captured: page 1.")
    staged = page.locator("#focus-flags .flag.f-quote")
    expect(staged).to_be_visible()
    expect(page.locator("#focus-now")).to_have_text("Spoken notice: Figure 1 is skipped.")
    box, now = staged_boxes(page, "quote")
    assert now["y"] - 1 <= box["y"] <= now["y"] + now["height"]
    move_to(page, chunk_start(page, opens) + 0.05)
    expect(page.locator("#focus-now")).to_contain_text("Fig.")
    expect(page.locator("#focus-now")).not_to_contain_text("chart")
    expect(staged).to_be_visible()
    page.keyboard.press("q")
    told(page, "Quote removed.")
    expect(page.locator("#focus-flags .flag")).to_have_count(0)
    assert not live.outside
