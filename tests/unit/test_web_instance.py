"""One running sci2audio at a time (#641): a second start of the app or of `sci2audio ui`
finds the running one through its lock, asks it on 127.0.0.1 to show itself and ends; a
lock a crash left behind is replaced; `sci2audio listen` and the command-line jobs are
not affected."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import socket
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_web_window import FakeWebview, FakeWindow, folders  # noqa: F401 (a fixture)
from web_helpers import ORIGIN, anonymous, browser, make_config, program

from sci2audio import __version__
from sci2audio.app import instance as lock_module
from sci2audio.app.instance import Instance, InstanceFile
from sci2audio.web import OutsideJob, bind, create_app, instance, launch, startpage, window

TOKEN = "i" * 43
OTHER = "o" * 43


@pytest.fixture
def lock(tmp_path: Path) -> InstanceFile:
    return InstanceFile(tmp_path / "data" / "app.lock")


@contextlib.contextmanager
def running(tmp_path: Path, token: str | None = TOKEN) -> Iterator[launch.Background]:
    """A real server on 127.0.0.1, as a running sci2audio whose lock holds `token`."""
    sock = bind()
    config = make_config(tmp_path, port=sock.getsockname()[1], instance=token)
    server = launch.Background(sock, config)
    assert server.start()
    try:
        yield server
    finally:
        server.stop(timeout=1)


def closed_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def aged(lock: InstanceFile, seconds: float = instance.STARTING + 60) -> None:
    old = time.time() - seconds
    os.utime(lock.path, (old, old))


def never(*args: Any, **kwargs: Any) -> Any:
    pytest.fail("not to be called")


# ---- taking the lock ------------------------------------------------------------------------


def test_a_first_start_writes_the_lock(lock: InstanceFile) -> None:
    mine = instance.take(8123, file=lock, ask=never)
    assert mine is not None
    assert (mine.port, mine.pid) == (8123, os.getpid())
    assert lock.read() == mine
    instance.release(mine, file=lock)
    assert lock.read() is None


def test_a_second_start_asks_the_running_app_to_show_itself_and_starts_nothing(
    tmp_path: Path, lock: InstanceFile, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(launch, "SHUTDOWN_WAIT", 0.5)
    shown: list[str] = []
    with running(tmp_path) as server:
        server.state.show = lambda: shown.append("shown")
        first = Instance(server.state.config.port, os.getpid(), TOKEN)
        lock.write(first)
        assert instance.take(8123, file=lock) is None
        assert shown == ["shown"]
        assert lock.read() == first  # the running app keeps its lock
        # `sci2audio ui --no-browser` only needs to know: nothing is shown
        assert instance.take(8123, show=False, file=lock) is None
        assert shown == ["shown"]


def test_a_lock_whose_process_is_gone_is_replaced_without_asking(lock: InstanceFile) -> None:
    lock.write(Instance(closed_port(), 4711, TOKEN))
    mine = instance.take(8123, file=lock, ask=never, runs=lambda pid: False)
    assert mine is not None
    assert lock.read() == mine
    assert mine.token != TOKEN


def test_a_lock_whose_server_does_not_answer_is_replaced(lock: InstanceFile) -> None:
    """The process id is some program's (ids are used again), but nothing listens there."""
    lock.write(Instance(closed_port(), os.getpid(), TOKEN))
    aged(lock)
    mine = instance.take(8123, file=lock)
    assert mine is not None
    assert lock.read() == mine


def test_a_server_that_takes_the_connection_and_never_answers_is_given_up(
    lock: InstanceFile, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(instance, "ANSWER_WAIT", 0.3)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as silent:
        silent.bind(("127.0.0.1", 0))
        silent.listen(1)  # another program that got the port: it takes the connection only
        lock.write(Instance(silent.getsockname()[1], os.getpid(), TOKEN))
        aged(lock)
        slept: list[float] = []
        # a hang here is caught by the suite's time limit; the answer wait is what ends it
        mine = instance.take(8123, file=lock, sleep=slept.append)
    assert slept == []  # asked once, given up: not taken for an app still starting
    assert mine is not None
    assert lock.read() == mine


def test_a_sci2audio_that_did_not_write_the_lock_is_not_the_running_app(
    tmp_path: Path, lock: InstanceFile, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The port in a stale lock went to another sci2audio (`sci2audio listen`, or one with
    another lock): it turns the token away, is never asked to show itself, and the lock is
    replaced."""
    monkeypatch.setattr(launch, "SHUTDOWN_WAIT", 0.5)
    shown: list[str] = []
    for token in (OTHER, None):
        with running(tmp_path, token) as server:
            server.state.show = lambda: shown.append("shown")
            lock.write(Instance(server.state.config.port, os.getpid(), TOKEN))
            aged(lock)
            mine = instance.take(8123, file=lock)
            assert mine is not None
            assert lock.read() == mine
    assert shown == []


def test_an_app_that_is_still_starting_is_waited_for(lock: InstanceFile) -> None:
    """Two starts in a row (a double click twice): the first wrote its lock and its server
    is not up yet. The second waits for it instead of taking the lock for stale."""
    first = Instance(closed_port(), os.getpid(), TOKEN)
    lock.write(first)
    asked: list[bool] = []
    slept: list[float] = []

    def ask(found: Instance, *, show: bool) -> bool:
        assert found == first
        asked.append(show)
        return len(asked) == 3

    assert instance.take(8123, file=lock, ask=ask, sleep=slept.append) is None
    assert asked == [True, True, True]
    assert slept == [instance.ASK_AGAIN] * 2
    assert lock.read() == first


def test_an_app_that_never_gets_started_is_given_up_after_a_while(lock: InstanceFile) -> None:
    lock.write(Instance(closed_port(), os.getpid(), TOKEN))
    asked: list[bool] = []

    def ask(found: Instance, *, show: bool) -> bool:
        asked.append(show)
        return False

    def sleep(seconds: float) -> None:  # time passes: the lock gets older
        aged(lock, instance.STARTING / 2 * len(asked))

    mine = instance.take(8123, file=lock, ask=ask, sleep=sleep)
    assert mine is not None
    assert lock.read() == mine
    assert len(asked) == 3  # young, half way, then old enough: given up


def test_the_app_starts_even_when_the_lock_cannot_be_written(tmp_path: Path) -> None:
    blocked = tmp_path / "file"
    blocked.write_text("a file, not a folder", encoding="utf-8")
    lock = InstanceFile(blocked / "app.lock")
    mine = instance.take(8123, file=lock, ask=never)
    assert mine is not None
    instance.release(mine, file=lock)  # nothing to remove: no error


def test_the_lock_is_looked_for_in_the_user_data_folder(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(lock_module, "default_instance_file", lambda: tmp_path / "app.lock")
    mine = instance.take(8123, ask=never)
    assert mine is not None
    assert InstanceFile(tmp_path / "app.lock").read() == mine
    instance.release(mine)
    assert not (tmp_path / "app.lock").exists()


def test_the_question_goes_to_127_0_0_1_and_nowhere_else(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    made: list[tuple[Any, ...]] = []

    class Connection:
        def __init__(self, host: str, port: int, timeout: float) -> None:
            made.append((host, port, timeout))

        def request(self, *args: Any, **kwargs: Any) -> None:
            raise ConnectionRefusedError

        def close(self) -> None:
            made.append(("closed",))

    monkeypatch.setattr(instance.http.client, "HTTPConnection", Connection)
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.example:8080")  # never through a proxy
    assert instance.ask(Instance(8123, 4711, TOKEN), show=True) is False
    assert made == [("127.0.0.1", 8123, instance.ANSWER_WAIT), ("closed",)]


# ---- the running app's answers ---------------------------------------------------------------


def clients(tmp_path: Path, **changes: Any) -> tuple[Any, TestClient]:
    config = make_config(tmp_path, instance=TOKEN, **changes)
    app = create_app(config)
    return app, TestClient(app, base_url=ORIGIN)


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_the_running_app_says_who_it_is_to_the_locks_token_only(tmp_path: Path) -> None:
    app, client = clients(tmp_path)
    config = app.state.sci2audio.config
    answer = client.get("/instance", headers=bearer(TOKEN))
    assert (answer.status_code, answer.json()) == (
        200,
        {"app": "sci2audio", "version": __version__},
    )
    refused = [
        anonymous(app).get("/instance"),
        client.get("/instance", headers=bearer(OTHER)),
        client.get("/instance", headers=bearer(TOKEN[:-1])),
        client.get("/instance", headers={"Authorization": TOKEN}),
        program(app, config).get("/instance"),  # the start-up token opens the interface only
        browser(app, config).get("/instance"),
        program(app, config).post("/instance/show"),
        anonymous(app).post("/instance/show"),
    ]
    for answer in refused:
        assert answer.status_code == 401
        assert answer.json()["error"] == "no-token"
    # and the lock's token opens nothing else
    assert client.get("/", headers=bearer(TOKEN)).status_code == 401
    assert client.get("/api/v1/documents", headers=bearer(TOKEN)).status_code == 401
    assert client.get("/instance/else", headers=bearer(TOKEN)).status_code == 404


def test_the_question_passes_the_checks_every_request_passes(tmp_path: Path) -> None:
    _, client = clients(tmp_path)
    asked = bearer(TOKEN)
    assert (
        client.get("/instance", headers={**asked, "Host": "evil.example:8123"}).status_code == 421
    )
    elsewhere = {**asked, "Origin": "https://elsewhere.example"}
    assert client.post("/instance/show", headers=elsewhere).status_code == 403
    cross = {**asked, "Sec-Fetch-Site": "cross-site"}
    assert client.post("/instance/show", headers=cross).status_code == 403
    assert client.get("/instance/show", headers=asked).status_code == 405
    answer = client.get("/instance", headers=asked)
    assert answer.headers["cache-control"] == "no-store"
    assert "access-control-allow-origin" not in answer.headers


def test_a_server_without_a_lock_answers_nobody(tmp_path: Path) -> None:
    app = create_app(make_config(tmp_path))  # `sci2audio listen`, and most tests
    client = TestClient(app, base_url=ORIGIN)
    for token in (TOKEN, "", "None"):
        assert client.get("/instance", headers=bearer(token)).status_code == 401


def test_the_running_app_shows_itself_when_asked(tmp_path: Path) -> None:
    app, client = clients(tmp_path)
    state = app.state.sci2audio
    asked = bearer(TOKEN)
    # nothing to show yet (the window is still being made)
    assert client.post("/instance/show", headers=asked).json() == {"shown": False}
    shown: list[str] = []
    state.show = lambda: shown.append("shown")
    answer = client.post("/instance/show", headers=asked)
    assert (answer.status_code, answer.json()) == (200, {"shown": True})
    assert shown == ["shown"]

    def broken() -> None:
        raise RuntimeError("the window is gone")

    state.show = broken
    answer = client.post("/instance/show", headers=asked)
    assert (answer.status_code, answer.json()) == (200, {"shown": False})


def test_the_api_document_does_not_name_the_two_routes(tmp_path: Path) -> None:
    """They are for a second start of sci2audio only, as the pages are for the browser."""
    app, _ = clients(tmp_path)
    paths = program(app, app.state.sci2audio.config).get("/openapi.json").json()["paths"]
    assert not any(path.startswith("/instance") for path in paths)


# ---- `sci2audio ui` -----------------------------------------------------------------------


@pytest.fixture
def ui(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """`launch.run` with folders under tmp_path and `serve` replaced: what it was given, and
    the lock as it was while the server ran."""
    seen: dict[str, Any] = {"served": []}

    def serve(sock: socket.socket, config: Any, **options: Any) -> None:
        seen["served"].append(config)
        seen["lock"] = InstanceFile(lock_module.default_instance_file()).read()
        seen["options"] = options

    monkeypatch.setattr(
        launch, "server_config", lambda port, **kw: make_config(tmp_path, port=port, **kw)
    )
    monkeypatch.setattr(launch, "serve", serve)
    monkeypatch.setattr(lock_module, "default_instance_file", lambda: tmp_path / "app.lock")
    monkeypatch.setattr(launch, "SHUTDOWN_WAIT", 0.5)
    seen["file"] = InstanceFile(tmp_path / "app.lock")
    return seen


def test_sci2audio_ui_holds_the_lock_while_it_runs(ui: dict[str, Any]) -> None:
    assert launch.run(say=never) == 0
    (config,) = ui["served"]
    held = ui["lock"]
    assert held == Instance(config.port, os.getpid(), config.instance)
    assert config.instance != config.token  # never the interface's start-up token
    assert ui["file"].read() is None  # let go when the server stopped


def test_the_lock_goes_even_when_the_server_ends_with_an_error(
    ui: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    def serve(sock: socket.socket, config: Any, **options: Any) -> None:
        assert ui["file"].read() is not None
        raise RuntimeError("uvicorn broke")

    monkeypatch.setattr(launch, "serve", serve)
    with pytest.raises(RuntimeError):
        launch.run(say=never)
    assert ui["file"].read() is None


def test_a_second_sci2audio_ui_says_it_is_running_and_ends_with_0(
    tmp_path: Path, ui: dict[str, Any]
) -> None:
    shown: list[str] = []
    said: list[str] = []
    with running(tmp_path / "first") as server:
        server.state.show = lambda: shown.append("shown")
        first = Instance(server.state.config.port, os.getpid(), TOKEN)
        ui["file"].write(first)
        assert launch.run(say=said.append) == 0
        assert shown == ["shown"]
        assert launch.run(say=said.append, open_browser=False) == 0
        assert shown == ["shown"]
        assert ui["file"].read() == first
    assert ui["served"] == []  # no second server
    assert said == [
        "sci2audio is already running on this computer; it was asked to show its page.",
        "sci2audio is already running on this computer; run `sci2audio ui` without "
        "--no-browser to see its page.",
    ]
    assert TOKEN not in "".join(said)


def test_sci2audio_listen_takes_no_lock_and_is_not_stopped_by_one(
    tmp_path: Path, ui: dict[str, Any]
) -> None:
    """The command line's own player (#154) shows an audiobook the command line made: a
    running app cannot show that, so `listen` starts as before."""
    job = OutsideJob("0" * 16, "paper.pdf", tmp_path / "w", tmp_path / "o")
    with running(tmp_path / "first") as server:
        server.state.show = never
        first = Instance(server.state.config.port, os.getpid(), TOKEN)
        ui["file"].write(first)
        assert launch.run(say=never, outside=(job,)) == 0
        assert ui["lock"] == first  # untouched while it ran
        assert ui["file"].read() == first
    (config,) = ui["served"]
    assert config.instance is None
    assert config.outside == (job,)


@pytest.mark.parametrize("open_browser", [True, False])
def test_the_server_shows_itself_by_opening_its_page_in_the_browser_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, open_browser: bool
) -> None:
    """Also where it was started with --no-browser: the second start wants the page."""
    opened: list[str] = []
    pages: list[str] = []

    def open_page(address: str) -> None:
        opened.append(address)
        pages.append(Path(test_page(address)).read_text(encoding="utf-8"))

    def test_page(address: str) -> str:
        import urllib.parse
        import urllib.request

        return urllib.request.url2pathname(urllib.parse.urlparse(address).path)

    async def startup(self: Any, sockets: Any = None) -> None:
        self.started = True

    def run(self: Any, sockets: Any) -> None:
        asyncio.run(self.startup(sockets))
        state = self.config.app.state.sci2audio
        before = list(opened)
        state.show()  # a second start asks, while the first page is still there
        assert len(opened) == len(before) + 1
        assert not any(Path(test_page(address)).exists() for address in before)  # one at a time

    monkeypatch.setattr(launch.webbrowser, "open", open_page)
    monkeypatch.setattr(launch.uvicorn.Server, "startup", startup)
    monkeypatch.setattr(launch.uvicorn.Server, "run", run)
    monkeypatch.setattr(startpage, "default_folder", lambda: tmp_path / "run")
    sock = bind()
    try:
        config = make_config(tmp_path, port=sock.getsockname()[1], instance=TOKEN)
        launch.serve(sock, config, open_browser=open_browser, say=lambda text: None)
    finally:
        sock.close()
    assert len(opened) == (2 if open_browser else 1)
    assert all(address.startswith("file:") for address in opened)
    assert all(config.start_url in page for page in pages)
    assert list((tmp_path / "run").iterdir()) == []


# ---- the app's window --------------------------------------------------------------------


class FakeHandle:
    def ToInt64(self) -> int:
        return 4711


class FakeForm:
    """The window's WinForms form (`native`) as bringing it forward reads it on Windows."""

    WindowState = 0  # normal
    Handle = FakeHandle()


class ShownWindow(FakeWindow):
    """pywebview's window with what bringing it forward uses."""

    def __init__(self, *args: Any, **options: Any) -> None:
        super().__init__(*args, **options)
        self.calls: list[str] = []
        self._on_top = False
        self.native = FakeForm()

    def restore(self) -> None:
        self.calls.append("restore")

    def show(self) -> None:
        self.calls.append("show")

    @property
    def on_top(self) -> bool:
        return self._on_top

    @on_top.setter
    def on_top(self, value: bool) -> None:
        self._on_top = value
        self.calls.append(f"on_top={value}")


class ShownWebview(FakeWebview):
    def create_window(self, title: str, url: str, **options: Any) -> FakeWindow:
        self.windows.append(ShownWindow(title, url, **options))
        return self.windows[-1]


def log_text(folders: Path) -> str:  # noqa: F811 (the fixture's name)
    return (folders / "logs" / "app.log").read_text(encoding="utf-8")


def test_the_app_holds_the_lock_while_its_window_is_open(
    folders: Path,  # noqa: F811
) -> None:
    window.open_log(folders / "logs" / "app.log")
    file = InstanceFile(lock_module.default_instance_file())
    seen: dict[str, Any] = {}

    def while_open(win: FakeWindow) -> None:
        seen["lock"] = file.read()
        port = int(win.url.split(":")[2].split("/")[0])
        seen["port"] = port
        win.events.loaded.fire()  # the window can take calls
        # a second start, as it asks: the running app brings its window forward, on the
        # window's own thread (#1749)
        seen["second"] = instance.take(8123, file=file)
        calls: list[str] = win.calls  # type: ignore[attr-defined]
        deadline = time.monotonic() + 10
        while "show" not in calls and time.monotonic() < deadline:
            time.sleep(0.01)
        seen["calls"] = list(calls)

    webview = ShownWebview(while_open)
    assert window.run_window(webview) == 0
    held = seen["lock"]
    assert (held.port, held.pid) == (seen["port"], os.getpid())
    assert seen["second"] is None
    assert "show" in seen["calls"]
    assert file.read() is None  # let go when the window closed
    text = log_text(folders)
    assert "another start asked: the window was brought forward" in text
    assert held.token not in text


def test_a_second_start_of_the_app_opens_no_window_and_ends_with_0(
    folders: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window.open_log(folders / "logs" / "app.log")
    file = InstanceFile(lock_module.default_instance_file())
    shown: list[str] = []
    webview = FakeWebview()
    with running(folders / "first") as server:
        server.state.show = lambda: shown.append("shown")
        first = Instance(server.state.config.port, os.getpid(), TOKEN)
        file.write(first)
        assert window.run_window(webview) == 0
        assert file.read() == first
    assert shown == ["shown"]
    assert webview.windows == []
    assert webview.started == []
    text = log_text(folders)
    assert "sci2audio is already running: it was asked to show itself" in text
    assert "running in a window" not in text
    assert TOKEN not in text


def test_a_second_start_of_the_app_without_a_window_ends_with_0_too(
    folders: Path,  # noqa: F811
    ui: dict[str, Any],
) -> None:
    window.open_log(folders / "logs" / "app.log")
    shown: list[str] = []
    with running(folders / "first") as server:
        server.state.show = lambda: shown.append("shown")
        ui["file"].write(Instance(server.state.config.port, os.getpid(), TOKEN))
        assert window.run_browser() == 0
    assert shown == ["shown"]
    assert ui["served"] == []
    text = log_text(folders)
    assert "sci2audio is already running: it was asked to show itself" in text
    assert "running in the browser" not in text
    assert "stopped" not in text


def test_the_app_without_a_window_logs_its_run_as_before(
    folders: Path,  # noqa: F811
    ui: dict[str, Any],
) -> None:
    window.open_log(folders / "logs" / "app.log")
    assert window.run_browser() == 0
    (config,) = ui["served"]
    assert config.launched_as == "browser"
    lines = [line.split(" INFO ")[1] for line in log_text(folders).splitlines()]
    assert lines == ["running in the browser", "stopped"]


def test_a_second_start_for_the_self_test_fails_and_says_why(
    folders: Path,  # noqa: F811
) -> None:
    """The installers' self test must test the copy it started, never pass on another's."""
    file = InstanceFile(lock_module.default_instance_file())
    report = folders / "report.json"
    with running(folders / "first") as server:
        server.state.show = never
        file.write(Instance(server.state.config.port, os.getpid(), TOKEN))
        assert window.run_window(FakeWebview(), selftest=report) == 1
    assert json.loads(report.read_text(encoding="utf-8")) == {"already_running": True}


def test_a_window_that_cannot_be_brought_forward_is_logged_and_stays(
    folders: Path,  # noqa: F811
) -> None:
    window.open_log(folders / "logs" / "app.log")
    sock = bind()
    config = make_config(folders, port=sock.getsockname()[1], launched_as="window")
    try:
        app_window = window.AppWindow(FakeWebview(), launch.Background(sock, config), config)
        app_window.window = FakeWindow("sci2audio", config.start_url)  # no restore, no show
        app_window.bring_forward()  # never raises: the window's own thread goes on
    finally:
        sock.close()
    assert "the window could not be brought forward" in log_text(folders)


def test_on_macos_the_app_itself_comes_forward(
    folders: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    activated: list[bool] = []
    later: list[Any] = []

    class App:
        def activateIgnoringOtherApps_(self, flag: bool) -> None:
            activated.append(flag)

    class AppKit:
        NSApp = App()

    monkeypatch.setattr(window, "load_appkit", lambda: AppKit)
    # AppKit is asked on its main thread, where pywebview's Cocoa engine runs its calls
    monkeypatch.setattr(window, "on_main_thread", lambda call, *args: later.append((call, args)))
    sock = bind()
    config = make_config(folders, port=sock.getsockname()[1], launched_as="window")
    try:
        app_window = window.AppWindow(
            FakeWebview(), launch.Background(sock, config), config, platform="darwin"
        )
        app_window.window = ShownWindow("sci2audio", config.start_url)
        app_window.bring_forward()
    finally:
        sock.close()
    assert app_window.window.calls == ["restore", "show"]  # no on-top trick on macOS
    ((call, args),) = later
    call(*args)
    assert activated == [True]


def test_on_windows_a_window_that_is_not_minimised_keeps_its_size(
    folders: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The window is put on top for a moment through the system's call, which lets go of
    Python's interpreter lock while the GUI thread handles it, never through pywebview's
    `on_top`: that sets the form's TopMost from this thread with the lock held, while the
    GUI thread needs the lock for its own callbacks, and the window hung (#1749)."""

    class Form(FakeForm):
        WindowState = 2  # maximised

    raised: list[int] = []
    monkeypatch.setattr(window, "put_on_top", raised.append)
    sock = bind()
    config = make_config(folders, port=sock.getsockname()[1], launched_as="window")
    try:
        app_window = window.AppWindow(
            FakeWebview(), launch.Background(sock, config), config, platform="win32"
        )
        win = ShownWindow("sci2audio", config.start_url)
        win.native = Form()  # type: ignore[attr-defined]
        app_window.window = win
        app_window.bring_forward()
        assert win.calls == ["show"]  # never on_top
        assert raised == [4711]
        win.calls.clear()
        Form.WindowState = 1  # minimised
        app_window.bring_forward()
        assert win.calls == ["restore", "show"]
        assert raised == [4711, 4711]
    finally:
        sock.close()


class User32:
    """The system's user32 as `put_on_top` calls it."""

    def __init__(self, answer: int = 1) -> None:
        self.calls: list[tuple[Any, ...]] = []
        self.answer = answer

    def SetWindowPos(self, *args: Any) -> int:
        self.calls.append(args)
        return self.answer


def test_putting_on_top_raises_the_window_for_a_moment_without_moving_or_activating_it() -> None:
    user32 = User32()
    window.put_on_top(4711, user32)
    flags = window.SWP_NOSIZE | window.SWP_NOMOVE | window.SWP_NOACTIVATE
    assert user32.calls == [
        (4711, window.HWND_TOPMOST, 0, 0, 0, 0, flags),
        (4711, window.HWND_NOTOPMOST, 0, 0, 0, 0, flags),
    ]
    with pytest.raises(OSError, match="SetWindowPos refused"):  # bring_forward logs it
        window.put_on_top(4711, User32(answer=0))
