"""The audio job's chunk cache in the working folder (WI-02, D-155, D-156, D-158).

Every chunk is the voice's audio of one utterance, cached under a key of what decides the
sound: the text, the voice, the speed and the engine version (the span is not part of it,
so the same text twice in a job is spoken once), and the pace of spelled letters when it is
not the voice's own (#295: keys at letter speed 1.0 stay as they were). A chunk is
finished when its WAV file is complete: the voice writes `<name>.part` and renames it
(`voices.write_wav`), so a run killed outright leaves at most a `.part` file, which the
next run removes. Resuming is running the job again on the same working folder: every
finished chunk is used again.

The cache lives in the project folder in the user data folder, which backups include; it
can always be made again, so every job marks it for backup tools to skip (#531): a
`CACHEDIR.TAG` on every system, and on macOS the exclusion `tmutil addexclusion` sets.
"""

from __future__ import annotations

import contextlib
import ctypes
import functools
import hashlib
import json
import os
import plistlib
import shutil
import sys
import wave
from collections.abc import Callable
from pathlib import Path

from sci2audio.app.files import path_kind, real_folder, write_bytes_atomically
from sci2audio.app.lock import work_folder_lock

CHUNKS = "chunks"  # the cache's folder inside the working folder
KEY_FORMAT = 1  # bump when anything else starts to change the sound
_SAMPLE_WIDTH = 2  # 16-bit PCM (D-117)
CACHEDIR_TAG = "CACHEDIR.TAG"  # https://bford.info/cachedir/
CACHEDIR_TAG_TEXT = (
    b"Signature: 8a477f597d28d172789f06886806bc55\n"
    b"# This file is a cache directory tag created by sci2audio.\n"
    b"# The speech cache can be made again; backups need not keep it.\n"
    b"# For information about cache directory tags see https://bford.info/cachedir/\n"
)
# What `tmutil addexclusion` writes: a sticky exclusion that moves with the folder
_EXCLUDE_NAME = b"com.apple.metadata:com_apple_backup_excludeItem"
_EXCLUDE_VALUE = plistlib.dumps("com.apple.backupd", fmt=plistlib.FMT_BINARY)
_XATTR_NOFOLLOW = 0x0001  # <sys/xattr.h>: the attribute of a link itself, never its target


def chunk_key(
    text: str,
    voice: str,
    speed: float,
    engine: str,
    engine_version: str,
    *,
    letter_speed: float = 1.0,
) -> str:
    """The cache key of a chunk: SHA-256 (hex) of a canonical JSON of what decides its sound."""
    data: dict[str, object] = {
        "format": KEY_FORMAT,
        "engine": engine,
        "engine_version": engine_version,
        "voice": voice,
        "speed": float(speed),
        "text": text,
    }
    if letter_speed != 1.0:
        data["letter_speed"] = float(letter_speed)
    canonical = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def chunk_file(key: str) -> str:
    """The chunk's file relative to the working folder (an `AudioChunk.file`)."""
    return f"{CHUNKS}/{key[:2]}/{key}.wav"


def is_finished(path: Path) -> bool:
    """True if `path` is a complete 16-bit mono PCM WAV file (a finished chunk)."""
    try:
        with wave.open(str(path), "rb") as audio:
            if audio.getnchannels() != 1 or audio.getsampwidth() != _SAMPLE_WIDTH:
                return False
            if audio.getframerate() <= 0:
                return False
            frames = audio.getnframes()
            if frames == 0:
                return True
            audio.setpos(frames - 1)  # a file cut short has fewer bytes than its header says
            return len(audio.readframes(1)) == _SAMPLE_WIDTH
    except (OSError, EOFError, wave.Error):
        return False


def remove_partials(work: Path) -> int:
    """Remove the `.part` files a killed run left in the cache; return how many."""
    removed = 0
    folder = work / CHUNKS
    if not folder.is_dir():
        return 0
    for part in folder.glob("*/*.part"):
        with contextlib.suppress(OSError):
            part.unlink()
            removed += 1
    return removed


def mark_cache(work: Path) -> None:
    """Mark the chunk cache for backup tools to skip, if there is one.

    It never makes the folder, so `sci2audio clean` still finds no cache where no chunk was
    spoken. Never raises: a mark that cannot be set only means a backup keeps the cache.
    """
    folder = work / CHUNKS
    if not real_folder(folder):
        return  # nor through a link or a junction: the marks never reach outside the project
    with contextlib.suppress(OSError):
        _write_tag(folder)
    with contextlib.suppress(OSError):
        _exclude_from_time_machine(folder)


def _write_tag(folder: Path) -> None:
    """Put the tag in place by a rename, never by writing into the file there: that may be
    a link or have a second hard link."""
    tag = folder / CACHEDIR_TAG
    if path_kind(tag) == "file" and tag.read_bytes() == CACHEDIR_TAG_TEXT:
        return
    write_bytes_atomically(tag, CACHEDIR_TAG_TEXT, overwrite=True)


def _exclude_from_time_machine(folder: Path) -> None:
    """OSError if macOS refuses; nothing on other systems (Windows has no general mark)."""
    setxattr = _setxattr()
    if setxattr is None:
        return
    name = os.fsencode(folder)
    if _excluded(name):
        return  # set already: no metadata write per project on every start
    size = len(_EXCLUDE_VALUE)
    if setxattr(name, _EXCLUDE_NAME, _EXCLUDE_VALUE, size, 0, _XATTR_NOFOLLOW) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(folder))


def _excluded(name: bytes) -> bool:
    getxattr = _getxattr()
    if getxattr is None:
        return False
    buffer = ctypes.create_string_buffer(len(_EXCLUDE_VALUE) + 1)
    size = getxattr(name, _EXCLUDE_NAME, buffer, len(buffer), 0, _XATTR_NOFOLLOW)
    return buffer.raw[: max(size, 0)] == _EXCLUDE_VALUE


@functools.cache
def _setxattr() -> Callable[..., int] | None:
    """macOS's `setxattr(2)`; the standard library has `os.setxattr` on Linux only."""
    if sys.platform != "darwin":
        return None
    try:
        function = ctypes.CDLL(None, use_errno=True).setxattr
    except (OSError, AttributeError):
        return None
    function.argtypes = [
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_size_t,
        ctypes.c_uint32,
        ctypes.c_int,
    ]
    function.restype = ctypes.c_int
    return function


@functools.cache
def _getxattr() -> Callable[..., int] | None:
    """macOS's `getxattr(2)`, as `_setxattr`."""
    if sys.platform != "darwin":
        return None
    try:
        function = ctypes.CDLL(None, use_errno=True).getxattr
    except (OSError, AttributeError):
        return None
    function.argtypes = [
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_size_t,
        ctypes.c_uint32,
        ctypes.c_int,
    ]
    function.restype = ctypes.c_ssize_t
    return function


def cache_size(work: Path) -> int:
    """The bytes the spoken chunks take (0 when there are none); the tag does not count."""
    folder = work / CHUNKS
    if not folder.is_dir():
        return 0
    tag = folder / CACHEDIR_TAG
    total = 0
    for path in folder.rglob("*"):
        with contextlib.suppress(OSError):
            if path.is_file() and path != tag:
                total += path.stat().st_size
    return total


def clean_work_folder(work: Path) -> int:
    """Remove the chunk cache from a working folder; return the bytes freed.

    Only the `chunks` folder goes; the records (`audio.json`, `document.json`, `job.json`)
    and the lock file stay, so a finished job can still be listed and played. The next run
    speaks again. It holds the working folder's lock while it removes the cache, so it never
    removes chunks under a running job: JobBusyError while a job works on the folder (D-226).
    """
    if not work.is_dir():
        return 0  # nothing to clean; the lock would only create the folder
    with work_folder_lock(work):
        size = cache_size(work)
        shutil.rmtree(work / CHUNKS, ignore_errors=True)
        return size
