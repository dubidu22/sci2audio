"""The sentence being read is shown, marked and in the middle of the window (#2624).

The book is as long as a real one: every chapter stands several times higher than the 1200 px
the stylesheet lets the browser guess for a chapter it has not laid out (`content-visibility`),
which is what put the page and the bar into another chapter's text. What is judged is what is
seen: the element under a point of the window, not the box a sentence says it has.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from playwright.sync_api import Page, expect
from test_figures_pane import move_to
from test_follow_voice import (
    chapter_starts,
    marked,
    open_book,
    player_data,
    settle,
    wait_marked,
    wheel_over,
)

from conftest import Live, at_rest
from sci2audio.web.i18n import SCROLL_COOKIE

SIZE = {"width": 1280, "height": 800}
CHAPTERS = 11
PARAGRAPHS = 45


def long_book(chapters: int = CHAPTERS, paragraphs: int = PARAGRAPHS) -> bytes:
    parts = []
    for c in range(1, chapters + 1):
        parts.append(f"# Chapter {c}\n\n")
        for k in range(1, paragraphs + 1):
            parts.append(
                f"Paragraph {k} of chapter {c} opens here. It goes on with a second sentence "
                "that is long enough to fill more than one line of the text column on any "
                f"window this page is read in. A third one ends paragraph {k}.\n\n"
            )
    return "".join(parts).encode()


# What is seen of the sentence being read, by asking the window which element stands at a
# point: `words` whether the sentence itself is drawn at its first line, `beside` the chapter
# whose text stands right of the bar's middle, `middle` how far the sentence's middle is from
# the middle of the free height above the dock (and the strip, pinned above it).
SEEN = """() => {
    const now = document.querySelector('#text .now');
    const bar = document.getElementById('now-bar');
    const dock = document.getElementById('dock').getBoundingClientRect().top;
    const strip = document.getElementById('footnotes');
    const foot = strip?.classList.contains('pinned')
        ? Math.min(dock, strip.getBoundingClientRect().top) : dock;
    if (!now) return null;
    const lines = [...now.getClientRects()].filter((r) => r.width && r.height);
    const first = lines[0];
    const at = first && document.elementFromPoint(first.left + 4, first.top + first.height / 2);
    const mark = bar.getBoundingClientRect();
    const chapterOf = (e) => {
        const all = [...document.querySelectorAll('.sheet-chapter')];
        return all.indexOf(e?.closest?.('.sheet-chapter') ?? null);
    };
    const column = document.getElementById('text').getBoundingClientRect();
    let beside = null;
    let own = false;
    for (let x = column.left + 2; x < column.right; x += 8) {
        const there = document.elementFromPoint(x, mark.top + mark.height / 2);
        // the bar's middle may lie between two lines, where no sentence is
        for (const line of lines) {
            const y = Math.min(line.top + line.height / 2, mark.bottom);
            if (y >= mark.top && now.contains(document.elementFromPoint(x, y))) own = true;
        }
        if (beside === null && chapterOf(there) >= 0) beside = chapterOf(there);
    }
    const box = now.getBoundingClientRect();
    return {
        id: now.id, chapter: chapterOf(now),
        words: Boolean(at && now.contains(at)),
        bar: !bar.hidden, barTop: mark.top, beside, own,
        middle: box.top + box.height / 2 - foot / 2, top: box.top, height: box.height, foot,
        fill: getComputedStyle(now).backgroundColor, scrollY,
        most: document.documentElement.scrollHeight - innerHeight,
    };
}"""

# a line of the text: the page may stand a line off the middle to stay calm
NEAR = 40


def seen(page: Page) -> dict[str, Any]:
    found: dict[str, Any] = page.evaluate(SEEN)
    assert found, "no sentence is marked"
    return found


def stands_in_the_middle(found: dict[str, Any]) -> None:
    assert found["words"], found
    assert found["bar"], found
    assert found["own"], found
    assert found["beside"] == found["chapter"], found
    assert found["fill"] not in ("rgba(0, 0, 0, 0)", "transparent"), found
    assert abs(found["middle"]) <= NEAR, found


def assert_middle(page: Page) -> dict[str, Any]:
    """The words of the sentence being read are drawn, with its bar, in the middle."""
    found = seen(page)
    stands_in_the_middle(found)
    return found


def hold(page: Page) -> None:
    """Pause a voice that is playing, and let the page come to rest: while it plays, a slow
    machine never sees the page at rest between two sentences."""
    page.wait_for_function("() => !document.getElementById('audio').paused")
    page.locator("#play").click()
    page.wait_for_function("() => document.getElementById('audio').paused")
    settle(page)


# every frame's sentence and the page's place, while something plays
RECORD = """() => {
    window.frames_seen = [];
    const step = () => {
        const id = document.querySelector('#text .now')?.id ?? null;
        const last = window.frames_seen.at(-1);
        if (!last || last[0] !== id || last[1] !== scrollY) window.frames_seen.push([id, scrollY]);
        requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
}"""


def recorded(page: Page, sentences: int) -> list[Any]:
    """What was recorded once this many sentences were read."""
    page.wait_for_function(
        "(n) => new Set(window.frames_seen.map((each) => each[0])).size >= n",
        arg=sentences,
        timeout=60_000,
    )
    found: list[Any] = page.evaluate("() => window.frames_seen")
    return found


def is_paused(page: Page) -> bool:
    return bool(page.evaluate("() => document.getElementById('audio').paused"))


def deep_in(page: Page, chapter: int) -> float:
    """A time four fifths into chapter `chapter` (counted from 0)."""
    starts = chapter_starts(page)
    return starts[chapter] + 0.8 * (starts[chapter + 1] - starts[chapter])


def saved_deep_in_chapter_8(page: Page, live: Live, tmp_path: Path) -> str:
    """Leave the book deep in chapter 8, and give the sentence the position is in."""
    open_book(page, live, tmp_path, long_book(), per_character=600, size=SIZE)
    before = marked(page)
    with page.expect_response(re.compile(r"/position$")):
        move_to(page, deep_in(page, 7))
    wait_marked(page, before)
    left = marked(page)
    assert left
    page.goto(f"{live.url}/")
    at_rest(page)
    return left


def test_continue_shows_the_sentence_in_the_middle_and_plays(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    saved_deep_in_chapter_8(page, live, tmp_path)
    page.locator("#shelf-continue").click()
    page.wait_for_url(re.compile(r"/listen"))
    wait_marked(page, None)
    page.wait_for_function("() => document.getElementById('audio').currentTime > 0")
    hold(page)  # it was playing
    assert assert_middle(page)["chapter"] == 7


# a browser that does not let a page start sound by itself
REFUSES = """() => {
    HTMLMediaElement.prototype.play = function () {
        return Promise.reject(new DOMException('no gesture', 'NotAllowedError'));
    };
}"""


def test_a_refused_start_leaves_the_page_paused_at_the_place_on_play(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    left = saved_deep_in_chapter_8(page, live, tmp_path)
    page.add_init_script(f"({REFUSES})()")
    page.locator("#shelf-continue").click()
    page.wait_for_url(re.compile(r"/listen"))
    wait_marked(page, None)
    settle(page)
    found = assert_middle(page)
    assert found["id"] == left
    assert is_paused(page)
    play = page.get_by_role("button", name="Play", exact=True)
    expect(play).to_be_focused()
    expect(page.locator("#message.error")).to_have_count(0)


def scroll_away(page: Page) -> None:
    """Scroll by hand to the start of the book, thousands of pixels off."""
    for _ in range(12):
        wheel_over(page, "#text", -6000)
    settle(page)
    assert page.evaluate("() => scrollY") < 3000
    expect(page.locator("#back-to-reading")).to_be_visible()


def test_no_bar_or_flag_stands_in_another_chapter_and_every_way_back_ends_in_the_middle(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    saved_deep_in_chapter_8(page, live, tmp_path)
    page.locator("#shelf-continue").click()
    page.wait_for_url(re.compile(r"/listen"))
    wait_marked(page, None)
    hold(page)
    page.keyboard.press("q")
    expect(page.locator("#capture-flags .flag")).to_have_count(1)
    scroll_away(page)
    # every element that marks a sentence and is drawn stands beside that sentence's chapter
    wrong = """() => {
        const chapters = [...document.querySelectorAll('.sheet-chapter')];
        const now = document.querySelector('#text .now');
        const marks = [[document.getElementById('now-bar'), now]];
        for (const flag of document.querySelectorAll('#capture-flags .flag')) {
            marks.push([flag, document.getElementById(flag.dataset.for)]);
        }
        return marks.filter(([mark, sentence]) => {
            if (mark.hidden) return false;
            const at = mark.getBoundingClientRect();
            const own = sentence.closest('.sheet-chapter').getBoundingClientRect();
            return at.top < own.top - 1 || at.bottom > own.bottom + 1;
        }).length;
    }"""
    for _ in range(9):  # down the book by hand, a chapter at a time
        assert page.evaluate(wrong) == 0
        wheel_over(page, "#text", 4500)
        settle(page, 8)
    scroll_away(page)
    page.locator("#play").click()
    hold(page)
    assert_middle(page)
    expect(page.locator("#back-to-reading")).to_be_hidden()
    scroll_away(page)
    page.locator("#back-to-reading").click()
    settle(page)
    assert_middle(page)
    scroll_away(page)
    page.evaluate("() => document.querySelectorAll('.chapter-button')[8].click()")
    page.wait_for_function(
        "() => document.querySelectorAll('.sheet-chapter')[8].querySelector('.now')"
    )
    hold(page)
    assert assert_middle(page)["chapter"] == 8
    scroll_away(page)
    move_to(page, deep_in(page, 4))
    settle(page)
    assert assert_middle(page)["chapter"] == 4


# what is seen and what the voice reads, ten times a second while it plays: of each sentence
# the last look is kept, so its scroll has ended on a machine of any speed
WATCH = """() => {
    const look = LOOK;
    const d = JSON.parse(document.getElementById('player-data').textContent);
    const a = document.getElementById('audio');
    window.looks = new Map();
    setInterval(() => {
        if (a.paused || a.seeking || a.readyState < 2) return;
        const c = d.chapters.findIndex((each) => a.src.endsWith(encodeURIComponent(each.file)));
        const time = a.currentTime + d.chapters[c].offset;
        const at = (t) => d.chunks.filter((each) => each[0] <= t).at(-1)?.[3];
        const found = look();
        // the mark moves with the frame after the voice
        if (found) window.looks.set(found.id, {...found, voice: [at(time - 0.2), at(time + 0.02)]});
    }, 100);
}"""


def test_ten_sentences_across_a_chapter_s_end_stay_in_the_middle(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, long_book(4, 20), per_character=800, size=SIZE)
    chunks = player_data(page, "chunks")
    last = max(n for n, chunk in enumerate(chunks) if chunk[2] == 1)
    before = marked(page)
    move_to(page, chunks[last - 4][0] + 0.01)
    wait_marked(page, before)
    page.evaluate(WATCH.replace("LOOK", SEEN))
    page.locator("#play").click()
    # the audio of a busy machine's browser runs slower than the clock
    page.wait_for_function("() => window.looks.size > 10", timeout=300_000)
    looks = page.evaluate("() => [...window.looks.values()]")[:10]
    for found in looks:
        stands_in_the_middle(found)
        assert found["id"] in found["voice"], found
    assert {found["chapter"] for found in looks} == {1, 2}


def test_short_sentences_on_one_line_leave_the_page_still(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    short = "It ran. It fell. It rose. It stood. It sat. It lay.\n\n"
    book = ("# One\n\n" + "A line before.\n\n" * 30 + short + "A line after.\n\n" * 30).encode()
    open_book(page, live, tmp_path, book, per_character=1500, size=SIZE)
    first = page.locator("#text .s", has_text="It ran.")
    first.click()
    hold(page)
    page.evaluate(RECORD)
    page.locator("#play").click()
    ids = [
        page.locator("#text .s", has_text=f"It {w}.").get_attribute("id")
        for w in ("fell", "rose", "stood")
    ]
    found = recorded(page, 6)
    assert set(ids) <= {each[0] for each in found}, found
    assert len({each[1] for each in found if each[0] in ids}) == 1, found


def test_switched_off_the_page_keeps_still_while_playing_and_a_jump_shows_its_place(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, long_book(6, 20), per_character=100, size=SIZE)
    page.context.add_cookies([{"name": SCROLL_COOKIE, "value": "off", "url": live.url}])
    page.reload()
    at_rest(page)
    move_to(page, deep_in(page, 3))
    settle(page)
    assert assert_middle(page)["chapter"] == 3
    page.evaluate(RECORD)
    page.locator("#play").click()
    found = recorded(page, 7)
    assert len({each[1] for each in found}) == 1, found
    wheel_over(page, "#text", 300)
    settle(page)
    expect(page.locator("#back-to-reading")).to_be_hidden()
    page.evaluate("() => document.querySelectorAll('.chapter-button')[1].click()")
    page.wait_for_function(
        "() => document.querySelectorAll('.sheet-chapter')[1].querySelector('.now')"
    )
    hold(page)
    shown = seen(page)
    assert shown["chapter"] == 1, shown
    assert abs(shown["scrollY"] - page.evaluate("() => scrollY")) < 1
    first = page.evaluate(
        "() => document.querySelectorAll('.sheet-chapter')[1].getBoundingClientRect().top"
    )
    assert 0 <= first < SIZE["height"], first  # the chapter's start is shown


def test_the_page_does_not_move_under_a_passage_being_selected(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_book(page, live, tmp_path, long_book(3, 20), per_character=100, size=SIZE)
    move_to(page, deep_in(page, 1))
    settle(page)
    page.locator("#play").click()
    column = page.locator("#text").bounding_box()
    assert column
    page.mouse.move(column["x"] + 40, 300)
    page.mouse.down()
    page.wait_for_timeout(1500)  # a move that was under way ends
    page.evaluate(RECORD)
    page.mouse.move(column["x"] + 300, 330, steps=4)
    found = recorded(page, 4)
    assert len({each[1] for each in found}) == 1, found
    was = marked(page)
    page.mouse.up()
    chosen = page.evaluate("() => getSelection().toString()")
    assert chosen
    wait_marked(page, was)
    hold(page)
    assert_middle(page)  # it follows again, and the passage stays selected
    assert page.evaluate("() => getSelection().toString()") == chosen


def test_continue_listening_pressed_on_the_page_itself_plays_on(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    saved_deep_in_chapter_8(page, live, tmp_path)
    page.locator("#shelf-continue").click()
    page.wait_for_url(re.compile(r"/listen"))
    wait_marked(page, None)
    hold(page)
    scroll_away(page)
    page.locator("#shelf-continue").click()
    hold(page)
    assert assert_middle(page)["chapter"] == 7
    assert "#" not in page.url
