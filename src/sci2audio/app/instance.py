"""The running app's lock file (#641): one sci2audio with the interface at a time.

The app and `sci2audio ui` write a small JSON file into the user data folder when they
start: the port their server listens on (127.0.0.1), their process id and a random token
made for this run. A second start reads it and asks that server, with the token, to show
itself instead of starting a second server on the same library (`sci2audio.web.instance`).
The token opens nothing but that question; it is written to this file alone, which only
its owner can read, and is never the start-up token of the interface.

This module is the file access only: reading, writing and removing the file, the guard
that lets one start at a time look at it, and whether a process still runs. Command-line
jobs (`convert`, `script`, ...) never touch it.
"""

from __future__ import annotations

import contextlib
import json
import os
import secrets
import sys
import time
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from pathlib import Path

import platformdirs

from sci2audio.app.lock import file_lock

LOCK_NAME = "app.lock"
GUARD_SUFFIX = ".guard"
TOKEN_BYTES = 32
MIN_TOKEN = 32  # characters


@dataclass(frozen=True)
class Instance:
    """A running sci2audio as its lock names it."""

    port: int
    pid: int
    token: str


def new_instance(port: int) -> Instance:
    """This process, serving on `port`, with a fresh token."""
    return Instance(port, os.getpid(), secrets.token_urlsafe(TOKEN_BYTES))


def default_instance_file() -> Path:
    """Where the lock lives: the user data folder, next to the projects and the voices.
    macOS `~/Library/Application Support/sci2audio`, Linux `~/.local/share/sci2audio`,
    Windows `%LOCALAPPDATA%\\sci2audio`."""
    return platformdirs.user_data_path("sci2audio", appauthor=False) / LOCK_NAME


def _whole(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


class InstanceFile:
    """The lock file at `path`."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def read(self) -> Instance | None:
        """The app the lock names; None when there is no lock or it cannot be read as one
        (then it is no running app's, and a start replaces it)."""
        try:
            found = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(found, dict):
            return None
        port, pid, token = _whole(found.get("port")), _whole(found.get("pid")), found.get("token")
        if port is None or not 0 < port < 65536 or pid is None or pid <= 0:
            return None
        if not isinstance(token, str) or len(token) < MIN_TOKEN or not token.isascii():
            return None
        return Instance(port, pid, token)

    def age(self) -> float | None:
        """Seconds since the lock was written; None when there is none."""
        try:
            return max(0.0, time.time() - self.path.stat().st_mtime)
        except OSError:
            return None

    def write(self, instance: Instance) -> None:
        """Put `instance` in the lock, replacing what was there: written in full to a file
        of its own, made for the owner alone, then renamed over the lock. Raises OSError."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        partial = self.path.with_name(f"{self.path.name}.{secrets.token_hex(4)}.part")
        handle = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                json.dump(asdict(instance), stream)
            os.replace(partial, self.path)
        except OSError:
            with contextlib.suppress(OSError):
                partial.unlink()
            raise

    def remove(self, instance: Instance) -> None:
        """Take the lock away if it still is `instance`'s: a start that took this app for
        gone has put its own there, and that one stays."""
        found = self.read()
        if found is not None and found.token == instance.token:
            with contextlib.suppress(OSError):
                self.path.unlink()

    @contextlib.contextmanager
    def guard(self, *, wait: float) -> Iterator[bool]:
        """Held while a start reads the lock and writes its own, so two starts at once
        cannot both find none: an operating-system lock on a file of its own beside the
        lock, let go when the process ends. Yields False, holding nothing, when another
        start kept it for `wait` seconds or the file cannot be made."""
        with contextlib.ExitStack() as stack:
            try:
                held = stack.enter_context(
                    file_lock(self.path.with_name(self.path.name + GUARD_SUFFIX), wait=wait)
                )
            except OSError:
                held = False
            yield held


def process_runs(pid: int) -> bool:
    """Whether a process with this id runs now. It may be another program that got the id
    of an app that ended: the question to its server settles that."""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        return _runs_on_windows(pid)
    try:
        os.kill(pid, 0)  # signal 0: nothing is sent, only the look-up is made
    except ProcessLookupError:
        return False
    except OSError:  # PermissionError: it runs, as another user
        return True
    return True


def _runs_on_windows(pid: int) -> bool:
    """`os.kill(pid, 0)` would end the process on Windows; this asks for its exit code."""
    import ctypes
    from ctypes import wintypes

    query_limited, still_active, access_denied = 0x1000, 259, 5
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel.OpenProcess(query_limited, False, pid)
    if not handle:
        return ctypes.get_last_error() == access_denied  # type: ignore[attr-defined]
    try:
        code = wintypes.DWORD()
        if not kernel.GetExitCodeProcess(handle, ctypes.byref(code)):
            return True
        return code.value == still_active
    finally:
        kernel.CloseHandle(handle)
