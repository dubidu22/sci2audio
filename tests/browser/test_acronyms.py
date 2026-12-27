"""The acronyms in Chromium (#1706, spec on #346, decisions 14 and 19): Prepare's settings
below the "Acronyms" switch reach the next analysis and the audiobook; the terms the paper
defines open from one line there and stand below the Listen page's changes, which the
keyboard reaches; a tooltip over a printed short form shows its term; the highlight stays on
the printed sentence while the voice says the long form; axe finds nothing.

The fake voice speaks 0.1 s per character here (`test_player.PER_CHARACTER`), so a sentence
lasts long enough to be seen while it plays.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from playwright.sync_api import Page, expect
from test_flow import update
from test_player import chunk_id, listen_to

from conftest import Live, check_axe, open_side_panel, settled, tab_key
from sci2audio.app import JobSettings, load_settings, save_settings

PAPER = (
    "# Learning\n\n"
    "We train a Multi-Layer Perceptron (MLP) on the data. The MLP has two layers.\n\n"
    "# Results\n\n"
    "The MLP works well. Every MLP we tried was fast.\n"
)
NO_DEFINITION = "# Learning\n\nThe MLP works well. It has two layers.\n"
EXPLAINED = (
    "The voice says the full term the first time in each chapter and the short form after "
    "that. The text shows what is printed."
)


def open_text(page: Page, text: str) -> str:
    """Open this Markdown text from the start page; its id once the report shows."""
    file = {"name": "paper.md", "mimeType": "text/markdown", "buffer": text.encode("utf-8")}
    page.set_input_files("#file", files=[file])
    page.get_by_role("button", name="Open and analyse").click()
    page.wait_for_url(re.compile(r"/documents/[0-9a-f]{16}"))
    expect(page.locator("#summary")).to_be_visible()
    settled(page)
    return page.url.rsplit("/", 1)[1].split("#")[0]


def report_settings(live: Live, document: str) -> dict[str, object]:
    report = live.state.store.get(document).report_file
    return dict(json.loads(report.read_text(encoding="utf-8"))["settings"])


def test_the_settings_reach_the_analysis_and_the_terms_open_from_one_line(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    document = open_text(page, PAPER)
    explained = page.locator("#acronyms-explained")
    expect(explained).to_have_text(EXPLAINED)
    review = page.locator("#acronym-review")
    expect(review.locator("summary")).to_have_text("1 abbreviation found · Review")
    expect(review.get_by_text("Multi-Layer Perceptron")).to_be_hidden()
    review.locator("summary").click()
    expect(review.locator("#review-term-0")).to_have_text(
        re.compile(r"MLP\s*Multi-Layer Perceptron\s*Defined on page 1 · Learning")
    )
    check_axe(page, "prepare with the terms open")

    # the explanation follows the choice; the analysis on screen is now out of date
    page.locator("#acronym-full-uses").select_option("2")
    expect(explained).to_have_text(re.compile(r"the first 2 times in each chapter"))
    expect(page.locator("#changed")).to_be_visible()
    page.get_by_label("in the audiobook").check()
    expect(explained).to_have_text(re.compile(r"the first 2 times in the audiobook"))
    update(page)
    settings = report_settings(live, document)
    assert (settings["acronym_full_uses"], settings["acronym_scope"]) == (2, "audiobook")
    expect(page.locator("#acronym-full-uses")).to_have_value("2")
    expect(page.get_by_label("in the audiobook")).to_be_checked()
    # back to the defaults, and the switch off
    page.locator("#acronym-full-uses").select_option("1")
    page.get_by_label("in each chapter").check()
    expect(explained).to_have_text(EXPLAINED)
    page.get_by_role("switch", name=re.compile("^Acronyms")).uncheck()
    update(page)
    settings = report_settings(live, document)
    assert "acronyms" in settings["switched_off"]  # type: ignore[operator]
    assert "acronym_full_uses" not in settings  # the defaults are not named


def test_the_defaults_are_chosen_back_while_other_settings_are_saved(
    signed_in: Page, live: Live
) -> None:
    """#2429: the defaults shown are what the analysis runs with, whatever is saved."""
    page = signed_in
    saved = JobSettings(acronym_full_uses=3, acronym_scope="audiobook")
    save_settings(saved, live.config.config_file)
    document = open_text(page, PAPER)
    uses, in_each_chapter = page.locator("#acronym-full-uses"), page.get_by_label("in each chapter")
    expect(uses).to_have_value("3")
    expect(page.get_by_label("in the audiobook")).to_be_checked()
    uses.select_option("1")
    update(page)  # one of the two at its default: each is the one shown
    settings = report_settings(live, document)
    assert (settings.get("acronym_full_uses", 1), settings["acronym_scope"]) == (1, "audiobook")
    expect(uses).to_have_value("1")
    in_each_chapter.check()
    update(page)
    settings = report_settings(live, document)
    assert not {"acronym_full_uses", "acronym_scope"} & set(settings)  # the defaults
    expect(uses).to_have_value("1")
    expect(in_each_chapter).to_be_checked()
    expect(page.locator("#acronyms-explained")).to_have_text(EXPLAINED)
    assert load_settings(live.config.config_file)[0] == saved  # an analysis saves nothing


def test_the_glossary_by_keyboard_and_the_tooltip_over_a_short_form(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    listen_to(page, live, tmp_path / "paper.md", PAPER.encode("utf-8"))
    # in the Changes tab: Enter on the panel's button opens it with the focus on its tabs
    # (#2302), the arrow keys reach it (APG tabs), then Tab the list itself
    page.locator("#panel-toggle").focus()
    page.keyboard.press("Enter")
    expect(page.locator("#tab-outline")).to_be_focused()
    page.keyboard.press("Home")
    expect(page.locator("#tab-changes")).to_be_focused()
    expect(page.locator("#tab-changes")).to_have_attribute("aria-selected", "true")
    glossary = page.locator("#glossary")
    expect(glossary).to_be_visible()
    for _ in range(4):  # past the panel's close button and the link to Prepare
        page.keyboard.press(tab_key(page))
        if page.evaluate("() => document.activeElement.id") == "glossary":
            break
    expect(glossary).to_be_focused()
    expect(glossary.locator("#glossary-term-0")).to_have_text(
        re.compile(r"MLP\s*Multi-Layer Perceptron\s*Defined on page 1 · Learning")
    )
    check_axe(page, "listen with the glossary")
    page.keyboard.press("Escape")  # the panel over the pane closes, the text uncovered (#2302)
    expect(page.locator("#context")).to_be_hidden()

    # every printed MLP carries its term; the tooltip shows the panel's row
    terms = page.locator("#text .term")
    expect(terms).to_have_count(4)
    tip = page.locator("#term-tip")
    expect(tip).to_be_hidden()
    terms.nth(1).hover()
    expect(tip).to_be_visible()
    expect(tip).to_have_text(re.compile(r"MLP\s*Multi-Layer Perceptron\s*Defined on page 1"))
    tip.hover()  # it stays while the pointer moves onto it (WCAG 1.4.13)
    page.wait_for_timeout(400)
    expect(tip).to_be_visible()
    page.keyboard.press("Escape")
    expect(tip).to_be_hidden()
    terms.nth(2).click()  # a tap shows it too
    expect(tip).to_be_visible()
    check_axe(page, "listen with a term's tooltip")


def test_the_highlight_stays_on_the_printed_sentence_while_the_long_form_is_said(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    listen_to(page, live, tmp_path / "paper.md", PAPER.encode("utf-8"))
    sentence = chunk_id(page, "works well.")
    said = page.locator(f"#{sentence} .said")
    expect(said).to_have_text("MLP")  # the first in its chapter: said in full
    page.locator(f"#{sentence}").click()
    page.wait_for_function(
        f"() => document.getElementById('{sentence}').classList.contains('now')"
        " && !document.getElementById('audio').paused",
        timeout=30_000,
    )
    now = page.locator("#text .s.now")
    expect(now).to_have_count(1)
    expect(now).to_have_id(sentence)
    # as printed, never the long form; what was said is there for screen readers alone
    shown = page.evaluate(
        """() => {
            const now = document.querySelector('#text .s.now').cloneNode(true);
            now.querySelectorAll('.visually-hidden').forEach((hidden) => hidden.remove());
            return now.textContent;
        }"""
    )
    assert shown == "The MLP works well."


def test_a_paper_with_no_definition_has_no_review_line_and_an_empty_glossary(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    page = signed_in
    listen_to(page, live, tmp_path / "plain.md", NO_DEFINITION.encode("utf-8"))
    open_side_panel(page)  # closed until P or its button (#2302)
    page.get_by_role("tab", name="Changes").click()
    expect(page.locator("#glossary-empty")).to_have_text("This text defines no abbreviations.")
    expect(page.locator("#text .term")).to_have_count(0)
    check_axe(page, "listen with an empty glossary")
    page.get_by_role("link", name="Prepare").first.click()
    settled(page)
    expect(page.locator("#acronym-review")).to_have_count(0)
    page.locator("#kinds-empty summary").click()  # no change of its kind: folded away
    expect(page.locator("#acronym-full-uses")).to_be_visible()


def test_personal_meaning_stays_with_its_book(signed_in: Page, live: Live, tmp_path: Path) -> None:
    page = signed_in
    path = live.config.config_file.with_name("abbreviations.toml")
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(
        'version=1\n[[entry]]\nlanguage="en"\nshort="MLP"\nmeaning="my local phrase"\n',
        encoding="utf-8",
    )
    listen_to(page, live, tmp_path / "personal.md", NO_DEFINITION.encode())
    path.write_text("version=1\n", encoding="utf-8")
    page.reload()
    open_side_panel(page)
    page.get_by_role("tab", name="Changes").click()
    expect(page.locator("#glossary")).to_contain_text("my local phrase")
    expect(page.locator("#glossary")).to_contain_text("My list")
    page.get_by_role("link", name="Prepare").first.click()
    settled(page)
    page.locator("#acronym-review summary").click()
    expect(page.locator("#acronym-review")).to_contain_text("my local phrase")


def test_document_glossary_save_and_reset(signed_in: Page, live: Live, tmp_path: Path) -> None:
    page = signed_in
    listen_to(page, live, tmp_path / "edit.md", NO_DEFINITION.encode())
    open_side_panel(page)
    page.get_by_role("tab", name="Changes").click()
    page.locator("#edit-glossary").click()
    settled(page)
    page.locator("#override-short").fill("MLP")
    page.locator("#override-meaning").fill("my local phrase")
    page.locator("#override-full").select_option("always")
    page.locator("#override-save").press("Enter")
    expect(page.locator("#override-saved")).to_contain_text("MLP")
    page.locator("#override-saved button").first.click()
    expect(page.locator("#override-meaning")).to_have_value("my local phrase")
    page.locator("#override-reset").click()
    expect(page.locator("#override-saved button")).to_have_count(0)
