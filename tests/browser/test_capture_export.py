"""The Captures page's files (#399, ADR-008 2.1 item 7, D-850): Obsidian (Markdown), the
table (CSV) and the cards for Anki (#1692), Zotero (RIS) on hold (#1050), each saved into a
folder typed beside it; a
file already there is replaced only after "Replace it", "Keep it" and Escape leave it; a
folder that is not there is named. By keyboard, with axe in light, dark and German, reduced
motion, no highlighter on a button, and at 1440 and 1280 px."""

from __future__ import annotations

import errno
import json
import unicodedata
from pathlib import Path

import pytest
from playwright.sync_api import Page, Route, expect
from test_captures_page import HIGHLIGHTERS, captured, open_captures, shown

from conftest import Live, check_axe, click_focuses, tab_key


def folder_of(live: Live) -> Path:
    folder = Path(live.config.work_root).parent / "exports"
    folder.mkdir(exist_ok=True)
    return folder


def state(page: Page, form: str) -> object:
    return page.locator(f"#export-state-{form}")


def test_the_files_offered_are_obsidian_the_table_and_anki_in_english_and_german(
    signed_in: Page, live: Live
) -> None:
    """#1050: the Zotero export is on hold by Colin's decision (24 Nov 2026), so the page
    offers no RIS file; the API's `ris` format and its writer stay."""
    page = signed_in
    captured(page, live)
    open_captures(page)
    targets = page.locator("#capture-export .target")
    offered = (("en", ["Obsidian", "Table", "Anki"]), ("de", ["Obsidian", "Tabelle", "Anki"]))
    for language, names in offered:
        page.set_extra_http_headers({"Accept-Language": language})
        page.reload()
        page.wait_for_load_state("load")
        expect(page.locator("html")).to_have_attribute("lang", language)
        expect(targets).to_have_count(3)
        expect(targets.locator("h3")).to_have_text(names)
        formats = targets.evaluate_all("(ts) => ts.map((t) => t.dataset.format)")
        assert formats == ["md", "csv", "anki"]
        expect(page.locator("#export-folder-ris")).to_have_count(0)
        expect(page.locator("#capture-export")).not_to_contain_text("Zotero")
        expect(page.locator("#capture-export")).not_to_contain_text("RIS")
    page.set_extra_http_headers({})


def add_card(file: Path) -> None:
    """A card on the quote's sentence, written into the file as the C key will (#1691)."""
    data = json.loads(file.read_text(encoding="utf-8"))
    quote = next(c for c in data["captures"] if c["type"] == "quote")
    back = "What does it say?\nThis."
    data["captures"].append({**quote, "id": "00000000000000cd", "type": "card", "text": back})
    data["version"] = 2
    file.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def test_the_anki_file_saves_the_cards_shown_and_nothing_without_one(
    signed_in: Page, live: Live
) -> None:
    """#1692: the Anki target saves the cards alone, so its buttons are off while the
    filters show none; with a card it saves `Captures-anki.txt` and asks before replacing
    it. By keyboard, with axe in light and dark."""
    page = signed_in
    made = captured(page, live)
    open_captures(page)
    folder = folder_of(live)
    save, save_as = page.locator("#export-save-anki"), page.locator("#export-save-as-anki")
    expect(page.locator("#export-folder-anki")).to_have_accessible_name("Folder Anki")
    expect(save).to_have_text("Save Anki file")
    expect(save).to_be_disabled()
    expect(save_as).to_be_disabled()
    expect(page.locator("#export-save-md")).to_be_enabled()
    add_card(made["file"])
    page.reload()
    page.wait_for_load_state("load")
    expect(page.locator("button[data-remove]").first).to_be_enabled()
    expect(page.locator('.cap-kinds [data-count="card"]')).to_have_text("1")
    expect(save).to_be_enabled()
    expect(save_as).to_be_enabled()
    # a filter that shows no card: nothing to save for Anki, the others still save
    page.locator('.cap-kinds button[data-kind="note"]').click()
    expect(page.locator('.cap-kinds [data-count="card"]')).to_have_text("1")
    expect(save).to_be_disabled()
    expect(page.locator("#export-save-md")).to_be_enabled()
    page.locator('.cap-kinds button[data-kind="card"]').click()
    expect(shown(page)).to_have_count(1)
    expect(page.locator("#export-count")).to_have_text("Saves the capture shown.")
    expect(save).to_be_enabled()
    # by keyboard: the folder typed, Enter saves
    field = page.locator("#export-folder-anki")
    field.fill(str(folder))
    field.press("Enter")
    expect(state(page, "anki")).to_have_text(f"Saved as Captures-anki.txt in {folder}.")
    target = folder / "Captures-anki.txt"
    lines = target.read_text(encoding="utf-8").split("\n")
    assert lines[:3] == ["#separator:tab", "#html:false", "#tags column:3"]
    assert lines[3].endswith("\tWhat does it say? This.\tsci2audio paper")
    assert lines[4:] == [""]
    # there already: asked first, kept on "Keep it"
    target.write_bytes(b"mine")
    save.focus()
    page.keyboard.press("Enter")
    ask = page.locator("#export-ask-anki")
    expect(ask).to_be_visible()
    expect(ask.locator(".ask-title")).to_have_text("Captures-anki.txt is in this folder already.")
    check_axe(page, "the Anki file's question")
    ask.get_by_role("button", name="Keep it").click()
    expect(state(page, "anki")).to_have_text("Nothing saved. Captures-anki.txt stays as it was.")
    assert target.read_bytes() == b"mine"


def test_save_ask_before_replacing_keep_and_a_missing_folder(signed_in: Page, live: Live) -> None:
    page = signed_in
    captured(page, live)
    open_captures(page)
    folder = folder_of(live)
    aside = page.locator("#capture-export")
    expect(aside.get_by_role("heading", level=2)).to_have_text("Save as files")
    expect(page.locator("#export-count")).to_have_text("Saves the 3 captures shown.")
    # the filters choose what is saved
    page.locator('.cap-kinds button[data-kind="quote"]').click()
    expect(page.locator("#export-count")).to_have_text("Saves the capture shown.")
    page.locator('.cap-kinds button[data-kind="all"]').click()
    expect(page.locator("#export-count")).to_have_text("Saves the 3 captures shown.")
    # each folder field is named by its target
    for form, name in (("md", "Obsidian"), ("csv", "Table")):
        expect(page.locator(f"#export-folder-{form}")).to_have_accessible_name(f"Folder {name}")
    # Obsidian: saved into the folder typed
    page.locator("#export-folder-md").fill(str(folder))
    save = page.locator("#export-save-md")
    expect(save).to_have_text("Save Markdown file")
    save.click()
    expect(state(page, "md")).to_have_text(f"Saved as Captures.md in {folder}.")
    expect(state(page, "md")).to_have_attribute("data-state", "saved")
    target = folder / "Captures.md"
    assert target.read_bytes().startswith(b"# ")
    # again: the file is there, so the target asks, and nothing is written yet
    target.write_bytes(b"mine")
    save.click()
    ask = page.locator("#export-ask-md")
    expect(ask).to_be_visible()
    expect(page.locator("#export-ask-md-title")).to_have_text(
        "Captures.md is in this folder already."
    )
    expect(page.locator("#export-ask-md-title")).to_be_focused()
    assert target.read_bytes() == b"mine"
    ask.get_by_role("button", name="Keep it").click()
    expect(ask).to_be_hidden()
    expect(state(page, "md")).to_have_text("Nothing saved. Captures.md stays as it was.")
    expect(save).to_be_focused()
    assert target.read_bytes() == b"mine"
    # only "Replace it" replaces it
    save.click()
    ask.get_by_role("button", name="Replace it").click()
    expect(state(page, "md")).to_have_text(f"Saved as Captures.md in {folder}.")
    assert target.read_bytes().startswith(b"# ")
    expect(save).to_be_focused()
    # the table starts in the default folder, the audiobook folder; into a folder that is
    # not there: named, nothing made
    expect(page.locator("#export-folder-csv")).to_have_value(str(live.config.output_folder))
    missing = folder / "not-there"
    page.locator("#export-folder-csv").fill(str(missing))
    page.locator("#export-save-csv").click()
    expect(state(page, "csv")).to_contain_text("Not saved. That folder does not exist")
    expect(state(page, "csv")).to_have_attribute("data-state", "failed")
    assert not missing.exists()
    page.locator("#export-folder-csv").fill(str(folder))
    page.locator("#export-save-csv").click()
    expect(state(page, "csv")).to_have_text(f"Saved as Captures.csv in {folder}.")
    assert sorted(p.name for p in folder.iterdir()) == ["Captures.csv", "Captures.md"]
    assert live.outside == []  # no request left the test server


def test_replace_it_replaces_only_the_file_the_question_named(signed_in: Page, live: Live) -> None:
    """A question about folder A ends as kept when another folder is typed or the filters
    change, so its "Replace it" can never reach B's file or another file name; and the
    request it sends is the one asked about, with the file and folder the server named."""
    page = signed_in
    made = captured(page, live)
    open_captures(page)
    a, b = folder_of(live) / "a", folder_of(live) / "b"
    for folder in (a, b):
        folder.mkdir()
        (folder / "Captures.md").write_bytes(b"mine")
        (folder / "paper.md").write_bytes(b"mine too")
    field, save = page.locator("#export-folder-md"), page.locator("#export-save-md")
    ask = page.locator("#export-ask-md")
    field.fill(str(a))
    save.click()
    expect(ask).to_be_visible()
    field.fill(str(b))  # another folder typed: the question was about A
    expect(ask).to_be_hidden()
    expect(state(page, "md")).to_have_text("Nothing saved. Captures.md stays as it was.")
    # a filter changed: the question was about what was shown before
    save.click()
    expect(ask).to_be_visible()
    page.locator("#capture-from").select_option(made["document"])
    expect(ask).to_be_hidden()
    page.locator('.cap-kinds button[data-kind="quote"]').click()
    save.click()
    expect(page.locator("#export-ask-md-title")).to_have_text("paper.md is in this folder already.")
    page.locator('.cap-kinds button[data-kind="all"]').click()
    expect(ask).to_be_hidden()
    for folder in (a, b):
        assert (folder / "Captures.md").read_bytes() == b"mine"
        assert (folder / "paper.md").read_bytes() == b"mine too"
    # the yes sends the request asked about: B, the one document, quotes only
    page.locator('.cap-kinds button[data-kind="quote"]').click()
    save.click()
    with page.expect_request("**/api/v1/captures/export") as sent:
        ask.get_by_role("button", name="Replace it").click()
    assert sent.value.post_data_json == {
        "format": "md",
        "folder": str(b),
        "type": "quote",
        "document": made["document"],
        "file": "paper.md",
        "overwrite": True,
    }
    expect(state(page, "md")).to_have_text(f"Saved as paper.md in {b}.")
    assert (b / "paper.md").read_bytes().startswith(b"# ")
    assert (b / "Captures.md").read_bytes() == b"mine"
    assert (a / "paper.md").read_bytes() == b"mine too"


def test_an_answer_that_comes_after_the_folder_or_a_filter_changed_asks_nothing(
    signed_in: Page, live: Live
) -> None:
    """The request is held while the person types another folder or picks another type: the
    409 that then comes is about a request the page no longer shows, so no question opens
    and no "Replace it" can reach the old target."""
    page = signed_in
    captured(page, live)
    open_captures(page)
    a, b = folder_of(live) / "a", folder_of(live) / "b"
    for folder in (a, b):
        folder.mkdir()
        (folder / "Captures.md").write_bytes(b"mine")
    held: list[Route] = []

    def hold(route: Route) -> None:
        held.append(route)

    page.route("**/api/v1/captures/export", hold)
    field, save = page.locator("#export-folder-md"), page.locator("#export-save-md")
    ask = page.locator("#export-ask-md")
    kept = "Nothing saved. Captures.md stays as it was."
    for change in ("folder", "type"):
        field.fill(str(a))
        save.click()
        expect(state(page, "md")).to_have_text("Saving…")
        for _ in range(200):  # the handler runs while the page is waited on
            if held:
                break
            page.wait_for_timeout(25)
        assert len(held) == 1, change
        if change == "folder":
            field.fill(str(b))
        else:
            page.locator('.cap-kinds button[data-kind="quote"]').click()
        held.pop().continue_()
        expect(state(page, "md")).to_have_text(kept)
        expect(ask).to_be_hidden()
        page.locator('.cap-kinds button[data-kind="all"]').click()
    page.unroute("**/api/v1/captures/export")
    for folder in (a, b):
        assert (folder / "Captures.md").read_bytes() == b"mine"
    # unchanged while it was on its way: the question comes as before
    field.fill(str(a))
    save.click()
    expect(ask).to_be_visible()


def refuse_replace(monkeypatch: pytest.MonkeyPatch, *, windows: bool) -> None:
    """Replacing refused after the new file was written: on Windows as a sharing violation
    (winerror 32) while another program holds the file, elsewhere as a sticky folder or an
    immutable file refuses it (#990, #1003)."""
    from sci2audio.app import files
    from sci2audio.web import api

    def refused(partial: Path | str, target: Path | str) -> None:
        error = PermissionError(errno.EACCES, "Access is denied", str(partial), None, str(target))
        error.winerror = 32 if windows else None  # type: ignore[attr-defined]
        raise error

    monkeypatch.setattr(files, "_replace_once", refused)
    monkeypatch.setattr(api, "_IS_WINDOWS", windows)


def test_replacing_a_file_another_program_holds_open_names_the_file(
    signed_in: Page, live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#990: "Replace it" on a file another program holds open (as Windows refuses it, no
    real Excel) names that file and asks to close it there; the old file stays."""
    page = signed_in
    captured(page, live)
    open_captures(page)
    folder = folder_of(live)
    target = folder / "Captures.csv"
    target.write_bytes(b"open in Excel")
    refuse_replace(monkeypatch, windows=True)
    page.locator("#export-folder-csv").fill(str(folder))
    page.locator("#export-save-csv").click()
    page.locator("#export-ask-csv").get_by_role("button", name="Replace it").click()
    expect(state(page, "csv")).to_contain_text(
        "Not saved. Captures.csv is probably open in another program, so it was not replaced"
        " and stays as it was. Close it there and try again."
    )
    expect(state(page, "csv")).not_to_contain_text("may not write into that folder")
    expect(state(page, "csv")).to_have_attribute("data-state", "failed")
    assert target.read_bytes() == b"open in Excel"
    assert sorted(p.name for p in folder.iterdir()) == ["Captures.csv"]
    check_axe(page, "captures, a file held open")


def test_a_replace_refused_on_macos_or_linux_blames_no_other_program(
    signed_in: Page, live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1003: an open file never blocks a replace there, so the page says the file may
    not be replaced, never that another program holds it; the old file stays. It names
    the file, as a file held open is named (#1014), in English and German."""
    page = signed_in
    captured(page, live)
    open_captures(page)
    folder = folder_of(live)
    target = folder / "Captures.csv"
    target.write_bytes(b"old")
    refuse_replace(monkeypatch, windows=False)
    page.locator("#export-folder-csv").fill(str(folder))
    page.locator("#export-save-csv").click()
    page.locator("#export-ask-csv").get_by_role("button", name="Replace it").click()
    expect(state(page, "csv")).to_contain_text(
        "Not saved. sci2audio may not replace Captures.csv, so it stays as it was."
    )
    expect(state(page, "csv")).not_to_contain_text("another program")
    expect(state(page, "csv")).to_have_attribute("data-state", "failed")
    assert target.read_bytes() == b"old"
    assert sorted(p.name for p in folder.iterdir()) == ["Captures.csv"]
    page.set_extra_http_headers({"Accept-Language": "de"})
    page.reload()
    page.wait_for_load_state("load")
    expect(page.locator("#export-save-csv")).to_be_enabled()  # the script is in
    german = folder / "Fundstücke.csv"  # the German name of a file of all documents
    german.write_bytes(b"alt")
    page.locator("#export-folder-csv").fill(str(folder))
    page.locator("#export-save-csv").click()
    page.locator("#export-ask-csv").get_by_role("button", name="Ersetzen").click()
    expect(state(page, "csv")).to_contain_text(
        "Nicht gespeichert. sci2audio darf Fundstücke.csv nicht ersetzen, daher bleibt sie,"
        " wie sie war."
    )
    expect(state(page, "csv")).not_to_contain_text("anderen Programm")
    assert german.read_bytes() == b"alt"
    check_axe(page, "captures, a replace refused, German")
    page.set_extra_http_headers({})


def test_the_files_by_keyboard(signed_in: Page, live: Live) -> None:
    page = signed_in
    captured(page, live)
    open_captures(page)
    folder = folder_of(live)
    key = tab_key(page)
    field = page.locator("#export-folder-md")
    field.fill(str(folder))
    page.keyboard.press(key)
    expect(page.locator("#export-save-md")).to_be_focused()
    page.keyboard.press("Enter")
    expect(state(page, "md")).to_have_text(f"Saved as Captures.md in {folder}.")
    # Enter in the field saves too; the file is there, so the question comes, Escape keeps
    field.focus()
    page.keyboard.press("Enter")
    expect(page.locator("#export-ask-md-title")).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.locator("#export-ask-md")).to_be_hidden()
    expect(state(page, "md")).to_have_text("Nothing saved. Captures.md stays as it was.")
    expect(page.locator("#export-save-md")).to_be_focused()
    # the question's buttons in order: Replace it, then Keep it
    (folder / "Captures.md").write_text("mine", encoding="utf-8")
    page.keyboard.press("Enter")
    expect(page.locator("#export-ask-md-title")).to_be_focused()
    page.keyboard.press(key)
    expect(page.get_by_role("button", name="Replace it")).to_be_focused()
    page.keyboard.press(key)
    expect(page.get_by_role("button", name="Keep it")).to_be_focused()
    page.keyboard.press("Shift+" + key)
    page.keyboard.press("Enter")
    expect(state(page, "md")).to_have_text(f"Saved as Captures.md in {folder}.")
    assert (folder / "Captures.md").read_text(encoding="utf-8").startswith("# ")


def test_axe_in_light_dark_and_german_with_the_question_open(signed_in: Page, live: Live) -> None:
    page = signed_in
    captured(page, live)
    open_captures(page)
    folder = folder_of(live)
    (folder / "Captures.csv").write_bytes(b"mine")
    page.locator("#export-folder-csv").fill(str(folder))
    page.locator("#export-save-csv").click()
    expect(page.locator("#export-ask-csv")).to_be_visible()
    page.locator("#export-folder-md").fill("not a full path")
    page.locator("#export-save-md").click()
    expect(state(page, "md")).to_contain_text("Not saved. Type a full path for the folder.")
    check_axe(page, "captures, the files with a question and a refusal")  # light and dark
    page.set_extra_http_headers({"Accept-Language": "de"})
    page.goto(f"{live.url}/captures")
    expect(page.locator("#capture-export h2")).to_have_text("Als Dateien speichern")
    expect(page.locator("#export-count")).to_have_text("Speichert die 3 gezeigten Fundstücke.")
    expect(page.locator("#export-csv h3")).to_have_text("Tabelle")
    expect(state(page, "csv")).to_have_text("Noch nicht gespeichert")
    page.locator("#export-folder-csv").fill(str(folder))
    page.locator("#export-save-csv").click()
    expect(state(page, "csv")).to_have_text(f"Gespeichert als Fundstücke.csv in {folder}.")
    page.locator("#export-save-csv").click()
    expect(page.locator("#export-ask-csv-title")).to_have_text(
        "Fundstücke.csv liegt schon in diesem Ordner."
    )
    expect(page.get_by_role("button", name="Ersetzen")).to_be_visible()
    expect(page.get_by_role("button", name="Behalten")).to_be_visible()
    check_axe(page, "captures, the files, German")
    page.set_extra_http_headers({})


def test_reduced_motion_no_highlighter_and_every_state_with_an_icon(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    captured(page, live)
    page.emulate_media(reduced_motion="reduce")
    open_captures(page)
    folder = folder_of(live)
    page.locator("#export-folder-md").fill(str(folder))
    page.locator("#export-save-md").click()
    expect(state(page, "md")).to_have_attribute("data-state", "saved")
    page.locator("#export-save-md").click()
    expect(page.locator("#export-ask-md")).to_be_visible()
    page.locator("#export-folder-csv").fill(str(folder / "gone"))
    page.locator("#export-save-csv").click()
    expect(state(page, "csv")).to_have_attribute("data-state", "failed")
    assert page.evaluate("() => document.getAnimations().length") == 0
    durations = page.evaluate(
        """() => [...document.querySelectorAll('#capture-export *')]
            .map((e) => getComputedStyle(e).transitionDuration)"""
    )
    assert set(durations) <= {"0s"}, set(durations)
    page.emulate_media(reduced_motion="no-preference")
    highlighters = set(page.evaluate(HIGHLIGHTERS))
    colours = page.evaluate(
        """() => [...document.querySelectorAll('#capture-export, #capture-export *')]
            .flatMap((e) => [getComputedStyle(e).backgroundColor, getComputedStyle(e).color])"""
    )
    assert not set(colours) & highlighters
    # every state: an icon and a word (saved, never, failed, and the question)
    for form in ("md", "csv"):
        expect(state(page, form).locator("svg")).to_have_count(1)
        expect(state(page, form)).not_to_be_empty()
    expect(page.locator("#export-ask-md > svg")).to_have_count(1)
    for target in page.locator("#capture-export .target").all():
        expect(target.locator("h3 svg")).to_have_count(1)
        expect(target.locator("button[data-export] svg")).to_have_count(1)


def test_at_1440_and_1280_px_beside_the_list_and_below_it_when_narrower(
    signed_in: Page, live: Live
) -> None:
    """In light and dark, English and German."""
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
                rows = page.locator(".cap-main").bounding_box()
                aside = page.locator("#capture-export").bounding_box()
                assert rows is not None
                assert aside is not None
                if width >= 1280:
                    assert aside["x"] >= rows["x"] + rows["width"], where  # beside the list
                else:
                    assert aside["y"] >= rows["y"] + rows["height"], where  # under it
                for form in ("md", "csv"):
                    box = page.locator(f"#export-folder-{form}").bounding_box()
                    assert box is not None
                    assert box["x"] + box["width"] <= aside["x"] + aside["width"] + 1, where
    page.emulate_media(color_scheme="light")
    page.set_extra_http_headers({})
    page.set_viewport_size({"width": 1280, "height": 720})


def pasted(page: Page) -> str:
    """The clipboard's text, pasted by keyboard into a box of the page's own: the page may
    not read the clipboard (`clipboard-read=()`), and a person's paste is no read."""
    page.evaluate(
        """() => { const box = document.createElement("textarea");
            box.id = "pasted"; document.body.append(box); box.focus(); }"""
    )
    page.keyboard.press("ControlOrMeta+V")
    text: str = page.locator("#pasted").input_value()
    page.evaluate("() => document.getElementById('pasted').remove()")
    return text


@pytest.mark.only_browser("chromium")
def test_copy_puts_the_markdown_file_s_text_on_the_clipboard_in_english_and_german(
    signed_in: Page, live: Live
) -> None:
    """#1048: Copy beside the Obsidian file puts exactly the text that file holds on the
    clipboard, for the same filters and in the page's language, and says how many."""
    page = signed_in
    page.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=live.url)
    captured(page, live)
    open_captures(page)
    folder = folder_of(live)
    copy = page.locator("#export-copy-md")
    expect(copy).to_have_text("Copy")
    copy.click()
    expect(state(page, "md")).to_have_text("Copied 3 captures.")
    expect(state(page, "md")).to_have_attribute("data-state", "copied")
    text = pasted(page)
    page.locator("#export-folder-md").fill(str(folder))
    page.locator("#export-save-md").click()
    expect(state(page, "md")).to_have_text(f"Saved as Captures.md in {folder}.")
    assert text == (folder / "Captures.md").read_text(encoding="utf-8")
    assert text.startswith("# ")
    check_axe(page, "captures, copied")
    page.set_extra_http_headers({"Accept-Language": "de"})
    page.reload()
    page.wait_for_load_state("load")
    expect(copy).to_be_enabled()  # the script is in
    page.locator('.cap-kinds button[data-kind="quote"]').click()
    expect(copy).to_have_text("Kopieren")
    copy.click()
    expect(state(page, "md")).to_have_text("Das Fundstück ist kopiert.")
    text = pasted(page)
    page.locator("#export-folder-md").fill(str(folder))
    page.locator("#export-save-md").click()
    expect(state(page, "md")).to_contain_text("Gespeichert als")
    [saved] = [p for p in folder.iterdir() if p.name not in ("Captures.md",)]
    assert text == saved.read_text(encoding="utf-8")
    assert "Zitat" in text
    check_axe(page, "captures, copied, German")
    page.set_extra_http_headers({})


@pytest.mark.only_browser("chromium")
def test_a_refused_clipboard_is_said_and_nothing_else_changes(signed_in: Page, live: Live) -> None:
    page = signed_in
    page.context.clear_permissions()  # headless Chromium then refuses the write
    captured(page, live)
    open_captures(page)
    folder = folder_of(live)
    before = {form: page.locator(f"#export-folder-{form}").input_value() for form in ("md", "csv")}
    page.locator("#export-copy-md").click()
    expect(state(page, "md")).to_have_text(
        "Not copied: the clipboard was refused. Try again, or save the Markdown file."
    )
    expect(state(page, "md")).to_have_attribute("data-state", "failed")
    expect(state(page, "csv")).to_have_attribute("data-state", "never")
    assert {form: page.locator(f"#export-folder-{form}").input_value() for form in before} == before
    expect(page.locator("#export-copy-md")).to_be_enabled()
    assert list(folder.iterdir()) == []
    check_axe(page, "captures, copy refused")


# The clipboard as each browser's page sees it, refusing or taking the write: headless
# Firefox and WebKit grant no clipboard permission to refuse or give (#1242).
CLIPBOARDS = {
    "refused": 'Promise.reject(new DOMException("refused", "NotAllowedError"))',
    "written": "Promise.resolve()",
}


@pytest.mark.parametrize(
    ("clipboard", "said"),
    [
        ("refused", "Not copied: the clipboard was refused. Try again, or save the Markdown file."),
        ("written", "Copied 3 captures."),
    ],
)
def test_copy_leaves_the_open_replace_question_as_it_is(
    signed_in: Page, live: Live, clipboard: str, said: str
) -> None:
    """#1242: a Copy, refused or not, answers no question about the file: "Replace it?"
    stays open, and "Replace it" then still replaces the file it named."""
    page = signed_in
    captured(page, live)
    open_captures(page)
    folder = folder_of(live)
    page.locator("#export-folder-md").fill(str(folder))
    page.locator("#export-save-md").click()
    expect(state(page, "md")).to_contain_text("Saved as")
    page.locator("#export-save-md").click()
    ask = page.locator("#export-ask-md")
    expect(ask).to_be_visible()
    question = page.locator("#export-ask-md-title").inner_text()
    page.evaluate(
        f"""() => {{
            const answer = () => {CLIPBOARDS[clipboard]};
            for (const name of ["write", "writeText"]) {{
                Object.defineProperty(navigator.clipboard, name, {{ value: answer }});
            }}
        }}"""
    )
    page.locator("#export-copy-md").click()
    expect(state(page, "md")).to_have_text(said)
    expect(ask).to_be_visible()
    expect(page.locator("#export-ask-md-title")).to_have_text(question)
    (folder / "Captures.md").write_text("changed by hand", encoding="utf-8")
    ask.locator("button[data-replace]").click()
    expect(state(page, "md")).to_have_text(f"Saved as Captures.md in {folder}.")
    expect(ask).to_be_hidden()
    assert (folder / "Captures.md").read_text(encoding="utf-8") != "changed by hand"


@pytest.mark.only_browser("chromium")
def test_copy_is_off_while_nothing_is_shown_and_works_by_keyboard(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    page.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=live.url)
    made = captured(page, live)
    removed = page.request.delete(
        f"{live.url}/api/v1/documents/{made['document']}/captures/{made['ids']['quote']}",
        headers={"Origin": live.url},
    )
    assert removed.ok, removed.text()
    open_captures(page)
    copy = page.locator("#export-copy-md")
    page.locator('.cap-kinds button[data-kind="quote"]').click()
    expect(page.locator("#export-count")).to_have_text("Saves the 0 captures shown.")
    expect(copy).to_be_disabled()
    expect(page.locator("#export-save-md")).to_be_disabled()
    page.locator('.cap-kinds button[data-kind="all"]').click()
    expect(copy).to_be_enabled()
    page.locator("#export-save-md").focus()
    page.keyboard.press(tab_key(page))
    expect(copy).to_be_focused()
    page.keyboard.press("Enter")
    expect(state(page, "md")).to_have_text("Copied 2 captures.")
    expect(copy).to_be_focused()
    check_axe(page, "captures, copy by keyboard")  # light and dark


# ---- Save as… (#1049) -----------------------------------------------------------------------


class StandIn:
    """The app window's save dialog (`SaveDialog`): no real dialog opens in a test."""

    def __init__(self, answer: Path | None) -> None:
        self.answer = answer
        self.asked: list[str] = []

    def ask(self, name: str) -> Path | None:
        self.asked.append(name)
        return self.answer


def folder_export(page: Page, live: Live, form: str) -> bytes:
    """The bytes the typed-folder export writes for what the page shows now."""
    folder = folder_of(live) / f"by-folder-{form}"
    folder.mkdir()
    page.locator(f"#export-folder-{form}").fill(str(folder))
    page.locator(f"#export-save-{form}").click()
    expect(state(page, form)).to_have_attribute("data-state", "saved")
    (written,) = folder.iterdir()
    return written.read_bytes()


def test_save_as_without_an_app_window_downloads_the_same_file(signed_in: Page, live: Live) -> None:
    """A plain browser (Linux, or `sci2audio ui`): Save as… downloads the file under the
    folder export's name, with its bytes, and writes nothing on its own."""
    page = signed_in
    made = captured(page, live)
    open_captures(page)
    expect(page.locator("#capture-export")).to_have_attribute("data-save-as", "download")
    expect(page.locator("#export-save-as-hint")).to_have_text(
        "Save as… downloads the file: your browser puts it in its downloads folder, or asks"
        " you where."
    )
    for form, name in (("md", "Obsidian"), ("csv", "Table")):
        button = page.locator(f"#export-save-as-{form}")
        expect(button).to_have_accessible_name(f"Save as… {name}")
        with page.expect_download() as saved:
            button.click()
        download = saved.value
        assert download.suggested_filename == f"Captures.{form}"
        got = Path(download.path()).read_bytes()
        expect(state(page, form)).to_have_text(f"Downloaded as Captures.{form}.")
        assert got == folder_export(page, live, form)
    # the filters: the file of what is shown, named by its document
    page.locator('.cap-kinds button[data-kind="quote"]').click()
    page.locator("#capture-from").select_option(made["document"])
    with page.expect_download() as saved:
        page.locator("#export-save-as-md").click()
    assert saved.value.suggested_filename not in ("Captures.md", "captures.md")
    assert saved.value.suggested_filename.endswith(".md")
    assert b"Ask Sam." not in Path(saved.value.path()).read_bytes()  # the note is not shown
    page.locator("#capture-from").select_option("")
    assert live.outside == []
    page.set_extra_http_headers({"Accept-Language": "de"})
    page.reload()
    page.wait_for_load_state("load")
    expect(page.locator("#export-save-as-csv")).to_be_enabled()
    expect(page.locator("#export-save-as-csv")).to_have_text("Speichern unter …")
    page.locator('.cap-kinds button[data-kind="all"]').click()
    with page.expect_download() as saved:
        page.locator("#export-save-as-csv").click()
    # WebKit on macOS gives the name decomposed, as macOS keeps file names: its ü in two
    # code points, the same name to a person (#2517)
    assert unicodedata.normalize("NFC", saved.value.suggested_filename) == "Fundstücke.csv"
    expect(state(page, "csv")).to_have_text("Heruntergeladen als Fundstücke.csv.")
    page.set_extra_http_headers({})


def test_save_as_in_the_app_window_saves_where_the_dialog_chose_and_cancel_says_nothing(
    signed_in: Page, live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = signed_in
    captured(page, live)
    chosen = folder_of(live) / "chosen"
    chosen.mkdir()
    dialog = StandIn(chosen / "My captures.md")
    monkeypatch.setattr(live.state, "save_dialog", dialog)
    open_captures(page)
    expect(page.locator("#capture-export")).to_have_attribute("data-save-as", "dialog")
    expect(page.locator("#export-save-as-hint")).to_have_text(
        "Save as… lets you choose the folder and the name in your system’s save dialog."  # noqa: RUF001
    )
    button = page.locator("#export-save-as-md")
    button.click()
    expect(state(page, "md")).to_have_text(f"Saved as My captures.md in {chosen}.")
    if click_focuses(page):  # in Safari the click gives the button no focus (#498)
        expect(button).to_be_focused()
    assert dialog.asked == ["Captures.md"]
    assert (chosen / "My captures.md").read_bytes() == folder_export(page, live, "md")
    # Cancel in the dialog: nothing written, no error, the line as it was
    dialog.answer = None
    before = state(page, "md").inner_text()
    button.click()
    expect(state(page, "md")).not_to_have_attribute("data-state", "saving")
    expect(state(page, "md")).to_have_text(before)
    expect(state(page, "md")).not_to_have_attribute("data-state", "failed")
    assert len(dialog.asked) == 2
    assert sorted(p.name for p in chosen.iterdir()) == ["My captures.md"]
    # a file another program holds open is named, as for the typed folder
    dialog.answer = chosen / "My captures.md"
    refuse_replace(monkeypatch, windows=True)
    page.locator("#export-save-as-md").click()
    expect(state(page, "md")).to_contain_text(
        "Not saved. My captures.md is probably open in another program"
    )
    assert sorted(p.name for p in chosen.iterdir()) == ["My captures.md"]
    check_axe(page, "captures, save as refused")  # light and dark


def test_save_as_by_keyboard_after_copy_with_axe_in_both_modes(
    signed_in: Page, live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = signed_in
    captured(page, live)
    open_captures(page)
    key = tab_key(page)
    page.locator("#export-copy-md").focus()
    page.keyboard.press(key)
    expect(page.locator("#export-save-as-md")).to_be_focused()
    page.locator("#export-save-csv").focus()
    page.keyboard.press(key)
    expect(page.locator("#export-save-as-csv")).to_be_focused()
    with page.expect_download():
        page.keyboard.press("Enter")
    expect(state(page, "csv")).to_have_text("Downloaded as Captures.csv.")
    check_axe(page, "captures, save as in a browser")
    chosen = folder_of(live) / "chosen"
    chosen.mkdir()
    monkeypatch.setattr(live.state, "save_dialog", StandIn(chosen / "Captures.csv"))
    page.reload()
    page.wait_for_load_state("load")
    page.locator("#export-save-csv").focus()
    page.keyboard.press(key)
    page.keyboard.press("Enter")
    expect(state(page, "csv")).to_have_text(f"Saved as Captures.csv in {chosen}.")
    check_axe(page, "captures, save as in the window")
