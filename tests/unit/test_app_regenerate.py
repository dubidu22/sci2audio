"""Whether an audiobook can be made again in place, and with what (#2349, #2344): the one
function the API and the pages ask, over plain values. The job itself is tested through the
API in `test_web_regenerate.py`."""

from __future__ import annotations

import copy
import json
from dataclasses import replace
from typing import Any

import pytest
from audio_fakes import FakeVoice
from test_app_reuse import MADE, SAVED
from test_audiobook_object import (
    BROKEN,
    FINISHED,
    FOLDER,
    GROWN,
    MP3S,
    READALONG,
    WHOLE,
    chapter_record,
    files,
    readalong,
)

from sci2audio.app import JobSettings, regenerate
from sci2audio.app.audiobook import (
    AudioSeen,
    FolderSeen,
    Look,
    Made,
    Seen,
    audio_record_of,
    judge,
)
from sci2audio.app.cost import DEFAULT_MODEL
from sci2audio.app.regenerate import Refusal, Regeneration, regeneration
from sci2audio.output import OutputSettings
from sci2audio.textprep import Category

RUNNING = "1.5.0"
DOCUMENT = "0123456789abcdef"


@pytest.fixture(autouse=True)
def _running(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(regenerate, "__version__", RUNNING)


def raw(change: Any = None, **settings: Any) -> dict[str, Any]:
    data = copy.deepcopy(MADE)
    data["settings"].update(settings)
    if change is not None:
        change(data)
    return data


def book(version: str = RUNNING, made: dict[str, Any] | None = None, seen: Seen = WHOLE) -> Seen:
    """A finished book `version` made with `made`."""
    record = seen.chapters
    audio = seen.audio.record
    assert record is not None
    return replace(
        seen,
        chapters=replace(record, made=made or raw()),
        audio=seen.audio
        if audio is None
        else replace(seen.audio, record=replace(audio, made_with=version)),
    )


def ask(look: Look, *, outside: bool = False, own: Any = (FOLDER,)) -> Regeneration | Refusal:
    return regeneration(judge(look), SAVED, FakeVoice().source(), outside=outside, own=own)


def allowed(look: Look, **where: Any) -> Regeneration:
    found = ask(look, **where)
    assert isinstance(found, Regeneration), found
    return found


# ---- what it is made with ------------------------------------------------------------------


def test_a_book_is_made_again_with_the_settings_its_chapters_were_made_with() -> None:
    """Its settings, output settings, voice and planned chapters, in the folder it is in:
    none of them the saved ones (#2344 decisions 4, 5)."""
    made = raw(
        lambda data: data["output"].update(m4b=True, chapter_pause=3.0, subtitles=True),
        speed=1.2,
        voice="af_heart",
    )
    found = allowed(book(made=made))
    assert found.folder == FOLDER
    assert found.settings == JobSettings(
        switched_off=frozenset({Category.FOOTNOTE_TEXTS}),
        chapters=(0, 1, 2),
        voice="af_heart",
        speed=1.2,
        subtitles=True,
        output_folder=FOLDER.parent,  # the project's own folder is in it
    )
    assert found.output == OutputSettings(chapter_pause=3.0, subtitles=True)
    assert found.voice == "af_heart"


def test_the_planned_chapters_are_made_again_in_their_order() -> None:
    look = book()
    assert look.chapters is not None
    look = replace(look, chapters=replace(look.chapters, planned=(2, 0, 1), order="chosen"))
    assert allowed(look).settings.chapters == (2, 0, 1)


def test_a_book_of_the_running_version_never_takes_a_saved_value() -> None:
    """1.5.0 is both the last release without the acronym and AI settings and the number the
    version that has them still bears: its own books left them at their defaults."""
    settings = allowed(book()).settings
    assert (settings.acronym_full_uses, settings.acronym_scope) == (1, "chapter")
    assert (settings.ai, settings.ai_model, settings.ai_limit) == (False, DEFAULT_MODEL, None)


def test_a_book_made_before_a_setting_takes_todays_saved_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(regenerate, "__version__", "1.6.0")
    settings = allowed(book("1.5.0")).settings
    assert (settings.acronym_full_uses, settings.acronym_scope) == (3, "audiobook")
    assert (settings.ai, settings.ai_model) == (SAVED.ai, SAVED.ai_model)
    assert settings.speed == 1.0  # what the record names stays
    newer = allowed(book("1.5.1")).settings  # it had them: left at their defaults
    assert (newer.acronym_full_uses, newer.ai) == (1, False)


def test_a_book_in_a_shared_folder_gets_a_folder_of_its_own() -> None:
    """Made before 1.4.0, it sits in the output folder itself, beside other documents'
    files (D-749): no folder is named, so the job makes one in the saved output folder."""
    found = allowed(book("1.3.0"), own=())
    assert found.folder is None
    assert found.settings.output_folder == SAVED.output_folder


def test_a_voice_that_is_no_longer_a_default_is_named() -> None:
    """The default voice was chosen and is another one now: the book's own voice is asked
    for, so it is never read by another."""
    made = raw(lambda data: data.update(voice=["fake", "fake-0", "am_gone"]))
    found = allowed(book(made=made))
    assert (found.voice, found.settings.voice) == ("am_gone", "am_gone")
    assert allowed(book()).settings.voice == ""  # still a default: the setting stays


def test_a_stopped_book_is_finished_with_its_own_chapter_records_settings() -> None:
    """A partly new book, left by a stopped Regenerate: no `audio.json`, its note names the
    version that was making it, and its chapter record holds the settings."""
    look = replace(
        GROWN,
        chapters=replace(chapter_record(1, complete=False), made=raw(speed=1.2)),
        made=Made("af_heart", frozenset(), frozenset(), RUNNING),
    )
    found = allowed(look)
    assert (found.folder, found.settings.speed) == (FOLDER, 1.2)
    assert found.settings.chapters == (0, 1, 2)  # every planned one, not only the one made
    assert found.settings.acronym_full_uses == 1


def test_a_book_stopped_before_its_first_chapter_was_written_is_finished_too() -> None:
    """The old records go before the first new file (D-119): stopped there, the chapter
    record names no chapter, so the book is in no folder as it would be found, and the
    folder it was being made in is the one the web's records name."""
    record = replace(chapter_record(0, complete=False), made=raw(speed=1.2), book=())
    look = Seen(chapters=record, folders=(FOLDER,), made_in=FOLDER)
    assert (allowed(look).folder, allowed(look).settings.speed) == (FOLDER, 1.2)
    assert ask(replace(look, found={FOLDER: FolderSeen.NOT_FOUND})) is Refusal.NO_FOLDER
    assert ask(replace(look, made_in=None)) is Refusal.NO_FOLDER


# ---- a book made before 1.5.0: its settings are in `audio.json` ------------------------------


def audio_141(**change: Any) -> str:
    """`audio.json` as 1.4.1 wrote it: the settings without a key for what it did not have."""
    data: dict[str, Any] = {
        "format": "sci2audio-audio",
        "version": 1,
        "sci2audio": "1.4.1",
        "source": {"name": "paper.md", "format": "markdown", "sha256": DOCUMENT * 4},
        "settings": {
            "language": "en-GB",
            "switched_off": ["footnote-texts", "links"],
            "chapters": [2, 0, 1],
            "voice": "bm_george",
            "speed": 1.3,
            "letter_pace": "slower",
        },
        "voice": "bm_george",
        "duration": 6.0,
        "chunks": {"total": 3, "spoken": 3, "reused": 0, "skipped": 0},
        "files": {"m4b": None, "mp3": list(MP3S), "readalong": READALONG, "subtitles": []},
    }
    return json.dumps({**data, **change})


def before_150(text: str, data: Any = None) -> Seen:
    audio = AudioSeen(True, audio_record_of(text, DOCUMENT), None, DOCUMENT)
    return Seen(audio, None, folders=(FOLDER,), files=files(data=data))


def test_a_book_without_a_chapter_record_takes_its_settings_from_audio_json() -> None:
    found = allowed(before_150(audio_141()))
    assert found.settings == replace(
        SAVED,  # every setting 1.4.1 did not have or keep
        language="en-GB",
        switched_off=frozenset({Category.FOOTNOTE_TEXTS, Category.LINKS}),
        chapters=(2, 0, 1),
        voice="bm_george",
        speed=1.3,
        letter_pace="slower",
        output_folder=FOLDER.parent,
    )
    assert found.voice == "bm_george"


@pytest.mark.parametrize("subtitles", [False, True])
@pytest.mark.parametrize(
    ("m4b", "mp3s", "output"),
    [
        (None, MP3S, OutputSettings(m4b=False)),
        ("paper.m4b", MP3S, OutputSettings()),
        ("paper.m4b", (), OutputSettings(mp3=False)),
    ],
)
def test_the_files_of_a_book_without_a_chapter_record_say_what_is_made(
    m4b: str | None, mp3s: tuple[str, ...], output: OutputSettings, subtitles: bool
) -> None:
    named = {"m4b": m4b, "mp3": list(mp3s), "readalong": READALONG, "subtitles": []}
    times = readalong()
    times = replace(
        times,
        m4b=m4b,
        chapters=tuple(replace(c, mp3=c.mp3 if mp3s else None) for c in times.chapters),
    )
    look = before_150(audio_141(files=named), times)
    seen = dict(look.files)
    if m4b is not None:
        seen[(FOLDER, m4b)] = seen[(FOLDER, MP3S[0])]
    look = replace(look, files=seen)
    saved = replace(SAVED, subtitles=subtitles)
    found = regeneration(judge(look), saved, FakeVoice().source(), outside=False, own=(FOLDER,))
    assert isinstance(found, Regeneration), found
    assert found.output == replace(output, subtitles=subtitles)


def test_the_default_choice_of_chapters_stays_the_default() -> None:
    settings = {**json.loads(audio_141())["settings"], "chapters": None}
    assert allowed(before_150(audio_141(settings=settings))).settings.chapters is None


def test_a_version_1_chapter_record_holds_no_settings_so_audio_json_gives_them() -> None:
    look = before_150(audio_141(sci2audio="1.5.0"))
    old = replace(look, chapters=chapter_record())
    assert allowed(old).settings.speed == 1.3


def test_a_chapter_record_that_cannot_be_read_leaves_it_to_audio_json() -> None:
    look = before_150(audio_141(sci2audio="1.5.0"))
    broken = replace(chapter_record(), made=raw(lambda data: data.update(settings=["speed"])))
    assert allowed(replace(look, chapters=broken)).settings.speed == 1.3


# ---- the refusals --------------------------------------------------------------------------


@pytest.mark.parametrize("version", ["1.5.1", "2.0.0", "unknown", "1.5"])
def test_a_book_a_newer_version_made_is_refused(version: str) -> None:
    """A version text with no X.Y.Z can't be placed, so it counts as newer (#2346)."""
    assert ask(book(version)) is Refusal.NEWER


def test_an_unfinished_book_a_newer_version_was_making_is_refused() -> None:
    look = replace(
        GROWN,
        chapters=replace(chapter_record(1, complete=False), made=raw()),
        made=Made("af_heart", frozenset(), frozenset(), "9.0.0"),
    )
    assert ask(look) is Refusal.NEWER


def test_a_command_line_book_is_refused() -> None:
    assert ask(book(), outside=True) is Refusal.OUTSIDE


@pytest.mark.parametrize(
    "look",
    [Seen(), replace(book(), files={}), Seen(FINISHED, None, folders=(FOLDER,))],
    ids=["never-made", "files-gone", "no-chapter-record"],
)
def test_a_book_with_no_folder_is_refused(look: Seen) -> None:
    assert ask(look) is Refusal.NO_FOLDER


@pytest.mark.parametrize(
    "change",
    [
        lambda data: data.pop("settings"),
        lambda data: data.update(settings=[]),
        lambda data: data["settings"].update(speed="fast"),
        lambda data: data["settings"].update(switched_off=["no-such-category"]),
        lambda data: data["output"].update(bogus=1),
    ],
)
def test_a_book_whose_settings_neither_record_holds_is_refused(change: Any) -> None:
    assert ask(book(made=raw(change))) is Refusal.UNREADABLE  # its audio.json: no settings


@pytest.mark.parametrize("chapters", ["all", [True], [-1], {"0": 1}, 3])
def test_a_chapter_choice_that_cannot_be_read_is_refused(chapters: Any) -> None:
    settings = {**json.loads(audio_141())["settings"], "chapters": chapters}
    assert ask(before_150(audio_141(settings=settings))) is Refusal.UNREADABLE


def test_a_finished_book_whose_record_does_not_say_its_version_is_refused() -> None:
    """A broken or missing `audio.json` could be a newer version's: never made again over."""
    assert ask(replace(book(), audio=BROKEN)) is Refusal.UNREADABLE
    assert ask(replace(book(), audio=AudioSeen())) is Refusal.UNREADABLE
