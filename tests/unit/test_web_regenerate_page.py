"""What Listen and the document page offer for a book that can be made again in place (#2351,
#2344): "Regenerate…" or "Finish regenerating…", what the confirmation says, the estimate,
the voice that is not installed, and where the listening position landed. Real jobs through
the API with the fake voice and real ffmpeg, as `test_web_regenerate.py`, whose `Shelf` this
uses. Pressing the buttons is `tests/browser/test_regenerate.py`."""

from __future__ import annotations

import html
import json
import math
import re
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from audiobook_builder import command_line
from test_web_player import player_data
from test_web_regenerate import (
    CAPTURES,
    FIRST,
    INTRODUCTION,
    OLDER,
    RESULTS,
    Shelf,
    _unreadable,
    files,
    older_and_heard,
    running,
    without_its_sentence,
)
from web_helpers import (
    make_config,
    offline,  # noqa: F401 - fixture
    paper_bytes,
    program,
    upload,
    voices_installed,  # noqa: F401 - fixture
    wait,
)

from sci2audio import __version__
from sci2audio.app import audio
from sci2audio.app.audiobook import Position
from sci2audio.voices import download_plan
from sci2audio.web import api, create_app, pages, player
from sci2audio.web.i18n import COOKIE
from sci2audio.web.jobs import JobKind
from sci2audio.web.player import POSITION, REGENERATE, write_record
from sci2audio.web.project import PROJECT

pytestmark = pytest.mark.usefixtures("offline", "voices_installed")

ALL_AGAIN = "Every sentence is spoken again"
FROM_CACHE = "Unchanged sentences come from the speech cache; only the others are spoken."
THE_REST = "The chapters not made yet are spoken."


def installed(monkeypatch: pytest.MonkeyPatch, *packs: str) -> None:
    """The voice packs `packs` are installed and no other (none named: every one)."""
    gaps = [f for f in download_plan().files if packs and f.pack not in packs]
    for module in (api, pages):
        monkeypatch.setattr(module, "missing_files", lambda folder: gaps)


def document_page(shelf: Shelf, language: str = "en") -> str:
    shelf.client.cookies.set(COOKIE, language)
    answer = shelf.client.get(f"/documents/{shelf.doc}")
    assert answer.status_code == 200, answer.text
    return str(answer.text)


def listen_page(shelf: Shelf, language: str = "en") -> str:
    shelf.client.cookies.set(COOKIE, language)
    return shelf.page()


def words(markup: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def box(page: str) -> str | None:
    """The markup of the offer's confirmation, None without one."""
    found = re.findall(r'<details class="confirm" id="regenerate-box".*?</details>', page, re.S)
    assert len(found) <= 1
    return str(found[0]) if found else None


def summary(page: str) -> str | None:
    """What the page offers: its summary's words."""
    markup = box(page)
    if markup is None:
        assert 'id="regenerate' not in page
        return None
    found = re.search(r"<summary.*?</summary>", markup, re.S)
    assert found is not None
    return words(found[0])


def offered(shelf: Shelf) -> str | None:
    """What both pages offer, which is always the same."""
    on_listen, on_document = summary(listen_page(shelf)), summary(document_page(shelf))
    assert on_listen == on_document
    return on_listen


def says(shelf: Shelf, language: str = "en") -> str:
    """What the confirmation says, the same on both pages."""
    on_document = box(document_page(shelf, language))
    assert on_document is not None
    assert on_document == box(listen_page(shelf, language))
    return words(on_document.split("</summary>")[1])


def refused(shelf: Shelf, kind: str) -> None:
    before = files(shelf.work, shelf.config.output_folder)
    jobs = len(shelf.client.get("/api/v1/jobs").json())
    answer = shelf.post(regenerate=True)
    assert (answer.status_code, answer.json()["error"]) == (409, kind), answer.text
    assert len(shelf.client.get("/api/v1/jobs").json()) == jobs
    assert files(shelf.work, shelf.config.output_folder) == before


# ---- when it is offered ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("version", "line", "note"),
    [
        (OLDER, f"Made with sci2audio {OLDER}", f"Made with sci2audio {OLDER}: the changes"),
        (
            "",
            "Made with an earlier version of sci2audio",
            "Made with an earlier version of sci2audio: the changes",
        ),
    ],
)
def test_both_pages_offer_to_regenerate_a_book_an_older_version_made(
    tmp_path: Path, version: str, line: str, note: str
) -> None:
    """The document page in the first line of the make step, which names the version; Listen
    after its marks note, whose words and link stay (D-704b)."""
    shelf = Shelf(tmp_path)
    shelf.made(OLDER)
    if not version:
        shelf.rewrite(lambda data: data.pop("sci2audio"))
    assert offered(shelf) == "Regenerate…"
    page = document_page(shelf)
    step = page.split('id="step-make"')[1]
    first = step.split('<div class="body">')[1].split('<div class="field">')[0]
    assert words(first).startswith(f"{line}. Regenerate…")
    assert 'id="regenerate-box"' in first
    assert 'id="output-folder"' not in first
    listen = listen_page(shelf)
    between = listen.split('id="marks-note"')[1].split('id="regenerate-box"')[0]
    assert note in words(between)
    assert f'<a href="/documents/{shelf.doc}">Make the audiobook again to see them.</a>' in between
    assert "<section" not in between
    assert listen.count(line) == 1  # the note says it already


def test_a_book_the_running_version_made_is_not_offered_though_the_api_takes_it(
    tmp_path: Path,
) -> None:
    shelf = Shelf(tmp_path)
    shelf.made()
    assert offered(shelf) is None
    shelf.regenerated()
    assert offered(shelf) is None


@pytest.mark.parametrize(
    ("change", "kind"),
    [
        (lambda s: s.rewrite(lambda d: d.update(sci2audio="999.0.0")), "newer-audiobook"),
        (lambda s: s.rewrite(lambda d: d.update(sci2audio="unknown")), "newer-audiobook"),
        (lambda s: s.folder.rename(s.folder.with_name("moved")), "no-audiobook"),
        (_unreadable, "settings-unreadable"),
        (lambda s: s.rewrite(lambda d: d.update(version=2)), "settings-unreadable"),
    ],
    ids=["newer", "no-version", "no-folder", "settings", "a-later-record"],
)
def test_nothing_is_offered_where_the_api_refuses(
    tmp_path: Path, change: Callable[[Shelf], None], kind: str
) -> None:
    shelf = Shelf(tmp_path)
    shelf.made(OLDER)
    change(shelf)
    assert offered(shelf) is None
    refused(shelf, kind)


def test_a_book_made_before_1_5_0_whose_audio_json_cannot_be_read_is_not_offered(
    tmp_path: Path,
) -> None:
    shelf = Shelf(tmp_path)
    shelf.made("1.4.1")
    (shelf.work / "chapters.json").unlink()
    assert offered(shelf) == "Regenerate…"
    shelf.rewrite(lambda data: data["settings"].update(speed="fast"))
    assert offered(shelf) is None
    refused(shelf, "settings-unreadable")


def test_a_command_line_book_is_not_offered(tmp_path: Path) -> None:
    job, _source, _cli = command_line(tmp_path)
    record = job.work / "audio.json"
    data = json.loads(record.read_text(encoding="utf-8"))
    record.write_text(json.dumps({**data, "sci2audio": OLDER}), encoding="utf-8")
    config = make_config(tmp_path / "server", outside=(job,))
    client = program(create_app(config), config)
    page = client.get(f"/documents/{job.id}/listen").text
    assert f"Made with sci2audio {OLDER}" in page
    assert summary(page) is None
    answer = client.post(
        "/api/v1/jobs", json={"kind": "audio", "document": job.id, "regenerate": True}
    )
    assert (answer.status_code, answer.json()["error"]) == (409, "command-line-audiobook")


@pytest.mark.parametrize("kind", [JobKind.AUDIO, JobKind.SCRIPT])
def test_nothing_is_offered_while_a_job_of_the_document_runs(tmp_path: Path, kind: JobKind) -> None:
    """Another document's job changes nothing: the request then answers that one is running."""
    shelf = Shelf(tmp_path)
    shelf.made(OLDER)
    other = str(upload(shelf.client, paper_bytes(), "other.pdf")["id"])
    board = shelf.client.app.state.sci2audio.board  # type: ignore[attr-defined]
    gate = threading.Event()

    def held(job: object) -> list[Path]:
        gate.wait(60)
        return []

    for document, expected in ((shelf.doc, None), (other, "Regenerate…")):
        gate.clear()
        job = board.start(kind, document, None, held, cancellable=False)
        try:
            assert offered(shelf) == expected
            refused(shelf, "busy")
        finally:
            gate.set()
            job.join(10)
    assert offered(shelf) == "Regenerate…"


def test_a_book_whose_chapter_files_are_partly_gone_is_offered_on_both_pages(
    tmp_path: Path,
) -> None:
    """Also where nothing plays: the read-along file is gone, and the chapters made are
    found by the chapter record."""
    shelf = Shelf(tmp_path)
    shelf.made(OLDER)
    next(shelf.folder.glob("*02*.mp3")).unlink()
    assert offered(shelf) == "Regenerate…"
    next(shelf.folder.glob("*.readalong.json")).unlink()
    listen = listen_page(shelf)
    assert 'id="listen-problem"' in listen
    assert offered(shelf) == "Regenerate…"
    # no marks note there, so the line names the version itself
    assert f"Made with sci2audio {OLDER}." in words(listen)
    assert 'id="message"' in listen  # where a refusal is said


# ---- a stopped Regenerate ----------------------------------------------------------------------


def test_a_stopped_regenerate_is_offered_to_be_finished(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Also by a new server, whose document page has no making card; and whatever version the
    partly new book names, but for a newer one's."""
    shelf = older_and_heard(tmp_path)
    shelf.stopped(regenerate=True)
    assert not (shelf.work / "audio.json").exists()
    assert offered(shelf) == "Finish regenerating…"
    assert box(document_page(shelf)) is not None
    again = Shelf(tmp_path, shelf.doc)
    assert 'id="making"' not in document_page(again)
    assert offered(again) == "Finish regenerating…"
    line = "Regenerating this audiobook was stopped, so it is partly new."
    assert line in words(document_page(again))
    assert line in words(listen_page(again))
    german = words(listen_page(again, "de"))
    assert "Neuerstellung fertigstellen…" in german
    assert THE_REST in says(again)
    made = json.loads((shelf.work / "audiobook.json").read_text(encoding="utf-8"))
    for version, expected in ((OLDER, "Finish regenerating…"), ("999.0.0", None)):
        made["made"]["sci2audio"] = version
        (shelf.work / "audiobook.json").write_text(json.dumps(made), encoding="utf-8")
        assert offered(again) == expected
    refused(again, "newer-audiobook")
    made["made"]["sci2audio"] = __version__
    (shelf.work / "audiobook.json").write_text(json.dumps(made), encoding="utf-8")
    again.regenerated()
    assert offered(again) is None


def test_a_regenerate_stopped_before_its_first_chapter_is_offered_to_be_finished(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The old records are gone and nothing plays: the pages are the only way back."""
    shelf = older_and_heard(tmp_path)

    def stopped(*args: Any, **kwargs: Any) -> Any:
        args[0]._writer()
        raise audio.JobCancelledError("the job was cancelled")

    with monkeypatch.context() as patch:
        patch.setattr(audio._Chapters, "_add", stopped)
        wait(shelf.client, shelf.start(regenerate=True))
    assert shelf.waiting() is not None
    assert 'id="listen-problem"' in listen_page(shelf)
    assert offered(shelf) == "Finish regenerating…"


def test_what_a_crash_left_beside_an_old_book_changes_nothing(tmp_path: Path) -> None:
    """The app was killed before the first file of the new book: the old one is whole."""
    shelf = older_and_heard(tmp_path)
    stamps = shelf.book().stamps
    player.PositionSaves().start_regenerate(
        shelf.work, shelf.doc, lambda left: player.Regenerating(stamps, None, 2, 0.5)
    )
    assert shelf.waiting() is not None
    assert offered(shelf) == "Regenerate…"


def test_what_a_crash_left_beside_an_older_unfinished_book_changes_nothing(
    tmp_path: Path,
) -> None:
    """An older version's Make was stopped, and the Regenerate killed before its first file:
    nothing of that book is new, though it has no `audio.json` either."""
    shelf = Shelf(tmp_path)
    with pytest.MonkeyPatch.context() as patch:
        running(patch, OLDER)
        shelf.stopped(RESULTS)
    assert offered(shelf) == "Regenerate…"
    stamps = shelf.book().stamps
    player.PositionSaves().start_regenerate(
        shelf.work, shelf.doc, lambda left: player.Regenerating(stamps)
    )
    assert offered(shelf) == "Regenerate…"
    # not the rest of a stopped Regenerate: the whole book, its sentences spoken by the same
    # voice version from the cache, as its chapter record says (#2467)
    assert says(shelf).startswith(FROM_CACHE)


def test_a_whole_new_book_whose_position_was_not_moved_is_not_offered_to_be_finished(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The disk was full at the move, so `regenerate.json` still waits: the book is whole and
    the running version's."""
    shelf = older_and_heard(tmp_path)

    def full(*args: Any, **kwargs: Any) -> None:
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(player, "write_position", full)
        shelf.regenerated()
    assert shelf.waiting() is not None
    assert offered(shelf) is None


# ---- what the confirmation says ----------------------------------------------------------------


def test_the_confirmation_says_what_is_replaced_and_what_is_kept(tmp_path: Path) -> None:
    """Closed, Cancel before Regenerate, and no count of captures (#2344 decisions 5, 10)."""
    shelf = Shelf(tmp_path)
    shelf.made(OLDER)
    shelf.captured()
    markup = box(document_page(shelf))
    assert markup is not None
    assert " open" not in markup.split(">")[0]
    buttons = re.findall(r"<button.*?</button>", markup, re.S)
    assert [words(b) for b in buttons] == ["Cancel", "Regenerate"]
    assert all("disabled" in b for b in buttons)  # drawn so until the script wires them (#350)
    text = says(shelf)
    assert text == " ".join(
        [
            FROM_CACHE,
            f"The new audiobook replaces the one in {shelf.folder}. The old one can't be brought"
            " back.",
            "It is made with the same voice, speed and chapters. Your captures and your listening"
            " position are kept; the Captures page lists any capture whose sentence is gone.",
            "If you stop it, the audiobook is left partly new, and Resume finishes it.",
            "Cancel Regenerate",
        ]
    )
    assert not re.search(rf"\b{len(CAPTURES)}\b", text.replace(str(shelf.folder), ""))
    german = says(shelf, "de")
    assert f"in {shelf.folder}" in german
    assert "Fundstücke" in german
    assert german.endswith("Abbrechen Neu erstellen")
    assert summary(document_page(shelf, "de")) == "Neu erstellen…"


def test_a_folder_name_cannot_read_as_another(tmp_path: Path) -> None:
    shelf = Shelf(tmp_path / "a‮b")
    shelf.made(OLDER)
    text = says(shelf)
    assert "a�b" in text
    assert "‮" not in text


def test_a_book_in_the_shared_output_folder_says_its_files_stay(tmp_path: Path) -> None:
    """Made before 1.4.0, beside other documents' files: the new one gets a folder of its own
    in the output folder the job writes to."""
    shelf = Shelf(tmp_path)
    shelf.made(OLDER)
    shared = shelf.config.output_folder
    for path in shelf.folder.iterdir():
        path.rename(shared / path.name)
    shelf.folder.rmdir()
    (shelf.work / PROJECT).unlink()
    write_record(shelf.work, shelf.doc, shared)
    elsewhere = tmp_path / "another output"
    shelf.saved(output_folder=str(elsewhere))
    text = says(shelf)
    assert f"The old files in {shared} stay where they are." in text
    assert "replaces" not in text
    assert "brought back" not in text
    where = re.search(rf"a folder of its own in ({re.escape(str(tmp_path))}/?[^.]*)\.", text)
    assert where is not None
    shelf.regenerated()
    made = player_data(shelf.page())["chunks"]
    assert made
    assert shelf.book(Path(where[1]) / "paper").plays is not None


# ---- the estimate ------------------------------------------------------------------------------


def estimate(shelf: Shelf, language: str = "en") -> str:
    """The confirmation's first line."""
    markup = box(document_page(shelf, language))
    assert markup is not None
    found = re.search(r"<p.*?</p>", markup, re.S)
    assert found is not None
    return words(found[0])


def characters(shelf: Shelf) -> int:
    path = next(shelf.folder.glob("*.readalong.json"))
    return sum(c["end"] - c["start"] for c in _spans(json.loads(path.read_text("utf-8"))))


def _spans(data: dict[str, Any]) -> list[dict[str, int]]:
    return [chunk.get("span", chunk) for chunk in data["chunks"]]


def test_unchanged_sentences_come_from_the_cache(tmp_path: Path) -> None:
    shelf = Shelf(tmp_path)
    shelf.made(OLDER)
    assert estimate(shelf) == FROM_CACHE


def unfinished_older_book(root: Path) -> Shelf:
    """An older version's Make stopped in its last chapter: no `audio.json`, but a chapter
    record naming the voice version it spoke with (#2467)."""
    shelf = Shelf(root)
    with pytest.MonkeyPatch.context() as patch:
        running(patch, OLDER)
        shelf.stopped(RESULTS)
    assert not (shelf.work / "audio.json").exists()
    return shelf


def test_an_unfinished_book_of_the_same_voice_version_takes_the_cache(tmp_path: Path) -> None:
    shelf = unfinished_older_book(tmp_path)
    assert estimate(shelf) == FROM_CACHE
    assert estimate(shelf, "de") == (
        "Unveränderte Sätze kommen aus dem Sprachzwischenspeicher; nur die anderen werden "
        "gesprochen."
    )


@pytest.mark.parametrize("why", ["another voice version", "no cache"])
def test_an_unfinished_book_is_spoken_again_without_the_cache(tmp_path: Path, why: str) -> None:
    shelf = unfinished_older_book(tmp_path)
    if why == "no cache":
        shelf.speaks_again()
    else:
        shelf.sounds_otherwise()
    assert estimate(shelf) == f"{ALL_AGAIN}."


@pytest.mark.parametrize("why", ["another engine", "no engine named", "no cache"])
def test_everything_spoken_again_is_said_with_its_time(tmp_path: Path, why: str) -> None:
    shelf = Shelf(tmp_path)
    shelf.made(OLDER)
    if why == "another engine":
        shelf.sounds_otherwise()
    elif why == "no engine named":
        shelf.rewrite(lambda data: data.pop("engine_version"))
    else:
        shelf.speaks_again()
    spans = sum(
        c.span.end - c.span.start
        for c in shelf.book().plays.located.readalong.chunks  # type: ignore[union-attr]
    )
    speed = spans / 130  # 2 minutes and 10 seconds
    shelf.rewrite(lambda data: data.update(characters_per_second=speed))
    assert math.ceil(spans / speed / 60) == 3
    assert estimate(shelf) == f"{ALL_AGAIN}: about 3 minutes."
    assert estimate(shelf, "de") == "Jeder Satz wird neu gesprochen: etwa 3 Minuten."
    shelf.rewrite(lambda data: data.update(characters_per_second=1e6))
    assert estimate(shelf) == f"{ALL_AGAIN}: about 1 minute."


@pytest.mark.parametrize("speed", [None, "fast", True, 0, -1.0, "gone", float("nan")])
def test_without_a_recorded_speed_no_time_is_given(tmp_path: Path, speed: Any) -> None:
    """The record still plays: a value no job writes there costs the time alone."""
    shelf = Shelf(tmp_path)
    shelf.made(OLDER)
    shelf.sounds_otherwise()

    def change(data: dict[str, Any]) -> None:
        data["characters_per_second"] = speed
        if speed == "gone":
            del data["characters_per_second"]

    shelf.rewrite(change)
    assert estimate(shelf) == f"{ALL_AGAIN}."


def test_the_time_counts_the_chapters_whose_files_are_gone(tmp_path: Path) -> None:
    """They are spoken too, though the page plays the others alone (#1296)."""
    shelf = Shelf(tmp_path)
    shelf.made(OLDER)
    shelf.sounds_otherwise()
    current = shelf.book().plays
    assert current is not None
    spans = sum(c.span.end - c.span.start for c in current.located.readalong.chunks)
    shelf.rewrite(lambda data: data.update(characters_per_second=spans / 600))
    next(shelf.folder.glob("*02*.mp3")).unlink()
    assert estimate(shelf) == f"{ALL_AGAIN}: about 10 minutes."


# ---- a voice that is not installed --------------------------------------------------------------


def test_a_voice_that_is_not_installed_is_refused_and_not_downloaded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It leads to the Voice page, for a stopped Regenerate too; the request is refused in
    the same words as a preview's, changes no file and starts no job."""
    shelf = older_and_heard(tmp_path)
    shelf.captured()
    for expected in ("Regenerate…", "Finish regenerating…"):
        installed(monkeypatch, "de")
        assert offered(shelf) == expected
        markup = box(listen_page(shelf))
        assert markup is not None
        button = re.findall(r"<button.*?>", markup, re.S)[1]
        assert 'aria-disabled="true"' in button
        assert 'aria-describedby="regenerate-voice"' in button
        note = re.search(r'<p[^>]*id="regenerate-voice".*?</p>', markup, re.S)
        assert note is not None
        assert '<a href="/voice">Set up the voice first.</a>' in note[0]
        refused(shelf, "voice-missing")
        assert [j["kind"] for j in shelf.client.get("/api/v1/jobs").json()].count("voices") == 0
        installed(monkeypatch)
        if expected == "Regenerate…":
            shelf.stopped(regenerate=True)
    ready = box(listen_page(shelf))
    assert ready is not None
    assert "aria-disabled" not in ready
    assert "/voice" not in ready


def test_the_voice_asked_for_is_the_books_not_the_saved_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shelf = Shelf(tmp_path)
    shelf.voice.german = True
    shelf.made(OLDER, voice="bm_george")
    shelf.saved(voice="dm_thorsten")
    installed(monkeypatch, "en")
    markup = box(document_page(shelf))
    assert markup is not None
    assert "aria-disabled" not in markup
    shelf.saved(voice="bm_george")
    shelf.rewrite(lambda data: data.update(voice="dm_thorsten"))
    (shelf.work / "chapters.json").unlink()  # 1.4.1 kept none: `audio.json` names the voice
    markup = box(document_page(shelf))
    assert markup is not None
    assert 'aria-disabled="true"' in markup
    refused(shelf, "voice-missing")


def test_a_voice_this_version_does_not_have_is_refused_by_the_job(tmp_path: Path) -> None:
    """The page draws, and does not send the person to set up a voice that is there; the job
    names the voice and replaces nothing."""
    shelf = Shelf(tmp_path)
    shelf.made(OLDER)
    (shelf.work / "chapters.json").unlink()
    shelf.rewrite(lambda data: data.update(voice="af_gone"))
    markup = box(document_page(shelf))
    assert markup is not None
    assert "aria-disabled" not in markup
    before = files(shelf.work, shelf.folder)
    ended = wait(shelf.client, shelf.start(regenerate=True))
    assert ended["state"] == "failed"
    assert "af_gone" in ended["error"]["message"]
    after = files(shelf.work, shelf.folder)
    assert {name: after.get(name) for name in before} == before


# ---- where the listening position landed ---------------------------------------------------------

AT_ITS_TIME = (
    "The sentence you stopped at was not found in the new audiobook. Your listening position is"
    " at the same chapter and time."
)
AT_ITS_CHAPTER = (
    "The sentence you stopped at was not found in the new audiobook. Your listening position is"
    " at the start of the same chapter."
)
AT_THE_START = (
    "The place you stopped at was not found in the new audiobook, so it starts from the beginning."
)


def landed(shelf: Shelf, language: str = "en") -> str | None:
    found = re.search(r'<p[^>]*id="position-note".*?</p>(.*)', listen_page(shelf, language), re.S)
    if found is None:
        return None
    if 'id="resume"' in shelf.page():
        assert found[1].lstrip().startswith('<section id="resume"')
    return words(found[0][: found[0].index("</p>")])


def test_listen_says_that_the_position_is_at_its_chapter_and_time(tmp_path: Path) -> None:
    """While that is where it is: the person goes on, the server ends, and it is gone."""
    shelf = older_and_heard(tmp_path)
    without_its_sentence(shelf)
    shelf.regenerated()
    before = files(shelf.work, shelf.folder)
    assert landed(shelf) == AT_ITS_TIME
    german = landed(shelf, "de")
    assert german is not None
    assert german.endswith("steht jetzt im selben Kapitel bei derselben Zeit.")
    assert "position-note" not in document_page(shelf)
    assert landed(Shelf(tmp_path, shelf.doc)) is None  # a new server
    opened = str(shelf.work / "opened.json")
    after = files(shelf.work, shelf.folder)
    assert {n: after[n] for n in before if n != opened} == {
        n: before[n] for n in before if n != opened
    }
    shelf.listened(RESULTS)
    assert landed(shelf) is None


def test_listen_says_that_the_position_is_at_its_chapters_start(tmp_path: Path) -> None:
    """The chapter is shorter now than the time in it."""
    shelf = older_and_heard(tmp_path)
    without_its_sentence(shelf)
    shelf.voice.samples_per_character = 1
    shelf.regenerated()
    assert landed(shelf) == AT_ITS_CHAPTER


def test_listen_says_that_the_book_starts_from_the_beginning(tmp_path: Path) -> None:
    shelf = older_and_heard(tmp_path, chapters=[0, 1])
    kept = shelf.kept()
    assert kept is not None
    (shelf.work / POSITION).write_text(json.dumps({**kept, "index": 2}), encoding="utf-8")
    shelf.regenerated()
    assert landed(shelf) == AT_THE_START
    german = landed(shelf, "de")
    assert german is not None
    assert "von vorn" in german
    shelf.listened(INTRODUCTION)
    assert landed(shelf) is None


def test_a_position_found_by_its_sentence_is_not_spoken_of(tmp_path: Path) -> None:
    shelf = older_and_heard(tmp_path)
    assert shelf.regenerated()["progress"]["position"]["placed"] == "sentence"
    assert landed(shelf) is None


def test_the_line_is_of_the_latest_audio_job(tmp_path: Path) -> None:
    shelf = older_and_heard(tmp_path)
    without_its_sentence(shelf)
    shelf.regenerated()
    assert landed(shelf) == AT_ITS_TIME
    shelf.sounds_otherwise()
    shelf.voice.version = "fake-3"
    shelf.stopped(FIRST, overwrite=True)  # nothing replaced, the position stays
    assert landed(shelf) is None


# ---- nothing is written by looking -------------------------------------------------------------


def test_the_pages_write_nothing_of_the_book(tmp_path: Path) -> None:
    shelf = older_and_heard(tmp_path)
    shelf.captured()
    for left in ("the old book", "a partly new one"):
        if left == "a partly new one":
            shelf.stopped(regenerate=True)
            assert (shelf.work / REGENERATE).exists()
        before = files(shelf.work, shelf.config.output_folder)
        assert str(shelf.work / "captures.json") in before
        jobs = shelf.client.get("/api/v1/jobs").json()
        for language in ("en", "de"):
            assert box(document_page(shelf, language)) is not None
            assert box(listen_page(shelf, language)) is not None
        after = files(shelf.work, shelf.config.output_folder)
        opened = str(shelf.work / "opened.json")  # when the document was last opened (#389)
        assert {n: b for n, b in after.items() if n != opened} == {
            n: b for n, b in before.items() if n != opened
        }
        assert shelf.client.get("/api/v1/jobs").json() == jobs


def test_a_position_in_the_old_book_still_stands_on_the_page_that_offers(tmp_path: Path) -> None:
    shelf = older_and_heard(tmp_path)
    page = listen_page(shelf)
    assert page.index('id="regenerate-box"') < page.index('id="resume"')
    assert shelf.save(Position(0, 0.1), shelf.stamp()).status_code == 204
