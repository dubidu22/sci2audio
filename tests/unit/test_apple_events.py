"""Open files with sci2audio from the Finder (#1728): macOS hands an opened file to the app as
an "open documents" Apple Event, at its start and while it runs, never on the command line.
The handler reads the event's files (here with the event faked) and hands them to the app."""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from test_open_with import a_pdf
from test_web_instance import TOKEN, ShownWindow, running
from test_web_window import FakeWebview, FakeWindow, folders  # noqa: F401 (a fixture)

from sci2audio.app import instance as lock_module
from sci2audio.app.instance import Instance, InstanceFile
from sci2audio.web import apple_events, instance, window

# ---- the files an event names -----------------------------------------------------------------


class FakeURL:
    def __init__(self, path: str) -> None:
        self._path = path

    def path(self) -> str:
        return self._path


class FakeDescriptor:
    """An NSAppleEventDescriptor: a list of descriptors (`items`), or one that is a file
    (`path`) or no file at all (neither)."""

    def __init__(self, items: list[FakeDescriptor] | None = None, path: str | None = None) -> None:
        self.items = items
        self.path = path

    def numberOfItems(self) -> int:
        return 0 if self.items is None else len(self.items)

    def descriptorAtIndex_(self, index: int) -> FakeDescriptor:
        assert self.items is not None
        assert index >= 1, "Apple Event lists count from 1"
        return self.items[index - 1]

    def fileURLValue(self) -> FakeURL | None:
        return None if self.path is None else FakeURL(self.path)


class FakeEvent:
    def __init__(self, direct: FakeDescriptor | None) -> None:
        self.direct = direct

    def paramDescriptorForKeyword_(self, keyword: int) -> FakeDescriptor | None:
        assert keyword == apple_events.DIRECT_OBJECT
        return self.direct


def files(*paths: str) -> FakeEvent:
    return FakeEvent(FakeDescriptor([FakeDescriptor(path=path) for path in paths]))


def test_the_event_codes_are_cocoas_four_letter_codes() -> None:
    assert apple_events.CORE_EVENTS == 0x61657674  # 'aevt', kCoreEventClass
    assert apple_events.OPEN_DOCUMENTS == 0x6F646F63  # 'odoc', kAEOpenDocuments
    assert apple_events.DIRECT_OBJECT == 0x2D2D2D2D  # '----', keyDirectObject


def test_the_files_an_open_documents_event_names_are_its_paths_in_order() -> None:
    event = files("/Users/a/paper.pdf", "/Users/a/Notes/book one.epub")
    assert apple_events.paths_of(event) == [
        Path("/Users/a/paper.pdf"),
        Path("/Users/a/Notes/book one.epub"),
    ]


def test_one_file_not_in_a_list_is_read_too() -> None:
    event = FakeEvent(FakeDescriptor(path="/Users/a/paper.pdf"))
    assert apple_events.paths_of(event) == [Path("/Users/a/paper.pdf")]


def test_what_is_no_file_is_left_out() -> None:
    event = FakeEvent(FakeDescriptor([FakeDescriptor(), FakeDescriptor(path="/Users/a/notes.md")]))
    assert apple_events.paths_of(event) == [Path("/Users/a/notes.md")]
    assert apple_events.paths_of(FakeEvent(None)) == []
    assert apple_events.paths_of(FakeEvent(FakeDescriptor([]))) == []


# ---- the handler, installed once the app will finish launching ----------------------------------


class FakeObject:
    """NSObject as far as the handler's class uses it."""

    @classmethod
    def alloc(cls) -> Any:
        return cls()

    def init(self) -> Any:
        return self


class FakeEventManager:
    def __init__(self) -> None:
        self.handlers: dict[tuple[int, int], tuple[Any, str]] = {}

    def setEventHandler_andSelector_forEventClass_andEventID_(
        self, handler: Any, selector: str, event_class: int, event_id: int
    ) -> None:
        self.handlers[(event_class, event_id)] = (handler, selector)

    def send(self, event: Any) -> None:
        """What Cocoa does with an open documents event: call the handler's selector."""
        handler, selector = self.handlers[(apple_events.CORE_EVENTS, apple_events.OPEN_DOCUMENTS)]
        getattr(handler, selector.replace(":", "_"))(event, None)


class FakeCenter:
    def __init__(self) -> None:
        self.observers: list[tuple[str, Callable[[Any], None]]] = []

    def addObserverForName_object_queue_usingBlock_(
        self, name: str, sender: Any, queue: Any, block: Callable[[Any], None]
    ) -> object:
        self.observers.append((name, block))
        return object()

    def post(self, name: str) -> None:
        for observed, block in self.observers:
            if observed == name:
                block(None)


class FakeAppKit:
    """The part of AppKit (with Foundation's classes, as PyObjC's AppKit has them) the
    handler uses."""

    NSApplicationWillFinishLaunchingNotification = "NSApplicationWillFinishLaunchingNotification"
    NSApplicationWillTerminateNotification = "NSApplicationWillTerminateNotification"
    NSObject = FakeObject

    def __init__(self) -> None:
        self.center = FakeCenter()
        self.manager = FakeEventManager()
        center, manager = self.center, self.manager
        self.NSNotificationCenter = type(
            "NSNotificationCenter", (), {"defaultCenter": staticmethod(lambda: center)}
        )
        self.NSAppleEventManager = type(
            "NSAppleEventManager", (), {"sharedAppleEventManager": staticmethod(lambda: manager)}
        )

    def finish_launching(self) -> None:
        """What NSApplication's `run` does first: put its own handlers in place, then tell
        its observers that it will finish launching; the event that started it comes next."""
        self.manager.handlers[(apple_events.CORE_EVENTS, apple_events.OPEN_DOCUMENTS)] = (
            object(),
            "NSApplication's own",
        )
        self.center.post(self.NSApplicationWillFinishLaunchingNotification)


def test_the_handler_is_installed_when_the_app_will_finish_launching() -> None:
    """NSApplication puts its own handler in place as its run loop starts and replaces one
    installed before: the app's goes in after that, before the first event is delivered."""
    appkit = FakeAppKit()
    received: list[list[Path]] = []
    handler = apple_events.install(received.append, appkit)
    assert handler is not None
    assert appkit.manager.handlers == {}  # nothing yet: NSApplication would replace it
    appkit.finish_launching()
    installed, selector = appkit.manager.handlers[
        (apple_events.CORE_EVENTS, apple_events.OPEN_DOCUMENTS)
    ]
    assert installed is handler
    assert selector == "handleOpenDocuments:withReplyEvent:"
    appkit.manager.send(files("/Users/a/paper.pdf"))
    assert received == [[Path("/Users/a/paper.pdf")]]


def test_an_event_that_names_no_file_hands_nothing_over() -> None:
    appkit = FakeAppKit()
    received: list[list[Path]] = []
    apple_events.install(received.append, appkit)
    appkit.finish_launching()
    appkit.manager.send(FakeEvent(None))
    assert received == []


def test_a_failure_in_the_app_never_reaches_cocoa(caplog: pytest.LogCaptureFixture) -> None:
    """A Python error raised into Cocoa's event dispatch would end the app."""
    appkit = FakeAppKit()

    def fails(paths: list[Path]) -> None:
        raise RuntimeError("a private name.pdf")

    apple_events.install(fails, appkit)
    appkit.finish_launching()
    with caplog.at_level(logging.WARNING, logger="sci2audio.app"):
        appkit.manager.send(files("/Users/a/a private name.pdf"))
    assert "the files an Apple Event handed over could not be opened (RuntimeError)" in caplog.text
    assert "private" not in caplog.text  # never a file name in the log


# ---- the app opens what an Apple Event handed over, as `sci2audio-app FILE` does ---------------


PAGE = re.compile(r"^/documents/[0-9a-f]{16}$")


class LoadingWindow(ShownWindow):
    """pywebview's window with what going to a page uses."""

    def load_url(self, url: str) -> None:
        self.calls.append(f"load_url {url}")


class LoadingWebview(FakeWebview):
    def create_window(self, title: str, url: str, **options: Any) -> FakeWindow:
        self.windows.append(LoadingWindow(title, url, **options))
        return self.windows[-1]


def until(found: Callable[[], object], timeout: float = 10) -> bool:
    deadline = time.monotonic() + timeout
    while not found():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.01)
    return True


def loads(win: Any) -> list[str]:
    return [call.removeprefix("load_url ") for call in win.calls if call.startswith("load_url ")]


@pytest.fixture
def appkit(folders: Path, monkeypatch: pytest.MonkeyPatch) -> FakeAppKit:  # noqa: F811
    appkit = FakeAppKit()
    monkeypatch.setattr(window, "load_appkit", lambda: appkit)
    window.open_log(folders / "logs" / "app.log")
    return appkit


def log_text(folders: Path) -> str:  # noqa: F811 (the fixture's name)
    return (folders / "logs" / "app.log").read_text(encoding="utf-8")


def test_a_file_handed_over_at_the_start_opens_and_the_window_goes_to_its_page(
    folders: Path,  # noqa: F811
    appkit: FakeAppKit,
) -> None:
    """The event that started the app comes once its window exists, before the window has
    traded the start link for its cookie: the window goes to the file's page through the
    start link, as a first start with the file does."""
    path = a_pdf(folders / "files", "a private name.pdf")
    seen: dict[str, Any] = {}

    def while_open(win: Any) -> None:
        appkit.finish_launching()
        appkit.manager.send(files(str(path)))
        assert until(lambda: loads(win) and "show" in win.calls)
        seen["start"], seen["calls"] = win.url, list(win.calls)

    assert window.run_window(LoadingWebview(while_open)) == 0
    assert "&next=" not in seen["start"]  # the window started on the library
    (url,) = [c.removeprefix("load_url ") for c in seen["calls"] if c.startswith("load_url")]
    start, _, page = url.partition("&next=")
    assert start == seen["start"]
    assert PAGE.match(page), page
    assert seen["calls"].index(f"load_url {url}") < seen["calls"].index("show")
    log = log_text(folders)
    assert "an Apple Event handed over a file: the window shows its page" in log
    assert "a private name" not in log  # never a file name in the log


def test_files_handed_over_while_the_app_runs_are_opened_in_the_order_they_came(
    folders: Path,  # noqa: F811
    appkit: FakeAppKit,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Finder sends one event per kind of file; each is opened after the one before, off
    the main thread, where Cocoa called the handler and must not wait."""
    opened: list[list[Path]] = []
    first_done = threading.Event()

    def open_files(state: Any, paths: list[Path]) -> instance.Opened:
        if not opened:
            first_done.wait(5)  # the first is slow: the second must still come after it
        opened.append(list(paths))
        return instance.Opened([f"{len(opened):016x}"], [])

    monkeypatch.setattr(window, "open_files", open_files)
    seen: dict[str, Any] = {}

    def while_open(win: Any) -> None:
        appkit.finish_launching()
        appkit.manager.send(files("/Users/a/paper.pdf"))
        appkit.manager.send(files("/Users/a/notes.md", "/Users/a/more.txt"))
        assert opened == []  # neither was opened on the main thread
        first_done.set()
        assert until(lambda: len(loads(win)) == 2)
        seen["loads"] = loads(win)

    assert window.run_window(LoadingWebview(while_open)) == 0
    assert opened == [
        [Path("/Users/a/paper.pdf")],
        [Path("/Users/a/notes.md"), Path("/Users/a/more.txt")],
    ]
    pages = [url.partition("&next=")[2] for url in seen["loads"]]
    assert pages == [f"/documents/{1:016x}", f"/documents/{2:016x}"]


def test_a_handed_file_that_cannot_be_opened_is_said_and_the_window_comes_forward(
    folders: Path,  # noqa: F811
    appkit: FakeAppKit,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    said: list[tuple[str, str]] = []
    monkeypatch.setattr(window, "show_message", lambda title, text: said.append((title, text)))
    gone = folders / "files" / "a private name.pdf"
    seen: dict[str, Any] = {}

    def while_open(win: Any) -> None:
        appkit.finish_launching()
        appkit.manager.send(files(str(gone)))
        assert until(lambda: "show" in win.calls)
        seen["calls"] = list(win.calls)

    assert window.run_window(LoadingWebview(while_open)) == 0
    assert loads_of(seen["calls"]) == []  # the window stays where it was
    ((title, text),) = said
    assert title == "sci2audio could not open a file"
    assert "a private name.pdf" in text
    log = log_text(folders)
    assert "a file could not be opened (store-failed)" in log
    assert "a private name" not in log


def loads_of(calls: list[str]) -> list[str]:
    return [call for call in calls if call.startswith("load_url ")]


def test_the_self_test_waits_for_the_handed_files_page(
    folders: Path,  # noqa: F811
    appkit: FakeAppKit,
) -> None:
    """The installers' smoke test opens the corpus PDF with `open -a sci2audio.app FILE
    --args --selftest REPORT`: the library loads first, the file's page after it, and the
    report must name the file's page."""
    report = folders / "report.json"
    path = a_pdf(folders / "files")

    def while_open(win: Any) -> None:
        host = win.url.split("/")[2]
        appkit.finish_launching()
        appkit.manager.send(files(str(path)))
        win.pages = [{"title": "sci2audio", "lang": "en", "rail": True, "host": host, "path": "/"}]
        win.events.loaded.fire()  # the library, before the file's page
        assert not report.exists()
        assert until(lambda: loads(win))
        page = loads(win)[0].partition("&next=")[2]
        win.pages = [
            {"title": "p · sci2audio", "lang": "en", "rail": True, "host": host, "path": page}
        ]
        win.events.loaded.fire()

    assert window.run_window(LoadingWebview(while_open), selftest=report) == 0
    found = json.loads(report.read_text(encoding="utf-8"))
    assert PAGE.match(found["page"]["path"])


def test_the_self_test_reports_the_library_when_the_handed_file_could_not_be_opened(
    folders: Path,  # noqa: F811
    appkit: FakeAppKit,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Never a message in the self test (nobody is there to close it), and never a wait
    for a page that will not come."""
    monkeypatch.setattr(window, "show_message", lambda title, text: pytest.fail(text))
    report = folders / "report.json"

    def while_open(win: Any) -> None:
        host = win.url.split("/")[2]
        library = {"title": "sci2audio", "lang": "en", "rail": True, "host": host, "path": "/"}
        appkit.finish_launching()
        win.pages = [library, library]
        win.events.loaded.fire()  # the library loads before the file is found missing
        appkit.manager.send(files(str(folders / "gone.pdf")))
        assert until(report.exists)

    assert window.run_window(LoadingWebview(while_open), selftest=report) == 0
    found = json.loads(report.read_text(encoding="utf-8"))
    assert found["page"]["path"] == "/"


def test_the_running_app_without_cocoa_installs_no_handler(folders: Path) -> None:  # noqa: F811
    """Windows, Linux, or a Mac without pywebview's engine: no AppKit, nothing to install."""
    assert window.watch_opened(lambda paths: None) is None


def test_a_handler_that_cannot_be_installed_leaves_the_app_running(
    folders: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class NoEvents(FakeAppKit):
        NSObject = None  # type: ignore[assignment]

    monkeypatch.setattr(window, "load_appkit", NoEvents)
    window.open_log(folders / "logs" / "app.log")
    assert window.run_window(LoadingWebview()) == 0
    assert "files handed over by the Finder cannot be received" in log_text(folders)


# ---- another sci2audio holds the lock: the files are collected and handed over (#1746) ----------


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class FakeDate:
    def __init__(self, at: float) -> None:
        self.at = at


class FakeApplication:
    """NSApplication as a start that opens no window drives it: launching, then fetching
    events until a date. An Apple Event is dispatched to its handler while the next event is
    fetched, as Cocoa does; other events come back to be sent on."""

    def __init__(self, appkit: LaunchingAppKit) -> None:
        self.appkit = appkit
        self.calls: list[str] = []
        self.queue: list[tuple[float, Any]] = []  # (when it comes, an Apple Event or other)

    def setActivationPolicy_(self, policy: int) -> bool:
        self.calls.append(f"policy {policy}")
        return True

    def finishLaunching(self) -> None:
        self.calls.append("finishLaunching")
        self.appkit.finish_launching()
        self.appkit.launched()

    def nextEventMatchingMask_untilDate_inMode_dequeue_(
        self, mask: int, until: FakeDate, mode: str, dequeue: bool
    ) -> Any:
        assert (mask, mode, dequeue) == (self.appkit.NSEventMaskAny, "kCFRunLoopDefaultMode", True)
        clock = self.appkit.clock
        if self.queue and self.queue[0][0] <= until.at:
            at, event = self.queue.pop(0)
            clock.now = max(clock.now, at)
            if isinstance(event, FakeEvent):
                self.appkit.manager.send(event)
                return None
            return event
        clock.now = until.at  # nothing came: the wait ran to its end
        return None

    def sendEvent_(self, event: Any) -> None:
        self.calls.append(f"sendEvent {event}")


class LaunchingAppKit(FakeAppKit):
    NSApplicationActivationPolicyProhibited = 2
    NSEventMaskAny = 0xFFFFFFFFFFFFFFFF
    NSDefaultRunLoopMode = "kCFRunLoopDefaultMode"

    def __init__(self, launched: Callable[[], None] = lambda: None) -> None:
        super().__init__()
        self.clock = Clock()
        self.app = FakeApplication(self)
        self.launched = launched
        app, clock = self.app, self.clock
        self.NSApplication = type(
            "NSApplication", (), {"sharedApplication": staticmethod(lambda: app)}
        )
        self.NSDate = type(
            "NSDate",
            (),
            {"dateWithTimeIntervalSinceNow_": staticmethod(lambda s: FakeDate(clock.now + s))},
        )

    def comes(self, after: float, event: Any) -> None:
        self.app.queue.append((self.clock.now + after, event))


def test_the_files_of_the_events_that_come_within_two_seconds_are_collected() -> None:
    appkit = LaunchingAppKit()
    start = appkit.clock.now
    appkit.comes(0.1, files("/Users/a/paper.pdf"))
    appkit.comes(0.2, "a mouse event")
    appkit.comes(1.5, files("/Users/a/notes.md", "/Users/a/more.txt"))
    appkit.comes(2.5, files("/Users/a/too late.pdf"))
    found = apple_events.collect(appkit, clock=appkit.clock)
    assert found == [
        Path("/Users/a/paper.pdf"),
        Path("/Users/a/notes.md"),
        Path("/Users/a/more.txt"),
    ]
    assert appkit.clock.now == start + apple_events.COLLECT_SECONDS == start + 2
    # no Dock icon and no menu bar for a start that opens nothing: it was never in front
    assert appkit.app.calls == ["policy 2", "finishLaunching", "sendEvent a mouse event"]


def test_a_start_that_was_handed_no_file_collects_nothing_for_two_seconds() -> None:
    appkit = LaunchingAppKit()
    start = appkit.clock.now
    assert apple_events.collect(appkit, clock=appkit.clock) == []
    assert appkit.clock.now == start + 2


def launching(monkeypatch: pytest.MonkeyPatch, appkit: LaunchingAppKit) -> LaunchingAppKit:
    """The app's AppKit is `appkit`, whose clock the collecting goes by."""
    collect = apple_events.collect
    monkeypatch.setattr(window, "load_appkit", lambda: appkit)
    monkeypatch.setattr(apple_events, "collect", lambda kit: collect(kit, clock=appkit.clock))
    return appkit


def holding_the_lock(server: Any) -> None:
    """The running sci2audio (`sci2audio ui`, or another app) writes the lock."""
    file = InstanceFile(lock_module.default_instance_file())
    file.write(Instance(server.state.config.port, os.getpid(), TOKEN))


def test_a_file_the_finder_hands_while_another_sci2audio_runs_is_handed_to_it(
    folders: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`sci2audio ui` holds the lock; Open With starts the app, which finds the lock held:
    it opens no window, collects the Finder's file and hands it to the running one."""
    appkit = launching(monkeypatch, LaunchingAppKit())
    window.open_log(folders / "logs" / "app.log")
    path = a_pdf(folders / "files", "a private name.pdf")
    appkit.comes(0.1, files(str(path)))
    shown: list[str] = []
    webview = FakeWebview()
    with running(folders / "first") as server:
        server.state.show = lambda: shown.append("shown")
        server.state.open_page = shown.append
        holding_the_lock(server)
        assert window.run_window(webview) == 0
        documents = server.state.store.all()
    assert [document.name for document in documents] == ["a private name.pdf"]
    assert shown == ["shown", f"/documents/{documents[0].id}"]
    assert webview.windows == []
    log = log_text(folders)
    assert "sci2audio is already running: it was handed the files" in log
    assert "running in a window" not in log
    assert "a private name" not in log


def test_a_start_the_finder_handed_no_file_only_asks_the_running_one_to_show_itself(
    folders: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    appkit = launching(monkeypatch, LaunchingAppKit())
    window.open_log(folders / "logs" / "app.log")
    shown: list[str] = []
    with running(folders / "first") as server:
        server.state.show = lambda: shown.append("shown")
        server.state.open_page = shown.append
        holding_the_lock(server)
        assert window.run_window(FakeWebview()) == 0
    assert shown == ["shown"]
    assert "finishLaunching" in appkit.app.calls
    assert "sci2audio is already running: it was asked to show itself" in log_text(folders)


def test_a_handed_file_the_running_one_did_not_take_is_said_in_an_alert(
    folders: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The running sci2audio answered who it is, then stopped before the file came."""
    said: list[tuple[str, str]] = []
    monkeypatch.setattr(window, "show_message", lambda title, text: said.append((title, text)))
    window.open_log(folders / "logs" / "app.log")
    with running(folders / "first") as server:
        server.state.show = lambda: None
        holding_the_lock(server)
        appkit = launching(monkeypatch, LaunchingAppKit(launched=server.stop))
        appkit.comes(0.1, files(str(folders / "a private name.pdf")))
        assert window.run_window(FakeWebview()) == 0
    ((title, text),) = said
    assert title == "sci2audio could not open a file"
    assert "sci2audio is running, but it did not take the file" in text
    assert "a private name.pdf" in text
    log = log_text(folders)
    assert "a file could not be opened (not-answered)" in log
    assert "a private name" not in log


def test_files_the_finder_hands_that_cannot_be_received_are_logged_and_the_start_ends(
    folders: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An engine without these classes: the running one was still asked to show itself."""

    class NoLaunch(LaunchingAppKit):
        NSApplicationActivationPolicyProhibited = None  # type: ignore[assignment]

        def __init__(self) -> None:
            super().__init__()
            del self.NSApplication

    monkeypatch.setattr(window, "load_appkit", NoLaunch)
    window.open_log(folders / "logs" / "app.log")
    shown: list[str] = []
    with running(folders / "first") as server:
        server.state.show = lambda: shown.append("shown")
        holding_the_lock(server)
        assert window.run_window(FakeWebview()) == 0
    assert shown == ["shown"]
    log = log_text(folders)
    assert "files handed over by the Finder cannot be received" in log
    assert "sci2audio is already running: it was asked to show itself" in log
