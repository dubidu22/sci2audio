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
import os
import re
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from audiobook_builder import (
    TITLES,
    Bench,
    Built,
    book_text,
    break_record,
    command_line,
    end_job,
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
from sci2audio.web.pages import shown_path
from sci2audio.web.player import RECORD
from sci2audio.web.project import PROJECT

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


def _offered(page: str, root: Path) -> str:
    """What the page's Generate buttons offer to make again: the chapters of "Generate the
    remaining chapters" with the folder they go to, then each chapter's own button; ""
    when none is offered."""
    rest = _found(r'(<button[^>]*id="generate-rest"[^>]*>)', page)
    singles = re.findall(r'class="sm generate" data-chapter="(\d+)"', page)
    if not rest and not singles:
        return ""
    chapters = html.unescape(_found(r'data-chapters="([^"]*)"', rest))
    output = html.unescape(_found(r'data-output="([^"]*)"', rest))
    return _rooted(f"rest {chapters} into {output}; buttons {' '.join(singles)}", root)


# a size counts every byte of the working folder, whose records hold the test's own paths,
# so it differs from one machine to the next; the words around it do not
_SIZE = re.compile(r"\d[\d.,]* (?:KB|MB|bytes?)\b")


def _removal_box(page: str, root: Path) -> tuple[str, ...]:
    """The removal box's lines, as drawn as the page loads (its button's words last), sizes
    left out."""
    box = _found(r'<div class="remove-box">(.*?)</div>', page)
    lines = (_text(line) for line in re.findall(r"<p[^>]*>(.*?)</p>", box, re.S))
    return tuple(_SIZE.sub("<size>", _rooted(line, root)) for line in lines)


@dataclass(frozen=True)
class Row:
    """A row of the library: its chip ("state: words"), the length on its meta line, where
    its title leads ("listen", "document", or "none" for a title that is no link), and its
    Listened column."""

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
    link = "listen" if href.endswith("/listen") else "document" if href else "none"
    return Row(f"{state}: {_text(chip)}", length, link, listened)


def shelf_item(page: str, key: str) -> str:
    """The rail's item for a document opened lately: where it leads and what it says, and
    the chip and length of a book that plays in part (#1834, after a "|"); for the
    document of the running job, that job's own item."""
    rail = page.split('<nav class="rail"')[1].split("</nav>")[0]
    item = rf'<a href="/documents/{key}(/listen)?" class="recent"(.*?)</a>'
    match = re.search(item, rail, re.S)
    if match is not None:
        said = _text(_found(r'<span class="m">(.*?)</span>', match[2]))
        chip = _found(r'(<span class="chip [^"]*" data-state="[^"]*">.*?</span>)', match[2])
        if chip:
            state = _found(r'data-state="([^"]*)"', chip)
            length = _text(_found(r'<span class="len">(.*?)</span>', match[2]))
            said += f" | {state}: {_text(chip)}, {length}"
        return f"{'listen' if match[1] else 'document'}: {said}"
    job = _found(r'<span class="m" id="shelf-job-state">(.*?)</span>', rail)
    return f"job: {_text(job)}" if job else ""


@dataclass(frozen=True)
class Listen:
    """The Listen page: what plays ("plays N chapters of T s", T its timeline's length to
    0.1 s, and "growing" for a book still growing) or the problem it names; the state of
    each chapter it lists as not playable; the length in its header; what its Generate
    buttons offer (`_offered`)."""

    plays: str
    chapters: tuple[str, ...]
    length: str
    offered: str = ""


def listen_page(client: Any, key: str, root: Path) -> Listen:
    answer = client.get(f"/documents/{key}/listen")
    assert answer.status_code == 200, answer.text
    page = answer.text
    data = _found(r'<script id="player-data" type="application/json">(.*?)</script>', page)
    if data:
        found = json.loads(data)
        seconds = float(_found(r'<input type="range" id="timeline" min="0" max="([^"]*)"', page))
        plays = f"plays {len(found['chapters'])} chapters of {seconds:.1f} s"
        plays += ", growing" if "growing" in found else ""
    else:
        plays = _text(_found(r'<p class="note" id="listen-problem">(.*?)</p>', page))
    states = tuple(_text(s) for s in re.findall(r'chapter-state">(.*?)</span>', page, re.S))
    meta = _found(r'<header class="paper-head">.*?<p class="meta">(.*?)</p>', page)
    parts = [_text(part) for part in re.findall(r"<span>(.*?)</span>", meta)]
    length = next((part for part in parts if part.endswith(" of audio")), "")
    return Listen(_rooted(plays, root), states, length, _offered(page, root))


# Prepare's message of an audiobook whose folder is not found or can't be read (#1531, #1638)
LOST = r'<div class="callout[^"]*" id="(?:not-found|cannot-read)">(.*?)</div></div>'


@dataclass(frozen=True)
class Prepare:
    """The Prepare page: its Listen tab ("link", or its words when it is no link), whether
    its removal box's button says an audiobook goes too (`data-audio`), each chapter's
    state, what its Generate buttons offer (`_offered`), the removal box's lines, and what
    it says of an audiobook whose folder is not found or can't be read (#1531, #1638; ""
    for nothing)."""

    tab: str
    removal: bool
    chapters: tuple[str, ...]
    offered: str
    box: tuple[str, ...]
    not_found: str = ""


def prepare_page(client: Any, key: str, root: Path) -> Prepare:
    answer = client.get(f"/documents/{key}")
    assert answer.status_code == 200, answer.text
    page = answer.text
    tab = _found(r'(<(a|span)[^>]*id="tab-listen".*?</\2>)', page)
    removal = re.search(r'class="danger remove-now" data-document="[^"]*" data-audio="yes"', page)
    chapters = tuple(re.findall(r'class="chapter-made ([\w-]+)" id="chapter-state-\d+"', page))
    not_found = _text(_found(LOST, page))
    return Prepare(
        "link" if tab.startswith("<a ") else _text(tab),
        removal is not None,
        chapters,
        _offered(page, root),
        _removal_box(page, root),
        _rooted(not_found, root),
    )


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
    prepare = prepare_page(bench.client, key, bench.root)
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
NONE_MADE = ("not-generated", "not-generated", "not-generated")  # a record, no chapter made
PLAYS_ALL = Listen("plays 3 chapters of 10.0 s", (), "1 min of audio")
NO_AUDIOBOOK_YET = "There is no audiobook of this document yet."
BEING_MADE = "The audiobook of this document is being made."  # its audio job runs (#1640)
CANT_BE_READ = "The record of this audiobook can't be read. Make the audiobook again."
FILES_GONE = "The audiobook files are no longer in <root>/out/paper. Make the audiobook again."
SOME_GONE = (
    "Some chapters' files are no longer in <root>/out/paper. "
    "Generate them again to listen to the audiobook."
)
READALONG_GONE = "The read-along file is no longer in <root>/out/paper. Make the audiobook again."
READALONG_GONE_DE = (
    "Die Mitlesedatei ist nicht mehr in <root>/out/paper. Erstellen Sie das Hörbuch neu."
)

# the removal box's lines
GOES = (
    "Removing takes away the copy of the file that sci2audio keeps, its analysis and the "
    "speech cache: <size> in all."
)
ORIGINAL = "The file you opened stays wherever it is on your computer."
REMOVE = "Remove paper.md now"
BOX = (GOES, ORIGINAL, REMOVE)  # no audiobook goes
BOX_BUSY = (
    GOES,
    ORIGINAL,
    "sci2audio is working on this document; you can remove it when the job has ended.",
)
BOX_STAYS = (GOES, ORIGINAL, "Your audiobook files stay where they were made.", REMOVE)


def box_with(files: int, folder: str = "paper", *, busy: bool = False) -> tuple[str, ...]:
    """The box of a document whose project folder holds `files` recorded files, also those
    only the chapter record of an unfinished job names (#2467); `busy` while a job of the
    document runs."""
    goes = (
        f"The audiobook file in <root>/out/{folder} goes too: <size>."
        if files == 1
        else f"The {files} audiobook files in <root>/out/{folder} go too: <size>."
    )
    return (
        GOES,
        goes,
        "Keep the audiobook files",
        ORIGINAL,
        "Files in that folder that sci2audio did not write, or that changed since it wrote "
        "them, stay.",
        BOX_BUSY[-1] if busy else REMOVE,
    )


def test_no_audiobook(bench: Bench, key: str) -> None:
    assert told(bench, key) == Told(
        NOTHING,
        "document: Checked, no audio yet",
        Prepare("Listen · No audio yet", False, (), "", BOX),
        Listen(NO_AUDIOBOOK_YET, (), ""),
        Api(has_audio=False, chapters=NO_STATES),
    )


def test_a_finished_audiobook(bench: Bench, key: str) -> None:
    finished(bench, key)
    assert told(bench, key) == Told(
        READY,
        "listen: Not started",
        Prepare("link", True, ALL_MADE, "", box_with(4)),  # 3 MP3s and the read-along
        PLAYS_ALL,
        Api(has_audio=True, chapters=ALL_MADE),
    )


def test_one_mp3_deleted(bench: Bench, key: str) -> None:
    """#1304: partly made, the other chapter offered again into the audiobook's output
    folder (#1244). #1296: the two chapters left play, so the row and the shelf lead to the
    Listen page with the length of what plays and how far it was heard, and the Listen
    page plays them with the gone chapter's row offering Generate."""
    remove_one_mp3(finished(bench, key))
    some = ("generated", "not-generated", "generated")
    again = "rest [1] into <root>/out; buttons 1"
    assert told(bench, key) == Told(
        Row("partly: 2 of 3 chapters ready", "1 min", "listen", "Not started"),
        "listen: Not started | partly: 2 of 3 chapters ready, 1 min",
        Prepare("link", True, some, again, box_with(3)),
        Listen("plays 2 chapters of 6.6 s", ("not generated",), "1 min of audio", again),
        Api(has_audio=True, chapters=some),
    )


def test_every_file_deleted(bench: Bench, key: str) -> None:
    """#1260: the record stays and nothing plays; the API and the removal box still say
    there is an audiobook, as its record can be read (#1529), the box that its files stay.
    The chapters API says each chapter is not generated, as a chapter record is there
    (#1640); the pages, with no job running, draw no chapter state, as before."""
    remove_every_file(finished(bench, key))
    assert told(bench, key) == Told(
        NOTHING,
        "document: Checked, no audio yet",
        Prepare("Listen · No audio yet", True, (), "", BOX_STAYS),
        Listen(FILES_GONE, (), ""),
        Api(has_audio=True, chapters=NONE_MADE),
    )


def test_a_broken_record(bench: Bench, key: str) -> None:
    """#1529: a record that can't be read is no audiobook, so the API says none, as the
    pages do; the removal box still says an audiobook goes, to clean up. Each chapter
    still reads as made, from the chapter record."""
    break_record(finished(bench, key))
    assert told(bench, key) == Told(
        NOTHING,
        "document: Checked, no audio yet",
        Prepare("Listen · No audio yet", True, ALL_MADE, "", box_with(4)),
        Listen(CANT_BE_READ, (), ""),
        Api(has_audio=False, chapters=ALL_MADE),
    )


def test_a_record_of_another_version(bench: Bench, key: str) -> None:
    """#1529: as a broken record; the page does not say "another version" as
    `sci2audio listen` does."""
    made_from(bench, key, book_text(extra="One more sentence."))
    assert told(bench, key) == Told(
        NOTHING,
        "document: Checked, no audio yet",
        Prepare("Listen · No audio yet", True, ALL_MADE, "", box_with(4)),
        Listen(CANT_BE_READ, (), ""),
        Api(has_audio=False, chapters=ALL_MADE),
    )


def test_a_record_of_another_document(bench: Bench, key: str) -> None:
    """#1529: as a broken record. The other document has two chapters, so this one's third
    reads as not made:
    the Listen tab is a link to a page that says the record can't be read, lists them and
    offers the third again."""
    made_from(bench, key, book_text(("One", "Two")), "other.md")
    two = ("generated", "generated", "not-generated")
    again = "rest [2] into <root>/out; buttons 2"
    assert told(bench, key) == Told(
        NOTHING,
        "document: Checked, no audio yet",
        Prepare("link", True, two, again, box_with(3, "other")),
        Listen(CANT_BE_READ, ("generated", "generated", "not generated"), "", again),
        Api(has_audio=False, chapters=two),
    )


GROWN_ONE = ("generated", "not-generated", "not-generated")
STOPPED = Told(
    Row("partly: 1 of 3 chapters ready", "1 min", "listen", "Not started"),
    "listen: Not started | partly: 1 of 3 chapters ready, 1 min",
    # the job's project file list is written only at its end, but its chapter record names
    # the chapter and the read-along file it wrote: they go (#2467; nothing went, #470)
    Prepare("link", False, GROWN_ONE, "rest [1, 2] into <root>/out; buttons 1 2", box_with(2)),
    Listen(
        "plays 1 chapters of 3.3 s, growing",
        ("not generated", "not generated"),
        "1 min of audio",
        "rest [1, 2] into <root>/out; buttons 1 2",
    ),
    Api(has_audio=False, chapters=GROWN_ONE),
)


@pytest.fixture
def held(bench: Bench, key: str) -> Iterator[str]:
    """A real audio job of the book held in its second chapter, the first playable."""
    client = bench.client  # the server the job runs on, though the test restarts
    job = real_job(bench, key, hold_in=TITLES[1])
    try:
        yield job
    finally:
        end_job(bench, job, client)


def test_growing_while_its_job_runs(bench: Bench, key: str, held: str) -> None:
    """The shelf draws the running job on its own, not as a recent document."""
    coming = ("generated", "generating", "generating")
    assert told(bench, key) == Told(
        Row("making: Making audio", "1 min", "listen", "44 % made"),
        "job: speaking, 44 % done",
        Prepare("link", False, coming, "", box_with(2, busy=True)),
        Listen(
            "plays 1 chapters of 3.3 s, growing",
            ("being generated", "being generated"),
            "1 min of audio",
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
    """The first chapter's MP3 deleted while the job speaks the third: the job made it in
    this run and will not make it again, so it reads as not generated, and the third, which
    the job is making, as being generated. The growing book no longer plays, so the Listen
    page says the audiobook is being made (#1640; it said there was none yet) and lists the
    chapters with their states; nothing is offered while the job runs (one job at a time)."""
    job = real_job(bench, key, hold_in=TITLES[2])
    try:
        remove_one_mp3(bench.built(key), 0)
        deleted = ("not-generated", "generated", "generating")
        assert told(bench, key) == Told(
            Row("making: Making audio", "", "document", "77 % made"),
            "job: speaking, 77 % done",
            Prepare("link", False, deleted, "", box_with(2, busy=True)),
            Listen(BEING_MADE, ("not generated", "generated", "being generated"), ""),
            Api(has_audio=False, chapters=deleted),
        )
    finally:
        end_job(bench, job)


def test_the_only_chapter_made_deleted_while_its_job_runs(bench: Bench, key: str) -> None:
    """#1640: the first chapter's MP3 deleted while the job speaks the second, so no chapter
    is made so far. The chapters API, Prepare and the Listen page still say of each chapter
    what the job's chapter record says: the first, which the job made in this run and will
    not make again, not generated, the others being generated. The Listen page says the
    audiobook is being made, not that there is none yet; nothing is offered, as no folder
    is known as the audiobook's while no chapter is made."""
    job = real_job(bench, key, hold_in=TITLES[1])
    try:
        remove_one_mp3(bench.built(key), 0)
        states = ("not-generated", "generating", "generating")
        assert told(bench, key) == Told(
            Row("making: Making audio", "", "document", "44 % made"),
            "job: speaking, 44 % done",
            Prepare("link", False, states, "", box_with(1, busy=True)),
            Listen(BEING_MADE, ("not generated", "being generated", "being generated"), ""),
            Api(has_audio=False, chapters=states),
        )
    finally:
        end_job(bench, job)


def test_nothing_made_yet_while_its_job_runs(bench: Bench, key: str) -> None:
    """#1640: a document's first audio job, held in its first chapter. It has written no
    chapter record yet, so nothing says which chapters it will make: the chapters API, which
    gives a state whenever a job runs, says not generated of each, and the pages draw no
    state rather than "not generated" beside a chapter about to be made. The Listen page
    says the audiobook is being made."""
    job = real_job(bench, key, hold_in=TITLES[0])
    try:
        assert not (bench.document(key).folder / "chapters.json").exists()
        found = told(bench, key)
        assert (found.prepare.chapters, found.api) == ((), Api(False, NONE_MADE))
        assert found.listen == Listen(BEING_MADE, (), "")
    finally:
        end_job(bench, job)


def _back(client: Any, key: str, language: str = "en") -> tuple[str, str]:
    """The way back at the foot of a Listen page that plays nothing: where it leads and
    its words."""
    page = client.get(f"/documents/{key}/listen", headers={"Accept-Language": language}).text
    foot = page.split('id="listen-problem"')[1]
    links = re.findall(r'<p><a href="([^"]*)">(.*?)</a></p>', foot, re.S)
    assert len(links) == 1, links
    return links[0][0], _text(links[0][1])


def test_the_listen_page_of_a_running_job_leads_back_to_its_progress(
    bench: Bench, key: str
) -> None:
    """#1640: while the job runs the way back is to the job's card on the document page,
    and does not say to make the audiobook; once the job has ended and nothing plays, the
    page is as it was."""
    job = real_job(bench, key, hold_in=TITLES[1])
    try:
        remove_one_mp3(bench.built(key), 0)
        assert _back(bench.client, key) == (
            f"/documents/{key}#making",
            "Back to the document to follow its progress",
        )
        assert _back(bench.client, key, "de") == (
            f"/documents/{key}#making",
            "Zurück zum Dokument, um den Fortschritt zu verfolgen",
        )
        german = said_of_the_files(bench, key, "de")[1]
        assert german == "Das Hörbuch dieses Dokuments wird gerade erstellt."
        assert 'id="making"' in bench.client.get(f"/documents/{key}").text
        stop_job(bench, job)
    finally:
        end_job(bench, job)
    assert listen_page(bench.client, key, bench.root).plays == NO_AUDIOBOOK_YET
    assert _back(bench.client, key) == (
        f"/documents/{key}#step-make",
        "Back to the document to make the audiobook",
    )


def test_a_made_chapter_deleted_while_its_job_makes_it_again(bench: Bench, key: str) -> None:
    """A finished book made again with another speed ("replace"), its job held in the first
    chapter: that chapter's MP3 deleted now is one the job is making, so it reads as being
    generated; the others are still the earlier book's, generated. #1296 (decision 7): the
    Listen page plays the chapters left, as it plays the whole earlier book while the job
    runs, and draws the deleted one as being generated, never offering to make again what
    the job is making. It said the audiobook was being made (#1640) before."""
    finished(bench, key)
    job = real_job(bench, key, hold_in=TITLES[0], settings={"speed": 1.2}, overwrite=True)
    try:
        remove_one_mp3(bench.built(key), 0)
        deleted = ("generating", "generated", "generated")
        found = told(bench, key)
        assert (found.prepare.chapters, found.api.chapters) == (deleted, deleted)
        # no chapter to offer while it runs
        assert found.listen == Listen(
            "plays 2 chapters of 6.6 s", ("being generated",), "1 min of audio"
        )
    finally:
        end_job(bench, job)


def test_only_the_readalong_file_deleted(bench: Bench) -> None:
    """With a chapter never chosen (the references, left out by default) and only the
    read-along file gone, the Listen page names the read-along file, not chapters' files,
    and still offers the references, whose making writes the read-along file again."""
    key = bench.open(book_text((*TITLES, "References")))
    book = finished(bench, key)
    next(book.folder.glob("*.readalong.json")).unlink()
    states = ("generated", "generated", "generated", "not-generated")
    again = "rest [3] into <root>/out; buttons 3"
    assert told(bench, key) == Told(
        NOTHING,
        "document: Checked, no audio yet",
        Prepare("link", True, states, again, box_with(3)),
        Listen(READALONG_GONE, ("generated", "generated", "generated", "not generated"), "", again),
        Api(has_audio=True, chapters=states),
    )
    assert said_of_the_files(bench, key, "de") == ("", READALONG_GONE_DE)


def test_only_the_readalong_file_deleted_with_every_chapter_made(bench: Bench, key: str) -> None:
    """Every chapter made and only the read-along file gone: the Listen page names it, and
    no chapter is offered, as none is missing."""
    book = finished(bench, key)
    next(book.folder.glob("*.readalong.json")).unlink()
    assert told(bench, key) == Told(
        NOTHING,
        "document: Checked, no audio yet",
        Prepare("Listen · No audio yet", True, ALL_MADE, "", box_with(3)),
        Listen(READALONG_GONE, (), ""),
        Api(has_audio=True, chapters=ALL_MADE),
    )
    assert said_of_the_files(bench, key, "de") == ("", READALONG_GONE_DE)


NOT_FOUND_AT = "The audiobook files were not found where they were made:"
MOVE_BACK = (
    "Move or rename the folder back, connect the drive it is on, or make the audiobook again."
)
NOT_FOUND = f"{NOT_FOUND_AT} <root>/out/paper {MOVE_BACK}"
NOT_FOUND_DE = (
    "Die Dateien des Hörbuchs wurden nicht dort gefunden, wo sie erstellt wurden: "
    "<root>/out/paper Machen Sie das Verschieben oder Umbenennen des Ordners rückgängig, "
    "schließen Sie das Laufwerk an, auf dem er liegt, oder erstellen Sie das Hörbuch neu."
)


def test_the_recorded_folder_gone(bench: Bench, key: str) -> None:
    """#1531, ruled "say it, do not relocate": the folder renamed, so none of the candidate
    folders holds the audiobook; both pages say its files were not found where they were
    made and name that folder, and the box says its files stay."""
    move_folder(finished(bench, key))
    assert told(bench, key) == Told(
        NOTHING,
        "document: Checked, no audio yet",
        Prepare("Listen · No audio yet", True, (), "", BOX_STAYS, NOT_FOUND),
        Listen(NOT_FOUND, (), ""),
        Api(has_audio=True, chapters=NONE_MADE),  # a chapter record is there (#1640)
    )


def said_of_the_files(bench: Bench, key: str, language: str) -> tuple[str, str]:
    """What the Prepare page and the Listen page say of the audiobook's files, in
    `language`, as a browser asking for it sees them."""
    asked = {"Accept-Language": language}
    prepare = bench.client.get(f"/documents/{key}", headers=asked).text
    listen = bench.client.get(f"/documents/{key}/listen", headers=asked).text
    assert f'<html lang="{language}"' in prepare
    on_prepare = _found(LOST, prepare)
    on_listen = _found(r'<p class="note" id="listen-problem">(.*?)</p>', listen)
    return _rooted(_text(on_prepare), bench.root), _rooted(_text(on_listen), bench.root)


def test_the_recorded_folder_gone_in_german(bench: Bench, key: str) -> None:
    move_folder(finished(bench, key))
    assert said_of_the_files(bench, key, "de") == (NOT_FOUND_DE, NOT_FOUND_DE)
    assert said_of_the_files(bench, key, "en") == (NOT_FOUND, NOT_FOUND)


def test_the_folder_moved_back_plays_again(bench: Bench, key: str) -> None:
    """Moving the folder back is the only step: nothing was written while it was away."""
    book = finished(bench, key)
    moved = move_folder(book)
    assert told(bench, key).listen.plays == NOT_FOUND
    moved.rename(book.folder)
    assert told(bench, key) == Told(
        READY,
        "listen: Not started",
        Prepare("link", True, ALL_MADE, "", box_with(4)),
        PLAYS_ALL,
        Api(has_audio=True, chapters=ALL_MADE),
    )


def _tree(*folders: Path) -> dict[Path, bytes | None]:
    """Every folder (None) and file (its bytes) under the folders, but the record of when a
    page was opened, which opening a document's page writes, message or not (#389)."""
    return {
        path: path.read_bytes() if path.is_file() else None
        for folder in folders
        for path in folder.rglob("*")
        if path.name not in NOT_READ
    }


def test_saying_it_writes_moves_and_deletes_nothing(bench: Bench, key: str) -> None:
    """Not even an empty folder where the audiobook was made: its folder is never made
    again, so moving the folder back still works."""
    book = finished(bench, key)
    move_folder(book)
    folders = (bench.config.work_root, bench.config.output_folder)
    before = _tree(*folders)
    for language in ("en", "de"):
        prepare, listen = said_of_the_files(bench, key, language)
        assert prepare == listen != ""
    assert _tree(*folders) == before
    assert not book.folder.exists()


@pytest.mark.parametrize("record", ["missing", "broken", "relative"])
def test_with_the_webs_record_unusable_the_project_folder_is_named(
    bench: Bench, key: str, record: str
) -> None:
    """The web's record of where the audiobook went reads as none when it is missing,
    broken or names a relative folder: the project's own folder, where the audio job made
    the audiobook, is the folder judged, so it is the one named."""
    book = finished(bench, key)
    move_folder(book)
    path = book.work / RECORD
    if record == "missing":
        path.unlink()
    elif record == "broken":
        path.write_text("{", encoding="utf-8")
    else:
        data = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps({**data, "folder": "relative/folder"}), encoding="utf-8")
    assert said_of_the_files(bench, key, "en") == (NOT_FOUND, NOT_FOUND)
    assert said_of_the_files(bench, key, "de") == (NOT_FOUND_DE, NOT_FOUND_DE)


def test_with_no_folder_known_where_it_was_made_the_pages_say_what_they_said(
    bench: Bench, key: str
) -> None:
    """Neither the web's record nor the project's names a folder: only the saved and the
    default output folder are looked in, and neither says where the audiobook was made,
    so none is called that. Listen names the folder it looked in first, as it did, and
    Prepare adds nothing."""
    book = finished(bench, key)
    move_folder(book)
    (book.work / RECORD).unlink()
    (book.work / PROJECT).unlink()
    assert said_of_the_files(bench, key, "en") == (
        "",
        "The audiobook files are no longer in <root>/out. Make the audiobook again.",
    )


# characters a path may hold that show nothing where they stand: zero-width space, non-joiner
# and joiner, the byte order mark, word joiner, soft hyphen, line and paragraph separator, a
# tag character
UNSEEN = (
    "\u200b",
    "\u200c",
    "\u200d",
    "\ufeff",
    "\u2060",
    "\u00ad",
    "\u2028",
    "\u2029",
    "\U000e0041",
)


def test_a_path_is_shown_as_it_is_written_and_never_as_markup(tmp_path: Path) -> None:
    """The folder named is the person's own path: its characters are escaped, it is set
    apart left to right whatever letters it holds (`dir`), and a control character shows
    as its picture rather than moving or hiding the rest; a character that shows nothing
    or moves the lines around it (a format character, a line or paragraph separator) shows
    as U+FFFD. Windows refuses `<`, `"` and control characters in a name."""
    odd = f"folders & \u202eright to left \u05e9\u05dc\u05d5\u05dd {''.join(UNSEEN)}"
    if os.name != "nt":
        odd += ' <b>"x"</b> \x07'
    bench = Bench(tmp_path / odd)
    key = bench.open()
    book = finished(bench, key)
    move_folder(book)
    for url in (f"/documents/{key}", f"/documents/{key}/listen"):
        page = bench.client.get(url).text
        shown = _found(r'<code class="path" dir="ltr">(.*?)</code>', page)
        expected = str(book.folder).replace("\x07", "\u2407")
        for unseen in ("\u202e", *UNSEEN):
            expected = expected.replace(unseen, "\ufffd")
        assert html.unescape(shown) == expected
        for raw in ("<b>", "\u202e", "\x07", *UNSEEN):
            assert raw not in shown


def test_a_name_the_file_system_could_not_decode_is_shown_and_sent() -> None:
    """A byte the file system's encoding can't decode comes back as a lone surrogate, which
    no page can send as UTF-8; C1 controls and DEL show as visible signs too."""
    assert shown_path("/out/a\udc80b\x85c\x7f") == "/out/a\ufffdb\ufffdc\u2421"


def test_files_deleted_in_a_folder_still_there_keep_their_message(bench: Bench, key: str) -> None:
    """With the folder still there and every file in it gone, nothing was moved: the files
    were deleted, so moving a folder back would not help and the pages say what they said
    before; Prepare adds nothing."""
    remove_every_file(finished(bench, key))
    assert said_of_the_files(bench, key, "en") == ("", FILES_GONE)


def test_a_command_line_audiobooks_folder_moved_keeps_its_message(tmp_path: Path) -> None:
    """An audiobook the command line made is looked for in the one folder given, which the
    person named themselves (#154): its Listen page says what it said before."""
    job, _source, _cli = command_line(tmp_path)
    job.folder.rename(job.folder.with_name("book moved"))
    bench = Bench(tmp_path / "server", outside=(job,))
    assert listen_page(bench.client, job.id, tmp_path) == CLI_FILES_GONE


# ---- an audiobook whose folder is gone or can't be read (#1638) ---------------------------

posix_permissions = pytest.mark.skipif(
    sys.platform == "win32" or os.geteuid() == 0, reason="POSIX permissions, not as root"
)
CANT_READ = (
    "The audiobook's folder can't be read: <root>/out/paper Allow sci2audio to read it, "
    "or make the audiobook again."
)
CANT_READ_DE = (
    "Der Ordner des Hörbuchs lässt sich nicht lesen: <root>/out/paper Erlauben Sie "
    "sci2audio, ihn zu lesen, oder erstellen Sie das Hörbuch neu."
)


@dataclass(frozen=True)
class DoneCard:
    """The finished job's card at the top of Prepare: its heading, whether it links to the
    Listen page, and how many files it offers to save."""

    heading: str
    listen: bool
    saves: int


READY_CARD = DoneCard("Your audiobook is ready", True, 4)
NO_CARD = DoneCard("", False, 0)


def done_card(client: Any, key: str) -> DoneCard:
    page = client.get(f"/documents/{key}").text
    card = _found(r'<section class="step making"(.*?)</section>', page)
    return DoneCard(
        _text(_found(r'<span id="result"[^>]*>(.*?)</span>', card)),
        'id="listen-link"' in card,
        len(re.findall(r"<a [^>]*\bdownload>", card)),
    )


def test_the_done_card_goes_once_the_folder_moved_and_comes_back_with_it(
    bench: Bench, key: str
) -> None:
    """#1638 ruling 1: the job of this run made the audiobook; once its folder is renamed
    Prepare shows the message alone, with no "ready", no Listen link and no file to save,
    and reads as it does after a restart. The folder moved back, the card is there again."""
    real_job(bench, key)
    assert done_card(bench.client, key) == READY_CARD
    book = bench.built(key)
    moved = move_folder(book)
    assert done_card(bench.client, key) == NO_CARD
    assert "Your audiobook is ready" not in bench.client.get(f"/documents/{key}").text
    assert said_of_the_files(bench, key, "en") == (NOT_FOUND, NOT_FOUND)
    without_card = prepare_page(bench.client, key, bench.root)
    moved.rename(book.folder)
    assert done_card(bench.client, key) == READY_CARD
    move_folder(book)
    bench.restart()
    assert prepare_page(bench.client, key, bench.root) == without_card


@pytest.mark.parametrize("gone", ["every file", "one MP3", "the read-along file", "changed"])
def test_the_done_card_shows_only_while_the_audiobook_plays(
    bench: Bench, key: str, gone: str
) -> None:
    """#1638 ruling 1: files deleted in a folder still there, or now another audiobook's,
    take the card away too; the page never says "ready" of a book the Listen page can't
    play. #1296: with one MP3 deleted the chapters left play, but the book is not the one
    the job made, so it has no card either and never reads "ready" (decided under #1296)."""
    real_job(bench, key)
    book = bench.built(key)
    if gone == "every file":
        remove_every_file(book)
    elif gone == "one MP3":
        remove_one_mp3(book)
    else:
        readalong = next(book.folder.glob("*.readalong.json"))
        if gone == "changed":
            data = json.loads(readalong.read_text(encoding="utf-8"))
            readalong.write_text(json.dumps({**data, "duration": 99.0}), encoding="utf-8")
        else:
            readalong.unlink()
    assert done_card(bench.client, key) == NO_CARD
    plays = listen_page(bench.client, key, bench.root).plays
    if gone == "one MP3":
        assert plays == "plays 2 chapters of 6.6 s"
    else:
        assert not plays.startswith("plays")


@contextmanager
def no_access(folder: Path) -> Iterator[None]:
    """`folder` with every permission taken away: it can't be listed or entered."""
    mode = folder.stat().st_mode
    folder.chmod(0)
    try:
        yield
    finally:
        folder.chmod(mode)


@posix_permissions
@pytest.mark.parametrize("closed", ["the folder", "the folder above it"])
@pytest.mark.parametrize("made", ["finished", "growing"])
def test_a_folder_that_cant_be_read(bench: Bench, key: str, closed: str, made: str) -> None:
    """#1638 ruling 2: not a fault of the page. Prepare and Listen say the audiobook's
    folder can't be read, name it, and say to allow access or make the audiobook again;
    never to move back a folder that was not moved. The library row is the one of a
    document with nothing to listen to, as it was."""
    book = finished(bench, key) if made == "finished" else growing(bench, key, 1)
    with no_access(book.folder if closed == "the folder" else book.folder.parent):
        assert said_of_the_files(bench, key, "en") == (CANT_READ, CANT_READ)
        assert said_of_the_files(bench, key, "de") == (CANT_READ_DE, CANT_READ_DE)
        page = bench.client.get(f"/documents/{key}").text
        assert 'id="cannot-read"' in page
        assert 'id="not-found"' not in page
        assert library_row(bench.client.get("/").text, key) == NOTHING
    assert said_of_the_files(bench, key, "en")[0] == ""  # readable again: it plays


@posix_permissions
def test_the_done_card_goes_while_the_folder_cant_be_read(bench: Bench, key: str) -> None:
    real_job(bench, key)
    with no_access(bench.built(key).folder):
        assert done_card(bench.client, key) == NO_CARD
        assert said_of_the_files(bench, key, "en") == (CANT_READ, CANT_READ)
    assert done_card(bench.client, key) == READY_CARD


def test_a_file_where_the_folder_was(bench: Bench, key: str) -> None:
    """A file of the folder's name is no folder: the audiobook's files are not found."""
    book = finished(bench, key)
    move_folder(book)
    book.folder.write_text("not a folder", encoding="utf-8")
    assert said_of_the_files(bench, key, "en") == (NOT_FOUND, NOT_FOUND)
    assert library_row(bench.client.get("/").text, key) == NOTHING


def name_not_text(book: Built, extra: str) -> str:
    """Write `extra` after the folder the web's record names, as only an edit by hand
    can: JSON reads a lone surrogate, UTF-8 can't write it. The folder as recorded."""
    path = book.work / RECORD
    data = json.loads(path.read_text(encoding="utf-8"))
    data["folder"] += extra
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(data["folder"])


# a lone surrogate, and the one a byte the file system's encoding can't decode comes back as
NOT_TEXT = {"lone surrogate": chr(0xD800), "undecodable byte": chr(0xDC80)}


@pytest.mark.parametrize("surrogate", NOT_TEXT.values(), ids=list(NOT_TEXT))
@pytest.mark.parametrize("made", ["finished", "growing"])
def test_a_recorded_folder_whose_name_is_not_text(
    bench: Bench, key: str, surrogate: str, made: str
) -> None:
    """#1638 ruling 3: no folder has such a name, so nothing is found in it and the pages,
    which failed, answer: the audiobook plays from the project's own folder, the next
    candidate, and the removal box says the folder recorded, which is none of the
    project's, stays. With the project's folder moved, the folder recorded is the one
    named. Each shows it as Listen shows a folder since #1531, the surrogate as U+FFFD."""
    book = finished(bench, key) if made == "finished" else growing(bench, key, 1)
    name_not_text(book, surrogate + "x")
    shown = "<root>/out/paper\N{REPLACEMENT CHARACTER}x"
    plays = told(bench, key)
    assert plays.listen == (PLAYS_ALL if made == "finished" else STOPPED.listen)
    assert f"Your earlier audiobook in {shown} stays:" in " ".join(plays.prepare.box)
    move_folder(book)
    said = NOT_FOUND.replace("<root>/out/paper", shown)
    assert said_of_the_files(bench, key, "en") == (said, said)
    answer = bench.client.get("/")
    assert answer.status_code == 200
    assert library_row(answer.text, key) == NOTHING
    assert bench.client.get(f"/api/v1/documents/{key}").status_code == 200


def test_a_growing_book_whose_folder_moved(bench: Bench, key: str) -> None:
    """#1638 ruling 4: the book an unfinished run left gets the message of a finished one;
    making it again is offered as for a document with no audiobook, and the box says no
    audiobook goes, as nothing of it is in the project folder."""
    book = growing(bench, key, 1)
    moved = move_folder(book)
    assert told(bench, key) == Told(
        NOTHING,
        "document: Checked, no audio yet",
        Prepare("Listen · No audio yet", False, (), "", BOX, NOT_FOUND),
        Listen(NOT_FOUND, (), ""),
        Api(has_audio=False, chapters=NONE_MADE),  # a chapter record is there (#1640)
    )
    assert said_of_the_files(bench, key, "de") == (NOT_FOUND_DE, NOT_FOUND_DE)
    moved.rename(book.folder)
    assert told(bench, key) == STOPPED


def test_a_growing_book_being_made_again_has_no_message(bench: Bench, key: str) -> None:
    """While the job runs the book is being made again, where the job writes it."""
    move_folder(growing(bench, key, 1))
    job = real_job(bench, key, hold_in=TITLES[1])
    try:
        assert said_of_the_files(bench, key, "en")[0] == ""
    finally:
        end_job(bench, job)


def test_a_changed_output_folder(bench: Bench, key: str, tmp_path: Path) -> None:
    """The folder recorded for the audiobook comes before the saved output folder (D-295),
    and a chapter made again goes to the audiobook's output folder, not the saved one."""
    book = finished(bench, key)
    save_output_folder(bench, tmp_path / "elsewhere")
    assert told(bench, key) == Told(
        READY,
        "listen: Not started",
        Prepare("link", True, ALL_MADE, "", box_with(4)),
        PLAYS_ALL,
        Api(has_audio=True, chapters=ALL_MADE),
    )
    remove_one_mp3(book)
    again = "rest [1] into <root>/out; buttons 1"
    found = told(bench, key)
    assert (found.prepare.offered, found.listen.offered) == (again, again)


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


CLI_NOTHING = Row("analysed: Checked, no audio yet", "", "none", "— no audiobook yet")


@pytest.mark.parametrize(
    ("gone", "row", "said"),
    [
        ("every MP3", CLI_NOTHING, CLI_FILES_GONE),
        ("every file", CLI_NOTHING, CLI_FILES_GONE),
        (
            "the read-along file",
            CLI_NOTHING,
            Listen(
                "The read-along file is no longer in <root>/book. Make the audiobook again.",
                (),
                "",
            ),
        ),
    ],
)
def test_a_command_line_audiobook_with_files_deleted(
    tmp_path: Path, started: list[dict[str, Any]], gone: str, row: Row, said: Listen
) -> None:
    """A command-line book whose files are gone plays nothing, so its row reads as a
    library row in that situation (the chapters still made, or no audio) and has no Listen
    link, the Listen page being the only page it has; its Listen page and `sci2audio
    listen` say the files are gone."""
    job, source, cli = command_line(tmp_path)
    doomed = {
        "one MP3": sorted(job.folder.glob("*.mp3"))[1:2],
        "every MP3": sorted(job.folder.glob("*.mp3")),
        "every file": sorted(job.folder.iterdir()),
        "the read-along file": sorted(job.folder.glob("*.readalong.json")),
    }[gone]
    assert doomed
    for path in doomed:
        path.unlink()
    assert told_outside(tmp_path, job, source, cli) == Outside(
        row, said, 3, "sci2audio: the audiobook files are not in <root>/book"
    )
    assert started == []


def test_a_command_line_audiobook_with_one_mp3_deleted_plays_the_rest(
    tmp_path: Path, started: list[dict[str, Any]]
) -> None:
    """#1296: the chapters left play, on the start page and through `sci2audio listen`,
    which says the others' files are gone; nothing offers to make them (the server only
    plays a command-line book). It read as a book that plays nothing before."""
    job, source, cli = command_line(tmp_path)
    sorted(job.folder.glob("*.mp3"))[1].unlink()
    assert told_outside(tmp_path, job, source, cli) == Outside(
        FROM_THE_COMMAND_LINE,
        Listen("plays 2 chapters of 6.6 s", (), "1 min of audio"),
        0,
        "paper.md: its audiobook, 2 of 3 chapters, is on the start page of the interface; "
        "the files of the others are no longer in <root>/book.",
    )
    assert len(started) == 1


def _row_links(page: str, key: str) -> list[tuple[str, str]]:
    """Every link in the document's library row: where it leads and its name, as a screen
    reader says it (without what is drawn for the eye alone)."""
    row = page.split(f'<tr id="row-{key}"')[1].split("</tr>")[0]
    said = re.sub(r'<span aria-hidden="true">.*?</span>', "", row, flags=re.S)
    return [
        (href, _text(words))
        for href, words in re.findall(r'<a [^>]*href="([^"]*)"[^>]*>(.*?)</a>', said, re.S)
    ]


@pytest.mark.parametrize("stopped", [False, True], ids=["finished", "stopped part-way"])
def test_a_command_line_row_that_plays_nothing_leads_to_why(tmp_path: Path, stopped: bool) -> None:
    """#1640: the row of a command-line book whose files are gone keeps its title without a
    link and its status (#1295), and after the status one link, "Why nothing plays", leads
    to its Listen page, the only page that says why. Its name ends with the title, so two
    such rows' links are told apart. A row that plays has its title's link alone, and a
    web document's row that plays nothing has no such link: its own page says why."""
    job, _source, _cli = command_line(tmp_path, stop_in=TITLES[2] if stopped else None)
    bench = Bench(tmp_path / "server", outside=(job,))
    listen = f"/documents/{job.id}/listen"
    assert _row_links(bench.client.get("/").text, job.id) == [(listen, "paper.md")]
    for path in job.folder.glob("*.mp3"):
        path.unlink()
    page = bench.client.get("/").text
    assert _row_links(page, job.id) == [(listen, "Why nothing plays: paper.md")]
    row = page.split(f'<tr id="row-{job.id}"')[1].split("</tr>")[0]
    assert re.search(r'<span class="chip [^>]*>.*?</span>\s*<a class="why" ', row, re.S)
    assert '<span aria-hidden="true">Why nothing plays</span>' in row  # the words drawn
    assert library_row(page, job.id) == CLI_NOTHING
    german = bench.client.get("/", headers={"Accept-Language": "de"}).text
    assert _row_links(german, job.id) == [(listen, "Warum nichts abgespielt wird: paper.md")]
    assert bench.client.get(listen).status_code == 200

    web = Bench(tmp_path / "web")
    key = web.open()
    remove_every_file(finished(web, key))
    assert [href for href, _ in _row_links(web.client.get("/").text, key)] == [f"/documents/{key}"]


def test_sci2audio_listen_on_a_conversion_stopped_part_way(
    tmp_path: Path, started: list[dict[str, Any]]
) -> None:
    """#1530: `listen` opens the chapters made so far, and the server plays them as the
    Listen page plays a growing book, by what the run's own chapter record says the book is
    made with; the chapters not made are not generated (no job of the server's makes
    them), and nothing offers to make them (the server only plays a command-line book)."""
    job, source, cli = command_line(tmp_path, stop_in=TITLES[1])
    assert sorted(p.suffix for p in job.folder.iterdir()) == [".json", ".mp3"]
    assert told_outside(tmp_path, job, source, cli) == Outside(
        Row("cli: From the command line", "", "listen", "Not started"),
        Listen(
            "plays 1 chapters of 3.3 s, growing",
            ("not generated", "not generated"),
            "1 min of audio",
        ),
        0,
        "paper.md: its audiobook so far, 1 of 3 chapters, is on the start page of the interface.",
    )
    assert len(started) == 1


STOPPED_GONE = ("one MP3", "every MP3", "the read-along file", "the folder moved")


def _undo_some(folder: Path, gone: str) -> None:
    """Do to the folder of a book stopped with two chapters made what a person does."""
    if gone == "the folder moved":
        folder.rename(folder.with_name(folder.name + " moved"))
        return
    doomed = {
        "one MP3": sorted(folder.glob("*.mp3"))[:1],
        "every MP3": sorted(folder.glob("*.mp3")),
        "the read-along file": sorted(folder.glob("*.readalong.json")),
    }[gone]
    assert doomed
    for path in doomed:
        path.unlink()


@pytest.mark.parametrize("gone", STOPPED_GONE)
def test_a_command_line_conversion_stopped_part_way_with_files_gone(
    tmp_path: Path, gone: str
) -> None:
    """A conversion stopped part-way whose files are gone plays nothing, finished or not:
    its row reads as a web document's row in the same state, with no Listen link, the
    Listen page being the only page it has. Showing it writes, moves or deletes nothing."""
    job, _source, _cli = command_line(tmp_path / "cli", stop_in=TITLES[2])
    assert len(list(job.folder.glob("*.mp3"))) == 2
    _undo_some(job.folder, gone)
    bench = Bench(tmp_path / "server", outside=(job,))
    before = _files(job.work, job.folder.parent)
    row = library_row(bench.client.get("/").text, job.id)
    assert _files(job.work, job.folder.parent) == before
    assert row == Row("analysed: Checked, no audio yet", "", "none", "— no audiobook yet")

    web = Bench(tmp_path / "web")
    key = web.open()
    _undo_some(growing(web, key, 2).folder, gone)
    folders = (web.config.work_root, web.config.output_folder)
    before = _files(*folders)
    same = library_row(web.client.get("/").text, key)
    assert _files(*folders) == before
    assert (same.chip, same.length, same.listened) == (row.chip, row.length, row.listened)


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


def test_sci2audio_listen_on_another_document_of_the_same_name(
    tmp_path: Path, started: list[dict[str, Any]]
) -> None:
    """Another file of the same name shares the working folder `convert` chose by the name:
    `listen` calls it another version (#1537)."""
    job, _source, cli = command_line(tmp_path)
    other = tmp_path / "elsewhere" / "paper.md"
    other.parent.mkdir()
    other.write_text(book_text(("One", "Two")), encoding="utf-8")
    result = cli("listen", other, "-o", job.folder, "--no-browser")
    assert (result.code, _rooted(result.err, tmp_path)) == (
        1,
        "sci2audio: the audiobook in <root>/cli/work/paper was made from another version of "
        "paper.md; run `sci2audio convert` again\n",
    )
    assert started == []
