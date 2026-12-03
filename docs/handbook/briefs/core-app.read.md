## One-paragraph summary

The architecture is "one program in layers" (D-46). `sci2audio.core` (7 files) holds only frozen dataclasses: what extraction found (`Content`), the laid-out reading document (`Document` of `Block`s), proposed edits (`Edit`, `ScriptPiece`), audio pieces (`AudioChunk`) and study notes (`Capture`). Five pipeline stages (extraction, layout, textprep, voices, output) import only `core`. `sci2audio.app` (26 files) wires the stages together. It runs a **script job** (file in, listening script and report out) and an **audio job** (file in, one MP3 per chapter plus a read-along file out). It keeps a chunk cache keyed by a SHA-256 of what decides the sound, records every file it writes with its size and hash so a rerun can reuse its own work and never touch anyone else's, holds one lock per working folder, and runs the opt-in update check. `web` and `cli` sit on top. `lint-imports` enforces the layer rule.

## Why it exists (the problem it solves, in the user's terms)

Turning a 40-page paper into an audiobook takes minutes to hours of voice time on a laptop. The app layer is there so that:
- **Work is never lost.** A killed or cancelled run keeps every spoken sentence (`chunks/…wav`) and every finished chapter. Running again speaks only what is missing (src/sci2audio/app/chunks.py:1-10, audio.py:10-18).
- **Your files are never damaged.** Every file is written under a temporary name and renamed into place, so nothing is ever half-written (files.py:1-15). A file the job did not write and record is never replaced without `overwrite` (D-163, reuse.py:306-316).
- **Chapters can be added later.** If you heard chapters 1–3 and now want 4, only chapter 4 is spoken, with the same voice and settings (#726).
- **The text is faithful.** Text steps only propose edits, and the report lists every one with its reason (D-57, core/edits.py:1-6).

## How it works, step by step

**Script job:** `JobRunner.run_script` → `run_script_job` (app/runner.py:58, app/job.py:203)
1. `check_readable` refuses an unknown suffix. `EXTRACTORS` maps `.epub .markdown .md .pdf .txt` to extract functions (job.py:60-66, 309).
2. `script_files` names the outputs `<name>.script.txt`, `<name>.report.json`, `<name>.report.md` and the record `job.json` (job.py:182-196). Existing outputs are refused without `overwrite`, and this check comes before any work (job.py:231-235).
3. `read_document`: extraction gives `Content`, then layout's `build_document(content, LayoutSettings(language=…))` gives `Document` (job.py:316-345).
4. `resolved` turns `EVERY_CHAPTER` into real indices (chapters.py:176).
5. `prepare_script` (app/script.py:77): `run_steps` runs the text steps on the **whole** document, then `find_chapters` and `selected`, then `cut_utterances` cuts only the chosen chapters into utterances.
6. `build_report` (report.py:144), then `_write` writes the three files with `write_texts` and writes `job.json` last (job.py:250-286).

**Audio job:** `JobRunner.run_audio` → `run_audio_job` (runner.py:85, audio.py:609)
1. Checks: voice name, file type, folders, cancel. Then `with work_folder_lock(work)` (audio.py:644-650).
2. `read_record(work)` reads `chapters.json` (playable.py:283). `read_document` runs. A PDF that is mostly glyph numbers stops here with `UnreadableTextError` (audio.py:663-667, readability.py:43-53).
3. `_same_book` checks whether the record belongs to this book. With `keep_settings`, `_kept` brings back the old settings (audio.py:673-682).
4. `voice.voice_for(settings.voice, document.language)` picks the voice. It refuses if the voice pack is not installed (audio.py:687-693).
5. `MadeWith.for_run` builds the made-with record. `judge_whole_book` gives `BookVerdict` and possibly a union of chapters (audio.py:695-712, reuse.py:235).
6. `prepare_script`, then `plan_audio`. Each `PlannedChunk` gets its `chunk_key` and a `Pause` kind: PARAGRAPH, HEADING, SENTENCE, CLAUSE or PAUSE_EDIT (audio.py:247-294).
7. `write_cover` and `usable_cover` decode the cover once with ffmpeg before any speech (audio.py:341-386).
8. `_check_targets` refuses foreign files in the way and finds chapters it can take as they are (`judge_chapters`) (audio.py:1158-1191).
9. `_speak` (audio.py:1423):
   - `remove_partials` clears leftovers and builds `needed`, the chunks not yet `is_finished`.
   - The engine loads only if something is needed (`_load`).
   - For each chunk, `_one` speaks it with `speak_to_wav`, or takes it from the cache.
   - After a chapter's last chunk, `_Chapters.done` writes that chapter's MP3 through output's `BookWriter` and records it in `chapters.json` (audio.py:1273-1326).
10. `chapters.finish()` writes the M4B if asked and the final read-along file. `_record` builds `audio.json`, `_write_records` writes `audio.json` and `document.json`, and `chapters.complete()` sets `complete: true` (audio.py:768-776).

**Whole book on request:** `JobRunner.run_book` → `build_book` (book.py:102) rebuilds one M4B or MP3 from `spoken/<index>.json` plus the cache. No text step and no voice run.

## Key concepts

- **Layer rule.** Each layer imports only layers below it. The stages never import each other. In the CLAUDE.md words: "Fix the design, never the contract." Enforced in pyproject.toml:231-271.
- **Span.** Characters `start` up to `end` in block `block`. An empty span marks a position, such as where a pause goes. Every edit, script piece, audio chunk and capture points back at the original through a span (core/document.py:130-143).
- **Edit / apply_edits.** A text step returns `Edit(span, kind, reason, step, replacement, to)`. The app accepts some, and `apply_edits` produces `ScriptPiece`s. The original text never changes (core/edits.py:47-193).
- **JobSettings.** What one job is made with. `job_settings(saved, choices)` lays a job's choices over the saved settings. `chapters` and `plugins` are never taken from the saved file (`ONE_JOB`) (app/settings.py:44-132).
- **Working folder (project folder).** One per source file. Its name is the first 16 hex digits of the file's SHA-256, under `<user data>/sci2audio/projects/` (config.py:64-116).
- **Chunk cache.** One WAV per utterance at `chunks/<2 hex>/<sha256>.wav`. The key is a SHA-256 of a canonical JSON of format, engine, engine_version, voice, speed and text (plus letter_speed when it is not 1.0). The span is **not** in the key (chunks.py:51-77).
- **Chapter record (`chapters.json`).** Every file the job put in the output folder, with name, bytes and SHA-256, written *before* the rename ("vouch"). The record also holds the made-with data and its hash (playable.py:1-50).
- **Made-with / verdicts.** `MadeWith` is a typed view of the raw made-with dict. `judge_whole_book`, `kept_files`, `judge_existing_files` and `judge_chapters` decide what to reuse. They are pure functions with "No file access here" (reuse.py:35-37).
- **Fingerprint.** Output's `chapter_fingerprint` of book info, title, number, count, spoken chunks and settings. A chapter is "taken as it is" only when its number, its files and its fingerprint all match (reuse.py:350-397).
- **Two locks.** `JobRunner._lock` is a `threading.Lock`, one job per runner (D-138). `work_folder_lock` is an OS `flock`/`msvcrt` lock on `<work>/job.lock`, one job per folder across processes (D-161) (lock.py).
- **VoiceSource.** Names the engine and version without loading anything. `make` loads lazily, so a fully cached rerun never loads the model (app/voice.py:1-13).

## Module map

core/ (1,283 lines in all, by `wc -l`):
- `__init__.py` (103): the stage contract docstring and re-exports.
- `content.py` (306): what extraction records: `Source`, `Metadata`, `Box`, `TextRun`, `TextLine`, `Picture`, `Drawing`, `Page`, `OutlineEntry`, `Content`.
- `document.py` (283): the laid-out reading document: `BlockKind`, `FurnitureRole`, `Part`, `Block`, `Span`, `Section`, `LanguageSource`, `LanguageGuess`, `Document`.
- `edits.py` (249): `EditKind`, `Edit`, `ScriptPiece`, `check_edits`, `apply_edits`.
- `audio.py` (42): `AudioChunk`.
- `captures.py` (224): `Anchor`, `Capture`, `CaptureFile` and their JSON form.
- `export.py` (76): `to_data` / `from_data` for golden files and saved jobs (D-60).

app/ (8,219 lines in all):
- `__init__.py` (156): the public API.
- `job.py` (390): the script job, `Phase`, the `JobError` family, `job.json`.
- `audio.py` (1,742): the audio job: planning, speaking, writing chapters, `audio.json`, the finished check.
- `runner.py` (168): `JobRunner`, one job at a time; loads plugins once.
- `settings.py` (170): `JobSettings`, the overlay and the record forms.
- `config.py` (203): the settings file, the default folders, `file_id`.
- `projects.py` (500): moves old cache folders into the project folders (#469).
- `reuse.py` (397): `MadeWith` and the whole-book and chapter verdicts.
- `playable.py` (429): `chapters.json` and `spoken/<index>.json` read and write.
- `chunks.py` (226): cache key, chunk path, finished check, CACHEDIR.TAG and Time Machine exclusion, clean.
- `chapters.py` (185): `find_chapters`, the reference-list and publisher defaults.
- `book.py` (333): whole-book build on request (#725).
- `script.py` (129): `prepare_script`, `speakable`.
- `sentences.py` (170): the sentence map over the read-along (#1540).
- `placing.py` (279): where captures show in an audiobook.
- `report.py` (579): the report JSON and Markdown, and the script text.
- `estimate.py` (192): time-left cost model, a non-negative least-squares fit.
- `files.py` (255): atomic writes; never through a link.
- `lock.py` (163): OS locks.
- `logs.py` (50): print only sci2audio's own warnings.
- `updates.py` (290): the opt-in update check.
- `voice.py` (143): `VoiceSource`, `kokoro_voice`.
- `captures.py` (287): `captures.json` I/O and the v1.3 markers carry-over.
- `capture_export.py` (329): Markdown, RIS and CSV exports.
- `pictures.py` (257): copies the pictures a Markdown file names.
- `readability.py` (197): unreadable-PDF policy and scanned pages.

## Data shapes

- `Span(block:int, start:int, end:int)`. `Block(kind, text, parts, describes, role, label)`. `Part(item:str, start:int)`. `Section(title, level, start, end, children, publisher)`. `Document(content, language, blocks, sections, page_labels, language_source, language_guess)` (document.py).
- `Content(source, pages, metadata, outline)`. `Source(name, format, sha256, encoding, encoding_guessed)`. `Page(number, lines, pictures, drawings, width, height, order, unmapped, recovered, stated_label)`. `TextRun(text, font, size, bold, italic, box, tags)`.
- `Edit(span, kind, reason, step, replacement="", to=None)`. `ScriptPiece(text, span, pause=False)`. `AudioChunk(span, file, duration)`, where `file` must be relative with forward slashes (audio.py:24-40).
- `Capture(id[16 hex], type, created, changed, anchor, text)`. File keys are `format: "sci2audio-captures"`, `version: 1`, `document`, `captures` and an optional `migrated_from`.
- `JobSettings(language, switched_off, chapters, voice, speed[0.5–2.0], letter_pace, subtitles, plugins, output_folder)`.
- `job.json`: `format "sci2audio-job"`, `version`, `sci2audio`, `source{name,format,sha256}`, `settings`, `chapters[{index,title,selected,utterances}]`, `files{script,report_json,report_markdown}` (job.py:364-386).
- `audio.json`: `format "sci2audio-audio"`, plus `engine`, `engine_version`, `voice`, `speed`, `duration`, `chapters[{index,title,selected,chunks,seconds}]`, `chunks{total,spoken,reused,skipped}`, `skipped[…]`, `characters_per_second`, `cache_bytes`, `files{m4b,mp3,readalong,subtitles}`, and an optional `plugins` (audio.py:1646-1705).
- `chapters.json` v2: `complete`, `settings`(sha256), `planned`, `chapters[{index,title,number,fingerprint,files[{name,bytes,sha256}],spoken}]`, `book`, `pending`, `order`("book"|"chosen"), `made`, `built[{…,kind,chapters}]` (playable.py:10-49).
- `spoken/<index>.json`: `format "sci2audio-spoken"`. Each chunk is `[file, duration, [block,start,end], pause, text, continues]` (playable.py:209-226).
- Project folder: `job.lock`, `job.json`, `audio.json`, `document.json`, `chapters.json`, `chunks/` (with `CACHEDIR.TAG`), `spoken/`, `cover.jpg|png`, `captures.json`, `markers.json` (v1.3, read only) and `pictures/`.
- Config folder: `settings.json` and `update-check.json` (`version, enabled, checked_at, outcome, latest`).

## Concrete examples

1. **Edits become a script** (tests/unit/test_core_objects.py:117-131). Block 1 is `"Sound helps [3].\nIt runs on."`. `Edit(Span(1, 11, 15), EditKind.REMOVE, reason="numeric citation", step="citations")` removes " [3]". With the formula and pause edits, `apply_edits` gives:
   ```
   ScriptPiece("1 Introduction", Span(0, 0, 14)),
   ScriptPiece("", Span(0, 14, 14), pause=True),
   ScriptPiece("Sound helps", Span(1, 0, 11)),
   ScriptPiece(".\nIt runs on.", Span(1, 15, 28)),
   ScriptPiece("A formula.", Span(2, 0, 12)),
   ```
2. **Chunk key** for `chunk_key("x", "v", 1.0, "e", "1")`, the input used in tests/unit/test_app_chunks.py:60. I worked this out with plain Python, copying the code in chunks.py:61-77; I did not import the package. The canonical JSON is `{"engine":"e","engine_version":"1","format":1,"speed":1.0,"text":"x","voice":"v"}`, which gives the file `chunks/4c/4ce98cc2008241937cbfdfc2a74fefec1e5e4be87eac734d08b2cf671c374192.wav`.
3. **Default settings file**, byte for byte (tests/unit/test_job_settings_overlay.py:81-93):
   ```
   {"version": 1, "language": "", "switched_off": ["footnote-texts"], "voice": "", "speed": 1.0, "letter_pace": "normal", "subtitles": false, "output_folder": null}
   ```
   The real file is indented by 2 spaces. Chapters and plugins never appear in it.
4. **Settings changed refusal** (tests/unit/test_app_reuse.py:338-340): `error.changes == ["settings speed: 1.0, now 1.2"]`. The message begins "the chapters made so far were made with other settings (settings speed: 1.0, now 1.2)" and ends "keep the settings they were made with, or choose to replace them all" (job.py:119-123).
5. **Unreadable font text:** "Das Buch" comes out as `"'DV %XFK"` (content.py:165). If such pages hold more than half the characters, the job stops (`2 * bad > total`, readability.py:53).
6. **Page ranges:** `page_ranges` writes runs as "1-3, 7" with an en dash; a run of two stays "4, 5" (readability.py:183-197).

## Numbers

- core: 7 files, 1,283 lines. app: 26 files, 8,219 lines (`wc -l`). Other packages: extraction 7,116 lines, layout 7,337, textprep 17,842, voices 2,227, output 2,000, web 12,399, testing 2,157, cli.py 1,361 (`find … | xargs cat | wc -l`).
- 22 dataclasses and 6 `StrEnum`s in core. 48 `@dataclass` decorators in app (`grep -c "^@dataclass"`).
- 3 import-linter contracts (1 layers, 2 forbidden) and 5 layer rows (pyproject.toml:231-271).
- Enum sizes: `BlockKind` 10, `FurnitureRole` 7, `EditKind` 5, `Phase` 8, `BookVerdict` 5, `ChapterVerdict` 3.
- Tests: 36 `tests/unit/test_app_*.py` files with 688 `def test_`; 77 in `test_core_*.py`; 5,437 in all of `tests/` (`grep -c`/`wc -l`).
- Git: 594 commits on main; 81 touch `src/sci2audio/app` or `core`. The first core commit is #20, dated 2026-11-12 (`git log`).
- Constants:
  - `FAILURES_IN_A_ROW=5`, `WARM_UP_CALLS=4`, `ESTIMATE_MIN_CHARACTERS=1000` (audio.py:144-146)
  - `STALE_AFTER_SECONDS=3600` (files.py:29)
  - `WINDOWS_GRACE=3.0` (lock.py:23)
  - update `LIMIT=1<<20`, `TIMEOUT=(5,10)` (updates.py:36-37)
  - `MAX_CAPTURES=6000` (core/captures.py:22)
  - `RECORD_LIMIT` 4 MiB (playable.py:72)

## Design decisions and their reasons

- **D-46:** one program in layers, enforced by `lint-imports`. docs/learning/v1.0.md:12 notes that "When a stage needed something from another, the design changed, never the contract". **D-63:** core is the stage contract. **Q11:** `testing` shares the app's layer and is forbidden to cli and web. **D-205:** only `web` may import fastapi, starlette, uvicorn, jinja2, pydantic or webview.
- **D-57:** steps never change the text. **D-60:** a stable export with no timestamps or paths. **D-61(3):** the job never stops to ask.
- **D-138:** one job per runner. **D-161:** one job per working folder. **D-226:** cleaning takes the lock (chunks.py:213-226).
- **D-155, D-156:** resume through the cache key. **D-117:** 16-bit mono at one sample rate. `_check_rates` refuses mixed rates (audio.py:1405-1420).
- **D-119, #69:** no half-written file. **D-163:** a finished audiobook is replaced only with `overwrite`. **D-162:** a failed utterance is skipped and listed; 5 in a row stop the job.
- **#723:** chapters become playable one by one. **#725:** whole book on request. **#726:** add chapters. **#1524–#1528:** the reuse verdicts were pulled out into `reuse.py`.
- **D-164, D-747, D-748, #469:** working folders moved from the cache folder to the data folder "so no system clean-up deletes a project's markers, position or copy of the file". Note that `config.default_projects_root` (config.py:64-70) does not keep a copy of the file itself. **D-198:** the folder is named by the file hash, so a renamed file still finds its chunks. **#531:** the cache is marked for backup tools to skip.
- **D-159, D-380–D-384:** time estimate. **D-313, #134:** cover. **D-468/469/471:** voices per language. **D-494–496:** language source. **D-606:** subtitles. **D-903:** chapter numbering.
- **D-200, D-213, #1556:** settings overlay. **#1557:** subtitles and folder are not recorded.
- **D-837, #217:** update check, off by default. **ADR-008:** captures. **ADR 0001** (docs/adr/0001-integration-branch.md): merge flow (process only, not runtime).
- The D-numbers point to a decision log that is not fully in this repo; docs/decisions.md has been the archive since 28 Nov, with one file per ruling in docs/decisions/ (82 files).

## Diagram ideas

1. **Layers.** Five horizontal bands, top to bottom:
   - `cli`
   - `web`
   - `app | testing`
   - `extraction | layout | textprep | voices | output`
   - `core`

   Arrows point downward only. Cross out arrows between stages, and cross out `cli/web → testing`. Mark "fastapi/uvicorn/jinja2/pydantic/webview" as importable only from `web`.
2. **Data through the stages.** File → [extraction] → `Content` → [layout] → `Document(blocks, sections)` → [textprep `run_steps`] → `Edit`s → [app `apply_edits`/`cut_utterances`] → `ScriptPiece`s/`Utterance`s → [app `plan_audio`] → `PlannedChunk(key, pause)` → [voices `speak_to_wav`] → `chunks/xx/key.wav` → [output `BookWriter`] → MP3 per chapter + `.readalong.json` (+ M4B). Draw back-arrows from every object to `Span`, labelled "points back at the original".
3. **Project folder tree.** `projects/<16-hex>/` holds `job.lock`, `job.json`, `document.json`, `audio.json`, `chapters.json`, `chunks/<2hex>/<64hex>.wav` + `CACHEDIR.TAG`, `spoken/<index>.json`, `cover.png`, `captures.json` and `pictures/`. Draw a dashed arrow from `chapters.json` to the output-folder files `<book> - NN <title>.mp3`, `<book>.readalong.json` and `<book>.m4b`, labelled "vouches for (name, bytes, sha256)".
4. **Reuse decision flow** (`judge_whole_book`):
   - `overwrite?` → REPLACE.
   - Else, no record or another book → FRESH.
   - Else, no chapter made (and not whole) → RESUME, or FINISHED if complete.
   - Else, version-1 record → refuse with "earlier version".
   - Else, settings hash differs → `SettingsChangedError`.
   - Else, order "chosen" → nothing to add, or refuse.
   - Else, complete and every chosen chapter already made → FINISHED.
   - Else → ADD (if complete) or RESUME, with the union of chapters.

   Then, per chapter, `judge_chapters` gives TAKEN, AGAIN or NEW.

## Surprising or easy-to-misunderstand things

- **The script job takes no folder lock.** It is guarded only by `JobRunner`'s in-process lock; `job.py` never calls `work_folder_lock`. The audio job, the finished check, `build_book` and `clean_work_folder` do take it.
- **Three different records in one folder.** `job.json` is written by the script job. `audio.json` and `document.json` are written when an audio job ends. `chapters.json` is updated continuously during an audio job. `audio.json` and `document.json` are deleted before the first new file is put in place, so they never vouch for files that are being replaced (audio.py:1708-1717).
- **Text steps always run on the whole document**, even when you choose one chapter. Edits in unchosen chapters show as "not spoken" in the report (script.py:1-7).
- **The same sentence twice is spoken once**, because the span is not part of the cache key.
- **`AudioChunk.duration` is not used for timing.** Output times chapters and the read-along from WAV frame counts (core/audio.py:17-21).
- **"No global state" has small, deliberate exceptions:**
  - memo caches: `config._file_id` (`lru_cache`, keyed by inode, mtime and size; a file changed in the last 2 s is always re-hashed) and `functools.cache` around macOS `setxattr`;
  - `logs.own_warnings_only` adds a handler to the root logger once per entry point.
- **The settings file never keeps `chapters` or `plugins`.** The report and records never keep `subtitles` or `output_folder` (`NOT_RECORDED`). But `MadeWith` does include the output settings (subtitles too) via `dataclasses.asdict(output_settings)` (reuse.py:100).
- **A version-1 `chapters.json` has no `made`.** Adding chapters to it is refused, and `build_book` refuses with "make the chapters again".
- **`reuse.py` reads no files.** File checks are done by the callers and passed in as values.
- **The update check lives in `app`**, uses `requests` with `trust_env=False`, `allow_redirects=False` and two headers, and reads only `tag_name`. The link it shows is built locally, never taken from the answer (updates.py:1-12, 104-126). `sci2audio listen` builds it with `available=False` (web/state.py:167-170).
- **No time estimate at the start.** `seconds_left` stays None until the first chapter is done and 1,000 characters are measured. The first 4 voice calls are not measured (warm-up).
- **Windows-specific paths.** The lock retries for 3 s, refused replaces retry up to 10 times (#828), and a no-overwrite rename that fails as access denied is raised as `FileExistsError` (#850).
- **Only the web server writes `captures.json`.** The job runner, the audio job and the CLI never touch it (app/captures.py:11-14). `markers.json` from v1.3 is only ever read.

Files cited are under /Users/colinmeng/Projekte/sci2audio/: src/sci2audio/core/*.py, src/sci2audio/app/*.py, pyproject.toml, GLOSSARY.md, docs/adr/0001-integration-branch.md, docs/learning/v1.0.md, tests/unit/test_core_objects.py, tests/unit/test_app_chunks.py, tests/unit/test_app_reuse.py, tests/unit/test_job_settings_overlay.py.
