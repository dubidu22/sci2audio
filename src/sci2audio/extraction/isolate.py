"""Run one reading step in a child process with a memory and a time limit (#185, #28, D-581).

PDFium decodes streams and loads pages before our code can count anything, so a 1 MB file
can ask it for gigabytes, and a crash inside it would end the whole program. `run` does the
work in a fresh child process (the "spawn" start method on every system, safe from threads)
and gives back its result, or `Stopped` when the child needed more memory than allowed,
took longer than allowed for one step, or ended without a result.

Memory is watched from inside the child: a thread reads the process's memory every 20 ms
(`peak_memory`) and ends the child with `MEMORY_EXIT` above the limit. Where the system
offers a hard limit, it is set at twice the limit, for an allocation that grows faster
than the watch: the address space on Linux, a job object on Windows; macOS has neither.
Time is watched from the parent: the child reports each step it starts (`report`), and a
step that takes longer than allowed ends the child. Starting the child (a fresh interpreter
importing its modules, slow on a busy machine) is not a step: the first step, "opening",
starts when the child says it runs, and the start itself may take `START_SECONDS`. The
child's watch also ends it with
`TIME_EXIT` when no step started for twice that long, so a child whose parent is gone
(killed, crashed) does not read on.

At most `Readers.limit` children run at once; a further `run` waits for a free slot, so the
memory limit holds for the program, not only for one child.

The parent hands each step on to `on_step` as it arrives (page progress, #343), and watches a
`cancel` event: once it is set, the child is ended at once and its slot is free (#344). The
parent looks at the event every `_CANCEL_SECONDS`, also while it waits for a free slot. A
child that ended without a word while `cancel` is set, or is set within
`_CANCEL_GRACE_SECONDS`, was cancelled: a terminal's Ctrl-C can end the child while it
starts (Windows has no signal mask to hold it back) and reach the parent's cancel only a
moment later (#367).

The child imports only what the step needs: the program's main module is not imported in
the child (multiprocessing would otherwise run it, and with it every other layer).
"""

from __future__ import annotations

import contextlib
import importlib.machinery
import logging
import multiprocessing
import os
import pickle
import signal
import sys
import threading
import time
import types
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from multiprocessing import connection, resource_tracker
from multiprocessing.connection import Connection
from multiprocessing.context import SpawnProcess
from typing import Any

MEMORY_EXIT = 86  # the child's exit code when the watch ended it for memory
TIME_EXIT = 87  # ... and for a step that took more than twice its time
_LIMITS: dict[int | None, str] = {MEMORY_EXIT: "memory", TIME_EXIT: "time"}
_WATCH_SECONDS = 0.02
START_SECONDS = 30.0  # the longest a child may take to start, before its first step
_CANCEL_SECONDS = 0.1  # how often the parent looks at `cancel`
# How long after a child ended a cancel still counts (#367). The command line sees Ctrl-C
# within its 0.1 s poll; on loaded CI runners the cancel came up to 0.11 s (Windows) and
# 0.23 s (macOS) after the reader saw its child's end, 30 tries each (#803).
_CANCEL_GRACE_SECONDS = 1.0
# How long the thread that reaped an ended child may take to note its exit code (#1079): a
# moment, but a busy machine can hold that thread back.
_NOTED_SECONDS = 1.0
_log = logging.getLogger(__name__)

_report: Callable[[str], None] | None = None  # set in the child
_step_started = 0.0  # in the child: when the current step started (time.monotonic)
_MAIN = threading.Lock()  # the main module is swapped while a child starts


@dataclass(frozen=True)
class Stopped:
    """Why the child ended without a result: "memory", "time" (in `step`), "ended", or
    "cancelled" (in `step`: "starting" before the child's first word, "" when no child
    was started)."""

    reason: str
    step: str = ""


class NotStarted(Exception):
    """No child process could be started (the system refused a process or a pipe)."""


class Readers:
    """At most `limit` children alive at once; a further one waits for a free slot."""

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self.alive = 0
        self.most = 0  # the most alive at once, for tests
        self._free = threading.Condition()

    def __enter__(self) -> None:
        self.take(None)

    def __exit__(self, *_: object) -> None:
        self.give()

    def take(self, cancel: threading.Event | None) -> bool:
        """Take a slot, waiting for a free one; False, with no slot taken, once `cancel` is
        set."""
        with self._free:
            while self.alive >= self.limit:
                if cancel is None:
                    self._free.wait()
                elif cancel.is_set():
                    return False
                else:
                    self._free.wait(_CANCEL_SECONDS)
            if cancel is not None and cancel.is_set():
                return False
            self.alive += 1
            self.most = max(self.most, self.alive)
            return True

    def give(self) -> None:
        """Give back a slot `take` took."""
        with self._free:
            self.alive -= 1
            self._free.notify()


def report(step: str) -> None:
    """In the child, start the time limit of `step` anew (e.g. "page 3"); else nothing."""
    if _report is not None:
        _report(step)


def run(
    target: Callable[..., Any],
    args: tuple[Any, ...],
    *,
    memory: int,
    step_seconds: float,
    readers: Readers,
    on_step: Callable[[str], None] | None = None,
    cancel: threading.Event | None = None,
) -> Any:
    """`target(*args)` in a child process: its result, `Stopped`, or the exception it
    raised, raised again here. `target` must be a module-level function; `memory` is in
    bytes, `step_seconds` the longest any reported step may take. Raises `NotStarted` when
    no child could be started.

    `on_step(step)` is called here, in the calling thread, for each step the child reports;
    an error it raises is logged and does not stop the read. Once `cancel` is set, the
    child is ended and `Stopped("cancelled", step)` given back.

    The wait for a free slot in `readers` has no time limit and is not part of any step's
    time: a third read waits until one of two running reads ends."""
    context = multiprocessing.get_context("spawn")
    if not readers.take(cancel):
        return Stopped("cancelled")
    try:
        child, receive = _start(context, target, args, memory, step_seconds)
        result: Any = None
        try:
            result = _wait(child, receive, step_seconds, on_step, cancel)
            return result
        finally:
            receive.close()
            _end(child, ended=isinstance(result, Stopped))
    finally:
        readers.give()


def _end(child: Any, ended: bool) -> None:
    """End `child` if it still runs, wait for its end, and free its handles. `ended`: `_wait`
    has killed the child or waited for its end, so it is never signalled again (#1080).

    Another thread can take the child's end first: multiprocessing reaps each child it finds
    ended (`os.waitpid`) in `active_children()` and in every `Process.start()`, so a second
    read starting its child does it too, and notes the exit code only a moment later. In
    that moment `is_alive()` takes the ended child for a running one (and `kill()` would
    signal a pid that is free again), `join()` returns with no exit code, and `close()`
    raises "still running" (#440). The sentinel, which the child holds open until it ends,
    tells its end whoever reaped it."""
    if not ended and not connection.wait([child.sentinel], 0):
        child.kill()
    child.join()
    if child.exitcode is not None:
        child.close()
    # else the thread that reaped it notes the code; its handles close with the object


def _start(
    context: Any, target: Callable[..., Any], args: tuple[Any, ...], memory: int, step: float
) -> tuple[Any, Connection]:
    """A started child and the end of the pipe its words come through."""
    try:
        receive, send = context.Pipe(duplex=False)
    except OSError as error:
        raise NotStarted(str(error)) from error
    try:
        # the parent's level, taken now: the child's root logger would otherwise stay at
        # Python's default WARNING and drop what this process's entry point asked for (#1293)
        level = logging.getLogger().getEffectiveLevel()
        child = _Reader(
            target=_child,
            args=(send, target, args, memory, step, level),
            daemon=True,
            name="sci2audio-reader",
        )
        # the child does not import the main module (see `_without_main`), and it starts
        # with SIGINT held back (see `_sigint_held`)
        with _MAIN, _sigint_held():
            main = sys.modules["__main__"]
            sys.modules["__main__"] = _without_main()
            try:
                child.start()
            finally:
                sys.modules["__main__"] = main
    except OSError as error:
        receive.close()
        raise NotStarted(str(error)) from error
    finally:
        send.close()  # the child holds its own copy
    return child, receive


if sys.platform != "win32":
    from multiprocessing import popen_spawn_posix

    class _ReapingPopen(popen_spawn_posix.Popen):
        """multiprocessing's spawned child, waited for when handing it its work fails: the
        process then exists, but no `Process` knows it, so nobody else would (#1080)."""

        def _launch(self, process_obj: Any) -> None:
            try:
                super()._launch(process_obj)  # pyright: ignore[reportAttributeAccessIssue] (not in the stub)
            except BaseException:
                made = getattr(self, "pid", None)
                if made is not None:
                    # never in multiprocessing's list of children, so no other thread
                    # reaps it: the pid is still this child's
                    with contextlib.suppress(ProcessLookupError):
                        os.kill(made, signal.SIGKILL)
                    with contextlib.suppress(ChildProcessError):
                        os.waitpid(made, 0)
                raise


class _Reader(SpawnProcess):
    """The reader child. On Windows a failed hand-over closes the child's pipe, so the child
    ends, and an ended process leaves nothing to wait for."""

    if sys.platform != "win32":

        @staticmethod
        def _Popen(process_obj: Any) -> Any:
            return _ReapingPopen(process_obj)


@contextlib.contextmanager
def _sigint_held() -> Iterator[None]:
    """Hold back SIGINT in this thread while a child starts (#344, D-628). A terminal's
    Ctrl-C reaches every process of its group, the reader child too, and a child it hits
    while starting ends as a reader that could not start; the child inherits the held-back
    signal, ignores SIGINT first thing and only then lets it through, so the parent's
    cancel alone ends it. Windows has no signal mask: there the child ignores SIGINT from
    its first line of our code on.

    multiprocessing's resource tracker starts first, outside the hold: the first child of
    a program starts it inside `child.start()`, and on Python 3.12.0 to 3.12.8 its start
    let SIGINT through in this thread again, so that child started without the hold
    (#803)."""
    if not hasattr(signal, "pthread_sigmask"):
        yield
        return
    resource_tracker.ensure_running()
    held = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT})
    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, held)


def _without_main() -> types.ModuleType:
    """A stand-in main module that multiprocessing does not import in the child: the real
    one may be the `sci2audio` command, which imports every layer."""
    module = types.ModuleType("__main__")
    module.__spec__ = importlib.machinery.ModuleSpec("__main__", None)
    return module


def _wait(
    child: Any,
    receive: Connection,
    step_seconds: float,
    on_step: Callable[[str], None] | None,
    cancel: threading.Event | None,
) -> Any:
    step = "starting"  # until the child's first word, "opening"
    deadline = time.monotonic() + START_SECONDS  # of the current step
    while True:
        if cancel is not None and cancel.is_set():
            child.kill()
            return Stopped("cancelled", step)
        left = deadline - time.monotonic()
        if left <= 0:
            child.kill()
            return Stopped("time", step)
        try:
            # On Windows, looking at an empty pipe whose child has ended raises (#485)
            if not receive.poll(left if cancel is None else min(left, _CANCEL_SECONDS)):
                continue
            kind, value = receive.recv()
        except (EOFError, OSError):  # ended without a word: the watch, a hard limit, a crash
            child.join()
            reason = _LIMITS.get(_exit_code(child), "ended")
            if reason == "ended" and cancel is not None and cancel.wait(_CANCEL_GRACE_SECONDS):
                return Stopped("cancelled", step)  # Ctrl-C ended it, then reached `cancel`
            return Stopped(reason, step)
        if kind == "log":
            _log_here(value)
        elif kind == "step":
            step = value
            deadline = time.monotonic() + step_seconds
            _tell(on_step, step)
        elif kind == "done":
            return value
        else:  # "raised"
            raise value


def _exit_code(child: Any) -> int | None:
    """The exit code of an ended `child`. When another thread reaped it (see `_end`), the
    code is there only once that thread has noted it (#1079)."""
    deadline = time.monotonic() + _NOTED_SECONDS
    while child.exitcode is None and time.monotonic() < deadline:
        time.sleep(0.001)
    return child.exitcode


def _log_here(record: logging.LogRecord) -> None:
    """A record the child logged, handed to this process's logger of its name as if logged
    here; a handler that fails must not stop the read."""
    try:
        logging.getLogger(record.name).handle(record)
    except Exception:
        _log.exception("a log record of the reader child could not be handed on")


def _tell(on_step: Callable[[str], None] | None, step: str) -> None:
    """Hand `step` on; progress that cannot be shown must not stop the read."""
    if on_step is None:
        return
    try:
        on_step(step)
    except Exception:
        _log.exception("the progress of step %r could not be handed on", step)


# ---- in the child ----------------------------------------------------------------------


def _child(
    send: Connection,
    target: Callable[..., Any],
    args: tuple[Any, ...],
    memory: int,
    step_seconds: float,
    level: int,
) -> None:
    global _report, _step_started
    answers = _Answers(send)
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl-C is the parent's to act on (D-628)
    if hasattr(signal, "pthread_sigmask"):  # a SIGINT held back since the start is dropped
        signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGINT})
    # The child answers through `send` alone: what it logs goes to the parent, whose
    # start-up chose what of it the person sees (#143, #1258); printed here, a library's
    # line (pypdfium2 on a looped outline) would pass that choice by. Its only handler:
    # a frozen build runs the program's start-up again in each child, which would print
    # each line here too. Its level is the parent's root level, so a record the parent's
    # start-up asked for is not dropped here first (#1293).
    root = logging.getLogger()
    root.handlers[:] = [_ToParent(answers.send)]
    root.setLevel(level)
    answers.send(("step", "opening"))  # started: the parent's clock for the first step begins
    _hard_limit(2 * memory)
    _step_started = time.monotonic()
    watch = threading.Thread(
        target=_watch, args=(memory, 2 * step_seconds), daemon=True, name="memory-watch"
    )
    watch.start()

    def started(step: str) -> None:
        global _step_started
        _step_started = time.monotonic()
        answers.send(("step", step))

    _report = started
    try:
        result = target(*args)
    except MemoryError:  # a hard limit refused an allocation Python asked for
        os._exit(MEMORY_EXIT)
    except BaseException as error:
        if _out_of_memory(error):  # ... or one PDFium asked for, on Windows
            os._exit(MEMORY_EXIT)
        answers.send(("raised", _sendable(error)))
        return
    answers.send(("done", result))


def leave_on_trap() -> None:
    """From here on this process leaves at once when code it calls traps (a check PDFium
    fails: SIGTRAP on arm64, SIGILL on x86-64, where the same trap is an illegal
    instruction), with the signal's number as its exit code, which is none of `_LIMITS`, so
    the parent reads "ended". Killed by the trap, the process would make macOS write a
    crash report and show "Python quit unexpectedly" (#1442). Set through the C library: a
    handler set with `signal.signal` runs only between Python instructions, which the
    trapped call never returns to. Nothing outside a child of `run` (a test that calls the
    child's work itself must still die loudly) or where there is no SIGTRAP (Windows)."""
    if _report is None or not hasattr(signal, "SIGTRAP"):
        return
    try:
        import ctypes

        libc = ctypes.CDLL(None)
        libc.signal.restype = ctypes.c_void_p
        libc.signal.argtypes = [ctypes.c_int, ctypes.c_void_p]
        # `_exit` is safe inside a signal handler and takes the signal's number as its code
        leave = ctypes.cast(libc._exit, ctypes.c_void_p)
    except (OSError, AttributeError):
        # a C library that can't be reached this way costs the quiet end, never the work
        return
    for trap in (signal.SIGTRAP, signal.SIGILL):
        libc.signal(int(trap), leave)


class _Answers:
    """The child's end of the pipe, one message at a time: a record a library logs from a
    second thread would otherwise write its bytes into a step's or the result's, and the
    parent would read neither (#1258). Re-entrant, since a record logged while a message is
    pickled in the same thread must not wait for itself; the pickling is done before any
    byte is written, so the inner message still crosses whole."""

    def __init__(self, send: Connection) -> None:
        self._send = send
        self._lock = threading.RLock()

    def send(self, message: tuple[str, Any]) -> None:
        with self._lock:
            self._send.send(message)


# the fields every record has; an `extra=` of the caller's may not cross the pipe
_RECORD_FIELDS = (
    "name",
    "levelno",
    "levelname",
    "pathname",
    "filename",
    "module",
    "lineno",
    "funcName",
    "created",
    "msecs",
    "relativeCreated",
    "thread",
    "threadName",
    "processName",
    "process",
    "taskName",
)


class _ToParent(logging.Handler):
    """Sends each record to the parent as a fresh record of the standard fields, its
    message and any traceback made text first, so it crosses the pipe whatever its
    arguments and extra fields were."""

    def __init__(self, send: Callable[[tuple[str, Any]], None]) -> None:
        super().__init__()
        self._send = send

    def emit(self, record: logging.LogRecord) -> None:
        # a record that cannot be sent (the parent gone, the pipe closed) is not the
        # read's concern, and printing it here is what this handler is for not doing
        with contextlib.suppress(Exception):
            self._send(("log", self._plain(record)))

    def _plain(self, record: logging.LogRecord) -> logging.LogRecord:
        try:
            text = self.format(record)
        except Exception:  # a format its arguments do not fit: the person still sees it
            try:
                text = f"{record.msg} {record.args!r}"
            except Exception:
                text = f"a line of {record.name} that cannot be shown"
        fields = {name: getattr(record, name, None) for name in _RECORD_FIELDS}
        return logging.makeLogRecord({**fields, "msg": text, "args": None})


# PDFium's allocator (PartitionAlloc) ends an allocation it cannot have with this Windows
# exception (Chromium's kOomExceptionCode), and ctypes hands it on as an OSError with this
# winerror (0xE0000008 as a signed number). Under load the job object's hard limit refuses
# PDFium's memory before the watch looks, and the size message was lost (#485).
_WINDOWS_OUT_OF_MEMORY = 0xE0000008 - (1 << 32)


def _out_of_memory(error: BaseException) -> bool:
    """True for the OSError a native allocation that ran out of memory raises on Windows."""
    return isinstance(error, OSError) and getattr(error, "winerror", None) == _WINDOWS_OUT_OF_MEMORY


def _sendable(error: BaseException) -> BaseException:
    """`error`, or a RuntimeError naming it when it would not arrive whole in the parent
    (an exception that pickles but cannot be rebuilt from its pickle, for example)."""
    try:
        pickle.loads(pickle.dumps(error))  # noqa: S301 (our own pickle, made just now)
    except Exception:
        return RuntimeError(f"{type(error).__name__}: {error}")
    return error


def _watch(memory: int, step_limit: float) -> None:
    """End the child above `memory`, or when its step started more than `step_limit`
    seconds ago: the parent ends it after one step time, so a step this old means the
    parent is gone."""
    while True:
        if peak_memory() > memory:
            os._exit(MEMORY_EXIT)
        if time.monotonic() - _step_started > step_limit:
            os._exit(TIME_EXIT)
        time.sleep(_WATCH_SECONDS)


def peak_memory() -> int:
    """The memory this process holds, in bytes, as the watch reads it: on Linux the peak
    resident memory since the program started (`VmHWM`; `getrusage` would also count the
    parent's memory from before the child's start), on macOS the peak footprint, which
    counts what the system has compressed where the resident memory does not (#2890), on
    Windows the peak committed private memory, which is what Windows charges."""
    if sys.platform == "win32":
        return _windows_peak()
    if sys.platform == "darwin":
        return _mac_peak()
    with open("/proc/self/status", "rb") as status:
        for line in status:
            if line.startswith(b"VmHWM:"):
                return int(line.split()[1]) * 1024
    return 0


def _hard_limit(limit: int) -> None:
    """The system's own limit on the child's memory, where it has one."""
    if sys.platform == "win32":
        _windows_job(limit)
    elif sys.platform.startswith("linux"):
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    # macOS enforces no limit on a process's memory: the watch alone holds it


if sys.platform == "win32":  # pragma: no cover (run by the Windows CI job)
    import ctypes
    from ctypes import wintypes

    class _Counters(ctypes.Structure):  # PROCESS_MEMORY_COUNTERS
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    class _BasicLimits(ctypes.Structure):  # JOBOBJECT_BASIC_LIMIT_INFORMATION
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _IoCounters(ctypes.Structure):  # IO_COUNTERS
        _fields_ = [
            (name, ctypes.c_uint64)
            for name in ("Reads", "Writes", "Others", "ReadBytes", "WriteBytes", "OtherBytes")
        ]

    class _ExtendedLimits(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [
            ("BasicLimitInformation", _BasicLimits),
            ("IoInfo", _IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    _kernel32.K32GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(_Counters),
        wintypes.DWORD,
    ]
    _kernel32.K32GetProcessMemoryInfo.restype = wintypes.BOOL
    _kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    _kernel32.SetInformationJobObject.restype = wintypes.BOOL
    _kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    _JOB_LIMIT_PROCESS_MEMORY = 0x100
    _JOB_EXTENDED_LIMITS = 9  # JobObjectExtendedLimitInformation
    _jobs: list[int] = []  # kept open for the child's life

    def _mac_peak() -> int:
        raise NotImplementedError

    def _windows_peak() -> int:
        counters = _Counters()
        counters.cb = ctypes.sizeof(counters)
        process = _kernel32.GetCurrentProcess()
        if not _kernel32.K32GetProcessMemoryInfo(process, ctypes.byref(counters), counters.cb):
            return 0
        return int(counters.PeakPagefileUsage)

    def _windows_job(limit: int) -> None:
        """Put this process in a job of its own whose memory is capped at `limit`. Jobs
        nest from Windows 8 on, so this works inside a job the shell already made."""
        job = _kernel32.CreateJobObjectW(None, None)
        if not job:
            return
        limits = _ExtendedLimits()
        limits.BasicLimitInformation.LimitFlags = _JOB_LIMIT_PROCESS_MEMORY
        limits.ProcessMemoryLimit = limit
        size = ctypes.sizeof(limits)
        if _kernel32.SetInformationJobObject(job, _JOB_EXTENDED_LIMITS, ctypes.byref(limits), size):
            _kernel32.AssignProcessToJobObject(job, _kernel32.GetCurrentProcess())
        _jobs.append(job)

elif sys.platform == "darwin":  # pragma: no cover (run by the macOS CI job)
    import ctypes
    import ctypes.util

    class _TaskInfo(ctypes.Structure):  # task_vm_info, up to its third revision
        _pack_ = 4
        _fields_ = [
            ("virtual_size", ctypes.c_uint64),
            ("region_count", ctypes.c_int32),
            ("page_size", ctypes.c_int32),
            ("resident_size", ctypes.c_uint64),
            ("resident_size_peak_to_compressed_lifetime", ctypes.c_uint64 * 15),
            ("phys_footprint", ctypes.c_uint64),
            ("min_and_max_address", ctypes.c_uint64 * 2),
            ("ledger_phys_footprint_peak", ctypes.c_int64),
            ("ledger_rest", ctypes.c_int64 * 20),
        ]

    _libc = ctypes.CDLL(ctypes.util.find_library("c"))
    _libc.task_info.argtypes = [
        ctypes.c_uint32,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_uint32),
    ]
    _libc.task_info.restype = ctypes.c_int
    _TASK_VM_INFO = 22

    def _mac_peak() -> int:
        info = _TaskInfo()
        count = ctypes.c_uint32(ctypes.sizeof(info) // 4)
        task = ctypes.c_uint32.in_dll(_libc, "mach_task_self_").value
        if _libc.task_info(task, _TASK_VM_INFO, ctypes.byref(info), ctypes.byref(count)):
            return 0
        # a system that knows no peak leaves it 0
        return int(max(info.ledger_phys_footprint_peak, info.phys_footprint))

    def _windows_peak() -> int:
        raise NotImplementedError

    def _windows_job(limit: int) -> None:
        raise NotImplementedError

else:

    def _mac_peak() -> int:
        raise NotImplementedError

    def _windows_peak() -> int:
        raise NotImplementedError

    def _windows_job(limit: int) -> None:
        raise NotImplementedError


def loaded(prefix: str) -> list[str]:
    """The modules whose names start with `prefix`, for the test that keeps the child
    small (D-581): a child that imported every layer would cost seconds per read."""
    return sorted(name for name in sys.modules if name.startswith(prefix))
