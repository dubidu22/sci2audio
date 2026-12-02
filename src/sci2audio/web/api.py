"""The JSON API under `/api/v1` (D-197): documents, jobs, settings and voices.

Every error answers `{"error": <kind>, "message": <words>}` (`models.ErrorOut`).
"""

from __future__ import annotations

import asyncio
import errno
import hashlib
import hmac
import json
import os
import sys
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal, cast
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, File, Query, Request, Response, UploadFile
from fastapi import Path as Path_
from fastapi.responses import FileResponse, StreamingResponse

from sci2audio.app import JobBusyError, JobSettings, clean_work_folder, load_settings, save_settings
from sci2audio.app.capture_export import (
    ExportedDocument,
    ExportFormat,
    PageFinder,
    export_captures,
    export_text,
    markdown_text,
    save_captures,
)
from sci2audio.app.settings import MAX_SPEED, MIN_SPEED, chapters_data
from sci2audio.core import (
    Anchor,
    Capture,
    CaptureFormatError,
    CaptureType,
    Document,
    SourceFormat,
    SpanError,
)
from sci2audio.output import BookKind
from sci2audio.textprep import Category
from sci2audio.voices import (
    DEFAULT_VOICE,
    VOICES,
    download_plan,
    installed_languages,
    missing_files,
    voice_pack,
)
from sci2audio.web import exports, models
from sci2audio.web.audiobook import (
    Audiobook,
    Audiobooks,
    audiobooks_of,
    record_file_in,
    stamp_of,
)
from sci2audio.web.captures import (
    CapturedAgain,
    CaptureError,
    CaptureLimit,
    CaptureMissing,
    CapturesUnreadable,
    CaptureThere,
    MarkersWaiting,
    NoteThere,
    TextRefused,
)
from sci2audio.web.captures import UndoExpired as CaptureUndoExpired
from sci2audio.web.config import OUTSIDE_PREFIX
from sci2audio.web.documents import DocumentBusyError, RemoveError, StoredDocument, StoreError
from sci2audio.web.i18n import (
    COOKIE_AGE,
    PLAYER_SPEED_COOKIE,
    Strings,
    known_player_speed,
    player_speed_text,
    strings_of,
)
from sci2audio.web.jobs import BoardBusyError, JobKind, JobRecord, JobState
from sci2audio.web.markers import finder, same_sentence
from sci2audio.web.placing import place
from sci2audio.web.player import (
    Bounds,
    ChapterStates,
    PlayerError,
    Position,
    SentenceMap,
    audiobook_file_of,
    audiobook_sentences,
    load_document,
    recorded_folder,
    whole_book,
)
from sci2audio.web.project import read_project
from sci2audio.web.removal import KEPT_LIMIT, AudiobookRemoved, Kept, carry_out, plan
from sci2audio.web.state import ApiError, Listening, ServerState, state_of
from sci2audio.web.tasks import plan_digest, script_work, voices_work

router = APIRouter(prefix="/api/v1")

KEEP_ALIVE = 15.0  # seconds between comment lines on an idle event stream (D-201)
POLL = 0.1  # seconds between looks at a job's progress
# hosts the voice download talks to, with where they redirect (D-141)
REDIRECTS = {
    "huggingface.co": "Hugging Face's download servers (its CDN and LFS/Xet storage)",
    "github.com": "objects.githubusercontent.com (GitHub's download server)",
}
MEDIA_TYPES = {
    ".wav": "audio/wav",
    ".m4b": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".srt": "application/x-subrip; charset=utf-8",
    ".vtt": "text/vtt; charset=utf-8",
    ".json": "application/json",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
}


# Our own words for answers whose standard phrase reads like a leaked server error: the
# OpenAPI document must never say "Internal Server Error" (the ZAP baseline scan flags it
# as error disclosure, alerts 90022 and 10023; #120)
DESCRIPTIONS = {500: "sci2audio could not finish; the message says what is left to do"}


def _errors(*codes: int) -> dict[int | str, dict[str, Any]]:
    """The error answers of a route, for the OpenAPI document; every route can answer 400
    (a body or path that can't be read) and 422 (one that doesn't fit)."""
    answers: dict[int | str, dict[str, Any]] = {}
    for code in sorted({*codes, 400, 422}):
        answers[code] = {"model": models.ErrorOut}
        if code in DESCRIPTIONS:
            answers[code]["description"] = DESCRIPTIONS[code]
    return answers


BODY = (411, 413)  # from the size limit (limits.py)


State = Annotated[ServerState, state_of]
Lookup = Annotated[Audiobooks, audiobooks_of]  # the request's audiobooks (#1532)
Download = Annotated[
    bool, Query(description="true: sent as an attachment to save, not shown (D-255)")
]
_FILE_ANSWERS: dict[int | str, dict[str, Any]] = {
    200: {"content": {"application/octet-stream": {}}, "description": "the file"},
    206: {"content": {"application/octet-stream": {}}, "description": "part of the file"},
}


# --- documents -------------------------------------------------------------------------


def _document_out(document: StoredDocument) -> models.DocumentOut:
    return models.DocumentOut(
        id=document.id,
        name=document.name,
        size=document.size,
        has_report=document.report_file.is_file(),
        has_audio=record_file_in(document.folder),
        speech_cache_bytes=document.speech_cache_bytes,
    )


def _document(state: ServerState, document_id: str) -> StoredDocument:
    document = state.store.get(document_id)
    if document is None:
        raise ApiError(404, "not-found", f"no document {document_id}; open the file again")
    return document


def _job_on(state: ServerState, document_id: str) -> str | None:
    """Why the document can't be changed now: this server's running job works on it."""
    job = state.board.current
    if job is not None and job.document == document_id:
        return f"job {job.id} is working on this document; wait for it"
    return None


def _not_in_use(state: ServerState, document_id: str) -> None:
    reason = _job_on(state, document_id)
    if reason is not None:
        raise ApiError(409, "busy", reason)


def _stored(state: ServerState, store: Any) -> models.DocumentOut:
    try:
        document = store()
    except StoreError as error:
        status = {"unsupported-file": 415, "too-large": 413, "disk-full": 507}.get(error.kind, 500)
        raise ApiError(status, error.kind, str(error)) from error
    return _document_out(document)


@router.post(
    "/documents",
    status_code=201,
    response_model=models.DocumentOut,
    responses=_errors(409, 415, 507, *BODY),
    summary="Open a file",
)
def open_file(state: State, file: Annotated[UploadFile, File()]) -> models.DocumentOut:
    name = file.filename or ""
    current = state.board.current
    in_use = None if current is None else current.document
    return _stored(state, lambda: state.store.store(name, file.file, in_use=in_use))


@router.post(
    "/documents/text",
    status_code=201,
    response_model=models.DocumentOut,
    responses=_errors(409, 415, 507, *BODY),
    summary="Open pasted text",
)
def open_text(state: State, body: models.TextIn) -> models.DocumentOut:
    current = state.board.current
    in_use = None if current is None else current.document
    return _stored(state, lambda: state.store.store_text(body.text, body.name, in_use=in_use))


@router.get(
    "/documents",
    response_model=list[models.DocumentOut],
    responses=_errors(),
    summary="Opened documents",
)
def list_documents(state: State) -> list[models.DocumentOut]:
    return [_document_out(document) for document in state.store.all()]


@router.delete(
    "/documents/{document_id}",
    response_model=models.RemovedOut,
    responses=_errors(404, 409, 500),
    summary="Remove a document, its working folder and, unless kept, its audiobook files",
)
def remove_document(
    state: State,
    document_id: str,
    keep_audiobook: Annotated[
        bool,
        Query(description="true keeps the audiobook files; required, so every removal says"),
    ],
) -> models.RemovedOut:
    """Removes the copy of the file, its analysis, the speech cache and the records, and,
    unless `keep_audiobook`, the audiobook files sci2audio wrote into the project's own
    folders and which are unchanged since (#470, D-751); never anything else. Refused with
    409 while a job works on the document; 500 names what could not be removed, and the
    document then stays listed for another try."""
    document = _document(state, document_id)
    folder = recorded_folder(document.folder, document.id)

    def audiobook(found: StoredDocument) -> AudiobookRemoved:
        project = read_project(found.folder, found.id)
        if keep_audiobook:
            folders = [] if project is None else project.folders()
            return AudiobookRemoved(kept=tuple(Kept(f, "kept-by-choice", f) for f in folders))
        others = [
            other
            for d in state.store.all()
            if d.id != found.id and (other := read_project(d.folder, d.id)) is not None
        ]
        return carry_out(plan(project, state.protected_folders(), others))

    try:
        removed = state.store.remove(
            document_id, busy=lambda: _job_on(state, document_id), audiobook=audiobook
        )
    except DocumentBusyError as error:
        raise ApiError(409, "busy", str(error)) from error
    except RemoveError as error:
        raise ApiError(500, "remove-failed", str(error)) from error
    if removed is None:  # removed meanwhile by another request
        raise ApiError(404, "not-found", f"no document {document_id}; open the file again")
    state.board.forget(document_id)
    done = removed.audiobook or AudiobookRemoved()
    # whole folders first, so the limit cuts files, which the answer counts (R3)
    stayed = sorted(done.kept, key=lambda k: not k.whole)
    return models.RemovedOut(
        id=removed.id,
        name=removed.name,
        freed_bytes=removed.freed_bytes,
        audiobook_folder=None if folder is None else str(folder),
        deleted_files=done.files,
        deleted_bytes=done.bytes,
        kept=[
            models.KeptOut(path=str(k.path), reason=k.reason, folder=str(k.folder))
            for k in stayed[:KEPT_LIMIT]
        ],
        kept_more=max(0, len(stayed) - KEPT_LIMIT),
    )


@router.get(
    "/documents/{document_id}",
    response_model=models.DocumentOut,
    responses=_errors(404),
    summary="One document",
)
def get_document(state: State, document_id: str) -> models.DocumentOut:
    return _document_out(_document(state, document_id))


def _report(state: ServerState, document_id: str) -> dict[str, Any]:
    document = _document(state, document_id)
    try:
        data = json.loads(document.report_file.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as error:
        raise ApiError(
            404, "no-report", f"{document.name} has no pre-analysis yet; start a script job"
        ) from error
    if not isinstance(data, dict):
        raise ApiError(404, "no-report", f"{document.name} has no readable pre-analysis")
    return data


@router.get(
    "/documents/{document_id}/report",
    response_model=dict[str, Any],
    responses=_errors(404),
    summary="The latest pre-analysis report (sci2audio-report v1)",
)
def get_report(state: State, document_id: str) -> dict[str, Any]:
    return _report(state, document_id)


@router.get(
    "/documents/{document_id}/chapters",
    response_model=list[models.ChapterOut],
    responses=_errors(404),
    summary="The chapters of the latest pre-analysis",
)
def get_chapters(state: State, lookup: Lookup, document_id: str) -> list[models.ChapterOut]:
    """Each chapter with its state once the project has a chapter made (#726)."""
    chapters = _report(state, document_id).get("chapters", [])
    states = _chapter_states(lookup, document_id)
    return [
        models.ChapterOut.model_validate(
            {**chapter, "state": None if states is None else states.of(chapter["index"])}
        )
        for chapter in chapters
    ]


def _chapter_states(lookup: Audiobooks, document_id: str) -> ChapterStates | None:
    """The chapter states of a web document's audiobook (`ServerState.chapter_states`):
    none for a command-line audiobook, nothing read. A working folder that can't be listed
    has none, as the old readers read no chapter record there."""
    if document_id.startswith(OUTSIDE_PREFIX):
        return None
    try:
        book = lookup(document_id)
    except OSError:
        return None
    if book is None:
        return None
    record = book.chapter_record
    if record is not None and record.chapters:
        # the old readers fail on a file that is not UTF-8 only on their way past a
        # chapter record with chapters (#1579)
        book.raise_undecodable()
    return book.chapter_states


def _looked_up(
    state: ServerState, lookup: Audiobooks, document_id: str
) -> tuple[str, Audiobook | None] | None:
    """The document's name and its audiobook as this request sees it; None for no such
    document. The audiobook is None when its working folder can't be listed, where the old
    readers found no record or a broken one: no audiobook either way. A file that is not
    UTF-8 raises as the old readers raise (#1579)."""
    try:
        book = lookup(document_id)
    except OSError:
        found = state.listening(document_id)
        return None if found is None else (found.name, None)
    if book is None:
        return None
    book.raise_undecodable()
    return book.name, book


@router.get(
    "/documents/{document_id}/files/{name}",
    response_class=FileResponse,
    responses={**_FILE_ANSWERS, **_errors(404)},
    summary="A file of the latest pre-analysis: the script or the report",
)
def document_file(
    state: State, document_id: str, name: str, download: Download = False
) -> FileResponse:
    """The listening script, `report.json` or `report.md` of the latest pre-analysis, by
    name as written (D-255); they outlast the job that wrote them."""
    document = _document(state, document_id)
    found = next((path for path in document.analysis_files() if path.name == name), None)
    if found is None:
        raise ApiError(404, "not-found", f"{document.name} has no analysis file {name!r}")
    return _file(found, download)


@router.get(
    "/documents/{document_id}/audiobook/{name}",
    response_class=FileResponse,
    responses={**_FILE_ANSWERS, **_errors(404)},
    summary="A file of the document's latest audiobook: an MP3, the M4B or the read-along",
)
def audiobook(
    state: State, lookup: Lookup, document_id: str, name: str, download: Download = False
) -> FileResponse:
    """A file the document's latest audio job wrote, by name as written, for the player
    (#78, D-295): only names its record lists, only from the recorded folder, the project's
    own audiobook folders (D-749), the saved or the default output folder, and only once
    the read-along file there agrees with the record. Range requests answer 206, so the
    player can seek."""
    looked = _looked_up(state, lookup, document_id)
    if looked is None:
        raise ApiError(404, "not-found", f"no document {document_id}")
    title, book = looked
    current = None if book is None else book.plays
    found = None if book is None or current is None else audiobook_file_of(book.work, current, name)
    if found is None:
        raise ApiError(404, "not-found", f"{title} has no audiobook file {name!r}")
    return _file(found, download)


@router.post(
    "/documents/{document_id}/book",
    response_model=models.BookOut,
    responses={
        202: {"model": models.BookOut, "description": "the job that builds it"},
        **_errors(404, *BODY),
        409: {"model": models.BookErrorOut},
    },
    summary="The whole audiobook as one M4B or MP3: the file built before, or a job to build it",
)
def whole_audiobook(
    state: State, lookup: Lookup, document_id: str, body: models.BookIn, response: Response
) -> models.BookOut:
    """The document's whole audiobook as one file of `kind` (#725), built from the chapters
    made, into the folder they are in. A file built before from exactly these chapters
    answers 200 with its name; otherwise a book job builds it (202). Chosen chapters not
    made yet answer 409 `missing-chapters` with their titles, unless `partial_ok`: then
    the file holds the chapters made and is named partial. The file is downloaded from
    `…/audiobook/{name}?download=true`."""
    document = _document(state, document_id)
    if state.board.current is not None:
        raise ApiError(409, "busy", "a job is running; wait until it has finished")
    looked = _looked_up(state, lookup, document_id)
    if looked is None:
        raise ApiError(404, "not-found", f"no document {document_id}; open the file again")
    _, found = looked
    current = None if found is None else found.plays
    if current is None:
        raise ApiError(404, "not-found", f"{document.name} has no audiobook yet")
    book = whole_book(document.folder, current, body.kind)
    if book.missing and not body.partial_ok:
        raise ApiError(
            409,
            "missing-chapters",
            f"these chapters are not made yet: {', '.join(book.missing)}",
            chapters=book.missing,
        )
    if book.name is not None:
        return models.BookOut(name=book.name, partial=bool(book.missing), job=None)
    if not book.buildable:
        raise ApiError(
            409,
            "not-buildable",
            "this audiobook was made by an earlier version of sci2audio; make it again to "
            "download it as one file",
        )
    work = state.book_work(document, current.located.folder, BookKind(body.kind), body.partial_ok)
    with state.store.unchanged(document.id) as still:
        if still is None:
            raise ApiError(404, "not-found", f"no document {document.id}; open the file again")
        try:
            job = state.board.start(
                JobKind.BOOK,
                document.id,
                {"kind": body.kind, "partial_ok": body.partial_ok},
                work,
                cancellable=True,
            )
        except BoardBusyError as error:
            raise ApiError(409, "busy", str(error)) from error
    response.status_code = 202
    return models.BookOut(name=None, partial=bool(book.missing), job=_job_out(job))


@router.get(
    "/documents/{document_id}/figures/{block}/{image}",
    response_class=Response,
    responses={
        200: {
            "content": {"image/png": {}, "image/jpeg": {}, "image/gif": {}, "image/webp": {}},
            "description": "The image",
        },
        **_errors(404),
    },
    summary="A figure, table or formula as the file shows it, for the player",
)
def figure(
    state: State,
    document_id: str,
    block: Annotated[int, Path_(ge=0)],
    image: Annotated[int, Path_(ge=0)],
) -> Response:
    """Image `image` of placeholder block `block` (#293, D-771): a crop of the PDF page
    rendered in the PDF reader's child process, or an EPUB picture read from the book by its
    `ref`. The address holds only numbers: the region or the picture comes from the
    project's own `document.json`, which must name this document, and the file from its own
    copy. A command-line job's come from the file `sci2audio listen` was given, under the same
    checks, rendered for this request and kept nowhere (its folders are read-only, #580)."""
    stored = state.store.get(document_id)
    found = None
    outside = state.listening(document_id) if document_id.startswith(OUTSIDE_PREFIX) else None
    if outside is not None and outside.source is not None:
        try:
            document = load_document(outside.work)
        except PlayerError:
            document = None
        if document is not None:
            found = state.figures.outside_image(
                outside.document, document, block, image, outside.source, outside.work
            )
    if stored is not None:
        try:
            document = load_document(stored.folder)
        except PlayerError:
            document = None
        if document is not None:
            found = state.figures.image(
                document_id,
                document,
                block,
                image,
                stored.source,
                stored.folder,
                lambda: state.store.unchanged(document_id),
            )
    if found is None:
        raise ApiError(404, "not-found", f"no image {image} of block {block} in {document_id}")
    return Response(found.data, media_type=found.media_type)


@router.post(
    "/documents/{document_id}/position",
    status_code=204,
    responses=_errors(404, 409, 503),
    summary="Keep where the person stopped listening to the document's audiobook",
)
def save_position(state: State, lookup: Lookup, document_id: str, given: models.PositionIn) -> None:
    """The player saves the position while it plays, so the next server run can offer to
    continue there (#153). It is kept in the working folder, stamped with the read-along
    file it is a time in. A position the audiobook does not have is refused (422), except
    one a frame's padding past a chapter's end, which is kept as that end (#779); one sent
    by a page drawn for another audiobook than the one there now is refused too (409: the
    audio job ran again while the page stayed open). An audiobook `sci2audio listen` opened
    keeps its position in its working folder too (#154): with the default folders that is
    the file's cache folder, shared with the interface's document of the same file, whose
    Listen page offers the position only for the same read-along file (#381)."""
    looked = _looked_up(state, lookup, document_id)
    if looked is None:
        raise ApiError(404, "not-found", f"no document {document_id}")
    title, book = looked
    current = None if book is None else book.plays
    if book is None or current is None:
        raise ApiError(404, "not-found", f"{title} has no audiobook")
    try:
        stamp = stamp_of(book)
    except OSError as error:
        raise ApiError(404, "not-found", f"{title} has no audiobook") from error
    located = current.located
    if given.audiobook != stamp:
        raise ApiError(409, "other-audiobook", "the audiobook was made again since this page")
    bounds = Bounds.of(located.readalong)
    starts = bounds.starts
    chapter, time = given.chapter, given.time
    if given.index is not None and given.within is not None:
        # the page's own chapter (#726, D-909): a chapter added before it since the page
        # was drawn moved it, not the time inside it
        moved_to = book.place(given.index)
        if moved_to is None or moved_to >= len(starts):
            raise ApiError(422, "no-such-time", "the audiobook has no such chapter")
        chapter, time = moved_to, starts[moved_to] + given.within
    # the place kept at the end of a chapter's file can lie a frame's padding past the
    # chapter's end (#779): it is kept as that end
    position = bounds.settled(Position(chapter, time))
    if not bounds.fits(position):
        raise ApiError(422, "no-such-time", "the audiobook has no such chapter and time")
    chapter, time = position.chapter, position.time
    index = book.index_at(chapter)
    if index is not None:
        position = Position(chapter, time, index, time - starts[chapter])
    try:
        state.positions.save(book.work, book.document, stamp, position)
    except OSError as error:
        raise ApiError(
            503, "not-saved", f"the listening position could not be saved: {error.strerror}"
        ) from error


# ---- the audiobook the captures are placed in (#397) -------------------------------------------
# On the sentence the page reads: the page names the chunk and the audiobook it was drawn
# for, the server takes the sentence from the read-along and the document.


@dataclass(frozen=True)
class _Book:
    """A document's audiobook as the captures see it."""

    listening: Listening
    stamp: str
    sentences: SentenceMap  # the document's sentences in this audiobook (#480, #1540)


def _book(state: ServerState, document_id: str) -> _Book:
    listening = state.listening(document_id)
    if listening is None:
        raise ApiError(404, "not-found", f"no document {document_id}")
    return _book_of(listening)


def _book_or_none(state: ServerState, document_id: str) -> tuple[Listening, _Book | None]:
    """The document, and its audiobook if it has one now (#398): a capture can be removed
    and put back also when its audiobook is gone, so the Captures page never lists one it
    can't remove."""
    listening = state.listening(document_id)
    if listening is None:
        raise ApiError(404, "not-found", f"no document {document_id}")
    try:
        return listening, _book_of(listening)
    except ApiError:
        return listening, None


def _document_or_none(listening: Listening) -> Document | None:
    try:
        return load_document(listening.work)
    except (PlayerError, OSError):
        return None


def _book_of(listening: Listening) -> _Book:
    try:
        sentences, located = audiobook_sentences(
            listening.work, listening.document, listening.folders
        )
        stamp = located.stamp
    except (PlayerError, OSError) as error:
        raise ApiError(404, "not-found", f"{listening.name} has no audiobook") from error
    return _Book(listening, stamp, sentences)


# ---- captures (#397, ADR-008) -----------------------------------------------------------------
# Marks, notes and quotes at the sentence the page reads: the page names the chunk and the
# audiobook it was drawn for, and every change goes through the one locked
# read-modify-write of `CaptureBook.change`. A sentence holds one capture of each type.

_CAPTURE_STATUS = {
    CapturesUnreadable: 409,
    MarkersWaiting: 409,
    CapturedAgain: 409,
    CaptureThere: 409,
    NoteThere: 409,
    CaptureMissing: 404,
    CaptureUndoExpired: 410,
    CaptureLimit: 422,
    TextRefused: 422,
    CaptureError: 503,  # a file it would not read back: nothing is written
}


def _capture_on(
    book: _Book, chunk: int | None, kind: CaptureType, captures: list[Capture]
) -> Capture | None:
    """The capture of `kind` shown on the sentence chunk `chunk` is a piece of, if any."""
    if chunk is None:
        return None
    first = book.sentences.first(chunk)
    of_kind = [c for c in captures if c.type is kind]
    return next((p.capture for p in place(of_kind, book.sentences) if p.chunk == first), None)


def _capture_out(book: _Book | None, capture: Capture) -> models.CaptureOut:
    (placed,) = place([capture], None if book is None else book.sentences)
    return models.CaptureOut(
        id=capture.id,
        type=capture.type.value,
        created=capture.created,
        changed=capture.changed,
        sentence=capture.anchor.text,
        text=capture.text,
        chunk=placed.chunk,
        state=placed.placement,
        page=None if book is None else _capture_page(book.sentences.document, capture),
    )


def _capture_page(document: Document, capture: Capture) -> int | None:
    """The PDF page on which the capture's sentence starts, found as the files find it
    (#399), so the toast (#888) and a saved file name the same page; None without pages."""
    if document.content.source.format is not SourceFormat.PDF:
        return None
    where = finder(document)(capture.anchor)
    return None if where is None else PageFinder(document).page(*where)


def _capturing[T](change: Callable[[], T]) -> T:
    """Run a change of the captures file, with its refusals as answers."""
    try:
        return change()
    except CaptureError as error:
        status = next(s for kind, s in _CAPTURE_STATUS.items() if isinstance(error, kind))
        raise ApiError(status, error.kind, str(error)) from error
    except OSError as error:
        raise ApiError(
            503, "captures-not-saved", f"the captures could not be saved: {error.strerror}"
        ) from error


def _seal(
    state: ServerState, document_id: str, capture_id: str, record: models.CaptureRecord
) -> str:
    """An HMAC over the document, the id and every field of the record but its seal: the
    page holds the record, so without it a PUT could write any capture it made up (#704)."""
    fields = record.model_dump(exclude={"seal"})
    message = json.dumps([document_id, capture_id, fields], sort_keys=True, ensure_ascii=False)
    return hmac.new(state.seal_key, message.encode("utf-8"), hashlib.sha256).hexdigest()


def _held_out(
    state: ServerState, document_id: str, book: _Book | None, capture: Capture, at: int
) -> models.CaptureHeldOut:
    """The capture as the page shows it, with the whole record, its place and the seal,
    which the Captures page holds on to so that Restore can write it back (#704)."""
    a = capture.anchor
    record = models.CaptureRecord(
        type=capture.type.value,
        created=capture.created,
        changed=capture.changed,
        anchor=models.AnchorRecord(block=a.block, start=a.start, end=a.end, text=a.text),
        text=capture.text,
        at=at,
    )
    record.seal = _seal(state, document_id, capture.id, record)
    return models.CaptureHeldOut(**_capture_out(book, capture).model_dump(), record=record)


def _clash_of(listening: Listening, book: _Book | None) -> Callable[[Capture, list[Capture]], bool]:
    """Whether the capture's sentence has a capture of its type again: in this audiobook,
    or with none, in the document."""

    def clash(capture: Capture, captures: list[Capture]) -> bool:
        if any(c.anchor == capture.anchor and c.type is capture.type for c in captures):
            return True
        if book is None:  # no audiobook to place it in: its sentence in the document
            of_kind = [c.anchor for c in captures if c.type is capture.type]
            return same_sentence(capture.anchor, of_kind, _document_or_none(listening))
        (placed,) = place([capture], book.sentences)
        return _capture_on(book, placed.chunk, capture.type, captures) is not None

    return clash


_CAPTURE_ID = Annotated[str, Path_(pattern=r"^[0-9a-f]{16}$", description="the capture's id")]


@router.post(
    "/documents/{document_id}/captures",
    status_code=201,
    responses={
        200: {"model": models.CaptureOut, "description": "the sentence's capture of that type"},
        **_errors(404, 409, 503),
    },
    summary="Capture a mark, a note or a quote at a sentence of the document's audiobook",
)
def add_capture(
    state: State, document_id: str, given: models.CaptureIn, response: Response
) -> models.CaptureOut:
    """A capture on the sentence the page reads: chunk `chunk` of the audiobook the page was
    drawn for (409 if it was made again since). A sentence that has a mark or a quote
    answers it unchanged (200), and the page toggles; a new note on a sentence that has one
    is refused (409 `note-exists`), so its text is never dropped."""
    book = _book(state, document_id)
    if given.audiobook != book.stamp:
        raise ApiError(409, "other-audiobook", "the audiobook was made again since this page")
    try:
        anchor = book.sentences.anchor(given.chunk)
    except SpanError:
        raise ApiError(422, "no-such-sentence", "the audiobook has no such sentence") from None
    kind = CaptureType(given.type)
    listening = book.listening
    capture, new = _capturing(
        lambda: state.captures.add(
            listening.work,
            listening.document,
            kind,
            anchor,
            given.text,
            lambda captures: _capture_on(book, given.chunk, kind, captures),
        )
    )
    if not new:
        response.status_code = 200
    return _capture_out(book, capture)


@router.patch(
    "/documents/{document_id}/captures/{capture_id}",
    responses=_errors(404, 409, 503),
    summary="Change a note's text",
)
def write_capture_note(
    state: State, document_id: str, capture_id: _CAPTURE_ID, given: models.CaptureTextIn
) -> models.CaptureOut:
    """Plain text, at most 4000 characters; a note without text is removed instead."""
    book = _book(state, document_id)
    listening = book.listening
    capture = _capturing(
        lambda: state.captures.write_note(
            listening.work, listening.document, capture_id, given.text
        )
    )
    return _capture_out(book, capture)


@router.delete(
    "/documents/{document_id}/captures/{capture_id}",
    responses=_errors(404, 409, 503),
    summary="Remove a capture",
)
def remove_capture(
    state: State, document_id: str, capture_id: _CAPTURE_ID
) -> models.CaptureHeldOut:
    """It leaves the file at once; this server keeps it for 10 minutes (the last 20 of the
    document) so the page's Undo can put it back (ADR-008 2.1 item 6). The answer holds the
    whole capture and its place, which the Captures page keeps until it is left, for its
    Restore (#704). A document without an audiobook now answers it with state
    `no-audiobook`."""
    listening, book = _book_or_none(state, document_id)
    capture, at = _capturing(
        lambda: state.captures.remove_at(listening.work, listening.document, capture_id)
    )
    return _held_out(state, document_id, book, capture, at)


@router.put(
    "/documents/{document_id}/captures/{capture_id}",
    responses=_errors(404, 409, 503, *BODY),
    summary="Write a removed capture back as it was (Restore on the Captures page)",
)
def write_capture_back(
    state: State, document_id: str, capture_id: _CAPTURE_ID, given: models.CaptureRecord
) -> models.CaptureHeldOut:
    """The capture a removal of this server run answered, written back unchanged at its
    place in the file (or last, if the file holds fewer now), however long ago it was
    removed: the page held it, not this server (#704). 422 `restore-unsealed` for a record
    without this run's seal or changed since (one a page made up, or from an earlier run);
    the same capture there already changes nothing; 409 `captured-again` if its sentence
    has a capture of its type again, `capture-there` if its id holds another capture now;
    503 if it could not be written (the file stays as it was)."""
    listening, book = _book_or_none(state, document_id)
    if not hmac.compare_digest(given.seal, _seal(state, document_id, capture_id, given)):
        raise ApiError(
            422, "restore-unsealed", "only a capture this server removed can be written back"
        )
    a = given.anchor
    try:
        capture = Capture(
            capture_id,
            CaptureType(given.type),
            given.created,
            given.changed,
            Anchor(a.block, a.start, a.end, a.text),
            given.text,
        )
    except CaptureFormatError as error:
        raise ApiError(422, "invalid", str(error)) from error
    back, at = _capturing(
        lambda: state.captures.write_back(
            listening.work, listening.document, capture, given.at, _clash_of(listening, book)
        )
    )
    return _held_out(state, document_id, book, back, at)


@router.post(
    "/documents/{document_id}/captures/{capture_id}/restore",
    status_code=201,
    responses=_errors(404, 409, 410, 503),
    summary="Put back a capture removed in the last 10 minutes (Undo)",
)
def restore_capture(
    state: State, document_id: str, capture_id: _CAPTURE_ID
) -> models.CaptureHeldOut:
    """The capture comes back unchanged, at its place in the file, from what this server
    kept: 410 once it no longer holds it (10 minutes, a restart, 20 later removals), 409 if
    its sentence has a capture of its type again."""
    listening, book = _book_or_none(state, document_id)
    capture, at = _capturing(
        lambda: state.captures.restore_at(
            listening.work, listening.document, capture_id, _clash_of(listening, book)
        )
    )
    return _held_out(state, document_id, book, capture, at)


FULL_DISK = frozenset({errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC)})

_IS_WINDOWS = sys.platform == "win32"
"""Only Windows refuses to replace a file another program holds open (#1003)."""

_HELD_OPEN = frozenset({5, 32, 33})
"""Windows' answers to a replace of a file another program holds open: access denied,
sharing violation, lock violation."""


def _held_open(error: PermissionError, target: Path) -> bool:
    """Whether a refused replace of `target` means another program holds it open. On
    macOS and Linux an open file never blocks a replace, so there it never does; Windows
    says access denied for a read-only file too, which nothing holds (#1003)."""
    winerror = getattr(error, "winerror", None)
    if not _IS_WINDOWS or winerror not in _HELD_OPEN:
        return False
    return winerror != 5 or os.access(target, os.W_OK)


@router.post(
    "/captures/export",
    status_code=201,
    responses={
        **_errors(404, 500, 507, *BODY),
        403: {
            "model": models.ExportRefusedOut,
            "description": "may not write into the folder, or not replace the file",
        },
        409: {"model": models.ExportExistsOut, "description": "a file of that name is there"},
        423: {"model": models.ExportHeldOut, "description": "another program holds the file"},
    },
    summary="Save the captures as a Markdown, RIS or CSV file in a folder",
)
def export_captures_file(
    request: Request, state: State, given: models.CaptureExportIn
) -> models.CaptureExportOut:
    """The captures the Captures page shows (`type`, `document`), in reading order, as
    `<folder>/<name>.<format>`: the document's title for one document, else "Captures" in
    the page's language (#399, ADR-008 2.1 item 7). A file of that name is never replaced
    without `overwrite` (409 `export-exists`, nothing written), and `overwrite` replaces only
    the `file` the 409 answer named: if the request would write another file now, that one
    is written only if it is not there, else asked about (#975). A file another program
    holds open is named (423 `export-file-held`, #990), not the folder, and so is a
    replace refused for another reason (403 `export-file-refused`, #1003); the file is
    written whole or not at all. No network call."""
    folder = Path(given.folder)
    if not given.folder or not folder.is_absolute():
        raise ApiError(422, "export-folder-needed", f"the folder must be a full path: {folder}")
    documents, count, s = _shown(request, state, given.type, given.document)
    form = ExportFormat(given.format)
    name = exports.stem(s, documents, bool(given.document))
    file = f"{name}.{form.value}"
    there = ApiError(
        409,
        "export-exists",
        f"{file} is in {folder} already; it is replaced only when asked to",
        fields={"file": file, "folder": str(folder)},
    )
    overwrite = given.overwrite and given.file == file
    try:
        if (folder / file).is_dir():  # never offered to be replaced: it is no export
            raise IsADirectoryError(errno.EISDIR, "a folder has the file's name", file)
        # a yes for another file (the language or a title changed since) replaces nothing:
        # this file is written only if it is not there, else the person is asked about it
        path = export_captures(
            folder,
            name,
            form,
            documents,
            overwrite=overwrite,
            labels=exports.labels(s),
        )
    except FileExistsError as error:
        raise there from error
    except OSError as error:
        raise _not_saved(error, file, folder, replacing=overwrite) from error
    return models.CaptureExportOut(file=path.name, folder=str(folder), path=str(path), count=count)


def _shown(
    request: Request, state: ServerState, kind: str, document: str
) -> tuple[list[ExportedDocument], int, Strings]:
    """The documents with the captures the Captures page shows for its filters, how many
    captures that is, and the page's strings; 404 for a document it does not list, 422
    `export-empty` when none is shown."""
    if document and document not in exports.keys(state):
        raise ApiError(404, "not-found", f"no document {document}")
    documents = exports.exported(state, kind, document)
    count = sum(len(found.captures) for found in documents)
    if not count:
        raise ApiError(422, "export-empty", "no captures are shown, so there is nothing to save")
    return documents, count, strings_of(request)


def _not_saved(error: OSError, file: str, folder: Path, *, replacing: bool) -> ApiError:
    """The answer to a write of `file` into `folder` that failed, for the folder export and
    Save as… alike; `replacing`: the person said yes to replacing a file of that name."""
    if isinstance(error, IsADirectoryError):
        return ApiError(422, "export-name-is-folder", f"{folder} holds a folder named {file}")
    if isinstance(error, (NotADirectoryError, FileNotFoundError)):
        return ApiError(422, "export-folder-missing", f"{folder} is not a folder: {error.strerror}")
    if isinstance(error, PermissionError):
        if replacing and error.filename2 is not None:
            # the folder took the new file; only moving it into the old one's place was refused
            named = {"file": file, "folder": str(folder)}
            if _held_open(error, folder / file):
                return ApiError(
                    423,
                    "export-file-held",
                    f"could not replace {file}, perhaps open in another program: {error.strerror}",
                    fields=named,
                )
            return ApiError(
                403,
                "export-file-refused",
                f"may not replace {file} in {folder}: {error.strerror}",
                fields=named,
            )
        return ApiError(
            403, "export-folder-refused", f"may not write into {folder}: {error.strerror}"
        )
    if error.errno in FULL_DISK:
        return ApiError(507, "disk-full", f"could not save {file}: {error.strerror}")
    if error.errno == errno.ENAMETOOLONG:
        return ApiError(
            422, "export-name-too-long", f"{folder / file} is too long: {error.strerror}"
        )
    return ApiError(500, "export-failed", f"could not save {file}: {error.strerror or error}")


@router.post(
    "/captures/save-as",
    status_code=201,
    response_model=models.CaptureExportOut,
    responses={
        204: {"description": "cancelled in the save dialog: nothing was written"},
        **_errors(404, 500, 503, 507, *BODY),
        403: {
            "model": models.ExportRefusedOut,
            "description": "may not write into the folder, or not replace the file",
        },
        409: {
            "model": models.ErrorOut,
            "description": "no app window to open a save dialog in, or one is open already",
        },
        423: {"model": models.ExportHeldOut, "description": "another program holds the file"},
    },
    summary="Save the captures as a file chosen in the app window's save dialog",
)
def save_captures_as(request: Request, state: State, given: models.CaptureSaveAsIn) -> Any:
    """Save as… in the app window (#1049): the server opens the system's save dialog through
    the window it owns, suggesting the name the folder export gives, and writes the file
    chosen there whole or not at all, with the folder export's bytes. The page names no
    path and gets no power to pick one. The dialog asks before a file that is there is
    chosen, which is the person's yes to replacing it. Cancel answers 204 and writes
    nothing. `save-dialog-unavailable`: 409 without an app window (a plain browser
    downloads `/captures/file` instead), 503 when the dialog fails; 409 `save-dialog-open`
    while one is open; a file held open, a refused write, a full disk or a folder gone
    answer as the folder export does. No network call."""
    dialog = state.save_dialog
    if dialog is None:
        raise ApiError(
            409, "save-dialog-unavailable", "there is no app window to open a save dialog in"
        )
    documents, count, s = _shown(request, state, given.type, given.document)
    form = ExportFormat(given.format)
    name = f"{exports.stem(s, documents, bool(given.document))}.{form.value}"
    if not state.dialog_open.acquire(blocking=False):
        raise ApiError(409, "save-dialog-open", "a save dialog is open already")
    try:
        chosen = dialog.ask(name)
    except Exception as error:  # the engine's own failure: said, and nothing is written
        raise ApiError(
            503, "save-dialog-unavailable", f"the save dialog failed: {error}"
        ) from error
    finally:
        state.dialog_open.release()
    if chosen is None:
        return Response(status_code=204)
    if not chosen.is_absolute():
        raise ApiError(
            503, "save-dialog-unavailable", f"the save dialog gave no full path: {chosen}"
        )
    try:
        path = save_captures(chosen, form, documents, labels=exports.labels(s))
    except OSError as error:
        raise _not_saved(error, chosen.name, chosen.parent, replacing=True) from error
    return models.CaptureExportOut(
        file=path.name, folder=str(path.parent), path=str(path), count=count
    )


_EXPORT_MEDIA = {
    ExportFormat.MARKDOWN: "text/markdown; charset=utf-8",
    ExportFormat.CSV: "text/csv; charset=utf-8",
    ExportFormat.RIS: "application/x-research-info-systems",
}


def _attachment(name: str) -> str:
    """A Content-Disposition that saves the file as `name` (RFC 6266): the UTF-8 name, and
    a plain one beside it for a reader that knows only that."""
    plain = "".join(c if c.isascii() and c.isprintable() and c not in '"\\' else "_" for c in name)
    return f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name, safe='')}"


@router.get(
    "/captures/file",
    response_class=Response,
    responses={
        200: {
            "content": {media: {} for media in _EXPORT_MEDIA.values()},
            "description": "the file, as an attachment under the folder export's name",
        },
        **_errors(404),
    },
    summary="The file of the captures shown, to download (Save as… in a browser)",
)
def captures_file(
    request: Request,
    state: State,
    format: Annotated[Literal["md", "ris", "csv"], Query()],
    type: Annotated[Literal["all", "note", "quote", "mark"], Query()] = "all",
    document: Annotated[str, Query(max_length=200)] = "",
) -> Response:
    """Save as… without an app window (#1049): the bytes the folder export writes, as a
    download the browser saves under the same name. Reads only; no network call."""
    documents, _, s = _shown(request, state, type, document)
    form = ExportFormat(format)
    name = f"{exports.stem(s, documents, bool(document))}.{form.value}"
    data = export_text(form, documents, exports.labels(s))
    return Response(
        data, media_type=_EXPORT_MEDIA[form], headers={"Content-Disposition": _attachment(name)}
    )


@router.get(
    "/captures/markdown",
    response_model=models.CaptureTextOut,
    responses=_errors(404, 422),
    summary="The Markdown text of the captures shown, for Copy",
)
def captures_markdown(
    request: Request,
    state: State,
    type: Annotated[Literal["all", "note", "quote", "mark"], Query()] = "all",
    document: Annotated[str, Query(max_length=200)] = "",
) -> models.CaptureTextOut:
    """What the Markdown file of the same filters holds (#1048): the page writes it to the
    clipboard, so it never needs a folder. Reads only; no network call."""
    if document and document not in exports.keys(state):
        raise ApiError(404, "not-found", f"no document {document}")
    documents = exports.exported(state, type, document)
    count = sum(len(found.captures) for found in documents)
    if not count:
        raise ApiError(422, "export-empty", "no captures are shown, so there is nothing to copy")
    text = markdown_text(documents, exports.labels(strings_of(request)))
    return models.CaptureTextOut(text=text, count=count)


@router.delete(
    "/documents/{document_id}/chunks",
    status_code=204,
    responses=_errors(404, 409),
    summary="Remove the kept speech chunks of a document",
)
def clean_chunks(state: State, document_id: str) -> None:
    """The next audio job of this document speaks everything again (D-158, D-209)."""
    document = _document(state, document_id)
    _not_in_use(state, document_id)
    try:
        clean_work_folder(document.folder)
    except JobBusyError as error:  # another process holds the working folder
        raise ApiError(409, "busy", str(error)) from error
    except OSError as error:
        raise ApiError(500, "clean-failed", f"could not remove the chunks: {error}") from error


# --- settings --------------------------------------------------------------------------


def _settings_model(settings: JobSettings) -> models.SettingsModel:
    return models.SettingsModel(
        language=settings.language,
        switched_off=sorted(settings.switched_off),
        voice=settings.voice,
        speed=settings.speed,
        letter_pace=cast(models.LetterPace, settings.letter_pace),
        subtitles=settings.subtitles,
        output_folder=None if settings.output_folder is None else str(settings.output_folder),
    )


def _folder(text: str | None) -> Path | None:
    if text is None or text == "":
        return None
    if "\0" in text:
        raise ApiError(422, "invalid", "output_folder must not contain a NUL character")
    folder = Path(text)
    if not folder.is_absolute():
        raise ApiError(422, "invalid", f"output_folder must be a full path, got {text!r}")
    return folder


def _voice(voice: str) -> str:
    if voice and voice not in {info.id for info in VOICES}:
        raise ApiError(422, "invalid", f"unknown voice {voice!r}")
    return voice


def _job_settings(**fields: Any) -> JobSettings:
    try:
        return JobSettings(**fields)
    except (TypeError, ValueError) as error:
        raise ApiError(422, "invalid", str(error)) from error


def _voice_list() -> list[models.VoiceOut]:
    return [
        models.VoiceOut(id=v.id, name=v.name, language=v.language, gender=v.gender) for v in VOICES
    ]


@router.get(
    "/settings",
    response_model=models.SettingsOut,
    responses=_errors(),
    summary="The saved settings",
)
def get_settings(state: State) -> models.SettingsOut:
    settings, warnings = load_settings(state.config.config_file)
    return models.SettingsOut(
        settings=_settings_model(settings),
        warnings=warnings,
        categories=[
            models.CategoryOut(id=str(c), label=c.label, on_by_default=c.on_by_default)
            for c in Category
        ],
        speed=models.SpeedRange(min=MIN_SPEED, max=MAX_SPEED),
        voices=_voice_list(),
        default_voice=DEFAULT_VOICE,
        default_output_folder=str(state.config.output_folder),
    )


@router.put(
    "/settings",
    response_model=models.SettingsModel,
    responses=_errors(507, *BODY),
    summary="Save the settings",
)
def put_settings(state: State, body: models.SettingsModel) -> models.SettingsModel:
    settings = _job_settings(
        language=body.language,
        switched_off=frozenset(body.switched_off),
        voice=_voice(body.voice),
        speed=body.speed,
        letter_pace=body.letter_pace,
        subtitles=body.subtitles,
        output_folder=_folder(body.output_folder),
    )
    try:
        save_settings(settings, state.config.config_file)
    except OSError as error:
        raise ApiError(
            507, "disk-full", f"could not save the settings: {error.strerror}"
        ) from error
    return _settings_model(settings)


def _updates(state: ServerState) -> models.UpdatesOut:
    found = state.updates.state()
    return models.UpdatesOut(
        enabled=found.enabled,
        checked_at=found.checked_at,
        outcome=None if found.outcome is None else found.outcome.value,
        latest=found.latest,
        release_url=state.updates.release_url(),
    )


@router.get(
    "/updates",
    response_model=models.UpdatesOut,
    responses=_errors(),
    summary="The update check",
)
def get_updates(state: State) -> models.UpdatesOut:
    return _updates(state)


@router.put(
    "/updates",
    response_model=models.UpdatesOut,
    responses=_errors(507, *BODY),
    summary="Turn the update check on or off",
    description="On: at most one request a day to the release source (#217); off by default.",
)
def put_updates(state: State, body: models.UpdatesIn) -> models.UpdatesOut:
    try:
        state.updates.set_enabled(body.enabled)
    except OSError as error:
        raise ApiError(
            507, "disk-full", f"could not save the choice: {error.strerror or error}"
        ) from error
    return _updates(state)


@router.put(
    "/player/speed",
    response_model=models.PlayerSpeed,
    responses=_errors(*BODY),
    summary="Keep the player's speed for the next Listen page",
)
def put_player_speed(body: models.PlayerSpeed, response: Response) -> models.PlayerSpeed:
    """The player keeps its playback speed in a cookie like the appearance (#651, D-671):
    a choice of the interface that grants nothing, set here so it stays HttpOnly."""
    speed = known_player_speed(repr(body.speed)) or 1.0
    response.set_cookie(
        PLAYER_SPEED_COOKIE,
        player_speed_text(speed),
        max_age=COOKIE_AGE,
        path="/",
        samesite="strict",
        httponly=True,
    )
    return models.PlayerSpeed(speed=speed)


# --- jobs ------------------------------------------------------------------------------


def _merged(saved: JobSettings, given: models.JobSettingsIn) -> JobSettings:
    """The saved settings with the job's own choices on top (D-200)."""
    return _job_settings(
        language=saved.language if given.language is None else given.language,
        switched_off=saved.switched_off
        if given.switched_off is None
        else frozenset(given.switched_off),
        chapters=None if given.chapters is None else tuple(given.chapters),
        voice=saved.voice if given.voice is None else _voice(given.voice),
        speed=saved.speed if given.speed is None else given.speed,
        letter_pace=saved.letter_pace if given.letter_pace is None else given.letter_pace,
        subtitles=saved.subtitles if given.subtitles is None else given.subtitles,
        output_folder=saved.output_folder
        if given.output_folder is None
        else _folder(given.output_folder),
        # one job's choice, like the chapters: the saved settings never hold it (#688)
        plugins=given.plugins is not False,
    )


def _settings_data(settings: JobSettings) -> dict[str, Any]:
    return {
        "language": settings.language,
        "switched_off": sorted(str(c) for c in settings.switched_off),
        "chapters": chapters_data(settings.chapters),
        "voice": settings.voice,
        "speed": settings.speed,
        "letter_pace": settings.letter_pace,
        "subtitles": settings.subtitles,
        "output_folder": None if settings.output_folder is None else str(settings.output_folder),
        # only when off, as the job's record writes it (#667), so a job with them reads as
        # before; Resume and Make it again send these back and so keep it (#688)
        **({} if settings.plugins else {"plugins": False}),
    }


def _job(state: ServerState, job_id: str) -> JobRecord:
    job = state.board.get(job_id)
    if job is None:
        raise ApiError(404, "not-found", f"no job {job_id} in this run of sci2audio")
    return job


def _job_out(job: JobRecord) -> models.JobOut:
    return models.JobOut.model_validate(job.snapshot())


@router.post(
    "/jobs",
    status_code=202,
    response_model=models.JobOut,
    responses=_errors(404, 409, *BODY),
    summary="Start a job",
)
def start_job(state: State, body: models.JobIn) -> models.JobOut:
    document = _document(state, body.document)
    saved, _ = load_settings(state.config.config_file)
    settings = _merged(saved, body.settings)
    if body.kind == "audio":
        work = state.audio_work(document, settings, body.overwrite, body.keep_settings)
        kind = JobKind.AUDIO
    else:
        work = script_work(state.runner, document, settings)
        kind = JobKind.SCRIPT
    # the check and the start are one step against a removal (D-356): either the job runs
    # before the removal looks for one (409 there), or the removal began and this is 404
    with state.store.unchanged(document.id) as still:
        if still is None:
            raise ApiError(404, "not-found", f"no document {document.id}; open the file again")
        try:
            job = state.board.start(
                kind,
                document.id,
                _settings_data(settings),
                work,
                cancellable=kind is JobKind.AUDIO,
                overwrite=kind is JobKind.AUDIO and body.overwrite,
                keep_settings=kind is JobKind.AUDIO and body.keep_settings,
            )
        except BoardBusyError as error:
            raise ApiError(409, "busy", str(error)) from error
    return _job_out(job)


@router.get(
    "/jobs", response_model=list[models.JobOut], responses=_errors(), summary="Jobs of this run"
)
def list_jobs(state: State) -> list[models.JobOut]:
    return [_job_out(job) for job in state.board.all()]


@router.get(
    "/jobs/{job_id}", response_model=models.JobOut, responses=_errors(404), summary="One job"
)
def get_job(state: State, job_id: str) -> models.JobOut:
    return _job_out(_job(state, job_id))


@router.post(
    "/jobs/{job_id}/cancel",
    status_code=202,
    response_model=models.JobOut,
    responses=_errors(404, 409),
    summary="Ask a job to stop",
)
def cancel_job(state: State, job_id: str) -> models.JobOut:
    job = _job(state, job_id)
    if job.state is not JobState.RUNNING:
        raise ApiError(409, "finished", f"job {job_id} has already ended")
    if not job.cancellable:
        raise ApiError(
            409, "not-cancellable", "a pre-analysis takes seconds and can't be stopped; wait"
        )
    state.board.cancel(job_id)
    return _job_out(job)


_JOB = {"$ref": "#/components/schemas/JobOut"}
# one event of the stream (Open API 3.1: the schema of an event stream describes one event)
EVENT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["event", "data"],
    "properties": {
        "event": {"enum": ["snapshot", "progress", "end"]},
        "data": {"type": "string", "contentMediaType": "application/json"},
    },
    "if": {"properties": {"event": {"const": "progress"}}},
    "then": {
        "properties": {"data": {"contentSchema": {"type": ["object", "null"]}}},
    },
    "else": {"properties": {"data": {"contentSchema": _JOB}}},
}


def _event(name: str, data: Any) -> bytes:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode()


@router.get(
    "/jobs/{job_id}/events",
    response_class=StreamingResponse,
    responses={
        200: {
            "content": {"text/event-stream": {"schema": EVENT_SCHEMA}},
            "description": "snapshot, then progress events, then one end event (D-201)",
        },
        **_errors(404),
    },
    summary="Progress as server-sent events",
)
async def job_events(state: State, job_id: str) -> StreamingResponse:
    job = _job(state, job_id)

    async def stream() -> AsyncIterator[bytes]:
        sent = job.version
        snapshot = job.snapshot()
        yield _event("snapshot", snapshot)
        beat = time.monotonic()
        while True:
            if snapshot["state"] != JobState.RUNNING:
                yield _event("end", snapshot)
                return
            if state.stopping.is_set():
                return
            await asyncio.sleep(POLL)
            if job.version != sent:
                sent = job.version
                snapshot = job.snapshot()
                if snapshot["state"] == JobState.RUNNING:
                    yield _event("progress", snapshot["progress"])
                beat = time.monotonic()
            elif time.monotonic() - beat >= KEEP_ALIVE:
                yield b": keep-alive\n\n"
                beat = time.monotonic()

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"x-accel-buffering": "no"}
    )


@router.get(
    "/jobs/{job_id}/files/{name}",
    response_class=FileResponse,
    responses={**_FILE_ANSWERS, **_errors(404)},
    summary="A file the job wrote",
)
def job_file(state: State, job_id: str, name: str, download: Download = False) -> FileResponse:
    job = _job(state, job_id)
    file = job.file(name)
    if file is None or not file.path.is_file():
        raise ApiError(404, "not-found", f"job {job_id} wrote no file {name!r}")
    return _file(file.path, download)


def _file(path: Path, download: bool) -> FileResponse:
    """A file as the browser shows it (`inline`) or saves it (`download`, D-255)."""
    media_type = MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream")
    disposition = "attachment" if download else "inline"
    return FileResponse(
        path, media_type=media_type, filename=path.name, content_disposition_type=disposition
    )


# --- voices ----------------------------------------------------------------------------


def plan_hosts(urls: list[str]) -> list[str]:
    """The hosts the voice download talks to, then where they redirect (D-141)."""
    hosts = sorted({urlsplit(url).hostname or "" for url in urls} - {""})
    return [*hosts, *(REDIRECTS[host] for host in hosts if host in REDIRECTS)]


@router.get(
    "/voices",
    response_model=models.VoicesOut,
    responses=_errors(),
    summary="Voices and the voice download",
)
def get_voices(state: State) -> models.VoicesOut:
    plan = download_plan()
    missing = missing_files(state.config.models_dir)
    return models.VoicesOut(
        voices=_voice_list(),
        default_voice=DEFAULT_VOICE,
        installed=not missing,
        installed_languages=list(installed_languages(state.config.models_dir, lambda _: missing)),
        plan=models.PlanOut(
            digest=plan_digest(plan),
            total_bytes=plan.total_bytes,
            missing_bytes=sum(file.size for file in missing),
            licences=list(plan.licences),
            hosts=plan_hosts([file.url for file in plan.files]),
            files=[
                models.PlanFileOut(
                    url=f.url, target=f.target, size=f.size, sha256=f.sha256, licence=f.licence
                )
                for f in plan.files
            ],
        ),
    )


@router.post(
    "/voices/download",
    status_code=202,
    response_model=models.JobOut,
    responses=_errors(409, *BODY),
    summary="Download the voice files, with the person's consent",
)
def download_voices(state: State, body: models.DownloadIn) -> models.JobOut:
    if not body.consent:
        raise ApiError(422, "no-consent", "the voice download needs the person's consent")
    if body.plan != plan_digest(download_plan()):
        raise ApiError(409, "stale-plan", "the download changed since it was shown; show it again")
    work = voices_work(state.config.models_dir, state.fetch)
    try:
        job = state.board.start(JobKind.VOICES, None, None, work, cancellable=True)
    except BoardBusyError as error:
        raise ApiError(409, "busy", str(error)) from error
    return _job_out(job)


@router.post(
    "/voices/preview",
    status_code=202,
    response_model=models.JobOut,
    responses=_errors(409, *BODY),
    summary="Speak a preview sentence with one voice at one speed",
)
def preview_voice(state: State, body: models.PreviewIn) -> models.JobOut:
    """A preview job (D-249): its one file is the WAV to play. The voice stays loaded
    afterwards for the next preview and the audio job (D-250)."""
    text = " ".join(body.text.split())
    if not text:
        raise ApiError(422, "invalid", "text: the preview sentence is empty")
    settings = _job_settings(
        voice=_voice(body.voice), speed=body.speed, letter_pace=body.letter_pace
    )
    pack = voice_pack(settings.voice or DEFAULT_VOICE)
    if pack not in installed_languages(state.config.models_dir, missing_files):
        raise ApiError(409, "voice-missing", "the voice is not installed yet; download it first")
    work = state.preview_work(text, settings.voice, settings.speed, settings.letter_speed)
    try:
        job = state.board.start(
            JobKind.PREVIEW,
            None,
            {
                "voice": settings.voice,
                "speed": settings.speed,
                "letter_pace": settings.letter_pace,
            },
            work,
            cancellable=False,
        )
    except BoardBusyError as error:
        raise ApiError(409, "busy", str(error)) from error
    return _job_out(job)
