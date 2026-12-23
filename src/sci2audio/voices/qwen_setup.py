"""Install the optional offline German voice worker from a fixed, consented plan."""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from sci2audio.voices import download, qwen
from sci2audio.voices.download import DownloadError, DownloadPlan, Fetch, Progress, RemoteFile

Tick = Callable[[], None]


def supported() -> bool:
    if sys.platform != "darwin" or platform.machine() != "arm64":
        return False
    return int(platform.mac_ver()[0].split(".")[0] or 0) >= 15


def offered() -> bool:
    return (
        supported()
        and not os.getenv("SCI2AUDIO_QWEN_HOME")
        and not os.path.lexists(qwen.DATA / "qwen")
    )


def files() -> tuple[RemoteFile, ...]:
    manifest = Path(__file__).with_name("qwen_files.json")
    return (
        *(f for f in download.download_plan().files if f.pack == download.GERMAN),
        *(RemoteFile(**row) for row in json.loads(manifest.read_text(encoding="utf-8"))),
    )


def plan() -> DownloadPlan:
    items = files()
    return DownloadPlan(
        items, sum(f.size for f in items), tuple(dict.fromkeys(f.licence for f in items))
    )


def _run(python: Path, args: list[str], tick: Tick) -> None:
    # The worker must not inherit pip settings, a frozen app's libraries or a model mirror.
    env = {k: os.environ[k] for k in ("HOME", "TMPDIR", "LANG") if k in os.environ}
    env.update(PATH="/usr/bin:/bin", PIP_CONFIG_FILE=os.devnull)
    deadline = time.monotonic() + 600
    with subprocess.Popen(  # noqa: S603 - verified private interpreter, fixed arguments
        [str(python), "-I", *args],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) as worker:
        try:
            while worker.poll() is None:
                tick()
                if time.monotonic() >= deadline:
                    raise DownloadError("Qwen setup timed out")
                time.sleep(0.25)
            if worker.returncode:
                raise DownloadError(f"Qwen setup failed during {args[1]} ({worker.returncode})")
        finally:
            if worker.poll() is None:
                worker.kill()


def prepare(root: Path, tick: Tick) -> None:
    archive = root / "runtime.tar.gz"
    with tarfile.open(archive, "r:gz") as runtime:
        runtime.extractall(root, filter="data")
    archive.unlink()
    (root / "python").rename(root / "venv")
    python = root / "venv/bin/python"
    wheels = root / "wheels"
    _run(
        python,
        [
            "-m",
            "pip",
            "--isolated",
            "--disable-pip-version-check",
            "install",
            "--no-index",
            "--no-cache-dir",
            "--no-deps",
            "--no-compile",
            *sorted(str(path) for path in wheels.glob("*.whl")),
        ],
        tick,
    )
    shutil.rmtree(wheels)
    # Both pinned models use identical tokenizer files. Avoid a second 682 MB download.
    design = root / "design"
    for src in (root / "base").rglob("*"):
        dest = design / src.relative_to(root / "base")
        if src.is_file() and not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.hardlink_to(src)
    _run(
        python, [str(Path(qwen.__file__).with_name("qwen_worker.py")), "--design", str(root)], tick
    )
    shutil.rmtree(design)
    if not qwen.complete(root):
        raise DownloadError("Incomplete Qwen installation")


def install(models_dir: Path, fetch: Fetch | None, progress: Progress, tick: Tick) -> None:
    if not offered():
        raise DownloadError("Qwen setup unavailable or already installed")
    qwen.DATA.mkdir(parents=True, exist_ok=True)
    target = qwen.DATA / "qwen"
    with tempfile.TemporaryDirectory(dir=qwen.DATA, prefix=".qwen-") as stage:
        root = Path(stage) / "pack"
        items = files()

        def folder(f: RemoteFile) -> Path:
            return models_dir if f.pack == download.GERMAN else root

        download.fetch_files(items, folder, progress, fetch)
        tick()
        try:
            prepare(root, tick)
        except (tarfile.TarError, OSError) as exc:
            raise DownloadError(f"Cannot prepare Qwen files: {exc}") from exc
        tick()
        if os.path.lexists(target):
            raise DownloadError("Qwen folder already exists")
        root.rename(target)
