## One-paragraph summary

`src/sci2audio/web/` is the program's face. It is a small FastAPI server that only listens on 127.0.0.1 (the computer's own address). It renders HTML pages with Jinja2, runs one job at a time in a background thread, and sends progress to the browser as server-sent events (SSE: a one-way stream of messages from server to page). Two plain JavaScript files drive the pages: `app.js` for every page and `player.js` for the read-along player. The pages are Library, Prepare (check, voice, make), the job page, Listen, Captures, Voices, Settings, Privacy and Quit. They show your document, the edits sci2audio proposes, and the finished audiobook, with the sentence being spoken highlighted on the original text. The same server can be shown in three ways: from a terminal (`sci2audio ui`), in the app's own window (`sci2audio-app`, via pywebview), or in the default browser with a Quit item when there is no window engine (`window.py`, `launch.py`).

## Why it exists (the problem it solves, in the user's terms)

Running a command line on a 30-page PDF is not how a researcher wants to make an audiobook. The web layer lets someone drop a file in and see which sentences will be read, skipped or reworded, and why. They can then pick a voice, hear a preview, start the audiobook and listen while the original text scrolls along. Notes, quotes and marks can be captured on the way and saved for Obsidian, Zotero or a spreadsheet.

The hard rules shape it. Everything stays offline and private, so the server binds 127.0.0.1 only and needs a secret token, and the one network use (the voice download) needs explicit consent. Everything is available in English and German (`strings/en.toml`, `strings/de.toml`).

## How it works, step by step

1. **Launch.** There are three entry points. `sci2audio ui` calls `run()` (`web/launch.py:260`). `sci2audio listen` passes an `OutsideJob` (`cli.py:1232-1234`). `sci2audio-app` calls `window.main()` (`pyproject.toml:67`, `web/window.py:468`).
2. **Bind the socket.** `bind()` opens the socket itself with `sock.bind((HOST, 0))` (`launch.py:33-43`, line 37), where `HOST = "127.0.0.1"` (`config.py:18`). Port 0 means the operating system picks a free port. There is no option for another address (`launch.py:5`).
3. **Configure.** `server_config()` builds a frozen `ServerConfig` with a fresh 256-bit token from `secrets.token_urlsafe(32)` (`config.py:21,30-32,138-156`). `__post_init__` refuses a token shorter than 32 characters (`config.py:107`).
4. **Build the app.** `create_app()` (`server.py:62-137`) does five things:
   - It switches off FastAPI's OpenTelemetry (`TELEMETRY_OFF`, `server.py:36-42`).
   - It disables `/docs` and `/redoc`, because they load scripts from a CDN (`server.py:78`, D-196).
   - It makes one `ServerState` and mounts `api.router`, `pages.router` and `/static`.
   - It installs three middlewares (layers that see every request), outermost first: `LocalOnly` (security), `BodyLimit` (sizes), `Seen` (idle tracking) (`server.py:133-136`).
5. **Run uvicorn.** `uvicorn_config()` turns off the access log ("it would print the start link's token and file names") and websockets (`launch.py:57-72`). `_Server.startup` calls `started()` once the server is listening (`launch.py:86-89`).
6. **Hand the token to the browser.** `started()` prints the start link and writes a **start page**: a file that only you can read (mode 0600) that redirects to `/start?token=…`. The browser is opened at that file, so the token never appears on a command line that `ps` could show (`startpage.py:61-86`, `launch.py:189-199`).
7. **Trade the token for a cookie.** `LocalOnly._start` checks the token and sets the cookie `sci2audio-<port>=<token>; HttpOnly; SameSite=Strict; Path=/`. It then redirects with 303 to `/`, or, when called from the `file:` start page, answers a small step page that goes on to `/` (`security.py:198-211`). The start page file is deleted (`on_start=state.start_page.remove`, `server.py:136`).
8. **Library.** `pages.index` (`pages.py:604-646`) renders `index.html`: open a file or paste text, plus the table of documents.
9. **Open and analyse.** `openAndAnalyse` (`app.js:262-275`):
   - It POSTs the file to `/api/v1/documents`. `DocumentStore.store` copies it to `<work_root>/<sha256[:16]>/source/<name>` (`documents.py:1-21`).
   - It POSTs `{kind:"script", document, settings:{}}` to `/api/v1/jobs`.
   - It goes to `/documents/{id}`.
10. **Run the job.** `start_job` (`api.py:1340-1368`) builds `script_work` or `audio_work` (`tasks.py:132,160`) and calls `JobBoard.start`. That starts a thread, or refuses with `BoardBusyError` if a job is already running (`jobs.py:211-239`).
11. **Report progress.** The job thread calls `JobRecord.report(progress)`, which bumps `version` (`jobs.py:130-134`). `job_events` sends `snapshot`, then `progress` events, then `end`, plus `: keep-alive` every 15 s (`api.py:1437-1464`, `KEEP_ALIVE` at `api.py:116`). In the page, `follow()` keeps one `EventSource` per job URL (`app.js:212-258`).
12. **Prepare page.** `pages.document` and `_prepare` (`pages.py:1175-1319`) show step 1 (check what will be read: categories and edits from the report), step 2 (choose a voice and preview it) and step 3 (make the audiobook), plus the inline making card (`making_card`, `pages.py:1047`) and the Remove section.
13. **Make the audiobook.** The audio job writes into `<output folder>/<project name>/` and records three things: the folder (`note_folder`), the files with their hashes (`record_files`), and what it is made with (`_note_made`) (`tasks.py:160-273`).
14. **Listen.** `pages.listen` (`pages.py:1491-1600`) builds a `PlayerView` (`player.py:904`) and embeds it as JSON in `<script id="player-data">`. `player.js` plays chapter files from `/api/v1/documents/{id}/audiobook/{name}`, finds the current chunk with a binary search, highlights its `<span class="s">`, and saves the position every 5 s (`player.js:90-102,152-172,264`).
15. **Capture and export.** Captures go to `/api/v1/documents/{id}/captures` (`api.py:763`). The Captures page saves them through `/api/v1/captures/export` or `/captures/save-as` (`api.py:914,1025`).
16. **Stop.** You stop the server with Ctrl-C, by closing the window (`AppWindow.closing`, `window.py:327`), or with Quit or an idle timeout (`Watch`, `launch.py:92-129`). All three end in `_wind_down`, which cancels the job, removes the start page and frees the voice (`launch.py:132-141`).

## Key concepts

- **Start-up token and cookie.** A secret made fresh on every run. The browser trades it once at `/start` for an HttpOnly, SameSite=Strict cookie named after the port; programs send `Authorization: Bearer`. Every path except `/start` needs it. Lives in `config.py:30`, `security.py:186-196`.
- **LocalOnly middleware.** One middleware that wraps everything, static files and error pages included. It checks `Host` (421), `Origin` (403) and `Sec-Fetch-Site` (403), then the token (401). It also adds nine security headers to every answer. Lives in `security.py:134-211`.
- **JobBoard / JobRecord.** One job at a time across five kinds: `script`, `audio`, `voices`, `preview`, `book`. Ids look like `<doc>-<kind>-<n>`, or `voices-<n>` and `preview-<n>` when no document is involved. The board is kept in memory for one run only; results live on disk. Lives in `jobs.py`.
- **Work functions.** Closures that do a job's real work in its thread and report progress. `classify` maps exceptions to error kinds such as `busy`, `disk-full`, `settings-changed` and `voice-failed`. Lives in `tasks.py:469-495`.
- **KeptVoice.** The Kokoro engine is loaded once and kept for previews and audio jobs, and dropped after a failure (D-250). Lives in `tasks.py:93-129`.
- **Document id.** The first 16 hex digits of the file's SHA-256. The same bytes always find the same working folder, even under another name. Lives in `documents.py:1-11`.
- **Audiobook (per request).** One object per document per request. It answers "what plays" with one of six `AudiobookState` values: `none`, `growing`, `whole`, `files-gone`, `nothing-plays`, `unreadable`. Lives in `audiobook.py:95-109`.
- **Read-along.** The output stage's `<Book>.readalong.json` maps each chunk of speech to a block and a character span (`docs/readalong-format.md`). `player.py` turns it into a `PlayerView` with element ids `s{n}` (a sentence) and `b{n}` (a notice box) (`player.py:1531,1570`).
- **Strings.** Each request gets its own `Strings` object, so there is no page-wide language. The language comes from the cookie, else `Accept-Language`, else English. German mirrors the English keys exactly (`i18n.py:1-7,284-300`).
- **Captures.** Marks, notes and quotes anchored to the sentence as printed (ADR-008, `governance/kb/01-audit-and-roadmap/adr-008-study-layer.md`). A removed capture stays in memory for 10 minutes, at most 20 per document, for Undo (`captures.py:47-48`).
- **Project record.** `project.json` lists every audiobook file with its size and SHA-256. Removing a project deletes only files that still match (`project.py`, `removal.py`).

## Module map

Python files (25 files, 12,399 lines, measured with `wc -l`):

| Path (src/sci2audio/web/) | Lines | Role |
|---|---|---|
| `__init__.py` | 22 | Exports `create_app`, `run`, `bind`, `serve`, `ServerConfig` |
| `server.py` | 151 | App factory, error handlers, middleware order, `Seen` |
| `security.py` | 247 | `LocalOnly`: host, origin and token checks, CSP and headers |
| `limits.py` | 64 | `BodyLimit`: 411 and 413 before the body is read |
| `config.py` | 156 | `ServerConfig`, `HOST`, limits, `OutsideJob` |
| `launch.py` | 274 | `bind`, uvicorn setup, `Watch` (Quit or idle), `Background` thread |
| `window.py` | 510 | pywebview window, close question, save dialog, self-test, falling back to the browser |
| `startpage.py` | 93 | The 0600 start-page file that hides the token |
| `state.py` | 290 | `ServerState` (everything one run holds), `ApiError`, `Listening` |
| `api.py` | 1579 | The JSON API under `/api/v1` (36 routes) |
| `models.py` | 505 | Pydantic request and response models (`Strict` = no extra fields allowed) |
| `pages.py` | 2178 | The HTML pages (13 routes) |
| `jobs.py` | 284 | `JobBoard`, `JobRecord`, `JobKind`, `JobState` |
| `tasks.py` | 495 | Work for script, audio, book, voices and preview jobs; `classify`; `KeptVoice` |
| `documents.py` | 553 | `DocumentStore`: upload copy, removal, `.part` files |
| `player.py` | 1763 | Read-along view, positions, `Bounds`, file checks |
| `audiobook.py` | 1043 | `Audiobook` per request, `AudiobookState`, `FileMemory` |
| `captures.py` | 396 | `CaptureBook`: locked read-modify-write, Undo |
| `exports.py` | 107 | Collects captures for the Markdown, RIS and CSV files |
| `figures.py` | 428 | PDF crops and EPUB pictures for the player |
| `library.py` | 212 | `opened.json`, `about.json`, search |
| `markers.py` | 49 | Counts captures for the shelf and the removal box |
| `project.py` | 364 | `project.json`, project audiobook folders |
| `removal.py` | 321 | Which audiobook files a removal deletes or keeps, and why |
| `i18n.py` | 315 | String tables, cookies, language choice |

Templates (19 files, 1,519 lines):

- `base.html` (114): the rail, the shelf, the shortcuts dialog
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
| `static/fonts/` | 12 `.woff2` files, 332 KB | Atkinson Hyperlegible and Literata, each with its OFL licence text |

String tables:

- `strings/en.toml`: 843 lines, 617 key lines
- `strings/de.toml`: 848 lines, 617 key lines

## Data shapes

- **`ServerConfig`** (`config.py:81-135`): `token`, `port`, `work_root`, `models_dir`, `config_file`, `output_folder`, `upload_limit=200 MiB`, `text_limit=5 MiB`, `outside`, `legacy_root`, `launched_as` (`terminal`, `window` or `browser`). It also derives:
  - `hosts` = {`127.0.0.1:<port>`, `localhost:<port>`}
  - `cookie_name` = `sci2audio-<port>`
  - `start_url` = `http://127.0.0.1:<port>/start?token=…`
- **Job snapshot / `JobOut`** (`jobs.py:140-159`, `models.py:226-243`): `id`, `kind`, `document`, `state` (running, done, failed or cancelled), `started`, `finished`, `cancellable`, `settings`, `overwrite`, `keep_settings`, `progress`, `error {error, message, changes?}`, `files [{name, size, folder}]`.
- **Progress dicts**, by job kind:
  - script: `{"phase", "page", "pages"}` (`tasks.py:136-140`)
  - audio: `AudioProgress` as a dict, with `phase`, `chapter`, `chapter_title`, `chapters`, `chapter_number`, `chunks_done`, `chunks_total`, `reused`, `characters_done`, `characters_per_second`, `playable`… (`app/audio.py:189-214`)
  - voices: `{"phase":"downloading", "bytes_done", "bytes_total", "file"}`
  - book: `{"phase":"building", "fraction"}`
  - Phases: `reading`, `layout`, `text-steps`, `loading-voice`, `speaking`, `encoding`, `writing`, `done` (`app/job.py:75-85`), plus `downloading` and `building`.
- **`JobIn`** (`models.py:206-217`): `kind` (`script` or `audio`), `document`, `settings: JobSettingsIn` (`language`, `switched_off`, `chapters`, `voice`, `speed`, `letter_pace`, `subtitles`, `output_folder`, `plugins`), `overwrite`, `keep_settings`.
- **`DocumentOut`**: `id`, `name`, `size`, `has_report`, `has_audio`, `speech_cache_bytes`.
- **`PositionIn`**: `chapter`, `time`, `audiobook` (a 16-hex stamp of the read-along file), `index`, `within`.
- **`CaptureIn`**: `type` (`mark`, `note` or `quote`), `chunk`, `audiobook`, `text`.
- **`PlanOut`** (the voice download offer): `digest`, `total_bytes`, `missing_bytes`, `licences`, `hosts`, `files [{url, target, size, sha256, licence}]`.
- **Error body**: always `{"error": <kind>, "message": <words>}` (`api.py:3`, `server.py:100-105`).
- **`PlayerView.data()`**, what the player's JSON block holds (`player.py:922-941`): `document`, `mode` (`mp3` or `m4b`), `chapters [{title, file, offset, start, first}]`, `chunks [[start, end, chapter, element_id]]`, `sentences`. The Listen page adds `audiobook` (the stamp), the captures and the growing-book data (`pages.py:1579-1586`).
- **`audiobook.json`**, the web's own record (`player.py:120-137`): `format`, `version`, `document`, `folder`, and optionally `made {voice, switched_off, plugins, sci2audio}`.
- **`project.json`** (`project.py` docstring): `{"format":"sci2audio-web-project","version":1,"document","name","audiobooks":[{"folder","files":[{"name","bytes","sha256"}]}]}`.
- **Web records in the working folder**: `opened.json` (format `sci2audio-web-opened`) and `about.json` (format `sci2audio-web-about`) (`library.py:34-37`).
- **SSE wire format** (`api.py:1421-1422`): `event: <name>\ndata: <json>\n\n`.

## Concrete examples

1. **A wrong Host is refused before the token is checked** (`tests/unit/test_web_security.py:139-158`). Hosts `"evil.example"`, `f"evil.example:{PORT}"` (DNS rebinding), `f"127.0.0.1:{PORT + 1}"`, `f"[::1]:{PORT}"`, `f"0.0.0.0:{PORT}"` and `f"127.0.0.1:{PORT}.evil.example"` all get `status_code == 421` on `/api/v1/settings`, `/`, `/start?token=…` and `/openapi.json`, and no `set-cookie`.
2. **Job ids, the event order and the files a script job writes** (`tests/unit/test_web_jobs.py:66-92`). Uploading `note.pdf` and starting a script job gives `job["id"] == f"{doc['id']}-script-1"` and `cancellable is False`. The events are `"snapshot"`, then only `"progress"`, then `"end"`. The files are `["note.script.txt", "note.report.json", "note.report.md"]`, all in `<work_root>/<id>/script`.
3. **Upload limit** (`tests/unit/test_web_documents.py:130-137`). With `upload_limit=1000`, posting `("big.pdf", b"x" * 3_000_000)` gives `413` and `{"error": "too-large"}`, and the working root is never created.
4. **Languages** (`tests/unit/test_web_languages.py:310-332`). `from_accept_language("de-DE,de;q=0.9,en;q=0.8") == "de"`, `("en-US,de;q=0.5") == "en"`, `("fr, de;q=0.5") == "de"`, `("fr-FR, it") == None`, `("de;q=0, en") == "en"`.
5. **Plurals and numbers** (`test_web_languages.py:263-296`):
   - `s("check.category_changes", label="X", n=2)` gives `"X: 2 changes"` in English and `"X: 2 Änderungen"` in German.
   - `de.number(1.25) == "1,25"` and `de("voice.speed_value", …) == "1,25-fach"`.
   - `en.size(1_250_000) == "1.2\u00a0MB"`.
6. **The language switch only sends you back to a page on this server** (`test_web_languages.py:355-377`). `local_path("//evil.test/")`, `"https://evil.test/"`, `"javascript:alert(1)"` and `"/a\nb"` all give `"/"`. `"/jobs/x-script-1?a=b"` is kept as given.
7. **Phase words** (`strings/en.toml:564-574`, `de.toml:569+`). `speaking` reads "speaking" in English and "es wird gesprochen" in German. `reading` reads "reading the file" and "die Datei wird gelesen".
8. **The string block cannot break out of the page** (`test_web_languages.py:299-305`). The text `"</script><script>alert(1)</script>"` goes in, and the JSON block contains none of `<`, `>` or `&`, because `data_block` escapes them as `\u003c`, `\u003e` and `\u0026` (`i18n.py:168-173`).

## Numbers

| What | Count | How measured |
|---|---:|---|
| Python files in `web/` | 25 | `ls *.py \| wc -l` |
| Lines of Python | 12,399 | `cat *.py \| wc -l` |
| Templates | 19 files, 1,519 lines | `ls`, `wc -l` |
| JS + CSS | 1,971 + 1,761 + 936 lines | `grep -c ''` |
| Bundled fonts | 12 `.woff2` files, 332 KB | `du -ch` |
| API routes | 36 | `grep -cE '^@router\.(get\|post\|put\|delete\|patch)' api.py` |
| Page routes | 13 | same grep on `pages.py` |
| Static mount | 1 (`/static`) | `server.py:98` |
| String keys | 617 per language | `grep -cE '^[a-z_0-9]+ *='` |
| Security headers | 9 | `security.py:85-96` |
| Features off in the permissions policy | 19 of 21 (only `autoplay` and `clipboard-write` allowed) | `security.py:58-84` |
| Web unit test files | 40 (`tests/unit/test_web_*.py`) | `ls` |
| Web unit test functions | 937 | grep for `def test_` |
| Browser test files | 40 (`tests/browser/*.py`) | `ls` |
| Browser test functions | 285 | grep for `def test_` |
| Commits touching `src/sci2audio/web` | 120 | `git log --oneline -- src/sci2audio/web \| wc -l` |

The first web commit is #107 on 2026-11-13 ("local server with the job API, start-up token and origin checks").

The limits, with where each is set:
- Upload: 200 MiB per file; pasted text: 5 MiB (`config.py:19-20`)
- Room on top of those: 1 MiB of multipart framing and 64 KiB of JSON (`limits.py:17-18`)
- Library search: cut to 200 characters (`pages.py:607`)
- Prepare page: 500 edits per category (`pages.py:121`)
- Voice preview: 300 characters (`models.py:15`)
- Figures: 4 images per block, 64 MiB of crops per project (`figures.py:49,54`)
- Window: 1280×860 by default, at least 480×560 (`window.py:57-58`)
- Browser mode stops after 15 minutes idle (`launch.py:29`)
- The page warns after 5 s without an event stream (`app.js:7`)
- Screen-reader progress announcements: every 30 s (`app.js:6`)

## Design decisions and their reasons

From `governance/kb/decision-log.md` unless noted.

- **D-192**: bind 127.0.0.1 only, on a port the system picks (port 0), with no host option. A fixed port would clash with other programs and give an attacker a known target.
- **D-193**: a 256-bit token traded for an HttpOnly, SameSite=Strict cookie named after the port. Cookies are shared across ports of one host, which is why the name includes the port.
- **D-194**: Host, Origin and Sec-Fetch-Site checks, no CORS, the full CSP. The Origin check was chosen over a CSRF form token because it has fewer moving parts.
- **D-195 / D-196**: telemetry off; `/docs` and `/redoc` off because they load from a CDN; no access log because it would print the token.
- **D-198**: copy each upload into a folder named by its hash, with the 200 MB and 5 MB limits. The server reads only what you chose to open and never takes a path.
- **D-200**: one job at a time, a thread per job, readable ids. A queue is not needed for one person.
- **D-201**: SSE as snapshot, progress, end, with a keep-alive every 15 s and no replay on reconnect.
- **D-202**: script jobs cannot be cancelled because they take seconds.
- **D-203**: the voice download needs `consent: true` plus the digest of the plan you were shown. A plan that changed since gives 409 `stale-plan` (`api.py:1536-1546`).
- **D-101**: server-rendered HTML, little JavaScript, no build step.
- **D-302**: the player lives in its own `player.js`, so other pages stay light.
- **D-249 / D-250**: the preview is a job like any other, and one voice engine stays loaded across previews.
- **D-288 / D-321**: language from the cookie, then `Accept-Language`, then English. The switch is a GET form, because `Referrer-Policy: no-referrer` makes a form POST send `Origin: null`, which the origin check refuses.
- **D-291**: errors are shown by kind in the page's language, with the app's own words as details.
- **D-293**: the privacy page; every statement on it is tested against the code.
- **D-295**: the web's own `audiobook.json` record, with every path checked before use.
- **D-709 / D-720**: the spoken sentence gets a plain static highlight, no animation, and heard text keeps no tint (Colin's feedback).
- **D-751 / D-754**: removal deletes only recorded audiobook files that are unchanged. "Keep the audiobook" is a required API parameter and is unticked in the page.
- **D-797**: the installer plan, which brought the pywebview window and the browser mode with Quit and idle stop.
- **Issues**: #117 (the start page that hides the token), #215 (the window), #644 (WebView2's SmartScreen switched off), #1049 (the native save dialog), #704 (sealed Restore records), #724 / #726 (a book that grows while you listen).
- **ADRs**: ADR-008 is the study layer (`governance/kb/01-audit-and-roadmap/adr-008-study-layer.md`). `docs/adr/` itself holds only ADR 0001.

## Diagram ideas

1. **A request's path through the layers.** Browser → `LocalOnly` (Host: 421; Origin: 403; Sec-Fetch-Site: 403; `/start` trades the token for the cookie; no token: 401) → `BodyLimit` (no length on a chunked body: 411; too large: 413) → `Seen` (notes the time) → router. The router splits into `api.router` (`/api/v1/*`, JSON), `pages.router` (HTML via Jinja2) and `StaticFiles` (`/static`). On the way back, `LocalOnly._with_headers` adds the CSP and 8 other headers.
2. **Start-up handshake.** `launch.bind()` (127.0.0.1:0) → `server_config()` (token) → `create_app()` → uvicorn `startup` → `started()`. From there, one arrow prints the link to the terminal, and one writes `start-<hex16>.html` (0600) for `webbrowser.open(file:)`. The browser opens `file:` → meta refresh → `GET /start?token=` with `Sec-Fetch-Site: cross-site` → 200 step page plus `Set-Cookie sci2audio-<port>` → `GET /` → the start page is removed. A branch for the app window: `create_window(start_url)` loads the link directly.
3. **Job lifecycle and progress.** The page sends `POST /api/v1/jobs` → `start_job` → `JobBoard.start` (busy: 409) → thread `work(job)` → `job.report()` (version+1) → `job_events` polls every 0.1 s and yields `snapshot`, then `progress`*, then `end` → `EventSource` in `app.js follow()` → `told()` feeds the job card, the rail's shelf meter, and the `role=status` announcer. On an exception, `classify()` → `JobFailure(kind)` → `error.<kind>` string in the page's language.
4. **Read-along data flow.** Disk files `document.json` + `audio.json` (working folder) and `<Book>.readalong.json` + MP3/M4B (output folder) → `player.build_view` → `PlayerView` (chapters, blocks with `<span class="s" id="s{n}">`, chunks `[start, end, chapter, id]`) → `listen.html` plus the `player-data` JSON → `player.js`. In the player, `audio.currentTime + chapters[loaded].offset` gives the book time, `chunkAt()` binary-searches it, and `highlight()` adds `.now` and `aria-current` and scrolls with `reveal()`. Side arrows: `keep()` → `POST /position` every 5 s; N, Q and M → `POST /captures`; a notice box → `<img src=/api/v1/documents/{id}/figures/{block}/{n}>`.

## Surprising or easy-to-misunderstand things

- **The API routes, grouped** (`api.py`):

  | Method | Path under `/api/v1` | Purpose |
  |---|---|---|
  | POST | `/documents` | Upload a file (201) |
  | POST | `/documents/text` | Open pasted text |
  | GET | `/documents` | List documents |
  | GET, DELETE | `/documents/{id}` | One document; remove it (needs `?keep_audiobook=`) |
  | GET | `/documents/{id}/report` | The analysis report |
  | GET | `/documents/{id}/chapters` | The chapters, with their states |
  | GET | `/documents/{id}/files/{name}` | Script or report file |
  | GET | `/documents/{id}/audiobook/{name}` | MP3, M4B or read-along file (Range requests answer 206) |
  | POST | `/documents/{id}/book` | The whole book as one M4B or MP3: the file (200) or a build job (202) |
  | GET | `/documents/{id}/figures/{block}/{image}` | A figure image |
  | POST | `/documents/{id}/position` | Save the listening position (204) |
  | POST | `/documents/{id}/captures` | Add a capture |
  | PATCH, DELETE, PUT | `/documents/{id}/captures/{cid}` | Edit, remove or restore (sealed) a capture |
  | POST | `/documents/{id}/captures/{cid}/restore` | Undo a removal (within 10 min) |
  | DELETE | `/documents/{id}/chunks` | Free the speech cache |
  | POST | `/captures/export` | Save the captures into a typed folder |
  | POST | `/captures/save-as` | Save through the window's native dialog |
  | GET | `/captures/file` | Browser download of the captures |
  | GET | `/captures/markdown` | Text for Copy |
  | GET, PUT | `/settings` | Read or save settings |
  | GET, PUT | `/updates` | The update check |
  | PUT | `/player/speed` | Store the player speed in a cookie |
  | PUT | `/player/layout` | Store the figures pane's state and width, or the footnote strip's state and height, in a cookie |
  | PUT | `/player/skip-footnotes` | Store the Skip footnotes switch in a cookie |
  | POST | `/jobs` | Start a job |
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
  | `/documents/{id}` | Prepare | Step 1 "Check what will be read", step 2 "Choose a voice", step 3 "Make the audiobook", the inline making card, Remove |
  | `/jobs/{id}` | Job page | Progress of the other jobs: preview, voice download, whole-book build |
  | `/documents/{id}/listen` | Listen | Player dock, read-along text, a tabs panel (Changes, Chapters, Captures), Focus view (F), resume prompt |
  | `/documents/{id}/listen/chapters/{n}` | (JSON) | Hands a page the next chapter while the book is still being made |
  | `/captures` | Captures | All captures, filtered; exports for Obsidian (Markdown), RIS and CSV |
  | `/voice` | Voices | Voice packs, samples, the download with its consent box |
  | `/settings` | Settings | Appearance, language, defaults, announcements, keyboard shortcuts, sounds, update check |
  | `/privacy` | Privacy | What stays on this computer |
  | `/quit` | Quit | Browser mode only |
  | `/language`, `/appearance` | (redirects) | GET handlers that set a cookie and go back |

- **The token is not single-use.** It stays valid for the whole run. The WebView2 window even opens the start link a second time, after switching off SmartScreen (`window.py:297-317`).
- **The middleware order is reversed from what you read.** The middleware added *last* (`LocalOnly`) runs *first* (`server.py:133-136`).
- **The "Origin must be present" rule applies to cookie writes only.** A program using the Bearer token needs no Origin header (`security.py:190-195`). This is why browser forms are GET forms for the cookie settings (D-321).
- **Script jobs are not cancellable; audio, book and voice jobs are.** `JobKind.PREVIEW` blocks the board too, but closing the window never asks about a preview (`launch.py:247-250`).
- **Missed progress is not queued.** If the server is busy, the next event simply carries the latest state (`jobs.py:11-12`).
- **The listening position lives on disk, not in the browser.** The port changes every run, so the browser's storage would be empty each time (`player.py:207-214`). The position is stamped with the read-along file's hash, so a remade book does not inherit an old position.
- **Buttons are drawn disabled.** `app.js` enables each one once its click handler is attached (#350, #427; see `base.html:72-73`).
- **The CSP forbids inline styles.** That is why progress is shown with `<progress>` elements rather than width styles (`_making.html` comment), and why the self-test uses `run_js`, not `evaluate_js` (`window.py:342-343`).
- **"Marks" means two different things.** Captures of type `mark`, and the audiobook's own edits drawn on the text (`en.toml:405` comment).
- **On Linux there is no window.** `load_webview` returns None for any system outside {`darwin`, `win32`}, and the app falls back to browser mode with Quit and the idle stop (`window.py:55,145-155`).
- **Accessibility measures:**
  - A skip link (`base.html:15`) and `aria-current` in the rail.
  - `role="status"` message areas and `aria-live` for a growing book; sentence announcements only when switched on in Settings (D-300).
  - `:focus-visible` outlines, `forced-colors` rules, and `prefers-reduced-motion` (`app.css:123,321,933`; `player.js:131`).
  - `lang` marks on the document's own words (D-291).
  - Keyboard shortcuts that can be switched off, in a `<dialog>` (`base.html:84-112`).
  - The Atkinson Hyperlegible font.
  - axe-core checks in `tests/browser/test_axe.py`, and checkbox and switch targets 24 px high (commit da268b6).
- **Screenshots in the repo:**
  - 13 committed images in `docs/design/prototype/screens/`: `captures-anki-offline-dark.png`, `captures.png`, `desktop.png`, `failed.png`, `focus.png`, `library-firstrun-de.png`, `library.png`, `listen-1280.png`, `listen-dark.png`, `making.png`, `prepare.png`, `settings.png`, `voices.png`. Plus the app icon `packaging/icons/sci2audio.png`.
  - No images are committed in `tests/browser/` or `.github/`. `tests/browser/test_screens.py` creates them only when the `ui:screens` label triggers `.github/workflows/ui-screens.yml`: 1440×900 and 1280×800, in light English, dark English and light German, saved to `SCI2AUDIO_SCREENS`.
