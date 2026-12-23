"""Private offline MLX subprocess. Run only with the optional Qwen environment."""

import base64
import contextlib
import json
import os
import sys
import time
from pathlib import Path


def main(root: Path) -> None:
    start = time.monotonic()
    os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", TRANSFORMERS_OFFLINE="1")
    # MLX and mlx-audio are installed in the isolated worker environment.
    import mlx.core as mx  # type: ignore[reportMissingImports]
    import numpy as np
    from mlx_audio.tts.utils import load_model  # type: ignore[reportMissingImports]

    model = load_model(str(root / "base"))
    if not model.speech_tokenizer.has_encoder or model.sample_rate != 24000:
        raise ValueError("Expected Qwen3-TTS Base 12Hz with a reference encoder")
    refs = root / "refs"
    print(json.dumps({"startup": time.monotonic() - start}), file=sys.__stdout__, flush=True)
    for line in sys.stdin:
        request = json.loads(line)
        name = {"qwen_f1": "F1", "qwen_m2": "M2"}[request["voice"]]
        text = request["text"]
        limit = max(120, 3 * len(text) + 60)
        mx.random.seed(42)
        results = model.generate(
            text=text,
            ref_audio=str(refs / f"{name}.wav"),
            ref_text=(refs / f"{name}.txt").read_text(encoding="utf-8").strip(),
            lang_code="german",
            temperature=0.6,
            max_tokens=limit,
        )
        parts = []
        for result in results:
            if result.token_count >= limit:
                raise RuntimeError("speech hit the generation limit")
            parts.append(np.asarray(result.audio, dtype="<f4").reshape(-1))
        audio = np.concatenate(parts)
        if not np.isfinite(audio).all() or not np.any(audio):
            raise RuntimeError("invalid speech data")
        print(
            json.dumps({"audio": base64.b64encode(audio).decode("ascii")}),
            file=sys.__stdout__,
            flush=True,
        )


if __name__ == "__main__":
    with contextlib.redirect_stdout(sys.stderr):
        main(Path(sys.argv[1]))
