"""The Captures page (#398, ADR-008): every document's captures as ruled rows with a hanging
flag, the filters by type and document, Remove with Undo in the toast and the removed row
struck through in place with Restore until the page is left (#704), a note's text and a
card's back edited in their row (#1727), "Listen from here",
"Not read in this audiobook" and "Not found", by keyboard, with axe in light, dark and
German, reduced motion and the highlighter rule."""

from __future__ import annotations

import errno
import json
import re
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Page, expect
from test_captures import at_sentence
from test_player import make_audiobook, paused

from conftest import Live, check_axe, tab_key

HIGHLIGHTERS = """() => ['--hl-read', '--hl-note', '--hl-quote', '--hl-mark', '--marker']
.map((name) => {
    const probe = document.createElement('span');
    probe.style.background = `var(${name})`;
    document.body.append(probe);
    const colour = getComputedStyle(probe).backgroundColor;
    probe.remove();
    return colour;
})"""


def captured(page: Page, live: Live) -> dict[str, Any]:
    """An audiobook with a mark and a note on one sentence and a quote on the next, set
    through the API as the Listen page sets them; the page is left on the Listen page."""
    document = make_audiobook(page, live)
    data = page.evaluate("() => JSON.parse(document.getElementById('player-data').textContent)")
    firsts = sorted({chunk for chunk, at in enumerate(data["sentences"]) if at == chunk})
    starts = [n for n in firsts if data["chunks"][n][3]][1:3]
    url = f"{live.url}/api/v1/documents/{document}/captures"
    ids = {}
    for kind, chunk, text in (
        ("mark", starts[0], ""),
        ("note", starts[0], "Ask Sam."),
        ("quote", starts[1], ""),
    ):
        body = {"type": kind, "chunk": chunk, "audiobook": data["audiobook"], "text": text}
        answer = page.request.post(url, data=body, headers={"Origin": live.url})
        assert answer.status == 201, answer.text()
        ids[kind] = answer.json()["id"]
    elements = {"mark": data["chunks"][starts[0]][3], "quote": data["chunks"][starts[1]][3]}
    return {
        "document": document,
        "ids": ids,
        "elements": elements,
        "file": captures_file(live, document),
    }


def captures_file(live: Live, document: str) -> Path:
    return Path(live.config.work_root) / document / "captures.json"


def open_captures(page: Page) -> None:
    page.locator("#nav-captures").click()
    page.wait_for_url("**/captures")
    expect(page.get_by_role("heading", level=1)).to_have_text("Captures")
    expect(page.locator("#nav-captures")).to_have_attribute("aria-current", "page")
    page.wait_for_load_state("load")
    expect(page.locator("button[data-remove]").first).to_be_enabled()  # the script is in


def shown(page: Page) -> Any:
    return page.locator(".capture-row:visible")


def said(page: Page) -> Any:
    return page.locator("#capture-said")


def stored(path: Path) -> list[str]:
    return [c["id"] for c in json.loads(path.read_text(encoding="utf-8"))["captures"]]


def test_the_page_filters_removes_with_undo_and_opens_the_player_there(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    made = captured(page, live)
    ids, path = made["ids"], made["file"]
    open_captures(page)
    expect(page.locator("#captures-summary")).to_have_text("3 captures from 1 document")
    expect(shown(page)).to_have_count(3)
    expect(shown(page).nth(0).locator(".cp-kind")).to_have_text("Note")  # the dock's order
    expect(shown(page).nth(0).locator(".cp-note")).to_have_text("Ask Sam.")
    expect(shown(page).nth(1).locator(".cp-kind")).to_have_text("Mark")
    expect(shown(page).nth(2).locator(".cp-kind")).to_have_text("Quote to cite")
    # by type, in place: the address keeps the choice
    quotes = page.locator('.cap-kinds button[data-kind="quote"]')
    quotes.click()
    expect(quotes).to_have_attribute("aria-pressed", "true")
    expect(shown(page)).to_have_count(1)
    assert "type=quote" in page.url
    page.reload()
    expect(shown(page)).to_have_count(1)
    expect(page.locator("#capture-show")).to_be_hidden()  # the choice applies as it is made
    page.locator('.cap-kinds button[data-kind="all"]').click()
    expect(shown(page)).to_have_count(3)
    # by document
    page.locator("#capture-from").select_option(made["document"])
    expect(shown(page)).to_have_count(3)
    # Remove takes the capture out of its file at once; its row stays, struck through, and
    # the toast's Undo puts it back (#704 keeps D-723 ruling 1's toast)
    row = page.locator(f"#capture-{ids['quote']}")
    row.get_by_role("button", name="Remove").click()
    expect(row).to_have_class("capture-row cancelled")
    expect(row.get_by_role("button", name="Restore")).to_be_visible()
    expect(said(page)).to_have_text("Quote removed.")
    expect(page.locator("#message")).to_have_text("Quote removed.")  # for screen readers
    expect(page.locator("#capture-toast-flag")).to_have_class("flag f-quote")
    expect(page.locator('[data-count="quote"]')).to_have_text("0")
    expect(page.locator("#captures-summary")).to_have_text("2 captures from 1 document")
    assert ids["quote"] not in stored(path)
    page.locator("#capture-undo").click()
    expect(said(page)).to_have_text("Put back.")
    expect(page.locator("#capture-undo")).to_be_hidden()
    expect(row).to_have_class("capture-row")
    expect(row.get_by_role("button", name="Restore")).to_be_hidden()
    expect(page.locator('[data-count="quote"]')).to_have_text("1")
    assert ids["quote"] in stored(path)
    # Listen from here: the player opens at that sentence, paused
    page.locator(f"#capture-{ids['mark']}").get_by_role("link", name="Listen from here").click()
    page.wait_for_url(f"{live.url}/documents/{made['document']}/listen")
    expect(page.locator("#text .s.now")).to_have_id(made["elements"]["mark"])
    assert paused(page)


def test_the_page_by_keyboard(signed_in: Page, live: Live) -> None:
    page = signed_in
    made = captured(page, live)
    ids = made["ids"]
    open_captures(page)
    key = tab_key(page)
    page.locator('.cap-kinds button[data-kind="all"]').focus()
    for _ in range(4):  # All, Note, Quote, Card
        page.keyboard.press(key)
    expect(page.locator('.cap-kinds button[data-kind="mark"]')).to_be_focused()
    page.keyboard.press("Enter")
    expect(shown(page)).to_have_count(1)
    expect(page.locator('.cap-kinds button[data-kind="mark"]')).to_be_focused()  # stays
    page.locator('.cap-kinds button[data-kind="all"]').focus()
    page.keyboard.press("Enter")
    expect(shown(page)).to_have_count(3)
    # the note's row: its link, Edit note (#1727), then Remove
    note = page.locator(f"#capture-{ids['note']}")
    note.get_by_role("link", name="Listen from here").focus()
    page.keyboard.press(key)
    expect(note.get_by_role("button", name="Edit note")).to_be_focused()
    page.keyboard.press(key)
    expect(note.get_by_role("button", name="Remove")).to_be_focused()
    page.keyboard.press("Enter")
    expect(note).to_have_class("capture-row cancelled")
    restore = note.get_by_role("button", name="Restore")
    expect(restore).to_be_focused()  # in the place of the button pressed (#704)
    page.keyboard.press("Enter")
    expect(note).to_have_class("capture-row")
    expect(note.get_by_role("button", name="Remove")).to_be_focused()
    expect(said(page)).to_have_text("Put back.")
    # the toast's Undo is reached by keyboard too
    page.keyboard.press("Enter")
    expect(restore).to_be_focused()
    undo = page.locator("#capture-undo")
    undo.focus()
    page.keyboard.press("Enter")
    expect(note).to_have_class("capture-row")
    expect(said(page)).to_have_text("Put back.")


def test_not_read_and_not_found_are_listed_and_kept(signed_in: Page, live: Live) -> None:
    """ADR-008 2.1 item 3: neither is dropped, and the stored anchor is never rewritten."""
    page = signed_in
    made = captured(page, live)
    path = made["file"]
    data = json.loads(path.read_text(encoding="utf-8"))
    lost = dict(data["captures"][0])
    lost.update(id="f" * 16, type="note", text="Still mine.")
    lost["anchor"] = {"block": 0, "start": 0, "end": 12, "text": "Not in here."}
    data["captures"].append(lost)
    path.write_text(json.dumps(data), encoding="utf-8")
    before = path.read_bytes()
    open_captures(page)
    row = page.locator(f"#capture-{'f' * 16}")
    expect(row.locator(".cp-state")).to_contain_text("Not found in this audiobook")
    expect(row.locator(".cp-note")).to_have_text("Still mine.")
    expect(row.get_by_role("link")).to_have_count(0)
    expect(row.get_by_role("button", name="Remove")).to_be_visible()
    expect(shown(page).last).to_have_id(f"capture-{'f' * 16}")  # after those found
    assert path.read_bytes() == before
    check_axe(page, "captures, a capture not found")


def state_icons(page: Page) -> dict[str, list[str]]:
    """Each shown row's state words and the sprite icons beside them, by capture id."""
    found: dict[str, list[str]] = page.evaluate(
        """() => Object.fromEntries([...document.querySelectorAll('.capture-row:not([hidden])')]
            .map((row) => [row.dataset.capture, [...row.querySelectorAll('.cp-state svg')]
                .map((svg) => [svg.getAttribute('aria-hidden'),
                               svg.querySelector('use').getAttribute('href')].join(' '))]))"""
    )
    return found


def test_every_capture_state_has_the_listen_pages_icon_beside_its_word(
    signed_in: Page, live: Live
) -> None:
    """#1012: not read, not found and no audiobook each have the Listen page's icon
    (#955) beside their word, hidden from screen readers; found rows name their place
    without one. Axe in light and dark."""
    page = signed_in
    made = captured(page, live)
    path = made["file"]
    work = path.parent
    blocks = json.loads((work / "document.json").read_text(encoding="utf-8"))["blocks"]
    unread = len(blocks) - 1  # the reference list, which this audiobook leaves out
    assert blocks[unread]["text"] == "Smith, J. 2020. A book about things."
    data = json.loads(path.read_text(encoding="utf-8"))
    for id_, text, block in (("d" * 16, blocks[unread]["text"], unread),
                             ("f" * 16, "Not in here.", 0)):  # fmt: skip
        other = dict(data["captures"][0])
        other.update(id=id_, type="note", text="Still mine.")
        other["anchor"] = {"block": block, "start": 0, "end": len(text), "text": text}
        data["captures"].append(other)
    path.write_text(json.dumps(data), encoding="utf-8")
    open_captures(page)
    words = {
        "d" * 16: "Not read in this audiobook",
        "f" * 16: "Not found in this audiobook",
    }
    for id_, word in words.items():
        expect(page.locator(f"#capture-{id_} .cp-state")).to_contain_text(word)  # the word stays
    icons = state_icons(page)
    assert icons["d" * 16] == icons["f" * 16] == ["true #i-info"]
    for id_ in made["ids"].values():  # found: the place, no state
        assert icons[id_] == []
        expect(page.locator(f"#capture-{id_} .cp-at")).to_be_visible()
    check_axe(page, "captures, every state")
    (work / "audio.json").unlink()
    page.reload()
    page.wait_for_load_state("load")
    gone = page.locator(f"#capture-{made['ids']['quote']} .cp-state")
    expect(gone).to_contain_text("This document has no audiobook now")
    assert set(map(tuple, state_icons(page).values())) == {("true #i-info",)}
    check_axe(page, "captures, no audiobook")


def test_axe_in_light_dark_and_german_with_the_toast(signed_in: Page, live: Live) -> None:
    page = signed_in
    made = captured(page, live)
    open_captures(page)
    page.locator(f"#capture-{made['ids']['mark']}").get_by_role("button", name="Remove").click()
    expect(said(page)).to_have_text("Mark removed.")
    check_axe(page, "captures, the toast")  # light and dark
    page.set_extra_http_headers({"Accept-Language": "de"})
    page.goto(f"{live.url}/captures")
    expect(page.get_by_role("heading", level=1)).to_have_text("Fundstücke")
    expect(page.locator("#nav-captures")).to_have_text("Fundstücke")
    expect(page.locator("#captures-summary")).to_have_text("2 Fundstücke aus 1 Dokument")
    expect(page.locator(".cap-kinds")).to_have_attribute("aria-label", "Art")
    expect(page.get_by_label("Aus")).to_be_visible()
    row = page.locator(f"#capture-{made['ids']['quote']}")
    expect(row.locator(".cp-kind")).to_have_text("Zitat zum Belegen")
    expect(row.get_by_role("link", name="Ab hier hören")).to_be_visible()
    row.get_by_role("button", name="Entfernen").click()
    expect(said(page)).to_have_text("Zitat entfernt.")
    expect(page.locator("#capture-undo")).to_have_text("Rückgängig")
    expect(row.get_by_role("button", name="Wiederherstellen")).to_be_visible()
    expect(row.locator(".cp-gone")).to_have_text(
        "Entfernt. Wiederherstellen holt es zurück, solange diese Seite offen ist."
    )
    check_axe(page, "captures, German")
    page.set_extra_http_headers({})


def test_reduced_motion_and_no_highlighter_on_a_button(signed_in: Page, live: Live) -> None:
    """Nothing on the page moves with reduced motion; the colour stands on the flags only,
    and every type and state has an icon and a word."""
    page = signed_in
    made = captured(page, live)
    page.emulate_media(reduced_motion="reduce")
    open_captures(page)
    page.locator(f"#capture-{made['ids']['quote']}").get_by_role("button", name="Remove").click()
    expect(said(page)).to_have_text("Quote removed.")
    assert page.evaluate("() => document.getAnimations().length") == 0
    durations = page.evaluate(
        """() => [...document.querySelectorAll('#captures *')]
            .map((e) => getComputedStyle(e).transitionDuration)"""
    )
    assert set(durations) <= {"0s"}, set(durations)
    page.emulate_media(reduced_motion="no-preference")
    highlighters = page.evaluate(HIGHLIGHTERS)
    for pressed in ("all", "note", "quote", "mark"):
        page.locator(f'.cap-kinds button[data-kind="{pressed}"]').click()
        backgrounds = page.evaluate(
            """() => [...document.querySelectorAll('button, a.btn, nav a, .chip, select')]
                .map((e) => getComputedStyle(e).backgroundColor)"""
        )
        assert not set(backgrounds) & set(highlighters), pressed
    for kind, word in (("note", "Note"), ("quote", "Quote"), ("mark", "Mark")):
        button = page.locator(f'.cap-kinds button[data-kind="{kind}"]')
        expect(button).to_contain_text(word)
        expect(button.locator("svg")).to_have_count(1)
    for row in shown(page).all():
        expect(row.locator(".flag svg")).to_have_count(1)
        expect(row.locator(".cp-kind")).not_to_be_empty()


def test_at_1440_and_1280_px_and_narrower_nothing_scrolls_sideways(
    signed_in: Page, live: Live
) -> None:
    """In light and dark, English and German (#934)."""
    page = signed_in
    frames = "() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))"
    captured(page, live)
    open_captures(page)
    for language in ("en", "de"):
        page.set_extra_http_headers({"Accept-Language": language})
        page.reload()
        page.wait_for_load_state("load")
        expect(page.locator("html")).to_have_attribute("lang", language)
        for scheme in ("light", "dark"):
            page.emulate_media(color_scheme=scheme)
            for width in (1440, 1280, 1024):
                where = (language, scheme, width)
                page.set_viewport_size({"width": width, "height": 900})
                page.evaluate(frames)
                fits = "() => document.documentElement.scrollWidth <= innerWidth"
                assert page.evaluate(fits), where
                flag = shown(page).first.locator(".flag").bounding_box()
                kind = shown(page).first.locator(".cp-kind").bounding_box()
                assert flag is not None
                assert kind is not None
                assert flag["x"] + flag["width"] <= kind["x"], where  # hangs in the margin
    page.emulate_media(color_scheme="light")
    page.set_extra_http_headers({})
    page.set_viewport_size({"width": 1280, "height": 720})


# ---- Restore (#704) ----------------------------------------------------------------------------


def look(page: Page, capture_id: str) -> dict[str, str]:
    """How the row's sentence and rule are drawn."""
    found: dict[str, str] = page.evaluate(
        """(id) => {
            const row = document.getElementById(`capture-${id}`);
            const text = getComputedStyle(row.querySelector('.cp-text'));
            return {line: text.textDecorationLine, rule: getComputedStyle(row).borderBottomStyle};
        }""",
        capture_id,
    )
    return found


def test_a_removed_capture_stays_struck_through_and_restore_writes_it_back(
    signed_in: Page, live: Live
) -> None:
    """Removed from the file at once; shown in place, struck through with a dashed rule,
    left out of the counts and the files; Restore writes it back as it was, in its place,
    also long after the toast is gone, and a reload shows it (#704)."""
    page = signed_in
    made = captured(page, live)
    ids, path = made["ids"], made["file"]
    before = path.read_bytes()
    open_captures(page)
    note = page.locator(f"#capture-{ids['note']}")
    assert look(page, ids["note"]) == {"line": "none", "rule": "solid"}
    note.get_by_role("button", name="Remove").click()
    expect(note).to_have_class("capture-row cancelled")
    assert ids["note"] not in stored(path)  # nothing removed stays on disk
    assert "Ask Sam." not in path.read_text(encoding="utf-8")
    assert look(page, ids["note"]) == {"line": "line-through", "rule": "dashed"}
    expect(note.locator(".cp-note")).to_have_text("Ask Sam.")  # shown as it was
    expect(note.locator(".cp-gone")).to_have_text(
        "Removed. Restore puts it back while this page is open."
    )
    expect(note.get_by_role("button", name="Remove")).to_be_hidden()
    expect(note.get_by_role("link", name="Listen from here")).to_be_hidden()
    expect(shown(page)).to_have_count(3)  # in place
    expect(page.locator('[data-count="note"]')).to_have_text("0")  # but not counted
    expect(page.locator('[data-count="all"]')).to_have_text("2")
    expect(page.locator("#captures-summary")).to_have_text("2 captures from 1 document")
    expect(page.locator("#export-count")).to_have_text("Saves the 2 captures shown.")
    # by type: shown with its kind, still not counted
    page.locator('.cap-kinds button[data-kind="note"]').click()
    expect(shown(page)).to_have_count(1)
    expect(page.locator("#export-save-md")).to_be_disabled()  # nothing to save
    page.locator('.cap-kinds button[data-kind="all"]').click()
    page.evaluate("() => document.getElementById('capture-toast').hidden = true")  # gone
    note.get_by_role("button", name="Restore").click()
    expect(note).to_have_class("capture-row")
    expect(said(page)).to_have_text("Put back.")
    assert path.read_bytes() == before  # the same record, in its place
    expect(page.locator('[data-count="note"]')).to_have_text("1")
    expect(page.locator("#export-count")).to_have_text("Saves the 3 captures shown.")
    page.reload()
    page.wait_for_load_state("load")
    expect(page.locator(f"#capture-{ids['note']} .cp-note")).to_have_text("Ask Sam.")
    expect(page.locator(".capture-row.cancelled")).to_have_count(0)


def test_after_a_reload_a_removed_capture_is_gone_and_no_restore_is_offered(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    made = captured(page, live)
    ids = made["ids"]
    open_captures(page)
    page.locator(f"#capture-{ids['mark']}").get_by_role("button", name="Remove").click()
    expect(page.locator(f"#capture-{ids['mark']}")).to_have_class("capture-row cancelled")
    page.reload()
    page.wait_for_load_state("load")
    expect(page.locator(f"#capture-{ids['mark']}")).to_have_count(0)
    expect(page.get_by_role("button", name="Restore")).to_have_count(0)
    expect(shown(page)).to_have_count(2)
    page.locator("#nav-library").click()  # left and come back: the same
    open_captures(page)
    expect(page.locator(f"#capture-{ids['mark']}")).to_have_count(0)


def test_a_restore_that_cannot_be_written_says_so_and_stays_struck_through(
    signed_in: Page, live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fault injection (#704): a full disk; tried again, it is written."""
    from sci2audio.app import captures as app_captures

    page = signed_in
    made = captured(page, live)
    ids, path = made["ids"], made["file"]
    open_captures(page)
    quote = page.locator(f"#capture-{ids['quote']}")
    quote.get_by_role("button", name="Remove").click()
    expect(quote).to_have_class("capture-row cancelled")
    without = path.read_bytes()

    def full(texts: Any, *, overwrite: bool) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(app_captures, "write_texts", full)
    quote.get_by_role("button", name="Restore").click()
    expect(page.locator("#message")).to_contain_text("sci2audio could not save your captures.")
    expect(quote).to_have_class("capture-row cancelled")
    expect(quote.get_by_role("button", name="Restore")).to_be_visible()
    assert path.read_bytes() == without
    check_axe(page, "captures, a restore not saved")
    monkeypatch.undo()
    quote.get_by_role("button", name="Restore").click()
    expect(quote).to_have_class("capture-row")
    assert ids["quote"] in stored(path)


def test_two_struck_through_in_light_and_dark_and_restore_by_keyboard(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    made = captured(page, live)
    ids = made["ids"]
    open_captures(page)
    for kind in ("mark", "quote"):
        page.locator(f"#capture-{ids[kind]}").get_by_role("button", name="Remove").click()
        expect(page.locator(f"#capture-{ids[kind]}")).to_have_class("capture-row cancelled")
    check_axe(page, "captures, two struck through")  # light and dark
    key = tab_key(page)
    mark = page.locator(f"#capture-{ids['mark']}")
    quote = page.locator(f"#capture-{ids['quote']}")
    mark.get_by_role("button", name="Restore").focus()
    page.keyboard.press(key)  # the next row's Restore: nothing hidden is in between
    expect(quote.get_by_role("button", name="Restore")).to_be_focused()
    page.keyboard.press("Enter")
    expect(quote).to_have_class("capture-row")
    expect(quote.get_by_role("button", name="Remove")).to_be_focused()


def test_a_card_set_with_c_is_shown_removed_and_restored_like_a_note(
    signed_in: Page, live: Live
) -> None:
    """#1691: a card the C key set is a row of the Captures page with its Card Pink flag, its
    front the sentence as printed and its back below it, never a field; Remove and Restore
    treat it as a note; axe is clean in light and dark."""
    page = signed_in
    made = captured(page, live)
    path = made["file"]
    at_sentence(page, 3)
    page.keyboard.press("c")
    page.get_by_role("textbox", name="The back of your card").fill("Why so?")
    page.keyboard.press("Control+Enter")
    expect(page.locator("#capture-said")).to_have_text("Card saved: page 1.")
    before = path.read_bytes()
    [card_id] = [
        c["id"] for c in json.loads(before.decode("utf-8"))["captures"] if c["type"] == "card"
    ]
    open_captures(page)
    card = page.locator(f"#capture-{card_id}")
    expect(card.locator(".flag")).to_have_class("flag f-card")
    expect(card.locator(".cp-kind")).to_have_text("Card to review")
    expect(card.locator("blockquote")).not_to_be_empty()
    expect(card.locator(".cp-note")).to_have_text("Why so?")
    expect(card.locator("textarea, input, [contenteditable]")).to_have_count(0)
    expect(page.locator('[data-count="card"]')).to_have_text("1")
    for theme in ("light", "dark"):
        page.emulate_media(color_scheme=theme)
        check_axe(page, f"captures, a card, {theme}")
    page.emulate_media(color_scheme="light")
    card.get_by_role("button", name="Remove").click()
    expect(card).to_have_class("capture-row cancelled")
    assert card_id not in stored(path)
    expect(said(page)).to_have_text("Card removed.")
    expect(page.locator('[data-count="card"]')).to_have_text("0")
    card.get_by_role("button", name="Restore").click()
    expect(card).to_have_class("capture-row")
    expect(said(page)).to_have_text("Put back.")
    assert path.read_bytes() == before  # the same record, in its place


# ---- card review (#703) ------------------------------------------------------------------------


def with_cards(page: Page, live: Live) -> dict[str, Any]:
    """`captured`, and two cards set through the API as the C key sets them: the first on the
    later sentence, the second on the earlier one, so the file keeps them out of the text's
    order. The page is left on the Listen page."""
    made = captured(page, live)
    data = page.evaluate("() => JSON.parse(document.getElementById('player-data').textContent)")
    firsts = sorted({chunk for chunk, at in enumerate(data["sentences"]) if at == chunk})
    starts = [n for n in firsts if data["chunks"][n][3]][1:3]
    url = f"{live.url}/api/v1/documents/{made['document']}/captures"
    cards = {}
    for name, chunk, text in (
        ("later", starts[1], "Second back."),
        ("earlier", starts[0], "First back."),
    ):
        body = {"type": "card", "chunk": chunk, "audiobook": data["audiobook"], "text": text}
        answer = page.request.post(url, data=body, headers={"Origin": live.url})
        assert answer.status == 201, answer.text()
        cards[name] = answer.json()["id"]
    printed = {
        c["id"]: c["anchor"]["text"]
        for c in json.loads(made["file"].read_text(encoding="utf-8"))["captures"]
    }
    return made | {"cards": cards, "fronts": {k: printed[v] for k, v in cards.items()}}


def front(page: Page) -> Any:
    return page.locator("#review-front")


def back(page: Page) -> Any:
    return page.locator("#review-back")


def test_review_goes_card_by_card_in_document_order_and_writes_nothing(
    signed_in: Page, live: Live
) -> None:
    """#703: the front is the sentence as printed; Space or Enter shows the back; Again (1)
    puts the card at the end of this session's queue, Got it (2) takes it out; with the queue
    empty, "All N cards done" and back to the list. Esc ends the session. No request goes to
    the server and captures.json is never changed."""
    page = signed_in
    made = with_cards(page, live)
    path, fronts = made["file"], made["fronts"]
    before = path.read_bytes()
    open_captures(page)
    start = page.locator("#review-start")
    expect(start).to_be_enabled()
    expect(start).to_have_text("Review cards 2")
    title = page.locator(".capture-group h2").first.inner_text()
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    start.click()
    review = page.get_by_role("region", name="Review cards")
    expect(review).to_be_visible()
    expect(page.locator(".capview")).to_be_hidden()  # no back shown in a row below
    expect(page.locator("#capture-filters")).to_be_hidden()
    expect(start).to_be_hidden()
    # the earlier sentence first: the text's order, not the file's
    expect(front(page)).to_have_text(fronts["earlier"])
    expect(front(page)).to_be_focused()
    expect(page.locator("#review-pos")).to_have_text("1 of 2")
    expect(page.locator("#review-from")).to_have_text(f"From {title}")
    expect(back(page)).to_be_hidden()
    expect(page.get_by_role("button", name="Got it")).to_be_hidden()
    page.keyboard.press(" ")
    expect(back(page)).to_have_text("First back.")
    expect(back(page)).to_be_focused()
    expect(page.get_by_role("button", name="Show the answer")).to_be_hidden()
    page.keyboard.press("1")  # Again: to the end of the queue
    expect(front(page)).to_have_text(fronts["later"])
    expect(front(page)).to_be_focused()
    expect(back(page)).to_be_hidden()
    expect(page.locator("#review-pos")).to_have_text("1 of 2")
    page.keyboard.press("2")  # Got it waits for the answer
    expect(front(page)).to_have_text(fronts["later"])
    page.keyboard.press("Enter")
    expect(back(page)).to_have_text("Second back.")
    page.keyboard.press("2")  # Got it: out of the queue
    expect(front(page)).to_have_text(fronts["earlier"])
    expect(page.locator("#review-pos")).to_have_text("2 of 2")
    page.get_by_role("button", name="Show the answer").click()
    expect(back(page)).to_have_text("First back.")
    page.get_by_role("button", name="Got it").click()
    expect(page.locator("#message")).to_have_text("All 2 cards done.")
    expect(review).to_be_hidden()
    expect(page.locator(".capview")).to_be_visible()
    expect(page.locator("#capture-filters")).to_be_visible()
    expect(start).to_be_focused()
    # Done for now (Esc) ends a session at any card
    start.click()
    expect(front(page)).to_have_text(fronts["earlier"])
    page.keyboard.press(" ")
    page.keyboard.press("Escape")
    expect(review).to_be_hidden()
    expect(start).to_be_focused()
    start.click()  # a new session starts from the first card, its answer hidden
    expect(front(page)).to_have_text(fronts["earlier"])
    expect(back(page)).to_be_hidden()
    page.get_by_role("button", name="Done for now").click()
    expect(review).to_be_hidden()
    assert [url for url in asked if "/api/" in url] == []
    assert path.read_bytes() == before


def test_review_takes_the_cards_kept_in_view_and_keys_switched_off_leave_the_buttons(
    signed_in: Page, live: Live
) -> None:
    """The cards of the documents in view, whatever type is shown, and never one removed;
    with the page's keys switched off, 1 and 2 do nothing and the buttons say no key, while
    Space, Enter and Esc work as on any button (#394)."""
    page = signed_in
    made = with_cards(page, live)
    open_captures(page)
    start = page.locator("#review-start")
    page.locator('.cap-kinds button[data-kind="note"]').click()
    expect(start).to_have_text("Review cards 2")
    page.locator(f"#capture-{made['ids']['note']}").get_by_role("button", name="Remove").click()
    page.locator('.cap-kinds button[data-kind="card"]').click()
    page.locator(f"#capture-{made['cards']['earlier']}").get_by_role(
        "button", name="Remove"
    ).click()
    expect(said(page)).to_have_text("Card removed.")
    expect(start).to_have_text("Review cards 1")
    start.click()
    expect(front(page)).to_have_text(made["fronts"]["later"])
    expect(page.locator("#review-pos")).to_have_text("1 of 1")
    expect(page.locator("#capture-toast")).to_be_hidden()
    page.keyboard.press("Enter")
    page.keyboard.press("2")
    expect(page.locator("#message")).to_have_text("The card is done.")
    # removed, the last card leaves nothing to review
    page.locator(f"#capture-{made['cards']['later']}").get_by_role("button", name="Remove").click()
    expect(start).to_have_text("Review cards 0")
    expect(start).to_be_disabled()
    page.locator(f"#capture-{made['cards']['later']}").get_by_role("button", name="Restore").click()
    expect(start).to_be_enabled()
    # the keys switched off
    page.goto(f"{live.url}/appearance?keys=off&back=/captures")
    expect(page.locator("html")).to_have_attribute("data-keys", "off")
    start = page.locator("#review-start")
    expect(start).to_be_enabled()
    start.click()
    expect(page.locator("#review-again kbd, #review-got kbd")).to_have_count(0)
    page.keyboard.press(" ")
    expect(back(page)).to_be_visible()
    page.keyboard.press("2")
    expect(back(page)).to_be_visible()  # still the same card
    page.get_by_role("button", name="Got it").focus()
    page.keyboard.press("Enter")
    expect(page.locator("#message")).to_have_text("The card is done.")
    start.click()
    page.keyboard.press("Escape")
    expect(page.get_by_role("region", name="Review cards")).to_be_hidden()


def test_review_with_axe_in_light_dark_and_german_and_nothing_moves(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    with_cards(page, live)
    page.emulate_media(reduced_motion="reduce")
    open_captures(page)
    page.locator("#review-start").click()
    check_axe(page, "card review, the front")
    page.keyboard.press(" ")
    expect(back(page)).to_be_visible()
    check_axe(page, "card review, the back")
    assert page.evaluate("() => document.getAnimations().length") == 0
    durations = page.evaluate(
        """() => [...document.querySelectorAll('#card-review, #card-review *')]
            .map((e) => getComputedStyle(e).transitionDuration)"""
    )
    assert set(durations) <= {"0s"}, set(durations)
    sizes = page.evaluate(
        """() => ['#review-front', '#review-back'].map((s) => {
            const style = getComputedStyle(document.querySelector(s));
            return [style.fontSize, style.fontFamily.split(',')[0].replaceAll('"', '')];
        })"""
    )
    assert sizes == [["24px", "Literata"], ["17px", "Literata"]], sizes
    page.emulate_media(reduced_motion="no-preference")
    page.set_extra_http_headers({"Accept-Language": "de"})
    page.goto(f"{live.url}/captures")
    start = page.locator("#review-start")
    expect(start).to_have_text("Karten wiederholen 2")
    start.click()
    expect(page.locator("#review-pos")).to_have_text("1 von 2")
    expect(page.get_by_role("button", name="Antwort zeigen")).to_be_visible()
    page.keyboard.press(" ")
    expect(page.get_by_role("button", name="Nochmal")).to_be_visible()
    expect(page.get_by_role("button", name="Gewusst")).to_be_visible()
    expect(page.get_by_role("button", name="Für jetzt fertig")).to_be_visible()
    check_axe(page, "card review, German")
    page.keyboard.press("2")
    page.keyboard.press(" ")
    page.keyboard.press("2")
    expect(page.locator("#message")).to_have_text("Alle 2 Karten fertig.")
    page.set_extra_http_headers({})


# ---- a note's text and a card's back, edited in their row (#1727) -----------------------------


def texts_in(path: Path) -> dict[str, str]:
    return {c["id"]: c["text"] for c in json.loads(path.read_text(encoding="utf-8"))["captures"]}


def test_edit_saves_with_ctrl_enter_cancels_with_esc_and_emptied_removes_with_undo(
    signed_in: Page, live: Live
) -> None:
    """#1727: the Listen page's box in the row: ⌘/Ctrl+Enter saves through the same endpoint,
    Esc cancels, the focus comes back to Edit; a card's front stays the sentence, never a
    field; emptied and saved, the capture is removed, struck through with Restore, and the
    toast's Undo puts it back as it was."""
    page = signed_in
    made = with_cards(page, live)
    ids, cards, path = made["ids"], made["cards"], made["file"]
    open_captures(page)
    note = page.locator(f"#capture-{ids['note']}")
    edit = note.get_by_role("button", name="Edit note")
    expect(edit).to_be_enabled()
    for kind in ("mark", "quote"):  # no text of their own
        expect(page.locator(f"#capture-{ids[kind]} [data-edit]")).to_have_count(0)
    edit.focus()
    page.keyboard.press("Enter")
    box = note.get_by_role("textbox", name="Your note on this sentence")
    expect(box).to_be_focused()
    expect(box).to_have_value("Ask Sam.")
    expect(note).to_contain_text(re.compile(r"(⌘|Ctrl)\+Enter saves, Esc cancels"))
    expect(note).not_to_contain_text("Paused while you write")  # no voice on this page
    expect(note.locator(".cp-note")).to_be_hidden()
    expect(note.get_by_role("button", name="Remove")).to_be_hidden()
    box.fill("1 and 2 and space are letters here")
    page.keyboard.press("Control+Enter")
    expect(said(page)).to_have_text("Note saved: page 1.")
    expect(page.locator("#capture-toast-flag")).to_have_class("flag f-note")
    expect(note.locator("textarea")).to_have_count(0)
    expect(note.locator(".cp-note")).to_have_text("1 and 2 and space are letters here")
    expect(edit).to_be_focused()
    assert texts_in(path)[ids["note"]] == "1 and 2 and space are letters here"
    # Esc leaves it as it was, and nothing is sent
    page.keyboard.press("Enter")
    box.fill("Not this.")
    page.keyboard.press("Escape")
    expect(note.locator("textarea")).to_have_count(0)
    expect(note.locator(".cp-note")).to_have_text("1 and 2 and space are letters here")
    expect(edit).to_be_focused()
    assert texts_in(path)[ids["note"]] == "1 and 2 and space are letters here"
    # a card's back, by its Save button; the front stays the sentence as printed
    card = page.locator(f"#capture-{cards['earlier']}")
    front = card.locator("blockquote").inner_text()
    card.get_by_role("button", name="Edit card").click()
    back = card.get_by_role("textbox", name="The back of your card")
    expect(back).to_be_focused()
    expect(back).to_have_value("First back.")
    expect(card.locator("textarea, input, [contenteditable]")).to_have_count(1)
    back.fill("Who wrote it?")
    card.get_by_role("button", name="Save", exact=True).click()
    expect(said(page)).to_have_text("Card saved: page 1.")
    expect(card.locator(".cp-note")).to_have_text("Who wrote it?")
    expect(card.locator("blockquote")).to_have_text(front)
    assert texts_in(path)[cards["earlier"]] == "Who wrote it?"
    # the review shows the back as saved
    page.locator("#review-start").click()
    expect(page.locator("#review-front")).to_have_text(made["fronts"]["earlier"])
    page.keyboard.press(" ")
    expect(page.locator("#review-back")).to_have_text("Who wrote it?")
    page.keyboard.press("Escape")
    # emptied and saved, the card is removed, with Undo
    card.get_by_role("button", name="Edit card").click()
    back.fill("  ")
    page.keyboard.press("Control+Enter")
    expect(said(page)).to_have_text("Card removed.")
    expect(card).to_have_class("capture-row cancelled")
    expect(card.locator("textarea")).to_have_count(0)
    expect(card.get_by_role("button", name="Restore")).to_be_focused()
    expect(card.get_by_role("button", name="Edit card")).to_be_hidden()
    expect(page.locator("#review-start")).to_have_text("Review cards 1")
    assert cards["earlier"] not in texts_in(path)
    page.locator("#capture-undo").click()
    expect(said(page)).to_have_text("Put back.")
    expect(card).to_have_class("capture-row")
    expect(card.locator(".cp-note")).to_have_text("Who wrote it?")
    expect(card.get_by_role("button", name="Edit card")).to_be_visible()
    assert texts_in(path)[cards["earlier"]] == "Who wrote it?"


def test_one_box_at_a_time_and_the_review_waits_for_it(signed_in: Page, live: Live) -> None:
    """#1727: a draft is never thrown away without asking: while a box is open, another
    row's Edit and Review cards go back to it and say so; a filter leaves its row shown.
    Saved or cancelled, the review opens as before (#703)."""
    page = signed_in
    made = with_cards(page, live)
    ids, cards = made["ids"], made["cards"]
    open_captures(page)
    note = page.locator(f"#capture-{ids['note']}")
    note.get_by_role("button", name="Edit note").click()
    box = note.get_by_role("textbox", name="Your note on this sentence")
    box.fill("A draft.")
    page.locator(f"#capture-{cards['later']}").get_by_role("button", name="Edit card").click()
    expect(box).to_be_focused()
    expect(page.locator("#message")).to_have_text(
        "Your note is still open. Save it or cancel it first."
    )
    expect(page.locator(".capture-row textarea")).to_have_count(1)
    page.locator("#review-start").click()
    expect(page.get_by_role("region", name="Review cards")).to_be_hidden()
    expect(box).to_be_focused()
    expect(box).to_have_value("A draft.")
    # a filter that leaves the note out keeps its open row shown
    page.locator('.cap-kinds button[data-kind="card"]').click()
    expect(note).to_be_visible()
    expect(box).to_have_value("A draft.")
    expect(page.locator(f"#capture-{ids['quote']}")).to_be_hidden()
    box.focus()
    page.keyboard.press("Escape")
    expect(note).to_be_hidden()  # closed, the filter has its way
    expect(page.locator("#captures-title")).to_be_focused()
    page.locator("#review-start").click()
    expect(page.get_by_role("region", name="Review cards")).to_be_visible()
    page.keyboard.press("Escape")


def test_edit_with_axe_in_light_dark_and_german(signed_in: Page, live: Live) -> None:
    page = signed_in
    made = with_cards(page, live)
    open_captures(page)
    note = page.locator(f"#capture-{made['ids']['note']}")
    note.get_by_role("button", name="Edit note").click()
    expect(note.locator("textarea")).to_be_focused()
    check_axe(page, "captures, a note's box open")
    note.locator("textarea").press("Escape")
    page.set_extra_http_headers({"Accept-Language": "de"})
    page.goto(f"{live.url}/captures")
    card = page.locator(f"#capture-{made['cards']['earlier']}")
    card.get_by_role("button", name="Karte bearbeiten").click()
    back = card.get_by_role("textbox", name="Die Rückseite Ihrer Karte")
    expect(back).to_be_focused()
    expect(card.get_by_role("button", name="Speichern", exact=True)).to_be_visible()
    expect(card.get_by_role("button", name="Abbrechen")).to_be_visible()
    check_axe(page, "captures, a card's box open, German")
    back.fill("Wer schrieb das?")
    page.keyboard.press("Control+Enter")
    expect(said(page)).to_have_text("Karte gespeichert: Seite 1.")
    page.set_extra_http_headers({})
