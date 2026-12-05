"""A book's cover image, for the audiobook files (OU-01, D-313).

Not part of `Content`: images are not exportable as plain data, and only the app reads the
cover, to hand it to output. Each format has its own function (`extract_pdf_cover`,
`extract_epub_cover`); both give None rather than fail, since a missing cover never stops a
job. An EPUB's own cover is used only if its header gives a size within the pixel limits
(`small_enough`, D-579); the PDF cover is rendered here at a fixed size.

An EPUB's pictures, shown in the player (#293), pass the same checks but may also be GIF or
WebP (`PictureFile`, #581): the browser decodes them, not ffmpeg. SVG never passes: served
from the app's own address, its script would run there. A GIF or WebP cover comes as a
`PictureFile` of its first frame only (`first_frame`, #134), which the app converts to PNG.
A declared cover the audiobook goes without is a `CoverDropped` with its reason (#1397), for
the person to be told.
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass
from enum import StrEnum

JPEG = "image/jpeg"
PNG = "image/png"
GIF = "image/gif"
WEBP = "image/webp"
PICTURE_TYPES = (JPEG, PNG, GIF, WEBP)
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_JPEG_SIGNATURE = b"\xff\xd8\xff"
_GIF_SIGNATURES = (b"GIF87a", b"GIF89a")
# A cover's size, read from its header (#165, D-579): ffmpeg decodes the whole frame in each
# run that opens the image, and a 2 MB PNG of 16,000 x 16,000 pixels costs it 2 GB. Four
# times the largest store size (2,560 x 1,600); 16-bit RGBA at 25 megapixels is 200 MB.
MAX_COVER_PIXELS = 25_000_000
MAX_COVER_SIDE = 10_000
# A GIF's walk (#581): far more frames than an animated figure has, and enough sub-blocks
# for a GIF of `MAX_COVER` bytes in full 255-byte sub-blocks, which encoders write
MAX_GIF_BLOCKS = 10_000
MAX_GIF_SUB_BLOCKS = 100_000
# A WebP's chunks up to its first frame (#134): a VP8X header, a colour profile, the
# animation settings and maybe metadata; far more is no picture an encoder wrote
MAX_WEBP_CHUNKS = 1_000
# JPEG frame headers SOF0 to SOF15; C4 (Huffman tables), C8 (reserved) and CC (arithmetic
# coding conditions) share the range but are not frames
_FRAMES = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}


@dataclass(frozen=True)
class Cover:
    """The cover image's bytes and their media type, JPEG or PNG."""

    data: bytes
    media_type: str

    def __post_init__(self) -> None:
        if self.media_type not in (JPEG, PNG) or media_type(self.data) != self.media_type:
            raise ValueError(f"a cover must be a JPEG or PNG image, got {self.media_type!r}")

    @property
    def suffix(self) -> str:
        """The file suffix for the image: ".jpg" or ".png"."""
        return ".jpg" if self.media_type == JPEG else ".png"


@dataclass(frozen=True)
class PictureFile:
    """A picture's bytes and their media type, JPEG, PNG, GIF or WebP, for the player."""

    data: bytes
    media_type: str

    def __post_init__(self) -> None:
        if self.media_type not in PICTURE_TYPES or picture_type(self.data) != self.media_type:
            raise ValueError(
                f"a picture must be a JPEG, PNG, GIF or WebP image, got {self.media_type!r}"
            )

    @property
    def suffix(self) -> str:
        """The file suffix for the image: ".jpg", ".png", ".gif" or ".webp"."""
        return _SUFFIXES[self.media_type]


_SUFFIXES = {JPEG: ".jpg", PNG: ".png", GIF: ".gif", WEBP: ".webp"}


class DropReason(StrEnum):
    """Why a declared cover is not in the audiobook (#1397)."""

    UNSUPPORTED = "unsupported"  # not a JPEG, PNG, GIF or WebP by its bytes
    TOO_LARGE = "too_large"  # over `MAX_COVER` bytes or the pixel limits
    DAMAGED = "damaged"  # any other way it is lost: unreadable, cut off, refused by ffmpeg


@dataclass(frozen=True)
class CoverDropped:
    """A cover the file declares that the audiobook goes without, and why (#1397): told
    apart from a file without a cover, which nobody needs to hear about."""

    reason: DropReason


def dropped_reason(data: bytes) -> DropReason | None:
    """Why `data` cannot be a cover, by its first bytes and its header; None when it can."""
    if not data:
        return DropReason.DAMAGED
    if picture_type(data) is None:
        return DropReason.UNSUPPORTED
    if pixel_size(data) is None:
        return DropReason.DAMAGED
    return None if small_enough(data) else DropReason.TOO_LARGE


def media_type(data: bytes) -> str | None:
    """JPEG or PNG, from the image's first bytes (a file's own label is not trusted)."""
    if data.startswith(_JPEG_SIGNATURE):
        return JPEG
    if data.startswith(_PNG_SIGNATURE):
        return PNG
    return None


def picture_type(data: bytes) -> str | None:
    """`media_type`, or GIF or WebP, from the image's first bytes; never SVG, which is text
    and would run its script from the app's address."""
    if data.startswith(_GIF_SIGNATURES):
        return GIF
    if _is_webp(data):
        return WEBP
    return media_type(data)


def _is_webp(data: bytes) -> bool:
    return data[:4] == b"RIFF" and data[8:12] == b"WEBP"


def pixel_size(data: bytes) -> tuple[int, int] | None:
    """Width and height in pixels from a PNG's IHDR chunk, a JPEG's frame header, a GIF's
    screen and frames or a WebP's first chunk; None if the header cannot be read (a decoder
    could not read the image either) or gives no size."""
    if data.startswith(_GIF_SIGNATURES):
        size = _gif_size(data)
        if size is None:
            return None
        width, height = size
    elif _is_webp(data):
        size = _webp_size(data)
        if size is None:
            return None
        width, height = size
    elif data.startswith(_PNG_SIGNATURE):
        if data[12:16] != b"IHDR" or len(data) < 24:
            return None
        width, height = struct.unpack(">II", data[16:24])
    elif data.startswith(_JPEG_SIGNATURE):
        size = _jpeg_size(data)
        if size is None:
            return None
        width, height = size
    else:
        return None
    return (width, height) if width and height else None


def _jpeg_size(data: bytes) -> tuple[int, int] | None:
    """The size in the first frame header, walking the segments before it; None at the
    first scan or the end of the image, or where a segment does not fit the data."""
    at = 2  # after the start of image
    while at + 2 <= len(data):
        if data[at] != 0xFF:
            return None
        marker = data[at + 1]
        if marker == 0xFF:  # a fill byte before the marker
            at += 1
            continue
        if marker == 0x01 or 0xD0 <= marker <= 0xD8:  # markers without a segment
            at += 2
            continue
        if marker in (0xD9, 0xDA) or at + 4 > len(data):  # end of image, or a scan
            return None
        (length,) = struct.unpack(">H", data[at + 2 : at + 4])
        if length < 2:
            return None
        if marker in _FRAMES:
            if length < 7 or at + 2 + length > len(data):  # the whole header, or none
                return None
            height, width = struct.unpack(">HH", data[at + 5 : at + 9])
            return width, height
        at += 2 + length
    return None


def _gif_size(data: bytes) -> tuple[int, int] | None:
    """The canvas the frames are drawn on: the logical screen, grown to every frame that
    reaches past it (browsers grow it so); None without a whole first frame header. A
    stream cut off after a frame gives what was read, as a browser shows that part.

    Every frame must be read for its extent, so the walk follows the format: the 13-byte
    header, an optional global colour table, then blocks until the trailer (0x3B): an
    extension (0x21, a label, sub-blocks) or an image descriptor (0x2C, nine bytes, an
    optional local colour table, the LZW code size, sub-blocks). Each sub-block is a length
    byte and that many bytes, an empty one ends the run. A GIF of more than
    `MAX_GIF_BLOCKS` blocks or `MAX_GIF_SUB_BLOCKS` sub-blocks gives None: a hostile file
    of one-byte sub-blocks would otherwise cost each request seconds."""
    if len(data) < 13:
        return None
    width, height, flags = struct.unpack("<HHB", data[6:11])
    at = 13 + (3 << ((flags & 7) + 1) if flags & 0x80 else 0)
    frames = blocks = sub_blocks = 0
    while 0 <= at < len(data) and data[at] != 0x3B:
        blocks += 1
        if blocks > MAX_GIF_BLOCKS:
            return None
        if data[at] == 0x21:
            at += 2
        elif data[at] == 0x2C:
            if at + 10 > len(data):
                break
            left, top, w, h, local = struct.unpack("<HHHHB", data[at + 1 : at + 10])
            width, height = max(width, left + w), max(height, top + h)
            frames += 1
            at += 11 + (3 << ((local & 7) + 1) if local & 0x80 else 0)
        else:
            break
        while at < len(data):
            sub_blocks += 1
            if sub_blocks > MAX_GIF_SUB_BLOCKS:
                return None
            size = data[at]
            at += 1 + size
            if size == 0:
                break
        else:
            break  # cut off inside the sub-blocks
    return (width, height) if frames else None


def _webp_size(data: bytes) -> tuple[int, int] | None:
    """The size in the first chunk: a lossy key frame's (VP8), a lossless image's (VP8L) or
    the extended format's canvas (VP8X), which holds every frame of an animation."""
    chunk, payload = data[12:16], data[20:]
    if chunk == b"VP8 ":
        if len(payload) < 10 or payload[0] & 1 or payload[3:6] != b"\x9d\x01\x2a":
            return None  # not a key frame, or no start code
        width, height = struct.unpack("<HH", payload[6:10])
        return width & 0x3FFF, height & 0x3FFF  # the top two bits are the upscaling
    if chunk == b"VP8L":
        if len(payload) < 5 or payload[0] != 0x2F:
            return None
        (bits,) = struct.unpack("<I", payload[1:5])
        if bits >> 29:  # a version other than 0, which no decoder reads
            return None
        return (bits & 0x3FFF) + 1, (bits >> 14 & 0x3FFF) + 1
    if chunk == b"VP8X":
        if len(payload) < 10:
            return None
        width = int.from_bytes(payload[4:7], "little") + 1
        height = int.from_bytes(payload[7:10], "little") + 1
        return width, height
    return None


def first_frame(data: bytes) -> bytes | None:
    """A GIF or animated WebP cut after its first frame; any other image as it is; None
    when the first frame is not whole (#134).

    The size check (`small_enough`) does not bound the frames, and ffmpeg asked for one
    frame still decodes a few ahead, each a canvas of up to `MAX_COVER_PIXELS`: a cover of
    one frame costs one."""
    if data.startswith(_GIF_SIGNATURES):
        return _gif_first_frame(data)
    if _is_webp(data) and data[12:16] == b"VP8X":
        return _webp_first_frame(data)
    return data


def _gif_first_frame(data: bytes) -> bytes | None:
    """The header, colour table and blocks up to the end of the first image's data, then
    the trailer: the walk of `_gif_size`, stopped at the first frame, and refusing a frame
    cut off inside its data, which a decoder would draw only in part."""
    if len(data) < 13:
        return None
    flags = data[10]
    at = 13 + (3 << ((flags & 7) + 1) if flags & 0x80 else 0)
    blocks = sub_blocks = 0
    while at < len(data):
        blocks += 1
        if blocks > MAX_GIF_BLOCKS:
            return None
        image = data[at] == 0x2C
        if image:
            if at + 10 > len(data):
                return None
            local = data[at + 9]
            at += 11 + (3 << ((local & 7) + 1) if local & 0x80 else 0)
        elif data[at] == 0x21:
            at += 2
        else:
            return None  # the trailer, or no block at all, before any frame
        while True:
            sub_blocks += 1
            if at >= len(data) or sub_blocks > MAX_GIF_SUB_BLOCKS:
                return None
            size = data[at]
            at += 1 + size
            if size == 0:
                break
        if at > len(data):
            return None
        if image:
            return data[:at] + b"\x3b"
    return None


def _webp_first_frame(data: bytes) -> bytes | None:
    """The chunks up to and including the first animation frame (ANMF), the RIFF size set
    to fit; the image as it is when it holds no frame and its VP8X header does not say it
    is animated (a still with alpha or metadata)."""
    at = 12
    for _ in range(MAX_WEBP_CHUNKS):
        if at + 8 > len(data):
            break
        (size,) = struct.unpack("<I", data[at + 4 : at + 8])
        if at + 8 + size > len(data):
            return None
        end = at + 8 + size + (size & 1)
        if data[at : at + 4] == b"ANMF":
            body = data[8:end]
            return b"RIFF" + struct.pack("<I", len(body)) + body
        at = end
    else:
        return None
    animated = len(data) > 20 and data[20] & 0x02
    return None if animated or at < len(data) else data


def small_enough(data: bytes) -> bool:
    """The image's header gives a size within `MAX_COVER_SIDE` and `MAX_COVER_PIXELS`."""
    size = pixel_size(data)
    return (
        size is not None and max(size) <= MAX_COVER_SIDE and size[0] * size[1] <= MAX_COVER_PIXELS
    )


def png(width: int, height: int, pixels: bytes, stride: int) -> bytes:
    """An 8-bit RGB PNG of `height` rows of `width` pixels; each row starts `stride` bytes
    after the one before in `pixels`, as a rendered bitmap stores them."""
    row = 3 * width
    if width < 1 or height < 1 or stride < row or len(pixels) < stride * (height - 1) + row:
        raise ValueError(f"pixels do not fit a {width} x {height} image with stride {stride}")
    raw = b"".join(
        b"\x00" + pixels[y * stride : y * stride + row]  # filter type 0: the row as it is
        for y in range(height)
    )
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)  # 8 bit, RGB
    return (
        _PNG_SIGNATURE
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(raw, 9))
        + (_chunk(b"IEND", b""))
    )


def _chunk(kind: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(kind + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)
