"""The Settings page in a real browser (#388; D-671, D-673): appearance and announcements by
keyboard, kept in their cookies; the defaults for new audiobooks saved without losing the
other settings; a bad folder explained; axe in English and German."""

from __future__ import annotations

import re
from pathlib import Path

from playwright.sync_api import Page, expect
from test_keyboard import press_on, tab_to
from web_helpers import paper_bytes

from conftest import Live, at_rest, check_axe, saving, settled
from sci2audio.app import JobSettings, load_settings, save_settings
from sci2audio.app.cost import CHEAPER_MODEL
from sci2audio.textprep import Category
from sci2audio.web.i18n import ANNOUNCE_COOKIE, COOKIE, KEYS_COOKIE, THEME_COOKIE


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
    expect(page.get_by_role("link", name="Bibliothek, 0 Dokumente", exact=True)).to_be_visible()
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
