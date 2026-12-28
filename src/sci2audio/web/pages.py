"""The browser interface (#77, #79): server-rendered pages over the JSON API.

Jinja2 with autoescape, one small script, no build step (D-101). The pages (D-244, D-293,
D-663): the library, each document's Prepare page with three steps (check, voice, make)
and its audiobook job inline (#391), Listen, the job page of the other jobs, the voices,
Settings and the privacy page. Every
string comes from the request's language table in `strings/<language>.toml` through `t()`
(D-256, D-288 to D-290); there is no page-wide language, each request gets its own.
"""

from __future__ import annotations

import json
import math
import os
import stat
import unicodedata
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.resources import files
from pathlib import Path, PurePath
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from sci2audio import __version__
from sci2audio.app import JobSettings, find_chapters, load_settings, shown_original
from sci2audio.app.audiobook import (
    AudiobookState,
    Bounds,
    ChapterStates,
    ChaptersTold,
    Heard,
    Listed,
    MadeBy,
    PlayerError,
    Position,
    made_by,
    readalong_agrees,
)
from sci2audio.app.choices import CHOICES_FILE, ChoiceFile
from sci2audio.app.chunks import cache_size
from sci2audio.app.claude import HOST as CLAUDE_HOST
from sci2audio.app.claude import KEY_VARIABLE
from sci2audio.app.cost import CHEAPER_MODEL, MODEL_NAMES, PRICES, PRICES_DATE
from sci2audio.app.personal import read_overrides, read_rules
from sci2audio.app.placing import place
from sci2audio.app.regenerate import Regeneration
from sci2audio.app.report import FALLBACK_LANGUAGE_WARNING, report_language
from sci2audio.app.sentences import SentenceMap
from sci2audio.app.settings import LETTER_PACES, MAX_SPEED, MIN_SPEED, SILENT_KINDS
from sci2audio.app.updates import RELEASES_URL, Outcome, release_page
from sci2audio.app.voice import primary_language
from sci2audio.core import CaptureType, Document
from sci2audio.extraction import DropReason
from sci2audio.textprep import (
    ACRONYM_FULL_USES,
    ACRONYM_SCOPES,
    DEFAULT_SWITCHED_OFF,
    FOOTNOTE_HINT_MAX,
    PAUSE_MARK,
    WORDING,
    Category,
    default_footnote_hint,
)
from sci2audio.textprep.acronyms import matching_entries
from sci2audio.voices import (
    DEFAULT_VOICE,
    DEFAULT_VOICES,
    ENGLISH,
    PACKS,
    available_voices,
    download_plan,
    installed_languages,
    missing_files,
    preview_text,
    qwen,
    qwen_setup,
    voice_pack,
)
from sci2audio.web.api import REDIRECTS, ai_key_view, plan_hosts
from sci2audio.web.audiobook import (
    Audiobook,
    Audiobooks,
    audiobooks_of,
    pack_of,
    regeneration_of,
)
from sci2audio.web.captures import CapturingOff, captures_or_off
from sci2audio.web.config import UPLOAD_LIMIT, app_log_file
from sci2audio.web.documents import StoredDocument, supported_suffixes
from sci2audio.web.figures import source_matches
from sci2audio.web.glossary import glossary_of, term_rows
from sci2audio.web.i18n import (
    ANNOUNCE_COOKIE,
    COOKIE,
    COOKIE_AGE,
    FIGURES_PANE_COOKIE,
    FOOTNOTE_STRIP_COOKIE,
    KEYS_COOKIE,
    LANGUAGES,
    PANE_MAX_SHARE,
    PLAYER_MAX_SPEED,
    PLAYER_MIN_SPEED,
    SCROLL_COOKIE,
    SILENT_CUE_COOKIE,
    SOUNDS_COOKIE,
    STRIP_MAX_SHARE,
    THEME_COOKIE,
    THEMES,
    Strings,
    announce_of,
    area_text,
    chosen_area,
    data_block,
    figures_pane_of,
    footnote_strip_of,
    forget_layout,
    keys_of,
    known_announce,
    known_keys,
    known_language,
    known_scroll,
    known_silent_cue,
    known_sounds,
    known_theme,
    local_path,
    player_speed_of,
    scroll_of,
    silent_cue_of,
    skip_notes_of,
    sounds_of,
    strings_of,
    theme_of,
)
from sci2audio.web.jobs import JobKind, JobRecord, JobState
from sci2audio.web.library import (
    OPENED,
    length_text,
    matches,
    position_age,
    read_about,
    read_opened,
    search_text,
    when,
    write_opened,
)
from sci2audio.web.markers import count_captures
from sci2audio.web.models import PREVIEW_LIMIT
from sci2audio.web.player import (
    ChangeView,
    PlayerView,
    chapter_data,
    continued_position,
    kept_position,
    load_document,
    placed_position,
    player_of,
)
from sci2audio.web.project import PROJECT, Shortened, read_project, shortened_names
from sci2audio.web.removal import with_chapter_record
from sci2audio.web.settings_diff import format_settings_changes
from sci2audio.web.state import Listening, ServerState, state_of
from sci2audio.web.tasks import plan_digest

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=str(files("sci2audio.web") / "templates"))

State = Annotated[ServerState, state_of]
Books = Annotated[Audiobooks, audiobooks_of]

EDITS_SHOWN = 500  # per category on the page; all of them are in report.md (D-248)
SPEED_STEP = 0.01  # any speed with two decimals (#651)


def hosts_shown(remote: Iterable[Any], s: Strings) -> list[str]:
    """The hosts the voice download talks to (`api.plan_hosts`), with the words for where
    they send it on in the page's language."""
    redirects = {text: host for host, text in REDIRECTS.items()}
    hosts = plan_hosts([file.url for file in remote])
    return [s(f"redirect.{redirects[host]}") if host in redirects else host for host in hosts]


def failure(s: Strings, error: Mapping[str, Any] | None) -> dict[str, str] | None:
    """A job's or the server's error in the page's language: the table's sentence for its
    kind, with the app's own words as details; an unknown kind shows those words alone
    (D-291)."""
    if not error:
        return None
    message = str(error.get("message", ""))
    reason = s.table.get(f"error.{error.get('error')}")
    if reason is None:
        return {"reason": message, "details": ""}
    return {"reason": reason, "details": message}


# the rail item each page marks as the current one (#387); other pages mark none
NAV_ITEMS = {
    "index.html": "library",
    "captures.html": "captures",
    "voice.html": "voices",
    "settings.html": "settings",
    "privacy.html": "privacy",
    "job.html": "job",
    "quit.html": "quit",
}


def progress_fraction(progress: Mapping[str, Any] | None) -> float | None:
    """How far a job is, 0 to 1, or None when it can't tell: the same rule as the job
    page's script (`fraction` in app.js), so the rail's meter and the page agree."""
    if not progress:
        return None
    pages = progress.get("pages")
    if progress.get("phase") == "reading" and pages:
        return min(1.0, (progress.get("page") or 0) / pages)
    total = progress.get("chunks_total")
    if total:
        return min(1.0, (progress.get("chunks_done") or 0) / total)
    total = progress.get("bytes_total")
    if total:
        return min(1.0, (progress.get("bytes_done") or 0) / total)
    if progress.get("phase") == "building" and progress.get("fraction") is not None:
        return min(1.0, float(progress["fraction"]))  # the whole-book file (#725)
    return None


def _shelf_job(state: ServerState, job: JobRecord, s: Strings) -> dict[str, Any]:
    """The running job as the rail's shelf item (#387): its title, a few words on how far
    it is, and its meter in percent (None while it can't tell)."""
    view = _job_view(state, job, s)
    progress = view.get("progress") or {}
    part = progress_fraction(progress)
    percent = None if part is None else int(100 * part)
    phase = progress.get("phase")
    words = s.table.get(f"phase.{phase}") if phase else None
    if words is None:
        words = s(f"job.state_{view['state']}")
    shelf_text = words if percent is None else s("shelf.made", phase=words, n=percent)
    return {**view, "percent": percent, "shelf_text": shelf_text}


def _page(
    request: Request,
    state: ServerState,
    s: Strings,
    name: str,
    status: int = 200,
    *,
    books: Audiobooks | None = None,
    **context: Any,
) -> HTMLResponse:
    """The page `name`; `books` are the request's audiobooks, if it asked for any."""
    current = state.board.current
    context.setdefault("running", None if current is None else _shelf_job(state, current, s))
    if "shelf" not in context:
        books = Audiobooks(state) if books is None else books
        context["shelf"] = _shelf(state, s, context.get("shelf_here"), CaptureCounts(), books)
    if "library_count" not in context:
        context["library_count"] = len(state.store.all()) + len(state.config.outside)
    query = request.url.query
    state.updates.poll()  # a server running for days checks again when a page is asked
    newer = state.updates.newer_version()
    context["update_notice"] = None if newer is None else (newer, release_page(newer))
    context.setdefault("nav", NAV_ITEMS.get(name))
    context.update(
        t=s,
        strings=s,
        size_text=s.size,
        script_strings=s.script_json,
        languages=LANGUAGES,
        here=local_path(request.url.path + (f"?{query}" if query else "")),
        theme=theme_of(request),
        keys=keys_of(request),  # the page-wide single keys, on unless switched off (#394)
        launched_as=state.config.launched_as,  # "browser": the rail's Quit item (#215)
    )
    state.language = s.language  # the app window asks before closing in it (#215)
    return templates.TemplateResponse(request, name, context, status_code=status)


def _shows_figures(found: Listening) -> bool:
    """A command-line job shows its figures only while the file `listen` was given is still
    the one its audiobook was made from (#580); the web's own documents always do (#293)."""
    return not found.outside or source_matches(found.source, found.document)


def _not_found(
    request: Request, state: ServerState, s: Strings, what: str, books: Audiobooks | None = None
) -> HTMLResponse:
    """The page saying `what` is not here; `books` are the request's audiobooks, if any."""
    return _page(request, state, s, "missing.html", 404, books=books, what=what)


# Removing a project deletes its audiobook files unless the person ticks "keep" (Colin,
# D-754): the box's state when it is drawn. The API has no default (D-751).
KEEP_AUDIOBOOK_DEFAULT = False


def _removal(
    document: StoredDocument, book: Audiobook, counted: CaptureCounts | None = None
) -> dict[str, Any]:
    """What removing the document takes away and what stays (D-359, D-751): the project
    folders' audiobook files counted as the box is drawn (sizes only; the hashes are
    checked when the button is pressed), and an audiobook made before #469 elsewhere.
    `book` is the document's audiobook in this request."""
    counted = CaptureCounts() if counted is None else counted
    # with the files a stopped job wrote, which only the chapter record names (#2467), as
    # this request's look read it
    project = with_chapter_record(read_project(document.folder, document.id), book.chapter_record)
    record = document.folder / PROJECT
    # a record that exists but can't be read: nothing is deleted, and the box says why (R4)
    unread = project is None and os.path.lexists(record)
    own = [] if project is None else project.folders()
    audiobooks = []
    for audiobook in [] if project is None else project.audiobooks:
        if _linked(audiobook.folder):  # never followed, so nothing in it goes (D-751)
            continue
        # a name recorded twice is one file; one of a size no record of it has is not as
        # sci2audio wrote it, so it stays (#2467)
        recorded = {(f.name, f.bytes) for f in audiobook.files}
        sizes = {name: _file_size(audiobook.folder / name) for name, _ in recorded}
        found = [
            size for name, size in sizes.items() if size is not None and (name, size) in recorded
        ]
        if found:
            audiobooks.append(
                {"folder": str(audiobook.folder), "files": len(found), "bytes": sum(found)}
            )
    folder = book.recorded_folder
    return {
        "bytes": document.folder_bytes,
        "audiobooks": audiobooks,
        "keep": KEEP_AUDIOBOOK_DEFAULT,
        # an audiobook made before #469, outside any project folder: it always stays
        "folder": None if folder is None or folder in own or unread else shown_path(str(folder)),
        "record_unread": str(record) if unread else None,
        "has_audio": book.record_file,
        # counted from the files as the box is drawn (D-728 ruling 3, ADR-008 2.1 item 4)
        "captures": counted(document.folder, document.id),
    }


def _linked(path: Path) -> bool:
    """A symbolic link or a Windows junction."""
    try:
        return path.is_symlink() or path.is_junction()
    except OSError:
        return False


def _file_size(path: Path) -> int | None:
    """The size of a regular file (no link), or None."""
    try:
        info = path.lstat()
    except OSError:
        return None
    return info.st_size if stat.S_ISREG(info.st_mode) else None


# --- the library and the rail's shelf (#389, D-664) -------------------------------------

SHELF_RECENT = 3  # recent documents on the shelf after Continue listening and the running job
CHIPS = {  # a document's state: its chip's look and icon (DESIGN.md "Chips"), never colour alone
    "making": ("making", "voices"),
    "analysing": ("making", "text"),
    "failed": ("failed", "alert"),
    "ready": ("ready", "check"),
    "partly": ("ready", "play"),
    "cli": ("ready", "check"),
    "analysed": ("idle", "text"),
    "new": ("idle", "open"),
}


@dataclass(frozen=True)
class _Now:
    """A document's audiobook as a library row or a shelf item shows it: its audiobook
    state, its length and how far it was heard (`got`), and the chapters left of a finished
    book that plays nothing (`left`)."""

    book: AudiobookState
    got: Heard | None
    left: tuple[int, int] | None = None
    made_with: str | None = None  # the version of what plays (`_made_with`)


def _now(books: Audiobooks, key: str, *, left: bool = True) -> _Now:
    """The audiobook of the document `key` for a row or a shelf item: its length only while
    it plays (`Audiobook.playing`), the position read with the stamps the object gives.
    With `left`, the chapters left of a finished book that plays nothing."""
    book = books(key)
    if book is None:  # removed since the store listed it
        return _Now(AudiobookState.NONE, None)
    shown = book.playing
    got = None
    if shown is not None:
        kept = kept_position(book.work, book.document, book.offered(shown.stamps))
        if shown.bounds is not None:  # by its chapter, as the Listen page places it (D-909)
            kept = placed_position(kept, shown.bounds, book.place)
        got = shown.heard(kept)
    return _Now(book.state, got, book.left if left else None, _made_with(book))


def _made_with(book: Audiobook) -> str | None:
    """The version that made what plays, as its record names it ("" for none); None while
    nothing plays, and for a book still growing whose records name no version: a
    command-line run keeps none, so "earlier" could be false for a run of this version
    (#2346). Asked of what `playing` already found, so no file is read for it."""
    current = book.plays
    if book.playing is None or current is None:
        return None
    if current.growing is not None and not current.record.made_with:
        return None
    return current.record.made_with


def _version_mark(s: Strings, made_with: str | None) -> str | None:
    """What a row or the document page says of the version that made the audiobook, where
    it is not the running one, older or newer (#2344 decisions 1 to 3); None for the same
    one and for nothing to say."""
    if made_with is None or made_by(made_with) is MadeBy.SAME:
        return None
    if not made_with:
        return s("listen.made_earlier")
    return s("listen.made_with", version=made_with)


def _percent(part: float | None) -> int | None:
    return None if part is None else int(100 * min(1.0, max(0.0, part)))


def _state_of(
    state: ServerState,
    document: StoredDocument,
    got: Heard | None = None,
    *,
    book: AudiobookState,
    chapters: tuple[int, int] | None = None,
) -> str:
    """The document's state for its chip, from the job board and its audiobook state
    (`book`): ready only while a finished book is whole, so neither a record whose files
    are gone (#1260) nor one that can't be read (#1529) is; partly made while some of its
    chapters are still there (`got`'s chapters while it grows, else `chapters`, #1304)."""
    current = state.board.current
    if current is not None and current.document == document.id:
        return "analysing" if current.kind is JobKind.SCRIPT else "making"
    latest = next(
        (
            job
            for job in state.board.all()
            if job.document == document.id and job.kind in (JobKind.SCRIPT, JobKind.AUDIO)
        ),
        None,
    )
    if latest is not None and latest.state is JobState.FAILED:
        return "failed"
    if book is AudiobookState.WHOLE:
        return "ready"
    if (got is not None and got.chapters is not None) or chapters is not None:
        return "partly"
    return "analysed" if document.report_file.is_file() else "new"


def _state_text(
    s: Strings, key: str, got: Heard | None, chapters: tuple[int, int] | None = None
) -> str:
    if chapters is None and got is not None:
        chapters = got.chapters
    if key == "partly" and chapters is not None:
        ready, planned = chapters
        return s("library.state_partly", done=ready, n=planned)
    return s(f"library.state_{key}")


def _last_opened(document: StoredDocument) -> float:
    """When the document was last opened, or added if it never was, as a sort key."""
    moment = read_opened(document.folder)
    if moment is not None:
        return moment.timestamp()
    try:
        return document.source.stat().st_mtime
    except OSError:
        return 0.0


def _when_text(s: Strings, moment: datetime | None) -> str:
    if moment is None:
        return ""
    kind, value = when(moment, datetime.now(UTC))
    return value if kind == "date" else s(f"library.when_{kind}", value=value)  # ISO (D-290)


def _length(s: Strings, got: Heard | None) -> str:
    if got is None or got.duration <= 0:
        return ""
    return length_text(got.duration, s("library.hours"), s("library.minutes"))


def _shelf_partly(s: Strings, key: str, got: Heard | None) -> dict[str, Any] | None:
    """The library row's "2 of 3 chapters ready" chip and the length of what plays, for a
    shelf item of a book that plays in part: the item leads to play, and the listener sees
    the book is partial before pressing it (#1834)."""
    if key != "partly" or got is None or got.chapters is None:
        return None
    return {"chip": CHIPS[key], "said": _state_text(s, key, got), "length": _length(s, got)}


def _meta(
    s: Strings,
    authors: tuple[str, ...],
    pages: int | None,
    got: Heard | None,
    mark: str | None = None,
) -> str:
    parts = []
    if authors:
        parts.append(", ".join(authors))
    if pages:
        parts.append(s("library.pages", n=pages))
    if length := _length(s, got):
        parts.append(length)
    if mark:
        parts.append(mark)
    return " · ".join(parts)


class CaptureCounts:
    """Each document's captures counted once for one page (#962): its library row, its
    removal box and its shelf item share one read of the file. Made anew for each request,
    so a page never shows counts older than its own."""

    def __init__(self) -> None:
        self._known: dict[tuple[Path, str], dict[str, Any]] = {}

    def __call__(self, work: Path, document_id: str) -> dict[str, Any]:
        key = (work, document_id)
        if key not in self._known:
            self._known[key] = count_captures(work, document_id)
        return self._known[key]


def _capture_flags(
    s: Strings, counted: CaptureCounts, work: Path, document_id: str
) -> dict[str, Any]:
    """A document's captures by type for the library's Captures column and the shelf's flag
    strip (#418): counted as the removal box counts them (`count_captures`), so listing the
    library only reads `captures.json`, or the v1.3 `markers.json` as the carry-over will map
    them, and never writes or carries over a file. `unread`: a file there it can't read."""
    counts = counted(work, document_id)
    kinds = [(kind, counts[kind]) for kind in CAPTURE_KINDS if counts[kind]]
    return {
        "kinds": kinds,
        "said": ", ".join(s(f"library.{kind}s", n=n) for kind, n in kinds),
        "unread": counts["unread"] is not None,
    }


def _library_row(
    state: ServerState,
    s: Strings,
    document: StoredDocument,
    now: _Now,
    counted: CaptureCounts,
) -> dict[str, Any]:
    """One document as a row of the library's table, its audiobook as `now` says."""
    about = read_about(document.folder)
    got, left = now.got, now.left
    key = _state_of(state, document, got, book=now.book, chapters=left)
    made = None
    if key in ("making", "analysing") and state.board.current is not None:
        made = _percent(progress_fraction(state.board.current.snapshot().get("progress")))
    return {
        "id": document.id,
        "title": about.title if about else document.name,
        "file": document.name,
        "find": search_text(
            about.title if about else document.name, about.authors if about else (), document.name
        ),
        "meta": _meta(
            s,
            about.authors if about else (),
            about.pages if about else None,
            got,
            _version_mark(s, now.made_with),
        ),
        "kind": document.source.suffix.removeprefix(".").lower(),
        "href": f"/documents/{document.id}/listen" if got else f"/documents/{document.id}",
        "state": key,
        "chip": CHIPS[key],
        "said": _state_text(s, key, got, left),
        "audio": got is not None,
        "listened": None if got is None else _percent(got.fraction),
        "made": made,
        "captures": _capture_flags(s, counted, document.folder, document.id),
        "opened": _when_text(s, read_opened(document.folder)),
        "document": document,
    }


def _outside_row(s: Strings, job: Any, counted: CaptureCounts, now: _Now) -> dict[str, Any]:
    """An audiobook the command line made (#154) as a row: read-only, no removal; its
    audiobook as `now` says, its length only while it plays. One that plays nothing,
    finished or stopped part-way, reads as a library row in that situation (#1260, #1304),
    and its title leads nowhere: the Listen page is the only page it has, and it would play
    nothing. That page is still the only one saying why nothing plays, so the row leads to
    it by a link of that name after its status (`why`, #1640). A record that can't be read
    keeps its link, as that state's own ruling (#1529) is still to come."""
    got = now.got
    gone = got is None and now.book is not AudiobookState.UNREADABLE
    key = ("partly" if now.left is not None else "analysed") if gone else "cli"
    return {
        "id": job.id,
        "title": job.name,
        "file": job.name,
        "find": search_text(job.name, (), job.name),
        "meta": " · ".join(
            part
            for part in (
                s("library.outside_meta", folder=str(job.folder)),
                _version_mark(s, now.made_with),
            )
            if part
        ),
        "kind": PurePath(job.name).suffix.removeprefix(".").lower(),
        "href": None if gone else f"/documents/{job.id}/listen",
        "why": f"/documents/{job.id}/listen" if gone else None,
        "state": key,
        "chip": CHIPS[key],
        "said": _state_text(s, key, got, now.left),
        "audio": got is not None,
        "listened": None if got is None else _percent(got.fraction),
        "made": None,
        "captures": _capture_flags(s, counted, job.work, job.document),
        "opened": "",
        "document": None,
    }


def _shelf(
    state: ServerState, s: Strings, here: str | None, counted: CaptureCounts, books: Audiobooks
) -> dict[str, Any]:
    """The rail's "Reading and recent" (#389, D-664): first "Continue listening", where the
    person last stopped in an audiobook; then (the running job is drawn on its own) up to
    SHELF_RECENT documents opened most recently. `here` is the document in view; `books`
    the request's audiobooks."""
    documents = state.store.all()
    places = [(d.folder, d.id, d.id) for d in documents]
    places += [(j.work, j.document, j.id) for j in state.config.outside]
    stored = {d.id: d for d in documents}
    titles = {d.id: (read_about(d.folder) or None) for d in documents}
    names = {d.id: d.name for d in documents} | {j.id: j.name for j in state.config.outside}

    def title(key: str) -> str:
        about = titles.get(key)
        return about.title if about else names[key]

    keep = None
    for work, document_key, key in sorted(places, key=lambda p: -position_age(p[0])):
        if not position_age(work):
            break
        now = _now(books, key, left=False)
        got = now.got
        part = None if got is None else got.fraction
        if got is not None and got.resume and got.time is not None and part is not None:
            # a command-line book's row says "From the command line" whatever plays (#1296)
            found = stored.get(key)
            shown_as = "cli" if found is None else _state_of(state, found, got, book=now.book)
            keep = {
                "id": key,
                "title": title(key),
                "href": f"/documents/{key}/listen#continue",
                "text": s("shelf.continue", time=clock(got.time)),
                "percent": _percent(part),
                "partly": _shelf_partly(s, shown_as, got),
                "current": key == here,
                "captures": _capture_flags(s, counted, work, document_key),
            }
            break

    running = state.board.current
    shown = {keep["id"] if keep else None, running.document if running else None}

    def opened_at(document: StoredDocument) -> float:
        try:
            return (document.folder / OPENED).stat().st_mtime
        except OSError:
            return 0.0

    recent = []
    for document in sorted(documents, key=opened_at, reverse=True):
        if len(recent) == SHELF_RECENT or not opened_at(document):
            break
        if document.id in shown:
            continue
        now = _now(books, document.id)
        got, left = now.got, now.left
        key = _state_of(state, document, got, book=now.book, chapters=left)
        part = None if got is None else got.fraction
        if got is not None:
            # the rounded number decides, as in the library's row: a few seconds of a long
            # audiobook are 0 %, and that reads "Not started" in both places (#1613)
            percent = _percent(part)
            text = s("library.listened", n=percent) if percent else s("library.not_started")
        else:
            text = _state_text(s, key, got, left)
        recent.append(
            {
                "id": document.id,
                "title": title(document.id),
                "href": f"/documents/{document.id}/listen" if got else f"/documents/{document.id}",
                "text": text,
                "percent": _percent(part) if got is not None else None,
                "partly": _shelf_partly(s, key, got),
                "current": document.id == here,
                "captures": _capture_flags(s, counted, document.folder, document.id),
            }
        )
    return {"continue": keep, "recent": recent}


def _busy_document(state: ServerState) -> str | None:
    """The document this server's running job works on, if any (D-362)."""
    current = state.board.current
    return None if current is None else current.document


# --- the start page --------------------------------------------------------------------


@router.get("/", response_class=HTMLResponse)
def index(request: Request, state: State, books: Books, q: str = "") -> HTMLResponse:
    s = strings_of(request)
    query = " ".join(q.split())[:200]  # the search (#416): every word in title, authors or file
    suffixes = supported_suffixes()
    # last opened first, as the "Opened" column says; the store's own order, by when each
    # file was added, made the column read as unsorted (#1514)
    # a document removed since the store listed it has no audiobook to ask: it is left out,
    # as the store leaves out one being removed
    found = sorted(state.store.all(), key=_last_opened, reverse=True)
    listed = [(document, book) for document in found if (book := books(document.id)) is not None]
    documents = [document for document, _ in listed]
    counted = CaptureCounts()
    rows = [
        _library_row(state, s, document, _now(books, document.id), counted)
        for document in documents
    ]
    rows += [_outside_row(s, job, counted, _now(books, job.id)) for job in state.config.outside]
    english = sum(f.size for f in download_plan().files if f.pack == ENGLISH)  # first run
    return _page(
        request,
        state,
        s,
        "index.html",
        documents=documents,
        rows=rows,
        query=query,
        shown={row["id"] for row in rows if matches(query, row["find"])},
        library_count=len(rows),
        removals={document.id: _removal(document, book, counted) for document, book in listed},
        shelf=_shelf(state, s, None, counted, books),
        busy_document=_busy_document(state),
        voice_size=s.size(english),
        voice_installed=not missing_files(state.config.models_dir),
        voice_partly=_missing_packs(state, s),
        types=", ".join(suffix.removeprefix(".").upper() for suffix in suffixes),
        accept=",".join(suffixes),
        limit=UPLOAD_LIMIT // (1024 * 1024),
        paste=".txt" in suffixes,  # pasted text is kept as a .txt file and read as text (#74)
    )


# --- the document page -----------------------------------------------------------------


@dataclass(frozen=True)
class EditRow:
    page: str
    chapter: str
    printed: str
    said: str
    status: str
    printed_is_text: bool  # the document's words, not the interface's
    said_is_text: bool
    decided: bool = False  # a model chose the reading this change comes from (#1660)


@dataclass(frozen=True)
class CategoryView:
    id: str
    label: str
    on: bool
    counts: str  # the counts that are not zero, in the page's words (#1513)
    rows: list[EditRow]
    total: int
    # what becomes of a kind read as a notice, drawn as three choices in place of the switch
    # (#2331): "notice", "silent" or "printed"; "" for every other kind
    choice: str = ""


def _said(edit: Mapping[str, Any], s: Strings) -> tuple[str, bool]:
    """What is read instead, and whether that is the document's text."""
    kind = edit.get("kind")
    if kind == "remove" or edit.get("status") == "skipped-silently":  # no notice (#2329)
        return s("check.said_removed"), False
    if kind == "pause" or edit.get("said") == PAUSE_MARK:
        return s("check.said_pause"), False
    if kind == "ask":
        return s("check.said_ask"), False
    if kind == "move":  # a footnote read at its mark (#213)
        return s("check.said_moved", page=_edit_page(edit.get("to") or {}) or "?"), False
    return str(edit.get("said", "")), True


def _status(edit: Mapping[str, Any], s: Strings) -> str:
    status = edit.get("status")
    if status == "accepted":
        return s("check.status_applied") if edit.get("spoken") else s("check.status_not_spoken")
    if status == "set-aside":
        won = edit.get("won_by") or {}
        return s("check.status_set_aside", step=won.get("step", "?"))
    if status == "kept-short":  # a defined term heard in full before (#1703)
        if edit.get("kept_short") == "audiobook":
            return s("check.status_kept_short_audiobook")
        return s("check.status_kept_short_chapter")
    if status == "skipped-silently":  # a notice kind left out with no notice (#2331)
        return s("check.status_skipped_silently")
    return s("check.status_switched_off")


def _edit_page(edit: Mapping[str, Any]) -> str:
    printed = edit.get("printed_page") or ""
    if printed:
        return str(printed)
    page = edit.get("page")
    return "" if page is None else str(page)


def _row(edit: Mapping[str, Any], chapters: Mapping[Any, Any], s: Strings) -> EditRow:
    original = edit.get("original")
    said, said_is_text = _said(edit, s)
    return EditRow(
        page=_edit_page(edit),
        chapter=str(chapters.get(edit.get("chapter"), "")),
        printed=shown_original(str(original)) if original else s("check.position"),
        said=said,
        status=_status(edit, s),
        printed_is_text=bool(original),
        said_is_text=said_is_text,
        decided=isinstance(edit.get("decided"), Mapping),
    )


def _inside(edit: Mapping[str, Any], row: Mapping[str, Any]) -> bool:
    try:
        return bool(
            edit.get("step") == row.get("step")
            and edit.get("block") == row.get("block")
            and row["start"] <= edit["start"]
            and edit["end"] <= row["end"]
        )
    except (KeyError, TypeError):
        return False


def _decided_as_printed(report: Mapping[str, Any] | None) -> list[dict[str, str]]:
    """The spots a model read otherwise than the rule and that show in no change of the
    check table, because the text is read as printed there (#1660): the report's chooser
    rows a model decided against the rule, less those a tagged change lies in."""
    chooser = (report or {}).get("chooser")
    rows = chooser.get("rows") if isinstance(chooser, Mapping) else None
    if not isinstance(rows, list):
        return []
    edits = [e for e in (report or {}).get("edits", []) if isinstance(e.get("decided"), Mapping)]
    found = []
    for row in rows:
        if not isinstance(row, Mapping) or row.get("by") != "ai":
            continue
        if row.get("chosen") == row.get("rule") or any(_inside(edit, row) for edit in edits):
            continue
        page = row.get("page")
        found.append(
            {
                "original": shown_original(str(row.get("original") or "")),
                "chosen": str(row.get("chosen") or ""),
                "page": "" if page is None else str(page),
            }
        )
    return found


def _counts(count: Mapping[str, Any], s: Strings) -> str:
    """A kind's counts that are not zero: four zeros beside every kind hid the few numbers
    that say something (#1513)."""
    applied, silent, not_spoken, set_aside, switched_off, kept_short = (
        int(count.get(key, 0))
        for key in (
            "applied",
            "skipped_silently",
            "not_spoken",
            "set_aside",
            "switched_off",
            "kept_short",
        )
    )
    parts = [
        s("check.count_applied", n=applied) if applied else "",
        s("check.count_skipped_silently", n=silent) if silent else "",
        s("check.count_kept_short", n=kept_short) if kept_short else "",
        s("check.count_not_spoken", n=not_spoken) if not_spoken else "",
        s("check.count_set_aside", n=set_aside) if set_aside else "",
        s("check.count_switched_off", n=switched_off) if switched_off else "",
    ]
    parts = [part for part in parts if part]
    return ", ".join(parts) or s("check.count_none")


def _fold_open(empty: Iterable[CategoryView]) -> bool:
    """Whether the fold of kinds without a change starts open: a kind the person switched
    away from its default, or skips silently (#2331), is never behind a closed line
    (#1513)."""
    usual_off = {str(category) for category in DEFAULT_SWITCHED_OFF}
    return any(view.on == (view.id in usual_off) or view.choice == "silent" for view in empty)


def _effects(
    edits: list[dict[str, Any]], chapters: list[dict[str, Any]], s: Strings
) -> list[dict[str, Any]]:
    """One example per effect. Only accepted edits marked spoken contribute to heard."""
    titles = {c.get("index"): c.get("title", "") for c in chapters}
    groups: dict[str, dict[str, Any]] = {}
    for edit in edits:
        category = edit.get("category")
        if not _audible(edit):
            label = s("check.inactive")
        elif edit.get("kind") == "remove":
            label = s("check.omitted")
        elif category in SILENT_KINDS and edit.get("kind") == "replace":
            label = s("check.announced")
        else:
            label = s("check.reworded")
        if label not in groups:
            groups[label] = {
                "label": label,
                "count": 0,
                "category": category,
                "example": _row(edit, titles, s),
                "active": _audible(edit),
            }
        groups[label]["count"] += 1
    return list(groups.values())


def _audible(edit: Mapping[str, Any]) -> bool:
    return edit.get("status") == "accepted" and bool(edit.get("spoken"))


def _categories(
    report: Mapping[str, Any] | None,
    switched_off: Iterable[str],
    skipped_silently: Iterable[str],
    s: Strings,
) -> list[CategoryView]:
    off, silent = set(switched_off), set(skipped_silently)
    counts = (report or {}).get("counts", {})
    chapters = {c.get("index"): c.get("title", "") for c in (report or {}).get("chapters", [])}
    edits = (report or {}).get("edits", [])
    views = []
    for category in Category:
        mine = [edit for edit in edits if edit.get("category") == str(category)]
        rows = [_row(edit, chapters, s) for edit in mine[:EDITS_SHOWN]]
        count = counts.get(str(category), {})
        label = s.table.get(f"category.{category}", category.label)
        choice = ""
        if category in SILENT_KINDS:
            # its name without "skipped with a short notice", which is one choice of three
            label = s(f"category_silent.{category}")
            choice = "printed" if category in off else "silent" if category in silent else "notice"
        views.append(
            CategoryView(
                id=str(category),
                label=label,
                on=str(category) not in off,
                counts=_counts(count, s),
                rows=rows,
                total=len(mine),
                choice=choice,
            )
        )
    return views


def _report(document: StoredDocument) -> dict[str, Any] | None:
    try:
        report = json.loads(document.report_file.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    return report if isinstance(report, dict) else None


def _last_script_job(state: ServerState, document_id: str) -> JobRecord | None:
    return next(
        (
            job
            for job in state.board.all()
            if job.kind is JobKind.SCRIPT and job.document == document_id
        ),
        None,
    )


def _voice_options(chosen: str, s: Strings) -> list[dict[str, Any]]:
    default = DEFAULT_VOICE
    defaults = set(DEFAULT_VOICES.values())
    ordered = sorted(
        available_voices(),
        key=lambda v: (v.id != default, v.id not in defaults, v.language, v.name),
    )
    options = []
    for voice in ordered:
        key = "voice.accent_female" if voice.gender == "female" else "voice.accent_male"
        label = s(key, name=voice.name, accent=s(f"accent.{voice.language}"))
        if voice.id == default:
            label = f"{label} {s('voice.default')}"
        elif voice.id in defaults:
            label = f"{label} {s('voice.default_for', language=s(f'pack.{voice_pack(voice.id)}'))}"
        options.append(
            {
                "id": voice.id,
                "label": label,
                "selected": voice.id == chosen,
                "language": voice.language,
            }
        )
    return options


def _packs() -> set[str]:
    """The voice packs the download has files for."""
    return {f.pack for f in download_plan().files}


def _installed(state: ServerState) -> tuple[str, ...]:
    """The voice packs whose files are all installed (D-468)."""
    return installed_languages(state.config.models_dir, missing_files)


def _missing_packs(state: ServerState, s: Strings) -> str:
    """The languages whose voices are not installed, for a note when some others are
    ("" when every pack or none is installed)."""
    there = _installed(state)
    if not there:
        return ""
    packs = _packs()
    return ", ".join(
        s(f"pack.{language}") for language in PACKS if language in packs and language not in there
    )


def _language_note(report: Mapping[str, Any] | None, s: Strings) -> str | None:
    """The text's language and where it came from (D-499), or None for a report that
    doesn't say (made before v1.1)."""
    language = report_language(report)
    primary = primary_language(language)
    name = s(f"pack.{primary}") if primary in PACKS else language
    notes = {
        "setting": lambda: s("voice.text_language_setting", language=name),
        "file": lambda: s("voice.text_language_file", language=name),
        "text": lambda: s("voice.text_language_text", language=name),
        "fallback": lambda: s("voice.text_language_fallback", language=name),
    }
    note = notes.get(str((report or {}).get("language_source")))
    return note() if note else None


def _language_unsure(report: Mapping[str, Any] | None) -> bool:
    """Whether the text did not tell its language and English was assumed (D-495)."""
    return str((report or {}).get("language_source")) == "fallback"


def _warnings(report: Mapping[str, Any] | None) -> list[str]:
    """The report's warnings the page shows as they are. The one about a language the text
    did not tell names the command line; the page says it in its own words, beside its own
    control (#1511)."""
    warnings = (report or {}).get("warnings") or ()
    return [str(warning) for warning in warnings if warning != FALLBACK_LANGUAGE_WARNING]


def _language_options(chosen: str, s: Strings) -> list[dict[str, Any]]:
    """The choices for the text's language (#212, D-521, D-522): automatic, then each
    language sci2audio reads; a tag the report was made with that is none of these (from the
    config file or the command line) is offered too, chosen, so nothing changes unseen."""
    options = [{"value": "", "label": s("check.language_auto")}]
    options += [{"value": code, "label": s(f"pack.{code}")} for code in PACKS]
    if chosen not in {option["value"] for option in options}:
        options.append({"value": chosen, "label": s("check.language_other", language=chosen)})
    return [{**option, "selected": option["value"] == chosen} for option in options]


# --- the paper header and the side column, shared by Prepare and Listen (#391) ----------


def _language_meta(report: Mapping[str, Any] | None, s: Strings) -> str | None:
    """The text's language and where it came from, short, for the paper header (D-499)."""
    primary = primary_language(report_language(report))
    name = s(f"pack.{primary}") if primary in PACKS else report_language(report)
    notes = {
        "setting": lambda: s("paper.language_setting", language=name),
        "file": lambda: s("paper.language_file", language=name),
        "text": lambda: s("paper.language_text", language=name),
        "fallback": lambda: s("paper.language_fallback", language=name),
    }
    note = notes.get(str((report or {}).get("language_source")))
    return note() if note else None


def paper_head(
    s: Strings,
    *,
    key: str,
    name: str,
    about: Any,
    report: Mapping[str, Any] | None,
    got: Heard | Listed | None,
    has_audio: bool,
    prepare: bool,
    mark: str | None = None,
) -> dict[str, Any]:
    """The header of a document's pages (#391, DESIGN.md "Paper header"): its title, a
    meta line (authors, pages, the text's language, the audiobook's length, and `mark`, the
    version that made it where that is another, #2346) and the tabs Prepare and Listen;
    Listen is a link only when there is an audiobook."""
    meta = []
    if about is not None and about.authors:
        meta.append(", ".join(about.authors))
    if about is not None and about.pages:
        meta.append(s("library.pages", n=about.pages))
    language = _language_meta(report, s)
    if language:
        meta.append(language)
    if got is not None and got.duration > 0:
        length = length_text(got.duration, s("library.hours"), s("library.minutes"))
        meta.append(s("paper.audio", length=length))
    if mark:
        meta.append(mark)
    return {
        "id": key,
        "title": about.title if about is not None else name,
        "titled": about is not None,  # the file's own words: in the text's language
        "meta": meta,
        "listen": has_audio,
        "prepare": prepare,  # a command-line audiobook has no Prepare page (#154)
    }


# --- the document page as Prepare, with its audiobook job inline (#391) ------------------


def _latest_audio(state: ServerState, document_id: str) -> JobRecord | None:
    """The newest audio job of this server run for the document, running or ended."""
    return next(
        (
            job
            for job in state.board.all()
            if job.kind is JobKind.AUDIO and job.document == document_id
        ),
        None,
    )


def _stopped_in(progress: Mapping[str, Any]) -> tuple[str, int]:
    """Where an audio job stood when it ended (D-695): ("writing", n) once every chapter
    was spoken, ("chapter", n) in its n-th chapter, ("before", 0) before the first chunk.
    The last progress names the last finished chunk; when that chunk ended its chapter,
    the job was in the next one once that chapter was playable, and before that still in it
    (#1060), as the running card counts it (`_chapter_now`): its files were not in place."""
    phase = progress.get("phase")
    chapters = int(progress.get("chapters") or 0)
    if phase in ("encoding", "done"):
        return "writing", chapters
    number = int(progress.get("chapter_number") or 0)
    if phase != "speaking" or not number:
        return "before", 0
    if progress.get("chapter_done"):
        if number >= chapters:
            return "writing", chapters
        if progress.get("chapter") not in (progress.get("playable") or ()):
            return "chapter", number
        return "chapter", number + 1
    return "chapter", number


def _phase_words(s: Strings, phase: Any) -> str:
    words = s.table.get(f"phase.{phase}") if phase else None
    return (words[:1].upper() + words[1:]) if words else s("job.state_running")


def _chapter_now(progress: Mapping[str, Any]) -> tuple[int, float, bool]:
    """The running job's current chapter, counted from 1 (0 before the first chunk, one past
    the last once every chapter is written), how far it is (0 to 1), and whether its files are
    being written (#1054). The last chunk's event of a chapter comes before its files are
    written, which for a long chapter takes minutes: until the chapter is playable it is the
    current one, at its end, and the next one has not begun."""
    phase = progress.get("phase")
    chapters = int(progress.get("chapters") or 0)
    if phase in ("encoding", "done"):
        return chapters + 1, 0.0, False
    number = int(progress.get("chapter_number") or 0)
    if phase != "speaking" or not number:
        return 0, 0.0, False
    if progress.get("chapter_done"):
        if progress.get("chapter") not in (progress.get("playable") or ()):
            return number, 1.0, True
        return number + 1, 0.0, False  # one past the last: every chapter is written
    total = int(progress.get("chapter_chunks_total") or 0)
    done = int(progress.get("chapter_chunks_done") or 0)
    return number, (min(1.0, done / total) if total else 0.0), False


def _running_lines(s: Strings, progress: Mapping[str, Any]) -> dict[str, Any]:
    """The running card's words, drawn as the script draws them (`cardShown` in app.js)."""
    phase = progress.get("phase")
    chapters = int(progress.get("chapters") or 0)
    current, part, saving = _chapter_now(progress)
    in_chapter = phase == "speaking" and 1 <= current <= chapters
    if saving:
        head = s("making.saving", n=current, total=chapters)
    elif in_chapter:
        head = s("making.speaking", n=current, total=chapters)
    else:
        head = _phase_words(s, phase)
    chapter_part = int(100 * part)
    chapter_line = (
        s("making.chapter_part", n=current, total=chapters, part=s("js.percent", n=chapter_part))
        if in_chapter
        else ""
    )
    whole = progress_fraction(progress)
    left = []
    if whole is not None:
        left.append(s("js.percent", n=int(100 * whole)))
    if phase == "speaking":
        seconds = progress.get("seconds_left")
        if seconds is None:
            left.append(s("js.measuring"))
        else:
            left.append(s("js.minutes_left", n=max(1, math.ceil(seconds / 60))))
    total = int(progress.get("chunks_total") or 0)
    done = int(progress.get("chunks_done") or 0)
    return {
        "ai": _ai_running(s, progress.get("ai")),
        "head": head,
        "left": " · ".join(left),
        "percent": None if whole is None else int(100 * whole),
        "sentences": s("js.sentences", done=done, n=total) if total else "",
        "chapter_line": chapter_line,
        "segments": _segments(chapters, current),
        "chapter_part": chapter_part,
    }


# why the chooser stopped asking, as the strings `ai.stopped_<name>` say it: `Spending.stopped`
# with its hyphen as an underscore; any other value reads as "error"
AI_STOPS = (
    "limit",
    "no_limit",
    "no_key",
    "cancelled",
    "key",
    "model",
    "billing",
    "rate",
    "network",
    "error",
)


@dataclass(frozen=True)
class _Spent:
    """The chooser's figures (`Spending` as the job's progress carries it) the cards show."""

    spots: int
    to_ask: int
    decided: int
    tokens: int
    cost: float
    limit: float | None
    stopped: str
    prices_date: str


def _spent(ai: Any) -> _Spent | None:
    """The figures of a job's `ai` value; None for a job without the chooser, or a value
    that is not as the audio job writes it (a card never fails for it)."""
    if not isinstance(ai, Mapping) or not isinstance(ai.get("usage"), Mapping):
        return None
    found = [ai.get(name) for name in ("spots", "to_ask", "decided")]
    found += [ai["usage"].get(name) for name in ("input", "output", "cache_read", "cache_write")]
    counts = [n for n in found if isinstance(n, int) and not isinstance(n, bool) and n >= 0]
    if len(counts) != len(found):
        return None
    limit = ai.get("limit")
    return _Spent(
        spots=counts[0],
        to_ask=counts[1],
        decided=counts[2],
        tokens=sum(counts[3:]),
        cost=_amount(ai.get("cost")),
        limit=None if limit is None else _amount(limit),
        stopped=str(ai.get("stopped") or ""),
        prices_date=str(ai.get("prices_date") or ""),
    )


def _ai_stopped(s: Strings, spent: _Spent, line: str) -> str:
    """`line` with why the chooser stopped and how many spots that left to the rules."""
    if not spent.stopped:
        return line
    name = spent.stopped.replace("-", "_")
    why = s.table[f"ai.stopped_{name if name in AI_STOPS else 'error'}"]
    left = spent.to_ask - spent.decided
    return s("ai.stopped", line=line, why=s("ai.left", why=why, n=left) if left > 0 else why)


def _ai_running(s: Strings, ai: Any) -> str:
    """The running card's line on the AI chooser, drawn as the script draws it (`aiLine` in
    app.js): "" without figures (#1660)."""
    spent = _spent(ai)
    if spent is None:
        return ""
    amount = _about(s, spent.cost)
    if spent.limit is not None:
        amount = s("ai.of", amount=amount, limit=_dollars(s, spent.limit))
    line = s(
        "ai.running", decided=spent.decided, n=spent.to_ask, tokens=spent.tokens, amount=amount
    )
    return _ai_stopped(s, spent, line)


def _ai_done(s: Strings, ai: Any) -> str:
    """What a done, paused or failed card says of the AI chooser: what was decided and what
    it cost, an estimate by the prices of their date; "" for a job without it (#1660)."""
    spent = _spent(ai)
    if spent is None:
        return ""
    if not spent.to_ask:
        return s("ai.done_stored", n=spent.spots) if spent.spots else s("ai.done_none")
    amount = _about(s, spent.cost) if spent.cost else _dollars(s, 0.0)
    amount = s("ai.estimate", amount=amount, date=spent.prices_date)
    line = s(
        "ai.running", decided=spent.decided, n=spent.to_ask, tokens=spent.tokens, amount=amount
    )
    return _ai_stopped(s, spent, line)


def _segments(chapters: int, current: int) -> list[str]:
    """One segment per chapter: done before `current`, now at it (counted from 1)."""
    return [
        "done" if n < current else ("now" if n == current else "") for n in range(1, chapters + 1)
    ]


# How long Cancel waits for the job to stop before it gives up and deletes nothing (#433)
STOP_WAIT_MS = 120_000


def making_card(
    state: ServerState, s: Strings, job: JobRecord, document: StoredDocument
) -> dict[str, Any]:
    """The audiobook job as the card at the top of Prepare (#391, DESIGN.md "Job inline"):
    running, paused (Pause is today's cancel; the spoken sentences stay in the cache),
    failed or done. What it says is kept is read from the job's last progress (D-695) and
    the speech cache as it is now: a freed cache keeps nothing."""
    view = _job_view(state, job, s)
    progress = view.get("progress") or {}
    cache = document.speech_cache_bytes
    error = view.get("error") or {}
    failure = job.failure
    if error.get("error") == "settings-changed" and failure is not None and failure.compared:
        changed_lines = format_settings_changes(failure.compared[0], failure.compared[1], s)
    else:
        changed_lines = list(error.get("changes") or [])
    card: dict[str, Any] = {
        "job": view,
        "state": view["state"],
        "cache": cache,
        "cache_text": s.size(cache),
        "exists": error.get("error") == "output-exists",
        # made under other settings than the project's chapters (#726): the person chooses
        # between keeping those settings and replacing every chapter (D-909)
        "changed": error.get("error") == "settings-changed",
        "changes": changed_lines,
        "stop_wait": STOP_WAIT_MS,
        "voice_load": False,
        "resume": False,  # the again button reads Resume: a paused job
        # a Regenerate whose chapters this version can't find (#2396) ends the same way
        # each time: the person makes the audiobook anew from the step below
        "again": error.get("error") != "chapters-differ",
        # a chapter of it can be listened to (#723, #724)
        "playable": bool(progress.get("playable")),
        # the card's heading says its state; "Making" stayed above a finished book (#1513)
        "heading": s("making.title_stopped"),
    }
    if view["state"] == "running":
        card.update(_running_lines(s, progress), heading=s("making.title"))
        return card
    card["ai"] = _ai_done(s, progress.get("ai"))
    where, number = _stopped_in(progress)
    chapters = int(progress.get("chapters") or 0)
    done = int(progress.get("chunks_done") or 0)
    total = int(progress.get("chunks_total") or 0)
    if view["state"] == "cancelled":
        if not cache and where == "before":
            # paused before the first sentence: nothing was spoken, nothing was freed
            card.update(
                title=s("making.paused"), kept=s("making.kept_none"), segments=[], resume=True
            )
            card.update(heading=s("making.title_paused"))
        elif not cache:
            card.update(title=s("making.cancelled"), kept="", segments=[])
        else:
            title = s("making.paused_at", n=number) if where == "chapter" else s("making.paused")
            kept = s("making.kept_sentences", done=done, n=total) if total else ""
            card.update(title=title, kept=kept, segments=_segments(chapters, number), resume=True)
            card.update(heading=s("making.title_paused"))
    elif view["state"] == "failed" and not card["exists"] and not card["changed"]:
        titles = {
            "chapter": lambda: s("making.failed_in", n=number),
            "writing": lambda: s("making.failed_writing"),
            "before": lambda: s("making.failed_before"),
        }
        if not cache:
            kept = s("job.cache_freed") if where != "before" else s("making.kept_none")
        elif where == "writing":
            kept = s("making.kept_all")
        elif where == "chapter" and number > 1:
            kept = s("making.kept_chapters", n=number - 1)
        elif where == "chapter":
            kept = s("making.kept_some")
        else:
            kept = s("making.kept_none")
        card.update(
            voice_load=bool(where == "before" and failure and failure.voice_load),
            title=titles[where](),
            kept=kept if card["again"] else "",
            segments=_segments(chapters, chapters + 1 if where == "writing" else number),
        )
    elif view["state"] == "done":
        folder = view["files"][0]["folder"] if view["files"] else ""
        card.update(
            heading=s("job.done_title"),
            cover=_cover_dropped(s, progress.get("cover_dropped")),
            skipped=progress.get("skipped", []),
            stayed=list(progress.get("stayed") or []),
            left=list(progress.get("left") or []),
            folder=folder,
            renamed=_renamed(document, _report(document), Path(folder), view["files"])
            if folder
            else Shortened(),
        )
    return card


# why the book's own cover is not in the audiobook (#1397), as the done event names it
COVER_DROPPED = frozenset(DropReason)


def _cover_dropped(s: Strings, reason: Any) -> str:
    """The done card's line on a cover the book declares and the audiobook goes without;
    empty when there is none, or when the event names a reason it does not know."""
    return s(f"job.cover_{reason}") if reason in COVER_DROPPED else ""


def _renamed(
    document: StoredDocument,
    report: Mapping[str, Any] | None,
    folder: Path | None = None,
    files: Iterable[Mapping[str, Any]] = (),
) -> Shortened:
    """The audiobook names the disk refused, so they were made shorter (#1040): those of
    `folder` and `files` (a finished job's), else of the project's newest audiobook folder
    still there and the files recorded in it that are still there, as the next run shows
    them. Worked out from the names each time, never kept."""
    project = read_project(document.folder, document.id)
    names = [str(f.get("name") or "") for f in files]
    if folder is None:
        kept = [] if project is None else project.audiobooks
        # `os.path.isdir`, not `Path.is_dir`: a folder that can't be read is not a fault
        # of the page (#1638), and its names are not shown while it can't
        kept = [a for a in kept if not _linked(a.folder) and os.path.isdir(a.folder)]
        if not kept:
            return Shortened()
        folder = kept[-1].folder
        names = [f.name for f in kept[-1].files if _file_size(folder / f.name) is not None]
    own = project is not None and folder in project.folders()
    about = read_about(document.folder)
    title = about.title if about is not None else PurePath(document.name).stem
    chapters = (report or {}).get("chapters", [])
    titles = [str(c.get("title") or "") for c in chapters if isinstance(c, Mapping)]
    return shortened_names(project.name if own and project else None, folder, title, titles, names)


def _side(
    s: Strings, document: StoredDocument, about: Any, report: Mapping[str, Any] | None
) -> dict[str, Any]:
    """The side column's "This document" (#391): file, pages, sentences, changes and the
    analysis files."""
    chapters = (report or {}).get("chapters", [])
    files = {}
    for path in document.analysis_files():
        files["script" if path.name.endswith(".script.txt") else path.suffix[1:]] = path.name
    return {
        "file": document.name,
        "pages": about.pages if about is not None else None,
        "sentences": sum(int(c.get("utterances") or 0) for c in chapters) if report else None,
        "changes": len((report or {}).get("edits", [])) if report else None,
        "files": files,
    }


@router.get("/documents/{document_id}", response_class=HTMLResponse)
def document(request: Request, state: State, books: Books, document_id: str) -> HTMLResponse:
    s = strings_of(request)
    found = state.store.get(document_id)
    book = None if found is None else books(found.id)
    if found is None or book is None:
        return _not_found(request, state, s, s("common.not_found_document", id=document_id), books)
    write_opened(found.folder, datetime.now(UTC))
    return _prepare(request, state, s, found, book, _latest_audio(state, found.id), books)


def _prepare(
    request: Request,
    state: State,
    s: Strings,
    found: StoredDocument,
    book: Audiobook,
    job: JobRecord | None,
    books: Audiobooks,
    **extra: Any,
) -> HTMLResponse:
    """The Prepare page of `found`, its audiobook `book`, with `job` (an audio job of it) as
    its card; `books` are the request's audiobooks."""
    saved = books.settings
    report = _report(found)
    # the controls start from what the report on screen was made with (D-245, D-246)
    report_settings = (report or {}).get("settings") or {}
    switched_off = report_settings.get(
        "switched_off", sorted(str(c) for c in saved.switched_off or DEFAULT_SWITCHED_OFF)
    )
    # a report that names none skipped none, whatever is saved now (#2329, #2331)
    skipped_silently = sorted(
        (str(c) for c in saved.skipped_silently)
        if report is None
        else report_settings.get("skipped_silently", [])
    )
    chapters = (report or {}).get("chapters", [])
    edits = (report or {}).get("edits", [])
    spoken = sum(_audible(e) for e in edits)
    current = state.board.current
    analysing = (
        current is not None and current.kind is JobKind.SCRIPT and current.document == found.id
    )
    last = _last_script_job(state, found.id)
    failed = (
        failure(s, last.snapshot()["error"])
        if last is not None and last.state is JobState.FAILED and not analysing
        else None
    )
    # the voice a job on this text speaks with (D-469), asked of the source the jobs use
    # (#1554) for the language the jobs read (#1663), so the page and the job cannot choose
    # apart
    chosen_voice = state.kept.source().voice_for(saved.voice, report_language(report))
    installed = _installed(state)
    about = read_about(found.folder)
    got, states = book.playing, _states_shown(book)
    # the language the report was made with ("" = automatic); a job made from this page
    # uses it, and it is not remembered for other documents (#212, D-521)
    language = str(report_settings.get("language", saved.language) or "")
    ordered, chosen = _chapter_order(chapters, report_settings.get("chapters"))
    made = _made_chapters(state, states, chapters, book)
    card = None if job is None else making_card(state, s, job, found)
    if card is not None and card["state"] == "done" and (book.plays is None or book.plays.kept):
        # the audiobook the job made is no longer there to listen to or save (#1638), or
        # some chapter's files of it are gone (#1296): the page reads as it does in the
        # next run of sci2audio, which has no card either
        card = None
    kinds = _categories(report, switched_off, skipped_silently, s)
    # the switch shows only while a plugin is loaded (#688, ruled at triage); like the
    # language it starts from this document's report and is never saved (D-521). With no
    # plugin loaded the page and its jobs leave it out and read as before
    loaded = bool(getattr(state.runner.steps, "plugins", ()))
    plugins = report_settings.get("plugins") is not False
    made_with_ai = _ai_choice(report_settings.get("ai"), report_settings.get("ai_model"))
    saved_ai = _ai_choice(saved.ai, saved.ai_model)
    full_uses, scope = _acronym_choice(report_settings if report else None, saved)
    shown: dict[str, Any] = {
        "switched_off": sorted(switched_off),
        # named only when there are some, as the records name them (#2329)
        **({"skipped_silently": skipped_silently} if skipped_silently else {}),
        "chapters": chosen,
        "language": language,
        # named only when not the defaults, as the records name them (#1703, #1706)
        **(
            {"acronym_full_uses": full_uses, "acronym_scope": scope}
            if (full_uses, scope) != (_DEFAULTS.acronym_full_uses, _DEFAULTS.acronym_scope)
            else {}
        ),
        **({"plugins": plugins} if loaded else {}),
        **made_with_ai,
    }
    return _page(
        request,
        state,
        s,
        "document.html",
        shelf_here=found.id,
        document=found,
        head=paper_head(
            s,
            key=found.id,
            name=found.name,
            about=about,
            report=report,
            got=got,
            # the job's chapters are listened to as they are made (#724): the record of the
            # audiobook comes only at its end (#1054). `got` is the book the Listen page
            # plays, a growing one too, so the chapters a paused, failed or earlier run left
            # on disk open the tab when no job of this run says so (#1059)
            # ... and a finished book whose chapter files were deleted keeps its record but
            # plays nothing, so the tab is a link only when the Listen page plays (#1069)
            # and one with some chapter files gone leads to the Listen page, which lists the
            # chapters made and offers those again; with none to offer it reads as before (#1244)
            has_audio=got is not None
            or bool(made and made["missing"])
            or bool(card and card["playable"] and card["state"] == "running"),
            prepare=True,
            # Listen says it in its marks note, so only this page passes it (#2346)
            mark=_version_mark(s, _made_with(book)),
        ),
        side=_side(s, found, about, report),
        card=card,
        # on the card once it is done, else under the folder field while the names differ
        renamed=None if card and card["state"] == "done" else _renamed(found, report),
        report=report,
        text_language=report_language(report),
        language_note=_language_note(report, s),
        language_unsure=_language_unsure(report),
        warnings=_warnings(report),
        language_options=_language_options(language, s),
        plugin_switch=loaded,
        without_plugins=loaded and not plugins,
        analysing=analysing,
        analysis_job=current.id if analysing and current is not None else None,
        failed=failed,
        categories=[view for view in kinds if view.total],
        kinds_empty=[view for view in kinds if not view.total],
        ai_decided=_decided_as_printed(report),
        kinds_empty_open=_fold_open(view for view in kinds if not view.total),
        personal_list=_personal_list(state, found, book),
        acronyms=_acronyms(s, found, chapters, full_uses, scope) if report else None,
        chapters=chapters,
        ordered_chapters=ordered,
        chosen_chapters=len(shown["chapters"]),
        made=made,
        edit_count=len(edits),
        heard=spoken,
        effects=_effects(edits, chapters, s),
        shown=json.dumps(shown),
        # the saved switch and model are choices the report is compared with, like the
        # controls of step 1 (#1659); left out while neither side has the chooser on, so
        # the page is then as it was before the chooser
        saved_ai=json.dumps({"ai": False, **saved_ai}) if saved_ai or made_with_ai else None,
        ai=_ai_cost(state, s, found, report) if made_with_ai else None,
        voices=_voice_options(chosen_voice, s),
        german_choices=(
            primary_language(report_language(report)) == "de"
            and "de" in installed
            and any(v.id == "qwen_f1" for v in available_voices())
        ),
        voice_installed=bool(installed),  # some voice: the preview works
        # the voice a job on this text uses (D-469) has its files: making can start (D-468)
        job_voice_installed=voice_pack(chosen_voice) in installed,
        voice_partly=_missing_packs(state, s),
        speed=_speed_field(s, saved.speed, MIN_SPEED, MAX_SPEED, "voice.speed_value"),
        letter_paces=[
            {
                "id": pace,
                "label": s(f"voice.letter_pace_{pace}"),
                "selected": pace == saved.letter_pace,
            }
            for pace in LETTER_PACES
        ],
        preview_limit=PREVIEW_LIMIT,
        preview_text=preview_text(_voice_language(chosen_voice)),
        preview_text_language=primary_language(_voice_language(chosen_voice)),
        preview_texts={primary: preview_text(primary) for primary in DEFAULT_VOICES},
        output_folder=str(saved.output_folder or state.config.output_folder),
        subtitles=saved.subtitles,
        removal=_removal(found, book),
        folder_lost=_folder_lost(s, book),
        regenerate=_regenerate(state, s, book, books),
        busy=_busy_document(state) == found.id,
        books=books,
        **extra,
    )


# --- making an audiobook again in place (#2351, #2344) --------------------------------------


def _regenerate(
    state: ServerState, s: Strings, book: Audiobook, books: Audiobooks
) -> dict[str, Any] | None:
    """What the Prepare and Listen pages offer for a book that can be made again in place,
    with what its confirmation says: "Regenerate…" for one an older version made, "Finish
    regenerating…" for one a stopped Regenerate left partly new, whichever version it names.
    None while a job of the document runs, and for a book `regeneration_of` refuses, as the
    request then would. Asking for it writes nothing."""
    if _busy_document(state) == book.key:
        return None
    source = state.kept.source()
    again = regeneration_of(book, books.settings, source)
    if not isinstance(again, Regeneration):
        return None
    finish = book.half_replaced
    if not finish and made_by(again.made_with) is not MadeBy.OLDER:
        return None
    mark = _version_mark(s, again.made_with)
    output = again.settings.output_folder or state.config.output_folder
    return {
        "finish": finish,
        "said": s("regenerate.stopped") if finish else f"{mark}.",
        "estimate": s("regenerate.rest")
        if finish
        else _estimate(s, book, again, source.version_of(again.voice)),
        "folder": shown_path(str(again.found)),
        # the output folder a book gets a folder of its own in; None: it is made in place
        "output": shown_path(str(output)) if again.folder is None else None,
        "voice_installed": pack_of(again) in _installed(state),
    }


def _estimate(s: Strings, book: Audiobook, again: Regeneration, engine_version: str) -> str:
    """How long the voice takes (#2344 decision 9): every sentence is spoken again when the
    voice sounds otherwise now, when the book does not say how it sounded (`_spoken_with`),
    and when no spoken sentence is kept; then with the minutes, by the speed the book was
    made at, if it names one. The read-along file is taken whole: chapters whose own files
    are gone (#1296) are spoken too, though the player leaves them out."""
    record = book.look.audio.record
    same = _spoken_with(book) == engine_version
    if same and cache_size(book.work):
        return s("regenerate.from_cache")
    speed = None if record is None else record.characters_per_second
    seen = None if record is None else book.look.file(again.found, record.readalong)
    readalong = None if seen is None else seen.readalong
    if record is None or speed is None or readalong is None:
        return s("regenerate.all_again")
    if not readalong_agrees(record, readalong):  # another audiobook's file
        return s("regenerate.all_again")
    characters = sum(chunk.span.end - chunk.span.start for chunk in readalong.chunks)
    minutes = max(1, math.ceil(characters / speed / 60))
    return s("regenerate.all_again_time", n=minutes)


def _spoken_with(book: Audiobook) -> str | None:
    """The voice version the book was spoken with: as `audio.json` names it, else, for a
    book whose job never finished, as its chapter record does (#2467); None when neither
    says."""
    record = book.look.audio.record
    if record is not None:
        return record.engine_version
    chapters = book.chapter_record
    made = None if chapters is None else chapters.made
    voice = None if made is None else made.get("voice")
    if isinstance(voice, list) and len(voice) == 3 and isinstance(voice[1], str):
        return voice[1]
    return None


_DEFAULTS = JobSettings()


def _personal_list(
    state: ServerState, document: StoredDocument, book: Audiobook
) -> dict[str, Any] | None:
    if state.config.outside:
        return None
    folder = state.config.config_file.parent
    problem = ""
    pending = False
    rows = []
    try:
        rows = [
            {"language": lang, "short": short, "fields": fields}
            for (lang, short), fields in read_overrides(document.folder).items()
        ]
        rules = read_rules(folder, document.folder)
        record = book.look.audio.record
        if rules or (record and record.personal):
            matched = matching_entries(load_document(document.folder), rules)
            if record:
                pending = set(matched) != set(record.personal)
            used = {(entry.language, entry.short) for entry in matched}
            for row in rows:
                row["unused"] = (row["language"], row["short"]) not in used
    except PlayerError:
        pass  # before the first successful analysis there is no text to match
    except ValueError as error:
        problem = str(error)
    return {
        "pending": pending,
        "rows": rows,
        "file": str(folder / "abbreviations.toml"),
        "problem": problem,
    }


def _acronym_choice(
    report_settings: Mapping[str, Any] | None, saved: JobSettings
) -> tuple[int, str]:
    """How often a defined term is said in full and where that is counted (#1703), as the
    controls start (#1706): as the report on screen was made, which names them only when
    not the defaults (D-245); before any report, as saved. A value no job takes (a report
    edited by hand) counts as the default."""
    if report_settings is None:
        return saved.acronym_full_uses, saved.acronym_scope
    uses = report_settings.get("acronym_full_uses", _DEFAULTS.acronym_full_uses)
    scope = report_settings.get("acronym_scope", _DEFAULTS.acronym_scope)
    if isinstance(uses, bool) or uses not in ACRONYM_FULL_USES:
        uses = _DEFAULTS.acronym_full_uses
    if scope not in ACRONYM_SCOPES:
        scope = _DEFAULTS.acronym_scope
    return int(uses), str(scope)


def _acronyms(
    s: Strings,
    found: StoredDocument,
    chapters: Sequence[Mapping[str, Any]],
    full_uses: int,
    scope: str,
) -> dict[str, Any]:
    """Prepare's acronym settings below the "Acronyms" switch (#1706, spec on #346, decision
    14; design section 8): the explanation of the choice on screen and of every other, for
    the page to show while the person chooses, the two controls, and the terms the last
    analysis found (its `glossary.json`)."""
    texts = {
        f"{n} {where}": s(f"check.acronyms_explained.{where}", n=n)
        for n in ACRONYM_FULL_USES
        for where in ACRONYM_SCOPES
    }
    glossary = glossary_of(found.folder)
    spans = []
    for chapter in chapters:
        blocks = chapter.get("blocks")
        if (
            isinstance(blocks, list)
            and len(blocks) == 2
            and all(isinstance(b, int) for b in blocks)
        ):
            spans.append((blocks[0], blocks[1], str(chapter.get("title", ""))))
    return {
        "explained": texts[f"{full_uses} {scope}"],
        "texts": texts,
        "uses": [
            {
                "value": n,
                "label": s("check.acronym_full_uses_option", n=n),
                "selected": n == full_uses,
            }
            for n in ACRONYM_FULL_USES
        ],
        "scopes": [
            {"value": where, "label": s(f"check.acronym_scope_{where}"), "selected": where == scope}
            for where in ACRONYM_SCOPES
        ],
        "terms": [] if glossary is None else term_rows(glossary, spans),
    }


def _ai_choice(on: Any, model: Any) -> dict[str, Any]:
    """The AI switch and model as the page compares them: nothing while it is off."""
    return {"ai": True, "ai_model": str(model)} if on is True else {}


def _dollars(s: Strings, amount: float) -> str:
    return s("ai.dollars", amount=s.fixed(amount, 2))


def _about(s: Strings, amount: float) -> str:
    """An estimate in words: one below half a cent would round to nothing."""
    if 0 < amount < 0.005:
        return s("ai.under", dollars=_dollars(s, 0.01))
    return s("ai.about", dollars=_dollars(s, amount))


def _amount(value: Any) -> float:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


def _ai_cost(
    state: ServerState, s: Strings, found: StoredDocument, report: Mapping[str, Any] | None
) -> dict[str, Any] | None:
    """What Prepare says before Make about the AI chooser (#1659): the report's figures,
    made without a request, and the spending limit it proposes. None for a report made
    with the chooser off, or one whose figures cannot be read."""
    chooser = (report or {}).get("chooser")
    if not isinstance(chooser, Mapping) or not isinstance(chooser.get("models"), Mapping):
        return None
    figures = {
        model: values
        for model, values in chooser["models"].items()
        if model in PRICES and isinstance(values, Mapping)
    }
    model = chooser.get("model")
    if model not in figures:
        return None
    spots = int(_amount(chooser.get("spots")))
    models = {
        each: {
            "name": MODEL_NAMES[each],
            "to_ask": int(_amount(values.get("to_ask"))),
            "about": s(
                "ai.cost",
                model=MODEL_NAMES[each],
                amount=_about(s, _amount(values.get("estimate"))),
            ),
            "amount": _about(s, _amount(values.get("estimate"))),
            "limit": f"{_amount(values.get('proposed_limit')):.2f}",
            "hint": s("ai.limit_hint", dollars=_dollars(s, _amount(values.get("proposed_limit")))),
        }
        for each, values in figures.items()
    }
    mine = models[model]
    if not spots:
        summary = s("ai.none")
    elif not mine["to_ask"]:
        summary = s("ai.all_stored", spots=s("ai.spots", n=spots))
    else:
        summary = s(
            "ai.summary",
            spots=s("ai.spots", n=spots),
            stored=int(_amount(chooser.get("stored"))),
        )
    try:
        # a new object each time: it reads the file once, and an audio job may have written it
        stamp = ChoiceFile(found.folder / CHOICES_FILE).stamp()
    except OSError:
        stamp = ""
    asks = bool(mine["to_ask"])
    cheaper = CHEAPER_MODEL if CHEAPER_MODEL in models and models[CHEAPER_MODEL]["to_ask"] else ""
    # the keychain is looked in only while the switch is on (#1689)
    lacks = asks and state.ai_lacks(keychain=load_settings(state.config.config_file)[0].ai)
    return {
        "model": model,
        "summary": summary,
        "asks": asks,
        "spent": s("ai.spent", dollars=_dollars(s, _amount(chooser.get("spent")))),
        "lacks": bool(lacks),
        "field": asks and not lacks,
        "stale": chooser.get("answers", "") != stamp,
        "mine": mine,
        "cheaper": cheaper,
        "models": json.dumps(models),
    }


# --- the job page ----------------------------------------------------------------------


def _job_view(state: ServerState, job: JobRecord, s: Strings) -> dict[str, Any]:
    snapshot = job.snapshot()
    document = None if job.document is None else state.store.get(job.document)
    name = "" if document is None else document.name
    title = s(f"job.title_{job.kind}", name=name)
    return {**snapshot, "title": title, "name": name, "failure": failure(s, snapshot["error"])}


@router.get("/jobs/{job_id}", response_class=HTMLResponse)
def job(request: Request, state: State, books: Books, job_id: str) -> HTMLResponse:
    s = strings_of(request)
    found = state.board.get(job_id)
    if found is None:
        return _not_found(request, state, s, s("common.not_found_job", id=job_id), books)
    document = None if found.document is None else state.store.get(found.document)
    if found.kind is JobKind.AUDIO and document is not None:
        book = books(document.id)
        if book is not None:
            # the audiobook job is shown where it was started: on Prepare (#391)
            return _prepare(
                request, state, s, document, book, found, books, nav="job", current_job=found.id
            )
    view = _job_view(state, found, s)
    return _page(
        request,
        state,
        s,
        "job.html",
        job=view,
        current_job=found.id,
        document=document,
        books=books,
    )


def _chapter_order(
    chapters: list[dict[str, Any]], recorded: Any
) -> tuple[list[dict[str, Any]], list[int]]:
    """The report's chapters in the order the page lists them, and the chosen ones in the
    order they are read (#119): the order the report was made with when it is not printed
    order (the chosen ones first, then the others as printed), else printed order."""
    chosen_set = {c.get("index") for c in chapters if c.get("selected")}
    printed = sorted(chapters, key=lambda c: c.get("index", 0))
    order = [n for n in recorded if n in chosen_set] if isinstance(recorded, list) else []
    order = list(dict.fromkeys(n for n in order if isinstance(n, int)))
    if order != sorted(order) and set(order) == chosen_set:
        by_index = {c.get("index"): c for c in printed}
        rest = [c for c in printed if c.get("index") not in set(order)]
        return [by_index[n] for n in order] + rest, order
    return printed, sorted(n for n in chosen_set if isinstance(n, int))


def _says_something(chapter: Mapping[str, Any]) -> bool:
    """False for a chapter the analysis chose and found nothing to say in; the analysis
    counts what is said only in the chapters it chose, so any other may say something."""
    return not chapter.get("selected") or int(chapter.get("utterances") or 0) > 0


def _states_shown(book: Audiobook) -> ChaptersTold | None:
    """The chapter states the Prepare and Listen pages draw: the audiobook's chapter states
    once a chapter is made; and while the document's audio job runs with none made (the
    only made chapter's file deleted), what its chapter record says of each (#1640).
    Without a job the pages of a book with nothing made stay as they were, and a job that
    has written no chapter record yet has nothing to show: "not generated" beside a chapter
    it is about to make would be wrong."""
    states = book.chapter_states
    if states is None and book.running and book.chapter_record is not None:
        return book.chapters_told
    return states


def _made_chapters(
    state: ServerState,
    states: ChaptersTold | None,
    chapters: list[dict[str, Any]],
    book: Audiobook,
) -> dict[str, Any] | None:
    """What the pages show of the chapters made so far (#726), from the audiobook's chapter
    states: each report chapter's state by index, the chapters with something to say not
    made yet (for "Generate the remaining chapters"), the output folder a chapter added
    goes to (the audiobook's), and whether a Generate button can start a job now (one job
    at a time; and never while no chapter is made, when no folder is known as the
    audiobook's, nor while a stopped Regenerate waits to be finished: its "Finish
    regenerating…" makes them, #2464). None while there are no states to show
    (`_states_shown`)."""
    if states is None:
        return None
    folder = states.folder if isinstance(states, ChapterStates) else None
    by_index = {int(c["index"]): states.of(int(c["index"])) for c in chapters if "index" in c}
    missing = sorted(
        int(c["index"])
        for c in chapters
        if by_index.get(int(c.get("index", -1))) == "not-generated" and _says_something(c)
    )
    current = state.board.current
    return {
        "of": states,
        "states": by_index,
        "missing": missing,
        "output": "" if folder is None else str(folder.parent),
        "can": folder is not None
        and not book.half_replaced
        and (current is None or current.state is not JobState.RUNNING),
    }


# --- the listen page (#78) ---------------------------------------------------------------


def _voice_name(voice_id: str) -> str:
    return next((v.name for v in available_voices() if v.id == voice_id), voice_id)


def _voice_language(voice_id: str) -> str:
    return next((v.language for v in available_voices() if v.id == voice_id), "en")


# the player's own speeds (#152): the playback rate, separate from the voice's speed; the
# usual ones as buttons, any other with two decimals in the speed field (#651)
PLAYER_SPEEDS = (0.75, 1.0, 1.25, 1.5, 1.75, 2.0)


def _speeds(s: Strings) -> list[tuple[str, str]]:
    """Each usual speed's value for its button and its label in the page's language."""
    return [(f"{v:.2f}", s("listen.speed_value", value=s.number(v))) for v in PLAYER_SPEEDS]


def _speed_field(s: Strings, value: float, low: float, high: float, unit: str) -> dict[str, Any]:
    """What a speed field (#651) is drawn with: its value (two decimals, the language's
    decimal sign), its range, its text for screen readers and its hint."""
    return {
        "value": f"{value:.2f}",
        "shown": s.fixed(value),
        "text": s(unit, value=s.fixed(value)),
        "min": f"{low:.2f}",
        "max": f"{high:.2f}",
        "step": SPEED_STEP,
        "hint": s("speed.invalid", min=s.fixed(low), max=s.fixed(high), example=s.fixed(1.07)),
    }


def clock(seconds: float) -> str:
    """A time as a player shows it: 3:07, or 1:02:03 from an hour on."""
    whole = int(seconds)
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def _resume(view: Any, position: Position) -> dict[str, Any]:
    """The offer to continue where the person stopped (#153)."""
    return {
        "chapter": position.chapter,
        "number": position.chapter + 1,
        "title": view.chapters[position.chapter].title,
        "time": position.time,
        "clock": clock(position.time),
    }


def _shown_character(character: str) -> str:
    category = unicodedata.category(character)
    if category == "Cc":
        code = ord(character)
        if code < 0x20:
            return chr(0x2400 + code)
        return "\u2421" if code == 0x7F else "\ufffd"
    # a format character (a bidirectional control, a zero-width one, a soft hyphen, a tag)
    # shows nothing or reorders what follows; a line or paragraph separator breaks the line;
    # a lone surrogate, from a name the file system's encoding can't decode, can't be sent
    return "\ufffd" if category in ("Cf", "Zl", "Zp", "Cs") else character


def shown_path(path: str) -> str:
    """`path` as a page shows it: every character as written but those that would hide,
    move or reorder what follows, so the folder the person looks for can't read as another.
    A C0 control shows as its picture (U+2400 on), DEL as U+2421; any other control, format
    character, line or paragraph separator or lone surrogate as U+FFFD."""
    return "".join(_shown_character(character) for character in path)


def _folder_lost(s: Strings, book: Audiobook) -> dict[str, str] | None:
    """What the Prepare and Listen pages say of an audiobook whose folder is not found or
    can't be read, as the judgement tells the two apart (`Audiobook.lost`): the sentence
    before the folder, the folder as shown (`shown_path`), the advice after it, and the
    message's id on Prepare. None while the folder is not lost."""
    lost = book.lost
    if lost is None:
        return None
    folder = shown_path(str(lost.folder))
    if lost.unreadable:
        says, advice = s("listen.folder_unreadable"), s("listen.folder_unreadable_allow")
        return {"says": says, "folder": folder, "advice": advice, "id": "cannot-read"}
    says, advice = s("listen.not_found"), s("listen.not_found_back")
    return {"says": says, "folder": folder, "advice": advice, "id": "not-found"}


def _listening(book: Audiobook) -> Listening:
    """The document of `book` as the player opens it."""
    return Listening(
        book.key, book.document, book.name, book.work, book.folders, book.outside, book.source
    )


def _played(
    state: ServerState, found: Listening, book: Audiobook
) -> tuple[PlayerView, SentenceMap]:
    """What the player shows of the audiobook that plays, asked of `book`: its view and the
    sentences captures are placed in. PlayerError saying why none plays."""
    shown: dict[str, Any] = {
        "figures": _shows_figures(found),
        "pictures": found.work if found.outside else None,
        "steps": state.runner.steps,
        "runs": state.step_runs,
        "work": found.work,
    }
    if book.cause is not None:
        raise book.cause.error()
    current, document, digest = book.plays, book.laid_out, book.laid_out_digest
    if current is None or document is None or digest is None:
        raise PlayerError("listen.broken")
    stamp = book.stamps[0] if book.stamps else None
    if shown["figures"]:  # an EPUB's formulas are drawn from its file, as its pictures (#2474)
        source = _source_of(state, found)
        shown["maths"] = state.formulas.of(found.id, source, document)
        # and a Markdown file's TeX is handed to the page from it, for KaTeX (#2475)
        shown["tex"] = state.formulas.tex_of(found.id, source, document)
    return player_of(current, document, digest, book.document, stamp, **shown)


def _source_of(state: ServerState, found: Listening) -> Path | None:
    """The file the document was read from: the project's own copy, or the file
    `sci2audio listen` was given."""
    if found.outside:
        return found.source
    stored = state.store.get(found.id)
    return None if stored is None else stored.source


@router.get("/documents/{document_id}/listen", response_class=HTMLResponse)
def listen(request: Request, state: State, books: Books, document_id: str) -> HTMLResponse:
    """The player with read-along on the original text (D-294 to D-303)."""
    s = strings_of(request)
    book = books(document_id)
    if book is None:
        return _not_found(request, state, s, s("common.not_found_document", id=document_id), books)
    found = _listening(book)
    if not found.outside:  # a command-line job's folders are read-only to the server (#154)
        write_opened(found.work, datetime.now(UTC))
    stored = None if found.outside else state.store.get(found.id)
    report = None if stored is None else _report(stored)

    def head(got: Heard | Listed | None) -> dict[str, Any]:
        return paper_head(
            s,
            key=found.id,
            name=found.name,
            about=None if found.outside else read_about(found.work),
            report=report,
            got=got,
            has_audio=True,  # Listen is the page shown: its tab is the current one
            prepare=not found.outside,
        )

    def made_chapters() -> dict[str, Any] | None:
        if stored is None:
            return None
        return _made_chapters(state, _states_shown(book), _chapters_of(stored), book)

    try:
        view, sentences = _played(state, found, book)
    except PlayerError as error:
        # a book with a chapter's files gone plays nothing (#1069), but the chapters still
        # made are listed and the others offered again, as on the project page (#1244)
        made = made_chapters()
        if not (made and made["missing"]):
            made = None  # nothing to generate (the read-along file gone): as before (#1069)
        # a folder is named as it is shown wherever a page names it (#1638)
        values = {name: shown_path(str(value)) for name, value in error.values.items()}
        problem = s(error.key, **values)
        # while the document's audio job runs, what is missing is being made: the page says
        # so and leads back to the job, whatever the records left say (#1640)
        making = book.running
        # else the person is told what to bring back: with the read-along file alone gone,
        # no chapter's files are missing, even where chapters never made are offered
        if making:
            problem = s("listen.being_made")
        elif book.readalong_gone:
            problem = s("listen.readalong_missing", **values)
        elif made and error.key == "listen.missing":
            problem = s("listen.chapters_missing", **values)
        return _page(
            request,
            state,
            s,
            "listen.html",
            shelf_here=found.id,
            document=found,
            head=head(None),  # nothing plays: no length (#1259)
            view=None,
            problem=problem,
            making=making,
            folder_lost=_folder_lost(s, book),
            made=made,
            made_rows=None if made is None or stored is None else _made_rows(stored, made),
            regenerate=_regenerate(state, s, book, books),
            text_language=report_language(report),
            books=books,
        )
    # the position is read with the stamps and placed with the chapter places the
    # audiobook was found with (#1536), so the chapter record is not read again
    stamp = book.stamps[0] if book.stamps else ""
    bounds = Bounds.of(sentences.readalong)
    position = continued_position(
        book.work, book.document, book.offered(book.stamps), bounds, book.place
    )
    capturing = _captures_data(state, found.work, found.document, sentences)
    growing = _growing_data(state, found.id, view)
    made = made_chapters()
    rows = (
        None
        if made is None or stored is None
        else _outline_rows(book.index_at, view, growing, sentences.document, stored, made)
    )
    if made is not None and rows is not None:  # the rows' own chapters not generated
        rest = [r["index"] for r in rows if r["chapter"] is None and r.get("state") == "missing"]
        made = {**made, "missing": rest}
    return _page(
        request,
        state,
        s,
        "listen.html",
        shelf_here=found.id,
        document=found,
        head=head(book.listed),
        view=view,
        pane=view.pane,  # anything for the figures pane, else it starts minimised (#2296)
        strip=view.strip,  # any footnote for the strip, else it starts minimised (#2310)
        kept=figures_pane_of(request),  # how the listener left the pane, if they did (#2317)
        strip_kept=footnote_strip_of(request),  # and the strip (#2318)
        skip_notes=skip_notes_of(request),  # Skip footnotes as last switched (#2308)
        voice=_voice_name(view.voice),
        speeds=_speeds(s),
        speed=_speed_field(
            s, player_speed_of(request), PLAYER_MIN_SPEED, PLAYER_MAX_SPEED, "listen.speed_value"
        ),
        resume=None if position is None else _resume(view, position),
        # the stamp goes back with each save of the position (#153)
        data=data_block(
            {
                **_indexed(view.data(found.id), book.index_at),
                "audiobook": stamp,
                # which areas start minimised, whatever was kept: Reset layout needs it (#2322)
                "empty": {"figures": not view.pane, "footnotes": not view.strip},
                **capturing,
                **growing,
                **_regenerating_data(state, book),
            }
        ),
        planned=growing.get("growing", {}).get("planned", []),
        captures=capturing["captures"],
        captures_off=capturing["captures_off"],
        captures_file=capturing["captures_file"],
        scroll=scroll_of(request),  # the sentence being read kept in the middle (#2624)
        sounds=sounds_of(request),  # the short sounds (#397, #2341)
        silent_cue=silent_cue_of(request),  # when an item skipped silently is passed (#2340)
        problem=None,
        announce=announce_of(request),  # each sentence to screen readers, if switched on (#392)
        changes=_listen_changes(view, s),
        marks_note=_marks_note(s, view),
        regenerate=_regenerate(state, s, book, books),
        regenerating=_regenerating(state, s, book),
        landed=_landed(state, s, book),
        outline=_outline(view),
        rows=rows,
        made=made,
        total=clock(view.duration),
        books=books,
    )


def _regenerating(state: ServerState, s: Strings, book: Audiobook) -> str | None:
    """What Listen says while a Regenerate of the document runs (#2466): until its first file
    is written the old book plays, a capture in it is kept and a place is not (#2350); from
    then on the new book's chapters play as they come."""
    job = _running_audio(state, book.key)
    if job is None or not job.regenerate:
        return None
    return s("regenerate.running_old") if book.replacing else s("regenerate.running")


def _regenerating_data(state: ServerState, book: Audiobook) -> dict[str, Any]:
    """While a Regenerate makes its first chapter, the old book still plays on this page:
    its events let the page say when that first chapter is ready (#2500)."""
    job = _running_audio(state, book.key)
    if job is None or not job.regenerate or not book.replacing:
        return {}
    return {"regenerating": {"events": f"/api/v1/jobs/{job.id}/events"}}


def _landed(state: ServerState, s: Strings, book: Audiobook) -> str | None:
    """Where a Regenerate, or a job adding chapters to a book another version made (#2464),
    put the listening position when it did not find its sentence (#2344 decision 6), said
    while the document's latest audio job of this server run is that job and the position is
    still the one it left; nothing is kept for it, so the next run of sci2audio says nothing.
    The chapter's start is named as such: the chapter can be shorter now than the time in it
    was."""
    job = _latest_audio(state, book.key)
    progress = None if job is None else job.snapshot()["progress"]
    if not progress or progress.get("phase") != "done" or "position" not in progress:
        return None
    moved = progress["position"]
    now = kept_position(book.work, book.document, book.stamps)
    if moved["placed"] == "start":
        return s("regenerate.landed_start") if now is None else None
    if moved["placed"] != "chapter" or now is None:
        return None
    if (now.index, now.within) != (moved["index"], moved["within"]):
        return None
    return s("regenerate.landed_time") if now.within else s("regenerate.landed_chapter")


def _marks_note(s: Strings, view: PlayerView) -> str | None:
    """Why the audiobook's changes are not drawn on the text (D-704b), naming the version
    that made it, which is the book's version mark on this page (#2346); None while they
    are drawn. A record naming none was made by an earlier version; a book still growing
    whose records name none (the command line's) is not called earlier, as its run may be
    this version's."""
    if view.marked:
        return None
    if view.made_with:
        return s("listen.unmarked", version=view.made_with)
    if view.growing:
        return s("listen.unmarked_unnamed")
    return s("listen.unmarked_earlier")


def _made_rows(stored: StoredDocument, made: dict[str, Any]) -> list[dict[str, Any]]:
    """The report's chapters in printed order with their state, for a Listen page whose book
    does not play as a whole (#1244): those made or being made, and those Generate offers."""
    rows = []
    for chapter in sorted(_chapters_of(stored), key=lambda c: c.get("index", 0)):
        if "index" not in chapter:
            continue
        index = int(chapter["index"])
        now = made["states"].get(index)
        if now in ("generated", "generating") or index in made["missing"]:
            # "missing" as the player's rows say it, so both draw with the same macro
            state = "missing" if now == "not-generated" else now
            rows.append({"index": index, "title": chapter.get("title", ""), "state": state})
    return rows


def _indexed(data: dict[str, Any], index_at: Callable[[int], int | None]) -> dict[str, Any]:
    """The player's data with each chapter's index in the document, when the chapter record
    names it: the position is saved by it, so a chapter added before it moves nothing (#726,
    D-909)."""
    for n, chapter in enumerate(data["chapters"]):
        index = index_at(n)
        if index is not None:
            chapter["index"] = index
    return data


def _chapters_of(stored: StoredDocument) -> list[dict[str, Any]]:
    return list((_report(stored) or {}).get("chapters", []))


def _outline_rows(
    index_at: Callable[[int], int | None],
    view: PlayerView,
    growing: dict[str, Any],
    document: Document,
    stored: StoredDocument,
    made: dict[str, Any],
) -> list[dict[str, Any]] | None:
    """The Listen page's chapter list once chapters can be added later (#726): every
    chapter of the document the audiobook was made from, in the book's order. A playable
    chapter is a button (`chapter`: its place in the read-along file), any other a row with
    its state: a growing book's planned rows as #724 draws them, the others "missing" (not
    generated) unless the analysis found nothing to say in them. None for a book read in
    an order the person chose (#119), which is never added to: the list as before."""
    places: dict[int, int] = {}
    for n in range(len(view.chapters)):
        index = index_at(n)
        if index is None:
            return None
        places[index] = n
    if [places[i] for i in sorted(places)] != sorted(places.values()):
        return None
    # whether the analysis found something to say, where it names the same chapter
    said = {
        (int(c["index"]), c.get("title")): _says_something(c)
        for c in _chapters_of(stored)
        if "index" in c
    }
    planned = {row["index"]: row for row in growing.get("growing", {}).get("planned", [])}
    states: ChaptersTold = made["of"]
    rows: list[dict[str, Any]] = []
    for chapter in find_chapters(document):
        index = chapter.index
        if index in places:
            n = places.pop(index)
            rows.append({"index": index, "title": view.chapters[n].title, "chapter": n})
        elif index in planned:
            rows.append(planned[index])
        elif states.of(index) == "not-generated" and said.get((index, chapter.title), True):
            row = {"index": index, "title": chapter.title, "chapter": None, "state": "missing"}
            rows.append(row)
        elif states.of(index) == "generating":  # a gone chapter its job makes again (#1296)
            row = {"index": index, "title": chapter.title, "chapter": None, "state": "generating"}
            rows.append(row)
    return None if places else rows


def _running_audio(state: ServerState, document_id: str) -> JobRecord | None:
    """The audio job running for this document, if one is."""
    return state.running_audio(document_id)


def _growing_data(state: ServerState, document_id: str, view: PlayerView) -> dict[str, Any]:
    """What the page needs of a book that is still growing (#724): every chapter asked for
    with its state, and while the job runs, its events (the page follows them) and the
    address of each new chapter. Nothing for a finished audiobook."""
    if not view.growing:
        return {}
    job = _running_audio(state, document_id)
    later = "generating" if job is not None else "missing"
    return {
        "growing": {
            "events": "" if job is None else f"/api/v1/jobs/{job.id}/events",
            "chapter": f"/documents/{document_id}/listen/chapters/",
            "planned": [
                {
                    "index": row.index,
                    "title": row.title,
                    "chapter": row.chapter,
                    "state": "ready" if row.chapter is not None else later,
                }
                for row in view.planned
            ],
        }
    }


@router.get("/documents/{document_id}/listen/chapters/{n}")
def listen_chapter(
    request: Request, state: State, books: Books, document_id: str, n: int
) -> JSONResponse:
    """Chapter `n` of the audiobook (its place in the read-along file), for a Listen page
    that is open while the book grows (#724): its text drawn as the page draws it, its
    chunks and sentences, where it lies on the timeline, the book's length now, the
    footnote strip's items of its notes (#2309), and the captures placed in the book as it
    is now. Its figures and tables come as the page draws them: the figures pane's items
    of its show events (#2304), and their notice boxes in its text as beside the pane. 404
    while the chapter is not playable."""
    s = strings_of(request)
    book = books(document_id)
    if book is None:
        return JSONResponse({"error": "not-found", "message": "no such document"}, 404)
    found = _listening(book)
    try:
        view, sentences = _played(state, found, book)
    except (PlayerError, OSError):
        return JSONResponse({"error": "not-found", "message": "no audiobook"}, 404)
    if not book.stamps:  # the read-along file can't be read for its stamp
        return JSONResponse({"error": "not-found", "message": "no audiobook"}, 404)
    stamp = book.stamps[0]
    if not 0 <= n < len(view.chapters):
        return JSONResponse({"error": "not-found", "message": "no such chapter yet"}, 404)
    html = templates.env.from_string(_CHAPTER).render(
        t=s, document=found, chapter=view.chapters[n], n=n
    )
    pane = templates.env.from_string(_PANE).render(
        t=s, document=found, chapter=view.chapters[n], language=view.language
    )
    strip = templates.env.from_string(_STRIP).render(
        t=s, document=found, chapter=view.chapters[n], language=view.language
    )
    outline = _outline(view)
    index = book.index_at(n)
    part = chapter_data(view, n)
    if index is not None:  # as the page's own chapters carry it (#726)
        part["chapter"]["index"] = index
    return JSONResponse(
        {
            **part,
            "index": index,  # its row in the page's chapter list
            "html": html,
            "pane": pane,  # the figures pane's items of its show events (#2304)
            "strip": strip,  # the footnote strip's items of its notes (#2309)
            "audiobook": stamp,
            "duration": view.duration,
            "clock": outline[n]["clock"],
            "ticks": [chapter["at"] for chapter in outline],
            "total": clock(view.duration),
            **_captures_data(state, found.work, found.document, sentences),
            **_growing_data(state, found.id, view),
        }
    )


_CHAPTER = (
    '{% from "_listen_chapter.html" import sheet_chapter with context %}'
    "{{ sheet_chapter(chapter, n) }}"
)
_PANE = (
    '{% from "_listen_chapter.html" import pane_item with context %}'
    "{% for item in chapter.items.values() %}{{ pane_item(item, language) }}{% endfor %}"
)
_STRIP = (
    '{% from "_listen_chapter.html" import strip_item with context %}'
    "{% for item in chapter.strip %}{{ strip_item(item, language) }}{% endfor %}"
)


def _captures_data(
    state: ServerState, work: Path, document_id: str, sentences: SentenceMap
) -> dict[str, Any]:
    """The document's captures for the page, placed in this audiobook (#397, ADR-008 2.1
    item 3): never one left out. `captures_off` says why the page captures nothing here: a
    file this version can't read (`unreadable`, named in `captures_file`), v1.3 markers
    the carry-over refused (`markers`, #475) or could not write (`unsaved`, #910); else
    it is ""."""
    found = captures_or_off(state.captures, work, document_id)
    if isinstance(found, CapturingOff):
        return {"captures": [], "captures_off": found.reason, "captures_file": str(found.file)}
    captures = found.captures if found else ()
    return {
        "captures": [
            {
                "id": p.capture.id,
                "type": p.capture.type.value,
                "sentence": p.capture.anchor.text,
                "text": p.capture.text,
                "chunk": p.chunk,
                "state": p.placement,
            }
            for p in place(captures, sentences)
        ],
        "captures_off": "",
        "captures_file": "",
    }


# --- the Captures page (#398, ADR-008) ---------------------------------------------------

CAPTURE_KINDS = ("note", "quote", "card", "mark")  # the dock's order (ADR-008 2.2 B, #702)


@router.get("/captures", response_class=HTMLResponse)
def captures_page(
    request: Request,
    state: State,
    books: Books,
    wanted: Annotated[str, Query(alias="type")] = "",
    from_: Annotated[str, Query(alias="from")] = "",
) -> HTMLResponse:
    """Every document's captures as ruled rows, by document (the library's order) and in
    reading order within it, each placed in the document's audiobook as it is now (ADR-008
    2.1 item 3): never one left out, and no file is written but the carry-over of v1.3
    markers every read of captures makes (#475). `type` and `from` filter the rows; a GET
    form that works without the script, which filters in place (as the library's search)."""
    s = strings_of(request)
    groups = []
    keys = [document.id for document in state.store.all()]
    keys += [job.id for job in state.config.outside]
    for key in keys:
        group = _capture_group(state, s, books, key)
        if group is not None:
            groups.append(group)
    kind = wanted if wanted in CAPTURE_KINDS else "all"
    chosen = from_ if any(group["id"] == from_ for group in groups) else ""
    counts = dict.fromkeys(("all", *CAPTURE_KINDS), 0)
    for group in groups:
        mine = not chosen or group["id"] == chosen
        visible = 0
        for row in group["rows"]:
            row["hidden"] = not mine or kind not in ("all", row["type"])
            visible += not row["hidden"]
            if mine:
                counts["all"] += 1
                counts[row["type"]] += 1
        # a file it can't read is named in its group, with nothing to filter
        group["hidden"] = not mine or not (visible or (group["off"] and kind == "all"))
    total = sum(len(group["rows"]) for group in groups)
    saved = books.settings
    return _page(
        request,
        state,
        s,
        "captures.html",
        books=books,
        groups=groups,
        kinds=CAPTURE_KINDS,
        kind=kind,
        chosen=chosen,
        counts=counts,
        any_shown=any(not group["hidden"] for group in groups),
        # the files take what the filters show (#399); the folder starts as the audiobooks'.
        # No Zotero (RIS) file while that export is on hold (#1050, #705): its writer and the
        # API's "ris" format stay, so bringing it back is its entry here and its strings.
        export_targets=[
            {
                "id": "md",
                "icon": "note",
                "name": s("export.md"),
                "text": s("export.md_text"),
                "save": s("export.save_md"),
                "copy_button": s("export.copy"),  # the file's text onto the clipboard (#1048)
            },
            {
                "id": "csv",
                "icon": "skip",  # the grid of a table
                "name": s("export.csv"),
                "text": s("export.csv_text"),
                "save": s("export.save_csv"),
            },
            {
                "id": "anki",
                "icon": "card",
                "name": s("export.anki"),
                "text": s("export.anki_text"),
                "save": s("export.save_anki"),
                "only": "card",  # it saves the cards alone, so with none shown it saves nothing
            },
        ],
        # card review (#703) takes the cards of the documents in view, whatever type is shown
        review_count=counts["card"],
        export_count=counts[kind],
        export_cards=counts["card"] if kind in ("all", "card") else 0,
        export_folder=str(saved.output_folder or state.config.output_folder),
        # Save as… (#1049): the app window's save dialog, else a download in the browser
        save_as="download" if state.save_dialog is None else "dialog",
        summary=s(
            "captures.summary",
            count=s("captures.count", n=total),
            documents=s("captures.documents", n=sum(1 for group in groups if group["rows"])),
        ),
    )


def _capture_group(
    state: ServerState, s: Strings, books: Audiobooks, key: str
) -> dict[str, Any] | None:
    """One document's captures for the Captures page, or None if it has none. Each row is
    placed in the audiobook the document has now (`books`, the request's); with none, every
    row says so."""
    found = books(key)
    if found is None:
        return None
    about = None if found.outside else read_about(found.work)
    group: dict[str, Any] = {
        "id": key,
        "title": about.title if about else found.name,
        "authors": ", ".join(about.authors) if about else "",
        "language": "",
        "off": "",
        "file": "",
        "rows": [],
    }
    file = captures_or_off(state.captures, found.work, found.document)
    if isinstance(file, CapturingOff):
        return group | {"off": file.reason, "file": str(file.file)}
    if file is None or not file.captures:
        return None
    sentences = found.sentences  # None: no audiobook now, nowhere to place them
    if sentences is not None:
        group["language"] = sentences.document.language
    # card review's order (#703): by block and offset, as the text has them, whether or not
    # this audiobook places them, and never as the file happens to keep them
    cards = sorted(
        (c for c in file.captures if c.type is CaptureType.CARD),
        key=lambda c: (c.anchor.block, c.anchor.start, c.anchor.end, c.id),
    )
    review = {card.id: n for n, card in enumerate(cards)}
    rows = []
    for placed in place(file.captures, sentences):
        capture, first = placed.capture, placed.chunk
        row = {
            "id": capture.id,
            "type": capture.type.value,
            "sentence": capture.anchor.text,
            "text": capture.text,
            "state": placed.placement,
            "first": first,
            "at": "",
            "href": "",
            "review": review.get(capture.id),
        }
        if first is not None and sentences is not None:
            times = sentences.readalong.chunks[first]  # the sentence's start (#480)
            row["at"] = s("capture.at", n=times.chapter + 1, time=clock(times.start))
            row["href"] = f"/documents/{key}/listen#capture-{capture.id}"
        rows.append(row)
    # on one sentence in the dock's order, as the Listen page lists them; the rest as placed
    rows.sort(
        key=lambda row: (
            (0, row["first"], CAPTURE_KINDS.index(row["type"]))
            if row["first"] is not None
            else (1, 0, 0)
        )
    )
    group["rows"] = rows
    return group


def _listen_changes(view: PlayerView, s: Strings) -> list[dict[str, Any]]:
    """The Listen panel's Changes (#393): each category the audiobook was made with, read-only
    (D-665 conflict 3); its count only where the marks are drawn (D-704b). The three kinds
    with a three-way choice on Prepare keep Prepare's short name and its three choice labels
    here too (#2469)."""

    silent_ids = {str(kind) for kind in SILENT_KINDS}

    def row(change: ChangeView) -> dict[str, Any]:
        state = "silent" if change.silent else "on" if change.on else "off"
        if change.category in silent_ids:
            label = s.table.get(f"category_silent.{change.category}", change.category)
            choice_key = (
                "check.choice_silent"
                if change.silent
                else "check.choice_notice"
                if change.on
                else "check.choice_printed"
            )
            state_label = s(choice_key)
        else:
            label = s.table.get(f"category.{change.category}", change.category)
            state_label = s("listen.change_on") if change.on else s("listen.change_off")
        return {
            "id": change.category,
            "label": label,
            "state": state,
            "state_label": state_label,
            # an item skipped silently is no shown change (#2328): without any other of its
            # category, no count is said
            "count": None if change.silent and not change.count else change.count,
        }

    return [row(change) for change in view.changes]


def _outline(view: PlayerView) -> list[dict[str, Any]]:
    """The chapters with where each starts, on the book's timeline and as a share of it (the
    dock's ticks, #393)."""
    total = view.duration if view.duration > 0 else 1.0
    return [
        {
            "title": chapter.title,
            "clock": clock(chapter.start),
            "at": f"{min(max(chapter.start / total, 0.0), 1.0) * 100:.3f}%",
        }
        for chapter in view.chapters
    ]


# --- the voice setup page --------------------------------------------------------------


@router.get("/voice", response_class=HTMLResponse)
def voice(request: Request, state: State) -> HTMLResponse:
    s = strings_of(request)
    plan = download_plan()
    missing = missing_files(state.config.models_dir)
    there = _installed(state)
    optional = qwen_setup.plan() if qwen_setup.offered() else None
    local = qwen.home() is not None
    setup = None
    if optional:
        new = [f for f in optional.files if f.pack != "de" or f in missing]
        setup = {
            "digest": plan_digest(optional),
            "size": s.size(sum(f.size for f in new)),
            "hosts": hosts_shown(optional.files, s),
            "files": [(f.target, s.size(f.size), f.licence) for f in optional.files],
        }
    return _page(
        request,
        state,
        s,
        "voice.html",
        qwen_setup=setup,
        qwen_installed=local,
        installed=not missing,
        # one panel per language pack with its own files (#390); one download for all (VA-03)
        packs=[
            {
                "language": language,
                "name": s("setup.german_all")
                if local and language == "de"
                else s(f"setup.pack_{language}"),
                "installed": language in there,
                "default": next(
                    (v.name for v in available_voices() if v.id == DEFAULT_VOICES.get(language)),
                    None,
                ),
                "voices": _voice_cards(language, s),
                "missing": s.size(sum(f.size for f in missing if f.pack == language)),
                "files": [
                    {"target": f.target, "size": s.size(f.size), "licence": f.licence}
                    for f in plan.files
                    if f.pack == language
                ],
            }
            for language in PACKS
        ],
        missing=s.size(sum(f.size for f in missing)),
        # Consent covers the entire plan, including files that could go missing before submit.
        hosts=hosts_shown(plan.files, s),
        digest=plan_digest(plan),
    )


def _voice_cards(pack: str, s: Strings) -> list[dict[str, Any]]:
    """The voices of one pack as cards (#419): the default first, then by accent and name;
    each with the sample sentence of its language, the one the document page previews."""
    default = DEFAULT_VOICES.get(pack)
    voices = sorted(
        (v for v in available_voices() if voice_pack(v.id) == pack),
        key=lambda v: (v.id != default, v.language, v.name),
    )
    cards = []
    for voice in voices:
        accent = s(f"accent.{voice.language}")
        if voice.gender == "female":
            about = s("setup.voice_female", accent=accent)
        else:
            about = s("setup.voice_male", accent=accent)
        about = about[:1].upper() + about[1:]  # German accents begin in lower case
        language = primary_language(voice.language)
        cards.append(
            {
                "id": voice.id,
                "name": voice.name,
                "about": f"{about} {s('voice.default')}" if voice.id == default else about,
                "text": preview_text(language),
                "language": language,
            }
        )
    return cards


# --- the privacy page (D-293) ----------------------------------------------------------


@router.get("/privacy", response_class=HTMLResponse)
def privacy(request: Request, state: State) -> HTMLResponse:
    """What stays on this computer, with the hosts and folders of this very server, so the
    page can't say something the program doesn't do."""
    s = strings_of(request)
    saved, _ = load_settings(state.config.config_file)
    plan = download_plan()
    return _page(
        request,
        state,
        s,
        "privacy.html",
        qwen_supported=qwen_setup.supported(),
        app_log=str(app_log_file()),
        hosts=hosts_shown(plan.files, s),
        update_host=urlsplit(RELEASES_URL).hostname,
        ai_host=CLAUDE_HOST,
        plugins=getattr(state.runner.steps, "plugins", ()),  # loaded at start (#685)
        plugin_problems=getattr(state.runner.steps, "problems", ()),
        folders=[
            ("work", str(state.config.work_root)),
            ("output", str(saved.output_folder or state.config.output_folder)),
            ("settings", str(state.config.config_file)),
            ("voice", str(state.config.models_dir)),
        ],
    )


# --- quitting the app without a window (#215, D-797) -------------------------------------


def _quit_page(request: Request, state: State) -> HTMLResponse:
    s = strings_of(request)
    if state.config.launched_as != "browser":  # a terminal or a window stops it already
        return _not_found(request, state, s, s("quit.not_here"))
    current = state.board.current  # the running job, if any
    making = current is not None and current.kind is not JobKind.PREVIEW
    return _page(request, state, s, "quit.html", making=making)


@router.get("/quit", response_class=HTMLResponse)
def quit_page(request: Request, state: State) -> HTMLResponse:
    """Asks before stopping sci2audio, and says when an audiobook is being made."""
    return _quit_page(request, state)


@router.post("/quit")
def quit_now(request: Request, state: State) -> Response:
    """Stops sci2audio: the launcher's watch sees `quit` and ends the server once this
    answer is sent. The page's script sends it; the security checks (cookie and Origin)
    have run before this."""
    if state.config.launched_as != "browser":
        s = strings_of(request)
        return _not_found(request, state, s, s("quit.not_here"))
    state.quit.set()
    return JSONResponse({"stopping": True}, 202)


# --- the language switch (D-288) -------------------------------------------------------


@router.get("/language")
def choose_language(request: Request, language: str = "", back: str = "") -> RedirectResponse:
    """Remembers the chosen language in its own cookie and goes back to the page the switch
    was on: a path on this server, never another address.

    A GET form, not a POST (D-321): every answer carries `Referrer-Policy: no-referrer`
    (D-194), so browsers send `Origin: null` with a form POST, which the origin check
    refuses. The GET is guarded like every page (start cookie, `Sec-Fetch-Site`), sets
    nothing but the language, and another site can't reach it: its navigation is
    cross-site and carries no `SameSite=Strict` start cookie.
    """
    response = RedirectResponse(local_path(back), 303)
    chosen = known_language(language)  # one of LANGUAGES, never the request's text
    if chosen is not None:
        response.set_cookie(
            COOKIE, chosen, max_age=COOKIE_AGE, path="/", samesite="strict", httponly=True
        )
    return response


# --- Settings (#388) -------------------------------------------------------------------


@router.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, state: State) -> HTMLResponse:
    """Appearance, language, the Listen page's layout, its scrolling with the reading,
    announcements and the keyboard shortcuts switch (cookies, D-671) and the defaults for new
    audiobooks (the settings file, saved by the script through `PUT /api/v1/settings`).
    Showing the page never writes anything."""
    s = strings_of(request)
    saved, warnings = load_settings(state.config.config_file)
    return _page(
        request,
        state,
        s,
        "settings.html",
        themes=THEMES,
        scroll=scroll_of(request),
        announce=announce_of(request),
        sounds=sounds_of(request),
        silent_cue=silent_cue_of(request),
        pane=figures_pane_of(request),
        strip=footnote_strip_of(request),
        pane_most=PANE_MAX_SHARE,
        strip_most=STRIP_MAX_SHARE,
        output_folder=str(saved.output_folder or state.config.output_folder),
        speed=_speed_field(s, saved.speed, MIN_SPEED, MAX_SPEED, "voice.speed_value"),
        footnote_hints=_footnote_hints(saved),
        footnote_hint_most=FOOTNOTE_HINT_MAX,
        warnings=warnings,
        updates=_update_status(state, s),
        ai=_ai_settings(state, s, saved),
    )


def _footnote_hints(saved: JobSettings) -> list[dict[str, str]]:
    """The words before a footnote's text in each language with words of its own, as saved or
    else the language's default (#2336). A saved "" is a choice: no hint is spoken."""
    return [
        {
            "language": language,
            "default": default_footnote_hint(language),
            "text": default_footnote_hint(language) if hint is None else hint,
        }
        for language in WORDING
        for hint in (saved.footnote_hint(language),)
    ]


def _ai_settings(state: ServerState, s: Strings, saved: JobSettings) -> dict[str, Any]:
    """The AI chooser's switch, its models with their prices, and what this computer has
    for it, in words (#1659); with the switch on, the field that stores the key in the
    system keychain (#1689). The key is looked for, never shown."""
    key = ai_key_view(state, s, saved.ai)
    prices = [
        s(
            "settings.ai_price",
            name=MODEL_NAMES[model],
            input=_dollars(s, price.input),
            output=_dollars(s, price.output),
        )
        for model, price in PRICES.items()
    ]
    return {
        "on": saved.ai,
        "models": [
            {"id": model, "name": MODEL_NAMES[model], "selected": model == saved.ai_model}
            for model in PRICES
        ],
        "status": key.status,
        "key": key,
        "variable": KEY_VARIABLE,
        "prices": s("settings.ai_prices", date=PRICES_DATE, prices="; ".join(prices)),
    }


def _update_status(state: ServerState, s: Strings) -> dict[str, Any]:
    """The update check's switch and its last result in words (#217)."""
    found = state.updates.state()
    if not state.updates.available:
        return {"available": False, "enabled": False, "status": None}
    if not found.enabled:
        return {"available": True, "enabled": False, "status": None}
    if found.checked_at is None:
        return {"available": True, "enabled": True, "status": s("settings.updates_waiting")}
    date = found.checked_at.astimezone().date().isoformat()
    newer = state.updates.newer_version()
    if found.outcome is Outcome.FAILED:
        status = s("settings.updates_failed", date=date)
    elif newer is not None:
        status = s("settings.updates_newer", version=newer, date=date)
    else:
        status = s("settings.updates_current", version=__version__, date=date)
    return {"available": True, "enabled": True, "status": status}


@router.get("/appearance")
def choose_appearance(
    request: Request,
    theme: str = "",
    scroll: str = "",
    announce: str = "",
    keys: str = "",
    sounds: str = "",
    silent_cue: str = "",
    back: str = "",
) -> RedirectResponse:
    """Remembers the appearance (`system`, `light`, `dark`), the scrolling with the reading,
    the sentence announcements, the keyboard shortcuts or the capture sounds (`on`, `off`), or
    the cue for an item skipped silently (`flash`, `none`) in their own cookies and goes back to
    the page the form was on, like the language switch (D-288, D-321, D-671): a GET form
    guarded like every page, setting nothing but these choices, sending the browser only to a
    path on this server."""
    return _kept(
        back,
        {
            THEME_COOKIE: known_theme(theme),  # one of THEMES, never the request's text
            SCROLL_COOKIE: known_scroll(scroll),  # one of SCROLL (#2624)
            ANNOUNCE_COOKIE: known_announce(announce),  # one of ANNOUNCE
            KEYS_COOKIE: known_keys(keys),  # one of KEYS
            SOUNDS_COOKIE: known_sounds(sounds),  # one of SOUNDS (#397)
            SILENT_CUE_COOKIE: known_silent_cue(silent_cue),  # one of SILENT_CUES (#2340)
        },
    )


@router.get("/layout")
def choose_layout(
    area: str = "", state: str = "", size: str = "", reset: str = "", back: str = ""
) -> RedirectResponse:
    """Remembers how one area of the Listen page opens, the figures pane or the footnote
    strip: shown or minimised, and its size in whole percent of the window, empty for the
    default (#2321, spec #2294 decision 22). The cookies are those `PUT
    /api/v1/player/layout` sets, each area's alone, and the form is guarded like the
    appearance's. `reset=all` is the section's Reset layout, for both areas (#2322)."""
    if reset == "all":
        response = _kept(back, {})
        forget_layout(response)
        return response
    areas = {
        "figures": (FIGURES_PANE_COOKIE, PANE_MAX_SHARE),
        "footnotes": (FOOTNOTE_STRIP_COOKIE, STRIP_MAX_SHARE),
    }
    if area not in areas:
        return _kept(back, {})
    cookie, most = areas[area]
    choice = chosen_area(state, size, most)
    return _kept(back, {cookie: area_text(choice) if choice else None})


def _kept(back: str, choices: Mapping[str, str | None]) -> RedirectResponse:
    """Back to the Settings page's form, with each choice made kept in its cookie for a
    year; None is no known choice and sets nothing."""
    response = RedirectResponse(local_path(back), 303)
    for cookie, chosen in choices.items():
        if chosen is not None:
            response.set_cookie(
                cookie, chosen, max_age=COOKIE_AGE, path="/", samesite="strict", httponly=True
            )
    return response
