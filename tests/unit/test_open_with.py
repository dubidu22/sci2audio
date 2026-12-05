"""Open files with sci2audio from the file manager (#640): a file handed to the app at its
start is opened as a file opened in the interface is, and the window or the browser starts
on its document page; a second start hands its files to the running sci2audio over its
127.0.0.1 server with the lock's token (#641) and ends; a file that cannot be opened is
said to the person by the start they made."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import threading
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_web_instance import (  # noqa: F401 (ui is a fixture)
    TOKEN,
    ShownWindow,
    bearer,
    clients,
    closed_port,
    never,
    running,
    ui,
)
from test_web_window import FakeWebview, FakeWindow, folders  # noqa: F401 (fixtures)
from web_helpers import ORIGIN, anonymous, browser, make_config, pdf_bytes

from sci2audio.app import instance as lock_module
from sci2audio.app.instance import Instance, InstanceFile
from sci2audio.web import bind, create_app, instance, launch, startpage, window
from sci2audio.web.instance import Problem

PAGE = re.compile(r"^/documents/[0-9a-f]{16}$")


def a_pdf(folder: Path, name: str = "paper.pdf") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(pdf_bytes())
    return path


# ---- the start link leads on to the opened file's page ----------------------------------------


def test_the_start_link_can_lead_on_to_a_documents_page(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    app = create_app(config)
    link = config.start_url_to("/documents/0123456789abcdef")
    assert link == f"{config.start_url}&next=/documents/0123456789abcdef"
    assert config.start_url_to("/") == config.start_url
    answer = anonymous(app).get(link.removeprefix(ORIGIN), follow_redirects=False)
    assert answer.status_code == 303
    assert answer.headers["location"] == "/documents/0123456789abcdef"
    assert answer.headers["set-cookie"].startswith(f"{config.cookie_name}={config.token};")


@pytest.mark.parametrize(
    "where",
    [
        "https://example.org/",
        "//example.org/documents/0123456789abcdef",
        "/documents/0123456789abcdef/../../quit",
        "/documents/0123456789ABCDEF",
        "/documents/0123456789abcdef/listen",
        "/quit",
        "/documents/0123456789abcde",
        "",
    ],
)
def test_the_start_link_leads_nowhere_but_a_documents_page(tmp_path: Path, where: str) -> None:
    """Never an open redirect, nor a step the person did not ask for (Quit)."""
    config = make_config(tmp_path)
    app = create_app(config)
    answer = anonymous(app).get(
        "/start", params={"token": config.token, "next": where}, follow_redirects=False
    )
    assert (answer.status_code, answer.headers["location"]) == (303, "/")


def test_two_places_to_lead_on_to_lead_to_the_library(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    app = create_app(config)
    page = "/documents/0123456789abcdef"
    answer = anonymous(app).get(
        f"/start?token={config.token}&next={page}&next={page}", follow_redirects=False
    )
    assert answer.headers["location"] == "/"


def test_the_start_page_goes_on_to_the_documents_page_too(tmp_path: Path) -> None:
    """From the start page on disk the server answers with a page that goes on by itself
    (#117): to the opened file's page when the link names one."""
    config = make_config(tmp_path)
    app = create_app(config)
    link = config.start_url_to("/documents/0123456789abcdef").removeprefix(ORIGIN)
    answer = anonymous(app).get(
        link, headers={"Sec-Fetch-Site": "cross-site"}, follow_redirects=False
    )
    assert answer.status_code == 200
    assert '<meta http-equiv="refresh" content="0;url=/documents/0123456789abcdef">' in answer.text
    assert config.token not in answer.text


# ---- opening a file the app was handed ---------------------------------------------------------


def test_a_handed_file_is_opened_as_a_file_opened_in_the_interface(tmp_path: Path) -> None:
    app, _ = clients(tmp_path)
    state = app.state.sci2audio
    path = a_pdf(tmp_path / "files")
    opened = instance.open_files(state, [path])
    assert opened.problems == []
    (document,) = opened.documents
    stored = state.store.get(document)
    assert stored is not None
    assert stored.name == "paper.pdf"
    assert stored.source.read_bytes() == path.read_bytes()
    assert opened.page == f"/documents/{document}"


def test_of_several_files_each_is_opened_and_the_last_ones_page_is_shown(tmp_path: Path) -> None:
    app, _ = clients(tmp_path)
    first = a_pdf(tmp_path / "files", "first.pdf")
    second = tmp_path / "files" / "second.md"
    second.write_text("# Second\n\nA short text.\n", encoding="utf-8")
    opened = instance.open_files(app.state.sci2audio, [first, second])
    assert len(opened.documents) == 2
    assert opened.page == f"/documents/{opened.documents[-1]}"


def test_a_file_that_cannot_be_opened_is_a_problem_and_the_others_open(tmp_path: Path) -> None:
    app, _ = clients(tmp_path)
    folder = tmp_path / "files"
    good = a_pdf(folder)
    word = folder / "letter.docx"
    word.write_bytes(b"PK")
    gone = folder / "gone.pdf"
    opened = instance.open_files(app.state.sci2audio, [word, good, gone])
    assert len(opened.documents) == 1
    assert [problem.kind for problem in opened.problems] == ["unsupported-file", "store-failed"]
    assert "letter.docx" in opened.problems[0].message
    assert "gone.pdf" in opened.problems[1].message
    assert opened.page == f"/documents/{opened.documents[0]}"
    nothing = instance.open_files(app.state.sci2audio, [gone])
    assert (nothing.documents, nothing.page) == ([], None)


def test_a_file_larger_than_the_limit_is_a_problem(tmp_path: Path) -> None:
    app, _ = clients(tmp_path, upload_limit=10)
    opened = instance.open_files(app.state.sci2audio, [a_pdf(tmp_path / "files")])
    assert [problem.kind for problem in opened.problems] == ["too-large"]


# ---- the running app is handed the files of a second start ----------------------------------


def test_the_running_app_opens_handed_files_and_shows_the_last_ones_page(tmp_path: Path) -> None:
    app, client = clients(tmp_path)
    state = app.state.sci2audio
    shown: list[str] = []
    state.open_page = shown.append
    path = a_pdf(tmp_path / "files")
    answer = client.post("/instance/open", headers=bearer(TOKEN), json={"paths": [str(path)]})
    assert answer.status_code == 200
    found = answer.json()
    assert found["problems"] == []
    (document,) = found["opened"]
    assert shown == [f"/documents/{document}"]


def test_the_running_app_names_what_it_could_not_open_and_shows_itself(tmp_path: Path) -> None:
    app, client = clients(tmp_path)
    state = app.state.sci2audio
    shown: list[str] = []
    state.show = lambda: shown.append("shown")
    state.open_page = never
    paths = [str(tmp_path / "gone.pdf"), "relative.pdf"]
    answer = client.post("/instance/open", headers=bearer(TOKEN), json={"paths": paths})
    found = answer.json()
    assert found["opened"] == []
    assert [problem["error"] for problem in found["problems"]] == ["store-failed", "bad-request"]
    assert shown == ["shown"]


def test_a_running_app_without_a_page_to_show_still_opens_the_files(tmp_path: Path) -> None:
    app, client = clients(tmp_path)  # the window is still being made: nothing to show yet
    path = a_pdf(tmp_path / "files")
    answer = client.post("/instance/open", headers=bearer(TOKEN), json={"paths": [str(path)]})
    assert len(answer.json()["opened"]) == 1
    assert app.state.sci2audio.store.all() != []


def test_only_the_locks_token_hands_files_over(tmp_path: Path) -> None:
    app, client = clients(tmp_path)
    config = app.state.sci2audio.config
    body = {"paths": [str(a_pdf(tmp_path / "files"))]}
    for refused in (
        anonymous(app).post("/instance/open", json=body),
        browser(app, config).post("/instance/open", json=body, headers={"Origin": ORIGIN}),
        TestClient(app, base_url=ORIGIN).post(
            "/instance/open", json=body, headers=bearer(config.token)
        ),
    ):
        assert refused.status_code == 401
    assert app.state.sci2audio.store.all() == []
    cross = {**bearer(TOKEN), "Sec-Fetch-Site": "cross-site"}
    assert client.post("/instance/open", json=body, headers=cross).status_code == 403


def test_a_second_start_hands_its_files_to_the_running_app_and_starts_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(launch, "SHUTDOWN_WAIT", 0.5)
    lock = InstanceFile(tmp_path / "data" / "app.lock")
    shown: list[str] = []
    told: list[list[Problem]] = []
    path = a_pdf(tmp_path / "files")
    with running(tmp_path / "first") as server:
        server.state.show = never  # the file's page is shown instead
        server.state.open_page = shown.append
        lock.write(Instance(server.state.config.port, os.getpid(), TOKEN))
        # the path as the file manager gives it, or relative to where the start was made
        monkeypatch.chdir(path.parent)
        held = instance.take(8123, files=[Path(path.name)], tell=told.append, file=lock)
        assert held is None
        documents = server.state.store.all()
    assert [document.name for document in documents] == ["paper.pdf"]
    assert shown == [f"/documents/{documents[0].id}"]
    assert told == []


def test_a_second_start_tells_the_person_what_the_running_app_could_not_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(launch, "SHUTDOWN_WAIT", 0.5)
    lock = InstanceFile(tmp_path / "data" / "app.lock")
    told: list[list[Problem]] = []
    with running(tmp_path / "first") as server:
        server.state.show = lambda: None
        lock.write(Instance(server.state.config.port, os.getpid(), TOKEN))
        gone = tmp_path / "gone.pdf"
        assert instance.take(8123, files=[gone], tell=told.append, file=lock) is None
    ((problem,),) = told
    assert problem.kind == "store-failed"
    assert "gone.pdf" in problem.message


def test_a_running_app_that_stops_answering_is_said_to_have_got_nothing(
    tmp_path: Path,
) -> None:
    """It answered who it is, then went away before the files were handed over."""
    lock = InstanceFile(tmp_path / "data" / "app.lock")
    lock.write(Instance(8123, os.getpid(), TOKEN))
    told: list[list[Problem]] = []

    def gone(found: Instance, files: Any) -> list[Problem]:
        return instance.hand_over(Instance(closed_port(), found.pid, found.token), files)

    held = instance.take(
        8124,
        files=[tmp_path / "a.pdf"],
        tell=told.append,
        file=lock,
        ask=lambda instance, *, show: True,
        hand=gone,
    )
    assert held is None
    ((problem,),) = told
    assert problem.kind == "not-answered"


def test_files_that_come_once_the_lock_was_found_held_are_handed_over_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On macOS the Finder hands the app its files as Apple Events, which come only after
    the start found the lock held (#1746): asked for then, they go the same way."""
    monkeypatch.setattr(launch, "SHUTDOWN_WAIT", 0.5)
    lock = InstanceFile(tmp_path / "data" / "app.lock")
    shown: list[str] = []
    told: list[list[Problem]] = []
    path = a_pdf(tmp_path / "files")
    with running(tmp_path / "first") as server:
        server.state.show = lambda: shown.append("shown")
        server.state.open_page = shown.append
        lock.write(Instance(server.state.config.port, os.getpid(), TOKEN))
        held = instance.take(8123, tell=told.append, file=lock, later=lambda: [path])
        assert held is None
        documents = server.state.store.all()
    assert [document.name for document in documents] == ["paper.pdf"]
    assert shown == ["shown", f"/documents/{documents[0].id}"]
    assert told == []


def test_files_that_come_later_and_find_nobody_are_said_to_have_got_nothing(
    tmp_path: Path,
) -> None:
    lock = InstanceFile(tmp_path / "data" / "app.lock")
    lock.write(Instance(8123, os.getpid(), TOKEN))
    told: list[list[Problem]] = []

    def gone(found: Instance, files: Any) -> list[Problem]:
        return instance.hand_over(Instance(closed_port(), found.pid, found.token), files)

    held = instance.take(
        8124,
        tell=told.append,
        file=lock,
        ask=lambda instance, *, show: True,
        hand=gone,
        later=lambda: [tmp_path / "a.pdf"],
    )
    assert held is None
    ((problem,),) = told
    assert problem.kind == "not-answered"
    assert "a.pdf" in problem.message


def test_a_start_that_takes_the_lock_waits_for_no_later_files(tmp_path: Path) -> None:
    """The window opens the files the Finder hands it itself (#1728)."""
    lock = InstanceFile(tmp_path / "data" / "app.lock")
    assert instance.take(8123, file=lock, ask=never, later=never) is not None


def test_a_start_with_files_asks_for_no_later_ones(tmp_path: Path) -> None:
    lock = InstanceFile(tmp_path / "data" / "app.lock")
    lock.write(Instance(8123, os.getpid(), TOKEN))
    handed: list[list[Path]] = []

    def hand(found: Instance, files: Any) -> list[Problem]:
        handed.append(list(files))
        return []

    ask = lambda instance, *, show: True  # noqa: E731
    files = [tmp_path / "a.pdf"]
    assert instance.take(8124, files=files, file=lock, ask=ask, hand=hand, later=never) is None
    assert handed == [files]


def test_a_first_start_with_files_asks_nobody_and_takes_the_lock(tmp_path: Path) -> None:
    lock = InstanceFile(tmp_path / "data" / "app.lock")
    held = instance.take(8123, files=[tmp_path / "a.pdf"], tell=never, file=lock, ask=never)
    assert held is not None
    assert lock.read() == held


# ---- the app: a file handed over at its start ---------------------------------------------------


def log_text(folders: Path) -> str:  # noqa: F811 (the fixture's name)
    return (folders / "logs" / "app.log").read_text(encoding="utf-8")


def test_the_app_opens_a_handed_file_and_its_window_starts_on_the_files_page(
    folders: Path,  # noqa: F811
) -> None:
    window.open_log(folders / "logs" / "app.log")
    path = a_pdf(folders / "files", "a private name.pdf")
    seen: dict[str, Any] = {}

    def while_open(win: FakeWindow) -> None:
        seen["url"] = win.url

    assert window.run_window(FakeWebview(while_open), files=[path]) == 0
    start, _, page = seen["url"].partition("&next=")
    assert "/start?token=" in start
    assert PAGE.match(page), page
    assert "a private name" not in log_text(folders)  # never a file name in the log


def test_the_self_test_reports_the_opened_files_page(folders: Path) -> None:  # noqa: F811
    report = folders / "report.json"
    path = a_pdf(folders / "files")

    def while_open(win: FakeWindow) -> None:
        host = win.url.split("/")[2]
        win.pages = [
            {"title": "sci2audio", "lang": "en", "rail": True, "host": host, "path": "/start"},
            {
                "title": "paper · sci2audio",
                "lang": "en",
                "rail": True,
                "host": host,
                "path": win.url.partition("&next=")[2],
            },
        ]
        win.events.loaded.fire()
        win.events.loaded.fire()

    assert window.run_window(FakeWebview(while_open), selftest=report, files=[path]) == 0
    found = json.loads(report.read_text(encoding="utf-8"))
    assert PAGE.match(found["page"]["path"])


def test_a_file_the_app_cannot_open_is_said_and_the_window_shows_the_library(
    folders: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window.open_log(folders / "logs" / "app.log")
    said: list[tuple[str, str]] = []
    monkeypatch.setattr(window, "show_message", lambda title, text: said.append((title, text)))
    seen: dict[str, Any] = {}
    gone = folders / "files" / "a private name.pdf"
    assert window.run_window(FakeWebview(lambda win: seen.update(url=win.url)), files=[gone]) == 0
    assert "&next=" not in seen["url"]
    ((title, text),) = said
    assert title == "sci2audio could not open a file"
    assert "a private name.pdf" in text
    assert "sci2audio could not keep a copy of the file." in text
    log = log_text(folders)
    assert "a file could not be opened (store-failed)" in log
    assert "a private name" not in log


def test_a_second_start_of_the_app_hands_its_file_over_and_ends_with_0(
    folders: Path,  # noqa: F811
) -> None:
    window.open_log(folders / "logs" / "app.log")
    file = InstanceFile(lock_module.default_instance_file())
    shown: list[str] = []
    webview = FakeWebview()
    path = a_pdf(folders / "files")
    with running(folders / "first") as server:
        server.state.open_page = shown.append
        file.write(Instance(server.state.config.port, os.getpid(), TOKEN))
        assert window.run_window(webview, files=[path]) == 0
    assert len(shown) == 1
    assert PAGE.match(shown[0])
    assert webview.windows == []
    assert "sci2audio is already running: it was handed the files" in log_text(folders)


class PagedWindow(ShownWindow):
    def load_url(self, url: str) -> None:
        self.calls.append(f"load_url {url}")


def test_the_running_window_shows_the_handed_files_page(folders: Path) -> None:  # noqa: F811
    window.open_log(folders / "logs" / "app.log")
    sock = bind()
    config = make_config(folders, port=sock.getsockname()[1], launched_as="window")
    try:
        app_window = window.AppWindow(FakeWebview(), launch.Background(sock, config), config)
        win = PagedWindow("sci2audio", config.start_url)
        app_window.window = win
        app_window.open_page("/documents/0123456789abcdef")
        app_window.window_ready()  # done on the window's own thread (#1749)
        assert until(lambda: "show" in win.calls)
    finally:
        sock.close()
    # through the start link: the window may not yet have traded it for its cookie
    assert win.calls[0] == f"load_url {config.start_url_to('/documents/0123456789abcdef')}"
    text = log_text(folders)
    assert "another start handed over a file: the window shows its page" in text
    assert "0123456789abcdef" not in text


def test_the_app_takes_the_files_it_is_started_with(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def start(selftest: Path | None, files: list[Path]) -> int:
        seen.update(selftest=selftest, files=files)
        return 0

    monkeypatch.setattr(window, "open_log", lambda path: None)
    monkeypatch.setattr(window, "_start", start)
    assert window.main(["--", "/a/b.pdf", "-c.md"]) == 0
    assert seen == {"selftest": None, "files": [Path("/a/b.pdf"), Path("-c.md")]}
    assert window.main(["--selftest", "r.json", "x.txt"]) == 0
    assert seen == {"selftest": Path("r.json"), "files": [Path("x.txt")]}


# ---- a second start while the window starts or is busy (#1749) ---------------------------------


class BusyWindow(PagedWindow):
    """pywebview's window on Windows while WebView2 starts: each call waits for the GUI
    thread (`Invoke`), which is busy until `free` is set."""

    def __init__(self, *args: Any, **options: Any) -> None:
        super().__init__(*args, **options)
        self.free = threading.Event()

    def _wait(self) -> None:
        assert self.free.wait(60), "the GUI thread stayed busy"

    def load_url(self, url: str) -> None:
        self._wait()
        super().load_url(url)

    def restore(self) -> None:
        self._wait()
        super().restore()

    def show(self) -> None:
        self._wait()
        super().show()


class BusyWebview(FakeWebview):
    def create_window(self, title: str, url: str, **options: Any) -> FakeWindow:
        self.windows.append(BusyWindow(title, url, **options))
        return self.windows[-1]


def until(found: Callable[[], bool], timeout: float = 10) -> bool:
    deadline = time.monotonic() + timeout
    while not found():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.01)
    return True


@pytest.mark.parametrize("handed", [False, True], ids=["without-a-file", "with-a-file"])
def test_a_second_start_gets_its_answer_while_the_window_is_busy_and_is_shown_once_ready(
    folders: Path,  # noqa: F811
    handed: bool,
) -> None:
    """The server's request thread never waits on the window's GUI thread: a second start
    while WebView2 still starts gets its answer at once, and the window shows the handed
    page, or comes forward, once it is ready; so does one while the GUI thread is busy."""
    window.open_log(folders / "logs" / "app.log")
    file = InstanceFile(lock_module.default_instance_file())
    files = [a_pdf(folders / "files")] if handed else []
    seen: dict[str, Any] = {}

    def second_start() -> float:
        began = time.monotonic()
        assert instance.take(8123, files=files, file=file, tell=never) is None
        return time.monotonic() - began

    def while_open(win: FakeWindow) -> None:
        assert isinstance(win, BusyWindow)
        seen["starting"] = second_start()  # nothing loaded yet: WebView2 is starting
        seen["while starting"] = list(win.calls)
        win.events.loaded.fire()  # the first page loaded; the GUI thread is busy again
        seen["busy"] = second_start()
        win.free.set()
        seen["shown"] = until(lambda: win.calls.count("show") == 2)
        seen["calls"] = list(win.calls)

    assert window.run_window(BusyWebview(while_open)) == 0
    assert seen["starting"] < instance.ANSWER_WAIT
    assert seen["busy"] < instance.ANSWER_WAIT
    assert seen["while starting"] == []
    assert seen["shown"]
    loads = [call.removeprefix("load_url ") for call in seen["calls"] if "load_url" in call]
    if handed:
        # through the start link: the window may not yet have traded it for its cookie
        assert len(loads) == 2
        for url in loads:
            start, _, page = url.partition("&next=")
            assert start.startswith("http://127.0.0.1:")
            assert "/start?token=" in start
            assert PAGE.match(page)
    else:
        assert loads == []
    text = log_text(folders)
    assert text.count("another start asked: the window was brought forward") == 2
    opened = text.count("another start handed over a file: the window shows its page")
    assert opened == (2 if handed else 0)


# ---- the app without a window ------------------------------------------------------------------


def page_text(address: str) -> str:
    """The start page the browser was sent to, as text."""
    return Path(urllib.request.url2pathname(urllib.parse.urlparse(address).path)).read_text(
        encoding="utf-8"
    )


@pytest.fixture
def served(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """`launch.serve` with uvicorn's server replaced: it starts, then runs `while_running`
    with the server's state, and the start pages the browser was sent to are kept."""
    seen: dict[str, Any] = {"pages": [], "while_running": lambda state: None}

    async def startup(self: Any, sockets: Any = None) -> None:
        self.started = True

    def run(self: Any, sockets: Any) -> None:
        asyncio.run(self.startup(sockets))
        seen["while_running"](self.config.app.state.sci2audio)

    monkeypatch.setattr(launch, "SHUTDOWN_WAIT", 0.5)
    monkeypatch.setattr(launch.webbrowser, "open", lambda a: seen["pages"].append(page_text(a)))
    monkeypatch.setattr(launch.uvicorn.Server, "startup", startup)
    monkeypatch.setattr(launch.uvicorn.Server, "run", run)
    monkeypatch.setattr(startpage, "default_folder", lambda: tmp_path / "run")
    return seen


def serve(tmp_path: Path, **options: Any) -> None:
    sock = bind()
    try:
        config = make_config(tmp_path, port=sock.getsockname()[1], instance=TOKEN)
        launch.serve(sock, config, say=lambda text: None, **options)
    finally:
        sock.close()


def test_the_app_without_a_window_opens_the_browser_on_the_handed_files_page(
    tmp_path: Path, served: dict[str, Any]
) -> None:
    serve(tmp_path, files=[a_pdf(tmp_path / "files")])
    (page,) = served["pages"]
    found = re.search(r'url=[^"]*&amp;next=(/documents/[0-9a-f]+)"', page)
    assert found is not None
    assert PAGE.match(found.group(1))


def test_the_running_server_opens_the_handed_files_page_in_the_browser(
    tmp_path: Path, served: dict[str, Any]
) -> None:
    served["while_running"] = lambda state: state.open_page("/documents/0123456789abcdef")
    serve(tmp_path, open_browser=False)
    (page,) = served["pages"]
    assert "&amp;next=/documents/0123456789abcdef" in page


def test_a_file_the_server_cannot_open_is_said_in_the_terminal(
    tmp_path: Path, served: dict[str, Any]
) -> None:
    said: list[str] = []
    sock = bind()
    try:
        config = make_config(tmp_path, port=sock.getsockname()[1], instance=TOKEN)
        launch.serve(sock, config, say=said.append, files=[tmp_path / "gone.pdf"])
    finally:
        sock.close()
    assert any("could not open" in line and "gone.pdf" in line for line in said)
    (page,) = served["pages"]
    assert "next=" not in page


def test_a_second_start_without_a_window_hands_its_files_over_too(
    folders: Path,  # noqa: F811
    ui: dict[str, Any],  # noqa: F811
) -> None:
    window.open_log(folders / "logs" / "app.log")
    shown: list[str] = []
    path = a_pdf(folders / "files")
    with running(folders / "first") as server:
        server.state.open_page = shown.append
        ui["file"].write(Instance(server.state.config.port, os.getpid(), TOKEN))
        assert window.run_browser(files=[path]) == 0
    assert len(shown) == 1
    assert ui["served"] == []
    assert "sci2audio is already running: it was handed the files" in log_text(folders)


# ---- why a second start got no answer (#640, seen on the Windows installers' smoke test) ---------


def test_a_second_start_logs_why_the_app_the_lock_names_did_not_answer(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In the app's start-up log (a child of its logger), never with the token."""
    monkeypatch.setattr(launch, "SHUTDOWN_WAIT", 0.5)
    caplog.set_level(logging.INFO, logger="sci2audio.app")
    assert not instance.ask(Instance(closed_port(), os.getpid(), TOKEN), show=True)
    with running(tmp_path, token="w" * 43) as server:
        assert not instance.ask(Instance(server.state.config.port, os.getpid(), TOKEN), show=True)
    reasons = [r.getMessage() for r in caplog.records if r.name == "sci2audio.app.second-start"]
    assert len(reasons) == 2
    # Windows tries a refused connection again, so there the answer wait runs out first
    refused = ("ConnectionRefusedError", "TimeoutError")
    assert reasons[0].startswith(
        tuple(f"the app the lock names did not answer: {r}" for r in refused)
    )
    assert reasons[1] == "the app the lock names did not answer: it answered 401"
    assert all(TOKEN not in reason for reason in reasons)
