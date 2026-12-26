"""The figures pane on the Listen page (#2297, spec #2294 decisions 3 to 6, 9, 24 and 25).

Right of the text a pane fills while listening: each figure, table, formula and code block
the voice has reached, once, newest first and large, earlier ones smaller below. It follows
the audio on a rewind, a move on the timeline, a chapter jump and a resume. It is a labelled
region between the text and the side panel, never a live region; its list scrolls apart from
the text, by the keys too, and a new item leaves the listener's place among the earlier ones.
It stands beside the text at every desktop width, whatever the side panel does (#2302). A
click on an item, or Enter on it, plays from its place, as a click on a sentence does (#2298).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from playwright.sync_api import Page, Route, expect
from test_captures import at_sentence, flags_at
from test_player import highlighted, listen_to, paused, wait_for_seek
from test_player_figures import figure_pdf

from conftest import Live, at_rest, check_axe, open_side_panel, tab_key

WIDE = {"width": 1800, "height": 1000}  # the pane beside the text and the panel beside it

TWO_CHAPTERS = (
    b"# One\n\nThe first chapter starts with this sentence.\n\n$$\na = b\n$$\n\n"
    b"The middle of the first chapter follows the formula.\n\n```\nprint(1)\nprint(2)\n```\n\n"
    b"The first chapter ends after the code.\n\n# Two\n\nThe second chapter starts here.\n\n"
    b"| a | b |\n|---|---|\n| 1 | 2 |\n\nThe book ends after the table.\n"
)


def many_codes(count: int = 8) -> bytes:
    """`count` code blocks of ten lines each, a short sentence before each."""
    parts = ["# Code\n"]
    for n in range(1, count + 1):
        lines = "\n".join(f"line_{k} = {n}" for k in range(1, 11))
        parts.append(f"Listing {n} comes now.\n\n```\n{lines}\n```\n")
    parts.append("That was all.\n")
    return "\n".join(parts).encode()


def open_book(page: Page, live: Live, tmp_path: Path, name: str, data: bytes) -> None:
    page.set_viewport_size(WIDE)
    listen_to(page, live, tmp_path / name, data)
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()


def shows(page: Page) -> list[list[Any]]:
    """The page's show events: [at, chunk, block, reason], sorted by time."""
    found: list[list[Any]] = page.evaluate(
        "() => JSON.parse(document.getElementById('player-data').textContent).shows"
    )
    return found


def move_to(page: Page, time: float) -> None:
    """A move on the timeline, as the pointer makes one (#393)."""
    page.evaluate(
        """(time) => {
            const line = document.getElementById('timeline');
            line.value = String(time);
            line.dispatchEvent(new Event('change'));
        }""",
        time,
    )


def shown(page: Page) -> list[int]:
    """The blocks of the items the pane shows, top to bottom."""
    found: list[int] = page.evaluate(
        """() => [...document.querySelectorAll('#figures-list > li')]
            .filter((item) => !item.hidden)
            .map((item) => Number(item.dataset.block))"""
    )
    return found


def wait_shown(page: Page, blocks: list[int]) -> None:
    page.wait_for_function(
        """(wanted) => JSON.stringify([...document.querySelectorAll('#figures-list > li')]
            .filter((item) => !item.hidden).map((item) => Number(item.dataset.block)))
            === JSON.stringify(wanted)""",
        arg=blocks,
    )
    assert shown(page) == blocks


def frames(page: Page) -> None:
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")


def test_the_pane_is_a_quiet_region_between_the_text_and_the_side_panel(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    region = page.get_by_role("region", name="Figures")
    expect(region).to_be_visible()
    expect(region).to_have_attribute("id", "figures")
    # not a live region, nor inside one: the voice already says what it reaches
    assert page.evaluate(
        """() => !document.getElementById('figures').closest('[aria-live], [role=status],'
            + ' [role=log], [role=alert]') && !document.querySelector('#figures [aria-live]')"""
    )
    # in Tab order after the text and before the side panel, opened beside it (#2302)
    open_side_panel(page)
    page.locator("#figures-list").focus()
    page.keyboard.press(tab_key(page))
    assert page.evaluate(
        "() => document.getElementById('context').contains(document.activeElement)"
    )
    # its handle comes first in it (#2301), then its head's Minimise button (#2299), then
    # the list
    page.locator("#figures-list").focus()
    page.keyboard.press(f"Shift+{tab_key(page)}")
    expect(page.locator("#figures .area-minimise")).to_be_focused()
    page.keyboard.press(f"Shift+{tab_key(page)}")
    expect(page.locator("#figures-handle")).to_be_focused()
    page.keyboard.press(f"Shift+{tab_key(page)}")
    assert page.evaluate(
        """() => document.querySelector('.desk').contains(document.activeElement)
            && !document.getElementById('figures').contains(document.activeElement)"""
    )
    assert not live.outside


def test_each_item_shows_once_as_the_voice_reaches_it_and_follows_every_move(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 5: newest first and large, earlier ones below; a rewind, a move on the
    timeline, a chapter jump or a resume to before an item's event removes it, and moving
    past brings it back."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    events = shows(page)
    assert [reason for *_, reason in events] == ["placed"] * 3
    formula, code, table = (block for _, _, block, _ in events)
    wait_shown(page, [])  # nothing reached yet
    move_to(page, events[1][0] + 0.2)
    wait_shown(page, [code, formula])
    newest = page.locator("#figures-list > li:not([hidden])")
    expect(newest.first).to_have_class(re.compile(r"\bnewest\b"))
    expect(newest.nth(1)).not_to_have_class(re.compile(r"\bnewest\b"))
    # an earlier item is drawn smaller than the newest
    sizes = page.evaluate(
        """() => [...document.querySelectorAll('#figures-list > li:not([hidden]) .pane-name')]
            .map((name) => parseFloat(getComputedStyle(name).fontSize))"""
    )
    assert sizes[0] > sizes[1]
    move_to(page, (events[0][0] + events[1][0]) / 2)  # back between the two
    wait_shown(page, [formula])
    move_to(page, 0)  # back before the first
    wait_shown(page, [])
    move_to(page, events[2][0] + 0.2)  # past them all
    wait_shown(page, [table, code, formula])
    # a chapter jump back to the first chapter's start: nothing reached there yet
    open_side_panel(page)  # beside the pane at this width (#2302)
    page.locator(".chapter-button[data-chapter='0']").click()
    wait_shown(page, [])
    # the jump starts the voice once its file is in: pressed before that, while the button
    # still says Play, the press was no pause (WebKit on macOS, #2518)
    expect(page.locator("#play")).to_have_attribute("aria-label", "Pause")
    page.locator("#play").click()  # pause what the jump started
    page.locator(".chapter-button[data-chapter='1']").click()
    wait_shown(page, [code, formula])
    expect(page.locator("#play")).to_have_attribute("aria-label", "Pause")
    page.locator("#play").click()
    expect(page.locator("#play")).to_have_attribute("aria-label", "Play")
    # a resume to the place kept: between the formula and the code block
    with page.expect_response(lambda answer: answer.url.endswith("/position")):
        move_to(page, (events[0][0] + events[1][0]) / 2)
    wait_shown(page, [formula])
    page.reload()
    at_rest(page)
    wait_shown(page, [])
    page.locator("#resume-continue").click()
    wait_shown(page, [formula])
    assert not live.outside


LISTEN = re.compile(r".*/listen$")


def with_reference(route: Route) -> None:
    """The Listen page with a hand-made `referenced` event for its first item, after the
    last item's own event (#2338 will write such events)."""
    answer = route.fetch()
    page = answer.text()
    found = re.search(r'(<script id="player-data" type="application/json">)(.*?)(</script>)', page)
    assert found is not None
    data = json.loads(found[2])
    first = data["shows"][0]
    last = data["shows"][-1]
    data["shows"].append([last[0] + 1.0, first[1], first[2], "referenced"])
    block = json.dumps(data).replace("</", "<\\/")
    route.fulfill(response=answer, body=page[: found.start(2)] + block + page[found.end(2) :])


def test_a_referenced_event_moves_its_item_to_the_top_and_changes_nothing_else(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 9: the pane is driven by its events alone, whatever their reason."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    page.route(LISTEN, with_reference)
    page.reload()
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    events = shows(page)
    assert events[-1][3] == "referenced"
    formula, code, table = (block for _, _, block, _ in events[:3])
    move_to(page, events[2][0] + 0.2)
    wait_shown(page, [table, code, formula])
    move_to(page, events[3][0] + 0.2)
    wait_shown(page, [formula, table, code])  # moved to the top, shown once
    expect(page.locator("#figures-list > li:not([hidden])").first).to_have_class(
        re.compile(r"\bnewest\b")
    )
    move_to(page, events[2][0] + 0.2)  # back before the reference
    wait_shown(page, [table, code, formula])
    page.unroute(LISTEN)


def test_the_pane_scrolls_apart_from_the_text_and_keeps_the_listeners_place(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """User story 2: every item reached stays, with no limit; the list scrolls by itself and
    by the keys; a new item does not move the place the listener scrolled to. Code is full
    in the newest item and clipped to a few lines in earlier ones."""
    page = signed_in
    open_book(page, live, tmp_path, "codes.md", many_codes())
    page.set_viewport_size({"width": 1800, "height": 700})
    events = shows(page)
    assert len(events) == 8
    blocks = [block for _, _, block, _ in events]
    move_to(page, events[6][0] + 0.2)  # all but the last
    wait_shown(page, blocks[6::-1])
    frames(page)
    clipped = page.evaluate(
        """() => [...document.querySelectorAll('#figures-list > li:not([hidden]) pre')]
            .map((code) => code.scrollHeight > code.clientHeight + 1)"""
    )
    assert clipped == [False] + [True] * 6  # full in the newest, clipped in the others
    listing = page.locator("#figures-list")
    room = listing.evaluate("(list) => [list.scrollHeight, list.clientHeight]")
    assert room[0] > room[1]  # it scrolls
    # by the keys: the list takes the focus
    listing.focus()
    page.keyboard.press("PageDown")
    # the keys scroll smoothly: until that scroll ends, it would move the list again after
    # the listener's own scroll below, away from the place measured there (#2360)
    page.evaluate(
        """() => new Promise((done) => {
            const list = document.getElementById('figures-list');
            let last = -1;
            let still = 0;
            const look = () => {
                const top = list.scrollTop;
                still = top > 0 && top === last ? still + 1 : 0;
                last = top;
                if (still >= 5) done();
                else requestAnimationFrame(look);
            };
            requestAnimationFrame(look);
        })"""
    )
    # apart from the text: the page scrolls, the pane stays in view
    before = page.locator("#figures").bounding_box()
    page.mouse.move(200, 300)
    page.mouse.wheel(0, 1500)
    page.wait_for_function("() => window.scrollY > 0")
    frames(page)
    after = page.locator("#figures").bounding_box()
    assert before is not None
    assert after is not None
    assert after["y"] <= max(before["y"], 1)
    assert after["y"] + after["height"] > 0
    # the listener scrolls to an earlier item; a new one comes on top and the place stays
    anchor = blocks[4]
    listing.evaluate(
        "(list, block) => { const item = list.querySelector(`[data-block='${block}']`);"
        " list.scrollTop += item.getBoundingClientRect().top - list.getBoundingClientRect().top; }",
        anchor,
    )
    place = "(block) => { const list = document.getElementById('figures-list');" + (
        " return list.querySelector(`[data-block='${block}']`).getBoundingClientRect().top"
        " - list.getBoundingClientRect().top; }"
    )
    at = page.evaluate(place, anchor)
    assert listing.evaluate("(list) => list.scrollTop") > 0
    move_to(page, events[7][0] + 0.2)
    wait_shown(page, blocks[::-1])
    frames(page)
    assert abs(page.evaluate(place, anchor) - at) < 2
    assert listing.evaluate("(list) => list.scrollTop") > 0
    assert not live.outside


def test_an_item_shows_its_crop_name_and_caption_and_a_failed_image_leaves_them(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decisions 2 and 6: the crop with its alt text, the name and the caption, which
    the voice still reads at its printed place."""
    page = signed_in
    open_book(page, live, tmp_path, "chart.pdf", figure_pdf())
    (event,) = shows(page)
    move_to(page, event[0] + 0.2)
    wait_shown(page, [event[2]])
    item = page.locator("#figures-list > li:not([hidden])")
    expect(item.locator(".pane-play")).to_have_accessible_name("Figure 1 Play from here")
    expect(item.locator(".pane-enlarge")).to_have_text("Enlarge")
    expect(item.locator(".pane-caption")).to_have_text("Figure 1: A chart of things.")
    image = item.locator("img.figure")
    expect(image).to_have_attribute("alt", "Figure 1: A chart of things.")
    page.wait_for_function(
        """() => { const i = document.querySelector('#figures-list img.figure');
            return i.complete && i.naturalWidth > 0; }"""
    )
    expect(image).to_be_visible()
    box = image.bounding_box()
    pane = page.locator("#figures").bounding_box()
    assert box is not None
    assert pane is not None
    assert box["x"] + box["width"] <= pane["x"] + pane["width"]
    # the caption stays in the text, where the voice reads it
    expect(page.locator("#text .s", has_text="A chart of things")).to_have_count(1)

    def gone(route: Route) -> None:
        route.fulfill(status=404, body="")

    page.route("**/figures/**", gone)
    page.reload()
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    move_to(page, event[0] + 0.2)
    wait_shown(page, [event[2]])
    page.wait_for_function(
        "() => document.querySelector('#figures-list img.figure').hidden === true"
    )
    expect(item.locator(".pane-name")).to_be_visible()
    expect(item.locator(".pane-caption")).to_be_visible()
    page.unroute("**/figures/**")
    assert not live.outside


def test_focus_listening_shows_no_pane_and_the_flags_end_before_it(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 24; the capture flags, like before the side panel, end before the
    pane (#1691)."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    page.locator("#focus-on").click()
    expect(page.locator("#focus-view")).to_be_visible()
    expect(page.locator("#figures")).to_be_hidden()
    page.locator("#focus-off").click()
    expect(page.locator("#figures")).to_be_visible()
    for width in (1800, 1440):
        page.set_viewport_size({"width": width, "height": 900})
        expect(page.locator("#context")).to_be_hidden()  # closed until P (#2302)
        expect(page.locator("#figures")).to_be_visible()
        frames(page)
        sentence = at_sentence(page, 1)
        for key in "qm":
            page.keyboard.press(key)
        for kind in ("quote", "mark"):
            expect(page.locator(f"#capture-{kind}")).to_have_attribute("aria-pressed", "true")
        flags = flags_at(page, sentence)
        assert [flag["kind"] for flag in flags] == ["quote", "mark"]
        pane = page.locator("#figures").bounding_box()
        assert pane is not None
        for flag in flags:
            assert flag["x"] + flag["width"] <= pane["x"], (width, flag, pane)
        for key in "qm":  # take them back for the next width
            page.keyboard.press(key)
        for kind in ("quote", "mark"):
            expect(page.locator(f"#capture-{kind}")).to_have_attribute("aria-pressed", "false")
    assert not live.outside


def layout(page: Page) -> dict[str, Any]:
    found: dict[str, Any] = page.evaluate(
        """() => {
            const box = (id) => {
                const e = document.getElementById(id);
                const r = e.getBoundingClientRect();
                return getComputedStyle(e).display === 'none' || !r.width ? null
                    : {left: r.left, right: r.right, width: r.width};
            };
            const text = document.getElementById('text');
            const zero = document.createElement('span');
            zero.textContent = '0';
            text.append(zero);
            const ch = zero.getBoundingClientRect().width;
            zero.remove();
            return {pane: box('figures'), text: box('text'), ch,
                    sideways: document.documentElement.scrollWidth > innerWidth};
        }"""
    )
    return found


def test_the_pane_stands_beside_the_text_at_every_desktop_width(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#2302 (spec decision 23) ended #2297's interim rule: from 1024 px the pane stands
    beside the text whatever the side panel does, a bar under 1100 px (its start state), the
    text at 40ch beside it; under 1024 px, no desktop width, the page stays as it was."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    toggle = page.locator("#panel-toggle")
    for width, panel_open, bar in (
        (1800, True, False),
        (1440, True, False),
        (1280, True, False),
        (1150, False, False),
        (1024, False, True),
        (900, False, None),
    ):
        page.set_viewport_size({"width": width, "height": 900})
        frames(page)
        if (toggle.get_attribute("aria-expanded") == "true") != panel_open:
            toggle.click()
        frames(page)
        found = layout(page)
        assert not found["sideways"], width
        assert (found["pane"] is not None) is (bar is not None), (width, found)
        if bar is None:
            continue
        assert minimised(page) is bar, width
        assert found["pane"]["left"] >= found["text"]["right"], (width, found)
        assert found["text"]["width"] >= 40 * found["ch"], (width, found)
        if panel_open:
            page.keyboard.press("Escape")  # over the pane below 1700 px; Esc closes it
            if toggle.get_attribute("aria-expanded") == "true":
                toggle.click()
    assert not live.outside


def test_the_pane_passes_axe_in_light_dark_and_german_at_three_widths(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    events = shows(page)
    for language in ("en", "de"):
        if language == "de":
            page.set_extra_http_headers({"Accept-Language": "de"})
            page.reload()
            at_rest(page)
            expect(page.locator("#figures-heading")).to_have_text("Abbildungen")
        for width in (1024, 1280, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            frames(page)
            move_to(page, events[-1][0] + 0.2)
            frames(page)
            # beside the text, the side panel closed (#2302); a bar under 1100 px
            expect(page.locator("#figures")).to_be_visible()
            check_axe(page, f"listen with the figures pane, {language}, {width} px")
    page.set_extra_http_headers({})
    page.set_viewport_size({"width": 1280, "height": 720})


# ---- a click on an item plays from its place (#2298, spec decision 5) ----------------------


def player_data(page: Page) -> dict[str, Any]:
    found: dict[str, Any] = page.evaluate(
        "() => JSON.parse(document.getElementById('player-data').textContent)"
    )
    return found


def item_button(page: Page, block: int) -> Any:
    return page.locator(f"#figures-list > li[data-block='{block}'] button.pane-play")


def plays_from(page: Page, chunk: int) -> None:
    """The voice plays from chunk `chunk`, which is marked and scrolled into view, as after a
    click on its sentence."""
    data = player_data(page)
    page.wait_for_function("() => !document.getElementById('audio').paused")
    start, _end, chapter, element = data["chunks"][chunk]
    assert highlighted(page) == element
    offset = data["chapters"][chapter]["offset"]
    state = page.evaluate(
        "() => ({src: document.getElementById('audio').getAttribute('src'),"
        " time: document.getElementById('audio').currentTime})"
    )
    name = page.evaluate("name => encodeURIComponent(name)", data["chapters"][chapter]["file"])
    assert state["src"] == f"/api/v1/documents/{data['document']}/audiobook/{name}"
    assert start - offset - 0.05 <= state["time"] <= start - offset + 1.5
    page.wait_for_function(
        """(id) => { const box = document.getElementById(id).getBoundingClientRect();
            return box.bottom > 0 && box.top < innerHeight; }""",
        arg=element,
    )


def pause(page: Page) -> None:
    page.locator("#play").click()
    page.wait_for_function("() => document.getElementById('audio').paused")


def test_a_click_or_enter_on_an_item_plays_from_its_place_and_the_pane_follows(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 5: a click on an item plays from the chunk of its placed event, as a
    click on a sentence does; the highlight and the scroll move there, and the pane shows
    what the voice has reached by then, as after any jump. Each item is one button, the
    keyboard's one stop in it, named by the item's name."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    events = shows(page)
    (formula, formula_chunk), (code, code_chunk), (table, _) = (
        (block, chunk) for _, chunk, block, _ in events
    )
    move_to(page, events[2][0] + 0.2)
    wait_shown(page, [table, code, formula])
    pane = page.locator("#figures")
    expect(pane.get_by_role("button", name="Code block Play from here", exact=True)).to_have_count(
        1
    )
    expect(item_button(page, formula)).to_have_accessible_name("Formula Play from here")
    expect(item_button(page, code)).to_be_enabled()
    # by pointer
    item_button(page, code).click()
    plays_from(page, code_chunk)
    wait_shown(page, [code, formula])  # the table lies after the code's place
    pause(page)
    assert paused(page)
    # by keyboard: one stop per item, the newest first, then Enter; each item's Enlarge
    # button follows its own (#2303), and its Capture button that (#2470)
    page.locator("#figures-list").focus()
    page.keyboard.press(tab_key(page))
    expect(item_button(page, code)).to_be_focused()
    page.keyboard.press(tab_key(page))
    expect(page.locator(f"#figures-list > li[data-block='{code}'] .pane-enlarge")).to_be_focused()
    page.keyboard.press(tab_key(page))
    expect(page.locator(f"#figures-list > li[data-block='{code}'] .pane-capture")).to_be_focused()
    page.keyboard.press(tab_key(page))
    expect(item_button(page, formula)).to_be_focused()
    page.keyboard.press("Enter")
    plays_from(page, formula_chunk)
    wait_shown(page, [formula])
    expect(item_button(page, formula)).to_be_focused()  # the focus stays on the item
    open_side_panel(page)  # beside the pane at this width (#2302)
    item_button(page, formula).focus()
    page.keyboard.press(tab_key(page))  # its Enlarge button (#2303)
    page.keyboard.press(tab_key(page))  # its Capture button (#2470)
    page.keyboard.press(tab_key(page))  # the fold of its TeX, drawn by KaTeX (#2475)
    expect(page.locator(f"#figures-list > li[data-block='{formula}'] summary")).to_be_focused()
    page.keyboard.press(tab_key(page))
    assert page.evaluate(
        "() => document.getElementById('context').contains(document.activeElement)"
    )
    pause(page)
    assert not live.outside


def test_a_click_on_the_picture_plays_from_the_figures_place(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """The picture is part of the item's one button, which the item's name alone names."""
    page = signed_in
    open_book(page, live, tmp_path, "chart.pdf", figure_pdf())
    ((at, chunk, block, _),) = shows(page)
    move_to(page, at + 0.2)
    wait_shown(page, [block])
    page.wait_for_function(
        """() => { const i = document.querySelector('#figures-list img.figure');
            return i.complete && i.naturalWidth > 0; }"""
    )
    expect(item_button(page, block)).to_have_accessible_name("Figure 1 Play from here")
    page.locator("#figures-list img.figure").click()
    plays_from(page, chunk)
    wait_shown(page, [block])
    assert not live.outside


def with_unread_code(where: str) -> Any:
    """The Listen page of TWO_CHAPTERS with its code block made an item no chunk reads, as
    a step's cut or Skip silently makes one: shown where the voice passes it, and played
    from the first chunk heard after it (#2295). `where` is "between", the code between
    sentences as it stands, or "last", as if it were the first chapter's last block: shown
    once that chapter's last chunk ends, with that chunk to play from."""

    def handler(route: Route) -> None:
        answer = route.fetch()
        page = answer.text()
        found = re.search(
            r'(<script id="player-data" type="application/json">)(.*?)(</script>)', page
        )
        assert found is not None
        data = json.loads(found[2])
        event = data["shows"][1]  # the code block's
        chunks = data["chunks"]
        if where == "between":
            event[0] = chunks[event[1] - 1][1]
            event[1] += 1
        else:
            last = data["chapters"][1]["first"] - 1
            event[0] = chunks[last][1]
            event[1] = last
        block = json.dumps(data).replace("</", "<\\/")
        route.fulfill(response=answer, body=page[: found.start(2)] + block + page[found.end(2) :])

    return handler


def test_an_item_no_chunk_reads_plays_from_the_first_chunk_heard_after_it(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 5 and #2295: such an item plays from the first chunk heard after it.
    One after its chapter's last chunk plays from the next chapter's first, where the pane
    still shows it, rather than from the sentence before it, where it would leave."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    for where in ("between", "last"):
        page.route(LISTEN, with_unread_code(where))
        page.reload()
        at_rest(page)
        expect(page.locator("#timeline")).to_be_enabled()
        page.unroute(LISTEN)
        events = shows(page)
        formula, code, _table = (block for _, _, block, _ in events)
        data = player_data(page)
        move_to(page, events[2][0] + 0.2)
        wait_shown(page, [events[2][2], code, formula])
        item_button(page, code).click()
        if where == "between":
            plays_from(page, events[1][1])
            assert data["chunks"][events[1][1]][0] >= events[1][0] - 0.0005
        else:
            plays_from(page, data["chapters"][1]["first"])
        wait_shown(page, [code, formula])
        pause(page)
    assert not live.outside


# ---- minimised to a bar and brought back (#2299, spec decisions 7, 8, 19 and 25) -----------

PLAIN = b"# One\n\nJust text here, and nothing for the pane.\n\nA second sentence ends it.\n"


def minimised(page: Page) -> bool:
    found: bool = page.evaluate(
        "() => document.getElementById('figures').classList.contains('minimised')"
    )
    return found


def column(page: Page, selector: str) -> dict[str, float]:
    found: dict[str, float] = page.evaluate(
        """(selector) => { const r = document.querySelector(selector).getBoundingClientRect();
            return {left: r.left, right: r.right, width: r.width, height: r.height}; }""",
        selector,
    )
    return found


def test_minimise_folds_the_pane_to_a_bar_and_its_button_brings_it_back(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 19: a thin bar labelled Figures with a button that restores the pane;
    the text takes its room, and the figure shows in the text as today (decision 7). The
    state lasts for the page: a move on the timeline keeps it, and the pane comes back
    with what the voice reached meanwhile."""
    page = signed_in
    open_book(page, live, tmp_path, "chart.pdf", figure_pdf())
    (event,) = shows(page)
    pane = page.locator("#figures")
    minimise = pane.get_by_role("button", name="Minimise the figures pane")
    restore = pane.get_by_role("button", name="Show the figures pane")
    expect(minimise).to_be_visible()
    expect(minimise).to_be_enabled()
    expect(restore).to_be_hidden()
    wide = column(page, "#figures")
    desk = column(page, ".desk")
    minimise.click()
    assert minimised(page)
    expect(restore).to_be_visible()
    expect(restore).to_be_focused()  # the button that took the pressed one's place
    expect(minimise).to_be_hidden()
    # a thin bar, still the region labelled Figures, its name on it
    region = page.get_by_role("region", name="Figures")
    expect(region).to_be_visible()
    expect(page.locator("#figures-heading")).to_be_visible()
    expect(page.locator("#figures-list")).to_be_hidden()
    expect(page.locator("#figures-first")).to_be_hidden()
    frames(page)
    bar = column(page, "#figures")
    assert bar["width"] <= 56, bar
    assert bar["height"] > 100, bar
    # the text takes its room
    assert column(page, ".desk")["width"] >= desk["width"] + wide["width"] - bar["width"] - 2
    figure = page.locator("#text img.figure")
    expect(figure).to_be_visible()
    # the state lasts for the page: the voice moves on, the bar stays
    move_to(page, event[0] + 0.2)
    wait_shown(page, [event[2]])
    frames(page)
    assert minimised(page)
    expect(page.locator("#figures-list")).to_be_hidden()
    restore.click()
    assert not minimised(page)
    expect(minimise).to_be_focused()
    expect(restore).to_be_hidden()
    expect(page.locator(f"#figures-list > li[data-block='{event[2]}']")).to_be_visible()
    frames(page)
    assert abs(column(page, "#figures")["width"] - wide["width"]) < 2
    assert not live.outside


def test_the_keys_fold_and_restore_the_pane_and_the_focus_is_never_lost(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    minimise = page.locator("#figures .area-minimise")
    restore = page.locator("#figures .area-restore")
    minimise.focus()
    page.keyboard.press("Enter")
    expect(restore).to_be_focused()
    assert minimised(page)
    page.keyboard.press(" ")
    expect(minimise).to_be_focused()
    assert not minimised(page)
    page.keyboard.press("Enter")
    expect(restore).to_be_focused()
    # minimised, the bar's button sits between the text and the side panel in Tab order,
    # the panel opened beside it (#2302)
    page.locator("#panel-toggle").click()
    restore.focus()
    page.keyboard.press(tab_key(page))
    assert page.evaluate(
        "() => document.getElementById('context').contains(document.activeElement)"
    )
    page.keyboard.press(f"Shift+{tab_key(page)}")
    expect(restore).to_be_focused()
    assert not live.outside


def test_the_pane_says_where_the_first_figure_will_appear_until_it_does(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 8: one quiet line before the first item, gone when it shows, back on a
    rewind before it; never a live region (decision 25)."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    events = shows(page)
    first = page.locator("#figures-first")
    expect(first).to_be_visible()
    expect(first).to_have_text(
        "Figures, tables, formulas and code appear as you listen. "
        "Minimise this pane for more reading space."
    )
    assert page.evaluate(
        """() => !document.getElementById('figures-first').closest('[aria-live], [role=status],'
            + ' [role=log], [role=alert]')"""
    )
    move_to(page, events[0][0] + 0.2)
    wait_shown(page, [events[0][2]])
    expect(first).to_be_hidden()
    move_to(page, events[1][0] + 0.2)
    wait_shown(page, [events[1][2], events[0][2]])
    expect(first).to_be_hidden()
    move_to(page, max(events[0][0] - 0.5, 0))  # a rewind before the first
    wait_shown(page, [])
    expect(first).to_be_visible()
    assert not live.outside


def test_a_document_with_nothing_for_the_pane_starts_minimised_and_can_be_restored(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 8; the automatic start state is restored like any other."""
    page = signed_in
    open_book(page, live, tmp_path, "plain.md", PLAIN)
    assert shows(page) == []
    assert minimised(page)
    restore = page.get_by_role("button", name="Show the figures pane")
    expect(restore).to_be_visible()
    expect(restore).to_be_enabled()
    expect(page.locator("#figures-list")).to_be_hidden()
    assert column(page, "#figures")["width"] <= 56
    restore.click()
    assert not minimised(page)
    expect(page.locator("#figures .area-minimise")).to_be_focused()
    expect(page.locator("#figures-first")).to_be_visible()
    # the page drew it so: a reload starts minimised again (#2317 will remember it)
    page.reload()
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    assert minimised(page)
    assert not live.outside


def test_the_buttons_wait_for_the_script(signed_in: Page, live: Live, tmp_path: Path) -> None:
    """Drawn disabled until player.js wires them (#350): a press before is never lost."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    held: list[Route] = []
    page.route("**/static/player.js", lambda route: held.append(route))
    page.reload(wait_until="commit")
    page.wait_for_function("() => document.getElementById('figures') !== null")
    page.wait_for_function("() => document.readyState !== 'loading'")
    states = page.evaluate(
        "() => [...document.querySelectorAll('#figures .area-head button')].map(e => e.disabled)"
    )
    assert states == [True, True]
    assert held, "player.js was not requested"
    held[0].continue_()
    page.wait_for_function(
        "() => [...document.querySelectorAll('#figures .area-head button')].every(e => !e.disabled)"
    )
    page.unroute("**/static/player.js")
    assert not live.outside


def test_axe_passes_with_the_pane_shown_and_minimised(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """In light, dark and German, at 1024, 1280 and 1440 px: the pane or its bar beside the
    text at each, the side panel closed (#2302)."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    for language in ("en", "de"):
        if language == "de":
            page.set_extra_http_headers({"Accept-Language": "de"})
            page.reload()
            at_rest(page)
            expect(page.locator("#figures-first")).to_have_text(
                "Abbildungen, Tabellen, Formeln und Code erscheinen beim Hören. "
                "Minimieren Sie den Bereich für mehr Platz zum Lesen."
            )
        for width in (1024, 1280, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            frames(page)
            for folded in (False, True):
                if minimised(page) != folded:
                    page.evaluate(
                        """(folded) => document.querySelector(folded
                            ? '#figures .area-minimise' : '#figures .area-restore').click()""",
                        folded,
                    )
                frames(page)
                assert minimised(page) is folded
                expect(page.locator("#figures")).to_be_visible()
                button = ".area-restore" if folded else ".area-minimise"
                expect(page.locator(f"#figures {button}")).to_be_visible()
                # a notice's Shown beside button while the pane is visible (#2300)
                beside_shown = not folded
                assert shown_in_text(page) == [not beside_shown] * 3
                for each in page.locator("#text .shown-beside").all():
                    if beside_shown:
                        expect(each).to_be_visible()
                    else:
                        expect(each).to_be_hidden()
                state = "minimised" if folded else "shown"
                check_axe(page, f"listen, the figures pane {state}, {language}, {width} px")
    page.set_extra_http_headers({})
    page.set_viewport_size({"width": 1280, "height": 720})


# ---- while the pane shows, an item leaves the text (#2300, spec decision 7) -----------------

# what a notice box shows besides its words: the crop or picture, the text found in the file
# and the code
SHOWN_IN_TEXT = "#text .notice img.figure, #text .notice details, #text .notice pre.code"


def beside(page: Page, block: int) -> Any:
    """The notice box of item `block` in the text."""
    return page.locator(f"#text .notice:has(> .shown-beside[data-block='{block}'])")


def shown_in_text(page: Page) -> list[bool]:
    """Whether each crop, picture, printed text and code block in the text is drawn."""
    found: list[bool] = page.evaluate(
        """(selector) => [...document.querySelectorAll(selector)]
            .map((e) => e.getClientRects().length > 0)""",
        SHOWN_IN_TEXT,
    )
    return found


def test_while_the_pane_shows_a_figure_leaves_the_text_and_its_notice_stays(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 7: an item is shown in one place. While the pane is visible the notice
    box keeps its spoken words, still the sentence element, and a Shown beside button
    named after the item follows them; minimised, or where the pane does not stand beside
    the text, the crop shows in the text as today."""
    page = signed_in
    open_book(page, live, tmp_path, "chart.pdf", figure_pdf())
    ((_, _, block, _),) = shows(page)
    notice = beside(page, block)
    expect(notice).to_have_count(1)
    expect(notice).to_have_class(re.compile(r"\bs\b"))  # still the sentence element
    expect(notice.locator("> p > span")).to_have_text("Spoken notice: Figure 1 is skipped.")
    expect(notice.locator("> p")).to_be_visible()
    figure = page.locator("#text .notice img.figure")
    expect(figure).to_be_hidden()
    button = notice.get_by_role("button", name="Shown beside Figure 1", exact=True)
    expect(button).to_be_visible()
    expect(button).to_be_enabled()
    expect(button).to_have_text("Shown beside")
    # it follows the words, outside the `p > span` Focus listening copies
    assert notice.evaluate(
        """(box) => { const b = box.querySelector('.shown-beside');
            return b.parentElement === box && b.previousElementSibling === box.querySelector('p')
                && !box.querySelector('p').contains(b); }"""
    )
    # one line: the words and the button side by side
    words = notice.locator("> p").bounding_box()
    shown = button.bounding_box()
    assert words is not None
    assert shown is not None
    assert shown["x"] >= words["x"] + words["width"] - 1
    assert abs((shown["y"] + shown["height"] / 2) - (words["y"] + words["height"] / 2)) < 12
    # minimised: the crop shows in the text as today, and the button goes
    page.locator("#figures .area-minimise").click()
    expect(figure).to_be_visible()
    expect(button).to_be_hidden()
    page.locator("#figures .area-restore").click()
    expect(figure).to_be_hidden()
    expect(button).to_be_visible()
    # the side panel open over the pane leaves it where it is: the crop stays out of the
    # text (#2302)
    page.set_viewport_size({"width": 1280, "height": 900})
    page.locator("#panel-toggle").click()
    frames(page)
    expect(page.locator("#context")).to_be_visible()
    expect(figure).to_be_hidden()
    page.keyboard.press("Escape")
    # under 1024 px, where the pane does not stand beside the text, the crop stays there
    page.set_viewport_size({"width": 900, "height": 900})
    frames(page)
    expect(page.locator("#figures-list")).to_be_hidden()
    notice.scroll_into_view_if_needed()
    expect(figure).to_be_visible()
    expect(button).to_be_hidden()
    assert not live.outside


def test_while_the_pane_shows_printed_text_and_code_leave_the_text(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    formula, code, table = (block for _, _, block, _ in shows(page))
    assert len(shown_in_text(page)) == 3  # the formula's TeX, the code, the table's text
    assert shown_in_text(page) == [False, False, False]
    for block, name in ((formula, "Formula"), (code, "Code block"), (table, "Table")):
        button = beside(page, block).get_by_role("button", name=f"Shown beside {name}")
        expect(button).to_be_visible()
    page.locator("#figures .area-minimise").click()
    assert shown_in_text(page) == [True, True, True]
    expect(page.locator("#text .shown-beside").first).to_be_hidden()
    page.locator("#figures .area-restore").click()
    assert shown_in_text(page) == [False, False, False]
    assert not live.outside


def audio_at(page: Page) -> tuple[bool, float]:
    found: list[Any] = page.evaluate(
        "() => { const a = document.getElementById('audio'); return [a.paused, a.currentTime]; }"
    )
    return bool(found[0]), float(found[1])


def test_shown_beside_brings_its_item_to_the_top_of_the_pane_and_leaves_the_audio(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 7: a click brings the item to the front of the pane, even before the
    voice reaches it; it stays there until the next show event or a jump re-sorts the
    list. The click neither plays nor moves the audio."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    events = shows(page)
    formula, code, table = (block for _, _, block, _ in events)
    move_to(page, events[0][0] + 0.2)  # the formula reached, not the others
    wait_shown(page, [formula])
    wait_for_seek(page)
    before = audio_at(page)
    marked = highlighted(page)
    assert before[0], "the audio is paused"
    beside(page, table).locator(".shown-beside").click()
    wait_shown(page, [table, formula])  # not reached yet, and on top
    expect(page.locator(f"#figures-list > li[data-block='{table}']")).to_have_class(
        re.compile(r"\bnewest\b")
    )
    expect(page.locator(f"#figures-list > li[data-block='{formula}']")).not_to_have_class(
        re.compile(r"\bnewest\b")
    )
    expect(page.locator(f"#figures-list > li[data-block='{table}']")).to_be_in_viewport()
    expect(page.locator("#figures-first")).to_be_hidden()
    frames(page)
    assert audio_at(page) == before  # neither played nor moved
    assert highlighted(page) == marked
    # an item already shown comes to the top too
    beside(page, formula).locator(".shown-beside").click()
    wait_shown(page, [formula, table])
    frames(page)
    assert audio_at(page) == before
    # a jump re-sorts the list, also one to a place with the same items reached
    move_to(page, events[0][0] + 0.3)
    wait_shown(page, [formula])
    # so does the next show event, as the voice goes on
    beside(page, table).locator(".shown-beside").click()
    wait_shown(page, [table, formula])
    page.locator("#play").click()
    wait_shown(page, [code, formula])
    page.locator("#play").click()
    assert not live.outside


def test_focus_listening_copies_only_a_notices_spoken_words(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """`copy()` in player.js: the stage shows the notice's words, never the button."""
    page = signed_in
    open_book(page, live, tmp_path, "chart.pdf", figure_pdf())
    ((_, _, block, _),) = shows(page)
    notice = beside(page, block)
    notice.locator("> p").click()
    page.get_by_role("button", name="Pause").click()
    expect(notice).to_have_attribute("aria-current", "true")
    page.locator("#focus-on").click()
    expect(page.locator("#focus-now")).to_have_text("Spoken notice: Figure 1 is skipped.")
    assert not live.outside


def test_the_shown_beside_buttons_wait_for_the_script(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Drawn disabled until player.js wires them (#350)."""
    page = signed_in
    open_book(page, live, tmp_path, "two.md", TWO_CHAPTERS)
    held: list[Route] = []
    page.route("**/static/player.js", lambda route: held.append(route))
    page.reload(wait_until="commit")
    page.wait_for_function("() => document.getElementById('figures') !== null")
    page.wait_for_function("() => document.readyState !== 'loading'")
    states = page.evaluate(
        "() => [...document.querySelectorAll('#text .shown-beside')].map((e) => e.disabled)"
    )
    assert states == [True, True, True]
    assert held, "player.js was not requested"
    held[0].continue_()
    page.wait_for_function(
        "() => [...document.querySelectorAll('#text .shown-beside')].every((e) => !e.disabled)"
    )
    page.unroute("**/static/player.js")
    assert not live.outside
