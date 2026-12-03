"""The AI chooser in a real browser (#1659, ADR 0002): the switch and the model in Settings,
the cost and the spending limit on Prepare before Make, the warning below a limit that is
lower than the proposed one, and the cheaper model for one document. The decider is the
fake of `conftest.serve`; the fence in `signed_in` fails on any request the page makes
outside the test server, so no page reaches a model either."""

from __future__ import annotations

import json
import re
from typing import Any

from playwright.sync_api import FilePayload, Page, expect

from conftest import Live, at_rest, check_axe, settled
from sci2audio.app import JobSettings, load_settings, save_settings
from sci2audio.app.cost import CHEAPER_MODEL, DEFAULT_MODEL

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
