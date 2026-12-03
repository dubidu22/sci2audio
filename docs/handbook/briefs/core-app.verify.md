## One-paragraph summary

The architecture is "one program in layers" (D-46). `sci2audio.core` has 7 files and uses the standard library only. It holds frozen dataclasses, six `StrEnum`s and a few pure functions (`check_edits`, `apply_edits`, `to_data`/`from_data`, `captures_to_data`/`captures_from_data`). The dataclasses cover:
- what extraction found (`Content`);
- the laid-out reading document (`Document` of `Block`s, pointed into by `Span`s);
- proposed edits and the script they make (`Edit`, `ScriptPiece`);
- audio pieces (`AudioChunk`);
- study notes (`Capture`, `CaptureFile`).

Five pipeline stages (extraction, layout, textprep, voices, output) import only `core` and never each other. `sci2audio.app` has 26 files and wires the stages together. It runs three kinds of job:
- a **script job**: file in, listening script and report out;
- an **audio job**: file in, one MP3 per chapter plus a read-along file out (an M4B only when the caller asks);
- a **whole-book build** on request.

The app also:
- keeps a chunk cache keyed by a SHA-256 of what decides the sound;
- records every file it puts in the output folder, with its size and SHA-256, before the file is renamed into place. A rerun can then reuse its own work and never touch anyone else's files.
- holds one operating-system lock per working folder;
- holds the opt-in update check.

`web` and `cli` sit on top. `lint-imports` enforces the layer rule.

## Why it exists (the problem it solves, in the user's terms)

Turning a 40-page paper into an audiobook takes minutes to hours of voice time on a laptop. The app layer is there so that:
- **Work is never lost.** A killed or cancelled run keeps every finished sentence in the cache (`chunks/…/<key>.wav`) and every finished chapter. Running again speaks only what is missing (src/sci2audio/app/chunks.py:1-10, audio.py:10-18).
- **Your files are never damaged.** Every file is written under a temporary name (`.<name>.<pid>-<random>.partial`) and renamed into place, so nothing is left half-written (files.py:1-15). A file in the output folder that the job did not write and record is never replaced without `overwrite` (D-163, reuse.py:306-316).
- **Chapters can be added later.** Say you made chapters 1–3 and now choose chapter 4 too. Only chapter 4 is spoken, and the others are reused (#726). This needs the same settings as before: either unchanged, or brought back with `keep_settings`. Otherwise the job refuses with `SettingsChangedError` unless you choose `overwrite`. Adding works only for a book read in printed order.
- **The text is faithful.** Text steps only propose edits. The report lists every proposed edit with its reason and what became of it (D-57, core/edits.py:1-6).

## How it works, step by step

**Script job:** `JobRunner.run_script` → `run_script_job` (app/runner.py:58, app/job.py:203)
1. `check_readable` refuses an unknown suffix. `EXTRACTORS` maps `.epub .markdown .md .pdf .txt` to extract functions (job.py:60-66, 309-313).
2. `script_files` names the outputs `<name>.script.txt`, `<name>.report.json` and `<name>.report.md`, next to the source or in `output_folder`. The working folder gets the record `job.json` (job.py:182-196). `check_folders` refuses an output or working folder that is a file.
3. Existing outputs are refused without `overwrite` before any work (job.py:231-235). With `finish` (#1253), a set of files that a killed run left half in place is completed instead. The files already there are kept when they hold exactly this job's text. Any other file is refused, after the text steps and before anything is written.
4. `read_document`: extraction gives `Content`. Then layout's `build_document(content, LayoutSettings(language=…))` gives a `Document` (job.py:316-345).
5. `resolved` turns `EVERY_CHAPTER` into real chapter indices (chapters.py:176).
6. `prepare_script` (app/script.py:77):
   - textprep's `run_steps` runs the text steps on the **whole** document and settles overlapping edits;
   - `find_chapters` and `selected` pick the chapters;
   - `run.script()` (textprep's `StepRun.script`, which calls core's `apply_edits` on the accepted edits) gives the `ScriptPiece`s;
   - textprep's `cut_utterances` cuts only the chosen chapters' pieces into utterances.
7. `build_report(result, record_form(settings))` (report.py:144). Then `_write` writes the three files together with `write_texts` and writes `job.json` last (job.py:250-286).

**Audio job:** `JobRunner.run_audio` → `run_audio_job` (runner.py:85, audio.py:609)
1. Checks before the lock: the voice name (unless `keep_settings`), the file type, the folders and cancel. Then everything else runs inside `with work_folder_lock(work)` (audio.py:644-650).
2. `read_record(work)` reads `chapters.json` (playable.py:283). Then `read_document` runs. A PDF whose unreadable glyph-number pages hold more than half its characters stops here with `UnreadableTextError` (audio.py:661-667, readability.py:43-53).
3. `_same_book` checks whether the record belongs to this book (title and authors; a version-1 record is matched by its file names). With `keep_settings`, `_kept` brings back the settings the chapters were made with. Only the chapter choice and the output folder come from this job. If the kept language differs, the document is read again (audio.py:670-682).
4. `resolved`, then the output settings take `subtitles` from the job settings. `voice.voice_for(settings.voice, document.language)` picks the voice. The job refuses if that voice's files are not installed (audio.py:683-693).
5. `MadeWith.for_run` builds the made-with record. `judge_whole_book` gives a `BookVerdict` and, when adding or resuming, the union of the chapters made so far and the chosen ones. That union replaces `settings.chapters` (audio.py:695-712, reuse.py:235).
6. `prepare_script`, then `plan_audio` (audio.py:247-294). Each `PlannedChunk` gets its `chunk_key` and a `Pause` kind:
   - PARAGRAPH: first chunk of a new block;
   - HEADING: first chunk after a heading;
   - SENTENCE: next sentence in the same block;
   - CLAUSE: where the length limit cut a sentence;
   - PAUSE_EDIT: at least this after a pause edit.

   Output gives a chapter's first chunk the chapter pause instead. An empty plan stops the job with "there is nothing to read in the chosen chapters".
7. ffmpeg is found, then `write_cover` and `usable_cover` write the cover and decode it once with ffmpeg before any speech (audio.py:341-386). A bad cover only means no cover, never a failed job.
8. `_check_targets` (audio.py:1158-1191) does three things:
   - `kept_files` says which files in the output folder are the job's own;
   - `judge_existing_files` refuses other files in the way unless `overwrite` is set;
   - `judge_chapters` finds the chapters it can take as they are.
9. `_speak` (audio.py:1423):
   - `remove_partials` deletes leftover `.part` files. Then `needed` is built: the chunks not yet `is_finished` in the cache.
   - The engine loads only if something is needed (`_load`).
   - For each chunk, `_one` speaks it with voices' `speak_to_wav`, or takes it from the cache or from earlier in this run.
   - After a chapter's last chunk, `_Chapters.done` writes `spoken/<index>.json`, then that chapter's MP3 (and its SRT/VTT when subtitles are on) through output's `BookWriter`, and records the chapter in `chapters.json` (audio.py:1273-1326).
   - While an earlier run's finished book still stands whole, chapters taken as they are wait, and the output folder and records stay as they were. This lasts until the first chapter that must really be written (#1065, #1070).
10. `chapters.finish()` writes the M4B if asked and the final read-along file. `_skipped` lists the failed utterances. `_record` builds `audio.json`, and `_write_records` writes `audio.json` and `document.json`. Then `chapters.complete()` sets `complete: true` (audio.py:766-776).

**Finished check:** `JobRunner.finished_audio` → `finished_audiobook` (audio.py:970). It takes the folder lock and answers whether the finished audiobook already in place is exactly what this run would make (#115). If so, it returns the chapters, and `convert --with-script` can skip the run.

**Whole book on request:** `JobRunner.run_book` → `build_book` (book.py:102). It takes the folder lock and builds one M4B or MP3 from `spoken/<index>.json` plus the cache. No text step runs and nothing is spoken. A built file is recorded in `chapters.json` under `built` and is reused while its chapters' fingerprints stay the same.

## Key concepts

- **Layer rule.** Each layer imports only layers below it. The contract writes the stages as `a | b | …`, which makes them independent, so they never import each other. `testing` (the conformance suite) shares the app's layer, and a separate contract forbids `cli` and `web` to import it. In the CLAUDE.md words: "Fix the design, never the contract." Enforced in pyproject.toml:231-271.
- **Span.** Characters `start` up to (not including) `end` of block number `block`. An empty span marks a position, such as where a pause goes. Every edit, script piece, audio chunk and capture anchor points back at the original text (core/document.py:130-143).
- **Edit / apply_edits.** A text step returns `Edit(span, kind, reason, step, replacement, to)`. Textprep's runner settles overlapping edits and accepts some. `apply_edits`, called through `StepRun.script()`, turns the accepted edits into `ScriptPiece`s. The original text never changes (core/edits.py:47-193). A `MOVE` edit (#213) reads a whole block at a position in another block, for example a footnote read at its mark.
- **JobSettings.** What one job is made with. `job_settings(saved, choices)` lays a job's choices over the saved settings. `chapters` and `plugins` (`ONE_JOB`) are never taken from the saved file (app/settings.py:44-132).
- **Working folder (project data folder).** One per source file. Its name is the first 16 hex digits of the file's SHA-256, under `<user data>/sci2audio/projects/` (config.py:64-116). Before #469 these folders lived under `<user cache>/sci2audio/jobs/`. `app.projects` moves them over.
- **Chunk cache.** One WAV per utterance at `chunks/<first 2 hex>/<sha256>.wav`. The key is a SHA-256 of a canonical JSON of format (`KEY_FORMAT = 1`), engine, engine_version, voice, speed and text, plus `letter_speed` when it is not 1.0. The span is **not** in the key (chunks.py:51-77).
- **Chapter record (`chapters.json`).** Every file the job puts in the output folder, with name, bytes and SHA-256, recorded *before* the rename ("vouch"). Version 2 also keeps the raw made-with data (`made`), whose hash is `settings` (playable.py:1-50).
- **Made-with / verdicts.** `MadeWith` is a typed view of the raw made-with dict: job settings without the chapters, `[engine, version, voice]`, the output settings and `[title, authors, language]`. Four functions decide what to reuse: `judge_whole_book`, `kept_files`, `judge_existing_files` and `judge_chapters`. The module states "No file access here" (reuse.py:35-37).
- **Fingerprint.** Output's `chapter_fingerprint` is a SHA-256 of:
  - the sci2audio version;
  - the book (title, authors, language, cover hash);
  - the chapter's title, number and count;
  - its spoken chunks;
  - the output settings.

  A chapter is "taken as it is" only when its number, its exact files (all still the job's own) and its fingerprint match, under the same settings key (reuse.py:350-397, output/chapters.py:214).
- **Two locks.** `JobRunner._lock` is a `threading.Lock`: one job per runner (D-138). `work_folder_lock` is an OS lock (`fcntl.flock`, or `msvcrt.locking` on Windows) on `<work>/job.lock`: one job per folder across processes (D-161) (lock.py).
- **VoiceSource.** Names the engine and version without loading anything. `make` loads lazily, so a fully cached rerun never loads the model. `voice_for`, `version_of` and `installed` handle several languages (D-468, D-469, D-471) (app/voice.py:1-13).

## Module map

core/ (1,283 lines in all, by `wc -l`):
- `__init__.py` (103): the stage contract docstring and re-exports.
- `content.py` (306): what extraction records: `SourceFormat`, `Source`, `Metadata`, `Box`, `TextRun`, `TextLine`, `Picture`, `Drawing`, `Page`, `OutlineEntry`, `Content` and the `Item` alias.
- `document.py` (283): the laid-out reading document: `BlockKind`, `FurnitureRole`, `Part`, `Block`, `Span`, `Section`, `LanguageSource`, `LanguageGuess`, `Document`, `SpanError`.
- `edits.py` (249): `EditKind`, `Edit`, `ScriptPiece`, `check_edits`, `apply_edits`, `OverlappingEditsError`.
- `audio.py` (42): `AudioChunk`.
- `captures.py` (224): `CaptureType`, `Anchor`, `Capture`, `CaptureFile` and their JSON form.
- `export.py` (76): `to_data` / `from_data` for golden files and saved jobs (D-60).

app/ (8,219 lines in all):
- `__init__.py` (156): the public API.
- `job.py` (390): the script job, `Phase`, the `JobError` family, `job.json`, `read_document`.
- `audio.py` (1,742): the audio job (planning, speaking, writing chapters, `audio.json`), the finished check `finished_audiobook`, `kept_settings`.
- `runner.py` (168): `JobRunner`, one job at a time. It loads the plugins once and drops plugin steps when `plugins` is false (#667).
- `settings.py` (170): `JobSettings`, the overlay `job_settings` and the record forms `saved_form`, `record_form`, `board_form`.
- `config.py` (203): the settings file, the default folders (config, models, projects, legacy), `file_id`.
- `projects.py` (500): moves old cache-folder working folders into the project folders (#469, D-747, D-748).
- `reuse.py` (397): `MadeWith` and the whole-book and chapter verdicts.
- `playable.py` (429): reading and writing `chapters.json` and `spoken/<index>.json`.
- `chunks.py` (226): cache key, chunk path, finished check, `.part` removal, CACHEDIR.TAG and Time Machine exclusion, `clean_work_folder`.
- `chapters.py` (185): `find_chapters`, `selected`, `resolved`, and the default of leaving out the reference list and publisher pages.
- `book.py` (333): the whole-book build on request (#725).
- `script.py` (129): `prepare_script`, `speakable`.
- `sentences.py` (170): the sentence map over the read-along (#1540; moved into app in #1545).
- `placing.py` (279): where captures show in an audiobook.
- `report.py` (579): the report JSON and Markdown, and the script text.
- `estimate.py` (192): the time-left cost model, a non-negative least-squares fit.
- `files.py` (255): atomic writes; path checks that never go through a link.
- `lock.py` (163): OS locks (`work_folder_lock`, `FolderLock`, `file_lock`).
- `logs.py` (50): prints sci2audio's own warnings and errors plus a library's errors, never a library's warnings.
- `updates.py` (290): the opt-in update check.
- `voice.py` (143): `VoiceSource`, `kokoro_voice`.
- `captures.py` (287): `captures.json` reading and writing, and the carry-over of v1.3 markers.
- `capture_export.py` (329): Markdown, RIS and CSV exports.
- `pictures.py` (257): copies the pictures a Markdown file names, when the command line opens it by path.
- `readability.py` (197): the unreadable-PDF policy and scanned pages.

## Data shapes

- `Span(block:int, start:int, end:int)`. `Block(kind, text, parts, describes, role, label)`. `Part(item:str, start:int)`. `Section(title, level, start, end, children, publisher)`. `Document(content, language, blocks, sections, page_labels, language_source, language_guess)` (document.py).
- `Content(source, pages, metadata, outline)`. `Source(name, format, sha256, encoding, encoding_guessed)`. `Page(number, lines, pictures, drawings, width, height, order, unmapped, recovered, stated_label)`. `TextRun(text, font, size, bold, italic, box, tags)`.
- `Edit(span, kind, reason, step, replacement="", to=None)`. `ScriptPiece(text, span, pause=False)`. `AudioChunk(span, file, duration)`: `file` must be a relative path with forward slashes, with no drive and no `..` (core/audio.py:24-40).
- `Capture(id[16 hex], type, created, changed, anchor, text)` and `Anchor(block, start, end, text)`. The file's keys are `format: "sci2audio-captures"`, `version: 1`, `document`, `captures` and an optional `migrated_from`.
- `JobSettings(language, switched_off, chapters, voice, speed[0.5–2.0], letter_pace, subtitles, plugins, output_folder)`.
- `job.json` (job.py:364-386):
  - `format "sci2audio-job"`, `version 1`, `sci2audio`;
  - `source{name,format,sha256}`, `settings`;
  - `chapters[{index,title,selected,utterances}]`;
  - `files{script,report_json,report_markdown}`.
- `audio.json` (audio.py:1622-1705):
  - `format "sci2audio-audio"`, `version 1`, `sci2audio`, `source{name,format,sha256}`, `settings`;
  - `engine`, `engine_version`, `voice`, `speed`, `duration`;
  - `chapters[{index,title,selected,chunks,seconds}]`;
  - `chunks{total,spoken,reused,skipped}`;
  - `skipped[{chapter,block,start,end,page,printed_page,text,error}]`;
  - `characters_per_second`, `cache_bytes`;
  - `files{m4b,mp3,readalong,subtitles}`;
  - an optional `plugins`.
- `chapters.json` version 2 (playable.py:10-49, 327-354):
  - `format "sci2audio-chapters"`, `version`, `complete`, `settings` (a SHA-256), `planned`;
  - `chapters[{index,title,number,fingerprint,files[{name,bytes,sha256}],spoken}]`;
  - `book`, `pending`, `order` ("book" or "chosen"), `made`;
  - `built[{name,bytes,sha256,kind,chapters}]`.

  Version 1 records still read.
- `spoken/<index>.json`: `format "sci2audio-spoken"`, `version 1`, `chunks`. Each chunk is `[file, duration, [block,start,end], pause, text, continues]` (playable.py:209-226).
- The project folder as app writes it:
  - `job.lock`, `job.json`, `audio.json`, `document.json`, `chapters.json`;
  - `chunks/` (with `CACHEDIR.TAG`), `spoken/`;
  - `cover.jpg` or `cover.png`;
  - `captures.json`, and `markers.json` (from v1.3, only ever read);
  - `pictures/`.

  The web layer adds its own files there: `source/` (its copy of the document), `script/` (its script-job files) and `position.json` (the listening position). A cut-off migration can leave a `from-earlier-version/` folder.
- Config folder: `settings.json` and `update-check.json` (`version, enabled, checked_at, outcome, latest`). Voice files go in `<user data>/sci2audio/models`.

## Concrete examples

1. **Edits become a script** (tests/unit/test_core_objects.py:117-131). Block 1 is `"Sound helps [3].\nIt runs on."`. `Edit(Span(1, 11, 15), EditKind.REMOVE, reason="numeric citation", step="citations")` removes " [3]". Together with the formula and pause edits, `apply_edits` gives these first five pieces:
   ```
   ScriptPiece("1 Introduction", Span(0, 0, 14)),
   ScriptPiece("", Span(0, 14, 14), pause=True),
   ScriptPiece("Sound helps", Span(1, 0, 11)),
   ScriptPiece(".\nIt runs on.", Span(1, 15, 28)),
   ScriptPiece("A formula.", Span(2, 0, 12)),
   ```
2. **Chunk key** for `chunk_key("x", "v", 1.0, "e", "1")`, the input used in tests/unit/test_app_chunks.py:60. I recomputed it with plain Python `json`/`hashlib`, following chunks.py:61-77. The canonical JSON is `{"engine":"e","engine_version":"1","format":1,"speed":1.0,"text":"x","voice":"v"}`, which gives the file `chunks/4c/4ce98cc2008241937cbfdfc2a74fefec1e5e4be87eac734d08b2cf671c374192.wav`.
3. **Default settings file**, exactly as written (tests/unit/test_job_settings_overlay.py:81-93):
   ```
   {
     "version": 1,
     "language": "",
     "switched_off": [
       "footnote-texts"
     ],
     "voice": "",
     "speed": 1.0,
     "letter_pace": "normal",
     "subtitles": false,
     "output_folder": null
   }
   ```
   Chapters and plugins never appear in it.
4. **Settings changed refusal** (tests/unit/test_app_reuse.py:333-342): `error.changes == ["settings speed: 1.0, now 1.2"]`. The whole message is "the chapters made so far were made with other settings (settings speed: 1.0, now 1.2); keep the settings they were made with, or choose to replace them all" (job.py:116-123).
5. **Unreadable font text:** "Das Buch" comes out as `"'DV %XFK"` (content.py:165-166, readability.py:4-5). If such pages hold more than half the characters, the audio job stops (`2 * bad > total`, readability.py:53). Otherwise the report names the pages in a warning.
6. **Page ranges:** `page_ranges` writes runs of three or more as a range with an en dash ("1–3, 7"). A run of two stays "4, 5" (readability.py:183-197).

## Numbers

- core: 7 files, 1,283 lines. app: 26 files, 8,219 lines (`wc -l`). Other packages: extraction 7,116 lines, layout 7,337, textprep 17,842, voices 2,227, output 2,000, web 12,399, testing 2,157, cli.py 1,361 (`find … | xargs cat | wc -l`).
- 22 dataclasses and 6 `StrEnum`s in core. The enums are SourceFormat, BlockKind, FurnitureRole, LanguageSource, EditKind and CaptureType. There are 48 `@dataclass` decorators in app (`grep -c "^@dataclass"`).
- 3 import-linter contracts (1 layers, 2 forbidden) and 5 layer rows (pyproject.toml:231-271).
- Enum sizes: `BlockKind` 10, `FurnitureRole` 7, `EditKind` 5, `LanguageSource` 4, `SourceFormat` 4, `CaptureType` 3, `Phase` 8, `BookVerdict` 5, `ChapterVerdict` 3. `BookVerdict` and `ChapterVerdict` are plain `Enum`s.
- Tests: 36 `tests/unit/test_app_*.py` files with 688 `def test_`; 77 in the 5 `test_core_*.py` files; 5,437 lines matching `def test_` in all of `tests/`.
- Git: 594 commits on main; 81 touch `src/sci2audio/app` or `core`. The first commit touching core is the project setup (#1, 2026-11-10). The first core types came in PR #20 (issue #17), dated 2026-11-12.
- Constants:
  - `ESTIMATE_MIN_CHARACTERS=1000`, `WARM_UP_CALLS=4`, `FAILURES_IN_A_ROW=5` (audio.py:144-146)
  - `STALE_AFTER_SECONDS=3600`, `REPLACE_ATTEMPTS=10` (files.py:29, 35)
  - `WINDOWS_GRACE=3.0` (lock.py:23)
  - update `TIMEOUT=(5,10)`, `LIMIT=1<<20` (updates.py:36-37)
  - `MAX_CAPTURES=6000` (core/captures.py:22)
  - `RECORD_LIMIT` 4 MiB (playable.py:72)
  - `RACY_NS` 2 s (config.py:91)
  - `MIN_SPEED=0.5`, `MAX_SPEED=2.0` (settings.py:17-18)

## Design decisions and their reasons

The D-numbers D-1 to D-915 are in `governance/kb/decision-log.md`, which is in this repo. docs/decisions.md archives rulings up to 2026-11-28. Since 2026-11-29 each ruling is one file in docs/decisions/ (82 files today). ADR-001 to ADR-008 are in `governance/kb/01-audit-and-roadmap/`, and new ADRs go in `docs/adr/`.

- **D-46:** one program in layers, enforced by `lint-imports`. docs/learning/v1.0.md:12 notes that "When a stage needed something from another, the design changed, never the contract".
- **D-63:** core is the stage contract.
- **Q11:** `testing` shares the app's layer and is forbidden to cli and web.
- **D-205:** fastapi, starlette, uvicorn, jinja2, multipart, python_multipart, pydantic and webview are forbidden in core, the five stages, app and testing. Only `web` (and `cli`, which loads web for `sci2audio ui`) may use them.
- **D-57:** steps never change the text. **D-60:** a stable export with no timestamps or paths. **D-61 (3):** the job never stops to ask.
- **D-138:** one job per runner. **D-161:** one job per working folder. **D-226:** cleaning takes the lock (chunks.py:213-226).
- **D-155, D-156:** resume through the cache key. **D-117:** 16-bit mono at one sample rate; `_check_rates` refuses mixed rates (audio.py:1405-1420).
- **#69 and D-119:** no half-written file, and old records go before files are replaced. **D-163:** a finished audiobook is replaced only with `overwrite`. **D-162:** a failed utterance is skipped and listed, and 5 failures in a row stop the job.
- **#723:** chapters become playable one by one. **#725:** whole book on request. **#726:** add chapters. **#1524**, with **#1526**, **#1527** and **#1528**: the made-with view and the reuse verdicts were pulled out into `reuse.py`.
- **D-164, D-747, D-748, #469:** working folders moved from the cache folder to the data folder, "so no system clean-up deletes a project's markers, position or copy of the file". The copy of the file is web's `source/` folder.
- **D-198:** the folder is named by the file hash, so a renamed or moved file still finds its chunks. **#531:** the cache is marked for backup tools to skip.
- **D-159, D-380 to D-384:** time estimate. **D-313, #134:** cover. **D-468, D-469, D-471:** voices per language. **D-494 to D-496:** language source. **D-606:** subtitles. **D-903:** chapter numbering.
- **D-200, D-213, #1556:** settings overlay. **#1557:** `subtitles` and `output_folder` are not in the report or job records. #1557 itself was a rejected request, recorded in `.out-of-scope/subtitles-in-the-report.md`.
- **D-837, #217:** update check, off by default. **ADR-008:** captures (study layer). **ADR 0001** (docs/adr/0001-integration-branch.md): the merge flow. It is process only and does not affect the running program.

## Diagram ideas

1. **Layers.** Five horizontal bands, top to bottom:
   - `cli`
   - `web`
   - `app | testing`
   - `extraction | layout | textprep | voices | output`
   - `core`

   Arrows point downward only. Cross out arrows between stages, and cross out `cli/web → testing`. Mark "fastapi/starlette/uvicorn/jinja2/multipart/pydantic/webview" as forbidden below `web` (`cli` is not checked by that contract).
2. **Data through the stages.**
   - File → [extraction] → `Content`
   - → [layout] → `Document(blocks, sections)`
   - → [textprep `run_steps`] → `Edit`s, overlaps settled, some accepted
   - → [`StepRun.script()` = core `apply_edits`] → `ScriptPiece`s
   - → [textprep `cut_utterances`, called by app `prepare_script`] → `Utterance`s
   - → [app `plan_audio`] → `PlannedChunk(key, pause)`
   - → [voices `speak_to_wav`] → `chunks/xx/key.wav`
   - → [output `BookWriter`] → MP3 per chapter + `.readalong.json` (+ M4B)

   Draw back-arrows from every object to `Span`, labelled "points back at the original".
3. **Project folder tree.** `projects/<16-hex>/` holds:
   - `job.lock`, `job.json`, `document.json`, `audio.json`, `chapters.json`;
   - `chunks/<2hex>/<64hex>.wav` + `CACHEDIR.TAG`, `spoken/<index>.json`;
   - `cover.png`, `captures.json`, `pictures/`;
   - web's `source/`, `script/` and `position.json`, drawn in another colour.

   Draw a dashed arrow from `chapters.json` to the output-folder files `<book> - NN <title>.mp3`, `<book>.readalong.json` and `<book>.m4b`, labelled "vouches for (name, bytes, sha256)".
4. **Reuse decision flow** (`judge_whole_book`):
   - `overwrite?` → REPLACE.
   - Else, no record or another book → FRESH.
   - Else, no chapter counts as made (and not `whole`) → RESUME, or FINISHED if complete.
   - Else, version-1 record → refuse with "earlier version".
   - Else, settings hash differs → refuse: "cannot be matched" with `keep_settings`, else `SettingsChangedError`.
   - Else, record order "chosen" or chosen order not printed → nothing to add if the plan is the same, else refuse ("printed order only").
   - Else, complete and every chosen chapter already made → FINISHED.
   - Else → ADD (if complete) or RESUME, with the union of chapters.

   Then, per chapter, `judge_chapters` gives TAKEN, AGAIN or NEW.

## Surprising or easy-to-misunderstand things

- **The script job takes no folder lock.** It is guarded only by `JobRunner`'s in-process lock; `job.py` never calls `work_folder_lock`. The audio job, the finished check, `build_book` and `clean_work_folder` do take it, and so do the project move and web's document store.
- **Three different records in one folder:**
  - `job.json` is written by the script job.
  - `chapters.json` is updated continuously during an audio job.
  - `document.json` is written when the audio job first puts a file in place (#724) and again at the end.
  - `audio.json` is written only at the end.

  The old `audio.json` and `document.json` are deleted before the first new file is put in place, so they never vouch for files that are being replaced (audio.py:1708-1717).
- **Text steps always run on the whole document**, even when you choose one chapter. Edits in unchosen chapters show as "not spoken" in the report (script.py:1-7).
- **The same sentence twice is spoken once**, because the span is not part of the cache key.
- **`AudioChunk.duration` is not used for timing.** Output times chapters and the read-along from WAV frame counts. The duration is for progress and estimates, and is part of what identifies a made chapter (core/audio.py:17-21).
- **"No global state" has small, deliberate exceptions:**
  - memo caches: `config._file_id` (`lru_cache(maxsize=16)`, keyed by path, inode, mtime and size; a file changed in the last 2 s is always re-hashed), and `functools.cache` around macOS `setxattr` and `getxattr`;
  - `logs.own_warnings_only` adds one handler to the root logger. Each entry point calls it at start-up (cli, the web window), and a second call changes nothing.
- **The settings file never keeps `chapters` or `plugins`.** The report and records never keep `subtitles` or `output_folder` (`NOT_RECORDED`). But `MadeWith` does include the output settings, subtitles too, via `dataclasses.asdict(output_settings)` (reuse.py:101).
- **A version-1 `chapters.json` has no `made`.** Adding chapters to it is refused, and `build_book` refuses with "make the chapters again".
- **`reuse.py` reads no files.** The callers do the file checks and pass the results in as values.
- **The update check lives in `app`.** It uses `requests` with `trust_env=False`, `allow_redirects=False`, a streamed body capped at 1 MiB and two headers, and reads only `tag_name`. The link it shows is built locally, never taken from the answer (updates.py:1-12, 104-126). The server builds it with `available=not config.outside`, so `sci2audio listen` never checks (web/state.py:167-170).
- **No time estimate at the start.** `seconds_left` stays None until the first chapter spoken in this run is done and 1,000 characters are measured. The first 4 voice calls are not measured (warm-up).
- **Windows-specific paths.** A busy lock is retried for up to 3 s. A refused replace or no-overwrite rename is tried up to 10 times in all (#828, #850). A no-overwrite rename that fails because the file exists is raised as `FileExistsError` (#850).
- **Only the web server writes `captures.json`.** The job runner, the audio job and the CLI never read or write it (app/captures.py:11-14). `markers.json` from v1.3 is only ever read.

Files cited are under /Users/colinmeng/Projekte/sci2audio/: src/sci2audio/core/*.py, src/sci2audio/app/*.py, src/sci2audio/output/chapters.py, src/sci2audio/textprep/runner.py, src/sci2audio/web/state.py, src/sci2audio/web/documents.py, pyproject.toml, GLOSSARY.md, governance/kb/decision-log.md, docs/adr/0001-integration-branch.md, docs/learning/v1.0.md, tests/unit/test_core_objects.py, tests/unit/test_app_chunks.py, tests/unit/test_app_reuse.py, tests/unit/test_job_settings_overlay.py.

## Corrections made

- **Summary, core:** the brief said core holds "only frozen dataclasses". It also holds six StrEnums, pure functions and error classes, uses the standard library only, and includes `CaptureFile`. The audio job writes an M4B only when the caller asks (`JOB_OUTPUT = OutputSettings(m4b=False)`). Added the third job, the whole-book build.
- **Why it exists:** "add chapters later" only works under the same settings (unchanged or `keep_settings`) and only in printed order; otherwise the job refuses. Added the temporary-file name pattern.
- **Script job:** added `check_folders` and the `finish` option (#1253). With `finish`, foreign files are refused after the text steps, not before all work. Fixed who does what: `run_steps` and `cut_utterances` are textprep's, and `apply_edits` runs through textprep's `StepRun.script()`.
- **Audio job:** added the pre-lock checks, the re-read when a kept language differs, `resolved` and the subtitle setting before `voice_for`, and the union replacing `settings.chapters`. Added the "nothing to read" refusal and that a chapter's first chunk gets the chapter pause. Added that `_Chapters.done` writes `spoken/<index>.json` and subtitles. Added the waiting/standing behaviour (#1065, #1070) and the `_skipped` step.
- **Added the finished check:** `finished_audiobook` / `JobRunner.finished_audio` (#115) was missing. Added that `build_book` takes the lock and reuses recorded `built` files.
- **Key concepts:** the textprep runner, not the app, accepts edits; added `MOVE` edits. The fingerprint also hashes the sci2audio version and the cover's hash. Fingerprint matching needs exact file names, all owned, under the same settings key. Added `KEY_FORMAT` and the old cache location.
- **Module map:** filled in core contents (`SourceFormat`, `Item`, `SpanError`, `OverlappingEditsError`, `CaptureType`) and fuller descriptions for runner, settings, config, chunks, chapters, lock, logs and pictures. sentences.py moved into app in #1545. pictures.py runs only for the command line.
- **Data shapes:** `audio.json` also has `version`, `sci2audio`, `source` and `settings`; spelled out the `skipped` entries. `chapters.json` also has `format` and `version`. `spoken/` files also have `version` and the `chunks` key. The `AudioChunk` path check is in core/audio.py and also refuses drives and `..`. Added the web layer's own project-folder files (`source/`, `script/`, `position.json`), `from-earlier-version/` and the models folder.
- **Concrete examples:** the default settings file was not byte for byte as given. Replaced it with the real indented text, where `switched_off` spans several lines. Fixed the line ranges for the test example and the error message (test_app_reuse.py:333-342, job.py:116-123). The chunk key was recomputed and confirmed. Added the en dash to the page-range example and the report-warning case.
- **Numbers:** the first commit touching core is #1 (2026-11-10), not #20; #20 is the first core types PR (issue #17, 2026-11-12). Added more enum sizes and noted that BookVerdict and ChapterVerdict are plain Enums. Added `REPLACE_ATTEMPTS`, `RACY_NS` and the speed limits. Re-measured every line count, test count and commit count; all matched.
- **Design decisions:**
  - The decision log is in the repo (governance/kb/decision-log.md, D-1 to D-915), not "not fully in this repo"; said where ADR-008 lives.
  - The D-205 list also forbids multipart and python_multipart, and cli is not in that contract.
  - Replaced the unclear note about `default_projects_root` and the copy of the file: the copy is web's `source/`.
  - "#1524–#1528" was wrong: #1525 is an unrelated web PR. Now #1524 with #1526, #1527 and #1528.
  - #1557 was a rejected request recorded in .out-of-scope.
- **Diagrams:** fixed diagram 2 so `apply_edits` runs through textprep's `StepRun.script()` and `cut_utterances` is textprep's. Added the `keep_settings` and order branches to diagram 4. Added web's files and the forbidden-package details.
- **Surprising things:**
  - `document.json` is also written early (#724), not only at the end.
  - The project move and web's document store also take the folder lock.
  - `_file_id` is keyed by path too, with `maxsize=16`; `getxattr` is cached as well.
  - The `asdict` line is reuse.py:101, not 100.
  - The update check streams its answer with a 1 MiB cap; `listen` passes `available=not config.outside` rather than a literal `False`.
  - The Windows retry count is "in all" and also covers no-overwrite renames.
