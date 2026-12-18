"""An item comes back to the top of the figures pane when the text refers to it (#2472,
#2338, spec #2294 decision 9): the page's real events, from a Markdown book whose formulas
print their numbers (`\\tag{1}`) and whose text says "Eq. (1)". Two code blocks come first,
so the pane's list scrolls in a window about 330 px high. The pane minds the listener: a
reference waits while they have scrolled the list, and leaves an item they brought up with
"Shown beside" on top. The book is played for real, at its own speed, which leaves some
seconds between a reference and the next item.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from playwright.sync_api import Page, expect
from test_figures_pane import beside, frames, item_button, move_to, player_data, shown, wait_shown
from test_player import listen_to
from test_silent_cue import HEAR, WATCH, choose, flashes, tones

from conftest import Live, at_rest
from sci2audio.app import JobSettings, save_settings
from sci2audio.textprep import Category

LOW = {"width": 1400, "height": 330}  # the pane's list scrolls
TIME = "document.getElementById('audio').currentTime"


def code(n: int) -> str:
    lines = "\n".join(f"line_{k} = {n}" for k in range(1, 11))
    return f"Listing {n} comes now.\n\n```\n{lines}\n```\n"


BOOK = "\n".join(
    [
        "# Formulas\n",
        code(1),
        code(2),
        "The first formula follows.\n\n$$\na = b \\tag{1}\n$$\n",
        "The second formula follows.\n\n$$\nc = d \\tag{2}\n$$\n",
        "As Eq. (1) shows, it holds.\n",
        "The third formula follows here.\n\n$$\ne = f \\tag{3}\n$$\n",
        "By Eq. (2) we are done.\n",
        "That was all there is to it.\n",
    ]
).encode()


class Book:
    """The book's events: its two code blocks, its three formulas and the two references,
    each `[at, chunk, block, reason]`."""

    def __init__(self, events: list[list[Any]]) -> None:
        reasons = [event[3] for event in events]
        assert reasons == ["placed"] * 4 + ["referenced", "placed", "referenced"], events
        self.code1, self.code2, self.f1, self.f2, self.ref1, self.f3, self.ref2 = events

    def blocks(self, *names: str) -> list[int]:
        return [getattr(self, name)[2] for name in names]


def open_book(page: Page, live: Live, tmp_path: Path) -> Book:
    page.set_viewport_size(LOW)
    listen_to(page, live, tmp_path / "formulas.md", BOOK)
    ready(page)
    return Book(player_data(page)["shows"])


def ready(page: Page) -> None:
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()


def play(page: Page) -> None:
    page.locator("#play").click()
    page.wait_for_function("() => !document.getElementById('audio').paused")


def pause(page: Page) -> None:
    page.evaluate("() => document.getElementById('audio').pause()")
    frames(page)


def play_to(page: Page, time: float) -> None:
    """Waits until the voice, playing in the book's one file, is past `time`."""
    page.wait_for_function(f"(time) => {TIME} >= time", arg=time)


def pause_at(page: Page, time: float) -> None:
    """Pauses the voice, playing in the book's one file, on the first frame past `time`: an
    order the pane holds only until the next event then stays while the test looks, however
    slowly it runs. Waited for while the voice played on, it was gone after the next placed
    event 7.5 s later, now and then on a busy machine (#2508)."""
    page.evaluate(
        f"""(time) => new Promise((done) => {{
            const audio = document.getElementById('audio');
            const step = () => {{
                if ({TIME} < time && !audio.paused) requestAnimationFrame(step);
                else {{ audio.pause(); done(); }}
            }};
            requestAnimationFrame(step);
        }})""",
        time,
    )
    frames(page)


def scroll_to(page: Page, block: int) -> float:
    """Scrolls the pane's list so item `block` stands at its top; gives the list's
    scrollTop."""
    found: float = page.locator("#figures-list").evaluate(
        """(list, block) => {
            const item = list.querySelector(`[data-block='${block}']`);
            list.scrollTop += item.getBoundingClientRect().top - list.getBoundingClientRect().top;
            return list.scrollTop;
        }""",
        block,
    )
    return found


def place_of(page: Page, block: int) -> float:
    """Where item `block` stands below the top of the pane's list."""
    found: float = page.evaluate(
        """(block) => { const list = document.getElementById('figures-list');
            return list.querySelector(`[data-block='${block}']`).getBoundingClientRect().top
                - list.getBoundingClientRect().top; }""",
        block,
    )
    return found


def newest(page: Page) -> list[int]:
    found: list[int] = page.evaluate(
        """() => [...document.querySelectorAll('#figures-list > li.newest:not([hidden])')]
            .map((item) => Number(item.dataset.block))"""
    )
    return found


def test_the_item_comes_to_the_top_as_the_voice_says_the_reference_and_goes_back_on_a_move(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    book = open_book(page, live, tmp_path)
    move_to(page, book.ref1[0] - 0.3)
    before = book.blocks("f2", "f1", "code2", "code1")
    wait_shown(page, before)
    play(page)
    wait_shown(page, book.blocks("f1", "f2", "code2", "code1"))
    assert page.evaluate(TIME) >= book.ref1[0] - 0.05
    pause(page)
    assert newest(page) == book.blocks("f1")
    move_to(page, book.ref1[0] - 0.3)  # back before the sentence
    wait_shown(page, before)
    assert not live.outside


def test_a_reference_waits_while_the_list_is_scrolled(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Decisions 18 and 19: scrolled, the order and the item in view stay over a
    reference; back at the top, with the voice going on, the order is up to date, and so it
    is after a move with the list still scrolled; a placed event sorts it, the first item in
    view staying where it is."""
    page = signed_in
    book = open_book(page, live, tmp_path)
    listing = page.locator("#figures-list")
    before = book.blocks("f2", "f1", "code2", "code1")
    after = book.blocks("f1", "f2", "code2", "code1")
    move_to(page, book.ref1[0] - 0.3)
    wait_shown(page, before)
    assert scroll_to(page, book.code2[2]) > 0
    at = place_of(page, book.code2[2])
    play(page)
    play_to(page, book.ref1[0] + 0.2)
    frames(page)
    assert shown(page) == before
    assert abs(place_of(page, book.code2[2]) - at) < 2
    # back at the top, the voice going on: the order is up to date
    listing.evaluate("(list) => { list.scrollTop = 0; }")
    wait_shown(page, after)
    pause(page)
    # a move to a later place, the list still scrolled
    move_to(page, book.ref1[0] - 0.3)
    wait_shown(page, before)
    assert scroll_to(page, book.code2[2]) > 0
    move_to(page, book.ref1[0] + 0.2)
    wait_shown(page, after)
    # a placed event while scrolled: the waiting reference counts, the place stays
    move_to(page, book.ref1[0] - 0.3)
    wait_shown(page, before)
    assert scroll_to(page, book.code2[2]) > 0
    at = place_of(page, book.code2[2])
    play(page)
    play_to(page, book.ref1[0] + 0.2)
    frames(page)
    assert shown(page) == before
    wait_shown(page, book.blocks("f3", "f1", "f2", "code2", "code1"))
    pause(page)
    frames(page)
    assert abs(place_of(page, book.code2[2]) - at) < 2
    assert listing.evaluate("(list) => list.scrollTop") > 0
    assert not live.outside


def test_an_item_shown_beside_stays_on_top_over_a_reference(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Decision 20: the listener's choice stays on top, the others sorted below it, until
    the next placed event or a jump."""
    page = signed_in
    book = open_book(page, live, tmp_path)
    move_to(page, book.ref1[0] - 0.3)
    wait_shown(page, book.blocks("f2", "f1", "code2", "code1"))
    beside(page, book.code1[2]).locator(".shown-beside").click()
    wait_shown(page, book.blocks("code1", "f2", "f1", "code2"))
    play(page)
    pause_at(page, book.ref1[0] + 0.2)
    wait_shown(page, book.blocks("code1", "f1", "f2", "code2"))
    assert newest(page) == book.blocks("code1")
    # the next placed event sorts the list as before
    play(page)
    pause_at(page, book.f3[0] + 0.2)
    wait_shown(page, book.blocks("f3", "f1", "f2", "code2", "code1"))
    # and so does a jump
    beside(page, book.code1[2]).locator(".shown-beside").click()
    wait_shown(page, book.blocks("code1", "f3", "f1", "f2", "code2"))
    move_to(page, book.f3[0] + 0.2)
    wait_shown(page, book.blocks("f3", "f1", "f2", "code2", "code1"))
    assert not live.outside


def test_a_reference_passed_while_the_pane_is_minimised_is_on_top_when_it_comes_back(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    book = open_book(page, live, tmp_path)
    move_to(page, book.ref1[0] - 0.3)
    wait_shown(page, book.blocks("f2", "f1", "code2", "code1"))
    assert scroll_to(page, book.code2[2]) > 0  # scrolled, then minimised
    page.locator("#figures .area-minimise").click()
    play(page)
    play_to(page, book.ref1[0] + 0.2)
    pause(page)
    page.locator("#figures .area-restore").click()
    expect(page.locator("#figures-list")).to_be_visible()
    wait_shown(page, book.blocks("f1", "f2", "code2", "code1"))
    assert not live.outside


def test_the_focus_stays_on_an_items_button_when_its_item_moves_to_the_top(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    book = open_book(page, live, tmp_path)
    move_to(page, book.ref1[0] - 1.0)
    wait_shown(page, book.blocks("f2", "f1", "code2", "code1"))
    page.evaluate("() => document.getElementById('audio').play()")
    page.wait_for_function("() => !document.getElementById('audio').paused")
    item_button(page, book.f1[2]).focus()
    wait_shown(page, book.blocks("f1", "f2", "code2", "code1"))
    pause(page)
    expect(item_button(page, book.f1[2])).to_be_focused()
    assert not live.outside


def test_a_reference_to_a_silent_item_gives_no_cue_and_a_click_plays_from_its_placed_event(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Decision 23: the cue of #2340 is for an item the voice passes in silence, not for
    one the text names again; a click on a referenced item plays from where it is placed."""
    page = signed_in
    save_settings(
        JobSettings(skipped_silently=frozenset({Category.FORMULAS})), live.config.config_file
    )
    page.add_init_script(HEAR)
    page.set_viewport_size(LOW)
    # a sentence between the second formula, placed where the voice passes it, and the
    # reference, so the voice can start after the one and before the other
    looking_back = BOOK.replace(b"As Eq. (1)", b"Now we look back.\n\nAs Eq. (1)")
    listen_to(page, live, tmp_path / "formulas.md", looking_back)
    ready(page)
    book = Book(player_data(page)["shows"])
    assert set(book.blocks("f1", "f2", "f3")) <= set(player_data(page)["silent"])
    for cue, found in (("flash", flashes), ("sound", tones)):
        choose(page, cue)
        page.evaluate(WATCH)
        move_to(page, book.ref1[0] - 0.3)
        wait_shown(page, book.blocks("f2", "f1", "code2", "code1"))
        frames(page)
        assert found(page) == []
        play(page)
        play_to(page, book.ref1[0] + 0.2)
        wait_shown(page, book.blocks("f1", "f2", "code2", "code1"))
        frames(page)
        pause(page)
        assert found(page) == []
    # a click on the item plays from its placed event's place
    item_button(page, book.f1[2]).click()
    page.wait_for_function("() => !document.getElementById('audio').paused")
    chunk = book.f1[1]
    data = player_data(page)
    assert re.fullmatch(r"s\d+", data["chunks"][chunk][3])
    page.wait_for_function(
        "(id) => document.querySelector('[aria-current=true]')?.id === id",
        arg=data["chunks"][chunk][3],
    )
    pause(page)
    assert not live.outside
