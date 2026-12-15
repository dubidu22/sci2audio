"""Removing a document after an audio job that was stopped (#2467): its audiobook files go
as the page counts them, also those the stopped job wrote, which only the document's chapter
record names, and a file the person changed stays. Real jobs through the API with the fake
voice and real ffmpeg, over `test_web_regenerate.py`'s `Shelf`."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_web_regenerate import OLDER, RESULTS, Shelf
from web_helpers import (
    offline,  # noqa: F401 - fixture
    voices_installed,  # noqa: F401 - fixture
)

pytestmark = pytest.mark.usefixtures("offline", "voices_installed")


def promised(shelf: Shelf) -> int:
    """How many audiobook files the document page says go with the document."""
    page = shelf.client.get(f"/documents/{shelf.doc}").text
    found = re.findall(r"The (\d+) audiobook files in .*? go too|The audiobook file in", page)
    assert len(found) == 1, found
    return int(found[0] or 1)


def stopped(tmp_path: Path, kind: str) -> Shelf:
    """A job of `kind` stopped in the third chapter, after the first two were made anew."""
    shelf = Shelf(tmp_path)
    if kind == "first Make":
        shelf.stopped(RESULTS)
        return shelf
    if kind == "Regenerate":
        shelf.made(OLDER)
    else:
        shelf.made()
    shelf.sounds_otherwise()  # so the new files are not the bytes the old book recorded
    if kind == "Regenerate":
        shelf.stopped(RESULTS, regenerate=True)
    else:
        shelf.stopped(RESULTS, overwrite=True)
    return shelf


KINDS = ["Regenerate", "Replace", "first Make"]


@pytest.mark.parametrize("kind", KINDS)
def test_every_file_the_page_counts_goes_after_a_stopped_job(tmp_path: Path, kind: str) -> None:
    shelf = stopped(tmp_path, kind)
    there = sorted(p.name for p in shelf.folder.iterdir())
    assert len(there) >= 2
    assert promised(shelf) == len(there)
    answer = shelf.client.delete(f"/api/v1/documents/{shelf.doc}?keep_audiobook=false")
    assert answer.status_code == 200, answer.text
    assert answer.json()["kept"] == []
    assert answer.json()["deleted_files"] == len(there)
    assert not shelf.folder.exists()


@pytest.mark.parametrize("kind", KINDS)
def test_a_file_the_person_changed_after_a_stopped_job_stays(tmp_path: Path, kind: str) -> None:
    shelf = stopped(tmp_path, kind)
    chapter = next(p for p in sorted(shelf.folder.iterdir()) if p.suffix == ".mp3")
    changed = chapter.read_bytes() + b"mine"
    chapter.write_bytes(changed)
    others = len(list(shelf.folder.iterdir())) - 1
    assert promised(shelf) == others
    answer = shelf.client.delete(f"/api/v1/documents/{shelf.doc}?keep_audiobook=false")
    assert answer.status_code == 200, answer.text
    kept = [(Path(k["path"]).name, k["reason"]) for k in answer.json()["kept"]]
    assert kept == [(chapter.name, "changed")]
    assert answer.json()["deleted_files"] == others
    assert [p.name for p in shelf.folder.iterdir()] == [chapter.name]
    assert chapter.read_bytes() == changed
