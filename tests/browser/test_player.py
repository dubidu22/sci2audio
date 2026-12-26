"""The read-along player in Chromium (#78, OU-02; D-294 to D-303): the highlight follows
the voice, a click jumps, the buttons move by sentence and chapter, the page scrolls with
the reading until the person scrolls away, the keyboard reaches everything, nothing is
announced while it plays, and axe finds nothing in light or dark.

The fake voice speaks 0.1 s per character here, so the sentences last long enough to be
seen; ffmpeg encodes the MP3s for real.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Any

import pdf_maker
import pytest
from epub_maker import make_epub
from pdf_maker import Rect, Text, make_pdf
from playwright.sync_api import Page, Route, expect
from test_epub_page_markers_golden import BACK, CHAPTER, FRONT
from test_flow import open_paper

from conftest import Live, at_rest, check_axe, open_side_panel, settled, tab_key
from sci2audio.app import JobSettings, build_book, save_settings
from sci2audio.output import BookKind
from sci2audio.web.audiobook import audiobook_of
from sci2audio.web.i18n import SCROLL_COOKIE

PER_CHARACTER = 2400  # samples at 24 kHz: 0.1 s per character


def make_audiobook(page: Page, live: Live) -> str:
    """Open the paper, make its audiobook and open the player; returns the document id."""
    live.install_voice()
    live.voice.samples_per_character = PER_CHARACTER
    document = open_paper(page, live)
    page.get_by_role("button", name="Make the audiobook").click()
    page.wait_for_url(re.compile(r"/jobs/[0-9a-f]{16}-audio-\d+"))
    expect(page.locator("#result")).to_have_text("Your audiobook is ready", timeout=60_000)
    # the job page reloads itself when the job ends; a click while the reloaded page's
    # fonts still arrived followed no link (Firefox, nightly-green PR 3 isolation)
    at_rest(page)
    page.get_by_role("link", name="Listen with the text").click()
    page.wait_for_url(f"{live.url}/documents/{document}/listen")
    expect(page.get_by_role("heading", level=1)).to_have_text("paper")  # the title (#391)
    expect(page.get_by_role("link", name="Listen")).to_have_attribute("aria-current", "page")
    return document


def built_m4b(live: Live, document: str) -> tuple[Path, str]:
    """Build the made audiobook's M4B, as the download does (#725): the web job writes none.
    Returns the project's audiobook folder and the M4B's name."""
    work = live.state.store.get(document).folder
    folder = audiobook_of(work, document, []).recorded_folder
    assert folder is not None
    return folder, build_book(work, folder, BookKind.M4B).path.name


def listen_to(page: Page, live: Live, path: Path, pdf: bytes) -> None:
    """Open this PDF, make its audiobook and open the player. The start waits until the
    page no longer follows the analysis: a page drawn while the analysis job ends shows
    the Make button and still reloads itself, which cancels the start's move to the job
    page (#289, as `open_paper` does for #138)."""
    live.install_voice()
    live.voice.samples_per_character = PER_CHARACTER
    path.write_bytes(pdf)
    page.set_input_files("#file", files=[path])
    page.get_by_role("button", name="Open and analyse").click()
    page.wait_for_url(re.compile(r"/documents/[0-9a-f]{16}"))
    expect(page.locator("#summary")).to_be_visible()
    settled(page)
    # a click while the page's fonts still arrived did nothing (WebKit, #699), as in
    # `make_audiobook`
    at_rest(page)
    page.get_by_role("button", name="Make the audiobook").click()
    page.wait_for_url(re.compile(r"/jobs/[0-9a-f]{16}-audio-\d+"))
    expect(page.locator("#result")).to_have_text("Your audiobook is ready", timeout=60_000)
    at_rest(page)  # the job page reloads itself when the job ends
    page.get_by_role("link", name="Listen with the text").click()
    page.wait_for_url(re.compile(r"/listen$"))


def highlighted(page: Page) -> str:
    return str(page.evaluate("() => document.querySelector('[aria-current=true]')?.id ?? ''"))


def chunk_id(page: Page, words: str) -> str:
    return str(page.locator(".s", has_text=words).first.get_attribute("id"))


def choose_speed(page: Page, preset: str) -> None:
    """Chooses one of the player's usual speeds (#651), named as its button shows it (1.5
    and a times sign): the dock's speed button opens them; Esc closes them again."""
    page.locator("#speed").click()
    page.locator("#speed-panel").get_by_role("button", name=preset, exact=True).click()
    page.keyboard.press("Escape")
    expect(page.locator("#speed-panel")).to_be_hidden()


def paused(page: Page) -> bool:
    return bool(page.evaluate("() => document.getElementById('audio').paused"))


def wait_for_seek(page: Page, time: float | None = None) -> None:
    """Wait until the file is loaded and no seek runs, and, given `time`, until the audio
    stands there. The page marks a sentence before its seek, which waits for the file's
    `loadedmetadata` after a reload, so the mark says nothing about `currentTime`."""
    page.wait_for_function(
        """(time) => {
            const audio = document.getElementById('audio');
            return audio.readyState >= 1 && !audio.seeking
                && (time === null || Math.abs(audio.currentTime - time) < 0.05);
        }""",
        arg=time,
    )


def watch_status(page: Page) -> None:
    page.locator("#message").evaluate(
        """region => {
            window.said = [];
            new MutationObserver(() => window.said.push(region.textContent))
                .observe(region, {childList: true, characterData: true, subtree: true});
        }"""
    )


def test_matching_book_and_chapter_titles_appear_once(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    listen_to(
        page,
        live,
        tmp_path / "Matching.md",
        b"---\ntitle: Matching\n---\n\n# Matching\n\nOne sentence.\n\n# Next\n\nTwo more.",
    )
    expect(page.locator(".nowplaying b")).to_have_text("Matching")
    expect(page.locator("#now")).to_have_text("Chapter 1 of 2")
    expect(page.locator("#focus-chapter")).to_have_text("Chapter 1 of 2")
    open_side_panel(page)
    page.locator(".chapter-button").nth(1).click()
    expect(page.locator("#now")).to_have_text("Chapter 2 of 2: Next")
    expect(page.locator("#focus-chapter")).to_have_text("Next")


def test_the_highlight_follows_the_voice_into_the_next_chapter(signed_in: Page, live: Live) -> None:
    page = signed_in
    make_audiobook(page, live)
    expect(page.locator("#text")).to_contain_text(
        "Things happen (Smith, 2020) (not read) and more."
    )  # #444
    expect(page.locator("#text")).not_to_contain_text("A book about things")  # not chosen
    # the Chapters panel plays the chosen chapters; every other chapter of the book is listed
    # as not generated, with Generate (#726 asks for every chapter with its state, which
    # replaces #472's list of the chosen ones only); the panel is closed until P or its
    # button (#2302)
    open_side_panel(page)
    expect(page.locator(".outline li .ot")).to_have_text(["Introduction", "Methods", "References"])
    expect(page.locator(".outline .chapter-button .ot")).to_have_text(["Introduction", "Methods"])
    later = page.locator(".outline .chapter-later")
    expect(later).to_have_count(1)
    expect(later.locator(".ot")).to_have_text("References")
    expect(later.locator(".chapter-state")).to_have_text("not generated")
    expect(later.get_by_role("button", name="Generate: References")).to_be_visible()
    expect(page.locator("#panel-outline")).not_to_contain_text("Not in this audiobook")
    expect(page.get_by_text(re.compile("read by a synthetic voice"))).to_be_visible()
    expect(page.locator(".page-mark").first).to_have_text("Page 1")
    check_axe(page, "player, ready")

    watch_status(page)
    first = chunk_id(page, "Introduction")
    second = chunk_id(page, "Things happen")
    later = chunk_id(page, "We measured it twice.")
    page.get_by_role("button", name="Play").click()
    expect(page.get_by_role("button", name="Pause")).to_be_visible()
    page.wait_for_function(f"() => document.getElementById('{first}').classList.contains('now')")
    check_axe(page, "player, playing")
    page.wait_for_function(
        f"() => document.getElementById('{second}').getAttribute('aria-current') === 'true'"
    )
    assert not page.locator(f"#{first}").evaluate("e => e.classList.contains('now')")
    # chapter 1 ends: chapter 2's file follows by itself, and its sentence lights up
    page.wait_for_function(
        f"() => document.getElementById('{later}').classList.contains('now')", timeout=30_000
    )
    src = page.evaluate("() => document.getElementById('audio').getAttribute('src')")
    assert src.endswith("02%20Methods.mp3"), src
    expect(page.locator("#now")).to_have_text("Chapter 2 of 2: Methods")
    # the reading itself was never announced (D-300)
    assert page.evaluate("() => window.said") == []


def test_a_click_on_a_sentence_plays_from_it(signed_in: Page, live: Live) -> None:
    page = signed_in
    make_audiobook(page, live)
    target = chunk_id(page, "We measured it twice.")
    page.locator(f"#{target}").click()
    page.wait_for_function("() => !document.getElementById('audio').paused")
    assert highlighted(page) == target
    data = page.evaluate("() => JSON.parse(document.getElementById('player-data').textContent)")
    index = int(target.removeprefix("s"))
    start, _end, chapter, _ = data["chunks"][index]
    offset = data["chapters"][chapter]["offset"]
    state = page.evaluate(
        "() => ({src: document.getElementById('audio').getAttribute('src'),"
        " time: document.getElementById('audio').currentTime})"
    )
    name = data["chapters"][chapter]["file"]
    expected = page.evaluate("name => encodeURIComponent(name)", name)
    assert state["src"] == f"/api/v1/documents/{data['document']}/audiobook/{expected}"
    assert start - offset - 0.05 <= state["time"] <= start - offset + 1.5


def test_the_buttons_move_by_sentence_and_the_chapter_list_by_chapter(
    signed_in: Page, live: Live
) -> None:
    """The dock's previous and next move by sentence (#393, D-704 point 6); the panel's list
    of chapters moves by chapter, and says which chapter is being read."""
    page = signed_in
    make_audiobook(page, live)
    watch_status(page)
    open_side_panel(page)  # closed until P or its button (#2302)
    chapters = page.get_by_role("navigation", name="Chapters").get_by_role("button")
    expect(chapters.first).to_have_attribute("aria-current", "true")
    page.get_by_role("button", name="Next sentence").click()
    assert highlighted(page) == chunk_id(page, "Introduction")
    page.get_by_role("button", name="Next sentence").click()
    assert highlighted(page) == chunk_id(page, "Things happen")
    assert paused(page)  # moving while paused does not start the voice
    page.get_by_role("button", name="Previous sentence").click()
    assert highlighted(page) == chunk_id(page, "Introduction")
    open_side_panel(page)  # over the pane, it closed when the dock took the focus
    chapters.filter(has_text="Methods").click()
    page.wait_for_function("() => !document.getElementById('audio').paused")
    assert highlighted(page) == chunk_id(page, "Methods")
    expect(page.locator("#message")).to_have_text("Chapter 2 of 2: Methods")
    expect(page.locator("#now")).to_have_text("Chapter 2 of 2: Methods")
    expect(chapters.nth(1)).to_have_attribute("aria-current", "true")
    expect(chapters.first).not_to_have_attribute("aria-current", "true")
    assert page.evaluate("() => window.said")[-1] == "Chapter 2 of 2: Methods"


def test_scrolling_away_stops_following_until_asked(signed_in: Page, live: Live) -> None:
    page = signed_in
    make_audiobook(page, live)
    back = page.get_by_role("button", name="Back to the reading")
    expect(back).to_be_hidden()
    page.mouse.move(200, 400)
    page.mouse.wheel(0, 300)
    expect(back).to_be_visible()
    back.click()
    expect(back).to_be_hidden()
    expect(page.get_by_role("button", name="Play")).to_be_focused()
    # switched off in Settings (#2624): nothing to come back to
    page.context.add_cookies([{"name": SCROLL_COOKIE, "value": "off", "url": live.url}])
    page.reload()
    at_rest(page)
    page.mouse.wheel(0, 300)
    expect(back).to_be_hidden()


def test_the_player_by_keyboard_only(signed_in: Page, live: Live) -> None:
    page = signed_in
    make_audiobook(page, live)
    page.locator("#listen-title").focus()
    order: list[str] = []

    def tab_until(last: str, stops: int) -> None:
        for _ in range(stops):
            page.keyboard.press(tab_key(page))
            order.append(
                page.evaluate("() => document.activeElement.id || document.activeElement.tagName")
            )
            outline = page.evaluate("() => getComputedStyle(document.activeElement).outlineStyle")
            assert outline != "none", f"no focus ring on {order[-1]} after {order}"
            if order[-1] == last:
                return

    tab_until("panel-toggle", 25)
    tab_until("figures-handle", 5)
    tab_until("BUTTON", 1)
    # the paper header's tabs first (#391), then the dock in the order it shows (#393), the
    # View button (#2320), the Focus button (#394), the panel's button, the footnote strip's
    # handle (#2312), its Skip footnotes switch (#2307) and its bar button at the foot of the
    # text (#2310; the strip is minimised, the paper has no footnote), and the figures pane's
    # handle (#2301) and bar button (#2299; the pane is minimised, the paper has no figure);
    # the side panel is closed (#2302), the hidden button and the status line are skipped
    assert order == [
        "tab-prepare",
        "tab-listen",
        "previous-sentence",
        "play",
        "next-sentence",
        "timeline",
        "speed",
        "view-button",
        "focus-on",
        "panel-toggle",
        "footnotes-handle",
        "skip-notes",
        "BUTTON",
        "figures-handle",
        "BUTTON",
    ], order
    # Enter on the panel's button opens the panel with the focus on its selected tab, then
    # the chapters, Generate for the chapter not generated and for all of them (#726), the
    # whole-book download (#725); the panel's other tabs are skipped
    page.locator("#panel-toggle").focus()
    page.keyboard.press("Enter")
    expect(page.locator("#tab-outline")).to_be_focused()
    order.clear()
    tab_until("SUMMARY", 12)
    assert order == [
        "panel-close",
        "BUTTON",
        "BUTTON",
        "BUTTON",
        "generate-rest",
        "SUMMARY",
    ], order
    sentences = page.evaluate(
        "() => [...document.querySelectorAll('.s')].some(s => s.tabIndex >= 0)"
    )
    assert not sentences  # thousands of sentences are not tab stops (D-298)
    page.locator("#next-sentence").focus()
    page.keyboard.press("Enter")
    assert highlighted(page) == chunk_id(page, "Introduction")
    expect(page.locator("#next-sentence")).to_be_focused()  # the focus stays where it was
    page.locator("#play").focus()
    page.keyboard.press("Space")
    page.wait_for_function("() => !document.getElementById('audio').paused")
    page.keyboard.press("Space")
    page.wait_for_function("() => document.getElementById('audio').paused")
    expect(page.get_by_role("button", name="Play")).to_be_focused()


def test_the_page_says_when_there_is_nothing_to_play(signed_in: Page, live: Live) -> None:
    page = signed_in
    document = open_paper(page, live)
    page.goto(f"{live.url}/documents/{document}/listen")
    expect(page.locator("#listen-problem")).to_have_text(
        "There is no audiobook of this document yet."
    )
    check_axe(page, "player, no audiobook yet")


def test_the_page_says_when_the_files_are_gone(signed_in: Page, live: Live) -> None:
    page = signed_in
    document = make_audiobook(page, live)
    for file in live.config.output_folder.rglob("*.mp3"):  # in the project's folder (D-749)
        file.unlink()
    page.goto(f"{live.url}/documents/{document}/listen")
    expect(page.locator("#listen-problem")).to_contain_text("The audiobook files are no longer in")
    check_axe(page, "player, files missing")


def _fits(page: Page) -> bool:
    """Neither the page nor the folder named is wider than its room."""
    return page.evaluate(
        """() => {
          const root = document.documentElement;
          const path = document.querySelector("code.path");
          return root.scrollWidth <= root.clientWidth
            && (!path || path.scrollWidth <= path.clientWidth);
        }"""
    )


def test_both_pages_name_the_folder_a_moved_audiobook_was_made_in(
    signed_in: Page, live: Live
) -> None:
    """#1531: its folder renamed, Prepare and Listen say the audiobook's files were not
    found where they were made and name that folder, in English and German; a very long
    path with right-to-left letters wraps at the narrowest desktop width; moving the
    folder back is all it takes to listen again."""
    page = signed_in
    long_name = " ".join(["a folder with a very long name"] * 6) + " \u05e9\u05dc\u05d5\u05dd"
    output = live.config.output_folder.parent / long_name / long_name
    save_settings(JobSettings(output_folder=output), live.config.config_file)
    document = make_audiobook(page, live)
    work = live.state.store.get(document).folder
    folder = audiobook_of(work, document, []).recorded_folder
    assert folder is not None
    assert folder.parent == output
    moved = folder.with_name("paper moved")
    folder.rename(moved)
    shown = page.viewport_size
    page.set_viewport_size({"width": 1024, "height": 800})  # the narrowest desktop window
    prepare, listen = f"{live.url}/documents/{document}", f"{live.url}/documents/{document}/listen"
    said = {
        "en": (
            "The audiobook files were not found where they were made:",
            "Move or rename the folder back, connect the drive it is on, or make the audiobook",
        ),
        "de": (
            "Die Dateien des Hörbuchs wurden nicht dort gefunden",
            "schließen Sie das Laufwerk an, auf dem er liegt, oder erstellen Sie das Hörbuch neu",
        ),
    }
    try:
        for language, (first, back) in said.items():
            page.set_extra_http_headers({"Accept-Language": language})
            for url, where in ((prepare, "#not-found"), (listen, "#listen-problem")):
                page.goto(url)
                expect(page.locator("html")).to_have_attribute("lang", language)
                message = page.locator(where)
                expect(message).to_contain_text(first)
                expect(message).to_contain_text(back)
                expect(message.locator("code.path")).to_have_text(str(folder))
                # the job of this run made the book: its card, which says "ready" and
                # links to Listen, is not shown beside the message (#1638)
                expect(page.locator("#making")).to_have_count(0)
                assert _fits(page)
                check_axe(page, f"{language}: {where}, the audiobook's folder moved")
    finally:
        page.set_extra_http_headers({})
        if shown is not None:
            page.set_viewport_size(shown)
    assert not folder.exists()  # saying it made no folder where the audiobook was
    moved.rename(folder)
    page.goto(listen)
    expect(page.get_by_role("button", name="Play")).to_be_visible()
    expect(page.locator("#listen-problem")).to_have_count(0)
    page.goto(prepare)
    expect(page.locator("#not-found")).to_have_count(0)
    expect(page.get_by_role("link", name="Listen", exact=True)).to_be_visible()


@pytest.mark.skipif(
    sys.platform == "win32" or os.geteuid() == 0, reason="POSIX permissions, not as root"
)
def test_both_pages_say_when_the_audiobooks_folder_cant_be_read(
    signed_in: Page, live: Live
) -> None:
    """#1638: a folder the system does not let sci2audio read is no fault of the page and
    was not moved: Prepare and Listen name it and say to allow access or make the
    audiobook again, in English and German, without the finished job's card; readable
    again, the audiobook plays and the card is back."""
    page = signed_in
    document = make_audiobook(page, live)
    work = live.state.store.get(document).folder
    folder = audiobook_of(work, document, []).recorded_folder
    assert folder is not None
    prepare, listen = f"{live.url}/documents/{document}", f"{live.url}/documents/{document}/listen"
    said = {
        "en": ("The audiobook's folder can't be read:", "Allow sci2audio to read it"),
        "de": ("Der Ordner des Hörbuchs lässt sich nicht lesen:", "Erlauben Sie sci2audio"),
    }
    mode = folder.stat().st_mode
    folder.chmod(0)
    try:
        for language, (first, advice) in said.items():
            page.set_extra_http_headers({"Accept-Language": language})
            for url, where in ((prepare, "#cannot-read"), (listen, "#listen-problem")):
                page.goto(url)
                expect(page.locator("html")).to_have_attribute("lang", language)
                message = page.locator(where)
                expect(message).to_contain_text(first)
                expect(message).to_contain_text(advice)
                expect(message.locator("code.path")).to_have_text(str(folder))
                expect(page.locator("#making, #not-found")).to_have_count(0)
                check_axe(page, f"{language}: {where}, the audiobook's folder can't be read")
    finally:
        folder.chmod(mode)
        page.set_extra_http_headers({})
    page.goto(listen)
    expect(page.get_by_role("button", name="Play")).to_be_visible()
    page.goto(prepare)
    expect(page.locator("#cannot-read")).to_have_count(0)
    expect(page.locator("#making #result")).to_have_text("Your audiobook is ready")


def test_a_skipped_figure_shows_and_lights_up_its_notice(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    pdf = make_pdf(
        [
            Text("Introduction", 72, 80, size=14),
            Text("Some text before the figure.", 72, 100, size=11),
            Rect(72, 120, 300, 300),
            Text("Figure 1: A grey box.", 72, 320, size=10),
            Text("Text after it.", 72, 350, size=11),
        ]
    )
    listen_to(page, live, tmp_path / "figure.pdf", pdf)
    notice = page.locator(".notice")
    # its button for the figures pane follows the words, drawn while the pane shows its
    # figure (#2300, spec #2294 decision 7)
    expect(notice).to_have_text("Spoken notice: Figure 1 is skipped. Shown beside")
    check_axe(page, "player with a notice")
    # the notice is a sentence like any other; its words, since the pane beside the text at
    # every desktop width (#2302) leaves the box one line, its button beside them
    notice.locator("> p").click()
    page.wait_for_function("() => !document.getElementById('audio').paused")
    expect(notice).to_have_attribute("aria-current", "true")
    page.wait_for_function(
        f"() => document.getElementById('{chunk_id(page, 'Figure 1: A grey box.')}')"
        ".classList.contains('now')"
    )


def test_an_epubs_printed_pages_show_where_they_start(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#1718: the pages an EPUB marks show where they start, before a block or inside its
    sentence; inside, the style sheet draws the label, so the sentence's text never holds it
    (the reading line and a capture's sentence take that text)."""
    page = signed_in
    listen_to(page, live, tmp_path / "markers.epub", make_epub(FRONT, CHAPTER, BACK))
    expect(page.locator(".page-mark")).to_have_text(["Page xi", "Page 1", "Page 4"])
    inside = page.locator(".page-at")
    expect(inside).to_have_count(3)
    drawn = inside.evaluate_all("all => all.map(e => getComputedStyle(e, '::before').content)")
    assert drawn == ['"Page xii"', '"Page 2"', '"Page 3"']
    sentence = page.locator(".s:has(.page-at)").first
    assert sentence.text_content() == "It has a preface of two pages and one chapter of three."
    check_axe(page, "player with pages that start inside a paragraph")


def test_a_footnote_lights_up_after_the_sentence_with_its_mark(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#213 (plan Q8): the note is read after the sentence that holds its mark, and the page
    shows it after that paragraph, so the highlight goes from the sentence to the note and
    back to the paragraph's next sentence. The note shows in the text while the footnote
    strip is minimised; shown, the strip holds it instead (#2311, spec #2294 decision 15)."""
    page = signed_in
    words = "It works on every page we tried"
    after = 72 + pdf_maker.width(words, size=11)
    pdf = make_pdf(
        [
            Text("Introduction", 72, 80, size=14),
            Text(words, 72, 100, size=11),
            Text("1", after, 96, size=7),
            Text(". It holds for the rest.", after + pdf_maker.width("1", size=7), 100, size=11),
            *[
                Text(
                    f"Then the text goes on, line {k}, in the body size.", 72, 114 + 14 * k, size=11
                )
                for k in range(25)
            ],
            Rect(72, 700, 140, 700.5),
            Text("1", 72, 712, size=6),
            Text(" A note on the pages we tried.", 72 + pdf_maker.width("1", size=6), 714, size=8),
        ]
    )
    listen_to(page, live, tmp_path / "note.pdf", pdf)
    page.locator("#footnotes .area-minimise").click()
    sentence = chunk_id(page, words)
    note = chunk_id(page, "A note on the pages we tried.")
    rest = chunk_id(page, "It holds for the rest.")
    # the note shows after the paragraph it is read in
    order = page.evaluate(
        "ids => ids.map(id => document.getElementById(id))"
        ".map((e, i, all) => i === 0 || (all[i - 1].compareDocumentPosition(e) & 4) > 0)",
        [sentence, rest, note],
    )
    assert order == [True, True, True]
    expect(page.locator(f"#{note}")).to_be_visible()
    page.locator(f"#{sentence}").click()
    for heard in (sentence, note, rest):
        page.wait_for_function(
            f"() => document.getElementById('{heard}').classList.contains('now')",
            timeout=30_000,
        )
    check_axe(page, "player with a moved note")


# a page of running text: code is told from text only where the text is not itself set in
# a typewriter font (#289), so a made-up PDF with a listing needs some
PROSE_PAGE = [
    Text(f"Running text on the second page, line {k}, set in a proportional font.", 72, 80 + 14 * k)
    for k in range(30)
]


def test_a_skipped_code_block_shows_its_notice_and_its_code(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#280, D-546: the voice reads the notice; the code is shown open below it."""
    page = signed_in
    code = ["import seaborn as sns", "g = sns.relplot(data=fmri)", 'g.savefig("demo.pdf")']
    pdf = make_pdf(
        [
            Text("Introduction", 72, 80, size=14),
            Text("The following example makes a figure.", 72, 100, size=11),
            *(Text(line, 72, 124 + 13 * k, "Courier", 10) for k, line in enumerate(code)),
            Text("Text after it.", 72, 190, size=11),
        ],
        PROSE_PAGE,
    )
    listen_to(page, live, tmp_path / "code.pdf", pdf)
    notice = page.locator(".notice")
    expect(notice.locator("p")).to_have_text("Spoken notice: A code block is skipped.")
    expect(notice.locator("pre.code")).to_have_text("\n".join(code))
    # in the text while the figures pane is minimised (#2300); it stands beside the text at
    # every desktop width (#2302)
    page.locator("#figures .area-minimise").click()
    expect(notice.locator("pre.code")).to_be_visible()
    check_axe(page, "player with a code block")


def test_a_pdf_listing_is_shown_with_its_printed_indent(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#282: a line printed four Courier characters in (6 points each at 10 point) is shown
    four spaces in; the notice is unchanged."""
    page = signed_in
    rows = [("g = sns.relplot(", 0), ('data=fmri, kind="line",', 4), (")", 0)]
    pdf = make_pdf(
        [
            Text("Introduction", 72, 80, size=14),
            Text("The following example makes a figure.", 72, 100, size=11),
            *(
                Text(line, 72 + 6 * indent, 124 + 13 * k, "Courier", 10)
                for k, (line, indent) in enumerate(rows)
            ),
            Text("Text after it.", 72, 190, size=11),
        ],
        PROSE_PAGE,
    )
    listen_to(page, live, tmp_path / "indent.pdf", pdf)
    notice = page.locator(".notice")
    expect(notice.locator("p")).to_have_text("Spoken notice: A code block is skipped.")
    shown = "\n".join(" " * indent + line for line, indent in rows)
    # exact: `to_have_text` folds white space
    expect(notice.locator("pre.code")).to_have_js_property("textContent", shown)


def test_a_listing_part_after_a_page_break_keeps_its_indent(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#612: a listing broken over a page break whose part on page 2 is made only of lines
    printed four characters in is shown four spaces in, though page 2's text column starts
    18 points further right than page 1's."""
    page = signed_in
    first = [("import seaborn as sns", 0), ("g = sns.relplot(", 0)]
    second = [('data=fmri, kind="line",', 4), ('x="timepoint", y="signal",', 4)]
    pdf = make_pdf(
        [
            Text("Introduction", 72, 80, size=14),
            *(Text(f"Running text on page 1, line {k}.", 72, 110 + 14 * k) for k in range(38)),
            *(
                Text(line, 72 + 6 * indent, 660 + 13 * k, "Courier", 10)
                for k, (line, indent) in enumerate(first)
            ),
        ],
        [
            *(
                Text(line, 90 + 6 * indent, 80 + 13 * k, "Courier", 10)
                for k, (line, indent) in enumerate(second)
            ),
            *(Text(line.text, 90, line.y + 40) for line in PROSE_PAGE),
        ],
    )
    listen_to(page, live, tmp_path / "broken.pdf", pdf)
    notice = page.locator(".notice")
    expect(notice.locator("p")).to_have_text("Spoken notice: A code block is skipped.")
    shown = "\n".join(" " * indent + line for line, indent in first + second)
    # exact: `to_have_text` folds white space
    expect(notice.locator("pre.code")).to_have_js_property("textContent", shown)


def test_a_listing_taller_than_the_window_keeps_its_spoken_notice_in_view(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#288: when the reading reaches a code block taller than the window, its
    top, where the spoken notice stands, comes to rest at the window's top, above the dock."""
    page = signed_in
    page.set_viewport_size({"width": 1280, "height": 720})
    page.emulate_media(reduced_motion="reduce")
    lines = [f"value_{k} = compute({k}, scale=2)" for k in range(44)]
    pdf = make_pdf(
        [
            Text("Introduction", 72, 60, size=14),
            Text("The following example sets up the values.", 72, 80, size=11),
            *(Text(line, 72, 100 + 13 * k, "Courier", 10) for k, line in enumerate(lines)),
            Text("Text after it.", 72, 100 + 13 * 44 + 20, size=11),
        ],
        PROSE_PAGE,
    )
    listen_to(page, live, tmp_path / "long-code.pdf", pdf)
    # the code in the text, the figures pane minimised (#2300, #2302)
    page.locator("#figures .area-minimise").click()
    notice = page.locator(".notice")
    assert notice.bounding_box()["height"] > 720  # type: ignore[index]
    page.locator(".s", has_text="The following example").first.click()
    expect(notice).to_have_attribute("aria-current", "true", timeout=20_000)
    page.wait_for_timeout(300)  # reduced motion: the scroll is instant; let it land
    said, dock = page.evaluate(
        """() => [
            document.querySelector('.notice p').getBoundingClientRect().toJSON(),
            document.getElementById('dock').getBoundingClientRect().top,
        ]"""
    )
    assert said["top"] >= 0, said
    assert said["bottom"] <= dock, (said, dock)


def test_a_second_jump_while_a_file_loads_wins(signed_in: Page, live: Live) -> None:
    page = signed_in
    make_audiobook(page, live)
    later = chunk_id(page, "We measured it twice.")
    early = chunk_id(page, "Things happen")
    page.evaluate(
        f"() => {{ document.getElementById('{later}').click();"
        f" document.getElementById('{early}').click(); }}"
    )
    page.wait_for_function("() => !document.getElementById('audio').paused")
    page.wait_for_timeout(500)
    src = page.evaluate("() => document.getElementById('audio').getAttribute('src')")
    assert src.endswith("01%20Introduction.mp3"), src
    time = page.evaluate("() => document.getElementById('audio').currentTime")
    assert time < 6, time  # in chapter 1, not at the later sentence's time
    assert highlighted(page) == early


def test_a_jump_while_the_page_s_file_is_on_its_way_waits_for_it(
    signed_in: Page, live: Live
) -> None:
    """A sentence chosen on a page whose file has not come yet is played once it has, from
    that sentence. The place was given to the audio before the file was in, which Linux
    WebKit now and then forgot: the voice then stood at the chapter's start, and the figures
    pane emptied (#2518). The audio is given no place before it knows the file."""
    page = signed_in
    make_audiobook(page, live)
    page.add_init_script(
        """(() => {
            const own = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, 'currentTime');
            window.early = [];
            Object.defineProperty(HTMLMediaElement.prototype, 'currentTime', {
                configurable: true,
                get() { return own.get.call(this); },
                set(time) {
                    if (this.readyState < 1) window.early.push(time);
                    own.set.call(this, time);
                },
            });
        })()"""
    )
    held: list[Route] = []
    page.route("**/audiobook/**", lambda route: held.append(route))
    # opened again, not reloaded: the load event waits for the audio's data in WebKit
    address = page.url
    page.goto("about:blank")
    page.goto(address, wait_until="domcontentloaded")
    at_rest(page)
    page.wait_for_function("() => document.getElementById('audio').getAttribute('src')")
    target = chunk_id(page, "Things happen")
    page.locator(f"#{target}").click()
    page.unroute("**/audiobook/**")
    for route in held:
        route.continue_()
    start = page.evaluate(
        f"""() => {{
            const data = JSON.parse(document.getElementById('player-data').textContent);
            const chunk = Number(document.getElementById('{target}').dataset.chunk);
            return data.chunks[chunk][0] - data.chapters[data.chunks[chunk][2]].offset;
        }}"""
    )
    assert start > 0.2
    page.wait_for_function("() => !document.getElementById('audio').paused")
    wait_for_seek(page)
    assert page.evaluate("() => window.early") == []
    time = page.evaluate("() => document.getElementById('audio').currentTime")
    assert start - 0.05 <= time <= start + 1.5, (start, time)
    assert highlighted(page) == target
    assert not live.outside


def test_pause_while_a_chapter_jump_loads_its_file_pauses(signed_in: Page, live: Live) -> None:
    """A chapter in another file, chosen while the voice plays, plays once that file is in;
    until then the audio is paused without a `pause` event and the button still says Pause.
    A press on it then is a pause: it started the voice, which played on after the file came
    (WebKit on macOS, where files come slowly, #2518)."""
    page = signed_in
    make_audiobook(page, live)
    page.locator(f"#{chunk_id(page, 'Things happen')}").click()
    expect(page.locator("#play")).to_have_attribute("aria-label", "Pause")
    held: list[Route] = []
    page.route("**/audiobook/**", lambda route: held.append(route))
    open_side_panel(page)
    page.get_by_role("navigation", name="Chapters").get_by_role("button").filter(
        has_text="Methods"
    ).click()
    page.wait_for_function("() => document.getElementById('audio').src.includes('Methods')")
    expect(page.locator("#play")).to_have_attribute("aria-label", "Pause")
    page.locator("#play").click()
    expect(page.locator("#play")).to_have_attribute("aria-label", "Play")
    page.unroute("**/audiobook/**")
    for route in held:
        route.continue_()
    wait_for_seek(page)
    page.evaluate(
        "() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))"
    )
    page.wait_for_timeout(300)
    assert paused(page)
    expect(page.locator("#play")).to_have_attribute("aria-label", "Play")
    assert highlighted(page) == chunk_id(page, "Methods")
    assert not live.outside


def assert_pause_holds(page: Page) -> None:
    page.wait_for_function("() => document.getElementById('audio').paused")
    wait_for_seek(page)
    # WebKit can move the clock back as a pause takes hold (#2679). Both the button
    # and Space must stay paused while it settles and through the measurement.
    page.wait_for_timeout(250)
    assert paused(page)
    assert not page.locator("#audio").evaluate("a => a.ended")
    stood = page.evaluate("() => document.getElementById('audio').currentTime")
    page.wait_for_timeout(250)
    assert paused(page)
    assert page.evaluate("() => document.getElementById('audio').currentTime") == pytest.approx(
        stood, abs=0.01
    )
    expect(page.locator("#play")).to_have_attribute("aria-label", "Play")


def test_pause_while_a_seek_runs_holds_after_seeked(signed_in: Page, live: Live) -> None:
    """In WebKit on Linux, `audio.pause()` called while a seek runs is lost: `pause` and
    `seeked` fire with `paused` still false, and `play` follows right after (#2521). Hold
    the seek back and drop the pause made during it; once `seeked` (and a trailing `play`)
    arrive, Pause still holds, and pressing Play again clears it and resumes playback."""
    page = signed_in
    make_audiobook(page, live)
    page.locator(f"#{chunk_id(page, 'Things happen')}").click()
    page.wait_for_function("() => !document.getElementById('audio').paused")
    wait_for_seek(page)
    expect(page.locator("#play")).to_have_attribute("aria-label", "Pause")

    # Hold a seek open and swallow `audio.pause()` during it, matching WebKitGTK's trace:
    # EV seeking -> PAUSE() lost -> EV pause (paused=false) -> EV seeked -> EV play.
    page.evaluate(
        """() => {
            const audio = document.getElementById('audio');
            const ownSeeking = Object.getOwnPropertyDescriptor(
                HTMLMediaElement.prototype, 'seeking',
            );
            const ownPause = HTMLMediaElement.prototype.pause;
            const ownPlay = HTMLMediaElement.prototype.play;
            window.__seekHeld = false;
            window.__ownPlay = () => ownPlay.call(audio).catch(() => {});
            Object.defineProperty(audio, 'seeking', {
                configurable: true,
                get() { return window.__seekHeld || ownSeeking.get.call(this); },
            });
            audio.pause = function () {
                if (window.__seekHeld) return;
                return ownPause.call(this);
            };
        }"""
    )

    # Case 1: pause pressed while seeking is lost; seeked + play arrive with paused=false.
    page.evaluate("() => { window.__seekHeld = true; }")
    page.locator("#play").click()
    page.evaluate(
        """() => {
            const audio = document.getElementById('audio');
            window.__seekHeld = false;
            audio.dispatchEvent(new Event('pause'));
            audio.dispatchEvent(new Event('seeked'));
            audio.dispatchEvent(new Event('play'));
        }"""
    )
    assert_pause_holds(page)

    # Pressing Play again clears the held pause and resumes playback.
    page.locator("#play").click()
    page.wait_for_function("() => !document.getElementById('audio').paused")
    expect(page.locator("#play")).to_have_attribute("aria-label", "Pause")

    # Case 2: Space pauses during a held seek; even if the engine calls play() right after
    # seeked, the pause still holds, and Space resumes cleanly afterwards.
    page.evaluate("() => { window.__seekHeld = true; document.activeElement?.blur(); }")
    page.keyboard.press(" ")
    page.evaluate(
        """() => {
            const audio = document.getElementById('audio');
            window.__seekHeld = false;
            audio.dispatchEvent(new Event('seeked'));
            window.__ownPlay();
        }"""
    )
    assert_pause_holds(page)

    page.keyboard.press(" ")
    page.wait_for_function("() => !document.getElementById('audio').paused")
    expect(page.locator("#play")).to_have_attribute("aria-label", "Pause")
    page.locator("#play").click()
    page.wait_for_function("() => document.getElementById('audio').paused")
    assert not live.outside


def test_pause_just_after_seeked_holds_until_the_next_space(signed_in: Page, live: Live) -> None:
    """Linux WebKit can lose a pause even after seeked (#2679). The next Space must play."""
    page = signed_in
    make_audiobook(page, live)
    page.locator(f"#{chunk_id(page, 'We measured it twice.')}").click()
    play = page.locator("#play")
    expect(play).to_have_attribute("aria-label", "Pause")
    wait_for_seek(page)
    play.focus()
    # Replay the trace: seeked with only the current frame, then a trailing play
    # despite a pause. The player has to pause the voice again.
    page.evaluate(
        """() => {
            const audio = document.getElementById("audio");
            Object.defineProperty(audio, "readyState", {
                configurable: true, value: audio.HAVE_CURRENT_DATA
            });
            audio.addEventListener("pause", () => {
                delete audio.readyState;
                audio.play().catch(() => {});
            }, { once: true });
            document.getElementById("play").addEventListener("click", () => {
                audio.dispatchEvent(new Event("seeked"));
            }, { once: true, capture: true });
        }"""
    )
    page.keyboard.press("Space")
    assert_pause_holds(page)
    page.keyboard.press("Space")
    page.wait_for_function("() => !document.getElementById('audio').paused")
    expect(play).to_have_attribute("aria-label", "Pause")


def test_seek_near_chapter_end_recovers_from_stall(signed_in: Page, live: Live) -> None:
    """In WebKit on Linux (GStreamer), a seek to just before a chapter file's end can
    finish (`seeked`) and then stall or suspend with `paused` false and `currentTime`
    stuck at the seek target even though the file is buffered to its end (#2524).
    The player nudges by seeking slightly earlier and playing again — bounded so it
    never loops, and never overriding a user pause."""
    page = signed_in
    make_audiobook(page, live)
    target = chunk_id(page, "Things happen")
    # Load chapter 1 and wait until it is buffered to its end, then pause cleanly.
    page.locator(f"#{target}").click()
    page.wait_for_function("() => !document.getElementById('audio').paused")
    wait_for_seek(page)
    page.locator("#play").click()
    page.wait_for_function("() => document.getElementById('audio').paused")
    page.wait_for_function(
        """() => {
            const a = document.getElementById('audio');
            return Number.isFinite(a.duration) && a.duration > 0 && a.buffered.length > 0
                && a.buffered.end(a.buffered.length - 1) >= a.duration - 0.05;
        }"""
    )

    # Instrument the audio element so we can arm a stall on the next seek (matching
    # GStreamer's stuck state: paused=false, seeking=false, currentTime frozen at the
    # seek target, buffered to end) and release it on a recovery nudge (or keep it
    # frozen to test the bound).
    page.evaluate(
        """() => {
            const audio = document.getElementById('audio');
            const ownTime = Object.getOwnPropertyDescriptor(
                HTMLMediaElement.prototype, 'currentTime',
            );
            const ownPaused = Object.getOwnPropertyDescriptor(
                HTMLMediaElement.prototype, 'paused',
            );
            const ownPlay = HTMLMediaElement.prototype.play;
            const ownPause = HTMLMediaElement.prototype.pause;
            window.__stall = {
                armNext: false,
                active: false,
                stickForever: false,
                frozenAt: 0,
                nudges: [],
            };
            Object.defineProperty(audio, 'currentTime', {
                configurable: true,
                get() {
                    if (window.__stall.active) return window.__stall.frozenAt;
                    return ownTime.get.call(this);
                },
                set(v) {
                    if (window.__stall.armNext) {
                        window.__stall.armNext = false;
                        window.__stall.active = true;
                        window.__stall.frozenAt = v;
                        ownPause.call(this);
                        queueMicrotask(() => audio.dispatchEvent(new Event('seeked')));
                        return;
                    }
                    if (window.__stall.active) {
                        window.__stall.nudges.push(v);
                        if (window.__stall.stickForever) {
                            window.__stall.frozenAt = v;
                            queueMicrotask(() => audio.dispatchEvent(new Event('seeked')));
                            return;
                        }
                        window.__stall.active = false;
                        ownTime.set.call(this, v);
                        return;
                    }
                    ownTime.set.call(this, v);
                },
            });
            Object.defineProperty(audio, 'paused', {
                configurable: true,
                get() {
                    if (window.__stall.active) return false;
                    return ownPaused.get.call(this);
                },
            });
            audio.play = function () {
                if (window.__stall.active) return Promise.resolve();
                return ownPlay.call(this);
            };
            audio.pause = function () {
                window.__stall.armNext = false;
                window.__stall.active = false;
                return ownPause.call(this);
            };
        }"""
    )

    # Case 1: seek stalls and fires `stalled` -> player nudges slightly earlier
    # and plays on cleanly.
    page.evaluate(
        """() => {
            window.__stall.nudges = [];
            window.__stall.stickForever = false;
            window.__stall.armNext = true;
        }"""
    )
    page.locator(f"#{target}").click()
    page.wait_for_function("() => window.__stall.active")
    page.evaluate("() => document.getElementById('audio').dispatchEvent(new Event('stalled'))")
    page.wait_for_function("() => window.__stall.nudges.length >= 1", timeout=3_000)
    nudge = page.evaluate("() => window.__stall.nudges[0]")
    frozen = page.evaluate("() => window.__stall.frozenAt")
    assert nudge < frozen, f"expected recovery seek earlier than {frozen}, got {nudge}"
    page.wait_for_function(
        "(from) => !document.getElementById('audio').paused"
        " && document.getElementById('audio').currentTime > from + 0.05",
        arg=nudge,
        timeout=5_000,
    )
    page.locator("#play").click()
    page.wait_for_function("() => document.getElementById('audio').paused")

    # Case 2: seek stalls with `suspend` (no `stalled` event) -> timer detects frozen
    # currentTime and nudges slightly earlier.
    page.evaluate(
        """() => {
            window.__stall.nudges = [];
            window.__stall.stickForever = false;
            window.__stall.armNext = true;
        }"""
    )
    page.locator(f"#{target}").click()
    page.wait_for_function("() => window.__stall.active")
    page.evaluate("() => document.getElementById('audio').dispatchEvent(new Event('suspend'))")
    page.wait_for_function("() => window.__stall.nudges.length >= 1", timeout=3_000)
    nudge2 = page.evaluate("() => window.__stall.nudges[0]")
    frozen2 = page.evaluate("() => window.__stall.frozenAt")
    assert nudge2 < frozen2
    page.wait_for_function(
        "(from) => !document.getElementById('audio').paused"
        " && document.getElementById('audio').currentTime > from + 0.05",
        arg=nudge2,
        timeout=5_000,
    )
    page.locator("#play").click()
    page.wait_for_function("() => document.getElementById('audio').paused")

    # Case 3: permanently stuck engine -> recovery is bounded (at most 2 nudges, no loop).
    page.evaluate(
        """() => {
            window.__stall.nudges = [];
            window.__stall.stickForever = true;
            window.__stall.armNext = true;
        }"""
    )
    page.locator(f"#{target}").click()
    page.wait_for_function("() => window.__stall.nudges.length === 2", timeout=5_000)
    page.wait_for_timeout(1200)
    assert page.evaluate("() => window.__stall.nudges.length") == 2
    page.locator("#play").click()
    page.wait_for_function("() => document.getElementById('audio').paused")

    # Case 4: user pauses while seek is stalled -> never nudges or resumes playback.
    page.evaluate(
        """() => {
            window.__stall.nudges = [];
            window.__stall.stickForever = false;
            window.__stall.armNext = true;
        }"""
    )
    page.locator(f"#{target}").click()
    page.wait_for_function("() => window.__stall.active")
    page.locator("#play").click()
    page.evaluate("() => document.getElementById('audio').dispatchEvent(new Event('stalled'))")
    page.wait_for_timeout(800)
    assert paused(page)
    assert page.evaluate("() => window.__stall.nudges.length") == 0
    assert not live.outside


def test_resume_recovers_when_playback_clock_freezes(signed_in: Page, live: Live) -> None:
    """In WebKit on macOS, resuming with `audio.play()` (even while the page is hidden
    and `requestAnimationFrame` does not run) can fire `play` and `playing` with
    `paused` false and `readyState` 4 while `currentTime` stays frozen (#2526).
    The player detects the frozen clock on resume, nudges with a bounded seek and
    `play()`, and never overrides a user pause."""
    page = signed_in
    make_audiobook(page, live)
    target = chunk_id(page, "Things happen")
    page.locator(f"#{target}").click()
    page.wait_for_function("() => !document.getElementById('audio').paused")
    wait_for_seek(page)
    page.locator("#play").click()
    page.wait_for_function("() => document.getElementById('audio').paused")
    page.wait_for_function(
        """() => {
            const a = document.getElementById('audio');
            return Number.isFinite(a.duration) && a.duration > 0 && a.buffered.length > 0
                && a.buffered.end(a.buffered.length - 1) >= a.currentTime + 0.5;
        }"""
    )

    # Instrument the audio element to freeze currentTime on the next audio.play()
    # without any seek, and stub requestAnimationFrame as a hidden page does.
    page.evaluate(
        """() => {
            const audio = document.getElementById('audio');
            const ownTime = Object.getOwnPropertyDescriptor(
                HTMLMediaElement.prototype, 'currentTime',
            );
            const ownPaused = Object.getOwnPropertyDescriptor(
                HTMLMediaElement.prototype, 'paused',
            );
            const ownPlay = HTMLMediaElement.prototype.play;
            const ownPause = HTMLMediaElement.prototype.pause;
            window.requestAnimationFrame = () => 0;
            window.__freeze = {
                armNextPlay: false,
                active: false,
                stickForever: false,
                frozenAt: 0,
                nudges: [],
            };
            Object.defineProperty(audio, 'currentTime', {
                configurable: true,
                get() {
                    if (window.__freeze.active) return window.__freeze.frozenAt;
                    return ownTime.get.call(this);
                },
                set(v) {
                    if (window.__freeze.active) {
                        window.__freeze.nudges.push(v);
                        if (window.__freeze.stickForever) {
                            window.__freeze.frozenAt = v;
                            queueMicrotask(() => audio.dispatchEvent(new Event('seeked')));
                            return;
                        }
                        window.__freeze.active = false;
                        ownTime.set.call(this, v);
                        return;
                    }
                    ownTime.set.call(this, v);
                },
            });
            Object.defineProperty(audio, 'paused', {
                configurable: true,
                get() {
                    if (window.__freeze.active) return false;
                    return ownPaused.get.call(this);
                },
            });
            audio.play = function () {
                if (window.__freeze.armNextPlay) {
                    window.__freeze.armNextPlay = false;
                    window.__freeze.active = true;
                    window.__freeze.frozenAt = ownTime.get.call(this);
                    setTimeout(() => {
                        audio.dispatchEvent(new Event('play'));
                        audio.dispatchEvent(new Event('playing'));
                    }, 0);
                    return Promise.resolve();
                }
                if (window.__freeze.active) return Promise.resolve();
                return ownPlay.call(this);
            };
            audio.pause = function () {
                window.__freeze.armNextPlay = false;
                window.__freeze.active = false;
                return ownPause.call(this);
            };
        }"""
    )

    # Case 1: audio.play() freezes currentTime while hidden -> timer detects it and nudges.
    page.evaluate(
        """() => {
            window.__freeze.nudges = [];
            window.__freeze.stickForever = false;
            window.__freeze.armNextPlay = true;
            document.getElementById('audio').play();
        }"""
    )
    page.wait_for_function("() => window.__freeze.nudges.length >= 1", timeout=3_000, polling=100)
    nudge = page.evaluate("() => window.__freeze.nudges[0]")
    frozen = page.evaluate("() => window.__freeze.frozenAt")
    assert nudge != frozen
    page.wait_for_function(
        "(from) => !document.getElementById('audio').paused"
        " && document.getElementById('audio').currentTime > from + 0.05",
        arg=nudge,
        timeout=5_000,
        polling=100,
    )
    page.evaluate("() => document.getElementById('audio').pause()")
    page.wait_for_function("() => document.getElementById('audio').paused", polling=100)

    # Case 2: permanently frozen resume -> bounded to 2 nudges, no loop.
    page.evaluate(
        """() => {
            window.__freeze.nudges = [];
            window.__freeze.stickForever = true;
            window.__freeze.armNextPlay = true;
            document.getElementById('audio').play();
        }"""
    )
    page.wait_for_function("() => window.__freeze.nudges.length === 2", timeout=5_000, polling=100)
    page.wait_for_timeout(1200)
    assert page.evaluate("() => window.__freeze.nudges.length") == 2
    page.evaluate("() => document.getElementById('audio').pause()")
    assert not live.outside


# The voice's time as the page reads it, frozen on demand while the audio plays on underneath,
# as WebKit on macOS shows it (`paused` false, `timeupdate` still firing, #2526).
FREEZE_WHILE_PLAYING = """() => {
    const audio = document.getElementById('audio');
    const own = (name) => Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, name);
    const ownTime = own('currentTime');
    const ownBuffered = own('buffered');
    const freeze = {active: false, sticks: false, at: 0, nudges: [], unbuffered: false};
    freeze.now = () => {
        freeze.at = ownTime.get.call(audio);
        freeze.active = true;
        audio.playbackRate = 0.1;  // underneath: the short file must not end meanwhile
    };
    window.__freeze = freeze;
    Object.defineProperty(audio, 'currentTime', {
        configurable: true,
        get() { return freeze.active ? freeze.at : ownTime.get.call(this); },
        set(v) {
            if (freeze.active) {
                freeze.nudges.push(v);
                freeze.at = v;
                freeze.active = freeze.sticks;
                if (!freeze.active) audio.playbackRate = 1;
            }
            ownTime.set.call(this, v);
        },
    });
    Object.defineProperty(audio, 'buffered', {
        configurable: true,
        get() { return freeze.unbuffered ? {length: 0} : ownBuffered.get.call(this); },
    });
}"""


def frozen_while_playing(page: Page, live: Live) -> None:
    """An audiobook that plays from its first sentence, with the freeze at hand."""
    make_audiobook(page, live)
    page.evaluate(FREEZE_WHILE_PLAYING)
    page.locator("#play").click()
    page.wait_for_function("() => document.getElementById('audio').currentTime > 0.3")


def test_a_voice_that_freezes_after_it_moved_is_nudged_on(signed_in: Page, live: Live) -> None:
    """A voice that moved and froze then stood still for good: the watch ended at its first
    move (#2526). It is nudged a little back and plays on."""
    page = signed_in
    frozen_while_playing(page, live)
    at = page.evaluate("() => { window.__freeze.now(); return window.__freeze.at; }")
    page.wait_for_function("() => window.__freeze.nudges.length === 1", timeout=8_000)
    nudge = page.evaluate("() => window.__freeze.nudges[0]")
    assert at - 0.6 < nudge < at
    page.wait_for_function(
        "(at) => document.getElementById('audio').currentTime > at + 0.1", arg=at, timeout=8_000
    )
    assert not paused(page)
    assert not live.outside


def test_a_voice_frozen_before_its_file_is_buffered_is_nudged_later(
    signed_in: Page, live: Live
) -> None:
    """The watch ended when the file was not buffered ahead at its one look (#2526)."""
    page = signed_in
    frozen_while_playing(page, live)
    page.evaluate("() => { window.__freeze.unbuffered = true; window.__freeze.now(); }")
    page.wait_for_timeout(4_500)
    assert page.evaluate("() => window.__freeze.nudges.length") == 0
    page.evaluate("() => { window.__freeze.unbuffered = false; }")
    page.wait_for_function("() => window.__freeze.nudges.length === 1", timeout=8_000)
    assert not live.outside


def test_a_voice_that_stays_frozen_is_nudged_twice_and_a_playing_one_never(
    signed_in: Page, live: Live
) -> None:
    """No loop on a voice that nothing helps, and no nudge for one that plays, `stalled`
    fired or not (a download that waits while enough is buffered)."""
    page = signed_in
    frozen_while_playing(page, live)
    page.evaluate(
        """async () => {
            const audio = document.getElementById('audio');
            const set = Object.getOwnPropertyDescriptor(audio, 'currentTime').set;
            window.__sets = 0;
            Object.defineProperty(audio, 'currentTime', {
                configurable: true,
                get: Object.getOwnPropertyDescriptor(audio, 'currentTime').get,
                set(v) { window.__sets += 1; set.call(this, v); },
            });
            for (let i = 0; i < 25; i += 1) {
                audio.dispatchEvent(new Event('stalled'));
                await new Promise((done) => setTimeout(done, 100));
            }
        }"""
    )
    assert page.evaluate("() => window.__sets") == 0
    page.evaluate("() => { window.__freeze.sticks = true; window.__freeze.now(); }")
    page.wait_for_function("() => window.__freeze.nudges.length === 2", timeout=12_000)
    page.wait_for_timeout(4_500)
    assert page.evaluate("() => window.__freeze.nudges.length") == 2
    assert not live.outside


def test_a_second_step_while_the_file_loads_stays_on_its_sentence(
    signed_in: Page, live: Live
) -> None:
    """Two steps in one go, paused, before the file has loaded (#699): the second jump finds
    the file chosen but not loaded. WebKit then reads `currentTime` as 0, so a jump that set
    it at once fell back to the start of the chapter, with no sentence marked."""
    page = signed_in
    make_audiobook(page, live)
    second = chunk_id(page, "Things happen")
    page.evaluate(
        """() => {
            const next = document.getElementById('next-sentence');
            next.click();
            next.click();
        }"""
    )
    start = page.evaluate(
        f"""() => {{
            const data = JSON.parse(document.getElementById('player-data').textContent);
            const chunk = Number(document.getElementById('{second}').dataset.chunk);
            return data.chunks[chunk][0] - data.chapters[data.chunks[chunk][2]].offset;
        }}"""
    )
    wait_for_seek(page, start)
    page.evaluate(
        "() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))"
    )
    assert paused(page)
    assert highlighted(page) == second
    time = page.evaluate("() => document.getElementById('audio').currentTime")
    assert abs(time - start) < 0.05, (time, start)
    expect(page.locator("#capture-mark")).to_be_enabled()


def test_steps_while_the_audio_still_seeks_end_on_the_last_one(signed_in: Page, live: Live) -> None:
    """Back and on again, paused, inside one file, the second step while the first one's seek
    may still run (#720): Linux WebKit lost the position of a seek started over a running one
    and ended at 0, with no sentence marked. So the page never sets the time while the element
    seeks (counted through the element's own `currentTime` setter), and each pair ends on the
    sentence it started from, at its start. Tried at several gaps between the two steps, the
    first none: both in one task, where every browser still seeks at the second one."""
    page = signed_in
    make_audiobook(page, live)
    page.wait_for_function("() => document.getElementById('audio').readyState >= 1")
    page.locator("#next-sentence").click()
    page.locator("#next-sentence").click()
    found = page.evaluate(
        """async (gaps) => {
            const audio = document.getElementById('audio');
            const next = document.getElementById('next-sentence');
            const previous = document.getElementById('previous-sentence');
            const data = JSON.parse(document.getElementById('player-data').textContent);
            const order = [...new Set(data.chunks.map((c) => c[3]))];
            const own = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, 'currentTime');
            let over = 0; // times set while the element still sought
            Object.defineProperty(audio, 'currentTime', {
                configurable: true,
                get() { return own.get.call(this); },
                set(value) { if (this.seeking) over += 1; own.set.call(this, value); },
            });
            const wait = (ms) => new Promise((done) => setTimeout(done, ms));
            // at rest: the file's metadata in and no seek running, still so a moment later
            // (a jump waiting for a seek starts its own in that seek's `seeked`)
            const quiet = () => !audio.seeking && audio.readyState >= 1;
            const settle = async () => {
                const deadline = performance.now() + 10000;
                do {
                    while (!quiet()) {
                        if (performance.now() > deadline) throw new Error('audio never settled');
                        await wait(5);
                    }
                    await wait(50);
                } while (!quiet());
            };
            const now = () => document.querySelector('#text .s.now')?.id ?? '';
            const chunkOf = (id) => data.chunks[Number(document.getElementById(id).dataset.chunk)];
            const startOf = (id) => chunkOf(id)[0] - data.chapters[chunkOf(id)[2]].offset;
            await settle();
            const want = now();
            const before = order[order.indexOf(want) - 1];
            const src = audio.getAttribute('src');
            if (!before || chunkOf(before)[2] !== chunkOf(want)[2]) {
                return { want, before, gaps: [] };
            }
            const lost = [];
            for (const gap of gaps) {
                previous.click();
                if (gap > 0) await wait(gap);
                next.click();
                await settle();
                const time = audio.currentTime;
                if (now() !== want || Math.abs(time - startOf(want)) > 0.05) {
                    lost.push({ gap, marked: now(), time });
                    break;
                }
            }
            return { want, before, same_file: audio.getAttribute('src') === src, over, lost, gaps };
        }""",
        [0, 1, 2, 4, 6, 8, 10, 12, 15, 20, 25, 30, 40],
    )
    assert found["gaps"], found  # the sentence before is in the same chapter, so the same file
    assert found["same_file"], found
    assert found["over"] == 0, found
    assert found["lost"] == [], found
    assert paused(page)


def test_text_from_the_file_cannot_change_how_the_page_parses(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    # `<!--<script>` in a heading would make the browser read the rest of the page as
    # part of the data block, if `<` were not escaped there (#144)
    page = signed_in
    pdf = make_pdf(
        [
            Text("Intro <!--<script>", 72, 80, size=14),
            Text("A sentence after it.", 72, 100, size=11),
            Text("Methods", 72, 140, size=14),
            Text("We measured it twice.", 72, 160, size=11),
        ]
    )
    listen_to(page, live, tmp_path / "odd.pdf", pdf)
    buttons = page.locator(".chapter-button .ot")
    expect(buttons).to_have_count(2)
    expect(buttons.first).to_have_text("Intro <!--<script>")
    expect(page.locator("#text")).to_contain_text("We measured it twice.")
    data = page.evaluate("() => JSON.parse(document.getElementById('player-data').textContent)")
    assert data["chapters"][0]["title"] == "Intro <!--<script>"
    page.get_by_role("button", name="Next sentence").click()
    assert highlighted(page) == chunk_id(page, "Intro")


# 320x256 is 1280x1024 at 400 % zoom
SIZES = [(1280, 800), (768, 640), (768, 576), (390, 844), (320, 568), (320, 256)]


def test_the_dock_never_hides_the_page(signed_in: Page, live: Live) -> None:
    # #144: the sticky bar covered the text at small widths and at zoom; the
    # dock (#393) is pinned to the window's foot by the same rule
    page = signed_in
    document = make_audiobook(page, live)
    for width, height in SIZES:
        page.set_viewport_size({"width": width, "height": height})
        page.goto(f"{live.url}/documents/{document}/listen")
        where = f"{width}x{height}"
        sideways = page.evaluate(
            "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
        )
        assert sideways <= 0, f"{where}: scrolls sideways by {sideways} px"
        bar = page.evaluate(
            """() => {
                const bar = document.getElementById('dock');
                const box = bar.getBoundingClientRect();
                return {fixed: getComputedStyle(bar).position === 'fixed',
                        height: box.height, bottom: box.bottom};
            }"""
        )
        # pinned exactly while it takes at most a quarter of the window
        assert bar["fixed"] == (bar["height"] <= height / 4), f"{where}: {bar}"
        if (width, height) == (1280, 800):
            assert bar["fixed"], f"{where}: a wide window keeps the dock in view: {bar}"
            # Firefox lays out in sub-pixels: 799.99998 is the foot of an 800 px window (#501)
            assert abs(bar["bottom"] - height) < 0.5, f"{where}: the dock stands at the foot: {bar}"
        # the footnote strip is pinned above the dock (#2309) while it takes at most 40% of
        # the window and leaves the text 200 px, the limits of its handle (#2312)
        strip = page.evaluate(
            """() => {
                const strip = document.getElementById('footnotes');
                return {pinned: getComputedStyle(strip).position === 'sticky',
                        height: strip.getBoundingClientRect().height};
            }"""
        )
        room = height - (bar["height"] if bar["fixed"] else 0) - strip["height"]
        fits = strip["height"] <= 0.4 * height + 1 and room >= 200 - 1
        assert strip["pinned"] == fits, f"{where}: {strip}, {room} px left to the text"
        padding = page.evaluate("() => document.documentElement.style.scrollPaddingBottom")
        pinned = bar["fixed"] or strip["pinned"]
        assert (padding != "") == pinned, f"{where}: scroll padding {padding!r}"
        # the end of the page can be scrolled out from under the dock
        page.evaluate("() => window.scrollTo(0, document.documentElement.scrollHeight)")
        last = page.evaluate(
            """() => {
                const all = document.querySelectorAll('#text .block');
                const box = all[all.length - 1].getBoundingClientRect();
                return box.bottom <= document.getElementById('dock').getBoundingClientRect().top
                    || getComputedStyle(document.getElementById('dock')).position !== 'fixed';
            }"""
        )
        assert last, f"{where}: the last paragraph stays under the dock"
        # every chapter button reached by keyboard is in view and not under the dock
        if width < 1280:
            page.get_by_role("button", name="Show the side panel").click()
        page.locator("#tab-outline").focus()
        for _ in range(2):
            page.keyboard.press(tab_key(page))
            covered = page.evaluate(
                """() => {
                    const e = document.activeElement;
                    const box = e.getBoundingClientRect();
                    const x = box.left + Math.min(box.width / 2, 10);
                    const y = box.top + box.height / 2;
                    const top = document.elementFromPoint(x, y);
                    if (top === e || e.contains(top)) return '';
                    return `${e.textContent} under ${top?.className}`;
                }"""
            )
            assert covered == "", f"{where}: {covered}"
    page.set_viewport_size({"width": 1280, "height": 720})


def test_every_slider_is_a_target_24_px_high(signed_in: Page, live: Live) -> None:
    """#1588 (WCAG 2.2, SC 2.5.8): the timeline was a strip 14 px high and the speed sliders
    16 px, which axe does not report. The box grows, what is seen stays: the track is on the
    dock's top edge, and the dock's buttons are not under the box."""
    page = signed_in
    document = make_audiobook(page, live)
    wait_for_seek(page)
    heights = """() => [...document.querySelectorAll('input[type=range]')]
        .map((slider) => slider.getBoundingClientRect())
        .filter((box) => box.width > 0)
        .map((box) => box.height)"""
    assert page.evaluate(heights), "the player has its timeline"
    assert all(height >= 24 for height in page.evaluate(heights)), page.evaluate(heights)
    looks = page.evaluate(
        """() => {
            const box = (id) => document.getElementById(id).getBoundingClientRect();
            const [line, dock, play] = [box('timeline'), box('dock'), box('play')];
            return {x: line.x, width: line.width, middle: line.y + line.height / 2,
                    edge: dock.top, bottom: line.bottom, play: play.top};
        }"""
    )
    assert abs(looks["middle"] - looks["edge"]) <= 1, f"the track left the dock's edge: {looks}"
    assert looks["bottom"] <= looks["play"], f"the timeline covers the play button: {looks}"
    length = float(page.locator("#timeline").get_attribute("max") or 0)
    for share, off in ((0.5, -10), (0.25, 10)):
        page.mouse.click(looks["x"] + looks["width"] * share, looks["middle"] + off)
        page.wait_for_function(
            "(to) => Math.abs(Number(document.getElementById('timeline').value) - to) < to / 5",
            arg=length * share,
        )
    page.locator("#play").click()
    page.wait_for_function("() => !document.getElementById('audio').paused")
    page.locator("#play").click()
    for path in (f"/documents/{document}", "/settings"):
        page.goto(live.url + path)
        assert page.evaluate(heights), f"{path} has a speed slider"
        assert all(height >= 24 for height in page.evaluate(heights)), path


def test_every_checkbox_and_switch_is_a_target_24_px_high(signed_in: Page, live: Live) -> None:
    """#1611 (WCAG 2.2, SC 2.5.8): a checkbox is drawn 18 px high and a switch 20 px, and
    their label rows were 19 to 23 px, so each leaned on the criterion's spacing exception,
    which "Keep the audiobook files" in a library row's remove form did not meet. A control
    and its label are one target: that target is 24 px high and wide on every page, and what
    is drawn keeps its size. axe does not report it."""
    page = signed_in
    document = make_audiobook(page, live)
    targets = """() => [...document.querySelectorAll('input[type=checkbox]')]
        .filter((input) => input.getBoundingClientRect().width > 0)
        .map((input) => {
            const label = input.closest('label')
                || document.querySelector(`label[for="${CSS.escape(input.id)}"]`);
            const boxes = [input, label].filter(Boolean).map((e) => e.getBoundingClientRect());
            const [top, bottom] = [Math.min(...boxes.map((b) => b.top)),
                                   Math.max(...boxes.map((b) => b.bottom))];
            const [left, right] = [Math.min(...boxes.map((b) => b.left)),
                                   Math.max(...boxes.map((b) => b.right))];
            return {id: input.id, labelled: Boolean(label), switch: input.matches('.switch'),
                    drawn: [boxes[0].width, boxes[0].height],
                    width: right - left, height: bottom - top};
        })"""

    def measured(path: str, least: int) -> list[dict[str, Any]]:
        found = page.evaluate(targets)
        assert len(found) >= least, f"{path}: {found}"
        for target in found:
            assert target["labelled"], f"{path}: {target}"
            assert target["height"] >= 24, f"{path}: {target}"
            assert target["width"] >= 24, f"{path}: {target}"
            drawn = [36, 20] if target["switch"] else [18, 18]
            assert target["drawn"] == drawn, f"{path}: {target}"
        return found

    open_side_panel(page)  # closed until P or its button (#2302)
    measured("listen", 0)
    page.goto(f"{live.url}/documents/{document}")
    found = measured("prepare", 4)  # the chapters, the kinds of change, the subtitles
    assert {"subtitles"} <= {target["id"] for target in found}
    page.goto(f"{live.url}/settings")
    measured("settings", 4)
    page.goto(live.url)
    page.locator("details.remove summary").first.click()
    keep = page.locator(f"#remove-keep-{document}")
    expect(keep).to_be_visible()
    measured("library", 1)
    # the label is part of the target: a click on its words toggles the box
    was = keep.is_checked()
    page.get_by_text("Keep the audiobook files").first.click()
    assert keep.is_checked() != was
