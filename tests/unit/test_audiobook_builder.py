"""The audiobook builder of the test support (#1533) writes what a job writes: each state a
job leaves is compared, file by file, with the same state left by a real small job started
through the API, with the fake voice and real ffmpeg (the gated growing fixture for a book
that grows). A built audiobook can therefore stand for a made one in any test."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from audiobook_builder import (
    TITLES,
    Bench,
    book_text,
    finished,
    growing,
    made_from,
    real_job,
    stop_job,
)
from web_helpers import offline as offline

from sci2audio.app.playable import read_record

pytestmark = pytest.mark.usefixtures("offline")

# a page writes the record of when it was opened, never the job (#389); the job's lock holds
# nothing of the audiobook, and Windows lets no one read it while a job holds it
NOT_COMPARED = {"opened.json", "job.lock"}


def files(bench: Bench, key: str, *, cache: bool = True) -> dict[str, bytes]:
    """Every file of the document's working folder and of its audiobook's folder, with its
    bytes; without the kept speech (`chunks/`) unless `cache`. The two benches' folders
    differ only in their root, so a path in a record compares too once the root is taken
    out; the speed the job measured is never the same twice, so it is left out."""
    built = bench.built(key)
    found = {}
    for top, place in ((built.work, "work"), (built.folder, "audiobook")):
        for path in sorted(top.rglob("*")):
            if not path.is_file() or path.name in NOT_COMPARED:
                continue
            if not cache and path.relative_to(top).parts[0] == "chunks":
                continue
            data = path.read_bytes().replace(str(bench.root).encode(), b"<root>")
            # a record's JSON writes a Windows path's backslashes twice
            data = data.replace(json.dumps(str(bench.root))[1:-1].encode(), b"<root>")
            if path.name == "audio.json":
                record = json.loads(data)
                record.pop("characters_per_second")
                data = json.dumps(record).encode()
            found[f"{place}/{path.relative_to(top).as_posix()}"] = data
    return found


def benches(tmp_path: Path) -> tuple[Bench, Bench, str]:
    """Two servers with the same document opened and analysed: one for the real job, one
    for the builder."""
    job, built = Bench(tmp_path / "job"), Bench(tmp_path / "built")
    key = job.open()
    assert built.open() == key
    return job, built, key


def test_a_finished_audiobook_is_built_as_a_job_makes_it(tmp_path: Path) -> None:
    job, built, key = benches(tmp_path)
    real_job(job, key)
    finished(built, key)
    made = files(job, key)
    assert {"work/audio.json", "work/chapters.json", "work/audiobook.json"} <= set(made)
    assert {"work/project.json", "audiobook/paper.readalong.json"} <= set(made)
    assert files(built, key) == made


def test_a_growing_audiobook_is_built_as_a_job_leaves_it_running_and_stopped(
    tmp_path: Path,
) -> None:
    """The builder's book with 1 of 3 chapters playable is the one a job holds while it
    speaks the second chapter, and leaves when it is stopped there."""
    job, built, key = benches(tmp_path)
    running = real_job(job, key, hold_in=TITLES[1])
    growing(built, key, 1)
    # the speech kept for a rerun (`chunks/`) holds what was spoken until the job saw the
    # Stop, which depends on when it was pressed, not on the state the book is in
    left = files(built, key, cache=False)
    assert "work/audio.json" not in left  # only a finished job writes it
    record = read_record(built.built(key).work)
    assert record is not None
    assert not record.complete
    assert [c.title for c in record.chapters] == [TITLES[0]]
    assert record.planned == (0, 1, 2)
    try:
        assert files(job, key, cache=False) == left
    finally:
        stop_job(job, running)
    assert files(job, key, cache=False) == left


def test_a_record_of_another_file_is_that_files_job(tmp_path: Path) -> None:
    """No job writes another file's records into a document's working folder; the builder
    runs that file's job with this document's folder, so they are what its job writes."""
    bench = Bench(tmp_path)
    key = bench.open()
    book = made_from(bench, key, book_text(extra="One more sentence."))
    data = json.loads((book.work / "audio.json").read_text(encoding="utf-8"))
    assert data["source"]["sha256"][:16] != key
    assert json.loads((book.work / "audiobook.json").read_text(encoding="utf-8"))["document"] == key
