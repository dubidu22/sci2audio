## One-paragraph summary

sci2audio (version `1.5.0`, `src/sci2audio/__init__.py`) is a free desktop app under GPL-3.0-or-later. It turns a scientific text into a **faithful audiobook** and works entirely offline. It reads PDF, EPUB, Markdown or plain text in English or German. It finds the reading order and structure, then prepares a *listening script*. Every change made for listening is a marked edit with a reason, collected in a report, and each kind of change can be switched off. A local Kokoro voice speaks the script: 28 English voices and the German voice Thorsten. The output is one MP3 per chapter, an M4B with chapter marks and cover, a read-along JSON file, and optionally SRT/WebVTT subtitles. A browser interface bound to 127.0.0.1 plays the book and highlights each sentence as it is read. You can make notes, quotes and marks there ("captures") and export them as Markdown or CSV. A command line (`sci2audio script | convert | voices | clean | listen | ui`) does the same jobs (`README.md:1-14`, `src/sci2audio/cli.py:1-8`).

## Why it exists (the problem it solves, in the user's terms)

- Students, PhD candidates and researchers want to listen to papers and books "on the commute, while walking, to rest their eyes". Raw text-to-speech wrecks this: it reads citations, footnote marks, page furniture and formulas aloud (`docs/design/PRODUCT.md:15`).
- Readers with dyslexia, low vision or ADHD, and other print-disabled readers, are named as a core group. For them, read-along and control over what is spoken are essential (`PRODUCT.md:16`).
- What makes sci2audio different is how it prepares the text, not the voice. It handles two-column layout, running heads, line-end hyphens, citations, URLs/DOIs, statistics, units, abbreviations and footnotes, and reads spoken notices for tables, figures and formulas. Neighbouring tools "either read the raw text or rewrite it with AI" (`PRODUCT.md:39`).
- Trust: nothing is summarised and nothing is rewritten silently (D-57). Nothing leaves the computer: no account, no upload, no telemetry (`README.md:18-19`).
- It is not built for fiction listeners who want multi-voice drama (`PRODUCT.md:20`).

## How it works, step by step

**Getting started**
1. **Install.** Use the `.dmg`, `setup.exe` or AppImage, which bundle Python and ffmpeg, or run `uv tool install sci2audio` (`docs/installing.md:5-9`, `README.md:57-65`). Entry points: `sci2audio = "sci2audio.cli:main"` and the GUI script `sci2audio-app = "sci2audio.web.window:main"` (`pyproject.toml:63-67`).
2. **Download the voices once, with consent.** `sci2audio voices download` calls `_download` (`cli.py:1109`), which calls `describe_download` (`cli.py:1080`). That lists every file with its size, host and licence, then asks `Download about … now? [y/N]` (`cli.py:1129`). Packs come per language (`PACKS = (ENGLISH, GERMAN)`, `voices/download.py:64`): about 355 MB for English and about 330 MB for German (`cli.py:486-488`).
3. **Start a job.** `main` (`cli.py:1352`) calls `run` (`cli.py:1321`), which looks the command up in `COMMANDS` (`cli.py:1246`). `_settings` (`cli.py:596`) loads the saved settings with `load_settings` and lays this run's options over them with `job_settings`. `--on`/`--off` adjust the saved switches rather than replace them.

**The pipeline, in `JobRunner.run_script` → `run_script_job`** (`app/runner.py:58`, `app/job.py:203`)
4. **Check before any work.** `check_readable` refuses any suffix not in `EXTRACTORS` (`.epub .markdown .md .pdf .txt`, `app/job.py:60-66`). Existing output is refused unless `overwrite` is given.
5. **Read the file (extraction).** `read_document` (`app/job.py:323`) picks `extract_pdf`, `extract_epub`, `extract_markdown` or `extract_text`. A PDF is read in a child process with limits (D-581, #185) and produces a `Content` object (`Phase.READING`).
6. **Find the layout.** `build_document(content, LayoutSettings(language=...))` (`layout/build.py:51`) builds a `Document`: blocks in reading order, sections, page labels and the language (`Phase.LAYOUT`).
7. **Run the text steps.** `prepare_script` (`app/script.py:77`) calls `run_steps` (`textprep/runner.py:137`) with the 19 `BUILT_IN_STEPS` plus any plugins (`textprep/registry.py`). Each step proposes `Edit`s, overlaps are settled (the earlier step wins), and `run.script()` gives `ScriptPiece`s (`Phase.TEXT_STEPS`).
8. **Choose chapters and cut.** `find_chapters` and `selected` pick the chosen chapters. `cut_utterances` cuts each chapter's pieces into utterances of at most `DEFAULT_MAX_CHARS = 400` characters (`textprep/utterances.py:96`).
9. **Write the script job's files.** `_write` (`app/job.py:250`) writes `FILE.script.txt`, `FILE.report.json`, `FILE.report.md` and a job record (`cli.py:1250-1251`, `Phase.WRITING`).

**The audio job, `JobRunner.run_audio` → `run_audio_job`** (`app/runner.py:85`, `app/audio.py:609`)
10. The same preparation runs in memory. Then `Phase.LOADING_VOICE` and `Phase.SPEAKING`: each utterance is spoken into the working folder's chunk cache. The cache key is built from the text, voice, speed and engine version, so a rerun resumes (D-155, D-156; `app/audio.py:9-10`).
11. **Write each chapter as soon as it is spoken** (#723). The chapter's MP3, its part of the read-along file and its subtitles are put in place and recorded in `chapters.json` before the next chapter starts (`app/audio.py:12-17`). `Phase.ENCODING` writes the M4B when one is asked for.
12. The CLI runs the job in a worker thread (`_audio_in_thread`, `cli.py:943`). A first Ctrl-C stops after the current sentence; a second Ctrl-C stops at once.
13. **Print the result.** `_print_audio` (`cli.py:1003`) prints "Spoke X of Y sentences, reused Z…" and the files written, then offers `sci2audio clean` to remove the speech cache.

**Listening**
14. `sci2audio listen FILE` (`run_listen_command`, `cli.py:1206`) or `sci2audio ui` (`cli.py:1240`) starts `sci2audio.web.run` on 127.0.0.1. Web routes: `/`, `/documents/{id}`, `/documents/{id}/listen`, `/captures`, `/voice`, `/settings`, `/privacy`, `/quit` (from `src/sci2audio/web/*.py`).
15. **In the interface:** Library → document page (Prepare: chapters, changes, language, voice) → making card with "Start listening" once chapter 1 is ready → Listen page (read-along, N/Q/M captures) → "Download the audiobook…", which builds the M4B or a single MP3 on request (#725). See CHANGELOG 1.5.0.

## Key concepts

- **Faithful / Edit (D-57).** A text step never changes text. It proposes an `Edit` of kind `remove`, `replace`, `pause`, `ask` or `move`, with a `reason` and a `step` id. "Faithful" does not mean verbatim: citations and URLs are removed, but every removal is listed and can be switched off. Lives in `core/edits.py:37-82`.
- **Text step.** One rule set that looks at the printed text and proposes edits. Each step has an `id`, `languages`, a `category`, a `stage` and an `api_version`. Lives in `textprep/steps.py:120`.
- **Category.** The 12 fixed switch groups, from `page-furniture` to `numbers-and-units`. All are on by default except `footnote-texts`. Lives in `textprep/steps.py:27-55`.
- **Stage.** `BLOCK` runs before `INLINE`, and `MOVE` runs last. A block edit claims its whole block (D-105). Lives in `textprep/steps.py:79-92`.
- **Listening script.** The text as it will be spoken, after the accepted edits (GLOSSARY).
- **Placeholder / notice.** Tables, formulas, figures and code blocks are not read. A short notice is read instead, such as "Table 2 is skipped." (`core/document.py:24-41`).
- **Utterance / chunk.** One voice call of at most 400 characters. A long sentence is cut at a clause, and each later piece is marked `"joins": true` (#480, `docs/readalong-format.md:57`).
- **Speech cache (`chunks`).** The spoken chunks kept for a quick resume. `sci2audio clean` deletes it. It is tagged `CACHEDIR.TAG` so backups skip it (`docs/installing.md:65`).
- **Voice pack (D-468).** One language's download. A text is read by a voice of its own language (`cli.py:1059-1061`).
- **Language guess (D-494–D-500).** When the file states no language, sci2audio counts common English and German words and needs a 3:1 lead with at least 20 such words. Otherwise it falls back to English (CHANGELOG 1.4.0; `LanguageSource` in `core/document.py:179`).
- **Second run (D-577).** The steps are run again over the script; a reading is stable when the second run reads the same. Many fixes target this.
- **Captures (ADR-008).** A mark, note or quote made at a printed sentence, anchored to block, start and end, never to an audio time (GLOSSARY).
- **Plugins.** Text steps from other packages, loaded through the `sci2audio.text_steps` entry point. `TEXT_STEP_API = 1`, and each plugin runs behind a 30 s load / 60 s `find` guard (`docs/plugins.md`).

## Module map (files in scope)

| Path | Lines | Role |
|---|---|---|
| `src/sci2audio/cli.py` | 1361 | The command line: 6 commands, exit codes, progress lines |
| `pyproject.toml` | 271 | Version source, dependencies, entry points, pytest markers, import-linter layers |
| `README.md` | 144 | User-facing overview, a before/after example, CLI, exit codes, privacy |
| `CHANGELOG.md` | 342 | Releases 1.0.0, 1.4.0, 1.4.1, 1.5.0 |
| `GLOSSARY.md` | 145 | 33 domain terms in Layout, Text preparation, Making the audiobook, Captures |
| `docs/installing.md` | 90 | Per-OS install, file locations, checksum and attestation checks |
| `docs/baseline.md` | 240 | Performance budget and measured speeds |
| `docs/plugins.md` | 292 | Text-step plugin contract and conformance; voice-engine check |
| `docs/subtitles.md` | 47 | SRT/WebVTT rules |
| `docs/readalong-format.md` | 76 | `readalong.json` version 1 spec |
| `docs/unreadable-pdf-text.md` | 216 | PDFs with glyph-number fonts: detection and letter recognition |
| `docs/learning/v1.0.md` | 39 | "What I learned" draft for phase v1.0 (sections marked *(Colin)* are for you to write) |
| `docs/learning/phase-template.md` | ~10 | Empty template for later phases |
| `docs/design/` | — | `PRODUCT.md` (11,659 B), `DESIGN.md` (18,238 B), `design.json` (26,660 B), `IMPLEMENTATION-PROMPT.md` (9,849 B), `prototype-app-brief.md` (3,608 B), `critique-academic-player-prototype-2026-11-15.md` (2,475 B); `prototype/` with `index.html`, `app.js` (73,146 B), `app.css`, `data.js`, `i18n.js` and fonts; `proposals/2026-11-gemini-player-v2/` (spec .md and a 125,834 B HTML prototype) |

**Screenshots** in `docs/design/prototype/screens/` (bytes):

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

## Data shapes

- **`JobSettings`** (`app/settings.py:45-70`): `language` (`""` = from the file or guessed), `switched_off: frozenset[Category]`, `chapters: tuple[int,...] | EveryChapter | None`, `voice` (`""` = default `af_heart`), `speed` (0.5–2.0), `letter_pace` (`normal` 1.0, `slower` 0.7, `slowest` 0.5), `subtitles: bool`, `plugins: bool`, `output_folder`.
- **`Document`** (`core/document.py:213`): `content`, `language`, `blocks`, `sections`, `page_labels`, `language_source`, `language_guess`. Its checks enforce "nothing may be lost": every extracted item sits in exactly one block (`:236-239`).
- **`Block`**: `kind` (`paragraph`, `heading`, `footnote`, `caption`, `list_item`, `furniture`, `table`, `formula`, `figure`, `code`), `text`, `parts`, `describes`, `role`, `label`.
- **`Span`**: `block`, `start`, `end`.
- **`Section`**: `title`, `level`, `start`, `end`, `children`, `publisher`.
- **`Edit`** (`core/edits.py:48`): `span`, `kind`, `reason`, `step`, `replacement`, `to`. **`ScriptPiece`**: `text`, `span`, `pause`.
- **Read-along JSON** (`docs/readalong-format.md:20-36`): `format: "sci2audio-readalong"`, `version: 1`, `sample_rate: 24000`, `duration`, `m4b`, `chapters[] {title, mp3, start, end, first_chunk}`, `chunks[] {chapter, start, end, block, start_char, end_char, joins?}`. Times are in seconds with 3 decimals.
- **Script job record** (`app/job.py:364-384`): `format`, `version`, `sci2audio`, `source {name, format, sha256}`, `settings`, `chapters [{index, title, selected, utterances}]`, `files {script, report_json, report_markdown}`.
- **Report JSON extras:** `"unreadable": {"pages": [1,2,3], "ranges": "1–3", "stops": true}` and `"recovered_pages": {...}` (`docs/unreadable-pdf-text.md:137, 211`); `"publisher": true` on a chapter (CHANGELOG 1.4.0).
- **File names:** `<book> - 01 <chapter>.mp3/.srt/.vtt`, `<book>.m4b/.srt/.vtt`, `<Book>.readalong.json`, plus `chapters.json`, `project.json`, `audio.json`, `settings.json` and `markers.json` (from 1.4).

## Concrete examples

1. **README specimen** (`README.md:27-31`). Input: "Participants slept 7.5 h on average (Smith et al., 2020), and reaction times fell by 12 ms per hour of sleep (t(34) = 2.81, p < .01; 95% CI [4.1, 19.9]). Naps, e.g. after lunch, were not counted [3]. The data are available at https://example.org/sleep-data." Output: "Participants slept 7.5 hours on average, and reaction times fell by 12 milliseconds per hour of sleep (t of 34 equals 2.81, p less than .01; 95% confidence interval 4.1 to 19.9). Naps, for example after lunch, were not counted. The data are available." The report has 13 changes, for example `“(Smith et al., 2020)” → left out. Reason: citation "(Smith et al., 2020)" is not read (TP-03).`
2. **Units** (`tests/regression/english.toml:204-205`): "Doses of 3.5 mg/kg were given at 37 °C." → "Doses of 3.5 milligrams per kilogram were given at 37 degrees Celsius."
3. **Links** (`english.toml`, case `url-and-e-mail`): "Data are available at https://doi.org/10.1007/s10578-016-0626-7 and www.example.org/data. Contact: j.doe@uni-example.edu." → "Data are available."
4. **Table notice** (`english.toml:270-281`): a caption "Table 2: Mean scores by group.", a table and "Group A scored higher." → `["Table 2: Mean scores by group.", "Table 2 is skipped.", "Group A scored higher."]`.
5. **German abbreviations** (`tests/regression/german.toml:266-267`): "Das gilt z. B. für Kinder, d. h. bis 14 Jahre, bzw. für ca. die Hälfte; vgl. dazu ggf. die Regel, die i. d. R. gilt." → "Das gilt zum Beispiel für Kinder, das heißt bis 14 Jahre, beziehungsweise für zirka die Hälfte; vergleiche dazu gegebenenfalls die Regel, die in der Regel gilt."
6. **German hyphens** (`german.toml`, `de-hyphen-split-words-join`): "Die Bun-\ndesregierung hat die Unter-\nsuchung im Früh-\njahr veröffentlicht." → "Die Bundesregierung hat die Untersuchung im Frühjahr veröffentlicht."
7. **Glyph-number PDF** (`docs/unreadable-pdf-text.md:6-8`): "Das Buch" extracts as `'DV %XFK`. Voicing it would produce "13 minutes of nonsense" for a three-page excerpt, so the audio job stops with exit code 5.

## Numbers

| What | Value | How measured |
|---|---|---|
| Python files in `src/sci2audio` | 150, 61,944 lines | `find … -name '*.py' \| wc -l`; `cat \| wc -l` |
| Files and lines per package | core 7 / 1,283; extraction 14 / 7,116; layout 21 / 7,337; textprep 27 / 17,842; voices 11 / 2,227; output 10 / 2,000; app 26 / 8,219; web 25 / 12,399; testing 7 / 2,157; plus `cli.py` 1,361 | same, per folder |
| Built-in text steps | 19 | `BUILT_IN_STEPS` in `textprep/registry.py` |
| Text-step categories | 12 | `Category` enum, `textprep/steps.py:34-45` |
| Voices | 29: 28 English (11 af, 9 am, 4 bf, 4 bm) + 1 German | `_VOICE_NAMES` and `GERMAN_VOICES`, `voices/kokoro_engine.py:103-146` |
| CLI | 6 commands, 10 exit codes (0–8 and 130) | `COMMANDS`, `Exit` in `cli.py` |
| Test files | 277 | `find tests -name 'test_*.py'` |
| Test functions | ~5,428 | `grep -E "^(async )?def test_"` (counts definitions, not parametrized cases) |
| Test files by folder | 258 entries in `tests/unit`, 40 in `tests/browser`, 7 in `tests/integration` | `ls \| wc -l` |
| Regression cases | 403 English, 324 German | `grep -c '^\[\['` on `tests/regression/*.toml` |
| Corpus | 8 PDFs, 1 EPUB (*The Time Machine*), 2 Markdown, 2 text files | `ls tests/corpus/*` |
| Pytest markers | 6 (`slow`, `benchmark`, `browser`, `quarantined`, `every_pdf_read`, `deep`) | `pyproject.toml:166-173` |
| Glossary terms | 33 | `grep -c '^\*\*' GLOSSARY.md` |
| ADRs in `docs/adr` | 1 | `ls docs/adr` |
| Ruling files in `docs/decisions/` | 82 | `ls docs/decisions` |
| Archived decisions | D-1 to D-915 | `docs/decisions.md:2` |
| Commits | 594 in total; 212 since `v1.5.0`; 179 from v1.4.1 to v1.5.0; 132 from v1.0.0 to v1.4.0 | `git rev-list --count` |
| Latest merged PR | #1627 | `gh pr list --state merged --limit 1` |
| Interface strings | 843 lines in `web/strings/en.toml` | `grep -c ""` |
| Installer sizes (1.5.0) | dmg ~380 MB, exe ~280 MB, AppImage ~430 MB | `CHANGELOG.md:15-17` |
| Speed on the M4, voice only | CPU 135.2 chars/s (8.6× real time), MPS 100.8 chars/s | `docs/baseline.md:34-35` |
| Speed on the M4, 9-page paper | 173 s for 1,550 s of audio | `docs/baseline.md:47` |
| Speech-recognition round trip | word error rate 0.012 (English and German) | `docs/baseline.md:69, 71` |

## Release history

| Version | Date | What it brought |
|---|---|---|
| 1.0.0 | 2026-11-14 | First release, English only: extraction, layout, text rules, Kokoro English voice, M4B/MP3, CLI, web interface, read-along player |
| 1.4.0 | 2026-11-19 | First release for testers: installers, app window, German voice Thorsten, language guess, footnotes read at their mark, subtitles, page progress, letter pace, player speed, `listen` command |
| 1.4.1 | 2026-11-21 | Mac fix: the app opens again from Finder or the Dock (#716) |
| 1.5.0 | 2026-11-26 | Listen while the book is made, download the whole book later, add chapters later, captures and the Captures page, opt-in update check, text-step plugins, glyph-shape letter recognition |

**Unreleased:** the section is empty, although 212 commits came after v1.5.0. There are no 1.1–1.3 tags; the roadmap names for those versions were folded into 1.4.0.

## CLI reference

- **`script FILE`** takes the shared job options: `-o/--output`, `--chapters LIST`, `--on/--off CATEGORY`, `--language TAG`, `--overwrite`, `--work-folder`, `--ignore-settings`, `--no-plugins`, `-q`.
- **`convert FILE`** takes the same, plus `--voice ID`, `--speed X`, `--letter-pace normal|slower|slowest`, `--format both|m4b|mp3`, `--subtitles/--no-subtitles`, `--with-script`, `--keep-settings`, `--models-folder`.
- **`voices`** lists the voices; **`voices download`** takes `-y/--yes` and `--language en|de` (can be repeated).
- **`clean FILE`** takes `--work-folder`.
- **`listen FILE`** takes `-o`, `--work-folder`, `--ignore-settings`, `--no-browser`.
- **`ui`** takes `--no-browser`. The global option `--version` also exists.

**Exit codes:**

| Code | Meaning |
|---|---|
| 0 | done |
| 1 | failed for another reason |
| 2 | a bad option or value |
| 3 | the file does not exist or is not a file |
| 4 | a file type sci2audio can't read |
| 5 | damaged, protected, or its text can't be read |
| 6 | the voice files are not installed |
| 7 | output files exist, or the settings changed |
| 8 | another job is working on this file |
| 130 | stopped with Ctrl-C |

## Glossary digest (25 terms)

1. **Listening script**: the text as spoken, after the accepted edits.
2. **Text step**: one rule set that proposes edits and never changes the text itself.
3. **Edit**: a proposed change to one span (remove, replace, pause, ask) with its reason and category.
4. **Reading**: what the built-in steps say for a span: the span, the words spoken and the category.
5. **Unread span**: printed text a step removes, so a second run no longer sees it.
6. **Second run**: the steps run again over the script; a reading is stable when it reads the same.
7. **Edition signal**: a pair of years such as "(1988/2019)" that makes a bare page pair a page reference (D-812).
8. **Stress text**: a made-up text written to exercise hard reading shapes; not a corpus sample and not checked against a golden file.
9. **Running text**: the rows the paragraph builder joins into paragraphs; neither furniture nor figure text.
10. **Figure text**: a figure's labels, ticks and caption rows, read with the figure (`layout.figure_text`, #1548).
11. **Gutter figure**: a figure in a wide gutter, read as a column of its own between two text columns.
12. **Column-top figure**: a figure that opens its column; the rows on it become blocks of their own.
13. **Tick row**: a row of two or more pieces a gutter apart: a plot's ticks, never a line of a sentence.
14. **Saved settings**: the choices kept in `settings.json`, except chapters and the plugin switch.
15. **Job settings**: the saved settings with the job's own choices laid over them (`job_settings`, #1556).
16. **Record form**: how each record writes the settings: saved, report/job, or board form.
17. **Working folder**: the job's own folder, holding the chunk cache and the records.
18. **Chapter record**: `chapters.json`, the chapters made and the files put in place.
19. **Made-with**: the settings, voice, output and book details the chapters were made with.
20. **Voice pack**: one language's voice download (D-468).
21. **Taken as it is**: an earlier chapter not spoken again because its number, files and fingerprint match.
22. **Audiobook state**: none, growing, finished and whole, files gone, nothing plays, or record unreadable.
23. **Vouched file**: a file a record names with size and SHA-256, found at that size and hash.
24. **Capture / Anchor**: a mark, note or quote held by a printed sentence's block, start, end and text, never by an audio position.
25. **Sentence / Sentence map / Placement**: the chunks shown as one sentence, the map from each chunk to its sentence and anchor, and where a capture shows (found, not read, not found, no audiobook).

## Design decisions and their reasons

- **D-57, faithful edits.** Steps propose and never rewrite. This keeps the report, read-along and category switches working.
- **D-46, layers.** cli → web → app → stages → core, enforced by import-linter (`pyproject.toml:231-240`). D-205: only `web` may import FastAPI, pydantic and the like.
- **D-212/D-213/D-214/D-220 (CLI).** Fixed exit codes and never a traceback. The settings file is read but never written. Chapters count from 1. Progress goes to stderr, results to stdout (`cli.py:10-14`).
- **D-219.** Ctrl-C asks the job to stop after the current sentence.
- **D-221 / VA-03.** The voice download needs explicit consent and is pinned by SHA-256.
- **D-468/D-469.** Voice packs per language; a text in another language falls back to that language's default voice.
- **D-494–D-500.** Language guess by counting common words.
- **D-558, #213.** A footnote is read right after the sentence holding its mark.
- **D-577.** Readings must be stable on a second run.
- **D-581, #185.** A PDF is read in a child process with a 1 GB memory limit and 60 s per step.
- **D-606.** Subtitles are off by default; a cue has at most 2 lines of 42 characters.
- **D-762/D-772.** A PDF is stopped when unreadable pages hold more than half its characters; this check runs for PDFs only.
- **D-797.** Installers and the app window use pywebview.
- **D-48.** The voice runs on PyTorch; Linux uses the CPU build, 1.3 GB instead of 5.6 GB (`pyproject.toml:106-111`).
- **D-670.** The bundled fonts Atkinson Hyperlegible and Literata are under OFL-1.1, hence `license = "GPL-3.0-or-later AND OFL-1.1"`.
- **D-777.** CPython's HTML parser is copied in, so broken markup reads the same on every Python version.
- **ADR-007.** The pivot to a local app on 9 Nov 2026 (D-41).
- **ADR-008.** Captures (D-850).
- **ADR 0001.** The integration branch.
- **#723/#725/#726.** Chapter-by-chapter writing, the whole-book file built on request, and chapters added later.

## Diagram ideas

1. **Pipeline.** Input formats [PDF | EPUB | Markdown | TXT] → `extraction` (`Content`) → `layout.build_document` (`Document`: blocks and sections) → `textprep.run_steps` (19 steps plus plugins → `Edit`s → `ScriptPiece`s) → `app` (chapters → `cut_utterances` → utterances) → two branches:
   - script job: `script.txt`, `report.json`, `report.md`
   - audio job: `voices` (Kokoro) → chunk cache → `output` (MP3 per chapter, M4B, `readalong.json`, SRT/VTT)

   Draw `core` underneath as the shared floor; every stage has an arrow down to it only.
2. **User journey.** Install → first start → consent dialog for the voice download → Library → open a file → Prepare (chapters, changes printed → read as → why, language, voice) → Make (making card with a bar per chapter) → "Start listening" after chapter 1 → Listen (highlight, N/Q/M captures) → Download the M4B or one MP3 → Captures page → export to Markdown or CSV. Add a side lane for the CLI: `voices download` → `script` → `convert` → `listen`.
3. **The edit model, on the README specimen.** Printed sentence → steps in order (block: furniture, references, notices; inline: links, citations, statistics, numbers, units, abbreviations, characters, hyphens; move: footnote place) → each `Edit` (remove "(Smith et al., 2020)"; replace "ms" with "milliseconds") → the report line → the spoken sentence. Show the category switches as toggles on the arrows.
4. **CLI exit codes.** One tree from `run()`: `CliError` and `JobError` subclasses mapped to codes 2–8, `KeyboardInterrupt` to 130, any other exception to 1 (`cli.py:1303-1343`).

## Surprising or easy-to-misunderstand things

- **"Faithful" does not mean verbatim.** Citations, URLs and the reference list are removed by default. Faithful means every removal is marked, explained and can be switched off. Numbers such as "7.5" stay as printed because the voice reads them well (`README.md:41`).
- **`footnote-texts` works the other way round.** It is the only category off by default, and switching it *on* leaves all notes out (`textprep/steps.py:30-31`).
- **`--chapters` order matters.** `3,1` reads chapter 3 first, and the report says so (#119).
- **The CLI reads the interface's saved settings** as its defaults but never writes them. `--ignore-settings` bypasses them.
- **The CLI and the interface produce different files.** `convert` writes the M4B at once. The interface's job writes chapters only and builds the whole book when you download it (CHANGELOG 1.5.0 "Changed").
- **Exit code 7 has two meanings:** existing files, or chapters made with other settings. `--keep-settings` or `--overwrite` resolves the second.
- **`convert --with-script` runs the audio first,** then writes the script for the chapters the audio holds (`cli.py:881-902`).
- **`listen` opens only a finished audiobook,** not one still growing (#1530, `cli.py:1188-1203`).
- **The `ask` edit kind exists, but no built-in step uses it** (`registry.py` docstring).
- **Plugins run without a sandbox** and could use the network (`README.md:116`). Only the conformance suite checks for network use.
- **The version history jumps from 1.0.0 to 1.4.0.** The installers, German and plugin features once planned for v1.1–v1.3 shipped in 1.4.0 and 1.5.0.
- **`PRODUCT.md` is dated 15 Nov 2026 and partly out of date.** It still calls installers and plugins "planned (v1.3)". The Gemini proposal under `docs/design/proposals` is input, not a specification.
- **`requires-python >=3.12`, but pipx/pip need Python before 3.13** because of the Kokoro packages. uv can use 3.13 (CHANGELOG 1.5.0 "Changed").
- **The read-along file is still `version: 1`** after `joins` was added; added fields do not bump the version.
- **Stray "… 2" and "… 3" copies exist in `governance/`** (for example `kb 2`, `kb 3`, `ledger 2`). They match the iCloud-sync duplicates the README warns about (`README.md:132`).
