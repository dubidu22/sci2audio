"""Skip footnotes kept for every document, and the sentence keys stepping over a skipped
note (#2308, spec #2294 decisions 11 and 12).

A change of the switch, by pointer or key S, is kept in an HttpOnly, SameSite=Strict cookie
through `PUT /api/v1/player/skip-footnotes`; every Listen page is drawn by the server in
that state. With it on, next and previous sentence, by key or by the dock's buttons, never
land in a note's text: Next from the hint goes to the first sentence after the note, and
Previous from that sentence back to the hint.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from playwright.sync_api import Page, Route, expect
from test_focus import nobody_focused
from test_footnote_strip import chunks_of, notes_of, open_notes
from test_player import listen_to, paused
from test_skip_footnotes import CHAPTER_END, book_time, skip_switch

from conftest import Live, at_rest, check_axe
from sci2audio.web.i18n import SKIP_NOTES_COOKIE

ROUTE = "/api/v1/player/skip-footnotes"
PLAYER = re.compile(r".*/static/player\.js$")


def kept(page: Page) -> str | None:
    """The cookie's value, after checking it is the page's own and out of its scripts' reach."""
    for cookie in page.context.cookies():
        if cookie["name"] == SKIP_NOTES_COOKIE:
            assert cookie["httpOnly"] is True
            assert cookie["sameSite"] == "Strict"
            return cookie["value"]
    return None


def is_kept(response: Any) -> bool:
    return bool(response.url.endswith(ROUTE))


def watch_puts(page: Page) -> list[str]:
    """Every state the page asks to keep from now on, as its request body."""
    sent: list[str] = []
    page.on(
        "request",
        lambda request: (
            sent.append(request.post_data or "") if request.url.endswith(ROUTE) else None
        ),
    )
    return sent


def held_back(route: Route) -> None:
    """player.js held back: the page as the server draws it, before any script runs."""
    route.fulfill(status=200, content_type="text/javascript", body="")


def reload(page: Page) -> None:
    page.reload()
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()


def test_the_switch_is_kept_for_every_document_and_drawn_by_the_server(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 11: a second Listen page opens with the switch on; the server draws it
    so, before any script runs, and the page writes nothing by itself."""
    page = signed_in
    open_notes(page, live, tmp_path)
    first = page.url
    assert kept(page) is None  # opening the page keeps nothing
    switch = skip_switch(page)
    expect(switch).not_to_be_checked()
    with page.expect_response(is_kept) as answer:
        switch.click()
    assert answer.value.status == 200
    assert answer.value.request.post_data_json == {"skip": True}
    assert kept(page) == "on"
    # another document's Listen page
    page.goto(live.url + "/")
    at_rest(page)
    listen_to(page, live, tmp_path / "chapters.md", CHAPTER_END)
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    second = page.url
    assert second != first
    expect(skip_switch(page)).to_be_checked()
    # as the server draws it, with no script to flip it
    page.route(PLAYER, held_back)
    page.goto(first)
    at_rest(page)
    assert page.locator("#skip-notes").is_checked()
    page.unroute(PLAYER)
    sent = watch_puts(page)
    reload(page)
    expect(skip_switch(page)).to_be_checked()
    expect(page.locator("#message")).to_have_text("")  # nothing said on opening
    # the key S keeps it as well, off as on
    nobody_focused(page)
    with page.expect_response(is_kept):
        page.keyboard.press("s")
    expect(skip_switch(page)).not_to_be_checked()
    assert sent == ['{"skip":false}']
    assert kept(page) == "off"
    page.goto(second)
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    expect(skip_switch(page)).not_to_be_checked()
    assert sent == ['{"skip":false}']  # opening a page writes nothing
    assert not live.outside


def test_a_kept_switch_skips_from_the_start_and_passes_axe(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """The kept state is the player's state too, not only the switch's look; axe passes
    with it drawn on, in light, dark and German, at 1024 and 1440 px."""
    page = signed_in
    open_notes(page, live, tmp_path)
    with page.expect_response(is_kept):
        skip_switch(page).click()
    reload(page)
    a, _b, _c = notes_of(page)
    chunks = chunks_of(page)
    # paused in the first note's text: a jump on the timeline into it is skipped
    page.locator("#text .s", has_text="It works.").click()
    page.locator("#play").click()
    expect(page.locator("#play")).to_have_attribute("aria-label", "Play")
    page.evaluate(
        """(time) => {
            const line = document.getElementById('timeline');
            line.value = String(time);
            line.dispatchEvent(new Event('change'));
        }""",
        chunks[a["first"]][0] + 0.05,
    )
    page.wait_for_function(
        "(end) => Math.abs(document.getElementById('audio').currentTime - end) < 0.002",
        arg=chunks[a["last"]][1],
    )
    assert abs(book_time(page) - chunks[a["last"]][1]) < 0.002
    for width in (1024, 1440):
        page.set_viewport_size({"width": width, "height": 800})
        check_axe(page, f"listen with Skip footnotes kept on, {width} px")
    page.set_extra_http_headers({"Accept-Language": "de"})
    reload(page)
    expect(page.get_by_role("switch", name="Fußnoten überspringen")).to_be_checked()
    for width in (1024, 1440):
        page.set_viewport_size({"width": width, "height": 800})
        check_axe(page, f"listen with Fußnoten überspringen kept on, {width} px")
    page.set_extra_http_headers({})
    assert not live.outside


def at(page: Page, chunk: int) -> None:
    """The player stands, paused, at the start of chunk `chunk`, and marks its element."""
    chunks = chunks_of(page)
    page.wait_for_function(
        """([id, start]) => {
            const data = JSON.parse(document.getElementById('player-data').textContent);
            const audio = document.getElementById('audio');
            if (!audio.getAttribute('src') || audio.seeking) return false;
            const file = decodeURIComponent(audio.getAttribute('src').split('/').pop());
            const time = audio.currentTime + data.chapters.find((c) => c.file === file).offset;
            return Math.abs(time - start) < 0.002
                && document.getElementById(id).classList.contains('now');
        }""",
        arg=[chunks[chunk][3], chunks[chunk][0]],
    )
    page.wait_for_timeout(150)  # a skip would move it within a frame
    assert abs(book_time(page) - chunks[chunk][0]) < 0.002, (chunk, book_time(page))
    expect(page.locator(f"#{chunks[chunk][3]}")).to_have_class(re.compile(r"\bnow\b"))
    assert paused(page)


def start_paused(page: Page, words: str) -> int:
    """A click on the sentence holding `words`, as a person's, with the audio kept from
    starting: the fake voice's chunks last a few ms, so a moment of play passes several.
    The chunk the click went to."""
    audio = page.locator("#audio")
    audio.evaluate("(audio) => { audio.play = () => Promise.resolve(); }")
    sentence = page.locator("#text .s", has_text=words).first
    chunk = int(str(sentence.get_attribute("data-chunk")))
    sentence.click()
    at(page, chunk)  # the seek is done: nothing calls play any more
    audio.evaluate("(audio) => { delete audio.play; }")
    return chunk


def test_with_skip_on_the_sentence_keys_and_the_dock_s_buttons_step_over_each_note(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 12. "It works." has one note; "It holds." two, one after the other."""
    page = signed_in
    open_notes(page, live, tmp_path)
    a, b, c = notes_of(page)
    holds = a["last"] + 1
    done = c["last"] + 1
    skip_switch(page).click()
    works = start_paused(page, "It works.")
    assert (works + 1, b["hint"] - 1, c["hint"]) == (a["hint"], holds, b["last"] + 1)
    nobody_focused(page)
    page.keyboard.press("ArrowRight")
    at(page, a["hint"])
    page.keyboard.press("ArrowRight")  # past the note: the first sentence after it
    at(page, holds)
    page.keyboard.press("ArrowLeft")  # and back to the hint
    at(page, a["hint"])
    page.locator("#next-sentence").click()
    at(page, holds)
    page.locator("#next-sentence").click()
    at(page, b["hint"])
    page.locator("#next-sentence").click()  # past the second note, to the third's hint
    at(page, c["hint"])
    page.locator("#next-sentence").click()
    at(page, done)
    page.locator("#previous-sentence").click()
    at(page, c["hint"])
    page.locator("#previous-sentence").click()
    at(page, b["hint"])
    nobody_focused(page)
    page.keyboard.press("ArrowLeft")
    at(page, holds)
    page.keyboard.press("ArrowLeft")
    at(page, a["hint"])
    assert not live.outside


def test_with_skip_off_the_sentence_keys_step_through_each_note_as_before(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_notes(page, live, tmp_path)
    a, b, _c = notes_of(page)
    start_paused(page, "It works.")
    nobody_focused(page)
    page.keyboard.press("ArrowRight")
    at(page, a["hint"])
    page.keyboard.press("ArrowRight")
    at(page, a["first"])
    page.keyboard.press("ArrowRight")
    at(page, a["last"] + 1)
    page.keyboard.press("ArrowLeft")
    at(page, a["last"])
    page.locator("#next-sentence").click()
    page.locator("#next-sentence").click()
    at(page, b["hint"])
    page.locator("#next-sentence").click()
    at(page, b["first"])
    page.locator("#next-sentence").click()
    at(page, b["last"])
    page.locator("#previous-sentence").click()
    at(page, b["first"])
    assert not live.outside


def test_a_note_chosen_by_a_click_is_stepped_through_and_the_next_is_skipped(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """A click on a note's sentence plays that note in full (#2307's decision): the
    sentence keys step through it while the player is in it, and skip the next note. The
    text shows the note's sentence while the footnote strip is minimised (#2311, spec #2294
    decision 15)."""
    page = signed_in
    open_notes(page, live, tmp_path)
    _a, b, c = notes_of(page)
    assert b["first"] < b["last"]  # "Second note. With two sentences."
    skip_switch(page).click()
    page.locator("#footnotes .area-minimise").click()
    assert start_paused(page, "Second note.") == b["first"]
    nobody_focused(page)
    page.keyboard.press("ArrowRight")
    at(page, b["last"])  # still in the chosen note
    page.keyboard.press("ArrowLeft")
    at(page, b["first"])
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    at(page, c["hint"])  # out of it
    page.keyboard.press("ArrowRight")
    at(page, c["last"] + 1)  # the next note is skipped
    page.keyboard.press("ArrowLeft")
    page.keyboard.press("ArrowLeft")
    at(page, b["hint"])  # and the chosen one too, once left
    assert not live.outside
