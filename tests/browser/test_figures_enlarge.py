"""Enlarging an item of the figures pane (#2303, spec #2294 decision 5).

Each pane item has an Enlarge button beside its own button, named after the item. It opens
the item over the window in a modal dialog: its name, what it shows (the crop, the code or
the printed text, in full) and its caption. The voice keeps reading; no player key acts
while the dialog is open; Esc or its Close button closes it and the focus goes back to the
Enlarge button.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from playwright.sync_api import Page, Route, expect
from test_figures_pane import (
    TWO_CHAPTERS,
    frames,
    item_button,
    many_codes,
    move_to,
    open_book,
    shows,
    wait_shown,
)
from test_player import highlighted, wait_for_seek
from test_player_figures import figure_pdf

from conftest import Live, at_rest, check_axe, tab_key


def enlarge(page: Page, block: int) -> Any:
    return page.locator(f"#figures-list > li[data-block='{block}'] button.pane-enlarge")


def dialog(page: Page) -> Any:
    return page.locator("dialog#enlarged")


def is_open(page: Page) -> bool:
    return bool(
        page.evaluate("() => { const d = document.getElementById('enlarged'); return d.open; }")
    )


def audio(page: Page) -> tuple[bool, float]:
    found: list[Any] = page.evaluate(
        "() => { const a = document.getElementById('audio'); return [a.paused, a.currentTime]; }"
    )
    return bool(found[0]), float(found[1])


def test_each_item_has_an_enlarge_button_beside_its_own_named_after_it(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Beside the item's own button, never inside it, named after the item; the keyboard
    reaches it right after the item's own button."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    events = shows(page)
    formula, code, table = (block for _, _, block, _ in events)
    move_to(page, events[2][0] + 0.2)
    wait_shown(page, [table, code, formula])
    for block, name in ((formula, "Formula"), (code, "Code block"), (table, "Table")):
        button = enlarge(page, block)
        expect(button).to_have_count(1)
        expect(button).to_be_enabled()
        expect(button).to_be_visible()
        expect(button).to_have_accessible_name(f"Enlarge {name}")
        assert page.evaluate(
            "(b) => !document.querySelector(`#figures-list > li[data-block='${b}'] .pane-play`)"
            ".contains(document.querySelector(`#figures-list > li[data-block='${b}']"
            " .pane-enlarge`))",
            block,
        )
        # beside the name, on its line, over none of the item's words or pictures
        assert page.evaluate(
            """(b) => {
                const item = document.querySelector(`#figures-list > li[data-block='${b}']`);
                const button = item.querySelector('.pane-enlarge').getBoundingClientRect();
                const range = document.createRange();
                range.selectNodeContents(item.querySelector('.pane-play > span'));
                const name = range.getBoundingClientRect();
                const apart = (r) => r.width === 0 || r.right <= button.left
                    || r.left >= button.right || r.bottom <= button.top || r.top >= button.bottom;
                const parts = [...item.querySelectorAll(
                    'img, pre, .printed, .pane-caption, summary')]
                    .map((e) => e.getBoundingClientRect());
                return apart(name) && parts.every(apart)
                    && button.top < name.bottom && button.bottom > name.top;
            }""",
            block,
        )
        box = button.bounding_box()
        assert box is not None
        assert box["width"] >= 24  # WCAG 2.5.8
        assert box["height"] >= 24
    item_button(page, table).focus()
    page.keyboard.press(tab_key(page))
    expect(enlarge(page, table)).to_be_focused()
    page.keyboard.press(tab_key(page))  # its Capture button (#2470)
    expect(page.locator(f"#figures-list > li[data-block='{table}'] .pane-capture")).to_be_focused()
    page.keyboard.press(tab_key(page))
    expect(item_button(page, code)).to_be_focused()
    assert not live.outside


def test_enlarge_shows_the_crop_name_and_caption_over_the_window(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """A modal dialog over the window, named by the item's name: the same image as the pane's,
    larger than there, and the caption."""
    page = signed_in
    open_book(page, live, tmp_path, "chart.pdf", figure_pdf())
    ((at, _, block, _),) = shows(page)
    move_to(page, at + 0.2)
    wait_shown(page, [block])
    page.wait_for_function(
        """() => { const i = document.querySelector('#figures-list img.figure');
            return i.complete && i.naturalWidth > 0; }"""
    )
    in_pane = page.locator("#figures-list img.figure").bounding_box()
    assert in_pane is not None
    enlarge(page, block).click()
    sheet = page.get_by_role("dialog", name="Figure 1")
    expect(sheet).to_be_visible()
    assert page.evaluate("() => document.getElementById('enlarged').matches(':modal')")
    image = dialog(page).locator("img.figure")
    expect(image).to_have_count(1)
    expect(image).to_have_attribute(
        "src", page.locator("#figures-list img.figure").get_attribute("src") or ""
    )
    expect(image).to_have_attribute("alt", "Figure 1: A chart of things.")
    page.wait_for_function(
        """() => { const i = document.querySelector('#enlarged img.figure');
            return i.complete && i.naturalWidth > 0; }"""
    )
    box = image.bounding_box()
    assert box is not None
    assert box["width"] > in_pane["width"] * 1.5
    viewport = page.viewport_size
    assert viewport is not None
    assert box["y"] + box["height"] <= viewport["height"]  # the whole picture in view
    expect(dialog(page).locator(".pane-caption")).to_have_text("Figure 1: A chart of things.")
    expect(dialog(page).locator("#enlarged-title")).to_have_text("Figure 1")
    # nothing of the dialog carries an id of the pane's
    assert page.evaluate("() => document.querySelectorAll('#enlarged-body [id]').length") == 0
    assert not live.outside


def test_an_earlier_code_block_shows_in_full(signed_in: Page, live: Live, tmp_path: Path) -> None:
    """An earlier code block, cut to four lines in the pane, shows every line."""
    page = signed_in
    open_book(page, live, tmp_path, "codes.md", many_codes(2))
    events = shows(page)
    first, second = (block for _, _, block, _ in events)
    move_to(page, events[1][0] + 0.2)
    wait_shown(page, [second, first])
    clipped = page.locator(f"#figures-list > li[data-block='{first}'] pre.code")
    assert clipped.evaluate("(pre) => pre.scrollHeight > pre.clientHeight + 1")
    enlarge(page, first).click()
    expect(dialog(page)).to_be_visible()
    code = dialog(page).locator("pre.code")
    expect(code).to_have_text("\n".join(f"line_{k} = 1" for k in range(1, 11)))
    assert code.evaluate("(pre) => pre.scrollHeight <= pre.clientHeight + 1")
    assert code.evaluate("(pre) => getComputedStyle(pre).maskImage") in ("none", "")
    page.keyboard.press("Escape")
    expect(dialog(page)).to_be_hidden()
    assert not live.outside


def test_a_formulas_printed_text_shows_as_printed(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    events = shows(page)
    formula = events[0][2]
    move_to(page, events[0][0] + 0.2)
    wait_shown(page, [formula])
    enlarge(page, formula).click()
    expect(page.get_by_role("dialog", name="Formula")).to_be_visible()
    # a Markdown file's TeX is drawn there, its text folded under it (#2475)
    expect(dialog(page).locator(".math-box .katex")).to_be_visible()
    expect(dialog(page).locator(".printed")).to_have_text("a = b")
    dialog(page).locator("summary").click()
    expect(dialog(page).locator(".printed")).to_be_visible()
    assert not live.outside


def test_the_voice_keeps_reading_while_it_is_open(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 5: opening and closing the dialog neither pauses nor moves the audio."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    events = shows(page)
    formula = events[0][2]
    move_to(page, events[0][0] + 0.2)
    wait_shown(page, [formula])
    wait_for_seek(page)
    page.locator("#play").click()
    page.wait_for_function("() => !document.getElementById('audio').paused")
    enlarge(page, formula).click()
    expect(dialog(page)).to_be_visible()
    start = audio(page)[1]
    page.wait_for_function(
        "(t) => document.getElementById('audio').currentTime > t + 0.5", arg=start
    )
    assert audio(page)[0] is False
    page.keyboard.press("Escape")
    expect(dialog(page)).to_be_hidden()
    frames(page)
    assert audio(page)[0] is False  # Esc closed the dialog only
    page.locator("#play").click()
    assert not live.outside


def test_no_player_key_acts_while_it_is_open(signed_in: Page, live: Live, tmp_path: Path) -> None:
    """`player.js` keys: none acts from inside the dialog, wherever its focus is."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    events = shows(page)
    formula = events[0][2]
    move_to(page, events[0][0] + 0.2)
    wait_shown(page, [formula])
    wait_for_seek(page)
    marked = highlighted(page)
    paused_at = audio(page)
    assert paused_at[0] is True
    skipping = page.locator("#skip-notes").is_checked()
    speed = page.locator("#speed-now").text_content() or ""
    enlarge(page, formula).click()
    expect(dialog(page)).to_be_visible()
    keys = (
        " ",
        "ArrowRight",
        "ArrowLeft",
        "Shift+ArrowRight",
        "-",
        "+",
        "f",
        "s",
        "p",
        "m",
        "q",
        "n",
        "c",
        "PageDown",
        "End",
    )
    for where in ("#enlarged-body", "#enlarged-close"):
        dialog(page).locator(where).focus()
        for key in keys:
            if where == "#enlarged-close" and key == " ":
                continue  # Space on the button closes the dialog, as a button does
            page.keyboard.press(key)
        frames(page)
        expect(dialog(page)).to_be_visible()
        assert audio(page) == paused_at, f"a key moved or played the audio from {where}"
        assert highlighted(page) == marked
        expect(page.locator("#focus-view")).to_be_hidden()
        expect(page.locator("#panel-toggle")).to_have_attribute("aria-expanded", "false")
        assert page.locator("#skip-notes").is_checked() is skipping
        expect(page.locator("#speed-now")).to_have_text(speed)
        expect(page.locator("#capture-flags [data-for]")).to_have_count(0)
        expect(page.locator("#back-to-reading")).to_be_hidden()
    page.keyboard.press("Escape")
    expect(dialog(page)).to_be_hidden()
    assert not live.outside


def test_esc_or_close_closes_it_and_the_focus_returns_to_the_enlarge_button(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    events = shows(page)
    formula, code = events[0][2], events[1][2]
    move_to(page, events[1][0] + 0.2)
    wait_shown(page, [code, formula])
    # by keyboard: Enter on the button, Esc
    enlarge(page, code).focus()
    page.keyboard.press("Enter")
    expect(page.get_by_role("dialog", name="Code block")).to_be_visible()
    assert page.evaluate(
        "() => document.getElementById('enlarged').contains(document.activeElement)"
    )
    page.keyboard.press("Escape")
    expect(dialog(page)).to_be_hidden()
    expect(enlarge(page, code)).to_be_focused()
    # by pointer: the Close button; another item's content replaces the last one's
    enlarge(page, formula).click()
    expect(page.get_by_role("dialog", name="Formula")).to_be_visible()
    expect(dialog(page).locator("pre.code")).to_have_count(0)
    dialog(page).get_by_role("button", name="Close").click()
    expect(dialog(page)).to_be_hidden()
    expect(enlarge(page, formula)).to_be_focused()
    assert not is_open(page)
    assert not live.outside


def test_the_buttons_wait_for_the_script(signed_in: Page, live: Live, tmp_path: Path) -> None:
    """Drawn disabled until player.js wires them (#350): a press before is never lost."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    held: list[Route] = []
    page.route("**/static/player.js", lambda route: held.append(route))
    page.reload(wait_until="commit")
    page.wait_for_function("() => document.getElementById('enlarged-close') !== null")
    page.wait_for_function("() => document.readyState !== 'loading'")
    states = page.evaluate(
        """() => [...document.querySelectorAll('#figures .pane-enlarge, #enlarged-close')]
            .map((e) => e.disabled)"""
    )
    assert states == [True, True, True, True]
    assert held, "player.js was not requested"
    held[0].continue_()
    page.wait_for_function(
        """() => [...document.querySelectorAll('#figures .pane-enlarge, #enlarged-close')]
            .every((e) => !e.disabled)"""
    )
    page.unroute("**/static/player.js")
    at_rest(page)
    assert not live.outside


def test_axe_passes_with_the_dialog_open(signed_in: Page, live: Live, tmp_path: Path) -> None:
    """In light, dark and German, at 1024, 1280 and 1440 px, a crop's dialog open."""
    page = signed_in
    open_book(page, live, tmp_path, "chart.pdf", figure_pdf())
    ((at, _, block, _),) = shows(page)
    for language in ("en", "de"):
        if language == "de":
            page.set_extra_http_headers({"Accept-Language": "de"})
            page.reload()
            at_rest(page)
            expect(page.locator("#timeline")).to_be_enabled()
        for width in (1024, 1280, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            frames(page)
            move_to(page, at + 0.2)
            wait_shown(page, [block])
            if page.locator("#figures").evaluate("(p) => p.classList.contains('minimised')"):
                page.locator("#figures .area-restore").click()
            enlarge(page, block).click()
            expect(dialog(page)).to_be_visible()
            if language == "de":
                expect(enlarge(page, block)).to_have_accessible_name(
                    "Figure 1 vergrößern"
                )  # the label as printed
                expect(dialog(page).get_by_role("button", name="Schließen")).to_be_visible()
            check_axe(page, f"listen, an item enlarged, {language}, {width} px")
            page.keyboard.press("Escape")
            expect(dialog(page)).to_be_hidden()
    page.set_extra_http_headers({})
    page.set_viewport_size({"width": 1280, "height": 720})
