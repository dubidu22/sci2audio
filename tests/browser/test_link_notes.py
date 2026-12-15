"""Notes the strip once missed (#2459, spec #2294 decisions 13 to 16).

A note that holds only a link is removed whole by the links step: no chunk reads it, and it
shows in the strip with the sentence holding its mark, "Not read", as a note left out on the
Prepare page does, its mark a number. The printed mark an item starts with stands raised and
apart from the first word. A defined term in the strip explains itself as in the text, in a
box above it that neither the strip nor the dock covers.
"""

from __future__ import annotations

import re
from pathlib import Path

import pdf_maker
from pdf_maker import Rect, Text, make_pdf
from playwright.sync_api import Page, expect
from test_figures_pane import move_to
from test_footnote_strip import (
    LONG,
    READING,
    box,
    chunks_of,
    notes_of,
    numbers_of,
    open_notes,
    wait_shown,
)

from conftest import Live, check_axe

FIRST = "It works on every page we tried."


def link_note() -> bytes:
    """A note at the foot of the page that holds only a link, its printed "1" glued to it;
    its mark is a superscript after the first sentence."""
    end = 72 + pdf_maker.width(FIRST)
    after = end + 0.6 + pdf_maker.width("1", size=7)
    return make_pdf(
        [
            Text("Introduction", 72, 80, size=14),
            Text(FIRST, 72, 100),
            Text("1", end + 0.3, 96, size=7),
            Text(" It holds for the rest.", after, 100),
            *[
                Text(f"Then the text goes on, line {k}, in the body size.", 72, 114 + 14 * k)
                for k in range(25)
            ],
            Rect(72, 700, 140, 700.5),
            Text("1", 72, 712, size=6),
            Text("https://example.org/data", 72 + pdf_maker.width("1", size=6), 714, size=8),
        ]
    )


def test_a_note_holding_only_a_link_shows_not_read_with_its_mark_s_sentence(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_notes(page, live, tmp_path, "link.pdf", link_note())
    (only,) = notes_of(page)
    assert (only["left_out"], only["hint"], only["first"]) == (True, None, None)
    block = only["block"]
    assert numbers_of(page) == [block]  # its mark is a number
    sentence = page.locator("#text .s", has_text=FIRST)
    chunk = int(sentence.get_attribute("data-chunk") or -1)
    assert only["show"][1] == chunk
    chunks = chunks_of(page)
    move_to(page, chunks[chunk][0] + 0.001)
    wait_shown(page, [block])
    item = page.locator("#footnotes-list > li")
    expect(item).to_have_text("Not read: 1https://example.org/data")
    expect(item.locator(".unread-tag")).to_be_visible()
    assert page.evaluate(READING) == []
    expect(page.locator(f"#text .block.footnote[data-block='{block}']")).to_be_hidden()
    # a click on its number shows it, after the voice moved on past it
    move_to(page, 0)
    page.locator(f"#text .note-mark[data-note='{block}']").click()
    wait_shown(page, [block])

    # the printed mark stands raised and apart from the link, by style alone
    mark = item.locator(".strip-mark")
    expect(mark).to_have_text("1")
    look = mark.evaluate(
        """(mark) => {
            const style = getComputedStyle(mark);
            return [style.verticalAlign, parseFloat(style.marginRight)];
        }"""
    )
    assert look[0] == "super"
    assert look[1] > 0
    raised, word = box(page, "#footnotes-list .strip-mark"), item.locator("p").bounding_box()
    assert word is not None
    assert raised["y"] < word["y"] + word["height"] / 2
    check_axe(page, "listen with a note holding only a link in the strip")
    assert not live.outside


TERMS = (
    b"# Paper\n\nWe train a Multi-Layer Perceptron (MLP) here. The MLP works.[^a] It holds.\n\n"
    + LONG
    + b"[^a]: The MLP is small. With two sentences, see MLP.\n"
)


def test_a_term_in_the_strip_explains_itself_above_it(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_notes(page, live, tmp_path, "terms.md", TERMS)
    (note,) = notes_of(page)
    move_to(page, note["show"][0] + 0.001)
    wait_shown(page, [note["block"]])
    tip = page.locator("#term-tip")
    terms = page.locator("#footnotes-list .term")
    expect(terms).to_have_count(2)
    for n in range(2):
        terms.nth(n).hover()
        expect(tip).to_be_visible()
        expect(tip).to_have_text(re.compile(r"MLP\s*Multi-Layer Perceptron\s*Defined on page 1"))
        shown, term, dock = box(page, "#term-tip"), terms.nth(n).bounding_box(), box(page, "#dock")
        assert term is not None
        assert shown["y"] >= 0
        assert shown["y"] + shown["height"] <= term["y"], (shown, term)
        assert shown["y"] + shown["height"] <= dock["y"]
        # nothing covers it: the box is what stands at its middle
        assert page.evaluate(
            """([x, y]) => !!document.elementFromPoint(x, y)?.closest('#term-tip')""",
            [shown["x"] + shown["width"] / 2, shown["y"] + shown["height"] / 2],
        )
        page.mouse.move(0, 0)
        expect(tip).to_be_hidden()
    terms.first.click()  # a tap shows it too
    expect(tip).to_be_visible()
    check_axe(page, "listen with a term's explanation over the strip")
    assert not live.outside
