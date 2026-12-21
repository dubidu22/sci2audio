"""The whole audiobook as one file, built on request from the chapters made (#725, LW-03).

A job writes each chapter's MP3 as soon as it is spoken (#723); the whole book, one M4B
with chapter marks or one MP3 with ID3 chapter marks, is built only when the person asks
for it. It is built from the chunk cache, with each chapter's chunk list the job kept
(`spoken/<index>.json`, `playable.py`), on the timeline the job uses: nothing is spoken
and no text step runs, and the M4B is the one the job would have written for the same
chapters (output's `write_book_file`).

- Only the chapters made go in, in the book's order. Chosen chapters not made yet, made
  chapters whose files are no longer in the output folder as made (#1296), and made
  chapters whose chunks were cleaned out of the cache, are named; the file is then built
  only when a partial book is asked for, and named partial.
- The file goes into the project's output folder and into the chapter record (`built`,
  with the fingerprints of the chapters it holds) after `vouch` named it there before the
  rename, as every file of the job (#723). A file of that name the record does not vouch
  for is never replaced (D-163). A recorded file whose chapters are still these is reused.
- One job per working folder (D-161); progress as the share of the book's audio fed to
  ffmpeg; cancel by a `threading.Event`, which leaves no half file (D-119).
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from sci2audio.app.audiobook import DOCUMENT_RECORD, PlayerError, document_of
from sci2audio.app.chapters import Chapter, find_chapters
from sci2audio.app.chunks import is_finished
from sci2audio.app.job import JobCancelledError, JobError, OutputExistsError
from sci2audio.app.lock import work_folder_lock
from sci2audio.app.playable import (
    BuiltFile,
    ChapterRecord,
    PlayableChapter,
    RecordedFile,
    file_sha256,
    read_record,
    read_spoken,
    write_record,
)
from sci2audio.app.reuse import MadeWith
from sci2audio.core import BlockKind, Document, SpanError
from sci2audio.output import (
    BookChapter,
    BookInfo,
    BookKind,
    BookMark,
    ChunkAudioError,
    Ffmpeg,
    FfmpegError,
    FfmpegNotFoundError,
    OutputSettings,
    Spoken,
    book_file_name,
    book_subtitles,
    find_ffmpeg,
    write_book_file,
)

COVER_NAMES = ("cover.jpg", "cover.png")  # the cover the job wrote (D-313)
FIGURES_MARKS = "marks"
_MARKED_KINDS = frozenset({BlockKind.FIGURE, BlockKind.TABLE})
_UNREADABLE_TEXT = "the text of this audiobook cannot be read; download it without the figures"


@dataclass(frozen=True)
class BookProgress:
    """How far the build is: the share of the book's audio given to ffmpeg, 0 to 1."""

    fraction: float


@dataclass(frozen=True)
class BuiltBook:
    """The whole-book file and what it holds (job chapter indices, in the book's order).

    `missing` are the chosen chapters not made yet, `unavailable` the made chapters whose
    chunks are no longer in the cache; with either, the file is `partial`. `reused` is
    true when the recorded file was still current and nothing was written."""

    path: Path
    kind: BookKind
    chapters: tuple[int, ...]
    missing: tuple[int, ...]
    unavailable: tuple[int, ...]
    partial: bool
    reused: bool
    figure_marks: int = 0


class MissingChaptersError(JobError):
    """Chosen chapters are not made, or no longer in the cache, and no partial book was
    asked for; `missing` and `unavailable` as in `BuiltBook`."""

    def __init__(self, missing: Sequence[int], unavailable: Sequence[int]) -> None:
        self.missing, self.unavailable = tuple(missing), tuple(unavailable)
        parts = []
        if self.missing:
            parts.append(f"{len(self.missing)} of the chosen chapters are not made yet")
        if self.unavailable:
            parts.append(
                f"the audio of {len(self.unavailable)} chapters is no longer in the working "
                "folder; generate them again"
            )
        super().__init__("; ".join(parts) + "; choose a partial audiobook to build the rest")


def item_chunk(
    document: Document,
    chapter: Chapter,
    spoken: Sequence[Spoken],
    block: int,
) -> int:
    """The chunk index inside `chapter` where `block` is reached (#2476, decision 4):
    the first chunk whose span is in `block`; if no chunk reads `block` (skipped silently),
    the first chunk of the next non-FOOTNOTE block after it in `chapter` that a chunk reads;
    with none after it, the chapter's last chunk."""
    first_chunk: dict[int, int] = {}
    for index, piece in enumerate(spoken):
        first_chunk.setdefault(piece.chunk.span.block, index)
    if block in first_chunk:
        return first_chunk[block]
    for after in range(block + 1, chapter.end):
        if document.blocks[after].kind is BlockKind.FOOTNOTE:
            continue
        if after in first_chunk:
            return first_chunk[after]
    return len(spoken) - 1


def _caption_labels(document: Document) -> dict[int, str]:
    """Each figure or table's printed label: the first describing caption with a label."""
    labels: dict[int, str] = {}
    for caption in document.blocks:
        if caption.describes is not None and caption.label and caption.label.strip():
            labels.setdefault(caption.describes, caption.label.strip())
    return labels


def _chapter_marks(
    document: Document,
    chapter: Chapter,
    title: str,
    spoken: Sequence[Spoken],
    labels: dict[int, str] | None = None,
) -> tuple[tuple[BookMark, ...], int]:
    """Extra chapter marks for labelled FIGURE and TABLE blocks in `chapter`, and how many
    items are named in them (#2476, decisions 5 and 6)."""
    if labels is None:
        labels = _caption_labels(document)
    by_chunk: dict[int, list[str]] = {}
    for block_index in range(chapter.start, chapter.end):
        block = document.blocks[block_index]
        if block.kind not in _MARKED_KINDS:
            continue
        label = labels.get(block_index)
        if not label:
            continue
        chunk = item_chunk(document, chapter, spoken, block_index)
        if chunk == 0:  # chunk 0 is the chapter's own mark
            continue
        by_chunk.setdefault(chunk, []).append(label)
    marks = tuple(
        BookMark(f"{', '.join(names)} · {title}", chunk)
        for chunk, names in sorted(by_chunk.items())
    )
    count = sum(len(names) for names in by_chunk.values())
    return marks, count


def _read_document_for_marks(
    work: Path, chapters: Sequence[tuple[PlayableChapter, tuple[Spoken, ...]]]
) -> tuple[Document, tuple[Chapter, ...]]:
    """Read `document.json` and check every chunk's span fits it (#2476, decision 11)."""
    path = work / DOCUMENT_RECORD
    try:
        if path.is_symlink() or not path.is_file():
            raise JobError(_UNREADABLE_TEXT)
        document, _ = document_of(path.read_bytes())
    except (OSError, PlayerError):
        raise JobError(_UNREADABLE_TEXT) from None
    doc_chapters = find_chapters(document)
    for chapter, spoken in chapters:
        if not 0 <= chapter.index < len(doc_chapters):
            raise JobError(_UNREADABLE_TEXT)
        for piece in spoken:
            try:
                document.check_span(piece.chunk.span)
            except SpanError:
                raise JobError(_UNREADABLE_TEXT) from None
    return document, doc_chapters


def build_book(
    work: Path,
    out_folder: Path,
    kind: BookKind = BookKind.M4B,
    *,
    partial_ok: bool = False,
    figure_marks: bool = False,
    progress: Callable[[BookProgress], None] | None = None,
    cancel: threading.Event | None = None,
    ffmpeg: Ffmpeg | None = None,
) -> BuiltBook:
    """Build the whole book of the chapters made in `work` as one `kind` file in
    `out_folder`, or reuse the one built before; see the module docstring.

    Raises ValueError if `figure_marks` is asked for with MP3, MissingChaptersError when
    chapters are missing and not `partial_ok`, OutputExistsError for a file of that name
    not from this project, JobCancelledError when `cancel` is set, JobError (or a subclass)
    when the book cannot be built. Nothing half-written is left."""
    if figure_marks and kind is BookKind.MP3:
        raise ValueError("chapter marks for figures are supported only in M4B files")
    tell: Callable[[BookProgress], None] = progress or (lambda event: None)
    out_folder = out_folder.absolute()
    with work_folder_lock(work):
        record = read_record(work)
        if record is None or not record.chapters:
            raise JobError("no chapter of this audiobook is made yet; make its chapters first")
        made_with = MadeWith.of(record)
        if not made_with.known:
            raise JobError(
                "the chapters were made by an earlier version of sci2audio, which did not "
                "keep what the whole audiobook is built from; make the chapters again"
            )
        book, settings = _book(work, made_with)
        # a chapter whose files are no longer in the folder as made is not made (#1296)
        there = [c for c in record.chapters if all(f.matches(out_folder) for f in c.files)]
        chapters, unavailable = _chapters(work, there)
        made = {c.index for c in there}
        gone = [c.index for c in record.chapters if c.index not in made]
        missing = tuple(i for i in record.planned if i not in made)
        missing += tuple(i for i in gone if i not in missing)
        if not chapters:
            raise MissingChaptersError(missing, unavailable)
        partial = bool(missing or unavailable)
        if partial and not partial_ok:
            raise MissingChaptersError(missing, unavailable)
        marks_by_chapter: list[tuple[BookMark, ...]] = [() for _ in chapters]
        marked_count = 0
        figures_tag = ""
        if figure_marks:
            document, doc_chapters = _read_document_for_marks(work, chapters)
            labels = _caption_labels(document)
            marks_by_chapter = []
            for chapter, spoken in chapters:
                marks, count = _chapter_marks(
                    document, doc_chapters[chapter.index], chapter.title, spoken, labels
                )
                marks_by_chapter.append(marks)
                marked_count += count
            if marked_count > 0:
                figures_tag = FIGURES_MARKS
        target = book_file_name(
            out_folder, book.title, kind, partial=partial, figures=bool(figures_tag)
        )
        held = tuple(c.fingerprint for c, _ in chapters)
        indices = tuple(c.index for c, _ in chapters)
        built = BuiltBook(
            target,
            kind,
            indices,
            missing,
            unavailable,
            partial,
            reused=False,
            figure_marks=marked_count,
        )
        for entry in record.built:
            if (
                entry.file.name == target.name
                and entry.kind == kind.value
                and entry.chapters == held
                and entry.figures == figures_tag
                and entry.file.matches(out_folder)
                and _pair_current(record, target, kind, settings)
            ):
                tell(BookProgress(1.0))
                return replace(built, reused=True)
        _check_cancel(cancel)
        _write(
            work,
            out_folder,
            record,
            target,
            chapters,
            book,
            settings,
            kind,
            held,
            tell,
            cancel,
            ffmpeg,
            marks=marks_by_chapter,
            figures=figures_tag,
        )
        tell(BookProgress(1.0))
        return built


def _book(work: Path, made_with: MadeWith) -> tuple[BookInfo, OutputSettings]:
    """The book's details, with the cover the job wrote, and the output settings the
    chapters were made with."""
    try:
        book, settings = made_with.book_details()
    except ValueError as error:
        raise JobError(
            "the chapter record of this audiobook cannot be read; make the chapters again"
        ) from error
    cover = next((work / name for name in COVER_NAMES if (work / name).is_file()), None)
    return replace(book, cover=cover), settings


def _chapters(
    work: Path, made: Sequence[PlayableChapter]
) -> tuple[list[tuple[PlayableChapter, tuple[Spoken, ...]]], tuple[int, ...]]:
    """The `made` chapters whose chunk list and chunks are all in the working folder, in
    the book's order, and the indices of those whose are not."""
    out, unavailable = [], []
    for chapter in made:
        spoken = read_spoken(work, chapter.index, chapter.spoken)
        if spoken is None or not all(is_finished(work / s.chunk.file) for s in spoken):
            unavailable.append(chapter.index)
        else:
            out.append((chapter, spoken))
    return out, tuple(unavailable)


def _pair_current(
    record: ChapterRecord, target: Path, kind: BookKind, settings: OutputSettings
) -> bool:
    """The subtitles beside a book M4B are there as recorded (the MP3 has none)."""
    if kind is not BookKind.M4B or not settings.subtitles:
        return True
    names = {p.name for p in book_subtitles(target)}
    files = {f.name: f for f in record.book}
    return all(name in files and files[name].matches(target.parent) for name in names)


def _write(
    work: Path,
    out_folder: Path,
    record: ChapterRecord,
    target: Path,
    chapters: Sequence[tuple[PlayableChapter, tuple[Spoken, ...]]],
    book: BookInfo,
    settings: OutputSettings,
    kind: BookKind,
    held: tuple[str, ...],
    tell: Callable[[BookProgress], None],
    cancel: threading.Event | None,
    ffmpeg: Ffmpeg | None,
    *,
    marks: Sequence[tuple[BookMark, ...]] = (),
    figures: str = "",
) -> None:
    owned = record.owned(out_folder)
    pair = book_subtitles(target) if kind is BookKind.M4B and settings.subtitles else ()
    present = [p.name for p in (target, *pair) if p.exists() or p.is_symlink()]
    if foreign := [name for name in present if name not in owned]:
        raise OutputExistsError(
            f"these files exist already and were not made from this project: "
            f"{', '.join(foreign)}; move them away to build the audiobook here"
        )
    try:
        run = _Watched(
            (ffmpeg or Ffmpeg(find_ffmpeg())).exe,
            inner=ffmpeg,
            cancel=cancel,
            tell=tell,
            total=_audio_bytes(work, chapters),
        )
    except FfmpegNotFoundError as error:
        raise JobError(str(error)) from error
    state = {"record": record}

    def save(new: ChapterRecord) -> None:
        try:
            write_record(work, new)
        except OSError as error:
            raise JobError(
                f"could not write the job's chapter record: {error.strerror or error}"
            ) from error
        state["record"] = new

    def vouch(path: Path, size: int, sha256: str) -> None:
        save(state["record"].with_pending(RecordedFile(path.name, size, sha256)))

    parts = [
        # any increasing numbers fix the order; a book in the order chosen (#119) is
        # numbered by that order, so its place is its number here
        BookChapter(n, chapter.title, spoken, chapter_marks)
        for n, ((chapter, spoken), chapter_marks) in enumerate(
            zip(chapters, marks or [() for _ in chapters], strict=True), start=1
        )
    ]
    try:
        write_book_file(
            work,
            target,
            parts,
            book,
            settings,
            kind,
            ffmpeg=run,
            vouch=vouch,
            replace=bool(present),
        )
    except JobError:
        raise
    except FileExistsError as error:
        raise OutputExistsError(f"{error}; move them away to build the audiobook here") from error
    except ChunkAudioError as error:
        raise JobError(f"{error}; generate the chapter again") from error
    except FfmpegError as error:
        raise JobError(f"could not build the audiobook: {error}") from error
    except OSError as error:
        where = Path(str(error.filename)).name if error.filename else target.name
        raise JobError(f"could not write {where}: {error.strerror or error}") from error
    try:
        file = RecordedFile(target.name, target.stat().st_size, file_sha256(target))
    except OSError as error:
        raise JobError(f"could not read {target.name}: {error.strerror or error}") from error
    done = state["record"].with_book_files({p.name for p in pair})
    save(done.with_built(BuiltFile(file, kind.value, held, figures)))


def _audio_bytes(work: Path, chapters: Sequence[tuple[PlayableChapter, tuple[Spoken, ...]]]) -> int:
    """About how many bytes of audio ffmpeg is fed: the chunks' (pauses are left out, so
    the share is capped at 1)."""
    total = 0
    for _, spoken in chapters:
        for s in spoken:
            try:
                total += max((work / s.chunk.file).stat().st_size - 44, 0)
            except OSError:
                continue
    return max(total, 1)


def _check_cancel(cancel: threading.Event | None) -> None:
    if cancel is not None and cancel.is_set():
        raise JobCancelledError("the build was cancelled; nothing was written")


@dataclass(frozen=True)
class _Watched(Ffmpeg):
    """Runs the given ffmpeg, telling how much of the audio it was fed and stopping the
    feed when the build is cancelled; output then removes its partial file (D-119)."""

    inner: Ffmpeg | None = None
    cancel: threading.Event | None = None
    tell: Callable[[BookProgress], None] = lambda event: None
    total: int = 1

    def run(self, args: Sequence[str], feed: Iterable[bytes] = ()) -> str:
        runner = self.inner or Ffmpeg(self.exe)
        return runner.run(args, self._watched(feed))

    def _watched(self, feed: Iterable[bytes]) -> Iterator[bytes]:
        fed = 0
        for piece in feed:
            _check_cancel(self.cancel)
            fed += len(piece)
            self.tell(BookProgress(min(fed / self.total, 1.0)))
            yield piece
