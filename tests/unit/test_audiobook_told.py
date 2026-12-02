"""What a person is told about a document's audiobook today (#1533, #1532).

Characterisation tests: each builds an audiobook in one situation (`audiobook_builder`) and
pins every place that tells a person about it, as drawn or sent: the library row (its chip,
the length on its meta line, where its title leads, the Listened column) and the rail's
shelf; the Prepare page (its Listen tab, its removal box, each chapter's state); the Listen
page (what plays or the problem it names, the chapter states it lists, the length in its
header); the documents API (`has_audio`, each chapter's state); and `sci2audio listen` (its
answer and exit code).

The situations are the disagreement cases of the spec, where the four answers the code
gives today to "does it have an audiobook" (the record file exists; the length the library
works out; whether it plays; the chapter states) say different things. These tests are the
safety net of the refactor that gives the audiobook's state one module: what they pin must
not change, even where it looks wrong. A case an issue will rule on names that issue.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from audiobook_builder import (
    TITLES,
    Bench,
    book_text,
    break_record,
    command_line,
    finished,
    growing,
    made_from,
    move_folder,
    real_job,
    remove_every_file,
    remove_one_mp3,
    save_output_folder,
    stop_job,
)
from web_helpers import offline as offline

import sci2audio.web

pytestmark = pytest.mark.usefixtures("offline")


# ---- reading what a person is told -------------------------------------------------------


def _text(fragment: str) -> str:
    """The words of an HTML fragment as a screen reader reads them, on one line."""
    words = html.unescape(re.sub(r"<[^>]+>", " ", fragment)).replace("\N{NO-BREAK SPACE}", " ")
    return " ".join(words.split())


def _rooted(text: str, root: Path) -> str:
    """`text` with the test's folder written as <root>, its paths with forward slashes on
    every system."""
    return text.replace(str(root), "<root>").replace("\\", "/")


def _found(pattern: str, text: str) -> str:
    match = re.search(pattern, text, re.S)
    return "" if match is None else match[1]


@dataclass(frozen=True)
class Row:
    """A row of the library: its chip ("state: words"), the length on its meta line, where
    its title leads ("listen" or "document"), and its Listened column."""

    chip: str
    length: str
    link: str
    listened: str


def library_row(page: str, key: str) -> Row:
    row = page.split(f'<tr id="row-{key}"')[1].split("</tr>")[0]
    chip = _found(r'(<span class="chip [^"]*" data-state="[^"]*">.*?</span>)', row)
    state = _found(r'data-state="([^"]*)"', chip)
    meta = _text(_found(r'<span class="meta">(.*?)</span>', row))
    length = next((part for part in meta.split(" · ") if part.endswith(" min")), "")
    href = _found(r'<a class="title" href="([^"]*)"', row)
    listened = _text(_found(r'<td class="progress">(.*?)</td>', row))
    link = "listen" if href.endswith("/listen") else "document"
    return Row(f"{state}: {_text(chip)}", length, link, listened)


def shelf_item(page: str, key: str) -> str:
    """The rail's item for a document opened lately: where it leads and what it says."""
    rail = page.split('<nav class="rail"')[1].split("</nav>")[0]
    item = rf'<a href="/documents/{key}(/listen)?" class="recent".*?<span class="m">(.*?)</span>'
    match = re.search(item, rail, re.S)
    if match is None:
        return ""
    return f"{'listen' if match[1] else 'document'}: {_text(match[2])}"


@dataclass(frozen=True)
class Listen:
    """The Listen page: what plays ("plays N chapters", and "growing" for a book still
    growing) or the problem it names; the state of each chapter it lists as not playable;
    the length in its header."""

    plays: str
    chapters: tuple[str, ...]
    length: str


def listen_page(client: Any, key: str, root: Path) -> Listen:
    answer = client.get(f"/documents/{key}/listen")
    assert answer.status_code == 200, answer.text
    page = answer.text
    data = _found(r'<script id="player-data" type="application/json">(.*?)</script>', page)
    if data:
        found = json.loads(data)
        plays = f"plays {len(found['chapters'])} chapters"
        plays += ", growing" if "growing" in found else ""
    else:
        plays = _text(_found(r'<p class="note" id="listen-problem">(.*?)</p>', page))
    states = tuple(_text(s) for s in re.findall(r'chapter-state">(.*?)</span>', page, re.S))
    meta = _found(r'<header class="paper-head">.*?<p class="meta">(.*?)</p>', page)
    parts = [_text(part) for part in re.findall(r"<span>(.*?)</span>", meta)]
    length = next((part for part in parts if part.endswith(" of audio")), "")
    return Listen(_rooted(plays, root), states, length)


@dataclass(frozen=True)
class Prepare:
    """The Prepare page: its Listen tab ("link", or its words when it is no link), whether
    its removal box says an audiobook goes too (`data-audio`), each chapter's state."""

    tab: str
    removal: bool
    chapters: tuple[str, ...]


def prepare_page(client: Any, key: str) -> Prepare:
    answer = client.get(f"/documents/{key}")
    assert answer.status_code == 200, answer.text
    page = answer.text
    tab = _found(r'(<(a|span)[^>]*id="tab-listen".*?</\2>)', page)
    removal = re.search(r'class="danger remove-now" data-document="[^"]*" data-audio="yes"', page)
    chapters = tuple(re.findall(r'class="chapter-made ([\w-]+)" id="chapter-state-\d+"', page))
    return Prepare("link" if tab.startswith("<a ") else _text(tab), removal is not None, chapters)


@dataclass(frozen=True)
class Api:
    """The documents API: the document's `has_audio` (the list says the same), and each
    chapter's state in the chapters API."""

    has_audio: bool
    chapters: tuple[str | None, ...]


def documents_api(client: Any, key: str) -> Api:
    one = client.get(f"/api/v1/documents/{key}").json()
    listed = [d for d in client.get("/api/v1/documents").json() if d["id"] == key]
    assert listed == [one]
    chapters = client.get(f"/api/v1/documents/{key}/chapters").json()
    return Api(one["has_audio"], tuple(c["state"] for c in chapters))


@dataclass(frozen=True)
class Told:
    row: Row
    shelf: str
    prepare: Prepare
    listen: Listen
    api: Api


# the record of when a page was opened, which the pages write (#389), and a running job's
# lock, which Windows does not let anyone read while it is held
NOT_READ = {"opened.json", "job.lock"}


def _files(*folders: Path) -> dict[Path, bytes]:
    """Every file in the folders with its bytes."""
    return {
        path: path.read_bytes()
        for folder in folders
        if folder.is_dir()
        for path in folder.rglob("*")
        if path.is_file() and path.name not in NOT_READ
    }


def told(bench: Bench, key: str) -> Told:
    """Everything the interface tells about the document's audiobook, in the order a person
    meets it (the Prepare page first, so the shelf lists the document). Telling it writes,
    moves or deletes no file of the audiobook or of its records."""
    folders = (bench.config.work_root, bench.config.output_folder, bench.root / "other")
    before = _files(*folders)
    prepare = prepare_page(bench.client, key)
    listen = listen_page(bench.client, key, bench.root)
    page = bench.client.get("/").text
    api = documents_api(bench.client, key)
    assert _files(*folders) == before
    return Told(library_row(page, key), shelf_item(page, key), prepare, listen, api)


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(tmp_path)


@pytest.fixture
def key(bench: Bench) -> str:
    """The three-chapter book, opened and analysed."""
    return bench.open()


# ---- what is told, situation by situation ------------------------------------------------

NOTHING = Row("analysed: Checked, no audio yet", "", "document", "— no audiobook yet")
READY = Row("ready: Ready", "1 min", "listen", "Not started")
ALL_MADE = ("generated", "generated", "generated")
NO_STATES = (None, None, None)
PLAYS_ALL = Listen("plays 3 chapters", (), "1 min of audio")
CANT_BE_READ = "The record of this audiobook can't be read. Make the audiobook again."
FILES_GONE = "The audiobook files are no longer in <root>/out/paper. Make the audiobook again."


def test_no_audiobook(bench: Bench, key: str) -> None:
    assert told(bench, key) == Told(
        NOTHING,
        "document: Checked, no audio yet",
        Prepare("Listen · No audio yet", removal=False, chapters=()),
        Listen("There is no audiobook of this document yet.", (), ""),
        Api(has_audio=False, chapters=NO_STATES),
    )


def test_a_finished_audiobook(bench: Bench, key: str) -> None:
    finished(bench, key)
    assert told(bench, key) == Told(
        READY,
        "listen: Not started",
        Prepare("link", removal=True, chapters=ALL_MADE),
        PLAYS_ALL,
        Api(has_audio=True, chapters=ALL_MADE),
    )


def test_one_mp3_deleted(bench: Bench, key: str) -> None:
    """#1304: partly made, its chapters made listed and the others offered again (#1244);
    the row leads to the document page, the tab to the Listen page."""
    remove_one_mp3(finished(bench, key))
    some = ("generated", "not-generated", "generated")
    assert told(bench, key) == Told(
        Row("partly: 2 of 3 chapters ready", "", "document", "— no audiobook yet"),
        "document: 2 of 3 chapters ready",
        Prepare("link", removal=True, chapters=some),
        Listen(
            "Some chapters' files are no longer in <root>/out/paper. "
            "Generate them again to listen to the audiobook.",
            ("generated", "not generated", "generated"),
            "",
        ),
        Api(has_audio=True, chapters=some),
    )


def test_every_file_deleted(bench: Bench, key: str) -> None:
    """#1260: the record stays and nothing plays; the API and the removal box still say
    there is an audiobook (#1529 rules on the API)."""
    remove_every_file(finished(bench, key))
    assert told(bench, key) == Told(
        NOTHING,
        "document: Checked, no audio yet",
        Prepare("Listen · No audio yet", removal=True, chapters=()),
        Listen(FILES_GONE, (), ""),
        Api(has_audio=True, chapters=NO_STATES),
    )


def test_a_broken_record(bench: Bench, key: str) -> None:
    """#1529: the API and the removal box say there is an audiobook, the pages that none
    plays; each chapter still reads as made, from the chapter record."""
    break_record(finished(bench, key))
    assert told(bench, key) == Told(
        NOTHING,
        "document: Checked, no audio yet",
        Prepare("Listen · No audio yet", removal=True, chapters=ALL_MADE),
        Listen(CANT_BE_READ, (), ""),
        Api(has_audio=True, chapters=ALL_MADE),
    )


def test_a_record_of_another_version(bench: Bench, key: str) -> None:
    """#1529: as a broken record; the page does not say "another version" as
    `sci2audio listen` does."""
    made_from(bench, key, book_text(extra="One more sentence."))
    assert told(bench, key) == Told(
        NOTHING,
        "document: Checked, no audio yet",
        Prepare("Listen · No audio yet", removal=True, chapters=ALL_MADE),
        Listen(CANT_BE_READ, (), ""),
        Api(has_audio=True, chapters=ALL_MADE),
    )


def test_a_record_of_another_document(bench: Bench, key: str) -> None:
    """#1529: the other document has two chapters, so this one's third reads as not made:
    the Listen tab is a link to a page that says the record can't be read and lists them."""
    made_from(bench, key, book_text(("One", "Two")), "other.md")
    two = ("generated", "generated", "not-generated")
    assert told(bench, key) == Told(
        NOTHING,
        "document: Checked, no audio yet",
        Prepare("link", removal=True, chapters=two),
        Listen(CANT_BE_READ, ("generated", "generated", "not generated"), ""),
        Api(has_audio=True, chapters=two),
    )


GROWN_ONE = ("generated", "not-generated", "not-generated")
STOPPED = Told(
    Row("partly: 1 of 3 chapters ready", "1 min", "listen", "Not started"),
    "listen: Not started",
    Prepare("link", removal=False, chapters=GROWN_ONE),
    Listen("plays 1 chapters, growing", ("not generated", "not generated"), "1 min of audio"),
    Api(has_audio=False, chapters=GROWN_ONE),
)


@pytest.fixture
def held(bench: Bench, key: str) -> Iterator[str]:
    """A real audio job of the book held in its second chapter, the first playable."""
    job = real_job(bench, key, hold_in=TITLES[1])
    try:
        yield job
    finally:
        bench.gate.release()


def test_growing_while_its_job_runs(bench: Bench, key: str, held: str) -> None:
    coming = ("generated", "generating", "generating")
    assert told(bench, key) == Told(
        Row("making: Making audio", "1 min", "listen", "44 % made"),
        "",  # the running job is drawn on the shelf on its own
        Prepare("link", removal=False, chapters=coming),
        Listen(
            "plays 1 chapters, growing", ("being generated", "being generated"), "1 min of audio"
        ),
        Api(has_audio=False, chapters=coming),
    )


def test_growing_once_its_job_is_stopped_and_after_a_restart(
    bench: Bench, key: str, held: str
) -> None:
    stop_job(bench, held)
    assert told(bench, key) == STOPPED
    bench.restart()
    assert told(bench, key) == STOPPED


def test_a_growing_book_built_reads_as_one_after_a_restart(bench: Bench, key: str) -> None:
    growing(bench, key, 1)
    assert told(bench, key) == STOPPED


def test_a_chapter_deleted_while_its_job_runs(bench: Bench, key: str) -> None:
    """#1295 point 1: the first chapter's MP3 deleted while the job speaks the third reads
    as "being generated", though the job will not make it again; the growing book no
    longer plays, so the Listen page says there is no audiobook while its tab is a link."""
    real_job(bench, key, hold_in=TITLES[2])
    try:
        remove_one_mp3(bench.built(key), 0)
        deleted = ("generating", "generated", "generating")
        assert told(bench, key) == Told(
            Row("making: Making audio", "", "document", "77 % made"),
            "",
            Prepare("link", removal=False, chapters=deleted),
            Listen("There is no audiobook of this document yet.", (), ""),
            Api(has_audio=False, chapters=deleted),
        )
    finally:
        bench.gate.release()


def test_only_the_readalong_file_deleted(bench: Bench) -> None:
    """#1295 point 3: with a chapter never chosen (the references, left out by default),
    the page says some chapters' files are gone, though only the read-along file is."""
    key = bench.open(book_text((*TITLES, "References")))
    book = finished(bench, key)
    next(book.folder.glob("*.readalong.json")).unlink()
    states = ("generated", "generated", "generated", "not-generated")
    assert told(bench, key) == Told(
        NOTHING,
        "document: Checked, no audio yet",
        Prepare("link", removal=True, chapters=states),
        Listen(
            "Some chapters' files are no longer in <root>/out/paper. "
            "Generate them again to listen to the audiobook.",
            ("generated", "generated", "generated", "not generated"),
            "",
        ),
        Api(has_audio=True, chapters=states),
    )


def test_the_recorded_folder_gone(bench: Bench, key: str) -> None:
    """#1531: the folder renamed; none of the candidate folders holds the audiobook."""
    move_folder(finished(bench, key))
    assert told(bench, key) == Told(
        NOTHING,
        "document: Checked, no audio yet",
        Prepare("Listen · No audio yet", removal=True, chapters=()),
        Listen(FILES_GONE, (), ""),
        Api(has_audio=True, chapters=NO_STATES),
    )


def test_a_changed_output_folder(bench: Bench, key: str, tmp_path: Path) -> None:
    """The folder recorded for the audiobook comes before the saved output folder (D-295)."""
    finished(bench, key)
    save_output_folder(bench, tmp_path / "elsewhere")
    assert told(bench, key) == Told(
        READY,
        "listen: Not started",
        Prepare("link", removal=True, chapters=ALL_MADE),
        PLAYS_ALL,
        Api(has_audio=True, chapters=ALL_MADE),
    )


# ---- an audiobook the command line made (#154) ---------------------------------------------


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Each server start `sci2audio listen` asks for, instead of a real one."""
    calls: list[dict[str, Any]] = []

    def run(**kwargs: Any) -> int:
        calls.append(kwargs)
        return 0

    monkeypatch.setattr(sci2audio.web, "run", run)
    return calls


@dataclass(frozen=True)
class Outside:
    """A command-line audiobook as told: its library row and Listen page while a server
    opened by `sci2audio listen` serves it, and what `sci2audio listen` answers now (its
    exit code and its message)."""

    row: Row
    listen: Listen
    code: int
    said: str


def told_outside(tmp_path: Path, job: Any, source: Path, cli: Any) -> Outside:
    bench = Bench(tmp_path / "server", outside=(job,))
    before = _files(job.work, job.folder)
    listen = listen_page(bench.client, job.id, tmp_path)
    row = library_row(bench.client.get("/").text, job.id)
    assert _files(job.work, job.folder) == before
    result = cli("listen", source, "-o", job.folder, "--no-browser")
    said = _rooted((result.err or result.out).strip(), tmp_path)
    return Outside(row, listen, result.code, said)


ON_THE_START_PAGE = "paper.md: its audiobook is on the start page of the interface."
FROM_THE_COMMAND_LINE = Row("cli: From the command line", "", "listen", "Not started")
CLI_FILES_GONE = Listen(
    "The audiobook files are no longer in <root>/book. Make the audiobook again.", (), ""
)


def test_a_command_line_audiobook(tmp_path: Path, started: list[dict[str, Any]]) -> None:
    job, source, cli = command_line(tmp_path)
    assert told_outside(tmp_path, job, source, cli) == Outside(
        FROM_THE_COMMAND_LINE, PLAYS_ALL, 0, ON_THE_START_PAGE
    )
    assert len(started) == 1


@pytest.mark.parametrize("gone", ["one MP3", "every MP3", "every file"])
def test_a_command_line_audiobook_with_files_deleted(
    tmp_path: Path, started: list[dict[str, Any]], gone: str
) -> None:
    """#1295 point 2: the row still reads as one that plays: a Listen link and "Not
    started", while its Listen page and `sci2audio listen` say the files are gone."""
    job, source, cli = command_line(tmp_path)
    doomed = {
        "one MP3": sorted(job.folder.glob("*.mp3"))[1:2],
        "every MP3": sorted(job.folder.glob("*.mp3")),
        "every file": sorted(job.folder.iterdir()),
    }[gone]
    for path in doomed:
        path.unlink()
    assert told_outside(tmp_path, job, source, cli) == Outside(
        FROM_THE_COMMAND_LINE,
        CLI_FILES_GONE,
        3,
        "sci2audio: the audiobook files are not in <root>/book",
    )
    assert started == []


def test_sci2audio_listen_on_a_conversion_stopped_part_way(
    tmp_path: Path, started: list[dict[str, Any]]
) -> None:
    """#1530: the chapters made are there, but `listen` knows only a finished audiobook;
    a server that serves the job anyway plays nothing either (the command line writes no
    note of what the book is made with)."""
    job, source, cli = command_line(tmp_path, stop_in=TITLES[1])
    assert sorted(p.suffix for p in job.folder.iterdir()) == [".json", ".mp3"]
    assert told_outside(tmp_path, job, source, cli) == Outside(
        Row("cli: From the command line", "", "listen", "— no audiobook yet"),
        Listen("There is no audiobook of this document yet.", (), ""),
        3,
        "sci2audio: no audiobook of paper.md in <root>/cli/work/paper; "
        "run `sci2audio convert` first",
    )
    assert started == []


def test_sci2audio_listen_on_a_broken_record(tmp_path: Path, started: list[dict[str, Any]]) -> None:
    job, source, cli = command_line(tmp_path)
    (job.work / "audio.json").write_text("{", encoding="utf-8")
    assert told_outside(tmp_path, job, source, cli) == Outside(
        Row("cli: From the command line", "", "listen", "— no audiobook yet"),
        Listen(CANT_BE_READ, (), ""),
        1,
        "sci2audio: the record of the audiobook in <root>/cli/work/paper can't be read",
    )
    assert started == []


def test_sci2audio_listen_on_another_version_of_the_file(
    tmp_path: Path, started: list[dict[str, Any]]
) -> None:
    """The file changed since `convert`: `listen` refuses before any server starts, so only
    its answer is told."""
    job, source, cli = command_line(tmp_path)
    source.write_text(book_text(extra="One more sentence."), encoding="utf-8")
    result = cli("listen", source, "-o", job.folder, "--no-browser")
    assert (result.code, _rooted(result.err, tmp_path)) == (
        1,
        "sci2audio: the audiobook in <root>/cli/work/paper was made from another version of "
        "paper.md; run `sci2audio convert` again\n",
    )
    assert started == []
