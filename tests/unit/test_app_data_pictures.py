"""A Markdown file keeps the pictures it holds as `data:` addresses (#1121): each base64 JPEG
or PNG is decoded and kept in the project data folder under the checks of a copied picture
(#579) and the same limit; every one left out is named with why, and none is paired by a
guess."""

from __future__ import annotations

import base64
from pathlib import Path

import pytest
from test_app_pictures import PNG, jpeg

from sci2audio.app import pictures
from sci2audio.app.pictures import (
    PICTURES_FOLDER,
    has_picture,
    keep_pictures,
    picture_key,
    picture_name,
    read_picture,
)
from sci2audio.core import Content
from sci2audio.extraction import extract_markdown
from sci2audio.extraction.cover import png

pytestmark = pytest.mark.timeout(60)


def uri(data: bytes, kind: str = "image/png") -> str:
    return f"data:{kind};base64,{base64.b64encode(data).decode()}"


def paper(tmp_path: Path, *bodies: str) -> tuple[Path, Content, Path]:
    """A Markdown file of the paragraphs `bodies`, what it holds, and a working folder."""
    folder = tmp_path / "in"
    folder.mkdir(exist_ok=True)
    source = folder / "paper.md"
    text = "# Paper\n\nSome text here.\n\n" + "\n\n".join(bodies) + "\n\nMore text.\n"
    source.write_text(text, encoding="utf-8")
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    return source, extract_markdown(source), work


def keys(content: Content) -> list[str]:
    return [picture_key(p) for page in content.pages for p in page.pictures]


def doc(content: Content) -> str:
    return content.source.sha256[:16]


def test_a_png_and_a_jpeg_data_picture_are_kept(tmp_path: Path) -> None:
    source, content, work = paper(
        tmp_path,
        f"![A chart]({uri(PNG)})",
        f'<img alt="A photo" src="{uri(jpeg(), "image/jpeg")}">',
    )
    assert [p.ref for page in content.pages for p in page.pictures] == ["", ""]  # D-340
    kept = keep_pictures(source, content, work)
    assert kept.left_out == ()
    assert len(kept.kept) == 2
    assert all(name.startswith("data:image/") for name in kept.kept)
    first, second = keys(content)
    assert (first, second) == ("data:p1-i1", "data:p1-i2")
    assert read_picture(work, doc(content), first) == (PNG, "image/png")
    assert read_picture(work, doc(content), second) == (jpeg(), "image/jpeg")
    assert has_picture(work, doc(content), first)
    names = sorted(p.name for p in (work / PICTURES_FOLDER).iterdir())
    assert names == sorted(picture_name(doc(content), key) for key in (first, second))


def test_a_data_picture_is_kept_without_the_files_folder(tmp_path: Path) -> None:
    """An upload: no picture beside the file is looked for, the `data:` picture is kept."""
    source, content, work = paper(tmp_path, "![Beside](chart.png)", f"![Inside]({uri(PNG)})")
    (source.parent / "chart.png").write_bytes(PNG)
    kept = keep_pictures(source, content, work, beside=False)
    assert kept.left_out == ()
    assert len(kept.kept) == 1
    beside, inside = keys(content)
    assert beside == "chart.png"
    assert not has_picture(work, doc(content), beside)
    assert read_picture(work, doc(content), inside) == (PNG, "image/png")


def test_a_reference_style_data_picture_is_paired_by_where_it_is_shown(tmp_path: Path) -> None:
    source, content, work = paper(
        tmp_path,
        "![A photo][b]",
        "![A chart][a]",
        f"[a]: {uri(PNG)}\n[b]: {uri(jpeg(), 'image/jpeg')}",
    )
    assert keep_pictures(source, content, work).left_out == ()
    photo, chart = keys(content)
    assert read_picture(work, doc(content), photo) == (jpeg(), "image/jpeg")
    assert read_picture(work, doc(content), chart) == (PNG, "image/png")


SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>'


@pytest.mark.parametrize(
    ("address", "why"),
    [
        (uri(SVG, "image/svg+xml"), pictures.NOT_A_PICTURE),
        (uri(PNG, "image/gif"), pictures.NOT_A_PICTURE),
        (uri(b"plain text, no picture"), pictures.NOT_A_PICTURE),
        ("data:image/png,%89PNG", pictures.NOT_BASE64),
        ("data:image/png;base64,AAA*AAA=", pictures.NOT_BASE64),
        ("data:image/png;base64", pictures.NOT_BASE64),
        (uri(png(20_000, 1, b"\x00" * 60_000, 60_000)), pictures.TOO_MANY_PIXELS),
    ],
)
def test_a_data_picture_that_fails_a_check_is_left_out_with_why(
    tmp_path: Path, address: str, why: str
) -> None:
    source, content, work = paper(
        tmp_path, f'<img alt="No" src="{address}">', f"![Yes]({uri(PNG)})"
    )
    kept = keep_pictures(source, content, work)
    assert [reason for _name, reason in kept.left_out] == [why]
    ((name, _why),) = kept.left_out
    assert name.startswith("data:")
    assert len(name) <= 41
    assert address.startswith(name.removesuffix("…"))
    refused, fine = keys(content)
    assert not has_picture(work, doc(content), refused)
    assert read_picture(work, doc(content), fine) == (PNG, "image/png")


def test_data_and_path_pictures_share_the_documents_limit(tmp_path: Path) -> None:
    source, content, work = paper(tmp_path, "![Beside](chart.png)", f"![Inside]({uri(PNG)})")
    (source.parent / "chart.png").write_bytes(PNG)
    kept = keep_pictures(source, content, work, limit=len(PNG) + 1)
    assert kept.kept == ("chart.png",)
    assert [why for _name, why in kept.left_out] == [pictures.OVER_LIMIT]
    assert len(list((work / PICTURES_FOLDER).iterdir())) == 1


def test_a_data_picture_left_out_now_forgets_the_copy_of_an_earlier_run(tmp_path: Path) -> None:
    source, content, work = paper(tmp_path, f"![Inside]({uri(PNG)})")
    assert keep_pictures(source, content, work).left_out == ()
    kept = keep_pictures(source, content, work, limit=1)
    assert [why for _name, why in kept.left_out] == [pictures.OVER_LIMIT]
    assert list((work / PICTURES_FOLDER).iterdir()) == []


def test_pictures_that_cannot_be_paired_without_a_guess_keep_none(tmp_path: Path) -> None:
    """A picture with no address at all has an empty `ref` too: one `data:` picture, two
    pictures without a file, so none is kept and the reason is named."""
    source, content, work = paper(tmp_path, '<img alt="Nothing">', f"![Inside]({uri(PNG)})")
    kept = keep_pictures(source, content, work)
    assert kept.kept == ()
    assert kept.left_out == (("data:", pictures.unpaired(1, 2)),)
    assert not (work / PICTURES_FOLDER).exists()
    assert not any(has_picture(work, doc(content), key) for key in keys(content))


def test_a_file_changed_since_it_was_read_keeps_no_data_picture(tmp_path: Path) -> None:
    source, content, work = paper(tmp_path, f"![Inside]({uri(PNG)})")
    source.write_text(f"# Other\n\n![Other]({uri(jpeg(), 'image/jpeg')})\n", encoding="utf-8")
    kept = keep_pictures(source, content, work)
    assert kept.kept == ()
    assert kept.left_out == (("data:", pictures.CHANGED),)
    assert not (work / PICTURES_FOLDER).exists()


def test_a_file_gone_since_it_was_read_keeps_no_data_picture(tmp_path: Path) -> None:
    source, content, work = paper(tmp_path, f"![Inside]({uri(PNG)})")
    source.unlink()
    kept = keep_pictures(source, content, work)
    assert kept.kept == ()
    ((name, why),) = kept.left_out
    assert name == "data:"
    assert why.startswith(pictures.NOT_READ)


def test_a_file_without_data_pictures_is_not_read_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, content, work = paper(tmp_path, "![Beside](chart.png)", "Just text.")

    def never(*args: object) -> dict[str, str]:
        raise AssertionError("read again")

    monkeypatch.setattr(pictures, "markdown_data_pictures", never)
    kept = keep_pictures(source, content, work)
    assert kept.left_out == (("chart.png", pictures.MISSING),)
    assert not (work / PICTURES_FOLDER).exists()
