"""A Markdown file opened by path keeps the pictures it names (#579): each JPEG or PNG a
relative path names inside the file's own folder is copied into the project data folder,
under the D-310 checks and the figures limit; every picture left out is named with why."""

from __future__ import annotations

import errno
import os
import struct
import sys
from pathlib import Path

import pytest
from test_extraction_cover import gif, webp_lossy

from sci2audio.app import pictures
from sci2audio.app.pictures import (
    PICTURES_FOLDER,
    PICTURES_LIMIT,
    has_picture,
    keep_pictures,
    picture_name,
    read_picture,
)
from sci2audio.core import Content
from sci2audio.extraction import extract_markdown, extract_text
from sci2audio.extraction.cover import png
from sci2audio.extraction.epub import MAX_COVER

pytestmark = pytest.mark.timeout(60)

PNG = png(2, 1, b"\x00\x00\x00\xff\xff\xff", 6)


def jpeg(width: int = 3, height: int = 2) -> bytes:
    """A JPEG's header: start, APP0, a frame header, end; no decoder runs on it."""
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    sof = struct.pack(">BBHBHHB", 0xFF, 0xC0, 17, 8, height, width, 3) + b"\x01\x11\x00" * 3
    return b"\xff\xd8" + app0 + sof + b"\xff\xd9"


def paper(folder: Path, *refs: str) -> Path:
    """A Markdown file in `folder` naming each picture in `refs`, alt text "Picture N"."""
    folder.mkdir(parents=True, exist_ok=True)
    body = "\n\n".join(f"![Picture {n}]({ref})" for n, ref in enumerate(refs, 1))
    source = folder / "paper.md"
    source.write_text(f"# Paper\n\nSome text here.\n\n{body}\n\nMore text.\n", encoding="utf-8")
    return source


def content_of(source: Path) -> Content:
    return extract_markdown(source)


def document_id(content: Content) -> str:
    return content.source.sha256[:16]


def test_relative_jpeg_and_png_pictures_are_copied(tmp_path: Path) -> None:
    source = paper(tmp_path / "in", "chart.png", "pics/photo.jpg")
    (tmp_path / "in" / "chart.png").write_bytes(PNG)
    (tmp_path / "in" / "pics").mkdir()
    (tmp_path / "in" / "pics" / "photo.jpg").write_bytes(jpeg())
    work = tmp_path / "work"
    work.mkdir()
    content = content_of(source)
    kept = keep_pictures(source, content, work)
    assert kept.kept == ("chart.png", "pics/photo.jpg")
    assert kept.left_out == ()
    doc = document_id(content)
    assert read_picture(work, doc, "chart.png") == (PNG, "image/png")
    assert read_picture(work, doc, "pics/photo.jpg") == (jpeg(), "image/jpeg")
    assert has_picture(work, doc, "chart.png")
    names = sorted(p.name for p in (work / PICTURES_FOLDER).iterdir())
    assert names == sorted([picture_name(doc, "chart.png"), picture_name(doc, "pics/photo.jpg")])
    # the source folder is only read
    assert sorted(p.name for p in (tmp_path / "in").iterdir()) == ["chart.png", "paper.md", "pics"]


def test_a_picture_named_twice_is_copied_once(tmp_path: Path) -> None:
    source = paper(tmp_path / "in", "chart.png", "chart.png")
    (tmp_path / "in" / "chart.png").write_bytes(PNG)
    work = tmp_path / "work"
    work.mkdir()
    kept = keep_pictures(source, content_of(source), work)
    assert kept.kept == ("chart.png",)
    assert len(list((work / PICTURES_FOLDER).iterdir())) == 1


def test_the_name_is_the_documents_and_the_refs() -> None:
    assert picture_name("a" * 16, "x.png") != picture_name("b" * 16, "x.png")
    assert picture_name("a" * 16, "x.png") != picture_name("a" * 16, "y.png")
    assert len(picture_name("a" * 16, "x.png")) == 32


def _left_out(tmp_path: Path) -> tuple[tuple[str, str], ...]:
    """What `paper.md` in `tmp_path / "in"` leaves out; it keeps nothing."""
    source = tmp_path / "in" / "paper.md"
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    kept = keep_pictures(source, content_of(source), work)
    assert kept.kept == ()
    assert not any((work / PICTURES_FOLDER).glob("*"))
    return kept.left_out


def test_a_path_outside_the_files_folder_is_refused(tmp_path: Path) -> None:
    paper(tmp_path / "in", "../secret.png")
    (tmp_path / "secret.png").write_bytes(PNG)
    ((ref, why),) = _left_out(tmp_path)
    assert ref == "../secret.png"
    assert why == pictures.OUTSIDE


def test_a_web_address_is_refused_and_never_fetched(tmp_path: Path) -> None:
    paper(tmp_path / "in", "https://example.org/chart.png")
    ((ref, why),) = _left_out(tmp_path)
    assert ref == "https://example.org/chart.png"
    assert why == pictures.ADDRESS


@pytest.mark.skipif(sys.platform == "win32", reason="symbolic links need rights on Windows")
@pytest.mark.parametrize("where", ["file", "folder"])
def test_a_link_is_refused(tmp_path: Path, where: str) -> None:
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere" / "chart.png").write_bytes(PNG)
    if where == "file":
        paper(tmp_path / "in", "chart.png")
        (tmp_path / "in" / "chart.png").symlink_to(tmp_path / "elsewhere" / "chart.png")
    else:
        paper(tmp_path / "in", "pics/chart.png")
        (tmp_path / "in" / "pics").symlink_to(tmp_path / "elsewhere")
    ((_ref, why),) = _left_out(tmp_path)
    assert why == pictures.LINK


def test_a_folder_is_not_a_picture(tmp_path: Path) -> None:
    paper(tmp_path / "in", "chart.png")
    (tmp_path / "in" / "chart.png").mkdir()
    ((_ref, why),) = _left_out(tmp_path)
    assert why == pictures.NOT_A_FILE


def test_a_file_that_is_not_a_jpeg_or_png_is_refused(tmp_path: Path) -> None:
    paper(tmp_path / "in", "chart.png", "anim.gif")
    (tmp_path / "in" / "chart.png").write_bytes(b"<svg xmlns='http://www.w3.org/2000/svg'/>")
    (tmp_path / "in" / "anim.gif").write_bytes(b"GIF89a" + b"\x00" * 20)
    left = _left_out(tmp_path)
    assert left == (("chart.png", pictures.NOT_A_PICTURE), ("anim.gif", pictures.NOT_A_PICTURE))


def test_a_well_formed_gif_or_webp_is_refused_though_an_epub_may_show_one(
    tmp_path: Path,
) -> None:
    # The player shows an EPUB's GIF and WebP pictures (#581), but a Markdown file's copies
    # stay JPEG or PNG (#579): the widened check must not reach the command line's copies.
    paper(tmp_path / "in", "anim.gif", "photo.webp")
    (tmp_path / "in" / "anim.gif").write_bytes(gif(30, 20))
    (tmp_path / "in" / "photo.webp").write_bytes(webp_lossy(30, 20))
    left = _left_out(tmp_path)
    assert left == (("anim.gif", pictures.NOT_A_PICTURE), ("photo.webp", pictures.NOT_A_PICTURE))


def test_a_picture_over_the_cover_limits_is_refused(tmp_path: Path) -> None:
    paper(tmp_path / "in", "wide.png", "heavy.png")
    (tmp_path / "in" / "wide.png").write_bytes(jpeg(20_000, 10))
    (tmp_path / "in" / "heavy.png").write_bytes(PNG + b"\x00" * MAX_COVER)
    left = _left_out(tmp_path)
    assert left == (("wide.png", pictures.TOO_MANY_PIXELS), ("heavy.png", pictures.TOO_LARGE))


def test_a_missing_picture_is_named(tmp_path: Path) -> None:
    paper(tmp_path / "in", "chart.png")
    assert _left_out(tmp_path) == (("chart.png", pictures.MISSING),)


def test_the_documents_pictures_together_stay_within_the_figures_limit(tmp_path: Path) -> None:
    padded = PNG + b"\x00" * 400
    source = paper(tmp_path / "in", "a.png", "b.png", "c.png", "d.png")
    for name in "abcd":
        (tmp_path / "in" / f"{name}.png").write_bytes(padded)
    work = tmp_path / "work"
    work.mkdir()
    kept = keep_pictures(source, content_of(source), work, limit=2 * len(padded) + 10)
    assert kept.kept == ("a.png", "b.png")
    assert kept.left_out == (("c.png", pictures.OVER_LIMIT), ("d.png", pictures.OVER_LIMIT))
    total = sum(p.stat().st_size for p in (work / PICTURES_FOLDER).iterdir())
    assert total <= 2 * len(padded) + 10


def test_the_limit_is_the_projects_figures_limit() -> None:
    from sci2audio.web.figures import CACHE_LIMIT

    assert PICTURES_LIMIT == CACHE_LIMIT


def test_a_picture_refused_now_loses_its_earlier_copy(tmp_path: Path) -> None:
    source = paper(tmp_path / "in", "chart.png")
    (tmp_path / "in" / "chart.png").write_bytes(PNG)
    work = tmp_path / "work"
    work.mkdir()
    content = content_of(source)
    keep_pictures(source, content, work)
    assert has_picture(work, document_id(content), "chart.png")
    (tmp_path / "in" / "chart.png").write_bytes(b"not a picture any more")
    kept = keep_pictures(source, content, work)
    assert kept.left_out == (("chart.png", pictures.NOT_A_PICTURE),)
    assert not has_picture(work, document_id(content), "chart.png")


def test_a_changed_picture_replaces_its_copy(tmp_path: Path) -> None:
    source = paper(tmp_path / "in", "chart.png")
    (tmp_path / "in" / "chart.png").write_bytes(PNG)
    work = tmp_path / "work"
    work.mkdir()
    content = content_of(source)
    keep_pictures(source, content, work)
    (tmp_path / "in" / "chart.png").write_bytes(jpeg())
    keep_pictures(source, content, work)
    assert read_picture(work, document_id(content), "chart.png") == (jpeg(), "image/jpeg")


def test_other_files_and_markdown_without_pictures_write_nothing(tmp_path: Path) -> None:
    work = tmp_path / "work"
    work.mkdir()
    (tmp_path / "plain.md").write_text("# Title\n\nJust text.\n", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("![A](chart.png)\n", encoding="utf-8")
    (tmp_path / "chart.png").write_bytes(PNG)
    for source, content in (
        (tmp_path / "plain.md", extract_markdown(tmp_path / "plain.md")),
        (tmp_path / "notes.txt", extract_text(tmp_path / "notes.txt")),
    ):
        kept = keep_pictures(source, content, work)
        assert (kept.kept, kept.left_out) == ((), ())
    assert list(work.iterdir()) == []


def test_a_data_picture_is_not_looked_for_as_a_file(tmp_path: Path) -> None:
    """A `data:` picture is never a path: it is decoded from the text (#1121,
    `test_app_data_pictures.py`), and this one, a PNG's first eight bytes with no size, is
    left out as a file of those bytes would be. Until #1121 it was not named at all."""
    address = "data:image/png;base64,iVBORw0KGgo="
    source = paper(tmp_path / "in", address)
    work = tmp_path / "work"
    work.mkdir()
    kept = keep_pictures(source, content_of(source), work)
    assert (kept.kept, kept.left_out) == ((), ((address, pictures.TOO_MANY_PIXELS),))
    assert list(work.iterdir()) == []


@pytest.mark.skipif(sys.platform == "win32", reason="symbolic links need rights on Windows")
def test_a_linked_pictures_folder_is_never_written_through(tmp_path: Path) -> None:
    source = paper(tmp_path / "in", "chart.png")
    (tmp_path / "in" / "chart.png").write_bytes(PNG)
    work = tmp_path / "work"
    work.mkdir()
    (tmp_path / "elsewhere").mkdir()
    (work / PICTURES_FOLDER).symlink_to(tmp_path / "elsewhere")
    content = content_of(source)
    kept = keep_pictures(source, content, work)
    assert kept.kept == ()
    assert [why.startswith(pictures.NOT_KEPT) for _, why in kept.left_out] == [True]
    assert list((tmp_path / "elsewhere").iterdir()) == []
    assert read_picture(work, document_id(content), "chart.png") is None


@pytest.mark.skipif(sys.platform == "win32", reason="symbolic links need rights on Windows")
def test_a_copy_that_is_not_a_picture_or_is_a_link_is_not_read(tmp_path: Path) -> None:
    work = tmp_path / "work"
    (work / PICTURES_FOLDER).mkdir(parents=True)
    doc = "0" * 16
    (work / PICTURES_FOLDER / picture_name(doc, "a.png")).write_bytes(b"text")
    (tmp_path / "real.png").write_bytes(PNG)
    (work / PICTURES_FOLDER / picture_name(doc, "b.png")).symlink_to(tmp_path / "real.png")
    assert read_picture(work, doc, "a.png") is None
    assert read_picture(work, doc, "b.png") is None
    assert not has_picture(work, doc, "b.png")
    assert read_picture(work, doc, "c.png") is None


# ---- faults -------------------------------------------------------------------------------


def test_a_picture_removed_between_listing_and_copying_is_left_out(tmp_path: Path) -> None:
    source = paper(tmp_path / "in", "a.png", "b.png")
    (tmp_path / "in" / "a.png").write_bytes(PNG)
    (tmp_path / "in" / "b.png").write_bytes(PNG)
    work = tmp_path / "work"
    work.mkdir()
    content = content_of(source)  # the listing
    (tmp_path / "in" / "a.png").unlink()
    kept = keep_pictures(source, content, work)
    assert kept.kept == ("b.png",)
    assert kept.left_out == (("a.png", pictures.MISSING),)


def test_a_full_disk_leaves_the_picture_out_and_nothing_half_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sci2audio.app import files

    source = paper(tmp_path / "in", "a.png", "b.jpg")
    (tmp_path / "in" / "a.png").write_bytes(PNG)
    (tmp_path / "in" / "b.jpg").write_bytes(jpeg())
    work = tmp_path / "work"
    work.mkdir()
    real = files._write_partial

    def full(partial: Path, content: str | bytes) -> None:
        if content == PNG:  # the disk fills up while this one is written
            real(partial, b"")
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), str(partial))
        real(partial, content)

    monkeypatch.setattr(files, "_write_partial", full)
    content = content_of(source)
    kept = keep_pictures(source, content, work)
    assert kept.kept == ("b.jpg",)
    ((ref, why),) = kept.left_out
    assert ref == "a.png"
    assert why.startswith(pictures.NOT_KEPT)
    assert os.strerror(errno.ENOSPC) in why
    left = sorted(p.name for p in (work / PICTURES_FOLDER).iterdir())
    assert left == [picture_name(document_id(content), "b.jpg")]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX opens below a folder's handle")
def test_a_folder_swapped_for_a_link_after_the_checks_is_not_followed(tmp_path: Path) -> None:
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere" / "chart.png").write_bytes(PNG)
    (tmp_path / "in").mkdir()
    (tmp_path / "in" / "pics").symlink_to(tmp_path / "elsewhere")
    flags = os.O_RDONLY | os.O_NOFOLLOW
    refused = rf"\[Errno ({errno.ELOOP}|{errno.ENOTDIR})\]"  # a link, not a folder
    with pytest.raises(OSError, match=refused):
        pictures._open_below(tmp_path / "in", ["pics", "chart.png"], flags)
    descriptor = pictures._open_below(tmp_path / "elsewhere", ["chart.png"], flags)
    os.close(descriptor)
