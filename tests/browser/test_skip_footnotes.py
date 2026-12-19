"""Skip footnotes on the Listen page (#2307, spec #2294 decisions 3, 11, 13, 20 and 24).

With the switch in the footnote strip's head on, or after the key S, the voice says a note's
hint ("Footnote a.") and the player goes on after the note's text: while the time lies
between the hint's end and the end of the note's last text chunk, it moves to that end, so
the pause after the note is kept and no sentence of the note's text is marked. The audio
files are never changed. Here and not in test_player.py, because the footnote documents and
their helpers live in test_footnote_strip.py, which imports test_player.py.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Page, Route, expect
from test_focus import nobody_focused
from test_footnote_strip import (
    NOTED,
    chunks_of,
    notes_of,
    open_notes,
    strip_minimised,
    unfound_note,
)
from test_player import paused

from conftest import Live, check_axe

# the note at the first chapter's end is read last in it; the next chapter follows
CHAPTER_END = (
    b"# One\n\nIt ends here.[^a]\n\n[^a]: A closing note.\n\n"
    b"# Two\n\nThe second begins. And goes on.\n"
)

# every element the highlight marks, in order; every seek, as [file time, file]; and the
# voice's time on the book's timeline at every frame and every `timeupdate` while it plays
WATCH = """() => {
    window.marks = [];
    window.seeks = [];
    window.times = [];
    new MutationObserver((records) => {
        for (const record of records) {
            const element = record.target;
            if (element.classList.contains('now') && !/\\bnow\\b/.test(record.oldValue || '')) {
                window.marks.push(element.id);
            }
        }
    }).observe(document.getElementById('text'),
        {subtree: true, attributes: true, attributeFilter: ['class'], attributeOldValue: true});
    const audio = document.getElementById('audio');
    audio.addEventListener('seeking',
        () => window.seeks.push([audio.currentTime, audio.getAttribute('src')]));
    const data = JSON.parse(document.getElementById('player-data').textContent);
    const time = () => {
        const file = decodeURIComponent(audio.getAttribute('src').split('/').pop());
        return audio.currentTime + data.chapters.find((c) => c.file === file).offset;
    };
    audio.addEventListener('timeupdate', () => { if (!audio.paused) window.times.push(time()); });
    const frame = window.requestAnimationFrame.bind(window);
    const sample = () => {
        if (!audio.paused) window.times.push(time());
        frame(sample);
    };
    frame(sample);
}"""


def watch(page: Page) -> None:
    page.evaluate(WATCH)


def marks(page: Page) -> list[str]:
    found: list[str] = page.evaluate("() => window.marks")
    return found


def book_seeks(page: Page) -> list[float]:
    """Each seek since `watch`, on the book's timeline."""
    found: list[float] = page.evaluate(
        """() => {
            const data = JSON.parse(document.getElementById('player-data').textContent);
            return window.seeks.map(([time, src]) => {
                const file = decodeURIComponent(src.split('/').pop());
                const chapter = data.chapters.find((c) => c.file === file);
                return time + chapter.offset;
            });
        }"""
    )
    return found


def skipped(note: dict[str, Any]) -> range:
    """The chunks of a note's text the skip passes: all but one the hint shares."""
    return range(note["first"] + 1 if note["shared"] else note["first"], note["last"] + 1)


def text_elements(page: Page, note: dict[str, Any]) -> set[str]:
    """The sentences of a note's text but the one holding its hint: the hint is a piece of
    the note's first sentence, which is marked while the hint is read."""
    chunks = chunks_of(page)
    hint = chunks[note["hint"]][3] if note["hint"] is not None else None
    return {chunks[n][3] for n in skipped(note)} - {hint}


def assert_skipped(page: Page, note: dict[str, Any], late: float = 0.1) -> None:
    """The voice never stood in the note's skipped text, but for `late` seconds after its
    start (a frame, or a `timeupdate` while hidden), nor were its sentences marked; the
    player moved to the end of its last chunk, so the pause after it stays."""
    chunks = chunks_of(page)
    start, end = chunks[skipped(note)[0]][0] + late, chunks[note["last"]][1] - 0.01
    inside = [t for t in page.evaluate("() => window.times") if start <= t < end]
    assert not inside, (note, start, end, inside)
    assert not text_elements(page, note) & set(marks(page)), (note, marks(page))
    target = chunks[note["last"]][1]
    assert any(abs(at - target) < 0.002 for at in book_seeks(page)), (note, target)
    assert chunks[note["last"] + 1][0] - target > 0.1  # a pause follows, and is kept


def assert_played(page: Page, note: dict[str, Any]) -> None:
    """The voice read the note's text."""
    chunks = chunks_of(page)
    start, end = chunks[note["first"]][0], chunks[note["last"]][1]
    assert any(start + 0.1 <= t < end for t in page.evaluate("() => window.times")), note


def skip_switch(page: Page) -> Any:
    return page.get_by_role("switch", name="Skip footnotes")


# the voice's time on the book's timeline
BOOK_TIME = """() => {
    const data = JSON.parse(document.getElementById('player-data').textContent);
    const audio = document.getElementById('audio');
    const file = decodeURIComponent(audio.getAttribute('src').split('/').pop());
    return audio.currentTime + data.chapters.find((c) => c.file === file).offset;
}"""


def book_time(page: Page) -> float:
    found: float = page.evaluate(BOOK_TIME)
    return found


def mark_of(page: Page, words: str) -> str:
    return str(page.locator("#text .s", has_text=words).first.get_attribute("id"))


def wait_marked(page: Page, element: str, timeout: float = 60_000) -> None:
    page.wait_for_function("(id) => window.marks.includes(id)", arg=element, timeout=timeout)


def test_the_switch_and_key_s_turn_skipping_on_and_off_and_say_so(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decisions 11 and 20: off by default; the status line says the new state, in
    English and German; axe passes in light, dark and German at 1024 and 1440 px."""
    page = signed_in
    open_notes(page, live, tmp_path)
    switch = skip_switch(page)
    expect(switch).to_be_visible()
    expect(switch).to_be_enabled()
    expect(switch).not_to_be_checked()
    expect(switch).to_have_attribute("aria-keyshortcuts", "S")
    assert page.evaluate(
        "() => document.querySelector('#footnotes .strip-head').contains("
        "document.getElementById('skip-notes'))"
    )
    message = page.locator("#message")
    nobody_focused(page)
    page.keyboard.press("s")
    expect(switch).to_be_checked()
    expect(message).to_have_text("Skip footnotes is on: each note's hint is read, not its text.")
    page.keyboard.press("S")
    expect(switch).not_to_be_checked()
    expect(message).to_have_text("Skip footnotes is off: notes are read in full.")
    switch.click()
    expect(switch).to_be_checked()
    expect(message).to_have_text("Skip footnotes is on: each note's hint is read, not its text.")
    for width in (1024, 1440):
        page.set_viewport_size({"width": width, "height": 800})
        check_axe(page, f"listen with Skip footnotes on, {width} px")
    page.set_extra_http_headers({"Accept-Language": "de"})
    page.reload()
    expect(page.locator("#timeline")).to_be_enabled()
    german = page.get_by_role("switch", name="Fußnoten überspringen")
    expect(german).to_be_checked()  # kept from the English page (#2308)
    nobody_focused(page)
    page.keyboard.press("s")
    expect(german).not_to_be_checked()
    expect(message).to_have_text("Fußnoten überspringen ist aus: Fußnoten werden ganz gelesen.")
    page.keyboard.press("s")
    expect(german).to_be_checked()
    expect(message).to_have_text(
        "Fußnoten überspringen ist an: von jeder Fußnote wird der Hinweis gelesen, nicht ihr Text."
    )
    for width in (1024, 1440):
        page.set_viewport_size({"width": width, "height": 800})
        check_axe(page, f"listen with Fußnoten überspringen on, {width} px")
    page.set_extra_http_headers({})
    assert not live.outside


def test_the_hint_is_heard_and_each_note_s_text_skipped_with_the_pause_after_it_kept(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decisions 11 and 13: "It holds." holds two notes; each hint is heard and each
    text skipped, and the player moves to the end of the note's last chunk, not to the next
    sentence's start, so the pause after the note stays."""
    page = signed_in
    open_notes(page, live, tmp_path)
    a, b, c = notes_of(page)
    chunks = chunks_of(page)
    skip_switch(page).click()
    watch(page)
    page.locator("#text .s", has_text="It works.").click()
    done = mark_of(page, "Done.")
    wait_marked(page, done)
    page.locator("#play").click()
    seen = marks(page)
    for note in (a, b, c):
        assert chunks[note["hint"]][3] in seen, (note, seen)
        assert_skipped(page, note)
    holds = mark_of(page, "It holds.")
    assert seen.index(chunks[a["hint"]][3]) < seen.index(holds) < seen.index(done)
    assert seen.index(chunks[b["hint"]][3]) < seen.index(chunks[c["hint"]][3])
    assert not live.outside


@pytest.mark.quarantined(
    issue=2526,
    reason="WebKit on macOS: the voice's time stands still at 3.5 s while it plays",
    platform="darwin",
    browser="webkit",
)
def test_the_skip_happens_while_the_page_is_hidden(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """A hidden window draws no frames: the audio's own `timeupdate` still skips. The test
    stops the frames as a hidden window does and says the page is hidden."""
    page = signed_in
    open_notes(page, live, tmp_path)
    a, b, c = notes_of(page)
    chunks = chunks_of(page)
    skip_switch(page).click()
    page.locator("#text .s", has_text="It works.").click()
    # playing first: a press while the file still loads is no pause (#2518)
    expect(page.locator("#play")).to_have_attribute("aria-label", "Pause")
    page.locator("#play").click()
    expect(page.locator("#play")).to_have_attribute("aria-label", "Play")
    watch(page)
    page.evaluate(
        """() => {
            window.requestAnimationFrame = () => 0;
            Object.defineProperty(document, 'visibilityState', {get: () => 'hidden'});
            Object.defineProperty(document, 'hidden', {get: () => true});
            document.dispatchEvent(new Event('visibilitychange'));
            document.getElementById('audio').play();
        }"""
    )
    page.wait_for_function(
        "(done) => window.times.some((t) => t > done)",
        arg=chunks[c["last"] + 1][0] + 0.1,
        timeout=60_000,
        polling=100,  # ms: polled by the frames, stopped here, it would look once and hang
    )
    page.evaluate("() => document.getElementById('audio').pause()")
    for note in (a, b, c):
        assert_skipped(page, note, late=0.3)  # one `timeupdate` apart, about 0.25 s
    assert not live.outside


def test_switching_on_during_a_note_jumps_at_once_and_off_lets_the_next_play_in_full(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 11; and a click on a note's own sentence plays that note in full (a
    decision of #2307) and returns to the listener's place (#2315), and the next notes are
    skipped again."""
    page = signed_in
    open_notes(page, live, tmp_path)
    a, b, c = notes_of(page)
    chunks = chunks_of(page)
    # paused inside the first note's text: S moves to its end and marks its hint
    page.locator("#text .s", has_text="It works.").click()
    # playing first: a press while the file still loads is no pause
    expect(page.locator("#play")).to_have_attribute("aria-label", "Pause")
    page.locator("#play").click()
    expect(page.locator("#play")).to_have_attribute("aria-label", "Play")
    inside = chunks[a["first"]][0] + 0.05
    page.evaluate(
        """(time) => {
            const line = document.getElementById('timeline');
            line.value = String(time);
            line.dispatchEvent(new Event('change'));
        }""",
        inside,
    )
    expect(page.locator(f"#{chunks[a['first']][3]}")).to_have_class(re.compile(r"\bnow\b"))
    # WebKit may still seek there, or wait for the seek before (#720), and S then moves once
    # those are done: a moment later, as it should, but after the check below (#2518)
    page.wait_for_function(
        f"""(time) => !document.getElementById('audio').seeking
            && Math.abs(({BOOK_TIME})() - time) < 0.002""",
        arg=inside,
    )
    nobody_focused(page)
    page.keyboard.press("s")
    page.wait_for_function(
        "(id) => document.getElementById(id).classList.contains('now')",
        arg=chunks[a["hint"]][3],
    )
    assert abs(book_time(page) - chunks[a["last"]][1]) < 0.002
    assert paused(page)
    # off again: the next notes play in full
    page.keyboard.press("s")
    watch(page)
    page.locator("#text .s", has_text="It holds.").click()
    wait_marked(page, mark_of(page, "Done."))
    page.locator("#play").click()
    for note in (b, c):
        assert_played(page, note)
    assert text_elements(page, b) <= set(marks(page))
    # on, and a click on the first note's own sentence plays it; the next ones are skipped.
    # The text shows the note's sentence while the strip is minimised (#2311, spec #2294
    # decision 15)
    page.keyboard.press("s")
    page.locator("#footnotes .area-minimise").click()
    watch(page)
    page.locator(f"#{chunks[a['first']][3]}").click()
    wait_marked(page, mark_of(page, "Done."))  # the listener's place: the last pause
    page.locator("#text .s", has_text="It holds.").click()
    wait_marked(page, mark_of(page, "Then the text goes on, paragraph 0,"))
    page.locator("#play").click()
    assert_played(page, a)
    assert_skipped(page, b)
    assert_skipped(page, c)
    assert not live.outside


def shared_hint(route: Route) -> None:
    """The Listen page with the second note's hint read together with its first sentence,
    as an audiobook made before the hint was its own sentence (#2305) reads it."""
    answer = route.fetch()
    page = answer.text()
    found = re.search(r'(<script id="player-data" type="application/json">)(.*?)(</script>)', page)
    assert found is not None
    data = json.loads(found[2])
    note = data["notes"][1]
    note["hint"] = note["first"]
    note["shared"] = True
    block = json.dumps(data).replace("</", "<\\/")
    route.fulfill(response=answer, body=page[: found.start(2)] + block + page[found.end(2) :])


def test_a_chunk_shared_by_the_hint_and_the_first_sentence_is_played(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 3: "Second note." shares the hint's chunk and is heard; "With two
    sentences." is skipped."""
    page = signed_in
    open_notes(page, live, tmp_path)
    page.route(re.compile(r".*/listen$"), shared_hint)
    page.reload()
    expect(page.locator("#timeline")).to_be_enabled()
    _a, b, _c = notes_of(page)
    assert b["shared"]
    assert b["hint"] == b["first"] < b["last"]
    chunks = chunks_of(page)
    skip_switch(page).click()
    watch(page)
    page.locator("#text .s", has_text="It holds.").click()
    wait_marked(page, mark_of(page, "Done."))
    page.locator("#play").click()
    assert chunks[b["first"]][3] in marks(page)
    times = page.evaluate("() => window.times")
    assert any(chunks[b["first"]][0] + 0.1 <= t < chunks[b["first"]][1] for t in times)
    assert_skipped(page, b)
    page.unroute(re.compile(r".*/listen$"))
    assert not live.outside


def test_a_note_whose_mark_was_not_found_at_the_book_s_end_is_skipped_and_the_audio_ends(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 13: the note read where it is printed, as an audiobook made before
    #213 reads every note, is skipped the same way; it is the book's last, so the audio ends
    and the position stays at the end."""
    page = signed_in
    open_notes(page, live, tmp_path, "unfound.pdf", unfound_note())
    (only,) = notes_of(page)
    chunks = chunks_of(page)
    skip_switch(page).click()
    watch(page)
    page.locator(f"#{chunks[only['hint'] - 1][3]}").click()
    page.wait_for_function("() => document.getElementById('audio').ended", timeout=60_000)
    assert chunks[only["hint"]][3] in marks(page)
    # the book's end: no chunk follows, so no pause after it to keep
    chunks = chunks_of(page)
    assert only["last"] == len(chunks) - 1
    start = chunks[skipped(only)[0]][0] + 0.1
    assert not [t for t in page.evaluate("() => window.times") if start <= t < chunks[-1][1] - 0.01]
    assert any(abs(at - chunks[-1][1]) < 0.002 for at in book_seeks(page))
    expect(page.locator("#play")).to_have_attribute("aria-label", "Play")
    assert book_time(page) >= chunks[only["last"]][1] - 0.002
    assert not live.outside


def test_a_note_at_a_chapter_s_end_goes_on_with_the_next_chapter(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    open_notes(page, live, tmp_path, "chapters.md", CHAPTER_END)
    (only,) = notes_of(page)
    chunks = chunks_of(page)
    assert chunks[only["last"]][2] == 0
    assert chunks[only["last"] + 1][2] == 1
    skip_switch(page).click()
    watch(page)
    page.locator("#text .s", has_text="It ends here.").click()
    wait_marked(page, mark_of(page, "The second begins."))
    page.locator("#play").click()
    assert chunks[only["hint"]][3] in marks(page)
    assert_skipped(page, only)
    expect(page.locator("#now")).to_contain_text("Chapter 2 of 2")
    assert not live.outside


def test_key_s_and_skipping_work_in_focus_listening(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 24: Focus has no strip; S is the way there."""
    page = signed_in
    open_notes(page, live, tmp_path)
    a, b, c = notes_of(page)
    page.locator("#text .s", has_text="It works.").click()
    page.locator("#play").click()
    expect(page.locator("#play")).to_have_attribute("aria-label", "Play")
    nobody_focused(page)
    page.keyboard.press("f")
    expect(page.locator("#focus-view")).to_be_visible()
    expect(page.locator(".focus-foot")).to_contain_text("Skip footnotes")
    page.keyboard.press("s")
    expect(page.locator("#message")).to_be_visible()
    expect(page.locator("#message")).to_have_text(
        "Skip footnotes is on: each note's hint is read, not its text."
    )
    watch(page)
    page.keyboard.press(" ")
    wait_marked(page, mark_of(page, "Done."))
    page.keyboard.press(" ")
    for note in (a, b, c):
        assert_skipped(page, note)
    assert not live.outside


def test_s_follows_the_single_keys_guards_and_is_listed(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 20: S does nothing while the person types, while a dialog is open, with
    ⌘, Ctrl or Alt held, or with the keys switched off; the ? sheet and the Settings keys
    hint list it, in English and German."""
    page = signed_in
    open_notes(page, live, tmp_path, data=NOTED)
    switch = skip_switch(page)
    for held in ("Control+s", "Alt+s", "Meta+s"):
        nobody_focused(page)
        page.keyboard.press(held)
    page.locator("#speed").click()
    page.locator("#speed-exact").focus()
    page.keyboard.press("s")
    page.keyboard.press("Escape")
    nobody_focused(page)
    page.keyboard.press("?")
    sheet = page.locator("#keys")
    expect(sheet).to_be_visible()
    row = sheet.locator("dl > div", has=page.locator("dt", has_text="Skip footnotes"))
    expect(row.locator("dd")).to_have_text("S")
    page.keyboard.press("s")
    page.keyboard.press("Escape")
    expect(sheet).to_be_hidden()
    expect(switch).not_to_be_checked()
    listen = page.url.removeprefix(live.url)
    page.goto(f"{live.url}/appearance?keys=off&back={listen}")
    expect(page.locator("html")).to_have_attribute("data-keys", "off")
    expect(switch).not_to_have_attribute("aria-keyshortcuts", re.compile("."))
    nobody_focused(page)
    page.keyboard.press("s")
    page.wait_for_timeout(200)
    expect(switch).not_to_be_checked()
    page.goto(f"{live.url}/appearance?keys=on&back={listen}")
    expect(page.locator("html")).not_to_have_attribute("data-keys", "off")
    for language, said, hint in (
        ("en", "Skip footnotes on or off", "Space, F, P, S, N, Q, C and M"),
        ("de", "Fußnoten überspringen an oder aus", "Leertaste, F, P, S, N, Q, C und M"),
    ):
        page.set_extra_http_headers({"Accept-Language": language})
        page.goto(live.url + "/settings")
        expect(page.locator("#settings-keys-hint")).to_contain_text(hint)
        expect(page.locator("#keys dt", has_text=said)).to_have_count(1)
    page.set_extra_http_headers({})
    assert not live.outside


def test_the_minimised_strip_s_bar_carries_the_switch_and_skipping_works_the_same(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#2310, spec decision 11: the bar keeps the strip's one switch in view, so it is in
    step with the head's whatever the switch or S changed, and the skip goes on while the
    strip is minimised."""
    page = signed_in
    open_notes(page, live, tmp_path)
    a, b, c = notes_of(page)
    page.locator("#footnotes .area-minimise").click()
    assert strip_minimised(page)
    switch = skip_switch(page)
    expect(switch).to_have_count(1)
    expect(switch).to_be_visible()
    expect(switch).to_be_enabled()
    switch.click()
    expect(switch).to_be_checked()
    expect(page.locator("#message")).to_have_text(
        "Skip footnotes is on: each note's hint is read, not its text."
    )
    nobody_focused(page)
    page.keyboard.press("s")
    expect(switch).not_to_be_checked()
    page.keyboard.press("s")
    expect(switch).to_be_checked()
    page.locator("#footnotes .area-restore").click()
    expect(switch).to_be_checked()  # the head's, the same switch
    page.locator("#footnotes .area-minimise").click()
    watch(page)
    page.locator("#text .s", has_text="It works.").click()
    done = mark_of(page, "Done.")
    wait_marked(page, done)
    page.locator("#play").click()
    assert strip_minimised(page)
    for note in (a, b, c):
        assert_skipped(page, note)
    assert not live.outside


@pytest.mark.parametrize("key", ["m", "q", "n", "c"])
def test_a_capture_just_after_a_skipped_note_takes_the_sentence_heard_before_it(
    signed_in: Page, live: Live, tmp_path: Path, key: str
) -> None:
    """#2462: within 1.2 s of a new sentence a capture key takes the one that just ended
    (#480); after a skipped note that is the last sentence read from the text before the
    note, never the note's unheard text nor the note's first sentence, which holds the hint."""
    page = signed_in
    open_notes(page, live, tmp_path)
    skip_switch(page).click()
    nobody_focused(page)
    watch(page)
    page.locator("#text .s", has_text="It works.").click()
    wait_marked(page, mark_of(page, "It holds."))
    page.keyboard.press(key)
    if key in "nc":
        quote = page.locator("#capture-composer blockquote")
    else:
        quote = page.locator("#capture-list > li blockquote")
        page.locator("#play").click()
    expect(quote).to_have_text(re.compile(r"^It works\.\S*$"))
    assert not live.outside
