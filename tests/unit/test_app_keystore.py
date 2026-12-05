"""The key a person stored in Settings (#1689, ADR 0002): what the store accepts, which
system keychain it uses, and how the AI chooser's source takes a key from the environment
first and from the store second, on every call.

No test opens a keychain of this computer: the store here is `MemoryKeys`, and the conftest
guard fails a test that reaches the real one.
"""

from __future__ import annotations

import logging

import pytest
from chooser_helpers import MemoryKeys

from sci2audio.app.claude import KEY_VARIABLE, ClaudeDecider, claude_source
from sci2audio.app.keystore import (
    BACKENDS,
    ENTRY,
    LONGEST,
    SERVICE,
    SystemKeyStore,
    accepted_key,
    backend_of,
)

KEY = "sk-ant-test-0123456789-stored-in-settings"
VARIABLE_KEY = "sk-ant-test-9876543210-from-the-variable"
TROUBLE = "SecKeychainItem failed: user interaction is not allowed (sk-ant-in-the-error)"


# --- what Settings accepts ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("given", "kept"),
    [
        (KEY, KEY),
        (f"  {KEY}\n", KEY),
        ("x", "x"),
        ("!" * LONGEST, "!" * LONGEST),
        ("~a-Z_0.9", "~a-Z_0.9"),
    ],
)
def test_a_key_of_printable_characters_is_accepted_stripped(given: str, kept: str) -> None:
    assert accepted_key(given) == kept


@pytest.mark.parametrize(
    "given",
    ["", "   ", "\n", "a" * (LONGEST + 1), "sk ant", "sk\tant", "sk-änt", "sk-ant\x00", "sk-​ant"],
)
def test_anything_else_is_refused(given: str) -> None:
    assert accepted_key(given) is None


# --- the system keychain ---------------------------------------------------------------------


def test_the_entry_is_named_once() -> None:
    assert (SERVICE, ENTRY) == ("sci2audio", KEY_VARIABLE)


@pytest.mark.parametrize(
    ("platform", "backend"),
    [
        ("darwin", ("keyring.backends.macOS", "Keyring")),
        ("win32", ("keyring.backends.Windows", "WinVaultKeyring")),
        ("linux", ("keyring.backends.SecretService", "Keyring")),
        ("freebsd14", None),
        ("cygwin", None),
    ],
)
def test_each_system_uses_its_own_keychain_and_no_other(
    platform: str, backend: tuple[str, str] | None
) -> None:
    assert backend_of(platform) == backend


def test_no_backend_is_a_file_or_found_by_keyrings_own_choice() -> None:
    for module, name in BACKENDS.values():
        assert module.startswith("keyring.backends.")
        assert not any(word in module for word in ("file", "alt", "null", "fail", "chainer"))
        assert name != "ChainerBackend"


def test_a_system_without_a_keychain_has_none_usable() -> None:
    assert SystemKeyStore("freebsd14").usable() is False


@pytest.mark.parametrize("platform", ["darwin", "win32", "linux"])
def test_what_the_environment_set_on_the_backend_is_replaced(
    monkeypatch: pytest.MonkeyPatch, platform: str
) -> None:
    """A backend's constructor takes properties from `KEYRING_PROPERTY_*` variables, and
    the macOS one a keychain file from `KEYCHAIN_PATH`: neither decides where the key goes."""

    class Backend:
        keychain = "/tmp/elsewhere.keychain"  # noqa: S108 - a name only, never opened

        def __init__(self) -> None:
            self.preferred_collection = "/org/freedesktop/secrets/collection/other"
            self.scheme = "KeePassXC"

    store = SystemKeyStore(platform)
    monkeypatch.setattr(store, "_backend_class", lambda: Backend)
    backend = store._open()
    assert "preferred_collection" not in vars(backend)
    assert "scheme" not in vars(backend)
    if platform == "darwin":
        assert backend.keychain is None
    if platform == "linux":
        assert backend.appid == SERVICE


def test_the_tests_never_reach_a_real_keychain() -> None:
    """The conftest guard: the real store may be made (the entry points make it), but any
    use of it fails the test, past every `except Exception` of the code under test."""
    store = SystemKeyStore("darwin")
    assert "darwin" in repr(store)
    for use in (store.get, lambda: store.put(KEY), store.remove, store.usable):
        with pytest.raises(pytest.fail.Exception):
            use()


# --- the source's key: the variable first, then the store ----------------------------------


def key_of(source: object, model: str = "claude-haiku-5-5") -> str:
    decider = source.make(model)  # type: ignore[attr-defined]
    assert isinstance(decider, ClaudeDecider)
    return decider._key


def test_the_variable_wins_and_the_store_is_not_looked_in() -> None:
    keys = MemoryKeys(KEY)
    source = claude_source({KEY_VARIABLE: f" {VARIABLE_KEY}\n"}, keys)
    assert source.available() is True
    assert source.missing is not None
    assert source.missing() == ""
    assert key_of(source) == VARIABLE_KEY
    assert keys.calls == []


@pytest.mark.parametrize("environ", [{}, {KEY_VARIABLE: ""}, {KEY_VARIABLE: "  \n"}])
def test_without_the_variable_the_stored_key_is_used(environ: dict[str, str]) -> None:
    source = claude_source(environ, MemoryKeys(KEY))
    assert source.available() is True
    assert key_of(source) == KEY


def test_with_neither_there_is_no_key() -> None:
    source = claude_source({}, MemoryKeys())
    assert source.available() is False
    assert source.missing is not None
    assert source.missing() == "key"
    no_store = claude_source({}, None).missing
    assert no_store is not None
    assert no_store() == "key"


def test_a_store_that_fails_is_no_key_and_its_words_show_nowhere(
    caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    keys = MemoryKeys(KEY, failing=TROUBLE)
    source = claude_source({}, keys)
    assert source.available() is False
    assert source.missing is not None
    assert source.missing() == "key"
    assert key_of(source) == ""
    assert keys.calls  # it was asked, and its failure was taken as no key
    out, err = capsys.readouterr()
    for seen in (out, err, caplog.text, repr(source), repr(source.make("m"))):
        assert TROUBLE not in seen
        assert "sk-ant-in-the-error" not in seen


def test_a_key_stored_after_the_source_was_made_is_seen() -> None:
    keys = MemoryKeys()
    source = claude_source({}, keys)
    assert source.missing is not None
    assert source.missing() == "key"
    keys.put(KEY)
    assert source.missing() == ""
    assert key_of(source) == KEY
    keys.remove()
    assert source.available() is False


def test_whether_the_variable_holds_a_key_is_told_without_the_store() -> None:
    keys = MemoryKeys(KEY)
    with_variable = claude_source({KEY_VARIABLE: VARIABLE_KEY}, keys)
    without = claude_source({KEY_VARIABLE: " "}, keys)
    assert with_variable.in_environment is not None
    assert without.in_environment is not None
    assert with_variable.in_environment() is True
    assert without.in_environment() is False
    assert keys.calls == []
