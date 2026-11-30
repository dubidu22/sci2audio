"""espeak-ng's data folder, checked before espeak-ng starts (#663).

Both voices start the espeak-ng that espeakng-loader ships: German pronounces through
misaki's `EspeakG2P`, and kokoro's English pipeline builds misaki's `EspeakFallback`.
espeak-ng copies its data folder into a fixed buffer (`path_home[N_PATH_HOME]` in
`speech.h`: 160 bytes on POSIX, 230 on Windows). A longer path is cut, espeak-ng falls back
to the folder baked in when the wheel was built, finds no `phontab` there and calls
`exit(1)`, which ends the whole process: the app's server mid-job, or pytest without a
summary. On Windows espeak-ng's `snprintf` is MSVC's `_snprintf`, which leaves a cut copy
without its terminating zero byte. The first copy is the folder plus `/espeak-ng-data`, so
from 215 bytes on Windows espeak-ng reads past its buffer: undefined. A missing or
unreadable `phontab` ends the process the same way. phonemizer hands espeak-ng the folder
as UTF-8 bytes, which espeak-ng checks with the narrow C API before it sets a UTF-8 locale:
Windows reads them in the ANSI code page, so a non-ASCII folder names another, missing one
there unless that code page is UTF-8 (#744). There the folder's 8.3 short path, where
Windows has one in ASCII, names the same folder in any code page, so espeak-ng gets that
(#755). `check_espeak_data` raises `ModelLoadError` for all of these before espeak-ng can.
"""

from __future__ import annotations

import codecs
import locale
import os
import sys
from pathlib import Path
from typing import Any

from sci2audio.voices.errors import ModelLoadError

# espeak-ng copies the folder plus "/espeak-ng-data" first, then the folder alone, into
# path_home[N_PATH_HOME]; POSIX snprintf cuts and terminates the first copy, so only the
# second must fit there, while MSVC's _snprintf leaves a copy that does not fit unterminated
ESPEAK_PATH_LIMIT = 230 - 1 - len("/espeak-ng-data") if sys.platform == "win32" else 159


def wheel_data_path() -> str:
    """The espeak-ng data folder misaki hands to espeak-ng: espeakng-loader's own."""
    # through misaki, which imports espeakng-loader: it is not a direct dependency
    import misaki.espeak

    return str(misaki.espeak.espeakng_loader.get_data_path())


def windows_ansi_encoding() -> str | None:
    """The code page Windows reads espeak-ng's narrow paths in; `None` where bytes are kept."""
    return locale.getencoding() if sys.platform == "win32" else None


def windows_short_path(path: str) -> str | None:
    """`path`'s 8.3 short path from Windows; `None` off Windows or where Windows gives none."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    # an own handle, so setting argtypes leaves ctypes.windll's shared one as it was
    get_short_path = ctypes.WinDLL("kernel32", use_last_error=True).GetShortPathNameW
    get_short_path.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    get_short_path.restype = wintypes.DWORD
    size = get_short_path(path, None, 0)
    if size == 0:
        return None
    buffer = ctypes.create_unicode_buffer(size)
    # a size past the buffer means the folder was renamed in between: no retry (#755)
    written = get_short_path(path, buffer, size)
    return buffer.value if 0 < written < size else None


def check_espeak_data(folder: str | Path | None = None) -> str:
    """The path espeak-ng can use for `folder` (default: the wheel's), or `ModelLoadError`.

    The path is resolved as phonemizer resolves it, and measured in bytes as espeak-ng
    copies it, after any swap to the short path, since that is the one espeak-ng copies.
    """
    path = Path(wheel_data_path() if folder is None else folder).resolve()
    handed = str(path)
    encoding = windows_ansi_encoding()
    if encoding is not None and not handed.isascii() and codecs.lookup(encoding).name != "utf-8":
        short = windows_short_path(handed)
        if short is None or not short.isascii():
            raise ModelLoadError(
                f"espeak-ng cannot use its data folder {path}: Windows reads its name in the "
                f"code page {encoding}, where a character outside ASCII names another folder, "
                "Windows gives it no short name in ASCII, and espeak-ng would end the program "
                "(#744); install or check out sci2audio in a folder whose path holds only "
                "ASCII characters"
            )
        handed = short
    size = len(os.fsencode(handed))
    if size > ESPEAK_PATH_LIMIT:
        # the user knows the folder by its long name; the short one explains the byte count
        named = str(path) if handed == str(path) else f"{path} (handed to espeak-ng as {handed})"
        raise ModelLoadError(
            f"espeak-ng cannot use its data folder {named}: the path is {size} bytes, "
            f"espeak-ng reads at most {ESPEAK_PATH_LIMIT} and would end the program (#663); "
            "install or check out sci2audio in a folder with a shorter path"
        )
    phontab = Path(handed) / "phontab"
    if not (phontab.is_file() and os.access(phontab, os.R_OK)):
        raise ModelLoadError(
            f"espeak-ng cannot read {phontab}; it would end the program (#663); reinstall sci2audio"
        )
    return handed


class _UnresolvedDataPath(property):
    """phonemizer's `EspeakWrapper.data_path`, minus the resolve for a folder set on it."""


def hand_espeak_data() -> None:
    """Check the wheel's data folder and hand espeak-ng the path `check_espeak_data` gives."""
    handed = check_espeak_data()
    # misaki hands espeak-ng the wheel's folder when it is first imported, so ours comes
    # after; phonemizer's wrapper through misaki, as it is not a direct dependency
    import misaki.espeak

    wrapper_class = misaki.espeak.EspeakWrapper
    wrapper_class.set_data_path(handed)
    if Path(handed).resolve() == Path(handed):
        return
    # phonemizer resolves the folder before espeak-ng gets it, and on Windows resolving a
    # short path expands it back to the long name espeak-ng cannot read (#755)
    resolving = wrapper_class.__dict__["data_path"]
    if isinstance(resolving, _UnresolvedDataPath):
        return

    def data_path(wrapper: Any) -> Any:
        if wrapper._ESPEAK_DATA_PATH:
            wrapper._data_path = Path(wrapper._ESPEAK_DATA_PATH)
            return wrapper._data_path
        return resolving.fget(wrapper)

    setattr(wrapper_class, "data_path", _UnresolvedDataPath(data_path))  # noqa: B010 - a property


def espeak_g2p(language: str) -> Any:
    """misaki's `EspeakG2P` for `language`, after `hand_espeak_data`."""
    hand_espeak_data()
    from misaki.espeak import EspeakG2P

    return EspeakG2P(language=language)
