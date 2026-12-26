"""Capture while listening (#397, ADR-008; built on the v1.3 marker, #474): N, Q, C and M
and the dock's four keys, the flags and the ticks, the Captures tab, the note and card boxes,
the toast's Undo, the sounds, reduced motion and the highlighter rule."""

from __future__ import annotations

import errno
import json
import re
from pathlib import Path
from typing import Any

import pytest
from pdf_maker import Text, make_pdf
from playwright.sync_api import Page, Route, expect
from test_focus import colours, nobody_focused, order
from test_player import listen_to, make_audiobook, paused

from conftest import (
    Live,
    axe_problems,
    check_axe,
    looked_at_rest,
    open_side_panel,
    saving,
    still,
    tab_key,
)

# counts the tones the page plays (#397): the page makes them itself, nothing is fetched
COUNT_TONES = """
    window.tones = [];
    const Real = window.AudioContext;
    if (Real) {
        window.AudioContext = class extends Real {
            createOscillator() {
                const tone = super.createOscillator();
                const start = tone.start.bind(tone);
                tone.start = (...at) => { window.tones.push(tone.frequency.value); start(...at); };
                return tone;
            }
        };
    }
"""


def flags_at(page: Page, element: str) -> list[dict[str, Any]]:
    """The flags of the element, in the order they stand, with where each stands against the
    element's first line and the sheet's text column, once they are at rest: placed (in a
    frame of their own, which a busy computer draws late, #2404) and their slide out of the
    sheet's edge over. The caller waits for the captures themselves (the toast's words, a
    key's state): this waits for frames, never for the flags it wants."""
    look = """(id) => {
        const flags = document.getElementById('capture-flags');
        const line = [...document.getElementById(id).getClientRects()].find((r) => r.width);
        const column = document.getElementById('text').getBoundingClientRect();
        // a scroll under way changes the last digits of a difference
        const rounded = (px) => Math.round(px * 100) / 100;
        const found = [...flags.querySelectorAll(`[data-for="${id}"]`)]
            .filter((flag) => !flag.hidden)
            .map((flag) => {
                const box = flag.getBoundingClientRect();
                return {
                    kind: flag.dataset.kind,
                    middle: rounded(box.top + box.height / 2 - (line.top + line.height / 2)),
                    left: rounded(box.left - column.right), x: box.left,
                    width: box.width, height: box.height,
                    background: getComputedStyle(flag).backgroundColor,
                };
            })
            .sort((a, b) => a.x - b.x);
        const sliding = flags.querySelectorAll('.flag.new').length
            + flags.getAnimations({ subtree: true }).length;
        return { found, sliding, moving: sliding > 0 };
    }"""
    at, rest = looked_at_rest(page, look, element)
    assert rest, f"the flags never came to rest: {at}"
    assert at["sliding"] == 0, at
    found: list[dict[str, Any]] = at["found"]
    return found


def said(page: Page) -> Any:
    return page.locator("#capture-said")


def toast(page: Page) -> Any:
    return page.locator("#capture-toast")


def told(page: Page, words: str) -> None:
    """The toast is shown and says `words`: never the text of one hidden before."""
    expect(toast(page)).to_be_visible()
    expect(said(page)).to_have_text(words)


def staged_boxes(page: Page, kind: str) -> tuple[dict[str, float], dict[str, float]]:
    """In Focus listening, the box of the staged flag of `kind` and that of the stage's
    sentence, read at one moment once the flag is drawn. Each placing of the flags draws the
    staged ones anew, so a box looked up apart from its flag can be that of one just
    replaced, and none (#2517)."""
    found = page.wait_for_function(
        """(kind) => {
            const flag = document.querySelector(`#focus-flags .flag.f-${kind}`);
            const box = flag?.getBoundingClientRect();
            if (!box || !box.width || !box.height) return null;
            const now = document.getElementById("focus-now").getBoundingClientRect();
            const plain = (r) => ({ x: r.x, y: r.y, width: r.width, height: r.height });
            return [plain(box), plain(now)];
        }""",
        arg=kind,
    ).json_value()
    return found[0], found[1]


def at_sentence(page: Page, steps: int = 2) -> str:
    """Move a few sentences in, paused; the sentence being read."""
    nobody_focused(page)
    for _ in range(steps):
        page.keyboard.press("ArrowRight")
    page.wait_for_function("() => document.querySelector('#text .s.now') !== null")
    return highlighted_sentence(page)


def highlighted_sentence(page: Page) -> str:
    return str(page.locator("#text .s.now").get_attribute("id"))


def rows(page: Page) -> Any:
    return page.locator("#capture-list > li")


def tab(page: Page) -> Any:
    return page.locator("#tab-captures")


def panel_beside(page: Page) -> None:
    """The side panel open beside the figures pane, where it stays open while the focus moves
    between the text, the dock and the panel: from 1700 px since #2302 (spec #2294 decision
    23), as from 1280 px before; below, it opens over the pane and closes when the focus
    leaves it."""
    page.set_viewport_size({"width": 1800, "height": 900})
    open_side_panel(page)


def gutter_end(page: Page) -> float:
    """Where the capture flags must end: the left edge of the figures pane (or its bar) or of
    the side panel, whichever stands beside the text and is nearer; the panel over the pane
    takes no room (#2302)."""
    found: float = page.evaluate(
        """() => Math.min(...['figures', 'context'].map((id) => {
            const area = document.getElementById(id);
            const box = area.getBoundingClientRect();
            return getComputedStyle(area).position === 'sticky' && box.width
                ? box.left : Infinity;
        }))"""
    )
    return found


def test_m_and_q_capture_at_once_with_a_flag_a_tick_and_undo(signed_in: Page, live: Live) -> None:
    page = signed_in
    make_audiobook(page, live)
    sentence = at_sentence(page)
    mark, quote = page.locator("#capture-mark"), page.locator("#capture-quote")
    expect(mark).to_have_attribute("aria-pressed", "false")
    page.keyboard.press("m")
    expect(toast(page)).to_be_visible()
    expect(said(page)).to_have_text("Marked: page 1.")
    expect(page.locator("#capture-toast-flag")).to_have_class("flag f-mark")
    expect(page.locator("#message")).to_have_text("Marked: page 1.")  # for screen readers
    expect(mark).to_have_attribute("aria-pressed", "true")
    page.keyboard.press("q")
    expect(said(page)).to_have_text("Quote captured: page 1.")
    expect(quote).to_have_attribute("aria-pressed", "true")
    assert paused(page)  # nothing started or stopped the voice
    expect(tab(page)).to_have_text("Captures (2)")
    # one flag per type, side by side in the dock's order, at the sentence's first line
    flags = flags_at(page, sentence)
    assert [f["kind"] for f in flags] == ["quote", "mark"], flags
    for flag in flags:
        assert abs(flag["middle"]) <= 1, flag
        assert flag["left"] > 0, flag  # right of the text column
        assert flag["height"] == 18, flag
        assert flag["width"] == (24 if page.viewport_size["width"] > 1399 else 14), flag  # type: ignore[index]
    assert flags[0]["background"] != flags[1]["background"]  # each its own highlighter
    assert page.locator("#capture-flags").get_attribute("aria-hidden") == "true"
    expect(page.locator("#capture-ticks rect.f-quote")).to_have_count(1)
    expect(page.locator("#capture-ticks rect.f-mark")).to_have_count(1)
    # no fill: the sentence keeps the reading mark's own colours (D-724)
    page.keyboard.press("ArrowRight")
    plain = colours(page, "#text .s.now")
    page.keyboard.press("ArrowLeft")
    assert colours(page, "#text .s.now") == plain
    # Q again removes the quote, the toast's Undo brings it back
    page.keyboard.press("q")
    expect(said(page)).to_have_text("Quote removed.")
    expect(quote).to_have_attribute("aria-pressed", "false")
    assert [f["kind"] for f in flags_at(page, sentence)] == ["mark"]
    page.locator("#capture-undo").click()
    expect(said(page)).to_have_text("Put back.")
    expect(page.locator("#capture-undo")).to_be_hidden()
    expect(quote).to_have_attribute("aria-pressed", "true")
    # the Undo of a new capture takes it back; a hidden toast says nothing, so each check
    # reads the toast of the change just made
    page.keyboard.press("m")
    told(page, "Mark removed.")
    page.keyboard.press("m")
    told(page, "Marked: page 1.")
    page.locator("#capture-undo").click()
    told(page, "Mark removed.")
    expect(tab(page)).to_have_text("Captures (1)")
    page.reload()
    expect(tab(page)).to_have_text("Captures (1)")
    assert [f["kind"] for f in flags_at(page, sentence)] == ["quote"]


def test_the_flags_are_looked_at_once_they_are_placed(signed_in: Page, live: Live) -> None:
    """#2404: the page places a flag in a frame of its own, and the first frames of WebKit on
    a fresh Linux runner took up to a second each. Here no frame comes for a second."""
    page = signed_in
    make_audiobook(page, live)
    sentence = at_sentence(page)
    page.evaluate(
        """() => {
            const frame = window.requestAnimationFrame.bind(window);
            let held = [];
            window.requestAnimationFrame = (step) => (held ? held.push(step) : frame(step));
            setTimeout(() => {
                held.forEach((step) => frame(step));
                held = null;
            }, 1000);
        }"""
    )
    page.keyboard.press("m")
    expect(said(page)).to_have_text("Marked: page 1.")
    flags = flags_at(page, sentence)
    assert [f["kind"] for f in flags] == ["mark"], flags
    assert flags[0]["left"] > 0, flags  # slid out of the sheet's edge


def test_a_new_change_hides_the_toast_before_it_and_undo_waits_its_turn(
    signed_in: Page, live: Live
) -> None:
    """The Undo on screen while the next change is asked for would undo the one before it:
    the toast goes as soon as a key asks for a change."""
    page = signed_in
    make_audiobook(page, live)
    at_sentence(page)
    page.keyboard.press("m")
    told(page, "Marked: page 1.")
    page.keyboard.press("q")  # the key's handler runs before press() returns
    assert page.evaluate(
        "() => document.getElementById('capture-toast').hidden"
        " || document.getElementById('capture-said').textContent === 'Quote captured: page 1.'"
    )
    told(page, "Quote captured: page 1.")
    page.locator("#capture-undo").click()  # the quote's Undo, not the mark's
    told(page, "Quote removed.")
    expect(page.locator("#capture-mark")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#capture-quote")).to_have_attribute("aria-pressed", "false")
    # Undo, then a key at once: the two run in the order asked
    page.locator("#capture-undo").click()
    page.keyboard.press("q")
    told(page, "Quote removed.")
    page.reload()
    expect(tab(page)).to_have_text("Captures (1)")


def test_n_pauses_opens_the_box_and_saves_with_ctrl_enter(signed_in: Page, live: Live) -> None:
    page = signed_in
    make_audiobook(page, live)
    sentence = at_sentence(page)
    nobody_focused(page)
    page.keyboard.press(" ")
    page.wait_for_function("() => !document.getElementById('audio').paused")
    page.keyboard.press("n")
    box = page.get_by_role("textbox", name="Your note on this sentence")
    expect(box).to_be_focused()
    assert paused(page)  # while the box is open
    expect(tab(page)).to_have_attribute("aria-selected", "true")
    composer = page.locator("#capture-composer")
    expect(composer).to_contain_text("Paused while you write")
    expect(composer).to_contain_text(re.compile(r"(⌘|Ctrl)\+Enter saves, Esc cancels"))
    # the voice was in the first 1.2 s of the sentence: the note is for the one just heard
    quoted = composer.locator("blockquote").inner_text()
    assert quoted.strip()
    box.fill("n q m and space are letters here")
    expect(tab(page)).to_have_text("Captures (0)")  # no key acted
    page.keyboard.press("Control+Enter")
    expect(said(page)).to_have_text("Note saved: page 1.")
    expect(rows(page).first.locator(".cp-note")).to_have_text("n q m and space are letters here")
    expect(rows(page).first.get_by_role("button", name="Edit note")).to_be_focused()
    expect(rows(page).first.locator("blockquote")).to_have_text(quoted)
    page.wait_for_function("() => !document.getElementById('audio').paused")  # goes on
    page.locator("#play").click()
    # N on a sentence with a note opens that note; Esc leaves it unchanged
    noted = page.locator("#capture-flags [data-for]").get_attribute("data-for")
    assert noted in (sentence, *order(page))
    page.locator(f"#{noted}").click()
    page.locator("#play").click()
    nobody_focused(page)
    page.keyboard.press("n")
    box = page.get_by_role("textbox", name="Your note on this sentence")
    expect(box).to_have_value("n q m and space are letters here")
    box.fill("x" * 3700)
    expect(page.locator(".cp-left")).to_have_text("300 characters left")
    page.keyboard.press("Escape")
    expect(page.locator("#context")).to_be_visible()  # Esc closed the box, not the panel
    expect(rows(page).first.locator(".cp-note")).to_have_text("n q m and space are letters here")
    # emptied and saved, the note is removed, with Undo
    rows(page).first.get_by_role("button", name="Edit note").click()
    page.get_by_role("textbox", name="Your note on this sentence").fill("  ")
    page.get_by_role("button", name="Save and continue").click()
    expect(said(page)).to_have_text("Note removed.")
    expect(rows(page)).to_have_count(0)
    page.locator("#capture-undo").click()
    expect(rows(page).first.locator(".cp-note")).to_have_text("n q m and space are letters here")
    page.reload()
    open_side_panel(page)  # closed until P or its button (#2302)
    page.locator("#tab-captures").click()
    expect(rows(page).first.locator(".cp-note")).to_have_text("n q m and space are letters here")


def test_c_pauses_opens_the_card_box_with_its_front_and_saves_with_ctrl_enter(
    signed_in: Page, live: Live
) -> None:
    """#1691: C at the sentence being read pauses the voice and opens the card box: its front
    the sentence as printed, shown and never a field, its back a text field; ⌘/Ctrl+Enter
    saves, Esc cancels, the focus comes back as for a note. The card's flag, its tick and
    its toast are Card Pink; C on a sentence with a card opens that card."""
    page = signed_in
    make_audiobook(page, live)
    # the dock's four keys in the design's order; Card opens a box, so it is never pressed
    page.set_viewport_size({"width": 1280, "height": 800})
    keys = page.locator(".capkeys button")
    assert page.locator(".capkey .lbl").evaluate_all(
        "labels => labels.length === 4 && labels.every(el => el.offsetWidth > 1)"
    )
    expect(keys).to_have_count(4)
    assert [keys.nth(n).get_attribute("id") for n in range(4)] == [
        "capture-note",
        "capture-quote",
        "capture-card",
        "capture-mark",
    ]
    card_key = page.locator("#capture-card")
    assert card_key.get_attribute("aria-pressed") is None
    expect(card_key).to_have_attribute("aria-keyshortcuts", "C")
    expect(card_key.locator("kbd")).to_have_text("C")
    # Esc on a new card keeps nothing and gives the focus back to the Card key
    at_sentence(page)
    nobody_focused(page)
    page.keyboard.press("c")
    back = page.get_by_role("textbox", name="The back of your card")
    expect(back).to_be_focused()
    back.fill("Not this one.")
    page.keyboard.press("Escape")
    expect(page.locator("#capture-composer textarea")).to_have_count(0)
    expect(card_key).to_be_focused()
    expect(tab(page)).to_have_text("Captures (0)")
    # C while the voice reads: it pauses, and the front is the sentence, not a field
    sentence = at_sentence(page, 1)
    nobody_focused(page)
    page.keyboard.press(" ")
    page.wait_for_function("() => !document.getElementById('audio').paused")
    page.keyboard.press("c")
    back = page.get_by_role("textbox", name="The back of your card")
    expect(back).to_be_focused()
    assert paused(page)
    composer = page.locator("#capture-composer")
    expect(composer.locator(".flag")).to_have_class("flag f-card")
    expect(composer.locator(".cp-kind")).to_have_text("Card to review")
    expect(composer).to_contain_text("Paused while you write")
    expect(composer).to_contain_text(re.compile(r"(⌘|Ctrl)\+Enter saves, Esc cancels"))
    expect(composer.locator("textarea, input, [contenteditable]")).to_have_count(1)
    front = composer.locator("blockquote").inner_text()
    assert front.strip()
    # the front in the reading face, the back in the interface's
    faces = page.evaluate(
        """() => [document.querySelector('#capture-composer blockquote'),
                  document.querySelector('#capture-composer textarea')]
            .map((e) => getComputedStyle(e).fontFamily)"""
    )
    assert "Literata" in faces[0], faces
    assert "Literata" not in faces[1], faces
    back.fill("c n q m are letters here")
    expect(tab(page)).to_have_text("Captures (0)")  # no key acted while typing
    page.keyboard.press("Control+Enter")
    told(page, "Card saved: page 1.")
    expect(page.locator("#capture-toast-flag")).to_have_class("flag f-card")
    card = page.locator('#capture-list > li[data-kind="card"]')
    expect(card.locator(".cp-note")).to_have_text("c n q m are letters here")
    expect(card.locator("blockquote")).to_have_text(front)
    expect(card.get_by_role("button", name="Edit card")).to_be_focused()
    page.wait_for_function("() => !document.getElementById('audio').paused")  # goes on
    page.locator("#play").click()
    # its flag and its tick in Card Pink
    carded = page.locator('#capture-flags [data-kind="card"]').get_attribute("data-for")
    assert carded in (sentence, *order(page))
    pink = page.evaluate(
        """() => {
            const probe = document.createElement('span');
            probe.style.background = 'var(--hl-card)';
            document.body.append(probe);
            const colour = getComputedStyle(probe).backgroundColor;
            probe.remove();
            return colour;
        }"""
    )
    assert [f["background"] for f in flags_at(page, str(carded))] == [pink]
    tick = page.locator("#capture-ticks rect.f-card")
    expect(tick).to_have_count(1)
    assert (
        page.evaluate(
            "() => getComputedStyle(document.querySelector('#capture-ticks rect.f-card')).fill"
        )
        == pink
    )
    # C on a sentence with a card opens that card; Esc leaves it unchanged
    # a click plays from the sentence only once its seek is done, so #play pressed sooner
    # plays on instead of pausing (#1762); a sentence over before the pause is gone back to
    page.locator(f"#{carded}").click()
    page.wait_for_function("() => !document.getElementById('audio').paused")
    page.locator("#play").click()
    page.wait_for_function("() => document.getElementById('audio').paused")
    sentences = order(page)
    while highlighted_sentence(page) != carded:
        assert sentences.index(highlighted_sentence(page)) > sentences.index(str(carded))
        now = highlighted_sentence(page)
        nobody_focused(page)
        page.keyboard.press("ArrowLeft")
        page.wait_for_function("(s) => document.querySelector('#text .s.now')?.id !== s", now)
    nobody_focused(page)
    page.keyboard.press("c")
    back = page.get_by_role("textbox", name="The back of your card")
    expect(back).to_have_value("c n q m are letters here")
    back.fill("Changed, then not.")
    page.keyboard.press("Escape")
    expect(card.locator(".cp-note")).to_have_text("c n q m are letters here")
    expect(card.get_by_role("button", name="Edit card")).to_be_focused()
    # its back is edited; the front is never a field
    card.get_by_role("button", name="Edit card").click()
    back = page.get_by_role("textbox", name="The back of your card")
    expect(card.locator("textarea")).to_have_count(1)
    back.fill("Who wrote it?")
    page.keyboard.press("Control+Enter")
    told(page, "Card saved: page 1.")
    expect(card.locator(".cp-note")).to_have_text("Who wrote it?")
    # emptied and saved, the card is removed, with Undo
    card.get_by_role("button", name="Edit card").click()
    page.get_by_role("textbox", name="The back of your card").fill("  ")
    page.get_by_role("button", name="Save and continue").click()
    told(page, "Card removed.")
    expect(card_key).to_be_focused()
    expect(card).to_have_count(0)
    page.locator("#capture-undo").click()
    expect(card.locator(".cp-note")).to_have_text("Who wrote it?")
    page.reload()
    open_side_panel(page)  # closed until P or its button (#2302)
    page.locator("#tab-captures").click()
    expect(card.locator(".cp-note")).to_have_text("Who wrote it?")


def test_an_open_card_is_never_thrown_away_by_n_or_c(signed_in: Page, live: Live) -> None:
    """A draft is never dropped without asking (#921): while a card's box is open, N and C go
    back to it and say it is still open, as they do for a note's."""
    page = signed_in
    make_audiobook(page, live)
    at_sentence(page)
    page.keyboard.press("c")
    back = page.get_by_role("textbox", name="The back of your card")
    back.fill("Half a thought")
    page.locator("#capture-note").focus()
    page.locator("#capture-note").click()
    expect(back).to_be_focused()
    expect(back).to_have_value("Half a thought")
    expect(page.locator("#message")).to_have_text(
        "Your card is still open. Save it or cancel it first."
    )
    page.keyboard.press("Escape")
    page.keyboard.press("n")
    page.get_by_role("textbox", name="Your note on this sentence").fill("A note")
    page.locator("#capture-card").click()
    expect(page.get_by_role("textbox", name="Your note on this sentence")).to_be_focused()
    expect(page.locator("#message")).to_have_text(
        "Your note is still open. Save it or cancel it first."
    )


def test_a_new_note_cancelled_or_left_empty_keeps_nothing(signed_in: Page, live: Live) -> None:
    page = signed_in
    make_audiobook(page, live)
    at_sentence(page)
    page.locator("#capture-note").click()
    box = page.get_by_role("textbox", name="Your note on this sentence")
    expect(box).to_be_focused()
    box.fill("Not this one.")
    page.keyboard.press("Escape")
    expect(page.locator("#capture-composer textarea")).to_have_count(0)
    expect(page.locator("#capture-note")).to_be_focused()
    page.keyboard.press("Enter")  # the focused Note button opens the box again
    page.get_by_role("button", name="Save and continue").click()  # nothing written
    expect(tab(page)).to_have_text("Captures (0)")
    # the focus went back to the Note key, so the panel over the pane closed (#2302)
    open_side_panel(page)
    expect(page.locator("#captures-empty")).to_be_visible()


def test_an_open_draft_is_never_thrown_away(signed_in: Page, live: Live) -> None:
    """N again, the Note key, n on the box's own buttons and another note's Edit note all
    go back to the open box, with its text."""
    page = signed_in
    make_audiobook(page, live)
    panel_beside(page)
    at_sentence(page)
    page.keyboard.press("n")
    page.get_by_role("textbox", name="Your note on this sentence").fill("First.")
    page.keyboard.press("Control+Enter")
    told(page, "Note saved: page 1.")
    nobody_focused(page)
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("n")
    box = page.locator("#capture-composer textarea")
    box.fill("A draft I want to keep.")
    page.locator("#capture-composer").get_by_role("button", name="Cancel").focus()
    page.keyboard.press("n")  # on the box's own button: no new box
    expect(box).to_be_focused()
    expect(box).to_have_value("A draft I want to keep.")
    message = "Your note is still open. Save it or cancel it first."
    expect(page.locator("#message")).to_have_text(message)
    page.locator("#capture-note").click()
    expect(box).to_be_focused()
    rows(page).first.get_by_role("button", name="Edit note").click()
    expect(box).to_be_focused()
    expect(box).to_have_value("A draft I want to keep.")
    expect(rows(page).first.locator("textarea")).to_have_count(0)
    # a row's open box keeps what is typed while the list is drawn again (a quote set)
    page.keyboard.press("Escape")
    rows(page).first.get_by_role("button", name="Edit note").click()
    rows(page).first.locator("textarea").fill("Changed, not saved yet.")
    page.locator("#capture-quote").click()
    told(page, "Quote captured: page 1.")
    expect(page.locator("#capture-list textarea")).to_have_value("Changed, not saved yet.")


def test_a_second_windows_note_on_the_sentence_keeps_the_text_typed_here(
    signed_in: Page, live: Live
) -> None:
    """The server refuses a second note, and the box stays open with the text typed here."""
    page = signed_in
    document = make_audiobook(page, live)
    at_sentence(page)
    page.keyboard.press("n")
    box = page.locator("#capture-composer textarea")
    box.fill("Typed here.")
    chunk, stamp = page.evaluate(
        """() => {
            const data = JSON.parse(document.getElementById('player-data').textContent);
            const now = document.querySelector('#text .s.now');
            return [Number(now.dataset.chunk), data.audiobook];
        }"""
    )
    other = page.request.post(  # the other window
        f"{live.url}/api/v1/documents/{document}/captures",
        data={"type": "note", "chunk": chunk, "audiobook": stamp, "text": "From the other."},
        headers={"Origin": live.url},
    )
    assert other.status == 201, other.text()
    page.get_by_role("button", name="Save and continue").click()
    expect(page.locator("#message")).to_contain_text("has a note already")
    expect(box).to_have_value("Typed here.")
    expect(toast(page)).to_be_hidden()
    expect(tab(page)).to_have_text("Captures (0)")  # nothing said it was saved


def other_windows_note(page: Page, live: Live, document: str) -> None:
    """Another window writes a note on the sentence being read here."""
    chunk, stamp = page.evaluate(
        """() => {
            const data = JSON.parse(document.getElementById('player-data').textContent);
            const now = document.querySelector('#text .s.now');
            return [Number(now.dataset.chunk), data.audiobook];
        }"""
    )
    other = page.request.post(
        f"{live.url}/api/v1/documents/{document}/captures",
        data={"type": "note", "chunk": chunk, "audiobook": stamp, "text": "From the other."},
        headers={"Origin": live.url},
    )
    assert other.status == 201, other.text()


def kept_in_view(page: Page, box: Any, words: str) -> None:
    """The side panel is open, its box holds `words` in view with the focus, and the reason
    the save was refused stands in the box and in the page's status line."""
    expect(page.locator("#message")).to_contain_text("has a note already")  # the answer came
    expect(page.locator("#panel-toggle")).to_have_attribute("aria-expanded", "true")
    expect(page.locator("#context")).to_be_visible()
    expect(box).to_be_visible()
    expect(box).to_be_in_viewport()
    expect(box).to_be_focused()
    expect(box).to_have_value(words)
    why = page.locator("#context .cp-refused")
    expect(why).to_be_visible()
    expect(why).to_be_in_viewport()
    expect(why).to_contain_text("has a note already")
    assert why.get_attribute("id") in (box.get_attribute("aria-describedby") or "").split()


def test_below_1700_px_a_refused_save_keeps_the_panel_open_with_the_box_and_why(
    signed_in: Page, live: Live
) -> None:
    """#2466: over the figures pane the panel closes when the focus leaves it (#2302), so a
    refused save of a new note or of a note's text leaves the focus in its box and says why
    beside it: the text stays in view, as the message says."""
    page = signed_in
    document = make_audiobook(page, live)
    page.set_viewport_size({"width": 1440, "height": 900})
    # a note's own text, refused
    at_sentence(page)
    page.keyboard.press("n")
    box = page.locator("#capture-composer textarea")
    box.fill("Kept here.")
    page.keyboard.press("Control+Enter")
    edit = rows(page).get_by_role("button", name="Edit note").first
    expect(edit).to_be_focused()
    edit.press("Enter")
    box = rows(page).locator("textarea").first
    expect(box).to_be_focused()
    refusal = {"error": "note-exists", "message": "a note is there"}
    page.route(
        "**/api/v1/documents/*/captures/*",
        lambda route: (
            route.fulfill(status=409, json=refusal)
            if route.request.method == "PATCH"
            else route.continue_()
        ),
    )
    box.fill("Changed here.")
    page.keyboard.press("Control+Enter")
    kept_in_view(page, box, "Changed here.")
    page.unroute("**/api/v1/documents/*/captures/*")
    page.keyboard.press("Escape")  # Cancel
    # a new note, refused since the second window wrote one on its sentence
    for width in (1440, 1024):
        page.set_viewport_size({"width": width, "height": 900})
        at_sentence(page, 1)
        page.keyboard.press("n")
        box = page.locator("#capture-composer textarea")
        expect(box).to_be_focused()
        box.fill("my long thought")
        other_windows_note(page, live, document)
        page.keyboard.press("Control+Enter")
        kept_in_view(page, box, "my long thought")
        box.fill("my longer thought")  # typing on is no leaving
        expect(page.locator("#context")).to_be_visible()
        page.keyboard.press("Escape")  # Cancel


def test_a_new_note_saved_twice_at_once_is_sent_and_saved_once(signed_in: Page, live: Live) -> None:
    """A double click on Save and two quick Ctrl+Enter send one request each (#921)."""
    page = signed_in
    document = make_audiobook(page, live)
    posts: list[str] = []
    page.on(
        "request",
        lambda request: (
            posts.append(request.url)
            if request.method == "POST" and request.url.endswith("/captures")
            else None
        ),
    )
    at_sentence(page)
    page.keyboard.press("n")
    page.locator("#capture-composer textarea").fill("Once.")
    page.get_by_role("button", name="Save and continue").dblclick()
    told(page, "Note saved: page 1.")
    expect(page.locator("#capture-undo")).to_be_visible()
    expect(tab(page)).to_have_text("Captures (1)")
    nobody_focused(page)
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("n")
    page.locator("#capture-composer textarea").fill("Twice pressed.")
    page.keyboard.press("Control+Enter")
    page.keyboard.press("Control+Enter")
    told(page, "Note saved: page 1.")
    expect(page.locator("#capture-undo")).to_be_visible()
    expect(tab(page)).to_have_text("Captures (2)")
    page.wait_for_timeout(300)  # a second answer would have come by now
    told(page, "Note saved: page 1.")
    assert len(posts) == 2, posts
    path = Path(live.config.work_root) / document / "captures.json"
    notes = [c["text"] for c in json.loads(path.read_text(encoding="utf-8"))["captures"]]
    assert sorted(notes) == ["Once.", "Twice pressed."]


def test_the_undo_of_a_saved_note_keeps_the_text_typed_in_its_open_box(
    signed_in: Page, live: Live
) -> None:
    """The toast's Undo goes back to the note's open box when text is typed there; with
    nothing typed it removes the note, closes the box and the voice goes on (#921)."""
    page = signed_in
    document = make_audiobook(page, live)
    path = Path(live.config.work_root) / document / "captures.json"
    at_sentence(page)
    nobody_focused(page)
    page.keyboard.press(" ")
    page.wait_for_function("() => !document.getElementById('audio').paused")
    page.keyboard.press("n")
    page.locator("#capture-composer textarea").fill("First.")
    page.keyboard.press("Control+Enter")
    told(page, "Note saved: page 1.")
    page.wait_for_function("() => !document.getElementById('audio').paused")
    rows(page).first.get_by_role("button", name="Edit note").click()
    box = rows(page).first.locator("textarea")
    box.fill("First, and more typed.")
    assert paused(page)
    page.locator("#capture-undo").click()
    expect(box).to_be_focused()
    expect(box).to_have_value("First, and more typed.")
    expect(page.locator("#message")).to_have_text(
        "Your note is still open. Save it or cancel it first."
    )
    assert paused(page)  # the box is still open
    expect(tab(page)).to_have_text("Captures (1)")
    assert len(json.loads(path.read_text(encoding="utf-8"))["captures"]) == 1
    page.keyboard.press("Escape")
    page.wait_for_function("() => !document.getElementById('audio').paused")
    # nothing typed: the Undo removes the note and its box, and the voice goes on
    nobody_focused(page)
    page.keyboard.press(" ")
    page.wait_for_function("() => document.getElementById('audio').paused")
    page.keyboard.press("ArrowRight")  # off the first note's sentence
    page.keyboard.press("ArrowRight")
    page.keyboard.press(" ")
    page.wait_for_function("() => !document.getElementById('audio').paused")
    page.keyboard.press("n")
    second = page.locator("#capture-composer textarea")
    expect(second).to_be_focused()
    second.fill("Second.")
    page.keyboard.press("Control+Enter")
    told(page, "Note saved: page 1.")
    page.wait_for_function("() => !document.getElementById('audio').paused")
    rows(page).filter(has_text="Second.").get_by_role("button", name="Edit note").click()
    expect(page.locator("#capture-list textarea")).to_have_value("Second.")
    assert paused(page)
    page.locator("#capture-undo").click()
    told(page, "Note removed.")
    expect(page.locator("#capture-list textarea")).to_have_count(0)
    expect(tab(page)).to_have_text("Captures (1)")
    page.wait_for_function("() => !document.getElementById('audio').paused")


def test_text_typed_while_an_undo_removes_the_note_is_never_dropped_unsaid(
    signed_in: Page, live: Live
) -> None:
    """#955: while the toast's Undo removes a new note whose box is open, the box takes no
    typing and its live line says why; if the removal fails, the box takes typing again,
    and once it is done the box closes with nothing typed in it lost."""
    page = signed_in
    document = make_audiobook(page, live)
    path = Path(live.config.work_root) / document / "captures.json"
    held: list[Route] = []

    def hold(route: Route) -> None:
        if route.request.method == "DELETE":
            held.append(route)
        else:
            route.continue_()

    page.route("**/api/v1/documents/*/captures/*", hold)
    panel_beside(page)
    at_sentence(page)
    for words, answer in (("First.", "refused"), ("Second.", "removed")):
        page.keyboard.press("n")
        page.locator("#capture-composer textarea").fill(words)
        page.keyboard.press("Control+Enter")
        told(page, "Note saved: page 1.")
        made = rows(page).filter(has_text=words).get_attribute("data-capture")
        row = page.locator(f'#capture-list li[data-capture="{made}"]')
        row.get_by_role("button", name="Edit note").click()
        box = row.locator("textarea")
        expect(box).to_have_value(words)
        page.locator("#capture-undo").click()
        for _ in range(200):  # the handler runs while the page is waited on
            if held:
                break
            page.wait_for_timeout(25)
        assert len(held) == 1, answer
        expect(box).not_to_be_editable()
        expect(box).to_have_attribute("aria-busy", "true")
        expect(row.locator(".cp-left")).to_have_text("Removing this note…")
        box.click()
        page.keyboard.type(" And more.")
        expect(box).to_have_value(words)  # nothing typed went in, so nothing goes out
        if answer == "refused":
            held.pop().abort("connectionrefused")
            expect(box).to_be_editable()
            expect(box).to_have_attribute("aria-busy", "false")
            expect(row.locator(".cp-left")).to_have_text("")
            box.press_sequentially(" Kept.")
            expect(box).to_have_value(f"{words} Kept.")
            page.keyboard.press("Control+Enter")
            told(page, "Note saved: page 1.")
            nobody_focused(page)
            page.keyboard.press("ArrowRight")  # on to the next sentence's note
            page.keyboard.press("ArrowRight")
        else:
            held.pop().continue_()
            told(page, "Note removed.")
            expect(page.locator("#capture-list textarea")).to_have_count(0)
            expect(tab(page)).to_have_text("Captures (1)")
    page.unroute("**/api/v1/documents/*/captures/*")
    notes = [c["text"] for c in json.loads(path.read_text(encoding="utf-8"))["captures"]]
    assert notes == ["First. Kept."]


def test_every_capture_state_has_an_icon_and_a_word_and_passes_axe(
    signed_in: Page, live: Live
) -> None:
    """#955: found, not read, not found and no audiobook, side by side in the Captures
    tab; each state but found has an icon beside its word; axe in light and dark."""
    page = signed_in
    document = make_audiobook(page, live)
    work = Path(live.config.work_root) / document
    panel_beside(page)
    at_sentence(page)
    page.keyboard.press("q")
    told(page, "Quote captured: page 1.")
    nobody_focused(page)
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("m")
    told(page, "Marked: page 1.")
    # a sentence of the reference list, which this audiobook leaves out, and one it lost
    blocks = json.loads((work / "document.json").read_text(encoding="utf-8"))["blocks"]
    unread = len(blocks) - 1
    assert blocks[unread]["text"] == "Smith, J. 2020. A book about things."
    path = work / "captures.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    for id_, text, block in (("d" * 16, blocks[unread]["text"], unread),
                             ("f" * 16, "Not in here.", 0)):  # fmt: skip
        other = json.loads(json.dumps(data["captures"][0]))
        other.update(id=id_, type="note", text="Still mine.")
        other["anchor"] = {"block": block, "start": 0, "end": len(text), "text": text}
        data["captures"].append(other)
    path.write_text(json.dumps(data), encoding="utf-8")
    page.reload()
    open_side_panel(page)  # never remembered (#2302)
    page.locator("#tab-captures").click()
    expect(rows(page)).to_have_count(4)
    (work / "audio.json").unlink()
    mark = rows(page).filter(has_text="Mark")
    mark.get_by_role("button", name="Remove").click()
    told(page, "Mark removed.")
    page.locator("#capture-undo").click()
    told(page, "Put back.")
    expect(rows(page)).to_have_count(4)
    states = {
        "d" * 16: "Not read in this audiobook",
        "f" * 16: "Not found in this audiobook",
    }
    for id_, word in states.items():
        notice = page.locator(f'#capture-list li[data-capture="{id_}"] .cp-state')
        expect(notice).to_contain_text(word)
        expect(notice.locator("svg")).to_have_count(1)
    put_back = rows(page).filter(has_text="Mark").locator(".cp-state")
    expect(put_back).to_contain_text("This document has no audiobook now")
    expect(put_back.locator("svg")).to_have_count(1)
    expect(rows(page).filter(has_text="Quote to cite").locator(".cp-at")).to_be_visible()
    check_axe(page, "listen, captures in every state")


def test_a_capture_put_back_with_no_audiobook_is_labelled_so_and_listed_last(
    signed_in: Page, live: Live
) -> None:
    """The audiobook went away behind the page: Remove and Undo still work, and the capture
    put back says so with its own word and icon, after the ones placed (#934)."""
    page = signed_in
    document = make_audiobook(page, live)
    panel_beside(page)
    at_sentence(page)
    page.keyboard.press("q")
    told(page, "Quote captured: page 1.")
    nobody_focused(page)
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("m")
    told(page, "Marked: page 1.")
    page.locator("#tab-captures").click()
    expect(rows(page)).to_have_count(2)
    (Path(live.config.work_root) / document / "audio.json").unlink()
    quote = rows(page).filter(has_text="Quote to cite")
    quote.get_by_role("button", name="Remove").click()
    told(page, "Quote removed.")
    page.locator("#capture-undo").click()
    told(page, "Put back.")
    expect(rows(page)).to_have_count(2)
    last = rows(page).nth(1)
    expect(last.locator(".cp-kind")).to_have_text("Quote to cite")
    expect(last.locator(".cp-state")).to_have_text(
        "This document has no audiobook now. The sentence and what you wrote are kept."
    )
    expect(last.locator(".cp-state svg")).to_have_count(1)
    expect(last).not_to_contain_text("Not found")
    expect(last.get_by_role("button", name="Play from here")).to_have_count(0)
    expect(rows(page).nth(0).locator(".cp-kind")).to_have_text("Mark")


def test_play_from_here_and_a_capture_not_found_is_listed_without_it(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    document = make_audiobook(page, live)
    target = at_sentence(page, 3)
    page.keyboard.press("q")
    expect(said(page)).to_have_text("Quote captured: page 1.")
    path = Path(live.config.work_root) / document / "captures.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    lost = dict(data["captures"][0])
    lost.update(id="f" * 16, type="note", text="Still mine.")
    lost["anchor"] = {"block": 0, "start": 0, "end": 12, "text": "Not in here."}
    data["captures"].insert(0, lost)
    path.write_text(json.dumps(data), encoding="utf-8")
    page.reload()
    open_side_panel(page)  # closed until P or its button (#2302)
    page.locator("#tab-captures").click()
    expect(rows(page)).to_have_count(2)
    found, missing = rows(page).nth(0), rows(page).nth(1)
    expect(found.locator(".cp-kind")).to_have_text("Quote to cite")
    expect(missing.locator(".cp-kind")).to_have_text("Note")
    expect(missing).to_contain_text("Not found in this audiobook")
    expect(missing).to_contain_text("Still mine.")
    expect(missing.get_by_role("button", name="Play from here")).to_have_count(0)
    expect(found.locator(".cp-at")).to_have_text(re.compile(r"^Chapter \d+ · \d+:\d\d$"))
    assert page.locator("#text .s.now").count() == 0 or highlighted_sentence(page) != target
    found.get_by_role("button", name="Play from here").click()
    expect(page.locator("#text .s.now")).to_have_id(target)
    assert paused(page)  # keeps play or pause


def test_with_the_keys_off_the_letters_do_nothing_and_the_buttons_work(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    make_audiobook(page, live)
    page.context.add_cookies([{"name": "sci2audio-keys", "value": "off", "url": live.url}])
    page.reload()
    page.locator("#next-sentence").click()
    page.locator("#next-sentence").click()
    page.wait_for_function("() => document.querySelector('#text .s.now') !== null")
    for key in "nqm":
        page.keyboard.press(key)
    expect(tab(page)).to_have_text("Captures (0)")
    expect(page.locator(".capkeys kbd")).to_have_count(0)
    page.locator("#capture-quote").click()
    expect(tab(page)).to_have_text("Captures (1)")
    expect(page.locator("#capture-quote")).to_have_attribute("aria-pressed", "true")


def test_in_focus_listening_q_flags_the_stage_and_n_leaves_for_the_box(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    make_audiobook(page, live)
    sentence = at_sentence(page)
    page.keyboard.press("f")
    expect(page.locator("#focus-view")).to_be_visible()
    for word in ("Note", "Quote", "Mark"):
        expect(page.locator(".focus-foot")).to_contain_text(word)
    page.keyboard.press("q")
    expect(said(page)).to_have_text("Quote captured: page 1.")
    staged = page.locator("#focus-flags .flag.f-quote")
    expect(staged).to_be_visible()
    box, now = staged_boxes(page, "quote")
    assert box["x"] >= now["x"] + now["width"] - 1  # right of the stage's sentence
    page.keyboard.press("n")
    expect(page.locator("#focus-view")).to_be_hidden()
    expect(page.get_by_role("textbox", name="Your note on this sentence")).to_be_focused()
    page.keyboard.press("Escape")
    assert [f["kind"] for f in flags_at(page, sentence)] == ["quote"]


def test_two_quick_presses_set_and_remove_in_order(signed_in: Page, live: Live) -> None:
    page = signed_in
    make_audiobook(page, live)
    sentence = at_sentence(page)
    page.keyboard.press("m")
    page.keyboard.press("m")  # before the first answer came back
    expect(said(page)).to_have_text("Mark removed.")
    expect(tab(page)).to_have_text("Captures (0)")
    assert flags_at(page, sentence) == []


def test_a_key_early_in_a_sentence_takes_the_one_that_just_ended(
    signed_in: Page, live: Live
) -> None:
    """Within 1.2 s of a new sentence, while the voice reads, a key means the one heard."""
    page = signed_in
    make_audiobook(page, live)
    sentences = order(page)
    nobody_focused(page)
    page.locator(f"#{sentences[3]}").click()  # plays from its start
    page.wait_for_function("() => !document.getElementById('audio').paused")
    page.keyboard.press("q")
    expect(said(page)).to_have_text("Quote captured: page 1.")
    page.locator("#play").click()
    expect(page.locator("#capture-flags [data-for]")).to_have_attribute("data-for", sentences[2])


def test_the_undo_ends_after_sixty_seconds_and_with_the_next_capture(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    page.clock.install()
    make_audiobook(page, live)
    at_sentence(page)
    page.keyboard.press("m")
    expect(page.locator("#capture-undo")).to_be_visible()
    page.clock.fast_forward(59_000)
    expect(page.locator("#capture-undo")).to_be_visible()
    page.clock.fast_forward(2_000)
    expect(toast(page)).to_be_hidden()
    page.keyboard.press("q")
    expect(tab(page)).to_have_text("Captures (2)")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("m")  # the next capture: the toast is the new one's
    expect(tab(page)).to_have_text("Captures (3)")
    page.locator("#capture-undo").click()
    expect(tab(page)).to_have_text("Captures (2)")
    expect(page.locator("#capture-mark")).to_have_attribute("aria-pressed", "false")


def test_the_sounds_play_unless_switched_off_in_settings(signed_in: Page, live: Live) -> None:
    page = signed_in
    page.add_init_script(COUNT_TONES)
    make_audiobook(page, live)
    listen = page.url
    at_sentence(page)
    page.keyboard.press("q")
    expect(said(page)).to_have_text("Quote captured: page 1.")
    page.keyboard.press("m")
    expect(said(page)).to_have_text("Marked: page 1.")
    assert page.evaluate("() => window.tones") == [880, 990]  # each type its own tone
    page.goto(f"{live.url}/settings")
    switch = page.get_by_role("switch", name="Play a short sound when something is captured")
    expect(switch).to_be_checked()
    expect(page.locator("#sounds-save-line")).to_be_hidden()  # it saves itself (#2468)
    with saving(page, "/appearance"):
        switch.uncheck()
    page.reload()
    expect(switch).not_to_be_checked()
    check_axe(page, "settings with the sounds switch")
    page.goto(listen)
    at_sentence(page, 3)
    page.keyboard.press("m")
    expect(said(page)).to_have_text("Marked: page 1.")
    assert page.evaluate("() => window.tones") == []


def test_a_new_flag_slides_out_and_with_reduced_motion_it_just_stands(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    make_audiobook(page, live)
    sentence = at_sentence(page)
    page.keyboard.press("m")
    expect(said(page)).to_have_text("Marked: page 1.")
    flag = page.locator(f'#capture-flags [data-for="{sentence}"]')
    assert flag.evaluate("(f) => getComputedStyle(f).transitionDuration").startswith("0.45s")
    page.emulate_media(reduced_motion="reduce")
    page.keyboard.press("q")
    expect(said(page)).to_have_text("Quote captured: page 1.")
    for each in flag.all():
        assert each.evaluate("(f) => getComputedStyle(f).transitionDuration") == "0s"
        assert each.evaluate("(f) => getComputedStyle(f).transform") == "none"
    assert toast(page).evaluate("(t) => getComputedStyle(t).animationName") == "none"
    page.emulate_media(reduced_motion="no-preference")


def test_no_highlighter_on_a_button_and_every_state_has_a_word(signed_in: Page, live: Live) -> None:
    """DESIGN.md, the Highlighter Rule: the colour stands on the key's flag only; a pressed
    key says so by its border and aria-pressed, never by a highlighter fill."""
    page = signed_in
    make_audiobook(page, live)
    at_sentence(page)
    before = colours(page, "#capture-mark")
    page.keyboard.press("m")
    expect(page.locator("#capture-mark")).to_have_attribute("aria-pressed", "true")
    after = colours(page, "#capture-mark")
    assert before[0] == after[0]  # the button's own background does not change
    highlighters = page.evaluate(
        """() => ['--hl-read', '--hl-note', '--hl-quote', '--hl-card', '--hl-mark'].map((name) => {
            const probe = document.createElement('span');
            probe.style.background = `var(${name})`;
            document.body.append(probe);
            const colour = getComputedStyle(probe).backgroundColor;
            probe.remove();
            return colour;
        })"""
    )
    backgrounds = page.evaluate(
        """() => [...document.querySelectorAll('button, [role="tab"], nav a, .chip')]
            .map((e) => getComputedStyle(e).backgroundColor)"""
    )
    assert not set(backgrounds) & set(highlighters)
    for kind, word in (("note", "Note"), ("quote", "Quote"), ("card", "Card"), ("mark", "Mark")):
        key = page.locator(f"#capture-{kind}")
        expect(key).to_have_accessible_name(re.compile(word))
        expect(key.locator("svg")).to_have_count(1)  # an icon and a word


def test_at_1440_and_1280_px_the_keys_and_flags_fit_and_below_the_panel_overlays(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    make_audiobook(page, live)
    for width in (1440, 1280):
        page.set_viewport_size({"width": width, "height": 900})
        page.evaluate(
            "() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))"
        )
        sentence = at_sentence(page, 1)
        page.keyboard.press("q")
        page.keyboard.press("m")
        page.keyboard.press("n")
        page.get_by_role("textbox", name="Your note on this sentence").fill("Fits.")
        page.keyboard.press("Control+Enter")
        expect(said(page)).to_have_text("Note saved: page 1.")
        page.keyboard.press("c")  # four flags side by side (#1691)
        page.get_by_role("textbox", name="The back of your card").fill("Fits too.")
        page.keyboard.press("Control+Enter")
        expect(said(page)).to_have_text("Card saved: page 1.")
        flags = [f["kind"] for f in flags_at(page, sentence)]
        assert flags == ["note", "quote", "card", "mark"]
        assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")
        end = gutter_end(page)
        for flag in page.locator(f'#capture-flags [data-for="{sentence}"]').all():
            box = flag.bounding_box()
            assert box is not None
            assert box["x"] + box["width"] <= end, (width, box, end)
        for kind in ("note", "quote", "card", "mark"):
            label = page.locator(f"#capture-{kind} .lbl").bounding_box()
            assert label is not None
            assert label["width"] > 1, (width, kind, label)
            expect(page.locator(f"#capture-{kind} kbd")).to_be_visible()
        expect(page.locator("#capture-note")).to_have_accessible_name(re.compile("Note"))
        for key in "qm":  # clear the sentence for the next width
            page.keyboard.press(key)
        page.locator("#tab-captures").click()
        for left in (1, 0):
            rows(page).first.get_by_role("button", name="Remove").click()
            expect(rows(page)).to_have_count(left)
    # below 1280 px the panel opens over the page and the reading column stays as it is
    page.set_viewport_size({"width": 1024, "height": 768})
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
    at_sentence(page, 1)
    still(page)  # the move scrolls to its sentence smoothly: measured at rest (#2403)
    column = page.locator("#text").bounding_box()
    page.keyboard.press("n")
    expect(page.locator("#context")).to_be_visible()
    expect(page.get_by_role("textbox", name="Your note on this sentence")).to_be_focused()
    assert page.locator("#text").bounding_box() == column
    page.keyboard.press("Escape")
    page.set_viewport_size({"width": 1280, "height": 720})


CAPTURE_WORDS = {
    "en": {
        "box": "Your note on this sentence",
        "saved": "Note saved: page 1.",
        "card_box": "The back of your card",
        "card_saved": "Card saved: page 1.",
        "keys": ("Note", "Quote", "Card", "Mark"),
        "remove": "Remove",
    },
    "de": {
        "box": "Ihre Notiz zu diesem Satz",
        "saved": "Notiz gespeichert: Seite 1.",
        "card_box": "Die Rückseite Ihrer Karte",
        "card_saved": "Karte gespeichert: Seite 1.",
        "keys": ("Notiz", "Zitat", "Karte", "Marke"),
        "remove": "Entfernen",
    },
}


@pytest.mark.parametrize(("language", "scheme"), [("en", "dark"), ("de", "light"), ("de", "dark")])
def test_at_1440_and_1280_px_the_capture_ui_fits_in_dark_and_german_with_axe(
    signed_in: Page, live: Live, language: str, scheme: str
) -> None:
    """#912: the dock's keys, the flags, the ticks and the note and card boxes at 1440 and
    1280 px in dark and in German (light English: the test above), each with axe in that
    scheme."""
    page = signed_in
    words = CAPTURE_WORDS[language]
    make_audiobook(page, live)
    page.set_extra_http_headers({"Accept-Language": language})
    page.emulate_media(color_scheme=scheme)
    page.reload()
    page.wait_for_load_state("load")
    expect(page.locator("html")).to_have_attribute("lang", language)
    problems: list[str] = []
    for width in (1440, 1280):
        where = f"listen, {language} {scheme} {width}"
        page.set_viewport_size({"width": width, "height": 900})
        page.evaluate(
            "() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))"
        )
        for kind, word in zip(("note", "quote", "card", "mark"), words["keys"], strict=True):
            key = page.locator(f"#capture-{kind}")
            expect(key).to_be_visible()
            expect(key).to_have_accessible_name(re.compile(word))
        sentence = at_sentence(page, 1)
        page.keyboard.press("q")
        page.keyboard.press("m")
        page.keyboard.press("n")
        box = page.get_by_role("textbox", name=words["box"])
        expect(box).to_be_focused()
        box.fill("Fits.")
        problems += axe_problems(page, f"{where}, the note box")
        page.keyboard.press("Control+Enter")
        expect(said(page)).to_have_text(words["saved"])
        page.keyboard.press("c")
        card = page.get_by_role("textbox", name=words["card_box"])
        expect(card).to_be_focused()
        card.fill("Fits.")
        problems += axe_problems(page, f"{where}, the card box")
        page.keyboard.press("Control+Enter")
        expect(said(page)).to_have_text(words["card_saved"])
        kinds = [f["kind"] for f in flags_at(page, sentence)]
        assert kinds == ["note", "quote", "card", "mark"], where
        assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth"), where
        end = gutter_end(page)
        for flag in page.locator(f'#capture-flags [data-for="{sentence}"]').all():
            flag_box = flag.bounding_box()
            assert flag_box is not None
            assert flag_box["x"] + flag_box["width"] <= end, where
        for kind in ("note", "quote", "card", "mark"):
            tick = page.locator(f"#capture-ticks rect.f-{kind}")
            expect(tick).to_have_count(1)
            tick_box = tick.bounding_box()
            assert tick_box is not None, (where, kind)
            assert tick_box["width"] > 0, (where, kind)
        problems += axe_problems(page, f"{where}, flags and ticks")
        for key in "qm":  # clear the sentence for the next width
            page.keyboard.press(key)
        page.locator("#tab-captures").click()
        for left in (1, 0):
            rows(page).first.get_by_role("button", name=words["remove"]).click()
            expect(rows(page)).to_have_count(left)
    assert problems == []
    page.emulate_media(color_scheme="light")
    page.set_extra_http_headers({})
    page.set_viewport_size({"width": 1280, "height": 720})


def test_the_panels_keyboard_order_over_the_page(signed_in: Page, live: Live) -> None:
    page = signed_in
    make_audiobook(page, live)
    page.set_viewport_size({"width": 1024, "height": 768})
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
    at_sentence(page)
    page.keyboard.press("n")
    box = page.get_by_role("textbox", name="Your note on this sentence")
    expect(box).to_be_focused()
    box.fill("Over the page.")
    page.keyboard.press("Control+Enter")
    edit = rows(page).first.get_by_role("button", name="Edit note")
    expect(edit).to_be_focused()
    # WebKit, like Safari, leaves buttons out of plain Tab: tab_key() moves to every item (#496)
    page.keyboard.press(f"Shift+{tab_key(page)}")
    expect(rows(page).first.get_by_role("button", name="Play from here")).to_be_focused()
    page.keyboard.press(tab_key(page))
    page.keyboard.press(tab_key(page))
    expect(rows(page).first.get_by_role("button", name="Remove")).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.locator("#context")).to_be_hidden()
    page.set_viewport_size({"width": 1280, "height": 720})


def test_the_captures_tab_passes_axe_in_light_dark_and_german(signed_in: Page, live: Live) -> None:
    page = signed_in
    make_audiobook(page, live)
    at_sentence(page)
    page.keyboard.press("q")
    page.keyboard.press("m")
    page.keyboard.press("n")
    page.get_by_role("textbox", name="Your note on this sentence").fill("A note.")
    check_axe(page, "listen, the note box")
    page.keyboard.press("Control+Enter")
    expect(rows(page).first.locator(".cp-note")).to_have_text("A note.")  # stored (#506)
    page.keyboard.press("c")
    page.get_by_role("textbox", name="The back of your card").fill("A card.")
    for theme in ("light", "dark"):
        page.emulate_media(color_scheme=theme)
        check_axe(page, f"listen, the card box, {theme}")
    page.emulate_media(color_scheme="light")
    page.keyboard.press("Control+Enter")
    expect(page.locator('#capture-list > li[data-kind="card"] .cp-note')).to_have_text("A card.")
    for theme in ("light", "dark"):
        page.emulate_media(color_scheme=theme)
        check_axe(page, f"listen, captures tab, {theme}")
    page.emulate_media(color_scheme="light")
    page.set_extra_http_headers({"Accept-Language": "de"})
    page.reload()
    open_side_panel(page)  # never remembered (#2302)
    page.locator("#tab-captures").click()
    expect(tab(page)).to_have_text("Fundstücke (4)")
    expect(rows(page).first.get_by_role("button", name="Notiz bearbeiten")).to_be_visible()
    card_row = page.locator('#capture-list > li[data-kind="card"]')
    expect(card_row.get_by_role("button", name="Karte bearbeiten")).to_be_visible()
    expect(page.locator(".capkeys")).to_have_attribute("aria-label", "Festhalten")
    for kind, word in (("note", "Notiz"), ("quote", "Zitat"), ("card", "Karte"), ("mark", "Marke")):
        expect(page.locator(f"#capture-{kind}")).to_contain_text(word)
    check_axe(page, "listen, captures tab, German")
    page.set_extra_http_headers({})


def test_a_broken_captures_file_is_named_and_left_alone(signed_in: Page, live: Live) -> None:
    page = signed_in
    document = make_audiobook(page, live)
    path = Path(live.config.work_root) / document / "captures.json"
    path.write_text("{broken", encoding="utf-8")
    page.reload()
    open_side_panel(page)  # closed until P or its button (#2302)
    page.locator("#tab-captures").click()
    expect(page.locator("#captures-broken")).to_contain_text(str(path))
    at_sentence(page)
    for kind in ("note", "quote", "mark"):
        expect(page.locator(f"#capture-{kind}")).to_be_disabled()
    page.keyboard.press("m")
    expect(page.locator("#message")).to_contain_text("can't be read")
    assert path.read_text(encoding="utf-8") == "{broken"


def test_the_v13_markers_show_on_the_listen_page_as_captures_after_the_carry_over(
    signed_in: Page, live: Live
) -> None:
    """#911 (#475): a document with only the v1.3 markers.json opens with each marker as a
    capture on its sentence: one without a note a mark, one with a note a note, each with
    its anchor's sentence; markers.json stays as it was."""
    from test_captures_page import captured
    from web_helpers import Marker, MarkerAnchor, markers_text

    page = signed_in
    made = captured(page, live)
    path = made["file"]
    work = path.parent
    stored = {c["type"]: c for c in json.loads(path.read_text(encoding="utf-8"))["captures"]}

    def marker(capture: dict[str, Any], note: str) -> Marker:
        a = capture["anchor"]
        anchor = MarkerAnchor(a["block"], a["start"], a["end"], a["text"])
        return Marker(capture["id"], capture["created"], capture["changed"], anchor, note)

    plain, noted = marker(stored["mark"], ""), marker(stored["quote"], "From v1.3.")
    raw = markers_text(made["document"], [plain, noted]).encode("utf-8")
    path.unlink()  # as v1.3 left the folder: markers.json, no captures.json
    (work / "markers.json").write_bytes(raw)
    page.reload()
    open_side_panel(page)  # closed until P or its button (#2302)
    page.locator("#tab-captures").click()
    expect(tab(page)).to_have_text("Captures (2)")
    expect(page.locator("#captures-broken")).to_have_count(0)
    mark = page.locator(f'#capture-list li[data-capture="{plain.id}"]')
    note = page.locator(f'#capture-list li[data-capture="{noted.id}"]')
    expect(mark).to_have_attribute("data-kind", "mark")
    expect(note).to_have_attribute("data-kind", "note")
    expect(mark.locator(".cp-text")).to_have_text(plain.anchor.text)
    expect(note.locator(".cp-text")).to_have_text(noted.anchor.text)
    expect(note.locator(".cp-note")).to_have_text("From v1.3.")
    for row in (mark, note):
        expect(row.locator(".cp-at")).to_be_visible()  # found on its sentence
    # on the text: the mark's sentence and the note's carry their flags
    expect(page.locator(f'#capture-flags [data-for="{made["elements"]["mark"]}"]')).to_have_count(1)
    expect(page.locator(f'#capture-flags [data-for="{made["elements"]["quote"]}"]')).to_have_count(
        1
    )
    assert json.loads(path.read_text(encoding="utf-8"))["migrated_from"] == "markers.json"
    assert (work / "markers.json").read_bytes() == raw
    check_axe(page, "listen, the v1.3 markers carried over")


def test_markers_whose_carry_over_cannot_be_written_say_so_on_n_q_and_m(
    signed_in: Page, live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#910: a full disk while the v1.3 markers are carried over: the page names
    markers.json, and N, Q and M each say the captures could not be saved, never that a
    captures file can't be read."""
    from web_helpers import markers_text

    from sci2audio.app import files

    def full(partial: Path, content: str | bytes) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    page = signed_in
    document = make_audiobook(page, live)
    work = Path(live.config.work_root) / document
    raw = markers_text(document, []).encode("utf-8")
    (work / "markers.json").write_bytes(raw)
    monkeypatch.setattr(files, "_write_partial", full)
    page.reload()
    open_side_panel(page)  # closed until P or its button (#2302)
    page.locator("#tab-captures").click()
    note = page.locator("#captures-broken")
    expect(note).to_contain_text("could not be saved as captures")
    expect(note).to_contain_text(str(work / "markers.json"))
    at_sentence(page)
    message = page.locator("#message")
    for key in "nqm":
        page.evaluate("() => { document.activeElement?.blur(); }")
        page.evaluate("() => { document.getElementById('message').textContent = ''; }")
        page.keyboard.press(key)
        expect(message).to_have_text("sci2audio could not save your captures.")
    expect(page.get_by_role("textbox", name="Your note on this sentence")).to_have_count(0)
    assert (work / "markers.json").read_bytes() == raw
    assert not (work / "captures.json").exists()


def at_words(page: Page, words: str) -> None:
    """Move sentence by sentence, paused, until the one being read holds `words`."""
    nobody_focused(page)
    for _ in range(12):
        page.keyboard.press("ArrowRight")
        page.wait_for_function("() => document.querySelector('#text .s.now') !== null")
        if words in page.locator("#text .s.now").inner_text():
            return
    raise AssertionError(f"no sentence with {words!r}")


def test_the_toast_names_the_pdf_page_and_no_page_for_a_text(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#888: for a PDF the toast names the page on which the sentence starts, in English
    and German; for a text it names none."""
    page = signed_in
    pdf = make_pdf(
        [
            Text("Introduction", 72, 80, size=14),
            Text("Sleep came late on the first night.", 72, 100, size=11),
        ],
        [
            Text("Methods", 72, 80, size=14),
            Text("We measured reaction times twice.", 72, 100, size=11),
        ],
    )
    listen_to(page, live, tmp_path / "two.pdf", pdf)
    at_words(page, "first night")
    page.keyboard.press("m")
    told(page, "Marked: page 1.")
    at_words(page, "twice")
    page.keyboard.press("q")
    told(page, "Quote captured: page 2.")
    expect(page.locator("#message")).to_have_text("Quote captured: page 2.")  # read out
    check_axe(page, "listen, the toast with a page")
    page.set_extra_http_headers({"Accept-Language": "de"})
    page.reload()
    at_words(page, "twice")
    page.keyboard.press("n")
    page.get_by_role("textbox", name="Ihre Notiz zu diesem Satz").fill("Warum zweimal?")
    page.keyboard.press("Control+Enter")
    told(page, "Notiz gespeichert: Seite 2.")
    page.set_extra_http_headers({})
    page.goto(live.url)
    listen_to(page, live, tmp_path / "note.md", b"# Notes\n\nSleep came late. We slept twice.\n")
    at_words(page, "twice")
    page.keyboard.press("q")
    told(page, "Quote captured.")
    check_axe(page, "listen, the toast without a page")


def tab_row(page: Page) -> dict[str, Any]:
    """The panel's tab row: each tab's top and height, the row's height, and whether every
    tab ends before the close button."""
    found: dict[str, Any] = page.evaluate(
        """() => {
            const row = document.querySelector('#context .context-tabs');
            const tabs = [...row.querySelectorAll('[role="tab"]')];
            const close = document.getElementById('panel-close').getBoundingClientRect();
            const boxes = tabs.map((tab) => tab.getBoundingClientRect());
            return {
                tops: boxes.map((box) => box.top),
                heights: boxes.map((box) => box.height),
                row: row.getBoundingClientRect().height,
                fits: boxes.every((box) => box.right <= close.left),
                widths: boxes.map((box) => box.width),
                room: close.left - row.getBoundingClientRect().left,
            };
        }"""
    )
    return found


def on_one_row(page: Page, case: str) -> None:
    """Every panel tab one line high, side by side on one row, left of the close button."""
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
    row = tab_row(page)
    where = f"{case}: {row}"
    assert len(set(row["tops"])) == 1, where  # no tab on a second row
    assert set(row["heights"]) == {44}, where  # each tab one line high
    assert row["row"] == 43, where  # one tab high, on the hairline it overlaps
    assert row["fits"], where


def test_the_panels_tabs_stay_on_one_line_in_german_and_english(
    signed_in: Page, live: Live
) -> None:
    """#889: at 1280 and 1440 px, light and dark, in English and German, every panel tab
    stays on one line, the third one with its count too."""
    page = signed_in
    make_audiobook(page, live)
    at_sentence(page)
    page.keyboard.press("q")
    page.keyboard.press("m")
    page.keyboard.press("n")
    page.get_by_role("textbox", name="Your note on this sentence").fill("Three.")
    page.keyboard.press("Control+Enter")
    expect(tab(page)).to_have_text("Captures (3)")
    for language, third in (("de", "Fundstücke (3)"), ("en", "Captures (3)")):
        page.set_extra_http_headers({"Accept-Language": language})
        page.reload()
        open_side_panel(page)  # over the pane at both widths (#2302), as wide as before
        expect(tab(page)).to_have_text(third)
        for width in (1280, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            for theme in ("light", "dark"):
                page.emulate_media(color_scheme=theme)
                on_one_row(page, f"{language} {width} {theme}")
    # a two-digit count fits too, in German at the narrower panel
    page.set_extra_http_headers({"Accept-Language": "de"})
    page.reload()
    page.set_viewport_size({"width": 1280, "height": 900})
    open_side_panel(page)
    page.evaluate("(words) => { document.getElementById('tab-captures').textContent = words; }",
                  "Fundstücke (32)")  # fmt: skip
    expect(tab(page)).to_have_text("Fundstücke (32)")
    on_one_row(page, "de 1280, two digits")
    page.emulate_media(color_scheme="light")
    page.set_extra_http_headers({})
    page.set_viewport_size({"width": 1280, "height": 720})


def test_the_panels_tabs_stay_on_one_line_with_a_three_digit_count(
    signed_in: Page, live: Live
) -> None:
    """#1000: at 1280 and 1440 px, in German and English, a count of 999 keeps every tab
    on one line, at 13 px text or more, and the tab's name still says the whole number."""
    page = signed_in
    make_audiobook(page, live)
    at_sentence(page)
    page.keyboard.press("q")
    expect(tab(page)).to_have_text("Captures (1)")
    for language, name in (("de", "Fundstücke (999)"), ("en", "Captures (999)")):
        page.set_extra_http_headers({"Accept-Language": language})
        page.reload()
        open_side_panel(page)  # over the pane at both widths (#2302), as wide as before
        # the tab in the page's own words for 999 captures (player.js, drawList), without
        # making 999 of them
        page.evaluate(
            "() => { document.getElementById('tab-captures').textContent ="
            " tr('capture.tab_count', { n: 999 }); }"
        )
        expect(tab(page)).to_have_text(name)
        expect(tab(page)).to_have_accessible_name(name)
        assert page.evaluate(
            "() => [...document.querySelectorAll('#context [role=tab]')]"
            ".map((t) => parseFloat(getComputedStyle(t).fontSize))"
        ) == [13, 13, 13]
        for width in (1280, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            for theme in ("light", "dark"):
                page.emulate_media(color_scheme=theme)
                on_one_row(page, f"{language} {width} {theme}, three digits")
    page.emulate_media(color_scheme="light")
    page.set_extra_http_headers({})
    page.set_viewport_size({"width": 1280, "height": 720})


def test_the_shelf_item_of_the_document_follows_its_captures(signed_in: Page, live: Live) -> None:
    """#962: on the Listen page the rail's item of this document shows its flags and counts
    as captures are added and removed, drawn as the server draws them after a reload."""
    page = signed_in
    make_audiobook(page, live)
    page.reload()  # opened now, so the shelf holds it
    item = page.locator(".shelf a[aria-current='page']")
    expect(item).to_have_count(1)
    expect(item.locator(".flagstrip")).to_have_count(0)
    at_sentence(page)
    page.keyboard.press("q")
    told(page, "Quote captured: page 1.")
    expect(item).to_have_accessible_name(re.compile(r"1 quote$"))
    page.keyboard.press("m")
    told(page, "Marked: page 1.")
    expect(item).to_have_accessible_name(re.compile(r"1 quote, 1 mark$"))
    expect(item.locator(".flagstrip .num")).to_have_text(["1", "1"])
    strip = "(a) => [a.querySelector('.flagstrip').outerHTML, a.lastElementChild.outerHTML]"
    drawn = item.evaluate(strip)
    page.reload()  # the item may now be Continue listening: its strip is drawn alike
    assert item.evaluate(strip) == drawn
    at_sentence(page)
    page.keyboard.press("q")  # the same sentence: the quote goes
    told(page, "Quote removed.")
    expect(item).to_have_accessible_name(re.compile(r"1 mark$"))
    expect(item.locator(".flag")).to_have_count(1)
    page.keyboard.press("m")
    told(page, "Mark removed.")
    expect(item.locator(".flagstrip")).to_have_count(0)
    expect(item.locator(".visually-hidden")).to_have_count(0)
    page.locator("#capture-undo").click()
    told(page, "Put back.")
    expect(item).to_have_accessible_name(re.compile(r"1 mark$"))
    check_axe(page, "listen, the shelf with its flags")
