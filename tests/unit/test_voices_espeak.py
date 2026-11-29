"""espeak-ng's data folder: refused with an error where espeak-ng would exit the process (#663)."""

from __future__ import annotations

import codecs
import shutil
import subprocess
import sys
import warnings
from pathlib import Path

import pytest

from sci2audio.voices import ModelLoadError, espeak
from sci2audio.voices.espeak import (
    ESPEAK_PATH_LIMIT,
    check_espeak_data,
    hand_espeak_data,
    wheel_data_path,
    windows_ansi_encoding,
    windows_short_path,
)

SPEAK = (
    "import sys, misaki.espeak\n"
    "sys.stdout.reconfigure(encoding='utf-8')\n"  # Windows' console code page lacks IPA
    "from phonemizer.backend.espeak.wrapper import EspeakWrapper\n"
    "EspeakWrapper.set_data_path(sys.argv[1])\n"
    "g2p = misaki.espeak.EspeakG2P(language='de')\n"
    "print(g2p('Brücke')[0])\n"
    "print(g2p.backend._espeak._espeak.info()[1].decode())\n"  # the folder espeak-ng uses
)


def linked_data(base: Path, length: int) -> Path:
    """A folder `length` bytes long holding the wheel's espeak-ng data."""
    folder = base.resolve() / ("x" * (length - len(str(base.resolve()).encode()) - 1))
    if sys.platform == "win32":
        # Windows' stat gives a file symlink's own size, 0, and espeak-ng reads that many
        # bytes of phondata: a real copy, which fits MAX_PATH at the limit
        shutil.copytree(wheel_data_path(), folder)
    else:
        folder.mkdir()
        for entry in Path(wheel_data_path()).iterdir():
            (folder / entry.name).symlink_to(entry, target_is_directory=entry.is_dir())
    assert len(str(folder).encode()) == length
    return folder


def speak(data: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", "-c", SPEAK, str(data)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )


def test_espeak_exits_on_a_data_path_past_its_buffer(tmp_path: Path) -> None:
    """Pins espeak-ng's own behaviour, which `ESPEAK_PATH_LIMIT` mirrors.

    One byte past the limit, POSIX espeak-ng falls back to the wheel's build-time folder
    and exits. On Windows a copy that does not fit loses its terminating zero byte (MSVC's
    `_snprintf`), so past the limit espeak-ng reads past its buffer: undefined, nothing to
    pin.
    """
    (tmp_path / "at").mkdir()
    (tmp_path / "over").mkdir()
    at = linked_data(tmp_path / "at", ESPEAK_PATH_LIMIT)
    at_limit = speak(at)
    assert at_limit.returncode == 0, at_limit.stderr
    sounds, used = at_limit.stdout.splitlines()
    assert sounds == "bɾˈʏkə"  # noqa: RUF001 - IPA for "Brücke"
    assert Path(used) == at
    if sys.platform != "win32":
        past = speak(linked_data(tmp_path / "over", ESPEAK_PATH_LIMIT + 1))
        assert past.returncode == 1
        assert "phontab" in past.stderr
        assert past.stdout == ""  # the process ended before it could speak


def test_a_data_path_past_the_limit_is_refused_before_espeak_loads(tmp_path: Path) -> None:
    (tmp_path / "at").mkdir()
    (tmp_path / "over").mkdir()
    check_espeak_data(linked_data(tmp_path / "at", ESPEAK_PATH_LIMIT))
    over = linked_data(tmp_path / "over", ESPEAK_PATH_LIMIT + 1)
    with pytest.raises(ModelLoadError, match=rf"{ESPEAK_PATH_LIMIT + 1} bytes.*#663") as error:
        check_espeak_data(over)
    assert str(over) in str(error.value)


def test_a_non_ascii_path_is_measured_in_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # where espeak-ng reads the bytes as they are: under an ANSI code page the short path
    # is measured instead (#755), which the short path tests cover
    monkeypatch.setattr(espeak, "windows_ansi_encoding", lambda: None)
    base = tmp_path.resolve()
    # each "ü" is one character but two bytes: one more than half the room left goes past
    # the limit in bytes, whatever the parity of the base path's length
    folder = base / ("ü" * ((ESPEAK_PATH_LIMIT - len(str(base).encode())) // 2 + 1))
    folder.mkdir()
    (folder / "phontab").write_bytes(b"")
    assert len(str(folder)) <= ESPEAK_PATH_LIMIT < len(str(folder).encode())
    with pytest.raises(ModelLoadError, match=r"\d+ bytes.*#663"):
        check_espeak_data(folder)


def test_a_data_folder_without_phontab_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ModelLoadError, match=r"phontab.*#663"):
        check_espeak_data(tmp_path)


def test_the_wheels_data_folder_passes_the_check() -> None:
    assert (Path(wheel_data_path()) / "phontab").is_file()
    check_espeak_data()


def non_ascii_data(base: Path) -> Path:
    """The wheel's espeak-ng data in a folder below one named with a non-ASCII character."""
    folder = base.resolve() / "Jürgen" / "data"
    if sys.platform == "win32":
        shutil.copytree(wheel_data_path(), folder)  # file symlinks read as empty there
    else:
        folder.mkdir(parents=True)
        for entry in Path(wheel_data_path()).iterdir():
            (folder / entry.name).symlink_to(entry, target_is_directory=entry.is_dir())
    return folder


def test_espeak_on_a_non_ascii_data_folder(tmp_path: Path) -> None:
    """Pins espeak-ng's own behaviour, which the code page check mirrors (#744).

    phonemizer hands espeak-ng the folder as UTF-8 bytes. POSIX opens them as they are;
    Windows reads them in the ANSI code page, where they name another folder unless that
    code page is UTF-8: espeak-ng falls back to its build-time folder and exits.
    """
    folder = non_ascii_data(tmp_path)
    result = speak(folder)
    encoding = windows_ansi_encoding()
    if encoding is None or codecs.lookup(encoding).name == "utf-8":
        assert result.returncode == 0, result.stderr
        sounds, used = result.stdout.splitlines()
        assert sounds == "bɾˈʏkə"  # noqa: RUF001 - IPA for "Brücke"
        assert Path(used) == folder
    else:
        assert result.returncode == 1, (encoding, result.stdout, result.stderr)
        assert "phontab" in result.stderr
        assert result.stdout == ""  # the process ended before it could speak


def test_a_non_ascii_data_folder_is_refused_under_an_ansi_code_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path.resolve() / "Jürgen"
    folder.mkdir()
    (folder / "phontab").write_bytes(b"")
    monkeypatch.setattr(espeak, "windows_ansi_encoding", lambda: "cp1252")
    # 8.3 names turned off, or a short name that keeps the character (#755)
    for short in (None, str(folder)):
        monkeypatch.setattr(espeak, "windows_short_path", lambda path, s=short: s)
        with pytest.raises(ModelLoadError, match=r"cp1252.*#744") as error:
            check_espeak_data(folder)
        assert str(folder) in str(error.value)


def test_a_non_ascii_data_folder_passes_where_espeak_reads_utf8(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path.resolve() / "Jürgen"
    folder.mkdir()
    (folder / "phontab").write_bytes(b"")
    for encoding in (None, "utf-8", "cp65001"):
        monkeypatch.setattr(espeak, "windows_ansi_encoding", lambda e=encoding: e)
        check_espeak_data(folder)
    ascii_folder = tmp_path.resolve() / "Juergen"
    ascii_folder.mkdir()
    (ascii_folder / "phontab").write_bytes(b"")
    monkeypatch.setattr(espeak, "windows_ansi_encoding", lambda: "cp1252")
    check_espeak_data(ascii_folder)


def test_windows_ansi_encoding_is_set_on_windows_only() -> None:
    encoding = windows_ansi_encoding()
    if sys.platform == "win32":
        assert encoding is not None
        codecs.lookup(encoding)
    else:
        assert encoding is None


def phontab_folder(folder: Path) -> Path:
    folder.mkdir(parents=True)
    (folder / "phontab").write_bytes(b"")
    return folder


def test_a_non_ascii_data_folder_is_handed_as_its_ascii_short_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = phontab_folder(tmp_path.resolve() / "Jürgen")
    # not shaped like 8.3: Windows gives "Jürgen" a real short name, which would collide
    short = phontab_folder(tmp_path.resolve() / "short-ascii")
    monkeypatch.setattr(espeak, "windows_ansi_encoding", lambda: "cp1252")
    asked: list[str] = []
    monkeypatch.setattr(espeak, "windows_short_path", lambda path: asked.append(path) or str(short))
    assert check_espeak_data(folder) == str(short)
    assert asked == [str(folder)]


def test_no_short_path_is_asked_for_where_espeak_reads_the_name_as_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = phontab_folder(tmp_path.resolve() / "Jürgen")
    ascii_folder = phontab_folder(tmp_path.resolve() / "Juergen")

    def no_call(path: str) -> str:
        raise AssertionError(path)

    monkeypatch.setattr(espeak, "windows_short_path", no_call)
    for encoding in (None, "utf-8"):
        monkeypatch.setattr(espeak, "windows_ansi_encoding", lambda e=encoding: e)
        assert check_espeak_data(folder) == str(folder)
    monkeypatch.setattr(espeak, "windows_ansi_encoding", lambda: "cp1252")
    assert check_espeak_data(ascii_folder) == str(ascii_folder)


def test_the_length_limit_is_checked_on_the_short_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = tmp_path.resolve()
    long_folder = phontab_folder(base / ("ü" * ((ESPEAK_PATH_LIMIT - len(str(base))) // 2 + 1)))
    assert len(str(long_folder).encode()) > ESPEAK_PATH_LIMIT
    short = phontab_folder(base / "short")
    monkeypatch.setattr(espeak, "windows_ansi_encoding", lambda: "cp1252")
    monkeypatch.setattr(espeak, "windows_short_path", lambda path: str(short))
    assert check_espeak_data(long_folder) == str(short)
    (base / "over").mkdir()
    over = linked_data(base / "over", ESPEAK_PATH_LIMIT + 1)
    monkeypatch.setattr(espeak, "windows_short_path", lambda path: str(over))
    jurgen = phontab_folder(base / "Jürgen")
    with pytest.raises(ModelLoadError, match=rf"{ESPEAK_PATH_LIMIT + 1} bytes.*#663") as error:
        check_espeak_data(jurgen)
    assert f"{jurgen} (handed to espeak-ng as {over})" in str(error.value)


def test_windows_short_path_names_the_same_folder_on_windows_only(tmp_path: Path) -> None:
    short = windows_short_path(str(tmp_path.resolve()))
    if sys.platform == "win32":
        assert short is not None
        assert Path(short).samefile(tmp_path)
    else:
        assert short is None


def test_espeak_gets_the_handed_path_unresolved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """phonemizer resolves the folder, and on Windows resolving expands a short name back
    to the long one; a link stands in for the short name, or the real short name where
    Windows refuses the link (no Developer Mode)."""
    import misaki.espeak  # noqa: F401 - its import hands espeak-ng the wheel's folder
    from phonemizer.backend.espeak.wrapper import EspeakWrapper

    monkeypatch.setattr(EspeakWrapper, "_ESPEAK_DATA_PATH", EspeakWrapper._ESPEAK_DATA_PATH)
    monkeypatch.setattr(EspeakWrapper, "data_path", EspeakWrapper.__dict__["data_path"])
    wheel = Path(wheel_data_path()).resolve()
    link = tmp_path / "short"
    try:
        link.symlink_to(wheel, target_is_directory=True)
    except OSError:
        short = windows_short_path(str(wheel))
        if short is None or Path(short) == wheel:
            pytest.skip("no link and no short name for the wheel's folder here")
        link = Path(short)
    assert link.resolve() != link
    monkeypatch.setattr(espeak, "check_espeak_data", lambda folder=None: str(link))
    hand_espeak_data()
    wrapper = EspeakWrapper()
    assert wrapper.data_path == link
    assert wrapper._espeak.info()[1].decode() == str(link)


def test_espeak_keeps_the_resolved_wheel_folder_where_no_short_path_is_needed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import misaki.espeak  # noqa: F401 - its import hands espeak-ng the wheel's folder
    from phonemizer.backend.espeak.wrapper import EspeakWrapper

    monkeypatch.setattr(EspeakWrapper, "_ESPEAK_DATA_PATH", EspeakWrapper._ESPEAK_DATA_PATH)
    before = EspeakWrapper.__dict__["data_path"]
    hand_espeak_data()
    assert EspeakWrapper.__dict__["data_path"] is before
    assert EspeakWrapper().data_path == Path(wheel_data_path()).resolve()


SPEAK_THROUGH_CHECK = (
    "import sys\n"
    "sys.stdout.reconfigure(encoding='utf-8')\n"
    "from sci2audio.voices import espeak\n"
    "espeak.wheel_data_path = lambda: sys.argv[1]\n"
    "g2p = espeak.espeak_g2p('de')\n"
    "print(g2p('Brücke')[0])\n"
    "print(g2p.backend._espeak._espeak.info()[1].decode())\n"
)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' code page and 8.3 names (#755)")
def test_the_voice_speaks_below_a_non_ascii_folder_through_the_short_path(
    tmp_path: Path,
) -> None:
    encoding = windows_ansi_encoding()
    assert encoding is not None
    if codecs.lookup(encoding).name == "utf-8":
        # a runner image on UTF-8 needs no short path: shown as a skip, never a vacuous pass
        pytest.skip(f"the ANSI code page is {encoding}: espeak-ng reads the long name")
    folder = non_ascii_data(tmp_path)
    handed = check_espeak_data(folder)
    # the runner's code page for the #755 record: a warning reaches the CI log from an xdist
    # worker and from a passing test, where a print is captured and dropped
    warnings.warn(f"ANSI code page {encoding}; espeak-ng was handed {handed}", stacklevel=1)
    assert handed.isascii(), (encoding, handed)
    assert handed != str(folder)
    result = subprocess.run(
        [sys.executable, "-I", "-c", SPEAK_THROUGH_CHECK, str(folder)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, (encoding, result.stdout, result.stderr)
    sounds, used = result.stdout.splitlines()
    assert sounds == "bɾˈʏkə"  # noqa: RUF001 - IPA for "Brücke"
    assert used == handed
