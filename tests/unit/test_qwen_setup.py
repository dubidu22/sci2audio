"""One-click Qwen setup uses only fixed, consented files and publishes atomically."""

import hashlib
from pathlib import Path
from typing import Any

import pytest

from sci2audio.voices import DownloadError, RemoteFile, qwen, qwen_setup
from sci2audio.web.tasks import plan_digest


def test_separate_plan_includes_runtime_and_german_pack() -> None:
    plan = qwen_setup.plan()
    assert plan.total_bytes == sum(f.size for f in plan.files)
    assert 4_000_000_000 < plan.total_bytes < 4_600_000_000
    assert all(f.url.startswith("https://") and len(f.sha256) == 64 for f in plan.files)
    assert len({f.target for f in plan.files}) == len(plan.files)
    assert {"runtime.tar.gz", "base/model.safetensors", "design/model.safetensors"} <= {
        f.target for f in plan.files
    }
    assert any("thorsten.pt" in f.target for f in plan.files)
    assert not any(f.target.startswith("refs/") for f in plan.files)
    assert plan_digest(plan) != plan_digest(qwen_setup.download.download_plan())


def test_install_checks_files_and_retries_without_overwriting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "qwen"
    monkeypatch.setattr(qwen, "DATA", tmp_path)
    monkeypatch.setattr(qwen_setup, "supported", lambda: True)
    monkeypatch.delenv("SCI2AUDIO_QWEN_HOME", raising=False)
    data = b"small"
    file = RemoteFile(
        "https://example.test/voice", "base/test", 5, hashlib.sha256(data).hexdigest(), "MIT"
    )
    monkeypatch.setattr(qwen_setup, "files", lambda: (file,))
    received = b"wrong"

    def fetch(url: str, out: Any, on_bytes: Any) -> None:
        assert url == file.url
        out.write(received)
        on_bytes(len(received))

    def prepare(root: Path, tick: Any) -> None:
        assert not target.exists()
        assert (root / "base/test").read_bytes() == data
        (root / "ready").touch()

    monkeypatch.setattr(qwen_setup, "prepare", prepare)

    def install() -> None:
        qwen_setup.install(tmp_path / "models", fetch, lambda *_: None, lambda: None)

    with pytest.raises(DownloadError, match="checksum"):
        install()
    assert not target.exists()
    received = data

    def cancel() -> None:
        raise InterruptedError

    with pytest.raises(InterruptedError):
        qwen_setup.install(tmp_path / "models", fetch, lambda *_: None, cancel)
    assert not target.exists()
    install()
    assert (target / "ready").exists()
    assert not qwen_setup.offered()
    with pytest.raises(DownloadError):
        install()
    assert (target / "ready").exists()
