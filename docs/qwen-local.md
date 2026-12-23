# Optional German narration on Apple silicon

Install the German voice pack on the Voices page. With the optional Qwen runtime and two reference pairs installed, open a German text and go to **Step 2**. Choose **Kokoro · Thorsten**, **Qwen F1** or **Qwen M2**. Use **Listen** to preview a sentence and adjust the speed before making the audiobook. Arrow keys move between voices.

Kokoro stays the default. The letter pace setting applies only to Kokoro. Qwen uses the same speed for words and spelled letters. German text uses the chosen German voice. The existing language rules still apply to other documents.

## One-time local setup

F1 and M2 are local names for synthetic reference voices. The app does not ship the model, Python runtime, recordings or transcripts. Use only a trusted runtime and audio you have permission to use. The following commands need uv and fetch the Python packages and model over the internet. Skip these downloads if you have the matching installation already.

```sh
root="$HOME/Library/Application Support/sci2audio/qwen"
mkdir -p "$root/refs"
uv venv --python 3.12 "$root/venv"
uv pip install --python "$root/venv/bin/python" mlx-audio==0.6.13 soundfile==0.14.0
"$root/venv/bin/python" - "$root" <<'PY'
import sys
from pathlib import Path
from huggingface_hub import snapshot_download
snapshot_download("mlx-community/Qwen3-TTS-12Hz-1.7B-Base-4bit",
                  revision="37e955a1deb861c088ae5f3a67043185f3d1a60c",
                  local_dir=Path(sys.argv[1]) / "base",
                  allow_patterns=["*.json", "*.txt", "*.safetensors"])
PY
```

Place F1.wav, F1.txt, M2.wav and M2.txt in the refs folder. Use short, clean 24 kHz mono PCM WAV clips with matching UTF-8 German transcripts. Keep the model revision and runtime above. For an existing installation, the qwen directory can be a symbolic link to the trusted folder containing base, venv and refs. For command-line use, SCI2AUDIO_QWEN_HOME can point to an absolute path instead.

Restart sci2audio normally after setup or after changing references. To turn off the add-on, quit, move the qwen folder or its link out of the app data folder, unset any override and restart. Missing files leave the standard voices available.

## Operation

A local worker loads the model on the first Qwen request and keeps it for later requests. It reads the reference pair for each request. Text goes through a local pipe. The worker uses offline mode, splits long requests at up to 320 characters and returns mono audio. The app trims long silences and adjusts speed with FFmpeg. Each reference pair has its own cache key. The command-line voice IDs are `qwen_f1` and `qwen_m2`.

Check names, numbers and short fragments before relying on long recordings. The synthetic voice and pronunciation can vary between sentences.
