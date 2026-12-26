"""The figure, table or formula itself, shown in the player where its notice is read (#293,
D-771).

A PDF placeholder is shown as a crop of its page: one region a page its parts lie on, the union
of their boxes with a small margin, rendered by extraction in the PDF reader's child process
(`extract_pdf_regions`). An EPUB picture is read from the book by its `ref`
(`extract_epub_picture`, D-310); an EPUB table without a picture keeps its text view, and an
EPUB formula of one line of maths, or of several cells of an equation table (#2479), is drawn
from the MathML the book holds (#2474), rebuilt from allow-lists by extraction
(`extract_epub_formulas`), its text kept in the fold: the book is read again when the page is
drawn, once per book and set of formula lines (`Formulas`), and nothing is drawn unless the
file and every line are the record's own. A Markdown file's display formula is handed to the
page as the TeX the file holds (`extract_markdown_formulas`, #2475), the same way, for KaTeX to
draw there. Plain text shows none, and a Markdown file uploaded shows none of the pictures
beside it: sci2audio keeps only the text file (D-771 Q1). A Markdown file the command line
opened by its path has its pictures copied into its working folder (`app.pictures`, #579), and
a command-line job shows those. A picture a Markdown file holds itself, as a `data:` address,
is kept in the working folder of either, and both show it (#1121). Nothing here takes a path
from a request: the address names a block and an image by number, and everything else comes
from the project's own records.

A command-line job (`sci2audio listen`, #580) has no project and its folders are read-only
to the server: its images come from the file `listen` was given, only while that file's
SHA-256 still names the job's document, and each crop is rendered for its request and kept
nowhere.

Crops are kept in the project data folder's `figures/` (removed with the project, #470),
under a name made from what they show, so a new analysis that moves a box never meets an old
crop. A crop is written only while the project is still there (`DocumentStore.unchanged`,
D-356), never by making the project folder again, and the folder is kept under
`CACHE_LIMIT` by removing the oldest crops first.

A page of figures asks for each one, and a long paper's `document.json` takes most of a second
to parse: what the requests need of it, which image each block shows (`Index`), is kept
between them by `Figures` for the version of the file on disk (`stat_version`), for a few
documents at most (#2461). A record written again is a new version, so a document analysed
again is never answered from the old one.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import stat
import threading
import uuid
from collections import OrderedDict
from collections.abc import Callable, Hashable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from sci2audio.app.audiobook import DOCUMENT_RECORD, PlayerError, document_of, stat_version
from sci2audio.app.config import file_id
from sci2audio.app.pictures import has_picture, picture_key, read_picture
from sci2audio.core import BlockKind, Box, Document, Picture, SourceFormat, TextLine
from sci2audio.extraction import (
    Region,
    extract_epub_formulas,
    extract_epub_picture,
    extract_markdown_formulas,
    extract_pdf_regions,
    region_scale,
)
from sci2audio.layout import drawable_cells, drawable_line

if TYPE_CHECKING:
    from sci2audio.web.documents import StoredDocument

KINDS = frozenset({BlockKind.FIGURE, BlockKind.TABLE, BlockKind.FORMULA})
MAX_IMAGES = 4  # images one block shows, at most
MARGIN = 4.0  # points around a crop
CSS_PER_POINT = 96 / 72  # a crop is shown at its printed size, no wider than the text
BATCH = 12  # crops one child renders, at most
CACHE_FOLDER = "figures"
CACHE_LIMIT = 64 * 1024 * 1024  # bytes of crops a project keeps
FILE_LIMIT = 8 * 1024 * 1024  # bytes a kept crop may have; a larger file is not ours
CACHE_VERSION = 1
KEPT_DOCUMENTS = 4  # documents whose index the server keeps between requests
KEPT_BOOKS = 4  # books whose drawn formulas the server keeps between requests (#2474)
PNG = "image/png"
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Shown:
    """One image of a placeholder block: `n` counts the block's images from 0. A PDF crop has
    its `region`, its printed size in CSS pixels and its own width in the pixels it is
    rendered with, which the figures pane draws it up to (#2463); an EPUB picture its `ref`
    and no size (unknown until read); a Markdown picture the key of its kept copy
    (`app.pictures.picture_key`)."""

    block: int
    n: int
    alt: str
    region: Region | None = None
    ref: str = ""
    width: int = 0
    height: int = 0
    pixels: int = 0


@dataclass(frozen=True)
class _Item:
    page: int
    box: Box | None
    picture: Picture | None


class Catalog:
    """Where a document's items lie, gathered once, for the images of all its blocks.
    `pictures` is the working folder of a command-line job, whose Markdown pictures the
    command line kept there (#579); None for the web's own documents. `embedded` is the
    working folder that keeps the pictures a Markdown file holds itself (#1121), of either
    kind of job; None shows none."""

    def __init__(
        self, document: Document, pictures: Path | None = None, embedded: Path | None = None
    ) -> None:
        self.document = document
        self.pictures = pictures
        self.embedded = embedded
        self.format = document.content.source.format
        self.items: dict[str, _Item] = {}
        self.pages: dict[int, tuple[float, float]] = {}
        for page in document.content.pages:
            if page.width is not None and page.height is not None:
                self.pages[page.number] = (page.width, page.height)
            for line in page.lines:
                self.items[line.id] = _Item(page.number, line.box, None)
            for picture in page.pictures:
                self.items[picture.id] = _Item(page.number, picture.box, picture)
            for drawing in page.drawings:
                self.items[drawing.id] = _Item(page.number, drawing.box, None)
        self.captions: dict[int, str] = {}
        for block in document.blocks:
            text = _fold(block.text)
            if block.describes is not None and text:
                self.captions.setdefault(block.describes, text)

    def images(self, index: int, notice: str = "") -> list[Shown]:
        """The images block `index` shows in the player: none unless it is a figure, table
        or formula placeholder of a PDF (its page regions) or an EPUB (its pictures; a table
        keeps its text view). Alt text: the picture's own, else the caption's text, else
        `notice` (AC-293.3)."""
        blocks = self.document.blocks
        if not 0 <= index < len(blocks):
            return []
        block = blocks[index]
        if block.kind not in KINDS or not block.is_placeholder:
            return []
        caption = self.captions.get(index, "")
        items = [self.items[part.item] for part in block.parts if part.item in self.items]
        if self.format is SourceFormat.PDF:
            return self._crops(index, items, caption or notice)
        if self.format is SourceFormat.MARKDOWN:
            document_id = self.document.content.source.sha256[:16]
            pictures = []
            for item in items:
                if item.picture is None:
                    continue
                # a copy made from a file beside the Markdown and one decoded from its text
                # are told apart by the record, so an upload never shows the first (#579)
                work = self.pictures if item.picture.ref else self.embedded
                if work and has_picture(work, document_id, picture_key(item.picture)):
                    pictures.append(item.picture)
            return [
                Shown(index, n, _fold(p.alt) or caption or notice, ref=picture_key(p))
                for n, p in enumerate(_unique(pictures)[:MAX_IMAGES])
            ]
        if self.format is SourceFormat.EPUB and block.kind is not BlockKind.TABLE:
            pictures = [item.picture for item in items if item.picture and item.picture.ref]
            return [
                Shown(index, n, _fold(p.alt) or caption or notice, ref=p.ref)
                for n, p in enumerate(_unique(pictures)[:MAX_IMAGES])
            ]
        return []

    def _crops(self, index: int, items: list[_Item], alt: str) -> list[Shown]:
        """One region a page, in the order the block's parts first reach each page."""
        boxes: dict[int, list[Box]] = {}
        for item in items:
            if item.box is not None and item.page in self.pages:
                boxes.setdefault(item.page, []).append(item.box)
        shown: list[Shown] = []
        for number, found in list(boxes.items())[:MAX_IMAGES]:
            width, height = self.pages[number]
            box = _clipped(
                min(b.x0 for b in found) - MARGIN,
                min(b.y0 for b in found) - MARGIN,
                max(b.x1 for b in found) + MARGIN,
                max(b.y1 for b in found) + MARGIN,
                width,
                height,
            )
            if box is None:
                continue
            region = Region(number, box)
            shown.append(
                Shown(
                    index,
                    len(shown),
                    alt,
                    region=region,
                    width=round((box.x1 - box.x0) * CSS_PER_POINT),
                    height=round((box.y1 - box.y0) * CSS_PER_POINT),
                    pixels=round((box.x1 - box.x0) * region_scale(box, region.scale)),
                )
            )
        return shown


def images(document: Document, index: int, notice: str = "") -> list[Shown]:
    """`Catalog(document).images(index, notice)`, for one block."""
    return Catalog(document).images(index, notice)


@dataclass(frozen=True)
class Index:
    """What the figure requests of one document need from its record, gathered once: its
    id, its format and the images of every block that shows any (`Catalog.images`). Small
    beside the document it was gathered from, so a few can be kept."""

    document: str  # the id of the file it was made from
    format: SourceFormat
    shown: Mapping[int, tuple[Shown, ...]]

    @classmethod
    def of(
        cls, document: Document, pictures: Path | None = None, embedded: Path | None = None
    ) -> Index:
        catalog = Catalog(document, pictures, embedded)
        shown = {}
        for index in range(len(document.blocks)):
            found = catalog.images(index)
            if found:
                shown[index] = tuple(found)
        return cls(document.content.source.sha256[:16], catalog.format, shown)

    def images(self, block: int) -> tuple[Shown, ...]:
        return self.shown.get(block, ())


def _clipped(x0: float, y0: float, x1: float, y1: float, width: float, height: float) -> Box | None:
    x0, y0, x1, y1 = max(x0, 0.0), max(y0, 0.0), min(x1, width), min(y1, height)
    return Box(x0, y0, x1, y1) if x1 - x0 >= 1 and y1 - y0 >= 1 else None


def _unique(pictures: list[Picture]) -> list[Picture]:
    """Each picture once, where it first stands."""
    seen: set[str] = set()
    unique: list[Picture] = []
    for picture in pictures:
        if picture.id not in seen:
            seen.add(picture.id)
            unique.append(picture)
    return unique


def _fold(text: str) -> str:
    return " ".join(text.split())


# ---- serving them ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Image:
    data: bytes
    media_type: str


class Figures:
    """Serves the images; one lock a document, so a page of lazy images costs one child for
    up to `BATCH` crops, not one for each (D-771 D6). Held by the server state."""

    def __init__(self, kept: int = KEPT_DOCUMENTS) -> None:
        self._guard = threading.Lock()
        self._locks: dict[str, threading.Lock] = {}
        self._size = kept
        self._kept: OrderedDict[Hashable, Index] = OrderedDict()
        self._reading: dict[str, threading.Lock] = {}

    def _lock(self, document_id: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(document_id, threading.Lock())

    def kept(self) -> int:
        """How many documents' indexes are kept."""
        with self._guard:
            return len(self._kept)

    def index(
        self, work: Path, pictures: Path | None = None, embedded: Path | None = None
    ) -> Index | None:
        """The index of the record in `work`, None if it can't be read. `pictures` and
        `embedded` are `Catalog`'s. Kept by the record's version on disk: its identity,
        time and size, which a record written again changes (the job replaces it whole);
        a record changed in the last two seconds is read every time (`stat_version`).
        One request reads a record at a time, so a page asking for many images at once
        parses it once."""
        path = work / DOCUMENT_RECORD
        with self._guard:
            reading = self._reading.setdefault(str(path), threading.Lock())
        with reading:
            try:
                with path.open("rb") as file:
                    version = stat_version(os.fstat(file.fileno()))
                    key = (str(path), version, str(pictures), str(embedded))
                    if version is not None:
                        with self._guard:
                            found = self._kept.get(key)
                            if found is not None:
                                self._kept.move_to_end(key)
                                return found
                    raw = file.read()
            except OSError:
                return None
            try:
                document, _ = document_of(raw)
            except PlayerError:
                return None
            index = Index.of(document, pictures, embedded)
            if version is not None:
                with self._guard:
                    self._kept[key] = index
                    while len(self._kept) > self._size:
                        self._kept.popitem(last=False)
            return index

    def image(
        self,
        document_id: str,
        index: Index,
        block: int,
        n: int,
        source: Path,
        folder: Path,
        unchanged: Callable[[], contextlib.AbstractContextManager[StoredDocument | None]],
    ) -> Image | None:
        """Image `n` of block `block`, or None. `index` must be of the project's own record
        (`index(folder, embedded=folder)`) and `source` its own copy of the file; `folder`
        is the project data folder, and `unchanged()` holds off a removal while it gives
        the project (None once it is gone, D-356)."""
        if index.document != document_id:
            return None
        found = [shown for shown in index.images(block) if shown.n == n]
        if not found:
            return None
        shown = found[0]
        if shown.region is None and index.format is SourceFormat.MARKDOWN:
            kept = read_picture(folder, document_id, shown.ref)  # only read, as it was kept
            return None if kept is None else Image(*kept)
        if shown.region is None:
            # the reader holds the whole book in memory: one read a document at a time, so
            # a page of lazy images does not hold it six times over (#582)
            with self._lock(document_id):
                picture = extract_epub_picture(source, shown.ref)
            return None if picture is None else Image(picture.data, picture.media_type)
        name = cache_name(document_id, shown.region)
        cached = read_cached(folder, name)
        if cached is not None:
            return Image(cached, PNG)
        with self._lock(document_id):
            cached = read_cached(folder, name)  # rendered while this request waited
            if cached is not None:
                return Image(cached, PNG)
            batch = [shown.region, *_following(index, document_id, shown, folder)]
            rendered = extract_pdf_regions(source, batch)
            with unchanged() as still:
                if still is not None and still.folder == folder:
                    for region, data in zip(batch, rendered, strict=True):
                        if data is not None:
                            write_cached(folder, cache_name(document_id, region), data)
        data = rendered[0]
        return None if data is None else Image(data, PNG)

    def outside_image(
        self,
        document_id: str,
        index: Index,
        block: int,
        n: int,
        source: Path,
        work: Path | None = None,
    ) -> Image | None:
        """Image `n` of block `block` of a command-line job, or None (#580): `index` is of
        its working folder's record (`index(work, work, work)`) and `source` the file
        `listen` was given. Read only
        while that file still is the one the record was made from, checked before and after
        it is read (a file replaced meanwhile may have given another file's image), and
        never kept: no folder of the job's is written, so there is no batch either. A
        Markdown picture is the copy the command line kept in `work`, the job's working
        folder (#579), read under the same checks."""
        if index.document != document_id:
            return None
        found = [shown for shown in index.images(block) if shown.n == n]
        if not found:
            return None
        shown = found[0]
        with self._lock(document_id):
            if not source_matches(source, document_id):
                return None
            if shown.region is None and index.format is SourceFormat.MARKDOWN:
                kept = None if work is None else read_picture(work, document_id, shown.ref)
                image = None if kept is None else Image(*kept)
            elif shown.region is None:
                picture = extract_epub_picture(source, shown.ref)
                image = None if picture is None else Image(picture.data, picture.media_type)
            else:
                data = extract_pdf_regions(source, [shown.region])[0]
                image = None if data is None else Image(data, PNG)
            return image if source_matches(source, document_id) else None


def source_matches(source: Path | None, document_id: str) -> bool:
    """Whether `source` is still the file whose id is `document_id` (D-198): a file changed,
    removed or unreadable since `listen` hashed it is not (#580)."""
    if source is None:
        return False
    try:
        return file_id(source) == document_id
    except OSError:
        return False


def _following(index: Index, document_id: str, asked: Shown, folder: Path) -> list[Region]:
    """The crops after the asked one, in reading order, that are not kept yet: rendered in
    the same child, up to `BATCH` in all."""
    found: list[Region] = []
    for block in sorted(n for n in index.shown if n >= asked.block):
        for shown in index.images(block):
            if shown.region is None or (block == asked.block and shown.n <= asked.n):
                continue
            if not is_kept(folder, cache_name(document_id, shown.region)):
                found.append(shown.region)
            if len(found) >= BATCH - 1:
                return found
    return found


def cache_name(document_id: str, region: Region) -> str:
    """The kept crop's file name: what it shows, hashed."""
    key = {
        "version": CACHE_VERSION,
        "document": document_id,
        "page": region.page,
        "box": [region.box.x0, region.box.y0, region.box.x1, region.box.y1],
        "scale": region.scale,
    }
    canonical = json.dumps(key, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()[:32] + ".png"


def _real_folder(path: Path) -> bool:
    try:
        return stat.S_ISDIR(path.lstat().st_mode)
    except OSError:
        return False


def is_kept(folder: Path, name: str) -> bool:
    """Whether a crop looks kept, without reading it: a regular file (never a link) of at
    most `FILE_LIMIT` bytes in a real `figures/` folder. `read_cached` still checks it
    before it is served, so a bad file is rendered again when it is asked for."""
    figures = folder / CACHE_FOLDER
    if not _real_folder(figures):
        return False
    try:
        info = (figures / name).lstat()
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode) and info.st_size <= FILE_LIMIT


def read_cached(folder: Path, name: str) -> bytes | None:
    """A kept crop: only a regular file (never a link) in a real `figures/` folder, of at
    most `FILE_LIMIT` bytes, that starts as a PNG; None otherwise."""
    figures = folder / CACHE_FOLDER
    if not _real_folder(figures):
        return None
    path = figures / name
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > FILE_LIMIT:
            return None
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        descriptor = os.open(path, flags)
        with os.fdopen(descriptor, "rb") as file:
            data = file.read(FILE_LIMIT + 1)
    except OSError:
        return None
    if len(data) > FILE_LIMIT or not data.startswith(_PNG_SIGNATURE):
        return None
    return data


def write_cached(folder: Path, name: str, data: bytes) -> bool:
    """Keep a crop (atomically: a reader meets the old file or the whole new one), then
    keep the folder under `CACHE_LIMIT`. The project folder itself is never made: once it
    is gone, nothing is written. False when nothing was kept (a full disk costs only the
    cache)."""
    figures = folder / CACHE_FOLDER
    part = figures / f".{uuid.uuid4().hex}.part"
    try:
        figures.mkdir(exist_ok=True)  # never parents: a removed project stays removed
        if not _real_folder(figures):
            return False
        with part.open("xb") as file:
            file.write(data)
        os.replace(part, figures / name)
    except OSError:
        with contextlib.suppress(OSError):
            part.unlink(missing_ok=True)
        return False
    prune(figures)
    return True


def prune(figures: Path, limit: int | None = None) -> None:
    """Remove the oldest crops until those left take at most `limit` bytes."""
    limit = CACHE_LIMIT if limit is None else limit
    kept = sorted(_crops_in(figures), key=lambda entry: (entry[1], entry[0].name))
    total = sum(size for _, _, size in kept)
    for path, _, size in kept:
        if total <= limit:
            return
        with contextlib.suppress(OSError):
            path.unlink()
            total -= size


def _crops_in(figures: Path) -> Iterator[tuple[Path, float, int]]:
    try:
        with os.scandir(figures) as entries:
            for entry in entries:
                if entry.name.endswith(".png") and entry.is_file(follow_symlinks=False):
                    info = entry.stat(follow_symlinks=False)
                    yield Path(entry.path), info.st_mtime, info.st_size
    except OSError:
        return


# ---- an EPUB's formulas drawn (#2474) ----------------------------------------------------------


def formula_lines(document: Document) -> dict[str, str]:
    """The lines whose formulas may be drawn from MathML, by id, with their text in the
    record: the line of maths of each FORMULA block that has one, beside it only the
    formula's number or stop (`drawable_line`), in an EPUB only (MathML typed into a Markdown
    file keeps its text; its TeX is `tex_lines`). And the lines of each formula of an equation
    table that stands in several cells (`formula_cells`)."""
    lines = _lines(document)
    several = {item: lines[item].text for cells in formula_cells(document) for item in cells}
    return _drawable(document, SourceFormat.EPUB) | several


def formula_cells(document: Document) -> list[tuple[str, ...]]:
    """The lines of each formula of an EPUB's equation tables that stands in several cells
    (#2479): they are drawn as one, under the first of them."""
    if document.content.source.format is not SourceFormat.EPUB:
        return []
    lines = _lines(document)
    found = (drawable_cells(b, lines) for b in document.blocks if b.kind is BlockKind.FORMULA)
    return [cells for cells in found if cells]


def tex_lines(document: Document) -> dict[str, str]:
    """The lines whose TeX may be drawn (#2475), as `formula_lines`, in a Markdown file
    only: an EPUB's TeX stays text, since nothing there says its delimiters are TeX."""
    return _drawable(document, SourceFormat.MARKDOWN)


def _lines(document: Document) -> dict[str, TextLine]:
    return {line.id: line for page in document.content.pages for line in page.lines}


def _drawable(document: Document, kind: SourceFormat) -> dict[str, str]:
    if document.content.source.format is not kind:
        return {}
    lines = _lines(document)
    found: dict[str, str] = {}
    for block in document.blocks:
        if block.kind is BlockKind.FORMULA:
            item = drawable_line(block, lines)
            if item in lines:
                found[item] = lines[item].text
    return found


class Formulas:
    """The drawn formulas of the books the Listen page showed, by line id, kept in memory for
    at most `kept` books, least recently used first out; one per server: an EPUB's MathML
    (`of`) and a Markdown file's TeX (`tex_of`, #2475). A book is kept by its document's id
    and the lines asked for, so the same file analysed again with other formula lines is
    read again. A failed read is not kept, so the next load tries again; two requests for
    one book at the same time read it once."""

    def __init__(self, kept: int = KEPT_BOOKS) -> None:
        self._guard = threading.Lock()
        self._size = kept
        self._kept: OrderedDict[tuple[str, str], dict[str, str]] = OrderedDict()
        self._reading: dict[str, threading.Lock] = {}

    def kept(self) -> int:
        with self._guard:
            return len(self._kept)

    def of(self, key: str, source: Path | None, document: Document) -> dict[str, str]:
        """The formulas of `document` drawn from `source`, its file, by line id; {} for a book
        without a formula, and while the file is gone or is not the document's own. `key`
        names the document among the server's."""
        lines, cells = formula_lines(document), formula_cells(document)
        sha256 = document.content.source.sha256
        return self._kept_or_read(
            key, source, lines, lambda path: extract_epub_formulas(path, sha256, lines, cells)
        )

    def tex_of(self, key: str, source: Path | None, document: Document) -> dict[str, str]:
        """The TeX of each formula of the Markdown `document`, as its file `source` holds it,
        by line id; {} as for `of`. Only a line whose whole text is found in the file has
        its TeX (`extract_markdown_formulas`): a text two formulas share has none."""
        lines = tex_lines(document)
        sha256 = document.content.source.sha256

        def read(path: Path) -> dict[str, str] | None:
            typed = extract_markdown_formulas(path, sha256)
            if typed is None:
                return None
            return {line: typed[text] for line, text in lines.items() if text in typed}

        return self._kept_or_read(key, source, lines, read)

    def _kept_or_read(
        self,
        key: str,
        source: Path | None,
        lines: dict[str, str],
        read: Callable[[Path], dict[str, str] | None],
    ) -> dict[str, str]:
        if not lines or source is None:
            return {}
        asked = hashlib.sha256(json.dumps(sorted(lines.items())).encode()).hexdigest()
        with self._guard:
            reading = self._reading.setdefault(key, threading.Lock())
        with reading:
            with self._guard:
                found = self._kept.get((key, asked))
                if found is not None:
                    self._kept.move_to_end((key, asked))
                    return found
            try:
                found = read(source)
            except Exception:  # any failure to read draws the text, never an error page
                logger.exception("the formulas of %s could not be read", source.name)
                found = None
            if found is None:
                return {}
            with self._guard:
                self._kept[(key, asked)] = found
                while len(self._kept) > self._size:
                    self._kept.popitem(last=False)
            return found
