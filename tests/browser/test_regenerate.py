"""Regenerate… and Finish regenerating… in the browser (#2351, #2344): by keyboard on Listen
and on the document page, what starts the job and what never does, the voice that is not
installed, and axe-core in both languages. The confirmation is all that stands before a job
that writes over the person's audiobook, so each test counts the requests that start one.
What the pages offer, and when, is `tests/unit/test_web_regenerate_page.py`."""

from __future__ import annotations

import json
import re
import shutil
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Page, Request, Route, expect
from test_flow import open_paper
from test_keyboard import press_on, tab_to

from conftest import Hold, Live, at_rest, check_axe, tab_key
from sci2audio.web.i18n import COOKIE
from sci2audio.web.jobs import JobKind

OLDER = "1.4.9"
OPEN, FINISH = "Regenerate…", "Finish regenerating…"
PAGES = ("listen", "document")


def ended(page: Page, live: Live, **body: Any) -> str:
    """An audio job started through the API, and the state it ended in."""
    answer = page.request.post(
        f"{live.url}/api/v1/jobs", headers={"Origin": live.url}, data={"kind": "audio", **body}
    )
    assert answer.status == 202, answer.text()
    job = live.state.board.get(answer.json()["id"])
    job.join(60)
    return str(job.state)


def older_book(page: Page, live: Live) -> str:
    """The paper's audiobook as an older version made it, its voice updated since."""
    live.install_voice()
    document = open_paper(page, live)
    assert ended(page, live, document=document) == "done"
    record = live.config.work_root / document / "audio.json"
    data = json.loads(record.read_text(encoding="utf-8"))
    record.write_text(json.dumps({**data, "sci2audio": OLDER}), encoding="utf-8")
    live.voice.version = "fake-2"
    return document


def partly_new(page: Page, live: Live) -> str:
    """An older version's book whose Regenerate was stopped in its second chapter."""
    document = older_book(page, live)
    hold = Hold(after=2)
    live.voice.fail_on = hold
    answer = page.request.post(
        f"{live.url}/api/v1/jobs",
        headers={"Origin": live.url},
        data={"kind": "audio", "document": document, "regenerate": True},
    )
    assert answer.status == 202, answer.text()
    job = live.state.board.get(answer.json()["id"])
    try:
        assert hold.reached.wait(30)
        live.state.board.cancel(job.id)
    finally:
        hold.gate.set()
    job.join(60)
    live.voice.fail_on = lambda text: False
    assert not (live.config.work_root / document / "audio.json").exists()
    assert (live.config.work_root / document / "regenerate.json").exists()
    return document


def opened(page: Page, live: Live, document: str, where: str) -> str:
    url = f"{live.url}/documents/{document}" + ("/listen" if where == "listen" else "")
    page.goto(url)
    return url


def written(live: Live) -> dict[str, bytes]:
    """Every file of the documents and the audiobooks, but for when a page was opened."""
    return {
        str(path): path.read_bytes()
        for folder in (live.config.work_root, live.config.output_folder)
        for path in sorted(folder.rglob("*"))
        if path.is_file() and path.name != "opened.json"
    }


class Starts:
    """The requests of the page that start a job or a download."""

    def __init__(self, page: Page) -> None:
        self.jobs: list[Any] = []
        self.downloads: list[str] = []
        page.on("request", self._seen)

    def _seen(self, request: Request) -> None:
        if request.method != "POST":
            return
        if request.url.endswith("/api/v1/jobs"):
            self.jobs.append(request.post_data_json)
        elif "/voices/" in request.url:
            self.downloads.append(request.url)


@pytest.mark.parametrize("where", PAGES)
@pytest.mark.parametrize("offer", [OPEN, FINISH])
def test_the_whole_flow_by_keyboard(signed_in: Page, live: Live, where: str, offer: str) -> None:
    """Only the last button starts the job: not Enter on the summary, once, twice or held,
    nor Cancel nor Escape, which close the box, change no file and give the focus back."""
    page = signed_in
    document = (older_book if offer == OPEN else partly_new)(page, live)
    starts = Starts(page)
    url = opened(page, live, document, where)
    before, jobs = written(live), len(live.state.board.all())
    box = page.locator("#regenerate-box")
    summary, cancel = page.locator("#regenerate-open"), page.locator("#regenerate-cancel")
    expect(summary).to_have_text(offer)
    expect(cancel).to_be_hidden()
    tab_to(page, offer)
    for close in ("Enter", "Space", "Escape"):  # the first two press Cancel, which has the focus
        page.keyboard.press("Enter")
        expect(cancel).to_be_focused()
        expect(page.locator("#regenerate-time")).to_be_visible()
        page.keyboard.press(close)
        expect(cancel).to_be_hidden()
        expect(summary).to_be_focused()
    for _ in range(5):  # the key is held: it opens and closes the box, and nothing else
        page.keyboard.down("Enter")
        page.wait_for_timeout(60)
    page.keyboard.up("Enter")
    page.wait_for_timeout(200)
    assert starts.jobs == []
    assert page.url == url
    if box.get_attribute("open") is None:
        summary.focus()
        page.keyboard.press("Enter")
    expect(cancel).to_be_focused()
    page.keyboard.press("Escape")
    expect(summary).to_be_focused()
    page.keyboard.press("Enter")
    expect(cancel).to_be_focused()
    assert written(live) == before
    assert len(live.state.board.all()) == jobs
    page.keyboard.press(tab_key(page))
    expect(page.get_by_role("button", name="Regenerate", exact=True)).to_be_focused()
    page.keyboard.press("Enter")
    page.wait_for_url(re.compile(r"/jobs/[0-9a-f]{16}-audio-\d+"))
    assert starts.jobs == [{"kind": "audio", "document": document, "regenerate": True}]
    expect(page.locator("#result")).to_have_text("Your audiobook is ready", timeout=60_000)
    assert len(live.state.board.all()) == jobs + 1
    opened(page, live, document, where)
    expect(summary).to_have_count(0)  # this version made it now


def test_escape_inside_the_box_leaves_the_listen_page_as_it_is(signed_in: Page, live: Live) -> None:
    """The side panel, which Escape closes too, stays open beside it."""
    page = signed_in
    page.set_viewport_size({"width": 1800, "height": 1000})
    document = older_book(page, live)
    opened(page, live, document, "listen")
    page.locator("#panel-toggle").click()
    expect(page.locator("#context")).to_be_visible()
    page.locator("#regenerate-open").click()
    expect(page.locator("#regenerate-cancel")).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.locator("#regenerate-open")).to_be_focused()
    expect(page.locator("#context")).to_be_visible()


@pytest.mark.parametrize("where", PAGES)
def test_a_second_press_sends_no_second_request(signed_in: Page, live: Live, where: str) -> None:
    page = signed_in
    document = older_book(page, live)
    starts = Starts(page)
    opened(page, live, document, where)

    def slowly(route: Route) -> None:
        time.sleep(0.5)
        route.fallback()

    page.route("**/api/v1/jobs", slowly)
    page.locator("#regenerate-open").click()
    now = page.locator("#regenerate-now")
    now.dblclick()
    page.wait_for_url(re.compile(r"/jobs/[0-9a-f]{16}-audio-\d+"))
    expect(page.locator("#result")).to_have_text("Your audiobook is ready", timeout=60_000)
    assert starts.jobs == [{"kind": "audio", "document": document, "regenerate": True}]


@pytest.mark.parametrize("where", PAGES)
def test_a_refused_request_is_said_and_changes_nothing(
    signed_in: Page, live: Live, where: str
) -> None:
    """Another document's job started since the page was drawn; once it ended, the same
    button works."""
    page = signed_in
    document = older_book(page, live)
    url = opened(page, live, document, where)
    before = written(live)
    gate = threading.Event()

    def held(job: object) -> list[Path]:
        gate.wait(60)
        return []

    other = live.state.board.start(JobKind.SCRIPT, "0" * 16, None, held, cancellable=False)
    try:
        page.locator("#regenerate-open").click()
        page.locator("#regenerate-now").click()
        message = page.locator("#message")
        expect(message).to_contain_text("Another job is running")
        expect(message).to_be_focused()
        assert page.url == url
        expect(page.locator("#regenerate-cancel")).to_be_visible()
        assert written(live) == before
    finally:
        gate.set()
        other.join(10)
    page.locator("#regenerate-now").click()
    page.wait_for_url(re.compile(r"/jobs/[0-9a-f]{16}-audio-\d+"))


@pytest.mark.parametrize("where", PAGES)
def test_a_missing_voice_leads_to_the_voice_page_and_downloads_nothing(
    signed_in: Page, live: Live, where: str
) -> None:
    page = signed_in
    document = older_book(page, live)
    shutil.rmtree(live.config.models_dir)
    starts = Starts(page)
    url = opened(page, live, document, where)
    before, jobs = written(live), len(live.state.board.all())
    press_on(page, OPEN)
    expect(page.locator("#regenerate-cancel")).to_be_focused()
    now = page.locator("#regenerate-now")
    expect(now).to_have_attribute("aria-disabled", "true")
    expect(now).to_have_accessible_description("Set up the voice first.")
    check_axe(page, f"{where}, the confirmation without the voice")
    tab_to(page, "regenerate-now")
    page.keyboard.press("Enter")
    expect(page.locator("#message")).to_have_text("Set up the voice first.")
    expect(page.locator("#message")).to_be_focused()
    assert page.url == url
    page.locator("#regenerate-voice").get_by_role("link").click()
    page.wait_for_url(f"{live.url}/voice")
    assert (starts.jobs, starts.downloads, live.fetch.fetched) == ([], [], [])
    assert len(live.state.board.all()) == jobs
    assert written(live) == before


@pytest.mark.parametrize("language", ["en", "de"])
def test_the_offer_and_its_confirmation_pass_axe(
    signed_in: Page, live: Live, language: str
) -> None:
    """On both pages, closed and open, in light and dark, at both widths; and the line on
    where the listening position landed."""
    page = signed_in
    document = older_book(page, live)
    page.context.add_cookies([{"name": COOKIE, "value": language, "url": live.url}])
    for width, height in ((1024, 768), (1440, 900)):
        page.set_viewport_size({"width": width, "height": height})
        for where in PAGES:
            opened(page, live, document, where)
            at = f"{where}, {language}, {width} px"
            check_axe(page, f"{at}, closed")
            page.locator("#regenerate-open").click()
            expect(page.locator("#regenerate-cancel")).to_be_focused()
            check_axe(page, f"{at}, open")
            box = page.locator("#regenerate-box").bounding_box()
            assert box is not None
            assert box["x"] >= 0
            assert box["x"] + box["width"] <= width
            overflow = "() => document.documentElement.scrollWidth - innerWidth"
            assert page.evaluate(overflow) <= 0

    def moved(job: Any) -> list[Path]:
        place = {"placed": "start", "index": 0, "within": 0.0}
        job.report({"phase": "done", "position": place})
        return []

    live.state.board.start(
        JobKind.AUDIO, document, None, moved, cancellable=False, regenerate=True
    ).join(10)
    opened(page, live, document, "listen")
    expect(page.locator("#position-note")).to_be_visible()
    check_axe(page, f"listen, {language}, the position's line")
    at_rest(page)


@pytest.mark.parametrize("language", ["en", "de"])
def test_the_side_panel_offers_finish_where_generate_was(
    signed_in: Page, live: Live, language: str
) -> None:
    """While a stopped Regenerate waits to be finished, Generate would start an ordinary job,
    which is refused (#2464): the panel's button opens the confirmation beside the dock, with
    the focus on Cancel, and starts nothing itself."""
    page = signed_in
    page.set_viewport_size({"width": 1440, "height": 900})
    document = partly_new(page, live)
    page.context.add_cookies([{"name": COOKIE, "value": language, "url": live.url}])
    starts = Starts(page)
    opened(page, live, document, "listen")
    page.locator("#panel-toggle").click()
    expect(page.locator("#context")).to_be_visible()
    expect(page.locator("button.generate, #generate-rest")).to_have_count(0)
    opens = page.locator("#context button.regenerate-opens")
    expect(opens).to_have_text(FINISH if language == "en" else "Neuerstellung fertigstellen…")
    check_axe(page, f"listen, {language}, the panel's offer")
    opens.click()
    expect(page.locator("#regenerate-cancel")).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.locator("#regenerate-open")).to_be_focused()
    opens.focus()
    page.keyboard.press("Enter")
    expect(page.locator("#regenerate-cancel")).to_be_focused()
    assert starts.jobs == []


TRACK_EVENTS = """(() => {
  const Real = window.EventSource;
  window.__es = [];
  window.EventSource = function (url, options) {
    const es = new Real(url, options);
    const entry = { url: String(url), closed: false };
    const close = es.close.bind(es);
    es.close = () => {
      entry.closed = true;
      return close();
    };
    window.__es.push(entry);
    return es;
  };
  window.EventSource.prototype = Real.prototype;
  window.EventSource.CLOSED = Real.CLOSED;
})();"""


@pytest.mark.parametrize(
    ("language", "running_old", "first_ready", "reload_label", "running"),
    [
        (
            "en",
            "Until its first new chapter is ready you hear the earlier one",
            "The new audiobook\u2019s first chapter is ready. Reload the page to play it.",
            "Reload",
            "This audiobook is being regenerated. Its chapters play as they are ready.",
        ),
        (
            "de",
            "Bis sein erstes neues Kapitel fertig ist, hören Sie das bisherige",
            "Das erste Kapitel des neuen Hörbuchs ist fertig."
            " Laden Sie die Seite neu, um es anzuhören.",
            "Neu laden",
            "Dieses Hörbuch wird neu erstellt."
            " Seine Kapitel lassen sich hören, sobald sie fertig sind.",
        ),
    ],
)
def test_listen_says_when_regenerating_first_chapter_is_ready(
    signed_in: Page,
    live: Live,
    language: str,
    running_old: str,
    first_ready: str,
    reload_label: str,
    running: str,
) -> None:
    """#2500: a Listen page opened while a Regenerate still makes its first chapter follows the
    job's events, updates #regenerating-note once the first new chapter is ready, closes its
    EventSource cleanly, and offers a Reload button that loads the new audiobook."""
    page = signed_in
    document = older_book(page, live)
    page.context.add_cookies([{"name": COOKIE, "value": language, "url": live.url}])
    page.add_init_script(TRACK_EVENTS)
    first_hold = Hold(after=0)
    second_hold = Hold(after=1)
    live.voice.fail_on = first_hold
    answer = page.request.post(
        f"{live.url}/api/v1/jobs",
        headers={"Origin": live.url},
        data={"kind": "audio", "document": document, "regenerate": True},
    )
    assert answer.status == 202, answer.text()
    job = live.state.board.get(answer.json()["id"])
    try:
        assert first_hold.reached.wait(30)
        opened(page, live, document, "listen")
        note = page.locator("#regenerating-note")
        expect(note).to_be_visible()
        expect(note).to_contain_text(running_old)
        expect(note).to_have_attribute("aria-live", "polite")
        expect(page.locator("#regenerating-reload")).to_have_count(0)
        # release chapter 1 while holding chapter 2 so the job is still running
        live.voice.fail_on = second_hold
        first_hold.gate.set()
        assert second_hold.reached.wait(30)
        expect(note).to_contain_text(first_ready, timeout=15_000)
        reload_btn = page.locator("#regenerating-reload")
        expect(reload_btn).to_be_visible()
        expect(reload_btn).to_have_text(reload_label)
        # the EventSource is closed once ready arrives so the page holds no connection
        streams = page.evaluate("() => window.__es")
        assert len(streams) == 1
        assert streams[0]["closed"] is True
        check_axe(page, f"listen, {language}, regenerating first chapter ready")
        # clicking Reload loads the new growing audiobook
        with page.expect_navigation():
            reload_btn.click()
        expect(page.locator("#regenerating-note")).to_have_text(running)
        expect(page.locator("#regenerating-reload")).to_have_count(0)
    finally:
        first_hold.gate.set()
        second_hold.gate.set()
        live.voice.fail_on = lambda text: False
        job.join(60)


@pytest.mark.parametrize("outcome", ["cancelled", "failed"])
def test_listen_hides_regenerating_note_when_job_ends_before_first_chapter(
    signed_in: Page, live: Live, outcome: str
) -> None:
    """#2500: if the Regenerate is cancelled or fails before any chapter is ready, the old
    audiobook still plays: the note hides instead of falsely claiming the new book is ready,
    and the EventSource closes cleanly."""
    page = signed_in
    document = older_book(page, live)
    page.add_init_script(TRACK_EVENTS)
    reached = threading.Event()
    gate = threading.Event()
    fail_all = outcome == "failed"

    def hold_or_fail(text: str) -> bool:
        if not reached.is_set():
            reached.set()
            gate.wait(120)
        return fail_all

    live.voice.fail_on = hold_or_fail
    answer = page.request.post(
        f"{live.url}/api/v1/jobs",
        headers={"Origin": live.url},
        data={"kind": "audio", "document": document, "regenerate": True},
    )
    assert answer.status == 202, answer.text()
    job = live.state.board.get(answer.json()["id"])
    try:
        assert reached.wait(30)
        opened(page, live, document, "listen")
        note = page.locator("#regenerating-note")
        expect(note).to_be_visible()
        expect(note).to_contain_text("Until its first new chapter is ready")
        if outcome == "cancelled":
            live.state.board.cancel(job.id)
        gate.set()
        job.join(60)
        assert str(job.state) == outcome
        expect(note).to_be_hidden(timeout=15_000)
        expect(page.locator("#regenerating-reload")).to_have_count(0)
        streams = page.evaluate("() => window.__es")
        assert len(streams) == 1
        assert streams[0]["closed"] is True
    finally:
        gate.set()
        live.voice.fail_on = lambda text: False
        job.join(60)
