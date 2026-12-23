"""Private offline MLX subprocess. Run only with the optional Qwen environment."""

import base64
import contextlib
import json
import os
import sys
import time
from pathlib import Path


def design(root: Path) -> None:
    import mlx.core as mx  # type: ignore[reportMissingImports]
    import numpy as np
    import soundfile as sf  # type: ignore[reportMissingImports]
    from mlx_audio.tts.utils import load_model  # type: ignore[reportMissingImports]

    model = load_model(str(root / "design"))
    text = (
        "Das Forschungsteam untersuchte, wie sich die Dauer einer Pause auf die Aufmerksamkeit "
        "auswirkt. An drei aufeinanderfolgenden Tagen lösten die Teilnehmenden kurze Aufgaben. "
        "Die Ergebnisse wurden anschließend miteinander verglichen."
    )
    styles = {
        "F1": (
            42,
            "Eine erfahrene deutsche Wissenschaftlerin, etwa 45 Jahre alt, mit einer klaren, "
            "etwas tieferen Frauenstimme. Sie liest einen Methodenteil in neutralem Hochdeutsch. "
            "Ruhig, nüchtern und flüssig, mit sehr kleinen natürlichen Tonhöhenbewegungen, "
            "sparsamer Betonung und weichen Satzenden.",
        ),
        "M2": (
            116,
            "A man with a very clear natural male speaking voice. He is a 38 year old "
            "German scientist speaking standard German. Medium male register. He reads quickly "
            "but evenly with restrained intonation and brief pauses.",
        ),
    }
    refs = root / "refs"
    refs.mkdir()
    for name, (seed, prompt) in styles.items():
        mx.random.seed(seed)
        result = next(
            model.generate_voice_design(
                text=text, instruct=prompt, language="german", temperature=0.62, max_tokens=440
            )
        )
        audio = np.asarray(result.audio).reshape(-1)
        if result.token_count >= 440 or not np.isfinite(audio).all() or not np.any(audio):
            raise ValueError("Invalid Qwen reference")
        sf.write(refs / f"{name}.wav", audio, 24000, subtype="PCM_16")
        (refs / f"{name}.txt").write_text(text, encoding="utf-8")


def main(root: Path) -> None:
    start = time.monotonic()
    os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", TRANSFORMERS_OFFLINE="1")
    if sys.argv[1] == "--design":
        design(root)
        return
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
        main(Path(sys.argv[-1]))
