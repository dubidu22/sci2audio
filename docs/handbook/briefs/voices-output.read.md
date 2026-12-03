## One-paragraph summary

The voices stage (`src/sci2audio/voices/`) turns one piece of text (an "utterance", about one sentence) into speech. It does this through a small plugin contract copied from the MIT-licensed Abogen project. The only engine behind that contract is Kokoro-82M: 28 English voices plus one German voice, `dm_thorsten`, a Kokoro model fine-tuned by Thorsten-Voice. Every chunk becomes a 16-bit mono WAV file at 24 kHz in the job's cache. The output stage (`src/sci2audio/output/`) never sees the document. It gets a list of `Spoken` chunks, `Chapter` starts, `BookInfo` and `OutputSettings`. From those it plans a timeline that is exact to the sample, then streams the WAV samples and the silences for pauses into ffmpeg. The results are one MP3 per chapter, one M4B with chapter marks, optional SRT/WebVTT subtitles, and a `<Book>.readalong.json` file that ties every stretch of audio back to the original characters. There is one network call in this area: the voice download, which the user starts. It fetches files pinned by revision and sha256 from huggingface.co and github.com.

## Why it exists (the problem it solves, in the user's terms)

- You want an audiobook you can listen to in any player, with chapters you can jump to. That means MP3 for simple players and M4B for audiobook apps (`output/__init__.py:1-3`).
- You want the browser player to highlight the words being read. That needs exact times for each chunk and a pointer back into the document. This is the read-along file (`output/readalong.py:1-11`).
- You want it offline, free and legally clean. The voice files are downloaded once, after you agree, from pinned sources with known licences. Nothing else goes online: Hugging Face is forced offline (`voices/runtime.py:16-23`) and ffmpeg may only open files and pipes (`output/ffmpeg.py:21`).
- You want German as well as English. Kokoro 0.9.4 has no German, so sci2audio builds the German pipeline itself (`voices/kokoro_german.py:1-27`).
- You want abbreviations like "NLP" spoken slowly enough to follow. That is the `letter_speed` parameter (`voices/letters.py:1-23`).

## How it works, step by step

1. **The user agrees to the download.** The CLI prints `describe_download(plan, missing, models)` and asks `Download about {size} now? [y/N]` (`cli.py:1109-1134`). The web interface calls the same `download_voice_files` from `web/tasks.py:410`.
2. **The plan.** `download_plan(languages)` (`voices/download.py:232`) lists every `RemoteFile` with its URL, target, size, sha256, licence and pack (`"en"` or `"de"`).
3. **The fetch.** `download_voice_files` (`download.py:396`) skips files that are already present and correct, then calls `_download_one` (`:358`) for each of the rest. `_download_one` streams into `<name>.part` and aborts if more bytes arrive than the listed size (`:373`). It then checks the sha256 (`:383`) and renames the file into place with `os.replace`. The spaCy wheel is unpacked with a check against unsafe paths (`_unpack_wheel`, `:340`).
4. **The models folder.** By default this is `platformdirs.user_data_path("sci2audio") / "models"` (`app/config.py:58-61`). Its layout is `kokoro-82m/<rev>/…`, `spacy/en_core_web_sm-3.8.0/` and `kokoro-82m-de-thorsten/<rev>/…` (`download.py:28-32`).
5. **The app wraps the engine.** `app/voice.py:124 kokoro_voice(models_dir)` returns a `VoiceSource` whose `make` is `create_kokoro_engine(models_dir)`.
6. **Engine creation.** `create_kokoro_engine` (`voices/kokoro_engine.py:238`) does four things:
   - It checks which packs are installed (`installed_languages`) and raises `ModelNotFoundError` if none are.
   - It calls `prepare_environment` (`runtime.py:26`), which sets `PYTORCH_ENABLE_MPS_FALLBACK=1` and `HF_HUB_OFFLINE=1` and appends the spaCy folder to `sys.path`.
   - It builds a `KokoroEngine`.
   - It eagerly loads the pipeline for the configured language.
7. **The pipeline factory.** `_kokoro_pipeline_factory` (`:194`) checks the pack and calls `hand_espeak_data()` (`espeak.py:111`).
   - English (`"a"` = en-US, `"b"` = en-GB): a `KPipeline` that shares one `KModel` loaded from local files (`:199-233`).
   - German (`"d"`): `german_pipeline(...)` (`kokoro_german.py:284`).
8. **The session.** `engine.createSession()` returns a `KokoroSession` (`:327`).
9. **One chunk is spoken.** The app's `_one` (`app/audio.py:1516`) calls `speak_to_wav(session, text, voice_id, path, speed=…, letter_speed=…)` (`voices/wav.py:74`). The path is `chunks/<key[:2]>/<key>.wav`. The key is a sha256 of engine, engine version, voice, speed, text and, when it is not 1.0, letter_speed (`app/chunks.py:51-77`).
10. **Synthesis.** `KokoroSession.synthesize` (`kokoro_engine.py:338`) validates the request, chooses a path, then concatenates float32 audio into a `SynthesizedAudio` with `PCM_FLOAT32` at 24000 Hz.
    - Validation: text not empty, format `PCM_FLOAT32`, voice known, speed between 0.5 and 2.0, letter_speed between 0.25 and 1.0.
    - Path choices: plain kokoro (letter_speed 1.0), the German pipeline with `letter_speed`, or `_english_letters_slowed` (`:298`).
11. **WAV writing.** `write_wav` (`voices/wav.py:55`) clips to −1..1, turns NaN into 0, converts to `<i2`, writes `<name>.part` and then renames it. It returns `frames / sample_rate` as the duration.
12. **Assembly in the app.** `plan_audio` (`app/audio.py:247`) gives each chunk a `Pause` kind. `assemble` (`:297`) builds `Chapter(title, first)` and `Spoken(AudioChunk(span, file, duration), pause, text, continues)`.
13. **Chapter-by-chapter output.** `BookWriter(...)` (`output/chapters.py:251`, created at `app/audio.py:1369`). Each `add(number, spoken)` (`chapters.py:334`) does five things:
    - `_inspect_all` reads the WAV headers (`output/wav.py:57 inspect`).
    - `_trim_joins` trims the voice's edge silence at CLAUSE joins (`write.py:267`, `wav.py:106 edge_trim`).
    - `_place` → `plan_timeline` lays everything out in samples (`timeline.py:73`).
    - The chapter MP3 is written with `Ffmpeg.run(_mp3_args(...), _told(...))`.
    - The subtitles are written, then the read-along file is rewritten.
14. **ffmpeg.** `find_ffmpeg()` (`output/ffmpeg.py:47`) uses `imageio_ffmpeg.get_ffmpeg_exe()` and falls back to `shutil.which("ffmpeg")`. `Ffmpeg.run` (`:67`) pipes raw `s16le` PCM into stdin. stdout and stderr go to temporary files.
15. **finish().** `finish()` (`chapters.py:388`) writes the M4B through `_write_book` (`:140`): an ffmetadata file with one `[CHAPTER]` per chapter, encoded as AAC in the `ipod` muxer. It then writes the final read-along file with `m4b` set and returns `Written`.
16. **Whole-book file on request.** `write_book_file(..., kind=BookKind.M4B|MP3)` (`chapters.py:88`) rebuilds the same M4B, byte for byte, or one MP3 with ID3 CHAP/CTOC frames (#725). It is called from `app/book.py:265`.
17. **Atomic writes.** Every file goes through `_atomic` (`write.py:305`). It writes `.<name>.partial`, calls `vouch(target, size, sha256)` so the app can record the file, then `_commit`. Without overwrite, `_commit` uses `os.link`, which refuses an existing target; on Windows it uses `os.rename`.

## Key concepts

- **Voice plugin contract.** `Engine` (`createSession`, `listVoices`, `dispose`, `api_version`) and `EngineSession` (`synthesize`, `dispose`) are `typing.Protocol`s (`voices/engine.py:45-136`). `API_VERSION = "1.0"`. An engine must raise only `EngineError` subclasses (`errors.py`). The contract was copied from Abogen under MIT, with the notice kept (D-52).
- **Voice pack.** The voices come as one download per language: `PACKS = ("en", "de")` (`download.py:64`, D-468). `voice_pack("dm_thorsten")` returns `"de"` (`kokoro_engine.py:164`). A job needs only its own voice's pack.
- **PCM_FLOAT32 vs 16-bit WAV.** Engines return raw little-endian float32 (`types.py:57`). The voices stage converts that to 16-bit mono WAV, the only form output accepts (D-117, `core/audio.py:19-22`).
- **AudioChunk.** `AudioChunk(span, file, duration)` (`core/audio.py:13`). `file` must be a relative forward-slash path inside the job folder. `duration` is the voice's own figure and is "never for timing". Output times everything from WAV frame counts.
- **Pause.** An enum: NONE < CLAUSE < SENTENCE < PAUSE_EDIT < PARAGRAPH < HEADING (`output/model.py:14`). `Pause.strongest` picks the later one. A chapter's first chunk always gets `chapter_pause` instead.
- **Clause join (#480).** When textprep cuts a long sentence, the next piece has `Pause.CLAUSE` and `continues=True`. Output trims the quiet edges on both sides of the cut so the pieces sound joined, and the read-along file marks the piece `"joins": true`.
- **Timeline.** A pure layout in samples: `Placed(chapter, pause_start, start, end)` and `ChapterRange(index, title, start, end, first, stop)` (`timeline.py:17-50`). The MP3s, M4B, subtitles and read-along file all come from this one object.
- **letter_speed.** A per-sound speed tensor that slows only the sounds of spelled capitals ("NLP", "LSTM"), not words like "NASA" (`letters.py`, #295, D-554).
- **German pipeline.** espeak-ng phonemes from misaki's `EspeakG2P("de")`, mapped onto Kokoro's vocabulary (short ü becomes `y`; brackets are dropped) and cut into parts of at most 510 phonemes. The checkpoint's weight-norm keys are renamed in memory (`kokoro_german.py`).
- **Vouch.** A callback `(target, size, sha256)` fired before each rename (`write.py:299`). The app records a file before it appears, so a killed job never leaves a whole file its record does not name (#723).
- **Chapter fingerprint.** A sha256 of the version, book, chapter, settings and chunks (`chapters.py:214`). If a chapter file's fingerprint matches, the file is the one this run would write, so it can be kept.

## Module map

| Path | Lines | Role |
|---|---|---|
| src/sci2audio/voices/__init__.py | 136 | Public surface; nothing imports torch at import time |
| voices/types.py | 213 | Contract value objects (Abogen, MIT) |
| voices/engine.py | 136 | `Engine` / `EngineSession` protocols, `API_VERSION` |
| voices/errors.py | 88 | `EngineError` hierarchy (Abogen, unchanged) |
| voices/kokoro_engine.py | 477 | Kokoro adapter: voice list, engine, session, pipeline factory |
| voices/kokoro_german.py | 289 | German pipeline: phoneme mapping, splitting, checkpoint fix |
| voices/espeak.py | 142 | Checks espeak-ng's data path before espeak-ng can `exit(1)` |
| voices/letters.py | 149 | Finds spelled letters and builds per-sound speeds |
| voices/download.py | 438 | The user-started download: pinned URLs, sizes, sha256 |
| voices/runtime.py | 37 | `prepare_environment`: MPS fallback, HF offline, spaCy path |
| voices/wav.py | 122 | float → 16-bit WAV, `speak_to_wav`, `preview` |
| src/sci2audio/output/__init__.py | 78 | Public surface |
| output/model.py | 155 | `Pause`, `Spoken`, `Chapter`, `BookInfo`, `OutputSettings`, `Written`, `BookKind` |
| output/timeline.py | 113 | Pure sample-exact layout |
| output/wav.py | 147 | Reads chunk WAV headers and frames; edge trim; silence |
| output/write.py | 484 | `write_audiobook`, file names, ffmpeg arguments, ffmetadata, atomic commit |
| output/chapters.py | 448 | `BookWriter`, `write_book_file`, `chapter_fingerprint` |
| output/ffmpeg.py | 111 | `find_ffmpeg`, `Ffmpeg.run` |
| output/names.py | 128 | Safe cross-platform file names |
| output/subtitles.py | 159 | Cues, line wrapping, SRT/VTT text |
| output/readalong.py | 177 | Read-along v1 build, to/from JSON |
| src/sci2audio/core/audio.py | 42 | `AudioChunk` |
| src/sci2audio/core/export.py | 76 | `to_data` / `from_data` for golden files |
| src/sci2audio/testing/voices.py | 194 | Conformance suite `check_voice_engine` |
| docs/subtitles.md | 47 | User-facing subtitle spec |
| docs/readalong-format.md | 76 | Read-along format spec |

## Data shapes

- `SynthesisRequest(text, voice: VoiceSelection(source, key, payload=None), parameters: ParameterValues(values), format: AudioFormat(mime, extension))`
- `SynthesizedAudio(data: bytes, format, duration: Duration(seconds), sample_rate, segments: tuple[AudioSegment(graphemes, audio, sample_rate, tokens: tuple[TokenTiming(text, whitespace, start, end)])])`
- `EngineConfig(device="auto", language="en-US")`; `VoiceInfo(id, name, language, gender)`
- `RemoteFile(url, target, size, sha256, licence, unpack=False, pack="en")`; `DownloadPlan(files, total_bytes, licences)`
- `AudioChunk(span: Span, file: str, duration: float)`
- `Spoken(chunk, pause=Pause.SENTENCE, text="", continues=False)`; `Chapter(title, first)`; `BookInfo(title, authors=(), language="en", cover=None)`
- `OutputSettings`: `chapter_pause=2.0`, `heading_pause=1.0`, `paragraph_pause=0.6`, `pause_edit=0.5`, `clause_pause=0.25`, `sentence_pause=0.3`, `mp3=True`, `m4b=True`, `mp3_bitrate="64k"`, `aac_bitrate="64k"`, `subtitles=False` (`model.py:94-106`)
- `Written(m4b, mp3s, readalong, subtitles)`; `ChunkAudio(path, rate, frames, skip_start, skip_end)` with `kept`
- **Read-along JSON** (`readalong.py:84-119`): `format`, `version`, `sample_rate`, `duration`, `m4b`, `chapters[{title, mp3, start, end, first_chunk}]`, `chunks[{chapter, start, end, block, start_char, end_char, joins?}]`. It is compact JSON with `ensure_ascii=False`.
- **ffmetadata** (`write.py:458`): `;FFMETADATA1`, the tags, then `[CHAPTER] TIMEBASE=1/24000 START= END= title=` for each chapter.
- **File names**:
  - chapter MP3: `<book> - 01 <chapter>.mp3`
  - M4B: `<book>.m4b`
  - read-along: `<book>.readalong.json`
  - subtitles: the same base name with `.srt` / `.vtt`
  - whole-book file: `<book> (partial).mp3` when only some chapters are in it

## Concrete examples

1. **File names** (`tests/unit/test_output_parts.py:186-203`):
   - `book_name('What? A "test": a/b\\c|d*e<f>')` → `"What A test a b c d e f"`
   - `"CON"` → `"_CON"`; `"???"` → `"audiobook"`
   - `chapter_file("Book", 3, 9, "Results")` → `"Book - 03 Results.mp3"`
   - `chapter_file("Book", 7, 120, "?")` → `"Book - 007 chapter.mp3"`
2. **Timeline in samples** (`test_output_parts.py:104-124`). Four chunks of 100, 200, 300 and 400 frames at 24 kHz, chapters at chunks 0 and 3. The first chunk is placed at `(0, 48000, 48100)`: a 2 s chapter pause of 48,000 samples, then the speech. The heading pause adds 24,000 samples, and the NONE pause adds 0.
3. **ffmetadata** (`test_output_parts.py:247-255`):
   - `_escape("a=b;c#d\\e\nf")` → `"a\\=b\\;c\\#d\\\\e f"`
   - the chapter text contains `"[CHAPTER]\nTIMEBASE=1/24000\nSTART=0\nEND=48100\ntitle=One \\= 1\n"`
4. **Read-along chunk** (`test_output_parts.py:280-287`). A first chunk of 2,400 frames after the 2 s chapter pause → `{"chapter": 0, "start": 2.0, "end": 2.1, "block": 0, "start_char": 0, "end_char": 1}`.
5. **SRT and VTT** (`tests/unit/test_output_subtitles.py:214-230`):
   - `to_srt([Cue(0,0,1500,("One.",)), …])` starts with `"1\n00:00:00,000 --> 00:00:01,500\nOne.\n\n2\n01:02:03,004 --> 100:00:00,000\nTwo\nlines.\n"`
   - VTT escapes: `"a < b & c > d"` → `"a &lt; b &amp; c &gt; d"`, and `"x --> y"` → `"x --&gt; y"`
6. **German phonemes** (`tests/unit/test_voices_german.py:58-91`):
   - `to_kokoro_phonemes("a [b] {c}", VOCAB)` → `"a b c"`
   - `split_phonemes("aa, bbb cc dd", 9)` → `["aa,", "bbb cc dd"]` (a comma beats a space)
   - `split_phonemes("abcdefghij", 4)` → `["abcd", "efgh", "ij"]`
7. **Spelled letters** (`tests/unit/test_voices_letters.py:74-149`):
   - `capitals("GPUs")` → `"GPU"`; `capitals("RoBERTa")`, `capitals("GPT-4")` and `capitals("i.i.d.")` → `None`
   - In "We use GPUs, NASA data and RoBERTa or LSTM.", the slowed spans are `["ʤˌipˌijˈuz", "ˌɛlˌɛstˌiˈɛm"]`. NASA is said as a word, so it is left alone.
   - `per_sound("ab c b", vocab, [(1,2),(5,6)], 1.2, 0.5)` → `[1.2, 1.2, 0.6, 1.2, 1.2, 0.6, 1.2]`
8. **Subtitle split** (`test_output_subtitles.py:117-125`). A semicolon wins over a later comma: the first cue is `("Alpha beta gamma delta", "epsilon zeta eta theta;")`.
9. **Preview sentence** (`voices/wav.py:25-36`): "This is how this voice reads your text. The results in the second table were measured over three years." The German one is "So liest diese Stimme Ihren Text vor. …"

## Numbers

| What | Count | How measured |
|---|---|---|
| `voices/` | 11 files, 2,227 lines | `wc -l` |
| `output/` | 10 files, 2,000 lines | `wc -l` |
| `core/audio.py` + `core/export.py` + `testing/voices.py` | 42 + 76 + 194 lines | `wc -l` |
| Voices | 29: 28 English (`_VOICE_NAMES`, `kokoro_engine.py:103-132`) + 1 German | read from the source |
| English voices by accent and gender | 11 af, 9 am, 4 bf, 4 bm | `_VOICE_NAMES` |
| Default voices | `af_heart` (en), `dm_thorsten` (de) | `kokoro_engine.py:89,147` |
| English download | 31 files, 354,676,526 bytes (~355 MB) | summed from `download.py` with a short Python script; files are config + weights + 28 voice packs + spaCy wheel |
| German download | 3 files, 327,757,383 bytes (~328 MB) | same script |
| Both packs | ~682 MB | same script |
| Kokoro limits | 24,000 Hz; speed 0.5 to 2.0; 510 phonemes per pass | `kokoro_engine.py:88-92`, `kokoro_german.py:42` |
| letter_speed range | 0.25 to 1.0 | `letters.py:34-35` |
| Subtitle cue size | 2 lines of at most 42 characters | `subtitles.py:31-32` |
| Edge trim | 10 ms steps, −45 dB, keep 30 ms, cut at most 0.8 s | `output/wav.py:25-28` |
| Test functions | 244 in 17 files (`tests/unit/test_voices_*.py` 104, `test_output_*.py` 140) + 11 in `test_voice_packs_installed.py`; parametrized cases run more | `grep -c '^\s*def test_'` |
| espeak-ng path limit | 159 bytes on POSIX; 230 − 1 − 15 = 214 on Windows | `espeak.py:34` |

## Design decisions and their reasons

- **D-52**: reuse Abogen's contract and Kokoro plugin (~700 lines, MIT notice kept) and leave out its plugin framework. The licence row is `THIRD_PARTY_LICENSES.md:11`.
- **D-48**: PyTorch rather than ONNX. Colin "prioritize[s] quality over speed" (`governance/kb/decision-log.md`). The MPS fallback environment variable comes from F-15: Abogen's web entry point lacked it.
- **D-117**: chunk audio is 16-bit mono PCM WAV with one sample rate per job, and timing comes from frame counts, so the read-along is exact to the sample.
- **D-467, D-468, D-469, D-470**:
  - D-467: the German voice is Thorsten-Voice's Kokoro fine-tune, epoch 5, Apache-2.0 weights trained on CC0 data.
  - D-468: one pack per language.
  - D-469: a default voice per language.
  - D-470: the voice layer does no text rewriting. Numbers are textprep's job; espeak-ng reads any digits left. This follows the faithful-text rule D-57.
- **D-554 / #295**: letters are slowed per sound inside the voice, not by rewriting the text. The default 1.0 keeps the audio byte-identical, so cached chunks stay valid.
- **D-606 / #214**: subtitles come from the same timeline as the read-along file, and pauses get no cue.
- **#480**: CLAUSE pause and edge trim. The 0.25 s clause pause sits between Kokoro's measured German comma pause (0.10 to 0.20 s) and English one (0.23 to 0.49 s) (`model.py:98-100`).
- **#723 / #725 / #726 / D-903**:
  - #723: chapters are written as they finish, with a vouch before each rename.
  - #725: the whole-book file is built on request through the same code path, so it matches byte for byte.
  - #726: a chapter is numbered by its place in the book, so its file name is stable.
- **#663, #744, #755**: check the espeak-ng data path before espeak-ng can call `exit(1)` and kill the server or pytest.
- **#493**: APFS may refuse code points newer than its Unicode table. The file name is then retried with Unicode 3.2 characters only (`names.py:69-100`).
- **Q5 / D-798**: ffmpeg comes from the imageio-ffmpeg wheel (a GPL build) during development and pip installs. The installers instead ship their own audio-only LGPL FFmpeg 9.0.2 with LAME 3.100 and point `IMAGEIO_FFMPEG_EXE` at it (`THIRD_PARTY_LICENSES.md:53-76`).
- **VA-04**: no download except the user's. `HF_HUB_OFFLINE=1` stays set even during the download, which uses `requests` directly (`runtime.py:20-22`). spaCy's own auto-download is pre-empted (`kokoro_engine.py:203-207`).

## Diagram ideas

1. **From text to WAV (voices).** Nodes: `app._one` → `speak_to_wav` → `SynthesisRequest` → `KokoroSession.synthesize` → [branch] `KPipeline` (en-US "a" / en-GB "b", shared `KModel`) | `_english_letters_slowed` | `GermanPipeline` (`EspeakG2P("de")` → `to_kokoro_phonemes` → `split_phonemes` → `KModel`) → float32 `SynthesizedAudio` → `write_wav` (`.part`, then rename) → `chunks/ab/ab….wav`. Side arrow: `hand_espeak_data` → `check_espeak_data` feeds both pipelines.
2. **The download and its consent.** User → CLI/web consent screen (`download_plan`: sizes, licences, redirect hosts) → `download_voice_files` → [for each missing file] fetch from huggingface.co / github.com → `<name>.part` → size cap → sha256 check → `os.replace` or `_unpack_wheel` → models folder tree (`kokoro-82m/<rev>`, `spacy/…`, `kokoro-82m-de-thorsten/<rev>`) → `installed_languages()` → `create_kokoro_engine`.
3. **The timeline bar.** A horizontal sample axis. Chapter 1 starts with a [chapter pause 2.0 s] block, then chunk 0, [sentence 0.3], chunk 1, [clause 0.25, edges trimmed], chunk 2 (joins), [heading 1.0], and so on. Chapter 2 starts with [chapter pause] at `ChapterRange.start`. Under the bar, arrows go from each chunk to its read-along `start`/`end` and to its subtitle cues, and from each chapter to its MP3 and to an ffmetadata `[CHAPTER]`.
4. **Output files, chapter by chapter.** `BookWriter.__init__` (names fixed, old read-along deleted) → for each chapter, `add` → [MP3 via `Ffmpeg.run`, then SRT/VTT, then read-along rewritten with `m4b: null`] → `finish` → M4B (ffmetadata + AAC/ipod) → book SRT/VTT → final read-along. Every write goes through `_atomic`: `.partial` → vouch → link/rename. Side path: `write_book_file` → `_write_book` (the same function `finish` uses).

## Surprising or easy-to-misunderstand things

- **The voice's duration is not used for timing.** `AudioChunk.duration` drives progress estimates and fingerprints only. Output re-reads the WAV frame counts (`core/audio.py:20-22`).
- **Kokoro's token timings are dropped.** The English engine fills `TokenTiming`s, but output ignores them. Subtitles share a chunk's time out by character count, and German has no tokens at all (`kokoro_german.py:228`, `docs/subtitles.md:37`).
- **There are two `wav.py` files.** `voices/wav.py` writes chunk WAVs; `output/wav.py` reads and trims them. Chunk files are never modified: trimming happens only while samples are streamed.
- **There are no temporary WAV files for the book.** PCM is piped straight into ffmpeg's stdin as `s16le`, once per chapter for the MP3s and once for the whole M4B, so everything is encoded twice.
- **`"d"` is sci2audio's own code for German.** Kokoro 0.9.4 has no German code (`kokoro_engine.py:97-98`).
- **The German model loader guards against noise.** Without the key renaming, kokoro would load with `strict=False` and the voice would "speak noise", as measured on 13 Nov 2026 (`kokoro_german.py:18-24`). The file on disk is never changed.
- **The download fetches a German `config.json` that is byte-identical to the English one** (`download.py:207`).
- **The Engine methods use camelCase** (`createSession`, `listVoices`), inherited from Abogen. `CancelledError`'s docstring refers to a `cancel()` method that the contract does not have, because the file was copied unchanged.
- **D-554 and the code differ on the slowest pace.** D-554 names three paces (1.0, 0.7, 0.5), but the engine accepts anything from 0.25 to 1.0 (`letters.py:34`).
- **The read-along file is written last on purpose.** Its existence vouches that every audio file it names is complete, so a new run deletes the old one first (`write.py:102-103`, `chapters.py:306-308`).
- **Without overwrite, a file is committed with `os.link`, not rename,** so a file that appears during the run is never clobbered (`write.py:332-349`).
- **Every ffmpeg input is opened with `-protocol_whitelist file,pipe`,** so ffmpeg itself cannot reach the network (`ffmpeg.py:21`).
- **`output` imports `sci2audio.__version__`** from the package root, not from `core`, for the `AI_LABEL` comment tag and the fingerprints. **`chapters.py` imports underscore-private helpers from `write.py`.**
- **Changing the sci2audio version, settings, book info or cover changes every chapter fingerprint,** so chapter files are re-encoded, though the chunk WAVs stay cached.
- **The read-along times assume a gapless decode.** A player that ignores the AAC edit list or the LAME header is about 45 ms late (`docs/readalong-format.md:63`).

Note: the D-numbers come from `governance/kb/decision-log.md` (the archive for D-1 to D-915). `docs/decisions.md` only refers to it.
