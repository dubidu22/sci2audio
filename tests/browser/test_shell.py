"""The shell of "The Working Reader" in a real browser (#385, #387; D-663, D-670, D-672):
the rail at the design's widths, its focus ring, the bundled fonts, the Highlighter rule,
reduced motion, and axe on every page with dark chosen in Settings as well as by the system.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import Browser, Page, expect
from test_flow import open_paper

from conftest import Live, at_rest, axe_problems, check_axe

WIDTHS = {1440: 900, 1280: 800}

# What a page may never paint in a highlighter colour (DESIGN.md, the Highlighter rule): the
# wordmark's "2" is the one place the design gives reading yellow outside the text.
CONTROLS = "button, .btn, .chip, .nav a, .rail-foot a, .shelf a, .seg, input, select, progress"
HIGHLIGHTED = """(selector) => {
    const probe = document.createElement("span");
    document.body.append(probe);
    const names = ["--hl-read", "--hl-note", "--hl-quote", "--hl-card", "--hl-mark"];
    const colours = names.map((name) => {
        probe.style.setProperty("color", `var(${name})`);
        return getComputedStyle(probe).color;
    });
    probe.remove();
    const found = [];
    for (const el of document.querySelectorAll(selector)) {
        const style = getComputedStyle(el);
        for (const part of ["backgroundColor", "borderTopColor", "color"]) {
            const where = `${el.tagName}#${el.id}.${el.className} ${part}`;
            if (colours.includes(style[part])) found.push(where);
        }
    }
    return found;
}"""


def pages(page: Page, live: Live) -> list[str]:
    document = open_paper(page, live)
    return ["/", f"/documents/{document}", "/voice", "/privacy", "/settings", "/jobs/nothing"]


def rail_width(page: Page) -> float:
    width = page.evaluate("() => document.querySelector('.rail').getBoundingClientRect().width")
    return float(width)


def scrolls_sideways(page: Page) -> bool:
    return bool(
        page.evaluate(
            "() => document.documentElement.scrollWidth > document.documentElement.clientWidth"
        )
    )


def test_the_rail_at_the_designs_widths(signed_in: Page, live: Live) -> None:
    page = signed_in
    for path in pages(page, live):
        for width, height in WIDTHS.items():
            page.set_viewport_size({"width": width, "height": height})
            page.goto(live.url + path)
            assert rail_width(page) == (264 if width == 1440 else 232), (path, width)
            assert not scrolls_sideways(page), (path, width)


def test_the_rail_stays_in_view_while_the_page_scrolls(signed_in: Page, live: Live) -> None:
    page = signed_in
    page.set_viewport_size({"width": 1280, "height": 500})
    open_paper(page, live)
    page.mouse.move(800, 300)
    page.mouse.wheel(0, 2000)
    page.wait_for_function("() => window.scrollY > 300")
    top = page.evaluate("() => document.querySelector('.rail').getBoundingClientRect().top")
    assert top == 0
    expect(
        page.locator(".rail").get_by_role("link", name="Settings", exact=True)
    ).to_be_in_viewport()


def focus_colour(page: Page, selector: str) -> str:
    page.locator(selector).first.focus()
    return str(page.evaluate("() => getComputedStyle(document.activeElement).outlineColor"))


@pytest.mark.parametrize("dark", [False, True])
def test_the_focus_ring_in_the_rail_and_on_paper(signed_in: Page, live: Live, dark: bool) -> None:
    page = signed_in
    if dark:
        page.emulate_media(color_scheme="dark")
    page.goto(live.url + "/settings")
    page.keyboard.press("Tab")  # keyboard focus, so :focus-visible applies
    yellow = "rgb(255, 233, 74)" if not dark else "rgb(242, 220, 58)"
    on_paper = "rgb(35, 64, 168)" if not dark else "rgb(95, 182, 240)"  # cobalt, quote blue
    assert focus_colour(page, ".nav a") == yellow
    assert focus_colour(page, "#settings-folder") == on_paper
    page.emulate_media(color_scheme="light")


def test_the_bundled_fonts_load(signed_in: Page, live: Live) -> None:
    page = signed_in
    page.goto(live.url + "/settings")
    page.evaluate("() => document.fonts.load('15px \"Atkinson Hyperlegible\"')")
    page.evaluate("() => document.fonts.load('20px Literata')")
    page.evaluate("() => document.fonts.ready")
    assert page.evaluate("() => document.fonts.check('15px \"Atkinson Hyperlegible\"')")
    assert page.evaluate("() => document.fonts.check('700 15px \"Atkinson Hyperlegible\"')")
    assert page.evaluate("() => document.fonts.check('20px Literata')")
    family = page.evaluate("() => getComputedStyle(document.body).fontFamily")
    # Chromium and Firefox write the name in quotes, WebKit without them
    assert family.split(",")[0].strip().strip("\"'") == "Atkinson Hyperlegible", family
    # every request stayed on this server: the fence in conftest fails the test otherwise


# app.css applies and every web font the page asked for is in. WebKit reports a font still
# on its way as "error" once its short block period is over (font-display: swap).
AT_REST = """() => getComputedStyle(document.querySelector('.skip')).position === "absolute"
    && [...document.fonts].some((f) => f.status === "loaded")
    && [...document.fonts].every((f) => ["loaded", "unloaded"].includes(f.status))"""


async def late_fonts(self: StaticFiles, path: str, scope: Any) -> Any:
    if path.startswith("fonts/"):
        await asyncio.sleep(0.3)
    return await serve_static(self, path, scope)


serve_static = StaticFiles.get_response


def test_every_navigation_returns_with_the_page_at_rest(
    signed_in: Page, live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1416: WebKit at times asks for the web fonts only after the load event, and a click
    made while they arrive was lost, in any test. So every navigation in these tests returns
    once the page is at rest, whatever kind it is: the signed-in page, a goto, a reload,
    back, forward, a link followed. The fonts come late here, so a page that returned early
    still waits for them; in Chromium and Firefox the load event waits for them anyway."""
    page = signed_in
    assert page.evaluate(AT_REST), "signed in"
    monkeypatch.setattr(StaticFiles, "get_response", late_fonts)
    # WebKit leaves the fonts until after the load event in about one navigation of six
    for _ in range(3):
        page.goto(live.url + "/settings")
        assert page.evaluate(AT_REST), "goto"
        page.goto(live.url + "/voice")
        assert page.evaluate(AT_REST), "goto"
        page.reload()
        assert page.evaluate(AT_REST), "reload"
        page.go_back()
        assert page.evaluate(AT_REST), "back"
        page.go_forward()
        assert page.evaluate(AT_REST), "forward"
        page.locator("#nav-captures").click()
        page.wait_for_url(live.url + "/captures")
        assert page.evaluate(AT_REST), "a link followed"


def test_a_page_without_scripts_is_waited_for_until_its_fonts_are_in(
    browser: Browser, live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#2414: with scripts off, the page's timers and frames never fire, so a wait that polls
    in the page looks once and then hangs whenever the fonts were not in at that look."""
    monkeypatch.setattr(StaticFiles, "get_response", late_fonts)
    context = browser.new_context(java_script_enabled=False)
    try:
        page = context.new_page()
        page.goto(live.start_url)
        page.goto(live.url + "/settings")
        page.evaluate("() => { [...document.fonts].find((f) => f.status === 'unloaded').load(); }")
        assert not page.evaluate(AT_REST)
        at_rest(page)
        assert page.evaluate(AT_REST)
    finally:
        context.close()


def test_a_page_that_reloads_itself_while_it_is_asked_is_asked_again(
    signed_in: Page, live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#2424: a document page reloads itself when its analysis ends. The first question
    `at_rest` puts to the page is lost here to such a reload, before the page answers."""
    page = signed_in
    page.goto(live.url + "/settings")
    page.evaluate("() => { window.before = true; }")
    asked: list[str] = []
    evaluate = Page.evaluate

    def lost_the_first_time(self: Page, expression: str, arg: Any = None) -> Any:
        asked.append(expression)
        if len(asked) == 1:
            return evaluate(self, "() => new Promise(() => location.reload())")
        return evaluate(self, expression, arg)

    with monkeypatch.context() as patched:
        patched.setattr(Page, "evaluate", lost_the_first_time)
        at_rest(page)
    assert len(asked) > 1
    assert page.evaluate("() => window.before") is None  # the page did reload
    assert page.evaluate(AT_REST)


def test_no_highlighter_on_controls_navigation_or_chips(signed_in: Page, live: Live) -> None:
    page = signed_in
    for path in pages(page, live):
        page.goto(live.url + path)
        for scheme in ("light", "dark"):
            page.emulate_media(color_scheme=scheme)
            assert page.evaluate(HIGHLIGHTED, CONTROLS) == [], (path, scheme)
        page.emulate_media(color_scheme="light")
    # the check sees one: a button painted reading yellow
    page.goto(live.url + "/settings")
    page.locator("#settings-save").evaluate(
        "b => b.style.setProperty('background-color', 'var(--hl-read)')"
    )
    assert page.evaluate(HIGHLIGHTED, CONTROLS) != []


def test_nothing_moves_under_reduced_motion(signed_in: Page, live: Live) -> None:
    page = signed_in
    page.emulate_media(reduced_motion="reduce")
    page.goto(live.url + "/settings")
    durations = page.evaluate(
        """() => [...document.querySelectorAll('*')].map((el) => getComputedStyle(el))
            .flatMap((s) => [s.transitionDuration, s.animationDuration])"""
    )
    assert set(",".join(durations).replace(" ", "").split(",")) <= {"0s"}
    page.locator(".nav a").first.hover()
    assert page.evaluate("() => document.getAnimations().length") == 0
    page.emulate_media(reduced_motion="no-preference")
    page.goto(live.url + "/settings")
    switch = page.evaluate(
        "() => getComputedStyle(document.querySelector('.switch')).transitionDuration"
    )
    assert switch != "0s"  # the motion exists, and reduced motion is what stops it


def axe_with_dark_chosen(page: Page, where: str) -> list[str]:
    """axe with dark chosen in Settings while the system is light."""
    page.evaluate("() => { document.documentElement.dataset.theme = 'dark'; }")
    found = axe_problems(page, f"{where} (dark chosen)")
    page.evaluate("() => { delete document.documentElement.dataset.theme; }")
    return found


def test_axe_on_every_page_at_both_widths_and_in_every_scheme(signed_in: Page, live: Live) -> None:
    page = signed_in
    problems: list[str] = []
    for path in pages(page, live):
        for width, height in WIDTHS.items():
            page.set_viewport_size({"width": width, "height": height})
            page.goto(live.url + path)
            check_axe(page, f"{path} at {width}")
            problems += axe_with_dark_chosen(page, f"{path} at {width}")
    assert problems == []
