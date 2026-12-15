"""The Listen page of the Working Reader in Chromium (#392, #393): the sentence being read
is marked plainly, without motion (D-709, #452), with a pale fill and a bar beside it
(D-724), and a heard one keeps no tint (D-720); a sentence
is told to screen readers only when the person switched that on; the context panel over the
figures pane and beside it (#2302), the timeline, the buttons drawn disabled until the script
wires them, and a book of 1,000 pages.

The fake voice speaks 0.1 s per character (`test_player.PER_CHARACTER`), so the sentences
last long enough to be seen.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Literal

import pytest
from epub_maker import make_epub
from long_book import long_book
from playwright.sync_api import Page, Route, expect
from test_player import (
    built_m4b,
    choose_speed,
    chunk_id,
    highlighted,
    listen_to,
    make_audiobook,
    paused,
)
from test_web_listen import LANGUAGES_PAPER

from conftest import Live, check_axe, tab_key, trace_without_dom_snapshots
from sci2audio.core.export import to_data
from sci2audio.output.readalong import to_json

NOW = "#text .s.now"


def look(page: Page, selector: str) -> dict[str, Any]:
    """How an element is drawn: its animations (and the page's), its background and lines."""
    return dict(
        page.evaluate(
            """(selector) => {
                const e = document.querySelector(selector);
                if (!e) return {id: ''};
                const style = getComputedStyle(e);
                return {id: e.id, animations: e.getAnimations().length,
                        all: document.getAnimations().length,
                        background: style.backgroundColor, image: style.backgroundImage,
                        line: style.textDecorationLine};
            }""",
            selector,
        )
    )


def marked_plainly(page: Page, selector: str) -> dict[str, Any]:
    """The mark of the sentence being read (D-709): a colour of its own, nothing moving,
    no underline, no growing gradient."""
    now = look(page, selector)
    assert now["id"], now
    assert now["animations"] == 0, now
    assert now["all"] == 0, now
    assert now["line"] == "none", now
    assert now["image"] == "none", now
    assert now["background"] not in ("", "rgba(0, 0, 0, 0)", "transparent"), now
    return now


def change_theme(page: Page, scheme: Literal["light", "dark"]) -> None:
    """Switch the colour scheme and let the transitions it starts end (#500). Firefox and
    WebKit on macOS run the switches' 0.2 s colour transition on a theme change, which
    `document.getAnimations()` counts; Chromium does not start it. Only CSS transitions are
    awaited, so a keyframe animation still fails `marked_plainly`'s `all == 0` (D-709)."""
    page.emulate_media(color_scheme=scheme)
    page.evaluate(
        """() => new Promise((done) => requestAnimationFrame(() => done(Promise.allSettled(
            document.getAnimations().filter((a) => a instanceof CSSTransition)
                .map((a) => a.finished)))))"""
    )


def book_time(page: Page) -> float:
    return float(
        page.evaluate(
            """() => {
                const data = JSON.parse(document.getElementById('player-data').textContent);
                const audio = document.getElementById('audio');
                const name = decodeURIComponent(audio.getAttribute('src').split('/').pop());
                const c = data.chapters.find((c) => c.file === name) || data.chapters[0];
                return audio.currentTime + c.offset;
            }"""
        )
    )


def stretch_of(page: Page, element: str) -> tuple[float, float]:
    data = page.evaluate("() => JSON.parse(document.getElementById('player-data').textContent)")
    times = [(start, end) for start, end, _c, e in data["chunks"] if e == element]
    return times[0][0], times[-1][1]


def bar_beside(page: Page, bar: str, element: str) -> dict[str, float]:
    """The bar (D-724) against the element's lines, once it is at rest: where its top and
    bottom are off from the lines' (in px), and its left edge against the text column and the
    box it is in. The page places the bar in the frame after the mark moved or the text
    reflowed, and a busy computer draws that frame late (#2433), so this waits for frames
    and not for a time: until five in a row show the same. It never waits for the right
    place, so a bar that stays in a wrong one is told."""
    found: dict[str, float] = page.evaluate(
        """([bar, element]) => new Promise((done) => {
            // a scroll under way changes the last digits of a difference
            const rounded = (px) => Math.round(px * 100) / 100;
            const look = () => {
                const b = document.querySelector(bar);
                const e = document.querySelector(element);
                if (!b || !e || !b.offsetParent) return {shown: 0};
                const box = b.getBoundingClientRect();
                const lines = [...e.getClientRects()].filter((r) => r.width && r.height);
                const style = getComputedStyle(b);
                return {
                    shown: 1,
                    top: rounded(box.top - Math.min(...lines.map((r) => r.top))),
                    bottom: rounded(box.bottom - Math.max(...lines.map((r) => r.bottom))),
                    left: box.left,
                    lines: Math.min(...lines.map((r) => r.left)),
                    width: parseFloat(style.borderLeftWidth),
                    colour: style.borderLeftColor,
                    animations: b.getAnimations().length,
                    transition: parseFloat(style.transitionDuration) || 0,
                    outer: b.offsetParent.getBoundingClientRect().left,
                };
            };
            let last = "";
            let same = 0;
            let frames = 0;
            const step = () => {
                const at = look();
                const now = JSON.stringify(at);
                same = now === last ? same + 1 : 1;
                last = now;
                frames += 1;
                if (same === 5 || frames === 100) done({...at, rest: same === 5});
                else requestAnimationFrame(step);
            };
            requestAnimationFrame(step);
        })""",
        [bar, element],
    )
    return found


def assert_beside(page: Page, bar: str, element: str) -> dict[str, float]:
    """The bar is shown, spans exactly the element's lines and stands left of them: on the
    sheet inside it, in its left padding; in Focus inside the window."""
    at = bar_beside(page, bar, element)
    assert at["rest"], f"the bar never came to rest: {at}"
    assert at["shown"], at
    assert abs(at["top"]) <= 1, at
    assert abs(at["bottom"]) <= 1, at
    assert at["left"] < at["lines"], at
    assert at["left"] >= (at["outer"] if bar == "#now-bar" else 0), at
    assert at["width"] == 3, at
    assert at["animations"] == 0, at
    assert at["transition"] == 0, at
    return at


def test_the_sentence_being_read_is_marked_plainly_and_a_heard_one_has_no_tint(
    signed_in: Page, live: Live
) -> None:
    """D-709 (#452), D-720, D-724: the sentence being read is marked at once, without motion
    or underline, with a pale fill and a bar beside its lines, while the voice reads, at
    another speed and paused; a heard one has no tint left, nor one under the pointer."""
    page = signed_in
    make_audiobook(page, live)
    expect(page.locator("#now-bar")).to_be_hidden()  # nothing read yet
    page.get_by_role("button", name="Play").click()
    page.wait_for_function("() => document.querySelector('#text .s.now') !== null")
    first = marked_plainly(page, NOW)
    assert_beside(page, "#now-bar", NOW)
    page.wait_for_timeout(400)  # well into the sentence: still the same plain mark
    assert marked_plainly(page, NOW) == first
    # the next sentence takes the mark and the bar over; the one read keeps nothing
    page.wait_for_function(
        f"() => document.querySelector('{NOW}')?.id !== '{first['id']}'", timeout=20_000
    )
    heard = look(page, f"#{first['id']}")
    assert heard["background"] in ("rgba(0, 0, 0, 0)", "transparent"), heard
    expect(page.locator(f"#{first['id']}")).not_to_have_class(re.compile(r"\bdone\b"))
    assert heard["line"] == "none", heard
    marked_plainly(page, NOW)
    assert_beside(page, "#now-bar", NOW)
    choose_speed(page, "1.5\u00d7")
    page.wait_for_function("() => document.getElementById('audio').playbackRate === 1.5")
    marked_plainly(page, NOW)
    page.get_by_role("button", name="Pause").click()
    page.wait_for_function("() => document.getElementById('audio').paused")
    marked_plainly(page, NOW)
    assert_beside(page, "#now-bar", NOW)
    # under the pointer: no tint either
    page.locator(f"#{first['id']}").hover()
    assert look(page, f"#{first['id']}")["background"] in ("rgba(0, 0, 0, 0)", "transparent")
    check_axe(page, "listen, reading")
    change_theme(page, "dark")
    marked_plainly(page, NOW)
    assert_beside(page, "#now-bar", NOW)
    check_axe(page, "listen, reading, dark")
    page.emulate_media(color_scheme="light")


def test_the_bar_follows_the_sentence_when_the_text_reflows(signed_in: Page, live: Live) -> None:
    """D-724: the bar is placed again when the window's width changes the sentence's lines,
    stays inside the sheet on a phone, and stays visible in forced colours."""
    page = signed_in
    make_audiobook(page, live)
    target = chunk_id(page, "We measured it twice.")
    page.locator(f"#{target}").click()
    page.get_by_role("button", name="Pause").click()
    page.wait_for_function("() => document.getElementById('audio').paused")
    wide = assert_beside(page, "#now-bar", NOW)
    page.set_viewport_size({"width": 700, "height": 720})
    page.wait_for_function("() => window.innerWidth === 700")
    narrow = assert_beside(page, "#now-bar", NOW)
    assert narrow["left"] != wide["left"], (wide, narrow)
    page.set_viewport_size({"width": 1280, "height": 720})
    page.wait_for_function("() => window.innerWidth === 1280")
    page.emulate_media(forced_colors="active")
    bar = assert_beside(page, "#now-bar", NOW)
    assert bar["colour"] not in ("rgba(0, 0, 0, 0)", "transparent"), bar
    page.emulate_media(forced_colors="none")


def test_the_bar_is_looked_at_once_it_is_placed(signed_in: Page, live: Live) -> None:
    """#2433: the page places the bar in its next frame, which a busy computer draws late.
    Here every frame comes 0.3 s late: until then the bar stands beside the sentence before,
    and in Focus there is none."""
    page = signed_in
    make_audiobook(page, live)
    page.locator(f"#{chunk_id(page, 'We measured it twice.')}").click()
    page.get_by_role("button", name="Pause").click()
    page.wait_for_function("() => document.getElementById('audio').paused")
    assert_beside(page, "#now-bar", NOW)
    page.evaluate(
        """() => {
            const frame = window.requestAnimationFrame.bind(window);
            window.requestAnimationFrame = (step) => setTimeout(() => frame(step), 300);
        }"""
    )
    page.locator(f"#{chunk_id(page, 'Things happen')}").evaluate("e => e.click()")
    assert_beside(page, "#now-bar", NOW)
    page.get_by_role("button", name="Focus listening").click()
    assert_beside(page, "#focus-bar", "#focus-now")


def test_a_bar_in_the_wrong_place_is_caught(signed_in: Page, live: Live) -> None:
    """The check itself (#2433): it waits for the bar, not until the bar is right."""
    page = signed_in
    make_audiobook(page, live)
    page.locator(f"#{chunk_id(page, 'We measured it twice.')}").click()
    page.get_by_role("button", name="Pause").click()
    page.wait_for_function("() => document.getElementById('audio').paused")
    bar = page.locator("#now-bar")
    for name, value in (("margin-top", "6px"), ("margin-left", "60px"), ("display", "none")):
        assert_beside(page, "#now-bar", NOW)
        bar.evaluate("(b, [name, value]) => b.style.setProperty(name, value)", [name, value])
        with pytest.raises(AssertionError):
            assert_beside(page, "#now-bar", NOW)
        bar.evaluate("(b, name) => b.style.removeProperty(name)", name)
    with pytest.raises(AssertionError):  # beside another sentence
        assert_beside(page, "#now-bar", f"#{chunk_id(page, 'Things happen')}")
    bar.evaluate(
        """(b) => {
            let n = 0;
            const move = () => {
                b.style.marginTop = `${n++ % 2}px`;
                requestAnimationFrame(move);
            };
            move();
        }"""
    )
    with pytest.raises(AssertionError, match="never came to rest"):
        assert_beside(page, "#now-bar", NOW)


def test_under_reduced_motion_the_mark_is_the_same(signed_in: Page, live: Live) -> None:
    page = signed_in
    make_audiobook(page, live)
    page.get_by_role("button", name="Play").click()
    page.wait_for_function("() => document.querySelector('#text .s.now') !== null")
    moving = marked_plainly(page, NOW)
    page.get_by_role("button", name="Pause").click()
    page.emulate_media(reduced_motion="reduce")
    still = marked_plainly(page, NOW)
    assert still["background"] == moving["background"]
    page.emulate_media(reduced_motion="no-preference")


def watch_reading(page: Page) -> None:
    page.locator("#reading").evaluate(
        """region => {
            window.read = [];
            new MutationObserver(() => window.read.push(region.textContent))
                .observe(region, {childList: true, characterData: true, subtree: true});
        }"""
    )


def test_each_sentence_is_announced_only_when_switched_on(signed_in: Page, live: Live) -> None:
    page = signed_in
    document = make_audiobook(page, live)
    # off by default: no region speaks the reading (D-300); test_player watches #message
    expect(page.locator("#reading")).to_have_count(0)
    page.goto(f"{live.url}/appearance?announce=on&back=/documents/{document}/listen")
    page.wait_for_url(f"{live.url}/documents/{document}/listen")
    region = page.locator("#reading")
    expect(region).to_have_attribute("aria-live", "polite")
    watch_reading(page)
    page.get_by_role("button", name="Play").click()
    ids: list[str] = []
    while len(ids) < 3:
        last = json.dumps(ids[-1] if ids else "")
        page.wait_for_function(
            f"() => (document.querySelector('{NOW}')?.id ?? '') !== {last}", timeout=20_000
        )
        ids.append(highlighted(page))
    page.get_by_role("button", name="Pause").click()
    read = page.evaluate("() => window.read")
    texts = [page.locator(f"#{i}").evaluate("e => e.textContent.trim()") for i in ids]
    assert read[: len(texts)] == texts, (read, texts)  # once per sentence, its words
    count = len(read)
    page.wait_for_timeout(1500)  # paused: nothing more is said
    assert len(page.evaluate("() => window.read")) == count


# keeps what the region says at each change: its words with the language each is named in
HEAR = """() => {
    const region = document.getElementById('reading');
    window.told = [];
    new MutationObserver(() => {
        const runs = [];
        const texts = document.createTreeWalker(region, NodeFilter.SHOW_TEXT);
        while (texts.nextNode()) {
            const { data, parentElement } = texts.currentNode;
            const { lang } = parentElement.closest('[lang]');
            if (runs.length && (runs.at(-1)[0] === lang || !data.trim())) runs.at(-1)[1] += data;
            else if (data.trim()) runs.push([lang, data]);
        }
        window.told.push(runs.map(([lang, words]) => [lang, words.trim().split(/\\s+/).join(' ')]));
    }).observe(region, {childList: true});
}"""


def test_an_announced_sentence_names_the_document_s_language(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#2402 (WCAG 3.1.2): an English paper in a German interface. Each sentence is told as
    English; what the page adds to it, a notice box's label and "(not read)" after a cut,
    stays German."""
    page = signed_in
    paper = (
        b"# Introduction\n\nThings go well. They happen (Smith, 2020) and more.\n\n"
        b"```\nprint(1)\n```\n\n$$E = mc^2$$\n\nText after it.\n"
    )
    listen_to(page, live, tmp_path / "paper.md", paper)
    page.set_extra_http_headers({"Accept-Language": "de"})
    page.goto(f"{live.url}/appearance?announce=on&back={page.url.removeprefix(live.url)}")
    expect(page.locator("html")).to_have_attribute("lang", "de")
    expect(page.locator("#timeline")).to_be_enabled()
    page.evaluate(HEAR)
    page.locator("#play").click()
    last = page.locator("#text .s", has_text="Text after it.")
    expect(last).to_have_attribute("aria-current", "true", timeout=60_000)
    assert page.evaluate("() => window.told") == [
        [["en", "Introduction"]],
        [["en", "Things go well."]],
        [["en", "They happen (Smith, 2020)"], ["de", "(nicht gelesen)"], ["en", "and more."]],
        [["de", "Gesprochener Hinweis:"], ["en", "A code block is skipped. print(1)"]],
        [
            ["de", "Gesprochener Hinweis:"],
            ["en", "A formula is skipped."],
            ["de", "In der Datei gefundener Text"],
            ["en", "E = mc^2"],
        ],
        [["en", "Text after it."]],
    ]
    page.locator("#play").click()
    check_axe(page, "listen with a sentence announced in another language")
    page.set_extra_http_headers({})
    assert not live.outside


# the interface's words on the sheet and the language each is named in; a sentence's words
# as runs of one language each, as HEAR keeps them
ON_THE_SHEET = """() => {
    const text = document.getElementById('text');
    const of = (e) => e.closest('[lang]').lang;
    const all = (selector) => [...text.querySelectorAll(selector)];
    const runs = (element) => {
        const found = [];
        const texts = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
        while (texts.nextNode()) {
            const { data, parentElement } = texts.currentNode;
            const lang = of(parentElement);
            if (found.length && (found.at(-1)[0] === lang || !data.trim())) found.at(-1)[1] += data;
            else if (data.trim()) found.push([lang, data]);
        }
        return found.map(([lang, words]) => [lang, words.trim().split(/\\s+/).join(' ')]);
    };
    return {
        marks: all('.page-mark span').map((e) => [of(e), e.textContent]),
        at: all('.page-at').map((e) => [of(e), getComputedStyle(e, '::before').content]),
        tags: all('.unread-tag').map((e) => [of(e), e.textContent, of(e.parentElement)]),
        beside: all('.shown-beside').map((e) => [of(e), e.textContent]),
        said: runs(all('.s').find((e) => e.textContent.includes('It took'))),
    };
}"""


def test_the_interface_s_words_on_the_sheet_name_its_language(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#2460 (WCAG 3.1.2): an English paper in a German interface. A page mark, "(read as
    “…”)", the "Not read:" tag and a notice box's "Shown beside" button are German on the
    sheet; the words the voice said, in the quotes, stay English, also as announced."""
    page = signed_in
    # the figures pane beside the text, so the box shows its "Shown beside" button
    page.set_viewport_size({"width": 1440, "height": 900})
    listen_to(page, live, tmp_path / "paper.epub", make_epub(LANGUAGES_PAPER))
    page.set_extra_http_headers({"Accept-Language": "de"})
    page.goto(f"{live.url}/appearance?announce=on&back={page.url.removeprefix(live.url)}")
    expect(page.locator("html")).to_have_attribute("lang", "de")
    expect(page.locator("#timeline")).to_be_enabled()
    page.evaluate(HEAR)
    page.locator("#play").click()
    last = page.locator("#text .s", has_text="Text after it.")
    expect(last).to_have_attribute("aria-current", "true", timeout=60_000)
    page.locator("#play").click()
    read_as = [["de", "(gelesen als „"], ["en", "milliseconds"], ["de", "“)"]]
    assert page.evaluate(ON_THE_SHEET) == {
        "marks": [["de", "Seite 1"]],
        "at": [["de", '"Seite 2"']],
        "tags": [["de", "Nicht vorgelesen:", "en"]] * 2,
        "beside": [["de", "Daneben gezeigt"]],
        "said": [["en", "It took 5 ms"], *read_as, ["en", "in all."]],
    }
    told = page.evaluate("() => window.told")
    assert [["en", "It took 5 ms"], *read_as, ["en", "in all."]] in told, told
    # the page mark inside the sentence is drawn by the style sheet: never told
    cut = [["en", "They happen (Smith, 2020)"], ["de", "(nicht gelesen)"]]
    assert [*cut, ["en", "and more on the next page."]] in told, told
    expect(page.locator(".shown-beside")).to_be_visible()
    check_axe(page, "listen with the interface's words in another language than the text")
    page.set_extra_http_headers({})
    assert not live.outside


def test_the_panel_beside_the_pane_and_over_it(signed_in: Page, live: Live) -> None:
    """Spec #2294 decision 23 (#2302): closed until its button or P at every width; from
    1700 px it opens beside the figures pane, below over it."""
    page = signed_in
    make_audiobook(page, live)
    panel = page.locator("#context")
    toggle = page.locator("#panel-toggle")
    # from 1700 px: closed, then beside the pane, hidden and shown by its button
    page.set_viewport_size({"width": 1800, "height": 900})
    expect(panel).to_be_hidden()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    expect(toggle).to_have_accessible_name("Show the side panel")
    toggle.click()
    expect(panel).to_be_visible()
    expect(toggle).to_have_attribute("aria-expanded", "true")
    expect(toggle).to_have_accessible_name("Hide the side panel")
    assert panel.evaluate("e => getComputedStyle(e).position") == "sticky"
    toggle.click()
    expect(panel).to_be_hidden()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    toggle.click()
    expect(panel).to_be_visible()
    # the tabs: one tab stop, the arrow keys move between them
    page.locator("#tab-outline").focus()
    page.keyboard.press("ArrowLeft")
    expect(page.locator("#tab-changes")).to_be_focused()
    expect(page.locator("#tab-changes")).to_have_attribute("aria-selected", "true")
    expect(page.locator("#panel-changes")).to_be_visible()
    expect(page.locator("#panel-outline")).to_be_hidden()
    expect(page.locator("#panel-changes")).to_contain_text("Citations")
    expect(page.locator("#panel-changes").get_by_role("link", name="Open Prepare")).to_be_visible()
    page.keyboard.press("End")
    expect(page.locator("#tab-captures")).to_be_focused()  # the third tab (#474, #397)
    expect(page.locator("#tab-captures")).to_have_text("Captures (0)")
    expect(page.locator("#panel-captures")).to_be_visible()
    expect(page.locator("#captures-empty")).to_be_visible()
    page.keyboard.press("ArrowLeft")
    expect(page.locator("#tab-outline")).to_be_focused()
    expect(page.locator("#panel-outline")).to_be_visible()
    check_axe(page, "listen, panel beside the pane")
    # below 1700 px: closed, then over the pane; Esc closes it and gives the focus back
    page.set_viewport_size({"width": 1024, "height": 768})
    expect(panel).to_be_hidden()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    width = page.locator(".sheet").evaluate("e => e.getBoundingClientRect().width")
    toggle.click()
    expect(panel).to_be_visible()
    expect(page.locator("#tab-outline")).to_be_focused()
    assert page.locator(".sheet").evaluate("e => e.getBoundingClientRect().width") == width
    assert panel.evaluate("e => getComputedStyle(e).position") == "fixed"
    check_axe(page, "listen, panel over the pane")
    page.keyboard.press("Escape")
    expect(panel).to_be_hidden()
    expect(toggle).to_be_focused()
    toggle.click()
    page.locator("#panel-close").click()
    expect(panel).to_be_hidden()
    expect(toggle).to_be_focused()
    # where a click gives a button no focus, as in Safari, the Close button still gives the
    # focus to the toggle (#498): here the press leaves the focus nowhere first
    toggle.click()
    page.evaluate("() => document.activeElement.blur()")
    page.locator("#panel-close").dispatch_event("click")
    expect(panel).to_be_hidden()
    expect(toggle).to_be_focused()
    page.set_viewport_size({"width": 1280, "height": 720})


def uncovered(page: Page) -> bool:
    """True when nothing is drawn over the middle of the focused element."""
    return bool(
        page.evaluate(
            """() => {
                const e = document.activeElement;
                const r = e.getBoundingClientRect();
                e.scrollIntoView({ block: "center" });
                const s = e.getBoundingClientRect();
                const hit = document.elementFromPoint(s.left + s.width / 2, s.top + s.height / 2);
                return r.width > 0 && !!hit && (hit === e || e.contains(hit));
            }"""
        )
    )


def test_below_1700_px_the_focus_never_goes_under_the_panel(signed_in: Page, live: Live) -> None:
    """#444 (WCAG 2.4.11): the open panel closes when the focus leaves it, by Tab
    past its last control or Shift+Tab before its first, and the focus stays where it went."""
    page = signed_in
    make_audiobook(page, live)
    page.set_viewport_size({"width": 1024, "height": 768})
    panel = page.locator("#context")
    toggle = page.locator("#panel-toggle")
    toggle.click()
    expect(panel).to_be_visible()
    page.locator("#follow").focus()
    expect(panel).to_be_visible()
    # WebKit, like Safari, leaves buttons out of plain Tab: tab_key() moves to every item (#497)
    page.keyboard.press(tab_key(page))  # past its last control
    expect(panel).to_be_hidden()
    expect(page.locator("#follow")).not_to_be_focused()
    assert uncovered(page)
    toggle.click()
    expect(page.locator("#tab-outline")).to_be_focused()
    # before its first: the figures pane's bar it covered (#2302; the paper has no figure)
    page.keyboard.press(f"Shift+{tab_key(page)}")
    expect(panel).to_be_hidden()
    expect(page.locator("#figures .area-restore")).to_be_focused()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    assert uncovered(page)
    page.set_viewport_size({"width": 1280, "height": 720})


def test_below_1700_px_a_click_on_text_inside_the_panel_leaves_it_open(
    signed_in: Page, live: Live
) -> None:
    """#447: a click on text inside the open panel sends the focus nowhere (no related
    target); the panel stays open, and only a move of the focus outside it closes it."""
    page = signed_in
    make_audiobook(page, live)
    page.set_viewport_size({"width": 1024, "height": 768})
    panel = page.locator("#context")
    page.locator("#panel-toggle").click()
    expect(page.locator("#tab-outline")).to_be_focused()
    page.locator("#tab-changes").click()
    expect(page.locator("#tab-changes")).to_be_focused()
    page.locator("#panel-changes .chg-name").first.click()
    expect(page.locator("#tab-changes")).not_to_be_focused()
    expect(panel).to_be_visible()
    expect(page.locator("#panel-toggle")).to_have_attribute("aria-expanded", "true")
    page.keyboard.press(tab_key(page))  # from where the press left the focus
    browser = page.context.browser.browser_type.name  # type: ignore[union-attr]
    if browser != "chromium":
        # Firefox and WebKit start Tab from the pressed text, not from <main>, which the
        # press focused: the next stop is the panel's last, the glossary (#1706), so the
        # focus is still inside and the panel stays open. The next Tab leaves it (#1997)
        expect(page.locator("#glossary")).to_be_focused()
        expect(panel).to_be_visible()
        page.keyboard.press(tab_key(page))
        if browser == "webkit":
            # past the page's last stop WebKit leaves the page for the browser's own bar,
            # a move to nowhere, which closes the panel as one to the page does (#502)
            assert page.evaluate("() => document.activeElement === document.body")
    expect(panel).to_be_hidden()
    assert uncovered(page)
    page.locator("#panel-toggle").click()
    page.locator("#tab-outline").click()
    page.locator("#panel-outline .chapter-button").last.click()  # the press is not lost
    expect(panel).to_be_visible()
    expect(page.locator("#panel-outline .chapter-button").last).to_have_attribute(
        "aria-current", "true"
    )
    page.set_viewport_size({"width": 1280, "height": 720})


def test_below_1700_px_a_press_that_never_ends_does_not_hold_the_panel_open(
    signed_in: Page, live: Live
) -> None:
    """#451: a press inside the panel whose release never comes (a drag out of the
    window, a context menu, another window) ends with the next key, a context menu or the
    window losing the focus; the next move of the focus outside then closes the panel."""
    page = signed_in
    make_audiobook(page, live)
    page.set_viewport_size({"width": 1024, "height": 768})
    panel = page.locator("#context")
    toggle = page.locator("#panel-toggle")
    pressed = "e => e.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true}))"
    toggle.click()
    page.locator("#tab-outline").evaluate(pressed)  # down, and never up
    page.locator("#follow").focus()
    page.keyboard.press("Tab")  # the key ends the press: out of the panel
    expect(panel).to_be_hidden()
    expect(page.locator("#follow")).not_to_be_focused()
    assert uncovered(page)
    for ended in (
        "() => window.dispatchEvent(new MouseEvent('contextmenu', {bubbles: true}))",
        "() => window.dispatchEvent(new Event('blur'))",
    ):
        toggle.click()
        expect(panel).to_be_visible()
        page.locator("#tab-outline").evaluate(pressed)
        page.evaluate(ended)
        page.get_by_role("button", name="Play").focus()  # no key: the focus moves by itself
        expect(panel).to_be_hidden()
        expect(toggle).to_have_attribute("aria-expanded", "false")
    page.set_viewport_size({"width": 1280, "height": 720})


def test_the_timeline_moves_the_reading_by_keyboard(signed_in: Page, live: Live) -> None:
    page = signed_in
    make_audiobook(page, live)
    timeline = page.get_by_role("slider", name="Position in the audiobook")
    expect(timeline).to_have_attribute("aria-valuetext", re.compile(r"^0:00 of 0:\d\d$"))
    timeline.focus()
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    page.wait_for_function("() => document.getElementById('timeline').value === '10'")
    page.wait_for_function("() => document.getElementById('audio').readyState >= 1")
    assert paused(page)  # moving while paused does not start the voice
    assert abs(book_time(page) - 10) < 0.2, book_time(page)
    data = page.evaluate("() => JSON.parse(document.getElementById('player-data').textContent)")
    expected = [e for start, _end, _c, e in data["chunks"] if start <= 10.0005][-1]
    assert highlighted(page) == expected
    expect(timeline).to_have_attribute("aria-valuetext", re.compile(r"^0:10 of 0:\d\d$"))
    expect(page.locator("#clock")).to_have_text(re.compile(r"^0:10 of 0:\d\d$"))
    expect(timeline).to_be_focused()


def test_a_jump_ahead_while_playing_leaves_no_tint(signed_in: Page, live: Live) -> None:
    """#444 (a): only a sentence the voice read through in order keeps the tint;
    one left by a jump of two or more sentences while playing does not."""
    page = signed_in
    make_audiobook(page, live)
    left = chunk_id(page, "Things happen")
    page.locator(f"#{left}").click()
    page.wait_for_function("() => !document.getElementById('audio').paused")
    expect(page.locator(NOW)).to_have_id(left)
    target = chunk_id(page, "We measured it twice.")
    assert target != left
    page.locator(f"#{target}").click()
    expect(page.locator(NOW)).to_have_id(target)
    page.wait_for_function("() => !document.getElementById('audio').paused")  # its chapter's file
    expect(page.locator(f"#{left}")).not_to_have_class(re.compile(r"\bdone\b"))
    expect(page.locator("#text .s.done")).to_have_count(0)


def test_a_timeline_move_saves_the_position_and_reaches_the_end(
    signed_in: Page, live: Live
) -> None:
    """#444 (b): a move on the timeline is saved like every move (#153);
    End reaches the book's end, which a 5 s step could not."""
    page = signed_in
    make_audiobook(page, live)
    timeline = page.get_by_role("slider", name="Position in the audiobook")
    timeline.focus()
    with page.expect_request(
        lambda request: request.url.endswith("/position") and request.method == "POST"
    ) as saved:
        page.keyboard.press("ArrowRight")
    assert json.loads(saved.value.post_data or "{}")["time"] == 5
    end = float(timeline.get_attribute("max") or 0)
    assert end % 5, end  # not a multiple of the old step
    with page.expect_request(
        lambda request: request.url.endswith("/position") and request.method == "POST"
    ) as saved:
        page.keyboard.press("End")
    assert json.loads(saved.value.post_data or "{}")["time"] == end
    assert float(timeline.input_value()) == end
    total = page.locator("#clock").inner_text().split(" of ")[1]
    expect(page.locator("#clock")).to_have_text(f"{total} of {total}")
    page.keyboard.press("Home")
    page.wait_for_function("() => document.getElementById('timeline').value === '0'")


def test_every_button_waits_for_the_script(signed_in: Page, live: Live) -> None:
    """Drawn disabled until player.js wires it (#350, #427): a press before is never lost."""
    page = signed_in
    make_audiobook(page, live)
    held: list[Route] = []
    page.route("**/static/player.js", lambda route: held.append(route))
    page.reload(wait_until="commit")
    page.wait_for_function("() => document.getElementById('dock') !== null")
    page.wait_for_function("() => document.readyState !== 'loading'")
    controls = (
        "#dock button:not([hidden]), #dock input, #context button, #panel-toggle, #focus-on, "
        "#focus-off"
    )
    states = page.evaluate(
        f"() => [...document.querySelectorAll('{controls}')].map(e => e.disabled)"
    )
    assert len(states) >= 10, states
    assert all(states), states
    assert held, "player.js was not requested"
    held[0].continue_()
    # the capture keys stay disabled while no sentence is being read (#474, #397)
    page.wait_for_function(
        f"() => [...document.querySelectorAll('{controls}')]"
        ".every(e => !e.disabled || e.classList.contains('capkey'))"
    )
    page.locator("#next-sentence").click()
    for kind in ("note", "quote", "mark"):
        expect(page.locator(f"#capture-{kind}")).to_be_enabled()
    page.unroute("**/static/player.js")


def test_a_book_of_a_thousand_pages_moves_one_sentence_at_a_time(
    signed_in: Page, live: Live, pytestconfig: pytest.Config
) -> None:
    """#392: a sentence step touches the old and the new sentence only, whatever the book's
    length (no timing: the count of changed elements)."""
    page = signed_in
    document = make_audiobook(page, live)
    stored = live.state.store.get(document)
    assert stored is not None
    work = stored.folder
    record = json.loads((work / "audio.json").read_text(encoding="utf-8"))
    # one M4B, as the download builds it (#725): the web job writes none
    folder, m4b = built_m4b(live, document)
    record["files"]["m4b"] = m4b
    book, readalong = long_book(m4b=m4b)
    (work / "document.json").write_text(json.dumps(to_data(book)), encoding="utf-8")
    (folder / record["files"]["readalong"]).write_text(to_json(readalong), encoding="utf-8")
    record["files"]["mp3"] = []
    record["duration"] = readalong.duration
    record["chunks"] = {**record["chunks"], "total": len(readalong.chunks), "skipped": 0}
    (work / "audio.json").write_text(json.dumps(record), encoding="utf-8")
    trace_without_dom_snapshots(page, pytestconfig)
    page.goto(f"{live.url}/documents/{document}/listen", timeout=120_000)
    expect(page.locator("#text .s")).to_have_count(len(readalong.chunks), timeout=60_000)
    page.wait_for_function("() => document.getElementById('audio').readyState >= 1")
    page.wait_for_function("() => document.querySelector('#text .s.now') !== null")
    start = int(highlighted(page).removeprefix("s"))
    page.locator("#text").evaluate(
        """text => {
            window.changed = [];
            new MutationObserver((all) => window.changed.push(new Set(all.map(m => m.target)).size))
                .observe(text, {attributes: true, childList: true, subtree: true});
        }"""
    )
    following = page.get_by_role("button", name="Next sentence")
    for _ in range(3):
        following.click()
        page.wait_for_function("() => window.changed.length > 0")
        page.wait_for_timeout(100)
        changed = page.evaluate(
            "() => { const c = window.changed; window.changed = []; return c; }"
        )
        assert sum(changed) <= 2, changed
    assert highlighted(page) == f"s{start + 3}"
