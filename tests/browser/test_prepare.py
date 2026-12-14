"""Prepare with the audiobook job inline (#391; DESIGN.md "Prepare", screens prepare, making,
failed): axe at the design's widths and at 320 px, light, dark (by the system and chosen in
Settings) and German; no highlighter colour on the tabs, the job's bar or its segments; and
nothing moves under reduced motion."""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from output_helpers import refuse_newer_names
from pdf_maker import glyph_number_pdf, joined_pdf, twin_pdf
from playwright.sync_api import Page, expect
from test_flow import notice_choice, open_coded, open_paper, update
from test_shell import HIGHLIGHTED, axe_with_dark_chosen, scrolls_sideways
from test_web_prepare import SHAKING, refuse_folders
from web_helpers import paper_bytes

from conftest import Hold, Live, axe_problems, check_axe, settled
from sci2audio.web.i18n import COOKIE

SIZES = {1440: 900, 1280: 800, 320: 640}
# the switches are left out: DESIGN.md gives a switched-on switch quote blue in dark
PARTS = ".tabs a, .tabs .tab-off, #making button, #making .btn, #job-bar, .job-seg"


@contextmanager
def speaking(page: Page, live: Live) -> Iterator[str]:
    """A job held after its first sentence, shown on Prepare; yields the job page's path."""
    live.install_voice()
    hold = Hold(after=1)
    live.voice.fail_on = hold
    open_paper(page, live)
    try:
        page.get_by_role("button", name="Make the audiobook").click()
        page.wait_for_url(re.compile(r"/jobs/[0-9a-f]{16}-audio-\d+"))
        assert hold.reached.wait(30)
        expect(page.locator("#job-segments .job-seg.now")).to_have_count(1)
        yield page.url.removeprefix(live.url).split("#")[0]
    finally:
        hold.gate.set()


def test_axe_on_prepare_with_the_job_at_every_size_scheme_and_language(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    problems: list[str] = []
    with speaking(page, live) as path:
        for language in ("en", "de"):
            page.context.add_cookies([{"name": COOKIE, "value": language, "url": live.url}])
            for width, height in SIZES.items():
                page.set_viewport_size({"width": width, "height": height})
                page.goto(live.url + path)
                expect(page.locator("#making[data-state=running]")).to_have_count(1)
                expect(page.locator("html")).to_have_attribute("lang", language)
                where = f"{language} at {width}"
                assert not scrolls_sideways(page), where
                problems += axe_problems(page, where)
                page.emulate_media(color_scheme="dark")
                problems += axe_problems(page, f"{where} (dark by the system)")
                page.emulate_media(color_scheme="light")
                problems += axe_with_dark_chosen(page, where)
                page.locator("#job-cancel-open").click()  # the confirm, open
                problems += axe_problems(page, f"{where} with the cancel confirm open")
    assert problems == []


def test_no_highlighter_on_the_tabs_the_bar_or_the_segments(signed_in: Page, live: Live) -> None:
    page = signed_in
    with speaking(page, live) as path:
        for scheme in ("light", "dark"):
            page.emulate_media(color_scheme=scheme)
            page.goto(live.url + path)
            expect(page.locator("#job-segments .job-seg")).to_have_count(2)
            assert page.evaluate(HIGHLIGHTED, PARTS) == [], scheme
            # the segments are 6 px bars without a border sharing the row (#929: they no
            # longer share a class with the segmented control)
            looks = page.locator("#job-segments").evaluate(
                """(row) => ({
                    row: row.getBoundingClientRect().width,
                    segs: [...row.children].map((s) => {
                        const r = s.getBoundingClientRect();
                        return [r.width, r.height, getComputedStyle(s).borderTopWidth];
                    }),
                })"""
            )
            assert [s[1:] for s in looks["segs"]] == [[6, "0px"], [6, "0px"]], scheme
            assert sum(s[0] for s in looks["segs"]) + 3 == pytest.approx(looks["row"], abs=1)
        page.emulate_media(color_scheme="light")
        # the check sees one: a segment painted reading yellow
        page.locator(".job-seg").first.evaluate(
            "s => s.style.setProperty('background-color', 'var(--hl-read)')"
        )
        assert page.evaluate(HIGHLIGHTED, PARTS) != []


def test_the_bar_and_the_segments_do_not_move_under_reduced_motion(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    with speaking(page, live) as path:
        page.emulate_media(reduced_motion="reduce")
        page.goto(live.url + path)
        expect(page.locator("#job-segments .job-seg")).to_have_count(2)
        durations = page.evaluate(
            """() => [...document.querySelectorAll('*')].map((el) => getComputedStyle(el))
                .flatMap((s) => [s.transitionDuration, s.animationDuration])"""
        )
        assert set(",".join(durations).replace(" ", "").split(",")) <= {"0s"}
        assert page.evaluate("() => document.getAnimations().length") == 0
        page.emulate_media(reduced_motion="no-preference")


def test_a_pdf_of_glyph_numbers_says_why_and_never_starts_a_job(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#442 part B: step 1 names the unreadable pages, "Make the audiobook" stays blocked with
    its reason even with the voice set up, and the page passes axe light, dark and German."""
    page = signed_in
    live.install_voice()
    lines = [
        "Das Buch wurde in einer Zeit geschrieben, in der die Arbeit in den Quartieren",
        "neu gedacht werden musste. Die Menschen, die dort leben, kennen ihre Nachbarn,",
    ]
    source = tmp_path / "glyphs.pdf"
    source.write_bytes(joined_pdf(glyph_number_pdf(lines), glyph_number_pdf(lines)))
    page.set_input_files("#file", files=[str(source)])
    page.get_by_role("button", name="Open and analyse").click()
    page.wait_for_url(re.compile(r"/documents/[0-9a-f]{16}"))
    expect(page.locator("#summary")).to_be_visible()
    settled(page)
    english = "The text of 2 pages can't be read (1, 2)"
    expect(page.locator("#unreadable")).to_contain_text(english)
    make = page.get_by_role("button", name="Make the audiobook")
    expect(make).not_to_have_attribute("disabled", "")  # wired: a click says why
    expect(make).to_have_attribute("aria-disabled", "true")
    note = (
        "The text of this PDF can't be read, so no audiobook is made from it. "
        "Step 1 names the pages."
    )
    expect(page.locator("#make-note")).to_have_text(note)
    # a changed switch does not hide the reason: an update would not make the text readable;
    # this PDF has no citation, so the switch is behind the line of kinds without a change
    page.locator("#kinds-empty summary").click()
    page.get_by_role("switch", name=re.compile("^Citations")).uncheck()
    expect(page.locator("#make-note")).to_have_text(note)
    url = page.url
    make.click(force=True)  # aria-disabled: Playwright would wait for it to be enabled
    expect(page.locator("#message")).to_have_text(note)
    expect(page.locator("#message")).to_be_focused()
    assert page.url == url
    assert live.voice.made == 0
    check_axe(page, "prepare, unreadable PDF")
    page.context.add_cookies([{"name": COOKIE, "value": "de", "url": live.url}])
    page.reload()
    settled(page)
    german = "Der Text von 2 Seiten lässt sich nicht lesen (1, 2)"
    expect(page.locator("#unreadable")).to_contain_text(german)
    check_axe(page, "prepare, unreadable PDF, German")


def test_pages_read_from_letter_shapes_are_named_and_the_audiobook_can_be_made(
    signed_in: Page, live: Live, tmp_path: Path
) -> None:
    """#618, AC-442.9: step 1 names the pages whose letters were recognised from their
    shapes and says the text may hold mistakes, light and dark, in English and German;
    "Make the audiobook" is not blocked by it."""
    page = signed_in
    live.install_voice()
    lines = [
        "The book was written in 1980, at a time when the work in the neighbourhoods had to be",
        "thought anew (see pages 12-14). The people who live there know what is missing: 3/4",
    ]
    source = tmp_path / "twins.pdf"
    source.write_bytes(joined_pdf(twin_pdf(lines), twin_pdf(lines, "arial")))
    page.set_input_files("#file", files=[str(source)])
    page.get_by_role("button", name="Open and analyse").click()
    page.wait_for_url(re.compile(r"/documents/[0-9a-f]{16}"))
    expect(page.locator("#summary")).to_be_visible()
    settled(page)
    notice = page.locator("#recovered-pages")
    expect(notice).to_have_text(
        "The text of 2 pages was recognised from the shapes of its letters (1, 2): the PDF's "
        "fonts give glyph numbers there instead of letters. The recognised text may hold "
        "mistakes."
    )
    expect(page.locator("#unreadable")).to_have_count(0)
    make = page.get_by_role("button", name="Make the audiobook")
    expect(make).not_to_have_attribute("aria-disabled", "true")
    check_axe(page, "prepare, letters recognised from their shapes")
    page.context.add_cookies([{"name": COOKIE, "value": "de", "url": live.url}])
    page.reload()
    settled(page)
    expect(notice).to_have_text(
        "Der Text von 2 Seiten wurde an der Form seiner Buchstaben erkannt (1, 2): Die "
        "Schriften der PDF geben dort Glyphennummern statt Buchstaben. Der erkannte Text kann "
        "Fehler enthalten."
    )
    check_axe(page, "prepare, letters recognised from their shapes, German")


def test_a_folder_and_files_with_names_the_disk_refused_are_named(
    signed_in: Page, live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1040: the finished card names the folder and the files the disk gave shorter
    names, light and dark, in English and German; axe finds nothing."""
    page = signed_in
    live.install_voice()
    refuse_folders(monkeypatch)
    refuse_newer_names(monkeypatch, SHAKING)
    paper = {"name": f"paper {SHAKING}.pdf", "mimeType": "application/pdf", "buffer": paper_bytes()}
    page.set_input_files("#file", files=[paper])
    page.get_by_role("button", name="Open and analyse").click()
    page.wait_for_url(re.compile(r"/documents/[0-9a-f]{16}"))
    expect(page.locator("#summary")).to_be_visible()
    settled(page)
    expect(page.locator("#renamed")).to_have_count(0)  # nothing made yet: nothing to tell
    page.get_by_role("button", name="Make the audiobook").click()
    expect(page.locator("#making[data-state=done]")).to_have_count(1, timeout=60_000)
    notice = page.locator("#making #renamed")
    expect(notice).to_contain_text(
        "The disk refused the folder name the project would get, so the audiobook folder is "
        "named paper."
    )
    expect(notice).to_contain_text("so they got shorter names:")
    expect(notice.locator("li").first).to_have_text(re.compile(r"^paper - 01 "))
    check_axe(page, "prepare, a finished job with shortened names")
    page.context.add_cookies([{"name": COOKIE, "value": "de", "url": live.url}])
    page.reload()
    expect(notice).to_contain_text("deshalb heißt der Hörbuchordner paper.")
    check_axe(page, "prepare, a finished job with shortened names, German")


def test_the_three_choices_of_the_notice_kinds_pass_axe_light_dark_and_german(
    signed_in: Page, live: Live
) -> None:
    """#2331: formulas, tables and figures, and code blocks at the widths the app is judged
    at, one kind skipped silently with its list of changes open, and the others in the open
    fold of kinds without a change."""
    page = signed_in
    open_coded(page, live)
    notice_choice(page, "Code blocks", "Skip silently").check()
    update(page)
    problems: list[str] = []
    groups = {
        "en": ("Formulas", "Tables and figures", "Code blocks"),
        "de": ("Formeln", "Tabellen und Abbildungen", "Codeblöcke"),
    }
    for language, names in groups.items():
        page.context.add_cookies([{"name": COOKIE, "value": language, "url": live.url}])
        for width, height in ((1024, 768), (1280, 800), (1440, 900)):
            page.set_viewport_size({"width": width, "height": height})
            page.reload()
            settled(page)
            page.locator("#kinds-empty summary").click()
            page.locator(".cat details.examples summary").first.click()
            for name in names:
                options = page.get_by_role("group", name=name, exact=True).get_by_role("radio")
                expect(options).to_have_count(3)
                for option in options.all():
                    expect(option).to_be_visible()
            where = f"{language} at {width}"
            assert not scrolls_sideways(page), where
            problems += axe_problems(page, where)
            page.emulate_media(color_scheme="dark")
            problems += axe_problems(page, f"{where} (dark by the system)")
            page.emulate_media(color_scheme="light")
    assert problems == []
