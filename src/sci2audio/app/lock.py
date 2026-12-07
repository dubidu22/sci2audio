"""One job per working folder, also across processes (D-161).

`work_folder_lock` holds an operating-system lock on `<work>/job.lock` while a job runs:
`fcntl.flock` on Linux and macOS, `msvcrt.locking` on Windows. The system releases it when
the process ends, even when it is killed, so a crashed job never leaves a stale lock. The
lock file itself stays; it holds nothing. Windows may take a moment to free the lock of a
killed process ("depends upon available system resources", msvcrt docs), so there a busy
lock is tried again for up to `WINDOWS_GRACE` seconds before the job is refused.

A job of several steps holds the lock once across all of them (`convert --with-script`,
#1294) and passes the `HeldFolder` to each step: a second lock on a new descriptor in the
same process would be refused. Whoever takes the lock first removes the partial files a
killed run of the folder noted (`PARTIALS_NOTE`, #1294).
"""

from __future__ import annotations

import contextlib
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import IO

from sci2audio.app.files import PARTIALS_NOTE, remove_noted_partials
from sci2audio.app.job import JobBusyError, JobError

LOCK_NAME = "job.lock"
WINDOWS_GRACE = 3.0  # seconds


def _try_lock(file: IO[bytes]) -> bool:
    if sys.platform == "win32":
        import msvcrt

        file.seek(0)
        try:
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    import fcntl

    try:
        fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:  # BlockingIOError: someone else holds it
        return False
    return True


def _lock_soon(file: IO[bytes]) -> bool:
    if _try_lock(file):
        return True
    if sys.platform != "win32":
        return False
    deadline = time.monotonic() + WINDOWS_GRACE
    while time.monotonic() < deadline:
        time.sleep(0.1)
        if _try_lock(file):
            return True
    return False


def _unlock(file: IO[bytes]) -> None:
    if sys.platform == "win32":
        import msvcrt

        file.seek(0)
        msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(file.fileno(), fcntl.LOCK_UN)


class HeldFolder:
    """The lock of the working folder `work` as `work_folder_lock` took it. Each block that
    holds it, the one that took it and every step given it, counts; it is let go when the
    last of them ends. A step still running in another thread when the block that took the
    lock ends, as the audio job after a second Ctrl-C (D-219), keeps it until it ends or
    the process does, as its own lock would have (#1294)."""

    def __init__(self, work: Path, file: IO[bytes]) -> None:
        self.work = work
        self._file = file
        self._users = 1
        self._guard = threading.Lock()

    def join(self, work: Path) -> bool:
        """Count one more block, if the lock is still held and is `work`'s."""
        with self._guard:
            if self._users == 0 or work != self.work:
                return False
            self._users += 1
            return True

    def leave(self) -> None:
        with self._guard:
            self._users -= 1
            if self._users:
                return
        with contextlib.suppress(OSError):
            _unlock(self._file)
        self._file.close()


@contextlib.contextmanager
def work_folder_lock(work: Path, held: HeldFolder | None = None) -> Iterator[HeldFolder]:
    """Hold the working folder's lock; JobBusyError if another job holds it. With `held`,
    the lock a caller holds for this folder, nothing is taken again. Once taken, the
    partial files a killed run of this folder noted are removed (#1294)."""
    if held is not None and held.join(work):
        try:
            yield held
        finally:
            held.leave()
        return
    try:
        work.mkdir(parents=True, exist_ok=True)
        file = (work / LOCK_NAME).open("a+b")
    except OSError as error:
        raise JobError(
            f"could not use the working folder {work.name}: {error.strerror or error}"
        ) from error
    try:
        locked = _lock_soon(file)
    except BaseException:
        file.close()
        raise
    if not locked:
        file.close()
        raise JobBusyError(
            "another sci2audio job is working on this file's working folder; "
            "wait until it has finished"
        )
    holding = HeldFolder(work, file)
    try:
        remove_noted_partials(work / PARTIALS_NOTE)
        yield holding
    finally:
        holding.leave()


class FolderLock:
    """The working folder's lock as `work_folder_lock` holds it, but one that can be let go
    before the block ends and taken again: the move to the project folders (D-748) holds
    it for the whole move and lets it go only right before a rename Windows refuses while
    a file in the folder is open. `acquire` raises JobBusyError or JobError as
    `work_folder_lock` does; `release` is safe to call more than once."""

    def __init__(self, work: Path) -> None:
        self.work = work
        self._file: IO[bytes] | None = None

    @property
    def held(self) -> bool:
        return self._file is not None

    def acquire(self) -> None:
        if self._file is not None:
            return
        try:
            file = (self.work / LOCK_NAME).open("a+b")
        except OSError as error:
            raise JobError(
                f"could not use the working folder {self.work.name}: {error.strerror or error}"
            ) from error
        if not _lock_soon(file):
            file.close()
            raise JobBusyError(
                "another sci2audio job is working on this file's working folder; "
                "wait until it has finished"
            )
        self._file = file

    def release(self) -> None:
        file, self._file = self._file, None
        if file is None:
            return
        with contextlib.suppress(OSError):
            _unlock(file)
        file.close()

    def __enter__(self) -> FolderLock:
        self.acquire()
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()


@contextlib.contextmanager
def file_lock(path: Path, *, wait: float) -> Iterator[bool]:
    """Hold the operating-system lock on the file `path` (made if missing), trying for up to
    `wait` seconds; yields False, holding nothing, when another process kept it that long.
    Used by the move to the project folders (D-748), so two processes never move at once."""
    path.parent.mkdir(parents=True, exist_ok=True)
    file = path.open("a+b")
    try:
        deadline = time.monotonic() + wait
        held = _try_lock(file)
        while not held and time.monotonic() < deadline:
            time.sleep(0.1)
            held = _try_lock(file)
        try:
            yield held
        finally:
            if held:
                with contextlib.suppress(OSError):
                    _unlock(file)
    finally:
        file.close()
