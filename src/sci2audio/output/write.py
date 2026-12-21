"""Writing the audiobook: one MP3 per chapter, one M4B with chapter marks, the read-along file,
and on request subtitles (#214).

The chunks' samples are streamed into ffmpeg (no temporary WAV), once per chapter for the
MP3s and once for the whole book for the M4B, with silence for the pauses; the timeline says
where everything lies, so chapter marks and read-along times are exact to the sample. At a
clause join (#480) the voice's own edge silence is left out of both chunks first, and the
timeline places the kept samples.

Every file is written under a temporary name (`.<name>.partial`) in the output folder and
renamed when complete; on any error the partial file is removed, so no half-written file is
left (#10). Existing files are only replaced with `overwrite=True`. The subtitles follow the
audio; the read-along file is written last: when it exists, every file of the run is complete.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import sys
import tempfile
from collections.abc import Callable, Iterator, Sequence
from itertools import pairwise
from pathlib import Path

from sci2audio import __version__
from sci2audio.core import PageStart
from sci2audio.output import names, readalong, subtitles
from sci2audio.output.ffmpeg import LOCAL_ONLY, Ffmpeg, find_ffmpeg
from sci2audio.output.model import (
    BookInfo,
    BookKind,
    BookMark,
    Chapter,
    OutputSettings,
    Pause,
    Spoken,
    Written,
)
from sci2audio.output.timeline import ChapterRange, Timeline, check_chapters, plan_timeline
from sci2audio.output.wav import (
    ChunkAudio,
    ChunkAudioError,
    frames_of,
    inspect,
    silence,
    trimmed,
)

AI_LABEL = f"AI-generated audio: text-to-speech made with sci2audio {__version__}."
GENRE = "Audiobook"
# ISO 639-2 codes for the audio stream's language tag; anything else is "und" (undetermined)
_ISO_639_2 = {
    "de": "deu",
    "en": "eng",
    "es": "spa",
    "fr": "fra",
    "it": "ita",
    "nl": "nld",
    "pl": "pol",
    "pt": "por",
}
_JPEG, _PNG = b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n"
_BLOCK = 1 << 20


def write_audiobook(
    job_folder: Path,
    out_folder: Path,
    chapters: Sequence[Chapter],
    spoken: Sequence[Spoken],
    book: BookInfo,
    settings: OutputSettings | None = None,
    *,
    ffmpeg: Ffmpeg | None = None,
    overwrite: bool = False,
    pages: Sequence[PageStart] = (),
) -> Written:
    """Write the audiobook of `spoken` into `out_folder` and return the files written.
    `pages` are the places where the document's printed pages start, for the read-along
    file (#135).

    Chunk files are relative to `job_folder` (core `AudioChunk.file`) and must be 16-bit mono
    PCM WAV at one sample rate. Raises ValueError for bad input (before anything is written),
    FileExistsError if a target exists and `overwrite` is false, ChunkAudioError if a chunk
    file vanishes or changes during the run, FfmpegError or OSError if writing fails.
    """
    settings = settings or OutputSettings()
    check_chapters(chapters, len(spoken))
    audio = _trim_joins(_inspect_all(job_folder, spoken), chapters, spoken)
    cover = _check_cover(book.cover)
    timeline = plan_timeline(chapters, spoken, [a.kept for a in audio], audio[0].rate, settings)

    run = ffmpeg or Ffmpeg(find_ffmpeg())  # before anything on disk changes

    out_folder = out_folder.absolute()  # ffmpeg gets absolute paths, never "name:" lookalikes
    out_folder.mkdir(parents=True, exist_ok=True)
    named = audiobook_targets(out_folder, book.title, [c.title for c in chapters], settings)
    m4b, mp3s, json_file = named.m4b, list(named.mp3s), named.readalong
    subtitle_files = list(named.subtitles)
    targets = [*mp3s, *([m4b] if m4b else []), *subtitle_files, json_file]
    if not overwrite and (existing := [t.name for t in targets if t.exists()]):
        raise FileExistsError(f"output files exist already, not replacing them: {existing}")
    for target in targets:  # left behind by a run that was killed outright
        _partial(target).unlink(missing_ok=True)
    # the read-along file vouches for the audio: an old one must not outlive a failed rerun
    json_file.unlink(missing_ok=True)

    for chapter, target in zip(timeline.chapters, mp3s, strict=False):
        with _atomic(target, overwrite) as partial:
            run.run(
                _mp3_args(
                    timeline,
                    chapter,
                    chapter.index + 1,
                    len(chapters),
                    book,
                    settings,
                    cover,
                    partial,
                ),
                _feed(timeline, audio, chapter.first, chapter.stop),
            )
    if m4b is not None:
        with _atomic(m4b, overwrite) as partial, tempfile.TemporaryDirectory() as temp:
            meta = Path(temp) / "chapters.txt"
            meta.write_text(_ffmetadata(timeline, book), encoding="utf-8")
            run.run(
                _m4b_args(timeline, book, settings, cover, meta, partial),
                _feed(timeline, audio, 0, len(spoken)),
            )
    new_subtitles = [target for target in subtitle_files if not target.exists()]
    committed: list[tuple[Path, int]] = []  # subtitle files of this run, with their inode
    try:
        _write_subtitles(timeline, spoken, subtitle_files, len(mp3s), overwrite, committed)
        data = readalong.build(
            timeline,
            spoken,
            m4b.name if m4b else None,
            [p.name for p in mp3s] if mp3s else None,
            pages,
        )
        with _atomic(json_file, overwrite) as partial:
            partial.write_text(readalong.to_json(data), encoding="utf-8")
    except BaseException:
        # the app removes the audio files that are new (it knows them from ffmpeg); the
        # subtitle files that are new are output's own to take back, so a rerun is not
        # refused over them
        for target, inode in committed:
            with contextlib.suppress(OSError):
                if target in new_subtitles and target.stat().st_ino == inode:
                    target.unlink()
        raise
    return Written(m4b, tuple(mp3s), json_file, tuple(subtitle_files))


def audiobook_targets(
    out_folder: Path,
    title: str,
    chapter_titles: Sequence[str],
    settings: OutputSettings,
    numbers: Sequence[int] | None = None,
    count: int | None = None,
) -> Written:
    """The files `write_audiobook` writes into `out_folder` for this book and these chapters:
    the one place their names are made, so every check before writing and every record sees
    the names written.

    A name the folder's file system refuses (`names.refused`, #493) is made again from its
    old characters (`names.retried`): the book's name, tried on its read-along file, and each
    chapter's title, tried on its MP3. A retried name is checked like any other: an existing
    file of that name is replaced only with `overwrite`. In a folder that does not exist yet
    no name is tried (nothing can be there); `write_audiobook` makes the folder first.

    `numbers` are the chapters' numbers in the book and `count` the book's chapter count
    (#726): the name holds the number, padded to the count, so a chapter keeps its file's
    name whichever other chapters are written. Left out, the chapters are 1 to n of n."""
    base = _book_base(out_folder, title)
    numbers, count = chapter_numbers(len(chapter_titles), numbers, count)
    mp3s: list[Path] = []
    if settings.mp3:
        for number, chapter in zip(numbers, chapter_titles, strict=True):
            name = names.chapter_file(base, number, count, chapter)
            if names.refused(out_folder, name):
                name = names.chapter_file(base, number, count, names.older(chapter))
            mp3s.append(out_folder / name)
    m4b = out_folder / f"{base}.m4b" if settings.m4b else None
    subtitle_files = (
        names.subtitle_files(base, [p.name for p in mp3s], m4b is not None)
        if settings.subtitles
        else []
    )
    return Written(
        m4b,
        tuple(mp3s),
        out_folder / f"{base}.readalong.json",
        tuple(out_folder / name for name in subtitle_files),
    )


def chapter_numbers(
    chapters: int, numbers: Sequence[int] | None, count: int | None
) -> tuple[tuple[int, ...], int]:
    """The book numbers of `chapters` chapters and the book's chapter count: 1 to n of n
    when left out. Raises ValueError unless there is one number per chapter, the numbers
    increase and each lies from 1 to the count."""
    if numbers is None:
        numbers = range(1, chapters + 1)
    numbers = tuple(numbers)
    if count is None:
        count = numbers[-1] if numbers else chapters
    if len(numbers) != chapters:
        raise ValueError(f"one number per chapter: {len(numbers)} numbers, {chapters} chapters")
    if any(b <= a for a, b in pairwise(numbers)):
        raise ValueError(f"chapter numbers must be increasing, got {list(numbers)}")
    if numbers and not (numbers[0] >= 1 and numbers[-1] <= count):
        raise ValueError(f"chapter numbers run from 1 to {count}, got {list(numbers)}")
    return numbers, count


def book_file_name(
    out_folder: Path,
    title: str,
    kind: BookKind,
    *,
    partial: bool = False,
    figures: bool = False,
) -> Path:
    """The file of the whole book (#725) in `out_folder`: `<book>.m4b` or `<book>.mp3`,
    `<book> (partial).<kind>` when it holds only some of the chapters asked for,
    `<book> (figures).m4b` or `<book> (partial, figures).m4b` with figure marks (#2476).
    The book's name is the one `audiobook_targets` uses (retried the same way, #493), so
    the M4B is the one a job writes; `<book>.mp3` cannot meet a chapter's `<book> - 01 ….mp3`."""
    base = _book_base(out_folder, title)
    tags = [*(["partial"] if partial else []), *(["figures"] if figures else [])]
    label = f" ({', '.join(tags)})" if tags else ""
    return out_folder / f"{base}{label}.{kind.value}"


def book_subtitles(target: Path) -> tuple[Path, Path]:
    """The `.srt` and `.vtt` written next to a book M4B when the settings ask for subtitles:
    named like it, as `names.subtitle_files` names the M4B's."""
    stem = target.name.removesuffix(target.suffix)
    return tuple(  # type: ignore[return-value]
        target.with_name(f"{stem}{suffix}") for suffix in names.SUBTITLE_SUFFIXES
    )


def _book_base(out_folder: Path, title: str) -> str:
    base = names.book_name(title)
    if names.refused(out_folder, f"{base}.readalong.json"):
        base = names.retried(title, "audiobook")
    return base


def _write_subtitles(
    timeline: Timeline,
    spoken: Sequence[Spoken],
    targets: Sequence[Path],
    chapters: int,
    overwrite: bool,
    committed: list[tuple[Path, int]],
) -> None:
    """The `.srt` and `.vtt` pairs in the order of `names.subtitle_files`: one per chapter
    for the first `chapters` pairs, the book's last. Each file put in place is added to
    `committed` with its inode."""
    for pair, (srt, vtt) in enumerate(zip(targets[::2], targets[1::2], strict=True)):
        cues = subtitles.cues(timeline, spoken, pair if pair < chapters else None)
        for target, text in ((srt, subtitles.to_srt(cues)), (vtt, subtitles.to_vtt(cues))):
            with _atomic(target, overwrite) as partial:
                partial.write_text(text, encoding="utf-8", newline="\n")
                inode = partial.stat().st_ino
            committed.append((target, inode))


def _inspect_all(job_folder: Path, spoken: Sequence[Spoken]) -> list[ChunkAudio]:
    audio = [inspect(job_folder / s.chunk.file) for s in spoken]
    rates = sorted({a.rate for a in audio})
    if len(rates) > 1:
        raise ChunkAudioError(f"audio chunks must share one sample rate, found {rates} Hz")
    return audio


def _trim_joins(
    audio: list[ChunkAudio], chapters: Sequence[Chapter], spoken: Sequence[Spoken]
) -> list[ChunkAudio]:
    """Trim the voice's edge silence on both sides of every clause join (#480): the end of
    the chunk before a `Pause.CLAUSE` chunk and the start of that chunk. A chapter's first
    chunk gets the chapter pause, so it joins nothing."""
    firsts = {chapter.first for chapter in chapters}
    joins = [i > 0 and i not in firsts and s.pause is Pause.CLAUSE for i, s in enumerate(spoken)]
    ends = [*joins[1:], False]
    return [
        trimmed(chunk, start=start, end=end)
        for chunk, start, end in zip(audio, joins, ends, strict=True)
    ]


def _check_cover(cover: Path | None) -> Path | None:
    if cover is None:
        return None
    try:
        with cover.open("rb") as f:
            head = f.read(8)
    except OSError as error:
        raise ValueError(f"cannot read the cover image {cover}: {error}") from None
    if not (head.startswith(_JPEG) or head.startswith(_PNG)):
        raise ValueError(f"the cover image must be a JPEG or PNG file: {cover}")
    return cover.absolute()


def _partial(target: Path) -> Path:
    return target.with_name(f".{target.name}.partial")


Vouch = Callable[[Path, int, str], None]
"""Told each file's target, size and SHA-256 once its partial is complete and before it is
renamed into place: a caller that records it there never finds a whole file of its own
that its record does not name (#723)."""


@contextlib.contextmanager
def _atomic(target: Path, overwrite: bool, vouch: Vouch | None = None) -> Iterator[Path]:
    """Yield a temporary path next to `target`; move it to `target` if the block succeeds,
    remove it if anything goes wrong."""
    partial = _partial(target)
    try:
        yield partial
        if vouch is not None:
            vouch(target, *_measure(partial))
        _commit(partial, target, overwrite)
    except BaseException:
        with contextlib.suppress(OSError):
            partial.unlink(missing_ok=True)
        raise


def _measure(path: Path) -> tuple[int, str]:
    """The file's size and SHA-256."""
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as f:
        while block := f.read(_BLOCK):
            digest.update(block)
            size += len(block)
    return size, digest.hexdigest()


def _commit(partial: Path, target: Path, overwrite: bool) -> None:
    """Move the finished file into place. Without `overwrite`, a file that appeared at the
    target since the start of the run is never replaced (FileExistsError)."""
    if overwrite:
        os.replace(partial, target)
    elif sys.platform == "win32":
        os.rename(partial, target)  # refuses an existing target on Windows
    else:
        try:
            os.link(partial, target)  # refuses an existing target
        except FileExistsError:
            raise
        except OSError:  # no hard links here (FAT, some network drives): check, then rename
            if target.exists():
                raise FileExistsError(f"output file appeared during the run: {target}") from None
            os.rename(partial, target)
        else:
            partial.unlink()


def _feed(
    timeline: Timeline, audio: Sequence[ChunkAudio], first: int, stop: int
) -> Iterator[bytes]:
    """The samples of chunks `first` up to `stop`, each after its pause."""
    for placed, chunk in zip(timeline.chunks[first:stop], audio[first:stop], strict=True):
        yield from silence(placed.start - placed.pause_start)
        yield from frames_of(chunk)


def _pcm_input(timeline: Timeline) -> list[str]:
    rate = str(timeline.rate)
    return [*LOCAL_ONLY, "-f", "s16le", "-ar", rate, "-ac", "1", "-i", "pipe:0"]


def _tags(book: BookInfo) -> dict[str, str]:
    return {
        "album": book.title,
        "artist": "; ".join(book.authors),
        "genre": GENRE,
        "comment": AI_LABEL,
    }


def _language(book: BookInfo) -> str:
    return _ISO_639_2.get(book.language.split("-")[0].casefold(), "und")


def _metadata_args(tags: dict[str, str]) -> list[str]:
    args = []
    for key, value in tags.items():
        if value:
            args += ["-metadata", f"{key}={_one_line(value)}"]
    return args


def _mp3_args(
    timeline: Timeline,
    chapter: ChapterRange,
    number: int,
    count: int,
    book: BookInfo,
    settings: OutputSettings,
    cover: Path | None,
    partial: Path,
) -> list[str]:
    args = _pcm_input(timeline)
    if cover is not None:
        args += [*LOCAL_ONLY, "-i", str(cover)]
    args += ["-map", "0:a"]
    if cover is not None:
        args += ["-map", "1:v", "-c:v", "copy", "-disposition:v:0", "attached_pic"]
        args += ["-metadata:s:v", "title=Cover", "-metadata:s:v", "comment=Cover (front)"]
    args += ["-c:a", "libmp3lame", "-b:a", settings.mp3_bitrate, "-id3v2_version", "3"]
    tags = {
        "title": chapter.title,
        **_tags(book),
        "track": f"{number}/{count}",
        "language": _language(book),
    }
    return [*args, *_metadata_args(tags), "-f", "mp3", "-y", str(partial)]


def _m4b_args(
    timeline: Timeline,
    book: BookInfo,
    settings: OutputSettings,
    cover: Path | None,
    meta: Path,
    partial: Path,
) -> list[str]:
    args = [*_pcm_input(timeline), *LOCAL_ONLY, "-f", "ffmetadata", "-i", str(meta)]
    if cover is not None:
        args += [*LOCAL_ONLY, "-i", str(cover)]
    args += ["-map", "0:a"]
    if cover is not None:
        args += ["-map", "2:v", "-c:v", "copy", "-disposition:v:0", "attached_pic"]
    args += ["-map_metadata", "1", "-map_chapters", "1"]
    args += ["-c:a", "aac", "-b:a", settings.aac_bitrate]
    args += ["-metadata:s:a:0", f"language={_language(book)}", "-movflags", "+faststart"]
    return [*args, "-f", "ipod", "-y", str(partial)]


def _book_mp3_args(
    timeline: Timeline,
    book: BookInfo,
    settings: OutputSettings,
    cover: Path | None,
    meta: Path,
    partial: Path,
) -> list[str]:
    """The whole book as one MP3: the M4B's chapters from the same ffmetadata file, which
    ffmpeg's MP3 muxer writes as ID3 `CHAP` frames and a `CTOC` (#725), and the tags and
    cover a chapter MP3 carries, the book's title in place of the chapter's and no track."""
    args = [*_pcm_input(timeline), *LOCAL_ONLY, "-f", "ffmetadata", "-i", str(meta)]
    if cover is not None:
        args += [*LOCAL_ONLY, "-i", str(cover)]
    args += ["-map", "0:a"]
    if cover is not None:
        args += ["-map", "2:v", "-c:v", "copy", "-disposition:v:0", "attached_pic"]
        args += ["-metadata:s:v", "title=Cover", "-metadata:s:v", "comment=Cover (front)"]
    args += ["-map_metadata", "1", "-map_chapters", "1"]
    args += ["-c:a", "libmp3lame", "-b:a", settings.mp3_bitrate, "-id3v2_version", "3"]
    args += _metadata_args({"language": _language(book)})
    return [*args, "-f", "mp3", "-y", str(partial)]


def _ffmetadata(
    timeline: Timeline,
    book: BookInfo,
    marks: Sequence[Sequence[BookMark]] = (),
) -> str:
    """ffmpeg's metadata file: the book's tags and one CHAPTER per chapter (and per extra
    mark inside it, #2476), in samples. A mark lies at its chunk's `pause_start`; one that
    would leave a stretch of no length is left out."""
    lines = [";FFMETADATA1"]
    for key, value in {"title": book.title, **_tags(book)}.items():
        if value:
            lines.append(f"{key}={_escape(value)}")
    for index, chapter in enumerate(timeline.chapters):
        chapter_marks = marks[index] if index < len(marks) else ()
        entries: list[tuple[int, str]] = [(chapter.start, chapter.title)]
        for mark in chapter_marks:
            at = timeline.chunks[chapter.first + mark.chunk].pause_start
            if entries[-1][0] < at < chapter.end:
                entries.append((at, mark.title))
        for n, (start, title) in enumerate(entries):
            end = entries[n + 1][0] if n + 1 < len(entries) else chapter.end
            lines += [
                "[CHAPTER]",
                f"TIMEBASE=1/{timeline.rate}",
                f"START={start}",
                f"END={end}",
                f"title={_escape(title)}",
            ]
    return "\n".join(lines) + "\n"


def _one_line(value: str) -> str:
    return " ".join(value.split())


def _escape(value: str) -> str:
    """Escape the characters the ffmetadata format treats specially."""
    text = _one_line(value)
    for special in ("\\", "=", ";", "#"):
        text = text.replace(special, "\\" + special)
    return text
