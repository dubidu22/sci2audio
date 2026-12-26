# Optional German narration on Apple silicon

## Download from sci2audio

On an Apple silicon Mac running macOS 15 or later, open **Voices** and click **Download Qwen**. The button starts the download and grants consent for that pack only. Review **Files and licences** first if you like. No Terminal, Python installation or API key is needed.

- Allow 6 GB of free space. A clean setup downloads about 4.4 GB, including the German Kokoro pack. Existing verified German files are reused.
- GitHub and its release servers supply the standalone Python runtime. The Python Package Index file server supplies the wheels. Hugging Face and its storage servers supply the models. Each file has a pinned SHA-256 digest. No document text, audio or voice samples are sent.
- Setup installs the verified wheels offline, generates F1 and M2 locally from a fixed German passage, then removes the temporary VoiceDesign model. The same seeds and descriptions can produce slightly different voices on different computers.
- Cancel on the progress page. If setup fails or is cancelled, return to **Voices** and try again. A new attempt downloads the optional files again. An existing Qwen folder or an explicit runtime override takes precedence and is never replaced.

Open a German text and go to **Step 2**. Choose **Kokoro · Thorsten**, **Qwen F1** or **Qwen M2**. Use **Listen** to preview a sentence and adjust the speed before making the audiobook. Arrow keys move between voices.

Kokoro stays the default. The separate letter pace applies only to Kokoro. Qwen uses the same speed for words and spelled letters.

## Existing installations and removal

The local runtime, Base model and references live under `~/Library/Application Support/sci2audio/qwen` in `venv`, `base` and `refs`. A trusted existing installation with the same layout can be linked there or selected with the absolute path in `SCI2AUDIO_QWEN_HOME`. Install the standard German pack too if using an existing runtime. To disable Qwen, quit, move the folder or link elsewhere, unset any override and restart. Keep your own references private.

## Operation

A local worker loads the model on the first Qwen request and keeps it for later requests. It reads the reference pair for each request. Text goes through a local pipe. The worker uses offline mode, splits long requests at up to 320 characters and returns mono audio. The app trims long silences and adjusts speed with FFmpeg. Each reference pair has its own cache key. The command-line voice IDs are `qwen_f1` and `qwen_m2`.

Check names, numbers and short fragments before relying on long recordings. The synthetic voice and pronunciation can vary between sentences.
