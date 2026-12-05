"""The cover in the audio job (#73, OU-01, D-313): the file's own cover is written to the
working folder and goes into every MP3 and the M4B. A file without one, a cover that cannot
be read, and a full disk while writing it all give an audiobook without a cover, never a
failed job (tests.md: fault injection for file writing)."""

from __future__ import annotations

import errno
import struct
import subprocess
import zipfile
from pathlib import Path

import pytest
from audio_fakes import FakeVoice
from epub_maker import Item, make_epub
from output_helpers import ffmpeg_exe, streams
from pdf_maker import Text, make_pdf

from sci2audio.app import JobSettings, run_audio_job
from sci2audio.app import audio as audio_module
from sci2audio.app import files as files_module
from sci2audio.extraction import Cover, CoverDropped, DropReason
from sci2audio.output import OutputSettings, find_ffmpeg
from sci2audio.output.ffmpeg import Ffmpeg, FfmpegTimeoutError

CORPUS = Path(__file__).resolve().parents[1] / "corpus"
TIME_MACHINE = CORPUS / "epub" / "wells-the-time-machine.epub"


def cover_jpeg() -> bytes:
    """A real JPEG for ffmpeg to embed: the corpus EPUB's own cover."""
    with zipfile.ZipFile(TIME_MACHINE) as archive:
        return archive.read("epub/images/cover.jpg")


def small_epub(folder: Path, cover: bytes | None = None, media: str = "image/jpeg") -> Path:
    items = []
    if cover is not None:
        items.append(Item("cover", "cover.jpg", media, "cover-image", cover, False))
    path = folder / "book.epub"
    path.write_bytes(make_epub("<p>A short book.</p><p>It has two lines.</p>", items=items))
    return path


def small_pdf(folder: Path) -> Path:
    path = folder / "note.pdf"
    path.write_bytes(make_pdf([Text("A short note.", 72, 100, size=11)]))
    return path


def run(source: Path, folder: Path, overwrite: bool = False):  # type: ignore[no-untyped-def]
    settings = JobSettings(output_folder=folder / "out")
    voice = FakeVoice().source()
    return run_audio_job(
        source,
        settings,
        folder / "work",
        voice=voice,
        overwrite=overwrite,
        output_settings=OutputSettings(),  # the cover goes into the M4B too
    )


def covers(folder: Path) -> list[str]:
    return sorted(p.name for p in (folder / "work").iterdir() if "cover" in p.name)


def has_cover(path: Path) -> bool:
    return any("attached pic" in line for line in streams(path))


def test_an_epub_cover_goes_into_every_file(tmp_path: Path) -> None:
    image = cover_jpeg()
    job = run(small_epub(tmp_path, image), tmp_path)
    assert covers(tmp_path) == ["cover.jpg"]
    assert (tmp_path / "work" / "cover.jpg").read_bytes() == image
    assert job.written.m4b is not None
    assert has_cover(job.written.m4b)
    assert job.written.mp3s
    assert all(has_cover(mp3) for mp3 in job.written.mp3s)


def test_a_pdf_cover_is_its_first_page_as_png(tmp_path: Path) -> None:
    job = run(small_pdf(tmp_path), tmp_path)
    assert covers(tmp_path) == ["cover.png"]
    assert (tmp_path / "work" / "cover.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert job.written.m4b is not None
    assert has_cover(job.written.m4b)


def test_an_epub_without_a_cover_gives_files_without_one(tmp_path: Path) -> None:
    job = run(small_epub(tmp_path), tmp_path)
    assert covers(tmp_path) == []
    assert job.written.m4b is not None
    assert not has_cover(job.written.m4b)


def test_a_cover_left_by_an_earlier_run_is_never_used(tmp_path: Path) -> None:
    run(small_pdf(tmp_path), tmp_path)
    assert covers(tmp_path) == ["cover.png"]
    run(small_epub(tmp_path, cover_jpeg()), tmp_path)
    assert covers(tmp_path) == ["cover.jpg"]
    job = run(small_epub(tmp_path), tmp_path, overwrite=True)
    assert covers(tmp_path) == []
    assert job.written.m4b is not None
    assert not has_cover(job.written.m4b)


DAMAGED = [
    pytest.param(b"\xff\xd8\xff" + b"junk" * 100, id="jpeg-signature-then-junk"),
    pytest.param(b"\x89PNG\r\n\x1a\n" + b"junk" * 100, id="png-signature-then-junk"),
    pytest.param(None, id="jpeg-cut-to-2000-bytes"),
]


@pytest.mark.parametrize("image", DAMAGED)
def test_a_damaged_cover_is_dropped_before_any_speech(tmp_path: Path, image: bytes | None) -> None:
    """A good signature over damaged data passes `Cover`; ffmpeg would refuse it at the
    first MP3, after all the speech. It is checked first and left out (D-313)."""
    data = cover_jpeg()[:2000] if image is None else image
    seen: list[list[str]] = []

    def watch(text: str) -> bool:  # called before each chunk is spoken
        seen.append(covers(tmp_path))
        return False

    settings = JobSettings(output_folder=tmp_path / "out")
    job = run_audio_job(
        small_epub(tmp_path, data),
        settings,
        tmp_path / "work",
        voice=FakeVoice(watch).source(),
        output_settings=OutputSettings(),
    )
    assert seen
    assert seen[0] == []  # gone before the first chunk was spoken
    assert covers(tmp_path) == []
    assert job.written.m4b is not None
    assert not has_cover(job.written.m4b)
    assert all(not has_cover(mp3) for mp3 in job.written.mp3s)


def test_a_cover_ffmpeg_can_decode_is_kept(tmp_path: Path) -> None:
    (tmp_path / "cover.jpg").write_bytes(cover_jpeg())
    assert (
        audio_module.usable_cover(tmp_path / "cover.jpg", find_ffmpeg()) == tmp_path / "cover.jpg"
    )
    assert audio_module.usable_cover(None, find_ffmpeg()) is None
    assert audio_module.usable_cover(tmp_path / "cover.jpg", tmp_path / "no-ffmpeg") is None
    assert not (tmp_path / "cover.jpg").exists()


def test_a_cover_function_that_fails_gives_no_cover(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(path: Path) -> Cover | None:
        raise RuntimeError("a bug in the cover code")

    monkeypatch.setitem(audio_module.COVERS, ".epub", broken)  # type: ignore[index]
    job = run(small_epub(tmp_path, cover_jpeg()), tmp_path)
    assert covers(tmp_path) == []
    assert job.written.m4b is not None
    assert not has_cover(job.written.m4b)


def test_a_full_disk_while_writing_the_cover_gives_no_cover_and_no_half_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = files_module._write_partial

    def full(partial: Path, content: str | bytes) -> None:
        if "cover" in partial.name:
            assert isinstance(content, bytes)
            real(partial, content[: len(content) // 2])
            raise OSError(errno.ENOSPC, "No space left on device")
        real(partial, content)

    monkeypatch.setattr(files_module, "_write_partial", full)
    job = run(small_epub(tmp_path, cover_jpeg()), tmp_path)
    assert covers(tmp_path) == []  # neither the cover nor its partial file
    assert job.written.m4b is not None
    assert not has_cover(job.written.m4b)
    assert job.record.is_file()


def test_a_file_type_without_covers_gives_none(tmp_path: Path) -> None:
    (tmp_path / "work").mkdir()
    (tmp_path / "work" / "cover.png").write_bytes(b"old")
    assert audio_module.write_cover(tmp_path / "notes.md", tmp_path / "work") is None
    assert covers(tmp_path) == []


def test_bytes_are_written_whole_and_an_existing_file_only_when_asked(tmp_path: Path) -> None:
    target = tmp_path / "data.bin"
    files_module.write_bytes_atomically(target, b"\x00\xff\r\n", overwrite=False)
    assert target.read_bytes() == b"\x00\xff\r\n"  # as given: no line-end translation
    with pytest.raises(FileExistsError):
        files_module.write_bytes_atomically(target, b"new", overwrite=False)
    files_module.write_bytes_atomically(target, b"new", overwrite=True)
    assert target.read_bytes() == b"new"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["data.bin"]


# ---- GIF and WebP covers, converted to PNG (#134) -------------------------------------------


def real_gif(width: int, height: int, frames: list[int]) -> bytes:
    """A GIF that decoders read: a red and blue global table and a frame of one colour
    index each. Every pixel's code follows a clear code, so the codes stay 3 bits."""
    data = (
        b"GIF89a" + struct.pack("<HHBBB", width, height, 0x80, 0, 0) + b"\xff\x00\x00\x00\x00\xff"
    )
    for index in frames:
        bits = sum(((4 | index << 3) << (6 * n)) for n in range(width * height))
        bits |= 5 << (6 * width * height)  # the end code
        lzw = bits.to_bytes((6 * width * height + 3 + 7) // 8, "little")
        blocks = b"".join(
            bytes([len(lzw[at : at + 255])]) + lzw[at : at + 255] for at in range(0, len(lzw), 255)
        )
        data += b"\x21\xf9\x04\x00\x0a\x00\x00\x00"  # a tenth of a second a frame
        data += b"\x2c" + struct.pack("<HHHHB", 0, 0, width, height, 0) + b"\x02" + blocks + b"\x00"
    return data + b"\x3b"


# made with the bundled ffmpeg and libwebp from a red 8 x 6 picture (the animation: red, then
# blue), since no encoder for WebP comes with every ffmpeg build
WEBP_LOSSLESS = bytes.fromhex(
    "5249464620000000574542505650384c140000002f074001000710f58ffe070082f0bf6d22a2ff21"
)
WEBP_LOSSY = bytes.fromhex(
    "52494646340000005745425056503820280000009001009d012a0800060007409625a00274ba0003"
    "9800fee50af827a9728ffe378f02bc9763a00000"
)
WEBP_ANIMATION = bytes.fromhex(
    "524946468c00000057454250565038580a00000002000000070000050000414e494d06000000ffff"
    "ffff0000414e4d462c000000000000000000070000050000f40100025650384c140000002f074001"
    "000710fd8ffe070082f0bf6d22a2ff21414e4d462c000000000000000000070000050000f4010000"
    "5650384c140000002f074001000710d1fffe070082f0bf6d22a2ff21"
)
CONVERTED = [
    pytest.param(real_gif(8, 6, [0]), "image/gif", id="gif"),
    pytest.param(real_gif(8, 6, [0, 1, 1]), "image/gif", id="gif-animation"),
    pytest.param(WEBP_LOSSLESS, "image/webp", id="webp-lossless"),
    pytest.param(WEBP_LOSSY, "image/webp", id="webp-lossy"),
    pytest.param(WEBP_ANIMATION, "image/webp", id="webp-animation"),
]


def first_pixel(png: Path) -> tuple[int, int, int]:
    result = subprocess.run(
        [ffmpeg_exe(), "-v", "error", "-i", str(png), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True,
        check=True,
    )
    red, green, blue = result.stdout[:3]
    return red, green, blue


def png_cover(path: Path) -> bool:
    return any("attached pic" in line and "png" in line for line in streams(path))


@pytest.mark.parametrize(("image", "media"), CONVERTED)
def test_a_gif_or_webp_cover_goes_into_every_file_as_png(
    tmp_path: Path, image: bytes, media: str
) -> None:
    job = run(small_epub(tmp_path, image, media), tmp_path)
    assert covers(tmp_path) == ["cover.png"]  # the GIF or WebP itself is gone
    cover = tmp_path / "work" / "cover.png"
    assert cover.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    red, green, blue = first_pixel(cover)
    assert red > 200
    assert green < 60
    assert blue < 60
    assert job.written.m4b is not None
    assert png_cover(job.written.m4b)
    assert job.written.mp3s
    assert all(png_cover(mp3) for mp3 in job.written.mp3s)


def _gif_with_a_bad_code_size() -> bytes:
    """Whole blocks, so it passes extraction's checks, but a code size of 15 bits, which
    no LZW decoder starts from: only ffmpeg finds the damage (#134)."""
    good = real_gif(8, 6, [0])
    at = 13 + 6 + 8 + 10  # header, table, extension, descriptor
    return good[:at] + b"\x0f" + good[at + 1 :]


def _gif_too_large() -> bytes:
    good = real_gif(8, 6, [0])
    return good[:6] + struct.pack("<HH", 5_001, 5_000) + good[10:]


DAMAGED_PICTURES = [
    pytest.param(_gif_with_a_bad_code_size(), id="gif-bad-code-size"),
    pytest.param(real_gif(8, 6, [0])[:-12] + b"\x00\x3b", id="gif-data-cut-short"),
    pytest.param(WEBP_LOSSLESS[:25] + b"\x55" * 15, id="webp-lossless-junk"),
    pytest.param(WEBP_LOSSY[:40], id="webp-lossy-cut-short"),
    pytest.param(WEBP_ANIMATION[:80], id="webp-animation-first-frame-cut-short"),
    pytest.param(_gif_too_large(), id="gif-over-the-pixel-limit"),
]


@pytest.mark.parametrize("image", DAMAGED_PICTURES)
def test_a_damaged_gif_or_webp_cover_gives_no_cover_and_a_finished_job(
    tmp_path: Path, image: bytes
) -> None:
    job = run(small_epub(tmp_path, image, "image/gif"), tmp_path)
    assert covers(tmp_path) == []  # neither the picture nor a half-made PNG
    assert job.written.m4b is not None
    assert not has_cover(job.written.m4b)
    assert all(not has_cover(mp3) for mp3 in job.written.mp3s)
    assert job.record.is_file()


def test_a_converted_cover_is_the_same_png_each_run(tmp_path: Path) -> None:
    """The cover's SHA-256 is in each chapter's fingerprint: a resumed job must find the
    chapters it made, so the conversion must not vary."""
    made = []
    for run_number in range(2):
        work = tmp_path / str(run_number)
        work.mkdir()
        (work / "cover.webp").write_bytes(WEBP_ANIMATION)
        cover = audio_module.usable_cover(work / "cover.webp", find_ffmpeg())
        assert cover == work / "cover.png"
        assert sorted(p.name for p in work.iterdir()) == ["cover.png"]
        made.append((work / "cover.png").read_bytes())
    assert made[0] == made[1]


def test_a_conversion_that_fails_leaves_nothing(tmp_path: Path) -> None:
    (tmp_path / "cover.gif").write_bytes(real_gif(8, 6, [0]))
    assert audio_module.usable_cover(tmp_path / "cover.gif", tmp_path / "no-ffmpeg") is None
    assert list(tmp_path.iterdir()) == []


def test_a_picture_or_half_made_png_from_an_earlier_run_is_removed(tmp_path: Path) -> None:
    work = tmp_path / "work"
    work.mkdir()
    for name in ("cover.gif", "cover.webp", ".cover.png.partial"):
        (work / name).write_bytes(b"old")
    assert audio_module.write_cover(tmp_path / "notes.md", work) is None
    assert list(work.iterdir()) == []


def test_a_converted_cover_over_the_size_limit_is_dropped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A PNG can be far larger than the GIF or WebP it came from; output and the player
    hold covers to `MAX_COVER` bytes (#134)."""
    (tmp_path / "cover.webp").write_bytes(WEBP_LOSSLESS)
    converted = audio_module.usable_cover(tmp_path / "cover.webp", find_ffmpeg())
    assert converted is not None
    size = converted.stat().st_size
    converted.unlink()  # as `write_cover` removes it before each run
    (tmp_path / "cover.webp").write_bytes(WEBP_LOSSLESS)
    monkeypatch.setattr(audio_module, "MAX_COVER", size - 1)
    assert audio_module.usable_cover(tmp_path / "cover.webp", find_ffmpeg()) is None
    assert list(tmp_path.iterdir()) == []
    monkeypatch.setattr(audio_module, "MAX_COVER", size)
    (tmp_path / "cover.webp").write_bytes(WEBP_LOSSLESS)
    assert audio_module.usable_cover(tmp_path / "cover.webp", find_ffmpeg()) == converted


def _hanging(limits: list[float | None]):  # type: ignore[no-untyped-def]
    """`Ffmpeg.run` as if ffmpeg had hung until its time limit; a conversion has started
    its partial PNG by then."""

    def run(self: Ffmpeg, args, feed=()):  # type: ignore[no-untyped-def]
        limits.append(self.timeout)
        if "-y" in args:
            Path(args[-1]).write_bytes(b"\x89PNG\r\n\x1a\n half")
        raise FfmpegTimeoutError(self.timeout or 0.0)

    return run


def test_a_cover_check_over_its_time_limit_gives_no_cover(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A cover over the limit counts as a damaged one: no cover, the job goes on (#1400)."""
    limits: list[float | None] = []
    monkeypatch.setattr(Ffmpeg, "run", _hanging(limits))
    (tmp_path / "cover.jpg").write_bytes(cover_jpeg())
    assert audio_module.usable_cover(tmp_path / "cover.jpg", find_ffmpeg()) is None
    assert list(tmp_path.iterdir()) == []
    assert limits == [audio_module.COVER_SECONDS]


def test_a_conversion_over_its_time_limit_leaves_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    limits: list[float | None] = []
    monkeypatch.setattr(Ffmpeg, "run", _hanging(limits))
    (tmp_path / "cover.gif").write_bytes(real_gif(8, 6, [0]))
    assert audio_module.usable_cover(tmp_path / "cover.gif", find_ffmpeg()) is None
    assert list(tmp_path.iterdir()) == []  # no GIF, no partial PNG, no cover.png
    assert limits == [audio_module.COVER_SECONDS]


# ---- a declared cover left out, and why (#1397) ---------------------------------------------


def test_a_cover_ffmpeg_cannot_decode_is_reported_damaged(tmp_path: Path) -> None:
    job = run(small_epub(tmp_path, cover_jpeg()[:2000]), tmp_path)
    assert job.cover_dropped == CoverDropped(DropReason.DAMAGED)
    assert job.written.m4b is not None
    assert not has_cover(job.written.m4b)


def test_a_converted_cover_over_the_size_limit_is_reported_too_large(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(audio_module, "MAX_COVER", 10)
    job = run(small_epub(tmp_path, WEBP_LOSSLESS, "image/webp"), tmp_path)
    assert job.cover_dropped == CoverDropped(DropReason.TOO_LARGE)
    assert covers(tmp_path) == []
    assert job.record.is_file()


@pytest.mark.parametrize(
    ("image", "reason"),
    [
        pytest.param(b"<svg/>", DropReason.UNSUPPORTED, id="svg"),
        pytest.param(_gif_too_large(), DropReason.TOO_LARGE, id="gif-over-the-pixel-limit"),
        pytest.param(_gif_with_a_bad_code_size(), DropReason.DAMAGED, id="gif-bad-code-size"),
    ],
)
def test_a_cover_dropped_before_or_in_the_conversion_says_why(
    tmp_path: Path, image: bytes, reason: DropReason
) -> None:
    job = run(small_epub(tmp_path, image, "image/gif"), tmp_path)
    assert job.cover_dropped == CoverDropped(reason)
    assert job.record.is_file()


def test_a_cover_function_that_fails_reports_a_damaged_cover(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(path: Path) -> Cover | None:
        raise RuntimeError("a bug in the cover code")

    monkeypatch.setitem(audio_module.COVERS, ".epub", broken)  # type: ignore[index]
    job = run(small_epub(tmp_path, cover_jpeg()), tmp_path)
    assert job.cover_dropped == CoverDropped(DropReason.DAMAGED)


def test_a_cover_that_cannot_be_written_reports_a_damaged_cover(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(target: Path, content: bytes, *, overwrite: bool) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(audio_module, "write_bytes_atomically", full)
    job = run(small_epub(tmp_path, cover_jpeg()), tmp_path)
    assert job.cover_dropped == CoverDropped(DropReason.DAMAGED)


def test_a_pdf_whose_rendered_cover_ffmpeg_refuses_reports_it_damaged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(path: Path) -> Cover:
        return Cover(b"\x89PNG\r\n\x1a\n" + b"junk" * 100, "image/png")

    monkeypatch.setitem(audio_module.COVERS, ".pdf", refused)  # type: ignore[index]
    job = run(small_pdf(tmp_path), tmp_path)
    assert job.cover_dropped == CoverDropped(DropReason.DAMAGED)


def test_a_book_with_its_cover_or_without_one_reports_nothing(tmp_path: Path) -> None:
    markdown = tmp_path / "notes.md"
    markdown.write_text("# Notes\n\nA short note. It has two sentences.\n", encoding="utf-8")
    for n, source in enumerate(
        [
            lambda folder: small_epub(folder, cover_jpeg()),
            small_epub,
            small_pdf,
            lambda folder: markdown,
        ]
    ):
        folder = tmp_path / str(n)
        folder.mkdir()
        job = run(source(folder), folder)
        assert job.cover_dropped is None, n
