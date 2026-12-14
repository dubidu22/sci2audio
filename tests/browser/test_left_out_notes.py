"""Notes left out on the Prepare page in the footnote strip (#2313, spec #2294 decision 14).

With "Footnote texts" on, no note and no hint is spoken, and the strip still shows each note
when the sentence holding its mark starts, drawn as in the text with its "Not read" tag and
never highlighted. A note whose mark was not found shows with the first sentence read after
its printed place.
"""

from __future__ import annotations

import re
from pathlib import Path

import pdf_maker
from pdf_maker import Rect, Text, make_pdf
from playwright.sync_api import Page, expect
from test_figures_pane import frames, move_to
from test_flow import update
from test_footnote_strip import (
    NOTED,
    READING,
    TEXTS,
    WIDE,
    box,
    chunks_of,
    notes_of,
    numbers_of,
    wait_shown,
)
from test_player import PER_CHARACTER

from conftest import Live, at_rest, check_axe, settled

NOT_READ = [f"Not read: {text}" for text in TEXTS]


def listen_without_notes(page: Page, live: Live, path: Path, data: bytes) -> None:
    """Open the file, switch "Footnote texts" on on the Prepare page, make the audiobook and
    open the Listen page."""
    page.set_viewport_size(WIDE)
    live.install_voice()
    live.voice.samples_per_character = PER_CHARACTER
    path.write_bytes(data)
    page.set_input_files("#file", files=[path])
    page.get_by_role("button", name="Open and analyse").click()
    page.wait_for_url(re.compile(r"/documents/[0-9a-f]{16}"))
    expect(page.locator("#summary")).to_be_visible()
    settled(page)
    at_rest(page)
    switch = page.locator("#category-footnote-texts")
    if not switch.is_visible():
        page.locator("#kinds-empty summary").click()  # the kinds without a change
    switch.check()
    update(page)  # the script on screen is the old one until then
    page.get_by_role("button", name="Make the audiobook").click()
    page.wait_for_url(re.compile(r"/jobs/[0-9a-f]{16}-audio-\d+"))
    expect(page.locator("#result")).to_have_text("Your audiobook is ready", timeout=60_000)
    at_rest(page)
    page.get_by_role("link", name="Listen with the text").click()
    page.wait_for_url(re.compile(r"/listen$"))
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()


def test_a_left_out_note_shows_with_its_mark_s_sentence_and_is_never_highlighted(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    listen_without_notes(page, live, tmp_path / "notes.md", NOTED)
    a, b, c = notes_of(page)
    chunks = chunks_of(page)
    # no hint and no note is spoken: the chunks read none of them
    assert [(n["left_out"], n["hint"], n["first"]) for n in (a, b, c)] == [(True, None, None)] * 3
    first, second, done = (
        page.locator("#text .s", has_text=words) for words in ("It works.", "It holds.", "Done.")
    )
    numbers = [int(s.get_attribute("data-chunk") or -1) for s in (first, second, done)]
    assert numbers == [numbers[0], numbers[0] + 1, numbers[0] + 2]  # nothing read between them
    items = page.locator("#footnotes-list > li")
    expect(items).to_have_text(NOT_READ)
    wait_shown(page, [])
    # each at the start of the sentence holding its mark, until the next note's sentence
    move_to(page, chunks[numbers[0]][0] + 0.001)
    wait_shown(page, [a["block"]])
    expect(items.first.locator(".unread-tag")).to_be_visible()
    move_to(page, chunks[numbers[1]][0] - 0.01)
    wait_shown(page, [a["block"]])
    move_to(page, chunks[numbers[1]][0] + 0.001)
    wait_shown(page, [b["block"], c["block"]])
    assert page.evaluate(READING) == []
    # and as the voice goes on: the group comes by itself, with none of it marked
    page.evaluate(
        """() => {
            window.marked = 0;
            new MutationObserver(() => {
                window.marked += document.querySelectorAll('#footnotes-list .reading').length;
            }).observe(document.getElementById('footnotes-list'),
                { attributes: true, subtree: true, attributeFilter: ['class'] });
        }"""
    )
    move_to(page, 0)
    wait_shown(page, [])
    first.click()
    wait_shown(page, [a["block"]])
    expect(done).to_have_class(re.compile(r"\bnow\b"), timeout=30_000)
    wait_shown(page, [b["block"], c["block"]])
    page.locator("#play").click()
    assert page.evaluate("() => window.marked") == 0
    assert not live.outside


def test_a_left_out_note_leaves_the_text_while_the_strip_shows_it(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """By #2311's rule: its number stays at its mark and shows it in the strip; with the
    strip minimised the note shows in the text as before, drawn as in the strip."""
    page = signed_in
    listen_without_notes(page, live, tmp_path / "notes.md", NOTED)
    notes = notes_of(page)
    blocks = page.locator("#text .block.footnote")
    expect(blocks).to_have_text(NOT_READ)
    assert numbers_of(page) == [note["block"] for note in notes]
    for n in range(3):
        expect(blocks.nth(n)).to_be_hidden()
        expect(page.locator("#text .note-mark").nth(n)).to_be_visible()
    third = notes[2]["block"]
    page.locator(f"#text .note-mark[data-note='{third}']").click()
    wait_shown(page, [third])
    look = """(element) => {
        const tag = element.querySelector('.unread-tag');
        return [element, tag].map((each) => {
            const style = getComputedStyle(each);
            return [style.color, style.fontWeight];
        });
    }"""
    in_strip = page.locator(f"#footnotes-list > li[data-block='{third}'] > p").evaluate(look)
    page.locator("#footnotes .area-minimise").click()
    for n in range(3):
        expect(blocks.nth(n)).to_be_visible()
    assert blocks.nth(2).evaluate(look) == in_strip
    assert not live.outside


def unfound_note() -> bytes:
    """A note at the foot of the first of two pages whose mark is set in the body size: no
    superscript, so its mark is not found."""
    return make_pdf(
        [
            Text("Introduction", 72, 80, size=14),
            Text("It works on every page we tried 1. It holds for the rest.", 72, 100, size=11),
            *[
                Text(f"Then the text goes on, line {k}, in the body size.", 72, 114 + 14 * k)
                for k in range(25)
            ],
            Rect(72, 700, 140, 700.5),
            Text("1", 72, 712, size=6),
            Text(" A note on the pages we tried.", 72 + pdf_maker.width("1", size=6), 714, size=8),
        ],
        [
            Text("Results", 72, 80, size=14),
            Text("The second page reads on after the note.", 72, 100, size=11),
        ],
    )


def test_a_left_out_note_with_no_found_mark_shows_with_the_first_sentence_after_it(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    listen_without_notes(page, live, tmp_path / "unfound.pdf", unfound_note())
    (only,) = notes_of(page)
    assert only["left_out"]
    assert numbers_of(page) == []  # no mark of it was found
    chunks = chunks_of(page)
    # the first sentence read after the note's place, at the top of the next page
    after = page.locator("#text .s", has_text="Results")
    element = int(after.get_attribute("data-chunk") or -1)
    assert only["show"][1] == element
    move_to(page, chunks[element][0] - 0.01)
    wait_shown(page, [])
    move_to(page, chunks[element][0] + 0.001)
    wait_shown(page, [only["block"]])
    assert page.evaluate(READING) == []
    expect(page.locator("#footnotes-list > li")).to_have_text(
        re.compile(r"^Not read: 1 ?A note on the pages we tried\.$")
    )
    assert not live.outside


def test_a_left_out_note_in_the_strip_passes_axe_in_light_dark_and_german(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """In light, dark and German, at 1024 and 1440 px."""
    page = signed_in
    listen_without_notes(page, live, tmp_path / "notes.md", NOTED)
    _a, b, c = notes_of(page)
    for language in ("en", "de"):
        if language == "de":
            page.set_extra_http_headers({"Accept-Language": "de"})
            page.reload()
            at_rest(page)
            expect(page.locator("#footnotes-list .unread-tag")).to_have_text(
                ["Nicht vorgelesen:"] * 3
            )
        for width in (1024, 1440):
            page.set_viewport_size({"width": width, "height": 800})
            frames(page)
            move_to(page, b["show"][0] + 0.001)
            wait_shown(page, [b["block"], c["block"]])
            assert not page.evaluate("() => document.documentElement.scrollWidth > innerWidth")
            strip, dock = box(page, "#footnotes"), box(page, "#dock")
            assert strip["y"] + strip["height"] <= dock["y"] + 1, (width, strip, dock)
            check_axe(page, f"listen with left-out notes in the strip, {language}, {width} px")
    page.set_extra_http_headers({})
    page.set_viewport_size(WIDE)
    assert not live.outside
