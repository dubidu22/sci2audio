"""Where a key the person stored in Settings lives: the system keychain (#1689, ADR 0002).

The AI chooser takes its key from `ANTHROPIC_API_KEY`, else from the one entry this module
keeps in the operating system's keychain. An app started from the Finder sees no variable
of a shell profile, so the keychain is the way a desktop user gives the key once.

What the store depends on is fixed here, as in `claude.py`: the backend is the system's
own, named in `BACKENDS` and made directly, never found through keyring's entry points, its
`keyringrc.cfg` or `PYTHON_KEYRING_BACKEND`, and no property is taken from `KEYRING_PROPERTY_*`
variables. There is no plain-text backend. keyring is part of the extra `ai` and is
imported inside the methods, so sci2audio starts and runs without it; then no keychain is
usable.

The real store is made only at the program's entry points and opens the keychain only when
a method is called: nothing reads it at start, and nothing does for a person whose chooser
is off.
"""

from __future__ import annotations

import importlib
import sys
from typing import Any, Protocol

SERVICE = "sci2audio"
ENTRY = "ANTHROPIC_API_KEY"  # the entry's user name: the variable the key stands for
LONGEST = 512  # characters of a key Settings accepts

# the system's own keychain, as keyring's module and class
BACKENDS = {
    "darwin": ("keyring.backends.macOS", "Keyring"),
    "win32": ("keyring.backends.Windows", "WinVaultKeyring"),
    "linux": ("keyring.backends.SecretService", "Keyring"),
}
# properties set on the backend after it is made, so that nothing of the environment
# decides them: a macOS keychain file named in KEYCHAIN_PATH is not used
_FIXED: dict[str, dict[str, Any]] = {
    "darwin": {"keychain": None},
    "win32": {},
    "linux": {"appid": SERVICE},
}


class KeyStore(Protocol):
    """The one stored key. A store that cannot be reached raises; callers take that as no
    key and show none of the error's text, which could hold the system's message."""

    def get(self) -> str: ...  # the stored key, "" when none is stored

    def put(self, key: str) -> None: ...

    def remove(self) -> None: ...  # nothing stored is no error

    def usable(self) -> bool: ...  # this computer has a keychain the store can use


def accepted_key(text: str) -> str | None:
    """The key Settings stores for `text`: stripped, 1 to `LONGEST` characters of printable
    ASCII without spaces; None for anything else."""
    key = text.strip()
    if not 0 < len(key) <= LONGEST:
        return None
    if not all("!" <= character <= "~" for character in key):
        return None
    return key


def backend_of(platform: str) -> tuple[str, str] | None:
    """keyring's module and class of the system keychain on `platform` (a `sys.platform`
    value); None where there is none sci2audio uses."""
    for prefix, backend in BACKENDS.items():
        if platform.startswith(prefix):
            return backend
    return None


class SystemKeyStore:
    """The operating system's keychain: the macOS Keychain, the Windows Credential Manager
    or a Secret Service on Linux (GNOME Keyring, KWallet)."""

    def __init__(self, platform: str = sys.platform) -> None:
        self._platform = platform

    def __repr__(self) -> str:
        return f"SystemKeyStore(platform={self._platform!r})"

    def get(self) -> str:
        return self._open().get_password(SERVICE, ENTRY) or ""

    def put(self, key: str) -> None:
        self._open().set_password(SERVICE, ENTRY, key)

    def remove(self) -> None:
        backend = self._open()
        from keyring.errors import PasswordDeleteError

        try:
            backend.delete_password(SERVICE, ENTRY)
        except PasswordDeleteError:
            # each backend raises this for an entry that is not there, too
            if backend.get_password(SERVICE, ENTRY):
                raise

    def usable(self) -> bool:
        try:
            # keyring's own test: on Linux it asks D-Bus whether a Secret Service runs
            return bool(self._backend_class().viable)
        except Exception:
            return False

    def _backend_class(self) -> Any:
        found = backend_of(self._platform)
        if found is None:
            raise RuntimeError("no system keychain is known on this system")
        return _load(*found)

    def _open(self) -> Any:
        backend = self._backend_class()()
        vars(backend).clear()  # what the constructor took from KEYRING_PROPERTY_* variables
        prefix = next(each for each in _FIXED if self._platform.startswith(each))
        for name, value in _FIXED[prefix].items():
            setattr(backend, name, value)
        return backend


def _load(module: str, name: str) -> Any:
    """keyring's backend class: the one place that loads keyring and so can reach a
    keychain (the tests' guard replaces it)."""
    return getattr(importlib.import_module(module), name)
