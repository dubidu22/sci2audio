"""The figure, table or formula itself in the player (#293, D-771): its crop shows inside its
notice box with its alt text; the text view stays the one view the keys use (no new Tab
stop, a click plays from the notice); an image that can't be shown leaves only the notice;
axe passes in light, dark and German.

The figure shows in the text while the figures pane is minimised: while the pane is
visible, it leaves the text for the pane (#2300, spec #2294 decision 7), so each check here
minimises the pane first. Items skipped silently are checked in both states (#2328)."""

from __future__ import annotations

import re
import struct
from pathlib import Path
from typing import Any

import pytest
from epub_maker import Item, make_epub
from pdf_maker import Rect, Text, make_pdf
from playwright.sync_api import Page, Route, expect
from silent_books import make_silent
from test_player import highlighted, listen_to, paused

from conftest import Live, at_rest, check_axe, tab_key
from sci2audio.extraction.cover import png
from sci2audio.textprep import Category

FIGURE = "#text .notice img.figure"


def figure_pdf() -> bytes:
    return make_pdf(
        [
            Text("Introduction", 72, 80, size=14),
            Text("Things happen and the chart below shows them.", 72, 100, size=11),
            Rect(100, 150, 400, 350),
            Text("Figure 1: A chart of things.", 100, 370, size=9),
            Text("More text follows the figure here.", 72, 420, size=11),
        ]
    )


def late_figure_pdf() -> bytes:
    """Six pages of text, then the figure on page 7: far below the first screen."""
    words = "Sentence {n} of page {p} says a little more about things."
    text = [
        [Text(words.format(n=n, p=p), 72, 80 + 30 * n, size=11) for n in range(1, 20)]
        for p in range(1, 7)
    ]
    figure = [
        Text("The last page shows a chart.", 72, 80, size=11),
        Rect(100, 150, 400, 350),
        Text("Figure 1: A late chart.", 100, 370, size=9),
    ]
    return make_pdf(*text, figure)


def minimise_pane(page: Page) -> None:
    """Folds the figures pane to its bar, where it stands beside the text or not, so the
    figure shows in its notice box (spec #2294 decision 7)."""
    expect(page.locator("#figures .area-minimise")).to_be_enabled()
    page.evaluate(
        """() => { const pane = document.getElementById('figures');
            if (!pane.classList.contains('minimised'))
                pane.querySelector('.area-minimise').click(); }"""
    )
    expect(page.locator("#figures")).to_have_class(re.compile(r"\bminimised\b"))


def open_figure(page: Page, live: Live, tmp_path: Path) -> None:
    listen_to(page, live, tmp_path / "chart.pdf", figure_pdf())
    at_rest(page)
    minimise_pane(page)


def tab_stops(page: Page, count: int = 60) -> list[str]:
    """What focus visits on `count` presses of Tab: tag names."""
    found = []
    for _ in range(count):
        page.keyboard.press(tab_key(page))
        found.append(page.evaluate("() => document.activeElement?.tagName ?? ''"))
    return found


def test_the_figure_shows_in_its_notice_box(signed_in: Page, live: Live, tmp_path: Path) -> None:
    page = signed_in
    open_figure(page, live, tmp_path)
    figure = page.locator(FIGURE)
    expect(figure).to_have_count(1)
    expect(figure).to_have_attribute("alt", "Figure 1: A chart of things.")
    figure.scroll_into_view_if_needed()
    page.wait_for_function(
        "(s) => { const i = document.querySelector(s); return i.complete && i.naturalWidth > 0; }",
        arg=FIGURE,
    )
    natural = page.evaluate(
        "(s) => { const i = document.querySelector(s); return [i.naturalWidth, i.naturalHeight]; }",
        FIGURE,
    )
    assert natural == [924, 624]
    # inside the notice box, after its words, before the text found in the file
    order = page.evaluate(
        """() => [...document.querySelector('#text .notice').children]
            .map((e) => e.tagName.toLowerCase())"""
    )
    assert order.index("p") < order.index("img")
    shown = figure.bounding_box()
    box = page.locator("#text .notice").bounding_box()
    assert shown is not None
    assert box is not None
    assert shown["width"] <= box["width"]  # never wider than its notice box
    assert not live.outside


def test_the_figure_adds_no_tab_stop_and_a_click_plays_from_its_notice(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_figure(page, live, tmp_path)
    figure = page.locator(FIGURE)
    assert figure.get_attribute("tabindex") is None
    assert page.evaluate("(s) => document.querySelector(s).tabIndex", FIGURE) == -1
    assert "IMG" not in tab_stops(page)  # the keys never stop on it
    figure.scroll_into_view_if_needed()
    figure.click()
    notice = page.locator("#text .notice")
    expect(notice).to_have_attribute("aria-current", "true")  # read from the notice on
    expect(page.locator("#text .s.now")).to_have_attribute("id", str(notice.get_attribute("id")))
    assert not page.evaluate("() => document.getElementById('audio').paused")


def test_an_image_that_cannot_be_shown_leaves_only_the_notice(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_figure(page, live, tmp_path)

    def gone(route: Route) -> None:
        route.fulfill(status=404, body="")

    page.route("**/figures/**", gone)
    page.reload()
    at_rest(page)
    minimise_pane(page)
    page.locator("#text .notice").scroll_into_view_if_needed()
    expect(page.locator(FIGURE)).to_be_hidden()
    expect(page.locator("#text .notice > p")).to_contain_text("Figure 1")


def test_the_page_with_a_figure_passes_axe_in_light_dark_and_german(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_figure(page, live, tmp_path)
    page.locator(FIGURE).scroll_into_view_if_needed()
    check_axe(page, "listen with a figure")
    page.set_extra_http_headers({"Accept-Language": "de"})
    page.reload()
    at_rest(page)
    minimise_pane(page)
    expect(page.locator(FIGURE)).to_have_attribute("alt", "Figure 1: A chart of things.")
    check_axe(page, "listen with a figure, German")
    page.set_extra_http_headers({})


def test_a_figure_below_the_first_screen_loads_when_scrolled_to(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#582: a lazy image that has not started is not hidden as failed at
    start (it would then never load), and it loads once scrolled to."""
    page = signed_in
    listen_to(page, live, tmp_path / "late.pdf", late_figure_pdf())
    at_rest(page)
    minimise_pane(page)
    figure = page.locator(FIGURE)
    expect(figure).to_have_count(1)
    below = page.evaluate(
        "(s) => document.querySelector(s).getBoundingClientRect().top > window.innerHeight",
        FIGURE,
    )
    assert below
    state = page.evaluate(
        "(s) => { const i = document.querySelector(s); return [i.hidden, i.naturalWidth]; }",
        FIGURE,
    )
    assert state == [False, 0]
    figure.scroll_into_view_if_needed()
    page.wait_for_function(
        "(s) => { const i = document.querySelector(s); return i.complete && i.naturalWidth > 0; }",
        arg=FIGURE,
    )
    expect(figure).to_be_visible()


def test_an_image_that_failed_before_the_script_ran_is_hidden_too(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """player.js hides a figure whose load failed before it was wired, not
    only one whose error event comes after."""
    page = signed_in
    open_figure(page, live, tmp_path)
    held: list[Route] = []

    def gone(route: Route) -> None:
        route.fulfill(status=404, body="")

    page.route("**/static/player.js", lambda route: held.append(route))
    page.route("**/figures/**", gone)
    # under 1024 px the pane stands nowhere, so the page draws the figure in the text, where
    # it loads before any script could fold the pane (#2302)
    page.set_viewport_size({"width": 900, "height": 720})
    page.reload(wait_until="commit")
    page.wait_for_function("(s) => document.querySelector(s) !== null", arg=FIGURE)
    page.wait_for_function(
        """(s) => { const i = document.querySelector(s);
            return i.complete && i.naturalWidth === 0; }""",
        arg=FIGURE,
    )
    assert page.evaluate("(s) => document.querySelector(s).hidden", FIGURE) is False
    assert held, "player.js was not requested"
    held[0].continue_()
    at_rest(page)
    minimise_pane(page)
    expect(page.locator(FIGURE)).to_be_hidden()
    expect(page.locator("#text .notice > p")).to_contain_text("Figure 1")
    page.unroute("**/static/player.js")
    page.unroute("**/figures/**")


def lzw_gif(width: int, height: int, pixels: list[int]) -> bytes:
    """A two-colour GIF the browser decodes: a clear code before each pixel keeps every LZW
    code three bits wide, so no encoder is needed."""
    codes = [code for pixel in pixels for code in (4, pixel)] + [5]
    bits = sum(code << (3 * n) for n, code in enumerate(codes))
    lzw = bits.to_bytes((3 * len(codes) + 7) // 8, "little")
    screen = struct.pack("<HHBBB", width, height, 0x80, 0, 0) + b"\x00\x00\x00\xff\xff\xff"
    frame = b"\x2c" + struct.pack("<HHHHB", 0, 0, width, height, 0)
    return b"GIF89a" + screen + frame + b"\x02" + bytes([len(lzw)]) + lzw + b"\x00\x3b"


# a 3 x 2 lossless WebP made here with cwebp from a PNG of six coloured pixels
WEBP = bytes.fromhex(
    "5249464638000000574542505650384c2b0000002f024000002f20102048576e43405074dd7202018274"
    "e5e63f406c726c152848db80c5dd53b288fec7d50100"
)


def gif_and_webp_epub() -> bytes:
    """Two figures whose pictures the manifest calls PNGs: a GIF of 3 x 2 and a WebP of 3 x 2."""
    body = (
        "<h1>One</h1><p>Text before the pictures.</p>"
        '<figure><img src="images/a.png" alt="A chequered square"/>'
        "<figcaption>Figure 1: A GIF.</figcaption></figure>"
        "<p>Text between the pictures.</p>"
        '<figure><img src="images/b.png" alt="Six coloured dots"/>'
        "<figcaption>Figure 2: A WebP.</figcaption></figure><p>End.</p>"
    )
    items = [
        Item("a", "images/a.png", "image/png", content=lzw_gif(3, 2, [0, 1] * 3), in_spine=False),
        Item("b", "images/b.png", "image/png", content=WEBP, in_spine=False),
    ]
    return make_epub(
        body, items=items, metadata="<dc:title>T</dc:title><dc:language>en</dc:language>"
    )


def test_a_gif_and_a_webp_picture_of_an_epub_show_in_their_notice_boxes(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#581: the browser gets each with the type its bytes have."""
    page = signed_in
    listen_to(page, live, tmp_path / "pictures.epub", gif_and_webp_epub())
    at_rest(page)
    minimise_pane(page)
    figures = page.locator(FIGURE)
    expect(figures).to_have_count(2)
    shown = []
    for n in range(2):
        figures.nth(n).scroll_into_view_if_needed()
        shown.append(
            figures.nth(n).evaluate(
                """async (i) => {
                    if (!i.complete) await new Promise((r) => i.addEventListener('load', r));
                    return [i.alt, i.naturalWidth, i.naturalHeight];
                }"""
            )
        )
    assert shown == [["A chequered square", 3, 2], ["Six coloured dots", 3, 2]]
    assert not live.outside


def test_an_uploaded_markdown_files_data_picture_shows_in_its_notice_box(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#1121: a picture the Markdown file holds as a `data:` address is kept with the
    project and shown from the server; the page asks for nothing else and passes axe."""
    import base64

    from sci2audio.extraction.cover import png

    picture = base64.b64encode(png(40, 20, b"\x20\x60\xa0" * 800, 120)).decode()
    text = (
        "# Paper\n\nThings happen and the chart below shows them.\n\n"
        f"![A chart of things](data:image/png;base64,{picture})\n\n"
        "More text follows the chart here.\n"
    )
    page = signed_in
    listen_to(page, live, tmp_path / "paper.md", text.encode())
    at_rest(page)
    minimise_pane(page)
    figure = page.locator(FIGURE)
    expect(figure).to_have_count(1)
    figure.scroll_into_view_if_needed()
    shown = figure.evaluate(
        """async (i) => {
            if (!i.complete) await new Promise((r) => i.addEventListener('load', r));
            return [i.alt, i.naturalWidth, i.naturalHeight, i.src.startsWith('data:')];
        }"""
    )
    assert shown == ["A chart of things", 40, 20, False]
    check_axe(page, "listen page of a Markdown file with a data: picture")
    assert not live.outside


# ---- items skipped silently (#2328, spec #2294 decisions 7 and 17) ---------------------------


def silent_epub() -> bytes:
    """A picture with a caption, a table and a code block, a sentence after each, and the
    code block last in its chapter."""
    body = (
        "<h1>One</h1><p>Text before the picture.</p>"
        '<figure><img src="images/a.png" alt="A blue field"/>'
        "<figcaption>Figure 1: A picture.</figcaption></figure>"
        "<table><tr><td>a</td><td>b</td></tr></table>"
        "<p>Text after the table.</p><pre><code>print(1)\nprint(2)</code></pre>"
        "<h1>The second chapter, long enough to be seen</h1><p>The end.</p>"
    )
    picture = png(240, 120, b"\x20\x60\xa0" * 28800, 720)
    items = [Item("a", "images/a.png", "image/png", content=picture, in_spine=False)]
    return make_epub(
        body, items=items, metadata="<dc:title>T</dc:title><dc:language>en</dc:language>"
    )


def open_silent(
    page: Page, live: Live, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> list[int]:
    """Opens the audiobook of `silent_epub` made with every kind skipped silently, with the
    figures pane beside the text, and gives the blocks of its three items."""
    make_silent(monkeypatch, Category.FORMULAS, Category.TABLES_AND_FIGURES, Category.CODE)
    page.set_viewport_size({"width": 1280, "height": 900})
    listen_to(page, live, tmp_path / "silent.epub", silent_epub())
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    blocks = [block for _, _, block, _ in player_data(page)["shows"]]
    assert len(blocks) == 3
    return blocks


def player_data(page: Page) -> dict[str, Any]:
    found: dict[str, Any] = page.evaluate(
        "() => JSON.parse(document.getElementById('player-data').textContent)"
    )
    return found


def silent_box(page: Page, block: int) -> Any:
    return page.locator(f"#text .notice.silent[data-block='{block}']")


def fold_pane(page: Page, folded: bool) -> None:
    page.evaluate(
        """(folded) => {
            const pane = document.getElementById('figures');
            if (pane.classList.contains('minimised') !== folded)
                pane.querySelector(folded ? '.area-minimise' : '.area-restore').click();
        }""",
        folded,
    )


def drawn_in(box: Any) -> list[str]:
    """What the box draws, by tag, in order."""
    found: list[str] = box.evaluate(
        """(box) => [...box.children].filter((e) => e.getClientRects().length > 0)
            .map((e) => e.matches('.printed') ? 'printed' : e.tagName.toLowerCase())"""
    )
    return found


NAMES = ("Figure 1", "Table", "Code block")
HELD = ("img", "printed", "pre")


def test_a_silent_item_is_one_line_beside_the_pane_and_stands_whole_without_it(
    signed_in: Page, live: Live, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """While the pane is visible its place in the text holds its name and the Shown beside
    button on one line; minimised, or where the pane does not stand beside the text, its
    picture, printed text or code and its name. No notice was spoken, so none is shown."""
    page = signed_in
    blocks = open_silent(page, live, tmp_path, monkeypatch)
    expect(page.locator("#text")).not_to_contain_text("Spoken notice")
    expect(page.locator("#text")).not_to_contain_text("skipped")
    expect(page.locator("#text .unread-tag")).to_have_count(0)
    for block, name in zip(blocks, NAMES, strict=True):
        box = silent_box(page, block)
        assert drawn_in(box) == ["p", "button"]
        expect(box.locator("> p").first).to_have_text(name)
        button = box.get_by_role("button", name=f"Shown beside {name}", exact=True)
        expect(button).to_be_enabled()
        words, shown = box.locator("> p").first.bounding_box(), button.bounding_box()
        assert words["x"] + words["width"] <= shown["x"] + 1  # side by side, on one line
        assert abs((words["y"] + words["height"] / 2) - (shown["y"] + shown["height"] / 2)) < 12
    fold_pane(page, True)
    for block, name, held in zip(blocks, NAMES, HELD, strict=True):
        box = silent_box(page, block)
        assert drawn_in(box) == ["p", held]
        expect(box.locator("> p").first).to_have_text(name)
    figure = silent_box(page, blocks[0]).locator("img.figure")
    figure.scroll_into_view_if_needed()
    page.wait_for_function(
        "() => document.querySelector('#text .silent img.figure').naturalWidth === 240"
    )
    expect(silent_box(page, blocks[1]).locator(".printed")).to_have_text("a b")
    expect(silent_box(page, blocks[2]).locator("pre")).to_have_text("print(1)\nprint(2)")
    fold_pane(page, False)
    assert drawn_in(silent_box(page, blocks[0])) == ["p", "button"]
    # under 1024 px the pane stands nowhere beside the text
    page.set_viewport_size({"width": 900, "height": 900})
    page.wait_for_function(
        "() => document.querySelector('#text .silent img.figure').getClientRects().length > 0"
    )
    assert drawn_in(silent_box(page, blocks[1])) == ["p", "printed"]
    assert not live.outside


def test_a_silent_item_is_no_sentence_and_a_click_on_it_plays_from_the_next_one(
    signed_in: Page, live: Live, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The highlight goes from the sentence before it to the one after it; its button brings
    the item to the front of the pane and plays nothing."""
    page = signed_in
    figure, table, code = open_silent(page, live, tmp_path, monkeypatch)
    data = player_data(page)
    events = {block: (at, chunk) for at, chunk, block, _ in data["shows"]}
    elements = [chunk[3] for chunk in data["chunks"]]
    sentences = "#text .silent.s, #text .silent[data-chunk], #text .silent[id]"
    expect(page.locator(sentences)).to_have_count(0)

    def to_front(block: int) -> None:
        silent_box(page, block).locator(".shown-beside").click()
        first = page.locator("#figures-list > li").first
        expect(first).to_have_attribute("data-block", str(block))
        expect(first).to_be_visible()

    before = highlighted(page)
    to_front(table)  # not reached yet
    to_front(figure)
    assert paused(page)
    assert highlighted(page) == before
    # next sentence by next sentence, the highlight never stops on a silent item
    seen = []
    for _ in elements:
        page.locator("#next-sentence").click()
        seen.append(highlighted(page))
    assert seen[-1] == elements[-1]
    assert all(page.locator(f"#{each}").evaluate("(e) => !e.closest('.silent')") for each in seen)

    def plays(block: int, chunk: int) -> None:
        silent_box(page, block).locator("> p").first.click()
        page.wait_for_function("() => !document.getElementById('audio').paused")
        expect(page.locator(f"#{elements[chunk]}")).to_have_attribute("aria-current", "true")
        page.get_by_role("button", name="Pause").click()

    caption = next(n for n, each in enumerate(elements) if "Figure 1: A picture." in
                   page.locator(f"#{each}").inner_text())  # fmt: skip
    assert events[figure][1] == caption
    plays(figure, caption)
    plays(table, caption + 1)
    # the last block of its chapter: the next sentence is the next chapter's first
    plays(code, data["chapters"][1]["first"])
    fold_pane(page, True)
    plays(table, caption + 1)
    silent_box(page, figure).locator("img.figure").click()
    page.wait_for_function("() => !document.getElementById('audio').paused")
    expect(page.locator(f"#{elements[caption]}")).to_have_attribute("aria-current", "true")
    assert not live.outside


def test_the_page_with_silent_items_passes_axe_in_light_dark_and_german(
    signed_in: Page, live: Live, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """At 1024, 1280 and 1440 px, the pane visible and minimised, the Changes tab open."""
    page = signed_in
    blocks = open_silent(page, live, tmp_path, monkeypatch)
    # a choice made once: without one a width under 1100 px folds the pane by itself, and that
    # can come after `fold_pane` has looked (#2416)
    fold_pane(page, True)
    for language, state in (("en", "Skipped silently"), ("de", "Still übersprungen")):
        if language == "de":
            page.set_extra_http_headers({"Accept-Language": "de"})
            page.reload()
            at_rest(page)
            expect(page.locator("#timeline")).to_be_enabled()
            expect(silent_box(page, blocks[1]).locator("> p").first).to_have_text("Tabelle")
        for width in (1024, 1280, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            for folded in (False, True):
                fold_pane(page, folded)
                assert (drawn_in(silent_box(page, blocks[0])) == ["p", "img"]) is folded
                said = "minimised" if folded else "visible"
                check_axe(page, f"listen, silent items, pane {said}, {language}, {width} px")
        page.locator("#panel-toggle").click()
        page.locator("#tab-changes").click()
        expect(page.locator("#panel-changes .chg.silent")).to_have_count(3)
        expect(page.locator("#panel-changes .chg.silent .chg-state").first).to_have_text(state)
        expect(page.locator("#panel-changes .chg.silent .chg-count")).to_have_count(0)
        check_axe(page, f"listen, a kind skipped silently in the Changes tab, {language}")
        page.locator("#panel-close").click()  # it lies over its own toggle at this width
        fold_pane(page, False)
    page.set_extra_http_headers({})
