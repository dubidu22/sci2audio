"""The AI chooser in a real browser (#1659, ADR 0002): the switch and the model in Settings,
the cost and the spending limit on Prepare before Make, the warning below a limit that is
lower than the proposed one, and the cheaper model for one document; and the job card that
tells what was decided and spent while the job runs and when it is done, the list of what
a model decided on Prepare, and Listen showing what was heard (#1660). The decider is the
fake of `conftest.serve`; the fence in `signed_in` fails on any request the page makes
outside the test server, so no page reaches a model either."""

from __future__ import annotations

import json
import re
import threading
from typing import Any

import pytest
from chooser_helpers import FakeDecider
from playwright.sync_api import FilePayload, Page, expect

from conftest import Hold, Live, at_rest, check_axe, settled
from sci2audio.app import JobSettings, load_settings, save_settings
from sci2audio.app.claude import claude_source
from sci2audio.app.cost import CHEAPER_MODEL, DEFAULT_MODEL, PRICES_DATE
from sci2audio.web.i18n import COOKIE
from sci2audio.web.jobs import JobKind

SWITCH = "Let a Claude model decide unsure spots"
# two chapters, one unsure spot each: a bracket that may cite a source or give a date
BOOK: FilePayload = {
    "name": "book.md",
    "mimeType": "text/markdown",
    "buffer": (
        b"# Alpha\n\nWe met again (Summer, 2019) at the lake. It was warm and the water "
        b"was still. Nobody wanted to leave before the evening.\n\n"
        b"# Beta\n\nThey left early (Winter, 2020) for the hills. The road was long and "
        b"the snow had only just begun to fall.\n"
    ),
}


def open_book(page: Page, live: Live) -> str:
    page.goto(live.url + "/")
    page.set_input_files("#file", files=[BOOK])
    page.get_by_role("button", name="Open and analyse").click()
    page.wait_for_url(re.compile(r"/documents/[0-9a-f]{16}"))
    expect(page.locator("#summary")).to_be_visible()
    settled(page)
    return page.url.rsplit("/", 1)[1].split("#")[0]


def make(page: Page) -> dict[str, Any]:
    """Click Make and wait for the audiobook; the job as the API tells it."""
    page.get_by_role("button", name="Make the audiobook").click()
    page.wait_for_url(re.compile(r"/jobs/[0-9a-f]{16}-audio-\d+"))
    expect(page.locator("#result")).to_have_text("Your audiobook is ready", timeout=60_000)
    job = page.url.rsplit("/", 1)[1].split("#")[0]
    answer = page.request.get(f"{page.url.split('/jobs/')[0]}/api/v1/jobs/{job}")
    assert answer.ok
    return dict(answer.json())


def saved(live: Live) -> JobSettings:
    return load_settings(live.config.config_file)[0]


def test_the_switch_is_off_until_turned_on_and_survives_a_make(signed_in: Page, live: Live) -> None:
    page = signed_in
    live.install_voice()
    page.goto(live.url + "/settings")
    at_rest(page)
    switch = page.get_by_role("switch", name=SWITCH)
    expect(switch).not_to_be_checked()
    expect(page.locator("#ai-status")).to_contain_text("A key was found in ANTHROPIC_API_KEY")
    expect(page.locator("#ai-prices")).to_contain_text("Claude Haiku 5.5 $0.10 sent")
    check_axe(page, "settings, AI chooser off")

    with page.expect_response(
        lambda r: r.url.endswith("/api/v1/settings") and r.request.method == "PUT"
    ) as answer:
        switch.check()
    assert answer.value.status == 200
    expect(page.locator("#message")).to_have_text(
        "The AI chooser is on. Nothing is sent before you make an audiobook."
    )
    with page.expect_response(
        lambda r: r.url.endswith("/api/v1/settings") and r.request.method == "PUT"
    ):
        page.get_by_label("Model", exact=True).select_option(CHEAPER_MODEL)
    expect(page.locator("#message")).to_have_text("The AI chooser will ask Claude Haiku 5.5.")
    assert (saved(live).ai, saved(live).ai_model) == (True, CHEAPER_MODEL)
    page.reload()
    expect(page.get_by_role("switch", name=SWITCH)).to_be_checked()
    expect(page.get_by_label("Model", exact=True)).to_have_value(CHEAPER_MODEL)
    check_axe(page, "settings, AI chooser on")

    # saving the defaults keeps both
    at_rest(page)
    page.get_by_role("button", name="Save the defaults").click()
    expect(page.locator("#message")).to_have_text("Saved. New audiobooks use these defaults.")
    assert (saved(live).ai, saved(live).ai_model) == (True, CHEAPER_MODEL)

    open_book(page, live)
    cost = page.locator("#ai-cost")
    expect(cost).to_contain_text("2 unsure spots in this text, 0 already decided.")
    expect(cost).to_contain_text("Asking Claude Haiku 5.5 about the rest costs under $0.01.")
    limit = page.get_by_label("Spending limit for this document, in dollars")
    expect(limit).to_have_value("0.10")
    expect(page.locator("#ai-warning")).to_have_count(0)
    check_axe(page, "prepare with the AI chooser's cost")
    assert live.ai_calls == []  # nothing is asked before Make
    assert live.ai.made == []

    job = make(page)
    assert job["settings"]["ai"] is True
    assert job["settings"]["ai_model"] == CHEAPER_MODEL
    assert job["settings"]["ai_limit"] == 0.1
    assert len(live.ai_calls) == 1
    assert live.ai.made == [CHEAPER_MODEL]
    # Make remembers the voice and the folder, and leaves the switch and the model as saved
    assert (saved(live).ai, saved(live).ai_model) == (True, CHEAPER_MODEL)
    assert saved(live).ai_limit is None


def test_a_limit_below_the_proposed_one_warns_and_offers_the_cheaper_model(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    live.install_voice()
    save_settings(JobSettings(ai=True), live.config.config_file)
    open_book(page, live)
    limit = page.get_by_label("Spending limit for this document, in dollars")
    expect(limit).to_have_value("0.10")
    expect(page.locator("#ai-about")).to_contain_text("Claude Opus 5.5")
    region = page.locator("#ai-warning-region")
    expect(region).to_have_attribute("role", "status")  # what comes into it is announced
    expect(region).to_be_empty()

    limit.fill("0.05")
    warning = region.locator("#ai-warning")
    expect(warning).to_contain_text(
        "With this limit, Claude Opus 5.5 may not decide every unsure spot; the rules "
        "decide the rest. Claude Haiku 5.5 would cost under $0.01."
    )
    check_axe(page, "prepare with the limit warning")
    limit.fill("0.04")  # typing on keeps the one warning, said once
    expect(page.locator("#ai-warning")).to_have_count(1)
    limit.fill("0.2")
    expect(page.locator("#ai-warning")).to_have_count(0)
    limit.fill("0.05")

    page.get_by_role("button", name="Use Claude Haiku 5.5 for this document").click()
    expect(page.locator("#ai-warning")).to_have_count(0)
    expect(limit).to_have_value("0.10")
    expect(limit).to_be_focused()
    expect(page.locator("#ai-about")).to_contain_text("Asking Claude Haiku 5.5")
    expect(page.locator("#message")).to_have_text("Claude Haiku 5.5 is used for this document.")
    assert live.ai_calls == []

    job = make(page)
    assert job["settings"]["ai_model"] == CHEAPER_MODEL
    assert job["settings"]["ai_limit"] == 0.1
    assert live.ai.made == [CHEAPER_MODEL]
    assert len(live.ai_calls) == 1
    assert saved(live).ai_model == DEFAULT_MODEL  # the model was for this document only


def test_going_on_with_a_low_limit_sends_that_limit(signed_in: Page, live: Live) -> None:
    page = signed_in
    live.install_voice()
    save_settings(JobSettings(ai=True), live.config.config_file)
    open_book(page, live)
    limit = page.get_by_label("Spending limit for this document, in dollars")

    limit.fill("")  # no amount: Make asks for one and starts nothing
    page.get_by_role("button", name="Make the audiobook").click()
    expect(page.locator("#message")).to_have_text(
        "Type a spending limit in dollars, 0 or more; 0 sends nothing."
    )
    expect(page.locator("#message")).to_be_focused()
    assert live.state.board.current is None

    limit.fill("0.01")  # less than one request may cost
    expect(page.locator("#ai-warning")).to_be_visible()
    job = make(page)
    assert job["settings"]["ai_model"] == DEFAULT_MODEL
    assert job["settings"]["ai_limit"] == 0.01
    assert live.ai_calls == []  # the limit let no request through
    record = next(live.config.work_root.rglob("audio.json"))
    assert json.loads(record.read_text(encoding="utf-8"))["ai"]["stopped"] == "limit"


def test_turning_the_switch_on_asks_for_a_new_analysis(signed_in: Page, live: Live) -> None:
    page = signed_in
    live.install_voice()
    document = open_book(page, live)
    expect(page.locator("#ai-cost")).to_have_count(0)
    expect(page.locator("#make")).not_to_have_attribute("aria-disabled", "true")
    save_settings(JobSettings(ai=True), live.config.config_file)
    page.goto(f"{live.url}/documents/{document}")
    settled(page)
    expect(page.locator("#make")).to_have_attribute("aria-disabled", "true")
    expect(page.locator("#make-note")).to_have_text(
        "Update the analysis first to see what your changes do."
    )
    page.get_by_role("button", name="Update the analysis").click()
    expect(page.locator("#ai-cost")).to_be_visible()
    settled(page)
    expect(page.locator("#make")).not_to_have_attribute("aria-disabled", "true")
    assert live.ai_calls == []


def test_make_on_a_page_opened_before_the_switch_was_turned_on_keeps_it_off(
    signed_in: Page, live: Live
) -> None:
    """#2450: the audiobook is made as the report on screen was, with the switch off, though
    it was turned on in Settings since (another tab, or Back): left out, the saved one would
    count."""
    page = signed_in
    live.install_voice()
    open_book(page, live)
    expect(page.locator("#ai-cost")).to_have_count(0)
    save_settings(JobSettings(ai=True), live.config.config_file)
    job = make(page)
    assert job["settings"]["ai"] is False
    record = next(live.config.work_root.rglob("audio.json"))
    data = json.loads(record.read_text(encoding="utf-8"))
    assert "ai" not in data["settings"]
    assert "ai" not in data
    assert live.ai_calls == []
    assert live.ai.made == []
    assert saved(live).ai is True  # Make leaves the switch as saved


def test_the_chooser_in_german(signed_in: Page, live: Live) -> None:
    page = signed_in
    live.install_voice()
    save_settings(JobSettings(ai=True), live.config.config_file)
    document = open_book(page, live)
    page.goto(f"{live.url}/language?language=de&back=/settings")
    expect(page.get_by_role("heading", name="KI-Auswahl")).to_be_visible()
    expect(page.get_by_role("switch", name="Ein Claude-Modell unsichere Stellen")).to_be_checked()
    expect(page.locator("#ai-prices")).to_contain_text(
        "Claude Haiku 5.5 0,10\N{NO-BREAK SPACE}$ gesendet"
    )
    check_axe(page, "settings in German, AI chooser on")
    page.goto(f"{live.url}/documents/{document}")
    settled(page)
    cost = page.locator("#ai-cost")
    expect(cost).to_contain_text("2 unsichere Stellen in diesem Text, 0 schon entschieden.")
    limit = page.get_by_label("Ausgabengrenze für dieses Dokument, in Dollar")
    limit.fill("0.05")
    expect(page.locator("#ai-warning")).to_contain_text("Claude Haiku 5.5 würde unter 0,01")
    expect(
        page.get_by_role("button", name="Claude Haiku 5.5 für dieses Dokument verwenden")
    ).to_be_visible()
    check_axe(page, "prepare in German with the limit warning")
    assert live.ai_calls == []


# --- the job card, the check table and Listen (#1660) --------------------------------------

NBSP = "\u00a0"
CARD = {
    "en": {
        "head": "Deciding unsure spots with AI",
        "asking": "AI: 0 of 2 unsure spots decided, 0 tokens, about $0.00 of $0.10",
        "decided": "AI: 2 of 2 unsure spots decided, 120 tokens, under $0.01 of $0.10",
        "done": f"AI: 2 of 2 unsure spots decided, 120 tokens, under $0.01 "
        f"(estimate, prices of {PRICES_DATE})",
        "ready": "Your audiobook is ready",
    },
    "de": {
        "head": "Die KI entscheidet unsichere Stellen",
        "asking": f"KI: 0 von 2 unsicheren Stellen entschieden, 0 Token, etwa 0,00{NBSP}$ "
        f"von 0,10{NBSP}$",
        "decided": f"KI: 2 von 2 unsicheren Stellen entschieden, 120 Token, unter 0,01{NBSP}$ "
        f"von 0,10{NBSP}$",
        "done": f"KI: 2 von 2 unsicheren Stellen entschieden, 120 Token, unter 0,01{NBSP}$ "
        f"(Schätzung, Preise vom {PRICES_DATE})",
        "ready": "Ihr Hörbuch ist fertig",
    },
}


@pytest.mark.parametrize("language", ["en", "de"])
def test_the_job_card_tells_what_the_chooser_decided_and_spent_without_a_reload(
    signed_in: Page, live: Live, language: str
) -> None:
    page = signed_in
    words = CARD[language]
    live.install_voice()
    save_settings(JobSettings(ai=True), live.config.config_file)
    asked = threading.Event()
    answer = threading.Event()

    def waits(questions: object) -> None:
        asked.set()
        answer.wait(120)

    assert isinstance(live.ai.decider, FakeDecider)
    live.ai.decider.failures = waits
    hold = Hold(after=1)
    live.voice.fail_on = hold
    try:
        open_book(page, live)
        page.context.add_cookies([{"name": COOKIE, "value": language, "url": live.url}])
        page.reload()
        settled(page)
        at_rest(page)
        page.locator("#make").click()
        page.wait_for_url(re.compile(r"/jobs/[0-9a-f]{16}-audio-\d+"))
        assert asked.wait(60)

        # the request is out: nothing is decided yet
        line = page.locator("#job-ai")
        expect(page.locator("#job-chapter")).to_have_text(words["head"])
        expect(line).to_have_text(words["asking"])
        at_rest(page)
        page.set_viewport_size({"width": 1024, "height": 768})
        check_axe(page, f"{language}: the card while the chooser asks")
        page.evaluate("() => { window.sameLoad = true; }")
        page.locator("#job-status").evaluate(
            """region => {
                window.said = [];
                new MutationObserver(() => window.said.push(region.textContent))
                    .observe(region, {childList: true, characterData: true, subtree: true});
            }"""
        )

        # the answer comes and the first chapter is spoken: the line follows and stays
        answer.set()
        assert hold.reached.wait(60)
        expect(line).to_have_text(words["decided"])
        expect(line).to_be_visible()
        assert page.evaluate("() => window.sameLoad === true")
        # a screen reader is told the line with the progress, once per phase at most (D-253);
        # the figures can come while the chooser's phase still runs, so they are said with
        # the next phase, which may reach the page after the line does (#2006)
        page.wait_for_function(
            "decided => window.said.some(text => text.includes(decided))", arg=words["decided"]
        )
        said = [text for text in page.evaluate("() => window.said") if words["decided"] in text]
        assert said
        heads = [text.split(", ")[0] for text in said]
        assert len(heads) == len(set(heads)), said
        # what the script drew is what the server draws first
        drawn = page.request.get(page.url).text()
        assert f'<p id="job-ai" class="job-count">{words["decided"]}</p>' in drawn
        check_axe(page, f"{language}: the card with the chooser's figures")

        hold.gate.set()
        expect(page.locator("#result")).to_have_text(words["ready"], timeout=60_000)
        expect(page.locator("#job-ai")).to_have_text(words["done"])
        check_axe(page, f"{language}: the done card with the chooser's totals")
    finally:
        answer.set()
        hold.gate.set()


def figures(decided: int, tokens: tuple[int, int], cost: float) -> dict[str, Any]:
    """An audio job's `ai` progress value as the job writes it: two spots, both asked."""
    usage = {"input": tokens[0], "output": tokens[1], "cache_read": 0, "cache_write": 0}
    return {"spots": 2, "to_ask": 2, "decided": decided, "usage": usage, "cost": cost, "limit": 0.1}


@pytest.mark.parametrize("language", ["en", "de"])
def test_the_decided_figures_and_the_first_chapter_ready_are_said_together(
    signed_in: Page, live: Live, language: str
) -> None:
    """One stream event that ends the chooser's phase and makes the first chapter playable
    writes the status region once, with both (#2006): the chapter's sentence used to replace
    the progress at once, so the decided figures were never said (D-253)."""
    page = signed_in
    words = CARD[language]
    head, ready = {
        "en": ("Speaking chapter 2 of 2, ", "Chapter 1 is ready."),
        "de": ("Kapitel 2 von 2 wird gesprochen, ", "Kapitel 1 ist bereit."),
    }[language]
    document = open_book(page, live)
    shown = threading.Event()
    gate = threading.Event()

    def work(job: Any) -> list[object]:
        job.report({"phase": "choosing", "chapters": 2, "ai": figures(0, (0, 0), 0.0)})
        shown.wait(30)
        job.report(
            {
                "phase": "speaking",
                "chapters": 2,
                "chapter": 1,
                "chapter_number": 2,
                "chapter_chunks_done": 0,
                "chapter_chunks_total": 2,
                "chunks_done": 2,
                "chunks_total": 4,
                "playable": [0],
                "ai": figures(2, (100, 20), 0.001),
            }
        )
        gate.wait(60)
        return []

    page.context.add_cookies([{"name": COOKIE, "value": language, "url": live.url}])
    job = live.state.board.start(JobKind.AUDIO, document, {}, work, cancellable=False)
    try:
        page.goto(f"{live.url}/jobs/{job.id}")
        expect(page.locator("#job-ai")).to_have_text(words["asking"])
        page.locator("#job-status").evaluate(
            """region => {
                window.said = [];
                new MutationObserver(() => window.said.push(region.textContent))
                    .observe(region, {childList: true, characterData: true, subtree: true});
            }"""
        )
        shown.set()
        expect(page.locator("#job-ai")).to_have_text(words["decided"])
        expect(page.locator("#start-listening-box")).to_be_visible()
        said = page.evaluate("() => window.said")
        assert len(said) == 1, said  # one event, one announcement
        assert said[0].startswith(head), said
        assert said[0].endswith(f"{words['decided']}. {ready}"), said
    finally:
        shown.set()
        gate.set()
        job.join(10)


def test_prepare_lists_what_was_decided_and_listen_shows_it_as_read(
    signed_in: Page, live: Live
) -> None:
    page = signed_in
    live.install_voice()
    save_settings(JobSettings(ai=True), live.config.config_file)
    document = open_book(page, live)
    expect(page.locator("#ai-decided")).to_have_count(0)
    make(page)
    asked = len(live.ai_calls)

    # the analysis made again reads the stored answers: both brackets stay, as dates
    page.goto(f"{live.url}/documents/{document}")
    settled(page)
    at_rest(page)
    page.get_by_role("button", name="Update the analysis").click()
    decided = page.locator("#ai-decided")
    expect(decided).to_have_count(1)
    settled(page)
    at_rest(page)
    page.set_viewport_size({"width": 1024, "height": 768})
    decided.locator("summary").click()
    expect(decided.locator("summary")).to_have_text("Decided by AI (2)")
    expect(decided.locator("li")).to_have_count(2)
    expect(decided.locator("li").first).to_contain_text(
        "(Summer, 2019): a date or period, read as printed"
    )
    check_axe(page, "prepare with the list of what a model decided")

    page.goto(f"{live.url}/documents/{document}/listen")
    at_rest(page)
    expect(page.locator("#play")).to_be_enabled()
    expect(page.locator("s.cut")).to_have_count(0)  # the rules alone would cut both
    expect(page.locator("main")).to_contain_text("We met again (Summer, 2019) at the lake.")
    assert len(live.ai_calls) == asked  # the pages asked nothing


STORED = "sk-ant-test-3141592653-typed-into-settings"  # made up: no key of anyone


def test_a_key_is_stored_in_the_keychain_and_removed_from_settings(
    signed_in: Page, live: Live
) -> None:
    """The key's field (#1689): drawn hidden while the switch is off, and nothing looks in
    the store; shown when the switch is turned on; storing and removing change the status
    line; the key is never on the page."""
    page = signed_in
    keys = live.keys
    live.state.decider = claude_source({}, keys)  # the real source, on an empty environment
    page.goto(live.url + "/settings")
    at_rest(page)
    form = page.locator("#ai-key")
    expect(form).to_be_hidden()
    assert keys.calls == []

    switch = page.get_by_role("switch", name=SWITCH)
    with page.expect_response(
        lambda r: r.url.endswith("/api/v1/ai/key") and r.request.method == "GET"
    ):
        switch.check()
    expect(form).to_be_visible()
    status = page.locator("#ai-status")
    expect(status).to_contain_text(
        "No key was found in ANTHROPIC_API_KEY or in the system keychain."
    )
    field = page.get_by_label("Anthropic API key")
    expect(field).to_have_attribute("type", "password")
    expect(field).to_have_value("")
    remove = page.get_by_role("button", name="Remove the stored key")
    expect(remove).to_be_hidden()
    check_axe(page, "settings, the key's field")

    field.fill(STORED)
    page.get_by_role("button", name="Store the key").click()
    expect(page.locator("#message")).to_have_text("The key is stored in the system keychain.")
    expect(status).to_have_text("The key stored in the system keychain is used.")
    expect(field).to_have_value("")
    expect(remove).to_be_visible()
    assert keys.key == STORED
    assert keys.calls.count("put") == 1
    assert STORED not in page.content()

    page.reload()
    expect(page.locator("#ai-status")).to_have_text(
        "The key stored in the system keychain is used."
    )
    expect(page.get_by_label("Anthropic API key")).to_have_value("")
    assert STORED not in page.content()

    page.get_by_role("button", name="Remove the stored key").click()
    expect(page.locator("#message")).to_have_text(
        "The stored key is removed from the system keychain."
    )
    expect(page.locator("#ai-status")).to_contain_text("No key was found in ANTHROPIC_API_KEY")
    expect(page.get_by_role("button", name="Remove the stored key")).to_be_hidden()
    assert keys.key == ""

    with page.expect_response(
        lambda r: r.url.endswith("/api/v1/ai/key") and r.request.method == "GET"
    ):
        page.get_by_role("switch", name=SWITCH).uncheck()
    expect(page.locator("#ai-key")).to_be_hidden()
    expect(page.locator("#ai-status")).to_contain_text("No key was found in ANTHROPIC_API_KEY.")
