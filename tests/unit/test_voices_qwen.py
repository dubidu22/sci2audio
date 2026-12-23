"""Offline checks for the optional German Qwen engine (no MLX or GPU needed)."""

from pathlib import Path

import numpy as np
import pytest

from sci2audio.app import voice
from sci2audio.voices import EngineError, InvalidInputError, ModelNotFoundError, qwen, speak_to_wav


def test_disabled_and_incomplete(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SCI2AUDIO_QWEN_HOME", raising=False)
    assert qwen.discover(tmp_path, "darwin", "arm64") is None
    monkeypatch.setenv("SCI2AUDIO_QWEN_HOME", str(tmp_path))
    assert qwen.discover(tmp_path, "darwin", "arm64") is None
    engine = qwen.LocalEngine(tmp_path, lambda: pytest.fail("unexpected Kokoro"), qwen.QWEN)
    with pytest.raises(ModelNotFoundError):
        engine.start()
    assert engine.worker is None


def test_voice_selection_and_cache_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "refs").mkdir()
    for name in ("F1", "M2"):
        for ext in ("wav", "txt"):
            (tmp_path / "refs" / f"{name}.{ext}").write_bytes(name.encode())
    monkeypatch.setattr(qwen, "HOME", tmp_path)
    monkeypatch.setattr(voice, "VOICES", voice.VOICES + qwen.QWEN)
    source = voice.kokoro_voice(tmp_path)
    assert source.voice_for("qwen_f1", "de") == "qwen_f1"
    assert source.voice_for("qwen_m2", "de-DE") == "qwen_m2"
    assert source.voice_for("qwen_m2", "en") == source.default_voice
    assert source.voice_for("", "de") == "dm_thorsten"
    assert source.engine_of("qwen_m2") == "qwen3-mlx"
    assert source.engine_of("dm_thorsten") == "kokoro"
    (tmp_path / "refs/F1.wav").write_bytes(b"new")
    new = voice.kokoro_voice(tmp_path)
    assert new.version_of("qwen_f1") != source.version_of("qwen_f1")
    assert new.version_of("qwen_m2") == source.version_of("qwen_m2")


def test_lifecycle_and_routing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    engine = qwen.LocalEngine(tmp_path, lambda: pytest.fail("unexpected Kokoro"), qwen.QWEN)
    session = engine.createSession()
    assert engine.worker is None
    spoken = []

    def synth(key: str, text: str) -> bytes:
        spoken.append((key, text))
        return np.full(24000, 0.1, dtype="<f4").tobytes()

    monkeypatch.setattr(engine, "speak", synth)
    out = tmp_path / "sample.wav"
    for key in ("qwen_f1", "qwen_m2"):
        assert speak_to_wav(session, "Ein Satz.", key, out) == 1
        assert spoken[-1] == (key, "Ein Satz.")
    with pytest.raises(InvalidInputError):
        speak_to_wav(session, "Test", "qwen_m2", out, speed=float("nan"))
    with pytest.raises(InvalidInputError):
        speak_to_wav(session, " ", "qwen_m2", out)
    session.dispose()
    with pytest.raises(EngineError):
        speak_to_wav(session, "Test", "qwen_f1", out)
    engine.dispose()
    engine.dispose()
    with pytest.raises(EngineError):
        engine.createSession()


def test_bounded_text_and_pauses() -> None:
    text = "Lange Sätze. " * 89 + "X" * 510
    parts = list(qwen.pieces(text))
    assert "".join(parts) == text
    assert max(map(len, parts)) <= 320
    a = np.zeros(72000, dtype="<f4")
    a[16000:20000] = 0.4
    a[49000:53000] = -0.5
    b = np.frombuffer(qwen._pauses(a.tobytes()), dtype="<f4")
    assert len(b) < len(a)
    assert np.array_equal(a[a != 0], b[b != 0])


def test_worker_reuses_model_between_voices(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Use a tiny stand-in to exercise the actual worker pipes without a GPU."""
    import sys

    if sys.platform == "win32":
        pytest.skip("MLX uses POSIX subprocess pipes")
    python = tmp_path / "venv/bin/python"
    python.parent.mkdir(parents=True)
    python.symlink_to(sys.executable)
    model = tmp_path / "base/model.safetensors"
    model.parent.mkdir()
    model.touch()
    worker = tmp_path / "qwen_worker.py"
    worker.write_text(
        """import base64, json, struct, sys
print(json.dumps({"startup":0.2}),flush=True)
for line in sys.stdin:
    key = json.loads(line)["voice"]
    pcm = struct.pack("<f", .25 if key == "qwen_f1" else -.25) * 2400
    print(json.dumps({"audio":base64.b64encode(pcm).decode()}),flush=True)
""",
        encoding="utf-8",
    )
    monkeypatch.setattr(qwen, "__file__", str(tmp_path / "qwen.py"))
    engine = qwen.LocalEngine(tmp_path, lambda: pytest.fail("unexpected Kokoro"), qwen.QWEN)
    try:
        assert np.frombuffer(engine.speak("qwen_f1", "Äpfel"), dtype="<f4")[0] == 0.25
        first = engine.worker
        assert first is not None
        assert np.frombuffer(engine.speak("qwen_m2", "Öl"), dtype="<f4")[0] == -0.25
        assert engine.worker is first
    finally:
        engine.dispose()
    assert first.returncode == 0


def test_macos_finds_the_optional_pack_without_a_launcher(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SCI2AUDIO_QWEN_HOME", raising=False)
    root = tmp_path / "qwen"
    for name in [
        "venv/bin/python",
        "base/model.safetensors",
        "base/config.json",
        "base/speech_tokenizer/model.safetensors",
        "base/speech_tokenizer/config.json",
        "base/vocab.json",
        "base/merges.txt",
        "base/tokenizer_config.json",
        "base/generation_config.json",
        "base/preprocessor_config.json",
        "base/speech_tokenizer/preprocessor_config.json",
        "base/speech_tokenizer/configuration.json",
        "refs/F1.wav",
        "refs/F1.txt",
        "refs/M2.wav",
        "refs/M2.txt",
    ]:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"file")
    (root / "venv/bin/python").chmod(0o755)
    assert qwen.discover(tmp_path, "darwin", "arm64") == root
    assert qwen.discover(tmp_path, "darwin", "x86_64") is None
    assert qwen.discover(tmp_path, "linux", "arm64") is None
    (root / "refs/M2.txt").unlink()
    assert qwen.discover(tmp_path, "darwin", "arm64") is None
