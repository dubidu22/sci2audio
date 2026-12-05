"""The read-along file (OU-02, Q9): when each chunk is spoken and which original words it
reads. Owned by output; written down in docs/readalong-format.md.

Format "sci2audio-readalong", version 1. Times are seconds (3 decimals) on the M4B's
timeline; inside a chapter's MP3 a time is `start - chapter.start`. Each chunk points at the
original text it reads with its span: block index and character offsets into the block's
text, so the player (#78) highlights the document's own words. A newer version that changes
the meaning of a field gets a new version number; readers refuse versions they don't know.
A field a reader may ignore keeps version 1: `joins` (#480) marks a chunk that goes on with
the sentence of the chunk before it, and is left out when false; `pages` (#135) lists where
each printed page starts that the file marks in its text, and is left out when it marks none.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sci2audio.core import PageStart, Span
from sci2audio.output.model import Spoken
from sci2audio.output.timeline import Timeline

FORMAT = "sci2audio-readalong"
VERSION = 1


class ReadAlongError(ValueError):
    """A read-along file this version cannot read."""


@dataclass(frozen=True)
class ChapterTimes:
    title: str
    mp3: str | None  # file name in the output folder, None when no MP3s were written
    start: float
    end: float
    first_chunk: int


@dataclass(frozen=True)
class ChunkTimes:
    chapter: int
    start: float
    end: float
    span: Span
    joins: bool = False  # goes on with the sentence of the chunk before it (#480)


@dataclass(frozen=True)
class ReadAlong:
    sample_rate: int
    duration: float
    m4b: str | None
    chapters: tuple[ChapterTimes, ...]
    chunks: tuple[ChunkTimes, ...]
    # where each printed page starts, in reading order (#135); empty for a file that marks none
    pages: tuple[PageStart, ...] = ()


def build(
    timeline: Timeline,
    spoken: Sequence[Spoken],
    m4b: str | None,
    mp3s: Sequence[str] | None,
    pages: Sequence[PageStart] = (),
) -> ReadAlong:
    """The read-along data for a timeline; `mp3s` holds one file name per chapter and
    `pages` the places where the document's printed pages start (the whole document's,
    also while the book is written chapter by chapter)."""
    rate = timeline.rate
    chapters = tuple(
        ChapterTimes(
            c.title,
            mp3s[c.index] if mp3s is not None else None,
            _seconds(c.start, rate),
            _seconds(c.end, rate),
            c.first,
        )
        for c in timeline.chapters
    )
    chunks = tuple(
        ChunkTimes(
            p.chapter, _seconds(p.start, rate), _seconds(p.end, rate), s.chunk.span, s.continues
        )
        for p, s in zip(timeline.chunks, spoken, strict=True)
    )
    return ReadAlong(rate, _seconds(timeline.total, rate), m4b, chapters, chunks, tuple(pages))


def keep_chapters(data: ReadAlong, places: Sequence[int]) -> ReadAlong:
    """The read-along data of the chapters at `places` alone (increasing places in `data`):
    what plays of a book some of whose chapter files are gone (#1296). Each kept chapter
    moves earlier by the length of the left-out chapters before it, so they follow each
    other with no gap and a time inside a chapter's MP3 stays the same; chunks keep their
    spans and are numbered by the kept chapters. No M4B holds just these, so `m4b` is None;
    the pages are the whole document's, as they always are."""
    chapters: list[ChapterTimes] = []
    chunks: list[ChunkTimes] = []
    at = 0.0
    for n, place in enumerate(places):
        chapter = data.chapters[place]
        shift = chapter.start - at
        end = round(at + chapter.end - chapter.start, 3)
        chapters.append(ChapterTimes(chapter.title, chapter.mp3, at, end, len(chunks)))
        after = place + 1
        last = data.chapters[after].first_chunk if after < len(data.chapters) else None
        chunks.extend(
            ChunkTimes(n, round(c.start - shift, 3), round(c.end - shift, 3), c.span, c.joins)
            for c in data.chunks[chapter.first_chunk : last]
            if c.chapter == place
        )
        at = end
    return ReadAlong(data.sample_rate, at, None, tuple(chapters), tuple(chunks), data.pages)


def to_json(data: ReadAlong) -> str:
    """The file's text, keys in a fixed order."""
    out: dict[str, Any] = {
        "format": FORMAT,
        "version": VERSION,
        "sample_rate": data.sample_rate,
        "duration": data.duration,
        "m4b": data.m4b,
        "chapters": [
            {
                "title": c.title,
                "mp3": c.mp3,
                "start": c.start,
                "end": c.end,
                "first_chunk": c.first_chunk,
            }
            for c in data.chapters
        ],
        "chunks": [_chunk_json(c) for c in data.chunks],
    }
    if data.pages:  # left out when empty: a file without page markers is as before (#135)
        out["pages"] = [
            {"label": p.label, "block": p.block, "start_char": p.offset} for p in data.pages
        ]
    # compact: a long book has tens of thousands of chunks
    return json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n"


def _chunk_json(chunk: ChunkTimes) -> dict[str, Any]:
    out: dict[str, Any] = {
        "chapter": chunk.chapter,
        "start": chunk.start,
        "end": chunk.end,
        "block": chunk.span.block,
        "start_char": chunk.span.start,
        "end_char": chunk.span.end,
    }
    if chunk.joins:  # left out when false: files without it read as before (#480)
        out["joins"] = True
    return out


def _joins(chunk: dict[str, Any]) -> bool:
    value = chunk.get("joins", False)
    if not isinstance(value, bool):
        raise ValueError(f"'joins' must be true or false, got {value!r}")
    return value


def _pages(data: dict[str, Any]) -> tuple[PageStart, ...]:
    pages = data.get("pages", [])
    if not isinstance(pages, list):
        raise ValueError(f"'pages' must be a list, got {pages!r}")
    found = []
    for page in pages:
        label, block, start = page["label"], page["block"], page["start_char"]
        if not isinstance(label, str) or type(block) is not int or type(start) is not int:
            raise ValueError(f"bad page {page!r}")
        found.append(PageStart(label, block, start))
    return tuple(found)


def from_json(text: str) -> ReadAlong:
    """Read a read-along file's text; raise ReadAlongError if it is not version 1."""
    try:
        data = json.loads(text)
        if data.get("format") != FORMAT:
            raise ReadAlongError(f"not a sci2audio read-along file (format {data.get('format')!r})")
        if data.get("version") != VERSION:
            raise ReadAlongError(
                f"read-along version {data.get('version')!r} is not supported; this sci2audio "
                f"reads version {VERSION}"
            )
        return ReadAlong(
            int(data["sample_rate"]),
            float(data["duration"]),
            data["m4b"],
            tuple(
                ChapterTimes(
                    str(c["title"]),
                    c["mp3"],
                    float(c["start"]),
                    float(c["end"]),
                    int(c["first_chunk"]),
                )
                for c in data["chapters"]
            ),
            tuple(
                ChunkTimes(
                    int(c["chapter"]),
                    float(c["start"]),
                    float(c["end"]),
                    Span(int(c["block"]), int(c["start_char"]), int(c["end_char"])),
                    _joins(c),
                )
                for c in data["chunks"]
            ),
            _pages(data),
        )
    except ReadAlongError:
        raise
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError) as error:
        raise ReadAlongError(f"broken read-along file: {error}") from None


def read_readalong(path: Path) -> ReadAlong:
    """Read a read-along file from disk (for the player, #78)."""
    return from_json(path.read_text(encoding="utf-8"))


def _seconds(samples: int, rate: int) -> float:
    return round(samples / rate, 3)
