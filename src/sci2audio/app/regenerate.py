"""Whether an audiobook can be made again in place, and with what (#2349, #2344): a
Regenerate.

A Regenerate makes the book again with this version's features and the settings it was made
with; changing them stays an ordinary Make (#2344 decision 4). One function decides it,
`regeneration`, asked by the API before it starts the job and by the page that offers it, so
the two never disagree. It answers from what one look at the book saw (`audiobook.py`) and
reads no file.

The settings are the chapter record's (`reuse.py`). A book made before 1.5.0 has none, or
one that keeps only their hash: there `audio.json` names the settings, and the files it
names say which are made. A setting the book's version did not have yet takes the saved
value (`saved_where_missing`).

It writes over the person's audiobook, so whatever leaves in doubt whose book that is, or
what it was made with, is a refusal (`Refusal`). A partly new book, left by a stopped
Regenerate, is one like any other: its chapter record holds the settings it was being made
with, so asking again finishes it with them.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Collection
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from typing import Any

from sci2audio import __version__
from sci2audio.app.audiobook import (
    NO_AUDIOBOOK,
    AudioRecord,
    FolderSeen,
    Judgement,
    MadeBy,
    made_by,
)
from sci2audio.app.job import OutputExistsError
from sci2audio.app.reuse import MadeWith, saved_where_missing
from sci2audio.app.settings import JobSettings
from sci2audio.app.voice import VoiceSource
from sci2audio.output import OutputSettings


class Refusal(StrEnum):
    """Why a book is not made again in place; the value is the API's error kind."""

    NEWER = "newer-audiobook"  # a newer version made it, or one that can't be placed
    OUTSIDE = "command-line-audiobook"  # the command line made it (#2344 decision 11)
    NO_FOLDER = "no-audiobook"  # none is found in any folder it may be in
    # what it was made with, or by which version, can't be read
    UNREADABLE = "settings-unreadable"


@dataclass(frozen=True)
class Regeneration:
    """What a book is made again with: the folder it is in (`found`), where the audio job
    writes (`folder`, that folder, or None: it is not the project's own, so the book gets one
    of its own in `settings.output_folder`, D-749), the job's settings, the files and pauses
    of the book, the id of the voice that read it, and the version that made it ("": its
    record names none)."""

    found: Path
    folder: Path | None
    settings: JobSettings
    output: OutputSettings
    voice: str
    made_with: str


def regeneration(
    book: Judgement,
    saved: JobSettings,
    voice: VoiceSource,
    *,
    outside: bool,
    own: Collection[Path],
) -> Regeneration | Refusal:
    """What `book` is made again with, or why it is not. `saved` are the saved settings,
    `voice` what the job would speak with, `outside` says the command line made the book,
    and `own` are the project's own audiobook folders: another one can hold other
    documents' files (D-749), so it is never written into."""
    if outside:
        return Refusal.OUTSIDE
    made_with = _made_with(book)
    if made_with is None:
        return Refusal.UNREADABLE
    if made_by(made_with, __version__) is MadeBy.NEWER:
        return Refusal.NEWER
    folder = book.folder or _being_made_in(book)
    if folder is None:
        return Refusal.NO_FOLDER
    found = _made_from(book, saved, saved_where_missing(made_with, __version__))
    if found is None:
        return Refusal.UNREADABLE
    settings, output, spoken_by = found
    # the setting may name no voice, or one that does not speak the book's language: the
    # language's default read it. Where that is no longer a default, the job is asked for
    # the voice itself, as it would read the book with another one
    if spoken_by not in {settings.voice, voice.default_voice, *voice.defaults.values()}:
        settings = replace(settings, voice=spoken_by)
    if folder not in own:
        return Regeneration(folder, None, settings, output, spoken_by, made_with)
    settings = replace(settings, output_folder=folder.parent)
    return Regeneration(folder, folder, settings, output, spoken_by, made_with)


def _made_with(book: Judgement) -> str | None:
    """The version that made the book, as its record names it; for an unfinished one the
    version the web's note says is making it, and the running one before there is a note.
    None where a finished book's record does not say: it can be a newer version's."""
    audio, chapters = book.look.audio, book.look.chapters
    if audio.record is not None:
        return audio.record.made_with
    if audio.problem != NO_AUDIOBOOK or (chapters is not None and chapters.complete):
        return None
    # a note outlives its run while the next one has no chapter yet, so it says nothing of
    # a record without chapters
    if book.look.made is not None and chapters is not None and chapters.chapters:
        return book.look.made.version
    return __version__


def _being_made_in(book: Judgement) -> Path | None:
    """The folder a run was making the book in when it stopped with no chapter written yet.
    Its first file took the old records with it (D-119), so nothing is found by them, and
    Resume has to go on there all the same."""
    look = book.look
    record = look.chapters
    if look.audio.problem != NO_AUDIOBOOK or record is None or record.chapters:
        return None
    if look.made_in is None or look.folder(look.made_in) is not FolderSeen.THERE:
        return None
    return look.made_in


def _made_from(
    book: Judgement, saved: JobSettings, missing: frozenset[str]
) -> tuple[JobSettings, OutputSettings, str] | None:
    """The settings, output settings and voice the book was made with: the chapter
    record's, else those of `audio.json`; None when neither can be read."""
    record, audio = book.look.chapters, book.look.audio.record
    if record is not None and record.made is not None:
        try:
            spoken_by = str(record.made["voice"][2])
            given = replace(saved, chapters=record.planned)
            return *MadeWith.of(record).kept_settings(given, saved=missing), spoken_by
        except (OutputExistsError, LookupError, TypeError, ValueError):
            pass  # `audio.json` can still say it
    if audio is None or audio.settings is None:
        return None
    try:
        chosen = audio.settings.get("chapters")
        given = replace(saved, chapters=None if chosen is None else tuple(chosen))
        made = MadeWith({"settings": dict(audio.settings), "output": _files_made(audio, saved)})
        return *made.kept_settings(given, saved=missing), audio.voice
    except (OutputExistsError, TypeError, ValueError):
        return None


def _files_made(audio: AudioRecord, saved: JobSettings) -> dict[str, Any]:
    """The output settings of a book whose record names its files only: those kinds again,
    the rest as it is today."""
    output = OutputSettings(
        m4b=audio.m4b is not None, mp3=bool(audio.mp3s), subtitles=saved.subtitles
    )
    return dataclasses.asdict(output)
