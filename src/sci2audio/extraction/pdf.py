"""Record what a PDF holds as `Content`, with pypdfium2, deciding nothing (D-63, D-65).

Characters become styled runs, runs become lines, and lines, pictures and drawings keep their
boxes and the order the file stores them in. The bookmarks become the outline, as stored (#24),
and each page keeps the label the file's page-label table states for it (#41). Reading order,
headings and page furniture are the layout stage's work. Coordinates are points with the
origin at the top left of the page as shown: its crop box, turned by its /Rotate.

PDFium crashes when two threads call it at once, even for different files, so every call goes
through `_PDFIUM`: the one piece of global state this stage has (KB audit "PDFium thread-safety
crash", D-65).

A file from a user is read in a child process (`extract_pdf`, `extract_pdf_cover`,
`extract_pdf_regions`; #185, #28, D-581): PDFium decodes streams and loads pages before our
limits can count anything, so the child has a memory limit (`MAX_MEMORY`) and a time limit for
each step (`STEP_SECONDS`), and a crash inside PDFium ends only the child. Each read has its
own process, so two reads no longer wait for each other's lock; at most `MAX_PDF_READERS`
children run at once. The child reports each page it starts ("page 3 of 400"), which
`extract_pdf` hands on as progress (#343), and a cancelled read ends the child at once (#344).
`read_pdf` reads bytes in this process, without those limits: it is the child's own work.

The page labels a file states (#41) are read in a child of their own after the content, by
`read_pdf_labels`: PDFium aborts on some page-label tables (a letters range from a negative
start), and a crash or time-out there costs only the labels, never the file.
"""

from __future__ import annotations

import ctypes
import hashlib
import math
import re
import struct
import threading
import time
import unicodedata
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pypdfium2 as pdfium
import pypdfium2.raw as raw

from sci2audio.core import (
    Box,
    Content,
    Drawing,
    Metadata,
    OutlineEntry,
    Page,
    Picture,
    Source,
    SourceFormat,
    TextLine,
    TextRun,
)
from sci2audio.extraction import isolate
from sci2audio.extraction.cover import Cover, png
from sci2audio.extraction.errors import ExtractionError, ReadCancelled
from sci2audio.extraction.language import stated_language
from sci2audio.extraction.legibility import measure

if TYPE_CHECKING:  # imported where used: only a file with such fonts needs them (#618)
    from sci2audio.extraction import glyphs, letters

_PDFIUM = threading.Lock()

LINE_GAP = 1.0  # a gap this many em wide ends a line, so columns and table cells stay apart
# A space PDFium adds itself (the file has none there) is kept only where white of a space
# stands: never between letters that touch, and between two baselines (a sub- or superscript
# and its neighbour) only from SPACE em on. TeX leaves 0.05 em after a script and 0.12 em at a
# fraction; a thin space is 0.17 em (#36, D-274 to D-276). Layout joins the pieces of a line
# by the same measure (LayoutSettings.word_space).
SPACE = 0.15  # em of the larger letter: the narrowest white that is a space between baselines
SHIFT = 0.1  # em of the smaller letter: baselines further apart than this are two baselines
STACK = 2.0  # em: a script stacked under another starts at most this far back under it
# An inline fraction's numerator and denominator touch along the line like a script stacked
# under another, but a bar is drawn between them: there the space PDFium adds stays, so the
# two never read as one word ("1ℏ", #202, D-575). Layout keeps a space between pieces of a
# line by the same measure (LayoutSettings.fraction_bar, fraction_reach).
# TeX keeps a fraction rule's thickness when it sets the fraction smaller: liu's 0.8 pt bar
# over 5 pt letters is 0.16 em, so the limit leaves room above that (#323).
FRACTION_BAR = 0.25  # em of the larger letter: a fraction bar is at most this thick ...
FRACTION_REACH = 0.6  # em: ... with numerator and denominator at most this far from it
# A spacing accent drawn as a glyph of its own over its letter, but stored apart from it (after
# the word, or a few words on), jumps back along the line and so comes out as a line holding
# only the accent (Chi p6 "Marasovic," with its acute apart, #125). It goes onto the letter
# it stands over. An accent stored in reading order inside a line stays as stored: the text
# step of #65 joins a TeX accent onto its letter as a marked edit and leaves a hat in maths
# alone (D-835).
ACCENT_LINES = 8  # lines stored before and after a lone accent searched for its letter
ACCENT_REACH = 0.5  # em: an accent stands at most this far above or below its letter's line
# Each spacing accent's combining form: textprep has its own (`characters`), which extraction
# cannot import.
_COMBINING = {
    "\u00b4": "\u0301",  # acute
    "`": "\u0300",  # grave
    "\u02c7": "\u030c",  # caron
    "\u02c6": "\u0302",  # circumflex
    "\u02dc": "\u0303",  # tilde
    "\u00a8": "\u0308",  # diaeresis
    "\u00af": "\u0304",  # macron
    "\u02d8": "\u0306",  # breve
    "\u02d9": "\u0307",  # dot above
    "\u00b8": "\u0327",  # cedilla
    "\u02db": "\u0328",  # ogonek
    "\u02da": "\u030a",  # ring
    "\u02dd": "\u030b",  # double acute
}
SAME_LINE = 0.3  # a character overlapping the line by this share of its height continues it
BOLD_WEIGHT = 600  # a font weight from this value on is bold
_ITALIC_FLAG = 1 << 6  # PDF font descriptor flag "Italic"
_FORCE_BOLD_FLAG = 1 << 18
# "Medi" is URW's bold cut (NimbusRomNo9L-Medi); "-Medium" (weight 500) is not bold.
# CM-Super and EC fonts (the T1 Computer Modern, e.g. SFBX1095) name their cut before the
# design size. Bold cuts: bx, bl, bi, xc, oc, rb, bm, sx, so; italic or slanted cuts: sl, ti,
# ci, sc, bl, bi, oc, si, so, it, st, vi (from the cm-super AFM files: Weight Bold, or an
# ItalicAngle other than 0). Upright italic (ui) and the other cuts stay plain.
_TEX_CUT = r"(?:^|\+)(?:sf|ec)"
_BOLD_NAME = re.compile(
    rf"bold|black|heavy|demi|medi(?!um)|cm\w*bx|{_TEX_CUT}(?:bx|bl|bi|xc|oc|rb|bm|sx|so)\d{{4}}",
    re.IGNORECASE,
)
# A cut named regular, as "LMMono10-Regular" or URW's "NimbusSanL-Regu", is not bold by its
# weight: PDFium's weight is the stem width's (StemV), and a typewriter font's stems are wide
# (Typst gives Latin Modern Mono a StemV of 175, weight 840, #1698).
_REGULAR_NAME = re.compile(r"regular|-regu", re.IGNORECASE)
_ITALIC_NAME = re.compile(
    rf"ital|oblique|cmti|cmbxti|cmsl|cmmi|{_TEX_CUT}(?:sl|ti|ci|sc|bl|bi|oc|si|so|it|st|vi)\d{{4}}",
    re.IGNORECASE,
)
# the "1)" number of an IEEE third-level heading, then its title (#798, #826)
_RUN_IN_HEADING = re.compile(r"\d{1,2}\) +\S")
_LINE_END_HYPHEN = 0x02  # how PDFium reports a hyphen printed at a line end
_SOFT_HYPHEN = "\u00ad"  # kept as it is: joining words is a text step (TP-02)
_UNKNOWN = "\ufffd"  # a glyph PDFium can't map to Unicode: recorded, not dropped
_SUBSET = re.compile(r"^[A-Z]{6}\+")
_PDF_DATE = re.compile(r"^D:(\d{4})(\d{2})?(\d{2})?")
OUTLINE_DEPTH = 15  # bookmark levels read; deeper ones are left out (D-267)
# A stated page label longer than this is none: no printed label is (70 "M"s for a range that
# starts at 70000, or a whole sentence as a prefix), and every page may repeat it (#41).
# Reading labels stops at the first such label: see `read_pdf_labels`.
MAX_LABEL_CHARS = 64
LABEL_SECONDS = 10.0  # page labels never cost the file: past this, none is recorded (#41)
# Limits against hostile files, checked before the per-character work (D-394): a 2 KB file of
# shared page-tree nodes holds half a million pages, and a few KB of compressed text a million
# characters on one page, while the corpus's densest page holds under 6,000.
MAX_PAGES = 10_000
MAX_PAGE_CHARS = 100_000
MAX_CHARS = 10_000_000
# Drawings and pictures, counted as they are found (D-581): a 26 KB stream can hold a million
# rectangles, which a child reads within its memory and this process then has to take back.
# The corpus's busiest page holds 1,836 (a chart), its busiest paper 1,863. Each one costs
# this process about 1 KB: 500,000 took 497 MB, 50,000 take under 50 MB (#355).
MAX_PAGE_GRAPHICS = 10_000
MAX_GRAPHICS = 50_000
# The child process (#185, D-581): a read at MAX_CHARS needs about 200 MB, the corpus under 40.
MAX_MEMORY = 1024**3  # bytes
STEP_SECONDS = 60  # opening the file, each page, the outline; the densest page took 2 s
MAX_PDF_READERS = 2  # children alive at once; each may take MAX_MEMORY
_READERS = isolate.Readers(MAX_PDF_READERS)
HEADER_ZONE = 1024  # a PDF's %PDF- header stands within its first 1,024 bytes (PDF 32000-1)
# "12 0 obj": the start of an object. Anchored at the start of a digit run and possessive, so
# a long run of digits or white space costs one pass, not one per start (#188).
_OBJECT = re.compile(rb"(?<!\d)\d++\s++\d++\s++obj\b")
# Permission bits of the /P entry (PDF 32000-1, table 22), counted from 1 as the standard does
_COPY = 1 << 4  # bit 5: copy or extract text
_ACCESSIBILITY = 1 << 9  # bit 10: extract text for accessibility (revision 3 on)


def extract_pdf(
    path: Path,
    *,
    pages: Callable[[int, int], None] | None = None,
    cancel: threading.Event | None = None,
) -> Content:
    """Read the PDF at `path` into `Content` in a child process with the limits above;
    raise ExtractionError if it can't be read.

    `pages(number, total)` is called as the child starts each page, counted from 1 (#343).
    Once `cancel` is set, the child is ended and ReadCancelled raised (#344)."""
    on_step = None if pages is None else _page_steps(pages)
    result = _isolated(_read_file, str(path), on_step=on_step, cancel=cancel)
    if isinstance(result, isolate.Stopped):
        if result.reason == "cancelled":
            raise ReadCancelled(f"{path.name}: the read was cancelled")
        raise _stopped(path.name, result)
    if not isinstance(result, Content):  # the child's result crosses the pipe untyped
        raise ExtractionError(f"{path.name}: cannot be read: its PDF reader returned no content")
    return _with_stated_labels(path, result, cancel)


def _with_stated_labels(path: Path, content: Content, cancel: threading.Event | None) -> Content:
    """The content with each page's stated label (#41), read in a child of its own: a child
    that crashes, runs out of time or memory, or reads another file than the content's (the
    file changed in between) gives no labels, and the content stays as read."""
    try:
        result = _isolated(
            _labels_of_file, str(path), cancel=cancel, extra=(content.source.sha256,)
        )
    except ReadCancelled:
        raise
    # no child could start, or the child raised (isolate.run raises it again here): the
    # labels are never worth failing the file for
    except Exception:
        return content
    if isinstance(result, isolate.Stopped) and result.reason == "cancelled":
        raise ReadCancelled(f"{path.name}: the read was cancelled")
    pages = content.pages
    if (
        not isinstance(result, tuple)
        or len(result) != len(pages)
        or not all(isinstance(label, str) for label in result)
        or not any(result)
    ):
        return content
    labelled = tuple(
        replace(page, stated_label=label) for page, label in zip(pages, result, strict=True)
    )
    return replace(content, pages=labelled)


def _labels_of_file(path_text: str, limits: dict[str, int], sha256: str) -> tuple[str, ...]:
    """The child's work for `_with_stated_labels`: no labels for a file other than the one
    the content was read from. A trap in PDFium ends this child without a crash report
    (#1442): only here, so a crash while reading the content is still seen."""
    globals().update(limits)
    isolate.leave_on_trap()
    try:
        data = Path(path_text).read_bytes()
    except OSError:
        return ()
    if hashlib.sha256(data).hexdigest() != sha256:
        return ()
    return read_pdf_labels(data)


_PAGE_STEP = re.compile(r"page (\d+) of (\d+)")


def _page_steps(pages: Callable[[int, int], None]) -> Callable[[str], None]:
    """A step handler that hands each "page N of M" on to `pages`; other steps are not
    pages."""

    def on_step(step: str) -> None:
        if found := _PAGE_STEP.fullmatch(step):
            pages(int(found[1]), int(found[2]))

    return on_step


def _isolated(
    target: object,
    path: str,
    *,
    on_step: Callable[[str], None] | None = None,
    cancel: threading.Event | None = None,
    extra: tuple[object, ...] = (),
) -> object:
    try:
        return isolate.run(
            target,  # type: ignore[arg-type]
            (path, {name: globals()[name] for name in _LIMITS}, *extra),
            memory=MAX_MEMORY,
            step_seconds=STEP_SECONDS,
            readers=_READERS,
            on_step=on_step,
            cancel=cancel,
        )
    except isolate.NotStarted as error:  # D-581: no reading without a child
        name = Path(path).name
        raise ExtractionError(
            f"{name}: cannot be read: sci2audio could not start its PDF reader ({error})"
        ) from error


# The limits in force in this process hold in the child too (a test lowers them here).
_LIMITS = (
    "MAX_PAGES",
    "MAX_PAGE_CHARS",
    "MAX_CHARS",
    "MAX_PAGE_GRAPHICS",
    "MAX_GRAPHICS",
    "MAX_DRAWN_GLYPHS",
    "OUTLINE_DEPTH",
    "LABEL_SECONDS",
    "COVER_SIZE",
    "REGION_SIDE",
    "REGION_PIXELS",
)


def _read_file(path: str, limits: dict[str, int]) -> Content:
    """The child's work for `extract_pdf`."""
    globals().update(limits)
    file = Path(path)
    try:
        data = file.read_bytes()
    except OSError as error:
        raise ExtractionError(f"{file.name}: cannot be opened ({error.strerror})") from error
    return read_pdf(data, file.name)


def _stopped(name: str, stopped: isolate.Stopped) -> ExtractionError:
    if stopped.step == "starting":  # not the file's doing: the reader never began to read it
        why = (
            f"it did not start within {isolate.START_SECONDS:g} seconds"
            if stopped.reason == "time"
            else "it ended while starting"
        )
        return ExtractionError(
            f"{name}: cannot be read: sci2audio could not start its PDF reader ({why})"
        )
    if stopped.reason == "memory":
        size = (
            f"{MAX_MEMORY / 1024**3:g} GB"
            if MAX_MEMORY >= 1024**3
            else f"{MAX_MEMORY // 1024**2} MB"
        )
        return _too_large(name, f"reading it needs more than {size} of memory")
    if stopped.reason == "time":
        if stopped.step == "opening":
            what = "opening it"
        elif stopped.step == "outline":
            what = "reading its outline"
        else:  # "page 7 of 400" reads "reading page 7"
            what = f"reading {stopped.step.split(' of ')[0]}"
        return _too_large(name, f"{what} took more than {STEP_SECONDS:g} seconds")
    return ExtractionError(f"{name}: the PDF is damaged (the PDF reader stopped unexpectedly)")


def read_pdf(data: bytes, name: str) -> Content:
    """Read PDF bytes into `Content` in this process, without the child's limits;
    `name` is the bare file name the source keeps."""
    if not data:
        raise ExtractionError(f"{name}: the file is empty")
    source = Source(name, SourceFormat.PDF, sha256=hashlib.sha256(data).hexdigest())
    with _PDFIUM:
        try:
            document = pdfium.PdfDocument(data)
        except pdfium.PdfiumError as error:
            raise ExtractionError(_load_message(name, data, error)) from error
        try:
            _check(document, name, data)
            sourceless = _Sourceless()
            pages = _pages(document, name, sourceless)
            if sourceless.usage:
                pages = _with_letters(document, pages, sourceless)
            isolate.report("outline")
            metadata = _metadata(document)
            outline = _outline(document, len(pages))
        except pdfium.PdfiumError as error:
            raise ExtractionError(f"{name}: the PDF is damaged ({error})") from error
        finally:
            document.close()
    if not any(page.lines for page in pages):
        raise ExtractionError(
            f"{name}: the PDF holds no text; a scanned PDF needs text recognition,"
            " which sci2audio can't do yet"
        )  # D-393
    return Content(source=source, pages=pages, metadata=metadata, outline=outline)


def _check(document: pdfium.PdfDocument, name: str, data: bytes) -> None:
    """Refuse, before reading any page, a file cut short (D-395), one whose owner forbids
    reading its text out (D-396), and one without pages or with too many (D-394)."""
    if _cut_short(data, bool(raw.FPDF_DocumentHasValidCrossReferenceTable(document.raw))):
        raise ExtractionError(_CUT_SHORT.format(name=name))
    if _forbids_reading(document):
        raise ExtractionError(
            f"{name}: the PDF's owner does not allow its text to be read out;"
            " ask for a copy without this restriction"
        )
    count = len(document)
    if count == 0:
        raise ExtractionError(f"{name}: the PDF has no pages")
    if count > MAX_PAGES:
        raise _too_large(name, f"more than {MAX_PAGES:,} pages")


_CUT_SHORT = "{name}: the PDF is cut short (an unfinished download?); download it again"


def _cut_short(data: bytes, xref_valid: bool) -> bool:
    """True if the file starts like a PDF but its end is missing (D-395, as applied in
    #188): object data follows its last %%EOF, so the cut fell
    inside a later section (an incremental update, the rest of a linearized file); or it
    has no %%EOF at all and PDFium had to rebuild the cross-reference table or couldn't
    open the file. PDFium reads a cut file as far as it can, and the rest is lost without
    a word. A file without %%EOF whose table PDFium found valid ends where its startxref
    says; at most the marker is missing. So does one whose object data after its last
    %%EOF runs to a closing `startxref <number>` (#2104): a linearized file that lost only
    its final marker, whose last %%EOF is then the one after its first-page section. Bytes
    after a whole file's last %%EOF that hold no object (zeros, a web page) are no cut.
    One search from the last %%EOF on, linear in what follows it; nothing walks the
    objects."""
    if b"%PDF-" not in data[:HEADER_ZONE]:
        return False
    end = data.rfind(b"%%EOF")
    if end < 0:
        return not xref_valid
    if _OBJECT.search(data, end) is None:
        return False
    return not (xref_valid and _ends_in_startxref(data))


def _ends_in_startxref(data: bytes) -> bool:
    """True if the file's last word is a number after the keyword startxref, white space
    between them and after the number allowed. Stripping, not a pattern anchored at the
    end, keeps it linear on a long run of digits or spaces."""
    tail = data.rstrip()
    before_number = tail.rstrip(b"0123456789")
    if len(before_number) == len(tail):
        return False
    keyword = before_number.rstrip()
    return len(keyword) < len(before_number) and keyword.endswith(b"startxref")


def _forbids_reading(document: pdfium.PdfDocument) -> bool:
    """True if the owner password's permissions forbid both copying the text and
    extracting it for accessibility. Revision 2 has no accessibility bit: there copying
    decides both (PDF 32000-1, table 22)."""
    revision = raw.FPDF_GetSecurityHandlerRevision(document.raw)
    if revision < 2:  # -1: the file is not encrypted
        return False
    permissions = raw.FPDF_GetDocPermissions(document.raw) & 0xFFFFFFFF
    copy = bool(permissions & _COPY)
    accessibility = bool(permissions & _ACCESSIBILITY) if revision >= 3 else copy
    return not copy and not accessibility


def _too_large(name: str, detail: str) -> ExtractionError:
    return ExtractionError(f"{name}: the PDF is too large or damaged ({detail})")


COVER_SIZE = 1400  # pixels on the longer side of a PDF's cover (D-313)


def extract_pdf_cover(path: Path) -> Cover | None:
    """The PDF's first page as a PNG, `COVER_SIZE` pixels on its longer side, rendered in a
    child process with the limits of `extract_pdf`; None if the file can't be read or
    rendered, or the child is stopped (a missing cover never stops a job)."""
    try:
        result = _isolated(_cover_of_file, str(path))
    except ExtractionError:
        return None
    return result if isinstance(result, Cover) else None


def _cover_of_file(path_text: str, limits: dict[str, int]) -> Cover | None:
    """The child's work for `extract_pdf_cover`."""
    globals().update(limits)
    path = Path(path_text)
    try:
        data = path.read_bytes()
    except OSError:
        return None
    with _PDFIUM:
        try:
            document = pdfium.PdfDocument(data)
        except pdfium.PdfiumError:
            return None
        try:
            if len(document) == 0:
                return None
            page = document[0]
            try:
                width, height = page.get_size()
                if not (math.isfinite(width) and math.isfinite(height)) or min(width, height) <= 0:
                    return None
                bitmap = page.render(scale=COVER_SIZE / max(width, height), rev_byteorder=True)
                try:
                    if bitmap.n_channels != 3:
                        return None
                    pixels = bytes(
                        ctypes.cast(
                            bitmap.buffer,
                            ctypes.POINTER(ctypes.c_ubyte * (bitmap.stride * bitmap.height)),
                        ).contents
                    )
                    image = png(bitmap.width, bitmap.height, pixels, bitmap.stride)
                finally:
                    bitmap.close()
            finally:
                page.close()
        except (pdfium.PdfiumError, ValueError):
            return None
        finally:
            document.close()
    return Cover(image, "image/png")


# ---- regions of a page, for the player (#293) -----------------------------------------
REGION_SCALE = 3.0  # pixels a point (216 dpi): a formula's small type stays sharp
REGION_SIDE = 2_000  # pixels on a region image's longer side, at most ...
REGION_PIXELS = 4_000_000  # ... and in all


@dataclass(frozen=True)
class Region:
    """A part of a page to render: the page's number (from 1) and a box in points from the
    top left of the page as shown, as `Content` places its items, at `scale` pixels a point.
    The part of the box outside the page is left out."""

    page: int
    box: Box
    scale: float = REGION_SCALE


def region_scale(box: Box, scale: float) -> float:
    """`scale`, lowered so the box's image has at most `REGION_SIDE` pixels on its longer
    side and `REGION_PIXELS` in all."""
    width, height = box.x1 - box.x0, box.y1 - box.y0
    if width <= 0 or height <= 0 or not math.isfinite(scale) or scale <= 0:
        return 0.0
    scale = min(scale, REGION_SIDE / max(width, height))
    return min(scale, math.sqrt(REGION_PIXELS / (width * height)))


def extract_pdf_regions(path: Path, regions: list[Region]) -> list[bytes | None]:
    """Each region of the PDF at `path` as a PNG, rendered in a child process with the
    limits of `extract_pdf` (one step a region); None for a region that is not on its page
    or can't be rendered, and for all of them if the file can't be read or the child is
    stopped (a missing image never stops anything)."""
    if not regions:
        return []
    try:
        result = _isolated(_regions_of_file, str(path), extra=(list(regions),))
    except ExtractionError:
        return [None] * len(regions)
    if not isinstance(result, list) or len(result) != len(regions):
        return [None] * len(regions)
    return [image if isinstance(image, bytes) else None for image in result]


def _regions_of_file(
    path_text: str, limits: dict[str, int], regions: list[Region]
) -> list[bytes | None]:
    """The child's work for `extract_pdf_regions`."""
    globals().update(limits)
    try:
        data = Path(path_text).read_bytes()
    except OSError:
        return [None] * len(regions)
    found: list[bytes | None] = []
    with _PDFIUM:
        try:
            document = pdfium.PdfDocument(data)
        except pdfium.PdfiumError:
            return [None] * len(regions)
        try:
            for number, region in enumerate(regions, 1):
                isolate.report(f"region {number} of {len(regions)}")
                found.append(_region(document, region))
        finally:
            document.close()
    return found


def _region(document: pdfium.PdfDocument, region: Region) -> bytes | None:
    if not 1 <= region.page <= len(document):
        return None
    try:
        page = document[region.page - 1]
    except pdfium.PdfiumError:
        return None
    try:
        width, height = page.get_size()  # as shown: PDFium turns the page by its /Rotate
        if not (math.isfinite(width) and math.isfinite(height)) or min(width, height) <= 0:
            return None
        box = region.box
        x0, y0 = max(box.x0, 0.0), max(box.y0, 0.0)
        x1, y1 = min(box.x1, width), min(box.y1, height)
        if x1 - x0 < 1 or y1 - y0 < 1:  # off the page, or less than a point
            return None
        scale = region_scale(Box(x0, y0, x1, y1), region.scale)
        if scale <= 0:
            return None
        # pypdfium2 leaves `scale` unannotated, so its default 1 reads as int; it takes a float
        bitmap = page.render(
            scale=scale,  # pyright: ignore[reportArgumentType]
            crop=(x0, height - y1, width - x1, y0),
            rev_byteorder=True,
        )
        try:
            if bitmap.n_channels != 3:
                return None
            pixels = bytes(
                ctypes.cast(
                    bitmap.buffer,
                    ctypes.POINTER(ctypes.c_ubyte * (bitmap.stride * bitmap.height)),
                ).contents
            )
            return png(bitmap.width, bitmap.height, pixels, bitmap.stride)
        finally:
            bitmap.close()
    except (pdfium.PdfiumError, ValueError):
        return None
    finally:
        page.close()


def _load_message(name: str, data: bytes, error: pdfium.PdfiumError) -> str:
    # PDFium's error code can be left over from an earlier file (it isn't reset on every
    # failure), so a password or a protection is only blamed when the file really is
    # encrypted.
    encrypted = b"/Encrypt" in data
    if encrypted and error.err_code == raw.FPDF_ERR_PASSWORD:
        return f"{name}: the PDF is password-protected; remove the password and try again"
    if encrypted and error.err_code == raw.FPDF_ERR_SECURITY:  # D-397
        return (
            f"{name}: the PDF is protected by DRM or a certificate;"
            " sci2audio can read only PDFs without it"
        )
    if _cut_short(data, xref_valid=False):  # D-395
        return _CUT_SHORT.format(name=name)
    return f"{name}: not a PDF, or the file is damaged"


def _metadata(document: pdfium.PdfDocument) -> Metadata:
    info = document.get_metadata_dict(skip_empty=True)
    # The Author entry is kept whole: files separate names with ";", "," or "and", and
    # "Last, First" makes any split a guess.
    author = info.get("Author", "").strip()
    date = ""
    if found := _PDF_DATE.match(info.get("CreationDate", "")):
        date = "-".join(part for part in found.groups() if part)
    return Metadata(
        title=info.get("Title", "").strip(),
        authors=(author,) if author else (),
        date=date,
        language=_language(document),
        creator=info.get("Creator", "").strip(),
        producer=info.get("Producer", "").strip(),
    )


def _outline(document: pdfium.PdfDocument, pages: int) -> tuple[OutlineEntry, ...]:
    """The bookmarks in the file's order, titles as stored (D-266). A damaged outline gives
    what could be read and never fails the file (D-268): pypdfium2 stops at a bookmark that
    points back at an earlier one, and levels below `OUTLINE_DEPTH` are left out (D-267)."""
    return tuple(
        OutlineEntry(_title(bookmark.raw), bookmark.level + 1, _target(bookmark, pages))
        for bookmark in document.get_toc(max_depth=OUTLINE_DEPTH)
    )


def read_pdf_labels(data: bytes) -> tuple[str, ...]:
    """The label the file's page-label table states for each page (#41), as PDFium reads the
    table, in this process: the child's work for `extract_pdf`, never part of `read_pdf`.
    Empty for a file PDFium can't open or with more than `MAX_PAGES` pages; "" for each page
    when the file states no label. PDFium gives a page no range covers its position ("3"),
    as a viewer shows it, and an unknown numbering style or a numeral below 1 no number. A
    code PDFium can't decode becomes U+FFFD.

    Reading stops at the first label longer than `MAX_LABEL_CHARS`: that page and every
    later one get none. This keeps PDFium from the page whose letters label would pass
    INT_MAX, where it aborts: PDFium sets ceil(n / 26) mod 1000 letters for number n, and a
    range reaches INT_MAX within `MAX_PAGES` pages only if it starts at a number over
    INT_MAX - 10,000, whose label has 141 to 525 letters. Past `LABEL_SECONDS` no page gets
    a label: the time is checked between pages, and one call walks the table for one page,
    at most its every range (100,000 ranges on 10,000 pages: 1 ms a page). A crash this
    can't foresee (a letters range from a negative start, where PDFium traps) ends the
    child, which leaves by itself (`isolate.leave_on_trap`): no labels."""
    with _PDFIUM:
        try:
            document = pdfium.PdfDocument(data)
        except pdfium.PdfiumError:
            return ()
        try:
            count = len(document)
            if count > MAX_PAGES:
                return ()
            isolate.report("page labels")
            deadline = time.monotonic() + LABEL_SECONDS
            labels: list[str] = []
            for index in range(count):
                if time.monotonic() >= deadline:
                    return ("",) * count
                label = _stated_label(document, index)
                if label is None:
                    break
                labels.append(label)
            return (*labels, *[""] * (count - len(labels)))
        finally:
            document.close()


def _stated_label(document: pdfium.PdfDocument, index: int) -> str | None:
    """The page's stated label, "" if none, or None if it is longer than `MAX_LABEL_CHARS`."""
    size = raw.FPDF_GetPageLabel(document.raw, index, None, 0)
    if size > 2 * (MAX_LABEL_CHARS + 1):  # in UTF-16, with the terminating zero
        return None
    if size <= 2:
        return ""
    buffer = ctypes.create_string_buffer(size)
    raw.FPDF_GetPageLabel(document.raw, index, buffer, size)
    return buffer.raw[: size - 2].decode("utf-16-le", errors="replace")


def _title(bookmark: object) -> str:
    """The bookmark's title as stored, as PDFium reads it: PDFium turns a control character
    (a line break, a zero byte) into a space; nothing is stripped or dropped. A code PDFium
    can't decode becomes U+FFFD."""
    size = raw.FPDFBookmark_GetTitle(bookmark, None, 0)
    if size <= 2:  # nothing but the terminating zero
        return ""
    buffer = ctypes.create_string_buffer(size)
    raw.FPDFBookmark_GetTitle(bookmark, buffer, size)
    return buffer.raw[: size - 2].decode("utf-16-le", errors="replace")


def _target(bookmark: pdfium.PdfBookmark, pages: int) -> int | None:
    """The number of the page the bookmark points at, or None. PDFium follows a GoTo action
    as well as a destination; a URI or launch action, or a page the file lacks, give None."""
    dest = bookmark.get_dest()
    if dest is None:
        return None
    index = dest.get_index()
    return index + 1 if index is not None and 0 <= index < pages else None


def _language(document: pdfium.PdfDocument) -> str:
    size = raw.FPDFCatalog_GetLanguage(document.raw, None, 0)
    if size <= 2:  # nothing but the terminating zero
        return ""
    buffer = ctypes.create_string_buffer(size)
    raw.FPDFCatalog_GetLanguage(
        document.raw, ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ushort)), size
    )
    return stated_language(buffer.raw[: size - 2].decode("utf-16-le", errors="replace"))


def _pages(document: pdfium.PdfDocument, name: str, sourceless: _Sourceless) -> tuple[Page, ...]:
    """Every page in order. A page PDFium can't load fails the whole file, named (D-398):
    reading on would lose its text without a word. PDFium counts each page's characters
    before any of ours are made, so the limits cost nothing on a real file (D-394). The
    fonts with no Unicode source are noted in `sourceless` (#618)."""
    pages: list[Page] = []
    total = 0
    graphics = 0  # drawings and pictures so far
    page_count = len(document)
    for index in range(page_count):
        number = index + 1
        isolate.report(f"page {number} of {page_count}")
        try:
            page = document[index]
        except pdfium.PdfiumError as error:
            raise ExtractionError(
                f"{name}: the PDF is damaged (page {number} cannot be read)"
            ) from error
        try:
            width, height = page.get_size()
            frame = _Frame.of(page)
            textpage = page.get_textpage()
            try:
                count = textpage.count_chars()
                if count > MAX_PAGE_CHARS:
                    detail = f"page {number} holds more than {MAX_PAGE_CHARS:,} characters"
                    raise _too_large(name, detail)
                total += max(count, 0)
                if total > MAX_CHARS:
                    raise _too_large(name, f"more than {MAX_CHARS:,} characters")
                pictures, drawings = _graphics(page, frame, number, name, graphics)
                graphics += len(pictures) + len(drawings)
                sourceless.start(number)
                lines, unmapped, _ = _lines(textpage, frame, number, _Bars.of(drawings), sourceless)
            finally:
                textpage.close()
        finally:
            page.close()
        pages.append(
            Page(number, lines, pictures, drawings, width=width, height=height, unmapped=unmapped)
        )
    return tuple(pages)


LETTER_ROUNDS = 2  # reads again with recognised letters, at most: a page is read 3 times


def _with_letters(
    document: pdfium.PdfDocument, pages: tuple[Page, ...], sourceless: _Sourceless
) -> tuple[Page, ...]:
    """The pages, with the letters of the fonts with no Unicode source that `letters`
    recognises from their glyph shapes (#618, D-789): the pages holding such fonts are read
    again with the letters. A font any of whose pages is then still unreadable
    (`legibility`) is refused, and the pages of the fonts left are read again without it.
    Refusing one font can make a page that held it fail and refuse the next, so after
    `LETTER_ROUNDS` reads in which a page failed every font left is refused: no page is
    read more than that many times again. A refused font's pages keep the first read
    (AC-442.6)."""
    isolate.report("letters")
    found = sourceless.recognised()
    for _ in range(LETTER_ROUNDS):
        if not found:
            break
        numbers = sorted({n for key in found for n in sourceless.pages[key]})
        again = {n: _read_again(document, pages[n - 1], found, sourceless) for n in numbers}
        failing = {n for n, page in again.items() if measure(page).unreadable}
        if not failing:
            return tuple(again.get(page.number, page) for page in pages)
        found = {key: v for key, v in found.items() if not sourceless.pages[key] & failing}
    return pages


def _read_again(
    document: pdfium.PdfDocument,
    first: Page,
    found: dict[bytes, dict[int, str]],
    sourceless: _Sourceless,
) -> Page:
    """The page's text read again with the recognised letters of `found`'s fonts; its
    pictures and drawings as the first read found them."""
    isolate.report(f"letters on page {first.number} of {len(document)}")
    page = document[first.number - 1]
    try:
        frame = _Frame.of(page)
        textpage = page.get_textpage()
        try:
            again = sourceless.reading(found)
            lines, unmapped, recovered = _lines(
                textpage, frame, first.number, _Bars.of(first.drawings), again
            )
        finally:
            textpage.close()
    finally:
        page.close()
    return replace(first, lines=lines, unmapped=unmapped, recovered=recovered)


@dataclass(frozen=True)
class _Frame:
    """The page as printed: its crop box, where PDFium shows and measures the page, and our
    positions are taken from its top left corner (#458). A crop box need not start at the
    file's origin: a page cut from a larger sheet (a journal page set on A4, one page of a
    spread) keeps the sheet's coordinates, and positions taken from the sheet's corner are
    all shifted. What the sheet prints outside the crop box is cut off, so not read; text
    outside the sheet itself is kept, as it always was. The sheet is the media box, also
    where the page takes it from the page tree (#543).

    A page with /Rotate is shown turned clockwise by that much, and PDFium measures it as
    shown, while the file places everything on the unturned page: every point is turned
    the same way, so positions are those of the page as shown (#537)."""

    left: float
    top: float
    width: float  # as shown: crop box height and width swapped on a page turned 90 or 270
    height: float
    sheet: tuple[float, float, float, float] | None = None  # x0, y0, x1, y1 in page points
    turn: int = 0  # the page's /Rotate in degrees, clockwise: 0, 90, 180 or 270

    @classmethod
    def of(cls, page: pdfium.PdfPage) -> _Frame:
        left, bottom, right, top = page.get_bbox()
        turn = page.get_rotation() % 360
        wide, high = right - left, top - bottom
        frame = cls(left, top, *((high, wide) if turn in (90, 270) else (wide, high)), turn=turn)
        media = _media_box(page, (left, bottom, right, top))
        x0, y0 = frame.point(media[0], media[3])
        x1, y1 = frame.point(media[2], media[1])
        sheet = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        if not all(map(math.isfinite, sheet)) or sheet == (0.0, 0.0, frame.width, frame.height):
            return frame
        return cls(frame.left, frame.top, frame.width, frame.height, sheet, turn)

    def point(self, x: float, y: float) -> tuple[float, float]:
        """A point of the file (y upwards) in page points from the top left (y downwards),
        on the page as shown."""
        u, v = x - self.left, self.top - y  # on the unturned page
        if self.turn == 90:
            return self.width - v, u
        if self.turn == 180:
            return self.width - u, self.height - v
        if self.turn == 270:
            return v, self.height - u
        return u, v

    def angle(self, angle: float) -> float:
        """A character's angle on the unturned page as the page shows it, in [0, 2π)."""
        turned = math.fmod(angle + math.radians(self.turn), math.tau)
        return 0.0 if math.tau - turned < 1e-6 else turned

    def shows(self, x0: float, y0: float, x1: float, y1: float) -> bool:
        """False for a box the crop box cuts off: wholly outside it, on the sheet."""
        if x1 >= 0 and y1 >= 0 and x0 <= self.width and y0 <= self.height:
            return True
        if self.sheet is None:
            return True
        x, y = (x0 + x1) / 2, (y0 + y1) / 2
        return not (self.sheet[0] <= x <= self.sheet[2] and self.sheet[1] <= y <= self.sheet[3])


_UNBOUNDED = 1e9  # points: a crop box wider than any media box


def _media_box(
    page: pdfium.PdfPage, crop: tuple[float, float, float, float]
) -> tuple[float, float, float, float]:
    """The page's media box as PDFium uses it: its own, else the one it inherits from the
    page tree, else PDFium's default (US Letter). `FPDFPage_GetMediaBox` reads only the
    page's own entry (crbug.com/pdfium/1786), but the bounding box PDFium gives is the crop
    box cut to the inherited media box: with the crop box opened wide for one call, it is
    the media box. The crop box is set back to `crop` (the crop box as PDFium used it) before
    any text is read; the file is never saved."""
    raw.FPDFPage_SetCropBox(page.raw, -_UNBOUNDED, -_UNBOUNDED, _UNBOUNDED, _UNBOUNDED)
    try:
        return page.get_bbox()
    finally:
        raw.FPDFPage_SetCropBox(page.raw, *crop)


@dataclass
class _Char:
    text: str
    style: tuple[str, float, bool, bool]  # font, size, bold, italic
    box: tuple[float, float, float, float]  # x0, y0, x1, y1 in page points, y downwards
    angle: float
    u0: float  # extent along the line, in the text's own direction
    u1: float
    v0: float  # extent across the line
    v1: float
    base: float = math.nan  # where the baseline stands across the line (nan if unknown)
    unmapped: bool = False  # from a font with no Unicode source (#442)
    recovered: bool = False  # its letter recognised from the glyph's shape (#618)


# what stands between two characters: a space the file holds, or one PDFium added itself
_SPACE, _GENERATED = "space", "generated"
_HIGH_SURROGATES, _LOW_SURROGATES = (0xD800, 0xDBFF), (0xDC00, 0xDFFF)  # UTF-16 code units
_SPACE_CODE = 0x20  # PDFium gives two or more characters on it in a row as one (#2075)


@dataclass
class _Line:
    chars: list[_Char] = field(default_factory=list)
    spaces: set[int] = field(default_factory=set)  # a space goes before chars[i]
    top: float = math.inf  # extent across the line so far
    bottom: float = -math.inf
    # where the letters of the line before end, when this line starts back under them as a
    # script stacked under another ("0" under "1st" in J with 1st over 0)
    before: float = -math.inf
    bars: _Bars = field(default_factory=lambda: _Bars())  # the page's possible fraction bars

    def accepts(self, char: _Char) -> bool:
        last = self.chars[-1]
        turn = abs(char.angle - last.angle)  # around the circle: 0.003 and 6.280 are close
        if min(turn, math.tau - turn) > 0.01:
            return False
        size = max(last.style[1], char.style[1], 1.0)
        if char.u0 < last.u0 - 0.5 * size or char.u0 - last.u1 > LINE_GAP * size:
            return False  # back to the start of a line, or a wide gap: a new line
        overlap = min(self.bottom, char.v1) - max(self.top, char.v0)
        return overlap >= SAME_LINE * min(self.bottom - self.top, char.v1 - char.v0)

    def add(self, char: _Char, space: str | None) -> None:
        """Add the character; `space` is what stood before it in the file, if anything."""
        if self.chars and (space == _SPACE or (space == _GENERATED and self._white(char))):
            self.spaces.add(len(self.chars))
        self.chars.append(char)
        self.top, self.bottom = min(self.top, char.v0), max(self.bottom, char.v1)

    def _white(self, char: _Char) -> bool:
        """True if white as wide as a space stands before the char (for a space PDFium
        added): the letters don't touch, and across a change of baseline the white from
        where the letters so far end is at least `SPACE` em."""
        last = self.chars[-1]
        small = min(last.style[1], char.style[1]) or 1.0
        shifted = abs(char.base - last.base) > SHIFT * small
        if char.u0 - last.u1 <= 0:
            # letters that touch get no space, except a digit under a digit (a fraction 1/2
            # set as 1 over 2), which would read as one number, "12" (#128),
            # and a denominator under its numerator's bar ("1ℏ" for 1 over ℏ, #202)
            digits = last.text.isdigit() and char.text.isdigit()
            return shifted and (digits or self._across_bar(last, char))
        if not shifted:
            return True
        reach = max(last.u1, self.before)
        return char.u0 - reach >= SPACE * max(last.style[1], char.style[1], 1.0)

    def _across_bar(self, last: _Char, char: _Char) -> bool:
        """True if a fraction bar is drawn between the last char and the char under it."""
        size = max(last.style[1], char.style[1], 1.0)
        top = (last.box[1] + last.box[3]) / 2
        bottom = (char.box[1] + char.box[3]) / 2
        return any(
            _fraction_bar(bar, last.box, char.box, size) for bar in self.bars.between(top, bottom)
        )

    def stacks(self, char: _Char) -> bool:
        """True if the char starts back under the end of this line's letters and beside
        them, as a subscript stored after the superscript above it: at most `STACK` em back,
        and after the line's first letter, so the next printed line of a paragraph, whose
        loose boxes may overlap this one's, is no script (#128)."""
        reach = max(c.u1 for c in self.chars)
        size = max(self.chars[-1].style[1], char.style[1], 1.0)
        overlap = min(self.bottom, char.v1) - max(self.top, char.v0)
        back = reach - char.u0
        return self.chars[0].u0 < char.u0 and 0 < back <= STACK * size and overlap > 0


@dataclass(frozen=True)
class _Bars:
    """A page's drawings that could be fraction bars (wider than thick), as (x0, y0, x1, y1)
    sorted by their top, so a check looks only at those between two letters' middles: a
    page of a million drawings costs no more per letter (#185)."""

    boxes: tuple[tuple[float, float, float, float], ...] = ()
    tops: tuple[float, ...] = ()

    @staticmethod
    def of(drawings: Iterable[Drawing]) -> _Bars:
        boxes = sorted(
            ((d.box.x0, d.box.y0, d.box.x1, d.box.y1) for d in drawings),
            key=lambda box: box[1],
        )
        thin = tuple(b for b in boxes if b[2] - b[0] >= 3 * (b[3] - b[1]))
        return _Bars(thin, tuple(b[1] for b in thin))

    def between(self, top: float, bottom: float) -> tuple[tuple[float, float, float, float], ...]:
        """The bars whose top lies strictly between `top` and `bottom`."""
        return self.boxes[bisect_right(self.tops, top) : bisect_left(self.tops, bottom)]


def _fraction_bar(
    bar: tuple[float, float, float, float],
    upper: tuple[float, float, float, float],
    lower: tuple[float, float, float, float],
    size: float,
) -> bool:
    """True if the drawing is a fraction bar with `upper` over it and `lower` under it:
    at most `FRACTION_BAR` em thick and three times as wide, both boxes overlapping it
    across, their middles on either side of it and their edges within `FRACTION_REACH` em."""
    x0, y0, x1, y1 = bar
    thick = y1 - y0
    if thick > FRACTION_BAR * size or x1 - x0 < 3 * thick:
        return False
    if min(upper[2], x1) <= max(upper[0], x0) or min(lower[2], x1) <= max(lower[0], x0):
        return False
    if not (upper[1] + upper[3]) / 2 < y0 < y1 < (lower[1] + lower[3]) / 2:
        return False
    return y0 - upper[3] <= FRACTION_REACH * size and lower[1] - y1 <= FRACTION_REACH * size


def _lines(
    textpage: pdfium.PdfTextPage,
    frame: _Frame,
    number: int,
    bars: _Bars | None = None,
    sourceless: _Sourceless | None = None,
) -> tuple[tuple[TextLine, ...], int, int]:
    """The page's lines, how many of their characters come from a font with no Unicode
    source (#442), and how many of those were read as letters recognised from their shapes
    (#618)."""
    lines: list[_Line] = []
    space: str | None = None
    unmapped = recovered = 0
    for char in _chars(textpage, frame, sourceless or _Sourceless()):
        if isinstance(char, str):
            space = _SPACE if _SPACE in (space, char) else char
            continue
        if not (lines and lines[-1].accepts(char)):
            line = _Line(bars=bars or _Bars())
            if lines and lines[-1].stacks(char):
                line.before = max(c.u1 for c in lines[-1].chars)
            lines.append(line)
        lines[-1].add(char, space)
        unmapped += char.unmapped
        recovered += char.recovered
        space = None
    placed = _accents_onto_letters(lines)
    return (
        tuple(
            cut
            for i, line in enumerate(lines, 1)
            if i - 1 not in placed  # the page keeps its numbering: the accent's id goes missing
            for cut in _run_in(_text_line(line, f"p{number}-l{i}"))
        ),
        unmapped,
        recovered,
    )


def _run_in(line: TextLine) -> tuple[TextLine, ...]:
    """The line cut after a heading run into its paragraph ("1) Hardware: The board …",
    #826): a block holds whole lines, so layout can make the heading its own block only when
    extraction gives it its own line. The heading is the bold or italic runs that start the
    line up to one ending in a colon, and starts with a number of the "1)" heading kind
    (#798): other lead-ins ("DOI:", "Abstract:", "Figure 1:", "Q:") are labels and captions,
    not headings, and stay whole. Regular text must come right after. The heading keeps the
    line's id, the rest gets it with "b" added."""
    runs = line.runs
    for end, run in enumerate(runs[:-1], 1):
        if not (run.bold or run.italic):
            return (line,)
        if run.text.rstrip().endswith(":"):
            after = runs[end]
            heading = "".join(r.text for r in runs[:end]).rstrip()[:-1]
            if after.bold or after.italic or not _RUN_IN_HEADING.match(heading):
                return (line,)
            rest = (replace(after, text=after.text.lstrip()), *runs[end + 1 :])
            if not rest[0].text:
                return (line,)
            return _cut(line.id, runs[:end]), _cut(f"{line.id}b", rest)
    return (line,)


def _cut(line_id: str, runs: tuple[TextRun, ...]) -> TextLine:
    return TextLine(line_id, runs, _union([run.box for run in runs if run.box]))


def _accents_onto_letters(lines: list[_Line]) -> set[int]:
    """Each line that holds only spacing accents (one, or two stacked over one letter) is
    put onto the letters they stand over in the `ACCENT_LINES` lines stored before or after
    it (#125): for each accent, of the letters under it, the one overlapping it most across,
    so not a letter of the line under the accent's own, whose loose box may touch it (Chi p6
    "Doug" under "Marasovic,"); the nearest line stored wins a tie. A line is placed only if
    each of its accents finds a letter, so none is lost. The indexes of the lines placed."""
    placed: set[int] = set()
    for i, line in enumerate(lines):
        if not _only_accents(line):
            continue
        near = range(max(0, i - ACCENT_LINES), min(len(lines), i + ACCENT_LINES + 1))
        found = [_letter_under(accent, lines, near, i) for accent in line.chars]
        letters = [letter for letter in found if letter is not None]
        if len(letters) == len(line.chars):
            for accent, letter in zip(line.chars, letters, strict=True):
                letter.text = unicodedata.normalize("NFC", letter.text + _COMBINING[accent.text])
            placed.add(i)
    return placed


def _letter_under(accent: _Char, lines: list[_Line], near: range, i: int) -> _Char | None:
    found = [
        (_across(c, accent), -abs(j - i), c)
        for j in near
        if j != i
        for c in lines[j].chars
        if _under(c, accent)
    ]
    return max(found, key=lambda f: (f[0], f[1]))[2] if found else None


def _only_accents(line: _Line) -> bool:
    return bool(line.chars) and all(c.text in _COMBINING for c in line.chars)


def _under(letter: _Char, accent: _Char) -> bool:
    """True if the accent stands over (or, a cedilla, under) the letter: the letter's extent
    along the line holds the accent's middle, and across they overlap or stand at most
    `ACCENT_REACH` em apart."""
    if not _letter(letter.text):
        return False
    turn = abs(letter.angle - accent.angle)
    if min(turn, math.tau - turn) > 0.01:
        return False
    reach = ACCENT_REACH * max(letter.style[1], accent.style[1], 1.0)
    return (
        letter.u0 <= (accent.u0 + accent.u1) / 2 <= letter.u1 and _across(letter, accent) >= -reach
    )


def _letter(text: str) -> bool:
    """True if the text is one letter, with any accents already put onto it. A spacing
    accent is none, though `isalpha` holds for some (circumflex and caron are modifier letters): a
    second accent stacked over the same letter goes onto the letter, not onto the first
    accent, whose line is left out (#671)."""
    base, *marks = unicodedata.normalize("NFD", text) or " "
    return (
        text not in _COMBINING
        and base.isalpha()
        and all(unicodedata.combining(mark) for mark in marks)
    )


def _across(a: _Char, b: _Char) -> float:
    """How far the two characters overlap across the line (negative: the white between)."""
    return min(a.v1, b.v1) - max(a.v0, b.v0)


def _chars(
    textpage: pdfium.PdfTextPage, frame: _Frame, sourceless: _Sourceless
) -> Iterator[_Char | str]:
    """Each character in stored order; `_SPACE` for a space or a line end between words
    that the file holds, `_GENERATED` for one PDFium added itself. A character of a font with
    no Unicode source is noted in `sourceless`, and read as the letter recognised for its
    glyph where there is one (#618)."""
    handle = textpage.raw
    name = ctypes.create_string_buffer(256)
    flags = ctypes.c_int()
    rect = raw.FS_RECTF()
    matrix = raw.FS_MATRIX()
    origin_x, origin_y = ctypes.c_double(), ctypes.c_double()
    count = textpage.count_chars()
    indices = iter(range(count))
    for i in indices:
        code = raw.FPDFText_GetUnicode(handle, i)
        pair = None
        if _HIGH_SURROGATES[0] <= code <= _HIGH_SURROGATES[1] and i + 1 < count:
            low = raw.FPDFText_GetUnicode(handle, i + 1)
            if _LOW_SURROGATES[0] <= low <= _LOW_SURROGATES[1]:
                # PDFium gives UTF-16 code units: a character above U+FFFF (unicode-math's
                # maths letters) is a high and a low surrogate at two indices (#1764)
                code = 0x10000 + ((code - _HIGH_SURROGATES[0]) << 10) + (low - _LOW_SURROGATES[0])
                pair = next(indices)
        hyphen = raw.FPDFText_IsHyphen(handle, i) == 1
        text = _char_text(code, hyphen)
        generated = raw.FPDFText_IsGenerated(handle, i) == 1
        if text is None and not generated and sourceless.inked(handle, i, code):
            # a glyph with ink that PDFium gives as white space or a control code: the code
            # is a glyph number (digits and , . - / : ( ) in the usual TrueType order), so
            # the character is kept, not dropped (AC-442.7)
            text = _UNKNOWN
        if text is None or generated:
            sourceless.gap()
            yield _GENERATED if generated else _SPACE
            continue
        if not _loose_box(handle, i, pair, rect):
            continue
        box = _shown(frame, rect)
        if box is None or not frame.shows(*box):
            continue  # outside the crop box: not printed
        x0, y0, x1, y1 = box
        name, needed = _font_name(handle, i, name, flags)
        # On failure the buffer still holds the previous character's font: don't inherit it.
        font = _SUBSET.sub("", name.value.decode("utf-8", errors="replace")) if needed else ""
        points = raw.FPDFText_GetFontSize(handle, i)
        size = points * _scale(handle, i, matrix)
        size = round(size, 1) if math.isfinite(size) and size > 0 else 0.0
        bold, italic = _style(font, raw.FPDFText_GetFontWeight(handle, i), flags.value)
        angle = raw.FPDFText_GetCharAngle(handle, i)
        angle = frame.angle(angle if math.isfinite(angle) and angle >= 0 else 0.0)
        u0, v0, u1, v1 = _in_text_direction((x0, y0, x1, y1), angle)
        base = math.nan
        placed = raw.FPDFText_GetCharOrigin(
            handle, i, ctypes.byref(origin_x), ctypes.byref(origin_y)
        )
        if placed:
            origin = frame.point(origin_x.value, origin_y.value)
            base = _in_text_direction((*origin, *origin), angle)[1]
        style = (font, size, bold, italic)
        key = sourceless.key(handle, i, name.value) if needed else None
        if key is None and needed:
            sourceless.mapped(name.value)
        recovered = False
        width = None
        if key is None:
            sourceless.gap()
        else:
            letter = sourceless.letter(key, code)
            if letter == " ":  # a glyph without ink, recognised as white space
                yield _SPACE
                continue
            if letter is not None:
                text, recovered = letter, letter != _UNKNOWN
            width = _width(handle, i, rect, points, matrix)
            sourceless.note(key, code, width)
        unmapped = key is not None
        char = _Char(text, style, box, angle, u0, u1, v0, v1, base, unmapped, recovered)
        yield char
        if key is None or code != _SPACE_CODE or width is None or not placed:
            continue
        # a glyph with ink on the space's code: PDFium gives two or more in a row as one
        at = (origin_x.value, origin_y.value)
        for start in _merged(handle, i, count, at, rect.right - at[0]):
            shift = start - at[0]
            box = _shown(
                frame, raw.FS_RECTF(rect.left + shift, rect.top, rect.right + shift, rect.bottom)
            )
            if box is None or not frame.shows(*box):
                continue
            sourceless.note(key, code, width)
            u0, v0, u1, v1 = _in_text_direction(box, angle)
            yield replace(char, box=box, u0=u0, u1=u1, v0=v0, v1=v1)


def _shown(frame: _Frame, rect: raw.FS_RECTF) -> tuple[float, float, float, float] | None:
    """The file's rectangle on the page as shown (x0, y0, x1, y1); None where not finite."""
    coords = (*frame.point(rect.left, rect.top), *frame.point(rect.right, rect.bottom))
    if not all(math.isfinite(c) for c in coords):
        return None
    x0, y0 = min(coords[0], coords[2]), min(coords[1], coords[3])
    x1, y1 = max(coords[0], coords[2]), max(coords[1], coords[3])
    return x0, y0, x1, y1


def _merged(
    handle: object, index: int, count: int, origin: tuple[float, float], step: float
) -> list[float]:
    """Where the occurrences PDFium merged into the character at `index` start (x of the
    file), one after the other: the character is a glyph with ink of a font with no Unicode
    source on the space's code, `step` wide, and PDFium gives two or more characters on that
    code in a row as one (#2075). What shows them: the next character of the same text
    object starting that many steps on; past the last character of its object, the object's
    ink ending that many steps past the character's; and before the first character of the
    next object, that object starting that many steps before it. Nothing where a character
    PDFium added stands between, where text does not run left to right on the page, or
    where the room is not a whole number of steps."""
    obj = raw.FPDFText_GetTextObject(handle, index)
    if not obj or not (math.isfinite(step) and step > 0) or not _flat(handle, index, obj):
        return []
    following = index + 1
    while following < count and raw.FPDFText_IsGenerated(handle, following) == 1:
        following += 1
    other = raw.FPDFText_GetTextObject(handle, following) if following < count else None
    next_at = _origin(handle, following) if other else None
    if other and _address(other) == _address(obj):
        if following > index + 1 or next_at is None or abs(next_at[1] - origin[1]) > step / 10:
            return []
        return _filling(origin[0] + step, next_at[0] - origin[0] - step, step)
    found: list[float] = []
    left, bottom, right, top = (ctypes.c_float() for _ in range(4))
    ink = ctypes.c_double(), ctypes.c_double(), ctypes.c_double(), ctypes.c_double()
    if raw.FPDFPageObj_GetBounds(
        obj, *(ctypes.byref(v) for v in (left, bottom, right, top))
    ) and raw.FPDFText_GetCharBox(handle, index, *(ctypes.byref(v) for v in ink)):
        found = _filling(origin[0] + step, right.value - ink[1].value, step)
    if (
        other
        and next_at is not None
        and following == index + 1
        and _flat(handle, following, other)
        and _address(raw.FPDFTextObj_GetFont(other)) == _address(raw.FPDFTextObj_GetFont(obj))
        and raw.FPDFText_GetFontSize(handle, following) == raw.FPDFText_GetFontSize(handle, index)
    ):
        start = raw.FS_MATRIX()
        if raw.FPDFPageObj_GetMatrix(other, start) and abs(start.f - origin[1]) <= step / 10:
            found += _filling(start.e, next_at[0] - start.e, step)
    return found


MERGED_SLACK = 0.1  # of a step: how far a run of merged glyphs may miss a whole number


def _filling(start: float, room: float, step: float) -> list[float]:
    """Where each glyph `step` wide starts that fills `room` from `start`: none unless the
    room holds a whole number of them, within `MERGED_SLACK`, and no more than a word has."""
    glyphs = round(room / step) if math.isfinite(room) else 0
    if not 0 < glyphs <= MAX_WORD_GLYPHS or abs(room / step - glyphs) > MERGED_SLACK:
        return []
    return [start + k * step for k in range(glyphs)]


def _flat(handle: object, index: int, obj: object) -> bool:
    """True if the character runs left to right on the page, unturned, and its text object
    is placed in the page's own space (not inside a form, whose objects PDFium measures in
    the form's space): the character's matrix is the object's."""
    char, placed = raw.FS_MATRIX(), raw.FS_MATRIX()
    if not raw.FPDFText_GetMatrix(handle, index, char) or not raw.FPDFPageObj_GetMatrix(
        obj, placed
    ):
        return False
    if char.b or char.c or not char.a > 0:
        return False
    ours = (char.a, char.b, char.c, char.d, char.e, char.f)
    its = (placed.a, placed.b, placed.c, placed.d, placed.e, placed.f)
    return all(
        math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-6) for a, b in zip(ours, its, strict=True)
    )


def _origin(handle: object, index: int) -> tuple[float, float] | None:
    """The character's origin (x, y of the file), None if PDFium gives none."""
    x, y = ctypes.c_double(), ctypes.c_double()
    if not raw.FPDFText_GetCharOrigin(handle, index, ctypes.byref(x), ctypes.byref(y)):
        return None
    return x.value, y.value


def _address(pointer: Any) -> int | None:  # any PDFium handle: its type is not declared
    """What a PDFium handle points at, to tell two handles to the same object."""
    return ctypes.cast(pointer, ctypes.c_void_p).value if pointer else None


def _loose_box(handle: object, index: int, pair: int | None, rect: raw.FS_RECTF) -> bool:
    """The character's loose box into `rect`, False if PDFium gives none. A character
    PDFium gives at two indices (`pair`: the second) is over both its boxes, or over the one
    PDFium gives (#1764)."""
    found = bool(raw.FPDFText_GetLooseCharBox(handle, index, rect))
    other = raw.FS_RECTF()
    if pair is None or not raw.FPDFText_GetLooseCharBox(handle, pair, other):
        return found
    if found:
        xs = (rect.left, rect.right, other.left, other.right)
        ys = (rect.bottom, rect.top, other.bottom, other.top)
        other.left, other.right, other.bottom, other.top = min(xs), max(xs), min(ys), max(ys)
    rect.left, rect.right, rect.bottom, rect.top = other.left, other.right, other.bottom, other.top
    return True


def _font_name(
    handle: object, index: int, name: ctypes.Array[ctypes.c_char], flags: ctypes.c_int
) -> tuple[ctypes.Array[ctypes.c_char], int]:
    """The character's font name into `name` (a larger buffer if it needs one), its flags
    into `flags`, and how many bytes PDFium needed (0: it failed)."""
    flags.value = 0
    needed = raw.FPDFText_GetFontInfo(handle, index, name, len(name), ctypes.byref(flags))
    if needed > len(name):
        name = ctypes.create_string_buffer(needed)
        needed = raw.FPDFText_GetFontInfo(handle, index, name, len(name), ctypes.byref(flags))
    return name, needed


def _width(
    handle: object, index: int, loose: raw.FS_RECTF, points: float, matrix: raw.FS_MATRIX
) -> tuple[float, bool] | None:
    """The character's advance in 1/1000 em as the PDF's widths give it, and whether it is
    exact; None where the matrix turns, slants or flips the text. PDFium's loose box runs
    from the origin over the advance, widened to the glyph's ink: where the ink ends short
    of the box's right edge, that edge is the advance; where it reaches the edge (an en
    dash, an italic f), the advance is at most that wide."""
    if matrix.b or matrix.c or matrix.a <= 0 or not points > 0:
        return None
    origin_x, origin_y = ctypes.c_double(), ctypes.c_double()
    left, right, bottom, top = (ctypes.c_double() for _ in range(4))
    if not raw.FPDFText_GetCharOrigin(
        handle, index, ctypes.byref(origin_x), ctypes.byref(origin_y)
    ):
        return None
    if not raw.FPDFText_GetCharBox(
        handle,
        index,
        ctypes.byref(left),
        ctypes.byref(right),
        ctypes.byref(bottom),
        ctypes.byref(top),
    ):
        return None
    scale = points * matrix.a / 1000
    width = (loose.right - origin_x.value) / scale
    if not (math.isfinite(width) and width > 0):
        return None
    return width, right.value < loose.right - 0.001 * scale  # else the ink reaches the edge


_SFNT = (b"\x00\x01\x00\x00", b"true", b"OTTO")  # TrueType and OpenType font programs
_UNICODE_TABLES = {b"cmap", b"post"}  # a program's own ways to name its glyphs
# Fonts with no Unicode source whose letters are recognised (#618): what one read keeps of
# them. The work of recognising them is bounded by the read's `glyphs.Budget` (points
# parsed, close calls tried), not by these counts alone: a page of 20,000 glyphs that each
# hold one 8,191-point glyph reads in about the time main took, and 2,000 of them stay at a
# few seconds of STEP_SECONDS (docs/baseline.md).
MAX_SOURCELESS_FONTS = 32
MAX_SOURCELESS_BYTES = 64 * 1024**2  # their programs, added up
MAX_DRAWN_GLYPHS = 2_000  # glyphs drawn to recognise them, all fonts added up
MAX_WORDS = 100_000  # different words kept a font, for close calls
MAX_WORD_GLYPHS = 40  # a longer run of glyphs is no word


class _Sourceless:
    """The fonts with no Unicode source of one read, and what the document does with them
    (#442, #618): a font whose embedded program is TrueType or OpenType without a cmap or a
    post table, for a character PDFium found no Unicode for (its map error: no ToUnicode map,
    and no encoding or glyph name it knows). Nothing in the file then says which letter a
    glyph is, and PDFium gives the glyph number as the character.

    The map error is asked first, for every character; a font is looked at (its program
    copied and its table directory read) only for a character PDFium could not map, and
    then once per page, by the name PDFium gives (a subset's name carries its own tag).
    Across pages a font is its program (by SHA-256). For each, the read keeps the glyphs
    used, how often, their widths as the PDF gives them, the pages and the words, within the
    limits above, so `recognised` can recognise its letters after the last page; a second
    read of those pages passes the letters in (`reading`). A character of such a font that
    PDFium does map (a glyph number in the Arabic or Hebrew range, a combining mark) is not
    one of its counted glyph numbers: a font with such characters is not recognised, so a
    page is never part recovered letters, part characters nothing counted (#618).

    Simple fonts with glyph names PDFium does not know (TeX's math fonts, matplotlib's Type 3
    fonts) are not counted: in the corpus they set symbols and correct text (D-762). Text
    that reads as nonsense from any font is what `extraction.legibility` finds."""

    def __init__(self) -> None:
        self._names: dict[bytes, bytes | None] = {}  # by font name, for this page only
        self.usage: dict[bytes, letters.Usage | None] = {}  # by program: None if not read
        self.pages: dict[bytes, set[int]] = {}
        self._ink: dict[tuple[bytes, int], bool] = {}
        self._mapped: dict[bytes, int] = {}  # this page's mapped characters, by font name
        self.stray: Counter[bytes] = Counter()  # such fonts' mapped characters, by font
        self._kept = 0
        self.budget: glyphs.Budget | None = None  # the read's, made with its first such font
        self._page = 0
        self._word: list[int] = []
        self._word_key: bytes | None = None
        self._letters: dict[bytes, dict[int, str]] | None = None  # set for a second read

    def reading(self, found: dict[bytes, dict[int, str]]) -> _Sourceless:
        """The same fonts, for a read that gives each glyph of `found`'s fonts its letter
        and collects nothing."""
        again = _Sourceless()
        again.usage, again._ink, again._letters = self.usage, self._ink, found
        again.budget = self.budget
        return again

    def start(self, number: int) -> None:
        """A new page: font names are the page's own."""
        self.gap()
        self._count_stray()
        self._names, self._page = {}, number

    def mapped(self, name: bytes) -> None:
        """A character PDFium mapped, of the font it names `name` on this page."""
        self._mapped[name] = self._mapped.get(name, 0) + 1

    def _count_stray(self) -> None:
        """Count the page's mapped characters of fonts with no Unicode source (known by
        their name on the page, whichever came first)."""
        for name, count in self._mapped.items():
            key = self._names.get(name)
            if key is not None:
                self.stray[key] += count
        self._mapped = {}

    def key(self, textpage: object, index: int, name: bytes) -> bytes | None:
        """The font of the character at `index`, whose font PDFium names `name`, if it has
        no Unicode source (its program's SHA-256), else None."""
        if raw.FPDFText_HasUnicodeMapError(textpage, index) != 1:
            return None
        if name not in self._names:
            program = _sourceless(textpage, index)
            self._names[name] = self._add(program) if program else None
        return self._names[name]

    def _add(self, program: bytes) -> bytes:
        key = hashlib.sha256(program).digest()
        if key not in self.usage:
            from sci2audio.extraction import glyphs, letters  # such fonts only (AC-442.10)

            fits = len(self.usage) < MAX_SOURCELESS_FONTS
            fits = fits and self._kept + len(program) <= MAX_SOURCELESS_BYTES
            font = glyphs.read_font(program) if fits else None
            self.usage[key] = None if font is None else letters.Usage(font)
            self.budget = self.budget or glyphs.Budget()
            self._kept += len(program) if font else 0
        return key

    def inked(self, textpage: object, index: int, code: int) -> bool:
        """True if the character, which PDFium gives as white space or a control code, is a
        glyph with ink of a font with no Unicode source: a character, not white space. A
        glyph that can't be read stays white space, as before."""
        if raw.FPDFText_HasUnicodeMapError(textpage, index) != 1:
            return False
        name, needed = _font_name(textpage, index, ctypes.create_string_buffer(256), ctypes.c_int())
        key = self.key(textpage, index, name.value) if needed else None
        return key is not None and self._inked(key, code)

    def _inked(self, key: bytes, glyph: int) -> bool:
        """True if the font's glyph has ink; False for one without, or one that can't be
        read. Read from the glyph's header alone: no outline is parsed while pages are read
        (#618)."""
        usage = self.usage.get(key)
        if usage is None:
            return False
        if (key, glyph) not in self._ink:
            self._ink[key, glyph] = usage.font.inked(glyph)
        return self._ink[key, glyph]

    def letter(self, key: bytes, glyph: int) -> str | None:
        """The letter recognised for the glyph (`_UNKNOWN` for one of a recognised font that
        matched none), or None where the font's letters were not recognised."""
        if self._letters is None or key not in self._letters:
            return None
        return self._letters[key].get(glyph, _UNKNOWN)

    def note(self, key: bytes, glyph: int, width: tuple[float, bool] | None) -> None:
        """A character of the font: counted, its width kept, added to the current word (a
        glyph without ink, a space the font draws, ends it)."""
        usage = self.usage.get(key)
        if usage is None or self._letters is not None:
            return
        usage.counts[glyph] += 1
        if width is not None:
            (usage.widths if width[1] else usage.limits).setdefault(glyph, width[0])
        self.pages.setdefault(key, set()).add(self._page)
        if key != self._word_key or not self._inked(key, glyph):
            self.gap()
        if self._inked(key, glyph):
            self._word_key = key
            self._word.append(glyph)

    def gap(self) -> None:
        """White space or another font: the current word ends."""
        usage = self.usage.get(self._word_key) if self._word_key else None
        word = tuple(self._word)
        kept = usage is not None and (word in usage.words or len(usage.words) < MAX_WORDS)
        if kept and 0 < len(word) <= MAX_WORD_GLYPHS:
            usage.words[word] += 1  # type: ignore[union-attr]
        self._word.clear()
        self._word_key = None

    def recognised(self) -> dict[bytes, dict[int, str]]:
        """Each font whose letters were recognised: its glyphs' letters. The fonts are taken
        in the order the document first uses them, as long as `MAX_DRAWN_GLYPHS` and the
        read's budget last; a font that does not fit, has characters PDFium mapped, or whose
        recognition fails keeps its glyph numbers."""
        from sci2audio.extraction import glyphs, letters

        self.gap()
        self._count_stray()
        found = {}
        left = MAX_DRAWN_GLYPHS
        budget = self.budget or glyphs.Budget()
        for key, usage in self.usage.items():
            if usage is None or not usage.counts or len(usage.counts) > left or self.stray[key]:
                continue
            left -= len(usage.counts)
            try:
                result = letters.recognise(usage, budget)
            except (ArithmeticError, IndexError, KeyError, ValueError, struct.error):
                result = None  # a program damaged past the reader's checks: never the file's end
            if result:
                found[key] = result
        return found


def _sourceless(textpage: object, index: int) -> bytes:
    """The program of the font of the character at `index` if it is embedded as a TrueType
    or OpenType program without a cmap or a post table; empty otherwise."""
    text = raw.FPDFText_GetTextObject(textpage, index)
    font = raw.FPDFTextObj_GetFont(text) if text else None
    if not font or raw.FPDFFont_GetIsEmbedded(font) != 1:
        return b""
    program = _program(font)
    return program if _names_no_glyph(program) else b""


def _program(font: object) -> bytes:
    """The font's program as PDFium decoded it; empty if it gives none."""
    size = ctypes.c_size_t()
    if not raw.FPDFFont_GetFontData(font, None, 0, ctypes.byref(size)) or not size.value:
        return b""
    buffer = (ctypes.c_ubyte * size.value)()
    if not raw.FPDFFont_GetFontData(font, buffer, size.value, ctypes.byref(size)):
        return b""
    return bytes(buffer)


def _names_no_glyph(program: bytes) -> bool:
    """True for a TrueType or OpenType program whose table directory holds neither a cmap
    nor a post table. Anything else, a damaged directory too, counts as naming its glyphs."""
    if program[:4] not in _SFNT:
        return False
    count = int.from_bytes(program[4:6], "big")
    end = 12 + 16 * count
    if count == 0 or len(program) < end:
        return False
    return not {program[i : i + 4] for i in range(12, end, 16)} & _UNICODE_TABLES


def _char_text(code: int, hyphen: bool) -> str | None:
    """The character's text, or None where it only separates words (a space, a line end)."""
    if code == _LINE_END_HYPHEN or (hyphen and code != ord(_SOFT_HYPHEN)):
        return "-"
    if code == ord(_SOFT_HYPHEN):
        return _SOFT_HYPHEN
    if not 0 < code < 0x110000:
        return _UNKNOWN  # code 0: a glyph without a Unicode mapping
    text = chr(code)
    if text.isspace() or not text.isprintable():
        return None
    return text


def _style(font: str, weight: int, flags: int) -> tuple[bool, bool]:
    """Bold and italic, from the font's weight and flags or, failing those, its name; a
    regular cut by name is not bold by its weight."""
    heavy = weight >= BOLD_WEIGHT and not _REGULAR_NAME.search(font)
    bold = heavy or bool(flags & _FORCE_BOLD_FLAG) or bool(_BOLD_NAME.search(font))
    italic = bool(flags & _ITALIC_FLAG) or bool(_ITALIC_NAME.search(font))
    return bold, italic


def _scale(handle: object, index: int, matrix: raw.FS_MATRIX) -> float:
    """How much the character's matrix scales its font size (1 when it doesn't).

    Only the height counts: a matrix that only stretches the text sideways (justified lines)
    leaves the size alone.
    """
    if not raw.FPDFText_GetMatrix(handle, index, matrix):
        return 1.0
    scale = math.hypot(matrix.c, matrix.d)
    return scale if math.isfinite(scale) and scale > 0 else 1.0


def _in_text_direction(box: tuple[float, float, float, float], angle: float) -> tuple[float, ...]:
    """The box turned so the text runs left to right: (u0, v0, u1, v1)."""
    cos, sin = math.cos(angle), math.sin(angle)
    corners = [(x, y) for x in (box[0], box[2]) for y in (box[1], box[3])]
    # PDFium turns text clockwise; with y pointing down it runs along (cos, sin).
    us = [x * cos + y * sin for x, y in corners]
    vs = [y * cos - x * sin for x, y in corners]
    return min(us), min(vs), max(us), max(vs)


def _text_line(line: _Line, line_id: str) -> TextLine:
    runs: list[TextRun] = []
    text, boxes = "", []
    style = line.chars[0].style
    for i, char in enumerate(line.chars):
        if char.style != style:
            runs.append(_run(text, style, boxes))
            text, boxes, style = "", [], char.style
        text += (" " if i in line.spaces else "") + char.text
        boxes.append(char.box)
    runs.append(_run(text, style, boxes))
    return TextLine(line_id, tuple(runs), _union([run.box for run in runs if run.box]))


def _run(text: str, style: tuple[str, float, bool, bool], boxes: list) -> TextRun:
    font, size, bold, italic = style
    return TextRun(text, font, size, bold, italic, _union([Box(*b) for b in boxes]))


def _union(boxes: list[Box]) -> Box:
    return Box(
        min(b.x0 for b in boxes),
        min(b.y0 for b in boxes),
        max(b.x1 for b in boxes),
        max(b.y1 for b in boxes),
    )


_Matrix = tuple[float, float, float, float, float, float]
_IDENTITY: _Matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _graphics(
    page: pdfium.PdfPage, frame: _Frame, number: int, name: str, before: int
) -> tuple[tuple[Picture, ...], tuple[Drawing, ...]]:
    """Pictures and visible vector drawings, also those inside form XObjects; the file is
    refused as soon as the page holds more than `MAX_PAGE_GRAPHICS`, or the file with the
    `before` of earlier pages more than `MAX_GRAPHICS` (D-581)."""
    pictures: list[Picture] = []
    drawings: list[Drawing] = []
    handles = [
        raw.FPDFPage_GetObject(page.raw, i) for i in range(raw.FPDFPage_CountObjects(page.raw))
    ]
    for handle, matrix in _walk(handles, _IDENTITY):
        kind = raw.FPDFPageObj_GetType(handle)
        if kind not in (raw.FPDF_PAGEOBJ_IMAGE, raw.FPDF_PAGEOBJ_PATH, raw.FPDF_PAGEOBJ_SHADING):
            continue
        if kind == raw.FPDF_PAGEOBJ_PATH and not _visible(handle):
            continue
        box = _bounds(handle, matrix, frame)
        if box is None or not frame.shows(box.x0, box.y0, box.x1, box.y1):
            continue
        found = len(pictures) + len(drawings) + 1
        if found > MAX_PAGE_GRAPHICS:
            detail = f"page {number} holds more than {MAX_PAGE_GRAPHICS:,} drawings and pictures"
            raise _too_large(name, detail)
        if before + found > MAX_GRAPHICS:
            raise _too_large(name, f"more than {MAX_GRAPHICS:,} drawings and pictures")
        if kind == raw.FPDF_PAGEOBJ_IMAGE:
            pictures.append(Picture(f"p{number}-i{len(pictures) + 1}", box))
        else:
            drawings.append(Drawing(f"p{number}-d{len(drawings) + 1}", box))
    return tuple(pictures), tuple(drawings)


def _walk(handles: list, matrix: _Matrix, depth: int = 0) -> Iterator[tuple[object, _Matrix]]:
    for handle in handles:
        if raw.FPDFPageObj_GetType(handle) != raw.FPDF_PAGEOBJ_FORM:
            yield handle, matrix
        elif depth < 8:  # forms inside forms; deeper nesting is a damaged or hostile file
            inner = raw.FS_MATRIX()
            raw.FPDFPageObj_GetMatrix(handle, inner)
            own = (inner.a, inner.b, inner.c, inner.d, inner.e, inner.f)
            count = raw.FPDFFormObj_CountObjects(handle)
            children = [raw.FPDFFormObj_GetObject(handle, i) for i in range(count)]
            yield from _walk(children, _compose(own, matrix), depth + 1)


def _compose(first: _Matrix, then: _Matrix) -> _Matrix:
    a, b, c, d, e, f = first
    a2, b2, c2, d2, e2, f2 = then
    return (
        a * a2 + b * c2,
        a * b2 + b * d2,
        c * a2 + d * c2,
        c * b2 + d * d2,
        e * a2 + f * c2 + e2,
        e * b2 + f * d2 + f2,
    )


def _visible(path: object) -> bool:
    fill, stroke = ctypes.c_int(), ctypes.c_int()
    if not raw.FPDFPath_GetDrawMode(path, ctypes.byref(fill), ctypes.byref(stroke)):
        return False
    return fill.value != 0 or bool(stroke.value)


def _bounds(handle: object, matrix: _Matrix, frame: _Frame) -> Box | None:
    left, bottom, right, top = (ctypes.c_float() for _ in range(4))
    if not raw.FPDFPageObj_GetBounds(
        handle, ctypes.byref(left), ctypes.byref(bottom), ctypes.byref(right), ctypes.byref(top)
    ):
        return None
    a, b, c, d, e, f = matrix
    corners = [
        (x * a + y * c + e, x * b + y * d + f)
        for x in (left.value, right.value)
        for y in (bottom.value, top.value)
    ]
    points = [frame.point(x, y) for x, y in corners]
    xs = [x for x, _ in points]
    ys = [y for _, y in points]
    if not all(math.isfinite(v) for v in xs + ys):
        return None
    return Box(min(xs), min(ys), max(xs), max(ys))
