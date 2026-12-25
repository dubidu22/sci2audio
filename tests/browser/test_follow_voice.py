"""The text stays with the voice (#2457, D-301, spec #2294 decision 13).

While the page follows the voice, the sentence being read is in view: after any jump (the
timeline, the chapter list, a resume), whatever heights the browser guessed for the chapters
it has not laid out yet (`content-visibility`), also with reduced motion; after the pane, the
strip or the window changes, also while paused; and while a note is read that the footnote
strip took out of the text, the sentence holding its mark stands for it. The strip brings the
note being read into view. A scroll of the pane's or the strip's list leaves the following
on; only a scroll that moves the page stops it, and then the listener's place stays.
"""

from __future__ import annotations

import itertools
import re
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Page, expect
from test_figures_pane import frames, many_codes, move_to
from test_footnote_strip import chunks_of, notes_of, wait_reading
from test_view_menu import item, open_menu

from conftest import Live, at_rest, open_side_panel, settled

WIDE = {"width": 1440, "height": 900}
# 0.05 s per character: a chapter's opening sentence is read for some seconds, a line of it
# for well under one
PER_CHARACTER = 1200


def tall_book(count: int = 10) -> bytes:
    """`count` chapters of very different heights, none near the 1200 px the stylesheet lets
    the browser guess for a chapter it has not laid out: many short paragraphs each."""
    parts = []
    for c in range(1, count + 1):
        parts.append(f"# Chapter {c}\n\n")
        parts.append(
            f"Chapter {c} opens with a sentence that is long enough to be read for a while, "
            "so that the place it stands at can be measured before the next one starts.\n\n"
        )
        parts.extend(f"Line {k} of {c}.\n\n" for k in range(1, 6 + 18 * (c % 4)))
    return "".join(parts).encode()


def wordy_book(count: int = 4) -> bytes:
    """Chapters of long paragraphs, which reflow when the text's column changes width."""
    sentence = "This paragraph is long enough to fill several lines of the text column"
    parts = []
    for c in range(1, count + 1):
        parts.append(f"# Part {c}\n\n")
        for k in range(1, 21):
            parts.append(f"{sentence}, number {k} of part {c}, and it goes on a little. " * 3)
            parts.append("\n\n")
    return "".join(parts).encode()


def open_book(
    page: Page,
    live: Live,
    tmp_path: Path,
    data: bytes,
    per_character: int = PER_CHARACTER,
    size: dict[str, int] = WIDE,
) -> None:
    """The Listen page of `data`, made with a voice of `per_character` samples a character."""
    page.set_viewport_size(size)
    live.install_voice()
    live.voice.samples_per_character = per_character
    path = tmp_path / "book.md"
    path.write_bytes(data)
    page.set_input_files("#file", files=[path])
    page.get_by_role("button", name="Open and analyse").click()
    page.wait_for_url(re.compile(r"/documents/[0-9a-f]{16}"))
    expect(page.locator("#summary")).to_be_visible()
    settled(page)
    at_rest(page)
    page.get_by_role("button", name="Make the audiobook").click()
    page.wait_for_url(re.compile(r"/jobs/[0-9a-f]{16}-audio-\d+"))
    expect(page.locator("#result")).to_have_text("Your audiobook is ready", timeout=120_000)
    at_rest(page)
    page.get_by_role("link", name="Listen with the text").click()
    page.wait_for_url(re.compile(r"/listen$"))
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()


# where an element stands (by default the sentence being read), and the visible text area:
# from the window's top to the dock's top, or the strip's while it is pinned above it
# (player.js `dockTop`)
PLACE = """(id) => {
    const now = id
        ? document.getElementById(id) : document.querySelector('#text [aria-current=true]');
    const dock = document.getElementById('dock');
    const strip = document.getElementById('footnotes');
    let foot = dock.classList.contains('pinned') ? dock.getBoundingClientRect().top : innerHeight;
    if (strip?.classList.contains('pinned')) {
        foot = Math.min(foot, strip.getBoundingClientRect().top);
    }
    const box = now ? now.getBoundingClientRect() : null;
    return {
        id: now ? now.id : null, top: box ? box.top : null, bottom: box ? box.bottom : null,
        height: box ? box.height : null, foot, scrollY,
    };
}"""


def place(page: Page, element: str | None = None) -> dict[str, Any]:
    found: dict[str, Any] = page.evaluate(PLACE, element)
    return found


def settle(page: Page, still: int = 40, selector: str | None = None) -> None:
    """Wait until the page, or the box of `selector`, has not scrolled for `still` frames in
    a row."""
    page.evaluate(
        """([wanted, selector]) => new Promise((resolve) => {
            const box = selector ? document.querySelector(selector) : document.scrollingElement;
            let last = box.scrollTop;
            let count = 0;
            const step = () => {
                if (box.scrollTop === last) count++;
                else { count = 0; last = box.scrollTop; }
                if (count >= wanted) resolve();
                else requestAnimationFrame(step);
            };
            requestAnimationFrame(step);
        })""",
        [still, selector],
    )


def assert_in_view(page: Page, element: str | None = None) -> dict[str, Any]:
    found = place(page, element)
    assert found["id"], found
    assert found["height"], found  # drawn, not taken out of the text
    assert found["top"] >= 0, found
    assert found["bottom"] <= found["foot"], found
    return found


def player_data(page: Page, key: str) -> Any:
    return page.evaluate(
        "(key) => JSON.parse(document.getElementById('player-data').textContent)[key]", key
    )


def chapter_starts(page: Page) -> list[float]:
    return [chapter["start"] for chapter in player_data(page, "chapters")]


def marked(page: Page) -> str | None:
    found: str | None = page.evaluate(
        "() => document.querySelector('#text [aria-current=true]')?.id ?? null"
    )
    return found


def wait_marked(page: Page, previous: str | None) -> None:
    page.wait_for_function(
        "(was) => { const now = document.querySelector('#text [aria-current=true]');"
        " return now && now.id !== was; }",
        arg=previous,
    )


def jump(page: Page, time: float) -> None:
    """A move on the timeline that marks another sentence, settled."""
    before = marked(page)
    move_to(page, time)
    wait_marked(page, before)
    settle(page)


def pause(page: Page) -> None:
    page.locator("#play").click()
    expect(page.locator("#play")).to_have_attribute("aria-label", "Play")


def wheel_over(page: Page, selector: str, by: float) -> None:
    """A turn of the wheel over the part of `selector` in the window, near its top."""
    box = page.locator(selector).bounding_box()
    assert box is not None, selector
    window = page.viewport_size
    assert window is not None
    top = max(box["y"], 0)
    bottom = min(box["y"] + box["height"], window["height"])
    assert bottom > top, (selector, box)
    page.mouse.move(box["x"] + box["width"] / 2, top + min(40, (bottom - top) / 2))
    page.mouse.wheel(0, by)
    frames(page)
    frames(page)


# every scroll the page asks for, with the sentence marked then
COUNT_SCROLLS = """() => {
    window.scrolls = [];
    const note = () => window.scrolls.push(
        document.querySelector('#text [aria-current=true]')?.id ?? null);
    for (const [owner, name] of [[window, 'scrollTo'], [window, 'scrollBy'],
            [window, 'scroll'], [Element.prototype, 'scrollIntoView']]) {
        const was = owner[name];
        owner[name] = function (...args) { note(); return was.apply(this, args); };
    }
}"""


def scrolls(page: Page) -> list[str | None]:
    found: list[str | None] = page.evaluate("() => window.scrolls")
    return found


@pytest.mark.parametrize("motion", ["no-preference", "reduce"])
def test_far_timeline_moves_forward_and_back_end_with_the_sentence_in_view(
    signed_in: Page, live: Live, tmp_path: Path, motion: str
) -> None:
    page = signed_in
    page.emulate_media(reduced_motion=motion)  # type: ignore[arg-type]
    open_book(page, live, tmp_path, tall_book())
    starts = chapter_starts(page)
    # far forward, further forward, far back, and forward again: each into a chapter's middle
    for c in (7, 9, 2, 6):
        jump(page, starts[c] + 9.0)
        assert_in_view(page)


def test_the_chapter_list_and_the_resume_end_with_the_sentence_in_view(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, tall_book())
    open_side_panel(page)
    # the chapter list starts the voice at the chapter's long opening sentence
    page.locator(".chapter-button").nth(8).click()
    page.wait_for_function("() => !document.getElementById('audio').paused")
    settle(page)
    found = assert_in_view(page)
    pause(page)
    move_to(page, chapter_starts(page)[6] + 9.0)
    wait_marked(page, found["id"])
    page.wait_for_timeout(1500)  # the move's place is kept by the server
    page.reload()
    at_rest(page)
    page.locator("#resume-continue").click()
    wait_marked(page, None)
    # it plays on from there (#2624): paused, so that the voice is still in this sentence
    page.wait_for_function("() => !document.getElementById('audio').paused")
    pause(page)
    settle(page)
    assert_in_view(page)


def press_g(page: Page) -> None:
    page.locator("body").press("g")
    frames(page)


def test_the_sentence_stays_in_view_when_the_pane_or_the_window_changes_while_paused(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, wordy_book(), per_character=120)
    starts = chapter_starts(page)
    jump(page, (starts[2] + starts[3]) / 2)
    assert_in_view(page)
    page.locator("#play").focus()
    # G shows the pane (a document with nothing for it starts with it minimised): the column
    # narrows and the text above reflows
    press_g(page)
    expect(page.locator("#figures")).not_to_have_class(re.compile(r"\bminimised\b"))
    settle(page)
    assert_in_view(page)
    # the pane's handle, dragged 250 px wider
    handle = page.locator("#figures-handle").bounding_box()
    assert handle is not None
    x, y = handle["x"] + handle["width"] / 2, handle["y"] + handle["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    for step in range(1, 6):
        page.mouse.move(x - 250 * step / 5, y)
    page.mouse.up()
    settle(page)
    assert_in_view(page)
    # Reset layout: the pane minimised again, at its default width
    open_menu(page)
    item(page, "Reset layout").click()
    expect(page.locator("#figures")).to_have_class(re.compile(r"\bminimised\b"))
    settle(page)
    assert_in_view(page)
    # a wider window, and back
    for width in (1920, 1100, 1440):
        page.set_viewport_size({"width": width, "height": 900})
        settle(page)
        assert_in_view(page)
    expect(page.locator("#back-to-reading")).to_be_hidden()


def test_a_listener_who_scrolled_away_keeps_their_place_when_the_layout_changes(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, wordy_book(), per_character=120)
    starts = chapter_starts(page)
    jump(page, (starts[2] + starts[3]) / 2)
    wheel_over(page, "#text", -1500)
    expect(page.locator("#back-to-reading")).to_be_visible()
    settle(page)
    page.evaluate(COUNT_SCROLLS)
    page.locator("#play").focus()
    press_g(page)
    settle(page)
    page.set_viewport_size({"width": 1920, "height": 900})
    settle(page)
    assert scrolls(page) == []
    expect(page.locator("#back-to-reading")).to_be_visible()
    # Back to the reading goes there
    page.locator("#back-to-reading").click()
    settle(page)
    assert_in_view(page)


# a note's mark far down the first chapter, its text at the chapter's end, further down
FAR = b"".join(f"Paragraph {k} stands before the mark.\n\n".encode() for k in range(1, 41))
AFTER = b"".join(f"Paragraph {k} stands after the mark.\n\n".encode() for k in range(1, 41))
MARKED = (
    b"# One\n\n"
    + FAR
    + b"It works.[^a] It goes on.\n\n"
    + AFTER
    + b"[^a]: A short note. With a second sentence that is read for a while.\n\n"
    b"# Two\n\nThe second chapter has one sentence.\n"
)


def mark_sentence(page: Page, note: dict[str, Any]) -> str:
    return str(chunks_of(page)[note["show"][1]][3])


def into_note(page: Page, note: dict[str, Any]) -> float:
    return float(chunks_of(page)[note["first"]][0]) + 0.2


def test_while_a_hidden_note_is_read_the_page_shows_the_sentence_with_its_mark(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, MARKED)
    (note,) = notes_of(page)
    holder = mark_sentence(page, note)
    # a jump into the note's text, which the shown strip took out of the text
    jump(page, into_note(page, note))
    assert place(page)["height"] == 0  # the note's own sentence is not drawn
    assert_in_view(page, holder)
    # a resume there
    move_to(page, 0.0)
    settle(page)
    move_to(page, into_note(page, note))
    page.wait_for_timeout(1500)  # the move's place is kept by the server
    page.reload()
    at_rest(page)
    page.locator("#resume-continue").click()
    wait_marked(page, None)
    # it plays on from there (#2624): paused, so that the voice is still in this sentence
    page.wait_for_function("() => !document.getElementById('audio').paused")
    pause(page)
    settle(page)
    assert_in_view(page, holder)
    # scrolled away, and back to the reading
    wheel_over(page, "#text", -800)
    expect(page.locator("#back-to-reading")).to_be_visible()
    settle(page)
    page.locator("#back-to-reading").click()
    settle(page)
    assert_in_view(page, holder)
    # B minimises the strip: the note is back in the text, and its own sentence comes into view
    page.locator("#play").focus()
    page.locator("body").press("b")
    expect(page.locator("#footnotes")).to_have_class(re.compile(r"\bminimised\b"))
    settle(page)
    assert_in_view(page)
    # and B again: the sentence with the mark stands for it once more
    page.locator("body").press("b")
    settle(page)
    assert_in_view(page, holder)


def test_scrolling_the_pane_s_list_leaves_the_text_following_the_voice(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, many_codes(8))
    # at the end every listing is in the pane, and its list overflows
    total = float(page.locator("#timeline").get_attribute("max") or 0)
    jump(page, total - 0.5)
    pane = page.locator("#figures-list")
    assert pane.evaluate("(list) => list.scrollHeight > list.clientHeight + 100")
    at = page.evaluate("() => scrollY")
    wheel_over(page, "#figures-list", 150)
    assert pane.evaluate("(list) => list.scrollTop") > 0
    expect(page.locator("#back-to-reading")).to_be_hidden()
    assert page.evaluate("() => scrollY") == at
    # the keys on the focused list, to its end and past it
    pane.evaluate("(list) => list.focus({ preventScroll: true })")
    for key in ("PageDown", "End", "PageDown"):
        page.keyboard.press(key)
        frames(page)
    # the keys scroll smoothly
    page.wait_for_function(
        """() => { const list = document.getElementById('figures-list');
            return list.scrollTop + list.clientHeight >= list.scrollHeight - 1; }"""
    )
    settle(page)
    expect(page.locator("#back-to-reading")).to_be_hidden()
    assert page.evaluate("() => scrollY") == at
    # the text still follows: a jump far back is followed
    jump(page, float(chunks_of(page)[0][0]) + 0.1)
    assert_in_view(page)
    # a wheel over the text moves the page, and stops the following
    wheel_over(page, "#text", 300)
    expect(page.locator("#back-to-reading")).to_be_visible()


# four notes after one sentence, each of several lines; the last taller than the strip
GROUP_TEXT = "A note of a few lines, which the strip draws on more than one line of its own."
GROUPED = (
    b"# Paper\n\nIt holds.[^a][^b][^c][^d] Done.\n\n"
    + b"".join(f"Then the text goes on, paragraph {k}.\n\n".encode() for k in range(1, 31))
    + f"[^a]: First. {GROUP_TEXT}\n\n[^b]: Second. {GROUP_TEXT}\n\n"
    f"[^c]: Third. {GROUP_TEXT} {GROUP_TEXT}\n\n[^d]: Fourth. {(GROUP_TEXT + ' ') * 14}\n".encode()
)

LIST_PLACE = """(block) => {
    const list = document.getElementById('footnotes-list');
    const box = list.getBoundingClientRect();
    const top = box.top + list.clientTop;
    const item = list.querySelector(`li[data-block='${block}']`).getBoundingClientRect();
    return {top, bottom: top + list.clientHeight, itemTop: item.top, itemBottom: item.bottom,
            scrollTop: list.scrollTop};
}"""


def in_list(page: Page, block: int) -> dict[str, float]:
    found: dict[str, float] = page.evaluate(LIST_PLACE, block)
    return found


def whole_in_list(page: Page, block: int) -> None:
    found = in_list(page, block)
    assert found["itemTop"] >= found["top"] - 0.5, found
    assert found["itemBottom"] <= found["bottom"] + 0.5, found


def test_the_strip_brings_the_note_being_read_into_view(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, GROUPED)
    notes = notes_of(page)
    assert len({note["show"][1] for note in notes}) == 1  # one group
    # the third note, below the list's end at first
    third = notes[2]
    jump(page, into_note(page, third))
    wait_reading(page, [third["block"]])
    frames(page)
    whole_in_list(page, third["block"])
    # the fourth, taller than the list: its start shows
    fourth = notes[3]
    jump(page, into_note(page, fourth))
    wait_reading(page, [fourth["block"]])
    frames(page)
    found = in_list(page, fourth["block"])
    assert found["itemBottom"] - found["itemTop"] > found["bottom"] - found["top"], found
    assert abs(found["itemTop"] - found["top"]) <= 4, found
    # the listener scrolls the list while the second note is read: the text follows on, and
    # the list is left where they put it while the voice reads on into the group's next note
    second = notes[1]
    jump(page, into_note(page, second))
    wait_reading(page, [second["block"]])
    wheel_over(page, "#footnotes-list", 2000)
    # Linux WebKit scrolls the list by the wheel over several frames: read at once, the place
    # was 254 to 257 px in four nightlies, and the list then stood at its end, 421 px (#2518)
    settle(page, selector="#footnotes-list")
    expect(page.locator("#back-to-reading")).to_be_hidden()
    put = in_list(page, second["block"])["scrollTop"]
    assert put > 0
    page.locator("#play").click()
    wait_reading(page, [third["block"]], timeout=20_000)
    pause(page)
    assert in_list(page, second["block"])["scrollTop"] == put
    # a jump lets the list follow the voice again
    jump(page, into_note(page, second))
    wait_reading(page, [second["block"]])
    frames(page)
    whole_in_list(page, second["block"])


def test_the_usual_step_from_sentence_to_sentence_scrolls_once_and_never_back(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, tall_book(3))
    # past chapter 2's long opening sentence, among its short lines
    jump(page, chapter_starts(page)[1] + 9.0)
    page.evaluate(COUNT_SCROLLS)
    page.evaluate(
        """() => {
            window.places = [];
            const step = () => { window.places.push(scrollY); requestAnimationFrame(step); };
            requestAnimationFrame(step);
        }"""
    )
    page.locator("#play").click()
    page.wait_for_function("() => window.scrolls.length >= 2", timeout=30_000)
    pause(page)
    settle(page)
    asked = scrolls(page)
    assert len(asked) == len(set(asked)), asked  # one scroll per sentence
    places: list[float] = page.evaluate("() => window.places")
    assert all(b >= a for a, b in itertools.pairwise(places)), places  # never back
    assert_in_view(page)
