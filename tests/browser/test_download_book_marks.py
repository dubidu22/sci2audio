"""Browser tests for M4B chapter marks for figures and tables (#2476):
checkbox off at first and after reload, disabled with MP3, keyboard + aria-describedby,
unique ids across boxes, job page count, and axe-core in light, dark and German at 1024 px."""

from __future__ import annotations

from pathlib import Path

from playwright.sync_api import Page, expect
from test_download_book import JOB_PAGE, save_link_answers
from test_player import make_audiobook

from conftest import Live, at_rest, check_axe, open_side_panel
from sci2audio.web.i18n import COOKIE

CORPUS_IEEE = (
    Path(__file__).resolve().parents[1] / "corpus" / "papers" / "sci2audio-ieee-sample.pdf"
)


def _make_ieee_audiobook(page: Page, live: Live) -> str:
    """Upload the IEEE corpus paper and make its first three chapters via API."""
    origin = {"Origin": live.url}
    resp = page.request.post(
        f"{live.url}/api/v1/documents",
        headers=origin,
        multipart={"file": CORPUS_IEEE},
    )
    assert resp.status == 201, resp.text()
    doc_id = resp.json()["id"]
    for kind in ("script", "audio"):
        job = page.request.post(
            f"{live.url}/api/v1/jobs",
            headers=origin,
            data={"kind": kind, "document": doc_id, "settings": {"chapters": [0, 1, 2]}},
        )
        assert job.status == 202, job.text()
        job_id = job.json()["id"]
        while True:
            state = page.request.get(f"{live.url}/api/v1/jobs/{job_id}").json()["state"]
            if state != "running":
                assert state == "done"
                break
    return str(doc_id)


def test_figure_marks_checkbox_keyboard_reload_mp3_ids_and_job_page(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    page.set_viewport_size({"width": 1024, "height": 768})
    first_id = make_audiobook(page, live)
    ieee_id = _make_ieee_audiobook(page, live)

    page.goto(live.url + "/")
    at_rest(page)

    # Both documents have distinct checkbox & hint ids
    boxes = page.locator("details.book")
    assert boxes.count() == 2
    first_cb = page.locator(f"#book-figure-marks-{first_id}")
    ieee_cb = page.locator(f"#book-figure-marks-{ieee_id}")
    assert first_cb.get_attribute("id") != ieee_cb.get_attribute("id")
    assert first_cb.get_attribute("aria-describedby") != ieee_cb.get_attribute("aria-describedby")

    # Open the IEEE paper's download box
    ieee_box = ieee_cb.locator("xpath=ancestor::details")
    ieee_box.locator("summary").click()
    expect(ieee_cb).to_be_visible()
    expect(ieee_cb).not_to_be_checked()
    expect(ieee_cb).to_be_enabled()
    hint_id = ieee_cb.get_attribute("aria-describedby")
    assert hint_id == f"book-figure-marks-hint-{ieee_id}"
    expect(page.locator(f"#{hint_id}")).to_be_visible()

    # Check by keyboard (Space), then reload -> off again (autocomplete="off")
    ieee_cb.focus()
    page.keyboard.press("Space")
    expect(ieee_cb).to_be_checked()
    page.reload()
    at_rest(page)
    ieee_cb = page.locator(f"#book-figure-marks-{ieee_id}")
    ieee_box = ieee_cb.locator("xpath=ancestor::details")
    ieee_box.locator("summary").click()
    expect(ieee_cb).not_to_be_checked()

    # Disabled with MP3, re-enabled with M4B
    ieee_box.get_by_role("radio", name="MP3").check()
    expect(ieee_cb).to_be_disabled()
    ieee_box.get_by_role("radio", name="M4B").check()
    expect(ieee_cb).to_be_enabled()

    # axe-core in library (English, light & dark at 1024 px)
    check_axe(page, "library download box with figure marks (en)")

    # Check via keyboard and download -> job page shows the marks count
    ieee_cb.focus()
    page.keyboard.press("Space")
    expect(ieee_cb).to_be_checked()
    ieee_box.get_by_role("button", name="Download", exact=True).click()
    page.wait_for_url(JOB_PAGE)
    expect(page.locator("#result")).to_have_text("Your audiobook file is ready", timeout=60_000)
    expect(page.locator("#book-marks-note")).to_be_visible()
    expect(page.locator("#book-marks-note")).to_contain_text("chapter mark")
    name = save_link_answers(page, live)
    assert name.endswith(" (figures).m4b")
    check_axe(page, "job page with figure marks note")


def test_figure_marks_axe_clean_on_listen_and_in_german_at_1024px(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    page.set_viewport_size({"width": 1024, "height": 768})
    doc_id = make_audiobook(page, live)

    # Listen page in English (light & dark)
    page.goto(f"{live.url}/documents/{doc_id}/listen")
    at_rest(page)
    open_side_panel(page)
    box = page.locator(".listen-book details.book")
    box.locator("summary").click()
    expect(box.locator("input.book-figure-marks")).not_to_be_checked()
    check_axe(page, "listen page download box with figure marks (en)")

    # Switch to German: check library and Listen page (light & dark at 1024 px)
    page.context.add_cookies([{"name": COOKIE, "value": "de", "url": live.url}])
    page.goto(live.url + "/")
    at_rest(page)
    lib_box = page.locator("details.book").first
    lib_box.locator("summary").click()
    expect(lib_box.locator("input.book-figure-marks")).to_be_visible()
    check_axe(page, "library download box with figure marks (de)")

    page.goto(f"{live.url}/documents/{doc_id}/listen")
    at_rest(page)
    open_side_panel(page)
    listen_box = page.locator(".listen-book details.book")
    listen_box.locator("summary").click()
    expect(listen_box.locator("input.book-figure-marks")).to_be_visible()
    check_axe(page, "listen page download box with figure marks (de)")
