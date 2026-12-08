"""Work for the PDF reader child in the progress and cancel tests (#343, #344).

The child imports this module by name, so it imports nothing heavy (not pytest, not the test
modules): a child then starts quickly on every system (#345). `sigint_children` runs in the
test process.
"""

from __future__ import annotations

import contextlib
import importlib
import multiprocessing
import os
import signal
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sci2audio.extraction import isolate


def pages_then_rest(count: int, pause: float, rest: float) -> int:
    """Report `count` pages, `pause` seconds each, then wait `rest` seconds."""
    for number in range(1, count + 1):
        isolate.report(f"page {number} of {count}")
        time.sleep(pause)
    time.sleep(rest)
    return count


def page_then_hang(folder: str, seconds: float) -> str:
    """Report one page, mark the start in `folder`, then hang for `seconds`."""
    isolate.report("page 1 of 1")
    Path(folder, "started").write_text(str(os.getpid()), encoding="utf-8")
    time.sleep(seconds)
    Path(folder, "finished").write_text("", encoding="utf-8")
    return "finished"


def hanging_read(path: str, limits: dict[str, int]) -> str:
    """In place of `pdf._read_file`: a read that hangs on its first page, marked next to
    the file."""
    return page_then_hang(str(Path(path).parent), 30)


def sigint_children(stop: threading.Event) -> threading.Thread:
    """Send a real SIGINT to each reader child every 10 ms until `stop` is set, as a
    terminal's Ctrl-C reaches every process of its group."""

    def press() -> None:
        while not stop.is_set():
            for child in multiprocessing.active_children():
                if child.pid is not None:
                    with contextlib.suppress(OSError):  # it just ended
                        os.kill(child.pid, signal.SIGINT)
            time.sleep(0.01)

    thread = threading.Thread(target=press, daemon=True)
    thread.start()
    return thread


WAIT_FOR_A_SIGINT = "wait for a SIGINT"


def first_line(
    send: Any,
    target: Callable[..., Any],
    args: tuple[Any, ...],
    memory: int,
    step: float,
    level: int,
) -> None:
    """In place of `isolate._child` (#803): note whether SIGINT is held back at the child's
    first line of our code and, when `args` is `(WAIT_FOR_A_SIGINT,)`, whether a SIGINT sent
    meanwhile waits there (up to 30 s); then run as the child always does, which drops it.
    The read gives back `target(held, waiting)`."""
    held = signal.SIGINT in signal.pthread_sigmask(signal.SIG_BLOCK, [])
    waiting = False
    if held and args == (WAIT_FOR_A_SIGINT,):
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if waiting := signal.SIGINT in signal.sigpending():
                break
            time.sleep(0.005)
    isolate._child(send, target, (held, waiting), memory, step, level)


def both(held: bool, waiting: bool) -> tuple[bool, bool]:
    return held, waiting


ENDS_WHILE_STARTING = """
import multiprocessing, os
from pathlib import Path

# in the reader child, importing this module is part of its start (the target is unpickled
# before the child runs any of isolate's code): it ends there, as a Ctrl-C would end it
if multiprocessing.current_process().name == "sci2audio-reader":
    Path(__file__).with_name("ended").write_text("")
    os._exit(1)


def never_runs(*args):
    raise AssertionError("the child ended while starting")
"""


def ends_while_starting(folder: Path) -> Callable[..., Any]:
    """A target whose child ends during its start, before its first word, and marks that
    in `folder` ("ended"). The caller removes `folder` from `sys.path` and the module from
    `sys.modules` (`forget_ends_while_starting`)."""
    (folder / "ends_while_starting.py").write_text(ENDS_WHILE_STARTING)
    sys.path.insert(0, str(folder))
    sys.modules.pop("ends_while_starting", None)
    importlib.invalidate_caches()
    return importlib.import_module("ends_while_starting").never_runs  # type: ignore[no-any-return]


def forget_ends_while_starting(folder: Path) -> None:
    sys.modules.pop("ends_while_starting", None)
    with contextlib.suppress(ValueError):
        sys.path.remove(str(folder))


def cancel_once_ended(folder: Path, cancel: threading.Event) -> threading.Thread:
    """Set `cancel` once the child marked its end in `folder`: a Ctrl-C that ended the child
    while starting and reaches the parent's cancel a moment later."""

    def watch() -> None:
        deadline = time.monotonic() + 60
        while not Path(folder, "ended").exists() and time.monotonic() < deadline:
            time.sleep(0.005)
        cancel.set()

    thread = threading.Thread(target=watch, daemon=True)
    thread.start()
    return thread


def logs_then_returns(value: int) -> int:
    """Log what a reader child logs (#1258): sci2audio's own warning, a library's warning
    and a library's error, then give back `value`."""
    import logging

    logging.getLogger("sci2audio.extraction.pdf").warning("own warning in the reader child")
    logging.getLogger("pypdfium2._helpers").warning("library warning in the reader child")
    logging.getLogger("pypdfium2._helpers").error("library error in the reader child")
    return value


def logs_info_and_warning(value: int) -> int:
    """Log one info and one warning of sci2audio's own, then give back `value` (#1293)."""
    import logging

    log = logging.getLogger("sci2audio.extraction.pdf")
    log.info("info in the reader child")
    log.warning("warning in the reader child")
    return value


def started_as_frozen(
    send: Any,
    target: Callable[..., Any],
    args: tuple[Any, ...],
    memory: int,
    step: float,
    level: int,
) -> None:
    """In place of `isolate._child` (#1258): a frozen build runs the program's `main` again
    in each child, which sets up the logging before the child's own code runs."""
    from sci2audio.app import own_warnings_only

    own_warnings_only()
    isolate._child(send, target, args, memory, step, level)


def logs_from_a_thread(count: int) -> str:
    """Log `count` long errors from a second thread while this one reports steps, then
    give back a large result: every message must cross the pipe whole (#1258)."""
    import logging

    def chatter() -> None:
        for n in range(count):
            logging.getLogger("pypdfium2").error("%d %s", n, "é" * 20_000)

    thread = threading.Thread(target=chatter)
    thread.start()
    for n in range(count):
        isolate.report(f"page {n} of {count}")
    thread.join()
    return "ü" * 200_000


def logs_what_cannot_cross_as_it_is() -> int:
    """Records that cannot be pickled as they are, and one whose format does not fit its
    arguments (#1258)."""
    import logging

    log = logging.getLogger("sci2audio.extraction.pdf")
    log.warning("with a lock in extra", extra={"lock": threading.Lock()})
    log.warning("an argument that cannot be pickled: %s", threading.Lock())
    log.warning("a number: %d", "not a number")
    return 1
