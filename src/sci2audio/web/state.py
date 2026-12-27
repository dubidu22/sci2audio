"""What one server run holds: its configuration, runner, documents and jobs (no global state).

`create_app` makes one `ServerState` and keeps it on the app; routes get it through the
`state_of` dependency.
"""

from __future__ import annotations

import contextlib
import logging
import os
import secrets
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Protocol

import platformdirs
from fastapi import Depends, Request

from sci2audio.app import JobRunner, JobSettings, VoiceSource, kokoro_voice, load_settings
from sci2audio.app.audiobook import FileMemory
from sci2audio.app.chooser import DeciderSource
from sci2audio.app.files import real_folder
from sci2audio.app.keystore import KeyStore
from sci2audio.app.personal import read_rules
from sci2audio.app.projects import Moved, mark_project_caches, migrate_all
from sci2audio.app.regenerate import Regeneration
from sci2audio.app.updates import STATE_NAME, UpdateCheck
from sci2audio.output import BookKind, Ffmpeg
from sci2audio.textprep import Category
from sci2audio.textprep.personal import Abbreviation
from sci2audio.web.captures import CaptureBook
from sci2audio.web.config import ServerConfig
from sci2audio.web.documents import DocumentStore, StoredDocument
from sci2audio.web.figures import Figures, Formulas
from sci2audio.web.jobs import JobBoard, JobKind, JobRecord, JobState
from sci2audio.web.player import PositionSaves, StepRuns
from sci2audio.web.startpage import StartPage
from sci2audio.web.tasks import (
    PREVIEW_FOLDER,
    Fetch,
    KeptVoice,
    audio_work,
    book_work,
    classify,
    preview_work,
)

Work = Callable[[JobRecord], Sequence[Path]]
logger = logging.getLogger(__name__)


class ApiError(Exception):
    """An error answer: status, kind for programs, message for people."""

    def __init__(
        self,
        status: int,
        kind: str,
        message: str,
        chapters: Sequence[str] | None = None,
        fields: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.kind = kind
        self.message = message
        self.chapters = None if chapters is None else list(chapters)
        # what the page needs to ask about it, e.g. the file an export would replace (#399)
        self.fields = dict(fields or {})


@dataclass(frozen=True)
class Listening:
    """A document the player can open (#154): one the web holds, or one `sci2audio listen`
    named. `id` is its key in the addresses, `document` the file's id its records name
    (the same for the web's own documents); `folders` are the only folders its audiobook
    may be in (D-295); an outside document is read-only and has no document page."""

    id: str
    document: str
    name: str
    work: Path
    folders: tuple[Path | None, ...]
    outside: bool
    source: Path | None = None  # an outside job's file, for its figures only (#580)


def move_old_folders(legacy: Path, root: Path) -> None:
    """Before anything is served, move the working folders of before #469 into the project
    folders (D-748): the voice preview folder by one rename when the new one is free, then
    every document's folder. A folder that stays is used where it is and named in the log."""
    old_preview, preview = legacy / PREVIEW_FOLDER, root / PREVIEW_FOLDER
    if real_folder(old_preview) and not os.path.lexists(preview):  # no link, no junction
        with contextlib.suppress(OSError):
            root.mkdir(parents=True, exist_ok=True)
            os.rename(old_preview, preview)
    for outcome in migrate_all(legacy, root):
        if outcome.moved is Moved.SKIPPED:
            logger.warning("the old working folder %s stays: %s", outcome.id, outcome.reason)
        for path in outcome.left:
            logger.warning("left in the old working folder: %s", path)


class SaveDialog(Protocol):
    """The system's save dialog, which the app window opens for the server (#1049): the page
    asks the server, never the window, so it gets no power to pick paths of its own. The
    window module provides it; tests pass a stand-in. A plain browser has none."""

    def ask(self, name: str) -> Path | None:
        """The file the person chose, starting from the suggested `name`, or None when they
        cancelled. The dialog itself asks before a file that is there is chosen, so a path
        it answers may be replaced. Blocks until the dialog is closed."""
        ...


@dataclass(frozen=True)
class KeyPlaces:
    """Where the AI chooser's key is (#1689)."""

    variable: bool  # in ANTHROPIC_API_KEY, which comes first
    stored: bool  # in the system keychain, stored in Settings
    usable: bool  # this computer has a keychain sci2audio can store a key in


@dataclass
class ServerState:
    config: ServerConfig
    runner: JobRunner
    fetch: Fetch | None = None  # the voice download's fetch; tests pass a fake
    # the voice of audio jobs from the models folder; tests pass a fake (D-166)
    voice: Callable[[Path], VoiceSource] = kokoro_voice
    # where the AI chooser's deciders come from (#1645, ADR 0002); None asks no model
    decider: DeciderSource | None = None
    # where Settings stores the key: the system keychain (#1689); None: no keychain
    keys: KeyStore | None = None
    store: DocumentStore = field(init=False)
    board: JobBoard = field(init=False)
    kept: KeptVoice = field(init=False)  # one engine for previews and audio jobs (D-250)
    stopping: threading.Event = field(default_factory=threading.Event)
    clock: Callable[[], float] = time.monotonic  # the captures' undo store; tests pass a fake
    captures: CaptureBook = field(init=False)  # every write of a captures file (#397)
    figures: Figures = field(default_factory=Figures)  # the player's figures (#293)
    formulas: Formulas = field(default_factory=Formulas)  # an EPUB's formulas drawn (#2474)
    # every write of a listening position takes its turn here (#790)
    positions: PositionSaves = field(default_factory=PositionSaves)
    # the Listen page's settled runs of the text steps, so a long book's next load is fast (#443)
    step_runs: StepRuns = field(default_factory=StepRuns)
    # file digests and parsed read-along files by file version, for every request's
    # audiobooks (#1532): the library would otherwise hash every audiobook on every load
    file_memory: FileMemory = field(default_factory=FileMemory)
    # the app without a window (launched as "browser", #215): the rail's Quit item sets `quit`;
    # `seen` is when the server last answered an authorised request (time.monotonic)
    quit: threading.Event = field(default_factory=threading.Event)
    seen: float = field(default_factory=time.monotonic)
    # the language of the last page rendered: the app window's close question speaks it (#631)
    language: str | None = None
    # the opt-in update check (#217), its file next to the settings file; tests pass a fake
    updates: UpdateCheck = field(init=False)
    book_ffmpeg: Ffmpeg | None = None  # the whole-book build's ffmpeg (#725); tests pass one
    # the file the browser is opened at, so no command line holds the token (#117)
    start_page: StartPage = field(default_factory=StartPage)
    # the app window's save dialog (#1049), set by the window once it is open; one at a time
    save_dialog: SaveDialog | None = None
    dialog_open: threading.Lock = field(default_factory=threading.Lock)
    # how this run shows itself when a second start asks (#641): the window comes forward,
    # or the page opens in the browser again; set by the launcher, None until it can
    show: Callable[[], None] | None = None
    # how this run shows a page of its own when a second start hands it a file (#640): the
    # window goes there and comes forward, or the browser opens it; None until it can
    open_page: Callable[[str], None] | None = None
    # seals each removed capture the page holds for Restore (#704), so a PUT can only write
    # back what this run removed, never a record a page made up; new on every run
    seal_key: bytes = field(default_factory=lambda: secrets.token_bytes(32))

    def __post_init__(self) -> None:
        if self.config.legacy_root is not None:
            move_old_folders(self.config.legacy_root, self.config.work_root)
        mark_project_caches(self.config.work_root)
        self.store = DocumentStore(
            self.config.work_root,
            upload_limit=self.config.upload_limit,
            text_limit=self.config.text_limit,
            legacy_root=self.config.legacy_root,
        )
        self.store.clear_stale_uploads()  # left behind by a server that was killed
        self.board = JobBoard(classify)
        self.kept = KeptVoice(lambda: self.voice(self.config.models_dir))
        self.captures = CaptureBook(self.clock)
        # `sci2audio listen` serves its outside jobs and never checks (D-837)
        self.updates = UpdateCheck(
            self.config.config_file.parent / STATE_NAME, available=not self.config.outside
        )

    def personal(self, settings: JobSettings, document: StoredDocument) -> tuple[Abbreviation, ...]:
        if self.config.outside or Category.ACRONYMS in settings.switched_off:
            return ()
        try:
            return read_rules(self.config.config_file.parent, document.folder)
        except ValueError as error:
            raise ApiError(422, "invalid-settings", str(error)) from error

    def audio_work(
        self,
        document: StoredDocument,
        settings: JobSettings,
        overwrite: bool,
        keep_settings: bool = False,
        *,
        ignore_personal: bool = False,
    ) -> Work:
        """An audio job into the person's output folder (D-199): the one in the settings,
        else the server's default."""
        if settings.output_folder is None:
            settings = replace(settings, output_folder=self.config.output_folder)
        return audio_work(
            self.runner,
            document,
            settings,
            self.kept.source(),
            overwrite=overwrite,
            positions=self.positions,
            personal=() if ignore_personal else self.personal(settings, document),
            keep_settings=keep_settings,
            on_failure=self.kept.dispose,
            decider=self.decider,
        )

    def regenerate_work(self, document: StoredDocument, again: Regeneration) -> Work:
        """An audio job that makes the document's audiobook again in place (#2349), as
        `app.regenerate` decided it. It is given no decider, so the AI chooser takes its
        stored answers only: nothing is sent and nothing spent for a book made once."""
        settings = again.settings
        if settings.output_folder is None:
            settings = replace(settings, output_folder=self.config.output_folder)
        return audio_work(
            self.runner,
            document,
            settings,
            self.kept.source(),
            overwrite=True,
            positions=self.positions,
            personal=self.personal(settings, document),
            output_settings=again.output,
            into=again.folder,
            again=again.found,
            on_failure=self.kept.dispose,
            decider=None,
        )

    def book_work(
        self,
        document: StoredDocument,
        folder: Path,
        kind: BookKind,
        partial_ok: bool,
        *,
        figure_marks: bool = False,
    ) -> Work:
        """The whole audiobook of `kind` built into `folder`, where its chapters are (#725)."""
        return book_work(
            self.runner,
            document,
            folder,
            kind,
            partial_ok=partial_ok,
            figure_marks=figure_marks,
            ffmpeg=self.book_ffmpeg,
        )

    def protected_folders(self) -> list[Path]:
        """Folders a removal never deletes in or above (#470, D-751, R3): home, Documents,
        the output folders, and sci2audio's own folders."""
        saved, _ = load_settings(self.config.config_file)
        found = [
            Path.home(),
            platformdirs.user_documents_path(),
            self.config.output_folder,
            self.config.work_root,
            self.config.config_file.parent,
            self.config.models_dir,
        ]
        if saved.output_folder is not None:
            found.append(saved.output_folder)
        if self.config.legacy_root is not None:
            found.append(self.config.legacy_root)
        return found

    def preview_work(
        self, text: str, voice_id: str, speed: float, letter_speed: float = 1.0
    ) -> Work:
        """A voice preview into `<work_root>/preview/` (D-249)."""
        return preview_work(
            self.kept.source(),
            self.config.work_root / PREVIEW_FOLDER,
            text=text,
            voice_id=voice_id,
            speed=speed,
            letter_speed=letter_speed,
            on_failure=self.kept.dispose,
        )

    def ai_lacks(self, *, keychain: bool) -> str:
        """What this server lacks to ask a model (#1645): "key", "library" or "" for
        nothing. A server without a source, and a source that fails, lack the key: the
        jobs take them so too. Without `keychain` (the chooser is off) only the environment
        is looked in, so no keychain is opened and no system dialog shows (#1689)."""
        source = self.decider
        if source is None:
            return "key"
        try:
            if not keychain and source.in_environment is not None and not source.in_environment():
                return "key"
            if source.available():
                return ""
            return (source.missing() if source.missing is not None else "") or "key"
        except Exception:
            return "key"

    def ai_key(self) -> KeyPlaces:
        """Where a key is, for Settings with the chooser on (#1689): this opens the system
        keychain. A store that fails holds no key and is not usable; its words are dropped."""
        source = self.decider
        try:
            variable = bool(source and source.in_environment and source.in_environment())
        except Exception:
            variable = False
        keys = self.keys
        if keys is None:
            return KeyPlaces(variable, stored=False, usable=False)
        try:
            stored = bool(keys.get())
        except Exception:
            stored = False
        try:
            usable = keys.usable()
        except Exception:
            usable = False
        return KeyPlaces(variable, stored, usable)

    def running_audio(self, document_id: str) -> JobRecord | None:
        """The audio job running for this document, if one is."""
        current = self.board.current
        if (
            current is not None
            and current.kind is JobKind.AUDIO
            and current.document == document_id
            and current.state is JobState.RUNNING
        ):
            return current
        return None


def _state(request: Request) -> ServerState:
    state: ServerState = request.app.state.sci2audio
    return state


state_of = Depends(_state)
