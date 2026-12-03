## One-paragraph summary

sci2audio (version `1.5.0`, from `src/sci2audio/__init__.py`, which hatch reads as the version source, `pyproject.toml` `[tool.hatch.version]`) is a free desktop app. Its licence is `GPL-3.0-or-later AND OFL-1.1`; the OFL part covers only the bundled fonts. It turns a scientific text into a **faithful audiobook** and runs entirely offline. It reads PDF, EPUB, Markdown or plain text in English or German. It finds the reading order and structure, then prepares a *listening script*. Every change made for listening is a marked edit with a reason, listed in a report, and each kind of change can be switched off. A local Kokoro voice speaks the script: 28 English voices (default `af_heart`) and the German voice Thorsten (`dm_thorsten`). The output is:
- one MP3 per chapter
- an M4B with chapter marks and cover
- a read-along JSON file
- optionally, SRT and WebVTT subtitles

The interface is a set of local web pages served on 127.0.0.1. You open them in the browser (`sci2audio ui`) or in an app window (`sci2audio-app`, pywebview, on macOS and Windows). The interface plays the book and highlights each sentence as it is read. While listening you can keep notes, quotes and marks ("captures") with N, Q and M, and save them as Markdown or CSV files. A command line (`sci2audio script | convert | voices | clean | listen | ui`) does the same jobs (`README.md:1-14`, `src/sci2audio/cli.py:1-8`).

## Why it exists (the problem it solves, in the user's terms)

- Students, PhD candidates and researchers want to listen to papers, theses and textbooks "on the commute, while walking, to rest their eyes, or alongside reading". They do not want citations, footnote marks, page furniture and formulas to wreck the listening (`docs/design/PRODUCT.md:15`).
- Readers with dyslexia, low vision or ADHD, and other print-disabled readers, are a named core group. For them, read-along, reliable playback and control over what is spoken are core features (`PRODUCT.md:16`).
- What sets sci2audio apart is how it prepares the text, not the voice. It handles:
  - two-column layout, running heads and line-end hyphens
  - citations, URLs and DOIs
  - statistics, units and abbreviations
  - footnotes, read right after their mark
  - spoken notices for tables, figures and formulas

  Neighbouring tools (Abogen, Audiblez, commercial TTS readers) "either read the raw text or rewrite it with AI" (`PRODUCT.md:39`).
- Trust: nothing is summarised and nothing is rewritten silently (D-57). Nothing leaves the computer: no account, no upload, no telemetry. The only network use is the voice download you start yourself and the update check, if you turn it on (`README.md:18-19`).
- It is not built for fiction listeners who want multi-voice drama or emotional performance (`PRODUCT.md:20`).

## How it works, step by step

**Getting started**

1. **Install.** The `.dmg`, `setup.exe` or AppImage bundles Python, sci2audio and an audio-only ffmpeg (`docs/installing.md:3-9`). For the command line, use `uv tool install sci2audio`, adding `--torch-backend cpu` on Linux (1.3 GB instead of 5.6 GB) (`README.md:57-65`). The entry points are:
   - `sci2audio = "sci2audio.cli:main"`
   - the GUI script `sci2audio-app = "sci2audio.web.window:main"`, whose own window needs the extra `sci2audio[window]` (pywebview)

   See `pyproject.toml:55-67`.
2. **Download the voices once, with consent.** `sci2audio voices download` runs `run_voices_command`, which calls `_download` (`cli.py:1109`).
   - `_download` prints `describe_download` (`cli.py:1080`) to stderr. That text groups the files by licence, with each group's file count, size and hosts, and says every file is checked against its SHA-256.
   - It then asks `Download about … now? [y/N]` (`cli.py:1129`). `-y/--yes` skips the question. Without a terminal and without `--yes`, the command refuses with exit code 2.
   - Answering "no" ends with exit code 1.
   - Packs come per language (`PACKS = (ENGLISH, GERMAN)`, `voices/download.py:64`): about 355 MB for English (the Kokoro model, its English voices and a spaCy English model) and about 330 MB for German (`cli.py:486-488`).
3. **Start a job.** `main` (`cli.py:1352`) calls `multiprocessing.freeze_support()` so a packaged build can start its PDF reader processes (D-581). It then calls `run` (`cli.py:1321`). `run` parses the arguments with the parser that `build_parser` builds from the `COMMANDS` table (`cli.py:1246`) and calls the chosen command's function.
   - `_settings` (`cli.py:596`) loads the saved settings with `load_settings` and lays this run's options over them with `job_settings`.
   - `--on`/`--off` change the saved switches rather than replace them.
   - `--ignore-settings` starts from the built-in defaults.

**The script job: `JobRunner.run_script` → `run_script_job`** (`app/runner.py:58`, `app/job.py:203`)

4. **Check before any work.** `check_readable` (`app/job.py:309`) refuses any suffix not in `EXTRACTORS` (`.epub .markdown .md .pdf .txt`, `app/job.py:60-66`). Pasted text is kept as a `.txt` file. An output or working folder that is a file is refused, and so is existing output unless `overwrite` is given. The runner allows one job at a time (`JobBusyError`).
5. **Read the file (extraction).** `read_document` (`app/job.py:316`) picks `extract_pdf`, `extract_epub`, `extract_markdown` or `extract_text` (`Phase.READING`). The result is a `Content` object. A PDF is read in a separate process with limits (D-581; #185): the reader stops above 1 GB of memory, and each step may take 60 s (CHANGELOG 1.4.0).
6. **Find the layout.** `build_document(content, LayoutSettings(language=...))` (`layout/build.py:51`) builds a `Document` (`Phase.LAYOUT`). It holds the blocks in reading order, the sections, the page labels and the language. The language is guessed here when the file states none.
7. **Run the text steps.** After `resolved(settings, document)`, `prepare_script` (`app/script.py:77`) calls `run_steps` (`textprep/runner.py:137`) with the 19 `BUILT_IN_STEPS` from `textprep/registry.py`. Installed plugins run after the built-in steps of their stage. Each step proposes `Edit`s, and when two edits overlap the earlier step wins. `run.script()` then gives the `ScriptPiece`s (`Phase.TEXT_STEPS`).
8. **Choose chapters and cut** (still `Phase.TEXT_STEPS`). `find_chapters` (`app/chapters.py:102`) and `selected` (`app/chapters.py:161`) pick the chosen chapters, in the order given. `cut_utterances` (`textprep/utterances.py:267`) cuts each chosen chapter's pieces into utterances of at most `DEFAULT_MAX_CHARS = 400` characters (`textprep/utterances.py:96`).
9. **Write the files.** `_write` (`app/job.py:250`) writes three files, `FILE.script.txt`, `FILE.report.json` and `FILE.report.md` (`cli.py:1250-1251`), plus the job record `job.json` in the working folder (`Phase.WRITING`, then `Phase.DONE`).

**The audio job: `JobRunner.run_audio` → `run_audio_job`** (`app/runner.py:85`, `app/audio.py:609`)

10. The same preparation runs in memory. Before any speech, the job stops in these cases:
    - a PDF whose unreadable glyph-number pages hold more than half its characters (exit code 5)
    - an existing finished audiobook without `overwrite` (D-163)
    - a missing voice pack for the text's language

    Then come `Phase.LOADING_VOICE` and `Phase.SPEAKING`. Each utterance is spoken into the working folder's chunk cache, keyed by its text, voice, speed and engine version, so a rerun speaks only what is missing (D-155, D-156; `app/audio.py:9-10`). Five voice failures in a row stop the job (D-162).
11. **Each chapter is written as soon as it is spoken** (#723). Its MP3, its part of the read-along file and its subtitles are put in place and recorded in `chapters.json` before the next chapter is spoken (`app/audio.py:12-17`). `Phase.ENCODING` then writes the M4B, if one was asked for. The job's own default writes none (`JOB_OUTPUT`); the CLI passes `--format`, which defaults to `both`.
12. The CLI runs the job in a worker thread (`_audio_in_thread`, `cli.py:943`). A first Ctrl-C stops after the current sentence (D-219); a second Ctrl-C stops at once.
13. **Print the result.** `_print_audio` (`cli.py:1003`) prints "Spoke X of Y sentences, reused Z from the last run; the book is … long." and the files written. If a speech cache is left, it names its size and the `sci2audio clean FILE` command that removes it.

**Listening**

14. Both `sci2audio listen FILE` (`run_listen_command`, `cli.py:1206`) and `sci2audio ui` (`run_ui_command`, `cli.py:1240`) start `sci2audio.web.run` on 127.0.0.1. `sci2audio-app` does the same in its own window.
    - HTML pages (`web/pages.py`): `/`, `/documents/{document_id}`, `/documents/{document_id}/listen` (plus `/listen/chapters/{n}`), `/jobs/{job_id}`, `/captures`, `/voice`, `/settings`, `/privacy`, `/quit` (GET and POST), `/language` and `/appearance`.
    - A JSON API under `/api/v1` (`web/api.py:114`) covers documents, jobs (with server-sent events), captures, settings, updates, voices and the voice download.
15. **The flow in the interface** (CHANGELOG 1.5.0):
    1. Library.
    2. The document page: Prepare (chapters, changes, language, voice).
    3. The making card, with a bar per chapter. It offers "Start listening" once the first chapter is ready.
    4. The Listen page: read-along, and N/Q/M captures.
    5. "Download the audiobook…", which builds an M4B or one MP3 on request from the spoken chapters (#725).

## Key concepts

- **Faithful / Edit (D-57).** A text step never changes text. It proposes an `Edit` of kind `remove`, `replace`, `pause`, `ask` or `move` (`move` added by #213), with a `reason` and a `step` id. "Faithful" does not mean verbatim: citations and URLs are removed by default, but every removal is listed and its category can be switched off (`core/edits.py:37-82`).
- **Text step.** One rule set that looks at the printed text and proposes edits. Each step has an `id`, `languages`, a `category`, a `stage` and an `api_version` (`textprep/steps.py:120`). The step must not change anything or reach the network.
- **Category.** The 12 fixed switch groups, from `page-furniture` to `numbers-and-units`. All are on by default except `footnote-texts` (`textprep/steps.py:27-55`; D-142).
- **Stage.** `BLOCK` steps run before `INLINE` steps, and `MOVE` steps run last. An accepted block edit claims its whole block (D-105) (`textprep/steps.py:79-92`).
- **Listening script.** The text as it will be spoken, after the accepted edits (GLOSSARY).
- **Placeholder / notice.** Table, formula, figure and code blocks (`PLACEHOLDER_KINDS`, `core/document.py:23-41`) are not read. A short notice is read instead, such as "Table 2 is skipped." The notice text comes from `textprep/placeholders.py`.
- **Utterance / chunk.** One voice call of at most 400 characters. A long sentence is cut at a clause, and each later piece is marked `"joins": true` in the read-along file (#480, `docs/readalong-format.md:57`).
- **Speech cache (`chunks`).** The spoken chunks kept for a quick resume. `sci2audio clean` deletes it. It holds a `CACHEDIR.TAG` file so backup tools can skip it, and on macOS it also gets a Time Machine exclusion (`docs/installing.md:65`).
- **Voice pack (D-468).** One language's voice download. A text is read by the chosen voice if it speaks the text's language; otherwise that language's default voice reads it (D-469; `cli.py:1058-1061`).
- **Language guess (D-494 to D-500).** When the file states no language, sci2audio counts common English and German words. One language must outnumber the other at least 3 to 1, with at least 20 such words (`layout/language.py`, `LayoutSettings.language_words = 20`, `language_ratio = 3.0`); otherwise the text is read in English, with a warning. A file tagged as one language whose text is clearly the other is read in the text's language, with a warning (D-496). The `LanguageSource` values (`core/document.py:179`) are `setting`, `file`, `text` and `fallback`.
- **Second run (D-577).** The steps run again over the script; a reading is stable when the second run speaks the same words. Many fixes target this.
- **Captures (ADR-008, D-850).** A mark, note or quote made at a printed sentence. A capture is anchored by block, start, end and the printed text, never by an audio time (GLOSSARY). Captures are kept in `captures.json`. ADR-008 lives in `governance/kb/01-audit-and-roadmap/adr-008-study-layer.md`.
- **Plugins.** Text steps from other packages, loaded through the `sci2audio.text_steps` entry point; the public interface is `sci2audio.textprep.api` (`TEXT_STEP_API = 1`). Loading a plugin has 30 s and its `find` has 60 s per document (`PLUGIN_LOAD_TIMEOUT`, `PLUGIN_TIMEOUT` in `textprep/plugins.py`; `docs/plugins.md:99`). `--no-plugins` runs a job without them.

## Module map (files in scope)

| Path | Lines | Role |
|---|---|---|
| `src/sci2audio/cli.py` | 1361 | The command line: 6 commands, exit codes, progress lines |
| `pyproject.toml` | 271 | Dependencies, entry points, pytest markers, import-linter layers; the version is read from `__init__.py` |
| `README.md` | 144 | User-facing overview, a before/after example, CLI, exit codes, privacy |
| `CHANGELOG.md` | 342 | Releases 1.0.0, 1.4.0, 1.4.1, 1.5.0, and an empty Unreleased section |
| `GLOSSARY.md` | 145 | 33 domain terms under Layout, Text preparation, Making the audiobook, Captures |
| `docs/installing.md` | 90 | Per-OS install, file locations, checksum and attestation checks |
| `docs/baseline.md` | 240 | Performance budget and measured speeds |
| `docs/plugins.md` | 292 | Text-step plugin contract and conformance suite; voice-engine check |
| `docs/subtitles.md` | 47 | SRT and WebVTT rules |
| `docs/readalong-format.md` | 76 | The `readalong.json` version 1 spec |
| `docs/unreadable-pdf-text.md` | 216 | PDFs whose fonts give glyph numbers: detection, letter recognition, stop or warn |
| `docs/learning/v1.0.md` | 39 | "What I learned" draft for phase v1.0; the sections marked *(Colin)* are for Colin to write |
| `docs/learning/phase-template.md` | 12 | Empty template for later phases |
| `docs/design/` | — | See the list below |

Contents of `docs/design/`:
- `PRODUCT.md` (11,659 B), `DESIGN.md` (18,238 B), `design.json` (26,660 B), `IMPLEMENTATION-PROMPT.md` (9,849 B), `prototype-app-brief.md` (3,608 B), `critique-academic-player-prototype-2026-11-15.md` (2,475 B)
- `prototype/`: `index.html` (5,152 B), `app.js` (73,146 B), `app.css` (36,849 B), `data.js` (10,539 B), `i18n.js` (23,253 B), and `fonts/` (Atkinson and Literata woff2 files with their OFL texts)
- `proposals/2026-11-gemini-player-v2/`: a spec `.md` (18,739 B) and a 125,834 B HTML prototype

**Screenshots** in `docs/design/prototype/screens/`, with sizes in bytes:

| File | Size |
|---|---|
| desktop.png | 266,664 |
| listen-dark.png | 270,342 |
| listen-1280.png | 234,407 |
| captures-anki-offline-dark.png | 211,132 |
| captures.png | 209,394 |
| failed.png | 179,639 |
| prepare.png | 176,900 |
| making.png | 172,266 |
| library.png | 171,748 |
| voices.png | 142,886 |
| library-firstrun-de.png | 139,730 |
| settings.png | 115,920 |
| focus.png | 115,464 |

These screenshots are of the design prototype, not of the shipped interface.

## Data shapes

- **`JobSettings`** (`app/settings.py:44-70`). Fields:
  - `language`: `""` means the file's own, else guessed
  - `switched_off: frozenset[Category]`: defaults to `{footnote-texts}`
  - `chapters: tuple[int,...] | EveryChapter | None`: 0-based indices inside; the CLI counts from 1; `None` means every chapter but the reference list
  - `voice`: `""` means the default `af_heart`
  - `speed`: 0.5 to 2.0
  - `letter_pace`: `normal` 1.0, `slower` 0.7, `slowest` 0.5
  - `subtitles: bool`, `plugins: bool`, `output_folder`
- **`Document`** (`core/document.py:213`). Fields: `content`, `language`, `blocks`, `sections`, `page_labels`, `language_source`, `language_guess`. Its checks enforce "nothing may be lost": every extracted item sits in exactly one block (`:232-239`).
- **`Block`**. `kind` is one of `paragraph`, `heading`, `footnote`, `caption`, `list_item`, `furniture`, `table`, `formula`, `figure`, `code`. The other fields are `text`, `parts`, `describes`, `role` and `label`.
- **`Span`**: `block`, `start`, `end`.
- **`Section`**: `title`, `level`, `start`, `end`, `children`, `publisher`.
- **`Edit`** (`core/edits.py:48`): `span`, `kind`, `reason`, `step`, `replacement`, `to`. It has no category field; the category is the proposing step's.
- **`ScriptPiece`**: `text`, `span`, `pause`.
- **Read-along JSON** (`docs/readalong-format.md:20-36`):
  - `format: "sci2audio-readalong"`, `version: 1`, `sample_rate: 24000`, `duration`, `m4b` (`null` while the book is still growing)
  - `chapters[] {title, mp3, start, end, first_chunk}`
  - `chunks[] {chapter, start, end, block, start_char, end_char, joins?}`
  - Times are in seconds, rounded to 3 decimals.
- **Script job record `job.json`** (`app/job.py:364-386`):
  - `format: "sci2audio-job"`, `version: 1`, `sci2audio`
  - `source {name, format, sha256}`, `settings`
  - `chapters [{index, title, selected, utterances}]`
  - `files {script, report_json, report_markdown}`
- **Report JSON extras:**
  - `"unreadable": {"pages": [1, 2, 3], "ranges": "1–3", "stops": true}` (`docs/unreadable-pdf-text.md:211`)
  - `"recovered_pages": {"pages": [2], "ranges": "2"}` (`docs/unreadable-pdf-text.md:137`)
  - `"publisher": true` on a chapter (CHANGELOG 1.4.0)
- **File names:**
  - Audio: `<book> - 01 <chapter>.mp3/.srt/.vtt` and `<book>.m4b/.srt/.vtt`. The number is the chapter's place among the book's chapters (#725).
  - Read-along: `<Book>.readalong.json`.
  - Records named in the source: `job.json`, `audio.json`, `chapters.json`, `document.json`, `project.json`, `position.json`, `markers.json` (1.4), `captures.json` (1.5), and the settings file `settings.json`.

## Concrete examples

1. **README specimen** (`README.md:27-31`).
   - Input: "Participants slept 7.5 h on average (Smith et al., 2020), and reaction times fell by 12 ms per hour of sleep (t(34) = 2.81, p < .01; 95% CI [4.1, 19.9]). Naps, e.g. after lunch, were not counted [3]. The data are available at https://example.org/sleep-data."
   - Output: "Participants slept 7.5 hours on average, and reaction times fell by 12 milliseconds per hour of sleep (t of 34 equals 2.81, p less than .01; 95% confidence interval 4.1 to 19.9). Naps, for example after lunch, were not counted. The data are available."
   - The report lists 13 changes, for example: `“(Smith et al., 2020)” → left out. Reason: citation "(Smith et al., 2020)" is not read (TP-03).`
2. **Units** (`tests/regression/english.toml:203-204`, case `units`). "Doses of 3.5 mg/kg were given at 37 °C." → "Doses of 3.5 milligrams per kilogram were given at 37 degrees Celsius."
3. **Links** (`english.toml:40-45`, case `url-and-e-mail`). "Data are available at https://doi.org/10.1007/s10578-016-0626-7 and www.example.org/data. Contact: j.doe@uni-example.edu." → "Data are available."
4. **Table notice** (`english.toml:271-281`, case `table-with-caption-above`). A caption "Table 2: Mean scores by group.", a table, and "Group A scored higher." → `["Table 2: Mean scores by group.", "Table 2 is skipped.", "Group A scored higher."]`.
5. **German abbreviations** (`tests/regression/german.toml:266-267`, case `de-abbreviations-anywhere`). "Das gilt z. B. für Kinder, d. h. bis 14 Jahre, bzw. für ca. die Hälfte; vgl. dazu ggf. die Regel, die i. d. R. gilt." → "Das gilt zum Beispiel für Kinder, das heißt bis 14 Jahre, beziehungsweise für zirka die Hälfte; vergleiche dazu gegebenenfalls die Regel, die in der Regel gilt."
6. **German hyphens** (`german.toml:16-22`, case `de-hyphen-split-words-join`). "Die Bun-\ndesregierung hat die Unter-\nsuchung im Früh-\njahr veröffentlicht." → "Die Bundesregierung hat die Untersuchung im Frühjahr veröffentlicht."
7. **Glyph-number PDF** (`docs/unreadable-pdf-text.md:6-9`). "Das Buch" extracts as `'DV %XFK`. Voicing that would be "13 minutes of nonsense on a three-page excerpt". When such pages hold more than half of a PDF's characters, the audio job stops before any speech with exit code 5 (`docs/unreadable-pdf-text.md:201-205`).

## Numbers

| What | Value | How measured |
|---|---|---|
| Python files in `src/sci2audio` | 150 files, 61,944 lines | `find … -name '*.py' \| wc -l`; `cat \| wc -l` |
| Files and lines per package | core 7 / 1,283; extraction 14 / 7,116; layout 21 / 7,337; textprep 27 / 17,842; voices 11 / 2,227; output 10 / 2,000; app 26 / 8,219; web 25 / 12,399; testing 7 / 2,157; plus `cli.py` 1,361 and `__init__.py` | same, per folder |
| Built-in text steps | 19 | `BUILT_IN_STEPS` in `textprep/registry.py` |
| Text-step categories | 12 | `Category` enum, `textprep/steps.py:34-45` |
| Voices | 29: 28 English (11 af, 9 am, 4 bf, 4 bm) + 1 German | `_VOICE_NAMES` and `GERMAN_VOICES`, `voices/kokoro_engine.py:103-146` |
| CLI | 6 commands, 10 exit codes (0–8 and 130) | `COMMANDS`, `Exit` in `cli.py` |
| Test files | 277 | `find tests -name 'test_*.py'` |
| Test functions | 5,428 | `grep -E "^(async )?def test_"`; counts definitions, not parametrized cases |
| Entries by test folder | 258 entries (232 test files) in `tests/unit`, 40 in `tests/browser`, 7 in `tests/integration` | `ls \| wc -l` |
| Regression cases | 403 English, 324 German, plus 14 + 1 in `line-end-hyphens-en/de.toml` | `grep -c '^\[\['` on `tests/regression/*.toml` |
| Corpus | 8 PDFs (one German, PrivacyScore), 1 EPUB (*The Time Machine*), 2 Markdown, 2 text files | `ls tests/corpus/*` |
| Pytest markers | 6 (`slow`, `benchmark`, `browser`, `quarantined`, `every_pdf_read`, `deep`) | `pyproject.toml:166-173` |
| Glossary terms | 33 | `grep -c '^\*\*' GLOSSARY.md` |
| ADRs | 1 in `docs/adr` (0001, integration branch); the older ADR-001 to ADR-005, ADR-007 and ADR-008 are in `governance/kb/01-audit-and-roadmap/` | `ls` |
| Ruling files in `docs/decisions/` | 82 | `ls docs/decisions \| wc -l` |
| Archived decisions | D-1 to D-915, in `governance/kb/decision-log.md` | `docs/decisions.md:2` |
| Commits | 594 in total; 212 since `v1.5.0`; 179 from v1.4.1 to v1.5.0; 1 from v1.4.0 to v1.4.1; 132 from v1.0.0 to v1.4.0 | `git rev-list --count` |
| Latest merged PR | #1627 (head of `main`: `717a0d8`) | `git log -1` |
| Interface strings | 843 lines in `web/strings/en.toml` | `grep -c ""` |
| Installer sizes (1.5.0) | dmg about 380 MB, exe about 280 MB, AppImage about 430 MB | `CHANGELOG.md:15-17` |
| Speed on the M4, voice only | CPU 135.2 chars/s (real-time factor 8.6), MPS 100.8 chars/s (6.41) | `docs/baseline.md:34-35` |
| Speed on the M4, 9-page paper (CPU) | 173.17 s for 1,550.7 s of audio | `docs/baseline.md:47` |
| Speech-recognition round trip | word error rate 0.012 (English, 249 words; German, 165 words) | `docs/baseline.md:69, 71` |

## Release history

| Version | Date | What it brought |
|---|---|---|
| 1.0.0 | 2026-11-14 | First release, for English texts. Extraction, layout, text rules, the Kokoro English voices, M4B/MP3 output, the CLI, the web interface and the read-along player. It also included the first German rules (line-end hyphens, reference-list titles) |
| 1.4.0 | 2026-11-19 | First release for testers: installers, the app window, the German voice Thorsten, the language guess, footnotes read at their mark, subtitles, page progress, letter pace, player speed, the remembered listening position, chapter order, the `listen` command, and one folder per document's audiobook |
| 1.4.1 | 2026-11-21 | Mac fix: the app opens again from Finder or the Dock (#716) |
| 1.5.0 | 2026-11-26 | Listening while the book is made, downloading the whole book later, adding chapters later, captures and the Captures page, the opt-in update check, text-step plugins, and recognising letters from glyph shapes |

**Unreleased:** the section is empty, although 212 commits came after v1.5.0. There are no 1.1–1.3 tags. The internal milestone names v1.1–v1.3 still appear in the code and docs, but what they planned shipped in 1.4.0 and 1.5.0.

## CLI reference

- **`script FILE`** takes the shared job options:
  - `-o/--output FOLDER`
  - `--chapters LIST`: for example `1,3-5`, `3,1` or `all`
  - `--on/--off CATEGORY`
  - `--language TAG`
  - `--overwrite`, `--work-folder`, `--ignore-settings`, `--no-plugins`, `-q/--quiet`
- **`convert FILE`** takes the same options, plus:
  - `--voice ID`, `--speed X` (0.5–2.0)
  - `--letter-pace normal|slower|slowest`
  - `--format both|m4b|mp3` (default `both`)
  - `--subtitles/--no-subtitles`, `--with-script`, `--keep-settings`, `--models-folder`
- **`voices`** lists the voices and takes `--models-folder`.
- **`voices download`** takes `-y/--yes`, `--language en|de` (can be repeated) and `--models-folder`.
- **`clean FILE`** takes `--work-folder`.
- **`listen FILE`** takes `-o/--output`, `--work-folder`, `--ignore-settings` and `--no-browser`.
- **`ui`** takes `--no-browser`.
- The top level also takes `--version` and `--help`.

**Exit codes:**

| Code | Meaning |
|---|---|
| 0 | done |
| 1 | failed for another reason (a write, the disk, ffmpeg, the voice, the download, or "no" to the download) |
| 2 | a bad option or value |
| 3 | the file does not exist or is not a file |
| 4 | a file type sci2audio can't read |
| 5 | damaged, protected or can't be opened, or its text can't be read |
| 6 | the voice files are not installed |
| 7 | output files exist, or the chapters were made with other settings |
| 8 | another job is working on this file |
| 130 | stopped with Ctrl-C |

## Glossary digest (25 terms)

1. **Listening script**: the text as it will be spoken, after the accepted edits.
2. **Text step**: one rule set that looks at the printed text and proposes edits; it never changes the text itself.
3. **Edit**: a proposed change to one span of a block (remove, replace, pause, ask), with its reason and category.
4. **Reading**: what the built-in steps say for a span in one language: the span, the words spoken, and the category of the step that reads it.
5. **Unread span**: printed text a built-in step removes, so a second run no longer sees it.
6. **Second run**: the steps run again over the listening script as if it were printed; a reading is stable when the second run speaks the same words.
7. **Edition signal**: a bracketed pair of years, the later more than a year after the first ("(1988/2019)"). It shows the document cites two editions, so a bare page pair ("(153/150)") is a page reference (D-812).
8. **Stress text**: a made-up text that exercises one family of hard reading shapes, listened to in order to find bad readings. It is not a corpus sample and is not checked against a golden file.
9. **Running text**: the rows of a page the paragraph builder joins into paragraphs; neither furniture nor a figure's text.
10. **Figure text**: a figure's labels, ticks and caption rows, read with the figure and decided before any row is joined (`layout.figure_text`, #1548).
11. **Gutter figure**: a figure printed in a wide gutter, read as a column of its own between the two text columns (#873, #938).
12. **Column-top figure**: a figure that opens its column; the rows on it are read right after it as blocks of their own (#932).
13. **Tick row**: a row of two or more pieces, each a gutter's width or more from the next: a plot's ticks, never a sentence's line.
14. **Saved settings**: the choices kept in `settings.json`, that is every job setting except the chosen chapters and the plugin switch.
15. **Job settings**: what one job is made with: the saved settings with the job's own choices laid over them (`job_settings`, #1556).
16. **Record form**: how a record writes the settings: the saved form, the report and job-record form, or the board form.
17. **Working folder**: the job's own folder, holding the chunk cache and the records.
18. **Chapter record**: `chapters.json`, which notes the chapters made and the files put in place.
19. **Made-with**: the settings, voice, output and book details a project's chapters were made with, kept in the chapter record.
20. **Voice pack**: one language's voice download (D-468); which packs are installed is answered by `installed_languages` (#1553).
21. **Taken as it is**: a chapter of an earlier run that is not spoken again, because its number, files and fingerprint match.
22. **Audiobook state**: one of none, growing, finished and whole, finished with files gone, recorded but nothing plays, or record unreadable.
23. **Vouched file**: a file a record names with its size and SHA-256, found at that size and hash.
24. **Capture / Anchor**: a mark, note or quote held by a printed sentence's block, start, end and printed text; never a place in an audiobook.
25. **Sentence / Sentence map / Placement**:
    - Sentence: the chunks the page shows as one.
    - Sentence map: which sentence each chunk belongs to, with the sentence's anchor.
    - Placement: where a capture shows: found, not read, not found, or no audiobook.

## Design decisions and their reasons

- **D-57, faithful edits.** Steps propose edits and never rewrite text. This keeps the report, the read-along view and the category switches working.
- **D-46, layers.** The order is cli → web → app (beside `testing`) → the five stages → core. The stages are independent of each other. import-linter enforces this (`pyproject.toml:231-240`). Under D-205, only `web` may import FastAPI, Starlette, uvicorn, Jinja2, pydantic, multipart and pywebview.
- **D-212, D-213, D-214, D-220 (CLI).** Fixed exit codes and never a traceback (D-212). The settings file is read but never written (D-213). Chapters count from 1 (D-214). Progress goes to stderr and results to stdout (D-220) (`cli.py:10-14`).
- **D-219.** The first Ctrl-C asks the job to stop at its next cancel point, after the current sentence.
- **D-221 / VA-03.** The voice download needs explicit consent, and every file is checked against its SHA-256.
- **D-468 / D-469.** Voices come in per-language packs, and the voice is chosen by the text's language.
- **D-494 to D-500.** The language is guessed by counting common words.
- **D-558 (#213).** A footnote is read right after the sentence holding its mark.
- **D-577.** Readings must be stable on a second run.
- **D-581 (#185).** PDFs are read in a separate process. The limits (1 GB of memory, 60 s per step) come from #185, per CHANGELOG 1.4.0.
- **D-606.** Subtitles are off by default; a cue has at most 2 lines of 42 characters.
- **D-762 / D-772.** A PDF is stopped when its unreadable pages hold more than half its characters. This check runs for PDFs only.
- **D-797.** The installers and the app window use pywebview.
- **D-48.** The voice runs on PyTorch. The project's own lock uses the CPU build on Linux, 1.3 GB instead of 5.6 GB (`pyproject.toml:106-111`).
- **D-670.** The bundled fonts Atkinson Hyperlegible and Literata are under OFL-1.1, hence `license = "GPL-3.0-or-later AND OFL-1.1"`.
- **D-777.** CPython's HTML parser is copied in, so broken markup reads the same on every Python version.
- **ADR-007 (D-41).** The pivot to a free, open-source local app on 9 Nov 2026 (`governance/kb/01-audit-and-roadmap/adr-007-pivot-open-source-local-app.md`).
- **ADR-008.** The Study layer, meaning captures (D-850 for the scope, D-854 for the details).
- **ADR 0001.** The integration branch (`docs/adr/0001-integration-branch.md`).
- **#723 / #725 / #726.** Each chapter is written as soon as it is spoken; the whole-book file is built on request; chapters can be added later.

## Diagram ideas

1. **Pipeline.**
   - Input formats [PDF | EPUB | Markdown | TXT] → `extraction` (`Content`) → `layout.build_document` (`Document`: blocks and sections) → `textprep.run_steps` (19 steps plus plugins → `Edit`s → `ScriptPiece`s) → `app` (chapters → `cut_utterances` → utterances).
   - Then two branches:
     - script job: `script.txt`, `report.json`, `report.md`, plus `job.json`
     - audio job: `voices` (Kokoro) → chunk cache → `output` (an MP3 per chapter, the M4B, `readalong.json`, SRT/VTT)
   - Draw `core` underneath as the shared floor, with every stage pointing down to it only.
2. **User journey.**
   - Main lane: install → first start → Library → open a file → Prepare (chapters; the changes as printed → read as → why; language; voice) → Make, where the first audiobook asks for consent to the voice download → the making card, with a bar per chapter → "Start listening" after chapter 1 → Listen (highlight, N/Q/M captures) → Download the M4B or one MP3 → the Captures page → save as Markdown or CSV.
   - Side lane for the CLI: `voices download` → `script` → `convert` → `listen`.
3. **The edit model, on the README specimen.**
   - Flow: printed sentence → steps in registry order → each `Edit` (remove "(Smith et al., 2020)"; replace "ms" with "milliseconds") → the report line → the spoken sentence.
   - Step order:
     - block: furniture, reference list, formula, table/figure and code notices, footnote texts
     - inline: hidden runs, links, citations, footnote marks, affiliation marks, statistics, numbers, units, abbreviations, slashes, characters, line-end hyphens
     - move: footnote place
   - Show the category switches as toggles on the arrows.
4. **CLI exit codes.** One tree from `run()` (`cli.py:1303-1343`):
   - argparse errors → 2
   - `CliError` carries its own code: 2, 3, 5, 6, or 1 for a failed or refused download
   - `JobError` subclasses through `_JOB_ERRORS`: unsupported → 4, unreadable → 5, settings changed or output exists → 7, busy → 8, cancelled → 130
   - a plain `JobError` → 1
   - `KeyboardInterrupt` → 130
   - any other exception → 1

## Surprising or easy-to-misunderstand things

- **"Faithful" does not mean verbatim.** Citations, URLs and the reference list are removed by default. Faithful means every removal is marked, explained and can be switched off. Numbers such as "7.5" and ".01" stay as printed because the voice reads them well (`README.md:41`).
- **`footnote-texts` works the other way round.** It is the only category off by default, and switching it *on* leaves all notes out (`textprep/steps.py:30-31`).
- **The order of `--chapters` matters.** `3,1` reads chapter 3 first, and the report and script say so (#119).
- **The CLI reads the interface's saved settings** as its defaults but never writes them. `--ignore-settings` uses the built-in defaults instead.
- **The CLI and the interface produce different files.** `convert` writes the M4B and the MP3s at once. The interface's job writes chapters only and builds the whole book when you download it (CHANGELOG 1.5.0, "Changed").
- **Exit code 7 has two meanings:** existing files, or chapters made with other settings. `--keep-settings` or `--overwrite` resolves the second.
- **`convert --with-script` runs the audio first,** then writes the script for the chapters the audio holds (`cli.py:881-902`). If the finished audiobook is already in place, only the script and report are written (`_script_for_the_audiobook`).
- **`listen` opens only a finished audiobook,** not one still growing (#1530, `cli.py:1188-1203`).
- **The `ask` edit kind exists, but no built-in step uses it.** The conformance test enforces this (`registry.py` docstring).
- **Plugins run without a sandbox** and could use the network (`README.md:116`). Network use is not blocked during a job; only the conformance suite checks for it (`docs/plugins.md:149`).
- **The version history jumps from 1.0.0 to 1.4.0.** The installers, German and plugin features once planned for v1.1 to v1.3 shipped in 1.4.0 and 1.5.0.
- **`PRODUCT.md` describes the state of 15 Nov 2026 and is partly out of date.** It still calls installers and plugins "planned (v1.3)". The Gemini proposal under `docs/design/proposals` is input, not a specification.
- **`requires-python >=3.12`, but pipx and pip need Python 3.12** (3.12.16 or newer), because the Kokoro packages accept only Python before 3.13. An install with uv can use 3.13 (`README.md:67`; CHANGELOG 1.5.0, "Changed").
- **The read-along file is still `version: 1`** after `joins` was added: added optional fields do not bump the version (`docs/readalong-format.md:74-76`).
- **Empty "… 2" and "… 3" folders exist in this local clone's `governance/`** (for example `kb 2`, `kb 3`, `ledger 2`). They hold no files and are not in git. They match the iCloud-sync duplicates the README warns about (`README.md:132`).

## Corrections made

- **`read_document` line:** 323 → 316. Line 323 is the end of its signature.
- **`check_readable`:** added its line (309) and the other pre-work checks: an output folder that is a file, and one job per runner (`JobBusyError`).
- **Chapter choosing and cutting:** these run inside `Phase.TEXT_STEPS`, not as a phase of their own (`Phase` enum). Added the line numbers of `find_chapters`, `selected` and `cut_utterances`.
- **Script job files:** named the job record (`job.json`) and the `format`/`version` values of `job.json`. Corrected its line range to 364-386.
- **`describe_download`:** it groups the files by licence (count, size, hosts); it does not list every file one by one. Added that `--yes` skips the question, that there is no prompt without a terminal (exit 2), and that "no" exits 1.
- **`main`:** added the `freeze_support` call (D-581). Clarified that `run` dispatches through the parser that `build_parser` builds from `COMMANDS`.
- **Audio job:** added the checks before any speech (unreadable PDF text, an existing audiobook, D-163, the voice pack) and the rule that five voice failures in a row stop the job (D-162). The job's own default writes no M4B (`JOB_OUTPUT`); the CLI default `--format both` does.
- **Web routes:** the list was incomplete. Added `/jobs/{job_id}`, `/language`, `/appearance`, `/documents/{id}/listen/chapters/{n}`, POST `/quit` and the `/api/v1` JSON API. Noted the routes live in `web/pages.py` and `web/api.py`.
- **App window:** added `sci2audio-app` (pywebview, `[window]` extra) to the summary and the install step.
- **Installation:** uv install is in the README, not in `docs/installing.md`. Added `--torch-backend cpu`.
- **Placeholder notice:** the notice text comes from `textprep/placeholders.py`. `core/document.py` only defines the placeholder kinds.
- **Language guess:** added the exact thresholds and where they live (`layout/language.py`, `LayoutSettings`), the D-496 case and the four `LanguageSource` values.
- **Plugins:** the 30 s and 60 s limits are now cited to `textprep/plugins.py` constants and `docs/plugins.md:99`. Added `--no-plugins` and the public `sci2audio.textprep.api`.
- **Captures:** added `captures.json`, the ADR-008 file location and D-854.
- **`Edit`:** has no category field; the category is the proposing step's. Noted this, while the glossary wording is kept.
- **`phase-template.md`:** 12 lines, not about 10. Added the sizes of the prototype's `index.html`, `app.css`, `data.js`, `i18n.js` and spec `.md`, and the fonts folder contents. Noted that the screenshots are of the prototype.
- **Report JSON extras:** the two line citations were reversed. `unreadable` is at line 211 and `recovered_pages` at line 137. Added the `recovered_pages` example value.
- **File names:** `settings.json` is a settings file, not an audiobook file. Added `job.json`, `document.json`, `position.json` and `captures.json`, all found in the source.
- **Regression examples:** corrected the line ranges (units 203-204, url-and-e-mail 40-45, table 271-281, German hyphens 16-22) and added the case ids.
- **Numbers table:**
  - `tests/unit` has 258 entries, of which 232 are test files.
  - Added the 15 cases in the line-end-hyphen TOML files.
  - Older ADRs are in `governance/kb`.
  - D-1 to D-915 live in `governance/kb/decision-log.md`.
  - Added the v1.4.0..v1.4.1 count (1).
  - The latest PR is taken from `git log`; `gh` was not run.
  - The 9-page paper timing is the CPU row (173.17 s / 1,550.7 s).
  - Added the real-time factors and the word counts for the speech-recognition round trip.
- **Release history:** 1.0.0 also carried the first German rules. Added the position, chapter order and per-document folder features to 1.4.0.
- **CLI reference:** added `--models-folder` on `voices` and `voices download`, `--chapters all`, the speed range, `--format` default `both`, `-q/--quiet` and `--help`. Exit code 1 includes "no" to the download.
- **Glossary digest:**
  - Audiobook state: completed the list of states.
  - Edition signal: added the "later more than a year after" rule.
  - Voice pack: added `installed_languages`.
  - Made-with: added "kept in the chapter record".
- **D-46:** `testing` sits beside `app`, and the stages are independent. **D-205:** the forbidden list is wider than FastAPI and pydantic. **D-581:** attributed the 1 GB / 60 s limits to #185 and CHANGELOG 1.4.0. **ADR-007:** added its file path.
- **Diagram 3:** the step order left out hidden runs, footnote marks, affiliation marks, slashes and footnote texts. It now follows `BUILT_IN_STEPS` exactly.
- **Diagram 4:** `CliError` carries its own code (2, 3, 5, 6 or 1). The `JobError` mapping covers 4, 5, 7, 8 and 130, a plain `JobError` gives 1, and argparse errors give 2.
- **Diagram 2:** the voice-download consent comes with the first audiobook, not at first start (CHANGELOG 1.4.0/1.5.0).
- **Python version:** pipx needs 3.12.16 or newer in the 3.12 series (`README.md:67`).
- **`governance/` duplicates:** the "… 2" and "… 3" folders are empty, not tracked by git, and exist only in this local clone.
- **`PRODUCT.md`:** it is "as of 15 Nov 2026" by its own header; the file was last modified on 20 Nov.
