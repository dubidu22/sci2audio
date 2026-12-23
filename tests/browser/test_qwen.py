"""Choose a local German voice before preview and generation (#2572)."""

from dataclasses import replace

import pytest
from playwright.sync_api import Page, expect
from test_flow import open_paper

from conftest import Live, check_axe, small_plan
from sci2audio.app import JobSettings, config, save_settings
from sci2audio.voices import download, qwen
from sci2audio.web import api, pages
from sci2audio.web.i18n import COOKIE


@pytest.mark.parametrize(("locale", "narrator"), [("en", "F1"), ("de", "M2")])
def test_local_voice_choice(
    signed_in: Page, live: Live, monkeypatch: pytest.MonkeyPatch, locale: str, narrator: str
) -> None:
    page = signed_in
    plan = small_plan()
    files = (plan.files[0], replace(plan.files[1], pack="de"))
    for module in (download, api, pages):
        monkeypatch.setattr(module, "download_plan", lambda: replace(plan, files=files))
    available = (*pages.VOICES, *qwen.QWEN)
    for module in (api, pages, config):
        monkeypatch.setattr(module, "VOICES", available)
    monkeypatch.setattr(qwen, "HOME", live.config.models_dir)
    live.install_voice()
    live.voice.german = True
    source = live.voice.source()
    monkeypatch.setattr(
        live.voice,
        "source",
        lambda: replace(
            source,
            voices=(*source.voices, "qwen_f1", "qwen_m2"),
            languages={**source.languages, "qwen_f1": "de-DE", "qwen_m2": "de-DE"},
        ),
    )
    save_settings(
        JobSettings(language="de", output_folder=live.config.output_folder), live.config.config_file
    )
    open_paper(page, live)
    if locale == "de":
        page.context.add_cookies([{"name": COOKIE, "value": "de", "url": live.url}])
        page.reload()
    expect(page.locator("html")).to_have_attribute("lang", locale)
    default = page.get_by_role("radio", name="Thorsten")
    expect(default).to_be_checked()
    default.focus()
    page.keyboard.press("ArrowRight")
    expect(page.get_by_role("radio", name="Qwen F1")).to_be_checked()
    expect(page.locator("#letter-pace")).to_be_hidden()
    default.check()
    expect(page.locator("#letter-pace")).to_be_visible()
    page.get_by_role("radio", name="Qwen " + narrator).check()
    check_axe(page, "German voice choices")
    page.locator("#speed").focus()
    page.keyboard.press("ArrowRight")
    speed = float(page.locator("#speed").input_value())
    assert speed > 1
    page.locator("#preview-listen").click()
    expect(page.locator("#preview-audio")).to_be_visible()
    key = "qwen_" + narrator.lower()
    assert live.voice.spoken[-1][1:] == (key, speed)
    page.locator("#make").click()
    expect(page.locator("#result")).to_be_visible(timeout=15000)
    assert len(live.voice.spoken) > 1
    assert {(v, rate) for _, v, rate in live.voice.spoken} == {(key, speed)}
    assert page.request.get(live.url + "/api/v1/settings").json()["settings"]["voice"] == key
