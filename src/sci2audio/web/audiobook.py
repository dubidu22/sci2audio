"""The audiobook of a document, now, as the web asks it (#1532, #1534, #1539): one object for
each document in each request.

A page, a route or a job thread gets one `Audiobook` and reads plain fields off it. What
they say is the app's judgement of the app's own records (`app.audiobook`, where the
audiobook state, what plays, the chapter states, the stamps and today's four answers are
worked out); this module adds what only the web knows: where to look and what the web's own
records say.

Where the audiobook may be follows D-295, D-749 and D-750 (archived in
`governance/kb/decision-log.md`): the web keeps a small record of its own, `audiobook.json`,
checked before use; the candidate folders are, in this order, the folder it records, the
project's own audiobook folders newest first (`project.json`), the saved output folder and
the server's default; an audiobook the command line made is looked for only in the one
folder given. A folder is specific to the machine, so it is the web's record that keeps it,
never the app's (D-295); the app's records are judged in `app`.

What is remembered: within one request, each record and each file at most once (the app's
`Disk` and the web's records, owned by the request's `Audiobooks`); across requests only
file digests and parsed read-along files, by file version (`FileMemory`, held by the
server's state). An object reads its records when it is made, so it does not see a write
made after that: a job thread builds a fresh one after a write (`audiobook_of`).

The last section writes: the web's own record, `audiobook.json`, at the two moments an
audio job writes it (while it runs, and once it is done, when a listening position kept in
another audiobook is forgotten), so that reading and writing it are in one place.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable, Iterable, Mapping, Sequence
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import Depends, Request

from sci2audio.app import JobSettings
from sci2audio.app import audiobook as app
from sci2audio.app.audiobook import Current, Disk, Located, Made, Records
from sci2audio.web.config import OUTSIDE_PREFIX
from sci2audio.web.jobs import JobKind
from sci2audio.web.player import RECORD, PositionSaves, web_record_of, write_record
from sci2audio.web.project import read_project

if TYPE_CHECKING:
    from sci2audio.web.state import ServerState


# ---- the web's own records, read -----------------------------------------------------------


class WebRecords:
    """The web's own records in one working folder as one request reads them, each once,
    when this is made: the folder its record names and what it says an unfinished run makes
    the book with (`audiobook.json`, D-295, #724), and the project's own audiobook folders
    (`project.json`, D-749). They are read right after the app's records (`Records`), as
    they were read with them. A record that is missing, broken or not this document's reads
    as none; making this never raises."""

    def __init__(self, work: Path, document_id: str) -> None:
        self.work = work
        self.document_id = document_id
        self.recorded_folder, self.made = self._web()
        project = read_project(work, document_id)
        # the project's own audiobook folders, newest first (D-749)
        self.own_folders: tuple[Path, ...] = (
            () if project is None else tuple(reversed(project.folders()))
        )

    def _web(self) -> tuple[Path | None, Made | None]:
        """The folder the web's record names (D-295), and what it says an unfinished run
        makes the book with (#724)."""
        try:
            text = (self.work / RECORD).read_text(encoding="utf-8")
        except (OSError, ValueError):
            return None, None
        return web_record_of(text, self.document_id)


# ---- the object -----------------------------------------------------------------------------


class Audiobook(app.Audiobook):
    """A document's audiobook as one request sees it: the app's judgement of what was seen,
    with the document it belongs to. `key` is its key in the addresses (`cli-…` for one the
    command line made), `document` the file's id its records name, `folders` the only
    folders it may be in (the candidate folders in order, or the one folder given)."""

    def __init__(
        self,
        *,
        key: str,
        document: str,
        name: str,
        records: Records,
        web: WebRecords,
        folders: tuple[Path | None, ...],
        disk: Disk,
        running: bool,
        outside: bool = False,
        source: Path | None = None,
        passed: Iterable[int] = (),
    ) -> None:
        super().__init__(
            document=document,
            records=records,
            folders=folders,
            disk=disk,
            running=running,
            # a command-line book is judged as `sci2audio listen` judged it before the server
            # started: by the run's own records, not by a note of the web's (#1530)
            made=app.made_by_run(records) if outside else web.made,
            passed=passed,
        )
        self.key = key
        self.name = name
        self.outside = outside
        self.source = source  # a command-line audiobook's file, for its figures (#580)
        self._web = web

    @property
    def recorded_folder(self) -> Path | None:
        """The folder the web's own record names (D-295), if the record is ours, for this
        document, and the folder an absolute path (`web_record_of`)."""
        return self._web.recorded_folder

    @cached_property
    def gone_from(self) -> Path | None:
        """The folder the audiobook was made in, while its files are found in none of the
        candidate folders because that folder is not there any more (moved, renamed or
        deleted); else None. The person moves it back or makes the audiobook again: nothing
        is looked for anywhere else, as a folder found by searching could hold files the
        person never meant for this document.

        It is the recorded folder, else the project's own newest folder, where the audio
        job makes the audiobook; with neither, where it was made is not known, and the
        saved or default output folder does not say it. The state is "recorded but nothing
        plays" and no read-along file of another audiobook stands in its place, which has a
        message of its own. While an audio job of the document runs, it is being made
        again. A folder still there whose files are gone keeps the missing-files message:
        nothing was moved, the files were deleted, so moving a folder back would not help.
        An audiobook the command line made is looked for only in the folder the person gave
        it and keeps its message too."""
        cause = self.cause
        if (
            self.outside
            or self.running
            or self.state is not app.AudiobookState.NOTHING_PLAYS
            or cause is None
            or cause.key != app.MISSING
        ):
            return None
        made_in = self.recorded_folder or next(iter(self._web.own_folders), None)
        return None if made_in is None or os.path.isdir(made_in) else made_in


def stamp_of(book: Audiobook) -> str:
    """The stamp a listening position or a capture in what plays is kept with now. Raises
    the system's OSError where the read-along file can't be read for its hash: the file is
    asked again for it, so a job's log says why in the system's words."""
    if book.stamps:
        return book.stamps[0]
    if book.plays is None:  # no caller asks then: nothing plays, so no position is kept
        raise OSError(f"the read-along file of the audiobook in {book.folder} can't be read")
    return _stamp_read_now(book.plays.located)


def capture_stamp_of(current: Current) -> str:
    """The stamp captures in what plays (`current`) are kept with: the book's key, else the
    read-along file's hash read now. The capture routes have always hashed that file afresh
    rather than take the digest remembered by its version, so a file rewritten in place
    within one version is another audiobook to them and one that can no longer be read is
    none. Raises OSError."""
    return _stamp_read_now(current.located)


def _stamp_read_now(located: Located) -> str:
    if located.key:
        return located.key
    return hashlib.sha256((located.folder / located.name).read_bytes()).hexdigest()[:16]


def _audiobook(
    disk: Disk,
    webs: dict[tuple[Path, str], WebRecords],
    *,
    key: str,
    document: str,
    name: str,
    work: Path,
    where: Callable[[WebRecords], Sequence[Path | None]],
    running: bool,
    outside: bool = False,
    source: Path | None = None,
    passed: Iterable[int] = (),
) -> Audiobook:
    records = disk.records(work, document)
    if (work, document) not in webs:
        webs[work, document] = WebRecords(work, document)
    web = webs[work, document]
    return Audiobook(
        key=key,
        document=document,
        name=name,
        records=records,
        web=web,
        folders=tuple(where(web)),
        disk=disk,
        running=running,
        outside=outside,
        source=source,
        passed=passed,
    )


def audiobook_of(
    work: Path, document_id: str, folders: Sequence[Path | None], *, running: bool = False
) -> Audiobook:
    """The audiobook of `document_id` in its working folder, looked for in `folders` only,
    with nothing remembered from earlier: for job threads (a fresh look after a write) and
    tests. The command line asks `app.audiobook.audiobook_in`, without the web's records."""
    return _audiobook(
        Disk(),
        {},
        key=document_id,
        document=document_id,
        name="",
        work=work,
        where=lambda _: folders,
        running=running,
    )


class Audiobooks:
    """The audiobooks of one request: the settings are loaded and the job board read once,
    each document's audiobook worked out once, so two parts of one page can't disagree.
    Made anew for every request (`audiobooks_of`), with the server's `FileMemory`."""

    def __init__(self, state: ServerState) -> None:
        self._state = state
        self._disk = Disk(state.file_memory)
        self._webs: dict[tuple[Path, str], WebRecords] = {}
        current = state.board.current  # a running job, or None
        audio = current if current is not None and current.kind is JobKind.AUDIO else None
        self._running = None if audio is None else audio.document
        self._passed = frozenset() if audio is None else _passed(audio.snapshot()["progress"])
        self._found: dict[str, Audiobook | None] = {}

    @cached_property
    def settings(self) -> JobSettings:
        """The saved settings, loaded once for the request."""
        return self._disk.settings(self._state.config.config_file)

    def __call__(self, key: str) -> Audiobook | None:
        """The audiobook of the document `key` (a web document, or `cli-…` for one
        `sci2audio listen` named), or None for no such document."""
        if key not in self._found:
            self._found[key] = self._find(key)
        return self._found[key]

    def _find(self, key: str) -> Audiobook | None:
        config = self._state.config
        if key.startswith(OUTSIDE_PREFIX):
            job = next((j for j in config.outside if j.id == key), None)
            if job is None:
                return None
            return _audiobook(
                self._disk,
                self._webs,
                key=job.id,
                document=job.document,
                name=job.name,
                work=job.work,
                where=lambda _: (job.folder,),  # never the recorded, saved or default one
                running=False,
                outside=True,
                source=job.source,
            )
        found = self._state.store.get(key)
        if found is None:
            return None
        saved, default = self.settings.output_folder, config.output_folder
        return _audiobook(
            self._disk,
            self._webs,
            key=found.id,
            document=found.id,
            name=found.name,
            work=found.folder,
            where=lambda web: (web.recorded_folder, *web.own_folders, saved, default),
            running=self._running == found.id,
            passed=self._passed if self._running == found.id else (),
        )


def _passed(progress: object) -> frozenset[int]:
    """The chapters an audio job reports playable in its latest progress: those it made or
    took as they are so far in this run, which it does not make again (`AudioProgress`)."""
    if not isinstance(progress, Mapping):
        return frozenset()
    playable = progress.get("playable")
    if not isinstance(playable, list | tuple):
        return frozenset()
    return frozenset(n for n in playable if isinstance(n, int) and not isinstance(n, bool))


def _audiobooks(request: Request) -> Audiobooks:
    return Audiobooks(request.app.state.sci2audio)


# a route's lookup for its request; FastAPI gives every dependency of one request the same one
audiobooks_of = Depends(_audiobooks)


# ---- the web's own record, written (D-295, #724) -------------------------------------------
# The two moments a job writes it sit here with its reading (`WebRecords`): while the job runs,
# and once it is done, when a listening position kept in another audiobook is forgotten.


def note_made(work: Path, document_id: str, folder: Path, made: Made) -> None:
    """While an audio job runs: where it writes the audiobook and what it makes it with,
    so the Listen page plays the chapters as they come (#724). Raises OSError."""
    write_record(work, document_id, folder, made)


def note_folder(work: Path, document_id: str, folder: Path) -> None:
    """Once an audio job is done: where the audiobook is (D-295). Raises OSError."""
    write_record(work, document_id, folder)


def forget_other_position(
    work: Path, document_id: str, folder: Path, positions: PositionSaves
) -> None:
    """Once an audio job is done: remove the listening position unless it is in the
    audiobook now in `folder` (#153; one kept while it grew is in it, #724), in one turn
    with the player's saves (#839). The audiobook is looked at afresh, after the job's
    writes. Raises OSError, also when the read-along file can't be read for its stamp."""
    book = audiobook_of(work, document_id, [folder])
    book.raise_undecodable()
    stamp = "" if book.plays is None else stamp_of(book)
    positions.forget_unless(work, document_id, stamp)
