"""The Settings page in a real browser (#388; D-671, D-673): appearance and announcements by
keyboard, kept in their cookies; the defaults for new audiobooks saved without losing the
other settings; a bad folder explained; axe in English and German."""

from __future__ import annotations

import re
from dataclasses import replace
from itertools import pairwise
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, expect
from test_keyboard import press_on, tab_to
from web_helpers import paper_bytes

from conftest import Live, at_rest, check_axe, saving, settled
from sci2audio.app import JobSettings, load_settings, save_settings
from sci2audio.app.cost import CHEAPER_MODEL
from sci2audio.textprep import Category
from sci2audio.web.i18n import (
    ANNOUNCE_COOKIE,
    COOKIE,
    KEYS_COOKIE,
    SCROLL_COOKIE,
    SILENT_CUE_COOKIE,
    SOUNDS_COOKIE,
    THEME_COOKIE,
)


def cookie(page: Page, name: str) -> dict[str, object] | None:
    return next((c for c in page.context.cookies() if c["name"] == name), None)


def test_dark_chosen_by_keyboard_holds_on_every_page(signed_in: Page, live: Live) -> None:
    page = signed_in
    press_on(page, "Settings")
    page.wait_for_url(live.url + "/settings")
    expect(page.get_by_role("button", name="As the system")).to_have_attribute(
        "aria-pressed", "true"
    )
    check_axe(page, "settings")
    with saving(page, "/appearance"):
        press_on(page, "Dark", "Space")
    page.wait_for_url(live.url + "/settings")
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    expect(page.get_by_role("button", name="Dark")).to_have_attribute("aria-pressed", "true")
    page.wait_for_load_state("load")
    background = page.evaluate("() => getComputedStyle(document.body).backgroundColor")
    assert background == "rgb(17, 19, 23)"  # the dark desk, though the system is light
    check_axe(page, "settings, dark chosen")
    page.goto(live.url + "/voice")
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    chosen = cookie(page, THEME_COOKIE)
    assert chosen is not None
    assert chosen["value"] == "dark"
    assert chosen["httpOnly"] is True
    assert chosen["sameSite"] == "Strict"
    assert live.url.rsplit(":", 1)[1] not in THEME_COOKIE  # outlasts the server run (D-671)
    page.goto(live.url + "/settings")
    with saving(page, "/appearance"):
        page.get_by_role("button", name="Light").click()
    page.wait_for_url(live.url + "/settings")
    expect(page.locator("html")).to_have_attribute("data-theme", "light")
    page.emulate_media(color_scheme="dark")
    page.wait_for_load_state("load")
    background = page.evaluate("() => getComputedStyle(document.body).backgroundColor")
    assert background == "rgb(237, 239, 242)"  # light chosen beats a dark system
    page.emulate_media(color_scheme="light")


def test_the_defaults_are_saved_and_every_other_setting_is_kept(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    kept = JobSettings(switched_off=frozenset({Category.CITATIONS}), letter_pace="slower")
    save_settings(kept, live.config.config_file)
    page.goto(live.url + "/settings")
    folder = live.config.output_folder.parent / "My audiobooks"
    page.get_by_label("Audiobook folder").fill(str(folder))
    tab_to(page, "settings-speed")
    for _ in range(3):
        page.keyboard.press("ArrowLeft")
    exact = page.locator("#settings-speed-exact")
    expect(exact).to_have_value("0.97")  # 0.01 a step (#651)
    exact.fill("0.87")
    exact.blur()  # leaving the field uses what was typed
    expect(page.locator("#settings-speed")).to_have_attribute("aria-valuetext", "0.87 times")
    press_on(page, "Save the defaults")
    message = page.locator("#message")
    expect(message).to_have_text("Saved. New audiobooks use these defaults.")
    expect(message).to_be_focused()
    saved, warnings = load_settings(live.config.config_file)
    assert warnings == []
    assert saved.output_folder == folder
    assert saved.speed == 0.87
    assert saved.switched_off == kept.switched_off
    assert saved.letter_pace == "slower"
    page.reload()
    expect(page.get_by_label("Audiobook folder")).to_have_value(str(folder))
    check_axe(page, "settings after saving")


def test_making_an_audiobook_keeps_the_saved_settings_its_page_does_not_show(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#1650: the page remembers its choices with every saved setting in the body, so one it
    has no control for (the AI switch and its model) must come from the saved settings."""
    page = signed_in
    live.install_voice()
    save_settings(JobSettings(ai=True, ai_model=CHEAPER_MODEL), live.config.config_file)
    pdf = tmp_path / "paper.pdf"
    pdf.write_bytes(paper_bytes())
    page.set_input_files("#file", files=[str(pdf)])
    page.get_by_role("button", name="Open and analyse").click()
    page.wait_for_url(re.compile(r"/documents/[0-9a-f]{16}"))
    expect(page.locator("#summary")).to_be_visible()
    settled(page)
    page.get_by_role("checkbox", name="Also write subtitles (SRT and WebVTT)").check()
    page.get_by_role("button", name="Make the audiobook").click()
    expect(page.locator("#result")).to_have_text("Your audiobook is ready")
    saved, warnings = load_settings(live.config.config_file)
    assert warnings == []
    assert saved.subtitles is True  # the page's own choice is remembered (D-246)
    assert (saved.ai, saved.ai_model) == (True, CHEAPER_MODEL)


def test_saving_the_defaults_keeps_the_ai_switch_and_its_model(signed_in: Page, live: Live) -> None:
    page = signed_in
    save_settings(JobSettings(ai=True, ai_model=CHEAPER_MODEL), live.config.config_file)
    page.goto(live.url + "/settings")
    page.get_by_label("Audiobook folder").fill(str(live.config.output_folder.parent / "Books"))
    press_on(page, "Save the defaults")
    expect(page.locator("#message")).to_have_text("Saved. New audiobooks use these defaults.")
    saved, _ = load_settings(live.config.config_file)
    assert (saved.ai, saved.ai_model) == (True, CHEAPER_MODEL)


def test_a_folder_that_is_no_full_path_is_explained(signed_in: Page, live: Live) -> None:
    page = signed_in
    page.goto(live.url + "/settings")
    page.get_by_label("Audiobook folder").fill("audiobooks")
    page.get_by_role("button", name="Save the defaults").click()
    message = page.locator("#message")
    expect(message).to_contain_text("must be a full path")
    expect(message).to_be_focused()
    assert not live.config.config_file.exists()
    check_axe(page, "settings with a bad folder")


# ---- the footnote hint (#2336, spec #2294 decision 18) ---------------------------------------


def hint_field(page: Page, language: str) -> Locator:
    """The field of "English" or "Deutsch" in the Footnote hint group."""
    group = page.get_by_role(
        "group", name=re.compile("^(Footnote hint|Hinweis vor einer Fußnote)$")
    )
    return group.get_by_role("textbox", name=language, exact=True)


def test_the_footnote_hint_is_kept_and_the_next_script_speaks_it(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    others = JobSettings(switched_off=frozenset({Category.CITATIONS}), letter_pace="slower",
                         ai=True, ai_model=CHEAPER_MODEL, acronym_full_uses=3)  # fmt: skip
    save_settings(others, live.config.config_file)
    page.goto(live.url + "/settings")
    expect(hint_field(page, "English")).to_have_value("Footnote {number}.")
    expect(hint_field(page, "Deutsch")).to_have_value("Fußnote {number}.")
    hint_field(page, "English").fill("Note {number}.")
    page.get_by_role("button", name="Save the defaults").click()
    expect(page.locator("#message")).to_have_text("Saved. New audiobooks use these defaults.")
    page.reload()
    expect(hint_field(page, "English")).to_have_value("Note {number}.")
    expect(hint_field(page, "Deutsch")).to_have_value("Fußnote {number}.")
    saved, warnings = load_settings(live.config.config_file)
    assert warnings == []
    # the other language's default is no entry, and every other setting stands
    assert saved.footnote_hints == (("en", "Note {number}."),)
    assert replace(saved, footnote_hints=(), output_folder=None) == others
    note = tmp_path / "note.md"
    note.write_text("# One\n\nA claim.[^1] More text.\n\n[^1]: The source says so.\n", "utf-8")
    page.goto(live.url)
    page.set_input_files("#file", files=[str(note)])
    page.get_by_role("button", name="Open and analyse").click()
    page.wait_for_url(re.compile(r"/documents/[0-9a-f]{16}"))
    expect(page.locator("#summary")).to_be_visible()
    expect(page.locator("main")).to_contain_text("Note 1.")
    expect(page.locator("main")).not_to_contain_text("Footnote 1.")


def test_the_footnote_hints_by_keyboard(signed_in: Page, live: Live) -> None:
    """Emptied, a field stays empty; its button fills in the language's default, which is
    then no entry of its own."""
    page = signed_in
    save_settings(JobSettings(footnote_hints=(("de", "Anmerkung {number}."),)),
                  live.config.config_file)  # fmt: skip
    page.goto(live.url + "/settings")
    tab_to(page, "settings-footnote-hint-en")
    page.keyboard.press("ControlOrMeta+a")
    page.keyboard.press("Delete")
    expect(hint_field(page, "English")).to_have_value("")
    tab_to(page, "footnote-hint-default-de")
    page.keyboard.press("Enter")
    expect(hint_field(page, "Deutsch")).to_have_value("Fußnote {number}.")
    expect(hint_field(page, "Deutsch")).to_be_focused()  # what was filled in is heard
    press_on(page, "Save the defaults")
    expect(page.locator("#message")).to_have_text("Saved. New audiobooks use these defaults.")
    assert load_settings(live.config.config_file)[0].footnote_hints == (("en", ""),)
    page.reload()
    expect(hint_field(page, "English")).to_have_value("")
    tab_to(page, "footnote-hint-default-en")
    page.keyboard.press("Space")
    expect(hint_field(page, "English")).to_have_value("Footnote {number}.")
    press_on(page, "Save the defaults")
    expect(page.locator("#message")).to_be_focused()
    assert load_settings(live.config.config_file)[0].footnote_hints == ()


@pytest.mark.parametrize("language", ["en", "de"])
def test_a_wrong_footnote_hint_is_explained_and_nothing_is_saved(
    signed_in: Page, live: Live, language: str
) -> None:
    page = signed_in
    kept = JobSettings(footnote_hints=(("de", "Anmerkung {number}."),))
    save_settings(kept, live.config.config_file)
    page.context.add_cookies([{"name": COOKIE, "value": language, "url": live.url}])
    page.goto(live.url + "/settings")
    english, german = hint_field(page, "English"), hint_field(page, "Deutsch")
    message = page.locator("#message")
    save = page.locator("#settings-save")
    for first, second, wrong in (
        ("Note {num}.", "Anmerkung", {"en"}),
        ("Note", "{number}.", {"de"}),
        ("Note {number} {number}", "{", {"en", "de"}),
        ("N" * 81, "Anmerkung", {"en"}),  # refused by the API's own limit
    ):
        english.fill(first)
        german.fill(second)
        save.click()
        expect(message).to_contain_text({"en": "Not saved.", "de": "Nicht gespeichert."}[language])
        expect(message).to_contain_text("80")
        expect(message).to_contain_text("{number}")
        expect(message).to_be_focused()
        for code, field in (("en", english), ("de", german)):
            if code in wrong:
                expect(field).to_have_attribute("aria-invalid", "true")
            else:
                expect(field).not_to_have_attribute("aria-invalid", "true")
        assert load_settings(live.config.config_file)[0] == kept
    check_axe(page, f"settings with a wrong footnote hint, {language}")
    english.press_sequentially("x")  # put right: the mark goes as soon as it is typed in
    expect(english).not_to_have_attribute("aria-invalid", "true")
    english.fill("  Note {number}.  ")
    save.click()
    expect(message).to_contain_text({"en": "Saved.", "de": "Gespeichert."}[language])
    expect(english).to_have_value("Note {number}.")


@pytest.mark.parametrize("language", ["en", "de"])
def test_the_footnote_hint_group_fits_and_passes_axe(
    signed_in: Page, live: Live, language: str
) -> None:
    """At 1024 px and wider, in light and dark: each label, field and button in one line."""
    page = signed_in
    page.context.add_cookies([{"name": COOKIE, "value": language, "url": live.url}])
    for wide in (1024, 1280, 1700):
        page.set_viewport_size({"width": wide, "height": 900})
        page.goto(live.url + "/settings")
        expect(page.locator("#footnote-example")).to_contain_text("3")
        expect(page.locator('a[href="#listening-head"]')).to_be_visible()
        for code, name in (("en", "English"), ("de", "Deutsch")):
            boxes = [
                part.bounding_box()
                for part in (
                    page.locator(f'label[for="settings-footnote-hint-{code}"]'),
                    hint_field(page, name),
                    page.locator(f"#footnote-hint-default-{code}"),
                )
            ]
            for left, right in pairwise(boxes):
                assert left is not None
                assert right is not None
                assert left["x"] + left["width"] < right["x"], (wide, name)
                middle = right["y"] + right["height"] / 2
                assert left["y"] < middle < left["y"] + left["height"], (wide, name)
        assert page.evaluate(
            "() => document.documentElement.scrollWidth <= document.documentElement.clientWidth"
        )
        check_axe(page, f"settings with the footnote hint, {language}, {wide} px")


def test_the_announce_switch_saves_itself(signed_in: Page, live: Live) -> None:
    page = signed_in
    page.goto(live.url + "/settings")
    switch = page.get_by_role("switch", name="Announce the sentence being read to screen readers")
    expect(switch).not_to_be_checked()
    expect(page.locator("#announce-save-line")).to_be_hidden()  # the script saves on change
    tab_to(page, "settings-announce")
    # the page is on /settings already: wait for the save, not for the address (#429)
    with saving(page, "/appearance"):
        page.keyboard.press("Space")
    page.wait_for_url(live.url + "/settings")
    expect(switch).to_be_checked()
    chosen = cookie(page, ANNOUNCE_COOKIE)
    assert chosen is not None
    assert chosen["value"] == "on"
    with saving(page, "/appearance"):
        switch.click()
    page.wait_for_url(live.url + "/settings")
    expect(switch).not_to_be_checked()
    assert (cookie(page, ANNOUNCE_COOKIE) or {}).get("value") == "off"


def test_the_keys_switch_saves_itself_and_every_page_carries_it(
    signed_in: Page, live: Live
) -> None:
    """#451: on by default; switched off, every page says so to its scripts."""
    page = signed_in
    page.goto(live.url + "/settings")
    switch = page.get_by_role("switch", name="Keyboard shortcuts")
    expect(switch).to_be_checked()
    expect(page.locator("#keys-save-line")).to_be_hidden()
    # a click while the page's fonts still arrived sent nothing in the WebKit shard (#1182)
    at_rest(page)
    with saving(page, "/appearance"):
        switch.click()
    page.wait_for_url(live.url + "/settings")
    expect(switch).not_to_be_checked()
    assert (cookie(page, KEYS_COOKIE) or {}).get("value") == "off"
    check_axe(page, "settings, keys off")
    page.goto(live.url + "/privacy")
    expect(page.locator("html")).to_have_attribute("data-keys", "off")
    page.keyboard.press("?")
    expect(page.locator("#keys")).to_be_hidden()
    page.goto(live.url + "/settings")
    at_rest(page)
    with saving(page, "/appearance"):
        switch.click()
    page.wait_for_url(live.url + "/settings")
    expect(switch).to_be_checked()
    assert (cookie(page, KEYS_COOKIE) or {}).get("value") == "on"
    expect(page.locator("html")).not_to_have_attribute("data-keys", "off")


def test_settings_in_german(signed_in: Page, live: Live) -> None:
    page = signed_in
    page.goto(live.url + "/language?language=de&back=/settings")
    expect(page.get_by_role("heading", level=1)).to_have_text("Einstellungen")
    for words in ("Darstellung", "Sprache der Oberfläche", "Vorgaben für neue Hörbücher"):
        expect(page.get_by_role("heading", level=2, name=words)).to_be_visible()
    expect(page.get_by_role("button", name="Wie das System")).to_be_visible()
    announce = page.get_by_role("switch", name="Gelesenen Satz für Screenreader ansagen")
    expect(announce).to_be_visible()
    expect(page.get_by_role("switch", name="Tastenkürzel")).to_be_checked()
    expect(page.get_by_role("link", name="Bibliothek 0 Dokumente", exact=True)).to_be_visible()
    check_axe(page, "de: settings")


# each button of the Appearance and Language groups: its label, and how much of it shows
# inside its group, which clips what stands outside it
SEGMENTED = """() => [...document.querySelectorAll('form [role=group]')]
    .filter((group) => ['appearance', 'languages'].includes(group.closest('form').id))
    .flatMap((group) => {
        const g = group.getBoundingClientRect();
        return [...group.querySelectorAll('button')].map((b) => {
            const r = b.getBoundingClientRect();
            return {
                label: b.innerText.trim(),
                shown: Math.min(r.bottom, g.bottom) - Math.max(r.top, g.top),
                cut: b.scrollWidth > b.clientWidth,
            };
        });
    })"""


def test_the_segmented_buttons_keep_their_size_in_every_scheme_and_language(
    signed_in: Page, live: Live
) -> None:
    """#929: the making card's progress segments once shared the class `.seg` with the
    segmented control and squashed its groups to 6 px bars. Each button shows whole, at its
    designed height of at least 34 px, with its label."""
    page = signed_in
    labels = {
        "en": ["As the system", "Light", "Dark", "English", "Deutsch"],
        "de": ["Wie das System", "Hell", "Dunkel", "English", "Deutsch"],
    }
    for language, wanted in labels.items():
        page.context.add_cookies([{"name": COOKIE, "value": language, "url": live.url}])
        for theme in ("light", "dark"):
            page.context.add_cookies([{"name": THEME_COOKIE, "value": theme, "url": live.url}])
            for width, height in ((1440, 900), (1280, 800)):
                where = f"{language}, {theme}, at {width}"
                page.set_viewport_size({"width": width, "height": height})
                page.goto(live.url + "/settings")
                expect(page.locator("html")).to_have_attribute("data-theme", theme)
                buttons = page.evaluate(SEGMENTED)
                assert [b["label"] for b in buttons] == wanted, where
                for button in buttons:
                    assert button["shown"] >= 34, (where, button)
                    assert not button["cut"], (where, button)
            check_axe(page, f"settings, {language}, {theme}")


# what a switch shows of itself: its track's edge and fill, its knob's fill, and the page's
# own background, each a computed colour; `on` draws it switched on, then puts it back
# without saving anything
SWITCH_LOOK = """(box, on) => {
    const was = box.checked;
    box.checked = on;
    const track = getComputedStyle(box);
    const look = {
        edge: parseFloat(track.borderTopWidth),
        edgeColour: track.borderTopColor,
        fill: track.backgroundColor,
        knob: getComputedStyle(box, '::after').backgroundColor,
        page: getComputedStyle(document.documentElement).backgroundColor,
    };
    box.checked = was;
    return look;
}"""


def assert_switches_seen(page: Page, where: str) -> None:
    """Every switch shows its track, its knob, and whether it is on (#2468)."""
    switches = page.locator("input.switch")
    assert switches.count() > 0, where
    for index in range(switches.count()):
        box = switches.nth(index)
        name = f"{where}, {box.get_attribute('id')}"
        off = box.evaluate(SWITCH_LOOK, False)
        on = box.evaluate(SWITCH_LOOK, True)
        for look in (off, on):
            assert look["edge"] >= 1, (name, look)  # the track has an edge
            assert look["edgeColour"] != look["page"], (name, look)
            assert look["knob"] != look["fill"], (name, look)  # the knob stands out
        assert on["fill"] != off["fill"], (name, off, on)  # on and off differ


def test_in_forced_colours_every_switch_shows_its_track_knob_and_state(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    page.set_viewport_size({"width": 1280, "height": 800})
    page.emulate_media(forced_colors="active")
    page.goto(live.url + "/settings")
    at_rest(page)
    assert page.locator("input.switch").count() >= 7  # announce, keys, sounds, layout, AI ...
    assert_switches_seen(page, "settings in forced colours")
    # a disabled switch (before app.js enables it) stays in GrayText, on or off
    ai = page.locator("#settings-ai")
    enabled_on = ai.evaluate(SWITCH_LOOK, True)
    ai.evaluate("box => { box.disabled = true; }")
    try:
        assert_switches_seen(page, "settings in forced colours, one switch disabled")
        disabled_on = ai.evaluate(SWITCH_LOOK, True)
        assert disabled_on["fill"] != enabled_on["fill"]
    finally:
        ai.evaluate("box => { box.disabled = false; }")
    page.emulate_media(forced_colors="none")


def kept_in_place(page: Page, control: Locator, press: str) -> None:
    """`press` on the focused `control` saves its choice: the page is not loaded again, the
    focus stays on the control and the page where it was (#2468)."""
    # Listening is near the top now. Exercise a nonzero scroll offset on purpose.
    control.evaluate("el => el.scrollIntoView({block: 'center'})")
    control.focus()
    page.evaluate("() => { window.notReloaded = true; }")
    before = page.evaluate("() => window.scrollY")
    assert before > 0  # the control is down the page
    with saving(page, "/appearance"):
        page.keyboard.press(press)
    expect(control).to_be_focused()
    assert page.evaluate("() => window.notReloaded") is True
    assert abs(page.evaluate("() => window.scrollY") - before) <= 1


def test_the_listening_switches_and_the_cue_keep_the_focus_and_the_place(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto(live.url + "/settings")
    at_rest(page)
    scroll = page.get_by_role("switch", name="Keep the sentence being read in the middle")
    expect(scroll).to_be_checked()  # on until switched off (#2624)
    kept_in_place(page, scroll, "Space")
    expect(scroll).not_to_be_checked()
    chosen = cookie(page, SCROLL_COOKIE) or {}
    assert chosen.get("value") == "off"
    assert live.url.rsplit(":", 1)[1] not in SCROLL_COOKIE  # outlasts the server run (D-671)
    announce = page.get_by_role("switch", name="Announce the sentence being read to screen readers")
    kept_in_place(page, announce, "Space")
    expect(announce).to_be_checked()
    assert (cookie(page, ANNOUNCE_COOKIE) or {}).get("value") == "on"
    keys = page.get_by_role("switch", name="Keyboard shortcuts")
    kept_in_place(page, keys, "Space")
    expect(keys).not_to_be_checked()
    assert (cookie(page, KEYS_COOKIE) or {}).get("value") == "off"
    # the page says so to its scripts at once: ? opens no sheet, and the rail shows no key
    expect(page.locator("html")).to_have_attribute("data-keys", "off")
    expect(page.locator("#keys-open kbd")).to_have_count(0)
    kept_in_place(page, keys, "Space")
    expect(page.locator("html")).not_to_have_attribute("data-keys", "off")
    expect(page.locator("#keys-open kbd")).to_have_count(1)
    sounds = page.get_by_role("switch", name="Play a short sound when something is captured")
    kept_in_place(page, sounds, "Space")
    expect(sounds).not_to_be_checked()
    group = page.get_by_role("group", name="Cue for an item skipped silently")
    none = group.get_by_role("button", name="None")
    kept_in_place(page, none, "Enter")
    expect(none).to_have_attribute("aria-pressed", "true")
    expect(group.get_by_role("button", name="Flash the figures pane")).to_have_attribute(
        "aria-pressed", "false"
    )
    assert (cookie(page, SILENT_CUE_COOKIE) or {}).get("value") == "none"


def test_the_sounds_switch_saves_itself_and_a_cue_never_loses_it(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    page.goto(live.url + "/settings")
    at_rest(page)
    sounds = page.get_by_role("switch", name="Play a short sound when something is captured")
    expect(sounds).to_be_checked()
    expect(page.locator("#sounds-save-line")).to_be_hidden()  # the script saves on change
    with saving(page, "/appearance"):
        sounds.click()
    assert (cookie(page, SOUNDS_COOKIE) or {}).get("value") == "off"
    page.reload()
    at_rest(page)
    expect(sounds).not_to_be_checked()
    with saving(page, "/appearance"):
        sounds.click()
    with saving(page, "/appearance"):
        page.get_by_role("button", name="Soft sound").click()
    expect(sounds).to_be_checked()
    assert (cookie(page, SOUNDS_COOKIE) or {}).get("value") == "on"
    assert (cookie(page, SILENT_CUE_COOKIE) or {}).get("value") == "sound"
    page.reload()
    at_rest(page)
    expect(sounds).to_be_checked()
    expect(page.get_by_role("button", name="Soft sound")).to_have_attribute("aria-pressed", "true")
