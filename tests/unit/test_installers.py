"""The installers' build and smoke scripts and their pins (#215, #13, D-797, D-798). The
installers themselves are built and tested on three systems by installers.yml; these tests
keep the parts a reader of that workflow can miss."""

from __future__ import annotations

import importlib
import importlib.util
import json
import os
import plistlib
import re
import runpy
import shlex
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import ModuleType
from typing import Any, ClassVar

import pytest

import sci2audio
from sci2audio.app.keystore import backend_of
from sci2audio.web.startpage import StartPage

ROOT = Path(__file__).resolve().parents[2]
PACKAGING = ROOT / "packaging"
WORKFLOWS = ROOT / ".github" / "workflows"
INSTALLERS = (WORKFLOWS / "installers.yml").read_text(encoding="utf-8")
RELEASE = (WORKFLOWS / "release.yml").read_text(encoding="utf-8")


def load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        f"sci2audio_{name}", ROOT / "scripts" / f"{name}.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


build = load("build_installer")
smoke = load("installer_smoke")


def pins(path: Path) -> dict[str, str]:
    found = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            key, _, value = line.partition("=")
            found[key] = value
    return found


# ---- pins and the FFmpeg build ------------------------------------------------------------


@pytest.mark.parametrize("name", ["ffmpeg/sources.env", "tools.env"])
def test_every_download_is_pinned_by_its_sha256(name: str) -> None:
    found = pins(PACKAGING / name)
    urls = {key.removesuffix("_URL") for key in found if key.endswith("_URL")}
    assert urls
    for stem in urls:
        assert found[f"{stem}_URL"].startswith("https://"), stem
        assert re.fullmatch(r"[0-9a-f]{64}", found[f"{stem}_SHA256"]), stem


@pytest.mark.parametrize(
    ("stem", "hashed"),
    [
        ("ESPEAK_NG", "ESPEAK_NG_SHA256"),
        ("APPIMAGE_RUNTIME", "APPIMAGE_RUNTIME_SOURCE_SHA256"),  # tools.env pins its binary
        ("SQUASHFUSE", "SQUASHFUSE_SHA256"),
    ],
)
def test_each_source_from_git_is_a_pinned_commit_and_hash(stem: str, hashed: str) -> None:
    found = pins(PACKAGING / "ffmpeg" / "sources.env")
    assert found[f"{stem}_GIT"].startswith("https://github.com/"), stem
    assert re.fullmatch(r"[0-9a-f]{40}", found[f"{stem}_COMMIT"]), stem
    assert re.fullmatch(r"[0-9a-f]{64}", found[hashed]), stem


def test_the_sources_name_the_runtime_the_appimage_uses(tmp_path: Path) -> None:
    """The type-2 runtime's source is the release tools.env downloads the runtime of, and
    libfuse 3 and squashfuse come with it (#635)."""
    sources = pins(PACKAGING / "ffmpeg" / "sources.env")
    tools = pins(PACKAGING / "tools.env")
    assert sources["APPIMAGE_RUNTIME_VERSION"] in tools["APPIMAGE_RUNTIME_URL"]
    assert sources["LIBFUSE_URL"].endswith(f"fuse-{sources['LIBFUSE_VERSION']}.tar.xz")
    note = build.source_note("1.4.0", tmp_path)
    for named in ("type-2 runtime", "libfuse 3", "squashfuse", "LGPL-2.1", "BSD-2-Clause"):
        assert named in note
    third = (ROOT / "THIRD_PARTY_LICENSES.md").read_text(encoding="utf-8")
    assert "libfuse/libfuse) 3.15.0" in third
    assert "vasi/squashfuse) 0.5.2" in third


def test_the_bundled_ffmpeg_is_lgpl_audio_only_and_reaches_no_network() -> None:
    script = (PACKAGING / "ffmpeg" / "build.sh").read_text(encoding="utf-8")
    configure = script[script.index('cd "$work/ffmpeg-$FFMPEG_VERSION"') :]
    configure = configure[: configure.index("make -j")]
    for refused in ("--enable-gpl", "--enable-nonfree", "--enable-version3"):
        assert refused not in configure
    for needed in ("--disable-everything", "--disable-autodetect", "--disable-network"):
        assert needed in configure
    assert re.findall(r"--enable-protocol=(\S+)", configure) == ["file,pipe"]
    assert "--enable-libmp3lame" in configure
    # sci2audio's own formats (output/write.py, app/audio.py)
    encoders = ",".join(re.findall(r"--enable-encoder=(\S+)", configure)).split(",")
    muxers = ",".join(re.findall(r"--enable-muxer=(\S+)", configure)).split(",")
    assert {"libmp3lame", "aac", "wrapped_avframe"} <= set(encoders)
    assert {"mp3", "ipod", "null"} <= set(muxers)


# What the bundled ffmpeg needs to read each picture the app converts to a PNG cover
# (app/audio.py, #134): the fast tests that prove it run against this build only in the
# installers workflow, which an ordinary PR does not start, so the list is checked here too.
COVER_READERS = {
    ".gif": [("demuxer", "gif"), ("decoder", "gif")],
    # a still WebP and an animated one (VP8X with ANIM) each have their own demuxer and
    # decoder; extraction cuts the animation to its first frame, still an animated WebP
    ".webp": [
        ("demuxer", "image_webp_pipe"),
        ("decoder", "webp"),
        ("demuxer", "webp_anim"),
        ("decoder", "webp_anim"),
    ],
}


def test_the_bundled_ffmpeg_reads_every_cover_the_app_converts() -> None:
    from sci2audio.app import audio

    script = (PACKAGING / "ffmpeg" / "build.sh").read_text(encoding="utf-8")
    configure = script[script.index('cd "$work/ffmpeg-$FFMPEG_VERSION"') :]
    configure = configure[: configure.index("make -j")]

    def enabled(kind: str) -> set[str]:
        return set(",".join(re.findall(rf"--enable-{kind}=(\S+)", configure)).split(","))

    assert set(audio.CONVERTED_COVERS) == set(COVER_READERS)
    for suffix in audio.CONVERTED_COVERS:
        for kind, name in COVER_READERS[suffix]:
            assert name in enabled(kind), (suffix, kind, name)
    # and the PNG it writes, from a WebP's YUV pixels too
    assert "png" in enabled("encoder")
    assert "image2" in enabled("muxer")
    assert "scale" in enabled("filter")


def test_the_mac_app_asks_for_the_macos_its_libraries_were_built_for() -> None:
    """torch publishes macosx_14_0_arm64 wheels only (minos 14.0)."""
    spec = (PACKAGING / "sci2audio.spec").read_text(encoding="utf-8")
    assert '"LSMinimumSystemVersion": "14.0"' in spec
    for doc in ("CHANGELOG.md", "docs/installing.md"):
        assert "macOS 14 (Sonoma) or newer" in (ROOT / doc).read_text(encoding="utf-8"), doc


def test_the_spec_leaves_imageio_ffmpegs_program_out_and_brings_its_own() -> None:
    spec = (PACKAGING / "sci2audio.spec").read_text(encoding="utf-8")
    assert 'DROPPED = "imageio_ffmpeg/binaries"' in spec
    assert spec.count("without_imageio_ffmpeg(found.") == 2  # binaries and datas
    assert 'binaries.append((str(FFMPEG), "ffmpeg"))' in spec
    assert 'datas.append((str(LICENSES), "licenses"))' in spec


# ---- the archives are checked by their SHA-256 ----------------------------------------------

SOURCES = ("ffmpeg", "lame", "espeak", "runtime", "fuse", "squashfuse")
BASH = shutil.which("bash")
needs_bash = pytest.mark.skipif(
    sys.platform == "win32" or BASH is None, reason="the scripts run in bash"
)


def bash(script: Path, *args: Path | str) -> subprocess.CompletedProcess[str]:
    command = [str(BASH), str(script), *(str(a) for a in args)]
    return subprocess.run(command, capture_output=True, text=True, check=False)


def sha(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


def fake_sources(tmp_path: Path) -> tuple[Path, Path, dict[str, Path]]:
    """The two scripts beside a sources.env that pins small stand-in archives (no network:
    every archive is already in the downloads folder)."""
    here = tmp_path / "ffmpeg"
    here.mkdir()
    for script in ("build.sh", "sources_archive.sh"):
        shutil.copy2(PACKAGING / "ffmpeg" / script, here / script)
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    files = {
        "ffmpeg": downloads / "ffmpeg-1.tar.xz",
        "lame": downloads / "lame-2.tar.gz",
        "espeak": downloads / "espeak-ng-3.tar",
        "runtime": downloads / "type2-runtime-4.tar",
        "fuse": downloads / "fuse-5.tar.xz",
        "squashfuse": downloads / "squashfuse-6.tar",
    }
    for name, path in files.items():
        path.write_bytes(f"the {name} archive".encode())
    git = "https://example.invalid/never.git"
    commit = "0" * 40
    (here / "sources.env").write_text(
        "\n".join(
            [
                "FFMPEG_VERSION=1", "FFMPEG_URL=https://example.invalid/f",
                f"FFMPEG_SHA256={sha(files['ffmpeg'])}",
                "LAME_VERSION=2", "LAME_URL=https://example.invalid/l",
                f"LAME_SHA256={sha(files['lame'])}",
                "ESPEAK_NG_VERSION=3", f"ESPEAK_NG_GIT={git}", f"ESPEAK_NG_COMMIT={commit}",
                f"ESPEAK_NG_SHA256={sha(files['espeak'])}",
                "APPIMAGE_RUNTIME_VERSION=4", f"APPIMAGE_RUNTIME_GIT={git}",
                f"APPIMAGE_RUNTIME_COMMIT={commit}",
                f"APPIMAGE_RUNTIME_SOURCE_SHA256={sha(files['runtime'])}",
                "LIBFUSE_VERSION=5", "LIBFUSE_URL=https://example.invalid/u",
                f"LIBFUSE_SHA256={sha(files['fuse'])}",
                "SQUASHFUSE_VERSION=6", f"SQUASHFUSE_GIT={git}", f"SQUASHFUSE_COMMIT={commit}",
                f"SQUASHFUSE_SHA256={sha(files['squashfuse'])}",
            ]
        )
        + "\n",
        encoding="utf-8",
    )  # fmt: skip
    return here, downloads, files


@needs_bash
def test_the_sources_archive_holds_every_pinned_archive(tmp_path: Path) -> None:
    here, downloads, files = fake_sources(tmp_path)
    done = bash(here / "sources_archive.sh", "1.4.0", downloads, tmp_path / "out")
    assert done.returncode == 0, done.stderr
    import tarfile

    with tarfile.open(tmp_path / "out" / "sci2audio-1.4.0-sources.tar") as archive:
        names = {Path(n).name for n in archive.getnames()}
        readme = archive.extractfile("sci2audio-1.4.0-sources/README.txt").read().decode()  # type: ignore[union-attr]
    assert {p.name for p in files.values()} | {"build.sh", "sources.env", "README.txt"} <= names
    for path in files.values():
        assert path.name in readme
    for named in ("type-2 runtime", "libfuse 5", "squashfuse 6", "LGPL-2.1-only", "BSD-2-Clause"):
        assert named in readme


@needs_bash
@pytest.mark.parametrize("tampered", SOURCES)
def test_the_sources_archive_refuses_an_archive_whose_hash_differs(
    tmp_path: Path, tampered: str
) -> None:
    here, downloads, files = fake_sources(tmp_path)
    files[tampered].write_bytes(b"something else")
    done = bash(here / "sources_archive.sh", "1.4.0", downloads, tmp_path / "out")
    assert done.returncode == 1
    assert re.search(
        rf"{re.escape(files[tampered].name)}: SHA-256 [0-9a-f]{{64}}, expected", done.stderr
    )
    assert not (tmp_path / "out" / "sci2audio-1.4.0-sources.tar").exists()


@needs_bash
@pytest.mark.parametrize("tampered", ["ffmpeg", "lame"])
def test_the_ffmpeg_build_refuses_an_archive_whose_hash_differs(
    tmp_path: Path, tampered: str
) -> None:
    here, downloads, files = fake_sources(tmp_path)
    files[tampered].write_bytes(b"something else")
    done = bash(here / "build.sh", downloads, tmp_path / "out")
    assert done.returncode == 1
    assert re.search(
        rf"{re.escape(files[tampered].name)}: SHA-256 [0-9a-f]{{64}}, expected", done.stderr
    )


# FFmpeg's configure as far as build.sh meets it: it keeps the options it was given and,
# as the real one does (its "did not match anything" warning), warns at the end of its
# output about an --enable-<kind>= option none of whose names it knows, the names in
# STUB_UNKNOWN; it writes its options to STUB_OPTIONS and a Makefile that installs a
# stand-in program.
STUB_CONFIGURE = r"""#!/bin/sh
printf '%s\n' "$@" > "$STUB_OPTIONS"
warnings='WARNING: pkg-config not found, library detection may fail.\n'
prefix=
for opt; do
  case "$opt" in
    --prefix=*) prefix=${opt#--prefix=} ;;
    --enable-*=*)
      known=no
      for name in $(echo "${opt#*=}" | tr , ' '); do
        case " $STUB_UNKNOWN " in *" $name "*) ;; *) known=yes ;; esac
      done
      if [ $known = no ]; then
        warnings="${warnings}WARNING: Option $opt did not match anything\n"
      fi
      ;;
  esac
done
printf 'install prefix            %s\nLicense: LGPL version 2.1 or later\n' "$prefix"
printf 'all:\n\t@:\ninstall:\n\tmkdir -p "%s/bin"\n\tcp program "%s/bin/ffmpeg"\n' \
  "$prefix" "$prefix" > Makefile
printf "\n$warnings"
"""
needs_make = pytest.mark.skipif(shutil.which("make") is None, reason="the build runs make")


def stub_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, unknown: str = ""
) -> tuple[Path, Path]:
    """build.sh beside FFmpeg and LAME archives whose configure and make do only what
    build.sh reads back (no compiler, no network); configure knows no name in UNKNOWN."""
    import tarfile

    monkeypatch.setenv("STUB_UNKNOWN", unknown)
    monkeypatch.setenv("STUB_OPTIONS", str(tmp_path / "options"))
    here, downloads, files = fake_sources(tmp_path)
    trees = {
        "ffmpeg": ("ffmpeg-1", "w:xz", {
            "configure": STUB_CONFIGURE,
            "program": "#!/bin/sh\necho 'ffmpeg version 1'\n",
            "COPYING.LGPLv2.1": "LGPL", "LICENSE.md": "FFmpeg",
        }),
        "lame": ("lame-2", "w:gz", {
            "configure": "#!/bin/sh\n", "Makefile": "all:\n\t@:\ninstall:\n\t@:\n",
            "COPYING": "LGPL",
        }),
    }  # fmt: skip
    env = (here / "sources.env").read_text(encoding="utf-8")
    for key, (top, mode, members) in trees.items():
        tree = tmp_path / "trees" / top
        tree.mkdir(parents=True)
        for name, text in members.items():
            (tree / name).write_text(text, encoding="utf-8")
            (tree / name).chmod(0o755)
        old = sha(files[key])
        with tarfile.open(files[key], mode) as archive:
            archive.add(tree, arcname=top)
        env = env.replace(old, sha(files[key]))
    (here / "sources.env").write_text(env, encoding="utf-8")
    return here, downloads


def components(options: list[str]) -> list[tuple[str, str]]:
    """Every (kind, name) the --enable-<kind>=a,b options name, in order."""
    found = []
    for kind, names in re.findall(r"--enable-([a-z]+)=(\S+)", " ".join(options)):
        found += [(kind, name) for name in names.split(",")]
    return found


@needs_bash
@needs_make
@pytest.mark.parametrize(
    ("listed", "misspelled", "named"),
    [
        # a wrong name among right ones: configure is silent while another name of it matches
        ("--enable-demuxer=gif,", "--enable-demuxer=gifx,gif,", "--enable-demuxer=gifx"),
        ("--enable-filter=aresample,", "--enable-filter=aresampel,", "--enable-filter=aresampel"),
        ("--enable-muxer=mp3,ipod,null", "--enable-muxer=mp3,ipodd,null", "--enable-muxer=ipodd"),
        # a wrong name alone: configure warned, and the build went on
        ("--enable-encoder=png ", "--enable-encoder=pngx ", "--enable-encoder=pngx"),
    ],
)
def test_the_ffmpeg_build_stops_on_a_component_name_configure_does_not_know(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, listed: str, misspelled: str, named: str
) -> None:
    """Configure only warns about a name it does not know, and the build went on without
    it (#1431)."""
    here, downloads = stub_build(tmp_path, monkeypatch, unknown=named.partition("=")[2])
    script = (here / "build.sh").read_text(encoding="utf-8")
    assert script.count(listed) == 1
    (here / "build.sh").write_text(script.replace(listed, misspelled), encoding="utf-8")
    done = bash(here / "build.sh", downloads, tmp_path / "out")
    assert done.returncode == 1
    assert named in done.stderr
    assert "did not match anything" in done.stderr
    assert not (tmp_path / "out" / "ffmpeg").exists()


@needs_bash
@needs_make
def test_the_ffmpeg_build_goes_on_past_configures_other_warnings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    here, downloads = stub_build(tmp_path, monkeypatch)
    done = bash(here / "build.sh", downloads, tmp_path / "out")
    assert done.returncode == 0, done.stderr
    assert "WARNING: pkg-config not found" in done.stdout
    assert (tmp_path / "out" / "ffmpeg").exists()
    assert (tmp_path / "out" / "licenses" / "FFmpeg-configuration.txt").exists()


@needs_bash
@needs_make
def test_the_ffmpeg_build_gives_configure_each_component_name_on_its_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Configure warns about an option only when none of its names match, so a list would
    hide one wrong name; the components built stay those build.sh lists."""
    here, downloads = stub_build(tmp_path, monkeypatch)
    done = bash(here / "build.sh", downloads, tmp_path / "out")
    assert done.returncode == 0, done.stderr
    given = (tmp_path / "options").read_text(encoding="utf-8").splitlines()
    script = (PACKAGING / "ffmpeg" / "build.sh").read_text(encoding="utf-8")
    configure = script[script.index('cd "$work/ffmpeg-$FFMPEG_VERSION"') :]
    listed = components(configure[: configure.index("make -j")].split())
    assert len(listed) > 50
    assert sorted(components(given)) == sorted(listed)
    assert all("," not in o for o in given if o.startswith("--enable-"))
    for kept in ("--disable-everything", "--disable-network", "--enable-libmp3lame"):
        assert kept in given


@pytest.mark.parametrize(
    ("entry", "module"), [("app", "sci2audio.web.window"), ("cli", "sci2audio.cli")]
)
def test_a_frozen_program_uses_the_bundles_ffmpeg(
    entry: str, module: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = importlib.import_module(module)
    monkeypatch.setattr(target, "main", lambda: 0)
    monkeypatch.setenv("IMAGEIO_FFMPEG_EXE", "/somewhere/else/ffmpeg")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    with pytest.raises(SystemExit) as ended:
        runpy.run_path(str(PACKAGING / f"{entry}.py"), run_name="__main__")
    assert ended.value.code == 0
    program = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    assert Path(os.environ["IMAGEIO_FFMPEG_EXE"]) == tmp_path / "ffmpeg" / program


def test_a_program_run_from_source_keeps_its_ffmpeg(monkeypatch: pytest.MonkeyPatch) -> None:
    from sci2audio import cli

    monkeypatch.setattr(cli, "main", lambda: 0)
    monkeypatch.setenv("IMAGEIO_FFMPEG_EXE", "/my/ffmpeg")
    monkeypatch.delattr(sys, "frozen", raising=False)
    with pytest.raises(SystemExit):
        runpy.run_path(str(PACKAGING / "cli.py"), run_name="__main__")
    assert os.environ["IMAGEIO_FFMPEG_EXE"] == "/my/ffmpeg"


# ---- build_installer ----------------------------------------------------------------------


def test_the_version_is_the_packages() -> None:
    assert build.package_version() == sci2audio.__version__


@pytest.mark.parametrize(
    ("platform", "name"),
    [
        ("darwin", "sci2audio-1.4.0-macos-arm64.dmg"),
        ("win32", "sci2audio-1.4.0-windows-x64-setup.exe"),
        ("linux", "sci2audio-1.4.0-linux-x86_64.AppImage"),
    ],
)
def test_each_system_gets_its_installers_name(platform: str, name: str) -> None:
    assert build.installer_name("1.4.0", build.system_of(platform)) == name
    assert name in RELEASE.replace("$version", "1.4.0")  # the release checks each is there


def test_no_installer_for_another_system() -> None:
    with pytest.raises(SystemExit):
        build.system_of("freebsd14")


JITER = {
    "macos": "jiter.cpython-312-darwin.so",
    "windows": "jiter.cp312-win_amd64.pyd",
    "linux": "jiter.cpython-312-x86_64-linux-gnu.so",
}


def frozen(folder: Path, system: str, *, imageio: bool = False, ai: bool = True) -> Path:
    suffix = ".exe" if system == "windows" else ""
    internal = folder / "_internal"
    for program in ("sci2audio", "sci2audio-app"):
        (folder / f"{program}{suffix}").parent.mkdir(parents=True, exist_ok=True)
        (folder / f"{program}{suffix}").write_bytes(b"x")
    (internal / "ffmpeg").mkdir(parents=True)
    (internal / "ffmpeg" / build.ffmpeg_name(system)).write_bytes(b"x")
    (internal / "licenses").mkdir()
    for name in (
        "LICENSE", "THIRD_PARTY_LICENSES.md", "SOURCE.txt", "python-packages.txt",
        *build.vendored_licences(system),
    ):  # fmt: skip
        (internal / "licenses" / name).write_text("x", encoding="utf-8")
    if imageio:
        (internal / "imageio_ffmpeg" / "binaries").mkdir(parents=True)
        (internal / "imageio_ffmpeg" / "binaries" / "ffmpeg-linux-x86_64-v9.0.2").write_bytes(b"x")
    if ai:
        (internal / "jiter").mkdir()
        (internal / "jiter" / JITER[system]).write_bytes(b"x")
    return folder


@pytest.fixture(autouse=True)
def _archives_hold_the_keychain(monkeypatch: pytest.MonkeyPatch) -> None:
    """The programs of a made-up frozen folder are no archives: what PyInstaller put into
    each is told here, with the system keychain's backend in it (#1689)."""
    every = {name for names in build.KEYCHAIN_MODULES.values() for name in names}
    monkeypatch.setattr(build, "frozen_modules", lambda program: every | {"sci2audio.cli"})


@pytest.mark.parametrize("system", ["macos", "windows", "linux"])
def test_a_complete_frozen_folder_passes(tmp_path: Path, system: str) -> None:
    assert build.check_bundle(frozen(tmp_path / "sci2audio", system), system) == []


@pytest.mark.parametrize("system", ["macos", "windows", "linux"])
def test_a_frozen_folder_without_the_ai_choosers_client_library_fails(
    tmp_path: Path, system: str
) -> None:
    """The library's Python files are inside the program's archive; its JSON reader's
    compiled module is the one file of it the folder shows (#1677)."""
    folder = frozen(tmp_path / "sci2audio", system, ai=False)
    problem = "the AI chooser's client library is missing (no compiled module in jiter/)"
    assert build.check_bundle(folder, system) == [problem]
    (folder / "_internal" / "jiter").mkdir()
    (folder / "_internal" / "jiter" / "py.typed").write_bytes(b"")
    assert build.check_bundle(folder, system) == [problem]


@pytest.mark.parametrize("system", ["macos", "windows", "linux"])
def test_a_program_without_the_systems_keychain_fails_the_build(
    tmp_path: Path, system: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The key stored in Settings needs keyring's backend of the system and what it
    reaches the keychain through; keyring imports them by name, inside a function (#1689)."""
    folder = frozen(tmp_path / "sci2audio", system)
    needed = build.KEYCHAIN_MODULES[system]
    other = next(s for s in build.KEYCHAIN_MODULES if s != system)
    held = {"sci2audio.cli", *needed[1:], *build.KEYCHAIN_MODULES[other]}
    monkeypatch.setattr(build, "frozen_modules", lambda program: held)
    suffix = ".exe" if system == "windows" else ""
    assert build.check_bundle(folder, system) == [
        f"{program}{suffix} lacks the system keychain's backend: {needed[0]} (#1689)"
        for program in ("sci2audio", "sci2audio-app")
    ]


def test_a_program_whose_archive_cannot_be_read_fails_the_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unreadable(program: Path) -> set[str]:
        raise ValueError("Could not find COOKIE magic pattern!")

    monkeypatch.setattr(build, "frozen_modules", unreadable)
    folder = frozen(tmp_path / "sci2audio", "linux")
    assert build.check_bundle(folder, "linux") == [
        f"{program} has no archive PyInstaller could read (#1689)"
        for program in ("sci2audio", "sci2audio-app")
    ]


@pytest.mark.parametrize("platform", ["darwin", "win32", "linux"])
def test_the_bundle_check_asks_for_the_backend_the_key_store_uses(platform: str) -> None:
    found = backend_of(platform)
    assert found is not None
    assert found[0] == build.KEYCHAIN_MODULES[build.system_of(platform)][0]


def test_the_installers_are_built_with_the_window_and_the_ai_extra() -> None:
    """What PyInstaller freezes is what this environment holds: no other list names the
    packages (#1677)."""
    syncs = [line.strip() for line in INSTALLERS.splitlines() if "--group installer" in line]
    assert syncs == ["run: uv sync --locked --no-dev --extra window --extra ai --group installer"]
    assert syncs[0].removeprefix("run: ") in (build.__doc__ or "")


def test_imageio_ffmpegs_program_in_the_folder_fails_the_build(tmp_path: Path) -> None:
    folder = frozen(tmp_path / "sci2audio", "linux", imageio=True)
    assert build.check_bundle(folder, "linux") == [
        "imageio-ffmpeg's own ffmpeg is in the bundle (D-798)"
    ]


@pytest.mark.parametrize("system", ["macos", "windows", "linux"])
def test_torchs_test_programs_fail_the_build(tmp_path: Path, system: str) -> None:
    folder = frozen(tmp_path / "sci2audio", system)
    tools = folder / "_internal" / "torch" / "bin"
    tools.mkdir(parents=True)
    (tools / "torch_shm_manager").write_bytes(b"x")
    assert build.check_bundle(folder, system) == []
    (tools / "protoc").write_bytes(b"x")
    (tools / "test_api").write_bytes(b"x")
    assert build.check_bundle(folder, system) == [
        "torch/bin holds torch's test programs: protoc, test_api (#635 F2)"
    ]


@pytest.mark.parametrize(
    ("system", "needed"), [("linux", True), ("macos", True), ("windows", False)]
)
def test_torch_keeps_the_one_program_it_needs_at_import(
    tmp_path: Path, system: str, needed: bool
) -> None:
    folder = frozen(tmp_path / "sci2audio", system)
    (folder / "_internal" / "torch").mkdir()
    problem = "torch/bin/torch_shm_manager is missing: torch needs it at import"
    assert build.check_bundle(folder, system) == ([problem] if needed else [])


def test_a_large_file_twice_in_the_bundle_fails_the_build(tmp_path: Path) -> None:
    folder = frozen(tmp_path / "sci2audio", "linux")
    library = os.urandom(build.DUPLICATE_SIZE)
    (folder / "_internal" / "torch" / "lib").mkdir(parents=True)
    (folder / "_internal" / "torch" / "bin").mkdir()
    (folder / "_internal" / "torch" / "bin" / "torch_shm_manager").write_bytes(b"x")
    (folder / "_internal" / "torch" / "lib" / "libc10.so").write_bytes(library)
    (folder / "_internal" / "libc10.so").write_bytes(library)
    assert build.check_bundle(folder, "linux") == [
        "_internal/libc10.so and _internal/torch/lib/libc10.so are the same file of 1 MB (#635 F2)"
    ]


def test_only_large_files_with_the_same_bytes_are_duplicates(tmp_path: Path) -> None:
    same = os.urandom(2000)
    (tmp_path / "a").write_bytes(same)
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / "a").write_bytes(same)
    (tmp_path / "c").write_bytes(os.urandom(2000))  # the same size, other bytes
    (tmp_path / "small").write_bytes(b"x" * 10)
    (tmp_path / "small2").write_bytes(b"x" * 10)  # the same bytes, too small to count
    assert build.duplicates(tmp_path, least=1000) == [(2000, ["a", "b/a"])]
    assert build.duplicates(tmp_path, least=2001) == []
    if sys.platform != "win32":
        (tmp_path / "link").symlink_to(tmp_path / "c")  # a link is not a second copy
        assert build.duplicates(tmp_path, least=1000) == [(2000, ["a", "b/a"])]


def spec_function(name: str) -> object:
    """A function of packaging/sci2audio.spec, run without PyInstaller."""
    import ast

    source = (PACKAGING / "sci2audio.spec").read_text(encoding="utf-8")
    tree = ast.parse(source)
    keep = [
        node
        for node in tree.body
        if (isinstance(node, ast.FunctionDef) and node.name in (name, "library_home"))
        or (
            isinstance(node, ast.Assign)
            and all(isinstance(t, ast.Name) and t.id.startswith("TORCH_") for t in node.targets)
        )
    ]
    space: dict[str, object] = {"os": os, "Path": Path, "sys": sys}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "sci2audio.spec", "exec"), space)  # noqa: S102
    return space[name]


@pytest.mark.parametrize(
    ("dest", "home"),
    [
        ("torch/lib/libc10.so", True),
        ("numpy.libs/libscipy_openblas64_.dll", True),  # auditwheel, delvewheel
        ("sklearn/.dylibs/libomp.dylib", True),  # delocate
        ("libc10.so", False),
        ("torch/_C.so", False),
        ("numpy/core/_multiarray_umath.so", False),
    ],
)
def test_the_spec_knows_where_packages_keep_their_libraries(dest: str, home: bool) -> None:
    assert spec_function("library_home")(str(Path(dest))) is home  # type: ignore[operator]


def test_the_spec_keeps_one_copy_of_torchs_libraries_and_leaves_torch_bin_out(
    tmp_path: Path,
) -> None:
    lib = tmp_path / "torch" / "lib"
    lib.mkdir(parents=True)
    for name in ("libc10.so", "libtorch_cpu.so"):
        (lib / name).write_bytes(b"x")
    other = tmp_path / "libssl.so"
    other.write_bytes(b"x")
    blas = tmp_path / "numpy.libs" / "libscipy_openblas64_-ed4f.dll"
    blas.parent.mkdir()
    blas.write_bytes(b"x")
    binaries = [
        ("libc10.so", str(lib / "libc10.so"), "BINARY"),  # the analysis's copy at the top
        ("libssl.so", str(other), "BINARY"),  # in no package's library folder: stays
        (blas.name, str(blas), "BINARY"),  # numpy.libs's copy at the top (Windows)
        (str(Path("numpy.libs") / blas.name), str(blas), "BINARY"),
        (str(Path("torch/bin/protoc")), str(tmp_path / "protoc"), "BINARY"),
    ]
    datas = [
        (str(Path("torch/lib/libc10.so")), str(lib / "libc10.so"), "DATA"),
        (str(Path("torch/lib/libtorch_cpu.so")), str(lib / "libtorch_cpu.so"), "DATA"),
        (str(Path("torch/bin/test_api")), str(tmp_path / "test_api"), "DATA"),
        (str(Path("torch/bin/torch_shm_manager")), str(tmp_path / "shm"), "DATA"),
    ]
    one_copy = spec_function("one_copy")
    everything = binaries + datas
    assert one_copy(binaries, everything, top_level=True) == [binaries[1], binaries[3]]  # type: ignore[operator]
    # macOS: every binary's @rpath is the top of the folder; only torch/bin goes
    assert one_copy(binaries, everything, top_level=False) == binaries[:4]  # type: ignore[operator]
    assert one_copy(datas, everything, top_level=True) == [datas[0], datas[1], datas[3]]  # type: ignore[operator]
    spec = (PACKAGING / "sci2audio.spec").read_text(encoding="utf-8")
    assert "found.binaries = one_copy(without_imageio_ffmpeg(found.binaries), everything)" in spec
    assert "found.datas = one_copy(without_imageio_ffmpeg(found.datas), everything)" in spec


class Step:
    """A stand-in for one of PyInstaller's build steps (Analysis, PYZ, EXE, COLLECT,
    BUNDLE): it keeps what the spec gave it."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        self.args = args
        self.kwargs = kwargs
        self.binaries: list[object] = []
        self.datas: list[object] = []
        self.pure: list[object] = []
        self.scripts: list[object] = []


def run_spec(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    platform: str,
    collected: list[str] | None = None,
) -> dict[str, object]:
    """packaging/sci2audio.spec as PyInstaller runs it on `platform`, without PyInstaller;
    `collected` takes the names of the packages it asks for whole."""
    hooks = ModuleType("PyInstaller.utils.hooks")

    def collect_all(package: str) -> object:
        if collected is not None:
            collected.append(package)
        raise ImportError(package)

    setattr(hooks, "collect_all", collect_all)  # noqa: B010
    setattr(hooks, "copy_metadata", lambda package: [])  # noqa: B010
    for name in ("PyInstaller", "PyInstaller.utils"):
        monkeypatch.setitem(sys.modules, name, ModuleType(name))
    monkeypatch.setitem(sys.modules, "PyInstaller.utils.hooks", hooks)
    monkeypatch.setenv("SCI2AUDIO_VERSION", "1.4.0")
    monkeypatch.setenv("SCI2AUDIO_FFMPEG", str(tmp_path / "ffmpeg"))
    monkeypatch.setenv("SCI2AUDIO_LICENSES", str(tmp_path / "licenses"))
    monkeypatch.setattr(sys, "platform", platform)
    space: dict[str, object] = {"SPECPATH": str(PACKAGING), "__name__": "sci2audio_spec"}
    space.update(dict.fromkeys(("Analysis", "PYZ", "EXE", "COLLECT", "BUNDLE"), Step))
    source = (PACKAGING / "sci2audio.spec").read_text(encoding="utf-8")
    exec(compile(source, "sci2audio.spec", "exec"), space)  # noqa: S102
    return space


def test_the_frozen_app_holds_the_file_kernels_reads_at_its_import(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """transformers imports kernels, which opens a JSON file beside its code as it is
    imported: without the file the installed app has no voice (#2630)."""
    found = importlib.util.find_spec("kernels")
    assert found is not None
    assert found.origin is not None
    assert (Path(found.origin).parent / "_internals" / "python_depends.json").is_file()
    collected: list[str] = []
    run_spec(monkeypatch, tmp_path, "linux", collected)
    assert "kernels" in collected


def test_the_mac_app_bundle_starts_the_app_not_the_command_line(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """PyInstaller names the first program of the folder unless the spec says (#716): 1.4.0
    started the command line, which quit at once, and was declared background-only
    because the folder took `console` from the command line."""
    bundle = run_spec(monkeypatch, tmp_path, "darwin")["app"]
    assert isinstance(bundle, Step)
    info = bundle.kwargs["info_plist"]
    assert isinstance(info, dict)
    assert info["CFBundleExecutable"] == "sci2audio-app"
    assert info["LSBackgroundOnly"] is False
    (folder,) = bundle.args
    assert isinstance(folder, Step)
    programs = [part.kwargs["name"] for part in folder.args if isinstance(part, Step)]
    assert sorted(programs) == ["sci2audio", "sci2audio-app"]  # the command line stays


def test_the_mac_app_is_a_choice_in_open_with_for_its_four_types_never_their_default(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Finder lists the app under "Open with" for PDF, EPUB, Markdown and text files and
    hands it the file as an Apple Event (#1728); which app opens a type by default stays the
    person's choice (LSHandlerRank Alternate)."""
    bundle = run_spec(monkeypatch, tmp_path, "darwin")["app"]
    assert isinstance(bundle, Step)
    info = bundle.kwargs["info_plist"]
    assert isinstance(info, dict)
    types = info["CFBundleDocumentTypes"]
    found = sorted(kind for entry in types for kind in entry["LSItemContentTypes"])
    # Markdown as plain text, not by its own type: claimed by its own type, even as an
    # Alternate, the app became the default for .md files on a Mac whose editor claims
    # them as plain text (Launch Services prefers the closer type over the rank)
    assert found == ["com.adobe.pdf", "org.idpf.epub-container", "public.plain-text"]
    for entry in types:
        assert entry["LSHandlerRank"] == "Alternate"
        assert entry["CFBundleTypeRole"] == "Viewer"  # it reads the file, never writes it
        assert entry["CFBundleTypeName"]
    # Markdown's type, imported, so that a .md file is plain text where macOS does not
    # declare the type itself; a type the system declares wins over it
    (markdown,) = info["UTImportedTypeDeclarations"]
    assert markdown["UTTypeIdentifier"] == "net.daringfireball.markdown"
    assert markdown["UTTypeConformsTo"] == ["public.plain-text"]
    tags = markdown["UTTypeTagSpecification"]
    assert tags["public.filename-extension"] == ["md", "markdown"]


def mac_app(tmp_path: Path, **info: object) -> Path:
    """A built sci2audio.app as far as `check_app` looks at it."""
    app = tmp_path / "sci2audio.app"
    programs = app / "Contents" / "MacOS"
    programs.mkdir(parents=True)
    for program in ("sci2audio-app", "sci2audio"):
        (programs / program).write_bytes(b"x")
    plist = {"CFBundleExecutable": "sci2audio-app", "CFBundleIdentifier": "io.github.x", **info}
    (app / "Contents" / "Info.plist").write_bytes(plistlib.dumps(plist))
    return app


def test_a_built_mac_app_with_the_app_as_main_program_passes(tmp_path: Path) -> None:
    assert build.check_app(mac_app(tmp_path)) == []
    assert build.check_app(mac_app(tmp_path / "b", LSBackgroundOnly=False)) == []


def test_a_built_mac_app_that_starts_the_command_line_fails_the_build(tmp_path: Path) -> None:
    assert build.check_app(mac_app(tmp_path, CFBundleExecutable="sci2audio")) == [
        "the app bundle starts 'sci2audio', not sci2audio-app (#716)"
    ]


def test_a_built_mac_app_declared_background_only_fails_the_build(tmp_path: Path) -> None:
    assert build.check_app(mac_app(tmp_path, LSBackgroundOnly=True)) == [
        "the app bundle is declared background-only (LSBackgroundOnly, #716)"
    ]


def test_a_built_mac_app_without_the_command_line_fails_the_build(tmp_path: Path) -> None:
    app = mac_app(tmp_path)
    (app / "Contents" / "MacOS" / "sci2audio").unlink()
    assert build.check_app(app) == ["Contents/MacOS/sci2audio is missing"]


def test_a_missing_ffmpeg_licence_or_program_fails_the_build(tmp_path: Path) -> None:
    folder = frozen(tmp_path / "sci2audio", "windows")
    (folder / "_internal" / "ffmpeg" / "ffmpeg.exe").unlink()
    (folder / "_internal" / "licenses" / "SOURCE.txt").unlink()
    (folder / "sci2audio-app.exe").unlink()
    assert build.check_bundle(folder, "windows") == [
        "the audio-only ffmpeg is missing (ffmpeg/)",
        "licenses/SOURCE.txt is missing",
        "sci2audio-app.exe is missing",
    ]


@pytest.mark.parametrize(
    ("system", "missing"),
    [
        ("linux", "espeakng-loader-LICENSE"),
        ("macos", "espeakng-loader-LICENSE"),
        ("windows", "espeakng-loader-LICENSE"),
        ("windows", "clr-loader-LICENSE"),
        ("windows", "winpthreads-COPYING"),
    ],
)
def test_a_bundle_without_a_vendored_licence_text_fails(
    tmp_path: Path, system: str, missing: str
) -> None:
    folder = frozen(tmp_path / "sci2audio", system)
    (folder / "_internal" / "licenses" / missing).unlink()
    assert build.check_bundle(folder, system) == [f"licenses/{missing} is missing"]


def test_the_windows_only_licence_texts_are_not_asked_for_elsewhere() -> None:
    assert build.vendored_licences("linux") == ["espeakng-loader-LICENSE"]
    assert build.vendored_licences("macos") == ["espeakng-loader-LICENSE"]
    assert set(build.vendored_licences("windows")) == {
        "espeakng-loader-LICENSE", "clr-loader-LICENSE", "winpthreads-COPYING",
    }  # fmt: skip


def test_the_vendored_licence_texts_are_the_projects_own() -> None:
    folder = PACKAGING / "licenses"
    readme = (folder / "README.md").read_text(encoding="utf-8")
    for name in build.vendored_licences("windows"):
        text = (folder / name).read_text(encoding="utf-8")
        assert "Permission is hereby granted, free of charge" in text, name  # MIT
        assert f"`{name}`" in readme  # with where it was taken from
    assert "Benedikt Reinartz" in (folder / "clr-loader-LICENSE").read_text(encoding="utf-8")
    assert "thewh1teagle" in (folder / "espeakng-loader-LICENSE").read_text(encoding="utf-8")
    winpthreads = (folder / "winpthreads-COPYING").read_text(encoding="utf-8")
    assert "mingw-w64 project" in winpthreads
    assert "Lockless Inc." in winpthreads  # the BSD-3-Clause part
    assert readme.count("https://github.com/") == 3


def test_the_licences_folder_holds_every_text_and_refuses_what_ci_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ffmpeg = tmp_path / "ffmpeg"
    (ffmpeg / "licenses").mkdir(parents=True)
    (ffmpeg / "licenses" / "FFmpeg-COPYING.LGPLv2.1").write_text("LGPL", encoding="utf-8")
    python = tmp_path / "Python-LICENSE.txt"
    python.write_text("PSF", encoding="utf-8")
    monkeypatch.setattr(build, "python_licence", lambda: python)
    commands: list[list[str]] = []
    monkeypatch.setattr(build.subprocess, "run", lambda command, **kwargs: commands.append(command))
    dest = tmp_path / "licenses"
    build.licences(dest, ffmpeg, "1.4.0", "windows")
    names = {p.name for p in dest.iterdir()}
    assert {
        "LICENSE", "THIRD_PARTY_LICENSES.md", "Python-LICENSE.txt", "SOURCE.txt",
        "FFmpeg-COPYING.LGPLv2.1", *build.vendored_licences("windows"),
    } <= names  # fmt: skip
    [command] = commands
    assert command[1:3] == ["-m", "piplicenses"]
    assert f"--fail-on={build.REFUSED}" in command
    assert f"--output-file={dest / 'python-packages.txt'}" in command


def test_the_source_note_names_the_release_files_and_ffmpegs_configuration(tmp_path: Path) -> None:
    (tmp_path / "FFmpeg-configuration.txt").write_text("  --disable-network\n", encoding="utf-8")
    note = build.source_note("1.4.0", tmp_path)
    assert "https://github.com/dubidu22/sci2audio/releases/tag/v1.4.0" in note
    assert "sci2audio-1.4.0.tar.gz" in note
    assert "sci2audio-1.4.0-sources.tar" in note
    assert "LGPL-2.1-or-later" in note
    assert "GPL-3.0-or-later" in note
    assert note.rstrip().endswith("--disable-network")


def test_pythons_licence_is_found_or_the_build_stops(tmp_path: Path) -> None:
    short = f"python{sys.version_info[0]}.{sys.version_info[1]}"
    with pytest.raises(SystemExit):
        build.python_licence(tmp_path)
    (tmp_path / "lib" / short).mkdir(parents=True)
    (tmp_path / "lib" / short / "LICENSE.txt").write_text("PSF", encoding="utf-8")
    assert build.python_licence(tmp_path) == tmp_path / "lib" / short / "LICENSE.txt"
    (tmp_path / "LICENSE.txt").write_text("PSF", encoding="utf-8")  # Windows
    assert build.python_licence(tmp_path) == tmp_path / "LICENSE.txt"


@pytest.mark.skipif(sys.platform == "win32", reason="symbolic links and modes as on Linux")
def test_the_appimage_folder_holds_apprun_the_desktop_file_and_the_icon(tmp_path: Path) -> None:
    folder = frozen(tmp_path / "dist" / "sci2audio", "linux")
    app = build.appdir(folder, tmp_path / "AppDir")
    assert (app / "AppRun").stat().st_mode & 0o111
    assert (app / "sci2audio" / "sci2audio-app").is_file()
    assert (app / ".DirIcon").resolve() == (app / "sci2audio.png").resolve()
    desktop = (app / "sci2audio.desktop").read_text(encoding="utf-8")
    assert "Icon=sci2audio\n" in desktop
    assert "Terminal=false" in desktop
    run = (app / "AppRun").read_text(encoding="utf-8")
    assert 'exec "$here/sci2audio/sci2audio-app"' in run  # no arguments: the app
    assert 'exec "$here/sci2audio/sci2audio" "$@"' in run  # arguments: the command line


def test_inno_setup_is_the_7_x_release_its_pin_names_and_has_its_licence_row() -> None:
    """Inno Setup 7's 64-bit edition (#1094): the one its publisher recommends, and the one
    whose compiler drops LZMAUseSeparateProcess, so the script no longer sets it."""
    tools = pins(PACKAGING / "tools.env")
    version = tools["INNO_SETUP_VERSION"]
    assert int(version.split(".")[0]) >= 7
    tag = "is-" + version.replace(".", "_")
    assert tools["INNO_SETUP_URL"] == (
        f"https://github.com/jrsoftware/issrc/releases/download/{tag}/innosetup-{version}-x64.exe"
    )
    third = (ROOT / "THIRD_PARTY_LICENSES.md").read_text(encoding="utf-8")
    row = next(line for line in third.splitlines() if line.startswith("| [Inno Setup]("))
    assert f"[Inno Setup](https://jrsoftware.org/isinfo.php) {version} " in row
    script = (PACKAGING / "windows" / "sci2audio.iss").read_text(encoding="utf-8")
    assert "LZMAUseSeparateProcess" not in script


def test_a_warning_of_inno_setups_compiler_stops_the_windows_build(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """ISCC writes each warning to standard error as "Warning: ..." and still makes setup.exe;
    the build refuses it, so a directive a new Inno Setup no longer reads is seen (#1094)."""
    said: list[str] = []

    def compiled(*args: str | Path) -> str:
        said.append(str(args[0]))
        return said_back

    monkeypatch.setattr(build, "run_stderr", compiled)
    out = tmp_path / "sci2audio-1.4.0-windows-setup.exe"
    said_back = "Preprocessing\n"
    build.windows_setup(tmp_path / "dist", out, "1.4.0", Path("ISCC.exe"))
    assert said == ["ISCC.exe"]
    said_back = (
        'Warning: The [Setup] section directive "LZMAUseSeparateProcess" is obsolete and '
        "ignored in this version of Inno Setup.\n"
    )
    with pytest.raises(SystemExit, match="LZMAUseSeparateProcess"):
        build.windows_setup(tmp_path / "dist", out, "1.4.0", Path("ISCC.exe"))


def test_nfpm_is_the_release_its_pin_names_and_has_its_licence_row() -> None:
    tools = pins(PACKAGING / "tools.env")
    version = tools["NFPM_VERSION"]
    assert tools["NFPM_URL"] == (
        "https://github.com/goreleaser/nfpm/releases/download/"
        f"v{version}/nfpm_{version}_Linux_x86_64.tar.gz"
    )
    third = (ROOT / "THIRD_PARTY_LICENSES.md").read_text(encoding="utf-8")
    row = next(line for line in third.splitlines() if "goreleaser/nfpm" in line)
    assert f"nFPM](https://github.com/goreleaser/nfpm) {version}" in row
    assert "| MIT |" in row


def test_the_linux_packages_have_their_systems_names() -> None:
    names = build.package_names("1.4.0")
    assert names == {"deb": "sci2audio_1.4.0_amd64.deb", "rpm": "sci2audio-1.4.0-1.x86_64.rpm"}
    release = RELEASE.replace("${version}", "1.4.0").replace("$version", "1.4.0")
    for name in names.values():
        assert name in release  # the release checks each is there


def package_contents(tmp_path: Path) -> dict[str, dict[str, object]]:
    config = json.loads(build.nfpm_config("1.4.0", tmp_path / "dist" / "sci2audio"))
    return {entry["dst"]: entry for entry in config["contents"]}


def test_the_packages_install_the_frozen_folder_under_opt_with_a_link_on_the_path(
    tmp_path: Path,
) -> None:
    contents = package_contents(tmp_path)
    assert set(contents) == {
        "/opt/sci2audio",
        "/opt/sci2audio/sci2audio",
        "/opt/sci2audio/AppRun",
        "/usr/bin/sci2audio",
        "/usr/share/applications/sci2audio.desktop",
        "/usr/share/icons/hicolor/512x512/apps/sci2audio.png",
    }
    # rpm removes only the folders a package owns, and nFPM lets the package own the tree's
    # folders but not their parent: without this entry `rpm -e` left /opt/sci2audio behind
    assert contents["/opt/sci2audio"] == {"dst": "/opt/sci2audio", "type": "dir"}
    folder = contents["/opt/sci2audio/sci2audio"]
    assert folder["type"] == "tree"  # the folder the AppImage holds, not a second build
    assert folder["src"] == str(tmp_path / "dist" / "sci2audio")
    start = contents["/opt/sci2audio/AppRun"]
    assert start["src"] == str(PACKAGING / "linux" / "AppRun")  # the AppImage's own start
    assert start["file_info"] == {"mode": 0o755}
    link = contents["/usr/bin/sci2audio"]
    assert (link["type"], link["src"]) == ("symlink", "/opt/sci2audio/AppRun")
    desktop = contents["/usr/share/applications/sci2audio.desktop"]
    assert desktop["src"] == str(PACKAGING / "linux" / "sci2audio.desktop")
    # the desktop entry starts what the link names, and shows the installed icon
    entry = (PACKAGING / "linux" / "sci2audio.desktop").read_text(encoding="utf-8")
    # the program the link names, given "Open with"'s files the AppImage's way (#640)
    assert "Exec=sci2audio --open %F\n" in entry
    assert "Icon=sci2audio\n" in entry
    icon = contents["/usr/share/icons/hicolor/512x512/apps/sci2audio.png"]
    assert icon["src"] == str(PACKAGING / "icons" / "sci2audio.png")
    assert Path(str(icon["src"])).read_bytes()[16:24] == (512).to_bytes(4, "big") * 2


def test_the_packages_run_no_script_and_ask_for_no_other_package(tmp_path: Path) -> None:
    """Nothing runs at install or removal, so nothing can reach the network then (#643); the
    frozen folder brings what it needs, as in the AppImage."""
    config = json.loads(build.nfpm_config("1.4.0", tmp_path))
    assert set(config) == {
        "name", "arch", "platform", "version", "version_schema", "release", "section",
        "maintainer", "description", "homepage", "license", "contents",
    }  # fmt: skip
    assert (config["name"], config["arch"], config["platform"]) == ("sci2audio", "amd64", "linux")
    assert (config["version"], config["version_schema"]) == ("1.4.0", "none")  # as it is
    assert config["license"] == "GPL-3.0-or-later"
    assert "@" not in config["maintainer"]  # no person's address in a package


def test_both_packages_are_made_by_nfpm_from_one_configuration(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ran: list[tuple[str, ...]] = []

    def made(*args: str | Path, env: dict[str, str] | None = None) -> None:
        ran.append(tuple(str(a) for a in args))
        Path(str(args[-1])).write_bytes(b"package")

    monkeypatch.setattr(build, "run", made)
    out = tmp_path / "out"
    out.mkdir()
    files = build.linux_packages(
        tmp_path / "dist" / "sci2audio", tmp_path / "work", out, "1.4.0", Path("nfpm")
    )
    config = tmp_path / "work" / "nfpm.yaml"
    assert json.loads(config.read_text(encoding="utf-8"))["version"] == "1.4.0"
    assert [path.name for path in files] == [
        "sci2audio_1.4.0_amd64.deb",
        "sci2audio-1.4.0-1.x86_64.rpm",
    ]
    assert ran == [
        ("nfpm", "package", "--config", str(config), "--packager", kind, "--target", str(path))
        for kind, path in zip(("deb", "rpm"), files, strict=True)
    ]


def test_every_file_made_gets_its_checksum_beside_it(tmp_path: Path) -> None:
    made = tmp_path / "sci2audio_1.4.0_amd64.deb"
    made.write_bytes(b"package")
    build.write_checksum(made)
    assert (tmp_path / "sci2audio_1.4.0_amd64.deb.sha256").read_text(encoding="utf-8") == (
        f"{sha(made)}  sci2audio_1.4.0_amd64.deb\n"
    )


def test_the_windows_installer_is_per_user_and_its_uninstaller_keeps_the_persons_files() -> None:
    script = (PACKAGING / "windows" / "sci2audio.iss").read_text(encoding="utf-8")
    assert "PrivilegesRequired=lowest" in script
    # never for all users, never elevated (#635): no dialog that offers it
    assert "PrivilegesRequiredOverridesAllowed" not in script
    assert "DefaultDirName={autopf}\\sci2audio" in script
    # no folder page: a folder chosen by hand could be Documents\sci2audio, the
    # audiobooks' own folder, or a folder of the person's (#635)
    assert re.search(r"^DisableDirPage=yes$", script, re.M)
    # the uninstaller removes what it installed; nothing is deleted by a wildcard, and
    # never the program folder as a whole or anything above it
    assert "[UninstallDelete]" not in script
    assert "filesandordirs" not in script
    assert "[InstallDelete]" not in script


def test_the_windows_entries_and_the_appimage_start_the_app() -> None:
    """Every way a person starts the installed app runs `sci2audio-app`, never the command
    line (#716: the macOS bundle did)."""
    script = (PACKAGING / "windows" / "sci2audio.iss").read_text(encoding="utf-8")
    entries = [
        line for line in script.splitlines() if line.startswith(('Name: "{auto', "Filename:"))
    ]
    assert len(entries) == 3  # the Start menu, the desktop and "Launch" after installing
    for entry in entries:
        assert 'Filename: "{app}\\sci2audio-app.exe"' in entry, entry
    run = (PACKAGING / "linux" / "AppRun").read_text(encoding="utf-8")
    no_arguments = run[run.index('if [ "$#" -eq 0 ]') : run.index("fi\n")]
    assert 'exec "$here/sci2audio/sci2audio-app"' in no_arguments


# ---- "Open with sci2audio" (#640) ------------------------------------------------------------

OPENED = (".pdf", ".epub", ".md", ".txt")
ENTRY = re.compile(r'(\w+): ("(?:[^"]|"")*"|[^;]*)')


def registry() -> list[dict[str, str]]:
    """The Windows installer's [Registry] entries, each as its parameters (quotes taken off)."""
    script = (PACKAGING / "windows" / "sci2audio.iss").read_text(encoding="utf-8")
    part = script[script.index("[Registry]") :]
    part = part[: part.index("\n[", 1)]
    entries = []
    for line in part.splitlines():
        if line.startswith("Root:"):
            found = {key: value.strip() for key, value in ENTRY.findall(line)}
            entries.append(
                {
                    key: value[1:-1].replace('""', '"') if value.startswith('"') else value
                    for key, value in found.items()
                }
            )
    return entries


def test_windows_lists_the_app_under_open_with_for_the_four_types_for_this_person_only() -> None:
    entries = registry()
    assert entries
    assert {entry["Root"] for entry in entries} == {"HKCU"}  # never for all users (#635)
    classes = "Software\\Classes\\"
    application = classes + "Applications\\sci2audio-app.exe"
    supported = {
        entry["ValueName"]
        for entry in entries
        if entry["Subkey"] == application + "\\SupportedTypes"
    }
    assert supported == set(OPENED)
    progids = {
        entry["Subkey"].removeprefix(classes).removesuffix("\\OpenWithProgids")
        for entry in entries
        if entry["Subkey"].endswith("\\OpenWithProgids")
    }
    assert progids == set(OPENED)
    command = '"{app}\\sci2audio-app.exe" -- "%1"'  # the file after "--": never an option
    commands = [entry for entry in entries if entry["Subkey"].endswith("\\shell\\open\\command")]
    assert {entry["Subkey"] for entry in commands} == {
        application + "\\shell\\open\\command",
        classes + "sci2audio.document\\shell\\open\\command",
    }
    assert {entry["ValueData"] for entry in commands} == {command}
    script = (PACKAGING / "windows" / "sci2audio.iss").read_text(encoding="utf-8")
    assert re.search(r"^ChangesAssociations=yes$", script, re.M)


def test_windows_never_makes_the_app_a_types_default() -> None:
    """Only "Open with": no file type's own default value, and never the person's choice."""
    for entry in registry():
        key = entry["Subkey"]
        assert "UserChoice" not in key
        assert "FileExts" not in key
        if key.removeprefix("Software\\Classes\\").startswith("."):
            assert key.endswith("\\OpenWithProgids"), key
            assert entry["ValueName"] == "sci2audio.document"


def test_the_windows_uninstaller_takes_the_open_with_entries_away_and_nothing_else() -> None:
    for entry in registry():
        key = entry["Subkey"].removeprefix("Software\\Classes\\")
        flags = entry.get("Flags", "")
        if key.startswith("."):  # the type's key is shared with every other program
            assert flags == "uninsdeletevalue", entry
        elif key in ("Applications\\sci2audio-app.exe", "sci2audio.document"):
            assert flags == "uninsdeletekey", entry
        else:  # below one of those two: goes with it
            assert key.startswith(("Applications\\sci2audio-app.exe\\", "sci2audio.document\\"))
            assert flags == "", entry


def test_the_linux_desktop_entry_offers_the_app_for_the_four_types() -> None:
    desktop = (PACKAGING / "linux" / "sci2audio.desktop").read_text(encoding="utf-8")
    lines = dict(line.split("=", 1) for line in desktop.splitlines() if "=" in line)
    assert lines["Exec"] == "sci2audio --open %F"
    assert lines["MimeType"].split(";") == [
        "application/pdf",
        "application/epub+zip",
        "text/markdown",
        "text/plain",
        "",
    ]


@pytest.mark.skipif(sys.platform == "win32", reason="the AppImage's start is a shell script")
@pytest.mark.parametrize(
    ("arguments", "started"),
    [
        ([], "sci2audio-app"),
        (["--open"], "sci2audio-app --"),  # the desktop entry started with no file
        (["--open", "/home/a/b c.pdf", "/x.md"], "sci2audio-app --|/home/a/b c.pdf|/x.md"),
        (["--open", "--version"], "sci2audio-app --|--version"),  # a file of that name
        (["convert", "a.pdf"], "sci2audio convert|a.pdf"),
        (["--version"], "sci2audio --version"),
    ],
)
def test_the_appimage_opens_handed_files_in_the_app(
    tmp_path: Path, arguments: list[str], started: str
) -> None:
    folder = tmp_path / "AppDir"
    (folder / "sci2audio").mkdir(parents=True)
    shutil.copy2(PACKAGING / "linux" / "AppRun", folder / "AppRun")
    for program in ("sci2audio", "sci2audio-app"):
        path = folder / "sci2audio" / program
        path.write_text(
            f'#!/bin/sh\nprintf "{program}"\n[ "$#" -gt 0 ] && printf " %s" "$1" && shift\n'
            'for a in "$@"; do printf "|%s" "$a"; done\n',
            encoding="utf-8",
        )
        path.chmod(0o755)
    done = subprocess.run(
        ["/bin/sh", str(folder / "AppRun"), *arguments],
        capture_output=True,
        text=True,
        check=True,
    )
    assert done.stdout == started


def test_the_refusals_match_the_ci_licences_job() -> None:
    ci = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    assert f'--fail-on="{build.REFUSED}"' in ci
    for name in ("sci2audio", "pip-licenses", "prettytable", "wcwidth", "espeakng-loader"):
        assert name in build.NOT_CHECKED


# ---- installer_smoke ------------------------------------------------------------------------


def test_the_recording_stand_in_writes_the_start_link_down(tmp_path: Path) -> None:
    link = tmp_path / "start-url"
    assert smoke.main(["record", str(link), "http://127.0.0.1:5/start?token=t"]) == 0
    assert link.read_text(encoding="utf-8") == "http://127.0.0.1:5/start?token=t"


MENU = {
    "en": [
        "Figures pane",
        "Footnote strip",
        "Side panel",
        "Focus listening",
        "Reset layout",
        "Settings…",
    ],
    "de": [
        "Abbildungsbereich",
        "Fußnotenstreifen",
        "Seitenleiste",
        "Fokus-Hören",
        "Layout zurücksetzen",
        "Einstellungen …",
    ],
}


def good_report() -> dict[str, object]:
    return {
        "version": "1.4.0",
        "launched_as": "window",
        "origin": "http://127.0.0.1:50123",
        "page": {
            "title": "Library · sci2audio",
            "lang": "en",
            "rail": True,
            "host": "127.0.0.1:50123",
            "path": "/",
        },
        "engine": {"reputation_checks": False},  # Windows only (#644)
        "menu": MENU["en"],  # macOS and Windows (#2324, #2325)
    }


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_the_window_report_of_a_working_app_passes(platform: str) -> None:
    assert smoke.window_problems(good_report(), platform) == []
    if platform != "win32":  # the app reports WebView2's settings on Windows only
        report = {k: v for k, v in good_report().items() if k != "engine"}
        assert smoke.window_problems(report, platform) == []


@pytest.mark.parametrize(
    ("engine", "found"),
    [
        (None, "None"),
        ({}, "None"),
        ({"reputation_checks": None}, "None"),  # the app could not set it
        ({"reputation_checks": True}, "True"),
    ],
)
def test_on_windows_the_report_must_read_webview2s_reputation_checks_back_off(
    engine: dict[str, object] | None, found: str
) -> None:
    report = {k: v for k, v in good_report().items() if k != "engine"}
    if engine is not None:
        report["engine"] = engine
    problem = f"WebView2's reputation checks read back {found}, not off"
    assert smoke.window_problems(report, "win32") == [problem]
    assert smoke.window_problems(report, "darwin") == []


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"launched_as": "browser"}, "launched as 'browser', not in a window"),
        (
            {
                "origin": "http://0.0.0.0:50123",
                "page": {**good_report()["page"], "host": "0.0.0.0:50123"},
            },  # type: ignore[dict-item]
            "the server is at 'http://0.0.0.0:50123', not on 127.0.0.1",
        ),
        (
            {"page": {**good_report()["page"], "host": "example.org"}},
            "the window shows 'example.org', not the app's server",
        ),  # type: ignore[dict-item]
        (
            {"page": {**good_report()["page"], "path": "/start"}},
            "the window shows '/start', not the library",
        ),  # type: ignore[dict-item]
        ({"page": {**good_report()["page"], "rail": False}}, "the rail is not drawn"),  # type: ignore[dict-item]
        (
            {"page": {k: v for k, v in good_report()["page"].items() if k != "rail"}},  # type: ignore[union-attr]
            "the rail is not drawn",
        ),  # a report without it: the page could not be read
        ({"page": {**good_report()["page"], "lang": ""}}, "the page language is ''"),  # type: ignore[dict-item]
        ({"token": "abc"}, "the report names the start-up token"),
    ],
)
def test_each_wrong_thing_in_the_window_report_is_named(
    change: dict[str, object], problem: str
) -> None:
    assert smoke.window_problems({**good_report(), **change}) == [problem]


@pytest.mark.parametrize("platform", ["darwin", "win32"])
@pytest.mark.parametrize("language", ["en", "de"])
def test_the_view_menu_must_read_back_in_the_pages_language(platform: str, language: str) -> None:
    """The window's menus speak the language of the page it shows (#2326)."""
    other = "de" if language == "en" else "en"
    report = good_report()
    report["page"] = {**report["page"], "lang": language}  # type: ignore[dict-item]
    report["menu"] = MENU[language]
    assert smoke.window_problems(report, platform) == []
    report["menu"] = MENU[other]
    (problem,) = smoke.window_problems(report, platform)
    assert problem == f"the View menu reads back {MENU[other]}, not {MENU[language]}"


@pytest.mark.parametrize("platform", ["darwin", "win32"])
@pytest.mark.parametrize(
    "menu",
    [
        pytest.param([], id="empty"),  # it could not be made or filled
        pytest.param(None, id="not reported"),
        pytest.param(MENU["en"][:2] + MENU["en"][3:], id="an item missing"),
        pytest.param([*MENU["en"][:4], MENU["en"][5], MENU["en"][4]], id="wrong order"),
        pytest.param([*MENU["en"], "Settings…"], id="an item twice"),
    ],
)
def test_a_view_menu_without_its_six_items_in_order_fails_the_smoke_test(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, platform: str, menu: list[str] | None
) -> None:
    report = {k: v for k, v in good_report().items() if k != "menu"}
    if menu is not None:
        report["menu"] = menu
    problem = f"the View menu reads back {menu}, not {MENU['en']}"
    assert smoke.window_problems(report, platform) == [problem]
    if platform != sys.platform:
        return

    def app(command: list[str], **kwargs: object) -> Ran:
        (tmp_path / "report.json").write_text(json.dumps(report), encoding="utf-8")
        return Ran(0)

    monkeypatch.setattr(smoke.subprocess, "run", app)
    with pytest.raises(smoke.Failed, match=r"^the View menu reads back"):
        smoke.smoke_window(tmp_path / "sci2audio-app", tmp_path / "report.json")


def test_the_smoke_test_asks_for_the_titles_the_interface_gives_the_view_menu() -> None:
    from sci2audio.web.i18n import strings
    from sci2audio.web.view_menu import ITEMS

    for language, titles in MENU.items():
        s = strings(language)
        assert list(smoke.VIEW_MENU[language]) == [s(key) for _, key, _ in ITEMS] == titles


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_the_report_written_by_the_app_passes_the_smoke_check(
    tmp_path: Path, platform: str
) -> None:
    from sci2audio.web.config import server_config
    from sci2audio.web.window import write_report

    config = server_config(50123, launched_as="window")
    engine = {"reputation_checks": False} if platform == "win32" else None
    page: Any = good_report()["page"]
    write_report(tmp_path / "r.json", config, "window", page, engine=engine, menu=MENU["en"])
    report = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    assert smoke.window_problems(report, platform) == []


class Ran:
    def __init__(self, returncode: int) -> None:
        self.returncode = returncode


def test_the_window_check_fails_when_the_app_ends_badly_after_a_good_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = tmp_path / "report.json"

    def app(command: list[str], **kwargs: object) -> Ran:
        report.write_text(json.dumps(good_report()), encoding="utf-8")
        return Ran(returncode)

    monkeypatch.setattr(smoke.subprocess, "run", app)
    returncode = 0
    smoke.smoke_window(tmp_path / "sci2audio-app", report)
    returncode = 1
    with pytest.raises(smoke.Failed, match="the app ended with 1"):
        smoke.smoke_window(tmp_path / "sci2audio-app", report)


@pytest.mark.parametrize(("quit", "passes"), [(202, True), (404, False), (None, False)])
def test_the_browser_check_needs_quit_to_be_accepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, quit: int | None, passes: bool
) -> None:
    report = tmp_path / "report.json"

    def app(command: list[str], **kwargs: object) -> Ran:
        found = {"start": "http://127.0.0.1:5/start", "library": "/", "quit_in_rail": True}
        if quit is not None:
            found["quit"] = quit  # type: ignore[assignment]
        report.write_text(json.dumps(found), encoding="utf-8")
        return Ran(0)

    monkeypatch.setattr(smoke.subprocess, "run", app)
    if passes:
        smoke.smoke_browser(tmp_path / "sci2audio-app", report)
    else:
        with pytest.raises(smoke.Failed, match=f"^Quit answered {quit}$"):
            smoke.smoke_browser(tmp_path / "sci2audio-app", report)


class App(BaseHTTPRequestHandler):
    """The app's start link, library and Quit, as the stand-in browser meets them."""

    def do_GET(self) -> None:
        if self.path.startswith("/start?token="):
            self.send_response(303)
            self.send_header("Location", "/")
            self.send_header("Set-Cookie", "session=s; Path=/; HttpOnly")
            self.end_headers()
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'<nav><button id="quit">Quit</button></nav>')

    def do_POST(self) -> None:
        ok = self.path == "/quit" and "session=s" in self.headers.get("Cookie", "")
        self.send_response(202 if ok else 403)
        self.end_headers()

    def log_message(self, *args: object) -> None:
        return None


def test_the_stand_in_browser_presses_quit_and_never_writes_the_token(tmp_path: Path) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), App)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        port = server.server_address[1]
        report = tmp_path / "report.json"
        smoke.visit(f"http://127.0.0.1:{port}/start?token=secret-start-token", report)
    finally:
        server.shutdown()
        server.server_close()
    text = report.read_text(encoding="utf-8")
    assert "secret-start-token" not in text
    assert "?" not in text
    assert json.loads(text) == {
        "start": f"http://127.0.0.1:{port}/start",
        "library": "/",
        "quit_in_rail": True,
        "quit_page": 200,
        "quit": 202,
    }


def serve_app() -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", 0), App)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_the_stand_in_browser_follows_the_apps_start_page(tmp_path: Path) -> None:
    """Since #117 the app opens the browser at a start page, a file holding the start link
    (#1432: the stand-in refused it and never pressed Quit, so the app never stopped)."""
    server = serve_app()
    try:
        port = server.server_address[1]
        page = StartPage(tmp_path / "runtime").write(
            f"http://127.0.0.1:{port}/start?token=secret-start-token"
        )
        report = tmp_path / "report.json"
        smoke.visit(page, report)
    finally:
        server.shutdown()
        server.server_close()
    text = report.read_text(encoding="utf-8")
    assert "secret-start-token" not in text
    assert json.loads(text) == {
        "start_page": True,
        "start": f"http://127.0.0.1:{port}/start",
        "library": "/",
        "quit_in_rail": True,
        "quit_page": 200,
        "quit": 202,
    }


def test_a_start_page_leading_off_this_computer_is_refused(tmp_path: Path) -> None:
    page = StartPage(tmp_path / "runtime").write("http://example.org/start?token=t")
    report = tmp_path / "report.json"
    smoke.visit(page, report)
    found = json.loads(report.read_text(encoding="utf-8"))
    assert found["error"] == "Failed: the start link is not on 127.0.0.1"
    assert "quit" not in found


def test_an_app_that_outlives_the_wait_fails_with_the_stand_ins_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A browser check that timed out names what the stand-in saw, not only the timeout."""
    report = tmp_path / "report.json"

    def app(command: list[str], **kwargs: object) -> Ran:
        report.write_text(json.dumps({"error": "Failed: no link"}), encoding="utf-8")
        raise subprocess.TimeoutExpired(command, 300)

    monkeypatch.setattr(smoke.subprocess, "run", app)
    with pytest.raises(smoke.Failed, match=r"still running 300 s after it started.*no link"):
        smoke.smoke_browser(tmp_path / "sci2audio-app", report)


def installed(
    version: str, *, mp3: bool, ai: str = "", asked: list[tuple[Any, Any]] | None = None
) -> object:
    """A stand-in for the installed command line: prints `version`, writes a script and
    an M4B, and MP3s only when `mp3`; a run with --ai prints `ai` and is noted in `asked`
    with the environment it was given."""
    asked = [] if asked is None else asked

    def call(
        program: Path, *args: str | Path, timeout: float = 900, env: dict[str, str] | None = None
    ) -> str:
        if args[0] == "--version":
            return f"sci2audio {version}\n"
        if "--ai" in args:
            asked.append((args, env))
        out = Path(args[args.index("-o") + 1])
        out.mkdir(parents=True, exist_ok=True)
        if args[0] == "script":
            stem = Path(args[1]).stem
            for suffix in ("script.txt", "report.json", "report.md"):
                (out / f"{stem}.{suffix}").write_text("x", encoding="utf-8")
        else:
            stem = Path(args[1]).stem
            (out / f"{stem}.m4b").write_bytes(b"\0\0\0\x20ftypM4A " + b"\0" * 20_000)
            if mp3:
                (out / f"{stem}-01.mp3").write_bytes(b"ID3" + b"\0" * 20_000)
        return ai if "--ai" in args else ""

    return call


AI_READY = (
    "sci2audio: warning: The AI chooser stopped at its spending limit of $0.00: 1 unsure spot "
    "was not asked about and is read as the rules decide.\n"
)
AI_NO_LIBRARY = (
    "sci2audio: warning: the ai extra is not installed: the AI chooser sends no request and "
    "the rules decide the unsure spots that have no stored answer\n"
)


def test_the_command_line_check_passes_a_working_program(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[tuple[Any, Any]] = []
    monkeypatch.setenv("ANTHROPIC_API_KEY", "the-persons-own")
    monkeypatch.setattr(smoke, "call", installed("1.4.0", mp3=True, ai=AI_READY, asked=asked))
    smoke.smoke_cli(tmp_path / "sci2audio", "1.4.0", tmp_path / "models", tmp_path / "w", False)
    # one run with the chooser on, with a limit that lets no request through and a key that
    # is no key: the runner's own, if it had one, is never passed on
    [(args, env)] = asked
    assert args[0] == "convert"
    assert args[args.index("--ai-limit") + 1] == "0"
    assert env["ANTHROPIC_API_KEY"] == smoke.NO_KEY
    assert os.environ["ANTHROPIC_API_KEY"] == "the-persons-own"


def test_the_command_line_check_fails_without_the_ai_choosers_client_library(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(smoke, "call", installed("1.4.0", mp3=True, ai=AI_NO_LIBRARY))
    with pytest.raises(smoke.Failed, match="does not find the AI chooser's client library"):
        smoke.smoke_cli(tmp_path / "sci2audio", "1.4.0", tmp_path / "models", tmp_path / "w", False)


def test_the_command_line_check_fails_when_the_ai_chooser_planned_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A run that says neither proves nothing: the chooser was off or found no unsure spot."""
    monkeypatch.setattr(smoke, "call", installed("1.4.0", mp3=True, ai=""))
    with pytest.raises(smoke.Failed, match="did not stop at its spending limit"):
        smoke.smoke_cli(tmp_path / "sci2audio", "1.4.0", tmp_path / "models", tmp_path / "w", False)


def test_the_command_line_check_knows_the_programs_own_words() -> None:
    from sci2audio import cli
    from sci2audio.app import report

    assert cli._AI_LACKS["library"] == smoke.AI_NO_LIBRARY
    assert report._STOPPED["limit"].format(limit=0) == smoke.AI_AT_LIMIT
    assert smoke.AI_NO_LIBRARY in AI_NO_LIBRARY
    assert smoke.AI_AT_LIMIT in AI_READY


def test_the_command_line_check_fails_on_another_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(smoke, "call", installed("1.3.9", mp3=True, ai=AI_READY))
    with pytest.raises(smoke.Failed, match=re.escape("version 'sci2audio 1.3.9', expected 1.4.0")):
        smoke.smoke_cli(tmp_path / "sci2audio", "1.4.0", tmp_path / "models", tmp_path / "w", False)


def test_the_command_line_check_fails_when_only_the_m4b_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(smoke, "call", installed("1.4.0", mp3=False, ai=AI_READY))
    with pytest.raises(smoke.Failed, match="no MP3 of the en text"):
        smoke.smoke_cli(tmp_path / "sci2audio", "1.4.0", tmp_path / "models", tmp_path / "w", False)


def test_audio_files_are_recognised_by_their_first_bytes(tmp_path: Path) -> None:
    m4b, mp3, frame, small = (tmp_path / n for n in ("a.m4b", "a.mp3", "b.mp3", "c.m4b"))
    m4b.write_bytes(b"\0\0\0\x20ftypM4A " + b"\0" * 20_000)
    mp3.write_bytes(b"ID3" + b"\0" * 20_000)
    frame.write_bytes(b"\xff\xfb\x90\x00" + b"\0" * 20_000)
    small.write_bytes(b"\0\0\0\x20ftypM4A ")
    assert smoke.is_m4b(m4b)
    assert smoke.is_mp3(mp3)
    assert smoke.is_mp3(frame)
    assert not smoke.is_m4b(small)  # no audio in it
    assert not smoke.is_m4b(mp3)
    assert not smoke.is_mp3(m4b)


def test_the_offline_check_fails_where_the_network_answers(monkeypatch: pytest.MonkeyPatch) -> None:
    class Open:
        def __enter__(self) -> Open:
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    monkeypatch.setattr(smoke.socket, "create_connection", lambda *a, **k: Open())
    assert smoke.no_network() is False

    def refused(*args: object, **kwargs: object) -> None:
        raise OSError("Network is unreachable")

    monkeypatch.setattr(smoke.socket, "create_connection", refused)
    assert smoke.no_network() is True


STOPPED = "09:01 INFO stopped\n"


class LaunchServices:
    """Stand-ins for `open`, `osascript`, `pgrep` and `pkill`: `open` writes `line` to the
    log, and the app runs from `open` until `osascript` quits it, writing `stopped` as it
    ends (#717), or until `pkill`."""

    def __init__(self, log: Path, line: str | None, stopped: str | None = STOPPED) -> None:
        self.log = log
        self.line = line
        self.stopped = stopped
        self.running = False
        self.commands: list[list[str]] = []

    def write(self, text: str | None) -> None:
        if text is not None:
            with self.log.open("a", encoding="utf-8") as log:
                log.write(text)

    def __call__(self, command: list[str], **kwargs: object) -> Ran:
        self.commands.append(command)
        if command[0] == "/usr/bin/open":
            self.running = True
            self.write(self.line)
        elif command[0] == "/usr/bin/osascript":
            self.running = False
            self.write(self.stopped)
        elif command[0] == "/usr/bin/pgrep":
            return Ran(0 if self.running else 1)
        elif command[0] == "/usr/bin/pkill":
            self.running = False
        return Ran(0)


def launch_setup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, line: str | None, stopped: str | None = STOPPED
) -> tuple:
    bundle = tmp_path / "sci2audio.app"
    (bundle / "Contents").mkdir(parents=True)
    info = {"CFBundleIdentifier": "io.github.dubidu22.sci2audio"}
    (bundle / "Contents" / "Info.plist").write_bytes(plistlib.dumps(info))
    log = tmp_path / "app.log"
    log.write_text("09:00 INFO running in a window on http://127.0.0.1:5\n", encoding="utf-8")
    services = LaunchServices(log, line, stopped)
    monkeypatch.setattr(smoke.subprocess, "run", services)
    return bundle, log, services


def test_the_launch_check_counts_only_lines_written_after_its_start(tmp_path: Path) -> None:
    log = tmp_path / "app.log"
    old = "09:00 INFO running in a window on http://127.0.0.1:5\n"
    log.write_text(old, encoding="utf-8")
    offset = smoke.log_size(log)
    assert smoke.START_LINE not in smoke.new_lines(log, offset)
    with log.open("a", encoding="utf-8") as file:
        file.write("09:05 INFO running in a window on http://127.0.0.1:6\n")
    assert smoke.new_lines(log, offset) == "09:05 INFO running in a window on http://127.0.0.1:6\n"
    assert smoke.log_size(tmp_path / "none.log") == 0
    assert smoke.new_lines(tmp_path / "none.log", 0) == ""
    crlf = tmp_path / "crlf.log"  # a log written in text mode on Windows
    crlf.write_bytes(b"old\r\n09:05 INFO running in a window\r\n")
    assert smoke.new_lines(crlf, len(b"old\r\n")) == "09:05 INFO running in a window\n"


def test_the_launch_check_fails_when_the_window_line_never_comes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # the earlier start's line is in the log already: it must not count
    bundle, log, services = launch_setup(tmp_path, monkeypatch, None)
    with pytest.raises(smoke.Failed, match="no start line"):
        smoke.smoke_launch(bundle, log, timeout=0.2, poll=0.05)
    bundle, log, services = launch_setup(tmp_path / "b", monkeypatch, "INFO running in a window\n")
    smoke.smoke_launch(bundle, log, timeout=5, poll=0.05)
    assert [
        "/usr/bin/osascript",
        "-e",
        'tell application id "io.github.dubidu22.sci2audio" to quit',
    ] in (services.commands)
    assert not services.running

    def hangs(command: list[str], **kwargs: object) -> Ran:
        raise smoke.subprocess.TimeoutExpired(command, 60)

    monkeypatch.setattr(smoke.subprocess, "run", hangs)
    with pytest.raises(smoke.Failed, match="open -a did not return within 60 s"):
        smoke.smoke_launch(bundle, log, timeout=0.2, poll=0.05)


@pytest.mark.parametrize(
    "stopped",
    [None, "09:01 INFO stopped\n09:01 ERROR after the stop\n", "09:01 INFO not stopped\n"],
    ids=["no line, as before #717", "a line after it", "a line that only ends like it"],
)
def test_the_launch_check_fails_unless_the_log_ends_with_stopped_after_the_quit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stopped: str | None
) -> None:
    started = "09:00 INFO running in a window on http://127.0.0.1:6\n"
    bundle, log, services = launch_setup(tmp_path, monkeypatch, started, stopped)
    with pytest.raises(smoke.Failed, match="does not end with the line 'stopped'"):
        smoke.smoke_launch(bundle, log, timeout=5, poll=0.05)
    assert not services.running


def test_the_stopped_line_of_an_earlier_start_does_not_count(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # a whole start and quit from before this step; this start and quit write nothing, so
    # only the step's offset into the log keeps the old pair from passing the check
    bundle, log, services = launch_setup(tmp_path, monkeypatch, None, None)
    earlier = "08:58 INFO running in a window on http://127.0.0.1:5\n08:59 INFO stopped\n"
    log.write_text(earlier, encoding="utf-8")
    with pytest.raises(smoke.Failed, match="no start line"):
        smoke.smoke_launch(bundle, log, timeout=0.3, poll=0.05)
    assert not services.running


def test_the_stopped_line_is_the_logs_last_line() -> None:
    assert smoke.ends_stopped(
        "09:00 INFO running in a window\n2026-11-24 09:01:02,345 INFO stopped\n"
    )
    assert smoke.ends_stopped("09:01 INFO stopped")
    assert not smoke.ends_stopped("")
    assert not smoke.ends_stopped("09:01 INFO stopped\n09:01 INFO running in a window\n")
    assert not smoke.ends_stopped("09:01 INFO not stopped\n")
    assert not smoke.ends_stopped("09:01 ERROR stopped\n")


def test_a_quit_event_that_hangs_fails_the_check_and_ends_the_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle, _, services = launch_setup(tmp_path, monkeypatch, "INFO running in a window\n")
    services.running = True
    timeouts: list[object] = []

    def hangs(command: list[str], **kwargs: object) -> Ran:
        if command[0] == "/usr/bin/osascript":
            timeouts.append(kwargs.get("timeout"))
            raise smoke.subprocess.TimeoutExpired(command, 7)
        return services(command, **kwargs)

    monkeypatch.setattr(smoke.subprocess, "run", hangs)
    problem = smoke.quit_app(bundle, "io.github.dubidu22.sci2audio", timeout=7, poll=0.05)
    assert problem == "the quit Apple Event got no answer within 7 s"
    assert timeouts == [7]  # never longer than the quit itself may take
    assert services.commands[-1][0] == "/usr/bin/pkill"
    assert not services.running


def test_the_launch_check_starts_the_bundle_through_launch_services(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle, log, services = launch_setup(tmp_path, monkeypatch, "INFO running in a window\n")
    assert smoke.main(["launch", str(bundle), "--log", str(log), "--timeout", "5"]) == 0
    assert services.commands[0] == [
        "/usr/bin/open",
        "-a",
        str(bundle),
    ]  # as Finder: no program path


# ---- the Finder hands the app a file (#1728) --------------------------------------------------


FINDER_STARTED = "09:00 INFO running in a window on http://127.0.0.1:6\n"
FINDER_OPENED = (
    "09:01 INFO an Apple Event handed over a file: the window shows its page\n"
    "09:01 INFO another start asked: the window was brought forward\n"
)


@pytest.mark.parametrize(
    ("lines", "problem"),
    [
        (FINDER_STARTED + FINDER_OPENED, None),
        (
            FINDER_STARTED,
            "the running app did not log that an Apple Event handed it the file;"
            " the running app did not log that its window came forward",
        ),
        (
            FINDER_STARTED + FINDER_STARTED + FINDER_OPENED,
            "2 apps started a window, not 1",
        ),
        (
            FINDER_STARTED + FINDER_OPENED.splitlines(keepends=True)[0],
            "the running app did not log that its window came forward",
        ),
        (
            FINDER_STARTED
            + FINDER_OPENED.splitlines(keepends=True)[0]
            + "09:01 WARNING the window could not be brought forward: x\n",
            "the running app could not bring its window forward",
        ),
    ],
    ids=["shown", "no event", "a second app", "not forward", "forward failed"],
)
def test_the_running_app_must_show_the_page_of_the_file_the_finder_handed_it(
    lines: str, problem: str | None
) -> None:
    assert "; ".join(smoke.finder_problems(lines)) == (problem or "")


class Finder(LaunchServices):
    """Launch Services with a file: `open -a BUNDLE` starts the app (the start line), and
    `open -a BUNDLE FILE` sends the running app the Apple Event (`opened`)."""

    def __init__(self, log: Path, opened: str | None) -> None:
        super().__init__(log, FINDER_STARTED)
        self.opened = opened

    def __call__(self, command: list[str], **kwargs: object) -> Ran:
        if command[0] == "/usr/bin/open" and self.running and len(command) > 3:
            self.commands.append(command)
            self.write(self.opened)
            return Ran(0)
        return super().__call__(command, **kwargs)


def finder_setup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, opened: str | None
) -> tuple[Path, Path, Finder]:
    bundle, log, _ = launch_setup(tmp_path, monkeypatch, None)
    services = Finder(log, opened)
    monkeypatch.setattr(smoke.subprocess, "run", services)
    return bundle, log, services


def test_the_running_app_check_hands_it_the_corpus_pdf_through_launch_services(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle, log, services = finder_setup(tmp_path, monkeypatch, FINDER_OPENED)
    smoke.smoke_finder_running(bundle, log, timeout=5, poll=0.05)
    assert services.commands[0] == ["/usr/bin/open", "-a", str(bundle)]
    assert services.commands[1] == ["/usr/bin/open", "-a", str(bundle), str(smoke.PDF)]
    assert not services.running  # quit as the Dock does


def test_the_running_app_check_fails_when_no_apple_event_reaches_the_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle, log, services = finder_setup(tmp_path, monkeypatch, None)
    with pytest.raises(smoke.Failed, match="did not log that an Apple Event handed it the file"):
        smoke.smoke_finder_running(bundle, log, timeout=0.3, poll=0.05)
    assert not services.running


def test_the_start_check_opens_the_corpus_pdf_with_open_a_and_reads_the_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`open -a BUNDLE FILE` hands the file over as an Apple Event, never on the command
    line; `--args` gives the self test its report, and `-W` waits for the app to quit."""
    report = tmp_path / "finder.json"
    bundle = tmp_path / "sci2audio.app"
    commands: list[list[str]] = []
    opened = good_report()
    opened["page"] = {**opened["page"], "path": "/documents/0123456789abcdef"}  # type: ignore[dict-item]

    def run(command: list[str], **kwargs: object) -> Ran:
        commands.append(command)
        report.write_text(json.dumps(opened), encoding="utf-8")
        return Ran(0)

    monkeypatch.setattr(smoke.subprocess, "run", run)
    smoke.smoke_finder(bundle, report)
    assert commands == [
        [
            "/usr/bin/open",
            "-W",
            "-a",
            str(bundle),
            str(smoke.PDF),
            "--args",
            "--selftest",
            str(report),
        ]
    ]
    opened["page"] = {**opened["page"], "path": "/"}  # type: ignore[dict-item]
    with pytest.raises(smoke.Failed, match="not the opened file's page"):
        smoke.smoke_finder(bundle, report)


def test_the_start_check_ends_an_app_that_never_quits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ended: list[Path] = []

    def hangs(command: list[str], **kwargs: object) -> Ran:
        raise smoke.subprocess.TimeoutExpired(command, 3)

    monkeypatch.setattr(smoke.subprocess, "run", hangs)
    monkeypatch.setattr(smoke, "kill", ended.append)
    with pytest.raises(smoke.Failed, match="the app did not quit within 3 s"):
        smoke.smoke_finder(tmp_path / "sci2audio.app", tmp_path / "r.json", timeout=3)
    assert ended == [tmp_path / "sci2audio.app"]


def offered(bundle: Path, default: str = "/System/Applications/Preview.app") -> dict:
    return {kind: {"apps": [default, str(bundle)], "default": default} for kind in TYPES}


TYPES = (".pdf", ".epub", ".md", ".txt")


def test_open_with_must_offer_the_app_for_each_type_and_never_as_the_default(
    tmp_path: Path,
) -> None:
    bundle = tmp_path / "sci2audio.app"
    assert smoke.open_with_problems(offered(bundle), bundle) == []
    found = offered(bundle)
    found[".md"]["apps"] = ["/System/Applications/TextEdit.app"]
    found[".txt"]["default"] = str(bundle)
    found.pop(".epub")
    assert smoke.open_with_problems(found, bundle) == [
        "Open with does not offer sci2audio for .epub files",
        "Open with does not offer sci2audio for .md files",
        "sci2audio became the default app for .txt files",
    ]


def test_the_open_with_check_asks_launch_services_for_a_file_of_each_type(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle = tmp_path / "sci2audio.app"
    asked: list[list[str]] = []

    def run(command: list[str], **kwargs: object) -> Any:
        asked.append(command)
        files = command[5:]
        assert sorted(Path(file).suffix for file in files) == sorted(TYPES)
        assert all(Path(file).is_file() for file in files)
        answer = {file: offered(bundle)[Path(file).suffix] for file in files}
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(answer))

    monkeypatch.setattr(smoke.subprocess, "run", run)
    smoke.smoke_open_with(bundle, timeout=1, poll=0.05)
    (command,) = asked
    assert command[:4] == ["/usr/bin/osascript", "-l", "JavaScript", "-e"]


def test_the_open_with_check_fails_when_launch_services_never_offers_the_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle = tmp_path / "sci2audio.app"

    def run(command: list[str], **kwargs: object) -> Any:
        answer = {file: {"apps": [], "default": None} for file in command[5:]}
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(answer))

    monkeypatch.setattr(smoke.subprocess, "run", run)
    with pytest.raises(
        smoke.Failed, match=re.escape("Open with does not offer sci2audio for .pdf files")
    ):
        smoke.smoke_open_with(bundle, timeout=0.2, poll=0.05)


BESIDE_UI = "09:02 INFO sci2audio is already running: it was handed the files\n"
PAGE = "/documents/0123456789abcdef"


@pytest.mark.parametrize(
    ("lines", "page", "running", "problem"),
    [
        (BESIDE_UI, PAGE, False, None),
        (
            "09:02 INFO sci2audio is already running: it was asked to show itself\n",
            None,
            False,
            "the app did not log that it handed the file to sci2audio ui; "
            "sci2audio ui did not open the file's page",
        ),
        (
            FINDER_STARTED,
            None,
            True,
            "the app started a window of its own beside sci2audio ui; "
            "the app did not log that it handed the file to sci2audio ui; "
            "sci2audio ui did not open the file's page; "
            "the app was still running",
        ),
        (
            "09:02 WARNING a file could not be opened (not-answered)\n" + BESIDE_UI,
            None,
            False,
            "the app said the file could not be opened (not-answered); "
            "sci2audio ui did not open the file's page",
        ),
    ],
    ids=["handed", "not collected", "a window of its own", "not taken"],
)
def test_the_app_beside_sci2audio_ui_must_hand_it_the_finders_file(
    lines: str, page: str | None, running: bool, problem: str | None
) -> None:
    found = smoke.beside_ui_problems(lines, page, running=running)
    assert "; ".join(found) == (problem or "")


class UI:
    """`sci2audio ui` as `subprocess.Popen` starts it: it opens its start page in the
    browser named in BROWSER (here: what the smoke test records) and runs until ended."""

    started: ClassVar[list[UI]] = []

    def __init__(self, command: list[str], env: dict[str, str], **kwargs: object) -> None:
        self.command = command
        self.record = Path(shlex.split(env["BROWSER"])[3])
        self.ended = False
        UI.started.append(self)
        self.open("/")

    def open(self, page: str) -> None:
        start = "http://127.0.0.1:5/start?token=t"
        start += "" if page == "/" else f"&next={page}"
        smoke.record(self.record, StartPage(self.record.parent / "runtime").write(start))

    def poll(self) -> int | None:
        return 0 if self.ended else None

    def terminate(self) -> None:
        self.ended = True

    def wait(self, timeout: float | None = None) -> int:
        return 0


def beside_ui_setup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, handed: bool
) -> tuple[Path, Path, list[list[str]]]:
    """Launch Services starts the app for `open -a BUNDLE FILE`; the app hands the file to
    the running `sci2audio ui` (`handed`), which opens its page, and ends."""
    bundle = tmp_path / "sci2audio.app"
    log = tmp_path / "app.log"
    log.write_text(FINDER_STARTED, encoding="utf-8")  # an earlier step's lines
    UI.started = []
    commands: list[list[str]] = []

    def run(command: list[str], **kwargs: object) -> Ran:
        commands.append(command)
        if command[0] == "/usr/bin/open":
            (ui,) = UI.started
            ui.open("/")  # asked to show itself first
            if handed:
                ui.open(PAGE)
                with log.open("a", encoding="utf-8") as file:
                    file.write(BESIDE_UI)
        if command[0] == "/usr/bin/pgrep":
            return Ran(1)  # the app has ended
        return Ran(0)

    monkeypatch.setattr(smoke.subprocess, "run", run)
    monkeypatch.setattr(smoke.subprocess, "Popen", UI)
    return bundle, log, commands


def test_the_check_beside_sci2audio_ui_starts_it_and_hands_the_app_the_pdf(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`sci2audio ui` is the bundle's command line: no app Launch Services knows of, so
    `open -a` starts the app, which finds the lock held (#1746)."""
    bundle, log, commands = beside_ui_setup(tmp_path, monkeypatch, handed=True)
    smoke.smoke_finder_beside_ui(bundle, log, timeout=5, poll=0.05)
    (ui,) = UI.started
    assert ui.command == [str(bundle / "Contents" / "MacOS" / "sci2audio"), "ui"]
    assert ["/usr/bin/open", "-a", str(bundle), str(smoke.PDF)] in commands
    assert ui.ended  # the next steps find no lock


def test_the_check_beside_sci2audio_ui_fails_when_the_file_is_lost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle, log, _ = beside_ui_setup(tmp_path, monkeypatch, handed=False)
    with pytest.raises(smoke.Failed, match="did not log that it handed the file"):
        smoke.smoke_finder_beside_ui(bundle, log, timeout=0.3, poll=0.05)
    (ui,) = UI.started
    assert ui.ended


def test_the_recorded_page_is_where_the_start_link_leads_on_to(tmp_path: Path) -> None:
    record = tmp_path / "page"
    assert smoke.recorded_page(record) is None
    runtime = tmp_path / "runtime"
    start = "http://127.0.0.1:5/start?token=t"
    smoke.record(record, StartPage(runtime).write(start))
    assert smoke.recorded_page(record) == "/"
    smoke.record(record, StartPage(runtime).write(f"{start}&next={PAGE}"))
    assert smoke.recorded_page(record) == PAGE
    smoke.record(record, (runtime / "gone.html").as_uri())
    assert smoke.recorded_page(record) is None


def test_the_finder_check_runs_all_four(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[str] = []
    monkeypatch.setattr(smoke, "smoke_finder", lambda bundle, report: ran.append("start"))
    monkeypatch.setattr(smoke, "smoke_finder_running", lambda bundle, log: ran.append("running"))
    monkeypatch.setattr(
        smoke, "smoke_finder_beside_ui", lambda bundle, log: ran.append("beside ui")
    )
    monkeypatch.setattr(smoke, "smoke_open_with", lambda bundle: ran.append("open with"))
    bundle = tmp_path / "sci2audio.app"
    assert smoke.main(["finder", str(bundle), str(tmp_path / "r.json")]) == 0
    assert ran == ["start", "running", "beside ui", "open with"]


def test_the_macos_smoke_test_hands_the_app_a_file_as_the_finder_does() -> None:
    job = INSTALLERS[INSTALLERS.index("  smoke:") :]
    step = job[job.index("The Finder hands the app a file") :]
    step = step[: step.index("      - name:")]
    assert "if: runner.os == 'macOS'" in step
    assert "BUNDLE: ${{ steps.installed.outputs.bundle }}" in step
    assert 'installer_smoke.py finder "$BUNDLE" "$WORK/finder.json"' in step
    # after the first start, which Finder makes as after a person's install
    assert job.index("installer_smoke.py launch") < job.index("installer_smoke.py finder")


# ---- the workflows ------------------------------------------------------------------------


def test_every_action_in_the_installers_workflow_is_pinned_to_a_commit() -> None:
    for text in (INSTALLERS, RELEASE):
        for used in re.findall(r"uses: (\S+)", text):
            if used.startswith("./"):
                continue
            assert re.fullmatch(r"[\w.-]+/[\w.-]+(/[\w./-]+)?@[0-9a-f]{40}", used), used


def test_nothing_is_published_unless_every_installer_passed() -> None:
    assert "needs: [build, smoke, pipx, installers]" in RELEASE  # publish to PyPI
    assert "needs: [publish, installers]" in RELEASE  # the GitHub release
    assert "uses: ./.github/workflows/installers.yml" in RELEASE
    assert "release: true" in RELEASE
    # the smoke job needs the build, the build needs the tested ffmpeg
    assert re.search(r"^  smoke:\n(    .*\n)*?    needs: build$", INSTALLERS, re.M)
    assert re.search(r"^  build:\n(    .*\n)*?    needs: ffmpeg$", INSTALLERS, re.M)


def release_job(name: str) -> str:
    """One job of the release workflow, up to the next one."""
    start = RELEASE.index(f"\n  {name}:\n")
    following = re.search(r"\n  [\w-]+:\n", RELEASE[start + 1 :])
    return RELEASE[start : start + 1 + following.start()] if following else RELEASE[start:]


def test_a_run_by_hand_publishes_nothing_and_skips_the_tag_checks() -> None:
    assert re.search(r"^  workflow_dispatch:$", RELEASE, re.M)
    on_a_tag = "if: github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v')"
    for job in ("publish", "github-release", "from-pypi"):
        assert f"    {on_a_tag}\n" in release_job(job), job
    assert "    if: github.event_name == 'push'\n" in release_job("installers")
    build = release_job("build")
    for step in ("The tag names the package's version", "The changelog dates this version"):
        assert f"- name: {step}\n        if: github.event_name == 'push'\n" in build, step


def test_the_wheel_is_installed_with_pipx_on_python_312_as_the_readme_says() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "pipx install --python python3.12 sci2audio" in readme
    job = release_job("pipx")
    assert "needs: build" in job
    assert "os: [ubuntu-latest, macos-latest, windows-latest]" in job
    pipx = "uvx --exclude-newer 2026-11-08T00:00:00Z --from pipx==1.18.16 pipx install --python"
    assert f'{pipx} "$python" "$wheel"' in job  # pipx and its dependencies pinned
    assert "v[:2] == (3, 12) and v >= (3, 12, 16)" in job
    assert "--torch-backend" not in job  # the README's plain pipx line, also on Linux
    assert 'bash scripts/release_smoke.sh "$(sed' in job
    assert '"$PIPX_BIN_DIR"' in job


def test_a_release_build_reads_no_cache_of_the_ffmpeg_build() -> None:
    cache = INSTALLERS[INSTALLERS.index("A build of the same sources") :]
    cache = cache[: cache.index("      - name: Download")]
    assert "if: ${{ !inputs.release }}" in cache


def test_the_fast_tests_run_against_the_built_ffmpeg() -> None:
    job = INSTALLERS[INSTALLERS.index("  ffmpeg:") : INSTALLERS.index("  sources:")]
    assert 'export IMAGEIO_FFMPEG_EXE="$GITHUB_WORKSPACE/ffmpeg-out/$exe"' in job
    assert 'uv run pytest -m "not slow and not benchmark and not browser"' in job


def test_on_a_pr_the_installers_run_only_with_their_label() -> None:
    for job in ("ffmpeg", "sources"):
        part = INSTALLERS[INSTALLERS.index(f"  {job}:") :]
        assert "contains(github.event.pull_request.labels.*.name, 'ci:installers')" in part[:800]
        assert "github.event.pull_request.head.repo.full_name == github.repository" in part[:800]


def test_the_smoke_tests_cover_every_system_and_every_check() -> None:
    job = INSTALLERS[INSTALLERS.index("  smoke:") :]
    assert "os: [ubuntu-22.04, ubuntu-24.04, macos-latest, windows-latest]" in job
    for step in (
        "installer_smoke.py cli",
        "--offline",
        "unshare --net",
        "installer_smoke.py window",
        "installer_smoke.py browser",
        "tests/browser/test_installed_window.py",
        'installer_smoke.py\\" record',
        "SCI2AUDIO_APP_START",
        "unins000.exe",
    ):
        assert step in job, step


def test_on_windows_playwright_attaches_to_the_window_of_a_standard_user() -> None:
    """#654: the hosted runner's own processes are elevated, and an elevated WebView2
    ignores the debugging port, so the app is started as a standard user by a task."""
    job = INSTALLERS[INSTALLERS.index("  smoke:") :]
    step = job[job.index("Playwright in the installed app's window") :]
    step = step[: step.index("      - name:")]
    assert "if: runner.os == 'Windows'" in step
    assert "shell: powershell" in step  # Windows PowerShell has the local-account commands
    assert "scripts/window_as_user.ps1 start -App $env:APP -Port $port" in step
    assert '$env:SCI2AUDIO_APP_CDP = "http://127.0.0.1:$port"' in step
    assert "uv run pytest tests/browser/test_installed_window.py -p no:randomly -v" in step
    # the app is stopped whatever the tests said: the uninstaller after it needs the files
    assert step.index("finally") < step.index("scripts/window_as_user.ps1 stop")
    assert job.index("window_as_user.ps1 stop") < job.index("unins000.exe")
    # the debugging port is the test's, set for that one start; the app never opens one
    steps = "\n".join(line for line in job.splitlines() if not line.lstrip().startswith("#"))
    assert "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS" not in steps
    app = (ROOT / "src" / "sci2audio" / "web" / "window.py").read_text(encoding="utf-8")
    assert "remote-debugging-port" not in app


def test_the_standard_user_gets_a_password_nobody_reads_and_a_task_without_elevation() -> None:
    script = (ROOT / "scripts" / "window_as_user.ps1").read_text(encoding="utf-8")
    code = "\n".join(line for line in script.splitlines() if not line.lstrip().startswith("#"))
    # made in the step from the system's random numbers, masked before any use
    assert "RandomNumberGenerator" in code
    assert code.index('Write-Output "::add-mask::$password"') < code.index("New-LocalUser")
    for line in code.splitlines():  # never printed, never written to a file
        if "$password" in line and "add-mask" not in line:
            assert not re.search(r"Write-|Out-File|Set-Content|Add-Content|echo ", line), line
    assert "Add-LocalGroupMember -Group $users" in code  # S-1-5-32-545: a standard user
    assert "S-1-5-32-544" not in code  # never an administrator
    assert "-RunLevel Limited" in code
    assert "-RunLevel Highest" not in code
    assert "Register-ScheduledTask" in code
    assert "Start-ScheduledTask" in code
    # a task with a stored password logs on as a batch job, which the runner's policy grants
    # administrators only: without the right the task never starts (0x80070569)
    assert "SeBatchLogonRight" in code
    grant = code.index('Grant-BatchLogon "$env:COMPUTERNAME\\$name"')
    assert grant < code.index("Register-ScheduledTask -TaskName")
    for done in ("Unregister-ScheduledTask", "Remove-LocalUser"):
        assert done in code, done


def test_the_window_step_reads_the_engines_command_line() -> None:
    """The proof that the engine took the switches (#654, #644): its own command line,
    with the debugging port and with SmartScreen off, in a process that is not elevated."""
    script = (ROOT / "scripts" / "window_as_user.ps1").read_text(encoding="utf-8")
    assert "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=$Port" in script
    assert "msedgewebview2.exe" in script
    assert '"--remote-debugging-port=$Port"' in script
    assert '"msSmartScreenProtection"' in script
    assert "S-1-16-8192" in script  # Medium Mandatory Level
    assert "GetOwner" in script


def test_the_linux_build_makes_the_packages_with_the_pinned_nfpm() -> None:
    job = INSTALLERS[INSTALLERS.index("  build:") : INSTALLERS.index("  smoke:")]
    assert 'get "$NFPM_URL" "$NFPM_SHA256" nfpm.tar.gz' in job  # refused when the hash differs
    assert 'tar -xzf "$tools/nfpm.tar.gz" -C "$tools" nfpm' in job
    assert "--nfpm $tools/nfpm" in job


def packages_job() -> str:
    return INSTALLERS[INSTALLERS.index("\n  packages:\n") :]


def test_each_package_is_installed_and_tested_in_a_container_of_its_system() -> None:
    job = packages_job()
    assert "    needs: build\n" in job
    assert "    runs-on: ubuntu-22.04\n" in job
    assert '- {image: "ubuntu:22.04", kind: deb, install: dpkg -i, remove: dpkg -r}' in job
    assert '- {image: "fedora:39", kind: rpm, install: rpm -i, remove: rpm -e}' in job
    for step in (
        "name: installer-Linux",
        "docker run -d --name box",
        '"$IMAGE" sleep infinity',
        'docker exec box $INSTALL "$package"',
        "installer_smoke.py cli /usr/bin/sci2audio",
        "--offline",
        "installer_smoke.py browser /usr/bin/sci2audio",
        "docker exec box $REMOVE sci2audio",
    ):
        assert step in job, step


def test_a_package_is_installed_and_run_with_no_network() -> None:
    """The container loses its network before the package is installed and gets it back
    only to fetch the voice files when no run before this one kept them (#643)."""
    job = packages_job()
    cut = job.index("docker network disconnect bridge box")
    assert cut < job.index("docker exec box $INSTALL")
    fetch = job[job.index("Download the voice files") :]
    fetch = fetch[: fetch.index("      - name:")]
    assert "if: steps.voices.outputs.cache-hit != 'true'" in fetch
    assert fetch.index("docker network connect bridge box") < fetch.index("voices download")
    assert fetch.index("voices download") < fetch.index("docker network disconnect bridge box")
    assert fetch.count("docker network") == 2
    assert job.count("docker network connect") == 1


def test_an_installed_package_is_where_a_person_finds_it_and_leaves_nothing_behind() -> None:
    job = packages_job()
    for check in (
        'test "$(readlink -f /usr/bin/sci2audio)" = /opt/sci2audio/AppRun',
        "test -s /usr/share/applications/sci2audio.desktop",
        "test -s /usr/share/icons/hicolor/512x512/apps/sci2audio.png",
        "test ! -e /opt/sci2audio",  # after removal: the program is gone
        "test ! -e /usr/bin/sci2audio && test ! -L /usr/bin/sci2audio",
        'test -s "$WORK/offline/audio-en/en.m4b"',  # the audiobooks stay
        'test -n "$(ls -A "$MODELS")"',  # the voice files stay
    ):
        assert check in job, check


def test_the_release_attests_every_file_it_publishes() -> None:
    attest = RELEASE[RELEASE.index("actions/attest-build-provenance") :]
    assert re.match(r"[^\n]+\n        with:\n          subject-path: dist/\*\n", attest)


def test_the_uninstall_check_keeps_every_part() -> None:
    step = INSTALLERS[INSTALLERS.index("The uninstaller keeps the person's files") :]
    step = step[: step.index('echo "Uninstalled')]
    for check in (
        '"$FOLDER/unins000.exe" //VERYSILENT',
        'test ! -e "$FOLDER"',  # the program folder is gone
        'test -n "$(ls -A "$MODELS")"',  # the voice files stay
        'test -s "$WORK/online/audio-en/en.m4b"',  # the audiobooks stay
        'test -s "$log"',  # the log stays
    ):
        assert check in step, check


def test_the_macos_smoke_test_starts_the_bundle_through_launch_services() -> None:
    job = INSTALLERS[INSTALLERS.index("  smoke:") :]
    assert 'echo "bundle=$HOME/Applications/sci2audio.app" >> "$GITHUB_OUTPUT"' in job
    step = job[job.index("The app starts from Finder and the Dock's quit logs") :]
    step = step[: step.index("      - name:")]
    assert "if: runner.os == 'macOS'" in step
    assert "BUNDLE: ${{ steps.installed.outputs.bundle }}" in step
    assert 'installer_smoke.py launch "$BUNDLE"' in step
    # the app's first start is the one Finder makes, as after a person's install; the
    # window self test after it starts the program by its path
    assert job.index("installer_smoke.py launch") < job.index("installer_smoke.py window")


def test_the_installers_workflow_keeps_its_lines_short() -> None:
    for number, line in enumerate(INSTALLERS.splitlines(), 1):
        if line.lstrip().startswith("#"):
            assert len(line) <= 100, f"installers.yml:{number}"


# ---- the app started twice (#641) -----------------------------------------------------------

TWICE = (
    "09:00 INFO sci2audio 2.0.0 starting on darwin\n"
    "09:01 INFO running in a window on http://127.0.0.1:6\n"
    "09:02 INFO sci2audio 2.0.0 starting on darwin\n"
    "09:02 INFO another start asked: the window was brought forward\n"
    "09:02 INFO sci2audio is already running: it was asked to show itself\n"
)


def test_the_lines_the_smoke_test_reads_are_the_apps_own() -> None:
    from sci2audio.web import window

    assert smoke.ALREADY_LINE == window.ALREADY_RUNNING
    source = Path(window.__file__).read_text(encoding="utf-8")
    assert f'log.info("{smoke.FORWARD_LINE}")' in source
    assert f'log.warning("{smoke.NOT_FORWARD_LINE}: %s"' in source
    assert f'log.info("{smoke.START_LINE} on %s"' in source


@pytest.mark.parametrize(
    ("lines", "code", "problem"),
    [
        (TWICE, 0, None),
        (TWICE, 1, "the second start ended with 1, not 0"),
        (TWICE, None, "the second start did not end: it started a second app"),
        (
            TWICE.replace(smoke.ALREADY_LINE, "running in a window on http://127.0.0.1:7"),
            0,
            "2 apps started a window, not 1; "
            "the second start did not log that sci2audio runs already",
        ),
        (
            TWICE.replace(
                f"INFO {smoke.FORWARD_LINE}",
                f"WARNING {smoke.NOT_FORWARD_LINE}: COMError: gone",
            ),
            0,
            "the running app could not bring its window forward",
        ),
        (
            TWICE.replace(f"09:02 INFO {smoke.FORWARD_LINE}\n", ""),
            0,
            "the running app did not log that its window came forward",
        ),
    ],
)
def test_a_second_start_must_end_with_0_and_bring_the_first_forward(
    lines: str, code: int | None, problem: str | None
) -> None:
    assert "; ".join(smoke.twice_problems(lines, code)) == (problem or "")


class Started:
    """An app the smoke test started and left running."""

    def __init__(self, log: Path, lines: str) -> None:
        with log.open("a", encoding="utf-8") as file:
            file.write(lines)
        self.returncode: int | None = None
        self.ended = False

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.ended = True
        self.returncode = -15

    def wait(self, timeout: float) -> int | None:
        return self.returncode


def test_the_window_check_starts_the_app_twice_and_ends_the_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = tmp_path / "app.log"
    log.write_text("08:00 INFO running in a window on http://127.0.0.1:5\n", encoding="utf-8")
    first, second = TWICE.splitlines(keepends=True)[:2], TWICE.splitlines(keepends=True)[2:]
    started: list[Started] = []

    def popen(command: list[str], **kwargs: object) -> Started:
        started.append(Started(log, "".join(first)))
        return started[-1]

    def run(command: list[str], **kwargs: object) -> Ran:
        with log.open("a", encoding="utf-8") as file:
            file.write("".join(lines))
        return Ran(0)

    monkeypatch.setattr(smoke.subprocess, "Popen", popen)
    monkeypatch.setattr(smoke.subprocess, "run", run)
    lines = second
    smoke.smoke_twice_window(tmp_path / "sci2audio-app", log, timeout=5, poll=0.01)
    assert started[0].ended  # never left running for the steps after it
    # a second start that opened a window of its own: only the lines of this check count
    lines = ["09:02 INFO running in a window on http://127.0.0.1:7\n"]
    with pytest.raises(smoke.Failed, match="2 apps started a window, not 1"):
        smoke.smoke_twice_window(tmp_path / "sci2audio-app", log, timeout=5, poll=0.01)
    assert started[1].ended


def test_the_second_page_the_app_opens_presses_quit_and_no_address_is_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = tmp_path / "twice.json"
    visited: list[tuple[Path, str]] = []
    monkeypatch.setattr(smoke, "stand_in", lambda report, url: visited.append((report, url)))
    assert smoke.main(["again", str(report), "file:///run/start-1.html"]) == 0
    assert visited == []
    assert smoke.opened(report.with_suffix(".opened")) == 1
    assert smoke.main(["again", str(report), "file:///run/start-2.html"]) == 0
    assert visited == [(report, "file:///run/start-2.html")]
    assert report.with_suffix(".opened").read_text(encoding="utf-8") == "opened\nopened\n"


def test_the_smoke_test_finds_the_apps_log(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", "C:/Users/a/AppData/Local")
    assert smoke.app_log("darwin") == smoke.MAC_LOG
    assert smoke.app_log("win32") == Path("C:/Users/a/AppData/Local/sci2audio/Logs/app.log")


# ---- a file handed to the app (#640) ----------------------------------------------------------

DOCUMENT = "/documents/0123456789abcdef"


def opened_report() -> dict[str, Any]:
    report = good_report()
    report["page"] = {**report["page"], "path": DOCUMENT}  # type: ignore[dict-item]
    return report


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_the_window_report_of_an_opened_file_must_show_its_page(platform: str) -> None:
    assert smoke.window_problems(opened_report(), platform, opened=True) == []
    assert smoke.window_problems(good_report(), platform, opened=True) == [
        "the window shows '/', not the opened file's page"
    ]
    assert smoke.window_problems(opened_report(), platform) == [
        f"the window shows {DOCUMENT!r}, not the library"
    ]


def test_the_window_check_hands_the_app_its_file_after_a_double_dash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = tmp_path / "report.json"
    commands: list[list[str]] = []

    def app(command: list[str], **kwargs: object) -> Ran:
        commands.append(command)
        report.write_text(json.dumps(shown), encoding="utf-8")
        return Ran(0)

    monkeypatch.setattr(smoke.subprocess, "run", app)
    shown = opened_report()
    smoke.smoke_window(tmp_path / "sci2audio-app", report, files=[smoke.PDF])
    assert commands[-1][-2:] == ["--", str(smoke.PDF)]
    shown = good_report()  # the app started on the library: the file was not opened
    with pytest.raises(smoke.Failed, match="not the opened file's page"):
        smoke.smoke_window(tmp_path / "sci2audio-app", report, files=[smoke.PDF])


HANDED = (
    "09:00 INFO sci2audio 2.0.0 starting on win32\n"
    "09:01 INFO running in a window on http://127.0.0.1:6\n"
    "09:02 INFO sci2audio 2.0.0 starting on win32\n"
    "09:02 INFO another start handed over a file: the window shows its page\n"
    "09:02 INFO another start asked: the window was brought forward\n"
    "09:02 INFO sci2audio is already running: it was handed the files\n"
)


@pytest.mark.parametrize(
    ("lines", "problem"),
    [
        (HANDED, None),
        (
            HANDED.replace(f"09:02 INFO {smoke.OPENED_LINE}\n", ""),
            "the running app did not log that it showed the handed file's page",
        ),
        (
            HANDED.replace(smoke.HANDED_LINE, smoke.ALREADY_LINE),
            "the second start did not log that sci2audio runs already",
        ),
    ],
)
def test_a_second_start_with_a_file_must_have_the_running_app_show_its_page(
    lines: str, problem: str | None
) -> None:
    assert "; ".join(smoke.twice_problems(lines, 0, opened=True)) == (problem or "")


def test_the_window_check_starts_the_app_a_second_time_with_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = tmp_path / "app.log"
    first, second = HANDED.splitlines(keepends=True)[:2], HANDED.splitlines(keepends=True)[2:]
    commands: list[list[str]] = []

    def popen(command: list[str], **kwargs: object) -> Started:
        return Started(log, "".join(first))

    def run(command: list[str], **kwargs: object) -> Ran:
        commands.append(command)
        with log.open("a", encoding="utf-8") as file:
            file.write("".join(second))
        return Ran(0)

    monkeypatch.setattr(smoke.subprocess, "Popen", popen)
    monkeypatch.setattr(smoke.subprocess, "run", run)
    app = tmp_path / "sci2audio-app"
    smoke.smoke_twice_window(app, log, timeout=5, poll=0.01, files=[smoke.PDF])
    assert commands == [[str(app), "--", str(smoke.PDF)]]


def test_the_browser_check_starts_the_appimage_as_its_desktop_entry_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = tmp_path / "report.json"
    commands: list[list[str]] = []

    def app(command: list[str], **kwargs: object) -> Ran:
        commands.append(command)
        found = {"library": landed, "quit_in_rail": True, "quit": 202}
        report.write_text(json.dumps(found), encoding="utf-8")
        return Ran(0)

    monkeypatch.setattr(smoke.subprocess, "run", app)
    landed = DOCUMENT
    image = tmp_path / "sci2audio.AppImage"
    smoke.smoke_browser(image, report, files=[smoke.PDF])
    assert commands == [[str(image), "--open", str(smoke.PDF)]]
    landed = "/"
    with pytest.raises(smoke.Failed, match="led to '/', not the opened file's page"):
        smoke.smoke_browser(image, report, files=[smoke.PDF])


def windows_registry(folder: str) -> dict[tuple[str, str], str]:
    """The entries the installer writes (sci2audio.iss), as a fake registry."""
    classes = "Software\\Classes\\"
    application = classes + "Applications\\sci2audio-app.exe"
    command = f'"{folder}\\sci2audio-app.exe" -- "%1"'
    values = {
        (application, "FriendlyAppName"): "sci2audio",
        (application + "\\shell\\open\\command", ""): command,
        (classes + "sci2audio.document\\shell\\open\\command", ""): command,
        (classes + ".pdf", ""): "AcroExch.Document.DC",  # another program's default stays
    }
    for suffix in smoke.OPENED_TYPES:
        values[(application + "\\SupportedTypes", suffix)] = ""
        values[(classes + suffix + "\\OpenWithProgids", "sci2audio.document")] = ""
    return values


def test_the_open_with_entries_are_read_back_from_the_registry() -> None:
    folder = "C:\\Users\\runneradmin\\AppData\\Local\\Programs\\sci2audio"
    values = windows_registry(folder)
    read = lambda key, name: values.get((key, name))  # noqa: E731
    assert smoke.registered_problems(Path(folder.replace("\\", "/")), read) == []
    assert smoke.registered_problems(Path(folder.upper().replace("\\", "/")), read) == []
    del values[("Software\\Classes\\.md\\OpenWithProgids", "sci2audio.document")]
    values[("Software\\Classes\\.txt", "")] = "sci2audio.document"
    assert smoke.registered_problems(Path(folder), read) == [
        "HKCU\\Software\\Classes\\.md\\OpenWithProgids sci2audio.document is None, not ''",
        "sci2audio is the default for .txt",
    ]


def test_after_the_uninstaller_no_open_with_entry_is_left() -> None:
    values: dict[tuple[str, str], str] = {("Software\\Classes\\.pdf", ""): "AcroExch.Document.DC"}
    read = lambda key, name: values.get((key, name))  # noqa: E731
    assert smoke.registered_problems(None, read) == []
    values[("Software\\Classes\\.epub\\OpenWithProgids", "sci2audio.document")] = ""
    assert smoke.registered_problems(None, read) == [
        "HKCU\\Software\\Classes\\.epub\\OpenWithProgids sci2audio.document is '', not None"
    ]


def test_the_open_with_lines_the_smoke_test_reads_are_the_apps_own() -> None:
    from sci2audio.web import window

    assert smoke.HANDED_LINE == window.HANDED
    source = Path(window.__file__).read_text(encoding="utf-8")
    assert f'log.info("{smoke.OPENED_LINE}")' in source


def test_the_apple_event_line_the_smoke_test_reads_is_the_apps_own() -> None:
    from sci2audio.web import window

    source = Path(window.__file__).read_text(encoding="utf-8")
    assert f'log.info("{smoke.APPLE_EVENT_LINE}")' in source


def test_the_uninstall_check_looks_for_open_with_entries_left_behind() -> None:
    step = INSTALLERS[INSTALLERS.index("The uninstaller keeps the person's files") :]
    step = step[: step.index('echo "Uninstalled')]
    assert step.index("unins000.exe") < step.index("installer_smoke.py unregistered")


def test_bundled_ffmpeg_can_change_qwen_speed() -> None:
    script = (PACKAGING / "ffmpeg" / "build.sh").read_text(encoding="utf-8")
    enabled = components(script.split())
    assert ("filter", "atempo") in enabled
    for kind in ("demuxer", "decoder", "encoder", "muxer"):
        assert (kind, "pcm_f32le") in enabled
