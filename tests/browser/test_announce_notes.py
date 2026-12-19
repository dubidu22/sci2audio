"""A skipped footnote offered to screen readers (#2316, spec #2294 decisions 24 and 25).

With the Announce switch of the Settings page on, the polite region `#reading` gets each
sentence as the voice reads it (#388). Where Skip footnotes moves past a note's text, the
region gets the note's number and text at that moment, "Footnote 1: A short note.". With
Announce off no region exists, and the footnote strip never is one. A sentence marked while
the audio is paused is told when the audio starts from there (#2462).
"""

from __future__ import annotations

import contextlib
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pdf_maker
import pytest
from pdf_maker import Rect, Text, make_pdf
from playwright.sync_api import Error, Page, Route, expect
from test_area_keys import open_both
from test_figures_pane import item_button, move_to, shows
from test_focus import nobody_focused
from test_footnote_strip import NOTED, chunks_of, notes_of, open_notes, unfound_note
from test_play_footnote import play_button
from test_player import paused
from test_skip_footnotes import mark_of, shared_hint, skip_switch, wait_marked, watch

from conftest import Live, check_axe, saving

# what comes into the region, in order: with `aria-atomic` unset, a screen reader speaks the
# nodes added; and what the region holds after each addition
LISTEN = """() => {
    window.said = [];
    window.held = [];
    window.hearing?.disconnect();
    const region = document.getElementById('reading');
    window.hearing = new MutationObserver((records) => {
        for (const record of records) {
            for (const node of record.addedNodes) {
                if (node.textContent.trim()) window.said.push(node.textContent.trim());
            }
        }
        window.held.push(region.textContent.trim());
    });
    window.hearing.observe(region, {childList: true});
}"""

ROUTE = "/api/v1/player/skip-footnotes"
SKIPPED = ["Footnote 1: A short note.", "Footnote 2: Second note. With two sentences."]


def announcing(page: Page, live: Live, value: str = "on") -> None:
    """The Listen page that is open, with the Announce switch set."""
    page.goto(f"{live.url}/appearance?announce={value}&back={page.url.removeprefix(live.url)}")
    expect(page.locator("#timeline")).to_be_enabled()


def said(page: Page) -> list[str]:
    found: list[str] = page.evaluate("() => window.said")
    return found


def skipping(page: Page) -> None:
    """Skip footnotes switched on and kept: a reload before the server answers the PUT draws
    the switch off again (#2480)."""
    if not skip_switch(page).is_checked():
        with saving(page, ROUTE):
            skip_switch(page).click()


def play_over(page: Page, first: str, last: str) -> None:
    """Play from the sentence `first` until `last` is read, then pause."""
    page.locator("#text .s", has_text=first).first.click()
    wait_marked(page, mark_of(page, last))
    page.locator("#play").click()
    expect(page.locator("#play")).to_have_attribute("aria-label", "Play")


def test_a_skipped_note_s_number_and_text_reach_the_region_at_the_skip(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Each note between its hint and the sentence after it, in reading order, and still in
    the region when that sentence comes, so it is not lost before it is spoken; once only,
    also not at the hint, whose sentence on the page is the note's first; and none where the
    voice reads the note itself."""
    page = signed_in
    open_notes(page, live, tmp_path)
    announcing(page, live)
    expect(page.locator("#reading")).to_have_attribute("aria-live", "polite")
    page.evaluate(LISTEN)
    watch(page)
    play_over(page, "It works.", "It holds.")
    assert "A short note." in said(page)  # read in full, announced as any sentence
    assert not [text for text in said(page) if text.startswith("Footnote 1:")]

    skipping(page)
    page.evaluate(LISTEN)
    watch(page)
    play_over(page, "It works.", "Done.")
    texts = said(page)
    third = "Footnote 3: Third."
    assert texts.count("A short note.") == 0
    assert "Third." not in texts
    assert [text for text in texts if re.match(r"Footnote \d:", text)] == [*SKIPPED, third]
    order = [texts.index(text) for text in (SKIPPED[0], "It holds.", SKIPPED[1])]
    assert order == sorted(order), texts
    assert texts.index(SKIPPED[1]) < texts.index(third) < texts.index("Done."), texts
    with_next = [held for held in page.evaluate("() => window.held") if "It holds." in held]
    assert with_next[0] == f"{SKIPPED[0]} It holds."
    region = page.locator("#reading")
    assert region.locator("[lang]").last.get_attribute("lang") == "en"
    # a sentence after that one takes the region alone again
    page.locator("#text .s", has_text="paragraph 2,").click()
    wait_marked(page, mark_of(page, "paragraph 3,"))
    page.locator("#play").click()
    expect(region).to_have_text(
        re.compile(r"^Then the text goes on, paragraph \d, in plain words\.$")
    )
    # the strip stays quiet
    assert page.evaluate(
        """() => document.querySelectorAll('#footnotes[aria-live], #footnotes [aria-live], '
            + '#footnotes [role=status], #footnotes [role=alert], #footnotes [role=log]').length"""
    ) == 0  # fmt: skip
    assert not live.outside


def test_with_announce_off_a_skip_is_not_announced_and_no_region_exists(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_notes(page, live, tmp_path)
    announcing(page, live, "off")
    skipping(page)
    live_regions = """() => [...document.querySelectorAll('main [aria-live], main [role=status]')]
        .map((region) => region.id)"""
    expect(page.locator("#reading")).to_have_count(0)
    assert "footnotes" not in " ".join(page.evaluate(live_regions))
    expect(page.locator("#message")).to_have_text(re.compile("Skip footnotes is on"))
    watch(page)
    play_over(page, "It works.", "It holds.")
    expect(page.locator("#reading")).to_have_count(0)
    expect(page.locator("#message")).not_to_contain_text("short note")
    assert not live.outside


def test_a_note_whose_first_sentence_is_read_with_the_hint_is_told_whole(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 3: an older audiobook reads "Footnote 2. Second note." in one piece and
    the skip passes the rest; the announcement makes sense alone, so it holds the whole note."""
    page = signed_in
    open_notes(page, live, tmp_path)
    announcing(page, live)
    page.route(re.compile(r".*/listen$"), shared_hint)
    page.reload()
    expect(page.locator("#timeline")).to_be_enabled()
    assert notes_of(page)[1]["shared"]
    skipping(page)
    page.evaluate(LISTEN)
    watch(page)
    play_over(page, "It holds.", "Done.")
    # the test's page still has the hint's own chunk before the shared one, which an older
    # audiobook has not: it tells "Second note." as any sentence
    assert said(page)[-3:] == [SKIPPED[1], "Footnote 3: Third.", "Done."]
    page.unroute(re.compile(r".*/listen$"))
    assert not live.outside


def symbol_note() -> bytes:
    """A note printed with "*", whose mark in the text is not found."""
    return make_pdf(
        [
            Text("Introduction", 72, 80, size=14),
            Text("It works on every page we tried. It holds for the rest.", 72, 100, size=11),
            *[
                Text(f"Then the text goes on, line {k}, in the body size.", 72, 114 + 14 * k)
                for k in range(25)
            ],
            Rect(72, 700, 140, 700.5),
            Text("*", 72, 712, size=6),
            Text(" A note on the pages we tried.", 72 + pdf_maker.width("*", size=6), 714, size=8),
        ]
    )


@pytest.mark.parametrize(
    ("data", "wanted"),
    [
        (unfound_note, "Footnote 1: A note on the pages we tried."),
        (symbol_note, "Footnote: A note on the pages we tried."),
    ],
    ids=["a printed number", "a symbol"],
)
def test_a_printed_number_is_said_once_and_a_symbol_not_at_all(
    signed_in: Page, live: Live, tmp_path: Path, data: Any, wanted: str
) -> None:
    """The note prints its mark before its text: the announcement names the number in front
    and leaves the printed mark out, and what the page tells of the voice's reading of it
    ("(read as ...)"), since the voice read none of the text. Skipping switched on while the
    audio is paused inside the note moves past it, and says it then."""
    page = signed_in
    open_notes(page, live, tmp_path, "printed.pdf", data())
    announcing(page, live)
    (only,) = notes_of(page)
    page.evaluate(LISTEN)
    page.evaluate(
        """(time) => {
            const line = document.getElementById('timeline');
            line.value = String(time);
            line.dispatchEvent(new Event('change'));
        }""",
        chunks_of(page)[only["first"]][0] + 0.05,
    )
    expect(page.locator(f"#{chunks_of(page)[only['first']][3]}")).to_have_class(
        re.compile(r"\bnow\b")
    )
    assert said(page) == []  # paused: the reading is not announced
    skipping(page)
    expect(page.locator("#reading")).to_have_text(wanted)
    assert said(page) == [wanted]
    assert not live.outside


def test_a_skipped_note_is_announced_in_focus_listening(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 24: Focus has no strip, and the region is still drawn there."""
    page = signed_in
    open_notes(page, live, tmp_path)
    announcing(page, live)
    skipping(page)
    page.locator("#text .s", has_text="It works.").click()
    page.locator("#play").click()
    nobody_focused(page)
    page.keyboard.press("f")
    expect(page.locator("#focus-view")).to_be_visible()
    expect(page.locator("#footnotes")).to_be_hidden()
    page.evaluate(LISTEN)
    watch(page)
    page.keyboard.press(" ")
    wait_marked(page, mark_of(page, "It holds."))
    page.keyboard.press(" ")
    assert SKIPPED[0] in said(page)
    # rendered, so a screen reader hears it: hidden only from the eye
    assert page.evaluate("() => document.getElementById('reading').getClientRects().length") > 0
    assert not live.outside


def answered_late(route: Route) -> None:
    """The switch's PUT answered a second late, as on a busy runner; a reload before then
    cancels it."""
    time.sleep(1)
    with contextlib.suppress(Error):
        route.continue_()


def test_skipping_returns_once_the_switch_is_kept_so_a_reload_draws_it_on(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#2480: the axe test below reloads right after `skipping`; a reload before the server
    keeps the switch drew it off again, and the note was read as any sentence."""
    page = signed_in
    open_notes(page, live, tmp_path)
    page.route(re.compile(rf".*{ROUTE}$"), answered_late)
    skipping(page)
    page.reload()
    expect(page.locator("#timeline")).to_be_enabled()
    expect(skip_switch(page)).to_be_checked()
    page.unroute(re.compile(rf".*{ROUTE}$"))
    assert not live.outside


def test_the_announced_note_passes_axe_in_light_dark_and_german(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """The label is the interface's word, the note's text the document's: each has its own
    language."""
    page = signed_in
    open_notes(page, live, tmp_path, data=NOTED)
    announcing(page, live)
    skipping(page)
    for language, name in (("en", SKIPPED[0]), ("de", "Fußnote 1: A short note.")):
        page.set_extra_http_headers({"Accept-Language": language})
        page.reload()
        expect(page.locator("#timeline")).to_be_enabled()
        page.evaluate(LISTEN)
        watch(page)
        page.locator("#text .s", has_text="It works.").click()
        wait_marked(page, mark_of(page, "It holds."))
        page.locator("#play").click()
        assert name in said(page)
        expect(page.locator("#reading")).to_contain_text(name)
        # the note's own words, and beside them the next sentence's (#2402)
        in_region = page.locator("#reading [lang]").evaluate_all("(all) => all.map((e) => e.lang)")
        assert in_region == ["en", "en"]
        check_axe(page, f"listen with a skipped note announced, {language}")
    page.set_extra_http_headers({})
    assert not live.outside


# the sentence marked each time the audio starts
STARTS = """() => {
    window.starts = [];
    document.getElementById('audio').addEventListener('play',
        () => window.starts.push(document.querySelector('#text [aria-current=true]')?.id ?? ''));
}"""

# a sentence's words as the region gets them: without a notice box's "Shown beside" button
SPOKEN = """(id) => {
    const copy = document.getElementById(id).cloneNode(true);
    // as player.js's spoken(): no button, and no formula drawn (#2474, #2475)
    copy.querySelectorAll('.shown-beside, .math-box').forEach((each) => each.remove());
    return copy.textContent.trim();
}"""


def start_from_a_pause(page: Page, start: Callable[[], None]) -> tuple[str, list[str]]:
    """Start the voice from a pause by `start`, play on until another sentence is marked,
    and pause: the sentence marked when the audio started, and what the region got."""
    assert paused(page)
    page.evaluate(STARTS)
    page.evaluate(LISTEN)
    watch(page)
    start()
    page.wait_for_function("() => window.starts.length > 0")
    first = page.evaluate("() => window.starts[0]")
    assert first
    page.wait_for_function("(first) => window.marks.some((id) => id !== first)", arg=first)
    page.locator("#play").click()
    page.wait_for_function("() => document.getElementById('audio').paused")
    texts = said(page)
    assert len(texts) == len(set(texts)), texts  # nothing told twice
    return page.evaluate(SPOKEN, first), texts


def test_a_start_from_a_pause_tells_the_marked_sentence_once(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#2462, #2458: the region tells nothing while the voice is paused, so the sentence a
    start from a pause marks first is told when the audio starts: by Play on a new page, a
    click on a sentence, a resume after a move, a pane item and Play this footnote. A resume
    where the voice was paused in a sentence told already tells it no second time."""
    page = signed_in
    open_both(page, live, tmp_path)
    announcing(page, live)
    play = page.locator("#play")
    # the book's first sentence marked, as on a new page whose first chunk starts at 0
    move_to(page, chunks_of(page)[0][0])
    expect(page.locator(f"#{chunks_of(page)[0][3]}")).to_have_attribute("aria-current", "true")
    first, texts = start_from_a_pause(page, play.click)
    assert texts[:1] == [first], (first, texts)
    first, texts = start_from_a_pause(
        page, page.locator("#text .s", has_text="And it goes on.").click
    )
    assert texts[:1] == [first], (first, texts)
    # a resume where it was paused: that sentence was told
    first, texts = start_from_a_pause(page, play.click)
    assert first not in texts, (first, texts)
    # a move while paused, then Play
    page.locator("#text .s", has_text="It starts here.").click()
    page.wait_for_function("() => !document.getElementById('audio').paused")
    play.click()
    page.wait_for_function("() => document.getElementById('audio').paused")
    nobody_focused(page)
    page.keyboard.press("ArrowRight")
    first, texts = start_from_a_pause(page, play.click)
    assert texts[:1] == [first], (first, texts)
    # a pane item
    ((at, _chunk, block, _),) = shows(page)
    move_to(page, at + 0.2)
    expect(item_button(page, block)).to_be_visible()
    first, texts = start_from_a_pause(page, item_button(page, block).click)
    assert texts[:1] == [first], (first, texts)
    # Play this footnote
    skipping(page)
    page.locator("#text .s", has_text="It starts here.").click()
    page.wait_for_function("() => !document.getElementById('audio').paused")
    play.click()
    page.wait_for_function("() => document.getElementById('audio').paused")
    (note,) = notes_of(page)
    first, texts = start_from_a_pause(page, play_button(page, note).click)
    assert texts[:1] == ["A short note."], (first, texts)
    assert not live.outside
