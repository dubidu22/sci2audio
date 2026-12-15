"""The files an audiobook made again leaves behind (#2407): once the new book is whole, the
job deletes the files the old chapter record names and the new one does not, and only those
still exactly as that record wrote them. With the fake voice and the real ffmpeg on a few
seconds of audio (D-118)."""

from __future__ import annotations

import json
import os
import stat
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from audio_fakes import FakeVoice
from test_app_audio_chapters import book, outputs, run

from sci2audio.app import JobSettings, Phase, audio
from sci2audio.app.job import JobCancelledError, JobError
from sci2audio.app.playable import (
    RECORD,
    ChapterRecord,
    RecordedFile,
    ReplacedFile,
    file_sha256,
    read_record,
    write_record,
)
from sci2audio.app.replaced import delete_replaced, read_anew, replaced_by
from sci2audio.output import OutputSettings

ALL = ("Alpha", "Beta", "Gamma")
OLD = [f"book - 0{n} {t}.mp3" for n, t in enumerate(ALL[1:], start=1)]  # without Alpha
NEW = [f"book - 0{n} {t}.mp3" for n, t in enumerate(ALL, start=1)]
READALONG = "book.readalong.json"


@contextmanager
def finding(**titles: str) -> Iterator[None]:
    """A version that finds the headings named here under another title, "" not at all."""
    read = audio.read_document

    def reading(*args: Any, **kwargs: Any) -> Any:
        document = read(*args, **kwargs)
        named = [(titles.get(s.title, s.title), s) for s in document.sections]
        return replace(document, sections=tuple(replace(s, title=t) for t, s in named if t))

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(audio, "read_document", reading)
        yield


def made_before(folder: Path, voice: FakeVoice | None = None, **kwargs: Any) -> None:
    """A book of a version that found no "Alpha": "Beta" and "Gamma" are the second and
    third chapter now, and were the first and second then."""
    source = book(folder / "in")
    with finding(Beta="", Alpha="Beta"):
        run(folder, voice or FakeVoice(), source=source, **kwargs)
    assert [n for n in outputs(folder) if n.endswith(".mp3")] == OLD


def record_of(folder: Path) -> ChapterRecord:
    record = read_record(folder / "work")
    assert record is not None
    return record


def named(folder: Path) -> set[str]:
    return {f.name for f in record_of(folder).files}


# ---- through the job -----------------------------------------------------------------------


@pytest.mark.parametrize("other_voice", [False, True], ids=["same voice", "another voice"])
def test_files_of_chapters_with_another_number_go_once_the_book_is_whole(
    tmp_path: Path, other_voice: bool
) -> None:
    made_before(tmp_path)
    seen: list[tuple[Phase, set[str]]] = []
    job = run(
        tmp_path,
        FakeVoice(version="fake-2" if other_voice else "fake-1"),
        source=tmp_path / "in" / "book.md",
        overwrite=True,
        progress=lambda event: seen.append((event.phase, set(outputs(tmp_path)))),
    )
    assert outputs(tmp_path) == sorted([*NEW, READALONG])
    assert job.stayed == ()
    # every old file was still there until the last new one was written
    assert Phase.ENCODING in {phase for phase, _ in seen}
    assert all(set(OLD) <= names for phase, names in seen if phase is not Phase.DONE)
    record = record_of(tmp_path)
    assert (record.complete, record.replaced) == (True, ())
    assert named(tmp_path) == {*NEW, READALONG}
    assert record.owned(tmp_path / "out") == {*NEW, READALONG}


def test_a_chapter_with_another_title_leaves_no_old_file(tmp_path: Path) -> None:
    with finding(Beta="Bet a"):
        run(tmp_path, FakeVoice())
    assert "book - 02 Bet a.mp3" in outputs(tmp_path)
    run(tmp_path, FakeVoice(), overwrite=True)
    assert outputs(tmp_path) == sorted([*NEW, READALONG])


def test_every_kind_of_file_the_old_book_had_goes(tmp_path: Path) -> None:
    """Its whole-book file and its subtitles too, which the new settings make no more."""
    made_before(
        tmp_path,
        settings=JobSettings(subtitles=True),
        output_settings=OutputSettings(m4b=True),
    )
    assert "book.m4b" in outputs(tmp_path)
    assert len(outputs(tmp_path)) > 6
    run(tmp_path, FakeVoice(), overwrite=True, source=tmp_path / "in" / "book.md")
    assert outputs(tmp_path) == sorted([*NEW, READALONG])


def test_what_the_person_changed_put_there_or_renamed_stays(tmp_path: Path) -> None:
    made_before(tmp_path)
    out = tmp_path / "out"
    changed, kept = OLD
    size = (out / changed).stat().st_size
    (out / changed).write_bytes(b"x" * size)  # as long as before, with other sound
    (out / "book - 09 Beta.mp3").write_bytes(b"not named by any record")
    (out / "for my phone.mp3").write_bytes((out / kept).read_bytes())
    mine = {n: (out / n).read_bytes() for n in (changed, "book - 09 Beta.mp3", "for my phone.mp3")}
    job = run(tmp_path, FakeVoice(), overwrite=True, source=tmp_path / "in" / "book.md")
    assert {n: (out / n).read_bytes() for n in mine} == mine
    assert kept not in outputs(tmp_path)
    assert job.stayed == ()


def test_chapters_not_made_again_keep_their_files(tmp_path: Path) -> None:
    """Only "Beta" is made again, so the sound of "Gamma" is nowhere else: its file stays,
    and goes when a later run makes the whole book."""
    made_before(tmp_path)
    source = tmp_path / "in" / "book.md"
    run(
        tmp_path,
        FakeVoice(version="fake-2"),
        overwrite=True,
        source=source,
        settings=JobSettings(chapters=(1,)),
    )
    assert outputs(tmp_path) == sorted([NEW[1], OLD[1], READALONG])
    run(tmp_path, FakeVoice(version="fake-3"), overwrite=True, source=source)
    assert outputs(tmp_path) == sorted([*NEW, READALONG])


@pytest.mark.parametrize("how", ["cancelled", "failed"])
def test_a_run_that_stops_deletes_nothing_and_the_one_that_finishes_it_does(
    tmp_path: Path, how: str
) -> None:
    """Also when other versions stopped and finished it, and with the voice changed, so the
    chapter record of the stopped run is the only one that still knows the old files."""
    made_before(tmp_path)
    before = {n: (tmp_path / "out" / n).read_bytes() for n in OLD}
    source = tmp_path / "in" / "book.md"
    cancel = threading.Event()

    def at_gamma(text: str) -> None:
        if "ends with Gamma" in text:
            if how == "cancelled":
                cancel.set()
            else:
                raise JobError("the disk is full")

    with pytest.raises((JobCancelledError, JobError)):
        run(
            tmp_path,
            FakeVoice(version="fake-2", on_speak=at_gamma),
            overwrite=True,
            source=source,
            cancel=cancel,
        )
    assert {n: (tmp_path / "out" / n).read_bytes() for n in OLD} == before
    assert not record_of(tmp_path).complete
    run(tmp_path, FakeVoice(version="fake-2"), overwrite=True, source=source)
    assert outputs(tmp_path) == sorted([*NEW, READALONG])


def test_a_job_killed_while_it_deletes_is_finished_by_the_next_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The new book is written and recorded then, so nothing is lost; the next run needs no
    `overwrite`, as after any kill."""
    made_before(tmp_path)
    source = tmp_path / "in" / "book.md"
    real = os.unlink

    def unlink(path: Any, *args: Any, **kwargs: Any) -> None:
        if Path(path).name == OLD[1]:
            raise KeyboardInterrupt
        real(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "unlink", unlink)
        with pytest.raises(KeyboardInterrupt):
            run(tmp_path, FakeVoice(version="fake-2"), overwrite=True, source=source)
    assert outputs(tmp_path) == sorted([*NEW, OLD[1], READALONG])
    assert (tmp_path / "work" / "audio.json").exists()
    again = run(tmp_path, FakeVoice(version="fake-2"), source=source)
    assert again.spoken == 0
    assert outputs(tmp_path) == sorted([*NEW, READALONG])


def test_old_files_under_names_the_stopped_run_was_to_write_are_not_forgotten(
    tmp_path: Path,
) -> None:
    """The stopped run would have written over every old file; the version that finishes it
    numbers the chapters otherwise, so the old names are free again."""
    made_before(tmp_path)
    source = tmp_path / "in" / "book.md"
    cancel = threading.Event()
    with finding(Beta="", Alpha="Beta"), pytest.raises(JobCancelledError):
        run(
            tmp_path,
            FakeVoice(
                version="fake-2",
                on_speak=lambda text: cancel.set() if "ends with Gamma" in text else None,
            ),
            overwrite=True,
            source=source,
            cancel=cancel,
        )
    assert [n for n in outputs(tmp_path) if n.endswith(".mp3")] == OLD
    run(tmp_path, FakeVoice(version="fake-3"), overwrite=True, source=source)
    assert outputs(tmp_path) == sorted([*NEW, READALONG])


def test_a_chapter_the_voice_could_not_speak_keeps_every_old_file(tmp_path: Path) -> None:
    """The new book is not whole then: the old one's files may be all there is."""
    made_before(tmp_path)
    source = tmp_path / "in" / "book.md"
    broken = FakeVoice(version="fake-2", fail_on=lambda text: "Gamma" in text)
    job = run(tmp_path, broken, overwrite=True, source=source)
    assert set(OLD) <= set(outputs(tmp_path))
    assert job.stayed == ()  # nothing was tried, so nothing is told as stuck
    run(tmp_path, FakeVoice(version="fake-2"), overwrite=True, source=source)
    assert outputs(tmp_path) == sorted([*NEW, READALONG])


def test_another_documents_files_stay(tmp_path: Path) -> None:
    """Two documents made with the same working folder: the record names the other one's
    files, which nothing made again."""
    run(tmp_path, FakeVoice())
    other = tmp_path / "other" / "other.md"
    other.parent.mkdir()
    other.write_text("# Alpha\n\nAnother text.\n\n# Beta\n\nMore.", encoding="utf-8")
    run(tmp_path, FakeVoice(), source=other, overwrite=True)
    assert {*NEW, READALONG} < set(outputs(tmp_path))
    # also one of the same name
    namesake = tmp_path / "third" / "other.md"
    namesake.parent.mkdir()
    namesake.write_text("# Gamma\n\nA third text.", encoding="utf-8")
    before = set(outputs(tmp_path))
    run(tmp_path, FakeVoice(), source=namesake, overwrite=True)
    assert before <= set(outputs(tmp_path))


def test_records_a_kill_left_of_two_documents_delete_nothing(tmp_path: Path) -> None:
    """The other document's job was killed once it had written its laid-out document, with
    the chapter record still this one's (`_Chapters._writer`)."""
    run(tmp_path, FakeVoice())
    other = tmp_path / "other" / "other.md"
    other.parent.mkdir()
    other.write_text("# Alpha\n\nAnother text.", encoding="utf-8")
    run(tmp_path / "elsewhere", FakeVoice(), source=other)
    document = (tmp_path / "elsewhere" / "work" / "document.json").read_bytes()
    (tmp_path / "work" / "audio.json").unlink()
    (tmp_path / "work" / "document.json").write_bytes(document)
    run(tmp_path, FakeVoice(), source=other, overwrite=True)
    assert {*NEW, READALONG} < set(outputs(tmp_path))


def test_the_same_document_under_another_title_leaves_no_old_file(tmp_path: Path) -> None:
    run(tmp_path, FakeVoice())
    same = tmp_path / "in" / "book.md"
    renamed = same.rename(same.with_name("paper.md"))
    run(tmp_path, FakeVoice(), source=renamed, overwrite=True)
    assert [n for n in outputs(tmp_path) if n.startswith("book")] == []


def test_a_book_made_into_another_folder_leaves_the_old_one_whole(tmp_path: Path) -> None:
    made_before(tmp_path)
    old = outputs(tmp_path)
    (tmp_path / "out").rename(tmp_path / "before")
    run(tmp_path, FakeVoice(), overwrite=True, source=tmp_path / "in" / "book.md")
    assert sorted(p.name for p in (tmp_path / "before").iterdir()) == old
    assert outputs(tmp_path) == sorted([*NEW, READALONG])


def test_adding_a_chapter_deletes_nothing(tmp_path: Path) -> None:
    run(tmp_path, FakeVoice(), settings=JobSettings(chapters=(0, 1)))
    run(tmp_path, FakeVoice(), settings=JobSettings(chapters=(2,)))
    assert outputs(tmp_path) == sorted([*NEW, READALONG])
    assert record_of(tmp_path).replaced == ()


def test_a_file_that_cannot_be_deleted_is_told_and_goes_with_the_next_book(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made_before(tmp_path)
    source = tmp_path / "in" / "book.md"
    real = os.unlink

    def unlink(path: Any, *args: Any, **kwargs: Any) -> None:
        if Path(path).name == OLD[0]:
            raise PermissionError(13, "The process cannot access the file", str(path))
        real(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "unlink", unlink)
        job = run(tmp_path, FakeVoice(), overwrite=True, source=source)
    assert [f.name for f in job.stayed] == [OLD[0]]
    assert outputs(tmp_path) == sorted([*NEW, OLD[0], READALONG])
    record = record_of(tmp_path)
    assert record.complete
    assert [r.file.name for r in record.replaced] == [OLD[0]]
    run(tmp_path, FakeVoice(version="fake-2"), overwrite=True, source=source)
    assert outputs(tmp_path) == sorted([*NEW, READALONG])


@pytest.mark.skipif(os.name != "nt", reason="only Windows refuses to delete an open file")
def test_a_file_open_in_another_program_on_windows_stays_and_is_told(tmp_path: Path) -> None:
    made_before(tmp_path)
    with (tmp_path / "out" / OLD[0]).open("rb"):
        job = run(tmp_path, FakeVoice(), overwrite=True, source=tmp_path / "in" / "book.md")
    assert [f.name for f in job.stayed] == [OLD[0]]
    assert outputs(tmp_path) == sorted([*NEW, OLD[0], READALONG])


# ---- the files themselves --------------------------------------------------------------------


def written(folder: Path, name: str, data: bytes = b"sound") -> RecordedFile:
    (folder / name).write_bytes(data)
    return RecordedFile(name, len(data), file_sha256(folder / name))


def whole(*new: RecordedFile) -> ChapterRecord:
    return ChapterRecord(False, "x", (0,), book=new)


def test_a_read_only_file_stays_on_every_system(tmp_path: Path) -> None:
    """Windows refuses to delete it; elsewhere the person's mark counts just the same."""
    old = written(tmp_path, "old.mp3")
    (tmp_path / "old.mp3").chmod(stat.S_IREAD)
    try:
        assert delete_replaced([old], whole(), tmp_path) == (old,)
        assert (tmp_path / "old.mp3").exists()
    finally:
        (tmp_path / "old.mp3").chmod(stat.S_IREAD | stat.S_IWRITE)


def test_a_file_that_cannot_be_read_to_be_checked_stays_and_is_told(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = written(tmp_path, "old.mp3")

    def refused(path: Path) -> str:
        raise PermissionError(13, "Permission denied", str(path))

    monkeypatch.setattr("sci2audio.app.replaced.file_sha256", refused)
    assert delete_replaced([old], whole(), tmp_path) == (old,)
    assert (tmp_path / "old.mp3").exists()


def test_a_link_under_the_old_name_stays_with_its_target(tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    old = written(elsewhere, "old.mp3")
    try:
        (tmp_path / "old.mp3").symlink_to(elsewhere / "old.mp3")
    except OSError:
        pytest.skip("no symbolic links here")
    assert delete_replaced([old], whole(), tmp_path) == ()
    assert (tmp_path / "old.mp3").is_symlink()
    assert (elsewhere / "old.mp3").exists()


def test_the_new_book_s_own_file_stays_under_every_spelling_of_its_name(tmp_path: Path) -> None:
    """On a disk that takes "results" and "Results" for one name, the old name is the new
    file's too. (Linux tells them apart: there the old file is another one, and goes.)"""
    new = written(tmp_path, "book - 01 Results.mp3")
    old = replace(new, name="book - 01 results.mp3")
    one_name = (tmp_path / old.name).exists()
    assert delete_replaced([old], whole(new), tmp_path) == ()
    assert (tmp_path / new.name).exists()
    assert one_name or not (tmp_path / old.name).exists()


def test_a_file_replaced_while_it_is_checked_stays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = written(tmp_path, "old.mp3")

    def replaced_meanwhile(path: Path) -> str:
        digest = file_sha256(path)
        (tmp_path / "mine.mp3").write_bytes(b"other")  # as long as the old one
        (tmp_path / "mine.mp3").replace(path)
        return digest

    monkeypatch.setattr("sci2audio.app.replaced.file_sha256", replaced_meanwhile)
    assert delete_replaced([old], whole(), tmp_path) == ()
    assert (tmp_path / "old.mp3").read_bytes() == b"other"


# ---- what is read anew, over plain values ------------------------------------------------------


def holding(*held: tuple[int, str]) -> ReplacedFile:
    return ReplacedFile(RecordedFile(f"{held}.mp3", 1, "0" * 64), tuple(held))


UNKNOWN = ReplacedFile(RecordedFile("unknown.mp3", 1, "1" * 64), None)
A, B, C = (0, "Alpha"), (1, "Beta"), (2, "Gamma")


@pytest.mark.parametrize(
    ("old", "titles", "made", "gone"),
    [
        # every chapter of the document: whatever the old files held
        ([holding(A), holding((7, "Gone")), UNKNOWN], ALL, {0, 1, 2}, [0, 1, 2]),
        # by title, wherever it is now
        ([holding((0, "Beta")), holding((1, "Gamma"))], ALL, {1}, [0]),
        # a file of several chapters only with all of them
        ([holding(A, B), holding(A, B, C)], ALL, {0, 1}, [0]),
        # a title no chapter has now: the one in its place, unless the chapters moved
        ([holding(A), holding((1, "Bet a"))], ALL, {1}, [1]),
        ([holding((0, "Beta")), holding((1, "Gam ma"))], ALL, {1}, [0]),
        ([holding((2, "Gam ma"))], ALL, {1}, []),
        # a title of several chapters: all of them or none
        ([holding((0, "Notes"))], ("Notes", "Beta", "Notes"), {0}, []),
        ([holding((0, "Notes"))], ("Notes", "Beta", "Notes"), {0, 2}, [0]),
        # no record says what it holds
        ([UNKNOWN], ALL, {0, 1}, []),
    ],
)
def test_a_file_goes_only_when_all_it_holds_is_read_anew(
    old: list[ReplacedFile], titles: tuple[str, ...], made: set[int], gone: list[int]
) -> None:
    found = read_anew(old, dict(enumerate(titles)), made)
    assert found == [old[i] for i in gone]


def test_what_an_earlier_record_named_is_kept_with_what_it_held(tmp_path: Path) -> None:
    run(tmp_path, FakeVoice(), output_settings=OutputSettings(m4b=True))
    record = record_of(tmp_path)
    found = {r.file.name: r.holds for r in replaced_by(record, tmp_path / "out")}
    everything = (A, B, C)
    assert found == {
        **{name: (held,) for name, held in zip(NEW, everything, strict=True)},
        READALONG: everything,
        "book.m4b": everything,
    }
    (tmp_path / "out" / NEW[0]).unlink()  # gone: a later file of that name is another's
    assert NEW[0] not in {r.file.name for r in replaced_by(record, tmp_path / "out")}
    noted = replace(record, replaced=(holding(A), UNKNOWN))
    write_record(tmp_path / "work", noted)
    assert read_record(tmp_path / "work") == noted
    assert b'"replaced"' in (tmp_path / "work" / RECORD).read_bytes()


def test_a_record_with_a_broken_list_of_replaced_files_reads_as_none(tmp_path: Path) -> None:
    run(tmp_path, FakeVoice())
    path = tmp_path / "work" / RECORD
    text = path.read_text(encoding="utf-8")
    entry = '{"name": "../x", "bytes": 1, "sha256": "' + "0" * 64 + '", "holds": null}'
    path.write_text(text.replace('"order"', f'"replaced": [{entry}], "order"'), encoding="utf-8")
    assert read_record(tmp_path / "work") is None


# ---- a book made before 1.5.0, which has no chapter record (#2451) -----------------------------


def made_before_150(folder: Path) -> list[RecordedFile]:
    """The book of `made_before` as a version before 1.5.0 left it: no chapter record, and
    the files the web noted in `project.json`, which the job is given as `earlier`."""
    made_before(folder)
    (folder / "work" / RECORD).unlink()
    out = folder / "out"
    sizes = {n: (out / n).stat().st_size for n in outputs(folder)}
    return [RecordedFile(n, size, file_sha256(out / n)) for n, size in sizes.items()]


def again(folder: Path, earlier: list[RecordedFile], **kwargs: Any) -> Any:
    voice = kwargs.pop("voice", None) or FakeVoice(version="fake-2")
    source = folder / "in" / "book.md"
    return run(folder, voice, source=source, overwrite=True, earlier=earlier, **kwargs)


@pytest.mark.parametrize("other_voice", [False, True], ids=["same voice", "another voice"])
def test_the_files_an_earlier_version_noted_go_once_every_chapter_is_made(
    tmp_path: Path, other_voice: bool
) -> None:
    earlier = made_before_150(tmp_path)
    (tmp_path / "out" / "my notes.txt").write_bytes(b"mine")
    seen: list[tuple[Phase, set[str]]] = []
    job = again(
        tmp_path,
        earlier,
        voice=FakeVoice(version="fake-2" if other_voice else "fake-1"),
        progress=lambda event: seen.append((event.phase, set(outputs(tmp_path)))),
    )
    assert outputs(tmp_path) == sorted([*NEW, READALONG, "my notes.txt"])
    assert (job.stayed, job.left) == ((), ())
    assert all(set(OLD) <= names for phase, names in seen if phase is not Phase.DONE)
    record = record_of(tmp_path)
    assert (record.complete, record.replaced) == (True, ())


def test_without_every_chapter_they_all_stay_and_are_told(tmp_path: Path) -> None:
    """Nothing says which chapter such a file holds. One the person changed is theirs, and
    not told; a later run of every chapter deletes the others."""
    earlier = made_before_150(tmp_path)
    out = tmp_path / "out"
    changed, kept = OLD
    (out / changed).write_bytes(b"x" * (out / changed).stat().st_size)
    job = again(tmp_path, earlier, settings=JobSettings(chapters=(1, 2)))
    assert set(OLD) < set(outputs(tmp_path))
    assert job.stayed == ()
    assert [f.name for f in job.left] == [kept]
    assert {r.file.name for r in record_of(tmp_path).replaced} == set(OLD)
    job = again(tmp_path, [], voice=FakeVoice(version="fake-3"))
    assert outputs(tmp_path) == sorted([*NEW, changed, READALONG])
    assert (job.stayed, job.left) == ((), ())


def test_a_stopped_run_deletes_nothing_and_the_one_that_finishes_it_does(tmp_path: Path) -> None:
    earlier = made_before_150(tmp_path)
    before = {n: (tmp_path / "out" / n).read_bytes() for n in OLD}
    cancel = threading.Event()
    stopping = FakeVoice(
        version="fake-2", on_speak=lambda text: cancel.set() if "ends with Gamma" in text else None
    )
    with pytest.raises(JobCancelledError):
        again(tmp_path, earlier, voice=stopping, cancel=cancel)
    assert {n: (tmp_path / "out" / n).read_bytes() for n in OLD} == before
    # the next run is given them again, and has the stopped run's record to go by
    again(tmp_path, earlier)
    assert outputs(tmp_path) == sorted([*NEW, READALONG])


@pytest.mark.parametrize(
    "work_holds",
    ["a chapter record it cannot read", "audio.json of another document"],
)
def test_noted_files_are_not_taken_where_the_working_folder_says_otherwise(
    tmp_path: Path, work_holds: str
) -> None:
    earlier = made_before_150(tmp_path)
    work = tmp_path / "work"
    if work_holds.startswith("a chapter record"):
        (work / RECORD).write_text("{", encoding="utf-8")
    else:
        data = json.loads((work / "audio.json").read_text(encoding="utf-8"))
        data["source"]["sha256"] = "f" * 64
        (work / "audio.json").write_text(json.dumps(data), encoding="utf-8")
    job = again(tmp_path, earlier)
    assert set(OLD) < set(outputs(tmp_path))
    assert (job.stayed, job.left) == ((), ())


def test_a_noted_name_that_is_no_bare_file_name_is_never_followed(tmp_path: Path) -> None:
    earlier = made_before_150(tmp_path)
    outside = written(tmp_path, "outside.mp3")
    job = again(tmp_path, [*earlier, replace(outside, name="../outside.mp3")])
    assert (tmp_path / "outside.mp3").exists()
    assert outputs(tmp_path) == sorted([*NEW, READALONG])
    assert job.left == ()
