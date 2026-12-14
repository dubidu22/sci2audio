"""The chapters an audiobook was made with, found again in the document as this version reads
it (#2396).

A Regenerate (#2349) makes the chapters the book was made with, and the records name them by
their index in the document. A later version can find the chapters of the same file
differently: a heading it finds or drops moves the index of every chapter after it. The
chapters are then found by their titles, with every title the older version found beside
them, and where that leaves any doubt nothing is made (`ChaptersDifferError`): the book is
replaced in place, so a wrong guess would cost the person a chapter or read them one they
left out.

What the older version found is in the book's own records. `audio.json` of a finished book
lists every chapter of the document; an unfinished one has the document its run laid out.
Without either, the chapter record still has the titles of the chapters made.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Container, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sci2audio.app.audiobook import AUDIO_RECORD, DOCUMENT_RECORD, PlayerError, document_of
from sci2audio.app.chapters import find_chapters, selected
from sci2audio.app.job import ChaptersDifferError
from sci2audio.app.playable import ChapterRecord
from sci2audio.app.settings import EveryChapter
from sci2audio.core import Document


@dataclass(frozen=True)
class MadeChapters:
    """Every chapter the version that made a book found in its document: the titles in
    printed order, and the indices of those the book reads (none said of an unfinished
    book, whose chapter record says it)."""

    titles: tuple[str, ...]
    read: tuple[int, ...] = ()


def made_chapters(work: Path, record: ChapterRecord | None) -> MadeChapters | None:
    """What the book in `work`, whose chapter record is `record`, says of its document's
    chapters. None when nothing there lists them, or what does names a chapter the record
    has made by another title: it is then not this book's list."""
    made = () if record is None else record.chapters
    for listed in (_of_audio_record, _of_document):
        found = listed(work)
        if found is not None and all(
            c.index < len(found.titles) and found.titles[c.index] == c.title for c in made
        ):
            return found
    return None


def _of_audio_record(work: Path) -> MadeChapters | None:
    """The chapters `audio.json` lists, in the order it was read, which need not be the
    printed one (#119)."""
    try:
        data = json.loads((work / AUDIO_RECORD).read_text(encoding="utf-8"))
        rows = {_index(row["index"]): row for row in data["chapters"]}
        titles = [rows[index]["title"] for index in range(len(rows))]
        flags = [rows[index]["selected"] for index in range(len(rows))]
    except (OSError, ValueError, LookupError, TypeError, AttributeError, RecursionError):
        return None
    if not titles or not all(isinstance(title, str) for title in titles):
        return None
    if not all(isinstance(flag, bool) for flag in flags):
        return None
    return MadeChapters(tuple(titles), tuple(i for i, flag in enumerate(flags) if flag))


def _index(value: Any) -> int:
    if type(value) is not int:
        raise ValueError(f"bad number {value!r}")
    return value


def _of_document(work: Path) -> MadeChapters | None:
    try:
        document, _ = document_of((work / DOCUMENT_RECORD).read_bytes())
    except (OSError, PlayerError):
        return None
    return MadeChapters(tuple(chapter.title for chapter in find_chapters(document)))


def chapters_now(
    planned: Sequence[int], old: Sequence[str], new: Sequence[str]
) -> tuple[int, ...] | None:
    """Where the chapters `planned` of a document whose chapters were titled `old` are among
    the chapters it has now, titled `new`; None unless every one of them is certain.

    A chapter is found by its title. One printed more than once is found only when every
    chapter of that title is: as many of them, each after the same chapters as before. The
    planned ones are still in the order they were printed in. And each one ends where it did,
    as far as the titles tell: with as many chapters between it and the next one found again.
    One more there is a heading found inside it, whose text the book read and would lose; one
    fewer is a heading gone, whose text the person left out and would hear."""
    places = _found_again(old, new)
    if not all(index in places for index in planned):
        return None
    printed = [places[index] for index in sorted(planned)]
    if printed != sorted(printed):
        return None
    still_there = set(places.values())
    for index in planned:
        before = _unmatched_after(index, len(old), places)
        if _unmatched_after(places[index], len(new), still_there) != before:
            return None
    return tuple(places[index] for index in planned)


def _unmatched_after(index: int, count: int, matched: Container[int]) -> int:
    """How many of `count` chapters stand between `index` and the next one in `matched`."""
    after = index + 1
    while after < count and after not in matched:
        after += 1
    return after - index - 1


def _found_again(old: Sequence[str], new: Sequence[str]) -> dict[int, int]:
    """The index now of every chapter of `old` whose title makes it certain."""
    then, now = _by_title(old), _by_title(new)
    once = {title for title, at in then.items() if len(at) == len(now.get(title, ())) == 1}

    def after(titles: Sequence[str], index: int) -> set[str]:
        return once.intersection(titles[:index])

    places: dict[int, int] = {}
    for title, were in then.items():
        are = now.get(title, [])
        pairs = list(zip(were, are, strict=False))
        if len(were) == len(are) and (
            title in once or all(after(old, was) == after(new, at) for was, at in pairs)
        ):
            places.update(pairs)
    return places


def _by_title(titles: Sequence[str]) -> dict[str, list[int]]:
    found: defaultdict[str, list[int]] = defaultdict(list)
    for index, title in enumerate(titles):
        found[title].append(index)
    return found


def chapters_to_make(
    work: Path,
    record: ChapterRecord | None,
    chosen: Sequence[int] | EveryChapter | None,
    document: Document,
) -> tuple[int, ...] | EveryChapter | None:
    """The chapters of `document`, as this version laid it out, that the book in `work` is
    made again with, in the order they are read. `chosen` are the ones it was made with, by
    the index they had; None: those a job chooses by itself, and for a book from before its
    chapter record kept them (1.5.0) those `audio.json` says were read.

    ChaptersDifferError, before anything is written, when one of them is not found for
    certain (`chapters_now`). With no list of what the older version found, they are judged
    by their index alone: still in the document, and a made one under the title it had."""
    if isinstance(chosen, EveryChapter):
        return chosen
    found = find_chapters(document)
    titles = [chapter.title for chapter in found]
    made = made_chapters(work, record)
    if made is None:
        if chosen is None:
            return None
        known = {} if record is None else {c.index: c.title for c in record.chapters}
        if all(i < len(titles) and known.get(i, titles[i]) == titles[i] for i in chosen):
            return tuple(chosen)
        raise ChaptersDifferError
    # an index the document did not have was left out then too (#810)
    planned = made.read if chosen is None else [i for i in chosen if i < len(made.titles)]
    now = chapters_now(planned, made.titles, titles)
    if now is None:
        raise ChaptersDifferError
    return None if chosen is None and now == selected(found, None)[0] else now
