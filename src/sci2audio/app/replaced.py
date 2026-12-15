"""The files of the audiobook a job makes again, deleted once the new one is whole (#2407).

A chapter's file is named by its number and title. Where a run gives a chapter another
number or title, the new file stands beside the old one, and whoever opens the folder has
the chapter twice. So the chapter record of the new book keeps the files the earlier records
of the same document named, with the chapters each holds (`ChapterRecord.replaced`), from
before the first new file is put in place, over every stop; and once every chapter of the
new book is written and recorded, the job deletes those it did not write again.

They lie in the person's own folder, so a file goes only when all of this is sure:

- an earlier record of this very document named it, and the new book's does not;
- every chapter it holds is read anew in the new book (`read_anew`): a run that makes only
  some of the chapters again leaves the files of the others, whose sound is nowhere else;
- it is, when it goes, exactly as that record wrote it: a regular file, no link, of the same
  size and SHA-256. Changed, replaced or never recorded, it is the person's and stays;
- it is no file of the new book under another spelling of its name (a disk that takes
  "results" and "Results" for one name).

A file that can't be checked or deleted (open in another program on Windows, read-only)
stays, the job tells the person which, and the record keeps it for the next run. A read-only
file stays on every system, though only Windows would refuse: somebody locked it.

A book made before 1.5.0 has no chapter record. The files the web noted of it
(`project.json`, since 1.4.0) are taken as its files instead, given to the job as `earlier`
(#2451). Nothing says which chapters they hold, so they go only where the new book makes
every chapter of the document; where it makes only some, they all stay, and the job tells
the person so (`left_beside`), as for any old file whose chapters no record names.
"""

from __future__ import annotations

import os
import stat
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from pathlib import Path

from sci2audio.app.files import delete_file
from sci2audio.app.playable import ChapterRecord, RecordedFile, ReplacedFile, file_sha256


def replaced_by(old: ChapterRecord, folder: Path) -> tuple[ReplacedFile, ...]:
    """What `old` names and is in `folder`, for the record of the book that replaces it,
    with what `old` itself still kept of earlier ones. The pending files are among them: a
    run may have been killed before it recorded the one it had put in place."""
    held = {c.fingerprint: (c.index, c.title) for c in old.chapters}
    every = tuple(held.values()) or None
    found = [ReplacedFile(f, (held[c.fingerprint],)) for c in old.chapters for f in c.files]
    found += [ReplacedFile(f, every) for f in old.book]
    for built in old.built:
        known = all(fingerprint in held for fingerprint in built.chapters)
        holds = tuple(held[f] for f in built.chapters) if known else None
        found.append(ReplacedFile(built.file, holds))
    found += old.replaced
    said = {entry.file for entry in found}
    found += [ReplacedFile(f) for f in old.pending if f not in said]
    return tuple(r for r in dict.fromkeys(found) if os.path.lexists(folder / r.file.name))


def read_anew(
    files: Sequence[ReplacedFile], titles: Mapping[int, str], made: Collection[int]
) -> list[ReplacedFile]:
    """Those of `files` whose every chapter is among the chapters `made` of a document whose
    chapters are titled `titles` now, by their index. A chapter is found by its title,
    wherever it is now; of several with that title all must be made. One whose title no
    chapter has now was given another: it is the one in its place, unless a chapter moved.
    Where every chapter of the document is made, so is whatever the files hold, also one no
    record says it of."""
    if set(titles) <= set(made):
        return list(files)
    now: defaultdict[str, set[int]] = defaultdict(set)
    for index, title in titles.items():
        now[title].add(index)
    held = {chapter for file in files for chapter in file.holds or ()}
    moved = any(title in now and index not in now[title] for index, title in held)

    def again(index: int, title: str) -> bool:
        if title in now:
            return now[title] <= set(made)
        return index in made and not moved

    return [f for f in files if f.holds is not None and all(again(*c) for c in f.holds)]


def delete_replaced(
    files: Iterable[RecordedFile], new: ChapterRecord, folder: Path
) -> tuple[RecordedFile, ...]:
    """Delete `files` from `folder`, each only as the module docstring says, and give those
    that should have gone and could not be checked or deleted. Never raises OSError."""
    own = _own(new, folder)
    names = {file.name for file in new.files}
    return tuple(f for f in files if f.name not in names and not _gone(f, folder, own))


def left_beside(
    files: Iterable[RecordedFile], new: ChapterRecord, folder: Path
) -> tuple[RecordedFile, ...]:
    """Those of `files` that are still in `folder` exactly as recorded, under a name the new
    book does not use: old files that stay beside it, for the person to be told (#2451).
    One that can't be checked is not told: it may be the person's."""
    own = _own(new, folder)
    names = {file.name for file in new.files}
    return tuple(f for f in files if f.name not in names and _unchanged(f, folder, own))


def _own(new: ChapterRecord, folder: Path) -> list[os.stat_result]:
    own = []
    for file in new.files:
        try:
            own.append((folder / file.name).lstat())
        except OSError:
            continue
    return own


def _unchanged(file: RecordedFile, folder: Path, own: Sequence[os.stat_result]) -> bool:
    path = folder / file.name
    try:
        seen = path.lstat()
        if not stat.S_ISREG(seen.st_mode) or seen.st_size != file.bytes:
            return False
        if any(os.path.samestat(seen, other) for other in own):
            return False
        return file_sha256(path) == file.sha256
    except OSError:
        return False


def _gone(file: RecordedFile, folder: Path, own: Sequence[os.stat_result]) -> bool:
    """Delete `file` if it is still as recorded; False if that could not be done or told."""
    path = folder / file.name
    try:
        seen = path.lstat()
        if not stat.S_ISREG(seen.st_mode) or seen.st_size != file.bytes:
            return True  # the person's now
        if any(os.path.samestat(seen, other) for other in own):
            return True
        if file_sha256(path) != file.sha256 or _version(path.lstat()) != _version(seen):
            return True
        if not seen.st_mode & stat.S_IWUSR:
            return False
        delete_file(path)
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return True


def _version(info: os.stat_result) -> tuple[int, int, int]:
    return (info.st_ino, info.st_size, info.st_mtime_ns)
