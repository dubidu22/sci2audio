"""Optional German MLX voices. A single isolated worker lives as long as the engine."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import platform
import selectors
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import numpy as np
import platformdirs

from sci2audio.voices.engine import API_VERSION, Engine, EngineSession
from sci2audio.voices.errors import EngineError, InvalidInputError, ModelNotFoundError
from sci2audio.voices.kokoro_engine import SAMPLE_RATE, _speed
from sci2audio.voices.letters import letter_speed, plain_letters
from sci2audio.voices.types import (
    PCM_FLOAT32,
    Duration,
    SynthesisRequest,
    SynthesizedAudio,
    VoiceInfo,
)

QWEN = (
    VoiceInfo(id="qwen_f1", name="Qwen F1", language="de-DE", gender="female"),
    VoiceInfo(id="qwen_m2", name="Qwen M2", language="de-DE", gender="male"),
)
REFS = {"qwen_f1": "F1", "qwen_m2": "M2"}


def discover(data: Path, system: str, machine: str) -> Path | None:
    """Only the account's own installation can supply an executable, never a project."""
    if system != "darwin" or machine != "arm64":
        return None
    home = os.environ.get("SCI2AUDIO_QWEN_HOME")
    root = Path(home).expanduser() if home else data / "qwen"
    return root if complete(root) else None


def complete(root: Path) -> bool:
    if not root.is_absolute() or not os.access(root / "venv/bin/python", os.X_OK):
        return False
    files = [
        "base/model.safetensors",
        "base/config.json",
        "base/merges.txt",
        "base/vocab.json",
        "base/tokenizer_config.json",
        "base/generation_config.json",
        "base/preprocessor_config.json",
        "base/speech_tokenizer/model.safetensors",
        "base/speech_tokenizer/config.json",
        "base/speech_tokenizer/preprocessor_config.json",
        "base/speech_tokenizer/configuration.json",
    ]
    files.extend(f"refs/{name}.{ext}" for name in REFS.values() for ext in ("txt", "wav"))
    return all((root / file).is_file() for file in files)


DATA = platformdirs.user_data_path("sci2audio", appauthor=False)


def home() -> Path | None:
    return discover(DATA, sys.platform, platform.machine())


def versions(root: Path) -> dict[str, str]:
    result = {}
    for key, name in REFS.items():
        digest = hashlib.sha256()
        for ext in ("wav", "txt"):
            digest.update((root / "refs" / f"{name}.{ext}").read_bytes())
        result[key] = f"qwen3-base-1.7b-4bit@37e955a1deb8;mlx-audio 0.6.13;v1;{digest.hexdigest()}"
    return result


def pieces(text: str, limit: int = 320) -> Iterator[str]:
    """Bound the autoregressive decoder's context, preferring sentence boundaries."""
    while len(text) > limit:
        cut = max(text.rfind(mark, 0, limit) for mark in (". ", "? ", "! ", "; "))
        if cut < limit // 3:
            cut = text.rfind(" ", 0, limit) + 1 or limit
        else:
            cut += 2  # retain the separator with the preceding sentence
        yield text[:cut]
        text = text[cut:]
    if text:
        yield text


def _pauses(data: bytes) -> bytes:
    """Keep up to 650 ms inside a sentence, 120/200 ms at chunk boundaries."""
    samples = np.frombuffer(data, dtype="<f4")
    active = np.flatnonzero(np.abs(samples) > 0.003)
    if not active.size:
        raise EngineError("Qwen returned silence")
    start = max(0, int(active[0]) - round(0.12 * SAMPLE_RATE))
    keep = round(0.325 * SAMPLE_RATE)
    out = []
    for gap in np.flatnonzero(np.diff(active) > 2 * keep):
        out.append(samples[start : active[gap] + keep])
        start = active[gap + 1] - keep
    out.append(samples[start : active[-1] + round(0.2 * SAMPLE_RATE)])
    return np.concatenate(out).tobytes()


def _pace(data: bytes, speed: float) -> bytes:
    if speed == 1:
        return data
    import imageio_ffmpeg

    fmt = ["-f", "f32le", "-ar", str(SAMPLE_RATE), "-ac", "1"]
    return subprocess.run(  # noqa: S603 - fixed ffmpeg with validated numeric tempo
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-v",
            "error",
            *fmt,
            "-i",
            "pipe:0",
            "-af",
            f"atempo={speed}",
            *fmt,
            "pipe:1",
        ],
        input=data,
        capture_output=True,
        check=True,
        timeout=60,
    ).stdout


class LocalEngine:
    api_version = API_VERSION

    def __init__(self, root: Path, fallback: Callable[[], Engine], voices: tuple[VoiceInfo, ...]):
        self.root = root
        self.fallback = fallback
        self.voices = voices
        self.kokoro: Engine | None = None
        self.worker: subprocess.Popen[bytes] | None = None
        self.lock = threading.RLock()
        self.closed = False
        self.startup: float | None = None

    def check(self) -> None:
        if self.closed:
            raise EngineError("Engine disposed")

    def createSession(self) -> EngineSession:
        self.check()
        return LocalSession(self)

    def listVoices(self) -> tuple[VoiceInfo, ...]:
        self.check()
        return self.voices

    def _read(self) -> dict[str, str]:
        if not self.worker or not self.worker.stdout:
            raise EngineError("Missing Qwen output pipe")
        with selectors.DefaultSelector() as selector:
            selector.register(self.worker.stdout, selectors.EVENT_READ)
            if not selector.select(300):
                raise EngineError("Qwen timed out after five minutes")
        line = self.worker.stdout.readline(32_000_000)
        if not line:
            raise EngineError("Qwen exited. Check the local MLX environment and model files.")
        return json.loads(line)

    def start(self) -> None:
        with self.lock:
            self.check()
            if self.worker is not None:
                return
            python = self.root / "venv/bin/python"
            if not python.is_file() or not (self.root / "base/model.safetensors").is_file():
                raise ModelNotFoundError("Qwen needs a local Base model and MLX environment")
            try:
                self.worker = subprocess.Popen(  # noqa: S603 - explicit local runtime
                    [
                        str(python),
                        "-I",
                        str(Path(__file__).with_name("qwen_worker.py")),
                        str(self.root),
                    ],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                )
                self.startup = float(self._read()["startup"])
            except Exception as exc:
                self._stop()
                raise EngineError(f"Unable to load Qwen: {exc}") from exc

    def speak(self, voice: str, text: str) -> bytes:
        with self.lock:
            self.start()
            if not self.worker or not self.worker.stdin:
                raise EngineError("Missing Qwen input pipe")
            try:
                line = json.dumps({"voice": voice, "text": text}) + "\n"
                self.worker.stdin.write(line.encode())
                self.worker.stdin.flush()
                return base64.b64decode(self._read()["audio"], validate=True)
            except Exception as exc:
                self._stop()
                raise EngineError(f"Qwen synthesis failed: {exc}") from exc

    def _stop(self) -> None:
        worker, self.worker = self.worker, None
        if worker:
            with worker:
                if worker.stdin:
                    with contextlib.suppress(OSError):
                        worker.stdin.close()
                try:
                    worker.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    worker.kill()

    def dispose(self) -> None:
        with self.lock:
            if not self.closed:
                self.closed = True
                self._stop()
                if self.kokoro:
                    self.kokoro.dispose()


class LocalSession:
    def __init__(self, engine: LocalEngine):
        self.engine = engine
        self.other: EngineSession | None = None
        self.closed = False

    def synthesize(self, request: SynthesisRequest) -> SynthesizedAudio:
        self.engine.check()
        if self.closed:
            raise EngineError("Session disposed")
        voice = request.voice.key
        if voice not in REFS:
            if not self.other:
                with self.engine.lock:
                    if not self.engine.kokoro:
                        self.engine.kokoro = self.engine.fallback()
                    self.other = self.engine.kokoro.createSession()
            return self.other.synthesize(request)
        text = plain_letters(" ".join(request.text.split()))
        if not text or request.format != PCM_FLOAT32:
            raise InvalidInputError("Qwen needs text and raw float32 output")
        speed = _speed(request.parameters.values.get("speed", 1.0))
        letter_speed(request.parameters.values.get("letter_speed", 1.0))
        data = b"".join(
            _pauses(self.engine.speak(voice, part.strip())) for part in pieces(text) if part.strip()
        )
        try:
            data = _pace(data, speed)
            samples = np.frombuffer(data, dtype="<f4")
            if not samples.size or not np.isfinite(samples).all():
                raise ValueError("invalid PCM")
        except Exception as exc:
            raise EngineError(f"Invalid Qwen audio: {exc}") from exc
        return SynthesizedAudio(
            data, PCM_FLOAT32, Duration(samples.size / SAMPLE_RATE), SAMPLE_RATE
        )

    def dispose(self) -> None:
        if not self.closed:
            self.closed = True
            if self.other:
                self.other.dispose()
