## One-paragraph summary

The voices stage (`src/sci2audio/voices/`) turns one piece of text into speech. That piece is an "utterance" from textprep: a sentence, or one piece of a long sentence. It works through a small plugin contract copied from the MIT-licensed Abogen project. Kokoro-82M is the only engine behind that contract. It has 28 English voices and one German voice, `dm_thorsten`, which is Kokoro-82M fine-tuned by Thorsten-Voice. Every chunk becomes a 16-bit mono WAV file at 24 kHz in the job's chunk cache (`chunks/<ab>/<key>.wav`).

The output stage (`src/sci2audio/output/`) never sees the document. It gets a list of `Spoken` chunks, `Chapter` starts, `BookInfo` and `OutputSettings`. From those it plans a timeline that is exact to the sample. It then streams the WAV samples, with zero-sample silence for the pauses, into ffmpeg's stdin. The results are:
- one MP3 per chapter;
- one M4B with chapter marks;
- optional SRT and WebVTT subtitles;
- a `<book>.readalong.json` file that ties every stretch of audio back to the original characters.

On request it also builds the whole book as one M4B or as one MP3 with ID3 chapter frames.

There is one network call in this area: the voice download, which the user starts. It fetches files pinned by revision and sha256 from huggingface.co and github.com, and both hosts redirect to their download servers.

## Why it exists (the problem it solves, in the user's terms)

- **Any player, with chapters you can jump to.** That means MP3 for simple players and M4B for audiobook apps (`output/__init__.py:1-3`).
- **A browser player that highlights what is being read.** That needs exact times for each chunk and a pointer back into the document. This is the read-along file (`output/readalong.py:1-11`).
- **Offline, free and legally clean.** The voice files are downloaded once, after you agree, from pinned sources with known licences. Nothing else goes online:
  - Hugging Face is forced offline (`voices/runtime.py:16-23`).
  - ffmpeg may only open files and pipes (`output/ffmpeg.py:21`).
  - The conformance suite blocks the network while an engine is built and while it speaks (`testing/voices.py:1-8`).
- **German as well as English.** kokoro 0.9.4 has no German language code, so sci2audio builds the German pipeline itself (`voices/kokoro_german.py:1-27`).
- **Abbreviations like "NLP" spoken slowly enough to follow.** That is the `letter_speed` parameter (`voices/letters.py:1-23`).

## How it works, step by step

1. **The user agrees to the download.**
   - CLI: `_download` (`cli.py:1109`) prints `describe_download(plan, missing, models)` (`cli.py:1080`) to stderr. That text lists files, sizes, hosts, redirect servers and licences. The CLI then asks `Download about {size} now? [y/N]`. `--yes` agrees on the command line, and `--language` picks the packs.
   - Web: `GET /voices` returns the plan with a digest, the hosts (`plan_hosts`, which adds the redirect hosts) and the licences. `POST /voices/download` needs `consent` and a matching plan digest; otherwise it answers 422 or 409 (`web/api.py:1505-1541`). It runs `voices_work`, which calls `download_voice_files(models_dir, progress=…, fetch=…)` with no `languages`, so every missing pack is fetched (`web/tasks.py:397-410`).
2. **The plan.** `download_plan(languages)` (`voices/download.py:232`) lists every `RemoteFile` with its URL, target, size, sha256, licence, `unpack` flag and pack (`"en"` or `"de"`).
3. **The fetch.** `download_voice_files` (`download.py:396`) first skips every file that is already in place: right size and right sha256, or, for the spaCy wheel, its unpacked `RECORD` file. For each of the rest it calls `_download_one` (`:358`), which:
   - streams the file into `<name>.part` with `requests` (timeouts 15 s to connect, 60 s between chunks, `:125`);
   - stops if more bytes arrive than the listed size (`:373`);
   - checks the sha256 (`:382-387`);
   - renames the file into place with `os.replace`, or, for the spaCy wheel, unpacks it with `_unpack_wheel` (`:340`). `_unpack_wheel` refuses absolute, `..` or backslash paths, extracts into a temporary folder beside the target, then renames that folder.

   Disk-full and vanished-folder errors become a `DownloadError` with a plain message (`_disk_error`, `:325`).
4. **The models folder.** By default this is `platformdirs.user_data_path("sci2audio", appauthor=False) / "models"` (`app/config.py:58-61`, D-164). Its layout is `kokoro-82m/<rev>/…`, `spacy/en_core_web_sm-3.8.0/` and `kokoro-82m-de-thorsten/<rev>/…` (`download.py:28-32`).
5. **The app wraps the engine.** `kokoro_voice(models_dir)` (`app/voice.py:124`) returns a `VoiceSource`. Its `make` is `lambda: create_kokoro_engine(models_dir)`. It also gives a version per voice for the cache keys (German has its own version, D-471) and an `installed` check per voice.
6. **Engine creation.** `create_kokoro_engine` (`voices/kokoro_engine.py:238`) does four things:
   - It checks which packs are installed (`installed_languages`) and raises `ModelNotFoundError` if none is.
   - It calls `prepare_environment` (`runtime.py:26`). That sets `PYTORCH_ENABLE_MPS_FALLBACK=1` and `HF_HUB_OFFLINE=1` and appends the spaCy folder to the end of `sys.path`.
   - It builds a `KokoroEngine`.
   - It loads the pipeline for the configured language straight away, but only if that language's pack is installed.
7. **The pipeline factory.** `_kokoro_pipeline_factory` (`:194`) returns `make(lang_code)`, which checks the pack (`_check_pack`) and calls `hand_espeak_data()` (`espeak.py:111`). The device is chosen by `_pick_device`: MPS, else CUDA, else CPU.
   - English (`"a"` = en-US, `"b"` = en-GB): a `KPipeline` that shares one `KModel` loaded from local files. If the spaCy model is missing it raises `ModelNotFoundError` first, so misaki never tries to download it (`:199-233`).
   - German (`"d"`): `german_pipeline(...)` (`kokoro_german.py:284`).
8. **The session.** `engine.createSession()` returns a `KokoroSession` (class at `:327`).
9. **One chunk is spoken.** The app's `_one` (`app/audio.py:1516`) first reuses audio where it can: from earlier in this run, or a cached WAV whose duration it reads back. Only for a new chunk does it call `speak_to_wav(session, text, voice_id, path, speed=…, letter_speed=…)` (`voices/wav.py:74`).
   - The path is `chunks/<key[:2]>/<key>.wav`.
   - The key is a sha256 of a canonical JSON of the key format (`KEY_FORMAT = 1`), engine, engine version (per voice), voice, speed, text and, when it is not 1.0, letter_speed (`app/chunks.py:51-77`).
   - An `EngineError` marks that one chunk as failed and the job goes on. A number of failures in a row (`FAILURES_IN_A_ROW`) stops the job, and a missing model stops it at once.
10. **Synthesis.** `KokoroSession.synthesize` (`kokoro_engine.py:338`) validates the request, chooses a path, then joins the float32 audio into a `SynthesizedAudio` in `PCM_FLOAT32` at 24000 Hz.
    - Validation: the session is not disposed, the text is not empty, the format is `PCM_FLOAT32`, the voice is known, speed is between 0.5 and 2.0, and letter_speed is between 0.25 and 1.0.
    - Paths:
      - plain kokoro when letter_speed is 1.0, so the audio stays exactly as it was before #295;
      - the German pipeline with `letter_speed`;
      - `_english_letters_slowed` (`:298`).
11. **WAV writing.** `write_wav` (`voices/wav.py:55`) does this through `to_pcm16`:
    - turns NaN into 0 and infinities into the extremes;
    - clips to −1..1, scales by 32767, rounds and converts to `<i2`;
    - writes `<name>.part`, then renames it.

    It returns `frames / sample_rate` as the duration.
12. **Assembly in the app.**
    - `plan_audio` (`app/audio.py:247`) gives each chunk a `Pause` kind: PARAGRAPH, HEADING after a heading, SENTENCE, CLAUSE for a cut sentence, and at least PAUSE_EDIT after a `pause` edit.
    - `assemble` (`:297`) builds `Chapter(title, first)` and `Spoken(AudioChunk(span, file, duration), pause, text, continues)`. It leaves out chunks without audio, and their pause carries over to the next spoken chunk.
13. **Chapter-by-chapter output.** The app creates a `BookWriter(...)` (`output/chapters.py:251`, created at `app/audio.py:1369`). Its `__init__` fixes every file name (`audiobook_targets`), refuses existing targets unless `overwrite` is set or they are in `keep`, removes leftover `.partial` files, and deletes the old read-along file. Each `add(number, spoken)` (`chapters.py:334`) does five things:
    - `_inspect_all` reads the WAV headers (`output/wav.py:57`, `inspect`) and checks that all chunks share one sample rate.
    - `_trim_joins` trims the voice's edge silence at clause joins (`write.py:267`; `wav.py:106`, `edge_trim`).
    - `_place` → `plan_timeline` lays every chapter so far out in samples (`timeline.py:73`).
    - The chapter MP3 is written with `Ffmpeg.run(_mp3_args(...), _told(...))`. `_told` reports how many samples have been fed so far (#1061).
    - The chapter's subtitles are written. Then the read-along file is rewritten, but only when MP3s are being made.

    With `written=True`, the chapter's files are already in place from an earlier run, so only the read-along file is written.
14. **ffmpeg.** `find_ffmpeg()` (`output/ffmpeg.py:47`) uses `imageio_ffmpeg.get_ffmpeg_exe()` and falls back to `shutil.which("ffmpeg")`; with neither it raises `FfmpegNotFoundError`. `Ffmpeg.run` (`:67`):
    - runs ffmpeg with `-hide_banner -nostats -loglevel error`, and with `CREATE_NO_WINDOW` on Windows;
    - pipes raw `s16le` PCM into stdin (`write.py:361-363`);
    - sends stdout and stderr to temporary files;
    - raises `FfmpegError` with the last 12 lines of stderr.
15. **finish().** `finish()` (`chapters.py:388`) writes the M4B through `_write_book` (`:140`). That builds an ffmetadata file with one `[CHAPTER]` per chapter, encodes AAC in the `ipod` muxer with `+faststart` (`_m4b_args`, `write.py:414`), then writes the book's SRT and VTT if they were asked for. Finally `finish()` writes the read-along file with `m4b` set and returns `Written`.
16. **Whole-book file on request.** `write_book_file(..., kind=BookKind.M4B|MP3)` (`chapters.py:88`, #725) goes through the same `_write_book`. It gives the same M4B, byte for byte, or one MP3 whose chapters ffmpeg writes as ID3 `CHAP` and `CTOC` frames (`_book_mp3_args`, `write.py:434`). The app calls it from `app/book.py:265`.
17. **Atomic writes.** Every file goes through `_atomic` (`write.py:305`):
    - it writes `.<name>.partial`;
    - when a `vouch` is given, it calls `vouch(target, size, sha256)` so the app can record the file;
    - then it calls `_commit` (`write.py:332`). With overwrite this is `os.replace`. Without overwrite: on Windows `os.rename`, which refuses an existing target; elsewhere `os.link`, which refuses an existing target, and then the partial file is unlinked. Where hard links are not possible (FAT, some network drives), it checks that the target does not exist and renames.

## Key concepts

- **Voice plugin contract.**
  - `Engine` (`api_version`, `createSession`, `listVoices`, `dispose`) and `EngineSession` (`synthesize`, `dispose`) are `runtime_checkable` `typing.Protocol`s (`voices/engine.py:45-136`). `API_VERSION = "1.0"`.
  - An engine may raise only `EngineError` or its subclasses (`errors.py`): `ModelNotFoundError`, `ModelLoadError`, `NetworkError`, `InvalidInputError`, `ConfigurationError`, `CancelledError`, `InternalError`.
  - The contract was copied from Abogen under MIT, with the notice kept (D-52). D-125 refined it: a BCP 47 language tag, `PCM_FLOAT32`, `VoiceInfo`, `api_version` and `listVoices()`.
- **Conformance suite.** `check_voice_engine(make_engine)` (`testing/voices.py`) runs every contract check with the network blocked. The real Kokoro engine runs it in the nightly run, and a fake pipeline runs it in every PR.
- **Voice pack.** The voices come as one download per language: `PACKS = ("en", "de")` (`download.py:64`, D-468). `voice_pack("dm_thorsten")` returns `"de"` (`kokoro_engine.py:164`). A job needs only its own voice's pack.
- **Default voice per language.** `DEFAULT_VOICES = {"en": "af_heart", "de": "dm_thorsten"}`. Under D-469 the job uses the chosen voice if it speaks the job's language, and otherwise that language's default (`app/voice.py`, `voice_for`).
- **PCM_FLOAT32 vs 16-bit WAV.** Engines return raw float32 (`types.py:57`, `audio/x-raw-float32`); Kokoro writes it little-endian. The voices stage converts it to 16-bit mono WAV, the only form output accepts (D-117, `core/audio.py:17-19`).
- **AudioChunk.** `AudioChunk(span, file, duration)` (`core/audio.py:13`).
  - `file` must be a relative forward-slash path inside the job folder, with no `..` and no drive.
  - `duration` is the voice's own figure. It is used for progress and estimates and is part of the chapter fingerprint, "never for timing". Output times everything from WAV frame counts.
- **Pause.** A `StrEnum` in the order NONE, CLAUSE, SENTENCE, PAUSE_EDIT, PARAGRAPH, HEADING (`output/model.py:14`). `Pause.strongest` picks the one that comes later in that order. A chapter's first chunk always gets `chapter_pause` instead.
- **Clause join (#480).** When textprep cuts a long sentence, the next piece gets `Pause.CLAUSE` and `continues=True`. Output trims the quiet edges on both sides of the cut so the pieces sound joined, and the read-along file marks the piece `"joins": true`.
- **Timeline.** A pure layout in samples (`timeline.py:17-50`):
  - `Placed(chapter, pause_start, start, end)`;
  - `ChapterRange(index, title, start, end, first, stop)`;
  - `Timeline(rate, chunks, chapters)` with `total`.

  The MP3s, the M4B, the subtitles and the read-along file are all made from this one object.
- **letter_speed.** A speed for each sound, as a tensor. It slows only the sounds of spelled capitals ("NLP", "LSTM"), not words said as words like "NASA" (`letters.py`, #295, D-554).
- **German pipeline.**
  - Sounds come from misaki's `EspeakG2P("de")` (espeak-ng) and are mapped onto Kokoro's vocabulary: short ü becomes `y`, and `[]{}` are dropped.
  - Any other unknown symbol raises `InvalidInputError` instead of being dropped silently.
  - The sounds are cut into parts of at most 510, preferring sentence ends, then commas, then spaces.
  - The checkpoint's weight-norm keys are renamed in memory, and every weight is checked to have loaded (`kokoro_german.py`).
- **Vouch.** A callback `(target, size, sha256)` fired before each rename (`write.py:299`). The app records a file before it appears, so a killed job never leaves a whole file that its record does not name (#723).
- **Chapter fingerprint.** A sha256 of the sci2audio version, the book (title, authors, language, a hash of the cover), the chapter (title, number, count), the settings and the chunks (file, duration, span, pause, text, continues) (`chapters.py:214`). If a chapter file's fingerprint matches, the file is the one this run would write, so it can be kept (`keep`, `add(written=True)`).
- **`write_audiobook`.** The all-at-once writer (`write.py:66`). The app does not call it. It is the reference that `BookWriter` must match byte for byte, and the output tests use it.

## Module map

| Path | Lines | Role |
|---|---|---|
| src/sci2audio/voices/__init__.py | 136 | Public surface; nothing imports torch or kokoro at import time |
| voices/types.py | 213 | Contract value objects (Abogen, MIT, with sci2audio changes) |
| voices/engine.py | 136 | `Engine` / `EngineSession` protocols, `API_VERSION` |
| voices/errors.py | 88 | `EngineError` hierarchy (Abogen; only the header and module docstring changed) |
| voices/kokoro_engine.py | 477 | Kokoro adapter: voice list, engine, session, pipeline factory |
| voices/kokoro_german.py | 289 | German pipeline: sound mapping, splitting, checkpoint fix |
| voices/espeak.py | 142 | Checks espeak-ng's data path before espeak-ng can `exit(1)` |
| voices/letters.py | 149 | Finds spelled letters and builds the speed of each sound |
| voices/download.py | 438 | The user-started download: pinned URLs, sizes, sha256 |
| voices/runtime.py | 37 | `prepare_environment`: MPS fallback, HF offline, spaCy path |
| voices/wav.py | 122 | float → 16-bit WAV, `speak_to_wav`, `preview` |
| src/sci2audio/output/__init__.py | 78 | Public surface |
| output/model.py | 155 | `Pause`, `Spoken`, `Chapter`, `BookInfo`, `OutputSettings`, `Written`, `BookKind` |
| output/timeline.py | 113 | Pure sample-exact layout |
| output/wav.py | 147 | Reads chunk WAV headers and frames; edge trim; silence |
| output/write.py | 484 | `write_audiobook`, target names, ffmpeg arguments, ffmetadata, atomic commit |
| output/chapters.py | 448 | `BookWriter`, `write_book_file`, `chapter_fingerprint` |
| output/ffmpeg.py | 111 | `find_ffmpeg`, `Ffmpeg.run` |
| output/names.py | 128 | Safe cross-platform file names |
| output/subtitles.py | 159 | Cues, line wrapping, SRT/VTT text |
| output/readalong.py | 177 | Read-along v1 build, to/from JSON |
| src/sci2audio/core/audio.py | 42 | `AudioChunk` |
| src/sci2audio/core/export.py | 76 | `to_data` / `from_data` for golden files and saved jobs (D-60) |
| src/sci2audio/testing/voices.py | 194 | Conformance suite `check_voice_engine` |
| docs/subtitles.md | 47 | User-facing subtitle spec |
| docs/readalong-format.md | 76 | Read-along format spec |

## Data shapes

- `SynthesisRequest(text, voice: VoiceSelection(source, key, payload=None), parameters: ParameterValues(values), format: AudioFormat(mime, extension))`. `speak_to_wav` sends `source="builtin"` and `{"speed": …}`, plus `"letter_speed"` only when it is not 1.0.
- `SynthesizedAudio(data: bytes, format, duration: Duration(seconds), sample_rate, segments: tuple[AudioSegment(graphemes, audio, sample_rate, tokens: tuple[TokenTiming(text, whitespace, start, end)])])`
- `EngineConfig(device="auto", language="en-US")`; `VoiceInfo(id, name, language, gender)`
- `RemoteFile(url, target, size, sha256, licence, unpack=False, pack="en")`; `DownloadPlan(files, total_bytes, licences)`
- `AudioChunk(span: Span, file: str, duration: float)`
- `Spoken(chunk, pause=Pause.SENTENCE, text="", continues=False)`; `Chapter(title, first)`; `BookInfo(title, authors=(), language="en", cover=None)`. The cover must be a JPEG or PNG, checked by its first bytes.
- `OutputSettings` (`model.py:94-106`):
  - pauses: `chapter_pause=2.0`, `heading_pause=1.0`, `paragraph_pause=0.6`, `pause_edit=0.5`, `clause_pause=0.25`, `sentence_pause=0.3`;
  - files: `mp3=True`, `m4b=True`, `mp3_bitrate="64k"`, `aac_bitrate="64k"`, `subtitles=False`;
  - checks: each pause between 0 and 60 s, bitrates from `8k` to `320k`, and at least one of MP3 and M4B.
- `Written(m4b, mp3s, readalong, subtitles=())`; `ChunkAudio(path, rate, frames, skip_start=0, skip_end=0)` with the property `kept`.
- `BookChapter(number, title, spoken)` is the input of `write_book_file`; `ChapterAudio(number, title, spoken, audio)`.
- **Read-along JSON** (`readalong.py:84-119`):
  - top level: `format` (`"sci2audio-readalong"`), `version` (1), `sample_rate`, `duration`, `m4b`;
  - `chapters[{title, mp3, start, end, first_chunk}]`;
  - `chunks[{chapter, start, end, block, start_char, end_char, joins?}]`.

  Times are seconds rounded to 3 decimals. The file is compact JSON with `ensure_ascii=False` and a final newline.
- **ffmetadata** (`write.py:458`): `;FFMETADATA1`; then the tags `title`, `album`, `artist`, `genre` and `comment` (empty ones left out); then one `[CHAPTER]` / `TIMEBASE=1/<rate>` / `START=` / `END=` / `title=` per chapter.
- **Audio tags**:
  - `comment` is the `AI_LABEL` "AI-generated audio: text-to-speech made with sci2audio <version>.";
  - `genre` is "Audiobook";
  - the language is ISO 639-2 (`eng`, `deu`, …, else `und`);
  - each chapter MP3 also carries `title` (the chapter's) and `track` (`n/count`);
  - the cover is attached as `attached_pic`.
- **File names**:
  - chapter MP3: `<book> - 01 <chapter>.mp3`, at least two digits, padded to the chapter count;
  - M4B: `<book>.m4b`;
  - read-along: `<book>.readalong.json`;
  - subtitles: the chapter MP3's or the book's base name with `.srt` / `.vtt`;
  - whole-book file: `<book>.m4b` or `<book>.mp3`, or `<book> (partial).<m4b|mp3>` when only some of the chapters are in it (`book_file_name`, `write.py:213`).

## Concrete examples

1. **File names** (`tests/unit/test_output_parts.py:184-203`):
   - `book_name('What? A "test": a/b\\c|d*e<f>')` → `"What A test a b c d e f"`
   - `"CON"` → `"_CON"`; `"???"` → `"audiobook"`
   - `chapter_file("Book", 3, 9, "Results")` → `"Book - 03 Results.mp3"`
   - `chapter_file("Book", 7, 120, "?")` → `"Book - 007 chapter.mp3"`
2. **Timeline in samples** (`test_output_parts.py:103-124`). Four chunks of 100, 200, 300 and 400 frames at 24 kHz, with chapters starting at chunks 0 and 3. The first chunk is placed at `(pause_start, start, end) = (0, 48000, 48100)`: a 2 s chapter pause of 48,000 samples, then the speech. The heading pause adds 24,000 samples and the NONE pause adds 0. The chunk at the start of chapter 2 is marked PARAGRAPH but still gets the chapter pause.
3. **ffmetadata** (`test_output_parts.py:247-255`):
   - `_escape("a=b;c#d\\e\nf")` → `"a\\=b\\;c\\#d\\\\e f"`
   - the text contains `"[CHAPTER]\nTIMEBASE=1/24000\nSTART=0\nEND=48100\ntitle=One \\= 1\n"`
4. **Read-along chunk** (`test_output_parts.py:270-287`). A first chunk of 2,400 frames after the 2 s chapter pause → `{"chapter": 0, "start": 2.0, "end": 2.1, "block": 0, "start_char": 0, "end_char": 1}`.
5. **SRT and VTT** (`tests/unit/test_output_subtitles.py:214-230`):
   - `to_srt([Cue(0,0,1500,("One.",)), Cue(1,3_723_004,360_000_000,("Two","lines."))])` → `"1\n00:00:00,000 --> 00:00:01,500\nOne.\n\n2\n01:02:03,004 --> 100:00:00,000\nTwo\nlines.\n"`
   - SRT shows `-->` in the text as `->`.
   - VTT escapes: `"a < b & c > d"` → `"a &lt; b &amp; c &gt; d"`, and `"x --> y"` → `"x --&gt; y"`.
6. **German sounds** (`tests/unit/test_voices_german.py:58-93`):
   - `to_kokoro_phonemes("a [b] {c}", VOCAB)` → `"a b c"`
   - an unknown symbol such as `ʀ` raises `InvalidInputError` instead of being dropped
   - `split_phonemes("aa, bbb cc dd", 9)` → `["aa,", "bbb cc dd"]` (a comma beats a space)
   - `split_phonemes("abcdefghij", 4)` → `["abcd", "efgh", "ij"]`
7. **Spelled letters** (`tests/unit/test_voices_letters.py:74-203`):
   - `capitals("GPUs")` → `"GPU"`; `capitals("RoBERTa")`, `capitals("GPT-4")` and `capitals("i.i.d.")` → `None`
   - For misaki tokens of "We use GPUs, NASA data and RoBERTa or LSTM.", the slowed spans are `["ʤˌipˌijˈuz", "ˌɛlˌɛstˌiˈɛm"]`. NASA is said as a word, so it is left alone.
   - `per_sound("ab c b", vocab, [(1,2),(5,6)], 1.2, 0.5)` → `[1.2, 1.2, 0.6, 1.2, 1.2, 0.6, 1.2]`. The "c" is not in the vocabulary and is dropped; the first and last values are the padding tokens.
8. **Subtitle split** (`test_output_subtitles.py:116-125`). A semicolon wins over a later comma: the first cue is `("Alpha beta gamma delta", "epsilon zeta eta theta;")`.
9. **Preview sentence** (`voices/wav.py:25-36`): "This is how this voice reads your text. The results in the second table were measured over three years." The German one is "So liest diese Stimme Ihren Text vor. Die Ergebnisse der zweiten Tabelle wurden über drei Jahre gemessen." Any other language gets the English sentence.

## Numbers

| What | Count | How measured |
|---|---|---|
| `voices/` | 11 files, 2,227 lines | `wc -l` |
| `output/` | 10 files, 2,000 lines | `wc -l` |
| `core/audio.py` + `core/export.py` + `testing/voices.py` | 42 + 76 + 194 lines | `wc -l` |
| Voices | 29: 28 English (`_VOICE_NAMES`, `kokoro_engine.py:103-132`) + 1 German | read from the source |
| English voices by accent and gender | 11 af, 9 am, 4 bf, 4 bm | `_VOICE_NAMES` |
| Default voices | `af_heart` (en), `dm_thorsten` (de) | `kokoro_engine.py:89,147` |
| English download | 31 files, 354,676,526 bytes (~355 MB): config + weights + 28 voice packs + spaCy wheel | `download_plan(("en",))` |
| German download | 3 files, 327,757,383 bytes (~328 MB) | `download_plan(("de",))` |
| Both packs | 34 files, 682,433,909 bytes (~682 MB) | `download_plan()` |
| Download timeouts | 15 s connect, 60 s between chunks; 1 MiB blocks | `download.py:124-125` |
| Kokoro limits | 24,000 Hz; speed 0.5 to 2.0; 510 sounds per pass | `kokoro_engine.py:88-92`, `kokoro_german.py:42` |
| letter_speed range | 0.25 to 1.0 | `letters.py:34-35` |
| Subtitle cue size | 2 lines of at most 42 characters | `subtitles.py:31-32` |
| Edge trim | 10 ms steps, −45 dB under the chunk's peak, keep 30 ms, cut at most 0.8 s per side | `output/wav.py:25-28` |
| Test functions | 244 in 17 files (`tests/unit/test_voices_*.py` 104, `test_output_*.py` 140) + 11 in `test_voice_packs_installed.py`; parametrized cases run more. Integration tests with the real model: `tests/integration/test_voice_kokoro.py`, `test_voice_kokoro_german.py`, `test_voice_letter_pace.py` | `grep -cE '^\s*def test_'` |
| espeak-ng path limit | 159 bytes on POSIX; 230 − 1 − 15 = 214 on Windows | `espeak.py:34` |

## Design decisions and their reasons

- **D-52**: reuse Abogen's contract and Kokoro plugin (about 700 lines, MIT notice kept) and leave out its plugin framework. D-125 refined it. The licence row is `THIRD_PARTY_LICENSES.md:11`.
- **D-48**: PyTorch rather than ONNX. Colin: "I prioritize quality over speed" (`governance/kb/decision-log.md`). The MPS fallback environment variable comes from F-15: Abogen's web entry point lacked it, and D-48's consequence was to set it in the one shared start-up function.
- **D-117**: chunk audio is 16-bit mono PCM WAV with one sample rate per job. Timing comes from frame counts, not from `AudioChunk.duration`, and samples are streamed into ffmpeg with no temporary WAV. So chapter marks and the read-along are exact to the sample.
- **D-467, D-468, D-469, D-470**:
  - D-467: the German voice is Thorsten-Voice's Kokoro fine-tune, epoch 5, pinned revision `734e593d`. The weights are Apache-2.0 and were trained on CC0 data.
  - D-468: one pack per language. The default download fills every missing pack, and a job needs only its own.
  - D-469: the voice is chosen by the job's language: the chosen voice if it speaks that language, otherwise the language's default.
  - D-470: the voice layer does no text rewriting. Numbers are textprep's job, and espeak-ng reads any digits left (see also D-57, the faithful-text rule).
- **D-554 / #295**: letters are slowed per sound inside the voice, not by rewriting the text. The app offers three paces (1.0, 0.7, 0.5), and the contract parameter `letter_speed` accepts 0.25 to 1.0. The default of 1.0 keeps the audio byte-identical, so cached chunks stay valid.
- **D-606 / #214**: subtitles come from the same timeline as the read-along file. A cue never spans two chunks, and pauses get no cue. Subtitles are off by default.
- **#480**: the CLAUSE pause and the edge trim. The 0.25 s clause pause lies between Kokoro's measured German comma pause (0.10 to 0.20 s) and its English one (0.23 to 0.49 s) (`model.py:98-100`).
- **#723 / #725 / #726 / D-903**:
  - #723: chapters are written as they finish, with a vouch before each rename.
  - #725: the whole-book file is built on request through the same `_write_book`, so it matches byte for byte.
  - #726 / D-903: a chapter is numbered by its place in the book, so its file name and track number stay the same when chapters are added later.
- **#663, #744, #755**: check the espeak-ng data path before espeak-ng can call `exit(1)` and kill the server or pytest. The checks cover length, a readable `phontab`, and non-ASCII paths on Windows (the 8.3 short path is used where Windows gives one).
- **#493**: APFS may refuse code points newer than its Unicode table. Such a name is tried on the folder (`refused`) and, if refused, made again from Unicode 3.2 characters only (`names.py:69-100`).
- **Q5 / D-798**: ffmpeg comes from the imageio-ffmpeg wheel during development and pip installs. That wheel holds a GPL build: GPL-3.0-or-later on most platforms, GPL-2.0-or-later on macOS arm64. The installers instead ship their own audio-only LGPL-2.1-or-later FFmpeg 9.0.2, with LAME 3.100 linked in, and point `IMAGEIO_FFMPEG_EXE` at it (`THIRD_PARTY_LICENSES.md:50-76`; `packaging/app.py`, `packaging/cli.py`).
- **VA-04 (fully offline after setup)**: `HF_HUB_OFFLINE=1` stays set even during the voice download, which uses `requests` directly (`runtime.py:20-22`). spaCy's own auto-download is blocked before it can run (`kokoro_engine.py:203-207`).

## Diagram ideas

1. **From text to WAV (voices).**
   - Main line: `app._one` (cache hit? → reuse) → `speak_to_wav` → `SynthesisRequest` → `KokoroSession.synthesize`.
   - Branch at synthesis:
     - `KPipeline` (en-US "a" / en-GB "b", shared `KModel`);
     - `_english_letters_slowed`;
     - `GermanPipeline` (`EspeakG2P("de")` → `to_kokoro_phonemes` → `split_phonemes` → `KModel`).
   - Then: float32 `SynthesizedAudio` → `write_wav` (`.part`, then rename) → `chunks/ab/ab….wav`.
   - Side arrow: `hand_espeak_data` → `check_espeak_data` feeds both pipelines.
2. **The download and its consent.**
   - User → CLI prompt (`describe_download`) or web (`GET /voices` → `POST /voices/download` with consent and plan digest). Both show sizes, licences, hosts and redirect hosts.
   - → `download_voice_files` → for each missing or wrong file, fetch from huggingface.co or github.com (redirected to their download servers) → `<name>.part` → size cap → sha256 check → `os.replace` or `_unpack_wheel`.
   - → models folder tree (`kokoro-82m/<rev>`, `spacy/…`, `kokoro-82m-de-thorsten/<rev>`) → `installed_languages()` → `create_kokoro_engine`.
3. **The timeline bar.** A horizontal sample axis:
   - Chapter 1 starts with a [chapter pause 2.0 s] block, then chunk 0, [sentence 0.3], chunk 1, [clause 0.25, edges trimmed], chunk 2 (joins), [heading 1.0], and so on.
   - Chapter 2 starts with [chapter pause] at `ChapterRange.start`.
   - Under the bar, arrows go from each chunk to its read-along `start`/`end` and to its subtitle cues, and from each chapter to its MP3 and to an ffmetadata `[CHAPTER]`.
4. **Output files, chapter by chapter.**
   - `BookWriter.__init__` (names fixed, leftover partials and the old read-along deleted).
   - For each chapter, `add`: MP3 via `Ffmpeg.run`, then SRT/VTT, then the read-along rewritten with `m4b: null`.
   - `finish`: M4B (ffmetadata + AAC/ipod), book SRT/VTT, final read-along.
   - Every write goes through `_atomic`: `.partial` → vouch → link/rename.
   - Side path: `write_book_file` → `_write_book`, the same function `finish` uses.

## Surprising or easy-to-misunderstand things

- **The voice's duration is not used for timing.** `AudioChunk.duration` serves progress and estimates and is part of the chapter fingerprint. Output re-reads the WAV frame counts (`core/audio.py:20-21`).
- **Kokoro's token timings are dropped.** The English engine fills `TokenTiming`s, but `speak_to_wav` keeps only the samples and the sample rate. Subtitles share out a chunk's time by character count, and German has no tokens at all (`kokoro_german.py:228`, `docs/subtitles.md:37`).
- **There are two `wav.py` files.** `voices/wav.py` writes chunk WAVs, and `output/wav.py` reads and trims them. Chunk files are never modified: trimming happens only while samples are streamed.
- **There are no temporary WAV files for the book.** PCM is piped straight into ffmpeg's stdin as `s16le`: once per chapter for the MP3s and once for the whole M4B. So the book is encoded twice, as MP3 and as AAC, and a third time if a whole-book file is asked for.
- **`"d"` is sci2audio's own code for German.** kokoro 0.9.4 has no German code (`kokoro_engine.py:97-98`).
- **The German model loader guards against noise.** Without the key renaming, kokoro would load with `strict=False`, skip the weight-normalised layers, and the voice would "speak noise", as measured on 13 Nov 2026 (`kokoro_german.py:18-24`). The file on disk is never changed.
- **The download fetches a German `config.json` that is byte-identical to the English one** (`download.py:207`).
- **The Engine methods use camelCase** (`createSession`, `listVoices`), inherited from Abogen. `CancelledError`'s docstring refers to a `cancel()` method that the contract does not have, because `errors.py` was copied unchanged.
- **The web download always fetches every missing pack.** It passes no `languages`, while the CLI can pick packs with `--language`.
- **The read-along file is written last on purpose.** Its existence vouches that every audio file it names is complete, so a new run deletes the old one first (`write.py:102-103`, `chapters.py:306-308`). `BookWriter` rewrites it after each chapter, but only when MP3s are made: without MP3s nothing is playable before the M4B.
- **Without overwrite, a file is committed with `os.link`, not rename,** so a file that appears during the run is never clobbered (`write.py:332-349`).
- **Every ffmpeg input is opened with `-protocol_whitelist file,pipe`,** so ffmpeg itself cannot reach the network (`ffmpeg.py:21`).
- **Two imports cross the usual lines.** `output` imports `sci2audio.__version__` from the package root, not from `core`, for the `AI_LABEL` comment tag and the fingerprints. And `chapters.py` imports underscore-private helpers from `write.py`.
- **`write_audiobook` is not on the app's path.** The app writes through `BookWriter`. `write_audiobook` stays as the byte-for-byte reference in the output tests.
- **Some changes force chapter files to be re-encoded.** Changing the sci2audio version, the settings, the book info, the cover or the chapter count changes every chapter fingerprint, so chapter files are re-encoded. The chunk WAVs stay cached, because their keys hold the voice's engine version, not sci2audio's.
- **The read-along times assume a gapless decode.** A player that ignores the AAC edit list or the LAME header is about 45 ms late (`docs/readalong-format.md:63`).

Note: the D-numbers come from `governance/kb/decision-log.md`, the archive for D-1 to D-915. `docs/decisions.md` only points to it for those numbers and holds its own lines up to 2026-11-28; newer rulings are in `docs/decisions/`.

## Corrections made

- **Step 1:** Added that the CLI prints to stderr and has `--yes` and `--language`. Added the web route details (`GET /voices`, `POST /voices/download`, consent and plan digest, 422/409) and that `voices_work` passes no `languages`. The brief only said "web/tasks.py:410".
- **Step 3:** Added what "already present and correct" means (size + sha256, or the wheel's `RECORD`), the timeouts, `_disk_error`, and the full list of what `_unpack_wheel` refuses. Corrected the sha256 check reference to `:382-387`.
- **Step 4:** Added `appauthor=False` and D-164 to the `platformdirs` call.
- **Steps 5, 6, 7:** Added the per-voice versions of `kokoro_voice`, and that the eager pipeline load happens only if the configured language's pack is installed. Added `_pick_device` (MPS, then CUDA, then CPU) and the spaCy-missing guard.
- **Step 9:** The chunk key also contains `"format": KEY_FORMAT` (1), and the engine version is per voice. Added the cache reuse and the failure handling in `_one`.
- **Step 10:** Added the "session not disposed" check, and that the plain path keeps the audio as it was before #295.
- **Step 11:** Added the ×32767 scaling and rounding, and that infinities become the extremes.
- **Step 12:** Added the `plan_audio` pause rules, and that `assemble` drops chunks without audio and carries their pause over.
- **Step 13:** Added what `BookWriter.__init__` does, the sample-rate check, `_told` progress (#1061), the `written` flag, and that the read-along file is rewritten only when MP3s are made.
- **Steps 14, 15:** Added the quiet flags, `FfmpegNotFoundError`, `FfmpegError` with 12 lines of stderr, `+faststart`, and the book subtitles in `_write_book`.
- **Step 17:** Added the `os.replace` path for overwrite, and the fallback when hard links are not possible.
- **D-469:** It is not "a default voice per language" but "the chosen voice if it speaks the job's language, else that language's default" (decision-log line 494).
- **VA-04:** It means "Fully offline after setup" (feature list), not "no download except the user's".
- **Removed the claim "D-554 and the code differ on the slowest pace".** D-554 itself defines both the three UI paces (1.0, 0.7, 0.5) and the 0.25–1.0 contract parameter, so they do not conflict.
- **Licence of the imageio-ffmpeg build:** "a GPL build" made precise: GPL-3.0-or-later on most platforms, GPL-2.0-or-later on macOS arm64. Added that the installers' FFmpeg is LGPL-2.1-or-later, and where `IMAGEIO_FFMPEG_EXE` is set (`packaging/app.py`, `packaging/cli.py`). The licence lines are now cited as 50-76.
- **Diagram 2:** `download_plan` does not carry redirect hosts. The CLI (`REDIRECT_HOSTS`) and the web (`plan_hosts`) add them.
- **File names:** A partial whole-book file can be `.m4b` as well as `.mp3` (`<book> (partial).<kind>`).
- **Data shapes:** Added `BookChapter`, `ChapterAudio`, the `OutputSettings` checks, the read-along format/version values, the 3-decimal rounding and the final newline, the ffmetadata tag list, the audio tags (`AI_LABEL`, genre, ISO 639-2 language, track, cover), the defaults of `Written` and `ChunkAudio`, and what `speak_to_wav` sends.
- **`core/audio.py` line references:** The D-117 sentence is at lines 17-19 and the duration sentence at 20-21 (were cited as 19-22 and 20-22).
- **Examples:** Gave the full SRT input, the SRT `->` rule, and the `InvalidInputError` case for German. Marked the "GPUs, NASA…" sentence as misaki tokens in a test, not a literal input string. Explained the padding values in `per_sound`. Gave the full German preview sentence and the English fallback. Adjusted several test line ranges (184-203, 103-124, 270-287, 116-125, 58-93).
- **Numbers:** Added the exact total for both packs (34 files, 682,433,909 bytes) and how it was measured, re-run with `download_plan`. Added the download timeouts, the edge-trim "per side, under the chunk's peak", and the integration test files. Re-confirmed all line counts, voice counts, test counts and the espeak limits.
- **Missing concepts added:** the conformance suite, the default voices and D-469 selection, `write_audiobook` as a test reference not used by the app, the web download fetching every pack, and the cover check.
- **Error list:** `errors.py` is "only the header and module docstring changed" (per its header); the full list of `EngineError` subclasses is now given.
- **Fingerprint:** Its contents are listed in full, and the chapter count is among the things that change it. Clarified that chunk keys use the voice's engine version, not sci2audio's.
- **Final note:** `docs/decisions.md` also holds its own archive lines up to 2026-11-28, and newer rulings live in `docs/decisions/`.
