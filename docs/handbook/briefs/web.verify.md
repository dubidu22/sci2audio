## One-paragraph summary

`src/sci2audio/web/` is the program's face. It is a small FastAPI server that only listens on 127.0.0.1, the computer's own address. It renders HTML pages with Jinja2 and runs one job at a time, each in its own background thread. It sends progress to the browser as server-sent events (SSE), a one-way stream of messages from the server to the page. Two plain JavaScript files drive the pages: `app.js` runs on every page and `player.js` runs the read-along player on Listen only. The pages are Library, Prepare (check, voice, make; it also shows a running audiobook job), the job page, Listen, Captures, Voices, Settings, Privacy and Quit. They show your document, the edits sci2audio proposes and the finished audiobook, and Listen highlights the sentence being spoken on the original text.

The same server can be shown in three ways:
- from a terminal (`sci2audio ui`)
- in the app's own window (`sci2audio-app`, through pywebview, on macOS and Windows only)
- in the default browser, with a Quit item and an idle stop, when there is no window engine (Linux, pywebview missing, or WebView2 failing). This is handled in `window.py` and `launch.py`.

## Why it exists (the problem it solves, in the user's terms)

A researcher does not want to make an audiobook of a 30-page PDF from a command line. The web layer lets someone drop a file in and see which sentences will be read, skipped or reworded, and why. They can then pick a voice, hear a preview, start the audiobook and listen while the original text scrolls along. On the way they can capture notes, quotes and marks, and save them as Markdown (for Obsidian), RIS (for Zotero) or CSV.

The hard rules shape it. Everything stays offline and private, so:
- the server binds 127.0.0.1 only and needs a secret start-up token
- the voice download, the one network use, needs explicit consent to an exact download plan
- the optional update check is off by default.

Every word the interface shows is in English and German (`strings/en.toml`, `strings/de.toml`).

## How it works, step by step

1. **Launch.** There are three entry points:
   - `sci2audio ui` imports `sci2audio.web.run` (`cli.py:1241`) and calls it. `run()` is defined at `web/launch.py:260`.
   - `sci2audio listen` builds an `OutsideJob` and passes it to `run(outside=(job,))` (`cli.py:1232-1234`).
   - `sci2audio-app` runs `sci2audio.web.window:main` (`pyproject.toml:67`, `[project.gui-scripts]`; `web/window.py:468`).
2. **Bind the socket.** `bind()` opens the socket itself with `sock.bind((HOST, 0))` (`launch.py:33-43`, the bind on line 37), where `HOST = "127.0.0.1"` (`config.py:18`). Port 0 means the operating system picks a free port. The launcher's docstring says "There is no option for another address" (`launch.py:5`).
3. **Configure.** `server_config()` builds a frozen `ServerConfig` with a fresh 256-bit token from `secrets.token_urlsafe(32)` (`config.py:21`, `30-32`, `138-156`). `__post_init__` refuses a token shorter than 32 characters (`config.py:107`). It also refuses an unknown `launched_as` value and a port outside 1 to 65535.
4. **Build the app.** `create_app()` (`server.py:62-137`) does these things:
   - It switches off FastAPI's built-in OpenTelemetry (`TELEMETRY_OFF`, `server.py:36-42`, D-195).
   - It disables `/docs` and `/redoc`, because they load scripts from a CDN (`server.py:78`, D-196). `/openapi.json` stays, behind the token.
   - It makes one `ServerState`, starts the update check's daily poll (which does nothing unless it is turned on), and mounts `api.router`, `pages.router` and `/static` (`server.py:83-98`).
   - It installs error handlers that answer JSON for `ApiError`, HTTP errors, validation errors (422 `invalid`) and a full disk (507 `disk-full`) (`server.py:100-131`).
   - It installs three middlewares (layers that see every request). From the outside in: `LocalOnly` (security), `BodyLimit` (sizes), `Seen` (idle tracking) (`server.py:133-136`).
5. **Run uvicorn.** `uvicorn_config()` sets these options (`launch.py:57-72`):
   - The access log is off, because "it would print the start link's token and file names".
   - Websockets are off (`ws="none"`), as are lifespan events and the server header.
   - The log level is warning.

   `_Server.startup` calls `started()` once the server is listening (`launch.py:86-89`).
6. **Hand the token to the browser.** `started()` prints the start link (`launch.py:189-199`). It then writes a **start page**, `start-<16 hex>.html`, with mode 0600 in a 0700 folder in the person's runtime folder. The page redirects to `/start?token=…` with a meta refresh (`startpage.py:61-86`). The browser is opened at this `file:` page, so the token never appears on a command line that `ps` could show (#117). Start pages older than 10 minutes (`STALE_AFTER`) are cleared at the next start.
7. **Trade the token for a cookie.** `LocalOnly._start` checks the token and sets the cookie `sci2audio-<port>=<token>; HttpOnly; SameSite=Strict; Path=/` (`security.py:198-211`). It then does one of two things:
   - On a normal request it redirects with 303 to `/`.
   - When the request comes from the `file:` start page (`Sec-Fetch-Site: cross-site`), it answers 200 with a small step page that goes on to `/` itself.

   Once the token is traded, the start page file is deleted (`on_start=state.start_page.remove`, `server.py:136`).
8. **Library.** `pages.index` (`pages.py:604-645`) renders `index.html`. It offers opening a file or pasting text, and shows the table of documents, newest opened first, with a search.
9. **Open and analyse.** `openAndAnalyse(store)` (`app.js:262-275`):
   - It calls `store()`, which POSTs the file to `/api/v1/documents` (or pasted text to `/api/v1/documents/text`). `DocumentStore.store` (or `store_text`) streams it to a `.part` file in `<work_root>/.incoming/`. It then renames it to `<work_root>/<sha256[:16]>/source/<name>` (`documents.py:1-20`, `228-235`).
   - It POSTs `{kind:"script", document, settings:{}}` to `/api/v1/jobs`. If the board is busy, it ignores the error.
   - It goes to `/documents/{id}`.
10. **Run the job.** `start_job` (`api.py:1333-1368`) builds `script_work` (`tasks.py:132`) or, for audio, `state.audio_work`, which wraps `tasks.audio_work` (`tasks.py:160`). It calls `JobBoard.start` (`jobs.py:211-239`), which starts a thread or raises `BoardBusyError` if any job is running. The API turns that into 409 `busy`. Only audio jobs started here are cancellable.
11. **Report progress.**
    - The job thread calls `JobRecord.report(progress)`, which stores the progress and bumps `version` (`jobs.py:130-134`).
    - `job_events` (`api.py:1425-1464`) sends a `snapshot` (the whole job), then `progress` events (the progress dict only), then one `end` (the final job). It checks the version every 0.1 s (`POLL`, `api.py:117`) and sends `: keep-alive` after 15 s of silence (`KEEP_ALIVE`, `api.py:116`). When the server stops, the stream ends without `end`.
    - In the page, `follow()` (`app.js:214-258`) keeps one `EventSource` per job URL, shared by every part of the page that follows that job.
12. **Prepare page.** `pages.document` and `_prepare` (`pages.py:1175-1319`) render `document.html` with:
    - step 1 "Check what will be read" (categories and edits from the report)
    - step 2 "Choose a voice" (with a preview played inline)
    - step 3 "Make the audiobook"
    - the inline making card (`making_card`, `pages.py:1047`; `_making.html`)
    - the Remove section (`_remove.html`).
13. **Make the audiobook.** The audio job writes into the project's own folder, `<output folder>/<project name>/`, which `project.audiobook_folder` makes and records (`project.py:268`, D-749). The job records three things:
    - While it runs, as soon as a new chapter becomes playable, `_note_made` notes what it is made with. The Listen page needs this to play a growing book.
    - When it finishes, `note_folder` writes where the audiobook is (`audiobook.json`).
    - Also when it finishes, `record_files` writes every file with its SHA-256 (`project.json`).

    This all happens in `tasks.py:160-273`.
14. **Listen.**
    - `pages.listen` (`pages.py:1491-1600`) builds a `PlayerView` (`player.py:904`) and embeds it as JSON in a data block.
    - `player.js` plays chapter files from `/api/v1/documents/{id}/audiobook/{name}`. It finds the current chunk with a binary search (`chunkAt`, `player.js:90-102`) and highlights its `<span class="s">` (`highlight`, `player.js:152-172`).
    - While playing it saves the position at most every 5 s (`SAVE_EVERY`, `player.js:264`).
15. **Capture and export.**
    - Captures are POSTed to `/api/v1/documents/{id}/captures` (`api.py:754-763`).
    - The Captures page saves them into a typed folder through `/api/v1/captures/export`, through the window's native dialog with `/api/v1/captures/save-as` (`api.py:914`, `1025`), or as a browser download through `/api/v1/captures/file`.
16. **Stop.** The server stops in one of these ways:
    - Ctrl-C, or SIGTERM/SIGHUP, in `serve`.
    - Closing the app window (`AppWindow.closing`, `window.py:327`, then `Background.stop`).
    - In browser mode, the rail's Quit item (`POST /quit`) or the idle stop (`Watch`, `launch.py:92-129`).

    Each way ends in `_wind_down` (`launch.py:132-141`). It sets `stopping` so event streams end, removes the start page and cancels the running job (waiting up to 5 s). If no job is still running, it frees the kept voice engine.

## Key concepts

- **Start-up token and cookie.** A secret made fresh on every run and valid until the server stops (it is not single-use). The browser trades it once at `/start` for an HttpOnly, SameSite=Strict cookie named after the port. Programs send `Authorization: Bearer <token>`. Every path except `/start` needs it, static files and `/openapi.json` included (`config.py:30-32`, `security.py:186-196`). The language cookie `sci2audio-language` is separate and deliberately not named after the port, so the choice survives the next run (`i18n.py:26-29`).
- **LocalOnly middleware.** One pure ASGI middleware, the outermost layer. It covers every route, static files and error pages. It refuses websockets outright (close code 1008). For each HTTP request it checks, in this order:
  - `Host`: 421
  - `Origin`, when present: 403
  - `Sec-Fetch-Site`, which must be `same-origin` or `none` (or `cross-site` on `/start` only): 403
  - `/start` with anything but GET or HEAD: 405
  - the token: 401, as JSON for `/api/` and `/openapi.json`, else as an HTML page in the browser's language
  - a cookie-authenticated request that is not GET or HEAD without `Origin`: 403.

  It adds nine security headers to every answer (`security.py:85-96`, `134-211`).
- **JobBoard / JobRecord.** One job at a time across five kinds: `script`, `audio`, `voices`, `preview`, `book`. Ids look like `<doc>-<kind>-<n>`, or `voices-<n>` and `preview-<n>` when no document is involved. `<n>` is one counter shared by all kinds. The board is kept in memory for one run only; results live on disk (`jobs.py`).
- **Work functions.** Closures that do a job's real work in its thread and report progress (`script_work`, `audio_work`, `book_work`, `voices_work`, `preview_work` in `tasks.py`). `classify` (`tasks.py:469-495`) maps exceptions to error kinds: `cancelled`, `disk-full`, `settings-changed`, `busy`, `missing-chapters`, `output-exists`, `unsupported-file`, `unreadable-text`, `network`, `download-failed`, `voice-failed` and `job-failed`. An unexpected exception becomes `internal`.
- **KeptVoice.** The Kokoro engine is made the first time a preview or audio job needs it. It is kept until the server stops, and dropped after an audio job fails (D-250; `tasks.py:93-129`).
- **Document id.** The first 16 hex digits of the file's SHA-256. The same bytes always find the same working folder, even under another name (`documents.py:1-11`). A document opened by `sci2audio listen` is addressed as `cli-<id>` (`OutsideJob.id`, `config.py:69-77`).
- **Audiobook (per request).** One object per document per request. It answers "what plays" with one of six `AudiobookState` values: `none`, `growing`, `whole`, `files-gone`, `nothing-plays`, `unreadable` (`audiobook.py:95-109`).
- **Read-along.** The output stage's read-along JSON file maps each chunk of speech to a block and a character span (`docs/readalong-format.md`). `player.py` turns it into a `PlayerView`. Its element ids are `s{n}` for a sentence (n is the chunk number of its first chunk) and `b{n}` for a notice box (n is the block number) (`player.py:1531`, `1570`).
- **Strings.** Each request gets its own `Strings` object, so there is no page-wide "current language". The language comes from the `sci2audio-language` cookie, else `Accept-Language`, else English. German mirrors the English keys exactly, and nothing falls back to English at run time (`i18n.py:1-7`, `284-300`).
- **Captures.** Marks, notes and quotes anchored to the sentence as printed (ADR-008, `governance/kb/01-audit-and-roadmap/adr-008-study-layer.md`). A removed capture can be put back for 10 minutes, and at most 20 are kept per document for Undo (`captures.py:47-48`). The Captures page's Restore writes back a removed capture through a sealed record (#704).
- **Project record.** `project.json` lists every audiobook file with its size and SHA-256. Removing a project deletes only listed files that still match (`project.py`, `removal.py`).

## Module map

Python files (25 files, 12,399 lines, measured with `wc -l`):

| Path (src/sci2audio/web/) | Lines | Role |
|---|---|---|
| `__init__.py` | 22 | Exports `create_app`, `run`, `bind`, `serve`, `ServerConfig`, `OutsideJob`, `new_token`, `server_config` |
| `server.py` | 151 | App factory, error handlers, middleware order, `Seen` |
| `security.py` | 247 | `LocalOnly`: host, origin and token checks, CSP and headers |
| `limits.py` | 64 | `BodyLimit`: 411 and 413 before the body is read |
| `config.py` | 156 | `ServerConfig`, `HOST`, limits, `OutsideJob` |
| `launch.py` | 274 | `bind`, uvicorn setup, `Watch` (Quit or idle), `Background` thread, signal handling |
| `window.py` | 510 | pywebview window, close question, save dialog, self-test, SmartScreen off, falling back to the browser |
| `startpage.py` | 93 | The 0600 start-page file that hides the token |
| `state.py` | 290 | `ServerState` (everything one run holds), `ApiError`, `Listening`, `SaveDialog` |
| `api.py` | 1579 | The JSON API under `/api/v1` (36 routes) |
| `models.py` | 505 | Pydantic request and response models (`Strict` = no extra fields allowed) |
| `pages.py` | 2178 | The HTML pages (13 routes) |
| `jobs.py` | 284 | `JobBoard`, `JobRecord`, `JobKind`, `JobState` |
| `tasks.py` | 495 | Work for script, audio, book, voices and preview jobs; `classify`; `KeptVoice` |
| `documents.py` | 553 | `DocumentStore`: upload copy, removal, `.part` files |
| `player.py` | 1763 | Read-along view, positions, `audiobook.json`, file checks |
| `audiobook.py` | 1043 | `Audiobook` per request, `AudiobookState`, `FileMemory` |
| `captures.py` | 396 | `CaptureBook`: locked read-modify-write, Undo |
| `exports.py` | 107 | Collects captures for the Markdown, RIS and CSV files |
| `figures.py` | 428 | PDF crops and EPUB pictures for the player |
| `library.py` | 212 | `opened.json`, `about.json`, search |
| `markers.py` | 49 | Counts captures for the shelf and the removal box |
| `project.py` | 364 | `project.json`, project audiobook folders |
| `removal.py` | 321 | Which audiobook files a removal deletes or keeps, and why |
| `i18n.py` | 315 | String tables, the language cookie, language choice, `data_block` |

Templates (19 files, 1,519 lines):

- `base.html` (114): the rail (Library, Captures, Open, Voices; then Settings, Privacy, Quit in browser mode only, Shortcuts), the "Reading and recent" shelf, the shortcuts dialog
- `index.html` (134): Library
- `document.html` (283): Prepare
- `_making.html` (116): the job card on Prepare
- `listen.html` (207) and `_listen_chapter.html` (50): Listen
- `captures.html` (117): Captures
- `voice.html` (74): Voices
- `settings.html` (103), `privacy.html` (72), `job.html` (56), `quit.html` (20), `missing.html` (15)
- Partials: `_download.html` (28), `_remove.html` (38), `_paper.html` (16), `_speed.html` (15), `_icons.html` (51), `_keys.html` (10)

Static files:

| File | Lines / size | Role |
|---|---|---|
| `static/app.js` | 1,971 lines, 79,717 B | Every page: strings, SSE, upload, Prepare, job card, Captures, Settings, shortcuts |
| `static/player.js` | 1,761 lines, 73,152 B | Listen only: highlight, dock, captures, Focus view, growing book |
| `static/app.css` | 936 lines, 71,102 B | All styles; dark mode, forced colours, reduced motion |
| `static/fonts/` | 12 `.woff2` files, 332 KB, plus `OFL-atkinson.txt` and `OFL-literata.txt` | Atkinson Hyperlegible and Literata, each with its OFL licence text |

String tables:

- `strings/en.toml`: 843 lines
- `strings/de.toml`: 848 lines
- Both hold 755 strings when loaded (`load_table`, where a plural's `.one` and `.other` count separately), with the same keys in each.

## Data shapes

- **`ServerConfig`** (`config.py:80-135`) has these fields:
  - `token`, `port`, `work_root`, `models_dir`, `config_file`, `output_folder`
  - `upload_limit` (200 MiB), `text_limit` (5 MiB)
  - `outside`, `legacy_root`
  - `launched_as`: `terminal`, `window` or `browser`

  It also derives:
  - `origin` = `http://127.0.0.1:<port>`
  - `hosts` = {`127.0.0.1:<port>`, `localhost:<port>`}, and `origins` from them
  - `cookie_name` = `sci2audio-<port>`
  - `start_url` = `http://127.0.0.1:<port>/start?token=…`
- **Job snapshot / `JobOut`** (`jobs.py:140-159`, `models.py:226-243`): `id`, `kind`, `document`, `state` (`running`, `done`, `failed` or `cancelled`), `started`, `finished`, `cancellable`, `settings`, `overwrite`, `keep_settings`, `progress`, `error {error, message, changes?}`, `files [{name, size, folder}]`.
- **Progress dicts**, by job kind:
  - script: `{"phase"}`, plus `"page"` and `"pages"` while a PDF is read (`tasks.py:136-140`)
  - audio: `AudioProgress` as a dict (`app/audio.py:188-226`). It includes `phase`, `chapter`, `chapter_title`, `chapters`, `chapter_number`, `chapter_done`, `chapter_chunks_done`, `chapter_chunks_total`, `chunks_done`, `chunks_total`, `reused`, `characters_done`, `characters_total`, `characters_per_second`, `seconds_left`, `page`, `pages`, `ready`, `playable` and `saving`. The final `done` event instead carries `spoken`, `reused`, `seconds`, `characters_per_second` and `skipped`.
  - voices: `{"phase":"downloading", "bytes_done", "bytes_total", "file"}`
  - book: `{"phase":"building", "fraction"}`
  - preview: `loading-voice`, `speaking`, then `{"phase":"done","seconds"}`
  - Phases of `app.job.Phase` (`app/job.py:73-83`): `reading`, `layout`, `text-steps`, `loading-voice`, `speaking`, `encoding`, `writing`, `done`. The web adds `downloading` and `building`.
- **`JobIn`** (`models.py:206-217`) has these fields:
  - `kind`: `script` or `audio`
  - `document`
  - `settings: JobSettingsIn`, with `language`, `switched_off`, `chapters`, `voice`, `speed`, `letter_pace`, `subtitles`, `output_folder` and `plugins`
  - `overwrite`, `keep_settings`
- **`DocumentOut`**: `id`, `name`, `size`, `has_report`, `has_audio`, `speech_cache_bytes`.
- **`PositionIn`**: `chapter`, `time`, `audiobook` (a 16-hex stamp of the read-along file), `index`, `within`.
- **`CaptureIn`**: `type` (`mark`, `note` or `quote`), `chunk`, `audiobook`, `text`.
- **`PlanOut`** (the voice download offer, inside `VoicesOut.plan`): `digest`, `total_bytes`, `missing_bytes`, `licences`, `hosts`, `files [{url, target, size, sha256, licence}]`.
- **Error body**: at least `{"error": <kind>, "message": <words>}` (`api.py:3`, `server.py:100-105`). Some errors add fields, for example `chapters` on `missing-chapters`.
- **`PlayerView.data()`**, what the player's JSON block holds (`player.py:922-941`): `document`, `mode` (`mp3` or `m4b`), `chapters [{title, file, offset, start, first}]`, `chunks [[start, end, chapter, element_id]]` and `sentences`. The Listen page adds `audiobook` (the stamp), the captures data and the growing-book data (`pages.py:1579-1586`).
- **`audiobook.json`**, the web's own record (`player.py:79-81`, `120-137`): `format` (`sci2audio-web-audiobook`), `version` 1, `document`, `folder`, and optionally `made {voice, switched_off, plugins, sci2audio}`.
- **`project.json`** (`project.py` docstring): `{"format":"sci2audio-web-project","version":1,"document","name","audiobooks":[{"folder","files":[{"name","bytes","sha256"}]}]}`.
- **Web records in the working folder**: `opened.json` (format `sci2audio-web-opened`) and `about.json` (format `sci2audio-web-about`) (`library.py:34-37`).
- **SSE wire format** (`api.py:1421-1422`): `event: <name>\ndata: <json>\n\n`.

## Concrete examples

1. **A wrong Host is refused before the token is checked** (`tests/unit/test_web_security.py:138-158`). These hosts all get `status_code == 421` on `/api/v1/settings`, `/`, `/start?token=…` and `/openapi.json`, and no `set-cookie`:
   - `"evil.example"`
   - `f"evil.example:{PORT}"` (DNS rebinding)
   - `f"127.0.0.1:{PORT + 1}"`
   - `"127.0.0.1"`
   - `f"[::1]:{PORT}"`
   - `f"0.0.0.0:{PORT}"`
   - `f"127.0.0.1:{PORT}.evil.example"`
   - `f"LOCALHOST:{PORT}x"`
   - `""`
2. **Job ids, the event order and the files a script job writes** (`tests/unit/test_web_jobs.py:66-92`). Uploading `note.pdf` and starting a script job gives `job["id"] == f"{doc['id']}-script-1"` and `cancellable is False`. The events are `"snapshot"`, then only `"progress"`, then `"end"`. The files are `["note.script.txt", "note.report.json", "note.report.md"]`, all in `<work_root>/<id>/script`.
3. **Upload limit** (`tests/unit/test_web_documents.py:130-137`). With `upload_limit=1000`, posting `("big.pdf", b"x" * 3_000_000)` gives `413` and `{"error": "too-large"}`, and the working root is never created.
4. **Languages** (`tests/unit/test_web_languages.py:311-334`). `from_accept_language` gives:
   - `("de-DE,de;q=0.9,en;q=0.8") == "de"`
   - `("en-US,de;q=0.5") == "en"`
   - `("fr, de;q=0.5") == "de"`
   - `("fr-FR, it") == None`
   - `("de;q=0, en") == "en"`
5. **Plurals and numbers** (`test_web_languages.py:263-296`):
   - `s("check.category_changes", label="X", n=2)` gives `"X: 2 changes"` in English and `"X: 2 Änderungen"` in German.
   - `de.number(1.25) == "1,25"` and `de("voice.speed_value", value=de.number(1.25)) == "1,25-fach"`.
   - `en.size(1_250_000) == "1.2\u00a0MB"`.
6. **The language switch only sends you back to a page on this server** (`test_web_languages.py:355-377`). `local_path("//evil.test/")`, `"https://evil.test/"`, `"javascript:alert(1)"` and `"/a\nb"` all give `"/"`. `"/jobs/x-script-1?a=b"` is kept as given.
7. **Phase words** (`strings/en.toml:564-570`, `strings/de.toml:569-575`, table `[phase]`). `speaking` reads "speaking" in English and "es wird gesprochen" in German. `reading` reads "reading the file" and "die Datei wird gelesen".
8. **The string block cannot break out of the page** (`test_web_languages.py:299-305`). The text `"</script><script>alert(1)</script> <!--<script> & -->"` goes in, and the JSON block contains none of `<`, `>` or `&`. `data_block` escapes them as `\u003c`, `\u003e` and `\u0026` (`i18n.py:168-173`).

## Numbers

| What | Count | How measured |
|---|---:|---|
| Python files in `web/` | 25 | `ls *.py \| wc -l` |
| Lines of Python | 12,399 | `wc -l *.py` |
| Templates | 19 files, 1,519 lines | `ls`, `wc -l` |
| JS + CSS | 1,971 + 1,761 + 936 lines | `wc -l` |
| Bundled fonts | 12 `.woff2` files, 332 KB | `du -ch` |
| API routes | 36 | `grep -cE '^@router\.(get\|post\|put\|delete\|patch)' api.py` |
| Page routes | 13 (including `POST /quit`) | same grep on `pages.py` |
| Static mount | 1 (`/static`) | `server.py:98` |
| Strings per language | 755 | `load_table("en")` and `load_table("de")` |
| Security headers | 9 | `security.py:85-96` |
| Features off in the permissions policy | 19 of 21 (only `autoplay` and `clipboard-write` allowed) | `security.py:58-84` |
| Web unit test files | 40 (`tests/unit/test_web_*.py`) | `ls` |
| Web unit test functions | 937 | grep for `def test_` |
| Browser test files | 39 `test_*.py` (40 `.py` files in `tests/browser/`) | `ls` |
| Browser test functions | 285 | grep for `def test_` |
| Commits touching `src/sci2audio/web` | 120 | `git log --oneline -- src/sci2audio/web \| wc -l` |

The first commit touching `web/` is the project setup (#1, 2026-11-10). The first real web code is PR #107 (issue #76) on 2026-11-13, "local server with the job API, start-up token and origin checks".

The limits, with where each is set:
- Upload: 200 MiB per file; pasted text: 5 MiB (`config.py:19-20`).
- Extra room on top of those: 1 MiB of multipart framing and 64 KiB for the JSON around the text (`limits.py:17-18`). A body without `Content-Length` but with `Transfer-Encoding` gets 411.
- Library search: cut to 200 characters (`pages.py:607`).
- Prepare page: 500 edits shown per category (`EDITS_SHOWN`, `pages.py:121`).
- Voice preview: 300 characters (`PREVIEW_LIMIT`, `models.py:15`).
- Figures: 4 images per block, 64 MiB of crops per project (`figures.py:49`, `54`).
- Window: 1280×860 by default, at least 480×560 (`window.py:57-58`).
- Browser mode stops after 15 minutes without a request while no job runs (`launch.py:29`). In browser mode a page in sight asks for the job list once a minute (`data-keep-alive`, `base.html:13`), so reading keeps it alive.
- A job's event stream that has not reopened 5 s after an error counts as lost, and the page says so (`LOST_AFTER`, `app.js:7`).
- Screen-reader progress announcements: at most every 30 s, apart from phase changes (`ANNOUNCE_EVERY`, `app.js:6`, D-253).

## Design decisions and their reasons

From `governance/kb/decision-log.md` unless noted.

- **D-192**: bind 127.0.0.1 only, on a port the system picks (port 0), with no host option and IPv6 not bound. A fixed port "clashes with other programs and is a predictable target".
- **D-193**: a 256-bit token traded for an HttpOnly, SameSite=Strict cookie named after the port, valid until the server stops. Cookies are shared across ports of one host, which is why the name includes the port.
- **D-194**: Host, Origin and Sec-Fetch-Site checks, a cookie-authenticated write must carry the server's own Origin, no CORS, and the full CSP. A CSRF form token was not chosen: it has "more moving parts", and the Origin rule covers the same attacks.
- **D-195 / D-196**: FastAPI's telemetry is off in code. `/docs` and `/redoc` are off because they load from a CDN. There is no access log, because it would print the token and file names.
- **D-197**: the JSON API lives under `/api/v1`, with pydantic models and one error shape `{"error", "message"}`.
- **D-198**: each upload is copied into a folder named by its hash, with the 200 MB and 5 MB limits, `Content-Length` required (411/413), 415 for an unsupported type and 507 for a full disk. A browser sends a file's bytes, never its path.
- **D-200**: one job at a time, a thread per job, readable ids. A queue is "not needed for one person".
- **D-201**: SSE as snapshot, progress, end, with a keep-alive every 15 s and no replay on reconnect.
- **D-202**: script jobs cannot be cancelled (409) because they take seconds. Audio jobs and the voice download can be cancelled.
- **D-203**: the voice download needs `consent: true` plus the digest of the plan you were shown. No consent gives 422. A plan that changed since gives 409 `stale-plan` (`api.py:1537-1540`).
- **D-101**: server-rendered HTML with Jinja2, a little plain JavaScript, SSE, no front-end build step.
- **D-302**: the player lives in its own `player.js`, loaded only by Listen, so other pages stay light.
- **D-249 / D-250**: the preview is a job of its own kind through the same board, and one Kokoro engine stays loaded across previews and audio jobs.
- **D-288 / D-321**: language from the cookie, then `Accept-Language`, then English. The switch is a GET form, because with `Referrer-Policy: no-referrer` a form POST sends `Origin: null`, which the Origin check refuses. D-673 later moved the switch to the Settings page.
- **D-291**: errors are shown by kind in the page's language, followed by the app's own words as details. The app's own words stay English and are marked `lang="en"`.
- **D-293**: the privacy page. Its hosts and folders are shown live, and a test checks each point against the code.
- **D-295**: the web's own `audiobook.json` record, with every path checked before use.
- **D-709 / D-720**: the spoken sentence gets a plain static highlight with no animation (D-709). The mark is subtler, and text already heard keeps no tint (D-720). Both come from Colin's feedback.
- **D-751 / D-754**: removal deletes only recorded audiobook files that are unchanged, and `keep_audiobook` is a required API parameter (D-751). The audiobook is deleted by default, with a "Keep" tick box that starts unticked (D-754).
- **D-797**: the installers plan, which brought the pywebview window (an optional `window` extra). The browser mode with Quit and the idle stop comes from #215.
- **Issues**:
  - #117: the start page that hides the token
  - #215: the window and browser mode
  - #644: switching WebView2's reputation checks (SmartScreen) off in the control's settings as well; the environment switch came with #215
  - #1049: the native save dialog
  - #704: sealed Restore records
  - #724: a book that grows while you listen
  - #726: adding chapters with the settings the others were made with
  - #391: a running audiobook job shows on Prepare
- **ADRs**: ADR-008 is the study layer (`governance/kb/01-audit-and-roadmap/adr-008-study-layer.md`). `docs/adr/` itself holds only ADR 0001 (the integration branch).

## Diagram ideas

1. **A request's path through the layers.**
   - Browser → `LocalOnly`. Websocket: closed with 1008. Wrong Host: 421. Wrong Origin: 403. Sec-Fetch-Site: 403. `/start` trades the token for the cookie. No token: 401.
   - → `BodyLimit`. Chunked body with no length: 411. Too large: 413.
   - → `Seen`, which notes the time.
   - → the router, which splits into `api.router` (`/api/v1/*`, JSON), `pages.router` (HTML through Jinja2) and `StaticFiles` (`/static`).
   - On the way back, `LocalOnly._with_headers` adds the CSP and 8 other headers.
2. **Start-up handshake.**
   - `launch.bind()` (127.0.0.1:0) → `server_config()` (token) → `create_app()` → uvicorn `startup` → `started()`.
   - From there, one arrow prints the link to the terminal, and one writes `start-<hex16>.html` (0600) for `webbrowser.open(file:)`.
   - The browser opens the `file:` page → meta refresh → `GET /start?token=` with `Sec-Fetch-Site: cross-site` → 200 step page plus `Set-Cookie sci2audio-<port>` → `GET /`. The start page file is removed when the token is traded.
   - A branch for the app window: `create_window(start_url)` loads the link directly, and on Windows loads it a second time after turning SmartScreen off.
3. **Job lifecycle and progress.**
   - The page sends `POST /api/v1/jobs` → `start_job` → `JobBoard.start` (busy: 409) → thread `work(job)` → `job.report()` (version+1).
   - `job_events` checks every 0.1 s and yields `snapshot`, then `progress`*, then `end`.
   - In the page: `EventSource` in `app.js follow()` → `told()` feeds the job card, the rail's shelf meter and the `role=status` announcer.
   - On an exception: `classify()` → `JobFailure(kind)` → the `error.<kind>` string in the page's language.
4. **Read-along data flow.**
   - Disk files: `document.json` and `audio.json` in the working folder, the read-along JSON and the MP3/M4B in the output folder.
   - → `player.build_view` → `PlayerView` (chapters, blocks with `<span class="s" id="s{n}">`, chunks `[start, end, chapter, id]`) → `listen.html` plus the JSON data block → `player.js`.
   - In the player, `audio.currentTime + chapters[loaded].offset` gives the book time, `chunkAt()` binary-searches it, and `highlight()` adds `.now` and `aria-current` and scrolls with `reveal()`.
   - Side arrows: `keep()` → `POST /position` at most every 5 s while playing; N, Q and M → `POST /captures`; a notice box → `<img src=/api/v1/documents/{id}/figures/{block}/{n}>`.

## Surprising or easy-to-misunderstand things

- **The API routes, grouped** (`api.py`):

  | Method | Path under `/api/v1` | Purpose |
  |---|---|---|
  | POST | `/documents` | Upload a file (201) |
  | POST | `/documents/text` | Open pasted text (201) |
  | GET | `/documents` | List documents |
  | GET, DELETE | `/documents/{id}` | One document; remove it (needs `?keep_audiobook=`) |
  | GET | `/documents/{id}/report` | The analysis report |
  | GET | `/documents/{id}/chapters` | The chapters of the latest analysis |
  | GET | `/documents/{id}/files/{name}` | Script or report file |
  | GET | `/documents/{id}/audiobook/{name}` | MP3, M4B or read-along file (Range requests answer 206) |
  | POST | `/documents/{id}/book` | The whole book as one M4B or MP3: the file built before (200) or a build job (202) |
  | GET | `/documents/{id}/figures/{block}/{image}` | A figure image |
  | POST | `/documents/{id}/position` | Save the listening position (204) |
  | POST | `/documents/{id}/captures` | Add a capture |
  | PATCH | `/documents/{id}/captures/{cid}` | Change a note's text |
  | DELETE | `/documents/{id}/captures/{cid}` | Remove a capture |
  | PUT | `/documents/{id}/captures/{cid}` | Write a removed capture back from its sealed record (Restore on the Captures page) |
  | POST | `/documents/{id}/captures/{cid}/restore` | Undo a removal (within 10 min) |
  | DELETE | `/documents/{id}/chunks` | Free the speech cache |
  | POST | `/captures/export` | Save the captures into a typed folder |
  | POST | `/captures/save-as` | Save through the window's native dialog |
  | GET | `/captures/file` | Browser download of the captures |
  | GET | `/captures/markdown` | Text for Copy |
  | GET, PUT | `/settings` | Read or save settings |
  | GET, PUT | `/updates` | The update check |
  | PUT | `/player/speed` | Keep the player speed for the next Listen page |
  | PUT | `/player/layout` | Keep how the figures pane or the footnote strip was left, for every document |
  | PUT | `/player/skip-footnotes` | Keep the Skip footnotes switch, for every document |
  | POST | `/jobs` | Start a script or audio job (202) |
  | GET | `/jobs` | List jobs |
  | GET | `/jobs/{id}` | One job |
  | POST | `/jobs/{id}/cancel` | Cancel a job |
  | GET | `/jobs/{id}/events` | Progress as SSE |
  | GET | `/jobs/{id}/files/{name}` | A file the job wrote |
  | GET | `/voices` | Voices and the download plan |
  | POST | `/voices/download` | Download with consent |
  | POST | `/voices/preview` | Preview a voice |

- **The pages, in the order you meet them** (`pages.py`):

  | Path | Page | What it shows and does |
  |---|---|---|
  | `/` | Library | Open a file or paste text, search, rows with progress and capture flags, a first-run voice notice |
  | `/documents/{id}` | Prepare | Step 1 "Check what will be read", step 2 "Choose a voice" (with the inline preview), step 3 "Make the audiobook", the inline making card, Remove |
  | `/jobs/{id}` | Job page | An audio job of a known document is shown on Prepare instead (#391). Other jobs (analysis, voice download, whole-book build) get `job.html` |
  | `/documents/{id}/listen` | Listen | Player dock, read-along text, a tabs panel (Changes, Chapters, Captures), Focus view (F), resume prompt |
  | `/documents/{id}/listen/chapters/{n}` | (JSON) | Hands the page the next chapter while the book is still being made |
  | `/captures` | Captures | All captures, filtered; exports as Markdown (Obsidian), RIS (Zotero) and CSV |
  | `/voice` | Voices | Voice packs, one card with a sample per voice, the download plan with its hosts and consent checkbox |
  | `/settings` | Settings | Appearance, language, defaults, listening (announcements, keyboard shortcuts, sounds), update check |
  | `/privacy` | Privacy | What stays on this computer |
  | `/quit` (GET, POST) | Quit | Browser mode only: GET asks, POST stops the server |
  | `/language`, `/appearance` | (redirects) | GET handlers that set a cookie and go back |

- **The token is not single-use.** It stays valid for the whole run. The WebView2 window even opens the start link a second time, after turning off its reputation checks (`window.py:297-317`).
- **The middleware order is reversed from what you read.** The middleware added *last* (`LocalOnly`) runs *first* (`server.py:133-136`).
- **The "Origin must be present" rule applies to cookie writes only.** A program using the Bearer token needs no Origin header (`security.py:190-195`). The GET language switch (D-321) has a different cause: a form POST sends `Origin: null`, which the Origin check refuses as a wrong origin.
- **Only audio, book and voice-download jobs are cancellable.** Script jobs and previews are not (`api.py:1360`, `1569`). Closing the window asks first only while a job other than a preview runs (`launch.py:247-250`).
- **Missed progress is not queued.** If the stream falls behind, the next event simply carries the latest state (`jobs.py:11-12`).
- **The listening position lives on disk, not in the browser.** The port changes every run, so the browser's storage would be empty each time (`player.py:205-213`). The position is stamped with the read-along file's hash, so a remade book does not inherit an old position.
- **Buttons are drawn disabled.** `app.js` enables each one once its click handler is attached (#350, #427; see `base.html:72-73`).
- **The CSP forbids style attributes.** That is why progress is shown with `<progress>` elements rather than width styles (`_making.html` comment). The window's self-test uses `run_js`, not `evaluate_js`, for a different CSP reason: `evaluate_js` wraps the script in `eval()`, which `script-src 'self'` refuses (`window.py:342-343`).
- **"Marks" means two different things.** Captures of type `mark`, and the audiobook's own edits drawn on the text (`en.toml:405` comment).
- **On Linux there is no window.** `load_webview` returns None for any system outside {`darwin`, `win32`}, and the app falls back to browser mode with Quit and the idle stop (`window.py:55`, `145-155`).
- **Accessibility measures:**
  - A skip link (`base.html:15`) and `aria-current` in the rail.
  - `role="status"` message areas, and `aria-live` for a growing book.
  - Nothing is announced while the book plays (D-300), unless sentence announcements are switched on in Settings (#392).
  - `:focus-visible` outlines, `forced-colors` rules and `prefers-reduced-motion` (`app.css:123`, `321`, `933`; `player.js:40`, `131`).
  - `lang` marks: the document's own words get the report's language, and the app's own English words are marked `lang="en"` (D-291).
  - Keyboard shortcuts that can be switched off, listed in a `<dialog>` (`base.html:84-112`).
  - The Atkinson Hyperlegible font.
  - axe-core checks in `tests/browser/test_axe.py`.
  - Checkbox and switch targets 24 px high (#1611, commit da268b6).
- **Screenshots in the repo:**
  - 13 committed images in `docs/design/prototype/screens/`: `captures-anki-offline-dark.png`, `captures.png`, `desktop.png`, `failed.png`, `focus.png`, `library-firstrun-de.png`, `library.png`, `listen-1280.png`, `listen-dark.png`, `making.png`, `prepare.png`, `settings.png`, `voices.png`.
  - The app icons are `packaging/icons/sci2audio.png`, `.icns` and `.ico`.
  - No images are committed in `tests/browser/` or `.github/`. `tests/browser/test_screens.py` makes them only when the `ui:screens` label triggers `.github/workflows/ui-screens.yml`. Every page state is shot at 1440×900 and 1280×800, in light English, dark English and light German. The images are saved to `SCI2AUDIO_SCREENS` and uploaded as a workflow artifact named `screens-<head sha>`.

## Corrections made

- Step 1: `sci2audio ui` reaches `run()` through `cli.py:1241`, where it is imported under the name `serve`. Added that `listen` calls `run(outside=(job,))`.
- Step 4: the brief said "five things" but listed four. Rewrote the list and added the error handlers and the update poll, which were missing.
- Step 5: added the other uvicorn options (no lifespan, no server header, log level warning).
- Step 6: added where the start page is written (runtime folder, 0700), its name pattern and the clearing of stale pages after 10 minutes.
- Step 9: `openAndAnalyse` takes a `store` callback, so pasted text goes to `/documents/text` through `store_text`. Added the `.part` streaming in `.incoming/` and that a busy board is ignored.
- Step 10: audio work goes through `state.audio_work`. Only audio jobs started there are cancellable.
- Step 11: added the 0.1 s check (`POLL`, `api.py:117`), that `snapshot` and `end` carry the whole job while `progress` carries only the progress dict, and that the stream ends without `end` when the server stops.
- Step 13: corrected the order of the records. `_note_made` runs during the job, as soon as a new chapter becomes playable; `note_folder` and `record_files` run at the end. Added the `project.py` reference.
- Step 16: `_wind_down` also sets `stopping`, waits up to 5 s for the job, and frees the voice only if no job is still running. Added the SIGTERM/SIGHUP handling.
- `__init__.py` exports: added `OutsideJob`, `new_token` and `server_config`.
- `ServerConfig` starts at line 80, not 81. Added `origin` and `origins`.
- LocalOnly: added the websocket refusal (1008), the 405 for non-GET `/start`, the HTML or JSON 401, and the cross-site exception for `/start`.
- Jobs: noted that one counter `<n>` is shared by all kinds.
- `classify`: replaced "such as" with the full list of error kinds, plus `internal`.
- Language cookie: added `sci2audio-language`, not named after the port.
- String keys: "617 key lines" undercounted, because the grep missed keys with `-` or `.`. The loaded tables hold 755 strings in each language.
- Fonts: added the two OFL text files.
- Progress dicts: the `AudioProgress` field list was incomplete and its range was wrong (it is `app/audio.py:188-226`). The `Phase` range is `app/job.py:73-83`. Added the script dict without page and the preview progress.
- Error body: errors can carry extra fields, such as `chapters`.
- `audiobook.json`: added the format name `sci2audio-web-audiobook`.
- Example 1: the host list also has `"127.0.0.1"`, `f"LOCALHOST:{PORT}x"` and `""`. The line range is 138-158.
- Example 4: corrected the line range to 311-334.
- Example 7: corrected the line ranges (de 569-575).
- Example 8: the test text is longer than the brief quoted; it now matches the test.
- Numbers:
  - Browser tests: 39 `test_*.py` files among 40 `.py` files.
  - First web commit: #107 is the PR for issue #76; commit #1 (2026-11-10) first touched `web/`.
- Limits:
  - Added the 411 rule.
  - Clarified the 5 s rule: a stream lost 5 s after an error, not "5 s without a stream".
  - The 30 s announcement rule excludes phase changes (D-253).
  - Added the browser-mode keep-alive and the condition "while no job runs".
- D-194: added the cookie-write Origin rule and quoted the reason accurately.
- D-197: added (API shape).
- D-198: added the 411, 415 and 507 cases.
- D-202: added that audio jobs and the voice download are cancellable.
- D-203: added the 422 for a missing consent; the stale-plan check is at `api.py:1537-1540`.
- D-288: added D-673 (the switch moved to Settings).
- D-291: added the `lang="en"` rule.
- D-709 / D-720: split; D-709 is the static highlight, D-720 the subtler mark and no tint on heard text.
- D-751 / D-754: D-754 is what makes the "Keep" box start unticked.
- D-797: the browser mode with Quit is #215.
- #644: corrected the description (the in-control setting; the environment switch came with #215). #726 is adding chapters with kept settings, not the growing book. Added #391.
- Page table:
  - `/jobs/{id}` shows an audio job of a known document on Prepare. Previews play inline on Prepare and do not go to the job page.
  - Added `POST /quit`.
  - Voices page: one sample card per voice and the hosts list.
  - Settings groups: "listening" holds announcements, shortcuts and sounds.
- API table: PATCH, DELETE and PUT on a capture are now separate rows with exact purposes. `/documents/text` answers 201.
- "Origin must be present" item: it was wrongly tied to D-321. D-321's cause is `Origin: null` being refused.
- Cancellable claim: preview jobs are not cancellable. The brief implied every job kind except script was.
- CSP item: it is style attributes that are forbidden. The `run_js` reason is `eval()` and `script-src`, not inline styles.
- Accessibility: sentence announcements are #392 (D-300 is the default silence). Added `player.js:40`. Added the `lang="en"` marks. #1611 is the issue behind commit da268b6.
- Screenshots: added the `.icns` and `.ico` icons, and that the workflow uploads the images as artifact `screens-<sha>`.
- Position comment: corrected the line range to `player.py:205-213`.
