"""`sci2audio listen` (#154): open an audiobook the command line made in the player. The
folders are named as for `convert`; nothing is taken from a path written in a file. The
server start is replaced here; `test_web_outside.py` serves such a job for real."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from audio_fakes import FakeVoice
from audiobook_builder import TITLES, Bench, book_text, command_line, first_sentence
from cli_helpers import Cli, Result, small_pdf
from test_web_player import player_data
from web_helpers import offline as offline

import sci2audio.web
from sci2audio.app.audiobook import Made, Records, made_by_run
from sci2audio.app.playable import settings_key
from sci2audio.web import OutsideJob

LINES = ("The first sentence is here.", "A second sentence follows it.")


@pytest.fixture
def cli(tmp_path: Path) -> Cli:
    return Cli(tmp_path)


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Each server start `listen` asks for, instead of a real one."""
    calls: list[dict[str, Any]] = []

    def run(**kwargs: Any) -> int:
        calls.append(kwargs)
        return 0

    monkeypatch.setattr(sci2audio.web, "run", run)
    return calls


@pytest.fixture
def made(cli: Cli, tmp_path: Path) -> tuple[Path, Path]:
    """A PDF and the folder `convert` wrote its audiobook into."""
    source = small_pdf(tmp_path / "in", LINES)
    out = tmp_path / "book"
    result = cli("convert", source, "-o", out, "-q")
    assert result.code == 0, result.err
    return source, out


def test_listen_opens_the_job_convert_made(
    cli: Cli, made: tuple[Path, Path], started: list[dict[str, Any]]
) -> None:
    source, out = made
    result = cli("listen", source, "-o", out, "--no-browser")
    assert result.code == 0, result.err
    (call,) = started
    assert call["open_browser"] is False
    (job,) = call["outside"]
    assert isinstance(job, OutsideJob)
    assert job.document == hashlib.sha256(source.read_bytes()).hexdigest()[:16]
    assert job.name == "note.pdf"
    assert job.work == cli.work(source).absolute()
    assert job.folder == out.absolute()
    assert job.source == source.absolute()  # read for the figures only (#580)
    assert "note.pdf: its audiobook is on the start page" in result.out


def test_the_folders_default_as_for_convert(
    cli: Cli, tmp_path: Path, started: list[dict[str, Any]]
) -> None:
    source = small_pdf(tmp_path / "in", LINES)
    assert cli("convert", source, "-q").code == 0  # next to the file
    assert cli("listen", source).code == 0
    (job,) = started[0]["outside"]
    assert job.folder == source.parent.absolute()
    assert started[0]["open_browser"] is True
    other = tmp_path / "w2"
    assert cli("convert", source, "--work-folder", other, "-o", tmp_path / "b2", "-q").code == 0
    assert cli("listen", source, "--work-folder", other, "-o", tmp_path / "b2").code == 0
    (job,) = started[1]["outside"]
    assert (job.work, job.folder) == (other.absolute(), (tmp_path / "b2").absolute())


def test_the_settings_files_output_folder_counts_as_for_convert(
    cli: Cli, tmp_path: Path, started: list[dict[str, Any]]
) -> None:
    source = small_pdf(tmp_path / "in", LINES)
    saved = tmp_path / "saved-out"
    cli.config.parent.mkdir(parents=True)
    cli.config.write_text(json.dumps({"output_folder": str(saved)}), encoding="utf-8")
    assert cli("convert", source, "-q").code == 0
    assert cli("listen", source).code == 0
    assert started[0]["outside"][0].folder == saved.absolute()
    result = cli("listen", source, "--ignore-settings")  # next to the file: nothing there
    assert result.code != 0
    assert "the audiobook files are not in" in result.err


def test_no_audiobook_yet(cli: Cli, tmp_path: Path, started: list[dict[str, Any]]) -> None:
    source = small_pdf(tmp_path / "in", LINES)
    result = cli("listen", source)
    assert result.code == 3, result.err  # Exit.NOT_FOUND
    assert f"no audiobook of note.pdf in {cli.work(source)}" in result.err
    assert "sci2audio convert" in result.err
    assert started == []


def test_a_changed_file_is_refused(
    cli: Cli, made: tuple[Path, Path], started: list[dict[str, Any]]
) -> None:
    source, out = made
    source.write_bytes(source.read_bytes() + b"\n% changed\n")
    result = cli("listen", source, "-o", out)
    assert result.code != 0
    assert result.code == 1
    assert "was made from another version of note.pdf" in result.err
    assert started == []


@pytest.mark.parametrize("damage", ["readalong", "mp3", "folder"])
def test_missing_or_changed_files_are_refused(
    cli: Cli, made: tuple[Path, Path], started: list[dict[str, Any]], tmp_path: Path, damage: str
) -> None:
    source, out = made
    if damage == "readalong":
        (out / "note.readalong.json").unlink()
        folder = out
    elif damage == "mp3":
        next(out.glob("*.mp3")).rename(out / "renamed.mp3")
        folder = out
    else:
        folder = tmp_path / "elsewhere"
        folder.mkdir()
    result = cli("listen", source, "-o", folder)
    assert result.code == 3
    assert f"the audiobook files are not in {folder.absolute()}" in result.err
    assert started == []


def test_a_broken_record_is_refused(
    cli: Cli, made: tuple[Path, Path], started: list[dict[str, Any]]
) -> None:
    source, out = made
    for broken in ("{", "[" * 500000 + "]" * 500000):  # the second nests too deep for json
        (cli.work(source) / "audio.json").write_text(broken, encoding="utf-8")
        result = cli("listen", source, "-o", out)
        assert result.code != 0
        assert "can't be read" in result.err
        assert started == []


@pytest.mark.parametrize("found", ["none", "files gone", "broken record"])
def test_listen_answers_without_loading_the_web_layer(
    cli: Cli, made: tuple[Path, Path], tmp_path: Path, found: str
) -> None:
    """#1539: whether there is an audiobook to open is asked of `app`; only an audiobook
    that opens loads the web layer, for its server."""
    source, out = made
    work = cli.work(source)
    if found == "none":
        work = tmp_path / "no work"
    elif found == "files gone":
        next(out.glob("*.mp3")).unlink()
    else:
        (work / "audio.json").write_text("{", encoding="utf-8")
    argv = ["listen", str(source), "--work-folder", str(work), "-o", str(out), "--no-browser"]
    code = (
        "import sys\n"
        "from sci2audio import cli\n"
        f"answer = cli.main({argv!r})\n"
        "web = ('sci2audio.web', 'fastapi', 'starlette', 'uvicorn', 'jinja2')\n"
        "print(answer, sorted(m for m in sys.modules if m.startswith(web)))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    expected = {"none": 3, "files gone": 3, "broken record": 1}[found]
    assert result.stdout.split(" ", 1) == [str(expected), "[]\n"], result.stderr


# ---- a conversion stopped part-way (#1530) ------------------------------------------------
#
# `listen` plays a growing audiobook as the Listen page does: the chapters the chapter record
# vouches for, in order, with the same rules for what is trusted, looked for in the one
# folder given only.


def _stopped(tmp_path: Path, title: str = TITLES[1]) -> tuple[OutsideJob, Path, Cli]:
    """`convert` of a three-chapter Markdown book into `tmp_path/book`, stopped as Ctrl-C
    stops it at the first sentence of the chapter `title`: the chapters before it are made."""
    return command_line(tmp_path, stop_in=title)


def _go_on(cli: Cli, source: Path, folder: Path, stop_in: str | None = None) -> None:
    """Run the same `convert` again, as the person continues it: to its end, or stopped
    again at the chapter `stop_in`."""

    def stop(line: str) -> bool:
        if stop_in is not None and first_sentence(stop_in) in line:
            raise KeyboardInterrupt
        return False

    cli.voice = FakeVoice(fail_on=stop)
    result = cli("convert", source, "-o", folder, "-q")
    assert result.code == (0 if stop_in is None else 130), result.err


def _listened(cli: Cli, source: Path, folder: Path, *more: str | Path) -> Result:
    return cli("listen", source, "-o", folder, "--no-browser", *more)


def _no_audiobook(cli: Cli, source: Path) -> tuple[int, str]:
    """Today's answer when there is no audiobook: exit 3 (Exit.NOT_FOUND) and this line."""
    return (
        3,
        f"sci2audio: no audiobook of {source.name} in {cli.work(source)}; "
        "run `sci2audio convert` first\n",
    )


def test_listen_opens_the_chapters_a_stopped_conversion_made(
    tmp_path: Path, started: list[dict[str, Any]]
) -> None:
    job, source, cli = _stopped(tmp_path)
    result = _listened(cli, source, job.folder)
    assert (result.code, result.err) == (0, ""), result.err
    assert result.out == (
        "paper.md: its audiobook so far, 1 of 3 chapters, is on the start page of the interface.\n"
    )
    (call,) = started
    (opened,) = call["outside"]
    assert opened == job  # the file's id, its name, the two folders given and the file


def test_listen_answers_a_stopped_conversion_without_loading_the_web_layer(
    tmp_path: Path,
) -> None:
    """Whether a growing book plays is asked of `app` too; only its server loads the web."""
    job, source, cli = _stopped(tmp_path)
    code = (
        "import sys\n"
        "from pathlib import Path\n"
        "from sci2audio import cli\n"
        "from sci2audio.app import file_id\n"
        "from sci2audio.app.audiobook import audiobook_in\n"
        f"work, source, folder = Path({str(cli.work(source))!r}), Path({str(source)!r}), "
        f"Path({str(job.folder)!r})\n"
        "book = audiobook_in(work, file_id(source), folder)\n"
        "web = ('sci2audio.web', 'fastapi', 'starlette', 'uvicorn', 'jinja2')\n"
        "print(book.state, sorted(m for m in sys.modules if m.startswith(web)))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert result.stdout == "growing []\n", result.stderr


@pytest.mark.usefixtures("offline")
def test_the_player_listen_opens_plays_the_chapters_made_so_far(tmp_path: Path) -> None:
    job, _source, _cli = _stopped(tmp_path)
    bench = Bench(tmp_path / "server", outside=(job,))
    page = bench.client.get(f"/documents/{job.id}/listen")
    assert page.status_code == 200, page.text
    data = player_data(page.text)
    assert [c["title"] for c in data["chapters"]] == [TITLES[0]]
    planned = data["growing"]["planned"]
    assert [(p["title"], p["state"]) for p in planned] == [
        ("Alpha", "ready"),
        ("Beta", "missing"),
        ("Gamma", "missing"),
    ]
    assert data["growing"]["events"] == ""  # no job of the server's to follow
    audio = bench.client.get(f"/api/v1/documents/{job.id}/audiobook/{data['chapters'][0]['file']}")
    assert audio.status_code == 200
    assert audio.headers["content-type"] == "audio/mpeg"


def test_a_stopped_conversion_says_which_kinds_it_skips_silently(tmp_path: Path) -> None:
    """#2328: read off the run's made-with record as the categories switched off are: a
    record without the key skipped none, and one a run would not write is not trusted."""
    job, source, cli = _stopped(tmp_path)
    records = Records(cli.work(source), job.document)
    record = records.chapters
    assert record is not None
    assert record.made is not None
    settings = record.made["settings"]
    assert "skipped_silently" not in settings

    def read(**more: Any) -> Made | None:
        made = {**record.made, "settings": {**settings, **more}}  # type: ignore[dict-item]
        records.chapters = replace(record, made=made, settings=settings_key(made))
        return made_by_run(records)

    plain = read()
    assert plain is not None
    assert plain.skipped_silently == frozenset()
    assert read(skipped_silently=["code"]) == replace(plain, skipped_silently=frozenset({"code"}))
    for broken in ("code", None, [1], ["no-such-category"], settings["switched_off"]):
        assert read(skipped_silently=broken) is None, broken


def test_a_stopped_conversion_says_which_footnote_hints_it_speaks(tmp_path: Path) -> None:
    """#2335: read off the run's made-with record as the kinds skipped silently are."""
    job, source, cli = _stopped(tmp_path)
    records = Records(cli.work(source), job.document)
    record = records.chapters
    assert record is not None
    assert record.made is not None
    settings = record.made["settings"]

    def read(**more: Any) -> Made | None:
        made = {**record.made, "settings": {**settings, **more}}  # type: ignore[dict-item]
        records.chapters = replace(record, made=made, settings=settings_key(made))
        return made_by_run(records)

    plain = read()
    assert plain is not None
    assert plain.footnote_hints == ()
    own = (("de", ""), ("en", "Note {number}."))
    assert read(footnote_hints=dict(own)) == replace(plain, footnote_hints=own)
    for broken in (["en"], "Note", None, {"fr": "Note"}, {"en": 3}, {"en": "{number}"}):
        assert read(footnote_hints=broken) is None, broken


@pytest.mark.usefixtures("offline")
def test_the_open_player_keeps_playing_while_the_conversion_goes_on(tmp_path: Path) -> None:
    """A conversion that goes on while the player is open: the page keeps what was vouched
    for when it opened, which still plays, at the same stamp; a fresh page shows the
    chapters made since, and the finished audiobook once it is done."""
    job, source, cli = _stopped(tmp_path)
    bench = Bench(tmp_path / "server", outside=(job,))
    first = player_data(bench.client.get(f"/documents/{job.id}/listen").text)
    url = f"/api/v1/documents/{job.id}/audiobook/"
    mp3 = first["chapters"][0]["file"]
    start, _end, chapter, _element = first["chunks"][-1]
    position = {"chapter": chapter, "time": start + 0.01, "audiobook": first["audiobook"]}
    assert bench.client.post(f"/api/v1/documents/{job.id}/position", json=position).is_success

    _go_on(cli, source, job.folder, stop_in=TITLES[2])
    assert bench.client.get(url + mp3).status_code == 200
    assert bench.client.post(f"/api/v1/documents/{job.id}/position", json=position).is_success
    grown = player_data(bench.client.get(f"/documents/{job.id}/listen").text)
    assert [c["title"] for c in grown["chapters"]] == list(TITLES[:2])
    assert grown["audiobook"] == first["audiobook"]
    assert grown["chunks"][: len(first["chunks"])] == first["chunks"]
    part = bench.client.get(f"/documents/{job.id}/listen/chapters/1")
    assert part.status_code == 200
    assert part.json()["first"] == len(first["chunks"])

    _go_on(cli, source, job.folder)
    assert bench.client.get(url + mp3).status_code == 200
    whole = bench.client.get(f"/documents/{job.id}/listen").text
    done = player_data(whole)
    assert [c["title"] for c in done["chapters"]] == list(TITLES)
    assert "growing" not in done
    assert done["audiobook"] == first["audiobook"]
    assert 'id="resume-continue"' in whole  # the position kept while it grew


@pytest.mark.parametrize(
    "damage", ["nothing made", "MP3 gone", "MP3 changed", "read-along changed"]
)
def test_a_stopped_conversion_whose_files_are_not_vouched_for_has_no_audiobook(
    tmp_path: Path, started: list[dict[str, Any]], damage: str
) -> None:
    """Nothing is played that the chapter record does not vouch for: today's answer."""
    job, source, cli = _stopped(tmp_path, TITLES[0] if damage == "nothing made" else TITLES[1])
    mp3 = next(job.folder.glob("*.mp3"), None)
    if damage == "nothing made":
        assert mp3 is None
    elif damage == "MP3 gone":
        assert mp3 is not None
        mp3.unlink()
    elif damage == "MP3 changed":
        assert mp3 is not None
        mp3.write_bytes(mp3.read_bytes() + b"x")
    else:
        readalong = next(job.folder.glob("*.readalong.json"))
        readalong.write_text(readalong.read_text(encoding="utf-8") + " ", encoding="utf-8")
    result = _listened(cli, source, job.folder)
    assert (result.code, result.err) == _no_audiobook(cli, source)
    assert started == []


@pytest.mark.parametrize("made", ["version 1", "no made-with record", "made-with changed"])
def test_a_chapter_record_that_keeps_no_trusted_made_with_has_no_audiobook(
    tmp_path: Path, started: list[dict[str, Any]], made: str
) -> None:
    """What the book is made with comes from the chapter record's made-with record, which
    counts only as its own hash (`settings`) says it is; a record made before #725 keeps
    none: today's answer."""
    job, source, cli = _stopped(tmp_path)
    path = cli.work(source) / "chapters.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if made == "version 1":
        data = {k: v for k, v in data.items() if k not in ("order", "made", "built")}
        data["version"] = 1
    elif made == "no made-with record":
        data["made"] = None
    else:
        data["made"]["voice"][2] = "am_adam"
    path.write_text(json.dumps(data), encoding="utf-8")
    result = _listened(cli, source, job.folder)
    assert (result.code, result.err) == _no_audiobook(cli, source)
    assert started == []


def _shape(change: Callable[[dict[str, Any]], object]) -> Callable[[dict[str, Any]], None]:
    def changed(made: dict[str, Any]) -> None:
        change(made)

    return changed


# each change of the made-with record the run writes, and whether the book still plays
SHAPES: dict[str, tuple[Callable[[dict[str, Any]], None], bool]] = {
    "voice a string": (_shape(lambda m: m.update(voice="xyz")), False),
    "voice a short list": (_shape(lambda m: m.update(voice=m["voice"][:2])), False),
    "voice a long list": (_shape(lambda m: m["voice"].append("af_bella")), False),
    "voice with numbers": (_shape(lambda m: m.update(voice=[1, 2, "af_heart"])), False),
    "voice null": (_shape(lambda m: m.update(voice=None)), False),
    "voice a dict": (_shape(lambda m: m.update(voice={"voice": "af_heart"})), False),
    "no voice": (_shape(lambda m: m.pop("voice")), False),
    "categories a string": (
        _shape(lambda m: m["settings"].update(switched_off="footnote-texts")),
        False,
    ),
    "categories with a number": (_shape(lambda m: m["settings"].update(switched_off=[1])), False),
    "categories with a list": (
        _shape(lambda m: m["settings"].update(switched_off=[["footnote-texts"]])),
        False,
    ),
    "categories null": (_shape(lambda m: m["settings"].update(switched_off=None)), False),
    "a category the run does not know": (
        _shape(lambda m: m["settings"].update(switched_off=["no-such-category"])),
        False,
    ),
    "no categories": (_shape(lambda m: m["settings"].pop("switched_off")), False),
    "settings a list": (_shape(lambda m: m.update(settings=["footnote-texts"])), False),
    "no settings": (_shape(lambda m: m.pop("settings")), False),
    "no output settings": (_shape(lambda m: m.pop("output")), False),
    "output settings a list": (_shape(lambda m: m.update(output=[])), False),
    "no book details": (_shape(lambda m: m.pop("book")), False),
    "book details a string": (_shape(lambda m: m.update(book="paper")), False),
    # the hash binds a key the reader does not know, and the made-with view keeps such a key
    # as it is (`MadeWith`): a later version may add one
    "an extra key": (_shape(lambda m: m.update(extra=1)), True),
    "an extra setting": (_shape(lambda m: m["settings"].update(extra=1)), True),
    "no categories switched off": (_shape(lambda m: m["settings"].update(switched_off=[])), True),
}


@pytest.mark.parametrize("shape", list(SHAPES))
def test_only_a_made_with_record_of_the_shape_the_run_writes_is_trusted(
    tmp_path: Path, started: list[dict[str, Any]], shape: str
) -> None:
    """Each record is hashed again, so only its shape can refuse it: one of another shape
    is no trusted record, and the answer is today's."""
    change, plays = SHAPES[shape]
    job, source, cli = _stopped(tmp_path)
    path = cli.work(source) / "chapters.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data["made"])
    data["settings"] = settings_key(data["made"])
    path.write_text(json.dumps(data), encoding="utf-8")
    result = _listened(cli, source, job.folder)
    if plays:
        assert (result.code, result.err, len(started)) == (0, "", 1)
    else:
        assert (result.code, result.err) == _no_audiobook(cli, source)
        assert started == []


def test_a_vouched_read_along_file_that_is_not_utf8_is_no_audiobook(
    tmp_path: Path, started: list[dict[str, Any]]
) -> None:
    """A chapter record not written by a run may vouch for a read-along file that is not
    UTF-8: it is read as no read-along file, so nothing grows and `listen` says so, without
    raising."""
    job, source, cli = _stopped(tmp_path)
    readalong = next(job.folder.glob("*.readalong.json"))
    raw = b"\xff" + readalong.read_bytes()
    readalong.write_bytes(raw)
    path = cli.work(source) / "chapters.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    (entry,) = [f for f in data["book"] if f["name"] == readalong.name]
    entry.update(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
    path.write_text(json.dumps(data), encoding="utf-8")
    result = _listened(cli, source, job.folder)
    assert (result.code, result.err) == _no_audiobook(cli, source)
    assert started == []


class _Holds:
    """Holds the fake voice at the first sentence of each chapter named until let go: the
    conversion is mid-run, in that chapter, while the test asks the server."""

    def __init__(self, *titles: str) -> None:
        self.points = {first_sentence(t): (threading.Event(), threading.Event()) for t in titles}

    def __call__(self, text: str) -> None:
        for sentence, (reached, go) in self.points.items():
            if sentence in text:
                reached.set()
                assert go.wait(60), "the test never let the voice go on"

    def reached(self, title: str) -> bool:
        return self.points[first_sentence(title)][0].wait(60)

    def go(self, title: str | None = None) -> None:
        for sentence, (_reached, go) in self.points.items():
            if title is None or sentence == first_sentence(title):
                go.set()


@pytest.mark.usefixtures("offline")
def test_the_open_player_answers_while_the_conversion_runs(tmp_path: Path) -> None:
    """`convert` runs on in a thread while the server answers: held in the chapter it is
    speaking (the one before it written, its own not yet), the open page's MP3 and its
    position answer, and a page asked then plays the chapters vouched for so far; once
    the run ends, a page shows the whole book at the same stamp."""
    job, source, cli = _stopped(tmp_path)
    bench = Bench(tmp_path / "server", outside=(job,))
    first = player_data(bench.client.get(f"/documents/{job.id}/listen").text)
    mp3 = f"/api/v1/documents/{job.id}/audiobook/{first['chapters'][0]['file']}"
    start, _end, chapter, _element = first["chunks"][-1]
    position = {"chapter": chapter, "time": start + 0.01, "audiobook": first["audiobook"]}
    holds = _Holds(TITLES[1], TITLES[2])
    cli.voice = FakeVoice(on_speak=holds)
    ended: list[Result] = []
    run = threading.Thread(
        target=lambda: ended.append(cli("convert", source, "-o", job.folder, "-q"))
    )
    run.start()
    try:
        for title, made in ((TITLES[1], 1), (TITLES[2], 2)):
            assert holds.reached(title), f"the conversion never reached {title}"
            assert bench.client.get(mp3).status_code == 200
            saved = bench.client.post(f"/api/v1/documents/{job.id}/position", json=position)
            assert saved.status_code == 204, saved.text
            page = bench.client.get(f"/documents/{job.id}/listen")
            assert page.status_code == 200
            now = player_data(page.text)
            assert [c["title"] for c in now["chapters"]] == list(TITLES[:made])
            assert now["audiobook"] == first["audiobook"]
            holds.go(title)
    finally:
        holds.go()
        run.join(60)
    assert not run.is_alive()
    assert [r.code for r in ended] == [0], ended
    whole = bench.client.get(f"/documents/{job.id}/listen")
    assert whole.status_code == 200
    done = player_data(whole.text)
    assert [c["title"] for c in done["chapters"]] == list(TITLES)
    assert "growing" not in done
    assert done["audiobook"] == first["audiobook"]
    assert 'id="resume-continue"' in whole.text
    assert bench.client.get(mp3).status_code == 200


def test_a_stopped_conversion_of_another_version_has_no_audiobook(
    tmp_path: Path, started: list[dict[str, Any]]
) -> None:
    """The file changed since the conversion stopped: its chapters are another version's,
    and `listen` answers as today."""
    job, source, cli = _stopped(tmp_path)
    source.write_text(book_text(extra="One more sentence."), encoding="utf-8")
    result = _listened(cli, source, job.folder)
    assert (result.code, result.err) == _no_audiobook(cli, source)
    assert started == []


def test_a_stopped_conversion_of_another_document_of_the_same_name_has_no_audiobook(
    tmp_path: Path, started: list[dict[str, Any]]
) -> None:
    """Another file of the same name shares the working folder `convert` chose by the name."""
    job, _source, cli = _stopped(tmp_path)
    other = tmp_path / "elsewhere" / "paper.md"
    other.parent.mkdir()
    other.write_text(book_text(("One", "Two")), encoding="utf-8")
    result = _listened(cli, other, job.folder)
    assert (result.code, result.err) == _no_audiobook(cli, other)
    assert started == []


@pytest.mark.usefixtures("offline")
def test_the_player_of_another_version_plays_no_stopped_conversion(tmp_path: Path) -> None:
    """The server judges a command-line book by the same rule as `listen`: the chapters of
    another version of the file are not this file's."""
    job, source, _cli = _stopped(tmp_path)
    source.write_text(book_text(extra="One more sentence."), encoding="utf-8")
    other = replace(job, document=hashlib.sha256(source.read_bytes()).hexdigest()[:16])
    bench = Bench(tmp_path / "server", outside=(other,))
    page = bench.client.get(f"/documents/{other.id}/listen").text
    assert 'id="player-data"' not in page
    assert "There is no audiobook of this document yet." in page


def test_only_the_folder_given_is_searched_for_a_stopped_conversion(
    tmp_path: Path, started: list[dict[str, Any]]
) -> None:
    """D-295: chapters moved elsewhere are not found from a note naming their folder, nor
    next to the file; they are found where the folder given is theirs."""
    job, source, cli = _stopped(tmp_path)
    moved = tmp_path / "moved"
    job.folder.rename(moved)
    job.folder.mkdir()
    note = {
        "format": "sci2audio-web-audiobook",
        "version": 1,
        "document": job.document,
        "folder": str(moved),
        "made": {"voice": "af_heart", "switched_off": [], "plugins": [], "sci2audio": "1"},
    }
    (job.work / "audiobook.json").write_text(json.dumps(note), encoding="utf-8")
    result = _listened(cli, source, job.folder)
    assert (result.code, result.err) == _no_audiobook(cli, source)
    result = cli("listen", source, "--no-browser")  # no -o: the file's own folder
    assert (result.code, result.err) == _no_audiobook(cli, source)
    assert started == []
    assert _listened(cli, source, moved).code == 0
    (call,) = started
    assert call["outside"][0].folder == moved


def test_no_such_file(cli: Cli, tmp_path: Path, started: list[dict[str, Any]]) -> None:
    assert cli("listen", tmp_path / "nothing.pdf").code == 3
    assert started == []


def test_a_missing_document_record_is_refused(
    cli: Cli, made: tuple[Path, Path], started: list[dict[str, Any]]
) -> None:
    """#378: the page needs the document the job read; without it, no start."""
    source, out = made
    (cli.work(source) / "document.json").unlink()
    result = cli("listen", source, "-o", out)
    assert result.code == 1
    assert "can't be read" in result.err
    assert started == []


def test_the_file_id_is_its_hash_and_follows_a_new_version(tmp_path: Path) -> None:
    """#378: the file is read in blocks and once per version; a new version
    under the same name, time and size gets its own id."""
    from sci2audio.app import file_id

    path = tmp_path / "a.pdf"
    path.write_bytes(b"one")
    assert file_id(path) == hashlib.sha256(b"one").hexdigest()[:16]
    stat = path.stat()
    new = tmp_path / "new.pdf"
    new.write_bytes(b"two")
    os.utime(new, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    os.replace(new, path)
    assert file_id(path) == hashlib.sha256(b"two").hexdigest()[:16]


def test_a_file_rewritten_in_place_within_its_clock_tick_gets_a_new_id(tmp_path: Path) -> None:
    """A rewrite in place keeps the inode, and on Windows often the time: same size, same
    time, new content must still give a new id (failed on windows-latest, PR #403)."""
    from sci2audio.app import file_id

    path = tmp_path / "a.pdf"
    path.write_bytes(b"one")
    stat = path.stat()
    assert file_id(path) == hashlib.sha256(b"one").hexdigest()[:16]
    path.write_bytes(b"two")
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert path.stat().st_ino == stat.st_ino
    assert file_id(path) == hashlib.sha256(b"two").hexdigest()[:16]


def test_a_file_older_than_two_seconds_is_read_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sci2audio.app.config as config

    path = tmp_path / "old.pdf"
    path.write_bytes(b"old")
    an_hour_ago = time.time_ns() - 3_600_000_000_000
    os.utime(path, ns=(an_hour_ago, an_hour_ago))
    reads: list[str] = []
    hash_ = config._hash
    monkeypatch.setattr(config, "_hash", lambda p: reads.append(p) or hash_(p))
    first = config.file_id(path)
    assert config.file_id(path) == first == hashlib.sha256(b"old").hexdigest()[:16]
    assert len(reads) == 1
    assert config.RACY_NS == 2_000_000_000
