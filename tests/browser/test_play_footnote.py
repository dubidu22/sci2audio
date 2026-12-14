"""Play this footnote (#2315, spec #2294 decisions 3, 12, 14 and 15).

With Skip footnotes on, each read note in the footnote strip has a button that plays that
note's text, not its hint, and then goes back to the time the listener was at and plays on;
any move by the listener while the note plays cancels the return. While the strip is
minimised, a click on a note's sentence in the text does the same. The times are the
player's own: a sampler keeps where the voice stood on every frame (`WATCH`).
"""

from __future__ import annotations

import itertools
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Locator, Page, expect
from test_figures_pane import frames, move_to
from test_focus import nobody_focused
from test_footnote_strip import (
    LISTEN,
    LONG,
    NOTED,
    TEXTS,
    WIDE,
    box,
    chunks_of,
    notes_of,
    open_notes,
    unfound_note,
    wait_reading,
    wait_shown,
)
from test_left_out_notes import listen_without_notes
from test_player import paused
from test_skip_footnotes import (
    assert_played,
    assert_skipped,
    book_seeks,
    book_time,
    mark_of,
    marks,
    shared_hint,
    skip_switch,
    wait_marked,
    watch,
)

from conftest import Live, at_rest, check_axe

# a note in the first chapter, and one in the second
TWO_CHAPTERS = (
    b"# One\n\nIt works.[^a] It goes on.\n\n[^a]: A short note.\n\n"
    b"# Two\n\nThe second begins. And goes on.[^b] " + LONG + b"\n\n[^b]: Another note.\n"
)


def play_button(page: Page, note: dict[str, Any]) -> Locator:
    return page.locator(f"#footnotes-list > li[data-block='{note['block']}']").get_by_role(
        "button", name=re.compile("^(Play this footnote|Diese Fußnote abspielen)$")
    )


def open_skipping(
    page: Page, live: Live, tmp_path: Path, name: str = "notes.md", data: bytes = NOTED
) -> list[dict[str, Any]]:
    """The Listen page, paused, with Skip footnotes on; the notes' records."""
    open_notes(page, live, tmp_path, name, data)
    skip_switch(page).click()
    return notes_of(page)


def stand_at(page: Page, time: float) -> None:
    """The listener's place: the paused player at `time`."""
    move_to(page, time)
    page.wait_for_function(
        """(time) => {
            const data = JSON.parse(document.getElementById('player-data').textContent);
            const audio = document.getElementById('audio');
            const src = audio.getAttribute('src');
            if (!src || audio.seeking || audio.readyState < 1) return false;
            const file = decodeURIComponent(src.split('/').pop());
            const at = audio.currentTime + data.chapters.find((c) => c.file === file).offset;
            return Math.abs(at - time) < 0.01;
        }""",
        arg=time,
    )
    assert paused(page)


def wait_back(page: Page, place: float) -> None:
    """The voice read on past `place` after the last time it stood elsewhere."""
    page.wait_for_function(
        """(place) => {
            const at = window.times[window.times.length - 1];
            return at > place + 0.2 && at < place + 5;
        }""",
        arg=place,
        timeout=60_000,
    )


def wait_in_text(page: Page, note: dict[str, Any], into: float = 0.1) -> None:
    """The voice stood `into` the note's text, not only its mark."""
    start, end = chunks_of(page)[note["first"]][0], chunks_of(page)[note["last"]][1]
    page.wait_for_function(
        "([from, to]) => window.times.some((t) => t > from && t < to)", arg=[start + into, end]
    )


def pause(page: Page) -> None:
    page.locator("#play").click()
    expect(page.locator("#play")).to_have_attribute("aria-label", "Play")


def times(page: Page) -> list[float]:
    found: list[float] = page.evaluate("() => window.times")
    return found


def assert_text_then_place(page: Page, note: dict[str, Any], place: float) -> None:
    """The voice read the note's text from its first text chunk to its end, nothing of its
    hint, then went back to `place` and on from there."""
    chunks = chunks_of(page)
    start, end = chunks[note["first"]][0], chunks[note["last"]][1]
    heard = times(page)
    inside = [t for t in heard if start - 0.002 <= t < end]
    assert inside, (start, end)
    assert inside[0] < start + 0.3
    assert inside[-1] > end - 0.3
    # a frame, or a `timeupdate` of a loaded machine, past its end at most
    elsewhere = [t for t in heard if not (start - 0.002 <= t < end + 0.4 or t >= place - 0.01)]
    assert not elsewhere, (elsewhere, start, end, place)
    back = next(n for n, t in enumerate(heard) if t >= place - 0.01)
    assert heard[back] < place + 0.3
    assert all(t >= place - 0.01 for t in heard[back:])
    assert any(abs(at - place) < 0.01 for at in book_seeks(page))


def test_each_read_note_has_the_button_only_with_skip_footnotes_on(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 12; switched by the switch and by the key S, with the focus kept in the
    strip when it goes with the button that had it."""
    page = signed_in
    open_notes(page, live, tmp_path)
    _a, b, c = notes_of(page)
    move_to(page, b["show"][0] + 0.001)
    wait_shown(page, [b["block"], c["block"]])
    for note in (b, c):
        expect(play_button(page, note)).to_have_count(0)  # hidden: no name, no Tab stop
    skip_switch(page).click()
    for note in (b, c):
        expect(play_button(page, note)).to_be_visible()
        expect(play_button(page, note)).to_be_enabled()
    expect(page.locator("#footnotes-list > li:not([hidden])")).to_have_text(TEXTS[1:])
    play_button(page, b).focus()
    page.keyboard.press("s")
    expect(play_button(page, b)).to_have_count(0)
    expect(page.locator("#footnotes-list")).to_be_focused()
    assert not live.outside


def test_a_note_left_out_on_prepare_has_no_button(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 14: nothing of it is in the audio."""
    page = signed_in
    listen_without_notes(page, live, tmp_path / "notes.md", NOTED)
    _a, b, c = notes_of(page)
    skip_switch(page).click()
    move_to(page, b["show"][0] + 0.001)
    wait_shown(page, [b["block"], c["block"]])
    expect(page.locator("#footnotes-list button")).to_have_count(0)
    assert not live.outside


def test_it_plays_the_note_s_text_and_goes_on_at_the_listener_s_place(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 12: from a pause far after the note, and again while the voice reads;
    the strip shows and marks the note, then the place's own notes again, and the focus
    stays in it."""
    page = signed_in
    a, b, c = open_skipping(page, live, tmp_path)
    chunks = chunks_of(page)
    sentence = page.locator("#text .s", has_text="paragraph 12,")
    place = chunks[int(sentence.get_attribute("data-chunk") or -1)][0] + 0.5
    stand_at(page, place)
    wait_shown(page, [b["block"], c["block"]])
    page.locator("#footnotes-back").click()
    wait_shown(page, [a["block"]])
    watch(page)
    play_button(page, a).click()
    wait_reading(page, [a["block"]])
    wait_shown(page, [a["block"]])
    wait_back(page, place)
    assert not paused(page)
    expect(sentence).to_have_class(re.compile(r"\bnow\b"))
    wait_shown(page, [b["block"], c["block"]])
    wait_reading(page, [])
    expect(page.locator("#footnotes-list")).to_be_focused()
    pause(page)
    assert_text_then_place(page, a, place)
    # while the voice reads: the place is where the voice stood at the press
    stand_at(page, place)
    page.locator("#play").click()
    expect(page.locator("#play")).to_have_attribute("aria-label", "Pause")
    watch(page)
    wait_back(page, place)
    play_button(page, b).press("Enter")
    wait_reading(page, [b["block"]])
    wait_in_text(page, b)
    wait_back(page, place)
    expect(play_button(page, b)).to_be_focused()  # the place's own notes: the button stayed
    pause(page)
    assert_played(page, b)
    after = chunks[b["last"]][1] + 1
    stood = list(itertools.takewhile(lambda t: t > after, times(page)))[-1]  # at the press
    (back,) = {at for at in book_seeks(page) if at > after}  # one move, seen by each `watch`
    assert stood - 0.01 <= back < stood + 0.5
    # the note is skipped again when the voice comes to it
    watch(page)
    page.locator("#text .s", has_text="It holds.").click()
    wait_marked(page, mark_of(page, "Done."))
    pause(page)
    assert_skipped(page, b)
    assert not live.outside


def test_a_note_of_another_chapter_s_file_returns_to_the_listener_s_chapter(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Each chapter is a file of its own: the note's file is loaded, then the place's again.
    While the note plays, the position kept for the next start is the listener's place, not
    the note's."""
    page = signed_in
    a, _b = open_skipping(page, live, tmp_path, "chapters.md", TWO_CHAPTERS)
    chunks = chunks_of(page)
    sentence = page.locator("#text .s", has_text="paragraph 2,")
    place = chunks[int(sentence.get_attribute("data-chunk") or -1)][0] + 0.4
    kept: list[dict[str, Any]] = []
    page.on(
        "request",
        lambda request: (
            kept.append(json.loads(request.post_data or "{}"))
            if request.method == "POST" and request.url.endswith("/position")
            else None
        ),
    )
    stand_at(page, place)
    expect(page.locator("#now")).to_contain_text("Chapter 2 of 2")
    page.locator(f"#text .note-mark[data-note='{a['block']}']").first.click()
    wait_shown(page, [a["block"]])
    watch(page)
    play_button(page, a).click()
    expect(page.locator("#now")).to_contain_text("Chapter 1 of 2")
    wait_in_text(page, a)
    pause(page)  # a pause in the note is no move, and keeps the position at once
    page.wait_for_timeout(300)
    assert chunks[a["first"]][0] < book_time(page) < place
    page.locator("#play").click()
    wait_back(page, place)
    expect(page.locator("#now")).to_contain_text("Chapter 2 of 2")
    pause(page)
    assert_text_then_place(page, a, place)
    assert kept
    assert all(at["chapter"] == 1 and at["time"] >= place - 0.01 for at in kept), kept
    assert not live.outside


def seek(page: Page) -> str:
    """The timeline: the pointer's move, to a paragraph after the notes."""
    sentence = page.locator("#text .s", has_text="paragraph 2,")
    move_to(page, chunks_of(page)[int(sentence.get_attribute("data-chunk") or -1)][0] + 0.001)
    return "paragraph 3,"


def timeline_key(page: Page) -> str:
    """The timeline's key for 30 s on: past the note, and long before the place."""
    page.locator("#timeline").focus()
    page.keyboard.press("PageUp")
    return ""


def sentence_key(page: Page) -> str:
    """The next sentence: the second one of the note."""
    nobody_focused(page)
    page.keyboard.press("ArrowRight")
    return "Done."


def click_on_a_sentence(page: Page) -> str:
    page.locator("#text .s", has_text="paragraph 1,").click()
    return "paragraph 2,"


def chapter_key(page: Page) -> str:
    """The book has one chapter: the key goes to its start."""
    nobody_focused(page)
    page.keyboard.press("Shift+ArrowLeft")
    return "It holds."


@pytest.mark.parametrize(
    "move",
    [seek, timeline_key, sentence_key, click_on_a_sentence, chapter_key],
    ids=lambda move: str(move.__name__),
)
def test_a_move_while_the_note_plays_cancels_the_return(
    signed_in: Page, live: Live, tmp_path: Path, move: Callable[[Page], str]
) -> None:
    """The voice reads on from the move, past the note's end, and never goes back."""
    page = signed_in
    _a, b, _c = open_skipping(page, live, tmp_path)
    chunks = chunks_of(page)
    sentence = page.locator("#text .s", has_text="paragraph 25,")
    place = chunks[int(sentence.get_attribute("data-chunk") or -1)][0] + 0.5
    stand_at(page, place)
    watch(page)
    play_button(page, b).click()
    wait_reading(page, [b["block"]])
    wait_in_text(page, b)
    words = move(page)
    page.evaluate("() => { window.seeks = []; window.times = []; }")
    if words:
        wait_marked(page, mark_of(page, words))
    page.wait_for_function(
        "(end) => window.times.filter((t) => t > end + 0.1).length > 30",
        arg=chunks[b["last"]][1],
        timeout=60_000,
    )
    pause(page)
    assert not any(abs(at - place) < 0.01 for at in book_seeks(page))
    assert book_time(page) < place
    assert not live.outside


def test_another_note_s_button_while_one_plays_still_returns_to_the_listener_s_place(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Asking for the next note is no move away: the place is the one before the first. A text
    the listener scrolled away from the reading is left where it is."""
    page = signed_in
    _a, b, c = open_skipping(page, live, tmp_path)
    chunks = chunks_of(page)
    sentence = page.locator("#text .s", has_text="paragraph 12,")
    place = chunks[int(sentence.get_attribute("data-chunk") or -1)][0] + 0.5
    stand_at(page, place)
    page.evaluate("() => window.dispatchEvent(new WheelEvent('wheel'))")
    expect(page.locator("#back-to-reading")).to_be_visible()
    watch(page)
    play_button(page, b).click()
    wait_reading(page, [b["block"]])
    play_button(page, c).click()
    wait_reading(page, [c["block"]])
    wait_back(page, place)
    expect(page.locator("#back-to-reading")).to_be_visible()
    pause(page)
    assert_played(page, c)
    assert any(abs(at - place) < 0.01 for at in book_seeks(page))
    assert not live.outside


def test_a_pause_and_the_switch_are_no_move_and_the_return_keeps_the_pause(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Skip footnotes off lets the note play out, and on again passes the rest of it at
    once, as it does any note's text: the player stands paused at the listener's place."""
    page = signed_in
    _a, b, _c = open_skipping(page, live, tmp_path)
    chunks = chunks_of(page)
    sentence = page.locator("#text .s", has_text="paragraph 12,")
    place = chunks[int(sentence.get_attribute("data-chunk") or -1)][0] + 0.5
    stand_at(page, place)
    watch(page)
    play_button(page, b).click()
    wait_in_text(page, b)
    pause(page)
    assert chunks[b["first"]][0] < book_time(page) < chunks[b["last"]][1]
    nobody_focused(page)
    page.keyboard.press("s")
    frames(page)
    assert book_time(page) < chunks[b["last"]][1]  # nothing moves
    page.keyboard.press("s")
    expect(sentence).to_have_class(re.compile(r"\bnow\b"))
    page.wait_for_timeout(300)
    assert paused(page)
    assert abs(book_time(page) - place) < 0.01
    assert not live.outside


def test_with_the_strip_minimised_a_click_on_a_note_s_sentence_plays_it_and_returns(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """The text shows the note while the strip is minimised (spec decision 15). Any of its
    sentences plays the note from its start; a click on a sentence of it while it plays is a
    move, which cancels the return."""
    page = signed_in
    _a, b, _c = open_skipping(page, live, tmp_path)
    chunks = chunks_of(page)
    page.locator("#footnotes .area-minimise").click()
    sentence = page.locator("#text .s", has_text="paragraph 12,")
    place = chunks[int(sentence.get_attribute("data-chunk") or -1)][0] + 0.5
    stand_at(page, place)
    watch(page)
    second = page.locator(f"#{chunks[b['last']][3]}")
    expect(second).to_have_text("With two sentences.")
    second.click()
    wait_back(page, place)
    expect(sentence).to_have_class(re.compile(r"\bnow\b"))
    pause(page)
    assert_text_then_place(page, b, place)
    # and again, with a click on the note's other sentence while it plays
    stand_at(page, place)
    watch(page)
    page.locator("#text .s", has_text="Second note.").click()
    expect(page.locator("#text .s", has_text="Second note.")).to_have_class(re.compile(r"\bnow\b"))
    second.click()
    wait_marked(page, mark_of(page, "Done."))
    pause(page)
    assert not any(abs(at - place) < 0.01 for at in book_seeks(page))
    # with Skip footnotes off, a click plays from the sentence and goes on, as before
    nobody_focused(page)
    page.keyboard.press("s")
    stand_at(page, place)
    watch(page)
    second.click()
    wait_marked(page, mark_of(page, "Done."))
    pause(page)
    start = chunks[b["last"]][0]
    assert all(t >= start - 0.01 for t in times(page))
    assert not any(abs(at - place) < 0.01 for at in book_seeks(page))
    assert not live.outside


def test_after_the_book_s_end_the_note_plays_and_the_book_is_at_its_end_again(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """The last chunk of the file is the note's own: the audio ends with it. There is nothing
    to play on at the book's end, and it never starts again from the beginning."""
    page = signed_in
    (only,) = open_skipping(page, live, tmp_path, "unfound.pdf", unfound_note())
    chunks = chunks_of(page)
    assert only["last"] == len(chunks) - 1
    page.locator(f"#{chunks[only['hint'] - 1][3]}").click()
    ended = "() => document.getElementById('audio').ended"
    page.wait_for_function(ended, timeout=60_000)
    end = book_time(page)
    watch(page)
    play_button(page, only).click()
    wait_reading(page, [only["block"]])
    wait_in_text(page, only)
    page.wait_for_function(ended, timeout=60_000)
    page.wait_for_timeout(500)
    assert page.evaluate(ended)
    assert abs(book_time(page) - end) < 0.05
    assert_played(page, only)
    assert min(times(page)) >= chunks[only["first"]][0] - 0.002
    assert not live.outside


def test_a_hint_read_together_with_the_first_sentence_is_played_with_it(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 3: an older audiobook's shared chunk is the note's first text chunk."""
    page = signed_in
    open_notes(page, live, tmp_path)
    page.route(LISTEN, shared_hint)
    page.reload()
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    _a, b, _c = notes_of(page)
    assert b["shared"]
    chunks = chunks_of(page)
    skip_switch(page).click()
    sentence = page.locator("#text .s", has_text="paragraph 12,")
    place = chunks[int(sentence.get_attribute("data-chunk") or -1)][0] + 0.5
    stand_at(page, place)
    watch(page)
    play_button(page, b).click()
    wait_back(page, place)
    pause(page)
    assert_text_then_place(page, b, place)
    assert chunks[b["last"]][3] in marks(page)
    page.unroute(LISTEN)
    assert not live.outside


def test_the_button_passes_axe_in_light_dark_and_german(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """At 1024 and 1440 px, with room of its own beside the note's words."""
    page = signed_in
    _a, b, c = open_skipping(page, live, tmp_path)
    for language, name in (("en", "Play this footnote"), ("de", "Diese Fußnote abspielen")):
        if language == "de":
            page.set_extra_http_headers({"Accept-Language": "de"})
            page.reload()
            at_rest(page)
        for width in (1024, 1440):
            page.set_viewport_size({"width": width, "height": 800})
            frames(page)
            move_to(page, b["show"][0] + 0.001)
            wait_shown(page, [b["block"], c["block"]])
            expect(play_button(page, b)).to_have_accessible_name(name)
            check_axe(page, f"listen, {name}, {width}")
            assert not page.evaluate("() => document.documentElement.scrollWidth > innerWidth")
            for note in (b, c):
                item = f"#footnotes-list > li[data-block='{note['block']}']"
                button, item_box = box(page, f"{item} button"), box(page, item)
                assert min(button["width"], button["height"]) >= 24
                assert button["x"] + button["width"] <= item_box["x"] + item_box["width"] + 1
                words = page.evaluate(
                    """(item) => {
                        const range = document.createRange();
                        range.selectNodeContents(document.querySelector(item + ' p'));
                        return range.getBoundingClientRect().right;
                    }""",
                    item,
                )
                assert words <= button["x"]
    page.set_extra_http_headers({})
    page.set_viewport_size(WIDE)
    assert not live.outside
