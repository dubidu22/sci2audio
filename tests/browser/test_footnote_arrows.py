"""Back and forward arrows in the footnote strip's head (#2314, spec #2294 decision 13).

They step through the notes the voice has passed by group, the notes one sentence shows at
once, up to the group of the sentence being read, and never move the audio. The strip goes
back to following the voice when the next note's sentence starts, and on a rewind or a jump.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from playwright.sync_api import Locator, Page, expect
from test_figures_pane import frames, move_to
from test_footnote_strip import (
    LISTEN,
    LONG,
    WIDE,
    audio_state,
    box,
    chunks_of,
    later_marks,
    notes_of,
    open_notes,
    strip_minimised,
    wait_reading,
    wait_shown,
)

from conftest import Live, at_rest, check_axe, click_focuses, tab_key

# three groups: one note after "It works.", two after "It holds.", one after "It ends."
GROUPED = (
    b"# Paper\n\nIt works.[^a] It holds.[^b][^c] It ends.[^d] Done.\n\n" + LONG + b"\n\n"
    b"[^a]: A short note.\n\n[^b]: Second note. With two sentences.\n\n[^c]: Third.\n\n"
    b"[^d]: The fourth note.\n"
)


def arrows(page: Page) -> tuple[Locator, Locator]:
    strip = page.get_by_role("region", name="Footnotes")
    return (
        strip.get_by_role("button", name="Earlier footnote"),
        strip.get_by_role("button", name="Later footnote"),
    )


def at_ends(page: Page, first: bool, last: bool) -> None:
    """Whether Back is at the first group and Forward at the current one: disabled there."""
    back, forward = arrows(page)
    expect(back).to_be_enabled(enabled=not first)
    expect(forward).to_be_enabled(enabled=not last)


def voice_at(page: Page, time: float) -> None:
    """The voice has read on to `time`: the audio's own time moves, without a jump."""
    page.evaluate(
        """(time) => new Promise((done) => {
            const data = JSON.parse(document.getElementById('player-data').textContent);
            const audio = document.getElementById('audio');
            audio.addEventListener('seeked', () => done(), { once: true });
            audio.currentTime = time - data.chapters[0].offset;
        })""",
        time,
    )
    frames(page)


def voice_stands(page: Page, time: float) -> list[Any]:
    """The paused audio once a move to `time` has reached it: what an arrow must not change."""
    page.wait_for_function(
        """(time) => {
            const audio = document.getElementById('audio');
            return !audio.seeking && Math.abs(audio.currentTime - time) < 0.05;
        }""",
        arg=time,
    )
    return audio_state(page)


def groups_of(page: Page) -> tuple[list[dict[str, Any]], list[list[int]]]:
    """The notes' records, and the blocks of each group in reading order."""
    notes = notes_of(page)
    a, b, c, d = notes
    assert b["show"][:2] == c["show"][:2]
    return notes, [[a["block"]], [b["block"], c["block"]], [d["block"]]]


def test_the_arrows_step_by_group_up_to_the_current_one_and_leave_the_audio(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_notes(page, live, tmp_path, data=GROUPED)
    notes, (first, second, third) = groups_of(page)
    back, forward = arrows(page)
    # before the first note there is nothing to step to
    wait_shown(page, [])
    at_ends(page, True, True)
    # at the first group, neither: a later note is not reached yet
    move_to(page, notes[0]["show"][0] + 0.001)
    wait_shown(page, first)
    at_ends(page, True, True)
    move_to(page, notes[3]["show"][0] + 0.001)
    wait_shown(page, third)
    at_ends(page, False, True)
    before = voice_stands(page, notes[3]["show"][0] + 0.001)
    back.click()
    wait_shown(page, second)  # the two notes of one sentence together
    at_ends(page, False, False)
    back.click()
    wait_shown(page, first)
    at_ends(page, True, False)
    # at its end the button keeps the focus, and does nothing; in Safari the click gave it
    # none (#498), so there the keys reach it as a person's would
    if click_focuses(page):
        expect(back).to_be_focused()
    else:
        back.focus()
    page.keyboard.press("Enter")
    frames(page)
    wait_shown(page, first)
    forward.click()
    wait_shown(page, second)
    forward.click()
    wait_shown(page, third)
    at_ends(page, False, True)
    if click_focuses(page):
        expect(forward).to_be_focused()
    else:
        forward.focus()
    page.keyboard.press("Enter")
    frames(page)
    wait_shown(page, third)
    assert audio_state(page) == before
    assert not live.outside


def test_the_strip_returns_when_the_next_note_s_sentence_starts(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 13: the voice reading on through the current notes leaves the earlier
    one the listener looks at; the next note's sentence takes the strip back."""
    page = signed_in
    open_notes(page, live, tmp_path, data=GROUPED)
    notes, (first, second, third) = groups_of(page)
    back, _forward = arrows(page)
    chunks = chunks_of(page)
    move_to(page, notes[1]["show"][0] + 0.001)
    wait_shown(page, second)
    back.click()
    wait_shown(page, first)
    for note in notes[1:3]:  # both current notes are read meanwhile
        voice_at(page, chunks[note["last"]][0] + 0.001)
        wait_reading(page, [note["block"]])
        wait_shown(page, first)
    at_ends(page, True, False)
    voice_at(page, notes[3]["show"][0] + 0.001)
    wait_shown(page, third)
    at_ends(page, False, True)
    assert not live.outside


def test_a_rewind_or_a_jump_while_browsing_shows_the_group_of_the_new_place(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_notes(page, live, tmp_path, data=GROUPED)
    notes, (first, second, third) = groups_of(page)
    back, _forward = arrows(page)
    move_to(page, notes[3]["show"][0] + 0.001)
    wait_shown(page, third)
    back.click()
    back.click()
    wait_shown(page, first)
    move_to(page, notes[3]["show"][0] + 0.1)  # a jump inside the current group's time
    wait_shown(page, third)
    at_ends(page, False, True)
    back.click()
    wait_shown(page, second)
    move_to(page, notes[0]["show"][0] + 0.001)  # a rewind
    wait_shown(page, first)
    at_ends(page, True, True)
    move_to(page, notes[1]["show"][0] + 0.001)
    back.click()
    wait_shown(page, first)
    page.locator("#text .s", has_text="paragraph 2,").click()  # a click on a sentence
    wait_shown(page, third)
    page.locator("#play").click()
    back.click()
    wait_shown(page, second)
    move_to(page, 0)  # before the first note: the quiet line
    wait_shown(page, [])
    at_ends(page, True, True)
    assert not live.outside


def test_the_arrows_go_on_from_the_note_a_number_showed(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """A number in the text shows one note alone (#2311): the arrows step from its group,
    and from a note the voice has not reached Back goes to the current group."""
    page = signed_in
    open_notes(page, live, tmp_path, data=GROUPED)
    notes, (first, second, third) = groups_of(page)
    back, forward = arrows(page)

    def number(note: dict[str, Any]) -> None:
        page.locator(f"#text .note-mark[data-note='{note['block']}']").click()
        wait_shown(page, [note["block"]])

    number(notes[3])  # before the first note no earlier one is there to go back to
    at_ends(page, True, True)
    move_to(page, notes[1]["show"][0] + 0.001)
    wait_shown(page, second)
    number(notes[3])
    at_ends(page, False, True)
    back.click()
    wait_shown(page, second)
    at_ends(page, False, True)
    number(notes[0])
    at_ends(page, True, False)
    forward.click()
    wait_shown(page, second)
    move_to(page, notes[3]["show"][0] + 0.001)
    wait_shown(page, third)
    number(notes[2])  # one of the two notes of "It holds."
    at_ends(page, False, False)
    back.click()
    wait_shown(page, first)
    assert not live.outside


def test_a_note_read_late_in_an_older_audiobook_is_the_current_group(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decisions 3 and 13: while a note is read after a later note's sentence, its
    group is the current one, where Forward stops."""
    page = signed_in
    open_notes(page, live, tmp_path)
    page.route(LISTEN, later_marks)
    page.reload()
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    a, b, c = notes_of(page)
    chunks = chunks_of(page)
    move_to(page, b["show"][0] + 0.001)
    wait_shown(page, [b["block"], c["block"]])
    at_ends(page, False, True)
    voice_at(page, chunks[a["hint"]][0] + 0.001)
    wait_shown(page, [a["block"]])
    at_ends(page, True, True)
    voice_at(page, chunks[a["last"] + 1][0] + 0.001)
    wait_shown(page, [b["block"], c["block"]])
    arrows(page)[0].click()
    wait_shown(page, [a["block"]])
    page.unroute(LISTEN)
    assert not live.outside


def test_the_keys_reach_both_arrows_and_the_bar_holds_none(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_notes(page, live, tmp_path, data=GROUPED)
    notes, (_first, second, third) = groups_of(page)
    back, forward = arrows(page)
    move_to(page, notes[3]["show"][0] + 0.001)
    wait_shown(page, third)
    before = voice_stands(page, notes[3]["show"][0] + 0.001)
    # after the handle, before the Skip footnotes switch
    page.locator("#footnotes-handle").focus()
    page.keyboard.press(tab_key(page))
    expect(back).to_be_focused()
    page.keyboard.press("Enter")
    wait_shown(page, second)
    page.keyboard.press(tab_key(page))
    expect(forward).to_be_focused()
    page.keyboard.press(" ")  # the button's, not the player's
    wait_shown(page, third)
    page.keyboard.press(tab_key(page))
    expect(page.locator("#skip-notes")).to_be_focused()
    assert audio_state(page) == before
    # the bar has no note to step through; the focus is not lost with the arrow
    back.focus()
    page.keyboard.press("Enter")
    wait_shown(page, second)
    page.keyboard.press("b")
    assert strip_minimised(page)
    expect(back).to_be_hidden()
    expect(forward).to_be_hidden()
    expect(page.locator("#footnotes .area-restore")).to_be_focused()
    page.locator("#footnotes .area-restore").click()
    expect(back).to_be_visible()
    wait_shown(page, second)
    assert not live.outside


def test_axe_passes_with_the_arrows_in_light_dark_and_german(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """At 1024 and 1440 px: at an end and between the two; the head keeps to one line."""
    page = signed_in
    open_notes(page, live, tmp_path, data=GROUPED)
    notes, (first, second, third) = groups_of(page)
    for language in ("en", "de"):
        if language == "de":
            page.set_extra_http_headers({"Accept-Language": "de"})
            page.reload()
            at_rest(page)
            expect(page.locator("#footnotes-back")).to_have_accessible_name("Frühere Fußnote")
            expect(page.locator("#footnotes-forward")).to_have_accessible_name("Spätere Fußnote")
        for width in (1024, 1440):
            page.set_viewport_size({"width": width, "height": 800})
            frames(page)
            move_to(page, notes[3]["show"][0] + 0.001)
            wait_shown(page, third)
            check_axe(page, f"listen, the strip's arrows at the current note, {language}, {width}")
            page.locator("#footnotes-back").click()
            wait_shown(page, second)
            check_axe(page, f"listen, the strip's arrows at an earlier note, {language}, {width}")
            assert not page.evaluate("() => document.documentElement.scrollWidth > innerWidth")
            middles = [
                found["y"] + found["height"] / 2
                for found in (
                    box(page, selector)
                    for selector in (
                        "#footnotes-heading",
                        "#footnotes-back",
                        "#footnotes-forward",
                        "#skip-notes",
                        "#footnotes .area-minimise",
                    )
                )
            ]
            assert max(middles) - min(middles) < 6, (language, width, middles)
            for selector in ("#footnotes-back", "#footnotes-forward"):
                target = box(page, selector)
                assert min(target["width"], target["height"]) >= 24, (selector, target)
            page.locator("#footnotes-back").click()
            wait_shown(page, first)
    page.set_extra_http_headers({})
    page.set_viewport_size(WIDE)
    assert not live.outside
