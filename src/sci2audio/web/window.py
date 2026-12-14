"""The app: sci2audio in a window of its own (#215, D-45, D-47, D-797).

`sci2audio-app` starts the same local server as `sci2audio ui` (127.0.0.1, a port the
system picks, a fresh start-up token) and shows the interface in a pywebview window:
WKWebView on macOS, WebView2 on Windows. The server runs in a thread of its own, because
the window must have the main thread (macOS requires it). Closing the window stops the
server as Ctrl-C does; while an audiobook is being made it asks first, with pywebview's own
close question (shown by the engine on its GUI thread), in the interface's language.

Where there is no window engine (Linux, pywebview not installed, or WebView2 missing on
Windows) the app opens the interface in the default browser instead, launched as
"browser": the rail gets a Quit item and the server stops by itself when idle (`Watch`).

The window gives the server its save dialog (`NativeSaveDialog`, #1049): the Captures page's
Save as… asks the server, which opens the system's dialog through this window. The page
gets no bridge to Python (no `js_api`) and no dialog of its own.

The app keeps a short start-up log (`config.app_log_file()`): when it started and stopped,
its version, how it shows the interface and why it could not start. Nothing else is
written to it: no requests, no start-up token, no file names (the privacy page says so).
When the app cannot start at all it says so in a native message naming that log (Windows
and macOS; on Linux, where there is no dependable way without a GUI toolkit, the log only).

Only one sci2audio with the interface runs at a time (#641): a second start finds the
running one through its lock (`instance.py`), asks it to show itself and ends with 0. The
running app then brings its window forward (`AppWindow.show`): its server answers at once,
and the window comes forward on a thread of its own once it can take calls (#1749).

`sci2audio-app FILE...` opens files, as "Open with sci2audio" in the file manager starts it
(#640; the Windows installer and the AppImage register it for that, never as the default):
each is opened as a file opened in the interface is, and the window starts on the last
one's document page. A second start hands its files to the running app instead, which
shows that page (`AppWindow.open_page`). A file that cannot be opened is said in a native
message by the start the person made (the log gets its error kind, never its name).

On macOS the Finder hands the app a file as an Apple Event instead, at its start and while
it runs (#1728, `apple_events.py`): the window opens it as above and goes to its page
(`AppWindow.handed`). A start that finds another sci2audio holding the lock (`sci2audio ui`)
opens no window: it collects the Finder's files and hands them over as a second start with
files does (#1746, `finder_files`).

`--selftest REPORT` is for the installers' smoke tests (#13): the app starts as usual,
checks the page the window loaded, writes what it found to REPORT as JSON and quits; with
no window to open it writes that and fails. Without a window the smoke tests drive the
browser path themselves (a stand-in browser receives the start link).
"""

from __future__ import annotations

import argparse
import contextlib
import json
import locale
import logging
import logging.handlers
import multiprocessing
import os
import subprocess
import sys
import threading
from collections.abc import Callable, MutableMapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePath
from typing import Any

import platformdirs

from sci2audio import __version__
from sci2audio.app import own_warnings_only
from sci2audio.web import apple_events
from sci2audio.web.config import ServerConfig, app_log_file, server_config
from sci2audio.web.i18n import DEFAULT_LANGUAGE, LANGUAGES, Strings, strings
from sci2audio.web.instance import Problem, full_paths, open_files, release, take
from sci2audio.web.launch import Background, bind, run_alone
from sci2audio.web.view_menu import (
    PAGE_STATE,
    SETTINGS,
    StripViewMenu,
    ViewMenu,
    engine_titles,
    view_script,
)

WINDOW_SYSTEMS = frozenset({"darwin", "win32"})  # where pywebview has a bundled engine
TITLE = "sci2audio"
SIZE = (1280, 860)
MIN_SIZE = (480, 560)
LOG_BYTES = 1_000_000
CLOSE_WAIT = 2.0  # seconds the app waits, its window closed, for what the menu asked of a page

# WebView2 reads extra engine switches from this variable (Microsoft's documented way); the
# app adds one that switches off SmartScreen, which would otherwise send addresses the
# window opens to Microsoft for a reputation check (#215 AC-3, offline rule).
WEBVIEW2_ARGUMENTS = "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"
NO_SMARTSCREEN = "--disable-features=msSmartScreenProtection"
# An elevated process ignores that variable (Microsoft's WebView2 flags page), so once the
# control is ready the app also switches the checks off in the control's own settings (#644).
REPUTATION_CHECKS = "IsReputationCheckingRequired"
# the installers' smoke test reads these lines in the log (#641, #640)
ALREADY_RUNNING = "sci2audio is already running: it was asked to show itself"
HANDED = "sci2audio is already running: it was handed the files"
MINIMISED = 1  # System.Windows.Forms.FormWindowState.Minimized
# SetWindowPos: on top of all windows and back, keeping place, size and focus (#1749)
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010

# What the self test reads in the window: the page's title and language, whether the rail
# is drawn and where the page is. JSON, so the window hands back one string. A plain
# expression, run with `run_js`, never `evaluate_js` (#215: it uses eval(), refused by the CSP).
SELF_CHECK = (
    "JSON.stringify({title: document.title, lang: document.documentElement.lang,"
    " rail: document.querySelector('nav.rail') !== null, host: location.host,"
    " path: location.pathname})"
)

log = logging.getLogger("sci2audio.app")


# ---- the log, the language and the engine settings --------------------------------------


def open_log(path: Path) -> None:
    """Send the app's own log lines, and nothing else, to `path` (rotating, 1 MB)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(
        path, maxBytes=LOG_BYTES, backupCount=1, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.handlers[:] = [handler]
    log.setLevel(logging.INFO)
    log.propagate = False  # never into uvicorn's or anyone else's handlers


def system_language(
    getlocale: Callable[[], tuple[str | None, str | None]] = locale.getlocale,
) -> str:
    """The language of the app's own messages before any page was shown: the system's, if
    sci2audio speaks it. Windows names locales like `German_Germany`, which
    `locale.normalize` turns into `de_DE...` (#631)."""
    with contextlib.suppress(ValueError):
        name = locale.normalize(getlocale()[0] or "").lower()
        for language in LANGUAGES:
            if name.startswith(language):
                return language
    return DEFAULT_LANGUAGE


def engine_settings(environ: MutableMapping[str, str], platform: str | None = None) -> None:
    """Switch off the web engine's own network checks before the window starts: SmartScreen
    in WebView2 (Windows). Switches already set (a test's debugging port) are kept."""
    if (platform or sys.platform) != "win32":
        return
    present = environ.get(WEBVIEW2_ARGUMENTS, "").split()
    if NO_SMARTSCREEN not in present:
        environ[WEBVIEW2_ARGUMENTS] = " ".join([*present, NO_SMARTSCREEN])


def reputation_checks_off(settings: Any) -> bool | None:
    """Switch off WebView2's reputation checks (SmartScreen) in a ready control's settings
    (`CoreWebView2.Settings`) and answer the setting as read back: False once it is off,
    None where it could not be set. The bundled WebView2 assembly always has the setting; a
    runtime too old for it raises from the setter. Never raises: the window opens all the
    same, with the environment switch alone."""
    try:
        setattr(settings, REPUTATION_CHECKS, False)
        return bool(getattr(settings, REPUTATION_CHECKS))
    except Exception as error:  # a COM or .NET error from the engine
        log.warning("WebView2's %s could not be set: %s", REPUTATION_CHECKS, _reason(error))
        return None


def _reason(error: BaseException) -> str:
    return f"{type(error).__name__}: {error}"


def webview_storage() -> Path:
    """Where the window keeps its cookies (the interface's settings cookies, as a browser
    keeps them for a year) and its cache; the start-up cookie still ends with each run."""
    return platformdirs.user_data_path("sci2audio", appauthor=False) / "window"


def load_webview(platform: str = sys.platform) -> Any | None:
    """pywebview, where it can open a window; None elsewhere (Linux, or not installed)."""
    if platform not in WINDOW_SYSTEMS:
        return None
    try:
        # the optional extra "window", loaded only here; a plain import, which the installer
        # build follows, and an ignore, as pyright may run where the extra is not installed
        import webview  # pyright: ignore[reportMissingImports]
    except ImportError:
        return None
    return webview


def load_engine(webview: Any) -> None:
    """Load the window engine's GUI library (WinForms and WebView2 through pythonnet on
    Windows, Cocoa on macOS) now, as `webview.start()` would later, on this same thread.
    Loading .NET holds Python's interpreter lock as long as it takes, and on a fresh
    Windows that kept a running server from answering a second start for 30 s (#1749):
    before the server runs, nobody waits on it. Raises what the engine raises when it
    cannot load. `initialize` is pywebview's own (`webview.guilib`), which `start()` calls
    again, then finding the library loaded."""
    initialize = getattr(webview, "initialize", None)
    if initialize is not None:
        initialize()


def put_on_top(handle: int, user32: Any = None) -> None:
    """Put the window `handle` on top of all others for a moment and back (Windows), which
    raises it even where Windows would only flash its taskbar button. Through ctypes, which
    lets go of Python's interpreter lock while the GUI thread handles the call: pywebview's
    `on_top` sets the form's TopMost from the calling thread with the lock held, and the
    GUI thread, which needs the lock for its own callbacks while pages load, never got to
    it; the window hung (#1749). Raises OSError when Windows refused."""
    if user32 is None:
        import ctypes
        from ctypes import wintypes

        # a library object of our own, so the argument types set here are nobody else's
        user32 = ctypes.WinDLL("user32", use_last_error=True)  # type: ignore[attr-defined]
        user32.SetWindowPos.argtypes = [
            wintypes.HWND,
            wintypes.HWND,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint,
        ]
        user32.SetWindowPos.restype = wintypes.BOOL
    flags = SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
    for after in (HWND_TOPMOST, HWND_NOTOPMOST):
        if not user32.SetWindowPos(handle, after, 0, 0, 0, 0, flags):
            raise OSError(f"SetWindowPos refused ({after})")


def load_appkit(platform: str = sys.platform) -> Any | None:
    """AppKit as pywebview's Cocoa engine loaded it, on macOS; None elsewhere."""
    if platform != "darwin":
        return None
    try:
        # pywebview's engine, which brings PyObjC; the extra may be missing, as above
        from webview.platforms import cocoa  # pyright: ignore[reportMissingImports]
    except ImportError:
        return None
    return getattr(cocoa, "AppKit", None)


def on_main_thread(call: Callable[..., Any], *args: Any) -> None:
    """Run an AppKit call on the main thread with the helper pywebview's Cocoa engine runs
    its own with (PyObjC's AppHelper, which the engine brings: no dependency of our own)."""
    from webview.platforms import cocoa  # pyright: ignore[reportMissingImports]

    helper = getattr(cocoa, "AppHelper", None)  # imported there, not exported
    if helper is None:
        raise RuntimeError("pywebview's Cocoa engine brought no AppHelper")
    helper.callAfter(call, *args)


def gui_delegate(call: Callable[[], None]) -> Any:
    """`call` as the delegate a WinForms form's `Invoke` takes, of the .NET type pywebview's
    Windows engine hands it its own calls in. `Invoke` runs it on the window's GUI thread,
    lets go of Python's interpreter lock while it waits (#1749) and raises what it raised."""
    from webview.platforms import winforms  # pyright: ignore[reportMissingImports]

    # .NET's own types, imported there and not exported
    func, answer = winforms.Func, winforms.Type  # pyright: ignore[reportPrivateImportUsage]
    return func[answer](call)


def watch_quit(finish: Callable[[], None]) -> None:
    """Run `finish` when macOS quits the app (the Dock, Cmd-Q or an Apple Event): Cocoa's
    `terminate:` then ends the process with `exit()` once the window agreed to close, so
    `webview.start()` never returns and nothing after it runs, not even Python's atexit
    (#717). The notification that the app will terminate is the last moment to stop.
    `finish` runs inside it on the main thread, so on a quit while an audiobook is being
    made the window stays on screen up to `SHUTDOWN_WAIT` while the server stops."""
    appkit = load_appkit()
    if appkit is None:
        return
    appkit.NSNotificationCenter.defaultCenter().addObserverForName_object_queue_usingBlock_(
        appkit.NSApplicationWillTerminateNotification, None, None, lambda note: finish()
    )


def watch_opened(receive: apple_events.Receive) -> Any | None:
    """Hand `receive` the files the Finder hands the app (#1728), on macOS; returns what must
    be kept while the app runs, or None where there is nothing to watch (other systems) or
    the handler could not be installed (then the Finder's files reach no window, which the
    log says, and the app runs on)."""
    appkit = load_appkit()
    if appkit is None:
        return None
    try:
        return apple_events.install(receive, appkit)
    except Exception as error:  # an engine without these classes: the app still runs
        log.warning("files handed over by the Finder cannot be received: %s", _reason(error))
        return None


def finder_files() -> list[Path]:
    """The files the Finder hands a start that found another sci2audio holding the lock
    (#1746), on macOS; none on other systems, or where they cannot be received (the log
    says so)."""
    appkit = load_appkit()
    if appkit is None:
        return []
    try:
        return apple_events.collect(appkit)
    except Exception as error:  # an engine without these classes: the start still ends
        log.warning("files handed over by the Finder cannot be received: %s", _reason(error))
        return []


# ---- the window --------------------------------------------------------------------------


def close_strings(s: Strings) -> dict[str, str]:
    """pywebview's close question, and the menus it makes on macOS (#2326), in sci2audio's
    words (its localization keys)."""
    menus = engine_titles(s)
    for item in ("about", "hide", "quit"):  # pywebview puts the app's name after these itself
        words = menus[f"cocoa.menu.{item}"].replace(TITLE, "").strip()
        menus[f"cocoa.menu.{item}"] = words[:1].upper() + words[1:]
    return {
        "global.quitConfirmation": s("app.close_making"),
        "global.quit": s("app.close_quit"),
        "global.cancel": s("app.close_cancel"),
        **menus,
    }


FILE_TYPES = {"md": "Markdown", "csv": "CSV", "ris": "RIS"}
"""The save dialog's file type for each export's extension, as pywebview writes one."""


ENGINE_LOG = "pywebview"
"""pywebview's own logger, where its engines report an error they swallowed."""


class SaveDialogFailed(RuntimeError):
    """The system's save dialog could not be shown: Save as… answers its "could not save"
    error (503 `save-dialog-unavailable`), never the silence of a Cancel (#1434)."""


class _EngineErrors(logging.Handler):
    """The errors pywebview's engine logs on one thread while it shows a dialog there."""

    def __init__(self, thread: int) -> None:
        super().__init__(logging.ERROR)
        self.thread = thread
        self.errors: list[BaseException | None] = []

    def emit(self, record: logging.LogRecord) -> None:
        if record.thread == self.thread:
            self.errors.append(record.exc_info[1] if record.exc_info else None)


class NativeSaveDialog:
    """The system's save dialog, opened through the window (pywebview's file dialog): the
    `SaveDialog` the server asks for Save as… (#1049). It is called from the server's
    request thread. On macOS pywebview hands the dialog to the GUI thread and waits for it;
    on Windows its winforms engine shows the dialog on the calling thread and answers None
    for any failure there, as for a Cancel, logging the error to pywebview's logger. So an
    error logged on the calling thread while nothing was chosen is the dialog failing
    (#1434): it raises `SaveDialogFailed` and is logged without the path. The dialog asks
    before an existing file is chosen (NSSavePanel on macOS, the Windows save dialog's
    overwrite prompt)."""

    def __init__(self, webview: Any, window: Any) -> None:
        self.webview = webview
        self.window = window

    def ask(self, name: str) -> Path | None:
        save = self.webview.FileDialog.SAVE
        extension = PurePath(name).suffix.lstrip(".")
        types = (f"{FILE_TYPES[extension]} (*.{extension})",) if extension in FILE_TYPES else ()
        engine = logging.getLogger(ENGINE_LOG)
        errors = _EngineErrors(threading.get_ident())
        engine.addHandler(errors)
        try:
            chosen = self.window.create_file_dialog(save, save_filename=name, file_types=types)
        finally:
            engine.removeHandler(errors)
        if isinstance(chosen, (list, tuple)):  # the engines answer a text or a sequence
            chosen = chosen[0] if chosen else None
        if chosen:
            return Path(chosen)
        if errors.errors:
            # the error's type only: its message may carry the suggested name or a folder
            kind = type(errors.errors[0]).__name__ if errors.errors[0] else "an error"
            log.warning("the save dialog could not open: %s", kind)
            raise SaveDialogFailed(f"the system's save dialog could not open ({kind})")
        log.debug("the save dialog answered nothing")
        return None


class AppWindow:
    """One window on one running server. `webview` is the pywebview module (tests pass a
    fake); `server` the `Background` server whose start link the window opens.

    Closing asks through pywebview's own `confirm_close`, never with a dialog of ours: the
    `closing` handler runs on the GUI thread, and on macOS a dialog opened from it waits
    for that same thread and the window hangs (#631). The handler only decides whether
    to ask and in which language."""

    def __init__(
        self,
        webview: Any,
        server: Background,
        config: ServerConfig,
        *,
        selftest: Path | None = None,
        platform: str | None = None,
        page: str = "/",
    ) -> None:
        self.webview = webview
        self.server = server
        self.config = config
        # the start link, on to the page of a file the app was handed (#640)
        self.first = config.start_url_to(page)
        self.selftest = selftest
        self.platform = platform or sys.platform
        self._checked = threading.Event()
        self.window: Any = None
        # WebView2's reputation checks as read back once the control was ready (#644), for
        # the self test's report on Windows; None until then, or where they could not be set
        self.reputation_checks: bool | None = None
        # the window's own thread: the files Apple Events hand over (#1728) and what a second
        # start asks (#1749), done one after the other in the order they came, never on the
        # thread that asked (Cocoa's main thread, the server's request thread)
        self._opening = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sci2audio-open")
        # set while a handed file is on its way: the self test then waits for its page
        self._awaiting_document = threading.Event()
        # on Windows, the menu the window is made with (#2325)
        self._strip: StripViewMenu | None = None
        # once it is filled, on macOS (#2324) and Windows
        self.view_menu: ViewMenu | StripViewMenu | None = None
        self._following = threading.Lock()
        self._gone = threading.Event()  # the window has closed
        self.finder: Any = None  # the Apple Event handler, kept while the window runs
        # what other threads ask of the window (#1749), held until it can take calls: its
        # first page loaded, or WebView2 is ready (#644); None from then on
        self._held: list[Callable[[], None]] | None = []
        self._holding = threading.Lock()

    def strings(self) -> Strings:
        """The language of the page the window showed last, else the system's (#631)."""
        return strings(self.server.state.language or system_language())

    def open(self) -> None:
        """Create the window and run it until it is closed (blocks on the main thread)."""
        settings = self.webview.settings
        settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True  # other sites never in the window
        settings["ALLOW_DOWNLOADS"] = True  # the audiobook's own files
        settings["OPEN_DEVTOOLS_IN_DEBUG"] = False
        self.window = self.webview.create_window(
            TITLE,
            self.first,
            width=SIZE[0],
            height=SIZE[1],
            min_size=MIN_SIZE,
            text_select=True,  # reading, markers and copying need it
            zoomable=True,  # larger text for those who need it
            confirm_close=False,  # set by `closing` while an audiobook is being made
            localization=close_strings(self.strings()),
            **self.menu_options(),
        )
        self.window.events.closing += self.closing
        self.window.events.loaded += self.loaded
        self.window.events.before_show += self.before_show
        self.window.events.closed += self.closed
        self.server.state.save_dialog = NativeSaveDialog(self.webview, self.window)
        self.server.state.show = self.show
        self.server.state.open_page = self.open_page
        storage = webview_storage()
        storage.mkdir(parents=True, exist_ok=True)
        self.finder = watch_opened(self.handed)
        try:
            self.webview.start(private_mode=False, storage_path=str(storage))
        finally:
            self.closed()
            if self.platform == "win32" and self._following.acquire(timeout=CLOSE_WAIT):
                # pywebview's threads end with the process, and one that is inside .NET then
                # crashed it (#2325): a page's question under way ends first
                self._following.release()
            self._opening.shutdown(wait=False, cancel_futures=True)

    def closed(self) -> None:
        """The window is gone: nothing is asked of its page any more."""
        self._gone.set()

    def show(self) -> None:
        """Bring the window forward (`bring_forward`): a second start of the app asked
        (#641). Called from the server's request thread, which must answer the second
        start at once: each pywebview call waits for the GUI thread (on Windows through
        `Invoke`), which is busy while WebView2 starts, and three Windows smoke tests hung
        there (#1749). So it only queues the work for the window's own thread."""
        self._post(self.bring_forward)

    def bring_forward(self, *, started: bool = True) -> None:
        """Bring the window forward, on the window's own thread (`show`). A minimised
        window is put back first. On macOS the app itself is then made the active one. On
        Windows a window that is maximised keeps its size, and the window is put on top
        for a moment, which raises it even where Windows would only flash its taskbar
        button. Never raises: the log says what failed, and that another start asked
        (`started`; what the person does in the app is never logged)."""
        try:
            if self.platform != "win32" or self._minimised():
                self.window.restore()
            self.window.show()
            if self.platform == "win32":
                put_on_top(int(self.window.native.Handle.ToInt64()))
            elif self.platform == "darwin":
                appkit = load_appkit()
                if appkit is not None:
                    on_main_thread(appkit.NSApp.activateIgnoringOtherApps_, True)
        except Exception as error:  # the engine's own errors (COM, .NET, Cocoa)
            log.warning("the window could not be brought forward: %s", _reason(error))
        else:
            if started:
                log.info("another start asked: the window was brought forward")

    def open_page(self, page: str) -> None:
        """Go to one of the app's pages and come forward (`go_to`): a second start handed
        over a file, now opened (#640). Called from the server's request thread: queued for
        the window's own thread, as `show` is."""
        self._post(lambda: self.go_to(page))

    def menu_options(self) -> dict[str, Any]:
        """What the window is made with for its View menu: a `menu=` on Windows (#2325), where
        pywebview has none of its own. Never raises: the log says why there is no menu."""
        if self.platform != "win32":
            return {}
        try:
            strip = StripViewMenu(self.strings(), self.choose)
            options = {"menu": [strip.made(self.webview.menu)]}
        except Exception as error:  # an engine whose menus are others
            log.warning("the View menu could not be made: %s", _reason(error))
            return {}
        self._strip = strip
        return options

    def fill_view_menu(self) -> None:
        """Put the app's items into the View menu pywebview makes on macOS (#2324), once
        Cocoa's main thread runs: pywebview makes the menu bar just before it does. Never
        raises: without the items the window is as it was, and the log says why."""
        try:
            appkit = load_appkit()
            if appkit is None:
                return
            on_main_thread(self._fill_view_menu, ViewMenu(appkit, self.strings(), self.choose))
        except Exception as error:
            log.warning("the View menu could not be filled: %s", _reason(error))

    def _fill_view_menu(self, menu: ViewMenu | StripViewMenu, *form: Any) -> None:
        try:
            menu.fill(*form)
        except Exception as error:  # an engine whose menus or classes are others
            log.warning("the View menu could not be filled: %s", _reason(error))
        else:
            self.view_menu = menu
            self._speak(menu, self.strings())

    def _speak(self, menu: ViewMenu | StripViewMenu, s: Strings) -> None:
        """Title the window's menus in the language of `s` (#2326), on the GUI thread. Never
        raises: the log says why they keep the titles they have."""
        try:
            menu.speak(s)
        except Exception as error:  # an engine whose menus are others
            if not self._gone.is_set():
                log.warning("the window's menus could not be retitled: %s", _reason(error))

    def _on_gui_thread(self, call: Callable[[], None]) -> None:
        """Have the window's GUI thread do `call`: Windows waits until it is done."""
        if self.platform == "win32":
            self.window.native.Invoke(gui_delegate(call))
        else:
            on_main_thread(call)

    def follow_page(self) -> None:
        """Title the window's menus in the language of the page the window shows now (#2326)
        and enable the View menu's items for it (#2324). One load at a time: each asks the
        page that is there, so the last one is right."""
        with self._following:
            menu = self.view_menu
            if menu is None or self._gone.is_set():
                return
            s = self.strings()
            try:
                self._on_gui_thread(lambda: self._speak(menu, s))
                page = json.loads(self.window.run_js(PAGE_STATE) or "{}")
                areas, keys = page.get("areas") is True, page.get("keys") is True
                self._on_gui_thread(lambda: menu.follow(areas, keys))
            except Exception as error:  # the engine's own errors
                if not self._gone.is_set():
                    log.warning("the View menu could not follow the page: %s", _reason(error))

    def choose(self, view: str) -> None:
        """An item of the View menu was chosen (#2324): on Cocoa's main thread, or on Windows a
        new thread for each click, so the page's part is queued for the window's own thread,
        as `show` is."""
        self._post(lambda: self._act(view))

    def _act(self, view: str) -> None:
        """Do what the item says, on the window's own thread: Settings in this window, which
        a minimised one comes back for. Not through the start link (`go_to`), which leads to
        documents only (`security.NEXT_PAGE`): a page has loaded, so the window has its
        cookie."""
        if view == SETTINGS:
            if self._go(f"{self.config.origin}/settings"):
                self.bring_forward(started=False)
            return
        try:
            self._run_script(view_script(view))
        except Exception as error:  # the engine's own errors
            log.warning("the View menu could not act: %s", _reason(error))

    def _run_script(self, script: str) -> None:
        """Run `script` in the page and wait for it, on the window's own thread. On Windows
        pywebview waits for the page's answer for ever when the window closes first, and the
        process, whose end waits for this thread, stayed (#2325): there a daemon thread asks,
        and this one stops waiting soon after the window closed."""
        if self.platform != "win32":
            self.window.run_js(script)
            return
        failed: list[Exception] = []

        def ask() -> None:
            try:
                self.window.run_js(script)
            except Exception as error:
                failed.append(error)

        asking = threading.Thread(target=ask, name="sci2audio-open-script", daemon=True)
        asking.start()
        while asking.is_alive() and not self._gone.is_set():
            asking.join(0.1)
        asking.join(CLOSE_WAIT)
        if failed and not self._gone.is_set():
            raise failed[0]

    def go_to(self, page: str) -> None:
        """Go to `page` and come forward, on the window's own thread. Through the start
        link, as `_open_handed` goes: once WebView2 is ready the window may not yet have
        traded the first start link for its cookie."""
        if self._go(self.config.start_url_to(page)):
            log.info("another start handed over a file: the window shows its page")
        self.bring_forward()

    def _post(self, call: Callable[[], None]) -> None:
        """Have the window's own thread do `call`, once the window can take calls; the
        calls are done in the order they came, never on the asking thread."""
        with self._holding:
            if self._held is not None:
                self._held.append(call)
            else:
                self._send(call)

    def _send(self, call: Callable[[], None]) -> None:
        with contextlib.suppress(RuntimeError):  # the window has closed: nothing to show
            self._opening.submit(call)

    def window_ready(self) -> None:
        """The window can take calls: what was held for it is done now (#1749)."""
        with self._holding:
            held, self._held = self._held or [], None
            for call in held:
                self._send(call)

    def _go(self, url: str) -> bool:
        """Load `url`; pywebview hands the load to the GUI thread. Never raises; the address
        is not logged (it names the file's document)."""
        try:
            self.window.load_url(url)
        except Exception as error:  # the engine's own errors
            log.warning("the window could not show the page it was sent to: %s", _reason(error))
            return False
        return True

    def handed(self, paths: list[Path]) -> None:
        """Files an Apple Event handed over (#1728). Cocoa calls this on the main thread,
        which must not wait for a copy into the library: the files are opened on a thread
        of the window's own."""
        self._awaiting_document.set()
        self._opening.submit(self._open_handed, list(paths))

    def _open_handed(self, paths: list[Path]) -> None:
        """Open the files as `sci2audio-app FILE` does and go to the last one's page;
        what could not be opened is said (logged only in the self test). Through the start
        link, not the page itself: at the app's start the window may not yet have traded
        it for its cookie, and a load of the page alone would end that trade."""
        try:
            opened = open_files(self.server.state, paths)
            if opened.problems:
                # never a message in the self test: nobody is there to close it
                (log_problems if self.selftest is not None else tell_problems)(opened.problems)
            if opened.page is not None:
                if self._go(self.config.start_url_to(opened.page)):
                    log.info("an Apple Event handed over a file: the window shows its page")
                self.bring_forward()  # on the window's own thread already, as before #1749
                return
            self._awaiting_document.clear()
            self.bring_forward()
            if self.selftest is not None:
                self.loaded()  # the page that loaded meanwhile was left for this one
        except Exception as error:  # a thread of its own: nobody else would see it
            log.warning("the handed files could not be opened (%s)", type(error).__name__)

    def _minimised(self) -> bool:
        """On Windows: is the window minimised? True where that cannot be read."""
        try:
            return int(self.window.native.WindowState) == MINIMISED
        except Exception:
            return True

    def before_show(self) -> None:
        """Once pywebview made the window: fill its View menu (#2324, #2325). On Windows its
        WebView2 control is not ready yet: watch for it to be ready. pywebview runs this
        on the GUI thread, and the control's ready event too, which WebView2's settings
        require (pywebview's `loaded` handlers run on threads of their own)."""
        if self.platform == "darwin":
            self.fill_view_menu()
        if self.platform != "win32":
            return
        if self._strip is not None:
            self._fill_view_menu(self._strip, getattr(self.window, "native", None))
        try:
            self.window.native.webview.CoreWebView2InitializationCompleted += self.engine_ready
        except Exception as error:  # no native object, or not the WebView2 engine
            log.warning("WebView2's reputation checks could not be reached: %s", _reason(error))

    def engine_ready(self, sender: Any, args: Any) -> None:
        """The WebView2 control is ready (after pywebview's own handler, which started
        loading the start link): switch its reputation checks off (`set_up_engine`), then
        the window takes the calls held for it (#1749)."""
        try:
            self.set_up_engine(sender, args)
        finally:
            self.window_ready()

    def set_up_engine(self, sender: Any, args: Any) -> None:
        """Switch the ready control's reputation checks off. The setting holds from the next
        navigation on, so once it is off the start link is opened again, and the first page
        the person sees is loaded without the check too. The start token is not single-use
        (`security.py`), so the second start link signs in as the first would."""
        try:
            if not args.IsSuccess:  # pywebview logs why; there is no control to set up
                return
            core = sender.CoreWebView2
            settings = core.Settings
        except Exception as error:
            log.warning("WebView2's settings could not be read: %s", _reason(error))
            return
        self.reputation_checks = reputation_checks_off(settings)
        if self.reputation_checks is not False:
            return
        try:
            core.Navigate(self.first)
        except Exception as error:  # the first navigation goes on as pywebview started it
            log.warning("the start link could not be opened again: %s", _reason(error))

    def localize(self) -> None:
        """Put the close question in the current page's language. In place: the engines
        read the window's own dictionary, and macOS reads it before `closing` runs, so
        every page load updates it too."""
        localization = getattr(self.window, "localization", None)
        if localization is not None:
            localization.update(close_strings(self.strings()))

    def closing(self) -> bool:
        """Always True (the window may close); pywebview then asks first while an audiobook
        is being made (`confirm_close`), and keeps the window open on Cancel."""
        self.localize()
        self.window.confirm_close = self.server.running and not self._checked.is_set()
        return True

    def loaded(self) -> None:
        """Each page load: the close question and the menus follow the page's language (#2326),
        and the View menu the page (#2324, #2325). In the self test, once the interface (not the
        start link, nor a load that ended on no page) has loaded: read it, write the report
        and close. The first load also lets the window take the calls held for it (#1749)."""
        self.window_ready()
        self.localize()
        self.follow_page()
        if self.selftest is None or self._checked.is_set():
            return
        try:
            # run as is: pywebview's evaluate_js wraps the script in eval(), which the
            # pages' Content-Security-Policy refuses (script-src 'self')
            found = json.loads(self.window.run_js(SELF_CHECK) or "{}")
        except Exception as error:  # a report that says why beats a self test that hangs
            log.exception("the self test could not read the page")
            found = {"error": f"{type(error).__name__}: {error}"}
        if found.get("path") == "/start":  # the start link, on its way to the library
            return
        if "error" not in found and not found.get("host"):
            # about:blank: a load that ended before any page, as the first start link does
            # when `engine_ready` opens it again (#644)
            return
        awaited = "error" not in found and self._awaiting_document.is_set()
        if awaited and not str(found.get("path", "")).startswith("/documents/"):
            return  # the library, before the page of the file an Apple Event handed over
        self._checked.set()
        engine = None
        if self.platform == "win32":
            engine = {"reputation_checks": self.reputation_checks}
        menu = None
        if self.platform in WINDOW_SYSTEMS:
            menu = self.view_menu.titles if self.view_menu else []
        write_report(self.selftest, self.config, "window", found, engine=engine, menu=menu)
        self.window.destroy()


def write_report(
    path: Path,
    config: ServerConfig,
    launched_as: str,
    page: dict[str, Any],
    *,
    engine: dict[str, Any] | None = None,
    menu: list[str] | None = None,
) -> None:
    """The self test's findings: the version, how it was launched, the server's origin, what the
    page showed, on Windows the engine's settings as read back (#644), and the app's items in
    the window's View menu, empty where it could not be filled (#2324, #2325). Never the
    start-up token."""
    report: dict[str, Any] = {
        "version": __version__,
        "launched_as": launched_as,
        "origin": config.origin,
        "page": page,
    }
    if engine is not None:
        report["engine"] = engine
    if menu is not None:
        report["menu"] = menu
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")


def tell_problems(problems: Sequence[Problem]) -> None:
    """Say which handed files could not be opened (#640), in a native message in the
    system's language; the log gets each error kind, never a file name."""
    for problem in problems:
        log.warning("a file could not be opened (%s)", problem.kind)
    s = strings(system_language())
    text = "\n\n".join(f"{s(f'error.{p.kind}')}\n{p.message}" for p in problems)
    show_message(s("app.open_failed_title"), text)


def run_window(webview: Any, *, selftest: Path | None = None, files: Sequence[Path] = ()) -> int:
    """The app with its window, opening `files` (#640). Returns the exit code; raises what
    the window engine raises when it can't start, so `main` can fall back to the browser."""
    load_engine(webview)
    sock = bind()
    port = sock.getsockname()[1]
    later: list[Path] = []  # the Finder's files, which come once the lock was found (#1746)

    def collected() -> list[Path]:
        later.extend(finder_files())
        return later

    held = take(port, files=files, tell=tell_problems, later=collected)
    if held is None:  # a sci2audio runs already and came forward (#641)
        sock.close()
        log.info(HANDED if files or later else ALREADY_RUNNING)
        if selftest is None:
            return 0
        # the smoke tests must test the copy they started, never pass on another's
        selftest.write_text(json.dumps({"already_running": True}), encoding="utf-8")
        return 1
    config = server_config(port, launched_as="window", instance=held.token)
    server = Background(sock, config)
    if not server.start():
        log.error("the server did not start: %r", server.error)
        server.stop()
        release(held)
        return 1
    log.info("running in a window on %s", config.origin)
    page = "/"
    if files:
        opened = open_files(server.state, files)
        if opened.problems:
            # never a message in the self test: nobody is there to close it
            (log_problems if selftest is not None else tell_problems)(opened.problems)
        page = opened.page or "/"
    stopping = threading.Lock()
    stopped = False

    def finish(say: bool = True) -> None:
        """Stop the server, once: when the window closed, on a quit (#717), or when the
        engine failed (then `main` says why, and the log no "stopped")."""
        nonlocal stopped
        with stopping:
            if stopped:
                return
            stopped = True
            server.stop()
            release(held)
            if say:
                log.info("stopped")

    try:
        watch_quit(finish)
        AppWindow(webview, server, config, selftest=selftest, page=page).open()
    except BaseException:
        finish(say=False)
        raise
    finish()
    return 0 if selftest is None or selftest.exists() else 1


# ---- without a window --------------------------------------------------------------------


def log_problems(problems: Sequence[Problem]) -> None:
    for problem in problems:
        log.warning("a file could not be opened (%s)", problem.kind)


def run_browser(files: Sequence[Path] = ()) -> int:
    """The app without a window: the browser, a Quit item, and a stop when idle; it opens
    `files` and the browser goes to the last one's page (#640)."""
    served = run_alone(
        launched_as="browser",
        say=lambda text: None,  # nobody reads a terminal here
        before=lambda: log.info("running in the browser"),
        files=files,
        tell=tell_problems,  # a message on Windows; on Linux only the log has it
    )
    log.info("stopped" if served else HANDED if files else ALREADY_RUNNING)  # (#641)
    return 0


# ---- the program --------------------------------------------------------------------------


def _quiet_streams() -> None:
    """A windowed build has no terminal: Python then has no stdout or stderr, and a library
    writing to one would fail. Both go nowhere instead."""
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))  # noqa: SIM115


def _applescript(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def show_message(title: str, text: str, platform: str | None = None) -> None:
    """A native message for a person who has no terminal (#631): a message box on
    Windows, an alert on macOS; on Linux nothing (the log says it)."""
    platform = platform or sys.platform
    with contextlib.suppress(Exception):  # the message must never hide the real failure
        if platform == "win32":
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, text, title, 0x10)  # type: ignore[attr-defined]
        elif platform == "darwin":
            script = f"display alert {_applescript(title)} message {_applescript(text)} as critical"
            subprocess.run(["/usr/bin/osascript", "-e", script], check=False, timeout=600)  # noqa: S603


def could_not_start(reason: str) -> int:
    """Log why the app could not start and tell the person where the log is."""
    log.error("sci2audio could not start: %s", reason)
    s = strings(system_language())
    show_message(s("app.failed_title"), s("app.failed", path=str(app_log_file())))
    return 1


def main(argv: Sequence[str] | None = None) -> int:
    own_warnings_only()  # sci2audio's own warnings, never a library's (#143)
    # A packaged build starts itself again for each PDF reader process (D-581).
    multiprocessing.freeze_support()
    _quiet_streams()
    # a module run with -OO has no docstring
    description = (__doc__ or "").partition("\n")[0]
    parser = argparse.ArgumentParser(prog="sci2audio-app", description=description)
    parser.add_argument("--version", action="version", version=f"sci2audio {__version__}")
    parser.add_argument("--selftest", type=Path, metavar="REPORT", help=argparse.SUPPRESS)
    parser.add_argument(
        "files",
        nargs="*",
        type=Path,
        metavar="FILE",
        help="files to open: PDF, EPUB, Markdown or text (as Open with sci2audio does)",
    )
    args = parser.parse_args(argv)
    open_log(app_log_file())
    log.info("sci2audio %s starting on %s", __version__, sys.platform)
    try:
        return _start(args.selftest, args.files)
    except Exception as error:  # nothing else would ever show it: no terminal, no window
        log.exception("the app stopped with an error")
        return could_not_start(f"{type(error).__name__}: {error}")


def _start(selftest: Path | None, files: Sequence[Path] = ()) -> int:
    files = full_paths(files)  # from where the start was made, before any server has them
    engine_settings(os.environ)
    webview = load_webview()
    if webview is None:
        log.info("no window engine on this system")
    else:
        try:
            code = run_window(webview, selftest=selftest, files=files)
        except Exception as error:  # the engine could not start (WebView2 missing, ...)
            reason = f"{type(error).__name__}: {error}"
            log.error("the window could not open (%s); using the browser", reason)
        else:
            if code != 0 and selftest is None:
                return could_not_start("the server did not start")
            return code
    if selftest is not None:  # the smoke tests asked for a window and got none
        selftest.write_text(json.dumps({"launched_as": "browser"}), encoding="utf-8")
        return 1
    return run_browser(files)


if __name__ == "__main__":
    raise SystemExit(main())
