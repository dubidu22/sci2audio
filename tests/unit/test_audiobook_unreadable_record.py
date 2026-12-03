"""A record of the audiobook that can't be read is no audiobook (#1529).

A broken `audio.json`, one of another version of the file and one of another document read
as the record unreadable (`AudiobookState.UNREADABLE`). Then the documents API says there is
no audiobook, as the library and the Listen tab do; the library's chip is worked out from
the audiobook state, so it can't read "ready" for such a record. The removal box still
offers to clean up while the record file is there, and removing works. A finished, whole
audiobook and a growing one are told as before.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from audiobook_builder import (
    Bench,
    book_text,
    break_record,
    finished,
    growing,
    made_from,
)
from test_audiobook_told import NOTHING, READY, Row, library_row, prepare_page, shelf_item
from web_helpers import offline as offline

from sci2audio.app.audiobook import AudiobookState
from sci2audio.web import pages
from sci2audio.web.audiobook import Audiobooks

pytestmark = pytest.mark.usefixtures("offline")


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(tmp_path)


@pytest.fixture
def key(bench: Bench) -> str:
    """The three-chapter book, opened and analysed."""
    return bench.open()


UNREADABLE: dict[str, Callable[[Bench, str], object]] = {
    "broken": lambda bench, key: break_record(finished(bench, key)),
    "another version": lambda bench, key: made_from(
        bench, key, book_text(extra="One more sentence.")
    ),
    "another document": lambda bench, key: made_from(
        bench, key, book_text(("One", "Two")), "other.md"
    ),
}


def _has_audio(bench: Bench, key: str) -> tuple[bool, bool]:
    """The documents API's `has_audio` for the document, alone and in the list."""
    one = bench.client.get(f"/api/v1/documents/{key}").json()
    listed = [d for d in bench.client.get("/api/v1/documents").json() if d["id"] == key]
    return one["has_audio"], listed[0]["has_audio"]


def _chip(bench: Bench, key: str) -> str:
    """The library's chip worked out from the job board and the document's audiobook."""
    book = Audiobooks(bench.state)(key)
    assert book is not None
    return pages._state_of(bench.state, bench.document(key), book=book.state)


# ---- a record that can't be read --------------------------------------------------------


@pytest.mark.parametrize("case", UNREADABLE)
def test_the_documents_api_reports_no_audiobook(bench: Bench, key: str, case: str) -> None:
    UNREADABLE[case](bench, key)
    assert (bench.document(key).folder / "audio.json").is_file()
    assert _has_audio(bench, key) == (False, False)


@pytest.mark.parametrize("case", UNREADABLE)
def test_the_library_shows_no_ready_chip_and_no_listen_link(
    bench: Bench, key: str, case: str
) -> None:
    UNREADABLE[case](bench, key)
    book = Audiobooks(bench.state)(key)
    assert book is not None
    assert book.state is AudiobookState.UNREADABLE
    assert _chip(bench, key) == "analysed"
    prepare_page(bench.client, key, bench.root)  # opens the document, so the shelf lists it
    page = bench.client.get("/").text
    assert library_row(page, key) == NOTHING
    assert shelf_item(page, key) == "document: Checked, no audio yet"


@pytest.mark.parametrize("case", UNREADABLE)
def test_the_removal_box_is_offered_and_removing_works(bench: Bench, key: str, case: str) -> None:
    UNREADABLE[case](bench, key)
    work = bench.document(key).folder
    assert (work / "audio.json").is_file()
    assert prepare_page(bench.client, key, bench.root).removal  # the box says an audiobook goes
    library = bench.client.get("/").text
    assert f'data-document="{key}" data-audio="yes"' in library
    removed = bench.client.delete(f"/api/v1/documents/{key}?keep_audiobook=false")
    assert removed.status_code == 200, removed.text
    assert not work.exists()
    assert [d["id"] for d in bench.client.get("/api/v1/documents").json()] == []


# ---- told as before -----------------------------------------------------------------------


def test_a_finished_whole_audiobook_is_told_as_before(bench: Bench, key: str) -> None:
    finished(bench, key)
    assert _has_audio(bench, key) == (True, True)
    assert library_row(bench.client.get("/").text, key) == READY


def test_a_finished_whole_audiobook_reads_ready(bench: Bench, key: str) -> None:
    finished(bench, key)
    assert _chip(bench, key) == "ready"


def test_a_growing_audiobook_is_told_as_before(bench: Bench, key: str) -> None:
    """No `audio.json` yet: the API says no audiobook, the library that it is partly made,
    its title leading to the Listen page."""
    growing(bench, key, 1)
    assert _has_audio(bench, key) == (False, False)
    row = Row("partly: 1 of 3 chapters ready", "1 min", "listen", "Not started")
    assert library_row(bench.client.get("/").text, key) == row
