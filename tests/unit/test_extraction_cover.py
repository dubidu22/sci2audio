"""Cover images for the audiobook files (#73, OU-01, D-313).

An EPUB gives the cover it declares, if that is a JPEG or PNG of at most 20 MB; a PDF gives
its first page rendered as a PNG, 1400 pixels on the longer side. Anything else gives no
cover and never an error: a missing cover never stops a job.
"""

from __future__ import annotations

import struct
import zlib
from collections.abc import Callable
from pathlib import Path

import pytest
from epub_maker import Book, Item, make_epub, pack, set_method, xhtml
from hypothesis import given, settings
from hypothesis import strategies as st
from pdf_maker import Text, make_pdf

from sci2audio.extraction import (
    Cover,
    CoverDropped,
    DropReason,
    extract_epub_cover,
    extract_pdf_cover,
    find_epub_cover,
)
from sci2audio.extraction import cover as cover_module
from sci2audio.extraction import epub as epub_module
from sci2audio.extraction.cover import (
    PictureFile,
    first_frame,
    media_type,
    picture_type,
    pixel_size,
    png,
    small_enough,
)

pytestmark = pytest.mark.timeout(60)

CORPUS = Path(__file__).resolve().parents[1] / "corpus"
BROKEN = Path(__file__).resolve().parents[1] / "fixtures" / "broken"


def jpeg(width: int, height: int, frame: int = 0xC0, before: bytes = b"") -> bytes:
    """The header of a JPEG: start, an APP0 segment, `before`, and a frame header (SOF)
    of type `frame` for 3 components; no image data, which no test here decodes."""
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    sof = struct.pack(">BBHBHHB", 0xFF, frame, 17, 8, height, width, 3) + b"\x01\x11\x00" * 3
    return b"\xff\xd8" + app0 + before + sof + b"\xff\xd9"


def png_header(width: int, height: int, depth: int = 8, kind: int = 2) -> bytes:
    """A PNG that is all header: IHDR, an empty IDAT and IEND (no decoder runs on it)."""
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, depth, kind, 0, 0, 0))
        + _chunk(b"IDAT", zlib.compress(b""))
        + _chunk(b"IEND", b"")
    )


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


JPEG = jpeg(1, 1)
PNG = png(1, 1, b"\x00\x00\x00", 3)
GIF = b"GIF89a" + b"\x00" * 30


def chunks(data: bytes) -> list[tuple[bytes, bytes]]:
    """The chunks of a PNG, each checked against its CRC."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    out, at = [], 8
    while at < len(data):
        (size,) = struct.unpack(">I", data[at : at + 4])
        kind, body = data[at + 4 : at + 8], data[at + 8 : at + 8 + size]
        (crc,) = struct.unpack(">I", data[at + 8 + size : at + 12 + size])
        assert crc == zlib.crc32(kind + body) & 0xFFFFFFFF
        out.append((kind, body))
        at += 12 + size
    return out


def test_png_writes_rows_as_given() -> None:
    # two rows of two pixels, with two bytes of padding at the end of each row
    pixels = bytes([255, 0, 0, 0, 255, 0, 9, 9, 0, 0, 255, 255, 255, 255, 9, 9])
    data = png(2, 2, pixels, stride=8)
    found = chunks(data)
    assert [kind for kind, _ in found] == [b"IHDR", b"IDAT", b"IEND"]
    assert struct.unpack(">IIBBBBB", found[0][1]) == (2, 2, 8, 2, 0, 0, 0)
    rows = zlib.decompress(found[1][1])
    assert rows == b"\x00" + pixels[:6] + b"\x00" + pixels[8:14]


@pytest.mark.parametrize(("width", "height", "stride"), [(0, 1, 3), (2, 2, 5), (2, 3, 6)])
def test_png_refuses_pixels_that_do_not_fit(width: int, height: int, stride: int) -> None:
    with pytest.raises(ValueError, match="do not fit"):
        png(width, height, bytes(12), stride)


def test_media_type_comes_from_the_bytes() -> None:
    assert (media_type(JPEG), media_type(PNG), media_type(GIF), media_type(b"")) == (
        "image/jpeg",
        "image/png",
        None,
        None,
    )
    assert media_type(b"\xff\xd8\x00" + JPEG[3:]) is None  # all three signature bytes
    assert media_type(PNG[:7] + b"\x00" + PNG[8:]) is None
    assert Cover(JPEG, "image/jpeg").suffix == ".jpg"
    assert Cover(PNG, "image/png").suffix == ".png"
    with pytest.raises(ValueError, match="JPEG or PNG"):
        Cover(GIF, "image/gif")
    with pytest.raises(ValueError, match="JPEG or PNG"):
        Cover(PNG, "image/jpeg")  # the label must match the bytes


# ---- PDF -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("paper", "size"),
    [("acl2023-hardt-ellipsis.pdf", (990, 1400)), ("joss2021-waskom-seaborn.pdf", (990, 1400))],
)
def test_a_pdf_cover_is_its_first_page(paper: str, size: tuple[int, int]) -> None:
    cover = extract_pdf_cover(CORPUS / "papers" / paper)
    assert cover is not None
    assert cover.media_type == "image/png"
    header = chunks(cover.data)[0][1]
    assert struct.unpack(">II", header[:8]) == size


def test_a_page_of_another_size_is_1400_pixels_on_its_longer_side(tmp_path: Path) -> None:
    path = tmp_path / "small.pdf"
    path.write_bytes(make_pdf([Text("Small", 50, 60)]))  # 600 x 800 points
    cover = extract_pdf_cover(path)
    assert cover is not None
    assert struct.unpack(">II", chunks(cover.data)[0][1][:8]) == (1050, 1400)


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(None, id="missing"),
        pytest.param(b"", id="empty"),
        pytest.param(b"not a pdf", id="not-a-pdf"),
        pytest.param((BROKEN / "password-protected.pdf").read_bytes(), id="password"),
    ],
)
def test_an_unreadable_pdf_gives_no_cover(tmp_path: Path, data: bytes | None) -> None:
    path = tmp_path / "broken.pdf"
    if data is not None:
        path.write_bytes(data)
    assert extract_pdf_cover(path) is None


# ---- EPUB ----------------------------------------------------------------------------------


def epub_with(
    tmp_path: Path,
    image: bytes,
    *,
    properties: str = "cover-image",
    metadata: str = "",
    media: str = "image/jpeg",
) -> Path:
    items = [Item("cover", "images/cover.img", media, properties, content=image, in_spine=False)]
    path = tmp_path / "book.epub"
    path.write_bytes(
        make_epub(
            "<p>x</p>",
            items=items,
            metadata="<dc:title>T</dc:title>" + metadata,
        )
    )
    return path


def test_an_epub_3_cover_image() -> None:
    cover = extract_epub_cover(CORPUS / "epub" / "wells-the-time-machine.epub")
    assert cover is not None
    assert cover.media_type == "image/jpeg"


def test_an_epub_2_cover_meta(tmp_path: Path) -> None:
    path = epub_with(tmp_path, PNG, properties="", metadata='<meta name="cover" content="cover"/>')
    assert extract_epub_cover(path) == Cover(PNG, "image/png")


def test_the_bytes_decide_not_the_manifest(tmp_path: Path) -> None:
    path = epub_with(tmp_path, PNG, media="image/jpeg")
    assert extract_epub_cover(path) == Cover(PNG, "image/png")


@pytest.mark.parametrize(
    ("image", "properties", "metadata"),
    [
        pytest.param(GIF, "cover-image", "", id="gif"),
        pytest.param(JPEG, "", "", id="not-declared"),
        pytest.param(JPEG, "", '<meta name="cover" content="nope"/>', id="meta-names-nothing"),
    ],
)
def test_no_usable_declared_cover_gives_none(
    tmp_path: Path, image: bytes, properties: str, metadata: str
) -> None:
    path = epub_with(tmp_path, image, properties=properties, metadata=metadata)
    assert extract_epub_cover(path) is None


def test_a_cover_over_the_limit_gives_none(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(epub_module, "MAX_COVER", 10)
    assert extract_epub_cover(epub_with(tmp_path, JPEG)) is None


# ---- pixel size (#165, D-579) ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "size"),
    [
        pytest.param(png_header(2560, 1600), (2560, 1600), id="png"),
        pytest.param(png_header(16_000, 16_000, 16, 6), (16_000, 16_000), id="png-16-bit-rgba"),
        pytest.param(PNG, (1, 1), id="png-made-by-png"),
        pytest.param(jpeg(2560, 1600), (2560, 1600), id="jpeg-baseline"),
        pytest.param(jpeg(640, 480, 0xC2), (640, 480), id="jpeg-progressive"),
        pytest.param(jpeg(7, 9, 0xCF), (7, 9), id="jpeg-lossless-arithmetic"),
        pytest.param(
            jpeg(30, 20, before=b"\xff\xc4" + struct.pack(">H", 5) + b"abc"),
            (30, 20),
            id="jpeg-huffman-table-is-not-a-frame",
        ),
        pytest.param(
            jpeg(30, 20, before=b"\xff\xcc" + struct.pack(">H", 6) + b"abcd"),
            (30, 20),
            id="jpeg-arithmetic-table-is-not-a-frame",
        ),
        pytest.param(jpeg(30, 20, before=b"\xff\xff\xff"), (30, 20), id="jpeg-fill-bytes"),
        pytest.param(jpeg(30, 20)[:-8], None, id="jpeg-frame-header-cut-off"),
        pytest.param(jpeg(30, 0), None, id="jpeg-height-defined-later"),
        pytest.param(b"\xff\xd8\xff\xda\x00\x02\xff\xd9", None, id="jpeg-scan-before-a-frame"),
        pytest.param(b"\xff\xd8\xff\xe0\x00\x00" + b"\x00" * 60, None, id="jpeg-bad-length"),
        pytest.param(png_header(0, 5), None, id="png-zero-width"),
        pytest.param(png_header(5, 5)[:20], None, id="png-truncated"),
        pytest.param(GIF, None, id="gif"),
    ],
)
def test_the_pixel_size_comes_from_the_header(data: bytes, size: tuple[int, int] | None) -> None:
    assert pixel_size(data) == size


@given(st.binary(max_size=200))
def test_any_bytes_give_a_size_or_none(data: bytes) -> None:
    for start in (b"", b"\xff\xd8", b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR"):
        size = pixel_size(start + data)
        assert size is None or (size[0] > 0 and size[1] > 0)


@pytest.mark.parametrize("make", [png_header, jpeg, lambda w, h: jpeg(w, h, 0xC2)])
@pytest.mark.parametrize(
    ("width", "height", "kept"),
    [
        (2560, 1600, True),  # the largest store size
        (10_000, 2_500, True),  # at both limits
        (10_001, 100, False),  # a side over 10,000
        (100, 10_001, False),
        (6_000, 5_000, False),  # 30 megapixels
        (5_001, 5_000, False),  # just over 25 megapixels
    ],
)
def test_a_cover_of_too_many_pixels_is_no_cover(
    tmp_path: Path, make: Callable[[int, int], bytes], width: int, height: int, kept: bool
) -> None:
    """A 2 MB PNG can ask ffmpeg for 2 GB per run that opens it (#165)."""
    image = make(width, height)
    assert (extract_epub_cover(epub_with(tmp_path, image)) is not None) is kept


def test_a_cover_whose_size_cannot_be_read_is_no_cover(tmp_path: Path) -> None:
    assert extract_epub_cover(epub_with(tmp_path, jpeg(30, 20)[:-8])) is None
    assert extract_epub_cover(epub_with(tmp_path, b"\xff\xd8\xff\xe0" + b"\x00" * 60)) is None


def test_the_pixel_limits_are_the_decided_ones() -> None:
    assert (cover_module.MAX_COVER_PIXELS, cover_module.MAX_COVER_SIDE) == (25_000_000, 10_000)


def test_a_declared_cover_missing_from_the_zip_gives_none(tmp_path: Path) -> None:
    items = [Item("c", "cover.jpg", "image/jpeg", "cover-image", content=None, in_spine=False)]
    path = tmp_path / "book.epub"
    path.write_bytes(make_epub("<p>x</p>", items=items))
    assert extract_epub_cover(path) is None


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(None, id="missing"),
        pytest.param(b"", id="empty"),
        pytest.param(b"not a zip", id="not-a-zip"),
        pytest.param(
            make_epub("<p>x</p>", extra_files={"META-INF/rights.xml": "<rights/>"}), id="drm"
        ),
    ],
)
def test_an_unreadable_epub_gives_no_cover(tmp_path: Path, data: bytes | None) -> None:
    path = tmp_path / "broken.epub"
    if data is not None:
        path.write_bytes(data)
    assert extract_epub_cover(path) is None


def test_a_cover_whose_address_cannot_be_parsed_gives_none(tmp_path: Path) -> None:
    items = [Item("c", "http://[x", "image/jpeg", "cover-image", content=None, in_spine=False)]
    path = tmp_path / "book.epub"
    path.write_bytes(make_epub("<p>x</p>", items=items))
    assert extract_epub_cover(path) is None


def cover_outcome(folder: Path, data: bytes) -> Cover | PictureFile | None:
    """`extract_epub_cover` on `data`; any exception fails the test (D-313: never raises)."""
    path = folder / "book.epub"
    path.write_bytes(data)
    return extract_epub_cover(path)


@settings(deadline=None)
@given(st.binary(max_size=2000))
def test_any_bytes_give_a_cover_or_none(
    tmp_path_factory: pytest.TempPathFactory, data: bytes
) -> None:
    cover_outcome(tmp_path_factory.mktemp("any"), data)


COVERED = Book(
    items=[
        Item("c1", "c1.xhtml", content=xhtml("<p>x</p>")),
        Item("cover", "cover.jpg", "image/jpeg", "cover-image", content=JPEG, in_spine=False),
    ]
)
PACKAGES = st.sampled_from(
    [
        COVERED.package(),
        COVERED.package().replace('href="cover.jpg"', 'href="http://[x"'),
        COVERED.package().replace('properties="cover-image"', ""),
    ]
)


@settings(deadline=None)
@given(
    PACKAGES,
    st.lists(
        st.tuples(st.integers(0, 2000), st.text(alphabet="<>&;/=\"' ab#:[\x00", max_size=6)),
        max_size=8,
    ),
)
def test_a_damaged_package_gives_a_cover_or_none(
    tmp_path_factory: pytest.TempPathFactory, package: str, inserts: list[tuple[int, str]]
) -> None:
    for position, piece in sorted(inserts, reverse=True):
        at = min(position, len(package))
        package = package[:at] + piece + package[at:]
    files = dict(COVERED.files(), **{"OEBPS/content.opf": package})
    cover = cover_outcome(tmp_path_factory.mktemp("damaged"), pack(files))
    assert cover is None or cover == Cover(JPEG, "image/jpeg")


# ---- GIF and WebP pictures for the player (#581) ---------------------------------------------


def gif(
    width: int, height: int, frames: list[tuple[int, int, int, int]] | None = None, end: bool = True
) -> bytes:
    """A GIF89a of a `width` x `height` logical screen with a two-colour global table and
    one image descriptor (left, top, width, height) a frame, each with one empty data
    sub-block after its code size; no decoder runs on it."""
    data = b"GIF89a" + struct.pack("<HHBBB", width, height, 0x80, 0, 0) + b"\x00" * 6
    data += b"\x21\xf9\x04\x00\x00\x00\x00\x00"  # a graphic control extension
    for left, top, w, h in [(0, 0, width, height)] if frames is None else frames:
        data += b"\x2c" + struct.pack("<HHHHB", left, top, w, h, 0) + b"\x02\x01\x00\x00"
    return data + (b"\x3b" if end else b"")


def _riff(chunk: bytes, payload: bytes) -> bytes:
    body = b"WEBP" + chunk + struct.pack("<I", len(payload)) + payload
    return b"RIFF" + struct.pack("<I", len(body)) + body


def webp_lossy(width: int, height: int) -> bytes:
    """A WebP of one VP8 key frame header (frame tag, start code, 14-bit sides)."""
    return _riff(
        b"VP8 ", b"\x10\x02\x00\x9d\x01\x2a" + struct.pack("<HH", width, height) + bytes(8)
    )


def webp_lossless(width: int, height: int) -> bytes:
    """A WebP of one VP8L header: signature 0x2f, then width - 1 and height - 1 in 14 bits."""
    bits = (width - 1) | (height - 1) << 14
    return _riff(b"VP8L", b"\x2f" + struct.pack("<I", bits) + bytes(4))


def webp_extended(width: int, height: int) -> bytes:
    """A WebP with a VP8X header: flags, reserved, canvas width - 1 and height - 1 in 24 bits."""
    canvas = (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little")
    return _riff(b"VP8X", b"\x10\x00\x00\x00" + canvas)


def test_a_gif_or_webp_is_known_by_its_bytes_and_never_a_cover() -> None:
    assert [
        picture_type(d) for d in (JPEG, PNG, gif(1, 1), webp_lossy(2, 2), webp_lossless(1, 1))
    ] == ["image/jpeg", "image/png", "image/gif", "image/webp", "image/webp"]
    assert picture_type(b"GIF88a" + gif(1, 1)[6:]) is None
    assert picture_type(b"RIFF\x00\x00\x00\x00WAVEfmt ") is None  # a sound, not a picture
    assert picture_type(b'<svg xmlns="http://www.w3.org/2000/svg"/>') is None
    assert (media_type(gif(1, 1)), media_type(webp_lossy(2, 2))) == (None, None)
    assert PictureFile(gif(1, 1), "image/gif").media_type == "image/gif"
    with pytest.raises(ValueError, match="JPEG, PNG, GIF or WebP"):
        PictureFile(gif(1, 1), "image/png")  # the label must match the bytes
    with pytest.raises(ValueError, match="JPEG, PNG, GIF or WebP"):
        PictureFile(b"<svg/>", "image/svg+xml")
    with pytest.raises(ValueError, match="JPEG or PNG"):
        Cover(gif(1, 1), "image/gif")  # output embeds only JPEG or PNG; the app converts (#134)


@pytest.mark.parametrize(
    ("data", "size"),
    [
        pytest.param(gif(640, 480), (640, 480), id="gif"),
        pytest.param(gif(4, 3, [(0, 0, 4, 3), (2, 1, 2, 2)]), (4, 3), id="gif-two-frames"),
        pytest.param(gif(4, 3, [(10, 0, 30, 3)]), (40, 3), id="gif-frame-past-the-screen"),
        pytest.param(gif(0, 0, [(0, 0, 8, 6)]), (8, 6), id="gif-no-screen-size"),
        pytest.param(gif(4, 3, end=False), (4, 3), id="gif-without-trailer"),
        pytest.param(gif(4, 3, []), None, id="gif-no-frame"),
        pytest.param(gif(4, 3)[:30], None, id="gif-frame-header-cut-off"),
        pytest.param(gif(4, 3)[:9], None, id="gif-truncated"),
        pytest.param(gif(0, 0, [(0, 0, 0, 0)]), None, id="gif-zero-size"),
        pytest.param(gif(65_535, 65_535), (65_535, 65_535), id="gif-largest"),
        pytest.param(webp_lossy(2560, 1600), (2560, 1600), id="webp-lossy"),
        pytest.param(webp_lossy(0xC000 | 30, 0x4000 | 20), (30, 20), id="webp-lossy-scale-bits"),
        pytest.param(webp_lossy(0, 5), None, id="webp-lossy-zero-width"),
        pytest.param(webp_lossy(30, 20)[:28], None, id="webp-lossy-truncated"),
        pytest.param(
            webp_lossy(30, 20)[:23] + b"\x00" + webp_lossy(30, 20)[24:],
            None,
            id="webp-lossy-no-start-code",
        ),
        pytest.param(
            webp_lossy(30, 20)[:20] + b"\x11" + webp_lossy(30, 20)[21:],
            None,
            id="webp-lossy-not-a-key-frame",
        ),
        pytest.param(webp_lossless(1, 1), (1, 1), id="webp-lossless-smallest"),
        pytest.param(webp_lossless(16_384, 16_384), (16_384, 16_384), id="webp-lossless-largest"),
        pytest.param(webp_lossless(30, 20)[:23], None, id="webp-lossless-truncated"),
        pytest.param(
            webp_lossless(30, 20)[:20] + b"\x2e" + webp_lossless(30, 20)[21:],
            None,
            id="webp-lossless-bad-signature",
        ),
        pytest.param(
            _riff(b"VP8L", b"\x2f" + struct.pack("<I", 29 | 19 << 14 | 1 << 29) + bytes(4)),
            None,
            id="webp-lossless-unknown-version",
        ),
        pytest.param(webp_extended(2560, 1600), (2560, 1600), id="webp-extended"),
        pytest.param(webp_extended(1 << 24, 1), (1 << 24, 1), id="webp-extended-largest"),
        pytest.param(webp_extended(30, 20)[:28], None, id="webp-extended-truncated"),
        pytest.param(b"RIFF\x00\x00\x00\x00WEBPVP8Z" + bytes(20), None, id="webp-unknown-chunk"),
    ],
)
def test_a_gif_or_webp_size_comes_from_its_header(
    data: bytes, size: tuple[int, int] | None
) -> None:
    assert pixel_size(data) == size


@given(st.binary(max_size=200))
def test_any_bytes_after_a_gif_or_webp_start_give_a_size_or_none(data: bytes) -> None:
    for start in (
        b"GIF89a",
        b"GIF87a",
        b"RIFF\x00\x00\x00\x00WEBPVP8 ",
        b"RIFF1234WEBPVP8L",
        b"RIFF1234WEBPVP8X",
    ):
        size = pixel_size(start + data)
        assert size is None or (size[0] > 0 and size[1] > 0)


@pytest.mark.parametrize(
    "make", [gif, webp_lossy, webp_lossless, webp_extended], ids=lambda f: f.__name__
)
@pytest.mark.parametrize(
    ("width", "height", "kept"),
    [
        (2560, 1600, True),
        (10_000, 2_500, True),  # at both limits
        (10_001, 100, False),
        (100, 10_001, False),
        (5_001, 5_000, False),  # just over 25 megapixels
    ],
)
def test_a_gif_or_webp_is_held_to_the_cover_limits(
    make: Callable[[int, int], bytes], width: int, height: int, kept: bool
) -> None:
    assert small_enough(make(width, height)) is kept


def _gif_of(frames: int, sub_blocks: int) -> bytes:
    """A 2 x 2 GIF of `frames` frames, the first with `sub_blocks` one-byte sub-blocks."""
    head = gif(2, 2, [])[:-1]
    frame = b"\x2c" + struct.pack("<HHHHB", 0, 0, 2, 2, 0) + b"\x02"
    first = frame + b"\x01\x00" * sub_blocks + b"\x00"
    return head + first + (frame + b"\x01\x00\x00") * (frames - 1) + b"\x3b"


def test_a_gif_walk_stops_at_its_caps() -> None:
    """A hostile GIF of one-byte sub-blocks must not cost a request seconds (#581)."""
    blocks, sub_blocks = cover_module.MAX_GIF_BLOCKS, cover_module.MAX_GIF_SUB_BLOCKS
    assert (blocks, sub_blocks) == (10_000, 100_000)
    # the graphic control extension that `gif` writes is a block and a sub-block too
    assert pixel_size(_gif_of(blocks - 1, 1)) == (2, 2)
    assert pixel_size(_gif_of(blocks, 1)) is None
    assert pixel_size(_gif_of(1, sub_blocks - 3)) == (2, 2)
    assert pixel_size(_gif_of(1, sub_blocks - 2)) is None


def test_a_gif_of_the_largest_size_in_full_sub_blocks_is_read_quickly() -> None:
    """What encoders write: 255-byte sub-blocks, within the sub-block cap at `MAX_COVER`."""
    count = epub_module.MAX_COVER // 256
    assert count < cover_module.MAX_GIF_SUB_BLOCKS
    head = gif(2, 2, [])[:-1] + b"\x2c" + struct.pack("<HHHHB", 0, 0, 2, 2, 0) + b"\x02"
    data = head + (b"\xff" + bytes(255)) * count + b"\x00\x3b"
    assert pixel_size(data) == (2, 2)


# ---- GIF and WebP covers, converted by the app (#134) -----------------------------------------


def test_a_gif_or_webp_cover_is_a_picture_for_the_app_to_convert(tmp_path: Path) -> None:
    """Output embeds only JPEG or PNG, so a GIF or WebP cover comes as a `PictureFile`."""
    still = webp_lossy(30, 20)
    assert extract_epub_cover(epub_with(tmp_path, still, media="image/webp")) == PictureFile(
        still, "image/webp"
    )
    found = extract_epub_cover(epub_with(tmp_path, gif(30, 20), media="image/jpeg"))
    assert found == PictureFile(gif(30, 20), "image/gif")  # the bytes decide
    assert isinstance(found, PictureFile)
    assert (found.suffix, Cover(JPEG, "image/jpeg").suffix) == (".gif", ".jpg")
    assert PictureFile(webp_lossless(1, 1), "image/webp").suffix == ".webp"


def test_a_gif_or_webp_cover_over_the_limits_or_unreadable_is_no_cover(tmp_path: Path) -> None:
    assert extract_epub_cover(epub_with(tmp_path, gif(5_001, 5_000))) is None
    assert extract_epub_cover(epub_with(tmp_path, webp_lossy(10_001, 2))) is None
    assert extract_epub_cover(epub_with(tmp_path, gif(30, 20)[:30])) is None
    assert extract_epub_cover(epub_with(tmp_path, webp_lossy(30, 20)[:28])) is None


def _frames(data: bytes) -> int:
    return data.count(b"\x2c" + struct.pack("<HH", 0, 0))


def test_a_gif_cover_keeps_only_its_first_frame(tmp_path: Path) -> None:
    """ffmpeg reads ahead of the frame it is asked for; a cover of thousands of frames at
    the pixel limit would cost it a decoded canvas each (#581's note)."""
    many = gif(4, 3, [(0, 0, 4, 3)] * 500)
    found = extract_epub_cover(epub_with(tmp_path, many))
    assert isinstance(found, PictureFile)
    assert found.data == gif(4, 3)  # the header, the extension, one frame, the trailer
    assert first_frame(gif(4, 3)) == gif(4, 3)
    assert first_frame(gif(4, 3, end=False)) == gif(4, 3)
    assert _frames(first_frame(many) or b"") == 1


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(gif(4, 3, []), id="no-frame"),
        pytest.param(gif(4, 3)[:-3], id="first-frame-cut-off"),
        pytest.param(gif(4, 3)[:-1][:-1] + b"\x01", id="first-frame-data-cut-off"),
        pytest.param(gif(4, 3)[:19] + b"\x99" + gif(4, 3)[20:], id="unknown-block"),
        pytest.param(b"GIF89a\x04", id="truncated"),
    ],
)
def test_a_gif_without_a_whole_first_frame_has_none(data: bytes) -> None:
    assert first_frame(data) is None


def _chunk_of(kind: bytes, payload: bytes) -> bytes:
    return kind + struct.pack("<I", len(payload)) + payload + b"\x00" * (len(payload) % 2)


def _animation(frames: int, extra: bytes = b"") -> bytes:
    """An animated WebP: VP8X with the animation flag, ANIM, `extra`, then `frames` ANMF
    chunks of one VP8L header each, the first with an odd payload, so padded."""
    canvas = (29).to_bytes(3, "little") + (19).to_bytes(3, "little")
    head = _chunk_of(b"VP8X", b"\x02\x00\x00\x00" + canvas) + _chunk_of(b"ANIM", bytes(6))
    frame = _chunk_of(b"ANMF", bytes(16) + _chunk_of(b"VP8L", b"\x2f" + bytes(8)))
    odd = _chunk_of(b"ANMF", bytes(16) + b"\x01")
    body = b"WEBP" + head + extra + (odd + frame * (frames - 1) if frames else b"")
    return b"RIFF" + struct.pack("<I", len(body)) + body


def test_a_webp_animation_keeps_only_its_first_frame() -> None:
    whole = _animation(300)
    kept = first_frame(whole)
    assert kept == _animation(1)
    assert kept is not None
    assert struct.unpack("<I", kept[4:8])[0] == len(kept) - 8
    assert pixel_size(kept) == (30, 20)
    with_exif = _animation(2, _chunk_of(b"EXIF", b"abc"))
    assert first_frame(with_exif) == _animation(1, _chunk_of(b"EXIF", b"abc"))


@pytest.mark.parametrize("data", [webp_lossy(30, 20), webp_lossless(5, 5), webp_extended(30, 20)])
def test_a_still_webp_is_kept_as_it_is(data: bytes) -> None:
    assert first_frame(data) == data
    assert first_frame(JPEG) == JPEG


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(_animation(1)[:-5], id="first-frame-cut-off"),
        pytest.param(_animation(0), id="no-frame"),
        pytest.param(_animation(1)[:40], id="chunk-header-cut-off"),
        pytest.param(
            _animation(1, _chunk_of(b"JUNK", b"") * cover_module.MAX_WEBP_CHUNKS),
            id="too-many-chunks",
        ),
    ],
)
def test_a_webp_animation_without_a_whole_first_frame_has_none(data: bytes) -> None:
    assert first_frame(data) is None


@given(st.binary(max_size=200))
def test_any_bytes_give_a_first_frame_or_none(data: bytes) -> None:
    for start in (b"GIF89a", b"RIFF\x00\x00\x00\x00WEBPVP8X"):
        kept = first_frame(start + data)
        assert kept is None or picture_type(kept) == picture_type(start + data)


# ---- a declared cover left out, and why (#1397) ---------------------------------------------

SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"></svg>'
BMP = b"BM" + struct.pack("<IHHI", 70, 0, 0, 54) + bytes(60)


@pytest.mark.parametrize(
    ("image", "media", "reason"),
    [
        pytest.param(SVG, "image/svg+xml", DropReason.UNSUPPORTED, id="svg"),
        pytest.param(BMP, "image/bmp", DropReason.UNSUPPORTED, id="bmp"),
        pytest.param(b"a cover in words", "image/jpeg", DropReason.UNSUPPORTED, id="text"),
        pytest.param(png_header(20_000, 20_000), "image/png", DropReason.TOO_LARGE, id="png-huge"),
        pytest.param(gif(5_001, 5_000), "image/gif", DropReason.TOO_LARGE, id="gif-megapixels"),
        pytest.param(jpeg(30, 20)[:-8], "image/jpeg", DropReason.DAMAGED, id="jpeg-no-header"),
        pytest.param(gif(30, 20)[:-2], "image/gif", DropReason.DAMAGED, id="gif-cut-in-frame"),
        pytest.param(gif(30, 20)[:30], "image/gif", DropReason.DAMAGED, id="gif-no-frame"),
        pytest.param(b"", "image/jpeg", DropReason.DAMAGED, id="empty"),
    ],
)
def test_a_declared_cover_left_out_says_why(
    tmp_path: Path, image: bytes, media: str, reason: DropReason
) -> None:
    path = epub_with(tmp_path, image, media=media)
    assert find_epub_cover(path) == CoverDropped(reason)
    assert extract_epub_cover(path) is None


def test_a_declared_cover_over_the_byte_limit_is_too_large(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(epub_module, "MAX_COVER", 10)
    assert find_epub_cover(epub_with(tmp_path, JPEG)) == CoverDropped(DropReason.TOO_LARGE)


def test_a_declared_cover_missing_from_the_zip_is_damaged(tmp_path: Path) -> None:
    items = [Item("c", "cover.jpg", "image/jpeg", "cover-image", content=None, in_spine=False)]
    path = tmp_path / "book.epub"
    path.write_bytes(make_epub("<p>x</p>", items=items))
    assert find_epub_cover(path) == CoverDropped(DropReason.DAMAGED)


def test_a_cover_member_that_cannot_be_unpacked_is_damaged(tmp_path: Path) -> None:
    path = epub_with(tmp_path, JPEG)
    path.write_bytes(set_method(path.read_bytes(), "OEBPS/images/cover.img", 99))
    assert find_epub_cover(path) == CoverDropped(DropReason.DAMAGED)


@pytest.mark.parametrize(
    ("properties", "metadata"),
    [
        pytest.param("", "", id="not-declared"),
        pytest.param("", '<meta name="cover" content="nope"/>', id="meta-names-nothing"),
    ],
)
def test_no_declared_cover_reports_nothing(tmp_path: Path, properties: str, metadata: str) -> None:
    path = epub_with(tmp_path, JPEG, properties=properties, metadata=metadata)
    assert find_epub_cover(path) is None


def test_an_unreadable_epub_reports_nothing(tmp_path: Path) -> None:
    path = tmp_path / "broken.epub"
    path.write_bytes(b"not a zip")
    assert find_epub_cover(path) is None
    assert find_epub_cover(tmp_path / "missing.epub") is None


def test_a_usable_cover_is_found_as_before(tmp_path: Path) -> None:
    assert find_epub_cover(epub_with(tmp_path, JPEG)) == Cover(JPEG, "image/jpeg")
    assert find_epub_cover(epub_with(tmp_path, PNG, media="image/png")) == Cover(PNG, "image/png")
    found = find_epub_cover(epub_with(tmp_path, gif(30, 20), media="image/gif"))
    assert found == PictureFile(gif(30, 20), "image/gif")


@settings(deadline=None)
@given(st.binary(max_size=600))
def test_any_cover_bytes_give_a_cover_a_reason_or_nothing(
    tmp_path_factory: pytest.TempPathFactory, data: bytes
) -> None:
    for start in (b"", JPEG[:3], PNG[:8], b"GIF89a"):
        path = epub_with(tmp_path_factory.mktemp("any"), start + data)
        found = find_epub_cover(path)
        assert isinstance(found, Cover | PictureFile | CoverDropped)
        expected = None if isinstance(found, CoverDropped) else found
        assert extract_epub_cover(path) == expected
