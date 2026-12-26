"""Browser tests of the interface (#77, #8; D-257, D-259): a real sci2audio server on
127.0.0.1 in this process, driven by Playwright through pytest-playwright.

- Every test here carries the `browser` marker: CI runs them in their own job (Chromium on
  every PR; Firefox and WebKit on Linux too when a PR changes a web path, reported only until
  #437 closes; all three nightly, WebKit on macOS too), not in the three-system matrix.
- The server gets the fake voice, a fake voice download and a small download plan, so no
  test needs the 355 MB of voice files or the network; ffmpeg is real (a few seconds).
- The AI chooser gets a fake decider that answers without a request (#1659): no test reads a
  key of this computer or reaches a model; the key store is one in memory (#1689).
- The page may only talk to this server: every other request is aborted and fails the
  test, and the Python side runs under `no_network`.
- `SCI2AUDIO_CHROMIUM` names a Chromium to launch instead of Playwright's own (a machine
  with a browser installed some other way).
"""

from __future__ import annotations

import functools
import hashlib
import math
import os
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "unit"))

import uvicorn
from audio_fakes import FakeVoice
from axe_playwright_python.sync_playwright import Axe
from chooser_helpers import FakeDecider, MemoryKeys
from cli_helpers import FakeSource
from playwright.sync_api import Error, Page, Route, expect
from web_helpers import make_config, offline  # noqa: F401 - fixture

from sci2audio.voices import download as download_module
from sci2audio.voices.download import DownloadPlan, RemoteFile
from sci2audio.web import api, create_app, pages
from sci2audio.web.launch import bind, uvicorn_config

HERE = Path(__file__).parent

# the voice download the tests agree to: two small files from a host that doesn't exist
SERVED = {
    "https://example.test/kokoro.bin": b"k" * 4000,
    "https://example.test/voice.bin": b"v" * 1500,
}


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if Path(str(item.fspath)).is_relative_to(HERE):
            item.add_marker(pytest.mark.browser)


@pytest.fixture(scope="session")
def browser_type_launch_args(browser_type_launch_args: dict[str, Any]) -> dict[str, Any]:
    chromium = os.environ.get("SCI2AUDIO_CHROMIUM")
    if chromium:
        return {**browser_type_launch_args, "executable_path": chromium}
    return browser_type_launch_args


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args: dict[str, Any], browser_name: str) -> dict[str, Any]:
    """English in WebKit whatever the computer's language: WebKit on macOS asks for the
    system's languages, and on a German Mac every page came in German (#699). Chromium and
    Firefox ask for English already, and a `locale` there would also outrank a test's own
    `page.set_extra_http_headers` asking for German."""
    if browser_name == "webkit" and "locale" not in browser_context_args:
        return {**browser_context_args, "locale": "en-US"}
    return browser_context_args


class SlowFetch:
    """The voice download's fetch: serves `SERVED` in blocks, `delay` seconds apart."""

    def __init__(self, delay: float = 0.0) -> None:
        self.delay = delay
        self.fetched: list[str] = []

    def __call__(self, url: str, out: Any, on_bytes: Any) -> None:
        self.fetched.append(url)
        data = SERVED[url]
        for start in range(0, len(data), 500):
            time.sleep(self.delay)
            out.write(data[start : start + 500])
            on_bytes(len(data[start : start + 500]))


def small_plan() -> DownloadPlan:
    files = tuple(
        RemoteFile(
            url,
            f"voice/{url.rsplit('/', 1)[1]}",
            len(data),
            hashlib.sha256(data).hexdigest(),
            "Apache-2.0 (test files)",
        )
        for url, data in SERVED.items()
    )
    return DownloadPlan(files, sum(f.size for f in files), ("Test voice: Apache-2.0.",))


@dataclass
class Live:
    """A running server and what the tests may want to look at."""

    url: str
    start_url: str
    config: Any
    state: Any
    voice: FakeVoice
    fetch: SlowFetch
    outside: list[str] = field(default_factory=list)  # requests the page tried elsewhere
    # the AI chooser's fake decider source (#1659): `ai.made` are the models asked for
    ai: FakeSource = field(default_factory=lambda: FakeSource(FakeDecider("b")))
    # the key store in memory that stands for the system keychain (#1689)
    keys: MemoryKeys = field(default_factory=MemoryKeys)

    @property
    def ai_calls(self) -> list[Any]:
        """Every request the AI chooser's fake decider got, as its questions."""
        assert isinstance(self.ai.decider, FakeDecider)
        return self.ai.decider.calls

    def install_voice(self) -> None:
        for file in small_plan().files:
            target = self.config.models_dir / file.target
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(SERVED[file.url])


@contextmanager
def serve(
    tmp_path: Path,
    voice: FakeVoice,
    fetch: SlowFetch,
    ai: FakeSource | None = None,
    **changes: Any,
) -> Iterator[Live]:
    """A server run on a port of its own, on the folders under `tmp_path`: a second call
    with the same `tmp_path` is the next run of sci2audio on the same computer (#153).
    `changes` go into its configuration (the app without a window: `launched_as`, #215).
    `ai` is the AI chooser's decider source, a fake that answers every question (#1659)."""
    chooser = ai or FakeSource(FakeDecider("b"))
    keys = MemoryKeys()
    sock = bind()
    port = sock.getsockname()[1]
    config = make_config(tmp_path, port=port, **changes)
    app = create_app(
        config,
        fetch=fetch,
        voice=lambda models_dir: voice.source(),
        decider=chooser.source(),
        keys=keys,
    )
    server = uvicorn.Server(uvicorn_config(app))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "the server did not start"
        time.sleep(0.01)
    state = app.state.sci2audio
    try:
        yield Live(
            config.origin, config.start_url, config, state, voice, fetch, ai=chooser, keys=keys
        )
    finally:
        state.stopping.set()
        state.board.shutdown(5)
        state.kept.dispose()
        server.should_exit = True
        thread.join(10)
        sock.close()


@pytest.fixture
def live(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    offline: list[str],  # noqa: F811
) -> Iterator[Live]:
    plan = small_plan()
    for module in (download_module, api, pages):
        monkeypatch.setattr(module, "download_plan", lambda: plan)
    with serve(tmp_path, FakeVoice(), SlowFetch()) as running:
        yield running


def inside(url: str, origin: str) -> bool:
    """True for a request to the test server, or for a `blob:` URL of its origin: an object
    in the page's memory, never a network request. WebKit routes those too, as images, once
    a file is chosen in a file input (#205)."""
    return url.startswith((origin + "/", "blob:" + origin + "/"))


@pytest.fixture
def signed_in(page: Page, live: Live) -> Iterator[Page]:
    """The page, signed in through the start link like a person, and fenced in."""

    def fence(route: Route) -> None:
        if inside(route.request.url, live.url):
            route.continue_()
        else:
            live.outside.append(route.request.url)
            route.abort()

    page.route("**/*", fence)
    # Silent: headless WebKit and Firefox play the fake voice's tones through the speakers.
    # Volume, not `muted`, which would also loosen the browsers' rules for starting audio.
    page.context.add_init_script(
        """document.addEventListener("loadstart", (event) => {
            if (event.target instanceof HTMLMediaElement) event.target.volume = 0;
        }, true);"""
    )
    page.set_default_timeout(15_000)
    page.goto(live.start_url)
    assert page.url == live.url + "/"
    yield page
    assert live.outside == [], "the page tried to reach something outside the server"


def trace_without_dom_snapshots(page: Page, config: pytest.Config) -> None:
    """A trace (`--tracing`, as the isolation runs record) goes on from here with its
    screenshots but without a DOM snapshot per action (#1999): the page's own thread copies
    the whole page for each, about 3 s on an M-series Mac for the thousand-page book and
    over 7 s on a GitHub runner, and a click waits for two of them inside its 15 s. What
    was traced before this call is dropped."""
    if config.getoption("--tracing") == "off":
        return
    page.context.tracing.stop()
    page.context.tracing.start(screenshots=True, snapshots=False, sources=True)


# --- accessibility (D-257) ----------------------------------------------------------------

AXE = Axe()
WCAG = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]


def axe_problems(page: Page, where: str) -> list[str]:
    """Every WCAG A/AA violation, whatever its impact, and serious or critical
    best-practice findings (D-257), as readable lines. Waits for the page's load event
    first: a click doesn't, and without app.css axe finds problems that aren't there."""
    page.wait_for_load_state("load")
    position = page.evaluate("() => getComputedStyle(document.querySelector('.skip')).position")
    assert position == "absolute", f"{where}: the page's stylesheet is not applied"
    # Firefox before 163 crashes the page (a null pointer, Mozilla bug 2090055) when an
    # element's `ariaLabelledByElements` is read in two JavaScript worlds: axe-core 4.14
    # reads it in the page's, Playwright's look-up by name in its own (#2439). Without the
    # property axe reads the attribute, the only way our pages set it. To go once
    # Playwright's Firefox is 163 or newer.
    if page.context.browser.browser_type.name == "firefox":  # type: ignore[union-attr]
        page.evaluate("() => { delete Element.prototype.ariaLabelledByElements; }")
    found: list[str] = []
    wcag = AXE.run(page, options={"runOnly": {"type": "tag", "values": WCAG}})
    best = AXE.run(page, options={"runOnly": {"type": "tag", "values": ["best-practice"]}})
    for result, serious_only in ((wcag, False), (best, True)):
        for violation in result.response["violations"]:
            if serious_only and violation.get("impact") not in ("serious", "critical"):
                continue
            targets = [node.get("target") for node in violation.get("nodes", [])][:3]
            found.append(f"{where}: {violation['id']} ({violation.get('impact')}) {targets}")
    return found


# WebKit tabs to buttons and links only with Alt held, as Safari does unless its setting is
# on; on macOS plain Tab skips them (#205)
TAB = {"webkit": "Alt+Tab"}


def tab_key(page: Page) -> str:
    return TAB.get(page.context.browser.browser_type.name, "Tab")  # type: ignore[union-attr]


def open_side_panel(page: Page) -> None:
    """Open the Listen page's side panel by its button, unless it is open: it is closed until
    P or the button (#2302, spec #2294 decision 23). Below 1700 px it opens over the figures
    pane and closes when the focus leaves it; from 1700 px it stands beside the pane."""
    toggle = page.locator("#panel-toggle")
    if toggle.get_attribute("aria-expanded") != "true":
        toggle.click()
    expect(page.locator("#context")).to_be_visible()


def click_focuses(page: Page) -> bool:
    """False in WebKit on macOS, which follows Safari's rule that a click gives a button no
    focus (#498): there a test checks a focus that a click would give only by the keys."""
    name = page.context.browser.browser_type.name  # type: ignore[union-attr]
    return not (name == "webkit" and sys.platform == "darwin")


def drag_by(page: Page, x: float, y: float, dx: float, dy: float, steps: int = 5) -> None:
    """Press the mouse at (x, y), move it by (dx, dy) in `steps` even moves and let go.
    In Firefox every move stops at the window's edge: there Playwright sends a move past the
    edge as a move to the window's corner with no button held and no release after it, which
    a pane's handle takes as a drag far across (#2456). A person's drag, held by pointer
    capture, keeps its real place outside the window, so Chromium and WebKit go past it."""
    low, right, foot = -math.inf, math.inf, math.inf
    viewport = page.viewport_size
    if page.context.browser.browser_type.name == "firefox" and viewport:  # type: ignore[union-attr]
        low, right, foot = 0, viewport["width"] - 1, viewport["height"] - 1
    page.mouse.move(x, y)
    page.mouse.down()
    for step in range(1, steps + 1):
        to_x = min(max(x + dx * step / steps, low), right)
        to_y = min(max(y + dy * step / steps, low), foot)
        page.mouse.move(to_x, to_y)
    page.mouse.up()


def at_rest(page: Page) -> None:
    """Wait until a page that was just drawn stops moving: app.css applies and the web fonts
    its text uses are in. A page still moves while they arrive, and in WebKit and Firefox a
    click in that moment did nothing: no summary opened, no link followed (nightly-green
    PR 3 traces, #509). Works before the load event too, so also while app.js is held back:
    `document.fonts.ready` would not do, WebKit settles it only after the load event.
    WebKit calls a font still on its way "error" once its short block period is over
    (`font-display: swap`), so only "loaded" and "unloaded" (never asked for) are at rest
    (#1416); the bundled fonts never fail, and `test_the_bundled_fonts_load` says so."""
    expect(page.locator(".skip")).to_have_css("position", "absolute")  # app.css applies
    # `document.body` is null in the first moment of a page that reloads itself; a layout
    # starts the fonts the page shows
    fonts_in = """() => {
        document.body?.getBoundingClientRect();
        const faces = [...document.fonts];
        return faces.some((f) => f.status === "loaded")
            && faces.every((f) => f.status === "loaded" || f.status === "unloaded");
    }"""
    # Asked from here again and again, not with `wait_for_function`: that polls by the page's
    # own frames, which never come with scripts off, so it looked once, then hung (#2414).
    # The answer of a page that reloads itself in that moment is lost (a document page at the
    # end of its analysis, #2424): the reloaded page is asked again.
    deadline = time.monotonic() + 30
    while True:
        try:
            if page.evaluate(fonts_in):
                return
        except Error as error:
            if "Execution context was destroyed" not in error.message:
                raise
        assert time.monotonic() < deadline, "the web fonts did not arrive within 30 s"
        page.wait_for_timeout(50)


def still(page: Page) -> None:
    """Wait until the page has not scrolled for ten frames. A move or a focus scrolls it
    smoothly, and what is checked is the layout at rest: mid-scroll, on Linux CI, axe saw
    the text passing under the footnote strip as covering the strip's Skip footnotes
    switch, or the switch as covering a button of the text (#2307), and the text column
    stood elsewhere before the side panel opened than after (#2403). Ten frames, because
    Firefox stays up to five on the last pixel but one. Not `at_rest`, which waits for the
    stylesheet and the fonts of a page just drawn."""
    page.evaluate(
        """() => new Promise((done) => {
            let last = null;
            let same = 0;
            const step = () => {
                const now = document.scrollingElement.scrollTop;
                same = now === last ? same + 1 : 0;
                last = now;
                if (same >= 10) done();
                else requestAnimationFrame(step);
            };
            requestAnimationFrame(step);
        })"""
    )


def looked_at_rest(page: Page, look: str, arg: Any = None) -> tuple[Any, bool]:
    """What `look` (a script of one argument, `arg`) finds once five frames in a row found
    the same (with none still `moving`), and whether they did within 100 frames. The page
    places its bar and its flags in a frame of their own, which a busy computer draws late
    (#2433, #2404), so this waits for frames and not for a time. It never waits for the
    right answer, so one that stays wrong is told."""
    # the look is written into the script, not sent to `eval`: the pages' Content-Security-
    # Policy refuses that
    script = """(arg) => new Promise((done) => {
        const see = LOOK;
        let last = "";
        let same = 0;
        let frames = 0;
        const step = () => {
            const now = see(arg);
            const told = JSON.stringify(now);
            same = !now?.moving && told === last ? same + 1 : (!now?.moving ? 1 : 0);
            last = told;
            frames += 1;
            if (same === 5 || frames === 100) done({ now, rest: same === 5 });
            else requestAnimationFrame(step);
        };
        requestAnimationFrame(step);
    })"""
    found: dict[str, Any] = page.evaluate(script.replace("LOOK", look), arg)
    return found["now"], bool(found["rest"])


# The navigations of a page that wait for its load event unless told otherwise (#1416)
NAVIGATIONS = ("goto", "reload", "go_back", "go_forward", "wait_for_url")


def resting(navigate: Callable[..., Any]) -> Callable[..., Any]:
    """`navigate`, returning once the page it led to is `at_rest`. Only after a navigation
    that waited for the load event (a test that asks for "commit" or "domcontentloaded" acts
    on purpose before it) and only on a page of the app, which has the skip link: a
    download or a browser error page has no fonts to wait for."""

    @functools.wraps(navigate)
    def wrapped(page: Page, *args: Any, **kwargs: Any) -> Any:
        result = navigate(page, *args, **kwargs)
        if (
            kwargs.get("wait_until") in (None, "load", "networkidle")
            and page.locator(".skip").count()
        ):
            at_rest(page)
        return result

    return wrapped


@pytest.fixture(autouse=True)
def navigations_at_rest(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every navigation in these tests returns once the page is at rest, on every page,
    the signed-in one and those a test opens itself included: in WebKit a click made while
    the web fonts still arrived was lost, about once in 16 runs of a shard in tests that
    never waited for them (#1416). No test needs to call `at_rest` after a navigation."""
    for name in NAVIGATIONS:
        monkeypatch.setattr(Page, name, resting(getattr(Page, name)))


def settle(page: Page, still: int = 40, selector: str | None = None) -> None:
    """Wait until the page, or the box of `selector`, has not scrolled for `still` frames in
    a row."""
    page.evaluate(
        """([wanted, selector]) => new Promise((resolve) => {
            const box = selector ? document.querySelector(selector) : document.scrollingElement;
            let last = box.scrollTop;
            let count = 0;
            const step = () => {
                if (box.scrollTop === last) count++;
                else { count = 0; last = box.scrollTop; }
                if (count >= wanted) resolve();
                else requestAnimationFrame(step);
            };
            requestAnimationFrame(step);
        })""",
        [still, selector],
    )


def settled(page: Page) -> None:
    """Wait until the document page no longer follows the analysis and is fully loaded.
    The report can be on disk while the job is still the running one; a page drawn in that
    moment shows the summary and still reloads itself when the job ends, under a test's key
    presses (#138). The reloaded page has no `data-events` as soon as its first bytes are
    parsed, before app.css applies: a Tab then gets the browser's own 1 px focus ring, so
    wait for the load event and the page's stylesheet too (#166). Its fonts too: in the
    WebKit shard a Make clicked while they still arrived did nothing (#1173, #1224)."""
    expect(page.locator("#document[data-events]")).to_have_count(0)
    page.wait_for_load_state("load")
    at_rest(page)


def check_axe(page: Page, where: str) -> None:
    """axe in the page's colour scheme and in the other one."""
    problems = axe_problems(page, f"{where} (light)")
    page.emulate_media(color_scheme="dark")
    problems += axe_problems(page, f"{where} (dark)")
    page.emulate_media(color_scheme="light")
    assert problems == []


class Hold:
    """The fake voice's `fail_on`: lets `after` sentences through, then holds the next one
    until `gate` opens; never fails."""

    def __init__(self, after: int) -> None:
        self.after = after
        self.calls = 0
        self.reached = threading.Event()
        self.gate = threading.Event()

    def __call__(self, text: str) -> bool:
        self.calls += 1
        if self.calls > self.after:
            self.reached.set()
            self.gate.wait(120)
        return False


def saving(page: Page, path: str) -> Any:
    """Wait for the GET that saves a choice and goes back (`/appearance`, `/language`): the
    page is often on that address already, so `wait_for_url` returns before the cookie is
    set (#429). Use it as `with saving(page, "/appearance"): ...`."""
    return page.expect_response(lambda answer: urlsplit(answer.url).path == path)
