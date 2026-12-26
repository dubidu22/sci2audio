"""The cue for an item skipped silently (#2340, spec #2294 decisions 5, 17, 24 and 25): the
figures pane lights up once when the voice, playing on, passes the item, and never on a move,
while the pane is minimised, in Focus listening or with the cue None. With Soft sound chosen a
quiet tone plays instead, there too (#2341). The books are real ones
whose tables were skipped silently and whose code block has its notice; they
are played for real, at three times the speed.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Page, expect
from test_figures_pane import frames, move_to, player_data, shown, wait_shown
from test_listen_growing import making
from test_player import listen_to
from test_settings import cookie

from conftest import Live, at_rest, check_axe, saving, settle
from sci2audio.app import JobSettings, save_settings
from sci2audio.textprep import Category
from sci2audio.web.i18n import SILENT_CUE_COOKIE, SOUNDS_COOKIE

BOOK = (
    b"# One\n\nSome text stands before it.\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n"
    b"This follows the table.\n\n```\nprint(1)\n```\n\nThe first chapter ends.\n\n"
    b"# Two\n\nThe second chapter holds nothing more.\n"
)
# counts the flashes of the pane and keeps what each was like: seen by the class the script
# sets and by what the stylesheet draws of it
WATCH = """() => {
    const pane = document.getElementById('figures');
    window.flashes = [];
    let on = null;
    new MutationObserver(() => {
        const cued = pane.classList.contains('cued');
        if (cued && !on) {
            const drawn = getComputedStyle(pane, '::after');
            on = { from: performance.now(), content: drawn.content, animation: drawn.animationName,
                   opacity: drawn.opacity };
            window.flashes.push(on);
        } else if (!cued && on) {
            on.lasted = performance.now() - on.from;
            on = null;
        }
    }).observe(pane, { attributes: true, attributeFilter: ['class'] });
}"""
# keeps each tone the page starts, with its pitch, its loudest, its length and where the voice
# was, and what was pressed when the page opened its audio output
HEAR = """
    window.tones = [];
    window.opened = [];
    const Real = window.AudioContext;
    window.AudioContext = class extends Real {
        constructor(...options) {
            super(...options);
            window.output = this;
            window.opened.push(window.event?.type);
        }
        createOscillator() {
            const tone = super.createOscillator();
            const heard = { peak: 0 };
            const [start, stop] = [tone.start.bind(tone), tone.stop.bind(tone)];
            tone.start = (at) => {
                heard.hz = tone.frequency.value;
                heard.from = at;
                heard.voice = document.getElementById('audio').currentTime;
                window.tones.push(heard);
                start(at);
            };
            tone.stop = (at) => { heard.lasts = at - heard.from; stop(at); };
            this.heard = heard;
            return tone;
        }
        createGain() {
            const gain = super.createGain();
            const { heard } = this;
            for (const change of ["setValueAtTime", "exponentialRampToValueAtTime",
                                  "linearRampToValueAtTime"]) {
                const made = gain.gain[change].bind(gain.gain);
                gain.gain[change] = (value, at) => {
                    heard.peak = Math.max(heard.peak, value);
                    return made(value, at);
                };
            }
            return gain;
        }
    };
"""
# holds a flash at its start, its strongest
HOLD = """() => {
    const pane = document.getElementById('figures');
    pane.classList.add('cued');
    const [fade] = pane.getAnimations({ subtree: true });
    fade.pause();
    fade.currentTime = 0;
}"""
TIME = "document.getElementById('audio').currentTime"


def skip_tables(live: Live) -> None:
    """Every audiobook made from here on skips tables and figures silently (#2329)."""
    settings = JobSettings(skipped_silently=frozenset({Category.TABLES_AND_FIGURES}))
    save_settings(settings, live.config.config_file)


def open_book(
    page: Page, live: Live, tmp_path: Path, data: bytes = BOOK
) -> list[tuple[float, int]]:
    """Opens the audiobook of `data` with its tables skipped silently, watched, at three times
    the speed, and gives each silent item's time and block."""
    skip_tables(live)
    page.set_viewport_size({"width": 1280, "height": 900})
    listen_to(page, live, tmp_path / "book.md", data)
    ready(page)
    held = player_data(page)
    return [(at, block) for at, _, block, _ in held["shows"] if block in held["silent"]]


def ready(page: Page) -> None:
    at_rest(page)
    expect(page.locator("#timeline")).to_be_enabled()
    page.evaluate("() => { document.getElementById('audio').defaultPlaybackRate = 3; }")
    page.evaluate("() => { document.getElementById('audio').playbackRate = 3; }")
    page.evaluate(WATCH)


def flashes(page: Page) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = page.evaluate("() => window.flashes")
    return found


def tones(page: Page) -> list[dict[str, float]]:
    found: list[dict[str, float]] = page.evaluate("() => window.tones")
    return found


def play(page: Page) -> None:
    page.locator("#play").click()
    page.wait_for_function("() => !document.getElementById('audio').paused")


def pause(page: Page) -> None:
    page.evaluate("() => document.getElementById('audio').pause()")
    frames(page)


def play_to(page: Page, time: float) -> None:
    """Waits until the voice, playing in the first chapter's file, is past `time`."""
    page.wait_for_function(f"(time) => {TIME} >= time", arg=time)


def flash_over(page: Page) -> None:
    expect(page.locator("#figures")).not_to_have_class(re.compile(r"\bcued\b"))


def choose(page: Page, cue: str, name: str = SILENT_CUE_COOKIE) -> None:
    page.context.add_cookies(
        [{"name": name, "value": cue, "url": re.sub(r"(//[^/]+).*", r"\1", page.url)}]
    )
    page.reload()
    ready(page)


def test_the_pane_flashes_once_when_the_voice_passes_a_silent_item_and_not_with_none(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    ((at, table),) = open_book(page, live, tmp_path)
    events = player_data(page)["shows"]
    code = next(event for event in events if event[2] != table)
    assert code[0] > at
    told = page.locator("[aria-live], [role=status]").all_inner_texts()
    move_to(page, at - 0.6)
    assert shown(page) == []
    play(page)
    play_to(page, at + 0.1)
    wait_shown(page, [table])  # it enters the pane as without a cue
    play_to(page, code[0] + 1)  # on past the code block, which has its notice
    pause(page)
    wait_shown(page, [code[2], table])
    flash_over(page)
    (flash,) = flashes(page)
    assert (flash["content"], flash["animation"]) == ('""', "cue-fade")
    assert 0 < flash["lasted"] < 1000
    # it says nothing to a screen reader
    assert page.locator("[aria-live], [role=status]").all_inner_texts() == told
    # passed again after a rewind, the item gives its cue again
    move_to(page, at - 0.6)
    frames(page)
    assert len(flashes(page)) == 1
    play(page)
    play_to(page, at + 0.1)
    page.wait_for_function("() => window.flashes.length === 2")
    pause(page)
    choose(page, "none")
    move_to(page, at - 0.6)
    play(page)
    play_to(page, code[0] + 1)
    pause(page)
    wait_shown(page, [code[2], table])
    assert flashes(page) == []
    assert not live.outside


@pytest.mark.parametrize("cue", ["flash", "sound"])
def test_no_move_past_a_silent_item_gives_a_cue(
    signed_in: Page, live: Live, tmp_path: Path, cue: str
) -> None:
    """The timeline, a sentence, the sentence keys, a chapter, the system's media controls and
    the offer to continue, each made while the voice plays on before the item."""
    page = signed_in
    page.add_init_script(HEAR)
    ((at, table),) = open_book(page, live, tmp_path)
    choose(page, cue)
    after = page.locator("#text .s", has_text="This follows the table.")

    def moved(move: Any) -> None:
        pause(page)
        move_to(page, max(at - 2.5, 0.0))
        # a click waits for the page's scroll to end, and the voice would reach the item meanwhile
        settle(page)
        play(page)
        move()
        page.wait_for_function(
            "() => { const a = document.getElementById('audio'); return !a.seeking && !a.paused; }"
        )
        page.wait_for_timeout(300)  # the voice plays on from there
        assert table in shown(page)
        assert flashes(page) == []
        assert tones(page) == []

    moved(lambda: move_to(page, at + 0.4))
    moved(lambda: move_to(page, at))  # onto it
    moved(lambda: after.click())
    moved(lambda: [page.locator("#next-sentence").click() for _ in range(2)])
    moved(lambda: page.evaluate("(to) => { document.getElementById('audio').currentTime = to; }",
                                at + 0.4))  # fmt: skip
    moved(lambda: page.evaluate("() => document.querySelector('[data-chapter=\"1\"]').click()"))
    # a rewind from beyond it to just after it
    pause(page)
    move_to(page, at + 2)
    move_to(page, at + 0.2)
    with page.expect_response(re.compile(r"/api/v1/documents/[^/]+/position$")):
        play(page)
        pause(page)
    page.reload()
    ready(page)
    page.locator("#resume-continue").click()
    wait_shown(page, [table])
    page.wait_for_function("() => !document.getElementById('audio').paused")  # it plays on (#2624)
    page.wait_for_timeout(300)
    pause(page)
    assert flashes(page) == []
    assert tones(page) == []
    assert not live.outside


def test_no_flash_while_the_pane_is_minimised_or_in_focus_listening_and_none_later(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 24."""
    page = signed_in
    ((at, table),) = open_book(page, live, tmp_path)

    def past() -> None:
        move_to(page, at - 0.6)
        play(page)
        play_to(page, at + 0.3)
        pause(page)

    page.locator("#figures .area-minimise").click()
    past()
    page.locator("#figures .area-restore").click()
    frames(page)
    assert table in shown(page)
    assert flashes(page) == []
    page.locator("#focus-on").click()
    past()
    page.locator("#focus-off").click()
    frames(page)
    assert flashes(page) == []
    past()  # and with the pane shown it comes
    assert len(flashes(page)) == 1
    assert not live.outside


TWO = (
    b"# One\n\nSome text stands before it.\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n"
    b"This follows the first table.\n\n```\nprint(1)\n```\n\nThis follows the code.\n\n"
    b"| c | d |\n|---|---|\n| 3 | 4 |\n\nThe last sentence of the chapter ends here.\n\n"
    b"# Two\n\nThe second chapter holds nothing more.\n"
)


def test_the_soft_sound_plays_once_for_each_silent_item_the_voice_passes(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#2341, chosen in Settings: one tone for each table, none for the code block between them,
    which has its notice, and no flash. It is shorter than 0.3 s, quieter than a capture's
    tone and at a pitch of its own."""
    page = signed_in
    page.add_init_script(HEAR)
    (first, _), (second, _) = open_book(page, live, tmp_path, TWO)
    listen = page.url
    page.goto(live.url + "/settings")
    with saving(page, "/appearance"):
        page.get_by_role("button", name="Soft sound").press("Enter")
    expect(page.get_by_role("button", name="Soft sound")).to_have_attribute("aria-pressed", "true")
    page.goto(listen)
    ready(page)
    move_to(page, first - 0.6)
    assert page.evaluate("() => window.opened") == []
    play(page)
    # opened by the press itself: Safari's engine keeps an output opened later silent
    assert page.evaluate("() => window.opened") == ["click"]
    play_to(page, second + 0.6)
    pause(page)
    at_first, at_second = (tone["voice"] for tone in tones(page))
    # the audio clock may stand some microseconds short of the item's time (#2681)
    assert first - 0.001 <= at_first < second - 0.001 <= at_second
    assert flashes(page) == []
    # a page at rest holds no audio output open, which would keep the computer awake
    page.wait_for_function("() => window.output.state === 'suspended'")
    page.keyboard.press("m")
    page.wait_for_function("() => window.tones.length === 3")
    *soft, mark = tones(page)
    for tone in soft:
        assert 0 < tone["lasts"] < 0.3
        assert 0 < tone["peak"] < mark["peak"]
        assert tone["hz"] not in (660, 770, 880, 990)
    assert page.evaluate("() => window.opened") == ["click"]
    assert not live.outside


def test_the_soft_sound_plays_while_the_pane_is_minimised_and_in_focus_listening(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Spec decision 24: in Focus listening it is the only cue."""
    page = signed_in
    page.add_init_script(HEAR)
    ((at, _),) = open_book(page, live, tmp_path)
    choose(page, "sound")

    def past() -> None:
        move_to(page, at - 0.6)
        play(page)
        play_to(page, at + 0.3)
        pause(page)

    page.locator("#figures .area-minimise").click()
    past()
    assert len(tones(page)) == 1
    page.locator("#focus-on").click()
    past()
    assert len(tones(page)) == 2
    assert flashes(page) == []
    assert not live.outside


def test_with_the_sounds_switched_off_the_soft_sound_plays_nothing(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    page.add_init_script(HEAR)
    ((at, table),) = open_book(page, live, tmp_path)
    choose(page, "sound")
    choose(page, "off", SOUNDS_COOKIE)
    move_to(page, at - 0.6)
    play(page)
    play_to(page, at + 0.3)
    pause(page)
    wait_shown(page, [table])
    assert tones(page) == []
    assert page.evaluate("() => window.opened") == []
    assert flashes(page) == []
    assert not live.outside


def test_with_less_motion_the_flash_stands_still_and_goes(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    page.emulate_media(reduced_motion="reduce")
    ((at, _),) = open_book(page, live, tmp_path)
    move_to(page, at - 0.6)
    play(page)
    page.wait_for_function("() => window.flashes.length === 1")
    pause(page)
    flash_over(page)
    (flash,) = flashes(page)
    assert (flash["content"], flash["animation"], flash["opacity"]) == ('""', "none", "1")
    assert 0 < flash["lasted"] < 1000
    page.emulate_media(reduced_motion="no-preference")


def test_the_cue_comes_where_the_player_goes_on_by_itself(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """Into the next chapter's file, whose item is its first or the last of the one before, and
    over a note Skip footnotes passes: no move of the listener's, so each item gives its cue."""
    page = signed_in
    data = (
        b"# One\n\nThe text has a note.[^a]\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n"
        b"The text goes on and on between the two.\n\n"
        b"| c | d |\n|---|---|\n| 3 | 4 |\n\n# Two\n\nThe end is here.\n\n[^a]: A short note.\n"
    )
    items = open_book(page, live, tmp_path, data)
    assert len(items) == 2
    page.locator("#skip-notes").check()
    move_to(page, 0.0)
    play(page)
    page.wait_for_function("() => window.flashes.length === 1")
    assert shown(page) == [items[0][1]]
    expect(page.locator("#chapter-1 .s.now", has_text="The end is here.")).to_have_count(
        1, timeout=20_000
    )
    pause(page)
    wait_shown(page, [items[1][1], items[0][1]])
    assert len(flashes(page)) == 2
    assert not live.outside


def test_an_item_of_a_chapter_added_while_listening_gives_its_cue(
    signed_in: Page, live: Live
) -> None:
    """#2304: the player waits at the end of the first chapter and goes on into the next."""
    page = signed_in
    skip_tables(live)
    book = {
        "name": "book.md",
        "mimeType": "text/markdown",
        "buffer": (
            b"# One\n\nIt begins here.\n\n# Two\n\nWe made a table.\n\n"
            b"| a | b |\n|---|---|\n| 1 | 2 |\n\nThis follows the table.\n"
        ),
    }
    with making(page, live, 2, book) as hold:
        page.set_viewport_size({"width": 1280, "height": 900})
        page.get_by_role("link", name="Start listening").click()
        page.wait_for_url(re.compile(r"/listen$"))
        ready(page)
        assert player_data(page)["silent"] == []
        # Play from the chapter's start. A click on its sentence seeked to 0.43 s before the
        # file's end, and Linux WebKit then never played on in one run in seven: the time
        # stayed there with every byte in, nothing played, no pause (#2518)
        page.locator("#play").click()
        expect(page.locator("#waiting")).to_be_visible(timeout=20_000)
        hold.gate.set()
        page.wait_for_function("() => window.flashes.length === 1", timeout=60_000)
        pause(page)
        assert len(shown(page)) == 1
        assert len(flashes(page)) == 1


def test_the_cue_is_chosen_in_settings_by_keyboard(signed_in: Page, live: Live) -> None:
    page = signed_in
    page.goto(live.url + "/settings")
    group = page.get_by_role("group", name="Cue for an item skipped silently")
    flash = group.get_by_role("button", name="Flash the figures pane")
    none = group.get_by_role("button", name="None")
    expect(flash).to_have_attribute("aria-pressed", "true")
    none.focus()
    with saving(page, "/appearance"):
        page.keyboard.press("Enter")
    expect(none).to_have_attribute("aria-pressed", "true")
    expect(flash).to_have_attribute("aria-pressed", "false")
    expect(group).to_be_in_viewport()  # the page comes back to the choice, not to its top
    chosen = cookie(page, SILENT_CUE_COOKIE)
    assert chosen is not None
    assert (chosen["value"], chosen["httpOnly"], chosen["sameSite"]) == ("none", True, "Strict")


def test_settings_and_the_flash_pass_axe_in_light_dark_and_german(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """At 1024, 1280 and 1440 px. The flash is held at its strongest, the item in the pane."""
    page = signed_in
    ((at, table),) = open_book(page, live, tmp_path)
    listen = page.url
    for language in ("en", "de"):
        page.context.add_cookies([{"name": "sci2audio-language", "value": language,
                                   "url": live.url}])  # fmt: skip
        page.goto(listen)
        ready(page)
        page.locator("#figures .area-minimise").click()  # a choice, so no width folds the pane
        page.locator("#figures .area-restore").click()
        move_to(page, at)
        wait_shown(page, [table])
        page.evaluate(HOLD)
        for width in (1024, 1280, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            check_axe(page, f"listen, the pane flashing, {language}, {width} px")
        page.goto(live.url + "/settings")
        for width in (1024, 1280, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            box = page.locator("#silent-cue .seg").bounding_box()
            assert box is not None
            assert box["height"] < 60  # the choices on one line
            check_axe(page, f"settings, the silent cue, {language}, {width} px")
