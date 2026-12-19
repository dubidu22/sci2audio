"""Keys G and B on the Listen page (#2319, spec #2294 decisions 20 and 24).

G folds the figures pane to its bar and brings it back, B the footnote strip, as their
buttons do, and the change is kept for every document as theirs is (#2317, #2318). The focus
stays where it was; only a focus inside the part that folds away goes to the bar's button, so
it is never lost to the page. Both keys keep the single keys' guards (#394). Focus listening
shows neither area: there the keys change what the page shows after it, and the status line
says so. The `?` sheet lists both. In the style of test_focus.py. Also here: after a click
in the pane or the strip, Space and the arrows are the player's (#2462).
"""

from __future__ import annotations

import re
from pathlib import Path

from playwright.sync_api import Page, expect
from test_figures_kept import kept
from test_figures_pane import frames, item_button, many_codes, minimised, move_to, shows
from test_focus import focusing, nobody_focused
from test_footnote_strip import notes_of, strip_minimised, wait_strip_kept
from test_play_footnote import play_button
from test_player import highlighted, listen_to, paused
from test_skip_footnotes import book_time, skip_switch

from conftest import Live, at_rest, check_axe

# a formula for the pane and a note for the strip
BOTH = (
    b"# One\n\nIt starts here.[^a] And it goes on.\n\n$$\na = b\n$$\n\n"
    b"It ends after the formula.\n\n[^a]: A short note.\n"
)


def open_both(page: Page, live: Live, tmp_path: Path) -> None:
    page.set_viewport_size({"width": 1440, "height": 900})
    listen_to(page, live, tmp_path / "both.md", BOTH)
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    assert not minimised(page)
    assert not strip_minimised(page)


def wait_both_kept(page: Page, state: str) -> None:
    """Until the pane's and the strip's cookies hold `state` (#2317, #2318): the page asks to
    keep each change at once, and a page left before then opens as it was kept before."""
    wait_strip_kept(page, state)
    for _ in range(200):
        if (kept(page) or "").split(":")[0] == state:
            break
        page.wait_for_timeout(50)
    assert (kept(page) or "").split(":")[0] == state


def focused_id(page: Page) -> str:
    return str(page.evaluate("() => document.activeElement?.id || document.activeElement?.tagName"))


def test_g_and_b_fold_and_restore_the_pane_and_the_strip_and_the_focus_stays(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 20: each key acts on its own area only, either way, as the buttons do;
    the focus stays where it was, on the page or on a control."""
    page = signed_in
    open_both(page, live, tmp_path)
    nobody_focused(page)
    page.keyboard.press("g")
    assert minimised(page)
    assert not strip_minimised(page)
    expect(page.locator("#figures .area-restore")).to_be_visible()
    assert focused_id(page) == "BODY"
    page.keyboard.press("G")
    assert not minimised(page)
    expect(page.locator("#figures .area-minimise")).to_be_visible()
    page.keyboard.press("b")
    assert strip_minimised(page)
    assert not minimised(page)
    expect(page.locator("#footnotes .area-restore")).to_be_visible()
    page.keyboard.press("B")
    assert not strip_minimised(page)
    assert focused_id(page) == "BODY"
    # on a control the focus stays on it, and the control does nothing
    play = page.locator("#play")
    play.focus()
    page.keyboard.press("g")
    page.keyboard.press("b")
    assert minimised(page)
    assert strip_minimised(page)
    expect(play).to_be_focused()
    expect(play).to_have_attribute("aria-label", "Play")
    page.keyboard.press("g")
    page.keyboard.press("b")
    assert not minimised(page)
    assert not strip_minimised(page)
    expect(play).to_be_focused()
    # F stays Focus listening
    nobody_focused(page)
    page.keyboard.press("f")
    assert focusing(page)
    page.keyboard.press("Escape")
    assert not live.outside


def test_a_focus_in_what_folds_away_goes_to_the_bar_s_button(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """The focus is never lost to the page: on the Minimise button, or in the pane's list,
    it goes to the bar's button, as a press of Minimise does; on the bar's button G gives it
    to Minimise. The strip's switch stays on the bar, and keeps it."""
    page = signed_in
    open_both(page, live, tmp_path)
    minimise = page.locator("#figures .area-minimise")
    restore = page.locator("#figures .area-restore")
    minimise.focus()
    page.keyboard.press("g")
    assert minimised(page)
    expect(restore).to_be_focused()
    page.keyboard.press("g")
    assert not minimised(page)
    expect(minimise).to_be_focused()
    page.locator("#figures-list").focus()
    page.keyboard.press("g")
    assert minimised(page)
    expect(restore).to_be_focused()
    page.keyboard.press("g")
    expect(minimise).to_be_focused()
    strip_list = page.locator("#footnotes-list")
    strip_list.focus()
    page.keyboard.press("b")
    assert strip_minimised(page)
    expect(page.locator("#footnotes .area-restore")).to_be_focused()
    page.keyboard.press("b")
    expect(page.locator("#footnotes .area-minimise")).to_be_focused()
    # the handle stays beside the bar: the focus stays on it
    handle = page.locator("#footnotes-handle")
    handle.focus()
    page.keyboard.press("b")
    assert strip_minimised(page)
    expect(handle).to_be_focused()
    page.keyboard.press("b")
    assert not strip_minimised(page)
    assert not live.outside


def test_a_change_by_key_is_kept_for_the_next_page(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """The keys go through the store the buttons use (#2317, #2318)."""
    page = signed_in
    open_both(page, live, tmp_path)
    nobody_focused(page)
    page.keyboard.press("b")
    page.keyboard.press("g")
    wait_both_kept(page, "minimised")
    page.reload()
    at_rest(page)
    assert minimised(page)
    assert strip_minimised(page)
    nobody_focused(page)
    page.keyboard.press("g")
    page.keyboard.press("b")
    wait_both_kept(page, "shown")
    page.reload()
    at_rest(page)
    assert not minimised(page)
    assert not strip_minimised(page)
    assert not live.outside


def test_g_and_b_follow_the_single_keys_guards(signed_in: Page, live: Live, tmp_path: Path) -> None:
    """Spec decision 20: nothing while a field is typed into, with ⌘, Ctrl or Alt held,
    while the `?` sheet is open, or with the keys switched off; a held key acts once. The
    buttons offer the keys only while they are on."""
    page = signed_in
    open_both(page, live, tmp_path)
    for button, letter in (("#figures .area-minimise", "G"), ("#footnotes .area-minimise", "B")):
        expect(page.locator(button)).to_have_attribute("aria-keyshortcuts", letter)
    for held in ("Control+g", "Alt+g", "Meta+g", "Control+b", "Alt+b", "Meta+b"):
        nobody_focused(page)
        page.keyboard.press(held)
    assert not minimised(page)
    assert not strip_minimised(page)
    # held: one press and three repeats, so a toggle on each would end where it began
    nobody_focused(page)
    for letter in ("g", "b"):
        for _ in range(4):
            page.keyboard.down(letter)
        page.keyboard.up(letter)
    assert minimised(page)
    assert strip_minimised(page)
    page.keyboard.press("g")
    page.keyboard.press("b")
    # the sheet open
    page.keyboard.press("?")
    sheet = page.locator("#keys")
    expect(sheet).to_be_visible()
    page.keyboard.press("g")
    page.keyboard.press("b")
    page.keyboard.press("Escape")
    expect(sheet).to_be_hidden()
    assert not minimised(page)
    assert not strip_minimised(page)
    # the keys switched off; the page opens as it was last left
    wait_both_kept(page, "shown")
    listen = page.url.removeprefix(live.url)
    page.goto(f"{live.url}/appearance?keys=off&back={listen}")
    expect(page.locator("html")).to_have_attribute("data-keys", "off")
    at_rest(page)
    for button in ("minimise", "restore"):
        for area in ("figures", "footnotes"):
            expect(page.locator(f"#{area} .area-{button}")).not_to_have_attribute(
                "aria-keyshortcuts", re.compile(".")
            )
    nobody_focused(page)
    page.keyboard.press("g")
    page.keyboard.press("b")
    page.wait_for_timeout(200)
    assert not minimised(page)
    assert not strip_minimised(page)
    page.goto(f"{live.url}/appearance?keys=on&back={listen}")
    expect(page.locator("html")).not_to_have_attribute("data-keys", "off")
    assert not live.outside


def test_in_focus_listening_g_and_b_change_what_shows_after_it_and_say_so(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 24: Focus shows no pane and no strip; the keys change the state the
    page shows after Focus, and the status line says so, since nothing on the screen does."""
    page = signed_in
    open_both(page, live, tmp_path)
    nobody_focused(page)
    page.keyboard.press("f")
    expect(page.locator("#focus-view")).to_be_focused()
    message = page.locator("#message")
    page.keyboard.press("g")
    expect(message).to_be_visible()
    expect(message).to_have_text("The figures pane will be minimised after Focus listening.")
    page.keyboard.press("b")
    expect(message).to_have_text("The footnote strip will be minimised after Focus listening.")
    expect(page.locator("#figures")).to_be_hidden()
    expect(page.locator("#footnotes")).to_be_hidden()
    assert focusing(page)
    expect(page.locator("#focus-view")).to_be_focused()
    page.keyboard.press("Escape")
    assert minimised(page)
    assert strip_minimised(page)
    expect(page.locator("#figures .area-restore")).to_be_visible()
    expect(page.locator("#footnotes .area-restore")).to_be_visible()
    page.keyboard.press("F")
    page.keyboard.press("G")
    expect(message).to_have_text("The figures pane will be shown after Focus listening.")
    page.keyboard.press("B")
    expect(message).to_have_text("The footnote strip will be shown after Focus listening.")
    page.keyboard.press("Escape")
    assert not minimised(page)
    assert not strip_minimised(page)
    frames(page)
    # back at its width beside the text, not left at the size Focus gave it
    assert page.locator("#figures").bounding_box()["width"] >= 240  # type: ignore[index]
    wait_both_kept(page, "shown")
    # in German
    page.set_extra_http_headers({"Accept-Language": "de"})
    page.reload()
    at_rest(page)
    nobody_focused(page)
    page.keyboard.press("f")
    page.keyboard.press("g")
    expect(message).to_have_text("Der Abbildungsbereich wird nach dem Fokus-Hören minimiert.")
    page.keyboard.press("g")
    expect(message).to_have_text("Der Abbildungsbereich wird nach dem Fokus-Hören gezeigt.")
    page.keyboard.press("b")
    expect(message).to_have_text("Der Fußnotenstreifen wird nach dem Fokus-Hören minimiert.")
    page.keyboard.press("b")
    expect(message).to_have_text("Der Fußnotenstreifen wird nach dem Fokus-Hören gezeigt.")
    page.keyboard.press("Escape")
    page.set_extra_http_headers({})
    assert not live.outside


def test_the_sheet_lists_g_and_b_and_axe_passes(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """In "Moving around", in English and German; axe on the sheet and on the Listen page in
    light, dark and German at 1024, 1280 and 1700 px, both areas shown and minimised."""
    page = signed_in
    open_both(page, live, tmp_path)
    events = shows(page)
    for language, rows in (
        ("en", ("Show or hide the figures pane", "Show or hide the footnote strip")),
        (
            "de",
            ("Abbildungsbereich zeigen oder ausblenden", "Fußnotenstreifen zeigen oder ausblenden"),
        ),
    ):
        if language == "de":
            page.set_extra_http_headers({"Accept-Language": "de"})
            page.reload()
            at_rest(page)
        nobody_focused(page)
        page.keyboard.press("?")
        sheet = page.locator("#keys")
        expect(sheet).to_be_visible()
        move = sheet.locator("h3", has_text="Moving around" if language == "en" else "Bewegen")
        group = move.locator("xpath=following-sibling::dl[1]")
        for said, letter in zip(rows, ("G", "B"), strict=True):
            row = group.locator("div", has=page.locator("dt", has_text=said))
            expect(row.locator("dd")).to_have_text(letter)
        check_axe(page, f"shortcuts sheet, {language}")
        page.keyboard.press("Escape")
        expect(sheet).to_be_hidden()
        for width in (1024, 1280, 1700):
            page.set_viewport_size({"width": width, "height": 900})
            frames(page)
            move_to(page, events[-1][0] + 0.2)
            for folded in (True, False):
                nobody_focused(page)
                if minimised(page) != folded:
                    page.keyboard.press("g")
                if strip_minimised(page) != folded:
                    page.keyboard.press("b")
                frames(page)
                assert minimised(page) is folded
                assert strip_minimised(page) is folded
                assert not page.evaluate("() => document.documentElement.scrollWidth > innerWidth")
                state = "minimised" if folded else "shown"
                check_axe(page, f"listen, pane and strip {state} by key, {language}, {width} px")
    page.set_extra_http_headers({})
    page.set_viewport_size({"width": 1280, "height": 720})
    assert not live.outside


PLAYING = "() => !document.getElementById('audio').paused"
PAUSED = "() => document.getElementById('audio').paused"
# no seek under way: WebKit on Linux loses a pause made while one runs, and the voice plays on.
# The keys wait for it, as a person's come long after a seek in a local file has landed (#2517)
SETTLED = "() => !document.getElementById('audio').seeking"


def playing(page: Page) -> None:
    """The voice plays, at the place it was sent to."""
    page.wait_for_function(PLAYING)
    page.wait_for_function(SETTLED)


def stands(page: Page) -> float:
    """The paused voice's place, once the audio says it. WebKit on macOS gives the place it
    was sent to for up to a few hundred milliseconds after the voice set off from it, and the
    place it paused at only then (6.8, later 6.979368; #2517)."""
    stood = book_time(page)
    for _ in range(25):
        page.wait_for_timeout(200)
        now, stood = stood, book_time(page)
        if now == stood:
            break
    return stood


def space_pauses_and_the_arrows_step(page: Page, after: str) -> None:
    """The voice plays: Space pauses it, where it stands, and the arrows move by sentence."""
    playing(page)
    page.keyboard.press(" ")
    page.wait_for_function(PAUSED)
    stood = stands(page)
    page.wait_for_timeout(300)
    assert paused(page), f"after {after}: Space started something again"
    assert book_time(page) == stood, after
    before = highlighted(page)
    page.keyboard.press("ArrowRight")
    expect(page.locator("#text [aria-current=true]"), after).not_to_have_id(before)
    page.keyboard.press("ArrowLeft")
    expect(page.locator("#text [aria-current=true]"), after).to_have_id(before)
    assert paused(page), after


def test_after_a_click_in_the_pane_or_the_strip_space_and_the_arrows_are_the_player_s(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#2462: a control clicked in the figures pane or the footnote strip, or the list it
    stands in, which WebKit focuses instead of a button, leaves Space and the arrows to the
    player, as #461 did for P; one reached by the keyboard keeps them (#394)."""
    page = signed_in
    open_both(page, live, tmp_path)
    switch = skip_switch(page)
    switch.click()
    expect(switch).to_be_checked()
    page.keyboard.press(" ")
    page.wait_for_function(PLAYING)
    expect(switch).to_be_checked()
    page.keyboard.press(" ")
    page.wait_for_function(PAUSED)
    expect(switch).to_be_checked()
    # an item of the pane plays from its place
    ((at, _chunk, block, _),) = shows(page)
    move_to(page, at + 0.2)
    expect(item_button(page, block)).to_be_visible()
    item_button(page, block).click()
    space_pauses_and_the_arrows_step(page, "a pane item")
    # Play this footnote, back at the note's sentence
    page.locator("#text .s", has_text="It starts here.").click()
    playing(page)
    page.locator("#play").click()
    page.wait_for_function(PAUSED)
    (note,) = notes_of(page)
    expect(play_button(page, note)).to_be_visible()
    play_button(page, note).click()
    space_pauses_and_the_arrows_step(page, "Play this footnote")
    # reached by the keyboard, each keeps its keys
    switch.focus()
    page.keyboard.press(" ")
    expect(switch).not_to_be_checked()
    assert paused(page)
    move_to(page, at + 0.2)
    expect(item_button(page, block)).to_be_visible()
    item_button(page, block).focus()
    expect(item_button(page, block)).to_be_focused()
    before = highlighted(page)
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(200)
    assert highlighted(page) == before
    page.keyboard.press(" ")
    page.wait_for_function(PLAYING)  # the item's own: it plays from its place
    page.locator("#play").click()
    assert not live.outside


def test_a_list_of_the_pane_reached_by_the_keyboard_still_scrolls_by_its_keys(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#2462: also after a click in it, the pane's list is scrolled by the keyboard once the
    keyboard reaches it."""
    page = signed_in
    page.set_viewport_size({"width": 1440, "height": 700})
    listen_to(page, live, tmp_path / "codes.md", many_codes())
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    events = shows(page)
    move_to(page, events[-1][0] + 0.2)
    listing = page.locator("#figures-list")
    page.wait_for_function(
        "() => { const l = document.getElementById('figures-list');"
        " return l.scrollHeight > l.clientHeight + 50; }"
    )
    item_button(page, events[-1][2]).click()
    page.wait_for_function(PLAYING)
    page.locator("#play").click()
    page.wait_for_function(PAUSED)
    listing.focus()
    page.keyboard.press(" ")
    page.wait_for_function("() => document.getElementById('figures-list').scrollTop > 0")
    page.wait_for_timeout(200)
    assert paused(page)
    assert not live.outside
