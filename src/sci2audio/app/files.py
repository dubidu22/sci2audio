"""Writing the job's files so that no half-written file is ever left (the #69 rule).

Each file is written under a temporary name of its own (`.<name>.<pid>-<random>.partial`)
next to its target and renamed when complete, so two writers of the same file never share
a temporary file and the last rename wins (#778); on Windows, a replace refused while
another writer replaces the same file is tried again a few times (#828), and a rename
without `overwrite` refused there because the file exists is raised as FileExistsError, as
on POSIX (#850). On any error the partial files are removed. `write_texts` writes
all its files before it renames any, so a full disk leaves every earlier file as it was,
and without `overwrite` it puts either all of its files in place or none.
An existing file is only replaced with `overwrite=True`; without it, a file that appeared
at the target during the run is never replaced either. A run killed outright may leave a
partial file behind; the next write of that file removes it once its process is gone and
it is an hour old (`STALE_AFTER_SECONDS`). A job that names a note in its working folder
lists its partial files there before it writes them (`note_partials`), so the next run of
that folder, holding its lock, removes those of a process that is gone at any age
(`remove_noted_partials`, #1294).
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import secrets
import stat
import sys
import time
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path

PARTIALS_NOTE = "partials.json"
"""The note in a working folder that lists the partial files its jobs are writing (#1294)."""

STALE_AFTER_SECONDS = 3600
"""A partial file is swept only when it is older than this. A process id means something
only on its own machine and in its own PID namespace; in a folder shared with another
machine or a container, a live writer's file may name a process that looks gone here, and
a live writer finishes within seconds, so an hour old is a leftover."""

REPLACE_ATTEMPTS = 10
"""How often a replace (#828) or a no-overwrite rename (#850) refused with
`PermissionError` on Windows is tried in all. Windows refuses to replace or rename onto a
file while another writer is replacing the same file; that lasts a moment, so a later try
succeeds and its file is the last one in place."""

REPLACE_FIRST_PAUSE = 0.002
"""Seconds to wait before the second try; each later pause is twice the one before."""

REPLACE_MAX_PAUSE = 0.1
"""The longest pause between two tries, so a file another program holds open fails in
well under a second (all pauses together come to about 0.43 s)."""

_REPLACE_IS_RETRIED = sys.platform == "win32"
"""Whether a refused replace or no-overwrite rename is tried again (Windows only, #828,
#850). Elsewhere a refusal is a real permission problem and is raised at once."""

_IS_WINDOWS = sys.platform == "win32"
"""Windows has no hard links to rely on, and its rename refuses an existing target."""

# The calls the retry makes, looked up at call time so that tests patch them here only,
# never `os` or `time` for the whole process (#860).
_replace_once = os.replace
_rename_once = os.rename
_sleep = time.sleep


def partial_path(target: Path) -> Path:
    """A temporary name to write `target` under: new on every call, in the same folder, with
    the process id and a random part so that no two writes ever share one."""
    return target.with_name(f".{target.name}.{os.getpid():x}-{secrets.token_hex(4)}.partial")


def _process_is_gone(pid: int) -> bool:
    """True only if no process has this id; any doubt counts as "still there"."""
    try:
        if sys.platform == "win32":
            import ctypes

            access = 0x1000  # PROCESS_QUERY_LIMITED_INFORMATION
            handle = ctypes.windll.kernel32.OpenProcess(access, False, pid)  # type: ignore[attr-defined,unused-ignore]
            if not handle:
                return ctypes.GetLastError() == 87  # ERROR_INVALID_PARAMETER: no such process
            code = ctypes.c_ulong()
            known = ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))  # type: ignore[attr-defined,unused-ignore]
            ctypes.windll.kernel32.CloseHandle(handle)  # type: ignore[attr-defined,unused-ignore]
            return bool(known) and code.value != 259  # STILL_ACTIVE
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except (OSError, ValueError, OverflowError):
        return False
    return False


def _remove_left_behind(target: Path) -> None:
    """Remove the partial files that a run killed outright left for `target`: those named
    for a process that is gone and that are older than `STALE_AFTER_SECONDS`. Never one of
    this process (another thread may be writing), of a live process, or a young one."""
    pattern = re.compile(rf"\.{re.escape(target.name)}\.([0-9a-f]+)-[0-9a-f]{{8}}\.partial")
    with contextlib.suppress(OSError):
        for entry in os.scandir(target.parent):
            found = pattern.fullmatch(entry.name)
            if found is None:
                continue
            pid = int(found.group(1), 16)
            if pid == os.getpid():
                continue
            with contextlib.suppress(OSError):  # gone meanwhile, or not ours to remove
                old = time.time() - entry.stat().st_mtime > STALE_AFTER_SECONDS
                if old and _process_is_gone(pid):
                    os.unlink(entry.path)


_PARTIAL_NAME = re.compile(r"\..+\.([0-9a-f]+)-[0-9a-f]{8}\.partial", re.DOTALL)


def noted_partials(note: Path) -> list[str]:
    """The partial files `note` lists; none for a note that is missing or that this
    version cannot read."""
    try:
        data = json.loads(note.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, list) or not all(isinstance(name, str) for name in data):
        return []
    return list(data)


def note_partials(note: Path, partials: Iterable[Path]) -> None:
    """Add `partials` to `note`, keeping the names already there whose file still exists:
    a job that takes no lock notes too, and must not drop what a killed run noted."""
    earlier = [name for name in noted_partials(note) if os.path.lexists(name)]
    _put_note(note, list(dict.fromkeys([*earlier, *(str(path) for path in partials)])))


def _unnote(note: Path, partials: Iterable[Path]) -> None:
    """Take `partials`, written and renamed or removed, off `note`, with the names whose
    file is gone; a note left empty goes, so a run that ends leaves no note."""
    done = {str(path) for path in partials}
    left = [name for name in noted_partials(note) if name not in done and os.path.lexists(name)]
    _put_note(note, left)


def _put_note(note: Path, names: list[str]) -> None:
    """Replace `note` with `names`, or remove it when there are none. Not synced to disk,
    unlike the files it guards: a note lost to a crash of the machine leaves its partial
    files to the hour rule, and a half-written one reads as empty."""
    if not names:
        note.unlink(missing_ok=True)
        return
    partial = partial_path(note)
    try:
        partial.write_text(json.dumps(names, ensure_ascii=False) + "\n", encoding="utf-8")
        _replace(partial, note)
    except BaseException:
        with contextlib.suppress(OSError):
            partial.unlink(missing_ok=True)
        raise


def remove_noted_partials(note: Path) -> None:
    """Remove the partial files `note` lists whose process is gone, however young they are:
    the caller holds the lock of the working folder the note is in, so no run of it is
    writing them. Only a regular file named as `partial_path` names one is ever removed;
    one of this process (another thread may be writing) or of a live process stays noted.
    Never raises: a file left here still has the hour rule of `_remove_left_behind`."""
    names = noted_partials(note)
    if not names:
        return
    kept: list[str] = []
    for name in names:
        path = Path(name)
        found = _PARTIAL_NAME.fullmatch(path.name)
        if not path.is_absolute() or found is None:
            continue  # not a partial file: never touched, and no longer noted
        try:
            if not stat.S_ISREG(path.lstat().st_mode):
                continue
        except OSError:
            continue  # gone already
        pid = int(found.group(1), 16)
        if pid != os.getpid() and _process_is_gone(pid):
            with contextlib.suppress(OSError):
                path.unlink()
                continue
        kept.append(name)
    with contextlib.suppress(OSError):
        _put_note(note, kept)


def write_text_atomically(target: Path, text: str, *, overwrite: bool) -> None:
    """Write `text` (UTF-8, "\\n" line ends) to `target`, all of it or nothing."""
    write_texts({target: text}, overwrite=overwrite)


def write_bytes_atomically(target: Path, data: bytes, *, overwrite: bool) -> None:
    """Write `data` to `target`, all of it or nothing (as `write_texts`)."""
    _write_all({target: data}, overwrite=overwrite)


def write_texts(texts: Mapping[Path, str], *, overwrite: bool, note: Path | None = None) -> None:
    """Write each text to its file: all partial files first, then rename them in order.
    With `note`, the partial files are listed there first (`note_partials`); a note that
    cannot be written leaves them to the hour rule and stops nothing.

    Raises FileExistsError if a target exists and `overwrite` is false, OSError if writing
    fails. No partial file is left, and if writing (not renaming) fails no target changed.
    Without `overwrite` the set is all or nothing: if one rename fails (a target appeared
    during the run), the targets already renamed by this call are removed again; they did
    not exist before, so nothing of the person's is deleted. With `overwrite`, a rename
    that fails after earlier ones succeeded cannot be undone (the old files are gone); on
    one file system, after every file was written in full, that is not expected to happen.
    """
    _write_all(texts, overwrite=overwrite, note=note)


def _write_all(
    contents: Mapping[Path, str | bytes], *, overwrite: bool, note: Path | None = None
) -> None:
    for target in contents:
        _remove_left_behind(target)
    partials = {target: partial_path(target) for target in contents}
    if note is not None:
        with contextlib.suppress(OSError):
            note_partials(note, partials.values())
    committed: list[Path] = []
    try:
        for target, content in contents.items():
            _write_partial(partials[target], content)
        for target, partial in partials.items():
            _commit(partial, target, overwrite)
            committed.append(target)
    except BaseException:
        for partial in partials.values():
            with contextlib.suppress(OSError):
                partial.unlink(missing_ok=True)
        if not overwrite:
            for target in committed:
                with contextlib.suppress(OSError):
                    target.unlink(missing_ok=True)
        raise
    finally:
        if note is not None:
            with contextlib.suppress(OSError):
                _unnote(note, partials.values())


def _write_partial(partial: Path, content: str | bytes) -> None:
    if isinstance(content, bytes):
        with partial.open("wb") as binary:
            binary.write(content)
            binary.flush()
            os.fsync(binary.fileno())
    else:
        with partial.open("w", encoding="utf-8", newline="\n") as text:
            text.write(content)
            text.flush()
            os.fsync(text.fileno())


def _replace(partial: Path, target: Path) -> None:
    """`os.replace`, tried again on Windows while another writer replaces `target`."""
    _retry_refused(lambda: _replace_once(partial, target))


def delete_file(path: Path) -> None:
    """Delete `path`, tried again on Windows while something else has it open for a moment,
    such as a virus scanner or a player reading its next piece (#2407)."""
    _retry_refused(lambda: os.unlink(path))


def _rename_new(partial: Path, target: Path) -> None:
    """`os.rename` on Windows, which refuses an existing target. While another writer
    replaces `target`, Windows says access denied instead; with a file at the target that
    is the same answer as POSIX gives, so it is raised as FileExistsError (#850)."""

    def rename() -> None:
        try:
            _rename_once(partial, target)
        except PermissionError as refused:
            if os.path.lexists(target):
                raise FileExistsError(f"file appeared during the run: {target}") from refused
            raise

    _retry_refused(rename)


def _retry_refused(move: Callable[[], None]) -> None:
    """Run `move`; on Windows a `PermissionError` is tried again up to `REPLACE_ATTEMPTS`
    times in all (#828). Any other error, and every error elsewhere, is raised at once."""
    pause = REPLACE_FIRST_PAUSE
    for attempt in range(1, REPLACE_ATTEMPTS + 1):
        try:
            move()
        except PermissionError:
            if not _REPLACE_IS_RETRIED or attempt == REPLACE_ATTEMPTS:
                raise
        else:
            return
        _sleep(pause)
        pause = min(pause * 2, REPLACE_MAX_PAUSE)


def _commit(partial: Path, target: Path, overwrite: bool) -> None:
    if overwrite:
        _replace(partial, target)
    elif _IS_WINDOWS:
        _rename_new(partial, target)
    else:
        try:
            os.link(partial, target)  # refuses an existing target
        except FileExistsError:
            raise
        except OSError:  # no hard links here (FAT, some network drives): check, then rename
            if target.exists():
                raise FileExistsError(f"file appeared during the run: {target}") from None
            os.rename(partial, target)
        else:
            partial.unlink()


# ---- what a path is, never through a link ------------------------------------------------
# Shared by the project-folder move and the speech cache's marks (#531), so neither ever
# works through a link or a Windows junction.


def path_kind(path: Path) -> str | None:
    """ "folder", "file", "other" (a link, a junction, a device…) or None if absent."""
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(mode) or _is_junction(path):
        return "other"
    if stat.S_ISDIR(mode):
        return "folder"
    if stat.S_ISREG(mode):
        return "file"
    return "other"


def _is_junction(path: Path) -> bool:
    try:
        return path.is_junction()
    except OSError:
        return False


def real_folder(path: Path) -> bool:
    """A folder itself: not a link, not a junction, not a file, and there."""
    try:
        return path_kind(path) == "folder"
    except OSError:
        return False
