"""Files the Finder hands the app on macOS (#1728): an Apple Event, never the command line.

"Open with sci2audio" in the Finder (the bundle declares PDF, EPUB, Markdown and text as types
it can open, never as their default), a file dropped on its Dock icon, or `open -a
sci2audio.app FILE` send the app an "open documents" Apple Event (`odoc`) naming the files:
at its start, after the start, and while it runs, when macOS sends it to the running
process and starts no second one. pywebview's Cocoa app delegate has no
`application:openFiles:`, so NSApplication's own handler would only say that the app cannot
open the file. The app installs a handler of its own with NSAppleEventManager instead, which
replaces NSApplication's, and hands the files to the window (`AppWindow.handed`), which opens
them as `sci2audio-app FILE` does.

The handler is put in place when NSApplication says it will finish launching: NSApplication
installs its own handlers as its run loop starts and replaced one installed before
`webview.start()` (tried on macOS 26: the event never reached it), and the event that
started the app is delivered right after that notification. Not PyInstaller's
`argv_emulation`: it covers the first start only, with an event loop of its own before
pywebview's.

The handler runs on the main thread, where Cocoa calls it: it only reads the paths. Opening
them is the window's work, off that thread.

When another sci2audio holds the lock (`sci2audio ui`, #641), macOS still starts the app and
sends it the event, which only comes once NSApplication finished launching. Such a start
opens no window: it finishes launching without one, collects the events' files for
`COLLECT_SECONDS` (`collect`) and hands them to the running sci2audio (#1746).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any


def _code(text: str) -> int:
    """An Apple Event four-letter code as the number Cocoa takes."""
    return int.from_bytes(text.encode("ascii"), "big")


CORE_EVENTS = _code("aevt")  # kCoreEventClass
OPEN_DOCUMENTS = _code("odoc")  # kAEOpenDocuments
DIRECT_OBJECT = _code("----")  # keyDirectObject: the files
SELECTOR = "handleOpenDocuments:withReplyEvent:"
HANDLER_CLASS = "Sci2audioOpenDocuments"  # Objective-C class names are one per process
# How long a start that opens no window waits for the Finder's files: the event that
# started the app is already queued when it finishes launching; the Finder sends one event
# per kind of file right after it
COLLECT_SECONDS = 2.0

# a child of the app's logger, so the app's start-up log (`window.open_log`) has these lines
log = logging.getLogger("sci2audio.app.apple-events")

Receive = Callable[[list[Path]], None]


def paths_of(event: Any) -> list[Path]:
    """The files an open documents event names, in its order: its direct object is a list
    of file descriptors, or one. What is no file is left out."""
    direct = event.paramDescriptorForKeyword_(DIRECT_OBJECT)
    if direct is None:
        return []
    count = direct.numberOfItems()
    # Apple Event lists count from 1; a descriptor that is no list counts 0 items
    items = [direct.descriptorAtIndex_(index) for index in range(1, count + 1)] or [direct]
    paths = []
    for item in items:
        url = item.fileURLValue()
        path = None if url is None else url.path()
        if path:
            paths.append(Path(str(path)))
    return paths


def install(receive: Receive, appkit: Any) -> Any:
    """Hand the files of each open documents event to `receive`, from the moment the app
    will finish launching (`appkit`: PyObjC's AppKit, which has Foundation's classes too).
    Returns the handler, which the caller keeps for as long as the app runs: the event
    manager does not keep it."""

    def handle(self: Any, event: Any, reply: Any) -> None:
        try:
            paths = paths_of(event)
            if paths:
                receive(paths)
        except Exception as error:  # raised into Cocoa's event dispatch it would end the app
            name = type(error).__name__  # never the error's text: it may name a file
            log.warning("the files an Apple Event handed over could not be opened (%s)", name)

    handler_class = type(HANDLER_CLASS, (appkit.NSObject,), {SELECTOR.replace(":", "_"): handle})
    handler = handler_class.alloc().init()

    def put_in_place(note: Any) -> None:
        manager = appkit.NSAppleEventManager.sharedAppleEventManager()
        manager.setEventHandler_andSelector_forEventClass_andEventID_(
            handler, SELECTOR, CORE_EVENTS, OPEN_DOCUMENTS
        )

    appkit.NSNotificationCenter.defaultCenter().addObserverForName_object_queue_usingBlock_(
        appkit.NSApplicationWillFinishLaunchingNotification, None, None, put_in_place
    )
    return handler


def collect(
    appkit: Any, seconds: float = COLLECT_SECONDS, clock: Callable[[], float] = time.monotonic
) -> list[Path]:
    """The files the open documents events of the next `seconds` hand a start that opens no
    window (#1746), in the order they came: NSApplication finishes launching (the events
    come only after that), then its events are fetched, which dispatches each Apple Event
    to its handler, until the time is up. Never in front: no Dock icon, no menu bar, so
    the running sci2audio's window stays where it was brought."""
    received: list[Path] = []
    handler = install(received.extend, appkit)
    app = appkit.NSApplication.sharedApplication()
    app.setActivationPolicy_(appkit.NSApplicationActivationPolicyProhibited)
    app.finishLaunching()
    deadline = clock() + seconds
    while (left := deadline - clock()) > 0:
        until = appkit.NSDate.dateWithTimeIntervalSinceNow_(left)
        event = app.nextEventMatchingMask_untilDate_inMode_dequeue_(
            appkit.NSEventMaskAny, until, appkit.NSDefaultRunLoopMode, True
        )
        if event is not None:
            app.sendEvent_(event)
    del handler  # kept until here: the event manager does not keep it
    return received
